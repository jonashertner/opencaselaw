# ZG GVP rows carry their neighbours' yearbook text (2026-12-20)

Status: **committed on branch `claude/compassionate-rosalind-82797f`, not
pushed, not applied.** Dry run done on the VPS shard on 2026-12-21; it wrote
nothing. No shard or production DB has been changed.

## Question

Rows from the Zug GVP yearbook (`bgs.zg.ch/app/de/decrees/<n>`, PDF
`decwork.zg.ch/api/main/v1/de/decrees_pdf/<n>`, written by
`scrapers/cantonal/zg_gvp.py`) start mid-sentence with the end of the previous
yearbook entry, and some end with the next entry's regeste (`S 2023 6-8` opens
"III. Strafrecht Urteil des Bundesgerichts 6B_805/2019 ..." and closes with a
BGFA regeste). Does the decwork PDF span whole pages, or does the scraper slice
wrongly?

## Root cause

**The PDFs are whole printed pages.** DecWork splits each GVP volume page by page
(producer PyPDF2, 420×595 pt pages, every publication year 1995–2025) and
serves a decision as the page range its entry occupies. Each page opens with the
running head and closes with the printed page number. The first page holds the
end of the entry before, and the last page holds the start of the entry after.
The scraper does not slice at all. It stores the whole range. Checked on 5 PDFs
(decrees 199, 209, 212, 961, 1195; 2010–2023 volumes).

Two aggravating source defects:

- **DecWork's page range is sometimes off by one entry.** The own entry then
  starts or ends in another decree's PDF. Example: BZ 2011 101's PDF holds pp.
  187–188, which are the end of its own entry and the start of 1.5; pp. 185–186
  are in a neighbour's PDF.
- **DecWork metadata is sometimes wrong.** Z1 2023 6 has decree_date 2023-01-07,
  but the yearbook prints 7. November 2023. AK 2021 16 has 2022-09-14 (the
  confirmation date), but the yearbook prints 23. Mai 2022. A 2015 15 is printed
  "A 2016 15".

Publications from 2026 on are born digital (no page numbers, one ruling or one
extract per PDF) and are not affected.

## Counts (HF mirror `voilaj/swiss-caselaw` @ 475c8cce)

All 1,354 GVP rows (`source_url` on bgs.zg.ch / decwork.zg.ch) under seven
court codes:

| class | all | zg_obergericht |
|---|---:|---:|
| foreign head and tail | 337 | 101 |
| foreign tail only | 260 | 66 |
| foreign head only | 254 | 74 |
| foreign tail, own start in another PDF | 39 | 15 |
| foreign head, own end not cut | 13 | 6 |
| **rows with foreign text** | **903** | **262** |
| own entry alone (clean) | 250 | 73 |
| no regeste (95 Datenschutzstelle notes) | 98 | 0 |
| regeste not locatable (no unique anchor) | 35 | 11 |
| `(cid:N)` glyph garbage (2006/2007 volumes) | 54 | 16 |
| born digital (2026) | 14 | 1 |
| total | 1,354 | 363 |

Rows with foreign text, by court: verwaltungsgericht 297, obergericht 262,
regierungsrat 208, kantonsgericht 102, strafgericht 18, anwaltsaufsicht 16.

The parent's 130/363 "mid-sentence" figure counted visible bleed at the start.
By entry boundaries, 181 obergericht rows carry a foreign head (101 + 74 + 6)
and 182 carry a foreign tail (101 + 66 + 15).

## Fix (proposed)

`scrapers/cantonal/zg_gvp.py`, new section "Yearbook entry boundaries":

