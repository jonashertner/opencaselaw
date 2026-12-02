"""Work identity, access classes and the WS4 like-for-like count — offline.

Pins the merge rules (DOI / ISBN / title + year across sources), the trap
found on the Dec 2026 shards (a chapter carries its host book's ISBN and
DOI and must not swallow the book or its sibling chapters), the access
classes, and the count script's arithmetic and oldest-work report.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
for p in (REPO, REPO / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from scrapers.scholarship import works  # noqa: E402
import scholarship_ws4_counts as ws4  # noqa: E402

MAX = 2027


def _keys(rec):
    return works.work_keys(rec, max_year=MAX)


def test_doi_normalised_across_prefixes():
    a = {"doi": "https://doi.org/10.5169/SEALS-633080", "title": "x", "year": 1708}
    b = {"doi": "doi:10.5169/seals-633080", "title": "y", "year": 1708}
    assert "d:10.5169/seals-633080" in _keys(a) and "d:10.5169/seals-633080" in _keys(b)


def test_isbn10_and_13_meet():
    a = {"isbn": "3-7272-3124-X", "title": "Die Haftung des Verwaltungsrates", "year": 2004}
    b = {"all_identifiers": ["urn:isbn:978-3-7272-3124-7"], "title": "Haftung VR", "year": 2004}
    assert "i:9783727231247" in _keys(a) and "i:9783727231247" in _keys(b)


def test_bare_digit_identifier_is_not_an_isbn():
    rec = {"all_identifiers": ["system:9927069710105504"], "title": "t", "year": 1500}
    assert works.isbns_of(rec) == set()


def test_chapter_does_not_take_host_book_identifiers():
    chapter = {"types_raw": ["Book Section"], "pub_type": "book",
               "doi": "10.1000/book", "isbn": "9783725571581",
               "title": "Rechtliche Perspektiven", "year": 2016,
               "authors": ["Büchler, Andrea"]}
    keys = _keys(chapter)
    assert not any(k.startswith(("d:", "i:")) for k in keys)


def test_journal_article_keeps_doi_but_not_isbn():
    art = {"types_raw": ["Journal Article"], "pub_type": "article",
           "doi": "10.1000/art", "isbn": "9783725571581",
           "title": "Zur Auslegung von Art. 8 ZGB im Mietrecht", "year": 2020}
    keys = _keys(art)
    assert "d:10.1000/art" in keys
    assert not any(k.startswith("i:") for k in keys)


def test_title_year_normalisation():
    a = {"title": "Zivile Drohnen – Herausforderungen und Perspektiven", "year": 2018}
    b = {"title": "Zivile Drohnen : Herausforderungen und Perspektiven", "year": 2018}
    assert works.title_key(a, 2018) == works.title_key(b, 2018)
    assert works.title_key(a, 2019) != works.title_key(a, 2018)


def test_generic_or_short_title_needs_author():
    assert works.title_key({"title": "Editorial", "authors": []}, 2015) is None
    a = works.title_key({"title": "Editorial", "authors": ["Müller, Hans"]}, 2015)
    b = works.title_key({"title": "Editorial", "authors": ["Meier, Eva"]}, 2015)
    assert a and b and a != b


def test_year_sanity():
    assert works.clean_year(1471, max_year=MAX) == 1471
    assert works.clean_year(9999, max_year=MAX) is None
    assert works.clean_year("15xx", max_year=MAX) is None


@pytest.mark.parametrize("rec,hft,src,want", [
    ({"license": "CC-BY-4.0"}, True, "zora_law", "full_text"),
    ({"license": "info:eu-repo/semantics/openAccess"}, False, "zora_law", "oa_link"),
    ({"license": "info:eu-repo/semantics/closedAccess"}, False, "zora_law", "catalogue_only"),
    ({"license": "metadata only access"}, False, "boris_law", "catalogue_only"),
    ({"license": "Licence according to publishing contract"}, False, "zora_law", "catalogue_only"),
    ({"license": None, "formats": ["application/pdf"]}, False, "unige_law", "oa_link"),
    ({"license": "https://rightsstatements.org/vocab/InC/1.0/"}, False, "e_periodica_law", "oa_link"),
    ({"license": "PDM 1.0"}, False, "erara_law", "oa_link"),
    ({"access": "catalogue_only", "license": "NB-open-data"}, False, "helveticat_law", "catalogue_only"),
    ({"access": "oa_link"}, False, "swisscovery_law", "oa_link"),
    ({"license": "CC-BY-SA-4.0", "rights_raw": ["info:eu-repo/semantics/embargoedAccess"]},
     False, "x", "catalogue_only"),
])
def test_classify_access(rec, hft, src, want):
    assert works.classify_access(rec, has_full_text=hft, source=src) == want


# ── the count ───────────────────────────────────────────────────────────

def _rec(src, rid, **kw):
    d = {"source": src, "source_record_id": rid}
    d.update(kw)
    return d


def _write(dir_: Path, name: str, recs: list[dict]) -> None:
    (dir_ / f"{name}.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")


def test_count_merges_across_sources_and_reports_best_access(tmp_path):
    _write(tmp_path, "zora_law", [
        _rec("zora_law", "z1", title="Jus cogens: identification and enforcement of peremptory norms",
             year=2015, license="info:eu-repo/semantics/openAccess", types_raw=["Dissertation"]),
        _rec("zora_law", "z2", title="Vom Recht der Stadt Bern und seinen Quellen", year=1990,
             license="info:eu-repo/semantics/closedAccess"),
    ])
    _write(tmp_path, "helveticat_law", [
        _rec("helveticat_law", "h1", title='"Jus cogens" : identification and enforcement of peremptory norms',
             year=2015, isbn="9783725571581", access="catalogue_only"),
        _rec("helveticat_law", "h2", title="Grundriss des schweizerischen Erbrechts", year=2001,
             isbn="3-7272-3124-X", access="catalogue_only"),
    ])
    _write(tmp_path, "swisscovery_law", [
        _rec("swisscovery_law", "s1", title="Grundriss des Erbrechts (2. Aufl.)", year=2001,
             isbns=["9783727231247"], access="catalogue_only"),
        {"_removed": "swisscovery_law:gone"},
    ])
    _write(tmp_path, "erara_law", [
        _rec("erara_law", "e1", title="[Iustiniani Institutiones]", year=1476, license="PDM 1.0"),
        _rec("erara_law", "e2", title="Theses de testamentis", year=None),
    ])
    out, meta = ws4.count(ws4.iter_jsonl(tmp_path), max_year=MAX)
    assert out["records"] == 7
    # z1+h1 (title+year), h2+s1 (ISBN) merge → 5 works
    assert out["works_deduplicated"] == 5
    assert out["works_by_access"] == {"full_text": 0, "oa_link": 3, "catalogue_only": 2}
    assert out["merges_by_key"]["isbn"] == 1 and out["merges_by_key"]["title_year"] == 1
    assert out["works_in_more_than_one_source"] == 2
    assert out["oldest_year"] == 1476
    assert out["oldest_works"][0]["source"] == "erara_law"
    assert out["works_before_1507"] == 1
    assert out["ahead_of_bgex"]["oldest"] is True
    assert out["ahead_of_bgex"]["works"] is False


def test_count_reads_db_read_only_and_dedupes_db_plus_shard(tmp_path):
    db = tmp_path / "legal_scholarship.db"
    conn = sqlite3.connect(db)
    conn.execute("""CREATE TABLE publications (pub_id TEXT, source TEXT, title TEXT,
        authors TEXT, year INTEGER, doi TEXT, isbn TEXT, url TEXT, pdf_url TEXT,
        license TEXT, has_full_text INTEGER, raw_metadata TEXT, pub_type TEXT)""")
    conn.execute("INSERT INTO publications VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        "leges:1", "leges", "Gesetzgebung und Evaluation im Bund heute", "A", 2010,
        None, None, "https://x", None, "OA-Swiss-federal", 1,
        json.dumps({"source": "leges", "source_record_id": "1"}), "article"))
    conn.commit()
    conn.close()
    shard_dir = tmp_path / "shards"
    shard_dir.mkdir()
    _write(shard_dir, "helveticat_law", [
        _rec("helveticat_law", "h9", title="Gesetzgebung und Evaluation im Bund heute",
             year=2010, access="catalogue_only")])
    recs = list(ws4.iter_db(db)) + list(ws4.iter_jsonl(shard_dir))
    out, _ = ws4.count(iter(recs), max_year=MAX)
    assert out["records"] == 2
    assert out["works_deduplicated"] == 1
    assert out["works_by_access"]["full_text"] == 1
