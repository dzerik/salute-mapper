import pytest

from sberhome_mapper import Device, Feature, MappingError
from sberhome_mapper.codecs import C2CCodec, GatewayCodec
from sberhome_mapper.ha import HomeAssistantMapper, ServiceCall


def test_select_only_declared_ha_features():
    ha = HomeAssistantMapper.from_ha("light", {"supported_color_modes": ["brightness"]})
    assert ha.device.features == {"on_off", "online", "light_brightness"}
    with pytest.raises(MappingError):
        ha.from_service("turn_on", {"color_temp_kelvin": 3500})
    ha = HomeAssistantMapper.from_ha(
        "climate",
        {
            "hvac_modes": ["cool", "dry", "off"],
            "min_temp": 16,
            "max_temp": 30,
            "fan_modes": ["Auto", "LOW"],
            "preset_modes": ["Sleep", "Boost"],
        },
    )
    model = C2CCodec(ha.device).model()
    assert model["allowed_values"]["hvac_work_mode"]["enum_values"]["values"] == [
        "cooling",
        "dehumidification",
    ]
    assert ha.to_services([Feature("hvac_air_flow_power", "turbo")]) == [
        ServiceCall("climate", "set_preset_mode", {"preset_mode": "Boost"})
    ]
    assert "temperature" not in model["features"]


@pytest.mark.parametrize(
    ("domain", "device_class", "category", "key"),
    [
        ("sensor", "humidity", "sensor_temp", "humidity"),
        ("sensor", "pm25", "sensor_air", "pm2_5"),
        ("binary_sensor", "motion", "sensor_pir", "pir"),
        ("cover", "gate", "gate", "open_set"),
        ("binary_sensor", "smoke", "sensor_smoke", "smoke_state"),
        ("switch", "outlet", "socket", "on_off"),
    ],
)
def test_select_by_device_class(domain, device_class, category, key):
    device = HomeAssistantMapper.from_ha(domain, {"device_class": device_class}).device
    assert device.category == category and key in device.features


def test_ambiguous_and_unknown_profiles_are_rejected():
    for domain in ("sensor", "switch", "something", "binary_sensor"):
        with pytest.raises(MappingError):
            HomeAssistantMapper.from_ha(domain, {})
    with pytest.raises(MappingError):
        GatewayCodec.from_device({"image_set_type": "dt_boom", "name": "Кухня"})
    with pytest.raises(MappingError):
        HomeAssistantMapper.from_ha("cover", {}, category="tv")


def test_gateway_filters_diagnostics_and_narrows_available_modes():
    ac = GatewayCodec.from_device(
        {
            "full_categories": [{"slug": "hvac_ac"}],
            "attributes": [
                {
                    "key": "hvac_temp_set",
                    "int_values": {"range": {"min": 16, "max": 30, "step": 2}},
                },
                {"key": "hvac_work_mode", "enum_values": {"values": ["heat", "cool", "fan"]}},
                {"key": "custom"},
            ],
        }
    )
    assert ac.device.features == {"online", "on_off", "hvac_work_mode", "hvac_temp_set"}
    assert C2CCodec(ac.device).model()["allowed_values"]["hvac_work_mode"]["enum_values"][
        "values"
    ] == ["heating", "cooling", "ventilation"]
    with pytest.raises(MappingError):
        ac.encode_command([Feature("hvac_temp_set", 23)])
    lamp = GatewayCodec.from_device(
        {
            "image_set_type": "dt_ledstrip_l",
            "attributes": [
                {"key": "light_brightness", "int_values": {"range": {"min": 100, "max": 900}}}
            ],
        }
    )
    assert lamp.device.category == "led_strip"
    assert lamp.encode(Feature("light_brightness", 63))["integer_value"] == 297


@pytest.mark.parametrize(
    ("domain", "field", "attr", "service"),
    [
        ("fan", "preset_modes", "preset_mode", "set_preset_mode"),
        ("humidifier", "available_modes", "mode", "set_mode"),
    ],
)
def test_preserve_ha_speed_labels(domain, field, attr, service):
    ha = HomeAssistantMapper.from_ha(domain, {field: ["LOW", "Boost", "unrecognized"]})
    assert ha.device.fan.values == ("low", "turbo")
    assert ha.to_services([Feature("hvac_air_flow_power", "turbo")]) == [
        ServiceCall(domain, service, {attr: "Boost"})
    ]
    assert ha.as_state(ha.read("on", {attr: "LOW"}))["attributes"][attr] == "LOW"
    assert ha.from_service(service, {attr: "Boost"}) == (Feature("hvac_air_flow_power", "turbo"),)


