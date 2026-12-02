# WS5 deploy note (Federal Supreme Court, OCR audit, arbitral tribunals)

Branch `claude/cranky-vaughan-7bf61d`, not pushed. Nothing on this branch changes the
serving code, `publish.py`, a schema, `base_scraper.py` or a scraper. Everything below that
touches the VPS is Jonas's to run (VPS permission boundary).

## What merging changes

Only new files: four read-only scripts, one shard-repair script (dry run by default), one
test file, and the reports and count outputs under `docs/claude/bgex-parity-2026-12/`.
`make test` covers them offline (tests/test_bgex_parity_ws5.py).

| Script | What it does | Network |
|---|---|---|
| `scripts/bge_toc_census.py` | BGE volume listings: CLIR (vol. 80–) and DFR index (vol. 1–79) → `bge_toc.json` | search.bger.ch, servat.unibe.ch, ~370 requests at 3 s |
| `scripts/bger_aza_census.py` | AZA "N Urteile gefunden" per month since 2000 → `bger_aza_census.json` | search.bger.ch, ~325 requests at 3 s (Mac / tunnel exit) |
| `scripts/bgex_parity_ws5_counts.py` | the like-for-like count → `ws5_counts.json` | none |
| `scripts/bge_historical_holes.py` | printed ruling numbers missing between held rulings, checked in the neighbours' scans → `bge_historical_holes.json` | www.fallrecht.ch (cached) |
| `scripts/bge_historical_ocr_audit.py` | the OCR audit (sample / score / tesscheck) | www.fallrecht.ch (cached) |
| `scripts/apply_bge_ocr_corrections.py` | writes proofread excerpts into the `bge_historical` shard | none |

## Re-running the count on production (optional, after the build)

The committed counts come from the HuggingFace mirror of 1 Dec 2026 (the served corpus).
To recount on the live DB, only when the build is not running (invariant 9):

```bash
systemctl is-active opencaselaw-publish.service   # must print: inactive
```

```bash
cd /opt/caselaw/repo && nice -n 19 ionice -c 3 python3 scripts/bgex_parity_ws5_counts.py --db output/decisions.db --toc docs/claude/bgex-parity-2026-12/bge_toc.json --aza docs/claude/bgex-parity-2026-12/bger_aza_census.json --bodies docs/claude/bgex-parity-2026-12/ws5_bodies.json --out /tmp/ws5_counts.json
```

The script refuses to run while `opencaselaw-publish` is active.

## Shard edit: OCR corrections (needs Jonas's OK)

`docs/claude/bgex-parity-2026-12/bge_ocr_corrections.jsonl` holds every audited excerpt that
had an error: our text and the proofread printed text. Applying it replaces those excerpts in
`output/decisions/bge_historical.jsonl` (about 150 words each, nothing else in the row).

Pre-checks (publish, incremental publish and the 01:00 scrape must all be idle):

```bash
systemctl is-active opencaselaw-publish.service opencaselaw-publish-incremental.service opencaselaw-scrape.service; pgrep -af "bge_historical" || echo "no writer"
```

Dry run, read the per-row status, then apply:

```bash
cd /opt/caselaw/repo && python3 scripts/apply_bge_ocr_corrections.py output/decisions/bge_historical.jsonl --corrections docs/claude/bgex-parity-2026-12/bge_ocr_corrections.jsonl
```

```bash
cd /opt/caselaw/repo && python3 scripts/apply_bge_ocr_corrections.py output/decisions/bge_historical.jsonl --corrections docs/claude/bgex-parity-2026-12/bge_ocr_corrections.jsonl --apply
```

**Stop** if the dry run reports `not_located` for more than a handful of rows (the shard text
differs from the served text more than dehyphenation explains). Undo: the replaced texts are
in `output/decisions/bge_historical.jsonl.ocrfix-<date>.undo` (JSON lines, not ingested).
The next full build serves the corrected text.

This fixes the audited excerpts only. The audit's point is the measured error rate of the
whole historical collection; correcting the collection needs a re-OCR (see the report's
follow-ups), not these excerpts.

## Decisions for Jonas

1. **OCR corrections**: apply the excerpt corrections (above), yes or no.
2. **WIPO .ch/.li decisions scraper** (`ws5_arbitral_census.md`): ~270 DCH decisions since
   2010 plus older and .li ones, Swiss law, robots-allowed, self-published by WIPO. Build it?
3. **CAS**: its archive forbids third-party reproduction without consent. Ask CAS, or leave it.
4. **Historical BGE that DFR cannot list** (`bge_historical_holes.json`): 16 printed rulings
   found as headers in neighbours' scans; most start on the same printed page as a held
   ruling, which DFR's one-code-per-page index cannot express. Adding them needs an id rule
   for two rulings on one page (e.g. `bge_40_III_437_2`) and their text cut from the
   neighbour's scan. Proceed?
5. **BGer reconcile blind spot**: `scripts/build_bger_held_index.py` and
   `BgerScraper._norm_docket` key "B 100/00" and "B_100/2000" apart, so the ~14,900 EVG twin
   rows count twice and the 2000–2007 reconcile windows read as complete while the AZA
   census shows 2001 −7, 2002 −5, 2004 −4, 2006 −3, 2007 −12 judgments. Fold the two-digit
   year in the key and re-run the reconcile for 2000–2008.
