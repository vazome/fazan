"""ECB, Bank of England, ONS (UK) and BLS (US) figures for `fazan stats`, with the key interest rate or exchange rate of one day."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
import os
import re
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from lxml import etree

from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_USAGE, info, parse_json
from fazan._stats import (TOOL, Answer, Row, add_out, add_period, add_search, check, day_arg, days, fetch, in_order, matches, period_arg, read_csv, save,
                          show, stop, to_csv, within, words, year_arg)

ECB = "https://data-api.ecb.europa.eu/service/"
ECB_CREDIT = ("Source: European Central Bank. If you sell a document with it, tell buyers that it is free on the ECB's website; say what you changed. "
              "https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html")
BOE = "https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp"  # documented for automatic downloads: .../boeapps/database/help.asp
BOE_CREDIT = "Source: Bank of England Database, Open Government Licence v3.0. Some exchange rates belong to others and are not covered. https://www.bankofengland.co.uk/legal"
ONS = "https://www.ons.gov.uk"
ONS_SEARCH = "https://api.beta.ons.gov.uk/v1/search"
ONS_CREDIT = "Source: Office for National Statistics, licensed under the Open Government Licence v3.0. https://www.ons.gov.uk/help/termsandconditions"
BLS = "https://api.bls.gov/publicAPI/v1/timeseries/data/"  # version 1 is the one for users without a key
BLS_KEYED = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
BLS_KEY = "BLS_API_KEY"
BLS_GET_KEY = "https://data.bls.gov/registrationEngine/"
BLS_CREDIT = ("Source: U.S. Bureau of Labor Statistics, public domain; give the day you took the data. BLS.gov cannot vouch for the data or analyses derived from "
              "these data after the data have been retrieved from BLS.gov. https://www.bls.gov/developers/termsOfService.htm")


def _today(zone: str) -> date:
    return datetime.now(ZoneInfo(zone)).date()


def _named(day: date) -> str:
    return f"{day:%A} {day.isoformat()}"


def _not_ahead(day: date, today: date) -> None:
    if day > today:
        stop(f"{day.isoformat()} is still to come: no rate of that day can be given", EXIT_NOT_FOUND)


# ---------------- European Central Bank ----------------

RATES = {
    "main": ("MRR_FR", "MRR_MBR"),
    "deposit": ("DFR",),
    "lending": ("MLFR",),
}
RATE_NAMES = {
    "MRR_FR": "main refinancing operations, fixed rate tenders: the fixed rate",
    "MRR_MBR": "main refinancing operations, variable rate tenders: the minimum bid rate",
    "DFR": "deposit facility",
    "MLFR": "marginal lending facility",
}
MBR_NOTE = ("on this day the ECB lent by variable rate tender: this is the minimum bid rate. The marginal rate at which each tender was settled is another "
            "figure, not in this series; read which of the two the law names")


def _ecb_rows(flow: str, key: str, params: dict[str, str], ttl_s: int = 3600) -> tuple[list[Row], Answer]:
    got = fetch(f"{ECB}data/{flow}/{key}", "ECB", params={"format": "csvdata", **params}, accept="text/csv", ttl_s=ttl_s, may_fail=(404,))
    if got.status == 404:
        stop(f"ECB has no series {flow}/{key}. The ECB Data Portal shows the key of each series: https://data.ecb.europa.eu/", EXIT_NOT_FOUND)
    rows = read_csv(got, "ECB", ("KEY", "TIME_PERIOD", "OBS_VALUE"))
    asked = [part.split("+") if part else [] for part in key.split(".")]
    for r in rows:
        name, *parts = r["KEY"].split(".")
        if name != flow or len(parts) != len(asked) or any(a and p not in a for p, a in zip(parts, asked)):
            stop(f"ECB sent the series {r['KEY']}, which nobody asked for ({flow}/{key}): nothing was saved")
    return rows, got


def _value(r: Row) -> float | None:
    """The figure of a row, None when the ECB says that there is none."""
    text = r["OBS_VALUE"].strip()
    if text in ("", "NaN"):
        return None
    try:
        return float(text)
    except ValueError:
        stop(f"ECB sent {text!r} as a figure of {r['KEY']}")


def rate_on(rows: list[Row], codes: tuple[str, ...], day: date) -> dict[str, Any]:
    """The rate in force on a day, from lists of the days on which each rate changed. The entry that began last counts."""
    entries = sorted((date.fromisoformat(r["TIME_PERIOD"]), _value(r) is not None, r["KEY"].split(".")[-2], r) for r in rows if r["KEY"].split(".")[-2] in codes)
    if gone := [c for c in codes if c not in {e[2] for e in entries}]:
        stop(f"ECB sent no list for {', '.join(gone)}: the rate in force cannot be told")
    before = [e for e in entries if e[0] <= day]
    if not before:
        stop(f"the ECB's list starts on {entries[0][0].isoformat()}: it has no rate for {day.isoformat()}", EXIT_NOT_FOUND)
    began, has_value, code, r = before[-1]
    if not has_value:
        stop(f"ECB: {r['KEY']} ends on {began.isoformat()} and no other rate takes its place in the list: the rate on {day.isoformat()} cannot be told")
    if len({(e[2], e[3]["OBS_VALUE"]) for e in before if e[0] == began and e[1]}) > 1:
        stop(f"ECB lists two rates that begin on {began.isoformat()}: the rate cannot be told")
    if r.get("UNIT") != "PCPA":
        stop(f"ECB gives {r['KEY']} in the unit {r.get('UNIT')!r}, not in percent a year")
    after = next((e for e in entries if e[0] > day and e[1]), None)
    earlier = [e for e in before if e[0] < began and e[1]]
    out = {"day": day.isoformat(), "rate": _value(r), "unit": "percent a year", "rate_name": RATE_NAMES[code], "series_read": r["KEY"], "in_force_since": began.isoformat(),
           "rate_before": _value(earlier[-1][3]) if earlier else None, "next_change": after[0].isoformat() if after else None}
    if after:
        out["rate_after"] = _value(after[3])
    if code == "MRR_MBR":
        out["warning"] = MBR_NOTE
    return out


def cmd_ecb_rate(a: argparse.Namespace) -> None:
    today = _today("Europe/Berlin")
    _not_ahead(a.on, today)
    codes = RATES[a.rate]
    rows, got = _ecb_rows("FM", f"B.U2.EUR.4F.KR.{'+'.join(codes)}.LEV", {})
    found = rate_on(rows, codes, a.on)
    if not found["next_change"]:
        found["next_change_note"] = f"no later change in the ECB's list, read at {got.retrieved_at}"
    if a.on == today:
        found["today"] = "a change that starts today may not be in the list yet"
    if "warning" in found:
        info(f"WARNING: {found['warning']}", tool=TOOL)
    save(a, f"ecb_rate_{a.rate}_{a.on.isoformat()}", got.body, [got], {**found, "rows": len(rows), "notes": []}, dataset="ecb:FM", as_of=a.on.isoformat(),
         page=f"https://data.ecb.europa.eu/data/datasets/FM/{found['series_read']}", credit=ECB_CREDIT)


def cmd_ecb_fx(a: argparse.Namespace) -> None:
    cur = a.currency.strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", cur) or cur == "EUR":
        stop(f"{a.currency!r} must be the ISO code of a currency other than the euro, such as USD", EXIT_USAGE)
    today = _today("Europe/Berlin")
    _not_ahead(a.on, today)
    key = f"D.{cur}.EUR.SP00.A"
    end = min(a.on + timedelta(days=14), today)
    rows, got = _ecb_rows("EXR", key, {"startPeriod": (a.on - timedelta(days=14)).isoformat(), "endPeriod": end.isoformat()})
    if any(r.get("CURRENCY") != cur or r.get("CURRENCY_DENOM") != "EUR" or r.get("UNIT_MULT") != "0" for r in rows):
        stop(f"ECB sent rates that are not units of {cur} for one euro: nothing was saved")
    dated = sorted((date.fromisoformat(r["TIME_PERIOD"]), _value(r)) for r in rows if _value(r) is not None)
    here = dict(dated).get(a.on)
    if here is None:
        before, after = [d for d in dated if d[0] < a.on], [d for d in dated if d[0] > a.on]
        if not before:
            before = sorted((date.fromisoformat(r["TIME_PERIOD"]), _value(r)) for r in _ecb_rows("EXR", key, {"endPeriod": a.on.isoformat(), "lastNObservations": "1"})[0]
                            if _value(r) is not None)
        said = [f"the last one before is of {_named(before[-1][0])}: {before[-1][1]}" if before else "there is none before"]
        said.append(f"the first one after is of {_named(after[0][0])}: {after[0][1]}" if after else f"there is none after it up to {end.isoformat()}")
        if before and (a.on - before[-1][0]).days > 14:
            said.append(f"the ECB seems to have stopped publishing {cur} then")
        if a.on == today:
            said.append("the rate of today comes out at about 16:00 in Frankfurt")
        stop(f"the ECB published no {cur} rate for {_named(a.on)}; {'; '.join(said)}. The contract or the law says which day counts: ask again with that day", EXIT_NOT_FOUND)
    save(a, f"ecb_fx_{cur}_{a.on.isoformat()}", got.body, [got],
         {"day": a.on.isoformat(), "rate": here, "reads": f"1 EUR = {here} {cur}", "rate_name": "euro foreign exchange reference rate", "series_read": f"EXR.{key}",
          "rows": len(rows), "notes": []},
         dataset="ecb:EXR", as_of=a.on.isoformat(), page=f"https://data.ecb.europa.eu/data/datasets/EXR/EXR.{key}", credit=ECB_CREDIT)


def cmd_ecb_search(a: argparse.Namespace) -> None:
    query = " ".join(a.query)
    got = fetch(ECB + "dataflow/ECB", "ECB", params={"detail": "allstubs"}, accept="application/vnd.sdmx.structure+xml;version=2.1", ttl_s=86400)
    try:
        root = etree.fromstring(got.body, etree.XMLParser(resolve_entities=False, no_network=True))
    except etree.XMLSyntaxError as exc:
        stop(f"ECB sent a list of datasets that is no XML: {exc}")
    flows = [(f.get("id"), "".join(f.xpath("*[local-name()='Name'][1]//text()"))) for f in root.iter("{*}Dataflow")]
    show([{"dataset": i, "title": n, "keys": f"https://data.ecb.europa.eu/data/datasets/{i}"} for i, n in flows if matches(query, i, n)], a.limit,
         f"{query!r} among the {len(flows)} datasets of the ECB")


def cmd_ecb_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    m = re.fullmatch(r"([A-Z0-9]+)[/.]([A-Z0-9_+.\-]*[A-Z0-9_][A-Z0-9_+.\-]*)", a.series.strip().upper())
    if not m:
        stop(f"{a.series!r} is no series: write DATASET/KEY, such as EXR/M.USD.EUR.SP00.A", EXIT_USAGE)
    flow, key = m.groups()
    rows, got = _ecb_rows(flow, key, {k: v for k, v in (("startPeriod", a.since), ("endPeriod", a.until)) if v})
    parts = [f"key part {n}" for n in range(1, key.count(".") + 2)]
    split = [{**r, **dict(zip(parts, r["KEY"].split(".")[1:]))} for r in rows]
    facts = check(split, "ECB", series=["KEY"], wanted={p: v.split("+") for p, v in zip(parts, key.split(".")) if v}, since=a.since, until=a.until)
    save(a, f"ecb_{flow}_{key}_{a.since or ''}_{a.until or ''}", got.body, [got], facts, dataset=f"ecb:{flow}/{key}", title=rows[0].get("TITLE"),
         page=f"https://data.ecb.europa.eu/data/datasets/{flow}", credit=ECB_CREDIT)


# ---------------- Bank of England ----------------

def _boe(codes: list[str], since: date, until: date) -> tuple[list[Row], Answer]:
    got = fetch(BOE, "Bank of England", params={"csv.x": "yes", "Datefrom": f"{since:%d/%b/%Y}", "Dateto": f"{until:%d/%b/%Y}", "SeriesCodes": ",".join(codes),
                                                "CSVF": "TN", "UsingCodes": "Y"}, accept="text/csv")
    if got.text.lstrip().startswith("<"):
        stop(f"Bank of England sent an error page instead of figures: it may not know {', '.join(codes)}. Codes: https://www.bankofengland.co.uk/boeapps/database/", EXIT_NOT_FOUND)
    wide = read_csv(got, "Bank of England", ("DATE", *codes))
    if wide and (more := set(wide[0]) - {"DATE", *codes}):
        stop(f"Bank of England sent series that nobody asked for: {', '.join(sorted(more))}")
    try:
        return [{"series": c, "period": datetime.strptime(r["DATE"].strip(), "%d %b %Y").date().isoformat(), "value": r[c].strip()} for c in codes for r in wide], got
    except ValueError as exc:
        stop(f"Bank of England sent a date that Fazan cannot read: {exc}")


def bank_rate_on(rows: list[Row], day: date) -> dict[str, Any]:
    """Bank Rate on a day from the list of working days. A weekend takes the rate of the last day listed, and says so."""
    listed = sorted((date.fromisoformat(r["period"]), float(r["value"])) for r in rows if r["value"] not in ("", "..", "n/a"))
    if not listed:
        stop("Bank of England sent no Bank Rate", EXIT_NOT_FOUND)
    if day < listed[0][0]:
        stop(f"the Bank's daily list starts on {listed[0][0].isoformat()}: it has no rate for {day.isoformat()}", EXIT_NOT_FOUND)
    if day > listed[-1][0]:
        stop(f"the Bank's daily list ends on {_named(listed[-1][0])} with {listed[-1][1]} %, so the rate on {_named(day)} is not in it yet. "
             "New days come one or two working days later: https://www.bankofengland.co.uk/boeapps/database/Bank-Rate.asp", EXIT_NOT_FOUND)
    before, after = [x for x in listed if x[0] <= day], [x for x in listed if x[0] > day]
    read, rate = before[-1]
    if (day - read).days > 6:
        stop(f"the Bank's daily list has a hole between {read.isoformat()} and {after[0][0].isoformat()}: the rate cannot be told")
    began = next((later[0] for old, later in zip(reversed(before[:-1]), reversed(before)) if old[1] != rate), None)
    change = next((x for x in after if x[1] != rate), None)
    out: dict[str, Any] = {"day": day.isoformat(), "rate": rate, "unit": "percent a year", "rate_name": "Bank Rate", "series_read": "IUDBEDR",
                           "in_force_since": began.isoformat() if began else f"{listed[0][0].isoformat()} or earlier", "next_change": change[0].isoformat() if change else None}
    if change:
        out["rate_after"] = change[1]
    else:
        out["next_change_note"] = f"no later change up to {listed[-1][0].isoformat()}, the last day in the list"
    if read != day:
        out["read_from_day"] = read.isoformat()
        out["warning"] = f"the Bank lists working days only: {_named(day)} is not in the list, so this is the rate of {_named(read)}, the last day listed before it"
    return out


def cmd_boe_rate(a: argparse.Namespace) -> None:
    today = _today("Europe/London")
    _not_ahead(a.on, today)
    rows, got = _boe(["IUDBEDR"], date(1975, 1, 1), today)
    found = bank_rate_on(rows, a.on)
    if "warning" in found:
        info(f"WARNING: {found['warning']}", tool=TOOL)
    save(a, f"boe_bank_rate_{a.on.isoformat()}", to_csv(rows), [got], {**found, "rows": len(rows), "notes": []}, dataset="boe:IUDBEDR", as_of=a.on.isoformat(),
         page="https://www.bankofengland.co.uk/boeapps/database/Bank-Rate.asp", credit=BOE_CREDIT)


def cmd_boe_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    codes = [c.upper() for c in words(a.codes, "the list of codes")]
    if bad := [c for c in codes if not re.fullmatch(r"[A-Z0-9]{4,}", c)]:
        stop(f"{', '.join(bad)} is no code of the Bank of England Database, such as IUDBEDR", EXIT_USAGE)
    rows, got = _boe(codes, days(a.since)[0], days(a.until)[1] if a.until else _today("Europe/London"))
    facts = check(rows, "Bank of England", series=["series"], wanted={"series": codes}, period="period", value="value", since=a.since, until=a.until)
    save(a, f"boe_{'_'.join(codes)}_{a.since}_{a.until or ''}", to_csv(rows), [got], facts, dataset=f"boe:{','.join(codes)}",
         page="https://www.bankofengland.co.uk/boeapps/database/", credit=BOE_CREDIT)


# ---------------- Office for National Statistics (UK) ----------------

def _ons_search(query: str, limit: int) -> tuple[list[Row], int]:
    got = fetch(ONS_SEARCH, "ONS", params={"q": query, "content_type": "timeseries", "limit": limit}, ttl_s=86400)
    j = parse_json(got.body, "ONS search", tool=TOOL)
    if not isinstance(j, dict) or "count" not in j:
        stop(f"ONS search sent an unexpected answer: {str(j)[:200]}")
    return [{"series": f"{i.get('cdid')}/{i.get('dataset_id')}", "title": i.get("title"), "released": (i.get("release_date") or "")[:10], "address": i.get("uri")}
            for i in j.get("items") or []], j["count"]


def cmd_ons_search(a: argparse.Namespace) -> None:
    query = " ".join(a.query)
    found, count = _ons_search(query, min(a.limit, 100))
    show(found, a.limit, f"{query!r} among the time series of the ONS")
    if count > len(found):
        info(f"{count} hits, the first {len(found)} are shown: use more words, or raise --limit (100 at most)", tool=TOOL)


def _ons_address(text: str) -> tuple[str, str | None, str | None]:
    """Path of a time series from its address, CDID/DATASET or CDID, with the CDID and dataset it must turn out to be."""
    path = urlsplit(text.strip()).path.rstrip("/").removesuffix("/data") if text.strip().startswith(("/", ONS + "/")) else ""
    if path:
        m = re.fullmatch(r"(?:/[a-z0-9]+)+/timeseries/([a-z0-9]+)(?:/([a-z0-9]+))?", path)
        if not m:
            stop(f"{text} is no address of an ONS time series", EXIT_USAGE)
        return path, m[1].upper(), (m[2] or "").upper() or None
    m = re.fullmatch(r"([A-Za-z0-9]{4})(?:/([A-Za-z0-9]+))?", text.strip())
    if not m:
        stop(f"{text!r} is no ONS time series: write its four-character code, such as CHAW, or CHAW/MM23", EXIT_USAGE)
    hits = [h for h in _ons_search(m[1], 100)[0] if h["series"].split("/")[0].upper() == m[1].upper()]
    chosen = [h for h in hits if not m[2] or h["series"].split("/")[1].upper() == m[2].upper()]
    if not chosen:
        stop(f"ONS search finds no time series {text}" + (f"; it has {', '.join(h['series'] for h in hits)}" if hits else ""), EXIT_NOT_FOUND)
    if len(chosen) > 1:
        stop(f"{m[1].upper()} stands in several datasets, which can be updated on different days: write {' or '.join(h['series'] + ' (' + h['released'] + ')' for h in chosen)}", EXIT_USAGE)
    cdid, dataset = chosen[0]["series"].upper().split("/")
    return chosen[0]["address"], cdid, dataset


_MONTHS = {m: n for n, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}


def _ons_period(text: str) -> str:
    if m := re.fullmatch(r"(\d{4}) ([A-Z]{3})", text.strip().upper()):
        if m[2] in _MONTHS:
            return f"{m[1]}-{_MONTHS[m[2]]:02d}"
    return text.strip().replace(" ", "-")


def cmd_ons_data(a: argparse.Namespace) -> None:
    in_order(a.since, a.until)
    path, cdid, dataset = _ons_address(a.series)
    got = fetch(f"{ONS}{path}/data", "ONS", may_fail=(404,))
    if got.status == 404:
        stop(f"ONS has no time series at {ONS}{path}", EXIT_NOT_FOUND)
    j = parse_json(got.body, "ONS", tool=TOOL)
    about = j.get("description") if isinstance(j, dict) else None
    if not isinstance(about, dict):
        stop(f"ONS sent an unexpected answer: {str(j)[:200]}")
    if (about.get("cdid") or "").upper() != cdid or dataset and (about.get("datasetId") or "").upper() != dataset:
        stop(f"ONS sent {about.get('cdid')}/{about.get('datasetId')} instead of {cdid}/{dataset or 'any'}: nothing was saved")
    freqs = [a.freq] if a.freq else [f for f in ("years", "quarters", "months") if j.get(f)]
    rows = [{"series": cdid, "frequency": f, "period": _ons_period(o["date"]), "value": o["value"], "updated": (o.get("updateDate") or "")[:10]} for f in freqs for o in j.get(f) or []]
    if a.freq and not rows:
        stop(f"{cdid} has no figures by {a.freq}: it has {', '.join(f for f in ('years', 'quarters', 'months') if j.get(f)) or 'none'}", EXIT_NOT_FOUND)
    kept = within(rows, "period", a.since, a.until, "ONS")
    facts = check(kept, "ONS", series=["frequency"], wanted={"frequency": freqs}, period="period", value="value", since=a.since, until=a.until)
    save(a, f"ons_{cdid}_{about.get('datasetId')}_{a.freq or ''}_{a.since or ''}_{a.until or ''}", to_csv(kept), [got], facts, dataset=f"ons:{cdid}/{about.get('datasetId')}",
         title=about.get("title"), unit=about.get("unit") or None, about=about.get("keyNote") or None, released=(about.get("releaseDate") or "")[:10], next_release=about.get("nextRelease"),
         page=ONS + path, credit=ONS_CREDIT)


# ---------------- Bureau of Labor Statistics (US) ----------------

def _bls_period(year: str, period: str) -> tuple[str, str]:
    """Period and frequency. M13, Q05 and S03 are the averages of the year."""
    kind, number = period[:1], int(period[1:]) if period[1:].isdigit() else 0
    if period in ("M13", "Q05", "S03", "A01"):
        return year, "year" if period == "A01" else "average of the year"
    if kind == "M" and 1 <= number <= 12:
        return f"{year}-{number:02d}", "month"
    if kind == "Q" and 1 <= number <= 4 or kind == "S" and 1 <= number <= 2:
        return f"{year}-{kind}{number}", "quarter" if kind == "Q" else "half-year"
    stop(f"BLS sent a period that Fazan cannot read: {year} {period!r}")


def cmd_bls_data(a: argparse.Namespace) -> None:
    ids = [s.upper() for s in words(a.series, "the list of series")]
    if bad := [s for s in ids if not re.fullmatch(r"[A-Z0-9_#-]{6,}", s)]:
        stop(f"{', '.join(bad)} is no BLS series, such as CUUR0000SA0", EXIT_USAGE)
    since, until = int(a.since), int(a.until or _today("America/New_York").year)
    if since > until:
        stop(f"--since {since} is later than --until {until}", EXIT_USAGE)
    key = os.environ.get(BLS_KEY, "").strip()
    # Asked for more, the BLS sends the first years only, and calls the answer a success. Limits: https://www.bls.gov/developers/api_faqs.htm
    years, most, daily = (20, 50, 500) if key else (10, 25, 25)
    if until - since >= years or len(ids) > most:
        stop(f"the BLS gives at most {years} years and {most} series in one answer {'with' if key else 'without'} a key: ask in parts"
             + ("" if key else f", or set {BLS_KEY} to a free key ({BLS_GET_KEY}) for 20 years and 50 series"), EXIT_USAGE)
    question: dict[str, Any] = {"seriesid": ids, "startyear": str(since), "endyear": str(until)}
    if key:  # its answer can repeat the key, so it is not kept on the disk
        got = fetch(BLS_KEYED, "BLS", json_body={**question, "annualaverage": True, "registrationkey": key}, ttl_s=0, quota=(daily, 86400.0), no_wait_429=True, may_fail=(400, 401, 403))
        got = Answer(got.status, got.body.replace(key.encode(), b"(your key)"), got.retrieved_at, got.url)
        if got.status != 200:
            stop(f"BLS HTTP {got.status}: {got.said()}")
    else:
        got = fetch(BLS, "BLS", json_body=question, quota=(daily, 86400.0), no_wait_429=True)
    j = parse_json(got.body, "BLS", tool=TOOL)
    said = [str(m) for m in (j.get("message") or [])] if isinstance(j, dict) else []
    if key and any("(your key)" in m or "key" in m.lower() and "invalid" in m.lower() for m in said):
        stop(f"the BLS did not accept the key in {BLS_KEY}. A key must be renewed once a year: {BLS_GET_KEY}", EXIT_CREDS)
    if not isinstance(j, dict) or j.get("status") != "REQUEST_SUCCEEDED":
        stop(f"BLS did not answer the question: {'; '.join(said) or str(j)[:200]}")
    if none := [m for m in said if "does not exist" in m]:
        stop(f"BLS: {'; '.join(none)}", EXIT_NOT_FOUND)
    rows = []
    for s in (j.get("Results") or {}).get("series") or []:
        for d in s.get("data") or []:
            period, freq = _bls_period(d["year"], d["period"])
            rows.append({"series": s["seriesID"], "frequency": freq, "period": period, "value": "" if d["value"] == "-" else d["value"],
                         "footnotes": "; ".join(f["text"] for f in d.get("footnotes") or [] if f and f.get("text"))})
    rows.sort(key=lambda r: (ids.index(r["series"]) if r["series"] in ids else -1, r["frequency"], r["period"]))
    facts = check(rows, "BLS", series=["series", "frequency"], wanted={"series": ids}, period="period", value="value", since=str(since), until=str(until))
    facts["notes"] += [f"BLS says: {m}" for m in said]
    facts["notes"] += [f"{r['series']} {r['period']}: {r['footnotes']}" for r in rows if not r["value"] and r["footnotes"]][:5]
    facts["complete"] = not facts["notes"]
    save(a, f"bls_{'_'.join(ids)}_{since}_{until}", to_csv(rows), [got], facts, dataset=f"bls:{','.join(ids)}", as_of=f"{since}-{until}",
         page=f"https://data.bls.gov/timeseries/{ids[0]}", credit=BLS_CREDIT)


def add_parsers(top: Any) -> None:
    ecb = top.add_parser("ecb", help="European Central Bank: key interest rates, euro exchange rates, other series").add_subparsers(dest="cmd", required=True)
    p = ecb.add_parser("rate", help="The ECB key interest rate in force on a day")
    p.add_argument("--on", type=day_arg, required=True, help="Day, YYYY-MM-DD")
    p.add_argument("--rate", choices=list(RATES), default="main", help="main refinancing operations (default), deposit facility or marginal lending facility")
    add_out(p)
    p.set_defaults(fn=cmd_ecb_rate)
    p = ecb.add_parser("fx", help="The euro reference exchange rate of a day; a day without a rate is an error that names the days around it")
    p.add_argument("currency", help="ISO code, e.g. USD")
    p.add_argument("--on", type=day_arg, required=True, help="Day, YYYY-MM-DD")
    add_out(p)
    p.set_defaults(fn=cmd_ecb_fx)
    add_search(ecb, "search", "Find an ECB dataset by the words of its title").set_defaults(fn=cmd_ecb_search)
    p = ecb.add_parser("data", help="Any ECB series as CSV")
    p.add_argument("series", help="DATASET/KEY, e.g. EXR/M.USD+GBP.EUR.SP00.A")
    add_period(p)
    add_out(p)
    p.set_defaults(fn=cmd_ecb_data)

    boe = top.add_parser("boe", help="Bank of England: Bank Rate of a day, other series").add_subparsers(dest="cmd", required=True)
    p = boe.add_parser("rate", help="Bank Rate on a day (daily list from 1975)")
    p.add_argument("--on", type=day_arg, required=True, help="Day, YYYY-MM-DD")
    add_out(p)
    p.set_defaults(fn=cmd_boe_rate)
    p = boe.add_parser("data", help="Series of the Bank of England Database as CSV")
    p.add_argument("codes", help="Code or comma list, e.g. IUDBEDR")
    p.add_argument("--since", type=period_arg, required=True, help="First period, e.g. 2024 or 2024-01-15")
    p.add_argument("--until", type=period_arg, help="Last period")
    add_out(p)
    p.set_defaults(fn=cmd_boe_data)

    ons = top.add_parser("ons", help="UK Office for National Statistics: time series such as RPI and CPI").add_subparsers(dest="cmd", required=True)
    add_search(ons, "search", "Find a time series by words or code").set_defaults(fn=cmd_ons_search)
    p = ons.add_parser("data", help="One time series as CSV")
    p.add_argument("series", help="Code (CHAW), code and dataset (CHAW/MM23) or address of the series")
    p.add_argument("--freq", choices=["years", "quarters", "months"], help="Only these figures (default: all that the series has)")
    add_period(p)
    add_out(p)
    p.set_defaults(fn=cmd_ons_data)

    bls = top.add_parser("bls", help=f"US Bureau of Labor Statistics; 25 requests a day, 500 with a free key in {BLS_KEY}").add_subparsers(dest="cmd", required=True)
    p = bls.add_parser("data", help="One or more series as CSV, at most 10 years at a time (20 with a key)")
    p.add_argument("series", help="Series or comma list. CUUR0000SA0: consumer prices, all items, not adjusted; LNS14000000: unemployment rate. Others: https://data.bls.gov/")
    p.add_argument("--since", required=True, type=year_arg, help="First year")
    p.add_argument("--until", type=year_arg, help="Last year (default: this year)")
    add_out(p)
    p.set_defaults(fn=cmd_bls_data)
