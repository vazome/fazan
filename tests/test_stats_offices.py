"""National offices that run PxWeb in `fazan stats`. No network: the tables are invented, in the form the offices use."""
from __future__ import annotations

import copy
import unittest

from fazan import _http, stats_cube, stats_pxweb
from tests.test_stats_sources import Case

# Region and Month of an invented table; Unit is one that the office adds up when a question leaves it out.
DIMS = {"Region": {"00": "Whole country", "0114": "Upplands-By"}, "Unit": {"n": "number", "p": "per cent"}, "Tid": {"2025M11": "2025M11", "2025M12": "2025M12", "2026M01": "2026M01"}}


def metadata_1(dims: dict[str, dict[str, str]], time: str | None = "Tid") -> dict:
    return {"title": "Apples", "variables": [{"code": d, "text": d.lower(), "values": list(c), "valueTexts": list(c.values()), **({"time": True} if d == time else {})} for d, c in dims.items()]}


def table(dims: dict[str, dict[str, str]], value: object = None, **more: object) -> dict:
    size = [len(c) for c in dims.values()]
    total = 1
    for n in size:
        total *= n
    return {"class": "dataset", "version": "2.0", "label": "Apples", "id": list(dims), "size": size, "value": list(range(1, total + 1)) if value is None else value,
            "dimension": {d: {"label": d.lower(), "category": {"index": {k: n for n, k in enumerate(c)}, "label": c}} for d, c in dims.items()}, **more}


def part(**codes: str) -> dict[str, dict[str, str]]:
    """The dimensions with only some of their codes."""
    return {d: {k: v for k, v in c.items() if k in codes[d].split(",")} if d in codes else c for d, c in DIMS.items()}


