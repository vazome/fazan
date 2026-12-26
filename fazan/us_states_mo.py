"""Missouri: the versions of a section with the first and last day of each, from the site of the Revisor of Statutes.

The Revisor says that some old versions are missing. A day is therefore proven only when a version covers it and the history of the
newest text names no act that no version accounts for. A wrong address leads to a page "NO FISHING!" with HTTP 200, and so does a
fast series of requests: that page proves nothing. The Revisor offers two lists for download, of the sections of today and of the
repealed and moved ones. They are asked first, so that no address is ever guessed, and `search` looks through the first.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from functools import cached_property
import re
from typing import Any

from lxml import html as lxml_html

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, die
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_table import State

SITE = "https://revisor.mo.gov/main/"
ACTIVE, GONE = f"{SITE}Info.aspx?doc=ALLSN", f"{SITE}Info.aspx?doc=REPXF"
FEWEST = {ACTIVE: 20_000, GONE: 10_000}  # rows of a whole list: a shorter one is cut off
SESSION_LAWS = (2009, 2025)  # years whose session laws the Revisor offers as a file
_ACT = re.compile(r"\b(?P<kind>(?:A\.)?L\.) (?P<year>\d{4}) (?P<bills>.*?)(?=, (?:A\.)?L\. \d{4}|\)?$)")
_GONE = re.compile(r"\((?:Repealed|Transferred|Expired|Terminated)\b[^)]*(?:\)[^)]*)*\)")
_OVER = re.compile(r"\*?Expires (\d{1,2})-(\d{1,2})-(\d{2}|\d{4})\.?")
_LIMITED = re.compile(r"\bexpir\w+|\bterminat\w+|\bsunset\w*|\bcontingent\b|\bplaceholder\b", re.I)
_BLOCKS = {"p", "div", "tr", "table", "li", "ul", "ol", "center", "blockquote", "br", "hr", "h1", "h2", "h3", "h4"}


def _bad_page(body: bytes, headers: Any = None) -> str | None:
    if b"NO FISHING" in body:
        return "its page \"NO FISHING!\", which it shows for a wrong address and for too many requests alike"
    return None if b'id="effdt"' in body else "a page without a section"


def _bad_list(body: bytes, headers: Any = None) -> str | None:
    return _bad_page(body) if b"NO FISHING" in body else None if body.lstrip(b"\xef\xbb\xbf").startswith(b"As of ") else "no list"


def _got(state: State, url: str, bad: Any) -> Page:
    page = fetch(state, url, check=bad)
    if why := f"HTTP {page.status}" if page.status != 200 else bad(page.body):
        die(f"the site of the Missouri statutes gave {why} for {url}. This does not say whether the section exists; try again later", EXIT_UPSTREAM, tool=TOOL)
    return page


def _list(state: State, url: str) -> list[tuple[str, str]]:
    """(number, headnote or what became of it) of each section in a list of the Revisor."""
    page = _got(state, url, _bad_list)
    rows = [line.split("\t") for line in page.body.decode("utf-8", "replace").splitlines()]
    held = [(r[0].strip(), flat(r[1])) for r in rows if len(r) == 3]
    if len(held) < FEWEST[url]:
        die(f"the site of the Missouri statutes gave a list of only {len(held)} sections for {url}; try again later", EXIT_UPSTREAM, tool=TOOL)
    return held


def _day(text: str, form: str) -> str:
    return datetime.strptime(text, form).strftime("%Y%m%d")


def _lines(e: Any) -> list[str]:
    """The words, a line for each paragraph and row. The small asterisks lead to notes of the Revisor and are no part of the law."""

    def walk(x: Any) -> str:
        if not isinstance(x.tag, str):
            return ""
        if x.tag == "img":
            return " [IMAGE: see the page] "
        if x.tag == "sup" and re.fullmatch(r"\s*\*+\s*", x.text_content()):
            return "\0"
        inner = (x.text or "").replace("\n", " ") + "".join(walk(c) + (c.tail or "").replace("\n", " ") for c in x)
        if x.tag in ("td", "th"):
            return " ".join(inner.split()) + " | "
        return f"\n{inner}\n" if x.tag in _BLOCKS else inner

    said = re.sub(r" ?\0(?=\s*[,.;:)])", "", walk(e)).replace("\0", "")
    return [line for part in said.split("\n") if (line := flat(part.replace("\xad", "")).removesuffix(" |").strip()) and re.search(r"[^\s|-]", line)]


@dataclass(frozen=True)
class Version:
    begins: str
    ends: str  # "" when the source gives no end
    bid: str  # the number of the version in its address


@dataclass(frozen=True)
class Body:
    page: Page
    title: str
    lines: tuple[str, ...]
    notes: tuple[str, ...]
    acts: tuple[tuple[str, str, str], ...]  # key, name, year
    whole: bool  # the history begins with the act that made the section
    gone: str  # "Repealed L. 2025 H.B. 567, et al." in place of a text


def acts_of(history: str) -> tuple[tuple[str, str, str], ...]:
    """The acts in a history such as "(L. 1990 H.B. 1881 § 2, A.L. 2018 H.B. 7 merged with S.B. 9)"."""
    # "Adopted by Initiative" in one version is "Amended by Initiative" in the next.
    return tuple((re.sub(r"[^\w.]+", "-", f"L.{m['year']}-{re.sub('(?:Adopted|Amended) by ', '', m['bills'])}").strip("-"), flat(f"L. {m['year']} {m['bills']}"), m["year"]) for m in _ACT.finditer(history))


class Section(Reader):
    @property
    def chapter(self) -> str:
        return self.act

    @property
    def link(self) -> str:
        return f"{SITE}OneSection.aspx?section={self.section}"

    # -- the pages

    def _page(self, bid: str = "") -> tuple[Page, Any]:
        page = _got(self.state, self.link + (f"&bid={bid}" if bid else ""), _bad_page)
        return page, lxml_html.document_fromstring(page.body.decode("utf-8", "replace"))

    def _shown(self, page: Page, root: Any) -> Version:
        """The version that a page shows."""
        address = (root.xpath("//a[@id='barw']/@href") or [""])[0]
        named = re.search(r"[?&]section=([^&]+)&bid=(\d+)", address)
        starts = re.search(r"Effective - (\d\d \w{3} \d{4})", flat(root.xpath("string(//*[@id='effdt'])")))
        if not named or named[1].upper() != self.section or not starts:
            self.broken(page, "a page without the number or the first day of the section")
        return Version(_day(starts[1], "%d %b %Y"), "", named[2])

    @cached_property
    def _first_page(self) -> tuple[list[Version], str]:
        """(the versions, the oldest first, the one that the site shows unasked)."""
        page, root = self._page()
        shown = self._shown(page, root)
        rows = root.xpath("//table[.//th[contains(., 'All versions')]]//tr[.//a[contains(@href, 'bid=')]]")
        held = []
        for row in rows:
            cells = [flat(c.text_content()) for c in row.iter("td")]
            bid = re.search(r"bid=(\d+)", row.xpath(".//a/@href")[0])[1]
            if len(cells) < 3 or cells[0].upper() != self.section or not all(re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", c) for c in (cells[1], cells[2] or "1/1/2000")):
                self.broken(page, "a list of versions in a new form")
            held.append(Version(_day(cells[1], "%m/%d/%Y"), _day(cells[2], "%m/%d/%Y") if cells[2] else "", bid))
        if held and (shown.begins, shown.bid) not in {(v.begins, v.bid) for v in held}:
            self.broken(page, "a list of versions without the one it shows")
        self._read = {shown.bid: self._body(page, root)}
        return sorted(held or [shown], key=lambda v: (v.begins, v.ends or "9")), shown.bid

    def _of(self, v: Version) -> Body:
        if v.bid not in self._read:
            page, root = self._page(v.bid)
            shown = self._shown(page, root)
            if (shown.bid, shown.begins) != (v.bid, v.begins):
                self.broken(page, "another version than the one asked for")
            self._read[v.bid] = self._body(page, root)
        return self._read[v.bid]

    def _body(self, page: Page, root: Any) -> Body:
        held = next(iter(root.xpath("//div[@class='norm']")), None)
        if held is None:
            self.broken(page, "no text")
        notes = [n for foot in held.xpath(".//div[@class='foot']") for n in _lines(foot)]
        for foot in held.xpath(".//div[@class='foot']"):
            foot.drop_tree()
        head = next(iter(held.xpath(".//span[@class='bold']")), None)
        named = re.match(rf"\*?\s*{re.escape(self.section)}\.\s*(.*)", flat(head.text_content()), re.S | re.I) if head is not None else None
        if not named:
            self.broken(page, "a text without the number of the section")
        gone = _GONE.fullmatch(named[1].strip())
        head.drop_tree()  # keeps the words behind it
        lines = _lines(held)
        if not gone and not lines:
            self.broken(page, "a section without words")
        history = next((n for n in notes if re.match(r"\(.*\bL\. \d{4} ", n)), "")
        flags = re.findall(r"\([^()]*(?:unconstitutional|placeholder)[^()]*\)", flat(root.xpath("string(//*[@id='effdt'])")))
        whole = history.startswith("(L. ") and not re.search(r"\bRSMo\b|[Ff]ormerly|[Tt]ransferred|[Pp]rior revision", history)
        return Body(page, re.sub(r"\s*—\s*$", "", named[1]).rstrip("."), tuple(lines), (*notes, *flags), acts_of(history), whole, gone[0][1:-1] if gone else "")

    # -- a day

    def _known(self) -> None:
        """Ends the run when neither list of the Revisor has the section."""
        if any(number.upper() == self.section for number, _ in _list(self.state, ACTIVE)) or any(number.upper() == self.section for number, _ in _list(self.state, GONE)):
            return
        die(
            f"there is no {self.cite} today: the Revisor's list of sections does not have it. Neither does the list of repealed and moved sections, which the Revisor calls incomplete, "
            f"so whether there was one long ago is not proven. Look through the chapter at {SITE}OneChapter.aspx?chapter={self.act}", EXIT_NOT_FOUND, tool=TOOL,
        )

    def _unaccounted(self, versions: list[Version], v: Version, body: Body) -> list[str]:
        """Acts that the newest text names, that this one does not, and that began before its end without a version of their own."""
        if early := [name for _, name, year in body.acts if year > v.begins[:4]]:
            return early  # words of a later act under an earlier day
        real = [w for w in versions if w.begins != w.ends and not (w.bid in self._read and self._read[w.bid].gone)]
        if not v.ends or not real or real[-1] == v:
            return []
        # Counted by the year, since the Revisor edits the names of older acts.
        mine, started = Counter(year for *_, year in body.acts), [int(w.begins[:4]) for w in versions if w.begins > v.begins]
        newer = self._of(real[-1]).acts
        return [
            name for year, held in Counter(year for *_, year in newer).items()
            if held > mine[year] and v.begins[:4] <= year < v.ends[:4] and not any(int(year) <= y <= int(year) + 1 for y in started)
            for _, name, made in newer if made == year
        ]

    def _wording(self, versions: list[Version], v: Version, day: str, part: str) -> Wording:
        body, on = self._of(v), _law._iso_date(day)
        if body.gone:
            return absent("not_in_force", f"{body.gone}, from {_law._iso_date(v.begins)}", page=body.page)
        changes = tuple(Change(name, key, year, self._starts.get(key, ""), self._laws(year)) for key, name, year in body.acts)
        more = {"title": body.title, "notes": body.notes, "changes": changes, "page": body.page, "part": part}
        if lost := self._unaccounted(versions, v, body):
            return unknown(f"the site gives {self.cite} from {_law._iso_date(v.begins)}{f' to {_law._iso_date(v.ends)}' if v.ends else ''}, but its history names acts that fit no version ({'; '.join(lost)}). The Revisor says that some old versions are missing, so the words of {on} are not proven. Look at {self.link}", **more)
        told = []
        for n in body.notes:
            if over := _OVER.fullmatch(n):
                last = f"{over[3] if len(over[3]) == 4 else ('20' if over[3] < '50' else '19') + over[3]}{int(over[1]):02d}{int(over[2]):02d}"
                if day > last:
                    return absent("not_in_force", f"the Revisor notes {n!r}, and still prints the words", notes=body.notes, page=body.page, changes=changes)
                if day < last:
                    continue
            if _LIMITED.search(n) and not n.startswith("(L."):
                told.append(f"{self.label}: a note of the Revisor speaks of an end or a condition: {n[:400]!r}. See whether it had come true by {on}")
        mark = f"in force since {v.begins}" if v.begins >= self.state.first else f"text of the act since {self.state.first}"
        return Wording("in_force", (mark,), lines=body.lines, open=tuple(told), **more)

    @staticmethod
    def _laws(year: str) -> str:
        return f"{SITE}Info.aspx?doc={year}SessionLaws.pdf" if SESSION_LAWS[0] <= int(year) <= SESSION_LAWS[1] else f"{SITE}Info.aspx"

    def _on(self, versions: list[Version], day: str) -> list[Wording]:
        on = _law._iso_date(day)
        if day < self.state.first:
            return [unknown(f"the Revisor says that the first days before 1940 may be wrong, and {on} is one of them. Look for the printed Revised Statutes of Missouri")]
        held = [v for v in versions if v.begins <= day and (not v.ends or day < v.ends)]
        if held:
            return [self._wording(versions, v, day, f"-no-{n}" if n > 1 else "") for n, v in enumerate(held, 1)]
        before = [v for v in versions if v.begins <= day]
        if before:
            body = self._of(max(before, key=lambda v: (v.begins, v.begins == v.ends)))
            if body.gone:
                return [absent("not_in_force", f"{body.gone}, from {_law._iso_date(max(v.begins for v in before))}", page=body.page)]
            return [unknown(f"the site has no version of {self.cite} for {on}, but older and newer ones. Look at {self.link}", page=body.page)]
        first = self._of(versions[0])
        starts = _law._iso_date(versions[0].begins)
        if first.gone:
            return [unknown(f"the site keeps of {self.cite} only that it was {first.gone[0].lower()}{first.gone[1:]}, from {starts}. The words before are missing. Look for the printed Revised Statutes of Missouri", page=first.page)]
        if any("placeholder" in n for n in first.notes):
            return [absent("not_yet_in_force", "its start waits for a condition, and the Revisor gives a day far ahead as a placeholder", notes=first.notes, page=first.page)]
        if first.whole and len(first.acts) == 1:
            return [absent("not_yet_in_force", f"the code has it from {versions[0].begins}", page=first.page)]
        return [unknown(f"the oldest version of {self.cite} on the site begins on {starts}, and its history names older law. The Revisor says that some old versions are missing. Look at the acts named at {self.link}", page=first.page)]

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        self._known()
        versions, _ = self._first_page
        needed = [v for v in versions if any(v.begins <= d and (not v.ends or d < v.ends) for d in days if d >= self.state.first)]
        # The last act of a version is the one that made it, so its first day is that of the version.
        self._starts: dict[str, str] = {}
        for v in needed:
            acts = self._of(v).acts
            if acts and acts[-1][2] == max(year for *_, year in acts) <= v.begins[:4]:
                self._starts.setdefault(acts[-1][0], v.begins)
        return {day: self._on(versions, day) for day in sorted(days)}

    def act_text(self, change: Change) -> str | None:
        return None  # the session laws come as one large file a year

    def stale(self, day: str) -> str:
        today = _law._today8()
        if today[:4] + "0828" <= day and today <= today[:4] + "1015":
            return f"most acts of {today[:4]} began on 28 August, and the Revisor asks for some time to work them in: one can be missing. Look at {SITE}recent.aspx"
        return ""

    # -- search

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """Sections whose headnote has all the words, those with the words side by side first."""
        words = re.findall(r"[\w'-]+", query)
        held = [(n, title) for n, title in _list(state, ACTIVE) if re.fullmatch(state.section, n) and all(re.search(rf"\b{re.escape(w)}", title, re.I) for w in words)]
        if not held:
            die(f"no headnote of a section of the Missouri statutes has all the words {query!r}. The text of the sections is not searched: try fewer or other words, or let a person search at {SITE}Home.aspx", EXIT_NOT_FOUND, tool=TOOL)
        held.sort(key=lambda row: flat(query).lower() not in row[1].lower())
        rows: dict[str, dict[str, str]] = {}
        for n, title in held:  # a number stands twice when two acts gave it two texts
            rows.setdefault(n, {"id": f"{state.code}/{n.partition('.')[0]}/{n}", "title": f"RSMo § {n}. {title}", "citation_url": f"{SITE}OneSection.aspx?section={n}"})
        return list(rows.values())
