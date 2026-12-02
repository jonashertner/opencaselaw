"""Offline tests of the WS5 BGEx parity tools: BGE listing census, like-for-like counts,
historical BGE OCR audit scoring."""
from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import bge_historical_ocr_audit as audit  # noqa: E402
import bge_toc_census as toc  # noqa: E402
import bgex_parity_ws5_counts as counts  # noqa: E402


# --------------------------------------------------------------------------- census

CLIR_LISTING = """<html><body><ol>
<li><a href="/ext/eurospider/live/de/php/clir/http/index.php?highlight_docid=atf%3A%2F%2F116-IA-1%3Ade&lang=de">BGE 116 Ia 1</a></li>
<li><a href="/ext/eurospider/live/de/php/clir/http/index.php?highlight_docid=atf%3A%2F%2F116-IA-102%3Ade&lang=de">BGE 116 Ia 102</a></li>
<li><a href="/ext/eurospider/live/de/php/clir/http/index.php?highlight_docid=atf%3A%2F%2F116-IB-5%3Ade&lang=de">BGE 116 Ib 5</a></li>
<li><a href="/ext/eurospider/live/de/php/clir/http/index.php?highlight_docid=atf%3A%2F%2F116-IB-5%3Afr%3Aregeste&lang=de">Regeste</a></li>
</ol></body></html>"""

DFR_INDEX = """<div class="col"><b>BGE 21 I:</b><br/>
<a href="c1021003.html"><strong>3</strong></a>, <a href="https://www.fallrecht.ch/c1021C39.pdf">1239</a>,
<a href="https://www.fallrecht.ch/c2021010.pdf">10</a>, <a href="https://www.fallrecht.ch/c2080010.pdf">10</a></div>"""


def test_clir_listing_parts_and_pages():
    assert toc.parse_clir_listing(CLIR_LISTING) == {"IA": [1, 102], "IB": [5]}


def test_clir_listing_without_list_is_an_error():
    with pytest.raises(ValueError):
        toc.parse_clir_listing("<html>Incapsula incident</html>")


def test_dfr_index_decodes_letter_pages_and_drops_modern_volumes():
    got = toc.parse_dfr_index(DFR_INDEX)
    assert got == {(21, "I"): [3, 1239], (21, "II"): [10]}


# --------------------------------------------------------------------------- counts

def test_bge_key_forms():
    assert counts.bge_key("151 I 3") == (151, "I", 3)
    assert counts.bge_key("116 IA 28") == (116, "IA", 28)
    assert counts.bge_key("BGE_116_Ia_28") == (116, "IA", 28)
    assert counts.bge_key("29_II_217") == (29, "II", 217)
    assert counts.bge_key("garbage") is None


def test_docket_key_folds_evg_twins():
    assert counts.docket_key("B 100/00") == counts.docket_key("B_100/2000") == "B|100|2000"
    assert counts.docket_key("4P.253/1999") == "4P|253|1999"
    assert counts.docket_key("4A_47/2016") == "4A|47|2016"
    assert counts.docket_key("I 345/97") == "I|345|1997"


def test_count_bge_against_listing():
    rows = [{"docket_number": d} for d in ("1_I_3", "1_I_6", "80 I 1", "80 IA 9")]
    listing = {"volumes": {"1": {"parts": {"I": [3, 6, 12]}},
                           "80": {"parts": {"I": [1]}}}}
    b = counts.count_bge(rows, listing)
    assert b["ours_total"] == 4 and b["listed_total"] == 4
    assert b["missing"] == ["BGE 1 I 12"]
    assert b["not_listed"] == ["BGE 80 IA 9"]


def _bger(i, docket, date, text=""):
    return {"decision_id": f"bger_{i}", "docket_number": docket, "decision_date": date,
            "full_text": text}


