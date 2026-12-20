"""Media controls shared by Gateway and C2C."""

from __future__ import annotations

TV_SOURCES = ("hdmi1", "hdmi2", "hdmi3", "tv", "av", "content")


def volume_percent(level: float) -> int:
    """Truncate a fractional HA level without losing whole percentages like 0.29."""
    return int(round(level * 100, 10))
