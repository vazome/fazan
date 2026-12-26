"""Iowa: the yearly editions of the Iowa Code since 2011, and the acts that tell when a change started.

The site calls the edition of 2023 the law from 1 January to 31 December 2023. It was made in December 2022, and acts start on 1 July
unless they name a day (Iowa Code § 3.7): so an edition proves its 1 January only. An amendment that starts later than that stands in
a note, not in the words.
"""
from __future__ import annotations

from functools import cached_property
import re
from typing import Any
from urllib.parse import quote

from fazan import _law
from fazan._http import EXIT_UPSTREAM, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, fetch, flat, sections_of
from fazan.us_states_editions import Edition, Start, Text, Yearly, indent, layout, paragraphs
from fazan.us_states_table import State

SITE = "https://www.legis.iowa.gov"
_ACT = re.compile(r"\b(\d{4}|\d\d) Acts, ((?:\d\w+ Ex(?:tra)?\.?(?: Sess\.?)?, )?)ch (\d+)((?:, §+[\d, –-]+)?)")
_HISTORY = re.compile(r"\s*(?:\[(?:C|S|SS|R)\d|(?:\d{4}|\d\d) Acts, (?:\d\w+ Ex\w*|ch) )")
_GONE = re.compile(r"(?:Repealed|Reserved|Transferred|Expired|Omitted|Not codified|Stricken)\b")
_STAMP = r"[A-Z][a-z]{2} [A-Z][a-z]{2} +\d+ [\d:]+ \d{4}"
_CLAUSE = re.compile(r"(?:[A-Z][A-Z ,—–-]+\. )?This (?P<what>Act|division of this Act)(?:, being deemed of immediate importance,)? takes effect (?:on )?(?P<when>upon enactment|[A-Z][a-z]+ \d{1,2}, \d{4})\.")
_STARTS = re.compile(r"\btakes? effect\b|\bEFFECTIVE\b|\bis effective\b|\bare effective\b")
_CHANGES = re.compile(r"\b(?:is|are) (?:further |hereby )?(?:amended|repealed)\b|^NEW (?:SECTION|SUBSECTION|PARAGRAPH)\b|^CODE EDITOR(?:.S)? DIRECTIVES?\b")


def _numbers(listed: str) -> list[str]:
    """", §2, 5 – 7" -> 2, 5, 6, 7."""
    out: list[str] = []
    for first, last in re.findall(r"(\d+)(?:\s*[–-]\s*(\d+))?", listed):
        out += map(str, range(int(first), min(int(last or first), int(first) + 500) + 1))
    return out


class Act:
    """An act by its sections, each with its division."""

    def __init__(self, text: str) -> None:
        text = re.sub(rf"^\s*(?:{_STAMP}.*|CH\. ?\d+\s+\d+|\d+\s+CH\. ?\d+|.*\bCH\. ?\d+\s*)$", "", text, flags=re.M)
        signed = re.search(r"^\s*Approved ([A-Z][a-z]+ \d{1,2}, \d{4})", text, re.M)
        self.approved = us_dates(signed[1])[0] if signed else ""
        self.text = re.sub(r"^(\s*)Sec\. (\d+)\.", r"\1Section \2.", text[: signed.start()] if signed else text, flags=re.M)
        self.sections: list[tuple[str, str, str]] = []  # division, number, words
        division = ""
        for part in re.split(r"^\s*(DIVISION [IVXLC]+)\s*$", self.text, flags=re.M):
            if part.startswith("DIVISION "):
                division = part
            else:
                self.sections += [(division, n, words) for n, words in sections_of(part)]

    def of(self, section: str, numbers: tuple[str, ...]) -> list[tuple[str, str, str]]:
        """The sections that the history names and that change the section."""
        return [s for s in self.sections if s[1] in numbers and _CHANGES.search(s[2][:400]) and re.search(rf"(?<![\w.]){re.escape(section)}(?!\w|\.\d)", s[2])]


def start_of(act: Act, section: str, numbers: tuple[str, ...], year: int) -> Start:
    """The day on which an act changed a section."""
    mine = act.of(section, numbers)
    if not mine or not act.approved:
        return Start("", "", "its text could not be read for its day")
    days, counted = set(), False
    for division, _, _ in mine:
        found = set()
        for other, _, words in act.sections:
            if _CHANGES.search(words[:400]) or not _STARTS.search(words):
                continue
            clause = _CLAUSE.match(words)
            if clause and clause.end() == len(words):
                if clause["what"] == "Act" or other == division:
                    found.add(us_dates(clause["when"])[0] if clause["when"] != "upon enactment" else act.approved)
            elif other in ("", division) or section in words or re.search(r"\bdivisions?\b(?! of this Act takes)", words):
                return Start("", "", f"it says {words[:300]!r}")
        if len(found) > 1:
            return Start("", "", "it names more than one day")
        if not found:
            if act.approved >= f"{year}0701":
                return Start("", "", f"it was approved on {_law._iso_date(act.approved)} and names no day")
            found, counted = {f"{year}0701"}, True
        days.add(max(*found, act.approved))
    if len(days) > 1:
        return Start("", "", "its parts start on different days")
    day = days.pop()
    return Start(day, day, f"the act names no day, so it was taken to start on {_law._iso_date(day)} by Iowa Code § 3.7" if counted else "")


