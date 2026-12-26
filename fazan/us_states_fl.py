"""Florida: the yearly editions of the statutes since 1997, and the session laws that tell when a change started.

The edition of a year holds the changes of that year's sessions, those that start on the next 1 January included. So a day stands
between the edition of the year before and that of its own year. When the two have the same words, these are the words of the day.
When they differ, the acts that only the later history names are read for the day they took effect. An act without one plain day, or
several acts with the day of the case between them, leave the words of the day unproven.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any
from urllib.parse import quote, urlencode

from fazan import _law
from fazan._http import EXIT_UPSTREAM, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, sections_of, unknown
from fazan.us_states_table import State

SITE = "https://www.flsenate.gov/Laws/Statutes"
ACTS = "https://laws.flrules.org"
MAX_DATED = 5  # acts read to date the change of one year
_CHAPTER = re.compile(r"(?:ss?\.\s*(?P<sections>[\d, A-Z]+?),\s*)?ch\.\s*(?P<year>\d{4}|\d{2})-(?P<number>\d+)")
_DATE = r"[A-Z][a-z]+ \d{1,2}, \d{4}"
_CLAUSE = re.compile(
    rf"(?:Except as otherwise (?:expressly )?provided (?:herein|in this act)(?:,? and except for this section, which shall take effect upon (?:this act )?becoming a law)?, )?"
    rf"[Tt]his act shall take effect (?P<when>upon becoming a law|{_DATE})\."
)
_LIMITS = re.compile(r"e\]?ffective\b|\bappl(?:y|ies|icable)\b|\bconstrued\b|\bexpires?\b|\bretroactiv", re.I)  # also "[e]ffective" in a quotation
_BLOCKS = {"div", "p", "tr", "li", "table", "center", "h1", "h2", "h3", "h4", "small"}


@dataclass(frozen=True)
class Edition:
    """The section in the edition of a year."""

    year: int
    title: str
    lines: tuple[str, ...]
    notes: tuple[str, ...]  # its history and the notes of the editors
    acts: dict[str, tuple[str, ...]]  # "2023-314" -> the sections of that act
    page: Page

    @property
    def plain(self) -> str:
        return Wording("in_force", (), lines=self.lines).plain


def _lines(top: Any) -> list[str]:
    """The words of a page part, a line for each paragraph with its number."""
    out: list[str] = []
    held = ""

    def flush() -> None:
        nonlocal held
        if words := flat(held):
            out.append(words)
        held = ""

    def walk(e: Any) -> None:
        nonlocal held
        held += e.text or ""
        for child in e:
            name = child.tag.lower() if isinstance(child.tag, str) else ""
            if name in ("img", "svg"):
                held += " [IMAGE: see the page] "
            elif name == "sup":
                # The number of a note is a link or a name; any other raised figure is part of the words.
                held += "" if child.find(".//a") is not None else f"^{child.text_content().strip()}"
            elif name == "br":
                held += " "
            elif name == "tr":
                flush()
                out.append(" | ".join(flat(cell.text_content()) for cell in child.iter("td", "th")))
            elif name in _BLOCKS:
                flush()
                walk(child)
                flush()
            elif name and name not in ("title", "head", "link", "xml"):
                walk(child)
            held += child.tail or ""

    walk(top)
    flush()
    return out


def acts_in(history: str) -> dict[str, tuple[str, ...]]:
    """"s. 2, ch. 73-330; ss. 3, 4, ch. 2023-314." -> {"1973-330": ("2",), "2023-314": ("3", "4")}."""
    out: dict[str, tuple[str, ...]] = {}
    for m in _CHAPTER.finditer(history):
        year = m["year"] if len(m["year"]) == 4 else f"19{m['year']}"
        key = f"{year}-{m['number']}"
        out[key] = (*out.get(key, ()), *re.findall(r"\d+[A-Z]?", m["sections"] or ""))
    return out


def start_of(text: str, sections: tuple[str, ...]) -> tuple[str, str]:
    """(the day on which these sections of an act took effect, "" when the act gives not one plain day; its words on that)."""
    held = dict(sections_of(text))
    clause = next((words for words in reversed(held.values()) if re.search(r"\bthis act shall take effect\b", words, re.I)), "")
    signed = re.search(rf"^\s*(?:Approved by the Governor|Became a law without the Governor.s approval)\s+({_DATE})", re.sub(r"(\d,)\s*\n\s*(\d{4})", r"\1 \2", text), re.M)
    law = us_dates(signed[1])[0] if signed else ""
    day = lambda when: (us_dates(when) or [law])[0]  # noqa: E731
    general = _CLAUSE.fullmatch(clause)
    days = set()
    for number in sections or ("",):
        words = held.get(number, "")
        own = re.match(rf"Effective (upon (?:this act )?becoming a law|{_DATE}),", words)
        if number and not words or not own and re.search(r"\btakes? effect\b|\b[Ee]ffective\b|\bexpires?\b|\bcontingent\b", words[:300] if number else ""):
            return "", clause
        if not own and not general:
            return "", clause
        began = day(own[1] if own else general["when"])
        days.add(max(began, law) if began else "")  # an act signed after the day it names starts when it becomes a law
    return (days.pop() if len(days) == 1 else ""), clause


class Section(Reader):
    def __init__(self, state: State, act: str, section: str) -> None:
        super().__init__(state, act, section)
        self.chapter = act
        self.newest = int(_law._today8()[:4])  # edition known to be out, corrected when the site has none of this year
        self.editions: dict[int, Edition | None] = {}
        self.starts: dict[str, tuple[str, str]] = {}

    @property
    def law(self) -> str:
        return "Statutes"

    @property
    def link(self) -> str:
        return f"{SITE}/{self.newest}/{self.section}"

    # -- the editions

    def edition(self, year: int) -> Edition | None:
        """The section in an edition that is out. None: that edition does not have it."""
        if year not in self.editions:
            page = fetch(self.state, f"{SITE}/{year}/{self.section}")
            root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
            shown = _year_shown(root)
            if not shown:
                self.broken(page, "no page of the statutes")
            if shown != year:  # it shows the newest edition in place of one that is not out
                self.newest = min(self.newest, shown)
                if year <= shown:
                    self.broken(page, f"the edition of {shown} instead of that of {year}")
                return None
            self.editions[year] = self._parsed(year, root, page)
        return self.editions[year]

    def _parsed(self, year: int, root: Any, page: Page) -> Edition | None:
        block = next(iter(root.xpath("//div[contains(@class, 'HighlightBlock')]")), None)
        if block is None:
            return None
        held = [d for d in block.xpath(".//div[@class='Section']") if flat("".join(d.xpath("./span[@class='SectionNumber']//text()"))) == self.section]
        if held:
            node = held[0]
            parts = {k: node.xpath(f"./*[@class='{k}']") for k in ("Catchline", "SectionBody", "History", "Note")}
            title = flat("".join(node.xpath("./span[@class='Catchline']//span[@class='CatchlineText']//text()"))).rstrip(".")
            lines = [x for part in parts["SectionBody"] for x in _lines(part)]
            notes = [" ".join(_lines(part)) for k in ("History", "Note") for part in parts[k]]
            if len(held) > 1:
                self.broken(page, "two texts with one number")
        else:  # the editions up to 2009 are plain paragraphs behind the number in bold
            whole = _lines(block)
            at = next((n for n, x in enumerate(whole) if re.match(rf"{re.escape(self.section)}(?![\d.]*\d)", x)), None)
            bold = next((b for b in block.iter("b") if flat(b.text_content()).startswith(self.section)), None)
            if at is None or bold is None:
                return None
            named = flat(bold.text_content())
            end = next((n for n in range(at, len(whole)) if re.match(r"\d?\s?(?:History|Note)\.", whole[n])), None)
            if end is None or not whole[at].startswith(named):
                self.broken(page, "a page without the history of the section")
            title = named[len(self.section) :].strip(" .")
            lines = [x for x in (whole[at][len(named) :].lstrip(" -–—"), *whole[at + 1 : end]) if x]
            notes = [x for x in whole[end:] if x]
        history = next((n for n in notes if n.startswith("History")), "")
        if not lines and not re.search(r"repealed|transferred|reserved", f"{title} {' '.join(notes)}", re.I):
            self.broken(page, "a section without words")
        return Edition(year, title, tuple(lines), tuple(re.sub(r"^(\d?\s?(?:History|Note)\.)\s*[-–—]+\s*", r"\1 ", n) for n in notes), acts_in(history), page)

    # -- a day

    def _start(self, key: str, sections: tuple[str, ...]) -> tuple[str, str]:
        if key not in self.starts:
            text = self._act(key)
            self.starts[key] = start_of(text, sections) if text else ("", "")
        return self.starts[key]

    def _changes(self, e: Edition) -> tuple[Change, ...]:
        out = []
        for key in e.acts:
            address = f"{ACTS}/{key.replace('-', '/')}"
            out.append(Change(f"Ch. {key}, Laws of Florida", f"ch.{key}", key[:4], self.starts.get(key, ("", ""))[0], address, address))
        return tuple(out)

    def _shown(self, e: Edition, day: str, since: str = "") -> Wording:
        """The words of an edition for a day on which they are proven."""
        if not e.lines:
            return absent("not_in_force", "the edition prints only a note in its place", title=e.title, notes=e.notes, changes=self._changes(e), page=e.page)
        told = tuple(f"the editors of the {e.year} edition add a note on when or to what {self.label} applies: {n[:400]!r}. Read it" for n in e.notes if not n.startswith("History") and _LIMITS.search(n))
        mark = f"in force since {since}" if since else f"text of the act since {day[:4]}0101"
        return Wording("in_force", (mark,), e.title, e.lines, e.notes, open=told, changes=self._changes(e), page=e.page)

    def _on(self, day: str, today: str) -> Wording | None:
        """The section on a day. None: neither edition around it has the section."""
        year = int(day[:4])
        if day < self.state.first:
            return unknown(f"the site has the editions from 1997 on, and {_law._iso_date(day)} is before what they prove. Look for the older statutes in a library")
        now = self.edition(year)
        before = self.edition(year - 1)
        if year > self.newest:
            if before is None:
                return None
            if day == today and self.newest == year - 1:
                return self._shown(before, day)  # with the open point of `stale`
            return unknown(f"{self.label}, {_law._iso_date(day)}: the edition of {year} is not out, so nothing here shows whether an act of that year changed it. Look at {ACTS}/{year}", changes=self._changes(before))
        if now is None and before is None:
            return None
        early = {k: s for k, s in before.acts.items() if int(k[:4]) >= year} if before else {}  # a session in winter can come before its edition
        crossed = [n for e in (before, now) if e for n in e.notes if not n.startswith("History") and re.search(r"\beffective\b", n, re.I) and any(f"{year}0101" <= d <= day for d in us_dates(n))]
        if now and before and now.plain == before.plain and not early:
            return self._shown(now, day)
        about = f"{self.label}, {_law._iso_date(day)}: the editions of {year - 1} and {year} do not have the same words"
        more: dict[str, Any] = {"title": (now or before).title, "changes": (*(self._changes(before) if before else ()), *(self._changes(now) if now else ()))}
        look = f"Compare {SITE}/{year - 1}/{self.section} and {SITE}/{year}/{self.section}"
        if now is None:
            return unknown(f"{self.label}, {_law._iso_date(day)}: the edition of {year - 1} has it and that of {year} does not, and neither tells the act that took it out or its day. {look}", **more)
        new = {k: s for k, s in now.acts.items() if before is None or k not in before.acts} | early
        if not new or len(new) > MAX_DATED:
            return unknown(f"{about}, and " + (f"{len(new)} acts changed it in that year" if new else "the history names no act that changed them") + f". {look}", **more)
        dated = {k: self._start(k, s) for k, s in new.items()}
        more["changes"] = (*(self._changes(before) if before else ()), *self._changes(now))
        if open_ones := [k for k, (start, _) in dated.items() if not start]:
            told = "; ".join(f"ch. {k}" + (f" says {dated[k][1][:300]!r}" if dated[k][1] else f" could not be read for its day, see {ACTS}/{k.replace('-', '/')}") for k in open_ones)
            return unknown(f"{about}, and the act that changed them gives no plain day for it: {told}. {look}", **more)
        if crossed:
            return unknown(f"{about}, and a note dates a part of them apart: {crossed[0][:300]!r}. {look}", **more)
        days = sorted(start for start, _ in dated.values())
        if day >= days[-1]:
            return self._shown(now, day, days[-1])
        if day < days[0]:
            return self._shown(before, day) if before else absent("not_yet_in_force", f"it starts on {days[0]}", title=now.title, changes=more["changes"], page=now.page)
        return unknown(f"{about}, and the acts that changed them started on different days, {' and '.join(map(_law._iso_date, dict.fromkeys(days)))}, with this day between. {look}", **more)

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        today = _law._today8()
        found = {d: self._on(d, today) for d in days}
        there = {d: w for d, w in found.items() if w and d >= self.state.first}
        if not there:
            if today in found or self._on(today, today) is None:
                self.missing()
            there = {today: self._on(today, today)}
        out: dict[str, list[Wording]] = {}
        for d, w in found.items():
            if w is None:
                w = absent("not_in_force", "no longer in the statutes") if any(x < d for x in there) else absent("not_yet_in_force", f"the edition of {d[:4]} does not have it")
            out[d] = [w]
        return out

    def stale(self, day: str) -> str:
        if int(day[:4]) > self.newest:
            return f"the edition of {day[:4]} is not out: these are the words of the {self.newest} edition, and an act of {day[:4]} can already have changed them. Look at {ACTS}/{day[:4]}"
        return ""

    # -- the acts

    def _act(self, key: str) -> str | None:
        page = fetch(self.state, f"{ACTS}/{key.replace('-', '/')}")
        if page.status == 404:
            return None
        text = _law.pdf_text(page.body) if page.status == 200 else ""
        if f"{key}" not in re.sub(r"[\u2010-\u2013]", "-", text):
            self.broken(page, "no text of this act")
        page_parts = re.compile(r"^\s*(?:CODING:.*|\d+|Ch\. \d{4}-\d+|LAWS OF FLORIDA|Ch\. \d{4}-\d+\s+LAWS OF FLORIDA.*)\s*$")
        return "\n".join(line for line in text.splitlines() if not page_parts.match(line))

    def act_text(self, change: Change) -> str | None:
        return self._act(change.key.removeprefix("ch."))

    # -- search

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        words = query.strip('" ')
        year = int(_law._today8()[:4])
        for asked in dict.fromkeys((f'"{words}"', words)):
            page = fetch(state, f"{SITE}/{year}?{urlencode({'query': asked}, quote_via=quote)}")
            root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
            shown = _year_shown(root)
            if not shown:
                die(f"the site of the Florida statutes gave no usable answer for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
            if shown != year:
                return Section._found(state, asked, shown) or Section._found(state, words, shown)
            if rows := _rows(state, root):
                return rows
        return []

    @staticmethod
    def _found(state: State, asked: str, year: int) -> list[dict[str, str]]:
        page = fetch(state, f"{SITE}/{year}?{urlencode({'query': asked}, quote_via=quote)}")
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        if _year_shown(root) != year:
            die(f"the site of the Florida statutes gave no usable answer for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        return _rows(state, root)


def _year_shown(root: Any) -> int:
    """The edition a page says it shows, 0 when it says none."""
    heads = [flat(h.text_content()) for h in root.iter("h2")] if root is not None else []
    return next((int(m[1]) for h in heads if (m := re.fullmatch(r"(\d{4}) Florida Statutes.*", h))), 0)


def _rows(state: State, root: Any) -> list[dict[str, str]]:
    out = []
    for row in root.xpath("//table[@id='clickableRows']//tr[td]"):
        cells = [flat(c.text_content()) for c in row.iter("td")]
        if len(cells) > 1 and re.fullmatch(state.section, cells[0]):
            address = next(iter(row.xpath(".//a/@href")), "")
            out.append({"id": f"{state.code}/{cells[0]}", "title": f"Fla. Stat. § {cells[0]}: {cells[1].rstrip('.')}", "citation_url": f"https://www.flsenate.gov{address}"})
    return out
