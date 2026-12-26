"""Sber C2C model and nested MQTT state values."""

import re
from collections.abc import Iterable, Mapping
from typing import Any

from ..converters import C2C_BRIGHTNESS, c2c_white, checked, decode_hsv, encode_hsv, linear
from ..models import C2C_MODES as _MODES
from ..models import HSV, Feature, HVACMode, MappingError, number
from ..models import WIRE_MODES as _REVERSE
from ..spec import FEATURES
from .base import Codec, Packet, pack, unpack


class C2CCodec(Codec):
    def _checked_command(self, features: Iterable[Feature]) -> tuple[Feature, ...]:
        batch = super()._checked_command(features)
        # Device.validate has already checked any explicit model grid.
        limits = dict(self.device.limits)
        for feature in batch:
            spec = FEATURES[feature.key]
            if (
                feature.key not in limits
                and spec.step
                and spec.step > 1
                and spec.bounds
                and (number(feature.value, feature.key) - spec.bounds[0]) % spec.step
            ):
                raise MappingError(f"{feature.key}: expected step {spec.step}")
        return batch

    def _encode(self, feature: Feature) -> Packet:
        key = feature.key
        value: object = feature.value
        kind = FEATURES[key].type
        if key == "light_colour" and isinstance(value, HSV):
            value = encode_hsv(value)
        elif key == "light_brightness":
            value = linear(number(value, key), (0, 255), C2C_BRIGHTNESS)
        elif key == "light_colour_temp":
            value = c2c_white(int(number(value, key)), self.device.kelvin)
        elif key == "hvac_work_mode":
            value = _MODES[HVACMode(str(value))]
        elif key == "temperature":
            scaled = number(value, key) * 10
            value = round(scaled) if self.device.category == "sensor_air" else int(scaled)
        elif key in ("power", "voltage"):
            value = round(number(value, key))
        elif key == "current":
            value = round(number(value, key) * 1000)
        if kind == "INTEGER":
            value = str(int(number(value, key)))
        return {"key": key, "value": pack(kind, value)}

    def _decode(self, key: str, packet: Mapping[str, Any]) -> Feature:
        payload = packet.get("value")
        if not isinstance(payload, Mapping):
            raise MappingError(f"{key}: missing value")
        kind, raw = unpack(payload)
        if kind != FEATURES[key].type:
            raise MappingError(f"{key}: invalid type {kind}")
        if kind == "INTEGER":
            if not isinstance(raw, str) or not re.fullmatch(r"-?[0-9]{1,19}", raw):
                raise MappingError(f"{key}: expected integer string")
            n = int(raw)
            if key == "light_brightness":
                return Feature(
                    key, max(1, linear(checked(n, C2C_BRIGHTNESS), C2C_BRIGHTNESS, (0, 255)))
                )
            if key == "light_colour_temp":
                return Feature(key, c2c_white(n, self.device.kelvin, decode=True))
            if key == "current":
                return Feature(key, n / 1000)
            return Feature(key, n / 10 if key == "temperature" else n)
        if key == "hvac_work_mode" and isinstance(raw, str) and raw in _REVERSE:
            return Feature(key, _REVERSE[raw])
        if key == "light_colour":
            return Feature(key, decode_hsv(raw))
        if kind == "FLOAT":
            # These two function pages quote decimal readings despite the numeric envelope.
            if (
                key in {"hcho_float", "tvoc_float"}
                and isinstance(raw, str)
                and re.fullmatch(r"[0-9]{1,8}\.[0-9]{1,12}", raw)
            ):
                raw = float(raw)
            return Feature(key, number(raw, key))
        if key == "source" and isinstance(raw, str):
            return Feature(key, raw.casefold())
        if kind == "ENUM" and key != "hvac_work_mode" and isinstance(raw, str):
            return Feature(key, raw)
        if kind == "BOOL" and isinstance(raw, bool):
            return Feature(key, raw)
        raise MappingError(f"{key}: invalid {kind} value")

    def model(self) -> Packet:
        """Return the feature part of a C2C model, without vendor identity."""
        allowed: Packet = {}
        if "light_brightness" in self.device.features:
            low, high = C2C_BRIGHTNESS
            allowed["light_brightness"] = {
                "type": "INTEGER",
                "integer_values": {"min": str(low), "max": str(high), "step": "1"},
            }
        if "hvac_temp_set" in self.device.features:
            low, high, step = self.device.target
            allowed["hvac_temp_set"] = {
                "type": "INTEGER",
                "integer_values": {"min": str(low), "max": str(high), "step": str(step)},
            }
        for key in sorted(self.device.features):
            spec = FEATURES[key]
            if spec.narrowing == "enum_subset" or key == "light_mode":
                allowed[key] = {
                    "type": "ENUM",
                    "enum_values": {"values": list(self.device.options(key))},
                }
        for key, grid in self.device.limits:
            if len(grid) == 2:
                allowed[key] = {"type": "FLOAT", "float_values": {"min": grid[0], "max": grid[1]}}
            else:
                allowed[key] = {
                    "type": "INTEGER",
                    "integer_values": dict(
                        zip(("min", "max", "step"), map(str, grid), strict=True)
                    ),
                }
        return {
            "category": self.device.category,
            "features": sorted(self.device.features),
            "allowed_values": allowed,
        }
