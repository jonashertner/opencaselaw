"""VD's own portal (BLV), LexWork's other languages and PDF-only acts.

Until 2026-12-02 the cantonal mirror held 15,561 acts in force where the
cantons publish about 18,300:

- VD came from LexFind, which carries only the canton's 896 "actes
  majeurs"; the portal also lists 1,859 "actes mineurs" in force
  (commencement orders, credit decrees, electoral decrees). The new
  scraper reads every act from the Base législative vaudoise itself.
- the LexWork scraper skipped every act without a structured document
  (concordats, treaties, annexes), although the portal offers its PDF;
- and it fetched one language per canton, although BE, FR, VS and GR
  publish each act in two or three.

Fixtures are verbatim API answers from prestations.vd.ch, 2026-12-02
(HTML heads stripped).
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scrapers.cantonal_laws import CANTONAL_LAW_SCRAPERS  # noqa: E402
from scrapers.cantonal_laws import vd as vdmod  # noqa: E402
from scrapers.cantonal_laws.lexwork import LexWorkScraper  # noqa: E402
from search_stack.build_cantonal_laws_db import build  # noqa: E402

FIX = REPO / "tests" / "fixtures" / "vd_blv"


def _html(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _json(name: str):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


# ── VD: parsing ──────────────────────────────────────────────────────────

def test_lpa_vd_parses_into_its_articles_with_points_and_clean_headings():
    arts, full = vdmod.parse_act_html(_html("vd_blv_html_173_36_20261202.html"))
    nums = [a["article_num"] for a in arts]
    assert len(arts) == 122
    assert nums[:3] == ["1", "2", "3"] and "27a" in nums and nums[-1] == "119"
    art2 = arts[1]
    assert art2["heading"] == "Champ d'application"
    assert art2["text"].splitlines()[:2] == [
        "1 La présente loi s'applique",
        "a. à toute décision rendue par une autorité administrative ou de "
        "justice administrative du canton ou des communes ;",
    ]
    art17 = next(a for a in arts if a["article_num"] == "17")
    # The amendment marker "[ 7 ]" and its history popup are not text.
    assert art17["heading"] == "Election de domicile"
    assert "Modif." not in full and "[" not in art17["heading"]
    assert full.startswith("LOI 173.36 sur la procédure administrative (LPA-VD)")


def test_a_minor_decree_keeps_its_articles():
    arts, full = vdmod.parse_act_html(_html("vd_blv_html_minor_20261202.html"))
    assert [a["article_num"] for a in arts] == ["1", "2", "3"]
    assert arts[2]["text"].endswith("2 Le présent décret entre en vigueur dès sa publication.")
    assert "DÉCRET 101.00.050923.1" in full


def test_current_version_is_the_one_the_portal_marks_actuelle():
    versions = _json("vd_blv_versions_101_01_20261202.json")
    cur = vdmod.current_version(versions)
    assert cur["versionType"] == "ACTUELLE"
    assert vdmod.current_version([]) is None


def test_minor_acts_are_labelled_so_a_count_can_leave_them_out():
    assert vdmod.category_for("ARRÊTÉ de mise en vigueur", "MINEUR") == "Arrêté (acte mineur)"
    assert vdmod.category_for("LOI sur la procédure administrative", "MAJEUR") == "Loi"
    assert vdmod.category_for("XYZ", "MINEUR") == "acte mineur"


# ── VD: the scraper against recorded API answers ────────────────────────

class _Resp:
    def __init__(self, payload=None, text=""):
        self._payload, self.text = payload, text
        self.content = text.encode("utf-8")

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


@pytest.fixture
def vd_scraper(monkeypatch):
    maj = _json("vd_blv_search_majeur_20261202.json")
    mins = _json("vd_blv_search_mineur_20261202.json")
    calls = []

    def fake_get(self, path, params=None, accept_json=True):
        calls.append((path, params))
        if path == "/":
            return _Resp(text="<html></html>")
        if "rechercher" in path:
            assert "sortBy=COTE" in path, "the portal refuses the search without sortBy"
            return _Resp(maj if "MAJEUR" in path else mins)
        if path.startswith("/api/actes/CONSOLIDE"):
            name = ("vd_blv_versions_173_36_20261202.json" if params["cote"] == "173.36"
                    else "vd_blv_versions_minor_20261202.json")
            return _Resp(_json(name))
        if path.endswith("/html"):
            name = ("vd_blv_html_173_36_20261202.html"
                    if path == "/api/actes/1226c998-06a5-495c-9816-65bb91f3817e/html"
                    else "vd_blv_html_minor_20261202.html")
            return _Resp(text=_html(name))
        raise AssertionError(path)

    monkeypatch.setattr(vdmod.VDScraper, "_get", fake_get)
    s = vdmod.VDScraper()
    s.REQUEST_DELAY = 0
    s.calls = calls
    return s


def test_vd_enumerates_majeurs_and_mineurs(vd_scraper):
    stubs = list(vd_scraper.enumerate_laws())
    assert vd_scraper.portal_count == len(stubs) == (
        len(_json("vd_blv_search_majeur_20261202.json"))
        + len(_json("vd_blv_search_mineur_20261202.json")))
    assert {s["importance"] for s in stubs} == {"MAJEUR", "MINEUR"}


def test_vd_rows_carry_their_portal_id_and_link(vd_scraper):
    stubs = list(vd_scraper.enumerate_laws())
    minor = next(s for s in stubs if s["importance"] == "MINEUR")
    row = vd_scraper.fetch_law(minor)
    assert row["source_key"] == minor["id"]
    assert row["category"].endswith("(acte mineur)")
    assert row["original_url"] == (
        f"{vdmod.BASE_URL}/actes/consolide/{minor['cote']}?id={minor['id']}")
    assert row["text_source"] == "blv" and row["language"] == "fr"
    assert row["is_active"] is True and row["articles"]


def test_vd_refuses_a_page_that_is_not_an_act(vd_scraper, monkeypatch):
    """A 200 maintenance page must raise (the run then keeps the previous
    shard), not become the act's text (review of 2026-12-02)."""
    stubs = list(vd_scraper.enumerate_laws())
    real_get = vdmod.VDScraper._get

    def maintenance(self, path, params=None, accept_json=True):
        if path.endswith("/html"):
            return _Resp(text="<html><body><h1>Maintenance en cours</h1></body></html>")
        return real_get(self, path, params, accept_json)

    monkeypatch.setattr(vdmod.VDScraper, "_get", maintenance)
    with pytest.raises(ValueError, match="not an act page"):
        vd_scraper.fetch_law(stubs[0])


