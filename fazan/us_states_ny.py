"""New York: what a section said on a day since 22 September 2014, from the Open Legislation service of the State Senate.

The service takes in the state's database of laws about once a week and keeps each text with the day it was published. That is not the
day the text became law, and no act is named. Four things follow, and each can stop a wrong answer:

  - A change can have been law for some days before it was published. A text is proven for a day only when no other text follows in
    the `LATE` days after it, or when the marks in the texts explain the difference.
  - Words that start or end on a known day stand in the text long before or after it, between "* " and "* NB Effective June 30, 2030".
    `marked` finds them, and only those of the day are shown. A mark that waits for an event leaves the section open.
  - The address of a repealed section still gives its last text, without a word on the repeal. Whether a section stood in a law on
    a day is therefore asked of the table of contents of that day.
  - Before its oldest text nothing is known, and nothing is shown.

The service takes its key only in the address. `cached_get` keeps it out of everything that is saved, printed or logged.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cached_property
import json
import os
import re
from typing import Any, Iterator

from fazan import _law
from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, die
from fazan.pdfium import UNSURE
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_table import State, written

API = "https://legislation.nysenate.gov/api/3/laws"
SITE = "https://www.nysenate.gov/legislation/laws"  # for people: it refuses programs
KEY = "NYSENATE_API_KEY"
GET_KEY = "Free: give a name and an email address at https://legislation.nysenate.gov/ to get a key"
# Of 45 acts of 2020 to 2026 that began when signed, 44 were published 2 to 9 days later and one 53 days later (tried on 29 December 2026).
LATE = 60
MOST = 1000  # rows the service gives at once
_DAY = r"(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4}"
_FROM = re.compile(rf"(?:Effective|Revived) ({_DAY})")
_TO = re.compile(rf"(?:Effective until|Repealed|Expires|Expired) ({_DAY})")
_BETWEEN = re.compile(rf"Effective ({_DAY}) (?:until|and [Rr]epealed) ({_DAY})")
_NEVER = re.compile(rf"Effective and [Rr]epealed ({_DAY})")
_PAUSED = re.compile(rf"Repealed ({_DAY}) and revived on ({_DAY})")
_TIMED = re.compile(r"effect|repeal|expir|reviv|terminat|until|conting|sunset|suspend", re.I)
_NB = re.compile(r"\s*(\*+) ?NB\b\s*(.*)")
_STAR = re.compile(r"(?<!\S)(\*+) (?=\S)")


def key() -> str:
    """The person's own key; ends the run when there is none."""
    value = os.environ.get(KEY, "").strip()
    if not value:
        die(f"nothing was looked up: the laws of New York need a key of your own in the environment variable {KEY}. {GET_KEY}", EXIT_CREDS, tool=TOOL)
    if not (value.isascii() and value.isprintable()):
        die(f"{KEY} holds characters that no key has: copy it again", EXIT_CREDS, tool=TOOL)
    return value


def _bad(body: bytes, headers: Any = None) -> str | None:
    try:
        said = json.loads(body)
    except ValueError:
        return "no readable answer"
    return None if isinstance(said, dict) and said.get("success") is True and isinstance(said.get("result"), dict) else "an answer without a result"


def ask(state: State, path: str, **how: Any) -> tuple[Page, dict[str, Any] | None]:
    """(the page, its result); None when the service says that it does not have the document (404 with number 21 or 22)."""
    page = fetch(state, f"{API}{path}", check=_bad, secret={"key": key()}, **how)
    if page.status == 401:
        die(f"Open Legislation did not accept the key in {KEY} (HTTP 401). {GET_KEY}", EXIT_CREDS, tool=TOOL)
    if page.status == 404:
        try:
            if json.loads(page.body).get("errorCode") in (21, 22):
                return page, None
        except (ValueError, AttributeError):
            pass
    if page.status != 200 or _bad(page.body):
        die(f"Open Legislation of the New York Senate gave HTTP {page.status} and no usable answer for {page.url}. This does not say whether the section exists; try again later", EXIT_UPSTREAM, tool=TOOL)
    return page, json.loads(page.body)["result"]


