"""Which dc:identifier becomes a record's link — offline.

Found by the WS4 spot check (2026-12-02): SONAR lists an n2t.net ARK first
and the resolver answers 404; Zenodo (LORY) gives only a DOI.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scrapers.scholarship.oai_pmh import _split_identifiers  # noqa: E402


def test_sonar_prefers_landing_page_over_ark_resolver():
    out = _split_identifiers([
        "https://n2t.net/ark:/51647/srd1324084",
        "https://sonar.unidistance.ch/fernuni/documents/324084",
        "https://sonar.rero.ch/documents/324084/files/article.pdf",
    ])
    assert out["url"] == "https://sonar.unidistance.ch/fernuni/documents/324084"


def test_ark_kept_when_it_is_the_only_link():
    assert _split_identifiers(["https://n2t.net/ark:/1/2"])["url"] == "https://n2t.net/ark:/1/2"


def test_doi_only_record_links_the_doi():
    out = _split_identifiers(["https://doi.org/10.5281/zenodo.7609482", "oai:zenodo.org:7609482"])
    assert out["doi"] == "10.5281/zenodo.7609482"
    assert out["url"] == "https://doi.org/10.5281/zenodo.7609482"


def test_landing_url_untouched_when_present():
    out = _split_identifiers(["doi:10.3931/e-rara-857", "https://www.e-rara.ch/doi/10.3931/e-rara-857"])
    assert out["url"] == "https://www.e-rara.ch/doi/10.3931/e-rara-857"
