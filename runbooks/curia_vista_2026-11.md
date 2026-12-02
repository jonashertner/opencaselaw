# Amtliches Bulletin (Curia Vista) — deploy runbook, 2026-11

> **2026-12-02 (WS1, branch `claude/ws1-parliament`):** rebased onto main
> (5742ec50), tests 39/39, printed check re-run on a fresh build: 188/188
> pages (N 114, S 74). The branch now also carries the Geschäft spine,
> per-sitting joint-sitting pages and the 1891–1999 Bundesarchiv layer;
> read `runbooks/ab_historical_2026-12.md` with this one. The DB built in
> step 2 must come from this branch (it is ~2.3 GB with the Geschäft texts,
> not 1.16 GB; the weekly rebuild needs ~2 × that free for `.tmp` and
> `.stage`). Tool count after deploy: +3 (`search_debates`, `get_debate`,
> `get_business`).

Branch `claude/curia-vista`. Brings the Federal Assembly's verbatim debate
transcripts (Amtliches Bulletin, Wintersession 1999 →) into OpenCaseLaw as
their own sidecar `output/curia_vista.db`, served by `search_debates` /
`get_debate`, `GET /api/debates`, `GET /api/debates/{id}`, and linked from
`get_materialien` (`parliamentary_debates` on each Botschaft row).

**Licence.** Not CC0. All rights stay with the Parlamentsdienste der
Bundesversammlung; reuse needs language-specific attribution, unaltered
text and a visible download date (`search_stack.curia_vista.attribution`).
The DB is never read by `publish.py`, the Parquet export, the HuggingFace
upload or any pack (`tests/test_curia_vista.py::test_curia_vista_never_reaches_exports`;
the builder refuses an output path under `dataset/`). Draft letter to the
Parlamentsdienste: `docs/claude/curia-vista-2026-11-16/letter-parlamentsdienste.md`, kept out of git
(not sent).

**Page cites.** "AB yyyy N page" strings are served only for the councils
listed in `meta.page_cites_councils` (built with `N,S`; V withheld — see
`runbooks/ab_historical_2026-12.md` §4 for the per-sitting fix and the
evidence to switch V on), and never
for the 0.28 % of passages whose text lies between two non-consecutive
`[PAGE n]` markers (`page_certain = 0`, a missing marker). Evidence:
`docs/claude/curia-vista-2026-11-16/golden-set.md`. To serve no page cites at
all, rebuild with `--page-cites ""` (or write an empty
`/mnt/HC_Volume_104655575/curia_vista/page_cites_councils` before the weekly run).

## What is NOT behind the pipeline gate (this branch)

| File | What |
|---|---|
| `scripts/curia_vista_snapshot.py` | Full OData snapshot and `--delta-from` (Modified-filtered, merged by key, hash-checked, deletions reconciled). 1 request/s, identifying UA. |
| `search_stack/curia_vista.py` | Parsing, page derivation, `ab_citation` (the only place an AB/BO/BU string is built), read helpers. |
| `search_stack/build_curia_vista_db.py` | Snapshot → `curia_vista.db` (`.tmp` → `os.replace`, staging file deleted, `quick_check`). |
| `scripts/curia_vista_golden.py` | Golden set from BGE/BGer full text (HF mirror). |
| `mcp_server.py` | `CURIA_VISTA_DB_PATH` (`SWISS_CASELAW_CURIA_VISTA_DB`), tools listed only when the file exists, R1/R2 lines, REST routes, `get_materialien` link. |
| `tests/test_curia_vista.py` | Offline fixture tests. |

Nothing here touches `publish.py`, `decisions.db`, `materialien.db` or
`state/`; the weekly unit below runs on its own, outside the build. With no `curia_vista.db` on the host the server behaves
exactly as before (tools not listed, `get_materialien` unchanged).

## Weekly unit (approved by Jonas 2026-11-16)

`systemd/opencaselaw-curia-vista.service` + `.timer`: a oneshot every Sunday
01:00 UTC (± 15 min), clear of the 03:30 build. It fetches the delta since
the snapshot `current` points to, rebuilds `curia_vista.db`, moves
`current`, and keeps the three newest snapshots (never the one just made).
Everything is on the data volume: snapshots in
`/mnt/HC_Volume_104655575/curia_vista/`, the DB at
`/mnt/HC_Volume_104655575/output/curia_vista.db` with
`/opt/caselaw/repo/output/curia_vista.db` a symlink to it, like the other
large DBs; the builder's `.tmp` and `.stage` sit next to the real file, so
`os.replace()` swaps it on the volume and the symlink stays. The unit does
nothing until `current` exists (`ConditionPathExists`), and failures alert
through `ntfy-alert@`. The shell body was tested in a Debian container with
stubbed Python (new snapshot + prune, fewer than four snapshots, failed fetch
leaves `current` alone, empty cites file, same-day rerun is a no-op).

The builder rereads the whole snapshot each week (55 s and 0.7 GB RSS on
the Mac for 350,775 transcripts); a full rebuild is simpler than an incremental FTS update
and the swap is atomic. Workers pick the new inode up on their next
connection (each tool call opens one), no restart needed.

## Disk (resolved 2026-11-16)

At 09:20 CET, mid-build, `/mnt/HC_Volume_104655575` was **100 % used, 4.3 GB
free** (450 GB). Neither large directory is dead weight:
`caselaw_delta_build/` (48 GB) is publish.py's live delta step (three weekly
16 GB snapshots), and `packtest/` (18 GB, written 11-15 23:59) belongs to no
unit or cron job (an ad-hoc pack test; ask before deleting). Jonas resized the
volume to 550 GB in the Hetzner console the same afternoon, and
`xfs_growfs /mnt/HC_Volume_104655575` (XFS directly on `/dev/sdb`, no
partition, online) took it to **550 GB, 104 GB free (82 %)**, with the build
still running. `curia_vista.db` stays on the volume as planned (DB 1.16 GB;
the weekly build needs ~2 × DB for `.tmp` + `.stage`; snapshots ~0.5 GB
each, three kept, also on the volume).

