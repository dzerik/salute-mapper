"""Gateway attribute and entity definitions, including StarOS and legacy aliases.

The API codec can differ from an entity's display codec. Keep those differences
explicit (e.g. cur_power and cur_voltage) to preserve existing installations.
"""

from __future__ import annotations

from dataclasses import dataclass

from .gateway_openings import CoverConfig as CoverConfig
from .gateway_openings import cover_config_for as cover_config_for
from .gateway_values import (
    CURRENT_SCALE,
    BoolCodec,
    EnumBoolCodec,
    EnumCodec,
    FloatCodec,
    IntegerCodec,
    IntegerScaleCodec,
    TemperatureCodec,
    VolumeCodec,
)

type Codec = (
    BoolCodec
    | EnumBoolCodec
    | EnumCodec
    | FloatCodec
    | IntegerCodec
    | IntegerScaleCodec
    | TemperatureCodec
    | VolumeCodec
)


@dataclass(frozen=True, slots=True)
class AttributeRule:
    """Conversion strategy and optional HA measurement metadata."""

    codec: Codec
    device_class: str | None = None
    unit_of_measurement: str | None = None
    state_class: str | None = None
    entity_category: str | None = None
    suggested_display_precision: int | None = None
    icon: str | None = None


@dataclass(frozen=True, slots=True)
class FeatureRule:
    """An additional HA entity, or a feature consumed by the primary entity."""

    platform: str | None
    attribute: AttributeRule
    entity_category: str | None = None
    icon: str | None = None
    min_value: float | None = None
    max_value: float | None = None
    step: float | None = None
    options: tuple[str, ...] | None = None
    event_types: tuple[str, ...] | None = None
    command_value: str | None = None
    enabled_by_default: bool = True
    categories: frozenset[str] | None = None


@dataclass(frozen=True, slots=True)
class CategoryRule[P: str = str]:
    """Settings for a primary entity, independent of HA class imports."""

    primary_platform: P
    consumed_features: frozenset[str] = frozenset()
    device_class: str | None = None
    attribute_keys: tuple[str, ...] = ()
    options: tuple[str, ...] | None = None
    min_value: float | None = None
    max_value: float | None = None


def applies(categories: frozenset[str] | None, category: str) -> bool:
    """Return whether a feature is visible on the given category."""
    return categories is None or category in categories


