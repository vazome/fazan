"""Law of Armenia from ARLIS, the site where the Ministry of Justice publishes acts: `fazan law am search|text|applicable`.

Each change makes a version of the whole act, and its page says from which day to which day it held. The last day of a version is the
first of the next. That is not enough: when a part of a change starts later, the site writes it into the version of that time and takes
its note away, so a version of October can show the words of January. An article that is the same in the version before was not
touched. For any other, the acts that changed it are read for days on which a part of them started. Armenian is the law.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from functools import cached_property
import json
import re
from typing import Any, Iterable
from urllib.parse import quote

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note

TOOL = "law"
SITE = "https://www.arlis.am/hy"
NOTE = note("ARLIS")
PACE_S = 2.0
IMAGE = "[IMAGE: see the page]"
NO_WORDS = "[no words on this date]"
MAX_WALK = 14  # versions opened to find the one of a day
MAX_ACTS = 6  # changing acts read for one question
LAWS = "1,3,5,7"  # constitution, constitutional laws, codes and laws, as the search of the site counts the kinds of acts
OPEN = "99991231"

_DOT = "[.\u2024]"
_NUMBER = rf"\d+(?:{_DOT}\d+)*"
_HEAD = re.compile(rf"\W*Հոդված\s*({_NUMBER})\s*{_DOT}?\s*")
_MADE_BY = re.compile(r"(\d\d)\.(\d\d)\.(?:\d\d)?(\d\d)\s*,?\s*(ՀՕ-\d+(?:-[Ա-Ֆ])?|N\s*\d+(?:-[Ա-Ֆ])?)")
# What the editors write between the words: "(3-րդ հոդվածը լրաց. 05.10.22 ՀՕ-360-Ն)", "(մասը գործել է մինչև ...)".
_EDITORS = re.compile(rf"\((?=[^()]*{_MADE_BY.pattern})[^()]*\)")
_GONE = re.compile(r"ուժը կորցրել|ուժը կորցրած|հանվել|հանված")
_STARTS = re.compile(r"ուժի մեջ\s*(?:է|են)\s*մտնում|մտնում\s*(?:է|են)\s*ուժի մեջ|ուժի մեջ\s*կմտն|գործում\s*(?:է|են)\s*մինչև|գործել\s*(?:է|են)\s*մինչև")
_EXCEPT = re.compile(r"բացառությամբ|բացի")
# "except article 5, which starts six months after": such a day is not worked out here
_LATER_BY = re.compile(r"(?:բացառությամբ|բացի)\b.*(?:(?:ամիս|տարի|օր)\w*\s+(?:հետո|անց)|ամսյա|-րդ օր|որդ օր)")
_CLOSING = re.compile(r"[Եե]զրափակիչ|[Աա]նցումային|ուժի մեջ մտնել", re.I)
_OWN_START = re.compile(rf"[Սս]ույն\s+(?:օրեն|որոշ|հրաման|կարգ)[^«»]{{0,500}}?(?:{_STARTS.pattern})")
_PLACE = re.compile(r"\s*,?\s*(?:մաս|կետ|պարբերություն)\b.*")
_BLOCKS = {"p", "div", "table", "tr", "li", "ul", "ol", "br", "hr", "center", "h1", "h2", "h3", "h4", "h5", "h6"}


def _tidy(text: str) -> str:
    return " ".join(re.sub("[\u200b\u00ad\ufeff]", "", text).split())


def _day8(day: str) -> str:
    found = re.search(r"(\d\d)\.(\d\d)\.(\d{4})", day)
    return "".join(reversed(found.groups())) if found else ""


def _iso(day: str) -> str:
    return _law._iso_date(day)


def _plain_number(number: str) -> str:
    return re.sub(_DOT, ".", number)


# ---------------- the words of a page ----------------


@dataclass
class Unit:
    """An article, or the words that stand outside the articles."""

    number: str  # "3.1", or "" outside the articles
    title: str = ""
    lines: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def block(self) -> str:
        return f"a{self.number}" if self.number else "text"

    @property
    def label(self) -> str:
        return f"Հոդված {self.number}" if self.number else "Text"

    @property
    def plain(self) -> str:
        return "\n".join(filter(None, [self.title, *self.lines]))

    @property
    def gone(self) -> bool:
        return not self.lines and any(_GONE.search(n) for n in self.notes)

    @cached_property
    def made_by(self) -> set[tuple[str, str]]:
        """The acts its notes name: (day as DDMMYY, number)."""
        return {_key(*m) for n in self.notes for m in _MADE_BY.findall(n)}

    @cached_property
    def waits(self) -> list[tuple[str, str]]:
        """[(day, note)] of the parts that a note says start, or end, on a day."""
        return [(day, n) for n in self.notes if _STARTS.search(n) for day in _law.dates_in(n)]


def _key(day: str, month: str, year: str, number: str) -> tuple[str, str]:
    return day + month + year, re.sub(r"\s", "", number)


@dataclass
class _Line:
    text: str
    middle: bool = False  # a heading of a chapter: in the middle of the page and bold
    head: str = ""  # the number of the article that begins here
    title: str = ""


def _inside(node: Any) -> str:
    if not isinstance(node.tag, str) or node.tag in ("script", "style"):
        return ""
    if node.tag == "img":
        return "" if (node.get("width") or "99").isdigit() and int(node.get("width") or 99) < 30 or "21507" in (node.get("alt") or "") else f" {IMAGE} "  # small signs beside a heading
    words = (node.text or "") + "".join(_inside(c) + (c.tail or "") for c in node)
    if node.tag == "sup" and re.fullmatch(r"\s*\d+\s*", words):
        return f".{words.strip()}"
    return f"\n{words}\n" if node.tag in _BLOCKS else words


def _bold(node: Any) -> str:
    return _tidy("".join(_inside(b) for b in node.xpath(".//strong[not(ancestor::strong) and not(ancestor::b)]|.//b[not(ancestor::strong) and not(ancestor::b)]")))


def _paragraph(node: Any) -> Iterable[_Line]:
    bold = _bold(node)
    middle = (node.get("align") or "").lower() == "center" or "center" in (node.get("style") or "").lower()
    for part in _inside(node).split("\n"):
        text = _tidy(part)
        if not text:
            continue
        found = _HEAD.match(text)
        if found and not re.match(r"\W*«", text):  # an act that changes others prints the new articles between « and »
            whole = _HEAD.match(bold)
            title = _tidy(bold[whole.end() :]) if whole else ""
            rest = _tidy(text[found.end() :])
            title = title if title and rest.startswith(title) else ""
            yield _Line(rest[len(title) :].strip(), False, _plain_number(found[1]), title)
        else:
            yield _Line(text, middle and bool(bold) and len(bold) >= len(text) * 0.9)


def _read(node: Any) -> Iterable[_Line]:
    if not isinstance(node.tag, str):
        return
    if node.tag == "table":
        rows = [tr for tr in node.iter("tr") if next(tr.iterancestors("table")) is node]
        for tr in rows:
            cells = tr.xpath("./td|./th")
            words = [_tidy(_inside(c)) for c in cells]
            found = _HEAD.fullmatch(words[0]) if words else None
            if found:
                yield _Line("", False, _plain_number(found[1]), " ".join(filter(None, words[1:])))
            elif len(cells) == 1:
                yield from _read_all(cells[0])
            elif any(words):
                yield _Line(" | ".join(words))
        return
    if any(c.tag in ("table", "p", "div") for c in node.iterdescendants() if isinstance(c.tag, str)):
        yield from _read_all(node)
    else:
        yield from _paragraph(node)


def _read_all(node: Any) -> Iterable[_Line]:
    loose = node.text or ""
    for child in node:
        if isinstance(child.tag, str) and (child.tag in _BLOCKS or any(c.tag in _BLOCKS - {"br"} for c in child.iterdescendants() if isinstance(c.tag, str))):
            yield from (_Line(t) for t in map(_tidy, loose.split("\n")) if t)
            loose = ""
            yield from _read(child)
        else:
            loose += _inside(child)
        loose += child.tail or ""
    yield from (_Line(t) for t in map(_tidy, loose.split("\n")) if t)


def units_of(body: Any) -> list[Unit]:
    out: list[Unit] = []
    now = Unit("")
    for line in _read_all(body):
        if line.head:
            now = Unit(line.head)
            out.append(now)
            now.title = _add(now, line.title)
        elif line.middle and now.number and not _EDITORS.search(line.text):  # the chapter of the articles that follow
            now = Unit("")
        elif now.number and re.match(r"(?:Հայաստանի\s+)?Հանրապետության\s*(?:նախագահ|վարչապետ)\s*(?:\||$)", line.text, re.I):  # who signed it
            now = Unit("")
        if (words := _add(now, line.text)) and not re.fullmatch(rf"{_NUMBER}{_DOT}?\)?", words):  # a number alone holds the place of words that wait
            now.lines.append(words)
            if not now.number and now not in out:
                out.append(now)
    return _joined(out)


def _add(unit: Unit, text: str) -> str:
    """The words of the law in a line. What the editors wrote goes to the notes."""
    unit.notes += [_tidy(m[0]) for m in _EDITORS.finditer(text)]
    return _tidy(_EDITORS.sub(" ", text))


def _joined(units: list[Unit]) -> list[Unit]:
    """The words outside the articles as one unit, in front."""
    loose = [u for u in units if not u.number]
    first = Unit("", "", [line for u in loose for line in u.lines], [n for u in loose for n in u.notes])
    return [*([first] if first.lines or first.notes else []), *(u for u in units if u.number)]


# ---------------- pages ----------------


@dataclass(frozen=True)
class Change:
    """A row in the history of an act: the act that changed it, and the version that came of it."""

    act: str
    made: str
    number: str
    version: str  # "" when the site has not worked it in yet

    @property
    def key(self) -> tuple[str, str]:
        return self.made[6:] + self.made[4:6] + self.made[2:4], re.sub(r"\s", "", self.number)

    @property
    def told(self) -> str:
        return f"{self.number} of {_iso(self.made)}"


@dataclass
class Page:
    """One version of an act."""

    shown: str  # its own number in the address
    act: str  # the number of the act as it was made, which all versions name
    fields: dict[str, str]
    title: str
    begins: str
    ends: str  # the first day on which it no longer held, or OPEN
    history: list[Change]  # the newest first
    rulings: list[tuple[str, str]]  # (address, words) of the decisions of the Constitutional Court
    units: list[Unit]
    url: str
    retrieved: str
    body: bytes

    @property
    def start(self) -> str:
        return _day8(self.fields.get("Ուժի մեջ մտնելու ամսաթիվ", ""))

    @property
    def made(self) -> str:
        return _day8(self.fields.get("Ընդունման ամսաթիվ", ""))

    @property
    def over(self) -> str:
        return _day8(self.fields.get("Ուժը կորցրել է", ""))

    @property
    def number(self) -> str:
        return self.fields.get("Համար", "")

    @property
    def stub(self) -> bool:
        """An act that was repealed gets a last version which holds only that note."""
        return not any(u.lines and u.number for u in self.units) and any(_GONE.search(n) for u in self.units for n in u.notes)

    def find(self, number: str) -> list[Unit]:
        return [u for u in self.units if u.number == number]


def _page(number: str, latest: bool = False) -> Page:
    url = f"{SITE}/acts/{number}{'/latest' if latest else ''}"
    status, body, headers, _ = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=PACE_S, tool=TOOL)
    if status == 404:
        die(f"ARLIS has no act with the number {number}. Find it with `fazan search --in am WORDS`", EXIT_NOT_FOUND, tool=TOOL)

    def broken(why: str) -> None:
        die(f"ARLIS gave no usable page for {url} ({why}); try again later, or open it in a browser. This does not say that the act does not exist", EXIT_UPSTREAM, tool=TOOL)

    if status != 200:
        broken(f"HTTP {status}")
    doc = _law._html_doc(body, headers) if b"</html>" in body[-300:].lower() else None
    if doc is None:
        broken("it is empty or cut off")
    text = next(iter(doc.xpath("//*[@id='act_body']")), None)
    labels = doc.xpath("//div[contains(@class, 'act-info__item')]")
    fields = {_tidy(i.xpath("string(./*[contains(@class, 'act-info__label')])")): _tidy(i.xpath("string(./*[contains(@class, 'act-info__value')])")) for i in labels}
    primary = [m[1] for a in doc.xpath("//a[contains(@class, 'act-changes-primary')]/@href") if (m := re.search(r"/acts/(\d+)", a))]
    span = re.search(r"\((\d\d\.\d\d\.\d{4})\s*-\s*(\d\d\.\d\d\.\d{4}|[^)]*)\)", fields.get("Կարգավիճակ", ""))
    if text is None or not primary:
        broken("it does not hold an act")
    if not span:
        broken("it does not say from which day to which day the text held")
    history = []
    tab = next(iter(doc.xpath("//div[contains(@class, 'act-changes-history__couples')]")), None)
    if tab is None:
        broken("the list of changes is missing")
    for row in tab.xpath("./div[contains(@class, 'act-changes-history__couple')]"):
        links = [(m[1], _tidy(a.text_content())) for a in row.xpath(".//a[contains(@class, 'act-link')]") if (m := re.search(r"/acts/(\d+)", a.get("href") or ""))]
        if not links or not _day8(links[0][1]):
            broken("a line in the list of changes cannot be read")
        history.append(Change(links[0][0], _day8(links[0][1]), links[0][1].partition(",")[2].strip(), links[1][0] if len(links) > 1 else ""))
    rulings = [(f"https://www.arlis.am{a.get('href')}", words) for a in doc.xpath("//a[contains(@href, '/acts/')]") if re.search(r"\bՍԴՈ-\d+", words := _tidy(a.getparent().text_content()))]
    title = _tidy(doc.xpath("string(//*[contains(@class, 'act-info__title')])"))
    return Page(number, primary[0], fields, title, _day8(span[1]), _day8(span[2]) or OPEN, history, list(dict(rulings).items()), units_of(text), url, headers.get(RETRIEVED_AT, ""), body)


@dataclass(frozen=True)
class Stages:
    """When an act that changed another one started: the days its closing article names, and whether something stayed open."""

    days: tuple[str, ...]
    open: bool
    rules: tuple[Unit, ...]
    page: Page

    @property
    def id(self) -> str:
        return f"am/{self.page.act}"


def _closing(page: Page) -> list[Unit]:
    """The parts of an act that say when it starts and what holds for older cases."""
    out = []
    for u in page.units:
        if u.number and (_CLOSING.search(u.title) or _OWN_START.search(" ".join(u.lines[:3]))):
            out.append(u)
        elif not u.number and (lines := [line for line in u.lines if _OWN_START.search(line) and "«" not in line[:3]]):
            out.append(Unit("", "", lines))
    return out


def stages(number: str) -> Stages:
    page = _page(number, latest=True)
    rules = _closing(page)
    said = [s for u in rules for line in u.lines for s in re.split(r"(?<=[:։])\s+", line) if _STARTS.search(s)]
    days = {d for s in said for d in _law.dates_in(s)}
    dateless = [s for s in said if not _law.dates_in(s)]
    return Stages(tuple(sorted(days | ({page.start} if page.start else set()))), not said or len(dateless) > 1 or any(_EXCEPT.search(s) for s in dateless) and not days or any(_LATER_BY.search(s) for s in said), tuple(rules), page)


# ---------------- an act on a day ----------------


@dataclass
class Act:
    now: Page
    pages: dict[str, Page] = field(default_factory=dict)
    read: dict[str, Stages] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return f"am/{self.now.act}"

    @property
    def title(self) -> str:
        return f"{self.now.title}{f' ({self.now.number})' if self.now.number else ''}"

    @cached_property
    def versions(self) -> list[tuple[str, Change | None]]:
        """The newest first. The last is the act as it was made."""
        return [*((c.version, c) for c in self.now.history if c.version), (self.now.act, None)]

    def page(self, number: str) -> Page:
        if number not in self.pages:
            page = _page(number)
            if page.act != self.now.act:
                die(f"ARLIS gave another act for {page.url}; try again later", EXIT_UPSTREAM, tool=TOOL)
            self.pages[number] = page
        return self.pages[number]

    def stages(self, number: str) -> Stages:
        if number not in self.read:
            self.read[number] = stages(number)
        return self.read[number]

    def at(self, day: str) -> int | None:
        """The place of the version of a day in the list, None when no version says that it held on it."""
        n = next((i for i, (_, c) in enumerate(self.versions) if c is None or c.made <= day), 0)
        seen: set[int] = set()
        while 0 <= n < len(self.versions) and n not in seen and len(seen) < MAX_WALK:
            seen.add(n)
            page = self.page(self.versions[n][0])
            if page.begins <= day < page.ends:
                return n
            n += 1 if day < page.begins else -1
        return None

    def before(self, n: int) -> tuple[Page | None, list[Change]]:
        """(the version that held before this one, the changes made since then)."""
        changes = [c for _, c in self.versions[n : n + 1] if c]
        for number, change in self.versions[n + 1 : n + 1 + MAX_WALK]:
            page = self.page(number)
            if page.begins < page.ends:
                return page, changes
            changes += [change] if change else []
        return None, changes


def _act(number: str) -> Act:
    page = _page(number)
    return Act(page, {number: page})


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force or unknown
    unit: Unit | None = None
    marks: tuple[str, ...] = ()
    page: Page | None = None
    unread: tuple[str, ...] = ()  # why the words of the day are not known

    def printed(self, name: str) -> str:
        unit = self.unit or Unit(name)
        words = unit.lines or [NO_WORDS]
        return "\n".join([heading(f"{unit.block} — {unit.label}{f': {unit.title}' if unit.title else ''}", self.marks), *words, *(NOTE + n for n in unit.notes)])

    @property
    def words(self) -> str:
        return self.unit.plain if self.unit else ""


def _status(act: Act, day: str) -> tuple[int | None, str, str, str]:
    """(place of the version of the day, state, mark, why it is not known)."""
    now = act.now
    if now.over and now.over <= day:
        return None, "not_in_force", f"NOT IN FORCE on this date: the act lost its force on {now.over}", ""
    if now.start and day < now.start or not now.start and now.made and day < now.made:
        return None, "not_yet_in_force", f"NOT YET IN FORCE on this date: the act starts on {now.start or 'a day the site does not give'}", ""
    n = act.at(day)
    if n is None:
        return None, "unknown", "CHECK: no version of ARLIS holds for this date", f"no version of {act.id} on ARLIS says that it held on {_iso(day)}: look at its list of changes on {now.url}"
    if (page := act.page(act.versions[n][0])).stub:
        return None, "unknown", "CHECK: the words of this date are not on the page", f"the version of {act.id} for {_iso(day)} holds only the note that the act was repealed, and the act was still in force: read the version before it, from {now.url}"
    return n, "in_force", "", "" if page.units else f"the page {page.url} has no text that a program can read"


def _late(act: Act, n: int, unit: Unit | None, number: str, day: str) -> list[str]:
    """Why the words of a version may not be those of the day: a part of a change that started within its time."""
    page = act.page(act.versions[n][0])
    out = [f"by a note of the editors a part of it starts or ends on {_iso(d)}, which this version of {_iso(page.begins)} does not show: {told}" for d, told in (unit.waits if unit else []) if page.begins < d <= day and "գործել" not in told]
    past, changes = act.before(n)
    if past is None:
        return out
    old = next(iter(past.find(number)), None)
    if (old.plain if old else None) == (unit.plain if unit else None):
        return out
    named = (unit.made_by if unit else set()) - (old.made_by if old else set()) | {_key(*m) for _, told in (old.waits if old else []) for m in _MADE_BY.findall(told)}
    known = {c.key: c for c in act.now.history}
    asked = {c.act: c for c in [*changes, *(known[k] for k in named if k in known)]}
    if missing := [" ".join(k) for k in named if k not in known]:
        out.append(f"the acts {', '.join(missing)} changed it, and the list of changes on the page does not have them: look for the day they started")
    if len(asked) > MAX_ACTS:
        out.append(f"{len(asked)} acts changed it at once, more than are read here: look for the days they started on {page.url}")
        return out
    end = min(page.ends, str(int(_law._today8()) + 1))
    for c in asked.values():
        s = act.stages(c.act)
        if inside := [d for d in s.days if day < d < end]:
            out.append(f"a part of {c.told} ({s.id}) started on {', '.join(map(_iso, inside))}, and ARLIS writes such a part into the version it already has. So the words printed may be younger than {_iso(day)}: read {s.page.url}")
        elif s.open:
            out.append(f"{c.told} ({s.id}) changed it, and a program cannot read when each part of that act started: read its closing article on {s.page.url}")
    return out


def wording(act: Act, number: str, day: str) -> Wording:
    n, state, mark, unread = _status(act, day)
    if n is None:
        return Wording(state, None, (mark,), None, (unread,) if unread else ())
    page = act.page(act.versions[n][0])
    if unread:
        return Wording("unknown", None, ("CHECK: the words of this date could not be read",), page, (unread,))
    found = page.find(number)
    unit = found[0] if found else None
    late = _late(act, n, unit, number, day)
    if len(found) > 1:
        late.append(f"{act.id} has {len(found)} provisions with the number {number}: only the first is printed, look at {page.url}")
    if unit and IMAGE in unit.plain:
        late.append(f"it holds pictures that were not read: look at {page.url}")
    marks = ("CHECK: these may not be the words of this date",) if late else ()
    if unit is None or unit.gone:
        told = "repealed" if unit else "the act has no such provision in the version of this date"
        return Wording("unknown" if late else "not_in_force", unit, marks or (f"NOT IN FORCE on this date: {told}",), page, tuple(late))
    return Wording("in_force", unit, (*marks, f"text of the act since {page.begins}"), page, tuple(late))


def asked_number(article: str) -> str:
    """"Հոդված 3.1, 2-րդ մաս" as "3.1". "text" stands for the words outside the articles."""
    if article.strip().lower() == "text":
        return ""
    found = re.fullmatch(rf"(?:Հոդված|հոդված|Art(?:icle|\.)?)?\s*({_NUMBER})(?:-?(?:րդ|ին)(?:\s+հոդված\w*)?)?{_DOT}?", _PLACE.sub("", re.sub(r",.*", "", _tidy(article))), re.I)
    if not found:
        die(f"{article!r} is not an article: write 3.1, or \"text\" for an act without articles", EXIT_USAGE, tool=TOOL)
    return _plain_number(found[1])


def _absent(act: Act, number: str, found: Iterable[Wording]) -> None:
    """Ends the run when no version that was read has the provision."""
    found = list(found)
    if any(w.unit or w.unread for w in found) or not any(w.page for w in found):
        return
    if any(p.find(number) for p in (act.page(v) for v, _ in act.versions[:1])):
        return  # it came later
    die(f"{act.id} ({act.title}) has no {f'article {number}' if number else 'text outside its articles'} in the versions of these dates: look at {act.now.url}", EXIT_NOT_FOUND, tool=TOOL)


def pending(act: Act, day: str) -> list[str]:
    """Acts that changed this one, had started on the day and made no version of it yet."""
    out = []
    for c in act.now.history:
        if not c.version and c.made <= day:
            s = act.stages(c.act)
            if not s.page.start or min(s.days) <= day:
                out.append(f"{c.told} ({s.id}, {s.page.url})")
    return out


def _ruled(act: Act, number: str) -> list[str]:
    """The decisions of the Constitutional Court on an article: the site prints words that the court struck down like all others."""
    held = dict(r for p in act.pages.values() for r in p.rulings) if number else {}  # the page of the act as it was made lists none
    return [
        f"the Constitutional Court ruled on this article: {words[:60].rstrip()} ({address}). Read what it decided"
        for address, words in held.items() if re.search(rf"(?<![\d.]){re.escape(number)}(?:-\w+)?(?:(?:,|\s+(?:եվ|և|եւ|ու|կամ))\s*[\d.]+(?:-\w+)?)*\s+հոդված", words.lower())
    ]


# ---------------- comparison ----------------


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    act = _request(a)
    if not a.article:
        die(f"which article? For example `fazan compare {act.id} 1`, or `fazan compare {act.id} text` for an act without articles", EXIT_USAGE, tool=TOOL)
    number = asked_number(a.article)
    found = {day: wording(act, number, day) for day in sorted(set(days.values()))}
    _absent(act, number, found.values())
    first, last = min(found), max(found)
    printed: dict[str, list[str]] = {}
    for day, w in found.items():
        printed.setdefault(w.printed(number), []).append(day)
    body: list[str] = []
    for words, same in printed.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name, d in days.items() if d == day), "", words, ""]
    gaps: dict[str, bool] = {f"{_iso(day)}: {why}": True for day, w in found.items() for why in w.unread}
    gaps |= {f"ARLIS has not worked this act in yet: {told}. Read it, with its rule on the start": True for told in pending(act, last)}

    recent = str(int(first) - applicable.RECENT)
    named = {k for w in found.values() if w.unit for k in w.unit.made_by}
    near = [c for c in act.now.history if c.key in named and recent < c.made <= last]
    rules: list[tuple[str, str, list[Unit]]] = []
    later = False
    for c in near[:MAX_ACTS]:
        s = act.stages(c.act)
        if s.rules:
            rules.append((s.id, f"{c.number}, {_iso(c.made)}", list(s.rules)))
            later = later or any(first < d for u in s.rules for d in applicable.rule_dates(" ".join(u.lines)))
        else:
            gaps[f"{c.told}, which changed the article, shows no closing rule that a program can read: open {s.page.url}"] = False
    if near[MAX_ACTS:]:
        gaps[f"these acts, which changed the article, were not read: {', '.join(f'{c.told} (am/{c.act})' for c in near[MAX_ACTS:])}"] = False
    if act.now.start > recent:
        newest = next((w.page for w in reversed(found.values()) if w.page), None)
        own = [u for u in _closing(newest) if u.number != number] if newest else []
        if own:
            rules.append((act.id, "closing rules of the act itself", own))
            later = later or any(first < d for u in own for d in applicable.rule_dates(" ".join(u.lines)))
    gaps |= dict.fromkeys(_ruled(act, number), False)
    shown = next((w.unit for w in reversed(found.values()) if w.unit), None) or Unit(number)
    at_end = found[last].page or act.now
    return applicable.Comparison(
        act=act.id,
        article=shown.label,
        title=f"{act.title}, {shown.label}",
        body=[*body, RULES, "", *(line for i, told, held in rules for line in (f"## {i}: {told}", "", *(part for u in held for part in (Wording("in_force", u).printed(""), ""))))],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({(w.state, w.words) for w in found.values()}) > 1 or later,
        changing_acts=[{"id": i, "rules": len(held)} for i, _, held in rules],
        gaps=gaps,
        source_url=at_end.url,
        citation_url=at_end.url,
        recent=[i for i, _, _ in rules if i != act.id],
        own={"official": True},
    )


# ---------------- commands ----------------


def _request(a: argparse.Namespace) -> Act:
    named = recognise(a.id)
    if named is None or named.source != "am":
        die(f"{a.id!r} is not an act of Armenia: write am/ and the number in its address on arlis.am, such as am/51. Find it with `fazan search --in am WORDS`", EXIT_USAGE, tool=TOOL)
    return _act(named.id.partition("/")[2])


def find_laws(query: str) -> list[dict[str, str]]:
    """Acts by the words of their title, laws first. When no law has them, other acts."""
    for kinds in (LAWS, ""):
        asked = json.dumps({"simple_text": query, "text_filter": "1", **({"act_type": kinds} if kinds else {})}, ensure_ascii=False)
        url = f"{SITE}/search/page/1?{quote(asked)}&order_by="
        # The script of the site sends these with the call, which answers 403 without them.
        asks = {"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"}
        status, body, _, _ = cached_get(url, headers=asks, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=PACE_S, tool=TOOL)
        try:
            page = json.loads(body)["html"] if status == 200 else ""
        except (ValueError, KeyError, TypeError):
            page = ""
        if "result_count" not in page:
            die(f"ARLIS gave no list of results (HTTP {status}); try again later. This does not say that no act has these words", EXIT_UPSTREAM, tool=TOOL)
        doc = _law._html_doc(f"<html><body>{page}</body></html>".encode(), {})
        rows = []
        for card in doc.xpath("//div[contains(concat(' ', @class, ' '), ' act-card ')]") if doc is not None else ():
            link = next((m[1] for h in card.xpath(".//a/@href") if (m := re.search(r"/acts/(\d+)", h))), "")
            words = {_tidy(i.xpath("string(./*[1])")).rstrip("`՝: "): _tidy(i.xpath("string(./*[2])")) for i in card.xpath(".//div[contains(@class, 'act-card__about-item')]")}
            title = _tidy(card.xpath("string(.//span[contains(@class, 'text-content')])"))
            made = _day8(words.get("Ընդունման ամսաթիվ", ""))
            if link and title:
                over = "Չի գործում" in words.get("Կարգավիճակ", "")
                told = ", ".join(filter(None, [words.get("Ակտի համար", ""), _iso(made) if made else ""]))
                rows.append({"id": f"am/{link}", "title": f"{title}{f' ({told})' if told else ''}", "citation_url": f"{SITE}/acts/{link}/latest", **({"vigencia_agotada": "S"} if over else {})})
        if rows:
            return sorted(rows, key=lambda r: "vigencia_agotada" in r)
    return []


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"No act on ARLIS has {a.query!r} in its title. The titles are Armenian", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def cmd_text(a: argparse.Namespace) -> None:
    act = _request(a)
    day = _law._check_date8(a.as_of, "--as-of") or _law._today8()
    number = asked_number(a.article) if a.article else ""
    if a.article:
        found = [wording(act, number, day)]
        _absent(act, number, found)
    else:
        n, state, mark, unread = _status(act, day)
        if n is None or unread:
            die(f"{act.id}: {unread or mark}", EXIT_UPSTREAM if unread else EXIT_NOT_FOUND, tool=TOOL)
        found = [wording(act, u, day) for u in dict.fromkeys(u.number for u in act.page(act.versions[n][0]).units)]
    page = next((w.page for w in found if w.page), None) or act.now
    state = found[0].state if a.article else "in_force"
    label = (found[0].unit or Unit(number)).label if a.article else ""
    gaps = list(dict.fromkeys(why if a.article else f"{w.unit.label if w.unit else 'Text'}: {why}" for w in found for why in w.unread))
    gaps += _ruled(act, number)
    missing = pending(act, day)
    for told in (*(f"NOT IN THIS TEXT: {m}" for m in missing), *gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {act.id}: {told}", tool=TOOL)
    title = f"{act.title}{f', {label}' if label else ''}"
    head = [f"# {title}", "", f"- **Act:** `{act.id}`", f"- **Citation URL:** {page.url}", f"- **Text of:** {_iso(day)}", f"- **Source:** {_law.CREDITS['am']}"]
    head += [f"- **WARNING, not in this text:** {m}" for m in missing] + [f"- **WARNING:** {g}" for g in gaps]
    write_artifact(
        a.out,
        safe_filename(f"{act.id}{f'_{Unit(number).block}' if a.article else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(w.printed(number) for w in found)]) + "\n",
        kind="law",
        source_url=page.url,
        retrieved_at=page.retrieved,
        source_bytes=page.body,
        citation_url=page.url,
        version_or_as_of=day,
        extra={"id": act.id, "jurisdiction": "am", "official": True, "article": label or None, "act_status": state, "gaps": gaps, "unmerged_changes": missing},
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("am", help="Law of Armenia from ARLIS, each act as it stood on a day").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find an act by Armenian words of its title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="An article, or a whole act, as it stood on a day")
    p.add_argument("id", help="am/51, or the address of the act on arlis.am")
    p.add_argument("--article", help='113 or 3.1; "text" for the words outside the articles')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the closing rules of the acts that changed the article", comparison)
    p.add_argument("id")
    p.add_argument("--article")
