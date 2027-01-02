"""Finding the citations of a text. Invented sentences; no site is asked."""
import unittest

from fazan import cited
from fazan.act import recognise


def laws(text: str, **known: str) -> list[tuple[str, str, str]]:
    return [((c.act.id or c.act.number) if c.act else "", c.article, c.paragraph) for c in cited.laws(text, known)]


class Laws(unittest.TestCase):
    def test_a_law_by_its_number_its_short_name_and_its_abbreviation(self) -> None:
        text = "El artículo 9.1 de la Ley 29/1994, de Arrendamientos Urbanos (LAU), y el art. 36.4 LAU. El artículo 1.973 del Código Civil. Art. 441.1 bis LEC. El artículo 27 bis de la Constitución Española."
        self.assertEqual(laws(text), [("Ley 29/1994", "9", "1"), ("Ley 29/1994", "36", "4"), ("BOE-A-1889-4763", "1973", ""), ("BOE-A-2000-323", "441", "1"), ("BOE-A-1978-31229", "27 bis", "")])

    def test_the_act_can_stand_far_behind_its_article(self) -> None:
        text = "El artículo 102 del texto refundido de la Ley General para la Defensa de los Consumidores y Usuarios y otras leyes complementarias, aprobado por el Real Decreto Legislativo 1/2007, da catorce días."
        self.assertEqual([act for act, article, _ in laws(text) if article == "102"], ["BOE-A-2007-20555"])

    def test_several_articles_of_one_act(self) -> None:
        self.assertEqual(laws("Los arts. 103 y 104 LAU, y los artículos 7 a 9 del Código Civil."), [("BOE-A-1994-26003", "103", ""), ("BOE-A-1994-26003", "104", ""), ("BOE-A-1889-4763", "7", ""), ("BOE-A-1889-4763", "9", "")])
        self.assertEqual(laws("§§ 536, 536a BGB"), [("de/bgb", "536", ""), ("de/bgb", "536a", "")])

    def test_eu_acts_of_every_age(self) -> None:
        for text, number in (("Regulation (EU) 2016/679", "32016R0679"), ("Regulation (EC) No 261/2004", "32004R0261"), ("Directive 93/13/EEC", "31993L0013"), ("Directiva 2011/83/UE", "32011L0083"), ("Reglamento (UE) n.º 1215/2012", "32012R1215"),
                             ("Verordnung (EG) Nr. 593/2008", "32008R0593"), ("Directive (EU) 2019/771", "32019L0771"), ("Regulation (EU) 2022/2065", "32022R2065"), ("règlement (CE) n° 1371/2007".replace("r", "R", 1), "32007R1371")):
            self.assertEqual([a.id for a in cited.acts(f"Under {text}, which applies.")], [number], text)

    def test_a_paragraph_in_each_way_of_writing_it(self) -> None:
        for text in ("Article 30(5) GDPR", "Article 30, paragraph 5, of the GDPR", "el apartado 5 del artículo 30 del RGPD", "artículo 30, apartado 5, del RGPD", "artículo 30.5 RGPD", "Art. 30 Abs. 5 DSGVO"):
            self.assertEqual(laws(text), [("32016R0679", "30", "5")], text)

    def test_german_codes_stand_behind_the_paragraph(self) -> None:
        self.assertEqual(laws("Nach § 573 Abs. 2 Nr. 1 BGB, § 1 Abs. 2 KSchG und § 147 SGB III."), [("de/bgb", "573", "2"), ("de/kschg", "1", "2"), ("de/sgb_3", "147", "")])
        for number in ("de/bgb", "de/sgb_3", "de/kschg"):
            self.assertTrue(recognise(number))

    def test_an_act_named_before_is_taken_with_a_mark(self) -> None:
        found = cited.laws("The GDPR applies. Article 7 says so.")
        self.assertEqual([(c.article, c.guessed) for c in found], [("7", True)])
        self.assertFalse(cited.laws("The GDPR, Article 7, says so.")[0].guessed)

    def test_an_article_without_any_act_is_not_dropped(self) -> None:
        self.assertEqual(laws("Article 7 says so."), [("", "7", "")])
        self.assertEqual(laws("Section 21 of the Letting Act says so.", **{"the Letting Act": "ukpga/1988/50"}), [("ukpga/1988/50", "21", "")])

    def test_an_act_named_alone_is_told_once(self) -> None:
        self.assertEqual(laws("La Ley 39/2015 y otra vez la Ley 39/2015."), [("Ley 39/2015", "", "")])

    def test_the_next_act_belongs_to_the_next_article(self) -> None:
        self.assertEqual(laws("Según el artículo 5 CE, el artículo 9 LAU."), [("BOE-A-1978-31229", "5", ""), ("BOE-A-1994-26003", "9", "")])
        self.assertEqual(laws("GDPR, art. 6; LAU, art. 9."), [("32016R0679", "6", ""), ("BOE-A-1994-26003", "9", "")])

    def test_provisions_that_are_no_articles(self) -> None:
        self.assertEqual(laws("La disposición transitoria segunda de la Ley 29/1994."), [("Ley 29/1994", "disposición transitoria segunda", "")])
        self.assertEqual(laws("Annex III to Regulation (EU) 2024/1689"), [("32024R1689", "Annex III", "")])

    def test_ordinary_words_are_no_laws(self) -> None:
        for text in ("El contrato de 2 de mayo.", "ET phoned home.", "He paid 29/1994 pesetas.", "The state of the art is high.", "Your parts 9 and 10 have arrived."):
            self.assertEqual([x for x in laws(text) if x[1]], [], text)

    def test_every_short_name_is_a_law_that_is_recognised(self) -> None:
        self.assertEqual([n for n in cited.short_names().values() if not recognise(n)], [])


