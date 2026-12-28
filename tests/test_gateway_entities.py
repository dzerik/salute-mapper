"""Exercise Gateway import with plain JSON and without Home Assistant."""

from types import SimpleNamespace

import pytest

from salute_mapper.gateway_commands import GatewayCommands
from salute_mapper.gateway_entities import map_device_to_entities, resolve_device_category
from salute_mapper.gateway_profiles import feature_profile, primary_profile
from salute_mapper.gateway_registry import CATEGORIES, FEATURES
from salute_mapper.records import Pair, index_pairs


def speaker(uid, position):
    return {
        "id": uid,
        "parent_id": "P",
        "serial_number": "serial-" + uid,
        "image_set_type": "dt_boom_r2_dark_blue_s",
        "device_info": {"model": "sberboom-r2"},
        "name": {"name": "Boom"},
        "attributes": [{"key": "position", "enum_values": {"values": ["left", "right"]}}],
        "reported_state": [{"key": "position", "type": "ENUM", "enum_value": position}],
        "desired_state": [
            {"key": "position", "type": "ENUM", "enum_value": "right", "last_sync": "2026"}
        ],
    }


def snapshot():
    return {
        "P": {
            "id": "P",
            "image_set_type": "dt_stereopair_x",
            "device_info": {"model": "stereopair"},
            "reported_state": [
                {"key": "online", "type": "BOOL", "bool_value": False, "enum_value": None}
            ],
        },
        "L": speaker("L", "left"),
        "R": speaker("R", "right"),
    }


def test_pair_identity_survives_swapped_channels():
    devices = snapshot()
    homes = dict.fromkeys(devices, "home")
    pair = index_pairs(devices, homes)["P"]
    assert pair.members == (("left", "L"), ("right", "R"))
    assert map_device_to_entities(devices["P"]) == []
    topo, online = map_device_to_entities(devices["P"], pair=pair)
    assert (topo.state, online.state) == ("confirmed", "off")
    assert online.unique_id == f"stereo_{pair.pair_id}_online"
    devices.update(L=speaker("L", "right"), R=speaker("R", "left"))
    swapped = index_pairs(devices, homes)["P"]
    assert swapped.members == (("left", "R"), ("right", "L"))
    assert swapped.pair_id == pair.pair_id
    assert map_device_to_entities(devices["P"], pair=swapped) == [topo, online]


def test_pairs_do_not_link_by_name_or_unconfirmed_desired_state():
    devices = snapshot()
    homes = dict.fromkeys(devices, "home")
    assert index_pairs(devices, {**homes, "R": "other"})["P"] == Pair("conflict")
    devices["R"]["serial_number"] = devices["L"]["serial_number"]
    assert index_pairs(devices, homes)["P"] == Pair("conflict")
    devices["R"] = speaker("R", "left")
    assert index_pairs(devices, homes)["P"] == Pair("conflict")
    devices["R"] = speaker("R", "none")
    assert index_pairs(devices, homes)["P"] == Pair("incomplete")
    assert index_pairs({"P": devices["P"]}, homes)["P"].members == ()


def test_read_only_channel_can_become_writable_without_renaming_it():
    d = speaker("L", "left")
    _, sensor, select = map_device_to_entities(d)
    assert sensor.state == select.state == "left"
    assert sensor.options == select.options == ("left", "right")
    assert not select.enabled_by_default and not select.allows_command(d)
    d["commands"] = [{"key": "position"}]
    assert select.allows_command(d)
    assert not sensor.allows_command(d)
    updated = map_device_to_entities(d)[-1]
    assert updated.enabled_by_default and select.unique_id == updated.unique_id
    assert not updated.allows_command(None)


@pytest.mark.parametrize(
    ("record", "category"),
    [
        ({"device_info": {"product_id": "sberboom-r2"}}, "sber_speaker"),
        (
            {
                "device_info": {"product_id": "sberboom-r2"},
                "full_categories": [{"slug": "unknown"}],
            },
            None,
        ),
        ({"device_info": {"model": "stereopair"}, "image_set_type": "tv"}, None),
        ({"full_categories": [{"slug": "tv"}], "image_set_type": "dt_boom_r2_s"}, "tv"),
        ({"name": "SberBoom", "reported_state": [{"key": "online", "bool_value": True}]}, None),
    ],
)
def test_category_evidence(record, category):
    assert resolve_device_category(record) == category
    if category is None:
        assert map_device_to_entities(record) == []


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ({"motion_state": True, "pir": False}, ("pir", "off")),
        ({"pir": None, "motion_state": True}, ("motion_state", "on")),
        ({"motion_state": False}, ("motion_state", "off")),
    ],
)
def test_motion_state_prefers_a_real_pir_reading(values, expected):
    (entity,) = map_device_to_entities(
        {
            "image_set_type": "sensor_pir",
            "reported_state": [{"key": k, "bool_value": v} for k, v in values.items()],
        }
    )
    assert (entity.state_attribute_key, entity.state) == expected


