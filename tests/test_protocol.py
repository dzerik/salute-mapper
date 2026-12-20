"""Protocol boundaries tested against small hand-checked packets."""

import pytest

from sberhome_mapper import Device, Feature, HVACMode, MappingError
from sberhome_mapper.codecs import C2CCodec, GatewayCodec


@pytest.mark.parametrize("codec", [GatewayCodec, C2CCodec])
def test_command_is_consistent_and_disallows_read_only_data(codec):
    c = codec(Device.climate())
    off = Feature("on_off", False)
    mode = Feature("hvac_work_mode", HVACMode.COOL)
    with pytest.raises(MappingError):
        c.encode_command([off, mode])
    with pytest.raises(MappingError):
        c.decode_command([c.encode(off), c.encode(mode)])
    with pytest.raises(MappingError):
        c.encode_command([])
    with pytest.raises(MappingError):
        c.encode_state([off, off])
    with pytest.raises(MappingError):
        c.decode_command([c.encode(Feature("temperature", 21))])


@pytest.mark.parametrize(
    "raw",
    [
        "123",
        True,
        None,
        [],
        {},
        {"key": "light_colour", "type": "COLOR", "color_value": {"h": 367, "s": 0, "v": 15}},
        {"key": "on_off", "type": "BOOL", "bool_value": 1},
        {"key": "on_off", "type": "BOOL", "bool_value": True, "integer_value": 1},
        {"key": "light_brightness", "type": "INTEGER", "integer_value": "10"},
        {"key": "invalid", "type": "BOOL", "bool_value": True},
    ],
)
def test_bad_gateway_packet_raises_mapping_error(raw):
    with pytest.raises(MappingError):
        GatewayCodec(Device.light()).decode(raw)


@pytest.mark.parametrize(
    "payload",
    [
        "100",
        {"type": "INTEGER", "integer_value": 42},
        {"type": "INTEGER", "integer_value": "1e2"},
        {"type": "INTEGER", "integer_value": "99"},
        {"type": "INTEGER", "integer_value": "901"},
        {"type": "FLOAT", "float_value": 170.5},
        {"type": "INTEGER", "integer_value": "102", "bool_value": True},
        {"type": "INTEGER"},
    ],
)
def test_c2c_brightness_rejects_bad_envelope_or_range(payload):
    with pytest.raises(MappingError):
        C2CCodec(Device.light()).decode({"key": "light_brightness", "value": payload})


def test_modes_only_in_c2c_vocabulary():
    codec = C2CCodec(
        Device.climate(fan_modes=("Auto", "boost", "Turbo", "Custom"), presets=("boost", "sleep"))
    )
    assert codec.device.fan.action("turbo") == ("set_fan_mode", "fan_mode", "boost")
    assert codec.device.fan.read("custom") is None
    with pytest.raises(MappingError):
        codec.device.fan.action("low")
    for mode, c2c in [
        (HVACMode.COOL, "cooling"),
        (HVACMode.HEAT, "heating"),
        (HVACMode.AUTO, "auto"),
        (HVACMode.DRY, "dehumidification"),
        (HVACMode.FAN_ONLY, "ventilation"),
    ]:
        wire = codec.encode(Feature("hvac_work_mode", mode))
        assert wire["value"]["enum_value"] == c2c
        assert codec.decode(wire) == Feature("hvac_work_mode", mode)
    with pytest.raises(MappingError):
        codec.decode({"key": "hvac_work_mode", "value": {"type": "ENUM", "enum_value": "cool"}})
    with pytest.raises(MappingError):
        codec.encode(Feature("hvac_work_mode", "cooling"))
    assert (
        GatewayCodec(codec.device)
        .decode({"key": "hvac_work_mode", "type": "ENUM", "enum_value": "fan"})
        .value
        == HVACMode.FAN_ONLY
    )
