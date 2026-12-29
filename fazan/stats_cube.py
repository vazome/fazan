"""What `fazan stats` shares for offices that describe a table by its dimensions and answer in JSON-stat."""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import difflib
from itertools import product
import re
from typing import Any

from fazan._http import EXIT_NOT_FOUND, EXIT_USAGE, emit, info
from fazan._stats import TOOL, Answer, Row, add_out, add_period, check, code_of, days, limit_arg, matches, save, show, stop, to_csv, words

MOST_CELLS = 150_000  # figures of one answer: more is no question about a case


@dataclass(frozen=True)
class Dim:
    id: str
    name: str
    codes: dict[str, str]
    time: bool = False


@dataclass(frozen=True)
class Cube:
    """A table as its office describes it."""
    ref: str
    title: str
    dims: list[Dim]
    page: str
    updated: str = ""
    facts: dict[str, Any] = field(default_factory=dict)


def period_of(text: str) -> str | None:
    """2026-Q3, 2026-H1, 2026-W05, 2026-11 or 2026 for the ways in which offices write a period; None for anything else."""
    t = text.strip().upper()
    if m := re.fullmatch(r"((?:1[6-9]|20|21)\d\d)", t):
        return t
    if m := re.fullmatch(r"(\d{4})[ -]?M(\d\d)", t):
        t = f"{m[1]}-{m[2]}"
    elif m := re.fullmatch(r"(\d{4})[ -]?[QK]([1-4])", t):  # K: kvartal
        t = f"{m[1]}-Q{m[2]}"
    elif m := re.fullmatch(r"(\d{4})[ -]?[HS]([12])", t):
        t = f"{m[1]}-H{m[2]}"
    elif m := re.fullmatch(r"(\d{4})[ -]?[UW](\d\d)", t):  # U: uge, uke
        t = f"{m[1]}-W{m[2]}"
    elif m := re.fullmatch(r"(\d{4})M(\d\d)D(\d\d)", t):
        t = "-".join(m.groups())
    elif not re.fullmatch(r"\d{4}-\d\d(-\d\d)?", t):
        return None
    return t if days(t) else None


def periods(d: Dim) -> dict[str, str] | None:
    """The period of each code, read from the codes or else from their names; None when some cannot be read."""
    for texts in (list(d.codes), list(d.codes.values())):
        read = [period_of(t) for t in texts]
        if read and all(read) and len(set(read)) == len(read):
            return dict(zip(d.codes, read))  # type: ignore[arg-type]
    return None


def time_dim(cube: Cube, who: str) -> tuple[Dim, dict[str, str]]:
    """The dimension that holds the periods. An office does not always mark it."""
    for some in ([d for d in cube.dims if d.time], cube.dims):
        found = [(d, p) for d in some if (p := periods(d))]
        if len(found) == 1:
            return found[0]
        if found:
            break
    stop(f"{who}: Fazan cannot tell the periods of {cube.ref} (its dimensions: {', '.join(d.id for d in cube.dims)}), so it cannot check them. Read this table on {cube.page}")


def find_dim(dims: list[Dim], name: str) -> Dim:
    if code := code_of(name, (d.id for d in dims), "the dimensions of the table"):
        return next(d for d in dims if d.id == code)
    if len(same := [d for d in dims if d.name.lower() == name.strip().lower()]) == 1:
        return same[0]
    stop(f"the table has no dimension {name.strip()!r}. It has {', '.join(d.id if d.id == d.name else f'{d.id} ({d.name})' for d in dims)}", EXIT_USAGE)


def find_codes(d: Dim, text: str) -> list[str]:
    """The codes meant by a comma list of codes or whole names. An unknown one ends the run and names near ones."""
    out: list[str] = []
    for v in [text.strip()] if text.strip() in d.codes else words(text, f"--filter {d.id}"):
        same = [code] if (code := code_of(v, d.codes, d.id)) is not None else [c for c, n in d.codes.items() if n.strip().lower() == v.lower()]
        if len(same) != 1:
            near = same[:6] or [c for c, n in d.codes.items() if v.lower() in n.lower()][:6] or difflib.get_close_matches(v, d.codes, 6)
            stop(f"{d.id} has {'several codes with the name' if same else 'no code'} {v!r}" + (f"; near: {', '.join(f'{c} ({d.codes[c]})' for c in near)}" if near else "; `dims --dim` lists the codes"), EXIT_USAGE)
        out += [c for c in same if c not in out]
    return out


