#!/usr/bin/env python3
"""
apply_bge_ocr_corrections.py — replace proofread excerpts of historical BGE rulings
(volumes 1-79) in the bge_historical shard with the text printed on the scan.

Input: the corrections JSONL written by the OCR audit
(docs/claude/bgex-parity-2026-12/bge_ocr_corrections.jsonl), one line per audited excerpt
that held at least one error:
    {"decision_id": "bge_73_I_387", "eid": "v73_1", "scan": "https://www.fallrecht.ch/...",
     "ours": "<the excerpt as served, printed line per line>",
     "printed": "<the proofread transcription of the same lines>"}

Per row of the shard (court bge_historical, id bge_historical_<vol>_<part>_<page>):
  * the excerpt is located in the row's full_text by aligning its words (the served text
    is the shard text after dehyphenation, so the match is by normalised words, not by
    string); it must be found once, with >= 90 % of its words matched in order and a span
    no longer than 1.3x the excerpt, or the row is skipped and reported;
  * that span is replaced by the printed text; nothing outside it changes;
  * an `ocr_correction` stamp records the audit, the excerpt id, the character offsets
    and the SHA-256 of the replaced span, so a second run skips the row (idempotent).

--apply also writes every replaced full_text to <shard>.ocrfix-<UTC date>.undo
(JSON lines; deliberately not *.jsonl: the build ingests every *.jsonl in the shard
directory). Streaming, temp file + os.replace, DRY RUN by default. Run only when
opencaselaw-publish, the incremental publish and the scrape are all inactive (the shard
is the build's input); the next full build serves the corrected text.

Usage (restore undoes an --apply run from its .undo file):
  python3 scripts/apply_bge_ocr_corrections.py output/decisions/bge_historical.jsonl \
      --corrections docs/claude/bgex-parity-2026-12/bge_ocr_corrections.jsonl [--apply]
  python3 scripts/apply_bge_ocr_corrections.py output/decisions/bge_historical.jsonl \
      --restore output/decisions/bge_historical.jsonl.ocrfix-<date>.undo [--apply]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

AUDIT = "bgex-parity-2026-12"


# a word hyphenated across a line is one token: the shard keeps the PDF's line breaks
# ("Abtre-⏎tungsurkunde"), the served text the build rejoined ("Abtretungsurkunde")
_TOKEN = re.compile(r"\S+[-¬\u00ad=][ \t]*\n[ \t]*\S+|\S+")


def _norm(tok: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKC", tok).lower() if ch.isalnum())


def locate(full_text: str, excerpt: str) -> tuple[int, int] | None:
    """Character span of `excerpt` inside `full_text`, matched by normalised words."""
    row = [(m.start(), m.end(), _norm(m.group())) for m in _TOKEN.finditer(full_text)]
    row = [t for t in row if t[2]]
    ex = [n for n in (_norm(m.group()) for m in _TOKEN.finditer(excerpt)) if n]
    if not ex or not row:
        return None
    sm = SequenceMatcher(None, ex, [t[2] for t in row], autojunk=False)
    blocks = [b for b in sm.get_matching_blocks() if b.size]
    if not blocks:
        return None
    # keep the densest run: blocks whose row positions stay close to the first strong block
    anchor = max(blocks, key=lambda b: b.size)
    offset = anchor.b - anchor.a
    run = [b for b in blocks if abs((b.b - b.a) - offset) <= 3]
    matched = sum(b.size for b in run)
    if matched < 0.9 * len(ex):
        return None
    first, last = run[0], run[-1]
    lo = max(0, first.b - first.a)  # unmatched excerpt words before the first match
    hi = min(len(row) - 1, last.b + last.size - 1 + (len(ex) - (last.a + last.size)))
    if hi - lo + 1 > 1.3 * len(ex):
        return None
    # the excerpt must not match a second place as well (e.g. a repeated passage)
    rest = [t[2] for t in row[:lo]] + [t[2] for t in row[hi + 1:]]
    if rest and SequenceMatcher(None, ex, rest, autojunk=False).find_longest_match(
            0, len(ex), 0, len(rest)).size >= 0.5 * len(ex):
        return None
    return row[lo][0], row[hi][1]


def correct_row(row: dict, fixes: list[dict]) -> tuple[dict, list[str]]:
    """The row with every fix applied; and a status per fix."""
    text = row.get("full_text") or ""
    stamps = row.get("ocr_correction") or []
    done = {s.get("eid") for s in stamps}
    status = []
    # right to left, so earlier offsets stay valid
    located = []
    for f in fixes:
        if f["eid"] in done:
            status.append("already"); continue
        span = locate(text, f["ours"])
        if span is None:
            status.append("not_located"); continue
        located.append((span, f))
    located.sort(key=lambda x: x[0][0], reverse=True)
    for (a, b), f in located:
        old = text[a:b]
        text = text[:a] + f["printed"].strip() + text[b:]
        stamps.append({"audit": AUDIT, "eid": f["eid"], "start": a, "end_before": b,
                       "replaced_sha256": hashlib.sha256(old.encode()).hexdigest(),
                       "scan": f.get("scan"),
                       "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
        status.append("fixed")
    if located:
        row = {**row, "full_text": text, "ocr_correction": stamps}
    return row, status


def _replace_atomically(shard: Path, rewrite) -> Counter:
    """Stream the shard through rewrite(row) -> row | None into a temp file, then os.replace."""
    stats: Counter = Counter()
    fd, tmp = tempfile.mkstemp(prefix=f".{shard.name}.", suffix=".tmp", dir=shard.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out, shard.open(encoding="utf-8") as src:
            for line in src:
                stats["rows"] += 1
                row = json.loads(line)
                new = rewrite(row)
                if new is None:
                    out.write(line)
                else:
                    out.write(json.dumps(new, ensure_ascii=False) + "\n")
                    stats["restored"] += 1
        st = shard.stat()
        os.chmod(tmp, st.st_mode & 0o7777)
        try:
            os.chown(tmp, st.st_uid, st.st_gid)
        except PermissionError:
            pass
        os.replace(tmp, shard)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return stats


def restore(shard: Path, undo: Path, apply: bool) -> int:
    """Undo an --apply run: the old full_text back, the run's stamps gone."""
    old = {}
    for line in undo.open(encoding="utf-8"):
        if line.strip():
            u = json.loads(line)
            old.setdefault(u["decision_id"], u["full_text"])  # first = before any run
    def rewrite(row):
        if row.get("decision_id") not in old or "ocr_correction" not in row:
            return None
        row = {k: v for k, v in row.items() if k != "ocr_correction"}
        row["full_text"] = old[row["decision_id"]]
        return row
    if not apply:
        hits = 0
        for line in shard.open(encoding="utf-8"):
            row = json.loads(line)
            hits += rewrite(row) is not None
        print(f"DRY RUN: {hits} rows would be restored from {undo}", file=sys.stderr)
        return 0
    stats = _replace_atomically(shard, rewrite)
    print(f"RESTORED: {dict(stats)}", file=sys.stderr)
    return 0


