"""Decisions of the US federal courts: `fazan law us-courts search|text`.

The Supreme Court (fazan/us_scotus.py) comes from GovInfo and supremecourt.gov, the lower courts (fazan/us_lower.py) from GovInfo.
No source here tells whether a decision was later reversed, vacated or overruled, and every result says so.
"""
from __future__ import annotations

import argparse
import re
from typing import Any

from fazan import _law, us_lower, us_scotus
from fazan._http import EXIT_USAGE, die

TOOL = "law"
_CITED = re.compile(rf"(?:.*?,? )?{us_scotus.CITATION}(?:, (?:at )?[\d–, -]+)?(?: ?\(.*\))?", re.I)
_GOVINFO = re.compile(r"(?:https?://www\.govinfo\.gov/\S*?)?(?:link/usreports/(\d+)/(\d+)|\b(USREPORTS-(\d+)-(\d+)(?:-\d+)?))(?:\.pdf|/mods\.xml|\?.*|/)?", re.I)


def _day(given: str | None, flag: str) -> str:
    day = _law._check_date8(given, flag)
    return _law._iso_date(day) if day else ""


def cmd_search(a: argparse.Namespace) -> None:
    if not 1 <= a.limit <= 50:
        die("--limit goes from 1 to 50: read single decisions, never the whole list", EXIT_USAGE, tool=TOOL)
    if a.court.lower().strip() not in ("scotus", "supreme court"):
        return us_lower.search(a.query, a.court.strip(), _day(a.since, "--from"), _day(a.until, "--to"), a.limit)
    if a.since or a.until:
        die("--from and --to work with --court for a lower court; the list of Supreme Court cases gives the day of each", EXIT_USAGE, tool=TOOL)
    us_scotus.search(a.query.strip(), a.limit, us_lower.old_cases)


def cmd_text(a: argparse.Namespace) -> None:
    asked = " ".join(a.id.split())
    if found := _GOVINFO.fullmatch(asked):
        return us_scotus.by_citation(a, int(found[1] or found[4]), int(found[2] or found[5]), (found[3] or "").upper())
    if found := re.fullmatch(us_scotus.FILE, asked):
        return us_scotus.by_file(a, found[1], int(found[2] or 1))
    if found := us_lower.asked_for(asked):
        return us_lower.text(a, *found)
    if found := _CITED.fullmatch(asked):
        return us_scotus.by_citation(a, int(found[1]), int(found[2]))
    if found := re.fullmatch(rf"(?:Nos?\. ?)?({us_scotus.DOCKET})", asked, re.I):
        return us_scotus.by_docket(a, found[1])
    if re.search(r"\bF\. ?(?:2d|3d|4th|Supp|App)|\bF\. ?R\. ?D|\bWL\b|\bLEXIS\b", asked):
        die(f"{a.id!r} is a page of a private reporter, and no official source finds a case by it. Use the court and the docket number, such as \"ca7 20-1411\"", EXIT_USAGE, tool=TOOL)
    die(
        f"{a.id!r} is not a number this command knows: use a citation such as \"576 U.S. 644\", a docket number of the Supreme Court such as 22-451, the court and the docket number of a lower court such as \"ca7 20-1411\" or "
        "\"N.D. Cal. 5:22-cv-08861\", or the address on supremecourt.gov or govinfo.gov", EXIT_USAGE, tool=TOOL,
    )


def add_parser(top: Any) -> None:
    us = top.add_parser("us-courts", help="US Supreme Court (since 1791) and lower federal courts, by citation, docket number or words").add_subparsers(dest="cmd", required=True)
    p = us.add_parser("search", help="Find decisions by words: Supreme Court without a key, lower federal courts with a free one (GOVINFO_API_KEY)")
    p.add_argument("query", help="Words of the name or of the opinion")
    p.add_argument("--court", default="scotus", help='scotus (default), all lower courts ("all"), or one: ca9, cand, "9th Cir.", "N.D. Cal."')
    p.add_argument("--from", dest="since", metavar="YYYYMMDD", help="Lower courts: decided on or after this day")
    p.add_argument("--to", dest="until", metavar="YYYYMMDD", help="Lower courts: decided on or before this day")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(fn=cmd_search)
    p = us.add_parser("text", help="Download one decision (official PDF and its text, each opinion under its author)")
    p.add_argument("id", help='"576 U.S. 644" (a page inside the case works too), 22-451 (Supreme Court), "ca7 20-1411", "N.D. Cal. 5:22-cv-08861", or the address on govinfo.gov or supremecourt.gov')
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
