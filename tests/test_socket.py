import pytest

from salute_mapper import Device, Feature, MappingError
from salute_mapper.codecs import C2CCodec, GatewayCodec


def test_gateway_meter_preserves_fractions_until_c2c_encoding():
    device = Device.socket()
    gateway, mqtt = GatewayCodec(device), C2CCodec(device)
    packet = [
        {"key": "cur_voltage", "type": "FLOAT", "integer_value": 0, "float_value": 234.51},
        {"key": "cur_power", "type": "FLOAT", "integer_value": 0, "float_value": 0.38},
        {"key": "cur_current", "type": "INTEGER", "integer_value": 100, "float_value": 0},
    ]
    report = gateway.read_reported(packet)
    assert report.skipped == ()
    assert report.features == (
        Feature("voltage", 234.51),
        Feature("power", 0.38),
        Feature("current", 0.1),
    )
    assert [mqtt.encode(f)["value"] for f in report.features] == [
        {"type": "INTEGER", "integer_value": "235"},
        {"type": "INTEGER", "integer_value": "0"},
        {"type": "INTEGER", "integer_value": "100"},
    ]


def test_socket_reading_preserves_units_and_restricts_commands():
    device = Device.socket()
    gw, mqtt = GatewayCodec(device), C2CCodec(device)
    meter = Feature("current", 1.25)
    assert gw.decode({"key": "cur_current", "type": "INTEGER", "integer_value": 1250}) == meter
    assert gw.encode(meter) == {"key": "current", "type": "INTEGER", "integer_value": 1250}
    assert mqtt.encode(meter) == {
        "key": "current",
        "value": {"type": "INTEGER", "integer_value": "1250"},
    }
    assert gw.decode_state(gw.encode_state([meter, Feature("power", 900)])) == (
        meter,
        Feature("power", 900),
    )
    assert mqtt.decode(mqtt.encode(meter)) == meter
    assert mqtt.encode_command([Feature("on_off", False)]) == [
        {"key": "on_off", "value": {"type": "BOOL", "bool_value": False}}
    ]
    for codec in [gw, mqtt]:
        for bad in (
            meter,
            Feature("current", 31),
            Feature("child_lock", True),
            Feature("temperature", 21),
        ):
            with pytest.raises(MappingError):
                codec.encode_command([bad])
        with pytest.raises(MappingError):
            codec.encode(Feature("current", 30.01))
    assert (
        GatewayCodec(Device.socket(child_lock=True)).encode(Feature("child_lock", True))[
            "bool_value"
        ]
        is True
    )
