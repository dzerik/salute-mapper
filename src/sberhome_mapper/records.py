"""Passive Gateway records and stereo topology independent of the cloud client."""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


def field(record: object, key: str) -> Any:
    """Read the same field on a typed record, a JSON mapping or mDNS properties."""
    if isinstance(record, Mapping):
        value = record.get(key, record.get(key.encode()))
        return value.decode("utf8", errors="replace") if isinstance(value, bytes) else value
    return getattr(record, key, None)


def text(record: object, *names: str) -> str | None:
    """Select the first non-empty string."""
    for name in names:
        value = field(record, name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def category_slug(device: object) -> str | None:
    """Honor the first category even if a later record looks more familiar."""
    slug = text(device, "primary_category_slug")
    categories = field(device, "full_categories")
    if not slug and isinstance(categories, (list, tuple)) and categories:
        return text(categories[0], "slug")
    return slug


def stereo_source(device: object) -> str | None:
    """Detect a virtual stereo parent only when the image, slug and model agree."""
    image = text(device, "image_set_type")
    if category_slug(device) not in (None, "default", "stereopair") or (
        image and not image.startswith("dt_stereopair_")
    ):
        return None
    model = text(field(device, "device_info"), "model")
    if model:
        return "device_info.model" if model == "stereopair" else None
    return "image_set_type" if image else None


def is_stereo_parent(dto: object) -> bool:
    """Return whether the Gateway record identifies a virtual stereo parent."""
    return stereo_source(dto) is not None


def _number[N: (int, float)](raw: Any, parse: type[N]) -> N | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        value = parse(raw)
    except (ValueError, TypeError, OverflowError):
        return None
    return None if isinstance(value, float) and not math.isfinite(value) else value


@dataclass(frozen=True, slots=True)
class JsonReading:
    """Decode raw Gateway fields with the same fallback order as AttributeValueDto."""

    key: str | None
    last_sync: str | None
    float_value: float | None
    integer_value: int | None
    value: Any

    @classmethod
    def from_mapping(cls, row: Mapping[str, Any]) -> JsonReading:
        integer = integer_value(row.get("integer_value"))
        decimal = _number(row.get("float_value"), float)
        kind = (text(row, "type") or "").lower()
        values = {
            "bool": row.get("bool_value"),
            "integer": integer,
            "float": decimal,
            "enum": row.get("enum_value"),
            "string": row.get("string_value"),
            "color": row.get("color_value"),
            "schedule": row.get("schedule_value"),
        }
        if kind in values:
            value = values[kind] if f"{kind}_value" in row else row.get("value")
        else:
            value = next((v for v in values.values() if v is not None), row.get("value"))
        return cls(row.get("key"), row.get("last_sync"), decimal, integer, value)


def integer_value(raw: object) -> int | None:
    """Accept the decimal strings returned by Gateway for INTEGER fields."""
    return _number(raw, int)


def desired_attribute(device: object, key: str) -> Any:
    """Find the first desired field without trusting its declared type."""
    return next(
        (row for row in field(device, "desired_state") or () if field(row, "key") == key), None
    )


def desired_value(device: object, key: str) -> Any:
    row = desired_attribute(device, key)
    return JsonReading.from_mapping(row).value if isinstance(row, Mapping) else field(row, "value")


def reported_value(device: object, key: str) -> Any:
    """Read a reported diagnostic, ignoring desired values and channel requests."""
    getter = getattr(device, "reported_value", None)
    if callable(getter):
        return getter(key)
    for reading in field(device, "reported_state") or ():
        if field(reading, "key") == key:
            if not isinstance(reading, Mapping):
                return field(reading, "value")
            return JsonReading.from_mapping(reading).value
    return None


@dataclass(frozen=True, slots=True)
class Pair:
    """Stable identity exists only when both physical members are unambiguous."""

    status: str
    left_id: str | None = None
    right_id: str | None = None
    pair_id: str | None = None

    @property
    def members(self) -> tuple[tuple[str, str], ...]:
        """Return confirmed channel assignments in playback order."""
        if self.left_id and self.right_id:
            return (("left", self.left_id), ("right", self.right_id))
        return ()


def _speaker(device: object) -> bool:
    model = text(field(device, "device_info"), "model")
    if model:
        return model.startswith("sberboom")
    return (text(device, "image_set_type") or "").startswith("dt_boom")


def _resolve(
    parent: object,
    children: list[object],
    homes: Mapping[str, str | None],
    serials: Counter[str],
) -> Pair:
    if len(children) > 2 or field(parent, "parent_id"):
        return Pair("conflict")
    home = homes.get(field(parent, "id") or "")
    channels: dict[str, tuple[str, str]] = {}
    for child in children:
        child_id = field(child, "id") or ""
        serial = text(child, "serial_number") or ""
        channel = reported_value(child, "position")
        child_home = homes.get(child_id)
        if (
            not _speaker(child)
            or (child_home and home and child_home != home)
            or serials[serial] > 1
        ):
            return Pair("conflict")
        if channel in ("none", "", None):
            continue
        if channel not in ("left", "right") or channel in channels:
            return Pair("conflict")
        if child_id and serial and child_home:
            channels[channel] = (child_id, serial)
    if len(channels) != 2 or not home:
        return Pair("incomplete")
    left, right = channels["left"], channels["right"]
    # Preserve the exact encoding used for IDs in existing HA installations.
    payload = json.dumps(sorted((left[1], right[1]))).encode()
    return Pair("confirmed", left[0], right[0], hashlib.sha256(payload).hexdigest()[:24])


def index_pairs(devices: Mapping[str, object], homes: Mapping[str, str | None]) -> dict[str, Pair]:
    """Resolve stereo links using parent IDs, homes, serials and reported channels."""
    children: dict[str, list[object]] = defaultdict(list)
    serials: Counter[str] = Counter()
    for device in devices.values():
        if parent_id := field(device, "parent_id"):
            children[parent_id].append(device)
        if serial := text(device, "serial_number"):
            serials[serial] += 1
    return {
        uid: _resolve(parent, children[uid], homes, serials)
        for uid, parent in devices.items()
        if is_stereo_parent(parent)
    }
