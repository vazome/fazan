"""Interest rates that decide cases, for `fazan stats`: Banco de España, the Bundesbank and the US Federal Reserve."""
from __future__ import annotations

import argparse
import csv
from datetime import date, timedelta
import io
import re
from typing import Any

from fazan._http import EXIT_NOT_FOUND, EXIT_USAGE, info, parse_json
from fazan._stats import TOOL, Answer, Row, add_out, add_period, check, day_arg, days, fetch, in_order, save, stop, to_csv, within
from fazan.stats_cube import period_of
from fazan import stats_national

BDE_TABLE = "https://www.bde.es/webbe/es/estadisticas/compartido/datos/csv/be1901.csv"  # Boletín Estadístico, table 19.1: legal and mortgage reference rates
BDE_SERIES = "https://app.bde.es/bierest/resources/srdatosapp/listaSeries"  # https://www.bde.es/webbe/es/estadisticas/recursos/api-estadisticas-bde.html
BDE_PAGE = "https://www.bde.es/webbe/es/estadisticas/temas/tipos-interes.html"
BDE_CREDIT = ("Source: Banco de España, reproduced without changes. If you sell a document with it, tell buyers that it is free on the Bank's website. "
              "The Euríbor belongs to EMMI, which has terms of its own. https://www.bde.es/wbe/en/pie/aviso-legal/")
BBK = "https://api.statistiken.bundesbank.de/rest/data/"
BBK_CREDIT = "Source: Deutsche Bundesbank. Say which figures you worked out or changed yourself. https://www.bundesbank.de/en/homepage/user-information"
H15 = "https://www.federalreserve.gov/datadownload/Output.aspx"  # packages offered at .../datadownload/Choose.aspx?rel=H15
H15_CREDIT = "Source: Board of Governors of the Federal Reserve System (US), H.15 Selected Interest Rates, public domain. https://www.federalreserve.gov/disclaimer.htm"
NYFED = "https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json"
NYFED_CREDIT = ("The Effective Federal Funds Rate is subject to the Terms of Use posted at newyorkfed.org. The New York Fed is not responsible for publication of the rate by you, "
                "does not sanction or endorse any particular republication, and has no liability for your use. https://www.newyorkfed.org/privacy/termsofuse")


def _number(text: str, who: str) -> float:
    try:
        return float(text)
    except ValueError:
        stop(f"{who} sent {text!r} as a figure")


def _keep(a: argparse.Namespace, name: str, content: str | bytes, got: Answer, found: dict[str, Any], rows: int, **about: Any) -> None:
    if "warning" in found:
        info(f"WARNING: {found['warning']}", tool=TOOL)
    save(a, name, content, [got], {**found, "rows": rows, "notes": []}, as_of=a.on.isoformat(), **about)


# ---------------- Banco de España ----------------

MONTHS = {m: n for n, m in enumerate("ENE FEB MAR ABR MAY JUN JUL AGO SEP OCT NOV DIC".split(), 1)}
# Rates set by law: series, name, the months on whose first day they usually change, and other first days that were checked in the BOE.
LEGAL = {
    "legal": ("D_1T9L0001", "interés legal del dinero", (1,), ("2009-04",)),
    "procesal": ("D_1T9L0002", "interés de la mora procesal (art. 576 LEC)", (1,), ("2009-04",)),
    "tributario": ("D_1T9L0008", "interés de demora tributario", (1,), ("2009-04",)),
    "comercial": ("D_1T9L0009", "interés de demora en operaciones comerciales (Ley 3/2004)", (1, 7), ()),
}
# Reference rates of home loans: series, name, and the column with the day on which the BOE printed the figure.
LOANS = {
    "euribor": ("D_1NBAF472", "Euríbor a un año, official reference rate of home loans, average of a month", "D_1TFECHABOE"),
    "irph": ("D_1T9H0000", "average rate of home loans over three years, all lenders in Spain (IRPH entidades)", "D_1TFECHABOE2"),
    "deuda": ("D_1T9H0004", "yield of public debt of 2 to 6 years, official reference rate of home loans", "D_1TFECHABOE4"),
    "irs5": ("D_1T9H0011", "five-year interest rate swap, official reference rate of home loans", "D_1TFECHABOE3"),
}


