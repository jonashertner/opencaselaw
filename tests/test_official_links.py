"""Dead FR / ZG / JU portal links replaced with working official ones (2026-12-20).

13,578 FR, 1,021 JU and 303 ZG rows linked to entscheidsuche.ch helper
downloads that no longer work, and our own FR / ZG links died with the portals'
encryption change. Offline: the portal behaviour was measured live, see
official_links.py.
"""
from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import build_fts5
import official_links as ol
from scrapers.cantonal.base_tribuna import _row_doc_ids_from_stream
from scrapers.cantonal.be_verwaltungsgericht import BEVerwaltungsgerichtScraper
from scrapers.cantonal.fr_gerichte import FRGerichteScraper
from scrapers.cantonal.gr_gerichte import GRGerichteScraper
from scrapers.cantonal.zg_gerichte import ZGVerwaltungsgerichtScraper
from scrapers.cantonal.zg_obergericht import ZGObergerichtScraper

FIXTURES = REPO / "tests" / "fixtures"
FR_PAGE0 = (FIXTURES / "tribuna_fr_page0_base64path_20260914.txt").read_text(encoding="utf-8")
GR_PAGE0 = (FIXTURES / "tribuna_gr_page0_hexpath_20261220.txt").read_text(encoding="utf-8")
ZGVG_PAGE0 = (FIXTURES / "tribuna_zgvg_page0_base64path_20261220.txt").read_text(encoding="utf-8")

HEX = "f18a529e" * 20
ID_A, ID_B, ID_C = "a" * 32, "b" * 32, "c" * 32
FR_HELPER = ("https://entscheidsuche.ch/fr_helper/download.php?pfad=/tribunavtplus/ServletDownload/"
             f"501_2024_19_{HEX}&path={HEX}&pathIsEncrypted=1&dossiernummer=501_2024_19")
FR_HEX = ("https://publicationtc.fr.ch/tribunavtplus/ServletDownload/"
          f"501_2024_19_{HEX}?path={HEX}&pathIsEncrypted=1&dossiernummer=501_2024_19")
FR_B64 = ("https://publicationtc.fr.ch/tribunavtplus/ServletDownload/501_2024_19"
          "?path=AAAADAc0%2Fx%3D&pathIsEncrypted=1&dossiernummer=501_2024_19")
ZG_HELPER = ("https://entscheidsuche.ch/zg_helper/download.php?pfad=/tribunavtplus/ServletDownload/"
             f"Z2_2023_43_{HEX}?path={HEX}&pathIsEncrypted=1&dossiernummer=Z2_2023_43")
ZG_PDF = ("https://obergericht.zg.ch/tribunavtplus/ServletDownload/"
          f"BA_2023_76_{HEX}?path={HEX}&pathIsEncrypted=1&dossiernummer=BA_2023_76")
JU_TAIL = f"ADM_2014_36_{HEX}{{}}path={HEX}&pathIsEncrypted=1&dossiernummer=ADM_2014_36"
JU_HELPER = ("https://entscheidsuche.ch/ju_helper/download.php?pfad=/tribunavtplus/ServletDownload/"
             + JU_TAIL.format("&"))
JU_DIRECT = "https://jurisprudence.jura.ch/tribunavtplus/ServletDownload/" + JU_TAIL.format("?")

FR_LINK = f"https://publicationtc.fr.ch/?dec={ID_A}&index=TC&locale=fr"
FR_PORTAL = "https://publicationtc.fr.ch/"


