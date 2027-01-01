"""FRED in `fazan stats`: only free series are shown, nothing of them is kept, and a past version is told from today's. The figures are invented."""
from __future__ import annotations

import contextlib
from datetime import date, datetime, timezone
import io
import os
from pathlib import Path
import unittest
from unittest import mock

import httpx

from fazan import _http, archive, doctor, sources, stats, stats_fred
from tests.test_stats_sources import Case

KEY = "inventedkey778899inventedkey7788"
TODAY = "2026-12-31"
THERE = stats_fred._there  # replaced in most tests


def tags(*rights: str, source: tuple[str | None, str | None] | None = ("bls", "Bureau of Labor Statistics"), count: int | None = None) -> dict:
    found = [{"name": "monthly", "group_id": "freq"}, *({"name": r, "group_id": "cc", "notes": None} for r in rights), *([{"name": source[0], "group_id": "src", "notes": source[1]}] if source else [])]
    return {"count": len(found) if count is None else count, "tags": found}


def about(series: str = "KITES", known: str = TODAY, **more: str | None) -> dict:
    return {"realtime_start": known, "realtime_end": known, "count": 1,
            "seriess": [{"id": series, "title": "Kites Sold", "units": "Thousands", "frequency": "Monthly", "seasonal_adjustment": "Not Seasonally Adjusted",
                         "observation_start": "2020-01-01", "observation_end": "2026-11-01", "notes": "The source code is: KT01", **more}]}


def figures(*found: tuple[str, str], known: str = TODAY, count: int | None = None) -> dict:
    return {"realtime_start": known, "realtime_end": known, "count": len(found) if count is None else count,
            "observations": [{"realtime_start": known, "realtime_end": known, "date": d, "value": v} for d, v in found]}


class FredCase(Case):
    def setUp(self) -> None:
        super().setUp()
        for patch in (mock.patch.dict(os.environ, {stats_fred.KEY: KEY}), mock.patch.object(stats_fred, "_today", return_value=date(2027, 1, 1)),
                      mock.patch.object(stats_fred, "_there", return_value=date(2026, 12, 31))):
            patch.start()
            self.addCleanup(patch.stop)

    def show(self, found: object, *argv: str, rights: dict | None = None, series: object = None, name: str = "KITES"):
        return self.run_stats({"series/tags": rights or tags(stats_fred.FREE), "series/observations": found, "fred/series?": series or about()}, "fred", "show", name, *argv)


