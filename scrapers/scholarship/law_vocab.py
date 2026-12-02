"""Word-bounded law vocabularies for sources without subject classification.

``subject_filter`` (substring match) works for repositories whose records carry
a law classification ("340", "udc/34", "Rechtswissenschaft"). It fails on
records that carry none: "law" matches "Lawinenforschung", "recht" matches
"gerecht" and "Bericht"-like compounds. These patterns are matched with
``re.search`` against titles, descriptions and subjects
(``oai_pmh._record_matches_regex``) and were tuned on the e-rara Swiss-prints
set and the ArODES / OST / LORY walks of 2026-12-02 (precision checks in
docs/claude/bgex-parity-2026-12/ws4_sources.md).
"""
from __future__ import annotations

# German "Recht" compounds, excluding the adjective family (gerecht, aufrecht,
# senkrecht, richtig) and "Rechnung".
_DE = (
    # the bare noun only capitalised: "ein recht nützliches Büchlein" is an adverb
    r"(?<![a-zäöü])(?-i:Recht|RECHT)(?:e|en|es|s|E|EN|S)?\b|\brechtsgelehrt\w*|\brechtlich\w*|\brechtens\b"
    # (?<!b): Albrecht; (?<!un): Unrecht in sermons
    r"|(?<![a-zäöü])\w{2,}(?<!ge)(?<!auf)(?<!senk)(?<!wag)(?<!lot)(?<!b)(?<!un)recht(?:e|en|es|s)?\b"
    r"|(?<![a-zäöü])rechts(?!chaff)\w{3,}"
    # "gesetzt"/"vorgesetzt" are participles of setzen, not Gesetz
    # not the laws of nature or of a language (Naturgesetze, Bildungsgesetze)
    r"|(?<![a-zäöü])(?!(?:natur|bildungs|sprach|laut|denk|sitten)gesetz)\w*gesetz(?:e|en|es|buch\w*|gebung\w*|geb\w*|lich\w*|s\w+)?\b(?<!gesetzt)"
    r"|(?<!jüngsten )(?<!jüngste )(?<!jungsten )(?<!jüngstē )\bgericht(?:e|en|es|s|lich\w*|s\w+)?\b"
    r"|\w{3,}gericht(?:e|en|es|s)?\b(?!\s+gott)"
    r"|\bverordnung\w*|\bsatzung\w*|\bstatut\w*"
    r"|\w*(?:gerichts|prozess|process|polic?ey|polizey|polizei|malefiz|erb|landes|"
    r"stadt|land|ehe|konkurs|gant|wechsel|vormundschafts|schuldbetreibungs|"
    r"notariats|advokatur|fertigungs|hypothekar|zivil|civil|straf)ordnung\w*"
    r"|\bmandat(?:e|en|s)?\b|\bjurist\w*|\bfürsprech\w*|\bnotar\w*"
    r"|\bverfassung(?:en|s\w+)?\b"
)

_LA = (
    r"\b(?:i|j)ur(?:is|e|ium|ibus)\b|\biura\b|\b(?:i|j)uridic\w*|\b(?:i|j)urisprud\w*"
    r"|\b(?:i|j)us\s+(?:civile|canonicum|naturae|naturale|gentium|publicum|feudale|"
    r"statutarium|criminale|commune|romanum|helveticum)\b"
    # not "decreto": "ex decreto facultatis" heads every Basel disputation
    r"|\bdecret(?:um|a|orum|al\w*)\b|\bclementin\w*|\bextravagant\w*"
    r"|\bliber\s+sextus\b|\bcorpus\s+(?:i|j)uris\b|\b(?:i|j)ustinian\w*"
    r"|\bcodex\s+(?:i|j)ustin\w*|\bcodicis\b|\bpandect\w*|\bdigestorum\b"
    # bare "digesta"/"digestum" is Latin for "arranged"
    r"|\bdigest(?:um|i)\s+(?:vetus|veteris|novum|novi|infortiat\w*)\b"
    r"|\bnovell(?:ae|arum)\b|\binstitution(?:es|um)\s+(?:i|j)ustin\w*"
    r"|\bleg(?:es|um|ibus)\b|\bconsuetudin(?:es|um)\b|\bfeud(?:a|orum|alis|is)\b"
    r"|\bconstitution(?:es|um)\b|\bstatut(?:a|orum|is)\b|\bprocessus\s+iudic\w*"
    # not bare "iudicium": "Melanchthonis iudicium de controversia" is an opinion
    r"|\b(?:i|j)udici(?:arius|aria|orum|alis)\b"
    r"|\bbartol(?:us|i)\b|\bbaldus\b|\baccursi\w*"
)

_FR_IT_EN = (
    # lower-case only: "Loys" is the name Louis
    r"\bdroits?\b|\bjuridique\w*|\bjurisprudence\b|\b(?-i:lo(?:i|ix|is|ys))\b"
    r"|\bcoutum\w*|\bcoustum\w*|\bcode\s+(?:civil|pénal|penal|de\s+procédure|des\s+obligations)"
    r"|\bordonnance\w*|\bédits?\b|\bplaid\w*|\btribuna\w*|\bnotari\w*|\bavocat\w*"
    r"|\bdiritt\w*|\bgiuridic\w*|\bgiurisprud\w*|\bstatuti\b|\bleggi\b"
    r"|\blaws?\b|\blegal\b|\blegislat\w*|\bjurisdiction\w*|\bstatut(?:e|es|ory)\b"
    r"|udc/34|ddc/34\d?|classification/ddc/34"
)

# Early prints (e-rara). Two tiers, tuned on 8,620 e-rara records:
# * EARLY_PRINT_LAW_STRONG — Latin legal-faculty vocabulary that is
#   unambiguous wherever it stands, including the description, where the
#   Basel and Geneva disputations name the law faculty ("consentiente
#   amplissimo Iureconsultorum ordine") under a title like "De
#   transactionibus theses";
# * EARLY_PRINT_LAW — the full vocabulary, matched against titles only:
#   in descriptions "ordonnance", "Verfassung", "notarié", "Mandat" turn up
#   in sermons and histories, and names (Albrecht, Loys) and places (Jura)
#   collide with legal words.
EARLY_PRINT_LAW_STRONG = (
    # not bare "iure"/"iuris": privilege formulas in imprints use them too
    r"(?i)(?:\butroque\s+(?:i|j)ure\b|\b(?:i|j)uris\s+(?:civilis|canonici|feudalis)\b|\b(?:i|j)uridic\w*"
    r"|\b(?:i|j)urisprud\w*|\b(?:i|j)ur(?:is|e)consult\w*|\bdecretal\w*"
    r"|\bliber\s+sextus\b|\bcorpus\s+(?:i|j)uris\b|\bpandect\w*|\bdigestorum\b"
    r"|\bclementin(?:ae|arum)\b|\bfeudorum\b|\brechtsgelehrt\w*)"
)
EARLY_PRINT_LAW = "(?i)(?:" + _DE + "|" + _LA + "|" + _FR_IT_EN + ")"

# Modern multi-faculty repositories without a law classification.
REPOSITORY_LAW = "(?i)(?:" + _DE + "|" + _FR_IT_EN + r"|\b(?:i|j)ur(?:is|idic\w*)\b)"
