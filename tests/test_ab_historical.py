"""Amtliches Bulletin 1891-1999 (Bundesarchiv scans) and the Curia Vista
Geschäft spine: portal list parsing, the discovery crawl (100-hit cap,
paging, lost sessions), the HTML soft-block check, the catalogue sheet,
printed-page certainty (R1), the Sten.Bull. cite forms, the builder's
historical and Geschäft layers, and the MCP / REST surface. Offline:
scripted portal answers, PDFs generated in the test."""
import asyncio
import datetime as dt
import gzip
import json
import sqlite3
from pathlib import Path

import pytest

from search_stack import ab_historical as ah
from search_stack import curia_vista as cv
from search_stack.bar_fetcher import FetchStopped
from search_stack.build_curia_vista_db import build
from tests.test_curia_vista import _date, _gz, snapshot  # noqa: F401  (fixture)

# ---------------------------------------------------------------- portal HTML

_HEAD = '<html><head><title>Archives fédérales suisses</title></head><body>' + ("x" * 1200)
_COLS = ["Titre", "Druckschrifttyp", "Jahr", "Band", "Seite von", "Seite bis",
         "Textkategorie/Thema", "Rat", "Autor, Autorin", "Grösse", "Relevanz"]


def _list_page(rows, first=1, total=None, capped=False):
    total = len(rows) if total is None else total
    status = (f"{first} à {first + len(rows) - 1} sur les 100 les plus pertinents" if capped
              else f"{first} à {first + len(rows) - 1} sur {total}")
    heads = "".join(
        f'<td><a class="docsColumnLink" href="javascript:exportFormSubmit(\'x\', \'desc\', \'\', \'\')" '
        f'title="Sortieren nach {c}" valign="middle">{c}</a></td>' for c in _COLS)
    body = ""
    for r in rows:
        cells = [f'<a class="docsTitleLink" href="detailView.do?id={r["id"]}">{r["title"]}</a>',
                 "Amtliches Bulletin der Bundesversammlung", str(r["year"]), r.get("volume", "I"),
                 str(r.get("page_from", 1)), str(r.get("page_to", 2)), r.get("category", "Vorlage"),
                 r.get("council", "NR"), "", "100kB", ""]
        body += '<tr class="docsRow">' + "".join(f"<td>{c}</td>" for c in cells) + \
                f'<td><input type="checkbox" name="export" value="{r["id"]}"></td></tr>'
    if not rows:
        return _HEAD + "<p>Aucun document trouvé</p></body></html>"
    return (_HEAD + f'<span><a href="showPrefs.do" class="helpLink" onMouseover="return '
            f'escape(\'Le nombre de documents peut être augmenté.\')">{status}</a></span>'
            f'<table><tr class="docsColumnHeadRow">{heads}</tr>{body}</table></body></html>')


_ADV = (_HEAD + '<input type="hidden" name="fields[3].name" value="a_anlass_ort_fr" />'
        '<select id="anlassOrtList" name="3"><option value="">tous'
        "<option value='\"Conseil national\"'>Conseil national"
        "<option value='\"Conseil des Etats\"'>Conseil des Etats</select></body></html>")


def test_parse_status_and_rows_by_header():
    rows = [{"id": 20030004, "title": "Voranschlag des Bundes für 1926. Ermächtigung.", "year": 1926,
             "page_from": 1, "page_to": 9, "council": "NR", "category": "Vorlage des Bundesrates"}]
    page = _list_page(rows)
    st = ah.parse_status(page)
    assert (st.first, st.last, st.total, st.capped) == (1, 1, 1, False)
    got = ah.parse_rows(page)[0]
    assert got == {"id": 20030004, "title": "Voranschlag des Bundes für 1926. Ermächtigung.",
                   "series": "Amtliches Bulletin der Bundesversammlung", "year": 1926,
                   "volume": "I", "page_from": 1, "page_to": 9,
                   "category": "Vorlage des Bundesrates", "council": "NR", "author": None,
                   "size": "100kB"}
    assert ah.parse_status(_list_page(rows * 25, capped=True)).capped is True
    assert ah.parse_status(_list_page([])) is None


def test_html_failure_reason():
    assert ah.html_failure_reason(_ADV.encode(), {}) is None
    err = (_HEAD + "<h1>Erreur de l'application</h1></body></html>").encode()
    assert ah.html_failure_reason(err, {}) == "portal error page"
    assert "not an HTML page" in ah.html_failure_reason(b"%PDF-1.4 ...", {"content-type": "application/pdf"})
    assert ah.html_failure_reason((_HEAD + "captcha</body></html>").encode(), {}) == "captcha page"


class FakePortal:
    """Scripted portal: answers execQuery/export from a list of units and
    caps a result list at 100 like the real one; can drop the session."""

    def __init__(self, units, lose_session_after=None):
        self.units = units
        self.calls = []
        self.session = False
        self.lose_session_after = lose_session_after

    def __call__(self, url, headers, timeout):
        from urllib.parse import parse_qsl, urlparse
        u = urlparse(url)
        q = dict(parse_qsl(u.query))
        self.calls.append(u.path)
        if u.path.endswith("advSearch.do"):
            self.session = True
            return 200, {"content-type": "text/html"}, _ADV.encode()
        if not self.session:
            return 500, {"content-type": "text/html"}, (_HEAD + "Erreur de l'application").encode()
        if self.lose_session_after is not None and len(self.calls) == self.lose_session_after:
            self.session = False
            return 500, {"content-type": "text/html"}, (_HEAD + "Erreur de l'application").encode()
        if q.get("fields[6].value"):          # reference-number prefix, no dates
            pre = q["fields[6].value"].rstrip("*")
            hits = [x for x in self.units if str(x["id"]).startswith(pre)]
        else:
            d0 = dt.datetime.strptime(q["daterange_from"], "%d.%m.%Y").date()
            d1 = dt.datetime.strptime(q["daterange_to"], "%d.%m.%Y").date()
            hits = [x for x in self.units if x["date"] and d0 <= x["date"] <= d1
                    and (not q.get("fields[3].value") or q["fields[3].value"] == x["council_q"])]
        capped = len(hits) > 100            # exactly 100 shows "sur 100"
        hits = hits[:100]
        start = int(q.get("fetchStart", 0))
        count = int(q.get("fetchCount", 25)) if u.path.endswith("export.do") else 25
        page = hits[start:start + count]
        return 200, {"content-type": "text/html"}, _list_page(
            page, first=start + 1, total=len(hits), capped=capped).encode()


