"""Legal deadline calculation: `fazan deadline`.

Counts calendar or working days, months, or years under the chosen legal regime and saves a citable
calculation record inside a case folder so answers do not rely on mental calendar math. `--before` counts back from a day, such as a
hearing: most laws have no rule for that, and what they leave open is printed.
"""
from __future__ import annotations

import argparse
import calendar
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
import hashlib
from pathlib import Path
import re
from typing import Any

from fazan._http import EXIT_USAGE, capture_call, die, now_iso, safe_filename, write_artifact

TOOL = "deadline"
SOURCE_URL = "fazan://deadline"
DEADLINE_EDITION = 1

MAX_DAYS = 36500
MAX_MONTHS = 1200
MAX_YEARS = 100
DAY_OFF = ("earlier", "later", "stay")

# Effective dates of historical counting-rule reforms in Spain.
_ES_ADMIN_REFORM = date(2016, 10, 2)  # Law 39/2015 entry into force (Saturdays excluded from working days)
_ES_COURT_SAT_REFORM = date(2004, 1, 15)  # Organic Law 19/2003 amending LOPJ art. 182.1 (Saturdays, 24 & 31 Dec excluded)
_ES_COURT_XMAS_REFORM = date(2022, 12, 24)  # Organic Law 14/2022 (24 Dec-6 Jan court recess; 2004-2022 only 24 & 31 Dec)


def _es_court_recess(d: date, include_august: bool, include_christmas: bool) -> str:
    """The days that Spanish courts do not count besides weekends and holidays."""
    if not include_august and d.month == 8:
        return "August (court recess)"
    if include_christmas:
        return ""
    if d >= _ES_COURT_XMAS_REFORM:
        return "24 Dec-6 Jan (court recess)" if (d.month == 12 and d.day >= 24) or (d.month == 1 and d.day <= 6) else ""
    # 2004-01-15 to 2022-12-23: LOPJ art. 182.1 / LEC art. 130.2 excluded 24 Dec and 31 Dec individually.
    return "24/31 Dec (pre-LO 14/2022 court recess)" if d >= _ES_COURT_SAT_REFORM and d.month == 12 and d.day in (24, 31) else ""


@dataclass(frozen=True)
class Regime:
    """The counting rules of one legal regime. A new regime is one more entry in REGIMES."""

    label: str
    rule: str
    counts_working_days: bool = False  # what --days counts; --calendar-days and --working-days choose the other
    min_working_days: int = 0  # a period of two calendar days or more holds at least so many working days
    rolls: bool = False  # a last day that is not a working day moves to the next one
    options: frozenset[str] = frozenset()  # the options of `compute` that only some regimes have
    saturdays_off: tuple[date, str] = (date.min, "")  # the day from which Saturdays do not count, and the law that said so
    recess: Callable[[date, bool, bool], str] | None = None  # why a day does not count besides weekends and holidays
    grace: str = ""  # what may still be done on the working day after the last day
    before: tuple[tuple[date, str], ...] = ()  # warnings for a start before these dates; the first that fits is given
    back: str = ""  # what its law says about counting back
    back_stays: bool = False  # its law says that a period counted back ends where it ends, also on a day off


