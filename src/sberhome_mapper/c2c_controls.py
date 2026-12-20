"""C2C action and state vocabularies for event buttons, media players, vacuums and covers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .media import volume_percent as volume_percent

_IGNORED_EVENT_MARKERS: tuple[str, ...] = ("release", "triple", "quadruple", "many")
"""``event_type`` substrings with no Sber counterpart.

Releases follow a hold that was already reported as ``long_press``;
triple / multi presses have no value in the Sber ``button_event`` enum.
Checked first so ``remote_button_triple_press`` does not fall through
to the generic ``press`` → ``click`` rule.
"""

_EVENT_TYPE_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("hold", "long"), "long_press"),
    (("double",), "double_click"),
    (("single", "click", "short", "press", "toggle"), "click"),
)
"""Ordered ``(substrings, sber_value)`` rules; the first matching rule wins.

Covers the common naming schemes: Zigbee2MQTT (``single`` / ``double`` /
``hold``), ZHA (``remote_button_short_press``) and Hue (``initial_press``,
``long_press``).
"""


def map_event_type(event_type: str | None) -> str | None:
    """Map a HA ``event_type`` to a Sber ``button_event`` value.

    Args:
        event_type: Value of the HA event entity's ``event_type`` attribute.

    Returns:
        ``click``, ``double_click`` or ``long_press``, or ``None`` when the
        event has no Sber counterpart and must not be reported.
    """
    if not event_type:
        return None
    lowered = event_type.lower()
    if any(marker in lowered for marker in _IGNORED_EVENT_MARKERS):
        return None
    for markers, sber_value in _EVENT_TYPE_RULES:
        if any(marker in lowered for marker in markers):
            return sber_value
    return None


CHANNEL_SERVICES: dict[str, str] = {
    "+": "media_next_track",
    "-": "media_previous_track",
}
VOLUME_SERVICES: dict[str, str] = {
    "+": "volume_up",
    "-": "volume_down",
}
DIRECTION_SERVICES: dict[str, str] = {
    "up": "volume_up",
    "down": "volume_down",
    "left": "media_previous_track",
    "right": "media_next_track",
    "ok": "media_play_pause",
}
VACUUM_COMMANDS: dict[str, str] = {
    "start": "start",
    "resume": "start",
    "pause": "pause",
    "return_to_dock": "return_to_base",
}
VACUUM_STATUS: dict[str, str] = {
    "cleaning": "cleaning",
    "returning": "returning_to_dock",
    "docked": "docked",
    "paused": "pause",
    "idle": "pause",
    "error": "pause",
}
PROGRAM_SYNONYMS: dict[str, str] = {
    "edge": "perimeter",
    "edgeclean": "perimeter",
    "edgecleaning": "perimeter",
    "random": "random_route",
}
COVER_STATES: dict[str, str] = {
    "open": "open",
    "opening": "opening",
    "closed": "close",
    "closing": "closing",
}
VACUUM_DEFAULT = "docked"
COVER_SERVICES = {action: action + "_cover" for action in ("open", "close", "stop")}
VALVE_SERVICES = {action: action + "_valve" for action in ("open", "close", "stop")}

MEDIA_KEYS = {
    "play": "media_play",
    "pause": "media_pause",
    "next": "media_next_track",
    "previous": "media_previous_track",
    "confirm": "media_play_pause",
}
# Accept legacy commands without advertising them in new models.
MEDIA_KEY_ALIASES = {
    **MEDIA_KEYS,
    "stop": "media_stop",
    "rewind": "media_previous_track",
    "fast_forward": "media_next_track",
}


def volume_from_attributes(attrs: Mapping[str, Any]) -> int:
    """Read the volume published by an HA media player."""
    raw = attrs.get("volume_level")
    return 0 if raw is None else volume_percent(float(raw))
