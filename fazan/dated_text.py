"""What places share whose official source keeps whole versions of an act, each with the day it began: Monaco, Gibraltar, Malta and Chile.

A place reads the list of versions and the text of one, and says which acts changed a provision and what they say on older cases. Here
that is turned into the wording of a day, the comparison and the saved file. A day that no version covers has no words and blocks.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field, replace
from functools import cached_property
import re
from typing import Any, Callable, Iterable

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, die, emit, info, now_iso, safe_filename, write_artifact
from fazan.act import PLACES
from fazan.passages import RULES, SECTION, heading, note
from fazan.stored import completeness

TOOL = "law"
NO_WORDS = "[no words on this date]"
IMAGE = "[IMAGE: see the page]"
NEVER = "99999999"  # a start that has no day yet
ALONE = "CHECK: something about these words is open, ask for this provision alone"
LONG_RECENT = 50000  # five years, for YYYYMMDD
MAX_RULES = 6  # changing acts read for the rules of one comparison
MAX_BETWEEN = 5  # versions between the dates of a case that are read for their notes


@dataclass(frozen=True)
class By:
    """An act that changed a provision."""

    id: str  # without spaces, as the heading of its rules writes it
    name: str
    day: str  # the day the change started, or else the day of the act
    page: str = ""


@dataclass(frozen=True)
class Unit:
    """A provision, or words that stand in none."""

    pid: str
    label: str  # as people cite it: "Article 198"
    title: str
    lines: tuple[str, ...]
    key: str = ""  # its number, to find it by; "" for words that stand in no provision
    notes: tuple[str, ...] = ()
    changed_by: tuple[By, ...] = ()
    gone: bool = False  # the source says that it is repealed
    since: str = ""  # the first day of these words, when the source dates the provision itself
    speaks: bool = False  # it tells when the act starts, or what holds for older cases
    code: str = ""  # what the source calls it in its addresses
    open: tuple[str, ...] = ()  # for the reader to judge
    starts: str = ""  # when it started later than the act: the day, or NEVER
    doubt: str = ""  # why these may not be its words: blocks
    until: str = ""  # steps of a change, or a rule that the source only hints at, can still send a case to other words until this day
    ended_by: tuple[By, ...] = ()  # acts that took it out later, or put another in its place


@dataclass(frozen=True)
class Text:
    units: tuple[Unit, ...]
    url: str
    retrieved: str
    body: bytes
    doubts: tuple[str, ...] = ()  # why these may not be all the words of the version: each blocks


@dataclass(frozen=True)
class Version:
    begins: str
    link: str  # for people
    read: Callable[[], Text]

    @cached_property
    def text(self) -> Text:
        return self.read()


@dataclass
class Act:
    id: str
    title: str
    link: str
    versions: list[Version]  # those begun until today, the oldest first
    began: str = ""  # the day the act started; "" when the source does not say it
    made: str = ""  # a day on which it was certainly not in force yet, such as that of its passing
    over: str = ""  # from this day on it is repealed
    unsure: str = ""  # why it is not known which version is in force since the last one
    holes: tuple[str, ...] = ()  # days on which the act changed, of which the source keeps no version
    limits: tuple[str, ...] = ()  # what the source never tells, for every answer
    missing: dict[str, bool] = field(default_factory=dict)  # changes that today's text lacks: True when that is certain
    staged: tuple[str, str] = ("", "")  # (day, rule): until this day some provisions had not started, by this rule of the act
    unclear: tuple[tuple[str, str], ...] = ()  # (day, why): from this day on the words are there, and may not be the law. Each blocks
    before: str = ""  # where the law stood until the act started
    ended_by: Callable[[], list[By]] = list  # the acts that repealed it, asked for only by a comparison

    def told(self, day: str) -> list[str]:
        """Why the text of a day may not be the law."""
        return [why for since, why in self.unclear if since <= day]

    def at(self, day: str) -> Version | None:
        return next((v for v in reversed(self.versions) if v.begins <= day), None)


@dataclass(frozen=True)
class Place:
    """What a country brings."""

    code: str
    about: str
    open: Callable[[str], Act]  # what was asked -> the act
    find: Callable[[Iterable[Unit], str], list[Unit]]  # the provisions that --article names
    search: Callable[[str], list[dict[str, str]]]
    rules: Callable[[By], "list[Unit] | None"]  # what a changing act says on its start and on older cases; None when it could not be read
    refine: Callable[[Act, Version, list[Unit]], list[Unit]] = lambda act, version, units: units  # adds the first day of each provision
    all_noted: bool = False  # the notes of one version name every change of a provision, also the older ones
    name: str = ""  # of the source, when it asks to be named with the day on which its text was read
    # Four more things are looked at: a new date of a provision without new words, rules of an older act itself that name a day after the
    # first date, acts that changed the provision up to five years before, and the open points of a provision when its text alone is asked for.
    strict: bool = False

    @property
    def source(self) -> str:
        return PLACES[self.code].hosts[0].removeprefix(".")


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force or unknown
    printed: str
    plain: str
    units: tuple[Unit, ...] = ()
    version: Version | None = None
    unread: tuple[str, ...] = ()  # why the words of the day are not known


def _iso(day: str) -> str:
    return _law._iso_date(day)


def _printed(place: Place, u: Unit, marks: Iterable[str]) -> str:
    head = heading(f"{u.pid} — {u.label}{f': {u.title}' if u.title else ''}", marks)
    lines = (NO_WORDS,) if u.gone or not u.lines else u.lines
    return "\n".join([head, *lines, *([""] if u.notes else []), *(note(place.source) + n for n in u.notes)])


def _version(act: Act, day: str) -> tuple[Version | None, str, str, str]:
    """(the version of a day, or else the state of the act, its mark, and why it is not known)."""
    first = act.versions[0].begins if act.versions else ""
    if act.over and act.over <= day:
        return None, "not_in_force", f"NOT IN FORCE on this date: the act is repealed from {act.over}", ""
    not_yet = lambda starts: (None, "not_yet_in_force", f"NOT YET IN FORCE on this date: the act {'has no day of its start yet' if starts == NEVER else f'started on {starts}' if starts else 'was not made yet'}", "")  # noqa: E731
    if act.began and day < act.began:
        return not_yet(act.began)
    if act.made and day <= act.made:
        return not_yet("")
    if version := act.at(day):
        if hole := next((h for h in act.holes if version.begins < h <= day), ""):
            return None, "unknown", "CHECK: the words of this date are not known", f"{act.id} changed on {_iso(hole)}, and the source keeps no text of that day. For {_iso(day)} read the act that changed it"
        if act.unsure and version is act.versions[-1]:
            return None, "unknown", "CHECK: the words of this date are not known", f"{act.id}, {_iso(day)}: {act.unsure}"
        return version, "in_force", "", ""
    told = f"the first text of {act.id} that the source keeps starts on {_iso(first)}" if first else f"the source keeps no text of {act.id}"
    return None, "unknown", "CHECK: the source has no text of the act this old", f"{told}, and the act is older. For {_iso(day)} look in the official gazette of the time"


def _marks(act: Act, u: Unit, version: Version, day: str, several: int) -> list[str]:
    if u.gone:
        return [f"NOT IN FORCE on this date: {'the number stands empty' if any(re.match(r'Not (?:in )?use', n, re.I) for n in u.notes) else 'repealed'}"]
    if u.starts > day:
        return ["NOT YET IN FORCE on this date"]
    out = [f"CHECK: the act has {several} provisions of this number"] if several > 1 else []
    if act.staged[0] and day < act.staged[0]:
        out.append(f"CHECK: some provisions of the act started later, by {act.staged[1]}")
    return [*out, f"in force since {u.since}" if u.since else f"text of the act since {version.begins}" if version.begins != act.versions[0].begins or act.began == version.begins and not act.staged[0] else f"text of the act on {day}"]


def wording(place: Place, act: Act, article: str, day: str) -> Wording:
    def none(state: str, mark: str, unread: str = "", version: Version | None = None) -> Wording:
        # Two days that could not be read must never look like two days with the same words.
        words = f"[the words of {_iso(day)} are not known]" if unread else NO_WORDS
        pid = re.sub(r"[^\w.]+", "-", article).strip("-") or "text"
        return Wording(state, f"{heading(f'{pid} — {article}', [mark])}\n{words}", words if unread else state, (), version, (unread,) if unread else ())

    version, state, mark, unread = _version(act, day)
    if version is None:
        return none(state, mark, unread)
    units = place.find(version.text.units, article)
    if not units:
        if version.text.doubts:
            return none("unknown", "CHECK: the words of this date are not known", version.text.doubts[0], version)
        return none("not_in_force", "NOT IN FORCE on this date: the act has no such provision in the version of this date", "", version)
    units = place.refine(act, version, units)
    if all(u.starts > day for u in units):
        starts = min(u.starts for u in units)
        return none("not_yet_in_force", f"NOT YET IN FORCE on this date: the provision {'has no day of its start yet' if starts == NEVER else f'started on {starts}'}", "", version)
    if act.staged[0]:  # the first day of the act is not the first day of each provision
        units = [replace(u, since="") if u.since and u.since < act.staged[0] else u for u in units]
    # A source can put a change into a text that it already has, or date a text back: the words then came later than the day.
    young = {b.name: b for u in units for b in u.changed_by if b.day > day}
    came = [f"the text that the source has for {_iso(day)} already holds a change of {_iso(b.day)}, by {b.name}: the words of {_iso(day)} are not known. Read that act" for b in young.values()]
    several = len(units) if len({u.key for u in units}) < len(units) else 1
    early = bool(act.staged[0]) and day < act.staged[0]
    gone = all(u.gone for u in units)
    return Wording(
        "not_in_force" if gone else "unknown" if early or all(u.doubt and not u.lines for u in units) else "in_force",
        "\n\n".join(_printed(place, u, _marks(act, u, version, day, several)) for u in units),
        "\n\n".join("\n".join([u.title, *u.lines]) for u in units),
        tuple(units),
        version,
        (*version.text.doubts, *act.told(day), *(u.doubt for u in units if u.doubt), *came, *([f"some provisions of {act.id} started only later than the others, and it is not known here whether this one had on {_iso(day)}: read {act.staged[1]}"] if early and not gone else [])),
    )


def _absent(place: Place, act: Act, article: str, found: Iterable[Wording]) -> None:
    """Ends the run when no version that was read has the provision, and today's has it neither."""
    found = list(found)
    if any(w.units or w.unread for w in found) or not any(w.version for w in found) or place.find(act.versions[-1].text.units, article):
        return
    die(f"{act.id} ({act.title}) has no {article} in the versions of these dates: look at {act.link}", EXIT_NOT_FOUND, tool=TOOL)


