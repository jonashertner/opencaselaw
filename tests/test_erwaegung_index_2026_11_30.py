"""Report 2026-11-30 (Mnemosyne): get_erwaegung served text that is not an
Erwägung under a real number, and called the real ones invalid.

Extractor faults:
  * a Dispositiv heading it did not know ("Par ces motifs, LA IIe COUR
    CIVILE", "Es wird erkannt:", "Das Gericht erkennt:", "Il Tribunale
    federale pronuncia"), so the reasoning ran into the orders: NE CC.1996.590
    E. 1 "Rejette la demande.", Obergericht ZH LF200041 E. 6 = the
    Rechtsmittelbelehrung;
  * an Erwägungen heading it did not know ("II. Erwägungen", the OCR'd
    "Considerant en droit" / "Oonsiderando in diritto", "En d roit :"), so the
    facts or the Rechtsbegehren were indexed (GR ZK1 2015 59, BGE 56 I 480);
  * numbering it did not read: glued "1.Selon" / "10.En", "6.a)", roman
    "I." to "XI.", the OCR ordinals "10"/"20" for 1°/2°, and "44 11 p. 352"
    taken as a heading (BGE 45 II 527).
Server faults: the text fallback took "2 mars 1999", "15 novembre 2010" and a
footnote "7 Über den Wert ..." as headings; an arabic "42." numbered fact was
served against an index numbered I. to V.; a representation link whose dates
disagree named another ruling as canonical (VD 25/2015/PHC).

Fixtures are cut from the served texts. Offline.
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "search_stack")]

import pytest  # noqa: E402

from search_stack.extract_decision_structure import extract, parse_erwaegungen_paragraphs  # noqa: E402


def _nums(structure) -> list[str]:
    return [p["e_number"] for p in structure.erwaegungen_paragraphs]


def _para(structure, number: str) -> str:
    return next(p["text"] for p in structure.erwaegungen_paragraphs if p["e_number"] == number)


# --- Dispositiv headings -----------------------------------------------------

NE_CC_1996_590 = (
    "Le demandeur conclut :\n\n\"1. Rejeter le moyen préjudiciel soulevé par les défendeurs.\n\n"
    "4. Condamner les défendeurs à payer au demandeur Fr. 200'000.--.\n\n"
    "5. Condamner les défendeurs aux frais et dépens\".\n\n"
    "C O N S I D E R A N\r\nT\n\n"
    "1.     \r\nSelon la jurisprudence du Tribunal fédéral, la valeur litigieuse "
    "de l'action en nullité d'un testament est égale au montant supplémentaire.\n\n"
    "2.     \r\nL'action tend principalement à l'annulation d'une clause d'exhérédation "
    "contenue dans un testament et à la reconnaissance de la qualité d'héritier.\n\n"
    "3.      Le sens et la portée de la clause litigieuse du testament ne sont pas "
    "absolument clairs.\n\n"
    "7.     \r\nPour l'ensemble des raisons qui précèdent, la demande doit être rejetée.\n\n"
    "Par ces motifs,\n\nLA IIe COUR CIVILE\n\n1.\r\nRejette la demande.\n\n2.\r\n"
    "Condamne le demandeur aux frais de la procédure.\n\n3.\r\n"
    "Condamne le demandeur à payer aux défendeurs une indemnité de dépens.\n"
)


def test_par_ces_motifs_la_cour_ends_the_reasoning():
    s = extract(NE_CC_1996_590, "fr", "ne_gerichte_CC.1996.590")
    assert s.dispositiv_method == "fallback_fr_par_ces_motifs"
    assert _nums(s) == ["1", "2", "3", "7"]
    assert _para(s, "1").startswith("Selon la jurisprudence")
    assert _para(s, "7").startswith("Pour l'ensemble")
    assert all("Rejette la demande" not in p["text"] for p in s.erwaegungen_paragraphs)


def test_glued_par_ces_motifs():
    text = ("C O N S I D E R\r\nA N T\n\n1.Selon la jurisprudence, la valeur litigieuse est fixée.\n\n"
            "2.a)   Selon l'article 477 al. 1 CC, l'héritier peut être déshérité.\n\n"
            "b) Le défunt n'a rien établi à cet égard.\n\n"
            "3.a)   L'article 477 al. 2 CC autorise l'exhérédation.\n\n"
            "4.Compte tenu de ce qui précède, il convient d'annuler la clause.\n\n"
            "Par\r\nces motifs,LA Ie COUR CIVILE\n\n1.Annule la clause d'exhérédation.\n\n"
            "2.Dit et constate que le demandeur a qualité d'héritier réservataire.\n\n"
            "Art. 477\n\n1.1\n\nlorsqu'il a commis une infraction pénale grave;\n\n2.\n\n"
            "lorsqu'il a gravement failli aux devoirs que la loi lui impose.\n")
    s = extract(text, "fr", "ne_gerichte_CC.2005.206")
    assert [n for n in _nums(s) if n.isdigit()] == ["1", "2", "3", "4"]
    assert " ".join(_para(s, "2").split()).startswith("a) Selon l'article 477")
    assert "gravement failli" not in " ".join(p["text"] for p in s.erwaegungen_paragraphs)


LF200041 = (
    "Erwägungen:\n"
    "1. Am tt. mm. 2020 verstarb E._____ in Zürich und hinterliess als einzigen Erben seinen Sohn.\n"
    "2. Die Vorinstanz erwog, es handle sich um eine Erbeinsetzung.\n"
    "6.a) In Ziffer 3 des handschriftlichen Testamentes setzte der Erblasser seine Nichten ein.\n"
    "b) Den Erwägungen der Vorinstanz, wonach die teils geringfügigen Zuwendungen für Vermächtnisse "
    "sprächen, kann nicht gefolgt werden.\n"
    "7. Die Kosten sind auf die Gerichtskasse zu nehmen.\n"
    "Es wird erkannt:\n"
    "1. In teilweiser Gutheissung der Berufung werden die Dispositiv-Ziffern 2 und 3 aufgehoben.\n"
    "6. Eine Beschwerde gegen diesen Entscheid an das Bundesgericht ist innert 30 Tagen zulässig.\n"
)


def test_es_wird_erkannt_and_glued_letter_marker():
    s = extract(LF200041, "de", "zh_obergericht_LF200041")
    assert s.dispositiv_method == "last_de_line_erkennt"
    assert _nums(s) == ["1", "2", "6", "6a", "6b", "7"]
    assert _para(s, "6b").startswith("Den Erwägungen der Vorinstanz")
    assert "Bundesgericht ist innert" not in _para(s, "6")


def test_a_quoted_lower_court_dispositiv_does_not_end_the_reasoning():
    text = ("Erwägungen:\n1. Das Bezirksgericht entschied wie folgt:\nEs wird erkannt:\n"
            "1. Die Klage wird abgewiesen.\n2. Die Berufung ist zulässig und rechtzeitig.\n"
            "3. Die Vorinstanz hat zu Recht entschieden.\nEs wird erkannt:\n1. Die Berufung wird abgewiesen.\n")
    s = extract(text, "de", "zh_obergericht_X")
    assert s.dispositiv.startswith("1. Die Berufung wird abgewiesen.")


# --- Erwägungen headings ------------------------------------------------------

GR_ZK1_2015_59 = (
    "Sachverhalt\nA.\nAm 15. Februar 2015 verstarb Y.\n"
    "B.\nDie Berufungskläger stellten folgende Rechtsbegehren:\n"
    "\"1. Der angefochtene Entscheid sei aufzuheben.\n"
    "3. Der angefochtene Entscheid der Einzelrichterin am Bezirksgericht Landquart sei aufzuheben.\"\n"
    "II. Erwägungen\n"
    "1.a)\nNach Art. 557 und Art. 558 ZGB ist das Testament zu eröffnen.\n"
    "b) \nDie Berufung ist zulässig.\n"
    "2.\nDie Berufungskläger rügen eine Verletzung des rechtlichen Gehörs.\n"
    "3. \nVorab ist die berufungsklägerische Rüge zu prüfen, ob es sich um Vermächtnisse handelt.\n"
    "III. Demnach wird erkannt:\n1.\nDie Berufung wird abgewiesen.\n"
)


def test_numbered_erwaegungen_heading():
    s = extract(GR_ZK1_2015_59, "de", "gr_gerichte_ZK1_2015_59")
    assert s.erwaegungen_method == "ranked_de_header_numbered"
    assert _nums(s) == ["1", "1a", "1b", "2", "3"]
    assert _para(s, "3").startswith("Vorab ist")


BGE_56_I_480 = (
    "76. Sentenza. 13 dicembre 1930 della 2a sezione civile nella causa S. contro Ticino.\n"
    "A. -\nL' 11 febbraio 1929 decedeva a Zurigo il dott. Geremia S. Eredi:\n"
    "1. Francesco S., nato nel 1879\n2. Giacomo S., nato nel 1889\n3. Carmela\n"
    "Oonsiderando in diritto : \n"
    "1. La norma dell'art. 656 CC secondo cui nei casi di successione l'acquirente diventa "
    "proprietario prima dell'iscrizione.\n"
    "2. In questa sede l'avv. S. F., procuratore del ricorrente, ha addotto un nuovo argomento.\n"
    "Il Tribunale federale pronuncia \nIl ricorso è respinto.\n"
)


def test_ocr_considerando_and_pronuncia():
    s = extract(BGE_56_I_480, "it", "bge_56_I_480")
    assert s.erwaegungen_method == "ranked_it_considerando_ocr"
    assert s.dispositiv_method == "last_it_line_pronuncia"
    assert _nums(s) == ["1", "2"]
    assert _para(s, "1").startswith("La norma dell'art. 656 CC")


def test_ocr_considerant_en_droit_and_prononce():
    text = ("A. -\nGustave Marcelin, decede a Geneve.\nConsiderant en droit:\n"
            "1. -\nLa responsabilite du notaire doit etre appreciee.\n"
            "2. -\nIl y a lieu tout d'abord de rechercher si le testament aurait ete valable.\n"
            "3. -\nAucune des causes de nullite independantes du notaire n'est realisee.\n"
            "Le Tribunal federal prononce:\nLe recours est admis.\n")
    s = extract(text, "fr", "bge_50_II_46")
    assert s.erwaegungen_method == "ranked_fr_considerant_ocr"
    assert s.dispositiv_method == "last_fr_line_prononce"
    assert _nums(s) == ["1", "2", "3"]


def test_lowercase_considerant_que_yields_to_en_droit():
    text = ("Le juge instructeur, vu l'art. 404 CPC,\nconsidérant que le demandeur a comparu "
            "personnellement à l'audience préliminaire,\nconsidère :\nEn fait :\n"
            "1. La famille B. est composée de plusieurs membres.\n2. Le défunt a laissé un testament.\n"
            "En d roit :\nI. Au 1er janvier 2011 est entré en vigueur le CPC.\n"
            "II. Par demande du 11 avril 2006, le demandeur a pris des conclusions.\n"
            "III.a) La cause comporte des éléments d'extranéité.\nb) Le droit suisse est applicable.\n"
            "IV. En définitive, la demande doit être rejetée.\nPar ces motifs,\nla Cour civile prononce :\n")
    s = extract(text, "fr", "vd_gerichte_CO06.006184")
    assert s.erwaegungen_method == "ranked_fr_en_droit_line"
    assert _nums(s) == ["I", "II", "III", "IIIa", "IIIb", "IV"]


# --- Numbering forms ------------------------------------------------------------

def test_roman_numbering_when_the_block_has_no_arabic_one():
    text = ("EN DROIT\nI.\nLe demandeur et la succession font valoir que le testament est nul.\n"
            "II.\na) Le demandeur conclut à la nullité.\nb) Il invoque l'art. 477 CC.\n"
            "III.\nLe demandeur soutient en outre que la clause est indéterminée.\n"
            "Par ces motifs,\nla Cour civile prononce :\nI. La demande est rejetée.\n")
    s = extract(text, "fr", "vd_findinfo_25_2015_PHC")
    assert _nums(s) == ["I", "II", "IIa", "IIb", "III"]


def test_roman_run_must_start_at_one():
    assert [p["e_number"] for p in parse_erwaegungen_paragraphs(
        "II. Constater que la Fondation ne doit rien.\nIII. Condamner le demandeur aux frais.\n")] == ["0"]


def test_number_followed_by_a_figure_is_no_heading():
    text = ("La validite du testament oral depend de la declaration des temoins (RO\n"
            "44 11 p. 352 et suiv.). Cette disposition vise a sauvegarder le principe.\n")
    assert [p["e_number"] for p in parse_erwaegungen_paragraphs(text)] == ["0"]


def test_book_edition_is_no_heading():
    text = ("1.1. Dem Erblasser steht es frei, über sein Vermögen zu verfügen (Druey, Grundriss des Erbrechts,\n"
            "5. Auflage, Bern 2002, § 6 N 87).\n1.2. Der verfügbare Teil ist zu bestimmen.\n")
    assert "5" not in [p["e_number"] for p in parse_erwaegungen_paragraphs(text)]


def test_glued_number_with_apostrophe_and_month_guard():
    text = ("1.L\x92appel a été interjeté dans le délai légal.\n"
            "2.La réponse contient une conclusion principale.\n"
            "3.Juillet 2020 est la date retenue par le premier juge.\n"
            "3.En fonction de l'admission du grief, il convient de réformer le jugement.\n")
    assert [p["e_number"] for p in parse_erwaegungen_paragraphs(text)] == ["1", "2", "3"]
    assert parse_erwaegungen_paragraphs(text)[2]["text"].startswith("En fonction")


def test_ocr_ordinals_in_a_printed_volume():
    text = ("60. Sentenza 26 settembre 1918 della IIa sezione civile nella causa Schultze contro Pizzorno.\n"
            "A. -\nIl 23 giugno 1916 il prof. Angelo P. dettava il suo testamento.\n"
            "Considerando in diritio : \n"
            "10 La questione da decidersi e quella di sapere se il testamento sia valido.\n"
            # E. 2 at a real paragraph's length: a run of short items is a
            # Dispositiv's orders (report 2026-12-03, BGE 45 II 155).
            "20 A proposito dell'art. 506 giova osservare : \n"
            "11 testamento orale eostituisce una forma speelale \ne straordinaria di disposizione di "
            "ultima volonta, ehe \nnon e ammissibile se non nei easi tessativamente eontemplati dalla legge. "
            "Chi intende prevalersi di un testamento fatto in questa forma, deve quindi dimostrare, "
            "anzitutto, ehe essa era Ieeita.\n"
            "11 Tribunale federale pronuncia : \nL'appello e accolto.\n")
    s = extract(text, "it", "bge_44_II_348")
    assert _nums(s) == ["1", "2"]
    assert _para(s, "2").startswith("A proposito")


# --- Historical BGE: OCR-damaged ruling headers --------------------------------

def test_ocr_damaged_ruling_headers_bound_the_ruling():
    from bge_historical_segment import ruling_headers
    text = ("73. Sentenza 15 dicembre 1926 deIla IIa sezione civile \nneHa causa 'O'ntermiihle Zug c. GineUa.\n"
            "Testo della sentenza.\n"
            "74. tJ'rteil der I. Zivilabteilung vom 19. Oktober 1926 \nin Sachen Einwohnergemeinde Thun.\n"
            "Text.\n"
            "46. Extrait de l'arrllt de la Ire Cour civile du 4 mars 1952: \ndans la cause Froidevaux.\n"
            "72. Extrait da l'arret da 'la. IIe Section civile \ndu 8 decembre 1926 dans la cause Palme.\n")
    assert [h.serial for h in ruling_headers(text)] == [73, 74, 46, 72]


def test_vorteil_still_is_no_ruling_header():
    from bge_historical_segment import ruling_headers
    assert ruling_headers("3. Vorteil vom 3. März 1920 in Sachen X gegen Y.\n") == []


# --- Server: text fallback, roman pinpoints, canonical labels -------------------

import mcp_server  # noqa: E402


@pytest.mark.parametrize("text,number", [
    ("Faits\n2 mars 1999, J.G., se référant à l'opposition à la validité du testament.\n", "2"),
    ("Faits\n15 novembre 2010, est dès lors soumise à l'ancien droit de procédure.\n", "15"),
    ("Erwägungen\n7 Über den Wert haben sich die Parteien am 21.09.2015 geeinigt (act. 711).\n", "7"),
    ("Erwägungen\n5. Januar 2020 reichte der Kläger die Klage ein und verlangte Schadenersatz.\n", "5"),
])
def test_fallback_rejects_dates_and_footnotes(text, number):
    assert mcp_server._erwaegung_from_text(text, number) is None


@pytest.mark.parametrize("text,number,start", [
    ("Considérant\n10.En fonction de l'admission du premier grief, le jugement doit être réformé.\n", "10", "10.En"),
    ("Considerant en droit:\n3. -\nAucune des causes de nullite independantes n'est realisee ici.\n", "3", "3. -"),
    ("Erwägungen\n2 -\nDie Berufung ist zulässig und rechtzeitig eingereicht worden.\n", "2", "2 -"),
    ("Erwägungen\n2.3 Dass der Beklagte die Frist versäumt hat, ist unbestritten geblieben.\n", "2.3", "2.3 Dass"),
])
def test_fallback_keeps_headings(text, number, start):
    block = mcp_server._erwaegung_from_text(text, number)
    assert block and block["text"].startswith(start)


def test_arabic_heading_does_not_fit_a_roman_index():
    paras = [{"e_number": n} for n in ("I", "Ia", "II", "III", "IV", "V")]
    assert mcp_server._text_heading_fits_structure("42", paras) is False
    assert mcp_server._text_heading_fits_structure("2", [{"e_number": "1"}, {"e_number": "3"}]) is True


def test_roman_pinpoints():
    assert mcp_server._strip_erw_prefix("E. VI") == "VI"
    assert mcp_server._strip_erw_prefix("consid. IIIb") == "IIIb"
    assert mcp_server._strip_erw_prefix("E. 2.3") == "2.3"
    assert mcp_server._strip_erw_prefix("Erwägung") == "Erwägung"
    assert sorted(["IX", "V", "IV", "I", "VIa", "II", "X", "VI"], key=mcp_server._e_number_sort_key) == \
        ["I", "II", "IV", "V", "VI", "VIa", "IX", "X"]


MANIFEST_SCHEMA = """
CREATE TABLE decision_representations (
    canonical_decision_id TEXT NOT NULL, member_decision_id TEXT NOT NULL,
    canton TEXT NOT NULL, relation_type TEXT NOT NULL, evidence_method TEXT NOT NULL,
    confidence REAL NOT NULL, date_match INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (canonical_decision_id, member_decision_id), UNIQUE (member_decision_id));
