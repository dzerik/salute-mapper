"""Gateway controls and observations shared by primary and auxiliary entities."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .capabilities import Capability, DeviceProfile, Property
from .gateway_registry import ATTRIBUTES, CATEGORIES, FEATURES, FeatureRule
from .media import TV_SOURCES, volume_percent

type Plan = tuple[tuple[str, bool | str | int | float], ...]

_VOLUME_STEP_KEY = "direction"
VACUUM_ACTIONS = ("start", "pause", "stop", "return_to_base", "locate")
_VACUUM = {
    "cleaning": "cleaning",
    "running": "cleaning",
    "paused": "paused",
    "returning": "returning",
    "docked": "docked",
    "charging": "docked",
    "idle": "idle",
    "error": "error",
}


def command_field(key: str, value: object) -> tuple[str, str, int | str] | None:
    """Map commands whose Gateway field or type differs from C2C."""
    if key in ("open_set", "open_left_set", "open_right_set"):
        if value == "stop":
            return key.removesuffix("set") + "state", "ENUM", "stop"
        return key, "INTEGER", 100 if value == "open" else 0
    if key in ("open_percentage", "open_left_percentage", "open_right_percentage") and isinstance(
        value, (int, float)
    ):
        return key.removesuffix("percentage") + "set", "INTEGER", int(value)
    if key == "volume":
        return _VOLUME_STEP_KEY, "ENUM", str(value)
    if key == "vacuum_cleaner_command" and value == "return_to_dock":
        return key, "ENUM", "return_to_base"
    return None


def _boolean(key: str, value: object) -> Plan | None:
    return ((key, value),) if isinstance(value, bool) else None


def _enum(key: str, value: object) -> Plan | None:
    if not isinstance(value, str) or not value:
        return None
    return ((key, value),)


def _volume(value: object) -> Plan | None:
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not 0 <= value <= 1:
        return None
    return (("volume_int", volume_percent(value)),)


def _channel(value: object) -> Plan | None:
    if type(value) is not int or value < 0:
        return None
    return (("channel_int", value),)


def primary_profile(
    category: str,
    values: Mapping[str, Any] | None = None,
    *,
    power_assumed: bool = False,
    fan_presets: tuple[str, ...] | None = None,
) -> DeviceProfile[Plan]:
    """Resolve the primary device from normalized Gateway readings."""
    rule = CATEGORIES.get(category)
    if rule is None:
        return DeviceProfile((), ())
    data = values or {}
    platform = rule.primary_platform
    power = data.get("on_off")
    controls: list[Capability[Plan]] = []
    readings: list[Property] = []
    if platform in ("switch", "fan", "humidifier", "media_player", "light"):
        controls.append(Capability("on_off", lambda v: _boolean("on_off", v)))
        known = platform != "media_player" or isinstance(power, bool)
        readings.append(Property("on_off", bool(power) if known else None))
    if platform in ("fan", "humidifier"):
        mode = "preset_mode" if platform == "fan" else "mode"
        presets = fan_presets if platform == "fan" and fan_presets is not None else rule.options
        controls.append(Capability(mode, lambda v: _enum("hvac_air_flow_power", v), presets or ()))
        readings.append(Property(mode, data.get("hvac_air_flow_power")))
        if platform == "humidifier":
            assert rule.min_value is not None and rule.max_value is not None
            controls.append(
                Capability(
                    "humidity",
                    lambda v: (("hvac_humidity_set", v),),
                    limits=(int(rule.min_value), int(rule.max_value), 1),
                )
            )
            readings.extend(
                (
                    Property("humidity", data.get("hvac_humidity_set")),
                    Property("current_humidity", data.get("humidity")),
                )
            )
    elif platform == "media_player":
        controls.extend(
            (
                Capability("volume_level", _volume),
                Capability("is_volume_muted", lambda v: _boolean("mute", v)),
                Capability("source", lambda v: _enum("source", v), TV_SOURCES),
                Capability("volume", lambda v: _enum(_VOLUME_STEP_KEY, v), ("+", "-")),
                Capability(
                    "direction", lambda v: _enum("direction", v), ("up", "down", "left", "right")
                ),
                Capability("custom_key", lambda v: _enum("custom_key", v)),
                Capability("channel", _channel),
            )
        )
        readings.extend(
            (
                Property("assumed_state", power_assumed or not isinstance(power, bool)),
                Property("source", data.get("source")),
                Property(
                    "volume_level", ATTRIBUTES["volume_int"].codec.to_ha(data.get("volume_int"))
                ),
                Property("is_volume_muted", data.get("mute")),
            )
        )
    elif platform == "vacuum":
        controls.append(
            Capability("command", lambda v: _enum("vacuum_cleaner_command", v), VACUUM_ACTIONS)
        )
        status = data.get("vacuum_cleaner_status")
        battery = data.get("battery_percentage")
        readings.extend(
            (
                Property("activity", _VACUUM.get(str(status), "idle") if status else None),
                Property("battery_level", int(battery) if battery is not None else None),
            )
        )
    elif platform == "binary_sensor" and rule.consumed_features:
        candidates = rule.attribute_keys or tuple(sorted(rule.consumed_features - {"on_off"}))
        key = next((k for k in candidates if data.get(k) is not None), candidates[0])
        readings.append(Property(key, bool(data.get(key))))
    return DeviceProfile(tuple(controls), tuple(readings))


def feature_profile(
    key: str,
    value: Any = None,
    *,
    rule: FeatureRule | None = None,
    platform: str | None = None,
    options: tuple[str, ...] | None = None,
    enabled: bool = True,
    scale: float = 1.0,
) -> DeviceProfile[Plan]:
    """Bind one already decoded secondary feature to its optional write operation."""
    rule = rule or FEATURES.get(key)
    if not rule or not rule.platform or (platform and rule.platform != platform):
        if platform == "select" and options:
            return DeviceProfile((Capability(key, lambda v: _enum(key, v), options),), ())
        return DeviceProfile((), ())
    choices = (rule.options if options is None else options) or ()
    controls: list[Capability[Plan]] = []
    if enabled and rule.platform == "switch":
        controls.append(Capability(key, lambda v: _boolean(key, v)))
    elif enabled and rule.platform == "button":
        press = rule.command_value if rule.command_value is not None else True
        controls.append(Capability(key, lambda v: ((key, press),) if v is True else None))
    elif enabled and rule.platform == "select":
        controls.append(Capability(key, lambda v: _enum(key, v), choices))
    elif enabled and rule.platform == "number":
        bounds = None
        if rule.min_value is not None and rule.max_value is not None:
            bounds = (int(rule.min_value), int(rule.max_value), int(rule.step or 1))
        controls.append(
            Capability(key, lambda v: ((key, int(v / scale) if scale else int(v)),), limits=bounds)
        )
    reading = Property(
        key,
        value,
        options=choices,
        retrievable=rule.platform != "button",
        reportable=rule.platform not in ("button", "event"),
    )
    return DeviceProfile(tuple(controls), (reading,))