REGIMES: dict[str, Regime] = {
    "eu": Regime(
        "EU acts (Regulation (EEC, Euratom) No 1182/71, art. 3; not art. 4 effective dates)",
        "calendar days (min. 2 working days for periods >= 2 days), rolling off weekends and holidays",
        min_working_days=2,  # art. 3(5)
        rolls=True,
        options=frozenset({"working_days"}),
        back="Art. 3(1): the day of the event is not counted. Art. 3(4), second subparagraph: the move to the next working day does not apply to a period counted back, so the last day stays where it falls. Art. 3(5): two days or more hold at least two working days",
        back_stays=True,
    ),
    "civil": Regime(
        "Spanish private/civil law (Civil Code, art. 5)",
        "calendar days; does not roll off weekends or holidays",
        back="Art. 5 has no rule on counting back. It leaves out the day from which one counts (5.1) and counts days off like all others (5.2). It does not say what happens when a period counted back ends on a day off",
    ),
    "es-admin": Regime(
        "Spanish administrative procedure (Law 39/2015, art. 30; pre-2016-10-02 Law 30/1992, art. 48)",
        "working days (Mon-Fri from 2016-10-02; Mon-Sat earlier), or calendar days with --calendar-days; months/years roll off non-working end",
        counts_working_days=True,
        rolls=True,  # art. 30.5: calendar days too
        options=frozenset({"calendar_days"}),
        saturdays_off=(_ES_ADMIN_REFORM, "Law 39/2015"),
        before=((_ES_ADMIN_REFORM, "Start date is before 2016-10-02 (Law 39/2015): Saturdays were counted as working days under Law 30/1992 art. 48."),),
        back="Art. 30 has no rule on counting back. It leaves days off out of a period in days (30.2) and speaks only of a count that begins the day after (30.3) and of an end that moves to the next working day (30.5)",
    ),
    "es-court": Regime(
        "Spanish courts (LEC arts. 130, 133; LOPJ arts. 182, 183)",
        "working days skipping weekends, holidays, August, and Christmas recess (24 Dec-6 Jan from 2022-12-24; 24 & 31 Dec in 2004-2022; pre-2004 counted Saturdays and 24/31 Dec)",
        counts_working_days=True,
        rolls=True,
        options=frozenset({"include_august", "include_christmas", "pause_august_months"}),
        saturdays_off=(_ES_COURT_SAT_REFORM, "LO 19/2003"),
        recess=_es_court_recess,
        grace="at 15:00 (conditional safety net under LEC art. 135.5 where applicable to written filings)",
        before=(
            (_ES_COURT_SAT_REFORM, "Start date is before 2004-01-15 (LO 19/2003): Saturdays, 24 Dec, and 31 Dec were working days in Spanish courts under earlier LOPJ art. 182."),
            (_ES_COURT_XMAS_REFORM, "Start date is before 2022-12-24 (LO 14/2022): only 24 and 31 December were court-excluded days (not 24 Dec-6 Jan). Also check COVID-19 suspension if in March-June 2020."),
        ),
        back="LEC art. 133 and LOPJ art. 185 have no rule on counting back. They leave days off out of a period in days (133.2, 185.1) and speak only of a count that begins the day after (133.1) and of an end that moves to the next working day (133.4, 185.2)",
    ),
    "ecthr": Regime(
        "European Court of Human Rights (Sabri Gunes v. Turkey)",
        "calendar days/months; does not roll off weekends or holidays",
        back="The judgment is about the time limit for an application, which runs forward, and says nothing on counting back. It starts on the day after the event (§ 44) and does not move an end on a day off (§ 61)",
    ),
}


def _having(option: str) -> str:
    """The regimes that have an option, for the message to somebody who used it with another."""
    return " or ".join(name for name, r in REGIMES.items() if option in r.options)


def _parse_iso(value: str, label: str) -> date:
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        die(f"{label} must be YYYY-MM-DD, got {value!r}", EXIT_USAGE, tool=TOOL)
        raise AssertionError("unreachable")


def _parse_holidays(values: list[str] | None) -> set[date]:
    days: set[date] = set()
    for raw in values or []:
        for part in raw.split(","):
            part = part.strip()
            if part:
                days.add(_parse_iso(part, "--holidays"))
    return days


def _sanitize_note(note: str) -> str:
    """Collapse all whitespace (including Unicode line separators) so --note cannot inject a Markdown body or split JSONL."""
    clean = re.sub(r"[\s\u2028\u2029]+", " ", note).strip()
    if clean == "---" or re.search(r"(?:^|\s)---(?:\s|$)", clean):
        die("--note cannot contain Markdown horizontal rules (`---`)", EXIT_USAGE, tool=TOOL)
    return clean[:300]


