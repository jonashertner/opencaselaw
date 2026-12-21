"""Publication audit 2026-12-21: Appenzell Ausserrhoden rulings were served twice,
as "OG O3V-24-13" (portal title, direct and entscheidsuche rows) and as
"O3V-24-13" (the rest of the February 2026 entscheidsuche import). The build
folds one canonical key (court|docket|date), and the two dockets differ.
scripts/repair_ar_twins.py drops the bare copy and aliases its id to the
prefixed row the corpus serves."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scripts import repair_ar_twins as rat  # noqa: E402


def _row(did, docket, dt, text="x" * 300, source=None, **kw):
    r = {"decision_id": did, "court": "ar_gerichte", "docket_number": docket,
         "decision_date": dt, "full_text": text, "regeste": None}
    if source:
        r["source"] = source
    r.update(kw)
    return r


def _write(path: Path, rows):
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def _read(path: Path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def test_core_docket():
    assert rat.core_docket("OG O3V-24-13") == "O3V-24-13"
    assert rat.core_docket("KG K1S-12-2") == "K1S-12-2"
    assert rat.core_docket("Verwaltung ARGVP 2024 1586") == "ARGVP 2024 1586"
    assert rat.core_docket("O3V-24-13") == "O3V-24-13"
    assert not rat.is_prefixed("O3V-24-13") and rat.is_prefixed("VG V-20-1")


def _shards(tmp_path):
    direct = tmp_path / "ar_gerichte.jsonl"
    es = tmp_path / "es_ar_gerichte.jsonl"
    _write(direct, [_row("ar_gerichte_OG O3V-24-13", "OG O3V-24-13", "2024-12-17", "d" * 400)])
    _write(es, [
        _row("ar_gerichte_O3V-24-13", "O3V-24-13", "2024-12-17", "b" * 900, "entscheidsuche"),
        # the es copy of the prefixed ruling: longer by page furniture, so the build serves it
        _row("ar_gerichte_OG_O3V-24-13", "OG O3V-24-13", "2024-12-17", "e" * 800, "entscheidsuche"),
        _row("ar_gerichte_ARGVP_2024_1586", "ARGVP 2024 1586", "2024-03-01", "g" * 500, "entscheidsuche"),
        _row("ar_gerichte_Verwaltung_ARGVP_2024_1586", "Verwaltung ARGVP 2024 1586", "2024-03-01",
             "v" * 500, "entscheidsuche"),
        _row("ar_gerichte_Herisau,_12", "Herisau, 12", "2023-01-01", "h" * 500, "entscheidsuche"),
    ])
    return direct, es


def test_dry_run_changes_nothing(tmp_path):
    direct, es = _shards(tmp_path)
    before = (direct.read_bytes(), es.read_bytes())
    stats = rat.run(direct, es, apply=False)
    assert stats["bare_dropped"] == 2 and stats["bare_kept_no_twin"] == 1
    assert (direct.read_bytes(), es.read_bytes()) == before
    assert not list(tmp_path.glob("*.dropped-*"))


def test_apply_drops_bare_twins_and_aliases_the_kept_row(tmp_path):
    direct, es = _shards(tmp_path)
    stats = rat.run(direct, es, apply=True)
    assert stats["bare_dropped"] == 2
    es_ids = {r["decision_id"]: r for r in _read(es)}
    assert "ar_gerichte_O3V-24-13" not in es_ids
    assert "ar_gerichte_ARGVP_2024_1586" not in es_ids
    assert "ar_gerichte_Herisau,_12" in es_ids  # no twin: stays
    # Without a served DB the pass-1 survivor (longest) carries the alias: the es copy.
    kept = es_ids["ar_gerichte_OG_O3V-24-13"]
    assert kept["previous_decision_id"] == "ar_gerichte_O3V-24-13"
    assert kept["previous_id_source"] == "ar_bare_twin_dropped"
    assert es_ids["ar_gerichte_Verwaltung_ARGVP_2024_1586"]["previous_decision_id"] == \
        "ar_gerichte_ARGVP_2024_1586"
    assert "previous_decision_id" not in _read(direct)[0]
    side = next(tmp_path.glob("es_ar_gerichte.jsonl.dropped-*"))
    assert {r["decision_id"] for r in _read(side)} == {"ar_gerichte_O3V-24-13",
                                                      "ar_gerichte_ARGVP_2024_1586"}
    # Idempotent.
    again = rat.run(direct, es, apply=True)
    assert again["bare_dropped"] == 0 and again["bare_kept_no_twin"] == 1


def test_served_db_picks_the_row_the_corpus_serves(tmp_path):
    direct, es = _shards(tmp_path)
    db = tmp_path / "decisions.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE decisions (decision_id TEXT PRIMARY KEY)")
    conn.executemany("INSERT INTO decisions VALUES (?)",
                     [("ar_gerichte_OG O3V-24-13",), ("ar_gerichte_O3V-24-13",)])
    conn.commit()
    conn.close()
    rat.run(direct, es, apply=True, served_db=db)
    assert _read(direct)[0]["previous_decision_id"] == "ar_gerichte_O3V-24-13"
    es_kept = {r["decision_id"]: r for r in _read(es)}["ar_gerichte_OG_O3V-24-13"]
    assert "previous_decision_id" not in es_kept


def test_twin_with_another_previous_id_keeps_its_bare_row(tmp_path):
    direct = tmp_path / "ar_gerichte.jsonl"
    es = tmp_path / "es_ar_gerichte.jsonl"
    _write(direct, [_row("ar_gerichte_OG O1Z-1-1", "OG O1Z-1-1", "2020-01-01",
                         previous_decision_id="ar_gerichte_old")])
    _write(es, [_row("ar_gerichte_O1Z-1-1", "O1Z-1-1", "2020-01-01", source="entscheidsuche")])
    stats = rat.run(direct, es, apply=True)
    assert stats["bare_dropped"] == 0 and stats["bare_kept_twin_has_previous_id"] == 1
    assert len(_read(es)) == 1