def _bde_table() -> tuple[dict[str, dict[str, str]], Answer]:
    """Figures by series and month from table 19.1, with the empty ones left out."""
    got = fetch(BDE_TABLE, "Banco de España", accept="text/csv")
    lines = list(csv.reader(io.StringIO(got.body.decode("latin-1"))))
    if len(lines) < 8 or not lines[0] or not lines[0][0].startswith("C") or lines[5][:1] != ["FRECUENCIA"]:
        stop(f"Banco de España sent something else than its table 19.1: {got.said()}")
    table: dict[str, dict[str, str]] = {}
    for n, code in enumerate(lines[0][1:], 1):
        table.setdefault(code, {})
        for line in lines[6:]:
            m = re.fullmatch(r"([A-Z]{3}) (\d{4})", line[0]) if line else None
            if not m:
                continue
            if len(line) != len(lines[0]) or m[1] not in MONTHS:
                stop("Banco de España sent a table with lines that are cut or cannot be read")
            if line[n] != "_":
                month = f"{m[2]}-{MONTHS[m[1]]:02d}"
                if table[code].setdefault(month, line[n]) != line[n]:  # some columns stand there twice
                    stop(f"Banco de España lists two figures for {code} in {month}")
    return table, got


def _column(table: dict[str, dict[str, str]], code: str) -> dict[str, str]:
    if not table.get(code):
        stop(f"Banco de España sent its table 19.1 without the series {code}")
    return table[code]


def legal_on(series: dict[str, str], code: str, name: str, usual: tuple[int, ...], checked: tuple[str, ...], day: date) -> dict[str, Any]:
    """A rate set by law on a day, from its figures by month. Near a change on an unusual day the figures by month cannot tell it."""
    months = sorted(series)
    for v in series.values():
        _number(v, "Banco de España")
    here = f"{day:%Y-%m}"
    if here < months[0]:
        stop(f"the list of the Banco de España starts in {months[0]}: it has no rate for {day.isoformat()}", EXIT_NOT_FOUND)
    if here > months[-1]:
        stop(f"the list of the Banco de España ends in {months[-1]} with {series[months[-1]]} %: the rate of {day.isoformat()} is not in it yet. A law or a "
             "resolution in the BOE may already have set it: look there", EXIT_NOT_FOUND)
    at = {(int(m[:4]) * 12 + int(m[5:]) - 1): m for m in months}
    if len(at) != max(at) - min(at) + 1:
        stop("the list of the Banco de España has a hole: the rate cannot be told")
    changes = [m for before, m in zip(months, months[1:]) if series[before] != series[m]]
    for m in changes:
        # The month before counts too: a change late in a month shows only in the next one.
        if int(m[5:]) not in usual and m not in checked and here in (m, at[int(m[:4]) * 12 + int(m[5:]) - 2]):
            stop(f"{name}: the Banco de España gives one figure a month, and it changed from {series[at[int(m[:4]) * 12 + int(m[5:]) - 2]]} % to {series[m]} % around {m}. "
                 f"The first day of the new rate is not in the list, so the rate of {day.isoformat()} cannot be told from it: read the law or resolution in the BOE", EXIT_NOT_FOUND)
    earlier, later = [m for m in changes if m <= here], [m for m in changes if m > here]
    out: dict[str, Any] = {"day": day.isoformat(), "rate": _number(series[here], "Banco de España"), "unit": "percent a year", "rate_name": name, "series_read": code,
                           "in_force_since": f"{earlier[-1]}-01" if earlier and (int(earlier[-1][5:]) in usual or earlier[-1] in checked) else earlier[-1] if earlier else f"{months[0]} or earlier",
                           "next_change": later[0] if later else None}
    if later:
        out["rate_after"] = _number(series[later[0]], "Banco de España")
    else:
        out["next_change_note"] = f"no later change up to {months[-1]}, the last month in the list"
    return out


def _boe_day(text: str) -> date:
    m = re.fullmatch(r"(\d{4})-([A-Za-z]{3})-(\d\d)", text)
    try:
        return date(int(m[1]), MONTHS[m[2].upper()], int(m[3]))  # type: ignore[index]
    except (TypeError, KeyError, ValueError):
        stop(f"Banco de España sent {text!r} as a day of the BOE")


