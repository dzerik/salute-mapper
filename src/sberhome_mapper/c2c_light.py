"""C2C light conversion using the generated colour envelope."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from math import isfinite

from ._generated.value_envelope import COLOUR_COMPONENT_RANGES
from .capabilities import Capability, DeviceProfile, Property, ServiceCall

type Bounds = tuple[int, int]

HA_HUE_RANGE: tuple[float, float] = (0.0, 360.0)
"""Home Assistant hue scale, in degrees (``hs_color[0]``)."""

HA_SATURATION_RANGE: tuple[float, float] = (0.0, 100.0)
"""Home Assistant saturation scale, in percent (``hs_color[1]``)."""

HA_BRIGHTNESS_RANGE: tuple[float, float] = (0.0, 255.0)
"""Home Assistant brightness scale (``brightness`` attribute)."""

SBER_HUE_RANGE: tuple[int, int] = COLOUR_COMPONENT_RANGES["h"]
"""Documented inclusive bounds of ``colour_value.h``."""

SBER_SATURATION_RANGE: tuple[int, int] = COLOUR_COMPONENT_RANGES["s"]
"""Documented inclusive bounds of ``colour_value.s``."""

SBER_VALUE_RANGE: tuple[int, int] = COLOUR_COMPONENT_RANGES["v"]
"""Documented inclusive bounds of ``colour_value.v``.

Its floor is **not** zero: Sber documents ``v`` as starting at 100, so
"brightness 0" on the HA side still has to be published as the documented
minimum rather than as a bare 0."""


def linear(value: float, source: Bounds, target: Bounds) -> int:
    """Scale endpoints with nearest-integer rounding, including reversed targets."""
    delta = (value - source[0]) * (target[1] - target[0])
    return round(target[0] + delta / (source[1] - source[0]))


type Range = tuple[float, float]


def _component(value: float | None, source: Range, target: Range) -> int:
    """Clamp and rescale a single HSV component in the bridge's rounding order."""
    low, high = source
    bounded = max(low, min(high, 0.0 if value is None else value))
    ratio = (bounded - low) / (high - low)
    return round(target[0] + ratio * (target[1] - target[0]))


class ColorConverter:
    """Convert between Home Assistant HSV and the C2C colour envelope."""

    @staticmethod
    def ha_to_sber_hsv(
        ha_hue: float | None,
        ha_saturation: float | None,
        ha_brightness: float | None,
    ) -> tuple[int, int, int]:
        """Clamp out-of-range HA components before publishing the colour."""
        return (
            _component(ha_hue, HA_HUE_RANGE, SBER_HUE_RANGE),
            _component(ha_saturation, HA_SATURATION_RANGE, SBER_SATURATION_RANGE),
            _component(ha_brightness, HA_BRIGHTNESS_RANGE, SBER_VALUE_RANGE),
        )

    @staticmethod
    def sber_to_ha_hsv(
        sber_hue: float | None,
        sber_saturation: float | None,
        sber_value: float | None,
    ) -> tuple[int, int, int]:
        """Treat values below the C2C floor as fully dimmed."""
        return (
            _component(sber_hue, SBER_HUE_RANGE, HA_HUE_RANGE),
            _component(sber_saturation, SBER_SATURATION_RANGE, HA_SATURATION_RANGE),
            _component(sber_value, SBER_VALUE_RANGE, HA_BRIGHTNESS_RANGE),
        )


