"""C2C light conversion using the generated colour envelope."""

from __future__ import annotations

from ._generated.value_envelope import COLOUR_COMPONENT_RANGES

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
