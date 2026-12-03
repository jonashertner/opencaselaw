#!/usr/bin/env python3
"""Extract Sachverhalt / Erwägungen / Dispositiv from Swiss court decisions.

Federal-first v1: tuned for BGer/BVGer/BStGer/BGE-style structure, with
MKG (Militärkassationsgericht) support added 2026-04-20. Cantonal courts
vary widely — adding court-specific patterns is a follow-up project.

The extracted structure is persisted as a sidecar SQLite (decision_structure.db)
keyed by decision_id, queryable in O(1) and joined to the main FTS5 DB at
query time. Schema is intentionally additive — no changes to the main
Decision model or to bl_gerichte.jsonl-style ingest shards.

This addresses the "Reasoning Error" failure mode (Westlaw 61% per Magesh
et al. 2025) by giving downstream LLMs the operative ruling (Dispositiv)
as a separately queryable field, eliminating holding/dicta confusion.

Usage:
    # Extract for one decision (CLI test)
    python3 extract_decision_structure.py --decision-id bger_5A_42_2026

    # Build full sidecar DB from all federal court JSONL shards
    python3 extract_decision_structure.py --build \\
        --shards bger,bvger,bstger,bge,bpatger,bge_egmr,bge_historical \\
        --output output/decision_structure.db
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

# Run as a script (publish.py's shard path) the repo root is not on sys.path;
# bge_historical_segment lives there.
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from dehyphenate import configured_lexicon, dehyphenate  # noqa: E402

logger = logging.getLogger("extract_decision_structure")


# ---------------------------------------------------------------------------
# Marker patterns — federal-court tuned (BGer/BVGer/BStGer/BGE)
# ---------------------------------------------------------------------------
DISPOSITIV_PATTERNS = {
    "de": [
        (r"Demnach\s+erkennt\s+das\s+Bundesgericht\s*:?", "ranked_de_BGer"),
        (r"Demnach\s+erkennt\s+das\s+Bundesverwaltungsgericht\s*:?", "ranked_de_BVGer"),
        (r"Demnach\s+erkennt\s+das\s+Bundesstrafgericht\s*:?", "ranked_de_BStGer"),
        (r"Demnach\s+erkennt\s+(?:das|die)\s+(?:Bundesgericht|Bundesverwaltungsgericht|Bundesstrafgericht|Bundespatentgericht|Beschwerdekammer|Strafkammer|Anklagekammer|Berufungskammer|I+\.\s+Kammer|Abteilung)[^:\n]*:?", "ranked_de_court"),
        # MKG (Militärkassationsgericht) — separate pattern because its
        # opener is "hat erkannt" (not "erkennt"), with a different verb
        # construction than BGer.
        (r"Das\s+Militärkassationsgericht\s+hat\s+erkannt\s*:?", "ranked_de_MKG"),
        (r"Demnach\s+erkennt\s+(?:der|die)\s+(?:Präsident|Präsidentin|Instruktionsrichter|Einzelrichter|Vizepräsident)[^:\n]*:?", "ranked_de_judge"),
        (r"Demnach\s+(?:verfügt|beschliesst|verfügen|beschliessen)\s+(?:das|der|die)\s+[^:\n]*:?", "ranked_de_verfuegt"),
        (r"Demnach\s+wird\s+(?:erkannt|verfügt|beschlossen)\s*:?", "ranked_de_passive"),
        (r"Aus\s+diesen\s+(?:Gründen|Erwägungen)\s+(?:erkennt|beschliesst|verfügt|ergibt|ist|kann)\b", "fallback_de_aus_gruenden"),
        (r"Demgemäss\s+(?:erkennt|beschliesst|verfügt)\b", "fallback_de_demgemaess"),
        # Cantonal courts head the Dispositiv with a line of its own: "Es wird
        # erkannt:" (Obergericht ZH LF200041), "Das Gericht erkennt:"
        # (Bezirksgericht Zürich CP030032-L). Without it the Erwägungen ran
        # into the Dispositiv and its orders were served as "E. 5", "E. 6"
        # (report 2026-11-30). Taken at its last occurrence: a lower court's
        # Dispositiv quoted in the facts comes earlier.
        (r"^[ \t]*(?:[IVX]+\.[ \t]*)?(?:Es\s+wird\s+(?:erkannt|beschlossen|verfügt)|"
         r"(?:Das|Die)\s+(?:\S+\s+){0,2}?(?:Gericht|Obergericht|Kantonsgericht|Bezirksgericht|"
         r"Einzelgericht|Einzelrichter(?:in)?|Handelsgericht|Verwaltungsgericht|Versicherungsgericht|"
         r"Kassationsgericht|Gerichtspräsidium|Präsidium|Kammer|Rekurskommission|Abteilung)"
         r"\s+(?:erkennt|beschliesst|verfügt|entscheidet))\s*:[ \t]*$", "last_de_line_erkennt"),
    ],
    "fr": [
        (r"Par\s+ces\s+motifs,?\s+le\s+Tribunal\s+(?:fédéral|militaire\s+de\s+cassation|administratif\s+fédéral|pénal\s+fédéral)\s+(?:prononce|ordonne|arrête)\s*:?", "ranked_fr_TF"),
        # MKG FR bare opener — often the only Dispositiv marker in MKG FR.
        (r"Le\s+Tribunal\s+militaire\s+de\s+cassation\s+prononce\s*:?", "ranked_fr_MKG"),
        (r"Par\s+ces\s+motifs,?\s+(?:la\s+Cour|le\s+Président|la\s+Présidente|le\s+Juge\s+instructeur|le\s+Vice-président)[^:\n]*(?:prononce|ordonne|arrête)\s*:?", "ranked_fr_judge"),
        # Also "Par ces motifs,\n\nLA IIe COUR CIVILE" and, glued by the
        # export, "Par\r\nces motifs,LA Ie COUR CIVILE" (Neuchâtel; report
        # 2026-11-30: its orders "1. Rejette la demande." were served as E. 1).
        (r"Par\s+ces\s+motifs\s*,?\s*(?:la|le)\s+(?:[IVX]+(?:e|ème|re)?\s+)?(?:Cour|Tribunal|Président|Présidente|Chambre|Juge)\b",
         "fallback_fr_par_ces_motifs"),
        (r"Par\s+ces\s+motifs\s*[,:]?\s*$", "fallback_fr_bare"),
        (r"par\s+ces\s+motifs,?\s+prononce\s*:?", "fallback_fr_lc_prononce"),
        # The printed BGE of the first volumes: "Le Tribunal fédéral prononce:"
        # on a line of its own, often OCR-damaged ("Le Tribunal fMeral
        # prononce:", "Le Tribunal lederal prononce:", BGE 45 II 527).
        (r"^[ \t]*Le\s+Tribunal(?:\s+\S+){1,2}\s+prononce\s*:?[ \t]*$", "last_fr_line_prononce"),
        # The same line with the verb lost to the scan ("Le Tribunal federal
        # P~'ol1()nt'e :", BGE 45 II 155, report 2026-12-03), taken only where
        # an order "1", "1°" or its OCR "10" opens the next line.
        (r"^[ \t]*Le\s+Tribunal\s+f\S{3,9}\s+[Pp]\S{4,14}\s*:[ \t]*$(?=\s*\n[ \t]*(?:1[0°º]?|I\.?)[ \t]+\S)",
         "last_fr_line_prononce_ocr"),
    ],
    "it": [
        (r"Per\s+questi\s+motivi,?\s+il\s+Tribunale\s+(?:federale|militare\s+di\s+cassazione|amministrativo\s+federale|penale\s+federale)\s+pronuncia\s*:?", "ranked_it_TF"),
        # MKG IT bare opener.
        (r"Il\s+Tribunale\s+militare\s+di\s+cassazione\s+pronuncia\s*:?", "ranked_it_MKG"),
        (r"Per\s+questi\s+motivi,?\s+(?:il\s+)?(?:Presidente|Giudice\s+istruttore|la\s+Corte(?:\s+dei\s+reclami\s+penali)?)[^:\n]*pronuncia\s*:?", "ranked_it_court"),
        (r"Per\s+questi\s+motivi,?\s+il\s+Tribunale\s+federale\b", "fallback_it_TF_loose"),
        (r"Per\s+questi\s+motivi\s*:?\s*$", "fallback_it_bare"),
        # TI Pretura penale short-form decisions close with a bare
        # "decreta:" as the operative marker.
        (r"\bdecreta\s*:", "ranked_it_decreta"),
        # The printed BGE: "Il Tribunale federale pronuncia :" on its own line,
        # "Il" often read as "11" (BGE 44 II 348 served it as "E. 11").
        (r"^[ \t]*(?:Il|I1|1l|11)\s+Tribunale(?:\s+\S+){1,2}\s+pronuncia\s*:?[ \t]*$", "last_it_line_pronuncia"),
        # Ticino courts close the recitals with "dichiara e pronuncia:" (or
        # "pronuncia:", "decide:") on a line of their own; the orders that
        # follow were indexed as Erwägungen (ti_gerichte_52.1998.30).
        (r"^[ \t]*(?:dichiara\s+e\s+pronuncia|pronuncia|decide|dichiara)\s*:[ \t]*$", "last_it_line_dichiara"),
    ],
}

# Dispositiv headings taken at their last occurrence in the text (see the
# patterns above).
_LAST_MATCH_LABELS = {"last_de_line_erkennt", "last_fr_line_prononce", "last_fr_line_prononce_ocr",
                      "last_it_line_pronuncia", "last_it_line_dichiara"}

ERWAEGUNGEN_PATTERNS = {
    "de": [
        (r"Das\s+Bundesgericht\s+zieht\s+in\s+Erwägung\s*:?", "ranked_de_zieht_BGer"),
        (r"Das\s+Bundesverwaltungsgericht\s+zieht\s+in\s+Erwägung\s*:?", "ranked_de_zieht_BVGer"),
        (r"Das\s+Bundesstrafgericht\s+zieht\s+in\s+Erwägung\s*:?", "ranked_de_zieht_BStGer"),
        (r"(?:Das|Die)\s+(?:Beschwerdekammer|Strafkammer|Berufungskammer|Anklagekammer|Abteilung)\s+zieht\s+in\s+Erwägung\s*:?", "ranked_de_zieht_chamber"),
        # MKG uses "hat erwogen" (seen in older Bände) as a less-common opener.
        (r"Das\s+Militärkassationsgericht\s+hat\s+erwogen\s*:?", "ranked_de_MKG_erwogen"),
        # BGE excerpts open with "Aus den Erwägungen:"; the printed volumes
        # before ~1950 with "hat in Erwägung gezogen" / "hat erwogen".
        (r"^\s*Aus\s+den\s+Erwägungen\s*:?\s*$", "ranked_de_BGE_aus_den"),
        (r"(?:hat|haben)\s+(?:in\s+Erwägung\s+gezogen|erwogen)\s*:?", "ranked_de_erwaegung_gezogen"),
        (r"in\s+Erwägung,?\s+dass\b", "ranked_de_in_erwaegung"),
        # SO Obergericht direct texts glue the heading ("zieht die
        # Beschwerdekammer des Obergerichts inErwägung:") — PDF-extraction
        # artifact, so the space in "in Erwägung" must be optional.
        (r"zieht\s+(?:der|die|das)\s+[^:\n]{0,100}?in\s*Erwägung\s*:?",
         "ranked_de_zieht_cantonal"),
        (r"in\s*Erwägung\s*:", "ranked_de_inerwaegung_colon"),
        (r"^\s*Erwägungen\s*:?\s*$", "ranked_de_header"),
        (r"^\s*Erwägung\s*:?\s*$", "ranked_de_singular"),
        # A numbered section heading: "II. Erwägungen" (Kantonsgericht GR ZK1
        # 2015 59, report 2026-11-30: the Rechtsbegehren in the facts were
        # served as E. 3).
        (r"^[ \t]*(?:[IVX]{1,4}|[A-H])\.[ \t]*Erwägungen[ \t]*:?[ \t]*$", "ranked_de_header_numbered"),
    ],
    "fr": [
        # BGE-FR canonical opener — covers 99% of BGE-FR decisions
        (r"Extrait\s+des\s+considérants\s*:?", "ranked_fr_BGE_extrait"),
        # NE direct texts letter-space the heading ("C O N S I D E R A N T
        # en droit"). Require real spaces between letters so ordinary
        # "considérant" prose can never match.
        (r"C\s+O\s+N\s+S\s+I\s+D\s+[EÉ]\s+R\s+A\s+N\s+T(?:\s+en\s+droit)?",
         "ranked_fr_ne_spaced"),
        # Court-specific "considère"
        (r"Le\s+Tribunal\s+(?:fédéral|administratif\s+fédéral|pénal\s+fédéral)\s+considère\s+en\s+(?:droit|fait)\s*:?", "ranked_fr_considere_TF"),
        (r"(?:La\s+Cour|le\s+Tribunal|la\s+Chambre)[^.\n]*considère\s+en\s+(?:droit|fait)\s*:?", "ranked_fr_considere_court"),
        # Looser "considère en (fait et en) droit/fait" — BVGer/BStGer common
        (r"considère\s+en\s+(?:fait\s+et\s+en\s+)?(?:droit|fait)\s*:?", "ranked_fr_considere_loose"),
        # "Considérant en (fait et en) droit/fait" — frequent BGer variant
        (r"Considérant\s+en\s+(?:fait\s+et\s+en\s+)?(?:droit|fait)\s*:?", "ranked_fr_considerant_endroit"),
        # Generic considérant que (older formats)
        (r"\bConsidérant\s+(?:en\s+(?:droit|fait)|que)\b", "ranked_fr_considerant"),
        # Bare headers (covers BGer "Considérant:" alone)
        (r"^\s*Considérant\s*:\s*$", "ranked_fr_bare_header"),
        (r"^\s*Considérants?\s*:?\s*$", "ranked_fr_header"),
        (r"^\s*EN\s+DROIT\s*:?\s*$", "ranked_fr_uppercase"),
        # The printed BGE without accents or OCR-damaged ("Considerant en
        # droit:", "Considerant tn droit:", "Gonsidirant en droit:", BGE 50 II 46,
        # 45 II 527, 78 II 265), and a
        # split "En d roit :" (Vaud CO06.006184). Lines of their own only.
        (r"^[ \t]*[CGO0]onsid\S{1,2}rant\s+[eti]n\s+droit\s*[:;]?[ \t]*$", "ranked_fr_considerant_ocr"),
        (r"^[ \t]*En\s+d\s?roit\s*:?[ \t]*$", "ranked_fr_en_droit_line"),
    ],
    "it": [
        # BGE-IT
        (r"Estratto\s+dei\s+considerandi\s*:?", "ranked_it_BGE_estratto"),
        # Modern Italian BGE excerpts open with "Dai considerandi:".
        (r"^\s*Dai\s+considerandi\s*:?\s*$", "ranked_it_BGE_dai"),
        (r"^\s*Considerandi\s*:?\s*$", "ranked_it_considerandi_header"),
        # Court-specific "considera"
        (r"Il\s+Tribunale\s+(?:federale|amministrativo\s+federale|penale\s+federale)\s+considera\s+in\s+(?:diritto|fatto)\s*:?", "ranked_it_considera_TF"),
        (r"(?:La\s+Corte(?:\s+dei\s+reclami\s+penali)?|Il\s+Tribunale|Il\s+Giudice)[^.\n]*considera\s+in\s+(?:diritto|fatto)\s*:?", "ranked_it_considera_court"),
        # Looser "considera in (fatto e[d] in) diritto/fatto"
        (r"considera\s+in\s+(?:fatto\s+ed?\s+in\s+)?(?:diritto|fatto)\s*:?", "ranked_it_considera_loose"),
        # TI direct texts (Omnis PDF extraction) glue words: "consideratoin
        # diritto:" — the spaces must be optional. Also the participle form
        # "ritenuto in fatto ... considerato in diritto".
        (r"considerato\s*,?\s*in\s*diritto\s*:?", "ranked_it_considerato_glued"),
        # Generic "Considerando in diritto/fatto/che"
        (r"\bConsiderando\s+(?:in\s+(?:diritto|fatto)|che)\b", "ranked_it_considerando"),
        # Headers
        (r"^\s*Considerando\s+in\s+diritto\s*:?\s*$", "ranked_it_header"),
        # Standalone "Diritto:" header (BStGer 247x, BVGer 26x)
        (r"^\s*Diritto\s*:\s*$", "ranked_it_diritto_header"),
        (r"^\s*IN\s+DIRITTO\s*:?\s*$", "ranked_it_uppercase"),
        # OCR of the printed BGE: "Oonsiderando in diritto :", "Considerando
        # in diritio :", "Consideralldo in diritto ;" (BGE 56 I 480, 44 II 348,
        # 52 II 434).
        (r"^[ \t]*[CGO0]onsidera\w{2,4}o\s+in\s+diri\w{2,3}\s*[:;]?[ \t]*$", "ranked_it_considerando_ocr"),
    ],
}

SACHVERHALT_PATTERNS = {
    "de": [
        (r"^\s*Sachverhalt\s*:?\s*$", "ranked_de_header"),
        (r"\bSachverhalt\s*:?\s*\n", "ranked_de_inline"),
        # MKG explicit opener (before A. B. C. narrative).
        (r"Das\s+Militärkassationsgericht\s+hat\s+festgestellt\s*:?", "ranked_de_MKG"),
        (r"^A\.\s*-\s*", "fallback_de_alphabetic"),
    ],
    "fr": [
        (r"^\s*Faits\s*:?\s*$", "ranked_fr_header"),
        (r"\bFaits\s*:?\s*\n", "ranked_fr_inline"),
        (r"Le\s+Tribunal\s+militaire\s+de\s+cassation\s+a\s+constat[éè]\s*:?", "ranked_fr_MKG"),
        (r"^A\.\s*-\s*", "fallback_fr_alphabetic"),
    ],
    "it": [
        (r"^\s*Fatti\s*:?\s*$", "ranked_it_header"),
        (r"\bFatti\s*:?\s*\n", "ranked_it_inline"),
        (r"Il\s+Tribunale\s+militare\s+di\s+cassazione\s+ha\s+constatato\s*:?", "ranked_it_MKG"),
        (r"^A\.\s*-\s*", "fallback_it_alphabetic"),
    ],
}

# Fallback dispositiv: enumerated orders followed by court communication
DISPOSITIV_FALLBACK_RE = re.compile(
    r"(?:^|\n)\s*1\.\s+.{20,800}?(?:^|\n)\s*\d+\.\s+.{10,800}?(?:Lausanne|Bellinzona|Berne|Bern|"
    r"St\.\s*Gallen|Dieses\s+Urteil\s+wird|Le\s+présent\s+(?:arrêt|jugement)|"
    r"La\s+presente\s+(?:sentenza|decisione)|Mitteilung)",
    re.DOTALL | re.MULTILINE,
)

# MKG trailer fallback: MKG decisions (esp. FR/IT) often end with a parenthesised
# trailer "(NNN, <date>, <parties>)" instead of a formal Dispositiv. When no
# other Dispositiv marker fires, use this trailer as the Dispositiv end.
MKG_TRAILER_RE = re.compile(
    r"\(\s*(?:MKG|TMC|TMCa|ATMC|STMC|N(?:r\.?|°)|no\.?)?\s*"
    r"\d{2,4}(?:\.\d+)?(?:\s*(?:/|et|und)\s*\d{2,4}(?:\.\d+)?)*\s*"
    r"(?:,\s*(?:arr[eê]t\s+(?:du|rendu\s+le)\s+|urteil\s+vom\s+|sentenza\s+del\s+|del\s+)?"
    r"|\s+(?:du|del|vom)\s+)"
    r"\d{1,2}\.?\s*[A-Za-zÄÖÜäöüéèàùç]+\.?\s*\d{4}\s*,\s*[^()]{2,200}\)\s*$",
    re.I | re.MULTILINE,
)


@dataclass
class DecisionStructure:
    decision_id: str = ""
    language: str = ""
    sachverhalt: str | None = None
    sachverhalt_method: str | None = None
    erwaegungen: str | None = None
    erwaegungen_method: str | None = None
    erwaegungen_paragraphs: list[dict] = field(default_factory=list)
    dispositiv: str | None = None
    dispositiv_method: str | None = None
    dispositiv_orders: list[str] = field(default_factory=list)


# Erwägungs-paragraph-parser. The Schweizer numbered hierarchy
#   1.       — top-level Erwägung (always with trailing dot)
#   1.1      — sub-Erwägung (BGE-style: NO trailing dot)
#   1.1.     — sub-Erwägung (some courts: WITH trailing dot)
#   1.2.3    — sub-sub
# is the actual citable unit ("BGE 140 III 86 E. 2.3"). Splitting it out
# is the Schweizer equivalent of "extract the holding".
#
# Trailing dot is OPTIONAL: BGEs write "6.1" without it; BGer writes "6.1."
# with it. Both must match. The regex captures everything up to the
# numeric part; the trailing "." (if present) is consumed by the optional
# `\.?` after the capture group.
ERW_PARA_RE = re.compile(
    r"(?m)^[ \t]*(\d+(?:\.\d+){0,3})\.?[ \t]*[\-\u2013\u2014]?[ \t]*(?:$|[\n\r])"
)
ERW_PARA_RE_INLINE = re.compile(
    r"(?m)^[ \t]*(\d+(?:\.\d+){0,3})\.?[ \t]*[\-\u2013\u2014]?[ \t]+(?=\S)"
)


# "4 février 2013" / "3 et 4" at a line start are dates and enumerations in the
# facts, not Erwägung markers (a Geneva ruling was segmented on such a date).
_NOT_A_MARKER_AFTER = re.compile(
    r"(?:(?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre|"
    r"Januar|Februar|März|April|Juni|Juli|August|September|Oktober|November|Dezember|"
    r"gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|dicembre|"
    r"et|und|e|ed|oder|ou|o)\b"
    # Nor the edition of a cited book broken over a line: "5. Auflage, Bern
    # 2002, § 6 N 87" (Bezirksgericht Zürich CP030032-L served it as E. 5).
    r"|(?:Auflage|Aufl\.|[ée]dition|[ée]d\.|edizione|ediz\.))", re.IGNORECASE)
# A bare number (no dot) followed by another figure: "44 11 p. 352" is the
# citation "RO 44 II p. 352" broken over a line (BGE 45 II 527 served it as its
# only Erwägung, "E. 44"; report 2026-11-30). "1. 1.1 Ob die ..." (a heading
# and its first sub-number on one line, BVGer) keeps its dot and stays.
_FIGURE_AFTER_BARE = re.compile(r"\d")

# A top number glued to its first word or to its first letter marker, as some
# exports write it: "1.Selon la jurisprudence", "10.En fonction de" (Neuchâtel),
# "6.a) In Ziffer 3" (Obergericht ZH LF200041), "1.a)\nNach Art. 557"
# (Kantonsgericht GR), "2.a. La poursuite se continue ..." (Geneva; only "a.",
# so "2.b." does not repeat the number). Report 2026-11-30: the real E. 6, 10 and 3h were called
# invalid. The marker ends after the dot; a date ("5.Juli") is excluded.
ERW_PARA_RE_GLUED = re.compile(
    r"(?m)^[ \t]*(\d{1,2})\.(?=[a-z]\)|a\.(?:[ \t]+|[ \t]*\n[ \t]*)(?!Es\s+sei\b)[A-ZÀ-ÖØ-Þ]|[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ’'\x92])")

# Roman top numbers ("I. Le demandeur ...", "III.a) La cause ..."), read only
# when a block has no arabic numbering (Vaud: CO06.006184, 25/2015/PHC).
_ROMAN_TOP_RE = re.compile(
    r"(?m)^[ \t]*([IVX]{1,6})\.(?=[ \t]*(?:\n|$)|[ \t]+\S|[a-z]\))")
_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10}


def _roman_to_int(s: str) -> int | None:
    total, prev = 0, 0
    for ch in reversed(s):
        v = _ROMAN_VALUES.get(ch)
        if v is None:
            return None
        total += -v if v < prev else v
        prev = max(prev, v)
    return total if _int_to_roman(total) == s else None


def _int_to_roman(n: int) -> str:
    out = ""
    for v, r in ((10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            out += r
            n -= v
    return out


# The OCR of the printed BGE reads the ordinals "1°", "2°" as "10", "20"
# (BGE 44 II 348: "10 La questione", "20 A proposito"; its Erwägungen were
# lost and "Il Tribunale federale" became "E. 11"). Historical volumes only.
# The scan may also set the degree sign apart ("1 ° La competence", BGE 13 I 378).
_OCR_ORDINAL_RE = re.compile(r"(?m)^[ \t]*([1-9])(?:[0°º]|[ \t][°º])[ \t]+(?=[A-ZÄÖÜÉÈÀ«\"(])")
# Nor, where no-break spaces are read as heading spaces, a range of days
# ("8.\u00a0bis\u00a016.\u00a0Januar\u00a02019: 9 Tage", St. Gallen).
_RANGE_AFTER = re.compile(r"(?:bis|au|al)\s+\d", re.IGNORECASE)


# A top-level number written as a heading: "4.", "3 - ..." or, in Ticino
# exports, "1\n.\u00a0 Il ..." (the dot on the next line). Not "4 Verwahrt das
# Amt ..." (a quoted statute's paragraph number), "10000" (a table cell) or
# "10.–" over another figure (an amount in a table). "2.-\nAux termes ..." is
# the heading form of the older French BGE.
_TOP_HEADING_FORM = re.compile(
    r"[ \t]*\d+(?:\.(?!\d|[ \t]*[\-\u2013\u2014\u0096]+[ \t]*\n[ \t]*\d)"
    r"|[ \t]*[\-\u2013\u2014](?=[ \t])|[ \t\u00a0]*\n[ \t\u00a0]*\.(?!\d))")


# Runs of no-break, typographic or zero-width spaces. A run that pads a number
# out ("2.\u00a0\u00a0\u00a0\u00a0 Vorladungen", Obergericht TG RBOG 2012 Nr. 9,
# report 2026-10-24) or ends its line ("6.\u00a0\u200b\nDarlehen", St. Gallen)
# is the space after a heading number. A single no-break space before a word
# glues the number to it, which is no heading: "5\u00a0% seit",
# "8.\u00a0Schuljahr", "0.8\u00a0Gewichtspromille" (Glarus).
_ODD_SPACE_RUN = re.compile(r"[\u00a0\u2002-\u200b\u202f\u205f]+")


def _plain_heading_spaces(text: str) -> str:
    """``text`` with every padding run of odd spaces made plain, offset for
    offset, so the heading patterns' "[ \\t]" read it."""
    def plain(m: re.Match) -> str:
        nxt = text[m.end():m.end() + 1]
        if len(m.group()) == 1 and m.group() != "\u200b" and nxt and not nxt.isspace():
            return m.group()
        return " " * len(m.group())
    return _ODD_SPACE_RUN.sub(plain, text)

