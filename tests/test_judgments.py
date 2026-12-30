"""Whose words a judgment of the EU courts gives, and in which paragraph. The judgments are invented; their headings and numbers have the forms that EUR-Lex prints."""
from __future__ import annotations

from pathlib import Path
import tempfile
import time
import unittest

from fazan import doubts, evidence
from fazan.paragraphs import numbering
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


class TestParagraph(Judgments):
    COST, GOOD = "the shop bears the cost of the string in every case", "a kite and its string are one good"  # paragraphs 9 and 6

    def told(self, answer: str, text: str = ENGLISH, **record: object) -> list[str]:
        name = self.saved(text, **record)
        report = self.check(answer.replace("@", f"(./{name})"))
        self.assertEqual(report["result"], "passed", report["problems"])
        return [w for w in report["warnings"] if "the answer names" in w]

    def test_right_numbers_and_numbers_of_other_texts_raise_nothing(self) -> None:
        for answer in (
            f'"{self.COST}" [C-901/90, paragraph 9]@.', f'"{self.COST}" [C-901/90]@, para. 9.', f'In paragraph 9 the Court held that "{self.COST}" [C-901/90]@.', f'"{self.COST}" [C-901/90, paras 8 to 10]@.',
            f'"{self.COST}" [C-901/90, § 9]@.', f'"{self.COST}" [C-901/90, apartado 9]@.', f'"{self.COST}" [C-901/90, point 9]@.', f'"{self.COST}" [C-901/90, Rn. 9]@.', f'"{self.COST}" [C-901/90, paragraphs 3, 5 and 9]@.',
            f'"{self.COST}" [C-901/90]@.',
            f'Under paragraph 1 of Article 5, "{self.COST}" [C-901/90]@.', f'Under Article 5, paragraph 1, "{self.COST}" [C-901/90]@.', f'By artículo 5, apartado 1, "{self.COST}" [C-901/90]@.', f'Under § 24 BGB "{self.COST}" [C-901/90]@.',
            f'As in C-900/79, paragraph 3, "{self.COST}" [C-901/90]@.', f'"{self.COST}" [C-901/90]@, as point 32 of the Opinion says.', f'As paragraph 3 of the judgment in Wind says, "{self.COST}" [C-901/90]@.',
            f'"{self.COST}" [C-901/90]@. See also paragraph 6.', f'Paragraph 6 speaks of one good. The Court held that "{self.COST}" [C-901/90]@.',
            f'"{self.GOOD}" (para 6), and in para 9 "{self.COST}" [C-901/90]@.', f'"{self.GOOD}" [C-901/90]@, and in para 9 "{self.COST}" [C-901/90]@.', f'"{self.GOOD}" [C-901/90]@, para 6, and "{self.COST}" [C-901/90]@.',
        ):
            self.assertEqual(self.told(answer), [], answer)

    def test_a_wrong_number_is_told_with_the_right_one(self) -> None:
        """The words were right and stood in paragraph 9. The answer sent its reader to paragraph 7, and nothing told."""
        for answer in (
            f'"{self.COST}" [C-901/90, paragraph 7]@.', f'"{self.COST}" [C-901/90, para 7]@.', f'"{self.COST}" [C-901/90]@, para. 7.', f'"{self.COST}." (paragraph 7) [C-901/90]@', f'In paragraph 7 the Court held that "{self.COST}" [C-901/90]@.',
            f'"{self.COST}" [C-901/90, § 7]@.', f'"{self.COST}" [C-901/90, apartado 7]@.', f'"{self.COST}" [C-901/90, point 7]@.', f'"{self.COST}" [C-901/90, Rn. 7]@.', f"> It follows that {self.COST}.\n\n[C-901/90, paragraph 7]@",
            f'"{self.COST}" [C-901/90, paragraph 7 of the judgment]@.', f'"{self.COST}" [C-901/90]@, paragraph 7 of the judgment.',
        ):
            told = self.told(answer)
            self.assertEqual(len(told), 1, answer)
            self.assertIn("names paragraph 7 of the judgment, but these words stand in paragraph 9", told[0])
        self.assertIn("paragraphs 3 to 5 of", self.told(f'"{self.COST}" [C-901/90, paragraphs 3-5]@.')[0])
        self.assertEqual(len(self.told(f'"{self.COST}" (para 6), and in para 9 "{self.GOOD}" [C-901/90]@.')), 2)  # two numbers changed round

    def test_words_of_several_paragraphs_name_them_all(self) -> None:
        text = ENGLISH.replace("It is for the referring court to determine whether", f"As said, {self.GOOD}. It is for the referring court to determine whether")
        self.assertEqual(self.told(f'"{self.GOOD}" [C-901/90, paragraph 7]@.', text), [])
        self.assertIn("stand in paragraphs 6 and 7", self.told(f'"{self.GOOD}" [C-901/90, paragraph 9]@.', text)[0])

    def test_words_across_two_paragraphs_have_both_numbers(self) -> None:
        self.assertEqual(self.told(f'"{self.GOOD} [...] {self.COST}" [C-901/90, paras 6 and 9]@.'), [])
        for number, count in ((8, 0), (9, 0), (7, 1)):
            self.assertEqual(len(self.told(f'"no kite flies without wind. 9 It follows that the shop" [C-901/90, para {number}]@.')), count, number)

    def test_the_operative_part_has_no_number(self) -> None:
        self.assertIn("outside the numbered paragraphs", self.told('"must be interpreted as precluding a national rule that puts" [C-901/90, paragraph 9]@.')[0])

    def test_a_text_without_numbers_raises_nothing(self) -> None:
        bare = "\n".join(x for x in ENGLISH.splitlines() if not x.isdigit())
        listed = bare.replace("Costs", "1. a kite\n2. a string\n3. a tail\n4. a reel\n5. a wind\nCosts")  # a short list is no numbering of the text
        for text in (bare, listed):
            self.assertEqual(self.told(f'"{self.COST}" [C-901/90, paragraph 7]@.', text), [])

    def test_other_courts_and_what_is_no_judgment(self) -> None:
        dotted = "\n".join(f"{n}. Sentence {word} of the court says that kite {word} may fly over the field on this day." for n, word in enumerate("one two three four five six seven".split(), 1))
        told = lambda label, **record: self.told(f'"kite five may fly over the field" [{label}]@.', dotted, **{"celex": None, "act_status": None, **record})  # noqa: E731
        self.assertIn("stand in paragraph 5", told("Kite, para 3")[0])
        self.assertEqual(told("Kite, § 3"), [])  # elsewhere "§ 3" is a section of a law
        self.assertIn("stand in paragraph 5", told("Kite, § 3", itemid="001-999")[0])  # Strasbourg

    def test_a_number_that_is_not_certain_is_never_given(self) -> None:
        lines = [f"{n}. Paragraph {n} of this long text tells of the kite with number {n} and of its string." for n in range(1, 13)]
        whole = "\n".join(lines)
        self.assertEqual([numbering(whole).at(n) for n in (0, 4, 11)], [(1,), (5,), (12,)])
        cut = "\n".join([*lines[:5], "The string of the kite with no number is red.", *lines[6:]])  # the publisher left out 6, as EUR-Lex does with 72 in the French C-415/93
        self.assertEqual([numbering(cut).at(n) for n in (4, 5, 6)], [(5,), (5, 6), (7,)])
        twice = "\n".join([*lines[:5], "4. the red kite", "5. the blue kite", *lines[5:]])  # a list among the paragraphs
        self.assertEqual(numbering(twice).at(twice.splitlines().index("4. the red kite")), (4, 5))
        report = self.told('"The string of the kite with no number is red" [Kite, para 2]@.', cut, celex=None, act_status=None)
        self.assertIn("do not tell which", report[0])

    def test_the_forms_of_eur_lex(self) -> None:
        """1978: the number runs into the words. 2005: it stands before them. Since about 2010: on a line of its own, like the paragraphs of other judgments that are cited."""
        words = [f"WHOEVER HOLDS THE STRING NUMBER {'X' * n} ANSWERS FOR THE KITE ." for n in range(1, 9)]
        for form in ("{}{}", "{} {}", "{} . {}", "{}\n{}", "{}. {}", "[{}] {}"):
            body = "\n".join(form.format(n, w) for n, w in enumerate(words, 1))
            line = next(n for n, x in enumerate(body.splitlines()) if f" {'X' * 5} " in x)
            self.assertEqual(numbering(body).at(line), (5,), form)
        cited = ENGLISH.splitlines()
        self.assertEqual(numbering(ENGLISH).at(cited.index("and the case-law cited).")), (6,))


if __name__ == "__main__":
    unittest.main()