def test_count_bger_folds_twins_and_finds_bge_overlap():
    shared = " ".join(f"wort{i}" for i in range(400))
    bger = [
        _bger(1, "B 100/00", "2000-05-02"), _bger(2, "B_100/2000", "2000-05-02"),
        _bger(3, "4A_47/2016", "2016-10-03"),
        _bger(4, "5C.1/2000", "2000-03-01", "Sachverhalt " + shared),
        _bger(5, "5C.2/2000", "2000-03-01", "ganz anderer Text " * 50),
        _bger(6, "1P.1/1999", "1999-12-20"),
    ]
    bge = [
        {"decision_id": "bge_142 III 690", "docket_number": "142 III 690", "docket_number_2": None,
         "decision_date": "2016-10-03",
         "full_text": "Urteilskopf\n142 III 690\n88. Extrait ... 4A_47/2016 du 3 octobre 2016"},
        {"decision_id": "bge_126 III 1", "docket_number": "126 III 1", "docket_number_2": None,
         "decision_date": "2000-03-01", "full_text": "Urteilskopf\n126 III 1\n" + shared},
    ]
    g = counts.count_bger(bger, bge, None)
    assert g["rows"] == 6 and g["judgments"] == 5 and g["surplus_rows_folded"] == 1
    assert g["judgments_before_2000"] == 1 and g["judgments_since_2000"] == 4
    assert g["published_as_bge"] == 2
    assert g["overlap_matched_by"] == {"docket": 1, "text": 1}
    assert g["judgments_since_2000_not_bge"] == 2


def test_count_bger_sets_years_against_aza():
    bger = [_bger(1, "4A_1/2018", "2018-01-05"), _bger(2, "4A_2/2018", "2018-02-05")]
    aza = {"counts": {"2018-01": 1, "2018-02": 2}}
    g = counts.count_bger(bger, [], aza)
    assert g["by_year"]["2018"] == {"ours": 2, "aza": 3, "ours_minus_aza": -1}
    assert g["aza_months"]["2018-02"] == {"aza": 2, "ours": 1, "ours_minus_aza": -1}


# --------------------------------------------------------------------------- OCR audit

def test_dfr_code_letter_pages():
    assert audit.dfr_code(1, "I", 3) == "c1001003"
    assert audit.dfr_code(21, "I", 1239) == "c1021C39"
    assert audit.dfr_code(77, "IV", 113) == "c4077113"


def test_words_join_line_hyphens_and_strip_punctuation():
    assert audit.words("Suppen¬\nmehlen der Abtre-\ntungsurkunde Kunz-Sahli A. - « Kauf »") == [
        "Suppenmehlen", "der", "Abtretungsurkunde", "Kunz-Sahli", "A", "Kauf"]


def test_score_counts_a_misread_word_once():
    s = audit.score_excerpt("Kurz vor de:rn 13. Mai, G. Messerli;", "Kurz vor dem 13. Mai, G. Messerli,")
    assert (s["truth_words"], s["word_errors"], s["S"]) == (7, 1, 1)
    assert s["char_errors"] == 4  # ":rn" -> "m" (3) and ";" -> "," (1)


def test_score_insertions_deletions_and_folding():
    s = audit.score_excerpt("Arret du 7 mai mai", "Arrêt du 7 mai 1875")
    assert s["word_errors"] == 2 and s["word_errors_folded"] == 1  # Arret~Arrêt folds


def test_identical_text_scores_zero():
    t = "Das Bundesgericht zieht in Erwägung:\n1. — Nach Art. 1 Abs. 2 MO"
    s = audit.score_excerpt(t, t)
    assert s["word_errors"] == 0 and s["char_errors"] == 0


def test_map_text_to_lines_aligns_through_ocr_noise():
    lines = [{"page": 0, "bbox": [0, 0, 1, 1], "words": ["Das", "Bundesgericht", "zieht"]},
             {"page": 0, "bbox": [0, 1, 1, 2], "words": ["in", "Erwägung", ":"]}]
    ours = "Das Bundesgerieht zieht in Erwägung :".split()
    assert audit.map_text_to_lines(ours, lines) == [0, None, 0, 1, 1, None]


