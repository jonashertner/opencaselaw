"""restore_zh_dates.py, the Verwaltungsgericht line in build_fts5's date recovery
and the block list of the March pass (report 2026-12-29, VB.2021.00854)."""
from __future__ import annotations

import json
import sqlite3

import pytest

import build_fts5 as b
from scripts import repair_decision_dates as rdd
from scripts import restore_zh_dates as z

VG_TEXT = (
    "Verwaltungsgericht des Kantons Zürich: VB.2021.00854\nStandard Suche\n"
    "Geschäftsnummer:\nVB.2021.00854\nEntscheidart und -datum:\nEndentscheid vom 14.07.2022\n"
    "Spruchkörper:\n4. Abteilung/4. Kammer\nBetreff:\nDatenbearbeitung\n"
    "Verwaltungsgericht\ndes\nKantons Zürich\nUrteil\nder 4. Kammer\nvom\n14. Juli 2022\n"
    "I.\nGegen das Urteil vom 3. Mai 2021 erhob A Beschwerde. " + "Erwägung. " * 60 +
    "\n(vgl. VGr, 3.\xa0Dezember 2020,\nVB.2020.00275, E. 10.2)\nDemgemäss erkennt\ndie Kammer:")


def row(court, docket, dd, text, meta=None, pub=None, did=None, **kw):
    r = {"decision_id": did or f"{court}_{docket}", "court": court, "docket_number": docket,
         "decision_date": dd, "publication_date": pub, "full_text": text, **kw}
    if meta:
        r["date_extraction"] = {"metadata_date": meta, "method": "signoff"}
    return r


def svg_text(line):
    return ("IV.2007.01456\n\nSozialversicherungsgericht\n\ndes Kantons Zürich\n\nI. Kammer\n\n"
            f"Gerichtssekretär Klemmt\n\n{line}\n\nin Sachen\n\nX.___\n\ngegen\n\n"
            "SVA, betreffend Verfügung vom 5. Januar 2007 ") + "Sachverhalt. " * 30


# ── own_date: head shapes taken from the courts' texts ──────────────────