def _add_months_from(year: int, month: int, anchor_day: int, months: int) -> date:
    total = (year * 12 + (month - 1)) + months
    y, m = divmod(total, 12)
    m += 1
    if not 1 <= y <= 9999:
        die("computed date is out of supported range (years 1-9999)", EXIT_USAGE, tool=TOOL)
    last_day = calendar.monthrange(y, m)[1]
    return date(y, m, min(anchor_day, last_day))


def _is_non_working(d: date, *, rules: Regime, holidays: set[date], include_august: bool, include_christmas: bool) -> str:
    """Return reason why `d` is non-working under `rules`, or '' if working."""
    since, law = rules.saturdays_off
    if d < since:
        if d.weekday() == 6:
            return f"Sunday (pre-{law})"
    elif d.weekday() >= 5:
        return "weekend"
    if d in holidays:
        return "holiday"
    return rules.recess(d, include_august, include_christmas) if rules.recess else ""


def _next_working(
    d: date,
    *,
    rules: Regime,
    holidays: set[date],
    include_august: bool,
    include_christmas: bool,
    skipped: list[tuple[date, str]],
) -> date:
    while why := _is_non_working(d, rules=rules, holidays=holidays, include_august=include_august, include_christmas=include_christmas):
        skipped.append((d, why))
        d += timedelta(days=1)
    return d


def _human(d: date) -> str:
    return f"{d.strftime('%A')} {d.day} {d.strftime('%B')} {d.year}"


def _count_back(
    event: date, unit: str, n: int, *, rules: Regime, off: Callable[[date], str], by_working_days: bool, start_inclusive: bool, full_days: bool, if_day_off: str
) -> tuple[date, list[tuple[date, str]], dict[str, Any], list[str]]:
    """(the last day, the days skipped, what a record of a count back holds besides, warnings) of a period that ends before `event`."""
    one = timedelta(days=1)
    skipped: list[tuple[date, str]] = []
    warnings: list[str] = []
    if unit == "days":
        end = event if start_inclusive else event - one
        counted = working = 0
        # A period in calendar days goes on until it holds the working days that its law asks for.
        wanted = 0 if by_working_days or n < 2 else rules.min_working_days
        while True:
            why = off(end)
            if by_working_days and why:
                skipped.append((end, why))
            elif counted >= n and why:
                skipped.append((end, f"{why}, added for the minimum of working days"))
            else:
                counted += 1
                working += not why
            if counted >= n and working >= wanted and not (by_working_days and why):
                break
            end -= one
    else:
        end = _add_months_from(event.year, event.month, event.day, -n * (12 if unit == "years" else 1))
        if end.day != event.day:
            warnings.append(f"{end.strftime('%B')} {end.year} has no day {event.day}: the last day of that month was taken" + ("." if rules.back_stays else ", as the law says for counting forward."))
    nth = end
    if full_days:
        end -= one
    counted_to, why = end, off(end)
    choices: dict[str, date] = {}
    if why and not rules.back_stays:
        days = {}
        for how, step in (("earlier", -one), ("later", one)):
            d, days[how] = end, []
            while reason := off(d):
                days[how].append((d, reason))
                d += step
            if d < event:  # behind the event there is nothing left to do in time
                choices[how] = d
        choices["stay"] = end
        if if_day_off and if_day_off not in choices:
            die(f"no working day is left between {end.isoformat()} and {event.isoformat()}: --if-day-off {if_day_off} cannot be used", EXIT_USAGE, tool=TOOL)
        how = if_day_off or "earlier"
        end = choices[how]
        if how != "stay":
            skipped += days[how]
    # What the law can mean: earlier, or its forward rule. A law that never moves an end offers no day after it.
    second = "later" if rules.rolls and "later" in choices else "stay"
    extra = {
        "before": True, "full_days": full_days, "if_day_off": if_day_off, "counted_to": counted_to.isoformat(), "day_off": why, 
        "possible_days": {how: choices[how].isoformat() for how in ("earlier", second)} if choices and not if_day_off else {},
        "other_reading": (nth if full_days else nth - one).isoformat(), "rule_back": rules.back,
    }
    return end, skipped, extra, warnings


