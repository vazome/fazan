"""National offices that publish their tables with the program PxWeb, for `fazan stats`: one reader, and a row of OFFICES for each.

Described at https://www.scb.se/en/services/open-data-api/pxwebapi/ (versions 1 and 2, read 27 December 2026). Each office says at its address
`?config` or `/config` how many figures one answer may have and how many requests it takes in a time.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import re
from typing import Any
from urllib.parse import quote

from fazan._http import EXIT_NOT_FOUND, EXIT_USAGE, parse_json
from fazan._stats import TOOL, Answer, Row, add_search, fetch, in_order, show, stop
from fazan.stats_cube import MOST_CELLS, Cube, Dim, add_table_commands, cells, choose, finish, not_too_much, show_dims


@dataclass(frozen=True)
class Office:
    name: str  # the word of the command
    title: str
    base: str
    cells: int  # figures in one answer, as the office states them
    page: str
    credit: str
    example: str
    new: bool = False  # version 2 of the interface
    lang: str = "en"
    pause: float = 1.0  # seconds between two requests, never faster than the office allows
    places: tuple[str, ...] = ()  # its databases; the first part of the name of a table


# Limits as each office stated them on 27 December 2026.
OFFICES = [
    Office("scb", "Statistics Sweden", "https://statistikdatabasen.scb.se/api/v2", 150_000, "https://www.statistikdatabasen.scb.se/pxweb/en/ssd/",
           "Source: Statistics Sweden (SCB), CC0. https://www.scb.se/en/services/open-data-api/", "TAB2901", new=True),  # 30 requests in 10 s
    Office("ssb", "Statistics Norway", "https://data.ssb.no/api/pxwebapi/v2", 800_000, "https://www.ssb.no/en/statbank/table/{id}",
           "Source: Statistics Norway, CC BY 4.0: say what you changed. https://www.ssb.no/en/diverse/lisens", "13760", new=True),
    Office("statfin", "Statistics Finland", "https://pxdata.stat.fi/PXWeb/api/v1", 120_000, "https://pxdata.stat.fi/PxWeb/pxweb/en/StatFin/",
           "Source: Statistics Finland, CC BY 4.0: say what you changed. https://stat.fi/en/about-us/get-to-know-statistics-finland/legislation/terms-of-use",
           "StatFin/12ta.px", pause=2.0, places=("StatFin",)),  # 30 requests in 60 s
    Office("statice", "Statistics Iceland", "https://px.hagstofa.is/pxen/api/v1", 100_000, "https://px.hagstofa.is/pxen/pxweb/en/",
           "Source: Statistics Iceland, CC BY 4.0; do not name it as the source of figures that you changed. https://statice.is/publications/open-data-access/",
           "Efnahagur/VIS01000.px", places=("Atvinnuvegir", "Efnahagur", "Ibuar", "Samfelag", "Umhverfi")),
    Office("statee", "Statistics Estonia", "https://andmed.stat.ee/api/v1", MOST_CELLS, "https://andmed.stat.ee/en/stat",
           "Source: Statistics Estonia, CC BY-SA 4.0: share what you make from it under the same licence. "
           "https://stat.ee/en/statistics-estonia/about-us/strategy/principles-dissemination-official-statistics", "stat/TT445.px", places=("stat",)),
    Office("statlv", "Official statistics of Latvia", "https://data.stat.gov.lv/api/v1", 100_000, "https://data.stat.gov.lv/pxweb/en/OSP_PUB/",
           "Source: Official statistics portal, Central Statistical Bureau of Latvia, CC BY 4.0. https://stat.gov.lv/en/about-osp", "OSP_PUB/NBB150m", places=("OSP_PUB",)),
    Office("statsi", "Statistical Office of Slovenia", "https://pxweb.stat.si/SiStatData/api/v1", MOST_CELLS, "https://pxweb.stat.si/SiStatData/pxweb/en/Data/",
           "Source: SURS; name your own calculations as yours. https://www.stat.si/StatWeb/en/StaticPages/Index/Copyright", "Data/0762013S.px", places=("Data",)),
    Office("bfs", "Federal Statistical Office of Switzerland", "https://www.pxweb.bfs.admin.ch/api/v1", 100_000, "https://www.pxweb.bfs.admin.ch/pxweb/de/{id}/",
           "Source: Federal Statistical Office (FSO), title and address of the table. https://www.bfs.admin.ch/en/terms-of-use", "px-x-0304010000_101", lang="de"),
    Office("makstat", "State Statistical Office of North Macedonia", "https://makstat.stat.gov.mk/PXWeb/api/v1", 100_000, "https://makstat.stat.gov.mk/PXWeb/pxweb/en/MakStat/",
           "Source: State Statistical Office. https://www.stat.gov.mk/PoslednoObjavenoVoMakstat_en.aspx", "MakStat/083_PazTrud_Mk_NevDolz_ml.px", pause=1.5, places=("MakStat",)),
]


def _json(o: Office, url: str, ttl_s: int, not_there: str = "", **how: Any) -> tuple[Any, Answer]:
    got = fetch(url, o.title, ttl_s=ttl_s, pause=o.pause, no_wait_429=True, may_fail=(400, 403, 404), **how)
    if got.status != 200:
        if not_there and got.status != 403:  # version 1 calls everything that it does not know a bad request
            stop(not_there, EXIT_NOT_FOUND)
        stop(f"{o.title} refused the question (HTTP {got.status}): {got.said()}" + (". It may be for too many figures: add --filter" if got.status == 403 else ""))
    return parse_json(got.body, o.title, tool=TOOL), got


def _address(o: Office, table: str) -> str:
    """The address of a table, from its number or from DATABASE/TABLE."""
    text = table.strip().strip("/")
    if o.new:
        if not re.fullmatch(r"[A-Za-z0-9]+", text):
            stop(f"{table!r} is no table of {o.title}, such as {o.example}", EXIT_USAGE)
        return f"{o.base}/tables/{text.upper()}"
    if o.name == "bfs":
        text = text.split("/")[-1].removesuffix(".px")
        if not re.fullmatch(r"px-x-\d+_\d+", text):
            stop(f"{table!r} is no table of {o.title}, such as {o.example}", EXIT_USAGE)
        text = f"{text}/{text}.px"
    place, _, rest = text.partition("/")
    if o.places and place not in o.places or not rest or not all(re.fullmatch(r"[\w .,()+-]*\w[\w .,()+-]*", part) for part in text.split("/")):
        stop(f"{table!r} is no table of {o.title}: write it as `fazan stats {o.name} search` prints it, such as {o.example!r}", EXIT_USAGE)
    return f"{o.base}/{o.lang}/{quote(text)}"


def _describe(o: Office, table: str) -> tuple[Cube, str]:
    url = _address(o, table)
    none = f"{o.title} has no table {table.strip()}: `fazan stats {o.name} search` finds one"
    ref = table.strip().strip("/")
    page = o.page.replace("{id}", ref)
    if o.new:
        j, _ = _json(o, f"{url}/metadata", 3600, none, params={"lang": o.lang})
        try:
            marked = (j.get("role") or {}).get("time") or []
            dims = [Dim(i, (d := j["dimension"][i]).get("label") or i, {c: d["category"]["label"][c] for c in sorted(d["category"]["index"], key=d["category"]["index"].get)}, i in marked)
                    for i in j["id"]]
        except (KeyError, TypeError, AttributeError):
            stop(f"{o.title} sent a description that Fazan cannot read: {str(j)[:200]}")
        cube = Cube(ref.upper(), j.get("label") or "", dims, page, j.get("updated") or "")
    else:
        j, _ = _json(o, url, 3600, none)
        try:
            dims = [Dim(v["code"], v.get("text") or v["code"], dict(zip(v["values"], v["valueTexts"], strict=True)), bool(v.get("time"))) for v in j["variables"]]
        except (KeyError, TypeError, ValueError):
            stop(f"{o.title} sent a description that Fazan cannot read: {str(j)[:200]}")
        cube = Cube(ref, j.get("title") or "", dims, page)
    if not dims or not all(d.codes for d in dims):
        stop(f"{o.title} described {ref} without dimensions or without values")
    return cube, url


def cmd_search(a: argparse.Namespace) -> None:
    o: Office = a.office
    asked = re.findall(r"[\w-]*\w", " ".join(a.query))
    if not asked:
        stop("give at least one word", EXIT_USAGE)
    query = " AND ".join(asked)  # without AND the offices look for any of the words
    found: list[Row] = []
    if o.new:
        j, _ = _json(o, f"{o.base}/tables", 86400, params={"lang": o.lang, "query": query, "pageSize": min(a.limit + 1, 100)})
        tables = j.get("tables") if isinstance(j, dict) else None
        if not isinstance(tables, list):
            stop(f"{o.title} sent an unexpected answer: {str(j)[:200]}")
        found = [{"table": t["id"], "title": t.get("label"), "start": t.get("firstPeriod"), "end": t.get("lastPeriod"), "updated": (t.get("updated") or "")[:10]} for t in tables]
    else:
        for place in o.places:
            j, _ = _json(o, f"{o.base}/{o.lang}/{quote(place)}", 86400, params={"query": query})
            if not isinstance(j, list) or not all(isinstance(t, dict) and "id" in t for t in j):
                stop(f"{o.title} sent an unexpected answer: {str(j)[:200]}")
            found += [{"table": f"{place}/{t['id']}", "title": t.get("title"), "published": (t.get("published") or "")[:10], "score": t.get("score") or 0} for t in j]
        # A table can stand in several folders.
        found = list({t["table"]: t for t in sorted(found, key=lambda t: t["score"])}.values())[::-1]
        for t in found:
            del t["score"]
    show(found, a.limit, f"{' '.join(asked)!r} among the tables of {o.title}")


def cmd_dims(a: argparse.Namespace) -> None:
    show_dims(a, _describe(a.office, a.table)[0])


def cmd_data(a: argparse.Namespace) -> None:
    o: Office = a.office
    in_order(a.since, a.until)
    cube, url = _describe(o, a.table)
    asked, named, when, period = choose(cube, o.title, a.filter or [], a.since, a.until)
    not_too_much(asked, o.cells, o.title)
    # Every dimension is named: PxWeb adds up, or leaves out, one that the question does not name.
    whole = {d.id for d in cube.dims if len(asked[d.id]) == len(d.codes)}
    if o.new:
        body: Any = {"selection": [{"variableCode": i, "valueCodes": ["*"] if i in whole else codes} for i, codes in asked.items()]}
        j, got = _json(o, f"{url}/data", 3600, params={"lang": o.lang, "outputFormat": "json-stat2"}, json_body=body)
    else:
        body = {"query": [{"code": i, "selection": {"filter": "all", "values": ["*"]} if i in whole else {"filter": "item", "values": codes}} for i, codes in asked.items()],
                "response": {"format": "json-stat2"}}
        j, got = _json(o, url, 3600, json_body=body)
    rows = cells(j, cube, asked, when, period, o.title)
    notes = [" ".join(re.sub(r"<[^>]*>", " ", str(n)).split())[:400] for n in j.get("note") or []]
    finish(a, o.name, o.title, o.credit, cube, rows, named, when, [got], publisher_notes=notes[:5])


def add_parsers(top: Any) -> None:
    for o in OFFICES:
        sub = top.add_parser(o.name, help=o.title).add_subparsers(dest="cmd", required=True)
        if o.places or o.new:
            add_search(sub, "search", "Find a table by words (list kept for a day)").set_defaults(fn=cmd_search, office=o)
        add_table_commands(sub, repr(o.example) if " " in o.example else o.example, cmd_dims, cmd_data, office=o)
