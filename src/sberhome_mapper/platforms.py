"""HA platform selection, sensor units and projections, without HA imports."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .models import Device, Feature, MappingError, number
from .spec import FEATURES

DOMAINS = {
    "light": "light",
    "led_strip": "light",
    "socket": "switch",
    "relay": "switch",
    "kettle": "switch",
    "hvac_ac": "climate",
    "hvac_radiator": "climate",
    "hvac_heater": "climate",
    "hvac_boiler": "climate",
    "hvac_underfloor_heating": "climate",
    "hvac_air_purifier": "fan",
    "hvac_fan": "fan",
    "hvac_humidifier": "humidifier",
    "tv": "media_player",
    "vacuum_cleaner": "vacuum",
    "gate": "cover",
    "curtain": "cover",
    "window_blind": "cover",
    "valve": "valve",
    "scenario_button": "event",
    "sensor_air": "sensor",
    "sensor_temp": "sensor",
    "hub": "binary_sensor",
    "sensor_door": "binary_sensor",
    "sensor_water_leak": "binary_sensor",
    "sensor_smoke": "binary_sensor",
    "sensor_gas": "binary_sensor",
    "sensor_pir": "binary_sensor",
    "intercom": "binary_sensor",
}
_BINARY = {
    "hub": "online",
    "sensor_door": "doorcontact_state",
    "sensor_gas": "gas_leak_state",
    "sensor_pir": "pir",
    "sensor_smoke": "smoke_state",
    "sensor_water_leak": "water_leak_state",
    "intercom": "incoming_call",
}
UNITS = {
    "temperature": "°C",
    "hvac_temp_set": "°C",
    "kitchen_water_temperature": "°C",
    "kitchen_water_temperature_set": "°C",
    "current": "A",
    "voltage": "V",
    "power": "W",
    "humidity": "%",
    "battery_percentage": "%",
    "hvac_humidity_set": "%",
    "hvac_water_percentage": "%",
    "air_pressure": "mmHg",
    "co2": "ppm",
    "pm1_0": "µg/m³",
    "pm2_5": "µg/m³",
    "pm10": "µg/m³",
    "hcho_float": "mg/m³",
    "tvoc_float": "mg/m³",
    "hvac_water_level": "L",
    "kitchen_water_level": "L",
    "open_percentage": "%",
    "open_left_percentage": "%",
    "open_right_percentage": "%",
    "light_transmission_percentage": "%",
    "light_colour_temp": "K",
}
_CLASSES = {
    "temperature": "temperature",
    "kitchen_water_temperature": "temperature",
    "co2": "carbon_dioxide",
    "pm1_0": "pm1",
    "pm2_5": "pm25",
    "pm10": "pm10",
    "air_pressure": "atmospheric_pressure",
    "humidity": "humidity",
    "battery_percentage": "battery",
    "battery_low_power": "battery",
    "water_leak_state": "moisture",
    "doorcontact_state": "door",
    "pir": "motion",
    "smoke_state": "smoke",
    "gas_leak_state": "gas",
    "tamper_alarm": "tamper",
    "online": "connectivity",
    "voltage": "voltage",
    "power": "power",
    "current": "current",
}
VACUUM_STATES = {
    "cleaning": "cleaning",
    "returning": "returning_to_dock",
    "paused": "pause",
    "docked": "docked",
}
THERMOSTAT = {"heat": "heating", "auto": "auto", "cool": "cooling"}
PERCENTAGES = {"quiet": 10, "low": 25, "medium": 50, "high": 75, "turbo": 100}
FIELDS = {
    "climate": {
        "current_temperature": "temperature",
        "temperature": "hvac_temp_set",
        "current_humidity": "humidity",
        "humidity": "hvac_humidity_set",
        "swing_mode": "hvac_air_flow_direction",
    },
    "humidifier": {
        "current_humidity": "humidity",
        "humidity": "hvac_humidity_set",
        "mode": "hvac_air_flow_power",
    },
    "fan": {"preset_mode": "hvac_air_flow_power"},
    "cover": {
        "current_position": "open_percentage",
        "current_tilt_position": "light_transmission_percentage",
    },
    "valve": {"current_position": "open_percentage"},
    "media_player": {
        "volume_level": "volume_int",
        "source": "source",
        "media_channel": "channel_int",
    },
    "switch": {
        "current_temperature": "kitchen_water_temperature",
        "temperature": "kitchen_water_temperature_set",
    },
}
SENSORS = ("co2", "temperature", "humidity", "pm1_0", "pm2_5", "pm10", "hcho_float", "tvoc_float")


@dataclass(frozen=True, slots=True)
class Entity:
    key: str
    domain: str
    device_class: str | None = None
    unit: str | None = None
    options: tuple[str, ...] = ()


def primary(device: Device) -> str | None:
    if DOMAINS[device.category] == "sensor":
        return next(key for key in SENSORS if key in device.features)
    return _BINARY.get(device.category)


def describe(device: Device, key: str) -> Entity:
    spec = FEATURES[key]
    if key.endswith("_event"):
        domain = "event"
    elif key == "pir":
        domain = "binary_sensor"
    elif spec.usage == "command_only":
        domain = "button" if key in ("unlock", "reject_call") else "remote"
    elif spec.type == "BOOL":
        domain = "switch" if spec.writable else "binary_sensor"
    elif not spec.writable or key == "vacuum_cleaner_status" or key == "hvac_work_mode":
        domain = "sensor"
    elif spec.type == "ENUM":
        domain = "select"
    elif spec.type == "COLOUR":
        domain = "light"
    else:
        domain = "number"
    return Entity(
        key,
        domain,
        _CLASSES.get(key),
        UNITS.get(key),
        device.options(key) if spec.type == "ENUM" else (),
    )


def speed(percentage: object) -> str:
    n = number(percentage, "percentage")
    if not 0 <= n <= 100:
        raise MappingError("Percentage outside 0..100")
    return next(
        name
        for threshold, name in (
            (90, "turbo"),
            (67, "high"),
            (40, "medium"),
            (20, "low"),
            (0, "quiet"),
        )
        if n >= threshold
    )


def read_number(key: str, value: object, unit: object = None) -> float:
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError as exc:
            raise MappingError(f"{key}: not a number") from exc
    n = number(value, key)
    dest = UNITS.get(key)
    if unit and unit != dest:
        if dest == "°C" and unit in ("°F", "F"):
            n = (n - 32) * 5 / 9
        else:
            factors: dict[str, dict[str, float]] = {
                "mmHg": {
                    "hPa": 0.75006168,
                    "mbar": 0.75006168,
                    "Pa": 0.0075006168,
                    "kPa": 7.5006168,
                    "inHg": 25.4,
                },
                "A": {"mA": 0.001},
                "V": {"mV": 0.001},
                "W": {"kW": 1000},
                "L": {"mL": 0.001},
                "µg/m³": {"mg/m³": 1000, "μg/m³": 1},
                "mg/m³": {"µg/m³": 0.001, "μg/m³": 0.001},
            }
            factor = factors.get(dest or "", {}).get(str(unit))
            if factor is None:
                raise MappingError(f"{key}: unsupported unit {unit!r}")
            n = n / 1000 if factor == 0.001 else n * factor
    if FEATURES[key].type == "INTEGER" and key not in {
        "current",
        "voltage",
        "power",
        "temperature",
    }:
        return round(n)
    return n


def entity_value(device: Device, key: str, state: str, attrs: Mapping[str, Any]) -> Feature | None:
    if key not in device.features:
        raise MappingError(f"Unknown entity {key}")
    spec = FEATURES[key]
    if state in ("unknown", "unavailable"):
        return None
    if key in device.events or spec.usage == "command_only":
        raise MappingError(f"{key}: expected a stateful entity")
    if spec.type == "BOOL":
        if state not in ("on", "off"):
            raise MappingError("Expected on or off")
        feature = Feature(key, state == "on")
    elif spec.type in ("INTEGER", "FLOAT"):
        feature = Feature(key, read_number(key, state, attrs.get("unit_of_measurement")))
    else:
        feature = Feature(key, state)
    device.validate(feature)
    return feature


def project_entity(device: Device, feature: Feature) -> dict[str, Any]:
    desc = describe(device, feature.key)
    value = feature.value
    state = str(value)
    if isinstance(value, bool):
        state = "on" if value else "off"
    attrs: dict[str, Any] = {}
    if desc.unit:
        attrs["unit_of_measurement"] = desc.unit
    if desc.device_class:
        attrs["device_class"] = desc.device_class
    if desc.options and desc.domain == "select":
        attrs["options"] = list(desc.options)
    if desc.domain == "event":
        attrs["event_type"] = value
        state = "unknown"
    return {"state": state, "attributes": attrs}