@pytest.mark.parametrize(("category", "prefix"), [("socket", "cur_"), ("relay", "")])
@pytest.mark.parametrize(
    ("declared", "reported", "integer", "decimal", "expected"),
    [
        ("FLOAT", "INTEGER", "233", 0, 233),
        ("INTEGER", "FLOAT", 0, 234.51, 234.51),
        ("FLOAT", "FLOAT", 0, 0.38, 0.38),
        ("FLOAT", "INTEGER", 0, 230.5, 0),
        ("INTEGER", "FLOAT", 2, 0.0, 0),
        ("FLOAT", None, 0, 232.75, 232.75),
        ("FLOAT", "INTEGER", None, 232.75, 232.75),
    ],
)
def test_meter_uses_reported_field(
    category, prefix, declared, reported, integer, decimal, expected
):
    key = prefix + "voltage"
    record = {
        "id": "plug",
        "full_categories": [{"slug": category}],
        "attributes": [{"key": key, "type": declared}],
        "reported_state": [
            {"key": key, "type": reported, "integer_value": integer, "float_value": decimal}
        ],
    }
    sensor = next(e for e in map_device_to_entities(record) if e.unique_id == f"plug_{key}")
    assert sensor.state == expected
    assert sensor.unit_of_measurement == "V"


def test_meter_ignores_desired_placeholders_without_affecting_switch_commands():
    record = {
        "id": "plug",
        "image_set_type": "cat_socket_m",
        "reported_state": [
            {"key": "on_off", "type": "BOOL", "bool_value": False},
            {"key": "cur_voltage", "type": "INTEGER", "integer_value": 233, "float_value": 0},
            {"key": "cur_power", "type": "FLOAT", "float_value": 0.38, "integer_value": 0},
            {"key": "cur_current", "type": "INTEGER", "integer_value": 100},
        ],
        "desired_state": [
            {"key": "on_off", "type": "BOOL", "bool_value": True, "last_sync": "2026-01-02"},
            {"key": "cur_voltage", "type": "FLOAT", "float_value": 0, "last_sync": "2026-01-02"},
            {"key": "cur_power", "type": "FLOAT", "float_value": 0, "last_sync": "2026-01-02"},
            {
                "key": "cur_current",
                "type": "INTEGER",
                "integer_value": 0,
                "last_sync": "2026-01-02",
            },
            {"key": "power", "type": "INTEGER", "integer_value": 0, "last_sync": "2026-01-02"},
        ],
    }
    states = {e.unique_id: e.state for e in map_device_to_entities(record)}
    assert states == {
        "plug": "on",
        "plug_cur_voltage": 233,
        "plug_cur_power": 0.38,
        "plug_cur_current": 0.1,
    }


def test_tv_typed_numbers_without_losing_valid_sibling_field():
    tv = {
        "id": "t",
        "image_set_type": "tv",
        "attributes": [{"key": "volume_int", "type": "INTEGER"}],
        "reported_state": [
            None,
            {"key": "on_off", "type": "BOOL", "bool_value": False, "last_sync": "1970-01-01"},
            {"key": "volume_int", "integer_value": "28", "float_value": "invalid", "type": "FLOAT"},
        ],
        "desired_state": [
            {"key": "on_off", "type": "BOOL", "bool_value": True, "last_sync": "2026-01-01"}
        ],
    }
    (entity,) = map_device_to_entities(tv)
    assert entity.state == "on" and entity.attributes["assumed_state"]
    assert entity.attributes["volume_level"] == 0.28


def test_commands_validate_the_whole_batch_before_encoding():
    calls = []

    def emit(k, v):
        calls.append((k, v))
        return k, v

    commands = GatewayCommands(emit, emit, emit)
    with pytest.raises(ValueError, match="preset_mode"):
        commands.fan_turn_on(device_id="f", category="hvac_fan", preset_mode="auto")
    with pytest.raises(ValueError, match="humidity"):
        commands.humidifier_set_humidity(device_id="h", humidity=81)
    with pytest.raises(ValueError, match="sleep_timer"):
        commands.number(device_id="s", key="sleep_timer", value=10.5)
    assert not calls
    assert commands.fan_turn_on(
        device_id="f", category="hvac_air_purifier", preset_mode="auto"
    ) == [("on_off", True), ("hvac_air_flow_power", "auto")]
    assert commands.fan_preset(device_id="f", preset_mode="quiet") == [
        ("hvac_air_flow_power", "quiet")
    ]
    assert commands.number(device_id="s", key="sleep_timer", value=10.0) == [("sleep_timer", 10)]