def test_vd_is_registered_as_a_direct_portal():
    assert CANTONAL_LAW_SCRAPERS["VD"] == ("scrapers.cantonal_laws.vd", "VDScraper")


# ── Build: shared numbers, distinct acts ────────────────────────────────

def _row(sr, title, category, key=None):
    r = {"canton": "VD", "sr_number": sr, "title": title, "language": "fr",
         "category": category, "full_text": title,
         "articles": [{"article_num": "1", "heading": "", "text": title}]}
    if key:
        r["source_key"] = key
    return r


def test_acts_sharing_a_cote_each_keep_their_row_and_the_law_keeps_its_name(tmp_path):
    shard = tmp_path / "direct" / "VD.jsonl"
    shard.parent.mkdir(parents=True)
    rows = [_row("101.01", "CONSTITUTION du 14.04.2003 du Canton de Vaud (Cst-VD)", "Constitution", "a"),
            _row("101.01", "DÉCRET du 10.06.2025 ordonnant la convocation des électeurs",
                 "Décret (acte mineur)", "b"),
            _row("101.01", "DÉCRET du 04.12.2024 ordonnant la convocation du corps électoral",
                 "Décret (acte mineur)", "c"),
            _row("101.00.050923.1", "DÉCRET visant à exercer le droit d'initiative",
                 "Décret (acte mineur)", "d")]
    shard.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    db = tmp_path / "out" / "cantonal_laws.db"
    db.parent.mkdir()
    build(tmp_path / "direct", tmp_path / "lexfind", db)
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(*) FROM laws WHERE canton='VD'").fetchone()[0] == 4
    named = {r[0] for r in con.execute(
        "SELECT name FROM law_names WHERE sr_number='101.01'")}
    # The constitution is named; the electoral decrees filed under its
    # number are not (their titles would resolve to the constitution).
    assert any(n.startswith("CONSTITUTION") for n in named)
    assert not any(n.startswith("DÉCRET") for n in named)
    # A minor act with a number of its own stays reachable by its title.
    assert con.execute("SELECT COUNT(*) FROM law_names WHERE sr_number='101.00.050923.1'"
                       ).fetchone()[0] == 1
    # The number answers with the law, not with a decree filed under it.
    top = con.execute(
        """SELECT title FROM laws WHERE sr_number='101.01' AND canton='VD' AND language='fr'
           ORDER BY is_active DESC, (COALESCE(category,'') LIKE '%acte mineur%') ASC,
                    lexfind_id DESC""").fetchone()[0]
    assert top.startswith("CONSTITUTION")
    con.close()


