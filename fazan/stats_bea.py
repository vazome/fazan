"""Figures of the US Bureau of Economic Analysis for `fazan stats`: national accounts, income by state and county, industries, trade.

Built from the BEA's user guide of 20 April 2026 (https://apps.bea.gov/api/_pdf/bea_web_service_api_user_guide.pdf). The BEA wants the key in
the address, repeats it in every answer, and sends its errors with HTTP 200.
Tried with a key on 29 December 2026: NIPA by year, quarter and month, Regional, GDPbyIndustry and ITA. A new key may answer "not active" for a while after the link in the email was opened.
"""
from __future__ import annotations

import argparse
from datetime import date
import re
from typing import Any
from urllib.parse import urlencode

from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, info, parse_json
from fazan._stats import TOOL, Answer, Row, add_out, add_search, check, code_of, days, fetch, in_order, key_of, limit_arg, matches, save, show, stop, to_csv, words, year_arg

API = "https://apps.bea.gov/api/data"
KEY = "BEA_API_KEY"
GET_KEY = "Free: register at https://apps.bea.gov/API/signup/ and open the link in the email that comes, which makes the key active"
NOTICE = "This product uses the Bureau of Economic Analysis (BEA) Data API but is not endorsed or certified by BEA."
CREDIT = f"Source: U.S. Bureau of Economic Analysis. {NOTICE} Do not change the figures and still name the BEA as the source. https://apps.bea.gov/API/_pdf/bea_api_tos.pdf"
TABLES = {"nipa": "TableName", "niunderlyingdetail": "TableName", "fixedassets": "TableName", "regional": "TableName", "gdpbyindustry": "TableID", "underlyinggdpbyindustry": "TableID",
          "inputoutput": "TableID"}  # what the dataset calls its table; the others have none
SEARCHED = "NIPA,Regional,GDPbyIndustry"
DATASETS = "NIPA, NIUnderlyingDetail, FixedAssets, Regional, GDPbyIndustry, UnderlyingGDPbyIndustry, InputOutput, ITA, IIP, MNE, IntlServTrade, IntlServSTA"
KNOWN_DATASETS = [d.strip() for d in DATASETS.split(",")]
TABLE_DATASETS = [d for d in KNOWN_DATASETS if d.lower() in TABLES]
OTHER_DATASETS = [d for d in KNOWN_DATASETS if d.lower() not in TABLES]
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4}


def _list(x: Any) -> list[Any]:
    """The BEA sends one thing alone, and several as a list."""
    return [] if x is None else x if isinstance(x, list) else [x]


def ask(method: str, **asked: str) -> tuple[dict[str, Any], Answer]:
    """The results of one question. The answer that comes back has neither the key nor an address with it."""
    key = key_of(KEY, "BEA", GET_KEY)
    params = {"method": method, **asked, "ResultFormat": "JSON"}
    got = fetch(API, "BEA", params=params, secret={"UserID": key}, ttl_s=0, no_wait_429=True)
    got = Answer(got.status, got.body, got.retrieved_at, f"{API}?{urlencode(params, safe=',')}")
    j = parse_json(got.body, "BEA", tool=TOOL)
    api = j.get("BEAAPI") if isinstance(j, dict) else None
    if not isinstance(api, dict):
        stop(f"the BEA sent an unexpected answer: {got.said()}")
    parts = _list(api.get("Results"))
    for part in [api, *parts]:
        for e in _list(part.get("Error") if isinstance(part, dict) else None):
            _refused(e)
    if not parts or not all(isinstance(p, dict) for p in parts):
        stop(f"the BEA sent an answer without results: {got.said()}")
    if len(parts) > 1:
        stop("the BEA sent several results in one answer: ask for one table at a time")
    return parts[0], got


