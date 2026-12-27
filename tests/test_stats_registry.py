"""Every publisher of `fazan stats` can be found with `fazan sources find`, and the command named there exists."""
from __future__ import annotations

import argparse
import contextlib
import io
import shlex
import unittest

from fazan import sources, stats


class RegistryTest(unittest.TestCase):
    def test_every_publisher_has_an_entry(self) -> None:
        parser = stats.build_parser()
        words = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction)).choices
        commands = [c.strip() for s in sources.registry()[1] for c in s.get("command", "").split(",") if c.strip().startswith("fazan stats ")]
        self.assertEqual(sorted({c.split()[2] for c in commands}), sorted(words))
        for c in commands:
            with self.subTest(c), contextlib.redirect_stderr(io.StringIO()):
                self.assertTrue(callable(parser.parse_args(shlex.split(c)[2:]).fn))

    def test_names_lead_to_the_command(self) -> None:
        for name, word in (("Statistics Sweden", "scb"), ("Euríbor", "bde"), ("Basiszinssatz", "bundesbank"), ("ECB", "ecb"), ("Eurostat", "eurostat"), ("INE", "ine"), ("Bank of England", "boe"),
                           ("prime rate", "fed"), ("World Bank", "worldbank"), ("ISTAT", "istat"), ("BFS", "bfs"), ("UNHCR", "unhcr")):
            self.assertTrue(any(r.get("use", "").startswith(f"fazan stats {word} ") for r in sources.find(name)), name)


if __name__ == "__main__":
    unittest.main()
