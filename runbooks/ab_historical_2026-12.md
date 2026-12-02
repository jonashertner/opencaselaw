# Parliament (WS1): Bulletin 1891–1999, Geschäft spine, joint sittings — deploy runbook, 2026-12

Branch `claude/ws1-parliament` (WS1 of the BGEx parity programme, not
pushed). It carries the Curia Vista branch rebased onto main
(`claude/curia-vista`, deploy steps in `runbooks/curia_vista_2026-11.md`)
and adds, all inside the not-yet-deployed sidecar `curia_vista.db`:

1. **Joint sittings (V) paginate per sitting** — printed check 113/113.
2. **Geschäft spine** — 68,854 Geschäfte with 452,432 texts (Vorstoss
   texts, reasons, Federal Council answers and proposals, DE/FR/IT).
3. **The Bundesarchiv layer 1891–1999** — the printed Amtliches /
   Stenographisches Bulletin (46,845 units, 42,753 debate units), plus the
   Protokolle der Bundesversammlung 1921–1971 (6,266 sittings) and the
   Übersicht der Verhandlungen 1891–1995, from the Federal Archives'
   open-data copy.

Built and checked on the Mac (2026-12-02): `output/curia_vista/curia_vista_ws1.db`
(5.6 GB). Counts: `docs/claude/bgex-parity-2026-12/ws1_counts.json` (§6).

## 0. Gate items (CLAUDE.md invariant 5) — surfaced, not applied

| Item | State |
|---|---|
| Schema: new tables in `curia_vista.db` (`business_details`, `business_texts` + FTS, `related_businesses`, `hist_units`, `hist_pages` + FTS) | In the builder. The DB is a new sidecar, not deployed; no live schema changes. |
| Unit: the weekly `opencaselaw-curia-vista.service` must pass the historical layer to the rebuild | **Proposed text in §3, NOT written** to `systemd/`. The committed unit (approved 11-16) builds without it. |
| One-off data load on the volume (≈ 35 GB of PDFs, parse outputs) | Hand-over commands in §2 (Jonas runs; VPS state change). |
| `publish.py`, `state/`, exports | Untouched. Nothing in the Parquet / HF / pack path reads `curia_vista.db` (two tests). |

## 1. Source and terms

- **Source:** opendata.swiss dataset `ads` "Online-Amtsdruckschriften",
  organisation Schweizerisches Bundesarchiv BAR (issued 2025-03-06), one
  ZIP `https://sfa-laboratory.ch/data/ads/ADS.zip` (97.3 GB; per reference
  number a folder with PDF, CSV and OCR TXT, plus `metadata_ads.csv`).
  Pointed out by the WS2 session. The server answers HTTP range requests,
  so `search_stack/ads_zip.py` reads the central directory (3 requests)
  and the Bulletin's members, which lie contiguously (bytes 29.85–58.23 GB):
  **28.5 GB in 427 requests, ~5 minutes**. No request to the
  robots-restricted portal is needed for the load.
- **Terms:** `terms_open` ("Freie Nutzung": non-commercial and commercial
  use, attribution recommended). This replaces the admin.ch website clause
  ("Reproduktion … schriftliche Zustimmung") that would apply to scraping
  the portal. Every response carries a Bundesarchiv attribution naming the
  dataset and flags the text as uncorrected OCR (R2). The layer stays out
  of the CC0 exports like the rest of `curia_vista.db`; whether it may go
  into them is Jonas's call (the terms would allow it).
- **Defects of the open-data copy (handled):**
  - `metadata_ads.csv` repeats a wrong Referenznummer (20000988 fifty
    times, three others): `index-ads` repairs the 4 duplicated ids from
    the units' own CSVs.
  - **71 units** (20000989–20001000 and others in 1956/1972/1995) hold a
    neighbour's PDF under their number (byte-identical copies, the sheet
    names the neighbour). They are **not loaded**. The portal has the
    real PDFs; fetching them needs `viewOrigDoc` (robots-disallowed; my
    attempt from the Mac was refused by the permission classifier, so it
    was not made). List: `output/ab_historical/index/portal_repair.jsonl`.
    Jonas decides: fetch them through the tunnel at the backfill pace
    (`python3 -m search_stack.ab_historical --root … --min-interval 5 fetch --ids-file …`,
    71 requests), or tell the Bundesarchiv about the defect and wait.
  - Unit 20027581 is a debate of 8 April 1907 filed under 1970 (its
    duplicate 20046916 carries 1907). The loader withholds cites for any
    Bulletin unit whose year matches none of its reference-number
    neighbours (both copies; R1).

