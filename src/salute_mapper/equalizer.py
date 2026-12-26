"""Plan a complete StarOS equalizer write from one consistent screen snapshot."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from math import isclose, isfinite
from typing import Any

from .staros import EQ_PRESET_MANUAL, StarosSettingEntity, equalizer_preset_bands

_CHANGED = "Equalizer settings changed"
_INVALID = "Invalid equalizer level"


@dataclass(frozen=True, slots=True)
class EqualizerWrite[T: StarosSettingEntity]:
    """Send payload once, then apply entities only on success."""

    group: str
    product: str
    serial: str
    payload: dict[str, Any]
    entities: tuple[T, ...]


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(_INVALID)
    return float(value)


def _level(band: StarosSettingEntity, value: object, *, restoring: bool = False) -> float:
    level = _number(value)
    low, high, step = band.min_value, band.max_value, band.step
    # Older speakers can omit bounds. A restore always needs a verified range and step.
    if restoring and None in (low, high, step):
        raise ValueError(_INVALID)
    if (low is not None and level < _number(low)) or (high is not None and level > _number(high)):
        raise ValueError(_INVALID)
    if step is not None:
        if _number(step) <= 0:
            raise ValueError(_INVALID)
        units = (level - (low or 0)) / step
        if not isfinite(units) or not isclose(units, round(units), rel_tol=0, abs_tol=1e-8):
            raise ValueError(_INVALID)
    return level


@dataclass(frozen=True, slots=True)
class _Group[T: StarosSettingEntity]:
    name: str
    toggle: T
    selector: T
    bands: tuple[T, ...]

    def plan(
        self,
        entities: Sequence[T],
        changed: T,
        value: object,
        restore: tuple[float, ...] | None = None,
    ) -> EqualizerWrite[T]:
        enabled = self.toggle.state == "on"
        preset = self.selector.state
        user = self.selector.eq_user_bands
        displayed = tuple(_number(b.state) for b in self.bands)
        if changed is self.toggle:
            if not isinstance(value, bool):
                raise ValueError("Invalid equalizer switch")
            enabled = value
        elif changed is self.selector:
            preset = str(value)
            if preset in (EQ_PRESET_MANUAL, "user"):
                preset = EQ_PRESET_MANUAL
                user = restore or user
                displayed = user or displayed
            else:
                table = self.selector.eq_presets
                curve = table.get(preset) if table else equalizer_preset_bands(preset)
                if curve is None and (table or preset not in self.selector.options):
                    raise ValueError("Unknown equalizer preset")
                # Some older screens supply only preset names or fewer than five bands.
                if curve is not None:
                    displayed = curve[: len(displayed)] + displayed[len(curve) :]
        else:
            displayed = tuple(
                _level(b, value) if b is changed else v
                for b, v in zip(self.bands, displayed, strict=True)
            )
            user = displayed
            preset = EQ_PRESET_MANUAL

        payload = {
            "enabled": enabled,
            "activePreset": "user" if preset == EQ_PRESET_MANUAL else preset,
            "user": [_number(v) for v in (user or displayed)],
        }

        def patch(ent: T) -> T:
            if ent.eq_group != self.name:
                return ent
            if ent is self.toggle:
                return replace(ent, state="on" if enabled else "off")
            if ent is self.selector:
                return replace(ent, state=preset, eq_user_bands=user)
            assert ent.eq_band_index is not None
            return replace(ent, state=_number(displayed[ent.eq_band_index]))

        return EqualizerWrite(
            self.name,
            self.selector.product,
            self.selector.serial,
            payload,
            tuple(patch(e) for e in entities),
        )


def _group[T: StarosSettingEntity](entities: Sequence[T], name: str) -> _Group[T]:
    rows = [e for e in entities if e.eq_group == name]
    toggles = [e for e in rows if e.eq_role == "enabled"]
    selectors = [e for e in rows if e.eq_role == "preset"]
    indexed = {
        e.eq_band_index: e for e in rows if e.eq_role == "band" and type(e.eq_band_index) is int
    }
    count = len(indexed)
    if (
        not name
        or not count
        or len(toggles) != 1
        or len(selectors) != 1
        or len(rows) != count + 2
        or set(indexed) != set(range(count))
        or len({(e.product, e.serial) for e in rows}) != 1
        or len({e.node_id for e in rows}) != len(rows)
        or any(e.node_type != "EQUALIZER" for e in rows)
    ):
        raise ValueError(_CHANGED)
    selector = selectors[0]
    if (selector.eq_user_bands is not None and len(selector.eq_user_bands) != count) or any(
        len(curve) != count for curve in (selector.eq_presets or {}).values()
    ):
        raise ValueError(_CHANGED)
    return _Group(name, toggles[0], selector, tuple(indexed[i] for i in range(count)))


def plan_equalizer_write[T: StarosSettingEntity](
    entities: Sequence[T], node_id: str, value: object
) -> EqualizerWrite[T]:
    """Change one control while retaining the other controls and the personal curve."""
    targets = [e for e in entities if e.node_id == node_id]
    if len(targets) != 1 or not targets[0].eq_group:
        raise ValueError(_CHANGED)
    group = _group(entities, targets[0].eq_group)
    return group.plan(entities, targets[0], value)


def plan_equalizer_restore[T: StarosSettingEntity](
    entities: Sequence[T],
    group: str,
    *,
    frequencies: Sequence[int | None],
    levels: Sequence[float],
    expected: Sequence[float],
) -> EqualizerWrite[T]:
    """Restore a reviewed curve only if band layout and personal levels still match."""
    current = _group(entities, group)
    bands = current.bands
    if (
        len(levels) != len(bands)
        or tuple(frequencies) != tuple(b.eq_frequency for b in bands)
        or tuple(expected) != (current.selector.eq_user_bands or tuple(b.state for b in bands))
    ):
        raise ValueError(_CHANGED)
    user = tuple(_level(b, v, restoring=True) for b, v in zip(bands, levels, strict=True))
    return current.plan(entities, current.selector, EQ_PRESET_MANUAL, user)
