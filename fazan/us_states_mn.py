"""Minnesota: the yearly editions of the statutes since 2008, and the session laws that tell when a change started.

An edition comes out in autumn and holds the changes of that year's session "in force or to be in force": one of 2024 prints words
that started on 1 January 2025, and not always with a note. So an edition proves the words of a day only when every act of its last
three years had started. The acts say so under each section ("EFFECTIVE DATE"); without that, section 645.02 of the statutes gives
1 August, or 1 July for an act that spends money. When a newer act had not started, the edition before is looked at in the same way.
The version list of a section names the editions that changed it, and whether an act or only the editors did.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from functools import cached_property
import json
import re
from typing import Any

from fazan import _law
from fazan._http import EXIT_UPSTREAM, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_table import State

SITE = "https://www.revisor.mn.gov"
SEARCH = "https://api.revisor.mn.gov/search-services/api/search"  # the address that the search page of the site itself asks
YOUNG = 2  # years before that of the day, whose acts can still wait for their first day
MAX_DATED = 6  # acts read to date the words of one edition
_ACT = re.compile(r"(?:(?P<special>\d*)Sp)?(?P<year>\d{4}) c (?P<number>\d+)")
_PART = re.compile(r"(?:art (?P<article>\d+))?(?: ?s (?P<sections>\d+[a-z]?(?:(?:-| to |, ?)\d+[a-z]?)*))?")
_DATE = r"[A-Z][a-z]+ \d{1,2}, \d{4}"
_PLAIN = re.compile(rf"(?:This (?:section|act|article)|(?:Sections?|Subdivisions?|Articles?) [^.;]*?) (?:is|are) effective (?:on )?(?P<when>the day following final enactment|{_DATE})(?P<rest>\b.*)")
# What makes a day less than plain: another day for a part, a day in the past, a condition, an end.
_LOOSE = re.compile(r"\beffective\b(?! date)|\bexcept|\bretroactiv|\bexpires?\b|\buntil\b|\bupon\b|\bwhichever\b|\blater of\b|\bcontingent\b|\bif\b|\bwhen\b|\bwaiver\b|\bapproval\b|\bcompl(?:y|iance)\b|\bfor (?:taxable|all)\b", re.I)
_CONDITION = re.compile(r"\bexpires?\b|\buntil\b|\bupon\b|\bwhichever\b|\blater of\b|\bcontingent\b|\bif\b|\bwhen\b|\bwaiver\b|\bapproval\b|\bcompl(?:y|iance)\b", re.I)
_BRACKET = re.compile(r"\[(?:Repealed|Renumbered|Expired|Obsolete|Never effective|Unnecessary|Superseded|Local|Temporary|Not in effect|Omitted)\b[^\]]*\]", re.I)

Pair = tuple[str, str]  # an act and one of its sections: ("2024-0-110", "7.1"), with 0 for an act without articles


@dataclass(frozen=True)
class Edition:
    """The section in the edition of a year."""

    year: int
    title: str
    lines: tuple[str, ...]  # empty when the edition prints only that it is gone
    gone: str  # "[Repealed, 2023 c 63 art 6 s 73]"
    notes: tuple[str, ...]
    acts: frozenset[Pair]
    page: Page

    @property
    def plain(self) -> str:
        return Wording("in_force", (), lines=self.lines).plain + self.gone

    @property
    def ends(self) -> str:
        """The day from which the section is repealed, when a note of the edition gives it."""
        for n in self.notes:
            if re.search(r"\b[Tt]his section (?:is|was) repealed\b", n) and (found := re.search(rf"\beffective ({_DATE})", n)):
                return us_dates(found[1])[0]
        return ""


@dataclass(frozen=True)
class Start:
    """When a section of an act took effect: surely not before `first`, surely by `last`. Both empty: its words do not settle it."""

    first: str
    last: str
    words: str = ""  # of the act
    counted: bool = False  # by section 645.02


def acts_in(history: str) -> frozenset[Pair]:
    """"2009 c 69 s 1,2; 2024 c 110 art 6 s 3; art 7 s 1" -> the acts with their sections."""
    out: set[Pair] = set()
    key = article = ""
    for part in re.split(r"[;\]\[]", history):
        part = flat(part)
        if act := _ACT.search(part):
            key, article = f"{act['year']}-{act['special'] or 1 if 'Sp' in act[0] else 0}-{act['number']}", "0"
            part = part[act.end() :].strip()
        if not key:
            continue
        found = _PART.match(part)
        article = found["article"] or article
        numbers = found["sections"] or ""
        if not numbers and (act or found["article"]):
            out.add((key, f"{article}.0"))
        for one in re.split(r", ?", numbers) if numbers else ():
            first, _, last = re.sub(r" to ", "-", one).partition("-")
            if last and first.isdigit() and last.isdigit() and int(first) < int(last) < int(first) + 200:
                out |= {(key, f"{article}.{n}") for n in range(int(first), int(last) + 1)}
            else:
                out |= {(key, f"{article}.{n}") for n in (first, last) if n}
    return frozenset(out)


def _words(e: Any) -> str:
    """The words of a part of a page, without what an act strikes out and the labels for reading aloud."""
    out = e.text or ""
    for c in e:
        name = c.tag.lower() if isinstance(c.tag, str) else ""
        if name in ("img", "svg"):
            out += " [IMAGE: see the page] "
        elif name in ("br", "p", "div", "h1", "h2", "td", "li"):
            out += f" {_words(c)} "
        elif name == "sup":
            out += f"^{flat(_words(c))}"
        elif name and name not in ("script", "style") and not re.search(r"\bsr-only\b|\bpermalink\b|\bdel\b", c.get("class") or "") and "line-through" not in (c.get("style") or ""):
            out += _words(c)
        out += c.tail or ""
    return out


def _lines(top: Any) -> list[str]:
    """A line for each paragraph, with the number and heading of its subdivision before the first."""
    out: list[str] = []
    held = ""

    def put(words: str, alone: bool = False) -> None:
        """A line. A heading waits for the words behind it, unless there are none."""
        nonlocal held
        if (words := flat(words)) or alone and held:
            out.append(f"{held} {words}".strip())
            held = ""

    def walk(e: Any) -> None:
        nonlocal held
        put(e.text or "")
        for c in e:
            name = c.tag.lower() if isinstance(c.tag, str) else ""
            if name == "h1" and "shn" in (c.get("class") or "") or "permalink" in (c.get("class") or ""):
                pass
            elif name in ("h1", "h2", "h3", "h4"):
                put("", alone=True)
                held = " ".join(filter(None, [flat(c.text or ""), *(flat(_words(x)) for x in c)]))
            elif name == "tr":
                put(" | ".join(flat(_words(cell)) for cell in c if cell.tag in ("td", "th")))
            elif name in ("p", "li", "pre"):
                put(_words(c))
            elif name in ("div", "table", "tbody", "thead", "tfoot", "ul", "ol", "center", "blockquote"):
                walk(c)
            elif name and name not in ("script", "style", "colgroup", "col"):
                put(_words(c))
            put(c.tail or "")

    walk(top)
    put("", alone=True)
    return out


class Act:
    """A session law as its page has it."""

    def __init__(self, key: str, page: Page, root: Any) -> None:
        self.key, self.page = key, page
        self.parts = {m[1].removesuffix(".0"): e for e in root.iter("div") if "bill_section" in (e.get("class") or "") and (m := re.fullmatch(r"laws\.(\d+\.\d+[a-z]?(?:\.\d+)*)", e.get("id") or ""))}
        told = flat(" ".join(_words(e) for e in root.iter("div") if e.get("id") == "actions"))
        signed = re.search(rf"(?:Signed by the governor|Became law without the governor.s signature|Filed with(?:out signature with)? the secretary of state|(?:Passed|Repassed)[^.]*?veto) ?({_DATE})", told, re.I)
        self.enacted = us_dates(signed[1])[0] if signed else ""
        # The files mark sections that spend money. Section 645.02 then gives 1 July for the act, or for these sections: not settled.
        self.spends = any("appropriations" in (e.get("class") or "") for e in self.parts.values()) or bool(re.search(r"\b(?:is|are) appropriated\b", " ".join(_words(e) for e in self.parts.values())))

    def said(self, part: str) -> list[tuple[str, str]]:
        """What the act says on the start of one of its sections: under the section itself, else in a section for several."""
        own = self.parts.get(part)
        if own is not None and (found := [flat(_words(e)) for e in own.iter("div") if e.get("class") == "sec_eff_date"]):
            return [(part, words) for words in found]
        article, _, number = part.partition(".")
        out = []
        for name, e in self.parts.items():
            words = flat(_words(e))
            if name == part or not re.match(r"(?:Section|Sec\.) \S+ (?:EFFECTIVE DATES?|APPLICATION|APPLICABILITY)\b", words):
                continue
            words = re.sub(r"^(?:Section|Sec\.) \S+ ", "", words)
            if name.partition(".")[0] == article and (_names(words, number) or re.search(r"\b[Tt]his (?:article|act)\b", words)) or re.search(rf"\b[Tt]his act (?:is|applies)\b|\b[Aa]rticles? [^.]*\b{article}\b", words):
                out.append((name, words))
        return out

    def start(self, part: str) -> Start:
        """When a section of the act took effect."""
        if not self.enacted or part not in self.parts:
            return Start("", "")
        after = _next(self.enacted)
        told = [words for _, words in self.said(part) if "effective" in words.lower()]
        if not told:
            august = _following(self.enacted, "0801")
            return Start(min(_following(self.enacted, "0701"), august) if self.spends else august, august, counted=True)
        whole = " / ".join(told)
        words = re.sub(r"^EFFECTIVE DATES?\.?(?:; APPLICATION\.?)?\s*", "", told[0])
        if len(told) == 1 and (plain := _PLAIN.match(words)) and not _LOOSE.search(plain["rest"]):
            day = (us_dates(plain["when"]) or [after])[0]
            return Start(day, max(day, after), whole)  # a day before the act became law reaches back: the days between are not settled
        days = us_dates(whole) + ([after] if "final enactment" in whole else [])
        if not days or _CONDITION.search(whole):
            return Start("", "", whole)
        return Start(min(days), max(*days, after), whole)


def _names(words: str, number: str) -> bool:
    """Whether "Sections 1, 2, and 6 to 19 are effective ..." speaks of a section."""
    if not number.isdigit():
        return False
    for listed in re.findall(r"\b[Ss]ections? ((?:\d+[a-z]?(?:, and |, | and | to )?)+)", words):
        for first, last in re.findall(r"(\d+)[a-z]?(?: to (\d+))?", listed):
            if int(first) <= int(number) <= int(last or first):
                return True
    return False


def _next(day: str) -> str:
    return (date.fromisoformat(_law._iso_date(day)) + timedelta(days=1)).strftime("%Y%m%d")


def _following(day: str, when: str) -> str:
    """The next 1 July or 1 August after a day."""
    return day[:4] + when if day < day[:4] + when else f"{int(day[:4]) + 1}{when}"


def _name(key: str) -> str:
    year, special, number = key.split("-")
    session = {"0": "", "1": "First Special Session, ", "2": "Second Special Session, "}.get(special, f"Special Session {special}, ")
    return f"Laws {year}, {session}chapter {number}"


class Section(Reader):
    def __init__(self, state: State, act: str, section: str) -> None:
        super().__init__(state, act, section)
        self.loaded: dict[int, Edition] = {}
        self.laws: dict[str, Act | None] = {}

    @property
    def law(self) -> str:
        return "Statutes"

    @property
    def link(self) -> str:
        return f"{SITE}/statutes/cite/{self.section}"

    # -- the editions

    @cached_property
    def versions(self) -> dict[int, bool]:
        """The editions that changed the section, oldest first, and whether the editors alone did it. Empty: there is no such section."""
        page = fetch(self.state, f"{self.link}/versions")
        if page.status == 404 and b"could not be found" in page.body:
            return {}
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        rows = [[flat(cell.text_content()) for cell in row.iter("td")] for row in root.iter("tr")] if root is not None else []
        out = {int(r[1]): not re.search("legislative action", r[-1], re.I) for r in rows if len(r) == 4 and re.fullmatch(r"\d{4}", r[1])}
        if not out or f"Section {self.section} Versions" not in flat(root.text_content()):
            self.broken(page, "no list of the versions of this section")
        return dict(sorted(out.items()))

    @property
    def newest(self) -> int:
        """The newest edition that is out: each section still there is in it, changed or not."""
        return max(self.versions)

    def edition(self, year: int) -> Edition:
        if year not in self.loaded:
            page = fetch(self.state, f"{SITE}/statutes/{year}/cite/{self.section}")
            root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
            top = next(iter(root.xpath("//div[@id='xtend']")), None) if root is not None else None
            if top is None or not any(flat(h.text_content()) == f"{year} Minnesota Statutes" for h in root.iter("h1")):
                self.broken(page, f"no edition of {year} of this section")
            self.loaded[year] = self._parsed(year, top, page)
        return self.loaded[year]

    def _parsed(self, year: int, top: Any, page: Page) -> Edition:
        notes = [x for x in (flat(_words(p)) for p in top.iterfind("p")) if x]
        history = [x for d in top.iterfind("div[@class='history']") for x in _lines(d)]
        stubs = top.xpath("./div[contains(concat(' ', @class, ' '), ' sr ')]")
        held = [d for d in top.iterfind("div[@class='section']") if d.get("id") == f"stat.{self.section}"]
        if stubs and not held:
            words = flat(_words(stubs[0]))
            if not words.startswith(self.section):
                self.broken(page, "another section")
            words = words.removeprefix(self.section).strip()
            return Edition(year, "", (), words, tuple(notes), acts_in(" ".join(_BRACKET.findall(words))), page)
        notes += [f"The number was used before: {flat(_words(s))}" for s in stubs]  # the line of the old section stands above the new one
        if len(held) != 1:
            self.broken(page, "no text of this section" if not held else "two texts with one number")
        title = flat(" ".join(_words(h) for h in held[0].iterfind("h1")))
        lines = _lines(held[0])
        if not title.startswith(self.section) or not lines:
            self.broken(page, "a section without words")
        acts = acts_in(" ; ".join(history).replace("History:", "")) | acts_in(";".join(x for line in lines for x in _BRACKET.findall(line)))
        return Edition(year, title.removeprefix(self.section).strip(" ."), tuple(lines), "", (*(f"History: {h.removeprefix('History:').strip()}" for h in history), *notes), acts, page)

    # -- the acts

    @staticmethod
    def _address(key: str) -> str:
        return f"{SITE}/laws/{key.replace('-', '/')}/"

    def _act(self, key: str) -> Act | None:
        if key not in self.laws:
            page = fetch(self.state, self._address(key))
            root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
            if page.status != 404 and (root is None or not re.search(rf"\bCHAPTER {key.rpartition('-')[2]}\b", root.text_content())):
                self.broken(page, "no text of this act")
            self.laws[key] = Act(key, page, root) if root is not None else None
        return self.laws[key]

    def _start(self, pair: Pair) -> Start:
        act = self._act(pair[0])
        return act.start(pair[1]) if act else Start("", "")

    def _changes(self, *editions: Edition) -> tuple[Change, ...]:
        out = {}
        for e in editions:
            for key, _ in e.acts:
                if int(key[:4]) >= int(self.state.first[:4]) - 1:
                    parts = [s for k, s in e.acts if k == key]
                    starts = {self.laws[key].start(s).last for s in parts} if self.laws.get(key) else {""}  # type: ignore[union-attr]
                    out[key] = Change(_name(key), re.sub(r"[ ,.]+", "-", _name(key)), key[:4], starts.pop() if len(starts) == 1 else "", self._address(key), self._address(key))
        return tuple(out.values())

    # -- a day

    def _on(self, day: str, today: str) -> Wording | None:
        """The section on a day. None: no edition of that time has it."""
        year, years = int(day[:4]), list(self.versions)
        about = f"{self.label}, {_law._iso_date(day)}"
        if day < self.state.first:
            return unknown(f"{about}: the editions read here prove no day before {_law._iso_date(self.state.first)}. The older ones are at {SITE}/statutes/archive")
        if year > self.newest and day != today:
            return unknown(f"{about}: the edition of {year} is not out, so nothing here shows whether an act of that year changed the section. Look at {SITE}/laws/{year}/0/", changes=self._changes(self.edition(self.newest)))
        fit = [y for y in years if y <= year]
        after = next((y for y in years if y == year + 1), None)
        late = {p for p in self.edition(after).acts if int(p[0][:4]) <= year} if after and not self.versions[after] else set()
        if not fit:
            if after and late and any(self._may_hold(p, day) for p in late):
                return unknown(f"{about}: an act of {year} made the section, and only the edition of {after} has it. Look at {self.link}", changes=self._changes(self.edition(after)))
            return None
        # A repeal with a later day is told by a note of the edition before it, also when another act moved that day.
        if (last := self.edition(fit[-1])).ends > day and after and self.edition(after).gone:
            late = set()
        if late := {p for p in late - last.acts if self._may_hold(p, day)}:
            return unknown(f"{about}: {_list(late)} came after the edition of {year} and can have held already. Compare {self._at(after)}", changes=self._changes(self.edition(after), last))
        for n, y in reversed(list(enumerate(fit))):
            e, before = self.edition(y), self.edition(fit[n - 1]) if n else None
            if w := self._try(e, before, day, about):
                return w
        first = self.edition(fit[0])
        if first.gone or fit[0] < int(self.state.first[:4]):
            return unknown(f"{about}: the oldest edition read here has a change that had not started, and what stood before it is not known. Look at {self.link}", changes=self._changes(first))
        return absent("not_yet_in_force", f"it starts on {min(filter(None, (self._start(p).first for p in first.acts if int(p[0][:4]) >= int(day[:4]) - YOUNG)))}", title=first.title, notes=first.notes, changes=self._changes(first), page=first.page)

    def _may_hold(self, pair: Pair, day: str) -> bool:
        s = self._start(pair)
        return not s.first or s.first <= day

    def _at(self, year: int) -> str:
        return f"{SITE}/statutes/{year}/cite/{self.section}"

    def _try(self, e: Edition, before: Edition | None, day: str, about: str) -> Wording | None:
        """The words of an edition for a day, or why they are not proven. None: its changes had not started, so look at the one before."""
        young = {p for p in e.acts if int(p[0][:4]) >= int(day[:4]) - YOUNG}
        new = e.acts - before.acts if before else e.acts
        changes = lambda: self._changes(*(x for x in (before, e) if x))  # noqa: E731
        look = f"Compare {self._at(before.year)} and {self._at(e.year)}" if before else f"Look at {self._at(e.year)}"
        if before and before.ends and (e.gone or e is before):
            if before.ends > day:
                return None
            return absent("not_in_force", f"repealed from {before.ends}", notes=(*before.notes, e.gone), changes=changes(), page=e.page)
        if len({k for k, _ in young}) > MAX_DATED:
            return unknown(f"{about}: {len({k for k, _ in young})} acts of three years changed the section, too many to date here. {look}", changes=changes())
        starts = {p: self._start(p) for p in sorted(young)}
        if open_ones := {p: s for p, s in starts.items() if not s.first or s.first <= day < s.last}:
            told = "; ".join(f"{_list({p})}" + (f" says {s.words[:300]!r}" if s.words else f", signed so that it started between {_law._iso_date(s.first)} and {_law._iso_date(s.last)}" if s.first else " has no plain day of its start that could be read") for p, s in list(open_ones.items())[:4])
            return unknown(f"{about}: the edition of {e.year} has a change whose start is not settled for this day: {told}. {look}", changes=changes())
        waits = {p for p, s in starts.items() if s.first > day}
        if waits:
            if waits & new and any(s.last <= day for p, s in starts.items() if p in new):
                return unknown(f"{about}: the changes that the edition of {e.year} brought started on different days, with this day between: {'; '.join(f'{_list({p})} from {_law._iso_date(s.last)}' for p, s in starts.items() if p in new)}. {look}", changes=changes())
            return None
        if before and not new and e.plain != before.plain and not self.versions[e.year]:
            return unknown(f"{about}: the editions of {before.year} and {e.year} do not have the same words, and the history names no act that changed them. {look}", changes=changes())
        return self._shown(e, before, day, about, starts)

    def _shown(self, e: Edition, before: Edition | None, day: str, about: str, starts: dict[Pair, Start]) -> Wording:
        more: dict[str, Any] = {"title": e.title, "notes": e.notes, "changes": self._changes(*(x for x in (before, e) if x)), "page": e.page}
        if e.ends and e.ends <= day:
            return absent("not_in_force", f"repealed from {e.ends}", **more)
        if e.gone:
            if not e.acts and e.year >= int(day[:4]):
                return unknown(f"{about}: the edition of {e.year} says only {e.gone!r}, without a day. Look at {self._at(e.year)}", changes=more["changes"])
            return absent("not_in_force", f"the edition of {e.year} has only {e.gone!r}", **{**more, "title": before.title if before else ""})
        told: dict[str, None] = {}
        for n in e.notes:
            if n.startswith(("History", "The number was used before")):
                continue
            days = us_dates(" ".join(re.findall(rf"\beffective ({_DATE})", n)))
            if re.search(r"\brepealed\b", n) and any(f"{e.year}0101" <= d <= day for d in days):
                return unknown(f"{about}: a note of the edition of {e.year} takes a part of the section out on a day that had come: {n[:400]!r}. Look at {self._at(e.year)}", changes=more["changes"])
            if not re.search(r"\brepealed\b", n) and any(d > day for d in days):
                return unknown(f"{about}: a note of the edition of {e.year} says that words in it start later: {n[:400]!r}. Look at {self._at(e.year)}", changes=more["changes"])
            told[f"{self.label}: the editors of the {e.year} edition add a note: {n[:500]!r}. Read it"] = None
        if counted := {p for p, s in starts.items() if s.counted}:
            told[f"{about}: {_list(counted)} does not give a day under the section. By section 645.02 of the statutes it started on {' and '.join(dict.fromkeys(_law._iso_date(starts[p].last) for p in counted))}, counted by program from the day it was signed"] = None
        if before and self.versions[e.year] and e.plain != before.plain and not e.acts - before.acts:
            told[f"{self.label}: the editors changed the words in the edition of {e.year}, and no act did. The edition before is at {self._at(before.year)}"] = None
        since = max((s.last for s in starts.values()), default="")
        return Wording("in_force", (f"in force since {since}" if since else f"text of the act since {day[:4]}0101",), lines=e.lines, open=tuple(told), **more)

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        if not self.versions:
            self.missing()
        today = _law._today8()
        found = {d: self._on(d, today) for d in days}
        return {d: [w or absent("not_yet_in_force", f"the section is not in the edition of {d[:4]}; the first with it is that of {min(self.versions)}")] for d, w in found.items()}

    def stale(self, day: str) -> str:
        if int(day[:4]) > self.newest:
            return f"the edition of {day[:4]} is not out: these are the words of the {self.newest} edition, and an act of {day[:4]} can already have changed them. Look at {SITE}/laws/{day[:4]}/0/"
        return ""

    # -- what the acts say

    def act_text(self, change: Change) -> str | None:
        """What an act says on the start of its changes to this section, and on whom they cover."""
        key = next(k for e in self.loaded.values() for k, _ in e.acts if self._address(k) == change.text)
        act = self._act(key)
        if act is None:
            return None
        parts = sorted({s for e in self.loaded.values() for k, s in e.acts if k == key})
        told = {(name, words): None for part in parts for name, words in act.said(part)}
        return "\n".join(f"{_part(name)}\t{words}" for name, words in told)

    def rules(self, words: str) -> tuple[list[tuple[str, str]], list[str]]:
        return [(number, said) for number, _, said in (line.partition("\t") for line in words.splitlines())], []

    # -- search

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """Sections with all the words, those with the words in their heading first."""
        words = query.strip('" ')
        year = int(_law._today8()[:4])
        for edition in (year, year - 1):  # the edition of this year is out in autumn
            page = fetch(state, SEARCH, json_body={
                "keywordFilter": {"filterType": "builder", "filter": [{"term": words, "type": "all"}]},
                "collections": [{"collection": "web", "collectionType": "statute", "filters": {"edition": {"filterType": "exact", "filter": edition}}}],
                "pagination": {"pageSize": 50, "pagePosition": 1},
                "sort": [{"orderBy": "hit_count", "order": "descending"}, {"orderBy": "sort_order", "order": "ascending"}],
            })
            try:
                rows = [(r["documentName"], flat(r["details"]["sectionTitle"]), flat(r["details"]["chapterTitle"]), r["hitCount"]) for r in json.loads(page.body)["results"] if r["details"]["type"] == "Section"] if page.status == 200 else None
            except (ValueError, KeyError, TypeError):
                rows = None
            if rows is None:
                die(f"the search of the Minnesota statutes gave no usable answer (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
            if rows:
                break
        asked = re.findall(r"\w+", words.lower())
        order = sorted((r for r in rows if re.fullmatch(state.section, r[0])), key=lambda r: (-sum(w[:-1] in r[1].lower() if len(w) > 4 else w in r[1].lower() for w in asked), -r[3]))
        return [{"id": f"{state.code}/{number}", "title": f"Minn. Stat. § {number}: {title.rstrip('.')} ({chapter})", "citation_url": f"{SITE}/statutes/cite/{number}"} for number, title, chapter, _ in order]


def _part(name: str) -> str:
    """"7.1" -> "1-of-article-7", the name of a section of an act without spaces."""
    article, _, number = name.partition(".")
    return number if article == "0" else f"{number}-of-article-{article}"


def _list(found: Any) -> str:
    return " and ".join(f"{_name(key)}, section {_part(part).replace('-', ' ')}" for key, part in sorted(found)[:5])
