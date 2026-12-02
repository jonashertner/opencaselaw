"""Amtliches Bulletin (Curia Vista): parsing, page derivation, AB cites,
the curia_vista.db builder, the search_debates / get_debate tools, the
get_materialien link and the never-export guard. Offline: a fixture
snapshot in the OData NDJSON shape the snapshot script writes."""
import asyncio
import gzip
import json
import sqlite3
from pathlib import Path

import pytest

from search_stack import curia_vista as cv
from search_stack.build_curia_vista_db import build

REPO = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- parsing

def test_parse_text_strips_markup_keeps_words_and_marker_offsets():
    paras = cv.parse_text(
        "<pd_text><p>[VS]</p>\n<p>emportés par [PAGE 2370] un mouvement &amp; <b>la</b> "
        "mondialisation</p><p>[PAGE 2371]Zweiter [NAM]Absatz</p><p>[Heiterkeit]</p></pd_text>")
    assert [p.text for p in paras] == [
        "emportés par un mouvement & la mondialisation", "Zweiter Absatz", "[Heiterkeit]"]
    assert paras[0].breaks == [(13, 2370)]
    assert paras[0].text[13:].startswith("un mouvement")
    assert paras[1].breaks == [(0, 2371)]
    assert paras[2].breaks == []


def test_parse_text_empty_and_marker_only_paragraph():
    assert cv.parse_text(None) == []
    paras = cv.parse_text("<p>[PAGE 7]</p><p>Text</p>")
    assert paras[0].text == "" and paras[0].breaks == [(0, 7)]


def test_derive_pages_backfills_first_page_and_carries_forward():
    flow = [
        (1, cv.parse_text("<p>Eröffnung</p><p>vor [PAGE 101] nach</p>")),
        (2, cv.parse_text("<p>ohne Marker</p>")),
        (3, cv.parse_text("<p>[PAGE 102]Neue Seite</p><p>weiter</p>")),
    ]
    got = [(d.debate_id, d.seq, d.page_start, d.page_end) for d in cv.derive_pages(flow)]
    assert got == [(1, 0, 100, 100), (1, 1, 100, 101), (2, 0, 101, 101),
                   (3, 0, 102, 102), (3, 1, 102, 102)]


def test_missing_marker_makes_the_span_uncertain():
    # Printed-volume check: page 2559 carried no marker, so its text derived
    # as 2558. Text between non-consecutive markers is never cited.
    flow = [
        (1, cv.parse_text("<p>[PAGE 10]sicher</p><p>vor [PAGE 11] mitte</p>")),
        (2, cv.parse_text("<p>unsicher</p><p>auch [PAGE 13] danach</p>")),
        (3, cv.parse_text("<p>[PAGE 14]wieder sicher</p>")),
        (4, cv.parse_text("<p>zurück [PAGE 9] x</p><p>[PAGE 10]y</p>")),
    ]
    got = {(d.debate_id, d.seq): (d.page_start, d.certain, d.page_max) for d in cv.derive_pages(flow)}
    assert got[(1, 0)] == (10, True, None)
    assert got[(1, 1)] == (10, False, 12)   # text after [PAGE 11] runs into the 11->13 gap
    assert got[(2, 0)] == (11, False, 12)
    assert got[(2, 1)] == (11, False, 12)
    assert got[(3, 0)] == (14, False, 14)   # its text runs into the backward jump 14->9
    assert got[(4, 1)][1] is True           # 9->10 is consecutive again


def test_uncertain_page_is_never_cited():
    meta = {"page_cites_councils": "N"}
    out = cv._cite_block(meta, "N", 2000, 11, 11, certain=False, page_max=12)
    assert out["citation_string_de"] is None and out["page_status"] == "uncertain"
    assert out["page_range"] == [11, 12]
    assert cv._cite_block(meta, "N", 2000, 11, 11)["citation_string_de"] == "AB 2000 N 11"


