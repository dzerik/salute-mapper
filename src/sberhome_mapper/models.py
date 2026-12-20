"""Domain values use Celsius, amperes, watts, volts and HA brightness."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import isfinite

from .errors import MappingError as MappingError
from .modes import BASIC_MODES as BASIC_MODES
from .modes import C2C_MODES as C2C_MODES
from .modes import WIRE_MODES as WIRE_MODES
from .modes import FanModes as FanModes
from .modes import HVACMode as HVACMode
from .ranges import documented_bounds
from .spec import CATEGORIES, FEATURES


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


@dataclass(frozen=True, slots=True)
class Device:
    """A fixed selection of C2C features that a single device supports."""

    category: str
    features: frozenset[str]
    modes: tuple[HVACMode, ...] = ()
    fan: FanModes = FanModes()
    kelvin: tuple[int, int] = (2700, 6500)

    target: tuple[int, int, int] = (5, 50, 1)
    choices: tuple[tuple[str, tuple[str, ...]], ...] = ()
    limits: tuple[tuple[str, tuple[float, ...]], ...] = ()
    read_only: frozenset[str] = frozenset()

    @classmethod
    def for_category(
        cls,
        category: str,
        features: Iterable[str] | None = None,
        *,
        choices: Mapping[str, Iterable[str]] | None = None,
        limits: Mapping[str, tuple[float, ...]] | None = None,
        kelvin: tuple[int, int] = (2700, 6500),
    ) -> "Device":
        """Select actual optional keys, or the whole profile for a reference model.

        Choices and limits use C2C units and names. The constructor adds required keys.
        """
        if category not in CATEGORIES:
            raise MappingError(f"Unknown category {category!r}")
        spec = CATEGORIES[category]
        keys = spec.features if features is None else spec.required.union(features)
        options = {k: tuple(v) for k, v in (choices or {}).items()}
        ranges = {k: tuple(r) for k, r in (limits or {}).items()}
        for key, values in options.items():
            if (
                key not in keys
                or key not in spec.features
                or FEATURES[key].narrowing != "enum_subset"
                or not values
                or len(set(values)) != len(values)
                or not set(values) <= FEATURES[key].values
            ):
                raise MappingError(f"{key}: invalid enum subset")
        modes: tuple[HVACMode, ...] = ()
        fan = FanModes()
        if "hvac_work_mode" in keys:
            modes = tuple(WIRE_MODES[x] for x in options.pop("hvac_work_mode", tuple(WIRE_MODES)))
        if "hvac_air_flow_power" in keys:
            fan = FanModes(
                options.pop(
                    "hvac_air_flow_power", tuple(sorted(FEATURES["hvac_air_flow_power"].values))
                )
            )
        target = ranges.pop("hvac_temp_set", (5, 50, 1))
        if (
            ("hvac_temp_set" in (limits or {}) and "hvac_temp_set" not in keys)
            or len(target) != 3
            or any(type(v) is not int for v in target)
        ):
            raise MappingError("Invalid target temperature range")
        return cls(
            category,
            keys,
            modes,
            fan,
            kelvin,
            (int(target[0]), int(target[1]), int(target[2])),
            tuple(sorted(options.items())),
            tuple(sorted(ranges.items())),
        )

    def options(self, key: str) -> tuple[str, ...]:
        """Allowed enum values in the C2C vocabulary."""
        if key == "hvac_work_mode":
            return tuple(C2C_MODES[m] for m in self.modes)
        if key == "hvac_air_flow_power":
            return self.fan.values
        spec = FEATURES[key]
        return dict(self.choices).get(key, tuple(sorted(spec.values)))

    def __post_init__(self) -> None:
        if self.category not in CATEGORIES:
            raise MappingError(f"Unsupported category {self.category!r}")
        spec = CATEGORIES[self.category]
        if not spec.required <= self.features <= spec.features:
            raise MappingError(f"{self.category}: invalid or missing features")
        if not 0 < self.kelvin[0] < self.kelvin[1] or round(1_000_000 / self.kelvin[0]) <= round(
            1_000_000 / self.kelvin[1]
        ):
            raise MappingError("Invalid Kelvin range")
        bounds = documented_bounds(self.category, "hvac_temp_set")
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
        for group in spec.any_of:
            if not self.features.intersection(group):
                raise MappingError(f"{self.category}: need one of {sorted(group)}")
        for key, values in self.choices:
            if (
                key not in self.features
                or FEATURES[key].narrowing != "enum_subset"
                or not values
                or not set(values) <= FEATURES[key].values
            ):
                raise MappingError(f"{key}: invalid choices")
        for key, grid in self.limits:
            if key not in self.features or key in {
                "light_brightness",
                "light_colour_temp",
                "hvac_temp_set",
            }:
                raise MappingError(f"{key}: unsupported range")
            item = FEATURES[key]
            if (
                item.narrowing not in ("range_and_step", "range_only")
                or not item.bounds
                or len(grid) != (3 if item.type == "INTEGER" else 2)
            ):
                raise MappingError(f"{key}: invalid range")
            if not item.bounds[0] <= number(grid[0], key) <= number(grid[1], key) <= item.bounds[1]:
                raise MappingError(f"{key}: limits exceed specification")
            if len(grid) == 3 and (
                any(type(i) is not int for i in grid)
                or grid[2] <= 0
                or (grid[1] - grid[0]) % grid[2]
                or (item.narrowing != "range_and_step" and grid[2] % (item.step or 1))
            ):
                raise MappingError(f"{key}: invalid integer grid")

    @property
    def capabilities(self) -> frozenset[str]:
        return frozenset(k for k in self.features if FEATURES[k].writable) - self.read_only

    @property
    def events(self) -> frozenset[str]:
        return frozenset(
            k for k in self.features if FEATURES[k].usage == "event_only" or k.endswith("_event")
        )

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
        modes: tuple[HVACMode, ...] = BASIC_MODES,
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
        if command and (not spec.writable or key in self.read_only):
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
        elif spec.type == "ENUM":
            if (
                not isinstance(value, str)
                or not value
                or (value not in self.options(key) if spec.values else value != spec.example)
            ):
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
            if grid := dict(self.limits).get(key):
                wire = (
                    int(n * 10)
                    if key == "temperature"
                    else round(n * 1000)
                    if key == "current"
                    else round(n)
                    if spec.type == "INTEGER"
                    else n
                )
                if not grid[0] <= wire <= grid[1] or (
                    len(grid) == 3 and (wire - grid[0]) % grid[2]
                ):
                    raise MappingError(f"{key}: outside device limits")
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
            if not command and FEATURES[feature.key].usage in {"command_only", "event_only"}:
                raise MappingError(f"{feature.key}: not a state")
            seen.add(feature.key)
        if command and not result:
            raise MappingError("Empty command")
        if command:
            values = {item.key: item.value for item in result}
            for prefix in ("open_", "open_left_", "open_right_"):
                if prefix + "set" in values and prefix + "percentage" in values:
                    raise MappingError("Conflicting movement commands")
            if "unlock" in values and "reject_call" in values:
                raise MappingError("Conflicting intercom commands")
            if values.get("on_off") is False and len(result) > 1:
                raise MappingError("Conflicting off and update commands")
            if (
                "light_colour" in values
                and ("light_colour_temp" in values or values.get("light_mode") == "white")
            ) or ("light_colour_temp" in values and values.get("light_mode") == "colour"):
                raise MappingError("Conflicting light commands")
        return result
