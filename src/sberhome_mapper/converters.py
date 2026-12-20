"""Wire ranges differ between Gateway devices and C2C models."""

from dataclasses import dataclass
from math import ceil, floor

from .models import HSV, MappingError
from .spec import COLOUR_RANGES

type Bounds = tuple[int, int]
HUE: Bounds = (0, 360)
SATURATION: Bounds = (0, 100)
HA_BRIGHTNESS: Bounds = (1, 255)
C2C_BRIGHTNESS: Bounds = (100, 900)
C2C_TEMP: Bounds = (0, 1000)


def checked(value: object, bounds: Bounds) -> int:
    if type(value) is not int or not bounds[0] <= value <= bounds[1]:
        raise MappingError(f"Expected integer within {bounds}, got {value!r}")
    return value


def linear(value: float, source: Bounds, target: Bounds) -> int:
    """Scale endpoints with nearest-integer rounding, including reversed targets."""
    return round(
        target[0] + (value - source[0]) * (target[1] - target[0]) / (source[1] - source[0])
    )


def _bins(value: float, source: Bounds, target: Bounds) -> float:
    """Inclusive discrete ranges as used by the Gateway HA adapter."""
    return (
        target[0]
        - 1
        + (value - source[0] + 1) * (target[1] - target[0] + 1) / (source[1] - source[0] + 1)
    )


def _scale(value: float, source: Bounds, target: Bounds) -> int:
    return max(target[0], floor(_bins(value, source, target)))


def _mired(kelvin: int) -> int:
    return round(1_000_000 / kelvin)


def c2c_white(value: int, kelvin: Bounds, *, decode: bool = False) -> int:
    warm, cold = map(_mired, kelvin)
    if decode:
        mired = linear(checked(value, C2C_TEMP), C2C_TEMP, (warm, cold))
        if mired == warm:
            return kelvin[0]
        if mired == cold:
            return kelvin[1]
        return _mired(mired)
    return linear(_mired(value), (warm, cold), C2C_TEMP)


@dataclass(frozen=True, slots=True)
class LightScale:
    """Per-device ranges advertised by a Gateway light."""

    brightness: Bounds = (1, 255)
    colour_temp: Bounds = (0, 100)
    hue: Bounds = HUE
    saturation: Bounds = SATURATION
    value: Bounds = (1, 100)

    def __post_init__(self) -> None:
        for limits in (self.brightness, self.colour_temp, self.hue, self.saturation, self.value):
            if not all(type(x) is int for x in limits) or not 0 <= limits[0] < limits[1]:
                raise MappingError(f"Invalid light range {limits}")

    def white(self, value: int, kelvin: Bounds, *, decode: bool = False) -> int:
        if decode:
            return _scale(checked(value, self.colour_temp), self.colour_temp, kelvin)
        return _scale(value, kelvin, self.colour_temp)

    def level(self, value: int, *, decode: bool = False, hsv: bool = False) -> int:
        limits = self.value if hsv else self.brightness
        if decode:
            return max(1, round(_bins(checked(value, limits), limits, HA_BRIGHTNESS)))
        return ceil(_bins(value, HA_BRIGHTNESS, limits))


def encode_hsv(colour: HSV, scale: LightScale | None = None) -> dict[str, int]:
    if scale:
        return {
            "h": _scale(colour.hue, HUE, scale.hue),
            "s": _scale(colour.saturation, SATURATION, scale.saturation),
            "v": scale.level(colour.brightness, hsv=True),
        }
    return {
        "h": linear(colour.hue, HUE, COLOUR_RANGES["h"]),
        "s": linear(colour.saturation, SATURATION, COLOUR_RANGES["s"]),
        "v": linear(colour.brightness, (0, 255), COLOUR_RANGES["v"]),
    }


def decode_hsv(raw: object, scale: LightScale | None = None) -> HSV:
    if not isinstance(raw, dict) or set(raw) != {"h", "s", "v"}:
        raise MappingError("Expected h, s, v")
    h, s, v = raw["h"], raw["s"], raw["v"]
    if scale:
        return HSV(
            _scale(checked(h, scale.hue), scale.hue, HUE),
            _scale(checked(s, scale.saturation), scale.saturation, SATURATION),
            scale.level(v, hsv=True, decode=True),
        )
    return HSV(
        linear(checked(h, COLOUR_RANGES["h"]), COLOUR_RANGES["h"], HUE),
        linear(checked(s, COLOUR_RANGES["s"]), COLOUR_RANGES["s"], SATURATION),
        max(1, linear(checked(v, COLOUR_RANGES["v"]), COLOUR_RANGES["v"], (0, 255))),
    )