@pytest.mark.parametrize("court,text,expect", [
    (z.VG, VG_TEXT, "2022-07-14"),
    (z.VG, "Geschäftsnummer:\nX\nEntscheidart und -datum:\nZwischenentscheid vom 02.03.2011\n", "2011-03-02"),
    (z.VG, "Urteil vom 3. Mai 2021 ohne Kopfzeile", None),
    (z.SVG, svg_text("Urteil vom 24. Mai 2004"), "2004-05-24"),
    (z.SVG, svg_text("Beschluss vom 31. März 2009"), "2009-03-31"),
    (z.SVG, svg_text("Urteil vom 31. MÃ¤rz 2009"), "2009-03-31"),       # mojibake
    (z.SVG, svg_text("Urteil vom 24. M?rz 2003"), "2003-03-24"),        # lost umlaut
    (z.SVG, svg_text("Urteil\n vom \n1\n9.\xa0\nSeptember 2022"), "2022-09-19"),  # split digits
    (z.SVG, "Sozialversicherungsgericht\nin Sachen\nA gegen B\nVerfügung vom 5. Januar 2007", None),
    ("zh_steuerrekursgericht", "Steuerrekursgericht\ndes Kantons Zürich\n1 DB.2025.85\nEntscheid\n"
     "14. Oktober 2025\nMitwirkend:\nX\nIn Sachen\nA", "2025-10-14"),
    ("zh_gerichte", "Zürich Obergericht Zivilkammern 17.10.2014 LF140069\nZurich Obergericht\n"
     "Berufung gegen ein Urteil des Einzelgerichts vom 13. August 2014", "2014-10-17"),
    ("zh_mietgericht", "ZMP 2025 Nr. 16\nZuständigkeit für Streitigkeiten, die bis 31. Dezember 2024 als "
     "Handelsstreitigkeiten behandelt wurden. Urteil vom 3. Mai 2020.\nAus der Verfügung des Mietgerichts "
     "Zürich MH250001-H/Z3 vom 10. Juni 2025", "2025-06-10"),
    ("zh_mietgericht", "ZMP 2017 Nr. 8\nAus der prozessleitenden Verfügung des Mietgerichts MG160033-L/Z1 "
     "vom 15. September 2016", "2016-09-15"),
    # an extract's closing signature, not the decision under appeal in its first lines
    ("zh_obergericht", "SchKG 65. Mit Verfügung vom 17. April 2008 trat die Vorinstanz nicht ein.\n" + "Erwägung. " * 60
     + "\nObergericht, II. Zivilkammer\nBeschluss vom 10. Juni 2008\nNL080056", "2008-06-10"),
    ("zh_obergericht", "Obergericht des Kantons Zürich\nUrteil vom 14. Januar 2019\nin Sachen A\n" + "Erwägung. " * 60
     + "\nZürich, 14. Januar 2019\nObergericht des Kantons Zürich\nII. Zivilkammer", "2019-01-14"),
    # a full-text copy: left alone, the direct row is served
    ("zh_gerichte", "Obergericht des Kantons Zürich\nUrteil vom 14. Januar 2019\nin Sachen", None),
    (z.BRG, "BRKE II Nr. 0082/2006 vom 11. April 2006 in BEZ 2006 Nr. 37\nBestätigt mit VB vom 1. Mai 2007",
     "2006-04-11"),
    (z.BRG, "BRGE I Nrn. 0192 und 0193/2011 vom 30. September 2011 in BEZ 2012", "2011-09-30"),
    (z.BRG, "BRGE II Nr. 0029/2021 – 0030/2021 vom 9. März 2021 in BEZ 2021 Nr. 16\n3. Der Entscheid "
     "vom 31. Mai 2001", "2021-03-09"),
    (z.BRG, "Rechtsschutz. Rechtsverweigerung.\nBRGE IV Nr. 0166/2023 vom 5. Oktober 2023 in BEZ", "2023-10-05"),
    (z.BRG, "Baurekursgericht\ndes Kantons Zürich\nBRGE I Nr. 0030/2019\nEntscheid vom 15. März 2019\n",
     "2019-03-15"),
    (z.BRG, "3. Das Grundstück liegt im Weiler. Der Entscheid vom 31. Mai 2001 hielt fest", None),
])
def test_own_date(court, text, expect):
    assert z.own_date(court, text) == expect


# ── decide ──────────────────────────────────────────────────────────────

def test_reported_ruling():
    r = row(z.VG, " VB.2021.00854", "2020-12-03", VG_TEXT, meta="2022-07-14", pub="2022-07-14")
    assert z.decide(r) == ("stamp_agrees", "2022-07-14", True)
    out = z.apply_change(r, "2022-07-14", True, "stamp_agrees", "now")
    assert (out["decision_date"], out["publication_date"]) == ("2022-07-14", None)
    assert out["date_restore"] == {"from": "2020-12-03", "to": "2022-07-14", "method": "zh_stamp_agrees",
                                   "at": "now", "publication_date": {"from": "2022-07-14", "to": None}}
    assert z.decide(out)[0] == "already_restored"