# The page counter of a PDF export, "6 - 8" or "6/8" on its own line. It read
# as an "E. 6" heading and cut Gericht AI K 7-2021 E. 1.5 at the page turn
# (report 2026-10-24).
_PAGE_OF_PAGES_LINE = re.compile(r"[ \t]*(\d{1,3})[ \t]*[-\u2013/][ \t]*(\d{1,3})[ \t]*(?:\n|$)")


def _is_page_of_pages(text: str, pos: int) -> bool:
    m = _PAGE_OF_PAGES_LINE.match(text, pos)
    return bool(m) and 0 < int(m.group(1)) <= int(m.group(2))


def _erw_candidates(text: str, plain_spaces: bool = False) -> list[tuple[int, int, str]]:
    seen = {}
    if plain_spaces:
        text = _plain_heading_spaces(text)
    for pat in (ERW_PARA_RE, ERW_PARA_RE_INLINE, ERW_PARA_RE_GLUED):
        for m in pat.finditer(text):
            if pat is not ERW_PARA_RE and "." not in m.group(1) and _NOT_A_MARKER_AFTER.match(text[m.end():m.end() + 12]):
                continue
            if (pat is ERW_PARA_RE_GLUED and text.startswith("a.", m.end())
                    and _ABBREV_BEFORE.search(text[:m.start()].rstrip("\n").rsplit("\n", 1)[-1])):
                continue   # "consid.\n2.a. du 15 janvier 2004": a citation broken over a line
            if (pat is ERW_PARA_RE_INLINE and "." not in m.group(1)
                    and "." not in text[m.start():m.end()] and _FIGURE_AFTER_BARE.match(text, m.end())):
                continue
            if plain_spaces and pat is ERW_PARA_RE_INLINE and _RANGE_AFTER.match(text, m.end()):
                continue
            if _is_page_of_pages(text, m.start()):
                continue
            seen.setdefault(m.start(), (m.end(), m.group(1)))
    out = sorted([(s, e, n) for s, (e, n) in seen.items()])
    # When the block writes its top level as headings ("4.", "5."), a bare top
    # number is running text: the paragraph numbers of a quoted statute ("2 Die
    # Gebühr ..."), table cells ("10000", "10"), page numbers of a PDF export
    # and a page turn mid-sentence ("et\nBGE 142 III 521 S. 532\n6 par. 1
    # CEDH"). Report 2026-10-20: BGE 99 III 71 served its E. 5 reasoning as an
    # "E. 10", BGE 142 III 521 an "E. 6". A bare number whose next candidate is
    # its own sub-number ("2\n2.1 Il convient ...", Vaud) stays a heading, and
    # so does a "1" that opens the block ("1\nL'art. 129 ...", then "2.").
    headed = {n for s, _, n in out if "." not in n and _TOP_HEADING_FORM.match(text, s)}
    if len(headed) >= 2:
        out = [(s, e, n) for i, (s, e, n) in enumerate(out)
               if "." in n or _TOP_HEADING_FORM.match(text, s)
               or (i + 1 < len(out) and out[i + 1][2].startswith(n + "."))
               or (i == 0 and n == "1")]
    return out


