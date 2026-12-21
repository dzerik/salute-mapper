"""Gateway climate categories and mode spellings."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from math import isfinite
from typing import Any

from .capabilities import Capability, DeviceProfile, Property
from .records import desired_value, field, reported_value

type ClimatePlan = tuple[tuple[str, bool | int | float | str], ...]

FLOAT_SETPOINT = "hvac_temp_set_float"
_DEFAULT_FLOAT_STEP = 0.1


@dataclass(slots=True, frozen=True)
class ClimateConfig:
    """Per-category HVAC configuration."""

    min_temp: float
    max_temp: float
    step: float
    hvac_modes: tuple[str, ...] = ()
    fan_modes: tuple[str, ...] = ()
    has_fan: bool = False
    has_hvac_modes: bool = False
    current_temp_key: str = "temperature"
    target_temp_key: str = "hvac_temp_set"
    fan_mode_key: str = "hvac_air_flow_power"
    hvac_modes_key: str = "hvac_work_mode"

    def read_device(self, device: object) -> dict[str, Any]:
        """Read confirmed float targets and measurements, keeping legacy desired controls."""
        values = {
            key: desired_value(device, key)
            for key in ("on_off", self.target_temp_key, self.fan_mode_key, self.hvac_modes_key)
        }
        if self.target_temp_key == FLOAT_SETPOINT:
            # Gateway can keep the initial minimum in desired_state.
            confirmed = reported_value(device, FLOAT_SETPOINT)
            if confirmed is not None:
                values[FLOAT_SETPOINT] = confirmed
        values[self.current_temp_key] = reported_value(device, self.current_temp_key)
        return self.profile(values).read()

    def profile(self, values: Mapping[str, Any] | None = None) -> DeviceProfile[ClimatePlan]:
        """Resolve the same controls for discovery, current state and Gateway writes."""
        data = values or {}
        powered = bool(data.get("on_off"))
        active: tuple[str, ...] = ("heat",)
        if self.has_hvac_modes:
            modes = self.hvac_modes or _CONFIGS["hvac_ac"].hvac_modes
            active = tuple(dict.fromkeys(normalize_mode(mode) for mode in modes))
        mode = climate_mode(data.get(self.hvac_modes_key), is_on=powered)
        if powered and mode not in active:
            mode = active[0]

        def set_mode(value: str) -> ClimatePlan:
            power, wire = mode_command(value, self)
            if wire is None:
                return (("on_off", power),)
            return (("on_off", power), (self.hvac_modes_key, wire))

        bounds = self.min_temp, self.max_temp, self.step
        if not all(map(isfinite, bounds)) or self.min_temp >= self.max_temp or self.step <= 0:
            raise ValueError("Gateway temperatures require a valid integer grid or float range")
        floating = self.target_temp_key == FLOAT_SETPOINT
        if floating:
            limits = (float(self.min_temp), float(self.max_temp), float(self.step))
        else:
            if any(int(v) != v for v in bounds):
                raise ValueError(
                    "Gateway temperatures require an integer grid with a positive step"
                )
            limits = (int(self.min_temp), int(self.max_temp), int(self.step))
        controls: list[Capability[ClimatePlan]] = [
            Capability("on_off", lambda v: (("on_off", v),) if isinstance(v, bool) else None),
            Capability("hvac_mode", set_mode, options=("off", *active)),
            Capability(
                "target_temperature",
                lambda v: ((self.target_temp_key, float(v) if floating else v),),
                limits=limits,
            ),
        ]
        readings = [
            Property("on_off", powered),
            Property("hvac_mode", mode),
            Property("target_temperature", data.get(self.target_temp_key)),
            Property("current_temperature", data.get(self.current_temp_key)),
        ]
        if self.has_fan and self.fan_modes:
            controls.append(
                Capability("fan_mode", lambda v: ((self.fan_mode_key, v),), options=self.fan_modes)
            )
            readings.append(Property("fan_mode", data.get(self.fan_mode_key)))
        return DeviceProfile(tuple(controls), tuple(readings))


_CONFIGS: dict[str, ClimateConfig] = {
    "hvac_ac": ClimateConfig(
        min_temp=16,
        max_temp=30,
        step=1,
        hvac_modes=("auto", "cool", "heat", "dry", "fan_only"),
        fan_modes=("auto", "low", "medium", "high", "turbo"),
        has_fan=True,
        has_hvac_modes=True,
    ),
    "hvac_heater": ClimateConfig(
        min_temp=7,
        max_temp=30,
        step=1,
        fan_modes=("auto", "low", "medium", "high", "turbo"),
        has_fan=True,
    ),
    "hvac_radiator": ClimateConfig(min_temp=25, max_temp=40, step=5),
    "hvac_boiler": ClimateConfig(min_temp=25, max_temp=80, step=5),
    "hvac_underfloor_heating": ClimateConfig(min_temp=25, max_temp=50, step=5),
}


def _finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def climate_config_for(category: str, device: object | None = None) -> ClimateConfig | None:
    """Bind the category defaults to the setpoint advertised by one Gateway device."""
    config = _CONFIGS.get(category)
    if config is None or device is None:
        return config

    # An explicit integer declaration takes precedence over stale state.
    # Older snapshots sometimes include state only, without attributes.
    for source in ("attributes", "reported_state", "desired_state"):
        keys = {field(row, "key"): row for row in field(device, source) or ()}
        if FLOAT_SETPOINT in keys:
            feature = keys[FLOAT_SETPOINT]
            if field(feature, "type") not in (None, "FLOAT"):
                return config
            break
        if source == "attributes" and config.target_temp_key in keys:
            return config
    else:
        return config

    limits = field(field(feature, "float_values"), "range")
    low, high, step = (field(limits, key) for key in ("min", "max", "step"))
    if not (_finite_number(low) and _finite_number(high) and low < high):
        low, high = config.min_temp, config.max_temp
    return replace(
        config,
        target_temp_key=FLOAT_SETPOINT,
        min_temp=low,
        max_temp=high,
        step=step if _finite_number(step) and step > 0 else _DEFAULT_FLOAT_STEP,
    )


def normalize_mode(mode: str) -> str:
    """Gateway accepts both fan and fan_only for ventilation."""
    return "fan_only" if mode == "fan" else mode


def climate_mode(mode: str | None, *, is_on: bool) -> str:
    """Use auto for an unknown active mode, as in existing HA installations."""
    if not is_on:
        return "off"
    normalized = normalize_mode(mode or "auto")
    return normalized if normalized in _CONFIGS["hvac_ac"].hvac_modes else "auto"


def map_hvac_mode_to_sber(ha_mode: object) -> str | None:
    """Power is independent of the Gateway mode."""
    return None if ha_mode is None or ha_mode == "off" else str(ha_mode)


def mode_command(mode: object, config: ClimateConfig) -> tuple[bool, str | None]:
    """Return power and the optional mode for a Gateway HVAC update."""
    return mode != "off", map_hvac_mode_to_sber(mode) if config.has_hvac_modes else None