@pytest.fixture
def seed(monkeypatch):
    docs = {
        "fr_gerichte": {
            "501 2024 19": (("2025-02-03", ID_A, False),),
            "101 2020 1": (("2020-03-01", ID_A, False), ("2020-09-01", ID_B, False)),
            "101 2020 2": (("2020-03-01", ID_A, False), ("2020-03-01", ID_B, False)),
        },
        "zg_obergericht": {
            "Z2 2023 43": (("2023-06-29", ID_B, False),),
            "BA 2023 76": (("2023-12-05", ID_C, False),),
        },
        "zg_verwaltungsgericht": {
            "S 2025 84": (("2025-10-27", ID_A, False), ("2025-10-27", ID_A, True)),
            "V 2024 86": (("2026-03-04", ID_B, False),),
        },
        "gr_gerichte": {
            "S 2006 29": (("2006-05-09", ID_C, False),),
            # twin uploads under one docket and date; the text comparison settled ours
            "ZR1 2023 161": (("2025-08-18", ID_A, False), ("2025-08-18", ID_B, False),
                             ("2025-08-18", ID_A, True)),
        },
    }
    monkeypatch.setattr(ol, "_seed", lambda court: docs[court])


@pytest.mark.parametrize("old", [FR_HELPER, FR_HEX, FR_B64, FR_PORTAL])
def test_fr_links_become_the_portal_permalink(seed, old):
    assert ol.official_links("fr_gerichte", "501_2024_19", "2025-02-03", old, old) == (FR_LINK, None)


def test_zg_helper_and_dead_pdf_links(seed):
    assert ol.official_links("zg_obergericht", "Z2_2023_43", "2023-06-29", ZG_HELPER, ZG_HELPER) == (
        f"https://obergericht.zg.ch/?dec={ID_B}&index=TRI&locale=de", None)
    # 831 rows: portal root as the source, the dead download as the PDF
    assert ol.official_links("zg_obergericht", "BA 2023 76", "2023-12-05",
                             "https://obergericht.zg.ch/", ZG_PDF) == (
        f"https://obergericht.zg.ch/?dec={ID_C}&index=TRI&locale=de", None)


def test_ju_helper_gets_the_court_host_back():
    assert ol.official_links("ju_gerichte", "ADM_2014_36", "2015-03-17", JU_HELPER, JU_HELPER) == (
        JU_DIRECT, JU_DIRECT)
    assert ol.official_links("ju_gerichte", "x", None, JU_DIRECT, None) == (JU_DIRECT, None)
    odd = "https://entscheidsuche.ch/ju_helper/download.php?other=1"
    assert ol.official_links("ju_gerichte", "x", None, odd, None) == ("https://jurisprudence.jura.ch/", None)


def test_date_decides_between_two_rulings_of_one_docket(seed):
    def doc(docket, date):
        return ol.lookup("fr_gerichte", docket, date)
    assert doc("101 2020 1", "2020-09-01") == ID_B
    assert doc("501 2024 19", None) == ID_A            # no date, one document
    assert doc("101 2020 1", None) is None             # no date, two documents
    assert doc("501 2024 19", "2019-01-01") is None    # another ruling: never guessed
    assert doc("101 2020 2", "2020-03-01") is None     # same docket and date twice
    assert doc("999 2020 1", "2020-03-01") is None


def test_without_a_match_the_portal_page_replaces_a_dead_link_only(seed):
    for dead in (FR_HELPER, FR_HEX):
        assert ol.official_links("fr_gerichte", "999 2020 1", "2020-01-01", dead, dead) == (FR_PORTAL, None)
    assert ol.official_links("fr_gerichte", "999 2020 1", "2020-01-01", FR_B64, None) == (FR_B64, None)


def test_missing_seed_file_never_leaves_a_dead_link(monkeypatch, tmp_path):
    monkeypatch.setattr(ol, "SEEDS", tmp_path)
    ol._seed.cache_clear()
    try:
        assert ol.official_links("fr_gerichte", "501 2024 19", "2025-02-03", FR_HELPER, FR_HELPER) == (
            FR_PORTAL, None)
    finally:
        ol._seed.cache_clear()


