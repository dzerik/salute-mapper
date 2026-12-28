"""Gateway field conversion, partial reports and legacy command builders."""

import pytest

from salute_mapper import Device, Feature, MappingError
from salute_mapper.codecs import GatewayCodec
from salute_mapper.gateway_climate import climate_config_for
from salute_mapper.gateway_commands import GatewayCommands
from salute_mapper.gateway_entities import map_device_to_entities
from salute_mapper.gateway_light import (
    light_command,
    light_config_from_device,
    light_state_from_device,
)
from salute_mapper.gateway_profiles import feature_profile
from salute_mapper.gateway_registry import CATEGORIES, FEATURES, CategoryRule, FeatureRule
from salute_mapper.gateway_state import PrimaryState, command_values, merge_readings, primary_state
from salute_mapper.gateway_values import (
    CURRENT_SCALE,
    BoolCodec,
    EnumBoolCodec,
    EnumCodec,
    FloatCodec,
    IntegerCodec,
    IntegerScaleCodec,
    TemperatureCodec,
    VolumeCodec,
)
from salute_mapper.records import JsonReading


@pytest.mark.parametrize(
    ("codec", "wire", "expected", "encoded"),
    [
        (IntegerCodec(), "42", 42, 42),
        (FloatCodec(), "1.25", 1.25, 1.25),
        (IntegerScaleCodec(CURRENT_SCALE), "1250", 1.25, 1250),
        (TemperatureCodec(), "-3.5", -3.5, -3.5),
        (BoolCodec(), 0, False, False),
        (EnumCodec(), "HDMI1", "HDMI1", "HDMI1"),
        (EnumBoolCodec(frozenset({"any_motion"})), "any_motion", True, None),
        (VolumeCodec(), "46", 0.46, 46),
    ],
)
def test_nullable_gateway_values(codec, wire, expected, encoded):
    assert codec.to_ha(None) is None
    assert codec.to_sber(None) is None
    reading = codec.to_ha(wire)
    assert reading == expected
    assert type(reading) is type(expected)
    result = codec.to_sber(reading)
    assert result == encoded
    assert type(result) is type(encoded)


@pytest.mark.parametrize(
    "codec", [IntegerCodec(), IntegerScaleCodec(CURRENT_SCALE), TemperatureCodec()]
)
@pytest.mark.parametrize("invalid", ["medium", {"value": 20}])
def test_mismatched_numeric_features_are_ignored(codec, invalid):
    assert codec.to_ha(invalid) is None
    assert codec.to_sber(invalid) is None


def test_invalid_float_reading_does_not_break_other_entities():
    assert FloatCodec().to_ha("unavailable") is None


@pytest.mark.parametrize(
    "codec", [FloatCodec(), IntegerScaleCodec(CURRENT_SCALE), TemperatureCodec()]
)
def test_boolean_is_not_a_measurement(codec):
    assert codec.to_ha(False) is None


def test_feature_updates_keep_custom_keys_and_skip_missing_values():
    updates = {"volume_int": 0.456, "source": None, "custom": "abc", "mute": False}
    assert list(command_values(updates)) == [
        ("volume_int", 46),
        ("custom", "abc"),
        ("mute", False),
    ]


def test_merge_preserves_confirmed_power_and_uses_newer_climate_setpoint():
    reported = [
        JsonReading.from_mapping({}),
        JsonReading.from_mapping({"key": "on_off", "bool_value": True, "last_sync": "2026-03-02"}),
        JsonReading.from_mapping(
            {"key": "hvac_temp_set", "integer_value": 20, "last_sync": "2026-03-02"}
        ),
        JsonReading.from_mapping({"key": "temperature", "integer_value": "23"}),
    ]
    desired = [
        JsonReading.from_mapping({"key": "on_off", "bool_value": False, "last_sync": "2026-03-01"}),
        JsonReading.from_mapping(
            {"key": "hvac_temp_set", "float_value": 22.5, "last_sync": "2026-03-03"}
        ),
    ]
    declared = {"temperature": "FLOAT", "hvac_temp_set": "INTEGER"}
    values, assumed = merge_readings("hvac_ac", reported, desired, declared)
    assert values == {"on_off": True, "hvac_temp_set": 22, "temperature": 23.0}
    assert isinstance(values["temperature"], float)
    assert not assumed


