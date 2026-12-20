"""C2C climate vocabularies and HA mode selection, independent of HA services."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from .errors import MappingError


class HVACMode(StrEnum):
    COOL = "cool"
    HEAT = "heat"
    DRY = "dry"
    FAN_ONLY = "fan_only"
    AUTO = "auto"
    AIR_PURIFICATION = "air_purification"
    COMFORTABLE_SLEEP = "comfortable_sleep"
    ECO = "eco"
    FAST_COOLING = "fast_cooling"
    FAST_HEATING = "fast_heating"
    SELF_CLEANING = "self_cleaning"
    TURBO = "turbo"


BASIC_MODES = (HVACMode.COOL, HVACMode.HEAT, HVACMode.DRY, HVACMode.FAN_ONLY, HVACMode.AUTO)
C2C_MODES = {mode: str(mode) for mode in HVACMode}
C2C_MODES.update(
    {
        HVACMode.COOL: "cooling",
        HVACMode.HEAT: "heating",
        HVACMode.DRY: "dehumidification",
        HVACMode.FAN_ONLY: "ventilation",
    }
)
WIRE_MODES = {v: k for k, v in C2C_MODES.items()}


HA_TO_SBER_WORK_MODE = {str(m): C2C_MODES[m] for m in (*BASIC_MODES, HVACMode.ECO)}
SBER_TO_HA_WORK_MODE = {v: k for k, v in HA_TO_SBER_WORK_MODE.items()}
HA_TO_SBER_WORK_MODE["heat_cool"] = "auto"
PRESET_TO_SBER_WORK_MODE: dict[str, str] = {
    "boost": "turbo",
    "sleep": "comfortable_sleep",
    "eco": "eco",
}

SBER_WORK_MODE_TO_PRESET = {v: k for k, v in PRESET_TO_SBER_WORK_MODE.items()}
HA_TO_SBER_SWING: dict[str, str] = {
    "off": "no",
    "vertical": "vertical",
    "horizontal": "horizontal",
    "both": "rotation",
    "swing": "swing",
    "auto": "auto",
}

SBER_TO_HA_SWING = {v: k for k, v in HA_TO_SBER_SWING.items()}
# Boiler, heater and underfloor heating do not advertise cooling.
HA_TO_SBER_THERMOSTAT_MODE: dict[str, str] = {
    "heat": "heating",
    "auto": "auto",
    "heat_cool": "auto",
}
SBER_TO_HA_THERMOSTAT_MODE: dict[str, str] = {
    "heating": "heat",
    "auto": "auto",
}
HA_TO_SBER_FAN_MODE: dict[str, str] = {
    "auto": "auto",
    "low": "low",
    "medium": "medium",
    "mid": "medium",
    "high": "high",
    "turbo": "turbo",
    "quiet": "quiet",
    "silent": "quiet",
    "sleep": "quiet",
    "strong": "turbo",
    "boost": "turbo",
    "max": "turbo",
    "min": "low",
    "1": "quiet",
    "2": "low",
    "3": "medium",
    "4": "high",
    "5": "turbo",
}
HA_TO_SBER_HUMIDIFIER_MODE: dict[str, str] = {
    **HA_TO_SBER_FAN_MODE,
    "normal": "medium",
    "comfort": "medium",
    "night": "quiet",
    "eco": "quiet",
}

_PRESETS = {"boost": "turbo", "sleep": "quiet"}
PERCENTAGES = {"quiet": 10, "low": 25, "medium": 50, "high": 75, "turbo": 100}
SPEED_TO_PERCENTAGE = {**PERCENTAGES, "auto": 0}
SBER_SPEED_VALUES = sorted(SPEED_TO_PERCENTAGE)
_THRESHOLDS = ((90, "turbo"), (67, "high"), (40, "medium"), (20, "low"), (0, "quiet"))


def percentage_to_speed(percentage: float) -> str:
    """Convert fan percentage to a C2C speed, preserving legacy negative input handling."""
    return next((name for minimum, name in _THRESHOLDS if percentage >= minimum), "low")


def normalize(value: object) -> str | None:
    """Normalize strings only. Integrations sometimes provide other attribute types."""
    return value.lower() if isinstance(value, str) else None


def lookup(mapping: dict[str, str], value: object) -> str | None:
    """Translate a known HA spelling, dropping vendor-specific names."""
    if not isinstance(value, str):
        return None
    return mapping.get(value) or mapping.get(value.lower())


def match(candidates: Iterable[object] | None, wanted: str) -> str | None:
    """Recover the exact spelling accepted by a Home Assistant service."""
    return next((str(c) for c in candidates or () if normalize(c) == wanted.lower()), None)


def mapped_values(mapping: dict[str, str], values: Iterable[object] | None) -> list[str]:
    """Collect known enum values in device order with no duplicates."""
    return list(dict.fromkeys(v for item in values or () if (v := lookup(mapping, item))))


def work_values(modes: list[str], presets: list[str]) -> list[str]:
    """Include every work mode the device can report or accept via presets."""
    native = mapped_values(HA_TO_SBER_WORK_MODE, modes)
    extra = mapped_values(PRESET_TO_SBER_WORK_MODE, presets)
    return list(dict.fromkeys(native + extra))


def work_state(mode: object, preset: object) -> str | None:
    """Report an active preset unless the HVAC system is off."""
    if not mode or normalize(mode) == "off":
        return None
    return lookup(PRESET_TO_SBER_WORK_MODE, preset) or lookup(HA_TO_SBER_WORK_MODE, mode)


type Action = tuple[str, str, str]


def work_action(mode: str, modes: list[str], presets: list[str]) -> Action | None:
    """Prefer a native HVAC mode, falling back to the device's preset spelling."""
    ha_mode = SBER_TO_HA_WORK_MODE.get(mode)
    if ha_mode:
        actual = match(modes, ha_mode)
        if actual is None and ha_mode == "auto":
            actual = match(modes, "heat_cool")
        if actual:
            return ("set_hvac_mode", "hvac_mode", actual)
    preset = SBER_WORK_MODE_TO_PRESET.get(mode)
    if preset and (actual_preset := match(presets, preset)):
        return ("set_preset_mode", "preset_mode", actual_preset)
    if not modes and ha_mode:
        return ("set_hvac_mode", "hvac_mode", ha_mode)
    return None


