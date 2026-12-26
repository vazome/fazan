"""Montana: the editions of the Montana Code Annotated since 2009, one after each regular session, which is held in odd years.

The history of a section names acts by chapter and year, without days. "History and Final Status", a book that the legislature makes
after each session, has the first day of every chapter, also for single sections of it. So the changes that had started by a day are
known, and the words of the day are those of the edition whose history has these changes and no other one. A text that starts or ends
later stands in an edition with its day.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import re
from typing import Any
from urllib.parse import urljoin

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_notes import KEPT_S, OLD, fits
from fazan.us_states_table import State

SITE = "https://mca.legmt.gov/bills/"
NOW = f"{SITE}mca/"  # the newest edition
# The editions before it, by the last year whose acts they have. That of 2017 was made anew after a special session.
PAST = {2009: "2009/mca/", 2011: "2011/mca/", 2013: "2013/mca/", 2015: "2016/mca/", 2017: "2017/mca/", 2018: "2017/mca-update-112018/", 2019: "2019/mca/", 2021: "2022/mca/", 2023: "2024/mca/"}
OLD_FORM = 2013  # the last edition with one plain page for each section
BOOKS = "https://archive.legmt.gov/content/Publications/sales/{}-montana-history-final-status.pdf"
NEW_BOOKS = "https://static.legmt.gov/Laws/MCA-Supplements/"
MORE_BOOKS = {2013: (BOOKS.format(2013), f"{NEW_BOOKS}2013HistoryandFinalStatus_Addendum.pdf"), 2025: (f"{NEW_BOOKS}2025historyandFinalStatus_Updated.pdf",)}
_DAY = r"[A-Z][a-z]+\.? \d{1,2}, \d{4}"
_BY_ACT = re.compile(r"\bSecs?[.;] (?P<sections>\d[\d, and()a-z-]*?), Ch\. ?(?P<chapter>\d+), (?P<special>(?:Ex\. |Sp\. )?)L\. ?(?P<month>[A-Z][a-z]+ )?(?P<year>\d{4})")
_BY_VOTE = re.compile(rf"\b(?P<kind>I\. ?[MR]\.|Const\. [A-Z][a-z]+\.?|L\. ?R\.) No\. ?(?P<number>\d+), (?:approved )?(?P<day>{_DAY})")
_BY_COURT = re.compile(rf"\bSup\. Ct\. Ord\.[^;]*?(?P<day>{_DAY})")
_CLAUSE = re.compile(r"\((?:Temporary|Effective|Terminate[sd]?|Repealed|Renumbered|Void\w*|Subsections?|Bracketed|See)\b(?:[^()]|\([^()]*\))*\)")
_GONE = re.compile(r"(?:Repealed|Terminated|Renumbered|Transferred|Void(?:ed)?|Superseded|Expired|Unconstitutional|Not codified|Omitted)\b", re.I)


@dataclass(frozen=True)
class Event:
    """A section of an act that changed the section of the code."""

    name: str
    year: int  # when it was made
    chapter: int = 0
    part: int = 0  # the section of the act
    day: str = ""  # of a vote or an order of the court, whose start is not told

    @property
    def key(self) -> str:
        return re.sub(r"\W+", "-", self.name.lower()).strip("-")


@dataclass(frozen=True)
class Text:
    title: str
    lines: tuple[str, ...]
    clauses: tuple[str, ...]
    since: str = ""
    until: str = ""  # the first day on which it is over


@dataclass(frozen=True)
class Edition:
    year: int
    texts: tuple[Text, ...]
    notes: tuple[str, ...]
    events: tuple[Event, ...]
    page: Page
    gone: str = ""


def events_of(history: str) -> list[Event]:
    """What a history names, such as "amd. Secs. 1, 3, Ch. 479, L. 2025", one for each section of an act."""
    out: dict[str, Event] = {}
    for m in _BY_ACT.finditer(history):
        special = flat(f"{m['special']}{m['month'] or ''}")
        for number in re.findall(r"(?<![\w(])\d+", re.sub(r"\(\w+\)", "", m["sections"])):
            e = Event(f"Sec. {number}, Ch. {m['chapter']}, {'special session ' if special else ''}L. {m['year']}", int(m["year"]), 0 if special else int(m["chapter"]), int(number), f"{m['year']}0101" if special else "")
            out[e.key] = e
    for m in _BY_VOTE.finditer(history):
        day = us_dates(m["day"])
        if day:
            e = Event(f"{m['kind']} No. {m['number']}, {_law._iso_date(day[0])}", int(day[0][:4]), day=day[0])
            out[e.key] = e
    for m in _BY_COURT.finditer(history):
        if day := us_dates(m["day"]):
            e = Event(f"order of the Supreme Court, {_law._iso_date(day[0])}", int(day[0][:4]), day=day[0])
            out[e.key] = e
    return list(out.values())


def _numbers(listed: str) -> set[int]:
    """"1-3, 6 AND 9-11" -> 1, 2, 3, 6, 9, 10, 11."""
    out: set[int] = set()
    for first, last in re.findall(r"(\d+)(?: ?- ?(\d+))?", listed):
        out |= set(range(int(first), min(int(last or first), int(first) + 1500) + 1))
    return out


def starts_of(book: str) -> dict[int, list[tuple[str, set[int]]]]:
    """Chapter -> (first day, its sections) of each line of "History and Final Status"; no sections: all of them; no day: it is not plain."""
    out: dict[int, list[tuple[str, set[int]]]] = {}
    for m in re.finditer(r"^[ \t]*CHAPTER NUMBER (\d+)[ \t]*\n(?=((?:.*\n){1,30}))", book.replace("\u2011", "-").replace("\u2013", "-"), re.M):
        said = re.split(r"^\s*(?:(?:HB|SB|HJ|SJ|HR|SR) ?\d+\b|INTRODUCED BY|LC\d{4}|CHAPTER NUMBER)", m[2], flags=re.M)[0]
        rows = out.setdefault(int(m[1]), [])
        for line in re.split(r"EFFECTIVE DATE:", said)[1:]:
            line = re.sub(r"(?<=[,D-])[ \t]*\n\s*(?=\d|AND\b)|\n\s*(?=AND \d)", " ", line)  # a list goes on in the next line, a count of votes does not
            told = re.match(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})(?:, APPL(?:Y|IES) [^-]*?\.?)? - (?:ALL SECTIONS|SECTIONS? (\d+(?: ?- ?\d+)?(?:(?:,? AND |, ?)\d+(?: ?- ?\d+)?)*))[ \t]*(?:\n|$)", line)
            rows.append((f"{told[3]}{told[1]:0>2}{told[2]:0>2}", _numbers(told[4] or "")) if told else ("", set()))
    return out


def start_of(rows: list[tuple[str, set[int]]], part: int) -> str:
    """The first day of a section of an act, "" when the book does not tell it plainly."""
    mine = {day for day, parts in rows if part in parts} or {day for day, parts in rows if not parts}
    return mine.pop() if len(mine) == 1 else ""


def _address(section: str, year: int, root: str) -> str:
    title, chapter, rest = section.split("-")
    if year <= OLD_FORM:
        return f"{root}{title}/{chapter}/{section}.htm"
    t, c, p, s = (f"{int(n) * 10:04d}" for n in (title, chapter, rest[:-2], rest[-2:]))
    return f"{root}title_{t}/chapter_{c}/part_{p}/section_{s}/{t}-{c}-{p}-{s}.html"


def texts_of(section: str, lines: list[str]) -> tuple[list[Text], str]:
    """(the texts of a page with their days, a clause on time that is not plain). A text begins with the number of the section."""
    number = re.compile(rf"{re.escape(section)}\s*\.\s*")
    parts: list[list[str]] = []
    for line in lines:
        if m := number.match(line):
            parts.append([line[m.end() :]])
        elif parts:
            parts[-1].append(line)
    out, odd = [], ""
    for title, *body in parts:
        clauses = [c for x in (title, *body[-1:]) for c in _CLAUSE.findall(x) if not c.startswith("(See ") or "contingen" in c]
        since = until = ""
        for c in clauses:
            days = us_dates(c.partition("--")[0])
            if re.match(r"\(Effective [A-Z][a-z]+ \d{1,2}, \d{4}\)", c):
                since = days[0]
            elif c.startswith("(Terminates ") and len(days) == 1 and not re.search(r"conting|occurrence", c):
                until = (date.fromisoformat(_law._iso_date(days[0])) + timedelta(days=1)).strftime("%Y%m%d")
            elif c != "(Temporary)":
                odd = odd or c
        clean = lambda x: flat(_CLAUSE.sub("", x))  # noqa: E731
        out.append(Text(clean(title).rstrip(". "), tuple(x for x in (*body[:-1], *(clean(b) for b in body[-1:])) if x), tuple(clauses), since, until))
    later = sorted(t.since for t in out if t.since)
    for n, t in enumerate(out):
        if "(Temporary)" in t.clauses and not t.until:
            if not later:
                odd = odd or "(Temporary)"
            else:
                out[n] = Text(t.title, t.lines, t.clauses, t.since, later[0])
    if len(out) > 1 and sum(not t.since and not t.until for t in out) > 1:
        odd = odd or "more than one text with this number"
    return out, odd


class Section(Reader):
    updated = ""  # the day on which the newest edition was last changed
    newest = 0

    @property
    def link(self) -> str:
        return _address(self.section, 9999, NOW)

    def _front(self) -> None:
        page = fetch(self.state, f"{NOW}index.html")
        told = re.search(rf"Montana Code Annotated (\d{{4}}).{{0,40}}?Updated on ({_DAY})", flat(re.sub(r"<[^>]+>", " ", page.body.decode("utf-8", "replace"))))
        if page.status != 200 or told is None:
            self.broken(page, "no contents of the code")
        self.newest, self.updated = int(told[1]), us_dates(told[2])[0]

    # ---------------- an edition ----------------

    def _edition(self, year: int) -> tuple[Edition | None, str]:
        """(the section in an edition, a clause on time in it that is not plain). None: that edition does not have it."""
        held = self.__dict__.setdefault("_editions", {})
        if year not in held:
            held[year] = self._read(year)
        return held[year]

    def _read(self, year: int) -> tuple[Edition | None, str]:
        page = fetch(self.state, _address(self.section, year, NOW if year == self.newest else SITE + PAST[year]), ttl_s=_law.FRESH_S if year == self.newest else KEPT_S)
        if page.status == 404:
            return None, ""
        body = page.body.decode("utf-8" if year > OLD_FORM else "cp1252", "replace")
        named = re.search(r"Montana Code Annotated (\d{4})", re.sub(r"\s+", " ", body))
        # The pages of the edition of 2015 do not name it, only the list of the site does.
        if page.status != 200 or (int(named[1]) != year - (year == 2018) if named else year != 2015):
            self.broken(page, f"no text of the edition of {year}")
        lines, notes = self._old_page(body) if year <= OLD_FORM else self._new_page(body)
        if lines and re.match(rf"{re.escape(self.section)} (?:through|and) .*\breserved", lines[0]):
            return None, ""
        texts, odd = texts_of(self.section, lines)
        if not texts:
            self.broken(page, "a page without the section")
        history = " ".join(notes).removeprefix("History:").strip()
        first = texts[0]
        gone = ""
        if len(texts) == 1 and (_GONE.match(first.title) or re.fullmatch(r"(?i)reserved", first.title)):
            gone, history = flat(". ".join([first.title, *first.lines])), f"{history} {' '.join([first.title, *first.lines])}"
        events = events_of(history)
        if gone and not gone.startswith("Repealed"):  # the act that it names says that it ends, not on which day it did
            events.append(Event(f"the end of the section that the edition of {year} is the first to show", year, day=f"{year - 1}0101"))
        return Edition(year, tuple(texts), tuple(notes), tuple(events), page, gone), odd

    @staticmethod
    def _new_page(body: str) -> tuple[list[str], list[str]]:
        root = _law._html_doc(body.encode(), {"Content-Type": "text/html; charset=utf-8"})
        out: tuple[list[str], list[str]] = ([], [])
        for held, name in zip(out, ("section-content", "history-content")):
            for part in root.xpath(f"//div[@class='{name}']") if root is not None else ():
                for e in part.iterdescendants("p", "tr", "li", "img"):
                    if e.tag != "tr" and any(up.tag == "tr" for up in e.iterancestors()):
                        continue
                    # The title stands on the line of the first words.
                    heads = e.xpath("./span[@class='catchline']")
                    if heads:
                        held.append(flat(heads[0].text_content()))
                        heads[0].drop_tree()
                    words = "[IMAGE: see the page]" if e.tag == "img" else " | ".join(flat(c.text_content()) for c in e.iter("td", "th")) if e.tag == "tr" else flat(e.text_content())
                    if words:
                        held.append(words)
        return out

    @staticmethod
    def _old_page(body: str) -> tuple[list[str], list[str]]:
        inner = re.split(r"(?i)<MAP\b", re.sub(r"(?s)^.*?</center>", "", re.sub(r"(?is)<(script|APM_DO_NOT_TOUCH|head)\b.*?</\1>", "", body), count=1))[0]
        root = _law._html_doc(re.sub(r"(?i)<br>|<p>|</tr>|</b>", "\n", re.sub(r"(?i)</t[dh]>", " | ", f"<div>{inner}</div>")).encode(), {"Content-Type": "text/html; charset=utf-8"})
        lines = [x for line in (root.text_content().split("\n") if root is not None else ()) if (x := flat(line).strip("| "))]
        at = next((n for n, x in enumerate(lines) if x.startswith("History:")), len(lines))
        return lines[:at], [flat(" ".join(lines[at:]))] if lines[at:] else []

    # ---------------- the start of an act ----------------

    def _starts(self, year: int) -> tuple[dict[int, list[tuple[str, set[int]]]], str]:
        """(chapter -> its lines in the book of the session, the text of the book)."""
        held = self.__dict__.setdefault("_books", {})
        if year not in held:
            texts = []
            for address in MORE_BOOKS.get(year, (BOOKS.format(year),)):
                page = fetch(self.state, address, ttl_s=KEPT_S)
                if page.status == 404:
                    continue
                text = _law.pdf_text(page.body) if page.status == 200 and page.body.startswith(b"%PDF") else ""
                if "EFFECTIVE DATE" not in text.upper():
                    self.broken(page, "no list of first days")
                texts.append(text)
            held[year] = starts_of("\n".join(texts)), "\n".join(texts)
        return held[year]

    def _start(self, e: Event) -> str:
        if not e.chapter or e.year < 2009 or e.year % 2 == 0:
            return ""
        return start_of(self._starts(e.year)[0].get(e.chapter, []), e.part)

    def _state_of(self, e: Event, day: str) -> bool | None:
        """Whether a change had started by a day. None: nobody can say."""
        made = e.day or f"{e.year}0101"
        if made > day:
            return False
        if int(e.day or f"{e.year}1231") + OLD <= int(day):
            return True
        starts = self._start(e)
        return starts <= day if starts else None

    def _changes(self, events: list[Event], day: str) -> tuple[Change, ...]:
        out = []
        for e in events:
            near = e.year in self.__dict__.get("_books", {}) or e.year % 2 and max(int(day[:4]) - 4, 2009) <= e.year <= int(day[:4]) + 1
            starts = self._start(e) if near else ""
            bill = re.search(rf"^[ \t]*Ch\. ?{e.chapter}\b[^\n]*?\b((?:HB|SB) ?\d+)", self._starts(e.year)[1], re.M) if near and e.chapter else None
            page = next(iter(MORE_BOOKS.get(e.year, (BOOKS.format(e.year),)))) if e.chapter and e.year >= 2009 else ""
            out.append(Change(e.name + (f" ({bill[1]})" if bill else ""), e.key, e.day or str(e.year), starts, page))
        return tuple(out)

    # ---------------- a day ----------------

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        self._front()
        found = {d: self._on(d) for d in days}
        if all(w is None for w in found.values()) and self._edition(self.newest)[0] is None:
            self.missing()
        return {d: [w or absent("not_yet_in_force", "no edition around it has the section")] for d, w in found.items()}

    def _on(self, day: str) -> Wording | None:
        about = f"{self.label}, {_law._iso_date(day)}"
        look = f"Look at {self.link}"
        if day < self.state.first:
            return unknown(f"{about}: the editions read here prove nothing before {_law._iso_date(self.state.first)}. Look for the older ones on https://www.legmt.gov/statute/archives/")
        if self.newest + 2 <= int(day[:4]) and day != _law._today8():
            return unknown(f"{about}: the edition after that of {self.newest} is not out, so nothing here shows whether an act changed the section by then. {look}")
        years = sorted({*(y for y in PAST if y < self.newest), self.newest})
        at = max(n for n, y in enumerate(years) if y <= int(day[:4]))
        if self.newest not in PAST and years[-2] != self.newest - 2:  # an edition came out whose address is not known here
            missing = [self.newest - 2] if at >= len(years) - 2 else []
        else:
            missing = []
        near = years[max(at - 1, 0) : at + 2]
        held = [(y, *self._edition(y)) for y in near]
        if all(e is None for _, e, _ in held):
            return None
        there = [e for _, e, _ in held if e]
        everything = list({e.key: e for x in there for e in x.events}.values())
        states = {e.key: self._state_of(e, day) for e in everything}
        changes = self._changes(everything, day)
        more: dict[str, Any] = {"changes": changes, "page": there[-1].page, "title": there[-1].texts[-1].title}
        if missing:
            return unknown(f"{about}: the edition of {missing[0]} is not known here, so a change can be missed. {look}", **more)
        if left := [e for e in everything if states[e.key] is None]:
            return unknown(f"{about}: these acts changed the section and the day on which they took effect is not known here, so the words of this day are not proven: {'; '.join(e.name for e in left[:4])}. {look}", **more)
        begun = {k for k, v in states.items() if v}
        recent = {e.key for e in everything if e.year >= int(day[:4]) - 4}
        right: list[tuple[Edition, Text | None]] = []
        odd = ""
        ahead: dict[str, None] = {}
        for _, e, unclear in held:
            if e is None:
                continue
            keys = {x.key for x in e.events}
            pending = [x for x in e.events if not states[x.key] and self._start(x) not in {t.since for t in e.texts if t.since}]
            if (begun & recent) - keys or pending:
                ahead |= {f"that of {e.year} can already have the words of {x.name}, which starts on {_law._iso_date(self._start(x)) if self._start(x) else 'a day not known here'}": None for x in pending[:3]}
                continue
            if unclear:
                odd = odd or f"the edition of {e.year} has a clause on the time of the section or of a part of it that is not plain: {unclear[:300]!r}. Read {e.page.url}"
                continue
            now = [t for t in e.texts if t.since <= day and not "" < t.until <= day]
            if len(now) > 1:
                odd = odd or f"the edition of {e.year} has more than one text for this day. Read {e.page.url}"
                continue
            right.append((e, now[0] if now else None))
        if not right:
            if not begun and any(e is None for _, e, _ in held) and self._begins(there[0]):
                return absent("not_yet_in_force", f"{there[0].events[0].name}, which made the section, had not started", **more)
            return unknown(f"{about}: {odd or '; '.join(['no edition has just the changes that had started by this day', *ahead])}. {look}", **more)
        # Without an act the editors can still have changed words: then an edition proves only the time after its year.
        settled = [x for x in right if x[0].year < int(day[:4])]
        e, text = (settled or right)[-1]
        plain = {self._plain(x, t) for x, t in right if x.year >= (settled[-1][0].year if settled else 0) and x.year <= int(day[:4])}
        if odd or len(plain) > 1:
            return unknown(f"{about}: {odd or f'the editions of {right[0][0].year} and {right[-1][0].year} differ, and no act in the history did it, so the day of the change is not known'}. {look}", **more)
        if e.gone:
            starts = max((s for x in e.events if (s := self._start(x) if x.year >= int(day[:4]) - 4 else "")), default="")
            return absent("not_in_force", f"{e.gone[:200]}{f' (from {starts})' if starts else ''}", title=e.texts[0].title, notes=e.notes, changes=changes, page=e.page)
        if text is None:
            ends, first = [t.until for t in e.texts if t.until], min(t.since for t in e.texts)
            state, why = ("not_yet_in_force", f"it starts on {first}") if day < first else ("not_in_force", f"the edition of {e.year} says that it was over on {max(ends)}")
            return absent(state, why, title=e.texts[0].title, notes=e.notes, changes=changes, page=e.page)
        newest = max((x for x in e.events if states[x.key]), key=lambda x: (x.year, x.day), default=None)
        same = [self._start(x) for x in e.events if newest and x.year == newest.year and states[x.key]] if newest and newest.year >= int(day[:4]) - 4 else []
        since = text.since or (max(same) if same and all(same) else "")
        told = tuple(f"the edition of {e.year} says of the section: {c}" for c in text.clauses if c != "(Temporary)")
        return Wording("in_force", (f"in force since {since}" if since else f"text of the act since {day}",), text.title, text.lines, (*e.notes, *(f"the edition of {e.year} has the clause {c}" for c in text.clauses)), open=told, changes=changes, page=e.page)

    @staticmethod
    def _plain(e: Edition, text: Text | None) -> str:
        return "gone" if e.gone or text is None else Wording("in_force", (), lines=text.lines).plain

    @staticmethod
    def _begins(e: Edition) -> bool:
        history = " ".join(e.notes)
        return bool(re.match(r"History:\s*En\. Secs?\. [\d, and]+, Ch\. \d+, L\. \d{4}", history)) and "redes." not in history

    def stale(self, day: str) -> str:
        return f"the site last changed its code on {_law._iso_date(self.updated)}: an act or an initiative that holds since then can be missing" if self.updated and day > self.updated else ""

    def act_text(self, change: Change) -> str | None:
        return None  # the acts are printed only in volumes of some thousand pages

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """The site leaves its search to Google, so this goes by the names of titles, chapters, parts and sections."""
        words = [w.strip('",.§') for w in query.split()]
        titles = [(name.partition(".")[0].removeprefix("TITLE "), address, name) for address, name in _listed(state, f"{NOW}index.html") if name.startswith("TITLE ")]
        title = next((t for t in titles for w in words if t[0] == w), None) or max(titles, key=lambda t: fits(words, t[2]), default=None)
        if title is None or title[0] not in words and not fits(words, title[2]):
            die(f"name the title of the code first, as in `fazan search --in us-mt 39 wages overtime`. The titles: {'; '.join(t[2] for t in titles)}", EXIT_USAGE if titles else EXIT_UPSTREAM, tool=TOOL)
        words = [w for w in words if w != title[0]]
        chapters = sorted(_listed(state, title[1]), key=lambda c: -fits(words, c[1]))
        rows: list[tuple[int, dict[str, str]]] = []
        for address, chapter in chapters[:2]:
            parts = sorted(_listed(state, address), key=lambda p: -fits(words, p[1]))
            for held, part in parts[:2]:
                for section, name in _listed(state, held):
                    number, _, told = name.partition(" ")
                    fit = 2 * fits(words, told) + fits(words, part) + fits(words, chapter)
                    if fit and re.fullmatch(state.section, number) and not re.match(r"(?:through|and) .*reserved|reserved|Repealed", told, re.I):
                        rows.append((-fit, {"id": f"{state.code}/{number}", "title": f"Mont. Code § {number}: {told} ({part})", "citation_url": section}))
        if not rows and chapters:
            die(f"no section with {query!r} in the names of the nearest chapters of {title[2]}. The chapters: {'; '.join(c[1] for c in chapters)}", EXIT_NOT_FOUND, tool=TOOL)
        return [r for _, r in sorted(rows, key=lambda r: r[0])]


def _listed(state: State, address: str) -> list[tuple[str, str]]:
    """(address, name) of what a page of contents lists."""
    page = fetch(state, address)
    root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
    found = [(urljoin(page.url, a.get("href")), flat(a.text_content())) for a in root.xpath("//div[contains(@class, 'toc-content')]//li/a[@href]")] if root is not None else []
    if not found:
        die(f"the site of {state.name} gave no contents for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return found
