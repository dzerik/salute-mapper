"""Resolved device capabilities and readings, independent of HA and transport DTOs."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from math import isclose, isfinite
from typing import Any


@dataclass(frozen=True, slots=True)
class ServiceCall:
    """A service invocation to be executed by the host integration."""

    domain: str
    service: str
    data: dict[str, object]
    target: str | None = None


@dataclass(frozen=True, slots=True)
class Property:
    """A supported observation. A missing reading does not remove its declaration."""

    key: str
    value: str | int | float | bool | tuple[float, ...] | None
    options: tuple[str, ...] = ()
    retrievable: bool = True
    reportable: bool = True
    limits: tuple[int, int, int] | None = None


@dataclass(frozen=True, slots=True)
class Capability[Plan]:
    """An available control with its actual parameters and action."""

    key: str
    plan: Callable[[Any], Plan | None]
    options: tuple[str, ...] = ()
    limits: tuple[float, float, float] | None = None

    def action(self, value: object) -> Plan | None:
        """Reject commands outside the advertised vocabulary or numeric grid."""
        if self.options and (not isinstance(value, str) or value not in self.options):
            return None
        if self.limits is not None:
            low, high, step = self.limits
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not low <= value <= high
                or step <= 0
            ):
                return None
            if isinstance(step, float):
                # Decimal steps such as 0.1 are inexact in binary floating point.
                ticks = (value - low) / step
                if not isfinite(ticks) or not isclose(
                    ticks, round(ticks), rel_tol=0.0, abs_tol=1e-8
                ):
                    return None
            elif type(value) is not int or (value - low) % step:
                return None
        return self.plan(value)


@dataclass(frozen=True, slots=True)
class DeviceProfile[Plan]:
    """A control may also have a reading, with the same protocol key."""

    capabilities: tuple[Capability[Plan], ...]
    properties: tuple[Property, ...]

    def describe(self) -> tuple[str, ...]:
        """Return each supported key once, including command-only controls."""
        controls = [c.key for c in self.capabilities]
        return tuple(dict.fromkeys([*controls, *(p.key for p in self.properties)]))

    def read(self, *, report: bool = False) -> dict[str, Any]:
        """Return available readings for a query or a state notification."""
        return {
            p.key: p.value
            for p in self.properties
            if p.value is not None and (p.reportable if report else p.retrievable)
        }

    def action(self, key: str, value: object) -> Plan | None:
        """Resolve only controls selected for this device."""
        for capability in self.capabilities:
            if capability.key == key:
                return capability.action(value)
        return None

    @property
    def choices(self) -> dict[str, tuple[str, ...]]:
        return {p.key: p.options for p in self.properties if p.options} | {
            c.key: c.options for c in self.capabilities if c.options
        }

    @property
    def limits(self) -> dict[str, tuple[float, float, float]]:
        return {p.key: p.limits for p in self.properties if p.limits is not None} | {
            c.key: c.limits for c in self.capabilities if c.limits is not None
        }
