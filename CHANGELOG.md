# Changelog

## 1.5.0

* Match MQTT exports by controller and entity even when multiple devices share a name.
* Skip StarCast volume controls when the settings screen has no volume reading.

* Preserve fractional socket and relay readings from Gateway. Use the reported
  numeric type when device metadata disagrees and ignore desired values for
  these read-only measurements. Outbound C2C units and types are unchanged.

## 1.4.2

* Map device capabilities, states and commands between Home Assistant, Gateway and C2C.
* Resolve categories and identify speakers using device metadata.
* Expose StarOS settings, equalizer profiles and stereo topology as plain Python data.
