import pytest

from sberhome_mapper import Device, Feature, HVACMode, MappingError
from sberhome_mapper.codecs import C2CCodec, GatewayCodec


def test_climate_has_two_dialects_for_the_same_reading():
    ac = Device.climate()
    gw, c2c = GatewayCodec(ac), C2CCodec(ac)
    value = Feature("temperature", 24.5)
    packet = {"key": "temperature", "value": {"type": "INTEGER", "integer_value": "245"}}
    assert c2c.encode(value) == packet
    assert gw.encode(value) == {"key": "temperature", "type": "FLOAT", "float_value": 24.5}
    assert gw.decode(gw.encode(value)) == c2c.decode(packet) == value
    mode = Feature("hvac_work_mode", HVACMode.COOL)
    assert gw.encode(mode)["enum_value"] == "cool"
    assert c2c.encode(mode)["value"]["enum_value"] == "cooling"
    assert gw.decode(gw.encode(mode)) == c2c.decode(c2c.encode(mode)) == mode
    assert c2c.encode(Feature("hvac_temp_set", 22))["value"]["integer_value"] == "22"
    assert gw.encode(Feature("hvac_temp_set", 22))["integer_value"] == 22
    with pytest.raises(MappingError):
        gw.decode({"key": "hvac_work_mode", "type": "ENUM", "enum_value": "cooling"})


@pytest.mark.parametrize(("preset", "expected"), [("Boost", "turbo"), ("Sleep", "quiet")])
def test_one_fan_mapping_drives_model_state_and_actions(preset, expected):
    ac = Device.climate(fan_modes=("Auto", "LOW", "High"), presets=("Boost", "Sleep"))
    codec = C2CCodec(ac)
    model = codec.model()
    options = model["allowed_values"]["hvac_air_flow_power"]["enum_values"]["values"]
    assert options == ["auto", "low", "high", "turbo", "quiet"]
    speed = ac.fan.read("LOW", preset)
    assert speed == expected
    command = Feature("hvac_air_flow_power", expected)
    assert codec.decode_command(codec.encode_command([command])) == (command,)
    assert ac.fan.action(expected) == ("set_preset_mode", "preset_mode", preset)
    assert ac.fan.action("low") == ("set_fan_mode", "fan_mode", "LOW")
    with pytest.raises(MappingError):
        codec.encode_command([Feature("hvac_air_flow_power", "medium")])
    with pytest.raises(MappingError):
        codec.encode_command([Feature("temperature", 22.5)])


@pytest.mark.parametrize(("temperature", "expected"), [(24.59, "245"), (-3.27, "-32")])
def test_c2c_climate_truncates_fractional_tenths_like_the_bridge(temperature, expected):
    feature = Feature("temperature", temperature)
    assert C2CCodec(Device.climate()).encode(feature)["value"]["integer_value"] == expected
    assert GatewayCodec(Device.climate()).encode(feature)["float_value"] == temperature


def test_boiler_uses_its_own_documented_temperature_range():
    from sberhome_mapper.ha import HomeAssistantMapper

    attrs = {"temperature": 60, "min_temp": 25, "max_temp": 80, "target_temp_step": 5}
    device = HomeAssistantMapper.from_ha("climate", attrs, category="hvac_boiler").device
    assert device.target == (25, 80, 5)
    codec = C2CCodec(device)
    assert codec.model()["allowed_values"]["hvac_temp_set"]["integer_values"] == {
        "min": "25",
        "max": "80",
        "step": "5",
    }
    command = Feature("hvac_temp_set", 80)
    assert codec.decode_command(codec.encode_command([command])) == (command,)
    for invalid in (20, 77, 85):
        with pytest.raises(MappingError):
            codec.encode_command([Feature("hvac_temp_set", invalid)])
    for category, high in (("hvac_ac", 80), ("hvac_boiler", 85)):
        with pytest.raises(MappingError):
            Device.for_category(category, limits={"hvac_temp_set": (25, high, 5)})


def test_documented_bounds_respect_category_and_integer_grid():
    from sberhome_mapper.ranges import clamp_to_bounds, documented_integer_bounds, narrowed_bounds

    key = "hvac_temp_set"
    assert narrowed_bounds("hvac_ac", key, 20, 85) == (20, 50)
    assert narrowed_bounds("hvac_boiler", key, 20, 85) == (20, 80)
    assert narrowed_bounds("hvac_boiler", key, 0, 0) == (5, 80)
    assert documented_integer_bounds("hvac_boiler", key, 20.4, 79.9) == (21, 79)
    assert documented_integer_bounds("hvac_ac", key, 20.4, 20.9) == (5, 50)
    assert documented_integer_bounds(None, "vendor", 1.1, 1.2) == (1, 1)
    assert clamp_to_bounds(90, None) == 90
    assert clamp_to_bounds(90, (25, 80)) == 80
