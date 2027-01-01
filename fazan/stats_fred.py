"""US and other series of FRED and ALFRED (Federal Reserve Bank of St. Louis) for `fazan stats`: shown on the screen, never saved.

The terms (https://fred.stlouisfed.org/legal/#api, read on 31 December 2026) forbid to store, cache or archive anything that comes from the
service. So nothing here calls `save`, every request has ttl_s=0, and there is no --out. Only series with the tag FREE are shown: the tag is
asked for first, and the figures only after it. Each user has a key of their own. At most two requests a second are allowed.
Tried with a key on 31 December 2026.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
import re
from typing import Any
from zoneinfo import ZoneInfo

from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, emit, info, parse_json
from fazan._stats import TOOL, Row, add_period, add_search, day_arg, days, fetch, in_order, key_of, show, stop

API = "https://api.stlouisfed.org/fred/"
SITE = "https://fred.stlouisfed.org/series/"
OLD_SITE = "https://alfred.stlouisfed.org/series?seid="
KEY = "FRED_API_KEY"
GET_KEY = "Free: make an account and ask for a key at https://fredaccount.stlouisfed.org/apikeys"
TERMS = "https://fred.stlouisfed.org/legal/#api"
NOTICE = "This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis."
AGREE = f"By using this command you agree to the FRED® API Terms of Use: {TERMS}"
NOT_SAVED = "Shown only: the terms of FRED forbid to store its figures, so Fazan saved nothing and `fazan check` cannot check them"
FREE = "public domain: citation requested"
NOT_FREE = "copyrighted: citation required;copyrighted: pre-approval required"
HITS = 1000  # the most that FRED sends for one search
LATEST = 12  # figures shown when no period is asked for
MOST = 400  # figures of one question: more is a download of the series
OFFICES = {  # the source tags whose office Fazan reads itself: its full name, and the command
    "bls": ("U.S. Bureau of Labor Statistics", "fazan stats bls"),
    "bea": ("U.S. Bureau of Economic Analysis", "fazan stats bea"),
    "census": ("U.S. Census Bureau", "fazan stats census"),
    "frb": ("Board of Governors of the Federal Reserve System (US)", "fazan stats fed (interest rates only)"),
}


def _today() -> date:
    return date.today()


def _there() -> date:
    """The day in St. Louis. FRED refuses a day that has not begun there."""
    return datetime.now(ZoneInfo("America/Chicago")).date()


def ask(path: str, part: str, **asked: Any) -> tuple[dict[str, Any], list[Any]]:
    """One answer and the list in it that was asked for. Nothing of it is kept on the disk."""
    key = key_of(KEY, "FRED", GET_KEY)
    got = fetch(API + path, "FRED", params={**asked, "file_type": "json"}, secret={"api_key": key}, ttl_s=0, pause=0.6, no_wait_429=True, may_fail=(400,))
    j = parse_json(got.body, "FRED", tool=TOOL)
    if got.status == 400:
        said = " ".join(str(j.get("error_message") if isinstance(j, dict) else j).split())[:300]
        if "api_key" in said:
            stop(f"FRED did not accept the key in {KEY}: {said} {GET_KEY}", EXIT_CREDS)
        if "does not exist in ALFRED" in said:
            stop(f"FRED has no version of {asked.get('series_id')} for {asked.get('realtime_start')}: its past versions begin later, or the series is newer. This does not prove that there was no figure", EXIT_NOT_FOUND)
        stop(f"FRED did not answer: {said}", EXIT_NOT_FOUND if "does not exist" in said else EXIT_UPSTREAM)
    found = j.get(part) if isinstance(j, dict) else None
    if not isinstance(found, list) or not all(isinstance(x, dict) for x in found):
        stop(f"FRED sent an answer without {part}: {got.said()}")
    return j, found


def _all_sent(j: dict[str, Any], sent: int, most: int, what: str) -> int:
    """How many there are, as FRED says. Ends the run when it sent fewer than it should."""
    count = j.get("count")
    if type(count) is not int or sent != min(count, most):
        stop(f"FRED announced {count} {what} and sent {sent}: nothing was shown")
    return count


def _credit() -> None:
    info(f"{NOTICE} {AGREE}", tool=TOOL)


def _sources(series: str) -> list[tuple[str, str | None]]:
    """The offices whose figures these are, each with the command that reads it. Ends the run for a series that is not free to show."""
    day = _there().isoformat()
    j, tags = ask("series/tags", "tags", series_id=series, realtime_start=day, realtime_end=day)
    _all_sent(j, len(tags), HITS, f"tags of {series}")
    rights = sorted({str(t.get("name")).lower() for t in tags if t.get("group_id") == "cc"})
    if rights != [FREE]:
        stop(f"{series} was not read: FRED marks it {' and '.join(repr(r) for r in rights) if rights else 'with no copyright label'}, and Fazan shows only series marked {FREE!r}. "
             f"Ask the office that publishes it, which {SITE}{series} names", EXIT_UPSTREAM)
    found = [OFFICES.get(str(t.get("name")).lower()) or (str(t.get("notes") or t.get("name") or "").strip(), None) for t in tags if t.get("group_id") == "src"]
    if not found or not all(name for name, _ in found):
        stop(f"FRED does not say whose figures {series} are, and they may not be shown without it: read {SITE}{series}")
    return list(dict.fromkeys(found))


def _long(day: date) -> str:
    return f"{day:%B} {day.day}, {day.year}"


_LENGTH = {"Daily": 1, "Weekly": 7, "Biweekly": 14, "Monthly": 1, "Quarterly": 3, "Semiannual": 6, "Annual": 12}  # days, and from "Monthly" on months


def _last_day(first: str, frequency: str) -> date:
    """The last day of the period that a date of FRED stands for. A week is dated by its last day or its first, so both are taken as its last."""
    day, kind = date.fromisoformat(first), frequency.partition(",")[0].strip()
    if kind not in ("Monthly", "Quarterly", "Semiannual", "Annual"):
        return day
    month = day.month - 1 + _LENGTH[kind]
    return date(day.year + month // 12, month % 12 + 1, 1) - timedelta(days=1)


def _figures(series: str, found: list[Row], known: str, frequency: str, low: date | None, high: date | None) -> list[Row]:
    """The figures, the oldest first. One that is damaged, of another version or outside the period asked for ends the run."""
    out: list[Row] = []
    slack = timedelta(days=_LENGTH.get(frequency.partition(",")[0].strip(), 7) if frequency.startswith(("Weekly", "Biweekly")) else 0)
    for o in found:
        value, day = str(o.get("value")).strip(), str(o.get("date"))
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", day) or days(day) is None or not re.fullmatch(r"\.|-?\d*\.?\d+(?:[eE][+-]?\d+)?", value):
            stop(f"FRED sent a figure of {series} that Fazan cannot read: {str(o)[:200]}")
        if (o.get("realtime_start"), o.get("realtime_end")) != (known, known):
            stop(f"FRED sent a figure of {series} as known from {o.get('realtime_start')} to {o.get('realtime_end')}, and not on {known}: nothing was shown")
        if low and _last_day(day, frequency) + slack < low or high and date.fromisoformat(day) - slack > high:
            stop(f"FRED sent a figure of {series} for {day}, which is outside the period asked for: nothing was shown")
        if out and day >= out[-1]["date"]:
            stop(f"FRED sent the figures of {series} twice or out of order: nothing was shown")
        out.append({"date": day, "value": None if value == "." else value})
    return out[::-1]


def cmd_search(a: argparse.Namespace) -> None:
    query = " ".join(a.query)
    if a.limit > HITS:
        stop(f"--limit {a.limit}: FRED sends at most {HITS} hits. Use more words", EXIT_USAGE)
    _credit()
    j, found = ask("series/search", "seriess", search_text=query, tag_names=FREE, exclude_tag_names=NOT_FREE, limit=a.limit)
    count = _all_sent(j, len(found), a.limit, "hits")
    if not all(s.get("id") and s.get("title") for s in found):
        stop("FRED sent a hit without a code or a title: nothing was shown")
    show([{"series": s.get("id"), "title": s.get("title"), "units": s.get("units"), "frequency": s.get("frequency"), "seasonal_adjustment": s.get("seasonal_adjustment"),
           "first": s.get("observation_start"), "last": s.get("observation_end"), "page": f"{SITE}{s.get('id')}"} for s in found],
         a.limit, f"{query!r} among the series of FRED that are free to show")
    if count > len(found):
        info(f"{count} hits, the first {len(found)} are shown: use more words, or raise --limit", tool=TOOL)


def cmd_show(a: argparse.Namespace) -> None:
    series, today = a.series.strip().upper(), _today()
    if not re.fullmatch(r"[A-Z0-9_.-]+", series):
        stop(f"{a.series!r} is no series: write the code that `fazan stats fred search` prints, such as UNRATE", EXIT_USAGE)
    in_order(a.since, a.until)
    if a.as_of and a.as_of > max(today, _there()):
        stop(f"--as-of {a.as_of} is still to come", EXIT_USAGE)
    there = _there()
    past = bool(a.as_of and a.as_of < there)
    asked = (a.as_of if past else there).isoformat()
    # The day is always named: without one, FRED can send an answer that it made some weeks ago.
    then = {"realtime_start": asked, "realtime_end": asked}
    _credit()
    sources = _sources(series)
    j, about = ask("series", "seriess", series_id=series, **then)
    if len(about) != 1 or about[0].get("id") != series:
        stop(f"FRED sent another series than {series}: nothing was shown")
    s = about[0]
    if (j.get("realtime_start"), j.get("realtime_end")) != (asked, asked) or not all(s.get(k) for k in ("title", "units", "frequency")):
        stop(f"FRED did not describe {series} as it was on {asked}, with its title, unit and frequency: nothing was shown")
    ends = str(s.get("observation_end"))
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", ends) or days(ends) is None:
        stop(f"FRED did not say when {series} ends: nothing was shown")
    low, high = days(a.since)[0] if a.since else None, days(a.until)[1] if a.until else None
    span = {**({"observation_start": low.isoformat()} if low else {}), **({"observation_end": high.isoformat()} if high else {})}
    most = MOST if span else LATEST
    j, found = ask("series/observations", "observations", series_id=series, **then, **span, sort_order="desc", limit=most)
    known = str(j.get("realtime_start"))
    if known != j.get("realtime_end") or known != asked:
        stop(f"FRED did not say on which day these figures of {series} were known: nothing was shown")
    count = _all_sent(j, len(found), most, f"figures of {series}")
    if span and count > most:
        stop(f"{series} has {count} figures in this period, and Fazan shows at most {MOST}: ask for a shorter one with --since and --until", EXIT_USAGE)
    figures = _figures(series, found, known, s["frequency"], low, high)
    if not high and figures and figures[-1]["date"] != ends:
        stop(f"the last figure of {series} should be that of {ends}, and FRED sent {figures[-1]['date']}: nothing was shown")
    if not any(f["value"] is not None for f in figures):
        stop(f"FRED has no figure of {series} for this period, as known on {known}. The series runs from {s.get('observation_start')} to {s.get('observation_end')}", EXIT_NOT_FOUND)
    notes = []
    if low and (first := days(str(s.get("observation_start")))) and first[0] > low:
        notes.append(f"the series starts on {first[0]}, after --since {a.since}")
    pause = 6 if s["frequency"].startswith(("Daily", "Weekly")) else 13 if s["frequency"].startswith("Biweekly") else 0  # weekends and holidays, or the rest of a week
    if high and (high - _last_day(ends, s["frequency"])).days > pause:
        notes.append(f"the last figure known on {known} is that of {ends}, so the period up to --until {a.until} is not complete")
    if empty := [f["date"] for f in figures if f["value"] is None]:
        notes.append(f"no value for {', '.join(empty[:5])}{' ...' if len(empty) > 5 else ''}")
    if not span and count > len(figures):
        notes.append(f"the latest {len(figures)} of {count} figures: use --since and --until for others")
    for note in notes:
        info(f"NOTE: {note}", tool=TOOL)
    service, page = ("ALFRED", f"{OLD_SITE}{series}") if past else ("FRED", f"{SITE}{series}")
    names = "; ".join(n for n, _ in sources)
    emit({
        "series": series, "title": s.get("title"), "units": s.get("units"), "frequency": s.get("frequency"), "seasonal_adjustment": s.get("seasonal_adjustment"),
        "source": names, "as_known_on": known, "figures": figures, "notes": notes, "about": s.get("notes"),
        "citation": f"{names}, {s.get('title')} [{series}], {f'as known on {_long(a.as_of)}, ' if past else ''}retrieved from {service}, Federal Reserve Bank of St. Louis; {page}, {_long(today)}.",
        "saved": False, "why_not_saved": NOT_SAVED, "read_the_office_itself": ", ".join(c for _, c in sources if c) or None, "notice": NOTICE, "terms": TERMS,
    })
    info(NOT_SAVED + (f". To save a figure, get it from the office: {' or '.join(c for _, c in sources if c)}" if any(c for _, c in sources) else ""), tool=TOOL)


def add_parsers(top: Any) -> None:
    ap = top.add_parser("fred", help=f"US series, also as known on a past day (FRED); shown, never saved; needs a free key in {KEY}",
                        description=f"Shows figures on the screen and saves nothing, as the terms of FRED ask. Only series marked {FREE!r}. {NOTICE} {AGREE}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = add_search(sub, "search", "Find a series by words in its title, units, frequency and tags")
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("show", help="Show the figures of one series with the citation that FRED asks for",
                       description=f"Without --since and --until, the latest {LATEST} figures. `date` is the first day of the month, quarter or year that a figure stands for; `frequency` says by which day a week is dated. {NOTICE} {AGREE}")
    p.add_argument("series", help="Code of the series, e.g. UNRATE")
    add_period(p)
    p.add_argument("--as-of", type=day_arg, metavar="YYYY-MM-DD", help="Show the figures as they were known on this day, before later revisions")
    p.set_defaults(fn=cmd_show)
