"""AG Merkblätter (steuer_ag): offline tests on saved ag.ch topic pages."""
from __future__ import annotations

import json
import types
from pathlib import Path

from scrapers.practice.steuer_kantone import ag

FIX = Path(__file__).parent / "fixtures" / "practice"
S = ag.AgSteuerScraper
EINKOMMEN = "https://www.ag.ch/de/themen/steuern-finanzen/steuern-startseite/alles-zu-steuern?dc=e"


def test_source_key_and_authority():
    assert S.SOURCE_KEY == "steuer_ag" and S.ISSUING_AUTHORITY == "AG"


def test_topic_urls_from_sitemap():
    urls = ag.topic_urls((FIX / "steuer_ag_sitemap.xml").read_bytes())
    assert len(urls) == 6
    assert all("alles-zu-steuern?dc=" in u and u.endswith("_de") for u in urls)


def test_links_of_a_topic_page():
    links = ag.ag_links((FIX / "steuer_ag_einkommenssteuer.html").read_bytes(), EINKOMMEN)
    titles = [x["title"] for x in links]
    assert "Dividendenentlastung" in titles and "Rulinganfragen" in titles
    assert all("/merkblaetter-zu-steuern-" in x["href"] or x["href"].endswith("steuergeheimnis.pdf") for x in links)
    assert {x["topic"] for x in links} == {"Einkommenssteuer"}


def test_english_sheets_and_dated_versions():
    links = ag.ag_links((FIX / "steuer_ag_gewinnsteuer.html").read_bytes(), EINKOMMEN)
    en = {x["title"] for x in links if x["lang"] == "en"}
    assert {"Expatriates", "Taxation of Companies"} <= en
    fe = next(x for x in links if x["title"].startswith("Forschungs- und Entwicklungsaufwand"))
    assert fe["edition"] == "2020-08-14"
    assert not any("kreisschrei" in x["href"].lower() or "gesuch" in x["href"].lower() for x in links)


def test_discovery_ids_unique(monkeypatch):
    pages = {"sitemap": (FIX / "steuer_ag_sitemap.xml").read_bytes(),
             "p": [(FIX / "steuer_ag_einkommenssteuer.html").read_bytes(),
                   (FIX / "steuer_ag_gewinnsteuer.html").read_bytes()]}
    calls = []

    def get_ok(self, url):
        if url.endswith("dynamiccontent"):
            return types.SimpleNamespace(content=pages["sitemap"])
        calls.append(url)
        return types.SimpleNamespace(content=pages["p"][len(calls) % 2])

    monkeypatch.setattr(S, "get_ok", get_ok)
    s = S.__new__(S)
    stubs = list(s.discover_documents())
    ids = [s._make_doc_id(x) for x in stubs]
    assert len(set(ids)) == len(ids) and len(stubs) >= 10
    assert all(x["doc_number"].startswith("AG Merkblatt ") for x in stubs)


def test_header_number_and_date():
    d = json.loads((FIX / "steuer_ag_pdf_text.json").read_text())
    assert ag.header_number(d["grundstueckgewinnsteuer"]) == "Bd. II Reg. 12"
    assert ag.header_date(d["grundstueckgewinnsteuer"]) == "2023-07-01"     # Änderungen, not Ausgabedatum
    assert ag.header_number(d["dividendenentlastung_layout"]) == "Bd. I Reg. 4.4"
    assert ag.header_date(d["dividendenentlastung_layout"]) == "2023-01-01"