def _comparison(place: Place, a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    _law.refuse_to_come(max(days.values()))
    act = place.open(a.id)
    if not a.article:
        die(f"which provision? For example `fazan compare {PLACES[place.code].example} {PLACES[place.code].article}`", EXIT_USAGE, tool=TOOL)
    found = {day: wording(place, act, a.article, day) for day in sorted(set(days.values()))}
    _absent(place, act, a.article, found.values())
    first, last = min(found), max(found)
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
    body: list[str] = []
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name, d in days.items() if d == day), "", words, ""]
    gaps: dict[str, bool] = dict.fromkeys(act.limits, False) | {told: True for w in found.values() for told in w.unread} | act.missing
    gaps |= {told: False for w in found.values() for u in w.units for told in u.open}
    if act.before and first < act.began:
        gaps[act.before] = False
    if any(len(w.units) > 1 and len({u.key for u in w.units}) < len(w.units) for w in found.values()):
        gaps[f"{act.id} has several provisions with the number {a.article}: say which one is about your case"] = True
    if any(IMAGE in w.plain for w in found.values()) and len({w.version for w in found.values()}) > 1:
        gaps[f"{a.article} holds pictures that were not read: compare them on {act.link}"] = True

    # A note can name only the last change, so the versions between the dates are read too.
    units = [u for w in found.values() for u in w.units]
    seen = [w.version for w in found.values()]
    between = [] if place.all_noted else [v for v in act.versions if first < v.begins <= last and v not in seen]
    units += [u for v in between[-MAX_BETWEEN:] for u in place.find(v.text.units, a.article)]
    if between[:-MAX_BETWEEN]:
        gaps[f"the source has {len(between)} more versions of the act between the dates, and only the newest {MAX_BETWEEN} were read: an act that changed the provision before {_iso(between[-MAX_BETWEEN].begins)} can be missing here. Look at {act.link}"] = False
    recent = str(int(first) - (LONG_RECENT if place.strict else applicable.RECENT))
    named = {b.id: b for b in [*(b for u in units for b in (*u.changed_by, *u.ended_by)), *(act.ended_by() if act.over and act.over <= last else [])]}
    near = sorted((b for b in named.values() if recent < b.day <= last), key=lambda b: b.day, reverse=True)
    plains = {(w.state, w.plain) for w in found.values()}
    unread = place.strict and len(plains) == 1  # equal words prove little while the rules of an act that changed them are not known
    rules: list[tuple[By, list[Unit]]] = []
    for b in near[:MAX_RULES]:
        if held := place.rules(b):
            rules.append((b, held))
        else:
            why = "shows no rule on its start or on older cases that a program can read" if held is not None else "could not be read here"
            gaps[f"{b.name}, which changed the provision, {why}{f': open {b.page}' if b.page else ': look for it in the official gazette'}"] = unread and held is None
    if near[MAX_RULES:]:
        gaps[f"these acts, which changed the provision, were not read: {'; '.join(b.name for b in near[MAX_RULES:])}"] = unread
    newest = next((w.version for w in reversed(found.values()) if w.version), None)
    start = act.began or act.made
    own = [u for u in newest.text.units if u.speaks and not u.gone and u.pid not in {x.pid for x in units}] if newest and (start > recent or place.strict) else []
    if start <= recent:
        own = [u for u in own if any(day > first for day in applicable.rule_dates(" ".join(u.lines), place.code))]
    if own:
        rules.append((By(act.id, act.title, start), own))
    states = {w.state for w in found.values()}
    if len(plains) > 1 and states == {"in_force"} and not any(first < b.day for b in named.values()):
        gaps["the words differ, and the source names no act that changed them between these dates: look at the difference, and for the act that made it"] = False
    if place.strict and len(plains) == 1 and states == {"in_force"}:
        for day in sorted({u.since for u in units if u.since > first}):
            gaps[f"{place.name or place.source} dates new words of {a.article} from {_iso(day)}, and gives the same words before and after that day: look at both versions on {act.link}, and at the act that changed them"] = True
    label = " / ".join(dict.fromkeys(u.label for w in reversed(found.values()) if w.units for u in w.units)) or a.article
    end = found[last].version or newest
    return applicable.Comparison(
        act=act.id,
        article=label if len(label) < 120 else a.article,
        title=f"{act.title}, {label if len(label) < 120 else a.article}",
        body=[*body, RULES, "", *(line for b, held in rules for line in (f"## {b.id}: {b.name}", "", *(part for u in held for part in (_printed(place, u, []), ""))))],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len(plains) > 1,
        changing_acts=[{"id": b.id, "rules": len(held)} for b, held in rules],
        gaps=gaps,
        source_url=end.text.url if end else act.link,
        citation_url=end.link if end else act.link,
        recent=[b.id for b, _ in rules],
        own={"official": True},
        rule_days=tuple(u.until for u in [*units, *(u for _, held in rules for u in held)] if u.until),
        notes=[f"The text was read on {_read_on(place, end.text)}"] if place.name and end else [],
    )