def compute(
    *,
    start: date,
    regime: str,
    days: int | None = None,
    months: int | None = None,
    years: int | None = None,
    holidays: set[date] | None = None,
    start_inclusive: bool = False,
    include_august: bool = False,
    include_christmas: bool = False,
    pause_august_months: bool = False,
    calendar_days: bool = False,
    working_days: bool = False,
    before: bool = False,
    full_days: bool = False,
    if_day_off: str = "",
) -> dict[str, Any]:
    """The last day of a period from `start`, or with `before` of one that is counted back from it."""
    if regime not in REGIMES:
        die(f"unknown regime {regime!r}; choose from {', '.join(REGIMES)}", EXIT_USAGE, tool=TOOL)
    rules = REGIMES[regime]
    given = [(name, val) for name, val in (("days", days), ("months", months), ("years", years)) if val is not None]
    if len(given) != 1:
        die("specify exactly one of --days, --months, or --years (positive integer)", EXIT_USAGE, tool=TOOL)
    unit_name, unit_val = given[0]
    if unit_val <= 0:
        die(f"--{unit_name} must be a positive integer. To count back from a day, use --before DATE in the place of --from", EXIT_USAGE, tool=TOOL)
    bounds = {"days": MAX_DAYS, "months": MAX_MONTHS, "years": MAX_YEARS}
    if unit_val > bounds[unit_name]:
        die(f"--{unit_name} exceeds maximum supported value ({bounds[unit_name]})", EXIT_USAGE, tool=TOOL)

    # Reject incompatible flag combinations rather than silently ignoring them.
    if start_inclusive and unit_name != "days":
        die("--start-inclusive applies only to --days (months and years run date-to-date)", EXIT_USAGE, tool=TOOL)
    if (include_august or include_christmas or pause_august_months) and "include_august" not in rules.options:
        die(f"--include-august, --include-christmas, and --pause-august-months apply only to --regime {_having('include_august')}", EXIT_USAGE, tool=TOOL)
    if include_august and pause_august_months:
        die("cannot combine --include-august with --pause-august-months", EXIT_USAGE, tool=TOOL)
    if pause_august_months and unit_name != "months":
        die("--pause-august-months applies only to --months", EXIT_USAGE, tool=TOOL)
    if calendar_days and ("calendar_days" not in rules.options or unit_name != "days"):
        die(f"--calendar-days applies only to --regime {_having('calendar_days')} with --days", EXIT_USAGE, tool=TOOL)
    if working_days and ("working_days" not in rules.options or unit_name != "days"):
        die(f"--working-days applies only to --regime {_having('working_days')} with --days", EXIT_USAGE, tool=TOOL)

    if (full_days or if_day_off) and not before:
        die("--full-days and --if-day-off apply only to counting back with --before", EXIT_USAGE, tool=TOOL)
    if before and pause_august_months:
        die("--pause-august-months is a rule for bringing an appeal (LJCA art. 128.2) and cannot be used with --before", EXIT_USAGE, tool=TOOL)
    if full_days and start_inclusive:
        die("--full-days leaves whole days between and --start-inclusive counts the date itself: choose one", EXIT_USAGE, tool=TOOL)
    if if_day_off not in ("", *DAY_OFF):
        die(f"--if-day-off must be one of {', '.join(DAY_OFF)}", EXIT_USAGE, tool=TOOL)
    if if_day_off and rules.back_stays:
        die(f"--if-day-off cannot be used with --regime {regime}, whose law settles it. {rules.back}", EXIT_USAGE, tool=TOOL)

    hols = set(holidays or ())
    skipped: list[tuple[date, str]] = []
    rolled = False
    grace: date | None = None
    warnings: list[str] = []
    back: dict[str, Any] = {}

    try:
        if before:
            off = lambda d: _is_non_working(d, rules=rules, holidays=hols, include_august=include_august, include_christmas=include_christmas)  # noqa: E731
            end, skipped, back, warnings = _count_back(
                start, unit_name, unit_val, rules=rules, off=off, by_working_days=working_days or rules.counts_working_days and not calendar_days,
                start_inclusive=start_inclusive, full_days=full_days, if_day_off=if_day_off,
            )
            if unit_name != "days" and rules.recess and not include_august and any(date(y, 8, 31) >= end and date(y, 8, 1) < start for y in range(end.year, start.year + 1)):
                warnings.append("This period crosses August, which was counted like any other month. No rule of this regime says that August pauses a period in months that is counted back.")
            if rules.grace:
                warnings.append("The extra morning of LEC art. 135.5 is not added: it is written for a period that runs forward.")
        elif unit_name == "days":
            n_days = unit_val
            if working_days or (rules.counts_working_days and not calendar_days):
                cur = start if start_inclusive else start + timedelta(days=1)
                counted = 0
                while True:
                    why = _is_non_working(cur, rules=rules, holidays=hols, include_august=include_august, include_christmas=include_christmas)
                    if why:
                        skipped.append((cur, why))
                    else:
                        counted += 1
                        if counted == n_days:
                            end = cur
                            break
                    cur += timedelta(days=1)
            else:
                first_counted = start if start_inclusive else start + timedelta(days=1)
                end = first_counted + timedelta(days=n_days - 1)
                if n_days >= 2 and rules.min_working_days:
                    work_in_span = sum(
                        1
                        for i in range(n_days)
                        if not _is_non_working(first_counted + timedelta(days=i), rules=rules, holidays=hols, include_august=include_august, include_christmas=include_christmas)
                    )
                    while work_in_span < rules.min_working_days:
                        end += timedelta(days=1)
                        why = _is_non_working(end, rules=rules, holidays=hols, include_august=include_august, include_christmas=include_christmas)
                        if why:
                            skipped.append((end, why))
                        else:
                            work_in_span += 1
                            rolled = True
        else:
            total_months = unit_val if unit_name == "months" else unit_val * 12
            if pause_august_months:
                # LJCA art. 128.2: August pauses month counting; STS 1931/2022 starts August notifications on 1 September.
                if start.month == 8:
                    skipped.append((date(start.year, 8, 1), "August pause (months; notified in August, starts 1 September)"))
                    anchor_y, anchor_m, anchor_d = start.year, 9, 1
                else:
                    anchor_y, anchor_m, anchor_d = start.year, start.month, start.day
                # Advance month count preserving anchor_d, skipping each August crossed without clamping intermediate months.
                m_idx = anchor_y * 12 + (anchor_m - 1)
                remaining = total_months
                while remaining > 0:
                    m_idx += 1
                    cur_y, cur_m0 = divmod(m_idx, 12)
                    if cur_m0 + 1 == 8:
                        skipped.append((date(cur_y, 8, 1), "August pause (months)"))
                        continue
                    remaining -= 1
                end = _add_months_from(anchor_y, anchor_m, anchor_d, m_idx - (anchor_y * 12 + (anchor_m - 1)))
            else:
                end = _add_months_from(start.year, start.month, start.day, total_months)
                if "pause_august_months" in rules.options and not include_august:
                    # Warn if the month/year span crosses August without --pause-august-months.
                    span_months = {(start.year * 12 + (start.month - 1) + i) % 12 + 1 for i in range(total_months + 1)}
                    if 8 in span_months:
                        warnings.append("This court period crosses August: for ordinary Spanish administrative-court appeals (LJCA art. 128.2), pass --pause-august-months.")
        if rules.rolls and not before:
            moved = _next_working(end, rules=rules, holidays=hols, include_august=include_august, include_christmas=include_christmas, skipped=skipped)
            rolled = rolled or moved != end
            end = moved

        if rules.grace and not before:
            grace_skip: list[tuple[date, str]] = []
            grace = _next_working(end + timedelta(days=1), rules=rules, holidays=hols, include_august=include_august, include_christmas=include_christmas, skipped=grace_skip)
    except OverflowError:
        die("computed date is out of supported range", EXIT_USAGE, tool=TOOL)

    if before and not hols:
        warnings.append("No public holidays were supplied (--holidays): a national, regional, or local holiday can change the last day.")
    elif rules.rolls and not hols:
        warnings.append("No public holidays were supplied (--holidays): national, regional, or local holidays can move the last day.")
    warnings.extend([text.replace("Start date is", "Part of the period is") if before else text for reform, text in rules.before if min(start, end) < reform][:1])

    unit_str = f"{unit_val} {unit_name}"
    active_flags = [
        flag
        for flag, on in (
            ("--start-inclusive", start_inclusive),
            ("--calendar-days", calendar_days),
            ("--working-days", working_days),
            ("--include-august", include_august),
            ("--include-christmas", include_christmas),
            ("--pause-august-months", pause_august_months),
            ("--before", before),
            ("--full-days", full_days),
            (f"--if-day-off {if_day_off}", bool(if_day_off)),
        )
        if on
    ]
    return {
        "deadline_edition": DEADLINE_EDITION,
        "start": start.isoformat(),
        "start_weekday": start.strftime("%A"),
        "regime": regime,
        "regime_label": rules.label,
        "regime_rule": rules.rule,
        "period": unit_str,
        "days": days,
        "months": months,
        "years": years,
        "start_inclusive": start_inclusive,
        "include_august": include_august,
        "include_christmas": include_christmas,
        "pause_august_months": pause_august_months,
        "calendar_days": calendar_days,
        "working_days": working_days,
        "active_flags": active_flags,
        "holidays": sorted(d.isoformat() for d in hols),
        "skipped": [{"date": d.isoformat(), "weekday": d.strftime("%A"), "reason": r} for d, r in skipped],
        "rolled_to_next_working": rolled,
        "last_day": end.isoformat(),
        "last_day_human": _human(end),
        "grace_day": grace.isoformat() if grace else None,
        "grace_day_human": f"{grace.strftime('%A')} {grace.day} {grace.strftime('%B')} {grace.year} {rules.grace}" if grace else None,
        "warnings": warnings,
        **back,
    }


