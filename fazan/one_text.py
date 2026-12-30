"""What places share whose official source has only today's text: Norway, Sweden, Germany, Mexico, Ireland, Turkey, Bayern and Genève.

Such a text is the law of an earlier day only when nothing changed the provision after that day. So each country says which acts
changed a provision, or the whole act when its source does not go further, and since when the source shows these words. Here that is
turned into the wording of a day, the comparison and the saved file. What is not proven has no words and blocks.

A change without a day of its start counts as begun after ten years. In 25 years of acts in the Norwegian gazette no change named
without a day started more than six years after its act (27 December 2026). The answer has to tell when a wording rests on this.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
from datetime import date
import re
from typing import Any, Callable, Iterable

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, die, emit, info, safe_filename, write_artifact
from fazan.act import PLACES
from fazan.passages import RULES, SECTION, heading, note
from fazan.stored import completeness

TOOL = "law"
OLD = 100000  # ten years, for YYYYMMDD
MAX_NAMED = 6
NO_WORDS, UNREAD = "[no words on this date]", "[not known]"


@dataclass(frozen=True)
class Change:
    """An act that changed a provision, or will."""

    name: str
    made: str  # its day, or only its year
    starts: str = ""  # "" when the source does not say it
    page: str = ""  # its address for people
    firm: bool = False  # the start of an act: that the source shows its words does not prove that they are in force

    @property
    def key(self) -> str:
        """Its name as the heading of its rules writes it."""
        return re.sub(r"\W+", "-", self.name)

    @property
    def earliest(self) -> str:
        """The first day on which it can have started. With a day in force before its own date it counted backwards."""
        return self.starts or (self.made if len(self.made) == 8 else f"{self.made}0101")

    @property
    def sure(self) -> str:
        """A day by which it had started."""
        return self.starts or str(int(self.made if len(self.made) == 8 else f"{self.made}1231") + OLD)

    def __str__(self) -> str:
        return self.name + (f", in force from {_law._iso_date(self.starts)}" if self.starts else ", without a day of its start") + (f" ({self.page})" if self.page else "")


@dataclass(frozen=True)
class Provision:
    """One text of a provision, with all that its source says about its dates."""

    pid: str  # its number as the source writes it, without spaces
    label: str  # as people cite it: "§ 14-9"
    title: str
    lines: tuple[str, ...]
    notes: tuple[str, ...] = ()  # of the source, never quoted as the law
    changes: tuple[Change, ...] = ()  # those the text holds, the oldest first
    coming: tuple[Change, ...] = ()  # those announced that it does not hold yet
    begins: str = ""  # the day the act started, "" when that is not one certain day
    ends: str = ""  # the first day on which these words are no longer the law, when the source announces it
    never: str = ""  # why it is not in force at all
    gone: bool = False  # the source says that it is repealed
    repealed: str = ""  # the day from which the whole act is repealed, when the source keeps such acts
    open: tuple[str, ...] = ()  # for the reader to judge
    struck: str = ""  # why the words printed may not be the law on any day, such as a judgment: marks them, so that quoting them blocks
    starter: str = "the act"  # what started on `begins`: a provision added later has a day of its own
    doubt: str = ""  # why nobody can tell from this source whether its words are in force


@dataclass(frozen=True)
class Law:
    """An act as its source gives it today."""

    id: str
    title: str
    link: str  # for people
    url: str  # where the program read it
    retrieved: str
    body: bytes
    shown: str  # the day since when the source has had exactly this text
    current: str  # the day up to which the source says that it is kept up to date
    provisions: tuple[Provision, ...]
    one: bool = False  # one provision was asked for, not the act
    whole: bool = False  # the source tells the changes of the act, not those of each provision
    limits: tuple[str, ...] = ()  # what this source never tells, for every answer
    rules: tuple[tuple[str, str, tuple[str, ...]], ...] = ()  # (act, heading, lines) of its rules on start and older cases
    more: Callable[[str], tuple[tuple[str, str, tuple[str, ...]], ...]] | None = None  # the same from the acts that changed it after a day, fetched only for a comparison
    late: int = 10  # days that the source may be behind before a comparison is not known
    older: Callable[[Provision, str], Wording | None] | None = None  # the words of a day that today's text does not prove, from earlier editions

    def at(self, p: Provision) -> str:
        return f"{p.label} of {self.id}"


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force or unknown
    mark: str
    lines: tuple[str, ...] = ()
    unread: str = ""  # why the words of the day are not proven: blocks
    open: tuple[str, ...] = ()
    edition: str = ""  # the earlier edition that the words come from, with its address
    title: str = ""  # of the provision in that edition
    notes: tuple[str, ...] = ()  # of that edition
    later: tuple[Change, ...] = ()  # the changes after these words that today's text no longer shows


def _named(changes: Iterable[Change]) -> str:
    listed = list(changes)
    return "; ".join(map(str, listed[:MAX_NAMED])) + (f"; and {len(listed) - MAX_NAMED} more" if len(listed) > MAX_NAMED else "")


def _undated(c: Change) -> str:
    return f"a change was passed, and the source gives no day for its start: {c}. See whether it has started since"


def _unknown(why: str) -> Wording:
    return Wording("unknown", "CHECK: the source does not prove the words of this date", unread=why)


def on(law: Law, p: Provision, day: str) -> Wording:
    """The provision on a day."""
    about = f"{law.at(p)}, {_law._iso_date(day)}"
    seen = day >= law.shown  # the source showed these words on that day
    if p.never:
        return Wording("not_yet_in_force", f"NOT YET IN FORCE on this date: {p.never}")
    if p.doubt:
        return _unknown(f"{about}: {p.doubt}")
    if started := [c for c in p.coming if c.starts and c.starts <= day]:
        return _unknown(f"{about}: a change had started, and the text of the source does not hold it: {_named(started)}. Read that act")
    if p.begins and day < p.begins:
        return Wording("not_yet_in_force", f"NOT YET IN FORCE on this date: {p.starter} started on {p.begins}")
    if p.repealed and p.repealed <= day:
        return Wording("not_in_force", f"NOT IN FORCE on this date: the act is repealed from {p.repealed}")
    if p.ends and p.ends <= day:
        return _unknown(f"{about}: the source says that these words ended on {_law._iso_date(p.ends)}. Look at {law.link}")
    later = [c for c in p.changes if c.earliest > day]
    if later and (not seen or any(c.starts for c in later)):
        what = "the act was changed after that day, and the source does not say which provisions" if law.whole else "the source has only today's words, and they were changed after that day"
        return _unknown(f"{about}: {what}: {_named(later)}. The older words are not here")
    if unsure := [c for c in p.changes if day < c.sure and not c.starts and (c.firm or not seen)]:
        return _unknown(f"{about}: it is not known here whether these changes had started on that day: {_named(unsure)}. Look for their start in the acts themselves")
    since = max([p.begins, *(c.starts for c in p.changes)])
    # The last change has no day of its start: then nothing is said about the days before this one.
    undated = [c for c in p.changes if not c.starts and c.sure > since]
    told = list(p.open)
    if undated and not seen:
        told.append(f"the source gives no day for the start of {_named(undated)}. It is more than ten years older than {_law._iso_date(day)}, so it is taken as started: say so in the answer")
    if p.gone:
        return Wording("not_in_force", f"NOT IN FORCE on this date: repealed{f' from {since}' if since and not undated else ''}", open=tuple(told))
    told += [_undated(c) for c in p.coming if not c.starts and c.earliest <= day]
    return Wording("in_force", f"text of the act on {day}" if undated or not since else f"in force since {since}", p.lines, open=tuple(told))


def _found(law: Law, p: Provision, day: str) -> Wording:
    w = on(law, p, day)
    return law.older(p, day) or w if w.state == "unknown" and law.older and day < law.shown else w


def _stale(law: Law, day: str) -> dict[str, bool]:
    """A text that the source has not touched for some days can miss a change; after ten days nothing shows that it is today's."""
    if not law.current or day <= law.current:
        return {}
    old = date.fromisoformat(_law._iso_date(day)) - date.fromisoformat(_law._iso_date(law.current))
    return {f"the file of the source is of {_law._iso_date(law.current)}: a change that started after that day is not in it": old.days > law.late}


