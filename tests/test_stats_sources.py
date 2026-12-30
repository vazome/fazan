"""World Bank, ILO, OECD, IMF, ECB, Bank of England, ONS and BLS in `fazan stats`. No network: the answers are invented, in the form each publisher uses."""
from __future__ import annotations

import contextlib
from datetime import date
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from urllib.parse import unquote, urlsplit

import httpx

from fazan import _http, _stats, stats, stats_national


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = tmp.name
        env = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp.name, stats_national.BLS_KEY: ""})
        env.start()
        self.addCleanup(env.stop)
        today = mock.patch.object(stats_national, "_today", return_value=date(2026, 12, 27))
        today.start()
        self.addCleanup(today.stop)
        self.asked: list[tuple[str, dict]] = []

    def run_stats(self, answers: dict[str, object], *argv: str) -> tuple[int, list[dict], str]:
        """Run the command; answers has a piece of an address and what the publisher sends for it: a body, or (status, body)."""
        def fake_get(url: str, **kw):
            self.asked.append((url, kw))
            params = kw.get("params") or {}
            whole = url + "?" + "&".join(f"{k}={v}" for k, v in (params if isinstance(params, list) else params.items()))
            for piece, body in answers.items():
                if piece in whole:
                    status, body = body if isinstance(body, tuple) else (200, body)
                    raw = body if isinstance(body, bytes) else body.encode() if isinstance(body, str) else json.dumps(body).encode()
                    return status, raw, {_http.RETRIEVED_AT: "2026-12-27T00:00:00Z"}, whole
            raise AssertionError(f"not expected: {whole}")

        out, err, code = io.StringIO(), io.StringIO(), 0
        with mock.patch("sys.argv", ["x", *argv]), mock.patch.object(_stats, "cached_get", side_effect=fake_get), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                stats.main()
            except SystemExit as exc:
                code = exc.code
        return code, [json.loads(x) for x in out.getvalue().splitlines()], err.getvalue()

    def saved(self, record: dict) -> str:
        return Path(record["path"]).read_text()


