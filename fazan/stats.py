"""Official statistics from international bodies, central banks, and national offices, plus daily interest and exchange rates.

Writes CSV files to --out (default: ./sources) and prints one JSON record per saved file.
Checks downloaded answers so empty tables or unintended global totals do not pass silently.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime
from functools import cache
import io
import json
import re
from typing import Any
from zoneinfo import ZoneInfo

from fazan import run_cli, stats_bea, stats_census, stats_dbnomics, stats_eia, stats_fred, stats_insee, stats_japan, stats_mexico, stats_national, stats_poland, stats_pxweb, stats_rates, stats_sdmx, stats_tables, stats_turkey, stats_world
from fazan._http import (
    RETRIEVED_AT,
    EXIT_NOT_FOUND,
    EXIT_UPSTREAM,
    EXIT_USAGE,
    cached_get,
    die,
    info,
    parse_json,
    safe_filename,
    write_artifact,
)
from fazan.args import Parser

TOOL = "stats"
UNHCR_API = "https://api.unhcr.org/population/v1/"
EUROSTAT_TOC = "https://ec.europa.eu/eurostat/api/dissemination/catalogue/toc/txt?lang=en"
EUROSTAT_SDMX3 = "https://ec.europa.eu/eurostat/api/dissemination/sdmx/3.0/data/dataflow/ESTAT/"
EUROSTAT_SDMX2 = "https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data/"
INE_API = "https://servicios.ine.es/wstempus/js/"
INE_TZ = ZoneInfo("Europe/Madrid")  # INE stamps each period at Spanish midnight


# ---------------- UNHCR (validated ISO3 -> UNHCR code mapping) ----------------

def _unhcr_country_map() -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    status, body, _, _ = cached_get(
        UNHCR_API + "countries/",
        params={"limit": 500},
        headers={"Accept": "application/json"},
        timeout=60.0,
        ttl_s=86400 * 7,
        tool=TOOL,
    )
    if status != 200:
        die(f"UNHCR countries lookup HTTP {status}", EXIT_UPSTREAM, tool=TOOL)
    items = parse_json(body, "UNHCR countries lookup", tool=TOOL).get("items") or []
    if not items:
        die("UNHCR countries lookup returned empty items", EXIT_UPSTREAM, tool=TOOL)
    by_iso: dict[str, dict[str, str]] = {}
    by_code: dict[str, dict[str, str]] = {}
    for it in items:
        iso = (it.get("iso") or "").upper()
        code = (it.get("code") or "").upper()
        if iso:
            by_iso[iso] = it
        if code:
            by_code[code] = it
    return by_iso, by_code


def _resolve_unhcr_country(val: str, by_iso: dict[str, dict[str, str]], by_code: dict[str, dict[str, str]]) -> tuple[str, str]:
    """Return (unhcr_code, iso3) for an ISO3 or UNHCR code; fail loudly if unknown."""
    key = val.strip().upper()
    if key in by_iso:
        rec = by_iso[key]
        return rec["code"], rec["iso"]
    if key in by_code:
        rec = by_code[key]
        return rec["code"], rec.get("iso") or rec["code"]
    die(f"Unknown UNHCR/ISO3 country code: {val!r}", EXIT_USAGE, tool=TOOL)
    raise AssertionError("unreachable")


def cmd_unhcr(a: argparse.Namespace) -> None:
    by_iso, by_code = _unhcr_country_map()
    ep_map = {
        "applications": "asylum-applications/",
        "decisions": "asylum-decisions/",
        "population": "population/",
    }
    params: dict[str, Any] = {"limit": 1000}
    if a.frm:
        params["yearFrom"] = a.frm
    if a.to:
        params["yearTo"] = a.to

    expected_coa_iso: str | None = None
    expected_coo_iso: str | None = None
    if a.coa is not None:
        codes, isos = [], []
        for c in [x.strip() for x in a.coa.split(",") if x.strip()]:
            uc, iso = _resolve_unhcr_country(c, by_iso, by_code)
            codes.append(uc)
            isos.append(iso)
        if not codes:
            die(f"--coa names no country: {a.coa!r} (leave the option out for all countries)", EXIT_USAGE, tool=TOOL)
        params["coa"] = ",".join(codes)
        expected_coa_iso = ",".join(sorted(set(isos)))
    else:
        params["coa_all"] = "true"

    if a.coo is not None:
        codes, isos = [], []
        for c in [x.strip() for x in a.coo.split(",") if x.strip()]:
            uc, iso = _resolve_unhcr_country(c, by_iso, by_code)
            codes.append(uc)
            isos.append(iso)
        if not codes:
            die(f"--coo names no country: {a.coo!r} (leave the option out for all countries)", EXIT_USAGE, tool=TOOL)
        params["coo"] = ",".join(codes)
        expected_coo_iso = ",".join(sorted(set(isos)))
    else:
        params["coo_all"] = "true"

    rows: list[dict[str, Any]] = []
    page = 1
    urls: list[str] = []
    bodies: list[bytes] = []
    retrieved: list[str] = []
    while True:
        params["page"] = page
        status, body, headers, final_url = cached_get(
            UNHCR_API + ep_map[a.what],
            params=params,
            headers={"Accept": "application/json"},
            timeout=90.0,
            ttl_s=3600,
            min_interval_s=0.5,
            tool=TOOL,
        )
        urls.append(final_url)
        bodies.append(body)
        retrieved.append(headers[RETRIEVED_AT])
        if status != 200:
            die(f"UNHCR HTTP {status}: {body[:240].decode('utf-8', 'replace')}", EXIT_UPSTREAM, tool=TOOL)
        j = parse_json(body, "UNHCR", tool=TOOL)
        items = j.get("items") if isinstance(j, dict) else j
        if not isinstance(items, list):
            die(f"UNHCR unexpected response payload: {str(j)[:200]}", EXIT_UPSTREAM, tool=TOOL)
        rows.extend(items)
        maxp = int(j.get("maxPages") or 1) if isinstance(j, dict) else 1
        if not items and maxp > 1:
            die(f"UNHCR page {page} of {maxp} came back empty; the data would be incomplete", EXIT_UPSTREAM, tool=TOOL)
        if page >= maxp or page >= a.max_pages:
            break
        page += 1
    complete = page >= maxp
    if not complete:
        info(f"WARNING: INCOMPLETE data, saved {page} of {maxp} pages; raise --max-pages", tool=TOOL)

    if not rows:
        die(f"UNHCR returned 0 rows for {a.what} (params={params})", EXIT_NOT_FOUND, tool=TOOL)

    # Guard against silent global-total fallback: assert returned ISO codes match request
    if expected_coa_iso:
        wanted = set(expected_coa_iso.split(","))
        got = {(r.get("coa_iso") or "").upper() for r in rows if r.get("coa_iso")}
        if not got or not got.issubset(wanted):
            die(f"UNHCR coa_iso mismatch: requested {wanted}, got {got}", EXIT_UPSTREAM, tool=TOOL)
    if expected_coo_iso:
        wanted = set(expected_coo_iso.split(","))
        got = {(r.get("coo_iso") or "").upper() for r in rows if r.get("coo_iso")}
        if not got or not got.issubset(wanted):
            die(f"UNHCR coo_iso mismatch: requested {wanted}, got {got}", EXIT_UPSTREAM, tool=TOOL)

    fieldnames = list(dict.fromkeys(k for r in rows for k in r))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fieldnames)
    w.writeheader()
    w.writerows(rows)

    tag = f"unhcr_{a.what}_{a.coa or 'all'}_{a.coo or 'all'}_{a.frm or ''}_{a.to or ''}"
    write_artifact(
        a.out,
        safe_filename(tag) + ("" if complete else "_INCOMPLETE") + ".csv",
        buf.getvalue(),
        kind="data",
        source_url=urls[0],
        retrieved_at=min(retrieved),
        source_bytes=b"".join(bodies),
        citation_url="https://www.unhcr.org/refugee-statistics/",
        version_or_as_of=f"{a.frm or 'start'}-{a.to or 'latest'}",
        extra={
            "dataset": f"unhcr:{a.what}",
            "rows": len(rows),
            "complete": complete,
            "page_urls": urls,
            "coa_resolved": params.get("coa"),
            "coo_resolved": params.get("coo"),
            "definition_note": "UNHCR Refugee Data Finder (annual; definitions differ from Eurostat/OAR)",
        },
    )


# ---------------- Eurostat SDMX 3.0 CSV (zero pandas/eurostat dependency) ----------------

def cmd_eurostat_search(a: argparse.Namespace) -> None:
    status, body, _, _ = cached_get(
        EUROSTAT_TOC,
        headers={"Accept": "text/plain"},
        timeout=90.0,
        ttl_s=86400,
        tool=TOOL,
    )
    if status != 200 or not body:
        die(f"Eurostat TOC HTTP {status}", EXIT_UPSTREAM, tool=TOOL)
    text = body.decode("utf-8", "replace")
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    q = a.query.lower()
    matches = []
    for row in reader:
        title = (row.get("title") or "").strip('" ')
        code = (row.get("code") or "").strip('" ')
        if q in title.lower() or q in code.lower():
            matches.append(
                {
                    "code": code,
                    "title": title,
                    "type": (row.get("type") or "").strip('" '),
                    "last_update": (row.get("last update of data") or "").strip('" '),
                    "start": (row.get("data start") or "").strip('" '),
                    "end": (row.get("data end") or "").strip('" '),
                }
            )
            if len(matches) >= a.limit:
                break
    if not matches:
        die(f"No Eurostat datasets matched {a.query!r}", EXIT_NOT_FOUND, tool=TOOL)
    for m in matches:
        print(json.dumps(m, ensure_ascii=False), flush=True)


def cmd_eurostat_data(a: argparse.Namespace) -> None:
    code = a.code.strip().lower()
    params: dict[str, str] = {"format": "csvdata", "compress": "false"}
    for flt in a.filter or []:
        if "=" not in flt:
            die(f"--filter must be DIM=VAL[,VAL], got {flt!r}", EXIT_USAGE, tool=TOOL)
        k, v = flt.split("=", 1)
        params[f"c[{k.strip()}]"] = v.strip()
    if a.since:
        params["c[TIME_PERIOD]"] = f"ge:{a.since}" + (f"+le:{a.until}" if a.until else "")
    elif a.until:
        params["c[TIME_PERIOD]"] = f"le:{a.until}"

    url = f"{EUROSTAT_SDMX3}{code}/1.0/*"
    status, body, headers, final_url = cached_get(
        url,
        params=params,
        headers={"Accept": "text/csv,application/vnd.sdmx.data+csv"},
        timeout=120.0,
        ttl_s=3600,
        min_interval_s=0.3,
        tool=TOOL,
    )
    if status == 404:
        die(f"Eurostat dataset or filter not found for {code} (HTTP 404)", EXIT_NOT_FOUND, tool=TOOL)
    if status != 200:
        die(f"Eurostat HTTP {status}: {' '.join(re.sub(r'<[^>]*>', ' ', body[:4000].decode('utf-8', 'replace')).split())[:600]}", EXIT_UPSTREAM, tool=TOOL)

    text = body.decode("utf-8", "replace")
    if text.lstrip().startswith(("<", "{")):
        die(f"Eurostat returned non-CSV body: {text[:240]}", EXIT_UPSTREAM, tool=TOOL)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        die(f"Eurostat returned 0 data rows for {code}", EXIT_NOT_FOUND, tool=TOOL)

    flt_tag = "_".join(a.filter or ["all"])
    until = f"_until{safe_filename(a.until)}" if a.until else ""
    fname = safe_filename(f"eurostat_{code}_{flt_tag}_{a.since or ''}") + until + ".csv"
    write_artifact(
        a.out,
        fname,
        text,
        kind="data",
        source_url=final_url,
        retrieved_at=headers[RETRIEVED_AT],
        citation_url=f"https://ec.europa.eu/eurostat/databrowser/view/{code}/default/table",
        version_or_as_of=f"{a.since or 'start'}-{a.until or 'latest'}",
        extra={"dataset": f"eurostat:{code}", "rows": len(lines) - 1, "columns": lines[0]},
    )


# ---------------- INE Spain ----------------

def _ine_get(lang: str, fn: str, params: dict[str, Any] | None = None, ttl_s: int = 3600) -> tuple[Any, str, str, bytes]:
    url = f"{INE_API}{lang.upper()}/{fn}"
    status, body, headers, final_url = cached_get(
        url,
        params=params,
        headers={"Accept": "application/json"},
        timeout=90.0,
        ttl_s=ttl_s,
        min_interval_s=0.3,
        tool=TOOL,
    )
    if status == 404:
        die(f"INE resource not found: {fn}", EXIT_NOT_FOUND, tool=TOOL)
    if status != 200:
        die(f"INE HTTP {status} for {fn}: {body[:240].decode('utf-8', 'replace')}", EXIT_UPSTREAM, tool=TOOL)
    try:
        data = json.loads(body.decode("utf-8"))
    except ValueError as exc:
        die(f"INE invalid JSON for {fn}: {exc}", EXIT_UPSTREAM, tool=TOOL)
    if isinstance(data, dict) and data.get("status") == "error":
        die(f"INE API error: {data}", EXIT_UPSTREAM, tool=TOOL)
    return data, final_url, headers[RETRIEVED_AT], body


def cmd_ine_ops(a: argparse.Namespace) -> None:
    data, _, _, _ = _ine_get(a.lang, "OPERACIONES_DISPONIBLES", ttl_s=86400)
    grep = (a.grep or "").lower()
    out = []
    for d in data:
        row = {"id": d.get("Id"), "code": d.get("Codigo"), "ioe": d.get("Cod_IOE"), "name": d.get("Nombre")}
        if not grep or grep in json.dumps(row, ensure_ascii=False).lower():
            out.append(row)
            if len(out) >= a.limit:
                break
    if not out:
        die(f"No INE operations matched {a.grep!r}", EXIT_NOT_FOUND, tool=TOOL)
    for r in out:
        print(json.dumps(r, ensure_ascii=False), flush=True)


def cmd_ine_tables(a: argparse.Namespace) -> None:
    data, _, _, _ = _ine_get(a.lang, f"TABLAS_OPERACION/{a.op}", ttl_s=86400)
    grep = (a.grep or "").lower()
    out = []
    for d in data:
        row = {
            "table_id": d.get("Id"),
            "name": d.get("Nombre"),
            "code": d.get("Codigo"),
            "updated": d.get("Ultima_Modificacion"),
        }
        if not grep or grep in json.dumps(row, ensure_ascii=False).lower():
            out.append(row)
            if len(out) >= a.limit:
                break
    if not out:
        die(f"No INE tables matched op={a.op!r} grep={a.grep!r}", EXIT_NOT_FOUND, tool=TOOL)
    for r in out:
        print(json.dumps(r, ensure_ascii=False), flush=True)


def cmd_ine_table(a: argparse.Namespace) -> None:
    params = {"nult": a.last} if a.last else None
    data, final_url, retrieved_at, body = _ine_get(a.lang, f"DATOS_TABLA/{a.table}", params=params, ttl_s=1800)
    if not isinstance(data, list) or not data:
        die(f"INE table {a.table} returned no series", EXIT_NOT_FOUND, tool=TOOL)
    rows: list[dict[str, Any]] = []
    for s in data:
        for d in s.get("Data") or []:
            ts = d.get("Fecha")
            dt = datetime.fromtimestamp(ts / 1000, INE_TZ).date().isoformat() if isinstance(ts, (int, float)) else ts
            rows.append(
                {
                    "series_code": s.get("COD"),
                    "series": s.get("Nombre"),
                    "date": dt,
                    "year": d.get("Anyo"),
                    "period_id": d.get("FK_Periodo"),
                    "value": d.get("Valor"),
                    "secret": d.get("Secreto"),
                }
            )
    if not rows:
        die(f"INE table {a.table} returned 0 data rows", EXIT_NOT_FOUND, tool=TOOL)

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
    write_artifact(
        a.out,
        safe_filename(f"ine_{a.table}_{a.lang.upper()}")
        + ("" if a.last == 20 else f"_last{a.last}" if a.last else "_full")
        + ".csv",
        buf.getvalue(),
        kind="data",
        source_url=final_url,
        retrieved_at=retrieved_at,
        source_bytes=body,
        citation_url=f"https://www.ine.es/jaxiT3/Tabla.htm?t={a.table}",
        version_or_as_of=f"last={a.last}" if a.last else "full",
        extra={"dataset": f"ine:{a.table}", "rows": len(rows)},
    )


@cache
def build_parser() -> argparse.ArgumentParser:
    ap = Parser(prog="fazan stats", description=__doc__)
    top = ap.add_subparsers(dest="source", required=True, metavar="SOURCE")

    # UNHCR
    p = top.add_parser("unhcr", help="UNHCR Refugee Data Finder (asylum and refugee figures)")
    p.add_argument("what", choices=["applications", "decisions", "population"], metavar="TABLE", help="applications: people who asked for asylum; decisions: how many were granted or refused; population: refugees and others who live there")
    p.add_argument("--coa", metavar="COUNTRY", help="country of asylum, where they are or asked: ESP, FRA, or several with commas")
    p.add_argument("--coo", metavar="COUNTRY", help="country of origin, where they come from: SYR, COL, or several with commas")
    p.add_argument("--from", dest="frm", metavar="YEAR", type=int, help="first year")
    p.add_argument("--to", metavar="YEAR", type=int, help="last year")
    p.add_argument("--max-pages", type=int, default=20)
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_unhcr)

    # Eurostat
    eu = top.add_parser("eurostat", help="Eurostat: search the catalogue and download tables as CSV")
    es = eu.add_subparsers(dest="cmd", required=True)

    p = es.add_parser("search", help="Search the Eurostat dataset catalogue")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=25)
    p.set_defaults(fn=cmd_eurostat_search)

    p = es.add_parser("data", help="Download a Eurostat dataset as CSV")
    p.add_argument("code", help="Dataset code, e.g. prc_hpi_q")
    p.add_argument("--filter", action="append", help="Dimension filter DIM=VAL[,VAL] (repeatable)")
    p.add_argument("--since", help="Start period, e.g. 2020 or 2020-01")
    p.add_argument("--until", help="End period, e.g. 2025")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_eurostat_data)

    # INE Spain
    ine = top.add_parser("ine", help="Spain INE (Instituto Nacional de Estadística)")
    ins = ine.add_subparsers(dest="cmd", required=True)

    p = ins.add_parser("ops", help="List INE statistical operations")
    p.add_argument("--grep")
    p.add_argument("--lang", default="ES", choices=["ES", "EN"])
    p.add_argument("--limit", type=int, default=30)
    p.set_defaults(fn=cmd_ine_ops)

    p = ins.add_parser("tables", help="List tables in an INE operation")
    p.add_argument("op", help="Operation code or numeric ID (e.g. EPA)")
    p.add_argument("--grep")
    p.add_argument("--lang", default="ES", choices=["ES", "EN"])
    p.add_argument("--limit", type=int, default=30)
    p.set_defaults(fn=cmd_ine_tables)

    p = ins.add_parser("table", help="Download one INE table as tidy CSV")
    p.add_argument("table", help="Numeric table ID")
    p.add_argument("--last", type=int, default=20, help="Last N periods (0 for all; default 20)")
    p.add_argument("--lang", default="ES", choices=["ES", "EN"])
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_ine_table)

    for module in (stats_national, stats_world, stats_sdmx, stats_pxweb, stats_rates, stats_insee, stats_tables, stats_census, stats_bea, stats_dbnomics,
                   stats_poland, stats_turkey, stats_japan, stats_eia, stats_mexico, stats_fred):
        module.add_parsers(top)
    return ap


def main() -> None:
    def _run() -> None:
        ap = build_parser()
        a = ap.parse_args()
        a.fn(a)

    run_cli(_run)


if __name__ == "__main__":
    main()