def _e_key(e_num: str) -> tuple[int, ...]:
    return tuple(int(x) for x in e_num.split("."))


def _validate_erw_run(markers: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    """One greedy monotone run over the markers (the pre-2026-09 validator, plus:
    a sub-number whose parent line is missing opens its parent implicitly when
    it starts the block or continues the numbering — BGE excerpts begin at
    "4.1" without a "4." line)."""
    out = []
    seen_paths = set()
    last_top = 0
    for start, end, e_num in markers:
        depth = e_num.count(".") + 1
        first_n = int(e_num.split(".")[0])
        if depth == 1:
            if first_n > 50: continue
            if first_n < last_top: continue
            if first_n > last_top + 5 and last_top > 0: continue
            out.append((start, end, e_num))
            seen_paths.add(e_num)
            last_top = first_n
        else:
            parent = ".".join(e_num.split(".")[:-1])
            last_subnum = int(e_num.split(".")[-1])
            if last_subnum > 30: continue
            if parent not in seen_paths:
                # implicit parent: only when it starts the block or advances
                # the numbering by at most the usual step
                if first_n > 50 or first_n < last_top or (last_top and first_n > last_top + 5):
                    continue
                if out and first_n == last_top and parent.count(".") == 0 and any(p.startswith(parent + ".") for p in seen_paths):
                    pass  # sibling under an implicit parent already opened
                elif out and first_n == last_top:
                    # A missing intermediate level under the open top number:
                    # the excerpt prints "6." then "6.3.2" (BGE 140 III 312) or
                    # "4." then "4.3.1" (BGE 146 III 290). Taken when an
                    # ancestor is open and the number advances the sequence;
                    # dropping it left E. 6 / E. 4 as one block and cite
                    # called the Regeste's own pinpoint invalid.
                    anc = parent.split(".")
                    if not (any(".".join(anc[:i]) in seen_paths for i in range(1, len(anc)))
                            and _e_key(e_num) > _e_key(out[-1][2])):
                        continue
                parts = parent.split(".")
                for i in range(1, len(parts) + 1):
                    seen_paths.add(".".join(parts[:i]))
                last_top = first_n
            out.append((start, end, e_num))
            seen_paths.add(e_num)
    return out


def _validate_erw_sequence(markers: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    """Drop spurious matches (e.g. '140' from a 'BGE 140 III 86' citation).

    Keeps the longest monotone run: a running case number ("12.") or a page
    number before the real "1." in an OCR'd volume must not swallow the whole
    sequence, so every top-level "1" (and the first marker) starts a candidate
    run and the longest wins."""
    if not markers:
        return []
    starts = [0] + [i for i, (_, _, n) in enumerate(markers) if i and n.split(".")[0] == "1"]
    best: list[tuple[int, int, str]] = []
    for i in starts[:12]:
        run = _validate_erw_run(markers[i:])
        if len(run) > len(best):
            best = run
    return best


# A top-level number whose punctuation the OCR of an old printed volume
# mangled: "4 .. -", "2, -", "3: -", "4.. Die", "6 . .-: Auf". ERW_PARA_RE takes
# one dot and one dash; these fail it, so the Erwägung ran on inside the
# previous one (report 2026-11-27, BGE 55 II 235: E. 4 served under E. 3;
# 119 BGE rulings, volumes 20-95). At least two punctuation marks, then the
# line ends or a sentence starts. Admitted only where the sequence already
# found expects it (see _admit_ocr_tops).
_OCR_TOP_RE = re.compile(
    r"(?m)^[ \t]*(\d{1,2})[ \t]*([.,:;'`´\-–—_·•°º][ \t.,:;'`´\-–—_·•°º]*?)"
    r"[ \t]*(?:$|[ \t](?=[A-ZÄÖÜÉÈÀ«\"(]))")


# What may stand before a heading: the end of a sentence or of a block. Not a
# number ("vom 2\n5. Juli", "Fr. 4 '17\n4.-.") or an abbreviation that a
# citation or amount continues after ("consid.\n4.; STF", "fr.\n50.--.").
_SENTENCE_END = re.compile(r"[.:!?)\]»\"“”'][ \t]*$")
_ABBREV_BEFORE = re.compile(
    r"(?:^|[\s(])(?:consid|Erw|E|Fr|fr|CHF|S|p|pag|Art|art|al|cpv|n|N|Nr|no|lit|let|Abs|Ziff|"
    r"vgl|cf|cfr|ATF|BGE|DTF|act|Urk|doc|ch|cif|cifra|Bd|vol)\.[ \t]*$")
# The line after a standalone marker opens a sentence; the scan may put a
# speck or a quote before it ("·Die Vorinstanz", "'Wenn man").
_NEXT_LINE_OPENS = re.compile(r"[ \t]*\n\s*[·•'`´‘’]?[ \t]*[A-ZÄÖÜÉÈÀÂÎÔ«\"(]")
_DOTS_ONLY = re.compile(r"[\s.·•:,]+")
# What follows the omission mark of the last Erwägungen: the dispositive or
# the volume's next section ("Demnach erkennt", "Il Tribunale federale
# pronuncia", "IV. ORGANISATION DER BUNDESRECHTSPFLEGE").
_AFTER_OMISSION = re.compile(
    r"[ \t]*\n\s*(?:Demnach|Par ces motifs|Per (?:questi|i quali) motivi|Il Tribunale federale|"
    r"Le Tribunal f[ée]d[ée]ral|Das Bundesgericht|Dispositiv|[IVX]+\.\s)")


def _ocr_top_context_ok(text: str, m: re.Match, valid_starts: set, lenient: bool) -> bool:
    """``lenient`` (historical BGE volumes): a running head or page number of
    the scan may stand right above the heading, and a line may open with a
    date ("1. Januar 1912"), so neither the line before nor a list above is
    judged there."""
    if text.startswith(".--", m.start(2)):          # "50.--": an amount
        return False
    n = int(m.group(1))
    rest = text[m.end(2):m.end(2) + 3].lstrip(" \t")
    standalone = not rest or rest.startswith("\n")
    # "5 ..........." on its own line above the dispositive or the next
    # section is the printed mark of an omitted Erwägung.
    if standalone and _DOTS_ONLY.fullmatch(m.group(2)):
        if _AFTER_OMISSION.match(text, m.end(2)):
            return False
        # Nor when only a running head or the printer's line follows before
        # the next heading ("2 ..\nSchuldbetreibungs- und Konkursrecht. N° 28.
        # 105\n3. -", "5 ....\nIMPRIMERIES REUNIES S. A., LAUSANNE").
        nxt = min([s for s in valid_starts if s > m.end(2)] or [len(text)])
        if len(re.sub(r"\s", "", text[m.end(2):nxt])) < 200:
            return False
    if not lenient:
        # A list the text quotes ("1 - Aufschiebende Wirkung …", "2.- Nel
        # caso …") numbers its items like headings: an item N-1 just above
        # that is not itself a heading of the sequence makes this item N.
        window_from = max(0, m.start() - 800)
        for li in re.finditer(rf"(?m)^[ \t]*[\"«„“]?[ \t]*{n - 1}[ \t]*[.,:;\-–—)]",
                              text[window_from:m.start()]):
            if window_from + li.start() not in valid_starts:
                return False
        prev = text[:m.start()].rstrip("\n")
        line = prev[prev.rfind("\n") + 1:]
        if line.strip() and (not _SENTENCE_END.search(line) or _ABBREV_BEFORE.search(line)):
            return False
    if standalone:                                    # a sentence must follow
        return bool(_NEXT_LINE_OPENS.match(text, m.end(2)))
    return True


def _admit_ocr_tops(text: str, valid: list[tuple[int, int, str]],
                    bounds: list[int], lenient: bool = False) -> list[tuple[int, int, str]]:
    """Add OCR-damaged top-level markers to a validated sequence: number N is
    taken only where the last marker before it belongs to E. N-1 and the next
    marker (if any) to a higher top number, no E. N exists yet, and the
    context reads as a heading (_ocr_top_context_ok)."""
    if not valid:
        return valid
    tops = {n.split(".")[0] for _, _, n in valid}
    out = list(valid)
    for m in _OCR_TOP_RE.finditer(text):
        n, junk = m.group(1), m.group(2)
        if n in tops or len(re.sub(r"\s", "", junk)) < 2 or n == "0":
            continue
        if not _ocr_top_context_ok(text, m, {v[0] for v in out}, lenient):
            continue
        if any(text.rfind("\n", 0, b) + 1 == m.start() for b in bounds):
            continue
        before = [v for v in out if v[0] < m.start()]
        after = [v for v in out if v[0] > m.start()]
        if not before or not before[-1][2].split(".")[0].isdigit():
            continue
        if int(before[-1][2].split(".")[0]) != int(n) - 1:
            continue
        nxt = after[0][2].split(".")[0] if after else None
        if nxt is not None and (not nxt.isdigit() or int(nxt) <= int(n)):
            continue
        end = m.end(2)
        out.append((m.start(), end, n))
        out.sort()
        tops.add(n)
    return out


def _sequence_from(found: list[tuple[int, int, int, str]]) -> list[tuple[int, int, str]]:
    """The run 1, 2, 3, ... (each next value the last + 1) from ``found``
    = (start, end, value, label) in text order, starting at the first 1.
    A value out of step is skipped, so a quoted "II." in a conclusion list
    after "IV." does not cut the run."""
    out: list[tuple[int, int, str]] = []
    want = 1
    for start, end, value, label in found:
        if value == want:
            out.append((start, end, label))
            want += 1
    return out


def _roman_tops(text: str, bounds: list[int]) -> list[tuple[int, int, str]]:
    """Roman top numbers I., II., ... as a sequence of at least two, before
    any ruling bound. The e_number is the roman numeral itself ("VI")."""
    limit = bounds[0] if bounds else len(text)
    found = []
    for m in _ROMAN_TOP_RE.finditer(text, 0, limit):
        value = _roman_to_int(m.group(1))
        if value:
            found.append((m.start(), m.end(), value, m.group(1)))
    run = _sequence_from(found)
    return run if len(run) >= 2 else []


# What opens the reasoning in the printed volumes, OCR-damaged as it may be
# ("considi!rant en droit", "con.~iderant en droit", "Premessi in fatto ed in
# diritto i seguenti ragionamenti", "Au fond:", "Sul merito:").
_ORDINAL_INTRO = re.compile(
    r"consid|en\s+d\s?roit|ragionament|in\s+diritto|considerand|au\s+fond|"
    r"(?:sul|nel)\s+merito|erw[äa]g|in\s+rechtlicher", re.IGNORECASE)
_MONTH_AFTER = re.compile(
    r"(?:janv|f[ée]vr|mars|avril|mai\b|juin|juil|ao[uû]t|sept|oct|nov|d[ée]c|"
    r"genn|febb|marzo|aprile|maggio|giugno|luglio|agosto|sett|ott|dic|"
    r"Jan|Feb|M[äa]rz|April|Mai\b|Juni|Juli|Aug|Okt|Dez)", re.IGNORECASE)
# Ordinal Erwägungen hold reasoning: a run whose items are all shorter is the
# orders of a Dispositiv the block ran into (report 2026-12-03, BGE 45 II 155:
# "10 La requete des parties ... est ecartee.", 76 and 99 chars). Single items
# may be short ("1° Omissis.", BGE 44 II 348's E. 1 of 192 chars).
_ORDINAL_MIN_PARAGRAPH = 200
# Items that open "Que ...", "Qu'...", "Che ...", "Sia ..." are what a party
# asked for ("1 ° Que la Compagnie ... doit lui fournir un passage", BGE 7 I 264).
_CONCLUSION_ITEM = re.compile(r"(?:Que\b|Qu['’]|Che\b|Sia\b)")


def _ordinal_tops(text: str, bounds: list[int]) -> list[tuple[int, int, str]]:
    """The ordinals 1°, 2°, ... (OCR "10", "20") as Erwägungen. The run must
    begin where the reasoning begins: at the start of the block or within the
    three lines after an opener such as "considérant en droit" or
    "ragionamenti". Otherwise the 1° opens the orders of a Dispositiv the block
    ran into, the conclusions a party asked for ("conclut a ce qu'il lui plaise
    prononcer : 10 Que ...") or a list ("ses ouvrages d'art ci-apres enumeres :
    1° Le pont ..."). Report 2026-12-03, BGE 45 II 155: its Dispositiv items
    displaced the real E. 1 and E. 2."""
    limit = bounds[0] if bounds else len(text)
    found = [(m.start(), m.end(), int(m.group(1)), m.group(1))
             for m in _OCR_ORDINAL_RE.finditer(text, 0, limit)
             if not _MONTH_AFTER.match(text, m.end())]
    for i, (start, _, value, _) in enumerate(found):
        if value != 1:
            continue
        before = text[:start]
        if re.sub(r"[\s:;.,\-\u2013\u2014]", "", before):   # not just the heading's colon
            lines = [ln for ln in before[-400:].split("\n") if ln.strip()][-3:]
            if not _ORDINAL_INTRO.search(" ".join(lines)):
                continue
        run = _sequence_from(found[i:])
        if len(run) < 2:
            continue
        starts = [s for s, _, _ in run] + [limit]
        if max(starts[k + 1] - starts[k] for k in range(len(run))) < _ORDINAL_MIN_PARAGRAPH:
            continue
        if 2 * sum(bool(_CONCLUSION_ITEM.match(text, e)) for _, e, _ in run) >= len(run):
            continue
        return run
    return []


def parse_erwaegungen_paragraphs(erw_text: str, ruling_bounds: bool = False,
                                 plain_spaces: bool = False) -> list[dict]:
    """Parse Erwägungen into list of {e_number, depth, parent, text}.

    ``ruling_bounds`` (historical BGE, volumes 1-79): the text may run into the
    next ruling of the volume ("23. Auszug aus dem Urteil des Kassationshofes
    vom 30. Mai 1952 i. S. ..."). Such a heading is never an Erwägung number —
    BGE 78 IV 83 served No 23's head as its "Erwägung 23" — and no paragraph
    runs past it."""
    if not erw_text:
        return []
    candidates = _erw_candidates(erw_text, plain_spaces)
    bounds: list[int] = []
    if ruling_bounds:
        from bge_historical_segment import ruling_headers
        bounds = [h.pos for h in ruling_headers(erw_text)]
        if bounds:
            def _line_start(pos: int) -> int:
                return erw_text.rfind("\n", 0, pos) + 1
            heads = {_line_start(b) for b in bounds}
            candidates = [c for c in candidates if _line_start(c[0]) not in heads]
    valid = _admit_ocr_tops(erw_text, _validate_erw_sequence(candidates), bounds, lenient=ruling_bounds)
    if ruling_bounds:
        ordinal = _ordinal_tops(erw_text, bounds)
        if len(ordinal) >= 2 and len(ordinal) >= len({n.split(".")[0] for _, _, n in valid}):
            valid = ordinal
    roman = _roman_tops(erw_text, bounds)
    arabic_tops = {n.split(".")[0] for _, _, n in valid}
    # Roman numbering wins where the block has no arabic one, or where the
    # arabic markers are a stray few against a longer roman run (CO06.006184:
    # I. to IX. with one quoted "6." inside).
    if roman and (not arabic_tops or (len(roman) >= 3 and len(roman) > 2 * len(arabic_tops))):
        valid = roman
    if not valid:
        # Fallback: whole text as single anonymous paragraph
        body = erw_text[:bounds[0]] if bounds else erw_text
        return [{"e_number": "0", "depth": 0, "parent": None, "text": body.strip()}]
    paragraphs = []
    for i, (m_start, m_end, e_num) in enumerate(valid):
        next_start = valid[i + 1][0] if i + 1 < len(valid) else len(erw_text)
        next_start = min([next_start] + [b for b in bounds if b > m_start])
        body = erw_text[m_end:next_start].strip()
        if not body:
            continue
        depth = e_num.count(".") + 1
        paragraphs.append({
            "e_number": e_num,
            "depth": depth,
            "parent": ".".join(e_num.split(".")[:-1]) if e_num.count(".") else None,
            "text": body,
        })
        paragraphs.extend(_lettered_units(e_num, depth, body, plain_spaces))
    return paragraphs


# A letter marker at a line start, or a double-letter marker right after a
# single-letter one on the same line ("c) aa) Erstens ...").
_LETTER_MARK_RE = re.compile(r"(?m)(?:^[ \t]*|(?<=\) ))([a-z]{1,2})\)(?:[ \t]+|[ \t]*\n[ \t]*)(?=\S)")


def _lettered_units(parent_num: str, parent_depth: int, body: str,
                    plain_spaces: bool = False) -> list[dict]:
    """Old-style lettered sub-Erwägungen ("a) ...", "b) ...", "aa) ...") at line
    starts inside a numbered paragraph become their own citable units: "2a",
    "2b", and "3c/aa" for a double-letter run under a letter. Only an ordered
    run that begins with "a)" (or "aa)") counts, so a stray "a)" in prose
    never splits a paragraph. The parent keeps its complete text."""
    marks = [(m.start(), m.end(), m.group(1))
             for m in _LETTER_MARK_RE.finditer(_plain_heading_spaces(body) if plain_spaces else body)]
    if not marks:
        return []
    singles = [(s, e, l) for s, e, l in marks if len(l) == 1]
    doubles = [(s, e, l) for s, e, l in marks if len(l) == 2]
    units: list[dict] = []
    def ordered(run, letters):
        return bool(run) and [l for _, _, l in run][:len(letters)] == letters[:len(run)]
    alphabet = [chr(c) for c in range(ord("a"), ord("z") + 1)]
    if singles and ordered(singles, alphabet):
        for i, (s, e, letter) in enumerate(singles):
            nxt = singles[i + 1][0] if i + 1 < len(singles) else len(body)
            text = body[e:nxt].strip()
            if not text:
                continue
            number = f"{parent_num}{letter}"
            units.append({"e_number": number, "depth": parent_depth + 1, "parent": parent_num, "text": text})
            inner = [(ds - e, de - e, dl) for ds, de, dl in doubles if e <= ds < nxt]
            if inner and ordered(inner, [c * 2 for c in alphabet]):
                for j, (ds, de, dl) in enumerate(inner):
                    dn = inner[j + 1][0] if j + 1 < len(inner) else len(text)
                    sub = text[de:dn].strip()
                    if sub:
                        units.append({"e_number": f"{number}/{dl}", "depth": parent_depth + 2, "parent": number, "text": sub})
    elif doubles and ordered(doubles, [c * 2 for c in alphabet]):
        for j, (ds, de, dl) in enumerate(doubles):
            dn = doubles[j + 1][0] if j + 1 < len(doubles) else len(body)
            sub = body[de:dn].strip()
            if sub:
                units.append({"e_number": f"{parent_num}{dl}", "depth": parent_depth + 1, "parent": parent_num, "text": sub})
    return units


def _find(text: str, patterns: dict, lang: str) -> tuple[int | None, int | None, str | None]:
    for pat, label in patterns.get(lang, []):
        if label in _LAST_MATCH_LABELS:
            m = None
            for m in re.finditer(pat, text, flags=re.MULTILINE | re.IGNORECASE):
                pass
        else:
            m = re.search(pat, text, flags=re.MULTILINE | re.IGNORECASE)
        if m:
            return m.start(), m.end(), label
    return None, None, None


# Openers that also occur in running text: "3.1 Das Obergericht hat erwogen,
# gemäss ..." quotes the lower court, and "in Erwägung, dass" is a common
# phrase. They outrank the bare "Erwägungen:" heading so the old printed
# volumes, which have no such heading, are read correctly. When the text does
# carry a heading line before such a match, the heading opens the reasoning.
# Report 2026-11-23, BGer 5A_297/2012: "hat erwogen" in E. 3.1 won over the
# "Erwägungen:" line, so E. 1.1 to 3.1 were cut off and cite called E. 2.3
# nonexistent.
_PROSE_PRONE_OPENERS = {"ranked_de_erwaegung_gezogen", "ranked_de_in_erwaegung"}


def _find_erwaegungen(text: str, lang: str) -> tuple[int | None, int | None, str | None]:
    start, end, label = _find(text, ERWAEGUNGEN_PATTERNS, lang)
    if label == "ranked_fr_considerant" and text[start:start + 1].islower():
        # "considérant que le demandeur a comparu ..." in the preamble of a
        # Vaud judgment is procedure, not the reasoning, which opens later
        # under "En droit :" (CO06.006184, report 2026-11-30: the facts were
        # served as E. 1 to 15). A heading line after it opens the reasoning.
        for pat, head_label in ERWAEGUNGEN_PATTERNS.get(lang, []):
            if not pat.startswith(("^", r"^[ \t]")):
                continue
            m = re.search(pat, text[end:], flags=re.MULTILINE | re.IGNORECASE)
            if m:
                return end + m.start(), end + m.end(), head_label
        return start, end, label
    if label not in _PROSE_PRONE_OPENERS:
        return start, end, label
    for pat, head_label in ERWAEGUNGEN_PATTERNS.get(lang, []):
        if not pat.startswith("^"):
            continue
        m = re.search(pat, text[:start], flags=re.MULTILINE | re.IGNORECASE)
        if m:
            return m.start(), m.end(), head_label
    return start, end, label


def _split_dispositiv_orders(disp_text: str, ordinals: bool = False) -> list[str]:
    """``ordinals`` (historical BGE): orders numbered 1°, 2° (OCR "10", "20")
    are split too, where no "1." numbering is found."""
    items = []
    matches = list(re.finditer(r"(?:^|\n)\s*(\d+)\.\s+", disp_text))
    if not matches and ordinals:
        found = [(m.start(), m.end(), int(m.group(1)), m.group(1))
                 for m in _OCR_ORDINAL_RE.finditer(disp_text)]
        run = _sequence_from(found)
        if len(run) >= 2:
            bounds = [s for s, _, _ in run] + [len(disp_text)]
            return [disp_text[e:bounds[k + 1]].strip() for k, (_, e, _) in enumerate(run)]
    if not matches:
        return [disp_text.strip()] if disp_text.strip() else []
    for i, m in enumerate(matches):
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(disp_text)
        body = disp_text[start:end].strip()
        if i == len(matches) - 1:
            cut_re = re.search(
                r"\n\s*(Lausanne|Bellinzona|Berne|Bern|St\.\s*Gallen|"
                r"Im\s+Namen|Au\s+nom|In\s+nome|Dieses\s+Urteil\s+wird|"
                r"La\s+greffière|Le\s+greffier|Le\s+Président|Der\s+Präsident|Il\s+Presidente)",
                body,
            )
            if cut_re:
                body = body[: cut_re.start()].strip()
        if body:
            items.append(body)
    return items


# Strasbourg judgments are not Swiss decisions and must never be run through
# these patterns.
#
# The `lang not in DISPOSITIV_PATTERNS -> lang = "de"` fallback below was
# written when every decision in the corpus was DE/FR/IT. An ECtHR judgment
# reaching it is parsed with SWISS GERMAN markers, and the result is not empty
# — it is wrong. Measured 2026-08-26 on production rows:
#
#   * English judgments (48% of the ECtHR corpus) yield no Sachverhalt, no
#     Dispositiv, and an Erwägungen block whose paragraph numbers COLLIDE —
#     e_numbers ['1','1','2','2'], where one '2' is the Court's § 2 and the
#     other an operative order. `erwaegungen_paragraph` is keyed
#     (decision_id, e_number), so one of each pair is silently overwritten.
#   * French ones fail worse, because they look right:
#     cite('ecthr_chamber_15783_21', pinpoint='3') returned
#     "EGMR A.R.E. c. GRÈCE ... § 3" over text that is the Court's §§ 174ff.
#     A correctly-formatted citation string pointing at the wrong paragraph
#     is precisely what invariant R1/R2 exists to prevent.
#
# Returning an empty structure is honest degradation: get_decision_structure
# and find_relevant_erwaegung report nothing for these rows and cite() offers
# no pinpoint, while full text, regeste, search and citation strings are
# unaffected.
#
# A real ECtHR extractor is a separate piece of work, not a pattern to bolt on
# here. Strasbourg structure is genuinely different — PROCEDURE / THE FACTS /
# THE LAW / FOR THESE REASONS (EN FAIT / EN DROIT / PAR CES MOTIFS), with
# sequential § numbering that runs across the whole judgment rather than the
# Swiss 1., 1.1, 1.1.2 hierarchy. Empirically, on a 28-judgment stratified
# sample: the paragraph number sits alone on its own line ("41.\n"), sometimes
# with the dot on the following line; the markers are reliable from ~1998 on
# and vary before that ("AS TO THE FACTS", lowercase "For these reasons"); and
# a conservative marker+monotonic-run parser accepted only 15 of 28, with one
# false accept covering 8% of its block. That last number is why this is a
# gate and not a heuristic.
# Deliberately only the three direct-from-HUDOC courts.
#
# `bge_egmr` is NOT here: those are the German and French translations the
# Federal Supreme Court publishes in the BGE, so they carry Swiss BGE
# structure (Regeste, Erwägungen, hierarchical 1. / 1.1 numbering) and this
# extractor is correct for them. Adding them would delete 487 rows of good
# structure to fix a problem they do not have.
#
# `hudoc_ch` is not here either, for a narrower reason: its rows are raw
# Strasbourg text, so the same doubt applies — but they are DE/FR/IT, so they
# never hit the language fallback that causes the corruption above, and their
# current extraction has not been measured. Auditing them is a follow-up;
# silently dropping their structure on an unverified suspicion is not.
_ECTHR_COURT_PREFIXES = (
    "ecthr_chamber_", "ecthr_committee_", "ecthr_grand_chamber_",
)


def is_ecthr_decision(decision_id: str) -> bool:
    """True for direct-from-HUDOC rows, which this extractor must not touch."""
    return (decision_id or "").startswith(_ECTHR_COURT_PREFIXES)


def _historical_bge_page(decision_id: str) -> int | None:
    """The reference page of a BGE of volumes 1-79 (served 'bge_78_IV_83' or
    scraper 'bge_historical_78_IV_83'), else None."""
    if not (decision_id or "").startswith("bge_"):
        return None
    from bge_historical_segment import volume_and_page
    vp = volume_and_page(decision_id)
    return vp[1] if vp else None


def extract(full_text: str, language: str = "de", decision_id: str = "") -> DecisionStructure:
    out = DecisionStructure(decision_id=decision_id, language=language)
    if is_ecthr_decision(decision_id):
        return out
    lang = (language or "de").lower()
    if lang not in DISPOSITIV_PATTERNS:
        lang = "de"
    text = full_text or ""
    if not text:
        return out
    # The same line-break rejoining build_fts5 applies to decisions.db, so
    # the Erwägungen served from here and the full text agree (dehyphenate
    # is idempotent: text read back from decisions.db is left as it is).
    # Off unless OPENCASELAW_DEHYPHEN_LEXICON names a lexicon.
    _lex = configured_lexicon()
    if _lex is not None:
        text = dehyphenate(text, lang, _lex)
    # Volumes 1-79 of the BGE come as the page range a ruling is printed on;
    # its neighbours' facts and reasoning are not its structure (BGE 78 IV 83
    # was given No 23's facts and serial number). A shard repaired by
    # scripts/segment_bge_historical.py is already cut: then this is a no-op.
    historical = _historical_bge_page(decision_id)
    if historical is not None:
        from bge_historical_segment import own_text
        text, _ = own_text(text, historical)

    disp_start, disp_end, disp_method = _find(text, DISPOSITIV_PATTERNS, lang)
    if disp_start is not None:
        body = text[disp_end:].strip()
        # Trim trailing MKG-style "(NNN, <date>, <parties>)" trailer if present.
        body = MKG_TRAILER_RE.sub("", body).strip()
        out.dispositiv = body
        out.dispositiv_method = disp_method
        out.dispositiv_orders = _split_dispositiv_orders(body, ordinals=historical is not None)
    else:
        m = DISPOSITIV_FALLBACK_RE.search(text)
        if m:
            disp_start = m.start()
            disp_end = m.start()
            body = text[disp_start:].strip()
            body = MKG_TRAILER_RE.sub("", body).strip()
            out.dispositiv = body
            out.dispositiv_method = "fallback_enum_near_end"
            out.dispositiv_orders = _split_dispositiv_orders(out.dispositiv)

    erw_start, erw_end, erw_method = _find_erwaegungen(text, lang)
    if erw_start is not None:
        end_idx = disp_start if disp_start is not None and disp_start > erw_end else len(text)
        # Strip a trailing MKG-style "(NNN, <date>, <parties>)" trailer if it
        # sits at the tail (MKG decisions without formal Dispositiv).
        raw = text[erw_end:end_idx]
        raw = MKG_TRAILER_RE.sub("", raw).strip()
        out.erwaegungen = raw
        out.erwaegungen_method = erw_method

    sav_start, sav_end, sav_method = _find(text, SACHVERHALT_PATTERNS, lang)
    if sav_start is not None:
        end_idx = erw_start if erw_start is not None and erw_start > sav_end else (
            disp_start if disp_start is not None and disp_start > sav_end else len(text)
        )
        out.sachverhalt = text[sav_end:end_idx].strip()
        out.sachverhalt_method = sav_method

    # Inferred Erwägungen: if Sachverhalt found but no explicit Erwägungen
    # marker, the reasoning body is everything between Sachverhalt-end and
    # Dispositiv-start (or text end, minus trailer). This is the MKG norm —
    # numbered reasoning paragraphs without a "hat erwogen" opener.
    if out.erwaegungen is None and sav_start is not None:
        inferred_end = disp_start if disp_start is not None and disp_start > sav_end else len(text)
        inferred_body = text[sav_end:inferred_end]
        inferred_body = MKG_TRAILER_RE.sub("", inferred_body).strip()
        if len(inferred_body) > 100:
            out.erwaegungen = inferred_body
            out.erwaegungen_method = "inferred_from_sachverhalt_dispositiv_bounds"

    # Numerical-headers fallback: many cantonal decisions (TI Camera di
    # esecuzione, ZH Obergericht, BE Verwaltungsgericht, etc.) have no
    # Sachverhalt / Erwägungen / Dispositiv markers — they begin the
    # reasoning straight away under bare numbered headers (1, 2, 2.1,
    # 2.2.1, ...).  When none of the marker-driven branches above produced
    # an erwaegungen body, fall back to the numerical headers themselves:
    # if the validator finds a clean, monotone sequence of at least 3
    # top-level numbers, take the body from the first such header onward
    # as the reasoning.  This is the only way to make E. 2.2.1 reachable
    # via get_erwaegung() for cantonal decisions, since their text never
    # carries the federal opener phrases.
    # Padded no-break spaces ("2.\u00a0\u00a0\u00a0\u00a0 Vorladungen ...") are read
    # as heading spaces only on a retry, when the plain reading finds no
    # numbered Erwägung: in rulings that do have them the same padding also
    # sets out the Anträge and the Dispositiv ("1.\u00a0\u00a0 Der angefochtene
    # Rekursentscheid sei aufzuheben."), and taking those moved real Erwägungen
    # (St. Gallen, Glarus; report 2026-10-24).
    def _numbered_headers(plain: bool):
        candidates = _validate_erw_sequence(_erw_candidates(text, plain))
        return candidates, [c for c in candidates if "." not in c[2]]

    def _enough(candidates, top_level) -> bool:
        # Three top numbers, or two with sub-numbers under them ("1.\n1.1 ...
        # 2.\n2.1 ..."): a two-part Vaud ruling passed only while a stray
        # page or statute number made up the third.
        return len(top_level) >= 3 or (len(top_level) >= 2 and len(candidates) >= len(top_level) + 2)

    plain_spaces = False
    if out.erwaegungen is None:
        candidates, top_level = _numbered_headers(False)
        if not _enough(candidates, top_level) and _ODD_SPACE_RUN.search(text):
            candidates, top_level = _numbered_headers(True)
            plain_spaces = True
        if _enough(candidates, top_level):
            first_start = top_level[0][0]
            tail_end = disp_start if disp_start is not None and disp_start > first_start else len(text)
            body = text[first_start:tail_end]
            body = MKG_TRAILER_RE.sub("", body).strip()
            if len(body) > 100:
                out.erwaegungen = body
                out.erwaegungen_method = "fallback_numerical_headers"

    # Sub-parse Erwägungen into numbered paragraphs (the actual citable units)
    if out.erwaegungen:
        out.erwaegungen_paragraphs = parse_erwaegungen_paragraphs(
            out.erwaegungen, ruling_bounds=historical is not None, plain_spaces=plain_spaces)
        if (not plain_spaces and _ODD_SPACE_RUN.search(out.erwaegungen)
                and not any(p["depth"] for p in out.erwaegungen_paragraphs)):
            retry = parse_erwaegungen_paragraphs(
                out.erwaegungen, ruling_bounds=historical is not None, plain_spaces=True)
            if any(p["depth"] for p in retry):
                out.erwaegungen_paragraphs = retry

    return out


# ---------------------------------------------------------------------------
# Sidecar DB builder
# ---------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS structure (
    decision_id          TEXT PRIMARY KEY,
    court                TEXT,
    canton               TEXT,
    language             TEXT,
    decision_date        TEXT,
    regeste              TEXT,                      -- official BGer-formulated rule (BGE only)
    sachverhalt          TEXT,
    sachverhalt_method   TEXT,
    erwaegungen          TEXT,
    erwaegungen_method   TEXT,
    erwaegungen_paragraph_count INTEGER,  -- rows erwaegungen_paragraphs.parquet holds for it (paragraph_rows)
    dispositiv           TEXT,
    dispositiv_method    TEXT,
    dispositiv_orders    TEXT,  -- JSON array
    extracted_at         TEXT,
    -- 1 iff the section is non-empty. Stored rather than derived from the text
    -- and covered by idx_structure_export, so the structure.parquet export
    -- reads that index alone: in this row every column after a section sits
    -- behind the section's overflow pages, and walking them is the ~52 GB scan
    -- that froze the export (docs/proposals/structure-export-small-columns.md).
    -- NOT NULL without a default: a writer that forgets them fails loudly.
    has_sachverhalt      INTEGER NOT NULL,
    has_erwaegungen      INTEGER NOT NULL,
    has_dispositiv       INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_court ON structure(court);
CREATE INDEX IF NOT EXISTS idx_method ON structure(dispositiv_method);
-- Exactly the columns export_parquet reads for structure.parquet (it checks
-- the plan says COVERING before relying on it).
CREATE INDEX IF NOT EXISTS idx_structure_export ON structure(
    decision_id, court, language, has_sachverhalt, has_erwaegungen, has_dispositiv,
    sachverhalt_method, erwaegungen_method, dispositiv_method, erwaegungen_paragraph_count);

-- Each numbered Erwägung as its own row, queryable in O(1)
CREATE TABLE IF NOT EXISTS erwaegungen_paragraph (
    decision_id   TEXT,
    e_number      TEXT,    -- "1", "1.1", "2.3.1"
    depth         INTEGER,
    parent        TEXT,    -- "1" for "1.1", "2" for "2.3" (null for top-level)
    text          TEXT,
    PRIMARY KEY (decision_id, e_number)
);
CREATE INDEX IF NOT EXISTS idx_erw_decision ON erwaegungen_paragraph(decision_id);
CREATE INDEX IF NOT EXISTS idx_erw_depth ON erwaegungen_paragraph(depth);

-- Erwägungen that carry no numbered markers, kept whole as one unnumbered
-- paragraph (parse_erwaegungen_paragraphs' e_number "0" fallback). Real
-- reasoning text, so erwaegungen_paragraphs.parquet exports it as e_number
-- "0". Deliberately NOT a row of erwaegungen_paragraph: get_erwaegung, cite()
-- pinpoints, the FTS index below and the step-2g coverage gate must never see
-- an "Erwägung 0".
CREATE TABLE IF NOT EXISTS erwaegungen_unnumbered (
    decision_id   TEXT PRIMARY KEY,
    text          TEXT NOT NULL
);

-- Per-paragraph FTS5 index for claim → Erwägung matching.
-- External-content references erwaegungen_paragraph by rowid; diacritic-
-- stripped tokenizer so "widerrechtlich" matches "widerréchtlich" forms
-- and German Umlaute survive normalization. Rebuilt at end of build_db.
-- The find_relevant_erwaegung MCP tool depends on this index existing —
-- DBs that predate this schema will return a clean error and prompt for
-- a rebuild rather than silently returning a "3.1" guess.
CREATE VIRTUAL TABLE IF NOT EXISTS erwaegungen_paragraph_fts USING fts5(
    text,
    content='erwaegungen_paragraph',
    content_rowid='rowid',
    tokenize='unicode61 remove_diacritics 1'
);
"""


def paragraph_rows(paragraphs: list[dict]) -> tuple[list[dict], str | None]:
    """What the sidecar stores, and erwaegungen_paragraphs.parquet holds, for
    one decision's parsed Erwägungen.

    Returns ``(numbered, unnumbered)``: the numbered paragraphs as they land in
    ``erwaegungen_paragraph`` (one per e_number; a repeated e_number keeps the
    later body, exactly what INSERT OR REPLACE did), and the stripped body of
    the e_number "0" fallback for ``erwaegungen_unnumbered``, or None when
    there is none or it is empty. ``erwaegungen_paragraph_count`` is
    ``paragraph_count(numbered, unnumbered)`` — the rows the paragraph export
    holds for the decision."""
    numbered: dict[str, dict] = {}
    unnumbered = None
    for p in paragraphs:
        if p.get("depth", 0) == 0:
            unnumbered = (p.get("text") or "").strip() or None
            continue
        numbered.pop(p["e_number"], None)   # replaced rows move last, as with INSERT OR REPLACE
        numbered[p["e_number"]] = p
    return list(numbered.values()), unnumbered


def paragraph_count(numbered: list[dict], unnumbered: str | None) -> int:
    """Rows erwaegungen_paragraphs.parquet holds for a decision: it exports
    paragraphs with non-empty text, plus the unnumbered one as e_number "0"."""
    return sum(1 for p in numbered if p.get("text")) + (1 if unnumbered else 0)


def iter_jsonl(path: Path) -> Iterator[dict]:
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


_STRUCTURE_COLUMNS = (
    "decision_id, court, canton, language, decision_date, regeste, "
    "sachverhalt, sachverhalt_method, erwaegungen, erwaegungen_method, "
    "erwaegungen_paragraph_count, dispositiv, dispositiv_method, dispositiv_orders, "
    "extracted_at, has_sachverhalt, has_erwaegungen, has_dispositiv"
)


def _write_batch(cur, rows: list, para_rows: list, unnumbered_rows: list) -> None:
    if rows:
        cur.executemany(
            f"INSERT OR REPLACE INTO structure ({_STRUCTURE_COLUMNS}) "
            f"VALUES ({', '.join('?' * len(rows[0]))})", rows)
    if para_rows:
        cur.executemany(
            "INSERT OR REPLACE INTO erwaegungen_paragraph VALUES (?,?,?,?,?)", para_rows)
    if unnumbered_rows:
        cur.executemany(
            "INSERT OR REPLACE INTO erwaegungen_unnumbered (decision_id, text) VALUES (?, ?)",
            unnumbered_rows)


def build_db(shard_paths: list[Path], out_db: Path) -> dict:
    """Run extractor over each JSONL shard, persist to SQLite. Atomic swap.

    Symlink-aware: when out_db is a symlink (post-2026-05-02 the
    decision_structure.db at /opt/caselaw/repo/output is a symlink to
    /mnt/HC_Volume_104655575/output/decision_structure.db so the 44 GB
    file lives on the data volume, not the 150 GB root disk), resolve
    to the real path before deciding where to put the .tmp. Otherwise
    the .tmp is created next to the symlink (i.e. on /opt) and the
    final os.replace clobbers the symlink — landing the new 44 GB DB
    back on the small disk and re-creating the disk-fill incident class.
    """
    real_out = out_db.resolve() if out_db.is_symlink() else out_db
    tmp_db = real_out.with_suffix(".db.tmp")
    if tmp_db.exists():
        tmp_db.unlink()

    conn = sqlite3.connect(str(tmp_db))
    conn.executescript(SCHEMA)
    cur = conn.cursor()

    stats = {"shards": {}, "total": 0, "with_disp": 0, "with_erw": 0, "with_sav": 0,
             "with_regeste": 0, "with_subnumbered_erw": 0, "all_three": 0,
             "total_paragraphs": 0}
    started = time.time()

    for shard in shard_paths:
        if not shard.exists():
            logger.warning(f"shard not found: {shard}")
            continue
        court_label = shard.stem
        n = 0
        sd = se = ss = sa = sreg = ssub = 0
        n_paragraphs = 0
        rows = []
        para_rows = []
        unnumbered_rows = []
        for entry in iter_jsonl(shard):
            ft = entry.get("full_text") or ""
            if len(ft) < 500:
                continue
            n += 1
            s = extract(ft, entry.get("language", "de"), entry.get("decision_id", ""))
            if s.dispositiv: sd += 1
            if s.erwaegungen: se += 1
            if s.sachverhalt: ss += 1
            if s.dispositiv and s.erwaegungen and s.sachverhalt: sa += 1
            regeste = entry.get("regeste") or None
            if regeste and len(str(regeste)) > 20: sreg += 1
            if any(p["depth"] >= 2 for p in s.erwaegungen_paragraphs): ssub += 1
            numbered, unnumbered = paragraph_rows(s.erwaegungen_paragraphs)
            n_paragraphs += paragraph_count(numbered, unnumbered)
            rows.append((
                s.decision_id,
                entry.get("court"),
                entry.get("canton"),
                s.language,
                entry.get("decision_date"),
                regeste,
                s.sachverhalt,
                s.sachverhalt_method,
                s.erwaegungen,
                s.erwaegungen_method,
                paragraph_count(numbered, unnumbered),
                s.dispositiv,
                s.dispositiv_method,
                json.dumps(s.dispositiv_orders, ensure_ascii=False) if s.dispositiv_orders else None,
                time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                int(bool(s.sachverhalt)),
                int(bool(s.erwaegungen)),
                int(bool(s.dispositiv)),
            ))
            for p in numbered:
                para_rows.append((
                    s.decision_id, p["e_number"], p["depth"], p["parent"], p["text"]
                ))
            if unnumbered:
                unnumbered_rows.append((s.decision_id, unnumbered))
            if len(rows) >= 5000:
                _write_batch(cur, rows, para_rows, unnumbered_rows)
                conn.commit()
                rows = []; para_rows = []; unnumbered_rows = []
        _write_batch(cur, rows, para_rows, unnumbered_rows)
        conn.commit()

        stats["shards"][court_label] = {
            "n": n,
            "disp_pct": round(sd / n * 100, 1) if n else 0,
            "erw_pct": round(se / n * 100, 1) if n else 0,
            "sav_pct": round(ss / n * 100, 1) if n else 0,
            "regeste_pct": round(sreg / n * 100, 1) if n else 0,
            "subnumbered_erw_pct": round(ssub / n * 100, 1) if n else 0,
            "avg_paragraphs_per_decision": round(n_paragraphs / n, 1) if n else 0,
            "all_three_pct": round(sa / n * 100, 1) if n else 0,
        }
        stats["total"] += n
        stats["with_disp"] += sd
        stats["with_erw"] += se
        stats["with_sav"] += ss
        stats["with_regeste"] += sreg
        stats["with_subnumbered_erw"] += ssub
        stats["all_three"] += sa
        stats["total_paragraphs"] += n_paragraphs
        # Guard against empty shards (n=0): a recently-retired or
        # not-yet-populated source can land here with zero rows. The
        # stats dict above already uses the same `if n else 0` guard;
        # the logger formatting was the only path that still divided
        # raw and crashed the whole 6h pipeline.
        def _pct(num):
            return f"{num/n*100:.0f}" if n else "0"
        logger.info(
            f"{court_label}: n={n}, disp={sd}({_pct(sd)}%), erw={se}({_pct(se)}%), "
            f"sav={ss}({_pct(ss)}%), regeste={sreg}({_pct(sreg)}%), "
            f"subnum={ssub}({_pct(ssub)}%), paragraphs={n_paragraphs} — {time.time()-started:.0f}s"
        )

    # Build the FTS5 index over erwaegungen_paragraph.text. Done as a
    # single 'rebuild' after all paragraph rows are inserted — far faster
    # than per-row triggers, and the build is one-shot so we don't need
    # incremental maintenance. The find_relevant_erwaegung tool refuses
    # to run when this index is missing rather than fall back to a guess.
    fts_started = time.time()
    cur.execute("INSERT INTO erwaegungen_paragraph_fts(erwaegungen_paragraph_fts) VALUES('rebuild')")
    conn.commit()
    cur.execute("INSERT INTO erwaegungen_paragraph_fts(erwaegungen_paragraph_fts) VALUES('optimize')")
    conn.commit()
    fts_count = cur.execute("SELECT count(*) FROM erwaegungen_paragraph_fts").fetchone()[0]
    logger.info(f"FTS5 index built: {fts_count} paragraphs indexed in {time.time()-fts_started:.1f}s")
    stats["fts_paragraphs"] = fts_count

    conn.close()
    # Atomic swap: rename .tmp into the real (resolved) target, not the
    # symlink. POSIX rename on the same filesystem (both paths now under
    # /mnt) is atomic. The symlink at /opt is untouched and continues to
    # point at the new file.
    tmp_db.replace(real_out)
    stats["duration_s"] = round(time.time() - started, 1)
    return stats


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--build", action="store_true", help="Build the full sidecar DB")
    p.add_argument("--shards", default="bger,bvger,bstger,bge,bpatger,bge_egmr,bge_historical",
                   help="Comma-separated shard names (without .jsonl)")
    p.add_argument("--decisions-dir", default="output/decisions")
    p.add_argument("--output", default="output/decision_structure.db")
    p.add_argument("--decision-id", help="Test extraction on one decision_id (any shard)")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    if args.decision_id:
        for shard_name in args.shards.split(","):
            path = Path(args.decisions_dir) / f"{shard_name}.jsonl"
            if not path.exists():
                continue
            for e in iter_jsonl(path):
                if e.get("decision_id") == args.decision_id:
                    s = extract(e.get("full_text", ""), e.get("language", "de"), args.decision_id)
                    print(json.dumps({
                        "decision_id": s.decision_id,
                        "language": s.language,
                        "sachverhalt_len": len(s.sachverhalt or ""),
                        "sachverhalt_method": s.sachverhalt_method,
                        "erwaegungen_len": len(s.erwaegungen or ""),
                        "erwaegungen_method": s.erwaegungen_method,
                        "dispositiv_len": len(s.dispositiv or ""),
                        "dispositiv_method": s.dispositiv_method,
                        "dispositiv_orders": s.dispositiv_orders,
                    }, indent=2, ensure_ascii=False))
                    return
        print(f"Not found: {args.decision_id}")
        sys.exit(1)

    if args.build:
        shards = [Path(args.decisions_dir) / f"{s}.jsonl" for s in args.shards.split(",")]
        stats = build_db(shards, Path(args.output))
        print(json.dumps(stats, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