class Judgments(unittest.TestCase):
    def test_each_court_is_asked_by_its_own_command(self) -> None:
        for text, command in (
            ("STC 32/2019", ("es", "tc", "text", "STC 32/2019")), ("Case C-311/18", ("eu", "text", "62018CJ0311")), ("asunto T-7/99", ("eu", "text", "61999TJ0007")), ("576 U.S. 644", ("us-courts", "text", "576 U.S. 644")),
            ("925 F.3d 1339", ("us-cases", "text", "925 F.3d 1339")), ("69 Cal. 2d 108", ("us-cases", "text", "69 Cal. 2d 108")), ("[2021] IESC 12", ("courts", "text", "ie", "[2021] IESC 12")),
            ("BGH, Urteil vom 13. April 2011 - VIII ZR 220/10", ("de-courts", "text", "VIII ZR 220/10")), ("application no. 5029/71", ("hudoc", "search", 'appno:"5029/71"')), ("ECLI:NL:HR:2020:1", ("nl-courts", "text", "ECLI:NL:HR:2020:1")),
        ):
            self.assertEqual([j.command for j in cited.judgments(f"See {text}, which decides.")], [command], text)

    def test_a_court_without_a_source_is_told_and_not_asked(self) -> None:
        for text in ("STS 494/2020", "[2020] UKSC 1", "SAP de Madrid 12/2020", "2019 WL 1234567"):
            self.assertEqual([j.command for j in cited.judgments(f"See {text}.")], [()], text)

    def test_no_number_is_taken_twice(self) -> None:
        self.assertEqual(len(cited.judgments("ECLI:EU:C:2020:559, C-311/18; STC 1/2000")), 3)

    def test_the_words_around_a_judgment_stay_in_its_paragraph(self) -> None:
        one = cited.judgments("Otra cosa dice el punto anterior.\n\nAsí lo confirmó la STC 999/2019, entre Faro y Puerto.\n\nFin.")[0]
        self.assertEqual((one.beside, one.before), ("Así lo confirmó la STC 999/2019, entre Faro y Puerto.", "Así lo confirmó la"))
        long = cited.judgments("indemnización " * 30 + "STC 999/2019")[0]
        self.assertEqual(set(long.beside.split()), {"indemnización", "STC", "999/2019"}, "no half word")

    def test_which_act_an_article_belongs_to(self) -> None:
        def read(text: str) -> list[tuple[str, str]]:
            return [(c.article, (c.act.id or c.act.number) if c.act and not c.guessed else "?") for c in cited.laws(text) if c.article]

        self.assertEqual(read("LAU, art. 9, y Ley 5/2000, art. 3"), [("9", "BOE-A-1994-26003"), ("3", "Ley 5/2000")])
        self.assertEqual(read("El artículo 5 lo dice, y el artículo 9 de la LAU también."), [("5", "?"), ("9", "BOE-A-1994-26003")])
        self.assertEqual(len(cited.acts("la Ley Orgánica de Protección de Datos Personales y garantía de los derechos digitales")), 1, "a name inside a longer name is no second law")
        alone = [c for c in cited.laws("La LAU regula esto. El artículo 9 de la LAU dice cuánto. Véase la Ley 5/2000.") if not c.article]
        self.assertEqual([c.act.words for c in alone], ["Ley 5/2000"], "a law that is cited with an article is not named again")

    def test_a_number_that_looks_like_a_year(self) -> None:
        self.assertEqual(cited.celex("R", "1987", "2006"), "32006R1987")
        self.assertEqual(cited.celex("R", "2016", "1999"), "32016R1999")


if __name__ == "__main__":
    unittest.main()