class LinearConverter:
    """Bidirectional linear interpolation converter between HA and Sber value ranges.

    Converts numeric values between two configurable ranges using linear
    interpolation. Supports optional range inversion (reversed mapping).

    Default ranges:
    - Sber side: 0-1000
    - HA side: 0-255

    Attributes:
        sber_side_min: Minimum value on the Sber side.
        sber_side_max: Maximum value on the Sber side.
        ha_side_min: Minimum value on the HA side.
        ha_side_max: Maximum value on the HA side.
        is_reversed: Whether the Sber range is inverted relative to the HA range.
    """

    def __init__(self) -> None:
        """Initialize with default ranges: Sber 0-1000, HA 0-255."""
        self.sber_side_min: int = 0
        self.sber_side_max: int = 1000
        self.ha_side_min: int = 0
        self.ha_side_max: int = 255
        self.is_reversed: bool = False

    def set_reversed(self, is_reversed: bool) -> None:
        """Set whether the conversion should reverse the direction.

        When reversed, the maximum Sber value maps to the minimum HA value
        and vice versa.

        Args:
            is_reversed: True to enable reversed mapping.
        """
        self.is_reversed = is_reversed

    def set_sber_limits(self, sber_side_min: int, sber_side_max: int) -> None:
        """Set the Sber-side value range.

        Args:
            sber_side_min: Minimum Sber value (must be less than max).
            sber_side_max: Maximum Sber value.

        Raises:
            ValueError: If sber_side_min >= sber_side_max.
        """
        if sber_side_min < sber_side_max:
            self.sber_side_min = sber_side_min
            self.sber_side_max = sber_side_max
        else:
            raise ValueError("sber_side_min must be less than sber_side_max")

    def set_ha_limits(self, ha_side_min: int, ha_side_max: int) -> None:
        """Set the HA-side value range.

        Args:
            ha_side_min: Minimum HA value (must be less than max).
            ha_side_max: Maximum HA value.

        Raises:
            ValueError: If ha_side_min >= ha_side_max.
        """
        if ha_side_min < ha_side_max:
            self.ha_side_min = ha_side_min
            self.ha_side_max = ha_side_max
        else:
            raise ValueError("ha_side_min must be less than ha_side_max")

    def sber_to_ha(self, sber_value: int | float) -> int:
        """Convert a Sber-side value to the corresponding HA-side value.

        Values outside the Sber range are clamped to HA min/max.

        Args:
            sber_value: Numeric value in Sber range.

        Returns:
            Rounded integer value in HA range.
        """
        if sber_value < self.sber_side_min:
            return self.ha_side_max if self.is_reversed else self.ha_side_min
        if sber_value > self.sber_side_max:
            return self.ha_side_min if self.is_reversed else self.ha_side_max
        source = (self.sber_side_min, self.sber_side_max)
        target = (self.ha_side_min, self.ha_side_max)
        return linear(sber_value, (source[1], source[0]) if self.is_reversed else source, target)

    def ha_to_sber(self, ha_value: int | float) -> int:
        """Convert an HA-side value to the corresponding Sber-side value.

        Values outside the HA range are clamped to Sber min/max.

        Args:
            ha_value: Numeric value in HA range.

        Returns:
            Rounded integer value in Sber range.
        """
        if ha_value < self.ha_side_min:
            return self.sber_side_min
        if ha_value > self.ha_side_max:
            return self.sber_side_max
        source = (self.ha_side_min, self.ha_side_max)
        target = (self.sber_side_min, self.sber_side_max)
        return linear(ha_value, (source[1], source[0]) if self.is_reversed else source, target)


COLOR_MODES = frozenset({"hs", "rgb", "rgbw", "rgbww", "xy"})
NON_DIMMABLE_MODES = frozenset({"onoff", "unknown"})
LIGHT_COMMANDS = ("on_off", "light_colour", "light_mode", "light_brightness", "light_colour_temp")
LIGHT_DEPENDENCIES = (("light_colour", "light_mode", "colour"),)
_BRIGHTNESS = (100, 900, 1)
_TEMPERATURE = (0, 1000, 1)


def light_features(modes: Iterable[str]) -> tuple[str, ...]:
    """Select the C2C lamp and LED strip controls from HA colour modes."""
    available = set(modes)
    keys = ["on_off"]
    if available & COLOR_MODES:
        keys.extend(("light_colour", "light_mode"))
    if available - NON_DIMMABLE_MODES:
        keys.append("light_brightness")
    if "color_temp" in available:
        keys.append("light_colour_temp")
    return tuple(keys)


def _valid_components(pair: object, size: int) -> bool:
    return (
        isinstance(pair, (tuple, list))
        and len(pair) == size
        and all(type(v) in (float, int) and isfinite(v) for v in pair)
    )


