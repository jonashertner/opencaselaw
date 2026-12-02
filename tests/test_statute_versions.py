"""Offline tests for statute_versions.db: builder (Fedlex XML tier + BS 1948
tier) and the read side in mcp_server (article history, BS fallback)."""
import gzip
import sqlite3

import pytest

from search_stack import build_statute_versions_db as b

AKN3 = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"
W = "https://fedlex.data.admin.ch/eli/cc/24/233_245_233"
W_OTHER = "https://fedlex.data.admin.ch/eli/cc/30/1_1_1"


def _akn3(art1_text: str) -> bytes:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<akomaNtoso xmlns="{AKN3}"><act><body>
  <article eId="art_1"><num>Art. 1</num><heading>A. Anwendung</heading>
    <paragraph eId="art_1/para_1"><content><p>{art1_text}</p></content></paragraph></article>
  <article eId="art_2"><num>Art. 2</num>
    <paragraph eId="art_2/para_1"><content><p>Jedermann hat in der Ausübung seiner Rechte nach Treu und Glauben zu handeln.</p></content></paragraph></article>
</body></act></akomaNtoso>""".encode()


def _bs(title: str, date: str, arts: list[tuple[str, str]], first=3, last=196) -> str:
    body = "".join(
        f'<article id="art{i}"><num>Art.{n}\n</num><content><p>{t}</p></content></article>'
        for i, (n, t) in enumerate(arts, 1))
    return f"""<?xml version="1.0" encoding="utf-8"?>
