"""Cross-check climate model, readings and commands without Home Assistant."""

import pytest

from salute_mapper.c2c_climate import ClimateSnapshot, Setpoint
from salute_mapper.capabilities import ServiceCall
from salute_mapper.gateway_climate import ClimateConfig, climate_config_for


def test_every_offered_mode_resolves_and_recovers_native_spelling():
    snapshot = ClimateSnapshot(
        Setpoint("hvac_ac", 16, 32),
        mode="Heat_Cool",
        modes=("off", "Heat_Cool", "COOL"),
        preset="Unknown",
        presets=("none", "Sleep", "boost"),
        fan_modes=("Low", "HIGH"),
        fan_mode="high",
        horizontal_modes=("Off", "Horizontal"),
        horizontal_mode="Horizontal",
    )
    profile = snapshot.profile()
    for key, values in profile.choices.items():
        assert profile.read()[key] in values
        assert all(profile.action(key, value) is not None for value in values)
        assert profile.action(key, "invalid") is None
    assert profile.action("hvac_work_mode", "auto").data == {"hvac_mode": "Heat_Cool"}
    assert profile.action("hvac_air_flow_power", "high").data == {"fan_mode": "HIGH"}
    assert profile.action("hvac_air_flow_direction", "horizontal") == ServiceCall(
        "climate", "set_swing_horizontal_mode", {"swing_horizontal_mode": "Horizontal"}
    )
    assert profile.action("hvac_night_mode", True).data == {"preset_mode": "Sleep"}
    assert profile.action("hvac_night_mode", False).data == {"preset_mode": "none"}


def test_range_uses_midpoint_and_preserves_width():
    snapshot = ClimateSnapshot(
        Setpoint("hvac_ac", 16, 32, target_range=(19, 23)), target=21, current=19.75
    )
    profile = snapshot.profile()
    assert profile.read()["temperature"] == 197
    assert profile.read()["hvac_temp_set"] == 21
    assert profile.action("hvac_temp_set", 25).data == {
        "target_temp_low": 23,
        "target_temp_high": 27,
    }
    assert profile.action("hvac_temp_set", 45) is None


@pytest.mark.parametrize("category", ["hvac_radiator", "hvac_heater", "hvac_underfloor_heating"])
def test_half_steps_are_valid_native_commands_but_model_uses_whole_degrees(category):
    snapshot = ClimateSnapshot(Setpoint(category, 5, 30, step=0.5), mode="heat", target=21.5)
    profile = snapshot.profile()
    assert profile.limits["hvac_temp_set"] == (5, 30, 1)
    assert profile.read()["hvac_temp_set"] == 22
    assert snapshot.legacy_action("hvac_temp_set", 21.5).data == {"temperature": 21.5}
    assert snapshot.legacy_action("hvac_temp_set", 21.25) is None


def test_unrepresentable_grid_cannot_advertise_setpoints():
    snapshot = ClimateSnapshot(Setpoint("hvac_radiator", 5.5, 29.5, step=1.0), mode="heat")
    profile = snapshot.profile()
    assert "hvac_temp_set" not in profile.describe()
    assert profile.action("hvac_temp_set", 20) is None
    assert snapshot.legacy_action("hvac_temp_set", 20.5) is None


def test_thermostat_selects_auto_over_heat_cool_and_ignores_cooling():
    profile = ClimateSnapshot(
        Setpoint("hvac_boiler", 25, 80, model_step=5),
        domain="water_heater",
        mode="on",
        modes=("COOL", "Heat_Cool", "Auto", "Heat"),
    ).profile()
    key = "hvac_thermostat_mode"
    assert profile.choices[key] == ("auto", "heating")
    assert profile.action(key, "auto") == ServiceCall(
        "water_heater", "set_hvac_mode", {"hvac_mode": "Auto"}
    )
    assert profile.read()[key] == "heating"
    assert "hvac_air_flow_power" not in profile.describe()
    assert profile.action("hvac_temp_set", 80).data == {"temperature": 80}


