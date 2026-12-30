"""A day still to come: no source knows its law, so no text is given for it and no comparison calls the words the same."""
from __future__ import annotations

import contextlib
import importlib
import io
from pathlib import Path
import unittest
from unittest import mock

from fazan import _law, law
from fazan._http import EXIT_USAGE
from tests.country import CountryCase

AHEAD = "2099-01-01"


def _sites() -> list[type[CountryCase]]:
    """One invented site for each module and region."""
    found: dict[tuple[object, str], type[CountryCase]] = {}
    for path in sorted(Path(__file__).parent.glob("test_*.py")):
        if path.stem != Path(__file__).stem and "CountryCase" in path.read_text(encoding="utf-8"):
            for case in vars(importlib.import_module(f"tests.{path.stem}")).values():
                if isinstance(case, type) and issubclass(case, CountryCase) and getattr(case, "act", "") and getattr(case, "module", None):
                    found.setdefault((case.module, case.place), case)
    return list(found.values())


class ToCome(unittest.TestCase):
    def test_every_country(self) -> None:
        sites = _sites()
        self.assertGreater(len(sites), 45)
        for case in sites:
            with self.subTest(case.module.__name__, place=case.place):  # type: ignore[attr-defined]
                site = case("run_law")
                site.setUp()
                self.addCleanup(site.doCleanups)
                for whole in (False, True):
                    with self.assertRaises(SystemExit) as stop:
                        site.run_law("text", case.act, *([] if whole else ["--article", case.article]), "--as-of", AHEAD)
                    self.assertEqual(stop.exception.code, EXIT_USAGE)
                try:
                    record, _ = site.compare(AHEAD)
                except SystemExit as refused:
                    self.assertEqual(refused.code, EXIT_USAGE)
                else:
                    self.assertEqual(record["decision"], "incomplete")
                    self.assertIn("2099-01-01 is still to come", " ".join(record["gaps"]))
                site.doCleanups()

    def test_spain_and_the_eu(self) -> None:
        for how in (("boe", "text", "BOE-A-2010-1"), ("eu", "text", "32019L0771")):
            err = io.StringIO()
            with mock.patch("sys.argv", ["law", *how, "--as-of", AHEAD]), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as stop:
                law.main()
            self.assertEqual(stop.exception.code, EXIT_USAGE)
            self.assertIn("still to come", err.getvalue())

    def test_today_is_not_to_come(self) -> None:
        self.assertEqual((_law.to_come(_law._today8()), _law.day_asked(None), _law.day_asked("2020-02-29")), ("", _law._today8(), "20200229"))


if __name__ == "__main__":
    unittest.main()
