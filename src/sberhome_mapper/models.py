"""Domain values use Celsius, amperes, watts, volts and HA brightness."""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from math import isfinite

from .spec import CATEGORIES, FEATURES


class MappingError(ValueError):
    """The input cannot be represented by this device or protocol."""


class HVACMode(StrEnum):
    COOL = "cool"
    HEAT = "heat"
    DRY = "dry"
    FAN_ONLY = "fan_only"
    AUTO = "auto"


@dataclass(frozen=True, slots=True)
class HSV:
    """Hue 0..360, saturation 0..100, HA brightness 1..255."""

    hue: float
    saturation: float
    brightness: int


@dataclass(frozen=True, slots=True)
class Feature:
    key: str
    value: bool | float | str | HSV


def number(value: object, key: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MappingError(f"{key}: expected a number")
    try:
        if isfinite(value):
            return float(value)
    except OverflowError:
        pass
    raise MappingError(f"{key}: expected a finite number")


_SPEEDS = {
    "auto": "auto",
    "low": "low",
    "min": "low",
    "medium": "medium",
    "mid": "medium",
    "high": "high",
    "turbo": "turbo",
    "strong": "turbo",
    "boost": "turbo",
    "max": "turbo",
    "quiet": "quiet",
    "silent": "quiet",
    "sleep": "quiet",
    "1": "quiet",
    "2": "low",
    "3": "medium",
    "4": "high",
    "5": "turbo",
}
_PRESETS = {"boost": "turbo", "sleep": "quiet"}


@dataclass(frozen=True, slots=True)
class FanModes:
    """Bind the cloud vocabulary to the exact HA mode or preset spelling."""

    modes: tuple[str, ...] = ()
    presets: tuple[str, ...] = ()

    @property
    def values(self) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                mapping[item.lower()]
                for items, mapping in ((self.modes, _SPEEDS), (self.presets, _PRESETS))
                for item in items
                if item.lower() in mapping
            )
        )

    def read(self, mode: str | None, preset: str | None = None) -> str | None:
        for active, items, mapping in (
            (preset, self.presets, _PRESETS),
            (mode, self.modes, _SPEEDS),
        ):
            if active and any(active.lower() == item.lower() for item in items):
                if speed := mapping.get(active.lower()):
                    return speed
        return None

    def action(self, speed: str) -> tuple[str, str, str]:
        for items, mapping, field in (
            (self.modes, _SPEEDS, "fan_mode"),
            (self.presets, _PRESETS, "preset_mode"),
        ):
            for item in items:
                if mapping.get(item.lower()) == speed:
                    return ("set_" + field, field, item)
        raise MappingError(f"Unsupported fan speed {speed!r}")