def test_derive_pages_without_any_marker_leaves_pages_unknown():
    got = cv.derive_pages([(1, cv.parse_text("<p>a</p>"))])
    assert got[0].page_start is None and got[0].page_end is None


def test_page_at_offset():
    assert cv.page_at(100, [[5, 101], [40, 102]], 3) == 100
    assert cv.page_at(100, [[5, 101], [40, 102]], 5) == 101
    assert cv.page_at(100, [[5, 101], [40, 102]], 99) == 102


# ---------------------------------------------------------------- cites

@pytest.mark.parametrize("args,expected", [
    ((2000, "N", 123, None, "de"), "AB 2000 N 123"),
    ((2000, "S", 45, None, "de"), "AB 2000 S 45"),
    ((2000, "N", 123, None, "fr"), "BO 2000 CN 123"),
    ((2000, "S", 45, None, "fr"), "BO 2000 CE 45"),
    ((2000, "N", 123, None, "it"), "BU 2000 CN 123"),
    ((2000, "S", 45, None, "it"), "BU 2000 CS 45"),
    ((2003, "V", 5, None, "fr"), "BO 2003 V 5"),
    ((2000, "N", 123, 124, "de"), "AB 2000 N 123 f."),
    ((2000, "N", 123, 124, "fr"), "BO 2000 CN 123 s."),
    ((2000, "N", 123, 126, "de"), "AB 2000 N 123–126"),
    ((2000, "N", 123, 123, "de"), "AB 2000 N 123"),
    ((2000, "N", None, None, "de"), None),
    ((None, "N", 1, None, "de"), None),
    ((2000, "X", 1, None, "de"), None),
])
def test_ab_citation_forms(args, expected):
    assert cv.ab_citation(*args) == expected


def test_attribution_is_language_specific_and_dated():
    assert "Parlamentsdienste der Bundesversammlung, Bern" in cv.attribution("de", "2026-11-16T10:00:00")
    assert "Services du Parlement de l'Assemblée fédérale, Berne" in cv.attribution("fr", "2026-11-16")
    assert "Servizi del Parlamento dell'Assemblea federale, Berna" in cv.attribution("it", "2026-11-16")
    assert "2026-11-16" in cv.attribution("de", "2026-11-16T10:00:00")
    assert "CC0" in cv.attribution("de", "2026-11-16")


def test_business_number_from_short():
    assert cv.business_number_from_short("99.018") == 19990018
    assert cv.business_number_from_short("00.3456") == 20003456
    assert cv.business_number_from_short("BGE 1") is None


# ---------------------------------------------------------------- fixture snapshot

def _gz(path: Path, rows):
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def _date(iso):  # OData /Date(ms)/ at UTC midnight
    from datetime import datetime, timezone
    return f"/Date({int(datetime.fromisoformat(iso).replace(tzinfo=timezone.utc).timestamp() * 1000)})/"


def _transcript(id_, subject, sort, text, *, date="19991206", council="N", lang="DE",
                speaker="Muster Hans", type_=1):
    return {"ID": str(id_), "Language": "DE", "IdSubject": str(subject), "SortOrder": sort,
            "Text": text, "MeetingDate": date, "MeetingCouncilAbbreviation": council,
            "IdSession": "4601", "SpeakerFullName": speaker, "SpeakerFunction": "",
            "PersonNumber": 1, "CantonAbbreviation": "BE", "ParlGroupAbbreviation": "S",
            "LanguageOfText": lang, "Type": type_, "VoteBusinessShortNumber": None}