class ShowTest(FredCase):
    def test_figures_with_citation_and_notice(self) -> None:
        code, (r,), err = self.show(figures(("2026-11-01", "4.5"), ("2026-10-01", "-.3")), "--since", "2026-10", name="kites")
        self.assertEqual((code, r["figures"]), (0, [{"date": "2026-10-01", "value": "-.3"}, {"date": "2026-11-01", "value": "4.5"}]), err)
        self.assertEqual(r["citation"], "U.S. Bureau of Labor Statistics, Kites Sold [KITES], retrieved from FRED, Federal Reserve Bank of St. Louis; https://fred.stlouisfed.org/series/KITES, January 1, 2027.")
        self.assertEqual((r["as_known_on"], r["saved"], r["read_the_office_itself"], r["notes"]), (TODAY, False, "fazan stats bls", []))
        for needed in (stats_fred.NOTICE, stats_fred.TERMS, "you agree to", "saved nothing"):
            self.assertIn(needed, err)

    def test_only_free_series_are_asked_for(self) -> None:
        for rights in ((), ("copyrighted: citation required",), ("copyrighted: pre-approval required",), (stats_fred.FREE, "copyrighted: citation required"), ("a new label",)):
            with self.subTest(rights):
                self.asked.clear()
                code, records, err = self.show(figures(("2026-11-01", "4.5")), rights=tags(*rights))
                self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []))
                self.assertEqual([u for u, _ in self.asked], [stats_fred.API + "series/tags"])
                self.assertIn("was not read", err)
        code, records, _ = self.show(figures(("2026-11-01", "4.5")), rights=tags(stats_fred.FREE, source=None))
        self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []))

    def test_the_day_is_always_named(self) -> None:
        for given, wanted, service in (((), TODAY, "FRED"), (("--as-of", "2027-01-01"), TODAY, "FRED"), (("--as-of", TODAY), TODAY, "FRED"), (("--as-of", "2021-03-04"), "2021-03-04", "ALFRED")):
            with self.subTest(given):
                self.asked.clear()
                code, (r,), err = self.show(figures(("2021-01-01", "4.5"), known=wanted), *given, series=about(known=wanted, observation_end="2021-01-01"))
                self.assertEqual((code, r["as_known_on"]), (0, wanted), err)
                named = [(k["params"]["realtime_start"], k["params"]["realtime_end"]) for _, k in self.asked]
                self.assertEqual(named, [(TODAY, TODAY), (wanted, wanted), (wanted, wanted)])  # what may be shown is a question of today
                self.assertIn(f"retrieved from {service},", r["citation"])
                self.assertEqual("as known on March 4, 2021" in r["citation"], service == "ALFRED")

    def test_figures_of_another_day_are_not_shown(self) -> None:
        mixed = figures(("2021-01-01", "4.5"), known="2021-03-04")
        mixed["observations"][0]["realtime_start"] = "2021-03-05"
        good = figures(("2021-01-01", "4.5"), known="2021-03-04")
        later = {**good, "realtime_end": "2021-03-09"}
        open_end = {**good, "observations": [{**good["observations"][0], "realtime_end": "9999-12-31"}]}
        then = about(known="2021-03-04", observation_end="2021-01-01")
        self.assertEqual(self.show(good, "--as-of", "2021-03-04", series=then)[0], 0)
        for sent in (figures(("2021-01-01", "4.5")), mixed, later, open_end):
            self.assertEqual(self.show(sent, "--as-of", "2021-03-04", series=then)[:2], (_http.EXIT_UPSTREAM, []))
        self.assertEqual(self.show(good, "--as-of", "2021-03-04", series=about())[:2], (_http.EXIT_UPSTREAM, []))
        self.assertEqual(self.show(figures(("2026-11-01", "4.5"), known="2026-12-10"))[:2], (_http.EXIT_UPSTREAM, []))

    def test_damaged_answers(self) -> None:
        one = ("2026-11-01", "4.5")
        for sent in (figures(one, count=2), figures(("2026-11-01", "n/a")), figures(("11/2026", "4")), figures(one, one), {"observations": None}, [], "<p>busy</p>"):
            with self.subTest(str(sent)[:60]):
                self.assertEqual(self.show(sent)[:2], (_http.EXIT_UPSTREAM, []))
        for described in (about("OTHER"), about(title=None), about(units=""), about(frequency=None), about(observation_end=None), about(observation_end="2026-12-01")):
            self.assertEqual(self.show(figures(one), series=described)[:2], (_http.EXIT_UPSTREAM, []))
        for sent in (figures(("2026-10-01", "4"), one), figures(("2026-Q3", "4")), {**figures(one), "count": True}):  # out of order, no day, no number
            self.assertEqual(self.show(sent)[:2], (_http.EXIT_UPSTREAM, []))
        for day in ("1990-01-01", "2026-10-01"):
            self.assertEqual(self.show(figures((day, "4")), "--since", "2026-11", "--until", "2026-12")[:2], (_http.EXIT_UPSTREAM, []), day)
        for wrong in (tags(stats_fred.FREE, count=9), tags(stats_fred.FREE, source=(None, None)), tags(stats_fred.FREE, source=("", ""))):
            self.assertEqual(self.show(figures(one), rights=wrong)[:2], (_http.EXIT_UPSTREAM, []))

    def test_a_period_is_as_long_as_its_frequency_says(self) -> None:
        for frequency, last, since, until, whole in (
            ("Monthly", "2026-01-01", "2026", "2026", False), ("Monthly", "2026-01-01", "2026", "2026-01", True), ("Quarterly", "2026-01-01", "2026", "2026", False),
            ("Quarterly", "2026-10-01", "2026-12", "2026-12", True), ("Annual", "2025-01-01", "2025-06", "2025", True), ("Semiannual", "2026-01-01", "2026", "2026-09", False),
            ("Weekly, Ending Saturday", "2026-01-03", "2026", "2026-01", False), ("Weekly, Ending Saturday", "2026-01-31", "2026-01", "2026-01", True),
            ("Daily", "2026-01-30", "2026-01", "2026-01", True), ("Daily", "2026-01-12", "2026-01", "2026-01", False),
        ):
            with self.subTest(frequency, last=last, until=until):
                code, (r,), err = self.show(figures((last, "4")), "--since", since, "--until", until, series=about(frequency=frequency, observation_end=last))
                self.assertEqual((code, not any("not complete" in n for n in r["notes"])), (0, whole), err)

    def test_what_is_missing_is_said(self) -> None:
        code, (r,), err = self.show(figures(("2026-11-01", "4.5"), ("2026-10-01", ".")), "--since", "2019", "--until", "2026-12")
        self.assertEqual((code, r["figures"][0]["value"]), (0, None))
        self.assertEqual(r["notes"], ["the series starts on 2020-01-01, after --since 2019", f"the last figure known on {TODAY} is that of 2026-11-01, so the period up to --until 2026-12 is not complete", "no value for 2026-10-01"])
        self.assertIn("no value for 2026-10-01", err)
        self.assertEqual(self.show(figures(("2026-10-01", ".")), "--since", "2026", series=about(observation_end="2026-10-01"))[:2], (_http.EXIT_NOT_FOUND, []))
        self.assertEqual(self.show(figures(), "--since", "2030")[:2], (_http.EXIT_NOT_FOUND, []))

    def test_no_download_of_a_whole_series(self) -> None:
        latest = [(f"2025-{m:02}-01", "1") for m in range(12, 0, -1)]
        _, (r,), _ = self.show(figures(*latest, count=900), series=about(observation_end="2025-12-01"))
        how = self.asked[-1][1]
        self.assertEqual((how["params"]["limit"], how["params"]["sort_order"], how["ttl_s"], how["no_wait_429"]), (12, "desc", 0, True))
        self.assertGreaterEqual(how["min_interval_s"], 0.5)  # two requests a second are allowed
        self.assertIn("the latest 12 of 900 figures", r["notes"][0])
        many = [(date.fromordinal(738000 - n).isoformat(), "1") for n in range(stats_fred.MOST)]
        code, records, err = self.show(figures(*many, count=900), "--since", "2000")
        self.assertEqual((code, records), (_http.EXIT_USAGE, []))
        self.assertIn("shorter", err)
        self.assertEqual(self.asked[-1][1]["params"]["limit"], stats_fred.MOST)

    def test_wrong_questions_ask_nothing(self) -> None:
        for argv in (("--as-of", "2027-01-02"), ("--since", "2026", "--until", "2020")):
            self.assertEqual(self.show({}, *argv)[:2], (_http.EXIT_USAGE, []))
        self.assertEqual(self.show({}, name="a/b?c")[:2], (_http.EXIT_USAGE, []))
        self.assertFalse(self.asked)

    def test_refusals(self) -> None:
        for said, code in (("Bad Request.  The series does not exist.", _http.EXIT_NOT_FOUND), ("The series does not exist in ALFRED but may exist in FRED.", _http.EXIT_NOT_FOUND),
                           ("The value for variable api_key is not registered.", _http.EXIT_CREDS), ("Something else", _http.EXIT_UPSTREAM)):
            with self.subTest(said):
                self.assertEqual(self.show((400, {"error_message": said}))[:2], (code, []))

    def test_search_asks_for_free_series_only(self) -> None:
        code, found, err = self.run_stats({"series/search": {**about(), "count": 7}}, "fred", "search", "kites", "--limit", "1")
        self.assertEqual((code, [r["series"] for r in found]), (0, ["KITES"]))
        self.assertEqual(self.asked[0][1]["params"]["tag_names"], stats_fred.FREE)
        self.assertIn("copyrighted", self.asked[0][1]["params"]["exclude_tag_names"])
        for needed in ("7 hits", stats_fred.NOTICE, stats_fred.TERMS):
            self.assertIn(needed, err)
        self.assertEqual(self.run_stats({}, "fred", "search", "kites", "--limit", "1001")[0], _http.EXIT_USAGE)
        self.assertEqual(self.run_stats({"series/search": {"seriess": [{}], "count": 1}}, "fred", "search", "kites")[:2], (_http.EXIT_UPSTREAM, []))
        self.assertEqual(self.run_stats({"series/search": {"seriess": [], "count": 0}}, "fred", "search", "kites")[0], _http.EXIT_NOT_FOUND)


