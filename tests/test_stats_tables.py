"""Statistics Netherlands, Statistics Canada and the UN's development goals in `fazan stats`. No network: the answers are invented, in the form each office uses."""
from __future__ import annotations

import copy
import unittest

from fazan import _http, stats_tables
from tests.test_stats_sources import Case


class CbsTest(Case):
    PERIODS = {"2024JJ00": "Definitief", "2025MM11": "Definitief", "2025MM12": "Voorlopig", "2025JJ00": "Voorlopig"}

    def seen(self, period: str, value: object = 1, measure: str = "M1", area: str = "NL", **more: object) -> dict:
        return {"Measure": measure, "ValueAttribute": "None", "Value": value, "StringValue": None, "Regio": area, "Perioden": period, **more}

    def data(self, found: list[dict], *argv: str, answer: object = None, status: str = "Regulier"):
        def codes(pairs):
            return {"value": [{"Identifier": i, "Title": t, "Status": s} for i, t, s in pairs]}
        return self.run_stats({
            "T1/Properties": {"Identifier": "T1", "Title": "Appels", "Modified": "2026-01-01T", "Status": status}, "T1/Dimensions": {"value": [
                {"Identifier": "Regio", "Title": "Regio's", "Kind": "Dimension"}, {"Identifier": "Perioden", "Title": "Perioden", "Kind": "TimeDimension"}]},
            "T1/MeasureCodes": {"value": [{"Identifier": "M1", "Title": "Prijs", "Unit": "euro"}, {"Identifier": "M2", "Title": "Aantal", "Unit": ""}]},
            "T1/RegioCodes": codes([("NL", "Nederland", None), ("GR", "Groningen", None)]), "T1/PeriodenCodes": codes([(p, p[:4], s) for p, s in self.PERIODS.items()]),
            "T1/Observations": {"@odata.count": len(found), "value": found} if answer is None else answer}, "cbs", "data", "T1", "--out", self.out, *argv)

    def test_months_and_years_in_one_table(self) -> None:
        found = [self.seen("2025MM11", 2), self.seen("2025MM12", 3), self.seen("2025JJ00", 4)]
        code, (r,), err = self.data(found, "--since", "2025", "--filter", "Measure=M1", "--filter", "regio=Nederland")
        self.assertEqual((code, r["rows"], r["series"], r["provisional_periods"]), (0, 3, 2, ["2025", "2025-12"]))
        self.assertEqual(r["notes"], ["1 of 2 series start after 2025: M1 NL starts at 2025-11"])
        self.assertIn("M1,Prijs (euro),NL,Nederland,2025M12,2025,2025-12,3,,Voorlopig", self.saved(r))
        self.assertEqual(self.asked[-1][1]["params"]["$filter"], "Measure in ('M1') and Regio in ('NL') and Perioden ge '2025JJ00' and Perioden le '2025MM12'")

    def test_only_the_periods_asked_for_are_kept(self) -> None:
        # Between 2025JJ00 and 2025MM12 lies 2025MM11 too.
        _, (r,), _ = self.data([self.seen("2025MM11"), self.seen("2025MM12")], "--since", "2025-12", "--until", "2025-12", "--filter", "Regio=NL", "--filter", "Measure=M1")
        self.assertEqual((r["rows"], r["first_period"]), (1, "2025-12"))

    def test_wrong_answers(self) -> None:
        good = [self.seen("2025MM11")]
        for answer in ({"@odata.count": 2, "value": good}, {"value": good}, {"@odata.count": 1, "value": [self.seen("2031MM01")]}, {"@odata.count": 1, "value": [self.seen("2025MM11", area="GR")]},
                       {"@odata.count": 1, "value": [self.seen("2025MM11", area="XX")]}, {"@odata.count": 1, "value": good, "@odata.nextLink": "https://example.org/odata/v1/CBS/T1"}, {"error": "busy"}, []):
            code, records, _ = self.data([], "--filter", "Regio=NL", answer=answer)
            self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []), answer)
        self.assertEqual(self.data([])[0], _http.EXIT_NOT_FOUND)

    def test_what_is_missing_is_said(self) -> None:
        _, (r,), err = self.data([self.seen("2025MM11"), self.seen("2025MM12", None, ValueAttribute="Confidential")], "--filter", "Regio=NL,GR", "--filter", "Measure=M1", status="Gediscontinueerd")
        self.assertFalse(r["complete"])
        self.assertEqual(r["state_of_the_table"], "Gediscontinueerd")
        self.assertIn("no figure for Regio GR", err)
        self.assertIn(",,Confidential,", self.saved(r))

    def test_periods_and_names(self) -> None:
        for code, period in (("2025MM12", "2025M12"), ("2025KW03", "2025Q3"), ("2025HJ02", "2025H2"), ("2025JJ00", "2025"), ("2025X000", "2025X000")):
            self.assertEqual(stats_tables.cbs_period(code), period)
        self.assertEqual(self.run_stats({}, "cbs", "data", "../x", "--out", self.out)[0], _http.EXIT_USAGE)

    def test_search(self) -> None:
        answer = {"@odata.count": 9, "value": [{"Identifier": "T1", "Title": "Appels", "Status": "Regulier", "Modified": "2026-01-01T"}]}
        _, (r,), err = self.run_stats({"Datasets": answer}, "cbs", "search", "D'Appels", "--limit", "1")
        self.assertEqual(r["table"], "T1")
        self.assertIn("9 hits", err)
        self.assertEqual(self.asked[-1][1]["params"]["$filter"], "contains(tolower(Title),'d''appels')")


