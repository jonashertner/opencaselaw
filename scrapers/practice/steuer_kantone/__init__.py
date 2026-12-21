"""
Cantonal tax-practice handbooks (Steuerbücher, Weisungen, Praxisfestlegungen,
Merkblätter, circulaires, circolari): one source per canton, SOURCE_KEY
``steuer_<canton>``, issuing_authority = the canton code, so
search_practice(canton=…) finds them next to the canton's other practice.

Census, licence notes and exclusions (BL, UR, AI, SH):
docs/claude/proposal-cantonal-steuerbuecher-2026-12-20.md.
"""
from __future__ import annotations

from .ag import AgSteuerScraper
from .ar import ArSteuerScraper
from .be import BeTaxInfoScraper
from .bs import BsSteuerScraper
from .fr import FrSteuerScraper
from .ge import GeSteuerScraper
from .gl import GlSteuerScraper
from .gr import GrSteuerScraper
from .ju import JuSteuerScraper
from .lu import LuSteuerbuchScraper
from .ne import NeSteuerScraper
from .nw import NwSteuerScraper
from .ow import OwSteuerScraper
from .sg import SgSteuerbuchScraper
from .so import SoSteuerbuchScraper
from .sz import SzSteuerScraper
from .tg import TgSteuerpraxisScraper
from .ti import TiSteuerScraper
from .vd import VdSteuerScraper
from .vs import VsSteuerScraper
from .zg import ZgSteuerbuchScraper
from .zh import ZhSteuerbuchScraper

# Run weekly with the other practice sources.
STEUER_SCRAPERS = {
    cls.SOURCE_KEY: cls
    for cls in (
        ZhSteuerbuchScraper, BeTaxInfoScraper, LuSteuerbuchScraper, SzSteuerScraper,
        OwSteuerScraper, NwSteuerScraper, GlSteuerScraper, ZgSteuerbuchScraper,
        FrSteuerScraper, SoSteuerbuchScraper, BsSteuerScraper, ArSteuerScraper,
        GrSteuerScraper, AgSteuerScraper, TgSteuerpraxisScraper, TiSteuerScraper,
        VdSteuerScraper, NeSteuerScraper, GeSteuerScraper, JuSteuerScraper,
    )
}

# Built and tested, held back: both hosts' robots.txt disallow the path the
# documents are served from (sg.ch /content/, vs.ch /documents/ and *.pdf).
# Enable only on Jonas's decision (permission asked, or the disallow judged
# not to apply).
STEUER_EXPERIMENTAL = {
    cls.SOURCE_KEY: cls for cls in (SgSteuerbuchScraper, VsSteuerScraper)
}