## 2. Load on the VPS (hand-over; Jonas runs)

Preconditions: the curia-vista deploy of `runbooks/curia_vista_2026-11.md`
(from this branch); ~40 GB free on the volume (212 GB free on 12-02).
sfa-laboratory.ch is reachable from the VPS directly (138 MB/s, no tunnel).

```bash
ssh -i ~/.ssh/caselaw root@46.225.212.40 'cd /opt/caselaw/repo && R=/mnt/HC_Volume_104655575/ab_historical && mkdir -p $R && for S in AB SWB UEV RV; do python3 -m search_stack.ab_historical --root $R index-ads --series $S && python3 -m search_stack.ab_historical --root $R fetch-ads --series $S; done'
```

```bash
ssh -i ~/.ssh/caselaw root@46.225.212.40 'cd /opt/caselaw/repo && R=/mnt/HC_Volume_104655575/ab_historical && nice -n 10 python3 -m search_stack.ab_historical --root $R parse --workers 4 --out $R/pages.jsonl.gz && for S in SWB UEV RV; do nice -n 10 python3 -m search_stack.ab_historical --root $R parse --series $S --workers 4 --out $R/pages_$S.jsonl.gz; done'
```

Expected (Mac run): AB 46,845 units / 250,786 pages / 235,881 certain /
160 Tesseract / 0 ref mismatches; SWB 7,126 / 157,249; UEV 842 / 17,827;
RV 2. Parse ~6 min with 8 workers on the Mac; give the VPS 4 and run it
outside the 03:30 build. Alternative: rsync the Mac's parse outputs
(`output/ab_historical/pages*.jsonl.gz`, 0.6 GB) instead of parsing, and
the PDFs (`output/ab_historical/pdf`, 34 GB) only if they should live on
the volume as well.

Then rebuild the sidecar once with the layer (or rsync
`output/curia_vista/curia_vista_ws1.db` from the Mac as step 2 of the
curia-vista runbook does) and write the cite switch:

```bash
ssh -i ~/.ssh/caselaw root@46.225.212.40 'echo "N,S" > /mnt/HC_Volume_104655575/curia_vista/hist_page_cites_councils'
```

## 3. Weekly unit — ExecStart with the layer (written to the unit 2026-12-02)

```
    /usr/bin/python3 -m search_stack.build_curia_vista_db --snapshot "$$next" \
        --output "$$CV_DB" --page-cites "$$(cat "$$CV/page_cites_councils")" \
        --golden "$$CV/golden.json" \
        --hist /mnt/HC_Volume_104655575/ab_historical/pages.jsonl.gz \
               /mnt/HC_Volume_104655575/ab_historical/pages_SWB.jsonl.gz \
               /mnt/HC_Volume_104655575/ab_historical/pages_UEV.jsonl.gz \
               /mnt/HC_Volume_104655575/ab_historical/pages_RV.jsonl.gz \
        --hist-page-cites "$$(cat "$$CV/hist_page_cites_councils" 2>/dev/null)"; \
```

A missing parse file is skipped with a warning. The weekly rebuild takes
~4 min on the Mac (220 s) and needs 2 × 5.6 GB free for `.tmp` + `.stage`.

## 4. Joint sittings (V): evidence and decision

V pages are printed at the end of each session's Nationalrat pages and
continue its numbering; the 11-16 build derived all V sittings of a year
as one flow, so every jump between sittings made the text uncertain and
the first text of a sitting took the previous sitting's last page. Each V
sitting is now its own flow (uncertain V passages 1,945 → 14).

Printed check (`scripts/curia_vista_v_check.py`): the Parlamentsdienste
publish each session's joint sittings as
`parlament.ch/centers/documents/de/VB_<session>_<yymm>.pdf` (found from
2013; 52 volumes fetched 6 s apart). Matching shingles only against V
passages of the head's own sitting date (elections repeat the same
formulas under the same Geschäft, which fooled the Geschäft-restricted
check): **113 / 113 printed pages agree, 53 sittings 2013–2026, 40,957 /
40,977 shingles on the printed page** (`ws1_v_check.json`). One court cite
in range (BVGer A-4401/2024, "BO 2024 V 2028") is consistent with the
derivation (2027–2028).

