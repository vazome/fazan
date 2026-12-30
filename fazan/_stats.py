"""What the statistics commands share: one request, the check of what came back, and the saved CSV with its record."""
from __future__ import annotations

import argparse
import calendar
from collections import defaultdict
import csv
from dataclasses import dataclass
from datetime import date, timedelta
import io
import os
import re
from typing import Any, Iterable, NoReturn

from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact

TOOL = "stats"
Row = dict[str, Any]
LARGEST = 60_000_000  # bytes of one answer: more is no question about a case


def stop(msg: str, code: int = EXIT_UPSTREAM) -> NoReturn:
    die(msg, code, tool=TOOL)
    raise AssertionError("unreachable")


@dataclass(frozen=True)
class Answer:
    status: int
    body: bytes
    retrieved_at: str
    url: str

    @property
    def text(self) -> str:
        return self.body.decode("utf-8-sig", "replace")

    def said(self) -> str:
        """The start of an error page in one line, without its markup."""
        return " ".join(re.sub(r"<[^>]*>", " ", self.text[:4000]).split())[:300]


def fetch(url: str, who: str, *, params: Any = None, accept: str = "application/json", ttl_s: int = 3600, may_fail: tuple[int, ...] = (), pause: float = 1.0, **how: Any) -> Answer:
    """One request. Every status but 200 ends the run, except those in may_fail, which the caller explains."""
    largest = {} if how.get("json_body") is not None else {"largest": LARGEST}
    status, body, headers, final = cached_get(
        url, params=params, headers={"Accept": accept}, timeout=120.0, ttl_s=ttl_s, min_interval_s=pause, tool=TOOL, **largest, **how)
    got = Answer(status, body, headers.get(RETRIEVED_AT, ""), final)
    if status != 200 and status not in may_fail:
        stop(f"{who} HTTP {status}: {got.said()}")
    return got


def key_of(name: str, who: str, how: str) -> str:
    """The key of a publisher from the environment. Without one, or with a damaged one, nothing is asked."""
    key = os.environ.get(name, "").strip()
    if not key:
        stop(f"{who}: nothing was asked, because {name} must be set. {how}", EXIT_CREDS)
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,}", key):  # its value is not shown
        stop(f"{name} holds something that is no key: copy it again. {how}", EXIT_CREDS)
    return key


def read_csv(got: Answer, who: str, needs: Iterable[str]) -> list[Row]:
    """The rows of a CSV answer. A page in place of the CSV, or a missing column, ends the run; an empty answer has no rows."""
    text = got.text
    if not text.strip():
        return []
    if text.lstrip()[:1] in ("<", "{"):
        stop(f"{who} returned a page instead of CSV: {got.said()}")
    reader = csv.DictReader(io.StringIO(text))
    if missing := [c for c in needs if c not in (reader.fieldnames or [])]:
        stop(f"{who} returned a CSV without the column {', '.join(missing)}: {str(reader.fieldnames)[:200]}")
    rows = list(reader)
    if any(None in r or None in r.values() for r in rows):
        stop(f"{who} returned a CSV with lines of different length: it may be cut off")
    return rows


# ---------------- Periods ----------------

_PART = {"Q": 3, "S": 6, "H": 6}


def days(period: str) -> tuple[date, date] | None:
    """First and last day of 2026, 2026-Q3, 2026-S1, 2026-11, 2026-M11, 2026-W05 or 2026-11-30; None for anything else."""
    text = period.strip().upper()
    try:
        if m := re.fullmatch(r"(\d{4})(?:-A1)?", text):
            return date(int(m[1]), 1, 1), date(int(m[1]), 12, 31)
        if m := re.fullmatch(r"(\d{4})-([QSH])(\d)", text):
            size = _PART[m[2]]
            last = int(m[3]) * size
            return date(int(m[1]), last - size + 1, 1), date(int(m[1]), last, calendar.monthrange(int(m[1]), last)[1])
        if m := re.fullmatch(r"(\d{4})-M?(\d\d)", text):
            return date(int(m[1]), int(m[2]), 1), date(int(m[1]), int(m[2]), calendar.monthrange(int(m[1]), int(m[2]))[1])
        if m := re.fullmatch(r"(\d{4})-W(\d\d)", text):
            first = date.fromisocalendar(int(m[1]), int(m[2]), 1)
            return first, first + timedelta(days=6)
        if re.fullmatch(r"\d{4}-\d\d-\d\d", text):
            return (day := date.fromisoformat(text)), day
    except ValueError:
        pass
    return None


