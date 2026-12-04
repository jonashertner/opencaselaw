"""docs/openai-tools.json must match the server's tool list.

Found 2026-12-04: the file listed 39 tools against a live 45 because it was
hand-maintained. scripts/build_openai_tools.py now generates it from
mcp_server._list_tools(); this test fails when a tool changes and the file
was not regenerated.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "build_openai_tools.py"
OUT = REPO / "docs" / "openai-tools.json"


def _load():
    spec = importlib.util.spec_from_file_location("build_openai_tools", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_openai_tools_json_is_current():
    mod = _load()
    assert OUT.read_text(encoding="utf-8") == mod.build(), (
        "docs/openai-tools.json is stale: run scripts/build_openai_tools.py")


def test_every_tool_has_an_endpoint():
    data = json.loads(OUT.read_text(encoding="utf-8"))
    names = [t["function"]["name"] for t in data["tools"]]
    assert data["_tool_count"] == len(names)
    assert set(data["_endpoint_mapping"]) == set(names)
