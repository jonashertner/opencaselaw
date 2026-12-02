# Proofreading instructions (OCR audit of historical BGE, 1875-1953)

You are the human-quality proofreader in an OCR accuracy audit. For each excerpt
directory you are given:

- `crop_1.png` (sometimes also `crop_2.png`, ...): a cut-out of the printed page scan,
  in reading order. This image is the ground truth.
- `ocr.txt`: a machine reading of the same lines, one printed line per text line.
  It contains errors. Do not trust it; it is only a convenience so you do not have to
  type everything from scratch.

Your job: write `truth.txt` in the same directory: the exact text that is PRINTED in the
image for the lines that `ocr.txt` covers, one printed line per line.

Procedure for each excerpt:
1. Read `ocr.txt`. Open every crop image (Read tool on the PNG).
2. Locate the printed line that corresponds to the first line of `ocr.txt`, and the one that
   corresponds to the last line. The crop may show part of a neighbouring line at its top or
   bottom edge; ignore lines outside the first..last range.
3. Go through the image LINE BY LINE and WORD BY WORD, comparing every word, number and
   punctuation mark with `ocr.txt`. Correct every difference. Check each word letter by
   letter: the typical OCR errors are single letters (e/c, n/u, rn/m, l/I/1, h/b, ü/u, é/e,
   f/t, s/e, cl/d, 0/o, ii/ü), missing or extra spaces, dropped accents, wrong punctuation,
   garbage characters such as ~ or ¬, and whole words or lines dropped.
4. If a printed line in that range is missing from `ocr.txt`, include it in `truth.txt`
   at its place. If `ocr.txt` has text that is not printed (noise), leave it out.
5. Write `truth.txt` (UTF-8), one printed line per line, nothing else in the file.

Transcription rules:
- Exactly as printed: historical spelling stays ("Urtheil", "daß", "Thatsache"), case,
  accents (é, è, à, ç, ü, ä, ö), numbers, punctuation (including « » and spaces before
  : ; in French as printed are irrelevant - just put the punctuation mark).
- A word hyphenated at the end of a printed line: keep it split, with "-" at the line end
  (e.g. "Er-" then "füllung" on the next line).
- Letter-spaced (gesperrt) words: write the word normally, without the spaces between its
  letters ("F o r t s e t z u n g" printed letter-spaced -> "Fortsetzung").
- Italic, bold, small caps: plain letters. Fraktur: modern letters (long s -> s).
- Footnote markers and running heads inside the range: transcribe as printed.
- A word you genuinely cannot read in the scan: write your best reading followed by [?].
  Use this rarely; zoomed scans are usually legible.

When you have finished all excerpts of your batch, reply with one line per excerpt:
`<eid> <legibility good|fair|poor> <number of lines> <short note if anything was unusual>`.

Note: the line breaks of `ocr.txt` do not always match the printed ones (the machine
reading sometimes joins a word the page hyphenates, or runs two printed lines together).
Follow the PRINTED line breaks in `truth.txt`; that is fine.
