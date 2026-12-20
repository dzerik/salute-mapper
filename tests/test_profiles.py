import pytest

from sberhome_mapper import CATEGORIES, FEATURES, HSV, Device, Feature, HVACMode, MappingError
from sberhome_mapper.codecs import C2CCodec, GatewayCodec


def test_curtain_selects_command_or_percent():
    with pytest.raises(MappingError):
        Device.for_category("curtain", ["open_state"])
    device = Device.for_category("curtain", ["open_set"], choices={"open_set": ("open", "close")})
    assert device.features == {"online", "open_state", "open_set"}
    assert C2CCodec(device).model()["allowed_values"]["open_set"]["enum_values"]["values"] == [
        "open",
        "close",
    ]
    with pytest.raises(MappingError):
        C2CCodec(device).encode_command([Feature("open_set", "stop")])
    with pytest.raises(MappingError):
        C2CCodec(device).encode_state([Feature("open_set", "close")])
    assert GatewayCodec(device).encode_command([Feature("open_set", "close")]) == [
        {"key": "open_set", "type": "INTEGER", "integer_value": 0}
    ]


PAIRS = [(cat, k) for cat, spec in CATEGORIES.items() for k in sorted(spec.features)]


def values(key):
    spec = FEATURES[key]
    if spec.type == "BOOL":
        return (True, False)
    if key == "hvac_work_mode":
        return tuple(HVACMode)
    if spec.type == "ENUM":
        return sorted(spec.values) or [spec.example]
    if key == "light_colour":
        return [HSV(120, 50, 255)]
    if spec.type == "FLOAT":
        return [0.375]
    return [
        dict(
            light_colour_temp=6500,
            light_brightness=255,
            hvac_temp_set=22,
            hvac_humidity_set=50,
            air_pressure=745,
            temperature=-12.3,
            current=1.5,
        ).get(key, 50 if key.startswith("open_") else 0)
    ]


@pytest.mark.parametrize(("category", "key"), PAIRS)
def test_all_protocol_links(category, key):
    device = Device.for_category(category)
    for codec in [C2CCodec(device), GatewayCodec(device)]:
        for value in values(key):
            feature = Feature(key, value)
            batch = (feature,)
            if FEATURES[key].usage in ("state_read_only", "state_read_write"):
                assert codec.decode_state(codec.encode_state(batch)) == batch
            else:
                with pytest.raises(MappingError):
                    codec.encode_state(batch)
            if FEATURES[key].writable:
                assert codec.decode_command(codec.encode_command(batch)) == batch
            else:
                with pytest.raises(MappingError):
                    codec.encode_command(batch)
            if key in device.events:
                assert codec.decode_event(codec.encode_event(feature)) == feature


def test_conditional_and_limits():
    assert len(PAIRS) == 227
    for cat in ("gate", "sensor_air", "sensor_temp", "scenario_button", "valve"):
        with pytest.raises(MappingError):
            Device.for_category(cat, [])
    for subset in ([], ["middle"], ["open", "open"]):
        with pytest.raises(MappingError):
            Device.for_category("gate", choices={"open_set": subset})
    with pytest.raises(MappingError):
        Device.for_category("intercom", choices={"unlock": ["other"]})
    d = Device.for_category(
        "hvac_humidifier", limits={"hvac_water_level": (0, 4.5), "hvac_humidity_set": (40, 70, 5)}
    )
    codec = C2CCodec(d)
    assert codec.model()["allowed_values"]["hvac_water_level"]["float_values"] == {
        "min": 0,
        "max": 4.5,
    }
    assert codec.encode(Feature("hvac_water_level", 4.45))["value"]["float_value"] == 4.45
    with pytest.raises(MappingError):
        codec.encode(Feature("hvac_water_level", 4.51))
    with pytest.raises(MappingError):
        codec.encode_command([Feature("hvac_humidity_set", 42)])
    for limits in [(0, 200, 1), (40, 70, 0), (40, 70, 4), (30, 70)]:
        with pytest.raises(MappingError):
            Device.for_category("hvac_humidifier", limits={"hvac_humidity_set": limits})


def test_every_reference_example_decodes_without_changing_key():
    import json
    from pathlib import Path

    snapshot = json.loads(
        (Path(__file__).parents[1] / "schemas" / "sber_full_spec.json").read_text()
    )
    for key, function in snapshot["functions"].items():
        device = Device.for_category(function["used_in_categories"][0])
        codec = C2CCodec(device)
        feature = codec.decode(function["state_example"])
        assert feature.key == key
        encoded = codec.encode(feature)
        if key in {"tvoc_float", "hcho_float"}:
            assert encoded["value"]["float_value"] == 0.205
        if key == "source":
            assert encoded["value"]["enum_value"] == "hdmi1"


@pytest.mark.parametrize("value", ["nan", "inf", "0,25", " 0.3", "1.0x", True, {}, None])
def test_bad_float_strings_never_become_measurements(value):
    with pytest.raises(MappingError):
        C2CCodec(Device.for_category("sensor_air")).decode(
            {"key": "hcho_float", "value": {"type": "FLOAT", "float_value": value}}
        )


def test_cover_step_checks_commands_but_allows_intermediate_positions():
    codec = C2CCodec(Device.for_category("curtain"))
    assert codec.encode_state([Feature("open_percentage", 51)])
    with pytest.raises(MappingError):
        codec.encode_command([Feature("open_percentage", 51)])
    with pytest.raises(MappingError):
        codec.decode_command(
            [{"key": "open_percentage", "value": {"type": "INTEGER", "integer_value": "51"}}]
        )
