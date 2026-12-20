import pytest

from sberhome_mapper import CATEGORIES, FEATURES, Device, Feature, MappingError
from sberhome_mapper.codecs import C2CCodec, GatewayCodec
from sberhome_mapper.ha import HomeAssistantMapper, ServiceCall


def mapper(category, **kw):
    return HomeAssistantMapper(Device.for_category(category), **kw)


@pytest.mark.parametrize(
    ("category", "state", "attrs", "feature"),
    [
        ("curtain", "opening", {"current_position": 35}, Feature("open_percentage", 35)),
        (
            "window_blind",
            "open",
            {"current_tilt_position": 50},
            Feature("light_transmission_percentage", 50),
        ),
        ("valve", "closed", {}, Feature("open_state", "close")),
        ("vacuum_cleaner", "returning", {}, Feature("vacuum_cleaner_status", "returning_to_dock")),
        ("tv", "on", {"volume_level": 0.25, "source": "hdmi1"}, Feature("volume_int", 25)),
        ("hvac_fan", "on", {"preset_mode": "medium"}, Feature("hvac_air_flow_power", "medium")),
        (
            "hvac_humidifier",
            "on",
            {"current_humidity": 60, "humidity": 75},
            Feature("hvac_humidity_set", 75),
        ),
        ("hvac_heater", "heat", {"temperature": 26}, Feature("hvac_thermostat_mode", "heating")),
        (
            "hvac_ac",
            "cool",
            {"humidity": 50, "swing_mode": "vertical"},
            Feature("hvac_air_flow_direction", "vertical"),
        ),
        ("kettle", "on", {"current_temperature": 63}, Feature("kitchen_water_temperature", 63)),
        ("sensor_door", "off", {}, Feature("doorcontact_state", False)),
        ("sensor_temp", "20.5", {}, Feature("temperature", 20.5)),
        ("sensor_air", "520", {}, Feature("co2", 520)),
        ("intercom", "on", {}, Feature("incoming_call", True)),
    ],
)
def test_primary_projection(category, state, attrs, feature):
    ha = mapper(category)
    values = ha.read(state, attrs)
    assert feature in values
    assert ha.as_state(values) == {"state": state, "attributes": attrs}
    assert ha.as_state(ha.read("unavailable", attrs)) == {"state": "unavailable", "attributes": {}}


def test_sensor_units_and_linked_entities():
    ha = mapper("sensor_air")
    assert ha.read_entity("temperature", "68", {"unit_of_measurement": "°F"}) == Feature(
        "temperature", 20
    )
    assert ha.read_entity("pm2_5", "0.017", {"unit_of_measurement": "mg/m³"}) == Feature(
        "pm2_5", 17
    )
    assert ha.read_entity("hcho_float", "350", {"unit_of_measurement": "µg/m³"}) == Feature(
        "hcho_float", 0.35
    )
    assert ha.read_entity("humidity", "unknown", {}) is None
    with pytest.raises(MappingError):
        ha.read_entity("temperature", "2", {"unit_of_measurement": "m"})
    states = ha.as_entities(
        [Feature("co2", 425), Feature("humidity", 61), Feature("battery_low_power", False)]
    )
    assert states["humidity"]["state"] == "61"
    assert states["battery_low_power"]["state"] == "off"
    assert states["co2"]["attributes"]["unit_of_measurement"] == "ppm"


def test_repeated_events_have_no_synthetic_off_or_replay():
    ha = mapper("scenario_button")
    for key in ha.device.events:
        assert ha.from_event(key, "remote_double_press") == Feature(key, "double_click")
        assert ha.as_event(Feature(key, "long_press")) == {"key": key, "event_type": "long_press"}
        assert ha.from_event(key, "hold_release") is None
    motion = mapper("sensor_pir")
    assert motion.from_event("pir", "on") == Feature("pir", "pir")
    assert motion.from_event("pir", "off") is None
    assert motion.read("off", {}) == (Feature("online", True),)
    with pytest.raises(MappingError):
        C2CCodec(motion.device).encode_state([Feature("pir", "pir")])


