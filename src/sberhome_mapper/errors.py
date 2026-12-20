"""Exceptions shared by the pure mapping modules."""

from __future__ import annotations


class MappingError(ValueError):
    """The input cannot be represented by this device or protocol."""
