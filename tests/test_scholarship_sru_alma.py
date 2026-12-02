"""Alma SRU catalogue harvester (Helveticat, swisscovery) — offline.

Pins: MARCXML → record mapping (ISBN-13, authors without the publisher's
added entry, catalogue_only vs oa_link from 856), year slicing under the
10,000-hit cap with an undated slice, resumption after the budget deadline
without losing finished slices, and refresh scheduling (recent slices every
run, old slices only when stale).
"""
from __future__ import annotations

import json
import re
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scrapers.scholarship import sru_alma  # noqa: E402

FIXTURE = REPO / "tests" / "fixtures" / "scholarship" / "helveticat_sru_page.xml"
CAT = sru_alma.CATALOGUES["helveticat_law"]


def _records():
    _, recs = sru_alma._parse_response(FIXTURE.read_bytes())
    return [sru_alma.marc_to_dict(r, CAT) for r in recs]


def test_fixture_page_parses_count_and_records():
    n, recs = sru_alma._parse_response(FIXTURE.read_bytes())
    assert n == 1358
    assert len(recs) == 3


def test_marc_mapping_book():
    d = _records()[0]
    assert d["source"] == "helveticat_law"
    assert d["source_record_id"] == "helveticat_law:991002170699703976"
    assert d["title"] == '"Jus cogens" : identification and enforcement of peremptory norms'
    assert d["year"] == 2015
    assert d["isbn"] == "9783725571581"
    assert d["language"] == "en"
    assert d["url"] == "https://permalink.snl.ch/bib/sz991002170699703976"
    assert d["access"] == "catalogue_only"
    assert d["classification_ddc"] == ["340"]
    assert d["pub_type"] == "book"
    # the publisher's 710 added entry ($4 pbl) is not an author
    assert d["authors"] == ["Knuchel, Sévrine"]
    assert d["license"] == "NB-open-data"


def test_marc_mapping_isbn10_and_online_copy():
    d = _records()[1]
    assert d["isbn"] == "9783727231247"           # from ISBN-10 3-7272-3124-X
    assert d["online_urls"] == ["https://www.e-helvetica.nb.admin.ch/directAccess?callnumber=bnl-test"]
    assert d["access"] == "oa_link"
    assert d["pub_type"] == "dissertation"        # 502 note


def test_toc_link_is_not_an_online_copy():
    d = _records()[2]
    assert d["online_urls"] == []                  # 856 ind2=2 table of contents
    assert d["access"] == "catalogue_only"
    assert d["year"] is None or d["year"] == 1998


@pytest.mark.parametrize("raw,want", [
    ("3-7272-3124-X", "9783727231247"),
    ("978-3-7255-7158-1 (broschiert)", "9783725571581"),
    ("9783725571581", "9783725571581"),
    ("CHF 98.00", None),
])
def test_normalize_isbn(raw, want):
    assert sru_alma.normalize_isbn(raw) == want


# ── slicing / harvest with a fake catalogue ─────────────────────────────

def _marc(mms: str, year: int | None) -> str:
    f008 = f"230706s{year or '    '}    sz ||||| m||| 00||||ger^^"
    return (
        f'<record xmlns="http://www.loc.gov/MARC21/slim"><leader>01970nam a22005294c 4500</leader>'
        f'<controlfield tag="001">{mms}</controlfield>'
        f'<controlfield tag="008">{f008}</controlfield>'
        f'<datafield tag="245" ind1="1" ind2="0"><subfield code="a">Titel {mms}</subfield></datafield>'
        f'</record>')


def _resp(total: int, recs: list[str]) -> bytes:
    body = "".join(f"<record><recordData>{r}</recordData></record>" for r in recs)
    return (f'<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/">'
            f"<numberOfRecords>{total}</numberOfRecords><records>{body}</records>"
            f"</searchRetrieveResponse>").encode()


class FakeCatalogue:
    """Records keyed by year (None = undated); understands the slice CQL."""

    def __init__(self, by_year: dict):
        self.by_year = by_year
        self.calls = 0

    def _select(self, q: str):
        if " not (" in q:
            return [(y, m) for y, ms in self.by_year.items() if y is None for m in ms]
        m = re.search(r"main_pub_date>=(\d+) and alma.main_pub_date<=(\d+)", q)
        if m:
            lo, hi = int(m.group(1)), int(m.group(2))
        else:
            lo = hi = int(re.search(r"main_pub_date=(\d+)", q).group(1))
        return [(y, mm) for y, ms in sorted(self.by_year.items(), key=lambda kv: kv[0] or 0)
                if y is not None and lo <= y <= hi for mm in ms]

    def __call__(self, url, **kw):
        self.calls += 1
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        hits = self._select(q["query"])
        start, maximum = int(q["startRecord"]), int(q["maximumRecords"])
        page = hits[start - 1:start - 1 + maximum] if maximum else []
        return _resp(len(hits), [_marc(m, y) for y, m in page])


