"""US federal statutes: the United States Code, for `fazan law us` with an id such as us/usc/29/207.

Today's words come from uscode.house.gov, which says up to which public law they go, and earlier ones from the yearly editions
on govinfo.gov, since 1994. Below each section stand its credits: every law that wrote or changed it, with the day it was
enacted. The words of an edition hold for a day when they show each of the credited laws that had started by then and none that
started later. When a law starts, and for which cases, stands in the notes: words in quotation marks there are law too, the
rest was written by the editors of the Code. Court rulings are not here.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import date, timedelta
import gzip
import json
import re
from typing import Any
from urllib.parse import unquote

from lxml import html as lxml_html

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info, now_iso, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note
from fazan.us import us_dates

TOOL = "law"
SITE = "https://uscode.house.gov/"
EDITIONS = "https://www.govinfo.gov/link/uscode/"
FIRST = 1994  # the first yearly edition on GovInfo
POSITIVE = {1, 3, 4, 5, 9, 10, 11, 13, 14, 17, 18, 23, 28, 31, 32, 35, 36, 37, 38, 39, 40, 41, 44, 46, 49, 51, 54}  # marked with * on the site
NOTE, OUR_NOTE = note("US Code"), note("Fazan")
COURTS = (
    "court rulings are not shown here: the US Code goes on printing a provision that a court has struck down or limited. "
    "Say in the answer whether you looked for rulings on this provision, and that federal regulations and state law were not compared here"
)
ADJUSTED = "amounts of money in this section are adjusted for inflation, and the text prints the old ones: look for the amount of the year in question in the Revenue Procedure or notice that the notes under the section name"
MAX_BACK = 6  # editions read for one day
MAX_LINKED = 3  # notes under other sections read for one comparison
_NAMES_DAY = 86400  # the table of popular names is large and changes slowly
REVISED = "R.S."  # the Revised Statutes, whose sections have no date of their own
_PL = re.compile(r"\bPub(?:lic|\.) L(?:aw|\.) (\d+-\d+)")
_WORDS = "one two three four five six seven eight nine ten".split()
_TENS = {"thirty": 30, "forty-five": 45, "sixty": 60, "ninety": 90, "one hundred and twenty": 120, "one hundred twenty": 120, "one hundred and eighty": 180, "one hundred eighty": 180}
_NUMBERS = {**{w: n for n, w in enumerate(_WORDS, 1)}, **_TENS}
_DELAY = re.compile(rf"\b(\d+|{'|'.join(sorted(_NUMBERS, key=len, reverse=True))})[ -](day|month|year)s?(?:[ -]period)? (?:after|following|from|beginning on)\b", re.I)
_ANCHOR = re.compile(r"[^.;]{0,30}?(?:\benactment\b(?: of this \w+)?(?: \[[^\]]*\])?|[A-Z][a-z]{2,8}\.? \d{1,2}, \d{4})")  # the day from which a delay runs
# "Oct. 1 of the first fiscal year beginning after Mar. 15, 2022", "the first day of the first calendar quarter beginning after ..."
_PERIOD = re.compile(
    r"(?:not effective until )?(?:Oct(?:ober|\.) 1|(?:the )?first day) of (?:the )?first (fiscal year|calendar quarter|calendar month|month|calendar year)"
    r"(?: that)? (?:begin\w*|start\w*|occur\w*)(?: on or)? after (?:the )?(?:date of (?:the )?enactment(?: of this \w+)?(?: \[[^\]]*\])?|([A-Z][a-z]{2,8}\.? \d{1,2}, \d{4}))", re.I,
)
# What makes a start depend on something that the note does not date.
_DEPENDS = re.compile(r"\b(?:first day of|first (?:month|calendar|fiscal)|upon|date on which|later of|earlier of|promulgat\w+|issuance|such time|proclamation|(?:days?|months?|years?)(?: period)? (?:after|following))\b", re.I)
_CASES = re.compile(r"\b(?:Effective|Applicab|Nonapplicab|Inapplicab|Savings|Transition|Retroactiv|Termination Dates?\b|Delay)", re.I)
_LINKED = re.compile(r"\bset out as (?:an?|notes?)\b.{0,110}?\bunder section ([\w-]+) of (?:this title|Title (\d+))", re.I)


def _get(url: str, ttl_s: int = _law.FRESH_S) -> tuple[int, bytes, str, str]:
    status, body, headers, address = cached_get(url, timeout=120.0, ttl_s=ttl_s, min_interval_s=1.0, tool=TOOL)
    return status, body, address, headers[RETRIEVED_AT]


def _failed(address: str, status: int, why: str = "no usable answer") -> Any:
    die(f"{address} gave {why} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)


def _flat(text: str) -> str:
    """One line, with the plain hyphen that both sites are compared by in numbers of laws and sections."""
    return " ".join(text.replace("\u2060", "").replace("\ufeff", "").split())


def _hyphens(text: str) -> str:
    return re.sub(r"(?<=\w)[–‑](?=\w)", "-", text)


# ---------------- a page of the Code ----------------


@dataclass(frozen=True)
class Entry:
    """One note under a section: what the editors say, then the words of a law that they quote."""

    title: str
    lead: str
    quoted: tuple[str, ...]
    place: str = ""  # the section it stands under, when that is another one

    @property
    def laws(self) -> set[str]:
        return set(_PL.findall(_hyphens(self.lead)))

    @property
    def subject(self) -> set[str]:
        """The laws whose start the note tells, without those it only cites: "Pub. L. 100-649, as amended by Pub. L. 101-647, provided that"."""
        lead = _hyphens(self.lead)
        if first := re.match(r"(?:Section [\w()]+ of )?Pub\. L\. (\d+-\d+)", lead):
            return {first[1]}
        return set(_PL.findall(re.split(r"\b(?:effective|applicable|deemed|see|to (?:be|take|cease|apply))\b", lead)[0])) or self.laws

    @property
    def text(self) -> str:
        return " ".join((self.lead, *self.quoted))


@dataclass
class Page:
    """A section as one edition of the Code prints it, or as the site prints it today."""

    name: str
    url: str
    retrieved: str
    body: bytes
    through: str  # the last day whose laws are in it
    last_law: tuple[int, int] = (0, 0)  # and, for today's text, the last public law
    without: frozenset[tuple[int, int]] = frozenset()  # earlier laws that it leaves out
    head: str = ""
    lines: list[str] = field(default_factory=list)
    remarks: list[str] = field(default_factory=list)  # footnotes of the editors
    credit: str = ""
    coming: list[Entry] = field(default_factory=list)  # changes that the text does not show yet
    notes: list[Entry] = field(default_factory=list)

    @property
    def gone(self) -> str:
        """Why no words stand here: Repealed, Omitted, Transferred, Renumbered or Reserved. "" for a section with words."""
        found = re.search(r"\b(Repealed|Omitted|Transferred|Renumbered|Reserved|Vacant)\b", self.head)
        return "" if self.lines else found[1] if found else "Empty"

    @property
    def laws(self) -> dict[str, str]:
        """Each law named in the credits -> the day it was enacted. A law without a public law number goes by that day."""
        return dict(_credited(self.credit or (self.head if self.gone == "Repealed" else "")))

    @property
    def ahead(self) -> dict[str, list[Entry]]:
        """The laws whose change the text does not show yet, or whose words end later, with the notes that say so."""
        return {law: [e for e in self.coming if law in e.laws] for x in self.coming for law in x.laws}


def _credited(credit: str) -> list[tuple[str, str]]:
    out = []
    for part in _hyphens(credit).split(";"):
        part = re.split(r"\bas added\b", part)[-1]  # "act of 1938, § 18D, as added Pub. L. 117-328": the section is no older than that law
        if days := [(m.start(), us_dates(m[0])[0]) for m in re.finditer(r"\b[A-Z][a-z]{2,8}\.? \d{1,2}, \d{4}\b", part) if us_dates(m[0])]:
            before = _PL.findall(part[: days[0][0]]) or re.findall(r"^[^,]*, \d{4}, Pub\. L\. (\d+-\d+)", part[days[0][0]:])
            out.append((before[-1] if before else days[0][1], days[0][1]))
    return out or [(REVISED, "18740622")] * bool(re.search(r"\bR\. ?S\. ", credit))


def _words(e: Any) -> str:
    """The words of an element on one line, without the marks of footnotes."""
    out = e.text or ""
    for child in e:
        name = child.tag if isinstance(child.tag, str) else ""
        if name == "img":
            out += f"[IMAGE {(child.get('src') or '').rpartition('/')[2]}: see the page]"
        elif name == "sup" and (child.xpath(".//a[starts-with(@href, '#')]") or child.get("data-footnote")):
            pass
        elif name in ("sup", "br"):
            out += ("^" if name == "sup" and (child.text_content() or "").strip() else " ") + _words(child)
        elif name:
            out += _words(child)
        out += child.tail or ""
    return out


def _table(e: Any) -> list[str]:
    return [row for tr in e.iter("tr") if (row := " | ".join(_flat(_words(c)) for c in tr if c.tag in ("td", "th"))).strip(" |")]


def _entries(title: str, paragraphs: list[str]) -> list[Entry]:
    """The notes under one heading. A quotation of several paragraphs opens each of them with a quotation mark."""
    out: list[tuple[list[str], list[str]]] = []
    inside = False
    for words in paragraphs:
        inside = inside or words.startswith(("“", '"'))
        if inside:
            if not out:
                out.append(([], []))
            out[-1][1].append(words)
            inside = not re.search(r"[”\"](?:\s*\[[^\]]*\])?\.?$", words)
        else:
            out.append(([words], []))
    return [Entry(title, " ".join(lead), tuple(quoted)) for lead, quoted in out]


def _read(page: Page, root: Any, govinfo: bool) -> Page:
    """Both sites print the same parts in the same order; GovInfo names them in comments, the other by its classes."""
    part, title = "", ""
    held: list[str] = []
    blocks: list[tuple[str, list[str], bool]] = []  # (heading, paragraphs, whether it tells of a change to come)

    def close() -> None:
        nonlocal held
        if held:
            blocks.append((title, held, ahead))
        held = []

    ahead = False
    marks = {(m[0].text_content() or "").strip() for p in root.xpath(".//p[starts-with(@class, 'footnote')]") if (m := p.xpath("./sup"))}
    for sup in root.iter("sup"):  # the mark of a footnote, which one of the sites does not always link
        before = (p.tail if (p := sup.getprevious()) is not None else sup.getparent().text) or ""
        if (sup.text or "").strip() in marks and not re.search(r"\d$", before):
            sup.set("data-footnote", "1")
    for e in root.iter():
        if not isinstance(e.tag, str):
            if govinfo and (told := re.search(r"field-(start|end):([\w-]+)", e.text or "")):
                if told[2] in ("statute", "sourcecredit", "notes", "repealsummary"):
                    part = told[2] if told[1] == "start" else ""
            continue
        kind = e.get("class") or ""
        if e.tag == "div" and "statutory-body-container" in kind:
            part = "statute"
        elif e.tag == "div" and "note-block" in kind:
            part = "notes"
        if e.tag not in ("h3", "h4", "p", "table") or any(a.tag == "table" for a in e.iterancestors()):
            continue
        words = _flat(_words(e)) if e.tag != "table" else ""
        if e.tag == "h3":
            page.head = page.head or words
        elif kind.startswith("footnote"):
            page.remarks.append(words)
        elif kind.startswith("source-credit"):
            page.credit = words
        elif part == "statute" and "note-head" not in kind:
            page.lines += _table(e) if e.tag == "table" else [words] if words else []
        elif part in ("notes", "repealsummary") or "note" in kind:
            if e.tag == "h4":
                close()
                title, ahead = words, "futureamend" in kind
            else:
                ahead = ahead or "prospective-amendment" in kind or "futureamend" in kind
                held += _table(e) if e.tag == "table" else [words] if words else []
    close()
    for name, paragraphs, coming in blocks:
        (page.coming if coming and re.match(r"(?:Amendment|Repeal|Termination|Addition|Enactment|Renumbering|Transfer)", name) else page.notes).extend(_entries(name, paragraphs))
    if not page.head:
        _failed(page.url, 200, "a page without a section")
    return page


def _law_number(text: str) -> tuple[int, int]:
    congress, _, number = text.partition("-")
    return int(congress), int(number)


def _today_page(title: str, section: str) -> Page | None:
    """The section as the site prints it now. None: the site has no page for it."""
    status, body, address, retrieved = _get(f"{SITE}us/usc/t{title}/s{section}/")
    if status == 404 and b"Page Not Found" in body:
        return None
    root = _law._html_doc(body, {"content-type": "text/html; charset=utf-8"}) if status == 200 else None
    told = root.xpath("//span[@class='lawsInEffect']") if root is not None else []
    said = _flat(told[0].text_content()) if told else ""
    through = re.search(r"through Public Law (\d+-\d+) \(([^)]+)\)(.*)", said)
    if not through or not us_dates(through[2]):
        _failed(address, status)
    page = Page("today", address, retrieved, body, us_dates(through[2])[0], _law_number(through[1]), frozenset(map(_law_number, re.findall(r"\b\d+-\d+\b", through[3]))))
    return _read(page, root.xpath("//div[@id='content-width']")[0], govinfo=False)


def _edition(title: str, section: str, year: int) -> Page | None:
    """The section in the edition of a year. None: GovInfo finds none, because the edition or the section is not there."""
    status, body, address, retrieved = _get(f"{EDITIONS}{title}/{section}?year={year}&link-type=html")
    if status == 400 and b"No Results Found" in body:
        return None
    root = lxml_html.document_fromstring(body.decode("utf-8", "replace")) if status == 200 and body.strip() else None
    marked = re.search(rb"documentid:(\S+).*?currentthrough:(\d{8})", body)
    if root is None or not marked or not re.search(rf"USCODE-{year}-title{title}\b", address):
        _failed(address, status)
    if not marked[1].decode().startswith(f"{title}_"):
        _failed(address, status, f"another section ({marked[1].decode()})")
    return _read(Page(f"the {year} edition", address, retrieved, body, marked[2].decode()), root, govinfo=True)


def _order(section: str) -> tuple[Any, ...]:
    """Sections in the order of the Code: 78, 78a, 78a-1, 78aa."""
    return tuple((0, int(p), "") if p.isdigit() else (1, len(p), p.lower()) if p.isalpha() else (-1, 0, "") for p in re.findall(r"\d+|[A-Za-z]+|-", section))


def _group(title: str, section: str) -> str:
    """The first section of a repealed or omitted group, such as 1412 for "§§ 1412 to 1416", that holds this one. "" when none does."""
    status, body, address, _ = _get(f"{SITE}jump-to.json.gz")
    try:
        rows = [r for r in next(iter(json.loads(gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body).values())) if str(r["title"]) == title] if status == 200 else None
        if rows is None:
            _failed(address, status)
        return next((_hyphens(r["section"]) for r in rows for last in r["aliases"] if _order(_hyphens(r["section"])) <= _order(section) <= _order(_hyphens(last))), "")
    except (ValueError, KeyError, TypeError, OSError, StopIteration):
        _failed(address, status)


# ---------------- when a law starts ----------------


def _after(day: str, count: int, unit: str) -> str:
    start = date.fromisoformat(_law._iso_date(day))
    if unit == "day":
        return (start + timedelta(days=count)).strftime("%Y%m%d")
    months = start.month - 1 + count * (12 if unit == "year" else 1)
    year, month = start.year + months // 12, months % 12 + 1
    for last in range(start.day, 27, -1):
        try:
            return date(year, month, last).strftime("%Y%m%d")
        except ValueError:
            continue
    return date(year, month, start.day).strftime("%Y%m%d")


def _next(day: str, period: str) -> str:
    """The first day of the next month, quarter, year or fiscal year, which begins on 1 October."""
    starts = {"fiscal year": (10,), "calendar year": (1,), "calendar quarter": (1, 4, 7, 10)}.get(period, range(1, 13))
    year = int(day[:4])
    return min(d for y in (year, year + 1) for m in starts if (d := f"{y}{m:02d}01") > day)


@dataclass(frozen=True)
class Start:
    """What the notes say of the start of one law in one section."""

    enacted: str
    days: tuple[str, ...] = ()  # those they name, or that follow from a delay
    at_once: bool = False
    unclear: bool = False
    silent: bool = False
    ends: tuple[str, ...] = ()  # when what the law wrote stops again

    def on(self, day: str) -> str:
        """started, later, partly (some of its dates are still to come), or unclear."""
        if self.enacted > day:
            return "later"
        ahead = [d for d in self.days if d > day]
        if ahead:
            return "later" if len(ahead) == len(self.days) and not self.at_once and not self.unclear else "partly"
        return "unclear" if self.unclear else "started"

    @property
    def last(self) -> str:
        return max((self.enacted, *self.days))


def _spares(e: Entry) -> bool:
    """Whether a note keeps some people out of a rule that has started for the others: "Delayed Application of Law to ...". """
    return e.title.startswith("Delayed Application")


def _is_about(e: Entry, law: str, enacted: str, created: bool) -> bool:
    if not re.search(r"\b(?:Effective|Termination Date|Applicab|Delay)", e.title) or _spares(e):
        return False
    if law in e.subject:
        return True
    if created and re.match(r"Effective(?: and Termination)? Dates?\b(?! of)", e.title):
        return True
    return not e.laws and f"of {enacted[:4]} Amend" in e.title


def _start(entries: list[Entry], enacted: str) -> Start:
    if not entries:
        return Start(enacted, silent=True)
    days: set[str] = set()
    ends: set[str] = set()
    at_once = unclear = False
    for e in entries:
        # The day on which a cited law was enacted is no start.
        text = re.sub(r"(?:Pub\. L\. [\d-]+|\bact)[^;“\"]*?, [A-Z][a-z]+\.? \d{1,2}, \d{4}, \d+ Stat\. [\d, -]+", " ", _hyphens(e.text))
        while period := _PERIOD.search(text):
            days.add(_next((us_dates(period[2] or "") or [enacted])[0], period[1].lower()))
            text = text[: period.start()] + text[period.end():]
        while delay := _DELAY.search(text):
            after = _ANCHOR.match(text, delay.end())
            count = int(delay[1]) if delay[1].isdigit() else _NUMBERS[delay[1].lower()]
            if after:
                days.add(_after((us_dates(after[0]) or [enacted])[0], count, delay[2].lower()))
            unclear |= not after
            text = text[: delay.start()] + text[after.end() if after else delay.end():]
        if re.search(r"\b(?:Terminat|Sunset|Expir)", e.title):  # a sentence such as "effective Sept. 30, 2032, the amendment is repealed" sets an end
            for sentence in re.split(r"(?<=[a-z)\]\d][.;]) (?=[A-Z“\"(])", text):
                if re.search(r"\b(?:repeal|terminat|expir|sunset|cease|until|before)", sentence, re.I):
                    ends |= set(us_dates(sentence))
                    text = text.replace(sentence, " ")
                    at_once = at_once or not us_dates(text)
        at_once |= enacted in us_dates(text) or bool(re.search(r"\b(?:on|after|before|as of|to)\b[^.;]{0,25} (?:date of (?:the )?)?enactment|\bas if (?:it had been )?included in", text))
        unclear |= bool(_DEPENDS.search(text))
        for told in re.finditer(r"(\bafter )?\b[A-Z][a-z]{2,8}\.? \d{1,2}, \d{4}\b", text):  # "years beginning after Dec. 31, 2025" is from 1 January
            days |= {_after(d, 1, "day") if told[1] and d != enacted else d for d in us_dates(told[0])}
    days.discard(enacted)
    return Start(enacted, tuple(sorted(days)), at_once, unclear or not days and not at_once, ends=tuple(sorted(ends)))


# ---------------- the wording on a day ----------------


@dataclass(frozen=True)
class Wording:
    state: str
    printed: str
    plain: str
    page: Page | None = None
    unread: str = ""  # why no edition shows this day


def _plain(lines: list[str]) -> str:
    """The words without what the two sites set differently: spaces, dashes and quotation marks."""
    return re.sub(r"[\s⁠]+", "", " ".join(lines)).translate(str.maketrans({"–": "-", "—": "-", "‑": "-", "“": '"', "”": '"', "’": "'", "‘": "'", "−": "-", "_": None}))


class Section:
    """One section of the Code: its pages, read when a day needs them."""

    def __init__(self, title: str, section: str) -> None:
        self.title, self.number = title, section
        self.act = f"us/usc/{title}"
        self.label = f"§ {section}"
        self.cited = f"{SITE}us/usc/t{title}/s{section}/"
        self.editions: dict[int, Page | None] = {}
        self.group = ""
        self.now = _today_page(title, section)
        if self.now is None and (first := _group(title, section)):
            self.group, self.now = first, _today_page(title, first)
            self.cited = f"{SITE}us/usc/t{title}/s{first}/"

    def edition(self, year: int) -> Page | None:
        if year not in self.editions:
            self.editions[year] = _edition(self.title, self.number, year)
        return self.editions[year]

    @property
    def pages(self) -> list[Page]:
        """Those read so far, newest first."""
        return [*([self.now] if self.now else []), *(p for _, p in sorted(self.editions.items(), reverse=True) if p)]

    def about(self, law: str, enacted: str) -> list[Entry]:
        """The notes on the start of a law, from the newest page that has any."""
        for page in self.pages:
            first = next(iter(page.laws), "") if page.gone != "Repealed" else ""
            if found := [e for e in page.notes if _is_about(e, law, enacted, law == first) or page.gone == "Repealed" and law in page.laws and "Effective Date of Repeal" in e.title]:
                return found
        return []

    def start(self, law: str, enacted: str) -> Start:
        return _start(self.about(law, enacted), enacted)

    def fits(self, page: Page, day: str) -> bool:
        """Whether the words of a page show every law that had started by a day, and none that started later."""
        laws, ahead, newer = page.laws, page.ahead, True
        if any(enacted > day or law not in ahead and self.start(law, enacted).on(day) == "later" for law, enacted in laws.items()):
            return False
        if any(d <= day for law, entries in ahead.items() for d in _start(entries, laws.get(law, "")).days):
            return False  # it should show by then what it still tells as a change to come
        for other in self.pages:
            newer = newer and other is not page
            if newer and any(law not in laws and enacted <= day and self.start(law, enacted).on(day) != "later" for law, enacted in other.laws.items()):
                return False
        return True

    def on(self, day: str) -> Wording:
        year, this_year = max(int(day[:4]), FIRST), int(_law._today8()[:4])
        candidates: list[Page] = []
        if self.now and day >= self.now.through:
            candidates.append(self.now)
        else:  # the first page that goes at least up to this day tells of the changes before and after it
            above = next((p for y in range(year, min(year + 3, this_year + 1)) if (p := self.edition(y)) and p.through >= day), None)
            if above or self.now:
                candidates.append(above or self.now)
        for back in range(1, MAX_BACK):
            if candidates and self.fits(candidates[-1], day):
                return self._shown(candidates[-1], day)
            if year - back < FIRST:
                break
            made = [enacted for p in self.pages if not p.gone for enacted in p.laws.values()]
            if made and min(made) > f"{year - back + 1}1231":
                break  # an older edition cannot have it
            if older := self.edition(year - back):
                candidates.append(older)
        return self._none(day)

    def _none(self, day: str) -> Wording:
        words = [p for p in self.pages if not p.gone]
        if words and (first := next(iter(words[-1].laws.items()), None)):
            start = self.start(*first)
            if first[1] > day or start.on(day) == "later":
                since = first[1] if first[1] > day else min(start.days)
                return self._without("not_yet_in_force", f"NOT YET IN FORCE on this date: {_told(first[0])} made it, {'enacted' if since == first[1] else 'with a start on'} {since}", notes=[f"{OUR_NOTE}when Congress enacts a title anew or moves a section, the same rule can have stood under another number before: read the notes on {self.cited}"])
        between = [f"{_told(law)} ({_law._iso_date(enacted)})" for law, enacted in {k: v for p in self.pages for k, v in p.laws.items()}.items() if abs(int(enacted[:4]) - int(day[:4])) <= 2]
        why = (
            f"no edition of the US Code shows {self.title} U.S.C. {self.number} as it stood on {_law._iso_date(day)}: "
            + (f"the editions on GovInfo begin with {FIRST}, and it was changed after that day and before them, by {', '.join(between) or 'the laws in its history'}. Look for a printed edition or the Statutes at Large" if words and int(day[:4]) < FIRST else f"it changed more than once around that day, by {', '.join(between)}. Read these laws on https://www.govinfo.gov/app/collection/plaw" if between else f"GovInfo has the editions since {FIRST}, and the words may have stood under another number. Read the notes on {self.cited}")
        )
        return self._without("unknown", "CHECK: no edition of the Code shows this day", why)

    def _without(self, state: str, mark: str, unread: str = "", page: Page | None = None, notes: list[str] | None = None) -> Wording:
        head = heading(f"{self.number} — {self.label}", [mark])
        return Wording(state, "\n".join([head, "[could not be read]" if state == "unknown" else "[no words on this date]", *(notes or [])]), state, page, unread)

    def _shown(self, page: Page, day: str) -> Wording:
        notes = [NOTE + e.text for e in page.notes if page.gone][:6]
        name = re.sub(r"^\[?§+\s*[^.]*\.\s*", "", page.head).strip("[] ")
        if page.gone == "Repealed":
            law, enacted = next(iter(page.laws.items()), ("", ""))
            start = self.start(law, enacted) if law else Start("")
            if not law or start.on(day) in ("partly", "unclear"):
                return self._without("unknown", f"CHECK: {name}; the day of the repeal is not certain", f"{self.label} was repealed, and from which day is not certain: {name}", page, notes)
            return self._without("not_in_force", f"NOT IN FORCE on this date: repealed by {_told(law)} from {start.last}", "", page, notes)
        if page.gone in ("Transferred", "Renumbered"):
            return self._without("not_in_force", f"NOT IN FORCE on this date under this number: {name}", "", page, [*notes, f"{OUR_NOTE}the words can still be law under another number: read the notes and compare that section"])
        if page.gone == "Reserved":
            return self._without("not_in_force", "NOT IN FORCE on this date: reserved, without a text", "", page, notes)
        if page.gone:
            return self._without("unknown", "CHECK: the Code leaves out the words", f"the US Code prints no words for {self.label} ({name or 'no reason given'}). That does not say that it was repealed: read the notes on {page.url}", page, notes)
        laws = page.laws
        starts = {law: self.start(law, enacted) for law, enacted in laws.items()}
        # A change that the text itself tells as one to come is an open point, and no doubt about the words that stand there.
        told = {law: {d for d in _start(entries, laws.get(law, "")).days} for law, entries in page.ahead.items()}
        partly = [_told(law) for law, s in starts.items() if s.on(day) == "partly" and not {d for d in s.days if d > day} <= told.get(law, set())]
        unclear = [_told(law) for law, s in starts.items() if s.on(day) == "unclear" and int(day) - int(s.enacted) < applicable.RECENT]
        clock = [_told(law) for law, s in starts.items() if any(page.through < d <= day for d in (*s.days, *s.ends))]
        marks = [f"in force since {max(max(d for d in (s.enacted, *s.days) if d <= day) for s in starts.values())}"] if starts else []
        if not starts:
            marks.append("CHECK: the Code prints no history of this section, so nothing proves the words of this date")
        if partly:
            marks.append(f"CHECK: part of these words may start after this date, or may have ended: see the notes on {', '.join(partly)}")
        if unclear:
            marks.append(f"CHECK: the notes give no certain day for the start of {', '.join(unclear)}")
        if clock:
            marks.append(f"CHECK: a date in the notes on {', '.join(clock)} passed after this text was made")
        body = [*page.lines, "", NOTE + "history: " + page.credit, *(NOTE + r for r in page.remarks), *(f"{NOTE}{e.title}: {e.text}" for e in page.coming)]
        body.append(f"{OUR_NOTE}printed in {page.name}, with the laws up to {_law._iso_date(page.through)}" if page is not self.now else f"{OUR_NOTE}printed on uscode.house.gov with the laws up to {_law._iso_date(page.through)}")
        if page is self.now and FIRST <= int(day[:4]) <= int(_law._today8()[:4]) - 3 and self.edition(int(day[:4])) is None:
            body.append(f"{OUR_NOTE}the edition of {day[:4]} has no section with this number. The history shows no change since, so the same words stood elsewhere: the notes on {self.cited} say where")
        return Wording("in_force", "\n".join([heading(f"{self.number} — {self.label}: {name}", marks), *body]), _plain(page.lines), page)

    # -- what the text of today does not hold yet

    def behind(self) -> tuple[list[str], list[str], str, dict[str, bool]]:
        """(laws that changed the section and are not in its text, new notes under it that are missing, the first day they can
        matter, the open point when the tables could not be read)."""
        page = self.now
        if page is None:
            return [], [], "", {}
        status, body, address, _ = _get(f"{SITE}classification/tables.html")
        cells = re.findall(r"<td>(.*?)</td>", body.decode("utf-8", "replace"), re.S) if status == 200 else []
        tables = [(m[1], re.search(r"\b(\d{4})\b", c), [_law_number(n) for n in re.findall(r"\b\d+-\d+\b", c.partition("Sorted")[0])]) for c in cells if (m := re.search(r'href="(tbl\d+cd_\w+\.html)"', c))]
        failed = {f"the tables of new laws on {SITE}classification/tables.html could not be read, so changes that the text of today leaves out are not known. Try again later": True}
        if not tables or not all(year and numbers for _, year, numbers in tables) or max(max(n) for _, _, n in tables) < page.last_law:
            return [], [], "", failed
        changed: dict[str, list[str]] = {}
        noted: dict[str, list[str]] = {}
        since = ""
        for name, year, numbers in tables:
            if max(numbers) <= page.last_law and not any(min(numbers) <= w <= max(numbers) for w in page.without):
                continue
            status, body, address, _ = _get(f"{SITE}classification/{name}")
            rows = re.findall(r"^(\d{1,2}A?) +(\S+) +(.*?) +(\d+-\d+)\b *(.*)$", re.sub(r"<[^>]+>", "", body.decode("utf-8", "replace")), re.M) if status == 200 else []
            if not rows:
                return [], [], "", failed
            for title, section, what, law, where in rows:
                if title == self.title and _hyphens(section) == self.number and (_law_number(law) > page.last_law or _law_number(law) in page.without):
                    kept = (noted if what.startswith(("nt", "prec")) else changed).setdefault(law, [])
                    kept += [part for part in re.findall(r"^\S.*?(?=  |$)", where) if part not in kept]
                    since = min(filter(None, (since, f"{year[1]}0101")))
        told = lambda found: [f"Pub. L. {law}{f', § {', '.join(at)}' if at else ''}: https://www.govinfo.gov/link/plaw/{law.replace('-', '/public/')}" for law, at in found.items()]  # noqa: E731
        return told(changed), told(noted), since, {}


def _told(law: str) -> str:
    return f"Pub. L. {law}" if "-" in law else "the Revised Statutes" if law == REVISED else f"the act of {_law._iso_date(law)}"


# ---------------- commands ----------------


def _named(a: argparse.Namespace) -> Section:
    found = recognise(a.id)
    title = found.id.rpartition("/")[2]
    said = " ".join((getattr(a, "article", None) or unquote(found.provision).strip("/")).split())
    number = re.sub(r"(?:\([^()]*\))+$", "", _hyphens(re.sub(r"^(?:§+|sections?|sec\.|s\.)\s*", "", said, flags=re.I))).strip()
    if not number:
        die(f"which section? A title of the US Code is too long to be read whole: write {found.id}/1, or find it with `fazan search --in us WORDS`", EXIT_USAGE, tool=TOOL)
    if not re.fullmatch(r"\d+[A-Za-z]*(?:-\d*[A-Za-z]*)*", number):
        die(f"{said!r} is not a section of the US Code: write 207, 78u-4 or 1395w-4", EXIT_USAGE, tool=TOOL)
    if not 1 <= int(title) <= 54:
        die(f"the US Code has no title {title}: they go from 1 to 54", EXIT_NOT_FOUND, tool=TOOL)
    return Section(title, number)


def _exists(s: Section, days: list[str]) -> None:
    """End with "not found" when neither the site nor an edition of one of these years has the section."""
    if s.now is None and not any(s.edition(max(int(d[:4]), FIRST)) for d in days):
        die(f"the US Code has no section {s.title} U.S.C. {s.number}, on uscode.house.gov or in the editions of these years on GovInfo. Laws that are not in the Code, and the rules of courts in its appendices, are not covered", EXIT_NOT_FOUND, tool=TOOL)


def _status(title: str) -> str:
    if int(title) in POSITIVE:
        return f"Congress has enacted title {title} itself: its text is legal evidence of the law (1 U.S.C. 204)"
    return f"title {title} was not enacted as such: its text is only prima facie evidence of the law, and the Statutes at Large count where they differ (1 U.S.C. 204)"


def _limits(page: Page | None, day: str, newest: bool = True) -> list[str]:
    """What the notes say that the words alone do not show. newest: this is the last day of the case, so changes to come are told too."""
    if page is None or page.gone:
        return []
    out = []
    for e in page.coming:
        start = _start([e], page.through)
        if (newest or start.unclear or any(d <= day for d in start.days)) and (e.laws or start.days):
            out.append(f"the text does not show a change that starts later or on a condition: {e.title}: {e.text[:400]}")
    if any(e.title.startswith("Inflation Adjusted") for e in (*page.notes, *page.coming)):
        out.append(ADJUSTED)
    out += [f"the editors report a ruling on this section: {e.text[:400]}" for e in page.notes if e.title.startswith(("Constitutionality", "Unconstitutional"))]
    return list({_plain([told]): told for told in out}.values())


def _beyond(s: Section, day: str) -> str:
    return (
        f"laws signed after {_law._iso_date(s.now.through)} are not in the text of {_law._iso_date(day)}, and no official list used here shows whether one changed {s.label}. "
        "Look for a newer law on https://www.congress.gov/public-laws, or say that you did not"
    )


def cmd_text(a: argparse.Namespace) -> None:
    today = _law._today8()
    day = _law._check_date8(a.as_of, "--as-of") or today
    if day > today:
        die(f"{_law._iso_date(day)} is still to come: the US Code shows past days only", EXIT_USAGE, tool=TOOL)
    s = _named(a)
    _exists(s, [day])
    w = s.on(day)
    if w.unread:
        die(w.unread, EXIT_UPSTREAM, tool=TOOL)
    page = w.page
    missing: list[str] | None = []
    told: list[str] = []
    if page is s.now and s.now and not page.gone or s.now and day >= s.now.through:
        changed, noted, since, unread = s.behind()
        late = day >= since if since else False
        missing = changed if late else []
        told += [f"NOT IN THIS TEXT: {m}" for m in missing] + [f"a new note belongs to this section, which can say to which cases a change applies: {n}" for n in noted if late] + list(unread)
        if unread:
            missing = None
        elif day > s.now.through:
            told.append(f"{_beyond(s, day)}. `fazan check` does not take this text for that day: use `fazan compare {s.act}/{s.number}`, where the open point can be told, or --as-of {s.now.through}")
            missing = missing or None
    told += _limits(page, day)
    if w.state != "in_force":
        told.append(re.search(r"\[(.*)\]", w.printed.splitlines()[0])[1])
    for line in (*told, COURTS):
        info(f"WARNING: {s.act}/{s.number}: {line}", tool=TOOL)
    head = [
        f"# {s.title} U.S.C. {s.number}", "", f"- **Act:** `{s.act}`", f"- **Citation URL:** {s.cited}", f"- **Text of:** {_law._iso_date(day)}", f"- **Source:** {_law.CREDITS['us']}",
        f"- **Status:** {_status(s.title)}", f"- **WARNING:** {COURTS}", *(f"- **WARNING:** {line}" for line in told), "", "---", "",
    ]
    write_artifact(
        a.out,
        safe_filename(f"{s.act}_{s.number}_asof_{day}.md"),
        "\n".join([*head, w.printed]) + "\n",
        kind="law",
        source_url=page.url if page else s.cited,
        retrieved_at=page.retrieved if page else now_iso(),
        source_bytes=page.body if page else None,
        citation_url=s.cited,
        version_or_as_of=day,
        extra={"id": s.act, "jurisdiction": "us", "official": True, "article": s.label, "act_status": w.state, "gaps": [COURTS, *told], "unmerged_changes": missing},
    )


def _follow(s: Section, entries: list[Entry], read: dict[tuple[str, str], Page | None]) -> list[Entry]:
    """The words of the law behind "see section 6 of Pub. L. 99-150, set out as a note under section 203 of this title"."""
    out = []
    for e in entries:
        if e.quoted or not (at := _LINKED.search(_hyphens(e.lead))):
            continue
        place = (at[2] or s.title, at[1])
        source = re.search(r"\bsee section (\w+)[\w()]* of (?:Pub\. L\. (\d+-\d+))", _hyphens(e.lead))
        if place not in read and len(read) >= MAX_LINKED or not source:
            continue
        if place not in read:
            read[place] = s.now if place == (s.title, s.number) else _today_page(*place)
        page = read[place]
        out += [Entry(n.title, n.lead, n.quoted, f"{place[0]} U.S.C. {place[1]}") for n in (page.notes if page else []) if n.quoted and source[2] in n.laws and re.search(rf"§+ ?{source[1]}\b", n.lead)]
    return list(dict.fromkeys(out))


def _rules(s: Section, first: str, last: str) -> tuple[list[str], list[dict[str, Any]], tuple[str, ...]]:
    """(the notes that say when the changes of the case start and for whom, the laws with how many rules, the days on which they start)."""
    laws = {law: day for p in reversed(s.pages) for law, day in p.laws.items()}
    recent = str(int(first) - applicable.RECENT)
    out: list[str] = []
    acts: list[dict[str, Any]] = []
    linked: dict[tuple[str, str], Page | None] = {}
    starts: list[str] = []
    for law, enacted in sorted(laws.items(), key=lambda x: x[1]):
        start = s.start(law, enacted)
        if enacted > last or start.last <= recent:
            continue
        entries = s.about(law, enacted)
        more = [e for p in s.pages for e in p.notes if law in e.subject and _CASES.search(e.title) and not re.search(r"Reporting|Advisory|Trust Territory", e.title)]
        entries = list(dict.fromkeys([*entries, *more]))
        # The same note, printed by both sites with other dashes and quotation marks.
        entries = list({_plain([e.title, e.text]): e for e in reversed(entries)}.values())[::-1]
        entries += _follow(s, entries, linked)
        starts += [*start.days, *(d for e in more if _spares(e) for d in _start([e], enacted).days)]
        name = f"PL-{law}" if "-" in law else f"act-{law}"
        rules = [e for e in entries if e.quoted]
        out += [f"## {name}: {_told(law)}, enacted {_law._iso_date(enacted)}", ""]
        for n, e in enumerate(rules, 1):
            where = f"note under {e.place or f'{s.title} U.S.C. {s.number}'}"
            out += [heading(f"{name}-{n} — {_told(law)}, {where}", []), *(re.sub(r"^[“\"]|[”\"]$", "", q) for q in e.quoted), f"{NOTE}{e.title}: {e.lead}", ""]
        out += [f"{NOTE}{e.title}: {e.lead}" for e in entries if not e.quoted]
        changes = [e.text for p in s.pages[:1] for e in p.notes if e.title == "Amendments" and law in _PL.findall(_hyphens(e.text))]
        out += [f"{NOTE}what it changed: {c}" for c in changes[:8]]
        if not entries:
            out.append(f"{OUR_NOTE}no note in the Code says when this change starts. A law that says nothing starts on the day it was enacted")
        out.append("")
        acts.append({"id": name, "rules": len(rules)})
    return out, acts, tuple(starts)


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    s = _named(a)
    today = days["today"]
    names = {day: [n for n, d in days.items() if d == day] for day in sorted(set(days.values()))}
    _exists(s, list(names))
    gaps: dict[str, bool] = {COURTS: False}
    found: dict[str, Wording] = {}
    for day in names:
        if day > today:
            gaps[f"{_law._iso_date(day)} is still to come: the words shown for it are those of today"] = True
        found[day] = s.on(min(day, today))
    first, last = min(names), max(names)
    # A page read for one day can tell more about another, so each day is asked again with all of them.
    found = {day: s.on(min(day, today)) for day in names}
    body: list[str] = []
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
    shown: dict[str, list[str]] = {}
    for words, same in by_words.items():
        lines = words.splitlines()
        w = found[same[0]]
        if w.state == "in_force":  # the two sites set the same words differently; print them in one way
            lines = [lines[0], *shown.setdefault(w.plain, w.page.lines), *lines[1 + len(w.page.lines):]]
        body += [*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", *lines, ""]
    silent: dict[str, str] = {}
    limits: set[str] = set()
    for day, w in found.items():
        if w.unread:
            gaps[w.unread] = True
        for limit in _limits(w.page, day, day == last):
            if _plain([limit]) not in limits:  # both sites print the same note
                gaps[limit] = False
                limits.add(_plain([limit]))
        for law, enacted in (w.page.laws if w.page and not w.page.gone else {}).items():
            start = s.start(law, enacted)
            if spared := [e.title for e in w.page.notes if _spares(e) and law in e.laws and _start([e], enacted).last > day]:
                gaps[f"for some people {s.label} started later than on {_law._iso_date(day)}: {'; '.join(spared)}. Read these notes under the rules"] = False
            if ending := [d for d in start.ends if d > day]:
                gaps[f"what {_told(law)} wrote here is to end or change on {', '.join(map(_law._iso_date, ending))}: read the notes"] = False
            if start.silent and int(day) - int(start.enacted) < applicable.RECENT:
                silent[law] = f"{_told(law)} ({_law._iso_date(start.enacted)})"
    if silent:
        gaps[f"no note in the US Code says when these changes start: {', '.join(silent.values())}. A law that says nothing starts on the day it was enacted, and the words are shown from that day: read the law if its start matters for your case"] = False
    notes = [_status(s.title)]
    if s.group:
        notes.append(f"the Code prints § {s.number} only within a group that begins with § {s.group}")
    if s.now is None:
        gaps[f"uscode.house.gov has no page for {s.title} U.S.C. {s.number} now, so what became of it is not known"] = True
    elif last > s.now.through or any(w.page is s.now for w in found.values()):
        changed, noted, since, unread = s.behind()
        gaps |= unread
        late = [day for day in names if since and day >= since]
        if late:
            when = ", ".join(map(_law._iso_date, late))
            gaps |= {f"NOT IN THE TEXT of {when}: {m}. Read what it changes and from which day": True for m in changed}  # incomplete: these words may not be the law of the day
            gaps |= {f"a new note under {s.label} is not shown here, and can say to which cases a change applies: {n}": False for n in noted}
        if last > s.now.through:
            gaps[_beyond(s, last)] = False
        notes.append(f"the text of today holds the laws up to Pub. L. {s.now.last_law[0]}-{s.now.last_law[1]} of {_law._iso_date(s.now.through)}")
    rules, acts, starts = _rules(s, first, last)
    head = next((w.page.head for w in reversed(found.values()) if w.page), "")
    return applicable.Comparison(
        act=s.act,
        article=s.label,
        title=f"{s.title} U.S.C.{': ' + re.sub(r'^[^.]*[.] *', '', head).strip('[] ')[:150] if head else ''}, {s.label}",
        body=[*body, RULES, "", *rules],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({(w.state, w.plain) for w in found.values()}) > 1,
        changing_acts=acts,
        gaps=gaps,
        source_url=next((w.page.url for w in reversed(found.values()) if w.page), s.cited),
        citation_url=s.cited,
        notes=notes,
        recent=[x["id"] for x in acts],
        rule_days=starts,
    )


# ---------------- search ----------------


def find_acts(query: str) -> list[dict[str, str]]:
    """Acts by the name people use, from the Popular Name Tool: where each one stands in the Code, and the sections beside the first."""
    status, body, address, _ = _get(f"{SITE}popularnames/popularnames.html", _NAMES_DAY)
    text = body.decode("utf-8", "replace") if status == 200 else ""
    held = re.findall(r"<p class='popular-name'>(.*?)</p>(.*?)(?=<p class='popular-name'>|\Z)", text, re.S)
    if not held:
        _failed(address, status)
    plain = lambda t: re.findall(r"\w+", t.lower().replace("'", "").replace("’", ""))  # noqa: E731
    small = {"the", "of", "and", "act", "for", "in", "to", "a", "on"}
    asked = [w for w in plain(query) if w not in small]
    rows: list[tuple[tuple[Any, ...], dict[str, str]]] = []
    for name, more in held if asked else []:
        name = _flat(lxml_html.fromstring(f"<p>{name}</p>").text_content())
        words = plain(name)
        at = re.search(r"usckey='(\d+):([\w–-]+)", more)
        if not at or not all(any(w.startswith(q) for w in words) for q in asked):
            continue
        section = _hyphens(at[2])
        rank = ("amendment" in name.lower(), sum(w not in small and not w.isdigit() for w in words), len(name))
        rows.append((rank, {"id": f"us/usc/{at[1]}/{section}", "title": f"{name}: begins at {at[1]} U.S.C. {section}" if "et seq" in more else f"{name}: {at[1]} U.S.C. {section}", "citation_url": f"{SITE}us/usc/t{at[1]}/s{section}/"}))
    acts = [row for _, row in sorted(rows, key=lambda r: r[0])]
    return [*acts[:1], *(_beside(acts[0]) if acts and "begins at" in acts[0]["title"] else []), *acts[1:]]


def _beside(row: dict[str, str]) -> list[dict[str, str]]:
    """The sections of the chapter in which an act begins."""
    title = row["id"].split("/")[2]
    status, body, *_ = _get(row["citation_url"])
    above = re.findall(r'<a href="\.\./([\w-]+\.html)">', body.decode("utf-8", "replace").partition("</nav>")[0]) if status == 200 else []
    if not above:
        return []
    status, body, *_ = _get(f"{SITE}us/usc/t{title}/{above[-1]}")
    found = re.findall(r'<td><a href="s([\w-]+)/">(.*?)</a></td>', body.decode("utf-8", "replace")) if status == 200 else []
    return [
        {"id": f"us/usc/{title}/{n}", "title": f"{title} U.S.C. {n}: {_flat(lxml_html.fromstring(f'<p>{name}</p>').text_content())}", "citation_url": f"{SITE}us/usc/t{title}/s{n}/"}
        for n, name in found if f"us/usc/{title}/{n}" != row["id"] and name.strip()
    ][:15]
