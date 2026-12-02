"""Law vocabularies for unclassified sources, and the OAI regex filter — offline.

The cases are real titles from the e-rara Swiss-prints walk of 2026-12-02
(positives) and the false hits found while tuning (negatives: the Basel
disputation formula "ex decreto", the participle "gesetzt", the Last
Judgment, "Lawinenforschung").
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scrapers.scholarship import law_vocab, oai_pmh  # noqa: E402
from scrapers.scholarship.sources import by_key  # noqa: E402

EARLY = re.compile(law_vocab.EARLY_PRINT_LAW)
REPO_RE = re.compile(law_vocab.REPOSITORY_LAW)


@pytest.mark.parametrize("text", [
    "[Liber sextus Decretalium]",
    "[Iustiniani Institutiones] : ; [mit der Glossa ordinaria des Franciscus Accursius]",
    "[Super prima parte Digesti novi]",
    "[Vocabularius utriusque iuris]",
    "Gerichts Ordenung : Antzeygung vnd Inleytung Gerichtlicher Ordenung",
    "Li statuti di Valtelina riformati nella cità di Coira",
    "Ordonnances de la cité de Geneve, sur la reformation, estat, et police d'icelle",
    "[Mandat betreffend Polizeistunde und Sonntagsheiligung]",
    "Disputatio inauguralis de iure contractuum",
    "Landrecht der Landschaft Toggenburg",
    "Ehegerichtsordnung der Stadt Zürich",
    "Corpus juris civilis, in quinque partes distinctum",
    "Leges Riboariorum, Baioariorumque",
    "Das Recht der Stadt Bern",
])
def test_early_print_positives(text):
    assert EARLY.search(text), text


@pytest.mark.parametrize("text", [
    "Theses medicae de renum calculo | Ex decreto amplissimi ordinis",
    "Novum Testamentum omne Latina versione ... gesetzt",
    "Vom jüngsten Gericht",
    "Strafgericht Gottes über die Stadt",
    "ein recht christliche Ermahnung",
    "Epitome Galeni Pergameni operum : in quatuor partes digesta",
    "Gerechtigkeit Gottes",
    "Historia Bohemica",
    "Herrn Allbrechten, Marggraven zuo Brandenburg",
    "Trois livres des apparitions des esprits ... Loys Lavater",
    "Etudes critiques sur les mollusques fossiles du Jura",
    "über den Tod des rechtschaffenen Bürgers",
    "Die französische Conjugation : nebst einem Versuche über die Bildungsgesetze der französischen Sprache",
    "Von den Naturgesetzen",
    "Philippi Melanchthonis iudicium de controversia Coenae Domini",
])
def test_early_print_negatives(text):
    assert not EARLY.search(text), text


@pytest.mark.parametrize("text,want", [
    ("Sensorik für die Messung der Druckwelle in der Lawinenforschung", False),
    ("Neues Schweizer Datenschutzgesetz", True),
    ("Vertriebs- und Absatzrecht (Vertragsrecht)", True),
    ("Le droit à un environnement sain en droit européen", True),
    ("info:eu-repo/classification/udc/34", True),
    ("Remote Lab Management System", False),
])
def test_repository_vocab(text, want):
    assert bool(REPO_RE.search(text)) is want


def test_erara_source_uses_two_tier_vocab():
    src = by_key("erara_law")
    assert src.match_regex == law_vocab.EARLY_PRINT_LAW_STRONG
    assert src.title_regex == law_vocab.EARLY_PRINT_LAW
    assert src.set_spec == "ch" and src.windowed


def test_strong_tier_reads_the_faculty_formula_not_bare_iure():
    strong = re.compile(law_vocab.EARLY_PRINT_LAW_STRONG)
    assert strong.search("consentiente amplissimo Iurisconsultorum ordine")
    assert strong.search("ex decreto amplissimae iuridicae facultatis")
    assert strong.search("Pro gradu in utroque iure consequendo")
    # privilege formulas in imprints of non-legal books
    assert not strong.search("cum gratia et privilegio, iure cautum")


def _record(rid: str, title: str, desc: str = "") -> str:
    return f"""<record>
      <header><identifier>{rid}</identifier>
      <datestamp>2020-01-01T00:00:00Z</datestamp></header>
      <metadata><oai_dc:dc xmlns:oai_dc="http://www.openarchives.org/OAI/2.0/oai_dc/"
        xmlns:dc="http://purl.org/dc/elements/1.1/">
        <dc:title>{title}</dc:title><dc:description>{desc}</dc:description>
        <dc:date>1500</dc:date><dc:rights>PDM 1.0</dc:rights>
        <dc:identifier>doi:10.3931/e-rara-{rid}</dc:identifier>
      </oai_dc:dc></metadata></record>"""


def test_harvest_applies_strong_anywhere_broad_in_titles(monkeypatch, tmp_path):
    import io
    page = ('<?xml version="1.0"?><OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">'
            "<ListRecords>"
            + _record("1", "[Liber sextus Decretalium]")
            + _record("2", "[Historia Bohemica]")
            + _record("3", "Theses", "consentiente amplissimo Iurisconsultorum ordine")
            + _record("4", "Cosmographia", "cum gratia et privilegio, iure cautum")
            + _record("5", "Bericht", "Mandat wider das Fluchen")
            + "<resumptionToken/></ListRecords></OAI-PMH>").encode()
    monkeypatch.setattr(oai_pmh.urllib.request, "urlopen",
                        lambda req, timeout=None: io.BytesIO(page))
    monkeypatch.setattr(oai_pmh.time, "sleep", lambda s: None)
    s = oai_pmh.harvest("https://fake/oai", "erara_law", output_dir=tmp_path,
                        match_regex=law_vocab.EARLY_PRINT_LAW_STRONG,
                        title_regex=law_vocab.EARLY_PRINT_LAW)
    assert s["total_records"] == 2
    rows = [json.loads(l) for l in (tmp_path / "erara_law.jsonl").read_text().splitlines()]
    assert [r["title"] for r in rows] == ["[Liber sextus Decretalium]", "Theses"]
    assert rows[0]["doi"] == "10.3931/e-rara-1"


def test_broad_tier_reads_main_titles_only():
    """Subtitles of funeral sermons name the deceased's court office; a map
    series names the statute it was drawn under (e-rara, 2026-12-02)."""
    strong = re.compile(law_vocab.EARLY_PRINT_LAW_STRONG)
    broad = re.compile(law_vocab.EARLY_PRINT_LAW)
    sermon = {"title": "Gläubiger Christen Versicherte Beylage : Bey ... Leichbegängniß "
                       "Des ... Danjel Mitz, Beysitzers E. E. Stadt-Gerichts"}
    atlas = {"title": "Topographischer Atlas der Schweiz : im Massstab der Originalaufnahmen "
                      "nach dem Bundesgesetze vom 18. Dezember 1868"}
    code = {"title": "Prozess-Ordnung in bürgerlichen Rechtsstreitigkeiten für den Kanton Aargau"}
    alt = {"title": "[Liber sextus]", "title_alt": ["Decretales : cum glossa"]}
    assert not oai_pmh._record_passes_regexes(sermon, strong, broad)
    assert not oai_pmh._record_passes_regexes(atlas, strong, broad)
    assert oai_pmh._record_passes_regexes(code, strong, broad)
    assert oai_pmh._record_passes_regexes(alt, strong, broad)
