"""Mexico's official gazette for `fazan stats dof`: the dollar rate, the UDI and the interbank rates that it prints day by day."""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta
import re
from typing import Any

from fazan import stats_national
from fazan._http import EXIT_NOT_FOUND, EXIT_USAGE, info, parse_json
from fazan._stats import TOOL, Answer, Row, add_out, add_period, check, day_arg, days, fetch, in_order, save, stop, to_csv

DOF = "https://sidof.segob.gob.mx/dof/sidof/indicadores/"  # offered at https://sidof.segob.gob.mx/datos_abiertos
WHO = "Diario Oficial de la Federación"
PAGE = "https://sidof.segob.gob.mx/historicoIndicadores"
CREDIT = ("Source: Diario Oficial de la Federación (Mexico), figures of the Banco de México. May be reproduced without profit when the source is named. The signed PDF of the edition is the official text. "
          "https://sidof.segob.gob.mx/avisoLegal")
NEW_PESO = date(1993, 1, 1)  # one new peso for 1,000 old ones
PESOS, PERCENT = "Mexican pesos for 1 US dollar", "percent a year"
# The gazette's number, a name, the unit.
SERIES = {
    "dolar": (158, "exchange rate for obligations in US dollars payable in Mexico (FIX), as printed on the day", PESOS),
    "udi": (159, "value of the unidad de inversión (UDI) on the day", "Mexican pesos for 1 UDI"),
    "tiie28": (165, "TIIE at 28 days, as printed on the day", PERCENT),
    "tiie91": (166, "TIIE at 91 days, as printed on the day", PERCENT),
    "tiie182": (174, "TIIE at 182 days, as printed on the day", PERCENT),
    "fondeo": (175, "overnight TIIE (TIIE de fondeo), as printed on the day", PERCENT),
}


