"""Stable logical identity shared by Gateway and native speakers."""

import hashlib
import json


def pair_digest(key: tuple[str, str]) -> str:
    """Keep beta IDs stable across changes to channels, roles and setup order."""
    return hashlib.sha256(json.dumps(sorted(key)).encode("utf-8")).hexdigest()[:24]