ATTRIBUTES: dict[str, AttributeRule] = {
    "temperature": AttributeRule(
        TemperatureCodec(),
        unit_of_measurement="°C",
        device_class="temperature",
        state_class="measurement",
        suggested_display_precision=1,
    ),
    "humidity": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="%",
        device_class="humidity",
        state_class="measurement",
        suggested_display_precision=0,
    ),
    "air_pressure": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="hPa",
        device_class="atmospheric_pressure",
        state_class="measurement",
        suggested_display_precision=0,
    ),
    "co2": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="ppm",
        device_class="carbon_dioxide",
        state_class="measurement",
        suggested_display_precision=0,
    ),
    "pm1_0": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="μg/m³",
        device_class="pm1",
        state_class="measurement",
        suggested_display_precision=0,
    ),
    "pm2_5": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="μg/m³",
        device_class="pm25",
        state_class="measurement",
        suggested_display_precision=0,
    ),
    "pm10": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="μg/m³",
        device_class="pm10",
        state_class="measurement",
        suggested_display_precision=0,
    ),
    "tvoc_float": AttributeRule(
        FloatCodec(),
        unit_of_measurement="mg/m³",
        device_class="volatile_organic_compounds",
        state_class="measurement",
        suggested_display_precision=2,
    ),
    "hcho_float": AttributeRule(
        FloatCodec(),
        unit_of_measurement="mg/m³",
        state_class="measurement",
        suggested_display_precision=3,
    ),
    "cur_voltage": AttributeRule(
        FloatCodec(),
        unit_of_measurement="V",
        device_class="voltage",
        state_class="measurement",
        suggested_display_precision=1,
    ),
    "cur_current": AttributeRule(
        IntegerScaleCodec(scale=CURRENT_SCALE),
        unit_of_measurement="A",
        device_class="current",
        state_class="measurement",
        suggested_display_precision=3,
    ),
    "cur_power": AttributeRule(
        FloatCodec(),
        unit_of_measurement="W",
        device_class="power",
        state_class="measurement",
        suggested_display_precision=1,
    ),
    "kitchen_water_temperature": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="°C",
        device_class="temperature",
        state_class="measurement",
        suggested_display_precision=0,
    ),
    "kitchen_water_temperature_set": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="°C",
        state_class="measurement",
        suggested_display_precision=0,
    ),
    "kitchen_water_level": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="%",
        state_class="measurement",
        suggested_display_precision=0,
    ),
    "kitchen_water_low_level": AttributeRule(
        BoolCodec(), device_class="problem", icon="mdi:water-alert"
    ),
    "hvac_temp_set": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="°C",
        state_class="measurement",
        suggested_display_precision=0,
    ),
    "hvac_humidity_set": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="%",
        state_class="measurement",
        suggested_display_precision=0,
    ),
    "hvac_water_level": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="%",
        state_class="measurement",
        suggested_display_precision=0,
        icon="mdi:water-percent",
    ),
    "hvac_water_percentage": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="%",
        state_class="measurement",
        suggested_display_precision=0,
        icon="mdi:water",
    ),
    "hvac_water_low_level": AttributeRule(
        BoolCodec(), device_class="problem", icon="mdi:water-alert"
    ),
    "hvac_replace_filter": AttributeRule(
        BoolCodec(), device_class="problem", entity_category="diagnostic", icon="mdi:air-filter"
    ),
    "hvac_replace_ionizator": AttributeRule(
        BoolCodec(), device_class="problem", entity_category="diagnostic", icon="mdi:flash"
    ),
    "hvac_work_mode": AttributeRule(EnumCodec()),
    "hvac_air_flow_power": AttributeRule(EnumCodec()),
    "hvac_air_flow_direction": AttributeRule(EnumCodec(), icon="mdi:air-filter"),
    "hvac_thermostat_mode": AttributeRule(EnumCodec(), icon="mdi:thermostat"),
    "hvac_heating_rate": AttributeRule(
        EnumCodec(), entity_category="config", icon="mdi:speedometer"
    ),
    "hvac_direction_set": AttributeRule(EnumCodec(), icon="mdi:arrow-decision"),
    "hvac_night_mode": AttributeRule(
        BoolCodec(), entity_category="config", icon="mdi:weather-night"
    ),
    "hvac_ionization": AttributeRule(BoolCodec(), entity_category="config", icon="mdi:flash"),
    "hvac_aromatization": AttributeRule(BoolCodec(), entity_category="config", icon="mdi:scent"),
    "hvac_decontaminate": AttributeRule(
        BoolCodec(), entity_category="config", icon="mdi:shield-sun"
    ),
    "light_mode": AttributeRule(EnumCodec()),
    "open_set": AttributeRule(IntegerCodec(), unit_of_measurement="%", state_class="measurement"),
    "open_percentage": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="%",
        state_class="measurement",
        suggested_display_precision=0,
    ),
    "open_state": AttributeRule(EnumCodec()),
    "open_rate": AttributeRule(EnumCodec(), entity_category="config", icon="mdi:speedometer"),
    "light_transmission_percentage": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="%",
        state_class="measurement",
        suggested_display_precision=0,
        icon="mdi:weather-sunny",
    ),
    "water_leak_state": AttributeRule(BoolCodec(), device_class="moisture"),
    "doorcontact_state": AttributeRule(BoolCodec(), device_class="door"),
    "motion_state": AttributeRule(BoolCodec(), device_class="motion"),
    "smoke_state": AttributeRule(BoolCodec(), device_class="smoke"),
    "gas_leak_state": AttributeRule(BoolCodec(), device_class="gas"),
    "tamper_alarm": AttributeRule(BoolCodec(), device_class="tamper", entity_category="diagnostic"),
    "alarm_mute": AttributeRule(BoolCodec(), icon="mdi:bell-off"),
    "sensor_sensitive": AttributeRule(EnumCodec(), entity_category="config"),
    "temp_unit_view": AttributeRule(EnumCodec(), entity_category="config"),
    "battery_percentage": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="%",
        device_class="battery",
        state_class="measurement",
        entity_category="diagnostic",
    ),
    "signal_strength": AttributeRule(EnumCodec(), entity_category="diagnostic"),
    "signal_strength_dbm": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="dBm",
        device_class="signal_strength",
        state_class="measurement",
        entity_category="diagnostic",
    ),
    "battery_low_power": AttributeRule(
        BoolCodec(), device_class="battery", entity_category="diagnostic"
    ),
    "online": AttributeRule(BoolCodec(), device_class="connectivity"),
    "on_off": AttributeRule(BoolCodec()),
    "child_lock": AttributeRule(BoolCodec(), entity_category="config", icon="mdi:lock"),
    "volume_int": AttributeRule(VolumeCodec()),
    "mute": AttributeRule(BoolCodec()),
    "source": AttributeRule(EnumCodec()),
    "channel_int": AttributeRule(IntegerCodec(), state_class="measurement"),
    "direction": AttributeRule(EnumCodec()),
    "custom_key": AttributeRule(EnumCodec()),
    "vacuum_cleaner_status": AttributeRule(EnumCodec()),
    "vacuum_cleaner_program": AttributeRule(EnumCodec(), icon="mdi:robot-vacuum"),
    "vacuum_cleaner_cleaning_type": AttributeRule(EnumCodec(), icon="mdi:broom"),
    "vacuum_cleaner_command": AttributeRule(EnumCodec()),
    "incoming_call": AttributeRule(BoolCodec(), device_class="occupancy", icon="mdi:phone-ring"),
    "unlock": AttributeRule(BoolCodec(), icon="mdi:door-open"),
    "reject_call": AttributeRule(BoolCodec(), icon="mdi:phone-hangup"),
    "button_event": AttributeRule(EnumCodec()),
    "button_1_event": AttributeRule(EnumCodec()),
    "button_2_event": AttributeRule(EnumCodec()),
    "button_3_event": AttributeRule(EnumCodec()),
    "button_4_event": AttributeRule(EnumCodec()),
    "button_5_event": AttributeRule(EnumCodec()),
    "button_6_event": AttributeRule(EnumCodec()),
    "button_7_event": AttributeRule(EnumCodec()),
    "button_8_event": AttributeRule(EnumCodec()),
    "button_9_event": AttributeRule(EnumCodec()),
    "button_10_event": AttributeRule(EnumCodec()),
    "button_left_event": AttributeRule(EnumCodec()),
    "button_right_event": AttributeRule(EnumCodec()),
    "button_top_left_event": AttributeRule(EnumCodec()),
    "button_top_right_event": AttributeRule(EnumCodec()),
    "button_bottom_left_event": AttributeRule(EnumCodec()),
    "button_bottom_right_event": AttributeRule(EnumCodec()),
    "sleep_timer": AttributeRule(
        IntegerCodec(),
        unit_of_measurement="min",
        state_class="measurement",
        entity_category="config",
        icon="mdi:timer",
    ),
}