def choose(cube: Cube, who: str, filters: list[str], since: str | None, until: str | None) -> tuple[dict[str, list[str]], dict[str, list[str]], Dim, dict[str, str]]:
    """The codes to ask for in every dimension, those that --filter named, and the dimension of the periods with the period of each code."""
    when, period = time_dim(cube, who)
    named: dict[str, list[str]] = {}
    for f in filters:
        name, eq, values = f.partition("=")
        if not eq:
            stop(f"--filter must be DIM=VAL[,VAL], got {f!r}", EXIT_USAGE)
        d = find_dim(cube.dims, name)
        if d is when:
            stop("write periods with --since and --until", EXIT_USAGE)
        if d.id in named:
            stop(f"--filter {d.id} is given twice: write {d.id}=A,B", EXIT_USAGE)
        named[d.id] = find_codes(d, values)
    low, high = days(since)[0] if since else None, days(until)[1] if until else None
    kept = [c for c in when.codes if (not low or days(period[c])[0] >= low) and (not high or days(period[c])[1] <= high)]
    if not kept:
        ends = sorted(period.values(), key=lambda p: days(p)[0])
        stop(f"{who}: {cube.ref} goes from {ends[0]} to {ends[-1]}: it has no whole period from {since or 'the start'} to {until or 'the latest'}", EXIT_NOT_FOUND)
    return {d.id: kept if d is when else named.get(d.id, list(d.codes)) for d in cube.dims}, named, when, period


def not_too_much(asked: dict[str, list[str]], most: int, who: str) -> int:
    cells = 1
    for codes in asked.values():
        cells *= len(codes)
    if cells > (most := min(most, MOST_CELLS)):
        big = sorted(asked, key=lambda k: -len(asked[k]))[:4]
        stop(f"this question is for {cells} figures; {who} is asked for {most} at most. Nothing was asked. Add --filter, --since or --until: "
             f"{', '.join(f'{k} has {len(asked[k])} values' for k in big)}", EXIT_USAGE)
    return cells


def _in_order(category: dict[str, Any]) -> list[str]:
    index = category.get("index")
    if isinstance(index, dict):
        return sorted(index, key=index.__getitem__)
    return list(index) if isinstance(index, list) else list(category.get("label") or {})