def _day(iso: str) -> str:
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%Y%m%d")


def _after(day: str, days: int) -> str:
    return (datetime.strptime(day, "%Y%m%d") + timedelta(days=days)).strftime("%Y%m%d")


# ---------------- the marks in a text ----------------


@dataclass(frozen=True)
class Block:
    """Lines between "* " and "* NB ...", with what the marks say of them."""

    first: tuple[int, int]  # line and place in it
    last: int  # the line of the first mark
    notes: tuple[str, ...]
    level: int

    def holds(self, day: str) -> bool | None:
        """Whether its words were law on a day, as the marks tell. None: they do not tell it."""
        told = [holds(n, day) for n in self.notes]
        return False if False in told and None not in told else None if None in told else True


def holds(mark: str, day: str) -> bool | None:
    """What one mark says of a day. True also for a mark that speaks of no time."""
    mark = mark.rstrip(".")
    forms = {form: [us_dates(d)[0] for d in m.groups()] for form in (_FROM, _TO, _BETWEEN, _NEVER, _PAUSED) if (m := form.fullmatch(mark))}
    if days := forms.get(_FROM):
        return day >= days[0]
    if days := forms.get(_TO):
        if day < days[0]:
            return True
        # Such an end is often put off by an act that is published late: only a mark that calls it past, or names what follows, is believed.
        return False if mark.startswith(("Expired", "Effective until")) else None
    if days := forms.get(_BETWEEN):
        if days[1] < days[0]:  # it happens, and only one of the days can be right
            return None
        return False if day < days[0] else True if day < days[1] else None if "epealed" in mark else False
    if _NEVER in forms:
        return False
    if days := forms.get(_PAUSED):
        return None if days[1] < days[0] else day < days[0] or day >= days[1]
    return None if _TIMED.search(mark) else True


@dataclass(frozen=True)
class Marked:
    """A text with its marks. `doubt` says why they cannot be read, "" when they can."""

    lines: tuple[str, ...]
    blocks: tuple[Block, ...]
    marks: frozenset[int]  # lines that hold marks
    doubt: str

    def turns(self) -> list[str]:
        """The days that its marks name, on which its words can change."""
        return sorted({d for b in self.blocks for n in b.notes for d in us_dates(n)})


def marked(text: str) -> Marked:
    """The blocks of a text. A block inside another has one star more, and its marks too."""
    lines = text.replace("\\n", "\n").replace("\r", "").split("\n")
    opens: dict[int, list[tuple[int, int]]] = {}
    blocks: list[Block] = []
    marks: set[int] = set()
    doubt = ""
    n = 0
    while n < len(lines):
        if not (nb := _NB.match(lines[n])):
            for star in _STAR.finditer(lines[n]):
                opens.setdefault(len(star[1]), []).append((n, star.start()))
            n += 1
            continue
        first, level, notes = n, len(nb[1]), []
        while n < len(lines) and (nb := _NB.match(lines[n])) and len(nb[1]) == level:
            words = nb[2]
            marks.add(n)
            n += 1
            while n < len(lines) and re.match(r"[^\s*§]", lines[n]):  # a long mark goes on, and a paragraph would begin with a space
                words += " " + lines[n]
                marks.add(n)
                n += 1
            notes.append(flat(words))
        timed = any(holds(x, "00010101") is not True or holds(x, "99991231") is not True for x in notes)
        begun = opens.pop(level, [])
        if not begun and not timed and sum(map(len, opens.values())) == 1:  # "* 3. ..." and "** NB There are 2 sb 3's": a slip that changes nothing
            begun = opens.pop(next(iter(k for k, v in opens.items() if v)))
        if len(begun) == 1:
            blocks.append(Block(begun[0], first, tuple(notes), level))
        elif timed:
            doubt = doubt or f"it does not show which words the mark {notes[0]!r} is about"
    left = [lines[n][at:] for begun in opens.values() for n, at in begun]
    if odd := next((x for x in left if re.match(r"\*+ (?:§|\(\w+\) |\d+(?:-\w+)?\. |\w\. )", x)), ""):  # a passage set apart, and no mark that says why
        doubt = doubt or f"it sets the words {flat(odd)[:60]!r} apart without saying why"
    if any(a.first < b.first and b.first[0] < a.last < b.last for a in blocks for b in blocks):
        doubt = doubt or "its marks lie across each other"
    return Marked(tuple(lines), tuple(blocks), frozenset(marks), doubt)


