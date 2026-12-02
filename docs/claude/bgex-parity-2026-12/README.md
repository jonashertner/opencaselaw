# WS5: Federal Supreme Court, historical BGE OCR, arbitral tribunals, bodies (2 Dec 2026)

Part of the BGEx parity programme. BGEx figures are from bgex.ch/info/quellen and
bgex.ch/info as of 2 Dec 2026. Our figures are from the served corpus (HuggingFace mirror
`voilaj/swiss-caselaw` of 1 Dec 2026), set against the publishers' own listings fetched on
2 Dec 2026. Every number below is in `ws5_counts.json` and reproducible with the scripts
named in the last section.

## Scoreboard

| | BGEx | Us | Lead |
|---|---:|---:|---:|
| **Federal Supreme Court, BGEx's arithmetic** (BGE + every judgment since 2000) | 214,556 | **215,916** | **+1,360** |
| **Federal Supreme Court, net of BGE overlap** | 206,497 | **209,112** | **+2,615** |
| BGE vol. 1–152 | 34,449 | 35,882 | +1,433 |
| of which vol. 1–79 (1875–1953, DFR) | 13,533 | 14,966 | +1,433 |
| of which vol. 80–152 | 20,916 | 20,916 | 0 |
| BGer judgments since 2000 (one per docket and date) | 180,107 | 180,034 | −73 |
| Swiss courts and authorities (Federal Supreme Court excluded) | 141 | **163** (floor), 187 (best estimate) | +22 |
| OCR check of BGE 1–79 | 14 excerpts, 1,960 words | **158 excerpts, 23,726 words**, published with CI | 12× |

BGEx's total is exactly 34,449 + 180,107 = 214,556: the 8,059 BGE it calls deduplicated are
not subtracted from it. We count both ways; we lead both ways. The lead comes entirely from
the historical volumes. Modern BGE is level, and BGer is level with the court's own count.

## 1. BGE, volume by volume

Reference: the publishers' own listings, `bge_toc.json` (`scripts/bge_toc_census.py`):
the Federal Supreme Court's CLIR collection for volumes 80–152 (365 volume parts; part V
exists from volume 96, 1970, so 80 V–95 V are empty), and the DFR index for volumes 1–79.

| | Listed | Held | Missing |
|---|---:|---:|---:|
| Vol. 80–152 (CLIR) | 20,916 | 20,916 | 0 |
| Vol. 1–79 (DFR) | 14,969 | 14,966 | 3 |
| **Total** | **35,885** | **35,882** | **3** |

The three missing are BGE 52 I 1, 52 I 8 and 52 I 230. DFR's files for them are scans of
volume 65 (1939) at the same page numbers; they are withheld on purpose
(`runbooks/historical_bge_source_errors_2026-10-07.md`, class A). Nothing a publisher lists
correctly is missing. No held ruling is absent from the listings.

BGEx states 13,533 rulings for volumes 1–79 from the same DFR source; DFR lists 14,969.

### Rulings DFR cannot list (`bge_historical_holes.json`, `scripts/bge_historical_holes.py`)

DFR's index is page-coded (`c1040437` = BGE 40 I 437): one code per page. The printed volumes
number their rulings. Reading each held ruling's printed serial number and checking the
neighbours' scans for the missing numbers:

* 40 gaps in the serial numbering (95 numbers) between held rulings; 4,242 held rulings have a
  header too garbled to read the serial.
* **16 printed rulings confirmed** as headers in a neighbour's scan. 13 of them start on a page
  that already holds the start of another ruling: two rulings beginning on the same page
  (e.g. BGE 40 III 437, No 81 and No 82). DFR's index cannot express that, so neither DFR nor
  BGEx nor we have them as rulings of their own; their text sits inside the neighbour's scan.
* The other 79 numbers are unconfirmed (garbled serials, or numbering the volume skips).

Adding the 16 needs an id rule for a second ruling on one page: a decision for Jonas
(`ws5_deploy_note.md`, item 4).

