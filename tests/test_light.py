import pytest

from sberhome_mapper import HSV, Device, Feature, MappingError
from sberhome_mapper.codecs import C2CCodec, GatewayCodec, LightScale


def test_brightness_uses_each_integrations_rounding_rule():
    lamp = Device.light()
    gw = GatewayCodec(lamp, light_scale=LightScale(brightness=(100, 900)))
    mqtt = C2CCodec(lamp)
    f = Feature("light_brightness", 63)
    assert gw.encode(f)["integer_value"] == 297
    assert mqtt.encode(f)["value"]["integer_value"] == "298"
    for i in range(1, 256):
        feature = Feature("light_brightness", i)
        assert gw.decode(gw.encode(feature)) == mqtt.decode(mqtt.encode(feature)) == feature
    assert (
        mqtt.decode(
            {"key": "light_brightness", "value": {"type": "INTEGER", "integer_value": "100"}}
        ).value
        == 1
    )
    assert mqtt.model()["allowed_values"]["light_brightness"]["integer_values"] == {
        "min": "100",
        "max": "900",
        "step": "1",
    }


def test_colour_and_white_temperature_use_separate_units():
    lamp = Device.light(kelvin=(2700, 6500))
    gw, mqtt = GatewayCodec(lamp), C2CCodec(lamp)
    colour = Feature("light_colour", HSV(120, 50, 128))
    assert gw.encode(colour) == {
        "key": "light_colour",
        "type": "COLOR",
        "color_value": {"h": 120, "s": 50, "v": 51},
    }
    assert mqtt.encode(colour) == {
        "key": "light_colour",
        "value": {"type": "COLOUR", "colour_value": {"h": 120, "s": 500, "v": 552}},
    }
    assert mqtt.decode(mqtt.encode(colour)) == colour
    assert gw.decode(gw.encode(colour)).value == HSV(120, 50, 130)
    for codec, high in [(gw, 100), (mqtt, 1000)]:
        white = Feature("light_colour_temp", 6500)
        data = codec.encode(white)
        assert data.get("value", data)["integer_value"] in (high, str(high))
        assert codec.decode(data) == white
    with pytest.raises(MappingError):
        mqtt.encode(Feature("light_colour", HSV(360, 101, 128)))


def test_read_native_report_preserves_the_valid_subset_and_uses_device_ranges():
    codec = GatewayCodec.for_light(
        [
            {"key": "light_brightness", "int_values": {"range": {"min": 1, "max": 1000}}},
            {
                "key": "light_colour",
                "color_values": {
                    "h": {"min": 0, "max": 360},
                    "s": {"min": 0, "max": 1000},
                    "v": {"min": 0, "max": 1000},
                },
            },
        ]
    )
    report = codec.read_reported(
        [
            {"key": "on_off", "type": "BOOL", "bool_value": True},
            {"key": "light_brightness", "type": "INTEGER", "integer_value": "1000"},
            {"key": "light_colour", "type": "COLOR", "bool_value": False},
            {"key": "light_mode", "type": "ENUM", "enum_value": "music"},
            {"key": "signal_strength", "type": "ENUM", "enum_value": "high"},
        ]
    )
    assert report.features == (Feature("on_off", True), Feature("light_brightness", 255))
    assert report.skipped == ("light_colour", "light_mode", "signal_strength")
    assert codec.encode(Feature("light_brightness", 128))["integer_value"] == 502
    colour = codec.decode(
        {"key": "light_colour", "type": "COLOR", "color_value": {"h": 120, "s": 1000, "v": 1000}}
    )
    assert colour.value == HSV(120, 100, 255)
    assert "light_colour_temp" not in codec.device.features
    with pytest.raises(MappingError):
        GatewayCodec.for_light([{"key": "light_brightness", "int_values": {"range": {}}}])