def _read_on(place: Place, text: Text) -> str:
    return f"{text.retrieved[:10]}, from {place.name}"


def _text(place: Place, a: argparse.Namespace) -> None:
    day = _law.day_asked(a.as_of)
    act = place.open(a.id)
    notes: list[str] = []
    if a.article:
        w = wording(place, act, a.article, day)
        _absent(place, act, a.article, [w])
        if w.unread and not w.units:
            die(w.unread[0], EXIT_UPSTREAM, tool=TOOL)
        label = " / ".join(dict.fromkeys(u.label for u in w.units)) or a.article
        version, state, printed, gaps = w.version, w.state, w.printed, list(w.unread)
        notes = [told for u in w.units for told in u.open] if place.strict else []
    else:
        version, state, mark, unread = _version(act, day)
        if version is None:
            die(f"{act.id}: {unread or f'{mark}. See {act.link}'}", EXIT_UPSTREAM if unread else EXIT_NOT_FOUND, tool=TOOL)
        label, gaps = "", [*version.text.doubts, *act.told(day)]
        printed = "\n\n".join(_printed(place, u, [*([ALONE] if u.doubt or u.until > day else []), *_marks(act, u, version, day, 1)]) for u in place.refine(act, version, list(version.text.units)))
    # A change that the text of today lacks is no fault of the text of an older day.
    lacks = (act.missing if act.versions and version is act.versions[-1] else {}) | dict.fromkeys(notes, False)
    told = [*act.limits, *gaps, *([act.before] if act.before and day < act.began else []), *lacks]
    for line in (*told, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {act.id}: {line}", tool=TOOL)
    text = version.text if version else None
    head = [f"# {act.title}{f', {label}' if label else ''}", "", f"- **Act:** `{act.id}`", f"- **Citation URL:** {version.link if version else act.link}", f"- **Text of:** {_iso(day)}", f"- **Source:** {_law.CREDITS[place.code]}", *([f"- **Read on:** {_read_on(place, text)}"] if place.name and text else []), *(f"- **WARNING:** {t}" for t in told)]
    write_artifact(
        a.out,
        safe_filename(f"{act.id}{f'_{a.article}' if a.article else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", printed]) + "\n",
        kind="law",
        source_url=text.url if text else act.link,
        retrieved_at=text.retrieved if text else now_iso(),
        source_bytes=text.body if text else None,
        citation_url=version.link if version else act.link,
        version_or_as_of=day,
        extra={
            "id": act.id, "jurisdiction": place.code, "official": True, "article": label or None, "act_status": state, "gaps": told,
            **completeness([m for m, certain in lacks.items() if certain], may_lack=[m for m, certain in lacks.items() if not certain], failed=bool(gaps)),
        },
    )