def shard_id(served_id: str) -> str:
    return "bge_historical_" + served_id[len("bge_"):] if served_id.startswith("bge_") \
        and not served_id.startswith("bge_historical_") else served_id


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("shard", type=Path)
    ap.add_argument("--corrections", type=Path)
    ap.add_argument("--restore", type=Path, metavar="UNDO",
                    help="put back the texts of an .undo file and drop their ocr_correction stamps")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    if (args.corrections is None) == (args.restore is None):
        ap.error("give exactly one of --corrections and --restore")
    if args.restore:
        return restore(args.shard, args.restore, args.apply)

    fixes: dict[str, list[dict]] = {}
    for line in args.corrections.open(encoding="utf-8"):
        if line.strip():
            f = json.loads(line)
            fixes.setdefault(shard_id(f["decision_id"]), []).append(f)

    stats: Counter = Counter()
    report = []
    fd, tmp = tempfile.mkstemp(prefix=f".{args.shard.name}.", suffix=".tmp", dir=args.shard.parent)
    undo_path = args.shard.with_name(
        f"{args.shard.name}.ocrfix-{datetime.now(timezone.utc):%Y%m%d}.undo")
    undo = undo_path.open("a", encoding="utf-8") if args.apply else None
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out, args.shard.open(encoding="utf-8") as src:
            for line in src:
                stats["rows"] += 1
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    out.write(line); stats["unparsable"] += 1; continue
                rid = row.get("decision_id")
                if row.get("court") != "bge_historical" or rid not in fixes:
                    out.write(line); continue
                new, status = correct_row(row, fixes.pop(rid))
                for s in status:
                    stats[s] += 1
                report.append(f"{rid}\t{','.join(status)}")
                if new is not row:
                    if undo:
                        undo.write(json.dumps({"decision_id": rid, "full_text": row.get("full_text")},
                                              ensure_ascii=False) + "\n")
                    out.write(json.dumps(new, ensure_ascii=False) + "\n")
                else:
                    out.write(line)
        stats["ids_not_in_shard"] = sum(len(v) for v in fixes.values())
        if args.apply:
            st = args.shard.stat()
            os.chmod(tmp, st.st_mode & 0o7777)  # mkstemp makes 0600; keep the shard's mode
            try:
                os.chown(tmp, st.st_uid, st.st_gid)
            except PermissionError:
                pass
            os.replace(tmp, args.shard)
        else:
            os.unlink(tmp)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    finally:
        if undo:
            undo.close()
    for r in report:
        print(r)
    print(f"{'APPLIED' if args.apply else 'DRY RUN'}: {dict(stats)}", file=sys.stderr)
    if fixes:
        print(f"not in shard: {sorted(fixes)[:20]}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
