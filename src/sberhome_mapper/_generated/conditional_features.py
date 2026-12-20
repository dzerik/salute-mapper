"""AUTO-GENERATED from schemas/sber_full_spec.json.

DO NOT EDIT BY HAND.  Regenerate with:

    python tools/codegen.py

Source: https://developers.sber.ru/docs/ru/smarthome/c2c
Spec generated at: 2026-12-20T14:11:19.615542+00:00
"""

from __future__ import annotations

CATEGORY_CONDITIONAL_FEATURES: dict[str, frozenset[str]] = {
    "curtain": frozenset({"open_percentage", "open_set"}),
    "gate": frozenset({"open_percentage", "open_set"}),
    "sensor_air": frozenset(
        {"co2", "hcho_float", "humidity", "pm10", "pm1_0", "pm2_5", "temperature", "tvoc_float"}
    ),
    "sensor_temp": frozenset({"humidity", "temperature"}),
    "valve": frozenset({"open_percentage", "open_set"}),
    "window_blind": frozenset({"open_percentage", "open_set"}),
}
"""Features marked conditionally obligatory (``✔︎*``) per category.

Sber footnotes these as "at least one of" groups: a gate must describe
*some* way to open (``open_percentage`` or ``open_set`` or both), an air
sensor must report *some* measurement.  Declaring none of them is as
fatal as omitting a strictly obligatory feature — the cloud drops the
device — yet the strict :data:`CATEGORY_OBLIGATORY_FEATURES` table
cannot express it, which is why this second table exists.

Only categories that actually carry a group are listed; the absence of
a key means "no conditional group", not "empty group".

The check belongs on the device's **declared features**, not on a state
payload: command-only members such as ``open_set`` hold no state and
never appear in a publish (see the Sber page for ``open_set``: "Не
хранит состояние устройства")."""


CATEGORY_ANY_OF_GROUPS: dict[str, tuple[frozenset[str], ...]] = {
    "curtain": (frozenset(["open_percentage", "open_set"]),),
    "gate": (frozenset(["open_percentage", "open_set"]),),
    "scenario_button": (
        frozenset(
            [
                "button_10_event",
                "button_1_event",
                "button_2_event",
                "button_3_event",
                "button_4_event",
                "button_5_event",
                "button_6_event",
                "button_7_event",
                "button_8_event",
                "button_9_event",
                "button_bottom_left_event",
                "button_bottom_right_event",
                "button_event",
                "button_left_event",
                "button_right_event",
                "button_top_left_event",
                "button_top_right_event",
            ]
        ),
    ),
    "sensor_air": (
        frozenset(
            ["co2", "hcho_float", "humidity", "pm10", "pm1_0", "pm2_5", "temperature", "tvoc_float"]
        ),
    ),
    "sensor_temp": (frozenset(["humidity", "temperature"]),),
    "valve": (frozenset(["open_percentage", "open_set"]),),
    "window_blind": (frozenset(["open_percentage", "open_set"]),),
}
"""At least one member of each group must be declared, including prose-only rules."""
