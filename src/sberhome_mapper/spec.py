"""Immutable C2C reference data. Numeric bounds are in C2C units."""

import json
from dataclasses import dataclass
from importlib.resources import files
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class FeatureSpec:
    type: str
    usage: str
    bounds: tuple[float, float] | None
    step: float | None
    values: frozenset[str]
    narrowing: str | None
    example: str | None

    @property
    def writable(self) -> bool:
        return self.usage in ("state_read_write", "command_only")


@dataclass(frozen=True, slots=True)
class CategorySpec:
    features: frozenset[str]
    required: frozenset[str]
    conditional: frozenset[str]
    any_of: tuple[frozenset[str], ...]


_data = json.loads(files(__package__).joinpath("catalog.json").read_text(encoding="utf-8"))
SOURCE: str = _data["source"]
GENERATED_AT: str = _data["generated_at"]

FEATURES = MappingProxyType(
    {
        k: FeatureSpec(
            f["type"],
            f["usage"],
            tuple(f["bounds"]) if "bounds" in f else None,
            f.get("step"),
            frozenset(f.get("values", ())),
            f["narrowing"],
            f.get("example"),
        )
        for k, f in _data["functions"].items()
    }
)
CATEGORIES = MappingProxyType(
    {
        k: CategorySpec(
            frozenset(c["features"]),
            frozenset(c["required"]),
            frozenset(c["conditional"]),
            tuple(map(frozenset, c["any_of"])),
        )
        for k, c in _data["categories"].items()
    }
)
COLOUR_RANGES: MappingProxyType[str, tuple[int, int]] = MappingProxyType(
    {k: (v[0], v[1]) for k, v in _data["colour_ranges"].items()}
)
del _data
