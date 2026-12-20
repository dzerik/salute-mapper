"""Compare offline calculations with two trusted local checkouts in their own venvs."""

import argparse
import json
import subprocess
from pathlib import Path
from typing import Any

from sberhome_mapper import HSV, Device, Feature, HVACMode, _generated
from sberhome_mapper.codecs import C2CCodec, GatewayCodec, LightScale
from sberhome_mapper.ha import HomeAssistantMapper

# Start profiling after imports. Record actual calls, not the mere presence of a
# generated module in the checkout. The probes run only in child interpreters.
TRACE = """
import sys
executed = set()
def record(frame, event, arg):
    if event == "call":
        module = frame.f_globals.get("__name__", "").rsplit(".", 1)[-1]
        if module.startswith("_mapper_"):
            executed.add(module[8:] + "." + frame.f_code.co_qualname)
sys.setprofile(record)
"""

GATEWAY = (
    """
import json
from homeassistant.components.climate import HVACMode
from custom_components.sberhome.aiosber.dto import DeviceDto
from custom_components.sberhome.aiosber.dto.settings import SettingScreenDto
from custom_components.sberhome.sbermap.transform.staros_settings import map_settings_screen_to_entities
from custom_components.sberhome.sbermap.transform import map_device_to_entities
from custom_components.sberhome.sbermap.spec.ha_mapping import resolve_category
from custom_components.sberhome.sbermap.transform import covers,media_players,humidifiers,vacuums
from custom_components.sberhome.sbermap.transform.climate_helpers import (
    build_climate_set_hvac_mode_command, climate_config_for
)
from custom_components.sberhome.sbermap.transform.feature_specs import FEATURE_SPECS
from custom_components.sberhome.sbermap.transform.lights import LightConfig,build_light_command

"""
    + TRACE
    + """
from custom_components.sberhome.aiosber.service.stereo import index_pairs
from custom_components.sberhome.sbermap.transform.lights import light_config_from_dto,light_state_from_dto
from custom_components.sberhome.sbermap.transform.climate_helpers import climate_state_from_dto

devices={"P":DeviceDto.from_dict({"id":"P","image_set_type":"dt_stereopair_x"})}
for side in ("left","right"):
    devices[side]=DeviceDto.from_dict({
        "id":side,"parent_id":"P","image_set_type":"dt_boom_r2_s","serial_number":side,
        "reported_state":[{"key":"position","type":"ENUM","enum_value":side}]
    })
pair=index_pairs(devices,dict.fromkeys(devices,"home"))["P"]
assert pair.status=="confirmed"
assert map_device_to_entities(devices["P"],pair=pair)[0].unique_id==f"stereo_{pair.pair_id}_topology"
dto=DeviceDto.from_dict({
    "id":"read","desired_state":[{"key":"on_off","type":"BOOL","bool_value":True}],
    "reported_state":[{"key":"open_percentage","type":"INTEGER","integer_value":"42"}]
})
assert covers.cover_state_from_dto(dto).current_position==42
assert light_state_from_dto(dto,light_config_from_dto(dto))["is_on"]
assert climate_state_from_dto(dto,climate_config_for("hvac_ac")).is_on
resolve_category("cat_ledstrip_m")
screen=SettingScreenDto.from_dict({"settings":[{"id":"night","type":"TOGGLE","enabled":True}]})
setting,=map_settings_screen_to_entities(screen,"sberboom-r2","probe")
assert setting.unique_id=="staros_probe_night" and setting.state=="on"
entities=map_device_to_entities(DeviceDto.from_dict({
    "id":"probe","name":"test","image_set_type":"cat_socket_m","reported_state":[
        {"key":"on_off","type":"BOOL","bool_value":True},
        {"key":"cur_current","type":"INTEGER","integer_value":1250},
    ]
}))
assert any(entity.state==1.25 for entity in entities),entities
cfg=LightConfig(brightness_range=(100,900), has_brightness=True,has_colour=True)
def light(i,hs=None):
    return {f.key:f.to_dict() for f in build_light_command(
        cfg,"test",is_on=True,brightness=i,hs_color=hs)}
print(json.dumps({
    "volume_levels":[media_players.build_tv_volume_command(
        device_id="tv",volume_level=i/100)[0].integer_value for i in range(101)],
    "brightness":[light(i)["light_brightness"] for i in range(1,256)],
    "colour":light(128,(120,50))["light_colour"],
    "mode":build_climate_set_hvac_mode_command(
        device_id="test",hvac_mode=HVACMode.COOL,config=climate_config_for("hvac_ac"))[-1].to_dict(),
    "commands":[
        builder(device_id="test",**params)[0].to_dict() for builder, params in [
            (covers.build_cover_position_command,{"position":65}),
            (covers.build_cover_stop_command,{}),
            (media_players.build_tv_volume_step_command,{"direction":"-"}),
            (media_players.build_tv_volume_command,{"volume_level":0.458}),
            (humidifiers.build_humidifier_set_humidity_command,{"humidity":50}),
            (vacuums.build_vacuum_command,{"command":"return_to_base"}),
        ]
    ],
    "current":FEATURE_SPECS["current"].codec.to_ha(1250),
    "executed":sorted(executed),
}))
"""
)

