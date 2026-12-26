"""Native links and playback decisions must not depend on HA or transport state."""

from dataclasses import replace

import pytest

from salute_mapper.stereo import Member, native_id, resolve_pair, text
from salute_mapper.stereo_identity import pair_digest
from salute_mapper.stereo_playback import (
    Playback,
    Track,
    control_track_id,
    metadata_index,
    play_action,
    replaceable_track_id,
    route_error,
    route_index,
    start_error,
    track_finished,
)

A = Member("a", "model_1", "model_2_b", "left", True)
B = Member("b", "model_2", "a", "right", True)
PAUSED = Track("42", False, duration=100, position=50)
LIVE = replace(PAUSED, playing=True)
MASTER = Playback("MASTER", True, True, PAUSED)
SLAVE = Playback("SLAVE", True, True, PAUSED)


@pytest.mark.parametrize("value", [True, 123, " ", None, "192.0.2.1", "::1", "speaker.local"])
def test_missing_identity_or_network_address_is_not_a_serial(value):
    assert native_id(value, "speaker.local") is None


def test_serial_format_and_stable_pair_identity():
    assert native_id(" a ") == "a"
    assert native_id("model.a") == "model.a"
    assert text(" x ") == " x "
    assert pair_digest(("b" * 24, "a" * 24)) == "504644658c6af35ed0548beb"
    entries = {"right": B, "left": A}
    left = resolve_pair("left", entries)
    right = resolve_pair("right", entries)
    assert left.status == right.status == "confirmed"
    assert left.members == right.members == ("left", "right")
    assert left.pair_key == right.pair_key == ("a", "b")
    assert left.partner_entry_id == "right"
    assert left.partner_device_id == "b"
    assert (left.peer_format, right.peer_format, left.match_count) == ("model_serial", "bare", 1)


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        ({"x": Member(None)}, "unpaired"),
        ({"x": Member("a", active=True)}, "incomplete"),
        ({"x": Member("a", channel="right")}, "incomplete"),
        ({"x": Member(None, peer="a")}, "unresolved"),
        ({"x": A}, "unresolved"),
        ({"x": A, "y": replace(B, loaded=False)}, "unresolved"),
        ({"x": replace(A, peer=None), "y": B}, "incomplete"),
        ({"x": A, "y": replace(B, peer=None)}, "incomplete"),
        ({"x": replace(A, invalid=True), "y": B}, "conflict"),
        ({"x": A, "y": replace(B, invalid=True)}, "conflict"),
        ({"x": A, "y": replace(B, peer="third")}, "conflict"),
        ({"x": replace(A, peer="a")}, "conflict"),
        ({"x": A, "y": replace(B, channel="LEFT")}, "conflict"),
        ({"x": A, "y": B, "z": Member("c", peer="a")}, "conflict"),
        ({"x": A, "y": B, "z": Member("c", peer="b")}, "conflict"),
        ({"x": A, "y": B, "z": Member("model_2_b")}, "conflict"),
        ({"x": A, "y": B, "z": Member("a")}, "conflict"),
        ({"x": A, "y": B, "z": Member("b")}, "conflict"),
    ],
)
def test_topology_guards(entries, expected):
    assert resolve_pair("x", entries).status == expected


def test_cache_supplements_discovery_but_does_not_confirm_links():
    entries = {"x": replace(A, peer=None), "y": B}
    cached = {"x": "b", "removed": "a"}
    info = resolve_pair("x", entries, cached)
    assert info.status == "incomplete"
    assert (info.match_count, info.peer_format) == (0, "unknown")
    assert resolve_pair("y", entries, cached).status == "incomplete"
    entries["x"] = A
    assert resolve_pair("y", entries, {"x": "wrong"}).status == "confirmed"


