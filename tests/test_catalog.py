import pytest

from sberhome_mapper import CATEGORIES, FEATURES, Device, Feature, MappingError
from sberhome_mapper.codecs import C2CCodec, GatewayCodec, LightScale


def test_published_catalog_is_available_offline():
    assert len(CATEGORIES) == 29
    assert len(FEATURES) == 96
    assert sum(len(c.features) for c in CATEGORIES.values()) == 227
    assert CATEGORIES["hvac_ac"].required == {"online", "on_off", "hvac_temp_set"}
    assert len(CATEGORIES["scenario_button"].any_of[0]) == 17
    assert FEATURES["temperature"].bounds == (-400, 2000)
    assert FEATURES["temperature"].writable is False
    assert FEATURES["hvac_heating_rate"].values == {
        "auto",
        "low",
        "medium",
        "high",
        *map(str, range(1, 11)),
    }
    assert FEATURES["unlock"].values == frozenset()
    assert FEATURES["unlock"].example == "unlock"
    assert FEATURES["open_percentage"].step == 5


@pytest.mark.parametrize(
    "factory",
    [
        lambda: Device("other", frozenset()),
        lambda: Device("socket", frozenset({"online"})),
        lambda: Device("light", frozenset({"online", "on_off", "current"})),
        lambda: Device.climate(modes=("unknown",)),
        lambda: Device.climate(target=(16, 32, 0)),
        lambda: Device.light(kelvin=(4000, 4000)),
        lambda: LightScale(value=(20, 1)),
    ],
)
def test_bad_definition_is_rejected_at_construction(factory):
    with pytest.raises(MappingError):
        factory()


def test_model_temperature_grid_filters_commands_for_both_profiles():
    device = Device.climate(target=(16, 30, 2))
    assert "temperature" in device.properties
    assert "temperature" not in device.capabilities
    assert "hvac_temp_set" in device.capabilities
    assert C2CCodec(device).model()["allowed_values"]["hvac_temp_set"]["integer_values"] == {
        "min": "16",
        "max": "30",
        "step": "2",
    }
    for codec in (GatewayCodec(device), C2CCodec(device)):
        for t in (15, 17, 31, 32, True, float("nan"), float("inf"), 22.1):
            with pytest.raises(MappingError):
                codec.encode_command([Feature("hvac_temp_set", t)])
