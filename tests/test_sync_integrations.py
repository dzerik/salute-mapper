"""Only released wheel bytes may enter HACS packages."""

import json
from zipfile import ZipFile

import pytest

from tools import sync_integrations as sync


def wheel(tmp_path, package, paths, *, version="1.0", dependency=None):
    target = tmp_path / f"{package}-{version}-py3-none-any.whl"
    metadata = f"Metadata-Version: 2.3\nName: {package.replace('_', '-')}\nVersion: {version}\n"
    if dependency:
        metadata += f"Requires-Dist: salute-c2c-spec=={dependency}\n"
    with ZipFile(target, "w") as archive:
        archive.writestr(f"{package}-{version}.dist-info/METADATA", metadata)
        for path in paths:
            archive.writestr(f"{package}/{path}", f"# original {path}\n")
    return target


def project(tmp_path, domain):
    root = tmp_path / "custom_components" / domain
    root.mkdir(parents=True)
    (root / "manifest.json").write_text(json.dumps({"domain": domain}))
    return root


@pytest.mark.parametrize("target", ["home", "bridge", "sboom"])
def test_wheel_files_are_unmodified_and_check_is_read_only(tmp_path, target):
    domain, modules = sync.TARGETS[target]
    root = project(tmp_path, domain)
    mapper = wheel(
        tmp_path, "salute_mapper", [*(f"{m}.py" for m in modules), "unused.py"], dependency="1.0"
    )
    spec = None
    if target != "sboom":
        spec = wheel(tmp_path, "salute_c2c_spec", sync.spec_files(target))
    assert not sync.install(target, tmp_path, mapper, spec, check=True)
    assert sorted(root.iterdir()) == [root / "manifest.json"]
    assert sync.install(target, tmp_path, mapper, spec, check=False)
    if target == "bridge":
        config = root / "_salute_c2c_spec/_generated/.ruff.toml"
        config.write_text("line-length = 100\n")
        cache = config.parent / ".ruff_cache"
        cache.mkdir()
        (cache / "CACHEDIR.TAG").touch()
    assert sync.install(target, tmp_path, mapper, spec, check=True)
    assert not list(root.glob("_mapper_*.py"))
    assert not (root / "_salute_mapper/unused.py").exists()
    for module in modules:
        path = root / "_salute_mapper" / f"{module}.py"
        assert path.read_bytes() == f"# original {module}.py\n".encode()
    path.write_text("# user edit")
    assert not sync.install(target, tmp_path, mapper, spec, check=True)
    assert path.read_text() == "# user edit"
    assert sync.install(target, tmp_path, mapper, spec, check=False)
    (root / "_mapper_old.py").write_text("# stale")
    assert not sync.install(target, tmp_path, mapper, spec, check=True)


def test_wrong_or_incomplete_wheels_never_change_project(tmp_path):
    domain, modules = sync.TARGETS["home"]
    root = project(tmp_path, domain)
    mapper = wheel(tmp_path, "salute_mapper", [f"{m}.py" for m in modules], dependency="1.0")
    other = wheel(tmp_path, "salute_c2c_spec", sync.spec_files("home"), version="2.0")
    with pytest.raises(ValueError, match="version"):
        sync.install("home", tmp_path, mapper, other, check=False)
    partial = wheel(tmp_path, "salute_c2c_spec", [])
    with pytest.raises(ValueError, match="missing"):
        sync.install("home", tmp_path, mapper, partial, check=False)
    with pytest.raises(ValueError, match="salute_mapper"):
        sync.install("home", tmp_path, partial, other, check=False)
    assert sorted(root.iterdir()) == [root / "manifest.json"]
