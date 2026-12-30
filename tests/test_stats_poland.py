"""Statistics Poland in `fazan stats dbw`. No network: the answers are invented, in the form of the office."""
from __future__ import annotations

from fazan import _http, stats_poland
from tests.test_stats_sources import Case


def listed(rows: list[dict], number: int = 1, last: int = 1) -> dict:
    return {"page-number": number, "page-size": 5000, "page-count": last, "data": rows}


def figure(n: int, place: int, value: float | None, period: int = 257, measure: int = 249, **marks: int) -> dict:
    return {"rownumber": n, "id-zmienna": 900, "id-przekroj": 7, "id-wymiar-1": 4, "id-pozycja-1": place, "id-okres": period, "id-sposob-prezentacji-miara": measure, "id-daty": 2026,
            "id-brak-wartosci": marks.get("none", 253), "id-tajnosci": marks.get("secret", 43), "id-flaga": marks.get("flag", 36), "wartosc": value, "precyzja": 1}


def place(code: int, name: str) -> dict:
    return {"id-przekroj": 7, "id-wymiar": 4, "nazwa-wymiar": "Poland, voivodeships", "id-pozycja": code, "nazwa-pozycja": name}


SECTION = {"id-przekroj": 7, "nazwa-przekroj": "Poland, voivodeships", "nazwa-czestotliwosc": "Month", "szereg-czasowy": "2020 - 2026", "aktualizacja-ostatnia": "2026-12-15", "aktualizacja-kolejna": "2027-01-15"}
NONE = (404, {"message": "no data"})
ANSWERS = {
    "variable-section-periods": listed([{"id-zmienna": 900, "nazwa-zmienna": "Price of a loaf", "id-przekroj": 7, "nazwa-przekroj": "Poland, voivodeships", "id-okres": 257}], 0, 0),
    "variable-meta": {"id-zmienna": 900, "nazwa": "Price of a loaf", "przekroje": [SECTION]},
    "variable-section-position": [place(1, "POLAND"), place(2, "OPOLSKIE")],
    "way-of-presentation": listed([{"id-sposob-prezentacji-miara": 249, "nazwa": "price [zl]", "nazwa-sposob-prezentacji": "cena", "nazwa-jednostki": "zloty"}, {"id-sposob-prezentacji-miara": 5, "nazwa": "other", "nazwa-jednostki": "x"}]),
    "no-value-dictionary": listed([{"id-brak-wartosci": 38, "nazwa": "data not available"}, {"id-brak-wartosci": 253, "nazwa": "Not applicable"}]),
    "confidentionality": listed([{"id-tajnosci": 43, "nazwa": "Uncovered data"}, {"id-tajnosci": 601, "nazwa": "Confidential data"}]),
    "flag-dictionary": listed([{"id-flaga": 31, "nazwa": "Preliminary data"}, {"id-flaga": 36, "nazwa": "Not applicable"}]),
    "id-okres=256": listed([figure(1, 1, 5.1, 256), figure(2, 2, 4.9, 256)], 0, 0),
    "id-okres=257": listed([figure(1, 1, 5.25), figure(2, 2, 4.95, flag=31)], 0, 0),
    "id-okres=258": NONE,
}


class PolandTest(Case):
    def data(self, *more: str, since: str = "2026-10", **answers: object) -> tuple[int, list[dict], str]:
        return self.run_stats({**ANSWERS, **{k.replace("okres_", "id-okres="): v for k, v in answers.items()}}, "dbw", "data", "900/7", "--since", since, "--out", self.out, *more)

    def test_figures_with_unit_and_mark(self) -> None:
        code, (record,), err = self.data()
        self.assertEqual((code, record["rows"], record["complete"], record["units"]), (0, 4, True, ["zloty"]), err)
        self.assertEqual(record["provisional_periods"], ["2026-11"])
        self.assertEqual(record["periods_without_figures"], ["2026-12"])
        self.assertIn("5.25", self.saved(record))
        self.assertIn("4.95,Preliminary data", self.saved(record))
        self.assertIn("CC BY 4.0", record["credit"])
        self.assertTrue(all(kw["quota"] == stats_poland.QUOTA for _, kw in self.asked))

    def test_one_region(self) -> None:
        code, (record,), _ = self.data("--filter", "Poland, voivodeships=OPOLSKIE")
        self.assertEqual((code, record["rows"]), (0, 2))
        self.assertNotIn("POLAND,", self.saved(record).split("\n", 1)[1])

    def test_a_region_without_figures_is_not_replaced_by_the_country(self) -> None:
        only = {f"okres_{n}": listed([figure(1, 1, 5.0, n)], 0, 0) for n in (256, 257)}
        code, records, err = self.data("--filter", "Poland, voivodeships=OPOLSKIE", **only)
        self.assertEqual((code, records), (_http.EXIT_NOT_FOUND, []), err)

    def test_figures_that_are_held_back_have_no_value(self) -> None:
        for mark in ({"none": 38}, {"secret": 601}):
            code, (record,), _ = self.data(since="2026-11", okres_257=listed([figure(1, 1, 5.25), figure(2, 2, 0.0, **mark)], 0, 0))
            self.assertEqual((code, record["complete"]), (0, False))
            self.assertIn("1 of 2 rows have no value", " ".join(record["notes"]))
            self.assertNotIn(",0.0,", self.saved(record))

    def test_cut_or_foreign_answers_end_the_run(self) -> None:
        wrong = {"a row is missing": [figure(1, 1, 5.0), figure(3, 2, 5.0)], "another month": [figure(1, 1, 5.0, 256)], "a place that is not in the list": [figure(1, 99, 5.0)],
                 "an unknown mark": [figure(1, 1, 5.0, flag=999)], "an unknown measure": [figure(1, 1, 5.0, measure=999)]}
        for what, rows in wrong.items():
            code, records, _ = self.data(since="2026-11", okres_257=listed(rows, 0, 0))
            self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []), what)
        code, _, err = self.data(since="2026-11", okres_257=listed([figure(1, 1, 5.0)], 0, 1))
        self.assertEqual(code, _http.EXIT_UPSTREAM)
        self.assertIn("the answer is cut", err)

    def test_no_figures_at_all(self) -> None:
        self.assertEqual(self.data(since="2026-12")[0], _http.EXIT_NOT_FOUND)

    def test_too_many_periods_are_not_asked_for(self) -> None:
        code, _, err = self.data(since="2020-01")
        self.assertEqual(code, _http.EXIT_USAGE)
        self.assertIn("84 periods", err)
        self.assertFalse([u for u, _ in self.asked if "variable-data-section" in u])

    def test_two_kinds_of_period_must_be_told_apart(self) -> None:
        both = {**ANSWERS, "variable-meta": {"id-zmienna": 900, "nazwa": "x", "przekroje": [SECTION, {**SECTION, "nazwa-czestotliwosc": "Quarter"}]}}
        code, _, err = self.run_stats(both, "dbw", "data", "900/7", "--since", "2026")
        self.assertEqual(code, _http.EXIT_USAGE)
        self.assertIn("--freq", err)

    def test_search_and_dims(self) -> None:
        code, records, _ = self.run_stats(ANSWERS, "dbw", "search", "loaf")
        self.assertEqual((code, records[0]["table"], records[0]["periods"]), (0, "900/7", ["month"]))
        code, records, _ = self.run_stats(ANSWERS, "dbw", "dims", "900/7")
        self.assertEqual(code, 0)
        self.assertIn("price [zl]", str(records))
        self.assertNotIn("other", str(records))  # a measure that this table does not have
