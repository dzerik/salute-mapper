from types import SimpleNamespace

import pytest

from salute_mapper.discovery import discover, identify


def test_unique_serial_joins_three_sources():
    cloud = {
        "serial_number": "SN1",
        "image_set_type": "dt_boom_r2_dark_blue_s",
        "full_categories": [{"slug": "default"}],
        "attributes": [{"key": "zigbee_ready"}],
        "reported_state": [{"key": "staros_has_hub", "bool_value": False}],
    }
    result = discover(
        [cloud],
        staros=[{"serialNumber": "SN1", "product": "sberboom-r2", "name": "Кухня"}],
        mdns=[{b"id": b"SN1", b"type": b"sberboom-r2"}],
    )[0]
    assert (result.kind, result.category, result.model) == (
        "speaker",
        "sber_speaker",
        "SberBoom Home",
    )
    assert result.family == "sberboom" and result.product == "sberboom-r2"
    assert result.features == {"zigbee_ready", "staros_has_hub"}
    assert result.sources == ("staros.product", "mdns.type", "image_set_type")
    assert result.model_source == "staros.product" and not result.conflicts


@pytest.mark.parametrize(
    ("image", "family", "kind"),
    [
        ("dt_boom_mini", "sberboom", "speaker"),
        ("dt_box_top", "sberbox", "set_top_box"),
        ("dt_sberbox_time_m", "sberbox", "set_top_box"),
        ("dt_portal_v2", "sberportal", "smart_display"),
        ("dt_aura_l", "aura", "speaker"),
        ("dt_satellite_2024", "satellite", "satellite"),
    ],
)
def test_separate_staros_families(image, family, kind):
    result = identify(SimpleNamespace(image_set_type=image, primary_category_slug="default"))
    assert (result.family, result.kind) == (family, kind)
    assert result.model is None


def test_no_guessing_from_capabilities_display_name_or_substrings():
    for image in ("dt_boxer", "dt_boombox", "dt_hubbub", "dt_boomerang", "dt_notv", "user_dt_boom"):
        result = identify(
            {
                "name": "SberBoom Home",
                "image_set_type": image,
                "attributes": [{"key": "staros_has_hub"}],
            }
        )
        assert result.category is None
    assert (
        identify(
            {"full_categories": [{"slug": "default"}, {"slug": "tv"}], "image_set_type": "dt_boom"}
        ).category
        == "tv"
    )
    assert identify({"device_info": {"model": {"model": "SberBoom Mini"}}}).model == "SberBoom Mini"
    assert identify({"image_set_type": "cat_sensor_motion_l"}).category == "sensor_pir"


def test_no_bad_merge():
    data = [{"serial_number": "SN1", "name": "Кухня"}, {"id": "SN1", "name": "Кухня"}]
    a, b = discover(
        data,
        staros=[
            {"serialNumber": "SN1", "product": "sberboom"},
            {"serialNumber": "SN1", "product": "sberbox"},
        ],
    )
    assert a.conflicts and a.category is None
    assert b.category is None
    c = discover(
        data[:1],
        staros=[{"serialNumber": "SN1", "product": "sberboom"}],
        mdns=[{"id": "SN1", "type": "sberbox"}],
    )[0]
    assert c.category is None and c.conflicts
    assert (
        discover(
            [{"serial_number": "SN1"}], staros=[{"serialNumber": "SN2", "product": "sberboom"}]
        )[0].category
        is None
    )


def test_standalone_staros_and_no_matching_on_friendly_name():
    from salute_mapper.discovery import identify_mdns, identify_staros

    assert identify_staros({"product": "sberboom-r2", "name": "TV"}).model == "SberBoom Home"
    assert identify_mdns({b"type": b"sberboom-r2", b"name": b"SberBox"}).kind == "speaker"
    assert identify_mdns({"name": "SberBoom Home"}).kind is None
    r = identify({"device_info": {"model": "SberBoom Mini", "product_id": "sberboom-r2"}})
    assert r.model == "SberBoom Mini" and r.conflicts
    assert identify({"device_info": {"product_id": "opaque-123"}}).category is None
    data = [{"serial_number": "X"}, {"serial_number": "X"}]
    results = discover(data, staros=[{"serial_number": "X", "product": "sberboom-r2"}])
    assert all(r.conflicts and r.category is None for r in results)


def test_category_metadata_is_separate_from_speaker_diagnostics():
    r = identify(
        {
            "full_categories": [{"slug": "hub"}],
            "reported_state": {"staros_has_hub": True, "zigbee_ready": True},
        }
    )
    assert r.category == "hub" and r.kind == "hub" and r.product is None
    assert r.features == {"staros_has_hub", "zigbee_ready"}
    assert identify({"image_set_type": "cat_button_l"}).category == "scenario_button"
    assert identify({"full_categories": [{"slug": "light"}, {"slug": "tv"}]}).conflicts


def test_disagreement_preserves_reported_model_and_ignores_missing_serials():
    device = {
        "primary_category_slug": "tv",
        "image_set_type": "dt_bulb",
        "device_info": {"model": "demo"},
        "serial_number": "A",
    }
    (result,) = discover([device], staros=[{"product": "sberboom-r2"}])
    assert result.conflicts == ("category and image disagree",)
    assert result.display_model == "demo"