BRIDGE = (
    """
import json
from tests.hacs.test_devices_climate import ENTITY_DATA as ac_data,ClimateEntity,_make_ha_state as climate
from tests.hacs.test_devices_light import ENTITY_DATA as lamp_data,LightEntity,_make_ha_state as light
from custom_components.sber_mqtt_bridge import _generated
from custom_components.sber_mqtt_bridge.devices.utils.electrical import to_sber_energy_value
from custom_components.sber_mqtt_bridge.devices.fan_speed_mixin import _percentage_to_sber_speed
from custom_components.sber_mqtt_bridge.devices.sensor_temp import _to_mmhg
from custom_components.sber_mqtt_bridge.devices.scenario_button import map_event_type
from custom_components.sber_mqtt_bridge.devices.tv import _volume_converter
from custom_components.sber_mqtt_bridge.devices.valve import ValveEntity
from custom_components.sber_mqtt_bridge.devices.curtain import CurtainEntity
from custom_components.sber_mqtt_bridge.devices.vacuum_cleaner import _SBER_CMD_TO_HA_SERVICE
"""
    + TRACE
    + """
def positions(cls, domain):
    entity = cls({"entity_id":domain+".test", "name":"Test"})
    seen=[]
    for i in range(101):
        entity.fill_by_ha_state({"state":"open" if i else "closed",
            "attributes":{"supported_features":15,"current_position":i}})
        assert "open_percentage" in entity.get_final_features_list()
        states=entity.to_sber_current_state()[entity.entity_id]["states"]
        actual=next(x["value"]["integer_value"] for x in states if x["key"]=="open_percentage")
        packet={"states":[{"key":"open_percentage","value":{"type":"INTEGER","integer_value":i}}]}
        call=entity.process_cmd(packet)[0]["url"]
        seen.append([int(actual),call["service"],call["service_data"]["position"]])
    return seen

lamp=LightEntity(lamp_data)
ac=ClimateEntity(ac_data)
def state(entity,data):
    entity.fill_by_ha_state(data)
    return {f['key']:f for f in entity.to_sber_current_state()[entity.entity_id]["states"]}
print(json.dumps({
    "brightness":[state(lamp,light(brightness=i))["light_brightness"] for i in range(1,256)],
    "colour":state(lamp,light(brightness=128,color_mode="hs",hs_color=[120,50],
        supported_color_modes=["hs","color_temp"]))["light_colour"],
    "mode":state(ac,climate(state="cool"))["hvac_work_mode"],
    "temperature":[state(ac,climate(current_temperature=t))["temperature"]
                   for t in (24.5, 24.59, -3.27)],
    "valve":positions(ValveEntity,"valve"),
    "cover":positions(CurtainEntity,"cover"),
    "speeds":[_percentage_to_sber_speed(i) for i in range(1,101)],
    "pressure":_to_mmhg(1013.25,{"unit_of_measurement":"hPa"}),
    "presses":{x:map_event_type(x) for x in ("hold_release","double_press","long","single","triple_click")},
    "volume_levels":[_volume_converter({"volume_level":i/100}) for i in range(101)],
    "volume":_volume_converter({"volume_level":0.458}),
    "vacuum":_SBER_CMD_TO_HA_SERVICE,
    "current":to_sber_energy_value("current","1.25","A",category="socket"),
    "executed":sorted(executed),
    "catalog":{key:getattr(_generated,key) for key in _generated.__all__},
},default=sorted))
"""
)


