import pytest

from sberhome_mapper import HSV, Device, Feature, HVACMode, MappingError
from sberhome_mapper.codecs import C2CCodec, GatewayCodec
from sberhome_mapper.ha import HomeAssistantMapper, ServiceCall


def test_ac_read_query_and_command_keep_supported_modes():
    ac = Device.climate(fan_modes=("Auto", "LOW"), presets=("Boost", "Sleep"))
    ha = HomeAssistantMapper(ac)
    features = ha.read(
        "cool",
        {"temperature": 22, "current_temperature": 24.5, "fan_mode": "LOW", "preset_mode": "Boost"},
    )
    packets = C2CCodec(ac).encode_state(features)
    assert {
        p["key"]: p["value"].get("enum_value") for p in packets if p["value"]["type"] == "ENUM"
    } == {"hvac_work_mode": "cooling", "hvac_air_flow_power": "turbo"}
    state = ha.as_state(GatewayCodec(ac).decode_state(GatewayCodec(ac).encode_state(features)))
    assert state["state"] == "cool"
    assert state["attributes"]["current_temperature"] == 24.5
    assert state["attributes"]["temperature"] == 22
    assert ha.to_services([Feature("hvac_air_flow_power", "turbo")]) == [
        ServiceCall("climate", "set_preset_mode", {"preset_mode": "Boost"})
    ]
    assert ha.from_service("set_preset_mode", {"preset_mode": "Boost"}) == (
        Feature("hvac_air_flow_power", "turbo"),
    )
    assert ha.from_service("set_hvac_mode", {"hvac_mode": "off"}) == (Feature("on_off", False),)
    assert ha.from_service("set_hvac_mode", {"hvac_mode": "cool"}) == (
        Feature("on_off", True),
        Feature("hvac_work_mode", HVACMode.COOL),
    )
    assert ha.as_state(ha.read("unavailable", {}))["state"] == "unavailable"
    assert ha.to_services([Feature("on_off", True), Feature("hvac_work_mode", HVACMode.HEAT)]) == [
        ServiceCall("climate", "set_hvac_mode", {"hvac_mode": "heat"})
    ]


def test_light_keeps_colour_when_only_brightness_changes():
    device = Device.light()
    ha = HomeAssistantMapper(device)
    state = {"brightness": 128, "hs_color": (120, 50), "color_mode": "hs"}
    current = ha.read("on", state)
    assert ha.as_state(current) == {"state": "on", "attributes": state}
    request = ha.from_service("turn_on", {"brightness": 64}, current=state)
    assert Feature("light_colour", HSV(120, 50, 64)) in request
    assert "light_mode" not in [f.key for f in request]
    assert ha.to_services(request) == [
        ServiceCall("light", "turn_on", {"brightness": 64, "hs_color": (120, 50)})
    ]
    assert ha.to_services(ha.from_service("turn_on", {"color_temp_kelvin": 3500})) == [
        ServiceCall("light", "turn_on", {"color_temp_kelvin": 3500})
    ]
    assert ha.to_services(ha.from_service("turn_on", {"brightness": 0})) == [
        ServiceCall("light", "turn_off", {})
    ]
    with pytest.raises(MappingError):
        ha.from_service("turn_on", {"hs_color": (10, 30), "color_temp_kelvin": 3000})


def test_socket_attributes_and_switch_commands():
    ha = HomeAssistantMapper(Device.socket())
    attributes = {"current": 1.25, "voltage": 230, "power": 280}
    assert ha.as_state(ha.read("on", attributes)) == {"state": "on", "attributes": attributes}
    assert ha.to_services(ha.from_service("turn_off", {})) == [
        ServiceCall("switch", "turn_off", {})
    ]
    with pytest.raises(MappingError):
        ha.to_services([Feature("current", 1.25)])


def test_fractional_socket_readings_are_rounded_at_wire_boundary():
    device = Device.socket()
    values = HomeAssistantMapper(device).read("on", {"voltage": 230.8, "power": 12.3})
    assert {
        p["key"]: p["value"]["integer_value"]
        for p in C2CCodec(device).encode_state(values)
        if p["value"]["type"] == "INTEGER"
    } == {"power": "12", "voltage": "231"}
    assert GatewayCodec(device).encode(Feature("voltage", 230.8))["integer_value"] == 230


def test_colour_temperature_and_power_only_commands():
    lamp = HomeAssistantMapper(Device.light())
    attrs = {"color_mode": "color_temp", "color_temp_kelvin": 3500, "brightness": 105}
    assert lamp.as_state(lamp.read("on", attrs))["attributes"] == attrs
    assert lamp.to_services([Feature("on_off", True)]) == [ServiceCall("light", "turn_on", {})]
    command = lamp.from_service("turn_on", {"hs_color": (60, 75)}, current=attrs)
    assert Feature("light_colour", HSV(60, 75, 105)) in command
    with pytest.raises(MappingError):
        lamp.to_services([Feature("light_mode", "colour")])
    with pytest.raises(MappingError):
        lamp.from_service("turn_on", {"hs_color": (10,)})
    with pytest.raises(MappingError):
        lamp.from_service("turn_on", {"effect": "foo"})


def test_ha_command_errors_and_setpoint():
    ha = HomeAssistantMapper(Device.climate(fan_modes=("High",)))
    assert ha.to_services(ha.from_service("set_temperature", {"temperature": 24})) == [
        ServiceCall("climate", "set_temperature", {"temperature": 24})
    ]
    assert ha.from_service("set_fan_mode", {"fan_mode": "high"}) == (
        Feature("hvac_air_flow_power", "high"),
    )
    assert ha.as_state(ha.read("off", {})) == {"state": "off", "attributes": {}}
    for cmd, data in [
        ("set_hvac_mode", {"hvac_mode": "invalid"}),
        ("set_fan_mode", {"fan_mode": "auto"}),
        ("turn_on", {"x": True}),
    ]:
        with pytest.raises(MappingError):
            ha.from_service(cmd, data)
    with pytest.raises(MappingError):
        HomeAssistantMapper(Device.socket()).read("cool", {})
    with pytest.raises(MappingError):
        HomeAssistantMapper(Device.socket(child_lock=True)).to_services(
            [Feature("child_lock", True)]
        )
