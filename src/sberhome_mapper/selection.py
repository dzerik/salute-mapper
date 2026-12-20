"""Conservative model selection using observed HA and Gateway metadata."""

from collections.abc import Iterable, Mapping
from dataclasses import replace
from math import ceil, floor
from typing import Any

from .discovery import identify
from .enum_matcher import invert_value_map, map_ha_values
from .gateway_climate import normalize_mode
from .models import BASIC_MODES, C2C_MODES, Device, FanModes, HVACMode, MappingError, number
from .openings import POSITION_KEYS, opening_profile
from .platforms import DOMAINS, FIELDS
from .ranges import documented_bounds
from .spec import CATEGORIES, FEATURES

_DEFAULTS = {
    "light": "light",
    "climate": "hvac_ac",
    "fan": "hvac_fan",
    "humidifier": "hvac_humidifier",
    "vacuum": "vacuum_cleaner",
    "valve": "valve",
    "event": "scenario_button",
}
_CLASSES = {
    "cover": {
        "curtain": "curtain",
        "blind": "window_blind",
        "shade": "window_blind",
        "gate": "gate",
        "garage": "gate",
    },
    "switch": {"outlet": "socket"},
    "binary_sensor": {
        "gas": "sensor_gas",
        "smoke": "sensor_smoke",
        "door": "sensor_door",
        "window": "sensor_door",
        "opening": "sensor_door",
        "motion": "sensor_pir",
        "moisture": "sensor_water_leak",
        "connectivity": "hub",
    },
    "media_player": {"tv": "tv"},
}
_SENSOR_KEYS = {
    "carbon_dioxide": "co2",
    "pm25": "pm2_5",
    "pm1": "pm1_0",
    "pm10": "pm10",
    "humidity": "humidity",
    "temperature": "temperature",
    "volatile_organic_compounds": "tvoc_float",
}
_SOURCE_NAMES = FEATURES["source"].values - {"+", "-"}


def _strings(attrs: Mapping[str, Any], key: str) -> tuple[str, ...]:
    raw = attrs.get(key)
    if raw is None:
        return ()
    if not isinstance(raw, (list, tuple, set, frozenset)) or not all(
        isinstance(v, str) for v in raw
    ):
        raise MappingError(f"{key}: expected a list of strings")
    return tuple(sorted(raw)) if isinstance(raw, (set, frozenset)) else tuple(raw)