def _refused(e: Any) -> None:
    said = str(e.get("APIErrorDescription") or e) if isinstance(e, dict) else str(e)
    more = "; ".join(str(d.get("Description") if isinstance(d, dict) else d) for d in _list(e.get("ErrorDetail"))) if isinstance(e, dict) else ""
    code = str(e.get("APIErrorCode") or "") if isinstance(e, dict) else ""
    whole = " ".join(f"{said} {more}".split())[:400]
    if code in ("1", "4") or "userid" in said.lower():
        stop(f"the BEA did not accept the key in {KEY}: {whole} {GET_KEY}", EXIT_CREDS)
    stop(f"the BEA did not answer the question (its error {code or 'without a number'}): {whole}", EXIT_NOT_FOUND if re.search(r"no data exist", whole, re.I) else EXIT_UPSTREAM)


def _values(dataset: str, name: str, given: dict[str, str]) -> list[tuple[str, str]]:
    """The values of a parameter: code and meaning. Each dataset calls the code by another name."""
    found, _ = ask("GetParameterValuesFiltered", DatasetName=dataset, TargetParameter=name, **given) if given else ask("GetParameterValues", DatasetName=dataset, ParameterName=name)
    out = []
    for v in _list(found.get("ParamValue")):
        low = {k.lower(): str(x) for k, x in v.items()} if isinstance(v, dict) else {}
        code = low.get("key") or low.get(name.lower()) or low.get("tablename") or low.get("tableid")
        if not code:
            stop(f"the BEA sent a value of {name} that Fazan cannot read: {str(v)[:200]}")
        out.append((code, low.get("desc") or low.get("description") or ""))
    if not out:
        stop(f"the BEA lists no value for {name} of {dataset}", EXIT_NOT_FOUND)
    return out


