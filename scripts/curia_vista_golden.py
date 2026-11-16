#!/usr/bin/env python3
"""Page-derivation golden set for the Amtliches Bulletin.

Ground truth: AB page cites written by the Federal Supreme Court (BGE and
BGer full text from the public HuggingFace mirror ``voilaj/swiss-caselaw``,
so nothing is read on the production host). A cite counts when the court
quotes the debate verbatim right before the cite; the quote is located in
``curia_vista.db`` and the derived page at the quote is compared with the
page the court printed.

    python scripts/curia_vista_golden.py --db output/curia_vista.db \\
        --parquet hf/bge.parquet hf/bger.parquet --years 1999 2000 \\
        --out golden.json

Agreement = the cited page lies within the derived page span of the quote
(a quote can run over a page break; courts then cite its first page or
"f."). Ship page cites for a council only at >= 99 % agreement on >= 50
distinct matched pages (the bar set in the 2026-09-10 assessment).
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sqlite3
import sys
from pathlib import Path

CITE_RE = re.compile(
    r"\b(?P<series>AB|BO|BU|Amtl\.\s*Bull\.|Boll\.\s*uff\.)\s*(?P<year>(?:19|20)\d\d)\s*"
    r"(?P<council>NR|SR|CN|CE|CS|N|S|V|E)\s*(?P<page>\d{1,4})(?P<ff>\s*(?:ff?\.|s\.|ss\.|seg\.))?")
COUNCIL = {"N": "N", "NR": "N", "CN": "N", "S": "S", "SR": "S", "CE": "S", "CS": "S", "E": "S", "V": "V"}
QUOTE_RE = re.compile(r"[«„“\"‹]([^«»„“”\"‹›]{30,600})[»“”\"›]")
_NORM_RE = re.compile(r"[^0-9a-zà-ÿœæß]+")


def norm_with_map(s: str):
    """Lowercase alnum-only string plus a map back to original offsets."""
    out, idx = [], []
    prev_space = True
    for i, ch in enumerate(s.lower()):
        if _NORM_RE.match(ch):
            if not prev_space:
                out.append(" "); idx.append(i); prev_space = True
        else:
            out.append(ch); idx.append(i); prev_space = False
    return "".join(out), idx


def norm(s: str) -> str:
    return norm_with_map(s)[0].strip()


def mine(parquets: list[Path], years: set[int]) -> list[dict]:
    import pyarrow.parquet as pq
    out = []
    for path in parquets:
        pf = pq.ParquetFile(path)
        for b in pf.iter_batches(columns=["decision_id", "language", "full_text"], batch_size=5000):
            d = b.to_pydict()
            for did, lang, text in zip(d["decision_id"], d["language"], d["full_text"]):
                if not text:
                    continue
                for m in CITE_RE.finditer(text):
                    y = int(m.group("year"))
                    if y not in years:
                        continue
                    ctx = text[max(0, m.start() - 700):m.start()]
                    quotes = [q.strip() for q in QUOTE_RE.findall(ctx)]
                    quotes = [q for q in quotes if len(q.split()) >= 6]
                    if not quotes:
                        continue
                    out.append({"decision_id": did, "lang": lang, "cite": m.group(0).strip(),
                                "year": y, "council": COUNCIL[m.group("council")],
                                "page": int(m.group("page")), "ff": bool(m.group("ff")),
                                # nearest quote first; the matcher takes the first one found
                                "quote": quotes[-1], "quotes": quotes[::-1][:3]})
    return out


def load_volume(conn, council: str, year: int):
    rows = conn.execute(
        """SELECT p.passage_id, p.debate_id, p.page_start, p.page_breaks, p.text, p.page_certain
             FROM passages p JOIN debates d ON d.debate_id = p.debate_id
            WHERE d.council = ? AND d.ab_year = ? AND p.page_start IS NOT NULL
            ORDER BY d.flow_index, p.seq""", (council, year)).fetchall()
    vol = []
    for pid, did, start, breaks, text, certain in rows:
        n, idx = norm_with_map(text)
        vol.append((pid, did, start, json.loads(breaks) if breaks else [], text, n, idx, certain))
    return vol


def page_at(start, breaks, offset):
    page = start
    for o, p in breaks:
        if o <= offset:
            page = p
    return page


_ELISION_RE = re.compile(r"\[\s*(?:\.\.\.|…)\s*\]|\(\s*(?:\.\.\.|…)\s*\)|\.\.\.|…|\[[^\]]{0,40}\]")


def segments(quote: str) -> list[str]:
    """Courts elide ('[...]', '…') and insert ('[sic]') inside quotes: match
    the longest unaltered segment."""
    parts = [p.strip() for p in _ELISION_RE.split(quote)]
    return sorted((p for p in parts if len(norm(p)) >= 40), key=len, reverse=True)


def locate_any(vol, quotes: list[str]):
    for q in quotes:
        for seg in segments(q):
            hits = locate(vol, seg)
            if hits:
                return hits, seg
    return None, None


def locate(vol, quote: str):
    q = norm(quote)
    if len(q) < 40:  # shorter quotes are generic phrases ("in enger Abstimmung mit den Kantonen")
        return None
    hits = []
    for pid, did, start, breaks, text, n, idx, certain in vol:
        i = n.find(q)
        if i < 0:
            continue
        o1 = idx[i]
        o2 = idx[min(len(idx) - 1, i + len(q) - 1)]
        hits.append({"passage_id": pid, "debate_id": did, "certain": bool(certain),
                     "page_first": page_at(start, breaks, o1), "page_last": page_at(start, breaks, o2)})
    return hits


def evaluate(db: Path, cites: list[dict]) -> dict:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    vols: dict = {}
    results = []
    for c in cites:
        key = (c["council"], c["year"])
        if key not in vols:
            vols[key] = load_volume(conn, *key)
        hits, seg = locate_any(vols[key], c.get("quotes") or [c["quote"]])
        r = dict(c)
        r["matched_segment"] = seg
        if not hits:
            r["status"] = "quote_not_found"
        elif len(hits) > 1 and len({(h["page_first"], h["page_last"]) for h in hits}) > 1:
            r["status"] = "ambiguous"; r["hits"] = hits[:5]
        else:
            h = hits[0]
            r.update(h)
            # "AB 2005 S 351 f." covers 351-352, "ff." an open run: agreement
            # when the derived span of the quote overlaps the cited span.
            ff = (c.get("cite") or "").rstrip().rstrip(".")
            hi = c["page"] + (2 if ff.endswith(("ff", "ss", "segg")) else 1 if c.get("ff") else 0)
            ok = h["page_first"] <= hi and c["page"] <= h["page_last"]
            # a quote cited with "f." whose first page matches is in agreement too
            if not h["certain"]:
                r["status"] = "withheld"  # no cite would be served for this text
            else:
                r["status"] = "agree" if ok else "disagree"
        results.append(r)
    # dedupe on (council, year, page, normalized quote) — one court quote
    # reprinted across several decisions counts once
    uniq = {}
    for r in results:
        uniq.setdefault((r["council"], r["year"], r["page"], norm(r["quote"])[:120]), r)
    uniq_rows = list(uniq.values())
    summary = {}
    for council in ("N", "S", "V"):
        rs = [r for r in uniq_rows if r["council"] == council and r["status"] in ("agree", "disagree")]
        pages = {(r["year"], r["page"]) for r in rs}
        agree = sum(r["status"] == "agree" for r in rs)
        summary[council] = {
            "matched_cites": len(rs), "distinct_pages": len(pages), "agree": agree,
            "agreement": round(agree / len(rs), 4) if rs else None,
            "by_year": dict(collections.Counter(r["year"] for r in rs)),
        }
    status = collections.Counter(r["status"] for r in uniq_rows)
    return {"summary": summary, "status_counts": dict(status), "unique_cites": len(uniq_rows),
            "raw_cites": len(results),
            "disagreements": [r for r in uniq_rows if r["status"] == "disagree"],
            "agreements": [r for r in uniq_rows if r["status"] == "agree"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True, type=Path)
    ap.add_argument("--parquet", nargs="+", required=True, type=Path)
    ap.add_argument("--years", nargs="+", type=int, default=[1999, 2000])
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args(argv)
    cites = mine(args.parquet, set(args.years))
    res = evaluate(args.db, cites)
    res["years"] = args.years
    args.out.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps({k: res[k] for k in ("summary", "status_counts", "unique_cites", "raw_cites")},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
