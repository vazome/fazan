"""Publishers that describe their tables in SDMX, for `fazan stats`: OECD, IMF, UNdata, ISTAT (Italy) and stats.swiss."""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import difflib
import re
from typing import Any

from fazan._http import EXIT_NOT_FOUND, EXIT_USAGE, emit, info, parse_json
from fazan._stats import TOOL, Answer, Row, add_out, add_period, add_search, check, code_of, fetch, in_order, limit_arg, matches, read_csv, save, show, stop, to_csv, within, words


@dataclass(frozen=True)
class Publisher:
    name: str  # also the word of the command
    catalogue: str
    structure: str  # with {agency}, {id}, {version}
    data: str
    accept: str
    credit: str
    page: str
    any_code: str  # what stands in the key for "every code"
    quota: tuple[int, float] | None = None
    params: dict[str, str] = field(default_factory=dict)  # of the question for figures
    cuts: bool = True  # whether it cuts the periods itself
    table_column: str = "STRUCTURE_ID"  # which says in each row of figures what table it is from
    csv: str = "text/csv"
    pause: float = 1.0
    title: str = ""

    @property
    def who(self) -> str:
        return self.title or self.name.upper()


# "API access is currently subject to a limit of 60 data downloads per hour":
# https://www.oecd.org/en/data/insights/data-explainers/2024/11/Api-best-practices-and-recommendations.html (read 27 December 2026).
# Fazan counts the requests for descriptions of tables too.
OECD = Publisher(
    name="oecd",
    catalogue="https://sdmx.oecd.org/public/rest/dataflow/all/all/latest?detail=allstubs",
    structure="https://sdmx.oecd.org/public/rest/dataflow/{agency}/{id}/{version}?references=all&detail=referencepartial",
    data="https://sdmx.oecd.org/public/rest/data/{agency},{id},{version}/{key}",
    accept="application/vnd.sdmx.structure+json",
    credit="OECD (year), name of the dataset, address (accessed on date). Some data belong to others: see the source given in the dataset. https://www.oecd.org/en/about/terms-conditions.html",
    page="https://data-explorer.oecd.org/",
    any_code="",
    quota=(60, 3600.0),
    params={"format": "csvfilewithlabels", "dimensionAtObservation": "AllDimensions"},
)
IMF = Publisher(
    name="imf",
    catalogue="https://api.imf.org/external/sdmx/3.0/structure/dataflow/*/*/+?detail=allstubs",
    structure="https://api.imf.org/external/sdmx/3.0/structure/dataflow/{agency}/{id}/{version}?references=descendants&detail=referencepartial",
    data="https://api.imf.org/external/sdmx/3.0/data/dataflow/{agency}/{id}/{version}/{key}",
    accept="application/json",
    credit="Source: International Monetary Fund, name of the database, address. Commercial reuse: ask copyright@imf.org. https://www.imf.org/en/about/copyright-and-terms",
    page="https://data.imf.org/",
    any_code="*",
    cuts=False,
)


def _nsi(name: str, title: str, base: str, credit: str, page: str, pause: float = 1.0) -> Publisher:
    """An office that runs the SDMX server of the European Statistical System (NSI Web Service)."""
    return Publisher(
        name=name, title=title, credit=credit, page=page, any_code="", pause=pause, table_column="DATAFLOW",
        catalogue=base + "dataflow/all/all/latest?detail=allstubs",
        structure=base + "dataflow/{agency}/{id}/{version}?references=all&detail=referencepartial",
        data=base + "data/{agency},{id},{version}/{key}",
        accept="application/vnd.sdmx.structure+json;version=1.0", csv="application/vnd.sdmx.data+csv;version=1.0.0",
    )


UNDATA = _nsi("undata", "UNdata", "https://data.un.org/ws/rest/", "Source: UNdata, United Nations Statistics Division, with the agency that the table names. https://data.un.org/Host.aspx?Content=UNdataUse",
              "https://data.un.org/")
