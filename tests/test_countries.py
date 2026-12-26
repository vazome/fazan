"""Every country in `act.COUNTRIES` is wired up in all the places a reader or an agent looks."""
from __future__ import annotations

import importlib
from pathlib import Path
import tomllib
import unittest

from fazan import _law, kit
from fazan.act import COUNTRIES, recognise
from fazan.sources import find
from fazan.stored import official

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

    def test_a_country_is_named_by_its_code_or_its_name(self) -> None:
        for said in ("uk", "UK", "united kingdom"):
            self.assertEqual(kit._country(said), "uk")
        with self.assertRaisesRegex(Exception, "fazan sources find Atlantis"):
            kit._country("Atlantis")

    def test_dates_in_the_languages_of_the_countries(self) -> None:
        for words, day in (("ab dem 1. Jänner 2020", "20200101"), ("met ingang van 1 maart 2015", "20150301"), ("a decorrere dal 1° giugno 2021", "20210601"), ("nach dem 31. Dezember 2018", "20181231"), ("a partir de 1 de março de 2020", "20200301"), ("até 31 de outubro de 2019", "20191031")):
            self.assertEqual(_law.dates_in(words), [day])
            self.assertTrue(_law.LIMIT.search(words), words)


if __name__ == "__main__":
    unittest.main()
