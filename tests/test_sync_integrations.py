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