def _units(n_per_day, days, council_q='"Conseil national"'):
    out, i = [], 20000000
    for d in days:
        for _ in range(n_per_day):
            out.append({"id": i, "title": f"Geschäft {i}", "year": d.year, "date": d,
                        "council_q": council_q})
            i += 1
    return out


def _fetcher(portal):
    return ah.HtmlFetcher(transport=portal, sleep=lambda s: None, min_interval=2.5)


def test_discover_splits_capped_ranges_and_pages_through():
    days = [dt.date(1985, 3, d) for d in range(1, 21)]
    units = _units(12, days)                      # 240 in March: capped as a year
    portal = FakePortal(units)
    d = ah.Discoverer(fetcher=_fetcher(portal))
    d.init_session()
    rows = d.discover_year(1985)
    assert [r["id"] for r in rows] == [u["id"] for u in units]
    assert "/export.do" in portal.calls           # pages beyond the first 25 fetched
    assert d.capped_leaves == []


def test_discover_splits_a_full_day_by_council():
    day = [dt.date(1990, 6, 5)]
    units = _units(70, day) + [dict(u, id=u["id"] + 1000, council_q='"Conseil des Etats"')
                               for u in _units(60, day)]
    d = ah.Discoverer(fetcher=_fetcher(FakePortal(units)))
    d.init_session()
    assert d.council_values == ('"Conseil national"', '"Conseil des Etats"')
    assert len(d.discover_year(1990)) == 130


def test_discover_reopens_a_lost_session_once():
    units = _units(3, [dt.date(1950, 1, 10)])
    portal = FakePortal(units, lose_session_after=2)
    d = ah.Discoverer(fetcher=_fetcher(portal))
    d.init_session()
    assert len(d.discover_year(1950)) == 3
    assert d.session_resets == 1


def test_discover_stops_after_three_failures():
    def dead(url, headers, timeout):
        return 503, {}, b"down"
    d = ah.Discoverer(fetcher=_fetcher(dead))
    with pytest.raises(FetchStopped):
        d.init_session()


def test_run_discover_writes_one_file_per_year_and_resumes(tmp_path):
    units = _units(2, [dt.date(1900, 5, 1), dt.date(1901, 5, 1)])
    portal = FakePortal(units)
    res = ah.run_discover(tmp_path, [1900, 1901], _fetcher(portal))
    assert res["years"] == {1900: 2, 1901: 2}
    assert [r["listed_year"] for r in ah.read_index(tmp_path)] == [1900, 1900, 1901, 1901]
    n = len(portal.calls)
    assert ah.run_discover(tmp_path, [1900, 1901], _fetcher(portal))["years"] == {}
    assert len(portal.calls) == n + 1             # only the session opener


# ---------------------------------------------------------------- catalogue sheet / pages

SHEET = """Schweizerisches Bundesarchiv, Digitale Amtsdruckschriften
Archives fédérales suisses, Publications officielles numérisées
Archivio federale svizzero, Pubblicazioni ufficiali digitali
Voranschlag des Bundes für 1926. Ermächtigung.
Budget de la Confédération pour 1926. Autorisation.
In
Amtliches Bulletin der Bundesversammlung
Dans
Bulletin officiel de l'Assemblée fédérale
In
Bollettino ufficiale dell'Assemblea federale
Jahr
1926
Année
Anno
Band
I
Volume
Volume
Session
Februarsession
Session
Session de février
Sessione
Sessione di febbraio
Rat
Nationalrat
Conseil
Conseil national
Consiglio
Consiglio nazionale
Sitzung
01
Séance
Seduta
Geschäftsnummer
2014
Numéro d'objet
Numero dell'oggetto
Datum
08.02.1926
Date
Data
Seite
1-9
Page
Pagina
Ref. No
20 030 004
Dieses Dokument wurde digitalisiert durch den Dienst für das Amtliche Bulletin der Bundesversammlung.
"""


def test_parse_catalogue_sheet():
    m = ah.parse_catalogue_sheet(SHEET)
    assert m["titles"] == ["Voranschlag des Bundes für 1926. Ermächtigung.",
                           "Budget de la Confédération pour 1926. Autorisation."]
    assert (m["year"], m["volume"], m["session"], m["council"], m["sitting"]) == \
        (1926, "I", "Februarsession", "N", "01")
    assert (m["business_number"], m["date_iso"], m["page_from"], m["page_to"], m["ref_no"]) == \
        ("2014", "1926-02-08", 1, 9, 20030004)
    s = ah.parse_catalogue_sheet(SHEET.replace("Nationalrat", "Ständerat").replace("1-9", "17"))
    assert s["council"] == "S" and (s["page_from"], s["page_to"]) == (17, 17)
    assert ah.parse_catalogue_sheet(SHEET.replace("01\nSéance", "\nSéance"))["sitting"] == ""


