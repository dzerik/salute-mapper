from types import SimpleNamespace

from salute_mapper.staros import (
    build_staros_value,
    build_synthetic_equalizer,
    map_settings_screen_to_entities,
)


def test_starcast_volume_requires_a_reported_value():
    slider = SimpleNamespace(
        id="starcastVolume",
        type="STARCAST_VOLUME",
        disabled=False,
        title=None,
        children=[],
        current_value=None,
        minimum=0,
        maximum=100,
        step=1,
        min_max_step=(),
        unit="%",
    )
    screen = SimpleNamespace(settings=[slider])
    assert map_settings_screen_to_entities(screen, "aura", "demo") == []
    slider.current_value = 0
    (entity,) = map_settings_screen_to_entities(screen, "aura", "demo")
    assert entity.state == 0


def test_staros_card_inherits_title_and_preserves_wire_identifier():
    switch = SimpleNamespace(
        id="night", type="TOGGLE", title=None, disabled=False, current_value=True, children=[]
    )
    card = SimpleNamespace(
        id="card", type="CARD", disabled=False, title="Night mode", children=[switch]
    )
    screen = SimpleNamespace(settings=[card, switch])
    (entity,) = map_settings_screen_to_entities(screen, "sberboom-r2", "demo")
    assert (entity.name, entity.platform, entity.state) == ("Night mode", "switch", "on")
    assert entity.unique_id == "staros_demo_night"
    assert build_staros_value(entity.node_type, False) is False


def test_stereo_requires_complete_equalizer_and_preserves_personal_curve():
    node = SimpleNamespace(
        id="eq",
        type="EQUALIZER",
        title=None,
        disabled=False,
        enabled=True,
        presets=["user", "Music"],
        active_preset="Music",
        user_bands=[0.5, 1.0],
        frequencies=[300, 500],
        min_max_step=[-4.0, 4.0, 0.5],
        preset_bands={"Music": (2.0,)},
        children=[],
    )
    screen = SimpleNamespace(settings=[node])
    assert not map_settings_screen_to_entities(screen, "stereopair", "pair")
    assert not build_synthetic_equalizer("stereopair", "pair")
    node.preset_bands["Music"] = (2.0, 3.0)
    enabled, preset, bass, mid = map_settings_screen_to_entities(screen, "stereopair", "pair")
    assert enabled.state == "on"
    assert preset.eq_user_bands == (0.5, 1.0)
    assert (bass.state, mid.state) == (2.0, 3.0)
    assert (bass.eq_frequency, mid.eq_frequency) == (300, 500)


def test_slider_bounds_and_select_wire_values():
    common = {"title": None, "disabled": None, "children": []}
    slider = SimpleNamespace(
        id="level",
        type="SLIDER_V2",
        minimum=None,
        maximum=8,
        step=None,
        unit="dB",
        min_max_step=[-10, 10, 0.5],
        current_value=-1.5,
        **common,
    )
    choice = SimpleNamespace(
        id="color",
        type="RADIO_BUTTONS",
        current_value=3,
        options=[SimpleNamespace(value=3, title="Blue"), SimpleNamespace(value=4, title=None)],
        **common,
    )
    level, color = map_settings_screen_to_entities(
        SimpleNamespace(settings=[slider, choice]), "aura", "demo"
    )
    assert (level.min_value, level.max_value, level.step, level.unit) == (-10, 8, 0.5, "dB")
    assert color.options == ("3", "4")
    assert color.option_titles == {"3": "Blue"} and color.state == "3"
    assert build_staros_value(color.node_type, 4) == "4"
    assert build_staros_value(level.node_type, "-1.5") == -1.5
    assert type(build_staros_value(level.node_type, "3.0")) is int
    assert build_staros_value(level.node_type, "max") == "max"
    assert build_staros_value("UNRECOGNIZED", 7) == 7


def test_synthetic_equalizer_uses_stable_band_ids_and_presets():
    from salute_mapper.staros import (
        builtin_equalizer_preset_names,
        equalizer_preset_bands,
        product_supports_equalizer,
    )

    assert product_supports_equalizer("SberBoom-R2")
    assert not product_supports_equalizer(None)
    assert not product_supports_equalizer("stereopair")
    assert equalizer_preset_bands(None) is None
    assert equalizer_preset_bands("unknown") is None
    for name in builtin_equalizer_preset_names():
        bands = equalizer_preset_bands(name)
        assert len(bands) == 5
        enabled, preset, *controls = build_synthetic_equalizer(
            "sberboom-r2", "demo", bands=list(bands), active_preset=name
        )
        assert enabled.state == "on"
        assert preset.state == name
        assert tuple(c.state for c in controls) == bands
        assert [c.unique_id for c in controls] == [
            f"staros_demo_equalizer_band_{i}" for i in range(5)
        ]