@pytest.mark.parametrize(
    ("category", "feature", "call"),
    [
        ("gate", Feature("open_set", "stop"), ServiceCall("cover", "stop_cover", {})),
        (
            "curtain",
            Feature("open_percentage", 60),
            ServiceCall("cover", "set_cover_position", {"position": 60}),
        ),
        (
            "window_blind",
            Feature("light_transmission_percentage", 40),
            ServiceCall("cover", "set_cover_tilt_position", {"tilt_position": 40}),
        ),
        ("valve", Feature("open_set", "close"), ServiceCall("valve", "close_valve", {})),
        (
            "tv",
            Feature("volume_int", 45),
            ServiceCall("media_player", "volume_set", {"volume_level": 0.45}),
        ),
        (
            "tv",
            Feature("mute", False),
            ServiceCall("media_player", "volume_mute", {"is_volume_muted": False}),
        ),
        (
            "tv",
            Feature("channel_int", 3),
            ServiceCall(
                "media_player",
                "play_media",
                {"media_content_type": "channel", "media_content_id": "3"},
            ),
        ),
        ("tv", Feature("custom_key", "play"), ServiceCall("media_player", "media_play", {})),
        (
            "vacuum_cleaner",
            Feature("vacuum_cleaner_command", "return_to_dock"),
            ServiceCall("vacuum", "return_to_base", {}),
        ),
        (
            "hvac_ac",
            Feature("hvac_air_flow_direction", "no"),
            ServiceCall("climate", "set_swing_mode", {"swing_mode": "off"}),
        ),
        (
            "hvac_humidifier",
            Feature("hvac_humidity_set", 55),
            ServiceCall("humidifier", "set_humidity", {"humidity": 55}),
        ),
        (
            "hvac_fan",
            Feature("hvac_air_flow_power", "medium"),
            ServiceCall("fan", "set_preset_mode", {"preset_mode": "medium"}),
        ),
        (
            "hvac_heater",
            Feature("hvac_temp_set", 26),
            ServiceCall("climate", "set_temperature", {"temperature": 26}),
        ),
        (
            "hvac_air_purifier",
            Feature("hvac_ionization", True),
            ServiceCall("switch", "turn_on", {}, "hvac_ionization"),
        ),
        (
            "kettle",
            Feature("kitchen_water_temperature_set", 80),
            ServiceCall("number", "set_value", {"value": 80}, "kitchen_water_temperature_set"),
        ),
        ("intercom", Feature("unlock", "unlock"), ServiceCall("button", "press", {}, "unlock")),
    ],
)
def test_commands_both_directions(category, feature, call):
    ha = mapper(category, linked=[call.target] if call.target else [])
    assert ha.from_service(call.service, call.data, target=call.target) == (feature,)
    assert ha.to_services([feature]) == [call]
    for codec in (GatewayCodec(ha.device), C2CCodec(ha.device)):
        assert ha.to_services(codec.decode_command(codec.encode_command([feature]))) == [call]


def test_fan_percentages_and_tv_input_names():
    fan = mapper("hvac_fan", fan_percentage=True)
    for n, name in [(10, "quiet"), (25, "low"), (50, "medium"), (75, "high"), (100, "turbo")]:
        cmd = fan.from_service("set_percentage", {"percentage": n})
        assert cmd == (Feature("hvac_air_flow_power", name),)
        assert fan.to_services(cmd) == [ServiceCall("fan", "set_percentage", {"percentage": n})]
    tv = mapper("tv", sources={"hdmi1": "HDMI 1"})
    assert tv.to_services(tv.from_service("select_source", {"source": "HDMI 1"})) == [
        ServiceCall("media_player", "select_source", {"source": "HDMI 1"})
    ]
    assert tv.read("on", {"source": "HDMI 1"})[-1] == Feature("source", "hdmi1")
    assert (
        GatewayCodec(tv.device).encode_command(tv.from_service("volume_up", {}))[0]["key"]
        == "direction"
    )


def test_explicit_bindings_do_not_trigger_unrelated_actions():
    feature = Feature("button_3_event", "double_click")
    action = ServiceCall("script", "turn_on", {}, "kitchen")
    ha = mapper("scenario_button", bindings={feature: action})
    assert ha.to_services([feature]) == [action]
    assert ha.from_service("turn_on", {}, target="kitchen") == (feature,)
    with pytest.raises(MappingError):
        ha.to_services([Feature("button_event", "long_press")])
    with pytest.raises(MappingError):
        mapper("intercom").to_services([Feature("unlock", "unlock")])
    with pytest.raises(MappingError):
        mapper("tv").from_service("volume_set", {"volume_level": 2})
    with pytest.raises(MappingError):
        mapper("tv").to_services([Feature("on_off", True), Feature("direction", "down")])
    with pytest.raises(MappingError):
        mapper("curtain").to_services([Feature("open_set", "stop"), Feature("open_percentage", 55)])


@pytest.mark.parametrize("category", CATEGORIES)
def test_entities_defined_for_every_feature(category):
    ha = mapper(category)
    assert ha.entities.keys() == ha.device.features
    for key, desc in ha.entities.items():
        assert desc.domain and desc.key == key
        if FEATURES[key].type == "ENUM" and FEATURES[key].values:
            assert set(desc.options) == FEATURES[key].values


