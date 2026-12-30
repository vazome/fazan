"""The central bank of Türkiye for `fazan stats tcmb`: exchange rates of a day, and its discount, advance and one-week repo rates."""
from __future__ import annotations

import argparse
from datetime import date, timedelta
import re
from typing import Any

from lxml import etree, html

from fazan import stats_national
from fazan._http import EXIT_NOT_FOUND, EXIT_USAGE, info
from fazan._stats import TOOL, Answer, Row, add_out, day_arg, fetch, save, stop, to_csv

WHO = "Central Bank of Türkiye"
FX = "https://www.tcmb.gov.tr/kurlar/"  # one XML file for each working day, from 16 April 1996
FX_PAGE = "https://www.tcmb.gov.tr/kurlar/kurlar_en.html"
POLICY = "https://www.tcmb.gov.tr/wps/wcm/connect/EN/TCMB+EN/Main+Menu/Core+Functions/Monetary+Policy/"
CREDIT = ("Source: Central Bank of the Republic of Türkiye (CBRT). May be quoted with the source; commercial use needs its written permission first. "
          "https://www.tcmb.gov.tr/wps/wcm/connect/EN/TCMB+EN/Bottom+Menu/Other/Disclaimer")
NEW_LIRA = date(2005, 1, 1)  # one new lira for 1,000,000 old ones
# Name, page, headings of its table, and the column to read.
RATES = {
    "discount": ("discount rate (reeskont)", "Rediscount+and+Advance+Interest+Rates", ("Date", "Discount Rate (%)", "Advance Rate (%)"), 1),
    "advance": ("advance rate (avans)", "Rediscount+and+Advance+Interest+Rates", ("Date", "Discount Rate (%)", "Advance Rate (%)"), 2),
    "repo": ("one-week repo rate, the policy rate", "Central+Bank+Interest+Rates/1+Week+Repo", ("DATE", "Borrowing", "Lending"), 2),
}
LAW_NOTE = ("a law can take this rate as it stood on another day, such as 31 December of the year before, or only a part of it: read Law No. 3095 (tr/1.5.3095) "
            "in the wording of your dates, then ask again with the day that it names")


def _words(node: Any) -> str:
    return " ".join(node.text_content().split())


def changes(page: str, heads: tuple[str, ...], column: int) -> list[tuple[date, float]]:
    """The days on which a rate changed, from the table of the Bank. A table that is not in the order of time, or has a line that cannot be read, ends the run."""
    try:
        tables = html.fromstring(page).iter("table")
    except (etree.ParserError, ValueError):
        stop(f"{WHO} sent an empty page")
    for table in tables:
        lines = [[_words(c) for c in tr.xpath("./td|./th")] for tr in table.iter("tr")]
        lines = [line for line in lines if any(line)]
        if not lines or tuple(lines[0]) != heads:
            continue
        found = []
        for line in lines[1:]:
            day, value = re.fullmatch(r"(\d\d)\.(\d\d)\.(\d{4})", line[0]), re.fullmatch(r"\d{1,3}(?:[.,]\d{1,2})?", line[column] if len(line) == len(heads) else "")
            try:
                found.append((date(int(day[3]), int(day[2]), int(day[1])), float(value[0].replace(",", "."))))  # type: ignore[index]
            except (TypeError, ValueError):
                stop(f"{WHO} has a line in its table that Fazan cannot read: {' | '.join(line)}")
        if not found or any(b[0] <= a[0] for a, b in zip(found, found[1:])):
            stop(f"{WHO} sent a table that is empty or not in the order of time: nothing can be told")
        return found
    stop(f"{WHO} sent a page without the table {', '.join(heads)}")


def rate_on(listed: list[tuple[date, float]], name: str, day: date) -> dict[str, Any]:
    before, after = [x for x in listed if x[0] <= day], [x for x in listed if x[0] > day]
    if not before:
        stop(f"the list of the {WHO} starts on {listed[0][0].isoformat()}: it has no {name} for {day.isoformat()}", EXIT_NOT_FOUND)
    out: dict[str, Any] = {"day": day.isoformat(), "rate": before[-1][1], "unit": "percent a year", "rate_name": name, "in_force_since": before[-1][0].isoformat(),
                           "rate_before": before[-2][1] if len(before) > 1 else None, "next_change": after[0][0].isoformat() if after else None}
    if after:
        out["rate_after"] = after[0][1]
    return out


def cmd_rate(a: argparse.Namespace) -> None:
    today = stats_national._today("Europe/Istanbul")
    stats_national._not_ahead(a.on, today)
    name, page, heads, column = RATES[a.rate]
    got = fetch(POLICY + page, WHO, accept="text/html")
    listed = changes(got.text, heads, column)
    found = rate_on(listed, name, a.on)
    if not found["next_change"]:
        found["next_change_note"] = f"no later change in the Bank's table, read at {got.retrieved_at}"
    if a.on == today:
        found["today"] = "a change that starts today may not be in the table yet"
    if a.rate != "repo":
        found["note"] = LAW_NOTE
        info(LAW_NOTE, tool=TOOL)
    rows: list[Row] = [{"in_force_since": d.isoformat(), "rate": v, "unit": "percent a year", "rate_name": name} for d, v in listed]
    save(a, f"tcmb_rate_{a.rate}_{a.on.isoformat()}", to_csv(rows), [got], {**found, "rows": len(rows), "notes": []}, dataset=f"tcmb:{a.rate}", as_of=a.on.isoformat(), page=POLICY + page, credit=CREDIT)


