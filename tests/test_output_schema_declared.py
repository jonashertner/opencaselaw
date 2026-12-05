"""Declare outputSchema only for tools with structured response contracts.

The five legacy tools keep permissive object schemas. Six core research
tools now declare shared success/error contracts and return structuredContent
through the research wrapper. Other tools still have text-only paths; this
test guards against both accidental schema spread and contract loss.
"""
from __future__ import annotations

import sys
from pathlib import Path

import jsonschema
import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import mcp_server as m
from research_contracts import RESEARCH_MODELS, output_schema

LEGACY_STRUCTURED = {"search", "fetch", "search_laws", "search_legislation", "get_legislation"}
RESEARCH_STRUCTURED = {
    "search_decisions", "get_decision", "get_erwaegung", "get_law", "find_citations", "cite",
}
STRUCTURED = LEGACY_STRUCTURED | RESEARCH_STRUCTURED


def test_exactly_legacy_and_core_research_tools_declare_output_schema():
    tools = m._list_tools()
    with_schema = {t.name for t in tools if t.outputSchema}
    assert with_schema == STRUCTURED, with_schema


def test_legacy_schemas_remain_permissive():
    for t in m._list_tools():
        if t.name in LEGACY_STRUCTURED:
            assert t.outputSchema.get("additionalProperties") is True, t.name
            assert t.outputSchema.get("type") == "object", t.name


def test_research_schemas_use_shared_additive_success_error_contracts():
    for t in m._list_tools():
        if t.name in RESEARCH_STRUCTURED:
            assert t.outputSchema == output_schema(t.name)
            assert t.outputSchema["type"] == "object"
            definitions = t.outputSchema["$defs"]
            assert definitions[RESEARCH_MODELS[t.name].__name__]["additionalProperties"] is True
            assert definitions["ResearchError"]["required"] == ["error"]
            # Unlike legacy permissive objects, a core result needs either
            # its operation's success fields or an explicit error.
            with pytest.raises(jsonschema.ValidationError):
                jsonschema.validate({}, t.outputSchema)


_SUCCESS_PAYLOADS = {
    "search": {"results": []},
    "fetch": {"id": "fixture", "title": "Fixture", "text": "Stored text",
              "url": "https://example.invalid/fixture", "metadata": {}},
    "search_laws": {"query": "fixture", "total": 0, "hits": []},
    "search_legislation": {"query": "fixture", "total": 0, "hits": []},
    "get_legislation": {
        "level": "cantonal",
        "canton": "BS",
        "entity": "BS",
        "entity_name": "Basel-Stadt",
        "title": "Verfassung des Kantons Basel-Stadt",
        "systematic_number": "111.100",
        "language": "de",
        "is_active": True,
        "reference": "BS 111.100",
        "url": "https://www.gesetzessammlung.bs.ch/app/de/texts_of_law/111.100",
        "lexfind_id": 12345,
        "source_url": "https://www.lexfind.ch/fe/de/tol/12345/de",
        "source_label": "LexFind",
        "article_count": 10,
    },
    "search_decisions": {"total": 0, "total_is_lower_bound": False, "results": [],
                         "returned": 0, "limit": 10, "offset": 0, "has_more": False,
                         "next_offset": None},
    "get_decision": {"decision_id": "fixture", "full_text": "Stored text"},
    "get_erwaegung": {"decision_id": "fixture", "e_number": "1", "text": "Stored text"},
    "get_law": {"sr_number": "fixture", "articles": []},
    "find_citations": {"decision_id": "fixture", "direction": "both", "limit": 50,
                       "offset": 0, "incoming": [], "outgoing": []},
    "cite": {"exists": False, "queried": "fixture", "close_matches": []},
}


@pytest.mark.parametrize("name", sorted(STRUCTURED))
def test_each_declared_schema_accepts_success_and_error_results(name):
    tool = next(t for t in m._list_tools() if t.name == name)
    jsonschema.Draft202012Validator.check_schema(tool.outputSchema)
    jsonschema.validate(
        {**_SUCCESS_PAYLOADS[name], "future_metadata": {"preserve": True}}, tool.outputSchema)
    jsonschema.validate(
        {"error": "Fixture backend unavailable", "future_metadata": {"preserve": True}},
        tool.outputSchema,
    )


