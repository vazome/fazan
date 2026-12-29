"""World Bank and ILO statistics for `fazan stats`."""
from __future__ import annotations

import argparse
from datetime import date
import re
from typing import Any

from fazan._http import EXIT_NOT_FOUND, EXIT_USAGE, parse_json
from fazan._stats import TOOL, Answer, Row, add_out, add_search, check, code_of, days, fetch, in_order, matches, read_csv, save, show, stop, to_csv, words, year_arg

WB = "https://api.worldbank.org/v2/"
WB_CREDIT = "Source: World Bank, CC BY 4.0 unless the indicator says otherwise. Say what you changed. https://datacatalog.worldbank.org/public-licenses"
ILO = "https://rplumber.ilo.org/"
ILO_TOC = ILO + "metadata/toc/indicator"
ILO_CREDIT = "Source: ILO, ILOSTAT, CC BY 4.0 for data published since 3 May 2023. https://www.ilo.org/rights-and-permissions"


def add_years(p: argparse.ArgumentParser) -> None:
    p.add_argument("--since", type=year_arg, help="First year")
    p.add_argument("--until", type=year_arg, help="Last year")


# ---------------- World Bank ----------------

def _wb(path: str, params: dict[str, Any], what: str, ttl_s: int) -> tuple[list[Row], dict[str, Any], list[Answer]]:
    """All pages of a World Bank answer. It reports a wrong code with HTTP 200 and a message."""
    rows: list[Row] = []
    got: list[Answer] = []
    while True:
        page = len(got) + 1
        a = fetch(WB + path, "World Bank", params={"format": "json", "per_page": 2000, **params, "page": page}, ttl_s=ttl_s)
        j = parse_json(a.body, "World Bank", tool=TOOL)
        if not isinstance(j, list) or not j or not isinstance(j[0], dict):
            stop(f"World Bank sent an unexpected answer for {what}: {str(j)[:200]}")
        if "message" in j[0]:
            stop(f"World Bank does not know {what}: {'; '.join(str(m.get('value')) for m in j[0]['message'])}", EXIT_NOT_FOUND)
        got.append(a)
        rows += (j[1] if len(j) > 1 else None) or []
        if page >= int(j[0].get("pages") or 0):
            break
    if len(rows) != int(j[0].get("total") or 0):
        stop(f"World Bank announced {j[0].get('total')} rows for {what} and sent {len(rows)}: nothing was saved")
    return rows, j[0], got


def cmd_wb_search(a: argparse.Namespace) -> None:
    query = " ".join(a.query)
    rows, _, _ = _wb("indicator", {"source": a.source}, f"source {a.source}", 7 * 86400)
    named = [r for r in rows if matches(query, r["id"], r["name"])]
    noted = [r for r in rows if r not in named and matches(query, r["id"], r["name"], r.get("sourceNote") or "")]
    show([{"code": r["id"], "title": r["name"], "database": r["source"]["value"], "found_in": "title" if r in named else "description"} for r in named + noted],
         a.limit, f"{query!r} among the {len(rows)} indicators of source {a.source}")


def _wb_areas(text: str) -> tuple[list[str], list[str], dict[str, str]]:
    """The ISO3 codes asked for, which of them are groups of countries, and the ISO3 code for each ISO2 code."""
    known, _, _ = _wb("country", {}, "the list of countries", 7 * 86400)
    if text.strip().lower() == "all":
        chosen = known
    else:
        by_code = {code: c for c in known for code in (c["id"], c["iso2Code"])}
        asked = {w: code_of(w, by_code, "the areas of the World Bank") for w in words(text, "--area")}
        if unknown := [w for w, code in asked.items() if code is None]:
            stop(f"World Bank has no area {', '.join(unknown)}: use ISO codes such as ESP, or WLD for the world", EXIT_USAGE)
        chosen = [by_code[code] for code in asked.values() if code]
    return list(dict.fromkeys(c["id"] for c in chosen)), [c["id"] for c in chosen if c["region"]["value"].strip() == "Aggregates"], {c["iso2Code"]: c["id"] for c in known}


def cmd_wb_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    code = a.indicator.strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]+", code):
        stop(f"{code!r} is no indicator code: `fazan stats worldbank search` finds one", EXIT_USAGE)
    areas, groups, iso3 = _wb_areas(a.area)
    about = _wb(f"indicator/{code}", {}, f"the indicator {code}", 86400)[0][0]
    span = {"date": f"{a.since or 1960}:{a.until or date.today().year}"} if a.since or a.until else {}
    raw, head, got = _wb(f"country/{'all' if a.area.strip().lower() == 'all' else ';'.join(areas)}/indicator/{code}", span, f"{code} for {a.area}", 3600)
    # For groups by income the World Bank leaves the ISO3 code empty.
    rows = [{"indicator": r["indicator"]["id"], "indicator_name": r["indicator"]["value"], "area": r["countryiso3code"] or iso3.get(r["country"]["id"], r["country"]["id"]),
             "area_name": r["country"]["value"], "period": r["date"], "value": r["value"], "unit": r.get("unit"), "status": r.get("obs_status")} for r in raw]
    facts = check(rows, "World Bank", series=["area"], wanted={"area": areas, "indicator": [about["id"]]}, period="period", value="value", since=a.since, until=a.until)
    if groups:
        facts["groups_of_countries"] = groups if len(groups) <= 5 else f"{len(groups)} of the areas"
    save(a, f"worldbank_{code}_{a.area}_{a.since or ''}_{a.until or ''}", to_csv(rows), got, facts, dataset=f"worldbank:{about['id']}", title=about["name"],
         database=about["source"]["value"], origin=about.get("sourceOrganization"), last_update=head.get("lastupdated"),
         page=f"https://data.worldbank.org/indicator/{about['id']}", credit=WB_CREDIT)