@dataclass(frozen=True)
class Shown:
    """What of a text was law on a day, as its marks tell."""

    lines: tuple[str, ...]
    notes: tuple[str, ...]
    doubt: str = ""
    waits: str = ""  # without lines: the first day of the words, when they are still to come

    @property
    def plain(self) -> str:
        return flat(" ".join(self.lines)).replace(UNSURE, "-")


def on(text: Marked, day: str) -> Shown:
    if text.doubt:
        return Shown((), (), text.doubt)
    out = [b for b in text.blocks if b.holds(day) is False]
    inside = lambda b: any(o is not b and o.first <= b.first and b.last <= o.last for o in out)  # noqa: E731
    if open_ := next((b for b in text.blocks if b.holds(day) is None and not inside(b)), None):
        why = next(n for n in open_.notes if holds(n, day) is None)
        return Shown((), (), f"a mark in it says {why!r}, and whether that had happened the source does not say")
    drop = {(n, 0) for n in text.marks}
    kept: list[str] = []
    for n, line in enumerate(text.lines):
        if (n, 0) in drop:
            kept.append("  ")  # what follows is a new paragraph
            continue
        for b in out:
            if b.first[0] == n:
                line = line[: b.first[1]]
            elif b.first[0] < n < b.last:
                line = ""
        kept.append(line)
    held = [b for b in text.blocks if b not in out and not inside(b)]
    for b in sorted(held, key=lambda b: b.first, reverse=True):  # its star is no part of the law
        n, at = b.first
        kept[n] = kept[n][:at] + re.sub(r"^\*+ ", "", kept[n][at:])
    notes = [f"NB {n}" for b in held for n in b.notes]
    for b in out:
        if not inside(b):
            begins = flat(text.lines[b.first[0]][b.first[1] :].lstrip("* "))[:60]
            notes.append(f"left out for {_law._iso_date(day)}: the words that begin {begins!r}, marked {'; '.join('NB ' + n for n in b.notes)}")
    lines = paragraphs(kept)
    coming = [us_dates(n)[0] for b in out for n in b.notes if (_FROM.fullmatch(n) or _BETWEEN.fullmatch(n)) and us_dates(n)[0] > day]
    return Shown(tuple(lines), tuple(dict.fromkeys(notes)), waits=min(coming, default="") if not lines else "")


def paragraphs(lines: list[str]) -> list[str]:
    """The lines of the database, about 72 letters long, put together again. A new paragraph begins with a space."""
    out: list[str] = []
    for line in lines:
        words = flat(line)
        if not words or line[0].isspace() or not out or not out[-1]:
            out.append(words)
        elif re.search(r"[^\W\d_]-$", out[-1]) and re.match(r"[^\W\d_]", words):
            out[-1] = out[-1][:-1] + UNSURE + words  # "re-" and "straint", but also "first-" and "time"
        else:
            out[-1] += ("" if out[-1].endswith("-") else " ") + words
    return [x for x in out if x]


# ---------------- a section ----------------


@dataclass(frozen=True)
class Published(Change):
    """A change of which the source gives only the day of publication."""

    @property
    def when(self) -> str:
        return f"published on {_law._iso_date(self.made)}"