def test_plant_changes_one_inner_word_reproducibly():
    lines = [["Erste", "Zeile"], ["Gesetz", "sehe", "eine", "solche", "Bedingung"], ["Ende"]]
    a = [list(x) for x in lines]
    p = audit.plant(a, random.Random(3))
    assert p["line"] == 1 and p["original"] != p["planted"]
    assert sum(x != y for la, lb in zip(a, lines) for x, y in zip(la, lb)) == 1
    b = [list(x) for x in lines]
    assert audit.plant(b, random.Random(3)) == p


# --------------------------------------------------------------------------- corrections

import json  # noqa: E402

import apply_bge_ocr_corrections as fix  # noqa: E402

SHARD_TEXT = ("59. UrteU vom ö. Dezember 1947 i. S. F. gegen Basel-Stadt.\n"
              "Gesetz sehe eine solche Bedingung nicht vor. Die in Art.\n"
              "13 MStVaufgeführten Voraussetzungen der Ersatzpflicht\n"
              "träfen auf den Beschwerdeführer nicht zu. Freilich habe der BRB vom 27. Aug.\n"
              "dürfe daher für 1946 nicht als Hi1fsdienst-\npflichtiger betrachtet werden.\n"
              "C. Der Regierungsrat beantragt Abweisung.")
SERVED = ("Gesetz sehe eine solche Bedingung nicht vor. Die in Art.\n"
          "13 MStVaufgeführten Voraussetzungen der Ersatzpflicht\n"
          "träfen auf den Beschwerdeführer nicht zu. Freilich habe der BRB vom 27. Aug.\n"
          "dürfe daher für 1946 nicht als Hi1fsdienstpflichtiger betrachtet werden.")
PRINTED = ("Gesetz sehe eine solche Bedingung nicht vor. Die in Art.\n"
           "13 MStV aufgeführten Voraussetzungen der Ersatzpflicht\n"
           "träfen auf den Beschwerdeführer nicht zu. Freilich habe der BRB vom 27. Aug.\n"
           "dürfe daher für 1946 nicht als Hilfsdienst-\npflichtiger betrachtet werden.")


def test_locate_finds_served_excerpt_in_hyphenated_shard_text():
    a, b = fix.locate(SHARD_TEXT, SERVED)
    assert SHARD_TEXT[a:b].startswith("Gesetz sehe") and SHARD_TEXT[a:b].endswith("werden.")


def test_locate_refuses_a_foreign_excerpt():
    assert fix.locate(SHARD_TEXT, "ganz andere Worte " * 20) is None


def test_correct_row_replaces_only_the_span_and_is_idempotent():
    row = {"decision_id": "bge_historical_73_I_387", "court": "bge_historical", "full_text": SHARD_TEXT}
    f = {"decision_id": "bge_73_I_387", "eid": "v73_1", "ours": SERVED, "printed": PRINTED}
    new, status = fix.correct_row(row, [f])
    assert status == ["fixed"]
    assert new["full_text"].startswith("59. UrteU vom ö. Dezember 1947")  # outside the span: untouched
    assert "13 MStV aufgeführten" in new["full_text"] and "Hilfsdienst-\npflichtiger" in new["full_text"]
    assert new["full_text"].endswith("C. Der Regierungsrat beantragt Abweisung.")
    again, status2 = fix.correct_row(new, [f])
    assert status2 == ["already"] and again["full_text"] == new["full_text"]