class CanadaTest(Case):
    META = {"productId": "12345678", "cubeTitleEn": "Apples", "archiveStatusCode": "2", "releaseTime": "2026-12-14T08:30", "dimension": [
        {"dimensionPositionId": 2, "dimensionNameEn": "Kind", "member": [{"memberId": 5, "memberNameEn": "Red"}, {"memberId": 6, "memberNameEn": "Green"}]},
        {"dimensionPositionId": 1, "dimensionNameEn": "Geography", "member": [{"memberId": 2, "memberNameEn": "Canada"}]}]}
    CODES = {"scalar": [{"scalarFactorCode": 3, "scalarFactorDescEn": "thousands"}], "status": [{"statusCode": "1", "statusDescEn": "not available"}], "symbol": [{"symbolCode": "1", "symbolDescEn": "preliminary"}],
             "securityLevel": [{"securityLevelCode": 1, "securityLevelDescEn": "suppressed"}], "uom": [{"memberUomCode": 7, "memberUomEn": "Tonnes"}]}

    def series(self, kind: int, vector: int, code: int = 0) -> dict:
        return {"status": "SUCCESS", "object": {"responseStatusCode": code, "productId": 12345678, "coordinate": f"2.{kind}.0.0.0.0.0.0.0.0", "vectorId": vector, "memberUomCode": 7}}

    def points(self, vector: int, *days: tuple[str, object], freq: int = 6, **more: object) -> dict:
        return {"status": "SUCCESS", "object": {"responseStatusCode": 0, "vectorId": vector, "vectorDataPoint": [
            {"refPer": d, "value": v, "scalarFactorCode": 3, "symbolCode": 0, "statusCode": 0 if v is not None else 1, "securityLevelCode": 0, "frequencyCode": freq, "releaseTime": "2026-12-14T08:30", **more} for d, v in days]}}

    def data(self, series: object, points: object, *argv: str, meta: object = None):
        return self.run_stats({"getCubeMetadata": [{"status": "SUCCESS", "object": self.META}] if meta is None else meta, "getSeriesInfo": series, "ByReferencePeriodRange": points,
                               "getCodeSets": {"status": "SUCCESS", "object": self.CODES}}, "statcan", "data", "12-34-5678-01", "--out", self.out, *argv)

    def test_good_answer(self) -> None:
        code, (r,), err = self.data([self.series(5, 11)], [self.points(11, ("2026-10-01", 1), ("2026-11-01", 2))], "--filter", "kind=red", "--since", "2026-10", "--until", "2026-11")
        self.assertEqual((code, r["complete"], r["rows"], r["dataset"]), (0, True, 2, "statcan:12345678"), err)
        self.assertIn("v11,2,Canada,5,Red,2026-11,2,thousands,Tonnes,,2026-12-14T08:30", self.saved(r))
        self.assertEqual([x["coordinate"] for x in self.asked[1][1]["json_body"]], ["2.5.0.0.0.0.0.0.0.0"])

    def test_combination_without_a_series_is_said(self) -> None:
        _, (r,), err = self.data([self.series(5, 11), self.series(6, 0, 2)], [self.points(11, ("2026-11-01", 2), ("2026-12-01", None))], "--filter", "Kind=Red,Green")
        self.assertEqual((r["complete"], r["combinations_without_a_series"]), (False, 1))
        self.assertIn("no figure for Kind 6", err)
        self.assertIn("not available", self.saved(r))
        self.assertEqual(self.data([self.series(5, 0, 2), self.series(6, 0, 2)], [])[0], _http.EXIT_NOT_FOUND)

    def test_wrong_answers(self) -> None:
        one, good = [self.series(5, 11)], [self.points(11, ("2026-11-01", 2))]
        other = copy.deepcopy(one)
        other[0]["object"]["productId"] = 99
        for series, points, code in (([], good, 4), ([self.series(5, 0, 6)], good, 4), ([{"status": "FAILED", "object": "busy"}], good, 4), (other, good, 4), ([self.series(6, 11)], good, 4),
                                     (one, [self.points(12, ("2026-11-01", 2))], 4), (one, [], 4), (one, [{"status": "FAILED", "object": "busy"}], 3), (one, {"x": 1}, 4),
                                     (one, [self.points(11, ("soon", 2))], 4), (one, [self.points(11, ("2020-01-01", 2))], 3), (one, (409, "locked"), 4)):
            got, records, _ = self.data(series, points, "--filter", "Kind=Red", "--since", "2026")
            self.assertEqual((got, records), (code, []), (series, points))
        self.assertEqual(self.data(one, good, meta=[{"status": "FAILED", "object": "does not exist"}])[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.data(one, good, meta=[{"status": "SUCCESS", "object": {**self.META, "productId": "1"}}])[0], _http.EXIT_UPSTREAM)

    def test_too_many_series_are_not_asked_for(self) -> None:
        big = {**self.META, "dimension": [{"dimensionPositionId": 1, "dimensionNameEn": "Kind", "member": [{"memberId": n, "memberNameEn": str(n)} for n in range(1, 102)]}]}
        self.assertEqual(self.data([], [], meta=[{"status": "SUCCESS", "object": big}])[0], _http.EXIT_USAGE)
        self.assertEqual(len(self.asked), 1)

    def test_periods(self) -> None:
        for day, freq, period in (("2026-07-01", 9, "2026-Q3"), ("2026-07-01", 6, "2026-07"), ("2026-07-01", 11, "2026-H2"), ("2025-01-01", 12, "2025"), ("2026-07-01", 21, "2026-07-01"), ("2025-04-01", 12, "2025-04-01"),
                                  ("2026-08-01", 9, "2026-08-01")):
            self.assertEqual(stats_tables._canada_period({"refPer": day, "frequencyCode": freq}), period)


class GoalsTest(Case):
    AREAS = [{"geoAreaCode": "724", "geoAreaName": "Spain"}, {"geoAreaCode": "250", "geoAreaName": "France"}]

    def seen(self, year: object, area: str = "724", value: str = "1", sex: str = "BOTHSEX", series: str = "SI_A") -> dict:
        return {"series": series, "seriesDescription": "Apples", "geoAreaCode": area, "geoAreaName": "x", "timePeriodStart": year, "value": value, "source": "Survey", "footnotes": ["a"], "attributes": {"Nature": "E"},
                "dimensions": {"Sex": sex}}

    def data(self, found: list[dict], *argv: str, **more: object):
        answer = {"totalElements": len(found), "totalPages": 1, "data": found, "attributes": [{"id": "Nature", "codes": [{"code": "E", "description": "Estimated data"}]}], **more}
        return self.run_stats({"GeoArea/List": self.AREAS, "Series/Data": answer}, "sdg", "data", "si_a", "--out", self.out, *(argv or ("--area", "Spain")))

    def test_years_without_a_survey(self) -> None:
        code, (r,), err = self.data([self.seen(2020.0), self.seen(2023.0)], "--area", "spain", "--since", "2020", "--until", "2023")
        self.assertEqual((code, r["complete"], r["nature_of_the_figures"]), (0, True, {"E": "Estimated data"}), err)
        self.assertIn("nothing between 2020 and 2023", r["years_without_a_figure"][0])

    def test_what_is_missing_is_said(self) -> None:
        _, (r,), err = self.data([self.seen(2023.0), self.seen(2023.0, sex="MALE")], "--area", "Spain,France", "--until", "2024")
        self.assertEqual((r["complete"], r["several_values_in"]), (False, ["Sex"]))
        for words in ("no figure for area 250", "end before 2024"):
            self.assertIn(words, err)

    def test_wrong_answers(self) -> None:
        for found, more, code in (([self.seen(2023.0, "250")], {}, 4), ([self.seen(2023.0, series="SI_B")], {}, 4), ([self.seen(2023.0)], {"totalElements": 2}, 4), ([self.seen(2023.5)], {}, 4), ([self.seen(None)], {}, 4),
                                  ([], {}, 3), ([self.seen(2023.0)], {"data": None}, 4)):
            got, records, _ = self.data(found, **more)
            self.assertEqual((got, records), (code, []), (found, more))
        self.assertEqual(self.data([self.seen(2023.0)], "--area", "Spain", "--since", "2024")[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.data([], "--area", "Atlantis")[0], _http.EXIT_USAGE)

    def test_search_by_indicator(self) -> None:
        rows = [{"code": "SI_A", "description": "Apples", "indicator": ["16.1.1"]}, {"code": "SI_B", "description": "Pears", "indicator": ["1.1.1"]}]
        self.assertEqual([r["series"] for r in self.run_stats({"Series/List": rows}, "sdg", "search", "16.1.1")[1]], ["SI_A"])


if __name__ == "__main__":
    unittest.main()
