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

    def test_the_same_article_again_in_one_paragraph_is_of_the_same_act(self) -> None:
        """It was taken for the act named last, and an article of the civil code was read in the place of the one on rents."""
        text = "El casero repara la casa (artículo 21.1 de la LAU y artículo 1554 del Código Civil). El inquilino puede repararla si es urgente (artículo 21.3)."
        self.assertEqual(laws(text)[-1], ("BOE-A-1994-26003", "21", "3"))
        self.assertEqual(laws(text.replace(". El inquilino", ".\n\nEl inquilino"))[-1], ("BOE-A-1889-4763", "21", "3"), "another paragraph: the act named last")
        self.assertEqual(laws(text.replace("(artículo 21.3)", "(artículo 22.3)"))[-1], ("BOE-A-1889-4763", "22", "3"))
        other = "Según el artículo 14 de la Constitución, todos son iguales. La Ley 39/2015, de 1 de octubre, lo repite (artículo 14.2)."
        self.assertIn(("Ley 39/2015", "14", "2"), laws(other), "an act that is named without an article waits for its own")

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

    def test_the_article_of_something_else_is_not_of_the_act_named_before(self) -> None:
        for other in ("del Convenio", "del contrato", "of the Convention"):
            found = cited.laws(f"El artículo 9 LAU no basta. Además, el artículo 8 {other} lo impide.")[-1]
            self.assertEqual((found.article, found.act, found.guessed), ("8", None, False), other)
        self.assertEqual(cited.laws("El artículo 9 LAU no basta. El artículo 8 de la Ley lo impide.")[-1].act.id, "BOE-A-1994-26003")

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


