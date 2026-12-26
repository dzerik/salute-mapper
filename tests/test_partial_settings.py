"""Settings from different generations of StarOS screens."""

from types import SimpleNamespace

import pytest

from salute_mapper.staros import (
    EQ_PRESET_MANUAL,
    builtin_equalizer_preset_names,
    equalizer_preset_bands,
    map_settings_screen_to_entities,
)


def node(key, kind="NEW_WIDGET", **fields):
    defaults = dict(
        id=key,
        type=kind,
        title=None,
        disabled=False,
        children=[],
        options=[],
        current_value=None,
        minimum=None,
        maximum=None,
        min_max_step=[],
        unit=None,
        step=None,
    )
    return SimpleNamespace(**(defaults | fields))


def screen(*nodes):
    return map_settings_screen_to_entities(SimpleNamespace(settings=nodes), "sberboom-r2", "demo")


def test_unknown_widgets_use_only_recognizable_shapes():
    switch, select, number = screen(
        node(None),
        node("nothing"),
        node("flag", current_value=False),
        node("mode", options=[SimpleNamespace(value=1, title="Night")], current_value=1),
        node("delay", minimum=0, maximum=8, current_value=4, step=2),
        node(None, "EQUALIZER"),
    )
    assert (switch.platform, switch.state) == ("switch", "off")
    assert (select.platform, select.state, select.option_titles) == ("select", "1", {"1": "Night"})
    assert (number.platform, number.min_value, number.max_value, number.step) == ("number", 0, 8, 2)


def test_partial_slider_ranges_preserve_explicit_limits():
    (slider,) = screen(node("level", "SLIDER", minimum=-3, min_max_step=[-9, 3, 0.5]))
    assert (slider.min_value, slider.max_value, slider.step) == (-3, 3, 0.5)


@pytest.mark.parametrize("match", [True, False])
def test_legacy_equalizer_infers_builtin_preset_or_preserves_user_curve(match):
    name = builtin_equalizer_preset_names()[-1]
    bands = list(equalizer_preset_bands(name)) if match else [0.123, 0.456]
    _, preset, *sliders = screen(
        node(
            "eq",
            "EQUALIZER",
            enabled=True,
            presets=[name, EQ_PRESET_MANUAL],
            active_preset=None,
            preset_bands={},
            user_bands=bands,
            frequencies=[],
        )
    )
    assert preset.state == (name if match else EQ_PRESET_MANUAL)
    assert preset.options.count(name) == preset.options.count(EQ_PRESET_MANUAL) == 1
    assert [entry.state for entry in sliders] == bands


def test_server_user_preset_takes_priority_over_builtin_matching():
    _, preset, band = screen(
        node(
            "eq",
            "EQUALIZER",
            enabled=True,
            presets=["Music", "user"],
            active_preset="user",
            preset_bands={"Music": (3.0,)},
            user_bands=[2.5],
            frequencies=[100],
        )
    )
    assert preset.state == EQ_PRESET_MANUAL
    assert band.state == 2.5