def _bulletin(day: date) -> tuple[dict[str, dict[str, str]], Answer] | None:
    """The rates of one day by currency; None when the Bank published none on it."""
    got = fetch(f"{FX}{day:%Y%m}/{day:%d%m%Y}.xml", WHO, accept="application/xml", ttl_s=86400, may_fail=(404,))
    if got.status == 404:
        return None
    try:
        root = etree.fromstring(got.body, etree.XMLParser(resolve_entities=False, no_network=True))
    except etree.XMLSyntaxError:
        stop(f"{WHO} sent something else than its list of rates: {got.said()}")
    if root.tag != "Tarih_Date" or root.get("Tarih") != f"{day:%d.%m.%Y}":
        stop(f"{WHO} sent the rates of {root.get('Tarih')!r}, not of {day:%d.%m.%Y}: nothing was saved")
    found: dict[str, dict[str, str]] = {}
    for c in root.iter("Currency"):
        code = c.get("CurrencyCode") or ""
        if code in found:
            stop(f"{WHO} lists {code} twice on {day.isoformat()}: the rate cannot be told")
        found[code] = {str(x.tag): (x.text or "").strip() for x in c}
    if not found:
        stop(f"{WHO} sent a list of {day.isoformat()} without rates")
    return found, got


def _number(text: str) -> float | None:
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        value = 0.0
    if value <= 0:
        stop(f"{WHO} sent {text!r} as a rate")
    return value


def _rates(entry: dict[str, str]) -> dict[str, float | None]:
    return {name: _number(entry.get(tag, "")) for name, tag in (("buying", "ForexBuying"), ("selling", "ForexSelling"), ("banknote_buying", "BanknoteBuying"), ("banknote_selling", "BanknoteSelling"))}


def cmd_fx(a: argparse.Namespace) -> None:
    cur = a.currency.strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", cur) or cur == "TRY":
        stop(f"{a.currency!r} must be the ISO code of a currency other than the Turkish lira, such as USD", EXIT_USAGE)
    today = stats_national._today("Europe/Istanbul")
    stats_national._not_ahead(a.on, today)
    if a.on < date(1996, 4, 16):
        stop(f"the daily files of the {WHO} start on 1996-04-16: there is none for {a.on.isoformat()}", EXIT_NOT_FOUND)
    if (one := _bulletin(a.on)) is None:
        said = "none was found in the twelve days before"
        for back in range(1, 13):  # the longest holidays take nine days with their weekends
            day = a.on - timedelta(days=back)
            if day.weekday() < 5 and (last := _bulletin(day)):
                there = _rates(last[0][cur]) if cur in last[0] else None
                said = f"the last list before is of {stats_national._named(day)}" + (f": buying {there['buying']}, selling {there['selling']} for {last[0][cur].get('Unit')} {cur}" if there else f", without {cur}")
                break
        stop(f"the {WHO} published no rates on {stats_national._named(a.on)}; {said}. " + ("The rates of today come out in the afternoon in Ankara. " if a.on == today else "")
             + "The contract or the law says which day counts: ask again with that day", EXIT_NOT_FOUND)
    listed, got = one
    if cur not in listed:
        stop(f"the {WHO} has no rate for {cur} on {a.on.isoformat()}: it lists {', '.join(sorted(listed))}", EXIT_NOT_FOUND)
    entry = listed[cur]
    if not re.fullmatch(r"[1-9]\d*", entry.get("Unit", "")):
        stop(f"{WHO} does not say for how many {cur} its rate is: {entry.get('Unit')!r}")
    rates, unit = _rates(entry), int(entry["Unit"])
    if rates["buying"] is None and rates["selling"] is None:
        stop(f"the {WHO} lists {cur} on {a.on.isoformat()} without a rate in lira", EXIT_NOT_FOUND)
    lira = "Turkish lira" if a.on >= NEW_LIRA else "old Turkish lira"
    found: dict[str, Any] = {"day": a.on.isoformat(), "for_units": unit, "currency": cur, **rates, "unit": f"{lira} for {unit} {cur}", "rate_name": "indicative exchange rates of the Central Bank of Türkiye",
                             "note": "four rates for one day: say which one the law or the contract names"}
    if a.on < NEW_LIRA:
        found["warning"] = "these are old lira: since 1 January 2005 one new lira stands for 1,000,000 old ones"
        info(f"WARNING: {found['warning']}", tool=TOOL)
    rows = [{"day": a.on.isoformat(), "currency": c, "for_units": e.get("Unit"), "name": e.get("CurrencyName"), **_rates(e), "in": lira} for c, e in listed.items()]
    save(a, f"tcmb_fx_{cur}_{a.on.isoformat()}", to_csv(rows), [got], {**found, "rows": len(rows), "notes": []}, dataset="tcmb:kurlar", as_of=a.on.isoformat(), page=FX_PAGE, credit=CREDIT)


def add_parsers(top: Any) -> None:
    sub = top.add_parser("tcmb", help="Central Bank of Türkiye: exchange rates, discount, advance and repo rate of a day").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("rate", help="A rate of the Bank on a day. Turkish law works out interest from the discount and the advance rate")
    p.add_argument("--on", type=day_arg, required=True, help="Day, YYYY-MM-DD")
    p.add_argument("--rate", choices=list(RATES), default="discount", help="; ".join(f"{k}: {v[0]}" for k, v in RATES.items()))
    add_out(p)
    p.set_defaults(fn=cmd_rate)
    p = sub.add_parser("fx", help="Lira for a foreign currency on a day, from 16 April 1996")
    p.add_argument("currency", help="ISO code, e.g. USD or EUR")
    p.add_argument("--on", type=day_arg, required=True, help="Day, YYYY-MM-DD. A weekend or holiday has no rate")
    add_out(p)
    p.set_defaults(fn=cmd_fx)