class Whose(unittest.TestCase):
    """Which act an article belongs to, and when nobody can tell."""

    def test_a_german_range_is_no_article_bis(self) -> None:
        self.assertEqual(laws("Nach §§ 12 bis 15 BGB gilt das."), [("de/bgb", "12", ""), ("de/bgb", "15", "")])
        for text in ("Nach §§ 12 bis § 15 BGB.", "Nach § 12 bis 15 BGB."):
            self.assertEqual(laws(text), [("de/bgb", "12", ""), ("de/bgb", "15", "")], text)
        self.assertEqual(laws("Nach Art. 12 bis Art. 15 DSGVO.")[0], ("32016R0679", "12", ""))
        self.assertEqual(laws("El artículo 27 bis 1 de la LAU."), [("BOE-A-1994-26003", "27 bis", "1")], "a range goes up")
        self.assertEqual(laws("Nach Art. 12 bis 15 DSGVO. Y el artículo 12 bis.1 LAU."), [("32016R0679", "12", ""), ("32016R0679", "15", ""), ("BOE-A-1994-26003", "12 bis", "1")])

    def test_an_act_can_stand_before_its_article(self) -> None:
        self.assertEqual(laws("También rigen la LAU artículo 9 y el Código Civil artículo 1902."), [("BOE-A-1994-26003", "9", ""), ("BOE-A-1889-4763", "1902", "")])
        self.assertEqual(laws("GDPR Article 6 and Directive 2011/83/EU Article 9."), [("32016R0679", "6", ""), ("32011L0083", "9", "")])
        self.assertEqual(laws("GDPR Article 6 as well as Directive 2011/83/EU Article 9."), [("32016R0679", "6", ""), ("32011L0083", "9", "")])
        self.assertEqual(laws("GDPR Article 6 and the LAU say so."), [("32016R0679", "6", ""), ("BOE-A-1994-26003", "", "")])
        self.assertEqual(laws("El artículo 9 LAU y el artículo 1902 del Código Civil."), [("BOE-A-1994-26003", "9", ""), ("BOE-A-1889-4763", "1902", "")])

    def test_an_act_with_a_name_that_is_not_known_is_not_the_one_before(self) -> None:
        for other in ("Under section 21 of the Housing Act 1988, notice is required.", "L'article 1240 du Code civil aussi.", "El artículo 8 del CEDH también.", "El artículo 101 del TFUE también.", "El artículo 5 de la Ley de Costas.", "Section 4 of the Act of 1988.", "L'article L. 121-1-1 du Code de la consommation.",
                      "Nach § 5 Abs. 1 der AGB.", "Nach § 5 Abs. 1 Satz 2 der AGB."):
            self.assertEqual([(a, n != "") for a, n, _ in laws(f"Article 6 of the GDPR applies. {other}")], [("32016R0679", True), ("", True)], other)
        for same in ("Article 7 of the Regulation does not apply.", "El artículo 10 de la Ley también.", "El artículo 11 de la misma ley.", "Article 8 of the Act applies here.", "Article 9 too.", "§ 5 des Gesetzes gilt."):
            self.assertEqual([a for a, _, _ in laws(f"Article 6 of the GDPR applies. {same}")], ["32016R0679"] * 2, same)
        self.assertEqual(laws("L'article 1240 du Code civil et le RGPD disent cela."), [("", "1240", ""), ("32016R0679", "", "")])

    def test_an_unknown_act_before_a_known_one_in_the_same_sentence(self) -> None:
        for text, name in {"Section 21 of the Housing Act 1988, unlike the GDPR, requires two months.": "Housing Act 1988", "El artículo 5 de la Ley de Costas, en relación con la LAU, lo dice.": "Ley de Costas", "L'article 1240 du Code civil, contrairement au RGPD, le dit.": "Code civil",
                           "El artículo 5 de la Ley de Costas y la LAU regulan eso.": "Ley de Costas", "El artículo 8 del Convenio y el artículo 9 LAU.": "Convenio", "El artículo 5 de la Ley de Costas y la nueva orden lo dicen.": "Ley de Costas"}.items():
            found = cited.laws(text)[0]
            self.assertEqual((found.act, found.of), (None, name), text)
        for text, act in {"El artículo 5 de la Ley de Costas (Ley 22/1988) lo dice.": "Ley 22/1988", "El artículo 5 de la Ley de Costas, Ley 22/1988, lo dice.": "Ley 22/1988", "Section 9 of the Consumer Rights Act 2015 (ukpga/2015/15).": "",
                          "El artículo 8 del texto refundido de la Ley de Aguas, aprobado por el Real Decreto Legislativo 1/2001, lo dice.": "Real Decreto Legislativo 1/2001"}.items():
            found = cited.laws(text)[0]
            self.assertEqual(found.act.number if found.act else "", act, text)

    def test_a_capital_behind_the_law_is_no_other_law(self) -> None:
        for text, act in {"Die Richtlinie 2011/83/EU (im Folgenden «die Richtlinie») gilt. Nach Art. 9 der Richtlinie Verbraucher ein Widerrufsrecht haben.": "32011L0083", "Article 6 of Regulation (EU) 2016/679 applies. Under Article 7 of the Regulation Member States shall act.": "32016R0679",
                          "Regulation (EU) 2016/679 (the Regulation) applies. Under Article 7 of the Regulation Member States may act.": "32016R0679"}.items():
            self.assertEqual(cited.laws(text)[-1].act.id, act, text)
        self.assertEqual(laws("La Ley 29/1994 (en adelante, la Ley) rige. El artículo 9 de la Ley España lo aplica.")[-1], ("Ley 29/1994", "9", ""))
        self.assertEqual(laws("La Ley 29/1994 (en adelante, la Ley) rige. El artículo 9 de la Ley Forestal lo aplica.")[-1], ("", "9", ""))

    def test_what_the_text_calls_an_act_that_is_not_known(self) -> None:
        for text, name in {"section 21 of the Housing Act 1988, notice": "Housing Act 1988", "L'article 1240 du Code civil s'applique.": "Code civil", "L'article L. 121-1 du Code de la consommation dit.": "Code de la consommation", "El artículo 8 del CEDH también.": "CEDH", "El artículo 5 de la Ley de Costas dice.": "Ley de Costas",
                           "Article 3 of the Convention says.": "Convention", "El artículo 7 de la Ley General de Faros y Señales Marítimas exige.": "Ley General de Faros y Señales Marítimas", "El artículo 5 del Contrato de arrendamiento dice": "Contrato de arrendamiento", "El artículo 5 lo dice.": "", "El artículo 9 LAU.": ""}.items():
            self.assertEqual([c.of for c in cited.laws(text)], [name], text)

    def test_a_short_name_at_the_end_of_the_same_bracket(self) -> None:
        text = "La Ley de Faros (texto refundido aprobado por el Real Decreto Legislativo 6/2031, LFARO) rige. La Ley 39/2031 también. El artículo 96.3 de la LFARO dice."
        self.assertEqual(laws(text)[-1], ("Real Decreto Legislativo 6/2031", "96", "3"))
        self.assertEqual(laws("La Ley 6/2031, LFARO) rige. El artículo 9 de la LFARO.")[-1], ("", "9", ""), "no bracket was opened")

    def test_what_a_text_calls_the_law_is_not_every_law(self) -> None:
        found = laws("La Ley 29/1994 (en adelante, la Ley) rige. El artículo 5 de la Ley de Costas dice. El artículo 9 de la Ley dice.")
        self.assertEqual(found, [("", "5", ""), ("Ley 29/1994", "9", "")])

    def test_courts_and_contract_terms_are_no_german_codes(self) -> None:
        self.assertEqual([a.id for a in cited.acts("§ 5 Abs. 1 der AGB. § 1 Abs. 2 Satz 2 BAG. § 3 OLG. § 1 KSchG.")], ["de/kschg"])

    def test_a_french_number_with_two_strokes(self) -> None:
        self.assertEqual(laws("L'article L. 121-1-1 et l'article L. 221-18."), [("", "L. 121-1-1", ""), ("", "L. 221-18", "")])


