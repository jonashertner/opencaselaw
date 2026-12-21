"""Publication audit 2026-12-21: ~50 Obwalden yearbook rows carried the day the
portal put their volume online as decision_date (OGVE 2018/19 Nr. 28 "of
19 December 2022" made 2022 look like a year of new OW rulings), and 151
OGVE rows carried a file name as docket ("OGVE-2016-17-68.htm#").
scripts/repair_ow_import_dates.py dates them by the entry's own dating line,
leaves essays (Anhang) and rows without a line undated, and restores the
printed number. The texts below are excerpts of the served full texts."""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scripts import repair_ow_import_dates as m  # noqa: E402

NR28 = (
    "OGVE 2018/19 Nr. 28\nArt. 69 ATSG\nÜberentschädigungsberechnung. Auslegung von Art. 69 ATSG.\n"
    "Entscheid des Verwaltungsgerichts vom 26. Juni/15. Juli 2019 (VB 18/012); bestätigt in BGE 146 V 74.\n"
    "Sachverhalt:\nK. verunfallte ..."
)
NR73 = (
    "OGVE 2018/19 Nr. 73\nArt. 8 Abs. 2, Art. 10 VV FWG\nDie Einwohnergemeinde ist zuständig (E. 1).\n"
    "Stellungnahme des Rechtsdienstes vom 20. März 2019.\nSachverhalt:\nÜber die Parzelle ..."
)
ABR_OCR = (
    "AbR 1984/85 Nr. 46, S. 118:\nArt. 43bis Abs. 1 AHVG\nHilflosenentschädigung\n"
    "Urteil der Rekurskommission für Sozialversicherung vom 20. Juni 1 984\nSachverhalt:\nDer Versicherte ..."
)
VVGE_SHORT = "VVGE 1966/70 Nr. 9, S. 32:\nBodenrechtsverhältnisse am Kleintitlis.\nEntscheid vom 1.4.69.\nIn Erwägung:\nI. ..."
ESSAY = (
    "Sind die Kosten des Kantons für die Vollendung des Nationalstrassennetzes gebundene Ausgaben?\n"
    "Dr. iur. Notker Dillier, Rechtsanwalt, Sarnen\n"
    "In der Beantwortung dieser Anfrage vom 14. Juni 2016 verweist der Regierungsrat auf die Praxis.\n"
)
PROSE = (
    "OGVE 2014/15 Nr. 99\nArt. 1 EG ZGB\n"
    "Die Bestimmungen über die Bodenverbesserungen wurden nie substanziell überarbeitet, sie entsprechen in "
    "weiten Teilen noch dem EG ZGB in der Fassung vom 30. April 2011. Im Zusammenhang mit einer beabsichtigten "
    "Totalrevision des EG ZGB in den 70er Jahren wurde eine komplette Überarbeitung dieser Bestimmungen "
    "vorgeschlagen, die aber nie umgesetzt wurde.\nSachverhalt:\n..."
)


def test_own_date_reads_the_dating_line():
    assert m.own_date(NR28, "OGVE 2018/19 Nr. 28")[:2] == ("ok", date(2019, 7, 15))  # last day of a split
    assert m.own_date(NR73, "OGVE 2018/19 Nr. 73")[:2] == ("ok", date(2019, 3, 20))
    assert m.own_date(ABR_OCR, "AbR 1984/85 Nr. 46")[:2] == ("ok", date(1984, 6, 20))
    assert m.own_date(VVGE_SHORT, "VVGE 1966/70 Nr. 9")[:2] == ("ok", date(1969, 4, 1))


def test_essays_and_prose_are_not_dated():
    assert m.own_date(ESSAY, "OGVE 2016/17 Anhang 1")[:2] == ("essay", None)
    assert m.own_date(PROSE, "OGVE 2014/15 Nr. 99")[:2] == ("no_line", None)


def test_implausible_year_is_not_taken():
    text = "VVGE 1987/88 Nr. 30\nArt. 1\nEntscheid des Regierungsrates vom 2. März 1887 (Nr. 1318).\nSachverhalt:\n"
    assert m.own_date(text, "VVGE 1987/88 Nr. 30")[:2] == ("implausible_year", None)