def test_recipient_and_metadata_may_differ():
    reports = [replace(SLAVE, track=LIVE), MASTER]
    assert route_index(reports) == 1
    assert metadata_index(reports) == 0
    assert metadata_index([MASTER, replace(SLAVE, track=LIVE, track_stale=True)]) == 0
    assert metadata_index([replace(MASTER, connected=False), replace(SLAVE, track=None)]) is None
    idle = replace(MASTER, mode="NONE")
    assert route_index([idle, idle]) == 0
    assert route_index([idle, replace(idle, track=LIVE)]) == 1
    assert route_error(idle, idle) is None
    assert control_track_id(idle, idle) == "42"
    assert replaceable_track_id(idle, idle) is None


def test_conflicting_reports_and_ambiguous_routes():
    first = replace(MASTER, track=LIVE)
    second = replace(SLAVE, track=replace(LIVE, track_id="43"))
    assert metadata_index([first, second]) is None
    assert route_error(first, second) == "stereo_pair_conflict"
    assert route_error(first, replace(second, track_stale=True)) is None
    assert route_error(first, MASTER) == "stereo_pair_conflict"
    assert control_track_id(first, second) is None
    assert route_error(SLAVE, MASTER) == "stereo_route_unknown"
    assert route_error(first, replace(SLAVE, invalid_mode=True)) == "stereo_route_unknown"
    assert route_error(first, replace(SLAVE, pair_active=False)) == "stereo_route_unknown"


def test_r2_follower_stuck_at_eof_requires_both_reported_positions():
    stopped = replace(MASTER, track=replace(PAUSED, position=100))
    playing = replace(SLAVE, track=replace(LIVE, position=100))
    assert track_finished(stopped, playing)
    assert metadata_index([playing, stopped]) == 1
    assert replaceable_track_id(stopped, playing) == "42"
    assert start_error("confirmed", stopped, playing, pair_target=True) is None
    assert play_action(stopped, playing) == "restart"
    assert start_error("confirmed", stopped, playing) == "stereo_partner_busy"
    assert not track_finished(MASTER, playing)
    assert not track_finished(stopped, replace(playing, track=LIVE))
    assert not track_finished(
        stopped, replace(playing, track=replace(LIVE, position=100, buffering=True))
    )


def test_playing_and_paused_controls():
    first, second = replace(MASTER, track=LIVE), replace(SLAVE, track=LIVE)
    assert play_action(first, second) == "playing"
    assert replaceable_track_id(first, second) == "42"
    assert start_error("confirmed", first, second, pair_target=True, replacing=True) is None
    assert play_action(MASTER, SLAVE) == "play"
    assert control_track_id(MASTER, SLAVE) == "42"
    assert replaceable_track_id(MASTER, SLAVE) is None
    assert control_track_id(MASTER, replace(SLAVE, track=replace(PAUSED, track_id="43"))) is None
    assert control_track_id(first, replace(second, track=replace(LIVE, buffering=True))) is None


@pytest.mark.parametrize(
    ("status", "own", "peer", "error"),
    [
        ("unpaired", MASTER, None, None),
        ("incomplete", MASTER, replace(SLAVE, track=LIVE), "stereo_partner_busy"),
        ("incomplete", MASTER, None, "stereo_pair_incomplete"),
        ("confirmed", MASTER, replace(SLAVE, connected=False), "stereo_partner_offline"),
        ("confirmed", MASTER, replace(SLAVE, track=None), "stereo_partner_unknown"),
        ("confirmed", replace(MASTER, connected=False), SLAVE, "stereo_member_offline"),
        (
            "confirmed",
            replace(MASTER, track=replace(PAUSED, playing_known=False)),
            SLAVE,
            "stereo_member_unknown",
        ),
        ("confirmed", replace(MASTER, track=LIVE), SLAVE, "stereo_member_busy"),
        ("confirmed", replace(MASTER, state_stale=True), SLAVE, "stereo_partner_stale"),
        ("confirmed", MASTER, replace(SLAVE, track_stale=True), "stereo_partner_stale"),
        ("confirmed", replace(MASTER, track_stale=True), SLAVE, "stereo_member_stale"),
    ],
)
def test_start_guards(status, own, peer, error):
    assert start_error(status, own, peer, pair_target=True) == error


def test_one_sided_playback_requires_play_without_shared_control():
    assert play_action(MASTER, replace(SLAVE, connected=False)) == "play"
