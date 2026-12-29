"""DBnomics in `fazan stats`: a copy says that it is one, whose figures it has, and how old it is. No network, invented figures."""
from __future__ import annotations

from datetime import date, timedelta
import unittest

from fazan import _http, stats, stats_dbnomics
from tests.test_stats_sources import Case

TODAY = date.today()
YEAR = TODAY.year - 1


def ago(n: int) -> str:
    return f"{TODAY - timedelta(days=n)}T01:00:00.123Z"


class DbnomicsTest(Case):
    def answer(self, indexed: str | None = None, count: int = 1, provider: str = "CSO", **more: object) -> dict:
        s = {"provider_code": provider, "dataset_code": "X1", "series_code": "A.B", "series_name": "Invented prices", "@frequency": "annual", "indexed_at": indexed or ago(5),
             "period": [str(YEAR - 1), str(YEAR)], "value": [1.5, 2], **more}
        return {"dataset": {"code": "X1", "name": "Prices", "source_href": "https://office.example/X1"}, "provider": {"code": provider, "name": "Invented Office", "website": "https://office.example"},
                "errors": None, "series": {"docs": [s] * min(count, 2), "num_found": count}}

    def data(self, answer: object, *argv: str, provider: str = "CSO"):
        return self.run_stats({"/series/": answer}, "dbnomics", "data", f"{provider}/X1/A.B", "--out", self.out, *argv)

    def test_a_copy_says_so(self) -> None:
        code, (r,), err = self.data(self.answer())
        self.assertEqual((code, r["complete"], r["official"], r["copy_of"], r["check_at"], r["series_ends"], r["old_copy"], r["read_the_office_itself"]),
                         (0, True, False, "Invented Office", "https://office.example/X1", str(YEAR), False, None), err)
        self.assertEqual(r["copied_on"], ago(5)[:10])
        for words in ("this is a copy", "Invented Office"):
            self.assertIn(words, err)
        for words in ("no official source", "ODbL", "Invented Office"):
            self.assertIn(words, r["credit"])
        self.assertIn("as copied on", r["version_or_as_of"])

    def test_old_copies_are_never_complete(self) -> None:
        for answer, words in ((self.answer(ago(1700)), "OLD COPY"), (self.answer(period=["2013", "2014"]), "OLD FIGURES"), (self.answer(indexed_at=None), "age is not known"),
                              (self.answer(**{"@frequency": "monthly"}, period=[f"{YEAR - 1}-01", f"{YEAR - 1}-02"]), "OLD FIGURES")):
            code, (r,), err = self.data(answer)
            self.assertEqual((code, r["complete"], r["old_copy"]), (0, False, True))
            self.assertIn(words, err)

    def test_the_command_that_reads_the_office_is_named(self) -> None:
        for code, word in stats_dbnomics.DIRECT.items():
            _, (r,), err = self.data(self.answer(provider=code), provider=code)
            self.assertEqual(r["read_the_office_itself"], f"fazan stats {word}")
            self.assertIn(f"fazan stats {word}", err)
        known = stats.build_parser()._subparsers._group_actions[0].choices
        self.assertLessEqual(set(stats_dbnomics.DIRECT.values()), set(known))

    def test_who(self) -> None:
        _, (r,), err = self.data(self.answer(provider="WHO"), provider="WHO")
        self.assertIn("public health", err + r["warning_on_terms"])

    def test_missing_figures(self) -> None:
        _, (r,), _ = self.data(self.answer(value=["NA", 2]))
        self.assertFalse(r["complete"])
        self.assertNotIn("NA", self.saved(r))
        for answer, argv, want in ((self.answer(value=["NA", "NA"]), (), _http.EXIT_NOT_FOUND), (self.answer(value=[1]), (), _http.EXIT_UPSTREAM), (self.answer(count=2), (), _http.EXIT_USAGE),
                                   (self.answer(count=0), (), _http.EXIT_USAGE), (self.answer(series_code="A.C"), (), _http.EXIT_UPSTREAM), (self.answer(), ("--since", str(YEAR + 1)), _http.EXIT_NOT_FOUND),
                                   ({"series": {}}, (), _http.EXIT_UPSTREAM), ({"message": "x"}, (), _http.EXIT_UPSTREAM), ('{"series"', (), _http.EXIT_UPSTREAM), ((404, {"message": "no"}), (), _http.EXIT_NOT_FOUND)):
            with self.subTest(answer):
                code, records, _ = self.data(answer, *argv)
                self.assertEqual((code, records), (want, []))
        self.assertFalse(self.data(self.answer(), "--since", str(YEAR - 5))[1][0]["complete"])

    def test_when_a_key_is_wanted(self) -> None:
        for status in (401, 403):
            code, records, err = self.data((status, {"message": "API key needed"}))
            self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []))
            self.assertIn("cannot send one", err)

    def test_lists(self) -> None:
        found = {"results": {"num_found": 9, "docs": [{"provider_code": "INEGI", "code": "D", "name": "Prices", "provider_name": "INEGI", "nb_series": 4, "indexed_at": ago(1700)},
                                                    {"provider_code": "BEA", "code": "E", "name": "GDP", "provider_name": "BEA", "nb_series": 4, "indexed_at": ago(3)}]}}
        _, (old, new), err = self.run_stats({"/search": found}, "dbnomics", "search", "prices", "--limit", "2")
        self.assertEqual((old["old_copy"], new["old_copy"], new["read_the_office_itself"]), (True, False, "fazan stats bea"))
        self.assertIn("9 hits", err)
        self.assertEqual(self.run_stats({"/series/": self.answer(count=3)}, "dbnomics", "series", "CSO/X1")[1][0]["series"], "CSO/X1/A.B")
        self.assertEqual(self.run_stats({}, "dbnomics", "series", "CSO")[0], _http.EXIT_USAGE)


if __name__ == "__main__":
    unittest.main()
