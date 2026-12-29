"""The laws of the Australian states from their official sites, most of them CC BY 4.0: `fazan law au-qld search|text|applicable`, and the
others in the same way.

Each state has a module for its files, named in `READERS`, with a `Book` and a function `search`. What stands here is the same for all:
the provisions of a file, a law through its versions, and the commands.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from functools import cached_property
import importlib
import re
from typing import Any, Iterable, Iterator

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, cached_get, die, emit, info, now_iso, safe_filename, write_artifact
from fazan.act import recognise
from fazan.au import _BY_SCHEDULE, OUR_NOTE, _choose, _day8, _downloaded, _iso, _key, _label, _passage, _years_before
from fazan.passages import RULES, SECTION, heading, note
from fazan.regions import AUSTRALIA, REGIONS

TOOL = "law"
NEVER = "9999"  # the year Tasmania gives to a change without a day of its start
SETTLED = 10  # years after its making; a section of an act that has not started by then is not looked for
MAX_MAKERS = 6  # amending acts read for the rules of one comparison
LIMITS = (
    "court rulings, federal law, changes that another law makes without altering this text (modifications), and changes so new that the site has not worked them in are not shown here. "
    "Say in the answer whether you looked for them"
)
_AIMED = re.compile(r"\b(?:transitional|savings?|validation provisions?|declaratory|application of (?:the )?(?:amendments?|amending))\b", re.I)
_CHANGES = re.compile(r"(?:Repeal|Expiry) of (?:this )?Act$|(?:Amendment|Replacement|Omission|Insertion|Renumbering|Relocation) of ", re.I)  # the title of a provision that only changes a text


@dataclass(frozen=True)
class Site:
    host: str
    contents: str = ""  # the name the platform gives to the list of versions of one law
    index: str = ""  # and to the index of titles
    sorts: bool = False  # whether that index can sort by title
    marks_unstarted: bool = True  # or the reader finds out itself what had not started


READERS = {"au-qld": "au_states_xml", "au-tas": "au_states_xml", "au-sa": "au_states_sa", "au-wa": "au_states_wa", "au-nt": "au_states_nt", "au-vic": "au_states_vic"}  # state -> its module, with a Book and a function search


def fetch(url: str, *, every: float = 1.5, **params: str) -> tuple[int, bytes, dict[str, str], str]:
    return cached_get(url, params=params or None, timeout=120.0, ttl_s=_law.FRESH_S, min_interval_s=every, tool=TOOL)


# ---------------- a file: its provisions ----------------


@dataclass
class Unit:
    """A section, a clause of a schedule, or the text that stands under another heading."""

    key: str  # 57a, sch-1-302
    label: str
    title: str
    place: str = ""  # the headings above it
    lines: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    state: str = ""  # "gone" or "unstarted", as the file marks it
    kind: str = ""  # what the file calls it: transitional, commence, amend
    makers: dict[str, str] = field(default_factory=dict)  # act that changed it -> the day of its start, "" when the file does not tell
    above: frozenset[str] = frozenset()  # acts that wrote the headings above it, or that these name

    @property
    def plain(self) -> str:
        return "\n".join(self.lines)

    @property
    def headed(self) -> str:
        return f"{self.key} — {self.label}" + (f": {self.title}" if self.title else "")


NO_IMAGE = "[IMAGE without a description: see the page]"
_CONTROL = {n: bytes([n]).decode("cp1252", "ignore") for n in range(0x80, 0xA0)}  # Tasmania writes its dashes as signs of Windows


def _clean(text: str) -> str:
    return " ".join(text.translate(_CONTROL).replace("\u2011", "-").split())


class File:
    """The text of one version of a law, or of an amending law as it was made."""

    @property
    def start(self) -> str:
        return _day8(self.facts.get("first.valid.date"))

    @property
    def made(self) -> str:
        return _day8(self.facts.get("assent.date"))

    @property
    def title(self) -> str:
        return _clean(self.facts.get("title", ""))

    @cached_property
    def by_key(self) -> dict[str, list[Unit]]:
        """Its provisions. A number can stand twice in one law. A schedule holds all that stands under it."""
        out: dict[str, list[Unit]] = {}
        for unit in self.units:
            out.setdefault(unit.key, []).append(unit)
        for key in [k for k in out if _BY_SCHEDULE.fullmatch(k)]:
            top = out[key][0]
            whole = Unit(key, top.label, top.title, top.place, list(top.lines), list(top.notes), top.state, top.kind, dict(top.makers), top.above)
            for unit in self.units:
                if unit.key.startswith(f"{key}-"):
                    whole.makers |= unit.makers
                    if unit.state:
                        whole.notes.append(f"{unit.label} is {'marked as repealed, expired or spent' if unit.state == 'gone' else 'not in force yet, so left out above'}")
                        continue
                    if unit.lines:
                        whole.lines += [f"{OUR_NOTE}{unit.label}{f': {unit.title}' if unit.title else ''}", *unit.lines]
                    whole.notes += unit.notes
            out[key] = [whole]
        return out

    def rules(self) -> Iterator[Unit]:
        """Its transitional, saving and application provisions."""
        for u in self.units:
            if u.lines and not u.state and u.kind not in ("amend", "padef") and not _CHANGES.match(u.title) and (u.kind.startswith("transition") or _AIMED.search(f"{u.place} {u.title}")):
                yield u


# ---------------- a law through its versions ----------------


@dataclass(frozen=True)
class Version:
    start: str
    end: str  # the first day after it; "" for the last one


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force or unknown
    units: tuple[Unit, ...]
    mark: str
    why: str = ""  # what is open
    version: Version | None = None

    @property
    def plain(self) -> str:
        return "\n\n".join(u.plain for u in self.units) if self.state == "in_force" else self.state

    def printed(self, source: str) -> str:
        out = []
        for n, u in enumerate(self.units):
            head = u.headed if self.state != "not_yet_in_force" else f"{u.key} — {u.label}"
            if n:  # the number of a passage is there once in a file
                head = head.replace(" — ", f"-no-{n + 1} — ", 1)
            lines = u.lines if self.state == "in_force" else ["[could not be read]" if self.state == "unknown" else "[no words on this date]"]
            out.append("\n".join([heading(head, [self.mark]), *lines, *(f"{note(source)}{told}" for told in u.notes)]))
        return "\n\n".join(out)


def _book(asked: str, source: str = "") -> Book:
    found = recognise(asked)
    if found is None or found.source not in READERS:
        if source in READERS:
            r = REGIONS[source]
            die(
                f"{asked!r} is not a {r.name} law number: write it as {r.example}, or give its address on the site. "
                f"Find it with `fazan search --in {r.code} WORDS`",
                EXIT_USAGE,
                tool=TOOL,
            )
        known = ", ".join(f"{REGIONS[code].example} ({REGIONS[code].name})" for code in READERS)
        die(
            f"{asked!r} is not the number of a law of an Australian state or territory known here: write {known}. "
            "Find it with `fazan search --in STATE WORDS` (`fazan search --in list` shows all codes)",
            EXIT_USAGE,
            tool=TOOL,
        )
    if source in READERS and found.source != source:
        die(f"{asked} is a law of {REGIONS[found.source].name}: use `fazan law {found.source}`", EXIT_USAGE, tool=TOOL)
    return importlib.import_module(f"fazan.{READERS[found.source]}").Book(found.source, found.id)


class Book:
    site: Site
    title = ""
    ended = ""  # the first day on which the whole law was over
    ender = "the site does not say here which act ended it"
    versions: list[Version]
    waiting = False  # a change that has no day of its start yet

    def __init__(self, code: str, number: str) -> None:
        self.code, self.id = code, number
        self.number = number.partition("/")[2]
        self.files: dict[str, File | str] = {}
        self.open_site()
        self.host = self.site.host.removeprefix("www.")

    # what a state has to say

    def open_site(self) -> None:
        """Reads the list of versions."""
        raise NotImplementedError

    @property
    def year(self) -> str:
        """In which the law was made."""
        raise NotImplementedError

    def page(self, version: Version | None = None) -> str:
        """The address for people."""
        raise NotImplementedError

    def file(self, version: Version) -> File | str:
        """Its text, or why it cannot be read."""
        raise NotImplementedError

    def as_made(self, maker: str) -> tuple[File | None | str, str]:
        """(an act that changed the law, as it was made; the address for people)."""
        raise NotImplementedError

    @property
    def start(self) -> tuple[str, list[Unit]]:
        """(a day on which all of the act had started, "" when that is not known; the texts that say so). Asked where the site does not mark what had not started."""
        return "", []

    def unproven(self, day: str) -> str:
        """Why it is not known that a provision had started; "" when it is, or when the site marks it itself."""
        return ""

    # what follows from it

    def at(self, day: str) -> Version | None:
        """The version of a day; None when the site has none or two for it."""
        fits = [v for v in self.versions if v.start <= day and (not v.end or day < v.end)]
        return fits[0] if len(fits) == 1 else None

    @property
    def read(self) -> list[File]:
        """The texts read so far, the oldest first."""
        return [f for _, f in sorted(self.files.items()) if isinstance(f, File)]

    @cached_property
    def newest(self) -> File | None:
        now = _law._today8()
        last = next((v for v in reversed(self.versions) if v.start <= now), None)
        file = self.file(last) if last else None
        return file if isinstance(file, File) else None

    @cached_property
    def made(self) -> str:
        return next((f.made for f in ([self.newest] if self.newest else []) + self.read if f.made), "")

    # -- one provision on a day

    def _bare(self, units: tuple[Unit, ...], state: str, mark: str, why: str = "", version: Version | None = None) -> Wording:
        return Wording(state, tuple(Unit(u.key, u.label, u.title, notes=u.notes if state == "not_in_force" else []) for u in units), mark, why, version)

    def _open(self, units: tuple[Unit, ...], why: str, version: Version | None = None) -> Wording:
        return self._bare(units, "unknown", "CHECK: the site leaves open what it said on this date", f"{units[0].label}: {why}. Look at {self.page(version)}", version)

    def whole(self, day: str, units: tuple[Unit, ...] = (Unit("act", "The whole act", ""),)) -> Wording | tuple[Version, File]:
        """The version of a day, or why no provision can have words then."""
        if self.ended and day >= self.ended:
            return self._bare(tuple(Unit(u.key, u.label, u.title) for u in units), "not_in_force", f"NOT IN FORCE on this date: the whole act was repealed or expired, from {self.ended}")
        version = self.at(day)
        if version is None and day < self.versions[0].start:
            if day[:4] < self.year or self.made and day < self.made:
                return self._bare(units, "not_yet_in_force", f"NOT YET IN FORCE on this date: the act was made {f'on {self.made}' if self.made else 'in ' + self.year}")
            if not self.site.marks_unstarted and day < self.start[0]:
                return self._bare(units, "not_yet_in_force", f"NOT YET IN FORCE on this date: the act started on {self.start[0]}")
            return self._open(units, f"the texts of the site begin on {_iso(self.versions[0].start)}, and the act is older than that. It does not say here what was in force on {_iso(day)}")
        if version is None:
            return self._open(units, f"the site has no single version for {_iso(day)}")
        file = self.file(version)
        if isinstance(file, str):
            return self._open(units, f"version of {_iso(version.start)}: {file}", version)
        if self.site.marks_unstarted and file.facts.get("in.force") not in ("allinforce", "partuncommenced"):
            return self._open(units, f"the site calls the version of {_iso(version.start)} {file.facts.get('in.force')!r}, which is not known here", version)
        return version, file

    def on(self, key: str, day: str, some: tuple[Unit, ...]) -> Wording:
        """some: the provision as another version has it, for its name."""
        whole = self.whole(day, some)
        if isinstance(whole, Wording):
            return whole
        version, file = whole
        units = tuple(file.by_key.get(key, ()))
        if not units:
            earlier = any(key in f.by_key for f in self.read if f.start < version.start)
            if earlier:
                return self._bare(some, "not_in_force", "NOT IN FORCE on this date: no longer in the act", "", version)
            return self._bare(some, "not_yet_in_force", "NOT YET IN FORCE on this date: not in the act yet", "", version)
        standing = tuple(u for u in units if u.state != "gone") or units
        if standing[0].state == "gone":
            return self._bare(standing, "not_in_force", "NOT IN FORCE on this date: the site marks it as repealed, expired or spent", "", version)
        if any(u.state == "unstarted" for u in standing):
            if len(standing) > 1:
                return self._open(standing, "the act has this number twice, and one of the two had not started", version)
            return self._bare(standing, "not_yet_in_force", "NOT YET IN FORCE on this date: the site marks it as not started", "", version)
        if not any(u.lines for u in standing):
            return self._open(standing, "the file prints no words here", version)
        return self.held(standing, day, version)

    def held(self, units: tuple[Unit, ...], day: str, version: Version) -> Wording:
        """The words that the version of a day prints, unless they may not have started.

        In the first version a section can still wait for its start; with a later one, two years are given, as in the federal register."""
        if (told := self.unproven(day)) and int(day) < int(self.versions[0].start) + 20000:
            return self._open(units, told, version)
        return Wording("in_force", units, f"text of the act since {version.start}", "", version)

    # -- the rules on older cases

    def speaks(self, rule: Unit, made: File) -> bool:
        """Whether a rule in an act that changed several laws can be about this one. A reader that knows better says so."""
        return True

    def rules(self, key: str, makers: list[str], new: bool) -> tuple[Rules, dict[str, bool]]:
        """(act -> its title, the passages printed, how many of them are rules on older cases; what is open).

        A state writes the rules on a change into the changed act itself, or keeps them in the act that made the change. new: the act
        itself was young at the time of the case, so its own first rules count too."""
        out, gaps, covered = own_rules(self, key, makers, new)
        return _rules(self, key, makers, covered, out, gaps)

    def find(self, said: str, days: Iterable[str]) -> tuple[str, tuple[Unit, ...], str]:
        """(key, the provision in the newest text that has it, what to say about its number); ends the run when no text of these days has it."""
        key = _key(said)
        texts = [self.newest] if self.newest else []
        unread = []
        for day in sorted(days, reverse=True):
            if version := self.at(day):
                file = self.file(version)
                if isinstance(file, str):
                    unread.append(day)
                elif file not in texts:
                    texts.append(file)
            elif not (self.ended and day >= self.ended):
                unread.append(day)
        inside = {k: tuple(f.by_key[k]) for f in reversed(texts) for k in f.by_key if (held := _BY_SCHEDULE.match(k)) and k[held.end() + 1 :] == key}
        for file in texts:
            if key in file.by_key:
                inside = {k: u for k, u in inside.items() if any(re.search(r"\bcode\b", x.title, re.I) for f in texts for x in f.by_key.get(_BY_SCHEDULE.match(k)[0], ()))}
                also = f"{_label(key)} of the act itself is shown. The code in its schedule has that number too: {' and '.join(u[0].label for u in inside.values())}. See which one is meant" if inside else ""
                return key, tuple(file.by_key[key]), also
        if len(inside) == 1:  # the Criminal Code is the schedule of an act: people write section 302
            return (*next(iter(inside.items())), "")
        if inside:
            die(f"{self.id} has {key} in several schedules: write {' or '.join(repr(u[0].label) for u in inside.values())}", EXIT_USAGE, tool=TOOL)
        if unread:
            return key, (Unit(key, _label(key), ""),), ""
        shown = ", ".join(_iso(day) for day in sorted(days))
        die(f"{self.id} has no {_label(key)} in the versions read for {shown}: look at {self.page()}", EXIT_NOT_FOUND, tool=TOOL)


def _article(a: argparse.Namespace) -> str:
    """The provision asked for, also when it stands in the address: "...#sec.57" in Queensland, "...#GS20@EN" in Tasmania."""
    found = recognise(a.id)
    held = re.fullmatch(r"#(?:sec\.|GS)?(\w+)(?:@.*)?", found.provision) if found else None
    return a.article or (held[1] if held else "")


# ---------------- commands ----------------


def cmd_search(a: argparse.Namespace) -> None:
    code = a.source
    if code not in READERS:
        _law.which("au-states", "Australian state or territory", AUSTRALIA, plural="Australian states and territories")
    words = re.findall(r"[^\W_]+", a.query)
    if not [w for w in words if w.lower() not in ("and", "or", "not")]:
        die("write one or more words of the title", EXIT_USAGE, tool=TOOL)
    rows = importlib.import_module(f"fazan.{READERS[code]}").search(code, words, a.limit)
    if not rows:
        die(f"No law of {REGIONS[code].name} has {a.query!r} in its title. Federal law: `fazan search --in au`", EXIT_NOT_FOUND, tool=TOOL)
    for row in rows[: a.limit]:
        emit(row)


def _said(file: File) -> list[str]:
    """Notes of the site that change how the text is to be read. What is still to start is told apart."""
    return [t for t in file.said if not t.startswith("Amendments not yet in force")]


def cmd_text(a: argparse.Namespace) -> None:
    dated = re.search(r"/(\d{4}-\d\d-\d\d)/", a.id)  # the day in an address counts
    day = _law.day_asked(a.as_of or (dated[1] if dated else None))
    book = _book(a.id, getattr(a, "source", ""))
    article = _article(a)
    gaps = [LIMITS]
    if article:
        key, some, also = book.find(article, [day])
        gaps += [also] if also else []
        found = [book.on(key, day, some)]
    else:
        whole = book.whole(day)
        if isinstance(whole, Wording):
            found = [whole]
        else:
            found, seen = [], {}
            for unit in whole[1].units:
                if not unit.lines and not unit.state:
                    continue
                seen[unit.key] = n = seen.get(unit.key, 0) + 1
                own = Unit(unit.key if n == 1 else f"{unit.key}-no-{n}", unit.label, unit.title, "", unit.lines, unit.notes)
                if unit.state == "gone":
                    found.append(book._bare((own,), "not_in_force", "NOT IN FORCE on this date: the site marks it as repealed, expired or spent", "", whole[0]))
                elif unit.state == "unstarted":
                    found.append(book._bare((own,), "not_yet_in_force", "NOT YET IN FORCE on this date: the site marks it as not started", "", whole[0]))
                else:
                    found.append(book.held((own,), day, whole[0]))
    if all(w.state == "unknown" for w in found):
        die(f"{book.id}, {_iso(day)}: {found[0].why}", EXIT_UPSTREAM, tool=TOOL)
    version = found[0].version
    file = book.files.get(version.start) if version else None
    file = file if isinstance(file, File) else None
    state = next((s for s in ("in_force", "not_yet_in_force", "not_in_force") if any(w.state == s for w in found)), "unknown")
    if state == "in_force" and file:
        gaps += [f"the site says of this version: {t}" for t in _said(file)] + ([told] if (told := book.unproven(day)) else [])
    if len(found) == 1 and len(found[0].units) > 1:
        gaps.append(f"the act has {len(found[0].units)} provisions with the number {found[0].units[0].label}: say which one is about your case")
    for told in (*gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {book.id}: {told}", tool=TOOL)
    unit = found[0].units[0] if article else None
    page = book.page(version)
    retrieved = file.retrieved if file else now_iso()
    head = [
        f"# {(file.title if file else '') or book.title}{f', {unit.label}' if unit else ''}", "", f"- **Act:** `{book.id}`", f"- **Citation URL:** {page}", f"- **Text of:** {_iso(day)}",
        *([f"- **Version:** from {_iso(version.start)}"] if version else []),
        f"- **Source:** {_law.CREDITS[book.code]} {_downloaded(retrieved).capitalize()}.", *(f"- **WARNING:** {g}" for g in gaps),
    ]
    write_artifact(
        a.out,
        safe_filename(f"{book.id}{f'_{unit.key}' if unit else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(w.printed(book.host) for w in found)]) + "\n",
        kind="law",
        source_url=file.url if file else page,
        retrieved_at=retrieved,
        source_bytes=file.body if file else None,
        citation_url=page,
        version_or_as_of=day,
        extra={"id": book.id, "jurisdiction": book.code, "official": True, "article": unit.label if unit else None, "act_status": state, "gaps": gaps, "unmerged_changes": []},
    )


Rules = dict[str, tuple[str, list[str], int]]


def own_rules(book: Book, key: str, makers: list[str], new: bool) -> tuple[Rules, dict[str, bool], set[str]]:
    """(the rules on older cases that the act itself holds, what is open, the acts of `makers` that wrote one of them)."""
    wanted = set(makers)
    file = book.newest or (book.read[-1] if book.read else None)
    if file is None:
        return {}, {}, set()
    out: Rules = {}
    gaps: dict[str, bool] = {}
    own = [u for u in file.rules() if u.key != key and (wanted & (u.above | set(u.makers)) or new and not u.makers and not u.above)]
    fit, rest = _choose(own, key)
    if rest:
        gaps[f"the act has more rules on the change from older to newer law, which do not name this provision: {'; '.join(f'{u.label} ({u.title})' for u in rest[:12])}{f' and {len(rest) - 12} more' if len(rest) > 12 else ''}. See whether one is about your case"] = False
    if fit:
        out[book.id] = ("the act itself", [_passage(u, key) for u in fit], len(fit))
    return out, gaps, {m for u in own for m in wanted & (u.above | set(u.makers))}


def _rules(book: Book, key: str, makers: list[str], covered: set[str], out: Rules, gaps: dict[str, bool]) -> tuple[Rules, dict[str, bool]]:
    """Adds what the acts that made the changes say themselves."""
    for n, maker in enumerate(makers):
        if n == MAX_MAKERS:
            gaps[f"these laws changed the provision too, and their own rules were not read: {', '.join(makers[n:])}"] = True
            break
        read, where = book.as_made(maker)
        if not isinstance(read, File):
            gaps[f"{maker} changed this provision, and its own text could not be read here: {read or 'the site has none as it was made'}. Look at {where} for rules on older cases"] = maker not in covered
            continue
        aimed = [u for u in read.rules()]
        fit, rest = _choose([u for u in aimed if book.speaks(u, read)], key)
        rest += [u for u in aimed if not book.speaks(u, read)]
        begins = [u for u in read.units if u.lines and u not in fit and not u.key.startswith("sch") and re.search(r"\bcommence", u.title, re.I)][:1]
        if rest:
            gaps[f"{maker} ({read.title}) has more rules on older cases, not printed here: {'; '.join(f'{u.label} ({u.title})' for u in rest[:10])}. See whether one is about your case: {where}"] = False
        elif not aimed and maker not in covered:
            gaps[f"no transitional provision was found in {maker} ({read.title}), which changed this provision, nor in the act itself: look at {where}"] = False
        out[f"{book.code}/{maker}"] = (read.title, [_passage(u, key) for u in (*begins, *fit)] or [f"{OUR_NOTE}it was read, and it has no rule on older cases that speaks of this provision"], len(fit))
    return out, gaps


def _year(maker: str) -> str:
    """Of act-2023-050 or no-50-of-2023."""
    return re.search(r"(?<=-of-)\d{4}$|(?<=^act-)\d{4}|(?<=^s[lr]-)\d{4}|$", maker)[0]


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    article = _article(a)
    if not article:
        die(f"which section? For example `fazan compare {a.id} 1` or `fazan compare {a.id} \"Schedule 1\"`", EXIT_USAGE, tool=TOOL)
    _law.refuse_to_come(max(days.values()))
    book = _book(a.id)
    names = {day: [n for n, d in days.items() if d == day] for day in sorted(set(days.values()))}
    key, some, also = book.find(article, names)
    found = {day: book.on(key, day, some) for day in names}
    first, last = min(names), max(names)
    gaps: dict[str, bool] = {LIMITS: False} | ({also: False} if also else {})
    for day, w in found.items():
        if w.why:
            gaps[w.why] = True
        if w.state != "in_force":
            continue
        gaps |= {f"the site says of the version of {_iso(w.version.start)}: {t}": False for t in _said(book.files[w.version.start])}
        if told := book.unproven(day):
            gaps[told] = False
        if len(w.units) > 1:
            gaps[f"the act has {len(w.units)} provisions with the number {w.units[0].label}: say which one is about your case"] = False
    if book.ended and last >= book.ended:
        gaps[f"the act ended on {_iso(book.ended)}, and {book.ender}: that act can keep the older words for older cases. Look for its savings and transitional provisions"] = False

    body: list[str] = []
    runs: list[tuple[list[str], Wording]] = []  # days in a row with the same words
    for day, w in found.items():
        if runs and (runs[-1][1].state, runs[-1][1].plain) == (w.state, w.plain) and (w.state == "in_force" or runs[-1][1].mark == w.mark):
            runs[-1][0].append(day)
        else:
            runs.append(([day], w))
    for same, w in runs:
        body += [*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", w.printed(book.host), ""]

    since = _years_before(first, 3)
    known = {day: {m: d for u in (book.files[w.version.start].by_key.get(key, ()) if w.version and isinstance(book.files.get(w.version.start), File) else ()) for m, d in u.makers.items()} for day, w in found.items()}
    before = known[first]
    told_at_first = found[first].version is not None and found[first].state != "unknown"
    every: dict[str, str] = {}
    for makers in known.values():
        every |= makers
    within = [m for m, d in every.items() if (first < d <= last if d else m not in before if told_at_first else _year(m) >= first[:4])]
    recent = [m for m, d in every.items() if m not in within and (since < d <= first if d else _year(m) >= since[:4])]
    differs = len({(w.state, w.plain) for w in found.values()}) > 1
    ended = {day for day in names if book.ended and day >= book.ended}
    # The start of the act, or of a section of it, is no change by another law.
    waiting = {day for day, w in found.items() if w.state == "not_yet_in_force" and "not in the act yet" not in w.mark}
    changed = len({(w.state, w.plain) for day, w in found.items() if day not in ended | waiting}) > 1
    if changed and not within and all(w.state != "unknown" for w in found.values()):
        gaps["the words or the status changed, and the history of the provision does not name the law that did it: look at the legislative history of the act"] = False
    order = sorted(within, reverse=True) + sorted(recent, reverse=True)
    rules, more = book.rules(key, order, bool(book.made) and book.made > since)
    gaps |= more
    if not book.site.marks_unstarted and any(w.state in ("in_force", "unknown") for w in found.values()) and any(book.unproven(day) for day in names):
        starts = [_passage(u, key) for u in book.start[1]]
        if starts:
            rules["start"] = ("when the act started", starts, 0)
    printed = [line for act, (title, passages, _) in rules.items() for line in (f"## {act}: {title}", "", *("\n".join([p, ""]) for p in passages))]

    now = _law._today8()
    notes = [f"a change of the act is to come on {_iso(v.start)}" for v in book.versions if v.start > now][:4]
    if book.waiting:
        notes.append("the site lists a change of the act that has no day of its start yet")
    if book.newest:
        notes += [t for t in book.newest.said if t.startswith("Amendments not yet in force")]
    acts = REGIONS[book.code]
    shown = next((w.version for w in reversed(found.values()) if w.version), None)
    held = book.files.get(shown.start) if shown else None
    notes.append(f"{acts.name}'s site, {_downloaded(held.retrieved if isinstance(held, File) else now_iso())}")
    label = next((w.units[0].label for w in found.values() if w.state == "in_force"), some[0].label)
    return applicable.Comparison(
        act=book.id,
        article=label,
        title=f"{book.title}, {label}",
        body=[*body, RULES, "", *printed],
        act_status={name: found[day].state for name, day in days.items()},
        differs=differs,
        changing_acts=[{"id": act, "rules": rules[act][2]} for act in rules if act != "start"] + [{"id": f"{book.code}/{m}", "rules": None} for m in order if f"{book.code}/{m}" not in rules],
        gaps=gaps,
        source_url=held.url if isinstance(held, File) else book.page(),
        citation_url=book.page(shown),
        notes=notes,
    )


def add_parser(top: Any) -> None:
    named = ", ".join(REGIONS[code].name for code in READERS)
    p = top.add_parser("au-states", aliases=list(READERS), help=f"Laws of Australian states and territories: {named}. Use the code of the state or territory in place of au-states. No federal law (au) and no court rulings")
    sub = p.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find laws by words of their title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A section or a whole law as it stood on a day")
    p.add_argument("id", help="au-qld/act-2008-073, or its address on the site")
    p.add_argument("--article", help='57A, "Schedule 1", "Schedule 1 section 302"')
    p.add_argument("--as-of", help="YYYY-MM-DD or YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the rules on older cases", comparison)
    p.add_argument("id")
    p.add_argument("--article")
