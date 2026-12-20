"""C2C limits shared by device selection, model validation and the MQTT bridge."""

from __future__ import annotations

import math

from ._generated.reference_values import FEATURE_RANGES

_CATEGORY_RANGE_SANCTIONED: dict[tuple[str, str], tuple[float, float]] = {
    ("hvac_boiler", "hvac_temp_set"): (5.0, 80.0),
}
# The boiler model documents 25–80 °C, the generic function 5–50 °C.


def documented_bounds(category: str | None, key: str) -> tuple[float, float] | None:
    """Return the widest range a model of ``category`` may declare for ``key``.

    Normally the function page's own range, but Sber's category examples
    occasionally exceed it — see :data:`_CATEGORY_RANGE_SANCTIONED`, where
    the reference boiler declares a hotter ``hvac_temp_set`` than the
    function page allows.  For those pairs the example wins, because a
    device copied from Sber's own reference must not be reported as
    broken.

    Args:
        category: Sber category the model declares.
        key: Feature name.

    Returns:
        ``(min, max)`` inclusive, or ``None`` when the feature has no
        documented range at all.
    """
    sanctioned = _CATEGORY_RANGE_SANCTIONED.get((category or "", key))
    if sanctioned is not None:
        return sanctioned
    return FEATURE_RANGES.get(key)


def clamp_to_bounds(value: float, bounds: tuple[float, float] | None) -> float:
    """Pull a single number into ``bounds``.

    Args:
        value: Number about to be published.
        bounds: Inclusive range, or ``None`` to leave the value alone.

    Returns:
        ``value`` clamped into the range; unchanged when ``bounds`` is
        ``None`` or the value is not finite (a NaN cannot be clamped, and
        turning it into a bound would invent a reading).
    """
    if bounds is None or not math.isfinite(value):
        return value
    low, high = bounds
    return max(low, min(high, value))


def narrowed_bounds(category: str | None, key: str, low: float, high: float) -> tuple[float, float]:
    """Intersect what HA can do with what Sber documents.

    Args:
        category: Sber category the model is published under.
        key: Sber feature name.
        low: Lower bound the HA entity reports.
        high: Upper bound the HA entity reports.

    Returns:
        The intersection of ``[low, high]`` with the documented range.
        When Sber documents no range, the HA bounds pass through
        untouched.  When the two do not overlap at all — an HA entity
        reporting ``0…0`` because it has no setpoint support, or a
        Fahrenheit-scale range — the documented range is returned whole:
        declaring nothing is still a legal declaration, whereas a
        collapsed ``5…5`` would leave the user a slider that cannot move.
    """
    bounds = documented_bounds(category, key)
    if bounds is None:
        return low, high
    lower = max(low, bounds[0])
    upper = min(high, bounds[1])
    if lower > upper:
        return bounds
    return lower, upper


def documented_integer_bounds(
    category: str | None,
    key: str,
    low: float,
    high: float,
) -> tuple[int, int]:
    """Return :func:`narrowed_bounds` rounded inwards to whole numbers.

    An INTEGER ``allowed_values`` block carries whole numbers, and
    rounding the wrong way would widen the very range this module exists
    to narrow — so the lower bound rounds up and the upper bound rounds
    down.

    Args:
        category: Sber category the model is published under.
        key: Sber feature name.
        low: Lower bound the HA entity reports.
        high: Upper bound the HA entity reports.

    Returns:
        ``(min, max)`` as integers, both inside the documented range.
        Should rounding inwards collapse the range (an HA span narrower
        than one degree), the documented range is used instead — same
        reasoning as in :func:`narrowed_bounds`.
    """
    lower, upper = narrowed_bounds(category, key, low, high)
    lower_int, upper_int = math.ceil(lower), math.floor(upper)
    if lower_int <= upper_int:
        return lower_int, upper_int
    bounds = documented_bounds(category, key)
    if bounds is None:
        return round(low), round(high)
    return math.ceil(bounds[0]), math.floor(bounds[1])
