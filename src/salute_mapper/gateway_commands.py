"""Ordered Gateway commands with caller-provided constructors for wire values."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from .capabilities import DeviceProfile
from .gateway_climate import ClimateConfig, normalize_mode
from .gateway_openings import gateway_opening_profile
from .gateway_profiles import Plan, feature_profile, primary_profile
from .gateway_profiles import command_field as command_field
from .media import TV_SOURCES as TV_SOURCES

VacuumCommand = Literal["start", "pause", "stop", "return_to_base", "return_to_dock", "locate"]


@dataclass(frozen=True, slots=True)
class GatewayCommands[T]:
    """Build attribute lists for Gateway.

    The legacy device_id argument belongs to the surrounding request and must
    never be serialized into an individual attribute.
    """

    boolean: Callable[[str, bool], T]
    integer: Callable[[str, int], T]
    enum: Callable[[str, str], T]
    validation_error: Callable[[str], Exception] = ValueError
    floating: Callable[[str, float], T] | None = None

    def _field(self, key: str, value: int | str) -> T:
        field, _, wire = command_field(key, value) or (key, "", value)
        return self.integer(field, wire) if isinstance(wire, int) else self.enum(field, wire)

    def _emit(self, plan: Plan) -> list[T]:
        attrs: list[T] = []
        for field, wire in plan:
            if isinstance(wire, bool):
                attrs.append(self.boolean(field, wire))
            elif isinstance(wire, int):
                attrs.append(self.integer(field, wire))
            elif isinstance(wire, float):
                if self.floating is None:
                    raise self.validation_error(f"Missing FLOAT encoder for {field}")
                attrs.append(self.floating(field, wire))
            else:
                attrs.append(self.enum(field, wire))
        return attrs

    def _action(self, profile: DeviceProfile[Plan], key: str, value: object) -> Plan:
        if isinstance(value, float) and value.is_integer() and key in profile.limits:
            value = int(value)
        plan = profile.action(key, value)
        if plan is None:
            raise self.validation_error(f"Unsupported Gateway command {key}={value!r}")
        return plan

    def _primary(self, category: str, key: str, value: object) -> list[T]:
        return self._emit(self._action(primary_profile(category), key, value))

    def power(self, *, device_id: str, is_on: bool) -> list[T]:
        return self._primary("socket", "on_off", is_on)

    def switch(self, *, device_id: str, state_key: str = "on_off", is_on: bool) -> list[T]:
        if state_key == "on_off":
            return self.power(device_id=device_id, is_on=is_on)
        profile = feature_profile(state_key, platform="switch")
        if profile.capabilities:
            return self._emit(self._action(profile, state_key, is_on))
        return [self.boolean(state_key, is_on)]

    def select(
        self, *, device_id: str, key: str, option: str, options: tuple[str, ...] | None = None
    ) -> list[T]:
        profile = feature_profile(key, platform="select", options=options)
        if profile.capabilities:
            return self._emit(self._action(profile, key, option))
        return [self.enum(key, option)]

    def button_press(
        self, *, device_id: str, key: str, command_value: str | None = None
    ) -> list[T]:
        if command_value is not None:
            return [self.enum(key, command_value)]
        profile = feature_profile(key, platform="button")
        if profile.capabilities:
            return self._emit(self._action(profile, key, True))
        return [self.boolean(key, True)]

    def number(self, *, device_id: str, key: str, value: float, scale: float = 1.0) -> list[T]:
        profile = feature_profile(key, platform="number", scale=scale)
        if profile.capabilities:
            return self._emit(self._action(profile, key, value))
        return [self.integer(key, int(value / scale) if scale else int(value))]

    def climate_command(self, *, key: str, value: object, config: ClimateConfig) -> list[T]:
        """Validate the entire action before emitting any Gateway attributes."""
        if key == "hvac_mode" and isinstance(value, str):
            value = normalize_mode(value)
        return self._emit(self._action(config.profile(), key, value))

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

    @staticmethod
    def _fan_profile(category: str | None) -> DeviceProfile[Plan]:
        # Legacy callers supply only a device ID and may use vendor-specific presets.
        if category is None:
            return primary_profile("hvac_fan", fan_presets=())
        return primary_profile(category)

    def fan_turn_on(
        self,
        *,
        device_id: str,
        preset_mode: str | None = None,
        category: str | None = None,
    ) -> list[T]:
        """Validate the preset before constructing either attribute of the batch."""
        profile = self._fan_profile(category)
        plan = self._action(profile, "on_off", True)
        if preset_mode:
            plan += self._action(profile, "preset_mode", preset_mode)
        return self._emit(plan)

    def fan_turn_off(self, *, device_id: str) -> list[T]:
        return self._primary("hvac_fan", "on_off", False)

    def fan_preset(
        self, *, device_id: str, preset_mode: str, category: str | None = None
    ) -> list[T]:
        return self._emit(self._action(self._fan_profile(category), "preset_mode", preset_mode))

    def humidifier_set_mode(self, *, device_id: str, mode: str) -> list[T]:
        return self._primary("hvac_humidifier", "mode", mode)

    def humidifier_set_humidity(self, *, device_id: str, humidity: int) -> list[T]:
        return self._primary("hvac_humidifier", "humidity", humidity)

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
        return self._primary("tv", "volume_level", volume_level)

    def tv_volume_step(self, *, device_id: str, direction: str) -> list[T]:
        return self._primary("tv", "volume", direction)

    def tv_mute(self, *, device_id: str, mute: bool) -> list[T]:
        return self._primary("tv", "is_volume_muted", mute)

    def tv_source(self, *, device_id: str, source: str) -> list[T]:
        return self._primary("tv", "source", source)

    def tv_custom_key(self, *, device_id: str, key: str) -> list[T]:
        return self._primary("tv", "custom_key", key)

    def tv_direction(self, *, device_id: str, direction: str) -> list[T]:
        return self._primary("tv", "direction", direction)

    def tv_channel(self, *, device_id: str, channel: int) -> list[T]:
        return self._primary("tv", "channel", channel)

    def vacuum(self, *, device_id: str, command: VacuumCommand) -> list[T]:
        alias = command_field("vacuum_cleaner_command", command)
        return self._primary("vacuum_cleaner", "command", alias[2] if alias else command)