NOW = datetime(2026, 12, 2, tzinfo=timezone.utc)


def test_plan_slices_bisects_under_target_and_adds_undated():
    cat = FakeCatalogue({1990: ["a", "b", "c"], 2010: ["d", "e"], 2026: ["f"], None: ["u"]})
    slices = sru_alma.plan_slices("https://fake", "Q", hi=2027, fetch=cat, target=2)
    covered = sum(s["expected"] for s in slices)
    assert covered == 7
    assert slices[-1]["lo"] is None                 # undated slice last
    assert all(s["expected"] <= 2 or s["lo"] == s["hi"] for s in slices)
    assert any(s["lo"] == s["hi"] == 1990 and s["truncated"] is False for s in slices)


def test_harvest_writes_shard_and_resumes_after_deadline(tmp_path, monkeypatch):
    monkeypatch.setattr(sru_alma, "SLICE_TARGET", 2)
    monkeypatch.setattr(sru_alma, "PAGE_SIZE", 1)
    monkeypatch.setattr(sru_alma.time, "sleep", lambda s: None)
    cat = FakeCatalogue({1990: ["a", "b"], 2000: ["c"], 2010: ["d", "e"], 2026: ["f"]})

    # First run: the deadline passes after the planning step → nothing walked,
    # no shard records, state saved with the plan.
    clock = iter([0.0] + [10_000.0] * 1000)
    monkeypatch.setattr(sru_alma.time, "monotonic", lambda: next(clock))
    s1 = sru_alma.harvest("helveticat_law", output_dir=tmp_path, budget_seconds=5,
                          now=NOW, fetch=cat)
    assert s1["pending"] is True and s1["shard_records"] == 0

    monkeypatch.setattr(sru_alma.time, "monotonic", lambda: 0.0)
    s2 = sru_alma.harvest("helveticat_law", output_dir=tmp_path, budget_seconds=None,
                          now=NOW, fetch=cat)
    assert s2["pending"] is False
    assert s2["shard_records"] == 6
    shard = [json.loads(l) for l in (tmp_path / "helveticat_law.jsonl").read_text().splitlines()]
    assert sorted(r["source_record_id"].split(":")[1] for r in shard) == list("abcdef")
    assert all(r["access"] == "catalogue_only" for r in shard)

    # Same week: nothing is due, the run costs no catalogue request.
    calls_before = cat.calls
    s3 = sru_alma.harvest("helveticat_law", output_dir=tmp_path, now=NOW, fetch=cat)
    assert s3["slices_walked"] == 0 and s3["shard_records"] == 6
    assert cat.calls == calls_before

    # A month on: only the recent slice (2025–2027) is walked again.
    later = NOW.replace(day=31)
    s4 = sru_alma.harvest("helveticat_law", output_dir=tmp_path, now=later, fetch=cat)
    assert s4["slices_walked"] == 1 and s4["shard_records"] == 6
    assert cat.calls - calls_before <= 3


def test_short_slice_is_rejected_not_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(sru_alma.time, "sleep", lambda s: None)

    def liar(url, **kw):                              # announces 100, serves 1
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        return _resp(100, [_marc("x", 2000)] if q["startRecord"] == "1" and q["maximumRecords"] != "0" else [])

    s = {"lo": 2000, "hi": 2000, "expected": 100, "truncated": False}
    out = tmp_path / "2000-2000.jsonl"
    with pytest.raises(RuntimeError):
        sru_alma.harvest_slice(CAT, s, hi_year=2027, out_file=out, rate_limit=0, fetch=liar)
    assert not out.exists()


def test_replan_keeps_old_slice_records_until_new_slices_are_walked(tmp_path):
    sdir = tmp_path / sru_alma.SLICE_DIRNAME / "helveticat_law"
    sdir.mkdir(parents=True)
    rec = lambda i: json.dumps({"source_record_id": f"helveticat_law:{i}", "title": i}) + "\n"
    (sdir / "2010-2025.jsonl").write_text(rec("old1") + rec("old2"))      # last year's plan
    new_plan = [{"lo": 2010, "hi": 2024}, {"lo": 2025, "hi": 2027}]
    (sdir / "2010-2024.jsonl").write_text(rec("old1"))
    assert sru_alma.assemble(tmp_path, "helveticat_law", new_plan) == 2   # old2 kept
    assert (sdir / "2010-2025.jsonl").exists()
    (sdir / "2025-2027.jsonl").write_text(rec("old2") + rec("new"))
    assert sru_alma.assemble(tmp_path, "helveticat_law", new_plan) == 3
    assert not (sdir / "2010-2025.jsonl").exists()                         # cleaned up


