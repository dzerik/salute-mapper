"""Синтетические данные. Сетевые запросы и вызовы сервисов не выполняются."""

from sberhome_mapper import Device, Feature
from sberhome_mapper.codecs import C2CCodec, GatewayCodec
from sberhome_mapper.ha import HomeAssistantMapper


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
    print("Состояние HA", ha.as_state(state))
    print("Состояние C2C", c2c.encode_state(state))
    print("Режимы модели", c2c.model()["allowed_values"]["hvac_air_flow_power"])

    requested = ha.from_service("set_hvac_mode", {"hvac_mode": "cool"})
    print("Команда Gateway", gateway.encode_command(requested))
    incoming = c2c.encode_command([Feature("hvac_air_flow_power", "quiet")])
    print("План вызовов HA", ha.to_services(c2c.decode_command(incoming)))

    lamp = Device.light()
    dim = Feature("light_brightness", 128)
    wire = C2CCodec(lamp).encode(dim)
    print("Яркость C2C", wire)
    print("Яркость Gateway", GatewayCodec(lamp).encode(C2CCodec(lamp).decode(wire)))

    socket = Device.socket()
    report = GatewayCodec(socket).read_reported(
        [
            {"key": "cur_current", "type": "INTEGER", "integer_value": "1250"},
            {"key": "extra", "type": "BOOL", "bool_value": False},
        ]
    )
    print("Ток в амперах", report.features[0].value)
    print("Пропущенные атрибуты", report.skipped)


if __name__ == "__main__":
    main()