def recompute_record(record: dict[str, Any]) -> dict[str, Any] | None:
    """Deterministically recompute a stored `fazan://deadline` manifest record; returns None if inputs are invalid/missing."""
    if record.get("source_url") != SOURCE_URL:
        return None
    if record.get("deadline_edition") != DEADLINE_EDITION:
        return None
    try:
        start = date.fromisoformat(str(record["start"]))
        regime = str(record["regime"])
        hols = {date.fromisoformat(h) for h in record.get("holidays") or []}
        return compute(
            start=start,
            regime=regime,
            days=record.get("days"),
            months=record.get("months"),
            years=record.get("years"),
            holidays=hols,
            start_inclusive=bool(record.get("start_inclusive", False)),
            include_august=bool(record.get("include_august", False)),
            include_christmas=bool(record.get("include_christmas", False)),
            pause_august_months=bool(record.get("pause_august_months", False)),
            calendar_days=bool(record.get("calendar_days", False)),
            working_days=bool(record.get("working_days", False)),
            before=bool(record.get("before", False)),
            full_days=bool(record.get("full_days", False)),
            if_day_off=str(record.get("if_day_off") or ""),
        )
    except (KeyError, TypeError, ValueError, SystemExit):
        return None


_MOVED = {"earlier": "moved to the working day before it", "later": "moved to the working day after it", "stay": "left on the day off"}