- `own_gvp_entry(text, regeste, date, docket)` finds the start and end of the
  decision's own entry.
  - **Start:** the court-authored regeste (DecWork `guidance_summary`, printed
    under the entry heading), located once in the text and widened upward over
    the heading lines (`1.6 Art. 147 ZPO`, `Regeste:`).
  - **End:** the signature (deciding body plus decision date, or, where
    DecWork's date is wrong, the printed docket), plus its trailer lines
    (`Das Urteil ist rechtskräftig.`, appeal notes, `Verfahrensnummer am
    Bundesgericht: ...`).
  - **When a side is cut:** only when what lies beyond it is demonstrably
    another entry. A head is cut only if it closes with a signature. A tail is
    cut only if it opens like an entry (a heading, `Regeste:`, a regeste line,
    or regeste lines followed by `Aus den Erwägungen`).
  - **Status:** "complete" only when no foreign text is left on either side.
  - **Text:** never rewritten, only sliced.
- `fetch_decision` applies it to every new PDF.
- `gvp_pages`, `assemble_pages` and `entry_from_volume` rebuild a volume from
  all GVP rows of a publication year. Each printed page is used once, and pages
  that two PDFs disagree on are dropped. They cut an entry whose own PDF holds
  only part of it. No gap is allowed inside the entry, and the cut must be
  complete.

`scripts/repair_zg_gvp_entries.py` repairs the shard. It follows the
`repair_ag_collection_entries.py` pattern (2026-11-30 AG yearbook bleed):

- It writes and checks a temp file, then makes a hard-link backup
  `<shard>.bak-zggvp-<UTC date>` and replaces the shard atomically.
- Each changed row gets a `text_trim` stamp. A slice keeps `head` and `tail`
  verbatim (head + full_text + tail == old text, byte for byte). A volume
  recovery keeps the whole `original` text.
- `cited_decisions` is re-extracted from the kept text. Dedup keys are
  untouched.
- It is idempotent.

Tests: `tests/test_zg_gvp_entries_2026_12_20.py` (offline, 23 tests). They use
fixtures in old and new layouts and cover:

- the wrong DecWork date, signatures and appeal notes that wrap onto the next
  line or over a page break, a heading that wraps inside a parenthesis, and a
  reference that closes the regeste;
- born-digital rulings and glyph text, which are left alone;
- volume recovery, including a page gap and a page two PDFs disagree on;
- the scraper path and the repair script's dry run, apply, idempotency and
  reversal.

`make test` and `make verify-offline` pass on the committed code.

## Repair rehearsal

The rehearsal ran on a pseudo-shard built from the HF rows (1,354 GVP rows plus
20 non-GVP rows from the same courts). HF text is dehyphenated by the build,
while the real shard holds raw extractor text, so expect slightly different
numbers on the VPS.

| reason | all | zg_obergericht |
|---|---:|---:|
| sliced (both sides clean) | 851 | 241 |
| sliced, head only (end not cut) | 12 | 5 |
| sliced, tail only (start in another PDF, not recoverable) | 27 | 4 |
| recovered from the volume | 16 | 15 |
| **rows changed** | **906** | **265** |
| own entry only, unchanged | 250 | 73 |
| unchanged (no safe cut) | 144 | 9 |
| cid glyphs, unchanged | 54 | 16 |

The apply ran on a copy:

- backup written;
- 906/906 changed rows reverse byte for byte;
- second run changes 0 rows;
- non-GVP rows untouched;
- 1,578,479 characters of foreign text removed.

`report.jsonl` in this folder lists every row with its reason and its lengths
before and after. It holds IDs and lengths only, no text.

Named rows:

| row | result |
|---|---|
| S 2023 6-8 | sliced 29,009 → 27,671; starts "2. Jugendstrafrecht", ends with its own signature and "Das Urteil ist rechtskräftig." |
| Z1 2023 6 | sliced 29,920 → 29,866; the PDF holds the whole entry, and only the 2-line trailer of Z2 2022 37 goes (found via the printed docket, since DecWork's date is wrong) |
| S 2016 57 | sliced 10,325 → 7,956 |
| JZ 2010 117 | sliced 5,249 → 4,706 |
| BZ 2011 101 | recovered from the volume, 4,648 → 2,360 (own start on pp. 185–186 in another PDF) |
| BZ 2011 98 | recovered from the volume, 10,313 → 10,272 (pp. 188–191 including its appeal note) |

About 100 cut boundaries were inspected by hand (random and targeted). Every
cut checked after the final round is correct. The last round fixed six wrong
cuts found this way:

| row | wrong cut | fix |
|---|---|---|
| BZ 2011 98 | ran on into entries 1.7 and 1.8 | dated appeal note recognised as a trailer; "complete" status made strict |
| EO 2002 20 | wrapped appeal note "von Art. / 9 BV." cut off | line ending in an abbreviation continues |
| S 2014 30_31 | wrapped date "am / 6. November 2017" cut off | line starting with a date is no heading |
| BK 2004 15 | signature wrapped after "i.S." cut off | signature line ending in "i.S." continues |
| RR 1998 030 | regeste ending "(RRB i.S. X. AG vom 20. Oktober 1998)" taken as the signature | a date match quoted in the regeste is no signature |

The fixes also made several foreign tails visible that the old status had
hidden. Those are now cut, among them A 2017 42, V 2010 19,24 and RR 2011 003.

## VPS dry run (2026-12-21)

The dry run read `/opt/caselaw/repo/output/decisions/zg_gvp.jsonl` (1,364 rows,
all GVP), using the committed code copied to `/tmp/zggvp-783399d4` on the VPS.
The VPS checkout was not touched. The shard's sha256 was the same before and
after, and no backup was made.

| reason | all | zg_obergericht |
|---|---:|---:|
| sliced (both sides clean) | 853 | 244 |
| sliced, head only | 16 | 5 |
| sliced, tail only | 29 | 5 |
| recovered from the volume | 17 | 15 |
| **rows changed** | **915** | **269** |
| own entry only, unchanged | 252 | 74 |
| unchanged (no safe cut) | 143 | 6 |
| cid glyphs, unchanged | 54 | 16 |

How it compares with the rehearsal:

- The shard has 10 rows that the HF snapshot lacks (A 2018 25, A 2019 20,
  A 2021 22, A 2022 6, A 2023 1, A 2023 4, A 2023 16, A 2024 21, S 2022 38,
  Z2 2024 37).
- 18 rows get a different result, because the shard holds raw extractor text
  and the build joins hyphenated words afterwards. Where the shard cuts less,
  the result is only more conservative. Where it cuts more, every boundary was
  checked by hand and is correct.
- The named rows come out as in the rehearsal: S 2023 6-8 29,229 → 27,884,
  Z1 2023 6 30,182 → 30,127, BZ 2011 101 4,679 → 2,386, BZ 2011 98
  10,408 → 10,354.

`report-vps-2026-12-21.jsonl` lists every row (IDs and lengths only).

The raw text showed four more wrong boundaries, each fixed with a test:

| row | wrong cut | fix |
|---|---|---|
| Z2 2022 37 | docket "(Z2" / page break / "2022 37)" closing on the next page cut off | open parenthesis in the signature runs on |
| A 2021 22 | wrapped heading "(… Dritt-" / "parteien …)" lost | a line closing the heading's parenthesis belongs to the heading |
| AK 2021 16 | appeal note "… Obergerichts BZ" / page break / "2022 69 vom …" cut off | a signature ending in a word runs on; a line opening with a year is no heading |
| S 2004 151 | "2005 ab." of the appeal note cut off | same |

After these fixes, two random samples of 20 and 25 VPS boundaries were all
correct.

## To apply (needs Jonas's OK)

1. Push the commit to main and deploy it to the VPS (`git merge --ff-only`),
   so new GVP PDFs are cut by the scraper.
2. On the VPS, after the 01:00 UTC scrape and before the 03:30 build, run the
   dry run again:
   `python3 scripts/repair_zg_gvp_entries.py output/decisions/zg_gvp.jsonl --examples 5 --report /tmp/zg_gvp_repair.jsonl`
3. Check the counts against the VPS table above (915 rows), then run the same
   command with `--apply`.
4. After the next build, spot-check S 2023 6-8, Z1 2023 6 and BZ 2011 101.

Build dedup merges GVP rows with Tribuna rows on canonical_key, and the row with
more text wins. After trimming, a Tribuna full decision may win where both
exist. That is intended.

## Not fixed here (follow-ups)

- **54 `(cid:N)` rows** (2006/2007 volumes): the text is glyph IDs, not words.
  A font-map decode or OCR is a separate job.
- **95 Datenschutzstelle notes** bleed too, but have no regeste and no dated
  signature to cut by.
- **35 rows** whose regeste is printed twice or reworded give no unique anchor.
- **DecWork metadata errors** (dates, dockets, page ranges): report to the
  Obergericht/Staatskanzlei Zug? Not needed for the fix.