def run(path: Path, probe: str) -> dict[str, Any]:
    proc = subprocess.run(
        [path.resolve() / ".venv/bin/python", "-B", "-c", probe],
        cwd=path,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode:
        raise SystemExit(proc.stderr)
    return dict(json.loads(proc.stdout))


def check(label: str, actual: object, expected: object) -> None:
    if actual != expected:
        raise SystemExit(f"{label} mismatch: {actual!r} vs {expected!r}")


def check_usage(profile: str, executed: list[str], required: set[str]) -> None:
    """Reject matching numerical results produced by a local duplicate."""
    if missing := required.difference(executed):
        raise SystemExit(f"{profile} did not call: {', '.join(sorted(missing))}")
    print(f"{profile} mapper calls verified: {', '.join(sorted(required))}")


def check_catalog(actual: dict[str, Any]) -> None:
    """Compare every public generated constant, ignoring only the extraction timestamp."""
    expected = json.loads(
        json.dumps({key: getattr(_generated, key) for key in _generated.__all__}, default=sorted)
    )
    names = (expected.keys() | actual.keys()) - {"SPEC_GENERATED_AT"}
    differences = [
        name
        for name in sorted(names)
        if name not in actual or name not in expected or actual[name] != expected[name]
    ]
    if differences:
        raise SystemExit("Generated tables differ: " + ", ".join(differences))
    print(f"Verified {len(names)} generated constants")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    parser.add_argument("bridge", type=Path)
    parser.add_argument("--check-usage", action="store_true", help="Require actual mapper calls")
    parser.add_argument("--check-catalog", action="store_true", help="Compare generated tables")
    args = parser.parse_args()
    gw, bridge = run(args.home, GATEWAY), run(args.bridge, BRIDGE)
    if args.check_catalog:
        check_catalog(bridge["catalog"])
    if args.check_usage:
        check_usage(
            "Gateway",
            gw["executed"],
            {
                "categories.resolve_category",
                "gateway_light.light_command",
                "gateway_light.LightConfig.profile",
                "gateway_state.merge_readings",
                "gateway_state.primary_state",
                "gateway_state.select_features",
                "gateway_registry.applies",
                "gateway_entities.map_device_to_entities",
                "gateway_entities.resolve_device_category",
                "gateway_profiles.primary_profile",
                "gateway_profiles.feature_profile",
                "records.stereo_source",
                "records.index_pairs",
                "gateway_openings.cover_state_from_device",
                "gateway_light.light_state_from_device",
                "gateway_climate.ClimateConfig.read_device",
                "gateway_openings.gateway_opening_profile",
                "capabilities.DeviceProfile.action",
                "staros.map_settings_screen_to_entities",
                "gateway_commands.GatewayCommands.cover_position",
                "gateway_commands.GatewayCommands.cover_stop",
                "gateway_commands.GatewayCommands.tv_volume",
                "gateway_commands.GatewayCommands.humidifier_set_humidity",
                "gateway_commands.GatewayCommands.vacuum",
                "media.volume_percent",
                "gateway_climate.mode_command",
                "gateway_climate.ClimateConfig.profile",
                "gateway_values.IntegerScaleCodec.to_ha",
            },
        )
        check_usage(
            "C2C",
            bridge["executed"],
            {
                "c2c_light.ColorConverter.ha_to_sber_hsv",
                "c2c_light.LightSnapshot.profile",
                "c2c_light.LinearConverter.ha_to_sber",
                "modes.work_state",
                "c2c_climate.ClimateSnapshot.profile",
                "c2c_controls.map_event_type",
                "openings.opening_profile",
                "capabilities.DeviceProfile.describe",
                "capabilities.DeviceProfile.action",
                "capabilities.DeviceProfile.read",
                "c2c_measurements.to_mmhg",
                "c2c_controls.volume_from_attributes",
                "media.volume_percent",
                "modes.FanModes.read",
                "modes.percentage_to_speed",
            },
        )
    lamp = Device.light()
    ac = Device.climate()
    for profile, expected, codec, climate in [
        (
            "Gateway",
            gw,
            GatewayCodec(lamp, light_scale=LightScale(brightness=(100, 900))),
            GatewayCodec(ac),
        ),
        ("C2C", bridge, C2CCodec(lamp), C2CCodec(ac)),
    ]:
        for i in range(1, 256):
            check(
                f"{profile} brightness {i}",
                codec.encode(Feature("light_brightness", i)),
                expected["brightness"][i - 1],
            )
        check(
            profile + " colour",
            codec.encode(Feature("light_colour", HSV(120, 50, 128))),
            expected["colour"],
        )
        check(
            profile + " HVAC",
            climate.encode(Feature("hvac_work_mode", HVACMode.COOL)),
            expected["mode"],
        )
    temperatures = [C2CCodec(ac).encode(Feature("temperature", t)) for t in (24.5, 24.59, -3.27)]
    check("C2C temperature", temperatures, bridge["temperature"])
    reading = GatewayCodec(Device.socket()).decode(
        {"key": "current", "type": "INTEGER", "integer_value": 1250}
    )
    check("Gateway current", reading.value, gw["current"])
    check(
        "C2C current",
        C2CCodec(Device.socket()).encode(reading)["value"]["integer_value"],
        str(bridge["current"]),
    )
    fan = HomeAssistantMapper(Device.for_category("hvac_fan"), fan_percentage=True)
    check(
        "Fan speed",
        [fan.from_service("set_percentage", {"percentage": i})[0].value for i in range(1, 101)],
        bridge["speeds"],
    )
    sensor = HomeAssistantMapper(Device.for_category("sensor_temp"))
    check(
        "Pressure",
        sensor.read_entity("air_pressure", "1013.25", {"unit_of_measurement": "hPa"}),
        Feature("air_pressure", bridge["pressure"]),
    )
    events = HomeAssistantMapper(Device.for_category("scenario_button"))
    for name, value in bridge["presses"].items():
        check(
            name,
            events.from_event("button_event", name),
            Feature("button_event", value) if value else None,
        )
    vac = HomeAssistantMapper(Device.for_category("vacuum_cleaner"))
    for key, service in bridge["vacuum"].items():
        check(key, vac.to_services([Feature("vacuum_cleaner_command", key)])[0].service, service)
    tv = HomeAssistantMapper(Device.for_category("tv"))
    vol = tv.from_service("volume_set", {"volume_level": 0.458})[0]
    for domain in ("valve", "cover"):
        check(
            f"{domain} positions",
            bridge[domain],
            [[i, f"set_{domain}_position", i] for i in range(101)],
        )
    check("TV Gateway 0–100%", gw["volume_levels"], list(range(101)))
    check("TV C2C 0–100%", bridge["volume_levels"], list(range(101)))
    check("TV volume", vol.value, bridge["volume"])
    commands = [
        ("curtain", Feature("open_percentage", 65)),
        ("gate", Feature("open_set", "stop")),
        ("tv", Feature("volume", "-")),
        ("tv", vol),
        ("hvac_humidifier", Feature("hvac_humidity_set", 50)),
        ("vacuum_cleaner", Feature("vacuum_cleaner_command", "return_to_dock")),
    ]
    for (category, feature), packet in zip(commands, gw["commands"], strict=True):
        check(
            category,
            GatewayCodec(Device.for_category(category)).encode_command([feature])[0],
            packet,
        )
    print(
        "OK: 510 brightness levels, HSV, cooling, temperature, current, 100 fan speeds, pressure, buttons, 202 valve/cover positions, TV, humidifier and vacuum"
    )


if __name__ == "__main__":
    main()
