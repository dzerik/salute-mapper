"""Common envelope checks for both protocols."""

from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from typing import Any

from ..models import Device, Feature, MappingError

type Packet = dict[str, Any]
type Payload = tuple[str, object]


def unpack(payload: Mapping[str, Any]) -> Payload:
    kind = payload.get("type")
    if not isinstance(kind, str):
        raise MappingError("Missing or invalid type")
    field = kind.lower() + "_value"
    if {k for k in payload if isinstance(k, str) and k.endswith("_value")} != {field}:
        raise MappingError(f"Expected exactly {field}")
    return kind, payload[field]


def pack(kind: str, value: object) -> Packet:
    return {"type": kind, kind.lower() + "_value": value}


class Codec(ABC):
    def __init__(self, device: Device):
        self.device = device

    def encode(self, feature: Feature) -> Packet:
        self.device.validate(feature)
        return self._encode(feature)

    def decode(self, packet: Mapping[str, Any]) -> Feature:
        if not isinstance(packet, Mapping):
            raise MappingError("Expected an attribute object")
        key = packet.get("key")
        if not isinstance(key, str) or key not in self.device.features:
            raise MappingError(f"Unsupported feature {key!r}")
        feature = self._decode(key, packet)
        self.device.validate(feature)
        return feature

    @abstractmethod
    def _encode(self, feature: Feature) -> Packet: ...

    @abstractmethod
    def _decode(self, key: str, packet: Mapping[str, Any]) -> Feature: ...

    def encode_event(self, feature: Feature) -> Packet:
        if feature.key not in self.device.events:
            raise MappingError(f"{feature.key}: not an event")
        return self.encode(feature)

    def decode_event(self, packet: Mapping[str, Any]) -> Feature:
        feature = self.decode(packet)
        if feature.key not in self.device.events:
            raise MappingError(f"{feature.key}: not an event")
        return feature

    def _command(self, feature: Feature) -> Packet:
        return self._encode(feature)

    def _checked_command(self, features: Iterable[Feature]) -> tuple[Feature, ...]:
        return self.device.checked(features, command=True)

    def encode_command(self, features: Iterable[Feature]) -> list[Packet]:
        return [self._command(f) for f in self._checked_command(features)]

    def decode_command(self, packets: Iterable[Mapping[str, Any]]) -> tuple[Feature, ...]:
        return self._checked_command(map(self.decode, packets))

    def encode_state(self, features: Iterable[Feature]) -> list[Packet]:
        return [self._encode(f) for f in self.device.checked(features, command=False)]

    def decode_state(self, packets: Iterable[Mapping[str, Any]]) -> tuple[Feature, ...]:
        return self.device.checked(map(self.decode, packets), command=False)
