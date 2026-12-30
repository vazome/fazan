"""Whose words a judgment of the EU courts gives, and in which paragraph. The judgments are invented; their headings and numbers have the forms that EUR-Lex prints."""
from __future__ import annotations

from pathlib import Path
import tempfile
import time
import unittest

from fazan import doubts, evidence
from tests.test_round2_hardening import _write_src

ENGLISH = """62090CJ0901
JUDGMENT OF THE COURT (First Chamber)
gives the following
Judgment
1
This request concerns the interpretation of Article 5 of Directive 90/901 on kites.
The dispute in the main proceedings and the questions referred for a preliminary ruling
2
Ms Kite bought a red kite from the shop on 3 May 2089.
3
The referring court states that national law gives the buyer of a kite no right to a new string.
4
In those circumstances, the Kite Court decided to stay the proceedings and to refer the following questions to the Court for a preliminary ruling:
‘(1)
Must Article 5 of Directive [90/901] be interpreted as precluding a rule under which the buyer pays for the string?
(2)
If so, is the shop liable for a string that the wind has broken?’
Consideration of the questions referred
The first question
5
By its first question, the referring court asks, in essence, whether Article 5 of Directive 90/901 precludes a national rule that puts the cost of the string on the buyer.
6
According to settled case-law, a kite and its string are one good (judgment of 1 April 2080, Wind,
C‑900/79
,
EU:C:2080:901
, paragraph
3
and the case-law cited).
7
It is for the referring court to determine whether the string was sold together with the kite.
8
With regard to the question whether the wind can break a string, it should be observed that no kite flies without wind.
9
It follows that the shop bears the cost of the string in every case.
Costs
10
Since these proceedings are a step in the action before the national court, costs are a matter for that court.
On those grounds, the Court (First Chamber) hereby rules:
Article 5 of Directive 90/901 must be interpreted as precluding a national rule that puts the cost of the string on the buyer.
"""
SPANISH = """Sentencia
1
La petición tiene por objeto la interpretación del artículo 5 de la Directiva 90/901 sobre las cometas.
Litigio principal y cuestiones prejudiciales
2
La Sra. Cometa compró una cometa roja en la tienda el 3 de mayo de 2089.
3
En estas circunstancias, el Juzgado de las Cometas decidió suspender el procedimiento y plantear al Tribunal de Justicia las siguientes cuestiones prejudiciales:
«1)
Si el artículo 5 de la Directiva se opone a que el comprador pague el cordel de la cometa.
2)
¿Responde la tienda del cordel que ha roto el viento?»
Sobre las cuestiones prejudiciales
4
Mediante su primera cuestión, el órgano jurisdiccional remitente pregunta, en esencia, si el artículo 5 de la Directiva se opone a una norma que impone al comprador el coste del cordel.
5
Corresponde al órgano jurisdiccional remitente comprobar si el cordel se vendió con la cometa roja.
6
De ello se deduce que la tienda soporta el coste del cordel en todos los casos.
Costas
7
Dado que el procedimiento tiene el carácter de un incidente, corresponde al juez resolver sobre las costas.
En virtud de todo lo expuesto, el Tribunal de Justicia (Sala Primera) declara:
El artículo 5 de la Directiva debe interpretarse en el sentido de que la tienda paga siempre el cordel.
"""
FRENCH = """Arrêt
1 La demande porte sur l’interprétation de l’article 5 de la directive 90/901 sur les cerfs-volants.
2 La Commission demande à la Cour de constater que la République des Vents a manqué à ses obligations.
Sur le recours
Argumentation des parties
3 La Commission soutient que le magasin doit payer la ficelle du cerf-volant rouge.
4 La ficelle fait partie du cerf-volant dès le jour de la vente.
Appréciation de la Cour
5 Il résulte de l’article 5 que le magasin supporte dans tous les cas le coût de la ficelle.
6 Le vent ne change rien à la charge de ce coût pour le magasin.
Sur les dépens
7 La République des Vents ayant succombé, il y a lieu de la condamner aux dépens de l’instance.
Par ces motifs, la Cour (première chambre) déclare et arrête :
La République des Vents a manqué à ses obligations en faisant payer la ficelle à l’acheteur.
"""


