# WS3: cantonal statutes past BGEx (deploy runbook, 2026-12-02)

Jonas 12-02: "must do all required, radically and rigorously, to get ahead in
each category except official gazettes and commercial register". WS3 is the
statutes-in-force category (BGEx "NormEx": 5,343 federal + 18,303 cantonal =
23,646, each act counted once whatever its languages). Jonas approved the two
changes this needs ("Approve both", 12-02): the LexWork fixes, and reading
VD's law portal (BLV) through the API its own web app uses.

## Result of the rehearsal (scratch copy, 12-02)

Built with the explicit inputs of `cantonal-laws-build-inputs`: new shards
for VD and the 19 LexWork cantons, production shards for TI/GE/NE/ZH,
production LexFind shards for JU/SZ and the ZH complement. Counted with
`scripts/bgex_parity_statute_counts.py` (rule: acts in force, each once).
Output: `docs/claude/bgex-parity-2026-12/ws3_counts_rehearsal.json`.

| | Production today | Rehearsal | BGEx |
|---|---|---|---|
| Federal acts | 5,548 | 5,548 | 5,343 |
| Cantonal acts | 15,561 | **18,330** | 18,303 |
| Total | 21,109 | **23,878** (+232) | 23,646 |
| Cantons behind BGEx | 18 | **none** | |

Per canton every count equals or exceeds BGEx's (BS 1,057 vs 1,039, SZ 430
vs 426, ZH 945 vs 943, JU/TI/VD +1, the rest equal). Without VD's 1,859
"actes mineurs" the total is 22,019; BGEx counts them (its VD 2,754 is the
whole BLV), so the like-for-like figure is the one with them.

Language versions (second measure): de 17,266 (BGEx 16,212), fr 12,371
(12,155), it 5,896 (5,965), rm 419. Italian trails by 69: the federal side
counts 4,854 SR acts with Italian articles (statutes.db), BGEx implies
~4,924. That is federal (WS2 territory), not cantonal.

## What changed in code

- `scrapers/cantonal_laws/vd.py` (new): BLV portal, majeurs + mineurs in
  force, current consolidated version as Akoma-Ntoso HTML, articles with
  alinéas and points; 1 s per request floor (`MIN_REQUEST_DELAY`). Minor
  acts carry category "… (acte mineur)" and `source_key` = BLV id.
- `scrapers/cantonal_laws/lexwork.py`: every `available_languages` version
  (BE de/fr, FR fr/de, VS de/fr, GR de/it/rm); PDF-only acts read from the
  portal PDF (`text_source: lexwork_pdf`), including PDFs linked under the
  canton's own domain (bdlf.fr.ch, gdb.ow.ch, gesetze.gl.ch, gesetze.nw.ch);
  acts without articles keep their header text (194 BS acts); categories for
  French/Italian/Romansh titles.
- `scrape_cantonal_laws.py`: list results (one row per language); no longer
  skips stubs without a structured document; honours a scraper's delay floor.
- `search_stack/build_cantonal_laws_db.py`: ids minted from `sr#source_key`
  when a row has one (VD acts sharing a cote stay distinct); other cantons'
  ids unchanged. The name index skips minor acts sharing a law's cote.
- `mcp_server.py`: lookups by number put the law before minor acts sharing
  its cote (VD 101.01 → the Constitution, not an electoral decree).
- `systemd/opencaselaw-cantonal.service.d/build-regardless.conf`:
  `TimeoutStartSec=28800`; VD dropped from the LexFind harvest.

