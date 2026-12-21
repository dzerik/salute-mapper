"""Install immutable wheel members for self-contained, private HACS packages."""

import argparse
import hashlib
import json
import re
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile

TARGETS = {
    "home": (
        "sberhome",
        (
            "origin",
            "products",
            "categories",
            "discovery",
            "records",
            "gateway_light",
            "gateway_values",
            "gateway_climate",
            "media",
            "capabilities",
            "gateway_openings",
            "gateway_commands",
            "gateway_registry",
            "gateway_state",
            "gateway_profiles",
            "gateway_entities",
            "staros",
        ),
    ),
    "bridge": (
        "sber_mqtt_bridge",
        (
            "links",
            "errors",
            "modes",
            "c2c_light",
            "c2c_climate",
            "media",
            "c2c_controls",
            "capabilities",
            "openings",
            "enum_matcher",
            "c2c_measurements",
        ),
    ),
    "sboom": ("sboom_ha", ("products",)),
}

TABLES = (
    "__init__",
    "category_features",
    "conditional_features",
    "feature_labels",
    "feature_types",
    "narrowing",
    "obligatory_features",
    "protocol_limits",
    "reference_values",
    "usage_modes",
    "value_envelope",
)


def spec_files(target: str) -> tuple[str, ...]:
    """The Gateway only needs category names. Bridge also validates C2C messages."""
    if target == "home":
        return ("_generated/category_features.py",)
    if target == "bridge":
        return (
            "__init__.py",
            "py.typed",
            "validation.py",
            "sber_models.py",
            "ranges.py",
            "spec.py",
            "catalog.json",
            "sber_full_spec.json",
            *(f"_generated/{name}.py" for name in TABLES),
        )
    return ()


def read_wheel(
    path: Path, package: str, members: tuple[str, ...]
) -> tuple[str, str | None, dict[str, bytes]]:
    """Read allowlisted paths, rejecting ambiguous files and unrelated distributions."""
    with ZipFile(path) as archive:
        names = archive.namelist()
        metadata = [n for n in names if n.endswith(".dist-info/METADATA")]
        if len(metadata) != 1 or len(names) != len(set(names)):
            raise ValueError(f"{path}: ambiguous wheel")
        meta = BytesParser().parsebytes(archive.read(metadata[0]))
        if meta.get("Name", "").replace("-", "_") != package or not meta.get("Version"):
            raise ValueError(f"{path}: expected {package}")
        requirements = meta.get_all("Requires-Dist", [])
        pin = next(
            (
                match[1]
                for req in requirements
                if (match := re.fullmatch(r"salute-c2c-spec\s*==\s*(\S+)", req))
            ),
            None,
        )
        files = {}
        for member in members:
            name = f"{package}/{member}"
            if name not in names:
                raise ValueError(f"{path}: missing {name}")
            files[member] = archive.read(name)
        return str(meta["Version"]), pin, files


def install(target: str, root: Path, mapper: Path, spec: Path | None, *, check: bool) -> bool:
    """Verify the complete input pair before touching a single destination file."""
    domain, modules = TARGETS[target]
    component = root / "custom_components" / domain
    manifest = component / "manifest.json"
    if not manifest.is_file() or json.loads(manifest.read_text()).get("domain") != domain:
        raise ValueError(f"Missing integration: {component}")
    version, pin, body = read_wheel(mapper, "salute_mapper", tuple(f"{m}.py" for m in modules))
    packages = {"_salute_mapper": (version, body)}
    if required := spec_files(target):
        if not spec:
            raise ValueError(f"{target} requires --spec-wheel")
        actual, _, data = read_wheel(spec, "salute_c2c_spec", required)
        if pin != actual:
            raise ValueError(f"C2C version mismatch: wheel needs {pin}, got {actual}")
        packages["_salute_c2c_spec"] = (actual, data)

    files: dict[Path, bytes] = {}
    stale = list(component.glob("_mapper_*.py"))
    for package, (release, contents) in packages.items():
        dest = component / package
        for member, content in contents.items():
            files[dest / member] = content
        receipt = {
            "package": package.removeprefix("_").replace("_", "-"),
            "version": release,
            "files": {name: hashlib.sha256(block).hexdigest() for name, block in contents.items()},
        }
        files[dest / "WHEEL.json"] = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
        # The integration owns the package entry points for the selected subset.
        adapters = {"__init__.py"} if package == "_salute_mapper" else set()
        if package == "_salute_c2c_spec" and target == "home":
            adapters = {"__init__.py", "_generated/__init__.py"}
        if package == "_salute_c2c_spec" and target == "bridge":
            adapters.add("_generated/.ruff.toml")
        stale.extend(
            p
            for p in dest.rglob("*")
            if p.is_file()
            and not {"__pycache__", ".ruff_cache"}.intersection(p.parts)
            and p not in files
            and p.relative_to(dest).as_posix() not in adapters
        )
    if stale:
        for path in stale:
            print(f"Unexpected file: {path}")
        return False
    for path in files:
        if path.resolve() != component.resolve() / path.relative_to(component):
            raise ValueError(f"Refusing a symlink: {path}")
    ok = True
    for path, block in files.items():
        if path.is_file() and path.read_bytes() == block:
            continue
        if check:
            print(f"Out of date: {path}")
            ok = False
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(block)
    return ok


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in TARGETS:
        parser.add_argument(f"--{name}", type=Path)
    parser.add_argument("--mapper-wheel", type=Path, required=True)
    parser.add_argument("--spec-wheel", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    roots = {k: getattr(args, k) for k in TARGETS if getattr(args, k)}
    if not roots:
        parser.error("Provide at least one integration checkout")
    try:
        for name, root in roots.items():
            if not install(name, root, args.mapper_wheel, args.spec_wheel, check=args.check):
                raise SystemExit(1)
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
