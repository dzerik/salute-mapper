"""Полная сверка данных из снимка с публичными таблицами генератора."""

from __future__ import annotations

import json

import pytest

from sberhome_mapper import _generated as gen
from tools import codegen


@pytest.fixture
def spec():
    return json.loads(codegen.SPEC_FILE.read_text(encoding="utf-8"))


def test_catalog_features_and_obligations(spec):
    """Проверяем каждую связь в обоих направлениях, в том числе только условные."""
    categories = spec["categories"]
    assert sum(map(len, gen.CATEGORY_REFERENCE_FEATURES.values())) == 227
    assert {
        key: set(c["all_features"]) for key, c in categories.items()
    } == gen.CATEGORY_REFERENCE_FEATURES
    for key, category in categories.items():
        assert gen.CATEGORY_OBLIGATORY_FEATURES.get(key, set()) == set(category["obligatory"])
        assert gen.CATEGORY_CONDITIONAL_FEATURES.get(key, set()) == set(category["conditional"])
        assert gen.CATEGORY_ANY_OF_GROUPS.get(key, ()) == tuple(
            map(frozenset, category["conditional_any_of"])
        )
    for key, feature in spec["functions"].items():
        assert (
            sorted(c for c, fs in gen.CATEGORY_REFERENCE_FEATURES.items() if key in fs)
            == feature["used_in_categories"]
        )


def test_all_declared_values_reach_codegen(spec):
    """Сравниваем значения, включая обе границы и шаг. Примеры команд не образуют закрытый ENUM."""
    functions = spec["functions"]
    assert {k: v["type"] for k, v in functions.items()} == gen.FEATURE_TYPES
    assert {k: v["usage_mode"] for k, v in functions.items()} == gen.FEATURE_USAGE_MODES
    assert {
        k: v["narrowing"] for k, v in functions.items() if v["narrowing"]
    } == gen.FEATURE_NARROWING
    assert {
        k: set(v["enum_values"]) for k, v in functions.items() if v.get("enum_values")
    } == gen.FEATURE_ENUM_VALUES
    assert {
        k: v["enum_descriptions"] for k, v in functions.items() if v.get("enum_values")
    } == gen.FEATURE_ENUM_LABELS
    assert gen.FEATURE_ENUM_VALUES["hvac_heating_rate"] == {
        "auto",
        "high",
        "medium",
        "low",
        *map(str, range(1, 11)),
    }
    assert sum(map(len, gen.FEATURE_ENUM_VALUES.values())) == 175
    assert gen.ENUM_EXAMPLE_ONLY_VALUES == {"unlock": "unlock", "reject_call": "reject"}
    assert {
        k: tuple(map(float, v["range"].split(",")))
        for k, v in functions.items()
        if v["type"] in {"INTEGER", "FLOAT"}
    } == gen.FEATURE_RANGES
    assert {k: v["step"] for k, v in functions.items() if "step" in v} == gen.FEATURE_STEPS
    assert len(gen.FEATURE_STEPS) == 23
    assert gen.FEATURE_STEPS["light_transmission_percentage"] == 10
    assert "temperature" not in gen.FEATURE_STEPS


def test_every_structure_field_reaches_codegen(spec):
    """Помимо model/device сохраняются тип и обязательность каждого поля семи структур."""
    assert sum(map(len, gen.STRUCTURE_FIELDS.values())) == 42
    for name, structure in spec["structures"].items():
        assert gen.STRUCTURE_FIELDS[name] == {
            k: (v["type"], v["obligatory"], v["conditional"])
            for k, v in structure["fields"].items()
        }
    assert {
        "integer_values": {"min", "max", "step"},
        "float_values": {"min", "max"},
        "enum_values": {"values"},
    } == gen.ALLOWED_VALUES_REQUIRED_FIELDS
    assert spec["protocol"]["value_field_types"] == gen.VALUE_FIELD_JSON_TYPES
    assert {
        k: tuple(v) for k, v in spec["protocol"]["colour_ranges"].items()
    } == gen.COLOUR_COMPONENT_RANGES
    assert {int(k): v for k, v in spec["protocol"]["error_codes"].items()} == gen.SBER_ERROR_CODES


@pytest.mark.parametrize(
    ("section", "key", "field", "bad"),
    [
        ("functions", "light_brightness", "range", "10..20"),
        ("functions", "light_brightness", "range", "0,inf"),
        ("functions", "light_brightness", "step", 0),
        ("functions", "source", "enum_values", ["hdmi1"]),
        ("functions", "online", "usage_mode", None),
        ("categories", "light", "all_features", ["alien"]),
        ("categories", "light", "obligatory", ["voltage"]),
        ("structures", "model", "fields", {}),
        ("protocol", "colour_ranges", "s", None),
        ("protocol", "allowed_values_required_fields", "integer_values", ["min", "max"]),
    ],
)
def test_incomplete_catalog_cannot_overwrite_outputs(
    spec, section, key, field, bad, tmp_path, monkeypatch
):
    """Дефект входных данных останавливает команду до записи первого модуля."""
    spec[section][key][field] = bad
    path = tmp_path / "input.json"
    path.write_text(json.dumps(spec))
    monkeypatch.setattr(codegen, "SPEC_FILE", path)
    monkeypatch.setattr(codegen, "OUTPUT_DIR", tmp_path)
    assert codegen.main([]) == 2
    assert list(tmp_path.iterdir()) == [path]