class CheckTest(Case):
    def facts(self, periods: list[str], since: str | None = None, until: str | None = None, values: list[str] | None = None) -> dict:
        rows = [{"a": "ESP", "TIME_PERIOD": p, "OBS_VALUE": v} for p, v in zip(periods, values or ["1"] * len(periods))]
        return _stats.check(rows, "X", series=["a"], wanted={"a": ["ESP"]}, since=since, until=until)

    def test_periods(self) -> None:
        for text, first, last in (("2026", "2026-01-01", "2026-12-31"), ("2026-Q1", "2026-01-01", "2026-03-31"), ("2026-S2", "2026-07-01", "2026-12-31"),
                                  ("2024-02", "2024-02-01", "2024-02-29"), ("2026-M11", "2026-11-01", "2026-11-30"), ("2026-W01", "2025-12-29", "2026-01-04")):
            self.assertEqual(tuple(d.isoformat() for d in _stats.days(text)), (first, last), text)
        for text in ("2026-13", "2026-Q5", "2026-02-30", "x", "", "202", "2026-M00"):
            self.assertIsNone(_stats.days(text), text)

    def test_whole_answer(self) -> None:
        self.assertTrue(self.facts(["2026-02", "2026-01", "2026-03"], "2026-01", "2026-Q1")["complete"])
        self.assertTrue(self.facts(["2026-01-02", "2026-01-05"], "2026-01-01", "2026-01-06")["complete"])

    def test_missing_period_that_is_shorter_than_its_neighbour(self) -> None:
        for only, since, until in (("2024", "2023", "2024"), ("2024", "2024", "2025"), ("2026-03", "2026-02", "2026-03"), ("2026-01", "2026-01", "2026-02"), ("2026-Q2", "2026-Q1", "2026-Q2"),
                                   ("2026-S2", "2026-S1", "2026-S2")):
            self.assertFalse(self.facts([only], since, until)["complete"], (only, since, until))
            self.assertTrue(self.facts([only], only, only)["complete"], only)

    def test_missing_ends_holes_and_doubles_are_said(self) -> None:
        for periods, since, until, words in ((["2026-02"], "2026-01", None, "start after"), (["2026-02"], None, "2026-03", "end before"),
                                             (["2024", "2026"], None, None, "hole"), (["2026", "2026"], None, None, "twice")):
            facts = self.facts(periods, since, until)
            self.assertFalse(facts["complete"], periods)
            self.assertIn(words, facts["notes"][0])

    def test_several_holes_of_one_series_are_not_counted_as_series(self) -> None:
        self.assertIn("1 of 1 series have a hole", self.facts(["2010", "2015", "2020"])["notes"][0])

    def test_empty_values_are_counted(self) -> None:
        self.assertIn("1 of 2 rows have no value", " ".join(self.facts(["2025", "2026"], values=["1", "-"])["notes"]))

    def test_foreign_period_ends_the_run(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            self.facts(["1971"], "2040")
        self.assertEqual(stop.exception.code, _http.EXIT_UPSTREAM)

    def test_only_empty_values_are_no_answer(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            self.facts(["2025"], values=[""])
        self.assertEqual(stop.exception.code, _http.EXIT_NOT_FOUND)


class QuotaTest(Case):
    def test_requests_over_the_limit_are_not_sent_and_the_cache_is_free(self) -> None:
        sent = []
        real = httpx.Client
        with mock.patch.object(_http, "make_client", lambda **k: real(transport=httpx.MockTransport(lambda r: sent.append(r) or httpx.Response(200, text="x")))), \
             contextlib.redirect_stderr(io.StringIO()) as err:
            for n in (1, 2, 1):
                _http.cached_get(f"https://q.example/{n}", ttl_s=60, quota=(2, 3600.0))
            with self.assertRaises(SystemExit) as stop:
                _http.cached_get("https://q.example/3", ttl_s=60, quota=(2, 3600.0))
        self.assertEqual((len(sent), stop.exception.code), (2, _http.EXIT_UPSTREAM))
        self.assertIn("allows 2 requests in 1 h", err.getvalue())

    def test_requests_in_the_same_millisecond_count(self) -> None:
        with mock.patch.object(_http.time, "time", return_value=1000.0009), contextlib.redirect_stderr(io.StringIO()):
            _http._take_quota("q.example", 1, 3600.0, "t")
            with self.assertRaises(SystemExit):
                _http._take_quota("q.example", 1, 3600.0, "t")

    def test_old_requests_no_longer_count(self) -> None:
        for _ in range(2):
            with mock.patch.object(_http.time, "time", return_value=1000.0):
                _http._take_quota("q.example", 2, 3600.0, "t")
        with mock.patch.object(_http.time, "time", return_value=5000.0):
            _http._take_quota("q.example", 2, 3600.0, "t")


WB_COUNTRIES = [{"page": 1, "pages": 1, "total": 4}, [
    {"id": "ESP", "iso2Code": "ES", "region": {"value": "Europe & Central Asia"}}, {"id": "FRA", "iso2Code": "FR", "region": {"value": "Europe & Central Asia"}},
    {"id": "WLD", "iso2Code": "1W", "region": {"value": "Aggregates"}}, {"id": "HIC", "iso2Code": "XD", "region": {"value": "Aggregates"}}]]
WB_INDICATOR = [{"page": 1, "pages": 1, "total": 1}, [{"id": "A.B", "name": "Apples (%)", "source": {"value": "WDI"}, "sourceNote": "Pears too"}]]


class WorldBankTest(Case):
    def data(self, rows: list[tuple[str, str, str, object]], *argv: str, **head: int):
        body = [{"page": 1, "pages": 1, "total": len(rows), **head},
                [{"indicator": {"id": "A.B", "value": "Apples (%)"}, "country": {"id": i2, "value": i2}, "countryiso3code": i3, "date": y, "value": v} for i3, i2, y, v in rows] or None]
        return self.run_stats({"v2/country?": WB_COUNTRIES, "v2/indicator/": WB_INDICATOR, "/indicator/A.B": body}, "worldbank", "data", "A.B", "--out", self.out, *argv)

    def test_good_answer(self) -> None:
        code, (r,), _ = self.data([("ESP", "ES", "2024", 1.5), ("ESP", "ES", "2023", 1)], "--area", "es", "--since", "2023", "--until", "2024")
        self.assertEqual((code, r["complete"], r["rows"], r["kind"]), (0, True, 2, "data"))
        self.assertIn("A.B,Apples (%),ESP,ES,2024,1.5", self.saved(r))

    def test_world_total_in_place_of_a_country_is_refused(self) -> None:
        code, records, err = self.data([("WLD", "1W", "2024", 9)], "--area", "ESP")
        self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []))
        self.assertIn("nobody asked for", err)

    def test_missing_country_and_group_are_said(self) -> None:
        _, (r,), err = self.data([("ESP", "ES", "2024", 1), ("WLD", "1W", "2024", 9), ("FRA", "FR", "2024", None)], "--area", "ESP,FRA,WLD")
        self.assertFalse(r["complete"])
        self.assertIn("no figure for area FRA", err)
        self.assertEqual(r["groups_of_countries"], ["WLD"])

    def test_group_without_iso3(self) -> None:
        self.assertEqual(self.data([("", "XD", "2024", 1)], "--area", "HIC")[0], 0)

    def test_unknown_area_is_not_sent(self) -> None:
        self.assertEqual(self.data([], "--area", "ESP,XXX")[0], _http.EXIT_USAGE)
        self.assertFalse([u for u, _ in self.asked if "/indicator/" in u])

    def test_no_rows_and_cut_answer(self) -> None:
        self.assertEqual(self.data([], "--area", "ESP")[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.data([("ESP", "ES", "2024", 1)], "--area", "ESP", total=2)[0], _http.EXIT_UPSTREAM)

    def test_wrong_code_comes_with_http_200(self) -> None:
        wrong = [{"message": [{"id": "120", "value": "The provided parameter value is not valid"}]}]
        code, _, err = self.run_stats({"v2/country?": WB_COUNTRIES, "v2/indicator/": wrong}, "worldbank", "data", "NO.PE", "--area", "ESP", "--out", self.out)
        self.assertEqual(code, _http.EXIT_NOT_FOUND)
        self.assertIn("does not know the indicator NO.PE", err)

    def test_search(self) -> None:
        self.assertEqual(self.run_stats({"v2/indicator?": WB_INDICATOR}, "worldbank", "search", "apples")[1][0]["found_in"], "title")
        self.assertEqual(self.run_stats({"v2/indicator?": WB_INDICATOR}, "worldbank", "search", "pears", "apples")[1][0]["found_in"], "description")
        self.assertEqual(self.run_stats({"v2/indicator?": WB_INDICATOR}, "worldbank", "search", "plums")[0], _http.EXIT_NOT_FOUND)


class IloTest(Case):
    TOC = "id,indicator,indicator.label,freq.label,data.start,data.end,last.update\nUNE_A,UNE,Unemployment by sex,Annual,2000,2025,1/12/2026\n"

    def data(self, body: object, *argv: str):
        return self.run_stats({"toc": self.TOC, "data/indicator": body}, "ilo", "data", "une_a", "--area", "ESP", "--out", self.out, *argv)

    def test_good_answer(self) -> None:
        code, (r,), _ = self.data("ref_area,indicator,sex,time,obs_value\nESP,UNE,SEX_T,2024,11\nESP,UNE,SEX_T,2025,10\n", "--filter", "sex=SEX_T", "--since", "2024", "--until", "2025")
        self.assertEqual((code, r["complete"]), (0, True))

    def test_filter_that_the_ilo_passes_over_is_noticed(self) -> None:
        body = "ref_area,indicator,sex,time,obs_value\nESP,UNE,SEX_T,2024,11\nESP,UNE,SEX_F,2024,12\n"
        self.assertEqual(self.data(body, "--filter", "classif1=AGE")[0], _http.EXIT_UPSTREAM)
        self.assertEqual(self.data(body, "--filter", "sex=SEX_T")[0], _http.EXIT_UPSTREAM)
        self.assertEqual(self.data(body, "--filter", "sexx=SEX_T")[0], _http.EXIT_USAGE)

    def test_nothing_found(self) -> None:
        self.assertEqual(self.data("ref_area,indicator,sex,time,obs_value\n")[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.data((400, '{"error":"deprecated or invalid dataset"}'))[0], _http.EXIT_NOT_FOUND)

    def test_years_to_come_are_estimates(self) -> None:
        code, (r,), err = self.data("ref_area,indicator,sex,time,obs_value\nESP,UNE,SEX_T,2999,11\n")
        self.assertFalse(r["complete"])
        self.assertIn("estimates of the ILO", err)


def structure(concept_lists: bool) -> dict:
    """The same table as the OECD writes it (list of codes at the dimension) and as the IMF does (at the concept, version as a pattern)."""
    lists = [{"agencyID": "X", "id": "CL_AREA", "codes": [{"id": "ESP", "name": "Spain"}, {"id": "FRA", "name": "France"}]},
             {"agencyID": "X", "id": "CL_SEX", "codes": [{"id": "_T", "name": "Total"}, {"id": "F", "name": "Female"}]}]
    dims, concepts = [], []
    for n, (dim, codes) in enumerate((("REF_AREA", "CL_AREA"), ("SEX", "CL_SEX"))):
        where = {"enumeration": f"urn:sdmx:org.sdmx.infomodel.codelist.Codelist=X:{codes}(1.0{'+.0' if concept_lists else ''})"}
        dims.append({"id": dim, "position": n, "conceptIdentity": f"urn:sdmx:org.sdmx.infomodel.conceptscheme.Concept=X:CS(1.0+.0).{dim}", **({} if concept_lists else {"localRepresentation": where})})
        concepts.append({"id": dim, "name": dim.title(), **({"coreRepresentation": where} if concept_lists else {})})
    return {"data": {"codelists": lists, "conceptSchemes": [{"agencyID": "X", "id": "CS", "concepts": concepts}],
                     "dataStructures": [{"dataStructureComponents": {"dimensionList": {"dimensions": dims[::-1]}}}]}}


class SdmxTest(Case):
    FLOWS = {"data": {"dataflows": [{"agencyID": "X.A", "id": "D@UNE", "version": "1.0", "name": "Unemployment"}, {"agencyID": "X.A", "id": "TWO", "version": "1.0", "name": "Two"},
                                    {"agencyID": "X.B", "id": "TWO", "version": "1.0", "name": "Two"}]}}
    HEAD = "STRUCTURE,STRUCTURE_ID,REF_AREA,SEX,TIME_PERIOD,OBS_VALUE\n"

    def ask(self, pub: str, body: object, *argv: str, table: str = "D@UNE", command: str = "data"):
        out = ("--out", self.out) if command == "data" else ()
        return self.run_stats({"allstubs": self.FLOWS, "referencepartial": structure(pub == "imf"), "/data/": body}, pub, command, table, *out, *argv)

    def row(self, area: str, period: str, value: str = "1", sex: str = "_T", ref: str = "X.A:D@UNE(1.0)") -> str:
        return f"DATAFLOW,{ref},{area},{sex},{period},{value}\n"

    def test_filters_in_any_order_make_the_key(self) -> None:
        body = self.HEAD + self.row("ESP", "2026-01") + self.row("FRA", "2026-01")
        for pub, key in (("oecd", "ESP+FRA._T"), ("imf", "ESP+FRA._T")):
            code, records, err = self.ask(pub, body, "--filter", "sex=_T", "--filter", "REF_AREA=ESP,fra")
            self.assertEqual((code, records[0]["key"], records[0]["complete"]), (0, key, True), err)
        for pub, key in (("oecd", "ESP."), ("imf", "ESP.*")):
            self.assertEqual(self.ask(pub, self.HEAD + self.row("ESP", "2026"), "--filter", "REF_AREA=ESP")[1][0]["key"], key)

    def test_unknown_names_are_not_sent(self) -> None:
        for f, words in (("AREA=ESP", "It has REF_AREA, SEX"), ("REF_AREA=Spain", "ESP (Spain)"), ("REF_AREA", "DIM=VAL"), ("TIME_PERIOD=2024", "--since"), ("REF_AREA=,", "names nothing")):
            code, _, err = self.ask("oecd", "", "--filter", f)
            self.assertEqual(code, _http.EXIT_USAGE, f)
            self.assertIn(words, err)
        self.assertFalse([u for u, _ in self.asked if "/data/" in u])

    def test_area_that_did_not_come_is_said(self) -> None:
        _, (r,), err = self.ask("oecd", self.HEAD + self.row("ESP", "2026-01"), "--filter", "REF_AREA=ESP,FRA")
        self.assertFalse(r["complete"])
        self.assertIn("no figure for REF_AREA FRA", err)

    def test_wrong_answers_are_refused(self) -> None:
        for body in (self.HEAD + self.row("FRA", "2026-01"), self.HEAD + self.row("ESP", "2026-01", ref="X.A:OTHER(1.0)"), "<html>busy</html>", "A,B\n1,2\n",
                     self.HEAD + "DATAFLOW,X.A:D@UNE(1.0),ESP\n", self.HEAD + self.row("ESP", "soon")):
            self.assertEqual(self.ask("oecd", body, "--filter", "REF_AREA=ESP")[0], _http.EXIT_UPSTREAM, body)

    def test_no_result(self) -> None:
        self.assertEqual(self.ask("oecd", (404, "NoRecordsFound"), "--filter", "REF_AREA=ESP")[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.ask("oecd", self.HEAD, "--filter", "REF_AREA=ESP")[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.ask("imf", self.HEAD + "dataflow,X.A:D@UNE(1.0),,,,\n", "--filter", "REF_AREA=ESP")[0], _http.EXIT_NOT_FOUND)

    def test_imf_periods_are_cut_here(self) -> None:
        body = self.HEAD + "".join(self.row("ESP", f"{y}-M{m:02d}") for y in (2024, 2025) for m in range(1, 13))
        _, (r,), _ = self.ask("imf", body, "--filter", "REF_AREA=ESP", "--since", "2025", "--until", "2025")
        self.assertEqual((r["rows"], r["first_period"], r["complete"]), (12, "2025-M01", True))
        self.assertNotIn("2024", self.saved(r))
        self.assertNotIn("TIME_PERIOD", str(self.asked[-1]))
        self.assertEqual(self.ask("imf", body, "--filter", "REF_AREA=ESP", "--since", "2040")[0], _http.EXIT_NOT_FOUND)

    def test_several_values_are_said(self) -> None:
        _, (r,), err = self.ask("oecd", self.HEAD + self.row("ESP", "2026") + self.row("ESP", "2026", sex="F"), "--filter", "REF_AREA=ESP")
        self.assertEqual(r["several_values_in"], ["SEX"])
        self.assertIn("several values of SEX", err)

    def test_tables(self) -> None:
        self.assertEqual(self.ask("oecd", "", "--filter", "SEX=F", table="NONE")[0], _http.EXIT_NOT_FOUND)
        code, _, err = self.ask("oecd", "", "--filter", "SEX=F", table="TWO")
        self.assertEqual(code, _http.EXIT_USAGE)
        self.assertIn("X.A,TWO or X.B,TWO", err)
        self.assertEqual(self.ask("oecd", self.HEAD + self.row("ESP", "2026", sex="F", ref="X.B:TWO(1.0)"), "--filter", "SEX=F", table="X.B,TWO")[0], 0)

    def test_dims_and_the_hourly_limit(self) -> None:
        self.assertEqual([r["dim"] for r in self.ask("oecd", "", command="dims")[1]], ["REF_AREA", "SEX"])
        self.assertEqual(self.ask("imf", "", "--dim", "ref_area", "--grep", "spain", command="dims")[1], [{"code": "ESP", "name": "Spain"}])
        self.assertEqual({kw["quota"] for u, kw in self.asked if urlsplit(u).hostname == "sdmx.oecd.org"}, {(60, 3600.0)})


def key_rates(*entries: tuple[str, str, str]) -> str:
    return "KEY,TIME_PERIOD,OBS_VALUE,UNIT\n" + "".join(f"FM.B.U2.EUR.4F.KR.{code}.LEV,{day},{value},PCPA\n" for code, day, value in entries)


class EcbRateTest(Case):
    # Invented rates; the handing over between the two series follows the ECB's own list.
    LIST = key_rates(("MRR_FR", "1999-01-01", "7"), ("MRR_FR", "2000-06-09", "8"), ("MRR_FR", "2008-10-15", "6"), ("MRR_FR", "2026-12-23", "5"),
                     ("MRR_MBR", "2000-06-28", "8.5"), ("MRR_MBR", "2008-10-08", "9"), ("MRR_MBR", "2008-10-15", ""))

    def rate(self, day: str, body: object = None, *argv: str):
        return self.run_stats({"data/FM/": self.LIST if body is None else body}, "ecb", "rate", "--on", day, "--out", self.out, *argv)

    def test_fixed_and_variable_tenders(self) -> None:
        for day, rate, series, began, change in (("2000-06-27", 8, "MRR_FR", "2000-06-09", "2000-06-28"), ("2000-06-28", 8.5, "MRR_MBR", "2000-06-28", "2008-10-08"),
                                                 ("2008-10-14", 9, "MRR_MBR", "2008-10-08", "2008-10-15"), ("2008-10-15", 6, "MRR_FR", "2008-10-15", "2026-12-23"),
                                                 ("2026-12-22", 6, "MRR_FR", "2008-10-15", "2026-12-23"), ("2026-12-26", 5, "MRR_FR", "2026-12-23", None)):
            code, (r,), err = self.rate(day)
            self.assertEqual((code, r["rate"], r["series_read"], r["in_force_since"], r["next_change"]), (0, rate, f"FM.B.U2.EUR.4F.KR.{series}.LEV", began, change), day)
            self.assertEqual("minimum bid rate" in err, series == "MRR_MBR")

    def test_days_without_a_rate(self) -> None:
        for day in ("1998-12-31", "2026-12-28"):
            self.assertEqual(self.rate(day)[0], _http.EXIT_NOT_FOUND, day)
        self.assertEqual(self.rate("26-1-1")[0], _http.EXIT_USAGE)

    def test_lists_that_cannot_be_trusted(self) -> None:
        half = key_rates(("MRR_FR", "1999-01-01", "7"))
        ended = key_rates(("MRR_FR", "1999-01-01", "7"), ("MRR_MBR", "2000-06-28", "8"), ("MRR_MBR", "2008-10-15", ""))
        for body in (half, ended, self.LIST.replace("PCPA", "XXX"), self.LIST + key_rates(("DFR", "2026-01-01", "1")).split("\n", 1)[1], key_rates(), "",
                     self.LIST + "FM.B.U2.EUR.4F.KR.MRR_MBR.LEV,2026-12-23,4,PCPA\n"):
            code, records, _ = self.rate("2026-12-26", body)
            self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []), body[-60:])

    def test_today_is_marked(self) -> None:
        self.assertIn("may not be in the list yet", self.rate("2026-12-27")[1][0]["today"])


class EcbFxTest(Case):
    def fx(self, day: str, window: list[tuple[str, str]], last: list[tuple[str, str]] = (), cur: str = "USD", came: str = "USD"):
        def body(rows):
            return "KEY,CURRENCY,CURRENCY_DENOM,TIME_PERIOD,OBS_VALUE,UNIT_MULT\n" + "".join(f"EXR.D.{came}.EUR.SP00.A,{came},EUR,{d},{v},0\n" for d, v in rows)
        return self.run_stats({"lastNObservations": body(last), "data/EXR/": body(window)}, "ecb", "fx", cur, "--on", day, "--out", self.out)

    def test_day_with_a_rate(self) -> None:
        code, (r,), _ = self.fx("2026-12-22", [("2026-12-21", "1.5"), ("2026-12-22", "1.6")])
        self.assertEqual((code, r["rate"], r["reads"]), (0, 1.6, "1 EUR = 1.6 USD"))

    def test_weekend_is_never_filled_in(self) -> None:
        code, records, err = self.fx("2026-12-19", [("2026-12-18", "1.5"), ("2026-12-21", "1.6")])
        self.assertEqual((code, records), (_http.EXIT_NOT_FOUND, []))
        for words in ("Saturday 2026-12-19", "Friday 2026-12-18: 1.5", "Monday 2026-12-21: 1.6"):
            self.assertIn(words, err)
        self.assertEqual(self.fx("2026-12-22", [("2026-12-22", "NaN")])[0], _http.EXIT_NOT_FOUND)

    def test_currency_that_stopped(self) -> None:
        code, _, err = self.fx("2026-12-22", [], [("2022-03-01", "99")])
        self.assertEqual(code, _http.EXIT_NOT_FOUND)
        self.assertIn("seems to have stopped publishing USD", err)

    def test_other_currency_and_wrong_codes(self) -> None:
        self.assertEqual(self.fx("2026-12-22", [("2026-12-22", "1")], came="GBP")[0], _http.EXIT_UPSTREAM)
        for cur in ("EUR", "dollar", "U+S"):
            self.assertEqual(self.fx("2026-12-22", [], cur=cur)[0], _http.EXIT_USAGE)

    def test_any_series(self) -> None:
        body = "KEY,TIME_PERIOD,OBS_VALUE,TITLE\nEXR.M.USD.EUR.SP00.A,2026-01,1,t\n"
        _, (r,), err = self.run_stats({"data/EXR/": body}, "ecb", "data", "EXR/M.USD+GBP.EUR.SP00.A", "--out", self.out)
        self.assertFalse(r["complete"])
        self.assertIn("GBP", err)
        self.assertEqual(self.run_stats({"data/EXR/": body}, "ecb", "data", "EXR/M.GBP.EUR.SP00.A", "--out", self.out)[0], _http.EXIT_UPSTREAM)
        self.assertEqual(self.run_stats({}, "ecb", "data", "EXR", "--out", self.out)[0], _http.EXIT_USAGE)


class BankOfEnglandTest(Case):
    LIST = "DATE,IUDBEDR\n02 Dec 2026,5\n03 Dec 2026,6\n04 Dec 2026,6\n07 Dec 2026,6\n08 Dec 2026,7\n"

    def rate(self, day: str, body: str | None = None):
        return self.run_stats({"iadb": body or self.LIST}, "boe", "rate", "--on", day, "--out", self.out)

    def test_working_day(self) -> None:
        _, (r,), _ = self.rate("2026-12-04")
        self.assertEqual((r["rate"], r["in_force_since"], r["next_change"], r["rate_after"]), (6, "2026-12-03", "2026-12-08", 7))
        self.assertNotIn("warning", r)

    def test_weekend_says_from_which_day_it_is(self) -> None:
        _, (r,), err = self.rate("2026-12-05")
        self.assertEqual((r["rate"], r["read_from_day"]), (6, "2026-12-04"))
        self.assertIn("Saturday 2026-12-05 is not in the list", err)

    def test_outside_the_list(self) -> None:
        for day in ("2026-12-01", "2026-12-09", "2027-01-04"):
            self.assertEqual(self.rate(day)[0], _http.EXIT_NOT_FOUND, day)

    def test_hole_and_error_page(self) -> None:
        self.assertEqual(self.rate("2026-12-15", "DATE,IUDBEDR\n02 Dec 2026,5\n21 Dec 2026,5\n")[0], _http.EXIT_UPSTREAM)
        self.assertEqual(self.rate("2026-12-04", "<!DOCTYPE html><title>Error</title>")[0], _http.EXIT_NOT_FOUND)

    def test_first_rate_of_the_list_may_be_older(self) -> None:
        self.assertEqual(self.rate("2026-12-02")[1][0]["in_force_since"], "2026-12-02 or earlier")

    def test_series(self) -> None:
        run = ("boe", "data", "IUDBEDR", "--out", self.out, "--since")
        self.assertTrue(self.run_stats({"iadb": self.LIST}, *run, "2026-12-01", "--until", "2026-12-08")[1][0]["complete"])
        self.assertEqual(self.run_stats({"iadb": self.LIST}, *run, "2026-12-07")[0], _http.EXIT_UPSTREAM)


class OnsTest(Case):
    SEARCH = {"count": 3, "items": [{"cdid": "ABCD", "dataset_id": "D1", "title": "t", "uri": "/economy/timeseries/abcd/d1", "release_date": "2026-01-01T"},
                                    {"cdid": "ABCD", "dataset_id": "D2", "title": "t", "uri": "/economy/timeseries/abcd/d2", "release_date": "2020-01-01T"},
                                    {"cdid": "WXYZ", "dataset_id": "D1", "title": "ABCD too", "uri": "/economy/timeseries/wxyz/d1"}]}

    def data(self, series: str, *argv: str, cdid: str = "ABCD", dataset: str = "D1"):
        def points(*pairs):
            return [{"date": d, "value": v} for d, v in pairs]
        body = {"description": {"cdid": cdid, "datasetId": dataset, "title": "t", "releaseDate": "2026-12-16T"}, "years": points(("2025", "9")), "quarters": [],
                "months": points(("2025 OCT", "1"), ("2025 NOV", "2"), ("2025 DEC", "3"))}
        return self.run_stats({"v1/search": self.SEARCH, "/data?": body}, "ons", "data", series, "--out", self.out, *argv)

    def test_months(self) -> None:
        code, (r,), _ = self.data("abcd/d1", "--freq", "months", "--since", "2025-11", "--until", "2025-12")
        self.assertEqual((code, r["rows"], r["first_period"], r["complete"], r["released"]), (0, 2, "2025-11", True, "2026-12-16"))
        self.assertNotIn("year", self.saved(r))

    def test_later_months_are_missed(self) -> None:
        self.assertFalse(self.data("ABCD/D1", "--freq", "months", "--until", "2026-01")[1][0]["complete"])
        self.assertEqual(self.data("ABCD/D1", "--since", "2026")[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.data("ABCD/D1", "--freq", "quarters")[0], _http.EXIT_NOT_FOUND)

    def test_which_series(self) -> None:
        code, _, err = self.data("ABCD")
        self.assertEqual(code, _http.EXIT_USAGE)
        self.assertIn("ABCD/D1 (2026-01-01) or ABCD/D2", err)
        self.assertEqual(self.data("NONE")[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.data("consumer prices")[0], _http.EXIT_USAGE)
        self.assertEqual(self.data("https://www.ons.gov.uk/economy/timeseries/abcd/d1")[0], 0)
        self.assertEqual(self.data("https://example.org/economy/timeseries/abcd/d1")[0], _http.EXIT_USAGE)

    def test_other_series_than_asked(self) -> None:
        self.assertEqual(self.data("ABCD/D1", cdid="WXYZ")[0], _http.EXIT_UPSTREAM)
        self.assertEqual(self.data("ABCD/D1", dataset="D2")[0], _http.EXIT_UPSTREAM)


class BlsTest(Case):
    def data(self, points: list[tuple[str, str, str]], *argv: str, message: list[str] = (), series: str = "CUUR01", status: str = "REQUEST_SUCCEEDED"):
        body = {"status": status, "message": list(message), "Results": {"series": [{"seriesID": series, "data": [
            {"year": y, "period": p, "value": v, "footnotes": [{"text": "no survey"}] if v == "-" else [{}]} for y, p, v in points]}]}}
        return self.run_stats({"api.bls.gov": body}, "bls", "data", "CUUR01", "--out", self.out, *(argv or ("--since", "2025", "--until", "2025")))

    def test_good_answer(self) -> None:
        code, (r,), _ = self.data([("2025", f"M{m:02d}", "1") for m in range(1, 14)])
        self.assertEqual((code, r["complete"], r["series"]), (0, True, 2))
        self.assertIn("CUUR01,average of the year,2025,1", self.saved(r))
        self.assertEqual(self.asked[0][1]["quota"], (25, 86400.0))

    def test_month_without_a_survey(self) -> None:
        _, (r,), err = self.data([("2025", f"M{m:02d}", "-" if m == 10 else "1") for m in range(1, 13)])
        self.assertFalse(r["complete"])
        self.assertIn("CUUR01 2025-10: no survey", err)

    def test_range_that_the_bls_would_cut(self) -> None:
        self.assertEqual(self.data([], "--since", "2005", "--until", "2026")[0], _http.EXIT_USAGE)
        self.assertEqual(self.asked, [])

    def test_wrong_answers(self) -> None:
        self.assertEqual(self.data([], message=["Series does not exist for Series CUUR01"])[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.data([])[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.data([("2025", "M01", "1")], series="OTHER1")[0], _http.EXIT_UPSTREAM)
        self.assertEqual(self.data([("2014", "M01", "1")])[0], _http.EXIT_UPSTREAM)
        self.assertEqual(self.data([("2025", "X9", "1")])[0], _http.EXIT_UPSTREAM)
        self.assertEqual(self.data([("2025", "M01", "1")], status="REQUEST_NOT_PROCESSED", message=["daily threshold"])[0], _http.EXIT_UPSTREAM)

    def test_other_messages_are_passed_on(self) -> None:
        self.assertIn("BLS says: careful", self.data([("2025", "A01", "1")], message=["careful"])[1][0]["notes"])


class AddressTest(Case):
    def test_a_code_cannot_change_the_address(self) -> None:
        for argv in (("worldbank", "data", "../x", "--area", "ESP"), ("ecb", "data", "EXR/../x"), ("boe", "data", "A&B=C", "--since", "2025"), ("bls", "data", "a/b/c/d/e", "--since", "2025")):
            self.assertEqual(self.run_stats({}, *argv, "--out", self.out)[0], _http.EXIT_USAGE, argv)
        self.assertEqual([unquote(u) for u, _ in self.asked], [])


if __name__ == "__main__":
    unittest.main()