@pytest.mark.parametrize("r,expect", [
    (row(z.VG, "VB.2021.00854", "2020-12-03", VG_TEXT), ("vg_header", "2022-07-14", False)),
    (row(z.VG, "VB.2021.00854", None, VG_TEXT), ("vg_header_fill", "2022-07-14", False)),
    (row(z.VG, "VB.2021.00854", "2022-07-14", VG_TEXT), ("agrees", None, False)),
    # portal one day early: as the March pass stored it, and as scraped
    (row(z.SVG, "IV.2007.01456", "2008-11-27", svg_text("Urteil vom 31. MÃ¤rz 2009"),
         meta="2009-03-30", pub="2009-03-30"), ("svg_day_early", "2009-03-31", True)),
    (row(z.SVG, "IV.2007.01456", "2009-03-30", svg_text("Urteil vom 31. März 2009")),
     ("svg_day_early", "2009-03-31", False)),
    # one day LATE is not the known fault
    (row(z.SVG, "IV.2007.01456", "2009-04-01", svg_text("Urteil vom 31. März 2009")),
     ("review_head_ne_date", None, False)),
    # the day-early rule is the SVG portal's alone
    (row("zh_steuerrekursgericht", "ST.2008.1", "2009-03-30", "Entscheid\n31. März 2009\nIn Sachen"),
     ("review_head_ne_date", None, False)),
    # head and portal disagree: a human decides
    (row("zh_steuerrekursgericht", "ES.2022.3", "2021-01-11", "Entscheid\n31. März 2023\nIn Sachen",
         meta="2024-03-31", pub="2024-03-31"), ("review_head_ne_portal", None, False)),
    # a typo in the head cannot put a ruling before its docket year
    (row(z.SVG, "IV.2021.00684", "2022-08-30", svg_text("Urteil vom 30. August 2020")),
     ("review_own_before_docket_year", None, False)),
    (row(z.SVG, "AL.2025.00132", "2023-09-23", svg_text("Urteil vom 23. September 2023")),
     ("review_agrees_before_docket_year", None, False)),
    # an extract without a head: the portal's date, when the ruling prints it as its own
    (row("zh_kassationsgericht", "AA060041", "2006-02-09", "Kass.-Nr. AA060041 17. Oktober 2006\nDer Präsident: "
         "Mit Verfügung vom 9. Februar 2006 " + "x " * 700, meta="2006-10-17", pub="2006-10-17"),
     ("portal_printed", "2006-10-17", True)),
    (row("zh_kassationsgericht", "AA060041", "2006-02-09", "Mit Verfügung vom 9. Februar 2006 wies",
         meta="2006-10-17", pub="2006-10-17"), ("review_replaced_portal_date", None, False)),
    # a full-text copy without own date is left alone (the direct row is served)
    (row("zh_gerichte", "HE150508", "2016-01-12", "Handelsgericht", meta="2015-11-19", pub="2015-11-19"),
     ("no_own_date", None, False)),
    # head and closing lines name different dates (a typing error in one of them)
    (row("zh_handelsgericht", "HE150502", "2015-01-05", "Urteil vom 5. Januar 2015\nin Sachen A\n" + "x " * 700
         + "Zürich, 5. Januar 2016", meta="2016-01-05", pub="2016-01-05"),
     ("review_head_ne_closing_lines", None, False)),
    (row("zh_obergericht", "NG180002", "2018-02-01", "Urteil vom 1. Februar 2018\nin Sachen A\n" + "x " * 700
         + "versandt am:\n2. Februar 2018", meta="2018-02-02", pub="2018-02-02"), ("agrees", None, False)),
    # a publication_date of its own stays
    (row(z.VG, "VB.2021.00854", "2020-12-03", VG_TEXT, meta="2022-07-14", pub="2022-08-01"),
     ("stamp_agrees", "2022-07-14", False)),
    (row("bger", "1C_1/2021", "2020-12-03", VG_TEXT), ("other_court", None, False)),
])
def test_decide(r, expect):
    assert z.decide(r) == expect


@pytest.mark.parametrize("docket,year", [
    (" VB.2021.00854", 2021), ("ST.2024.246", 2024), ("LB220020", 2022), ("NL980194", 1998),
    ("BRGE IV Nr. 0212/2018", 2018), ("Zwischenentscheid BRG_1476176437", None), (None, None)])
def test_docket_year(docket, year):
    assert z.docket_year(docket) == year


# ── shards ──────────────────────────────────────────────────────────────

