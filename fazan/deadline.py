"""Legal deadline calculation: `fazan deadline`.

Counts calendar or working days, months, or years under the chosen legal regime and saves a citable
calculation record inside a case folder so answers do not rely on mental calendar math.
"""
from __future__ import annotations

import argparse
import calendar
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

# Effective dates of historical counting-rule reforms in Spain.
_ES_ADMIN_REFORM = date(2016, 10, 2)  # Law 39/2015 entry into force (Saturdays excluded from working days)
_ES_COURT_SAT_REFORM = date(2004, 1, 15)  # Organic Law 19/2003 amending LOPJ art. 182.1 (Saturdays, 24 & 31 Dec excluded)
_ES_COURT_XMAS_REFORM = date(2022, 12, 24)  # Organic Law 14/2022 (24 Dec-6 Jan court recess; 2004-2022 only 24 & 31 Dec)

REGIMES: dict[str, tuple[str, str]] = {
    "eu": ("EU acts (Regulation (EEC, Euratom) No 1182/71, art. 3; not art. 4 effective dates)", "calendar days (min. 2 working days for periods >= 2 days), rolling off weekends and holidays"),
    "civil": ("Spanish private/civil law (Civil Code, art. 5)", "calendar days; does not roll off weekends or holidays"),
    "es-admin": ("Spanish administrative procedure (Law 39/2015, art. 30; pre-2016-10-02 Law 30/1992, art. 48)", "working days (Mon-Fri from 2016-10-02; Mon-Sat earlier), or calendar days with --calendar-days; months/years roll off non-working end"),
    "es-court": ("Spanish courts (LEC arts. 130, 133; LOPJ arts. 182, 183)", "working days skipping weekends, holidays, August, and Christmas recess (24 Dec-6 Jan from 2022-12-24; 24 & 31 Dec in 2004-2022; pre-2004 counted Saturdays and 24/31 Dec)"),
    "ecthr": ("European Court of Human Rights (Sabri Gunes v. Turkey)", "calendar days/months; does not roll off weekends or holidays"),
}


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


def _is_christmas_recess(d: date) -> bool:
    if d >= _ES_COURT_XMAS_REFORM:
        return (d.month == 12 and d.day >= 24) or (d.month == 1 and d.day <= 6)
    if d >= _ES_COURT_SAT_REFORM:
        # 2004-01-15 to 2022-12-23: LOPJ art. 182.1 / LEC art. 130.2 excluded 24 Dec and 31 Dec individually.
        return d.month == 12 and d.day in (24, 31)
    return False


def _is_non_working(
    d: date,
    *,
    regime: str,
    holidays: set[date],
    include_august: bool,
    include_christmas: bool,
) -> str:
    """Return reason why `d` is non-working for `regime`, or '' if working."""
    if regime == "es-admin" and d < _ES_ADMIN_REFORM:
        if d.weekday() == 6:
            return "Sunday (pre-Law 39/2015)"
    elif regime == "es-court" and d < _ES_COURT_SAT_REFORM:
        if d.weekday() == 6:
            return "Sunday (pre-LO 19/2003)"
    elif d.weekday() >= 5:
        return "weekend"
    if d in holidays:
        return "holiday"
    if regime == "es-court":
        if not include_august and d.month == 8:
            return "August (court recess)"
        if not include_christmas and _is_christmas_recess(d):
            return "24 Dec-6 Jan (court recess)" if d >= _ES_COURT_XMAS_REFORM else "24/31 Dec (pre-LO 14/2022 court recess)"
    return ""