FEATURES: dict[str, FeatureRule] = {
    "on_off": FeatureRule(None, ATTRIBUTES["on_off"]),
    "online": FeatureRule("binary_sensor", ATTRIBUTES["online"], entity_category="diagnostic"),
    "zigbee_ready": FeatureRule(
        "binary_sensor",
        AttributeRule(BoolCodec()),
        entity_category="diagnostic",
        icon="mdi:zigbee",
        categories=frozenset({"hub", "sber_speaker"}),
    ),
    "gamepad": FeatureRule(
        "binary_sensor",
        AttributeRule(BoolCodec(), device_class="connectivity"),
        entity_category="diagnostic",
        icon="mdi:gamepad-variant",
        categories=frozenset({"sber_speaker"}),
    ),
    "staros_assistant_sounds_enabled": FeatureRule(
        "binary_sensor",
        AttributeRule(BoolCodec()),
        entity_category="diagnostic",
        icon="mdi:volume-high",
        categories=frozenset({"sber_speaker"}),
    ),
    "staros_age_mode": FeatureRule(
        "sensor",
        AttributeRule(EnumCodec()),
        entity_category="diagnostic",
        icon="mdi:account-child",
        categories=frozenset({"sber_speaker"}),
    ),
    "matter_ready": FeatureRule(
        "binary_sensor",
        AttributeRule(BoolCodec()),
        entity_category="diagnostic",
        icon="mdi:matter",
        categories=frozenset({"hub", "sber_speaker"}),
    ),
    "staros_has_hub": FeatureRule(
        "binary_sensor",
        AttributeRule(BoolCodec()),
        entity_category="diagnostic",
        icon="mdi:hubspot",
        categories=frozenset({"sber_speaker"}),
    ),
    "sub_pairing": FeatureRule(
        "binary_sensor",
        AttributeRule(BoolCodec()),
        entity_category="diagnostic",
        icon="mdi:link-variant",
        categories=frozenset({"hub", "sber_speaker"}),
    ),
    "detector": FeatureRule(
        "binary_sensor",
        AttributeRule(BoolCodec()),
        entity_category="diagnostic",
        icon="mdi:radar",
        categories=frozenset({"sber_speaker"}),
    ),
    "position": FeatureRule(
        "select",
        AttributeRule(EnumCodec()),
        entity_category="diagnostic",
        icon="mdi:speaker-multiple",
        categories=frozenset({"sber_speaker"}),
    ),
    "motion_sensor": FeatureRule(
        "binary_sensor",
        AttributeRule(EnumBoolCodec(on_values=frozenset({"any_motion"})), device_class="occupancy"),
        icon="mdi:motion-sensor",
        categories=frozenset({"sber_speaker"}),
    ),
    "motion_sensor_enabled": FeatureRule(
        "binary_sensor",
        AttributeRule(BoolCodec()),
        entity_category="diagnostic",
        icon="mdi:motion-sensor",
        categories=frozenset({"sber_speaker"}),
    ),
    "call_status": FeatureRule(
        "sensor",
        AttributeRule(EnumCodec()),
        entity_category="diagnostic",
        icon="mdi:phone-in-talk",
        categories=frozenset({"sber_speaker"}),
    ),
    "battery_percentage": FeatureRule(
        "sensor", ATTRIBUTES["battery_percentage"], entity_category="diagnostic"
    ),
    "signal_strength": FeatureRule(
        "sensor", ATTRIBUTES["signal_strength"], entity_category="diagnostic"
    ),
    "signal_strength_dbm": FeatureRule(
        "sensor", ATTRIBUTES["signal_strength_dbm"], entity_category="diagnostic"
    ),
    "battery_low_power": FeatureRule(
        "binary_sensor",
        AttributeRule(BoolCodec(), device_class="battery"),
        entity_category="diagnostic",
    ),
    "temperature": FeatureRule("sensor", ATTRIBUTES["temperature"]),
    "humidity": FeatureRule(
        "sensor",
        AttributeRule(
            IntegerCodec(),
            unit_of_measurement="%",
            device_class="humidity",
            state_class="measurement",
        ),
    ),
    "air_pressure": FeatureRule(
        "sensor",
        AttributeRule(
            IntegerCodec(),
            unit_of_measurement="hPa",
            device_class="atmospheric_pressure",
            state_class="measurement",
        ),
    ),
    "co2": FeatureRule(
        "sensor",
        AttributeRule(
            IntegerCodec(),
            unit_of_measurement="ppm",
            device_class="carbon_dioxide",
            state_class="measurement",
        ),
    ),
    "pm1_0": FeatureRule(
        "sensor",
        AttributeRule(
            IntegerCodec(),
            unit_of_measurement="μg/m³",
            device_class="pm1",
            state_class="measurement",
        ),
    ),
    "pm2_5": FeatureRule(
        "sensor",
        AttributeRule(
            IntegerCodec(),
            unit_of_measurement="μg/m³",
            device_class="pm25",
            state_class="measurement",
        ),
    ),
    "pm10": FeatureRule(
        "sensor",
        AttributeRule(
            IntegerCodec(),
            unit_of_measurement="μg/m³",
            device_class="pm10",
            state_class="measurement",
        ),
    ),
    "tvoc_float": FeatureRule("sensor", ATTRIBUTES["tvoc_float"]),
    "hcho_float": FeatureRule("sensor", ATTRIBUTES["hcho_float"]),
    "water_leak_state": FeatureRule("binary_sensor", ATTRIBUTES["water_leak_state"]),
    "doorcontact_state": FeatureRule("binary_sensor", ATTRIBUTES["doorcontact_state"]),
    "motion_state": FeatureRule("binary_sensor", ATTRIBUTES["motion_state"]),
    "pir": FeatureRule("binary_sensor", AttributeRule(BoolCodec(), device_class="motion")),
    "smoke_state": FeatureRule("binary_sensor", ATTRIBUTES["smoke_state"]),
    "gas_leak_state": FeatureRule("binary_sensor", ATTRIBUTES["gas_leak_state"]),
    "tamper_alarm": FeatureRule(
        "binary_sensor",
        AttributeRule(BoolCodec(), device_class="tamper"),
        entity_category="diagnostic",
        categories=frozenset({"sensor_door"}),
    ),
    "incoming_call": FeatureRule(
        "binary_sensor",
        AttributeRule(BoolCodec(), device_class="occupancy"),
        icon="mdi:phone-ring",
        categories=frozenset({"intercom"}),
    ),
    "cur_voltage": FeatureRule(
        "sensor",
        AttributeRule(
            IntegerCodec(),
            unit_of_measurement="V",
            device_class="voltage",
            state_class="measurement",
        ),
        categories=frozenset({"relay", "socket"}),
    ),
    "voltage": FeatureRule(
        "sensor",
        AttributeRule(
            IntegerCodec(),
            unit_of_measurement="V",
            device_class="voltage",
            state_class="measurement",
        ),
        categories=frozenset({"relay", "socket"}),
    ),
    "cur_current": FeatureRule(
        "sensor", ATTRIBUTES["cur_current"], categories=frozenset({"relay", "socket"})
    ),
    "current": FeatureRule(
        "sensor",
        ATTRIBUTES["cur_current"],
        categories=frozenset({"relay", "socket"}),
    ),
    "cur_power": FeatureRule(
        "sensor",
        AttributeRule(
            IntegerCodec(), unit_of_measurement="W", device_class="power", state_class="measurement"
        ),
        categories=frozenset({"relay", "socket"}),
    ),
    "power": FeatureRule(
        "sensor",
        AttributeRule(
            IntegerCodec(), unit_of_measurement="W", device_class="power", state_class="measurement"
        ),
        categories=frozenset({"relay", "socket"}),
    ),
    "child_lock": FeatureRule(
        "switch",
        AttributeRule(BoolCodec()),
        entity_category="config",
        icon="mdi:lock",
        categories=frozenset({"kettle", "socket", "vacuum_cleaner"}),
    ),
    "alarm_mute": FeatureRule(
        "switch",
        AttributeRule(BoolCodec()),
        entity_category="config",
        icon="mdi:bell-off",
        categories=frozenset({"sensor_gas", "sensor_smoke"}),
    ),
    "hvac_night_mode": FeatureRule(
        "switch",
        AttributeRule(BoolCodec()),
        entity_category="config",
        icon="mdi:weather-night",
        categories=frozenset({"hvac_ac", "hvac_air_purifier", "hvac_humidifier"}),
    ),
    "hvac_ionization": FeatureRule(
        "switch",
        AttributeRule(BoolCodec()),
        entity_category="config",
        icon="mdi:flash",
        categories=frozenset({"hvac_ac", "hvac_air_purifier", "hvac_humidifier"}),
    ),
    "hvac_aromatization": FeatureRule(
        "switch",
        AttributeRule(BoolCodec()),
        entity_category="config",
        icon="mdi:scent",
        categories=frozenset({"hvac_air_purifier"}),
    ),
    "hvac_decontaminate": FeatureRule(
        "switch",
        AttributeRule(BoolCodec()),
        entity_category="config",
        icon="mdi:shield-sun",
        categories=frozenset({"hvac_air_purifier"}),
    ),
    "switch_led": FeatureRule(
        "switch",
        AttributeRule(BoolCodec()),
        entity_category="config",
        icon="mdi:power",
        categories=frozenset({"led_strip"}),
    ),
    "kitchen_water_low_level": FeatureRule(
        "binary_sensor",
        AttributeRule(BoolCodec(), device_class="problem"),
        icon="mdi:water-alert",
        categories=frozenset({"kettle"}),
    ),
    "hvac_water_low_level": FeatureRule(
        "binary_sensor",
        AttributeRule(BoolCodec(), device_class="problem"),
        icon="mdi:water-alert",
        categories=frozenset({"hvac_humidifier"}),
    ),
    "hvac_replace_filter": FeatureRule(
        "binary_sensor",
        AttributeRule(BoolCodec(), device_class="problem"),
        entity_category="diagnostic",
        icon="mdi:air-filter",
        categories=frozenset({"hvac_air_purifier", "hvac_humidifier"}),
    ),
    "hvac_replace_ionizator": FeatureRule(
        "binary_sensor",
        AttributeRule(BoolCodec(), device_class="problem"),
        entity_category="diagnostic",
        icon="mdi:flash",
        categories=frozenset({"hvac_air_purifier", "hvac_humidifier"}),
    ),
    "open_rate": FeatureRule(
        "select",
        AttributeRule(EnumCodec()),
        entity_category="config",
        icon="mdi:speedometer",
        options=("auto", "low", "high"),
        categories=frozenset({"curtain", "gate", "window_blind"}),
    ),
    "hvac_air_flow_direction": FeatureRule(
        "select",
        AttributeRule(EnumCodec()),
        icon="mdi:air-filter",
        options=("auto", "top", "middle", "bottom"),
        categories=frozenset({"hvac_ac"}),
    ),
    "sensor_sensitive": FeatureRule(
        "select",
        AttributeRule(EnumCodec()),
        entity_category="config",
        options=("auto", "high"),
        categories=frozenset({"sensor_door", "sensor_gas", "sensor_pir", "sensor_temp"}),
    ),
    "temp_unit_view": FeatureRule(
        "select",
        AttributeRule(EnumCodec()),
        entity_category="config",
        options=("celsius", "fahrenheit"),
        categories=frozenset({"sensor_air", "sensor_temp"}),
    ),
    "vacuum_cleaner_program": FeatureRule(
        "select",
        AttributeRule(EnumCodec()),
        icon="mdi:robot-vacuum",
        options=("perimeter", "spot", "smart"),
        categories=frozenset({"vacuum_cleaner"}),
    ),
    "vacuum_cleaner_cleaning_type": FeatureRule(
        "select",
        AttributeRule(EnumCodec()),
        icon="mdi:broom",
        options=("dry", "wet", "mixed"),
        categories=frozenset({"vacuum_cleaner"}),
    ),
    "hvac_thermostat_mode": FeatureRule(
        "select",
        AttributeRule(EnumCodec()),
        icon="mdi:thermostat",
        options=("auto", "eco", "comfort", "boost"),
        categories=frozenset({"hvac_boiler", "hvac_heater", "hvac_underfloor_heating"}),
    ),
    "hvac_heating_rate": FeatureRule(
        "select",
        AttributeRule(EnumCodec()),
        entity_category="config",
        icon="mdi:speedometer",
        options=("slow", "medium", "fast"),
        categories=frozenset({"hvac_boiler", "hvac_underfloor_heating"}),
    ),
    "hvac_direction_set": FeatureRule(
        "select",
        AttributeRule(EnumCodec()),
        icon="mdi:arrow-decision",
        options=("auto", "top", "middle", "bottom", "swing"),
        categories=frozenset({"hvac_fan"}),
    ),
    "kitchen_water_temperature_set": FeatureRule(
        "number",
        AttributeRule(IntegerCodec(), unit_of_measurement="°C", state_class="measurement"),
        icon="mdi:thermometer",
        min_value=60,
        max_value=100,
        step=10,
        categories=frozenset({"kettle"}),
    ),
    "sleep_timer": FeatureRule(
        "number",
        AttributeRule(IntegerCodec(), unit_of_measurement="min", state_class="measurement"),
        entity_category="config",
        icon="mdi:timer",
        min_value=0,
        max_value=720,
        step=1,
        categories=frozenset({"led_strip"}),
    ),
    "hvac_humidity_set": FeatureRule(
        "number",
        AttributeRule(IntegerCodec(), unit_of_measurement="%", state_class="measurement"),
        icon="mdi:water-percent",
        min_value=30,
        max_value=80,
        step=5,
        categories=frozenset({"hvac_ac"}),
    ),
    "light_transmission_percentage": FeatureRule(
        "number",
        AttributeRule(IntegerCodec(), unit_of_measurement="%", state_class="measurement"),
        icon="mdi:weather-sunny",
        min_value=0,
        max_value=100,
        step=1,
        categories=frozenset({"window_blind"}),
    ),
    "kitchen_water_temperature": FeatureRule(
        "sensor", ATTRIBUTES["kitchen_water_temperature"], categories=frozenset({"kettle"})
    ),
    "kitchen_water_level": FeatureRule(
        "sensor", ATTRIBUTES["kitchen_water_level"], categories=frozenset({"kettle"})
    ),
    "hvac_water_level": FeatureRule(
        "sensor",
        AttributeRule(
            IntegerCodec(),
            unit_of_measurement="%",
            state_class="measurement",
            suggested_display_precision=0,
        ),
        icon="mdi:water-percent",
        categories=frozenset({"hvac_humidifier"}),
    ),
    "hvac_water_percentage": FeatureRule(
        "sensor",
        AttributeRule(
            IntegerCodec(),
            unit_of_measurement="%",
            state_class="measurement",
            suggested_display_precision=0,
        ),
        icon="mdi:water",
        categories=frozenset({"hvac_humidifier"}),
    ),
    "unlock": FeatureRule(
        "button",
        AttributeRule(BoolCodec()),
        icon="mdi:door-open",
        categories=frozenset({"intercom"}),
    ),
    "reject_call": FeatureRule(
        "button",
        AttributeRule(BoolCodec()),
        icon="mdi:phone-hangup",
        categories=frozenset({"intercom"}),
    ),
    "button_event": FeatureRule(
        "event",
        ATTRIBUTES["button_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_1_event": FeatureRule(
        "event",
        ATTRIBUTES["button_1_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_2_event": FeatureRule(
        "event",
        ATTRIBUTES["button_2_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_3_event": FeatureRule(
        "event",
        ATTRIBUTES["button_3_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_4_event": FeatureRule(
        "event",
        ATTRIBUTES["button_4_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_5_event": FeatureRule(
        "event",
        ATTRIBUTES["button_5_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_6_event": FeatureRule(
        "event",
        ATTRIBUTES["button_6_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_7_event": FeatureRule(
        "event",
        ATTRIBUTES["button_7_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_8_event": FeatureRule(
        "event",
        ATTRIBUTES["button_8_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_9_event": FeatureRule(
        "event",
        ATTRIBUTES["button_9_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_10_event": FeatureRule(
        "event",
        ATTRIBUTES["button_10_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_left_event": FeatureRule(
        "event",
        ATTRIBUTES["button_left_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_right_event": FeatureRule(
        "event",
        ATTRIBUTES["button_right_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_top_left_event": FeatureRule(
        "event",
        ATTRIBUTES["button_top_left_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_top_right_event": FeatureRule(
        "event",
        ATTRIBUTES["button_top_right_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_bottom_left_event": FeatureRule(
        "event",
        ATTRIBUTES["button_bottom_left_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "button_bottom_right_event": FeatureRule(
        "event",
        ATTRIBUTES["button_bottom_right_event"],
        event_types=("click", "double_click", "long_press"),
        categories=frozenset({"scenario_button"}),
    ),
    "light_brightness": FeatureRule(None, AttributeRule(IntegerCodec(), state_class="measurement")),
    "light_colour": FeatureRule(None, AttributeRule(EnumCodec())),
    "light_colour_temp": FeatureRule(
        None, AttributeRule(IntegerCodec(), state_class="measurement")
    ),
    "light_mode": FeatureRule(None, ATTRIBUTES["light_mode"]),
    "hvac_temp_set": FeatureRule(None, AttributeRule(IntegerCodec(), state_class="measurement")),
    "hvac_work_mode": FeatureRule(None, ATTRIBUTES["hvac_work_mode"]),
    "hvac_air_flow_power": FeatureRule(None, ATTRIBUTES["hvac_air_flow_power"]),
    "open_set": FeatureRule(None, AttributeRule(IntegerCodec(), state_class="measurement")),
    "open_state": FeatureRule(None, ATTRIBUTES["open_state"]),
    "open_percentage": FeatureRule(None, AttributeRule(IntegerCodec(), state_class="measurement")),
    "vacuum_cleaner_status": FeatureRule(None, ATTRIBUTES["vacuum_cleaner_status"]),
    "vacuum_cleaner_command": FeatureRule(None, ATTRIBUTES["vacuum_cleaner_command"]),
    "volume_int": FeatureRule(None, ATTRIBUTES["volume_int"]),
    "mute": FeatureRule(None, ATTRIBUTES["mute"]),
    "source": FeatureRule(None, ATTRIBUTES["source"]),
    "channel_int": FeatureRule(None, ATTRIBUTES["channel_int"]),
}

CATEGORIES: dict[str, CategoryRule] = {
    "light": CategoryRule(
        "light",
        consumed_features=frozenset(
            {"light_brightness", "light_colour", "light_colour_temp", "light_mode", "on_off"}
        ),
    ),
    "led_strip": CategoryRule(
        "light",
        consumed_features=frozenset(
            {"light_brightness", "light_colour", "light_colour_temp", "light_mode", "on_off"}
        ),
    ),
    "socket": CategoryRule("switch", consumed_features=frozenset({"on_off"})),
    "relay": CategoryRule("switch", consumed_features=frozenset({"on_off"})),
    "kettle": CategoryRule("switch", consumed_features=frozenset({"on_off"})),
    "hvac_ac": CategoryRule(
        "climate",
        consumed_features=frozenset(
            {"hvac_air_flow_power", "hvac_temp_set", "hvac_work_mode", "on_off"}
        ),
    ),
    "hvac_heater": CategoryRule(
        "climate",
        consumed_features=frozenset(
            {"hvac_air_flow_power", "hvac_temp_set", "hvac_work_mode", "on_off"}
        ),
    ),
    "hvac_radiator": CategoryRule(
        "climate",
        consumed_features=frozenset(
            {"hvac_air_flow_power", "hvac_temp_set", "hvac_work_mode", "on_off"}
        ),
    ),
    "hvac_boiler": CategoryRule(
        "climate",
        consumed_features=frozenset(
            {"hvac_air_flow_power", "hvac_temp_set", "hvac_work_mode", "on_off"}
        ),
    ),
    "hvac_underfloor_heating": CategoryRule(
        "climate",
        consumed_features=frozenset(
            {"hvac_air_flow_power", "hvac_temp_set", "hvac_work_mode", "on_off"}
        ),
    ),
    "curtain": CategoryRule(
        "cover",
        consumed_features=frozenset(
            {
                "open_left_percentage",
                "open_left_set",
                "open_left_state",
                "open_percentage",
                "open_right_percentage",
                "open_right_set",
                "open_right_state",
                "open_set",
                "open_state",
            }
        ),
        device_class="curtain",
    ),
    "window_blind": CategoryRule(
        "cover",
        consumed_features=frozenset(
            {
                "open_left_percentage",
                "open_left_set",
                "open_left_state",
                "open_percentage",
                "open_right_percentage",
                "open_right_set",
                "open_right_state",
                "open_set",
                "open_state",
            }
        ),
        device_class="blind",
    ),
    "gate": CategoryRule(
        "cover",
        consumed_features=frozenset(
            {
                "open_left_percentage",
                "open_left_set",
                "open_left_state",
                "open_percentage",
                "open_right_percentage",
                "open_right_set",
                "open_right_state",
                "open_set",
                "open_state",
            }
        ),
        device_class="gate",
    ),
    "valve": CategoryRule(
        "cover",
        consumed_features=frozenset(
            {
                "open_left_percentage",
                "open_left_set",
                "open_left_state",
                "open_percentage",
                "open_right_percentage",
                "open_right_set",
                "open_right_state",
                "open_set",
                "open_state",
            }
        ),
    ),
    "hvac_fan": CategoryRule(
        "fan",
        consumed_features=frozenset({"hvac_air_flow_power", "on_off"}),
        options=("low", "medium", "high", "turbo"),
    ),
    "hvac_air_purifier": CategoryRule(
        "fan",
        consumed_features=frozenset({"hvac_air_flow_power", "on_off"}),
        options=("auto", "low", "medium", "high", "turbo"),
    ),
    "hvac_humidifier": CategoryRule(
        "humidifier",
        consumed_features=frozenset(
            {"humidity", "hvac_air_flow_power", "hvac_humidity_set", "on_off"}
        ),
        options=("auto", "low", "medium", "high", "turbo"),
        min_value=30,
        max_value=80,
    ),
    "tv": CategoryRule(
        "media_player",
        consumed_features=frozenset(
            {
                "channel_int",
                "custom_key",
                "direction",
                "mute",
                "number",
                "on_off",
                "source",
                "volume_int",
            }
        ),
    ),
    "vacuum_cleaner": CategoryRule(
        "vacuum",
        consumed_features=frozenset(
            {"battery_percentage", "on_off", "vacuum_cleaner_command", "vacuum_cleaner_status"}
        ),
    ),
    "sensor_water_leak": CategoryRule(
        "binary_sensor", consumed_features=frozenset({"water_leak_state"}), device_class="moisture"
    ),
    "sensor_door": CategoryRule(
        "binary_sensor", consumed_features=frozenset({"doorcontact_state"}), device_class="door"
    ),
    "sensor_pir": CategoryRule(
        "binary_sensor",
        consumed_features=frozenset({"motion_state", "pir"}),
        device_class="motion",
        attribute_keys=("pir", "motion_state"),
    ),
    "sensor_smoke": CategoryRule(
        "binary_sensor", consumed_features=frozenset({"smoke_state"}), device_class="smoke"
    ),
    "sensor_gas": CategoryRule(
        "binary_sensor", consumed_features=frozenset({"gas_leak_state"}), device_class="gas"
    ),
    "hub": CategoryRule(
        "binary_sensor", consumed_features=frozenset({"online"}), device_class="connectivity"
    ),
    "sensor_temp": CategoryRule("sensor"),
    "sensor_air": CategoryRule("sensor"),
    "intercom": CategoryRule("binary_sensor"),
    "scenario_button": CategoryRule("event"),
    "sber_stereo_pair": CategoryRule("sensor"),
    "sber_speaker": CategoryRule(
        "binary_sensor", consumed_features=frozenset({"online"}), device_class="connectivity"
    ),
}

# Observed in Gateway reported_state. Recognition is independent of entity
# discovery and write support. Match the wire spelling, including StarOS case.
_REPORTED_ONLY = {
    "category_override",
    "hvac_temp_set_float",
    "max_water_leak_state",
    "scene_brightness",
    "staros_LedBrightness",
    "staros_add_new_zigbee_device",
    "staros_assistant_voice_mode_enabled",
    "staros_audio_room_correction",
    "staros_autoVolumeControlEnabled",
    "staros_bluetooth",
    "staros_buttonHome",
    "staros_disable_led_display",
    "staros_enableAutoLedBrightness",
    "staros_enable_child_voice_explicit",
    "staros_equalizer",
    "staros_led_equalizer_duration",
    "staros_led_light_show_on",
    "staros_morningShow",
    "staros_multi_profile",
    "staros_navigation",
    "staros_playback",
    "staros_playlist_transfer",
    "staros_smartHome",
    "staros_spotterSettings",
    "staros_switchTracks",
    "staros_uiToggleSwitcher",
    "staros_volume",
    "tg_water_leak_state",
    "use_controller_wifi",
}

KNOWN_REPORTED_KEYS: frozenset[str] = frozenset(
    {
        *ATTRIBUTES,
        *FEATURES,
        *_REPORTED_ONLY,
        *(key for category in CATEGORIES.values() for key in category.consumed_features),
    }
)