@dataclass(frozen=True)
class Text:
    published: str  # the day of the text shown
    all: tuple[str, ...]  # the days of all texts of the section
    parents: tuple[str, ...]
    title: str
    text: Marked
    page: Page


def _under(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield node
    for child in node["documents"]["items"]:
        yield from _under(child)


class Section(Reader):
    @property
    def link(self) -> str:
        return f"{SITE}/{self.act}/{self.section}"

    # -- what the service has

    def _contents(self, day: str) -> dict[str, dict[str, Any]]:
        """The sections with this number that stood in the law on a day, by their number: 1111-B, and 1111-B*2 for a second one."""
        held = self.__dict__.setdefault("_trees", {})
        if day not in held:
            page, found = ask(self.state, f"/{self.act}?date={_law._iso_date(day)}")
            try:
                rows = [d for d in _under(found["documents"]) if d["docType"] == "SECTION"] if found else []
                if found and (found["info"]["lawId"] != self.act or _day(found["lawVersion"]["activeDate"]) > day or not rows):
                    raise ValueError
                self.__dict__.setdefault("_pages", {})[day] = page
                held[day] = {d["locationId"]: d for d in rows if d["locationId"].partition("*")[0].upper() == self.section and not d["repealed"]}
            except (KeyError, TypeError, ValueError, AttributeError):
                self.broken(page, "a table of contents in a new form")
        return held[day]

    def _text(self, number: str, day: str) -> Text | None:
        """The newest text published up to a day. It says nothing on whether the section was still there."""
        held = self.__dict__.setdefault("_texts", {})
        if (number, day) not in held:
            page, d = ask(self.state, f"/{self.act}/{number}?date={_law._iso_date(day)}")
            try:
                if d is not None:
                    if (d["lawId"], d["locationId"].upper()) != (self.act, number.upper()) or not d["text"].strip():
                        raise ValueError
                    held[number, day] = Text(_day(d["activeDate"]), tuple(sorted(map(_day, d["publishedDates"]))), tuple(d.get("parentLocationIds") or ()), flat(d["title"] or "").rstrip("."), marked(d["text"]), page)
                    if held[number, day].published != max((p for p in held[number, day].all if p <= day), default=""):
                        raise ValueError
                else:
                    held[number, day] = None
            except (KeyError, TypeError, ValueError, AttributeError):
                self.broken(page, "a text in a new form, or of another day or section")
        return held[number, day]

    @cached_property
    def _repeals(self) -> dict[str, list[str]]:
        """The days on which the source published that a part of this law was gone, by its number."""
        out: dict[str, list[str]] = {}
        at = 1
        while True:
            page, found = ask(self.state, f"/repealed?limit={MOST}&offset={at}")
            try:
                rows, total = found["items"], json.loads(page.body)["total"]  # type: ignore[index]
                for r in rows:
                    if r["lawId"] == self.act:
                        out.setdefault(r["locationId"], []).append(_day(r["repealedDate"]))
            except (KeyError, TypeError, ValueError):
                self.broken(page, "a list of repeals in a new form")
            at += len(rows)
            if at > total:
                return out
            if not rows:
                self.broken(page, "a list of repeals that ends too early")

    # -- a day

    def _wording(self, number: str, node: dict[str, Any], day: str, part: str) -> Wording:
        text = self._text(number, day)
        if text is None or _day(node["activeDate"]) != text.published:
            die(f"Open Legislation gives two answers on which text of {self.cite} was its newest on {_law._iso_date(day)}. Look at {self.link}", EXIT_UPSTREAM, tool=TOOL)
        since = [p for p in text.all if self.state.first < p <= day]
        more: dict[str, Any] = {
            "title": text.title, "page": text.page, "part": part,
            "changes": tuple(Published("an act that the source does not name", f"ny-{self.act}-{number}-{p}", p, "", self.link) for p in since),
        }
        shown = on(text.text, day)
        date = _law._iso_date(day)
        if shown.doubt:
            return unknown(f"the text of {self.cite} published on {_law._iso_date(text.published)} is not clear for {date}: {shown.doubt}. Look at {self.link}", **more)
        if why := self._overtaken(number, text, shown, day):
            return unknown(why, **more)
        self._used.add(text.published)
        if not shown.lines:
            if shown.waits:
                return absent("not_yet_in_force", f"the source marks the words as effective {shown.waits}", notes=shown.notes, **more)
            return absent("not_in_force", "the source marks the words as over", notes=shown.notes, **more)
        told = f"This text was published on {_law._iso_date(text.published)}. That is not the day on which it took effect"
        return Wording("in_force", (f"text of the act on {day}",), lines=shown.lines, notes=(told, *shown.notes), **more)

    def _overtaken(self, number: str, text: Text, shown: Shown, day: str) -> str:
        """Why a change published soon after a day can already have been law on it, "" when none can."""
        date, today = _law._iso_date(day), _law._today8()
        until = min(_after(day, LATE), today)
        turns = [(d, on(text.text, d)) for d in text.text.turns() if day < d <= until]  # changes that the text itself told in advance
        late = "The act can have been law before the source had it, so the words of this day are not proven"
        if until > day and number not in self._contents(until):
            # An end that was told in advance explains it only when the section still stood on the day before.
            end = min([d for d, t in turns if not t.lines and not t.doubt] + self._ends(text.text, day, until), default="")
            gone = not end or number not in self._contents(max(day, _after(end, -1)))
        else:
            gone = False
        if gone:
            return f"{self.cite} was still in the source on {date}, but not on {_law._iso_date(until)}. {late}. Look for the act at {self.link}"
        for p in (p for p in text.all if day < p <= until):
            later = self._text(number, p)
            then = on(later.text, day) if later else Shown((), (), "missing")
            if then.doubt or then.plain != shown.plain and then.plain not in [t.plain for d, t in turns if d <= p and not t.doubt]:
                return f"the source had these words of {self.cite} on {date}, but published others on {_law._iso_date(p)}, {(datetime.strptime(p, '%Y%m%d') - datetime.strptime(day, '%Y%m%d')).days} days later. {late}. Look for the act at {self.link}"
        return ""

    @staticmethod
    def _ends(text: Marked, day: str, until: str) -> list[str]:
        """The days between two days that a mark on the whole text gives as its end."""
        blank = lambda lines: not any(line.strip() for line in lines)  # noqa: E731
        whole = [b for b in text.blocks if blank([*text.lines[: b.first[0]], text.lines[b.first[0]][: b.first[1]]]) and blank(line for n, line in enumerate(text.lines) if n > b.last and n not in text.marks)]
        ends = [us_dates(m[m.re.groups])[0] for b in whole for n in b.notes if (m := _TO.fullmatch(n) or _BETWEEN.fullmatch(n))]
        return [d for d in ends if day < d <= until]

    def _none(self, day: str) -> Wording:
        """The section did not stand in the law on this day: gone, or not there yet."""
        date, newest = _law._iso_date(day), self._newest
        if newest is None:  # known only from the contents of another day
            return unknown(f"the source has no {self.cite} for {date}, and does not say why. Look at {self.link}")
        before, later = [p for p in newest.all if p <= day], [p for p in newest.all if p > day]
        if not before:
            return unknown(
                f"the oldest text of {self.cite} in the source was published on {_law._iso_date(later[0])}, after {date}. Nothing older is shown in its place. "
                f"Whether the rule was law on this day, also under another number, is not proven. Look at {self.link}")
        gone = max((r for where in (self.section, *newest.parents) for r in self._repeals.get(where, []) if before[-1] <= r <= day), default="")
        if not gone:
            return unknown(f"{self.cite} was no longer in the source on {date}, and it does not say since when or why. Its last text was published on {_law._iso_date(before[-1])}. Look at {self.link}")
        if later and later[0] <= _after(day, LATE):
            return unknown(f"{self.cite} was not in the source on {date}, but came back on {_law._iso_date(later[0])}. An act can have kept it in force. Look for it at {self.link}")
        return absent("not_in_force", f"gone from the source since {gone}", page=self._pages[day], open=(
            f"{self.label}: the source published on {_law._iso_date(gone)} that it was gone. That is not the day of the repeal, and the source does not say whether the rule stands under another number now. Look at {self.link}",
        ))

    @cached_property
    def _newest(self) -> Text | None:
        return self._text(self.section, _law._today8())

    def _on(self, day: str) -> list[Wording]:
        if day < self.state.first:
            return [unknown(f"the source keeps texts since {_law._iso_date(self.state.first)}, and {_law._iso_date(day)} is before it. No later text is shown in its place. Look for the older law in a library, or in the acts of the Legislature")]
        found = [self._wording(number, node, day, f"-no-{n}" if n > 1 else "") for n, (number, node) in enumerate(sorted(self._contents(day).items()), 1)]
        return [w for w in found if w.state in ("in_force", "unknown")] or found[:1] or [self._none(day)]

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        self._used: set[str] = set()
        key()
        if self._newest is None and not any(self._contents(d) for d in {*days, _law._today8()} if d >= self.state.first):
            self.missing()
        out = {day: self._on(day) for day in sorted(days)}
        if self._used:
            dates = [_law._iso_date(d) for d in sorted(self._used)]
            told = (
                f"{self.label}: the source says when it published a text, not when the text became law. The texts used here were published on {', '.join(dates)}: do not give {'that day' if len(dates) == 1 else 'these days'} as the start of a rule. "
                f"{f'{_law._iso_date(self.state.first)} is only the day on which the collection begins. ' if self.state.first in self._used else ''}For the day a change took effect, read the act, which the source does not name"
            )
            out = {day: [Wording(**{**w.__dict__, "open": (*w.open, told)}) if w.state == "in_force" else w for w in ws] for day, ws in out.items()}
        return out

    def act_text(self, change: Change) -> str | None:
        return None  # the source does not name the act

    def stale(self, day: str) -> str:
        if _after(day, LATE) <= _law._today8():
            return ""
        return f"the source is brought up to date about once a week, and an act of the last weeks before {_law._iso_date(_law._today8())} can be missing. Look for new acts at https://www.nysenate.gov/legislation"

    # -- search

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """Sections with all the words, those with the words in their title first; in one law when its code or name comes first."""
        act, words = "", query
        for code, names in state.codes.items():
            if m := re.match(rf"(?:{code}|(?i:{'|'.join(re.escape(n) for n in sorted(names, key=len, reverse=True))}))\s+(?=\w)", query):
                if len(m[0]) > len(query) - len(words):
                    act, words = code, query[m.end() :]
        asked = [f'"{w.lower()}"' for w in re.findall(r"[^\W_]+(?:[-'][^\W_]+)*", words)]
        rows: dict[str, dict[str, str]] = {}
        for term in (f"title:({' AND '.join(asked)})", " AND ".join(asked)):
            page, found = ask(state, f"{f'/{act}' if act else ''}/search", params={"term": term, "limit": 100})
            try:
                for d in (r["result"] for r in found["items"]):  # type: ignore[index]
                    number = d["locationId"].partition("*")[0]
                    if d["docType"] != "SECTION" or d["lawId"] not in state.codes or not re.fullmatch(state.section, number):
                        continue
                    place = f"{d['lawId']}/{written(state, number)}"
                    rows.setdefault(place, {"id": f"{state.code}/{place}", "title": f"New York {state.codes[d['lawId']][0]} § {number}. {flat(d['title'] or '')}", "citation_url": f"{SITE}/{place}"})
            except (KeyError, TypeError, AttributeError):
                die(f"the search of Open Legislation gave no usable answer for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        if not rows:
            die(f"no section of the laws of New York that the source holds today has all the words {query!r}. Try fewer or other words", EXIT_NOT_FOUND, tool=TOOL)
        return list(rows.values())
