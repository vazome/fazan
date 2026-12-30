"""Figures of the US Census Bureau for `fazan stats`: the census, the American Community Survey, and the economic and poverty series.

The lists of datasets, tables and variables are open. The figures need a free key, which the Bureau wants in the address:
https://www.census.gov/data/developers/guidance/api-user-guide.html (read 29 December 2026).
"""
from __future__ import annotations

import argparse
from datetime import date
import re
from typing import Any
from urllib.parse import urlencode

from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_USAGE, info, parse_json
from fazan._stats import TOOL, Answer, Row, add_out, add_period, add_search, check, code_of, days, fetch, in_order, key_of, limit_arg, matches, save, show, stop, to_csv, words, year_arg

BASE = "https://api.census.gov/data"
WHO = "US Census Bureau"
KEY = "CENSUS_API_KEY"
GET_KEY = "Free: ask for one at https://api.census.gov/data/key_signup.html and open the link in the email that comes"
NOTICE = "This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau."
CREDIT = (f"Source: U.S. Census Bureau. {NOTICE} Do not use the figures to identify a person, household or business, alone or with other data; "
          "do not change them and still name the Bureau as the source. https://www.census.gov/data/developers/about/terms-of-service.html")
MOST = 50  # variables in one question

# https://www.census.gov/data/developers/data-sets/acs-1year/notes-on-acs-estimate-and-annotation-values.html
SPECIAL = {
    "9": "too few cases in this area to show it",
    "8": "not applicable or not available",
    "6": "could not be computed: too few cases, or the median lies in an open-ended interval or has a margin of error larger than itself",
    "5": "not needed: the figure is set to an official count or estimate, so it has no sampling error",
    "3": "could not be computed: the median lies in an open-ended interval",
    "2": "could not be computed: too few cases",
}
EXACT = SPECIAL["5"]
STATES = {f"{n:02d}" for n in range(1, 57)} - {"03", "07", "14", "43", "52"}  # the 50 states and the District of Columbia