def _next_working(
    d: date,
    *,
    regime: str,
    holidays: set[date],
    include_august: bool,
    include_christmas: bool,
    skipped: list[tuple[date, str]],
) -> date:
    while why := _is_non_working(d, regime=regime, holidays=holidays, include_august=include_august, include_christmas=include_christmas):
        skipped.append((d, why))
        d += timedelta(days=1)
    return d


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
) -> dict[str, Any]:
    if regime not in REGIMES:
        die(f"unknown regime {regime!r}; choose from {', '.join(REGIMES)}", EXIT_USAGE, tool=TOOL)
    given = [(name, val) for name, val in (("days", days), ("months", months), ("years", years)) if val is not None]
    if len(given) != 1:
        die("specify exactly one of --days, --months, or --years (positive integer)", EXIT_USAGE, tool=TOOL)
    unit_name, unit_val = given[0]
    if unit_val <= 0:
        die(f"--{unit_name} must be a positive integer", EXIT_USAGE, tool=TOOL)
    bounds = {"days": MAX_DAYS, "months": MAX_MONTHS, "years": MAX_YEARS}
    if unit_val > bounds[unit_name]:
        die(f"--{unit_name} exceeds maximum supported value ({bounds[unit_name]})", EXIT_USAGE, tool=TOOL)

    # Reject incompatible flag combinations rather than silently ignoring them.
    if start_inclusive and unit_name != "days":
        die("--start-inclusive applies only to --days (months and years run date-to-date)", EXIT_USAGE, tool=TOOL)
    if (include_august or include_christmas or pause_august_months) and regime != "es-court":
        die("--include-august, --include-christmas, and --pause-august-months apply only to --regime es-court", EXIT_USAGE, tool=TOOL)
    if include_august and pause_august_months:
        die("cannot combine --include-august with --pause-august-months", EXIT_USAGE, tool=TOOL)
    if pause_august_months and unit_name != "months":
        die("--pause-august-months applies only to --months", EXIT_USAGE, tool=TOOL)
    if calendar_days and (regime != "es-admin" or unit_name != "days"):
        die("--calendar-days applies only to --regime es-admin with --days", EXIT_USAGE, tool=TOOL)
    if working_days and (regime != "eu" or unit_name != "days"):
        die("--working-days applies only to --regime eu with --days", EXIT_USAGE, tool=TOOL)

    hols = set(holidays or ())
    skipped: list[tuple[date, str]] = []
    rolled = False
    grace: date | None = None
    warnings: list[str] = []

    try:
        if unit_name == "days":
            n_days = unit_val
            count_working = (regime == "es-admin" and not calendar_days) or regime == "es-court" or (regime == "eu" and working_days)
            if count_working:
                cur = start if start_inclusive else start + timedelta(days=1)
                counted = 0
                while True:
                    why = _is_non_working(cur, regime=regime, holidays=hols, include_august=include_august, include_christmas=include_christmas)
                    if why:
                        skipped.append((cur, why))
                    else:
                        counted += 1
                        if counted == n_days:
                            end = cur
                            break
                    cur += timedelta(days=1)
            else:
                # Calendar days (eu default, civil, ecthr, es-admin --calendar-days).
                first_counted = start if start_inclusive else start + timedelta(days=1)
                end = first_counted + timedelta(days=n_days - 1)
                if regime == "eu":
                    # Regulation 1182/71 art. 3(5): periods of >= 2 days must include at least 2 working days.
                    if n_days >= 2:
                        work_in_span = sum(
                            1
                            for i in range((end - first_counted).days + 1)
                            if not _is_non_working(first_counted + timedelta(days=i), regime="eu", holidays=hols, include_august=True, include_christmas=True)
                        )
                        while work_in_span < 2:
                            end += timedelta(days=1)
                            why = _is_non_working(end, regime="eu", holidays=hols, include_august=True, include_christmas=True)
                            if why:
                                skipped.append((end, why))
                            else:
                                work_in_span += 1
                                rolled = True
                    moved = _next_working(end, regime="eu", holidays=hols, include_august=True, include_christmas=True, skipped=skipped)
                    rolled = rolled or (moved != end)
                    end = moved
                elif regime == "es-admin":
                    # Law 39/2015 art. 30.5: even calendar-day administrative deadlines roll off a non-working last day.
                    moved = _next_working(end, regime="es-admin", holidays=hols, include_august=True, include_christmas=True, skipped=skipped)
                    rolled = moved != end
                    end = moved
        else:
            total_months = unit_val if unit_name == "months" else unit_val * 12
            if regime == "es-court" and pause_august_months:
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
                if regime == "es-court" and not include_august:
                    # Warn if the month/year span crosses August without --pause-august-months.
                    span_months = {(start.year * 12 + (start.month - 1) + i) % 12 + 1 for i in range(total_months + 1)}
                    if 8 in span_months:
                        warnings.append("This court period crosses August: for ordinary Spanish administrative-court appeals (LJCA art. 128.2), pass --pause-august-months.")
            if regime in ("eu", "es-admin", "es-court"):
                moved = _next_working(end, regime=regime, holidays=hols, include_august=include_august, include_christmas=include_christmas, skipped=skipped)
                rolled = moved != end
                end = moved

        if regime == "es-court":
            grace_skip: list[tuple[date, str]] = []
            grace = _next_working(end + timedelta(days=1), regime=regime, holidays=hols, include_august=include_august, include_christmas=include_christmas, skipped=grace_skip)
    except OverflowError:
        die("computed date is out of supported range", EXIT_USAGE, tool=TOOL)

    if regime in ("eu", "es-admin", "es-court") and not hols:
        warnings.append("No public holidays were supplied (--holidays): national, regional, or local holidays can move the last day.")
    if regime == "es-admin" and start < _ES_ADMIN_REFORM:
        warnings.append("Start date is before 2016-10-02 (Law 39/2015): Saturdays were counted as working days under Law 30/1992 art. 48.")
    if regime == "es-court" and start < _ES_COURT_SAT_REFORM:
        warnings.append("Start date is before 2004-01-15 (LO 19/2003): Saturdays, 24 Dec, and 31 Dec were working days in Spanish courts under earlier LOPJ art. 182.")
    elif regime == "es-court" and start < _ES_COURT_XMAS_REFORM:
        warnings.append("Start date is before 2022-12-24 (LO 14/2022): only 24 and 31 December were court-excluded days (not 24 Dec-6 Jan). Also check COVID-19 suspension if in March-June 2020.")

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
        )
        if on
    ]
    return {
        "deadline_edition": DEADLINE_EDITION,
        "start": start.isoformat(),
        "start_weekday": start.strftime("%A"),
        "regime": regime,
        "regime_label": REGIMES[regime][0],
        "regime_rule": REGIMES[regime][1],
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
        "last_day_human": f"{end.strftime('%A')} {end.day} {end.strftime('%B')} {end.year}",
        "grace_day": grace.isoformat() if grace else None,
        "grace_day_human": f"{grace.strftime('%A')} {grace.day} {grace.strftime('%B')} {grace.year} at 15:00 (conditional safety net under LEC art. 135.5 where applicable to written filings)" if grace else None,
        "warnings": warnings,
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
        )
    except (KeyError, TypeError, ValueError, SystemExit):
        return None