# ---------------- ILO ----------------

def _ilo_toc() -> list[Row]:
    got = fetch(ILO_TOC, "ILO", params={"lang": "en", "format": ".csv"}, accept="text/csv", ttl_s=86400)
    rows = read_csv(got, "ILO", ("id", "indicator", "indicator.label", "freq.label", "data.start", "data.end", "last.update"))
    if not rows:
        stop("ILO sent an empty list of indicators")
    return rows


def cmd_ilo_search(a: argparse.Namespace) -> None:
    query = " ".join(a.query)
    show([{"code": r["id"], "title": r["indicator.label"], "frequency": r["freq.label"], "start": r["data.start"], "end": r["data.end"], "last_update": r["last.update"]}
          for r in _ilo_toc() if matches(query, r["id"], r["indicator.label"], r["freq.label"])], a.limit, f"{query!r} among the ILO indicators")


def cmd_ilo_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    code, toc = a.code.strip().upper(), {r["id"]: r for r in _ilo_toc()}
    about = toc.get(code_of(a.code, toc, "the indicators of the ILO") or "")
    if about is None:
        stop(f"ILO has no indicator {code}: `fazan stats ilo search` finds one. The code ends in _A, _Q or _M (year, quarter, month)", EXIT_NOT_FOUND)
    wanted = {"ref_area": [w.upper() for w in words(a.area, "--area")]}
    for f in a.filter or []:
        name, eq, values = f.partition("=")
        name = name.strip().lower()
        if not eq or name not in ("sex", "classif1", "classif2", "source"):
            stop(f"--filter must be sex=, classif1=, classif2= or source= with one or more codes, got {f!r}", EXIT_USAGE)
        if name in wanted:
            stop(f"--filter {name} is given twice: write {name}=A,B", EXIT_USAGE)
        wanted[name] = words(values, f"--filter {name}")
    params = {"id": about["id"], "format": ".csv", "type": "both", "lang": "en", **{k: "+".join(v) for k, v in wanted.items()}}
    params |= {k: v for k, v in (("timefrom", a.since), ("timeto", a.until)) if v}
    got = fetch(ILO + "data/indicator/", "ILO", params=params, accept="text/csv", may_fail=(400, 404))
    if got.status != 200:
        stop(f"ILO refused the question (HTTP {got.status}): {got.said()}", EXIT_NOT_FOUND)
    # The ILO passes over a filter that the table does not have, and sends the whole table.
    rows = read_csv(got, "ILO", ("indicator", "time", "obs_value", *wanted))
    for r in rows:  # 2025Q3 and 2025M11 in the ILO's own writing
        r["period"] = re.sub(r"(?<=\d{4})(?=[QM])", "-", r["time"])
        if days(r["period"]) is None:
            stop(f"ILO sent a period that Fazan cannot read: {r['time']!r}")
    series = [c for c in ("ref_area", "source", "sex", "classif1", "classif2") if rows and c in rows[0]]
    facts = check(rows, "ILO", series=series, wanted={"indicator": [about["indicator"]], **wanted}, period="period", value="obs_value", since=a.since, until=a.until)
    if (ahead := days(facts["last_period"])[0].year) > date.today().year:
        facts["notes"].append(f"the figures go up to {ahead}: those for years to come are estimates of the ILO, and nobody has counted them")
        facts["complete"] = False
    save(a, f"ilo_{about['id']}_{a.area}_{'_'.join(a.filter or [])}_{a.since or ''}_{a.until or ''}", to_csv(rows), [got], facts, dataset=f"ilo:{about['id']}",
         title=about["indicator.label"], last_update=about["last.update"], page="https://ilostat.ilo.org/data/", credit=ILO_CREDIT)


def add_parsers(top: Any) -> None:
    wb = top.add_parser("worldbank", help="World Bank indicators by country and year").add_subparsers(dest="cmd", required=True)
    p = add_search(wb, "search", "Find an indicator by the words of its title or description (list kept for a week)")
    p.add_argument("--source", type=int, default=2, help="Number of the World Bank database (2: World Development Indicators)")
    p.set_defaults(fn=cmd_wb_search)
    p = wb.add_parser("data", help="Figures of one indicator as CSV")
    p.add_argument("indicator", help="Indicator code, e.g. FP.CPI.TOTL.ZG")
    p.add_argument("--area", required=True, help="ISO codes, e.g. ESP,FRA; WLD is the world; `all` for every country and group")
    add_years(p)
    add_out(p)
    p.set_defaults(fn=cmd_wb_data)

    ilo = top.add_parser("ilo", help="ILO labour statistics (ILOSTAT)").add_subparsers(dest="cmd", required=True)
    add_search(ilo, "search", "Find an indicator by the words of its title (list kept for a day)").set_defaults(fn=cmd_ilo_search)
    p = ilo.add_parser("data", help="Figures of one indicator as CSV")
    p.add_argument("code", help="Indicator code with its frequency, e.g. UNE_DEAP_SEX_AGE_RT_A")
    p.add_argument("--area", required=True, help="ISO3 codes, e.g. ESP,FRA")
    p.add_argument("--filter", action="append", help="sex=, classif1=, classif2= or source= with codes, e.g. sex=SEX_T (repeatable)")
    add_years(p)
    add_out(p)
    p.set_defaults(fn=cmd_ilo_data)
