"""Report 2026-11-30 (Mnemosyne): Kantonsgericht VS C1 13 98 is served as of
17 March 2015 (the date of the Federal Supreme Court's ruling on appeal, from a
note above the head), C1 25 12 as of 21 June 2026 (a Sunday; the portal's own
error). Both rulings say their date in the head and the closing line.
Fixtures are cut from the served texts. Offline.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import pytest  # noqa: E402

from scripts import restore_vs_dates as vs  # noqa: E402

C1_13_98 = ("Par arrêt du 17 mars 2015 (5D_22/2015), le Tribunal fédéral a rejeté le recours en matière "
            "civile interjeté par W contre ce jugement.\nC1 13 98\nJUGEMENT DU 15 DÉCEMBRE 2014\n"
            "Cour civile II\nComposition de la Cour : ...\nEn fait\nA. Le défunt est décédé.\n"
            "Par ces motifs,\nla Cour civile II prononce :\n1. L'appel est rejeté.\n"
            "Sion, le 15 décembre 2014\n")
C1_25_12 = ("C1 25 12\n\nARRÊT DU 21 MAI 2026\nCour civile II\nEn fait\nA. Contre la décision du 3 mars "
            "2025 du juge de district ...\nPar ces motifs,\nAinsi jugé le 21 mai 2026\n")


def _rec(did, text, dd, pub=None, stamp=None):
    r = {"decision_id": did, "court": "vs_gerichte", "docket_number": did.split("_", 2)[-1],
         "decision_date": dd, "publication_date": pub, "full_text": text}
    if stamp:
        r["date_extraction"] = stamp
    return r


STAMP = {"method": "header_fr", "metadata_date": "2014-12-15", "extracted_date": "2015-03-17"}


@pytest.fixture(autouse=True)
def _portal():
    vs.PORTAL.clear()
    yield
    vs.PORTAL.clear()


def test_head_and_closing_dates():
    assert vs.vs_header_date(C1_13_98) == "2014-12-15"
    assert vs.vs_closing_date(C1_13_98) == "2014-12-15"
    assert vs.vs_header_date(C1_25_12) == "2026-05-21"
    # "la décision du 3 mars 2025" in prose is the decision under appeal
    assert vs.vs_header_date("En fait\nContre la décision du 3 mars 2025 du juge.\n") is None


def test_the_0312_class_is_restored():
    rec = _rec("vs_gerichte_C1 13 98", C1_13_98, "2015-03-17", "2014-12-15", STAMP)
    assert vs.decide(rec) == ("restored", "2014-12-15", True, vs.METHOD)
    out = vs.apply_change(rec, "2014-12-15", True, vs.METHOD, "now")
    assert out["decision_date"] == "2014-12-15" and out["publication_date"] is None
    vs.PORTAL["vs_gerichte_C1 13 98"] = {"date_decision": "2014-12-15", "date_publication": "2015-04-13"}
    out = vs.apply_change(rec, "2014-12-15", True, vs.METHOD, "now")
    assert out["publication_date"] == "2015-04-13"
    assert out["date_restore"]["publication_date"] == {"from": "2014-12-15", "to": "2015-04-13"}


def test_the_portal_error_needs_the_portal():
    rec = _rec("vs_gerichte_C1 25 12", C1_25_12, "2026-06-21", "2026-08-03")
    assert vs.decide(rec)[0] == "unstamped_needs_portal"
    vs.PORTAL["vs_gerichte_C1 25 12"] = {"date_decision": "2026-06-21", "date_publication": "2026-08-03"}
    assert vs.decide(rec) == ("source_corrected", "2026-05-21", False, vs.METHOD_SOURCE)
    vs.PORTAL["vs_gerichte_C1 25 12"] = {"date_decision": "2026-05-21"}
    assert vs.decide(rec)[0] == "unstamped_portal_differs"


@pytest.mark.parametrize("change,outcome", [
    ({"decision_date": "2014-12-15"}, "agrees"),
    ({"date_extraction": {**STAMP, "metadata_date": "2014-12-16"}}, "header_ne_stamp"),
    ({"publication_date": "2015-01-01"}, "pub_ne_stamp"),
    ({"full_text": C1_13_98.replace("Sion, le 15 décembre 2014", "Sion, le 16 décembre 2014")}, "closing_differs"),
    ({"full_text": "Ohne Kopf.\n"}, "no_header"),
    ({"court": "vd_gerichte"}, "other"),
])
def test_everything_else_is_left_alone(change, outcome):
    rec = {**_rec("vs_gerichte_C1 13 98", C1_13_98, "2015-03-17", "2014-12-15", STAMP), **change}
    assert vs.decide(rec)[0] == outcome


def test_dry_run_apply_rerun(tmp_path):
    shard = tmp_path / "vs_gerichte.jsonl"
    rows = [_rec("vs_gerichte_C1 13 98", C1_13_98, "2015-03-17", "2014-12-15", STAMP),
            _rec("vs_gerichte_C1 25 12", C1_25_12, "2026-06-21", "2026-08-03")]
    shard.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    portal = tmp_path / "portal.json"
    portal.write_text(json.dumps({"vs_gerichte_C1 25 12": {"date_decision": "2026-06-21",
                                                           "date_publication": "2026-08-03"}}))
    before = shard.read_bytes()
    assert vs.main([str(shard), "--portal", str(portal)]) == 0 and shard.read_bytes() == before
    assert vs.main([str(shard), "--portal", str(portal), "--apply"]) == 0
    out = [json.loads(l) for l in shard.read_text(encoding="utf-8").splitlines()]
    assert [r["decision_date"] for r in out] == ["2014-12-15", "2026-05-21"]
    assert out[1]["publication_date"] == "2026-08-03"
    assert list(tmp_path.glob("vs_gerichte.jsonl.bak-*"))
    after = shard.read_bytes()
    assert vs.main([str(shard), "--portal", str(portal)]) == 0 and shard.read_bytes() == after
    assert [vs.decide(r)[0] for r in out] == ["already_restored", "already_restored"]
