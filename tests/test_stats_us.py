"""Census Bureau and BEA in `fazan stats`: what the figures mean, what is missing, and that the key in the address is never shown or kept. The figures are invented."""
from __future__ import annotations

import contextlib
import io
import os
from pathlib import Path
import unittest
from unittest import mock

import httpx

from fazan import _http, doctor, stats, stats_bea, stats_census
from tests.test_stats_sources import Case

KEY = "invented-Key-778899"
ACS = "2023/acs/acs5"


def variable(name: str, **more: str) -> dict:
    return {"name": name, "label": "Estimate!!Total:!!Male:", "concept": "Invented Table", "predicateType": "int", "attributes": f"{name}A,{name[:-1]}M,{name[:-1]}MA", **more}


class KeyCase(Case):
    def setUp(self) -> None:
        super().setUp()
        env = mock.patch.dict(os.environ, {stats_census.KEY: KEY, stats_bea.KEY: KEY})
        env.start()
        self.addCleanup(env.stop)


class CensusTest(KeyCase):
    SETS = {"2023.json": {"dataset": [{"c_vintage": 2023, "c_dataset": ["acs", "acs5"], "title": "ACS 5-Year"}, {"c_vintage": 2023, "c_dataset": ["acs", "acs1"], "title": "ACS 1-Year"},
                                     {"c_vintage": 2023, "c_dataset": ["cbp"], "title": "Businesses"}, {"c_vintage": 2023, "c_dataset": ["cps"], "title": "Persons", "c_isMicrodata": True}]},
            "timeseries.json": {"dataset": [{"c_dataset": ["timeseries", "poor"], "title": "Poverty"}]}}

    def data(self, answer: object, *argv: str, ref: str = ACS, name: str = "B1_001E", about: dict | None = None, extra: dict | None = None):
        answers = {**self.SETS, **(extra or {}), f"variables/{name}.json": about or variable(name), "/variables/": (404, "<p>no</p>"), f"{ref}?get": answer}
        return self.run_stats(answers, "census", "data", ref, name, "--out", self.out, "--json", *(argv or ("--for", "state:06")))

    def acs(self, *rows: list, geo: tuple[str, ...] = ("state",)) -> list:
        return [["NAME", "B1_001E", "B1_001EA", "B1_001M", "B1_001MA", *geo], *rows]

    def test_figure_with_its_meaning_and_margin(self) -> None:
        code, (r,), err = self.data(self.acs(["California", "1200", None, "35", None, "06"]))
        self.assertEqual((code, r["complete"], r["rows"], r["covers"][:9]), (0, True, 1, "2019-2023"), err)
        self.assertIn("Estimate > Total > Male,Invented Table,California,06,2019-2023,1200,,35", self.saved(r))
        self.assertIn(stats_census.NOTICE, r["credit"])
        self.assertIn("not the figures of 2023", err)
        self.assertEqual(r["source_url"], "https://api.census.gov/data/2023/acs/acs5?get=NAME,B1_001E,B1_001EA,B1_001M,B1_001MA&for=state:06")

    def test_codes_for_no_value_are_never_figures(self) -> None:
        for sent, mark in (("-666666666", "-"), ("-999999999", "N"), ("-888888888", "(X)"), ("-666666666.0", None), ("-444444444", None), (None, None), ("250001", "250,000+"), ("2499", "2,500-"), ("N", None)):
            with self.subTest(sent):
                self.assertEqual(stats_census.number(sent, mark)[0], "")
                self.assertTrue(stats_census.number(sent, mark)[1])
                self.assertEqual(self.data(self.acs(["California", sent, mark, "-222222222", "**", "06"]))[0], _http.EXIT_NOT_FOUND)
        for sent in ("-66666666", "-12", "0", "12.5", "1.5e3"):
            self.assertEqual(stats_census.number(sent), (sent, ""))
        code, (r,), err = self.data(self.acs(["A", "-666666666", "-", "-222222222", "**", "001", "06"], ["B", "5", None, "2", None, "003", "06"], geo=("county", "state")), "--for", "county:001,003", "--in", "state:06")
        self.assertEqual((code, r["complete"]), (0, False))
        self.assertIn("too few cases", err)
        self.assertNotIn("06,2019-2023,-666666666", self.saved(r))

    def test_margin_that_is_missing_and_margin_that_is_not_needed(self) -> None:
        _, (r,), _ = self.data(self.acs(["California", "9", None, "-555555555", "*****", "06"]))
        self.assertTrue(r["complete"])
        self.assertIn("no sampling error", self.saved(r))
        _, (r,), err = self.data(self.acs(["California", "9", None, "-333333333", "***", "06"]))
        self.assertFalse(r["complete"])
        self.assertIn("no margin of error", err)
        _, (r,), err = self.data([["NAME", "B1_001E", "state"], ["California", "9", "06"]], about=variable("B1_001E", attributes=""))
        self.assertFalse(r["complete"])
        self.assertIn("do not quote them as exact", err)

    def test_area_that_the_bureau_leaves_out_without_a_word(self) -> None:
        _, (r,), err = self.data(self.acs(["California", "9", None, "2", None, "06"]), "--for", "state:06,99")
        self.assertFalse(r["complete"])
        self.assertIn("no figure for state 99", err)
        code, records, err = self.data(self.acs(["Texas", "9", None, "2", None, "48"]))
        self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []))
        self.assertFalse(self.data(self.acs(["A", "9", None, "2", None, "001", "06"], geo=("county", "state")), "--for", "county:*", "--in", "state:06")[1][0]["complete"])
        self.assertFalse(self.data(self.acs(["California", "9", None, "2", None, "06"]), "--for", "state:*")[1][0]["complete"])
        self.assertTrue(self.data(self.acs(*([s, "9", None, "2", None, s] for s in sorted(stats_census.STATES))), "--for", "state:*")[1][0]["complete"])
        self.assertEqual(len(stats_census.STATES), 51)

    def test_answers_that_are_no_table(self) -> None:
        whole = self.acs(["California", "9", None, "2", None, "06"])
        for answer, want in (((204, b""), _http.EXIT_NOT_FOUND), ((400, "error: unknown variable 'X'"), _http.EXIT_USAGE), (whole[:1], _http.EXIT_NOT_FOUND), ([], _http.EXIT_UPSTREAM),
                             ([whole[0], whole[1][:-1]], _http.EXIT_UPSTREAM), ('[["NAME","B1_001E"', _http.EXIT_UPSTREAM), ([["NAME", "state"], ["California", "06"]], _http.EXIT_UPSTREAM),
                             ((302, b""), _http.EXIT_CREDS), ("<html>Invalid Key</html>", _http.EXIT_CREDS), ((503, "busy"), _http.EXIT_UPSTREAM)):
            with self.subTest(answer):
                code, records, _ = self.data(answer)
                self.assertEqual((code, records), (want, []))

    def test_time_series(self) -> None:
        about = variable("X_PT", predicateType="float", attributes="")
        answer = [["NAME", "X_PT", "X_MOE", "time", "state"], ["California", "12.2", "0.10", "2020", "06"], ["California", "12.3", "0.10", "2022", "06"]]
        extra = {"variables/X_MOE.json": variable("X_MOE")}
        _, (r,), err = self.data(answer, "--for", "state:06", "--since", "2020", "--until", "2022", ref="timeseries/poor", name="X_PT", about=about, extra=extra)
        self.assertEqual((r["complete"], r["first_period"], r["last_period"]), (False, "2020", "2022"))
        self.assertIn("nothing between 2020 and 2022", err)
        self.assertIn("12.2,,0.10", self.saved(r))

    def test_figure_withheld_by_a_flag(self) -> None:
        about = variable("EMP", attributes="EMP_F")
        code, records, err = self.data([["NAME", "EMP", "EMP_F", "state"], ["California", "0", "D", "06"]], ref="2023/cbp", name="EMP", about=about)
        self.assertEqual((code, records), (_http.EXIT_NOT_FOUND, []))
        self.assertIn("withheld", err)

    def test_records_of_persons_are_refused(self) -> None:
        code, records, err = self.data([], ref="2023/cps", name="PEAGE")
        self.assertEqual((code, records), (_http.EXIT_USAGE, []))
        self.assertIn("single persons", err)
        self.assertEqual(self.run_stats(self.SETS, "census", "search", "persons", "--year", "2023")[0], _http.EXIT_NOT_FOUND)

    def test_questions_that_cannot_be_asked(self) -> None:
        for argv in (("--for", "state"), ("--for", "state:06", "--filter", "key=x"), ("--for", "state:06", "--since", "2020"), ("--in", "state:06"), ("--filter", "A=1")):
            self.assertEqual(self.data([], *argv)[0], _http.EXIT_USAGE, argv)

    def test_lists(self) -> None:
        answers = {**self.SETS, "groups.json": {"groups": [{"name": "B1", "description": "Median income"}]}, "groups/B1.json": {"variables": {
            "B1_001E": variable("B1_001E"), "B1_001M": {"label": "Margin of Error!!Total:"}, "B1_001EA": {"label": "Annotation of Estimate!!Total:"}, "NAME": {"label": "Geographic Area Name"}}}}
        self.assertEqual(self.run_stats(answers, "census", "tables", ACS, "income")[1][0]["table"], "B1")
        self.assertEqual([r["variable"] for r in self.run_stats(answers, "census", "variables", ACS, "--table", "b1")[1]], ["B1_001E"])
        self.assertEqual(self.run_stats(answers, "census", "variables", ACS)[0], _http.EXIT_USAGE)


