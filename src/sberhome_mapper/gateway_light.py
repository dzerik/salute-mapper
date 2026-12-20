"""Gateway lighting profiles and ordered commands for white and colour lamps."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import ceil
from typing import Any

type Bounds = tuple[int, int]
type Colour = tuple[int, int, int]
H_RANGE: Bounds = (0, 360)
S_RANGE: Bounds = (0, 100)
HA_BRIGHTNESS: Bounds = (1, 255)


@dataclass(slots=True, frozen=True)
class LightConfig:
    """Per-device light scaling config — извлекается один раз из DeviceDto.attributes.

    Используется как для read state (sber→ha), так и для build command (ha→sber).
    """

    brightness_range: tuple[int, int] = (1, 255)
    color_temp_range: tuple[int, int] = (0, 100)
    real_color_temp_range: tuple[int, int] = (2700, 6500)
    color_h_range: tuple[int, int] = (0, 360)
    color_s_range: tuple[int, int] = (0, 100)
    color_v_range: tuple[int, int] = (1, 100)
    has_brightness: bool = False
    has_color_temp: bool = False
    has_colour: bool = False
    light_modes: tuple[str, ...] = ()
    # Значения enum атрибута light_scene — встроенные сцены устройства.
    # Используются HA-слоем как effect_list для light-платформы.
    scene_options: tuple[str, ...] = ()


def kelvin_range(image_set_type: str | None) -> tuple[int, int]:
    """Per-device-type color_temp Kelvin range.

    LED-strip Sber поддерживает шире (2000..6500), обычный bulb — 2700..6500.
    """
    if image_set_type and "ledstrip" in image_set_type:
        return (2000, 6500)
    return (2700, 6500)


def _bins(value: float, source: Bounds, target: Bounds) -> float:
    return (value - source[0] + 1) * (target[1] - target[0] + 1) / (source[1] - source[0] + 1) + (
        target[0] - 1
    )


def scale(value: float, source: Bounds, target: Bounds) -> int:
    """Map inclusive integer ranges with the same floor division as Home Assistant."""
    return int(
        (value - (source[0] - 1)) * (target[1] - target[0] + 1) // (source[1] - source[0] + 1)
        + (target[0] - 1)
    )


def level(value: int, limits: Bounds, *, decode: bool = False) -> int:
    """Map HA brightness using the lamp's native V or white range."""
    if decode:
        return min(255, max(1, round(_bins(value, limits, HA_BRIGHTNESS))))
    return ceil(_bins(value, HA_BRIGHTNESS, limits))


def light_state(
    config: LightConfig,
    *,
    is_on: bool | None,
    mode: str | None,
    brightness: int | None,
    colour: Colour | None,
    temperature: int | None,
) -> dict[str, Any]:
    """Decode a Gateway lamp, ignoring the spurious zero V reported by some Beken bulbs."""
    decoded = None
    if mode == "colour" and colour is not None and colour[2] > 0:
        decoded = level(colour[2], config.color_v_range, decode=True)
    elif brightness is not None:
        decoded = level(brightness, config.brightness_range, decode=True)
    hs = None
    if colour is not None:
        hs = (
            scale(colour[0], config.color_h_range, H_RANGE),
            scale(colour[1], config.color_s_range, S_RANGE),
        )
    kelvin = None
    if temperature is not None and config.has_color_temp:
        kelvin = scale(temperature, config.color_temp_range, config.real_color_temp_range)
    return dict(
        is_on=is_on, brightness=decoded, hs_color=hs, color_temp_kelvin=kelvin, light_mode=mode
    )


def light_command(
    config: LightConfig,
    *,
    is_on: bool,
    brightness: int | None = None,
    hs_color: tuple[float, float] | None = None,
    color_temp_kelvin: int | None = None,
    white: int | None = None,
    current_state: Mapping[str, Any] | None = None,
) -> dict[str, bool | str | int | Colour]:
    """Build an ordered Gateway update, retaining brightness on colour changes."""
    state = current_state or {}
    coloured = state.get("light_mode") == "colour"
    updates: dict[str, bool | str | int | Colour] = {"on_off": is_on}

    def colour(hs: tuple[float, float], intensity: int) -> Colour:
        return (
            scale(hs[0], H_RANGE, config.color_h_range),
            scale(hs[1], S_RANGE, config.color_s_range),
            level(intensity, config.color_v_range),
        )

    if hs_color is not None:
        intensity = brightness if brightness is not None else state.get("brightness")
        # Repeating the mode can reset the colour on Beken firmware.
        if not coloured:
            updates["light_mode"] = "colour"
        updates["light_colour"] = colour(hs_color, 255 if intensity is None else intensity)
    elif color_temp_kelvin is not None:
        updates["light_mode"] = "white"
        updates["light_colour_temp"] = max(
            0, scale(color_temp_kelvin, config.real_color_temp_range, config.color_temp_range)
        )
    elif white is not None:
        updates["light_mode"] = "white"
        brightness = white
    elif brightness is not None and coloured:
        updates["light_mode"] = "colour"
        updates["light_colour"] = colour(state.get("hs_color") or (0, 0), brightness)
        return updates
    if brightness is not None:
        updates["light_brightness"] = level(brightness, config.brightness_range)
    return updates
