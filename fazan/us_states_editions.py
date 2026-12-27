"""What the states with an edition a year share: which words a day has when an edition proves only the day it stands for.

A day lies between two editions. When the earlier one says what the later one has, its words are those of the day. When they differ,
each act that only the later history names must have started on one side of the day; else the words of the day are not proven. An
edition can print a text that starts or ends later: such a text holds only on its days.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
import re
from typing import Callable

from fazan import _law
from fazan._http import EXIT_UPSTREAM, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, flat, unknown

MAX_DATED = 5  # acts whose start is looked up for one day


@dataclass(frozen=True)
class Text:
    """One text of a section in an edition."""

    title: str
    lines: tuple[str, ...]
    notes: tuple[str, ...] = ()
    since: str = ""  # the days for which the edition prints it, "" when it does not say them
    until: str = ""
    gone: str = ""  # why there are no words: repealed, expired

    def holds(self, day: str) -> bool:
        return self.since <= day and not "" < self.until <= day


@dataclass(frozen=True)
class Edition:
    year: int
    texts: tuple[Text, ...]
    acts: dict[str, tuple[str, ...]]  # the key of an act -> its sections, from the history
    page: Page

    def on(self, day: str) -> list[Text]:
        return [t for t in self.texts if t.holds(day)]

    def plain(self, day: str) -> list[str]:
        return [Wording("not_in_force" if t.gone else "in_force", (), lines=t.lines).plain for t in self.on(day)]


@dataclass(frozen=True)
class Start:
    """When an act began to hold for the section: on one of the days from `early` to `late`, "" when the source leaves it open."""

    early: str
    late: str
    told: str = ""  # why it is open, or how the day was counted


def layout(body: bytes) -> str:
    """A PDF with its indents, "" when it cannot be read."""
    text, problem = _law.pdftotext("-", "-layout", body=body)
    if problem == _law.NO_PDFTOTEXT:
        die(f"this source prints its laws as PDFs whose indents count, and only pdftotext gives them. {problem}", EXIT_UPSTREAM, tool=_law.TOOL)
    return "" if problem else _law.join_soft_hyphens(text.replace("\f", "\n"))


def paragraphs(lines: list[str], begins: Callable[[str, str, str], bool]) -> list[str]:
    """Lines of a PDF joined to paragraphs. `begins` gets the line before, the line and the next one."""
    out: list[str] = []
    lines = [x for x in lines if x.strip()]
    for n, line in enumerate(lines):
        words = flat(line)
        if not out or begins(lines[n - 1], line, lines[n + 1] if n + 1 < len(lines) else ""):
            out.append(words)
        else:
            out[-1] += words if re.search(r"\w-$", out[-1]) else f" {words}"
    return out


def indent(line: str) -> int:
    return len(line) - len(line.lstrip())


class Yearly(Reader):
    """A state fills in what stands below, and `search`, `link` and `act_text`."""

    stands = "0101"  # the day of its year for which an edition gives the law

    @cached_property
    def newest(self) -> int:
        """The last edition that is out."""
        raise NotImplementedError

    def edition(self, year: int) -> Edition | None:
        """The section in an edition that is out. None: that edition does not have it."""
        raise NotImplementedError

    def change(self, key: str) -> Change:
        """An act of the history, without the day of its start."""
        raise NotImplementedError

    def start(self, key: str, e: Edition) -> Start:
        """When an act that the edition is the first to name began to hold."""
        raise NotImplementedError

    def after_newest(self, e: Edition | None, day: str) -> str:
        """Why the words of the newest edition are not shown for a later day, "" when they are, with the open point of `stale`."""
        if day == _law._today8():
            return ""
        return f"{self.label}, {_law._iso_date(day)}: the edition after that of {self.newest} is not out, so nothing here shows whether an act changed the section by then. Look at {self.link}"

    # -- what follows from it

    def _stands(self, year: int) -> str:
        return f"{year}{self.stands}"

    def _held(self, year: int) -> Edition | None:
        held = self.__dict__.setdefault("_editions", {})
        if year not in held:
            held[year] = self.edition(year)
        return held[year]

    def _started(self, key: str, e: Edition) -> Start:
        held = self.__dict__.setdefault("_starts", {})
        if key not in held:
            held[key] = self.start(key, e)
        return held[key]

    def _changes(self, *editions: Edition | None) -> tuple[Change, ...]:
        out = {}
        for key in (k for e in editions if e for k in e.acts):
            c, s = self.change(key), self.__dict__.get("_starts", {}).get(key)
            out[key] = Change(c.name, c.key, c.made, s.early if s and s.early == s.late else "", c.page, c.text)
        return tuple(out.values())

    def _shown(self, e: Edition, day: str, since: str = "", told: tuple[str, ...] = (), changes: tuple[Change, ...] = ()) -> list[Wording]:
        """The words of an edition for a day on which they are proven."""
        more = {"changes": changes or self._changes(e), "page": e.page}
        texts = e.on(day)
        if not texts:
            first = min(t.since for t in e.texts)
            return [absent("not_yet_in_force", f"it starts on {first}", **more) if day < first else absent("not_in_force", f"over from {max(t.until for t in e.texts)} by the edition of {e.year}", **more)]
        out = []
        for n, t in enumerate(texts, 1):
            part = f"-no-{n}" if n > 1 else ""
            if t.gone:
                out.append(absent("not_in_force", t.gone, title=t.title, notes=t.notes, part=part, **more))
                continue
            late = tuple(f"a note of the {e.year} edition says when a change of {self.label} starts: {x[:400]!r}. Read it" for x in t.notes if not x.startswith("History") and re.search(r"\bamendment\b.*\beffective\b|\btakes? effect\b", x, re.I))
            mark = f"in force since {t.since or since}" if t.since or since else f"text of the act since {self._stands(e.year)}"
            out.append(Wording("in_force", (mark,), t.title, t.lines, t.notes, open=(*late, *told), part=part, **more))
        return out

    def _same(self, a: Edition | None, b: Edition | None, day: str) -> bool:
        """The later edition has what the earlier one says for its day, or marks the days of the words that the earlier one has."""
        if not a or not b:
            return False
        at = self._stands(b.year)
        dated = any(t.since or t.until for t in b.on(day))
        return a.plain(at) == b.plain(at) or dated and a.plain(day) == b.plain(day)

    def _on(self, day: str) -> list[Wording] | None:
        """The section on a day. None: neither edition around it has the section."""
        year = int(day[:4]) - (day[4:] < self.stands)
        about = f"{self.label}, {_law._iso_date(day)}"
        if day < self.state.first:
            return [unknown(f"{about}: the editions read here prove nothing before {_law._iso_date(self.state.first)}. Look for the older statutes in a library")]
        year = min(year, self.newest)
        a = self._held(year)
        if year == self.newest:
            if day != self._stands(year) and (why := self.after_newest(a, day)):
                return [unknown(why, changes=self._changes(a))]
            return self._shown(a, day) if a else None
        b = self._held(year + 1)
        if a is None and b is None:
            return None
        if self._same(a, b, day):
            return self._shown(a, day, changes=self._changes(a, b))
        if b and b.on(day) and all(t.since for t in b.on(day)):
            return self._shown(b, day, changes=self._changes(a, b))  # it gives the first day of these words itself
        apart = f"{about}: the editions of {year} and {year + 1} do not have the same words, and each proves only {'1 January' if self.stands == '0101' else '1 July'} of its year"
        look = f"Look at {self.link}"
        if b is None:
            return [unknown(f"{about}: the edition of {year} has it and that of {year + 1} does not, and neither tells the act that took it out or its day. {look}", changes=self._changes(a))]
        # Of a section that only the later edition has, the old acts are those of a number it had before.
        new = [k for k in b.acts if (k not in a.acts if a else int(self.change(k).made[:4]) >= year - 2)]
        if not new or len(new) > MAX_DATED:
            return [unknown(f"{apart}, and " + (f"{len(new)} acts changed them" if new else "the history names no act that did it") + f". {look}", changes=self._changes(a, b))]
        starts = {k: self._started(k, b) for k in new}
        changes = self._changes(a, b)
        if left := [k for k, s in starts.items() if not s.early]:
            return [unknown(f"{apart}. The day on which the change started is open: {'; '.join(f'{self.change(k).name}: {starts[k].told}' for k in left)}. {look}", changes=changes)]
        # A text that the earlier edition already had for a later day of this time is a change too, by an act that is not new.
        known = [d for t in (a.texts if a else ()) for d in (t.since, t.until) if self._stands(year) < d <= self._stands(year + 1)]
        first, last = min([s.early for s in starts.values()] + known), max([s.late for s in starts.values()] + known)
        told = tuple(dict.fromkeys(f"{self.change(k).name}: {s.told}" for k, s in starts.items() if s.told and s.early == s.late))
        if first <= self._stands(year) or last > self._stands(year + 1):
            return [unknown(f"{apart}. By its acts the change started on {_law._iso_date(first)}{f' to {_law._iso_date(last)}' if last != first else ''}, which does not fit these editions. {look}", changes=changes)]
        if day >= last:
            return self._shown(b, day, last if first == last else "", told, changes)
        if day < first:
            return self._shown(a, day, "", told, changes) if a else [absent("not_yet_in_force", f"the edition of {year} does not have it, and it starts later", title=b.texts[0].title, changes=changes, page=b.page)]
        why = "; ".join([*dict.fromkeys(f"{self.change(k).name}: {s.told or f'from {_law._iso_date(s.early)}'}" for k, s in starts.items()), *(f"a text that the edition of {year} has from {_law._iso_date(d)}" for d in dict.fromkeys(known))])
        return [unknown(f"{apart}. The day lies in the time in which the change started: {why}. {look}", changes=changes)]

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        today = _law._today8()
        found = {d: self._on(d) for d in days}
        there = [d for d, ws in found.items() if ws and d >= self.state.first]
        if not there:
            if today in found or self._on(today) is None:
                self.missing()
            there = [today]
        for d, ws in found.items():
            if ws is None:
                found[d] = [absent("not_in_force", "no longer in the statutes") if any(x < d for x in there) else absent("not_yet_in_force", "the editions around it do not have it")]
        return found  # type: ignore[return-value]

    def stale(self, day: str) -> str:
        if day > self._stands(self.newest):
            return f"the newest edition gives the law of {_law._iso_date(self._stands(self.newest))}: an act since then can already have changed {self.label}. Look at {self.link}"
        return ""

    def unread(self, page: Page, what: str) -> None:
        die(f"the site of {self.state.name} gave {what} for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)


def one_day(words: str) -> str:
    """The day in words such as "effective July 1, 2019", "" when there are none or several."""
    days = set(us_dates(words))
    return days.pop() if len(days) == 1 else ""
