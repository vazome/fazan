"""Every name that `fazan law` takes, tried with input of no use: a person who types what the help lists reads a sentence, never a traceback."""
from __future__ import annotations

import argparse
import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import httpx

from fazan import _http, law
from fazan._http import EXIT_USAGE
from fazan.regions import AUSTRALIA, AUSTRIA, CANADA, GERMANY, SWITZERLAND
from fazan.us_states_table import STATES

GROUPS = {"us-states": tuple(STATES.values()), "au-states": AUSTRALIA, "ca-provinces": CANADA, "at-states": AUSTRIA, "ch-cantons": SWITZERLAND, "de-laender": GERMANY}


def commands(p: argparse.ArgumentParser, *names: str) -> list[tuple[list[str], argparse.ArgumentParser]]:
    """Every command below a parser, with all its names, and the parser that reads its arguments."""
    below = next((a for a in p._actions if isinstance(a, argparse._SubParsersAction)), None)
    return [c for name, q in below.choices.items() for c in commands(q, *names, name)] if below else [([*names], p)]


def filled(p: argparse.ArgumentParser, word: str) -> list[str]:
    """What the command needs: a listed choice where there are some, else the word."""
    out = []
    for a in p._actions:
        if a.required and a.nargs != 0:
            value = str(next(iter(a.choices))) if a.choices else "day=2020-01-01" if a.dest == "event" else "1" if a.type is int else word
            out += [a.option_strings[0], value] if a.option_strings else [value]
    return out


class Names(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "out"
        self.parser = law.build_parser()
        for patch in (
            mock.patch.dict(os.environ, {"XDG_CACHE_HOME": f"{tmp.name}/cache"}),
            mock.patch.object(_http, "make_client", side_effect=lambda **k: httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(404, text="missing")))),
            mock.patch.object(_http, "rate_limit", return_value=True),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def ask(self, *argv: str) -> tuple[object, str]:
        """(exit code, what the reader sees). Anything but an exit is an error of the program, and goes through."""
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            try:
                a = self.parser.parse_args(argv)
                a.fn(a)
            except SystemExit as exc:
                return exc.code, err.getvalue()
        return 0, err.getvalue()

    def test_no_name_ends_in_a_traceback(self) -> None:
        found = commands(self.parser)
        self.assertLessEqual({*GROUPS, *(p.code for places in GROUPS.values() for p in places)}, {names[0] for names, _ in found})
        for names, p in found:
            for word in ("steuer", "?"):
                argv = [*names, *filled(p, word), *(["--out", str(self.out)] if any(a.dest == "out" for a in p._actions) else [])]
                with self.subTest(" ".join(argv)):
                    code, said = self.ask(*argv)
                    self.assertNotIn("Traceback", said)
                    if code:
                        self.assertTrue(said.strip(), "it ends without a word")

    def test_a_group_names_its_places(self) -> None:
        for group, places in GROUPS.items():
            with self.subTest(group):
                code, said = self.ask(group, "search", "steuer")
                self.assertEqual(code, EXIT_USAGE)
                self.assertIn(f"in place of {group}", said)
                self.assertIn(f"`fazan search --in {places[0].code} WORDS`", said)
                for p in places:
                    self.assertIn(f"{p.code} ({p.name})", said)

    def test_bad_id_talks_about_the_place_asked_for(self) -> None:
        for place, name, example in (
            ("au-vic", "Victoria", "au-vic/acts/residential-tenancies-act-1997"),
            ("at-tirol", "Tyrol", "at-tirol/"),
            ("ca-bc", "British Columbia", "ca-bc/02078"),
            ("us-ny", "New York", "us-ny/RPP/235-B"),
        ):
            with self.subTest(place):
                code, said = self.ask(place, "text", "not-a-law")
                self.assertEqual(code, EXIT_USAGE)
                self.assertIn(name, said)
                self.assertIn(example, said)
                self.assertIn(f"`fazan search --in {place} WORDS`", said)


if __name__ == "__main__":
    unittest.main()
