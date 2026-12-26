"""C2C climate profiles built from a single snapshot of HA capabilities and readings."""

from __future__ import annotations

import math
from dataclasses import dataclass

from . import ranges
from .capabilities import Capability, DeviceProfile, Property, ServiceCall
from .modes import (
    HA_TO_SBER_SWING,
    HA_TO_SBER_THERMOSTAT_MODE,
    SBER_TO_HA_SWING,
    SBER_TO_HA_THERMOSTAT_MODE,
    Action,
    FanModes,
    lookup,
    mapped_values,
    match,
    normalize,
    work_action,
    work_state,
    work_values,
)

CLIMATE_COMMANDS = (
    "on_off",
    "hvac_temp_set",
    "hvac_air_flow_power",
    "hvac_air_flow_direction",
    "hvac_work_mode",
    "hvac_thermostat_mode",
    "hvac_humidity_set",
    "hvac_night_mode",
)
HEATING_CATEGORIES = frozenset({"hvac_radiator", "hvac_heater", "hvac_underfloor_heating"})
_THERMOSTATS = frozenset({"hvac_heater", "hvac_underfloor_heating", "hvac_boiler"})
_NIGHT = ("sleep", "night")


@dataclass(frozen=True, slots=True)
class Setpoint:
    """Native setpoints may be fractional while C2C model limits are whole degrees."""

    category: str
    minimum: float
    maximum: float
    step: float | None = None
    model_step: int = 1
    target_range: tuple[float, float] | None = None

    def accepts(self, value: float) -> bool:
        if not self.minimum <= value <= self.maximum:
            return False
        if not self.step:
            return float(value).is_integer()
        return abs(math.remainder(value - self.minimum, self.step)) < 1e-7

    def grid(self) -> tuple[int, int, int] | None:
        """Intersect the device grid with documented temperatures in whole degrees."""
        low, high = ranges.documented_integer_bounds(
            self.category,
            "hvac_temp_set",
            self.minimum,
            self.maximum,
        )
        if self.category in HEATING_CATEGORIES or self.step:
            points = [degree for degree in range(low, high + 1) if self.accepts(degree)]
            if len(points) >= 2:
                return points[0], points[-1], points[1] - points[0]
            if self.category in HEATING_CATEGORIES:
                return None
        # The AC and boiler models require a setpoint even before HA exposes a step.
        return low, high, self.model_step

    def reading(
        self,
        grid: tuple[int, int, int],
        target: float | None,
        current: float | None,
    ) -> int:
        """Keep a required setpoint even while HA omits the target in off mode."""
        low, high, step = grid
        if target is None:
            target = current if current is not None and math.isfinite(current) else low
        value = ranges.clamp_to_bounds(target, (low, high))
        if step > 1:
            return low + min(round((value - low) / step), (high - low) // step) * step
        return round(value)

    def data(self, value: float) -> dict[str, object]:
        if self.target_range is not None:
            low, high = self.target_range
            delta = value - (low + high) / 2
            return {"target_temp_high": high + delta, "target_temp_low": low + delta}
        return {"temperature": value}


@dataclass(frozen=True, slots=True)
class ClimateSnapshot:
    """A normalized device snapshot. The adapter owns storage, links and HA service calls."""

    setpoint: Setpoint
    mode: str | None = None
    modes: tuple[str, ...] = ()
    preset: str | None = None
    presets: tuple[str, ...] = ()
    fan_mode: str | None = None
    fan_modes: tuple[str, ...] = ()
    swing_mode: str | None = None
    swing_modes: tuple[str, ...] = ()
    horizontal_mode: str | None = None
    horizontal_modes: tuple[str, ...] = ()
    current: float | None = None
    target: float | None = None
    humidity: int | None = None
    domain: str = "climate"

    def _service(self, action: Action) -> ServiceCall:
        service, key, option = action
        return ServiceCall(self.domain, service, {key: option})

    def _controls(self) -> dict[str, dict[str, ServiceCall]]:
        """Build the reverse lookup at the same time as the ordered list of choices."""
        fan = FanModes(self.fan_modes, self.presets)
        speeds = {v: self._service(fan.action(v)) for v in fan.values}
        modes, presets = list(self.modes), list(self.presets)
        work = {
            v: self._service(action)
            for v in work_values(modes, presets)
            if (action := work_action(v, modes, presets)) is not None
        }
        thermostat = {}
        for v in mapped_values(HA_TO_SBER_THERMOSTAT_MODE, self.modes):
            ha_mode = match(self.modes, SBER_TO_HA_THERMOSTAT_MODE[v])
            if ha_mode is None and v == "auto":
                ha_mode = match(self.modes, "heat_cool")
            if ha_mode is not None:
                thermostat[v] = self._service(("set_hvac_mode", "hvac_mode", ha_mode))
        swings = self.swing_modes or self.horizontal_modes
        field = "swing_mode" if self.swing_modes else "swing_horizontal_mode"
        direction = {
            v: self._service(("set_" + field, field, original))
            for v in mapped_values(HA_TO_SBER_SWING, swings)
            if (original := match(swings, SBER_TO_HA_SWING[v])) is not None
        }
        return {
            "hvac_air_flow_power": speeds,
            "hvac_air_flow_direction": direction,
            "hvac_work_mode": work,
            "hvac_thermostat_mode": thermostat,
        }

    def _night(self, enabled: bool) -> ServiceCall | None:
        if not isinstance(enabled, bool):
            return None
        if enabled:
            option = match(self.presets, "sleep") or match(self.presets, "night")
        else:
            option = next((p for p in self.presets if normalize(p) not in _NIGHT), None)
        if option is None:
            return None
        return self._service(("set_preset_mode", "preset_mode", option))

    def profile(self) -> DeviceProfile[ServiceCall]:
        """Resolve description, read paths and actions, ignoring unsupported sensor values."""
        category = self.setpoint.category
        on = bool(self.mode) and normalize(self.mode) != "off"
        controls: list[Capability[ServiceCall]] = [
            Capability(
                "on_off",
                lambda value: (
                    ServiceCall(self.domain, "turn_on" if value else "turn_off", {})
                    if isinstance(value, bool)
                    else None
                ),
            )
        ]
        current = self.current
        measured = int(current * 10) if current is not None and math.isfinite(current) else None
        readings = [Property("on_off", on), Property("temperature", measured)]
        if grid := self.setpoint.grid():
            controls.append(
                Capability(
                    "hvac_temp_set",
                    lambda v: ServiceCall(self.domain, "set_temperature", self.setpoint.data(v)),
                    limits=grid,
                )
            )
            target_value = self.setpoint.reading(grid, self.target, current)
            readings.append(Property("hvac_temp_set", target_value))

        options = self._controls()

        def add_mode(key: str, reading: str | None) -> None:
            choices = options[key]
            if choices:
                controls.append(Capability(key, choices.__getitem__, tuple(choices)))
                readings.append(Property(key, reading if reading in choices else None))

        if category in ("hvac_ac", "hvac_heater"):
            fan = FanModes(self.fan_modes, self.presets)
            add_mode("hvac_air_flow_power", fan.read(self.fan_mode, self.preset))
        if category == "hvac_ac":
            swing = self.swing_mode if self.swing_modes else self.horizontal_mode
            add_mode("hvac_air_flow_direction", lookup(HA_TO_SBER_SWING, swing))
            active = work_state(self.mode, self.preset)
            if active not in options["hvac_work_mode"]:
                active = work_state(self.mode, None)
            add_mode("hvac_work_mode", active)
            if self.humidity is not None:
                bounds = ranges.documented_bounds(category, "hvac_humidity_set")
                target = round(ranges.clamp_to_bounds(float(self.humidity), bounds))
                controls.append(
                    Capability(
                        "hvac_humidity_set",
                        lambda v: ServiceCall(self.domain, "set_humidity", {"humidity": v}),
                        limits=(int(bounds[0]), int(bounds[1]), 1) if bounds else None,
                    )
                )
                readings.append(Property("hvac_humidity_set", target))
            if any(match(self.presets, m) for m in _NIGHT):
                controls.append(Capability("hvac_night_mode", self._night))
                readings.append(Property("hvac_night_mode", normalize(self.preset) in _NIGHT))
        elif category in _THERMOSTATS:
            thermostat = lookup(HA_TO_SBER_THERMOSTAT_MODE, self.mode)
            if normalize(self.mode) == "on":
                thermostat = "heating"
            add_mode("hvac_thermostat_mode", thermostat)
        return DeviceProfile(tuple(controls), tuple(readings))

    def legacy_action(self, key: str, value: object) -> ServiceCall | None:
        """Translate old direct MQTT commands without publishing extra model features."""
        if key == "hvac_temp_set":
            if isinstance(value, bool) or not isinstance(value, (float, int)):
                return None
            temp = float(value)
            if not math.isfinite(temp):
                return None
            category = self.setpoint.category
            if category in HEATING_CATEGORIES:
                if not self.setpoint.accepts(temp) or self.setpoint.grid() is None:
                    return None
                bounds = ranges.documented_bounds(category, key)
                if bounds and not bounds[0] <= temp <= bounds[1]:
                    return None
            else:
                # Legacy AC commands still produce a service call at the nearest limit.
                # Old boilers can accept values below the default model minimum of 25.
                bounds = ranges.documented_bounds(category, key)
                if category == "hvac_ac" and (grid := self.setpoint.grid()):
                    bounds = (grid[0], grid[1])
                temp = ranges.clamp_to_bounds(temp, bounds)
                if self.setpoint.step and not self.setpoint.accepts(temp):
                    return None
            return ServiceCall(self.domain, "set_temperature", self.setpoint.data(temp))
        if key == "hvac_humidity_set" and type(value) is int:
            if self.humidity is not None:
                bounds = ranges.documented_bounds(self.setpoint.category, key)
                value = round(ranges.clamp_to_bounds(value, bounds))
            return ServiceCall(self.domain, "set_humidity", {"humidity": value})
        if key == "hvac_night_mode" and type(value) is bool:
            return self._night(value)
        if not isinstance(value, str) or not value:
            return None
        choices = self._controls().get(key, {})
        if choices:
            return choices.get(value)
        if key == "hvac_air_flow_power" and not self.fan_modes:
            return self._service(("set_fan_mode", "fan_mode", value))
        if key == "hvac_air_flow_direction" and not self.swing_modes and value in SBER_TO_HA_SWING:
            return self._service(("set_swing_mode", "swing_mode", SBER_TO_HA_SWING[value]))
        if not self.modes:
            if key == "hvac_work_mode" and (action := work_action(value, [], list(self.presets))):
                return self._service(action)
            if key == "hvac_thermostat_mode" and value in SBER_TO_HA_THERMOSTAT_MODE:
                return self._service(
                    ("set_hvac_mode", "hvac_mode", SBER_TO_HA_THERMOSTAT_MODE[value]),
                )
        return None
