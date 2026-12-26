"""Only attribute a complete, unambiguous virtual hub to this installation."""

from dataclasses import replace

import pytest

from salute_mapper.origin import ExportIndex, HubDevice, Origin

HUB = HubDevice("hub", "hub", "HA-SberBridge", "VHub", external_id="scope::root")
BULB = HubDevice("a", "light", "Vendor", "L", "Lamp", "hub", "scope::a")
SWITCH = HubDevice("b", "relay", "Vendor", "R", "Pump", "hub", "scope::b")


def index(*rows, known=True, bridge="entry", target=None):
    exports = target or ExportIndex()
    for row in rows:
        exports.add(
            "light." + row.key,
            known=known,
            name=row.name,
            category=row.category,
            manufacturer=row.manufacturer,
            model=row.model,
            bridge_id=bridge,
            prefix="1234abcd",
        )
    return exports


def test_hub_separates_membership_from_source():
    more = [replace(BULB, key=k, name="Other", external_id="scope::" + k) for k in ("c", "d")]
    exports = index(BULB, SWITCH, *more)
    exports.index_hubs([HUB, *more, replace(SWITCH, name="Renamed"), BULB])
    assert exports.resolve({"id": "a"}) == Origin("confirmed", "vhub_name", "light.a")
    assert exports.resolve({"id": "b"}) == Origin("confirmed", "vhub_model", "light.b")
    assert exports.resolve({"id": "c"}) == Origin("confirmed", "vhub_group")
    assert exports.resolve({"id": "d"}) == Origin("confirmed", "vhub_group")
    assert exports.resolve({"id": "hub"}).status == "unknown"
    assert exports.resolve({"id": "a"}, marker="ha-00000000").status == "conflict"
    assert exports.resolve({"id": "c", "external_id": "light.d"}).source == "light.d"
    exports.index_hubs([HUB, BULB])
    assert exports.resolve({"id": "a"}).status == "unknown"


@pytest.mark.parametrize(
    "records",
    [
        [HUB, BULB],
        [HUB, BULB, replace(SWITCH, manufacturer="Other")],
        [HUB, BULB, replace(SWITCH, external_id="foreign::b")],
        [HUB, BULB, replace(SWITCH, external_id=BULB.external_id)],
        [HUB, BULB, replace(SWITCH, parent_id=None)],
        [HUB, BULB, replace(SWITCH, parent_id="other")],
        [HUB, BULB, SWITCH, replace(SWITCH, key="c", external_id="scope::c")],
        [replace(HUB, external_id=""), BULB, SWITCH],
        [replace(HUB, model="other"), BULB, SWITCH],
        [replace(HUB, manufacturer="Sber"), BULB, SWITCH],
        [HUB, replace(BULB, name="X"), replace(SWITCH, name="Y")],
    ],
)
def test_unrelated_or_incomplete_trees(records):
    exports = index(BULB, SWITCH)
    exports.index_hubs(records)
    assert exports.resolve({"id": "a"}).status != "confirmed"


def test_repeated_fingerprint_or_pending_exports():
    other = [
        replace(
            item,
            key="x" + item.key,
            parent_id="xhub" if item.parent_id else None,
            external_id="other::" + item.key,
        )
        for item in [HUB, BULB, SWITCH]
    ]
    rows = [HUB, BULB, SWITCH]
    exports = index(BULB, SWITCH)
    exports.index_hubs(rows + other)
    assert exports.resolve({"id": "a"}) == Origin("ambiguous", "multiple_hubs")
    assert exports.resolve({"id": "xb"}).source is None
    index(BULB, SWITCH, bridge="second", target=exports)
    exports.index_hubs(rows)
    assert exports.resolve({"id": "a"}).status == "ambiguous"
    pending = index(BULB, SWITCH, known=False)
    pending.index_hubs(rows)
    assert pending.resolve({"id": "a"}).status == "unknown"
    split = index(BULB)
    index(SWITCH, bridge="second", target=split)
    split.index_hubs(rows)
    assert split.resolve({"id": "a"}).status == "unknown"


def test_hardware_conflicting_with_indexed_hub_member_is_not_a_loop():
    exports = index(BULB, SWITCH)
    exports.add("light.other", known=True, hardware_serial="serial-other", prefix="1234abcd")
    exports.index_hubs([HUB, BULB, SWITCH])
    assert exports.resolve({"id": "a"}).source == "light.a"
    assert exports.resolve({"id": "a"}, marker="serial-other") == Origin(
        "conflict", "different_ids"
    )