@dataclass(frozen=True, slots=True)
class Device:
    """A fixed selection of C2C features that a single device supports."""

    category: str
    features: frozenset[str]
    modes: tuple[HVACMode, ...] = ()
    fan: FanModes = FanModes()
    kelvin: tuple[int, int] = (2700, 6500)

    target: tuple[int, int, int] = (5, 50, 1)

    def __post_init__(self) -> None:
        if self.category not in {"light", "hvac_ac", "socket"}:
            raise MappingError(f"Unsupported category {self.category!r}")
        spec = CATEGORIES[self.category]
        if not spec.required <= self.features <= spec.features:
            raise MappingError(f"{self.category}: invalid or missing features")
        if not 0 < self.kelvin[0] < self.kelvin[1] or round(1_000_000 / self.kelvin[0]) <= round(
            1_000_000 / self.kelvin[1]
        ):
            raise MappingError("Invalid Kelvin range")
        bounds = FEATURES["hvac_temp_set"].bounds
        low, high, step = self.target
        if (
            not bounds
            or any(type(x) is not int for x in self.target)
            or not (bounds[0] <= low <= high <= bounds[1] and step > 0 and (high - low) % step == 0)
        ):
            raise MappingError("Invalid target temperature range")
        if any(not isinstance(m, HVACMode) for m in self.modes) or len(self.modes) != len(
            set(self.modes)
        ):
            raise MappingError("Invalid HVAC modes")
        if ("hvac_work_mode" in self.features) != bool(self.modes) or (
            "hvac_air_flow_power" in self.features
        ) != bool(self.fan.values):
            raise MappingError("Missing or orphaned climate options")
        if self.category == "hvac_ac" and self.features - {
            "online",
            "on_off",
            "temperature",
            "hvac_temp_set",
            "hvac_work_mode",
            "hvac_air_flow_power",
        }:
            raise MappingError("Unsupported climate feature")

    @property
    def capabilities(self) -> frozenset[str]:
        return frozenset(k for k in self.features if FEATURES[k].writable)

    @property
    def properties(self) -> frozenset[str]:
        return self.features - self.capabilities

    @classmethod
    def light(
        cls,
        *,
        brightness: bool = True,
        colour: bool = True,
        colour_temp: bool = True,
        kelvin: tuple[int, int] = (2700, 6500),
    ) -> "Device":
        keys = {"online", "on_off"}
        if brightness:
            keys.add("light_brightness")
        if colour:
            keys.update(("light_colour", "light_mode"))
        if colour_temp:
            keys.add("light_colour_temp")
        return cls("light", frozenset(keys), kelvin=kelvin)

    @classmethod
    def climate(
        cls,
        *,
        modes: tuple[HVACMode, ...] = tuple(HVACMode),
        fan_modes: tuple[str, ...] = (),
        presets: tuple[str, ...] = (),
        target: tuple[int, int, int] = (5, 50, 1),
    ) -> "Device":
        keys = {"on_off", "online", "temperature", "hvac_temp_set"}
        if modes:
            keys.add("hvac_work_mode")
        fan = FanModes(tuple(fan_modes), tuple(presets))
        if fan.values:
            keys.add("hvac_air_flow_power")
        return cls("hvac_ac", frozenset(keys), tuple(modes), fan, target=target)

    @classmethod
    def socket(
        cls,
        *,
        measurements: tuple[str, ...] = ("power", "current", "voltage"),
        child_lock: bool = False,
    ) -> "Device":
        if not set(measurements) <= {"power", "current", "voltage"}:
            raise MappingError("Unknown socket measurement")
        keys = {"online", "on_off", *measurements}
        if child_lock:
            keys.add("child_lock")
        return cls("socket", frozenset(keys))

    def validate(self, feature: Feature, *, command: bool = False) -> None:
        key, value = feature.key, feature.value
        if key not in self.features or key not in CATEGORIES[self.category].features:
            raise MappingError(f"{self.category}: unsupported feature {key}")
        spec = FEATURES[key]
        if command and not spec.writable:
            raise MappingError(f"{key}: read-only")
        if key == "hvac_work_mode":
            if value not in self.modes:
                raise MappingError(f"{key}: unavailable mode {value!r}")
        elif key == "hvac_air_flow_power":
            if value not in self.fan.values:
                raise MappingError(f"{key}: unsupported fan mode {value!r}")
        elif key == "light_colour":
            if not isinstance(value, HSV) or not (
                0 <= number(value.hue, key) <= 360
                and 0 <= number(value.saturation, key) <= 100
                and type(value.brightness) is int
                and 1 <= value.brightness <= 255
            ):
                raise MappingError(f"{key}: invalid HSV")
        elif key == "light_mode":
            if not isinstance(value, str) or value not in spec.values:
                raise MappingError(f"{key}: unknown mode")
        elif spec.type == "BOOL":
            if type(value) is not bool:
                raise MappingError(f"{key}: expected bool")
        elif spec.bounds is not None:
            n = number(value, key)
            low, high = spec.bounds
            if key == "temperature":
                low, high = low / 10, high / 10
            elif key == "current":
                low, high = low / 1000, high / 1000
            elif key == "hvac_temp_set":
                low, high, step = self.target
                if (n - low) % step:
                    raise MappingError(f"{key}: not aligned to step {step}")
            elif key == "light_brightness":
                low, high = 1, 255
            elif key == "light_colour_temp":
                low, high = self.kelvin
            if (
                key not in {"current", "temperature", "voltage", "power"}
                and spec.type == "INTEGER"
                and not n.is_integer()
            ):
                raise MappingError(f"{key}: expected whole number")
            if not low <= n <= high:
                raise MappingError(f"{key}: outside {low}..{high}")
        else:
            raise MappingError(f"{key}: unknown conversion")

    def checked(self, features: Iterable[Feature], *, command: bool) -> tuple[Feature, ...]:
        result = tuple(features)
        seen = set()
        for feature in result:
            if feature.key in seen:
                raise MappingError(f"Duplicate feature {feature.key}")
            self.validate(feature, command=command)
            seen.add(feature.key)
        if command and not result:
            raise MappingError("Empty command")
        if command:
            values = {item.key: item.value for item in result}
            if values.get("on_off") is False and len(result) > 1:
                raise MappingError("Conflicting off and update commands")
            if (
                "light_colour" in values
                and ("light_colour_temp" in values or values.get("light_mode") == "white")
            ) or ("light_colour_temp" in values and values.get("light_mode") == "colour"):
                raise MappingError("Conflicting light commands")
        return result
