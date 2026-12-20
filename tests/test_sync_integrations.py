"""Exercise standalone module generation without importing Home Assistant."""

import importlib
import sys

import pytest

from tools import sync_integrations


def test_standalone_modules(tmp_path, monkeypatch):
    destination = tmp_path / "custom_components"
    args = ["sync_integrations"]
    for target, (domain, _) in sync_integrations.TARGETS.items():
        path = destination / domain
        path.mkdir(parents=True)
        (path / "manifest.json").write_text("{}")
        args += ["--" + target, str(tmp_path)]
    monkeypatch.setattr(sys, "argv", args)
    sync_integrations.main()
    monkeypatch.setattr(sys, "argv", [*args, "--check"])
    sync_integrations.main()
    monkeypatch.syspath_prepend(str(destination))
    module = importlib.import_module("sberhome._mapper_discovery")
    assert module.identify({"primary_category_slug": "tv"}).kind == "tv"
    (destination / "sberhome" / "_mapper_origin.py").write_text("# stale")
    with pytest.raises(SystemExit, match="Outdated mapper modules"):
        sync_integrations.main()


@pytest.mark.parametrize("tool", ["codegen", "fetch_sber_schemas"])
def test_bridge_tools_are_standalone_and_drift_checked(tool, tmp_path, monkeypatch):
    import runpy
    from pathlib import Path

    dest = tmp_path / "custom_components/sber_mqtt_bridge"
    dest.mkdir(parents=True)
    (dest / "manifest.json").write_text("{}")
    args = ["sync_integrations", "--bridge", str(tmp_path)]
    monkeypatch.setattr(sys, "argv", args)
    sync_integrations.main()
    path = tmp_path / f"tools/{tool}.py"
    assert path.is_file()
    namespace = runpy.run_path(str(path))
    spec_key = "SPEC_FILE" if tool == "codegen" else "FULL_SPEC_FILE"
    assert Path(namespace[spec_key]) == tmp_path / "tests/hacs/__snapshots__/sber_full_spec.json"
    if tool == "codegen":
        assert namespace["OUTPUT_DIR"] == dest / "_generated"
    monkeypatch.setattr(sys, "argv", [*args, "--check"])
    sync_integrations.main()
    path.write_text("# stale")
    with pytest.raises(SystemExit, match=tool):
        sync_integrations.main()