@pytest.mark.parametrize("text,expected", [
    ("Budget de la Confédération pour 1926\n— 2 — \n8 février 1926\nText", [2]),
    ("8. Februar 1926\n—\n3\n—\n.\nVoranschlag", [3]),
    ("Budget de la Confédération pour 1926\n4.\n8 février 1926", [4]),
    ("8. Februar 1926 — 7 — Voranschlag des Bundes", [7]),
    ("Nationalrat\nText ohne Seitenzahl\nnoch mehr\nund mehr\n55", []),
])
def test_head_numbers(text, expected):
    assert ah.head_numbers(text) == expected


def _page(n):
    return f"8. Februar 1926\n— {n} —\nText der Seite {n}"


def test_assign_pages_count_matches_range():
    v = ah.assign_pages(["Masthead ohne Zahl\nText"] + [_page(n) for n in (2, 3)], 1, 3)
    assert [(x.printed_page, x.page_certain) for x in v] == [(1, True), (2, True), (3, True)]


def test_assign_pages_count_mismatch_keeps_only_agreeing_heads():
    # 4 scanned pages for a 3-page range (an inserted plate): only pages
    # whose running head reads the expected number are certain.
    v = ah.assign_pages([_page(10), "Tafel\nohne Zahl", _page(12), _page(13)], 10, 12)
    assert [(x.printed_page, x.page_certain) for x in v] == \
        [(10, True), (None, False), (12, True), (13, True)]


def test_assign_pages_contradicting_head_withholds_the_rest():
    v = ah.assign_pages([_page(5), _page(7), "ohne Zahl\nText"], 5, 7)
    assert [(x.printed_page, x.page_certain) for x in v] == [(5, True), (None, False), (None, False)]
    assert v[1].reason == "head contradicts"


def test_assign_pages_without_range():
    v = ah.assign_pages([_page(1)], None, None)
    assert v[0].printed_page is None and not v[0].page_certain


def _make_pdf(path: Path, pages: list[str], sheet: str | None = SHEET):
    import fitz
    doc = fitz.open()
    for text in pages + ([sheet] if sheet else []):
        p = doc.new_page()
        y = 60
        for line in text.splitlines():
            p.insert_text((50, y), line, fontsize=9)
            y += 11
    doc.save(path)


def test_parse_pdf_sheet_pages_and_ocr_fallback(tmp_path):
    pages = ["#ST# Nationalrat — Conseil national\nStenographisches Bulletin der Bundesversammlung\n"
             "Vormittagssitzung vom 8. Februar 1926.\nVoranschlag des Bundes für 1926."]
    # Base-14 fonts have no em dash: the scans' "— 2 —" is written "- 2 -".
    pages += [f"8. Februar 1926\n- {n} -\nText der Seite {n}, lang genug fuer eine Textschicht."
              for n in range(2, 9)] + [""]   # page 9 has no text layer
    pdf = tmp_path / "20030004.pdf"
    _make_pdf(pdf, pages)
    calls = []

    def fake_ocr(page):
        calls.append(page.number)
        return "8. Februar 1926\n- 9 -\nText von Tesseract erkannt, Seite neun."
    out = ah.parse_pdf(pdf, ocr=fake_ocr)
    assert out["has_catalogue_sheet"] and out["meta"]["ref_no"] == 20030004
    ps = out["pages"]
    assert len(ps) == 9 and calls == [8]
    assert [p["printed_page"] for p in ps] == list(range(1, 10))
    assert all(p["page_certain"] for p in ps)
    assert ps[0]["text"].startswith("Nationalrat")                     # #ST# removed
    assert ps[8]["ocr_source"] == "tesseract" and ps[0]["ocr_source"] == "bar_text_layer"
    assert ah.masthead_series(ps[0]["text"]) == "sten"
    no_ocr = ah.parse_pdf(pdf, ocr=None)
    assert no_ocr["pages"][8]["ocr_source"] == "bar_text_layer" and no_ocr["pages"][8]["text"] == ""


def test_masthead_series():
    assert ah.masthead_series("Nationalrat\nAmtliches Bulletin der Bundesversammlung\n1985") == "amtl"
    assert ah.masthead_series("Conseil national\nBulletin sténographique de l'Assemblée") == "sten"
    assert ah.masthead_series("nur Text") is None


# ---------------------------------------------------------------- cites

@pytest.mark.parametrize("args,expected", [
    (("sten", 1925, "N", 123, None, "de"), "Sten.Bull. NR 1925 S. 123"),
    (("sten", 1925, "S", 45, None, "de"), "Sten.Bull. SR 1925 S. 45"),
    (("sten", 1925, "N", 123, None, "fr"), "Bull. stén. CN 1925 p. 123"),
    (("sten", 1925, "S", 45, None, "fr"), "Bull. stén. CE 1925 p. 45"),
    (("sten", 1925, "N", 123, None, "it"), None),
    (("sten", 1925, "N", 123, 124, "de"), "Sten.Bull. NR 1925 S. 123 f."),
    (("sten", 1925, "N", 123, 126, "de"), "Sten.Bull. NR 1925 S. 123–126"),
    (("sten", 1925, "V", 12, None, "de"), None),
    (("amtl", 1985, "N", 123, None, "de"), "AB 1985 N 123"),
    (("amtl", 1985, "S", 123, None, "fr"), "BO 1985 CE 123"),
    ((None, 1985, "N", 123, None, "de"), None),
    (("sten", 1925, "N", None, None, "de"), None),
])
def test_hist_citation_forms(args, expected):
    assert cv.hist_citation(*args) == expected


