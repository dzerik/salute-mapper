"""StarOS settings tree, value conversion and equalizer profiles."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol


class SettingOption(Protocol):
    @property
    def value(self) -> Any: ...

    @property
    def title(self) -> str | None: ...


class SettingNode(Protocol):
    @property
    def id(self) -> str | None: ...

    @property
    def type(self) -> str | None: ...

    @property
    def title(self) -> str | None: ...

    @property
    def disabled(self) -> bool | None: ...

    @property
    def current_value(self) -> Any: ...

    @property
    def options(self) -> Sequence[SettingOption]: ...

    @property
    def children(self) -> Sequence[SettingNode]: ...

    @property
    def minimum(self) -> float | None: ...

    @property
    def maximum(self) -> float | None: ...

    @property
    def step(self) -> float | None: ...

    @property
    def unit(self) -> str | None: ...

    @property
    def enabled(self) -> bool | None: ...

    @property
    def active_preset(self) -> str | None: ...

    @property
    def presets(self) -> list[str]: ...

    @property
    def preset_bands(self) -> dict[str, tuple[float, ...]]: ...

    @property
    def frequencies(self) -> list[int]: ...

    @property
    def min_max_step(self) -> list[float]: ...

    @property
    def user_bands(self) -> list[float]: ...


class SettingScreen(Protocol):
    @property
    def settings(self) -> Sequence[SettingNode]: ...


# Map wire node types to controls.

_TOGGLE_TYPES: frozenset[str] = frozenset({"TOGGLE", "UI_TOGGLE_SWITCHER"})

_SELECT_TYPES: frozenset[str] = frozenset({"RADIO_BUTTONS", "SELECT"})

_SLIDER_TYPES: frozenset[str] = frozenset({"SLIDER", "SLIDER_V2", "STARCAST_VOLUME"})
# Equalizer writes must include the complete group.

_EQUALIZER_TYPE = "EQUALIZER"
# Container nodes can have controllable descendants.
_DECOR_TYPES: frozenset[str] = frozenset(
    {
        "SECTION_HEADER",
        "HEADER_TEXT",
        "SETTINGS_SECTION_GROUP",
        "SETTINGS_GROUP",
        "CARD",
        "LANDING_CARD",
        "LANDING_CARD_V2",
        "START_WEBVIEW_CARD",
        "WEBSOCKET_STATE_CARD",
        "COPY",
        "OPEN_BETA_CARD",
    }
)

# Fallback step for sliders without a reported increment.
_DEFAULT_STEP = 1.0

# Label for manually adjusted bands.
EQ_PRESET_MANUAL = "Своя настройка"

# Use the exact preset names and gains recognized by the device application.
# Gains are in dB at 300, 500, 1400, 3900 and 6500 Hz respectively.


_BUILTIN_EQ_PRESETS: dict[str, tuple[float, ...]] = {
    "Ровный": (0.0, 0.0, 0.0, 0.0, 0.0),
    "Эмбиент": (0.0, -2.5, -2.5, -2.5, -1.0),
    "Басы": (3.5, 1.5, 0.0, 0.0, 0.0),
    "Голос": (-0.5, 1.0, 4.0, 2.5, -0.5),
}


# Some firmware omits a supported equalizer from its settings tree.


EQ_SUPPORTED_PRODUCT_PREFIXES: tuple[str, ...] = ("sberboom",)

# Speaker band frequencies in hertz.

_EQ_FREQUENCIES: tuple[int, ...] = (300, 500, 1400, 3900, 6500)
_EQ_MIN_MAX_STEP: tuple[float, float, float] = (-4.0, 4.0, 0.5)
_EQ_DEFAULT_BANDS: tuple[float, ...] = (0.0, 0.0, 0.0, 0.0, 0.0)


def product_supports_equalizer(product: str | None) -> bool:
    """Return whether the speaker supports an equalizer with a known layout."""
    p = (product or "").lower()
    return p.startswith(EQ_SUPPORTED_PRODUCT_PREFIXES)


class _SyntheticEqNode:
    """Provide the fields needed to describe an equalizer missing from a settings tree."""

    __slots__ = (
        "active_preset",
        "disabled",
        "enabled",
        "frequencies",
        "id",
        "min_max_step",
        "presets",
        "preset_bands",
        "title",
        "user_bands",
    )

    def __init__(self, enabled: bool, bands: list[float], active_preset: str | None) -> None:
        self.id = "equalizer"
        self.title = "Эквалайзер"
        self.disabled = None
        self.enabled = enabled
        self.presets: list[str] = []
        self.preset_bands: dict[str, tuple[float, ...]] = {}
        self.active_preset = active_preset
        self.frequencies = list(_EQ_FREQUENCIES)
        self.min_max_step = list(_EQ_MIN_MAX_STEP)
        self.user_bands = bands


def build_synthetic_equalizer(
    product: str,
    serial: str,
    *,
    enabled: bool = True,
    bands: list[float] | None = None,
    active_preset: str | None = "user",
) -> list[StarosSettingEntity]:
    """Describe the built-in equalizer for a supported speaker with no reported node.

    Carry forward the previous bands when supplied. The default response is flat.
    """
    node = _SyntheticEqNode(
        enabled=enabled,
        bands=list(bands) if bands is not None else list(_EQ_DEFAULT_BANDS),
        active_preset=active_preset,
    )
    return _make_equalizer(node, product, serial)


def builtin_equalizer_preset_names() -> tuple[str, ...]:
    """Return the display names of built-in equalizer presets."""
    return tuple(_BUILTIN_EQ_PRESETS)


def equalizer_preset_bands(name: str | None) -> tuple[float, ...] | None:
    """Return preset bands or None for manual settings and unknown presets."""
    if name is None:
        return None
    return _BUILTIN_EQ_PRESETS.get(name)


@dataclass(slots=True, frozen=True)
class StarosSettingEntity:
    """Describe a single control in a speaker settings screen.

    Use unique_id for the entity registry and node_id, node_type, product and
    serial to target writes. A switch has an on/off state. Select controls
    separate the wire values in options from their display titles. Numbers
    expose the bounds, step and unit supported by the device.

    Use eq_group to assemble one equalizer update from its enabled switch,
    preset selector and individual bands. The band index refers to the wire
    order, while eq_frequency gives the display frequency in hertz.
    """

    platform: str
    unique_id: str
    name: str
    node_id: str
    node_type: str
    product: str
    serial: str
    state: Any
    options: tuple[str, ...] = ()
    option_titles: dict[str, str] = field(default_factory=dict)
    min_value: float | None = None
    max_value: float | None = None
    step: float | None = None
    unit: str | None = None
    entity_category: str | None = None
    enabled_by_default: bool = True
    # Controls in an equalizer group share the same target node.

    eq_group: str | None = None
    eq_role: str | None = None
    eq_band_index: int | None = None
    eq_frequency: int | None = None  # Band frequency in Hz.
    # Only the preset selector stores the curves. A named preset must never
    # overwrite the personal profile that StarOS also requires on each write.
    eq_presets: dict[str, tuple[float, ...]] | None = None
    eq_user_bands: tuple[float, ...] | None = None


def map_settings_screen_to_entities(
    screen: SettingScreen, product: str, serial: str
) -> list[StarosSettingEntity]:
    """Collect controls from the screen and its descendants, including nested cards."""
    result: list[StarosSettingEntity] = []
    # An expanded card may repeat a node already seen on the root screen.

    seen_ids: set[str] = set()

    def _add(entity: StarosSettingEntity | None) -> None:
        if entity is not None and entity.node_id not in seen_ids:
            seen_ids.add(entity.node_id)
            result.append(entity)

    def walk(node: SettingNode, parent_title: str | None = None) -> None:
        # One equalizer node exposes multiple controls.
        if node.type == _EQUALIZER_TYPE:
            for ent in _make_equalizer(node, product, serial):
                _add(ent)
        else:
            _add(_node_to_entity(node, product, serial, fallback_title=parent_title))
        # Use the parent card title when a leaf has no title.

        child_title = node.title or parent_title
        for child in node.children:
            walk(child, child_title)

    for node in screen.settings:
        walk(node)
    return result


def build_staros_value(node_type: str, value: Any) -> Any:
    """Convert a setting to the wire type expected by its node.

    Use booleans for switches, strings for selectors and integers or floats
    for numbers. Preserve the input for unknown node types.
    """
    if node_type in _TOGGLE_TYPES:
        return bool(value)
    if node_type in _SELECT_TYPES:
        return str(value)
    if node_type in _SLIDER_TYPES:
        try:
            num = float(value)
        except (TypeError, ValueError):
            return value
        return int(num) if num.is_integer() else num
    return value


# --- Internal --------------------------------------------------------------
def _node_to_entity(
    node: SettingNode,
    product: str,
    serial: str,
    *,
    fallback_title: str | None = None,
) -> StarosSettingEntity | None:
    """Describe a controllable node or return None for a display-only node."""
    node_id = node.id
    node_type = node.type
    if not node_id or not node_type:
        return None

    unique_id = f"staros_{serial}_{node_id}"
    name = node.title or fallback_title or node_id
    enabled_by_default = node.disabled is not True

    common: dict[str, Any] = {
        "unique_id": unique_id,
        "name": name,
        "node_id": node_id,
        "node_type": node_type,
        "product": product,
        "serial": serial,
        "entity_category": "config",
        "enabled_by_default": enabled_by_default,
    }

    if node_type in _TOGGLE_TYPES:
        return StarosSettingEntity(
            platform="switch",
            state="on" if node.current_value else "off",
            **common,
        )
    if node_type in _SELECT_TYPES:
        return _make_select(node, common)
    # Some screens advertise a local-only volume slider with no cloud reading.
    if node_type == "STARCAST_VOLUME" and node.current_value is None:
        return None
    if node_type in _SLIDER_TYPES:
        return _make_number(node, common)
    if node_type in _DECOR_TYPES:
        return None

    # Infer unknown controls from their data shape.
    current = node.current_value
    if isinstance(current, bool) and not node.options:
        return StarosSettingEntity(
            platform="switch",
            state="on" if current else "off",
            **common,
        )
    if node.options:
        return _make_select(node, common)
    if node.minimum is not None or node.maximum is not None:
        return _make_number(node, common)
    return None


def _make_select(node: SettingNode, common: dict[str, Any]) -> StarosSettingEntity:
    options = tuple(str(o.value) for o in node.options)
    option_titles = {str(o.value): o.title for o in node.options if o.title is not None}
    current = node.current_value
    state = str(current) if current is not None else None
    return StarosSettingEntity(
        platform="select",
        state=state,
        options=options,
        option_titles=option_titles,
        **common,
    )


def _make_number(node: SettingNode, common: dict[str, Any]) -> StarosSettingEntity:
    minimum = node.minimum
    maximum = node.maximum
    step = node.step
    # Sliders may supply missing boundaries via minMaxStep.

    mms = node.min_max_step
    if minimum is None and len(mms) >= 1:
        minimum = mms[0]
    if maximum is None and len(mms) >= 2:
        maximum = mms[1]
    if step is None and len(mms) >= 3:
        step = mms[2]
    return StarosSettingEntity(
        platform="number",
        state=node.current_value,
        min_value=minimum,
        max_value=maximum,
        step=step if step is not None else _DEFAULT_STEP,
        unit=node.unit,
        **common,
    )


def _match_preset(active_preset: str | None, bands: list[float], options: list[str]) -> str:
    """Prefer a valid active preset, then matching bands, then the manual label."""
    if active_preset and active_preset in options and active_preset != "user":
        return active_preset
    band_tuple = tuple(round(b, 2) for b in bands)
    for name in options:
        preset = equalizer_preset_bands(name)
        if preset is not None and tuple(round(b, 2) for b in preset) == band_tuple:
            return name
    return EQ_PRESET_MANUAL


def _make_equalizer(
    node: SettingNode | _SyntheticEqNode, product: str, serial: str
) -> list[StarosSettingEntity]:
    """Group the enable switch, preset selector and band controls for a single write."""
    eqid = node.id
    if not eqid:
        return []
    if product.lower() == "stereopair" and (
        not node.user_bands
        or not node.preset_bands
        or any(len(levels) != len(node.user_bands) for levels in node.preset_bands.values())
    ):
        # An incomplete pair screen is unsafe to write: the API replaces all bands.
        return []
    title = node.title or "Эквалайзер"
    base: dict[str, Any] = {
        "node_type": _EQUALIZER_TYPE,
        "product": product,
        "serial": serial,
        "entity_category": "config",
        "enabled_by_default": node.disabled is not True,
        "eq_group": eqid,
    }
    ents: list[StarosSettingEntity] = [
        StarosSettingEntity(
            platform="switch",
            unique_id=f"staros_{serial}_{eqid}_enabled",
            name=title,
            node_id=f"{eqid}__enabled",
            state="on" if node.enabled else "off",
            eq_role="enabled",
            **base,
        )
    ]
    # The server's preset table is authoritative. Older screens contain names only.
    preset_names = [name for name in node.presets if name != "user" or not node.preset_bands]
    if not node.preset_bands:
        for name in builtin_equalizer_preset_names():
            if name not in preset_names:
                preset_names.append(name)
    if EQ_PRESET_MANUAL not in preset_names:
        preset_names.append(EQ_PRESET_MANUAL)
    if node.preset_bands and node.active_preset == "user":
        current_preset = EQ_PRESET_MANUAL
    else:
        current_preset = _match_preset(node.active_preset, node.user_bands, preset_names)
    displayed = node.preset_bands.get(current_preset, tuple(node.user_bands))
    ents.append(
        StarosSettingEntity(
            platform="select",
            unique_id=f"staros_{serial}_{eqid}_preset",
            name=f"{title} — пресет",
            node_id=f"{eqid}__preset",
            state=current_preset,
            options=tuple(preset_names),
            eq_role="preset",
            eq_presets=node.preset_bands or None,
            # A personal curve is independent of whether the firmware sends
            # a table of preset levels or just a list of their names.
            eq_user_bands=tuple(node.user_bands)
            if node.user_bands and not isinstance(node, _SyntheticEqNode)
            else None,
            **base,
        )
    )
    mms = node.min_max_step
    mn = mms[0] if len(mms) >= 1 else None
    mx = mms[1] if len(mms) >= 2 else None
    st = mms[2] if len(mms) >= 3 else _DEFAULT_STEP
    for i, band in enumerate(displayed):
        freq = node.frequencies[i] if i < len(node.frequencies) else None
        band_name = f"{title} {freq} Гц" if freq is not None else f"{title} полоса {i + 1}"
        ents.append(
            StarosSettingEntity(
                platform="number",
                unique_id=f"staros_{serial}_{eqid}_band_{i}",
                name=band_name,
                node_id=f"{eqid}__band_{i}",
                state=band,
                min_value=mn,
                max_value=mx,
                step=st,
                eq_role="band",
                eq_band_index=i,
                eq_frequency=freq,
                **base,
            )
        )
    return ents


__all__ = [
    "SettingNode",
    "SettingOption",
    "SettingScreen",
    "EQ_PRESET_MANUAL",
    "StarosSettingEntity",
    "build_staros_value",
    "build_synthetic_equalizer",
    "builtin_equalizer_preset_names",
    "equalizer_preset_bands",
    "map_settings_screen_to_entities",
    "product_supports_equalizer",
]
