# OCR audit of BGE volumes 1–79: method

Script: `scripts/bge_historical_ocr_audit.py` (`sample`, `score`, `tesscheck`, `corrections`).
Seed 20261202, input the served text (HuggingFace mirror of 1 Dec 2026, court `bge`,
volumes 1–79: 14,966 rulings).

## What is measured

The text we serve for a historical BGE against the page as printed. 14,621 rulings come from
DFR's scans on www.fallrecht.ch: almost all from the scan's OCR layer (Adobe Paper Capture,
2010), cut to the ruling's own pages, and about 160 image-only ones from our own Tesseract
run (Fraktur model). 345 come from DFR's HTML transcriptions. The sample records which of the
three each excerpt comes from (151 text layer, 4 HTML, 3 Tesseract).

## Sample

* Stratified by volume: 2 excerpts from every one of the 79 volumes (158 excerpts).
* Within a volume, a ruling is drawn with probability proportional to its length, then a
  random position in it, so every word of a volume is equally likely to be audited.
* An excerpt is whole printed lines, at least ~150 of our words, located on the scan
  through the PDF's word boxes (our text aligned to the text layer word by word); the
  lines are cut out of the page image at 252 dpi as `crop_N.png`.
* 158 excerpts, 24,330 words of our text: 12.4 times the words of BGEx's check
  (14 excerpts, 1,960 words).

## Ground truth

Each excerpt was proofread against the crop, word by word and letter by letter, from our
text as a starting point, following written rules (`PROOFREADING.md`, reproduced below):
historical spelling kept, letter-spaced words written closed up, line-end hyphens kept as
printed.

**Proofreader recall was measured, not assumed.** In 74 of the 158 excerpts (chosen at
random, 47 %) one extra OCR-like error was planted in the text shown to the proofreader
(e→c, n→u, rn→m, l→I, ü→u and similar, in a word of five or more letters, never in the
first or last line). The proofreader did not know. The share of planted errors corrected
estimates the share of real errors the proofreading catches. All 74 were caught (one-sided
95 % lower bound on recall: 96 %), so the measured rate needs no correction for misses.
Our own text (without the plant) is what is scored.

As a second, independent check, Tesseract read every crop (`tesscheck`). Where Tesseract
agrees with our text against the proofreader (51 words), the proofreader may have changed a
correct word. Those that were not plainly an accent or a long s Tesseract also misses were
checked on the scan; one over-correction was found and reversed in the transcription.

## Metrics

* **Word error rate (WER)**: words are whitespace-delimited, with leading and trailing
  punctuation stripped; Levenshtein alignment of our words to the printed words;
  WER = (substitutions + insertions + deletions) / printed words. A word hyphenated across
  a line is joined on both sides first, so differences of line breaking are not errors;
  Fraktur's double hyphen, which the text layer renders "=", counts as a hyphen.
* **WER ignoring word order**: the multiset difference of the two word lists. It separates
  misreads from reading-order faults (lines of the two pages of a spread interleaved); an
  excerpt is flagged as a reading-order fault when its ordered errors exceed twice the
  unordered ones plus 10.
* **WER, case- and accent-folded**: a substitution that differs only in case or accents
  (Arret / Arrêt) is not counted: the rate that matters for search.
* **Character error rate (CER)**: Levenshtein distance over the whole excerpt (quotes and
  dashes unified, whitespace collapsed) / printed characters. Includes punctuation.
* **Confidence intervals**: stratified cluster bootstrap (excerpts resampled within each
  volume, 10,000 replicates), 95 % percentile interval. Errors cluster by scan quality,
  so the excerpt, not the word, is the unit of resampling.
* **Volume-weighted WER**: each volume's rate weighted by its share of the words of
  volumes 1–79, the estimate for the corpus as a whole.