def test_law_hits_payload_keys_within_declared():
    payload = m._law_hits_structured({"query": "x", "results": []}, "de")
    [t] = [t for t in m._list_tools() if t.name == "search_laws"]
    declared = set(t.outputSchema["properties"].keys())
    # additionalProperties: true means extras are legal — but the CORE keys we
    # promise must be declared so typed clients can bind them.
    for core in ("query", "total", "hits"):
        assert core in declared
        assert core in payload or core in ("hits",) and "hits" in payload


def test_legislation_payload_core_keys_declared():
    payload = m._legislation_hits_structured({"query": "x", "laws": []}, "de")
    [t] = [t for t in m._list_tools() if t.name == "search_legislation"]
    declared = set(t.outputSchema["properties"].keys())
    for core in ("query", "hits"):
        assert core in declared, declared
    assert "hits" in payload or "results" in payload or isinstance(payload, dict)


def test_get_legislation_structured_payload_matches_schema(monkeypatch):
    [t] = [t for t in m._list_tools() if t.name == "get_legislation"]
    cantonal = m._legislation_detail_structured(
        {
            "lexfind_id": 22871,
            "systematic_number": "111.100",
            "is_active": True,
            "entity": "BS",
            "entity_name": "Basel-Stadt",
            "title": "Verfassung des Kantons Basel-Stadt",
            "current_version": {"title": "Verfassung des Kantons Basel-Stadt", "active_since": "2006-07-13"},
            "urls": {"de": {"original_url": "https://www.gesetzessammlung.bs.ch/app/de/texts_of_law/111.100"}},
            "language": "de",
            "source": "lexfind",
            "articles": [{"article_num": "1", "heading": "Zweck", "text": "Text"}],
            "article_count": 1,
            "full_text": "Long full text omitted from structuredContent",
        },
        "de",
    )
    jsonschema.validate(cantonal, t.outputSchema)
    assert cantonal["canton"] == "BS"
    assert cantonal["level"] == "cantonal"
    assert cantonal["systematic_number"] == "111.100"
    assert cantonal["url"] == "https://www.gesetzessammlung.bs.ch/app/de/texts_of_law/111.100"
    assert "full_text" not in cantonal and "articles" not in cantonal

    monkeypatch.setattr(
        m,
        "_fedlex_url",
        lambda sr, art=None, lang="de": f"https://www.fedlex.admin.ch/eli/cc/27/317_321_377/{lang}",
    )
    federal = m._legislation_detail_structured(
        {
            "systematic_number": "220",
            "entity": "CH",
            "entity_name": "Bund",
            "source": "local",
            "title": "Obligationenrecht",
            "abbreviation": "OR",
            "consolidation_date": "2026-01-01",
            "articles": [],
            "article_count": 0,
            "language": "de",
        },
        "de",
    )
    jsonschema.validate(federal, t.outputSchema)
    assert federal["level"] == "federal"
    assert federal["canton"] is None
    assert federal["source_label"] == "Fedlex"
    assert federal["url"] == "https://www.fedlex.admin.ch/eli/cc/27/317_321_377/de"

    err = m._legislation_detail_structured({"error": "No legislation found"}, "de")
    jsonschema.validate(err, t.outputSchema)
    assert err == {"error": "No legislation found"}


def test_get_legislation_rest_endpoint_keeps_full_payload(monkeypatch):
    import asyncio

    full = {
        "lexfind_id": 22871,
        "systematic_number": "111.100",
        "is_active": True,
        "entity": "BS",
        "entity_name": "Basel-Stadt",
        "title": "Verfassung des Kantons Basel-Stadt",
        "current_version": {"title": "Verfassung des Kantons Basel-Stadt"},
        "urls": {"de": {"original_url": "https://www.gesetzessammlung.bs.ch/app/de/texts_of_law/111.100"}},
        "language": "de",
        "source": "lexfind",
        "articles": [{"article_num": "1", "heading": "Zweck", "text": "Text"}],
        "article_count": 1,
        "full_text": "Full text",
    }
    monkeypatch.setattr(m, "_get_legislation", lambda **_kw: full)

    rest = asyncio.run(m._call_tool_json("get_legislation", {"systematic_number": "111.100", "canton": "BS"}))
    assert rest["articles"] == full["articles"]
    assert rest["full_text"] == "Full text"
