"""Offline tests for fazan/de_by.py, on a small invented law in the form of BAYERN.RECHT."""
from __future__ import annotations

import contextlib
import io
import unittest
from unittest import mock

from fazan import de_by, law as law_command
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.applicable import gap_id
from fazan.de_laender import Unit
from tests.country import CountryCase

SITE = "https://www.gesetze-bayern.de/Content/Document/"
WORDS = "Wer ein Boot vermietet, meldet dies der Gemeinde."
TITLE = "Bayerisches Bootsgesetz (BayBootG) in der Fassung der Bekanntmachung vom 19. April 2000 (S. 340)"


def register(*changes: str, title: str = TITLE) -> bytes:
    rows = "".join(f"<tr><td></td> <td>{n}) {c}</td></tr>" for n, c in enumerate(changes, 1))
    return f"<html><table><tr><td><strong>225</strong></td><td><strong>Boote</strong></td></tr><tr><td>1-I</td><td><a href='BayBootG'>{title} </a></td></tr>{rows}<tr><td>2-I</td><td><a href='BayHafV'>Hafenverordnung (HafV) vom 1. Mai 2010 (S. 9)</a></td></tr></table></html>".encode()


def article(number: str, title: str, *lines: str) -> str:
    return f"<div class='cont'><div class='paraheading'><div class='absatz paranr'>{number}</div> <div class='absatz paratitel'>{title}</div></div>{''.join(x if x.startswith('<') else f'<div class=\"absatz paratext\">{x}</div>' for x in lines)}</div>"


FINAL = article("Art. 9", "Inkrafttreten", "Dieses Gesetz tritt am 1. Juli 1949 in Kraft<sup><a href='#FN1' class='footnotelink-down'>*)</a></sup>.", "<div class='fn-container'><div class='absatz fn'><a id='FN1'></a>*) [Amtl. Anm.:] Betrifft die ursprüngliche Fassung.</div></div>")
BODY = article("Art. 4", "Meldung", f"(1) <sup class='satznr'>1</sup>{WORDS} <sup class='satznr'>2</sup>Er meldet", "<dl><dt>1.</dt><dd><div class='absatz paratext'>die Zahl der Boote.</div></dd><dd class='clearer'></dd></dl>") + article("Art. 5", "", "").replace("<div class='absatz paratitel'></div>", "<span class='paratitel'>(aufgehoben)</span>") + FINAL


def page(since: str, last: str = "", body: str = BODY, slug: str = "BayBootG") -> bytes:
    return f"<html><a href='/Content/Pdf/{slug}?all=True'></a><div id='content'><div id='doc-metadata'>BootG Text gilt ab: {since} Fassung: 19.04.2000</div><div class='cont'><h1>Bootsgesetz</h1><div class='absatz standangabe'>Vollzitat: Bootsgesetz vom 19. April 2000{last and f', das zuletzt durch Gesetz vom {last} geändert worden ist'}</div></div>{body}</div></html>".encode()


