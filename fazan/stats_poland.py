"""Statistics Poland for `fazan stats dbw`: its Knowledge Databases (DBW), with the price index for indexation and wages by voivodeship."""
from __future__ import annotations

import argparse
from collections import Counter
import re
from typing import Any

from fazan._http import EXIT_NOT_FOUND, EXIT_USAGE, info, parse_json
from fazan._stats import TOOL, Answer, Row, add_search, days, fetch, in_order, matches, show, stop
from fazan.stats_cube import Cube, Dim, add_table_commands, choose, finish, show_dims

DBW = "https://api-dbw.stat.gov.pl/api/"  # described at https://api-dbw.stat.gov.pl/apidocs/
WHO = "Statistics Poland"
CREDIT = "Source: Statistics Poland (GUS), Knowledge Databases (DBW), CC BY 4.0: say what you changed. https://api-dbw.stat.gov.pl/apidocs/"
PAGE = "https://dbw.stat.gov.pl/en/baza-danych"
QUOTA = (100, 900.0)  # what the office allows without a key: 100 requests in 15 minutes
MOST_PERIODS = 40  # the office gives one period in one answer
SIZE = 5000
MEASURE = "Measure"
# The office's number of each plain period. Its other numbers are for figures added up from January, for several years together and the like.
KINDS: dict[str, tuple[str, dict[int, str]]] = {
    "month": ("Month", {246 + n: f"{n:02d}" for n in range(1, 13)}),
    "quarter": ("Quarter", {269 + n: f"Q{n}" for n in range(1, 5)}),
    "half-year": ("Half-year", {278: "H1", 279: "H2"}),
    "year": ("Year", {282: ""}),
}
NOT_GIVEN, CONFIDENTIAL = 38, 601  # "data not available, classified or purposeless" and "confidential data", in the lists of the office
NOTHING_TO_SAY = {253, 43, 36}  # "not applicable" in each of its three lists of marks


def _ask(path: str, params: dict[str, Any], ttl_s: int, may_fail: tuple[int, ...] = ()) -> tuple[Any, Answer]:
    got = fetch(DBW + path, WHO, params={**params, "lang": "en"}, ttl_s=ttl_s, may_fail=may_fail, quota=QUOTA)
    return (parse_json(got.body, WHO, tool=TOOL) if got.status == 200 else None), got


def _pages(path: str, params: dict[str, Any], ttl_s: int) -> tuple[list[Row], list[Answer]]:
    """All rows of a list in pages. `page-count` is the number of the last page, counted from 0. No rows: the office has nothing for the question."""
    rows: list[Row] = []
    got: list[Answer] = []
    while True:
        j, one = _ask(path, {**params, "ile-na-stronie": SIZE, "numer-strony": len(got)}, ttl_s, (404,))
        if j is None:
            if rows and len(rows) % SIZE:
                stop(f"{WHO} did not send page {len(got) + 1} of its answer: nothing was saved")
            return rows, got
        if not isinstance(j, dict) or not isinstance(j.get("data"), list) or not isinstance(j.get("page-count"), int) or j.get("page-number") != len(got):
            stop(f"{WHO} sent an unexpected answer: {str(j)[:200]}")
        rows += j["data"]
        got.append(one)
        if len(got) > j["page-count"]:
            return rows, got
        if len(j["data"]) != SIZE:
            stop(f"{WHO} sent page {len(got)} of {j['page-count'] + 1} with {len(j['data'])} rows instead of {SIZE}: the answer is cut")
        if len(got) >= 20:
            stop("the answer has more than 20 pages: this table is too large for one question", EXIT_USAGE)


def _dictionary(name: str, key: str) -> dict[int, Row]:
    j, _ = _ask(f"dictionaries/{name}", {"page": 1, "page-size": SIZE}, 7 * 86400)
    rows = j.get("data") if isinstance(j, dict) else None
    if not rows or j.get("page-count") != 1 or not all(isinstance(r, dict) and key in r for r in rows):
        stop(f"{WHO} sent a list of codes that Fazan cannot read: {str(j)[:200]}")
    return {r[key]: r for r in rows}


def _tables() -> dict[str, Row]:
    """Every variable with each of its sections, and the kinds of period that Fazan reads."""
    rows, _ = _pages("variable/variable-section-periods", {}, 86400)
    found: dict[str, Row] = {}
    try:
        for r in rows:
            t = found.setdefault(f"{r['id-zmienna']}/{r['id-przekroj']}", {"title": r["nazwa-zmienna"], "section": r["nazwa-przekroj"], "periods": []})
            for kind, (_, numbers) in KINDS.items():
                if r["id-okres"] in numbers and kind not in t["periods"]:
                    t["periods"].append(kind)
    except (KeyError, TypeError):
        stop(f"{WHO} sent a list of tables that Fazan cannot read")
    if not found:
        stop(f"{WHO} sent no list of tables")
    return found