class BeaTest(KeyCase):
    PARAMS = {"Parameter": [{"ParameterName": n, "ParameterIsRequiredFlag": "1"} for n in ("TableName", "Frequency", "Year")]}

    def row(self, period: str, value: str, **more: str) -> dict:
        return {"TableName": "T10105", "SeriesCode": "A1", "LineNumber": "1", "LineDescription": "Gross domestic product", "TimePeriod": period, "METRIC_NAME": "Current Dollars",
                "CL_UNIT": "Level", "UNIT_MULT": "6", "DataValue": value, "NoteRef": "T10105", **more}

    def data(self, results: object, *argv: str, params: object = None, table: str = "NIPA/T10105"):
        whole = results if isinstance(results, (tuple, str)) else {"BEAAPI": {"Request": {"RequestParam": [{"ParameterName": "USERID", "ParameterValue": "(your key)"}]}, "Results": results}}
        return self.run_stats({"GetParameterList": {"BEAAPI": {"Results": params or self.PARAMS}}, "GetData": whole}, "bea", "data", table, "--out", self.out, "--json",
                              *(argv or ("--filter", "Frequency=Q", "--since", "2025", "--until", "2025")))

    def test_table_headed_billions_has_figures_in_millions(self) -> None:
        rows = [self.row(f"2025Q{q}", v) for q, v in enumerate(("1,234,567", "2,000", "-3.5", "4"), 1)]
        code, (r,), err = self.data({"Data": rows, "Notes": [{"NoteRef": "T10105", "NoteText": "Table 1.1.5. Invented [Billions of dollars] - LastRevised: December 23, 2026"}]})
        self.assertEqual((code, r["complete"], r["rows"], r["last_update"]), (0, True, 4, "December 23, 2026"), err)
        self.assertIn("in millions", r["unit"])
        self.assertIn("another size", r["unit"])
        self.assertIn('"1,234,567",T10105,2025-Q1,1234567,Q', self.saved(r))
        self.assertIn(stats_bea.NOTICE, r["credit"])
        self.assertEqual(r["source_url"], "https://apps.bea.gov/api/data?method=GetData&DatasetName=NIPA&TableName=T10105&Frequency=Q&Year=2025&ResultFormat=JSON")

    def test_unit_that_only_the_notes_name(self) -> None:
        rows = [{"DataValue": "269.8", "Frequency": "Q", "Industry": "11", "NoteRef": "1", "Quarter": q, "TableID": "1", "Year": "2025"} for q in ("I", "II", "III", "IV")]
        params = {"Parameter": [{"ParameterName": n, "ParameterIsRequiredFlag": "1"} for n in ("TableID", "Frequency", "Industry", "Year")]}
        _, (r,), _ = self.data({"Data": rows, "Notes": {"NoteRef": "1", "NoteText": "Value Added [Billions of dollars]"}}, "--filter", "Frequency=Q", "--filter", "Industry=11", "--since", "2025", "--until", "2025",
                               params=params, table="GDPbyIndustry/1")
        self.assertEqual((r["complete"], r["unit"]), (True, "not said in the rows; the notes say Billions of dollars"))

    def test_frequency_shows_in_the_periods(self) -> None:
        whole = [self.row(f"2025Q{q}", "1") for q in (1, 2, 3, 4)]
        self.assertEqual(self.data({"Data": whole}, "--filter", "Frequency=A", "--since", "2025", "--until", "2025")[0], _http.EXIT_UPSTREAM)
        _, (r,), err = self.data({"Data": whole}, "--filter", "Frequency=Q,M", "--since", "2025", "--until", "2025")
        self.assertFalse(r["complete"])
        self.assertIn("no figure for frequency M", err)

    def test_marks_are_no_figures(self) -> None:
        for mark in ("(NA)", "(D)", "(L)", "(NM)", "", "---", ".", "1,2", None):
            self.assertEqual(stats_bea.number(mark), "", mark)
        for sent, value in (("1,234.5", "1234.5"), ("-8.5", "-8.5"), ("0", "0"), (".5", ".5"), ("45359", "45359")):
            self.assertEqual(stats_bea.number(sent), value)
        _, (r,), err = self.data({"Data": [self.row("2025Q1", "1"), self.row("2025Q2", "(D)"), self.row("2025Q3", "3"), self.row("2025Q4", "4")]})
        self.assertFalse(r["complete"])
        self.assertIn("(D)", err)

    def test_part_of_the_years_is_said(self) -> None:
        rows = {"Data": [self.row("2024", "1")]}
        _, (r,), err = self.data(rows, "--filter", "Frequency=A", "--since", "2023", "--until", "2025")
        self.assertFalse(r["complete"])
        self.assertRegex(err, "start after 2023: .*2024")
        self.assertRegex(err, "end before 2025: .*2024")
        self.assertEqual(self.data(rows, "--filter", "Frequency=A", "--since", "2025", "--until", "2025")[0], _http.EXIT_UPSTREAM)

    def test_errors_that_come_with_http_200(self) -> None:
        def error(code: str, text: str, **more: object) -> dict:
            return {"Error": {"APIErrorCode": code, "APIErrorDescription": text, **more}}
        for e, want in ((error("1", "Invalid Request - Invalid API UserId."), _http.EXIT_CREDS), (error("4", "This UserId is not active."), _http.EXIT_CREDS),
                        (error("7", "Request Denied"), _http.EXIT_UPSTREAM), (error("204", "Error retrieving data.", ErrorDetail={"Description": "No data exist for selected criteria"}), _http.EXIT_NOT_FOUND)):
            for answer in (e, [e], {**e, "Data": [self.row("2025Q1", "1")]}):
                code, records, _ = self.data(answer)
                self.assertEqual((code, records), (want, []))
        self.assertEqual(self.run_stats({"api/data": {"BEAAPI": error("4", "This UserId is not active.")}}, "bea", "search", "gdp")[0], _http.EXIT_CREDS)

    def test_answers_that_are_no_table(self) -> None:
        for answer, want in (({"Data": []}, _http.EXIT_NOT_FOUND), ({}, _http.EXIT_NOT_FOUND), ({"Data": [{"TimePeriod": "2025"}]}, _http.EXIT_UPSTREAM), ('{"BEAAPI": {"Res', _http.EXIT_UPSTREAM),
                             ({"Data": [self.row("2025Q1", "1"), {"DataValue": "2", "TimePeriod": "2025Q2"}]}, _http.EXIT_UPSTREAM), ({"Data": [self.row("soon", "1")]}, _http.EXIT_UPSTREAM),
                             ({"Data": [self.row("2025Q1", "1", TableName="T99999")]}, _http.EXIT_UPSTREAM), ([{"Data": [self.row("2025Q1", "1")]}] * 2, _http.EXIT_UPSTREAM), ((503, "busy"), _http.EXIT_UPSTREAM)):
            with self.subTest(answer):
                code, records, _ = self.data(answer)
                self.assertEqual((code, records), (want, []))

    def test_filters(self) -> None:
        self.assertEqual(self.data({}, "--since", "2025")[0], _http.EXIT_USAGE)  # Frequency is needed
        self.assertEqual(self.data({}, "--filter", "Frequency=A", "--filter", "Country=ES", "--since", "2025")[0], _http.EXIT_USAGE)  # the BEA would pass over it
        self.assertEqual(self.data({}, "--filter", "UserID=x", "--since", "2025")[0], _http.EXIT_USAGE)
        rows = {"Data": [self.row("2025", "1"), self.row("2025", "2", LineNumber="2", SeriesCode="A2")]}
        _, (r,), _ = self.data(rows, "--filter", "Frequency=A", "--line", "2", "--since", "2025", "--until", "2025")
        self.assertEqual(r["rows"], 1)
        self.assertEqual(self.data(rows, "--filter", "Frequency=A", "--line", "7", "--since", "2025", "--until", "2025")[0], _http.EXIT_NOT_FOUND)

    def test_search_distinguishes_unknown_and_tableless_datasets(self) -> None:
        code, records, err = self.run_stats({}, "bea", "search", "gdp", "--dataset", "FAKE")
        self.assertEqual((code, records), (_http.EXIT_USAGE, []))
        self.assertIn("'FAKE' is not a BEA dataset", err)
        self.assertNotIn("dims FAKE", err)

        code, records, err = self.run_stats({}, "bea", "search", "gdp", "--dataset", "ITA")
        self.assertEqual((code, records), (_http.EXIT_USAGE, []))
        self.assertIn("ITA has no tables to search", err)
        self.assertIn("fazan stats bea dims ITA", err)

    def test_regional_table(self) -> None:
        params = {"Parameter": [{"ParameterName": n, "ParameterIsRequiredFlag": f} for n, f in (("GeoFips", "1"), ("LineCode", "1"), ("TableName", "1"), ("Year", "0"))]}
        def ask(rows: list, *argv: str):
            return self.data({"PublicTable": "SAINC1 Invented", "Data": rows}, *argv, "--since", "2024", "--until", "2024", params=params, table="Regional/SAINC1")
        def row(place: str, line: str = "3") -> dict:
            return {"Code": f"SAINC1-{line}", "GeoFips": place, "GeoName": "X", "TimePeriod": "2024", "CL_UNIT": "Dollars", "UNIT_MULT": "0", "DataValue": "5"}
        _, (r,), _ = ask([row("06000"), row("48000")], "--filter", "GeoFips=STATE", "--filter", "LineCode=3")
        self.assertEqual((r["complete"], r["unit"]), (True, "Dollars"))
        self.assertFalse(ask([row("06000")], "--filter", "GeoFips=06000,99000", "--filter", "LineCode=3")[1][0]["complete"])
        self.assertEqual(ask([row("06000", "1")], "--filter", "GeoFips=06000", "--filter", "LineCode=3")[0], _http.EXIT_UPSTREAM)

    def test_regional_table_with_two_lines(self) -> None:
        """The BEA refuses LineCode=1,2 (its error 41), so Fazan sends a request for each line."""
        params = {"Parameter": [{"ParameterName": n, "ParameterIsRequiredFlag": f} for n, f in (("GeoFips", "1"), ("LineCode", "1"), ("TableName", "1"), ("Year", "0"))]}
        def answer(line: str, *sent: str) -> dict:
            rows = [{"Code": f"SAINC1-{n}", "GeoFips": "06000", "GeoName": "X", "TimePeriod": "2024", "CL_UNIT": f"Unit {n}", "UNIT_MULT": "0", "DataValue": n} for n in sent]
            return {"BEAAPI": {"Results": {"PublicTable": "SAINC1 Invented", "Data": rows, "Notes": [{"NoteRef": "0", "NoteText": "For all"}, {"NoteRef": line, "NoteText": f"Note {line}"}]}}}
        refused = {"BEAAPI": {"Results": {"Error": {"APIErrorCode": "41", "APIErrorDescription": "Multiple parameter values were supplied"}}}}
        def ask(one: object, two: object, lines: str = "1,2"):
            answers = {"GetParameterList": {"BEAAPI": {"Results": params}}, "LineCode=1,2": refused, "LineCode=1%2C2": refused, "LineCode=1&": one, "LineCode=2&": two}
            return self.run_stats(answers, "bea", "data", "Regional/SAINC1", "--out", self.out, "--filter", "GeoFips=06000", "--filter", f"LineCode={lines}", "--since", "2024", "--until", "2024")
        code, (r,), err = ask(answer("1", "1"), answer("2", "2"))
        self.assertEqual((code, r["complete"], r["rows"], r["unit"], r["bea_notes"]), (0, True, 2, "Unit 1; Unit 2", ["For all", "Note 1", "Note 2"]), err)
        self.assertEqual([u.split("LineCode=")[1][:2] for u in r["source_urls"]], ["1&", "2&"])
        self.assertNotIn(KEY, str(r))
        _, (r,), _ = ask(answer("1", "1"), answer("2"))
        self.assertFalse(r["complete"])
        self.assertIn("SAINC1-2", " ".join(r["notes"]))
        self.assertEqual(ask(answer("1", "1"), answer("2", "3"))[0], _http.EXIT_UPSTREAM)  # another line than the one asked for
        code, records, err = ask(answer("1", "1"), (503, "busy"))
        self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []))  # half an answer is not saved
        self.assertIn("asking for line 2", err)
        self.assertEqual(ask({}, {}, "1,ALL")[0], _http.EXIT_USAGE)

    def test_periods_and_lists(self) -> None:
        for r, want in (({"TimePeriod": "2025M7"}, "2025-07"), ({"TimePeriod": "2025Q3"}, "2025-Q3"), ({"Year": "2025", "Quarter": "IV"}, "2025-Q4"), ({"Year": "2025", "Quarter": "2025"}, "2025"), ({"Year": "2025"}, "2025")):
            self.assertEqual(stats_bea.period(r), want)
        for value in ({"TableName": "T1", "Description": "Real GDP"}, {"Key": "T1", "Desc": "Real GDP"}):
            _, (r,), _ = self.run_stats({"GetParameterValues": {"BEAAPI": {"Results": {"ParamValue": value}}}}, "bea", "search", "gdp", "--dataset", "NIPA")
            self.assertEqual(r["table"], "NIPA/T1")


