# Runbook: Mnemosyne report of 2026-11-30 (and 2026-11-28 item 2)

Nineteen cases in six patterns, almost all `get_erwaegung`. All reproduced on the public API
on 2026-11-30 (18:30 UTC) before any change. Work in worktree `.claude/worktrees/mn1130-fixes`,
branch `claude/mn1130-fixes` off origin/main 75bd5123. Nothing committed.

| # | Finding | Cause | Fix | Lands |
|---|---|---|---|---|
| 1 | AG ZOR.2014.81 ends with the head of ZBE.2013.5; `statutes` takes its norms | ag.ch serves a Leitentscheid as the PDF of its yearbook pages | scraper keeps the own entry (`own_collection_entry`); shard repair | code: next scrape; data: step 3 |
| 2 | Index built from Dispositiv / Rechtsbegehren / Sachverhalt (7 rulings) | Dispositiv and Erwägungen headings not known; "6.a)", "1.Selon", roman numbers not read | `search_stack/extract_decision_structure.py` | 2g re-extract (step 2) |
| 3 | Text fallback takes a date, a footnote or a numbered fact as a heading | bare "N Word" accepted, no month guard; arabic number served against a roman index | `mcp_server._erwaegung_from_text`, `_text_heading_fits_structure` | deploy (step 1) |
| 3b | `vd_findinfo_25_2015_PHC` canonical = an unrelated 2016 ruling | manifest link with `date_match=0` used for the labels | `_manifest_date_match_clause` in `mcp_server.py` | deploy (step 1) |
| 4 | BGE 44 II 348, 45 II 527, 50 II 46, NE CACIV.2024.19 (+ 11-28: BGE 52 II 434, 78 II 265) | OCR openers / Dispositiv lines, "10.En", "44 11 p.", ordinals "10"/"20", OCR ruling headers | extractor + `bge_historical_segment.py` | 2g re-extract (step 2) |
| 5 | TI 11.2021.159 holds only head + remedies | row missed by the 10-15 refetch pass; source has 47,782 chars | existing `scripts/refetch_ti_gerichte_text.py` | step 4 |
| 6 | VS C1 13 98 (BGer note date), C1 25 12 (portal error, a Sunday) | 03-12 `repair_decision_dates.py --all` pass; portal metadata | `scripts/restore_vs_dates.py` | step 5 |

## Measured

* Extractor regression, HF mirror (2026-09-28, 76 court files), old (origin/main) vs new:
  see the numbers recorded at the end of this file. Every change class was sampled.
* AG repair rehearsed on byte copies of the live shards (sha256 `366c4815…` / `0759b3ff…`):
  358 + 1 rows trimmed, only `full_text` / `cited_decisions` / `text_trim` change, rerun 0.
* VS repair rehearsed on byte copies (sha256 `a39d47cd…` / `06fcf179…`): direct 252 restored
  + 10 portal errors, es copies 429 + 1; build Pass-1 folds 4,007 → 4,006, no new text loss,
  42 held by the collision guard; rerun 0. Portal cross-check (318 rows fetched read-only):
  every stamped row restored has portal `date_decision` = head date.

## Steps (Jonas)

0. Review the diff in the worktree; full suite; commit; push (temp-index commit if main is dirty).

1. **Deploy** (server code): VPS `git merge --ff-only`, rolling restart. Verify on the public API:
   * `get_erwaegung ne_gerichte_CC.2000.58 E. 2` no longer returns "2 mars 1999 …"
     (until step 2 lands it is `pinpoint_not_found`; after it, the real E. 2).
   * `get_erwaegung vd_gerichte_CO10.037814 E. 15` and `fr_gerichte_101_2011_19 E. 7`: not found.
   * `/api/decisions/vd_findinfo_25_2015_PHC`: no `canonical_decision_id` pointing at
     `vd_gerichte_CO06.037601` (field equals its own id, `is_canonical` true).

2. **Structure re-extract**: the extractor's source hash changes, so the next build's step 2g
   re-extracts everything (~4 h longer than usual, as on 11-28). Nothing to do by hand.
   After that swap, run Mnemosyne's script (`~/…/scratchpad/mn1130/check.py`, or the one in
   the report) and expect:
   * NE CC.1996.590 E. 1 "Selon la jurisprudence …", E. 7 "Pour l'ensemble …"
   * GR ZK1 2015 59 E. 3 "Vorab ist …", E. 3h present; ZH LF200041 E. 6 "a) In Ziffer 3 …", E. 6b present
   * BGE 56 I 480 E. 1 "La norma dell'art. 656 CC …"; VD CO06.006184 E. VI present
   * vd_findinfo_25_2015_PHC E. III present, E. 42 not found
   * BGE 50 II 46 E. 3, NE CACIV.2024.19 E. 10, BGE 44 II 348 E. 2 present; BGE 44 II 348 E. 11
     and BGE 45 II 527 E. 44 gone; BGE 52 II 434 E. 1–2, BGE 78 II 265 E. 2/6/7 present.