**Recommendation:** serve V cites — write `N,S,V` instead of `N,S` into
`page_cites_councils` at deploy (curia-vista runbook step 2). V before
2013 has no printed volume online to check; the derivation rule is the
same.

The 188-page N/S printed check was re-run on the rebased build: 188 / 188
(N 114, S 74), `ws1_printed_check_rebased.json`.

## 5. Spot check of the 1891–1999 layer (44 random pages)

`docs/claude/bgex-parity-2026-12/ws1_spotcheck.md`: 4 pages per decade
1890s–1990s. **Printed page 44 / 44 correct** (16 by an independent OCR of
the running head, 28 read off the scan by eye); the stored text is each
page's own text, word agreement with an independent Tesseract pass median
0.99. Page certainty over the whole layer: 94 % of Bulletin pages carry a
printed page (99 %+ per decade from the 1920s; 81–92 % in the 1890s/1900s,
where a running head that disagrees withholds the page). The cite series
follows the year: "Sten.Bull. NR 1925 S. 123" / "Bull. stén. CN 1925
p. 123" through 1962, "AB 1985 N 123" / "BO 1985 CN 123" from 1963 (no
Italian form before 1963; no V cites before 1999). The Protokolle,
Übersicht and Repertorium are served without cites.

## 6. Counts — `docs/claude/bgex-parity-2026-12/ws1_counts.json`

MatEx (bgex.ch/info/quellen, 2026-12-02): 221,431 "Einträge", no
breakdown. Every line below names its unit; only what is loaded with full
text counts; speeches, Vorstoss texts and Federal Council answers are
never entries; covers, title pages, contents and speakers' lists are
excluded.

| Line | Unit | Entries |
|---|---|---|
| Bundesblatt 1850– | work (Fedlex ELI, all languages together; live materialien.db, read-only 12-02) | 28,404 (43,861 language versions) |
| Vernehmlassungen 1993– | procedure | 2,702 (10,610 documents) |
| Curia Vista Geschäfte (1978–, mostly 1995–) | Geschäft | 68,854 |
| Debates 1999-12-06– (Curia Vista) | Geschäft per council per sitting | 74,817 (71,140 agenda items; 350,775 speeches not counted) |
| Debates 1891-06-04 – 1999-10-08 (Bundesarchiv) | text unit = Geschäft per council per sitting | 42,753 (N 29,606, S 12,724, V 417; Sten.Bull. 8,893, AB 33,860) |
| Protokolle der Bundesversammlung 1921–1971, Übersicht der Verhandlungen 1891–1995 | sitting / session volume | 6,692 |

