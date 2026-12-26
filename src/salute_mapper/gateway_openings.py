"""Gateway covers have different command keys and permissions from C2C covers."""

from __future__ import annotations

from dataclasses import dataclass

from .capabilities import Capability, DeviceProfile, Property
from .records import integer_value, reported_value

type CoverAction = tuple[str, int | str]

_COVER = {
    "open": "open",
    "opened": "open",
    "close": "closed",
    "closed": "closed",
    "opening": "opening",
    "closing": "closing",
}


def cover_state(value: object) -> str:
    """Translate the two spellings returned by Gateway for each cover endpoint."""
    return _COVER.get(str(value), "closed")


def cover_state_from_device(device: object) -> tuple[str, int | None]:
    """Read the actual position, ignoring unconfirmed commands."""
    state = cover_state(reported_value(device, "open_state"))
    return state, integer_value(reported_value(device, "open_percentage"))


def gateway_opening_profile(
    category: str, state: object = None, position: int | None = None
) -> DeviceProfile[CoverAction]:
    """Resolve the controls exposed by SberHome and any reported measurements."""
    binary = category == "valve"
    controls: list[Capability[CoverAction]] = [
        Capability(
            "open_set",
            lambda action: ("open_set", action),
            options=("open", "close") if binary else ("open", "close", "stop"),
        ),
    ]
    if not binary:
        controls.append(
            Capability(
                "open_percentage",
                lambda value: ("open_percentage", value),
                limits=(0, 100, 1),
            )
        )
    readings = (
        Property("open_state", cover_state(state)),
        Property("open_percentage", position),
    )
    return DeviceProfile(tuple(controls), readings)


@dataclass(slots=True, frozen=True)
class CoverConfig:
    """Legacy SberHome flags derived from the same controls used for execution."""

    supports_set_position: bool = True
    supports_stop: bool = True


def cover_config_for(category: str) -> CoverConfig:
    profile = gateway_opening_profile(category)
    return CoverConfig("open_percentage" in profile.limits, "stop" in profile.choices["open_set"])
