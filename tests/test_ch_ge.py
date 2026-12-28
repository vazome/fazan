"""Offline tests for fazan/ch_ge.py, on a small invented act in the form of SIL Genève."""
from __future__ import annotations

import contextlib
import io
from unittest import mock

from fazan import ch_ge, law as law_command
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from fazan.applicable import gap_id
from fazan.ch_ge import Unit, items, touches
from tests.country import CountryCase

BOOKS = "https://silgeneve.ch/legis/program/books/rsg/"
WORDS = "Quiconque loue une barque l’annonce à la commune."


def ref(n: int) -> str:
    return f'<sup><a href="!W!TAB_x.htm#FN{n}">({n})</a></sup>'


def article(number: str, title: str = "", *lines: str) -> str:
    return f'<div><p class="article">Art. {number}&nbsp;&nbsp;{title}</p>' + "".join(f'<p class="TexteTL">{x}</p>' for x in lines) + '<p class="retour2">&nbsp;</p></div>'


BODY = (
    '<p class="chapitre">Chapitre I Barques</p>'
    + article("1", "But", "La loi règle la location des barques sur 20 m<sup>2</sup>.")
    + article(f"2{ref(2)}", "Annonce", f"<sup>1</sup> {WORDS}", "<sup>2</sup> Elle paie une taxe.")
    + article(f"2A{ref(1)}", "Registre", "La commune tient un registre.")
    + article("3", "Taxe", "La taxe est de 10 francs.")
    + article("4", "Contrôle", "<sup>1</sup> La commune contrôle.", "<sup>2</sup> Elle fait rapport.")
    + article(f"5{ref(2)}")
    + article("6", "Amende", "L’amende est de 50 francs.")
    + '<div><p class="article">Art. 7 Port</p><p class="article">I. Principe</p><p class="Texte">Le port est ouvert.</p></div>'
    + '<p class="article">[Art. 8, 9]' + ref(1) + "</p>"
    + article("10", "Entrée en vigueur", "La présente loi entre en vigueur le 1er janvier 2010, à l’exception de l’article 6, qui entre en vigueur à une date fixée par le Conseil d’Etat.")
)
TABLE = (
    ("a. ad 3, 4/2 : (autre date d’entrée en vigueur)", "10.06.2009", "01.01.2012"),
    ("Modifications :", "", ""),
    ("1. n. : 2A; n.t. : 3 phr. 1; a. : 8, 9", "12.03.2015", "01.07.2015"),
    ("2. n.t. : 2/1; a. : 5", "14.02.2020", "01.05.2020"),
)


def page(*rows: tuple[str, str, str], body: str = BODY, top: str = "1er mai 2020", start: str = "1er janvier 2010") -> bytes:
    table = "".join(f"<tr>{''.join(f'<td><p>{c}</p></td>' for c in r)}</tr>" for r in (("RSG Intitulé", "Date d'adoption", "Entrée en vigueur"), ("Z 9 05 Loi sur les barques", "10.06.2009", "01.01.2010"), *rows))
    return (
        '<html><head><meta http-equiv="Content-Type" content="text/html; charset=windows-1252"></head><body><p>Texte en vigueur</p>'
        f'<p class="TexteTL">Dernières modifications au {top}</p><table><tr><td><p>Loi sur les barques (LBar)</p></td><td><p>Z 9 05</p></td></tr></table>'
        f'<p class="date">du 10 juin 2009</p><p class="vigueur">(Entrée en vigueur : {start})</p><p class="GC">Le GRAND CONSEIL décrète ce qui suit :</p>{body}<table>{table}</table></body></html>'
    ).encode("cp1252")


