"""Pure HA state and service adapters. Entity selection and I/O belong to the caller."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from .models import HSV, Device, Feature, HVACMode, MappingError


@dataclass(frozen=True, slots=True)
class ServiceCall:
    """A service invocation plan. No service is called by the library."""

    domain: str
    service: str
    data: dict[str, object]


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
    def __init__(self, device: Device):
        self.device = device
        self.domain = {"hvac_ac": "climate", "socket": "switch", "light": "light"}[device.category]

    def read(self, state: str, attributes: Mapping[str, Any]) -> tuple[Feature, ...]:
        """Read a normalized HA state. Temperatures in Celsius and current in amperes."""
        if state in ("unknown", "unavailable"):
            return (Feature("online", False),)
        out = [Feature("online", True), Feature("on_off", state != "off")]
        if self.domain == "climate":
            if state not in ("on", "off"):
                out.append(Feature("hvac_work_mode", _mode(state)))
            for attr, key in (
                ("current_temperature", "temperature"),
                ("temperature", "hvac_temp_set"),
            ):
                if attributes.get(attr) is not None:
                    out.append(Feature(key, attributes[attr]))
            if speed := self.device.fan.read(
                attributes.get("fan_mode"), attributes.get("preset_mode")
            ):
                out.append(Feature("hvac_air_flow_power", speed))
        elif state not in ("on", "off"):
            raise MappingError(f"Unexpected {self.domain} state {state!r}")
        elif self.domain == "switch":
            out.extend(
                Feature(key, attributes[key])
                for key in ("current", "voltage", "power", "child_lock")
                if key in self.device.features and attributes.get(key) is not None
            )
        elif self.domain == "light":
            out.extend(_read_light(self.device, attributes))
        return self.device.checked(out, command=False)

    def as_state(self, features: Iterable[Feature]) -> dict[str, Any]:
        """Return primary HA state and attributes. Missing values stay unknown."""
        f = {x.key: x.value for x in self.device.checked(features, command=False)}
        if f.get("online") is False:
            return {"state": "unavailable", "attributes": {}}
        state = "unknown"
        if "on_off" in f:
            state = "on" if f["on_off"] else "off"
        attrs: dict[str, Any] = {}
        if self.domain == "climate":
            if state == "on":
                state = str(f.get("hvac_work_mode", "auto"))
            if "temperature" in f:
                attrs["current_temperature"] = f["temperature"]
            if "hvac_temp_set" in f:
                attrs["temperature"] = f["hvac_temp_set"]
            if "hvac_air_flow_power" in f:
                _, field, mode = self.device.fan.action(str(f["hvac_air_flow_power"]))
                attrs[field] = mode
        elif self.domain == "switch":
            attrs = {k: v for k, v in f.items() if k not in ("online", "on_off")}
        elif self.domain == "light":
            attrs = _light_attrs(f)
        return {"state": state, "attributes": attrs}

    def from_service(
        self, service: str, data: Mapping[str, Any], *, current: Mapping[str, Any] | None = None
    ) -> tuple[Feature, ...]:
        """Convert the parameters of an HA action into normalized commands."""
        wanted: list[Feature] = []
        if service in ("turn_on", "turn_off") and not data:
            wanted = [Feature("on_off", service == "turn_on")]
        elif self.domain == "light" and service == "turn_on":
            wanted = _light_command(self.device, data, current or {})
        elif self.domain == "climate" and len(data) == 1:
            if service == "set_hvac_mode" and "hvac_mode" in data:
                mode = data["hvac_mode"]
                wanted = [Feature("on_off", mode != "off")]
                if mode != "off":
                    wanted.append(Feature("hvac_work_mode", _mode(mode)))
            elif service == "set_temperature" and "temperature" in data:
                wanted = [Feature("hvac_temp_set", data["temperature"])]
            elif service == "set_fan_mode" and "fan_mode" in data:
                wanted = [_fan(self.device, data["fan_mode"], None)]
            elif service == "set_preset_mode" and "preset_mode" in data:
                wanted = [_fan(self.device, None, data["preset_mode"])]
        if not wanted:
            raise MappingError(f"Unsupported {self.domain}.{service} or arguments")
        return self.device.checked(wanted, command=True)

    def to_services(self, features: Iterable[Feature]) -> list[ServiceCall]:
        """Resolve a batch before the caller performs any I/O."""
        f = {x.key: x.value for x in self.device.checked(features, command=True)}
        power = f.pop("on_off", None)
        if self.domain == "light" and f:
            attrs = _light_attrs(f)
            attrs.pop("color_mode", None)
            if not attrs or (
                "light_mode" in f and not ({"hs_color", "color_temp_kelvin"} & attrs.keys())
            ):
                raise MappingError("Switching colour mode requires colour or Kelvin data")
            return [ServiceCall("light", "turn_on", attrs)]
        calls = []
        if power is not None and "hvac_work_mode" not in f:
            calls.append(ServiceCall(self.domain, "turn_on" if power else "turn_off", {}))
        if "hvac_work_mode" in f:
            calls.append(
                ServiceCall("climate", "set_hvac_mode", {"hvac_mode": str(f.pop("hvac_work_mode"))})
            )
        if "hvac_temp_set" in f:
            calls.append(
                ServiceCall("climate", "set_temperature", {"temperature": f.pop("hvac_temp_set")})
            )
        if "hvac_air_flow_power" in f:
            service, field, value = self.device.fan.action(str(f.pop("hvac_air_flow_power")))
            calls.append(ServiceCall("climate", service, {field: value}))
        if f:
            raise MappingError(f"No HA service binding for {sorted(f)}")
        return calls


_COLOUR_MODES = {"hs", "xy", "rgb", "rgbw", "rgbww"}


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
    if mode in _COLOUR_MODES and "light_colour" in device.features:
        if attrs.get("hs_color") is not None and brightness:
            result.append(_colour(attrs["hs_color"], brightness))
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
    coloured = current.get("color_mode") in _COLOUR_MODES
    if "color_temp_kelvin" in data:
        if "light_mode" in device.features:
            result.append(Feature("light_mode", "white"))
        result.append(Feature("light_colour_temp", data["color_temp_kelvin"]))
    elif "hs_color" in data or (coloured and "brightness" in data):
        if not coloured:
            result.append(Feature("light_mode", "colour"))
        hs = data.get("hs_color", current.get("hs_color"))
        level = brightness if brightness is not None else (current.get("brightness") or 255)
        result.append(_colour(hs, level))
    if "brightness" in data and ("hs_color" in data or not coloured or "color_temp_kelvin" in data):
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
