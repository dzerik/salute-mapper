"""Public profile validation and conversion of partial HA reports."""

from dataclasses import replace

import pytest

from salute_mapper import Device, Feature, MappingError
from salute_mapper.codecs import GatewayCodec
from salute_mapper.ha import HomeAssistantMapper, ServiceCall
from salute_mapper.models import FEATURES
from salute_mapper.platforms import project_entity


@pytest.mark.parametrize(
    ("build", "message"),
    [
        (lambda: Device.for_category("not_a_device"), "Unknown category"),
        (
            lambda: Device.for_category("hvac_ac", limits={"hvac_temp_set": (10, 30, 0.5)}),
            "temperature range",
        ),
        (lambda: Device.socket(measurements=("humidity",)), "socket measurement"),
        (lambda: replace(Device.climate(), modes=()), "climate options"),
        (
            lambda: replace(Device.light(), choices=(("light_mode", ("invalid",)),)),
            "invalid choices",
        ),
        (lambda: replace(Device.light(), limits=(("voltage", (1, 2, 1)),)), "unsupported range"),
    ],
)
def test_invalid_profile_is_rejected_at_construction(build, message):
    with pytest.raises(MappingError, match=message):
        build()


@pytest.mark.parametrize(
    ("feature", "message"),
    [
        (Feature("on_off", 1), "expected bool"),
        (Feature("light_brightness", 2.5), "whole number"),
        (Feature("light_brightness", 10**400), "finite number"),
    ],
)
def test_invalid_light_values_are_not_coerced(feature, message):
    with pytest.raises(MappingError, match=message):
        Device.light().validate(feature)


def test_contradictory_commands_cannot_be_sent_together():
    with pytest.raises(MappingError, match="Conflicting intercom"):
        Device.for_category("intercom").checked(
            [Feature(key, FEATURES[key].example) for key in ("unlock", "reject_call")],
            command=True,
        )
    with pytest.raises(MappingError, match="Conflicting light"):
        Device.light().checked(
            [Feature("light_colour_temp", 3000), Feature("light_mode", "colour")],
            command=True,
        )


def test_ambiguous_binding_does_not_depend_on_dictionary_order():
    call = ServiceCall("button", "press", {})
    mapper = HomeAssistantMapper(
        Device.light(), bindings={Feature("on_off", value): call for value in (True, False)}
    )
    with pytest.raises(MappingError, match="Ambiguous"):
        mapper.from_service("press", {})


def test_invalid_connectivity_and_unavailable_hvac_modes():
    with pytest.raises(MappingError, match="connectivity"):
        HomeAssistantMapper(Device.for_category("hub")).read("idle", {})
    with pytest.raises(MappingError, match="Unknown HVAC mode"):
        HomeAssistantMapper(Device.climate()).read("nonsense", {})
    with pytest.raises(MappingError, match="Unsupported heating"):
        HomeAssistantMapper(Device.climate(modes=())).read("cool", {})
    heater = HomeAssistantMapper(Device.for_category("hvac_heater", []))
    assert heater.from_service("set_hvac_mode", {"hvac_mode": "heat"}) == (Feature("on_off", True),)
    heater = HomeAssistantMapper(Device.for_category("hvac_heater"))
    state = heater.as_state([Feature("on_off", True), Feature("hvac_thermostat_mode", "eco")])
    assert state["attributes"]["preset_mode"] == "eco"


def test_media_channel_and_second_custom_input_are_mapped_together():
    mapper = HomeAssistantMapper(Device.for_category("tv"), sources={"hdmi1": "Box", "hdmi2": "PC"})
    report = mapper.read("on", {"source": "PC", "media_channel": "7"})
    assert Feature("source", "hdmi2") in report
    assert Feature("channel_int", 7) in report


def test_fan_percentages_and_unknown_services():
    mapper = HomeAssistantMapper(Device.for_category("hvac_fan"), fan_percentage=True)
    report = mapper.read("on", {"percentage": 50})
    assert Feature("hvac_air_flow_power", "medium") in report
    assert mapper.as_state(report)["attributes"]["percentage"] == 50
    with pytest.raises(MappingError, match="Unsupported"):
        mapper.from_service("unknown", {})


def test_position_only_cover_has_discrete_endpoints():
    mapper = HomeAssistantMapper(Device.for_category("curtain", ["open_percentage"]))
    assert mapper.from_service("close_cover", {}) == (Feature("open_percentage", 0),)
    assert mapper.from_service("open_cover", {}) == (Feature("open_percentage", 100),)
    with pytest.raises(MappingError, match="Unsupported"):
        mapper.from_service("set_cover_tilt_position", {"position": 50})