def select_ha(
    domain: str, attrs: Mapping[str, Any], category: str | None, features: Iterable[str]
) -> tuple[Device, dict[str, str]]:
    dc = str(attrs.get("device_class", ""))
    sensor_key = _SENSOR_KEYS.get(dc)
    if category is None:
        category = _CLASSES.get(domain, {}).get(dc, _DEFAULTS.get(domain))
        if domain == "sensor" and sensor_key:
            category = "sensor_temp" if sensor_key in ("humidity", "temperature") else "sensor_air"
    if not category or DOMAINS.get(category) != domain:
        raise MappingError(f"{domain}.{dc}: category missing or incompatible")
    spec = CATEGORIES[category]
    keys = set(features)
    read_only: frozenset[str] = frozenset()
    # HA's temperature/humidity attributes on climate are setpoints, never readings.
    keys.update(spec.features.intersection(attrs).difference(FIELDS.get(domain, {})))
    keys.update(
        k for field, k in FIELDS.get(domain, {}).items() if field in attrs and k in spec.features
    )
    choices: dict[str, tuple[str, ...]] = {}
    limits: dict[str, tuple[float, ...]] = {}
    sources: dict[str, str] = {}
    fan = FanModes()
    kelvin = (2700, 6500)
    if domain == "light":
        colors = set(_strings(attrs, "supported_color_modes"))
        if colors - {"onoff", "unknown"}:
            keys.add("light_brightness")
        if colors & {"hs", "xy", "rgb", "rgbw", "rgbww"}:
            keys.update(("light_mode", "light_colour"))
        if "color_temp" in colors:
            keys.add("light_colour_temp")
        if "light_colour_temp" in keys:
            low_k = attrs.get("min_color_temp_kelvin")
            high_k = attrs.get("max_color_temp_kelvin")
            kelvin = (
                int(number(low_k, "min_kelvin")) if low_k is not None else 2700,
                int(number(high_k, "max_kelvin")) if high_k is not None else 6500,
            )
    elif domain == "climate":
        modes = [HVACMode(m) for m in _strings(attrs, "hvac_modes") if m in BASIC_MODES]
        if modes and category == "hvac_ac":
            keys.add("hvac_work_mode")
            choices["hvac_work_mode"] = tuple(C2C_MODES[m] for m in modes)
        if "hvac_temp_set" in keys | spec.required:
            bounds = documented_bounds(category, "hvac_temp_set") or (5, 50)
            low = ceil(max(bounds[0], number(attrs.get("min_temp", 5), "min_temp")))
            high = floor(min(bounds[1], number(attrs.get("max_temp", 50), "max_temp")))
            step = number(attrs.get("target_temp_step", 1), "target_temp_step")
            if (
                step <= 0
                or (step >= 1 and not step.is_integer())
                or (step < 1 and not (1 / step).is_integer())
            ):
                raise MappingError("Incompatible HA target temperature step")
            increment = max(1, int(step))
            limits["hvac_temp_set"] = (low, high - (high - low) % increment, increment)
        fan = FanModes(_strings(attrs, "fan_modes"), _strings(attrs, "preset_modes"))
        if fan.values and "hvac_air_flow_power" in spec.features:
            keys.add("hvac_air_flow_power")
            choices["hvac_air_flow_power"] = fan.values
    elif domain in ("cover", "valve"):
        profile = opening_profile(category, None, attrs)
        keys.difference_update(POSITION_KEYS | {"open_set"})
        keys.update(profile.describe())
        choices.update(profile.choices)
        limits.update(profile.limits)
        read_only = frozenset(p.key for p in profile.properties if FEATURES[p.key].writable) - {
            c.key for c in profile.capabilities
        }
    elif domain == "sensor" and sensor_key:
        keys.add(sensor_key)
    elif domain == "event" and not any(k.endswith("_event") for k in keys):
        keys.add("button_event")
    elif domain == "vacuum":
        keys.update(("vacuum_cleaner_command", "vacuum_cleaner_status"))
    elif domain in ("fan", "humidifier"):
        fan = (
            FanModes(_strings(attrs, "preset_modes"))
            if domain == "fan"
            else FanModes.humidifier(_strings(attrs, "available_modes"))
        )
        if fan.values:
            keys.add("hvac_air_flow_power")
            choices["hvac_air_flow_power"] = fan.values
        elif domain == "fan" and "percentage" in attrs:
            keys.add("hvac_air_flow_power")
            choices["hvac_air_flow_power"] = ("quiet", "low", "medium", "high", "turbo")
        elif fan.modes:
            keys.discard("hvac_air_flow_power")
    elif domain == "media_player":
        sources = invert_value_map(map_ha_values(_strings(attrs, "source_list"), _SOURCE_NAMES))
        if sources:
            keys.add("source")
            choices["source"] = tuple(sources)
        if "is_volume_muted" in attrs:
            keys.add("mute")
        if "volume_int" in keys:
            limits["volume_int"] = (0, 100, 1)
    device = Device.for_category(category, keys, choices=choices, limits=limits, kelvin=kelvin)
    if read_only:
        device = replace(device, read_only=read_only)
    if fan.values and "hvac_air_flow_power" in device.features:
        device = replace(device, fan=fan)
    return device, sources


def select_gateway(
    record: Mapping[str, Any], *, gateway_only: dict[str, tuple[str, ...]] | None = None
) -> Device:
    identity = identify(record)
    category = identity.category
    if not category or category not in CATEGORIES or identity.conflicts:
        raise MappingError("Missing or conflicting Gateway category, or StarOS device")
    known = CATEGORIES[category].features
    keys = {k.removeprefix("cur_") for k in identity.features} & known
    choices: dict[str, tuple[str, ...]] = {}
    limits: dict[str, tuple[float, ...]] = {}
    if "light_colour" in keys:
        keys.add("light_mode")
    for item in record.get("attributes") or []:
        if not isinstance(item, Mapping):
            raise MappingError("Expected attribute metadata")
        key = item.get("key")
        if not isinstance(key, str) or key not in keys:
            continue
        enums = item.get("enum_values")
        if isinstance(enums, Mapping) and FEATURES[key].narrowing == "enum_subset":
            values = _strings(enums, "values")
            if category == "tv" and key == "custom_key" and values:
                extras = tuple(v for v in values if v not in FEATURES[key].values)
                if extras and gateway_only is not None:
                    gateway_only[key] = extras
                values = tuple(v for v in values if v in FEATURES[key].values)
                if not values:
                    keys.remove(key)
            if key == "hvac_work_mode":
                values = tuple(
                    C2C_MODES[HVACMode(normalize_mode(v))] if v in HVACMode or v == "fan" else v
                    for v in values
                )
            if values:
                choices[key] = values
        if key in {
            "hvac_temp_set",
            "hvac_humidity_set",
            "kitchen_water_temperature_set",
            "volume_int",
            "channel_int",
        } and item.get("int_values"):
            try:
                rg = item["int_values"]["range"]
                step = rg.get("step", 1)
                # Protobuf Gateway encodes an unspecified integer step as zero.
                if type(step) is int and step == 0:
                    step = 1
                limits[key] = (rg["min"], rg["max"], step)
            except (TypeError, KeyError, AttributeError) as exc:
                raise MappingError(f"{key}: invalid range") from exc
    return Device.for_category(category, keys, choices=choices, limits=limits)
