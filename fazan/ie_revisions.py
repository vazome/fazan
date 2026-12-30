"""The earlier revisions of Irish acts, which the Law Reform Commission offers as PDF beside today's text.

Each says up to which day it was updated. Its list can name another day, so only the day printed in the file counts. The pages are
set alike: the words of the act in 10 point, the titles of the sections in the left margin, the notes in 8.5 point behind each section.
A section with a table, a formula or a picture is not read.

A revision proves the words of its own day. For a day before it, it proves them back to the last change that its notes and the Statute Book
name, like today's text. For a day after it, nothing may have changed the section in between: that is looked up in the Statute Book
and in the notes of the next revision and of today's text, which also name the changes that later ones replaced.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field, replace
from functools import lru_cache
import re
from typing import Any

from fazan import _law, ch_zh_pdf, ie, pdfium
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, die, emit, info
from fazan.act import recognise
from fazan.one_text import Change, Law, Provision, Wording, on, save_text

LIST = f"{ie.REVISED}revacts/chron"
HOST = "https://rev-acts.s3.eu-west-1.amazonaws.com/"
COLUMN, RIGHT = 142.0, 530.0  # where the words of the act stand on a page
HEAD, FOOT = 760.0, 45.0
WORDS, MARGIN = 9.5, 8.75  # letters of the act are taller than the first, those of the margin than the second, those of the notes under it
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
TRIES = 3  # revisions read on each side of a day, when the list names another day than the file
_MARK = r"(?:F\d+\[\s?)*"
_SECTION = re.compile(rf"{_MARK}(\d+[A-Z]{{0,4}})\.(?=\s?[—–-]|\s|{_MARK[:-1]}+)")
_ITEM = re.compile(rf"{_MARK}[“‘]?{_MARK}\(\w+\)")
_NOTE = re.compile(r"([FCE]\d+)(?:\s|$)")
_PART = re.compile(r"(?:F\d+\[)*(PART|CHAPTER) [\dA-Z]+\]*", re.I)
_SCHEDULE = re.compile(r"(?:F\d+\[)*(?:\w+ )?SCHEDULE\b")
_DAY = re.compile(r"Updated to (\d{1,2} \w+ \d{4})")
_KINDS = re.compile(r"(?:Annotations|Amendments|Modifications \(not altering text\)|Editorial Notes):?$")


@dataclass
class Section:
    number: str
    title: str = ""
    lines: list[str] = field(default_factory=list)
    notes: list[tuple[str, str]] = field(default_factory=list)
    above: list[tuple[str, str]] = field(default_factory=list)  # those of its part and chapter
    fault: str = ""  # why its words cannot be read from the file


@dataclass(frozen=True)
class Revision:
    day: str  # printed in the file
    url: str
    when: str
    body: bytes
    sections: dict[str, Section]


# ---------------- the file ----------------


class _Reader:
    def __init__(self, pages: list[list[list[Any]]], pictures: set[int], known: str) -> None:
        self.sections: dict[str, Section] = {}
        self.now: Section | None = None
        self.mode = "text"
        self.parts: dict[str, list[tuple[str, str]]] = {}  # the notes of the part and the chapter that the next sections stand in
        self.heading = ""  # the part or chapter whose notes come next
        self.closed = False  # behind the first schedule
        self.waiting = ""  # the first line of a title whose section comes next
        self.last: tuple[int, float, float, float] | None = None  # page, height, left and right end of the line before
        self.joined = pdfium.Hyphens([*("\n".join(self._end(ch_zh_pdf._said(line)) for line in page) for page in pages), known])
        margins = [[line[0].y for line in page if self._margin(line)] for page in pages]
        inside = [(n, line) for n, page in enumerate(pages) for line in page if FOOT < line[0].y < HEAD]
        bare = {n for n, page in enumerate(pages) if not any(line[0].y >= HEAD and re.search(r"\[No\. ?\d+", ch_zh_pdf._said(line)) for line in page)}
        # The contents in front of the act look like sections. The act itself begins under its day with its long title.
        begins = next((n for n, page in enumerate(pages) if {"day", "title"} <= {"day" if _DAY.fullmatch(said) else "title" if re.match(r"An Act\b", said, re.I) else "" for said in map(ch_zh_pdf._said, page)}), len(pages))
        pictures = pictures - {begins}  # the arms of the state
        for (n, line), (_, after) in zip(inside, [*inside[1:], (0, [])]):
            if n < begins:
                continue
            # Behind the act stands a list of instruments, on pages without the usual header.
            self.closed |= n in bare and n > begins
            self._line(n, line, after, margins[n], n in pictures)

    @staticmethod
    def _end(said: str) -> str:
        return re.sub(r"(?<=\w)-$", pdfium.CUT, said)

    @staticmethod
    def _margin(line: list[Any]) -> list[Any]:
        return [c for c in line if c.x0 < COLUMN - 2 and c.x1 < COLUMN + 2] if line[0].x0 < 100 and max(c.tall for c in line[:6]) > MARGIN else []

    def _join(self, before: str, after: str) -> str:
        if not before.endswith(pdfium.CUT):
            return f"{before} {after}".strip()
        first, last = before[:-1], after.split()[0]
        return first + (self.joined.between(first.split()[-1], last) if first else "-") + after

    @staticmethod
    def _middle(words: list[Any]) -> bool:
        return bool(words) and words[0].x0 > 150 and abs((words[0].x0 + words[-1].x1) / 2 - (144 + 525.6) / 2) < 12

    def _line(self, page: int, line: list[Any], after: list[Any], margins: list[float], picture: bool) -> None:
        beside = self._margin(line)
        title = self._end(ch_zh_pdf._said(beside)) if beside else ""
        words = line[len(beside):] if beside else line
        text = self._end(ch_zh_pdf._said(words)) if words else ""
        tall = sorted(c.tall for c in words)[len(words) // 2] if words else 0.0
        head = self._head(words, margins)
        if head and not self.closed:
            self._begin(head)
        follows = after[len(self._margin(after)):] if after else []
        if beside and not head and follows and abs(follows[0].y - line[0].y) < 4 and self._head(follows, margins):
            self.waiting = title  # it is set a little higher than the first line of its section
        elif beside and self.now and not self.closed:
            self.now.title = self._join(self.now.title, title) if self.now.title else title
        if not words:
            return
        y, x0, x1 = words[0].y, words[0].x0, words[-1].x1
        middle = self._middle(words)
        # A note can quote such a heading. The real one has a title in the letters of the act under it.
        heads = middle and _PART.fullmatch(text) and (text.isupper() and tall > WORDS or self._middle(after) and (tall > WORDS or after[0].tall > WORDS))
        self.closed |= middle and text == "ACTS REFERRED TO" and bool(self.sections)
        if tall <= WORDS and not heads:
            self._small(text, x0)
            self.last = None
            return
        if self.mode == "notes" and not head and not heads and self.now and not _SCHEDULE.match(text):
            self.now.fault = self.now.fault or "words of the act stand behind its notes"
        if middle and _SCHEDULE.match(text) and self.sections:  # before the first section it stands in the list of the contents
            self.closed, self.now, self.heading = True, None, ""
        elif heads and (part := _PART.fullmatch(text)):
            self.now, self.heading, self.last, self.mode = None, part[1].upper(), None, "text"
            self.parts = {self.heading: []} | ({"PART": self.parts.get("PART", [])} if self.heading == "CHAPTER" else {})
        elif self.now and not self.closed:
            self._text(page, words, text, y, x0, x1, middle, picture)

    def _head(self, words: list[Any], margins: list[float]) -> str:
        """The number of the section that begins on this line."""
        if not words or words[0].x0 >= 180 or sorted(c.tall for c in words)[len(words) // 2] <= WORDS or not any(abs(y - words[0].y) < 4 for y in margins):
            return ""
        found = _SECTION.match(ch_zh_pdf._said(words))
        return found[1] if found else ""

    def _begin(self, number: str) -> None:
        self.now = Section(number, self.waiting, above=[n for some in self.parts.values() for n in some])
        if number in self.sections:
            self.now.fault = "the file has two sections with this number"
        self.sections[number] = self.now
        self.mode, self.heading, self.last, self.waiting = "text", "", None, ""

    def _small(self, text: str, x0: float) -> None:
        kind = _KINDS.match(text)
        if kind:
            self.mode = "notes"
            return
        notes = self.now.notes if self.now else self.parts.get(self.heading)
        if self.mode != "notes":
            if self.now:
                self.now.fault = self.now.fault or "it has words in small type"
        elif notes is None:
            return
        elif (sign := _NOTE.match(text)) and x0 < COLUMN + 4:  # beside the notes, or before 2020 in one column with them
            notes.append((sign[1], text[sign.end():].strip()))
        elif notes:
            notes[-1] = notes[-1][0], self._join(notes[-1][1], text)

    def _text(self, page: int, words: list[Any], text: str, y: float, x0: float, x1: float, middle: bool, picture: bool) -> None:
        now = self.now
        assert now
        pieces = ch_zh_pdf._pieces(words)
        if picture:
            now.fault = now.fault or "a picture stands on its page"
        if middle and (x1 - x0 < 150 or text == "TABLE") or len(pieces) > 1 and not (len(pieces) == 2 and _ITEM.fullmatch(ch_zh_pdf._said(pieces[0]))):
            now.fault = now.fault or "it has a table or a formula"
        if any(c.tall < ch_zh_pdf.RAISED for c in words):
            now.fault = now.fault or "it has raised or small signs"
        before, self.last = self.last, (page, y, x0, x1)
        if before and now.lines:
            # On the next page nothing but the place of the line tells whether a paragraph goes on.
            goes_on = before[1] - y < 15 if before[0] == page else before[3] > 480 and not _ITEM.match(text) and not re.search(r"[.;:]\W*$", now.lines[-1])
            if goes_on or now.lines[-1].endswith(pdfium.CUT):
                now.lines[-1] = self._join(now.lines[-1], text)
                return
        now.lines.append(text)


def _unmarked(lines: list[str]) -> tuple[list[tuple[str, set[str]]], str]:
    """([(a line without the signs and brackets of the editors, the signs that it stands under)], why that failed)."""
    out: list[tuple[str, set[str]]] = []
    open_: list[str] = []  # the sign of each bracket that is open, "" for one of the act itself
    for line in lines:
        signs, said, at = {s for s in open_ if s}, "", 0
        for m in re.finditer(r"(F\d+)\s?\[|[\[\]]", line):
            said, at = said + line[at:m.start()], m.end()
            if m[1]:
                open_.append(m[1])
                signs.add(m[1])
            elif m[0] == "[":
                open_.append("")
                said += "["
            elif not open_:
                return [], "a bracket of the editors is closed that was never opened"
            elif not open_.pop():
                said += "]"
        out.append((ie._flat(said + line[at:]).replace("...", "…"), signs))
    return out, "a bracket of the editors is never closed" if open_ else ""


@lru_cache(maxsize=6)
def _parsed(body: bytes, known: str) -> tuple[str, str, dict[str, Section], str]:
    """(number and year, the day printed, the sections, what is wrong)."""
    import pypdfium2
    from pypdfium2 import raw
    if fault := pdfium.damage(body):
        return "", "", {}, fault
    pages: list[list[list[Any]]] = []
    pictures: set[int] = set()
    with pdfium._LOCK:
        doc = pypdfium2.PdfDocument(body)
        try:
            for n in range(len(doc)):
                page = doc[n]
                try:
                    pages.append(ch_zh_pdf._lines(ch_zh_pdf._letters(page)))
                    if any(True for _ in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE])):
                        pictures.add(n)
                finally:
                    page.close()
        finally:
            doc.close()
    front = " ".join(ch_zh_pdf._said(line) for line in pages[0]) if pages else ""
    act = re.search(r"\bNumber ?(\d+) of (\d{4})\b", front)
    days = {d for page in pages for line in page if (m := _DAY.fullmatch(ch_zh_pdf._said(line))) for d in _law.dates_in(m[1])}
    if not act or len(days) != 1:
        return "", "", {}, "it does not say of which act it is, or up to which day it was updated"
    return f"{act[2]}/{act[1]}", days.pop(), _Reader(pages, pictures, known).sections, ""


# ---------------- the list, and a revision by its address ----------------


def listed(act: str) -> list[tuple[str, str]]:
    """[(the day that the list names, address)] of the earlier revisions of "1977/act/10", the newest first."""
    status, root, _, url, _ = ie._page(LIST, 2.0)
    rows = root.xpath("//tr[@data-eli]")
    if status != 200 or not rows:
        die(f"the Law Reform Commission gave no list of revisions for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=ie.TOOL)
    out = []
    for row in rows:
        if row.get("data-eli") != f"{act}/en":
            continue
        links = [a.get("href") for a in row.xpath(".//a[@title='with annotations']")]
        day = re.match(r"(\d{1,2}) ([A-Z][a-z]{2})[a-z]* (\d{4})\b", " ".join(map(ie._said, row.xpath(f"./td[{ie._has('updated')}]"))))
        if len(links) == 1 and links[0].startswith(HOST) and day and day[2] in _MONTHS:
            out.append((f"{day[3]}{_MONTHS.index(day[2]) + 1:02}{int(day[1]):02}", links[0]))
        elif not links or not links[0].startswith("/eli/"):  # the first row of an act is today's text
            die(f"the list of revisions has a row for {act} in an unknown form: look at {url}", EXIT_UPSTREAM, tool=ie.TOOL)
    return sorted(out, reverse=True)


def fetched(act: str, url: str, known: str) -> Revision | str:
    """A revision, or why its file cannot be read."""
    status, body, headers, _ = ie.cached_get(url, timeout=120.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=ie.TOOL)
    if status != 200 or not body.startswith(b"%PDF"):
        die(f"the Law Reform Commission gave no PDF for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=ie.TOOL)
    number, day, sections, fault = _parsed(body, known)
    if not fault and number != act.replace("/act/", "/"):
        fault = f"it is a revision of another act, No. {number}"
    if not fault and not sections:
        fault = "no section was found in it"
    if fault:
        return f"the revision {url} cannot be read: {fault}"
    return Revision(day, url, headers.get(ie.RETRIEVED_AT, ""), body, sections)


# ---------------- what a revision proves ----------------


def _acts(words: str) -> list[str]:
    """The numbers of the acts and instruments in some words, each in one form."""
    return [("si" if n.startswith("S") else "") + "/".join(re.findall(r"\d+", n)) for n in ie._NUMBER.findall(words)]


def _places(words: str) -> dict[tuple[str, str], set[str]]:
    """Which parts of an act made a change: {("9/2015", "80"): {"c"}} of "... Act 2015 (9/2015), s. 80(c), S.I. No. 12 of 2016"."""
    found = ie._NUMBER.search(words, words.find(" by ") + 1)
    if not found:
        return {}
    told = re.split(r",? (?:S\. ?I\.|commenced|not commenced|in (?:effect|operation)|subject to|other than|as per|as substituted|as amended)|;", words[found.end():], maxsplit=1)[0]
    out: dict[tuple[str, str], set[str]] = {}
    act, section = _acts(found[0])[0], ""
    for part, number in re.findall(r"\((\w+)\)|\b(\d+[A-Z]*)\b", told):
        section = number or section
        out.setdefault((act, section), set()).update({part} - {""})
    return out


@dataclass(frozen=True)
class _Known:
    """A change of the section that today's sources or the next revision name."""

    act: str
    change: Change