## Deploy steps (hand-over; each its own call)

0. Preconditions: Jonas's OK on the unit; build window clear
   (`systemctl is-active opencaselaw-publish.service` → `inactive`), not
   during `opencaselaw-publish-incremental.service`.
1. Merge the branch to `main`, push, VPS `git fetch && git merge --ff-only origin/main`.
   Serving is unchanged until a DB exists (tools hidden).
2. Copy the snapshot, the golden-set result and the built DB from the Mac
   (built and checked locally, so the VPS does no build on first deploy),
   all onto the data volume:
   ```bash
   ssh -i ~/.ssh/caselaw root@46.225.212.40 'mkdir -p /mnt/HC_Volume_104655575/curia_vista'
   ```
   ```bash
   rsync -a --info=progress2 -e "ssh -i ~/.ssh/caselaw" /Users/jonashertner/caselaw-repo-1/output/curia_vista/snapshot-2026-11-16 /Users/jonashertner/caselaw-repo-1/output/curia_vista/golden.json root@46.225.212.40:/mnt/HC_Volume_104655575/curia_vista/
   ```
   ```bash
   rsync -a -e "ssh -i ~/.ssh/caselaw" /Users/jonashertner/caselaw-repo-1/output/curia_vista/curia_vista.db root@46.225.212.40:/mnt/HC_Volume_104655575/output/curia_vista.db.tmp
   ```
   ```bash
   ssh -i ~/.ssh/caselaw root@46.225.212.40 'set -e; V=/mnt/HC_Volume_104655575; cd $V/curia_vista && ln -sfn $V/curia_vista/snapshot-2026-11-16 current && echo "N,S" > page_cites_councils && python3 -c "import sqlite3,sys; c=sqlite3.connect(\"file:$V/output/curia_vista.db.tmp?mode=ro\", uri=True); r=c.execute(\"PRAGMA quick_check\").fetchone()[0]; print(r); sys.exit(r!=\"ok\")" && mv $V/output/curia_vista.db.tmp $V/output/curia_vista.db && ln -sfn $V/output/curia_vista.db /opt/caselaw/repo/output/curia_vista.db && ls -la /opt/caselaw/repo/output/curia_vista.db'
   ```
3. Rolling restart (the tool list is computed per request, but the
   instructions' coverage line and the R1/R2 additions load at worker start):
   `scripts/rolling_restart_workers.sh`.
4. Checks (expected values from the local build of 2026-11-16):
   - `POST /api/tool/search_debates {"query":"Kartellrenten","council":"N"}` →
     first hit 2002-09-25 Spuhler Peter, `AB 2002 N 1442`; the passage
     "In der Wirkungsanalyse sind auch wir zum Schluss gekommen …" cites
     `AB 2002 N 1293` (printed page 1293, verified). `attribution` names the
     Parlamentsdienste and "heruntergeladen am 2026-11-16".
   - `GET /api/debates?business=01.023` lists the BGG debates (Ständerat
     from 2001-12-06, `AB 2001 S 904`; Nationalrat from 2002-06-13, `AB 2002 N 888`).
   - `get_materialien(law_code="BGG")`: the Botschaft row BBl 2001 4202 carries
     `parliamentary_debates` → 01.023.
   - `make smoke`; `scripts/tool_surface_check.py` (tool count +2: 44 public + 2 local-only).
5. Install unit + timer (approved 2026-11-16; hand-over, the classifier
   blocks unit installs without a per-action sentence):
   ```bash
   ssh -i ~/.ssh/caselaw root@46.225.212.40 'cd /opt/caselaw/repo && systemd-analyze verify systemd/opencaselaw-curia-vista.service systemd/opencaselaw-curia-vista.timer && cp systemd/opencaselaw-curia-vista.service systemd/opencaselaw-curia-vista.timer /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now opencaselaw-curia-vista.timer && systemctl list-timers opencaselaw-curia-vista.timer'
   ```
   First run: the next Sunday. Check `logs/curia_vista.log`, that
   `current` moved, and the `downloaded` date in `attribution`.

## Rollback

`systemctl disable --now opencaselaw-curia-vista.timer`, then `rm /opt/caselaw/repo/output/curia_vista.db /mnt/HC_Volume_104655575/output/curia_vista.db` → tools disappear from the list
on the next request, `get_materialien` drops the link. Code can stay.

## Not done here / follow-ups

- **ch_vb AB pages 1982–1999.** Not removed: Jonas restored them to `ch_vb`
  on 2026-10-30 as the only searchable pre-1999 AB (memory
  `ch-vb-amtsdruckschriften-contamination`). The right move is to fold them
  into this DB as a historical scan layer (BAR scans, separate licence
  check), then retire them from `ch_vb` — a decision for Jonas, not a cleanup.
- `search_materialien`'s BV debate `page` is the 1998 Separatdruck index, not
  an AB page (R1 weak spot); it could point at `search_debates` instead.
- Geschäft spine tool (`get_business`: Vorstoss texts, Federal Council
  answers, Objective BBl refs) — the snapshot already holds the data.
- Fedlex `Draft.parliamentDraftId` join (92.9 % of Botschaft works) as a
  second Botschaft ↔ Geschäft path.