def _search(place: Place, a: argparse.Namespace) -> None:
    query = " ".join(a.query.split())
    if not any(c.isalnum() for c in query):
        die("write one or more words of the title", EXIT_USAGE, tool=TOOL)
    rows = place.search(query)
    if not rows:
        die(f"No act of {PLACES[place.code].name} has {query!r} in its title", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def unique(units: Iterable[Unit]) -> tuple[Unit, ...]:
    """The units with a pid of their own each."""
    out: list[Unit] = []
    seen: dict[str, int] = {}
    for u in units:
        seen[u.pid] = seen.get(u.pid, 0) + 1
        out.append(replace(u, pid=f"{u.pid}-{seen[u.pid]}") if seen[u.pid] > 1 else u)
    return tuple(out)


def add_parser(top: Any, place: Place) -> None:
    c = PLACES[place.code]
    sub = top.add_parser(place.code, help=place.about).add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find an act by the words of its title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=lambda a: _search(place, a))
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day")
    p.add_argument("id", help=f"{c.example}, or the address of the act")
    p.add_argument("--article", help=f"the number of a provision, such as {c.article}")
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=lambda a: _text(place, a))
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the rules of the acts that changed the provision", lambda a, days: _comparison(place, a, days))
    p.add_argument("id")
    p.add_argument("--article")