| Total | Rule | Entries | vs MatEx |
|---|---|---|---|
| **like-for-like** | debates per Geschäft per sitting in both eras (the Bundesarchiv's own unit: jointly debated Geschäfte are separate units sharing pages — 1990s: 3,082 shared page ranges, 8,539 units) | **224,222** | **+2,791** |
| documents | every Bundesblatt language version and consultation document | 247,587 | +26,156 |
| strictest | Curia Vista per agenda item | 220,545 | −886 |

The archive and Curia Vista join without overlap: the Bundesarchiv's
Bulletin ends 1999-10-08 at N page 2368, Curia Vista starts 1999-12-06 at
N 2369. Still to add: the 71 units of §1 (+~65), and every weekly Curia
Vista delta.

## 7. Checks after deploy

- `search_debates {"query":"Zolltarif","date_to":"1925-12-31"}` → hits
  with `source: "bar_scan"`, `ocr: true`, `historical_attribution`; cited
  pages "Sten.Bull. NR 19xx S. n".
- `get_debate {"unit_id": 20030004}` → Voranschlag des Bundes für 1926,
  Nationalrat 8.2.1926, pages 1–9, "Sten.Bull. NR 1926 S. 1" …
- `get_business {"business": "91.1039"}` → Einfache Anfrage Ruf Markus,
  submitted text and the Federal Council's answer.
- `search_debates {"query":"Kriegsmaterial Export","scope":"vorstoesse"}`.
- `scripts/tool_surface_check.py`: +3 tools against main
  (`search_debates`, `get_debate`, `get_business`).

## 8. Rollback

Rebuild without `--hist` (layer gone, rest unchanged) or the curia-vista
rollback. `rm -r /mnt/HC_Volume_104655575/ab_historical` frees ~35 GB.

## 9. The AB 1982–1999 rows in `ch_vb` — decided: drop once the layer is live

`ch_vb` holds about 7,090 Amtliches Bulletin pages (1982–1999, old
entscheidsuche CH_VB feed, restored 2026-10-30 as the only searchable
pre-1999 AB): the same Bundesarchiv units this layer loads, but as fake
decisions (every row `de`, unreliable dates, no council, no printed page).
**Jonas, 2026-12-02: drop them once the layer is live.** The Bundesblatt,
Amtliche Sammlung and VPB rows stay.

`scripts/ch_vb_drop_ab.py` drops a row only if its portal id is a Bulletin
reference number **and** the live `curia_vista.db` serves that unit
(`hist_units`, read-only); without a loaded layer it refuses (exit 2).
Dry run on the HF copy of 11-16 against the Mac build: 22,916 → 15,834 rows,
7,082 dropped, 6 kept (20026157–20026165, among the 71 units the open-data
copy holds wrongly; they go once fetched from the portal and loaded).

Steps (hand-over; after §2–3 are live and `get_debate {"unit_id": 20012345}`
answers; outside 01:00 scrape / 03:30 build / 20:00 incremental):

```bash
ssh -i ~/.ssh/caselaw root@46.225.212.40 'cd /opt/caselaw/repo && python3 scripts/ch_vb_drop_ab.py --layer output/curia_vista.db'
```

```bash
ssh -i ~/.ssh/caselaw root@46.225.212.40 'cd /opt/caselaw/repo && python3 scripts/ch_vb_drop_ab.py --layer output/curia_vista.db --apply && echo "OCL_SWAP_GATE_EXEMPT=ch_vb" >> .env.publish'
```

The per-court gate would refuse a 31 % shrink, so the next full build
needs the exemption (as on 10-27); remove that line from `.env.publish`
after the build logs the `ch_vb … rows, exempt` swap. Backup:
`output/decisions/es_ch_vb.jsonl.bak-pre-ab-drop` (rollback = copy back +
exemption). The 10-30 restore script is not needed again.

## Deployed 2 Dec 2026 (20:11–20:16 UTC)

Staged DB `curia_vista.db.incoming` (quick_check ok, 54,815 historical units,
350,775 debates) moved into place on the volume; `output/curia_vista.db`
symlink, `current -> snapshot-2026-11-16`, `page_cites_councils` and
`hist_page_cites_councils` = `N,S`; rolling restart on 0b957d01 (8/8
healthy); `opencaselaw-curia-vista.timer` enabled (first run Sun 6 Dec
01:00 UTC). Checked live: `search_debates` Kartellrenten (2002 debate +
1995 scan page "AB 1995 N 1210"), `get_business` 91.1039,
`get_debate(unit_id=20030004)` ("Sten.Bull. NR 1926 S. 1–9").
§9 applied 22:31 UTC the same night (publish, incremental and scrape
inactive): 22,925 → 15,840 rows, 7,085 Bulletin rows dropped, 6 kept
(20026157, 20026161–20026165: units the layer lacks); backup
`es_ch_vb.jsonl.bak-pre-ab-drop`; `OCL_SWAP_GATE_EXEMPT=ch_vb` appended to
`.env.publish`. The exemption removes itself: transient unit
`ocl-chvb-exempt-cleanup` (script `/root/ocl-chvb-exempt-cleanup.sh`, log
`logs/chvb_exempt_cleanup.log`) waits for the next `opencaselaw-publish`
run to finish; on success with the `ch_vb … rows, exempt` line in that
run's log it deletes the exact line, a failed run keeps it for the next
one, anything else (or 4 days without a finished run) keeps it and fires
`ntfy-alert@`. Check after the 3 Dec build: the log, and
`grep -c '^OCL_SWAP_GATE_EXEMPT' .env.publish` = 0.
