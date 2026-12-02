#!/usr/bin/env python3
"""Parliamentary materials: entries by type and date floor, like-for-like
with BGEx's MatEx (bgex.ch/info/quellen, 2 Dec 2026: "Bundesblatt,
Amtliches Bulletin, Bundesarchiv, Curia Vista, Vernehmlassungen —
221'431 Einträge; Botschaften ab 1850, Debatten ab 1891, Vernehmlassungen
ab 1995").

MatEx publishes one number and no breakdown, so every line here names its
unit, and the headline uses the coarsest unit a source has (one entry per
document, per Geschäft, per debate item), never a finer one:

* Bundesblatt: documents (Botschaften, Berichte, Entwürfe, …) 1850-,
  ``conservative`` = the German versions only (one per work where a
  German version exists), ``documents`` = every language version.
* Vernehmlassungen: procedures (conservative) / documents.
* Curia Vista Geschäfte: one per Geschäft (every type, since the 1995
  Wintersession). Their Vorstoss texts and Federal Council answers are
  NOT counted as entries of their own.
* Debates 1999-12-06 on (Curia Vista): one per agenda item per sitting
  (``subjects`` with at least one transcript), the unit of a printed AB
  text unit. Speeches (transcript blocks) are reported, never counted.
* Debates 1891 to 1999-12-05 (Bundesarchiv scans): one per text unit (a
  Geschäft in one council at one sitting), front matter (cover, title
  page, contents, speakers' lists, indexes) excluded; units the portal
  lists on or after 1999-12-06 are Curia Vista's and excluded.

    python scripts/ws1_parliament_counts.py \\
        --curia-vista output/curia_vista/curia_vista.db \\
        --ab-index output/ab_historical \\
        --stats docs/stats.json \\
        --out docs/claude/bgex-parity-2026-12/ws1_counts.json
"""
from __future__ import annotations

import argparse
import collections
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from search_stack.ab_historical import CURIA_VISTA_START, read_index  # noqa: E402

MATEX = {"entries": 221431, "as_of": "2026-12-02", "source": "https://bgex.ch/info/quellen",
         "scope": "Bundesblatt, Amtliches Bulletin, Bundesarchiv, Curia Vista, Vernehmlassungen",
         "floors": {"botschaften": 1850, "debates": 1891, "vernehmlassungen": 1995}}

# Front and back matter of a Bulletin volume, by listed title (the portal
# lists titles in the session's UI language) and by text category.
FRONT_TITLES = {
    "umschlag", "titelblatt", "inhalt", "inhaltsverzeichnis", "rednerliste",
    "couverture", "frontispice", "index", "liste des orateurs", "table des matières",
    "copertina", "frontespizio", "indice", "elenco degli oratori",
}
FRONT_CATEGORIES = {
    "inhaltsverzeichnisse/rednerlisten", "jahresinhaltsverzeichnisse/jahresrednerlisten",
    "sachregister", "index/liste des orateurs", "index annuel/liste annuelle des orateurs",
    "index des thèmes",
}


def is_front(row: dict) -> bool:
    t = (row.get("title") or "").strip().rstrip(".").lower()
    c = (row.get("category") or "").strip().lower().replace("-", "")
    return t in FRONT_TITLES or c in FRONT_CATEGORIES or c.startswith("inhaltsverzeichnis") \
        or c.startswith("jahresinhalt") or c.startswith("index")


def ab_index_counts(root: Path) -> dict:
    by_decade: collections.Counter = collections.Counter()
    by_council: collections.Counter = collections.Counter()
    by_category: collections.Counter = collections.Counter()
    years = set()
    front = overlap = undated = 0
    total = 0
    seen = set()
    for r in read_index(root):
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        if is_front(r):
            front += 1
            continue
        if (r.get("q_from") or "") >= CURIA_VISTA_START:
            overlap += 1
            continue
        y = r.get("year") or r.get("listed_year")
        if not y:
            undated += 1
        total += 1
        years.add(y)
        by_decade[f"{(y // 10) * 10}s" if y else "unknown"] += 1
        by_council[r.get("council") or "unknown"] += 1
        by_category[r.get("category") or "unknown"] += 1
    return {
        "unit": "text unit (one Geschäft in one council at one sitting), front matter excluded",
        "entries": total, "first_year": min((y for y in years if y), default=None),
        "last_year": max((y for y in years if y), default=None),
        "years_listed": len({y for y in years if y}),
        "front_matter_excluded": front,
        "overlap_with_curia_vista_excluded": overlap,
        "by_decade": dict(sorted(by_decade.items())),
        "by_council": dict(by_council.most_common()),
        "by_category": dict(by_category.most_common()),
    }


def _one(conn, sql, *params):
    return conn.execute(sql, params).fetchone()[0]


