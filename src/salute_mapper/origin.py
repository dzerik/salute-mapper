"""Evidence for a Gateway device returning to the HA installation that exported it."""

import re
from base64 import urlsafe_b64encode
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Origin:
    status: str
    reason: str
    source: str | None = None


@dataclass(frozen=True, slots=True)
class HubDevice:
    """Comparable parts of a local export or Gateway device, without hardware serials."""

    key: str
    category: str
    manufacturer: str
    model: str
    name: str = ""
    parent_id: str | None = None
    external_id: str | None = field(default=None, repr=False)

    @property
    def product(self) -> tuple[str, str, str]:
        return self.category, self.manufacturer, self.model

    @property
    def scope(self) -> str:
        prefix, _, suffix = (self.external_id or "").partition("::")
        return prefix if suffix else ""


def _match_inventory(
    local: Sequence[HubDevice], children: Sequence[HubDevice]
) -> dict[str, Origin]:
    """A matching tree proves group membership separately from individual candidates."""
    by_product = defaultdict(list)
    by_name = defaultdict(list)
    for row in local:
        by_product[row.product].append(row.key)
        by_name[row.product, row.name].append(row.key)
    names = Counter((row.product, row.name) for row in children)
    found = {}
    anchor = False
    for row in children:
        candidates = by_product[row.product]
        named = by_name[row.product, row.name]
        exact = bool(row.name) and len(named) == names[row.product, row.name] == 1
        if exact and row.model != "Unknown":
            anchor = True
        if len(candidates) == 1:
            found[row.key] = Origin("confirmed", "vhub_model", candidates[0])
        elif exact:
            found[row.key] = Origin("confirmed", "vhub_name", named[0])
        else:
            found[row.key] = Origin("confirmed", "vhub_group")
    return found if anchor else {}


def _mqtt_suffix(value: str) -> str:
    """Build the exact unpadded Gateway suffix without parsing untrusted identifiers."""
    return urlsafe_b64encode(value.encode()).decode("ascii").rstrip("=")


@dataclass(slots=True)
class ExportIndex:
    """One read-only snapshot per request. Never retain device metadata between scans."""

    _inventories: dict[str, dict[str, HubDevice]] = field(default_factory=dict, repr=False)
    _pending: set[str] = field(default_factory=set, repr=False)
    _members: dict[str, Origin] = field(default_factory=dict, repr=False)
    _active: set[str] = field(default_factory=set)
    _known: set[str] = field(default_factory=set)
    _prefixes: set[str] = field(default_factory=set, repr=False)
    _hardware: dict[str, set[str]] = field(default_factory=dict, repr=False)
    _products: dict[tuple[str, str, str], set[str]] = field(default_factory=dict)
    _mqtt: dict[str, dict[str, dict[str, str]]] = field(
        default_factory=dict, init=False, repr=False
    )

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
        manufacturer: str = "",
        bridge_id: str = "",
        mqtt_login: str | None = None,
    ) -> None:
        """Register an export. An optional controller login enables exact MQTT matching."""
        self._active.add(entity_id)
        if known:
            self._known.add(entity_id)
            if mqtt_login:
                controllers = self._mqtt.setdefault(_mqtt_suffix(mqtt_login), {})
                exports = controllers.setdefault(bridge_id, {})
                exports[_mqtt_suffix(f"{mqtt_login}-{entity_id}")] = entity_id
            self._inventories.setdefault(bridge_id, {})[entity_id] = HubDevice(
                entity_id, category, manufacturer, model, name
            )
        else:
            self._pending.add(bridge_id)
        if prefix:
            self._prefixes.add(f"ha-{prefix}")
            if hardware_serial:
                self._hardware.setdefault(hardware_serial, set()).add(entity_id)
        if name and category and model and model != "Unknown":
            self._products.setdefault((name, category, model), set()).add(entity_id)

    def _index_mqtt(self, rows: list[HubDevice], children: Mapping[str, list[HubDevice]]) -> None:
        """Require one controller, one root and an exact child ID in the same namespace."""
        roots = defaultdict(list)
        identifiers = Counter(row.external_id for row in rows)
        for root in rows:
            if (
                not root.parent_id
                and root.scope
                and (root.category == "hub" or root.model == "hub")
            ):
                suffix = (root.external_id or "").partition("::")[2]
                roots[suffix].append(root)
        for suffix, controllers in self._mqtt.items():
            matches = roots[suffix]
            if len(controllers) != 1 or len(matches) != 1:
                continue
            root = matches[0]
            exports = next(iter(controllers.values()))
            for child in children.get(root.key, ()):
                if child.scope != root.scope or identifiers[child.external_id] != 1:
                    continue
                source = exports.get((child.external_id or "").partition("::")[2])
                if source:
                    self._members[child.key] = Origin("confirmed", "mqtt_external_id", source)
                    self._members[root.key] = Origin("confirmed", "mqtt_hub")

    def index_hubs(self, gateway: Iterable[HubDevice]) -> None:
        """Match complete snapshots only, keeping each local bridge and VHub separate."""
        self._members.clear()
        if not self._inventories:
            return
        rows = list(gateway)
        children = defaultdict(list)
        scopes = Counter(row.scope for row in rows)
        for row in rows:
            if row.parent_id:
                children[row.parent_id].append(row)
        hubs = defaultdict(list)
        for root in rows:
            if root.product != ("hub", "HA-SberBridge", "VHub") or root.parent_id or not root.scope:
                continue
            group = children[root.key]
            # One namespace contains the parent and exactly its direct children.
            if (
                len(group) < 2
                or scopes[root.scope] != len(group) + 1
                or any(row.scope != root.scope or not all(row.product) for row in group)
                or len({row.external_id for row in [root, *group]}) != len(group) + 1
            ):
                continue
            hubs[tuple(sorted(row.product for row in group))].append(group)
        for products, groups in hubs.items():
            local = [
                list(items.values())
                for entry, items in self._inventories.items()
                if entry not in self._pending
                and tuple(sorted(row.product for row in items.values())) == products
            ]
            if not local:
                continue
            if len(groups) > 1 or len(local) > 1:
                for group in groups:
                    self._members.update(
                        {row.key: Origin("ambiguous", "multiple_hubs") for row in group}
                    )
                continue
            self._members.update(_match_inventory(local[0], groups[0]))
        if self._mqtt:
            self._index_mqtt(rows, children)

    def resolve(
        self,
        identifiers: Mapping[str, str | None],
        *,
        marker: str | None = None,
        signature: tuple[str, str, str] | None = None,
        legacy: bool = False,
    ) -> Origin:
        """Explicit identifiers take priority over a complete VHub inventory."""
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
        member = self._members.get(identifiers.get("id") or "")
        if member and member.reason == "mqtt_external_id" and ids and member.source not in ids:
            return Origin("conflict", "different_ids")
        if local:
            source = next(iter(local))
            return Origin("confirmed" if source in self._known else "possible", ids[source], source)
        if legacy and ids:
            return Origin("legacy", "legacy_registry", next(iter(ids)))
        if member:
            if hardware and member.source and member.source not in hardware:
                return Origin("conflict", "different_ids")
            return member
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