def write(p, rows):
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def test_run_dry_apply_rerun(tmp_path):
    direct, es = tmp_path / "zh_verwaltungsgericht.jsonl", tmp_path / "es_zh_verwaltungsgericht.jsonl"
    good = row(z.VG, "VB.2020.00001", "2022-07-14", VG_TEXT)
    write(direct, [row(z.VG, "VB.2021.00854", "2020-12-03", VG_TEXT, meta="2022-07-14", pub="2022-07-14"), good])
    write(es, [row(z.VG, " VB.2021.00854", None, "Zürich Verwaltungsgericht 14.07.2022 VB.2021.00854\n" + VG_TEXT,
                   did="zh_verwaltungsgericht__VB.2021.00854")])
    before = direct.read_bytes(), es.read_bytes()
    st = z.run([direct, es], apply=False)
    assert [s["rows_changed"] for s in st] == [1, 1]
    assert st[0]["pass1_folds_after"] == 1                       # the two copies meet
    assert (direct.read_bytes(), es.read_bytes()) == before      # dry run writes nothing
    z.run([direct, es], apply=True)
    lines = direct.read_bytes().splitlines(keepends=True)
    assert json.loads(lines[0])["decision_date"] == "2022-07-14"
    assert lines[1] == before[0].splitlines(keepends=True)[1]    # untouched line, byte for byte
    backup, = tmp_path.glob("zh_verwaltungsgericht.jsonl.bak-zhdates-*")
    assert backup.read_bytes() == before[0]
    assert not list(tmp_path.glob("*.tmp"))
    assert not any(s["rows_changed"] for s in z.run([direct, es], apply=False))


def test_restoration_that_would_lose_a_text_is_held(tmp_path):
    """Same docket and day, but another ruling's text: Pass 1 would delete it."""
    shard = tmp_path / "zh_steuerrekursgericht.jsonl"
    head = "Entscheid\n14. Oktober 2025\nMitwirkend: X\nIn Sachen A\n"
    write(shard, [
        row("zh_steuerrekursgericht", "DB.2025.85", "2025-10-14", head + "Alpha beta gamma. " * 90, did="a"),
        row("zh_steuerrekursgericht", "DB.2025.85", "2024-11-06", head + "Ganz anderer Inhalt hier. " * 40,
            meta="2025-10-14", pub="2025-10-14", did="b")])
    st, held = z.plan([shard])
    assert held == {(0, "b")} and not st[0]["rows_changed"]
    rv, ch = tmp_path / "r.tsv", tmp_path / "c.tsv"
    z.main([str(shard), "--review", str(rv), "--changes", str(ch)])
    assert "held_pass1_loss\t2024-11-06\t2025-10-14" in rv.read_text() and ch.read_text() == z.HEADER


def test_review_and_changes_files(tmp_path):
    shard = tmp_path / "zh_steuerrekursgericht.jsonl"
    write(shard, [row("zh_steuerrekursgericht", "ES.2022.3", "2021-01-11", "Entscheid\n31. März 2023\nIn Sachen",
                      meta="2024-03-31", pub="2024-03-31")])
    rv, ch = tmp_path / "r.tsv", tmp_path / "c.tsv"
    assert z.main([str(shard), "--review", str(rv), "--changes", str(ch)]) == 0
    assert "review_head_ne_portal\t2021-01-11\t2023-03-31\t2024-03-31" in rv.read_text()
    assert ch.read_text() == z.HEADER


# ── build_fts5: the court's own line beats a date from the text ─────────

def test_inline_recovery_prefers_the_courts_line():
    assert b._date_recover_inline(z.VG, VG_TEXT, "VB.2021.00854") == "2022-07-14"


def test_post_import_recovery_prefers_the_courts_line():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE decisions (decision_id TEXT, court TEXT, docket_number TEXT, "
              "decision_date TEXT, full_text TEXT)")
    c.execute("INSERT INTO decisions VALUES ('v', ?, 'VB.2021.00854', NULL, ?)", (z.VG, VG_TEXT))
    c.execute("INSERT INTO decisions VALUES ('g', 'bl_gerichte', '1', NULL, ?)",
              ("Entscheid vom 5. Mai 2019 " + "x" * 60,))
    assert b._recover_decision_dates(c) == 2
    assert dict(c.execute("SELECT decision_id, decision_date FROM decisions")) == {
        "v": "2022-07-14", "g": "2019-05-05"}


def test_march_pass_refuses_the_zurich_shards():
    for c in ("verwaltungsgericht", "sozialversicherungsgericht", "steuerrekursgericht",
              "baurekursgericht", "gerichte"):
        assert {f"zh_{c}", f"es_zh_{c}"} <= rdd.NEVER_REPAIR_SHARDS
