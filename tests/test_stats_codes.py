"""Codes that differ only in their capitals: every publisher stops when it cannot tell which one is meant. The lists are invented."""
from __future__ import annotations

import contextlib
import io
import unittest
from unittest import mock

from fazan import _http, _stats, stats_census, stats_cube, stats_sdmx


def ends(what, *args) -> tuple[object, str]:
    """(what came back, or the exit code of the run that it ended, what was said)."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        try:
            return what(*args), err.getvalue()
        except SystemExit as stop:
            return f"exit {stop.code}", f"{err.getvalue()}{getattr(stop, 'reason', '')}"


class Codes(unittest.TestCase):
    def test_exact_then_one_then_none(self) -> None:
        for codes in (["AB", "ab", "C"], ["C", "ab", "AB"]):
            for asked, want in (("AB", "AB"), ("ab", "ab"), (" c ", "C"), ("D", None), ("Ab", f"exit {_http.EXIT_USAGE}")):
                got, said = ends(_stats.code_of, asked, codes, "AREA")
                self.assertEqual(got, want, (asked, codes))
            self.assertIn("ab", said)
            self.assertIn("AB", said)
        self.assertEqual(_stats.code_of("c", ["C", "C"], "AREA"), "C")

    def test_filters_of_both_kinds_of_table(self) -> None:
        for names in ({"AB": "Apples", "ab": "Boats"}, {"ab": "Boats", "AB": "Apples"}):
            sdmx, cube = [stats_sdmx.Dim("AREA", "Area", names)], stats_cube.Dim("AREA", "Area", names)
            for asked, want in (("AB", ["AB"]), ("ab", ["ab"]), ("ab,AB,ab", ["ab", "AB"]), ("Ab", None), ("xy", None)):
                for got, said in (ends(lambda: stats_sdmx.choose(sdmx, [f"area={asked}"])["AREA"]), ends(stats_cube.find_codes, cube, asked)):  # noqa: B023
                    self.assertEqual(got, want or f"exit {_http.EXIT_USAGE}", asked)
        # What each publisher does with other words is its own: a cube takes the whole name, and an open list takes every code.
        self.assertEqual(stats_cube.find_codes(cube, "boats"), ["ab"])
        self.assertEqual(ends(stats_sdmx.choose, sdmx, ["AREA=boats"])[0], f"exit {_http.EXIT_USAGE}")
        self.assertEqual(stats_sdmx.choose([stats_sdmx.Dim("AREA", "Area", {})], ["AREA=Ab"]), {"AREA": ["Ab"]})

    def test_dimensions(self) -> None:
        for dims in ([("Geo", "Place"), ("GEO", "Other")], [("GEO", "Other"), ("Geo", "Place")]):
            for module, find in ((stats_sdmx, stats_sdmx._find_dim), (stats_cube, stats_cube.find_dim)):
                some = [module.Dim(i, n, {}) for i, n in dims]
                self.assertEqual([find(some, "Geo").id, find(some, "GEO").id, ends(find, some, "geo")[0]], ["Geo", "GEO", f"exit {_http.EXIT_USAGE}"])

    def test_tables(self) -> None:
        tables = [stats_sdmx.Table("X", "DF_a", "1.0", ""), stats_sdmx.Table("X", "DF_A", "1.0", ""), stats_sdmx.Table("Y", "ONE", "1.0", ""), stats_sdmx.Table("Z", "ONE", "1.0", "")]
        for listed in (tables, tables[::-1]):
            with mock.patch.object(stats_sdmx, "_catalogue", return_value=listed):
                find = lambda text: ends(stats_sdmx._table, stats_sdmx.OECD, text)[0]  # noqa: E731
                self.assertEqual([find("DF_a"), find("X,DF_A"), find("df_a"), find("one"), find("z,one"), find("two")],
                                 [tables[0], tables[1], f"exit {_http.EXIT_USAGE}", f"exit {_http.EXIT_USAGE}", tables[3], f"exit {_http.EXIT_NOT_FOUND}"])
        for sets in ([{"c_dataset": ["acs", "x"], "c_vintage": 2023}, {"c_dataset": ["acs", "X"], "c_vintage": 2023}],):
            for listed in (sets, sets[::-1]):
                with mock.patch.object(stats_census, "_sets", return_value=listed):
                    self.assertEqual([ends(stats_census.dataset, f"2023/acs/{n}")[0] for n in ("x", "X")], [("2023/acs/x", sets[0]), ("2023/acs/X", sets[1])])
                    self.assertEqual(ends(stats_census.dataset, "2023/ACS/x")[0], f"exit {_http.EXIT_USAGE}")


if __name__ == "__main__":
    unittest.main()
