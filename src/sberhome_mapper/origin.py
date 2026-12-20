"""Evidence for a Gateway device returning to the HA installation that exported it."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Origin:
    status: str
    reason: str
    source: str | None = None


@dataclass(slots=True)
class ExportIndex:
    """One read-only snapshot per request. Never retain device metadata between scans."""

    _active: set[str] = field(default_factory=set)
    _known: set[str] = field(default_factory=set)
    _prefixes: set[str] = field(default_factory=set, repr=False)
    _hardware: dict[str, set[str]] = field(default_factory=dict, repr=False)
    _products: dict[tuple[str, str, str], set[str]] = field(default_factory=dict)

    def add(
        self,
        entity_id: str,
        *,
        known: bool,
        name: str = "",
        category: str = "",
        model: str = "",
        prefix: str | None = None,
        hardware_serial: str | None = None,
    ) -> None:
        self._active.add(entity_id)
        if known:
            self._known.add(entity_id)
        if prefix:
            self._prefixes.add(f"ha-{prefix}")
            if hardware_serial:
                self._hardware.setdefault(hardware_serial, set()).add(entity_id)
        if name and category and model and model != "Unknown":
            self._products.setdefault((name, category, model), set()).add(entity_id)

    def resolve(
        self,
        identifiers: Mapping[str, str | None],
        *,
        marker: str | None = None,
        signature: tuple[str, str, str] | None = None,
        legacy: bool = False,
    ) -> Origin:
        """Use only the protocol's ID fields for confirmation. A product can only suggest."""
        ids = {
            v: k for k, v in identifiers.items() if v and re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+", v)
        }
        local = self._active.intersection(ids)
        if (
            marker
            and re.fullmatch(r"ha-[0-9a-f]{8}", marker)
            and self._prefixes
            and marker not in self._prefixes
        ):
            return Origin("conflict", "foreign_marker")
        if len(ids) > 1 and (local or legacy):
            return Origin("conflict", "different_ids")
        hardware = self._hardware.get(marker or "", set())
        if hardware and ids and hardware.isdisjoint(ids):
            return Origin("conflict", "different_ids")
        if local:
            source = next(iter(local))
            return Origin("confirmed" if source in self._known else "possible", ids[source], source)
        if legacy and ids:
            return Origin("legacy", "legacy_registry", next(iter(ids)))
        if marker in self._prefixes:
            return Origin("possible", "instance_marker")
        if hardware:
            if len(hardware) > 1:
                return Origin("ambiguous", "shared_hardware")
            return Origin("possible", "hardware_marker", next(iter(hardware)))
        if not ids and signature:
            candidates = self._products.get(signature, set())
            if len(candidates) == 1:
                return Origin("possible", "product", next(iter(candidates)))
            if candidates:
                return Origin("ambiguous", "multiple_products")
        return Origin("unknown", "no_match")