class Past:
    """The words of an act on days that today's text does not prove."""

    def __init__(self, law: Law, table: ie.Table, titles: dict[str, str], provisions: tuple[Provision, ...]) -> None:
        self.law, self.table, self.titles = law, table, titles
        self.act = law.id.removeprefix("ie/")
        self.known = "\n".join(line for p in provisions for line in p.lines)
        self.textual = [e for e in table.effects if ie._TEXTUAL.search(e.how) and not e.waits]
        self.found: dict[str, tuple[Revision | None, Revision | None, list[str]]] = {}  # by day: a whole act asks for each section

    @staticmethod
    def of(law: Law) -> Past:
        return law.older.__self__  # type: ignore[union-attr]

    def revision(self, url: str) -> Revision | str:
        return fetched(self.act, url, self.known)

    def around(self, day: str) -> tuple[Revision | None, Revision | None, list[str]]:
        """(the last revision up to a day, the first one from it on, what could not be read), by the day that each prints."""
        before = after = None
        broken: list[str] = []
        rows = listed(self.act)
        for some in ([r for r in reversed(rows) if r[0] >= day], [r for r in rows if r[0] < day]):
            for _, url in some[:TRIES]:
                found = self.revision(url)
                if isinstance(found, str):
                    broken.append(found)
                    continue
                if found.day >= day and (after is None or found.day < after.day):
                    after = found
                if found.day <= day and (before is None or found.day > before.day):
                    before = found
                if (after if some and some[0][0] >= day else before) is not None:
                    break
        return before, after, broken

    def changes(self, p: Provision, notes: list[tuple[str, str]]) -> list[_Known]:
        """All changes of a section that the notes and the Statute Book name, also those that later ones replaced."""
        out: list[_Known] = []
        for sign, words in notes:
            told = re.match(r"Previous affecting provisions?:([^(]*(?:\(\w+\)[^(]*)*)", words) if sign.startswith("E") else None
            if sign.startswith("F") and not ie._PENDING.search(words) or told and ie._TEXTUAL.search(told[1]):
                change = ie._change(sign, words, self.titles)
                acts = _acts(words.partition(" by ")[2] or words)
                days = [f"{y}{int(m):02d}{int(d):02d}" for d, m, y in ie._DAY.findall(words)] if told else [change.starts]
                out += [_Known(acts[0] if acts else "", replace(change, starts=d)) for d in days or [""]]
        dated = {k.act for k in out if k.change.starts}
        for e in self.textual:
            if ie.covers(e.how, p.pid) is not False:
                name, year = ie._name(e.by, self.titles)
                act = next(iter(_acts(e.by)), "")
                if e.starts or act not in dated:  # the tables of older acts have no days: the notes give them
                    out.append(_Known(act, Change(name, year or e.starts or _law._today8(), e.starts)))
        return out

    def section(self, found: Revision, p: Provision) -> Provision | str:
        """The section as a revision printed it, with its changes up to that day. A text says why it cannot be used."""
        where = f"the revision updated to {_law._iso_date(found.day)}"
        s = found.sections.get(p.pid.removeprefix("s"))
        if s is None:
            return f"{where} has no such section, or it could not be found in the PDF"
        lines, fault = _unmarked([s.title, *s.lines])
        if fault := s.fault or fault:
            return f"the section cannot be read from {where}, because {fault}: open the PDF at {found.url}"
        if lost := {sign for _, signs in lines for sign in signs} - {sign for sign, _ in s.notes + s.above}:
            return f"the notes on {', '.join(sorted(lost)[:6])} could not be read from {where}: open the PDF at {found.url}"
        pending = ie.pending_of(s.notes + s.above)
        held: list[str] = []
        mixed = False
        for line, signs in lines[1:]:
            if signs & pending:
                if ie._DOTS.fullmatch(re.sub(r"^(?:\d+[A-Z]*\.)?[\s—]*(?:\(\w+\)\s*)*", "", line)):
                    continue
                mixed = True
            if not re.fullmatch(r"[\s…]*", line):
                held.append(line)
        effects = tuple(e for e in self.table.effects if (e.starts or ie._name(e.by, {})[1] or "9999") <= (found.day if e.starts else found.day[:4]))
        dated = {k.act for k in self.changes(p, _split(p.notes)) if k.change.starts}
        # A row without a day says nothing here when a note gives the day of that act.
        effects = tuple(e for e in effects if e.starts or not set(_acts(e.by)[:1]) & dated)
        return ie.judged(p.pid, p.label, lines[0][0], held, mixed, s.notes, s.above, replace(self.table, current=found.day, effects=effects), self.titles)

    def wording(self, p: Provision, day: str) -> Wording | None:
        about = f"{self.law.at(p)}, {_law._iso_date(day)}: today's text does not prove the words of that day"
        if not re.fullmatch(r"s\d+[A-Z]*", p.pid):
            return Wording("unknown", "CHECK: the source does not prove the words of this date", unread=f"{on(self.law, p, day).unread}. Earlier revisions are read here for sections only: {LIST}")
        if day not in self.found:
            self.found[day] = self.around(day)
        before, after, broken = self.found[day]
        why = [*broken]
        notes = _split(p.notes)
        if after and (s := after.sections.get(p.pid.removeprefix("s"))):
            notes += s.notes + s.above
        changes = self.changes(p, notes)
        proven: list[tuple[Revision, Provision, Wording]] = []
        after_url = after.url if after else ""
        for found in (r for n, r in enumerate((after, before)) if r and not (n and r.url == after_url)):
            told = self.proves(found, p, day, changes)
            if isinstance(told, str):
                why.append(told)
            else:
                proven.append((found, *told))
        if len(proven) == 2 and (_bare(proven[0][2].lines), proven[0][2].state) != (_bare(proven[1][2].lines), proven[1][2].state):
            why, proven = [f"the revisions updated to {_law._iso_date(proven[1][0].day)} and {_law._iso_date(proven[0][0].day)} differ, and no source names a change between them that explains it"], []
        if not proven:
            reasons = "; ".join(why) or "the Law Reform Commission offers no earlier revision of this act"
            return Wording("unknown", "CHECK: the source does not prove the words of this date", unread=f"{about}: {on(self.law, p, day).unread.partition(': ')[2]}. Earlier revisions do not settle it: {reasons}")
        found, old, w = proven[0]
        later = {(k.change.name, k.change.starts): k.change for k in changes if k.change.starts > day}
        return replace(w, edition=f"the revision updated to {_law._iso_date(found.day)}: {found.url}", title=old.title, notes=old.notes, later=tuple(later.values()))

    def missed(self, found: Revision, old: Provision, p: Provision, changes: list[_Known]) -> str:
        """Which changes had started by the day of a revision and are not named in it: its words can lack them."""
        named = {n for line in old.notes for n in _acts(line)}
        out = [str(k.change) for k in changes if k.act not in named and k.change.starts and k.change.starts <= found.day]
        # The same act can have made several changes, of which the revision holds only some.
        held: dict[tuple[str, str], list[set[str]]] = {}
        for line in old.notes:
            for place, parts in _places(line).items():
                held.setdefault(place, []).append(parts)
        for line in p.notes:
            if line.startswith("F") and not ie._PENDING.search(line) and "" < ie._change("F", line, self.titles).starts <= found.day:
                # A note that names a whole section holds all of its parts.
                if any(place not in held or all(held[place]) and parts - set().union(*held[place]) for place, parts in _places(line).items()):
                    out.append(line[:160])
        return "; ".join(dict.fromkeys(out[:4]))

    def proves(self, found: Revision, p: Provision, day: str, changes: list[_Known]) -> tuple[Provision, Wording] | str:
        """The section on a day by one revision, or why that revision does not prove it."""
        old = self.section(found, p)
        if isinstance(old, str):
            return old
        shown = _law._iso_date(found.day)
        w = on(replace(self.law, shown=found.day, link=found.url), old, day)
        if w.state == "unknown":
            told = w.unread.partition(": ")[2].replace("the source has only today's words, and they were changed", "its words were changed").removesuffix(". The older words are not here")
            return f"by the revision updated to {shown}, {told}"
        if missing := self.missed(found, old, p, changes):
            return f"the revision updated to {shown} does not name a change that had started: {missing}"
        named = {n for line in old.notes for n in _acts(line)}
        between = [k.change for k in changes if found.day < k.change.starts <= day or not k.change.starts and k.act not in named and k.change.made <= day[: len(k.change.made)]]
        if between:
            return f"after the revision updated to {shown} the section was changed, or can have been: {'; '.join(dict.fromkeys(map(str, between[:4])))}"
        return old, w


