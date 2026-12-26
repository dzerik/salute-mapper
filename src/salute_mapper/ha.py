"""Pure HA state and service adapters. Entity selection and I/O belong to the caller."""

from collections.abc import Iterable, Mapping
from typing import Any

from .actions import ServiceCall as ServiceCall
from .actions import linked_call, linked_feature, media_feature, primary_call, volume
from .c2c_controls import VACUUM_STATUS, map_event_type
from .c2c_light import COLOR_MODES
from .enum_matcher import normalize_enum_token
from .models import BASIC_MODES, HSV, Device, Feature, HVACMode, MappingError, number
from .openings import opening_readings
from .platforms import (
    DOMAINS,
    FIELDS,
    PERCENTAGES,
    THERMOSTAT,
    VACUUM_STATES,
    Entity,
    describe,
    entity_value,
    primary,
    project_entity,
    read_number,
    speed,
)
from .selection import select_ha
from .spec import FEATURES


def _mode(text: object) -> HVACMode:
    try:
        return HVACMode(str(text))
    except ValueError as exc:
        raise MappingError(f"Unknown HVAC mode {text!r}") from exc


def _fan(device: Device, mode: str | None, preset: str | None) -> Feature:
    speed = device.fan.read(mode, preset)
    if speed is None:
        raise MappingError("Unknown fan speed or preset")
    return Feature("hvac_air_flow_power", speed)