def test_secondary_controls_share_readings_and_declared_bounds():
    assert not feature_profile("unknown").describe()
    read_only = feature_profile("position", "left", enabled=False)
    assert read_only.read() == {"position": "left"}
    assert read_only.action("position", "right") is None
    humidity = feature_profile("hvac_humidity_set", 45)
    assert humidity.limits == {"hvac_humidity_set": (30, 80, 5)}
    assert humidity.action("hvac_humidity_set", 47) is None
    assert humidity.action("hvac_humidity_set", 50) == (("hvac_humidity_set", 50),)
    for key, rule in FEATURES.items():
        profile = feature_profile(key)
        if rule.platform == "select" and rule.options:
            assert profile.choices[key] == rule.options
            assert profile.action(key, "invalid") is None
        if rule.platform in {"sensor", "binary_sensor", "event"}:
            assert not profile.capabilities
        if rule.platform == "button":
            assert not profile.read() and profile.action(key, True) == (
                (key, rule.command_value or True),
            )


def test_primary_capabilities_are_limited_to_the_selected_class():
    assert not primary_profile("unknown").describe()
    for category, rule in CATEGORIES.items():
        profile = primary_profile(category)
        if rule.primary_platform == "fan":
            assert profile.choices["preset_mode"] == rule.options
        if rule.primary_platform == "humidifier":
            assert profile.choices["mode"] == rule.options
    tv = primary_profile("tv")
    for key, value in (
        ("volume_level", 1.01),
        ("is_volume_muted", 1),
        ("channel", True),
        ("direction", ""),
        ("source", "unknown"),
    ):
        assert tv.action(key, value) is None
    assert primary_profile("vacuum_cleaner").action("command", "unknown") is None


def test_standalone_light_reads_raw_ranges_hsv_and_firmware_mismatches():
    from salute_mapper.gateway_light import light_config_from_device, light_state_from_device

    raw = {
        "attributes": [
            {"key": "light_brightness", "int_values": {"range": {"min": "1", "max": "1000"}}},
            {
                "key": "light_colour",
                "color_values": {
                    k: {"min": 0, "max": v} for k, v in zip("hsv", (360, 100, 100), strict=True)
                },
            },
            {"key": "light_mode", "enum_values": {"values": ["white", "colour", "scene"]}},
            {"key": "light_scene", "enum_values": {"values": ["reading"]}},
        ],
        "desired_state": [
            {"key": "on_off", "type": "BOOL", "bool_value": True},
            {
                "key": "light_brightness",
                "type": "STRING",
                "string_value": "",
                "integer_value": "1000",
            },
            {"key": "light_colour", "color_value": {"h": 120, "s": 0, "v": 0}},
            {"key": "light_mode", "enum_value": "colour"},
        ],
        "reported_state": [
            {"key": "light_mode", "enum_value": "scene"},
            {"key": "light_scene", "enum_value": "reading"},
        ],
    }
    config = light_config_from_device(raw)
    assert config.brightness_range == (1, 1000) and config.has_colour
    state = light_state_from_device(raw, config)
    assert state["brightness"] == 255 and state["hs_color"] == (120, 0)
    assert state["effect"] == "reading"
    raw["desired_state"][2]["color_value"] = {"hue": 0, "saturation": 100, "brightness": 100}
    assert light_state_from_device(raw, config)["hs_color"] == (0, 100)


def test_pure_snapshot_sources_follow_the_device_contract():
    from salute_mapper.gateway_climate import climate_config_for
    from salute_mapper.gateway_openings import cover_state_from_device

    device = {
        "reported_state": [
            {"key": "open_state", "enum_value": "opening"},
            {"key": "open_percentage", "integer_value": "42"},
            {"key": "temperature", "float_value": 21.5},
            {"key": "hvac_temp_set", "integer_value": 17},
        ],
        "desired_state": [
            {"key": "open_percentage", "integer_value": 100},
            {"key": "temperature", "float_value": 0},
            {"key": "on_off", "bool_value": True},
            {"key": "hvac_work_mode", "enum_value": "fan"},
            {"key": "hvac_temp_set", "integer_value": "24"},
        ],
    }
    assert cover_state_from_device(device) == ("opening", 42)
    config = climate_config_for("hvac_ac")
    assert config is not None
    state = config.read_device(device)
    assert state["current_temperature"] == 21.5 and state["target_temperature"] == 24
    assert state["hvac_mode"] == "fan_only"


