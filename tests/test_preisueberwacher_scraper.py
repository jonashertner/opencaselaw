"""Offline tests for the Preisüberwacher scraper (scrapers/preisueberwacher.py).

Fixtures follow the site rebuilt in autumn 2026: <a class="download-item"> entries with an
<h4> title and meta items (PDF, size, upload date), on /de/formelle-entscheide,
/de/einvernehmliche-regelungen and the "Anträge" sections of the topic pages that
/de/sie-vertreten-eine-gemeinde and /de/sie-vertreten-einen-kanton link to (invariant #8).
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scrapers import preisueberwacher as pue  # noqa: E402
from scrapers.preisueberwacher import PreisueberwacherScraper  # noqa: E402

B = "https://www.preisueberwacher.admin.ch"


def item(token, fn, title, published):
    return (f'<li><a class="download-item" href="{B}/dam/de/sd-web/{token}/{fn}">'
            f'<div><h4 class="download-item__title">{title}</h4>'
            f'<p class="download-item__meta-info"><span class="meta-info__item">PDF</span>'
            f'<span class="meta-info__item">2.29 MB</span>'
            f'<span class="meta-info__item">{published}</span></p></div></a></li>')


def section(title, *items):
    return (f'<li class="accordion__item"><button><h3 class="accordion__title">{title}</h3></button>'
            f'<div class="accordion__drawer"><ul class="list">{"".join(items)}</ul></div></li>')


FORMAL = "<html><body><ul>" + item(
    "AAA111", "Booking.com%20B.V._Verf%C3%BCgung%20vom%2020.%20Mai%202025.pdf",
    "20.05.2025 - Verfügung gegen Booking.com", "20. Mai 2025") + item(
    "BBB222", "10.11.2023_bundesverwaltungsgerichtsurteil_limeco.pdf",
    "10.11.2023 - Bundesverwaltungsgerichtsurteil betr. interkommunale Anstalt Limeco",
    "13. Januar 2023") + "</ul></body></html>"
SETTLEMENTS = "<html><body><ul>" + item(
    "CCC333", "einvernehmliche_regelung_mit_der_schweizerischen_post_ag.pdf",
    "Einvernehmliche Regelung mit der Schweizerischen Post AG", "10. Mai 2018") + item(
    "DDD444", "Einvernehmliche%20Regelung%20mit%20der%20Schweizerischen%20Post%20AG.pdf",
    "Einvernehmliche Regelung mit der Schweizerischen Post AG", "26. August 2021") + item(
    "EEE555", "Einvernehmliche%20Regelung%20vom%2003.08.2026%20mit%20der%20SBB.pdf",
    "Einvernehmliche Regelung vom 03.08.2026 mit der SBB", "4. August 2026") + "</ul></body></html>"
HUB = ('<html><body><a href="/de/wasser-gemeinde">Wasser</a><a href="/de/abfall-gemeinde">Abfall</a>'
       '<a href="/de/kontakt">Kontakt</a><a href="/de/sie-vertreten-einen-kanton">Kanton</a></body></html>')
WATER = "<html><body><ul>" + section("Anträge", item(
    "FFF666", "Antwort%20PUE%20OM_%20Wasser_Gemeinde%20Sch%C3%B6ftland.pdf",
    "Gemeinde Schöftland AG: Antrag Wassergebühren", "8. Dezember 2026")) + section(
    "Newsletter", item("GGG777", "newsletter_2026_1.pdf", "Newsletter 1/2026", "3. März 2026")) + section(
    "Selbstdeklarationen von Gemeinden", item(
        "HHH888", "selbstdeklaration_sisseln.pdf", "Gemeinde Sisseln AG: Selbstdeklaration",
        "15. Januar 2024")) + "</ul></body></html>"
WASTE = "<html><body><ul>" + section("Anträge", item(
    "FFF666", "Antwort%20PUE%20OM_%20Wasser_Gemeinde%20Sch%C3%B6ftland.pdf",
    "Gemeinde Schöftland AG: Antrag Wassergebühren", "8. Dezember 2026")) + "</ul></body></html>"

PAGES = {
    f"{B}/de/formelle-entscheide": FORMAL,
    f"{B}/de/einvernehmliche-regelungen": SETTLEMENTS,
    f"{B}/de/sie-vertreten-eine-gemeinde": HUB,
    f"{B}/de/sie-vertreten-einen-kanton": HUB,
    f"{B}/de/wasser-gemeinde": WATER,
    f"{B}/de/abfall-gemeinde": WASTE,
}


class _Resp:
    def __init__(self, text):
        self.text = text


def _scraper(tmp_path, monkeypatch, pages=PAGES, aliases=None):
    seed = tmp_path / "aliases.tsv"
    seed.write_text("".join(f"{k}\t{v}\n" for k, v in (aliases or {}).items()), encoding="utf-8")
    monkeypatch.setattr(pue, "ALIAS_SEED", seed)
    s = PreisueberwacherScraper(state_dir=tmp_path)

    def fake_get(url, **k):
        if url not in pages:
            raise RuntimeError(f"404 Client Error: Not Found for url: {url}")
        return _Resp(pages[url])

    monkeypatch.setattr(s, "get", fake_get)
    return s


def test_lists_own_output_and_drops_court_rulings_and_other_sections(tmp_path, monkeypatch):
    stubs = list(_scraper(tmp_path, monkeypatch).discover_new())
    by_type = {}
    for st in stubs:
        by_type.setdefault(st["decision_type"], []).append(st["title"])
    assert by_type["Verfügung"] == ["20.05.2025 - Verfügung gegen Booking.com"]   # BVGer ruling dropped
    assert len(by_type["Einvernehmliche Regelung"]) == 3
    # the Anträge section once (the waste page repeats it), no newsletter or self-declaration
    assert by_type["Empfehlung"] == ["Gemeinde Schöftland AG: Antrag Wassergebühren"]
    booking = next(st for st in stubs if "Booking" in st["title"])
    assert booking["decision_date"] == "20.05.2025"
    assert booking["docket_number"] == "bookingcom-bv-verfuegung-vom-20-mai-2025"  # id kept from before
    assert pue._meta_date(booking["publication_date"]) == date(2025, 5, 20)


def test_namesake_files_get_distinct_dockets(tmp_path, monkeypatch):
    stubs = list(_scraper(tmp_path, monkeypatch).discover_new())
    post = sorted(st["docket_number"] for st in stubs if "Post" in st["title"])
    assert post == ["einvernehmliche-regelung-mit-der-schweizerischen-post-ag-ccc333",
                    "einvernehmliche-regelung-mit-der-schweizerischen-post-ag-ddd444"]


def test_alias_skips_a_document_held_under_its_old_name(tmp_path, monkeypatch):
    s = _scraper(tmp_path, monkeypatch, aliases={
        "antwort-pue-om-wasser-gemeinde-schoeftland": "preisueberwacher_gemeinde-schoeftland-antrag"})
    s.state.mark_scraped("preisueberwacher_gemeinde-schoeftland-antrag")
    assert not [st for st in s.discover_new() if "Schöftland" in st["title"]]


def test_a_missing_listing_page_fails_the_run_after_the_rest(tmp_path, monkeypatch):
    pages = dict(PAGES)
    del pages[f"{B}/de/einvernehmliche-regelungen"]
    s = _scraper(tmp_path, monkeypatch, pages=pages)
    seen = []
    with pytest.raises(RuntimeError, match="einvernehmliche-regelungen"):
        for st in s.discover_new():
            seen.append(st["decision_type"])
    assert "Verfügung" in seen and "Empfehlung" in seen


def test_an_empty_main_list_fails_the_run(tmp_path, monkeypatch):
    pages = dict(PAGES)
    pages[f"{B}/de/formelle-entscheide"] = "<html><body>Seite neu gestaltet</body></html>"
    with pytest.raises(RuntimeError, match="formelle-entscheide"):
        list(_scraper(tmp_path, monkeypatch, pages=pages).discover_new())


def test_letterhead_date_when_the_title_has_none():
    text = "Schweizerische Eidgenossenschaft\nCH-3003 Bern, 2. Dezember 2026\nAn den Gemeinderat"
    m = pue.LETTER_DATE_RE.search(text)
    assert m and pue.parse_date(m.group(1)) == date(2026, 12, 2)