# ISTAT blocks an address for a day or two after more than five questions in a minute: https://www.istat.it/en/classifications-and-tools/sdmx-web-services/
ISTAT = _nsi("istat", "ISTAT", "https://esploradati.istat.it/SDMXWS/rest/", "Source: Istat, CC BY 4.0: say what you changed. https://www.istat.it/en/legal-notice/", "https://esploradati.istat.it/databrowser/", pause=13.0)
SWISS = _nsi("stats-swiss", "stats.swiss", "https://disseminate.stats.swiss/rest/", "Source: Federal Statistical Office (FSO), title and address of the table. https://www.bfs.admin.ch/en/terms-of-use", "https://stats.swiss/")


@dataclass(frozen=True)
class Table:
    agency: str
    id: str
    version: str
    name: str

    @property
    def ref(self) -> str:
        return f"{self.agency}:{self.id}({self.version})"


@dataclass(frozen=True)
class Dim:
    id: str
    name: str
    codes: dict[str, str]


def _json(pub: Publisher, url: str, ttl_s: int) -> tuple[dict[str, Any], Answer]:
    got = fetch(url, pub.who, accept=pub.accept, ttl_s=ttl_s, quota=pub.quota, pause=pub.pause, no_wait_429=True, may_fail=(404,))
    if got.status == 404:
        stop(f"{pub.who} does not describe this table: {got.said()}", EXIT_NOT_FOUND)
    j = parse_json(got.body, pub.who, tool=TOOL)
    data = j.get("data") if isinstance(j, dict) else None
    if not isinstance(data, dict):
        stop(f"{pub.who} sent an unexpected description: {str(j)[:200]}")
    return data, got


def _catalogue(pub: Publisher) -> list[Table]:
    flows = _json(pub, pub.catalogue, 86400)[0].get("dataflows") or []
    if not flows:
        stop(f"{pub.who} sent an empty list of tables")
    return [Table(f["agencyID"], f["id"], f["version"], f.get("name") or "") for f in flows]


def _table(pub: Publisher, text: str) -> Table:
    """The table meant by ID, AGENCY,ID or AGENCY:ID(VERSION), as the catalogue lists it."""
    m = re.fullmatch(r"(?:([\w.\-]+)[,:])?([\w@.\-]+?)(?:[,(]([\d.]+)\)?)?", text.strip())
    if not m:
        stop(f"{text!r} is no name of a table: `fazan stats {pub.name} search` finds one", EXIT_USAGE)
    agency, id_, version = m.groups()
    listed = _catalogue(pub)
    named = code_of(id_, (t.id for t in listed if not agency or t.agency.lower() == agency.lower()), f"the tables of {pub.who}")
    owner = code_of(agency, (t.agency for t in listed if t.id == named), f"the agencies of {pub.who}") if agency else None
    found = [t for t in listed if t.id == named and (not agency or t.agency == owner)]
    if not found:
        stop(f"{pub.who} lists no table {text}: `fazan stats {pub.name} search` finds one", EXIT_NOT_FOUND)
    if len(found) > 1:
        stop(f"{pub.who} lists {id_} more than once: write {' or '.join(f'{t.agency},{t.id}' for t in found[:6])}", EXIT_USAGE)
    if version and version != found[0].version:
        stop(f"{pub.who} lists version {found[0].version} of {id_}, not {version}", EXIT_NOT_FOUND)
    return found[0]


def _bare(urn: str) -> str:
    """AGENCY:ID of an SDMX address, without the version: the IMF writes it as a pattern (1.0+.0)."""
    return re.sub(r"\([^)]*\)", "", urn.split("=", 1)[-1])