class HomeAssistantMapper:
    @classmethod
    def from_ha(
        cls,
        domain: str,
        attributes: Mapping[str, Any],
        *,
        category: str | None = None,
        features: Iterable[str] = (),
        linked: Iterable[str] = (),
    ) -> "HomeAssistantMapper":
        linked = tuple(linked)
        device, sources = select_ha(domain, attributes, category, (*features, *linked))
        return cls(
            device,
            linked=linked,
            sources=sources,
            fan_percentage=domain == "fan"
            and "percentage" in attributes
            and not attributes.get("preset_modes"),
        )

    def __init__(
        self,
        device: Device,
        *,
        linked: Iterable[str] = (),
        bindings: Mapping[Feature, ServiceCall] | None = None,
        fan_percentage: bool = False,
        sources: Mapping[str, str] | None = None,
    ):
        self.device = device
        self.domain = DOMAINS[device.category]
        self.linked = frozenset(linked)
        self.bindings = dict(bindings or {})
        self.fan_percentage = fan_percentage
        self.sources = dict(sources or {})
        if not self.linked <= device.features:
            raise MappingError("Unknown linked feature")
        if len(set(self.sources.values())) != len(self.sources):
            raise MappingError("Ambiguous input names")
        for key in self.sources:
            device.validate(Feature("source", key))
        for feature in self.bindings:
            device.validate(feature, command=True)

    @property
    def entities(self) -> dict[str, Entity]:
        """Available projections by feature. Consumers choose which ones to expose separately."""
        return {key: describe(self.device, key) for key in sorted(self.device.features)}

    def read_entity(self, key: str, state: str, attributes: Mapping[str, Any]) -> Feature | None:
        return entity_value(self.device, key, state, attributes)

    def as_entities(self, features: Iterable[Feature]) -> dict[str, dict[str, Any]]:
        result = self.device.checked(features, command=False)
        offline = Feature("online", False) in result
        return {
            f.key: (
                {"state": "unavailable", "attributes": {}}
                if offline and f.key != "online"
                else project_entity(self.device, f)
            )
            for f in result
        }

    def from_event(self, key: str, event_type: str) -> Feature | None:
        if key not in self.device.events:
            raise MappingError(f"{key}: not an event")
        name = event_type.casefold()
        if key == "pir":
            if name not in ("pir", "motion", "on"):
                return None
            event = Feature(key, "pir")
        else:
            kind = map_event_type(name)
            if kind is None:
                return None
            event = Feature(key, kind)
        self.device.validate(event)
        return event

    def as_event(self, feature: Feature) -> dict[str, object]:
        self.device.validate(feature)
        if feature.key not in self.device.events:
            raise MappingError("Not an event")
        return {"key": feature.key, "event_type": feature.value}

    def _source(self, name: str) -> str:
        for key, label in self.sources.items():
            if label == name:
                return key
        return normalize_enum_token(name)

    def read(self, state: str, attributes: Mapping[str, Any]) -> tuple[Feature, ...]:
        """Read a HA state. Auxiliary entities are handled separately by read_entity."""
        if state in ("unknown", "unavailable"):
            return (Feature("online", False),)
        domain = self.domain
        keys = self.device.features
        main = primary(self.device)
        out = [Feature("online", True)]
        if main == "online":
            if state not in ("on", "off"):
                raise MappingError("Invalid connectivity")
            return (Feature("online", state == "on"),)
        if main and main in keys and main != "pir":
            if reading := self.read_entity(main, state, attributes):
                out.append(reading)
        if "on_off" in keys:
            if domain not in ("climate", "media_player") and state not in ("on", "off"):
                raise MappingError(f"Unexpected {domain} state {state!r}")
            out.append(Feature("on_off", state not in ("off", "standby")))
        if domain == "light":
            out.extend(_read_light(self.device, attributes))
        elif domain == "climate":
            out.extend(self._climate(state, attributes))
        elif domain in ("cover", "valve"):
            readings = opening_readings(
                state,
                attributes,
                valve=domain == "valve",
                position="open_percentage" in keys,
                tilt="light_transmission_percentage" in keys,
            )
            out.extend(
                Feature(p.key, p.value)
                for p in readings
                if p.key in keys and isinstance(p.value, (str, int, float))
            )
            return self.device.checked(out, command=False)
        elif domain == "vacuum" and "vacuum_cleaner_status" in keys:
            status = VACUUM_STATUS.get(state, state)
            out.append(Feature("vacuum_cleaner_status", status))
        elif (
            domain == "fan"
            and "hvac_air_flow_power" in keys
            and not attributes.get("preset_mode")
            and attributes.get("percentage")
        ):
            out.append(Feature("hvac_air_flow_power", speed(attributes["percentage"])))
        for attr, key in FIELDS.get(domain, {}).items():
            value = attributes.get(attr)
            if value is None or key not in keys:
                continue
            if key == "source":
                value = self._source(str(value))
            elif key == "volume_int":
                value = volume(value)
            elif key == "channel_int":
                value = read_number(key, value)
            elif key == "hvac_air_flow_power":
                value = _fan(self.device, str(value), None).value
            elif key == "hvac_air_flow_direction":
                value = {"off": "no", "both": "rotation", "on": "swing"}.get(str(value), value)
            out.append(Feature(key, value))
        if domain == "switch":
            out.extend(
                Feature(key, attributes[key])
                for key in ("current", "voltage", "power", "child_lock")
                if key in keys and attributes.get(key) is not None
            )
        return self.device.checked(out, command=False)

    def _climate(self, state: str, attrs: Mapping[str, Any]) -> list[Feature]:
        result = []
        keys = self.device.features
        preset = attrs.get("preset_mode")
        if state not in ("on", "off"):
            if "hvac_work_mode" in keys:
                mode = _mode(state)
                if preset in {str(m) for m in self.device.modes if m not in BASIC_MODES}:
                    mode = _mode(preset)
                result.append(Feature("hvac_work_mode", mode))
            elif "hvac_thermostat_mode" in keys:
                value = (
                    preset
                    if preset in FEATURES["hvac_thermostat_mode"].values
                    else THERMOSTAT.get(state, state)
                )
                result.append(Feature("hvac_thermostat_mode", value))
            elif state not in ("heat", "auto"):
                raise MappingError("Unsupported heating mode")
        if fan := self.device.fan.read(attrs.get("fan_mode"), preset):
            result.append(Feature("hvac_air_flow_power", fan))
        return result

    def as_state(self, features: Iterable[Feature]) -> dict[str, Any]:
        """Project the primary entity. Use as_entities for individual readings."""
        f = {x.key: x.value for x in self.device.checked(features, command=False)}
        main = primary(self.device)
        if f.get("online") is False and main != "online":
            return {"state": "unavailable", "attributes": {}}
        state = "unknown"
        attrs: dict[str, Any] = {}
        if main and main in f:
            state = project_entity(self.device, Feature(main, f[main]))["state"]
        if "on_off" in f:
            state = "on" if f["on_off"] else "off"
        if self.domain == "climate":
            if state == "on":
                state = "auto" if self.device.category == "hvac_ac" else "heat"
                if "hvac_work_mode" in f:
                    mode = str(f["hvac_work_mode"])
                    if mode in BASIC_MODES:
                        state = mode
                    else:
                        attrs["preset_mode"] = mode
                if "hvac_thermostat_mode" in f:
                    option = str(f["hvac_thermostat_mode"])
                    if option in THERMOSTAT.values():
                        state = {v: k for k, v in THERMOSTAT.items()}[option]
                    else:
                        attrs["preset_mode"] = option
            if "hvac_air_flow_power" in f:
                _, field, mode = self.device.fan.action(str(f["hvac_air_flow_power"]))
                attrs[field] = mode
        elif self.domain == "switch":
            attrs = {
                k: v for k, v in f.items() if k in ("current", "voltage", "power", "child_lock")
            }
        elif self.domain == "light":
            attrs = _light_attrs(f)
        elif self.domain in ("cover", "valve") and "open_state" in f:
            state = "closed" if f["open_state"] == "close" else str(f["open_state"])
        elif self.domain == "vacuum" and "vacuum_cleaner_status" in f:
            state = {v: k for k, v in VACUUM_STATES.items()}[str(f["vacuum_cleaner_status"])]
        for attr, key in FIELDS.get(self.domain, {}).items():
            if key not in f:
                continue
            value = f[key]
            if key == "volume_int":
                value = number(value, key) / 100
                if value > 1:
                    raise MappingError("HA requires a volume in 0..100")
            elif key == "source":
                value = self.sources.get(str(value), str(value))
            elif (
                key == "hvac_air_flow_power"
                and self.domain == "fan"
                and self.fan_percentage
                and str(value) in PERCENTAGES
            ):
                attr = "percentage"
                value = PERCENTAGES[str(value)]
            elif key == "hvac_air_flow_direction":
                value = {"no": "off", "rotation": "both", "swing": "on"}.get(str(value), str(value))
            elif key == "hvac_air_flow_power":
                value = self.device.fan.action(str(value))[2]
            attrs[attr] = value
        return {"state": state, "attributes": attrs}

    def from_service(
        self,
        service: str,
        data: Mapping[str, Any],
        *,
        current: Mapping[str, Any] | None = None,
        target: str | None = None,
    ) -> tuple[Feature, ...]:
        """Resolve the action on the primary entity or the named auxiliary target."""
        matches = [
            f
            for f, call in self.bindings.items()
            if call.target == target and call.service == service and call.data == data
        ]
        if len(matches) > 1:
            raise MappingError("Ambiguous service binding")
        if matches:
            wanted = matches
        elif target is not None:
            if target not in self.linked:
                raise MappingError("Unknown auxiliary target")
            wanted = [linked_feature(self.device, target, service, data)]
        else:
            wanted = self._requested(service, data, current or {})
        if not wanted:
            raise MappingError(f"Unsupported {self.domain}.{service} or arguments")
        return self.device.checked(wanted, command=True)

    def _requested(
        self, service: str, data: Mapping[str, Any], current: Mapping[str, Any]
    ) -> list[Feature]:
        if service in ("turn_on", "turn_off") and not data:
            return [Feature("on_off", service == "turn_on")]
        if self.domain == "light" and service == "turn_on":
            return _light_command(self.device, data, current)
        if self.domain == "media_player":
            feature = media_feature(self.device, service, data, self.sources)
            return [feature] if feature else []
        if self.domain in ("cover", "valve"):
            domain = self.domain
            if not data and service in (f"open_{domain}", f"close_{domain}", f"stop_{domain}"):
                action = service.split("_")[0]
                if "open_set" not in self.device.features and action != "stop":
                    return [Feature("open_percentage", 100 if action == "open" else 0)]
                return [Feature("open_set", action)]
            if service == f"set_{domain}_position" and data.keys() == {"position"}:
                return [Feature("open_percentage", data["position"])]
            if service == "set_cover_tilt_position" and data.keys() == {"tilt_position"}:
                return [Feature("light_transmission_percentage", data["tilt_position"])]
        if self.domain == "vacuum" and not data and service in ("start", "pause", "return_to_base"):
            command = {
                "start": "resume" if current.get("state") == "paused" else "start",
                "pause": "pause",
                "return_to_base": "return_to_dock",
            }[service]
            return [Feature("vacuum_cleaner_command", command)]
        if service == "set_humidity" and data.keys() == {"humidity"}:
            return [Feature("hvac_humidity_set", data["humidity"])]
        if self.domain == "climate":
            return self._climate_command(service, data)
        if self.domain == "fan" and service == "set_percentage" and data.keys() == {"percentage"}:
            pct = number(data["percentage"], "percentage")
            return (
                [Feature("hvac_air_flow_power", speed(pct))] if pct else [Feature("on_off", False)]
            )
        if self.domain in ("fan", "humidifier"):
            field = "mode" if self.domain == "humidifier" else "preset_mode"
            if service == "set_" + field and data.keys() == {field}:
                return [_fan(self.device, str(data[field]), None)]
        return []

    def _climate_command(self, service: str, data: Mapping[str, Any]) -> list[Feature]:
        keys = self.device.features
        if (
            service == "set_temperature"
            and "temperature" in data
            and data.keys() <= {"temperature", "hvac_mode"}
        ):
            result = (
                self._climate_command("set_hvac_mode", {"hvac_mode": data["hvac_mode"]})
                if "hvac_mode" in data
                else []
            )
            return [*result, Feature("hvac_temp_set", data["temperature"])]
        if service == "set_hvac_mode" and data.keys() == {"hvac_mode"}:
            mode = data["hvac_mode"]
            out = [Feature("on_off", mode != "off")]
            if mode != "off":
                if "hvac_work_mode" in keys and mode in BASIC_MODES:
                    out.append(Feature("hvac_work_mode", _mode(mode)))
                elif (
                    "hvac_thermostat_mode" in keys and isinstance(mode, str) and mode in THERMOSTAT
                ):
                    out.append(Feature("hvac_thermostat_mode", THERMOSTAT[mode]))
                elif (
                    mode != "heat"
                    or self.device.category == "hvac_ac"
                    or "hvac_thermostat_mode" in keys
                ):
                    raise MappingError("Unsupported HVAC mode")
            return out
        if service == "set_swing_mode" and data.keys() == {"swing_mode"}:
            swing = str(data["swing_mode"])
            return [
                Feature(
                    "hvac_air_flow_direction",
                    {"both": "rotation", "on": "swing", "off": "no"}.get(swing, swing),
                )
            ]
        if (
            service == "set_fan_mode"
            and data.keys() == {"fan_mode"}
            and isinstance(data["fan_mode"], str)
        ):
            return [_fan(self.device, data["fan_mode"], None)]
        if (
            service == "set_preset_mode"
            and data.keys() == {"preset_mode"}
            and isinstance(data["preset_mode"], str)
        ):
            preset = data["preset_mode"]
            if preset in {str(m) for m in self.device.modes if m not in BASIC_MODES}:
                return [Feature("hvac_work_mode", _mode(preset))]
            if "hvac_thermostat_mode" in keys:
                return [Feature("hvac_thermostat_mode", preset)]
            return [_fan(self.device, None, preset)]
        return []

    def to_services(self, features: Iterable[Feature]) -> list[ServiceCall]:
        """Resolve the whole batch before returning any plan to the caller."""
        batch = self.device.checked(features, command=True)
        f = {x.key: x.value for x in batch}
        if self.domain == "light" and len(f.keys() - {"on_off"}) > 0:
            attrs = _light_attrs(f)
            attrs.pop("color_mode", None)
            if not attrs or (
                "light_mode" in f and not ({"hs_color", "color_temp_kelvin"} & attrs.keys())
            ):
                raise MappingError("Switching colour mode requires colour or Kelvin data")
            return [ServiceCall("light", "turn_on", attrs)]
        calls = []
        for item in sorted(batch, key=lambda x: x.key != "on_off"):
            call = self.bindings.get(item)
            if call is None and item.key in self.linked:
                call = linked_call(self.device, item)
            if call is None:
                call = primary_call(
                    self.device, item, fan_percentage=self.fan_percentage, sources=self.sources
                )
            if call is None:
                raise MappingError(f"No HA service binding for {item.key}")
            calls.append(call)
        if any(c.service == "set_hvac_mode" and c.domain == "climate" for c in calls):
            calls = [c for c in calls if c != ServiceCall("climate", "turn_on", {})]
        return calls


