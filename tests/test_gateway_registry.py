"""Compatibility contracts shared by the Gateway API and the HA entity registry."""

from salute_mapper import gateway_registry as registry
from salute_mapper.categories import CATEGORY_TO_HA_PLATFORMS
from salute_mapper.gateway_state import cover_state, primary_state, select_features


def test_registry_covers_both_legacy_and_gateway_only_keys():
    assert set(registry.CATEGORIES) == set(CATEGORY_TO_HA_PLATFORMS)
    assert len(registry.FEATURES) == 105
    assert len(registry.ATTRIBUTES) == 87
    assert registry.ATTRIBUTES["cur_voltage"].codec.to_ha("231.5") == 231.5
    assert registry.FEATURES["cur_voltage"].attribute.codec.to_ha(231.5) == 231.5
    assert registry.ATTRIBUTES["cur_current"].codec.to_ha(1250) == 1.25
    assert "direction" in registry.ATTRIBUTES and "direction" not in registry.FEATURES
    for name, spec in registry.FEATURES.items():
        assert spec.categories is None or spec.categories <= registry.CATEGORIES.keys(), name
        if spec.options:
            assert len(set(spec.options)) == len(spec.options), name


def test_primary_entities_and_extra_features():
    result = primary_state(
        "climate", {"on_off": True, "hvac_work_mode": "fan", "temperature": 22.5}
    )
    assert (
        result and result.state == "fan_only" and result.attributes == {"current_temperature": 22.5}
    )
    assert cover_state("opened") == "open"
    assert cover_state("vendor") == "closed"
    tv = primary_state("media_player", {"volume_int": 29})
    assert tv and tv.state is None and tv.attributes["assumed_state"]
    assert tv.attributes["volume_level"] == 0.29
    assert [
        key
        for key, _ in select_features("socket", {"on_off": True, "current": 50, "position": "left"})
    ] == ["current"]


def test_gateway_cover_settings_and_vacuum_aliases():
    for key in ("curtain", "window_blind", "gate"):
        assert registry.cover_config_for(key).supports_stop
    assert not registry.cover_config_for("valve").supports_set_position
    for value, expected in (("charging", "docked"), ("running", "cleaning"), ("bad", "idle")):
        result = primary_state("vacuum", {"vacuum_cleaner_status": value})
        assert result and result.state == expected


def test_commands_are_usable_without_home_assistant():
    from salute_mapper.gateway_commands import GatewayCommands

    commands = GatewayCommands(
        boolean=lambda key, value: (key, value),
        integer=lambda key, value: (key, value),
        enum=lambda key, value: (key, value),
    )
    assert commands.fan_turn_on(device_id="fan", preset_mode="quiet") == [
        ("on_off", True),
        ("hvac_air_flow_power", "quiet"),
    ]
    assert commands.cover_stop(device_id="cover") == [("open_state", "stop")]
    assert commands.tv_volume(device_id="tv", volume_level=0.458) == [("volume_int", 45)]
    assert commands.vacuum(device_id="vac", command="return_to_base") == [
        ("vacuum_cleaner_command", "return_to_base")
    ]


def test_gateway_uses_declared_wire_types_and_preserves_command_order():
    from salute_mapper.gateway_climate import ClimateConfig
    from salute_mapper.gateway_commands import GatewayCommands

    commands = GatewayCommands(
        boolean=lambda key, value: (key, "BOOL", value),
        integer=lambda key, value: (key, "INTEGER", value),
        enum=lambda key, value: (key, "ENUM", value),
    )
    climate = ClimateConfig(16, 30, 1, has_hvac_modes=True)
    simple = ClimateConfig(16, 30, 1)
    assert commands.climate_set_hvac_mode(device_id="ac", hvac_mode="cool", config=climate) == [
        ("on_off", "BOOL", True),
        ("hvac_work_mode", "ENUM", "cool"),
    ]
    assert commands.climate_set_hvac_mode(device_id="ac", hvac_mode="off", config=simple) == [
        ("on_off", "BOOL", False)
    ]
    assert commands.climate_set_temperature(device_id="ac", temperature=22, config=climate) == [
        ("hvac_temp_set", "INTEGER", 22)
    ]
    assert commands.climate_set_fan_mode(device_id="ac", fan_mode="high", config=climate) == [
        ("hvac_air_flow_power", "ENUM", "high")
    ]
    assert commands.switch(device_id="a", state_key="lock", is_on=False) == [
        ("lock", "BOOL", False)
    ]
    assert commands.button_press(device_id="a", key="press") == [("press", "BOOL", True)]
    assert commands.button_press(device_id="a", key="press", command_value="ok") == [
        ("press", "ENUM", "ok")
    ]
    assert commands.number(device_id="a", key="temp", value=22.5, scale=0.1) == [
        ("temp", "INTEGER", 225)
    ]
    assert commands.select(device_id="a", key="mode", option="on") == [("mode", "ENUM", "on")]
    assert commands.cover_position(device_id="a", position=42) == [("open_set", "INTEGER", 42)]
    assert commands.fan_turn_on(device_id="a") == [("on_off", "BOOL", True)]
    assert commands.fan_turn_off(device_id="a") == [("on_off", "BOOL", False)]
    assert commands.humidifier_set_mode(device_id="a", mode="low") == [
        ("hvac_air_flow_power", "ENUM", "low")
    ]
    assert commands.humidifier_set_humidity(device_id="a", humidity=44) == [
        ("hvac_humidity_set", "INTEGER", 44)
    ]
    assert commands.tv_source(device_id="a", source="hdmi1") == [("source", "ENUM", "hdmi1")]
    assert commands.tv_mute(device_id="a", mute=True) == [("mute", "BOOL", True)]
    assert commands.tv_channel(device_id="a", channel=5) == [("channel_int", "INTEGER", 5)]
    assert commands.tv_custom_key(device_id="a", key="ok") == [("custom_key", "ENUM", "ok")]
    assert commands.tv_direction(device_id="a", direction="up") == [("direction", "ENUM", "up")]
    assert commands.tv_volume_step(device_id="a", direction="+") == [("direction", "ENUM", "+")]


def test_reported_keys_cover_gateway_and_preserve_unmapped_features():
    known = registry.KNOWN_REPORTED_KEYS
    assert registry.ATTRIBUTES.keys() <= known
    assert registry.FEATURES.keys() <= known
    for category in registry.CATEGORIES.values():
        assert category.consumed_features <= known
    assert {"hvac_temp_set_float", "category_override", "staros_switchTracks"} <= known
    assert "staros_switchtracks" not in known
    assert "staros_new_feature" not in known
    assert "staros_switchTracks" not in registry.FEATURES
