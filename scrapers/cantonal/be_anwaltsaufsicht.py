"""
Bern Anwaltsaufsichtsbehörde Scraper
=====================================
Scrapes attorney oversight authority decisions from the Tribuna VTPlus platform.

Platform: Tribuna GWT-RPC (VTPlus, 47-param search)
Coverage: Anwaltsaufsichtsbehörde des Kantons Bern
Volume: ~65 decisions
Language: de/fr

Source: https://www.aa-entscheide.apps.be.ch/tribunapublikation
"""
from __future__ import annotations

import os
from scrapers.cantonal.base_tribuna import TribunaBaseScraper


class BEAnwaltsaufsichtScraper(TribunaBaseScraper):
    CANTON = "BE"
    COURT_CODE_STR = "be_anwaltsaufsicht"
    BASE_URL = "https://www.aa-entscheide.apps.be.ch/tribunapublikation"
    # The be.ch hosts stopped answering TCP from the Hetzner IP on 2026-12-12
    # (connect timeout; fine from the Mac and via the SOCKS tunnel). Like
    # TI_PROXY / NE_PROXY; if empty, BaseScraper falls back to SCRAPER_PROXY.
    PROXY = os.environ.get("BE_PROXY", "")
    COURT_FILTER = "OG_AA"
    LOCALE = "de"
    REQUEST_DELAY = 2.5
    # VERIFY_SSL removed 2026-08-26: www.aa-entscheide.apps.be.ch verifies cleanly against
    # the scraper CA bundle (deploy/certs). The old opt-out silently did
    # nothing anyway once REQUESTS_CA_BUNDLE shipped — see base_scraper._build_session.
    SEARCH_FIELD_COUNT = 21  # VTPlus upgrade removed the 46-param search() (2026-06-19; was 20)
