"""Pure playback decisions for a confirmed native pair, without clocks or I/O."""

from collections.abc import Sequence
from dataclasses import dataclass

from .stereo import text


@dataclass(frozen=True, slots=True)
class Track:
    """A speaker report, with the original position, never extrapolated progress."""

    track_id: str | None
    playing: bool
    playing_known: bool = True
    buffering: bool = False
    duration: float | None = None
    position: float | None = None

    @property
    def active(self) -> bool:
        return self.playing or self.buffering


@dataclass(frozen=True, slots=True)
class Playback:
    """Connectivity, native role and freshness at a single observation time."""

    mode: str | None
    pair_active: bool
    connected: bool
    track: Track | None
    invalid_mode: bool = False
    state_stale: bool = False
    track_stale: bool = False

    @property
    def role(self) -> str:
        return (self.mode or "").upper()

    @property
    def active(self) -> bool:
        return self.track is not None and self.track.active

    def active_track(self) -> str | None:
        if (
            self.connected
            and self.track
            and self.track.active
            and not self.state_stale
            and not self.track_stale
        ):
            return text(self.track.track_id)
        return None


def route_index(members: Sequence[Playback]) -> int:
    """Prefer MASTER, then a non-follower. Caller orders ties by stable serial."""

    def priority(index: int) -> tuple[bool, bool, bool]:
        member = members[index]
        return member.role == "MASTER", member.role != "SLAVE", member.active

    return max(range(len(members)), key=priority)


def track_finished(master: Playback, slave: Playback) -> bool:
    """R2 can leave SLAVE playing after MASTER has stopped at the end of the queue."""
    if master.mode != "MASTER" or slave.mode != "SLAVE":
        return False
    first, second = master.track, slave.track
    if not first or not second or first.playing or not second.playing:
        return False
    duration = first.duration
    return bool(
        first.playing_known
        and second.playing_known
        and not first.buffering
        and not second.buffering
        and text(first.track_id)
        and first.track_id == second.track_id
        and duration
        and duration > 0
        and duration == second.duration
        and (first.position or 0) >= duration
        and (second.position or 0) >= duration
    )


def metadata_index(members: Sequence[Playback]) -> int | None:
    """Select a complete fresh report, independently of command routing."""
    fresh = [
        i
        for i, member in enumerate(members)
        if member.connected and member.track and not member.track_stale
    ]
    if len(fresh) == 2:
        for master, slave in (fresh, fresh[::-1]):
            if track_finished(members[master], members[slave]):
                return master
    active = [i for i in fresh if members[i].active]
    ids = {track.track_id for i in active if (track := members[i].track) and track.track_id}
    if len(ids) > 1:
        return None
    return max(active or fresh, key=lambda i: members[i].role == "MASTER", default=None)


def route_error(own: Playback, other: Playback) -> str | None:
    """Validate the selected command recipient, including a paused NONE/NONE pair."""
    own_track, other_track = own.active_track(), other.active_track()
    if (own.role == other.role and own.role in {"MASTER", "SLAVE"}) or (
        own_track and other_track and own_track != other_track
    ):
        return "stereo_pair_conflict"
    if (
        not own.pair_active
        or not other.pair_active
        or own.role not in {"MASTER", "NONE"}
        or other.role not in {"SLAVE", "NONE"}
        or own.invalid_mode
        or other.invalid_mode
    ):
        return "stereo_route_unknown"
    return None


def start_error(
    status: str,
    own: Playback,
    other: Playback | None,
    *,
    pair_target: bool = False,
    replacing: bool = False,
) -> str | None:
    """Check playback after target and route validation, before local reservations.

    A playing peer also blocks independent starts during a partial discovery.
    """
    if status == "unpaired":
        return None
    if (
        other
        and other.connected
        and not replacing
        and other.active
        and not (pair_target and track_finished(own, other))
    ):
        return "stereo_partner_busy"
    if status != "confirmed":
        return f"stereo_pair_{status}"
    if not other or not other.connected:
        return "stereo_partner_offline"
    if not other.track or not other.track.playing_known:
        return "stereo_partner_unknown"
    if not own.connected:
        return "stereo_member_offline"
    if not own.track or not own.track.playing_known:
        return "stereo_member_unknown"
    if pair_target and not replacing and own.active:
        return "stereo_member_busy"
    if own.state_stale or other.state_stale or other.track_stale:
        return "stereo_partner_stale"
    if own.track_stale:
        return "stereo_member_stale"
    return None


def control_track_id(own: Playback, other: Playback) -> str | None:
    """Track controls work on pause but always require two consistent reports."""
    if route_error(own, other):
        return None
    for member in (own, other):
        if (
            not member.connected
            or member.state_stale
            or member.track_stale
            or not member.track
            or not member.track.playing_known
            or member.track.buffering
        ):
            return None
    track_id = text(own.track.track_id) if own.track else None
    return track_id if other.track and track_id == other.track.track_id else None


def replaceable_track_id(own: Playback, other: Playback) -> str | None:
    """Replace only a synchronized track through the explicit master."""
    if own.mode != "MASTER" or other.mode != "SLAVE":
        return None
    if track_finished(own, other) or all(t and t.playing for t in (own.track, other.track)):
        return control_track_id(own, other)
    return None


def play_action(own: Playback, other: Playback) -> str:
    """At EOF R2 must seek before Play, otherwise it resumes past the end."""
    if control_track_id(own, other):
        if track_finished(own, other):
            return "restart"
        if own.active and other.active:
            return "playing"
    return "play"