def _filters(given: list[str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for f in given or []:
        name, eq, values = f.partition("=")
        if not eq or not re.fullmatch(r"[A-Za-z]+", name.strip()):
            stop(f"--filter must be NAME=VALUE[,VALUE], got {f!r}", EXIT_USAGE)
        if name.strip().lower() in ("userid", "method", "datasetname", "resultformat", "jsonp", "year"):
            stop(f"--filter {name}: this is no filter; years go in --since and --until", EXIT_USAGE)
        if name.strip().lower() in {x.lower() for x in out}:
            stop(f"--filter {name} is given twice: write {name}=A,B", EXIT_USAGE)
        out[name.strip()] = ",".join(words(values, f"--filter {name}"))
    return out


def cmd_search(a: argparse.Namespace) -> None:
    query, found, count = " ".join(a.query), [], 0
    for dataset in words(a.dataset, "--dataset"):
        if dataset.lower() not in TABLES:
            if dataset.lower() not in {d.lower() for d in KNOWN_DATASETS}:
                stop(
                    f"{dataset!r} is not a BEA dataset. Datasets with tables to search: {', '.join(TABLE_DATASETS)}. "
                    f"Other datasets (use `dims` and `data`): {', '.join(OTHER_DATASETS)}",
                    EXIT_USAGE,
                )
            stop(
                f"{dataset} has no tables to search. Run `fazan stats bea dims {dataset}` to see its filters, "
                f"or search one of: {', '.join(TABLE_DATASETS)}",
                EXIT_USAGE,
            )
        rows = _values(dataset, TABLES[dataset.lower()], {})
        count += len(rows)
        found += [{"table": f"{dataset}/{code}", "title": title} for code, title in rows if matches(query, code, title)]
    show(found, a.limit, f"{query!r} among the {count} tables of {a.dataset}")


def _table(text: str) -> tuple[str, dict[str, str]]:
    dataset, slash, table = text.strip().partition("/")
    if not re.fullmatch(r"[A-Za-z]+", dataset) or slash and not re.fullmatch(r"[A-Za-z0-9]+", table):
        stop(f"{text!r} is no table: write DATASET/TABLE, such as NIPA/T10101. Datasets: {DATASETS}", EXIT_USAGE)
    if slash and dataset.lower() not in TABLES:
        stop(f"{dataset} has no tables: write the dataset alone and use --filter; `fazan stats bea dims {dataset}` shows the names", EXIT_USAGE)
    return dataset, {TABLES[dataset.lower()]: table} if slash else {}


def cmd_dims(a: argparse.Namespace) -> None:
    dataset, table = _table(a.table)
    if a.dim:
        show([{"code": c, "name": n} for c, n in _values(dataset, a.dim, table) if matches(a.grep or "", c, n)], a.limit, f"{a.grep or 'values'!r} among the values of {a.dim}")
        return
    found, _ = ask("GetParameterList", DatasetName=dataset)
    show([{"filter": p.get("ParameterName"), "what": p.get("ParameterDescription"), "needed": str(p.get("ParameterIsRequiredFlag")) == "1", "if_left_out": p.get("ParameterDefaultValue") or None}
          for p in _list(found.get("Parameter"))], a.limit, f"what {dataset} takes")


def period(r: Row) -> str:
    """2025Q3 as 2025-Q3, 2025M7 as 2025-07. Industry tables have Year and Quarter in Roman figures."""
    text = str(r.get("TimePeriod") or "").strip()
    if not text:
        year, quarter = str(r.get("Year") or "").strip(), str(r.get("Quarter") or "").strip()
        text = f"{year}Q{ROMAN[quarter]}" if quarter in ROMAN else year if quarter in ("", year) else f"{year} {quarter}"
    if m := re.fullmatch(r"(\d{4})M(\d{1,2})", text):
        text = f"{m[1]}-{int(m[2]):02d}"
    text = re.sub(r"^(\d{4})Q(?=[1-4]$)", r"\1-Q", text)
    if days(text) is None:
        stop(f"the BEA sent a period that Fazan cannot read: {text!r}")
    return text


def number(sent: Any) -> str:
    """The figure without the commas; "" for (NA), (D), (L) and other marks."""
    text = str(sent if sent is not None else "").strip()
    return text.replace(",", "") if re.fullmatch(r"-?(?:\d{1,3}(?:,\d{3})+|\d+)?(?:\.\d+)?", text) and re.search(r"\d", text) else ""


def _data(dataset: str, asked: dict[str, str]) -> tuple[dict[str, Any], list[Answer]]:
    """The rows and notes of a question. The BEA takes one LineCode in a request (its error 41), so each line is a request of its own."""
    name = next((n for n in asked if n.lower() == "linecode"), "")
    lines = asked[name].split(",") if name else []
    if len(lines) > 1 and "ALL" in [x.upper() for x in lines]:
        stop(f"--filter {name}: ALL stands for every line, so write it alone", EXIT_USAGE)
    parts, got = [], []
    for line in lines or [""]:
        if len(lines) > 1:
            info(f"asking for line {line}", tool=TOOL)
        part, answer = ask("GetData", DatasetName=dataset, **{**asked, **({name: line} if name else {})})
        parts.append(part)
        got.append(answer)
    notes: list[Any] = []
    for part in parts:
        notes += [n for n in _list(part.get("Notes")) if n not in notes]
    return {**parts[0], "Data": [r for part in parts for r in _list(part.get("Data"))], "Notes": notes}, got


def cmd_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    dataset, table = _table(a.table)
    given = {**table, **_filters(a.filter)}
    if dataset.lower() in TABLES and not table:
        stop(f"which table? Write {dataset}/TABLE: `fazan stats bea search WORDS --dataset {dataset}` finds one", EXIT_USAGE)
    lines = words(a.line, "--line") if a.line else []
    known = {str(p.get("ParameterName")): p for p in _list(ask("GetParameterList", DatasetName=dataset)[0].get("Parameter")) if isinstance(p, dict)}
    by_low = {n.lower(): n for n in known}
    names = {n: code_of(n, known, f"the names that {dataset} takes") for n in given}
    if odd := [n for n, name in names.items() if name is None]:  # the BEA passes over a name that it does not know
        stop(f"{dataset} takes no {', '.join(odd)}: it takes {', '.join(known)}", EXIT_USAGE)
    asked = {str(names[n]): v for n, v in given.items()}
    if "year" not in by_low:
        stop(f"{dataset} takes no years, so Fazan cannot ask it", EXIT_USAGE)
    if gone := [n for n, p in known.items() if str(p.get("ParameterIsRequiredFlag")) == "1" and n not in asked and n.lower() != "year"]:
        stop(f"{dataset} also needs {', '.join(gone)}: add --filter {gone[0]}=VALUE; `fazan stats bea dims {a.table} --dim {gone[0]}` lists the values", EXIT_USAGE)
    years = range(int(a.since), int(a.until or date.today().year) + 1)
    if not years:
        stop(f"--since {a.since} is in the future: pick a year up to this year", EXIT_USAGE)
    found, got = _data(dataset, {**asked, by_low["year"]: ",".join(map(str, years))})
    rows = found["Data"]
    if not all(isinstance(r, dict) and "DataValue" in r for r in rows):
        stop(f"the BEA sent rows without a figure: {got[0].said()}")
    if len({frozenset(r) - {"NoteRef"} for r in rows}) > 1:
        stop("the BEA sent rows of different shape: the answer may be damaged, and nothing was saved")
    rows = [{**r, "period": period(r), "value": number(r["DataValue"])} for r in rows]
    if lines:
        if rows and "LineNumber" not in rows[0]:
            stop(f"{a.table} has no line numbers: leave out --line", EXIT_USAGE)
        rows = [r for r in rows if r["LineNumber"] in lines]
    if not rows:
        stop(f"the BEA has no figure for this question{' in line ' + ', '.join(lines) if lines else ''}", EXIT_NOT_FOUND)
    column = {c.lower(): c for c in rows[0]}
    wanted = {column[n.lower()]: v.split(",") for n, v in asked.items() if n.lower() in column and not _group(n, v)}
    unseen = [f"{n}={v}" for n, v in asked.items() if n.lower() not in column]
    if "frequency" not in column and (by := next((v.upper().split(",") for n, v in asked.items() if n.lower() == "frequency"), None)):  # the periods show it
        for r in rows:
            r["frequency"] = "Q" if "-Q" in r["period"] else "M" if "-" in r["period"] else "A"
        wanted["frequency"], unseen = by, [u for u in unseen if not u.lower().startswith("frequency=")]
    if table and "Code" in rows[0] and (line := next((v for n, v in asked.items() if n.lower() == "linecode"), "ALL")).upper() != "ALL":
        wanted["Code"], unseen = [f"{next(iter(table.values()))}-{one}" for one in line.split(",")], [u for u in unseen if not re.match(r"(?:LineCode|TableName)=", u, re.I)]
    if lines:
        wanted["LineNumber"] = lines
    names = [c for c in rows[0] if c not in ("DataValue", "NoteRef", "period", "value", "frequency", "TimePeriod", "Year", "Quarter", "CL_UNIT", "UNIT_MULT", "METRIC_NAME") and not re.search(r"descr|name$", c, re.I)]
    facts = check(rows, "BEA", series=[*names, *(["TableName"] if "TableName" in rows[0] else [])], wanted=wanted, period="period", value="value", since=a.since, until=a.until)
    if unseen:
        facts["notes"].append(f"the answer does not repeat {', '.join(unseen)}, so Fazan cannot show that the BEA kept to it")
    if blank := [r for r in rows if not r["value"]]:
        facts["notes"].append(f"marks in place of a figure: {', '.join(sorted({str(r['DataValue']) or '(empty)' for r in blank})[:5])}; bea_notes may say what they mean")
    facts["complete"] = not facts["notes"]
    notes = [" ".join(str(n.get("NoteText") or "").split())[:400] for n in _list(found.get("Notes")) if isinstance(n, dict)]
    unit = _unit(rows, found, notes)
    info(f"unit: {unit}", tool=TOOL)
    updated = next((m[1] for n in notes if (m := re.search(r"(?:LastRevised|Last updated): ([A-Z][a-z]+ \d{1,2}, \d{4})", n))), None)
    save(a, f"bea_{a.table}_{'_'.join(a.filter or [])}_{'line' + a.line if a.line else ''}_{a.since}_{a.until or ''}", to_csv(rows), got, facts,
         dataset=f"bea:{a.table}", title=found.get("PublicTable") or found.get("Statistic"), unit=unit, last_update=updated, bea_notes=notes[:12], further_notes=max(0, len(notes) - 12), **({"source_urls": [g.url for g in got]} if len(got) > 1 else {}),
         as_of=f"{a.since}-{a.until or 'latest'}", changed="DataValue is as the BEA sent it; the columns period and value are added, value without the commas"
         + (f"; only line {', '.join(lines)} was kept" if lines else ""), page="https://apps.bea.gov/iTable/", credit=CREDIT)


def _group(name: str, value: str) -> bool:
    """Whether a value stands for many, such as all states: then the answer has other codes than the one asked for."""
    return value.upper() in ("ALL", "X") or name.lower() == "geofips" and not re.fullmatch(r"\d{5}(?:,\d{5})*", value)


def _unit(rows: list[Row], found: dict[str, Any], notes: list[str]) -> str:
    """What one figure stands for. Table 1.1.5 is headed "Billions of dollars", and its figures come in millions."""
    out, scaled, silent = [], False, False
    for unit, power in sorted({(str(r.get("CL_UNIT") or found.get("UnitOfMeasure") or ""), str(r.get("UNIT_MULT") or "0")) for r in rows}):
        size = {"0": "", "3": "thousands", "6": "millions", "9": "billions"}.get(power, f"units of 10 to the power {power}")
        out.append(f"{unit or 'not said in the rows'}{', in ' + size if size else ''}")
        scaled, silent = scaled or bool(size), silent or not unit
    if scaled and any(re.search(r"\b(?:billions|millions|thousands) of", n, re.I) for n in notes):
        return f"{'; '.join(out)}. This counts, also where the title of the table names another size"
    said = [m[1] for n in [str(found.get("PublicTable") or ""), *notes] if (m := re.search(r"\[([^\]]+)\]", n))]
    return "; ".join(out) + (f"; the notes say {', '.join(dict.fromkeys(said))}" if silent and said else "; read title and bea_notes" if silent else "")


def add_parsers(top: Any) -> None:
    sub = top.add_parser("bea", help=f"US national accounts, income by state and county (BEA); needs a free key in {KEY}", description=NOTICE).add_subparsers(dest="cmd", required=True)
    p = add_search(sub, "search", "Find a table by the words of its title")
    p.add_argument("--dataset", default=SEARCHED, help=f"Dataset or comma list (default: {SEARCHED}). All: {DATASETS}")
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("dims", help="What a dataset takes as --filter, or the values of one of them")
    p.add_argument("table", help="Dataset, or DATASET/TABLE to see only the values that go with a table, e.g. Regional/SAINC1")
    p.add_argument("--dim", help="List the values of this filter, e.g. LineCode")
    p.add_argument("--grep", help="Only values with these words")
    p.add_argument("--limit", type=limit_arg, default=40)
    p.set_defaults(fn=cmd_dims)
    p = sub.add_parser("data", help="Figures of one table as CSV", description=NOTICE)
    p.add_argument("table", help="DATASET/TABLE as `search` prints it, e.g. NIPA/T10101 (growth of real GDP), or a dataset name alone when it has no tables, e.g. ITA")
    p.add_argument("--filter", action="append", help="NAME=VALUE[,VALUE], e.g. Frequency=A or GeoFips=06000 (repeatable)")
    p.add_argument("--line", help="Only these lines of a national accounts table, e.g. 1")
    p.add_argument("--since", required=True, type=year_arg, help="First year")
    p.add_argument("--until", type=year_arg, help="Last year (default: this year)")
    add_out(p)
    p.set_defaults(fn=cmd_data)