def test_fourth_column_is_the_date_we_hold(monkeypatch, tmp_path):
    (tmp_path / "zg_obergericht.permalinks.tsv").write_text(
        f"# note\nS 2022 20\t2023-02-01\t{ID_A}\t2022-11-23\nS 2022 20\t2023-02-01\t{ID_B}\n"
        f"Z2 2021 15\t0000-00-00\t{ID_C}\t2022-02-16\n"
        # same portal date twice; the text comparison settled the held one
        f"101 2022 191\t2022-07-21\t{ID_A}\t2022-07-21\n101 2022 191\t2022-07-21\t{ID_B}\t2022-09-06\n",
        encoding="utf-8")
    monkeypatch.setattr(ol, "SEEDS", tmp_path)
    ol._seed.cache_clear()
    try:
        assert ol.lookup("zg_obergericht", "S_2022_20", "2022-11-23") == ID_A
        assert ol.lookup("zg_obergericht", "S 2022 20", "2023-02-01") is None
        assert ol.lookup("zg_obergericht", "Z2 2021 15", "2022-02-16") == ID_C
        assert ol.lookup("zg_obergericht", "Z2 2021 15", "2021-02-16") is None
        assert ol.lookup("zg_obergericht", "101_2022_191", "2022-07-21") == ID_A
        assert ol.lookup("zg_obergericht", "101 2022 191", "2022-09-06") == ID_B
    finally:
        ol._seed.cache_clear()


def test_other_links_and_courts_are_untouched(seed):
    gvp = ("https://bgs.zg.ch/app/de/decrees/8", "https://decwork.zg.ch/api/main/v1/de/decrees_pdf/8")
    assert ol.official_links("zg_obergericht", "JZ 2006 113", "2006-12-01", *gvp) == gvp
    assert ol.official_links("bger", "4A_1/2020", "2020-01-01", "https://www.bger.ch/x", None) == (
        "https://www.bger.ch/x", None)
    assert ol.official_links("fr_gerichte", "501 2024 19", "2025-02-03", None, None) == (None, None)


def test_idempotent(seed):
    for court, docket, date, url in (
        ("fr_gerichte", "501 2024 19", "2025-02-03", FR_HELPER),
        ("fr_gerichte", "999 2020 1", "2020-01-01", FR_HEX),
        ("zg_obergericht", "Z2 2023 43", "2023-06-29", ZG_HELPER),
        ("ju_gerichte", "ADM 2014 36", "2015-03-17", JU_HELPER),
    ):
        once = ol.official_links(court, docket, date, url, url)
        assert ol.official_links(court, docket, date, *once) == once


def test_the_build_applies_it(seed):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(build_fts5.SCHEMA_SQL)
    row = {"decision_id": "fr_gerichte_501_2024_19", "court": "fr_gerichte", "canton": "FR",
           "docket_number": "501_2024_19", "decision_date": "2025-02-03", "language": "fr",
           "full_text": "Arrêt du 3 février 2025. " * 20, "source_url": FR_HELPER, "pdf_url": FR_HELPER,
           "scraped_at": "2026-03-01T00:00:00"}
    assert build_fts5.insert_decision(conn, row)
    got = conn.execute("SELECT source_url, pdf_url FROM decisions").fetchone()
    assert tuple(got) == (FR_LINK, None)


@pytest.mark.parametrize("court", sorted(ol.PERMALINK_PORTALS))
def test_committed_listing_is_well_formed(court):
    path = ol.SEEDS / f"{court}.permalinks.tsv"
    rows = [ln.split("\t") for ln in path.read_text(encoding="utf-8").splitlines()
            if ln and not ln.startswith("#")]
    assert len(rows) > 1000
    assert all(len(r) in (3, 4) and all(re.fullmatch(r"\d{4}-\d\d-\d\d", d) for d in (r[1], *r[3:]))
               and re.fullmatch(r"[0-9a-f]{32}", r[2]) for r in rows)
    ids = [r[2] for r in rows]
    assert len(ids) == len(set(ids)), "one line per portal document"


# ── scraper: new rulings store the permalink ────────────────────────────


