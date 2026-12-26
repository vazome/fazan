"""District of Columbia: the council's own XML of the code on GitHub, a snapshot for each day of publication since 18 October 2021.

A snapshot has the words of a day of publication, which comes days or weeks after a law took effect. The day a law took effect
stands in the notes of the file (`eff`, `app`). So a day of a case takes the last snapshot before it, unless a later one names a law
that already held then: in that case the later words are those of the day, if every change in them had started. What the files
leave open is told and blocks: an emergency act (90 days) or temporary act (225 days) that the words do not hold, a law that waited
for its money, words that changed without a law. The council asks programs not to read its site, and to take these files instead.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from functools import cached_property
import json
import re
from typing import Any
from urllib.parse import quote

from lxml import etree

from fazan import _law
from fazan._http import EXIT_UPSTREAM, die
from fazan.applicable import RECENT
from fazan.us import us_dates
from fazan.us_states import _REWRITES, _TELLS, TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_table import State

# Everything is read from these repositories of the council: this is why the records can call it official, whatever else GitHub holds.
FILES = "https://raw.githubusercontent.com/DCCouncil/"
CODE = f"{FILES}law-xml-codified/"
API = "https://api.github.com/repos/DCCouncil/law-xml-codified/"
SITE = "https://code.dccouncil.gov"  # for people only
KEPT_S = 400 * 86400  # a file under the number of its commit never changes
MAX_PAGES = 5
LAG = 60  # days in which the publisher works a law in; the slowest one seen took 41
LATE = 45
CHAPTERS = 3  # read for one search
TEMPORARY = {"Emergency Legislation": 90, "Temporary Legislation": 225}
_CODIFY = ("{https://code.dccouncil.us/schemas/codify}", "{https://code.dccouncil.us/schemas/codified}")
_GONE = re.compile(r"\[?(repealed|expired|omitted|reserved|transferred|recodified|renumbered|redesignated|deleted|vacant)\b[^;]{0,80}\]?\.?", re.I)
_WAITS = re.compile(r"\[?(not funded|unfunded|applicable\b[^;]{0,80})\]?\.?", re.I)
# A section on the start of its act. In a section with rules of its own, "this section shall apply as of" is about that section.
_ON_THE_ACT = re.compile(r"^(?:Applicability|Effective date|Sunset|Transition|Saving)|\b[Tt]his (?:act|title|subtitle)(?:, except [^,]{1,80},)? shall (?:apply|take effect)|\b[Ss]ections? \d[^.]{0,200}\bshall apply\b|\bamendments? made by\b")
_REST = re.compile(r"\bheld invalid, the remainder\b")  # in many acts, and no word of a ruling
_OWN = re.compile(r"\b(?:of|to|in) (?:this )?section\b", re.I)


def _after(day: str, days: int) -> str:
    return (date.fromisoformat(_law._iso_date(day)) + timedelta(days=days)).strftime("%Y%m%d")


def _day(said: str | None) -> str:
    return said.replace("-", "") if said and re.fullmatch(r"\d{4}-\d\d-\d\d", said) else ""


def _name(e: Any) -> str:
    return etree.QName(e).localname if isinstance(e.tag, str) else ""


def _xml(body: bytes) -> Any:
    try:
        return etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
    except (etree.XMLSyntaxError, ValueError):
        return None


def _ask(state: State, address: str, *, kept: bool = False, **how: Any) -> Page:
    """A question to GitHub, with its limit told as what it is."""
    page = fetch(state, address, ttl_s=KEPT_S if kept else _law.FRESH_S, fixed=kept, no_wait_429=True, **how)
    if page.status in (403, 429):
        die("GitHub's limit is reached: it answers 60 questions an hour without a login, from one address. Try again in an hour", EXIT_UPSTREAM, tool=TOOL)
    return page


def _json(page: Page) -> Any:
    try:
        return json.loads(page.body) if page.status == 200 else None
    except ValueError:
        return None


@dataclass(frozen=True)
class Head:
    """The newest snapshot of the whole code."""

    sha: str
    line: str  # the publication it belongs to. When the council makes its files anew, it begins another, with all older days in it
    seen: str  # the last day whose laws are worked in


def head_of(state: State) -> Head:
    page = _ask(state, f"{API}git/matching-refs/heads/publication/")
    try:
        refs = {r["ref"].rpartition("/")[2]: r["object"]["sha"] for r in _json(page) or []}
    except (KeyError, TypeError, AttributeError):
        refs = {}
    # The branch that GitHub shows first is an old line, which gets no new days.
    line = max((name for name in refs if re.fullmatch(r"\d{4}-\d\d-\d\d", name)), default="")
    if not line or not re.fullmatch(r"[0-9a-f]{40}", refs[line]):
        die(f"GitHub gave no list of the publications of the D.C. Code (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    top = _ask(state, f"{CODE}{refs[line]}/us/dc/council/code/index.xml", kept=True)
    root = _xml(top.body) if top.status == 200 else None
    seen = next((_day(e.get("through")) for e in root.iter("{*}recency")), "") if root is not None else ""
    if not seen:
        die(f"{top.url} does not say up to which day the code is worked in (HTTP {top.status})", EXIT_UPSTREAM, tool=TOOL)
    return Head(refs[line], line, seen)


@dataclass(frozen=True)
class Note:
    """A note of the publisher under a section, or a law that it lists there."""

    kind: str  # "History" for a law
    doc: str  # "D.C. Law 26-55"
    start: str  # the day from which it applies, "" when the file does not give one
    waits: bool  # a law without the money for it: it is listed, and the words do not hold it
    shown: bool  # of a law: its changes stand in the words
    text: str

    @property
    def end(self) -> str:
        """The last day of an emergency or temporary act. It can end sooner, when Congress or another act ends it."""
        days = re.search(r"\((\d{2,3})[ -]days?\)", self.text)
        return _after(self.start, int(days[1]) if days else TEMPORARY[self.kind]) if self.start else ""


def _notes(root: Any) -> tuple[Note, ...]:
    out = []
    for e in root.iterfind("{*}annotations/{*}annotation"):
        text = flat("".join(e.itertext()))
        said, app = e.get("eff"), e.get("app")
        kind = e.get("type") or ""
        waits = bool(app) and not _day(app)
        start = max(_day(said), _day(app)) if said or app else max(us_dates(text), default="") if kind in ("History", *TEMPORARY) else ""
        out.append(Note(kind, re.sub(r"^D\.C\. ?(Law|Act) ?", r"D.C. \1 ", flat(e.get("doc") or "")), "" if waits else start, waits, e.get("display") != "false", text))
    return tuple(out)


def _lines(root: Any) -> list[str]:
    """The words, a line for each paragraph, with the numbers of those above it that have no words of their own."""
    out: list[str] = []
    held = ""

    def inline(e: Any) -> str:
        """The words of an element. The rows of a table become lines of their own, parted by NUL."""
        words = e.text or ""
        for c in e:
            name = _name(c)
            if name and not c.tag.startswith(_CODIFY):
                if name == "tr":
                    words += "\0" + " | ".join(flat(inline(cell)) for cell in c) + "\0"
                elif name in ("img", "graphic", "figure"):
                    words += " [IMAGE: see the page] "
                elif name == "sup":
                    words += f"^{flat(inline(c))}"
                else:
                    words += f" {inline(c)} " if name in ("br", "p", "li") else inline(c)
            words += c.tail or ""
        return words

    def put(words: str) -> None:
        nonlocal held
        for line in filter(None, map(flat, words.split("\0"))):
            out.append(f"{held} {line}".strip())
            held = ""

    def walk(e: Any, top: bool) -> None:
        nonlocal held
        for c in e:
            name = _name(c)
            if not name or c.tag.startswith(_CODIFY) or name in ("annotations", "annotation", "reason", "prefix", "meta") or top and name in ("num", "heading"):
                continue
            if name == "num":
                held += flat(inline(c))
            elif name == "heading":
                held = f"{held} {flat(inline(c))}".strip()
            elif name in ("para", "include", "section", "container"):
                walk(c, False)
                if held:  # a number without words
                    out.append(held)
                    held = ""
            else:
                put(inline(c) if name in ("text", "aftertext") else f"{inline(c)}" or "[IMAGE: see the page]")

    walk(root, True)
    return out


@dataclass(frozen=True)
class Snapshot:
    """The file of a section as it was published on a day."""

    day: str
    title: str
    reason: str  # "Repealed", "Applicable February 9, 2027": why there are no words
    lines: tuple[str, ...]
    banner: str  # what the publisher says above the words when an emergency act is in them
    notes: tuple[Note, ...]
    page: Page
    there: bool = True

    @cached_property
    def words(self) -> str:
        return Wording("in_force" if self.there else "not_in_force", (), self.reason, self.lines).plain + self.reason

    @cached_property
    def temporary(self) -> tuple[Note, ...]:
        return tuple(n for n in self.notes if n.kind in TEMPORARY)

    @cached_property
    def short(self) -> set[str]:
        """The emergency and temporary acts."""
        return {n.doc for n in self.temporary} | {n.doc for n in self.laws if n.doc.startswith("D.C. Act")}

    @cached_property
    def laws(self) -> tuple[Note, ...]:
        return tuple(n for n in self.notes if n.kind == "History")

    @cached_property
    def held(self) -> set[str]:
        """The laws whose changes stand in the words."""
        return {n.doc for n in self.laws if n.shown and not n.waits}

    @cached_property
    def known(self) -> set[tuple[str, str]]:
        """What the snapshot knows of: laws with the day of their start, but of the short acts only those in the words."""
        return {(n.doc, n.start) for n in self.laws if not n.waits and (n.doc not in self.short or n.shown)}

    @cached_property
    def waiting(self) -> set[str]:
        return {n.doc for n in self.laws if n.waits}


def snapshot_of(day: str, page: Page) -> Snapshot | None:
    """None: no file of a section."""
    root = _xml(page.body)
    if root is None or _name(root) != "section":
        return None
    title = flat("".join(root.findtext("{*}heading") or "")).strip()
    lines = _lines(root)
    banner = lines.pop(0).strip("* ") if lines and re.match(r"\*?NOTE: This section includes amendments by", lines[0]) else ""
    reason = flat(root.findtext("{*}reason") or "")
    whole = " ".join(lines) or title
    if not reason and (_GONE.fullmatch(whole) or _WAITS.fullmatch(whole)):
        reason = whole.strip("[]. ")
    return Snapshot(day, title.rstrip("."), reason, tuple(lines), banner, _notes(root), page)


class Section(Reader):
    def __init__(self, state: State, act: str, section: str) -> None:
        super().__init__(state, act, section)
        self.loaded: dict[str, Snapshot] = {}

    @property
    def link(self) -> str:
        return f"{SITE}/us/dc/council/code/sections/{self.section}"

    @cached_property
    def head(self) -> Head:
        return head_of(self.state)

    @property
    def _path(self) -> str:
        return f"us/dc/council/code/titles/{self.act}/sections/{self.section.replace(':', '~')}.xml"

    def _commits(self) -> dict[str, str]:
        """The days on which the file of the section changed, oldest first, with their commits."""
        out: dict[str, str] = {}
        for n in range(1, MAX_PAGES + 1):
            page = _ask(self.state, f"{API}commits", kept=True, params={"sha": self.head.sha, "path": self._path, "per_page": 100, "page": n})
            rows = _json(page)
            try:
                found = [(re.match(r"(\d{4}-\d\d-\d\d)/", r["commit"]["message"])[1].replace("-", ""), r["sha"]) for r in rows]
            except (KeyError, TypeError):
                self.broken(page, "no usable list of publications")
            for day, sha in found:
                out.setdefault(day, sha)  # the newest comes first
            if len(found) < 100:
                return dict(sorted(out.items()))
        self.broken(page, "more publications of one section than can be read")
        raise AssertionError

    @cached_property
    def commits(self) -> dict[str, str]:
        found = self._commits()
        if not found and self.section[-1].isalpha():  # a few old sections have a capital: 11-1732A
            self.section = self.section[:-1] + self.section[-1].upper()
            found = self._commits()
        return found

    def at(self, day: str) -> Snapshot:
        if day not in self.loaded:
            page = _ask(self.state, f"{CODE}{self.commits[day]}/{quote(self._path, safe='/~')}", kept=True)
            found = Snapshot(day, "", "", (), "", (), page, there=False) if page.status == 404 else snapshot_of(day, page) if page.status == 200 else None
            if found is None or found.there and not found.lines and not found.reason:
                self.broken(page, "no text of this section")
            self.loaded[day] = found
        return self.loaded[day]

    # -- a day

    def _change(self, n: Note) -> Change:
        kind, _, number = n.doc.removeprefix("D.C. ").partition(" ")
        ours = n.doc.startswith("D.C. ") and re.fullmatch(r"\d+-\d+", number)
        folder = f"us/dc/council/periods/{number.partition('-')[0]}/{kind.lower()}s/{number}.xml"
        return Change(
            n.doc, re.sub(r"\s+", "-", n.doc), n.start, n.start,
            f"{SITE}/us/dc/council/{kind.lower()}s/{number}" if ours else self.link, f"{CODE}{self.head.sha}/{folder}" if ours else "",
        )

    def _changes(self, s: Snapshot, *more: Note) -> tuple[Change, ...]:
        told = {n.doc for n in s.notes if n.kind == "Applicability"}
        found = [n for n in s.laws if n.start and (n.shown or n.doc in told and n.doc not in s.short)]
        return tuple({n.doc: self._change(n) for n in (*found, *more) if n.doc and n.start}.values())

    def _open(self, day: str, why: str, s: Snapshot, *more: Note) -> Wording:
        return unknown(f"{self.label}, {_law._iso_date(day)}: {why}. Look at {self.link}", title=s.title, changes=self._changes(s, *more), notes=self._told(s, day), page=s.page)

    def _told(self, s: Snapshot, day: str) -> tuple[str, ...]:
        """The notes to print: the laws in a line, and those on whom and when a change reaches."""
        laws = dict.fromkeys(f"{n.doc}{f' ({_law._iso_date(n.start)})' if n.start else ' (waits for its money)' if n.waits else ''}" for n in s.laws if n.shown and n.doc)
        near = [n for n in s.temporary if n.start and n.start <= day and _after(n.end, 365) >= day]
        over = {n.doc for n in s.temporary if n.end < day}
        said = [n for n in s.notes if n.kind in ("Applicability", "Editor's Notes") and n.doc not in over and not _REST.search(n.text)]
        return (*([f"History: {'; '.join(laws)}"] if laws else []), *([s.banner] if s.banner else []), *dict.fromkeys(f"{n.kind}: {n.text}" for n in (*said, *near) if n.text))

    def _around(self, day: str) -> tuple[Snapshot, list[Snapshot]]:
        """(the snapshot a day begins with, the later ones that can know more of it: those published soon after, and the newest)."""
        days = list(self.commits)
        base = max((n for n, d in enumerate(days) if d <= day), default=0)
        soon = _after(day, LAG)
        later = [d for n, d in enumerate(days) if n > base and (n == base + 1 or d <= soon)]
        return self.at(days[base]), [self.at(d) for d in dict.fromkeys((*later, *days[-1:])) if d != days[base]]

    def _on(self, day: str) -> Wording:
        base, later = self._around(day)
        s, since = base, base.day
        if day < base.day:
            if early := self._before(day, base):
                return self._short(base, day, later) or early
            since = max(n.start for n in base.laws)
        newest = self.at(list(self.commits)[-1])
        last, passed, known, waiting = base, False, set(base.known), set(base.waiting)
        for k in later:
            # A law that waited for its money gets its old day back when the money is there. Its words are newer than that day.
            new = {(doc, start) for doc, start in k.known - known if start and start <= day and doc not in waiting}
            if k is newest and k.day > _after(day, LAG) and k is not later[0]:
                # Between the two stand files that were not read: a law is known by its name alone here.
                new = {(doc, start) for doc, start in new if doc not in {d for d, _ in known}}
                if new and k.words != s.words:
                    return self._open(day, f"the newest text names {_list(new)}, which already held then, and the texts of those months do not have it", s, *k.laws)
                break
            if k.words != last.words:
                if new:
                    ahead, lost, paid = {(d, x) for d, x in k.known - known if x > day}, self._still(last, k, day), waiting & k.held
                    if passed or ahead or lost or paid or k.day > _after(day, LAG):
                        why = (
                            "another change of the words came before" if passed else f"the same publication holds {_list(ahead)}" if ahead else f"it no longer has {_list(lost)}, which can still have held" if lost
                            else f"it also has {' and '.join(sorted(paid))}, which waited for its money until then" if paid else "that is too long after to be sure of the reason"
                        )
                        return self._open(day, f"{_list(new)} already held then and was published on {_law._iso_date(k.day)}, but {why}", s, *k.laws)
                    s, since = k, max(start for _, start in new)
                else:
                    explained = any(x > day for _, x in k.known - known) or self._still(last, k, day)
                    if not explained and (over := self._over(s, day)):
                        return over
                    if not explained and k.day <= _after(day, LAG):
                        return self._open(day, f"the words changed in the publication of {_law._iso_date(k.day)}, and no law of a plain day explains it. A law that waited for its money can have started before that day", s, *k.laws)
                    passed = True
            known |= k.known
            waiting |= k.waiting
            last = k
        return self._short(s, day, later) or self._shown(s, day, since, later)

    @staticmethod
    def _still(old: Snapshot, new: Snapshot, day: str) -> set[tuple[str, str]]:
        """The short acts in the words of one snapshot and not of the next, that can still have held on a day."""
        return {(n.doc, n.start) for n in old.laws if n.doc in old.short & old.held - new.held and n.start and _after(n.start, 225 if "Law" in n.doc else 90) >= day}

    def _over(self, s: Snapshot, day: str) -> Wording | None:
        """The answer for a day after the end of an emergency or temporary act that the words still hold."""
        if ended := [d for d in us_dates(s.banner) if d < day]:
            return self._open(day, f"the publisher says that an emergency or temporary act in the words ended on {_law._iso_date(ended[0])}, and the text without it was not published yet", s)
        return None

    def _before(self, day: str, first: Snapshot) -> Wording | None:
        """What the first snapshot of a section proves of a day before it. None: its words held already."""
        starts = [n.start for n in first.laws if n.doc not in first.short or n.shown]
        new = first.day > self.state.first  # the file was not in the first publication
        if new and (not starts or not all(starts) or min(starts) > day):
            if day >= self.state.first or starts and all(starts):
                return absent("not_yet_in_force", f"the code has it since {min(starts) if starts and all(starts) else first.day}", title=first.title, notes=self._told(first, day), changes=self._changes(first), page=first.page)
        if not starts or not all(starts) or max(starts) > day:
            told = f"the oldest text here is that of {_law._iso_date(first.day)}, and "
            return self._open(day, told + (f"laws changed the section or its notes up to {_law._iso_date(max(starts))}" if starts and all(starts) else "its history does not give the day of each change"), first)
        return None

    @staticmethod
    def _beside(s: Snapshot, day: str, later: list[Snapshot]) -> list[Note]:
        """The emergency and temporary acts of a day that the words do not hold."""
        return list(dict.fromkeys(n for one in (s, *later) for n in one.temporary if n.doc not in s.held and n.start and n.start <= day <= n.end))

    def _short(self, s: Snapshot, day: str, later: list[Snapshot]) -> Wording | None:
        """The answer for a day on which such an act changed this section itself."""
        for n in (acts := self._beside(s, day, later)):
            about = n.text.partition(", see")[0].replace("–", "-")
            if not about or _OWN.search(about) or re.search(rf"(?<![\w.-]){re.escape(self.section)}(?![\w-]|\.\d)", about):
                return self._open(day, f"{n.doc}, an emergency or temporary act that changed this section from {_law._iso_date(n.start)} until {_law._iso_date(n.end)} at the latest, is not in the words of the code. Read it at {self._change(n).page}", s, *acts)
        return None

    def _shown(self, s: Snapshot, day: str, since: str, later: list[Snapshot]) -> Wording:
        if over := self._over(s, day):
            return over
        told: dict[str, None] = {}
        for n in self._beside(s, day, later):
            told[f"{self.label}: a short act that held on {_law._iso_date(day)} stands beside the section, and its words are not here: {n.text[:400]!r}. Read it at {self._change(n).page}"] = None
        if s.banner:
            told[f"{self.label}, {_law._iso_date(day)}: the words hold an emergency or temporary act: {s.banner[:300]!r}. The permanent text of those days is at {self.link}(Perm)"] = None
        over = {n.doc for one in (s, *later) for n in one.temporary if n.end < day}
        when, back = {}, {}
        for n in (n for one in (s, *later) for n in one.notes if n.kind == "Applicability" and n.text and n.doc not in over):
            if day < n.start and any(d <= day for d in us_dates(n.text)):
                back[n.text] = None
            elif n in s.notes and (not n.start or n.start <= day and int(n.start) > int(day) - RECENT):
                when[n.text] = None
        about = f"{self.label}, {_law._iso_date(day)}"
        if back:
            told[f"{about}: a law that started later can reach back to this day. Read the notes: {' / '.join(back)[:900]!r}"] = None
        if when:
            told[f"{self.label}: the publisher notes when changes of the last three years apply. Read which fits the case, the newest last: {' / '.join(when)[-1500:]!r}"] = None
        if day < s.day and s.day == self.state.first:
            told[f"{self.label}, {_law._iso_date(day)}: the oldest text is that of {_law._iso_date(s.day)}. That it held before is taken from its history, which names no later change"] = None
        if day > self.head.seen:
            told[f"the code is worked in up to {_law._iso_date(self.head.seen)}. A law that started after that is not in it. Look at {self.link}"] = None
        more: dict[str, Any] = {"title": s.title, "notes": self._told(s, day), "changes": self._changes(s), "page": s.page, "open": tuple(told)}
        if not s.there:
            return absent("not_in_force", f"no longer in the code published on {s.day}", **more)
        if _WAITS.fullmatch(s.reason):
            if any(d <= day for d in us_dates(s.reason)):
                return self._open(day, f"the code of {_law._iso_date(s.day)} says only {s.reason!r}, and that day had come", s)
            return absent("not_yet_in_force", f"the code says {s.reason!r}", **more)
        if s.reason:
            return absent("not_in_force", f"the code says {s.reason!r}", **more)
        return Wording("in_force", (f"{'in force' if since != s.day else 'text of the act'} since {since}",), lines=s.lines, **more)

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        if not self.commits:
            self.missing()
        return {d: [self._on(d)] for d in days}

    def stale(self, day: str) -> str:
        return f"the code is worked in up to {_law._iso_date(self.head.seen)}, long before {_law._iso_date(day)}: changes since then are missing. Look at {self.link}" if day > _after(self.head.seen, LATE) else ""

    # -- the acts

    def act_text(self, change: Change) -> str | None:
        """The sections of an act that speak of its start and stand beside its change of this section. The council marks each change
        with the section of the code it goes to, so the rules on other parts of a large budget act are left out."""
        page = _ask(self.state, change.text, kept=True)
        if page.status == 404:
            return None
        root = _xml(page.body) if page.status == 200 else None
        if root is None or change.name not in (root.get("id") or ""):
            self.broken(page, "no text of this act")
        found = [e for e in root.iter("{*}section") if not any(_name(up) == "include" for up in e.iterancestors())]
        if not found:
            return None  # of the oldest acts the files have only the name
        return "\n".join(f"Section {number}. {words}" for number, words in _rules(root, found, self.section))

    def rules(self, words: str) -> tuple[list[tuple[str, str]], list[str]]:
        return re.findall(r"^Section (\S+)\. (.+)$", words, re.M), []

    # -- search

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """Chapters with the most of the words in their heading, and their sections that have them. The contents are those of the
        site, which the council keeps beside the code on GitHub."""
        words = [w for w in re.findall(r"[^\W_]+", query.lower()) if len(w) > 2 or w.isdigit()] or [query.lower()]
        line = head_of(state).line
        contents = f"{FILES}law-html-{line[:4]}/publication/{line}"

        def score(said: str) -> int:
            return sum(bool(re.search(rf"\b{re.escape(w[:-1] if len(w) > 4 and w.endswith('s') else w)}", said, re.I)) for w in words)

        def read(address: str) -> dict[str, Any]:
            page = _ask(state, contents + quote(address, safe="/"))
            held = _json(page)
            if not isinstance(held, dict) or not held.get("c"):
                die(f"GitHub gave no contents of the D.C. Code at {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
            return held

        def below(node: dict[str, Any], above: str) -> Any:
            for c in node.get("c") or []:
                if isinstance(c, dict) and c.get("et") in ("container", "section"):
                    yield above, c
                    if c["et"] == "container":
                        yield from below(c, f"{above}, {c['t']}" if above else str(c["t"]))

        nodes = [(score(f"{above} {c['t']}"), score(c["t"]), above, c) for above, c in below(read("/us/dc/council/code/index.json"), "") if c["et"] == "container" and "Title 99" not in above + c["t"]]
        best = sorted((x for x in nodes if x[1] and x[3].get("j")), key=lambda x: (-x[0], -x[1], len(x[3]["t"])))[:CHAPTERS]
        rows: list[tuple[int, dict[str, str]]] = []
        for _, _, above, chapter in best:
            for where, c in below(read(chapter["j"]), f"{above}, {chapter['t']}"):
                number = str(c.get("sc") or "").removeprefix("§").strip()
                if c["et"] == "section" and re.fullmatch(state.section, number, re.I):
                    title = flat(re.sub(r"^§+\s*\S+\s*", "", c["t"])).rstrip(".")
                    rows.append((0 if re.search(r"\[(?!Applic)[A-Z]", title) else score(f"{where} {title}") * 10 + score(title), {"id": f"{state.code}/{re.match(state.act_of_section, number)[0]}/{number}", "title": f"D.C. Code § {number}: {title} ({where})", "citation_url": f"{SITE}{c['p']}"}))
        return [row for _, row in sorted(rows, key=lambda r: -r[0])]


def _list(found: set[tuple[str, str]]) -> str:
    return " and ".join(f"{doc} (from {_law._iso_date(start)})" for doc, start in sorted(found, key=lambda x: (x[1], x[0]))[:4])


def _rules(root: Any, found: list[Any], section: str) -> list[tuple[str, str]]:
    def goes(e: Any) -> bool:
        """Whether a mark in it leads to the section of the code."""
        for x in e.iter():
            ours = isinstance(x.tag, str) and x.tag.startswith(_CODIFY)
            for k, v in x.items():
                if (k.startswith(_CODIFY) and k.endswith("}path") or ours and k == "path") and re.fullmatch(rf"§{re.escape(section)}(?:\|.*)?", v):
                    return True
        return False

    def whole(e: Any) -> str:
        parts = [flat("".join(e.findtext("{*}heading") or ""))] if e.find("{*}heading") is not None else []
        return flat(" ".join([*parts, *_lines(e)]))

    def number(e: Any) -> str:
        return flat(e.findtext("{*}num") or "").rstrip(".")

    changing = [e for e in found if goes(e)]
    beside = [e.getparent() for e in changing]
    general = [root, *(c for c in [c for c in root if _name(c) == "container"][-1:] if re.search(r"applicab|effective date", c.findtext("{*}heading") or "", re.I))]
    out = []
    for e in found:
        if not any(e.getparent() is up for up in (*beside, *general)) or not number(e):
            continue
        words = whole(e)
        note = any(_name(x) == "annotation" and x.get("type") == "Applicability" and goes(x) for x in e)
        if e in changing and not note or _REWRITES.search(words[:600]) and not note:
            for para in e.iterfind("{*}para"):  # "(c) This section shall apply as of ..." at the end of a change
                said = whole(para)
                if e in changing and not goes(para) and _TELLS.search(said) and not _REWRITES.search(said) and re.match(r"\S+ (?:This|The amendments?|Subsections?|Paragraphs?|Sections?)\b", said):
                    out.append((f"{number(e)}{number(para)}", said))
        elif note or _TELLS.search(words) and (e in changing or _ON_THE_ACT.search(words)):
            out.append((number(e), words))
    return out
