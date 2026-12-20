"""Gateway lighting profiles and ordered commands for white and colour lamps."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import ceil
from typing import Any

from .capabilities import Capability, DeviceProfile, Property
from .records import desired_attribute, field, integer_value, reported_value

type Bounds = tuple[int, int]
type Colour = tuple[int, int, int]
type LightUpdate = dict[str, bool | str | int | Colour]
H_RANGE: Bounds = (0, 360)
S_RANGE: Bounds = (0, 100)
HA_BRIGHTNESS: Bounds = (1, 255)


def _bounds(limits: object) -> Bounds | None:
    low = integer_value(field(limits, "min"))
    high = integer_value(field(limits, "max"))
    return (low, high) if low is not None and high is not None else None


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

    @classmethod
    def from_attributes(
        cls, attributes: Iterable[Any] | None, image_set_type: str | None = None
    ) -> LightConfig:
        """Read Gateway feature descriptors without importing the cloud client."""
        ranges: dict[str, Bounds] = {}
        options: dict[str, tuple[str, ...]] = {}
        for attr in attributes or ():
            if attr is None:
                continue
            key = field(attr, "key")
            if key in ("light_brightness", "light_colour_temp"):
                if bounds := _bounds(field(field(attr, "int_values"), "range")):
                    ranges.setdefault(key, bounds)
            elif key == "light_colour":
                color = field(attr, "color_values")
                channels = {k: b for k in "hsv" if (b := _bounds(field(color, k)))}
                if len(channels) == 3:
                    for channel, pair in channels.items():
                        ranges.setdefault(channel, pair)
            elif key in ("light_mode", "light_scene") and (enum := field(attr, "enum_values")):
                options.setdefault(key, tuple(field(enum, "values") or ()))
        defaults = cls()
        return cls(
            brightness_range=ranges.get("light_brightness", defaults.brightness_range),
            color_temp_range=ranges.get("light_colour_temp", defaults.color_temp_range),
            real_color_temp_range=kelvin_range(image_set_type),
            color_h_range=ranges.get("h", defaults.color_h_range),
            color_s_range=ranges.get("s", defaults.color_s_range),
            color_v_range=ranges.get("v", defaults.color_v_range),
            has_brightness="light_brightness" in ranges,
            has_color_temp="light_colour_temp" in ranges,
            has_colour="h" in ranges,
            light_modes=options.get("light_mode", ()),
            scene_options=options.get("light_scene", ()),
        )

    @property
    def color_modes(self) -> tuple[str, ...]:
        """Only offer standalone dimming when there is no colour mode."""
        modes = []
        if self.has_color_temp and (not self.light_modes or "white" in self.light_modes):
            modes.append("color_temp")
        if self.has_colour and (not self.light_modes or "colour" in self.light_modes):
            modes.append("hs")
        return tuple(modes) or (("brightness",) if self.has_brightness else ("onoff",))

    def profile(
        self,
        state: Mapping[str, Any] | None = None,
        *,
        brightness: int | None = None,
    ) -> DeviceProfile[LightUpdate]:
        """Bind capabilities to the current colour and optional simultaneous dimming."""
        current = state or {}
        modes = self.color_modes
        active = "hs" if current.get("light_mode") == "colour" else "color_temp"
        props = [
            Property("is_on", current.get("is_on")),
            Property("color_mode", active if active in modes else modes[0], options=modes),
        ]
        controls: list[Capability[LightUpdate]] = [
            Capability("on_off", lambda v: {"on_off": v} if isinstance(v, bool) else None)
        ]

        def update(**kwargs: Any) -> LightUpdate:
            return light_command(self, is_on=True, current_state=current, **kwargs)

        def set_hs(value: object) -> LightUpdate | None:
            if not isinstance(value, (tuple, list)) or len(value) != 2:
                return None
            hue, saturation = value
            if not all(type(v) in (float, int) for v in value):
                return None
            if not 0 <= hue <= 360 or not 0 <= saturation <= 100:
                return None
            return update(hs_color=(hue, saturation), brightness=brightness)

        if "onoff" not in modes:
            controls.append(
                Capability("brightness", lambda v: update(brightness=v), limits=(1, 255, 1))
            )
            props.append(Property("brightness", current.get("brightness")))
        if "hs" in modes:
            controls.append(Capability("hs_color", set_hs))
            props.append(Property("hs_color", current.get("hs_color")))
        if "color_temp" in modes:
            controls.append(
                Capability(
                    "color_temp_kelvin",
                    lambda v: update(color_temp_kelvin=v, brightness=brightness),
                    limits=(*self.real_color_temp_range, 1),
                )
            )
            props.append(Property("color_temp_kelvin", current.get("color_temp_kelvin")))
        if "white" in self.light_modes and "onoff" not in modes:
            controls.append(Capability("white", lambda v: update(white=v), limits=(1, 255, 1)))
        if "scene" in self.light_modes:
            scene = current.get("reported_scene")
            if current.get("reported_mode") != "scene" or scene not in self.scene_options:
                scene = None
            props.append(Property("effect", scene))
            if self.scene_options:
                controls.append(
                    Capability(
                        "effect",
                        lambda v: {"light_mode": "scene", "light_scene": v, "on_off": True},
                        options=self.scene_options,
                    )
                )
        return DeviceProfile(tuple(controls), tuple(props))

    def command(
        self,
        *,
        is_on: bool,
        brightness: int | None = None,
        hs_color: tuple[float, float] | None = None,
        color_temp_kelvin: int | None = None,
        white: int | None = None,
        effect: str | None = None,
        current_state: Mapping[str, Any] | None = None,
    ) -> LightUpdate:
        """Plan one ordered update, checking the whole request before sending it."""
        profile = self.profile(current_state, brightness=brightness)
        if not is_on:
            return {"on_off": False}
        if effect and (scene := profile.action("effect", effect)):
            return scene
        if brightness == 0 and type(brightness) is int:
            return {"on_off": False}
        if brightness is not None and (type(brightness) is not int or not 1 <= brightness <= 255):
            raise ValueError(f"Invalid light brightness {brightness!r}")
        for key, value in (
            ("hs_color", hs_color),
            ("color_temp_kelvin", color_temp_kelvin),
            ("white", white),
            ("brightness", brightness),
        ):
            if value is not None:
                plan = profile.action(key, value)
                if plan is None:
                    raise ValueError(f"Unsupported light command {key}={value!r}")
                return plan
        return {"on_off": True}


@dataclass(frozen=True, slots=True)
class Indicator:
    """The account LED uses percent brightness and retains its colour when turned off."""

    hue: int
    saturation: int
    percent: int

    @property
    def brightness(self) -> int:
        """Convert percent to the HA brightness scale including zero."""
        return min(255, max(0, ceil(self.percent * 255 / 100)))

    def command(
        self,
        *,
        is_on: bool,
        hs_color: tuple[float, float] | None = None,
        brightness: int | None = None,
    ) -> Colour:
        """Keep unchanged channels and restore full brightness when waking from zero."""
        if not is_on:
            return self.hue, self.saturation, 0
        hue, sat = hs_color or (self.hue, self.saturation)
        percent = self.percent or 100
        if brightness is not None:
            percent = min(100, max(1, ceil(brightness * 100 / 255)))
        return int(hue), int(sat), percent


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


def light_config_from_device(dto: object) -> LightConfig:
    """Read both raw Gateway metadata and typed device attributes."""
    return LightConfig.from_attributes(field(dto, "attributes"), field(dto, "image_set_type"))


def _desired_int(dto: object, key: str) -> int | None:
    # Some lamps send type=STRING with an empty string but a valid integer (issue #10).
    return integer_value(field(desired_attribute(dto, key), "integer_value"))


def _desired_enum(dto: object, key: str) -> str | None:
    attr = desired_attribute(dto, key)
    return field(attr, "enum_value") or field(attr, "string_value") or None


def _desired_bool(dto: object, key: str) -> bool | None:
    value = field(desired_attribute(dto, key), "bool_value")
    return value if isinstance(value, bool) else None


def _desired_color(dto: object, key: str) -> Any:
    return field(desired_attribute(dto, key), "color_value")


def _colour_channels(colour: object) -> Colour | None:
    if colour is None:
        return None
    h, s, v = (
        integer_value(
            field(colour, short) if field(colour, short) is not None else field(colour, long)
        )
        for short, long in zip("hsv", ("hue", "saturation", "brightness"), strict=True)
    )
    return (h, s, v) if h is not None and s is not None and v is not None else None


def light_state_from_device(dto: object, config: LightConfig) -> dict[str, Any]:
    """Use desired levels and colour but require a reported mode for the active scene."""
    state = light_state(
        config,
        is_on=_desired_bool(dto, "on_off"),
        mode=_desired_enum(dto, "light_mode"),
        brightness=_desired_int(dto, "light_brightness"),
        colour=_colour_channels(_desired_color(dto, "light_colour")),
        temperature=_desired_int(dto, "light_colour_temp"),
    )
    profile = config.profile(
        {
            **state,
            "reported_mode": reported_value(dto, "light_mode"),
            "reported_scene": reported_value(dto, "light_scene"),
        }
    )
    return {**state, **profile.read()}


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
