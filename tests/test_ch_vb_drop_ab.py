"""scripts/ch_vb_drop_ab.py: Bulletin rows leave ch_vb only when the
Bundesarchiv layer of curia_vista.db serves their unit (Jonas, 2026-12-02)."""
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import ch_vb_drop_ab as d  # noqa: E402

PORTAL = "https://www.amtsdruckschriften.bar.admin.ch/viewOrigDoc/{0}.pdf?ID={0}"


def _row(rid, pid):
    return {"decision_id": rid, "court": "ch_vb", "docket_number": pid,
            "source_url": PORTAL.format(pid), "full_text": "x" * 600}


def _layer(path: Path, ids, series="amtl"):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE hist_units (unit_id INTEGER PRIMARY KEY, series TEXT)")
    c.executemany("INSERT INTO hist_units VALUES (?, ?)", [(i, series) for i in ids])
    c.commit()
    c.close()
    return path


def _shard(path: Path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


ROWS = [_row("bbl", "10138080"), _row("vpb", "150000020"), _row("ab_loaded", "20012345"),
        _row("ab_missing", "20000990"), _row("as", "50000123")]


def test_plan_drops_only_bulletin_rows_the_layer_serves():
    keep, counts, missing = d.plan(ROWS, {20012345})
    assert [ROWS[i]["decision_id"] for i in keep] == ["bbl", "vpb", "ab_missing", "as"]
    assert counts["dropped: Bulletin unit served by the layer"] == 1
    assert missing == ["20000990"]


def test_dry_run_writes_nothing_and_apply_keeps_a_backup(tmp_path):
    shard = _shard(tmp_path / "es_ch_vb.jsonl", ROWS)
    layer = _layer(tmp_path / "cv.db", [20012345, 20000001])
    before = shard.read_bytes()
    assert d.main(["--shard", str(shard), "--layer", str(layer)]) == 0
    assert shard.read_bytes() == before
    assert d.main(["--shard", str(shard), "--layer", str(layer), "--apply"]) == 0
    ids = [json.loads(l)["decision_id"] for l in shard.read_text().splitlines()]
    assert ids == ["bbl", "vpb", "ab_missing", "as"]
    assert (tmp_path / "es_ch_vb.jsonl.bak-pre-ab-drop").read_bytes() == before


def test_refuses_without_a_loaded_layer(tmp_path):
    shard = _shard(tmp_path / "es_ch_vb.jsonl", ROWS)
    assert d.main(["--shard", str(shard), "--layer", str(tmp_path / "absent.db"), "--apply"]) == 2
    other = _layer(tmp_path / "cv.db", [100000001], series="protokolle")   # no Bulletin units
    assert d.main(["--shard", str(shard), "--layer", str(other), "--apply"]) == 2
    assert len(shard.read_text().splitlines()) == len(ROWS)
