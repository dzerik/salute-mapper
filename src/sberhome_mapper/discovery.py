"""Identify Gateway and StarOS records without performing discovery I/O."""

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from .categories import IMAGE_TYPE_MAP
from .products import PRODUCTS as _PRODUCTS
from .products import product_name
from .spec import CATEGORIES


@dataclass(frozen=True, slots=True)
class Identity:
    category: str | None
    kind: str | None
    family: str | None
    product: str | None
    model: str | None
    model_source: str | None
    sources: tuple[str, ...]
    conflicts: tuple[str, ...]
    features: frozenset[str]
    manufacturer: str | None = None
    declared: frozenset[str] = frozenset()
    commands: frozenset[str] = frozenset()
    uninitialized: frozenset[str] = frozenset()

    @property
    def display_model(self) -> str | None:
        """Human-readable model, keeping the raw model separate from product codes."""
        if self.conflicts or self.kind != "speaker":
            return self.model
        code = (self.product or self.model or "").casefold()
        return product_name(code) or self.model


_FAMILIES = {
    "sberboom": "speaker",
    "aura": "speaker",
    "sberportal": "smart_display",
    "sberbox": "set_top_box",
    "satellite": "satellite",
}
_IMAGES = {
    "dt_boom": "sberboom",
    "dt_sberboom": "sberboom",
    "dt_aura": "aura",
    "dt_portal": "sberportal",
    "dt_sberbox": "sberbox",
    "dt_box": "sberbox",
    "dt_satellite": "satellite",
}
_ALIASES = {
    "bulb": "light",
    "ledstrip": "led_strip",
    "sensor_motion": "sensor_pir",
    "sensor_temp_humidity": "sensor_temp",
    "button_scenario": "scenario_button",
    "cat_button": "scenario_button",
    "hvac_underfloor": "hvac_underfloor_heating",
}
# Never infer a SKU from an icon, a room name or a set of radio capabilities.
EPOCH_PREFIXES = ("1970-01-01", "0001-01-01")


def _get(record: object, key: str) -> Any:
    if isinstance(record, Mapping):
        value = record.get(key, record.get(key.encode()))
        return value.decode("utf8", errors="replace") if isinstance(value, bytes) else value
    return getattr(record, key, None)