def test_sensor_wire_units_and_untyped_gateway_reports():
    codec = GatewayCodec(Device.for_category("sensor_temp"))
    report = codec.read_reported(
        [
            {"key": "air_pressure", "type": "INTEGER", "integer_value": 1013},
            {"key": "humidity", "type": "FLOAT", "float_value": 38.0},
            {"key": "temperature", "float_value": 23.9},
            {"key": "bad", "bool_value": False},
            None,
        ]
    )
    assert report.skipped == ("bad", "<invalid>")
    assert report.features == (
        Feature("air_pressure", 760),
        Feature("humidity", 38),
        Feature("temperature", 23.9),
    )
    assert codec.encode(report.features[0])["integer_value"] == 1013
    assert C2CCodec(codec.device).encode(report.features[0])["value"]["integer_value"] == "760"


def test_capability_selection_does_not_use_target_as_measurement():
    ac = HomeAssistantMapper.from_ha(
        "climate", {"temperature": 26, "humidity": 50, "target_temp_step": 0.5}
    )
    assert {"temperature", "humidity"}.isdisjoint(ac.device.features)
    assert {"hvac_temp_set", "hvac_humidity_set"} <= ac.device.features
    fan = HomeAssistantMapper.from_ha("fan", {"percentage": 0})
    assert fan.fan_percentage
    tv = HomeAssistantMapper.from_ha(
        "media_player",
        {
            "device_class": "tv",
            "source_list": ["HDMI 1", "Unknown"],
            "volume_level": 0.2,
            "is_volume_muted": True,
        },
    )
    assert tv.device.options("source") == ("hdmi1",)
    assert tv.device.features == {"on_off", "online", "source", "volume_int", "mute"}


def test_gateway_reports_keep_events_out_of_state_batches():
    device = Device.for_category("sensor_pir")
    gw = GatewayCodec(device)
    packets = [
        {"key": "online", "bool_value": True},
        {"key": "pir", "bool_value": True},
        {"key": "online", "bool_value": False},
    ]
    report = gw.read_reported(packets)
    assert report.features == (Feature("online", True),)
    assert report.events == (Feature("pir", "pir"),)
    assert report.skipped == ("online",)
    c2c = C2CCodec(device)
    assert c2c.encode_state(report.features)[0]["key"] == "online"
    assert c2c.encode_event(report.events[0])["key"] == "pir"
    with pytest.raises(MappingError):
        c2c.encode_event(Feature("online", True))
    with pytest.raises(MappingError):
        c2c.decode_event({"key": "online", "value": {"type": "BOOL", "bool_value": True}})


def test_light_selection_without_kelvin_and_mode():
    ha = HomeAssistantMapper.from_ha(
        "light",
        {
            "supported_color_modes": ["hs"],
            "min_color_temp_kelvin": None,
            "max_color_temp_kelvin": None,
        },
    )
    assert "light_colour" in ha.device.features and "light_colour_temp" not in ha.device.features
    profile = HomeAssistantMapper(Device.for_category("led_strip", ["light_colour"]))
    assert all(
        f.key != "light_mode"
        for f in profile.read("on", {"color_mode": "hs", "hs_color": [5, 60], "brightness": 200})
    )


@pytest.mark.parametrize(
    ("domain", "attrs", "feature"),
    [
        ("event", {}, "button_event"),
        ("vacuum", {}, "vacuum_cleaner_command"),
        ("light", {"supported_color_modes": ["color_temp"]}, "light_colour_temp"),
        (
            "cover",
            {"device_class": "blind", "current_tilt_position": 50},
            "light_transmission_percentage",
        ),
    ],
)
def test_supported_entities(domain, attrs, feature):
    assert feature in HomeAssistantMapper.from_ha(domain, attrs).device.features


@pytest.mark.parametrize(
    ("domain", "attrs"),
    [
        ("light", {"supported_color_modes": "hs"}),
        ("climate", {"target_temp_step": 0.3}),
        ("climate", {"target_temp_step": 0}),
        ("climate", {"min_temp": 54}),
    ],
)
def test_reject_invalid_ha_metadata(domain, attrs):
    with pytest.raises(MappingError):
        HomeAssistantMapper.from_ha(domain, attrs)


@pytest.mark.parametrize("attrs", [[None], [{"key": "hvac_temp_set", "int_values": {"range": {}}}]])
def test_reject_invalid_gateway_metadata(attrs):
    with pytest.raises(MappingError):
        GatewayCodec.from_device({"image_set_type": "dt_hvac_ac", "attributes": attrs})