## 2. BGer judgments since 2000

Reference: the court's own AZA search, "N Urteile gefunden", per month 2000-01 to 2026-12
(`bger_aza_census.json`, `scripts/bger_aza_census.py`, 323 requests on 2 Dec 2026).

| | Judgments |
|---|---:|
| AZA lists, 2000–today | **180,095** |
| We hold (one per normalised docket and date) | **180,034** (99.97 %) |
| BGEx states | 180,107 |

* Our 194,987 `bger` rows fold to 180,038 judgments: 14,949 rows are second ids of the same
  judgment, almost all the pre-2007 EVG rulings stored as "B 100/00" and "B_100/2000"
  (memory `corpus-identity-duplication`). 4 judgments are dated 1996–1999: there is no
  "1996–1999 extra"; the AZA collection starts in 2000.
* Per month we are short 116 and over 55 (net −61). 28 of the shortfall are October and
  November 2026, judgments the AZA added after the 1 Dec export. The rest, about 88, are
  spread over 2000–2025 in ones and twos (2001 −7, 2002 −5, 2007 −12, 2014 −4 …); some are
  date disagreements rather than missing judgments.
* Why the November reconcile did not find them: `scripts/build_bger_held_index.py` and
  `BgerScraper._norm_docket` key "B 100/00" and "B_100/2000" apart, so in 2000–2006 the EVG
  twins count twice and a window looks complete while a judgment is missing. Fix proposed
  (deploy note, item 5).
* Overlap with BGE: 6,804 judgments since 2000 are published as BGE (6,273 matched by the
  docket in the Urteilskopf, vol. 128–; 536 by text, vol. 126–127, which print no docket);
  28 BGE dated 2000 or later could not be matched to a held judgment (25 of them vol. 126,
  where only the text match works). BGEx says 8,059 for "1996–"; the AZA
  set holds no judgments before 2000 to match the 1996–1999 BGE against.

## 3. OCR accuracy of BGE volumes 1–79

Method: `ws5_ocr_audit_method.md`. Data: `ocr_audit_excerpts.jsonl` (every excerpt, our text
and the printed text, scan URL and pages), `ocr_audit_results.json`, `ocr_audit_errors.tsv`.

**158 excerpts, 2 from each of the 79 volumes, 23,726 printed words.**

| Measure | Value | 95 % CI |
|---|---:|---|
| Word error rate | **9.6 %** | 8.0–11.2 % |
| Word error rate, volume-weighted (corpus estimate) | 9.4 % | 8.0–10.8 % |
| Word error rate ignoring word order | 8.8 % | 7.5–10.2 % |
| Word error rate ignoring case and accents (what search sees) | 6.1 % | |
| Character error rate | **2.8 %** | 2.1–3.5 % |
| Excerpts without a single error | 32 of 158 | |
| Median excerpt | 3.3 % of words wrong | |

| By language | Excerpts | Words | WER | WER, case/accents ignored | CER |
|---|---:|---:|---:|---:|---:|
| German | 124 | 18,591 | 5.7 % | 4.2 % | 1.9 % |
| French | 29 | 4,388 | 23.1 % | 11.5 % | 6.4 % |
| Italian | 5 | 747 | 27.0 % | 22.6 % | 6.2 % |

| By period | Excerpts | WER | CER |
|---|---:|---:|---:|
| 1875–1899 | 50 | 8.4 % | 3.3 % |
| 1900–1929 | 60 | 8.6 % | 2.2 % |
| 1930–1953 | 48 | 12.0 % | 3.0 % |

What the errors are (2,275): misread letters or digits 1,147; **accents dropped 788**
(mostly French: "arret", "federal", "debiteur"); extra words (noise, split words) 177;
missing words 129; case 28. One excerpt (BGE 4 I 122) has its lines interleaved across the
two pages of a spread. One (BGE 11 I 476) is a Fraktur page read by an Antiqua OCR, 92 % of
words wrong ("bie unb" for "die und"); a word-pattern scan puts **about 588 rulings of
volumes 1–39** (4 % of the historical collection) in that state.

