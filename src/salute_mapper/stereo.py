"""Resolve reciprocal native speaker links independently of HA and playback."""

from collections.abc import Mapping
from dataclasses import dataclass
from ipaddress import ip_address
from typing import Literal


def text(value: object) -> str | None:
    """Keep IDs literal; neither bools nor whitespace are native identities."""
    return value if isinstance(value, str) and value.strip() else None


def native_id(value: object, host: object = None) -> str | None:
    """A legacy registry key may be a host, but it is never a stereo identity."""
    serial = text(value)
    if not serial:
        return None
    serial = serial.strip()
    if serial == host:
        return None
    if ":" not in serial and "." not in serial:
        return serial
    try:
        ip_address(serial)
    except ValueError:
        return serial
    return None


@dataclass(frozen=True, slots=True)
class Member:
    """A registered speaker. An unloaded member can still make an alias ambiguous."""

    serial: str | None
    model: str | None = None
    peer: str | None = None
    channel: str | None = None
    active: bool = False
    loaded: bool = True
    invalid: bool = False


type Status = Literal["unpaired", "unresolved", "incomplete", "conflict", "confirmed"]


@dataclass(frozen=True, slots=True)
class PairInfo:
    """Member keys are local handles. Only pair_key contains the stable serials."""

    status: Status
    device_id: str | None
    partner_device_id: str | None
    partner_entry_id: str | None
    channel: str | None
    members: tuple[str, ...]
    pair_key: tuple[str, str] | None
    peer_format: str
    match_count: int


def resolve_pair(
    own: str,
    entries: Mapping[str, Member],
    observed: Mapping[str, str] | None = None,
) -> PairInfo:
    """Resolve both directions. Cached links can block a start, never confirm one."""
    member = entries[own]
    device_id = member.serial
    # Match entire aliases built from the target. Splitting at underscores
    # cannot distinguish opaque serials, model names and colliding aliases.
    aliases: dict[str, set[str]] = {}
    references: dict[str, str] = {}
    for key, item in entries.items():
        if item.serial:
            aliases.setdefault(item.serial, set()).add(key)
            if item.model:
                aliases.setdefault(f"{item.model}_{item.serial}", set()).add(key)
        if reference := item.peer or (observed or {}).get(key):
            references[key] = reference

    inbound: dict[str, set[str]] = {key: set() for key in entries}
    for source, value in references.items():
        for target in aliases.get(value, ()):
            inbound[target].add(source)

    reference = references.get(own)
    matches = aliases.get(reference, set()) if reference else set()
    claims = inbound[own]
    peer_key = None
    if len(matches) == 1:
        peer_key = next(iter(matches))
    elif not reference and len(claims) == 1:
        peer_key = next(iter(claims))
    partner = entries[peer_key] if peer_key is not None else None
    peer_id = partner.serial if partner else None
    members = tuple(sorted({own, peer_key})) if peer_key is not None else (own,)
    pair_key = None
    if device_id and peer_id and device_id != peer_id:
        first, second = sorted((device_id, peer_id))
        pair_key = (first, second)
    peer_format = "unknown"
    if member.peer and len(matches) == 1:
        peer_format = "bare" if member.peer == peer_id else "model_serial"

    def result(status: Status) -> PairInfo:
        return PairInfo(
            status,
            device_id,
            peer_id or (reference if not matches else None),
            peer_key,
            member.channel,
            () if status == "unpaired" else members,
            pair_key,
            peer_format,
            len(matches) if member.peer else 0,
        )

    if member.invalid:
        return result("conflict")
    if not reference and not claims:
        return result("incomplete" if member.active or member.channel else "unpaired")
    if not device_id:
        return result("unresolved")
    if own in matches or len(matches) > 1 or len(aliases[device_id]) > 1:
        return result("conflict")
    if any(source != peer_key for source in claims):
        return result("conflict")
    if peer_key is None or not peer_id or not partner:
        return result("unresolved")
    if inbound[peer_key] - {own} or len(aliases[peer_id]) > 1:
        return result("conflict")
    if not partner.loaded:
        return result("unresolved")
    if partner.invalid or (partner.peer and aliases.get(partner.peer) != {own}):
        return result("conflict")
    if not member.loaded or not member.peer or not partner.peer:
        return result("incomplete")
    channel = (member.channel or "").casefold()
    if channel in {"left", "right"} and channel == (partner.channel or "").casefold():
        return result("conflict")
    return result("confirmed")