@pytest.fixture()
def snapshot(tmp_path):
    snap = tmp_path / "snap"
    snap.mkdir()
    for lang, name in (("DE", "Wintersession 1999"), ("FR", "Session d'hiver 1999"),
                       ("IT", "Sessione invernale 1999")):
        _gz(snap / f"Session.{lang}.ndjson.gz", [{
            "ID": 4601, "Abbreviation": "WS99", "SessionName": name,
            "StartDate": _date("1999-11-29"), "EndDate": _date("1999-12-17"),
            "LegislativePeriodNumber": 46}])
    _gz(snap / "Meeting.DE.ndjson.gz", [
        {"ID": "1", "IdSession": 4601, "CouncilAbbreviation": "NR", "Date": _date("1999-12-06"),
         "Begin": "1430", "MeetingNumber": 1, "SortOrder": 1, "MeetingOrderText": "Erste Sitzung",
         "PublicationStatus": "final"},
        {"ID": "2", "IdSession": 4601, "CouncilAbbreviation": "NR", "Date": _date("1999-12-07"),
         "Begin": "0800", "MeetingNumber": 2, "SortOrder": 2, "MeetingOrderText": "Zweite Sitzung",
         "PublicationStatus": "final"},
        {"ID": "3", "IdSession": 4601, "CouncilAbbreviation": "SR", "Date": _date("1999-12-07"),
         "Begin": "0800", "MeetingNumber": 1, "SortOrder": 1, "MeetingOrderText": "Erste Sitzung",
         "PublicationStatus": "final"},
    ])
    # Subject 20 is printed BEFORE subject 10 in meeting 1 (SortOrder), so
    # flow order must follow SortOrder, not IDs.
    _gz(snap / "Subject.DE.ndjson.gz", [
        {"ID": "10", "IdMeeting": "1", "SortOrder": 2},
        {"ID": "20", "IdMeeting": "1", "SortOrder": 1},
        {"ID": "30", "IdMeeting": "2", "SortOrder": 1},
        {"ID": "40", "IdMeeting": "3", "SortOrder": 1},
    ])
    _gz(snap / "SubjectBusiness.DE.ndjson.gz", [
        {"IdSubject": "10", "BusinessNumber": 19990018, "BusinessShortNumber": "99.018",
         "TitleDE": "Spielbankengesetz", "TitleFR": "Loi sur les maisons de jeu",
         "TitleIT": "Legge sulle case da gioco", "SortOrder": 1},
        {"IdSubject": "30", "BusinessNumber": 19990018, "BusinessShortNumber": "99.018",
         "TitleDE": "Spielbankengesetz", "TitleFR": "Loi sur les maisons de jeu",
         "TitleIT": "Legge sulle case da gioco", "SortOrder": 1},
        {"IdSubject": "40", "BusinessNumber": 19990018, "BusinessShortNumber": "99.018",
         "TitleDE": "Spielbankengesetz", "TitleFR": "Loi sur les maisons de jeu",
         "TitleIT": "Legge sulle case da gioco", "SortOrder": 1},
    ])
    for lang, title in (("DE", "Spielbankengesetz"), ("FR", "Loi sur les maisons de jeu"),
                        ("IT", "Legge sulle case da gioco")):
        _gz(snap / f"Business.{lang}.ndjson.gz", [{
            "ID": 19990018, "BusinessShortNumber": "99.018", "BusinessTypeAbbreviation": "BRG",
            "Title": title, "SubmissionDate": _date("1997-02-26"), "BusinessStatusText": "Erledigt"}])
        _gz(snap / f"Publication.{lang}.ndjson.gz", [
            {"BusinessNumber": 19990018, "BusinessShortNumber": "99.018", "PublicationType": 1,
             "PublicationTypeName": "Bundesblatt", "Title": "Botschaft", "Year": "1997",
             "Page": {"DE": "145", "FR": "137", "IT": "125"}[lang], "Volume": "III"},
            {"BusinessNumber": 19990018, "BusinessShortNumber": "99.018", "PublicationType": 1,
             "PublicationTypeName": "Bundesblatt", "Title": "kaputt", "Year": "null", "Page": "null"},
        ])
    _gz(snap / "Transcript.DE.ndjson.gz", [
        _transcript(1, 10, 1, "<pd_text><p>Zum Spielbankengesetz: der [PAGE 2371] Bundesrat beantragt "
                              "Eintreten.</p><p>Die Kasinos sollen konzessioniert werden.</p></pd_text>"),
        _transcript(2, 20, 1, "<pd_text><p>[VS]</p><p>Eröffnung der Legislatur.</p></pd_text>",
                    speaker="Neirynck Jacques", lang="FR"),
        _transcript(3, 30, 1, "<pd_text><p>[PAGE 2372]Zweite Lesung zum Spielbankengesetz.</p></pd_text>",
                    date="19991207"),
        _transcript(4, 40, 1, "<pd_text><p>Im Ständerat [PAGE 1001] zum Spielbankengesetz.</p></pd_text>",
                    date="19991207", council="S"),
        _transcript(5, 99, 1, "<pd_text><p>Ohne Sitzung.</p></pd_text>"),  # orphan subject
    ])
    (snap / "manifest.json").write_text(json.dumps({
        "source": "https://ws.parlament.ch/odata.svc", "licence": "rights remain with the Parlamentsdienste",
        "files": {"Transcript.DE.ndjson.gz": {"finished": "2026-11-16T10:00:00+00:00"}}}))
    return snap