@pytest.mark.parametrize(
    ("key", "value", "service", "data"),
    [
        ("open_left_percentage", 30, "set_cover_position", {"position": 30}),
        ("open_right_set", "open", "open_cover", {}),
        ("open_rate", "medium", "select_option", {"option": "medium"}),
    ],
)
def test_separate_cover_parts(key, value, service, data):
    ha = mapper("curtain", linked=[key])
    command = ha.from_service(service, data, target=key)
    assert command == (Feature(key, value),)
    [call] = ha.to_services(command)
    assert (call.service, call.data, call.target) == (service, data, key)


def test_remote_and_vacuum_aliases():
    tv = mapper("tv", linked=("number", "direction", "custom_key"))
    for key, value in (("number", 3), ("direction", "down"), ("custom_key", "back")):
        [call] = tv.to_services([Feature(key, value)])
        assert call == ServiceCall("remote", "send_command", {"command": str(value)}, key)
        assert tv.from_service(call.service, call.data, target=key) == (Feature(key, value),)
    assert tv.from_service("media_next_track", {}) == (Feature("channel", "+"),)
    assert tv.from_service("volume_set", {"volume_level": 0.458}) == (Feature("volume_int", 45),)
    for i in range(101):
        assert tv.from_service("volume_set", {"volume_level": i / 100}) == (
            Feature("volume_int", i),
        )
    vac = mapper("vacuum_cleaner")
    assert vac.from_service("start", {}, current={"state": "paused"}) == (
        Feature("vacuum_cleaner_command", "resume"),
    )
    assert vac.read("idle", {})[-1] == Feature("vacuum_cleaner_status", "pause")


def test_more_climate_profiles_and_units():
    heater = mapper("hvac_boiler")
    batch = heater.from_service("set_temperature", {"hvac_mode": "heat", "temperature": 40})
    assert heater.to_services(batch) == [
        ServiceCall("climate", "set_hvac_mode", {"hvac_mode": "heat"}),
        ServiceCall("climate", "set_temperature", {"temperature": 40}),
    ]
    assert heater.from_service("set_preset_mode", {"preset_mode": "eco"}) == (
        Feature("hvac_thermostat_mode", "eco"),
    )
    ac = mapper("hvac_ac")
    for mode in (
        "eco",
        "turbo",
        "fast_cooling",
        "air_purification",
        "self_cleaning",
        "comfortable_sleep",
    ):
        feature = Feature("hvac_work_mode", mode)
        assert ac.to_services([feature]) == [
            ServiceCall("climate", "set_preset_mode", {"preset_mode": mode})
        ]
        assert ac.from_service("set_preset_mode", {"preset_mode": mode}) == (feature,)
        assert (
            ac.as_state(ac.read("auto", {"preset_mode": mode}))["attributes"]["preset_mode"] == mode
        )
    sensor = mapper("sensor_temp")
    assert sensor.read_entity("air_pressure", "1013.25", {"unit_of_measurement": "hPa"}) == Feature(
        "air_pressure", 760
    )
    for value in ("nan", "inf", "bad"):
        with pytest.raises(MappingError):
            sensor.read_entity("temperature", value, {})
    hub = mapper("hub")
    assert hub.as_state(hub.read("off", {})) == {"state": "off", "attributes": {}}


def test_unsupported_arguments_and_targets():
    with pytest.raises(MappingError):
        mapper("relay", linked=["child_lock"])
    with pytest.raises(MappingError):
        mapper("sensor_smoke").from_event("smoke_state", "on")
    with pytest.raises(MappingError):
        mapper("sensor_pir").as_event(Feature("online", True))
    with pytest.raises(MappingError):
        mapper("sensor_water_leak").read("idle", {})
    with pytest.raises(MappingError):
        mapper("intercom").from_service("press", {}, target="unlock")
    with pytest.raises(MappingError):
        mapper("intercom", linked=("unlock",)).from_service("press", {"extra": 1}, target="unlock")
    with pytest.raises(MappingError):
        mapper("tv").from_service(
            "play_media", {"media_content_type": "url", "media_content_id": "1"}
        )
    with pytest.raises(MappingError):
        mapper("tv").as_state([Feature("volume_int", 200)])
    with pytest.raises(MappingError):
        mapper("sensor_air").read_entity("unsupported", "1", {})
    with pytest.raises(MappingError):
        mapper("sensor_pir").read_entity("pir", "on", {})
    with pytest.raises(MappingError):
        mapper("tv", sources={"hdmi1": "HDMI", "hdmi2": "HDMI"})