def test_hist_page_cites_need_the_switch():
    assert cv._hist_cite_block({}, "sten", 1925, "N", 5)["citation_string_de"] is None
    meta = {"hist_page_cites_councils": "N"}
    assert cv._hist_cite_block(meta, "sten", 1925, "N", 5)["citation_string_de"] == "Sten.Bull. NR 1925 S. 5"
    assert cv._hist_cite_block(meta, "sten", 1925, "S", 5)["citation_string_de"] is None
    unc = cv._hist_cite_block(meta, "sten", 1925, "N", 5, certain=False)
    assert unc["citation_string_de"] is None and unc["page_status"] == "uncertain"


# ---------------------------------------------------------------- builder layers

def _parsed(path: Path, recs):
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


HIST_RECS = [
    {"id": 20030004, "list": {"id": 20030004, "title": "Voranschlag", "council": "NR",
                              "category": "Vorlage des Bundesrates", "listed_year": 1926},
     "meta": {"titles": ["Voranschlag des Bundes für 1926. Ermächtigung.",
                         "Budget de la Confédération pour 1926. Autorisation."],
              "year": 1926, "volume": "I", "session": "Februarsession", "council": "N",
              "sitting": "01", "business_number": "2014", "date_iso": "1926-02-08",
              "page_from": 1, "page_to": 2},
     "has_catalogue_sheet": True,
     "pages": [
         {"pdf_page": 1, "printed_page": 1, "page_certain": True, "ocr_source": "bar_text_layer",
          "text": "Stenographisches Bulletin der Bundesversammlung\nDie Zolleinnahmen sind gestiegen."},
         {"pdf_page": 2, "printed_page": None, "page_certain": False, "ocr_source": "tesseract",
          "text": "Die Tabakzölle und die Benzinzölle werden besprochen."}]},
    {"id": 20030000, "list": {"id": 20030000, "title": "Umschlag", "listed_year": 1926},
     "meta": {"titles": ["Umschlag"], "year": 1926, "volume": "I", "council": "N",
              "date_iso": "1926-02-08", "page_from": 0, "page_to": 0},
     "has_catalogue_sheet": True,
     "pages": [{"pdf_page": 1, "printed_page": None, "page_certain": False,
                "ocr_source": "bar_text_layer", "text": "Zolleinnahmen Umschlag"}]},
    {"id": 20090001, "list": {"id": 20090001, "title": "Doppelt", "listed_year": 1999},
     "meta": {"titles": ["Doppelt in Curia Vista"], "year": 1999, "volume": "V", "council": "N",
              "date_iso": "1999-12-07", "page_from": 2400, "page_to": 2400},
     "has_catalogue_sheet": True,
     "pages": [{"pdf_page": 1, "printed_page": 2400, "page_certain": True,
                "ocr_source": "bar_text_layer", "text": "Zolleinnahmen im Dezember 1999"}]},
]


@pytest.fixture()
def full_snapshot(snapshot):  # noqa: F811
    """The curia_vista fixture plus a Vorstoss with texts and a relation."""
    for lang, txt, ans in (("DE", "<p>Ich frage den Bundesrat nach den Zolleinnahmen.</p>",
                            "<p>Der Bundesrat antwortet: die Zolleinnahmen steigen.</p>"),
                           ("FR", "<p>Je demande au Conseil fédéral les recettes douanières.</p>", None),
                           ("IT", None, None)):
        rows = [json.loads(line) for line in gzip.open(snapshot / f"Business.{lang}.ndjson.gz", "rt")]
        rows.append({"ID": 19911039, "BusinessShortNumber": "91.1039", "BusinessType": 12,
                     "BusinessTypeName": {"DE": "Einfache Anfrage", "FR": "Question ordinaire",
                                          "IT": "Interrogazione ordinaria"}[lang],
                     "BusinessTypeAbbreviation": "A", "Title": "Zolleinnahmen",
                     "SubmissionDate": _date("1991-03-21"), "BusinessStatusText": "Erledigt",
                     "SubmittedBy": "Ruf Markus", "SubmissionCouncilAbbreviation": "NR",
                     "FirstCouncil1Abbreviation": "NR", "SubmittedText": txt,
                     "FederalCouncilResponseText": ans, "Proceedings": "SDA-Text, nie speichern"})
        _gz(snapshot / f"Business.{lang}.ndjson.gz", rows)
    _gz(snapshot / "RelatedBusiness.DE.ndjson.gz", [
        {"BusinessNumber": 19911039, "BusinessShortNumber": "91.1039", "RelatedBusinessNumber": 19990018,
         "RelatedBusinessShortNumber": "99.018", "RelatedBusinessTitle": "Spielbankengesetz",
         "RelatedBusinessTypeAbbreviation": "BRG"}])
    return snapshot


@pytest.fixture()
def built_full(full_snapshot, tmp_path):
    hist = tmp_path / "pages.jsonl.gz"
    _parsed(hist, HIST_RECS)
    out = tmp_path / "curia_vista.db"
    stats = build(full_snapshot, out, ["N"], hist=hist, hist_page_cites=["N"])
    return out, stats


def test_builder_loads_geschaeft_texts_and_never_proceedings(built_full):
    out, stats = built_full
    assert stats["geschaefte"] == 2 and stats["business_texts"] == 3
    conn = sqlite3.connect(f"file:{out}?mode=ro&immutable=1", uri=True)
    rows = conn.execute("SELECT language, kind, text FROM business_texts ORDER BY language, kind").fetchall()
    assert rows == [
        ("de", "federal_council_response", "Der Bundesrat antwortet: die Zolleinnahmen steigen."),
        ("de", "submitted_text", "Ich frage den Bundesrat nach den Zolleinnahmen."),
        ("fr", "submitted_text", "Je demande au Conseil fédéral les recettes douanières.")]
    dump = "\n".join(conn.iterdump())
    assert "SDA-Text" not in dump