def _text(record: object, *names: str) -> str | None:
    for name in names:
        value = _get(record, name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _family(value: str | None) -> str | None:
    if not value:
        return None
    product = re.sub(r"[ _]+", "-", value.casefold())
    if product == "сбербум-2.0":
        return "aura"
    for name in _FAMILIES:
        if product == name or product.startswith(name + "-"):
            return name
    return None


def _lookup(value: str | None) -> str | None:
    name = (value or "").casefold()
    if name.startswith(("dt_", "cat_")):
        name = name.split("_", 1)[1]
    if value == "cat_button" or (value or "").startswith("cat_button_"):
        return "scenario_button"
    resolved = IMAGE_TYPE_MAP.get(value or "")
    if resolved in CATEGORIES:
        return resolved
    while name:
        if name in CATEGORIES:
            return name
        if name in _ALIASES:
            return _ALIASES[name]
        name = name.rpartition("_")[0]
    return None


def _keys(device: object, field: str) -> frozenset[str]:
    records = _get(device, field)
    if isinstance(records, Mapping):
        return frozenset(k for k in records if isinstance(k, str))
    if isinstance(records, (tuple, list)):
        return frozenset(k for entry in records if (k := _text(entry, "key")))
    return frozenset()


def _uninitialized(device: object) -> frozenset[str]:
    records = _get(device, "reported_state")
    if not isinstance(records, (tuple, list)):
        return frozenset()
    return frozenset(
        k
        for item in records
        if (k := _text(item, "key")) and (_text(item, "last_sync") or "").startswith(EPOCH_PREFIXES)
    )


def _stereo_source(device: object) -> str | None:
    model = _text(_get(device, "device_info"), "model")
    image = _text(device, "image_set_type")
    categories = _get(device, "full_categories")
    slug = _text(device, "primary_category_slug")
    if not slug and isinstance(categories, (list, tuple)) and categories:
        slug = _text(categories[0], "slug")
    if slug not in (None, "default", "stereopair") or (
        image and not image.startswith("dt_stereopair_")
    ):
        return None
    if model:
        return "device_info.model" if model == "stereopair" else None
    return "image_set_type" if image else None


def _identify(device: object, staros: object, mdns: object, issues: list[str]) -> Identity:
    info = _get(device, "device_info")
    model = _text(info, "model") or _text(_get(info, "model"), "model")
    manufacturer = _text(info, "manufacturer") or _text(_get(info, "model"), "manufacturer")
    model_source = "device_info.model" if model else None
    cloud = _text(staros, "product")
    local = _text(mdns, "type")
    pid = _text(info, "product_id")
    known_id = (
        pid
        if pid
        and pid.casefold() in _PRODUCTS
        and (
            not manufacturer
            or manufacturer.casefold() in {"sber", "sberdevices", "сбер", "сбердевайсы"}
        )
        else None
    )
    ids = {"staros.product": cloud, "mdns.type": local, "device_info.product_id": known_id}
    product = cloud or local or known_id
    image = (_text(device, "image_set_type") or "").casefold()
    image_family = next(
        (v for k, v in _IMAGES.items() if image == k or image.startswith(k + "_")), None
    )
    candidates = {
        "staros.product": _family(cloud),
        "mdns.type": _family(local),
        "device_info.product_id": _family(known_id),
        "device_info.model": _family(model),
        "device_type_name": _family(_text(device, "device_type_name")),
        "image_set_type": image_family,
    }
    sources = [k for k, v in candidates.items() if v]
    families = {v for v in candidates.values() if v}
    if len(families) > 1:
        issues.append("incompatible device families")
    if len({v.casefold() for v in ids.values() if v}) > 1:
        issues.append("different product identifiers")
    if (
        product
        and model
        and product.casefold() in _PRODUCTS
        and _family(model)
        and model.casefold() not in (product.casefold(), _PRODUCTS[product.casefold()].casefold())
    ):
        issues.append("model and product disagree")
    slugs = [_text(device, "primary_category_slug")]
    categories = _get(device, "full_categories")
    if isinstance(categories, (list, tuple)):
        slugs.extend(_text(item, "slug") for item in categories)
    known = list(dict.fromkeys(s for s in slugs if s in CATEGORIES or s == "sber_speaker"))
    category = known[0] if known else None
    if len(known) > 1:
        issues.append("multiple category slugs")
    if category:
        sources.insert(0, "full_categories.slug")
    hint = _lookup(image)
    if category and hint and hint != category:
        issues.append("category and image disagree")
    if families and (category not in (None, "sber_speaker") or hint):
        issues.append("StarOS family conflicts with device category")
    family = next(iter(families)) if len(families) == 1 and not issues else None
    stereo = _stereo_source(device)
    if stereo:
        sources.append(stereo)
        category = "sber_stereo_pair"
        family = None
    elif family:
        category = "sber_speaker"
        if not model and product and product.casefold() in _PRODUCTS:
            model = _PRODUCTS[product.casefold()]
            model_source = next(key for key, value in ids.items() if value)
    elif category is None and not issues:
        category = hint or _lookup(_text(device, "device_type_name"))
        if category:
            sources.append("image_set_type" if hint else "device_type_name")
    return Identity(
        category,
        "stereo_pair" if stereo else _FAMILIES[family] if family else category,
        family,
        product,
        model,
        model_source,
        tuple(sources),
        tuple(issues),
        _keys(device, "attributes") | _keys(device, "reported_state"),
        manufacturer,
        _keys(device, "attributes"),
        _keys(device, "commands"),
        _uninitialized(device),
    )


def identify(device: object) -> Identity:
    """Classify a Gateway record or DTO without matching other inventories."""
    return _identify(device, None, None, [])


def identify_mdns(properties: object) -> Identity:
    """Classify TXT properties of an already selected _staros._tcp service."""
    return _identify(None, None, properties, [])


def identify_staros(record: object) -> Identity:
    """Classify a /v18/devices record, including devices absent from Gateway."""
    return _identify(None, record, None, [])


def _index(records: Iterable[object], *names: str) -> dict[str, list[object]]:
    index: dict[str, list[object]] = {}
    for record in records:
        if serial := _text(record, *names):
            index.setdefault(serial, []).append(record)
    return index


def discover(
    devices: Iterable[object], *, staros: Iterable[object] = (), mdns: Iterable[object] = ()
) -> tuple[Identity, ...]:
    """Enrich Gateway records in input order. Never join by a friendly name or room."""
    devices = tuple(devices)
    serials = [
        None if _stereo_source(d) else _text(d, "serial_number", "serialNumber") for d in devices
    ]
    counts = Counter(serials)
    inventories = {
        "staros": _index(staros, "serialNumber", "serial_number"),
        "mdns": _index(mdns, "id"),
    }
    results = []
    for device, serial in zip(devices, serials, strict=True):
        issues = []
        match: dict[str, object] = {}
        if serial:
            if counts[serial] > 1:
                issues.append("duplicate Gateway serial")
            else:
                for source, index in inventories.items():
                    records = index.get(serial, [])
                    if len(records) > 1:
                        issues.append(f"duplicate {source} serial")
                    elif records:
                        match[source] = records[0]
        results.append(_identify(device, match.get("staros"), match.get("mdns"), issues))
    return tuple(results)
