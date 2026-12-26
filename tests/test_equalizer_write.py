"""Test the complete wire command and the next UI snapshot together."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from salute_mapper.equalizer import plan_equalizer_restore, plan_equalizer_write
from salute_mapper.staros import (
    EQ_PRESET_MANUAL,
    build_synthetic_equalizer,
    map_settings_screen_to_entities,
)


def group():
    node = SimpleNamespace(
        id="eq",
        type="EQUALIZER",
        title=None,
        disabled=False,
        enabled=True,
        active_preset="Music",
        user_bands=[-1.0, 1.0],
        presets=["user", "Music"],
        frequencies=[300, 500],
        min_max_step=[-4.0, 4.0, 0.5],
        preset_bands={"Music": (2.0, 3.0)},
        children=[],
    )
    return map_settings_screen_to_entities(SimpleNamespace(settings=[node]), "stereopair", "pair")


def levels(entities):
    return [e.state for e in entities if e.eq_role == "band"]


def test_change_preset_toggle_and_user_band_do_not_lose_personal_curve():
    original = group()
    toggle = plan_equalizer_write(original, "eq__enabled", False)
    assert toggle.group == "eq"
    assert toggle.payload == {"enabled": False, "activePreset": "Music", "user": [-1, 1]}
    assert levels(toggle.entities) == [2, 3]
    assert original[0].state == "on"
    manual = plan_equalizer_write(toggle.entities, "eq__preset", EQ_PRESET_MANUAL)
    assert levels(manual.entities) == [-1, 1]
    edited = plan_equalizer_write(manual.entities, "eq__band_1", 0.5)
    assert edited.payload == {"enabled": False, "activePreset": "user", "user": [-1, 0.5]}
    preset = plan_equalizer_write(edited.entities, "eq__preset", "Music")
    assert preset.payload["user"] == [-1, 0.5]
    assert levels(preset.entities) == [2, 3]
    assert levels(original) == [2, 3]


def test_restore_checks_preview_in_physical_band_order():
    old = group()
    plan = plan_equalizer_restore(
        old[::-1], "eq", frequencies=[300, 500], levels=[0, 2.5], expected=[-1, 1]
    )
    assert plan.payload == {"enabled": True, "activePreset": "user", "user": [0, 2.5]}
    assert levels(plan.entities) == [2.5, 0]
    assert [e.node_id for e in plan.entities] == [e.node_id for e in old[::-1]]
    assert plan.entities[-2].eq_user_bands == (0, 2.5)


@pytest.mark.parametrize(
    ("frequencies", "values", "expected"),
    [
        ([500, 300], [0, 1], [-1, 1]),
        ([300, 500], [1], [-1, 1]),
        ([300, 500], [1, 1], [2, 3]),
        ([300, 500], [0.2, 0], [-1, 1]),
        ([300, 500], [0, True], [-1, 1]),
    ],
)
def test_restore_rejects_stale_preview_and_invalid_levels(frequencies, values, expected):
    with pytest.raises(ValueError):
        plan_equalizer_restore(
            group(), "eq", frequencies=frequencies, levels=values, expected=expected
        )


@pytest.mark.parametrize("value", [False, None, 5, -4.5, 0.1, float("inf"), float("nan")])
def test_normal_band_edit_obeys_the_same_limits_as_restore(value):
    with pytest.raises(ValueError):
        plan_equalizer_write(group(), "eq__band_0", value)


def test_incomplete_and_mixed_groups_are_not_writable():
    enabled, preset, first, second = group()
    for rows in (
        [],
        [enabled, preset],
        [enabled, first, second],
        [preset, first, second],
        [enabled, preset, second],
        [enabled, preset, first],
        [enabled, preset, first, first],
        [enabled, preset, first, replace(second, serial="other")],
        [enabled, preset, first, replace(second, eq_band_index=None)],
    ):
        with pytest.raises(ValueError):
            plan_equalizer_write(rows, "eq__enabled", False)


def test_synthetic_curve_can_return_to_manual_without_modifying_other_groups():
    old = build_synthetic_equalizer("sberboom", "speaker")
    other = replace(old[0], eq_group="other", node_id="unrelated")
    plan = plan_equalizer_write([other, *old], "equalizer__band_0", 1.0)
    preset = plan_equalizer_write(plan.entities, "equalizer__preset", "Басы")
    manual = plan_equalizer_write(preset.entities, "equalizer__preset", EQ_PRESET_MANUAL)
    assert manual.entities[0] is other
    assert levels(manual.entities) == [1, 0, 0, 0, 0]


def test_invalid_controls_and_missing_range_never_produce_a_command():
    switch, preset, first, second = group()
    for node_id, value in (("eq__preset", "Басы"), ("eq__enabled", "off")):
        with pytest.raises(ValueError):
            plan_equalizer_write(group(), node_id, value)
    with pytest.raises(ValueError):
        plan_equalizer_write([switch, preset, replace(first, step=0), second], first.node_id, 1)
    old = [switch, preset, replace(first, step=None), second]
    assert plan_equalizer_write(old, first.node_id, 1).payload["user"] == [1, 3]
    with pytest.raises(ValueError):
        plan_equalizer_restore(old, "eq", frequencies=[300, 500], levels=[0, 0], expected=[-1, 1])


def test_legacy_named_preset_without_levels_preserves_known_bands():
    old = build_synthetic_equalizer("sberboom", "speaker")
    old[1] = replace(old[1], options=("Legacy",))
    plan = plan_equalizer_write(old, "equalizer__preset", "Legacy")
    assert plan.payload == {"enabled": True, "activePreset": "Legacy", "user": [0] * 5}
    assert levels(plan.entities) == [0] * 5
