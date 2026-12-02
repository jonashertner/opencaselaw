"""Offline tests for scripts/ws2_fedlex_census.py (pure helpers only)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("ws2_census", ROOT / "scripts" / "ws2_fedlex_census.py")
census = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(census)

BAR_XML = """<?xml version="1.0" encoding="utf-8"?>
<akomaNtoso xmlns="http://www.akomantoso.org/2.0" xmlns:ch="http://www.admin.ch/ch/akn20">
  <act><meta>
    <publication vol="01" name="AS"/>
    <proprietary source="#sfa-scan">
      <ch:actFirstPageNumber value="548"/><ch:actLastPageNumber value="560"/>
    </proprietary>
  </meta><body><article id="art1"><num>Art. 1</num></article></body></act>
</akomaNtoso>"""


def test_oc_segment_era():
    assert census.oc_segment_era("1967") == "year"
    assert census.oc_segment_era("27") == "nf_volume"
    assert census.oc_segment_era("XI") == "first_series"
    assert census.oc_segment_era("x1") == "other"


def test_is_repealed_by_date_or_status():
    today = "2026-12-02"
    assert census._is_repealed({"nlif": "2000-01-01"}, today)
    assert not census._is_repealed({"nlif": "2030-01-01"}, today)
    assert census._is_repealed({"status": ".../enforcement-status/3"}, today)
    assert not census._is_repealed({"status": ".../enforcement-status/0"}, today)
    assert not census._is_repealed({}, today)


def test_bar_first_page_and_join(tmp_path):
    d = tmp_path / "FedLex_dt_AS_1948-2018" / "1967"
    d.mkdir(parents=True)
    (d / "AS_1967_020_3.xml").write_text(BAR_XML, encoding="utf-8")
    (d / "AS_1967_020_4.xml").write_text(BAR_XML.replace('"548"', '"999"'), encoding="utf-8")
    (d / "notes.xml").write_text("<x/>", encoding="utf-8")
    assert census.bar_first_page(d / "AS_1967_020_3.xml") == 548
    out = census.census_bar(tmp_path, {(1967, 548): "AS 1967 548"})
    assert out["files"]["AS_de"]["total"] == 2
    assert out["unrecognised_xml_names"] == 1
    join = out["de_as_join_to_fedlex"]
    assert join["matched"] == 1 and join["unmatched"] == 1
