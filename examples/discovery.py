"""Run offline on synthetic Gateway, StarOS, mDNS and Home Assistant records."""

from sberhome_mapper import Feature
from sberhome_mapper.codecs import C2CCodec, GatewayCodec
from sberhome_mapper.discovery import discover
from sberhome_mapper.ha import HomeAssistantMapper

speakers = discover(
    [
        {
            "serial_number": "demo-1",
            "image_set_type": "dt_boom_r2_dark_blue_s",
            "full_categories": [{"slug": "default"}],
            "reported_state": [{"key": "zigbee_ready", "bool_value": False}],
        },
        {"serial_number": "demo-2", "image_set_type": "dt_sberbox_time_m"},
        {"serial_number": "demo-3", "image_set_type": "dt_portal_v2"},
    ],
    staros=[{"serialNumber": "demo-1", "product": "sberboom-r2"}],
    mdns=[{b"id": b"demo-1", b"type": b"sberboom-r2"}],
)
for identity in speakers:
    print(
        identity.kind, identity.model or "модель неизвестна", identity.sources, identity.conflicts
    )

cover = HomeAssistantMapper.from_ha("cover", {"device_class": "curtain", "current_position": 40})
commands = cover.from_service("stop_cover", {})
gateway = GatewayCodec(cover.device)
c2c = C2CCodec(cover.device)
print("Gateway", gateway.encode_command(commands))
print("C2C", c2c.encode_command(commands))
print("HA", cover.to_services(gateway.decode_command(gateway.encode_command(commands))))

socket = HomeAssistantMapper.from_ha("switch", {"device_class": "outlet"}, linked=["child_lock"])
print(socket.to_services([Feature("child_lock", True)]))
