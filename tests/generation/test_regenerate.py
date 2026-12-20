"""The offline pipeline must remain usable without either integration checkout."""

import json
from pathlib import Path

from tools import codegen


def test_generated_package_is_current():
    assert codegen.main(["--check"]) == 0
    data = json.loads(codegen.SPEC_FILE.read_text())
    assert data["categories"] == json.loads(
        codegen.SPEC_FILE.with_name("sber_schemas.json").read_text()
    )


def test_regenerate_and_check_also_cover_runtime_file(tmp_path: Path, monkeypatch):
    folder = tmp_path / "package" / "_generated"
    monkeypatch.setattr(codegen, "OUTPUT_DIR", folder)
    assert codegen.main([]) == 0
    assert len(list(folder.glob("*.py"))) == 11
    catalog = folder.parent / "catalog.json"
    assert (
        catalog.read_bytes()
        == (codegen.SPEC_FILE.parents[1] / "src" / "sberhome_mapper" / "catalog.json").read_bytes()
    )
    catalog.write_text("{}\n")
    assert codegen.main(["--check"]) == 1
    assert catalog.read_text() == "{}\n"
