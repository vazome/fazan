"""Japan's Statistics Dashboard in `fazan stats estat`. No network: the answers are invented, in the form of the service."""
from __future__ import annotations

from fazan import _http
from tests.test_stats_sources import Case

CODE = "0900000000000010000"
YEARS, CITIES, FISCAL, PREFECTURES = (CODE + tail for tail in ("030201", "030401", "040201", "030301"))


def answer(root: str, **body: object) -> dict:
    return {root: {"RESULT": {"status": "0", "errorMsg": "Success."}, **body}}


def kind(cycle: str, rank: str, last: str = "99991200") -> dict:
    return {"@name": "Number of bakeries", "@fromDate": "2010CY00", "@toDate": last, "cycle": {"@code": cycle}, "RegionalRank": {"@code": rank}, "IsSeasonal": {"@code": "1"}, "@statName": "Survey of Bakeries", "@unit": "shop"}


ABOUT = answer("GET_META_INDICATOR_INF", METADATA_INF={"CLASS_INF": {"CLASS_OBJ": {"@name": "Number of bakeries", "@code": CODE, "details": {"detail": {"@name": "Bakery", "$": "A shop that bakes"}},
                                                                   "CLASS": [kind("3", "2"), kind("3", "4"), kind("4", "2"), kind("3", "3", "2015CY00")]}}})
NOTHING = {"GET_STATS": {"RESULT": {"status": "1", "errorMsg": "It ended normally but data did not exist."}}}


def value(time: str, figure: str, region: str = "00000", cycle: str = "3", rank: str = "2", early: str = "0", note: str = "") -> dict:
    out: dict = {"VALUE": {"@indicator": CODE, "@unit": "1", "@stat": "S", "@regionCode": region, "@time": time, "@cycle": cycle, "@regionRank": rank, "@isSeasonal": "1", "@isProvisional": early, "$": figure}}
    return {**out, "CELL_ANNOTATIONS": {"$": note}} if note else out


def stats(*values: dict, total: int | None = None) -> dict:
    return answer("GET_STATS", STATISTICAL_DATA={
        "RESULT_INF": {"TOTAL_NUMBER": str(len(values) if total is None else total)}, "TABLE_INF": {"STAT_NAME": {"@code": "S", "$": "Survey of Bakeries"}},
        "CLASS_INF": {"CLASS_OBJ": [{"@id": "unit", "CLASS": {"@code": "1", "$": "shop"}},
                                    {"@id": "regionCode", "CLASS": [{"@code": "00000", "@name": "Japan"}, {"@code": "13101", "@name": "Chiyoda-ku"}, {"@code": "13000", "@name": "Tokyo-to"}]}]},
        "DATA_INF": {"DATA_OBJ": list(values)}})


class JapanTest(Case):
    def data(self, series: str, sent: object, *more: str) -> tuple[int, list[dict], str]:
        return self.run_stats({"getIndicatorInfo": ABOUT, "getData": sent}, "estat", "data", series, "--out", self.out, *more)

    def test_figures_keep_unit_note_and_provisional_mark(self) -> None:
        code, (record,), err = self.data(YEARS, stats(value("2024CY00", "90"), value("2025CY00", "91", note="Counted anew."), value("2026CY00", "92", early="1")), "--since", "2025")
        self.assertEqual((code, record["rows"], record["complete"], record["unit"]), (0, 2, True, "shop"), err)
        self.assertEqual(record["provisional_periods"], ["2026"])
        self.assertIn("Counted anew.", self.saved(record))
        self.assertIn("Statistics Dashboard", record["credit"])

    def test_cut_answer_and_another_series_end_the_run(self) -> None:
        for sent in (stats(value("2024CY00", "90"), total=2), stats(value("2024CY00", "90", cycle="4")), stats(value("2024", "90")), {"GET_STATS": {}}):
            code, records, _ = self.data(YEARS, sent)
            self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []))

    def test_another_region_ends_the_run(self) -> None:
        code, records, err = self.data(CITIES, stats(value("2025CY00", "5", "13000", rank="4")), "--region", "13101")
        self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []))
        self.assertIn("nobody asked for", err)

    def test_a_city_must_be_named_and_the_country_has_none(self) -> None:
        self.assertEqual(self.data(CITIES, NOTHING)[0], _http.EXIT_USAGE)
        self.assertEqual(self.data(YEARS, NOTHING, "--region", "Tokyo-to")[0], _http.EXIT_USAGE)
        self.assertFalse([u for u, _ in self.asked if "getData" in u])

    def test_a_survey_every_five_years_has_no_fault(self) -> None:
        code, (record,), _ = self.data(CITIES, stats(value("2015CY00", "3", "13101", rank="4"), value("2020CY00", "4", "13101", rank="4"), value("2025CY00", "5", "13101", rank="4")), "--region", "13101")
        self.assertEqual((code, record["complete"]), (0, True))
        self.assertIn("nothing between 2015 and 2020", record["years_without_a_figure"][0])

    def test_nothing_for_the_question(self) -> None:
        self.assertEqual(self.data(YEARS, NOTHING)[0], _http.EXIT_NOT_FOUND)
        code, _, err = self.data(YEARS, stats(value("2024CY00", "90")), "--since", "2026")
        self.assertEqual(code, _http.EXIT_NOT_FOUND)
        self.assertIn("2024", err)

    def test_fiscal_year_is_said(self) -> None:
        code, (record,), err = self.data(FISCAL, stats(value("2025FY00", "90", cycle="4")))
        self.assertEqual(code, 0)
        self.assertIn("April 2025 to March 2026", record["warning"])
        self.assertIn("WARNING", err)

    def test_search(self) -> None:
        code, records, _ = self.run_stats({"getIndicatorInfo": ABOUT}, "estat", "search", "bakeries number")
        self.assertEqual((code, len(records)), (0, 4))
        self.assertEqual({r["series"]: r["end"] for r in records}[YEARS], "still published")
        self.assertEqual({r["series"]: r["end"] for r in records}[PREFECTURES], "2015")

    def test_regions(self) -> None:
        regions = answer("GET_META_REGION_INF", METADATA_INF={"CLASS_INF": {"CLASS_OBJ": {"@parentRegionCode": "13100", "CLASS": [{"@regionCode": "13101", "@name": "Chiyoda-ku"}, {"@regionCode": "13102", "@name": "Chuo-ku"}]}}})
        self.assertEqual(self.run_stats({"getRegionInfo": regions}, "estat", "regions", "--below", "13100", "chiyoda")[1], [{"region": "13101", "name": "Chiyoda-ku"}])
        none = {"GET_META_REGION_INF": {"RESULT": {"status": "1"}}}
        self.assertEqual(self.run_stats({"getRegionInfo": none}, "estat", "regions", "--below", "99999")[0], _http.EXIT_NOT_FOUND)