def curia_vista_counts(db: Path) -> dict:
    conn = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    try:
        geschaefte_by_type = dict(conn.execute(
            "SELECT COALESCE(type_name_de, 'unbekannt'), COUNT(*) FROM business_details "
            "GROUP BY 1 ORDER BY 2 DESC").fetchall())
        texts = dict(conn.execute(
            "SELECT kind, COUNT(DISTINCT business_number) FROM business_texts GROUP BY 1").fetchall())
        out = {
            "geschaefte": {
                "unit": "Geschäft (Curia Vista Business, all types)",
                "entries": _one(conn, "SELECT COUNT(*) FROM business_details"),
                "first_submission": _one(conn, "SELECT MIN(submission_date) FROM businesses"),
                "by_type": geschaefte_by_type,
                "with_texts_not_counted_separately": {
                    "submitted_text": texts.get("submitted_text", 0),
                    "reason": texts.get("reason", 0),
                    "federal_council_response": texts.get("federal_council_response", 0),
                    "federal_council_proposal": texts.get("federal_council_proposal", 0),
                },
            },
            "debates_curia_vista": {
                "unit": "agenda item per sitting with transcript (Curia Vista Subject)",
                "entries": _one(conn, "SELECT COUNT(DISTINCT subject_id) FROM debates "
                                      "WHERE meeting_id IS NOT NULL"),
                "geschaeft_item_pairs": _one(conn, "SELECT COUNT(*) FROM (SELECT DISTINCT d.subject_id, "
                                                   "sb.short_number FROM debates d JOIN subject_businesses "
                                                   "sb ON sb.subject_id = d.subject_id)"),
                "speeches_not_counted": _one(conn, "SELECT COUNT(*) FROM debates"),
                "first_date": _one(conn, "SELECT MIN(date) FROM debates"),
                "last_date": _one(conn, "SELECT MAX(date) FROM debates"),
            },
        }
        try:
            hist = conn.execute(
                "SELECT COUNT(*), MIN(date), MAX(date), SUM(n_pages), SUM(n_pages_certain) "
                "FROM hist_units WHERE front_matter = 0 AND after_curia_vista = 0").fetchone()
            out["debates_bar_scans_loaded"] = {
                "unit": "text unit with full text in curia_vista.db",
                "entries": hist[0] or 0, "first_date": hist[1], "last_date": hist[2],
                "pages": hist[3] or 0, "pages_with_certain_printed_page": hist[4] or 0,
                "pages_tesseract": _one(conn, "SELECT COUNT(*) FROM hist_pages WHERE ocr_source = 'tesseract'"),
            }
        except sqlite3.OperationalError:
            pass
        meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        out["snapshot"] = meta.get("snapshot")
        out["downloaded"] = meta.get("downloaded")
        return out
    finally:
        conn.close()


def stats_counts(stats_path: Path) -> dict:
    s = json.loads(stats_path.read_text())["interesting_stats"]
    m, c = s["materialien_coverage"], s["consultation_coverage"]
    return {
        "bundesblatt": {
            "unit": "Bundesblatt document (Botschaft, Bericht, Erlassentwurf, …)",
            "entries_conservative": m["by_language"]["de"],
            "entries_documents": m["total_documents"],
            "by_language": m["by_language"], "by_doc_type": m["by_doc_type"],
            "first_year": m["year_range"]["from"],
            "source": f"{stats_path.name} interesting_stats.materialien_coverage",
        },
        "vernehmlassungen": {
            "unit": "procedure (conservative) / document",
            "entries_conservative": c["procedures"], "entries_documents": c["documents"],
            "first_year": c["year_range"]["from"], "counted_at": c.get("counted_at"),
            "source": f"{stats_path.name} interesting_stats.consultation_coverage",
        },
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--curia-vista", type=Path, required=True)
    ap.add_argument("--ab-index", type=Path, required=True, help="ab_historical root (index/*.jsonl)")
    ap.add_argument("--stats", type=Path, required=True, help="docs/stats.json")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)

    st = stats_counts(args.stats)
    cvc = curia_vista_counts(args.curia_vista)
    ab = ab_index_counts(args.ab_index)
    lines = {
        "bundesblatt": st["bundesblatt"],
        "vernehmlassungen": st["vernehmlassungen"],
        "curia_vista_geschaefte": cvc["geschaefte"],
        "debates_1999_curia_vista": cvc["debates_curia_vista"],
        "debates_1891_1999_bar_scans": ab,
    }
    if "debates_bar_scans_loaded" in cvc:
        lines["debates_1891_1999_full_text_loaded"] = cvc["debates_bar_scans_loaded"]
    conservative = (st["bundesblatt"]["entries_conservative"]
                    + st["vernehmlassungen"]["entries_conservative"]
                    + cvc["geschaefte"]["entries"] + cvc["debates_curia_vista"]["entries"]
                    + ab["entries"])
    documents = (st["bundesblatt"]["entries_documents"]
                 + st["vernehmlassungen"]["entries_documents"]
                 + cvc["geschaefte"]["entries"] + cvc["debates_curia_vista"]["geschaeft_item_pairs"]
                 + ab["entries"])
    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "matex": MATEX,
        "counting_rule": ("One entry per document / procedure / Geschäft / debate item; "
                          "speeches, Vorstoss texts and Federal Council answers are features "
                          "of an entry, never entries. 'conservative' counts the Bundesblatt "
                          "in German only and Vernehmlassungen per procedure; 'documents' "
                          "counts every language version and every consultation document."),
        "date_floors": {
            "bundesblatt": st["bundesblatt"]["first_year"],
            "vernehmlassungen": st["vernehmlassungen"]["first_year"],
            "debates": ab["first_year"],
            "geschaefte_spine": cvc["geschaefte"]["first_submission"],
        },
        "lines": lines,
        "totals": {"conservative": conservative, "documents": documents,
                   "matex": MATEX["entries"],
                   "ahead_conservative": conservative - MATEX["entries"],
                   "ahead_documents": documents - MATEX["entries"]},
        "inputs": {"curia_vista_snapshot": cvc.get("snapshot"),
                   "curia_vista_downloaded": cvc.get("downloaded")},
    }
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