def _value(text: str, unit: str) -> float | None:
    """The figure as a number. None when it is not written as one: the lists have slips of the pen, such as '7. 8425%' or a percentage among the UDIs."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)(%?)\s*", text)
    return float(m[1]) if m and float(m[1]) > 0 and bool(m[2]) == (unit == PERCENT) else None


def _printed(which: str, first: date, last: date) -> tuple[dict[date, list[str]], Answer]:
    """What the gazette lists for each day of a stretch. A day can stand there twice."""
    number = SERIES[which][0]
    got = fetch(f"{DOF}{number}/{first:%d-%m-%Y}/{last:%d-%m-%Y}", WHO, may_fail=(404,))
    j = parse_json(got.body, WHO, tool=TOOL)
    if got.status == 404:
        if not isinstance(j, dict) or j.get("response") != "NOT_FOUND":
            stop(f"{WHO} HTTP 404: {got.said()}")
        return {}, got
    listed = j.get("ListaIndicadores") if isinstance(j, dict) else None
    if not isinstance(listed, list) or j.get("messageCode") != 200 or j.get("TotalIndicadores") != len(listed):
        stop(f"{WHO} sent an answer that is cut or that Fazan cannot read: {str(j)[:200]}")
    found: dict[date, list[str]] = defaultdict(list)
    try:
        for r in listed:
            day = datetime.strptime(r["fecha"], "%d-%m-%Y").date()
            if r["codTipoIndicador"] != number or not first <= day <= last:
                stop(f"{WHO} sent another figure or day than those asked for: {str(r)[:200]}")
            found[day].append(str(r["valor"]))
    except (KeyError, TypeError, ValueError):
        stop(f"{WHO} sent figures that Fazan cannot read: {str(listed)[:200]}")
    return dict(found), got


def _single(printed: dict[date, list[str]], day: date, unit: str) -> float:
    values = {_value(t, unit) for t in printed[day]}
    if len(values) != 1 or None in values:
        stop(f"the list of the {WHO} for {day.isoformat()} reads {' and '.join(repr(t) for t in printed[day])}: the figure cannot be told. Read the edition of that day: https://sidof.segob.gob.mx/")
    return values.pop()  # type: ignore[return-value]


def cmd_rate(a: argparse.Namespace) -> None:
    today = stats_national._today("America/Mexico_City")
    pay = a.rate == "pago"
    which = "dolar" if pay else a.rate
    _, name, unit = SERIES[which]
    if which != "udi":  # UDIs are printed some two weeks ahead
        stats_national._not_ahead(a.on, today)
    printed, got = _printed(which, a.on - timedelta(days=14), a.on + timedelta(days=0 if pay else 14))
    before = [d for d in sorted(printed) if d < a.on]
    if pay:
        # A debt in dollars is paid at the rate printed on the bank working day before: Banco de México, https://www.banxico.org.mx/tipcamb/tipCamMIAction.do?idioma=sp
        if not before:
            stop(f"the {WHO} lists no dollar rate in the two weeks before {a.on.isoformat()}", EXIT_NOT_FOUND)
        read = before[-1]
        found: dict[str, Any] = {"day": a.on.isoformat(), "rate": _single(printed, read, unit), "unit": unit, "rate_name": "rate for paying on this day a debt in US dollars that is payable in Mexico",
                                 "read_from_day": read.isoformat(), "reads": "the rate that the gazette printed on the last bank working day before"}
        between = [read + timedelta(days=n) for n in range(1, (a.on - read).days)]
        if gone := [d for d in between if d.weekday() < 5]:
            found["warning"] = (f"the list has no rate for {', '.join(stats_national._named(d) for d in gone)}. If this was no bank holiday, the list has a gap and another rate counts: "
                                "https://www.banxico.org.mx/tipcamb/tipCamMIAction.do?idioma=sp")
    else:
        if a.on not in printed:
            after = [d for d in sorted(printed) if d > a.on]
            said = [f"the {what} is of {stats_national._named(d[at])}: {' and '.join(printed[d[at]])}" if d else f"there is none in the two weeks {where}"
                    for d, at, what, where in ((before, -1, "last one before", "before"), (after, 0, "first one after", "after"))]
            stop(f"the {WHO} lists no figure for {stats_national._named(a.on)}; {'; '.join(said)}. " + ("The edition of today may not be in the list yet. " if a.on == today else "")
                 + ("To pay a debt in dollars on a day, take --rate pago" if which == "dolar" else "The contract or the law says which day counts: ask again with that day"), EXIT_NOT_FOUND)
        found = {"day": a.on.isoformat(), "rate": _single(printed, a.on, unit), "unit": unit, "rate_name": name}
        if which == "dolar":
            found["note"] = "the Banco de México sets this rate on the bank working day before it is printed, and a debt in dollars is paid at it on the day after: for that, take --rate pago"
    if which == "dolar" and a.on < NEW_PESO:
        found["warning"] = "on this day the peso was the old one: the list has the rate in new pesos, of 1,000 old ones each"
    if "warning" in found:
        info(f"WARNING: {found['warning']}", tool=TOOL)
    rows = [{"day": d.isoformat(), "value": v if (v := _value(t, unit)) is not None else "", "as_listed": t, "unit": unit} for d in sorted(printed) for t in printed[d]]
    save(a, f"dof_{a.rate}_{a.on.isoformat()}", to_csv(rows), [got], {**found, "rows": len(rows), "notes": []}, dataset=f"dof:{SERIES[which][0]}", as_of=a.on.isoformat(), page=PAGE, credit=CREDIT)


def cmd_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    number, name, unit = SERIES[a.series]
    if a.since is None:
        stop("give --since: the lists have a figure for each day", EXIT_USAGE)
    first, last = days(a.since)[0], days(a.until)[1] if a.until else stats_national._today("America/Mexico_City") + timedelta(days=31)  # type: ignore[index]
    printed, got = _printed(a.series, first, last)
    if not printed:
        stop(f"the {WHO} lists no {a.series} from {first.isoformat()} to {last.isoformat()}", EXIT_NOT_FOUND)
    rows: list[Row] = [{"series": a.series, "period": d.isoformat(), "value": v if (v := _value(t, unit)) is not None else "", "as_listed": t, "unit": unit} for d in sorted(printed) for t in printed[d]]
    facts = check(rows, WHO, series=["series"], wanted={}, period="period", value="value", since=a.since, until=a.until)
    if first < NEW_PESO and a.series == "dolar":
        facts["warning"] = "up to 31 December 1992 the peso was the old one: the list has the rate in new pesos, of 1,000 old ones each"
        info(f"WARNING: {facts['warning']}", tool=TOOL)
    save(a, f"dof_{a.series}_{a.since}_{a.until or ''}", to_csv(rows), [got], facts, dataset=f"dof:{number}", title=name, unit=unit, page=PAGE, credit=CREDIT)


def add_parsers(top: Any) -> None:
    sub = top.add_parser("dof", help="Mexico's official gazette: dollar rate, UDI and TIIE of a day").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("rate", help="A figure of the gazette for one day")
    p.add_argument("--on", type=day_arg, required=True, help="Day, YYYY-MM-DD. UDIs are printed some two weeks ahead")
    p.add_argument("--rate", choices=["pago", *SERIES], default="pago", help="pago: rate for paying on this day a debt in US dollars that is payable in Mexico; " + "; ".join(f"{k}: {v[1]}" for k, v in SERIES.items()))
    add_out(p)
    p.set_defaults(fn=cmd_rate)
    p = sub.add_parser("data", help="All figures of one kind in a stretch of time, as CSV")
    p.add_argument("series", choices=list(SERIES))
    add_period(p)
    add_out(p)
    p.set_defaults(fn=cmd_data)
