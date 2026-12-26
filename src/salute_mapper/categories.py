"""Gateway categories, image aliases and Home Assistant platform names."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from .gateway_registry import CATEGORIES, FEATURES

# These platforms do not correspond to a single Gateway attribute. The indicator
# has its own API and pair connectivity is created only for a confirmed topology.
_ADDITIONAL: Final = {"sber_speaker": ("light",), "sber_stereo_pair": ("binary_sensor",)}

# Keep the historical tuple order where it differs from the registry. This is
# ordering only. Removing a feature must also remove its last platform.
_ORDER: Final = {
    "led_strip": ("number",),
    "kettle": ("number", "sensor"),
    "hvac_ac": ("switch", "number"),
    "hvac_humidifier": ("sensor", "binary_sensor"),
    "vacuum_cleaner": ("select",),
    "sber_speaker": ("light", "select"),
}


def _platforms(category: str) -> tuple[str, ...]:
    """Collect category-specific platforms, excluding universal diagnostics."""
    rule = CATEGORIES[category]
    extras = dict.fromkeys(
        spec.platform
        for spec in FEATURES.values()
        if spec.platform and spec.categories and category in spec.categories
    )
    extras.update(dict.fromkeys(_ADDITIONAL.get(category, ())))
    extras.pop(rule.primary_platform, None)
    first = (p for p in _ORDER.get(category, ()) if p in extras)
    return tuple(dict.fromkeys((rule.primary_platform, *first, *extras)))


CATEGORY_TO_HA_PLATFORMS: Final = {category: _platforms(category) for category in CATEGORIES}
HA_PLATFORM_TO_CATEGORIES: Final = {
    platform: frozenset(cat for cat, names in CATEGORY_TO_HA_PLATFORMS.items() if platform in names)
    for platform in dict.fromkeys(p for names in CATEGORY_TO_HA_PLATFORMS.values() for p in names)
}


FEATURE_TO_HA_ATTRIBUTE: Final[dict[str, str]] = {
    # Light
    "on_off": "state",
    "light_brightness": "brightness",
    "light_colour": "hs_color",
    "light_colour_temp": "color_temp",
    # Sensors
    "temperature": "temperature",
    "humidity": "humidity",
    "air_pressure": "pressure",
    "battery_percentage": "battery_level",
    # Cover
    "open_percentage": "current_position",
    # HVAC
    "hvac_temp_set": "temperature",
    "hvac_humidity_set": "humidity",
    "hvac_work_mode": "hvac_mode",
    "hvac_air_flow_power": "fan_mode",
    "hvac_air_flow_direction": "swing_mode",
    # TV
    "volume_int": "volume_level",
    "mute": "is_volume_muted",
    "source": "source",
    "channel_int": "media_channel",
    # Vacuum
    "vacuum_cleaner_status": "state",
}


def ha_attribute_for_feature(feature: str) -> str | None:
    """Return the HA attribute name for an unambiguous feature, otherwise None."""
    return FEATURE_TO_HA_ATTRIBUTE.get(feature)


# ---------------------------------------------------------------------------
# Sber image_set_type → category (substring match)
# ---------------------------------------------------------------------------
# Image aliases for devices without a recognized category slug.

IMAGE_TYPE_MAP: Final[dict[str, str]] = {
    # Keep both the dt_bulb prefix and a generic bulb fallback.
    "bulb_sber": "light",
    "dt_bulb": "light",
    "bulb": "light",
    "ledstrip_sber": "led_strip",
    "dt_ledstrip": "led_strip",
    "dt_led_strip": "led_strip",
    "led_strip": "led_strip",
    # Switches
    "dt_socket_sber": "socket",
    "dt_socket": "socket",
    "socket": "socket",
    "dt_relay": "relay",
    "relay": "relay",
    # Climate sensors
    "cat_sensor_temp_humidity": "sensor_temp",
    "dt_sensor_temp": "sensor_temp",
    "sensor_temp": "sensor_temp",
    # Binary sensors
    "dt_sensor_water_leak": "sensor_water_leak",
    "sensor_water_leak": "sensor_water_leak",
    "cat_sensor_door": "sensor_door",
    "dt_sensor_door": "sensor_door",
    "sensor_door": "sensor_door",
    "cat_sensor_motion": "sensor_pir",
    "dt_sensor_motion": "sensor_pir",
    "sensor_motion": "sensor_pir",
    "sensor_pir": "sensor_pir",
    "dt_sensor_smoke": "sensor_smoke",
    "sensor_smoke": "sensor_smoke",
    "dt_sensor_gas": "sensor_gas",
    "sensor_gas": "sensor_gas",
    # Air quality sensors.
    "cat_sensor_air": "sensor_air",
    "dt_sensor_air": "sensor_air",
    "sensor_air": "sensor_air",
    # Virtual buttons may be exposed as scenario triggers.
    "scenario_button": "scenario_button",
    "button_scenario": "scenario_button",
    "cat_button": "scenario_button",
    # Match specific cover patterns before generic aliases.
    "dt_curtain": "curtain",
    "curtain": "curtain",
    "dt_gate": "gate",
    "gate": "gate",
    "dt_window_blind": "window_blind",
    "window_blind": "window_blind",
    "dt_valve": "valve",
    "valve": "valve",
    # HVAC
    "hvac_ac": "hvac_ac",
    "hvac_heater": "hvac_heater",
    "hvac_radiator": "hvac_radiator",
    "hvac_boiler": "hvac_boiler",
    "hvac_underfloor": "hvac_underfloor_heating",
    "hvac_fan": "hvac_fan",
    "hvac_humidifier": "hvac_humidifier",
    "hvac_air_purifier": "hvac_air_purifier",
    # Appliances
    "kettle": "kettle",
    "vacuum_cleaner": "vacuum_cleaner",
    "tv": "tv",
    "hub": "hub",
    "intercom": "intercom",
    # Substring matching covers speaker color and size suffixes.
    "dt_boom": "sber_speaker",
    "dt_aura": "sber_speaker",
    "dt_portal": "sber_speaker",
    # Include display devices with a speaker profile.
    "dt_sberbox": "sber_speaker",
    "dt_box": "sber_speaker",
    "dt_satellite": "sber_speaker",
}


# ---------------------------------------------------------------------------
# Category keywords for the token fallback.
# ---------------------------------------------------------------------------
# A keyword belongs to one category. Longer phrases take priority.


#


#


CATEGORY_KEYWORDS: Final[dict[str, frozenset[str]]] = {
    "light": frozenset({"light", "bulb"}),
    "led_strip": frozenset({"ledstrip", "led_strip"}),
    "socket": frozenset({"socket"}),
    "relay": frozenset({"relay"}),
    "sensor_temp": frozenset({"sensor_temp", "sensor_temp_humidity"}),
    "sensor_water_leak": frozenset({"sensor_water_leak"}),
    "sensor_door": frozenset({"sensor_door"}),
    "sensor_pir": frozenset({"sensor_motion", "sensor_pir"}),
    "sensor_smoke": frozenset({"sensor_smoke"}),
    "sensor_gas": frozenset({"sensor_gas"}),
    "sensor_air": frozenset({"sensor_air"}),
    "scenario_button": frozenset({"scenario_button", "button_scenario"}),
    "curtain": frozenset({"curtain"}),
    "gate": frozenset({"gate"}),
    "window_blind": frozenset({"window_blind"}),
    "valve": frozenset({"valve"}),
    "hvac_ac": frozenset({"hvac_ac"}),
    "hvac_heater": frozenset({"hvac_heater"}),
    "hvac_radiator": frozenset({"hvac_radiator"}),
    "hvac_boiler": frozenset({"hvac_boiler"}),
    "hvac_underfloor_heating": frozenset({"hvac_underfloor", "hvac_underfloor_heating"}),
    "hvac_fan": frozenset({"hvac_fan"}),
    "hvac_humidifier": frozenset({"hvac_humidifier"}),
    "hvac_air_purifier": frozenset({"hvac_air_purifier"}),
    "kettle": frozenset({"kettle"}),
    "vacuum_cleaner": frozenset({"vacuum", "vacuum_cleaner"}),
    "tv": frozenset({"tv"}),
    "hub": frozenset({"hub"}),
    "intercom": frozenset({"intercom"}),
    "sber_speaker": frozenset({"boom", "portal", "satellite", "sberbox"}),
}


def _build_keyword_index(keywords: Mapping[str, frozenset[str]]) -> dict[str, str]:
    """Build a reverse lookup and reject keywords assigned to multiple categories."""
    idx: dict[str, str] = {}
    for cat, kws in keywords.items():
        for kw in kws:
            prev = idx.get(kw)
            if prev is not None and prev != cat:
                raise ValueError(
                    f"CATEGORY_KEYWORDS conflict: keyword {kw!r} → {prev!r} vs {cat!r}"
                )
            idx[kw] = cat
    return idx


_KEYWORD_TO_CATEGORY: Final[dict[str, str]] = _build_keyword_index(CATEGORY_KEYWORDS)

# Match the most specific image patterns first.

_SORTED_IMAGE_PATTERNS: Final[tuple[str, ...]] = tuple(
    sorted(IMAGE_TYPE_MAP, key=len, reverse=True)
)


def _token_fallback(image_set_type: str) -> str | None:
    """Match underscore-separated tokens from longest phrase to shortest.

    A specific keyword such as `sensor_temp_humidity` takes precedence over
    the generic `sensor`. Unknown keywords yield None.

    >>> _token_fallback("cat_ledstrip_m")
    'led_strip'
    >>> _token_fallback("xyz_bulb_pro_2026")
    'light'
    >>> _token_fallback("brand_new_device") is None
    True
    """
    tokens = image_set_type.split("_")
    n = len(tokens)
    for size in range(n, 0, -1):
        for i in range(n - size + 1):
            window = "_".join(tokens[i : i + size])
            cat = _KEYWORD_TO_CATEGORY.get(window)
            if cat is not None:
                return cat
    return None


def resolve_category(
    image_set_type: str | None,
    *,
    slug: str | None = None,
) -> str | None:
    """Resolve the device category or return None for an unknown profile.

    Prefer a recognized category slug. Otherwise try the exact image alias,
    then the longest matching substring, then a token sequence. A generic
    slug such as `default` still allows speaker identification by image.
    """
    # Only accept known slugs. Some speakers report a generic default slug.

    #

    if slug and slug != "sber_stereo_pair" and slug in CATEGORY_TO_HA_PLATFORMS:
        return slug

    if not image_set_type:
        return None
    if image_set_type in IMAGE_TYPE_MAP:
        return IMAGE_TYPE_MAP[image_set_type]
    for pattern in _SORTED_IMAGE_PATTERNS:
        if pattern in image_set_type:
            return IMAGE_TYPE_MAP[pattern]
    return _token_fallback(image_set_type)
