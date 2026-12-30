"""Mexico's official gazette in `fazan stats dof`. No network: the answers are invented, in the form of the gazette."""
from __future__ import annotations

from fazan import _http
from tests.test_stats_sources import Case

NOTHING = (404, {"messageCode": 404, "response": "NOT_FOUND"})


def listed(number: int, *figures: tuple[str, str], total: int | None = None) -> dict:
    return {"messageCode": 200, "response": "OK", "TotalIndicadores": len(figures) if total is None else total,
            "ListaIndicadores": [{"codIndicador": n, "codTipoIndicador": number, "fecha": day, "valor": text} for n, (day, text) in enumerate(figures)]}


class MexicoTest(Case):
    def dof(self, sent: object, *argv: str) -> tuple[int, list[dict], str]:
        return self.run_stats({"/indicadores/": sent}, "dof", *argv, "--out", self.out)

    def test_a_debt_is_paid_at_the_rate_printed_the_working_day_before(self) -> None:
        sent = listed(158, ("17-12-2026", "19.1000"), ("18-12-2026", "19.2000"), ("21-12-2026", "19.3000"))
        code, (record,), err = self.dof(sent, "rate", "--on", "2026-12-21")
        self.assertEqual((code, record["rate"], record["read_from_day"]), (0, 19.2, "2026-12-18"), err)
        self.assertNotIn("warning", record)
        record = self.dof(sent, "rate", "--on", "2026-12-21", "--rate", "dolar")[1][0]
        self.assertEqual(record["rate"], 19.3)
        self.assertIn("--rate pago", record["note"])

    def test_a_working_day_without_a_rate_in_between_is_said(self) -> None:
        code, (record,), err = self.dof(listed(158, ("17-12-2026", "19.1000")), "rate", "--on", "2026-12-21")
        self.assertEqual((code, record["read_from_day"]), (0, "2026-12-17"))
        self.assertIn("Friday 2026-12-18", record["warning"])
        self.assertIn("WARNING", err)

    def test_a_day_without_a_figure_names_the_days_around_it(self) -> None:
        code, records, err = self.dof(listed(158, ("18-12-2026", "19.2000"), ("21-12-2026", "19.3000")), "rate", "--on", "2026-12-20", "--rate", "dolar")
        self.assertEqual((code, records), (_http.EXIT_NOT_FOUND, []))
        self.assertIn("19.2000", err)
        self.assertIn("19.3000", err)

    def test_two_figures_for_a_day_or_a_slip_of_the_pen_end_the_run(self) -> None:
        for number, which, texts in ((159, "udi", ("9.1", "9.2")), (159, "udi", ("7.5%",)), (165, "tiie28", ("7. 8425%",)), (165, "tiie28", ("6.5",)), (158, "dolar", ("",))):
            code, records, err = self.dof(listed(number, *(("21-12-2026", t) for t in texts)), "rate", "--on", "2026-12-21", "--rate", which)
            self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []), texts)
            self.assertIn("cannot be told", err)
        same = listed(159, ("21-12-2026", "9.1"), ("21-12-2026", "9.100"))
        self.assertEqual(self.dof(same, "rate", "--on", "2026-12-21", "--rate", "udi")[1][0]["rate"], 9.1)

    def test_udis_are_known_ahead_and_other_rates_are_not(self) -> None:
        self.assertEqual(self.dof(listed(159, ("05-01-2027", "9.3")), "rate", "--on", "2027-01-05", "--rate", "udi")[1][0]["rate"], 9.3)
        self.assertEqual(self.dof({}, "rate", "--on", "2027-01-05", "--rate", "dolar")[0], _http.EXIT_NOT_FOUND)

    def test_cut_or_foreign_answers_end_the_run(self) -> None:
        for sent in (listed(159, ("21-12-2026", "9.1"), total=2), listed(158, ("21-12-2026", "9.1")), listed(159, ("21-12-2020", "9.1")), {"messageCode": 500}, (404, {"error": "x"})):
            code, records, _ = self.dof(sent, "rate", "--on", "2026-12-21", "--rate", "udi")
            self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []), sent)

    def test_old_pesos(self) -> None:
        for command in (("rate", "--on", "1992-12-31", "--rate", "dolar"), ("data", "dolar", "--since", "1992-12-31", "--until", "1992-12-31")):
            record = self.dof(listed(158, ("31-12-1992", "3.1000")), *command)[1][0]
            self.assertIn("1,000 old ones", record["warning"])

    def test_stretch_of_days(self) -> None:
        code, (record,), _ = self.dof(listed(165, ("17-12-2026", "6.60%"), ("18-12-2026", "6. 61%")), "data", "tiie28", "--since", "2026-12-17", "--until", "2026-12-18")
        self.assertEqual((code, record["rows"], record["complete"]), (0, 2, False))
        self.assertIn("6. 61%", self.saved(record))
        self.assertEqual(self.dof(NOTHING, "data", "udi", "--since", "1990", "--until", "1991")[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.dof({}, "data", "udi")[0], _http.EXIT_USAGE)
