"""Citation-integrity anomaly checks (quality/checks/citation_anomalies.py).

The load-bearing property is the classifier: it must flag only citations
whose nonexistence is PROVABLE from the BGE series, and must not flag
coverage gaps — the 2026-07-31 recon showed 600k unresolved cantonal
self-citations (WBE_*) that are absences from the corpus, not anomalies in
the decisions. Two hard-won invariants from the same day's verification
pass (each produced a real-world false positive before):

  1. The series index must parse ALL THREE docket formats ("142 II 590",
     "1_I_26", "BGE 136 II 120") and match divisions case-insensitively
     ("120 IA 1" docket vs "BGE 120 Ia 1" citation) — the spaced-only
     pattern dropped 70% of series rows.
  2. Volumes are continuously paginated, so any mid-volume page is a
     plausible deep pin-cite into the case that starts before it
     ("BGE 141 V 312" = 31 pages into BGE 141 V 281). Only pages beyond
     the last case start + window are provably outside the series.
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from quality.checks import citation_anomalies as ca  # noqa: E402
from quality.types import Severity  # noqa: E402


# ── classifier unit tests against a synthetic series index ────────────────

IDX = {
    (142, "II"): [540, 560, 590],       # dense tail: adaptive window = floor 30
    (127, "I"): [1, 200, 450],
    (96, "V"): [1, 60],
}
MAX_VOL = 152


def test_plausible_pincite_is_not_flagged():
    # 612 is within 30 pages of the case starting at 590
    assert ca._classify_bge("BGE 142 II 612", IDX, MAX_VOL) is None


def test_page_beyond_series_is_flagged():
    r = ca._classify_bge("BGE 142 II 650", IDX, MAX_VOL)
    assert r and r.startswith("page_beyond_series")


def test_mid_volume_page_is_a_plausible_deep_pincite():
    # 400 sits 200 pages after the case at 200 — under continuous
    # pagination it lies WITHIN that case, however long the gap
    assert ca._classify_bge("BGE 127 I 400", IDX, MAX_VOL) is None


def test_division_letters_match_case_insensitively():
    # docket side stores "120 IA 1"; citations write "BGE 120 Ia …"
    idx = {(120, "IA"): [1, 50]}
    assert ca._classify_bge("BGE 120 Ia 45", idx, MAX_VOL) is None
    r = ca._classify_bge("BGE 120 Ia 500", idx, MAX_VOL)
    assert r and r.startswith("page_beyond_series")


def test_series_regex_accepts_all_three_docket_formats():
    for docket in ("142 II 590", "1_I_26", "BGE 136 II 120", "120 IA 1"):
        assert ca._BGE_SERIES.match(docket), docket


def test_next_year_volume_gets_grace():
    # a court may cite the new year's volume before we ingest any of it
    assert ca._classify_bge("BGE 153 II 5", IDX, MAX_VOL) is None
    r = ca._classify_bge("BGE 154 II 5", IDX, MAX_VOL)
    assert r and r.startswith("volume_out_of_range")


def test_open_volumes_are_exempt_from_page_and_division_proofs():
    # the newest two volumes are still filling — nothing about their pages
    # or divisions is provable
    idx = {(152, "II"): [1, 40], (151, "V"): [1]}
    assert ca._classify_bge("BGE 152 II 900", idx, MAX_VOL) is None
    assert ca._classify_bge("BGE 151 V 900", idx, MAX_VOL) is None
    assert ca._classify_bge("BGE 151 III 10", idx, MAX_VOL) is None


def test_i_family_is_evaluated_as_a_union():
    # I vs Ia/Ib casefolds both ways in extraction; a family mismatch
    # proves nothing — only a page beyond the family's union does
    idx = {(100, "IA"): [1, 50], (100, "IB"): [1, 80]}
    assert ca._classify_bge("BGE 100 I 60", idx, MAX_VOL) is None
    r = ca._classify_bge("BGE 100 I 300", idx, MAX_VOL)
    assert r and r.startswith("page_beyond_series")


def test_last_case_window_adapts_to_the_volumes_longest_case():
    idx = {(143, "II"): [244, 297, 350]}    # contains a 53-page case
    assert ca._classify_bge("BGE 143 II 400", idx, MAX_VOL) is None
    r = ca._classify_bge("BGE 143 II 404", idx, MAX_VOL)
    assert r and r.startswith("page_beyond_series")


def test_future_volume_is_flagged():
    r = ca._classify_bge("BGE 199 II 5", IDX, MAX_VOL)
    assert r and r.startswith("volume_out_of_range")


def test_era_impossible_division_is_flagged():
    # division V exists only from vol 96 in the fixture; (29, V) is absent
    r = ca._classify_bge("BGE 29 V 177", IDX, MAX_VOL)
    assert r and r.startswith("division_absent_for_volume")


def test_year_as_page_carries_the_ocr_tag():
    r = ca._classify_bge("BGE 127 I 2002", IDX, MAX_VOL)
    assert r and "page_looks_like_year" in r


def test_malformed_token_is_skipped_not_flagged():
    assert ca._classify_bge("BGE irgendwas", IDX, MAX_VOL) is None


# ── end-to-end against a fixture graph ────────────────────────────────────

@pytest.fixture()
def rg(tmp_path, monkeypatch):
    p = tmp_path / "reference_graph.db"
    c = sqlite3.connect(p)
    c.executescript("""
        CREATE TABLE decisions (decision_id TEXT PRIMARY KEY, docket_number TEXT,
            docket_norm TEXT, court TEXT, canton TEXT, language TEXT,
            decision_date TEXT);
        CREATE TABLE decision_citations (source_decision_id TEXT, target_ref TEXT,
            target_type TEXT, mention_count INT, is_prior_instance INT);
        CREATE TABLE citation_targets (source_decision_id TEXT, target_ref TEXT,
            target_decision_id TEXT, match_type TEXT, confidence_score REAL);
    """)
    # the BGE series (complete, tiny) — deliberately in all three docket
    # formats so the index build proves format coverage end-to-end
    c.executemany("INSERT INTO decisions VALUES (?,?,?,?,?,?,?)", [
        ("bge_142 II 540", "142 II 540", "142 II 540", "bge", "CH", "de", "2016-01-01"),
        ("bge_142_II_560", "142_II_560", "142_II_560", "bge", "CH", "de", "2016-06-01"),
        ("bge_BGE_142_II_590", "BGE 142 II 590", "BGE 142 II 590", "bge", "CH", "de", "2016-09-01"),
        # closed-volume anchor: keeps 142 outside the open-volume exemption
        ("bge_150 II 1", "150 II 1", "150 II 1", "bge", "CH", "de", "2024-01-01"),
        # recent citing decisions
        ("bger_1C_1_2026", "1C_1/2026", "1C_1/2026", "bger", "CH", "de", "2026-07-01"),
        ("zh_x_1", "AB.2026.1", "AB.2026.1", "zh_obergericht", "ZH", "de", "2026-07-02"),
        # an old decision outside the window
        ("bger_old", "1C_9/2010", "1C_9/2010", "bger", "CH", "de", "2010-01-01"),
    ])
    c.executemany("INSERT INTO decision_citations VALUES (?,?,?,1,0)", [
        # provably nonexistent BGE (page beyond series) — in window
        ("bger_1C_1_2026", "BGE 142 II 650", "bge"),
        # plausible pin-cite (590+22) — must NOT flag
        ("bger_1C_1_2026", "BGE 142 II 612", "bge"),
        # anachronism: 2026 decision citing a 2028 docket
        ("zh_x_1", "5A_10/2028", "docket"),
        # cantonal self-cite, unresolved — must NOT count as federal-shaped
        ("zh_x_1", "WBE_2015_477", "docket"),
        # unresolved recent federal docket — informational only
        ("zh_x_1", "4A_999/2024", "docket"),
        # nonexistent BGE cited by an OLD decision — the BGE class is
        # corpus-wide (backfills are newly scraped even when decided long
        # ago), so this one COUNTS
        ("bger_old", "BGE 142 II 650", "bge"),
    ])
    # resolve the plausible pin-cite so only the truly unresolved remain
    c.execute("INSERT INTO citation_targets VALUES (?,?,?,?,?)",
              ("bger_1C_1_2026", "BGE 142 II 612", "bge_142 II 590",
               "bge_pincite", 0.85))
    c.commit()
    c.close()
    monkeypatch.setenv("SWISS_CASELAW_REFERENCE_GRAPH", str(p))
    monkeypatch.setenv("OCL_CITATION_ANOMALY_REPORT",
                       str(tmp_path / "report.json"))
    monkeypatch.setenv("OCL_CITATION_ANOMALY_WINDOW_DAYS", "365")
    # hermetic: never fall back to a real output/decisions.db
    monkeypatch.setenv("SWISS_CASELAW_DB", str(tmp_path / "no-decisions.db"))
    return tmp_path


def test_nonexistent_bge_windowed_alert_with_corpus_metric(rg):
    """Alerting metric = recent window (outreach precision); corpus-wide
    total rides along as a QA metric (historical hits are mostly OCR noise
    in OUR scans of 19th-century texts, not court errors)."""
    res = ca.check_nonexistent_bge_citations(None)
    assert res.metric_value == 1, res.message      # only the recent decision
    assert "corpus-wide total 2" in res.message    # backfill case counted here
    assert res.passed
    import json
    rep = json.loads((rg / "report.json").read_text())
    assert rep["nonexistent_bge_total"] == 1
    assert rep["nonexistent_bge_corpus_total"] == 2
    assert rep["nonexistent_bge_corpus_by_reason"] == {"page_beyond_series": 2}
    hit = rep["nonexistent_bge"][0]
    assert hit["decision_id"] == "bger_1C_1_2026"
    assert hit["token"] == "BGE 142 II 650"
    assert hit["reason"].startswith("page_beyond_series")


def test_anachronistic_citation_found(rg):
    res = ca.check_anachronistic_citations(None)
    assert res.metric_value == 1, res.message


def test_unresolved_recent_bger_counts_only_federal_shapes(rg):
    res = ca.check_unresolved_recent_bger(None)
    # 4A_999/2024 counts; WBE_2015_477 (cantonal shape) and the resolved
    # pin-cite do not
    assert res.metric_value == 1, res.message
    assert res.severity == Severity.INFO


def test_absent_graph_skips_gracefully(monkeypatch, tmp_path):
    monkeypatch.setenv("SWISS_CASELAW_REFERENCE_GRAPH",
                       str(tmp_path / "nope.db"))
    res = ca.check_nonexistent_bge_citations(None)
    assert res.passed and res.metric_value == 0


def test_module_is_never_critical():
    assert ca.MODULE_NEVER_CRITICAL is True


# ── bare-form tokens: the FR/IT (ATF/DTF) and continuation-citation path ──
# The graph's extractor recognises only the literal "BGE" prefix, so
# "ATF 143 III 666" is stored docket-typed as bare "143 III 666". Measured
# 2026-08-06: 345,146 bge-typed tokens from DE sources since 2024 vs 283
# from FR — the scan was blind to half the corpus until bare handling.


def test_bare_form_page_beyond_series_is_flagged():
    r = ca._classify_bge("142 II 650", IDX, MAX_VOL, bare=True)
    assert r is not None and "page_beyond_series" in r


def test_bare_form_plausible_pincite_is_not_flagged():
    assert ca._classify_bge("142 II 612", IDX, MAX_VOL, bare=True) is None


def test_bare_form_year_shaped_page_is_a_date_not_an_anomaly():
    """Older French texts write dates with Roman months: '31 III 2004' is
    31 March 2004. Prefixed tokens keep flagging ('BGE 137 V 2010' is a
    real, reported error); bare ones must not."""
    assert ca._classify_bge("31 III 2004", IDX, MAX_VOL, bare=True) is None
    assert ca._classify_bge("96 V 1990", IDX, MAX_VOL, bare=True) is None
    r = ca._classify_bge("BGE 96 V 1990", IDX, MAX_VOL)
    assert r is not None and "page_looks_like_year" in r


def test_bare_form_unreal_division_is_not_a_citation():
    """Roman months VI-XII overlap the bare shape; the series never had
    those divisions, so bare VI+ is noise, while a prefixed wrong division
    stays reportable."""
    assert ca._classify_bge("127 VII 5", IDX, MAX_VOL, bare=True) is None
    r = ca._classify_bge("BGE 127 VII 5", IDX, MAX_VOL)
    assert r is not None and "division_absent_for_volume" in r


def test_bare_form_division_absent_for_volume_is_flagged():
    r = ca._classify_bge("96 II 30", IDX, MAX_VOL, bare=True)
    assert r is not None and "division_absent_for_volume" in r


def test_bare_regex_shape():
    assert ca._BARE_BGE.match("143 III 666")
    assert ca._BARE_BGE.match("120 Ia 45")
    assert not ca._BARE_BGE.match("BGE 143 III 666")
    assert not ca._BARE_BGE.match("2C_45/2019")
    assert not ca._BARE_BGE.match("VB.2018.00411")


# ── text re-read of bare hits: split volumes and the Federal Gazette ──────
# Reports 11-16..12-06: 9 of 17 hits were not the court's error. PDF
# extraction split the volume ("1 43 V 409" = BGE 143 V 409) and the bare
# token kept only the tail; "FF 996 I 120" is a Federal Gazette cite.

TIDX = {
    (143, "V"): [409, 418],
    (139, "V"): [547],
    (141, "V"): [281, 657],
    (96, "V"): [1, 60],
}
TMAX = 152


def test_split_volume_is_explained():
    zh = ("(BGE 145 V 215 E. 5.3.2, 1 43 V 409 E. 4.2.1, 141 V 281 E. 3.7, "
          "13 9 V 547 E. 5.2, 127 V 294 E. 4c)")
    assert ca._text_explains(zh, "43 V 409", TIDX, TMAX) == "split_volume"
    assert ca._text_explains(zh, "9 V 547", TIDX, TMAX) == "split_volume"
    assert ca._text_explains("das Gepräge gibt (BGE 1 41 V 657 E. 4.5.2.1)",
                             "41 V 657", TIDX, TMAX) == "split_volume"


def test_federal_gazette_is_explained():
    fr = ("(Message concernant la révision du droit du divorce, FF 996 I 120). "
          "Dans ce dernier cas")
    assert ca._text_explains(fr, "996 I 120", TIDX, TMAX) == "other_series"


def test_standalone_occurrence_keeps_the_hit():
    # one split occurrence does not excuse a second, standalone one
    t = "vgl. 1 43 V 409 E. 4; ferner 43 V 409 E. 2"
    assert ca._text_explains(t, "43 V 409", TIDX, TMAX) is None
    assert ca._text_explains("siehe BGE 43 V 409", "43 V 409", TIDX, TMAX) is None


def test_rejoined_volume_must_be_a_real_bge():
    # 1 + 96 -> 196: no such volume, so the split reading is not proven
    assert ca._text_explains("E. 2, 1 96 II 30", "96 II 30", TIDX, TMAX) is None
    # 1 + 43 -> 143 V exists, but page 999 lies beyond the volume
    assert ca._text_explains("E. 2, 1 43 V 999", "43 V 999", TIDX, TMAX) is None


def test_digits_inside_a_consideration_number_are_not_a_split():
    # "E. 4.2.1 43 V 409": the 1 belongs to the consideration number
    assert ca._text_explains("E. 4.2.1 43 V 409", "43 V 409", TIDX, TMAX) is None


def test_token_absent_from_text_keeps_the_hit():
    assert ca._text_explains("kein Treffer", "43 V 409", TIDX, TMAX) is None
    assert ca._text_explains("", "43 V 409", TIDX, TMAX) is None


def test_prefixed_tokens_are_never_re_read():
    assert ca._text_explains("1 BGE 43 V 409", "BGE 43 V 409", TIDX, TMAX) is None


def test_end_to_end_split_volume_leaves_the_outreach_list(rg, monkeypatch):
    c = sqlite3.connect(rg / "reference_graph.db")
    c.executemany("INSERT INTO decisions VALUES (?,?,?,?,?,?,?)", [
        ("bge_143 V 409", "143 V 409", "143 V 409", "bge", "CH", "de", "2017-01-01"),
        ("zh_sv_1", "IV.2026.1", "IV.2026.1", "zh_sozialversicherungsgericht",
         "ZH", "de", "2026-07-03"),
    ])
    c.executemany("INSERT INTO decision_citations VALUES (?,?,?,1,0)", [
        ("zh_sv_1", "43 V 409", "docket"),     # split volume: set aside
        ("zh_x_1", "96 V 900", "docket"),      # standalone bare: stays
    ])
    c.commit()
    c.close()
    d = rg / "decisions.db"
    c = sqlite3.connect(d)
    c.execute("CREATE TABLE decisions (decision_id TEXT PRIMARY KEY, full_text TEXT)")
    c.executemany("INSERT INTO decisions VALUES (?,?)", [
        ("zh_sv_1", "zumutbar (BGE 145 V 215 E. 5.3.2, 1 43 V 409 E. 4.2.1)"),
        ("zh_x_1", "wie in 96 V 900 festgehalten"),
    ])
    c.commit()
    c.close()
    monkeypatch.setenv("SWISS_CASELAW_DB", str(d))
    res = ca.check_nonexistent_bge_citations(None)
    import json
    rep = json.loads((rg / "report.json").read_text())
    tokens = {h["token"] for h in rep["nonexistent_bge"]}
    assert tokens == {"BGE 142 II 650", "96 V 900"}, res.message
    assert rep["nonexistent_bge_text_explained_total"] == 1
    gone = rep["nonexistent_bge_text_explained"][0]
    assert gone["token"] == "43 V 409" and gone["explained"] == "split_volume"
    assert res.metric_value == 2


def test_without_a_decisions_db_every_hit_is_kept(rg):
    c = sqlite3.connect(rg / "reference_graph.db")
    c.execute("INSERT INTO decision_citations VALUES ('zh_x_1','96 V 900','docket',1,0)")
    c.commit()
    c.close()
    res = ca.check_nonexistent_bge_citations(None)
    assert res.metric_value == 2, res.message