def read_dims(data: dict[str, Any], who: str) -> list[Dim]:
    """The dimensions in the order of the key, each with its codes. A list of codes stands with the dimension or with its concept."""
    lists = {f"{c['agencyID']}:{c['id']}": {x["id"]: x.get("name") or "" for x in c.get("codes") or []} for c in data.get("codelists") or []}
    concepts = {f"{s['agencyID']}:{s['id']}.{c['id']}": c for s in data.get("conceptSchemes") or [] for c in s.get("concepts") or []}
    if len(data.get("dataStructures") or []) != 1:
        stop(f"{who} described {len(data.get('dataStructures') or [])} structures for one table")
    dims = []
    for d in sorted(data["dataStructures"][0]["dataStructureComponents"]["dimensionList"]["dimensions"], key=lambda d: d["position"]):
        concept = concepts.get(_bare(d.get("conceptIdentity") or ""), {})
        urn = next((r["enumeration"] for r in (d.get("localRepresentation"), concept.get("coreRepresentation")) if r and r.get("enumeration")), None)
        dims.append(Dim(d["id"], concept.get("name") or d["id"], lists.get(_bare(urn), {}) if urn else {}))
    if not dims:
        stop(f"{who} described a table without dimensions")
    return dims


def _describe(pub: Publisher, t: Table) -> list[Dim]:
    return read_dims(_json(pub, pub.structure.format(agency=t.agency, id=t.id, version=t.version), 7 * 86400)[0], pub.who)


def _find_dim(dims: list[Dim], name: str) -> Dim:
    if code := code_of(name, (d.id for d in dims), "the dimensions of the table"):
        return next(d for d in dims if d.id == code)
    stop(f"the table has no dimension {name.strip()!r}. It has {', '.join(d.id for d in dims)}", EXIT_USAGE)


def choose(dims: list[Dim], filters: list[str]) -> dict[str, list[str]]:
    """The codes asked for by dimension, from DIM=VAL[,VAL]. An unknown name or code ends the run and names near ones."""
    chosen: dict[str, list[str]] = {}
    for f in filters:
        name, eq, values = f.partition("=")
        if not eq:
            stop(f"--filter must be DIM=VAL[,VAL], got {f!r}", EXIT_USAGE)
        if name.strip().upper() == "TIME_PERIOD":
            stop("write periods with --since and --until", EXIT_USAGE)
        d = _find_dim(dims, name)
        if d.id in chosen:
            stop(f"--filter {d.id} is given twice: write {d.id}=A,B", EXIT_USAGE)
        chosen[d.id] = []
        for v in words(values, f"--filter {d.id}"):
            code = code_of(v, d.codes, d.id) if d.codes else v
            if code is None:
                near = [c for c, n in d.codes.items() if v.lower() in n.lower()][:6] or difflib.get_close_matches(v.upper(), d.codes, 6)
                stop(f"{d.id} has no code {v!r}" + (f"; near: {', '.join(f'{c} ({d.codes[c]})' for c in near)}" if near else "; `dims --dim` lists the codes"), EXIT_USAGE)
            if not re.fullmatch(r"[\w@$\-]+", code):
                stop(f"{code!r} is no code", EXIT_USAGE)
            chosen[d.id] += [code] if code not in chosen[d.id] else []
    return chosen


def cmd_search(a: argparse.Namespace) -> None:
    query = " ".join(a.query)
    pub: Publisher = a.pub
    tables = sorted(_catalogue(pub), key=lambda t: "VINTAGE" in t.id.upper())  # the IMF also keeps the tables as they were in past months
    show([{"table": f"{t.agency},{t.id}", "title": t.name, "version": t.version} for t in tables if matches(query, t.id, t.name)],
         a.limit, f"{query!r} among the {len(tables)} tables of {pub.who}")


def cmd_dims(a: argparse.Namespace) -> None:
    dims = _describe(a.pub, _table(a.pub, a.table))
    if not a.dim:
        for d in dims:
            emit({"dim": d.id, "name": d.name, "codes": len(d.codes), "for_example": dict(list(d.codes.items())[:5])})
        return
    d = _find_dim(dims, a.dim)
    show([{"code": c, "name": n} for c, n in d.codes.items() if matches(a.grep or "", c, n)], a.limit, f"{a.grep!r} among the codes of {d.id}")


