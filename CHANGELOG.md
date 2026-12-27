# Changelog

## 1.4.3

* Preserve fractional socket and relay readings from Gateway. Use the reported
  numeric type when device metadata disagrees and ignore desired values for
  these read-only measurements. Outbound C2C units and types are unchanged.

## 1.4.2

* Map device capabilities, states and commands between Home Assistant, Gateway and C2C.
* Resolve categories and identify speakers using device metadata.
* Expose StarOS settings, equalizer profiles and stereo topology as plain Python data.