def cells(j: Any, cube: Cube, asked: dict[str, list[str]], when: Dim, period: dict[str, str], who: str) -> list[Row]:
    """The figures of a JSON-stat answer, one a row. An answer that is not exactly the table asked for ends the run."""
    if isinstance(j, dict) and isinstance(j.get("dataset"), dict):  # version 1 of the format
        j = {**j["dataset"], "id": j["dataset"].get("dimension", {}).get("id"), "size": j["dataset"].get("dimension", {}).get("size")}
    if not isinstance(j, dict) or not isinstance(j.get("id"), list) or not isinstance(j.get("size"), list) or not isinstance(j.get("dimension"), dict):
        stop(f"{who} sent an answer that is no JSON-stat table: {str(j)[:200]}")
    ids, dims = [str(i) for i in j["id"]], j["dimension"]
    if gone := [k for k in asked if k not in ids]:
        stop(f"{who} left out {', '.join(gone)}: nothing was saved")
    codes = [_in_order(dims.get(i, {}).get("category") or {}) for i in ids]
    if [len(c) for c in codes] != j["size"]:
        stop(f"{who} sent a table whose size is not that of its lists: nothing was saved")
    for i, got in zip(ids, codes):
        if i not in asked:
            if len(got) != 1:
                stop(f"{who} sent the dimension {i}, which nobody asked for: nothing was saved")
        elif set(got) != set(asked[i]) or len(got) != len(asked[i]):
            wrong = sorted(set(got) ^ set(asked[i]))
            stop(f"{who} sent other values of {i} than those asked for ({', '.join(wrong[:5])}): nothing was saved")
    total = 1
    for c in codes:
        total *= len(c)
    value, status = j.get("value"), j.get("status") or {}
    if isinstance(value, dict):
        value = [value.get(str(n)) for n in range(total)] if all(k.isdigit() and int(k) < total for k in value) else None
    if not isinstance(value, list) or len(value) != total:
        stop(f"{who} announced {total} figures and sent {len(value) if isinstance(value, list) else 'something else'}: nothing was saved")
    if isinstance(status, str):
        status = {str(n): status for n in range(total)}
    elif isinstance(status, list):
        status = {str(n): s for n, s in enumerate(status)}
    units = {i: {c: u.get("base") for c, u in ((dims[i].get("category") or {}).get("unit") or {}).items() if isinstance(u, dict)} for i in ids}
    names = {d.id: d.codes for d in cube.dims}
    rows = []
    for n, combo in enumerate(product(*codes)):
        here = dict(zip(ids, combo))
        r: Row = {}
        for i in (i for i in ids if i in asked):
            r[i], r[f"{i} (name)"] = here[i], names[i][here[i]]
        r |= {"TIME_PERIOD": period[here[when.id]], "OBS_VALUE": value[n], "STATUS": (status.get(str(n)) or "").strip()}
        if unit := next((u for i in ids if (u := units[i].get(here[i]))), None):
            r["UNIT"] = unit
        rows.append(r)
    return rows


def finish(a: argparse.Namespace, office: str, who: str, credit: str, cube: Cube, rows: list[Row], named: dict[str, list[str]], when: Dim, got: list[Answer], **more: Any) -> None:
    """Check the rows and save them with their record."""
    series = [d.id for d in cube.dims if d.id != when.id]
    facts = check(rows, who, series=series, wanted=named, since=a.since, until=a.until)
    if open_dims := [d for d in series if d not in named and len({r[d] for r in rows}) > 1]:
        facts["several_values_in"] = open_dims
        info(f"the file holds several values of {', '.join(open_dims)}: say which one you quote, or add --filter", tool=TOOL)
    save(a, f"{office}_{cube.ref}_{'_'.join(a.filter or [])}_{a.since or ''}_{a.until or ''}", to_csv(rows), got, facts, dataset=f"{office}:{cube.ref}", title=cube.title,
         last_update=cube.updated or None, page=cube.page, credit=credit, **{k: v for k, v in {**cube.facts, **more}.items() if v})


def show_dims(a: argparse.Namespace, cube: Cube) -> None:
    if not a.dim:
        for d in cube.dims:
            emit({"dim": d.id, "name": d.name, "codes": len(d.codes), "for_example": dict([*d.codes.items()][-3:] if d.time else [*d.codes.items()][:5])})
        return
    d = find_dim(cube.dims, a.dim)
    show([{"code": c, "name": n} for c, n in d.codes.items() if matches(a.grep or "", c, n)], a.limit, f"{a.grep!r} among the codes of {d.id}")


def add_table_commands(sub: Any, example: str, dims_fn: Any, data_fn: Any, **defaults: Any) -> None:
    """The commands `dims` and `data` of an office."""
    p = sub.add_parser("dims", help="The dimensions of a table, or the codes of one of them, for --filter")
    p.add_argument("table", help=f"Table as `search` prints it, e.g. {example}")
    p.add_argument("--dim", help="List the codes of this dimension")
    p.add_argument("--grep", help="Only codes with these words")
    p.add_argument("--limit", type=limit_arg, default=40)
    p.set_defaults(fn=dims_fn, **defaults)
    p = sub.add_parser("data", help="Figures of one table as CSV")
    p.add_argument("table", help=f"Table as `search` prints it, e.g. {example}")
    p.add_argument("--filter", action="append", help="DIM=VAL[,VAL], in any order (repeatable); `dims` shows the names and codes")
    add_period(p)
    add_out(p)
    p.set_defaults(fn=data_fn, **defaults)