def period_arg(text: str) -> str:
    if days(text) is None:
        raise argparse.ArgumentTypeError(f"{text!r} is no period: write 2026, 2026-Q3, 2026-11 or 2026-11-30")
    return text.strip().upper()


def year_arg(text: str) -> str:
    if not re.fullmatch(r"(19|20)\d\d", text.strip()):
        raise argparse.ArgumentTypeError(f"{text!r} is no year: write four digits, such as 2024")
    return text.strip()


def day_arg(text: str) -> date:
    try:
        if re.fullmatch(r"\d{4}-\d\d-\d\d", text.strip()):
            return date.fromisoformat(text.strip())
    except ValueError:
        pass
    raise argparse.ArgumentTypeError(f"{text!r} is no day: write YYYY-MM-DD")


def add_period(p: argparse.ArgumentParser) -> None:
    p.add_argument("--since", type=period_arg, help="First period, e.g. 2020, 2020-Q1 or 2020-01")
    p.add_argument("--until", type=period_arg, help="Last period, e.g. 2025")


def add_out(p: argparse.ArgumentParser) -> None:
    p.add_argument("--out", default="./sources")


def in_order(since: str | None, until: str | None) -> None:
    if since and until and days(since)[0] > days(until)[1]:
        stop(f"--since {since} is later than --until {until}", EXIT_USAGE)


def words(text: str, what: str) -> list[str]:
    """The codes of a comma list, each once."""
    out = list(dict.fromkeys(x.strip() for x in text.split(",") if x.strip()))
    if not out:
        stop(f"{what} names nothing: {text!r}", EXIT_USAGE)
    return out


def code_of(text: str, codes: Iterable[str], where: str) -> str | None:
    """The code of a list that a text names: the one written exactly so, or else the only one that differs from it in capitals. None: the list has
    none. When several differ from it in capitals only, the run ends, for nothing tells which was meant."""
    text, found = text.strip(), []
    for code in dict.fromkeys(codes):
        if code == text:
            return code
        if code.lower() == text.lower():
            found.append(code)
    if len(found) > 1:
        stop(f"{text!r} can mean {' or '.join(found)} in {where}: write the one you mean with its capitals", EXIT_USAGE)
    return found[0] if found else None


def within(rows: list[Row], column: str, since: str | None, until: str | None, who: str) -> list[Row]:
    """The rows whose whole period lies between the two, for a publisher that does not cut the answer itself."""
    low, high = days(since)[0] if since else date.min, days(until)[1] if until else date.max
    kept = []
    for r in rows:
        if (span := days(str(r[column]))) is None:
            stop(f"{who} sent a period that Fazan cannot read: {r[column]!r}")
        if low <= span[0] and span[1] <= high:
            kept.append(r)
    return kept


# ---------------- The check of what came back ----------------

def _gap(size: int) -> int:
    """How many days may be missing at an end before a whole period is. Daily figures pause over weekends and holidays.
    Periods of one kind differ by up to 3 days: before a figure of March (31 days) a missing February leaves 28."""
    return 6 if size == 1 else size - 3 if size >= 28 else size


