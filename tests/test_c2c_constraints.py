"""Direct MQTT compatibility, measurement units and light conversion boundaries."""

import pytest

from salute_mapper import MappingError
from salute_mapper.c2c_climate import ClimateSnapshot, Setpoint
from salute_mapper.c2c_controls import map_event_type, volume_from_attributes
from salute_mapper.c2c_light import LightSnapshot, LinearConverter
from salute_mapper.c2c_measurements import detect_temp_unit, to_celsius, to_mmhg
from salute_mapper.capabilities import Capability, ServiceCall
from salute_mapper.converters import c2c_white, decode_hsv


@pytest.mark.parametrize(
    ("key", "value", "service", "data"),
    [
        ("hvac_air_flow_power", "breeze", "set_fan_mode", {"fan_mode": "breeze"}),
        ("hvac_air_flow_direction", "rotation", "set_swing_mode", {"swing_mode": "both"}),
        ("hvac_work_mode", "cooling", "set_hvac_mode", {"hvac_mode": "cool"}),
        ("hvac_thermostat_mode", "heating", "set_hvac_mode", {"hvac_mode": "heat"}),
        ("hvac_humidity_set", 20, "set_humidity", {"humidity": 20}),
    ],
)
def test_legacy_commands_before_ha_publishes_choices(key, value, service, data):
    snapshot = ClimateSnapshot(Setpoint("hvac_ac", 16, 32))
    assert key not in snapshot.profile().describe()
    assert snapshot.legacy_action(key, value) == ServiceCall("climate", service, data)


def test_legacy_commands_honor_published_choices_and_limits():
    snapshot = ClimateSnapshot(
        Setpoint("hvac_ac", 16, 32),
        modes=("cool", "heat"),
        fan_modes=("Low", "High"),
        presets=("Sleep",),
        humidity=60,
    )
    assert snapshot.legacy_action("hvac_air_flow_power", "low") == ServiceCall(
        "climate", "set_fan_mode", {"fan_mode": "Low"}
    )
    assert snapshot.legacy_action("hvac_air_flow_power", "breeze") is None
    assert snapshot.legacy_action("hvac_night_mode", True) == ServiceCall(
        "climate", "set_preset_mode", {"preset_mode": "Sleep"}
    )
    assert snapshot.legacy_action("hvac_night_mode", False) is None
    assert snapshot.legacy_action("hvac_humidity_set", 20) == ServiceCall(
        "climate", "set_humidity", {"humidity": 30}
    )
    assert snapshot.legacy_action("unknown", "cool") is None


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("hvac_temp_set", True),
        ("hvac_temp_set", float("nan")),
        ("hvac_humidity_set", False),
        ("hvac_work_mode", ""),
        ("hvac_work_mode", "unsupported"),
        ("hvac_air_flow_direction", "diagonal"),
    ],
)
def test_bad_legacy_command_never_launches_a_service(key, value):
    assert ClimateSnapshot(Setpoint("hvac_ac", 16, 32)).legacy_action(key, value) is None


def test_heater_without_step_needs_whole_degrees_within_both_ranges():
    heater = ClimateSnapshot(Setpoint("hvac_heater", 0, 30))
    assert heater.legacy_action("hvac_temp_set", 5) == ServiceCall(
        "climate", "set_temperature", {"temperature": 5}
    )
    for invalid in (4, 5.5, 31):
        assert heater.legacy_action("hvac_temp_set", invalid) is None


def test_legacy_boiler_accepts_lower_temperature_than_published_model():
    boiler = ClimateSnapshot(Setpoint("hvac_boiler", 25, 80), domain="water_heater")
    assert boiler.profile().action("hvac_temp_set", 20) is None
    assert boiler.legacy_action("hvac_temp_set", 20) == ServiceCall(
        "water_heater", "set_temperature", {"temperature": 20}
    )