def _printed(code: str, p: Provision, w: Wording) -> str:
    source = PLACES[code].hosts[0].removeprefix(".")
    lines = w.lines or ((UNREAD,) if w.state == "unknown" else (NO_WORDS,))
    title, notes = (w.title, (f"Words of {w.edition}", *w.notes)) if w.edition else (p.title, p.notes)
    head = heading(f"{p.pid} — {p.label}{f': {title}' if title else ''}", [w.mark, *([f"CHECK: {p.struck}"] if p.struck and w.lines else [])])
    return "\n".join([head, *lines, *([""] if notes else []), *(f"{note(source)}{n}" for n in notes)])


# ---------------- commands ----------------


Read = Callable[[str, "str | None"], Law]  # (what was asked, --article) -> the act, with only the provision asked for when there is one


def _twice(law: Law) -> dict[str, bool]:
    same = law.provisions
    return {f"{law.id} has {len(same)} texts with the number {same[0].label}, in different parts of it: say which one is about your case": False} if len(same) > 1 else {}


def save_text(a: argparse.Namespace, code: str, read: Read) -> None:
    day = _law.day_asked(a.as_of)
    law = read(a.id, a.article)
    label = law.provisions[0].label if law.one else ""
    found = [(p, _found(law, p, day)) for p in law.provisions]
    unread = [w.unread for _, w in found if w.unread]
    if unread and len(unread) == len(found):
        die(unread[0], EXIT_UPSTREAM, tool=TOOL)
    gaps = {told: False for told in law.limits} | _stale(law, day) | {told: False for _, w in found for told in w.open} | (_twice(law) if label else {})
    if unread:
        gaps[f"{len(unread)} of the {len(found)} provisions have no words here, because the source does not prove them for that day. Ask for one with --article to see why"] = True
    states = {w.state for _, w in found}
    state = "in_force" if "in_force" in states else next(iter(sorted(states - {"unknown"})), "unknown")
    # A start that the source leaves open is a change nobody here can place: the text of a day is then not known to be whole.
    undated = [_undated(c) for p, w in found if w.state == "in_force" for c in p.coming if not c.starts and c.earliest <= day]
    missing = [f"{c} is not in this text" for p in law.provisions for c in p.coming if c.starts and c.starts <= day]
    for told in (*gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {law.id}: {told}", tool=TOOL)
    head = [f"# {law.title}{f', {label}' if label else ''}", "", f"- **Act:** `{law.id}`", f"- **Citation URL:** {law.link}", f"- **Text of:** {_law._iso_date(day)}", f"- **Source:** {_law.CREDITS[code]}", *(f"- **WARNING:** {g}" for g in gaps)]
    write_artifact(
        a.out,
        safe_filename(f"{law.id}{f'_{law.provisions[0].pid}' if label else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(_printed(code, p, w) for p, w in found)]) + "\n",
        kind="law",
        source_url=law.url,
        retrieved_at=law.retrieved,
        source_bytes=law.body,
        citation_url=law.link,
        version_or_as_of=day,
        extra={
            "id": law.id, "jurisdiction": code, "official": True, "article": label or None, "act_status": state, "gaps": list(gaps),
            **completeness(missing, may_lack=[*_stale(law, day), *undated], failed=any(_stale(law, day).values())),
        },
    )


def _comparison(a: argparse.Namespace, days: dict[str, str], code: str, read: Read) -> applicable.Comparison:
    _law.refuse_to_come(max(days.values()))
    law = read(a.id, a.article)
    if not law.one:
        die(f"which provision? For example `fazan compare {law.id} {PLACES[code].article}`", EXIT_USAGE, tool=TOOL)
    if law.more:
        law = replace(law, rules=law.rules + law.more(str(int(min(days.values())) - applicable.RECENT)))
    names = {day: [n for n, d in days.items() if d == day] for day in sorted(set(days.values()))}
    found = {day: [_found(law, p, day) for p in law.provisions] for day in names}
    first = min(names)
    gaps: dict[str, bool] = dict.fromkeys(law.limits, False) | _twice(law)
    body: list[str] = []
    by_words: dict[str, list[str]] = {}
    for day, ws in found.items():
        gaps |= _stale(law, day) | {told: False for w in ws for told in w.open} | {w.unread: True for w in ws if w.unread}
        by_words.setdefault("\n\n".join(_printed(code, p, w) for p, w in zip(law.provisions, ws)), []).append(day)
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", words, ""]
    recent = str(int(first) - applicable.RECENT)
    here = {act for act, _, _ in law.rules}
    acts = list({c.name: c for c in [*(c for p in law.provisions for c in p.changes), *(c for ws in found.values() for w in ws for c in w.later)] if (c.starts or c.made) > recent[: len(c.starts or c.made)] and c.key not in here}.values())
    if acts:
        gaps[f"what these acts say about older cases could not be read here: {_named(reversed(acts))}. Open them and look for a rule on their start and on older cases"] = False
    rules: list[str] = []
    for act in dict.fromkeys(act for act, _, _ in law.rules):
        rules += [f"## {act}", ""]
        for told, lines in ((h, lines) for one, h, lines in law.rules if one == act):
            rules += [told, *lines, ""]
    label = law.provisions[0].label
    return applicable.Comparison(
        act=law.id,
        article=label,
        title=f"{law.title}, {label}",
        body=[*body, RULES, "", *rules],
        act_status={name: next((w.state for w in found[day] if w.state != "in_force"), "in_force") for name, day in days.items()},
        differs=len({tuple((w.state, w.lines) for w in ws) for ws in found.values()}) > 1,
        changing_acts=[{"id": act, "rules": sum(one == act for one, _, _ in law.rules)} for act in dict.fromkeys(act for act, _, _ in law.rules)],
        gaps=gaps,
        source_url=law.url,
        citation_url=law.link,
        recent=list(dict.fromkeys(act for act, _, _ in law.rules)),
        own={"official": True},
    )


def _search(a: argparse.Namespace, code: str, find: Callable[[str], list[dict[str, str]]]) -> None:
    query = " ".join(a.query.split())
    if not any(c.isalnum() for c in query):
        die("write one or more words of the title", EXIT_USAGE, tool=TOOL)
    rows = find(query)
    if not rows:
        die(f"No law in force of {PLACES[code].name} has {query!r} in its title. A law that was repealed is not in this source", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def ranked(rows: list[dict[str, str]], query: str) -> list[dict[str, str]]:
    """Laws with all the words in their title: the exact title first, acts that only change others last, short titles before long ones."""
    words = query.lower().split()
    held = [r for r in rows if all(w in r["title"].lower() for w in words)]
    changes = ("endring", "ändring", "änderung")
    return sorted(held, key=lambda r: (query.lower() not in r["title"].lower(), any(c in r["title"].lower() for c in changes), len(r["title"])))


def add_parser(top: Any, code: str, about: str, read: Read, find: Callable[[str], list[dict[str, str]]], older: str = "The source has no older wordings") -> Any:
    """The commands of the country, for one that adds some of its own."""
    c = PLACES[code]
    sub = top.add_parser(code, help=about).add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by the words of its title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=lambda a: _search(a, code, find))
    p = sub.add_parser("text", help="A provision, or a whole act, as it stands today, or on an earlier day when nothing changed it since")
    p.add_argument("id", help=f"{c.example}, or the address of the act")
    p.add_argument("--article", help=f"the number of a provision, such as {c.article}")
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=lambda a: save_text(a, code, read))
    p = applicable.add_parser(sub, "Whether today's words already stood on the dates of a case. " + older, lambda a, days: _comparison(a, days, code, read))
    p.add_argument("id")
    p.add_argument("--article")
    return sub


def absent(law: str, article: str, link: str) -> None:
    die(f"{law} has no {article} today: look at {link}. A provision that was removed is not in this source", EXIT_NOT_FOUND, tool=TOOL)