@dataclass(frozen=True, slots=True)
class LightSnapshot:
    """Retain the last useful readings across partial HA updates and power cycles."""

    modes: tuple[str, ...] = ()
    domain: str = "light"
    is_on: bool = False
    mode: str = "white"
    brightness: int | None = None
    hs: tuple[float, float] | None = None
    last_brightness: int = 0
    temperature: int | None = None
    last_temperature: int | None = None
    mireds: Bounds = (153, 500)
    kelvin: Bounds | None = None

    @property
    def brightness_converter(self) -> LinearConverter:
        """Map the dimmer to the C2C slider."""
        converter = LinearConverter()
        converter.set_sber_limits(*_BRIGHTNESS[:2])
        return converter

    @property
    def temperature_converter(self) -> LinearConverter:
        """Map mireds to the inverted C2C temperature scale."""
        converter = LinearConverter()
        converter.set_ha_limits(*self.mireds)
        converter.set_reversed(True)
        return converter

    def observe(
        self,
        *,
        is_on: bool,
        modes: Iterable[str],
        color_mode: str | None = None,
        brightness: int | None = None,
        hs: Sequence[float] | None = None,
        kelvin: int | None = None,
        mireds: int | None = None,
        kelvin_limits: tuple[int | None, int | None] = (None, None),
        mired_limits: tuple[int | None, int | None] = (None, None),
    ) -> LightSnapshot:
        """Prefer modern HA Kelvin attributes and keep known limits if both are missing."""
        bounds, native = self.mireds, self.kelvin
        low, high = kelvin_limits
        if low and high:
            cold, warm = round(1_000_000 / high), round(1_000_000 / low)
            if not 0 < cold < warm:
                raise ValueError(f"Unusable colour temperature range: {low}–{high} K")
            bounds, native = (cold, warm), (low, high)
        else:
            low, high = mired_limits
            if low is not None and high is not None:
                if not 0 < low < high:
                    raise ValueError(f"Unusable colour temperature range: {low}–{high} mired")
                bounds, native = (low, high), None
        mode = self.mode
        if color_mode is not None:
            mode = "colour" if color_mode in COLOR_MODES else "white"
        current = replace(
            self,
            modes=tuple(modes),
            is_on=is_on,
            mode=mode,
            brightness=brightness if brightness is not None else self.brightness,
            hs=(hs[0], hs[1]) if hs is not None and _valid_components(hs, 2) else self.hs,
            last_brightness=brightness or self.last_brightness,
            mireds=bounds,
            kelvin=native,
        )
        if kelvin is not None and kelvin > 0:
            mireds = round(1_000_000 / kelvin)
        temp = None
        if mireds is not None and mireds > 0:
            temp = current.temperature_converter.ha_to_sber(min(max(mireds, bounds[0]), bounds[1]))
        return replace(
            current,
            temperature=temp,
            last_temperature=self.last_temperature if temp is None else temp,
        )

    def _white(self, value: int) -> ServiceCall:
        mireds = self.temperature_converter.sber_to_ha(value)
        kelvin = int(1_000_000 / max(mireds, 1))
        if self.kelvin:
            kelvin = min(self.kelvin[1], max(self.kelvin[0], kelvin))
        return ServiceCall(self.domain, "turn_on", {"color_temp_kelvin": kelvin})

    def _mode(self, value: str) -> ServiceCall | None:
        if value == "colour":
            if self.hs is None:
                return None
            return ServiceCall(self.domain, "turn_on", {"hs_color": list(self.hs)})
        if "color_temp" in self.modes:
            return self._white(500 if self.last_temperature is None else self.last_temperature)
        if COLOR_MODES.intersection(self.modes):
            return ServiceCall(self.domain, "turn_on", {"hs_color": [0, 0]})
        return None

    def _colour(self, value: Sequence[float]) -> ServiceCall | None:
        if not _valid_components(value, 3):
            return None
        hue, sat, level = ColorConverter.sber_to_ha_hsv(value[0], value[1], value[2])
        data = {"hs_color": [hue, sat], "brightness": max(level, 1)}
        return ServiceCall(self.domain, "turn_on", data)

    def _power(self, value: bool) -> ServiceCall | None:
        if not isinstance(value, bool):
            return None
        return ServiceCall(self.domain, "turn_on" if value else "turn_off", {})

    def _brightness(self, value: int) -> ServiceCall:
        level = self.brightness_converter.sber_to_ha(value)
        return ServiceCall(self.domain, "turn_on", {"brightness": max(1, level)})

    def profile(self, extra: Iterable[str] = ()) -> DeviceProfile[ServiceCall]:
        """Resolve the advertised model, readings and HA actions including explicit overrides."""
        keys = set(light_features(self.modes)).union(extra)
        controls: list[Capability[ServiceCall]] = [Capability("on_off", self._power)]
        props = [Property("on_off", self.is_on)]
        if "light_colour" in keys:
            controls.append(Capability("light_colour", self._colour))
            hsv = None
            if self.hs is not None:
                hsv = ColorConverter.ha_to_sber_hsv(*self.hs, self.last_brightness)
            props.append(Property("light_colour", hsv))
        if "light_mode" in keys:
            controls.append(Capability("light_mode", self._mode, ("white", "colour")))
            props.append(Property("light_mode", self.mode))
        if "light_brightness" in keys:
            controls.append(Capability("light_brightness", self._brightness, limits=_BRIGHTNESS))
            level = self.brightness
            if level is not None:
                level = self.brightness_converter.ha_to_sber(level)
            props.append(Property("light_brightness", level))
        if "light_colour_temp" in keys:
            controls.append(Capability("light_colour_temp", self._white, limits=_TEMPERATURE))
            props.append(Property("light_colour_temp", self.last_temperature))
        return DeviceProfile(tuple(controls), tuple(props))

    def direct_action(self, key: str, value: object) -> ServiceCall | None:
        """Older MQTT models can send undeclared keys or values outside the slider."""
        if key == "light_brightness" and type(value) is int:
            return self._brightness(value)
        if key == "light_colour_temp" and type(value) is int:
            return self._white(value)
        return self.profile((key,)).action(key, value)