class Bayern(CountryCase):
    module, act, article, place = de_by, "de-by/BayBootG", "4", "de-by"

    def given(self, since: str, *changes: str, last: str = "", **more: str) -> None:
        self.site[SITE + "ffn"] = register(*changes, **more)
        self.site[SITE + "BayBootG/true"] = page(since, last)

    def setUp(self) -> None:
        super().setUp()
        self.given("25.05.2018", "Art. 9 geänd. (§ 1 G v. 10.04.2007, S. 281)", "Art. 4 geänd. (§ 1 V v. 26.03.2019, S. 98, 599)", last="26. März 2019")

    def fails(self, code: int, words: str, *args: str) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as stop, mock.patch("sys.argv", ["law", self.code, *args, "--out", str(self.dir / "sources")]):
            law_command.main()
        self.assertEqual(stop.exception.code, code, err.getvalue())
        self.assertIn(words, err.getvalue())

    def test_the_text_gilt_ab_of_a_page_proves_nothing_alone(self) -> None:
        """The press act has one of 2018 and holds words of 2019."""
        self.assertEqual(self.compare("2018-07-01")[0]["decision"], "incomplete")
        self.assertEqual(self.compare("2019-06-01")[0]["decision"], "incomplete")
        record, saved = self.compare("2021-05-04")
        self.assertEqual((record["decision"], record["article"]), ("same", "Art. 4"))
        self.assertIn(f"(1) {WORDS} Er meldet\n1. die Zahl der Boote.", saved)

    def test_the_checks_on_a_quotation(self) -> None:
        record, _ = self.compare("2021-05-04")
        rest = " ".join(f"Not looked into: [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])
        self.assertTrue((said := self.check(f'"{WORDS}" [Art. 4]({self.file(record)}#day1). {rest}', "2021-05-04")).startswith("passed"), said)
        self.assertIn("not found word for word", self.check(f'"{WORDS.replace("Boot", "Schiff")}" [Art. 4]({self.file(record)}#day1). {rest}', "2021-05-04"))
        record, _ = self.compare("2018-07-01")
        self.assertTrue(self.check(f'"{WORDS}" [Art. 4]({self.file(record)}#day1). {rest}', "2018-07-01").startswith("blocked"))

    def test_an_article_that_no_change_touched_for_ten_years(self) -> None:
        self.assertEqual(self.compare("2018-07-01", article="9")[0]["decision"], "same")
        self.assertEqual(self.compare("2012-07-01", article="9")[0]["decision"], "incomplete")
        self.assertEqual(self.compare("1999-07-01", article="9")[0]["decision"], "incomplete")

    def test_a_change_newer_than_the_text_is_told(self) -> None:
        self.given("01.05.2026", "mehrfach geänd. (G v. 08.12.2026, S. 745)", last="8. Dezember 2026")
        record, _ = self.run_law("text", self.act, "--article", "4")
        self.assertTrue(any("gives no day for its start: G v. 08.12.2026" in g for g in record["gaps"]))
        self.fails(EXIT_UPSTREAM, "changed after that day", "text", self.act, "--article", "4", "--as-of", "20261201")
        self.fails(EXIT_UPSTREAM, "not known here whether", "text", self.act, "--article", "4", "--as-of", "20261220")

    def test_a_change_that_the_register_does_not_have_yet(self) -> None:
        self.given("01.02.2025", last="8. Januar 2025")
        self.assertEqual(self.compare("2024-05-04")[0]["decision"], "incomplete")

    def test_what_a_line_of_the_register_touches(self) -> None:
        def touched(what: str, *keys: str) -> list[bool]:
            return [de_by.touches(what, Unit("Artikel", k, k)) for k in keys]
        self.assertEqual(touched("Art. 7, 57 und 81a geänd.", "7", "57", "81a", "8", "82"), [True, True, True, False, False])
        self.assertEqual(touched("Art. 10 a eingef.", "10a", "11"), [True, False])
        self.assertEqual(touched("Art. 5 bis 9 aufgeh.", "4", "5", "7b", "9", "10"), [False, True, True, True, False])
        self.assertEqual(touched("IÜ und mehrfach geänd.", "3"), [True])
        self.assertEqual(touched("Inhaltsübersicht aufgeh.", "3"), [False])
        self.assertEqual(touched("Zweiter Teil Abschnitt 1 neu gef.", "30"), [True])
        self.assertEqual(touched("Bezeichnungen angepasst", "30"), [True])

    def test_a_line_that_cannot_be_read_blocks_older_days(self) -> None:
        self.given("25.05.2008", "etwas ohne Tag")
        self.assertEqual(self.compare("2020-05-04", article="9")[0]["decision"], "incomplete")

    def test_a_ruling_in_the_register_is_told(self) -> None:
        self.given("25.05.2008", "(Urteil v. 09.05.2016, S. 89)")
        self.assertTrue(any("Urteil v. 09.05.2016" in g for g in self.compare("2021-05-04")[0]["gaps"]))

    def test_repealed_missing_and_broken(self) -> None:
        self.assertEqual(self.run_law("text", self.act, "--article", "5")[0]["act_status"], "not_in_force")
        self.assertIn("note, not law] *) [Amtl. Anm.:]", self.run_law("text", "de-by/bayBootG")[1])
        self.fails(EXIT_NOT_FOUND, "has no 99", "text", self.act, "--article", "99")
        self.fails(EXIT_NOT_FOUND, "no act or ordinance de-by/Nix", "text", "de-by/Nix")
        self.fails(EXIT_USAGE, "is not a law of Bayern", "text", "Bootsgesetz")
        self.site[SITE + "BayBootG/true"] = page("25.05.2018", slug="Anderes")
        self.fails(EXIT_UPSTREAM, "did not give the text", "text", self.act)
        self.site[SITE + "ffn"] = b"<html>Wartung</html>"
        self.fails(EXIT_UPSTREAM, "did not give the list of laws", "text", self.act)

    def test_a_new_act_starts_on_the_day_it_names(self) -> None:
        self.given("01.03.2025", title="Bayerisches Bootsgesetz (BayBootG) vom 10. Februar 2025 (S. 3)")
        self.site[SITE + "BayBootG/true"] = page("01.03.2025", body=BODY.replace("1. Juli 1949", "1. März 2025"))
        self.assertEqual(self.compare("2025-02-20")[0]["act_status"]["day1"], "not_yet_in_force")
        self.assertEqual(self.compare("2025-04-20")[0]["decision"], "same")

    def test_search(self) -> None:
        self.assertEqual([r["id"] for r in self.search("bootsgesetz")], ["de-by/BayBootG"])


if __name__ == "__main__":
    unittest.main()