def test_builder_loads_historical_layer(built_full):
    out, stats = built_full
    h = stats["historical"]
    assert h["units"] == 3 and h["debate_units"] == 2 and h["pages"] == 4
    assert h["pages_certain"] == 2 and h["pages_tesseract"] == 1
    conn = sqlite3.connect(f"file:{out}?mode=ro&immutable=1", uri=True)
    assert conn.execute("SELECT series, front_matter, after_curia_vista FROM hist_units "
                        "WHERE unit_id = 20030004").fetchone() == ("sten", 0, 0)
    assert conn.execute("SELECT after_curia_vista FROM hist_units WHERE unit_id = 20090001").fetchone() == (1,)
    meta = dict(conn.execute("SELECT key, value FROM meta"))
    assert meta["hist_page_cites_councils"] == "N"


def test_builder_without_hist_has_empty_historical_tables(snapshot, tmp_path):  # noqa: F811
    out = tmp_path / "cv.db"
    stats = build(snapshot, out, ["N"])
    assert "historical" not in stats
    conn = cv.open_ro(out)
    assert not cv.has_historical(conn)
    assert cv.read_meta(conn)["hist_page_cites_councils"] == ""


def test_search_hist_and_get_hist_unit(built_full):
    conn = cv.open_ro(built_full[0])
    hits = cv.search_hist(conn, "Zolleinnahmen")
    assert [h["unit_id"] for h in hits] == [20030004]           # no front matter, no 1999-12 double
    h = hits[0]
    assert h["citation_string_de"] == "Sten.Bull. NR 1926 S. 1" and h["ocr"] is True
    assert h["pdf_url"].endswith("viewOrigDoc/20030004.pdf?ID=20030004")
    u = cv.get_hist_unit(conn, 20030004)
    assert [p["citation_string_de"] for p in u["pages"]] == ["Sten.Bull. NR 1926 S. 1", None]
    assert u["pages"][1]["ocr_source"] == "tesseract"
    assert u["citation_string_de"] is None                       # not every page certain
    assert "Bundesarchiv" in u["attribution"] and "OCR" in u["attribution"]
    assert cv.get_hist_unit(conn, 1) is None


def test_get_business_spine(built_full):
    conn = cv.open_ro(built_full[0])
    b = cv.get_business(conn, "91.1039")
    assert b["type"] == "Einfache Anfrage" and b["submitted_by"] == "Ruf Markus"
    assert b["texts"]["de"]["federal_council_response"]["text"].startswith("Der Bundesrat antwortet")
    assert b["texts"]["de"]["submitted_text"]["label"] == "Eingereichter Text"
    assert "it" not in b["texts"]
    assert b["related"] == [{"business": "99.018", "title": "Spielbankengesetz", "type": "BRG"}]
    assert b["url"].endswith("AffairId=19911039")
    assert "Parlamentsdienste" in b["attribution"]
    assert set(cv.get_business(conn, "91.1039", "fr")["texts"]) == {"fr"}
    assert cv.get_business(conn, "12.345") is None
    hits = cv.search_business_texts(conn, "Zolleinnahmen", kind="federal_council_response")
    assert [(h["business"], h["kind"]) for h in hits] == [("91.1039", "federal_council_response")]


# ---------------------------------------------------------------- MCP / REST

@pytest.fixture()
def server(built_full, monkeypatch):
    import mcp_server as m
    monkeypatch.setattr(m, "CURIA_VISTA_DB_PATH", built_full[0])
    return m


def test_search_debates_merges_historical_hits(server):
    out = asyncio.run(server._call_tool_json("search_debates", {"query": "Zolleinnahmen"}))
    assert [r.get("unit_id") for r in out["results"]] == [20030004]
    assert "Bundesarchiv" in out["historical_attribution"]
    # A window entirely after the 1999 Wintersession start skips the scans.
    late = server.search_debates(query="Zolleinnahmen", date_from="1999-12-06")
    assert late["results"] == []
    # Speaker / business filters cannot apply to the scans.
    assert server.search_debates(query="Zolleinnahmen", speaker="Muster")["results"] == []


def test_search_debates_scope_vorstoesse(server):
    out = server.search_debates(query="Zolleinnahmen", scope="vorstoesse")
    assert {(r["business"], r["language"]) for r in out["results"]} == {("91.1039", "de")}
    assert "get_business" in out["note"]
    assert "error" in server.search_debates(query="x", scope="nope")


def test_get_debate_unit_and_get_business_tools(server):
    u = asyncio.run(server._call_tool_json("get_debate", {"unit_id": 20030004}))
    assert u["pages"][0]["citation_string_de"] == "Sten.Bull. NR 1926 S. 1"
    p = server.get_debate(hist_page_id=u["pages"][1]["hist_page_id"])
    assert p["pages"][1].get("requested") is True
    assert server.get_debate(unit_id=999)["found"] is False
    b = asyncio.run(server._call_tool_json("get_business", {"business": "91.1039", "language": "de"}))
    assert b["submitted_by"] == "Ruf Markus" and set(b["texts"]) == {"de"}
    assert "error" in server.get_business("BGE 1")
    assert server.get_business("12.345")["found"] is False
    assert "get_business" in {t.name for t in server._list_tools()}


def test_new_tool_and_routes_are_counted(server):
    from metric_tools import METRIC_TOOLS
    assert "get_business" in METRIC_TOOLS
    assert server._classify_rest_metric("/api/business/91.1039", 200)[0] in METRIC_TOOLS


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


def test_rest_business_and_historical_routes(rest_client):
    r = rest_client.get("/api/business/91.1039", params={"language": "de"})
    assert r.status_code == 200 and r.json()["submitted_by"] == "Ruf Markus"
    assert rest_client.get("/api/business/12.345").status_code == 404
    assert rest_client.get("/api/business/xyz").status_code == 422
    h = rest_client.get("/api/debates/historical/20030004")
    assert h.status_code == 200 and h.json()["pages"][0]["citation_string_de"] == "Sten.Bull. NR 1926 S. 1"
    assert rest_client.get("/api/debates/historical/1").status_code == 404
    v = rest_client.get("/api/debates", params={"q": "Zolleinnahmen", "scope": "vorstoesse"})
    assert v.status_code == 200 and v.json()["results"][0]["business"] == "91.1039"


