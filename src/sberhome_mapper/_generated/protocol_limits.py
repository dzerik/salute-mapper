"""AUTO-GENERATED from schemas/sber_full_spec.json.

DO NOT EDIT BY HAND.  Regenerate with:

    python tools/codegen.py

Source: https://developers.sber.ru/docs/ru/smarthome/c2c
Spec generated at: 2026-12-20T14:11:19.615542+00:00
"""

from __future__ import annotations

STRUCTURE_FIELDS: dict[str, dict[str, tuple[str, bool, bool]]] = {
    "allowed_values": {
        "allowed_values": ("map<string, object>", True, False),
        "enum_values": ("object", False, True),
        "float_values": ("object", False, True),
        "func_name": ("string", True, False),
        "integer_values": ("object", False, True),
        "type": ("string", True, False),
    },
    "common_error": {
        "code": ("integer", True, False),
        "details": ("list<string>", False, False),
        "message": ("string", True, False),
    },
    "device": {
        "default_name": ("string", True, False),
        "groups": ("list<string>", False, False),
        "home": ("string", False, False),
        "hw_version": ("string", False, False),
        "id": ("string", True, False),
        "model": ("<object>", True, False),
        "model_id": ("string", True, False),
        "name": ("string", True, False),
        "parent_id": ("string", False, False),
        "partner_meta": ("<object>", False, False),
        "room": ("string", False, False),
        "sw_version": ("string", False, False),
    },
    "error": {
        "code": ("integer", True, False),
        "id": ("string", True, False),
        "message": ("string", True, False),
    },
    "model": {
        "allowed_values": ("map<string, object>", False, False),
        "category": ("string", True, False),
        "description": ("string", False, False),
        "features": ("list<string>", True, False),
        "hw_version": ("string", False, False),
        "id": ("string", True, False),
        "manufacturer": ("string", True, False),
        "model": ("string", True, False),
        "sw_version": ("string", False, False),
    },
    "state": {
        "key": ("string", True, False),
        "value": ("object", True, False),
    },
    "value": {
        "bool_value": ("boolean", False, False),
        "colour_value": ("colour", False, False),
        "enum_value": ("string", False, False),
        "float_value": ("number", False, False),
        "integer_value": ("string", False, False),
        "string_value": ("string", False, False),
        "type": ("string", True, False),
    },
}
"""Structure field → (wire type, required, conditional) per Sber documentation."""


MODEL_REQUIRED_FIELDS: frozenset[str] = frozenset(
    {"category", "features", "id", "manufacturer", "model"}
)
"""Fields the ``model`` structure marks ✔︎ obligatory.

A model missing one of these is rejected whole, taking every device
that references it along."""


MODEL_FIELDS: frozenset[str] = frozenset(
    {
        "allowed_values",
        "category",
        "description",
        "features",
        "hw_version",
        "id",
        "manufacturer",
        "model",
        "sw_version",
    }
)
"""Every field the ``model`` structure documents, required or not.

Note what is *not* here: ``dependencies``.  The bridge sends it, no Sber
page mentions it, and our own models are ``extra="forbid"`` — if the
cloud reasons the same way, that field is a silent rejection waiting to
happen."""


DEVICE_REQUIRED_FIELDS: frozenset[str] = frozenset(
    {"default_name", "id", "model", "model_id", "name"}
)
"""Fields the ``device`` structure marks ✔︎ obligatory.

Read this one with care: the page marks **both** ``model_id`` and
``model`` obligatory while the ``model`` row itself says "указывается,
только если не задан model_id".  Both cannot hold, so this set is not
usable as a plain "all of these must be present" check — the bridge
sends an inline ``model`` and no ``model_id``, matching the examples on
all 29 category pages."""


DEVICE_FIELDS: frozenset[str] = frozenset(
    {
        "default_name",
        "groups",
        "home",
        "hw_version",
        "id",
        "model",
        "model_id",
        "name",
        "parent_id",
        "partner_meta",
        "room",
        "sw_version",
    }
)
"""Every field the ``device`` structure documents.

``nicknames``, which the bridge sends, is absent here — same exposure as
``dependencies`` on the model side."""


STATE_REQUIRED_FIELDS: frozenset[str] = frozenset({"key", "value"})
"""Fields of one ``state`` entry: ``key`` and ``value``, both required."""


ALLOWED_VALUES_CONDITIONAL_FIELDS: frozenset[str] = frozenset(
    {"enum_values", "float_values", "integer_values"}
)
"""The ✔︎* rows of ``allowed_values``: exactly one of these per entry.

Which one is decided by the entry's ``type`` — ``integer_values`` for
INTEGER, ``float_values`` for FLOAT, ``enum_values`` for ENUM."""


ALLOWED_VALUES_REQUIRED_FIELDS: dict[str, frozenset[str]] = {
    "enum_values": frozenset(["values"]),
    "float_values": frozenset(["max", "min"]),
    "integer_values": frozenset(["max", "min", "step"]),
}
"""Required keys inside each type-specific allowed_values object."""


PARTNER_META_MAX_CHARS: int | None = 1024
"""Maximum length of ``partner_meta`` in its JSON form.

The only numeric limit in the entire C2C reference: Sber writes
"Максимально допустимое количество символов в JSON-представлении
объекта partner_meta — 1024".  ``None`` means the sentence stopped
parsing, which is a scraper problem, not permission to send
more."""


SBER_ERROR_CODES: dict[int, str] = {
    400: "ошибка валидации запроса",
    401: "ошибка авторизации",
    403: "ошибка проверки токена",
    500: "внутренняя ошибка системы",
    503: "сервер недоступен",
}
"""Error codes Sber may return, with its own wording.

401 and 403 mean "the credentials are wrong"; 400 means "the
payload is wrong"; 500/503 mean "try later".  The bridge
currently logs the raw error body as one truncated string, so
these three very different situations look identical to the
user."""