"""


@pytest.fixture()
def vd_manifest(tmp_path, monkeypatch):
    db = tmp_path / "representation_manifest.db"
    conn = sqlite3.connect(db)
    conn.executescript(MANIFEST_SCHEMA)
    conn.executemany("INSERT INTO decision_representations VALUES (?,?,?,?,?,?,?)", [
        ("vd_gerichte_CO06.037601", "vd_gerichte_CO06.037601", "VD", "judgment", "self", 1.0, 1),
        ("vd_gerichte_CO06.037601", "vd_findinfo_25_2015_PHC", "VD", "publication_page",
         "procedure_cross_reference", 0.9, 0),
        ("vd_gerichte_A", "vd_gerichte_A", "VD", "judgment", "self", 1.0, 1),
        ("vd_gerichte_A", "vd_findinfo_A", "VD", "publication_page", "procedure_cross_reference", 0.9, 1),
    ])
    conn.commit()
    conn.close()
    monkeypatch.setattr(mcp_server, "REPRESENTATION_MANIFEST_DB_PATH", db)
    monkeypatch.setattr(mcp_server, "_manifest_warned", False)
    return db


def test_date_disagreeing_link_names_no_canonical(vd_manifest):
    assert mcp_server._representation_info("vd_findinfo_25_2015_PHC") is None
    assert mcp_server._representation_info("vd_gerichte_CO06.037601") is None
    rows = [{"decision_id": "vd_findinfo_25_2015_PHC"}, {"decision_id": "vd_findinfo_A"}]
    mcp_server._attach_canonical_ids(rows)
    assert rows[0]["canonical_decision_id"] == "vd_findinfo_25_2015_PHC" and rows[0]["is_canonical"] is True
    assert rows[1]["canonical_decision_id"] == "vd_gerichte_A" and rows[1]["is_canonical"] is False
    assert mcp_server._representation_info("vd_findinfo_A")["canonical_decision_id"] == "vd_gerichte_A"


def test_ticino_dichiara_e_pronuncia_ends_the_reasoning():
    text = ("considerato,\nin\ndiritto\nche il Tribunale esamina d'ufficio la sua competenza (art. 3 PAmm);\n"
            "che già per questo motivo il reclamo risulta irricevibile;\nvisti\ngli art. 3, 18, 28 PAmm;\n"
            "dichiara e pronuncia:\n1.   Il ricorso è irricevibile.\n"
            "2.La tassa di giustizia è a carico del ricorrente.\n3.   Intimazione a: ...\n")
    s = extract(text, "it", "ti_gerichte_52.1998.30")
    assert s.dispositiv_method == "last_it_line_dichiara"
    assert _nums(s) == ["0"]


def test_number_dot_letter_dot_heading():
    text = ("EN DROIT\n1. Une commination de faillite est un acte sujet à plainte.\n"
            "2.a. La poursuite se continue par voie de faillite lorsque le débiteur est inscrit.\n"
            "2.b. S'agissant d'un débiteur nouvellement inscrit, la règle diffère.\n"
            "PAR CES MOTIFS,\nLA COMMISSION DE SURVEILLANCE\n1. L'admet.\n2. Déclare nulle la commination.\n")
    s = extract(text, "fr", "ge_gerichte_A_4377_2009")
    assert _nums(s) == ["1", "2"]
    assert "2.b." in _para(s, "2") and "L'admet" not in _para(s, "2")


def test_number_dot_letter_dot_is_no_heading_in_a_citation_or_a_prayer():
    text = ("EN DROIT\n1. Les biens sont saisis (DCSO/7/04 consid.\n2.a. du 15 janvier 2004).\n"
            "Rechtsbegehren:\n2.a. Es sei die Beklagte zu verpflichten, Auskunft zu erteilen.\n")
    assert [p["e_number"] for p in parse_erwaegungen_paragraphs(text)] == ["1"]