def test_historical_data_never_reaches_exports():
    # Same guard as Curia Vista: nothing that exports to CC0 reads these.
    repo = Path(__file__).resolve().parent.parent
    for f in ("publish.py", "search_stack/export_parquet.py"):
        p = repo / f
        if p.exists():
            src = p.read_text(encoding="utf-8")
            assert "ab_historical" not in src and "hist_pages" not in src and "business_texts" not in src


# ---------------------------------------------------------------- joint sittings (V)

def test_joint_sittings_paginate_per_sitting(snapshot, tmp_path):  # noqa: F811
    """V pages continue the Nationalrat numbering at the end of each
    session, so the jump between two V sittings is not a missing marker:
    each sitting derives on its own and its opening text is certain."""
    rows = [json.loads(line) for line in gzip.open(snapshot / "Meeting.DE.ndjson.gz", "rt")]
    rows += [
        {"ID": "7", "IdSession": 4601, "CouncilAbbreviation": "V", "Date": _date("1999-12-08"),
         "Begin": "0800", "MeetingNumber": 1, "SortOrder": 1, "PublicationStatus": "final"},
        {"ID": "8", "IdSession": 4601, "CouncilAbbreviation": "V", "Date": _date("1999-12-15"),
         "Begin": "0800", "MeetingNumber": 2, "SortOrder": 1, "PublicationStatus": "final"}]
    _gz(snapshot / "Meeting.DE.ndjson.gz", rows)
    subj = [json.loads(line) for line in gzip.open(snapshot / "Subject.DE.ndjson.gz", "rt")]
    subj += [{"ID": "70", "IdMeeting": "7", "SortOrder": 1}, {"ID": "80", "IdMeeting": "8", "SortOrder": 1}]
    _gz(snapshot / "Subject.DE.ndjson.gz", subj)
    tr = [json.loads(line) for line in gzip.open(snapshot / "Transcript.DE.ndjson.gz", "rt")]

    def t(id_, subject, date, text):
        return {"ID": str(id_), "Language": "DE", "IdSubject": subject, "SortOrder": 1, "Text": text,
                "MeetingDate": date, "MeetingCouncilAbbreviation": "V", "IdSession": "4601",
                "SpeakerFullName": "Präsident", "SpeakerFunction": "", "PersonNumber": 1,
                "CantonAbbreviation": "", "ParlGroupAbbreviation": "", "LanguageOfText": "DE",
                "Type": 1, "VoteBusinessShortNumber": None}
    tr += [t(70, "70", "19991208", "<p>Vereidigung. [PAGE 1256] Weiter.</p>"),
           t(80, "80", "19991215", "<p>Wahl in den Bundesrat. [PAGE 2144] Ergebnis.</p>")]
    _gz(snapshot / "Transcript.DE.ndjson.gz", tr)
    out = tmp_path / "v.db"
    build(snapshot, out, ["N", "V"])
    conn = sqlite3.connect(out)
    got = conn.execute("SELECT debate_id, page_start, page_end, page_certain FROM passages "
                       "WHERE debate_id IN (70, 80) ORDER BY debate_id").fetchall()
    assert got == [(70, 1255, 1256, 1), (80, 2143, 2144, 1)]


def test_cli_refuses_while_the_bar_lock_is_held(tmp_path, monkeypatch):
    from search_stack.botschaft_historical import _RunLock
    lock = tmp_path / "bar_fetch.lock"
    monkeypatch.setattr(ah, "run_discover", lambda *a, **k: pytest.fail("must not run"))
    with _RunLock(lock):
        rc = ah.main(["--root", str(tmp_path / "ab"), "--lock-file", str(lock), "discover",
                      "--years", "1900"])
    assert rc == 3


def test_cli_fetch_writes_pdfs_and_state(tmp_path):
    root = tmp_path / "ab"
    ah.write_jsonl_atomic(root / "index" / "1926.jsonl",
                          [{"id": 20030004, "listed_year": 1926}, {"id": 20030005, "listed_year": 1926}])
    pdf = b"%PDF-1.4\n" + b"0" * 2048

    def transport(url, headers, timeout):
        return (200, {"content-type": "application/pdf"}, pdf) if "20030004" in url else (404, {}, b"")
    from search_stack.bar_fetcher import PoliteFetcher
    res = ah.run_fetch(root, PoliteFetcher(transport=transport, sleep=lambda s: None))
    assert (res["done"], res["not_found"]) == (1, 1)
    assert ah.pdf_path(root, 1926, 20030004).read_bytes() == pdf
    st = dict(sqlite3.connect(root / "fetch_state.db").execute("SELECT id, status FROM fetch_state"))
    assert st == {20030004: "done", 20030005: "not_found"}
    again = ah.run_fetch(root, PoliteFetcher(transport=transport, sleep=lambda s: None))
    assert again["skipped"] == 1 and again["done"] == 0