class SecretTest(KeyCase):
    """The real way through _http, with a server that repeats the key wherever it can."""
    ASK = {"census": ["census", "data", ACS, "B1_001E", "--for", "state:06"], "bea": ["bea", "data", "NIPA/T10105", "--filter", "Frequency=A", "--since", "2025", "--until", "2025"]}

    def run_real(self, which: str, answer) -> tuple[int, str]:
        real, out = httpx.Client, io.StringIO()
        self.requests: list[httpx.Request] = []

        def serve(r: httpx.Request) -> httpx.Response:
            self.requests.append(r)
            if KEY not in str(r.url):
                path = r.url.path
                return httpx.Response(200, json=CensusTest.SETS["2023.json"] if path.endswith("2023.json") else variable("B1_001E"))
            return answer(r)
        with mock.patch.object(_http, "make_client", lambda follow_redirects=True, **k: real(transport=httpx.MockTransport(serve), follow_redirects=follow_redirects)), \
             mock.patch("time.sleep"), mock.patch.object(_http, "rate_limit", return_value=True), mock.patch("sys.argv", ["fazan", "stats", *self.ASK[which], "--out", self.out]), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            a = stats.build_parser().parse_args([*self.ASK[which], "--out", self.out])
            try:
                a.fn(a)
                code = 0
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue()

    def nowhere(self, said: str) -> None:
        for form in (KEY, KEY.upper(), KEY.lower()):
            self.assertNotIn(form, said)
            for p in Path(self.out).rglob("*"):
                self.assertNotIn(form, str(p))
                if p.is_file():
                    self.assertNotIn(form.encode(), p.read_bytes(), p)

    def good(self, r: httpx.Request) -> httpx.Response:
        if "census" in r.url.host:
            return httpx.Response(200, json=[["NAME", "B1_001E", "B1_001EA", "B1_001M", "B1_001MA", "state"], [f"California {KEY}", "9", None, "2", None, "06"]])
        body = BeaTest.PARAMS if "GetParameterList" in str(r.url) else {"Data": [BeaTest.row(BeaTest(), "2025", "9")], "Notes": [{"NoteText": KEY.upper()}]}
        return httpx.Response(200, json={"BEAAPI": {"Request": {"RequestParam": [{"ParameterName": "USERID", "ParameterValue": KEY.upper()}]}, "Results": body}})

    def test_saved_figures(self) -> None:
        for which in self.ASK:
            with self.subTest(which):
                code, said = self.run_real(which, self.good)
                self.assertEqual(code, 0, said)
                self.assertTrue(any(KEY in str(r.url) for r in self.requests))
                self.nowhere(said)

    def test_failures(self) -> None:
        def broken(r: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(f"no way to {r.url}")
        ways = {"redirect": lambda r: httpx.Response(302, headers={"location": f"https://elsewhere.example/?key={KEY}"}), "page": lambda r: httpx.Response(200, text=f"<p>{r.url}</p>"),
                "refused": lambda r: httpx.Response(400, text=f"error: {KEY.upper()}"), "busy": lambda r: httpx.Response(503, text=str(r.url)), "limit": lambda r: httpx.Response(429, text=str(r.url)),
                "junk": lambda r: httpx.Response(200, text=f'{{"a": "{KEY}'), "strange": lambda r: httpx.Response(200, json={"a": KEY}), "broken": broken}
        for which in self.ASK:
            for name, way in ways.items():
                with self.subTest(which, way=name):
                    code, said = self.run_real(which, way)
                    self.assertIn(code, (_http.EXIT_USAGE, _http.EXIT_CREDS, _http.EXIT_UPSTREAM))
                    self.nowhere(said)
                    self.assertFalse([r for r in self.requests if r.url.host == "elsewhere.example"])

    def test_no_key_and_damaged_key(self) -> None:
        for module, which in ((stats_census, "census"), (stats_bea, "bea")):
            for key in ("", "abc def ghi", "short", "schlüssel-123", "a&b=cdefgh"):
                with self.subTest(which, key=key), mock.patch.dict(os.environ, {module.KEY: key}):
                    code, records, err = self.run_stats(CensusTest.SETS, *self.ASK[which])
                    self.assertEqual((code, records), (_http.EXIT_CREDS, []))
                    self.assertIn(module.KEY, err)
                    self.assertIn("https://", err)
                    self.assertFalse(key and key in err)
                    self.assertFalse(self.asked)

    def test_doctor_names_the_variables_only(self) -> None:
        found = [f for f in doctor._keys() if stats_census.KEY in f[2] or stats_bea.KEY in f[2]]
        self.assertEqual([f[1] for f in found], ["OK", "OK"])
        self.assertNotIn(KEY, str(found))


if __name__ == "__main__":
    unittest.main()