@pytest.fixture()
def built(snapshot, tmp_path):
    out = tmp_path / "curia_vista.db"
    stats = build(snapshot, out, ["N"])
    return out, stats


def test_builder_writes_atomically_and_derives_pages(built, tmp_path):
    out, stats = built
    assert out.exists()
    assert not (tmp_path / "curia_vista.db.tmp").exists()
    assert not (tmp_path / "curia_vista.db.stage").exists()
    assert stats["debates"] == 5 and stats["unplaced_blocks"] == 1
    conn = sqlite3.connect(f"file:{out}?mode=ro&immutable=1", uri=True)
    rows = conn.execute(
        "SELECT d.debate_id, p.seq, p.page_start, p.page_end, p.text FROM passages p "
        "JOIN debates d USING(debate_id) ORDER BY d.flow_index, p.seq").fetchall()
    # N 1999: subject 20 (debate 2) comes first and is before the first
    # marker -> 2370; debate 1 runs over the break; meeting 2 carries on.
    assert rows[:4] == [
        (2, 0, 2370, 2370, "Eröffnung der Legislatur."),
        (1, 0, 2370, 2371, "Zum Spielbankengesetz: der Bundesrat beantragt Eintreten."),
        (1, 1, 2371, 2371, "Die Kasinos sollen konzessioniert werden."),
        (3, 0, 2372, 2372, "Zweite Lesung zum Spielbankengesetz."),
    ]
    s_row = [r for r in rows if r[0] == 4][0]
    assert (s_row[2], s_row[3]) == (1000, 1001)  # Ständerat volume paginates on its own
    orphan = [r for r in rows if r[0] == 5][0]
    assert orphan[2] is None
    meta = dict(conn.execute("SELECT key, value FROM meta"))
    assert meta["page_cites_councils"] == "N"
    assert meta["downloaded"].startswith("2026-11-16")
    # 'null' Publication year/page rows are dropped, per-language pages kept
    pubs = conn.execute("SELECT language, year, page FROM business_publications ORDER BY language").fetchall()
    assert pubs == [("DE", 1997, 145), ("FR", 1997, 137), ("IT", 1997, 125)]
    assert conn.execute("SELECT title_fr FROM businesses").fetchone()[0] == "Loi sur les maisons de jeu"


def test_builder_replaces_existing_db(snapshot, tmp_path):
    out = tmp_path / "curia_vista.db"
    out.write_bytes(b"old")
    build(snapshot, out, [])
    assert sqlite3.connect(out).execute("SELECT COUNT(*) FROM debates").fetchone()[0] == 5


