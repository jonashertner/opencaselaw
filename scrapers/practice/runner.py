"""
Run all federal Verwaltungspraxis scrapers in sequence.

Usage:
    python3 -m scrapers.practice.runner                # all scrapers, default
    python3 -m scrapers.practice.runner --only estv_ks # one source
    python3 -m scrapers.practice.runner --max-new 5    # smoke-test mode
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

from .estv_kreisschreiben import EstvKreisschreibenScraper
from .estv_mwst import EstvMwstScraper
from .sem_weisungen import SemWeisungenScraper
from .bafu_vollzugshilfen import BafuVollzugshilfenScraper
from .seco_arg import SecoArgScraper
from .ssk_kreisschreiben import SskKreisschreibenScraper
from .are_vollzugshilfen import AreVollzugshilfenScraper
from .epa_personalrecht import EpaPersonalrechtScraper
from .finma_rundschreiben import FinmaRundschreibenScraper
from .seco_alv import SecoAlvScraper
from .bag_kvg import BagKvgScraper
from .sem_handbuch_asyl import SemHandbuchAsylScraper
from .bj_schkg import BjSchkgScraper
from .schkg_kantone import SchkgKantoneScraper
from .bsv_weisungen import BsvWeisungenScraper
from .weko_bekanntmachungen import WekoBekanntmachungenScraper
from .oak_bv import OakBvScraper
from .un_uhri import UnUhriScraper
from .un_gc import UnGeneralCommentsScraper
from .un_ch_translations import UnChTranslationsScraper
from .unhcr_country import UnhcrCountryGuidanceScraper
from .uek_rs import UekRundschreibenScraper
from .rab_rs import RabRundschreibenScraper
from .ehra import EhraScraper
from .finma_aufsicht import FinmaAufsichtScraper
from .stiftungsaufsicht import StiftungsaufsichtScraper
from .hr_kantone import HrKantoneScraper
from .mros import MrosScraper
from .estv_aia import EstvAiaScraper
from .sif import SifScraper
from .bankingombudsman import BankingOmbudsmanScraper
from .strafverfolgung import StrafverfolgungScraper
from .bj_rechtshilfe import BjRechtshilfeScraper
from .strafvollzug import StrafvollzugScraper
from .nkvf import NkvfScraper
from .bwo_mietrecht import BwoMietrechtScraper
from .egba import EgbaScraper
from .grundbuch_kantone import GrundbuchKantoneScraper
from .steuer_kantone import STEUER_EXPERIMENTAL, STEUER_SCRAPERS

logger = logging.getLogger(__name__)

# Tested + production-ready (full implementations against real HTML)
ENABLED_SCRAPERS = {
    "estv_ks":       EstvKreisschreibenScraper,
    "estv_mwst":     EstvMwstScraper,
    "sem_weisungen": SemWeisungenScraper,
    "bafu_vollzug":  BafuVollzugshilfenScraper,
    "seco_arg":      SecoArgScraper,
    "finma_rs":      FinmaRundschreibenScraper,
    # Tier 1 social-law sources (Caritas access-to-justice memo, 2026-09-02).
    # Small ones first: the unit's TimeoutStartSec=3600 covers the whole run.
    "seco_alv":          SecoAlvScraper,
    "bag_kvg":           BagKvgScraper,
    "sem_handbuch_asyl": SemHandbuchAsylScraper,
    "bj_schkg":          BjSchkgScraper,
    # Cantonal SchKG supervisory authorities + KBKS (2026-11-05): ~25 pages,
    # ~175 documents, minutes. ne.ch/jura.ch need SCRAPER_PROXY on the VPS.
    "schkg_kantone":     SchkgKantoneScraper,
    # UN recommendations to Switzerland from OHCHR's UHRI export: two ~400 MB
    # downloads streamed and filtered, ~2 min; ~3,350 rows.
    "un_uhri":           UnUhriScraper,
    # UN treaty-body General Comments / Recommendations (all committees),
    # OHCHR treaty-body database, 5 s per request: ~214 docs x 2 languages,
    # ~1.5 h the first time, then only the listing pages (~3 min).
    "un_gc":             UnGeneralCommentsScraper,
    # German/Italian federal translations of UN concluding observations on
    # Switzerland (BJ, SECO, EDA, EBG, BSV, EBGB): 12 PDFs, seconds.
    "un_ch_translations": UnChTranslationsScraper,
    # UNHCR country guidance (all editions, EN/DE/FR) via ecoi.net, 3 s per
    # request: ~10 seed countries, a few dozen PDFs, ~10 min the first time.
    "unhcr_country":     UnhcrCountryGuidanceScraper,
    # First full run 2026-09-03/04 on the VPS: 6,083 records, 0 failed, 1 h 45 min.
    "bsv_weisungen":     BsvWeisungenScraper,
    # Requested by a user 2026-09-07 (with the BSV BV Mitteilungen, which the
    # BSV crawl already holds). Small: ~60 + ~360 rows, minutes per run.
    "weko_bekanntmachungen": WekoBekanntmachungenScraper,
    "oak_bv":            OakBvScraper,
    # Company law / corporate governance (2026-11-06): Takeover Board
    # circulars + annual reports, RAB circulars, EHRA Praxismitteilungen and
    # Weisungen, FINMA Aufsichtsmitteilungen + Bulletin extracts, foundation
    # supervisors, cantonal commercial registers (GE/VD/BE). ~1,000 rows in
    # all languages a document exists in; first run ~25 min, then minutes.
    "uek_rs":            UekRundschreibenScraper,
    "rab_rs":            RabRundschreibenScraper,
    "ehra":              EhraScraper,
    "finma_aufsicht":    FinmaAufsichtScraper,
    "stiftungsaufsicht": StiftungsaufsichtScraper,
    "hr_kantone":        HrKantoneScraper,
    # Banking (2026-11-06): MROS annual reports and typologies, ESTV AIA /
    # CbCR / FATCA guidance, SIF national risk assessments.
    "mros":              MrosScraper,
    "estv_aia":          EstvAiaScraper,
    "sif":               SifScraper,
    # Private body (2026-11-07): published while its permission is requested;
    # see the licence note in the module before changing this. The SBVg
    # self-regulation source (sbvg) was withdrawn on 2026-11-09 after the
    # SBVg declined; do not re-add it without the association's consent.
    "bankingombudsman":  BankingOmbudsmanScraper,
    # Criminal law (2026-11-08): prosecution guidance (ZH WOSTA by chapter +
    # Strafmassempfehlungen, SSK-CPS Empfehlungen, VS and AG), BJ mutual legal
    # assistance, the penal-enforcement concordats (CLDJP, NWI/OSK), NKVF
    # visit reports. Property and tenancy: BWO Mitteilungen zum Mietrecht
    # (one row per decision extract), EGBA (federal land-register office),
    # cantonal land-register practice (ZH, BS, BE, AG). First run ~30 min
    # in all (BWO: 64 PDFs, NKVF: a few hundred), then minutes.
    # Tier 2 (2026-11-08): the NWI/OSK Erlasssammlung (strafvollzug), the
    # rhf.admin.ch circulars and checklists in DE/FR/IT (bj_rechtshilfe), the
    # BE/VD/FR/GE prosecutors and the BA / AB-BA reports (strafverfolgung;
    # first run ~20 min, the BE host asks for a 10 s crawl delay), the GE,
    # VS, AR, GR and LU land registers (grundbuch_kantone).
    "strafverfolgung":   StrafverfolgungScraper,
    "bj_rechtshilfe":    BjRechtshilfeScraper,
    "strafvollzug":      StrafvollzugScraper,
    "nkvf":              NkvfScraper,
    "bwo_mietrecht":     BwoMietrechtScraper,
    "egba":              EgbaScraper,
    "grundbuch_kantone": GrundbuchKantoneScraper,
    # Cantonal tax handbooks (suggestion 0009, 2026-12-20): one source per
    # canton, steuer_<canton>; 20 cantons, ~3,000 rows. The first run fetches
    # every document (a few hours: BE, LU, TG and ZG are entry-by-entry HTML,
    # the rest PDFs); after that each run re-reads the indexes and entry pages
    # (~1,500 requests, ~30 min) and fetches only new or re-issued files.
    # be.ch via BE_PROXY (the server's IP range is blocked since 2026-12-12).
    **STEUER_SCRAPERS,
}

# Defensive scaffolds — need first-run validation before enabling
EXPERIMENTAL_SCRAPERS = {
    "ssk_ks":            SskKreisschreibenScraper,
    "are_vollzug":       AreVollzugshilfenScraper,
    "epa_personalrecht": EpaPersonalrechtScraper,
    # SG and VS tax handbooks: robots.txt disallows the document paths.
    **STEUER_EXPERIMENTAL,
}

ALL_SCRAPERS = {**ENABLED_SCRAPERS, **EXPERIMENTAL_SCRAPERS}


def main():
    parser = argparse.ArgumentParser(description="Run federal practice scrapers")
    parser.add_argument("--only", help="Comma-separated source keys to run")
    parser.add_argument("--include-experimental", action="store_true",
                        help="Also run scrapers marked experimental")
    parser.add_argument("--max-new", type=int, default=None,
                        help="Stop after N new docs per source (smoke test)")
    parser.add_argument("--force-refresh", action="store_true",
                        help="Re-fetch already-known docs")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )

    if args.only:
        targets = {k: ALL_SCRAPERS[k] for k in args.only.split(",") if k in ALL_SCRAPERS}
        if not targets:
            logger.error("No matching scrapers; choose from %s", list(ALL_SCRAPERS))
            sys.exit(1)
    else:
        targets = dict(ENABLED_SCRAPERS)
        if args.include_experimental:
            targets.update(EXPERIMENTAL_SCRAPERS)

    summaries = []
    for key, cls in targets.items():
        logger.info("════ %s ════", key)
        try:
            s = cls().run(max_new=args.max_new, force_refresh=args.force_refresh)
            summaries.append(s)
        except Exception as e:
            logger.exception("[%s] crashed: %s", key, e)
            summaries.append({"source": key, "error": str(e)})

    health_path = Path(__file__).parent.parent.parent / "logs" / "practice_health.json"
    health_path.parent.mkdir(exist_ok=True)
    health_path.write_text(json.dumps({
        "run_at": datetime.now(timezone.utc).isoformat(),
        "summaries": summaries,
    }, indent=2, ensure_ascii=False))
    logger.info("Health written to %s", health_path)

    print()
    print("════════════════════════════════════════════════")
    print("Practice scrapers — run summary")
    print("════════════════════════════════════════════════")
    for s in summaries:
        if "error" in s:
            print(f"  ✗ {s['source']}: ERROR — {s['error']}")
        else:
            print(f"  ✓ {s['source']}: +{s['new']} new, "
                  f"{s['skipped']} skipped, {s['failed']} failed "
                  f"({s['duration_s']}s)")


if __name__ == "__main__":
    main()