def test_clean_docket():
    assert m.clean_docket("OGVE-2016-17-68.htm#") == "OGVE 2016/17 Nr. 68"
    assert m.clean_docket("OGVE-2014-15-01.htm#") == "OGVE 2014/15 Nr. 1"
    assert m.clean_docket("OGVE-2014-15-Anhang-3.htm#") == "OGVE 2014/15 Anhang 3"
    assert m.clean_docket("OGVE Generalregister.htm#") == "OGVE Generalregister"
    assert m.clean_docket("OGVE 2018/19 Nr. 28") is None


def undo(r: dict) -> dict:
    """Reverse one row from its stamps (the documented way back)."""
    for key, field in (("date_restore", "decision_date"), ("docket_restore", "docket_number")):
        st = r.get(key)
        # Only this script's stamps (an older restore's stays where it was).
        if not st or not (st.get("method") in ("own_dating_line", "ogve_file_name")
                          or str(st.get("method", "")).startswith("undated_")):
            continue
        r.pop(key)
        r[field] = st["from"]
        if "publication_date_from" in st:
            if st["publication_date_from"] == "absent":
                r.pop("publication_date", None)
            else:
                r["publication_date"] = st["publication_date_from"]
        if "prev" in st:
            r[key] = st["prev"]
    return r


def _rows():
    return [
        {"decision_id": "ow_gerichte_OGVE 2018_19 Nr. 28", "court": "ow_gerichte",
         "docket_number": "OGVE 2018/19 Nr. 28", "decision_date": "2022-12-19", "full_text": NR28},
        {"decision_id": "ow_gerichte_OGVE-2016-17-68.htm#", "court": "ow_gerichte",
         "docket_number": "OGVE-2016-17-68.htm#", "decision_date": "2020-04-17",
         "full_text": "OGVE 2016/17 Nr. 68\nArt. 420 ZGB\nMerkblatt der Kindes- und Erwachsenenschutzbehörde "
                      "vom 10. Januar 2017.\nBesondere Bestimmungen ..."},
        {"decision_id": "ow_gerichte_OGVE 2016_17 Anhang 1", "court": "ow_gerichte",
         "docket_number": "OGVE 2016/17 Anhang 1", "decision_date": "2020-04-17", "full_text": ESSAY},
        # A real date stays, even one that is a ruling's day in an upload year.
        {"decision_id": "ow_gerichte_OGVE 2018_19 Nr. 5", "court": "ow_gerichte",
         "docket_number": "OGVE 2018/19 Nr. 5", "decision_date": "2019-12-04",
         "publication_date": "2022-12-19", "full_text": "OGVE 2018/19 Nr. 5\n..."},
    ]


def test_apply_is_reversible_and_idempotent(tmp_path):
    shard = tmp_path / "ow_gerichte.jsonl"
    rows = _rows()
    shard.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    before = shard.read_bytes()
    stats = m.run(shard, apply=False)
    assert shard.read_bytes() == before
    assert (stats["date"], stats["undated"], stats["docket"]) == (2, 1, 1)
    m.run(shard, apply=True)
    out = {r["decision_id"]: r for r in map(json.loads, shard.read_text(encoding="utf-8").splitlines())}
    nr28 = out["ow_gerichte_OGVE 2018_19 Nr. 28"]
    assert (nr28["decision_date"], nr28["publication_date"]) == ("2019-07-15", "2022-12-19")
    assert nr28["date_restore"]["from"] == "2022-12-19"
    nr68 = out["ow_gerichte_OGVE-2016-17-68.htm#"]  # the id stays
    assert nr68["docket_number"] == "OGVE 2016/17 Nr. 68" and nr68["decision_date"] == "2017-01-10"
    assert nr68["docket_restore"]["from"] == "OGVE-2016-17-68.htm#"
    essay = out["ow_gerichte_OGVE 2016_17 Anhang 1"]
    assert essay["decision_date"] is None and essay["publication_date"] == "2020-04-17"
    assert out["ow_gerichte_OGVE 2018_19 Nr. 5"] == rows[3]
    # Reversible: undo every stamp and the shard is what it was.
    for r in out.values():
        undo(r)
    assert list(out.values()) == rows
    after = shard.read_bytes()
    assert m.run(shard, apply=True)["date"] == 0 and shard.read_bytes() == after
