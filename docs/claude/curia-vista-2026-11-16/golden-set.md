# Amtliches Bulletin page derivation — golden set, 2026-11-16

Snapshot `snapshot-2026-11-16` (parlament.ch OData, 350,775 transcripts,
1999-12-06 → 2026-10-02), DB built with `search_stack/build_curia_vista_db.py`.
Raw results: `golden-set.json` (this folder); full per-page and per-cite
files in `output/curia_vista/golden/` on the Mac.

## Result

**Serve page cites for N and S. Withhold V.**

| Check | N | S |
|---|---|---|
| Printed volume, pages with a verdict | 102 / 102 agree | 69 / 69 agree |
| Printed volume, 4-word shingles on the printed page | 39,875 / 39,900 (99.94 %) | 28,047 / 28,073 (99.91 %) |
| Court cites 1999–2000 (quote located, cite served) | 5 / 8 agree | 5 / 5 agree |
| Court cites 1999–2005 | 26 / 45 agree | 19 / 22 agree |

Every court disagreement that the printed volume could settle (4 of 4) was
the court's error, not the derivation's: the court cited the page where the
speech begins, or a neighbouring page. The literal court-cite agreement
therefore stays below the 99 % bar while the derivation itself is at 100 %
of 171 printed pages. Applying the bar to the derivation (what the
assessment meant) and not to the courts' citation habits is my reading;
Jonas can switch page cites off with `--page-cites ""`.

## Method 1: printed volume (independent ground truth)

The Parlamentsdienste publish, per Geschäft, "Verhandlungen" compilations
(`parlament.ch/centers/documents/de/verhandlungen-<nnnnn>-<yyyy>-d-f.pdf`)
that reprint the scanned pages of the printed Amtliches Bulletin with their
running heads ("Conseil national 234 15 mars 2000"). Seven were available
for Geschäfte debated 1999–2006 (99.020 Heilmittelgesetz, 00.013 Lothar,
99.023 PKB, 98.038 StGB AT, 85.227 ATSG, 01.071 Kartellgesetz, 02.093 RTVG;
fetched politely, 8 s apart, about 30 requests including 404s).
`scripts/curia_vista_printed_check.py` reads council, page and year off the
running head (council lines only; alternate pages take the council from a
neighbour one page away; one OCR misread "2507" between 2556 and 2558 was
corrected from its neighbours), cuts the OCR text into 4-word shingles line
by line, and finds each shingle among the same Geschäft's debates in the DB
(unique occurrences only). A page gets a verdict with ≥ 20 matched shingles
(11 pages fell below; their few matches are generic phrases from debates
filed under another Geschäft).

## The one failure mode found, and the fix

Before the fix: N 58/59. Printed page 1999 N 2559 carries no `[PAGE 2559]`
marker in the transcript, so all 480 shingles of that page derived as
2558. Across the whole corpus, consecutive markers rise by exactly 1 at
95,009 transitions; 314 transitions jump (mostly at session ends, where the
printed volume carries vote lists without transcript text) and 4 go
backwards. Text lying between two markers that are not consecutive pages
is now flagged `page_certain = 0` and served without a cite
(`page_status: "uncertain"`, `page_range: [first, last]`): 6,246 of
2,248,625 passages (0.28 %). After the fix the two affected printed pages
are withheld, and every served page agrees.

## Method 2: court cites (the assessment's yardstick)

`scripts/curia_vista_golden.py` mines AB/BO/BU/"Amtl. Bull." cites from the
full text of BGE, BGer and BVGer (public HuggingFace mirror, nothing read on
the VPS), keeps cites with a verbatim quote (≥ 40 normalised characters,
elisions split out) right before them, locates the quote in the DB and
compares the derived page with the cited one ("f." counts as a range).

- 1999–2000: 138 raw cites with a quote, 88 unique; 73 quotes not found
  (cites before the 1999 Wintersession, which Curia Vista does not cover,
  or quotes of Botschaft/commission text), 2 ambiguous, 13 matched on 11
  pages. **Fewer than the 50 the assessment asked for exist in the federal
  case law for 1999–2000**, hence the printed-volume check.
- 1999–2005: 475 raw, 306 unique, 67 matched on 57 pages; 45 agree.
  Of 22 disagreements, 12 are more than two pages off (the quote nearest to
  the cite belongs to another cite in the same paragraph; e.g. one BGE
  quote attached to four cites) and 10 are one or two pages off.
- The near misses settled against the printed volume:

| Decision | Court cite | Derived | Printed |
|---|---|---|---|
| BGE 143 II 297 | AB 2002 N 1295 | 1293 | 1293 |
| BVGE 2007/43 | AB 2000 N 168 | 169 | 169 (speech starts on 168) |
| BVGer C-669/2008 | AB 2000 N 104 | 105 | 105 |
| BVGer A-3621/2014 | BO 2000 N 174 | 173 | 173 |

  Undetermined (no printed compilation online): 2C_1120/2013 BO 2001 E 605
  (604), 2D_35/2022 AB 2005 N 892 f. (891), 2C_403/2021 AB 2001 N 1747
  (1748), BVGE 2011/54 BO 2003 N 265 (264), E-3822/2019 BO 2005 N 1245
  (1246), A-1703/2016 AB 2005 S 78 (77; compilation page head has no
  readable number).

## Double-check, 2026-11-16 afternoon

- **Printed volume extended to 2007.** Two more compilations (05.025,
  04.061; 6 of 8 later Geschäfte tried returned 404) add 17 pages
  (N 12 from 2007, S 5 from 2005/2007): 17 / 17 agree, shingles 99.83 % /
  99.97 %. Total: **188 / 188 printed pages, 1999–2007**.
- **Court cites 2006–2026** (same script, `golden_2006_2026.json` on the
  Mac): 599 unique cites with a quote, 121 matched, 87 agree (72 %), the
  same profile as 1999–2005. Of 34 disagreements, 14 are more than two
  pages off (mining artefacts) and 20 are one or two pages off, in both
  directions (14 court higher, 6 court lower).
- **Two of those settled against print, both court errors:** BGE 138 II 191
  cites BO 2007 CN 1118, the quote is printed on 1116 (derived 1116);
  BVGE 2014/3 cites AB 2007 S 754, printed on 752 (derived 752). With the
  four earlier ones: **6 of 6 settled court disagreements are the court's
  error**.
- **What is not covered:** no printed compilation after 2007 was found, so
  pages from 2008 on rest on the structural guard (every jump between
  consecutive markers other than +1 withholds the text in between) and on
  the court sample, not on print.

## Why V is withheld

No federal court cites a V page from these years, and no compilation for a
joint-sitting Geschäft was online (99.209, 00.209, 02.210, 03.200, 03.207:
404). The V transcripts carry markers whose numbers interleave with the
Nationalrat's (V 2000: 470 → 860 → 1216 → 1620): the joint sittings are
printed inside the council volumes, so the right cite form ("AB 2000 V 470"
or a Nationalrat page) cannot be settled from this data. V text is served;
its `citation_string_*` is null.