def number(sent: Any, mark: Any = None) -> tuple[str, str]:
    """A figure as text and why there is none. The Bureau writes -666666666 and the like where it has no figure."""
    text, mark = str(sent if sent is not None else "").strip(), str(mark if mark is not None else "").strip()
    if not text:
        return "", "the Bureau sent no value"
    if code := re.fullmatch(r"-(\d)\1{8}(?:\.0*)?", text):
        return "", SPECIAL.get(code[1], f"the Bureau sent {text}, one of its codes for no value")
    if not re.fullmatch(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", text):
        return "", f"the Bureau sent {text!r} in place of a number"
    if re.fullmatch(r"[\d,.]+[-+]", mark):
        return "", f"the median lies in an open-ended interval: the Bureau prints {mark}"
    if mark and not float(text):
        return "", f"withheld or not published: the Bureau marks it {mark}"
    return text, ""


def _open(path: str, nothing: str) -> Any:
    """A list that needs no key."""
    got = fetch(f"{BASE}/{path}", WHO, ttl_s=86400, may_fail=(404,))
    if got.status == 404:
        stop(nothing, EXIT_NOT_FOUND)
    return parse_json(got.body, WHO, tool=TOOL)


def _sets(vintage: str) -> list[Row]:
    j = _open(f"{vintage}.json", f"the {WHO} lists no datasets for {vintage}")
    if not isinstance(j, dict) or not j.get("dataset"):
        stop(f"the {WHO} sent an unexpected list of datasets: {str(j)[:200]}")
    return j["dataset"]


def _ref(d: Row) -> str:
    return "/".join([*([str(d["c_vintage"])] if d.get("c_vintage") else []), *d["c_dataset"]])


def dataset(text: str) -> tuple[str, Row]:
    """The name of a dataset and its entry in the Bureau's list. Records of single persons are no figures, and are refused."""
    ref = text.strip().strip("/")
    if not re.fullmatch(r"(?:\d{4}|timeseries)(?:/[A-Za-z0-9_-]+)+", ref):
        stop(f"{text!r} is no dataset: write it as `fazan stats census search` prints it, such as 2023/acs/acs5 or timeseries/poverty/saipe", EXIT_USAGE)
    sets = {_ref(d): d for d in _sets(ref.split("/")[0])}
    about = sets.get(code_of(ref, sets, f"the datasets of the {WHO}") or "")
    if about is None:
        stop(f"the {WHO} has no dataset {ref}: `fazan stats census search` finds one", EXIT_NOT_FOUND)
    if about.get("c_isMicrodata"):
        stop(f"{ref} holds the answers of single persons and households, which are no figures: Fazan does not read it", EXIT_USAGE)
    return _ref(about), about


def cmd_search(a: argparse.Namespace) -> None:
    query, year = " ".join(a.query), a.year or str(date.today().year - 2)
    found = [d for v in (year, "timeseries") for d in _sets(v) if not d.get("c_isMicrodata")]
    named = [d for d in found if matches(query, _ref(d), d.get("title") or "")]
    noted = [d for d in found if d not in named and matches(query, _ref(d), d.get("title") or "", d.get("description") or "")]
    info(f"searched the datasets of {year} and the time series; --year takes another year", tool=TOOL)
    show([{"dataset": _ref(d), "title": d.get("title"), "found_in": "title" if d in named else "description"} for d in named + noted], a.limit,
         f"{query!r} among the {len(found)} datasets of {year} and the time series")


def cmd_tables(a: argparse.Namespace) -> None:
    ref, _ = dataset(a.dataset)
    groups = _open(f"{ref}/groups.json", f"the {WHO} lists no tables for {ref}").get("groups") or []
    if not groups:
        stop(f"{ref} has no tables: `fazan stats census variables {ref}` lists its variables", EXIT_NOT_FOUND)
    query = " ".join(a.grep)
    show([{"table": g["name"], "title": g.get("description"), "of": (g.get("universe") or g.get("universe ") or None)} for g in sorted(groups, key=lambda g: g["name"])
          if matches(query, g["name"], g.get("description") or "")], a.limit, f"{query!r} among the {len(groups)} tables of {ref}")


def label(text: Any) -> str:
    """Estimate!!Total:!!Male: as Estimate > Total > Male."""
    return " > ".join(p.strip().rstrip(":") for p in str(text or "").split("!!") if p.strip())


def cmd_variables(a: argparse.Namespace) -> None:
    ref, _ = dataset(a.dataset)
    if a.table:
        listed = _open(f"{ref}/groups/{a.table.strip().upper()}.json", f"{ref} has no table {a.table}: `fazan stats census tables {ref}` finds one")
    elif _open(f"{ref}/groups.json", f"the {WHO} lists no tables for {ref}").get("groups"):
        stop(f"{ref} has tables: find one with `fazan stats census tables {ref} WORDS` and name it with --table", EXIT_USAGE)
    else:
        listed = _open(f"{ref}/variables.json", f"the {WHO} lists no variables for {ref}")
    known = listed.get("variables") or {}
    query = " ".join(a.grep)
    beside = {x for v in known.values() for x in (v.get("attributes") or "").split(",")}
    show([{"variable": n, "label": label(v.get("label")), "table": v.get("concept")} for n, v in sorted(known.items())
          if n not in beside and n not in ("for", "in", "ucgid", "GEO_ID", "NAME") and not re.match(r"(?:Annotation of|(?:Percent )?Margin of Error)", v.get("label") or "")
          and matches(query, n, label(v.get("label")), v.get("concept") or "")], a.limit, f"{query!r} among the variables of {a.table or ref}")


def cmd_areas(a: argparse.Namespace) -> None:
    ref, _ = dataset(a.dataset)
    levels = _open(f"{ref}/geography.json", f"the {WHO} lists no kinds of area for {ref}").get("fips") or []
    show([{"for": f"{g['name']}:CODE", "in": [f"{r}:CODE" for r in g.get("requires") or []], "as_of": g.get("referenceDate")} for g in levels], a.limit, f"kinds of area in {ref}")


def _place(text: str, option: str) -> tuple[str, list[str]]:
    level, colon, codes = text.partition(":")
    if not colon or not level.strip():
        stop(f"{option} must be a kind of area and its codes, such as state:06, county:001,003 or us:1, got {text!r}", EXIT_USAGE)
    asked = words(codes, option)
    if bad := [c for c in asked if not re.fullmatch(r"\*|[0-9A-Z]+", c)]:
        stop(f"{option}: {', '.join(bad)} is no code of an area; `*` takes all", EXIT_USAGE)
    return level.strip(), ["*"] if "*" in asked else asked


def _beside(ref: str, name: str, about: Row) -> tuple[str, str, str]:
    """The names of the mark of a figure, of its margin of error, and of the mark of that margin; "" where there is none."""
    has = [x for x in (about.get("attributes") or "").split(",") if x]
    mark = next((x for x in has if x in (f"{name}A", f"{name}_F")), "")
    margin = f"{name[:-1]}M" if name.endswith("E") and f"{name[:-1]}M" in has else ""
    if not margin and (other := f"{name[:-1]}M" if "/acs/" in f"/{ref}/" and name.endswith("E") else re.sub(r"_PT$", "_MOE", name)) != name:
        margin = other if fetch(f"{BASE}/{ref}/variables/{other}.json", WHO, ttl_s=86400, may_fail=(404,)).status == 200 else ""
    return mark, margin, f"{margin}A" if f"{margin}A" in has else ""


def ask(ref: str, asked: list[tuple[str, str]], key: str) -> Answer:
    """The question with the key. The answer has the address without it."""
    got = fetch(f"{BASE}/{ref}", WHO, params=asked, accept="*/*", secret={"key": key}, ttl_s=0, may_fail=(204, 301, 302, 303, 307, 308, 400, 404), no_wait_429=True)
    got = Answer(got.status, got.body, got.retrieved_at, f"{BASE}/{ref}?{urlencode(asked, safe=',:*')}")
    if 300 <= got.status < 400 or got.text.lstrip().startswith("<") and "key" in got.said().lower():
        stop(f"the {WHO} did not accept the key in {KEY}, or the key is not active yet. {GET_KEY}", EXIT_CREDS)
    return got


def table(got: Answer, needs: list[str]) -> list[Row]:
    if got.status == 204:
        stop(f"the {WHO} has nothing for this question: an area or a filter that the dataset does not have", EXIT_NOT_FOUND)
    if got.status != 200:
        stop(f"the {WHO} refused the question (HTTP {got.status}): {got.said()}", EXIT_NOT_FOUND if got.status == 404 else EXIT_USAGE)
    j = parse_json(got.body, WHO, tool=TOOL)
    if not isinstance(j, list) or not j or not all(isinstance(r, list) and len(r) == len(j[0]) for r in j):
        stop(f"the {WHO} sent no whole table: {got.said()}")
    if missing := [n for n in needs if n not in j[0]]:
        stop(f"the {WHO} sent an answer without {', '.join(missing)}: nothing was saved")
    return [dict(zip(j[0], r)) for r in j[1:]]


def cmd_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    names = words(a.variables, "the list of variables")
    if bad := [n for n in names if not re.fullmatch(r"[A-Za-z0-9_]+", n)]:
        stop(f"{', '.join(bad)} is no variable: `fazan stats census variables` finds one", EXIT_USAGE)
    places = [_place(a.area, "--for"), *(_place(x, "--in") for x in a.inside or [])] if a.area else []
    if a.inside and not a.area:
        stop("--in goes with --for, such as --for county:001 --in state:06", EXIT_USAGE)
    filters: dict[str, list[str]] = {}
    for f in a.filter or []:
        name, eq, values = f.partition("=")
        if not eq or not re.fullmatch(r"[A-Za-z0-9_]+", name.strip()) or name.strip().lower() in ("key", "get", "for", "in", "time", "ucgid"):
            stop(f"--filter must be VARIABLE=VALUE[,VALUE], got {f!r}. Areas go in --for and --in, years in --since and --until", EXIT_USAGE)
        if name.strip() in filters:
            stop(f"--filter {name} is given twice: write {name}=A,B", EXIT_USAGE)
        filters[name.strip()] = words(values, f"--filter {name}")
    key = key_of(KEY, WHO, GET_KEY)
    ref, entry = dataset(a.dataset)
    series = ref.startswith("timeseries/")
    if not series and (a.since or a.until):
        stop(f"{ref} has the figures of one edition: leave out --since and --until, and choose the edition by the year in its name", EXIT_USAGE)
    if series and not a.since:
        stop(f"{ref} runs over many years: give --since, and --until for the last one", EXIT_USAGE)
    if not series and not places:
        stop(f"give the area with --for, such as --for us:1 or --for state:06; `fazan stats census areas {ref}` lists the kinds of area", EXIT_USAGE)
    about = {n: _open(f"{ref}/variables/{n}.json", f"{ref} has no variable {n}: `fazan stats census variables {ref}` finds one") for n in names}
    beside = {n: _beside(ref, n, about[n]) for n in names}
    want = list(dict.fromkeys(x for n in names for x in (n, *beside[n]) if x))
    if len(want) >= MOST:
        stop(f"the {WHO} gives at most {MOST} columns in one answer, and these figures with their margins and marks are {len(want)}: ask in parts", EXIT_USAGE)
    rest = [*([("for", f"{places[0][0]}:{','.join(places[0][1])}")] if places else []), *(("in", f"{level}:{','.join(codes)}") for level, codes in places[1:]),
            *((n, v) for n, values in filters.items() for v in values)]
    if series:
        rest.append(("time", f"from {a.since} to {a.until}" if a.until else f"from {a.since}"))
    got = ask(ref, [("get", ",".join(["NAME", *want])), *rest], key)
    if got.status == 400 and "'NAME'" in got.text:  # some datasets have no names of areas
        got = ask(ref, [("get", ",".join(want)), *rest], key)
    raw = table(got, [*want, *(level for level, _ in places), *filters, *(["time"] if series else [])])

    years = re.search(r"/acs/acs([35])(?:/|$)", ref)
    edition = ref.split("/")[0]
    covers = f"{int(edition) - int(years[1]) + 1}-{edition}" if years else edition
    others = [c for c in (raw[0] if raw else {}) if c not in want and c not in ("NAME", "time")]
    rows: list[Row] = []
    for r in raw:
        for n in names:
            mark, margin, margin_mark = beside[n]
            row = {"variable": n, "label": label(about[n].get("label")), "table": about[n].get("concept"), "area": r.get("NAME"), **{c: r[c] for c in others},
                   "period": r["time"] if series else covers}
            row["value"], row["no_value_because"] = number(r[n], r.get(mark))
            if about[n].get("predicateType") == "string" and r[n] is not None:
                row["value"], row["no_value_because"] = r[n], ""
            row["margin_of_error"], row["no_margin_because"] = number(r[margin], r.get(margin_mark)) if margin else ("", "")
            rows.append({**row, "as_sent": r[n], "margin_as_sent": r.get(margin) if margin else None, "mark": r.get(mark), "margin_mark": r.get(margin_mark)})
    if raw and not any(r["value"] for r in rows):
        stop(f"the {WHO} has no figure for this question: {'; '.join(dict.fromkeys(r['no_value_because'] for r in rows))}", EXIT_NOT_FOUND)
    wanted = {"variable": names, **{level: codes for level, codes in places if codes != ["*"]}, **{n: v for n, v in filters.items() if "*" not in v}}
    if series and (odd := next((r["period"] for r in rows if days(str(r["period"])) is None), None)):
        stop(f"the {WHO} sent a period that Fazan cannot read: {odd!r}")
    facts = check([{**r, "edition": r["period"] if series else edition} for r in rows], WHO, series=["variable", *others], wanted=wanted, period="edition", value="value",
                  since=a.since, until=a.until)
    if not series:
        facts["first_period"] = facts["last_period"] = covers
    notes = facts["notes"]
    notes += [f"{r['variable']} {r['area'] or ''}: {r['no_value_because']}" for r in rows if r["no_value_because"]][:5]
    if no_margin := [r for r in rows if r["value"] and beside[r["variable"]][1] and not r["margin_of_error"] and r["no_margin_because"] != EXACT]:
        notes.append(f"{len(no_margin)} figures have no margin of error, the first {no_margin[0]['variable']} {no_margin[0]['area'] or ''}: {no_margin[0]['no_margin_because']}")
    if "/acs/" in f"/{ref}/" and (bare := [n for n in names if not beside[n][1] and about[n].get("predicateType") != "string"]):
        notes.append(f"no margin of error found for {', '.join(bare)}: these are figures of a sample, so do not quote them as exact")
    for level, codes in places:
        if codes == ["*"] and not (level == "state" and STATES <= {r[level] for r in raw}) and level != "us":
            notes.append(f"every {level} was asked for, and the {WHO} leaves out those for which it has no figures without saying so"
                         + (" (one-year figures exist only for areas with 65,000 people or more)" if re.search(r"/acs/acs1(?:/|$)", ref) else ""))
    facts["complete"] = not notes
    more: dict[str, Any] = {"areas": len({tuple(r[level] for level, _ in places) for r in raw})} if places else {}
    if any(r["margin_of_error"] for r in rows):
        more["margin_of_error"] = "of a sample or a model, at 90 percent confidence: from value minus margin_of_error to value plus margin_of_error"
    if years:
        more["covers"] = f"{covers}: answers collected over {years[1]} years, no figure of the year {edition}"
        info(f"these figures cover {covers} together: they are not the figures of {edition}", tool=TOOL)
    tables = list(dict.fromkeys(str(about[n].get("concept") or "") for n in names))
    save(a, f"census_{ref}_{'_'.join(names)}_{a.area or ''}_{'_'.join(a.inside or [])}_{'_'.join(a.filter or [])}_{a.since or ''}_{a.until or ''}", to_csv(rows), [got], facts,
         dataset=f"census:{ref}", title=entry.get("title"), tables=[t for t in tables if t], variables={n: label(about[n].get("label")) for n in names}, **more,
         as_of=covers if not series else None, changed="rows and columns are turned, and codes such as -666666666 are left empty; as_sent has what the Bureau sent",
         page=entry.get("c_documentationLink") or f"{BASE}/{ref}.html", credit=CREDIT)


def add_parsers(top: Any) -> None:
    sub = top.add_parser("census", help=f"US Census Bureau: census, American Community Survey, poverty, trade; figures need a free key in {KEY}",
                         description=NOTICE).add_subparsers(dest="cmd", required=True)
    p = add_search(sub, "search", "Find a dataset by the words of its title or description")
    p.add_argument("--year", type=year_arg, help="Edition (default: two years ago); the time series are always searched")
    p.set_defaults(fn=cmd_search)
    for name, help_, fn in (("tables", "Find a table of a dataset by the words of its title", cmd_tables), ("variables", "The variables of a table, with what they mean", cmd_variables)):
        p = sub.add_parser(name, help=help_)
        p.add_argument("dataset", help="Dataset as `search` prints it, e.g. 2023/acs/acs5")
        p.add_argument("grep", nargs="*", help="Only those with these words")
        if name == "variables":
            p.add_argument("--table", help="Table as `tables` prints it, e.g. B19013")
        p.add_argument("--limit", type=limit_arg, default=40)
        p.set_defaults(fn=fn)
    p = sub.add_parser("areas", help="The kinds of area of a dataset, for --for and --in")
    p.add_argument("dataset", help="Dataset as `search` prints it")
    p.add_argument("--limit", type=limit_arg, default=100)
    p.set_defaults(fn=cmd_areas)
    p = sub.add_parser("data", help="Figures as CSV, each with what it means and its margin of error", description=NOTICE)
    p.add_argument("dataset", help="Dataset as `search` prints it, e.g. 2023/acs/acs5")
    p.add_argument("variables", help="Variable or comma list, e.g. B19013_001E (median household income). The margin of error is included automatically")
    p.add_argument("--for", dest="area", help="Kind of area and codes: us:1, state:06,36, county:001; `*` for all")
    p.add_argument("--in", dest="inside", action="append", help="The area around it, e.g. state:06 for a county (repeatable)")
    p.add_argument("--filter", action="append", help="VARIABLE=VALUE[,VALUE], e.g. NAICS2017=22 (repeatable)")
    add_period(p)
    add_out(p)
    p.set_defaults(fn=cmd_data)
