"""Opening controls for C2C valves, curtains, ordinary gates and blinds."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .c2c_controls import COVER_SERVICES, COVER_STATES, VALVE_SERVICES
from .capabilities import Capability, DeviceProfile, Property, ServiceCall

# CoverEntityFeature and ValveEntityFeature share the first four flags in HA.
_OPEN = 1
_CLOSE = 2
_SET_POSITION = 4
_STOP = 8
_SET_TILT_POSITION = 128
_PERCENT = (0, 100, 1)
_RATES = ("auto", "low", "high")
POSITION_KEYS = frozenset({"open_percentage", "light_transmission_percentage"})


def percentage(raw: object) -> int | None:
    """Normalize HA position readings. Missing and malformed readings stay unknown."""
    if isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
        return None
    try:
        return min(100, max(0, int(float(raw))))
    except (ValueError, OverflowError):
        return None


def opening_controls(
    domain: str,
    *,
    actions: tuple[str, ...],
    position: bool,
    tilt: bool,
) -> tuple[Capability[ServiceCall], ...]:
    """Bind service names and payloads once for the bridge and standalone mapper."""
    services = VALVE_SERVICES if domain == "valve" else COVER_SERVICES
    controls: list[Capability[ServiceCall]] = []
    if actions:
        controls.append(
            Capability(
                "open_set",
                lambda option: ServiceCall(domain, services[option], {}),
                actions,
            )
        )
    if position:
        controls.append(
            Capability(
                "open_percentage",
                lambda value: ServiceCall(domain, f"set_{domain}_position", {"position": value}),
                limits=_PERCENT,
            )
        )
    if tilt and domain == "cover":
        controls.append(
            Capability(
                "light_transmission_percentage",
                lambda value: ServiceCall(
                    "cover",
                    "set_cover_tilt_position",
                    {"tilt_position": value},
                ),
                limits=_PERCENT,
            )
        )
    return tuple(controls)


def opening_profile(
    category: str,
    state: str | None,
    attrs: Mapping[str, Any],
) -> DeviceProfile[ServiceCall]:
    """Resolve actual HA capabilities without treating reported positions as writable."""
    valve = category == "valve"
    legacy = "supported_features" not in attrs
    raw = attrs.get("supported_features")
    flags = raw if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0 else 0
    position = bool(flags & _SET_POSITION) or (legacy and not valve)
    legacy_tilt = legacy and attrs.get("current_tilt_position") is not None
    tilt = category == "window_blind" and (bool(flags & _SET_TILT_POSITION) or legacy_tilt)
    # Devices without an explicit method historically use the binary pair.
    binary = legacy or not flags & (_OPEN | _CLOSE | _SET_POSITION)
    actions = tuple(
        action
        for action, supported in (
            ("open", binary or flags & _OPEN),
            ("close", binary or flags & _CLOSE),
            ("stop", legacy or flags & _STOP),
        )
        if supported
    )
    controls = opening_controls(
        "valve" if valve else "cover",
        actions=actions,
        position=position,
        tilt=tilt and bool(flags & _SET_TILT_POSITION),
    )
    readings = opening_readings(
        state,
        attrs,
        position=position,
        tilt=tilt,
        valve=valve,
        assume_endpoints=legacy,
    )
    return DeviceProfile(controls, readings)


def opening_readings(
    state: str | None,
    attrs: Mapping[str, Any],
    *,
    valve: bool,
    position: bool,
    tilt: bool,
    assume_endpoints: bool = False,
) -> tuple[Property, ...]:
    """Read the selected properties, preserving travel states and unknown valve positions."""
    current = percentage(attrs.get("current_position")) if position else None
    if current is None and position and not valve and assume_endpoints:
        current = 100 if state in ("open", "opening") else 0
    status = COVER_STATES.get(state or "", "close")
    if current is not None and status not in ("opening", "closing"):
        status = "open" if current else "close"
    properties = [Property("open_state", status)]
    if position:
        properties.append(Property("open_percentage", current))
    if tilt:
        angle = percentage(attrs.get("current_tilt_position"))
        properties.append(Property("light_transmission_percentage", angle, limits=_PERCENT))
    speed = str(attrs.get("speed") or attrs.get("motor_speed")).lower()
    if not valve and speed in _RATES:
        properties.append(Property("open_rate", speed, options=_RATES))
    return tuple(properties)