def loan_on(series: dict[str, str], printed: dict[str, str], code: str, name: str, day: date) -> dict[str, Any]:
    """The last monthly reference rate that the BOE had printed on a day."""
    out = sorted((_boe_day(d), m) for m, d in printed.items() if m in series)
    before = [x for x in out if x[0] <= day]
    if not before:
        stop(f"the list of the Banco de España has no day of publication in the BOE up to {day.isoformat()} for this rate" + (f": the first is {out[0][0].isoformat()}" if out else ""), EXIT_NOT_FOUND)
    when, month = before[-1]
    if (day - when).days > 45:  # a new figure comes out every month
        stop(f"the last figure that the BOE printed up to {day.isoformat()} would be that of {month}, of {when.isoformat()}: a later one seems to be missing from the list, so nothing can be told", EXIT_NOT_FOUND)
    found = {"day": day.isoformat(), "rate": _number(series[month], "Banco de España"), "unit": "percent a year", "rate_name": name, "series_read": code, "month_of_the_figure": month,
             "printed_in_boe": when.isoformat(), "reads": "the last monthly figure that the BOE had printed on this day"}
    found["warning"] = (f"this is the figure of {month}, printed in the BOE on {when.isoformat()}, the last one on this day. A loan contract can name another month: read its review clause, "
                        f"then `fazan stats bde data {code} --since <month> --until <month>`")
    return found


def cmd_bde_rate(a: argparse.Namespace) -> None:
    stats_national._not_ahead(a.on, stats_national._today("Europe/Madrid"))
    table, got = _bde_table()
    if a.rate in LEGAL:
        code, name, usual, checked = LEGAL[a.rate]
        series = _column(table, code)
        found = legal_on(series, code, name, usual, checked, a.on)
    else:
        code, name, column = LOANS[a.rate]
        series = _column(table, code)
        found = loan_on(series, _column(table, column), code, name, a.on)
    _keep(a, f"bde_rate_{a.rate}_{a.on.isoformat()}", got.body, got, found, len(series), dataset="bde:be1901", page=BDE_PAGE, credit=BDE_CREDIT)


def _bde_series(code: str, span: str) -> tuple[dict[str, Any], Answer]:
    """One series in a span of time; nothing when the Bank does not offer this span for it."""
    got = fetch(BDE_SERIES, "Banco de España", params={"idioma": "es", "series": code, "rango": span}, may_fail=(412,))
    j = parse_json(got.body, "Banco de España", tool=TOOL)
    if got.status == 412:
        said = str(j.get("errMsgDebug")) if isinstance(j, dict) else got.said()
        if "rango" in said:
            return {}, got
        stop(f"Banco de España refused the question: {said}. Codes of series: {BDE_PAGE}", EXIT_NOT_FOUND)
    s = j[0] if isinstance(j, list) and len(j) == 1 and isinstance(j[0], dict) else {}
    dates, values = s.get("fechas"), s.get("valores")
    if s.get("serie") != code or not isinstance(dates, list) or not isinstance(values, list) or len(dates) != len(values):
        stop(f"Banco de España sent something else than the series {code}: {got.said()}")
    return s, got


