#!/usr/bin/env python3
"""Check derived AB pages against the printed volume.

The Parlamentsdienste publish, per Geschäft, a "Verhandlungen" compilation
(parlament.ch/centers/documents/de/verhandlungen-<nnnnn>-<yyyy>-d-f.pdf)
that reprints the scanned pages of the printed Amtliches Bulletin with
their running heads ("Conseil national 234 15 mars 2000"). That is ground
truth independent of the [PAGE n] markers.

For every scanned page: read council, page and year off the running head,
cut the OCR text into 4-word shingles line by line (OCR mixes the two
columns across lines, rarely within one), look each shingle up among the
same Geschäft's debates in curia_vista.db (shingles that occur once only),
and compare the derived page at the shingle with the printed page.

    python scripts/curia_vista_printed_check.py --db output/curia_vista.db \\
        --pdf verhandlungen-99020-1999-d-f.pdf ... --out printed.json
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from curia_vista_golden import norm, norm_with_map, page_at  # noqa: E402

# OCR-tolerant: "Conse.il national", "Standerat", "Conseil des Etats".
COUNCIL_RE = re.compile(r"(Nationalrat|St[äa]nderat|Conse\W?il\s+national|Conse\W?il\s+des\s+[EÉ]tats|"
                        r"Vereinigte\s+Bundesversammlung|Assembl[ée]e\s+f[ée]d[ée]rale|Chambres\s+r[ée]unies)", re.I)


def _council(s: str) -> str:
    s = re.sub(r"\W", "", s.lower())
    if s.startswith("national") or s.endswith("national"):
        return "N"
    if "nderat" in s or "etats" in s or "états" in s:
        return "S"
    return "V"
BUSINESS_RE = re.compile(r"\b(\d{2}\.\d{3,4})\b")
YEAR_RE = re.compile(r"\b(19[89]\d|20[0-3]\d)\b")
K = 4
# A page gets a verdict only with >= MIN_SHINGLES unique matches: a page whose
# debate sits under another Geschäft matches a handful of generic phrases
# that recur elsewhere ("Allgemeinverbindlicherklärung der GAV").
MIN_SHINGLES = 20


def pdf_pages(pdf: Path) -> list[str]:
    out = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, check=True).stdout
    return out.decode("utf-8", "replace").split("\f")


def running_head(text: str):
    """(council or None, year, page, Geschäft numbers) from the running head.

    The head is the first 4-5 non-empty lines: Geschäft number(s), council,
    page, date; on alternate pages the council line is absent. A council
    counts only on a line that is nothing but the council name — a council
    named in the first body line is text, not the head."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()][:5]
    head = "\n".join(lines)
    council = None
    for ln in lines[:4]:
        m = COUNCIL_RE.fullmatch(re.sub(r"[^\w\s.]", "", ln).strip(" ."))
        if m:
            council = _council(m.group(1))
            break
    nums = [int(ln) for ln in lines if re.fullmatch(r"\d{1,4}", ln)
            and not YEAR_RE.fullmatch(ln)]
    years = YEAR_RE.findall(head)
    if len(nums) != 1 or not years:
        return None  # no or ambiguous page number
    return council, int(years[-1]), nums[0], BUSINESS_RE.findall(head)


def shingle_index(conn, shorts: list[str], council: str, year: int):
    """shingle -> list of derived pages (one entry per occurrence)."""
    idx: dict[str, list[int]] = collections.defaultdict(list)
    q = ",".join("?" * len(shorts))
    rows = conn.execute(
        f"""SELECT p.page_start, p.page_breaks, p.text, p.page_certain FROM passages p
              JOIN debates d ON d.debate_id = p.debate_id
             WHERE d.council = ? AND d.ab_year = ? AND p.page_start IS NOT NULL
               AND d.subject_id IN (SELECT subject_id FROM subject_businesses
                                     WHERE short_number IN ({q}))""",
        (council, year, *shorts))
    for start, breaks, text, certain in rows:
        breaks = json.loads(breaks) if breaks else []
        n, mp = norm_with_map(text)
        words = [(m.start(), m.group()) for m in re.finditer(r"\S+", n)]
        for i in range(len(words) - K + 1):
            sh = " ".join(w for _, w in words[i:i + K])
            # None = no cite would be served for this text (page uncertain)
            idx[sh].append(page_at(start, breaks, mp[words[i][0]]) if certain else None)
    return idx