class NothingIsKeptTest(FredCase):
    """Through the real request code: neither a figure nor the key reaches the disk."""

    def run_real(self, answer, *argv: str) -> tuple[int, str]:
        real, out, code = httpx.Client, io.StringIO(), 0
        with mock.patch.object(_http, "make_client", lambda follow_redirects=True, **k: real(transport=httpx.MockTransport(answer), follow_redirects=follow_redirects)), \
             mock.patch("time.sleep"), contextlib.chdir(self.out), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            a = stats.build_parser().parse_args(["fred", *argv])
            try:
                a.fn(a)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue()

    def kept(self) -> bytes:
        return b"".join(str(p).encode() + p.read_bytes() for p in Path(self.out).rglob("*") if p.is_file())

    def test_figures_and_key(self) -> None:
        def good(r: httpx.Request) -> httpx.Response:
            self.assertEqual(r.url.params["api_key"], KEY)
            path = r.url.path
            return httpx.Response(200, json=tags(stats_fred.FREE) if "tags" in path else figures(("2026-11-01", "987654.321")) if "observations" in path else {**about(), "count": 1})
        for argv in (("show", "KITES"), ("search", "kites")):
            code, said = self.run_real(good, *argv)
            self.assertEqual(code, 0, said)
            self.assertNotIn(KEY, said)
            for secret in (KEY, "987654", "Kites Sold", "KITES"):
                self.assertNotIn(secret.encode(), self.kept())

    def test_key_in_a_refusal(self) -> None:
        for status in (400, 403, 500):
            code, said = self.run_real(lambda r: httpx.Response(status, json={"error_message": f"api_key {KEY}"}), "show", "KITES")
            self.assertNotEqual(code, 0)
            self.assertNotIn(KEY, said)
            self.assertNotIn(KEY.encode(), self.kept())

    def test_there_is_no_way_to_save(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            stats.build_parser().parse_args(["fred", "show", "KITES", "--out", self.out])
        self.assertEqual(stop.exception.code, _http.EXIT_USAGE)
        for url in ("https://fred.stlouisfed.org/graph/fredgraph.csv?id=KITES", "https://alfred.stlouisfed.org/series?seid=KITES"):
            self.assertEqual(sources._source_for_url(url)["automation"], "person_only")

    def test_no_other_command_keeps_a_page_of_fred(self) -> None:
        page = Path(self.out) / "page.html"
        page.write_text("<html>Kites Sold</html>")
        refused = ("https://fred.stlouisfed.org/series/KITES", "https://api.stlouisfed.org/fred/series?series_id=KITES", "https://alfred.stlouisfed.org/series?seid=KITES", "https://geofred.stlouisfed.org/", "https://fred.stlouisfed.org./series/KITES",
                   "https://research.stlouisfed.org/fred2/series/KITES", "https://web.archive.org/web/2026/https%3A%2F%2Ffred.stlouisfed.org/series/KITES")
        with mock.patch.object(_http, "make_client", side_effect=AssertionError("asked")), mock.patch.dict(os.environ, {"IA_S3_ACCESS_KEY": "a", "IA_S3_SECRET_KEY": "b"}):
            for url in refused:
                for main, argv in ((sources.main, ["get", url]), (sources.main, ["add", str(page), url, "--via", "user", "--expect", "Kites Sold"]), (archive.main, ["fetch", url, "20261101"]), (archive.main, ["save", url])):
                    err = io.StringIO()
                    with self.subTest(url, command=argv[0]), mock.patch("sys.argv", ["x", *argv]), contextlib.chdir(self.out), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as stop:
                        main()
                    self.assertEqual(stop.exception.code, _http.EXIT_UPSTREAM)
                    self.assertIn("terms of FRED", err.getvalue())
        self.assertFalse((Path(self.out) / "sources").exists())
        for url in ("https://www.stlouisfed.org/about-us", "https://research.stlouisfed.org/wp/2020-001", "https://fred.example.org/", "https://fred.stlouisfed.org.example.org/"):
            self.assertEqual(sources.never_kept(url), "")

    def test_the_day_in_st_louis(self) -> None:
        for utc, there in (((2026, 7, 1, 5, 30), date(2026, 7, 1)), ((2026, 7, 1, 4, 30), date(2026, 6, 30)), ((2027, 1, 1, 5, 30), date(2026, 12, 31))):
            moment = datetime(*utc, tzinfo=timezone.utc)
            with mock.patch.object(stats_fred, "datetime", mock.Mock(now=lambda zone: moment.astimezone(zone))):
                self.assertEqual(THERE(), there)

    def test_no_key(self) -> None:
        with mock.patch.dict(os.environ, {stats_fred.KEY: ""}):
            code, _, err = self.show({})
        self.assertEqual((code, self.asked), (_http.EXIT_CREDS, []))
        self.assertIn(stats_fred.GET_KEY, err)

    def test_doctor_names_the_variable_only(self) -> None:
        found = [f for f in doctor._keys() if stats_fred.KEY in f[2]]
        self.assertEqual([f[1] for f in found], ["OK"])
        self.assertNotIn(KEY, str(found))


if __name__ == "__main__":
    unittest.main()