<akomaNtoso xmlns="http://www.akomantoso.org/2.0" xmlns:ch="http://www.admin.ch/ch/akn20">
<act><meta><publication date="{date}" vol="4" name="BS"/>
<proprietary source="#sfa-scan"><ch:actFirstPageNumber value="{first}"/><ch:actLastPageNumber value="{last}"/></proprietary></meta>
<preface><p><docTitle>{title}</docTitle></p></preface>
<body>{body}</body></act></akomaNtoso>"""


def _listing():
    url1 = "https://fedlex.data.admin.ch/filestore/x/20210101/de/xml/a.xml"
    url2 = "https://fedlex.data.admin.ch/filestore/x/20230101/de/xml/b.xml"
    return {
        "collected_at": "2026-12-02T00:00:00+00:00",
        "works": {
            W: {"srs": ["210"], "sr": "210", "dd": "1907-12-10", "eif": "1912-01-01"},
            # Same date, repealed before 1948: never a BS candidate.
            W_OTHER: {"srs": ["999"], "sr": "999", "dd": "1907-12-10", "eif": "1908-01-01",
                      "nlif": "1930-01-01"},
        },
        "titles": {W: {"de": {"title": "Schweizerisches Zivilgesetzbuch vom 10. Dezember 1907",
                              "abbr": "ZGB"}},
                   W_OTHER: {"de": {"title": "Schweizerisches Zivilgesetzbuch Nebenerlass"}}},
        "dates": {W: ["1912-01-01", "1947-01-01", "1952-02-22", "2021-01-01", "2022-01-01",
                      "2023-01-01"]},
        "xml": [
            {"consolidation": W + "/20210101", "date": "2021-01-01", "work": W, "lang": "de",
             "url": url1},
            {"consolidation": W + "/20230101", "date": "2023-01-01", "work": W, "lang": "de",
             "url": url2},
        ],
    }


@pytest.fixture()
def built(tmp_path):
    listing = _listing()
    cache = tmp_path / "cache"
    texts = {listing["xml"][0]["url"]: "Das Gesetz findet auf alle Rechtsfragen Anwendung.",
             listing["xml"][1]["url"]: "Das Gesetz findet auf alle Rechtsfragen Anwendung, neu."}
    for url, t in texts.items():
        p = b.cache_path(cache, url)
        p.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(p, "wb") as fh:
            fh.write(_akn3(t))
    bs = tmp_path / "bar" / "BS_1848-1947" / "BS_1947_06"
    bs.mkdir(parents=True)
    # OCR splits the title words; the match must still hold.
    (bs / "BS_1947_06_1.xml").write_text(_bs(
        "Schweizerisches Zivil gesetz buch", "1907-12-10",
        [("1", "Das Gesetz findet auf alle Rechtsfragen An-wendung."),
         ("2", "Jedermann hat in der Ausübung seiner Rechte nach Treu und Glauben zu handeln."),
         ("10", "Zehn."), ("11", "Elf."),
         ("1", "Schlusstitel erster Artikel.")]), encoding="utf-8")
    # An act with no article structure: kept as whole text, tied to nothing.
    (bs / "BS_1947_06_2.xml").write_text(_bs(
        "Bundesbeschluss über etwas", "1920-05-05", []).replace(
        "<body></body>", "<body><p>Der Bundesrat wird ermächtigt.</p></body>"), encoding="utf-8")
    out = tmp_path / "out" / "statute_versions.db"
    stats = b.build(listing, cache, out, bs_dir=tmp_path / "bar")
    return out, stats, listing, cache


def test_build_tiers_and_dedup(built):
    out, stats, _, _ = built
    assert stats["xml_editions"] == 2 and stats["bs_editions"] == 2
    assert stats["bs_editions_tied"] == 1
    c = sqlite3.connect(out)
    # Art. 2 is identical in both XML editions: stored once.
    n2 = c.execute("SELECT COUNT(DISTINCT text_id) FROM edition_articles a JOIN editions e "
                   "USING (edition_id) WHERE e.tier='fedlex_xml' AND a.article_num='2'").fetchone()[0]
    assert n2 == 1
    tier, verb, work, sr, date_app, stand, vol, first = c.execute(
        "SELECT tier, verbatim, work_uri, sr, date_applicability, stand_date, bar_volume, "
        "first_page FROM editions WHERE bar_file='BS_1947_06_1.xml'").fetchone()
    # Tied to the consolidation in force on 1 Jan 1948, not to 1948 itself.
    assert (tier, verb, work, sr, date_app, stand) == (
        "bs_1948", "ocr", W, "210", "1947-01-01", "1948-01-01")
    assert (vol, first) == ("4", 3)
    # Numbering restart: the Schlusstitel Art. 1 gets its own section.
    secs = c.execute("SELECT section FROM edition_articles a JOIN editions e USING (edition_id) "
                     "WHERE e.bar_file='BS_1947_06_1.xml' AND a.article_num='1' ORDER BY ord").fetchall()
    assert [s for (s,) in secs] == ["", "restart_1"]
    body, n = c.execute("SELECT t.body, e.article_count FROM editions e JOIN texts t "
                        "ON t.text_id = e.body_text_id WHERE e.bar_file='BS_1947_06_2.xml'").fetchone()
    assert n == 0 and "ermächtigt" in body
    view = c.execute("SELECT COUNT(*) FROM statute_versions WHERE sr='210'").fetchone()[0]
    assert view == 2 + 2 + 5


def test_swap_keeps_prev_and_refuses_shrink(built, tmp_path):
    out, _, listing, cache = built
    b.build(listing, cache, out, bs_dir=tmp_path / "bar")
    assert out.with_name(out.name + ".prev").exists()
    small = dict(listing, xml=[])
    with pytest.raises(SystemExit):
        b.build(small, cache, out, bs_dir=None)
    assert not out.with_name(out.name + ".tmp").exists()


def test_match_bs_duplicate_treaty_keeps_full_text():
    listing = _listing()
    full = {"file": "BS_1947_41_11.xml", "date": "1907-12-10",
            "title": "Schweizerisches Zivilgesetzbuch", "body_text": "x" * 500}
    ref = {"file": "BS_1947_50_9.xml", "date": "1907-12-10",
           "title": "Schweizerisches Zivilgesetzbuch", "body_text": "x" * 40}
    assert b.match_bs_to_works([full, ref], listing) == {"BS_1947_41_11.xml": W}
    same = dict(ref, body_text="x" * 400)
    assert b.match_bs_to_works([full, same], listing) == {}


def test_consolidation_on():
    assert b.consolidation_on(["1912-01-01", "1947-01-01", "1952-02-22"], "1948-01-01") == "1947-01-01"
    assert b.consolidation_on(["1952-02-22"], "1948-01-01") is None


def test_read_side_versions_and_bs_fallback(built, monkeypatch):
    out, _, _, _ = built
    import mcp_server as m
    monkeypatch.setattr(m, "STATUTE_VERSIONS_DB_PATH", out)
    works = m._statute_article_versions("210", "1", "de")
    assert len(works) == 1
    periods = works[0]["periods"]
    assert [p["tier"] for p in periods] == ["bs_1948", "fedlex_xml", "fedlex_xml"]
    assert periods[0]["ocr"] and periods[0]["verbatim_quotation"] == "not_guaranteed"
    assert periods[0]["applies_until_before"] == "1952-02-22"
    assert periods[1]["source_change"] and periods[1]["changed_after"] == "1947-01-01"
    assert periods[2]["changed_after"] == "2021-01-01"
    assert periods[2]["first_seen_in_edition"] == "2023-01-01"
    assert "source_change" not in periods[2]
    # Art. 2 unchanged across the XML editions: one verbatim period.
    p2 = m._statute_article_versions("210", "2", "de")[0]["periods"]
    assert [p["tier"] for p in p2] == ["bs_1948", "fedlex_xml"]
    assert p2[1]["editions_with_this_text"] == 2

    bs = m._statute_versions_bs_payload(W, "1947-01-01", "de", "210", "1")
    assert bs["text_source"] == "bar_bs_1948_ocr" and bs["ocr"] is True
    assert [a["section"] for a in bs["articles"]] == [""]
    assert bs["bs_source"]["file"] == "BS_1947_06_1.xml"
    # Any other consolidation date: the BS text does not stand for it.
    assert m._statute_versions_bs_payload(W, "1952-02-22", "de", "210", "1") is None


def test_read_side_absent_sidecar(monkeypatch, tmp_path):
    import mcp_server as m
    monkeypatch.setattr(m, "STATUTE_VERSIONS_DB_PATH", tmp_path / "missing.db")
    assert m._statute_article_versions("210", "1", "de") == []
    assert m._statute_versions_bs_payload(W, "1947-01-01", "de", "210", "1") is None


def test_split_merged_articles():
    arts = [
        {"article_num": "964", "heading": "h", "section": "", "footnote": None, "eid": "",
         "text": "1 Zur Löschung bedarf es einer Erklärung. 2 Sie kann im Tagebuch abgegeben "
                 "werden. Art. 965 1 Grundbuchliche Verfügungen dürfen nur auf Grund eines "
                 "Ausweises vorgenommen werden."},
        # A citation of another article is not a header: no sentence end before it.
        {"article_num": "14", "heading": None, "section": "", "footnote": None, "eid": "",
         "text": "1 Ist eine Rechtsfrage nach der Vorschrift von Art. 16 OG zu beurteilen."},
        # The next article exists already: the tail is dropped, not added twice.
        {"article_num": "291", "heading": None, "section": "", "footnote": None, "eid": "",
         "text": "Die Strafe wird nicht angerechnet. Art. 292 Wer der Verfügung nicht Folge leistet."},
        {"article_num": "292", "heading": None, "section": "", "footnote": None, "eid": "",
         "text": "Wer der Verfügung nicht Folge leistet."},
    ]
    out = b.split_merged_articles(arts)
    assert [a["article_num"] for a in out] == ["964", "965", "14", "291", "292"]
    assert out[0]["text"].endswith("abgegeben werden.")
    assert out[1]["text"].startswith("1 Grundbuchliche") and out[1]["heading"] is None
    assert out[3]["text"] == "Die Strafe wird nicht angerechnet."
    assert "Art. 16 OG" in out[2]["text"]


def test_restart_needs_a_continuing_run_and_ocr_digits_are_repaired():
    arts = [{"article_num": n, "section": ""} for n in
            ["217", "218", "218bis", "2l8ter", "219", "220", "1157", "1", "2", "3"]]
    b.repair_ocr_article_numbers(arts)
    assert arts[3]["article_num"] == "218ter"
    arts[3]["article_num"] = "2"          # a misread that the repair cannot fix
    b.assign_restart_sections(arts)
    assert [a["section"] for a in arts] == [""] * 7 + ["restart_1"] * 3


def test_whole_number_words_survive_the_art_prefix_strip():
    """parse_root strips "Art" from "Article premier": 1,593 French BS acts
    had their Art. 1 stored as "icle premier" (2 Dec 2026 VPS build)."""
    arts = [{"article_num": n, "section": ""} for n in
            ["icle premier", "2", "l", "I", "II", "icle unique", "icolo unico",
             "Einziger Artikel"]]
    b.repair_ocr_article_numbers(arts)
    assert [a["article_num"] for a in arts] == [
        "1", "2", "1", "I", "II", "Article unique", "Articolo unico",
        "Einziger Artikel"]
    assert arts[0]["num_ocr"] == "icle premier"
    assert "num_ocr" not in arts[3]


def test_repair_duplicated_numbers_only_where_a_duplicate_fills_a_gap():
    arts = [{"article_num": n} for n in ["63", "64", "66", "66", "67", "70", "72"]]
    b.repair_duplicated_numbers(arts)
    assert [a["article_num"] for a in arts] == ["63", "64", "65", "66", "67", "70", "72"]
    assert arts[2]["num_ocr"] == "66"
    # 70 -> 72 is a gap (Art. 71 repealed), not a misread: untouched.
    assert "num_ocr" not in arts[5] and "num_ocr" not in arts[6]


def test_ambiguous_ocr_number_is_withheld_from_history(tmp_path, monkeypatch):
    listing = _listing()
    listing["xml"] = []
    bs = tmp_path / "bar" / "BS_1947_06"
    bs.mkdir(parents=True)
    (bs / "BS_1947_06_1.xml").write_text(_bs(
        "Schweizerisches Zivilgesetzbuch", "1907-12-10",
        [("1", "Erster."), ("5", "Fünf a."), ("5", "Fünf b."), ("9", "Neun.")]), encoding="utf-8")
    out = tmp_path / "sv.db"
    b.build(listing, None, out, bs_dir=tmp_path / "bar")
    import mcp_server as m
    monkeypatch.setattr(m, "STATUTE_VERSIONS_DB_PATH", out)
    works = m._statute_article_versions("210", "5", "de")
    assert works == [] or works[0]["periods"] == []
    assert m._statute_article_versions("210", "1", "de")[0]["periods"][0]["text"] == "Erster."
    payload = m._statute_versions_bs_payload(W, "1947-01-01", "de", "210", "5")
    assert len(payload["articles"]) == 2 and "ambiguous" in payload["note"]
