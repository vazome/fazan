"""Somebody who knows the law and not the article gets its list of provisions and the file to search in."""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fazan import contents, kit, law
from fazan._http import EXIT_NOT_FOUND, EXIT_OK, EXIT_USAGE, Call, write_artifact

OLD = """### preambulo [vigente desde 19950101; norma BOE-A-1994-1]
El faro importa.

TÍTULO I
De los fareros

### a1 — Artículo 1 [vigente desde 19950101; norma BOE-A-1994-1]
Artículo 1. Objeto.
Esta ley trata de los faros.

### a2 — Artículo 2 [vigente desde 19950101; norma BOE-A-1994-1]
Artículo 2.
El farero enciende la luz al anochecer y la apaga al amanecer.

### a3 — Artículo 3 [REMOVED since 20000101, NOT IN FORCE; vigente desde 19950101; norma BOE-A-1994-1]
Artículo 3. Aceite.
El aceite se pesa.
"""
NEW = OLD.replace("al anochecer", "a las ocho") + "\n### a4 — Artículo 4 [vigente desde 20200101; norma BOE-A-2019-1]\nArtículo 4. Gatos.\nCada faro tiene un gato.\n"
EU = "Article 1\nSubject\nThis Regulation is about trams.\nArticle 2\nEntry into force\nIt enters into force on 1 January 2020.\n"
DAYS = {"signed": "20100101", "today": "20270101"}


class Contents(unittest.TestCase):
    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.dir = Path(held.name)
        self.texts = {"2010-01-01": OLD, "2027-01-01": NEW}
        self.asked: list[list[str]] = []
        patch = mock.patch.object(law, "run", self.run_law)
        patch.start()
        self.addCleanup(patch.stop)

    def run_law(self, args: list[str], out: object = None, **_: object) -> Call:
        self.asked.append(args)
        if args[1] == "applicable":
            return Call([], code=EXIT_USAGE, error="[law] ERROR: name an article of BOE-A-1994-1")
        day = args[args.index("--as-of") + 1]
        if day not in self.texts:
            return Call([], code=EXIT_NOT_FOUND, error="[law] ERROR: did not exist yet")
        with contextlib.redirect_stdout(io.StringIO()):
            write_artifact(Path(str(out)), f"act_{day}.md", f"# Ley de Faros\n\n---\n{self.texts[day]}", kind="law", source_url="https://www.boe.es/x", retrieved_at="2027-01-01T00:00:00Z", version_or_as_of=day, extra={"id": "BOE-A-1994-1", "jurisdiction": "es", "official": True, "act_status": "in_force"})
        return Call([{"path": str(Path(str(out)) / f"act_{day}.md")}])

    def test_each_provision_with_its_line_in_the_file(self) -> None:
        said = contents.of("BOE-A-1994-1", "boe", DAYS, "ENG", self.dir)
        file = (self.dir / "sources" / "act_2010-01-01.md").resolve()
        self.assertTrue(said[0].startswith(f"THE WHOLE LAW as it stood on signed 2010-01-01 is in {file} ("), said[0])
        self.assertTrue(said[0].endswith("and then: fazan compare BOE-A-1994-1 ARTICLE signed=2010-01-01"), said[0])
        listed = said[said.index("Line and provision:") + 1 :]
        self.assertEqual([line.partition(" ")[2] for line in listed], ["Artículo 1. Objeto.", "Artículo 2. El farero enciende la luz al anochecer y la apaga al amanecer."])  # no preamble, and nothing removed
        lines = file.read_text(encoding="utf-8").splitlines()
        self.assertTrue(lines[int(listed[0].partition(" ")[0]) - 1].startswith("### a1 "))

    def test_what_has_other_words_on_a_later_date(self) -> None:
        said = contents.of("BOE-A-1994-1", "boe", DAYS, "ENG", self.dir)
        self.assertEqual(said[1], "On today 2027-01-01: act_2027-01-01.md. Other words or gone: Artículo 2, Artículo 4 (new)")
        self.texts["2027-01-01"] = OLD
        self.assertTrue(contents.of("BOE-A-1994-1", "boe", DAYS, "ENG", self.dir)[1].endswith("The same words"))

    def test_a_long_law_shows_its_titles(self) -> None:
        with mock.patch.object(contents, "MANY", 1):
            said = contents.of("BOE-A-1994-1", "boe", DAYS, "ENG", self.dir)
        self.assertEqual(said[2], "Line and part (its 2 provisions are too many to list):")
        self.assertEqual([line.partition(" ")[2] for line in said[3:]], ["TÍTULO I De los fareros"])

    def test_an_eu_act(self) -> None:
        self.texts = {"2027-01-01": EU}
        said = contents.of("32019R0001", "eu", {"today": "20270101"}, "ENG", self.dir)
        self.assertEqual([line.partition(" ")[2] for line in said[-2:]], ["Article 1. Subject", "Article 2. Entry into force"])

    def test_a_day_that_cannot_be_read_is_told(self) -> None:
        del self.texts["2010-01-01"]
        said = contents.of("BOE-A-1994-1", "boe", DAYS, "ENG", self.dir)
        self.assertIn("THE WHOLE LAW as it stood on today 2027-01-01", said[0])
        self.assertIn("The whole text of 2010-01-01 could not be read: did not exist yet", said)
        self.texts = {}
        self.assertEqual(len(contents.of("BOE-A-1994-1", "boe", DAYS, "ENG", self.dir)), 2)

    def test_compare_lists_a_law_that_does_not_say_when_it_starts(self) -> None:
        """The Civil Code: the command ended with a fault and no word on where its articles stand."""
        out, code = io.StringIO(), EXIT_OK
        self.texts = dict.fromkeys(["2010-01-01"], OLD)
        with mock.patch("sys.argv", ["fazan", "compare", "BOE-A-1994-1", "signed=2010-01-01", "--case", str(self.dir)]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            try:
                kit.main()
            except SystemExit as exc:
                code = int(exc.code or 0)
        self.assertEqual(code, EXIT_OK, out.getvalue())
        self.assertIn("NO ARTICLE WAS NAMED, so nothing was compared", out.getvalue())
        self.assertIn("Artículo 1. Objeto.", out.getvalue())
        self.assertNotIn("COMPLETE", out.getvalue())


if __name__ == "__main__":
    unittest.main()
