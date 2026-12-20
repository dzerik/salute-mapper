"""Minimal metadata reproductions. All identifiers and state values are synthetic."""

from types import SimpleNamespace

import pytest

from sberhome_mapper import Feature, MappingError
from sberhome_mapper.codecs import GatewayCodec
from sberhome_mapper.discovery import discover, identify


def test_aura_product_name_and_capability_evidence():
    record = {
        "device_info": {"manufacturer": "Sberdevices", "model": "aura", "product_id": "aura"},
        "device_type_name": "СберБум 2.0",
        "image_set_type": "dt_aura_l",
        "full_categories": [{"slug": "default"}],
        "attributes": [
            {"key": "staros_volume", "type": "BOOL"},
            {"key": "zigbee_ready", "type": "BOOL"},
        ],
        "commands": [{"key": "staros_volume", "state_fields": ["staros_volume"]}],
        "reported_state": [
            {"key": "staros_volume", "last_sync": "1970-01-01T00:00:00Z", "bool_value": False},
            {"key": "zigbee_ready", "last_sync": "2026-01-01T00:00:00Z", "bool_value": False},
        ],
    }
    result = identify(record)
    assert (result.family, result.kind, result.product) == ("aura", "speaker", "aura")
    assert result.model == "aura" and result.display_model == "СберБум 2.0"
    assert result.manufacturer == "Sberdevices"
    assert "device_info.product_id" in result.sources
    assert result.commands == {"staros_volume"}
    assert result.declared == {"staros_volume", "zigbee_ready"}
    assert result.uninitialized == {"staros_volume"}
    assert result.features == {"staros_volume", "zigbee_ready"}
    assert identify({"device_info": {"product_id": "aura"}}).kind == "speaker"
    assert identify({"device_info": {"model": "aura"}}).display_model == "СберБум 2.0"
    assert identify({"image_set_type": "dt_aura_l"}).display_model is None
    assert identify({"device_type_name": "СберБум 2.0"}).model is None
    assert identify({"device_info": {"model": "SberBoom Mini", "product_id": "aura"}}).conflicts


def test_foreign_tv_and_opaque_product_id_are_not_staros():
    tv = {
        "device_info": {
            "manufacturer": "TCL",
            "model": "BeyondTV2",
            "product_id": "opaque::vendor",
        },
        "full_categories": [{"slug": "tv"}],
        "image_set_type": "cat_tv_l",
        "device_type_name": "BeyondTV2",
        "name": "СберБум 2.0",
    }
    result = identify(tv)
    assert (result.category, result.kind, result.model, result.manufacturer) == (
        "tv",
        "tv",
        "BeyondTV2",
        "TCL",
    )
    assert result.family is None and result.product is None and not result.conflicts
    assert "opaque" not in repr(result)
    assert (
        identify(
            {
                **tv,
                "device_info": {"manufacturer": "TCL", "model": "BeyondTV2", "product_id": "aura"},
            }
        ).category
        == "tv"
    )


def test_storage_and_display_models_remain_separate_for_dto():
    dto = SimpleNamespace(
        device_info=SimpleNamespace(model="sberboom-r2", manufacturer="SberDevices"),
        primary_category_slug="default",
        image_set_type="dt_boom_r2_dark_blue_s",
        serial_number="example",
        commands=[SimpleNamespace(key="sub_pairing")],
        attributes=[SimpleNamespace(key="online")],
    )
    [result] = discover([dto], mdns=[{"type": "sberboom-r2", "id": "example"}])
    assert (result.product, result.model, result.display_model) == (
        "sberboom-r2",
        "sberboom-r2",
        "SberBoom Home",
    )
    assert result.declared == {"online"} and result.commands == {"sub_pairing"}


def test_stereo_parent_never_borrows_a_speaker_serial():
    base = {
        "device_info": {"model": "stereopair"},
        "image_set_type": "dt_stereopair_l",
        "serial_number": "one",
    }
    parent, left, right = discover(
        [base, {"serial_number": "one"}, {"serial_number": "two"}],
        mdns=[{"type": "sberboom-r2", "id": s} for s in ("one", "two")],
    )
    assert (parent.kind, parent.category, parent.product) == (
        "stereo_pair",
        "sber_stereo_pair",
        None,
    )
    assert left.kind == right.kind == "speaker" and not left.conflicts
    assert identify({"image_set_type": "dt_stereopair_l"}).kind == "stereo_pair"
    assert identify({**base, "primary_category_slug": "tv"}).kind != "stereo_pair"
    assert identify({**base, "device_info": {"model": "other"}}).kind != "stereo_pair"


def test_gateway_tv_with_extra_keys_and_proto_default_fields():
    tv = {
        "primary_category_slug": "tv",
        "attributes": [
            {"key": "custom_key", "enum_values": {"values": ["home", "extra_key"]}},
            {"key": "volume_int", "int_values": {"range": {"min": 0, "max": 100, "step": 0}}},
        ],
    }
    codec = GatewayCodec.from_device(tv)
    assert codec.gateway_only_values == {"custom_key": ("extra_key",)}
    assert dict(codec.device.choices)["custom_key"] == ("home",)
    with pytest.raises(MappingError):
        codec.encode_command([Feature("custom_key", "extra_key")])
    packet = {
        "key": "volume_int",
        "type": "INTEGER",
        "integer_value": "17",
        "bool_value": False,
        "enum_value": "",
    }
    with pytest.raises(MappingError):
        codec.decode(packet)
    result = codec.read_reported(
        [
            packet,
            {
                "key": "on_off",
                "type": "BOOL",
                "bool_value": False,
                "last_sync": "1970-01-01T00:00:00Z",
            },
        ]
    )
    assert result.features == (Feature("volume_int", 17),) and result.skipped == ("on_off",)
    other = GatewayCodec.from_device(
        {
            "primary_category_slug": "tv",
            "attributes": [{"key": "custom_key", "enum_values": {"values": ["extra_key"]}}],
        }
    )
    assert "custom_key" not in other.device.features
    assert other.gateway_only_values == {"custom_key": ("extra_key",)}
