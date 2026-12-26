"""What states share whose site has only today's text, with the acts that changed a section: Virginia, Louisiana, South Carolina, Delaware, Kansas, South Dakota, Oklahoma, Maine, Vermont.
West Virginia proves its words in another way, from the bills themselves, and takes only the constants from here.

Today's words are proven for a day when every act that changed them had started by then. So each act needs a day of its start: from
the history, from the act itself, or from a page of the state on the act. An act without one is after the day when it was made after
it. When it is up to three years older than the day nobody can say, since an act may name a late start, and the words are not proven.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import re
from typing import Any

from fazan import _law
from fazan.us_states import Change, Page, Reader, Wording, absent, flat, unknown

OLD = 30000  # three years, for YYYYMMDD
MAX_NAMED = 4
KEPT_S = 30 * 86400  # an act that was passed does not change


@dataclass(frozen=True)
class Text:
    """The section as the site shows it."""

    title: str
    lines: tuple[str, ...]
    notes: tuple[str, ...]
    page: Page
    gone: bool = False  # the site says that it is repealed, expired or moved
    current: bool = False  # the site shows what is in force on the day of the question and marks what is still to come


def earliest(c: Change) -> str:
    """The first day on which an act can have started."""
    return c.starts or (c.made if len(c.made) == 8 else f"{c.made}0101")


def undated(changes: list[Change], day: str, sure: dict[str, str] = {}) -> list[Change]:
    """The acts whose start has to be known to prove a day, the newest first. sure: act -> a day by which it had started for certain."""
    return [c for c in reversed(changes) if not c.starts and earliest(c) <= day < sure.get(c.key, "99999999") and int(c.about) + OLD > int(day)]


def to_date(changes: list[Change], day: str) -> list[Change]:
    """The acts to read for their start: those that a day needs, or else the last change before it, to say since when its words hold."""
    last = max((c for c in changes if earliest(c) <= day), key=lambda c: c.about, default=None)
    return undated(changes, day) or ([last] if last and not last.starts else [])


def to_read(changes: list[Change], days: list[str], most: int) -> list[Change]:
    """Of acts whose `made` is the first year of two: those that can have started in the three years before a day, or the last before it."""
    out: dict[str, Change] = {}
    for day in days:
        before = [c for c in reversed(changes) if f"{c.made}0101" <= day]
        young = [c for c in before if int(f"{int(c.made) + 1}1231") + OLD > int(day)]
        out |= {c.key: c for c in young or before[:1]}
    return sorted(out.values(), key=lambda c: -int(c.made))[:most]


def in_second_year(c: Change, day: str) -> Change:
    """Such an act that was not read: of the second year, unless it is so old that the year does not matter."""
    return c if int(f"{int(c.made) + 1}1231") + OLD <= int(day) or f"{c.made}0101" > day else replace(c, made=str(int(c.made) + 1))


def dated(changes: list[Change], starts: dict[str, str]) -> list[Change]:
    return [replace(c, starts=starts[c.key]) if starts.get(c.key) else c for c in changes]


def _named(changes: list[Change]) -> str:
    told = "; ".join(c.name + (f" (in effect from {_law._iso_date(c.starts)})" if c.starts else "") + (f": {c.page}" if c.page else "") for c in changes[:MAX_NAMED])
    return told + (f"; and {len(changes) - MAX_NAMED} more" if len(changes) > MAX_NAMED else "")


def prove(law: Reader, day: str, text: Text, changes: list[Change], *, begins: bool = False, missing: tuple[str, ...] = (), sure: dict[str, str] = {}, told: tuple[str, ...] = ()) -> Wording:
    """The section on a day. `changes` are all acts that changed it, the oldest first.

    begins: the first of them brought the section in. missing: the keys of acts that the text of the site does not have yet."""
    about = f"{law.label}, {_law._iso_date(day)}"
    more: dict[str, Any] = {"title": text.title, "notes": text.notes, "changes": tuple(changes), "page": text.page}
    if not changes:
        if text.current and day == _law._today8() and not text.gone:
            return Wording("in_force", (f"text of the act since {day}",), lines=text.lines, open=told, **more)
        return unknown(f"{about}: the site shows only today's words, and no act from which to see since when they hold. Look at {law.link}", **more)
    if begins and day < earliest(changes[0]):
        return absent("not_yet_in_force", f"the history of the section begins with {changes[0].name}, {changes[0].when}", **more)
    now = text.current and day == _law._today8()
    after = [c for c in changes if earliest(c) > day and c.key not in missing]
    if after:
        why = "the site has only one text, and the section was changed after that day" if not all(earliest(c) > _law._today8() for c in after) else "a change was made and starts later, and the site can already show it"
        return unknown(f"{about}: {why}. {_named(after)}. The words before a change can stand in the act that made it", **more)
    if lacking := [c for c in changes if c.key in missing and earliest(c) <= day]:
        return unknown(f"{about}: the text of the site does not have a change yet: {_named(lacking)}", **more)
    unsure = [] if now else [c for c in undated(changes, day, sure) if c.key not in missing]
    if unsure:
        return unknown(f"{about}: these acts changed the section and the day on which they took effect is not known here, so the words of this day are not proven. {_named(unsure)}", **more)
    held = [c for c in changes if c.key not in missing]
    known = [c.starts for c in held if c.starts]
    since = max(known, default="")
    newest = max(held, key=lambda c: c.about)
    if text.gone:
        return absent("not_in_force", f"repealed, expired or moved{f' from {since}' if since else ''}", **more)
    if not newest.starts:
        since = ""
        if not now and newest.key not in sure:
            told = (*told, f"the start of {newest.name}, the last change, is not known. It is more than three years older than {_law._iso_date(day)}: see whether it had started")
    return Wording("in_force", (f"in force since {since}" if since else f"text of the act since {day}",), lines=text.lines, open=told, **more)


def fits(words: list[str], name: str) -> int:
    """How many of the words asked for stand in a name, by their first letters."""
    held = {w[:6] for w in re.findall(r"[a-z]{3,}", name.lower())}
    return len({w.lower()[:6] for w in words if len(w) > 2 and w.lower() not in ("and", "the", "for")} & held)


def lines_of(markup: str) -> list[str]:
    """All words of a piece of a page, a line for each paragraph, line break or row of a table. Nothing is left out: a page can hold
    its words in paragraphs, in bare divisions or between line breaks."""
    markup = re.sub(r"(?is)<head\b.*?</head>|<!--.*?-->", "", re.sub(r"\s+", " ", markup))
    # A paragraph in a cell of a table does not end the row.
    markup = re.sub(r"(?is)<t([dh])\b[^>]*>.*?</t\1>", lambda m: re.sub(r"(?i)<(?:br|/?p|/?div)\b[^>]*>", " ", m[0]) + " | ", markup)
    markup = re.sub(r"(?i)<img\b[^>]*>", "\n[IMAGE: see the page]\n", markup)
    markup = re.sub(r"(?i)<(?:br|/?p|/?div|/tr|/?li|/?table|/h\d)\b", r"\n\g<0>", markup)
    root = _law._html_doc(f"<div>{markup}</div>".encode(), {})
    return [line for x in (root.text_content().split("\n") if root is not None else ()) if (line := flat(x).strip("| "))]


def within(number: str, first: str, last: str) -> bool:
    """Whether a section stands in a range that a site shows under its first number, as 44-121 in 44-120 to 44-123."""
    def parts(n: str) -> list[tuple[int, str]]:
        return [(int(d or 0), w) for d, w in re.findall(r"(\d+)|([a-z]+)", n.lower())]

    (chapter, _, low), (mine, _, asked), (other, _, high) = (n.lower().rpartition("-") for n in (first, number, last))
    return chapter == mine == other and parts(low) <= parts(asked) <= parts(high)