def test_rows_without_source_key_keep_the_old_ids(tmp_path):
    """Every other canton's ids are minted from canton + number, as before."""
    from search_stack.build_cantonal_laws_db import _synthetic_id
    shard = tmp_path / "direct" / "ZG.jsonl"
    shard.parent.mkdir(parents=True)
    shard.write_text(json.dumps({"canton": "ZG", "sr_number": "231.1", "title": "EG",
                                 "language": "de", "full_text": "x", "articles": []}),
                     encoding="utf-8")
    db = tmp_path / "cantonal_laws.db"
    build(tmp_path / "direct", tmp_path / "lexfind", db)
    con = sqlite3.connect(db)
    assert con.execute("SELECT lexfind_id FROM laws").fetchone()[0] == _synthetic_id("ZG", "231.1")
    con.close()


# ── LexWork: every language, and PDF-only acts ──────────────────────────

def _tol(lang, title, json_content=None, pdf=None, langs=("de", "fr")):
    return {"text_of_law": {
        "systematic_number": "161.1", "title": title, "abbreviation": "GSOG",
        "abrogated": False, "publication_enactment": "01.01.2011",
        "selected_version": {
            "json_content": json_content,
            "pdf_link_tol": pdf,
            "available_languages": [{"language": {"iso639_1_code": c}} for c in langs],
        }}}


def _doc(text):
    return {"document": {"content": {"type": "title", "children": [{
        "type": "article", "number": {"de": "Art.&nbsp;1", "fr": "Art.&nbsp;1"},
        "text": {"de": "Zweck", "fr": "But"},
        "children": [{"type": "paragraph",
                      "html_content": {"de": f"<p>{text}</p>", "fr": f"<p>{text}</p>"}}]}]}}}


def _tiny_pdf() -> bytes:
    fitz = pytest.importorskip("fitz")
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "§ 1 Zweck\nDiese Vereinbarung regelt die Zusammenarbeit.")
    data = doc.tobytes()
    doc.close()
    return data


class _LWResp:
    def __init__(self, payload=None, content=b""):
        self._payload, self.content = payload, content

    def json(self):
        return self._payload


def test_lexwork_fetches_every_language_the_portal_lists(monkeypatch):
    s = LexWorkScraper("BE")
    s.REQUEST_DELAY = 0

    def fake_get(path, accept=None):
        lang = path.split("/")[2]
        title = {"de": "Gesetz über die Gerichte", "fr": "Loi sur les tribunaux"}[lang]
        return _LWResp(_tol(lang, title, json_content=_doc(f"Text {lang}")))

    monkeypatch.setattr(s, "_get", fake_get)
    rows = s.fetch_law({"sr_number": "161.1"})
    assert [r["language"] for r in rows] == ["de", "fr"]
    assert rows[1]["title"] == "Loi sur les tribunaux"
    assert rows[1]["articles"][0]["heading"] == "But"
    assert rows[1]["original_url"].endswith("/app/fr/texts_of_law/161.1")
    assert all("_other_languages" not in r for r in rows)
    assert s._cur_lang == "de", "the parser's language is reset after each fetch"


def test_lexwork_reads_an_act_without_structured_text_from_its_pdf(monkeypatch):
    s = LexWorkScraper("SO")
    s.REQUEST_DELAY = 0
    pdf = _tiny_pdf()

    def fake_get(path, accept=None):
        if path.endswith("/pdf_file"):
            return _LWResp(content=pdf)
        return _LWResp(_tol("de", "Vereinbarung", json_content=None,
                            pdf=f"{s.base_url}/api/de/versions/4558/pdf_file", langs=("de",)))

    monkeypatch.setattr(s, "_get", fake_get)
    rows = s.fetch_law({"sr_number": "614.62"})
    assert len(rows) == 1 and rows[0]["text_source"] == "lexwork_pdf"
    assert "Zusammenarbeit" in rows[0]["full_text"]
    assert rows[0]["articles"] and rows[0]["articles"][0]["article_num"] == "1"