def cmd_data(a: argparse.Namespace) -> None:
    pub: Publisher = a.pub
    who = pub.who
    in_order(a.since, a.until)
    t = _table(pub, a.table)
    dims = _describe(pub, t)
    chosen = choose(dims, a.filter)
    key = ".".join("+".join(chosen.get(d.id, [])) or pub.any_code for d in dims)
    params = dict(pub.params)
    if pub.cuts:
        params |= {k: v for k, v in (("startPeriod", a.since), ("endPeriod", a.until)) if v}
    got = fetch(pub.data.format(agency=t.agency, id=t.id, version=t.version, key=key), who, params=params, accept=pub.csv,
                quota=pub.quota, pause=pub.pause, no_wait_429=True, may_fail=(404,))
    if got.status == 404:
        stop(f"{who} has no figure for this question in {t.ref}: {got.said()}. Fewer filters show what there is", EXIT_NOT_FOUND)
    ids = [d.id for d in dims]
    rows: list[Row] = read_csv(got, who, (pub.table_column, "TIME_PERIOD", "OBS_VALUE", *ids))
    # The IMF answers a question without a result with one row of empty cells.
    rows = [r for r in rows if r["TIME_PERIOD"]]
    content: str | bytes = got.body
    if not pub.cuts and rows and (a.since or a.until):
        # The IMF compares periods as words: asked for 2025 it finds no month of 2025, and asked from 2040 on it sends every year.
        rows = within(rows, "TIME_PERIOD", a.since, a.until, who)
        if not rows:
            stop(f"{who} has figures for these codes, but none from {a.since or 'the start'} to {a.until or 'the latest'}", EXIT_NOT_FOUND)
        content = to_csv(rows)
    facts = check(rows, who, series=ids, wanted={pub.table_column: [t.ref], **chosen}, since=a.since, until=a.until)
    if open_dims := [d for d in ids if len({r[d] for r in rows}) > 1 and d not in chosen]:
        facts["several_values_in"] = open_dims
        info(f"the file holds several values of {', '.join(open_dims)}: say which one you quote, or add --filter", tool=TOOL)
    save(a, f"{pub.name}_{t.id}_{'_'.join(a.filter)}_{a.since or ''}_{a.until or ''}", content, [got], facts, dataset=f"{pub.name}:{t.ref}", title=t.name,
         key=key, page=pub.page, credit=pub.credit)


def add_parsers(top: Any) -> None:
    for pub, help_, example in ((OECD, "OECD statistics (Data Explorer); at most 60 requests an hour, as the OECD asks", "OECD.SDD.TPS,DSD_LFS@DF_IALFS_UNE_M"),
                                (IMF, "IMF statistics", "IMF.STA,CPI"),
                                (UNDATA, "UNdata: tables that UN agencies share through its data service (a small part of data.un.org)", "ESTAT,DF_SEEA_AEA"),
                                (ISTAT, "Italian statistics (ISTAT); each request waits 13 seconds, as ISTAT asks", "IT1,167_744"),
                                (SWISS, "Swiss federal statistics on stats.swiss; older tables: `fazan stats bfs`", "CH1.AHBB,DF_AHBB_BEITRAG")):
        sub = top.add_parser(pub.name, help=help_).add_subparsers(dest="cmd", required=True)
        add_search(sub, "search", "Find a table by the words of its title (list kept for a day)").set_defaults(fn=cmd_search, pub=pub)
        p = sub.add_parser("dims", help="The dimensions of a table, or the codes of one of them, for --filter")
        p.add_argument("table", help=f"Table as `search` prints it, e.g. {example}")
        p.add_argument("--dim", help="List the codes of this dimension")
        p.add_argument("--grep", help="Only codes with these words")
        p.add_argument("--limit", type=limit_arg, default=40)
        p.set_defaults(fn=cmd_dims, pub=pub)
        p = sub.add_parser("data", help="Figures of one table as CSV")
        p.add_argument("table", help=f"Table as `search` prints it, e.g. {example}")
        p.add_argument("--filter", action="append", required=True, help="DIM=VAL[,VAL], in any order (repeatable); `dims` shows the names and codes")
        add_period(p)
        add_out(p)
        p.set_defaults(fn=cmd_data, pub=pub)
