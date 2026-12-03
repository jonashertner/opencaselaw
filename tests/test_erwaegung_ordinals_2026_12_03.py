"""Report 2026-12-03 (Mnemosyne): BGE 45 II 155 served its Dispositiv orders
"10 La requete des parties ... est ecartee." and "20 Las conclusions ..." as
E. 1 and E. 2, and cite called pinpoint 2 verified. The real E. 1 ("1. -- Le
Tribunal federal est competent") and E. 2 ("2. -\\nAux termes de l'art. 485
CC") were found, then displaced.

Two faults. The scan turned "prononce" into "P~'ol1()nt'e", so the Dispositiv
heading was missed and the Erwägungen ran into the orders. And the OCR-ordinal
rule of 2026-11-30 (1°, 2° read as "10", "20"; BGE 44 II 348) let any run of
ordinals at least as long as the arabic numbering replace it. Over the 12-02
BGE mirror that rule had put Dispositiv orders, party conclusions ("10 Que
l'arret ... est nul"), lists ("1° Le pont sur la Thiele") and dates ("10
Fevrier 1884") in place of Erwägungen in some 40 historical rulings.

An ordinal run now counts only where the reasoning opens: at the start of the
block, or within three lines after "considérant en droit", "ragionamenti",
"Au fond" and the like; with no date after the number; not when most items
open "Que"/"Che"/"Sia" (a party's conclusions); not when every item is
shorter than a paragraph. Fixtures are cut from the served texts. Offline.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "search_stack")]

from search_stack.extract_decision_structure import (  # noqa: E402
    _split_dispositiv_orders,
    extract,
    parse_erwaegungen_paragraphs,
)

_E1 = ("1. -- Le Tribunal fMeral est competent pour conuaitre \nErbrecht. N° 25. \n"
       "eonune inslanee unique du present proces (art. 52 chiff. 10 \nOJF). Lacause a He portee devant 1ui "
       "par les deux \nparties. L'objet du litige attehlt une valeur en capital de \nplus de 3000 fr. \n")
_E2 = ("2. -\nAux termes de rart. 485 ce, la chose leguee est \ndelivree au legataire dans son etat au jour "
       "de l'ouverturt de la sueeession, avec ses deteriorations et ses accroissements, et franche ou grevee "
       "des charges qui lui sont propres. Il n'appartient pas au juge de suppleer a une disposition obscure, "
       "ni de rectifier une disposition erronee \ndu testament (art. 469 al. 3 CC). \n")
_ORDERS = ("10 La requete des parties tendant ä l' administratiou \ndes preuves est ecartee. \n"
           "20 Las conclusions de la demanderesse sont admises ; \ncelles de ]a del'ellfleresse sont ecartees. \n")
BGE_45_II_155 = ("25. Arret de la IIe Section civile du 3 avril 1919 dans la cause X. \n"
                 "A. - La demanderesse persiste dans leuf reQnete eonformement \nä l'art. 174 cpet. \n"
                 "Considerant en droit : \n" + _E1 + _E2
                 + "Le Tribunal federal P~'ol1()nt'e : \n" + _ORDERS)


def _nums(paragraphs) -> list[str]:
    return [p["e_number"] for p in paragraphs if p["depth"] == 1]


def test_bge_45_ii_155_reasoning_and_orders():
    s = extract(BGE_45_II_155, "fr", "bge_45_II_155")
    assert s.dispositiv_method == "last_fr_line_prononce_ocr"
    assert len(s.dispositiv_orders) == 2
    assert s.dispositiv_orders[1].startswith("Las conclusions")
    assert _nums(s.erwaegungen_paragraphs) == ["1", "2"]
    e2 = [p for p in s.erwaegungen_paragraphs if p["e_number"] == "2"][0]["text"]
    assert e2.startswith("Aux termes de rart. 485")
    assert "Las conclusions" not in e2


def test_orders_after_a_missed_dispositiv_do_not_displace_the_erwaegungen():
    # The heading lost entirely: the block runs into the orders, but they
    # follow no reasoning opener and are not taken as E. 1 and E. 2.
    block = (": \n" + _E1 + _E2 + "Le Tribunal federal ~~'ol1() : \n" + _ORDERS)
    paragraphs = parse_erwaegungen_paragraphs(block, ruling_bounds=True)
    assert _nums(paragraphs) == ["1", "2"]
    assert paragraphs[1]["text"].startswith("Aux termes")


def test_a_partys_conclusions_are_no_erwaegungen():
    # BGE 7 I 264: "conclut a ce qu'il lui plaise prononcer : 10 Que ..."
    block = ("La Compagnie recourt au Tribunal federal et conclut a ce qu'il lui plaise prononcer : \n"
             "10 Que l'arret rendu le 27 janvier 1881 par le Tribunal cantonal vaudois est nul. \n"
             "20 Que la cause intentee par J. Baudet est renvoyee a la commission federale. \n"
             "Statuant sur ces faits et considerant en droit : \n"
             "1. L' art. 26 de la loi federale sur l' expropriation pour cause d'utilite publique dispose "
             + "que la commission d'estimation statue. " * 2 + "\n"
             "2. La question de savoir si la dite convention astreint la Compagnie aux prestations "
             + "reclamees releve du droit cantonal. " * 2 + "\n")
    assert _nums(parse_erwaegungen_paragraphs(block, ruling_bounds=True)) == ["1", "2"]


def test_conclusions_opening_the_block_are_no_erwaegungen():
    # The block may begin at the conclusions themselves ("1 ° Que la
    # Compagnie ... doit lui fournir un passage"): most items open "Que".
    block = ("1 ° Que la Compagnie des chemins de fer doit lui fournir un passage de devestiture"
             + ", a travers la voie," * 6 + "\n"
             "2° Que ce passage doit etre etabli a ses frais" + ", dans le delai de trois mois," * 6 + "\n"
             "3° Qu'en consequence la dite Compagnie est condamnee aux frais" + ", et depens," * 6 + "\n")
    assert _nums(parse_erwaegungen_paragraphs(block, ruling_bounds=True)) != ["1", "2", "3"]


def test_a_list_after_a_colon_is_no_erwaegung_run():
    # BGE 8 I 362: "ses ouvrages d'art ci-apres enumeres : 1° Le pont ..."
    block = ("La demanderesse se plaint de l'abaissement des eaux, qui a eu pour effet de menacer "
             "ses ouvrages d'art ci-apres enumeres : \n"
             "1° Le pont sur la Thiele a Yverdon ; \n2° Le quai situe le long de la Thiele ; \n"
             "3° Les deux ponts sur le canal Oriental. \n"
             + "Le demandeur expose longuement les faits de la cause et les dommages subis. " * 6 + "\n")
    assert "1" not in _nums(parse_erwaegungen_paragraphs(block, ruling_bounds=True))


def test_a_date_is_no_ordinal():
    # BGE 13 I 378: "la loi vaudoise du \n10 Fevrier 1854" above the real
    # "1 °" was read as 1°, and the real E. 1 was lost.
    block = ("Considerant en droit : \n"
             "Le recourant invoque la loi vaudoise du \n"
             "10 Fevrier 1854 sur la justice penale pour les troupes. \n"
             "1 ° La competence du Tribunal federal ne saurait etre contestee dans l'espece, pour autant "
             + "qu'il s'agit de violation de droits constitutionnels. " * 3 + "\n"
             "2° La peine infligee au sieur Monod n'implique en tout cas pas une violation du droit de "
             + "petition. La lettre du recourant contenait des expressions inconvenantes. " * 2 + "\n")
    paragraphs = parse_erwaegungen_paragraphs(block, ruling_bounds=True)
    assert _nums(paragraphs) == ["1", "2"]
    assert paragraphs[0]["text"].startswith("La competence")


def test_ordinal_erwaegungen_after_the_headings_colon():
    # BGE 41 III 198 / 52 III 149: the block begins at the colon of
    # "Considerando in diritto :".
    block = (": \n"
             "10 Il ricorso, inteso unicamente a far escludere dal pignoramento i mobili, "
             + "e infondato per le ragioni esposte. " * 8 + "\n"
             "20 A torto dunque l'Autorita di vigilanza ha ammesso il reclamo del debitore, "
             + "come risulta dagli atti. " * 3 + "\n")
    paragraphs = parse_erwaegungen_paragraphs(block, ruling_bounds=True)
    assert _nums(paragraphs) == ["1", "2"]
    assert paragraphs[1]["text"].startswith("A torto")


def test_a_run_of_short_items_after_an_opener_is_no_erwaegung_run():
    block = ("Considerant en droit : \n"
             "10 La requete des parties est ecartee. \n"
             "20 Les conclusions de la demanderesse sont admises. \n")
    assert _nums(parse_erwaegungen_paragraphs(block, ruling_bounds=True)) != ["1", "2"]


def test_garbled_prononce_needs_an_order_on_the_next_line():
    text = ("Considerant en droit : \n" + _E1 + _E2
            + "Le Tribunal federal precise : \nCette question reste ouverte. \n")
    assert extract(text, "fr", "bge_45_II_155").dispositiv_method is None


def test_ordinal_orders_split_only_for_printed_volumes():
    body = _ORDERS
    assert len(_split_dispositiv_orders(body)) == 1
    assert [o[:6] for o in _split_dispositiv_orders(body, ordinals=True)] == ["La req", "Las co"]