def cmd_search(a: argparse.Namespace) -> None:
    query, tables = " ".join(a.query), _tables()
    show([{"table": k, **t} for k, t in tables.items() if matches(query, t["title"], t["section"])], a.limit, f"{query!r} among the {len(tables)} tables of {WHO}, in English")


def _describe(text: str, freq: str | None) -> tuple[Cube, str, dict[str, tuple[int, int]], list[Dim]]:
    """The table, its kind of period, the year and number of each period, and its dimensions in the order of the office."""
    if not (m := re.fullmatch(r"(\d+)/(\d+)", text.strip())):
        stop(f"{text!r} is no table of {WHO}: write VARIABLE/SECTION as `fazan stats dbw search` prints it, such as 305/16", EXIT_USAGE)
    variable, section = int(m[1]), int(m[2])
    j, _ = _ask("variable/variable-meta", {"id-zmiennej": variable}, 3600, (404,))
    if j is None:
        stop(f"{WHO} has no variable {variable}: `fazan stats dbw search` finds one", EXIT_NOT_FOUND)
    if not isinstance(j, dict) or j.get("id-zmienna") != variable or not isinstance(j.get("przekroje"), list):
        stop(f"{WHO} sent a description that Fazan cannot read: {str(j)[:200]}")
    sections = [s for s in j["przekroje"] if s.get("id-przekroj") == section]
    if not sections:
        stop(f"the variable {variable} of {WHO} has no section {section}: `fazan stats dbw search` prints its sections", EXIT_NOT_FOUND)
    offered = {kind: s for kind, (name, _) in KINDS.items() for s in sections if s.get("nazwa-czestotliwosc") == name}
    if freq and freq not in offered or not offered:
        stop(f"table {variable}/{section} has no plain figures by {freq or 'month, quarter, half-year or year'}; it has: {', '.join(str(s.get('nazwa-czestotliwosc')) for s in sections)}", EXIT_USAGE)
    if not freq and len(offered) > 1:
        stop(f"table {variable}/{section} has figures by {', '.join(offered)}: say which with --freq", EXIT_USAGE)
    kind = freq or next(iter(offered))
    s = offered[kind]
    years = re.fullmatch(r"(\d{4})(?:\s*-\s*(\d{4}))?", str(s.get("szereg-czasowy")).strip())
    if not years:
        stop(f"{WHO} sent years that Fazan cannot read: {s.get('szereg-czasowy')!r}")
    places, _ = _ask("variable/variable-section-position", {"id-przekroj": section}, 86400)
    if not isinstance(places, list) or not places or not all(isinstance(p, dict) and {"id-wymiar", "nazwa-wymiar", "id-pozycja", "nazwa-pozycja"} <= p.keys() for p in places):
        stop(f"{WHO} sent dimensions that Fazan cannot read: {str(places)[:200]}")
    names = {p["id-wymiar"]: p["nazwa-wymiar"] for p in places}
    twice = {n for n, count in Counter(names.values()).items() if count > 1}
    dims = [Dim(str(i), f"{n} {i}" if n in twice or n == MEASURE else n, {str(p["id-pozycja"]): p["nazwa-pozycja"] for p in places if p["id-wymiar"] == i}) for i, n in names.items()]
    measures = {str(k): r["nazwa"] for k, r in _dictionary("way-of-presentation", "id-sposob-prezentacji-miara").items()}
    when = {f"{y}-{part}" if part else str(y): (y, number) for y in range(int(years[1]), int(years[2] or years[1]) + 1) for number, part in KINDS[kind][1].items()}
    cube = Cube(f"{variable}/{section}", f"{j.get('nazwa')} ({s.get('nazwa-przekroj')})", [*dims, Dim(MEASURE, MEASURE, measures), Dim("TIME", "TIME", {p: p for p in when}, True)], PAGE,
                s.get("aktualizacja-ostatnia") or "", {"next_update": s.get("aktualizacja-kolejna"), "figures_by": kind})
    return cube, kind, when, dims


def _figures(cube: Cube, year: int, number: int) -> tuple[list[Row], list[Answer]]:
    variable, section = cube.ref.split("/")
    rows, got = _pages("variable/variable-data-section", {"id-zmienna": variable, "id-przekroj": section, "id-rok": year, "id-okres": number}, 3600)
    want = {"id-zmienna": int(variable), "id-przekroj": int(section), "id-daty": year, "id-okres": number}
    if any(not isinstance(r, dict) or any(r.get(k) != v for k, v in want.items()) for r in rows):
        stop(f"{WHO} sent figures of another table or period than the one asked for: nothing was saved")
    if [r.get("rownumber") for r in rows] != list(range(1, len(rows) + 1)):
        stop(f"{WHO} sent rows whose numbers have a gap: the answer is cut, nothing was saved")
    return rows, got