def test_discover_ids_finds_undated_units_and_index_dedupes(tmp_path):
    # From 1977 the portal's date filter misses the N/S units: they have no
    # date. Listing by reference-number prefix finds them.
    dated = _units(2, [dt.date(1985, 3, 5)])
    undated = [dict(u, id=20013000 + i, date=None) for i, u in enumerate(_units(130, [dt.date(1985, 3, 6)]))]
    portal = FakePortal(dated + undated)
    ah.run_discover(tmp_path, [1985], _fetcher(portal))
    assert len(list(ah.read_index(tmp_path))) == 2
    res = ah.run_discover_ids(tmp_path, 200000, 200131, _fetcher(portal))
    assert sum(res["blocks"].values()) == 132
    ids = [r["id"] for r in ah.read_index(tmp_path)]
    assert len(ids) == len(set(ids)) == 132          # the two dated ones once, not twice
    first = next(r for r in ah.read_index(tmp_path) if r["id"] == dated[0]["id"])
    assert "q_from" in first                         # the date-window row wins


def test_counts_exclude_front_matter_and_the_1999_overlap(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "ws1_counts", Path(__file__).resolve().parent.parent / "scripts" / "ws1_parliament_counts.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    rows = [
        {"id": 1, "title": "Zolltarif", "year": 1925, "council": "NR", "page_from": 10},
        {"id": 2, "title": "Umschlag", "year": 1925, "council": "NR", "page_from": 0},
        {"id": 3, "title": "Index", "year": 1925, "category": "Jahres-Inhaltsverzeichnisse/Jahres-Rednerlisten"},
        {"id": 4, "title": "Budget 2000", "year": 1999, "council": "NR", "page_from": 2400},
        {"id": 5, "title": "Herbst", "year": 1999, "council": "NR", "page_from": 1900},
        {"id": 6, "title": "Wahl", "year": 1999, "council": "VB", "page_from": 2690, "q_from": "1999-12-06"},
    ]
    for r in rows:
        r["listed_year"] = r["year"]
    ah.write_jsonl_atomic(tmp_path / "index" / "1925.jsonl", rows)
    c = m.ab_index_counts(tmp_path, {"N": 2369, "S": 1009})
    assert c["entries"] == 2 and c["front_matter_excluded"] == 2
    assert c["overlap_with_curia_vista_excluded"] == 2
    assert c["first_year"] == 1925 and c["by_decade"] == {"1920s": 1, "1990s": 1}


# ---------------------------------------------------------------- open-data ZIP (ads)

ADS_META = (
    "Titel,Druckschrifttyp,Jahr,Band,Heft/Dokument,Geschäftsnummer,Datum,Seite von,Seite bis,"
    "Referenznummer,Ganzes Dokument\n"
    "Voranschlag des Bundes für 1926. Ermächtigung.,Amtliches Bulletin der Bundesversammlung,"
    "1926,I,01,2014,08.02.1926,1,9,20030004,(1.2 MB)\n"
    "Umschlag,Amtliches Bulletin der Bundesversammlung,1985,I,0,,04.02.1985,0,0,20013138,(97.6 KB)\n"
    "NR 1. Sitzung vom 17.01.1921,Protokolle der Bundesversammlung,1921,25,7,,17.01.1921,1,33,"
    "100000001,(934.5 KB)\n"
)


def _ads_zip(tmp_path) -> Path:
    import zipfile
    p = tmp_path / "ADS.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("ADS_Scraping_Results/metadata_ads.csv", ADS_META)
        for i in (100000001, 20013138, 20030004):
            z.writestr(f"ADS_Scraping_Results/{i}/{i}.pdf", b"%PDF-1.4 " + str(i).encode() * 500)
            z.writestr(f"ADS_Scraping_Results/{i}/{i}.txt", b"ocr text")
    return p


def _local_range_get(path: Path, log: list):
    data = path.read_bytes()

    def get(url, headers, timeout):
        a, b = headers["Range"].split("=")[1].split("-")
        a, b = int(a), min(int(b), len(data) - 1)
        log.append((a, b))
        return 206, {"content-range": f"bytes {a}-{b}/{len(data)}"}, data[a:b + 1]
    return get


def test_range_file_reads_a_remote_zip(tmp_path):
    from search_stack import ads_zip
    p = _ads_zip(tmp_path)
    calls: list = []
    zf, rf = ads_zip.open_remote_zip("https://example.invalid/ADS.zip",
                                     get=_local_range_get(p, calls), block=256, min_interval=0)
    assert rf.size == p.stat().st_size
    assert zf.read("ADS_Scraping_Results/20030004/20030004.pdf").startswith(b"%PDF-1.4 20030004")
    assert calls and all(b - a < rf.size for a, b in calls)        # never the whole file


def test_range_file_refuses_a_server_without_ranges():
    from search_stack import ads_zip
    with pytest.raises(OSError):
        ads_zip.RangeFile("https://example.invalid/x", get=lambda u, h, t: (200, {}, b"whole file"))


def test_index_and_fetch_from_the_open_data_zip(tmp_path):
    from search_stack import ads_zip
    p = _ads_zip(tmp_path)
    zf, _ = ads_zip.open_remote_zip("https://example.invalid/ADS.zip",
                                    get=_local_range_get(p, []), block=256, min_interval=0)
    root = tmp_path / "ab"
    res = ah.run_index_ads(root, zf=zf)
    assert res == {"series": "AB", "units": 2, "first_year": 1926, "last_year": 1985,
                   "metadata_rows_duplicated": 0, "repaired_from_unit_csv": 0}
    rows = {r["id"]: r for r in ah.read_index(root)}
    assert rows[20030004]["date"] == "1926-02-08" and rows[20030004]["business_number"] == "2014"
    assert rows[20030004]["page_from"] == 1 and rows[20030004]["page_to"] == 9
    assert 100000001 not in rows                                    # Protokolle: other series
    out = ah.run_fetch_ads(root, zf=zf)
    assert out["done"] == 2 and out["not_in_archive"] == 0
    assert ah.pdf_path(root, 1926, 20030004).read_bytes().startswith(b"%PDF-1.4 20030004")
    again = ah.run_fetch_ads(root, zf=zf)
    assert again["done"] == 0 and again["skipped"] == 2
    swb = ah.run_index_ads(root, zf=zf, series="SWB")
    assert swb["units"] == 1 and (root / "index_SWB" / "ads.jsonl").exists()


