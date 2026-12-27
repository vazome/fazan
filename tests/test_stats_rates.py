"""Rates of a day from the Banco de España, the Bundesbank and the Federal Reserve in `fazan stats`. No network: the figures are invented."""
from __future__ import annotations

from datetime import date, timedelta
import unittest

from fazan import _http, stats_rates
from tests.test_stats_sources import Case

SPANISH = {n: m for m, n in stats_rates.MONTHS.items()}


def bde(series: dict[str, dict[str, str]], first: tuple[int, int] = (2025, 1), count: int = 23) -> bytes:
    """Table 19.1 with these columns; a series names only the months in which its value begins."""
    codes = list(series)
    lines = [["CÓDIGO DE LA SERIE", *codes], ["NÚMERO", *codes], ["ALIAS", *codes], ["DESCRIPCIÓN", *codes], ["UNIDADES", *codes], ["FRECUENCIA", *["MENSUAL"] * len(codes)]]
    now = dict.fromkeys(codes, "_")
    for n in range(count):
        year, month = divmod(first[0] * 12 + first[1] - 1 + n, 12)
        for c in codes:
            now[c] = series[c].get(f"{year}-{month + 1:02d}", "_" if c.startswith("D_1TFECHA") else now[c])
        lines.append([f"{SPANISH[month + 1]} {year}", *now.values()])
    lines += [["FUENTE", *[""] * len(codes)], ["NOTAS", *["a, b"] * len(codes)]]
    return "\n".join(",".join(f'"{x}"' for x in line) for line in lines).encode("latin-1")


class LegalInterestTest(Case):
    TABLE = {"D_1T9L0001": {"2025-01": "5.000", "2026-01": "6.000"}, "D_1T9L0009": {"2025-01": "9.000", "2025-07": "10.000", "2026-04": "11.000"}}

    def rate(self, day: str, rate: str = "legal", body: object = None):
        return self.run_stats({"be1901": bde(self.TABLE) if body is None else body}, "bde", "rate", "--on", day, "--rate", rate, "--out", self.out)

    def test_days(self) -> None:
        for day, rate, began, change in (("2025-12-31", 5, "2025-01 or earlier", "2026-01"), ("2026-01-01", 6, "2026-01-01", None), ("2026-11-30", 6, "2026-01-01", None)):
            code, (r,), err = self.rate(day)
            self.assertEqual((code, r["rate"], r["in_force_since"], r["next_change"], r["series_read"]), (0, rate, began, change, "D_1T9L0001"), err)

    def test_month_that_is_not_there_yet_is_not_filled_in(self) -> None:
        for day in ("2026-12-01", "2026-12-28", "2024-12-31"):
            code, records, _ = self.rate(day)
            self.assertEqual((code, records), (_http.EXIT_NOT_FOUND, []), day)
        self.assertIn("ends in 2026-11 with 6.000 %", self.rate("2026-12-01")[2])
        self.assertIn("still to come", self.rate("2026-12-28")[2])

    def test_change_on_an_unusual_day_cannot_be_told(self) -> None:
        for day, code in (("2026-02-28", 0), ("2026-03-10", 3), ("2026-04-10", 3), ("2026-05-01", 0), ("2025-06-30", 0), ("2025-07-01", 0)):
            self.assertEqual(self.rate(day, "comercial")[0], code, day)
        self.assertIn("from 10.000 % to 11.000 % around 2026-04", self.rate("2026-03-10", "comercial")[2])
        self.assertEqual(self.rate("2026-05-01", "comercial")[1][0]["in_force_since"], "2026-04")

    def test_tables_that_cannot_be_trusted(self) -> None:
        good = bde(self.TABLE)
        hole = b"\n".join(x for x in good.split(b"\n") if not x.startswith(b'"MAR 2026"'))
        for body in (b"<html>error</html>", b"", hole, good.replace(b'"MAR 2026","6.000","10.000"', b'"MAR 2026","6.000"'), good.replace(b"MAR 2026", b"MAX 2026"),
                     good.replace(b"D_1T9L0001", b"D_1OTHER"), good.replace(b'"OCT 2026","6.000"', b'"OCT 2026","n.a."')):
            code, records, _ = self.rate("2026-10-10", body=body)
            self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []), body[-200:])

    def test_column_that_stands_there_twice(self) -> None:
        def twice(second: str) -> bytes:
            return bde({**self.TABLE, "X": {"2025-01": second}}).replace(b'"X"', b'"D_1T9L0009"')
        self.assertEqual(self.rate("2026-10-10", body=twice("3.000"))[0], _http.EXIT_UPSTREAM)
        same = bde(self.TABLE).decode("latin-1").splitlines()
        same = "\n".join(f'{x},{x.split(",")[1]}' if not x.startswith('"NOTAS"') else x for x in same)
        self.assertEqual(self.rate("2026-10-10", body=same)[1][0]["rate"], 6)