def _told_back(result: dict[str, Any]) -> list[tuple[str, str]]:
    """What a count back says besides its last day, for the screen and for the file."""
    day = lambda iso: f"{_human(date.fromisoformat(iso))} ({iso})"  # noqa: E731
    out = []
    if result["possible_days"]:
        out.append(("NOT SETTLED", f"the count ends on {day(result['counted_to'])}, a day off ({result['day_off']}), and the law of this regime does not say what follows when one counts back. Possible days: {'; '.join(f'{day(d)}, {_MOVED[how]}' for how, d in result['possible_days'].items())}. The earliest is given as the last day, because it is in time either way. Choose with --if-day-off {'|'.join(DAY_OFF)} when a rule or a court settles it"))
    elif result["day_off"]:
        moved = _MOVED[result["if_day_off"] or "stay"]
        out.append(("Day off", f"the count ends on {day(result['counted_to'])} ({result['day_off']}), {moved} {'as you chose with --if-day-off' if result['if_day_off'] else 'as the law says. If nothing can be done or delivered on that day, act before it'}"))
    if result["full_days"]:
        out.append(("Whole days", f"the whole period lies between the last day and the date. Without --full-days the count ends on {day(result['other_reading'])}, before any move for a day off"))
    elif not result["start_inclusive"]:
        out.append(("Whole days", f"if the rule wants the whole period to lie in between (\"clear days\", often also \"at least\"), the count ends one day earlier, on {day(result['other_reading'])}: add --full-days"))
    out.append(("Rule", result["rule_back"]))
    out.append(("Skipped", ", ".join(f"{s['date']} {s['weekday']} ({s['reason']})" for s in result["skipped"]) or "no day"))
    return out


