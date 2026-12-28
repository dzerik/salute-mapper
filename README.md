# salute-mapper

[![CI](https://github.com/dzerik/salute-mapper/actions/workflows/ci.yml/badge.svg)](https://github.com/dzerik/salute-mapper/actions/workflows/ci.yml)

Convert smart home device states and commands between Home Assistant, Sber
Gateway and Sber Cloud-to-Cloud (C2C). This independent library uses plain
Python objects. It runs offline and requires no Home Assistant installation.

## Installation

Use Python 3.13 or later.

```bash
python -m pip install salute-mapper
```

## Translate a command

```python
from salute_mapper import Device, Feature
from salute_mapper.codecs import C2CCodec, GatewayCodec
from salute_mapper.ha import HomeAssistantMapper

ac = Device.climate(
    fan_modes=("Auto", "LOW", "High"), presets=("Boost", "Sleep"), target=(16, 30, 1)
)
ha = HomeAssistantMapper(ac)
c2c = C2CCodec(ac)
gateway = GatewayCodec(ac)

request = ha.from_service("set_hvac_mode", {"hvac_mode": "cool"})
print(gateway.encode_command(request))

message = c2c.encode_command([Feature("hvac_air_flow_power", "quiet")])
print(ha.to_services(c2c.decode_command(message)))
```

Use the modes and ranges reported by the device. The mapper produces a
service plan. Your application checks permissions and executes that plan.
Inspect `c2c.model()["allowed_values"]` for supported enumeration values.

## Read a report

```python
from salute_mapper import Device
from salute_mapper.codecs import GatewayCodec

report = GatewayCodec(Device.socket()).read_reported(
    [
        {"key": "cur_current", "type": "INTEGER", "integer_value": "1250"},
        {"key": "extra", "type": "BOOL", "bool_value": False},
    ]
)
assert report.features[0].value == 1.25
print(report.skipped)
```

Current is expressed in amperes. Gateway reports can contain fractional
volts and watts. The C2C encoder rounds them to whole volts and watts.
Check skipped attributes before
forwarding a partial report. Gateway and C2C use different units and value
formats. Decode the source before encoding for the target.

## Match MQTT exports

Call `ExportIndex.add` from `salute_mapper.origin` for each local entity with
its `known` flag, a distinct `bridge_id` per controller and an optional
`mqtt_login`. Call `index_hubs` with the Gateway snapshot before resolving
records by ID. A confirmed MQTT match requires a known export, a unique
controller and a child of its hub in the same namespace. Keep the index in
memory only. Encoded external IDs contain the controller login.

## Choose a profile

* `categories.resolve_category` prefers a known category slug, then matches
  image aliases and keywords. An unknown device can return `None`.
* `discovery.discover` combines supplied Gateway records with StarOS and
  mDNS metadata by unique serial number. A family match can leave the model
  unknown. Inspect conflicts before linking devices.
* `staros.map_settings_screen_to_entities` converts settings into switch,
  select and number descriptions. Keep the bands of an equalizer together
  when writing the setting.
* `FanModes` preserves the device's mode labels for commands. Confirm the
  supported modes before assigning a profile.

See the [round trip](https://github.com/dzerik/salute-mapper/blob/main/examples/roundtrip.py) and [speaker discovery](https://github.com/dzerik/salute-mapper/blob/main/examples/discovery.py)
examples for synthetic inputs and complete conversions. The C2C vocabulary
comes from [salute-c2c-spec](https://pypi.org/project/salute-c2c-spec/).

## Project information

[Changelog](https://github.com/dzerik/salute-mapper/blob/main/CHANGELOG.md) · [Contributing](https://github.com/dzerik/salute-mapper/blob/main/CONTRIBUTING.md) · [Support](https://github.com/dzerik/salute-mapper/blob/main/SUPPORT.md) · [Security](https://github.com/dzerik/salute-mapper/blob/main/SECURITY.md)

Released under the [MIT license](https://github.com/dzerik/salute-mapper/blob/main/LICENSE). See [legal notices](https://github.com/dzerik/salute-mapper/blob/main/LEGAL.md) for attribution.