def test_main_dry_run_then_apply(tmp_path):
    shard = tmp_path / "bge_historical.jsonl"
    other = {"decision_id": "bge_historical_1_I_3", "court": "bge_historical", "full_text": "x"}
    row = {"decision_id": "bge_historical_73_I_387", "court": "bge_historical", "full_text": SHARD_TEXT}
    shard.write_text(json.dumps(other) + "\n" + json.dumps(row, ensure_ascii=False) + "\n")
    corr = tmp_path / "c.jsonl"
    corr.write_text(json.dumps({"decision_id": "bge_73_I_387", "eid": "v73_1",
                                "ours": SERVED, "printed": PRINTED}, ensure_ascii=False) + "\n")
    before = shard.read_text()
    assert fix.main([str(shard), "--corrections", str(corr)]) == 0
    assert shard.read_text() == before
    assert fix.main([str(shard), "--corrections", str(corr), "--apply"]) == 0
    rows = [json.loads(x) for x in shard.read_text().splitlines()]
    assert rows[0] == other and "MStV aufgeführten" in rows[1]["full_text"]
    undo = list(tmp_path.glob("*.undo"))
    assert len(undo) == 1 and not undo[0].name.endswith(".jsonl")
    assert sorted(p.name for p in tmp_path.glob("*.jsonl")) == ["bge_historical.jsonl", "c.jsonl"]


def test_clir_start_page_is_an_empty_part():
    start = '<html><a href="index_atf.php?year=80&volume=V">V</a> Jahre 2020 - 2026</html>'
    assert toc.parse_clir_listing(start) == {}


def test_fraktur_double_hyphen_is_a_hyphen():
    # "Niederlassungs= und" joins like "Niederlassungs- und" would: on both sides alike
    assert audit.words("Hardmeier=Jenny Niederlassungs= und Fabrik=\nanlagen") == [
        "Hardmeier-Jenny", "Niederlassungsund", "Fabrikanlagen"]
    assert audit.words("Niederlassungs= und") == audit.words("Niederlassungs- und")


def test_reading_order_fault_is_told_apart_from_misreads():
    a = "eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf dreizehn vierzehn"
    b = " ".join(reversed(a.split()))
    s = audit.score_excerpt(a, b)
    assert s["word_errors_unordered"] == 0 and s["reading_order_fault"]
    s2 = audit.score_excerpt("eins zwel drei", "eins zwei drei")
    assert s2["word_errors_unordered"] == 1 and not s2["reading_order_fault"]


def test_apply_keeps_the_shard_file_mode(tmp_path):
    shard = tmp_path / "bge_historical.jsonl"
    row = {"decision_id": "bge_historical_73_I_387", "court": "bge_historical", "full_text": SHARD_TEXT}
    shard.write_text(json.dumps(row, ensure_ascii=False) + "\n")
    shard.chmod(0o644)
    corr = tmp_path / "c.jsonl"
    corr.write_text(json.dumps({"decision_id": "bge_73_I_387", "eid": "v73_1",
                                "ours": SERVED, "printed": PRINTED}, ensure_ascii=False) + "\n")
    assert fix.main([str(shard), "--corrections", str(corr), "--apply"]) == 0
    assert shard.stat().st_mode & 0o777 == 0o644


def test_restore_undoes_an_apply_byte_for_byte(tmp_path):
    shard = tmp_path / "bge_historical.jsonl"
    other = {"decision_id": "bge_historical_1_I_3", "court": "bge_historical", "full_text": "x"}
    row = {"decision_id": "bge_historical_73_I_387", "court": "bge_historical",
           "full_text": SHARD_TEXT, "text_segment": {"start": 0}}
    original = json.dumps(other) + "\n" + json.dumps(row, ensure_ascii=False) + "\n"
    shard.write_text(original)
    corr = tmp_path / "c.jsonl"
    corr.write_text(json.dumps({"decision_id": "bge_73_I_387", "eid": "v73_1",
                                "ours": SERVED, "printed": PRINTED}, ensure_ascii=False) + "\n")
    fix.main([str(shard), "--corrections", str(corr), "--apply"])
    assert shard.read_text() != original
    undo = next(tmp_path.glob("*.undo"))
    assert fix.main([str(shard), "--restore", str(undo)]) == 0  # dry run
    assert shard.read_text() != original
    assert fix.main([str(shard), "--restore", str(undo), "--apply"]) == 0
    assert shard.read_text() == original
