"""What every saved law has to say about itself, and how the number of an act is read. The French act is invented: no country may pass by being unknown."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from fazan import evidence, kit, law, passages, quotes, sources, stored
from fazan._http import EXIT_USAGE, write_artifact
from fazan.act import numbers, recognise

WORDS = "Le gardien du phare allume la lampe avant le coucher du soleil."
FACTS = {"id": "LOI-1901-07", "jurisdiction": "fr", "official": True, "act_status": "in_force", "unmerged_changes": []}


def as_an_older_edition_wrote_it(folder: Path) -> None:
    """Take from the records what no file on a user's disk had before every law had to say it."""
    rows = [json.loads(line) for line in (folder / "manifest.jsonl").read_text().splitlines()]
    for row in rows:
        del row["jurisdiction"], row["official"]
        if row.get("unmerged_changes") == []:
            del row["unmerged_changes"]
    (folder / "manifest.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))


class SavedSource(unittest.TestCase):
    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.dir = Path(held.name)

    def problems(self, body: str = "", *, kind: str = "law", words: str = WORDS, source_url: str = "https://www.example.org/loi", **facts: object) -> str:
        """What the checker says of an answer that quotes this law. A fact given as None is left out of the record."""
        body = body or passages.heading("a12 — Article 12", ["in force since 20200101"]) + f"\n{WORDS}"
        extra = {k: v for k, v in {**FACTS, **facts}.items() if v is not None}
        with contextlib.redirect_stdout(io.StringIO()), mock.patch("fazan._http.LAW_FACTS", ()):  # as if another program had written it
            write_artifact(self.dir, "loi.md", f"# Loi\n\n---\n\n{body}\n", kind=kind, source_url=source_url, retrieved_at="2026-12-25T10:00:00Z", version_or_as_of="20261225", extra=extra)
        (self.dir / "answer.md").write_text(f'The law says "{words}" [Art. 12](loi.md).')
        with mock.patch("fazan._law._today8", return_value="20261225"):
            return " ".join(p["problem"] for p in evidence.verify(self.dir / "answer.md", {}, general=True)["problems"])

    def test_a_law_of_a_new_country_that_says_everything_can_be_quoted(self) -> None:
        self.assertEqual(self.problems(), "")

    def test_a_mark_this_program_does_not_know_is_not_a_wording_in_force(self) -> None:
        for mark in ("ABROGÉ; in force since 20200101", "in force since 20200101; ABROGÉ", "in force since 20200101 until 20210101", "ABROGÉ [L. 3]; in force since 20200101"):
            self.assertIn("the wording is marked", self.problems(f"### a12 — Article 12 [{mark}]\n{WORDS}"), mark)

    def test_the_marks_of_our_own_writers_are_known(self) -> None:
        for mark in ("vigente desde 20200101", "vigente desde unknown", "in force since 20200101", "in force since", "norma BOE-A-2010-1", "new wording from 20300101", "act as a whole starts 20200101, BOE starts this provision earlier", "ACT NOT IN FORCE since 20250520", "ACT NOT YET PUBLISHED, published 20200101", f"{passages.ANNULLED} or limited by a court, see the BOE note below", "applies in England and Wales only", "as first made, without later changes", "as first published", "consolidated 20200101", "original diario publication", "publicada 20200101"):
            self.assertFalse(passages.read(passages.heading("a5 — Artículo 5", [mark]))[0].marked, mark)
        for mark in ("CHECK: act repealed from 20200101", "REMOVED 20200101, NOT IN FORCE; last wording", "NOT YET IN FORCE, starts 20300101"):
            self.assertTrue(passages.read(passages.heading("a5 — Artículo 5", [mark]))[0].marked, mark)
        self.assertFalse(passages.read("### pr — [preambulo]")[0].marked)  # a title
        self.assertEqual(passages.read("### pr — [preambulo] [vigente desde 20200101]")[0].begins, "20200101")

    def test_words_proven_for_one_day_only(self) -> None:
        """Their file can be quoted for that day, and nobody can take the day for the start of the words."""
        mark = "text of the act on 20260102"
        shown = passages.read(passages.heading("a12 — Article 12", [mark]))[0]
        self.assertEqual((shown.marked, shown.begins), (False, "20260102"))
        self.assertEqual(self.problems(passages.heading("a12 — Article 12", ["text of the act on 20261225"]) + f"\n{WORDS}"), "")
        said = passages.plain_marks(shown.heading)
        self.assertIn("does not tell since when", said)
        self.assertNotIn("2026", said)

    def test_the_note_of_any_editor_is_not_the_law(self) -> None:
        body = f"{passages.heading('a12 — Article 12', ['in force since 20200101'])}\nLe texte.\n> [Légifrance note, not law] {WORDS}"
        self.assertIn("note", self.problems(body))
        self.assertTrue(passages.is_note(passages.note("Légifrance") + WORDS))

    def test_a_law_has_to_say_that_its_source_is_the_official_one(self) -> None:
        for kind in ("law", "judgment"):
            facts = {"act_status": None} if kind == "judgment" else {}
            self.assertEqual(self.problems(kind=kind, **facts), "")
            self.assertIn("does not say that it comes from the official source", self.problems(kind=kind, official=None, **facts))
            self.assertIn("is not from an official source", self.problems(kind=kind, official=False, **facts))
        for url in ("https://boe.es.example.org/x", "https://notboe.es/x", "https://example.org/https://www.boe.es/x"):
            self.assertIsNone(stored.official({"source_url": url}))
        for url in ("https://www.boe.es/x", "https://boe.es/x", "http://publications.europa.eu/resource/celex/32019L0771", "https://hudoc.echr.coe.int/x"):
            self.assertTrue(stored.official({"source_url": url}))

    def test_what_is_not_said_is_not_taken_as_good(self) -> None:
        self.assertIn("nothing shows whether LOI-1901-07 was amended", self.problems(unmerged_changes=None))
        self.assertIn("does not hold the changes", self.problems(unmerged_changes=["LOI-1902-01"]))
        self.assertIn("does not say whose law it holds", self.problems(jurisdiction=None))
        self.assertIn("contradicts itself", self.problems(id="BOE-A-2010-1"))
        self.assertIn("later modifications", self.problems(consolidated=False, fecha_vigencia="20200101"))
        self.assertEqual(self.problems(consolidated=False, fecha_vigencia="20200101", amended=False), "")

    def test_no_law_is_saved_without_these_facts(self) -> None:
        for fact in ("jurisdiction", "official", "act_status"):
            for kind in ("law", "comparison", "corrigendum"):
                with self.assertRaisesRegex(ValueError, fact):
                    write_artifact(self.dir, "x.md", "x", kind=kind, source_url="https://www.example.org", retrieved_at="x", extra={k: v for k, v in FACTS.items() if k != fact})
        self.assertEqual(list(self.dir.iterdir()), [])


class Acts(unittest.TestCase):
    def test_the_number_says_whose_law_it_is_and_what_can_be_done(self) -> None:
        for text, source, number, provision, compared in (
            ("BOE-A-2009-1", "boe", "BOE-A-2009-1", "", True),
            ("boe-a-2009-1", "boe", "BOE-A-2009-1", "", True),
            ("dogc-F-2017-90456", "boe", "DOGC-f-2017-90456", "", True),
            ("32014r0910", "eu", "32014R0910", "", True),
            ("32012D1218(01)", "eu", "32012D1218(01)", "", True),
            ("02014R0910-20241018", "eu", "02014R0910-20241018", "", False),
            ("32014R0910R(01)", "eu", "32014R0910R(01)", "", False),
            ("62011CJ0001", "eu", "62011CJ0001", "", False),
            ("ukpga/2001/7", "uk", "ukpga/2001/7", "", True),
            ("ukpga/Geo5/15-16/20", "uk", "ukpga/Geo5/15-16/20", "", True),
            ("https://www.legislation.gov.uk/id/ukpga/2001/7/section/4/2021-01-01", "uk", "ukpga/2001/7", "/section/4", True),
        ):
            found = recognise(text)
            assert found is not None, text
            self.assertEqual((found.source, found.id, found.provision, "applicable" in found.commands), (source, number, provision, compared))
            self.assertEqual(found.jurisdiction, {"boe": "es"}.get(source, source))
        for text in ("LOI-1901-07", "LEGISCTA000000000001", "BGBl. I S. 1", "16/2011", "2011/83/EU", "29", "", "https://www.example.org/ukpga/2001/7"):
            self.assertIsNone(recognise(text), text)

    def test_a_number_that_boe_gives_to_an_eu_act_is_no_spanish_law(self) -> None:
        self.assertIsNone(recognise("DOUE-L-2011-99999"))
        for ask in (lambda: kit._requests(["DOUE-L-2011-99999", "3"]), lambda: kit._requests(["BOE-A-2009-1", "2", "doue-l-2011-99999", "3"]), lambda: law.main()):
            err = io.StringIO()
            with self.assertRaises(SystemExit) as stop, contextlib.redirect_stderr(err), mock.patch("sys.argv", ["law", "boe", "text", "DOUE-L-2011-99999"]), mock.patch("fazan.boe._boe_json", side_effect=AssertionError("asked BOE")):
                ask()
            self.assertEqual(stop.exception.code, EXIT_USAGE)
            self.assertIn("use its EU number (CELEX)", err.getvalue())
        self.assertEqual(sources.find("DOUE-L-2011-99999")[0]["use"], "fazan search --eu WORDS")
        self.assertTrue(quotes._ID_ONLY.fullmatch("DOUE-L-2011-99999"))  # a number in quotation marks is no quotation

    def test_a_consolidated_text_is_the_same_act(self) -> None:
        self.assertEqual(numbers("02014R0910-20241018"), {"02014R0910", "32014R0910"})
        self.assertEqual(numbers("02025D01688-20260101"), {"02025D01688", "32025D01688"})
        for number in ("32014R0910", "ukpga/2001/7", "001-210077"):
            self.assertEqual(numbers(number), {number})

    def test_compare_refuses_what_it_cannot_compare(self) -> None:
        self.assertEqual(kit._requests(["ukpga/Geo5/15-16/20", "146", "DOGC-f-2017-90456", "32014r0910", "3"]), [("ukpga/Geo5/15-16/20", "146"), ("DOGC-f-2017-90456", None), ("32014R0910", "3")])
        for words, told in ((["LEGISCTA000000000001", "3"], "is not the number of a law"), (["62011CJ0001"], "but not compared"), (["BOE-A-2009-1", "62011CJ0001"], "but not compared")):
            err = io.StringIO()
            with self.assertRaises(SystemExit) as stop, contextlib.redirect_stderr(err):
                kit._requests(words)
            self.assertEqual(stop.exception.code, EXIT_USAGE)
            self.assertIn(told, err.getvalue())

        self.assertEqual(kit._requests(["BOE-A-2009-1", "02014R0910-20241018", "3"]), [("BOE-A-2009-1", None), ("32014R0910", "3")], "the act itself is read on each date")

    def test_the_finder_names_the_command(self) -> None:
        for query, use in (
            ("BOE-A-2009-1", "fazan law boe text BOE-A-2009-1"), ("https://www.boe.es/buscar/act.php?id=BOE-A-2009-1", "fazan law boe text BOE-A-2009-1"),
            ("02014r0910-20241018", 'fazan law eu text "02014R0910-20241018"'), ("32014R0910", 'fazan law eu text "32014R0910"'),
            ("ukpga/Geo5/15-16/20", "fazan law uk text ukpga/Geo5/15-16/20"), ("https://www.legislation.gov.uk/id/ukpga/2001/7/section/4", "fazan law uk text ukpga/2001/7/section/4"),
            ("https://www.legislation.gov.uk/ukpga/2001/7/2021-01-01", "fazan law uk text ukpga/2001/7/2021-01-01"),
        ):
            self.assertEqual((sources.find(query)[0]["answer"], sources.find(query)[0]["use"]), ("TOOL", use), query)

    def test_a_number_between_quotation_marks_is_not_a_quotation(self) -> None:
        from fazan.quotes import parse_units

        for number in ("BOE-A-2009-1", "ukpga/Geo5/15-16/20", "02014R0910-20241018", "gap-0a1b2c"):
            self.assertEqual(parse_units(f'The act "{number}" applies [here](x.md).')[0][0].quotes, [], number)
        self.assertTrue(parse_units('It takes "3 meses" [here](x.md).')[0][0].quotes)


if __name__ == "__main__":
    unittest.main()