class Judgments(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)

    def saved(self, text: str, **record: object) -> str:
        return _write_src(self.dir, "j.md", f"# EU Act\n\n---\n\n{text}", {"kind": "judgment", "celex": "62090CJ0901", "lang": "ENG", "jurisdiction": "eu", "official": True, "act_status": "not_applicable", **record}).name

    def check(self, answer: str) -> dict:
        path = self.dir / "answer.md"
        path.write_text(answer, encoding="utf-8")
        return evidence.verify(path, {}, general=True)


class TestSpeaker(Judgments):
    def told(self, text: str, quote: str, said: str = "The Court held") -> str:
        line = next(n for n, x in enumerate(text.splitlines()) if quote in x.replace("’", "'"))
        return doubts.of_speaker(text, [line], quote, f'{said} "{quote}" [C-901/90].', eu_court=True)

    def test_what_the_court_says_itself_raises_nothing(self) -> None:
        for text, quotes in (
            (ENGLISH, (
                "must be interpreted as precluding a national rule that puts the cost of the string on the buyer", "the shop bears the cost of the string in every case", "a kite and its string are one good",
                "Ms Kite bought a red kite from the shop",  # a fact that the Court tells
                "the string was sold together with the kite",  # what the national court has to find out
                "no kite flies without wind",  # after the question, in the same sentence, the Court speaks again
                "costs are a matter for that court",
            )),
            (SPANISH, ("la tienda soporta el coste del cordel en todos los casos", "la tienda paga siempre el cordel", "el cordel se vendió con la cometa roja", "compró una cometa roja en la tienda")),
            (FRENCH, ("le magasin supporte dans tous les cas le coût de la ficelle", "Le vent ne change rien à la charge de ce coût", "a manqué à ses obligations en faisant payer la ficelle")),
        ):
            for quote in quotes:
                self.assertEqual(self.told(text, quote), "", quote)

    def test_a_question_is_not_the_answer(self) -> None:
        """An answer gave the question of the national court as the ruling, word for word right, and passed without a word."""
        for text, quote, words in (
            (ENGLISH, "be interpreted as precluding a rule under which the buyer pays for the string", "in a question that the national court asked"),
            (ENGLISH, "the shop liable for a string that the wind has broken", "in a question that the national court asked"),
            (ENGLISH, "Article 5 of Directive 90/901 precludes a national rule that puts the cost of the string on the buyer", "only repeats here what the national court asks"),
            (ENGLISH, "national law gives the buyer of a kite no right to a new string", "what the national court says"),
            (SPANISH, "el artículo 5 de la Directiva se opone a que el comprador pague el cordel", "in a question that the national court asked"),
            (SPANISH, "se opone a una norma que impone al comprador el coste del cordel", "only repeats here what the national court asks"),
        ):
            for said in ("The Court held", "The referring court asked about strings. The Court held", "The Court answered the question:", "Under EU law", "El Tribunal de Justicia declaró que", "La Cour a jugé que"):
                self.assertIn(words, self.told(text, quote, said), (quote, said))

    def test_an_answer_that_says_who_asks_or_argues_raises_nothing(self) -> None:
        quote = "be interpreted as precluding a rule under which the buyer pays for the string"
        for said in ("The referring court asked whether Article 5 must", "The question was whether Article 5 must", "El órgano jurisdiccional remitente preguntó si debe", "La juridiction de renvoi demande si"):
            self.assertEqual(self.told(ENGLISH, quote, said), "", said)
        self.assertEqual(self.told(ENGLISH, "the referring court asks, in essence, whether Article 5 of Directive 90/901 precludes a national rule", "The judgment says"), "")
        for said in ("The Commission argued that", "According to the Commission,", "La Commission soutient que", "Según la Comisión,"):
            self.assertEqual(self.told(FRENCH, "La ficelle fait partie du cerf-volant dès le jour de la vente", said), "", said)

    def test_the_arguments_of_a_party_are_not_the_ruling(self) -> None:
        for quote in ("le magasin doit payer la ficelle du cerf-volant rouge", "La ficelle fait partie du cerf-volant dès le jour de la vente"):
            self.assertIn("Argumentation des parties", self.told(FRENCH, quote))
        spanish = FRENCH.replace("Argumentation des parties", "Alegaciones de las partes").replace("Appréciation de la Cour", "Apreciación del Tribunal de Justicia")
        self.assertIn("Alegaciones de las partes", self.told(spanish, "La ficelle fait partie du cerf-volant"))
        self.assertEqual(self.told(spanish, "Le vent ne change rien à la charge"), "")

    def test_bounds_that_the_text_does_not_mark_are_said_to_be_unclear(self) -> None:
        middle = FRENCH.replace("Appréciation de la Cour", "La charge de la ficelle")
        self.assertIn("does not mark whether the Court or a party speaks there", self.told(middle, "le magasin supporte dans tous les cas le coût de la ficelle"))
        old = "Subject of the case\nON THE FOLLOWING QUESTIONS :\n1 . WHETHER ARTICLE 5 HAS DIRECT EFFECT FOR KITES .\nGrounds\nARTICLE 5 HAS DIRECT EFFECT .\n"
        self.assertIn("does not mark where they end", self.told(old, "ARTICLE 5 HAS DIRECT EFFECT FOR KITES"))
        self.assertEqual(self.told(old, "ARTICLE 5 HAS DIRECT EFFECT ."), "")

    def test_the_heading_that_opens_the_answer_in_some_judgments(self) -> None:
        """In C-484/08 "The questions referred for a preliminary ruling" stands above what the Court says, not above the questions."""
        text = ENGLISH.replace("Consideration of the questions referred\nThe first question", "The questions referred for a preliminary ruling")
        self.assertEqual(self.told(text, "the shop bears the cost of the string in every case"), "")
        self.assertTrue(self.told(text, "the shop liable for a string that the wind has broken"))

    def test_a_report_for_the_hearing_is_no_judgment(self) -> None:
        """For C-106/89 in Spanish, the EU's own store gives this report under the number of the judgment."""
        report = "61989J0901\nINFORME PARA LA VISTA\npresentado en el asunto C-901/89\nI. Hechos\nLa tienda paga siempre el cordel de la cometa.\n"
        self.assertIn("Report for the Hearing", self.told(report, "La tienda paga siempre el cordel de la cometa"))

    def test_words_that_the_court_repeats_as_its_own_raise_nothing(self) -> None:
        text = ENGLISH.replace("It follows that the shop", "The buyer pays for the kite itself. It follows that the shop").replace("the buyer pays for the string?", "the buyer pays for the kite itself?")
        lines = [n for n, x in enumerate(text.splitlines()) if "buyer pays for the kite itself" in x]
        self.assertEqual(len(lines), 2)
        self.assertEqual(doubts.of_speaker(text, lines, "buyer pays for the kite itself", 'The Court held "x".', eu_court=True), "")

    def test_a_long_line_does_not_stall_the_check(self) -> None:
        start = time.monotonic()
        for words in ("questions following ", "questions ", "question asks national court ", "cuestiones prejudiciales ", "I. "):
            for end in ("", " :"):
                line = words * 5000 + end
                doubts.of_speaker(f"{line}\nkite one", [1], "kite one", 'The Court held "kite one".', eu_court=True)
                doubts.of_speaker(f"{line} kite one", [0], "kite one", 'The Court held "kite one".', eu_court=True)
        self.assertLess(time.monotonic() - start, 10)

    def test_the_check_warns_and_does_not_block(self) -> None:
        name = self.saved(ENGLISH)
        report = self.check(f'The Court held that EU law must "be interpreted as precluding a rule under which the buyer pays for the string" [C-901/90](./{name}).')
        self.assertEqual(report["result"], "passed", report["problems"])
        self.assertIn("in a question that the national court asked", " ".join(report["warnings"]))
        self.assertEqual(self.check(f'The Court held that "the shop bears the cost of the string in every case" [C-901/90](./{name}).')["warnings"], [])


if __name__ == "__main__":
    unittest.main()
