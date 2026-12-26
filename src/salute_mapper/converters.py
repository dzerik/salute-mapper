"""Wire ranges differ between Gateway devices and C2C models."""

from dataclasses import dataclass

from .c2c_light import ColorConverter
from .c2c_light import linear as linear
from .gateway_light import H_RANGE as HUE
from .gateway_light import HA_BRIGHTNESS as HA_BRIGHTNESS
from .gateway_light import S_RANGE as SATURATION
from .gateway_light import Bounds as Bounds
from .gateway_light import level, scale
from .models import HSV, MappingError
from .spec import COLOUR_RANGES

C2C_BRIGHTNESS: Bounds = (100, 900)
C2C_TEMP: Bounds = (0, 1000)


def checked(value: object, bounds: Bounds) -> int:
    if type(value) is not int or not bounds[0] <= value <= bounds[1]:
        raise MappingError(f"Expected integer within {bounds}, got {value!r}")
    return value


def _scale(value: float, source: Bounds, target: Bounds) -> int:
    return max(target[0], scale(value, source, target))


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
            return level(checked(value, limits), limits, decode=True)
        return level(value, limits)


def encode_hsv(colour: HSV, scale: LightScale | None = None) -> dict[str, int]:
    if scale:
        return {
            "h": _scale(colour.hue, HUE, scale.hue),
            "s": _scale(colour.saturation, SATURATION, scale.saturation),
            "v": scale.level(colour.brightness, hsv=True),
        }
    h, s, v = ColorConverter.ha_to_sber_hsv(colour.hue, colour.saturation, colour.brightness)
    return {"h": h, "s": s, "v": v}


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
    hue, saturation, brightness = ColorConverter.sber_to_ha_hsv(
        checked(h, COLOUR_RANGES["h"]),
        checked(s, COLOUR_RANGES["s"]),
        checked(v, COLOUR_RANGES["v"]),
    )
    return HSV(hue, saturation, max(1, brightness))