def test_lexwork_never_fetches_a_pdf_from_another_host(monkeypatch):
    s = LexWorkScraper("SO")
    s.REQUEST_DELAY = 0
    seen = []

    def fake_get(path, accept=None):
        seen.append(path)
        return _LWResp(_tol("de", "X", json_content=None,
                            pdf="https://elsewhere.example/x.pdf", langs=("de",)))

    monkeypatch.setattr(s, "_get", fake_get)
    assert s.fetch_law({"sr_number": "1"}) is None
    assert len(seen) == 1


def test_lexwork_reads_a_pdf_linked_under_the_cantons_own_domain(monkeypatch):
    """FR links bdlf.fr.ch, OW gdb.ow.ch: the same LexWork instance, which
    fr.clex.ch redirects to. The path is fetched on our own host; 225 PDFs
    of FR, OW, GL and NW were skipped before (2026-12-02 scrape)."""
    s = LexWorkScraper("FR")
    s.REQUEST_DELAY = 0
    pdf = _tiny_pdf()
    seen = []

    def fake_get(path, accept=None):
        seen.append(path)
        if path.endswith("/pdf_file"):
            return _LWResp(content=pdf)
        return _LWResp(_tol("fr", "Convention", json_content=None,
                            pdf="https://bdlf.fr.ch/api/fr/versions/6125/pdf_file",
                            langs=("fr",)))

    monkeypatch.setattr(s, "_get", fake_get)
    rows = s.fetch_law({"sr_number": "121.4"})
    assert len(rows) == 1 and rows[0]["text_source"] == "lexwork_pdf"
    assert seen[-1] == "/api/fr/versions/6125/pdf_file"


@pytest.mark.parametrize("title,label", [
    ("Gesetz über die Organisation der Gerichtsbehörden", "Gesetz"),
    ("Loi sur l'organisation des autorités judiciaires et du Ministère public", "Gesetz"),
    ("Ordonnance d'exécution de la loi sur l'emploi", "Verordnung"),
    ("Règlement concernant la révision du concept salarial", "Reglement"),
    ("Ordinaziun da servetsch per ils organs chantunals", "Verordnung"),
    ("Legge sulla promozione dell'economia", "Gesetz"),
    ("Convention entre les Evêques suisses et le Conseil d'Etat", "Konkordat"),
    ("Arrêté fixant le tarif de l'emploi", ""),          # "emploi" is not "loi"
])
def test_lexwork_category_in_every_language(title, label):
    assert LexWorkScraper("BE")._infer_category({"title": title}) == label


def test_lexwork_act_without_articles_keeps_its_header_text(monkeypatch):
    """BS 170.110 (Verordnung über die Gemeindeaufsicht) has an empty content
    tree; its operative text sits in the header's ingress. 194 BS acts came
    out blank and were dropped before 2026-12-02."""
    s = LexWorkScraper("BS")
    s.REQUEST_DELAY = 0
    payload = json.loads((REPO / "tests/fixtures/lexwork/bs_170_110_show_as_json_20261202.json")
                         .read_text(encoding="utf-8"))
    seen = []

    def fake_get(path, accept=None):
        seen.append(path)
        return _LWResp(payload)

    monkeypatch.setattr(s, "_get", fake_get)
    rows = s.fetch_law({"sr_number": "170.110"})
    assert len(rows) == 1 and rows[0]["text_source"] == "lexwork"
    text = rows[0]["full_text"]
    assert text.startswith("Verordnung über die Gemeindeaufsicht")
    assert "Das Präsidialdepartement nimmt zuhanden des Regierungsrats die Aufsicht" in text
    assert "Gemeindeaufsicht: Verordnung | Gemeinden" not in text, "navigation line dropped"
    assert "[1]" not in text and "\n170.110" not in text
    assert len(seen) == 1, "the PDF is not fetched when the header holds the text"