class Geneve(CountryCase):
    module, act, article, place = ch_ge, "ch-ge/z9_05", "2", "ch-ge"

    def setUp(self) -> None:
        super().setUp()
        self.given(*TABLE)

    def given(self, *rows: tuple[str, str, str], **more: str) -> None:
        self.site[BOOKS + "htm/rsg_z9_05.htm"] = page(*rows, **more)

    def decided(self, day: str, article: str) -> str:
        return str(self.compare(day, article=article)[0]["decision"])

    def fails(self, code: int, words: str, *args: str) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as stop, mock.patch("sys.argv", ["law", self.code, *args, "--out", str(self.dir / "sources")]):
            law_command.main()
        self.assertEqual(stop.exception.code, code, err.getvalue())
        self.assertIn(words, err.getvalue())

    def test_a_day_after_the_last_change_is_proven_and_one_before_it_is_not(self) -> None:
        record, saved = self.compare("2021-05-04", "2023-05-04")
        self.assertEqual((record["decision"], record["article"]), ("same", "Art. 2"))
        self.assertIn(f"1 {WORDS}\n2 Elle paie une taxe.", saved)
        self.assertNotIn("(2)", saved.split("decided")[0])
        self.assertEqual(self.decided("2020-04-30", "2"), "incomplete")
        self.assertEqual(self.decided("2010-01-01", "1"), "same")
        self.assertIn("20 m²", self.compare("2010-01-01", article="1")[1])

    def test_the_checks_on_a_quotation(self) -> None:
        for day, words, wanted in (("2021-05-04", WORDS, "passed"), ("2021-05-04", WORDS.replace("barque", "voiture"), "blocked"), ("2019-05-04", WORDS, "blocked")):
            record, _ = self.compare(day)
            rest = " ".join(f"Not looked into: [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])
            said = self.check(f'"{words}" [Art. 2]({self.file(record)}#day1). {rest}', day)
            self.assertTrue(said.startswith(wanted), said)

    def test_an_article_of_the_act_that_started_later(self) -> None:
        """Row a: article 3 as a whole, of article 4 one paragraph."""
        self.given(TABLE[0], top="1er janvier 2012")
        self.assertIn("NOT YET IN FORCE on this date: this article started on 20120101", self.compare("2011-05-04", article="3")[1])
        self.assertEqual(self.decided("2012-01-01", "3"), "same")
        self.assertEqual(self.decided("2011-05-04", "4"), "incomplete")
        self.assertEqual(self.decided("2012-01-01", "4"), "same")

    def test_the_closing_article_sets_one_apart_that_the_table_does_not_name(self) -> None:
        self.assertEqual(self.decided("2011-05-04", "6"), "incomplete")
        self.assertEqual(self.decided("2011-05-04", "1"), "same")

    def test_an_article_put_in_later_and_one_repealed(self) -> None:
        self.assertIn("NOT YET IN FORCE on this date: this article started on 20150701", self.compare("2015-06-30", article="2A")[1])
        self.assertEqual(self.decided("2015-07-01", "2A"), "same")
        for number, day in (("5", "2020-05-01"), ("9", "2015-07-01")):
            self.assertIn("NOT IN FORCE", self.compare(day, article=number)[1])
        self.assertEqual(self.decided("2020-04-30", "5"), "incomplete")

    def test_before_the_act(self) -> None:
        self.assertIn("NOT YET IN FORCE on this date: the act started on 20100101", self.compare("2009-12-31", article="1")[1])
        self.given(*TABLE, start="1er février 2010")
        self.assertEqual(self.decided("2010-01-15", "1"), "incomplete")

    def test_a_heading_inside_an_article(self) -> None:
        self.assertIn("I. Principe\nLe port est ouvert.", self.compare("2021-05-04", article="7")[1])

    def test_a_change_that_counts_backwards_and_one_to_come(self) -> None:
        self.given(("1. n.t. : 1", "21.06.2024", "01.01.2022"), ("2. n.t. : 1", "01.12.2026", "01.02.2027"), top="1er janvier 2022")
        record, saved = self.compare("2023-05-04", article="1")
        self.assertEqual(record["decision"], "same")
        self.assertTrue(any("a day before it" in g for g in record["gaps"]), record["gaps"])
        self.assertIn("in force 2027-02-01", saved)
        self.assertEqual(self.decided("2021-05-04", "1"), "incomplete")

    def test_a_change_that_the_table_does_not_have_yet(self) -> None:
        self.given(*TABLE, ("3. n.t. : 4", "01.12.2026", "01.02.2027"), top="1er juin 2026")
        self.assertEqual(self.decided("2026-05-04", "1"), "incomplete")
        self.assertEqual(self.decided("2026-06-01", "1"), "same")

    def test_a_page_that_has_the_words_of_a_day_to_come(self) -> None:
        self.given(("1. n.t. : 1", "01.12.2026", "01.01.2027"), top="1er janvier 2027")
        self.assertEqual(self.decided("2026-12-20", "1"), "incomplete")
        self.assertEqual(self.decided("2026-12-20", "4"), "same")

    def test_a_line_that_cannot_be_read_counts_for_every_article(self) -> None:
        for said in ("1. n.t. : directives 1 à 6", "1. n.t. : dénomination du département", "1. n.t. : rectification selon 7C/1, B 2 05", "1. divers"):
            self.given((said, "12.03.2018", "01.07.2018"), top="1er juillet 2018")
            self.assertEqual(self.decided("2017-05-04", "1"), "incomplete", said)
            self.assertEqual(self.decided("2018-07-01", "1"), "same", said)

    def test_a_line_that_goes_on_in_the_next_row(self) -> None:
        self.given(("1. n.t. : 2/1", "12.03.2018", "01.07.2018"), ("n.t. : 1", "", "01.01.2019"), top="1er janvier 2019")
        self.assertEqual(self.decided("2018-10-04", "1"), "incomplete")
        self.assertEqual(self.decided("2018-10-04", "2"), "same")

    def test_a_ruling_and_a_remark_are_told(self) -> None:
        self.given(("a. ad 1 : suppression des mots « sur le lac », selon arrêté du 22.09.2022", "—", "—"), ("1. n.t. : 6 [Décision du 3 mai 2021 sur effet suspensif (ad 6)]", "12.03.2020", "01.05.2020"))
        self.assertEqual(self.decided("2021-05-04", "1"), "incomplete")
        self.assertTrue(any("a court decided" in g for g in self.compare("2024-05-04", article="6")[0]["gaps"]))

    def test_what_the_words_of_a_line_touch(self) -> None:
        def touched(said: str, *keys: str) -> list[str]:
            return [next((how for _, what in items(said) if (how := touches(what, Unit(k, k, k)))), "") for k in keys]
        self.assertEqual(touched("n. : (d. : 1/2d-e >> 1/2e-f) 1/2d; n.t. : 10/3 phr. 2; a. : 14", "1", "10", "14", "2"), ["part", "part", "whole", ""])
        self.assertEqual(touched("n.t. : 33-35, 9A (note), chap. II", "33", "34", "35", "36", "9a", "9", "2"), ["whole", "whole", "whole", "", "part", "", ""])
        self.assertEqual(touched("n.t. : rectification selon 7C/1, B 2 05 (4/1, 5)", "4", "5", "7c", "2"), ["part", "whole", "", ""])
        self.assertEqual(touched("n.t. : remplacement de « a » par « b » : 3/1", "3", "4"), ["part", ""])
        self.assertEqual(touched("a. : 52/5 (Arrêt du 3 mai 2021, 2C_1/2020)", "52", "2"), ["part", ""])

    def test_no_such_article_or_act_and_a_broken_page(self) -> None:
        self.fails(EXIT_NOT_FOUND, "has no 77 today", "text", self.act, "--article", "77")
        self.fails(EXIT_NOT_FOUND, "no act in force", "text", "ch-ge/z9_06")
        self.fails(EXIT_USAGE, "is not an act of Genève", "text", "Z 9 05")
        self.site[BOOKS + "htm/rsg_z9_06.htm"] = page()
        self.fails(EXIT_UPSTREAM, "did not give the text", "text", "ch-ge/z9_06")

    def test_search_and_addresses(self) -> None:
        links = (("z9_05p01", "Z 9 05.01 Règlement sur les barques (RBar)"), ("z9_05", "Z 9 05 Loi sur les barques à l’étang (LBar)"), ("z9_07", "Z 9 07 Loi sur les ports"))
        self.site[BOOKS + "content.htm"] = ('<html><meta charset=windows-1252>' + "".join(f'<h3><a href="htm/rsg_{f}.htm">{t}</a></h3>' for f, t in links) + "</html>").encode("cp1252")
        self.assertEqual([r["id"] for r in self.search("barques")], ["ch-ge/z9_05", "ch-ge/z9_05p01"])
        self.assertEqual([r["id"] for r in self.search("etang")], ["ch-ge/z9_05"])
        for address in (BOOKS + "htm/rsg_z9_05p01.htm", "https://www.silgeneve.ch/legis/data/rsg_z9_05p01.htm?myVer=1#a"):
            self.assertEqual(getattr(recognise(address), "id", ""), "ch-ge/z9_05p01")
