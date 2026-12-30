"""Series from DBnomics for `fazan stats`: a copy of the figures of about ninety offices, for those that Fazan does not read directly.

A copy is no official source. Each record names the office, the day of the copy and the end of the series. DBnomics announced in December 2025 that
questions without a key will be blocked (https://dbnomics.discourse.group/t/dbnomics-site-update-new-features-and-improvements/984), but nothing it
publishes says how a program sends one (documentation, OpenAPI, source code and Python client, read on 29 December 2026): so Fazan sends none.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime
import re
from typing import Any
from urllib.parse import quote

from fazan._http import EXIT_NOT_FOUND, EXIT_USAGE, info, parse_json
from fazan._stats import TOOL, Answer, Row, add_out, add_period, add_search, check, days, fetch, in_order, limit_arg, save, show, stop, to_csv, within

API = "https://api.db.nomics.world/v22/"
SITE = "https://db.nomics.world/"
CREDIT = ("Copy from DBnomics, no official source: check the figure at the office before you quote it. The figures keep the licence of the office; the collections of DBnomics are "
          "under the Open Database License (ODbL). https://docs.db.nomics.world/legal-terms/")
DIRECT = {  # offices that Fazan reads itself
    "BEA": "bea", "BLS": "bls", "BOE": "boe", "BUBA": "bundesbank", "ECB": "ecb", "Eurostat": "eurostat", "FED": "fed", "ILO": "ilo", "IMF": "imf", "INE-SPAIN": "ine", "INSEE": "insee",
    "ISTAT": "istat", "OECD": "oecd", "ONS": "ons", "SCB": "scb", "STATCAN": "statcan", "UNDATA": "undata", "WB": "worldbank",
}
WARN_TERMS = {"WHO": "the WHO allows the use of its data for public health purposes only", "BIS": "the terms of the BIS allow no commercial use", "IMF": "the IMF wants to be asked first (copyright@imf.org)"}
OLD_COPY = 180  # days since DBnomics last took the dataset
LATE = {"annual": 730, "bi-annual": 400, "quarterly": 270, "monthly": 120, "weekly": 45, "daily": 30}  # days after the end of the last period


def ask(path: str, nothing: str, **params: Any) -> tuple[dict[str, Any], Answer]:
    got = fetch(API + path, "DBnomics", params=params or None, may_fail=(401, 402, 403, 404), no_wait_429=True)
    if got.status == 404:
        stop(nothing, EXIT_NOT_FOUND)
    if got.status != 200:
        stop(f"DBnomics refused the question (HTTP {got.status}): {got.said()}. It announced that it will want a key from everybody, and Fazan cannot send one yet: ask the office itself")
    j = parse_json(got.body, "DBnomics", tool=TOOL)
    if not isinstance(j, dict) or j.get("errors"):
        stop(f"DBnomics sent an error: {str(j.get('errors') if isinstance(j, dict) else j)[:300]}")
    return j, got


def _docs(j: dict[str, Any], part: str) -> tuple[list[Row], int]:
    box = j.get(part)
    if not isinstance(box, dict) or not isinstance(box.get("docs"), list) or not isinstance(box.get("num_found"), int):
        stop(f"DBnomics sent an unexpected answer: {str(j)[:200]}")
    return box["docs"], box["num_found"]


def day_of(text: Any) -> date | None:
    try:
        return datetime.fromisoformat(str(text)).date()
    except ValueError:
        return None


def directly(provider: str) -> str | None:
    word = next((w for code, w in DIRECT.items() if code.lower() == provider.lower()), None)
    return f"fazan stats {word}" if word else None


def copied(indexed: Any, today: date) -> str:
    """Why the copy may be old, "" when it is recent."""
    day = day_of(indexed)
    if day is None:
        return "DBnomics does not say when it copied this dataset, so its age is not known"
    age = (today - day).days
    return f"OLD COPY: DBnomics last took this dataset on {day.isoformat()}, {age} days ago" if age > OLD_COPY else ""


def _more(shown: int, count: int) -> None:
    if count > shown:
        info(f"{count} hits, the first {shown} are shown: use more words, or raise --limit", tool=TOOL)


def cmd_search(a: argparse.Namespace) -> None:
    query, today = " ".join(a.query), date.today()
    if a.limit > 100:
        stop("--limit is 100 at most here", EXIT_USAGE)
    j, _ = ask("search", "DBnomics has no search", q=query, limit=a.limit)
    docs, count = _docs({"results": j.get("results")}, "results")
    show([{"dataset": f"{d['provider_code']}/{d['code']}", "title": d.get("name"), "office": d.get("provider_name"), "series": d.get("nb_series"),
           "copied_on": str(d.get("indexed_at") or "")[:10] or None, "old_copy": bool(copied(d.get("indexed_at"), today)), "read_the_office_itself": directly(d["provider_code"])} for d in docs],
         a.limit, f"{query!r} at DBnomics")
    _more(len(docs), count)


def _parts(text: str, count: int, example: str) -> list[str]:
    path = text.strip().removeprefix(SITE).strip("/")
    parts = path.split("/", count - 1)
    if len(parts) != count or not all(parts) or re.search(r"[\s?#]", path) or ".." in path:
        what, where = ("dataset", "`fazan stats dbnomics search WORDS`") if count == 2 else ("series", "`fazan stats dbnomics series DATASET`")
        stop(f"{text!r} is not a DBnomics {what} ID: copy it from {where}, e.g. {example}", EXIT_USAGE)
    return parts


def cmd_series(a: argparse.Namespace) -> None:
    provider, code = _parts(a.dataset, 2, "CSO/CPM01")
    if a.limit > 100:
        stop("--limit is 100 at most here: use more words", EXIT_USAGE)
    query = " ".join(a.grep)
    j, _ = ask(f"series/{quote(provider)}/{quote(code)}", f"DBnomics has no dataset {provider}/{code}: `fazan stats dbnomics search` finds one", limit=a.limit, **({"q": query} if query else {}))
    docs, count = _docs(j, "series")
    if why := copied((j.get("dataset") or {}).get("indexed_at"), date.today()):
        info(f"WARNING: {why}", tool=TOOL)
    if word := directly(provider):
        info(f"Fazan reads this office itself: {word}", tool=TOOL)
    show([{"series": f"{d['provider_code']}/{d['dataset_code']}/{d['series_code']}", "title": d.get("series_name")} for d in docs], a.limit,
         f"{query!r} among the series of {provider}/{code}")
    _more(len(docs), count)


def cmd_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    asked = _parts(a.series, 3, "CSO/CPM01/CPM01C07.-")
    name = "/".join(asked)
    # The code of one series goes into the address; a code with holes (M..FR) would mean many.
    j, got = ask("series/" + "/".join(quote(p, safe="") for p in asked), f"DBnomics has no series {name}: `fazan stats dbnomics series {asked[0]}/{asked[1]}` lists them", observations=1, limit=2)
    docs, count = _docs(j, "series")
    if count != 1 or len(docs) != 1:
        stop(f"{name} matches {count} series, but Fazan saves one at a time. Pick one from `fazan stats dbnomics series {asked[0]}/{asked[1]}`", EXIT_USAGE)
    s, about, office = docs[0], j.get("dataset") or {}, j.get("provider") or {}
    if [str(s.get(k)).lower() for k in ("provider_code", "dataset_code", "series_code")] != [p.lower() for p in asked]:
        stop(f"DBnomics sent {s.get('provider_code')}/{s.get('dataset_code')}/{s.get('series_code')} instead of {name}: nothing was saved")
    periods, values = s.get("period"), s.get("value")
    if not isinstance(periods, list) or not isinstance(values, list) or len(periods) != len(values):
        stop("DBnomics sent a series whose periods and figures do not match: nothing was saved")
    freq = s.get("@frequency")
    rows = [{"series": name, "title": s.get("series_name"), "frequency": freq, "period": p, "value": "" if v in ("NA", None) else v} for p, v in zip(periods, values)]
    whole = [r for r in rows if r["value"] != ""]
    if not whole:
        stop(f"DBnomics has no figure in {name}", EXIT_NOT_FOUND)
    kept = within(rows, "period", a.since, a.until, "DBnomics")
    ends = max((r["period"] for r in whole), key=lambda p: days(p)[1])
    if not any(r["value"] != "" for r in kept):
        stop(f"DBnomics has no figure in {name} for these dates: its copy goes from {whole[0]['period']} to {ends}", EXIT_NOT_FOUND)
    facts = check(kept, "DBnomics", series=["series"], wanted={"series": [name]}, period="period", value="value", since=a.since, until=a.until)
    today, indexed = date.today(), s.get("indexed_at") or about.get("indexed_at")
    old = [why] if (why := copied(indexed, today)) else []
    if (late := (today - days(ends)[1]).days) > LATE.get(str(freq), 730):
        old.append(f"OLD FIGURES: the series ends at {ends}, {late} days ago. The office may have newer ones, or have ended or renamed it")
    facts["notes"] += old
    facts["complete"] = not facts["notes"]
    provider = str(s["provider_code"])
    source = about.get("source_href") or office.get("website")
    itself = directly(provider)
    who = office.get("name") or about.get("provider_name")
    if not who:
        stop(f"DBnomics does not say whose figures {name} are: nothing was saved")
    info(f"this is a copy. The figures are of {who}: check them there before you quote them ({source or 'no address given'})", tool=TOOL)
    if itself:
        info(f"Fazan reads this office itself: `{itself} --help`", tool=TOOL)
    if provider in WARN_TERMS:
        info(f"WARNING: {WARN_TERMS[provider]}", tool=TOOL)
    save(a, f"dbnomics_{name}_{a.since or ''}_{a.until or ''}", to_csv(kept), [got], facts, dataset=f"dbnomics:{asked[0]}/{asked[1]}",
         as_of=f"{facts['first_period']}-{facts['last_period']}, as copied on {str(indexed)[:10] if indexed else 'an unknown day'}", title=f"{about.get('name') or s.get('dataset_name')}: {s.get('series_name')}",
         official=False, copy_of=who, check_at=source, copied_on=str(indexed or "")[:10] or None, series_ends=ends, old_copy=bool(old), read_the_office_itself=itself,
         terms_of_the_office=office.get("terms_of_use"), **({"warning_on_terms": WARN_TERMS[provider]} if provider in WARN_TERMS else {}),
         page=SITE + "/".join(quote(str(s[k]), safe="") for k in ("provider_code", "dataset_code", "series_code")), credit=f"Figures: {who}. {CREDIT}")


def add_parsers(top: Any) -> None:
    sub = top.add_parser("dbnomics", help="Copies of the series of about 90 offices (DBnomics), for those not read directly; no official source").add_subparsers(dest="cmd", required=True)
    add_search(sub, "search", "Find a dataset by words; says whose it is, when it was copied, and whether Fazan reads that office itself").set_defaults(fn=cmd_search)
    p = sub.add_parser("series", help="The series of a dataset")
    p.add_argument("dataset", help="Dataset as `search` prints it, e.g. CSO/CPM01")
    p.add_argument("grep", nargs="*", help="Only series with these words")
    p.add_argument("--limit", type=limit_arg, default=25)
    p.set_defaults(fn=cmd_series)
    p = sub.add_parser("data", help="One series as CSV")
    p.add_argument("series", help="Series as `series` prints it, e.g. CSO/CPM01/CPM01C07.-")
    add_period(p)
    add_out(p)
    p.set_defaults(fn=cmd_data)
