"""The central bank of Türkiye in `fazan stats tcmb`. No network: the answers are invented, in the form of the Bank."""
from __future__ import annotations

from fazan import _http
from tests.test_stats_sources import Case


def table(*lines: str, head: str = "Date|Discount<br />\nRate (%)|Advance<br />\nRate (%)") -> str:
    return "<html><body><table><tr><td>Menu</td></tr></table><table>" + "".join("<tr>" + "".join(f"<td><strong>{c}</strong></td>" for c in line.split("|")) + "</tr>" for line in (head, *lines)) + "</table></body></html>"


def bulletin(day: str, *currencies: str) -> str:
    return f'<?xml version="1.0" encoding="UTF-8"?><Tarih_Date Tarih="{day}" Date="x">{"".join(currencies)}</Tarih_Date>'


def currency(code: str, buying: str, selling: str, unit: str = "1") -> str:
    return (f'<Currency CurrencyCode="{code}"><Unit>{unit}</Unit><CurrencyName>{code}</CurrencyName><ForexBuying>{buying}</ForexBuying><ForexSelling>{selling}</ForexSelling>'
            "<BanknoteBuying></BanknoteBuying><BanknoteSelling></BanknoteSelling></Currency>")


RATES = table("01.03.2024|40|41,50", "05.07.2025|30.25|31.25", "10.12.2026|20|21")
GONE = (404, "")


class RateTest(Case):
    def rate(self, page: str, *argv: str) -> tuple[int, list[dict], str]:
        return self.run_stats({"Monetary+Policy": page}, "tcmb", "rate", "--out", self.out, *argv)

    def test_rate_of_a_day_with_the_days_around_it(self) -> None:
        code, (record,), err = self.rate(RATES, "--on", "2025-12-31")
        self.assertEqual((code, record["rate"], record["in_force_since"], record["next_change"], record["rate_after"]), (0, 30.25, "2025-07-05", "2026-12-10", 20.0), err)
        self.assertIn("3095", record["note"])
        self.assertEqual(self.rate(RATES, "--on", "2024-03-01", "--rate", "advance")[1][0]["rate"], 41.5)

    def test_the_day_of_the_change_counts(self) -> None:
        self.assertEqual([self.rate(RATES, "--on", d)[1][0]["rate"] for d in ("2026-12-09", "2026-12-10")], [30.25, 20.0])

    def test_the_repo_rate_is_the_lending_column(self) -> None:
        record = self.rate(table("05.01.2026|-|37.50", head="DATE|Borrowing|Lending"), "--on", "2026-02-01", "--rate", "repo")[1][0]
        self.assertEqual(record["rate"], 37.5)
        self.assertNotIn("note", record)

    def test_days_outside_the_list(self) -> None:
        self.assertEqual(self.rate(RATES, "--on", "2020-01-01")[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.rate(RATES, "--on", "2027-01-01")[0], _http.EXIT_NOT_FOUND)

    def test_a_table_that_cannot_be_trusted_ends_the_run(self) -> None:
        for page in (table("10.12.2026|20|21", "05.07.2025|30|31"), table("05.07.2025|30|31", "soon|20|21"), table("05.07.2025|30"), table(), table("05.07.2025|30|31", head="Date|Other|Advance Rate (%)"), "<p>Maintenance</p>"):
            code, records, _ = self.rate(page, "--on", "2026-01-01")
            self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []), page)


class FxTest(Case):
    def fx(self, answers: dict[str, object], *argv: str) -> tuple[int, list[dict], str]:
        return self.run_stats(answers, "tcmb", "fx", *argv, "--out", self.out)

    def test_four_rates_and_the_number_of_units(self) -> None:
        code, (record,), err = self.fx({"202612/23122026.xml": bulletin("23.12.2026", currency("USD", "50.1", "50.2"), currency("JPY", "32.5", "32.7", "100"))}, "jpy", "--on", "2026-12-23")
        self.assertEqual((code, record["buying"], record["selling"], record["banknote_buying"], record["for_units"]), (0, 32.5, 32.7, None, 100), err)
        self.assertEqual(record["unit"], "Turkish lira for 100 JPY")

    def test_a_weekend_names_the_day_before_and_gives_no_rate(self) -> None:
        code, records, err = self.fx({"26122026": GONE, "25122026.xml": bulletin("25.12.2026", currency("USD", "50.1", "50.2"))}, "USD", "--on", "2026-12-26")
        self.assertEqual((code, records), (_http.EXIT_NOT_FOUND, []))
        self.assertIn("Friday 2026-12-25", err)
        self.assertIn("50.1", err)

    def test_old_lira(self) -> None:
        for day, name, warned in (("2004-12-31", "31.12.2004", True), ("2005-01-03", "03.01.2005", False)):
            code, (record,), _ = self.fx({name.replace(".", "") + ".xml": bulletin(name, currency("USD", "1340000", "1350000"))}, "USD", "--on", day)
            self.assertEqual((code, "warning" in record, "old" in record["unit"]), (0, warned, warned))

    def test_the_list_of_another_day_or_a_doubled_currency_ends_the_run(self) -> None:
        usd = currency("USD", "50.1", "50.2")
        for body in (bulletin("22.12.2026", usd), bulletin("23.12.2026", usd, usd), bulletin("23.12.2026"), bulletin("23.12.2026", currency("USD", "0", "50")), bulletin("23.12.2026", currency("USD", "50", "51", "")), "<html>"):
            code, records, _ = self.fx({"23122026.xml": body}, "USD", "--on", "2026-12-23")
            self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []), body)

    def test_unknown_currency_and_days(self) -> None:
        answers: dict[str, object] = {"23122026.xml": bulletin("23.12.2026", currency("USD", "50.1", "50.2"))}
        self.assertEqual(self.fx(answers, "XYZ", "--on", "2026-12-23")[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.fx({}, "TRY", "--on", "2026-12-23")[0], _http.EXIT_USAGE)
        self.assertEqual(self.fx({}, "USD", "--on", "2027-01-05")[0], _http.EXIT_NOT_FOUND)
        self.assertEqual(self.fx({}, "USD", "--on", "1995-01-05")[0], _http.EXIT_NOT_FOUND)