def _colour(hs: object, brightness: int) -> Feature:
    if not isinstance(hs, (list, tuple)) or len(hs) != 2:
        raise MappingError("Expected a hue/saturation pair")
    return Feature("light_colour", HSV(hs[0], hs[1], brightness))


def _read_light(device: Device, attrs: Mapping[str, Any]) -> list[Feature]:
    result = []
    brightness = attrs.get("brightness")
    if brightness not in (0, None) and "light_brightness" in device.features:
        result.append(Feature("light_brightness", brightness))
    mode = attrs.get("color_mode")
    if mode in COLOR_MODES and "light_colour" in device.features:
        if attrs.get("hs_color") is not None and brightness:
            result.append(_colour(attrs["hs_color"], brightness))
            if "light_mode" in device.features:
                result.append(Feature("light_mode", "colour"))
    elif mode == "color_temp" and "light_colour_temp" in device.features:
        if attrs.get("color_temp_kelvin") is not None:
            result.append(Feature("light_colour_temp", attrs["color_temp_kelvin"]))
            if "light_mode" in device.features:
                result.append(Feature("light_mode", "white"))
    return result


def _light_command(
    device: Device, data: Mapping[str, Any], current: Mapping[str, Any]
) -> list[Feature]:
    if set(data) - {"brightness", "hs_color", "color_temp_kelvin"}:
        raise MappingError("Unsupported light parameter")
    if "hs_color" in data and "color_temp_kelvin" in data:
        raise MappingError("A command cannot set both HS colour and white temperature")
    brightness = data.get("brightness")
    if type(brightness) is int and brightness == 0:
        return [Feature("on_off", False)]
    result = [Feature("on_off", True)]
    coloured = current.get("color_mode") in COLOR_MODES
    if "color_temp_kelvin" in data:
        if "light_mode" in device.features:
            result.append(Feature("light_mode", "white"))
        result.append(Feature("light_colour_temp", data["color_temp_kelvin"]))
    elif "hs_color" in data or (coloured and "brightness" in data):
        if not coloured and "light_mode" in device.features:
            result.append(Feature("light_mode", "colour"))
        hs = data.get("hs_color", current.get("hs_color"))
        level = brightness if brightness is not None else (current.get("brightness") or 255)
        result.append(_colour(hs, level))
    if (
        "brightness" in data
        and ("hs_color" not in data or "light_brightness" in device.features)
        and ("hs_color" in data or not coloured or "color_temp_kelvin" in data)
    ):
        result.append(Feature("light_brightness", data["brightness"]))
    return result


def _light_attrs(values: Mapping[str, object]) -> dict[str, Any]:
    attrs: dict[str, Any] = {}
    colour = values.get("light_colour")
    if "light_brightness" in values:
        attrs["brightness"] = values["light_brightness"]
    if isinstance(colour, HSV) and values.get("light_mode") != "white":
        attrs.update(
            color_mode="hs", hs_color=(colour.hue, colour.saturation), brightness=colour.brightness
        )
    elif "light_colour_temp" in values and values.get("light_mode") != "colour":
        attrs.update(color_mode="color_temp", color_temp_kelvin=values["light_colour_temp"])
    return attrs
