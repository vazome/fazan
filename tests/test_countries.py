"""Every country in `act.COUNTRIES` is wired up in all the places a reader or an agent looks."""
from __future__ import annotations

import importlib
from pathlib import Path
import tomllib
import unittest
from unittest import mock

from fazan import _law, kit, passages
from fazan.act import COUNTRIES, PLACES, REGIONS, recognise
from fazan.sources import find
from fazan.stored import official
from fazan.us_states import Reader
from fazan.us_states_table import STATES

ROOT = Path(__file__).resolve().parent.parent


class Countries(unittest.TestCase):
    def test_a_country_is_complete(self) -> None:
        sources = tomllib.loads((ROOT / "fazan/registry/sources.toml").read_text(encoding="utf-8"))["source"]
        skill = (ROOT / ".agents/skills/fazan-legal-sources/SKILL.md").read_text(encoding="utf-8")
        terms, readme = ((ROOT / f).read_text(encoding="utf-8") for f in ("docs/source-terms.md", "README.md"))
        for c in COUNTRIES.values():
            with self.subTest(c.name):
                self.assertTrue(callable(importlib.import_module(f"fazan.{c.code}").add_parser))
                named = recognise(c.example)
                self.assertEqual((named.jurisdiction, named.source, "applicable" in named.commands), (c.code, c.code, True))
                self.assertEqual(find(c.example)[0]["use"], f"fazan law {c.code} text {c.example}")
                self.assertTrue(official({"source_url": f"https://x{c.hosts[0]}/a"}))
                self.assertFalse(official({"source_url": f"https://x{c.hosts[0]}.example.org/a"}))
                self.assertIs(_law.CREDITS[c.code], c.credit)
                held = [s for s in sources if s.get("law") and s.get("command", "").startswith((f"fazan search --in {c.code} ", f"fazan search --{c.code} "))]
                self.assertTrue(held, "its entry in the registry names `fazan search --in`")
                self.assertTrue(any(s["id"] in {row.get("source") for row in find(c.name)} for s in held), "`sources find` leads there by the name of the country")
                self.assertIn(f"references/{c.code}.md", skill)
                self.assertTrue((ROOT / f".agents/skills/fazan-legal-sources/references/{c.code}.md").is_file())
                self.assertIn(c.hosts[0][1:], terms)
                self.assertIn("UK" if c.code == "uk" else c.name, readme)

    def test_a_us_state_is_complete(self) -> None:
        sources = tomllib.loads((ROOT / "fazan/registry/sources.toml").read_text(encoding="utf-8"))["source"]
        skills = ROOT / ".agents/skills/fazan-legal-sources"
        skill, reference = ((skills / f).read_text(encoding="utf-8") for f in ("SKILL.md", "references/us-states.md"))
        terms, readme, coverage = ((ROOT / f).read_text(encoding="utf-8") for f in ("docs/source-terms.md", "README.md", "docs/research/coverage.md"))
        for s in STATES.values():
            with self.subTest(s.name):
                reader = importlib.import_module(f"fazan.{s.reader}").Section
                self.assertTrue(issubclass(reader, Reader) and reader.search is not Reader.search and reader.read is not Reader.read)
                named = recognise(f"{s.example}/{s.article}")
                self.assertEqual((named.jurisdiction, named.id, "applicable" in named.commands), (s.code, s.example, True))
                self.assertEqual((kit._country(s.code), kit._country(s.name.lower())), (s.code, s.code))
                self.assertTrue(official({"source_url": f"https://x{s.hosts[0]}/a"}))
                self.assertFalse(official({"source_url": f"https://x{s.hosts[0]}.example.org/a"}))
                self.assertIs(_law.CREDITS[s.code], s.credit)
                held = [x["id"] for x in sources if x.get("law") and x.get("command", "").startswith(f"fazan search --in {s.code} ")]
                self.assertTrue(set(held) & {row.get("source") for row in find(s.name)}, "`sources find` leads there by the name of the state")
                self.assertIn(f"`{s.example}` + `{s.article}`", reference)
                self.assertIn(f"## {s.name}\n", reference)
                self.assertTrue(all(s.name in words for words in (skill, readme, coverage)))
                self.assertIn(s.hosts[0][1:], terms)

    def test_a_region_is_complete(self) -> None:
        sources = tomllib.loads((ROOT / "fazan/registry/sources.toml").read_text(encoding="utf-8"))["source"]
        skills = ROOT / ".agents/skills/fazan-legal-sources"
        skill = (skills / "SKILL.md").read_text(encoding="utf-8")
        terms, coverage = ((ROOT / f).read_text(encoding="utf-8") for f in ("docs/source-terms.md", "docs/research/coverage.md"))
        self.assertEqual(len(PLACES), len({p.name.lower() for p in PLACES.values()}), "two places have one name")
        for r in REGIONS.values():
            with self.subTest(r.name):
                self.assertTrue(callable(importlib.import_module(f"fazan.{r.module}").add_parser))
                reference = (skills / f"references/{r.module.replace('_', '-')}.md").read_text(encoding="utf-8")
                named = recognise(r.example)
                self.assertEqual((named.jurisdiction, named.id, "applicable" in named.commands), (r.code, r.example, True))
                self.assertEqual(find(r.example)[0]["use"], f"fazan law {r.code} text {r.example}")
                self.assertEqual((kit._country(r.code), kit._country(r.name.lower())), (r.code, r.code))
                self.assertTrue(official({"source_url": f"https://x{r.hosts[0]}/a"}))
                self.assertFalse(official({"source_url": f"https://x{r.hosts[0]}.example.org/a"}))
                self.assertIs(_law.CREDITS[r.code], r.credit)
                held = [x["id"] for x in sources if x.get("law") and x.get("command", "").startswith(f"fazan search --in {r.code} ")]
                self.assertTrue(set(held) & {row.get("source") for row in find(r.name)}, "`sources find` leads there by the name of the region")
                self.assertIn(f"`{r.example}` + `{r.article}`", reference)
                self.assertIn(f"## {r.name}\n", reference)
                self.assertIn(r.name, coverage)
                self.assertIn(f"references/{r.module.replace('_', '-')}.md", skill)
                self.assertIn(r.hosts[0][1:], terms)

    def test_a_country_is_named_by_its_code_or_its_name(self) -> None:
        import contextlib
        import io
        from fazan import law

        for said in ("uk", "UK", "united kingdom"):
            self.assertEqual(kit._country(said), "uk")
        with self.assertRaises(Exception) as bad:
            kit._country("Atlantis")
        self.assertIn("fazan sources find Atlantis", str(bad.exception))
        self.assertNotIn("Did you mean", str(bad.exception))
        with self.assertRaisesRegex(Exception, "Did you mean 'de' \\(Germany\\)"):
            kit._country("germny")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as cm:
            kit._country("list")
        self.assertEqual(cm.exception.code, 0)
        listed = out.getvalue()
        self.assertIn("Countries (", listed)
        self.assertIn("US states (", listed)
        self.assertIn("Regions (", listed)
        self.assertIn("us-ny  New York", listed)
        law_help = law.build_parser().format_help()
        for heading in ("Laws by country (", "US states:", "Regions:", "Courts and tribunals:", "Other sources:"):
            self.assertIn(heading, law_help)
        self.assertNotIn("{boe,eu,", law_help)

    def test_comparisons_of_every_place_are_made_again(self) -> None:
        """Up to edition 7 one was called the same though a printed rule named a day after the first date."""
        for code in ("es", "eu", *COUNTRIES, "de-nw", "us-ny", "au-qld"):
            self.assertGreaterEqual(passages.edition(code), 8, code)
        with mock.patch.object(passages, "_AGAIN", frozenset({"ch"})):  # one place alone can be asked for once more
            self.assertEqual((passages.edition("ch"), passages.edition("es")), (passages.EDITION + 1, passages.EDITION))

    def test_dates_in_the_languages_of_the_countries(self) -> None:
        for words, day in (("ab dem 1. Jänner 2020", "20200101"), ("met ingang van 1 maart 2015", "20150301"), ("a decorrere dal 1° giugno 2021", "20210601"), ("nach dem 31. Dezember 2018", "20181231"), ("a partir de 1 de março de 2020", "20200301"), ("até 31 de outubro de 2019", "20191031")):
            self.assertEqual(_law.dates_in(words), [day])
            self.assertTrue(_law.LIMIT.search(words), words)


if __name__ == "__main__":
    unittest.main()
