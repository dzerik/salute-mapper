"""Resolve Gateway readings and project primary and secondary entity state."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from .discovery import EPOCH_PREFIXES
from .gateway_climate import FLOAT_SETPOINT, climate_config_for
from .gateway_openings import cover_state as cover_state
from .gateway_openings import gateway_opening_profile
from .gateway_profiles import primary_profile
from .gateway_registry import ATTRIBUTES, CATEGORIES, FEATURES, applies

_METER_KEYS = frozenset({"cur_voltage", "voltage", "cur_power", "power", "cur_current", "current"})


class Reading(Protocol):
    """Read-only portion of a Gateway value used to merge device state."""

    @property
    def key(self) -> str | None: ...
    @property
    def last_sync(self) -> str | None: ...
    @property
    def float_value(self) -> float | None: ...
    @property
    def integer_value(self) -> int | None: ...
    @property
    def value(self) -> Any: ...


def normalize_value(reading: Reading, declared: str | None) -> Any:
    """Use the report's numeric field for meters and the device schema for other updates."""
    # Gateway can declare FLOAT but report INTEGER alongside a default float_value of zero.
    if (
        reading.key in _METER_KEYS
        and getattr(reading, "type", None) in ("INTEGER", "FLOAT")
        and reading.value is not None
    ):
        return reading.value
    if declared == "FLOAT":
        if reading.float_value is not None:
            return reading.float_value
        return float(reading.integer_value) if reading.integer_value is not None else None
    if declared == "INTEGER":
        if reading.integer_value is not None:
            return reading.integer_value
        return int(reading.float_value) if reading.float_value is not None else None
    return reading.value


def fresh_desired(desired: str | None, reported: str | None) -> bool:
    """Ignore placeholders returned for read-only features and superseded commands."""
    return bool(
        desired and not desired.startswith(EPOCH_PREFIXES) and (not reported or desired >= reported)
    )


def merge_readings(
    category: str,
    reported: Iterable[Reading],
    desired: Iterable[Reading],
    declared: Mapping[str, str | None],
) -> tuple[dict[str, Any], bool]:
    """Merge reports and commands and flag power inferred from an unconfirmed command."""
    values: dict[str, Any] = {}
    timestamps: dict[str, str | None] = {}
    for item in reported:
        key = item.key
        if key:
            timestamps[key] = item.last_sync
            if (
                category == "tv"
                and key == "on_off"
                and item.last_sync
                and item.last_sync.startswith(EPOCH_PREFIXES)
            ):
                continue
            values[key] = normalize_value(item, declared.get(key))
    assumed = False
    for item in desired:
        key = item.key
        if not key or key in _METER_KEYS or (category == "sber_speaker" and key == "position"):
            continue
        if key == FLOAT_SETPOINT and values.get(key) is not None:
            continue
        if not fresh_desired(item.last_sync, timestamps.get(key)):
            continue
        value = normalize_value(item, declared.get(key))
        if key == "on_off":
            assumed = not isinstance(values.get(key), bool) or values.get(key) != value
        values[key] = value
    if "hvac_temp_set" in declared and FLOAT_SETPOINT not in declared:
        values.pop(FLOAT_SETPOINT, None)
    return values, assumed


@dataclass(frozen=True, slots=True)
class PrimaryState:
    """State and attributes before assigning entity identifiers and HA enums."""

    state: str | None
    attributes: dict[str, Any] = field(default_factory=dict)
    state_key: str | None = None


def primary_state(
    platform: str,
    values: Mapping[str, Any],
    consumed: frozenset[str] = frozenset(),
    *,
    category: str = "",
    power_assumed: bool = False,
) -> PrimaryState | None:
    """Project values onto the primary entity of a Gateway category."""
    power = values.get("on_off")
    state = "on" if power else "off"
    if platform in ("switch", "light"):
        return PrimaryState(state)
    if platform == "climate":
        config = climate_config_for(category) or climate_config_for("hvac_ac")
        assert config is not None
        readings = config.profile(values).read()
        attrs: dict[str, Any] = {}
        if (target := values.get(FLOAT_SETPOINT)) is not None:
            attrs["temperature"] = ATTRIBUTES[FLOAT_SETPOINT].codec.to_ha(target)
        elif (target := readings.get("target_temperature")) is not None:
            attrs["temperature"] = int(target)
        if (current := readings.get("current_temperature")) is not None:
            attrs["current_temperature"] = ATTRIBUTES["temperature"].codec.to_ha(current)
        if "fan_mode" in readings:
            attrs["fan_mode"] = readings["fan_mode"]
        return PrimaryState(readings["hvac_mode"], attrs)
    if platform == "cover":
        raw_position = values.get("open_percentage")
        profile = gateway_opening_profile(
            category,
            values.get("open_state"),
            int(raw_position) if raw_position is not None else None,
        )
        readings = profile.read()
        position = readings.get("open_percentage")
        return PrimaryState(
            readings["open_state"], {"current_position": position} if position is not None else {}
        )
    if platform in ("fan", "humidifier", "media_player", "vacuum"):
        defaults = {
            "fan": "hvac_fan",
            "humidifier": "hvac_humidifier",
            "media_player": "tv",
            "vacuum": "vacuum_cleaner",
        }
        controls = primary_profile(
            category or defaults[platform], values, power_assumed=power_assumed
        )
        attrs = {p.key: p.value for p in controls.properties}
        if platform == "vacuum":
            return PrimaryState(attrs.pop("activity"), attrs)
        is_on = attrs.pop("on_off")
        return PrimaryState(("on" if is_on else "off") if is_on is not None else None, attrs)
    if platform == "binary_sensor":
        if category and (observed := primary_profile(category, values).properties):
            return PrimaryState("on" if observed[0].value else "off", state_key=observed[0].key)
        key = min(consumed - {"on_off"}, default="online")
        return PrimaryState("on" if values.get(key) else "off", state_key=key)
    return None


def select_features(category: str, values: Mapping[str, Any]) -> Iterator[tuple[str, Any]]:
    """Project unconsumed values onto visible secondary HA entities in report order."""
    primary = CATEGORIES.get(category)
    for key, raw in values.items():
        if primary and key in primary.consumed_features:
            continue
        rule = FEATURES.get(key)
        if rule is not None and rule.platform and applies(rule.categories, category):
            yield key, rule.attribute.codec.to_ha(raw)


def command_values(features: Mapping[str, Any]) -> Iterator[tuple[str, Any]]:
    """Encode HA feature values, preserving unknown keys for custom integrations."""
    for key, value in features.items():
        if value is not None:
            spec = FEATURES.get(key)
            yield key, spec.attribute.codec.to_sber(value) if spec else value