Quality: 36 random rows compared verbatim with the portals, independently
of our parsers (12 VD majeurs/mineurs, 24 LexWork: JSON, PDF, header-only,
second-language): 36/36 match. Every scraped canton fetched its portal's
full index, except OW 780.32 (Strahlenwehr-Vereinbarung 2026): its only
text is a 6-page scan with no text layer, so it is not held (OW 516/517,
still equal to BGEx's 516).

Run time (measured 12-02 from a workstation, 0.5 s delay): LexWork 19
cantons 2.7 h, VD 1.9 h; with TI/GE/NE/ZH (~0.5 h) the direct scrape is
~5 h, above the base unit's 18000 s. Hence the 8 h timeout.

## Deploy (Jonas)

Not during a monthly run of `opencaselaw-cantonal` (next 2027-01-02 07:00).
The publish window does not matter: this touches only cantonal_laws.db.

1. Commit approved, pushed; on the VPS the usual ff-merge
   (`mcp-deploy-path`): `cd /opt/caselaw/repo && git fetch && git merge --ff-only origin/main`.
2. Drop-in:
   ```bash
   cp /opt/caselaw/repo/systemd/opencaselaw-cantonal.service.d/build-regardless.conf /etc/systemd/system/opencaselaw-cantonal.service.d/
   systemctl daemon-reload
   systemctl show opencaselaw-cantonal -p TimeoutStartUSec
   ```
   Expect `8h`; `systemctl cat opencaselaw-cantonal` shows no `--canton VD`.
3. Keep the current DB and shards for rollback (≈1.3 GB on the volume):
   ```bash
   cp -a /mnt/HC_Volume_104655575/output/cantonal_laws.db /mnt/HC_Volume_104655575/output/cantonal_laws.db.bak-20261202
   cp -a /mnt/HC_Volume_104655575/output/cantonal_laws_direct /mnt/HC_Volume_104655575/output/cantonal_laws_direct.bak-20261202
   ```
   (The `.bak` directory name does not end in `.jsonl`; the build globs
   `*.jsonl` inside the direct dir only, so it is never read.)
4. Run the unit (≈5.3 h; the DB swap is atomic at the end):
   ```bash
   systemctl start --no-block opencaselaw-cantonal.service
   ```
5. Restart the MCP server for the `mcp_server.py` ordering change (the DB
   itself is opened per call and needs no restart).

## Verify

```bash
cd /opt/caselaw/repo
python3 scrape_cantonal_laws.py --check-report /mnt/HC_Volume_104655575/output/cantonal_laws_direct; echo $?
python3 scripts/bgex_parity_statute_counts.py --cantonal /mnt/HC_Volume_104655575/output/cantonal_laws.db --statutes output/statutes.db --out docs/claude/bgex-parity-2026-12/ws3_counts.json
```

Expect exit 0, "cantons behind: none", cantonal ≥ 18,303, total ≥ 23,646.
Then `make smoke`, and by hand: `get_legislation(systematic_number="101.01",
canton="VD")` → the Constitution; `get_legislation(systematic_number=
"170.110", canton="BS")` → Verordnung über die Gemeindeaufsicht.

Rollback: `os.replace`-style swap back of the `.bak-20261202` DB
(`mv` within the volume), restore the shard dir, restart.

## Open decision: serving the new acts in search (not in this change)

The counts are holdings in `cantonal_laws.db`. Serving is LexFind-first
(issue #27): `get_legislation` by number falls back to the mirror when
LexFind has no such act, so VD's minor acts and the BS header-only acts are
reachable by number; but `search_legislation` for a canton uses the mirror
only when LexFind returns nothing. LexFind holds 901 VD acts, the mirror
2,755; a VD search therefore never shows the 1,859 minor acts, nor the
second-language LexWork rows LexFind lacks. Merging mirror-only acts into
cantonal search results is a serving change; it needs Jonas's call.

## Deployed 2 Dec 2026 (20:12–20:20 UTC)

Instead of step 4 (a 5 h unit run the same day as the 07:00 monthly run),
the 24 shards scraped and spot-checked on 2 Dec were installed into
`cantonal_laws_direct/` (each ≥ the morning shard; backups
`cantonal_laws.db.bak-20261202` and `cantonal_laws_direct.bak-20261202`)
and the DB was built directly (`ocl-ws3-build`, 21 s, atomic swap):
21,875 laws, 469,707 articles. Drop-in installed (`TimeoutStartUSec=8h`,
no `--canton VD`). Counts (`ws3_counts.json`) identical to the rehearsal:
federal 5,548, cantonal 18,330, total 23,878 vs 23,646, no canton behind.
Live: VD 101.01 and BS 170.110 answer (LexFind first); VD 642.00.290621.1,
an acte mineur LexFind lacks, comes from the mirror with its notice.
These shards predate the category fix and the VD non-act check:
categories of non-German LexWork rows fill in with the 2 Jan run.