def check(rows: list[Row], who: str, *, series: list[str], wanted: dict[str, list[str]], period: str = "TIME_PERIOD",
          value: str = "OBS_VALUE", since: str | None = None, until: str | None = None) -> dict[str, Any]:
    """Facts on the rows for the record. Rows that nobody asked for end the run; what was asked for and is not there is said in `notes`.

    wanted has, for a column, the values asked for. series are the columns that together name one line of figures.
    """
    def filled(r: Row) -> bool:
        return str(r[value] if r[value] is not None else "").strip() not in ("", "NaN", "-", "..", "n/a")

    if not any(filled(r) for r in rows):
        stop(f"{who} has no figure for this question{' (it sent rows without a value)' if rows else ''}", EXIT_NOT_FOUND)
    notes: list[str] = []
    for column, asked in wanted.items():
        if foreign := {str(r[column]) for r in rows} - set(asked):
            stop(f"{who} sent {column} {', '.join(sorted(foreign)[:5])}, which nobody asked for (asked: {', '.join(asked[:20])}): nothing was saved")
        have = {str(r[column]) for r in rows if filled(r)}
        if gone := [a for a in asked if a not in have]:
            notes.append(f"no figure for {column} {', '.join(gone)}")
    in_order(since, until)
    low, high = days(since)[0] if since else None, days(until)[1] if until else None
    lines: dict[tuple, list[tuple[date, date, str]]] = defaultdict(list)
    empty = 0
    for r in rows:
        span = days(str(r[period]))
        if span is None:
            stop(f"{who} sent a period that Fazan cannot read: {r[period]!r}")
        if low and span[1] < low or high and span[0] > high:
            stop(f"{who} sent the period {r[period]}, outside the one asked for ({since or 'start'} to {until or 'latest'}): nothing was saved")
        if filled(r):
            size = (span[1] - span[0]).days + 1
            lines[(*(str(r[c]) for c in series), {1: 1, 7: 7}.get(size, size // 28))].append((*span, str(r[period])))
        else:
            empty += 1
    late, early, holes, twice = [], [], [], 0
    for name, spans in lines.items():
        spans.sort()
        label = " ".join(str(x) for x in name[:-1] if x)
        first, last = spans[0], spans[-1]
        if low and (first[0] - low).days >= _gap((first[1] - first[0]).days + 1):
            late.append(f"{label} starts at {first[2]}")
        if high and (high - last[1]).days >= _gap((last[1] - last[0]).days + 1):
            early.append(f"{label} ends at {last[2]}")
        for a, b in zip(spans, spans[1:]):
            if a[2] == b[2]:
                twice += 1
            elif a[0] != a[1] and (b[0] - a[1]).days > 1:
                holes.append(f"{label} has nothing between {a[2]} and {b[2]}")
    holed = len({x.split(" has nothing between ")[0] for x in holes})  # one series can have several holes
    for found, count, what in ((late, len(late), f"start after {since}"), (early, len(early), f"end before {until}"), (holes, holed, "have a hole")):
        if found:
            notes.append(f"{count} of {len(lines)} series {what}: {'; '.join(found[:3])}{' ...' if len(found) > 3 else ''}")
    if twice:
        notes.append(f"{twice} periods come twice in the same series: read the other columns before you quote one")
    if empty:
        notes.append(f"{empty} of {len(rows)} rows have no value")
    ends = [x for spans in lines.values() for x in spans]
    return {"rows": len(rows), "series": len(lines), "first_period": min(ends)[2], "last_period": max(ends, key=lambda x: x[1])[2],
            "complete": not notes, "notes": notes}


def to_csv(rows: list[Row]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def save(a: argparse.Namespace, name: str, content: str | bytes, got: list[Answer], facts: dict[str, Any], *, dataset: str, page: str, credit: str,
         as_of: str | None = None, **more: Any) -> None:
    """Write the CSV and its record, and say on the screen what is missing."""
    for note in facts["notes"]:
        info(f"WARNING: INCOMPLETE: {note}", tool=TOOL)
    write_artifact(
        a.out, safe_filename(name) + ".csv", content, kind="data", source_url=got[0].url, retrieved_at=min(g.retrieved_at for g in got),
        source_bytes=b"".join(g.body for g in got), citation_url=page,
        version_or_as_of=as_of or f"{getattr(a, 'since', None) or 'start'}-{getattr(a, 'until', None) or 'latest'}",
        extra={"dataset": dataset, **facts, **more, "credit": credit},
    )


def show(found: list[Row], limit: int, what: str) -> None:
    """The first hits of a search as JSON lines, and how many there are."""
    if not found:
        stop(f"nothing found for {what}", EXIT_NOT_FOUND)
    for row in found[:limit]:
        emit(row)
    if len(found) > limit:
        info(f"{len(found)} hits, the first {limit} are shown: use more words, or raise --limit", tool=TOOL)


def matches(query: str, *texts: str) -> bool:
    """Every word of the query stands somewhere in the texts."""
    hay = " ".join(texts).lower()
    return all(w in hay for w in query.lower().split())


def limit_arg(text: str) -> int:
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"{text!r} is no number of hits: write 1 or more")
    return int(text)


def add_search(sub: Any, name: str, help_: str) -> argparse.ArgumentParser:
    p = sub.add_parser(name, help=help_)
    p.add_argument("query", nargs="+", help="Words that must all occur")
    p.add_argument("--limit", type=limit_arg, default=25)
    return p
