"""US energy prices and quantities for `fazan stats eia`: one series from the public pages of the Energy Information Administration."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
import re
from typing import Any

from lxml import etree, html

from fazan._http import EXIT_NOT_FOUND, EXIT_USAGE
from fazan._stats import Answer, Row, add_out, add_period, check, fetch, in_order, save, stop, to_csv, within

BASE = "https://www.eia.gov/dnav/"
WHO = "EIA"
CREDIT = "Source: U.S. Energy Information Administration, with the day of release; public domain. https://www.eia.gov/about/copyrights_reuse.php"
PETROLEUM, GAS = "https://www.eia.gov/dnav/pet/pet_pri_gnd_dcus_nus_w.htm", "https://www.eia.gov/dnav/ng/ng_pri_sum_dcu_nus_m.htm"
MONTHS = {m: n for n, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
KINDS = {"D": "day", "W": "week, by its last day or the day of the survey", "M": "month", "A": "year"}
HEADS = {"D": ("Week Of", "Mon", "Tue", "Wed", "Thu", "Fri"), "W": ("Year-Month", *(f"Week {n}" for n in range(1, 6))), "M": ("Year", *MONTHS), "A": ("Decade", *(f"Year-{n}" for n in range(10)))}
NO_FIGURE = {"NA": "not available", "W": "withheld to avoid disclosure of data of one company", "-": "no data reported", "--": "not applicable"}  # as the foot of each page says


def _words(node: Any) -> str:
    return " ".join(node.text_content().split())


def _dated(kind: str, cells: list[str]) -> list[tuple[str, str]]:
    """The periods of one line of a table with their figures as written. ValueError: the line is not as it should be."""
    if kind == "D":  # 1997 Jan- 6 to Jan-10; the days run from Monday to Friday
        m = re.fullmatch(r"(\d{4}) ([A-Z][a-z]{2})-\s*(\d\d?) to [A-Z][a-z]{2}-\s*\d\d?", cells[0])
        first = date(int(m[1]), MONTHS[m[2]], int(m[3])) if m else None
        if first is None or first.weekday() != 0 or len(cells) != 6:
            raise ValueError
        return [((first + timedelta(days=n)).isoformat(), c) for n, c in enumerate(cells[1:])]
    if kind == "W":
        m = re.fullmatch(r"(\d{4})-([A-Z][a-z]{2})", cells[0])
        if not m or len(cells) != 11:
            raise ValueError
        out = []
        for day, value in zip(cells[1::2], cells[2::2]):
            if not day and not value:
                continue
            d = datetime.strptime(f"{m[1]}/{day}", "%Y/%m/%d").date()
            if d.month != MONTHS[m[2]]:
                raise ValueError
            out.append((d.isoformat(), value))
        return out
    if kind == "M":
        if not re.fullmatch(r"\d{4}", cells[0]) or len(cells) != 13:
            raise ValueError
        return [(f"{cells[0]}-{n:02d}", c) for n, c in enumerate(cells[1:], 1)]
    if not re.fullmatch(r"\d{3}0's", cells[0]) or len(cells) != 11:
        raise ValueError
    return [(str(int(cells[0][:4]) + n), c) for n, c in enumerate(cells[1:])]


def figures(page: str, kind: str) -> tuple[str, str, list[Row]]:
    """The title, the day of release and the figures of a page. A table of another kind than the one asked for ends the run."""
    try:
        doc = html.fromstring(page)
    except (etree.ParserError, ValueError):
        stop(f"{WHO} sent an empty page")
    title = next((t for n in doc.xpath("//td[contains(concat(' ', @class, ' '), ' Title1 ')]") if (t := _words(n))), "")
    released = re.search(r"(?<!Next )Release Date:\s*(\d\d?)/(\d\d?)/(\d{4})", page)
    table = next((t for t in doc.iter("table") if tuple(_words(h) for h in t.xpath("./thead/tr[1]/th|./tr[th][1]/th")) == HEADS[kind]), None)
    if table is None or not title or not released:
        stop(f"{WHO} sent a page without a table by {KINDS[kind].split(',')[0]}: this series may not exist, or not in this frequency", EXIT_NOT_FOUND)
    rows: list[Row] = []
    for tr in table.iter("tr"):
        cells = [_words(c) for c in tr.xpath("./td")]
        if not any(cells):
            continue
        try:
            for period, text in _dated(kind, cells):
                if text in NO_FIGURE:
                    rows.append({"period": period, "value": "", "no_value_because": NO_FIGURE[text]})
                elif text:  # an empty place is a day without a market, or one still to come
                    float(text.replace(",", ""))
                    rows.append({"period": period, "value": text.replace(",", ""), "no_value_because": ""})
        except (ValueError, KeyError):
            stop(f"{WHO} has a line in its table that Fazan cannot read: {' | '.join(cells)[:200]}")
    return title, date(int(released[3]), int(released[1]), int(released[2])).isoformat(), rows


def _fetch(group: str, series: str, kind: str) -> tuple[str, Answer]:
    # The two groups have pages of different address.
    if group == "PET":
        url, params = f"{BASE}pet/hist/LeafHandler.ashx", {"n": "PET", "s": series, "f": kind}
        page = f"{url}?n=PET&s={series}&f={kind}"
    else:
        url, params = f"{BASE}ng/hist/{series.lower()}{kind}.htm", None
        page = url
    got = fetch(url, WHO, params=params, accept="text/html", may_fail=(404,))
    if got.status == 404:
        stop(f"{WHO} has no page for {group}/{series}.{kind}. Codes stand in the addresses of its tables: {PETROLEUM if group == 'PET' else GAS}", EXIT_NOT_FOUND)
    return page, got


def cmd_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    m = re.fullmatch(r"(PET|NG)[/.]([A-Z0-9_]+)\.([DWMA])", a.series.strip().upper())
    if not m:
        stop(f"{a.series!r} is no series: write PET or NG, the code and D, W, M or A, such as PET/EMD_EPD2D_PTE_NUS_DPG.W", EXIT_USAGE)
    group, series, kind = m.groups()
    page, got = _fetch(group, series, kind)
    # The page names the series in its own links, so another one cannot pass for it.
    if not re.search(rf"hist_xls/{re.escape(series)}{kind}\.xls", got.text, re.I):
        stop(f"{WHO} sent a page that does not name {series}: it has no such series, or not in this frequency", EXIT_NOT_FOUND)
    title, released, found = figures(got.text, kind)
    rows = within([{"series": f"{group}/{series}.{kind}", **r, "title": title} for r in found], "period", a.since, a.until, WHO)
    if found and not rows:
        stop(f"{WHO} has figures of {series} from {found[0]['period']} to {found[-1]['period']}, but none from {a.since or 'the start'} to {a.until or 'the latest'}", EXIT_NOT_FOUND)
    if kind == "W":  # a weekly figure carries one day; its whole week tells whether one is missing
        for r in rows:
            r["week"] = "{}-W{:02d}".format(*date.fromisoformat(r["period"]).isocalendar()[:2])
    facts = check(rows, WHO, series=["series"], wanted={}, period="week" if kind == "W" else "period", value="value", since=a.since, until=a.until)
    save(a, f"eia_{group}_{series}_{kind}_{a.since or ''}_{a.until or ''}", to_csv(rows), [got], facts, dataset=f"eia:{group}/{series}.{kind}", title=title, figures_by=KINDS[kind], released=released, page=page, credit=CREDIT)


def add_parsers(top: Any) -> None:
    sub = top.add_parser("eia", help="US Energy Information Administration: prices and quantities of oil, fuels and natural gas").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("data", help="One series as CSV")
    p.add_argument("series", help="GROUP/CODE.FREQUENCY, e.g. PET/EMD_EPD2D_PTE_NUS_DPG.W (diesel at the pump, by week), PET/RBRTE.D (Brent), PET/RWTC.D (WTI), NG/RNGWHHD.D (Henry Hub). "
                   f"Codes stand in the addresses of the tables: {PETROLEUM} and {GAS}")
    add_period(p)
    add_out(p)
    p.set_defaults(fn=cmd_data)