def format_markdown(result: dict[str, Any], *, note: str = "") -> str:
    clean_note = _sanitize_note(note) if note else ""
    flags_line = ", ".join(result["active_flags"]) if result["active_flags"] else "none"
    back = bool(result.get("before"))
    lines = [
        f"# Deadline calculation: {result['period']} {'back ' if back else ''}from {result['start']} ({result['regime']})",
        "",
        f"- **Regime:** {result['regime_label']}{'' if back else f" ({result['regime_rule']})"}",
        f"- **{'Counted back from' if back else 'Start date'}:** {result['start_weekday']} {result['start']} ({'inclusive' if result['start_inclusive'] else 'counts from the day before' if back else 'counts from the day after'})",
        f"- **Period:** {result['period']}",
        f"- **Flags:** {flags_line}",
        f"- **Holidays supplied:** {', '.join(result['holidays']) if result['holidays'] else 'none'}",
        *(["- **Note:** " + clean_note] if clean_note else []),
        "",
        "---",
        "",
        f"Last day: {result['last_day_human']} ({result['last_day']}).",
    ]
    if result["grace_day_human"]:
        lines.append(f"Court safety net: {result['grace_day_human']}.")
    if back:
        lines += [f"{name}: {told}." for name, told in _told_back(result)]
    elif result["skipped"]:
        shown = ", ".join(f"{s['date']} ({s['reason']})" for s in result["skipped"][:20])
        more = f" (+{len(result['skipped']) - 20} more)" if len(result["skipped"]) > 20 else ""
        lines.append(f"Skipped non-working days ({len(result['skipped'])}): {shown}{more}.")
    for w in result["warnings"]:
        lines.append(f"WARNING: {w}")
    return "\n".join(lines) + "\n"


