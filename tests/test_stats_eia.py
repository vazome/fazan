"""US energy figures in `fazan stats eia`. No network: the pages are invented, in the form of the EIA."""
from __future__ import annotations

from fazan import _http
from tests.test_stats_sources import Case

DAYS = "Week Of|Mon&nbsp;|Tue&nbsp;|Wed&nbsp;|Thu&nbsp;|Fri&nbsp;"
WEEKS = "Year-Month|Week 1|Week 2|Week 3|Week 4|Week 5"
MONTHS = "Year|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"


def page(file: str, head: str, *lines: str, released: str = "<td>Release Date: 12/29/2026</td>") -> str:
    def cells(line: str, tag: str) -> str:
        return "<tr>" + "".join(f"<{tag}>&nbsp;{c}</{tag}>" for c in line.split("|")) + "</tr>"
    under = "<tr>" + "<th>End Date</th><th>Value</th>" * 5 + "</tr>" if head == WEEKS else ""
    return (f"<html><body><a href='../hist_xls/{file}.xls'>Download</a><table><tr><td class='Title1'>Price of Lamp Oil  (Dollars per Gallon)</td></tr></table>"
            f"<table><thead>{cells(head, 'th')}{under}</thead><tbody>{''.join(cells(x, 'td') for x in lines)}</tbody></table><table><tr>{released}<td>Next Release Date: 1/5/2027</td></tr></table></body></html>")


WEEKLY = page("LAMPw", WEEKS, "2026-Nov|11/02|4.00|11/09|4.01|11/16|4.02|11/23|4.03|11/30|4.04", "2026-Dec|12/07|4.10|12/14|4.20|12/21|4.30|12/28|4.40||")


class EiaTest(Case):
    def eia(self, series: str, body: object, *more: str) -> tuple[int, list[dict], str]:
        return self.run_stats({"eia.gov": body}, "eia", "data", series, "--out", self.out, *more)

    def test_weeks_of_a_month_are_complete_though_the_month_starts_on_another_day(self) -> None:
        code, (record,), err = self.eia("pet/lamp.w", WEEKLY, "--since", "2026-12", "--until", "2026-12")
        self.assertEqual((code, record["rows"], record["complete"], record["released"]), (0, 4, True, "2026-12-29"), err)
        self.assertEqual(record["title"], "Price of Lamp Oil (Dollars per Gallon)")
        self.assertIn("2026-12-28,4.40", self.saved(record))

    def test_a_missing_week_is_said(self) -> None:
        body = page("LAMPw", WEEKS, "2026-Dec|12/07|4.10|||12/21|4.30|||||".replace("|||||", "||||"))
        code, (record,), _ = self.eia("PET/LAMP.W", body)
        self.assertEqual((code, record["complete"]), (0, False))
        self.assertIn("hole", record["notes"][0])

    def test_days_months_and_gas(self) -> None:
        daily = page("LAMPd", DAYS, "2026 Dec-21 to Dec-25|60.1|60.2|60.3|60.4|", "2026 Dec-28 to Jan- 1|61.1||||")
        code, (record,), err = self.eia("PET/LAMP.D", daily, "--since", "2026-12-24")
        self.assertEqual((code, record["rows"]), (0, 2), err)
        self.assertIn("2026-12-24,60.4", self.saved(record))
        code, (record,), _ = self.eia("NG/LAMP.M", page("LAMPm", MONTHS, "2025|1|2|3|4|5|6|7|8|9|10|11|12", "2026|1,013|NA|W|||||||||"), "--since", "2026")
        self.assertEqual((code, record["rows"], record["complete"]), (0, 3, False))
        self.assertIn("/ng/hist/lampM.htm", self.asked[-1][0])
        self.assertIn("2026-01,1013,", self.saved(record))
        self.assertIn("withheld", self.saved(record))

    def test_another_series_or_kind_of_period_is_not_taken(self) -> None:
        for series, body in (("PET/OTHER.W", WEEKLY), ("PET/LAMP.M", WEEKLY.replace("LAMPw", "LAMPm")), ("PET/LAMP.W", (404, "")), ("PET/LAMP.W", WEEKLY.replace("LAMPw", ""))):
            code, records, _ = self.eia(series, body)
            self.assertEqual((code, records), (_http.EXIT_NOT_FOUND, []), series)
        self.assertEqual(self.eia("LAMP", "")[0], _http.EXIT_USAGE)

    def test_the_next_release_is_not_taken_for_the_last(self) -> None:
        self.assertNotEqual(self.eia("PET/LAMP.W", WEEKLY.replace("<td>Release Date: 12/29/2026</td>", ""))[0], 0)

    def test_lines_that_cannot_be_read_end_the_run(self) -> None:
        for line in ("2026-Dec|11/07|4.10||||||||", "2026-Dec|12/07|about 4||||||||", "2026-Dec|12/07|4.10", "total|12/07|4.10||||||||"):
            code, records, _ = self.eia("PET/LAMP.W", page("LAMPw", WEEKS, line))
            self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []), line)

    def test_no_figure_in_the_time_asked_for(self) -> None:
        code, _, err = self.eia("PET/LAMP.W", WEEKLY, "--until", "2020")
        self.assertEqual(code, _http.EXIT_NOT_FOUND)
        self.assertIn("2026-11-02", err)