def test_listing_rows_carry_their_own_document_id():
    ids = _row_doc_ids_from_stream(FR_PAGE0)
    assert ids["601 2025 145"] == "3e151f20205847cba877a42243a424d8"
    assert ids["602 2026 55"] == "b4550d43ae5846d99a57ae4e03149c22"
    _, rows = FRGerichteScraper()._parse_search_response(FR_PAGE0)
    # the byte-array prefix of this page pairs 605 2025 116 with 601 2025 172's id
    assert ids["605 2025 116"] == "9f99aa5665e647a3bc74b3a339167bc7"
    assert all(r["doc_id"] for r in rows) and len({r["doc_id"] for r in rows}) == len(rows)


def test_a_docket_with_two_documents_on_a_page_gets_no_id():
    table = ["2020-03-01", "101 2020 1", "Arrêt de la Cour", ID_A, ID_B,
             "tribunavtplus.client.db.ERGEBNISSTORE/1167561899"]

    def page(*records):
        return "//OK[2," + "".join(records) + '["' + '","'.join(table) + '"],0,7]'
    one, two = "1,2,3,4,0,0,0,6,", "1,2,3,5,0,0,0,6,"
    assert _row_doc_ids_from_stream(page(one)) == {"101 2020 1": ID_A}
    assert _row_doc_ids_from_stream(page(one, two)) == {}
    assert _row_doc_ids_from_stream(page("1,2,3,5,0,0,0,0,", one)) == {"101 2020 1": ID_A}


def test_new_fr_ruling_is_fetched_by_token_and_stored_with_the_permalink(monkeypatch):
    s = FRGerichteScraper()
    _, rows = s._parse_search_response(FR_PAGE0)
    stub = next(r for r in rows if r["docket_number"] == "601 2025 145")
    stub["decision_id"] = "fr_gerichte_601 2025 145"
    fetched = []

    resp = SimpleNamespace(headers={"Content-Type": "application/pdf"}, content=b"%PDF-1.7")
    monkeypatch.setattr(s, "get", lambda url, **k: fetched.append(url) or resp)
    monkeypatch.setattr(s, "_pdf_text", lambda data: "Arrêt du 13 août 2026 Ie Cour administrative " * 5)
    d = s.fetch_decision(stub)
    assert "ServletDownload/601_2025_145?path=" in fetched[0]
    assert d.source_url == ("https://publicationtc.fr.ch/?dec=3e151f20205847cba877a42243a424d8"
                            "&index=TC&locale=fr")
    # a row without an id is still stored, with the address it came from
    assert s.fetch_decision({**stub, "doc_id": ""}).source_url == fetched[-1]


def test_permalink_settings_match_the_scrapers():
    for cls in (FRGerichteScraper, ZGObergerichtScraper, ZGVerwaltungsgerichtScraper, GRGerichteScraper):
        assert cls.PERMALINK
        assert ol.PERMALINK_PORTALS[cls.COURT_CODE_STR] == (cls.BASE_URL, cls.COURT_FILTER, cls.LOCALE)
    # BE still accepts its hex addresses (5 portals checked 2026-12-20)
    assert not BEVerwaltungsgerichtScraper.PERMALINK
    assert "be_verwaltungsgericht" not in ol.PERMALINK_PORTALS


# ── ZG Verwaltungsgericht and GR (2026-12-20) ────────────────────────────

ZGVG_HEX = ("https://verwaltungsgericht.zg.ch/tribunavtplus/ServletDownload/"
            f"V_2024_86_{HEX}?path={HEX}&pathIsEncrypted=1&dossiernummer=V_2024_86")
ZGVG_B64 = ("https://verwaltungsgericht.zg.ch/tribunavtplus/ServletDownload/S_2025_84"
            "?path=AAAADB30dky%2BnHI%3D&pathIsEncrypted=1&dossiernummer=S_2025_84")