class Judgments(unittest.TestCase):
    def test_a_judgment_with_its_court_written_out(self) -> None:
        asked = lambda text: [j.command[3:] for j in cited.judgments(text)]  # noqa: E731
        for text in ("La Sentencia del Tribunal Constitucional 182/2021 lo anuló.", "El Tribunal Supremo aplicó la sentencia 182/2021 del Tribunal Constitucional.", "El Tribunal Supremo cita la sentencia del Tribunal Constitucional 182/2021.", "La sentencia 182/2021, de 26 de octubre, del Tribunal Constitucional, que el Tribunal Supremo aplicó."):
            self.assertEqual(asked(text), [("STC 182/2021",)], text)
        for text in ("La Sentencia del Tribunal Supremo 494/2020 lo dijo.", "La sentencia del Tribunal Supremo (Sala Primera) núm. 494/2020.", "El Tribunal Supremo, en la sentencia 494/2020, que el TC citó después.", "La Sentencia del Tribunal Superior de Justicia de Madrid 12/2020."):
            self.assertEqual(asked(text), [()], text)
        self.assertEqual(asked("La sentencia del TC aplica la Ley 29/1994."), [], "the number is that of the law")

    def test_the_name_of_a_case_without_what_stands_before_it(self) -> None:
        for text, name in {"En la STEDH López Ribalda y Otros contra España, se dijo.": "López Ribalda v. Spain", "So ECtHR, Handyside v. the United Kingdom.": "Handyside v. the United Kingdom", "CEDH X contre le Royaume-Uni.": "X v. the United Kingdom", "In ECHR case X v. France, no.": "X v. France",
                           "The ECtHR in M.S.S. v. Belgium and Greece.": "M.S.S. v. Belgium", "The ECtHR in A, B and C v. Ireland.": "A, B and C v. Ireland", "ECHR, De Souza v. France.": "De Souza v. France", "In La Rosa v. Italy the ECtHR.": "La Rosa v. Italy",
                           "The ECtHR in Y and Z v. Germany.": "Y and Z v. Germany", "En la STEDH A, B y C contra Irlanda.": "A, B and C v. Ireland", "The ECtHR in A., B. and C. v. Ireland.": "A., B. and C. v. Ireland", "Y López contra España, del TEDH.": "López v. Spain",
                           "The Court invalidated Privacy Shield. Faro v. Spain, says the ECtHR.": "Faro v. Spain"}.items():
            self.assertEqual([j.command[2] for j in cited.judgments(text)], [name], text)

    def test_each_court_is_asked_by_its_own_command(self) -> None:
        for text, command in (
            ("STC 32/2019", ("es", "tc", "text", "STC 32/2019")), ("Case C-311/18", ("eu", "text", "62018CJ0311")), ("asunto T-7/99", ("eu", "text", "61999TJ0007")), ("576 U.S. 644", ("us-courts", "text", "576 U.S. 644")),
            ("925 F.3d 1339", ("us-cases", "text", "925 F.3d 1339")), ("69 Cal. 2d 108", ("us-cases", "text", "69 Cal. 2d 108")), ("[2021] IESC 12", ("courts", "text", "ie", "[2021] IESC 12")),
            ("BGH, Urteil vom 13. April 2011 - VIII ZR 220/10", ("de-courts", "text", "VIII ZR 220/10")), ("application no. 5029/71", ("hudoc", "search", 'appno:"5029/71"', "--limit", "10")), ("ECLI:NL:HR:2020:1", ("nl-courts", "text", "ECLI:NL:HR:2020:1")),
        ):
            self.assertEqual([j.command for j in cited.judgments(f"See {text}, which decides.")], [command], text)

    def test_a_court_without_a_source_is_told_and_not_asked(self) -> None:
        for text in ("STS 494/2020", "[2020] UKSC 1", "SAP de Madrid 12/2020", "2019 WL 1234567"):
            self.assertEqual([j.command for j in cited.judgments(f"See {text}.")], [()], text)

    def test_a_number_without_its_court_goes_to_the_court_named_nearest(self) -> None:
        command = lambda text: [j.command for j in cited.judgments(text)]  # noqa: E731
        self.assertEqual(command("No es así. En la sentencia 12/2031, de 26 de octubre, el Tribunal Constitucional lo anuló."), [("es", "tc", "text", "STC 12/2031")])
        self.assertEqual(command("El TC, en el auto núm. 7/2030, lo inadmitió."), [("es", "tc", "text", "ATC 7/2030")])
        self.assertEqual(command("El Tribunal Constitucional calla. La Audiencia Provincial de Lugo, en la sentencia 44/2029, lo niega."), [()])
        self.assertEqual(command("Lo dijo la sentencia 44/2029.\n\nEl Tribunal Constitucional calla."), [()], "another paragraph names another court")
        self.assertEqual(command("El Tribunal Constitucional calla.\n\nLo dijo la sentencia 44/2029."), [()])
        self.assertEqual(command("La STC 31/2030 lo dijo."), [("es", "tc", "text", "STC 31/2030")])

    def test_a_case_of_strasbourg_by_its_name_alone(self) -> None:
        names = lambda text: [j.command[2] for j in cited.judgments(text) if j.command]  # noqa: E731
        self.assertEqual(names("En la sentencia de 1 de marzo de 2030, Faro Mar y otros contra España, el Tribunal Europeo de Derechos Humanos lo negó."), ["Faro Mar v. Spain"])
        self.assertEqual(names("TEDH: Del Río Alto c. Reino Unido; Çelik v. the Netherlands"), ["Del Río Alto v. the United Kingdom", "Çelik v. the Netherlands"])
        self.assertEqual(names("See Öz v. Turkey, European Court of Human Rights."), ["Öz v. Turkey"])
        self.assertEqual(names("Öz v. Turkey (application no. 1234/20), European Court of Human Rights."), ['appno:"1234/20"'], "the number is enough")
        self.assertEqual(names("El recurso de Pérez contra España ante el Juzgado."), [], "no word of that court")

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