def cmd_deadline(a: argparse.Namespace) -> None:
    before = a.before is not None
    start = _parse_iso(a.before, "--before") if before else _parse_iso(a.frm, "--from")
    hols = _parse_holidays(a.holidays)
    clean_note = _sanitize_note(a.note) if a.note else ""
    explicit_case = a.case is not None
    case_dir = Path(a.case) if explicit_case else Path(".")
    if explicit_case and not a.out and not (case_dir / "case.toml").is_file():
        die(f"no case.toml in {case_dir.resolve()}: pass an existing case folder to --case, or --out DIR to save elsewhere", EXIT_USAGE, tool=TOOL)

    result = compute(
        start=start,
        regime=a.regime,
        days=a.days,
        months=a.months,
        years=a.years,
        holidays=hols,
        start_inclusive=a.start_inclusive,
        include_august=a.include_august,
        include_christmas=a.include_christmas,
        pause_august_months=a.pause_august_months,
        calendar_days=a.calendar_days,
        working_days=a.working_days,
        before=before,
        full_days=a.full_days,
        if_day_off=a.if_day_off or "",
    )
    md = format_markdown(result, note=clean_note)
    print(f"Regime:   {result['regime_label']}")
    if before:
        print(f"Before:   {result['start_weekday']} {result['start']} ({'counted as day 1' if result['start_inclusive'] else 'not counted: day 1 is the day before'})")
    else:
        print(f"Start:    {result['start_weekday']} {result['start']} ({'inclusive' if result['start_inclusive'] else 'next day starts count'})")
    print(f"Period:   {result['period']}" + (f" ({', '.join(result['active_flags'])})" if result["active_flags"] else ""))
    print(f"Last day: {result['last_day_human']} ({result['last_day']})")
    if result["grace_day_human"]:
        print(f"Safety:   {result['grace_day_human']}")
    if before:
        for name, told in _told_back(result):
            print(f"{name + ':':<9} {told}")
    elif result["skipped"]:
        print(f"Skipped:  {len(result['skipped'])} non-working day(s)")
    for w in result["warnings"]:
        print(f"NOTE:     {w}")

    out_dir = Path(a.out) if a.out else (case_dir / "sources" if (case_dir / "case.toml").is_file() else None)
    if out_dir is None:
        print("Note:     standalone calculation (not saved to a case folder; run inside a case folder or pass --case DIR / --out DIR to save)")
        return

    key = hashlib.sha256(
        repr((
            result["start"], result["regime"], result["days"], result["months"], result["years"],
            result["holidays"], result["start_inclusive"], result["include_august"],
            result["include_christmas"], result["pause_august_months"], result["calendar_days"], result["working_days"],
            *((result["full_days"], result["if_day_off"]) if before else ()),
        )).encode()
    ).hexdigest()[:8]
    fname = safe_filename(f"deadline_{result['regime']}_{'before_' if before else ''}{re.sub(r'[^0-9]', '', result['start'])}_{key}.md")
    rel = f"sources/{fname}" if out_dir == case_dir / "sources" else str(out_dir / fname)
    with capture_call(["deadline", "--before" if before else "--from", result["start"], "--regime", result["regime"]]):
        write_artifact(
            out_dir,
            fname,
            md,
            kind="data",
            source_url=SOURCE_URL,
            retrieved_at=now_iso(),
            version_or_as_of=result["last_day"].replace("-", ""),
            extra={
                "deadline_edition": DEADLINE_EDITION,
                "deadline": result["last_day"],
                "grace_day": result["grace_day"],
                "regime": result["regime"],
                "start": result["start"],
                "period": result["period"],
                "days": result["days"],
                "months": result["months"],
                "years": result["years"],
                "holidays": result["holidays"],
                "start_inclusive": result["start_inclusive"],
                "include_august": result["include_august"],
                "include_christmas": result["include_christmas"],
                "pause_august_months": result["pause_august_months"],
                "calendar_days": result["calendar_days"],
                "working_days": result["working_days"],
                **({k: result[k] for k in ("before", "full_days", "if_day_off", "possible_days")} if before else {}),
            },
        )
    print(f"Cite:     [deadline calculation]({rel})")