@pytest.mark.parametrize(
    "category", ["hvac_radiator", "hvac_boiler", "hvac_underfloor_heating", "hvac_heater"]
)
def test_gateway_heating_controls_agree_with_readings(category):
    config = climate_config_for(category)
    assert config is not None
    profile = config.profile({"on_off": True, "hvac_work_mode": "cool"})
    assert profile.choices["hvac_mode"] == ("off", "heat")
    assert profile.read()["hvac_mode"] == "heat"
    assert profile.action("hvac_mode", "cool") is None
    assert profile.action("hvac_mode", "heat") == (("on_off", True),)
    assert profile.action("hvac_mode", "off") == (("on_off", False),)
    assert profile.action("on_off", "false") is None
    assert ("fan_mode" in profile.describe()) == (category == "hvac_heater")
    low, high, step = profile.limits["target_temperature"]
    for value in (low, high):
        assert profile.action("target_temperature", value) == (("hvac_temp_set", value),)
    for value in (low - 1, high + 1, low + 0.5, True):
        assert profile.action("target_temperature", value) is None
    if step > 1:
        assert profile.action("target_temperature", low + 1) is None


def test_gateway_ac_every_advertised_mode_can_be_read_back():
    config = climate_config_for("hvac_ac")
    assert config is not None
    profile = config.profile()
    for key in ("hvac_mode", "fan_mode"):
        for value in profile.choices[key]:
            plan = profile.action(key, value)
            assert plan is not None
            assert config.profile(dict(plan)).read()[key] == value
    assert profile.action("fan_mode", "unknown") is None
    assert (
        config.profile({"on_off": True, "hvac_work_mode": "fan"}).read()["hvac_mode"] == "fan_only"
    )


def test_only_advertised_boolean_and_humidity_values_can_be_planned():
    snapshot = ClimateSnapshot(Setpoint("hvac_ac", 16, 32), humidity=25, presets=("none", "Sleep"))
    profile = snapshot.profile()
    assert profile.read()["hvac_humidity_set"] == 30
    assert profile.limits["hvac_humidity_set"] == (30, 90, 1)
    assert profile.action("hvac_humidity_set", 15) is None
    assert profile.action("hvac_humidity_set", True) is None
    assert profile.action("on_off", "false") is None
    assert profile.action("hvac_night_mode", 1) is None
    assert snapshot.legacy_action("hvac_temp_set", 999).data == {"temperature": 32}


def test_preset_without_hvac_modes_is_delivered_as_a_preset():
    snapshot = ClimateSnapshot(Setpoint("hvac_ac", 16, 32), presets=("Eco",))
    assert snapshot.profile().action("hvac_work_mode", "eco") == ServiceCall(
        "climate", "set_preset_mode", {"preset_mode": "Eco"}
    )


def test_native_ac_step_is_respected_in_both_directions():
    snapshot = ClimateSnapshot(Setpoint("hvac_ac", 16, 31, step=2), target=29)
    profile = snapshot.profile()
    assert profile.limits["hvac_temp_set"] == (16, 30, 2)
    assert profile.read()["hvac_temp_set"] in (28, 30)
    assert profile.action("hvac_temp_set", 25) is None
    assert snapshot.legacy_action("hvac_temp_set", 25) is None
    assert profile.action("hvac_temp_set", 26).data == {"temperature": 26}


@pytest.mark.parametrize("step", [0.0, 0.5])
def test_gateway_rejects_unrepresentable_steps(step):
    with pytest.raises(ValueError, match="integer grid"):
        ClimateConfig(16, 30, step).profile()


def test_gateway_integer_temperature_legacy_contract():
    from salute_mapper.gateway_commands import GatewayCommands

    config = climate_config_for("hvac_ac")
    assert config.profile().limits["target_temperature"] == (16, 30, 1)
    commands = GatewayCommands(tuple, lambda k, v: (k, v), tuple, ValueError)
    assert commands.climate_set_temperature(device_id="ac", temperature=22.0, config=config) == [
        ("hvac_temp_set", 22)
    ]
    with pytest.raises(ValueError):
        commands.climate_set_temperature(device_id="ac", temperature=22.5, config=config)


