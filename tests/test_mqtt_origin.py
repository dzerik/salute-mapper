"""Use synthetic Gateway records to exercise MQTT controller ownership."""

from base64 import urlsafe_b64encode

import pytest

from salute_mapper.origin import ExportIndex, HubDevice, Origin


def external(value, scope="ns"):
    return scope + "::" + urlsafe_b64encode(value.encode()).decode().rstrip("=")


def hub(login="ctrl-a", scope="ns", key="hub"):
    return HubDevice(key, "hub", "WirenBoard", "hub", external_id=external(login, scope))


def child(key="one", login="ctrl-a", scope="ns", parent="hub", entity="light.one"):
    return HubDevice(
        key, "light", "B2B", "light", "Spot", parent, external(login + "-" + entity, scope)
    )


def test_exact_controller_and_entity_survive_duplicates_and_renames():
    index = ExportIndex()
    rows = [hub()]
    for i in range(54):
        source = f"light.spot_{i}"
        index.add(source, known=True, name="New name", bridge_id="local", mqtt_login="ctrl-a")
        rows.append(child(str(i), entity=source))
    index.index_hubs(reversed(rows))
    for row in rows[1:]:
        origin = index.resolve({"id": row.key, "external_id": row.external_id})
        assert origin == Origin("confirmed", "mqtt_external_id", f"light.spot_{row.key}")
    assert index.resolve({"id": "hub"}) == Origin("confirmed", "mqtt_hub")
    assert "ctrl-a" not in repr(index) and external("ctrl-a").split("::")[1] not in repr(index)
    index.index_hubs([])
    assert index.resolve({"id": "1"}).status == "unknown"


@pytest.mark.parametrize(
    "rows",
    [
        [child()],
        [hub(), child(parent="other")],
        [hub(), child(scope="other")],
        [hub(), child(login="ctrl-a-extra")],
        [hub(login="foreign"), child(login="foreign")],
        [hub(), child(entity="light.missing")],
        [hub(), child(), child("duplicate")],
        [hub(), child(), hub(scope="other", key="another")],
        [hub(), HubDevice("one", "light", "B2B", "light", parent_id="hub", external_id="ns::%%%")],
        [hub(), HubDevice("one", "light", "B2B", "light", parent_id="hub", external_id="")],
    ],
)
def test_unknown_or_ambiguous_mqtt_tree_is_not_ours(rows):
    index = ExportIndex()
    index.add("light.one", known=True, mqtt_login="ctrl-a")
    index.index_hubs(rows)
    assert index.resolve({"id": "one"}).status not in ("legacy", "confirmed")
    assert index.resolve({"id": "hub"}).status != "confirmed"


def test_mqtt_requires_confirmation_and_rejects_conflicting_evidence():
    index = ExportIndex()
    index.add("light.one", known=False, mqtt_login="ctrl-a")
    index.index_hubs([hub(), child()])
    assert index.resolve({"id": "one"}).status != "confirmed"
    index = ExportIndex()
    index.add("light.one", known=True, mqtt_login="ctrl-a", prefix="aaaa1111")
    index.add("light.other", known=True, mqtt_login="ctrl-b", bridge_id="b")
    index.index_hubs(
        [
            hub(),
            child(),
            hub("ctrl-b", "two", "second"),
            child("foreign", "ctrl-b", "two", "second"),
        ]
    )
    assert index.resolve({"id": "foreign"}).status == "unknown"
    assert index.resolve({"id": "one"}, marker="ha-bbbb1111").status == "conflict"
    for serial in ("light.other", "light.unknown"):
        assert index.resolve({"id": "one", "serial_number": serial}).status == "conflict"
    assert index.resolve({"id": "one", "serial_number": "light.one"}).source == "light.one"
    index.add("light.one", known=True, bridge_id="second", mqtt_login="ctrl-a")
    index.index_hubs([hub(), child()])
    assert index.resolve({"id": "one"}).status != "confirmed"