class PxWebTest(Case):
    def ask(self, answer: object, *argv: str, meta: object = None, office: str = "statee", name: str = "stat/T1.px", command: str = "data"):
        # The question for the figures is a POST to the address that also gives the description.
        real = self.run_stats
        first = [metadata_1(DIMS) if meta is None else meta]

        class Answers(dict):
            def items(inner):  # noqa: N805
                return [("/T1", first.pop(0) if first else answer)]
        return real(Answers(), office, command, name, *(("--out", self.out) if command == "data" else ()), *argv)

    def test_good_answer(self) -> None:
        code, (r,), err = self.ask(table(part(Region="00", Unit="n")), "--filter", "region=00", "--filter", "Unit=number")
        self.assertEqual((code, r["complete"], r["rows"], r["first_period"], r["last_period"]), (0, True, 3, "2025-11", "2026-01"), err)
        self.assertIn("00,Whole country,n,number,2026M01,2026M01,2026-01,3,", self.saved(r))
        self.assertNotIn("several_values_in", r)

    def test_every_dimension_is_asked_for(self) -> None:
        self.ask(table(part(Tid="2026M01")), "--since", "2026")
        body = self.asked[-1][1]["json_body"]
        self.assertEqual(body["query"], [{"code": "Region", "selection": {"filter": "all", "values": ["*"]}}, {"code": "Unit", "selection": {"filter": "all", "values": ["*"]}},
                                         {"code": "Tid", "selection": {"filter": "item", "values": ["2026M01"]}}])

    def test_several_values_are_said(self) -> None:
        _, (r,), err = self.ask(table(part(Region="00")), "--filter", "Region=00")
        self.assertEqual(r["several_values_in"], ["Unit"])
        self.assertIn("several values of Unit", err)

    def test_whole_periods_only(self) -> None:
        self.assertEqual(self.ask(table(DIMS), "--since", "2030")[0], _http.EXIT_NOT_FOUND)
        _, (r,), _ = self.ask(table(part(Tid="2025M11,2025M12")), "--until", "2025")
        self.assertEqual(r["last_period"], "2025-12")

    def test_answers_that_are_not_the_table_asked_for(self) -> None:
        asked = part(Region="00", Unit="n")
        good = table(asked)
        other = table({**asked, "Region": {"0114": "Upplands-By"}})
        more = table({**asked, "Region": DIMS["Region"]})
        fewer = table({**asked, "Tid": {"2025M11": "2025M11"}})
        added_up = table({d: c for d, c in asked.items() if d != "Unit"})
        cut = {**good, "value": [1, 2]}
        size = {**good, "size": [1, 1, 4]}
        foreign = table({**asked, "Sex": {"m": "men", "w": "women"}})
        for body in (other, more, fewer, added_up, cut, size, foreign, {"error": "busy"}, [], {**good, "value": {"7": 1}}, {**good, "value": {"x": 1}}):
            code, records, _ = self.ask(body, "--filter", "Region=00", "--filter", "Unit=n")
            self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []), body)

    def test_values_that_are_missing_are_said(self) -> None:
        answer = table(part(Region="00", Unit="n"), [1, None, 3], status={"1": ".."})
        code, (r,), err = self.ask(answer, "--filter", "Region=00", "--filter", "Unit=n")
        self.assertEqual((code, r["complete"]), (0, False))
        self.assertIn("1 of 3 rows have no value", err)
        self.assertIn("2025-12,,..", self.saved(r))
        self.assertEqual(self.ask({**answer, "value": [None] * 3}, "--filter", "Region=00", "--filter", "Unit=n")[0], _http.EXIT_NOT_FOUND)

    def test_sparse_values_and_a_fixed_dimension(self) -> None:
        answer = table({"Contents": {"x": "Apples"}, **part(Region="00", Unit="n")}, {"0": 1, "1": 2, "2": 3})
        self.assertEqual(self.ask(answer, "--filter", "Region=00", "--filter", "Unit=n")[1][0]["rows"], 3)

    def test_order_of_the_answer_does_not_matter(self) -> None:
        turned = {k: part(Region="00")[k] for k in ("Tid", "Unit", "Region")}
        _, (r,), _ = self.ask(table(turned), "--filter", "Region=00")
        self.assertIn("2025M11,2025M11,p,per cent,00,Whole country,2025-11,2,", self.saved(r))

    def test_wrong_filters_are_not_sent(self) -> None:
        for f, words in (("Area=00", "It has Region (region)"), ("Region=Upplands", "0114 (Upplands-By)"), ("Region", "DIM=VAL"), ("Tid=2025M11", "--since"), ("Region=,", "names nothing")):
            code, _, err = self.ask({}, "--filter", f)
            self.assertEqual(code, _http.EXIT_USAGE, f)
            self.assertIn(words, err)
            self.assertEqual(len(self.asked), 1)
            self.asked.clear()

    def test_too_many_figures_are_not_asked_for(self) -> None:
        big = {**DIMS, "Region": {str(n): str(n) for n in range(60_000)}}
        code, _, err = self.ask({}, meta=metadata_1(big))
        self.assertEqual((code, len(self.asked)), (_http.EXIT_USAGE, 1))
        self.assertIn("360000 figures", err)
        self.assertIn("Region has 60000 values", err)

    def test_periods(self) -> None:
        for text, period in (("2026", "2026"), ("2026M03", "2026-03"), ("2026K1", "2026-Q1"), ("2026 Q4", "2026-Q4"), ("2026H2", "2026-H2"), ("2026U07", "2026-W07"), ("2026-11", "2026-11"),
                             ("2026M02D09", "2026-02-09"), ("2025-2026", None), ("2026M13", None), ("0114", None), ("1st quarter", None), ("", None)):
            self.assertEqual(stats_cube.period_of(text), period, text)

    def test_periods_from_the_names(self) -> None:
        dims = {"Jahr": {"0": "2024", "1": "2025"}, "Sex": {"0": "total", "1": "men"}}
        _, (r,), _ = self.ask(table({"Jahr": {"1": "2025"}, "Sex": {"0": "total"}}), "--since", "2025", "--filter", "Sex=total", meta=metadata_1(dims, None))
        self.assertEqual((r["first_period"], r["rows"]), ("2025", 1))

    def test_a_table_whose_periods_cannot_be_told(self) -> None:
        for dims in ({"Years": {"a": "2001-2005", "b": "2006-2010"}, "Sex": {"0": "total"}}, {"Born": {"2000": "2000"}, "Died": {"2020": "2020"}}):
            code, _, err = self.ask({}, meta=metadata_1(dims, None))
            self.assertEqual(code, _http.EXIT_UPSTREAM)
            self.assertIn("cannot tell the periods", err)

    def test_table_that_is_not_there(self) -> None:
        self.assertEqual(self.ask({}, meta=(400, "Bad Request"))[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.ask((403, "too many"))[0], _http.EXIT_UPSTREAM)
        self.assertEqual(self.ask({}, meta={"title": "x", "variables": [{"code": "a", "values": ["1"], "valueTexts": []}]})[0], _http.EXIT_UPSTREAM)
        self.asked.clear()
        for name in ("T1", "other/T1.px", "stat/../T1.px", "stat/T1.px?x=1", "stat//T1.px"):
            self.assertEqual(self.ask({}, name=name)[0], _http.EXIT_USAGE, name)
        for name, office in (("../T1", "scb"), ("px-x-1/../T1", "bfs")):
            self.assertEqual(self.ask({}, name=name, office=office)[0], _http.EXIT_USAGE, name)
        self.assertEqual(self.asked, [])

    def test_version_2(self) -> None:
        meta = {**table(DIMS), "role": {"time": ["Tid"]}, "updated": "2026-02-01T"}
        answer = copy.deepcopy(table(part(Region="00", Unit="n")))
        answer["dimension"]["Unit"]["category"]["unit"] = {"n": {"base": "pieces"}}
        _, (r,), _ = self.ask({**answer, "note": ["Break <b>in</b> 2021"]}, "--filter", "Region=00", "--filter", "Unit=n", meta=meta, office="scb", name="t1")
        self.assertEqual((r["dataset"], r["complete"], r["publisher_notes"]), ("scb:T1", True, ["Break in 2021"]))
        self.assertIn(",3,,pieces", self.saved(r))
        self.assertIn({"variableCode": "Tid", "valueCodes": ["*"]}, self.asked[-1][1]["json_body"]["selection"])

    def test_dims(self) -> None:
        self.assertEqual([r["dim"] for r in self.ask({}, command="dims")[1]], ["Region", "Unit", "Tid"])
        self.assertEqual(self.ask({}, "--dim", "region", "--grep", "upplands", command="dims")[1], [{"code": "0114", "name": "Upplands-By"}])

    def test_search(self) -> None:
        hits = [{"id": "B.px", "path": "/a", "title": "Pears", "score": 1, "published": "2026-01-02T"}, {"id": "A.px", "path": "/a", "title": "Apples", "score": 2},
                {"id": "A.px", "path": "/b", "title": "Apples", "score": 2}]
        _, found, _ = self.run_stats({"stat?": hits}, "statee", "search", "red", "apples&x")
        self.assertEqual([r["table"] for r in found], ["stat/A.px", "stat/B.px"])
        self.assertEqual(self.asked[-1][1]["params"]["query"], "red AND apples AND x")
        self.assertEqual(self.run_stats({"stat?": []}, "statee", "search", "x")[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.run_stats({"stat?": {"error": 1}}, "statee", "search", "x")[0], _http.EXIT_UPSTREAM)
        _, found, _ = self.run_stats({"/tables?": {"tables": [{"id": "TAB1", "label": "Apples", "firstPeriod": "2000", "lastPeriod": "2026"}]}}, "scb", "search", "apples")
        self.assertEqual((found[0]["table"], found[0]["end"]), ("TAB1", "2026"))

    def test_offices(self) -> None:
        self.assertEqual(len({o.name for o in stats_pxweb.OFFICES}), len(stats_pxweb.OFFICES))
        for o in stats_pxweb.OFFICES:
            self.assertTrue(stats_pxweb._address(o, o.example).startswith(o.base), o.name)
            self.assertIn("https://", o.credit)


if __name__ == "__main__":
    unittest.main()