def test_non_sorting_markers_are_stripped():
    assert sru_alma._clean("<<Ein>> Christenlich ansehen vnd ordnung /") == "Ein Christenlich ansehen vnd ordnung"
    assert sru_alma._clean("\u0098Der\u009c Bund") == "Der Bund"


def test_transient_catalogue_error_is_retried(tmp_path, monkeypatch):
    monkeypatch.setattr(sru_alma.time, "sleep", lambda s: None)
    diag = (b'<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/" '
            b'xmlns:diag="http://www.loc.gov/zing/srw/diagnostic/"><diagnostics>'
            b'<diag:diagnostic><diag:message>Catalog search has encountered an error'
            b'</diag:message></diag:diagnostic></diagnostics></searchRetrieveResponse>')
    calls = {"n": 0}

    def flaky(url, **kw):
        calls["n"] += 1
        return diag if calls["n"] == 1 else _resp(1, [_marc("x", 2000)])

    s = {"lo": 2000, "hi": 2000, "expected": 1, "truncated": False}
    out = tmp_path / "2000-2000.jsonl"
    assert sru_alma.harvest_slice(CAT, s, hi_year=2027, out_file=out,
                                  rate_limit=0, fetch=flaky) == 1
    assert out.exists() and not out.with_name(out.name + ".tmp").exists()


def test_persistent_catalogue_error_leaves_no_partial(tmp_path, monkeypatch):
    monkeypatch.setattr(sru_alma.time, "sleep", lambda s: None)
    s = {"lo": 2000, "hi": 2000, "expected": 1, "truncated": False}
    out = tmp_path / "2000-2000.jsonl"
    with pytest.raises(RuntimeError):
        sru_alma.harvest_slice(CAT, s, hi_year=2027, out_file=out, rate_limit=0,
                               fetch=lambda url, **kw: b"<not-xml")
    assert not out.exists() and not out.with_name(out.name + ".tmp").exists()


def test_poison_record_is_isolated_and_skipped(tmp_path, monkeypatch):
    """One record breaks every page that contains it; the rest are kept."""
    monkeypatch.setattr(sru_alma.time, "sleep", lambda s: None)
    monkeypatch.setattr(sru_alma, "PAGE_SIZE", 20)
    recs = [_marc(f"r{i}", 2021) for i in range(30)]
    poison = 13                                  # 0-based index → record #14
    diag = (b'<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/" '
            b'xmlns:diag="http://www.loc.gov/zing/srw/diagnostic/"><diagnostics>'
            b'<diag:diagnostic><diag:message>Catalog search has encountered an error'
            b'</diag:message></diag:diagnostic></diagnostics></searchRetrieveResponse>')

    def fetch(url, **kw):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        a, m = int(q["startRecord"]) - 1, int(q["maximumRecords"])
        if a <= poison < a + m:
            return diag
        return _resp(len(recs), recs[a:a + m])

    s = {"lo": 2021, "hi": 2021, "expected": 30, "truncated": False}
    out = tmp_path / "2021-2021.jsonl"
    n = sru_alma.harvest_slice(CAT, s, hi_year=2027, out_file=out, rate_limit=0, fetch=fetch)
    ids = [json.loads(l)["source_record_id"] for l in out.read_text().splitlines()]
    assert n == 29 and "helveticat_law:r13" not in ids and "helveticat_law:r14" in ids


def test_volume_number_and_part_name_kept_in_title():
    rec = ET.fromstring(
        '<record xmlns="http://www.loc.gov/MARC21/slim"><leader>00000nam a2200000 c 4500</leader>'
        '<controlfield tag="001">991</controlfield>'
        '<datafield tag="245" ind1="1" ind2="0"><subfield code="a">Basler Kommentar.</subfield>'
        '<subfield code="n">Bd. 2,</subfield><subfield code="p">Obligationenrecht II</subfield>'
        '</datafield></record>')
    d = sru_alma.marc_to_dict(rec, CAT)
    assert d["title"] == "Basler Kommentar. Bd. 2, Obligationenrecht II"
