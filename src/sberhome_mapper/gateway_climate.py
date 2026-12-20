"""Gateway climate categories and mode spellings."""

from __future__ import annotations

from dataclasses import dataclass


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


def climate_config_for(category: str) -> ClimateConfig | None:
    return _CONFIGS.get(category)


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
