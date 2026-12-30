"""Statutes of Canadian provinces: `fazan law ca-on search|text|applicable`, with the code of the province in place of ca-on.

Here stands what the provinces share: how a section is asked for, the saved file and the comparison. Each has a reader in a module
named in `READERS`, and proves the wording of a day in one of two ways:

  editions  the whole law as it stood in each period, with its first and last day (Ontario, regulations too; Manitoba)
  undone    today's text, and each change since 6 September 2000 with the words it replaced (British Columbia).

What is not proven has no words and blocks. A change made for the past is not in the older editions: Ontario dates its changes, so
that one is found there; Manitoba only warns of it, and the answer has to.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from functools import cached_property
import html
import importlib
import re
from typing import Any, Iterable

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, now_iso, safe_filename, write_artifact
from fazan.act import recognise
from fazan.ca import BEHIND
from fazan.passages import RULES, SECTION, heading, note
from fazan.regions import CANADA, REGIONS, Region
from fazan.stored import completeness

TOOL = "law"
READERS = {"ca-on": "ca_provinces_on", "ca-bc": "ca_provinces_bc", "ca-mb": "ca_provinces_mb"}
LIMITS = "court rulings, federal law and the rules of cities are not shown here. Say in the answer whether you looked for them"
MAX_ACTS = 4  # acts read for the rules of one comparison
MAX_RULES = 8  # provisions printed of one act
MAX_LISTED = 8
NO_WORDS, UNREAD = "[no words on this date]", "[not known]"
_TRANSITION = re.compile(r"\btransition|\bsaving|\bapplication of (?:the )?(?:amend|this|section|subsection)", re.I)
REWRITES = re.compile(r"\b(?:is|are) (?:further )?(?:amended|repealed|replaced|added|renumbered|struck out)\b", re.I)
STARTS = re.compile(r"\btransition|\bsaving|\bapplication\b(?! (?:for|to|by|fee))|\bcoming into force\b|\bcommencement\b|\bretroactiv", re.I)
_MONTHS = {m: n for n, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def flat(words: str) -> str:
    return " ".join(words.replace("\u2060", "").split())


def day_of(words: str) -> str:
    """The first day named, as YYYYMMDD: "1 Jan 2004", "30 Sept. 2026", "March 18, 2013", "2024-04-08". "" when there is none that exists."""
    for form, order in ((r"\b(\d{1,2}) ([A-Z][a-z]{2,8})\.? +(\d{4})\b", (3, 2, 1)), (r"\b([A-Z][a-z]{2,8})\.? (\d{1,2}), (\d{4})\b", (3, 1, 2)), (r"\b(\d{4})-(\d\d)-(\d\d)\b", (1, 2, 3))):
        if found := re.search(form, flat(words)):
            year, month, day = (found[n] for n in order)
            number = int(month) if month.isdigit() else _MONTHS.get(month[:3].lower(), 0)
            told = f"{year}{number:02d}{int(day):02d}"
            try:
                _law.date.fromisoformat(_law._iso_date(told))
            except ValueError:
                return ""
            return told
    return ""


@dataclass(frozen=True)
class Page:
    body: bytes
    url: str
    retrieved: str
    status: int


def broken(region: Region, page: Page, what: str) -> None:
    die(f"the site of {region.name} gave {what} for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)


@dataclass(frozen=True)
class Change:
    """An act that changed a section."""

    name: str
    year: str  # of the act
    starts: str = ""  # "" when the source does not say it
    text: str = ""  # where the program can read the act, "" when it cannot
    page: str = ""  # its address for people
    pending: bool = False  # enacted and not in force

    @property
    def act(self) -> str:
        """The act without its section: "2023, c. 10, Sched. 7"."""
        found = re.match(r".*?\bc\. ?\w+(?:, Sch(?:ed)?\. ?\w+)?", self.name)
        return found[0] if found else self.name

    @property
    def key(self) -> str:
        return re.sub(r"[^\w]+", "-", self.act).strip("-")

    def __str__(self) -> str:
        return self.name + (f", in force from {_law._iso_date(self.starts)}" if self.starts else "") + (f" ({self.page})" if self.page else "")


@dataclass(frozen=True)
class Unit:
    """A section or a schedule in one text of a law."""

    label: str  # 49.1, 105-116, Schedule 1
    title: str = ""
    lines: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()  # of the publisher, never quoted as the law
    changes: tuple[Change, ...] = ()
    waiting: bool = False  # printed, and not in force
    left_out: bool = False  # the publisher says that it does not print the words

    @property
    def pid(self) -> str:
        return slug(self.label)

    @property
    def name(self) -> str:
        return f"Section {self.label}" if self.label[0].isdigit() else self.label

    @property
    def gone(self) -> bool:
        return bool(self.lines) and bool(re.match(r"\[?(?:(?:Not in force\.? )?Repealed|Revoked)\b", self.lines[0])) and len(self.lines) == 1

    @property
    def plain(self) -> str:
        """To compare two texts: without the breaks of lines and the shape of quotation marks and dashes, which editions change."""
        words = flat(" ".join(self.lines)).translate({0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"'})
        return re.sub(r"\s*(?:--|[–—])\s*", "-", words)


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force, or unknown when the source does not prove the day
    mark: str
    unit: Unit
    unread: str = ""  # why the words are not proven: blocks
    open: tuple[str, ...] = ()  # for the reader to judge
    page: Page | None = None

    @property
    def plain(self) -> str:
        return self.state + self.unit.plain * (self.state == "in_force")


def unknown(unit: Unit, why: str) -> Wording:
    return Wording("unknown", "CHECK: the source does not prove the words of this date", unit, unread=f"{unit.name}: {why}")


def not_yet(unit: Unit, why: str, page: Page | None = None) -> Wording:
    return Wording("not_yet_in_force", f"NOT YET IN FORCE on this date: {why}", unit, page=page)


def over(unit: Unit, why: str, page: Page | None = None) -> Wording:
    return Wording("not_in_force", f"NOT IN FORCE on this date: {why}", unit, page=page)


# ---------------- numbers of sections ----------------


def slug(label: str) -> str:
    return re.sub(r"[^\w.]+", "-", label).strip("-").lower()


def _orders(number: str) -> tuple[tuple[int, ...], float]:
    """The place of a section number in both ways of counting: 19.22 comes after 19.3 in some acts and before it in others."""
    whole, _, rest = number.partition(".")
    return tuple(int(n) for n in number.split(".")), float(f"{whole}.{rest.replace('.', '')}" if rest else whole)


def covers(key: str, label: str) -> bool | None:
    """Whether a heading such as "105-116", "19 and 20" or "4.4 to 4.9" speaks of a section. None: the way of counting decides, and is not known."""
    if not re.fullmatch(r"\d+(?:\.\d+)*", key):
        return False
    unsure = False
    for part in re.split(r"\s*(?:,|\band\b)\s*", label):
        ends = re.findall(r"\d+(?:\.\d+)*", part)
        if key in ends:
            return True
        if len(ends) == 2 and re.search(r"\bto\b|[-–]", part):
            (a, a2), (k, k2), (b, b2) = map(_orders, (ends[0], key, ends[1]))
            inside = {a <= k <= b, a2 <= k2 <= b2}
            if inside == {True}:
                return True
            unsure = unsure or len(inside) == 2
    return None if unsure else False


def wanted(said: str) -> str:
    """The key of a provision as people write it: "s. 49(2)" is 49, "Schedule 1" is schedule-1. A subsection gives its section."""
    if re.match(r"(?:schedule|preamble|form|table|appendix)\b", said, re.I):
        return slug(said)
    number = re.sub(r"(?:\s*\([^()]*\))+$", "", re.sub(r"^(?:sections?|ss?\.|§+)\s*", "", said, flags=re.I))
    if not re.fullmatch(r"\d+(?:\.\d+)*", number):
        die(f'{said!r} is not a provision: write 49, 49.1 or "Schedule 1"', EXIT_USAGE, tool=TOOL)
    return number


def find(units: Iterable[Unit], key: str) -> list[Unit]:
    """The sections with a number; those printed and not in force only when no other has it."""
    units = list(units)
    found = [u for u in units if u.pid == key] or [u for u in units if u.label[0].isdigit() and covers(key, u.label)]
    return [u for u in found if not u.waiting] or found


# ---------------- a province ----------------


class Law:
    """One law of a province. A reader fills in what stands below."""

    title = ""
    covered = ""  # the day up to which the publisher says that the text is kept
    today: Page  # where today's text was read
    units: list[Unit]  # today's text
    limits: tuple[str, ...] = ()  # what this source never tells

    def __init__(self, region: Region, number: str) -> None:
        self.region, self.number = region, number
        self.id = f"{region.code}/{number}"
        self.load()

    @staticmethod
    def search(region: Region, query: str) -> list[dict[str, str]]:
        raise NotImplementedError

    def load(self) -> None:
        raise NotImplementedError

    def link(self, key: str = "") -> str:
        """Its address for people."""
        raise NotImplementedError

    def on(self, key: str, day: str) -> Wording | None:
        """A section on a day. None: it was not in the law then."""
        raise NotImplementedError

    def keys(self, day: str) -> list[str]:
        """Every section to show in the whole law on a day."""
        raise NotImplementedError

    def changes(self, key: str) -> list[Change]:
        return [c for u in find(self.units, key) for c in u.changes]

    def rules(self, change: Change) -> list[Unit] | None:
        """What an act that changed the law says about its start and older cases. None: it cannot be read here."""
        return None

    # what follows from it

    @classmethod
    def fetch(cls, region: Region, url: str, **how: Any) -> Page:
        status, body, headers, address = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL, **how)
        return Page(body, address, headers.get(RETRIEVED_AT, now_iso()), status)

    def get(self, url: str, **how: Any) -> Page:
        return self.fetch(self.region, url, **how)

    def broken(self, page: Page, what: str) -> None:
        broken(self.region, page, what)

    def none(self) -> None:
        die(f"{self.region.name} has no law {self.id} that is read here. Find the number with `fazan search --in {self.region.code} WORDS`", EXIT_NOT_FOUND, tool=TOOL)

    def printed(self, w: Wording) -> str:
        lines = w.unit.lines if w.state == "in_force" else (UNREAD,) if w.state == "unknown" else (NO_WORDS,)
        notes = [*w.unit.notes, *(w.unit.lines if w.unit.gone and w.state == "not_in_force" else ())]
        name = f"{w.unit.pid} — {w.unit.name}" + (f": {w.unit.title}" if w.unit.title and w.state != "unknown" else "")
        return "\n".join([heading(name, [w.mark]), *lines, *([""] if notes and w.state != "unknown" else []), *(f"{note(self.region.name)}{n}" for n in notes if w.state != "unknown")])


@dataclass(frozen=True)
class Period:
    first: str
    last: str  # "" for today's text
    ref: str  # how the source names this text


class Editions(Law):
    """A law of which the source keeps the whole text of each period."""

    periods: list[Period]
    made: str = ""  # the first day on which the law can have existed, "" when the source does not say it
    repealed: str = ""  # the day from which the whole law is repealed
    ended: str = ""  # why today's text is no law, when that is not a repeal with a day
    dated: bool = False  # the source dates the changes of each section

    def edition(self, period: Period) -> tuple[Page, list[Unit]]:
        """The text of an earlier period."""
        raise NotImplementedError

    @cached_property
    def _read(self) -> dict[Period, tuple[Page, list[Unit]]]:
        return {}

    def held(self, day: str) -> tuple[Period, Page, list[Unit]] | None:
        """The text of the period in which a day lies. None: no text, or two."""
        found = [p for p in self.periods if p.first <= day and (not p.last or day <= p.last)]
        if len(found) != 1:
            return None
        period = found[0]
        if period not in self._read:
            self._read[period] = self.edition(period) if period.last else (self.today, self.units)
        return period, *self._read[period]

    def keys(self, day: str) -> list[str]:
        here = self.held(day)
        return list(dict.fromkeys(u.pid for u in (here[2] if here else self.units)))

    def on(self, key: str, day: str) -> Wording | None:
        now = find(self.units, key)
        some = now[0] if now else Unit(key if key[0].isdigit() else key.replace("-", " ").capitalize())
        if self.made and day < self.made:
            return not_yet(some, f"the law was made later, from {self.made}")
        if self.repealed and self.repealed <= day:
            return over(some, f"the whole law is repealed, since {self.repealed}", self.today)
        here = self.held(day)
        if here is None:
            first = min(p.first for p in self.periods)
            why = f"the oldest text of {self.region.name} online begins on {_law._iso_date(first)}" if day < first else "the periods that the site lists leave this day out, or name it twice"
            return unknown(some, f"{why}, so {_law._iso_date(day)} is not proven. Look at {self.link(key)}")
        period, page, units = here
        if self.ended and not period.last:
            return unknown(some, self.ended)
        found = find(units, key)
        if not found:
            return None
        unit = found[0]
        if len(found) > 1:
            return unknown(unit, f"the law has {len(found)} texts with this number on {_law._iso_date(day)}, and the program cannot tell them apart: look at {self.link(key)}")
        if unit.waiting:
            return not_yet(unit, "enacted, and not started", page)
        if missed := self._missed(unit, period, day, now, units):
            return unknown(unit, f"a later text dates a change before {_law._iso_date(day)}, and the text of that day does not have it, so it was made for the past: {'; '.join(map(str, missed[:MAX_LISTED]))}. Read that act")
        if unit.left_out or not unit.lines:
            return unknown(unit, f"the publisher does not print its words: {' '.join(unit.lines or unit.notes)[:200]}")
        if unit.gone:
            return over(unit, "repealed", page)
        return Wording("in_force", f"text of the act since {period.first}", unit, page=page)

    def _missed(self, unit: Unit, period: Period, day: str, now: list[Unit], units: list[Unit]) -> list[Change]:
        if not self.dated or not period.last or not any(u.changes for u in units):
            return []
        had = {c.name for c in unit.changes}
        return [c for u in now for c in u.changes if c.starts and c.starts <= day and c.name not in had]


# ---------------- commands ----------------


def _reader(code: str) -> type[Law]:
    return importlib.import_module(f"fazan.{READERS[code]}").Statute


def _asked(a: argparse.Namespace) -> tuple[Law, str]:
    source = getattr(a, "source", "")
    found = recognise(a.id)
    if found is None or found.jurisdiction not in READERS:
        if source in READERS:
            r = REGIONS[source]
            die(
                f"{a.id!r} is not a {r.name} law number: write it as {r.example}, or give its address on the official site. "
                f"Find it with `fazan search --in {r.code} WORDS`",
                EXIT_USAGE,
                tool=TOOL,
            )
        die(
            f"{a.id!r} is not the number of a law of a Canadian province known here: write {', '.join(f'{REGIONS[c].example} ({REGIONS[c].name})' for c in READERS)}. "
            "Find it with `fazan search --in PROVINCE WORDS` (`fazan search --in list` shows all codes)",
            EXIT_USAGE,
            tool=TOOL,
        )
    if source in READERS and found.jurisdiction != source:
        die(f"{a.id} is a law of {REGIONS[found.jurisdiction].name}: use `fazan law {found.jurisdiction}`", EXIT_USAGE, tool=TOOL)
    said = flat(getattr(a, "article", None) or found.provision.lstrip("#"))
    key = wanted(said) if said else ""
    return _reader(found.jurisdiction)(REGIONS[found.jurisdiction], found.id.partition("/")[2]), key


def cmd_search(a: argparse.Namespace) -> None:
    if a.source not in READERS:
        _law.which("ca-provinces", "Canadian province", CANADA)
    query = flat(a.query)
    if not re.search(r"\w", query):
        die("write one or more words of the title", EXIT_USAGE, tool=TOOL)
    region = REGIONS[a.source]
    rows = _reader(a.source).search(region, query)
    if not rows:
        die(f"No law in force of {region.name} was found with {query!r} in its title. Repealed laws and court rulings are not searched", EXIT_NOT_FOUND, tool=TOOL)
    for row in rows[: a.limit]:
        emit(row)


def ranked(rows: Iterable[dict[str, str]], query: str) -> list[dict[str, str]]:
    """Laws with every word of the query in the title, statutes before regulations and short titles before long ones."""
    asked = re.findall(r"\w+", query.lower())
    held = [r for r in rows if all(any(w.startswith(q) for w in re.findall(r"\w+", r["title"].lower())) for q in asked)]
    return sorted(held, key=lambda r: (bool(re.fullmatch(r"\w\w-\w\w/\d{6}", r["id"])), len(r["title"]), r["title"]))


def _late(law: Law) -> str:
    return f"the publisher has worked in the changes up to {_law._iso_date(law.covered)}; later ones are not known here"


def _absent(law: Law, key: str, day: str) -> Wording:
    """A section that was not in the law on a day, though it is known from another one."""
    now = find(law.units, key)
    unit = now[0] if now else Unit(key if key[0].isdigit() else key.replace("-", " ").capitalize())
    return not_yet(unit, "it was not in the law yet") if now else over(unit, "it is no longer in the law")


def _missing(law: Law, key: str) -> None:
    die(f"{law.id} has no {key} on the dates asked for, nor today: look at {law.link()}", EXIT_NOT_FOUND, tool=TOOL)


def cmd_text(a: argparse.Namespace) -> None:
    asked = _law._check_date8(a.as_of, "--as-of")
    _law.refuse_to_come(asked or _law._today8())
    law, key = _asked(a)
    day = asked or min(_law._today8(), law.covered)
    if key:
        w = law.on(key, day)
        if w is None and not find(law.units, key):
            _missing(law, key)
        found = [w or _absent(law, key, day)]
        if found[0].unread:
            die(f"{law.id}, {_law._iso_date(day)}: {found[0].unread}", EXIT_UPSTREAM, tool=TOOL)
    else:
        found = [law.on(k, day) or _absent(law, k, day) for k in law.keys(day)]
        if all(w.unread for w in found):
            die(f"{law.id}, {_law._iso_date(day)}: {found[0].unread if found else 'the text has no sections that could be read'}", EXIT_UPSTREAM, tool=TOOL)
    unread = [w.unread for w in found if w.unread]
    gaps = [LIMITS, *law.limits, *([_late(law)] if day > law.covered or not asked else []), *dict.fromkeys(told for w in found for told in w.open)]
    if unread:
        gaps.append(f"{len(unread)} of the {len(found)} sections have no words here, because the source does not prove them for that day. Ask for one with --article to see why")
    states = [w.state for w in found if w.state != "unknown"]
    state = "in_force" if "in_force" in states else states[0]
    for told in (*gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {law.id}: {told}", tool=TOOL)
    page = next((w.page for w in found if w.page), law.today)
    name = found[0].unit.name if key else ""
    head = [
        f"# {law.title}{f', {name}' if name else ''}", "", f"- **Act:** `{law.id}`", f"- **Citation URL:** {law.link(key)}", f"- **Text of:** {_law._iso_date(day)}",
        f"- **Source:** {law.region.credit}", *(f"- **WARNING:** {g}" for g in gaps),
    ]
    write_artifact(
        a.out,
        safe_filename(f"{law.id}{f'_{key}' if key else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(map(law.printed, found))]) + "\n",
        kind="law",
        source_url=page.url,
        retrieved_at=page.retrieved,
        source_bytes=page.body,
        citation_url=law.link(key),
        version_or_as_of=day,
        extra={"id": law.id, "jurisdiction": law.region.code, "official": True, "article": name or None, "act_status": state, "gaps": gaps, **completeness(may_lack=[_late(law)] if day > law.covered else [], failed=_law.days_between(law.covered, day) > BEHIND)},
    )


def _near(changes: Iterable[Change], first: str, last: str) -> list[Change]:
    """The acts that changed a section between the dates or shortly before them, the newest first."""
    since = str(int(first) - applicable.RECENT)
    fit = {c.name: c for c in changes if not c.pending and (since < c.starts <= last if c.starts else since[:4] <= c.year <= last[:4])}
    return sorted(fit.values(), key=lambda c: c.starts or c.year, reverse=True)


def _speaks_of(unit: Unit, key: str) -> bool:
    return bool(re.search(rf"(?<![\w.]){re.escape(key)}(?!\w|\.\d)", " ".join(unit.lines)))


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    _law.refuse_to_come(max(days.values()))
    law, key = _asked(a)
    if not key:
        die(f"which section? For example `fazan compare {law.id} {law.region.article}`", EXIT_USAGE, tool=TOOL)
    names = {day: [n for n, d in days.items() if d == day] for day in sorted(set(days.values()))}
    read = {day: law.on(key, day) for day in names}
    if not any(read.values()) and not find(law.units, key):
        _missing(law, key)
    found = {day: w or _absent(law, key, day) for day, w in read.items()}
    first, last = min(names), max(names)
    gaps: dict[str, bool] = dict.fromkeys((LIMITS, *law.limits), False)
    body: list[str] = []
    groups: dict[str, list[str]] = {}
    for day, w in found.items():
        gaps |= {told: False for told in w.open} | ({w.unread: True} if w.unread else {})
        if day > law.covered and names[day] == ["today"] and _law.days_between(law.covered, day) <= BEHIND:
            gaps[_late(law)] = False
        elif day > law.covered:
            gaps[f"{_late(law)}: what {_law._iso_date(day)} says could not be read, and the words shown for it are the last ones known"] = True
        # An edition starts anew when any section changes. The same words are printed once, with the day since when they are proven.
        groups.setdefault(w.plain + w.unread, []).append(day)
    for same in groups.values():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", law.printed(found[same[0]]), ""]

    rules: list[str] = []
    acts: list[dict[str, Any]] = []

    def add(act: str, name: str, about: str, units: list[Unit]) -> None:
        acts.append({"id": act, "rules": len(units[:MAX_RULES])})
        rules.extend([f"## {act}: {name}", "", *([f"{note('Fazan')}{about}", ""] if about else [])])
        for n, u in enumerate(units[:MAX_RULES], 1):
            rules.extend([heading(f"{act.replace('/', '-')}-{n} — {u.name} of {name}" + (f": {u.title}" if u.title else ""), []), *u.lines, ""])

    own = [u for u in law.units if _TRANSITION.search(u.title) and u.pid != key and u.lines and not (u.waiting or u.gone or u.left_out)]
    if mine := [u for u in own if _speaks_of(u, key)]:
        add(law.id, "the law itself", "", mine)
    if rest := [u.label for u in own if u not in mine]:
        gaps[f"the law has more transitional sections, which do not name section {key}: {', '.join(rest[:20])}. See whether one is about your case"] = False
    changes = [*law.changes(key), *(c for w in found.values() for c in w.unit.changes)]
    near = _near(changes, first, last)
    each = list({c.act: c for c in reversed(near)}.values())[::-1]  # an act often changed a section in more than one place
    closed = each[MAX_ACTS:]
    for c in each[:MAX_ACTS]:
        told = law.rules(c)
        if told is None:
            closed.append(c)
        elif told:
            add(c.key, c.act, str(c), told)
        else:
            gaps[f"in {c.act} no provision on its start or on older cases could be found by program. Read it at {c.page}"] = False
    if closed:
        gaps[f"these acts changed the section, and what they say about older cases was not read: {'; '.join(map(str, closed[:MAX_LISTED]))}{f' and {len(closed) - MAX_LISTED} more' if len(closed) > MAX_LISTED else ''}. Look in them for a rule on their start and on older cases"] = False
    coming = list(dict.fromkeys(str(c) for c in changes if c.pending))
    newest = next((w for w in reversed(found.values()) if w.page), None)
    unit = next((w.unit for w in reversed(found.values()) if w.unit.title), found[last].unit)
    return applicable.Comparison(
        act=law.id,
        article=unit.name,
        title=f"{law.title}, {unit.name}",
        body=[*body, RULES, "", *rules],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({w.plain for w in found.values()}) > 1,
        changing_acts=acts,
        gaps=gaps,
        source_url=newest.page.url if newest and newest.page else law.today.url,
        citation_url=law.link(key),
        notes=[*([_late(law)] if last <= law.covered else []), *(f"enacted and not in force: {told}" for told in coming[:MAX_LISTED])],
        recent=[act["id"] for act in acts],
        own={"official": True},  # the readers ask nothing but the publisher of the province; its credit says that a copy is not an official version
    )


def words_of(node: Any) -> str:
    """The words of an element on one line. A raised figure is written ^2, and a picture leaves its name."""
    out = node.text or ""
    for child in node:
        name = child.tag if isinstance(child.tag, str) else ""
        if name == "br":
            out += " "
        elif name == "img":
            out += f" [IMAGE {(child.get('src') or '').rpartition('/')[2]}: see the page] "
        elif name:
            out += "^" * (name == "sup" and bool("".join(child.itertext()).strip())) + words_of(child) + " " * (child.get("class") in ("num", "clause"))
        out += child.tail or ""
    return flat(html.unescape(out)) if node.getparent() is None or node.tag in ("p", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6") else out


def rows_of(table: Any) -> list[str]:
    """A table, a line for each row."""
    rows = (" | ".join(flat(" ".join(words_of(p) for p in cell.iter("p")) or words_of(cell)) for cell in row if cell.tag in ("td", "th")) for row in table.iter("tr"))
    return [row for row in rows if row.strip(" |")]


def add_parser(top: Any) -> None:
    named = ", ".join(r.name for r in CANADA)
    p = top.add_parser("ca-provinces", aliases=list(READERS), help=f"Laws of Canadian provinces: {named}. Use the code of the province in place of ca-provinces. No court rulings")
    sub = p.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law in force by the words of its title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A section, a schedule or a whole law, as it stood on a day")
    p.add_argument("id", help=f"{', '.join(r.example for r in CANADA)}, or the address of the law on the official site")
    p.add_argument("--article", help='49, 49.1 or "Schedule 1"')
    p.add_argument("--as-of", help="YYYY-MM-DD or YYYYMMDD (default: the last day for which the publisher has worked in the changes)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the transitional rules that could be found", comparison)
    p.add_argument("id")
    p.add_argument("--article")
