"""Reversible HA command bindings. Targets are logical roles, never entity IDs."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .models import BASIC_MODES, Device, Feature, MappingError, number
from .platforms import DOMAINS, PERCENTAGES, THERMOSTAT, describe
from .spec import FEATURES


@dataclass(frozen=True, slots=True)
class ServiceCall:
    domain: str
    service: str
    data: dict[str, object]
    target: str | None = None


def volume(value: object) -> int:
    level = number(value, "volume_level")
    if not 0 <= level <= 1:
        raise MappingError("Invalid volume")
    # Truncate fractional percentages like Gateway and C2C, preserving exact levels
    # such as 0.29 which become 28.999999999999996 in binary floating point.
    return int(round(level * 100, 10))


_MEDIA_KEYS = {
    "play": "media_play",
    "pause": "media_pause",
    "next": "media_next_track",
    "previous": "media_previous_track",
    "confirm": "media_play_pause",
}
_SWING = {"no": "off", "rotation": "both", "swing": "on"}
_COVER = {"open": "open", "close": "close", "stop": "stop"}


def primary_call(
    device: Device, feature: Feature, *, fan_percentage: bool, sources: Mapping[str, str]
) -> ServiceCall | None:
    key, value = feature.key, feature.value
    mode = str(value)
    domain = DOMAINS[device.category]
    match key:
        case "on_off":
            return ServiceCall(domain, "turn_on" if value else "turn_off", {})
        case "hvac_work_mode" | "hvac_thermostat_mode":
            if key == "hvac_thermostat_mode":
                mode = {v: k for k, v in THERMOSTAT.items()}.get(mode, mode)
            if mode in BASIC_MODES:
                return ServiceCall(domain, "set_hvac_mode", {"hvac_mode": mode})
            return ServiceCall(domain, "set_preset_mode", {"preset_mode": mode})
        case "hvac_temp_set":
            return ServiceCall(domain, "set_temperature", {"temperature": value})
        case "hvac_humidity_set":
            return ServiceCall(domain, "set_humidity", {"humidity": value})
        case "hvac_air_flow_direction":
            return ServiceCall(domain, "set_swing_mode", {"swing_mode": _SWING.get(mode, mode)})
        case "hvac_air_flow_power":
            if domain == "climate":
                service, field, option = device.fan.action(mode)
                return ServiceCall(domain, service, {field: option})
            if domain == "fan" and fan_percentage:
                if mode == "auto":
                    return ServiceCall(domain, "turn_on", {})
                return ServiceCall(domain, "set_percentage", {"percentage": PERCENTAGES[mode]})
            field = "mode" if domain == "humidifier" else "preset_mode"
            return ServiceCall(domain, "set_" + field, {field: device.fan.action(mode)[2]})
        case "open_set":
            return ServiceCall(domain, f"{_COVER[mode]}_{domain}", {})
        case "open_percentage":
            return ServiceCall(domain, f"set_{domain}_position", {"position": value})
        case "light_transmission_percentage":
            return ServiceCall("cover", "set_cover_tilt_position", {"tilt_position": value})
        case "volume_int":
            if number(value, key) <= 100:
                return ServiceCall(domain, "volume_set", {"volume_level": number(value, key) / 100})
        case "volume":
            return ServiceCall(domain, "volume_up" if mode == "+" else "volume_down", {})
        case "mute":
            return ServiceCall(domain, "volume_mute", {"is_volume_muted": value})
        case "source":
            if mode not in ("+", "-"):
                return ServiceCall(domain, "select_source", {"source": sources.get(mode, mode)})
        case "channel_int":
            return ServiceCall(
                domain,
                "play_media",
                {"media_content_type": "channel", "media_content_id": str(int(number(value, key)))},
            )
        case "channel":
            return ServiceCall(
                domain, "media_next_track" if mode == "+" else "media_previous_track", {}
            )
        case "custom_key":
            if mode in _MEDIA_KEYS:
                return ServiceCall(domain, _MEDIA_KEYS[mode], {})
        case "vacuum_cleaner_command":
            return ServiceCall(
                domain,
                {
                    "start": "start",
                    "resume": "start",
                    "pause": "pause",
                    "return_to_dock": "return_to_base",
                }[mode],
                {},
            )
    return None


def linked_call(device: Device, feature: Feature) -> ServiceCall:
    key, value = feature.key, feature.value
    domain = describe(device, key).domain
    if key in ("open_left_set", "open_right_set"):
        return ServiceCall("cover", f"{value}_cover", {}, key)
    if key in ("open_left_percentage", "open_right_percentage"):
        return ServiceCall("cover", "set_cover_position", {"position": value}, key)
    if key in ("direction", "custom_key", "number", "hvac_direction_set"):
        return ServiceCall("remote", "send_command", {"command": str(value)}, key)
    if domain == "switch":
        return ServiceCall(domain, "turn_on" if value else "turn_off", {}, key)
    if domain == "button":
        return ServiceCall(domain, "press", {}, key)
    if domain == "number":
        return ServiceCall(domain, "set_value", {"value": value}, key)
    if domain == "select":
        return ServiceCall(domain, "select_option", {"option": value}, key)
    raise MappingError(f"{key}: explicit action required")


def linked_feature(device: Device, key: str, service: str, data: Mapping[str, Any]) -> Feature:
    """Reverse a logical target only if its forward binding would produce this action."""
    spec = FEATURES[key]
    if spec.type == "BOOL":
        feature = Feature(key, service == "turn_on")
    elif key in ("open_left_set", "open_right_set"):
        feature = Feature(key, service.removesuffix("_cover"))
    elif key in ("reject_call", "unlock"):
        feature = Feature(key, str(spec.example))
    elif len(data) == 1:
        value = next(iter(data.values()))
        if key == "number" and isinstance(value, str) and value in "0123456789" and len(value) == 1:
            value = int(value)
        feature = Feature(key, value)
    else:
        raise MappingError(f"Unknown action on {key}")
    device.validate(feature, command=True)
    expected = linked_call(device, feature)
    if service != expected.service or data != expected.data:
        raise MappingError(f"Invalid action for {key}")
    return feature


def media_feature(
    device: Device, service: str, data: Mapping[str, Any], sources: Mapping[str, str]
) -> Feature | None:
    if not data:
        if service in ("volume_up", "volume_down"):
            return Feature("volume", "+" if service == "volume_up" else "-")
        if service in ("media_next_track", "media_previous_track") and "channel" in device.features:
            return Feature("channel", "+" if service == "media_next_track" else "-")
        for key, action in _MEDIA_KEYS.items():
            if service == action:
                return Feature("custom_key", key)
    elif service == "volume_set" and data.keys() == {"volume_level"}:
        return Feature("volume_int", volume(data["volume_level"]))
    elif service == "volume_mute" and data.keys() == {"is_volume_muted"}:
        return Feature("mute", data["is_volume_muted"])
    elif (
        service == "select_source" and data.keys() == {"source"} and isinstance(data["source"], str)
    ):
        label = data["source"]
        return Feature(
            "source",
            {v: k for k, v in sources.items()}.get(label, label.casefold().replace(" ", "")),
        )
    elif (
        service == "play_media"
        and data.keys() == {"media_content_type", "media_content_id"}
        and data["media_content_type"] == "channel"
    ):
        raw = str(data["media_content_id"])
        if 1 <= len(raw) <= 3 and raw.isascii() and raw.isdigit():
            return Feature("channel_int", int(raw))
    return None
