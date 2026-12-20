"""Rebuild the packaged protocol facts from the verified Sber bridge snapshot."""

import argparse
import json
from pathlib import Path
from typing import Any

TARGET = Path(__file__).resolve().parents[1] / "src/sberhome_mapper/catalog.json"


def project(spec: dict[str, Any]) -> dict[str, Any]:
    functions = spec["functions"]
    categories = spec["categories"]
    if not functions or not categories:
        raise ValueError("Empty catalog")
    result = {}
    for key, f in functions.items():
        usage = f["usage_mode"]
        if usage not in {"state_read_only", "state_read_write", "command_only", "event_only"}:
            raise ValueError(f"{key}: unknown usage")
        entry = {"type": f["type"], "usage": usage, "narrowing": f.get("narrowing")}
        if f["type"] in ("INTEGER", "FLOAT"):
            low, high = map(float, f["range"].split(","))
            if not low <= high or f.get("step", 1) <= 0:
                raise ValueError(f"{key}: invalid range or step")
            entry.update(bounds=[low, high], step=f.get("step"))
        if f["type"] == "ENUM":
            if f.get("enum_values"):
                entry["values"] = f["enum_values"]
            elif key in ("unlock", "reject_call"):
                entry["example"] = f["state_example"]["value"]["enum_value"]
            else:
                raise ValueError(f"{key}: missing vocabulary")
        result[key] = entry
    groups = {}
    for name, cat in categories.items():
        fields = set(cat["all_features"])
        if not fields or not fields <= functions.keys() or cat["conditional_unresolved"]:
            raise ValueError(f"{name}: incomplete category")
        if not set(cat["obligatory"] + cat["conditional"]) <= fields or any(
            not group or not set(group) <= fields for group in cat["conditional_any_of"]
        ):
            raise ValueError(f"{name}: invalid required features")
        groups[name] = dict(
            features=sorted(fields),
            required=cat["obligatory"],
            conditional=cat["conditional"],
            any_of=cat["conditional_any_of"],
        )
    return dict(
        source=spec["source"],
        generated_at=spec["generated_at"],
        functions=result,
        categories=groups,
        colour_ranges=spec["protocol"]["colour_ranges"],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    facts = project(json.loads(args.snapshot.read_text(encoding="utf-8")))
    text = json.dumps(facts, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.check:
        if TARGET.read_text(encoding="utf-8") != text:
            raise SystemExit("Packaged catalog differs from the snapshot")
    else:
        temp = TARGET.with_suffix(".tmp")
        temp.write_text(text, encoding="utf-8")
        temp.replace(TARGET)


if __name__ == "__main__":
    main()
