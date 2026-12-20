"""Protocol mappings used by both the mapper and the MQTT Bridge."""

import pytest

from sberhome_mapper import Feature
from sberhome_mapper.c2c_controls import (
    COVER_SERVICES,
    VACUUM_COMMANDS,
    VACUUM_STATUS,
    VALVE_SERVICES,
    map_event_type,
    volume_percent,
)
from sberhome_mapper.c2c_measurements import to_mmhg
from sberhome_mapper.enum_matcher import invert_value_map, map_ha_values
from sberhome_mapper.ha import HomeAssistantMapper


def test_actions_match_the_actual_device_domain():
    assert COVER_SERVICES["stop"] == "stop_cover"
    assert VALVE_SERVICES["stop"] == "stop_valve"
    assert VACUUM_COMMANDS["resume"] == "start"
    assert VACUUM_STATUS["idle"] == "pause"
    assert map_event_type("remote_button_hold_release") is None
    assert map_event_type("remote_button_double_press") == "double_click"
    assert volume_percent(0.458) == 45
    for i in range(101):
        assert volume_percent(i / 100) == i


def test_first_source_spelling_wins_even_with_duplicates():
    labels = ["HDMI-1", "HDMI 1", "HDMI_2", "unsupported"]
    mapped = map_ha_values(labels, ("hdmi1", "hdmi2"))
    assert invert_value_map(mapped) == {"hdmi1": "HDMI-1", "hdmi2": "HDMI_2"}
    mapper = HomeAssistantMapper.from_ha(
        "media_player", {"device_class": "tv", "source_list": labels}
    )
    assert mapper.to_services([Feature("source", "hdmi1")])[0].data == {"source": "HDMI-1"}


@pytest.mark.parametrize(
    ("value", "attrs", "expected"),
    [
        (1013.25, {"unit_of_measurement": "hPa"}, 760),
        (101325, {"pressure_unit": "Pa", "unit_of_measurement": "°F"}, 760),
        (760, {"unit_of_measurement": "мм рт. ст."}, 760),
        (float("nan"), {}, None),
        ("bad", {}, None),
    ],
)
def test_pressure(value, attrs, expected):
    assert to_mmhg(value, attrs) == expected
