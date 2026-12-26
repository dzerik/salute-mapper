"""Translate a Gateway record into stable, platform-neutral entity descriptions."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

from .categories import resolve_category
from .discovery import identify
from .gateway_profiles import feature_profile
from .gateway_registry import CATEGORIES, FEATURES, CategoryRule
from .gateway_state import Reading, merge_readings, primary_state, select_features
from .records import (
    JsonReading,
    Pair,
    category_slug,
    is_stereo_parent,
    reported_value,
    text,
)
from .records import field as get


@dataclass(frozen=True, slots=True)
class GatewayEntity[P: str = str]:
    """The host binds platform, class, units and categorical states to its own enums."""

    platform: P
    unique_id: str
    name: str
    state: Any
    attributes: dict[str, Any] = field(default_factory=dict)
    device_class: Any | None = None
    unit_of_measurement: str | None = None
    sber_category: str | None = None
    state_attribute_key: str | None = None
    entity_category: Any | None = None
    icon: str | None = None
    options: tuple[str, ...] | None = None
    min_value: float | None = None
    max_value: float | None = None
    step: float | None = None
    scale: float = 1.0
    enabled_by_default: bool = True
    suggested_display_precision: int | None = None
    event_types: tuple[str, ...] | None = None
    state_class: Any | None = None
    command_value: str | None = None

    def allows_command(self, device: object) -> bool:
        """Recheck dynamic restrictions against the current snapshot before sending."""
        if self.platform in ("sensor", "binary_sensor", "event"):
            return False
        return _allows_command(device, self.sber_category, self.state_attribute_key)


def _allows_command(device: object, category: str | None, key: str | None) -> bool:
    if category == "sber_speaker" and key == "position":
        return any(get(cmd, "key") == key for cmd in get(device, "commands") or ())
    return True


def resolve_device_category(dto: object) -> str | None:
    """Apply the same conservative resolution to DTOs and raw Gateway JSON."""
    if is_stereo_parent(dto):
        return "sber_stereo_pair"
    if text(get(dto, "device_info"), "model") == "stereopair":
        return None
    slug = category_slug(dto)
    category = resolve_category(text(dto, "image_set_type"), slug=slug)
    if category is None and slug in (None, "default"):
        identity = identify(dto)
        if identity.kind == "speaker" and identity.product and not identity.conflicts:
            return "sber_speaker"
    return category


def _readings(device: object, key: str) -> Iterator[Reading]:
    for row in get(device, key) or ():
        if row is not None:
            yield JsonReading.from_mapping(row) if isinstance(row, Mapping) else row


def primary_entity(
    values: Mapping[str, Any],
    rule: CategoryRule,
    device_id: str,
    name: str,
    category: str,
    *,
    power_assumed: bool = False,
) -> GatewayEntity | None:
    """Project the primary state and the category settings into one descriptor."""
    primary = primary_state(
        rule.primary_platform,
        values,
        rule.consumed_features,
        category=category,
        power_assumed=power_assumed,
    )
    if primary is None:
        return None
    return GatewayEntity(
        platform=rule.primary_platform,
        unique_id=device_id,
        name=name,
        state=primary.state,
        attributes=primary.attributes,
        sber_category=category,
        device_class=rule.device_class,
        state_attribute_key=primary.state_key,
        options=rule.options,
        min_value=rule.min_value,
        max_value=rule.max_value,
    )


def _stereo_entities(device: object, name: str, pair: Pair | None) -> list[GatewayEntity]:
    if not pair or not pair.pair_id:
        return []
    prefix = f"stereo_{pair.pair_id}"
    online = reported_value(device, "online")
    return [
        GatewayEntity(
            "sensor",
            f"{prefix}_topology",
            name,
            pair.status,
            sber_category="sber_stereo_pair",
            entity_category="diagnostic",
        ),
        GatewayEntity(
            "binary_sensor",
            f"{prefix}_online",
            name,
            ("on" if online else "off") if isinstance(online, bool) else None,
            sber_category="sber_stereo_pair",
            entity_category="diagnostic",
            state_attribute_key="online",
        ),
    ]


def _extras(
    device: object, category: str, uid: str, name: str, values: Mapping[str, Any]
) -> Iterator[GatewayEntity]:
    for key, decoded in select_features(category, values):
        rule = FEATURES[key]
        assert rule.platform is not None
        label = f"{name} {key.replace('_', ' ').title()}"
        options = rule.options
        writable = _allows_command(device, category, key)
        enabled = rule.enabled_by_default
        if category == "sber_speaker" and key == "position":
            inline = next(
                (
                    get(a, "enum_values")
                    for a in get(device, "attributes") or ()
                    if get(a, "key") == key
                ),
                None,
            )
            options = tuple(get(inline, "values") or ("none", "left", "right"))
            enabled = writable
            yield GatewayEntity(
                "sensor",
                f"{uid}_stereo_channel",
                label,
                decoded,
                state_attribute_key=key,
                device_class="enum",
                options=options,
                sber_category=category,
                entity_category="diagnostic",
                icon=rule.icon,
            )
        profile = feature_profile(key, decoded, rule=rule, options=options, enabled=writable)
        # A button can still carry a legacy diagnostic value in the registry.
        state = profile.properties[0].value
        if rule.platform in ("binary_sensor", "switch"):
            state = "on" if state else "off"
        attr = rule.attribute
        yield GatewayEntity(
            rule.platform,
            f"{uid}_{key}",
            label,
            state,
            device_class=attr.device_class,
            unit_of_measurement=attr.unit_of_measurement,
            state_class=attr.state_class,
            entity_category=rule.entity_category or attr.entity_category,
            icon=rule.icon or attr.icon,
            state_attribute_key=key,
            sber_category=category,
            options=profile.properties[0].options or options,
            min_value=rule.min_value,
            max_value=rule.max_value,
            step=rule.step,
            event_types=rule.event_types,
            command_value=rule.command_value,
            enabled_by_default=enabled,
            suggested_display_precision=attr.suggested_display_precision,
        )


def map_device_to_entities(device: object, *, pair: Pair | None = None) -> list[GatewayEntity]:
    """Build the complete ordered entity list from a single Gateway device."""
    category = resolve_device_category(device)
    if not category:
        return []
    uid = get(device, "id") or ""
    raw_name = get(device, "name")
    name = (
        get(device, "display_name")
        or (raw_name if isinstance(raw_name, str) else get(raw_name, "name"))
        or uid
    )
    if category == "sber_stereo_pair":
        return _stereo_entities(device, name, pair)
    declared = {
        get(a, "key"): get(a, "type") for a in get(device, "attributes") or () if get(a, "key")
    }
    values, assumed = merge_readings(
        category, _readings(device, "reported_state"), _readings(device, "desired_state"), declared
    )
    entities = []
    rule = CATEGORIES.get(category)
    if rule and rule.consumed_features:
        primary = primary_entity(values, rule, uid, name, category, power_assumed=assumed)
        if primary is not None:
            entities.append(primary)
    entities.extend(_extras(device, category, uid, name, values))
    return entities
