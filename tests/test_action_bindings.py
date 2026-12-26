"""Action routing and the vocabulary shared by Gateway and C2C."""

import pytest

from salute_mapper import Device, Feature, MappingError
from salute_mapper.actions import primary_call
from salute_mapper.categories import (
    _build_keyword_index,
    ha_attribute_for_feature,
    resolve_category,
)
from salute_mapper.enum_matcher import map_ha_values, match_enum_value
from salute_mapper.ha import HomeAssistantMapper, ServiceCall


@pytest.mark.parametrize(
    ("feature", "service"),
    [
        (Feature("volume", "-"), "volume_down"),
        (Feature("channel", "+"), "media_next_track"),
        (Feature("custom_key", "confirm"), "media_play_pause"),
    ],
)
def test_tv_buttons_round_trip_without_service_data(feature, service):
    mapper = HomeAssistantMapper(Device.for_category("tv"))
    assert mapper.to_services([feature]) == [ServiceCall("media_player", service, {})]
    assert mapper.from_service(service, {}) == (feature,)


@pytest.mark.parametrize(
    "feature", [Feature("volume_int", 101), Feature("source", "+"), Feature("custom_key", "back")]
)
def test_tv_commands_without_a_primary_binding_require_an_explicit_action(feature):
    mapper = HomeAssistantMapper(Device.for_category("tv"))
    with pytest.raises(MappingError, match="No HA service binding"):
        mapper.to_services([feature])


@pytest.mark.parametrize("channel", ["", "1000", "１２", "3.5"])
def test_tv_rejects_non_ascii_or_out_of_range_channel_identifiers(channel):
    mapper = HomeAssistantMapper(Device.for_category("tv"))
    data = {"media_content_type": "channel", "media_content_id": channel}
    with pytest.raises(MappingError, match="Unsupported"):
        mapper.from_service("play_media", data)


def test_an_unknown_empty_service_cannot_trigger_a_tv_key():
    mapper = HomeAssistantMapper(Device.for_category("tv"))
    with pytest.raises(MappingError, match="Unsupported"):
        mapper.from_service("media_stop", {})


def test_auto_speed_turns_on_a_percentage_fan_without_setting_zero():
    mapper = HomeAssistantMapper(Device.for_category("hvac_fan"), fan_percentage=True)
    assert mapper.to_services([Feature("hvac_air_flow_power", "auto")]) == [
        ServiceCall("fan", "turn_on", {})
    ]


def test_discrete_valve_does_not_bind_absolute_position():
    valve = Device.for_category("valve", features=["open_set"])
    assert (
        primary_call(valve, Feature("open_percentage", 30), fan_percentage=False, sources={})
        is None
    )


def test_linked_event_requires_an_explicit_binding():
    mapper = HomeAssistantMapper(Device.for_category("scenario_button"), linked=["button_event"])
    with pytest.raises(MappingError, match="explicit action required"):
        mapper.to_services([Feature("button_event", "click")])


@pytest.mark.parametrize("data", [{}, {"command": "ok", "repeats": 2}])
def test_linked_remote_requires_exactly_one_command(data):
    mapper = HomeAssistantMapper(Device.for_category("tv"), linked=["direction"])
    with pytest.raises(MappingError, match="Unknown action on direction"):
        mapper.from_service("send_command", data, target="direction")


def test_unknown_models_match_only_whole_keywords():
    assert resolve_category("vendor_ledstrip_pro", slug="default") == "led_strip"
    assert resolve_category("vendor_ledstrippro") is None
    assert resolve_category("vendor_ledstrip_pro", slug="tv") == "tv"


def test_duplicate_registry_keyword_reports_both_categories():
    keywords = {"light": frozenset({"bulb"}), "led_strip": frozenset({"bulb"})}
    with pytest.raises(ValueError, match="bulb.*light.*led_strip"):
        _build_keyword_index(keywords)


def test_attribute_lookup_is_explicit_for_state_and_omits_remote_commands():
    assert ha_attribute_for_feature("volume_int") == "volume_level"
    assert ha_attribute_for_feature("custom_key") is None


def test_direct_matches_take_precedence_over_aliases_and_stale_aliases_are_ignored():
    vocabulary = ["perimeter", "auto"]
    synonyms = {"edge": "perimeter", "auto": "perimeter", "spot": "obsolete"}
    assert match_enum_value("auto", vocabulary, synonyms=synonyms) == "auto"
    assert match_enum_value("Auto", vocabulary, synonyms=synonyms) == "auto"
    assert match_enum_value("Edge", vocabulary, synonyms=synonyms) == "perimeter"
    assert match_enum_value("Spot", vocabulary, synonyms=synonyms) is None
    assert match_enum_value(" ", vocabulary, synonyms=synonyms) is None


def test_source_labels_ignore_malformed_entries_and_keep_first_spelling():
    labels = ["HDMI 2", None, "HDMI 2", "HDMI-2", "HDMI 1"]
    vocabulary = ["hdmi1", "hdmi2", "-"]
    assert list(map_ha_values(labels, vocabulary).items()) == [
        ("HDMI 2", "hdmi2"),
        ("HDMI 1", "hdmi1"),
    ]
    assert map_ha_values("HDMI-2", vocabulary) == {}


def test_all_source_labels_can_use_a_single_pass_vocabulary():
    sources = iter(["hdmi1", "hdmi2"])
    assert map_ha_values(["HDMI 1", "HDMI 2"], sources) == {"HDMI 1": "hdmi1", "HDMI 2": "hdmi2"}
