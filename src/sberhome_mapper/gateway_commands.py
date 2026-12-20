"""Ordered Gateway commands with caller-provided constructors for wire values."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from .gateway_climate import ClimateConfig, normalize_mode
from .gateway_openings import gateway_opening_profile
from .media import TV_SOURCES as TV_SOURCES
from .media import volume_percent

VacuumCommand = Literal["start", "pause", "stop", "return_to_base", "locate"]


def command_field(key: str, value: object) -> tuple[str, str, int | str] | None:
    """Map commands whose Gateway field or type differs from C2C."""
    if key in ("open_set", "open_left_set", "open_right_set"):
        if value == "stop":
            return key.removesuffix("set") + "state", "ENUM", "stop"
        return key, "INTEGER", 100 if value == "open" else 0
    if key in ("open_percentage", "open_left_percentage", "open_right_percentage") and isinstance(
        value, (int, float)
    ):
        return key.removesuffix("percentage") + "set", "INTEGER", int(value)
    if key == "volume":
        return "direction", "ENUM", str(value)
    if key == "vacuum_cleaner_command" and value == "return_to_dock":
        return key, "ENUM", "return_to_base"
    return None


@dataclass(frozen=True, slots=True)
class GatewayCommands[T]:
    """Build attribute lists for Gateway.

    The legacy device_id argument belongs to the surrounding request and must
    never be serialized into an individual attribute.
    """

    boolean: Callable[[str, bool], T]
    integer: Callable[[str, int], T]
    enum: Callable[[str, str], T]

    def _field(self, key: str, value: int | str) -> T:
        field, _, wire = command_field(key, value) or (key, "", value)
        return self.integer(field, wire) if isinstance(wire, int) else self.enum(field, wire)

    def power(self, *, device_id: str, is_on: bool) -> list[T]:
        return [self.boolean("on_off", is_on)]

    def switch(self, *, device_id: str, state_key: str = "on_off", is_on: bool) -> list[T]:
        return [self.boolean(state_key, is_on)]

    def select(self, *, device_id: str, key: str, option: str) -> list[T]:
        return [self.enum(key, option)]

    def button_press(
        self, *, device_id: str, key: str, command_value: str | None = None
    ) -> list[T]:
        if command_value is not None:
            return [self.enum(key, command_value)]
        return [self.boolean(key, True)]

    def number(self, *, device_id: str, key: str, value: float, scale: float = 1.0) -> list[T]:
        return [self.integer(key, int(value / scale) if scale else int(value))]

    def climate_command(self, *, key: str, value: object, config: ClimateConfig) -> list[T]:
        """Validate the entire action before emitting any Gateway attributes."""
        if key == "target_temperature" and isinstance(value, float) and value.is_integer():
            value = int(value)
        if key == "hvac_mode" and isinstance(value, str):
            value = normalize_mode(value)
        plan = config.profile().action(key, value)
        if plan is None:
            raise ValueError(f"Unsupported climate command {key}={value!r}")
        attrs: list[T] = []
        for field, wire in plan:
            if isinstance(wire, bool):
                attrs.append(self.boolean(field, wire))
            elif isinstance(wire, int):
                attrs.append(self.integer(field, wire))
            else:
                attrs.append(self.enum(field, wire))
        return attrs

    def climate_set_hvac_mode(
        self, *, device_id: str, hvac_mode: object, config: ClimateConfig
    ) -> list[T]:
        return self.climate_command(key="hvac_mode", value=hvac_mode, config=config)

    def climate_set_temperature(
        self, *, device_id: str, temperature: float, config: ClimateConfig
    ) -> list[T]:
        return self.climate_command(key="target_temperature", value=temperature, config=config)

    def climate_set_fan_mode(
        self, *, device_id: str, fan_mode: str, config: ClimateConfig
    ) -> list[T]:
        if not config.fan_modes:
            # Older callers supplied only the attribute name for this low-level builder.
            return [self.enum(config.fan_mode_key, fan_mode)]
        return self.climate_command(key="fan_mode", value=fan_mode, config=config)

    def fan_turn_on(self, *, device_id: str, preset_mode: str | None = None) -> list[T]:
        attrs = self.power(device_id=device_id, is_on=True)
        if preset_mode:
            attrs.extend(self.fan_preset(device_id=device_id, preset_mode=preset_mode))
        return attrs

    def fan_turn_off(self, *, device_id: str) -> list[T]:
        return self.power(device_id=device_id, is_on=False)

    def fan_preset(self, *, device_id: str, preset_mode: str) -> list[T]:
        return [self.enum("hvac_air_flow_power", preset_mode)]

    def humidifier_set_mode(self, *, device_id: str, mode: str) -> list[T]:
        return self.fan_preset(device_id=device_id, preset_mode=mode)

    def humidifier_set_humidity(self, *, device_id: str, humidity: int) -> list[T]:
        return [self.integer("hvac_humidity_set", int(humidity))]

    def cover_command(self, *, category: str, key: str, value: str | int) -> list[T]:
        """Resolve a supported operation before encoding the Gateway attribute."""
        operation = gateway_opening_profile(category).action(key, value)
        if operation is None:
            raise ValueError(f"{category}: unsupported {key} value {value!r}")
        return [self._field(*operation)]

    def cover_position(self, *, device_id: str, position: int) -> list[T]:
        return self.cover_command(category="curtain", key="open_percentage", value=position)

    def cover_stop(self, *, device_id: str) -> list[T]:
        return self.cover_command(category="curtain", key="open_set", value="stop")

    def tv_volume(self, *, device_id: str, volume_level: float) -> list[T]:
        return [self.integer("volume_int", volume_percent(volume_level))]

    def tv_volume_step(self, *, device_id: str, direction: str) -> list[T]:
        return [self._field("volume", direction)]

    def tv_mute(self, *, device_id: str, mute: bool) -> list[T]:
        return [self.boolean("mute", mute)]

    def tv_source(self, *, device_id: str, source: str) -> list[T]:
        return [self.enum("source", source)]

    def tv_custom_key(self, *, device_id: str, key: str) -> list[T]:
        return [self.enum("custom_key", key)]

    def tv_direction(self, *, device_id: str, direction: str) -> list[T]:
        return [self.enum("direction", direction)]

    def tv_channel(self, *, device_id: str, channel: int) -> list[T]:
        return [self.integer("channel_int", int(channel))]

    def vacuum(self, *, device_id: str, command: VacuumCommand) -> list[T]:
        return [self._field("vacuum_cleaner_command", command)]