def test_search_serves_cites_only_for_verified_councils(built):
    out, _ = built
    conn = cv.open_ro(out)
    hits = cv.search(conn, "Spielbankengesetz", limit=10)
    by_id = {h["debate_id"]: h for h in hits}
    assert set(by_id) == {1, 3, 4}
    assert by_id[1]["citation_string_de"] == "AB 1999 N 2370 f."
    assert by_id[1]["citation_string_fr"] == "BO 1999 CN 2370 s."
    assert by_id[3]["citation_string_it"] == "BU 1999 CN 2372"
    assert by_id[4]["citation_string_de"] is None  # S not verified in this build
    assert by_id[1]["businesses"][0]["business"] == "99.018"
    assert "SubjectId=10" in by_id[1]["url"]
    assert cv.search(conn, "Spielbankengesetz", council="S")[0]["debate_id"] == 4
    assert {h["debate_id"] for h in cv.search(conn, "Spielbankengesetz", date_from="1999-12-07")} == {3, 4}


def test_get_debate_is_verbatim_with_attribution(built):
    out, _ = built
    conn = cv.open_ro(out)
    d = cv.get_debate(conn, 1, passage_id=None)
    assert [p["text"] for p in d["passages"]] == [
        "Zum Spielbankengesetz: der Bundesrat beantragt Eintreten.",
        "Die Kasinos sollen konzessioniert werden."]
    assert d["passages"][0]["page_breaks"] == [[27, 2371]]
    assert d["passages"][1]["citation_string_de"] == "AB 1999 N 2371"
    assert d["page_cites"] == "verified"
    assert "Parlamentsdienste" in d["attribution"] and "2026-11-16" in d["attribution"]
    assert cv.get_debate(conn, 4)["page_cites"] == "withheld"
    assert cv.get_debate(conn, 12345) is None


def test_business_debates_and_bbl_join(built):
    out, _ = built
    conn = cv.open_ro(out)
    bd = cv.business_debates(conn, "99.018")
    assert [x["debate_id"] for x in bd["debates"]] == [1, 3, 4]
    assert bd["title_it"] == "Legge sulle case da gioco"
    assert {p["language"] for p in bd["bbl_publications"]} == {"DE", "FR", "IT"}
    found = cv.debates_for_bbl(conn, [(1997, 145, "de"), (1997, 137, "fr"), (1997, 145, "fr"),
                                      (1997, 145, "de", "III"), (1997, 145, "de", "I")])
    assert set(found) == {(1997, 145, "de"), (1997, 137, "fr"), (1997, 145, "de", "III")}
    item = found[(1997, 145, "de")][0]
    assert item["business"] == "99.018" and item["title"] == "Spielbankengesetz"
    assert item["debates"]["N"]["blocks"] == 2
    assert item["debates"]["N"]["first_citation_string_de"] == "AB 1999 N 2370"
    assert item["debates"]["S"]["first_citation_string_de"] is None


# ---------------------------------------------------------------- MCP surface

@pytest.fixture()
def server(built, monkeypatch):
    import mcp_server as m
    monkeypatch.setattr(m, "CURIA_VISTA_DB_PATH", built[0])
    return m


def test_tools_listed_only_when_db_present(server, monkeypatch, tmp_path):
    names = {t.name for t in server._list_tools()}
    assert {"search_debates", "get_debate"} <= names
    monkeypatch.setattr(server, "CURIA_VISTA_DB_PATH", tmp_path / "absent.db")
    names = {t.name for t in server._list_tools()}
    assert "search_debates" not in names and "get_debate" not in names
    assert "not available" in server.search_debates(query="x")["error"]