def test_parse_pdf_sheet_running_onto_a_second_page(tmp_path):
    pdf = tmp_path / "20011118.pdf"
    body = [f"8. Februar 1926\n- {n} -\nText der Seite {n}, lang genug fuer eine Textschicht."
            for n in (1, 2)]
    head, tail = SHEET.split("Dieses Dokument")
    _make_pdf(pdf, body + [head, "Dieses Dokument" + tail], sheet=None)
    out = ah.parse_pdf(pdf, ocr=None)
    m = ah.parse_catalogue_sheet(head)
    assert out["meta"]["ref_no"] == m["ref_no"] == 20030004
    assert len(out["pages"]) == 2                    # the sheet's second page is not a scan page


def test_index_ads_repairs_rows_from_the_unit_csv(tmp_path):
    # metadata_ads.csv repeats one wrong Referenznummer; the unit's own
    # CSV names it correctly.
    import zipfile
    from search_stack import ads_zip
    header = ADS_META.splitlines()[0]
    meta = header + "\n" + "\n".join([
        "A,Amtliches Bulletin der Bundesversammlung,1972,I,01,,01.03.1972,1,2,20000988,(1 KB)",
        "B,Amtliches Bulletin der Bundesversammlung,1972,I,01,,02.03.1972,3,4,20000988,(1 KB)",
        "C,Amtliches Bulletin der Bundesversammlung,1972,I,01,,03.03.1972,5,6,20000990,(1 KB)"]) + "\n"
    p = tmp_path / "ADS.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("ADS_Scraping_Results/metadata_ads.csv", meta)
        for i, t, d in ((20000988, "A", "01.03.1972"), (20000989, "B", "02.03.1972"),
                        (20000990, "C", "03.03.1972")):
            z.writestr(f"ADS_Scraping_Results/{i}/{i}.pdf", b"%PDF")
            z.writestr(f"ADS_Scraping_Results/{i}/{i}.csv",
                       f"{header}\n{t},Amtliches Bulletin der Bundesversammlung,1972,I,01,,{d},1,2,{i},(1 KB)\n")
    zf, _ = ads_zip.open_remote_zip("https://example.invalid/ADS.zip",
                                    get=_local_range_get(p, []), block=256, min_interval=0)
    res = ah.run_index_ads(tmp_path / "ab", zf=zf)
    assert res["units"] == 3 and res["repaired_from_unit_csv"] == 2
    rows = {r["id"]: r for r in ah.read_index(tmp_path / "ab")}
    assert (rows[20000988]["title"], rows[20000989]["title"], rows[20000990]["title"]) == ("A", "B", "C")
    assert rows[20000989]["date"] == "1972-03-02"


def test_series_switches_in_1963():
    assert [ah.series_for_year(y) for y in (1891, 1962, 1963, 1999, None)] == \
        ["sten", "sten", "amtl", "amtl", None]
    assert cv.hist_citation(ah.series_for_year(1962), 1962, "S", 7) == "Sten.Bull. SR 1962 S. 7"
    assert cv.hist_citation(ah.series_for_year(1963), 1963, "S", 7) == "AB 1963 S 7"


def test_other_bundesarchiv_series_load_without_cites(full_snapshot, tmp_path):
    swb = tmp_path / "pages_SWB.jsonl.gz"
    _parsed(swb, [{
        "id": 100000001,
        "list": {"id": 100000001, "title": "NR 1. Sitzung vom 17.01.1921", "series": "SWB",
                 "page_from": 1, "page_to": 33, "listed_year": 1921},
        "meta": {"titles": ["NR 1. Sitzung vom 17.01.1921"], "year": 1921, "volume": "25",
                 "council": "N", "date_iso": "1921-01-17", "page_from": 1, "page_to": 33},
        "has_catalogue_sheet": True,
        "pages": [{"pdf_page": 1, "printed_page": 1, "page_certain": True,
                   "ocr_source": "bar_text_layer", "text": "Protokoll der Sitzung über die Zolleinnahmen"}]},
        {"id": 110000416, "list": {"id": 110000416, "title": "Herbstsession 1985", "series": "UEV",
                                   "listed_year": 1985},
         "meta": {"titles": ["Herbstsession 1985"], "year": 1985, "date_iso": "1985-09-23"},
         "has_catalogue_sheet": True,
         "pages": [{"pdf_page": 1, "printed_page": None, "page_certain": False,
                    "ocr_source": "bar_text_layer", "text": "Übersicht der Verhandlungen"}]}])
    hist = tmp_path / "pages.jsonl.gz"
    _parsed(hist, HIST_RECS)
    out = tmp_path / "cv.db"
    stats = build(full_snapshot, out, ["N"], hist=[hist, swb], hist_page_cites=["N"])
    assert stats["historical"]["debate_units_by_series"] == {
        "sten": 1, "amtl": 1, "protokolle": 1, "uebersicht": 1}   # a missing range is not front matter
    conn = cv.open_ro(out)
    hit = [h for h in cv.search_hist(conn, "Zolleinnahmen") if h["unit_id"] == 100000001][0]
    assert hit["series"] == "protokolle" and hit["citation_string_de"] is None


def test_year_conflict_with_every_neighbour_withholds_cites():
    from search_stack.build_curia_vista_db import _year_conflicts
    ids = [(20027575 + k, 1907) for k in range(12)] + [(20027581, 1970)]
    assert _year_conflicts(ids) == {20027581}
    assert _year_conflicts([(1, 1907), (2, 1908), (3, 1907)]) == set()   # a volume edge is fine
