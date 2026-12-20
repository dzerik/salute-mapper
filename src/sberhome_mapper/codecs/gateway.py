"""Flat Gateway attributes for reported and desired state."""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..converters import LightScale, decode_hsv, encode_hsv
from ..discovery import EPOCH_PREFIXES
from ..gateway_climate import normalize_mode
from ..gateway_values import MILLIAMPS_PER_AMP
from ..models import HSV, Device, Feature, HVACMode, MappingError, number
from ..selection import select_gateway
from ..spec import FEATURES
from .base import Codec, Packet, pack, unpack


@dataclass(frozen=True, slots=True)
class Report:
    """Valid readings and names of unsupported, duplicate or malformed attributes."""

    features: tuple[Feature, ...]
    skipped: tuple[str, ...]
    events: tuple[Feature, ...] = ()


def _range(raw: Mapping[str, Any]) -> tuple[int, int]:
    return raw["min"], raw["max"]


class GatewayCodec(Codec):
    def __init__(self, device: Device, *, light_scale: LightScale | None = None):
        super().__init__(device)
        self.light_scale = light_scale or LightScale()
        self.gateway_only_values: dict[str, tuple[str, ...]] = {}

    def _command(self, feature: Feature) -> Packet:
        key, value = feature.key, feature.value
        if key in ("open_set", "open_left_set", "open_right_set"):
            if value == "stop":
                return {"key": key.removesuffix("set") + "state", **pack("ENUM", "stop")}
            return {"key": key, **pack("INTEGER", 100 if value == "open" else 0)}
        if key in ("open_percentage", "open_left_percentage", "open_right_percentage"):
            return {
                "key": key.removesuffix("percentage") + "set",
                **pack("INTEGER", int(number(value, key))),
            }
        if key == "volume":
            return {"key": "direction", **pack("ENUM", value)}
        if key == "vacuum_cleaner_command" and value == "return_to_dock":
            return {"key": key, **pack("ENUM", "return_to_base")}
        return self._encode(feature)

    def _encode(self, feature: Feature) -> Packet:
        key = feature.key
        value: object = feature.value
        kind = FEATURES[key].type
        if key == "temp_unit_view":
            value = "celsius" if value == "c" else "fahrenheit"
        elif key == "pir":
            return {"key": key, **pack("BOOL", True)}
        elif key == "vacuum_cleaner_status":
            value = {"pause": "paused", "returning_to_dock": "returning"}.get(
                str(value), str(value)
            )
        elif key == "light_colour" and isinstance(value, HSV):
            kind = "COLOR"
            value = encode_hsv(value, self.light_scale)
        elif key == "light_brightness":
            value = self.light_scale.level(int(number(value, key)))
        elif key == "light_colour_temp":
            value = self.light_scale.white(int(number(value, key)), self.device.kelvin)
        elif key == "temperature":
            kind = "FLOAT"
            value = number(value, key)
        elif key == "air_pressure":
            value = round(number(value, key) / 0.75006168)
        elif key == "current":
            value = round(number(value, key) * MILLIAMPS_PER_AMP)
        elif kind == "INTEGER":
            value = int(number(value, key))
        elif kind == "ENUM":
            value = str(value)
        return {"key": key, **pack(kind, value)}

    def decode(self, packet: Mapping[str, Any]) -> Feature:
        key = packet.get("key") if isinstance(packet, Mapping) else None
        if isinstance(key, str) and key in ("cur_current", "cur_voltage", "cur_power"):
            packet = {**packet, "key": key.removeprefix("cur_")}
        elif (
            isinstance(key, str)
            and key in ("open_set", "open_left_set", "open_right_set")
            and packet.get("type") == "INTEGER"
        ):
            _, position = unpack(packet)
            if type(position) is int and position in (0, 100) and key in self.device.features:
                packet = {"key": key, **pack("ENUM", "open" if position else "close")}
            else:
                packet = {**packet, "key": key.removesuffix("set") + "percentage"}
        elif (
            isinstance(key, str)
            and key in ("open_state", "open_left_state", "open_right_state")
            and packet.get("enum_value") == "stop"
        ):
            packet = {**packet, "key": key.removesuffix("state") + "set"}
        elif key == "direction" and packet.get("enum_value") in ("+", "-"):
            packet = {**packet, "key": "volume"}
        return super().decode(packet)

    def _decode(self, key: str, packet: Mapping[str, Any]) -> Feature:
        kind, raw = unpack(packet)
        if key == "pir" and kind == "BOOL" and raw is True:
            return Feature("pir", "pir")
        if key == "air_pressure" and kind in ("INTEGER", "FLOAT"):
            return Feature(key, round(number(raw, key) * 0.75006168))
        if key == "humidity" and kind == "FLOAT":
            return Feature(key, round(number(raw, key)))
        if key == "temperature" and kind in ("INTEGER", "FLOAT"):
            return Feature(key, number(raw, key))
        if key == "light_colour" and kind == "COLOR":
            return Feature(key, decode_hsv(raw, self.light_scale))
        if key != "temperature" and kind == FEATURES[key].type:
            if key == "hvac_work_mode" and isinstance(raw, str):
                try:
                    return Feature(key, HVACMode(normalize_mode(raw)))
                except ValueError as exc:
                    raise MappingError(f"{key}: unknown Gateway mode") from exc
            if kind == "FLOAT":
                return Feature(key, number(raw, key))
            if kind == "ENUM" and isinstance(raw, str):
                aliases = {
                    "temp_unit_view": {"celsius": "c", "fahrenheit": "f"},
                    "vacuum_cleaner_command": {"return_to_base": "return_to_dock"},
                    "vacuum_cleaner_status": {
                        "running": "cleaning",
                        "returning": "returning_to_dock",
                        "paused": "pause",
                        "charging": "docked",
                    },
                }
                if key in ("open_state", "open_left_state", "open_right_state"):
                    return Feature(key, {"closed": "close", "opened": "open"}.get(raw, raw))
                return Feature(key, aliases.get(key, {}).get(raw, raw))
            if kind == "BOOL" and isinstance(raw, bool):
                return Feature(key, raw)
            if kind == "INTEGER" and type(raw) is int:
                if key == "light_brightness":
                    return Feature(key, self.light_scale.level(raw, decode=True))
                if key == "light_colour_temp":
                    return Feature(
                        key, self.light_scale.white(raw, self.device.kelvin, decode=True)
                    )
                return Feature(key, raw / MILLIAMPS_PER_AMP if key == "current" else raw)
        raise MappingError(f"{key}: invalid Gateway type or payload")

    @classmethod
    def from_device(cls, record: Mapping[str, Any]) -> "GatewayCodec":
        extras: dict[str, tuple[str, ...]] = {}
        device = select_gateway(record, gateway_only=extras)
        if device.category in ("light", "led_strip"):
            scale = cls.for_light(record.get("attributes") or []).light_scale
            return cls(device, light_scale=scale)
        codec = cls(device)
        codec.gateway_only_values = extras
        return codec

    @classmethod
    def for_light(
        cls, attributes: Iterable[Mapping[str, Any]], *, kelvin: tuple[int, int] = (2700, 6500)
    ) -> "GatewayCodec":
        """Build a lamp profile from Gateway device.attributes (plain dictionaries)."""
        items = {a["key"]: a for a in attributes if isinstance(a.get("key"), str)}
        levels = {}
        try:
            for name, key in (
                ("brightness", "light_brightness"),
                ("colour_temp", "light_colour_temp"),
            ):
                if key in items:
                    levels[name] = _range(items[key]["int_values"]["range"])
            if "light_colour" in items:
                hsv = items["light_colour"]["color_values"]
                for name, channel in (("hue", "h"), ("saturation", "s"), ("value", "v")):
                    levels[name] = _range(hsv[channel])
        except (KeyError, TypeError) as exc:
            raise MappingError("Incomplete light constraints") from exc
        device = Device.light(
            brightness="brightness" in levels,
            colour="value" in levels,
            colour_temp="colour_temp" in levels,
            kelvin=kelvin,
        )
        return cls(device, light_scale=LightScale(**levels))

    def read_reported(self, packets: Iterable[Mapping[str, Any]]) -> Report:
        """Read a heterogeneous Gateway report without weakening strict command validation."""
        readings: dict[str, Feature] = {}
        skipped = []
        events: list[Feature] = []
        for packet in packets:
            if not isinstance(packet, Mapping):
                skipped.append("<invalid>")
                continue
            key = packet.get("key")
            if str(packet.get("last_sync", "")).startswith(EPOCH_PREFIXES):
                skipped.append(str(key))
                continue
            kind = packet.get("type")
            if isinstance(kind, str):
                # Full Gateway records contain defaults for all the other protobuf fields.
                field = kind.lower() + "_value"
                if field in packet:
                    packet = {"key": key, "type": kind, field: packet[field]}
            if "type" not in packet:
                fields = [k for k in packet if isinstance(k, str) and k.endswith("_value")]
                if len(fields) == 1:
                    packet = {**packet, "type": fields[0].removesuffix("_value").upper()}
            raw = packet.get("integer_value")
            if (
                packet.get("type") == "INTEGER"
                and isinstance(raw, str)
                and re.fullmatch(r"-?[0-9]{1,19}", raw)
            ):
                packet = {**packet, "integer_value": int(raw)}
            try:
                feature = self.decode(packet)
            except MappingError:
                skipped.append(str(key))
                continue
            if feature.key in self.device.events:
                events.append(feature)
                continue
            if feature.key in readings or FEATURES[feature.key].usage == "command_only":
                skipped.append(str(key))
                continue
            readings[feature.key] = feature
        return Report(tuple(readings.values()), tuple(skipped), tuple(events))
