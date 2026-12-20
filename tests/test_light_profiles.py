"""Light controls, state and command compatibility in both directions."""

from types import SimpleNamespace

import pytest

from sberhome_mapper.c2c_light import LightSnapshot
from sberhome_mapper.capabilities import ServiceCall
from sberhome_mapper.gateway_light import Indicator, LightConfig


@pytest.mark.parametrize(
    ("modes", "optional"),
    [
        ((), ()),
        (("unknown", "onoff"), ()),
        (("white",), ("light_brightness",)),
        (("color_temp",), ("light_brightness", "light_colour_temp")),
        (("rgbw",), ("light_colour", "light_mode", "light_brightness")),
    ],
)
def test_c2c_profile_matches_real_modes(modes, optional):
    profile = LightSnapshot(modes=modes).profile()
    assert profile.describe() == ("on_off", *optional)
    assert profile.action("on_off", True) == ServiceCall("light", "turn_on", {})
    assert profile.action("on_off", "false") is None
    assert "light_brightness" not in profile.read()
    assert ("light_brightness" in profile.limits) == ("light_brightness" in optional)


def test_c2c_restore_colour_and_temperature_across_power_cycles():
    modes = ("xy", "color_temp")
    white = LightSnapshot().observe(
        is_on=True, modes=modes, color_mode="color_temp", kelvin=2000, kelvin_limits=(2000, 6500)
    )
    rgb = white.observe(is_on=True, modes=modes, color_mode="xy", hs=(120, 50), brightness=128)
    off = rgb.observe(is_on=False, modes=modes)
    profile = off.profile()
    assert profile.read(report=True) == {
        "on_off": False,
        "light_mode": "colour",
        "light_brightness": 502,
        "light_colour_temp": 0,
        "light_colour": (120, 500, 552),
    }
    assert profile.choices["light_mode"] == ("white", "colour")
    assert profile.action("light_mode", "white").data == {"color_temp_kelvin": 2000}
    assert profile.action("light_mode", "colour").data == {"hs_color": [120, 50]}
    assert profile.action("light_mode", "bogus") is None
    assert profile.action("light_colour", ("NaN", 1, 1)) is None
    assert profile.action("light_colour", (120, 500, 100)).data == {
        "hs_color": [120, 50],
        "brightness": 1,
    }
    assert profile.action("light_colour_temp", 1001) is None
    assert profile.action("light_brightness", 99) is None
    assert off.direct_action("light_brightness", 99).data == {"brightness": 1}
    assert off.direct_action("light_colour_temp", 1001).data == {"color_temp_kelvin": 6493}


def test_c2c_explicit_extra_features_and_override_domain():
    lamp = LightSnapshot(modes=("onoff",), domain="switch")
    assert lamp.profile().action("light_brightness", 100) is None
    profile = lamp.profile(("light_brightness",))
    assert profile.limits == {"light_brightness": (100, 900, 1)}
    assert profile.action("light_brightness", 100) == ServiceCall(
        "switch", "turn_on", {"brightness": 1}
    )


def test_gateway_metadata_and_effect_roundtrip():
    bounds = SimpleNamespace(min=1, max=900)
    config = LightConfig.from_attributes(
        [
            None,
            SimpleNamespace(key="light_brightness", int_values=SimpleNamespace(range=bounds)),
            SimpleNamespace(
                key="light_mode", enum_values=SimpleNamespace(values=["white", "scene"])
            ),
            SimpleNamespace(
                key="light_scene", enum_values=SimpleNamespace(values=["party", "calm"])
            ),
        ],
        "cat_ledstrip_m",
    )
    assert config.brightness_range == (1, 900)
    assert config.real_color_temp_range == (2000, 6500)
    profile = config.profile({"reported_mode": "scene", "reported_scene": "party"})
    assert profile.choices == {"color_mode": ("brightness",), "effect": ("party", "calm")}
    assert profile.read()["effect"] == "party"
    assert list(config.command(is_on=True, effect="calm", brightness=42).items()) == [
        ("light_mode", "scene"),
        ("light_scene", "calm"),
        ("on_off", True),
    ]
    assert profile.action("effect", "missing") is None
    assert config.command(is_on=True, effect="missing") == {"on_off": True}
    assert config.command(is_on=True, brightness=0) == {"on_off": False}
    assert config.command(is_on=False, effect="party") == {"on_off": False}


def test_gateway_without_mode_enum_keeps_colour_support_but_honors_explicit_white_only():
    old = LightConfig(has_colour=True, has_brightness=True)
    assert old.command(is_on=True, hs_color=(120, 50))["light_colour"] == (120, 50, 100)
    white = LightConfig(has_colour=True, has_brightness=True, light_modes=("white",))
    assert white.profile().action("hs_color", (120, 50)) is None
    assert white.command(is_on=True, white=100)["light_mode"] == "white"


def test_gateway_mode_and_dimmer_use_live_state():
    config = LightConfig(
        has_colour=True, has_color_temp=True, has_brightness=True, light_modes=("white", "colour")
    )
    profile = config.profile({"light_mode": "colour", "hs_color": (90, 50)})
    assert profile.read()["color_mode"] == "hs"
    assert profile.action("brightness", 255) == {
        "on_off": True,
        "light_mode": "colour",
        "light_colour": (90, 50, 100),
    }
    assert profile.action("color_temp_kelvin", 6500)["light_colour_temp"] == 100
    for value in (0, 2699, 6501, True):
        assert profile.action("color_temp_kelvin", value) is None
    for value in ((-1, 40), ("x", 5), (0, 110), (None,), (0, float("nan"))):
        assert profile.action("hs_color", value) is None
    with pytest.raises(ValueError):
        config.command(is_on=True, brightness=300, hs_color=(30, 70))
    with pytest.raises(ValueError):
        LightConfig().command(is_on=True, brightness=100)


def test_indicator_preserves_colour_and_uses_its_own_percentage_scale():
    indicator = Indicator(90, 50, 50)
    assert indicator.brightness == 128
    assert indicator.command(is_on=False) == (90, 50, 0)
    assert indicator.command(is_on=True, brightness=128) == (90, 50, 51)
    assert indicator.command(is_on=True, hs_color=(120, 60)) == (120, 60, 50)
    assert Indicator(90, 50, 0).command(is_on=True) == (90, 50, 100)


@pytest.mark.parametrize("limits", [{"kelvin_limits": (6493, 6500)}, {"mired_limits": (400, 200)}])
def test_degenerate_ranges_are_rejected_at_discovery(limits):
    with pytest.raises(ValueError, match="temperature range"):
        LightSnapshot().observe(is_on=True, modes=("color_temp",), **limits)
