"""An exported device must not be inferred from its room or its friendly name."""

from sberhome_mapper.links import choose_channel
from sberhome_mapper.origin import ExportIndex


def test_local_source_and_conflicts():
    index = ExportIndex()
    index.add("light.one", known=True, name="Lamp", category="light", model="M", prefix="abc12345")
    index.add("light.two", known=False)
    assert index.resolve({"external_id": "light.one"}).status == "confirmed"
    assert index.resolve({"serial_number": "light.two"}).status == "possible"
    assert index.resolve({"external_id": "light.one", "id": "light.two"}).status == "conflict"
    assert index.resolve({"external_id": "light.one"}, marker="ha-12345678").status == "conflict"
    assert index.resolve({}, marker="ha-abc12345").status == "possible"
    assert index.resolve({}, marker="a-real-serial").status == "unknown"
    assert index.resolve({}, signature=("Lamp", "light", "M")).status == "possible"
    assert index.resolve({}, signature=("Lamp", "tv", "M")).status == "unknown"
    index.add("light.two", known=True, name="Lamp", category="light", model="M")
    assert index.resolve({}, signature=("Lamp", "light", "M")).source is None
    assert index.resolve({"id": "switch.legacy"}, legacy=True).status == "legacy"


def test_same_device_candidates_only():
    assert choose_channel("switch.a", []) == (None, "no_match")
    assert choose_channel("switch.a", ["sensor.b"]) == (0, "only_candidate")
    assert choose_channel("switch.a", ["sensor.ab", "sensor.a_power"]) == (1, "channel")
    assert choose_channel("switch.a", ["sensor.a", "sensor.a_power"]) == (None, "ambiguous")


def test_hardware_marker_is_not_an_entity_id():
    index = ExportIndex()
    index.add("switch.a", known=True, prefix="abcd1234", hardware_serial="private-device")
    index.add("switch.b", known=True, prefix="abcd1234", hardware_serial="other-device")
    assert index.resolve({}, marker="private-device").status == "possible"
    assert index.resolve({"external_id": "switch.b"}, marker="private-device").status == "conflict"
    index.add("sensor.a_power", known=True, prefix="abcd1234", hardware_serial="private-device")
    result = index.resolve({}, marker="private-device")
    assert result.status == "ambiguous" and result.source is None
    assert "private-device" not in repr(index)
