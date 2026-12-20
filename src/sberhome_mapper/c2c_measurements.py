"""Temperature and atmospheric pressure conversions for HA attributes."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from ._generated.reference_values import FEATURE_RANGES

FAHRENHEIT_UNIT = "°F"
"""HA ``unit_of_measurement`` string that triggers the °F → °C conversion."""

UNIT_FAHRENHEIT = "f"
"""Sber ``temp_unit_view`` ENUM value for Fahrenheit display."""

UNIT_CELSIUS = "c"
"""Sber ``temp_unit_view`` ENUM value for Celsius display."""


def detect_temp_unit(attributes: Mapping[str, Any] | None) -> str:
    """Derive the Sber ``temp_unit_view`` value from HA attributes.

    Args:
        attributes: HA state attributes (may be ``None`` / empty).

    Returns:
        :data:`UNIT_FAHRENHEIT` when the HA sensor reports ``°F``,
        :data:`UNIT_CELSIUS` otherwise (including a missing unit — Sber
        devices default to Celsius display).
    """
    unit = (attributes or {}).get("unit_of_measurement", "")
    return UNIT_FAHRENHEIT if unit == FAHRENHEIT_UNIT else UNIT_CELSIUS


def to_celsius(value: float, unit: str) -> float:
    """Convert a reading to Celsius for the Sber wire format.

    Args:
        value: Numeric reading as published by HA.
        unit: Unit marker from :func:`detect_temp_unit`.

    Returns:
        ``value`` converted from Fahrenheit when ``unit`` is
        :data:`UNIT_FAHRENHEIT`, otherwise ``value`` unchanged.
    """
    if unit != UNIT_FAHRENHEIT:
        return value
    return (value - 32.0) * 5.0 / 9.0


PRESSURE_TO_MMHG: dict[str, float] = {
    # Sber's own unit — nothing to do.
    "mmhg": 1.0,
    "mm hg": 1.0,
    "torr": 1.0,
    "мм рт. ст.": 1.0,
    "мм рт.ст.": 1.0,
    "ммрт.ст.": 1.0,
    # Metric units HA integrations actually emit.
    "hpa": 0.750062,
    "mbar": 0.750062,
    "millibar": 0.750062,
    "pa": 0.00750062,
    "kpa": 7.50062,
    "bar": 750.062,
    # Imperial, for completeness (US weather integrations).
    "inhg": 25.4,
    "psi": 51.7149,
}
"""Multipliers converting one HA pressure unit into millimetres of mercury.

Sber's ``air_pressure`` is documented as ``INTEGER(200, 800)`` **in
millimetres of mercury**
(https://developers.sber.ru/docs/ru/smarthome/c2c/air_pressure), while
every common HA source (zigbee2mqtt BME280, ESPHome, weather platforms)
reports hectopascals.  Passing those through unconverted shipped ``1013``
— outside Sber's range by 27 % — as a real reading.
"""

_HPA_HEURISTIC_RANGE: tuple[float, float] = (801.0, 1200.0)
"""Magnitude window in which an *unlabelled* pressure is read as hPa.

Attributes rarely carry a unit: a HA temperature sensor's own
``unit_of_measurement`` is ``°C``, and the ``pressure`` attribute it
piggybacks usually names no unit at all.  The window starts one unit
above Sber's mmHg maximum, so nothing that could have been a valid mmHg
reading is ever reinterpreted; its top covers sea-level hectopascals with
margin.  Outside it the value is passed through untouched rather than
guessed at.
"""


def _pressure_unit(attrs: Mapping[str, Any]) -> str | None:
    """Return the pressure unit named by HA attributes, if it is a known one.

    ``pressure_unit`` (weather platforms) wins over
    ``unit_of_measurement`` (a plain pressure sensor).  Unknown strings —
    including the ``°C`` / ``°F`` that a *temperature* sensor carries in
    ``unit_of_measurement`` — yield ``None``, so a temperature unit can
    never be mistaken for a pressure one.

    Args:
        attrs: HA state attributes.

    Returns:
        A key of :data:`PRESSURE_TO_MMHG`, or ``None``.
    """
    raw = attrs.get("pressure_unit") or attrs.get("unit_of_measurement")
    if raw is None:
        return None
    unit = str(raw).replace("\xa0", " ").strip().lower()
    return unit if unit in PRESSURE_TO_MMHG else None


def to_mmhg(raw: Any, attrs: Mapping[str, Any]) -> int | None:
    """Convert an HA pressure reading into the mmHg integer Sber expects.

    Args:
        raw: Raw value of the ``pressure`` attribute.
        attrs: The full attribute dict, inspected for the unit.

    Returns:
        Pressure in millimetres of mercury, clamped to the documented
        ``air_pressure`` range, or ``None`` when the value cannot be read.
    """
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    unit = _pressure_unit(attrs)
    if unit is not None:
        value *= PRESSURE_TO_MMHG[unit]
    elif _HPA_HEURISTIC_RANGE[0] <= value <= _HPA_HEURISTIC_RANGE[1]:
        value *= PRESSURE_TO_MMHG["hpa"]
    low, high = FEATURE_RANGES["air_pressure"]
    return int(max(low, min(high, round(value))))
