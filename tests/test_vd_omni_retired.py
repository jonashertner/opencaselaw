"""vd_omni is retired from the nightly run: the canton switched
jurisprudence.vd.ch off on 2026-12-08 and publishes CDAP and Cour
constitutionnelle rulings on prestations.vd.ch (vd_gerichte). Its rows stay
served; the source is shown as superseded and raises no freshness alerts."""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
for path in (REPO, REPO / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import check_scraper_freshness as csf  # noqa: E402
import run_all_scrapers as ras  # noqa: E402


def test_vd_omni_not_in_the_nightly_run():
    assert "vd_omni" in ras.SKIP_BY_DEFAULT


def test_vd_omni_raises_no_freshness_alerts():
    assert "vd_omni" in csf.KNOWN_DEAD_SOURCES
    policy = json.loads((REPO / "docs" / "intake_expected_stale.json").read_text())
    assert "vd_omni" in policy["expected_stale"]


def test_vd_omni_superseded_by_vd_gerichte():
    registry = json.loads((REPO / "docs" / "sources" / "registry.json").read_text())
    assert registry["courts"]["vd_omni"]["superseded_by"] == ["vd_gerichte"]