def test_search_debates_tool(server):
    out = asyncio.run(server._call_tool_json("search_debates", {"query": "Spielbankengesetz Bundesrat"}))
    assert out["total"] == 1 and out["results"][0]["citation_string_de"] == "AB 1999 N 2370 f."
    assert "Parlamentsdienste" in out["attribution"]
    # FTS operators and stray punctuation go through _sanitize_fts5
    assert "error" not in server.search_debates(query='Spielbankengesetz OR "')
    by_bbl = server.search_debates(query="Spielbankengesetz", bbl="BBl 1997 III 145")
    assert by_bbl["business"] == ["99.018"] and by_bbl["total"] == 3
    listing = server.search_debates(business="99.018")
    assert listing["geschaefte"][0]["business"] == "99.018" and listing["total"] == 3
    assert "error" in server.search_debates(query="x", council="Q")
    assert "error" in server.search_debates(business="foo")
    assert server.search_debates(query="x", bbl="BBl 1990 1")["total"] == 0


def test_get_debate_tool(server):
    out = asyncio.run(server._call_tool_json("get_debate", {"passage_id": 2}))
    assert out["debate_id"] == 1
    assert any(p.get("requested") for p in out["passages"])
    assert server.get_debate(debate_id=999)["found"] is False
    assert server.get_debate(business="99.018")["debates"][0]["debate_id"] == 1
    assert "error" in server.get_debate()


def test_get_materialien_rows_gain_parliamentary_debates(server):
    docs = [{"bbl_citation": "BBl 1997 III 145", "language": "de"},
            {"bbl_citation": "BBl 2001 1", "language": "de"},
            {"bbl_citation": "BBl 1997 I 145", "language": "de"},
            {"bbl_citation": "BBl 1997 137", "language": "fr"}]
    attr = server._attach_parliamentary_debates(docs)
    assert attr and "Parlamentsdienste" in attr
    assert docs[0]["parliamentary_debates"][0]["business"] == "99.018"
    assert "parliamentary_debates" not in docs[1]
    assert "parliamentary_debates" not in docs[2]  # another BBl volume
    assert docs[3]["parliamentary_debates"][0]["title"] == "Loi sur les maisons de jeu"


def test_attach_is_noop_without_db(server, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "CURIA_VISTA_DB_PATH", tmp_path / "absent.db")
    docs = [{"bbl_citation": "BBl 1997 III 145", "language": "de"}]
    assert server._attach_parliamentary_debates(docs) is None
    assert docs == [{"bbl_citation": "BBl 1997 III 145", "language": "de"}]


# ---------------------------------------------------------------- licence guard

def test_curia_vista_never_reaches_exports():
    """Rights stay with the Parlamentsdienste: nothing that builds the CC0
    Parquet, the HuggingFace upload or a pack may read curia_vista.db."""
    for rel in ("publish.py", "export_parquet.py", "search_stack/publish_delta.py",
                "scripts/build_verification_pack.py", "scripts/build_browser_search_pack.py",
                "upload_legislation_hf.py", "pipeline.py"):
        p = REPO / rel
        if p.exists():
            assert "curia_vista" not in p.read_text(encoding="utf-8"), rel


def test_builder_refuses_dataset_dir(snapshot, tmp_path):
    ds = tmp_path / "dataset"
    ds.mkdir()
    with pytest.raises(ValueError):
        build(snapshot, ds / "curia_vista.db", [])


# ---------------------------------------------------------------- snapshot delta