def cmd_bde_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    code = a.series.strip().upper()
    if not re.fullmatch(r"[A-Z0-9_.]{4,}", code):
        stop(f"{a.series!r} is no series of the Banco de España, such as D_1NBAF472", EXIT_USAGE)
    s, one = _bde_series(code, "MAX")
    got = [one]
    dated = dict(zip(s["fechas"], s["valores"])) if s else {}
    if not s:  # a daily series comes by year only
        first, last = days(a.since)[0].year if a.since else 0, days(a.until)[1].year if a.until else stats_national._today("Europe/Madrid").year
        if not 0 <= last - first <= 9:
            stop(f"{code} has a figure for each day: give --since, and ask for at most 10 years at a time", EXIT_USAGE)
        got = []
        for year in range(first, last + 1):
            s, one = _bde_series(code, str(year))
            if not s:
                stop(f"Banco de España does not give {code} for {year}: {one.said()}", EXIT_NOT_FOUND)
            got.append(one)
            dated |= {d: v for d, v in zip(s["fechas"], s["valores"]) if v is not None}  # days without a market
    form = {"D": lambda d: d, "M": lambda d: d[:7], "Q": lambda d: f"{d[:4]}-Q{(int(d[5:7]) + 2) // 3}", "T": lambda d: f"{d[:4]}-Q{(int(d[5:7]) + 2) // 3}", "A": lambda d: d[:4]}.get(s.get("codFrecuencia"))
    if form is None or not all(isinstance(d, str) and re.match(r"\d{4}-\d\d-\d\dT", d) for d in dated):
        stop(f"Banco de España sent periods that Fazan cannot read (frequency {s.get('codFrecuencia')!r})")
    # The times are noon-like marks in UTC (09:15 or 08:15), never near midnight: the day is the one written.
    rows = [{"series": code, "period": form(d[:10]), "value": v, "unit": s.get("simbolo")} for d, v in sorted(dated.items())]
    if not (rows := within(rows, "period", a.since, a.until, "Banco de España")):
        stop(f"Banco de España has no whole period of {code} from {a.since or 'the start'} to {a.until or 'the latest'}: it goes from {str(s.get('fechaInicio'))[:10]} to {str(s.get('fechaFin'))[:10]}", EXIT_NOT_FOUND)
    facts = check(rows, "Banco de España", series=["series"], wanted={"series": [code]}, period="period", value="value", since=a.since, until=a.until)
    about = {i.get("titulo"): i.get("descripcion") for i in s.get("informacion") or [] if isinstance(i, dict)}
    save(a, f"bde_{code}_{a.since or ''}_{a.until or ''}", to_csv(rows), got, facts, dataset=f"bde:{code}", title=s.get("descripcion"), about=about.get("Notas"), page=BDE_PAGE, credit=BDE_CREDIT)


# ---------------- Bundesbank ----------------

BASE_RATE = "BBIN1", "M.DE.BBK.BBKBAS2.EUR.ME"
BASE_PAGE = "https://www.bundesbank.de/de/bundesbank/organisation/agb-und-regelungen/basiszinssatz-607820"


def _bbk(flow: str, key: str, since: str | None, until: str | None) -> tuple[list[Row], Answer]:
    got = fetch(f"{BBK}{flow}/{key}", "Bundesbank", params={k: v for k, v in (("startPeriod", since), ("endPeriod", until)) if v},
                accept="application/vnd.sdmx.data+csv;version=1.0.0", may_fail=(404,))
    if got.status == 404:
        stop(f"Bundesbank has no figure for {flow}/{key} in this time. Its site shows the code of each series: https://www.bundesbank.de/en/statistics/time-series-databases", EXIT_NOT_FOUND)
    if got.text.lstrip()[:1] in ("<", "{"):
        stop(f"Bundesbank returned a page instead of CSV: {got.said()}")
    lines = csv.DictReader(io.StringIO(got.text), delimiter=";")
    needs = ("BBK_ID", "TIME_PERIOD", "OBS_VALUE", "BBK_UNIT")
    if missing := [c for c in needs if c not in (lines.fieldnames or [])]:
        stop(f"Bundesbank returned a CSV without the column {', '.join(missing)}")
    rows = list(lines)
    if any(None in r or None in r.values() for r in rows):
        stop("Bundesbank returned a CSV with lines of different length: it may be cut off")
    asked = [part.split("+") if part else [] for part in key.split(".")]
    for r in rows:
        name, *parts = r["BBK_ID"].split(".")
        if name != flow or len(parts) != len(asked) or any(x and p not in x for p, x in zip(parts, asked)):
            stop(f"Bundesbank sent the series {r['BBK_ID']}, which nobody asked for ({flow}/{key}): nothing was saved")
    # Texts of a page each repeat in every line; they do not belong in the file.
    return [{"series": r["BBK_ID"], "TIME_PERIOD": r["TIME_PERIOD"], "OBS_VALUE": r["OBS_VALUE"], "unit": r["BBK_UNIT"], "unit_mult": r.get("BBK_UNIT_MULT"), "title": r.get("BBK_TITLE")} for r in rows], got


