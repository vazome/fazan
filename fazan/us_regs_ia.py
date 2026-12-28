"""Iowa: the rules of its agencies in the Iowa Administrative Code, from the editions of every second week since 2 July 2008.

The list of an edition gives for each rule the file that holds then, named by the day on which it was printed. An edition is no proof
of what was in force: it shows a change on the day it is printed, five weeks or more before it starts, and an emergency rule can hold
some weeks before it is printed. So the words of a day come from the history under the rule, which gives both days of each filing:

  - every filing in the text shown must have started by that day, else the file before it is taken;
  - no filing that had started by then may be missing in it: the edition 90 days later and that of today are looked at for this;
  - the list of all filings of the agency tells of a delay by the review committee, of an emergency, and when a rule was rescinded.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cached_property
import re
from typing import Any
from urllib.parse import quote

from fazan import _law, us_states
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, flat, unknown
from fazan.us_states_editions import indent, layout, paragraphs
from fazan.us_states_notes import KEPT_S
from fazan.us_states_table import State

SITE = "https://www.legis.iowa.gov"
RULES = f"{SITE}/law/administrativeRules"
AHEAD = 90  # days in which an emergency filing is printed
YEAR = 365
DELAYED = 20000  # two years, for YYYYMMDD: the committee can delay a filing to the end of the next session
UNMARKED = "20100701"  # the rules carry their history since the middle of 2009; for the time before it stands under the chapter
MAX_STEPS = 6  # files read behind that of the edition
_D = r"\d{1,2}/\d{1,2}/\d{2,4}"
_ENTRY = re.compile(rf"ARC (?P<arc>\d{{4}}[A-Z]), IAB (?P<iab>{_D}), effective (?P<starts>{_D})(?P<more>\s*\(?see [^;()]*\bnote\b[^;()]*\)?)?", re.I)
_EDITED = re.compile(rf"Editorial change: IAC Supplement (?P<day>{_D})", re.I)
_RUNNING = re.compile(r"^(?=.*\bCh \S+, p\.\s?\d+)(?=.*\bIAC\b).*$")
_WIDE = re.compile(r"\S\s{3,}\S")
_TELLS = re.compile(r"\beffective\b|\bappl(?:y|ies|icability)\b|\bapplicable to\b|\bretroactiv\w+", re.I)


def asks(body: bytes, headers: dict[str, str]) -> str | None:
    """The firewall of the site now and then gives a script that tests the browser. It is never run: the run ends, and nothing is kept."""
    return "a bot check in place of the page. Fazan does not answer it: wait some minutes, or let a person open the page" if b"fwb_dat" in body else None


def fetch(state: State, url: str, **how: Any) -> Page:
    return us_states.fetch(state, url, check=asks, **how)


def _day(said: str) -> str:
    """5/27/26 or 05/27/2026 as YYYYMMDD. The code has no filing from before 1950 with two digits of the year."""
    month, day, year = map(int, said.split("/"))
    return f"{year if year > 99 else 1900 + year if year >= 50 else 2000 + year}{month:02d}{day:02d}"


def _moved(day: str, days: int) -> str:
    return (datetime.strptime(day, "%Y%m%d") + timedelta(days=days)).strftime("%Y%m%d")


def _asked(day: str) -> str:
    return f"{day[4:6]}-{day[6:]}-{day[:4]}"


@dataclass(frozen=True)
class Entry:
    """A filing in the history of a rule."""

    arc: str
    printed: str
    starts: str
    delayed: bool = False


@dataclass(frozen=True)
class File:
    """A rule as one file gives it, from the edition of `printed` on."""

    printed: str
    title: str
    lines: tuple[str, ...]
    notes: tuple[str, ...]
    entries: tuple[Entry, ...]
    edited: str  # the last day of a change by the editors, without a filing
    odd: tuple[str, ...]  # what of the history could not be read, and no later filing makes it old
    gone: bool
    page: Page

    @property
    def last(self) -> str:
        return max((e.starts for e in self.entries), default="")

    def started(self, day: str) -> bool:
        return max(self.last, self.edited) <= day

    def lacks(self, other: File, day: str) -> list[Entry]:
        """The filings of a later file that had started by a day and are not in this one."""
        return [e for e in other.entries if e.starts <= day and e.arc not in {x.arc for x in self.entries}] if other.printed > self.printed else []


@dataclass(frozen=True)
class Filing:
    """An adopted document in the list of the agency."""

    arc: str
    printed: str
    starts: str  # "" when the row does not tell it for sure
    emergency: bool
    subject: str
    action: str


def rescinds(subject: str, section: str) -> bool:
    """Whether the short title of a filing says that it takes out a rule or its chapter, as in "rescind chs 3 to 5; amend 7.2"."""
    for part in re.findall(r"\brescind (.*?)(?=;|\b(?:adopt|amend|renumber|transfer|rescind)|$)", subject):
        for first, last, partly in re.findall(r"(?<![\d.(])(\d+(?:\.\d+)?)(?: to (\d+(?:\.\d+)?))?(\(| div\b)?", part):
            mine = section if "." in first else section.partition(".")[0]
            if not partly and ("." in first) == ("." in (last or first)) and _order(first) <= _order(mine) <= _order(last or first):
                return True
    return False


def _order(number: str) -> list[int]:
    return [int(n) for n in number.split(".")]


class Section(Reader):
    piece = "Paragraph"  # of a filing: they have no numbered sections

    @property
    def agency(self) -> str:
        return self.act.partition("-")[2]

    @property
    def chapter_number(self) -> str:
        return self.section.partition(".")[0]

    @property
    def label(self) -> str:
        return f"rule {self.agency}—{self.section}"

    @property
    def cite(self) -> str:
        return f"Iowa Admin. Code r. {self.agency}—{self.section}"

    @property
    def link(self) -> str:
        return self._list_of(_law._today8())

    def _list_of(self, day: str) -> str:
        return f"{RULES}/rules?agency={self.agency}&chapter={self.chapter_number}&pubDate={_asked(day)}"

    def missing(self) -> None:
        die(f"the Iowa Administrative Code has no {self.label} in the editions of the dates asked for, nor today. The agencies got new numbers in 2023 and later, and many chapters were written anew: look at {self.link}", EXIT_NOT_FOUND, tool=TOOL)

    # -- what the site gives

    def _at(self, day: str) -> File | None:
        """The rule in the edition that was the last on a day. None: it does not stand there, or only as reserved."""
        held = self.__dict__.setdefault("_files", {})
        page = fetch(self.state, self._list_of(day))
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        named = [flat(h.text_content()) for h in root.iter("h2")] if root is not None else []
        if f"Iowa Administrative Code - {day[4:6]}/{day[6:]}/{day[:4]}" not in named:
            self.broken(page, "no list of the rules of this edition")
        rows = []
        for row in root.xpath("//table[@id='iacList']//tr[td]"):
            words = flat(row.xpath("string(td[1])"))
            if found := re.match(rf"{self.agency}\.{re.escape(self.section)}(?![\d.]| to )\s*(.*)", words):
                rows.append((found[1].strip(" ."), row.xpath(".//a/@href")))
        if not rows or all(re.fullmatch(r"Reserved", title, re.I) for title, _ in rows):
            return None
        links = {(m[1], title) for title, hrefs in rows for h in hrefs if (m := re.search(rf"/docs/iac/rule/(\d\d-\d\d-\d{{4}})\.{self.agency}\.{re.escape(self.section)}\.pdf$", h))}
        if len(links) != 1:
            self.broken(page, f"no single file for {self.label}")
        name, title = links.pop()
        printed = name[6:] + name[:2] + name[3:5]
        if printed not in held:
            held[printed] = self._file(printed, title, fetch(self.state, f"{SITE}/docs/iac/rule/{name}.{self.agency}.{self.section}.pdf", ttl_s=KEPT_S))
        return held[printed]

    def _file(self, printed: str, title: str, page: Page) -> File:
        text = layout(page.body) if page.status == 200 else ""
        lines = [x for x in text.splitlines() if x.strip() and not _RUNNING.match(x)]
        if not lines or not re.match(rf"\s*{self.agency}\s?[—–-]\s?{re.escape(self.section)}(?![\d.])", lines[0]):
            self.broken(page, f"no text of {self.label}")
        end = next((n for n in range(len(lines) - 1, -1, -1) if re.match(r"\s*\[(?:ARC \d|Editorial change)", lines[n])), len(lines))
        history, closed, behind = flat(" ".join(lines[end:])).partition("]")
        if history and not closed:
            self.broken(page, f"a history of {self.label} that breaks off")
        left = min(map(indent, lines))
        wide = lambda line: bool(_WIDE.search(line.strip()))  # noqa: E731
        words = paragraphs(lines[:end], lambda before, line, after: indent(line) > left or wide(line) or wide(before))
        named = r"\s*".join(map(re.escape, title.split()))
        opening = re.compile(rf"{self.agency}\s?[—–-]\s?{re.escape(self.section)}\s*(?:\([^)]*\))?\s*(?:{named}\.?)?\s*", re.I)
        words[0] = words[0][opening.match(words[0]).end() :]  # the title stands in the heading only
        words = [w for w in words if w]
        entries, edited, odd = [], "", []
        for part in filter(None, map(str.strip, history.lstrip("[").split(";"))):
            if found := _ENTRY.fullmatch(part):
                entries.append(Entry(found["arc"], _day(found["iab"]), _day(found["starts"]), "delay" in (found["more"] or "").lower()))
                odd = [*odd, part] if found["more"] and not entries[-1].delayed else odd
            elif found := _EDITED.fullmatch(part):
                edited = max(edited, _day(found["day"]))
            elif entries and re.fullmatch(r"\(?see (?:the )?Delay note\b.*", part, re.I):
                entries[-1] = Entry(entries[-1].arc, entries[-1].printed, entries[-1].starts, True)
            else:
                odd.append(part)
        gone = not words or len(words) == 1 and bool(re.match(r"(?:Reserved|Rescinded)\b", words[0]))
        if gone and words and (told := re.fullmatch(rf"Rescinded,? IAB (?P<iab>{_D}), effective (?P<starts>{_D})\.?", words[0])):
            entries.append(Entry("", _day(told["iab"]), _day(told["starts"])))
        notes = tuple(x for x in (f"{history}]" if history else "", behind.strip()) if x)
        return File(printed, title, tuple(words), notes, tuple(entries), edited, tuple(odd), gone, page)

    @cached_property
    def filings(self) -> list[Filing]:
        """All adopted documents of the agency since July 2008."""
        page = fetch(self.state, f"{RULES}/tracker?action=refresh&an={self.agency}&layout=false")
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        tables = root.xpath("//table[contains(@class, 'ruleMakings')]") if root is not None else []
        if not tables:
            self.broken(page, "no list of the filings of the agency")
        out = []
        for row in tables[0].xpath(".//tr[td]"):
            cells = [flat(td.text_content()) for td in row.xpath("td")]
            if len(cells) < 12:
                continue
            adopted = re.findall(rf"((?:Adopted and )?Filed[A-Za-z ]*?) ARC (\d{{4}}[A-Z]) ?, IAB ({_D})", cells[8])
            starts = [_day(d) for d in re.findall(_D, cells[10])]
            starts = starts if len(starts) == len(adopted) else [""] * len(adopted)
            out += [Filing(arc, _day(iab), day, "mergency" in how, cells[1], cells[11]) for (how, arc, iab), day in zip(adopted, starts)]
        return out

    def _unprinted(self, day: str) -> list[str]:
        """The emergency filings of the agency that hold on a day, are not in the bulletin yet, and name the rule or its chapter."""
        page = fetch(self.state, f"{RULES}/emergencyDocs")
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        rows = root.xpath("//tr[td]") if root is not None else []
        if root is None or "Emergency Rulemaking Documents" not in root.text_content():
            self.broken(page, "no list of the emergency filings")
        out = []
        for row in rows:
            cells = [flat(td.text_content()) for td in row.xpath("td")]
            arc = re.fullmatch(r"ARC (\d{4}[A-Z])", cells[0])
            if len(cells) < 6 or not arc or f"[{self.agency}]" not in cells[1]:
                continue
            starts, printed = (_day(c) if re.fullmatch(_D, c) else "" for c in cells[4:6])
            if printed and printed <= _law._today8() or starts > day:
                continue
            words = self._filing(arc[1])
            if words is None or re.search(rf"(?<![\d.]){re.escape(self.section)}(?![\d.]*\d)|\b[Cc]hapters?\b[^.]*\b{self.chapter_number}\b", words):
                out.append(f"ARC {arc[1]} ({SITE}/docs/aco/arc/{arc[1]}.pdf)")
        return out

    def _filing(self, arc: str) -> str | None:
        """A filing with its indents. None: the site does not have it, or it has no text."""
        page = fetch(self.state, f"{SITE}/docs/aco/arc/{arc}.pdf", ttl_s=KEPT_S)
        if page.status == 404:
            return None
        text = layout(page.body) if page.status == 200 else ""
        if not text and page.body.startswith(b"%PDF"):
            return None
        if f"ARC {arc}" not in text:
            self.broken(page, "no text of this filing")
        return text

    # -- what follows from it

    def _wording(self, state: str, f: File, day: str, *, open: tuple[str, ...] = ()) -> Wording:
        more = {"title": f.title, "notes": f.notes, "changes": self._changes(), "page": f.page}
        if state != "in_force":
            return absent(state, f"rescinded from {f.last}" if f.last else "the edition of this day has the number without a rule", **more)
        since = f.last if f.last and f.edited <= f.last and not f.odd else ""
        return Wording("in_force", (f"in force since {since}" if since else f"text of the act on {day}",), lines=f.lines, open=(*open, *self._later(f, day)), **more)

    def _later(self, f: File, day: str) -> tuple[str, ...]:
        """Parts of the text that name a later start of their own."""
        late = [x for x in f.lines if any(d > day for m in re.finditer(r"\b(?:effective|beginning|starting|commencing|on (?:and|or) after|as of)\b[^.;]{0,40}", x, re.I) for d in us_dates(m[0]))]
        return tuple(f"{self.label}, {_law._iso_date(day)}: a part of the text names a later day for its start: {x[:300]!r}. See whether it held yet" for x in late)

    def _changes(self) -> tuple[Change, ...]:
        entries = {e.arc: e for f in self.__dict__.get("_files", {}).values() for e in f.entries if e.arc}
        page = lambda arc: f"{SITE}/docs/aco/arc/{arc}.pdf"  # noqa: E731
        return tuple(Change(f"ARC {e.arc}", f"ARC-{e.arc}", e.printed, e.starts, page(e.arc), page(e.arc)) for e in entries.values())

    def _open(self, day: str, why: str, f: File | None = None) -> Wording:
        return unknown(f"{self.label}, {_law._iso_date(day)}: {why}. Look at {self._list_of(day)}", title=f.title if f else "", notes=f.notes if f else (), changes=self._changes(), page=f.page if f else None)

    def _on(self, day: str) -> Wording | None:
        """The rule on a day. None: no edition looked at has it."""
        today = _law._today8()
        if day < self.state.first:
            return self._open(day, f"the editions read here begin on {_law._iso_date(self.state.first)}")
        now, ahead = self._at(day), self._at(min(today, _moved(day, AHEAD)))
        seen = [f for f in (now, ahead, self._at(today)) if f]
        f, dropped = now, []
        if f is None:  # it can have been taken out of the edition before its last day in force
            before = self._at(max(self.state.first, _moved(day, -YEAR)))
            if before is None:
                return self._not_there(day, seen)
            dropped = [x for x in self.filings if _moved(day, -YEAR) < x.printed <= day and rescinds(x.subject, self.section)]
            if not dropped or not all(x.starts for x in dropped):
                return self._open(day, "it dropped out of the code in the year before that day, and no filing was found that tells its last day in force", before)
            seen.append(before)
            last = max(dropped, key=lambda x: x.printed)
            f = self._at(_moved(last.printed, -1))
            if f is None or self._at(last.printed) is not None:
                return self._open(day, f"it dropped out of the code in the year before that day, and not by ARC {last.arc}, the last filing that says so", before)
            if last.starts <= day:
                return absent("not_in_force", f"rescinded from {last.starts} by ARC {last.arc}", title=before.title, changes=self._changes(), page=before.page)
        for _ in range(MAX_STEPS):
            if f is None or f.started(day):
                break
            seen.append(f)
            f = self._at(max(self.state.first, _moved(f.printed, -1))) if f.printed > self.state.first else None
        if f is None:
            earlier = min((x.printed for x in seen), default=day)
            if earlier > self.state.first and self._at(max(self.state.first, _moved(earlier, -YEAR))) is None:
                return self._not_there(day, seen)
            return self._open(day, "the code already shows words that start later, and those that they replaced were not found", seen[0] if seen else None)
        if not f.started(day):
            return self._open(day, "the code shows many changes that start later, and the words from before them were not reached", f)
        # A filing that held before it was printed stands only in a later file. Its words are those of the day when nothing later is in it.
        if any(f.lacks(x, day) for x in seen):
            whole = [x for x in seen if x.started(day) and not any(x.lacks(y, day) for y in seen) and x.printed > f.printed]
            if not whole:
                named = "; ".join(sorted({f"ARC {e.arc}, in effect from {_law._iso_date(e.starts)}" for x in seen for e in f.lacks(x, day)}))
                return self._open(day, f"a filing held on that day and stands only in words that also have a later change: {named}", f)
            f = min(whole, key=lambda x: x.printed)
        if why := self._doubt(f, ahead, day, bool(dropped)):
            return self._open(day, why, f)
        if f.gone:
            return self._wording("not_in_force", f, day)
        return self._wording("in_force", f, day, open=self._told(f, day))

    def _not_there(self, day: str, seen: list[File]) -> Wording | None:
        """No edition around the day has the rule. A history that is older than the rule comes from another number."""
        later = [f for f in seen if f.printed > day or f.last > day]
        if later:
            first = min(later, key=lambda f: f.printed)
            older = [e for e in first.entries if e.starts <= day]
            told = (f"{self.label}, {_law._iso_date(day)}: its history names filings from before that day ({', '.join(f'ARC {e.arc}' for e in older[:4])}), so its words can have stood under another number then. Look for the table of old and new numbers of the agency",) if older else ()
            return absent("not_yet_in_force", "no edition around it has this number", title=first.title, changes=self._changes(), page=first.page, open=told)
        return absent("not_in_force", "no edition of that day or of the year before it has this number") if seen else None

    def _doubt(self, f: File, ahead: File | None, day: str, dropped: bool) -> str:
        """Why the words of a file are not proven for a day, though its history fits."""
        recent = [e for e in f.entries if int(e.starts) + DELAYED > int(day)]
        listed = {x.arc: x for x in self.filings}
        for e in recent:
            x = listed.get(e.arc)
            if e.delayed or x and re.search(r"delay|nullif|suspen|resci|object", x.action, re.I):
                return f"the site notes on ARC {e.arc}, in effect from {_law._iso_date(e.starts)}: {(x.action if x else '') or 'see Delay note'!r}. The review committee can delay the start of a rule or end it, for the whole filing or a part, so its words are not proven for that day. Read the notes of this filing in {RULES}/tracker"
            if x and x.starts and x.starts != e.starts and not any(y.starts == e.starts for y in self.filings if y.arc == e.arc):
                return f"the history gives {_law._iso_date(e.starts)} as the start of ARC {e.arc}, and the list of filings {_law._iso_date(x.starts)}"
        if f.odd and not (f.last and int(f.last) + 30000 <= int(day)):
            return f"its history has a note that could not be read by program: {'; '.join(f.odd)[:300]!r}"
        goes_on = ahead is f or ahead and f.entries and ahead.gone == f.gone and {e.arc for e in f.entries} <= {e.arc for e in ahead.entries}
        if f.printed <= day and not dropped and not goes_on:
            # The later edition does not go on from these words, so its history cannot show what held in between.
            until = _moved(day, AHEAD)
            early = [x for x in self.filings if day < x.printed <= until and (not x.starts or x.starts <= day)]
            if early:
                return f"filings of the agency held before they were printed, and the rule was then taken out or written anew: {', '.join(f'ARC {x.arc}' for x in early[:6])}. See whether one of them changed it"
            out = [x for x in self.filings if day < x.printed <= until and rescinds(x.subject, self.section)]
            if (ahead is None or ahead.gone) and not out:
                return "it drops out of the code within three months after that day, and no filing was found that tells when it ended. A law or an order of the governor can end a rule at once"
        if _moved(day, AHEAD // 2) > _law._today8() and (new := self._unprinted(day)):
            return f"an emergency filing that is not worked in yet holds on that day and names the rule or its chapter: {'; '.join(new)}"
        return self._unmarked(f, day) if not f.entries or day < UNMARKED else ""

    def _unmarked(self, f: File, day: str) -> str:
        """For words without a history of their own: whether each filing under the chapter of that file had started."""
        page = fetch(self.state, f"{SITE}/docs/iac/chapter/{_asked(f.printed)}.{self.agency}.{self.chapter_number}.pdf", ttl_s=KEPT_S)
        text = flat(layout(page.body)) if page.status == 200 else ""
        told = [(_day(m[1]), _day(m[2])) for m in re.finditer(rf"(?:published|IAB) ({_D}), effective ({_D})", text)]
        if not told:
            return "it has no history of its own, and that under its chapter could not be read, so nothing tells since when its words hold"
        late = sorted({starts for _, starts in told if starts > day})
        return f"it has no full history of its own, and a filing on its chapter started only on {_law._iso_date(late[0])}, which the words may already have" if late else ""

    def _told(self, f: File, day: str) -> tuple[str, ...]:
        fresh = [x for x in self.filings if x.emergency and x.arc in {e.arc for e in f.entries} and x.starts and x.starts <= day < _moved(x.starts, YEAR)]
        out = [f"ARC {x.arc}, which made words of {self.label}, was an emergency rule, in effect from {_law._iso_date(x.starts)}. It stays until it is changed, but an objection ends it after 180 days (Iowa Code § 17A.4(3)). The site notes none" for x in fresh]
        if f.odd:
            out.append(f"the history of {self.label} has a note that could not be read by program: {'; '.join(f.odd)[:300]!r}")
        if re.search(rb"/Subtype\s*/Image\b", f.page.body):
            out.append(f"the file of {self.label} has a picture, such as a formula or a form, that is not shown here: look at {f.page.url}")
        if len(f.notes) > 1:
            out.append(f"behind the history of {self.label} stands: {f.notes[1][:400]!r}")
        return tuple(out)

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        found = {d: self._on(d) for d in days}
        if all(w is None or w.state == "unknown" and w.page is None for w in found.values()):
            if self._on(_law._today8()) is None:
                self.missing()
        return {d: [w or absent("not_in_force", "no edition of that day, of the year before it or of today has this number")] for d, w in found.items()}

    def act_text(self, change: Change) -> str | None:
        return self._filing(change.name.removeprefix("ARC "))

    def rules(self, words: str) -> tuple[list[tuple[str, str]], list[str]]:
        """The paragraphs before the changes that say when a filing starts and for whom. The rest of it is the text of the rules."""
        lines = [x for x in re.split(r"(?m)^\s*(?:The following (?:rule ?making|amendment|new|rule)|I(?:TEM|tem) 1\.)", words)[0].splitlines() if x.strip() and not re.fullmatch(r"\s*\d+\s*", x)]
        if not lines:
            return [], []
        left = min(map(indent, lines))
        found = paragraphs(lines, lambda before, line, after: indent(line) > left)
        return [(str(n), p) for n, p in enumerate(found, 1) if p.endswith(".") and _TELLS.search(p) and "discretionary provisions" not in p], []

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        asked = f"{SITE}/publications/search?fq=-status:Reserved&fq=current:%22true%22&tab=true&tc=true&fq=l1:%22law:ac%7CIowa+Administrative+Code%22&q={quote(query)}"
        page = fetch(state, asked)
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        if root is None or not root.xpath("//*[@id='searchResultsPane']"):
            die(f"the site of the Iowa Administrative Code gave no usable answer for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        out = []
        for hit in root.xpath("//div[contains(@class, 'result-document')]"):
            if not (found := re.fullmatch(rf"(\d+)\.({state.section})", hit.get("data-name") or "")):
                continue
            chapter = next((flat(a.text_content()) for a in reversed(hit.xpath(".//a[@class='treeFacet']"))), "")
            about = flat(" ".join(hit.xpath("./div[@class='context']")[0].itertext())) if hit.xpath("./div[@class='context']") else ""
            out.append({"id": f"{state.code}/{state.prefix}{found[1]}/{found[2]}", "title": f"Iowa Admin. Code r. {found[1]}—{found[2]}: {about[:120]} ({chapter})", "citation_url": f"{RULES}/rules?agency={found[1]}&chapter={found[2].partition('.')[0]}&pubDate={_asked(_law._today8())}"})
        return out