class Section(Yearly):
    @property
    def law(self) -> str:
        return "Code"

    @property
    def link(self) -> str:
        return f"{SITE}/docs/code/{self.newest}/{self.section}.pdf"

    @cached_property
    def newest(self) -> int:
        page = fetch(self.state, f"{SITE}/law/iowaCode")
        years = [int(y) for y in re.findall(rb"chapters\?title=\w+&(?:amp;)?year=(\d{4})", page.body)] if page.status == 200 else []
        if not years:
            self.unread(page, "no list of the titles of the Iowa Code")
        return max(years)

    def edition(self, year: int) -> Edition | None:
        page = fetch(self.state, f"{SITE}/docs/code/{year}/{self.section}.pdf")
        if page.status == 404:
            return None
        text = layout(page.body) if page.status == 200 else ""
        # Up to 2012 an edition of an even year is the one before with a supplement; that of 2011 does not name itself.
        named = re.search(rf"^\s*{_STAMP}\s.*?(?:Iowa Code (\d{{4}})( \+ Supplement)?, Section )?{re.escape(self.section)} \(", text, re.M)
        if not named or (int(named[1]) + bool(named[2]) if named[1] else 2011) != year:
            self.unread(page, f"no text of the edition of {year}")
        lines = [x for x in text.splitlines() if x.strip() and not re.match(rf"\s*(?:{_STAMP}\s|\d+\s{{3,}}.*§{re.escape(self.section)}\s*$|§{re.escape(self.section)}, .*\s{{3,}}\d+\s*$)", x)]
        if not lines or not re.match(rf"\s*{re.escape(self.section)} ", lines[0]):
            self.unread(page, "a page without the section")
        head = next((n for n, x in enumerate(lines) if x.rstrip().endswith(".")), 0) + 1
        title = flat(" ".join(lines[:head]))[len(self.section) :].strip(" .")
        end = next((n for n, x in enumerate(lines) if n >= head and _HISTORY.match(x)), len(lines))
        begins = lambda before, line, after: indent(line) > min(map(indent, lines))  # noqa: E731
        words, notes = paragraphs(lines[head:end], begins), paragraphs(lines[end:], begins)
        gone = _GONE.search(title) if not words else _GONE.match(words[0]) if len(words) == 1 and len(words[0]) < 200 else None
        if gone:
            why = (words or [title[gone.start() :]])[0].rstrip(".")
            texts, words = (Text(title, (), tuple(notes), gone=f"the edition says {why!r}"),), [title, *words]
        elif not words or not notes:
            self.unread(page, "a section without its words or its history")
        else:
            texts = (Text(title, tuple(words), tuple(notes)),)
        acts: dict[str, tuple[str, ...]] = {}
        for m in _ACT.finditer(" ".join([*(words if gone else ()), *(n for n in notes if _HISTORY.match(n) or _ACT.match(n))])):
            key = f"{m[1] if len(m[1]) == 4 else f'19{m[1]}'} Acts, {m[2]}ch {m[3]}"
            acts[key] = (*acts.get(key, ()), *_numbers(m[4]))
        return Edition(year, texts, acts, page)

    def change(self, key: str) -> Change:
        year, number = int(key[:4]), key.rpartition(" ")[2]
        page = f"{SITE}/docs/publications/iactc/{(year - 1843) // 2}.{2 - year % 2}/CH{number:0>4}.pdf" if "Ex" not in key else f"{SITE}/law/statutory/acts"
        return Change(key, key.replace(" Acts, ", "-Acts-").replace(", ", "-").replace(" ", "."), key[:4], "", page, page if "Ex" not in key and year >= 2005 else "")

    def _act(self, c: Change) -> Act | None:
        page = fetch(self.state, c.text)
        if page.status == 404:
            return None
        text = layout(page.body) if page.status == 200 else ""
        if not text and page.body.startswith(b"%PDF"):
            return None  # some files of older acts are damaged: the act is named with its address
        if not re.search(rf"^\s*CHAPTER {c.page[-8:-4].lstrip('0')}\s*$", text, re.M):
            self.unread(page, "no text of this act")
        return Act(text)

    def start(self, key: str, e: Edition) -> Start:
        c = self.change(key)
        act = self._act(c) if c.text else None
        return start_of(act, self.section, e.acts[key], int(c.made)) if act else Start("", "", f"its text could not be read for its day, see {c.page}")

    def act_text(self, change: Change) -> str | None:
        """The act without new sections of the Code, which are no rules on its start, and without the rules of divisions that do not
        touch the section: "this division applies to" would mislead there."""
        act = self._act(change)
        if act is None:
            return None
        mine = {d for d, _, words in act.sections if _CHANGES.search(words[:400]) and re.search(rf"(?<![\w.]){re.escape(self.section)}(?!\w|\.\d)", words)}
        return "\n".join(f"Section {n}. {words}" for d, n, words in act.sections if not words.startswith("NEW SECTION") and (not mine or d in mine or not d or self.section in words))

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        asked = f"{SITE}/publications/search?facet.pivot=l1,l2&fq=-status:Reserved&fq=current:%22true%22&tab=true&tc=true&fq=l1:%22law:1code%7CCode+of+Iowa%22&q={quote(query)}"
        page = fetch(state, asked)
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        if root is None or not root.xpath("//*[@id='searchResultsPane']"):
            die(f"the site of the Iowa Code gave no usable answer for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        return [row for hit in root.xpath("//div[@class='result-document']") if (row := _row(state, hit))]


def _row(state: State, hit: Any) -> dict[str, str] | None:
    number, title = hit.get("data-name") or "", flat("".join(hit.xpath("./div[starts-with(@class, 'result-title')]//text()[not(ancestor::div[@class='publication'])]")))
    if not re.fullmatch(state.section, number):
        return None
    name = title.removeprefix("Section ").removeprefix(number).strip(" .")
    return {"id": f"{state.code}/{number}", "title": f"Iowa Code § {number}: {name}", "citation_url": f"{SITE}/docs/code/{number}.pdf"}