def test_ac_keeps_required_whole_degree_grid_for_half_degree_offset():
    ac = ClimateSnapshot(Setpoint("hvac_ac", 16.5, 30.5, step=1))
    assert ac.profile().limits["hvac_temp_set"] == (17, 30, 1)
    assert ac.legacy_action("hvac_temp_set", 21.5).data == {"temperature": 21.5}


def test_non_finite_tick_count_is_rejected_before_planning():
    control = Capability("target", lambda value: value, limits=(0, 50, 1e-310))
    assert control.action(20) is None


def test_linear_converter_rejects_bad_limits_and_keeps_previous_calibration():
    converter = LinearConverter()
    converter.set_sber_limits(100, 900)
    converter.set_ha_limits(1, 255)
    with pytest.raises(ValueError, match="sber_side_min"):
        converter.set_sber_limits(100, 100)
    with pytest.raises(ValueError, match="ha_side_min"):
        converter.set_ha_limits(255, 1)
    assert converter.ha_to_sber(0) == 100
    assert converter.ha_to_sber(256) == 900


def test_legacy_mired_limits_replace_previous_kelvin_calibration():
    lamp = LightSnapshot(kelvin=(2700, 6500)).observe(
        is_on=True, modes=("color_temp",), mired_limits=(200, 400), mireds=400
    )
    assert lamp.kelvin is None
    assert lamp.profile().read()["light_colour_temp"] == 0
    assert lamp.direct_action("light_colour_temp", 1000) == ServiceCall(
        "light", "turn_on", {"color_temp_kelvin": 5000}
    )


def test_mode_switch_requires_a_colour_and_can_emulate_white_on_rgb_lamps():
    lamp = LightSnapshot(modes=("rgb",))
    assert lamp.direct_action("light_mode", "colour") is None
    assert lamp.direct_action("light_mode", "white") == ServiceCall(
        "light", "turn_on", {"hs_color": [0, 0]}
    )
    assert LightSnapshot(modes=("onoff",)).direct_action("light_mode", "white") is None


def test_warm_endpoint_preserves_native_kelvin_without_mired_rounding():
    assert c2c_white(0, (2700, 6500), decode=True) == 2700


@pytest.mark.parametrize("raw", [None, {"h": 12, "s": 30}, {"h": 12, "s": 30, "v": 50, "a": 0}])
def test_hsv_requires_exactly_three_named_channels(raw):
    with pytest.raises(MappingError, match="h, s, v"):
        decode_hsv(raw)


@pytest.mark.parametrize(
    ("attributes", "reading", "unit"),
    [
        (None, 20, "c"),
        ({"unit_of_measurement": "°C"}, 20, "c"),
        ({"unit_of_measurement": "°F"}, 68, "f"),
    ],
)
def test_display_unit_is_preserved_while_wire_temperature_is_celsius(attributes, reading, unit):
    assert detect_temp_unit(attributes) == unit
    assert to_celsius(reading, unit) == 20


@pytest.mark.parametrize(
    ("reading", "expected"), [(800, 800), (801, 601), (1013, 760), (1201, 800)]
)
def test_unlabelled_pressure_only_infers_hpa_in_the_documented_window(reading, expected):
    assert to_mmhg(reading, {}) == expected


@pytest.mark.parametrize("event", [None, "", "rotate_left"])
def test_missing_or_unrecognized_events_do_not_produce_clicks(event):
    assert map_event_type(event) is None


def test_volume_defaults_to_silence_and_truncates_fractional_percent():
    assert volume_from_attributes({}) == 0
    assert volume_from_attributes({"volume_level": "0.458"}) == 45


def test_reversed_slider_clamps_to_the_same_value_as_its_nearest_endpoint():
    converter = LinearConverter()
    converter.set_reversed(True)
    assert converter.ha_to_sber(-1) == converter.ha_to_sber(0) == 1000
    assert converter.ha_to_sber(256) == converter.ha_to_sber(255) == 0
    assert converter.sber_to_ha(-1) == converter.sber_to_ha(0) == 255
    assert converter.sber_to_ha(1001) == converter.sber_to_ha(1000) == 0
