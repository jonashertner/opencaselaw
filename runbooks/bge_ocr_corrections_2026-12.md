# Runbook: write the 126 proofread BGE excerpts into the bge_historical shard (2026-12)

## Why

The WS5 OCR audit (`docs/claude/bgex-parity-2026-12/README.md` §3) proofread 158 excerpts of
the historical BGE (volumes 1–79) against the DFR scans. 126 of them hold at least one error
(2,275 words in all). This writes the printed text of those 126 passages into the shard, so
the next full build serves them. Review sheet: `docs/claude/bgex-parity-2026-12/ocr_corrections_review.md`.

It corrects the audited passages only (about 150 words each). The collection-wide error rate
(9.6 % of words) needs a re-OCR, which is a separate decision.

## What it touches

`output/decisions/bge_historical.jsonl` only: 126 rows, one passage each, plus an
`ocr_correction` stamp per row (audit id, excerpt id, offsets, SHA-256 of the replaced text,
scan URL). The shard already carries stamps of this kind (`text_segment`, `date_restore`).
Written through a temp file (`.bge_historical.jsonl.*.tmp`) and `os.replace`, keeping the
file's mode and owner. The replaced texts go to `bge_historical.jsonl.ocrfix-<UTC date>.undo`
beside the shard; neither file ends in `.jsonl`, so the build ingests neither.

## Rehearsal (done 2 Dec 2026, on a copy)

On a byte-exact copy of the production shard (SHA-256
`852d92c0ff6e909986162ac82cb26f7d75e70ffa5b214d4f6b6f7f8d0f7b4be9`, mtime 2 Dec 01:01 UTC):

* dry run: `fixed 126`, copy unchanged;
* apply: `fixed 126`; 14,840 other rows byte-identical; in each of the 126 the text before and
  after the passage unchanged and the passage equal to the printed text; the replaced passage
  is the served excerpt (≤ 5 % word difference, the build's dehyphenation);
* second run: `already 126`, nothing written;
* `--restore` from the undo file: the original file back, same SHA-256.

## Steps (Jonas; the VPS)

### 0. Code on the VPS

The script and the corrections file are on branch `claude/cranky-vaughan-7bf61d`. Merge it to
main and push, then on the VPS (memory `mcp-deploy-path`):

```bash
cd /opt/caselaw/repo && git fetch && git merge --ff-only origin/main
```

### 1. Window

The shard is the build's input, and the 01:00 UTC scrape may append to it. Run between the end
of the publish build (~18:00–23:40 UTC) and 00:45 UTC.

```bash
systemctl is-active opencaselaw-publish.service opencaselaw-publish-incremental.service opencaselaw-scrape.service; pgrep -af "bge_historical" || echo "no writer"
```

**All three must print `inactive`, then `no writer`.**

### 2. Record the starting state

```bash
cd /opt/caselaw/repo && sha256sum output/decisions/bge_historical.jsonl && wc -l output/decisions/bge_historical.jsonl
```

`852d92c0…` and 14,966 lines if the shard has not changed since 2 Dec. A different hash is
fine (new rows appended); step 3 decides.

### 3. Dry run

```bash
cd /opt/caselaw/repo && python3 scripts/apply_bge_ocr_corrections.py output/decisions/bge_historical.jsonl --corrections docs/claude/bgex-parity-2026-12/bge_ocr_corrections.jsonl | cut -f2 | sort | uniq -c
```

**Expect** the last line `DRY RUN: {'rows': …, 'fixed': 126, 'ids_not_in_shard': 0}` and
`126 fixed`. **Stop** if any row says `not_located` or `ids_not_in_shard` is not 0.

### 4. Apply

```bash
cd /opt/caselaw/repo && python3 scripts/apply_bge_ocr_corrections.py output/decisions/bge_historical.jsonl --corrections docs/claude/bgex-parity-2026-12/bge_ocr_corrections.jsonl --apply > /tmp/ocrfix_apply.tsv
```

### 5. Verify

```bash
cd /opt/caselaw/repo && python3 scripts/apply_bge_ocr_corrections.py output/decisions/bge_historical.jsonl --corrections docs/claude/bgex-parity-2026-12/bge_ocr_corrections.jsonl | cut -f2 | sort | uniq -c && wc -l output/decisions/bge_historical.jsonl && grep -c '"ocr_correction"' output/decisions/bge_historical.jsonl && ls -la output/decisions/bge_historical.jsonl*
```

**Expect** `126 already`, the same line count as step 2, `126`, the shard with its old owner
and mode (`-rw------- root root`), and one `.ocrfix-<date>.undo` (about 2.4 MB). No `.tmp`
file left.

### 6. After the next full build

The build serves the corrected passages. Spot check two rulings:

```bash
curl -s "https://mcp.opencaselaw.ch/api/decisions/bge_73_III_165" | grep -o "BGE 54 III 41" | head -1
```

```bash
curl -s "https://mcp.opencaselaw.ch/api/decisions/bge_40_III_22" | grep -o "Kurz vor dem 13. Mai 1913" | head -1
```

Each prints its phrase once. (Before the edit the first reads "54 TII 41", the second "de:rn".)
If the API path differs, check the same phrases through `get_decision`.

### Undo

Before the next build, or after it followed by another build:

```bash
cd /opt/caselaw/repo && python3 scripts/apply_bge_ocr_corrections.py output/decisions/bge_historical.jsonl --restore output/decisions/bge_historical.jsonl.ocrfix-$(date -u +%Y%m%d).undo --apply
```

Use the undo file's actual date. The restore puts back the old texts and drops the stamps;
rehearsed to give back the original file byte for byte. Keep the undo file until the next
build has been checked, then it can be deleted.

## Applied 2 Dec 2026, 22:30 UTC

Window: publish, publish-incremental and scrape inactive, no writer (22:30
UTC, after the incremental ended). Start: SHA-256 `852d92c0…` and 14,966
lines, exactly the rehearsal copy. Dry run `fixed 126`, `ids_not_in_shard`
0; apply `fixed 126`; re-run `126 already`; 14,966 lines, 126
`ocr_correction` stamps, `-rw------- root root` kept, undo file
`bge_historical.jsonl.ocrfix-20261202.undo` (2.35 MB), no `.tmp`. Step 6
(spot checks) after the 3 Dec build.
