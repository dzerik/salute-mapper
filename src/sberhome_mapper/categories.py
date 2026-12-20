"""Gateway categories, image aliases and Home Assistant platform names."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

CATEGORY_TO_HA_PLATFORMS: Final[dict[str, tuple[str, ...]]] = {
    # NB: содержимое проверяется compliance-тестом
    # tests/sbermap/spec/test_platform_table_compliance.py против реальных
    # реестров CATEGORY_SPECS + FEATURE_SPECS (SOLID/DRY-аудит нашёл дрейф).
    # При добавлении category-scoped FeatureSpec — обновить и эту таблицу.
    # Lights
    "light": ("light",),
    "led_strip": ("light", "number", "switch"),  # + sleep_timer, switch_led
    # Switches with measurement
    "socket": ("switch", "sensor"),  # + child_lock (тоже SWITCH)
    "relay": ("switch", "sensor"),
    # Sensors
    "sensor_temp": ("sensor", "select"),  # + sensitivity
    "sensor_water_leak": ("binary_sensor",),
    "sensor_door": ("binary_sensor", "select"),
    "sensor_pir": ("binary_sensor", "select"),
    "sensor_smoke": ("binary_sensor", "switch"),  # + alarm_mute
    "sensor_gas": ("binary_sensor", "switch", "select"),
    # Air quality sensor: co2/pm1/pm2.5/pm10/tvoc/hcho/temp/humidity as
    # SENSOR + temp_unit_view (celsius/fahrenheit) as SELECT.
    "sensor_air": ("sensor", "select"),
    # Covers
    "curtain": ("cover", "select"),  # + open_rate
    "window_blind": ("cover", "select", "number"),
    "gate": ("cover", "select"),
    "valve": ("cover",),
    # HVAC
    "hvac_ac": ("climate", "switch", "number", "select"),
    "hvac_heater": ("climate", "select"),
    "hvac_radiator": ("climate",),
    "hvac_boiler": ("climate", "select"),
    "hvac_underfloor_heating": ("climate", "select"),
    "hvac_fan": ("fan", "select"),  # + hvac_direction_set
    "hvac_air_purifier": ("fan", "switch", "binary_sensor"),
    "hvac_humidifier": (
        "humidifier",
        "sensor",
        "binary_sensor",
        "switch",  # hvac_night_mode / hvac_ionization
    ),
    # Appliances
    "kettle": ("switch", "number", "sensor", "binary_sensor"),
    "vacuum_cleaner": ("vacuum", "select", "switch"),  # + child_lock
    "tv": ("media_player",),
    # Misc
    "scenario_button": ("event",),
    "intercom": ("binary_sensor", "button"),
    "hub": ("binary_sensor",),
    # Sber-owned колонки/портал (SberBoom Home/Mini, SberPortal). Через
    # Gateway REST доступны только hub/diag-атрибуты — media-control
    # для своих колонок идёт через VPS и не наш scope. Здесь делаем
    # минимум: онлайн/Zigbee/Matter readiness + LED-индикатор как light.
    "sber_stereo_pair": ("sensor", "binary_sensor"),
    "sber_speaker": (
        "binary_sensor",
        "light",
        "select",
        "sensor",
    ),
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
    """Return имя HA-attribute для Sber-feature (если есть однозначный mapping)."""
    return FEATURE_TO_HA_ATTRIBUTE.get(feature)


# ---------------------------------------------------------------------------
# Sber image_set_type → category (substring match)
# ---------------------------------------------------------------------------
# Перенесено из `registry.IMAGE_TYPE_TO_CATEGORY` — single source of truth
# для определения категории по полю device.image_set_type.
IMAGE_TYPE_MAP: Final[dict[str, str]] = {
    # Lights — `dt_bulb` покрывает новый формат `dt_bulb_e27_m`, `dt_bulb_e14` и
    # т.п. (Sber 2025+ device type naming). `bulb` как fallback — для любых
    # будущих вариаций типа `smart_bulb`.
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
    # Air quality — паттерны наблюдаемые в Sber (cat_sensor_air_*/dt_sensor_air*).
    "cat_sensor_air": "sensor_air",
    "dt_sensor_air": "sensor_air",
    "sensor_air": "sensor_air",
    # Scenario — `cat_button` покрывает варианты `cat_button_m`/`_s`/`_l`,
    # используемые Сбером для виртуальных c2c-кнопок (Эмуляция присутствия,
    # триггер-кнопки сценариев из мобильного приложения).
    "scenario_button": "scenario_button",
    "button_scenario": "scenario_button",
    "cat_button": "scenario_button",
    # Covers — более специфичные paterns идут первыми, чтобы `dt_curtain`
    # матчился как `curtain`, а не потенциально как что-то ещё.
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
    # Sber-owned колонки: dt_boom_*, dt_portal_*, dt_box_*, dt_satellite_*.
    # Используется substring-match — покрывает варианты с цветовыми
    # суффиксами (`dt_boom_r2_dark_blue_s` и т.п.).
    "dt_boom": "sber_speaker",
    "dt_aura": "sber_speaker",
    "dt_portal": "sber_speaker",
    # `dt_sberbox` идёт перед `dt_box`: подстрока `dt_box` не матчит
    # `dt_sberbox_time_m`, поэтому без отдельной записи SberBox Time
    # проваливался в «неизвестное устройство» (issue #43).
    "dt_sberbox": "sber_speaker",
    "dt_box": "sber_speaker",
    "dt_satellite": "sber_speaker",
}


# ---------------------------------------------------------------------------
# Семантические keyword'ы категорий (token-fallback)
# ---------------------------------------------------------------------------
# Используется при miss'е phrase-substring как третий уровень fallback.
# Slug разбивается на токены по `_`, для каждого token-window (длинные
# первыми) ищется совпадение в обратном индексе `keyword → category`.
#
# Это автоматически покрывает новые префиксы Сбера (`cat_*`, `dt_*`,
# гипотетические `xyz_<тип>_v2`) без ручного обновления IMAGE_TYPE_MAP.
# Длинные phrase-keywords ("sensor_temp_humidity", "hvac_underfloor_heating")
# имеют приоритет над короткими — благодаря порядку перебора windows.
#
# Конфликты ключей запрещены: один keyword → одна категория. Проверяется
# на load (см. `_KEYWORD_TO_CATEGORY` ниже).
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
    """Обратный индекс `keyword → category` с проверкой конфликтов.

    Raises:
        ValueError: один keyword указан у двух разных категорий.
    """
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

# IMAGE_TYPE_MAP-паттерны, отсортированные по длине (длинные → детерминизм).
# Раньше порядок зависел от insertion order словаря — хрупко.
_SORTED_IMAGE_PATTERNS: Final[tuple[str, ...]] = tuple(
    sorted(IMAGE_TYPE_MAP, key=len, reverse=True)
)


def _token_fallback(image_set_type: str) -> str | None:
    """Token-window поиск по `CATEGORY_KEYWORDS`.

    Разбивает slug на токены по `_` и проверяет multi-token windows от
    длинных к коротким — даёт приоритет специфичным phrase-keywords
    (`sensor_temp_humidity`) над generic (`sensor`).

    Examples:
        >>> _token_fallback("cat_ledstrip_m")    # ledstrip → led_strip
        'led_strip'
        >>> _token_fallback("xyz_bulb_pro_2026") # bulb → light
        'light'
        >>> _token_fallback("brand_new_device")  # нет keyword
        None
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
    """Определить Sber-категорию устройства.

    Приоритет источников (от authoritative к heuristic):

    0. **`slug` из `full_categories[0].slug`** (если задан и известен) —
       стабильный машинный идентификатор от самого Sber. Используется,
       когда DeviceDto имеет заполненный `full_categories`. Это самый
       надёжный источник, не зависит от изменений именования
       `image_set_type` в новых прошивках.
    1. **Exact match** `image_set_type` ⇒ ``IMAGE_TYPE_MAP``.
    2. **Phrase substring** — pattern ⊂ image_set_type. Pattern'ы перебираются
       от длинных к коротким (детерминизм, не зависит от insertion order).
    3. **Token fallback** — slug разбивается на токены по `_`, multi-token
       windows ищутся в ``CATEGORY_KEYWORDS``. Автоматически покрывает
       новые префиксы Сбера (`cat_*`, `dt_*`, и т.п.).

    Args:
        image_set_type: значение поля `device.image_set_type` (например
            `cat_valve_l`). Может быть `None`.
        slug: значение `full_categories[0].slug` (например `valve`).
            Если совпадает с известной категорией из
            ``CATEGORY_TO_HA_PLATFORMS`` — возвращается напрямую.

    Returns:
        Категория из ``CATEGORY_TO_HA_PLATFORMS`` или ``None`` если неизвестно.
    """
    # Приоритет 0: явный slug из Sber API. Sber называет slug-и точно
    # так же, как ключи в CATEGORY_TO_HA_PLATFORMS, поэтому достаточно
    # проверить наличие в reference-map (защита от опечаток/новых
    # неизвестных категорий).
    #
    # Важно: SberBoom/SberPortal/SberBox приходят с `slug="default"`
    # (full_categories=[{"slug":"default", "name":"Разное"}]), а реальный
    # тип определяется только по `image_set_type` (`dt_boom_r2_*`).
    # Slug "default" нет в CATEGORY_TO_HA_PLATFORMS — попадаем в fallback
    # по image_set_type, который корректно классифицирует sber_speaker.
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