def test_vacuum_legacy_alias_and_tv_direction_domains():
    def make(key, value):
        return key, value

    commands = GatewayCommands(make, make, make)
    assert commands.vacuum(device_id="v", command="return_to_dock") == [
        ("vacuum_cleaner_command", "return_to_base")
    ]
    with pytest.raises(ValueError):
        commands.tv_volume_step(device_id="t", direction="left")
    with pytest.raises(ValueError):
        commands.tv_direction(device_id="t", direction="+")


def test_typed_builders_never_inherit_an_unrelated_platform_action():
    def emit(k, v):
        return k, v

    commands = GatewayCommands(emit, emit, emit)
    assert commands.switch(device_id="a", state_key="sleep_timer", is_on=False) == [
        ("sleep_timer", False)
    ]
    assert commands.select(
        device_id="a", key="vendor_mode", option="extended", options=("extended",)
    ) == [("vendor_mode", "extended")]
    with pytest.raises(ValueError):
        commands.select(device_id="a", key="vendor_mode", option="bad", options=("extended",))


@pytest.mark.parametrize("category", CATEGORIES)
def test_full_device_projects_every_applicable_feature_once(category):
    from salute_mapper.categories import CATEGORY_TO_HA_PLATFORMS, HA_PLATFORM_TO_CATEGORIES

    rule = CATEGORIES[category]
    platforms = CATEGORY_TO_HA_PLATFORMS[category]
    assert platforms[0] == rule.primary_platform
    assert all(category in HA_PLATFORM_TO_CATEGORIES[p] for p in platforms)
    if category == "sber_stereo_pair":
        devices = snapshot()
        pair = index_pairs(devices, dict.fromkeys(devices, "home"))["P"]
        assert (
            tuple(e.platform for e in map_device_to_entities(devices["P"], pair=pair)) == platforms
        )
        return
    record = {
        "id": "probe",
        "full_categories": [{"slug": category}],
        "reported_state": [{"key": key, "type": "INTEGER", "integer_value": 1} for key in FEATURES],
    }
    entities = map_device_to_entities(record)
    by_id = {e.unique_id: e for e in entities}
    assert len(by_id) == len(entities)
    if rule.consumed_features:
        assert by_id["probe"].platform == rule.primary_platform
    for key, spec in FEATURES.items():
        applicable = (
            spec.platform
            and key not in rule.consumed_features
            and (spec.categories is None or category in spec.categories)
        )
        if applicable:
            assert by_id[f"probe_{key}"].platform == spec.platform
            if spec.categories:
                assert spec.platform in platforms
        else:
            assert f"probe_{key}" not in by_id


def test_gateway_climate_entity_keeps_fractional_setpoint_on_the_main_entity():
    key = "hvac_temp_set_float"
    device = {
        "id": "ac",
        "image_set_type": "hvac_ac",
        "attributes": [{"key": key, "type": "FLOAT"}],
        "reported_state": [
            {"key": "on_off", "type": "BOOL", "bool_value": True},
            {"key": key, "type": "FLOAT", "float_value": 23.75, "integer_value": 0},
        ],
        "desired_state": [
            {"key": key, "type": "FLOAT", "float_value": 16, "last_sync": "2026-12-01"},
        ],
    }
    entities = map_device_to_entities(device)
    assert len(entities) == 1
    assert entities[0].platform == "climate"
    assert entities[0].attributes["temperature"] == 23.75
    assert key in CATEGORIES["hvac_ac"].consumed_features
    assert FEATURES[key].attribute.codec.to_ha(23.75) == 23.75


def test_gateway_legacy_projection_ignores_stale_float_after_switch_to_integer():
    device = {
        "id": "ac",
        "image_set_type": "hvac_ac",
        "attributes": [{"key": "hvac_temp_set", "type": "INTEGER"}],
        "reported_state": [
            {"key": "hvac_temp_set", "type": "INTEGER", "integer_value": 20},
            {"key": "hvac_temp_set_float", "type": "FLOAT", "float_value": 23.75},
        ],
    }
    assert map_device_to_entities(device)[0].attributes["temperature"] == 20


def test_pair_records_support_client_objects_and_legacy_image_type():
    devices = snapshot()
    homes = dict.fromkeys(devices, "home")
    devices["L"].pop("device_info")
    devices["L"]["reported_state"] = [SimpleNamespace(key="position", value="left")]
    devices["R"] = SimpleNamespace(**devices["R"], reported_value=lambda key: "right")
    assert index_pairs(devices, homes)["P"].members == (("left", "L"), ("right", "R"))
    del homes["L"]
    assert index_pairs(devices, homes)["P"] == Pair("incomplete")
    devices["P"]["parent_id"] = "elsewhere"
    assert index_pairs(devices, homes)["P"] == Pair("conflict")
