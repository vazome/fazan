"""`fazan law ... text --article` on the screen: what is cut says so, and nothing that changes an article may be missing without a word."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import tempfile
from typing import Any
import unittest
from unittest import mock

from fazan import _http, article, boe, law
from fazan.article import Named

NOTE = "> [Site note, not law] "
EU = """# EU Act 32030L0001 (ENG)

- **CELEX:** `32030L0001`

---

Directive (EU) 2030/1 on lanterns
Article 1
Scope
This Directive covers lanterns.
Article 2
Light
A lantern shall burn at night.
Article 3
Entry into force
This Directive shall enter into force on 1 March 2030.
Done at Brussels, 1 January 2030.
ANNEX I
Forms of lanterns
### CORRIGENDUM 32030L0001R(01) (2030-05-05), replaces the wording above where it says so
On page 2, Article 2:
for: 'night', read: 'dusk'.
"""


class Asked(unittest.TestCase):
    def test_several_and_one_whose_name_holds_a_comma(self) -> None:
        for value, place, wanted in (
            ("5, 7,66 ter", "boe", ["5", "7", "66 ter"]), ("9, disposición transitoria primera", "boe", ["9", "disposición transitoria primera"]), ("47-3,101", "us-states", ["47-3,101"]),
            ("77.1, 77.2", "us", ["77.1", "77.2"]), ("Art. 2, LGBl. Nr. 34/2013", "at-states", ["Art. 2, LGBl. Nr. 34/2013"]), ("Schedule 1, provision 5", "au", ["Schedule 1, provision 5"]),
            ("Art. 9, BGBl. I Nr. 3/2005, 4", "at", ["Art. 9, BGBl. I Nr. 3/2005", "4"]), ("4:12a, eerste lid", "nl", ["4:12a, eerste lid"]), ("sch 2, 7", "uk", ["sch 2", "7"]),
        ):
            self.assertEqual(article.split(value, place), wanted)

    def test_the_command_without_the_provision(self) -> None:
        self.assertEqual(article.without_article(["nl", "text", "X", "--article", "4", "--out", "x", "--as-of", "2020-01-01", "--json", "--art=5"]), (["nl", "text", "X", "--as-of", "2020-01-01"], ["4", "5"]))


class Words(unittest.TestCase):
    def test_a_long_provision_is_cut_with_the_place_of_the_rest(self) -> None:
        lines = ["### a1 — Article 1 [in force since 20200101]", *(f"Sentence {n} of this article." for n in range(40)), "### a1-2 — Article 1 [CHECK: the act has 2 provisions of this number]", "Other words."]
        out = article.words(lines, 11, "act.md", 300)
        self.assertEqual(out[: len(out) - 2], lines[: len(out) - 2])
        self.assertRegex(out[-2], r"^NOT SHOWN: \d+ characters more .* act\.md from line \d+ to 53$")
        self.assertEqual(out[-1], "### a1-2 — Article 1 [CHECK: the act has 2 provisions of this number] (line 52)", "a mark is a warning, also on words that are not shown")
        at = int(out[-2].split("from line ")[1].split()[0])
        self.assertEqual(lines[at - 11], f"Sentence {len(out) - 3} of this article.", "the first line that is not shown")

    def test_one_paragraph_longer_than_the_limit(self) -> None:
        out = article.words(["### a1 — Article 1", "word " * 900], 5, "act.md", 400)
        self.assertTrue(out[1].endswith("word [...]"))
        self.assertIn("from line 6 to 6", out[2])

    def test_notes_that_change_the_scope_come_before_the_others(self) -> None:
        notes = [f"{NOTE}Inserted by act {n}, {'x' * 180}" for n in range(30)] + [f"{NOTE}Repealed with savings for older leases"]
        out = article.words(["### a1 — Article 1", "Words.", *notes], 1, "act.md", 5000)
        self.assertIn(notes[-1], out)
        self.assertRegex(out[-1], r"^NOT SHOWN: \d+ more notes of the editors, in act\.md from line \d+$")
        full = article.words(["### a1 — Article 1 [CHECK: a doubt]", "Words.", *notes], 1, "act.md", 0)
        self.assertEqual(full[1:], ["### a1 — Article 1 [CHECK: a doubt] (line 1)", "NOT SHOWN: 31 more notes of the editors, in act.md from line 3"], "a full screen still has the marks, and the count of the notes")
        self.assertEqual(article.words(["### a1 — Article 1", "Words.", *notes[:3]], 1, "act.md", 5000)[2:], notes[:3])


class OnTime(unittest.TestCase):
    def test_transitional_ones_first_and_not_those_printed(self) -> None:
        listed = [Named("Article 1", "Scope"), Named("Article 8", "Entry into force", True), Named("Article 9", "Transitional rules", True)]
        line = article.on_time("x/1", listed, ["1"])
        self.assertLess(line.index("Article 9"), line.index("Article 8"))
        self.assertNotIn("Article 9", article.on_time("x/1", listed, ["article 9"]))
        self.assertNotIn("\n", line)

    def test_an_act_without_such_titles_names_its_last_provisions(self) -> None:
        line = article.on_time("x/1", [Named(f"Art. {n}") for n in range(1, 8)], ["2"])
        self.assertTrue(line.startswith("RULES ON TIME: no title") and '"Art. 6"; "Art. 7"' in line, line)

    def test_a_title_on_the_start_alone_does_not_hide_that_no_transitional_one_was_found(self) -> None:
        self.assertIn("No title says that it is transitional", article.on_time("x/1", [Named("Article 8", "Entry into force", True)], ["1"]))

    def test_what_could_not_be_listed_is_not_called_absent(self) -> None:
        self.assertTrue(article.on_time("x/1", [], ["2"]).startswith("NOT LOOKED FOR"))

    def test_more_than_fit_are_counted(self) -> None:
        self.assertIn("; and 8 more", article.on_time("x/1", [Named(f"T{n}", "Saving", True) for n in range(20)], []))

    def test_titles_in_many_languages(self) -> None:
        for title in ("Commencement", "Savings and transitional provisions", "Disposición transitoria primera", "Disposición final segunda", "Entrée en vigueur", "Übergangsvorschriften", "Inkrafttreten", "Änderung des Mietgesetzes", "Overgangsbepaling",
                      "Účinnost", "Přechodné ustanovení", "Przepisy przejściowe", "Pārejas noteikumu 1. punkts", "Seaduse jõustumine", "Voimaantulo", "Ikrafttredelse", "Yürürlük", "Geçici Madde 1", "附則第一条", "კანონის ამოქმედება", "Artigo 9: Entrada em vigor"):
            self.assertRegex(title, article._ON_TIME)
        for title in ("Savings accounts", "Definitions", "Kaution", "Plazo mínimo", "Prix", "Right of withdrawal", "Gefahr- und Lastenübergang", "Übergang der Neben- und Vorzugsrechte", "Overgang van onderneming", "Aufhebung der Ehe", "Änderung von Landpachtverträgen", "Geçiş hakkı", "Modification du contrat de travail", "Transit of goods"):
            self.assertNotRegex(title, article._ON_TIME)


class Close(unittest.TestCase):
    LISTED = [*(Named(f"Artículo {n}") for n in range(1, 30)), Named("Artículo 9 bis"), Named("Disposición transitoria primera", "", True), Named("Disposición final única", "", True)]

    def test_the_same_number_the_nearest_numbers_and_the_names_of_the_kind(self) -> None:
        self.assertEqual([n.name for n in article.close("9 ter", self.LISTED)][:2], ["Artículo 9", "Artículo 9 bis"])
        self.assertEqual([n.name for n in article.close("97", self.LISTED)][:2], ["Artículo 29", "Artículo 28"])
        book = [Named(f"Artikel 7:{n}") for n in range(1, 60)]
        self.assertEqual([n.name for n in article.close("7:9999", book)][:2], ["Artikel 7:59", "Artikel 7:58"])
        self.assertEqual({n.name for n in article.close("disposición transitoria cuarta", self.LISTED)}, {"Disposición transitoria primera", "Disposición final única"})

    def test_boe_lists_the_right_names_of_a_wrong_disposition(self) -> None:
        blocks = [{"id": "a1", "titulo": "Artículo 1"}, {"id": "dtprimera", "titulo": "Disposición transitoria primera"}, {"id": "dtsegunda", "titulo": "Disposición transitoria segunda"}, {"id": "df", "titulo": "Disposición final única"}]
        for asked, wanted in (("disposición transitoria novena", "dtprimera (Disposición transitoria primera), dtsegunda (Disposición transitoria segunda)"), ("dt9", "dtprimera"), ("da3", "Disposición final única")):
            with self.assertRaises(_http.Stop) as stop, contextlib.redirect_stderr(io.StringIO()):
                boe._resolve_boe_articles(blocks, asked, "BOE-A-2030-1")
            self.assertIn(wanted, stop.exception.reason)


class Command(unittest.TestCase):
    """The whole command on an invented source."""

    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.dir = Path(held.name)
        self.runs: list[list[str]] = []

    def save(self, name: str, body: str, **record: Any) -> None:
        _http.write_artifact(self.out, name, body, kind="law", source_url="https://law.example", retrieved_at=_http.now_iso(), citation_url="https://law.example", extra={"jurisdiction": "xx", "act_status": "in_force", "official": True, **record})

    def ask(self, source: str, *typed: str) -> tuple[int, list[str], str]:
        out, err, code = io.StringIO(), io.StringIO(), 0

        def do(a: Any) -> None:
            self.out = a.out
            if a.source == "eu":
                self.runs.append(["eu"])
                return self.save("eu.md", EU, celex="32030L0001", lang="ENG")
            self.runs.append([a.article])
            if a.article is None:
                return self.save("whole.md", "# Act\n\n---\n\n" + "\n".join(f"### {n} — Artikel {n}{': Inwerkingtreding' if n == 9 else ''}\nWoorden {n}." for n in range(1, 10)))
            if a.article not in "123456789":
                _http.die(f"the act has no {a.article}", _http.EXIT_NOT_FOUND, tool="law")
            _http.info(f"WARNING: open point of {a.article}", tool="law")
            self.save(f"{a.article}.md", f"# Act\n\n---\n\n### {a.article} — Artikel {a.article}\nWoorden {a.article}.\n{NOTE}Changed.", article=f"Artikel {a.article}")

        with mock.patch.object(law, "_do", do), mock.patch("sys.argv", ["law", source, "text", *typed, "--out", str(self.dir)]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                law.main()
            except SystemExit as exc:
                code = exc.code  # type: ignore[assignment]
        self.assertNotEqual(code, _http.EXIT_INTERNAL, err.getvalue())
        return code, out.getvalue().splitlines(), err.getvalue()

    def test_several_articles_and_one_that_is_not_there(self) -> None:
        code, out, err = self.ask("nl", "BWBR0000001", "--article", "4,44", "--article", "5")
        self.assertEqual(code, _http.EXIT_NOT_FOUND)
        self.assertEqual([out[0], out[1], out[2]], ["### 4 — Artikel 4", "Woorden 4.", f"{NOTE}Changed."])
        self.assertEqual(json.loads(out[3])["path"], (self.dir / "4.md").as_posix())
        self.assertIn("Woorden 5.", out)
        self.assertIn('"Artikel 9" Inwerkingtreding', out[-2])
        self.assertEqual(json.loads(out[-1])["path"], (self.dir / "5.md").as_posix())
        self.assertRegex(err, r"no 44(.|\n)*No provision was chosen in place of '44'")
        self.assertIn("WARNING: open point of 5", err)
        lines = [json.loads(line)["command"] for line in (self.dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(lines, [["law", "nl", "text", "BWBR0000001", "--article", n] for n in "45"], "each file can be asked for again alone")

    def test_a_whole_act_is_only_saved(self) -> None:
        code, out, _ = self.ask("nl", "BWBR0000001")
        self.assertEqual((code, len(out), json.loads(out[0])["path"]), (0, 1, (self.dir / "whole.md").as_posix()))

    def test_the_full_record_for_programs(self) -> None:
        _, out, _ = self.ask("nl", "BWBR0000001", "--article", "4,5", "--json")
        self.assertEqual([Path(json.loads(line)["path"]).name for line in out], ["4.md", "5.md"])
        self.assertIn("sha256", json.loads(out[0]))

    def test_the_same_provision_named_twice_and_one_reason_for_all(self) -> None:
        self.assertEqual(sum("Woorden 4." in line for line in self.ask("nl", "X", "--article", "4,4")[1]), 1)
        with mock.patch.object(law, "_do", lambda a: _http.die("no act X", _http.EXIT_NOT_FOUND)):
            err = io.StringIO()
            with mock.patch("sys.argv", ["law", "nl", "text", "X", "--article", "1,2,3,4"]), contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
                law.main()
        self.assertIn("NOT LOOKED UP, for the same reason: 3, 4", err.getvalue())

    def test_an_article_of_the_eu_with_its_corrigendum(self) -> None:
        code, out, _ = self.ask("eu", "32030L0001", "--article", "2")
        self.assertEqual((code, out[:3]), (0, ["Article 2", "Light", "A lantern shall burn at night."]))
        self.assertIn("for: 'night', read: 'dusk'.", out)
        self.assertIn('"3" Entry into force', out[-2])
        self.assertNotIn("This Directive covers lanterns.", out)
        self.assertRegex(self.ask("eu", "32030L0001", "--article", "1")[1][3], r"^### CORRIGENDUM .* does not seem to name article 1, see line 20 of")

    def test_the_text_of_the_eu_is_fetched_once_for_all_articles(self) -> None:
        out = self.ask("eu", "32030L0001", "--article", "1,2,3")[1]
        self.assertEqual(len((self.dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines()), 1)
        self.assertEqual([line for line in out if line.startswith("Article")], ["Article 1", "Article 2", "Article 3"])

    def test_an_article_that_the_eu_act_does_not_have(self) -> None:
        code, out, err = self.ask("eu", "32030L0001", "--article", "2a")
        self.assertEqual(code, _http.EXIT_NOT_FOUND)
        self.assertIn('no article \'2a\'', err)
        self.assertIn('"2" Light', err)
        self.assertIn("line 18: ANNEX I", err)
        self.assertNotIn("A lantern shall burn at night.", out)

    def test_articles_of_another_act_with_the_same_number_are_not_chosen_between(self) -> None:
        changing = EU.replace("A lantern shall burn at night.", "This is inserted in Directive 2020/9.\nArticle 3\nWicks\nA wick shall be long.").replace("### CORRIGENDUM", "###")
        with mock.patch(f"{__name__}.EU", changing):
            code, out, err = self.ask("eu", "32030L0001", "--article", "3")
        self.assertEqual(code, _http.EXIT_NOT_FOUND)
        self.assertIn("two articles have the number 3", err)
        self.assertNotIn("A wick shall be long.", out)
        with mock.patch(f"{__name__}.EU", changing):
            code, out, err = self.ask("eu", "32030L0001", "--article", "2")
        self.assertEqual(code, _http.EXIT_NOT_FOUND)
        self.assertIn("where article 2 ends is not certain", err)
        with mock.patch(f"{__name__}.EU", changing.replace("Directive 2020/9.", "Directive 2020/9:")):  # the colon tells which one is quoted
            code, out, err = self.ask("eu", "32030L0001", "--article", "3")
        self.assertEqual((code, out[0]), (0, "Article 3"), err)
        self.assertNotIn("A wick shall be long.", out)

    def test_an_article_before_the_heading_of_a_chapter_is_no_second_one(self) -> None:
        chapters = EU.replace("\nArticle 3\n", "\nCHAPTER II\nFINAL PROVISIONS\nArticle 3\n")
        self.assertNotEqual(chapters, EU)
        with mock.patch(f"{__name__}.EU", chapters):
            code, out, err = self.ask("eu", "32030L0001", "--article", "2")
        self.assertEqual((code, out[:3]), (0, ["Article 2", "Light", "A lantern shall burn at night."]), err)
        self.assertNotIn("CHAPTER II", out)

    def test_an_eu_text_in_a_language_whose_articles_are_not_known(self) -> None:
        code, _, err = self.ask("eu", "32030L0001", "--article", "2", "--lang", "DEU")
        self.assertEqual((code, self.runs), (_http.EXIT_USAGE, []))
        self.assertIn("ENG, SPA, FRA", err)

    def test_a_reader_who_leaves_is_no_fault_of_fazan(self) -> None:
        with self.assertRaises(BrokenPipeError):
            _http.call_command([], mock.Mock(side_effect=BrokenPipeError), echo=True)

    def test_nothing_new_is_fetched_to_list_the_provisions(self) -> None:
        with _http.capture_call([], offline=True), self.assertRaises(_http.Stop), mock.patch.object(_http, "rate_limit", side_effect=AssertionError):
            _http.cached_get("https://law.example/never-asked")


if __name__ == "__main__":
    unittest.main()