def test_binary_sensor_uses_consumed_feature_or_connectivity_without_category():
    assert primary_state("binary_sensor", {"online": True}) == PrimaryState(
        "on", state_key="online"
    )
    assert primary_state(
        "binary_sensor", {"on_off": True, "motion": False}, frozenset({"motion", "on_off"})
    ) == PrimaryState("off", state_key="motion")


def test_unknown_primary_platform_keeps_known_secondary_entities(monkeypatch):
    monkeypatch.setitem(CATEGORIES, "socket", CategoryRule("custom", frozenset({"on_off"})))
    record = {
        "id": "outlet",
        "primary_category_slug": "socket",
        "reported_state": [
            {"key": "on_off", "bool_value": True},
            {"key": "current", "integer_value": "250"},
        ],
    }
    entities = map_device_to_entities(record)
    assert [(entity.state_attribute_key, entity.state) for entity in entities] == [
        ("current", 0.25)
    ]


def test_invalid_or_ambiguous_types_do_not_hide_the_rest_of_a_report():
    codec = GatewayCodec(Device.light())
    ambiguous = {"key": "on_off", "bool_value": True, "integer_value": 0}
    mismatch = {"key": "light_brightness", "type": "BOOL", "bool_value": True}
    for packet in (ambiguous, mismatch):
        with pytest.raises(MappingError):
            codec.decode(packet)
    report = codec.read_reported([ambiguous, mismatch, {"key": "on_off", "bool_value": False}])
    assert report.skipped == ("on_off", "light_brightness")
    assert report.features == (Feature("on_off", False),)


@pytest.fixture
def commands():
    return GatewayCommands(
        boolean=lambda key, value: (key, "BOOL", value),
        integer=lambda key, value: (key, "INTEGER", value),
        enum=lambda key, value: (key, "ENUM", value),
    )


def test_power_and_secondary_features_use_their_own_keys(commands):
    assert commands.switch(device_id="socket", is_on=False) == [("on_off", "BOOL", False)]
    assert commands.switch(device_id="socket", state_key="child_lock", is_on=True) == [
        ("child_lock", "BOOL", True)
    ]
    assert commands.button_press(device_id="intercom", key="reject_call") == [
        ("reject_call", "BOOL", True)
    ]


def test_invalid_commands_are_rejected_before_encoding(commands):
    with pytest.raises(ValueError, match="preset_mode"):
        commands.fan_preset(device_id="fan", preset_mode="")
    with pytest.raises(ValueError, match="open_percentage"):
        commands.cover_position(device_id="cover", position=101)


def test_partial_climate_snapshot_keeps_default_fan_choices(commands):
    config = climate_config_for("hvac_ac", {"reported_state": [{"key": "temperature"}]})
    assert config == climate_config_for("hvac_ac")
    assert commands.climate_set_fan_mode(device_id="ac", fan_mode="high", config=config) == [
        ("hvac_air_flow_power", "ENUM", "high")
    ]
    with pytest.raises(ValueError, match="fan_mode"):
        commands.climate_set_fan_mode(device_id="ac", fan_mode="quiet", config=config)


def test_custom_unbounded_number_still_uses_wire_scale():
    rule = FeatureRule("number", FEATURES["current"].attribute)
    profile = feature_profile("current_limit", rule=rule, scale=CURRENT_SCALE)
    assert not profile.limits
    assert profile.action("current_limit", 1.25) == (("current_limit", 1250),)


def test_partial_white_lamp_skips_incomplete_colour_and_scene_descriptors():
    device = {
        "attributes": [
            {"key": "light_mode", "enum_values": {"values": ["white", "scene"]}},
            {"key": "light_scene"},
            {"key": "light_brightness"},
            {"key": "light_colour", "color_values": {"h": {"min": 0, "max": 100}}},
            {"key": "light_colour_temp", "int_values": {"range": {"min": 1, "max": 1000}}},
        ],
        "desired_state": [
            {"key": "light_mode", "enum_value": "white"},
            {"key": "light_colour_temp", "integer_value": "1000"},
        ],
    }
    config = light_config_from_device(device)
    assert not config.has_colour and not config.has_brightness
    assert config.profile().action("effect", "reading") is None
    state = light_state_from_device(device, config)
    assert state["color_temp_kelvin"] == config.real_color_temp_range[1]
    assert state["brightness"] is None
    assert state["hs_color"] is None
    assert light_command(config, is_on=True) == {"on_off": True}
