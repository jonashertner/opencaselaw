#!/usr/bin/env python3
"""Spot check of the 1891-1999 Bulletin layer against the printed scans.

For N random scanned pages (seeded; stratified by decade) of the parsed
layer (``ab_historical parse`` output):

* render the scan, crop the running head and read its page number with an
  independent Tesseract pass (psm 6, digits only where they stand alone),
  compare with the stored ``printed_page`` (R1: a served cite must match);
* OCR the whole page independently and compare its words with the stored
  text (the archive's own OCR layer): word-level agreement, so a page whose
  stored text belongs to another page, is truncated or empty shows up;
* write the head crop and a full-page PNG for a human look, plus a JSON
  and a Markdown table.

    python scripts/ab_historical_spotcheck.py --root output/ab_historical \\
        --parsed output/ab_historical/pages.jsonl.gz --n 40 --seed 20261202 \\
        --out docs/claude/bgex-parity-2026-12/ws1_spotcheck
"""
from __future__ import annotations

import argparse
import collections
import difflib
import io
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from search_stack.ab_historical import head_numbers, iter_parsed  # noqa: E402

_WORD = re.compile(r"[^\W\d_]{3,}", re.UNICODE)


def words(t: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(t or "")]


def agreement(a: str, b: str) -> float:
    wa, wb = words(a), words(b)
    if not wa or not wb:
        return 0.0
    sm = difflib.SequenceMatcher(None, wa, wb, autojunk=False)
    return round(2 * sum(m.size for m in sm.get_matching_blocks()) / (len(wa) + len(wb)), 4)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--parsed", type=Path, required=True)
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--png-dir", type=Path, default=None,
                    help="where the page images go (default: <out>_png, not committed)")
    args = ap.parse_args(argv)

    import fitz
    import pytesseract
    from PIL import Image

    pool = collections.defaultdict(list)
    for rec in iter_parsed(args.parsed):
        meta = rec.get("meta") or {}
        year = meta.get("year") or (rec.get("list") or {}).get("listed_year")
        if not year or not meta.get("page_from"):
            continue
        for p in rec["pages"]:
            if p.get("printed_page") and (p.get("text") or "").strip():
                pool[(year // 10) * 10].append((rec["id"], year, meta, p))
    rng = random.Random(args.seed)
    decades = sorted(pool)
    picks = []
    while len(picks) < args.n and any(pool.values()):
        for d in decades:
            if pool[d] and len(picks) < args.n:
                picks.append(pool[d].pop(rng.randrange(len(pool[d]))))
    png_dir = args.png_dir or args.out.parent / (args.out.name + "_png")
    png_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for unit_id, year, meta, p in picks:
        # PDFs sit under the year the unit was listed in, which can differ
        # from the catalogue sheet's year at a volume's edge.
        matches = list((args.root / "pdf").glob(f"*/{unit_id}.pdf"))
        if not matches:
            continue
        doc = fitz.open(matches[0])
        page = doc[p["pdf_page"] - 1]
        pix = page.get_pixmap(dpi=200)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        w, h = img.size
        head = img.crop((0, 0, w, int(h * 0.09)))
        head_txt = pytesseract.image_to_string(head, lang="deu+fra", config="--psm 6")
        full_txt = pytesseract.image_to_string(img, lang="deu+fra")
        read = head_numbers(head_txt)
        stem = f"{unit_id}_p{p['pdf_page']}"
        head.save(png_dir / f"{stem}_head.png")
        img.resize((w // 2, h // 2)).save(png_dir / f"{stem}.png")
        rows.append({
            "unit_id": unit_id, "year": year, "council": meta.get("council"),
            "date": meta.get("date_iso"), "title": (meta.get("titles") or [None])[0],
            "pdf_page": p["pdf_page"], "printed_page": p["printed_page"],
            "page_reason": p.get("page_reason"), "ocr_source": p.get("ocr_source"),
            "independent_head_numbers": read,
            "head_confirms": p["printed_page"] in read,
            "head_contradicts": bool(read) and p["printed_page"] not in read
                                and any(0 < abs(x - p["printed_page"]) <= 30 for x in read),
            "text_agreement": agreement(p["text"], full_txt),
            "stored_text_start": (p["text"] or "")[:160],
            "png": f"{stem}.png",
        })
        doc.close()
    n = len(rows)
    summary = {
        "pages": n, "seed": args.seed,
        "decades": dict(collections.Counter(f"{(r['year'] // 10) * 10}s" for r in rows)),
        "head_confirms": sum(r["head_confirms"] for r in rows),
        "head_contradicts": sum(r["head_contradicts"] for r in rows),
        "head_unreadable": sum(not r["independent_head_numbers"] for r in rows),
        "text_agreement_median": sorted(r["text_agreement"] for r in rows)[n // 2] if n else None,
        "text_agreement_min": min((r["text_agreement"] for r in rows), default=None),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.with_suffix(".json").write_text(
        json.dumps({"summary": summary, "pages": rows}, ensure_ascii=False, indent=1) + "\n")
    md = ["| # | unit | year | council | printed page | head (independent OCR) | text agreement |",
          "|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        md.append(f"| {i} | {r['unit_id']} p{r['pdf_page']} | {r['year']} | {r['council']} | "
                  f"{r['printed_page']} | {r['independent_head_numbers'] or '—'} | {r['text_agreement']:.2f} |")
    args.out.with_suffix(".md").write_text("\n".join(md) + "\n")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