**How far the proofreading can be trusted.** In 74 excerpts one OCR-like error was planted
in the text the proofreader saw, without telling them. **All 74 were corrected** (recall
100 %; one-sided 95 % lower bound 96 %). An independent Tesseract read of every crop
confirmed 1,864 of the proofreaders' corrections. In the 51 places where Tesseract sided with
our text, the scans were checked for the ambiguous ones: one proofreader over-correction
was found and reversed (a capital "d'État" where the page prints "d'Etat"); the rest were
accents and long-s forms Tesseract also misses.

**A fresh OCR is not uniformly better.** Plain Tesseract (deu+fra+ita) on the same crops:
German 21 % WER (ours 4.9 %), French 10 % (ours 23 %), Italian 9 % (ours 27 %),
order-insensitive, crop-edge noise included. The fix that pays is targeted: re-OCR the
French and Italian rulings with an accent-aware model, and the ~588 garbled Fraktur rulings
with the Fraktur model the scraper already uses for image-only scans.

**Corrections.** `bge_ocr_corrections.jsonl` holds the 126 audited excerpts with errors
(ours and printed). `scripts/apply_bge_ocr_corrections.py` writes them into the
`bge_historical` shard: dry run by default, undo file, temp file + `os.replace`. All 126
were located in the served text exactly once, and only their span changes. Rehearsed on a
byte-exact copy of the production shard, undo included. Not applied: shard edits are Jonas's
call (`runbooks/bge_ocr_corrections_2026-12.md`, review sheet `ocr_corrections_review.md`).

## 4. Arbitral tribunals

`ws5_arbitral_census.md`. BGEx names none of its "Schiedsgerichte". Already held:
SIX Swiss Exchange Schiedsgericht, Schweizer Sportgericht (TA-SST), ESchK (419), VD Tribunal
arbitral des assurances (116), NE Tribunal arbitral (9). Of the bodies that publish
themselves, CAS forbids third-party reproduction without consent; WIPO's .ch/.li domain
decisions (Swiss law, self-published, robots-allowed, ~270 since 2010) are the one scraper
candidate. No scraper built: scrapers are pipeline-gated, the plan waits for Jonas.

## 5. Courts and authorities

`ws5_bodies.json`: every court code mapped to the deciding bodies its chamber values
identify (chambers of one court are one body; each Bezirksgericht, Direktion and federal
regulator is one). **Floor 163** (143 cantonal, 20 federal), best estimate 187, against
BGEx's 141, Federal Supreme Court excluded on both sides. Arbitral bodies listed separately.
Seven entries of the first pass were moved out of the floor on review (bodies with no
identifiable row).

## Reproduce

```bash
python scripts/bge_toc_census.py --out docs/claude/bgex-parity-2026-12/bge_toc.json
```

```bash
python scripts/bger_aza_census.py --monthly --out docs/claude/bgex-parity-2026-12/bger_aza_census.json
```

```bash
python scripts/bgex_parity_ws5_counts.py --bge data/bge.parquet --bger data/bger.parquet --toc docs/claude/bgex-parity-2026-12/bge_toc.json --aza docs/claude/bgex-parity-2026-12/bger_aza_census.json --bodies docs/claude/bgex-parity-2026-12/ws5_bodies.json --out docs/claude/bgex-parity-2026-12/ws5_counts.json
```

```bash
python scripts/bge_historical_holes.py --input data/bge.parquet --cache /tmp/dfr_pdf --out docs/claude/bgex-parity-2026-12/bge_historical_holes.json
```

The OCR audit: `scripts/bge_historical_ocr_audit.py sample` (seed 20261202), proofreading
per `ocr_audit_proofreading_rules.md`, then `score`, `tesscheck` and `corrections`.
`data/*.parquet` are the HuggingFace mirror's files; `--db` takes a copy of `decisions.db`
instead (refused while the build runs).

Deploy and decisions: `ws5_deploy_note.md`.