def base_rate_on(rows: list[Row], day: date) -> dict[str, Any]:
    """The Basiszinssatz of a day. It changes on 1 January and 1 July only (section 247 BGB), so the figure of a month holds for all its days."""
    months = {r["TIME_PERIOD"]: r["OBS_VALUE"] for r in rows}
    if any(period_of(m) != m or len(m) != 7 for m in months) or len(months) != len(rows) or any(r["unit"] != "% p.a." for r in rows):
        stop("Bundesbank sent something else than one Basiszinssatz a month")
    listed = sorted(m for m, v in months.items() if v.strip() not in ("", "."))
    here = f"{day:%Y-%m}"
    if not listed or here > listed[-1]:
        stop(f"the Bundesbank's series ends in {listed[-1] if listed else 'no month'}: the Basiszinssatz of {day.isoformat()} is not in it yet. The Bundesbank prints new rates here: {BASE_PAGE}", EXIT_NOT_FOUND)
    if here < listed[0]:
        stop(f"the series starts in {listed[0]}: before 2002 another rate applied (series BBIN1/M.DE.BBK.BBKBAS1.EUR.ME)", EXIT_NOT_FOUND)
    if here not in listed:
        stop(f"the Bundesbank's series has no figure for {here}: the rate cannot be told")
    changes = [m for before, m in zip(listed, listed[1:]) if months[before] != months[m]]
    if odd := [m for m in changes if m[5:] not in ("01", "07")]:
        stop(f"the Bundesbank's series changes in {', '.join(odd)}, but the law changes the rate on 1 January and 1 July only: nothing can be told")
    earlier, later = [m for m in changes if m <= here], [m for m in changes if m > here]
    out: dict[str, Any] = {"day": day.isoformat(), "rate": _number(months[here], "Bundesbank"), "unit": "percent a year", "rate_name": "Basiszinssatz (§ 247 BGB)",
                           "series_read": ".".join(BASE_RATE), "in_force_since": f"{earlier[-1] if earlier else listed[0]}-01", "next_change": f"{later[0]}-01" if later else None,
                           "adds": "interest for late payment is this rate plus the percentage points that § 288 BGB names; they are not added here"}
    if later:
        out["rate_after"] = _number(months[later[0]], "Bundesbank")
    else:
        out["next_change_note"] = f"no later change up to {listed[-1]}, the last month in the series"
    return out


def cmd_bbk_rate(a: argparse.Namespace) -> None:
    stats_national._not_ahead(a.on, stats_national._today("Europe/Berlin"))
    rows, got = _bbk(*BASE_RATE, None, None)
    _keep(a, f"bundesbank_basiszinssatz_{a.on.isoformat()}", to_csv(rows), got, base_rate_on(rows, a.on), len(rows), dataset=f"bundesbank:{'/'.join(BASE_RATE)}", page=BASE_PAGE, credit=BBK_CREDIT)


def cmd_bbk_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    m = re.fullmatch(r"(BB[A-Z0-9]+)[/.]([A-Z0-9_+.\-]*[A-Z0-9_][A-Z0-9_+.\-]*)", a.series.strip().upper())
    if not m:
        stop(f"{a.series!r} is no series of the Bundesbank: write DATASET/KEY, such as {'/'.join(BASE_RATE)}", EXIT_USAGE)
    flow, key = m.groups()
    rows, got = _bbk(flow, key, a.since, a.until)
    parts = [f"key part {n}" for n in range(1, key.count(".") + 2)]
    split = [{**r, **dict(zip(parts, r["series"].split(".")[1:]))} for r in rows]
    facts = check(split, "Bundesbank", series=["series"], wanted={p: v.split("+") for p, v in zip(parts, key.split(".")) if v}, since=a.since, until=a.until)
    save(a, f"bundesbank_{flow}_{key}_{a.since or ''}_{a.until or ''}", to_csv(rows), [got], facts, dataset=f"bundesbank:{flow}/{key}", title=rows[0]["title"],
         page="https://www.bundesbank.de/en/statistics/time-series-databases", credit=BBK_CREDIT)


# ---------------- US Federal Reserve ----------------

# Weekly averages that the Board offers ready made: the package, the column, the last weekday of the week, a name.
WEEKLY = {
    "prime": ("8e83f7f17c5cea4d190d85ae6737639f", "RIFSPBLP_N.WW", 2, "bank prime loan rate"),
    "treasury-1y": ("c3ec77dedd37c9aa112f71c9eba34b50", "RIFLGFCY01_N.WF", 4, "one-year constant maturity Treasury yield, average of a week"),
}


