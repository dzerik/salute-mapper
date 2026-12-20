"""Agreement of the selected HA profile, advertised C2C model and actual commands."""

import pytest

from sberhome_mapper import Feature, MappingError
from sberhome_mapper.codecs import C2CCodec
from sberhome_mapper.ha import HomeAssistantMapper, ServiceCall
from sberhome_mapper.openings import opening_profile


@pytest.mark.parametrize(
    ("domain", "category"),
    [("valve", "valve"), ("cover", "curtain"), ("cover", "gate"), ("cover", "window_blind")],
)
def test_position_support_controls_all_three_paths(domain, category):
    attrs = {"supported_features": 3, "current_position": 42}
    mapper = HomeAssistantMapper.from_ha(domain, attrs, category=category)
    assert "open_percentage" not in mapper.device.features
    assert not any(f.key == "open_percentage" for f in mapper.read("open", attrs))
    with pytest.raises(MappingError):
        mapper.to_services([Feature("open_percentage", 45)])
    with pytest.raises(MappingError):
        mapper.to_services([Feature("open_set", "stop")])

    attrs["supported_features"] = 15
    mapper = HomeAssistantMapper.from_ha(domain, attrs, category=category)
    codec = C2CCodec(mapper.device)
    assert codec.model()["allowed_values"]["open_percentage"]["integer_values"]["step"] == "1"
    assert Feature("open_percentage", 42) in mapper.read("opening", attrs)
    position = Feature("open_percentage", 37)
    assert codec.decode_command(codec.encode_command([position])) == (position,)
    assert mapper.to_services([position]) == [
        ServiceCall(domain, f"set_{domain}_position", {"position": 37})
    ]
    assert mapper.to_services([Feature("open_set", "stop")]) == [
        ServiceCall(domain, f"stop_{domain}", {})
    ]


def test_profile_distinguishes_observation_from_command():
    profile = opening_profile(
        "curtain", "opening", {"supported_features": 7, "current_position": 37, "speed": "low"}
    )
    assert profile.read() == {"open_state": "opening", "open_percentage": 37, "open_rate": "low"}
    assert "open_set" in profile.describe()
    assert profile.action("open_state", "open") is None
    assert profile.action("open_set", "stop") is None
    assert profile.action("open_rate", "high") is None
    assert profile.action("open_set", "close") == ServiceCall("cover", "close_cover", {})
    assert profile.action("open_percentage", 42) == ServiceCall(
        "cover", "set_cover_position", {"position": 42}
    )


def test_legacy_and_invalid_flags():
    assert "open_percentage" in opening_profile("curtain", "open", {}).describe()
    assert "open_percentage" not in opening_profile("valve", "open", {}).describe()
    for flags in (-1, True, None, "malformed"):
        assert (
            "open_percentage"
            not in opening_profile("valve", "open", {"supported_features": flags}).describe()
        )


def test_no_denormalized_or_faulty_position_commands():
    profile = opening_profile(
        "valve", "closed", {"supported_features": 15, "current_position": float("inf")}
    )
    assert profile.read() == {"open_state": "close"}
    for bad in [True, None, float("inf"), float("nan"), "oops", {}, -1, 101, 2.5]:
        assert profile.action("open_percentage", bad) is None
    assert profile.action("open_set", []) is None


def test_position_only_and_sensor_only_controls():
    position_only = opening_profile(
        "valve", "open", {"supported_features": 4, "current_position": 63}
    )
    assert "open_set" not in position_only.describe()
    assert position_only.action("open_set", "open") is None
    assert position_only.read()["open_percentage"] == 63
    blind = HomeAssistantMapper.from_ha(
        "cover", {"device_class": "blind", "current_tilt_position": 50, "speed": "low"}
    )
    assert {"open_rate", "light_transmission_percentage"} <= blind.device.properties
    assert blind.entities["open_rate"].domain == "sensor"
    assert blind.entities["light_transmission_percentage"].domain == "sensor"
    for cmd in (Feature("open_rate", "high"), Feature("light_transmission_percentage", 10)):
        with pytest.raises(MappingError):
            blind.to_services([cmd])


def test_gateway_binary_contract_preserves_readings_and_restricts_commands():
    from sberhome_mapper.gateway_openings import gateway_opening_profile

    valve = gateway_opening_profile("valve", "opened", 80)
    assert valve.read() == {"open_state": "open", "open_percentage": 80}
    assert valve.action("open_percentage", 30) is None
    assert valve.action("open_set", "stop") is None
    assert valve.action("open_set", "close") == ("open_set", "close")
    curtain = gateway_opening_profile("curtain", "opening", 10)
    assert curtain.action("open_percentage", 30) == ("open_percentage", 30)
    assert curtain.action("open_set", "stop") == ("open_set", "stop")


def test_report_and_query_can_have_distinct_readings():
    from sberhome_mapper.capabilities import DeviceProfile, Property

    profile = DeviceProfile(
        (),
        (
            Property("query", 0, reportable=False),
            Property("report", False, retrievable=False),
            Property("missing", None),
        ),
    )
    assert profile.read() == {"query": 0}
    assert profile.read(report=True) == {"report": False}
    assert "missing" in profile.describe()
