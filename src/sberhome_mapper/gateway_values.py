"""Conversion of Gateway attribute values without Home Assistant metadata."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MILLIAMPS_PER_AMP = 1000
CURRENT_SCALE = 1 / MILLIAMPS_PER_AMP
"""Amperes per milliampere for Gateway current readings."""


@dataclass(slots=True, frozen=True)
class IntegerCodec:
    """Coerce integer features, ignoring malformed values from individual devices."""

    def to_ha(self, sber_value: Any) -> int | None:
        if sber_value is None:
            return None
        try:
            return int(sber_value)
        except (ValueError, TypeError):
            # Защита от mismatch'а codec↔API-type: если Sber для этого
            # устройства прислал ENUM ("low"/"medium"/"high") вместо INTEGER —
            # не валим весь refresh, а возвращаем None (feature просто не
            # появится как entity). Предотвращает полную потерю интеграции
            # из-за одного нестандартного устройства.
            return None

    def to_sber(self, ha_value: Any) -> int | None:
        if ha_value is None:
            return None
        try:
            return int(ha_value)
        except (ValueError, TypeError):
            return None


@dataclass(slots=True, frozen=True)
class FloatCodec:
    """Read and write floating point values."""

    def to_ha(self, sber_value: Any) -> float | None:
        if sber_value is None:
            return None
        return float(sber_value)

    def to_sber(self, ha_value: Any) -> float | None:
        if ha_value is None:
            return None
        return float(ha_value)


@dataclass(slots=True, frozen=True)
class IntegerScaleCodec:
    """Scale integer readings such as milliamperes."""

    scale: float = 1.0

    def to_ha(self, sber_value: Any) -> float | None:
        if sber_value is None or isinstance(sber_value, bool):
            return None
        try:
            return float(sber_value) * self.scale
        except (TypeError, ValueError):
            return None

    def to_sber(self, ha_value: Any) -> int | None:
        if ha_value is None:
            return None
        try:
            return int(round(float(ha_value) / self.scale))
        except (TypeError, ValueError):
            return None


@dataclass(slots=True, frozen=True)
class TemperatureCodec:
    """Read Gateway degrees directly, including fractional temperatures."""

    def to_ha(self, sber_value: Any) -> float | None:
        if sber_value is None:
            return None
        if isinstance(sber_value, bool):
            return None
        try:
            return float(sber_value)
        except (TypeError, ValueError):
            return None

    def to_sber(self, ha_value: Any) -> float | None:
        if ha_value is None:
            return None
        try:
            return float(ha_value)
        except (TypeError, ValueError):
            return None


@dataclass(slots=True, frozen=True)
class BoolCodec:
    """Map a nullable boolean value."""

    def to_ha(self, sber_value: Any) -> bool | None:
        if sber_value is None:
            return None
        return bool(sber_value)

    def to_sber(self, ha_value: Any) -> bool | None:
        if ha_value is None:
            return None
        return bool(ha_value)


@dataclass(slots=True, frozen=True)
class EnumCodec:
    """Keep the exact spelling of a Gateway enum."""

    def to_ha(self, sber_value: Any) -> str | None:
        if sber_value is None:
            return None
        return str(sber_value)

    def to_sber(self, ha_value: Any) -> str | None:
        if ha_value is None:
            return None
        return str(ha_value)


@dataclass(slots=True, frozen=True)
class EnumBoolCodec:
    """Identify active states of read-only enum sensors."""

    on_values: frozenset[str] = frozenset()

    def to_ha(self, sber_value: Any) -> bool | None:
        if sber_value is None:
            return None
        return str(sber_value) in self.on_values

    def to_sber(self, ha_value: Any) -> None:
        # Read-only: обратной записи в enum по bool нет.
        return None


@dataclass(slots=True, frozen=True)
class VolumeCodec:
    """Convert integer volume to a normalized HA value."""

    def to_ha(self, sber_value: Any) -> float | None:
        if sber_value is None:
            return None
        return float(sber_value) / 100.0

    def to_sber(self, ha_value: Any) -> int | None:
        if ha_value is None:
            return None
        return int(round(float(ha_value) * 100))