class LoanRateTest(Case):
    TABLE = {"D_1NBAF472": {f"2026-{m:02d}": f"{m}.000" for m in range(1, 12)},
             "D_1TFECHABOE": {"2026-08": "2026-Sep-02", "2026-09": "2026-Oct-02", "2026-10": "2026-Nov-04", "2026-11": "2026-Dic-02"}}

    def rate(self, day: str, table: dict | None = None):
        return self.run_stats({"be1901": bde(table or self.TABLE)}, "bde", "rate", "--on", day, "--rate", "euribor", "--out", self.out)

    def test_last_figure_that_the_boe_had_printed(self) -> None:
        for day, rate, month in (("2026-12-01", 10, "2026-10"), ("2026-12-02", 11, "2026-11"), ("2026-09-02", 8, "2026-08")):
            code, (r,), err = self.rate(day)
            self.assertEqual((code, r["rate"], r["month_of_the_figure"]), (0, rate, month), day)
            self.assertIn("read its review clause", err)

    def test_what_is_missing_is_not_filled_in(self) -> None:
        self.assertEqual(self.rate("2026-09-01")[0], _http.EXIT_NOT_FOUND)
        late = {**self.TABLE, "D_1TFECHABOE": {"2026-08": "2026-Sep-02"}}
        self.assertEqual(self.rate("2026-10-10", late)[0], 0)
        self.assertEqual(self.rate("2026-12-10", late)[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.rate("2026-12-10", {**self.TABLE, "D_1TFECHABOE": {"2026-11": "soon"}})[0], _http.EXIT_UPSTREAM)


class BdeSeriesTest(Case):
    def series(self, points: list[tuple[str, object]], freq: str = "M", **more: object) -> list:
        return [{"serie": "D_1X", "descripcion": "Apples", "codFrecuencia": freq, "simbolo": "%", "fechas": [f"{d}T09:15:00Z" for d, _ in points], "valores": [v for _, v in points], **more}]

    def data(self, answers: dict, *argv: str):
        return self.run_stats(answers, "bde", "data", "d_1x", "--out", self.out, *argv)

    def test_months(self) -> None:
        code, (r,), _ = self.data({"rango=MAX": self.series([("2026-11-01", 3.3), ("2026-10-01", 3.2), ("2026-09-01", 3.1)])}, "--since", "2026-10")
        self.assertEqual((code, r["rows"], r["first_period"], r["complete"]), (0, 2, "2026-10", True))

    def test_days_come_by_year(self) -> None:
        no_max = (412, {"errNum": 412, "errMsgDebug": "El rango MAX no es correcto"})
        answers = {"rango=MAX": no_max, "rango=2025": self.series([("2025-12-31", 2.0)], "D"), "rango=2026": self.series([("2026-01-02", 2.2), ("2026-01-01", None), ("2025-12-31", 2.0)], "D")}
        _, (r,), _ = self.data(answers, "--since", "2025-12-30", "--until", "2026-01-02")
        self.assertEqual((r["rows"], r["complete"]), (2, True))
        for argv in ((), ("--since", "2010")):
            self.assertEqual(self.data(answers, *argv)[0], _http.EXIT_USAGE, argv)

    def test_wrong_answers(self) -> None:
        good = self.series([("2026-11-01", 3.3)])
        for body, code in (((412, {"errMsgDebug": "La serie D_1X no existe"}), 3), ([], 4), (self.series([("2026-11-01", 3.3)], serie="D_1Y"), 4), (self.series([("2026-11-01", 3.3)], valores=[]), 4),
                           (self.series([("2026-11-01", 3.3)], "X"), 4), (self.series([("2026-11-01", None)]), 3)):
            self.assertEqual(self.data({"rango=MAX": body})[0], code, body)
        self.assertEqual(self.data({"rango=MAX": good}, "--since", "2027")[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.run_stats({}, "bde", "data", "D_1X&rango=1", "--out", self.out)[0], _http.EXIT_USAGE)


def base(*months: tuple[str, str], key: str = "BBIN1.M.DE.BBK.BBKBAS2.EUR.ME", unit: str = "% p.a.") -> str:
    return "\ufeffDATAFLOW;TIME_PERIOD;OBS_VALUE;BBK_ID;BBK_UNIT;BBK_UNIT_MULT;BBK_TITLE\n" + "".join(f"BBK:BBIN1(1.0);{m};{v};{key};{unit};0;Basis\n" for m, v in months)


class BaseRateTest(Case):
    LIST = (("2025-12", "1.5"), ("2026-01", "-0.8"), *((f"2026-{m:02d}", "-0.8") for m in range(2, 7)), *((f"2026-{m:02d}", "2.5") for m in range(7, 12)))

    def rate(self, day: str, body: str | None = None):
        return self.run_stats({"BBIN1/": base(*self.LIST) if body is None else body}, "bundesbank", "rate", "--on", day, "--out", self.out)

    def test_days(self) -> None:
        for day, rate, began, change in (("2026-06-30", -0.8, "2026-01-01", "2026-07-01"), ("2026-07-01", 2.5, "2026-07-01", None)):
            code, (r,), _ = self.rate(day)
            self.assertEqual((code, r["rate"], r["in_force_since"], r["next_change"]), (0, rate, began, change))

    def test_not_in_the_series(self) -> None:
        for day in ("2026-12-01", "2025-11-30", "2026-12-28"):
            self.assertEqual(self.rate(day)[0], _http.EXIT_NOT_FOUND, day)

    def test_series_that_cannot_be_trusted(self) -> None:
        for body in (base(*self.LIST, ("2026-11", "9")), base(*self.LIST[:3], ("2026-03", "4"), *self.LIST[4:]), base(*self.LIST, unit="Index"), base(*self.LIST, key="BBIN1.M.DE.BBK.OTHER.EUR.ME"),
                     base(*self.LIST) + "BBK;2026-12\n", "<html>x</html>", "A;B\n1;2\n", base(*self.LIST[:4], *self.LIST[5:])):
            code, records, _ = self.rate("2026-04-10", body)
            self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []), body[-80:])

    def test_any_series(self) -> None:
        run = ("bundesbank", "data", "BBIN1/M.DE.BBK.BBKBAS2.EUR.ME", "--out", self.out)
        self.assertTrue(self.run_stats({"BBIN1/": base(*self.LIST)}, *run, "--since", "2026")[0])  # 2025-12 was not asked for
        self.assertEqual(self.run_stats({"BBIN1/": base(*self.LIST[1:])}, *run, "--since", "2026")[1][0]["rows"], 11)
        self.assertEqual(self.run_stats({"BBIN1/": (404, "{}")}, *run)[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.run_stats({}, "bundesbank", "data", "BBIN1/../x", "--out", self.out)[0], _http.EXIT_USAGE)


def h15(column: str, rows: list[tuple[str, str]], unit: str = "Percent:_Per_Year") -> str:
    return "\n".join(['"Series Description","a","b"', f'"Unit:","Percent","{unit}"', '"Multiplier:","1","1"', f'"Time Period","OTHER","{column}"', *(f"{d},9,{v}" for d, v in rows)])


class FedTest(Case):
    def ask(self, day: str, rate: str, body: object):
        return self.run_stats({"datadownload" if rate != "funds" else "effr": body}, "fed", "rate", "--on", day, "--rate", rate, "--out", self.out)

    def prime(self, day: str, *values: str, start: str = "2026-11-25"):
        first = date.fromisoformat(start)
        return self.ask(day, "prime", h15("RIFSPBLP_N.WW", [((first + timedelta(days=7 * n)).isoformat(), v) for n, v in enumerate(values)]))

    def test_prime(self) -> None:
        for day, rate in (("2026-11-26", 7), ("2026-12-02", 7), ("2026-12-10", 7.25)):
            code, (r,), err = self.prime(day, "7.00", "7.00", "7.00", "7.25")
            self.assertEqual((code, r["rate"]), (0, rate), err)

    def test_week_in_which_prime_changed(self) -> None:
        code, records, err = self.prime("2026-12-02", "7.00", "7.11", "7.25")
        self.assertEqual((code, records), (_http.EXIT_NOT_FOUND, []))
        self.assertIn("the average is 7.11 %, the week before 7.0 %, the week after 7.25 %", err)
        # Two changes in one week whose average falls on a quarter.
        self.assertEqual(self.prime("2026-12-02", "7.00", "7.25", "7.50")[0], _http.EXIT_NOT_FOUND)

    def test_week_that_is_missing(self) -> None:
        self.assertEqual(self.prime("2026-12-03", "7.00", "7.00")[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.prime("2026-12-02", "7.00", "ND", "7.00")[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.prime("2026-12-02", "7.00", "7.00", start="2026-11-24")[0], _http.EXIT_UPSTREAM)

    def test_treasury_yield_of_the_week_before(self) -> None:
        body = h15("RIFLGFCY01_N.WF", [("2026-12-04", "4.10"), ("2026-12-11", "4.20"), ("2026-12-18", "4.30")])
        for day, end in (("2026-12-19", "2026-12-11"), ("2026-12-20", "2026-12-18"), ("2026-12-21", "2026-12-18"), ("2026-12-26", "2026-12-18"), ("2026-12-18", "2026-12-11")):
            self.assertEqual(self.ask(day, "treasury-1y", body)[1][0]["week_ending"], end, day)
        self.assertEqual(self.ask("2026-12-27", "treasury-1y", body)[0], _http.EXIT_NOT_FOUND)

    def test_tables_that_cannot_be_trusted(self) -> None:
        good = [("2026-12-18", "4.30")]
        for body in ("", "<html></html>", h15("OTHER2", good), h15("RIFLGFCY01_N.WF", good, "Percent"), h15("RIFLGFCY01_N.WF", good) + "\n2026-12-25,9", h15("RIFLGFCY01_N.WF", good * 2),
                     h15("RIFLGFCY01_N.WF", [("2026-12-18", "x")])):
            self.assertEqual(self.ask("2026-12-21", "treasury-1y", body)[0], _http.EXIT_UPSTREAM, body)

    def test_funds(self) -> None:
        def body(*days: str, kind: str = "EFFR") -> dict:
            return {"refRates": [{"effectiveDate": d, "type": kind, "percentRate": 4.1, "targetRateFrom": 4.0, "targetRateTo": 4.25} for d in days]}
        self.assertEqual(self.ask("2026-12-18", "funds", body("2026-12-18"))[1][0]["target_of_the_fed"], "4.0 to 4.25")
        code, records, err = self.ask("2026-12-19", "funds", body("2026-12-18", "2026-12-21"))
        self.assertEqual((code, records), (_http.EXIT_NOT_FOUND, []))
        self.assertIn("Friday 2026-12-18: 4.1", err)
        self.assertEqual(self.ask("2026-12-19", "funds", body())[0], _http.EXIT_NOT_FOUND)
        for wrong in ({}, [], body("2026-12-18", kind="SOFR"), {"refRates": [{"type": "EFFR"}]}):
            self.assertEqual(self.ask("2026-12-18", "funds", wrong)[0], _http.EXIT_UPSTREAM, wrong)


if __name__ == "__main__":
    unittest.main()