def cmd_dims(a: argparse.Namespace) -> None:
    cube, _, when, _ = _describe(a.table, a.freq)
    # The list of measures is one for all tables: the newest period with figures tells which this table has.
    for period in list(reversed(when))[:14]:
        if rows := _figures(cube, *when[period])[0]:
            seen = {str(r.get("id-sposob-prezentacji-miara")) for r in rows}
            dims = [Dim(d.id, d.name, {c: n for c, n in d.codes.items() if c in seen}) if d.id == MEASURE else d for d in cube.dims]
            show_dims(a, Cube(cube.ref, cube.title, dims, cube.page))
            return
    stop(f"{WHO} has no figures in table {cube.ref} for its last 14 periods", EXIT_NOT_FOUND)


def _rows(raw: list[Row], period: str, dims: list[Dim], measures: dict[int, Row], marks: tuple[dict[int, Row], ...]) -> list[Row]:
    out = []
    for r in raw:
        place = {str(r[f"id-wymiar-{n}"]): str(r.get(f"id-pozycja-{n}")) for n in range(1, 30) if r.get(f"id-wymiar-{n}") is not None}
        if set(place) != {d.id for d in dims} or (gone := [d.name for d in dims if place[d.id] not in d.codes]):
            stop(f"{WHO} sent a figure with dimensions or values that are not in its own list{': ' + gone[0] if set(place) == {d.id for d in dims} else ''}")
        measure = measures.get(r.get("id-sposob-prezentacji-miara"))  # type: ignore[arg-type]
        said = [(k, kind.get(k)) for k, kind in zip((r.get("id-brak-wartosci"), r.get("id-tajnosci"), r.get("id-flaga")), marks) if k not in NOTHING_TO_SAY]
        if measure is None or any(m is None for _, m in said):
            stop(f"{WHO} sent a mark or a measure that is not in its own lists: {str(r)[:300]}")
        hidden = r.get("id-brak-wartosci") == NOT_GIVEN or r.get("id-tajnosci") == CONFIDENTIAL
        row: Row = {}
        for d in dims:
            row |= {d.id: place[d.id], d.name: d.codes[place[d.id]]}
        out.append({**row, MEASURE: str(r["id-sposob-prezentacji-miara"]), f"{MEASURE} (name)": measure["nazwa"], f"{MEASURE} (whole name, in Polish)": measure.get("nazwa-sposob-prezentacji"),
                    "UNIT": measure.get("nazwa-jednostki"), "TIME_PERIOD": period, "OBS_VALUE": "" if hidden or r.get("wartosc") is None else r["wartosc"],
                    "STATUS": "; ".join(str(m["nazwa"]) for _, m in said if m)})
    return out


def cmd_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    cube, kind, when, dims = _describe(a.table, a.freq)
    asked, named, time, _ = choose(cube, WHO, a.filter or [], a.since, a.until)
    periods = asked[time.id]
    if len(periods) > MOST_PERIODS:
        stop(f"this question is for {len(periods)} periods, and {WHO} sends one in each answer: Fazan asks for {MOST_PERIODS} at most. Nothing was asked. Use --since and --until", EXIT_USAGE)
    measures = _dictionary("way-of-presentation", "id-sposob-prezentacji-miara")
    marks = (_dictionary("no-value-dictionary", "id-brak-wartosci"), _dictionary("confidentionality-dictionary", "id-tajnosci"), _dictionary("flag-dictionary", "id-flaga"))
    rows: list[Row] = []
    got: list[Answer] = []
    empty = []
    for p in periods:
        raw, answers = _figures(cube, *when[p])
        got += answers
        if not raw:
            empty.append(p)
        rows += _rows(raw, p, dims, measures, marks)
    if not rows:
        stop(f"{WHO} has no figures in table {cube.ref} from {periods[0]} to {periods[-1]}", EXIT_NOT_FOUND)
    kept = [r for r in rows if all(r[i] in codes for i, codes in named.items())]
    if not kept:
        stop(f"{WHO} has figures in table {cube.ref} for this time, but none for {'; '.join(a.filter)}: `fazan stats dbw dims {cube.ref}` shows what it has", EXIT_NOT_FOUND)
    first = min(r["TIME_PERIOD"] for r in kept)
    if missing := [p for p in empty if days(p)[0] > days(first)[0]]:  # type: ignore[index]
        info(f"no figures for {', '.join(missing[-6:])}: they may not be out yet", tool=TOOL)
    early = sorted({r["TIME_PERIOD"] for r in kept if "reliminary" in r["STATUS"]})
    finish(a, "dbw", WHO, CREDIT, cube, kept, named, time, got, provisional_periods=early, periods_without_figures=empty[-24:], units=sorted({str(r["UNIT"]) for r in kept}))


def add_parsers(top: Any) -> None:
    sub = top.add_parser("dbw", help="Statistics Poland: prices (also for indexation), wages, housing and more; at most 40 periods in one answer").add_subparsers(dest="cmd", required=True)
    add_search(sub, "search", "Find a table by English words of its title (list kept for a day)").set_defaults(fn=cmd_search)
    add_table_commands(sub, "305/16", cmd_dims, cmd_data)
    for name in ("dims", "data"):
        sub.choices[name].add_argument("--freq", choices=list(KINDS), help="Kind of period, when the table has several. Figures added up from January are not read")