def _h15(package: str, column: str) -> tuple[list[Row], Answer]:
    got = fetch(H15, "Federal Reserve", params={"rel": "H15", "series": package, "lastobs": "", "from": "", "to": "", "filetype": "csv", "label": "include", "layout": "seriescolumn"},
                accept="text/csv", ttl_s=6 * 3600)
    lines = list(csv.reader(io.StringIO(got.text)))
    head = next((n for n, r in enumerate(lines) if r[:1] == ["Time Period"]), None)
    if head is None or column not in lines[head]:
        stop(f"Federal Reserve sent no table with {column}: {got.said() or 'the answer is empty'}")
    n = lines[head].index(column)
    if not any(r[:1] == ["Unit:"] and r[n:n + 1] == ["Percent:_Per_Year"] for r in lines[:head]):
        stop(f"Federal Reserve does not give {column} in percent a year")
    if any(len(r) != len(lines[head]) for r in lines[head:] if r):
        stop("Federal Reserve sent a table with lines that are cut off")
    return [{"series": column, "period": r[0], "value": r[n]} for r in lines[head + 1:] if r and r[n] not in ("", "ND", "NA", "NC")], got


def _week_end(day: date, weekday: int) -> date:
    """The last day of the week a day is in, for weeks that end on this weekday."""
    return day + timedelta(days=(weekday - day.weekday()) % 7)


def weekly_on(rows: list[Row], which: str, day: date) -> dict[str, Any]:
    _, column, weekday, name = WEEKLY[which]
    figures = {}
    for r in rows:
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", r["period"]) or date.fromisoformat(r["period"]).weekday() != weekday or r["period"] in figures:
            stop(f"Federal Reserve sent {r['period']!r} as the end of a week")
        figures[r["period"]] = _number(r["value"], "Federal Reserve")
    if not figures:
        stop("Federal Reserve sent no figures", EXIT_NOT_FOUND)
    # For judgments the law takes the calendar week before; that week ends on a Saturday and its last figure is of the Friday.
    end = _week_end(day, weekday) if which == "prime" else day - timedelta(days=(day.weekday() + 1) % 7 + 2)
    first, last = min(figures), max(figures)
    if end.isoformat() not in figures:
        where = f"it goes from {first} to {last}" if not first < end.isoformat() < last else "this week is missing"
        stop(f"the Federal Reserve's list has no average for the week that ended on {end.isoformat()}: {where}. New weeks come a few days later: https://www.federalreserve.gov/releases/h15/", EXIT_NOT_FOUND)
    rate = figures[end.isoformat()]
    out: dict[str, Any] = {"day": day.isoformat(), "rate": rate, "unit": "percent a year", "rate_name": name, "series_read": f"H15/{column}", "week_ending": end.isoformat()}
    if which == "prime":
        # Banks move the rate by quarters of a point, so a week with one change has an average between two quarters. With two changes it can
        # fall on a quarter, but then it differs from both weeks around it.
        near = [figures.get((end + timedelta(days=d)).isoformat()) for d in (-7, 7)]
        if rate * 4 != int(rate * 4) or None not in near and rate not in near:
            stop(f"the prime rate changed in the week that ended on {end.isoformat()}: the average is {rate} %, the week before {near[0]} %, the week after {near[1]} %. "
                 f"The Fed's file has averages only, so the rate of {day.isoformat()} cannot be told: https://www.federalreserve.gov/releases/h15/ shows single days", EXIT_NOT_FOUND)
        out["reads"] = "the average of the week from Thursday to Wednesday; a whole quarter of a point, so the rate was the same on all its days"
    else:
        out["reads"] = f"the average of the calendar week before {day.isoformat()}, which is what 28 U.S.C. 1961(a) names when a judgment is entered on that day"
    return out


def funds_on(j: Any, day: date) -> dict[str, Any]:
    listed = j.get("refRates") if isinstance(j, dict) else None
    if not isinstance(listed, list) or not all(isinstance(r, dict) and r.get("type") == "EFFR" and re.fullmatch(r"\d{4}-\d\d-\d\d", str(r.get("effectiveDate"))) for r in listed):
        stop(f"New York Fed sent something else than the federal funds rate: {str(j)[:200]}")
    dated = {date.fromisoformat(r["effectiveDate"]): r for r in listed if isinstance(r.get("percentRate"), (int, float))}
    if (r := dated.get(day)) is None:
        before, after = [d for d in dated if d < day], [d for d in dated if d > day]
        said = [f"the last one before is of {stats_national._named(max(before))}: {dated[max(before)]['percentRate']}" if before else "there is none in the two weeks before",
                f"the first one after is of {stats_national._named(min(after))}: {dated[min(after)]['percentRate']}" if after else "there is none after it yet"]
        stop(f"the New York Fed published no federal funds rate for {stats_national._named(day)}; {'; '.join(said)}. The contract or the law says which day counts: ask again with that day", EXIT_NOT_FOUND)
    low, high = r.get("targetRateFrom"), r.get("targetRateTo")
    out = {"day": day.isoformat(), "rate": r["percentRate"], "unit": "percent a year", "rate_name": "effective federal funds rate", "series_read": "EFFR",
           "target_of_the_fed": f"{low} to {high}" if low is not None and high is not None else low}
    if r.get("revisionIndicator"):
        out["revised"] = r["revisionIndicator"]
    return out


