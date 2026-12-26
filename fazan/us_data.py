"""Records from the open data portals of US cities and states that run on Socrata: which sets there are, what their columns mean, and the rows of one building, case, licence or day.

Registered as `fazan law us-data ...` by fazan/law.py. These are records and no law. A set shows only what it holds today, so the
question and its day are saved with the rows. A condition is always needed: this answers one question and never copies a set.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import html
import json
import re
from typing import Any

from fazan import passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info, safe_filename, write_artifact
from fazan._law import FRESH_S
from fazan.es_sources import _row
from fazan.stored import local_day

TOOL = "law"
CATALOG = "https://api.us.socrata.com/api/catalog/v1"
SET_ID = r"[a-z0-9]{4}-[a-z0-9]{4}"
MAX_ROWS = 200
MAX_BYTES = 5_000_000  # a set without a limit sent 95 MB
# Only US governments get a name that ends in .gov. These portals of cities have another one.
PORTALS = ("data.cityofnewyork.us", "data.cityofchicago.org", "data.lacity.org", "data.sfgov.org", "data.kcmo.org")
NOTE = passages.note("Fazan")
NO_VALUE = "[no value]"
# What a set can be, by the word the portal has for it. Only the first two have rows to ask for.
WHAT = {
    "dataset": "table", "filter": "part of another table", "map": "map", "file": "file", "href": "link to another site", "federated_href": "link to another site",
    "chart": "chart", "story": "web page", "calendar": "calendar", "visualization": "chart", "form": "form", "measure": "measure",
}
_ASKABLE = ("text", "number", "calendar_date", "checkbox")
_PRINTED = (*_ASKABLE, "date", "money", "percent", "double", "url", "email", "phone", "point", "location", "row_identifier")  # shapes on a map can be very large


class _Number(str):
    """A number as the source wrote it."""


def _portal(name: str) -> str:
    host = re.sub(r"^https?://", "", name.strip().lower()).rstrip("/")
    if host not in PORTALS and not re.fullmatch(r"(?:[a-z0-9-]+\.)+gov", host):
        die(f"{name!r} is not known as a portal of a US city or state: use an address that ends in .gov, such as data.ny.gov or data.texas.gov, or one of {', '.join(PORTALS)}", EXIT_USAGE, tool=TOOL)
    return host


def _flat(text: Any) -> str:
    """Text on one line. splitlines also knows the rare line ends at which the checker would begin a new line."""
    return " ".join(part.strip() for part in str(text or "").splitlines() if part.strip())


def _plain(text: Any) -> str:
    """The same without the tags that some publishers put in a description."""
    return " ".join(html.unescape(re.sub(r"</?[a-zA-Z][^<>]*>", " ", str(text or ""))).split())


def _ask(url: str, params: Any, what: str) -> tuple[int, Any, dict[str, str], str, bytes]:
    status, body, headers, final_url = cached_get(url, params=params, headers={"Accept": "application/json"}, ttl_s=FRESH_S, min_interval_s=1.0, largest=MAX_BYTES, tool=TOOL)
    try:
        data = json.loads(body.decode("utf-8"), parse_float=_Number, parse_int=_Number)
    except ValueError:
        die(f"{what} HTTP {status}: the answer is not JSON. Is this a portal that runs on Socrata?", EXIT_UPSTREAM, tool=TOOL)
    return status, data, headers, final_url, body


def _told(data: Any) -> str:
    return _flat(data.get("message") or data.get("error"))[:240] if isinstance(data, dict) else ""


def _licence(stated: Any) -> str:
    name = stated.get("name") if isinstance(stated, dict) else stated
    return _flat(name) or "not stated"


def _made_by(provenance: Any) -> bool | None:
    """Whether the authority made the set. A user of the portal can publish one there too."""
    return {"official": True, "community": False}.get(str(provenance).lower())


# ---------------- search ----------------


def cmd_search(a: argparse.Namespace) -> None:
    if not 1 <= a.limit <= 50:
        die("--limit must be from 1 to 50", EXIT_USAGE, tool=TOOL)
    portals = list(dict.fromkeys(_portal(p) for p in a.portal))
    shown = 0
    for portal in portals:
        params = {"domains": portal, "search_context": portal, "q": a.query, "limit": str(a.limit)}
        status, data, *_ = _ask(CATALOG, params, "Socrata's catalogue")
        if status == 404:
            die(f"Socrata's catalogue does not know the portal {portal}: {_told(data)}", EXIT_NOT_FOUND, tool=TOOL)
        if status != 200 or not isinstance(data, dict) or not isinstance(data.get("results"), list):
            die(f"Socrata's catalogue HTTP {status} for {portal}: {_told(data) or 'no list of results'}", EXIT_UPSTREAM, tool=TOOL)
        rows = [r for r in data["results"] if r["metadata"].get("domain") == portal]  # without `domains` it mixes in other places
        info(f"{portal}: {data.get('resultSetSize', '?')} sets found, {len(rows)} shown", tool=TOOL)
        shown += len(rows)
        for r in rows:
            about = r["resource"]
            what = WHAT.get(about.get("type"), str(about.get("type")))
            _row(
                id=about["id"], title=_flat(about.get("name")), what=what, publisher=_flat(about.get("attribution")) or "not stated", official=_made_by(about.get("provenance")),
                updated=(about.get("data_updated_at") or "not stated")[:10], licence=_licence(r["metadata"].get("license")), portal=portal, citation_url=f"https://{portal}/d/{about['id']}",
                fetch=f"fazan law us-data show {about['id']} --portal {portal}",
            )
    if not shown:
        die(f"No set matched {a.query!r} on {', '.join(portals)}. That does not show that the authority keeps no such records", EXIT_NOT_FOUND, tool=TOOL)


# ---------------- one set ----------------


def _about(portal: str, set_id: str) -> dict[str, Any]:
    """What the portal says of a set, with its columns."""
    if not re.fullmatch(SET_ID, set_id):
        die(f"{set_id!r} is not the id of a set: it looks like ab12-cd34 (from `fazan law us-data search`)", EXIT_USAGE, tool=TOOL)
    status, data, _, final_url, _ = _ask(f"https://{portal}/api/views/{set_id}.json", None, portal)
    if status == 404:
        die(f"{portal} has no set {set_id}", EXIT_NOT_FOUND, tool=TOOL)
    if status != 200 or not isinstance(data, dict):
        die(f"{portal} HTTP {status} for set {set_id}: {_told(data)}", EXIT_UPSTREAM, tool=TOOL)
    if data.get("id") != set_id or not final_url.startswith(f"https://{portal}/"):
        die(f"{portal} answered with another set than {set_id}: {final_url}", EXIT_UPSTREAM, tool=TOOL)
    kind, stamp = str(data.get("assetType")), str(data.get("rowsUpdatedAt") or "")
    return {
        "id": set_id,
        "title": _flat(data.get("name")),
        "what": WHAT.get(kind, kind),
        "has_rows": kind in ("dataset", "filter") and data.get("viewType") == "tabular",
        "publisher": _flat(data.get("attribution")) or "not stated",
        "official": _made_by(data.get("provenance")),
        "updated": datetime.fromtimestamp(int(stamp), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if stamp.isdigit() else "not stated",
        "licence": _licence(data.get("license")),
        "description": _plain(data.get("description")),
        "from_set": data.get("modifyingViewUid") if kind != "dataset" else None,
        "columns": [
            {"column": str(c.get("fieldName")), "name": _flat(c.get("name")), "type": str(c.get("dataTypeName")), "meaning": _plain(c.get("description")) or "not stated"}
            for c in data.get("columns") or []
        ],
    }


def _no_rows(portal: str, about: dict[str, Any]) -> str:
    source = f". Its rows are in the set {about['from_set']}" if about["from_set"] else ""
    return f"{about['id']} ({about['title']}) is a {about['what']}, not a table, so there are no rows to ask for and it was not fetched{source}. A person can open it: https://{portal}/d/{about['id']}"


def cmd_show(a: argparse.Namespace) -> None:
    portal = _portal(a.portal)
    about = _about(portal, a.id)
    text = about["description"]
    _row(
        **{k: about[k] for k in ("id", "title", "what", "publisher", "official", "updated", "licence")},
        about=text if len(text) <= 300 else text[:300] + "…", portal=portal, citation_url=f"https://{portal}/d/{a.id}",
    )
    if not about["has_rows"]:
        return info(_no_rows(portal, about), tool=TOOL)
    for c in about["columns"]:
        if _printable(c):
            _row(**c, where=c["type"] in _ASKABLE)
    if about["from_set"]:
        info(f"this is a part of the set {about['from_set']}: rows can be missing here", tool=TOOL)


def _printable(column: dict[str, str]) -> bool:
    """Leaves out shapes, and what Socrata adds itself (`:@computed_region_...`). The name goes into a query, so its form is checked."""
    return column["type"] in _PRINTED and bool(re.fullmatch(r"[a-z_][a-z0-9_]*", column["column"]))


# ---------------- rows ----------------


def _condition(text: str, columns: list[dict[str, str]]) -> tuple[dict[str, str], str, str]:
    """(column, value, the condition in SoQL) of COLUMN=VALUE. The column has to be one of the set, and the value is quoted or has a fixed form."""
    name, sep, value = (part.strip() for part in text.partition("="))
    if not sep or not name or not value or not value.isprintable():
        die(f"--where must be COLUMN=VALUE, got {text!r}", EXIT_USAGE, tool=TOOL)
    found = [c for c in columns if c["column"] == name.lower()] or [c for c in columns if c["name"].lower() == name.lower()]
    if len(found) != 1:
        die(f"the set has no column {name!r}. Its columns: {', '.join(c['column'] for c in columns)}", EXIT_USAGE, tool=TOOL)
    column = found[0]
    field, kind = f"`{column['column']}`", column["type"]
    if kind == "text":
        return column, value, f"{field} = '" + value.replace("'", "''") + "'"
    if kind == "number" and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", value):
        return column, value, f"{field} = {value}"
    if kind == "checkbox" and value.lower() in ("true", "false"):
        return column, value.lower(), f"{field} = {value.lower()}"
    if kind == "calendar_date" and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            after = date.fromisoformat(value) + timedelta(days=1)
        except (ValueError, OverflowError):
            die(f"{value!r} is not a real date", EXIT_USAGE, tool=TOOL)
        return column, value, f"{field} >= '{value}T00:00:00.000' AND {field} < '{after}T00:00:00.000'"
    form = {"number": "a number", "checkbox": "true or false", "calendar_date": "a day as YYYY-MM-DD"}.get(kind)
    die(f"{column['column']} needs {form}, got {value!r}" if form else f"{column['column']} is of the type {kind}, which cannot be asked for: use another column", EXIT_USAGE, tool=TOOL)
    raise AssertionError("unreachable")


def _fits(row: dict[str, Any], column: dict[str, str], value: str) -> bool:
    """Whether a row that came back is one that was asked for."""
    held = row.get(column["column"])
    if column["type"] == "number":
        try:
            return Decimal(str(held)) == Decimal(value)
        except InvalidOperation:
            return False
    if column["type"] == "calendar_date":
        return str(held).startswith(value)
    return str(held).strip().casefold() == value.casefold()


def _json(value: Any) -> str:
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_json(k)}: {_json(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(map(_json, value)) + "]"
    return value if isinstance(value, _Number) else json.dumps(value, ensure_ascii=False)


def _printed(value: Any) -> str:
    if value is None or value == "":
        return NO_VALUE
    if isinstance(value, bool):
        return str(value).lower()
    return _flat(value if isinstance(value, str) else _json(value)) or NO_VALUE


def _rows(portal: str, set_id: str, params: dict[str, str]) -> tuple[list[dict[str, Any]], str, str, bytes]:
    status, data, headers, final_url, body = _ask(f"https://{portal}/resource/{set_id}.json", params, portal)
    if status != 200 or not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        die(f"{portal} HTTP {status} for the rows of {set_id}: {_told(data) or 'no list of rows'}", EXIT_UPSTREAM, tool=TOOL)
    return data, headers[RETRIEVED_AT], final_url, body


def cmd_rows(a: argparse.Namespace) -> None:
    if not 1 <= a.limit <= MAX_ROWS:
        die(f"--limit must be from 1 to {MAX_ROWS}: this answers one question and does not copy a set", EXIT_USAGE, tool=TOOL)
    portal = _portal(a.portal)
    about = _about(portal, a.id)
    if not about["has_rows"]:
        die(_no_rows(portal, about), EXIT_NOT_FOUND, tool=TOOL)
    columns = [c for c in about["columns"] if _printable(c)]
    asked = [_condition(text, columns) for text in a.where]
    if len({c["column"] for c, _, _ in asked}) < len(asked):
        die("each column can have one --where only", EXIT_USAGE, tool=TOOL)
    where = " AND ".join(soql for _, _, soql in asked)
    # One row more than wanted tells whether there are more. `:id` keeps the order the same.
    rows, retrieved_at, final_url, body = _rows(portal, a.id, {"$select": ", ".join(f"`{c['column']}`" for c in columns), "$where": where, "$order": ":id", "$limit": str(a.limit + 1)})
    if wrong := next((c["column"] for r in rows for c, value, _ in asked if not _fits(r, c, value)), None):
        die(f"{portal} answered with rows that do not fit the condition on {wrong}: nothing was saved", EXIT_UPSTREAM, tool=TOOL)
    found, more = len(rows), len(rows) > a.limit
    if more:
        counted, *_ = _rows(portal, a.id, {"$select": "count(*) AS n", "$where": where, "$limit": "1"})
        if len(counted) != 1 or not str(counted[0].get("n")).isdigit() or int(counted[0]["n"]) < found:
            die(f"{portal} did not say how many rows there are: nothing was saved", EXIT_UPSTREAM, tool=TOOL)
        found, rows = int(counted[0]["n"]), rows[: a.limit]

    question = " and ".join(f'{c["column"]} = "{value}"' for c, value, _ in asked)
    day = local_day(retrieved_at)
    left_out = [c["column"] for c in about["columns"] if not _printable(c) and not c["column"].startswith(":")]
    notes = ["These are records of an authority, not law. The set shows only what it held on the day it was asked, and can be corrected later."]
    if not rows:
        notes.append(f"No row was found for {question}. That does not show that nothing happened: the set can write the value in another way, start later or miss a record.")
    if more:
        notes.append(f"{found - len(rows)} more rows fit the question and are not printed.")
    if about["from_set"]:
        notes.append(f"This is a part of the set {about['from_set']}: rows can be missing here.")
    if about["official"] is not True:
        notes.append("The portal does not mark this set as made by the authority.")
    page = f"https://{portal}/d/{a.id}"
    head = {
        "Portal": portal, "Publisher": about["publisher"], "Asked on": f"{day[:4]}-{day[4:6]}-{day[6:]}", "Set last updated": about["updated"], "Licence": about["licence"],
        "Query": f"`{where.replace('`', '')}`", "Columns left out": ", ".join(left_out), "Citation URL": page,
    }
    parts = [
        f"# {about['title']}\n", "".join(f"- **{k}:** {v}\n" for k, v in head.items() if v), "---\n",
        f"## The question\n\nSet: {about['title']} ({a.id}) on {portal}\n\nQuestion: {question}\n\nRows found: {found}\n\nRows printed: {len(rows)}\n",
        "\n".join(NOTE + n + "\n" for n in notes), f"{passages.ROWS}\n",
        *(f"### Row {i} of {found}\n\n" + "\n".join(f"{c['column']}: {_printed(row.get(c['column']))}\n" for c in columns) for i, row in enumerate(rows, 1)),
    ]
    # Two questions must not share a file, also when their names look the same without the signs a file name cannot have.
    mark = hashlib.sha256(json.dumps([where, a.limit]).encode()).hexdigest()[:8]
    name = safe_filename("_".join([portal, a.id, *(f"{c['column']}_{value}" for c, value, _ in asked)]), 100)
    write_artifact(
        a.out, f"{name}_{mark}.md", "\n".join(parts), kind="document", source_url=final_url, retrieved_at=retrieved_at, source_bytes=body, citation_url=page, version_or_as_of=day,
        extra={
            "id": f"{portal}/{a.id}", "jurisdiction": "us", "official": about["official"], "title": about["title"], "publisher": about["publisher"], "portal": portal, "dataset": a.id, "question": question,
            "set_updated": about["updated"], "licence": about["licence"], "rows_found": found, "rows_printed": len(rows), "more_rows": more, "format": "markdown_from_json",
        },
    )
    for told in notes[1:]:
        info(told + (" Add another --where" if told.endswith("not printed.") else ""), tool=TOOL)


def add_parser(top: Any) -> None:
    about = "Records of US cities and states from their open data portals (Socrata): housing violations, licences, hearings. No law"
    care = " Ask for a building, a case, a licence or a day. Sets can hold personal data: do not use this to look up private people."
    group = top.add_parser("us-data", help=about, description=f"{about}.{care}").add_subparsers(dest="cmd", required=True)
    portal = "Address of the portal: data.cityofnewyork.us, data.ny.gov, data.texas.gov ..."

    p = group.add_parser("search", help="Find sets by the words of their title and description")
    p.add_argument("query")
    p.add_argument("--portal", action="append", required=True, help=f"{portal} (repeatable)")
    p.add_argument("--limit", type=int, default=10, help="Sets per portal (default 10, at most 50)")
    p.set_defaults(fn=cmd_search)

    p = group.add_parser("show", help="What a set is and what its columns mean, without rows")
    p.add_argument("id", help="Id of the set, such as ab12-cd34")
    p.add_argument("--portal", required=True, help=portal)
    p.set_defaults(fn=cmd_show)

    p = group.add_parser("rows", help="Save the rows of one building, case, licence or day", description=f"Save the rows that fit a condition.{care}")
    p.add_argument("id", help="Id of the set, such as ab12-cd34")
    p.add_argument("--portal", required=True, help=portal)
    p.add_argument("--where", action="append", required=True, metavar="COLUMN=VALUE", help="The exact value, or YYYY-MM-DD for a date (repeatable; all have to fit). Columns: `fazan law us-data show`")
    p.add_argument("--limit", type=int, default=50, help=f"Rows to print (default 50, at most {MAX_ROWS})")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_rows)