def _split(notes: tuple[str, ...]) -> list[tuple[str, str]]:
    return [(n.partition(" ")[0], n.partition(" ")[2]) for n in notes]


def _bare(lines: tuple[str, ...]) -> str:
    return re.sub(r"[\W_]+", "", " ".join(lines).replace(pdfium.UNSURE, ""))


# ---------------- commands ----------------


def _act(asked: str) -> str:
    found = recognise(asked)
    if not found or found.source != "ie":
        die(f"{asked!r} is not an Irish act: write ie/1977/act/10 for No. 10 of 1977", EXIT_USAGE, tool=ie.TOOL)
    return found.id


def _list(a: argparse.Namespace) -> None:
    act = _act(a.id)
    rows = listed(act.removeprefix("ie/"))
    if not rows:
        die(f"the Law Reform Commission lists no earlier revision of {act}: look at {LIST}", EXIT_NOT_FOUND, tool=ie.TOOL)
    for day, url in rows:
        emit({"id": act, "listed_as": _law._iso_date(day), "citation_url": url, "use": f"fazan law ie text {act} --article N --revision {day}"})


def _text(a: argparse.Namespace) -> None:
    if not a.revision:
        return save_text(a, "ie", ie.read)
    if a.as_of or not a.article:
        die("--revision wants --article, and no --as-of: a revision is the text of its own day", EXIT_USAGE, tool=ie.TOOL)
    asked = _law.day_asked(a.revision)
    rows = listed(_act(a.id).removeprefix("ie/"))
    url = dict(rows).get(asked)
    if not url:
        die(f"no revision of {a.id} is listed for {_law._iso_date(asked)}. Listed: {', '.join(_law._iso_date(d) for d, _ in rows) or 'none'}", EXIT_NOT_FOUND, tool=ie.TOOL)

    law = ie.read(a.id, a.article)
    p = law.provisions[0]
    past = Past.of(law)
    found = past.revision(url)
    if isinstance(found, str):
        die(found, EXIT_UPSTREAM, tool=ie.TOOL)
    if found.day != asked:
        info(f"WARNING: the list says {_law._iso_date(asked)}, and the file says that it was updated to {_law._iso_date(found.day)}: the text is of that day", tool=ie.TOOL)
    old = past.section(found, p) if re.fullmatch(r"s\d+[A-Z]*", p.pid) else "only sections are read from earlier revisions"
    if isinstance(old, str):
        die(f"{law.at(p)}: {old}", EXIT_UPSTREAM, tool=ie.TOOL)
    now = on(law, p, found.day)
    missing = past.missed(found, old, p, past.changes(p, _split(p.notes)))
    if missing or now.state != "unknown" and _bare(now.lines) != _bare(on(replace(law, shown=found.day), old, found.day).lines):
        old = replace(old, struck=f"later sources of the Law Reform Commission do not agree with these words for that day{f', and name a change that this revision lacks: {missing}' if missing else ''}")
        info(f"WARNING: {old.struck}", tool=ie.TOOL)
    a.as_of = found.day
    printed = replace(law, provisions=(old,), link=url, url=url, retrieved=found.when, body=found.body, shown=found.day, older=None)
    save_text(a, "ie", lambda _id, _article: printed)


def add_parser(sub: Any) -> None:
    p = sub.add_parser("revisions", help="The earlier revisions of an act, by day")
    p.add_argument("id", help="such as ie/1977/act/10")
    p.set_defaults(fn=_list)
    p = sub.choices["text"]
    p.add_argument("--revision", metavar="YYYYMMDD", help="a section as the revision listed for this day printed it")
    p.set_defaults(fn=_text)
