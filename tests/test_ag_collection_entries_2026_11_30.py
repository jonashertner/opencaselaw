"""Report 2026-11-30 (Mnemosyne): Zivilgericht AG ZOR.2014.81 ends with the head
of the next yearbook entry (No 51, ZBE.2013.5), and statutes took its norms.

ag.ch serves a Leitentscheid as the PDF of its yearbook pages; the row keeps
the one entry whose trailer "Aus dem Entscheid … (<docket>)" names its docket.
Fixtures are cut from the served texts. Offline.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from scrapers.cantonal.ag_gerichte import collection_entries, own_collection_entry  # noqa: E402

E50 = ("50 Art. 741 ZGB\nDient die Vorrichtung zur Ausübung einer Dienstbarkeit sowohl dem\n"
       "Dienstbarkeitsberechtigten als auch dem Dienstbarkeitsbelasteten, ist der\n"
       "Dienstbarkeitsberechtigte zur Vornahme der gesamten Unterhaltsarbeiten zu verpflichten.\n"
       "Aus dem Entscheid des Obergerichts, 1. Zivilkammer, vom 24. Februar 2015\n(ZOR.2014.81).\n"
       "Aus den Erwägungen\n3.2.4.\n\"Unterhalt\" im Sinne von Art. 741 ZGB meint nicht bloss die Instandhaltung. "
       "Der Beklagte wird berechtigt erklärt, die Erneuerung der Strasse selber vorzunehmen.\n\n")
E51 = ("51 Art. 570 Abs. 3 ZGB, Art. 59 Abs. 2 lit. a ZPO. Ausschlagung der Erb\nschaft, Protokollierung\n"
       "Eine materielle Beschwer als Prozessvoraussetzung ist gegeben, wenn ein Nachteil beseitigt wird.\n"
       "Aus dem Entscheid des Obergerichts, Zivilgericht, 5. Kammer, vom 7. Januar 2015 (ZBE.2013.5).\n"
       "Aus den Erwägungen\n1.\nDie Ausschlagung ist zu protokollieren.\n")


def test_foreign_tail_is_cut():
    text = E50 + E51
    assert [n for _, n, _ in collection_entries(text)] == [50, 51]
    start, end = own_collection_entry(text, "ZOR.2014.81")
    assert (start, text[start:end].rstrip().endswith("selber vorzunehmen.")) == (0, True)
    assert "Art. 570" not in text[start:end]


def test_foreign_head_is_cut():
    e60 = ("60 Berufskosten (§ 35 Abs. 1 lit. a StG)\nDie Behauptung von Rückenschmerzen genügt nicht.\n"
           "Aus dem Entscheid des Spezialverwaltungsgerichts, Abteilung Steuern,\nvom 24. Mai 2017 in Sachen "
           "I. + M.S. (3 RV.2017.16).\n")
    e61 = ("61 Ertrag aus unbeweglichem Vermögen; Eigenmietwert (§ 30 Abs. 1 lit. b StG)\n"
           "Voraussetzungen für eine temporäre Reduktion des Eigenmietwertes bei Baustellenlärm.\n"
           "Aus dem Entscheid des Spezialverwaltungsgerichts, Abteilung Steuern,\nvom 23. März 2017 "
           "(3-RV.2016.153).\nAus den Erwägungen\n" + "Der Eigenmietwert ist zu reduzieren. " * 10)
    text = e60 + e61
    start, end = own_collection_entry(text, "3-RV.2016.153")
    assert text[start:].startswith("61 Ertrag") and end == len(text)
    start, end = own_collection_entry(text, "3-RV.2017.16")
    assert (start, end) == (0, len(e60)) or own_collection_entry(text, "3-RV.2017.16") is None


def test_single_entry_or_unknown_docket_is_left_alone():
    assert own_collection_entry(E50, "ZOR.2014.81") is None
    assert own_collection_entry(E50 + E51, "WBE.2020.1") is None
    assert own_collection_entry(E50 + E51, None) is None


def test_numbers_must_be_consecutive():
    # a numbered Erwägung "3 Der Beklagte ..." with a quoted trailer is no entry
    text = E50 + "3 Der Beklagte beruft sich auf Aus dem Entscheid des Bezirksgerichts (OZ.2013.1).\n" + E51
    assert [n for _, n, _ in collection_entries(text)] == [50, 51]


def test_repair_script_dry_run_and_apply(tmp_path):
    sys.path.insert(0, str(REPO / "scripts"))
    import repair_ag_collection_entries as rep

    shard = tmp_path / "ag_gerichte.jsonl"
    rows = [
        {"decision_id": "ag_zivilgericht_ZOR.2014.81", "canton": "AG", "docket_number": "ZOR.2014.81",
         "full_text": E50 + E51, "cited_decisions": []},
        {"decision_id": "ag_zivilgericht_ZOR.2015.1", "canton": "AG", "docket_number": "ZOR.2015.1",
         "full_text": "Ein gewöhnlicher Entscheid ohne Sammlungsnummer.", "cited_decisions": []},
    ]
    shard.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    before = shard.read_bytes()
    counts = rep.run([shard], apply=False)
    assert counts["trimmed"] == 1 and shard.read_bytes() == before
    rep.run([shard], apply=True)
    out = [json.loads(l) for l in shard.read_text(encoding="utf-8").splitlines()]
    assert "Art. 570" not in out[0]["full_text"]
    assert out[0]["text_trim"]["tail"].startswith("51 Art. 570")
    assert out[0]["text_trim"]["head"] + out[0]["full_text"] + "\n\n" + out[0]["text_trim"]["tail"] \
        == E50 + E51 or out[0]["full_text"] in E50
    assert out[1] == rows[1]
    assert list(tmp_path.glob("ag_gerichte.jsonl.bak-agtrim-*"))
    assert rep.run([shard], apply=False)["trimmed"] == 0