def format_markdown(result: dict[str, Any], *, note: str = "") -> str:
    clean_note = _sanitize_note(note) if note else ""
    flags_line = ", ".join(result["active_flags"]) if result["active_flags"] else "none"
    lines = [
        f"# Deadline calculation: {result['period']} from {result['start']} ({result['regime']})",
        "",
        f"- **Regime:** {result['regime_label']} ({result['regime_rule']})",
        f"- **Start date:** {result['start_weekday']} {result['start']} ({'inclusive' if result['start_inclusive'] else 'counts from the day after'})",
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
    if result["skipped"]:
        shown = ", ".join(f"{s['date']} ({s['reason']})" for s in result["skipped"][:20])
        more = f" (+{len(result['skipped']) - 20} more)" if len(result["skipped"]) > 20 else ""
        lines.append(f"Skipped non-working days ({len(result['skipped'])}): {shown}{more}.")
    for w in result["warnings"]:
        lines.append(f"WARNING: {w}")
    return "\n".join(lines) + "\n"


def cmd_deadline(a: argparse.Namespace) -> None:
    start = _parse_iso(a.frm, "--from")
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
    )
    md = format_markdown(result, note=clean_note)
    print(f"Regime:   {result['regime_label']}")
    print(f"Start:    {result['start_weekday']} {result['start']} ({'inclusive' if result['start_inclusive'] else 'next day starts count'})")
    print(f"Period:   {result['period']}" + (f" ({', '.join(result['active_flags'])})" if result["active_flags"] else ""))
    print(f"Last day: {result['last_day_human']} ({result['last_day']})")
    if result["grace_day_human"]:
        print(f"Safety:   {result['grace_day_human']}")
    if result["skipped"]:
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
        )).encode()
    ).hexdigest()[:8]
    fname = safe_filename(f"deadline_{result['regime']}_{re.sub(r'[^0-9]', '', result['start'])}_{key}.md")
    rel = f"sources/{fname}" if out_dir == case_dir / "sources" else str(out_dir / fname)
    with capture_call(["deadline", "--from", result["start"], "--regime", result["regime"]]):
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
            },
        )
    print(f"Cite:     [deadline calculation]({rel})")