def cmd_fed_rate(a: argparse.Namespace) -> None:
    today = stats_national._today("America/New_York")
    stats_national._not_ahead(a.on, today)
    if a.rate == "funds":
        got = fetch(NYFED, "New York Fed", params={"startDate": (a.on - timedelta(days=14)).isoformat(), "endDate": min(a.on + timedelta(days=14), today).isoformat()}, may_fail=(400,))
        if got.status == 400:
            stop(f"New York Fed refused the question: {got.said()}", EXIT_NOT_FOUND)
        j = parse_json(got.body, "New York Fed", tool=TOOL)
        found = funds_on(j, a.on)
        _keep(a, f"fed_funds_{a.on.isoformat()}", to_csv([{k: v for k, v in r.items()} for r in j["refRates"]]), got, found, len(j["refRates"]), dataset="newyorkfed:EFFR",
              page="https://www.newyorkfed.org/markets/reference-rates/effr", credit=NYFED_CREDIT)
        return
    package, column, _, _ = WEEKLY[a.rate]
    rows, got = _h15(package, column)
    _keep(a, f"fed_{a.rate}_{a.on.isoformat()}", to_csv(rows), got, weekly_on(rows, a.rate, a.on), len(rows), dataset=f"fed:H15/{column}",
          page="https://www.federalreserve.gov/datadownload/Choose.aspx?rel=H15", credit=H15_CREDIT)


def add_parsers(top: Any) -> None:
    def on(sub: Any, help_: str, fn: Any, rates: list[str] | None = None, about: str = "") -> None:
        p = sub.add_parser("rate", help=help_)
        p.add_argument("--on", type=day_arg, required=True, help="Day, YYYY-MM-DD")
        if rates:
            p.add_argument("--rate", choices=rates, default=rates[0], help=about)
        add_out(p)
        p.set_defaults(fn=fn)

    def data(sub: Any, what: str, fn: Any) -> None:
        p = sub.add_parser("data", help="One series as CSV")
        p.add_argument("series", help=what)
        add_period(p)
        add_out(p)
        p.set_defaults(fn=fn)

    bde = top.add_parser("bde", help="Banco de España: legal interest and mortgage reference rates of a day, other series").add_subparsers(dest="cmd", required=True)
    on(bde, "Legal interest, late-payment interest or a mortgage reference rate in Spain on a day", cmd_bde_rate, [*LEGAL, *LOANS],
       "; ".join([*(f"{k}: {v[1]}" for k, v in LEGAL.items()), *(f"{k}: {v[1]}" for k, v in LOANS.items())]))
    data(bde, f"Code, e.g. D_1NBAF472 (Euríbor a un año, by month) or D_DNBAF172 (by day). Codes: {BDE_PAGE}", cmd_bde_data)
    bbk = top.add_parser("bundesbank", help="Deutsche Bundesbank: Basiszinssatz of a day, other series").add_subparsers(dest="cmd", required=True)
    on(bbk, "Basiszinssatz (section 247 BGB) on a day, from 2002", cmd_bbk_rate)
    data(bbk, f"DATASET/KEY, e.g. {'/'.join(BASE_RATE)}", cmd_bbk_data)
    fed = top.add_parser("fed", help="US Federal Reserve: federal funds rate, prime rate and the Treasury yield for judgments, by day").add_subparsers(dest="cmd", required=True)
    on(fed, "A US interest rate on a day", cmd_fed_rate, ["funds", *WEEKLY],
       "funds: effective federal funds rate of the day; prime: bank prime rate; treasury-1y: one-year Treasury yield of the calendar week before the day, for interest on federal judgments")