def check(db: Path, pdfs: list[Path]) -> dict:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    cache: dict = {}
    heads = []
    for pdf in pdfs:
        m = re.search(r"verhandlungen-(\d{2})(\d{3,4})-", pdf.name)
        own = f"{m.group(1)}.{m.group(2)}" if m else None
        for i, text in enumerate(pdf_pages(pdf)):
            head = running_head(text)
            if head:
                council, year, printed, biz = head
                heads.append({"pdf": pdf.name, "pdf_page": i + 1, "council": council,
                              "council_from": "head" if council else None, "year": year,
                              "printed": printed, "shorts": sorted(set(biz) | ({own} if own else set())),
                              "text": text})
    # Alternate pages print no council: take it from a neighbour exactly one
    # printed page away in the same PDF.
    for i, h in enumerate(heads):
        if h["council"]:
            continue
        for j in (i - 1, i + 1):
            if 0 <= j < len(heads):
                n = heads[j]
                if (n["pdf"] == h["pdf"] and n["council_from"] == "head"
                        and abs(n["printed"] - h["printed"]) == 1 and n["year"] == h["year"]):
                    h["council"], h["council_from"] = n["council"], "neighbour"
                    break
    pages = []
    weak = []
    for h in heads:
        if not h["council"]:
            continue
        council, year, printed, text = h["council"], h["year"], h["printed"], h["text"]
        key = (tuple(h["shorts"]), council, year)
        if key not in cache:
            cache[key] = shingle_index(conn, h["shorts"], council, year)
        idx = cache[key]
        votes = collections.Counter()
        withheld = 0
        for ln in text.splitlines()[3:]:
            words = norm(ln).split()
            for j in range(len(words) - K + 1):
                hits = idx.get(" ".join(words[j:j + K]))
                if hits and len(hits) == 1:  # unique within the Geschäft's debates
                    if hits[0] is None:
                        withheld += 1
                    else:
                        votes[hits[0]] += 1
        n = sum(votes.values())
        if n < MIN_SHINGLES:
            if 0 < n:
                weak.append({"pdf": h["pdf"], "pdf_page": h["pdf_page"], "printed": printed,
                             "shingles": n, "votes": dict(votes)})
            if withheld >= MIN_SHINGLES:
                pages.append({"pdf": h["pdf"], "pdf_page": h["pdf_page"], "council": council,
                              "year": year, "printed": printed, "withheld_page": True,
                              "shingles_withheld": withheld, "votes": {}})
            continue
        top = votes.most_common(1)[0][0]
        pages.append({"pdf": h["pdf"], "pdf_page": h["pdf_page"], "council": council,
                      "council_from": h["council_from"], "year": year,
                      "printed": printed, "derived_majority": top,
                      "shingles": n, "on_printed": votes.get(printed, 0),
                      "on_prev": votes.get(printed - 1, 0), "on_next": votes.get(printed + 1, 0),
                      "shingles_withheld": withheld,
                      "agree": top == printed, "votes": dict(votes)})
    # OCR misreads a digit of the page number now and then ("2507" between
    # 2556 and 2558). Where both neighbours in the same PDF are one page
    # apart on either side and this page breaks the sequence, compare
    # against the inferred number and record the correction.
    for i in range(1, len(pages) - 1):
        a, p, b = pages[i - 1], pages[i], pages[i + 1]
        if p.get("withheld_page"):
            continue  # nothing served on it; neighbours' page numbers still count
        if (a["pdf"] == p["pdf"] == b["pdf"] and a["council"] == p["council"] == b["council"]
                and b["printed"] - a["printed"] == 2 and p["printed"] != a["printed"] + 1):
            p["printed_ocr"] = p["printed"]
            p["printed"] = a["printed"] + 1
            p["on_printed"] = p["votes"].get(p["printed"], 0)
            p["on_prev"] = p["votes"].get(p["printed"] - 1, 0)
            p["on_next"] = p["votes"].get(p["printed"] + 1, 0)
            p["agree"] = p["derived_majority"] == p["printed"]
    for p in pages:
        p.pop("votes", None)
    summary = {}
    for c in ("N", "S", "V"):
        allp = [p for p in pages if p["council"] == c]
        rs = [p for p in allp if not p.get("withheld_page")]
        if not allp:
            continue
        sh = sum(p["shingles"] for p in rs)
        summary[c] = {
            "pages": len(rs), "distinct_pages": len({(p["year"], p["printed"]) for p in rs}),
            "pages_agree": sum(p["agree"] for p in rs),
            "page_agreement": round(sum(p["agree"] for p in rs) / len(rs), 4),
            "shingles": sh, "shingles_on_printed_page": sum(p["on_printed"] for p in rs),
            "shingle_agreement": round(sum(p["on_printed"] for p in rs) / sh, 4) if sh else None,
            "years": dict(collections.Counter(p["year"] for p in rs)),
            "heads_corrected_from_neighbours": sum("printed_ocr" in p for p in rs),
            "pages_fully_withheld": len(allp) - len(rs),
            "shingles_withheld": sum(p.get("shingles_withheld", 0) for p in allp),
        }
    summary["pages_below_min_shingles"] = len(weak)
    return {"summary": summary, "pages": pages, "weak_pages": weak}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True, type=Path)
    ap.add_argument("--pdf", nargs="+", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args(argv)
    res = check(args.db, args.pdf)
    args.out.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps(res["summary"], indent=1))
    bad = [p for p in res["pages"] if not p.get("agree") and not p.get("withheld_page")]
    for p in bad[:30]:
        print("DISAGREE", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
