"""Zug GVP rows carry their neighbours' yearbook text (2026-12-20).

DecWork (bgs.zg.ch) serves a GVP decision as a page range of the printed
yearbook, whole pages, so a row starts with the end of the entry before and
ends with the start of the entry after (S 2023 6-8 opened with the end of
S 2022 38 and closed with a BGFA regeste). own_gvp_entry keeps the decision's
own entry: from its regeste (widened over its heading) to its signature and
trailer. entry_from_volume completes an entry whose page range is off by an
entry from the volume's other PDFs. Fixtures are cut from the served texts
(HF mirror 475c8cce). Offline.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from scrapers.cantonal import zg_gvp
from scrapers.cantonal.zg_gvp import (
    ZGGVPScraper,
    assemble_pages,
    entry_from_volume,
    gvp_pages,
    own_entry_whole,
    own_gvp_entry,
)

# ── fixtures: printed pages as the extractor returns them ──────────────────

# GVP 2010 (old layout): regeste printed directly under the section heading,
# signature "<body>, <date>" without docket; page number at the page end.
JZ_2010_PREV_TAIL = (
    "Rechtspflege\n"
    "geforderten Kostenvorschusses den von der X. AG momentan prognostizierten\n"
    "Maximalkosten. Aufgrund der beschränkten Kognition der Justizkommission erweist\n"
    "sich die Rüge der Verletzung klarer Prozessvorschriften in diesem Punkt somit als\n"
    "unbegründet. (…)\n"
    "Justizkommission, Zivilrechtliche Kammer, 30. September 2010\n"
)
JZ_2010_OWN = (
    "2. Internationales Zivilprozessrecht\n"
    "§ 43 ZPO. – Der Einleger des Rechtsbehelfs gemäss Art. 36 LugÜ kann nicht zur\n"
    "Sicherstellung der Parteientschädigung im Rechtsbehelfsverfahren verpflichtet\n"
    "werden.\n"
    "Aus den Erwägungen:\n"
    "1. Gemäss § 43 Abs. 1 ZPO kann die Sicherstellung der Parteientschädigung\n"
    "von Amtes wegen oder auf Antrag der Gegenpartei verlangt werden, wenn der\n"
    "Kläger in der Schweiz keinen festen Wohnsitz hat (Urteil des Bundesgerichts\n"
    "5A_409/2008 vom 26. November 2008\n"
    "E. 3.2). Der Schuldner, welcher den Rechtsbehelf gemäss Art. 36 LugÜ einlegt,\n"
    "tut dies nicht, um ein neues Verfahren einzuleiten, sondern nimmt lediglich ein\n"
    "verfassungsmässig garantiertes Verfahrensrecht wahr. Faktisch bleibt er damit\n"
    "Beklagter trotz seiner formellen Stellung als Rechtsmittelkläger. Aus diesem\n"
    "Grund ist das Sicherstellungsgesuch der Beschwerdegegnerin abzuweisen.\n"
    "Justizkommission, Zivilrechtliche Kammer, 24. September 2010\n"
)
JZ_2010_NEXT_HEAD = (
    "3. Schuldbetreibung und Konkurs\n"
    "Art. 80 SchKG. – Ein im Rahmen eines italienischen Zivilprozesses erlassenes\n"
    "Dekret ist ein definitiver Rechtsöffnungstitel.\n"
    "Aus den Erwägungen:\n"
    "1. Die Gesuchstellerin verlangt für ihre Forderung definitive Rechtsöffnung.\n"
)
JZ_2010_REGESTE = (
    "§ 43 ZPO. – Der Einleger des Rechtsbehelfs gemäss Art. 36 LugÜ kann nicht zur "
    "Sicherstellung der Parteientschädigung im Rechtsbehelfsverfahren verpflichtet werden."
)
JZ_2010_TEXT = JZ_2010_PREV_TAIL + JZ_2010_OWN + "295\n\n" + "Rechtspflege\n" + JZ_2010_NEXT_HEAD + "296"

# GVP 2023 (new layout): numbered heading, "Regeste:" label, signature with
# docket in parentheses, a trailer line after it.
S_2023_PREV_TAIL = (
    "III. Strafrecht\n"
    "Urteil des Bundesgerichts 6B_805/2019 vom 6. Juni 2019 E. 1.3.4). Entsprechend\n"
    "kann das Gericht den Entschädigungsspruch der Vorinstanz von Amtes wegen ohne\n"
    "Verletzung von Art. 391 Abs. 2 StPO abändern.\n"
    "Obergericht des Kantons Zug, Strafabteilung, 21. April 2023 (S 2022 38)\n"
)
S_2023_OWN = (
    "2. Jugendstrafrecht\n"
    "2.1 Art. 97 f. StGB, Art. 44 Abs. 3 JStPO, Art. 426 Abs. 1 StPO, Art. 333 Abs. 1\n"
    "StGB\n"
    "Regeste:\n"
    "1. Bei Übergangstätern bestimmt sich die Verfolgungsverjährung für die Taten\n"
    "nach Vollendung des 18. Altersjahres nach Art. 97 f. StGB (E. I.4).\n"
    "Aus den Erwägungen:\n"
    "I.4 Die Beschuldigte beging die ihr vorgeworfenen Taten teils vor und teils nach\n"
    "Vollendung des 18. Altersjahres. Für die Taten nach Vollendung des 18. Altersjahres\n"
    "gilt das Erwachsenenstrafrecht, für die Verfolgungsverjährung Art. 97 f. StGB.\n"
    "Die Kostenauflage erscheint dann als unbillig, wenn sie die Resozialisierung der\n"
    "kostenpflichtigen Person ernsthaft gefährden kann (Urteil des Bundesgerichts\n"
    "6B_610/2014 vom 28. August 2014 E. 3).\n"
    "Obergericht des Kantons Zug, Strafabteilung, 30. August 2023 (S 2023 6-8)\n"
    "Das Urteil ist rechtskräftig.\n"
)
S_2023_NEXT_HEAD = (
    "IV. Rechtspflege\n"
    "1. Anwaltsrecht\n"
    "1.1 Art. 12 lit. a und c BGFA – Interessenkonflikt\n"
    "Regeste:\n"
    "Die Aufsichtskommission über die Rechtsanwältinnen und Rechtsanwälte hat im\n"
    "Disziplinarverfahren nicht die Befugnis, weitere Anordnungen zu treffen (E. 2).\n"
)
S_2023_REGESTE = (
    "1. Bei Übergangstätern bestimmt sich die Verfolgungsverjährung für die Taten nach "
    "Vollendung des 18. Altersjahres nach Art. 97 f. StGB (E. I.4)."
)
S_2023_TEXT = S_2023_PREV_TAIL + S_2023_OWN + S_2023_NEXT_HEAD + "104"


def _cut(text, regeste, date, docket):
    got = own_gvp_entry(text, regeste, date, docket)
    assert got is not None
    start, end, status = got
    return text[start:end].strip(), status


# ── own_gvp_entry ──────────────────────────────────────────────────────────


def test_old_layout_head_and_tail_are_cut():
    own, status = _cut(JZ_2010_TEXT, JZ_2010_REGESTE, "2010-09-24", "JZ 2010 117")
    assert status == "complete"
    assert own == JZ_2010_OWN.strip()
    assert "30. September 2010" not in own and "Art. 80 SchKG" not in own


def test_cited_federal_ruling_at_a_line_end_is_no_signature():
    # "... 5A_409/2008 vom 26. November 2008" ends a line inside the entry
    own, _ = _cut(JZ_2010_TEXT, JZ_2010_REGESTE, "2010-09-24", "JZ 2010 117")
    assert "E. 3.2). Der Schuldner" in own


def test_new_layout_keeps_wrapped_heading_and_trailer():
    own, status = _cut(S_2023_TEXT, S_2023_REGESTE, "2023-08-30", "S 2023 6-8")
    assert status == "complete"
    assert own.startswith("2. Jugendstrafrecht\n2.1 Art. 97 f. StGB")
    assert own.endswith("(S 2023 6-8)\nDas Urteil ist rechtskräftig.")
    assert "S 2022 38" not in own and "BGFA" not in own


def test_wrong_decwork_date_falls_back_to_the_printed_docket():
    # Z1 2023 6: DecWork says 2023-01-07, the yearbook prints 7. November 2023;
    # the page opens with nothing but the previous entry's trailer.
    text = (
        "II. Zivilrecht\n2022 37)\nDas Urteil ist rechtskräftig.\n"
        "2. Vertragsrecht\n"
        "2.1 Keine analoge Anwendung von Art. 418d Abs. 2 Satz 2 OR auf den Subordinationsfranchisingvertrag\n"
        "Regeste:\n"
        "Art. 418d Abs. 2 Satz 2 OR ist auf Subordinationsfranchisingverträge nicht analog anwendbar.\n"
        "Aus dem Sachverhalt:\n"
        + "Die Klägerin hat ein Franchisesystem entwickelt und gibt ihr Geschäftskonzept weiter.\n" * 5
        + "Urteil des Obergerichts des Kantons Zug, I. Zivilabteilung, vom 7. November 2023\n"
        "(Z1 2023 6)\n"
        "Das Urteil ist rechtskräftig.\n"
        "3. Gesellschaftsrecht\n"
        "3.1 Art. 731b OR\n"
        "Regeste:\n"
        "Art. 731b OR – Das Gericht hat bei der Behebung von Organisationsmängeln die Wahl.\n"
        "92"
    )
    regeste = "Art. 418d Abs. 2 Satz 2 OR ist auf Subordinationsfranchisingverträge nicht analog anwendbar."
    own, status = _cut(text, regeste, "2023-01-07", "Z1 2023 6")
    assert status == "complete"
    assert own.startswith("2. Vertragsrecht") and own.endswith("(Z1 2023 6)\nDas Urteil ist rechtskräftig.")


def test_signature_with_appeal_note_and_open_parenthesis():
    text = (
        "Zivilrecht\n"
        "Die Klage ist abzuweisen.\n(Kantonsgericht, 1. Oktober 1997, i.S. S. und S./S. und Konsorten)\n"
        "3. Obligationenrecht\n"
        "Art. 72 OR; Art. 84 OR. – Geldsummenschulden sind durch Zahlung in Landesmünze zu erfüllen.\n"
        "Aus den Erwägungen:\n"
        + "Eine Zahlung in fremder Währung muss der Gläubiger nicht annehmen.\n" * 6
        + "(Kantonsgerichtspräsidium, 31. August 1998, i.S. X-Stiftung/Regierungsrat\n"
        "des Kantons Zug)\n"
        "Art. 257d OR. – Mietrecht, Ausweisung aus einer Familienwohnung.\n"
        "Aus den Erwägungen:\n1. Die Mieterin bestreitet die Kündigung.\n"
    )
    regeste = "Art. 72 OR; Art. 84 OR. – Geldsummenschulden sind durch Zahlung in Landesmünze zu erfüllen."
    own, status = _cut(text, regeste, "1998-08-31", "KG 1998 1")
    assert status == "complete"
    assert own.startswith("3. Obligationenrecht")
    assert own.endswith("i.S. X-Stiftung/Regierungsrat\ndes Kantons Zug)")


def test_entry_alone_is_left_untouched():
    text = JZ_2010_OWN + "295"
    assert own_gvp_entry(text, JZ_2010_REGESTE, "2010-09-24", "JZ 2010 117") is None
    assert own_entry_whole(text, JZ_2010_REGESTE, "2010-09-24", "JZ 2010 117")


def test_own_end_beyond_the_pdf_cuts_the_head_only():
    text = JZ_2010_PREV_TAIL + JZ_2010_OWN.split("Faktisch")[0] + "294"
    start, end, status = own_gvp_entry(text, JZ_2010_REGESTE, "2010-09-24", "JZ 2010 117")
    assert status == "head" and end == len(text)
    assert text[start:].startswith("2. Internationales Zivilprozessrecht")


def test_born_digital_ruling_is_not_cut():
    # 2026 publications: the whole Regierungsrat ruling, with a dated header and
    # a signature block followed by the distribution list.
    text = (
        "Regierungsrat\nSitzung vom 10. März 2026\nBeschwerden\n"
        "Verwaltungsbeschwerde von X. gegen die Verfügung des Kantonalen Sozialamts\n"
        + "A. X. wohnt seit dem 30. März 2022 im Kanton Zug und bezieht Sozialhilfe.\n" * 8
        + "4. Mitteilung an:\n- Beschwerdeführerin X. (A-Post Plus)\n"
        "Zug, 10. März 2026\nRegierungsrat des Kantons Zug\n"
        "Andreas Hostettler Tobias Moser\nLandammann Landschreiber\n"
        "Anmerkung:\nInfolge der Anonymisierung wurden redaktionelle Anpassungen vorgenommen.\n"
    )
    assert own_gvp_entry(text, "", "2026-03-10", "DI 2026-025") is None
    # nor a single-entry extract whose own header precedes the regeste
    ak = (
        "Aufsichtskommission über die\nRechtsanwältinnen und Rechtsanwälte\nAK 2026 3\nArt. 12 lit. a BGFA\n"
        "Die Niederlegung eines Prozessmandats zur Unzeit ohne triftige Gründe erweist sich als\n"
        "Verstoss gegen Art. 12 lit. a BGFA.\n"
        + "1.1 Nach Art. 12 lit. a BGFA haben die Anwälte ihren Beruf sorgfältig auszuüben.\n" * 6
        + "(Aufsichtskommission über die Rechtsanwältinnen und Rechtsanwälte, 10. Juni 2026 (AK 2026 3)"
    )
    regeste = "Art. 12 lit. a BGFA - Die Niederlegung eines Prozessmandats zur Unzeit ohne triftige Gründe"
    assert own_gvp_entry(ak, regeste, "2026-06-10", "AK 2026 3") is None


def test_cid_glyph_text_is_left_alone():
    assert own_gvp_entry("(cid:18)(cid:66)(cid:64)\n" * 50, JZ_2010_REGESTE, "2010-09-24", "JZ 2010 117") is None


def test_regeste_opening_twice_is_no_anchor():
    text = JZ_2010_PREV_TAIL + JZ_2010_OWN + JZ_2010_OWN.replace("24. September", "1. Oktober")
    got = own_gvp_entry(text, JZ_2010_REGESTE, "2010-09-24", "JZ 2010 117")
    assert got is None or got[2] == "tail"


PREV_ENTRY_END = (
    "IV. Rechtspflege\n"
    + "Die Vorinstanz hat die Frist zu Recht angesetzt und das Gesuch behandelt.\n" * 3
    + "Obergericht, II. Zivilabteilung, 5. Januar 2012\n"
)
OWN_ENTRY_BODY = (
    "1.6 Art. 147 ZPO, Art. 223 ZPO\nRegeste:\n"
    "Art. 147 ZPO, Art. 223 ZPO – Nachfristansetzung zur Einreichung einer Gesuchsantwort.\n"
    "Aus den Erwägungen:\n"
    + "Im summarischen Verfahren ist keine Nachfrist anzusetzen, das Gericht entscheidet.\n" * 6
)
OWN_REGESTE = "Art. 147 ZPO, Art. 223 ZPO – Nachfristansetzung zur Einreichung einer Gesuchsantwort."
NEXT_ENTRY = (
    "191\n\nIV. Rechtspflege\n1.7 Art. 158 Abs. 1 lit. b ZPO\nRegeste:\n"
    "Art. 158 Abs. 1 lit. b ZPO – Die vorsorgliche Beweisführung setzt ein schutzwürdiges Interesse voraus.\n"
    "Aus den Erwägungen:\n1. Die Gesuchstellerin verlangt ein Gutachten.\n"
)


def test_dated_appeal_note_is_trailer_and_the_next_entry_is_cut():
    # BZ 2011 98: "Eine am 8. März 2012 dagegen erhobene Beschwerde ..." is the
    # own entry's trailer; the volume recovery once ran on into 1.7 and 1.8.
    text = (
        PREV_ENTRY_END + OWN_ENTRY_BODY
        + "Obergericht, II. Beschwerdeabteilung, 2. Februar 2012\n"
        "Eine am 8. März 2012 dagegen erhobene Beschwerde der Beschwerdeführerin wies\n"
        "das Bundesgericht mit Urteil Nr. 5A_209/2012 vom 28. Juni 2012 ab, soweit es\n"
        "darauf eintrat.\n" + NEXT_ENTRY
    )
    own, status = _cut(text, OWN_REGESTE, "2012-02-02", "BZ 2011 98")
    assert status == "complete"
    assert own.startswith("1.6 Art. 147 ZPO") and own.endswith("darauf eintrat.")


def test_an_end_followed_by_unrecognised_text_is_not_complete():
    # the text after the signature does not open like an entry: it stays, and
    # the entry is not reported complete (entry_from_volume relies on that)
    text = (
        PREV_ENTRY_END + OWN_ENTRY_BODY
        + "Obergericht, II. Beschwerdeabteilung, 2. Februar 2012\n"
        + "Weitere Ausführungen ohne erkennbare Gliederung folgen hier im Text.\n" * 3
    )
    start, end, status = own_gvp_entry(text, OWN_REGESTE, "2012-02-02", "BZ 2011 98")
    assert status == "head" and end == len(text)
    assert text[start:].startswith("1.6 Art. 147 ZPO")


def test_wrapped_signature_and_wrapped_appeal_notes_are_kept_whole():
    sig_wraps = (
        PREV_ENTRY_END + OWN_ENTRY_BODY
        + "Urteil des Strafgerichtes, Berufungskammer, vom 2. Februar 2012 i.S.\n"
        "Staatsanwaltschaft c. F.\n" + NEXT_ENTRY
    )
    own, _ = _cut(sig_wraps, OWN_REGESTE, "2012-02-02", "BK 2011 15")
    assert own.endswith("i.S.\nStaatsanwaltschaft c. F.")
    date_wraps = (
        PREV_ENTRY_END + OWN_ENTRY_BODY
        + "Obergericht, Strafabteilung, 2. Februar 2012\n"
        "Die Beschwerde des Beschuldigten gegen dieses Urteil hat das Bundesgericht am\n"
        "6. November 2012 abgewiesen. Das Urteil ist rechtskräftig.\n209"
    )
    assert own_gvp_entry(date_wraps, OWN_REGESTE, "2012-02-02", "S 2011 30")[1] == len(date_wraps)
    article_wraps = (
        PREV_ENTRY_END + OWN_ENTRY_BODY
        + "Kantonsgerichtspräsidium, 2. Februar 2012\n...\n"
        "Gegen das Urteil des Kantonsgerichtspräsidiums Zug vom 2. Februar 2012\n"
        "erhoben die Kläger Staatsrechtliche Beschwerde wegen Verletzung von Art.\n"
        "9 BV. Das Bundesgericht wies die Beschwerde ab.\n"
        "Aus den Erwägungen des Bundesgerichts:\n3.2 Die Frage der Willkür ist zu prüfen.\n"
    )
    assert own_gvp_entry(article_wraps, OWN_REGESTE, "2012-02-02", "EO 2011 20")[1] == len(article_wraps)


def test_reference_closing_the_regeste_is_no_signature():
    # RR 1998 030: the regeste (printed twice, so no anchor) ends with
    # "(RRB i.S. X. AG vom 20. Oktober 1998)." and "Sachverhalt:" follows
    regeste = ("Konkordat über Massnahmen gegen Missbräuche im Zinswesen, Binnenmarktgesetz. "
               "Das Konkordat findet keine Anwendung auf Geschäftskredite mehr "
               "(RRB i.S. X. AG vom 20. Oktober 1998).")
    text = (
        "Die Kosten trägt die Gemeinde zur Hälfte.\n(RRB, 11. November 1997)\n3. Obligationenrecht\n"
        "Das Konkordat findet keine Anwendung auf Geschäftskredite mehr (RRB i.S. X. AG vom 20. Oktober\n"
        "1998).\nSachverhalt:\n"
        + "A. Der Regierungsrat erteilte der X. AG die Bewilligung zur Kreditvermittlung.\n" * 8
    )
    assert own_gvp_entry(text, regeste, "1998-10-20", "RR 1998 030") is None


def test_next_regeste_is_recognised_past_a_line_break_or_by_its_body():
    own_end = PREV_ENTRY_END + OWN_ENTRY_BODY + "Der Regierungsrat, 2. Februar 2012\n"
    dash_late = own_end + (
        "Nach Abschluss der obligatorischen Schulzeit ist die Zuweisung eines Jugendlichen gestützt\n"
        "auf das Schulgesetz ausgeschlossen – § 5 Abs. 2 SchulG – Die Schulpflicht endet.\n"
        + "Aus den Erwägungen:\n" + "Der Jugendliche hat die Schulpflicht erfüllt.\n" * 3
    )
    own, status = _cut(dash_late, OWN_REGESTE, "2012-02-02", "RR 2011 003")
    assert status == "complete" and own.endswith("Der Regierungsrat, 2. Februar 2012")
    no_dash = own_end + (
        "Würdigung von Zeugenaussagen anhand von wissenschaftlich unterlegten\n"
        "Kriterien, Merkmale für die Unglaubwürdigkeit eines Zeugen.\nAus den Erwägungen:\n215"
    )
    own, status = _cut(no_dash, OWN_REGESTE, "2012-02-02", "OG 2011 34")
    assert status == "complete" and "Zeugenaussagen" not in own


# ── volume reassembly ──────────────────────────────────────────────────────

# BZ 2011 101 (GVP 2012): DecWork's range 187-188 holds the end of the entry
# and the start of the next one; pages 185-186 sit in another decree's PDF.
P185 = ("IV. Rechtspflege\n" + "Die Vorinstanz hat das Novenverbot zu Recht angewendet.\n" * 5
        + "Die Beschwerde ist abzuweisen.\n"
        "Obergericht, II. Beschwerdeabteilung, 2. Februar 2012\n"
        "1.4 Art. 117 ZPO\nRegeste:\n"
        "Art. 117 ZPO – Anspruch auf unentgeltliche Rechtspflege. Kinderunterhaltsbeiträge\n"
        "können dem Elternteil nicht als Einkommen aufgerechnet werden.\n"
        "Aus den Erwägungen:\n2. Der Beschwerdeführer lebt mit zwei Kindern zusammen.\n185")
P186 = ("A Gerichtspraxis\n"
        + "Die Kinderalimente sind zweckgebunden und stehen den Kindern zu.\n" * 4 + "186")
P187 = ("IV. Rechtspflege\n"
        + "Der Gegenpartei ist bei Obsiegen eine Parteientschädigung zu entrichten.\n" * 5
        + "Obergericht, II. Beschwerdeabteilung, 12. April 2012\n187")
P188 = ("A Gerichtspraxis\n1.5 Art. 147 ZPO, Art. 219 ZPO\nRegeste:\n"
        "Art. 147 ZPO – Nachfristansetzung zur Einreichung einer Gesuchsantwort.\n"
        "Aus den Erwägungen:\n1. Die Beschwerdeführerin macht geltend, die Vorinstanz habe geirrt.\n188")
BZ_REGESTE = ("Art. 117 ZPO – Anspruch auf unentgeltliche Rechtspflege. Kinderunterhaltsbeiträge "
              "können dem Elternteil nicht als Einkommen aufgerechnet werden.")


def test_gvp_pages_reads_the_printed_numbers():
    assert [n for n, _ in gvp_pages(P187 + "\n\n" + P188)] == [187, 188]
    # pymupdf order: running head and number first
    assert [n for n, _ in gvp_pages("Rechtspflege\n294\nText der Seite.")] == [294]


def test_entry_from_volume_completes_an_entry_started_in_another_pdf():
    own_pdf = P187 + "\n\n" + P188
    other_pdf = P185 + "\n\n" + P186
    # the own PDF alone: only the tail can be cut, the start is missing
    assert own_gvp_entry(own_pdf, BZ_REGESTE, "2012-04-12", "BZ 2011 101")[2] == "tail"
    pages = assemble_pages([gvp_pages(other_pdf), gvp_pages(own_pdf)])
    got = entry_from_volume(own_pdf, pages, BZ_REGESTE, "2012-04-12", "BZ 2011 101")
    assert got.startswith("1.4 Art. 117 ZPO\nRegeste:")
    assert got.endswith("Obergericht, II. Beschwerdeabteilung, 12. April 2012")
    assert "186" in got and "2. Februar 2012" not in got and "Art. 147 ZPO" not in got


def test_entry_from_volume_refuses_a_gap_or_a_disputed_page():
    own_pdf = P187 + "\n\n" + P188
    # page 186 missing: the entry would lose a page
    pages = assemble_pages([gvp_pages(P185), gvp_pages(own_pdf)])
    assert entry_from_volume(own_pdf, pages, BZ_REGESTE, "2012-04-12", "BZ 2011 101") is None
    # two PDFs disagree on page 186: it is dropped, same result
    pages = assemble_pages([gvp_pages(P185 + "\n\n" + P186), gvp_pages("Ganz anderer Text.\n186"),
                            gvp_pages(own_pdf)])
    assert 186 not in pages
    assert entry_from_volume(own_pdf, pages, BZ_REGESTE, "2012-04-12", "BZ 2011 101") is None


# ── scraper ────────────────────────────────────────────────────────────────


class _Resp:
    def __init__(self, *, content=b"", payload=None, content_type="application/json"):
        self.content, self._payload, self.headers = content, payload, {"Content-Type": content_type}

    def json(self):
        return self._payload


def test_fetch_decision_keeps_the_own_entry(monkeypatch, tmp_path):
    s = ZGGVPScraper(state_dir=tmp_path)

    def fake_get(url, **kw):
        if url.startswith(zg_gvp.PDF_URL + "/"):
            return _Resp(content=b"%PDF", content_type="application/pdf")
        return _Resp(payload={"decree": {"publication_date": "2023-12-31"}})

    monkeypatch.setattr(s, "get", fake_get)
    monkeypatch.setattr(zg_gvp, "extract_pdf_text", lambda b: S_2023_TEXT)
    stub = ZGGVPScraper.stub_from_entry({
        "decree_id": 212, "number": "S 2023 6-8", "decree_date": "2023-08-30",
        "institution_name": "Obergericht, Strafabteilung", "guiding_decree": True,
        "guidance_summary": S_2023_REGESTE,
    })
    d = s.fetch_decision(stub)
    assert d.full_text == S_2023_OWN.strip()
    assert d.regeste == S_2023_REGESTE


# ── repair script ──────────────────────────────────────────────────────────


def test_repair_script_dry_run_apply_and_idempotent(tmp_path):
    sys.path.insert(0, str(REPO / "scripts"))
    import repair_zg_gvp_entries as rep

    base = {"canton": "ZG", "cited_decisions": [], "publication_date": "2012-12-31"}
    rows = [
        {**base, "decision_id": "zg_obergericht_S 2023 6-8", "court": "zg_obergericht",
         "docket_number": "S 2023 6-8", "decision_date": "2023-08-30", "publication_date": "2023-12-31",
         "regeste": S_2023_REGESTE, "full_text": S_2023_TEXT,
         "source_url": "https://bgs.zg.ch/app/de/decrees/212"},
        {**base, "decision_id": "zg_obergericht_BZ 2011 101", "court": "zg_obergericht",
         "docket_number": "BZ 2011 101", "decision_date": "2012-04-12", "regeste": BZ_REGESTE,
         "full_text": P187 + "\n\n" + P188, "source_url": "https://bgs.zg.ch/app/de/decrees/961"},
        {**base, "decision_id": "zg_obergericht_BZ 2011 90", "court": "zg_obergericht",
         "docket_number": "BZ 2011 90", "decision_date": "2012-02-02", "regeste": "",
         "full_text": P185 + "\n\n" + P186, "source_url": "https://bgs.zg.ch/app/de/decrees/960"},
        {**base, "decision_id": "zg_obergericht_Z2 2020 1", "court": "zg_obergericht",
         "docket_number": "Z2 2020 1", "decision_date": "2020-01-01", "regeste": JZ_2010_REGESTE,
         "full_text": JZ_2010_TEXT, "source_url": "https://tribuna.zg.ch/x"},
    ]
    shard = tmp_path / "zg_gvp.jsonl"
    shard.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    before = shard.read_bytes()

    counts = rep.run([shard], apply=False, report_path=tmp_path / "report.jsonl")
    assert shard.read_bytes() == before
    assert counts["sliced"] == 1 and counts["recovered_from_volume"] == 1 and counts["not_gvp"] == 1
    assert counts["sliced_partial_tail"] == 1
    assert len((tmp_path / "report.jsonl").read_text().splitlines()) == 3

    rep.run([shard], apply=True)
    out = [json.loads(line) for line in shard.read_text(encoding="utf-8").splitlines()]
    s23, bz, other, foreign = out
    assert s23["full_text"] == S_2023_OWN.strip()
    trim = s23["text_trim"]
    assert trim["head"] + s23["full_text"] + trim["tail"] == S_2023_TEXT  # exactly reversible
    assert bz["full_text"].startswith("1.4 Art. 117 ZPO") and bz["text_trim"]["original"] == P187 + "\n\n" + P188
    # no regeste: only the side its signature proves is cut
    assert other["full_text"].endswith("2. Februar 2012") and "head" in other["text_trim"]
    assert foreign == rows[3]
    assert {k for k in s23 if s23[k] != rows[0].get(k)} <= {"full_text", "cited_decisions", "text_trim"}
    assert list(tmp_path.glob("zg_gvp.jsonl.bak-zggvp-*"))

    again = rep.run([shard], apply=False)
    assert again["already_done"] == 3 and again["sliced"] == 0 and again["recovered_from_volume"] == 0


def test_docket_parenthesis_closing_on_the_next_page_is_kept():
    # Z2 2022 37 (VPS shard): "... vom 5. Januar 2023 (Z2" / 82 / page break /
    # running head / "2022 37)" / "Das Urteil ist rechtskräftig."
    text = (
        PREV_ENTRY_END + OWN_ENTRY_BODY
        + "Urteil des Obergerichts des Kantons Zug, II. Zivilabteilung, vom 2. Februar 2012 (Z2\n82\n\n"
        "II. Zivilrecht\n2011 37)\nDas Urteil ist rechtskräftig.\n"
        "2. Vertragsrecht\n2.1 Art. 418d OR\nRegeste:\n"
        "Art. 418d OR – Keine analoge Anwendung auf den Franchisevertrag.\n"
        "Aus den Erwägungen:\n1. Die Klägerin verlangt eine Entschädigung.\n83"
    )
    own, status = _cut(text, OWN_REGESTE, "2012-02-02", "Z2 2011 37")
    assert status == "complete"
    assert own.endswith("2011 37)\nDas Urteil ist rechtskräftig.")
    assert "Vertragsrecht" not in own


def test_heading_wrapped_inside_a_parenthesis_is_kept():
    # A 2021 22: "6.2 Steuerrechtliche Amtshilfe (Herausgabe ... von Dritt-" /
    # "parteien an die Steuerbehörde)" / "Regeste:"
    text = (
        "A Gerichtspraxis\n(. . .)\nUrteil des Verwaltungsgerichts vom 13. November 2011, A 2011 6\n"
        "Das Urteil ist rechtskräftig.\n"
        "6.2 Steuerrechtliche Amtshilfe (Herausgabe von Gebäudeversicherungswerten von Dritt-\n"
        "parteien an die Steuerbehörde)\n"
        + OWN_ENTRY_BODY.split("\n", 1)[1]
        + "Urteil des Verwaltungsgerichts vom 2. Februar 2012, A 2011 22\n" + NEXT_ENTRY
    )
    own, status = _cut(text, OWN_REGESTE, "2012-02-02", "A 2011 22")
    assert status == "complete"
    assert own.startswith("6.2 Steuerrechtliche Amtshilfe (Herausgabe")


def test_appeal_note_running_over_a_page_break_onto_a_docket_year_is_kept():
    # AK 2021 16 (VPS shard): "... bestätigt mit Urteil ... des Obergerichts BZ" /
    # 106 / page break / running head / "2022 69 vom 14. September 2022 ..."
    text = (
        PREV_ENTRY_END + OWN_ENTRY_BODY
        + "Aufsichtskommission über die Rechtsanwältinnen und Rechtsanwälte, 23. Mai 2011\n"
        "(AK 2011 16), bestätigt mit Urteil der II. Beschwerdeabteilung des Obergerichts BZ\n106\n\n\n"
        "IV. Rechtspflege\n2012 69 vom 14. September 2012 und mit Urteil des Bundesgerichts 2C_1/2012.\n"
        "2. Strafrechtspflege\n2.1 Art. 9 StPO\nRegeste:\n"
        "Art. 9 StPO – Anklagegrundsatz.\nAus den Erwägungen:\n1. Die Anklage ist zu präzisieren.\n107"
    )
    # DecWork's date is the confirmation date: the printed docket finds the end
    own, status = _cut(text, OWN_REGESTE, "2012-09-14", "AK 2011 16")
    assert status == "complete"
    assert own.endswith("2012 69 vom 14. September 2012 und mit Urteil des Bundesgerichts 2C_1/2012.")
