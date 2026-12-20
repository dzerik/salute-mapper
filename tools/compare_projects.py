"""Compare offline calculations with two trusted local checkouts in their own venvs."""

import argparse
import json
import subprocess
from pathlib import Path
from typing import Any

from sberhome_mapper import HSV, Device, Feature, HVACMode
from sberhome_mapper.codecs import C2CCodec, GatewayCodec, LightScale

GATEWAY = """
import json
from homeassistant.components.climate import HVACMode
from custom_components.sberhome.sbermap.transform.climate_helpers import (
    build_climate_set_hvac_mode_command, climate_config_for
)
from custom_components.sberhome.sbermap.transform.feature_specs import FEATURE_SPECS
from custom_components.sberhome.sbermap.transform.lights import LightConfig,build_light_command

cfg=LightConfig(brightness_range=(100,900), has_brightness=True,has_colour=True)
def light(i,hs=None):
    return {f.key:f.to_dict() for f in build_light_command(
        cfg,"test",is_on=True,brightness=i,hs_color=hs)}
print(json.dumps({
    "brightness":[light(i)["light_brightness"] for i in range(1,256)],
    "colour":light(128,(120,50))["light_colour"],
    "mode":build_climate_set_hvac_mode_command(
        device_id="test",hvac_mode=HVACMode.COOL,config=climate_config_for("hvac_ac"))[-1].to_dict(),
    "current":FEATURE_SPECS["current"].codec.to_ha(1250),
}))
"""

BRIDGE = """
import json
from tests.hacs.test_devices_climate import ENTITY_DATA as ac_data,ClimateEntity,_make_ha_state as climate
from tests.hacs.test_devices_light import ENTITY_DATA as lamp_data,LightEntity,_make_ha_state as light
from custom_components.sber_mqtt_bridge.devices.utils.electrical import to_sber_energy_value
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
    "current":to_sber_energy_value("current","1.25","A",category="socket"),
}))
"""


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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    parser.add_argument("bridge", type=Path)
    args = parser.parse_args()
    gw, bridge = run(args.home, GATEWAY), run(args.bridge, BRIDGE)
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
    print("OK: 510 brightness levels, HSV, cooling, temperature and current")


if __name__ == "__main__":
    main()