def _load_snapshot_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "curia_vista_snapshot", REPO / "scripts" / "curia_vista_snapshot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_delta_merges_by_key_and_hash_checks(tmp_path, monkeypatch):
    snap = _load_snapshot_module()
    prev = tmp_path / "prev"
    prev.mkdir()
    rows = [{"ID": str(i), "Language": "DE", "Text": f"t{i}", "Modified": "/Date(1)/"} for i in (1, 2, 3)]
    _gz(prev / "Transcript.DE.ndjson.gz", rows)
    (prev / "manifest.json").write_text(json.dumps({"files": {}}))
    fresh = [
        {"ID": "1", "Language": "DE", "Text": "t1", "Modified": "/Date(9)/"},      # retouched only
        {"ID": "2", "Language": "DE", "Text": "t2 neu", "Modified": "/Date(9)/"},  # changed
        {"ID": "4", "Language": "DE", "Text": "t4", "Modified": "/Date(9)/"},      # new
    ]
    calls = []

    def fake_iter(entity, lang, keys, select, extra, delay):
        calls.append(extra)
        if extra:
            return iter(fresh)
        return iter([{"ID": i, "Language": "DE"} for i in ("1", "2", "4")])  # 3 deleted upstream

    monkeypatch.setattr(snap, "_iter_query", fake_iter)
    monkeypatch.setattr(snap, "count", lambda *a, **k: 3)
    man = snap.delta(prev, tmp_path / "next", "2026-11-01T00:00:00", 0, only=["Transcript"])
    st = man["delta"]["Transcript.DE.ndjson.gz"]
    assert st == {"modified_rows": 3, "changed": 1, "retouched_only": 1, "new": 1, "deleted": 1}
    assert "Modified gt datetime'2026-11-01T00:00:00'" in calls[0]
    with gzip.open(tmp_path / "next" / "Transcript.DE.ndjson.gz", "rt") as fh:
        got = {r["ID"]: r["Text"] for r in map(json.loads, fh)}
    assert got == {"1": "t1", "2": "t2 neu", "4": "t4"}


def test_keyset_filter_composite_key():
    snap = _load_snapshot_module()
    f = snap._keyset_filter("DE", [("IdSubject", "int64"), ("BusinessNumber", "int")], ["5", 7])
    assert f == "Language eq 'DE' and (IdSubject gt 5L or (IdSubject eq 5L and BusinessNumber gt 7))"
    assert snap._keyset_filter("FR", [("ID", "guid")], ["ab-c"]) == "Language eq 'FR' and ID gt guid'ab-c'"


def test_debate_tools_and_route_are_counted(server):
    from metric_tools import METRIC_TOOLS
    assert {"search_debates", "get_debate"} <= {t.name for t in server._list_tools()} <= METRIC_TOOLS
    assert server._classify_rest_metric("/api/debates/12", 200)[0] in METRIC_TOOLS


@pytest.fixture()
def rest_client(server):
    import uvicorn
    from starlette.testclient import TestClient
    captured = {}
    real_run = uvicorn.run
    uvicorn.run = lambda app, **kwargs: captured.setdefault("app", app)
    try:
        server.main_remote("127.0.0.1", 0)
    finally:
        uvicorn.run = real_run
    return TestClient(captured["app"])


def test_rest_debate_routes(rest_client):
    r = rest_client.get("/api/debates", params={"q": "Spielbankengesetz", "council": "N"})
    assert r.status_code == 200 and r.json()["total"] == 2
    assert r.headers["X-OCL-Outcome"] == "substantive"
    assert rest_client.get("/api/debates", params={"business": "99.018"}).json()["total"] == 3
    assert rest_client.get("/api/debates").status_code == 422
    one = rest_client.get("/api/debates/1").json()
    assert one["passages"][0]["citation_string_de"] == "AB 1999 N 2370 f." and "Parlamentsdienste" in one["attribution"]
    assert rest_client.get("/api/debates/999").status_code == 404
    tool = rest_client.post("/api/tool/get_debate", json={"debate_id": 3}).json()
    assert tool["passages"][0]["text"] == "Zweite Lesung zum Spielbankengesetz."


def test_rest_debate_routes_answer_503_without_the_db(rest_client, server, monkeypatch):
    """Before curia_vista.db is deployed the routes must not answer 200 with
    an error body (review of 2026-12-02)."""
    monkeypatch.setattr(server, "_curia_vista_available", lambda: False)
    for path, params in [("/api/debates", {"q": "Spielbankengesetz"}), ("/api/debates/1", None),
                         ("/api/debates/historical/1", None), ("/api/business/99.018", None)]:
        assert rest_client.get(path, params=params).status_code == 503, path