@dataclass(frozen=True, slots=True)
class FanModes:
    """Bind the cloud vocabulary to the exact HA mode or preset spelling."""

    modes: tuple[str, ...] = ()
    presets: tuple[str, ...] = ()
    _humidifier: bool = False

    @classmethod
    def humidifier(cls, modes: tuple[str, ...]) -> FanModes:
        """Use the humidifier vocabulary, where e.g. Comfort means medium speed."""
        return cls(modes, _humidifier=True)

    @property
    def _mapping(self) -> dict[str, str]:
        return HA_TO_SBER_HUMIDIFIER_MODE if self._humidifier else HA_TO_SBER_FAN_MODE

    @property
    def values(self) -> tuple[str, ...]:
        """Allowed enum values from both HA controls, in native mode order."""
        native = mapped_values(self._mapping, self.modes)
        presets = mapped_values(_PRESETS, self.presets)
        return tuple(dict.fromkeys(native + presets))

    def read(self, mode: str | None, preset: str | None = None) -> str | None:
        """Report an active preset first, ignoring modes absent from the model."""
        speed = lookup(_PRESETS, preset)
        if speed and isinstance(preset, str) and match(self.presets, preset):
            return speed
        if isinstance(mode, str) and match(self.modes, mode):
            return lookup(self._mapping, mode)
        return None

    def action(self, speed: str) -> Action:
        """Resolve a cloud command to service, parameter and device-specific value."""
        field = "mode" if self._humidifier else "fan_mode"
        for items, mapping, key in (
            (self.modes, self._mapping, field),
            (self.presets, _PRESETS, "preset_mode"),
        ):
            for item in items:
                if lookup(mapping, item) == speed:
                    return ("set_" + key, key, item)
        raise MappingError(f"Unsupported fan speed {speed!r}")