3. **AG shard trim** (window: after the 01:00 scrape logged Done, before 03:30):
   ```
   cd /opt/caselaw/repo
   python3 scripts/repair_ag_collection_entries.py output/decisions/ag_gerichte.jsonl output/decisions/es_ag_gerichte.jsonl --examples 5
   python3 scripts/repair_ag_collection_entries.py output/decisions/ag_gerichte.jsonl output/decisions/es_ag_gerichte.jsonl --apply
   python3 scripts/repair_ag_collection_entries.py output/decisions/ag_gerichte.jsonl output/decisions/es_ag_gerichte.jsonl   # expect 0
   ```
   Expect ~359 trimmed (more if the shard grew). Backups `*.bak-agtrim-<date>`. After the swap:
   `/api/decisions/ag_zivilgericht_ZOR.2014.81` ends "… nötigen Aufwendungen zu ersetzen.",
   `statutes` without Art. 570 ZGB / Art. 59 ZPO.

4. **TI re-fetch** (tunnel up; the existing tool, resumable, skips ids already fetched):
   ```
   nohup python3 scripts/refetch_ti_gerichte_text.py fetch >> logs/ti_refetch.log 2>&1 &
   python3 scripts/refetch_ti_gerichte_text.py apply --dry-run      # in the window
   python3 scripts/refetch_ti_gerichte_text.py apply
   ```
   Then `ti_gerichte_11.2021.159` ~47,000 characters with "in diritto".

5. **VS dates** (window as in 3; same night is fine, different shards):
   ```
   python3 scripts/restore_vs_dates.py output/decisions/vs_gerichte.jsonl output/decisions/es_vs_gerichte.jsonl \
       --portal runbooks/vs_portal_dates_2026-11-30.json --examples 5
   python3 scripts/restore_vs_dates.py ... --apply
   python3 scripts/restore_vs_dates.py ...     # expect rows_changed 0
   ```
   The script refuses if build Pass 1 would lose a text. After the swap: `cite vs_gerichte_C1 13 98`
   → 15. Dezember 2014; `cite vs_gerichte_C1 25 12` → 21. Mai 2026.

6. Reply to Mnemosyne (11-27, 11-28, 11-30 all unanswered; the GE-live note too).

## Not fixed (say so in the reply)

* ZH Bezirksgericht CP030032-L numbers its Erwägungen per section (IV. A. 1., B. 1.1, C. 5.2):
  a flat "E. 5" is ambiguous there. The Dispositiv and the "5. Auflage" line are gone, but the
  index still repeats numbers across sections.
* BGE 45 II 527 has no numbered Erwägungen at all (one block); after the fix "E. 1" is honestly
  not found instead of "E. 44".
* BGE 52 II 428 is labelled `de` but is French; its structure stays empty (language data issue).
* VS: 42 rows held by the collision guard, 28 + 53 where the head and the 03-12 stamp disagree,
  4 where the closing line disagrees: left as they are.

## Extractor regression (HF mirror 2026-09-28, 1,021,602 rows, old = origin/main 75bd5123)

| Class | Rows | What it is (sampled) |
|---|---|---|
| same numbers, text changed | 176,829 | last Erwägung no longer carries the Dispositiv heading or orders ("le Tribunal administratif fédéral prononce :", "Das Gericht erkennt: 1. …") |
| only additions | 73,971 | lettered units written "a)\n" (VD, FR, TI, GR); roman I.–XI. in VD |
| gained structure | 18,893 | GE rulings whose early "PAR CES MOTIFS" match cut the reasoning to nothing; NE "C O N S I D É R A N T"; TI |
| only removals | 20,283 | Dispositiv orders after "Das Gericht erkennt:", "Es wird erkannt:", "Par ces motifs, la Juge unique"; numbered facts before "En droit" |
| renumbered | 18,042 | stray single numbers ("E. 50", "E. 45") replaced by the real sequence; "3aa" → "3b/aa" |
| lost all structure | 4,312 | removal / irrecevability orders whose orders 1.–3. were the only "Erwägungen" (BGer, BVGer, GE, TI "pronuncia:") |

No row raised. Every class above was sampled (≥ 3 rows each, plus 10 at random across all
changes): all improvements except where both old and new are wrong in the same way (ZH
section-restart numbering). Regression traps found and fixed during the run: "1. 1.1 Ob die …"
(BVGer) must stay a heading; "consid.\n2.a. du …" and "2.a. Es sei …" are not headings.
