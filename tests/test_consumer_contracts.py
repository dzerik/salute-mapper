"""Production Gateway and C2C profiles must stay available without Home Assistant."""

import pytest

from salute_mapper import FanModes
from salute_mapper.categories import CATEGORY_TO_HA_PLATFORMS, resolve_category
from salute_mapper.gateway_light import LightConfig, light_command, light_state
from salute_mapper.modes import percentage_to_speed


def test_gateway_resolution_order():
    assert resolve_category("cat_ledstrip_m", slug="tv") == "tv"
    assert resolve_category("xyz_bulb_pro_2026", slug="default") == "light"
    assert resolve_category("dt_boom_r2_m") == "sber_speaker"
    assert resolve_category(None, slug="sber_stereo_pair") is None
    assert CATEGORY_TO_HA_PLATFORMS["tv"] == ("media_player",)


def test_native_colour_level_survives_gateway_zero_hsv():
    config = LightConfig(brightness_range=(100, 900), color_v_range=(0, 1000))
    state = light_state(
        config, is_on=True, mode="colour", brightness=900, colour=(0, 0, 0), temperature=None
    )
    assert state["brightness"] == 255
    assert light_command(config, is_on=True, brightness=255, current_state=state) == {
        "on_off": True,
        "light_mode": "colour",
        "light_colour": (0, 0, 1000),
    }
    assert light_command(config, is_on=True, hs_color=(36, 20), current_state=state) == {
        "on_off": True,
        "light_colour": (36, 20, 1000),
    }


def test_mode_vocabulary_depends_on_device():
    modes = FanModes(("Low", "Max", "Turbo"), ("Boost", "Sleep"))
    assert modes.values == ("low", "turbo", "quiet")
    assert modes.action("turbo") == ("set_fan_mode", "fan_mode", "Max")
    humidifier = FanModes.humidifier(("Night", "Comfort", "Normal", "Eco", "Unknown"))
    assert humidifier.values == ("quiet", "medium")
    assert humidifier.read("NORMAL") == "medium"
    assert humidifier.action("quiet") == ("set_mode", "mode", "Night")
    assert FanModes(("Night", "Comfort", "Normal", "Eco")).values == ()
    assert [percentage_to_speed(p) for p in (0, 19, 20, 40, 67, 90)] == [
        "quiet",
        "quiet",
        "low",
        "medium",
        "high",
        "turbo",
    ]


def test_comparison_detects_a_bypassed_mapper():
    from tools.compare_projects import check_usage

    required = {"modes.FanModes.read"}
    with pytest.raises(SystemExit, match="modes.FanModes.read"):
        check_usage("C2C", ["modes.FanModes.values"], required)
    check_usage("C2C", ["modes.FanModes.read"], required)


def test_generated_catalog_detects_an_omitted_table():
    import json

    from salute_c2c_spec import tables as _generated

    from tools.compare_projects import check_catalog

    catalog = json.loads(
        json.dumps({name: getattr(_generated, name) for name in _generated.__all__}, default=sorted)
    )
    catalog.pop("SPEC_GENERATED_AT")
    check_catalog(catalog)
    del catalog["FEATURE_STEPS"]
    with pytest.raises(SystemExit, match="FEATURE_STEPS"):
        check_catalog(catalog)
