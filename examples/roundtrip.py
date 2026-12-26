"""Offline round trip with synthetic device data."""

from salute_mapper import Device, Feature
from salute_mapper.codecs import C2CCodec, GatewayCodec
from salute_mapper.ha import HomeAssistantMapper


def main() -> None:
    ac = Device.climate(
        fan_modes=("Auto", "LOW", "High"), presets=("Boost", "Sleep"), target=(16, 30, 1)
    )
    ha = HomeAssistantMapper(ac)
    gateway = GatewayCodec(ac)
    c2c = C2CCodec(ac)

    state = ha.read(
        "cool",
        {"temperature": 22, "current_temperature": 24.5, "fan_mode": "LOW", "preset_mode": "Boost"},
    )
    print("HA state", ha.as_state(state))
    print("C2C state", c2c.encode_state(state))
    print("Supported modes", c2c.model()["allowed_values"]["hvac_air_flow_power"])

    requested = ha.from_service("set_hvac_mode", {"hvac_mode": "cool"})
    print("Gateway command", gateway.encode_command(requested))
    incoming = c2c.encode_command([Feature("hvac_air_flow_power", "quiet")])
    print("HA service plan", ha.to_services(c2c.decode_command(incoming)))

    lamp = Device.light()
    dim = Feature("light_brightness", 128)
    wire = C2CCodec(lamp).encode(dim)
    print("C2C brightness", wire)
    print("Gateway brightness", GatewayCodec(lamp).encode(C2CCodec(lamp).decode(wire)))

    socket = Device.socket()
    report = GatewayCodec(socket).read_reported(
        [
            {"key": "cur_current", "type": "INTEGER", "integer_value": "1250"},
            {"key": "extra", "type": "BOOL", "bool_value": False},
        ]
    )
    print("Current in amperes", report.features[0].value)
    print("Skipped attributes", report.skipped)


if __name__ == "__main__":
    main()