# GR stored the token in the path segment only, no ?path= parameter
GR_HEX = f"https://entscheidsuche.gr.ch/tribunavtplus/ServletDownload/S_2006_29_{HEX}"


def test_zg_verwaltungsgericht_links(seed):
    link = f"https://verwaltungsgericht.zg.ch/?dec={ID_B}&index=TRI&locale=de"
    # 1,337 rows: portal root as the source, the dead download as the PDF
    assert ol.official_links("zg_verwaltungsgericht", "V_2024_86", "2026-03-04",
                             "https://verwaltungsgericht.zg.ch/", ZGVG_HEX) == (link, None)
    assert ol.official_links("zg_verwaltungsgericht", "V 2024 86", "2026-03-04", ZGVG_HEX, None) == (link, None)
    # a working base64 link still gives way to the permalink, which outlives the next key change
    assert ol.official_links("zg_verwaltungsgericht", "S 2025 84", "2025-10-27", ZGVG_B64, None) == (
        f"https://verwaltungsgericht.zg.ch/?dec={ID_A}&index=TRI&locale=de", None)
    # the GVP collection keeps its own links
    gvp = ("https://bgs.zg.ch/app/de/decrees/1350", "https://decwork.zg.ch/api/main/v1/de/decrees_pdf/1350")
    assert ol.official_links("zg_verwaltungsgericht", "V 2009 1", "2009-01-01", *gvp) == gvp


def test_gr_links(seed):
    assert ol.official_links("gr_gerichte", "S_2006_29", "2006-05-09", GR_HEX, GR_HEX) == (
        f"https://entscheidsuche.gr.ch/?dec={ID_C}&index=OG&locale=de", None)
    # twin uploads: the text-compared one wins, never a guess
    assert ol.lookup("gr_gerichte", "ZR1 2023 161", "2025-08-18") == ID_A
    # a held date the portal does not list: the portal page, not another ruling
    assert ol.official_links("gr_gerichte", "S 2006 29", "2006-06-01", GR_HEX, None) == (
        "https://entscheidsuche.gr.ch/", None)


def test_gr_and_zg_verwaltungsgericht_listings_carry_document_ids():
    for cls, page, docket, doc_id in (
        (GRGerichteScraper, GR_PAGE0, "VR3 2026 67", "fec873c13f4746198b68b1bc3d5cacfb"),
        (ZGVerwaltungsgerichtScraper, ZGVG_PAGE0, "S 2025 43", "edcf9ee1b0ff4dd1b3cf0e0f12599177"),
    ):
        ids = _row_doc_ids_from_stream(page)
        assert ids[docket] == doc_id
        _, rows = cls()._parse_search_response(page)
        assert len(rows) == 20 and all(r["doc_id"] for r in rows)
        assert len({r["doc_id"] for r in rows}) == 20
        assert {r["docket_number"]: r["doc_id"] for r in rows} == ids


def test_new_gr_ruling_is_fetched_by_token_and_stored_with_the_permalink(monkeypatch):
    s = GRGerichteScraper()
    _, rows = s._parse_search_response(GR_PAGE0)
    stub = next(r for r in rows if r["docket_number"] == "VR3 2026 67")
    stub["decision_id"] = "gr_gerichte_VR3 2026 67"
    fetched = []
    resp = SimpleNamespace(headers={"Content-Type": "application/pdf"}, content=b"%PDF-1.7")
    monkeypatch.setattr(s, "get", lambda url, **k: fetched.append(url) or resp)
    monkeypatch.setattr(s, "_pdf_text", lambda data: "Urteil vom 27. Oktober 2026 Verwaltungsgericht " * 5)
    d = s.fetch_decision(stub)
    assert "ServletDownload/VR3_2026_67_" in fetched[0]
    assert d.source_url == ("https://entscheidsuche.gr.ch/?dec=fec873c13f4746198b68b1bc3d5cacfb"
                            "&index=OG&locale=de")