def test_light_does_not_invent_missing_brightness_or_color():
    simple = HomeAssistantMapper(Device.light(brightness=False, colour=False))
    result = simple.read("on", {"color_mode": "color_temp", "color_temp_kelvin": 3000})
    assert result == (
        Feature("online", True),
        Feature("on_off", True),
        Feature("light_colour_temp", 3000),
    )
    basic = (Feature("online", True), Feature("on_off", True))
    assert simple.read("on", {"color_mode": "color_temp"}) == basic
    mapper = HomeAssistantMapper(Device.light())
    assert mapper.read("on", {"color_mode": "hs"}) == basic
    assert mapper.read("on", {}) == basic
    assert Feature("light_brightness", 80) in mapper.from_service("turn_on", {"brightness": 80})


def test_light_read_and_button_event_projection_are_independent():
    light = HomeAssistantMapper(Device.light())
    assert light.read_entity("light_mode", "white", {}) == Feature("light_mode", "white")
    projected = project_entity(light.device, Feature("light_mode", "white"))
    assert "white" in projected["attributes"]["options"]
    event = project_entity(
        Device.for_category("scenario_button"), Feature("button_1_event", "long_press")
    )
    assert event["state"] == "unknown"
    assert event["attributes"]["event_type"] == "long_press"


def test_partial_profiles_omit_unavailable_controls():
    heater = HomeAssistantMapper.from_ha("climate", {}, category="hvac_heater")
    assert Feature("on_off", True) in heater.read("heat", {})
    fan = HomeAssistantMapper.from_ha("fan", {"preset_modes": ["custom"]})
    assert "hvac_air_flow_power" not in fan.device.features
    tv = HomeAssistantMapper.from_ha("media_player", {}, category="tv")
    assert "source" not in tv.device.features
    fan = HomeAssistantMapper(Device.for_category("hvac_fan"), fan_percentage=True)
    with pytest.raises(MappingError, match="Percentage"):
        fan.read("on", {"percentage": 110})
    full_tv = HomeAssistantMapper(Device.for_category("tv"))
    assert Feature("channel_int", 7) in full_tv.read("on", {"media_channel": 7})


def test_gateway_color_implies_mode_and_standard_remote_key():
    light = GatewayCodec.from_device(
        {
            "primary_category_slug": "light",
            "attributes": [
                {
                    "key": "light_colour",
                    "color_values": {
                        "h": {"min": 0, "max": 360},
                        "s": {"min": 0, "max": 1000},
                        "v": {"min": 0, "max": 1000},
                    },
                }
            ],
        }
    )
    assert "light_mode" in light.device.features
    tv = GatewayCodec.from_device(
        {
            "primary_category_slug": "tv",
            "attributes": [{"key": "custom_key", "enum_values": {"values": ["home"]}}],
        }
    )
    assert not tv.gateway_only_values
    assert dict(tv.device.choices)["custom_key"] == ("home",)


@pytest.mark.parametrize("domain", ["fan", "humidifier"])
def test_power_only_fan_profile_has_no_speed_controls(domain):
    mapper = HomeAssistantMapper.from_ha(domain, {})
    assert mapper.device.features == {"online", "on_off"}
    assert mapper.read("on", {}) == (Feature("online", True), Feature("on_off", True))


def test_missing_primary_reading_keeps_sensor_online():
    class WaitingForMeasurement(HomeAssistantMapper):
        def read_entity(self, key, state, attributes):
            assert (key, state) == ("temperature", "21")
            return None

    mapper = WaitingForMeasurement(Device.for_category("sensor_temp"))
    assert mapper.read("21", {}) == (Feature("online", True),)


def test_unknown_wire_type_fails_before_publication(monkeypatch):
    from salute_mapper import models

    device = Device.socket()
    unknown = replace(FEATURES["on_off"], type="FUTURE_TYPE")
    monkeypatch.setattr(models, "FEATURES", {**FEATURES, "on_off": unknown})
    with pytest.raises(MappingError, match="on_off: unknown conversion"):
        device.validate(Feature("on_off", True), command=True)


def test_thermostat_does_not_offer_an_unavailable_reverse_mapping(monkeypatch):
    from salute_mapper import c2c_climate as climate

    monkeypatch.setitem(climate.HA_TO_SBER_THERMOSTAT_MODE, "warm", "heating")
    snapshot = climate.ClimateSnapshot(
        climate.Setpoint("hvac_boiler", 30, 80),
        modes=("warm", "auto"),
        domain="water_heater",
    )
    profile = snapshot.profile()
    assert profile.choices["hvac_thermostat_mode"] == ("auto",)
    assert profile.action("hvac_thermostat_mode", "auto").data == {"hvac_mode": "auto"}