def test_gateway_float_setpoint_uses_report_and_device_limits():
    device = {
        "attributes": [
            {
                "key": "hvac_temp_set_float",
                "type": "FLOAT",
                "float_values": {"range": {"min": 16, "max": 32}},
            }
        ],
        "desired_state": [
            {"key": "hvac_temp_set_float", "type": "FLOAT", "float_value": 16},
        ],
        "reported_state": [
            {"key": "hvac_temp_set_float", "type": "FLOAT", "float_value": 25.3},
            {"key": "temperature", "type": "FLOAT", "float_value": 23.2},
        ],
    }
    config = climate_config_for("hvac_ac", device)
    assert config.profile().limits["target_temperature"] == (16.0, 32.0, 0.1)
    assert config.read_device(device)["target_temperature"] == 25.3
    assert config.read_device(device)["current_temperature"] == 23.2
    assert config.profile().action("target_temperature", 25.3) == (("hvac_temp_set_float", 25.3),)
    assert climate_config_for("hvac_ac").target_temp_key == "hvac_temp_set"


def test_gateway_float_commands_use_typed_field_and_validate_before_dispatch():
    from salute_mapper.gateway_commands import GatewayCommands

    config = ClimateConfig(16.25, 32.25, 0.5, target_temp_key="hvac_temp_set_float")
    sent = []

    def encode(key, value):
        assert type(value) is float
        sent.append((key, value))
        return value

    commands = GatewayCommands(tuple, tuple, tuple, floating=encode)
    assert commands.climate_set_temperature(device_id="ac", temperature=21.75, config=config) == [
        21.75
    ]
    for bad in (True, "21.75", 21.5, 15.75, 32.75, float("inf"), float("nan")):
        with pytest.raises(ValueError):
            commands.climate_set_temperature(device_id="ac", temperature=bad, config=config)
    assert sent == [("hvac_temp_set_float", 21.75)]
    with pytest.raises(ValueError, match="FLOAT"):
        GatewayCommands(tuple, tuple, tuple).climate_set_temperature(
            device_id="ac", temperature=21.75, config=config
        )


def test_float_wire_type_is_preserved_for_whole_numbers():
    from salute_mapper.gateway_commands import GatewayCommands

    commands = GatewayCommands(tuple, tuple, tuple, floating=lambda key, value: (key, type(value)))
    config = ClimateConfig(16, 32, 1, target_temp_key="hvac_temp_set_float")
    assert commands.climate_set_temperature(device_id="ac", temperature=21.0, config=config) == [
        ("hvac_temp_set_float", float)
    ]


@pytest.mark.parametrize("source", ["reported_state", "desired_state"])
def test_gateway_infers_fractional_target_from_state_without_schema(source):
    device = {source: [{"key": "hvac_temp_set_float", "type": "FLOAT", "float_value": 21.3}]}
    config = climate_config_for("hvac_ac", device)
    assert config.profile().limits["target_temperature"] == (16.0, 30.0, 0.1)
    assert config.read_device(device)["target_temperature"] == 21.3


def test_gateway_uses_declared_integer_key_even_with_stale_float_state():
    device = {
        "attributes": [{"key": "hvac_temp_set", "type": "INTEGER"}],
        "reported_state": [{"key": "hvac_temp_set_float", "type": "FLOAT", "float_value": 21.5}],
        "desired_state": [{"key": "hvac_temp_set", "type": "INTEGER", "integer_value": 20}],
    }
    config = climate_config_for("hvac_ac", device)
    assert config.read_device(device)["target_temperature"] == 20
    assert config.profile().action("target_temperature", 21.5) is None


def test_gateway_climate_recognizes_explicit_step_and_ignores_invalid_metadata():
    key = "hvac_temp_set_float"
    bounds = {"min": 16.25, "max": 27.75, "step": 0.25}
    feature = {"type": "FLOAT", "key": key, "float_values": {"range": bounds}}
    device = {"attributes": [feature]}
    config = climate_config_for("hvac_ac", device)
    assert config.profile().limits["target_temperature"] == (16.25, 27.75, 0.25)
    assert config.profile().action("target_temperature", 27.75) == ((key, 27.75),)
    bounds.update(min=0, max=0, step=0)
    assert climate_config_for("hvac_ac", device).profile().limits["target_temperature"] == (
        16,
        30,
        0.1,
    )
    feature["type"] = "BOOL"
    assert climate_config_for("hvac_ac", device).target_temp_key == "hvac_temp_set"
