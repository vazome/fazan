"""The laws of the Australian states from their official sites, most of them CC BY 4.0: `fazan law au-qld search|text|applicable`, and the
others in the same way.

Queensland and Tasmania are read here. The states in `READERS` have a module of their own for their files, and share the commands.
The sites of these two run on one platform. It lists every version of a law with the days it held, and gives each as XML with the history of
every section. Queensland marks sections that have not started; Tasmania prints them like the others, so there the proclamations are
read. Queensland has its older versions only as converted PDFs, without sections: for those days the comparison stays incomplete.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from functools import cached_property
import importlib
import json
import re
from typing import Any, Iterable, Iterator

from lxml import etree

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, now_iso, safe_filename, write_artifact
from fazan.act import recognise
from fazan.au import _BY_SCHEDULE, _SCHEDULE, OUR_NOTE, _choose, _day8, _downloaded, _iso, _key, _label, _passage, _schedule_key, _slug, _years_before
from fazan.passages import RULES, SECTION, heading, note
from fazan.regions import AUSTRALIA, REGIONS

TOOL = "law"
NEVER = "9999"  # the year Tasmania gives to a change without a day of its start
SETTLED = 10  # years after its making; a section of an act that has not started by then is not looked for
MAX_MAKERS = 6  # amending acts read for the rules of one comparison
MAX_PROCLAMATIONS = 4
LIMITS = (
    "court rulings, federal law, changes that another law makes without altering this text (modifications), and changes so new that the site has not worked them in are not shown here. "
    "Say in the answer whether you looked for them"
)
_AIMED = re.compile(r"\b(?:transitional|savings?|validation provisions?|declaratory|application of (?:the )?(?:amendments?|amending))\b", re.I)
_CHANGES = re.compile(r"(?:Repeal|Expiry) of (?:this )?Act$|(?:Amendment|Replacement|Omission|Insertion|Renumbering|Relocation) of ", re.I)  # the title of a provision that only changes a text
_QLD_HOLDERS = {"chapter", "part", "division", "subdivision", "schedules", "schedule", "codechapter", "codechapterdivision", "codechaptersubdivision", "clausegroup", "body", "wrapper"}
_TAS_HOLDERS = {"PART", "DIVISION", "SUBDIVISION", "CHAPTER", "C.CHAPTER", "SCHEDULE", "S.PART", "S.DIVISION", "APPENDIX", "FORM", "BODY", "TAIL"}
_GONE = {"repealed", "expired", "omitted", "YESOMIT", "YESSPENT"}  # spent: amendments of other laws, already carried out


@dataclass(frozen=True)
class Site:
    host: str
    contents: str = ""  # the name the platform gives to the list of versions of one law
    index: str = ""  # and to the index of titles
    sorts: bool = False  # whether that index can sort by title
    marks_unstarted: bool = True  # or the reader finds out itself what had not started


SITES = {
    "au-qld": Site("www.legislation.qld.gov.au", "OQPC-TocDataSource", "OQPC-FragTocRelationIdxDatasource", True, True),
    "au-tas": Site("www.legislation.tas.gov.au", "EnAct-TocDataSource", "EnAct-FragTocRelationIdxDatasource", False, False),
}


READERS = {"au-sa": "au_states_sa", "au-wa": "au_states_wa", "au-nt": "au_states_nt", "au-vic": "au_states_vic"}  # state -> its module, with a Book and a function search
CODES = (*SITES, *READERS)


# ---------------- asking a site ----------------


def fetch(url: str, *, every: float = 1.5, **params: str) -> tuple[int, bytes, dict[str, str], str]:
    return cached_get(url, params=params or None, timeout=120.0, ttl_s=_law.FRESH_S, min_interval_s=every, tool=TOOL)


def _get(code: str, path: str, **params: str) -> tuple[int, bytes, dict[str, str], str]:
    return fetch(f"https://{SITES[code].host}/{path}", **params)


def _data(code: str, **params: str) -> dict[str, Any] | None:
    """An answer of the platform. None when it says that it has no such record: it does so with HTTP 500 and these words."""
    status, body, _, address = _get(code, "projectdata", **params)
    if status == 500 and b"contains 0 records" in body:
        return None
    try:
        told = json.loads(body) if status == 200 else None
    except ValueError:
        told = None
    if not isinstance(told, dict):
        die(f"{SITES[code].host} gave no usable answer for {address} (HTTP {status}). If the page asks for a check that you are human, that check is yours to make; else try again later", EXIT_UPSTREAM, tool=TOOL)
    return told


def _plain(value: Any) -> str:
    """The platform wraps most values in {"__type__": ..., "__value__": ...}."""
    if isinstance(value, dict):
        value = value.get("__value__")
    return " ".join(str(value).split()) if value is not None else ""


def _listed(value: Any) -> list[dict[str, Any]]:
    """One row comes without the list around it."""
    return [row for row in (value if isinstance(value, list) else [value]) if isinstance(row, dict)]


def _titles(code: str, words: list[str], limit: int, *, repealed: bool = False) -> list[dict[str, Any]]:
    words = [w for w in words if w.lower() not in ("and", "or", "not")]  # signs of its search language, which it cannot take as words
    now = f"{_law._today8()}000000"
    kinds = 'PrintType=("act.reprint" OR "reprint")'
    said = f"({kinds} AND Repealed=Y)" if repealed else f"({kinds} AND Repealed=N AND PitValid=@pointInTime({now}))"
    if code == "au-tas" and not repealed:
        said = f"({kinds} AND PitValid=@pointInTime({now}) AND Repealed<>Y)"
    order = {"sortField": "sort.title", "sortDirection": "asc"} if SITES[code].sorts else {}
    told = _data(code, ds=SITES[code].index, start="1", count=str(limit), **order, expression=f"{said} AND Title=({' AND '.join(words)})", subset="search")
    if told is None:
        return []
    if "totalCount" not in told:
        die(f"{SITES[code].host} answered a search without a list; try again later", EXIT_UPSTREAM, tool=TOOL)
    return _listed(told.get("data"))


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


def _raw(e: Any) -> str:
    """The words inside a paragraph, without the notes on its history."""
    if not isinstance(e.tag, str) or e.tag in ("historynote", "HOWAFFECTED"):
        return ""
    if e.tag == "DATE" and e.get("DAY"):  # Tasmania keeps a date in the attributes only
        return f"{e.get('DAY')} {(e.get('MONTH') or '').capitalize()} {e.get('YEAR')}"
    if e.tag in ("GRAPHIC", "EQUATION", "graphic", "image", "formula"):
        return f" {NO_IMAGE} "
    out = (e.text or "") + "".join(_raw(c) + (c.tail or "") for c in e)
    if e.tag in ("sup", "SUPER") and out.strip():
        return "^" + out
    return f'"{out}"' if e.tag == "QUOTE" and out.strip() else out


def _flat(e: Any) -> str:
    return _clean(_raw(e))


def _act_id(year: str, number: str) -> str:
    return f"act-{year}-{int(number):03d}"


class _Reader:
    """Turns the elements of one provision into lines."""

    def __init__(self, unit: Unit) -> None:
        self.unit, self.number = unit, ""

    def say(self, words: str) -> None:
        if words:
            self.unit.lines.append(_clean(f"{self.number} {words}"))
            self.number = ""

    def flush(self) -> None:
        """A number or a term that has no words behind it."""
        if self.number:
            self.unit.lines.append(self.number)
            self.number = ""

    def told(self, words: str) -> None:
        if words and words not in self.unit.notes:
            self.unit.notes.append(words)

    def table(self, e: Any, row: str, cell: str) -> None:
        for r in e.iter(row):
            cells = [_flat(c) for c in r.iter(cell)]
            self.say(" | ".join(cells) if any(cells) else "")

    def missing(self) -> None:
        self.say(NO_IMAGE)

    def children(self, e: Any) -> None:
        for c in e:
            if isinstance(c.tag, str):
                self.read(c)

    def read(self, e: Any) -> None:
        raise NotImplementedError


class _Queensland(_Reader):
    def read(self, e: Any) -> None:
        tag = e.tag
        if tag == "historynote":
            self.told(_flat_note(e))
            self.unit.makers |= _queensland_makers(e)
        elif e.get("status") in _GONE:
            for n in e.iter("historynote"):
                self.told(_flat_note(n))
                self.unit.makers |= _queensland_makers(n)
        elif e.get("status") == "uncommenced":
            self.told(f"not in force yet, so left out above: {_flat(e)}")
        elif tag == "no":
            self.number = f"{self.number} {_flat(e)}".strip()
        elif tag in ("txt", "heading"):
            self.say(_flat(e))
        elif tag == "table":
            self.table(e, "row", "entry")
        elif tag in ("sourceref", "repealed", "colspec"):
            pass
        elif not len(e) and not (e.text or "").strip():
            if tag not in ("block", "list", "note", "definition"):
                self.missing()
        else:
            if (e.text or "").strip():
                self.say(_flat(e))
            else:
                self.children(e)


class _Tasmania(_Reader):
    def read(self, e: Any) -> None:
        tag = e.tag
        if tag == "HOWAFFECTED":
            self.told(_affected(e))
            self.unit.makers |= _tasmania_makers([e])
            return
        if e.get("OMITTED") in ("YESOMIT", "YESSPENT"):
            for n in e.iter("HOWAFFECTED"):
                self.told(_affected(n))
                self.unit.makers |= _tasmania_makers([n])
            if e.get("OMITTED") == "YESSPENT":
                self.told("amendments of other acts, already carried out, are left out by the site")
            return
        numbered = next((e.get(k) for k in ("SUBSECNO", "PARANO", "SUBPARANO", "SUBSUBPARANO", "SUBCLAUSENO") if e.get(k)), "")
        if numbered:
            self.number = f"{self.number} ({numbered})".strip()
        if tag in ("HEADNOTE", "HEADING", "SECTREF", "COLSPEC"):
            return
        if tag == "TEXT" or tag == "OATH":
            for n in e.iter("HOWAFFECTED"):
                self.told(_affected(n))
                self.unit.makers |= _tasmania_makers([n])
            self.say(_flat(e))
        elif tag == "DEFINEDTERM":  # its paragraph follows as an element of its own
            self.number = f"{self.number} {_flat(e)}".strip()
        elif tag == "TABLE":
            self.table(e, "ROW", "ENTRY")
        elif tag in ("GRAPHIC", "EQUATION"):
            self.missing()
        else:
            if tag in ("PENALTY", "CHARGE", "NOTE"):
                self.number = f"{self.number} {tag.capitalize()}:".strip()
            if (e.text or "").strip():
                self.say(_flat(e))
            else:
                self.children(e)
                if tag == "DEFINITION":
                    self.flush()


def _flat_note(e: Any) -> str:
    return _clean("".join(e.itertext()))


def _affected(e: Any) -> str:
    """ "Inserted by No. 22 of 2025, s. 5, applied 20 March 2026", as the page of the site shows it."""
    day = _day8(_stamp(e.get("APPLYTIME")))
    return _clean("".join(c for t in e.iter("TEXT") for c in t.itertext())) + (f", applied from {_iso(day)}" if day else "")


def _stamp(value: str | None) -> str:
    return f"{value[:4]}-{value[4:6]}-{value[6:8]}" if value and re.match(r"\d{8}", value) else value or ""


def _queensland_makers(e: Any) -> dict[str, str]:
    out = {x.get("target.doc.id").lower(): "" for x in e.iter("legref") if re.match(r"(?:act|sl)-\d{4}-", x.get("target.doc.id") or "", re.I)}
    return out | {i: "" for y, n in re.findall(r"\b(\d{4}) (?:Act )?No\.? ?(\d+)\b", _flat_note(e)) if (i := _act_id(y, n)) not in out and not any(k.startswith(f"sl-{y}-") for k in out)}


def _tasmania_makers(notes: Iterable[Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for e in notes:
        kind, number = ("act", e.get("ACTNO")) if e.get("ACTNO") else ("sr", e.get("STATRULENO"))
        if (number or "").isdigit() and re.fullmatch(r"\d{4}", e.get("YEAR") or ""):
            out[f"{kind}-{e.get('YEAR')}-{int(number):03d}"] = _day8(_stamp(e.get("APPLYTIME")))
    return out


class File:
    """The text of one version of a law, or of an amending law as it was made."""

    def __init__(self, code: str, root: Any, url: str, body: bytes, retrieved: str) -> None:
        self.code, self.url, self.body, self.retrieved = code, url, body, retrieved
        self.facts = {k.lower(): v for k, v in root.attrib.items()}
        self.units: list[Unit] = []
        self.said: list[str] = []  # what the site says before the text: a reprint note, changes that are still to start
        self.schedule = ""
        if code == "au-qld":
            for status in root.iterfind(".//coverdata/statusrecord"):
                head = status.find("heading")
                words = _clean(" ".join(_flat(t) for t in status.iter("txt")))
                if told := ": ".join(filter(None, (_flat(head) if head is not None else "", words))):  # the site also leaves empty ones
                    self.said.append(told)
        self._holder(root, [], frozenset(), "", "")

    @property
    def start(self) -> str:
        return _day8(self.facts.get("first.valid.date"))

    @property
    def made(self) -> str:
        return _day8(self.facts.get("assent.date"))

    @property
    def title(self) -> str:
        return _clean(self.facts.get("title", ""))

    def _holder(self, e: Any, heads: list[str], above: frozenset[str], state: str, path: str) -> None:
        """A part, a schedule or the whole law: its provisions, and the words that stand in it outside any provision."""
        queensland = self.code == "au-qld"
        holders, reader = (_QLD_HOLDERS, _Queensland) if queensland else (_TAS_HOLDERS, _Tasmania)
        own: Unit | None = None
        for c in e:
            if not isinstance(c.tag, str):
                continue
            tag = c.tag
            if tag in ("clause", "SECTION", "S.CLAUSE"):
                self._provision(c, heads, above, state)
            elif tag in holders:
                head = c.find("heading" if queensland else "HEADING")
                title = _flat(head) if head is not None else ""
                number = _flat(c.find("no")) if queensland and c.find("no") is not None else "" if queensland else self._number(c)
                names = _clean(f"{number} {title}")
                written = above | (self._writers(c, head))
                now = self._state(c) or state
                before = self.schedule
                if tag in ("schedule", "SCHEDULE"):
                    named = _SCHEDULE.match(number)
                    self.schedule = _schedule_key(named) if named else "sch-0"
                    self.units.append(Unit(self.schedule, _label(self.schedule), title, " / ".join(heads), state=now, makers=dict.fromkeys(written, ""), above=above))
                    self._holder(c, [*heads, names], written, now, "")
                else:
                    self._holder(c, [*heads, names] if names else heads, written, now, "-".join(filter(None, (path, _slug(number or title)[:40]))))
                self.schedule = before
            elif tag in ("no", "heading", "HEADING", "historynote", "HOWAFFECTED", "coverdata", "shorttitle", "enact", "TITLE", "CREST", "sourceref", "SECTREF", "ASSENTDATE", "ENACTINGWORDS"):
                continue
            elif tag in ("front", "FRONT"):
                self._holder(c, heads, above, state, "")
            else:
                if own is None:
                    if self.schedule and not path and self.units and self.units[-1].key == self.schedule:
                        own = self.units[-1]
                    else:
                        key = "-".join(filter(None, (self.schedule, path))) or "preamble"
                        label = ", ".join(h for h in heads[-1 - path.count("-") // 2 :]) if path else "Preamble"
                        own = Unit(key, label, "", " / ".join(heads), state=state, above=above)
                        self.units.append(own)
                read = reader(own)
                read.read(c)
                read.flush()

    def _number(self, e: Any) -> str:
        """ "Part 4A": the name of the element and the number it has."""
        number = next((v for k, v in e.attrib.items() if k.endswith("NO") and k != "ACTNO"), "")
        kind = {"C.CHAPTER": "Chapter", "S.PART": "Part", "S.DIVISION": "Division"}.get(e.tag, e.tag.capitalize())
        return f"{kind} {number}".strip() if e.tag not in ("BODY", "TAIL") else ""

    def _state(self, e: Any) -> str:
        marked = e.get("status") or e.get("OMITTED") or ""
        return "gone" if marked in _GONE else "unstarted" if marked == "uncommenced" else ""

    def _writers(self, e: Any, head: Any) -> frozenset[str]:
        """The acts that wrote a heading, or that it names: "Transitional provisions for the Housing Legislation Amendment Act 2021"."""
        out: set[str] = set()
        for c in e:
            if c.tag == "historynote":
                out |= set(_queensland_makers(c))
            elif c.tag == "HOWAFFECTED":
                out |= set(_tasmania_makers([c]))
        return frozenset(out | self._named(head))

    @staticmethod
    def _named(head: Any) -> set[str]:
        if head is None:
            return set()
        out = {x.get("target.doc.id").lower() for x in head.iter("legref") if x.get("target.doc.id")}
        return out | set(_tasmania_makers(head.iter("ACTREF")))

    def _provision(self, e: Any, heads: list[str], above: frozenset[str], state: str) -> None:
        queensland = self.code == "au-qld"
        head = e.find("heading" if queensland else "HEADNOTE")
        number = (_flat(e.find("no")) if e.find("no") is not None else "") if queensland else e.get("SECNO") or e.get("CLAUSENO") or ""
        title = _flat(head) if head is not None else ""
        slug = _slug(number or title)[:50].strip("-")
        key = "-".join(filter(None, (self.schedule, slug)))
        label = _label(key) if number else title
        unit = Unit(key, label, title if number else "", " / ".join(heads), kind=(e.get("provision.type") or e.get("TYPE") or "").lower(), above=above | self._named(head))
        unit.state = self._state(e) or state
        read = (_Queensland if queensland else _Tasmania)(unit)
        for c in e:
            if isinstance(c.tag, str) and c.tag not in ("no", "heading", "HEADNOTE"):
                read.read(c)
        read.flush()
        if unit.state == "unstarted":
            unit.notes = [n for n in unit.notes if not n.startswith("not in force yet")]
        if queensland and next(e.iter("fragment"), None) is not None:  # words to be put into another law
            unit.kind = "amend"
        self.units.append(unit)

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


def _parsed(code: str, number: str, path: str) -> File | None | str:
    """A text of the site: None when it has none there, words when it has one that cannot be read by section."""
    status, body, headers, address = _get(code, path)
    if status == 404:
        return None
    try:
        root = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)) if status == 200 else None
    except etree.XMLSyntaxError:
        root = None
    facts = {k.lower(): v for k, v in root.attrib.items()} if root is not None else {}
    if facts.get("id", "").lower() != number.lower():
        die(f"{SITES[code].host} gave no usable text at {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    if etree.QName(root).localname == "html":
        return "the site has that version only as a converted PDF, which does not mark where a section begins"
    return File(code, root, address, body, headers.get(RETRIEVED_AT, now_iso()))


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


def _book(asked: str) -> Book:
    found = recognise(asked)
    if found is None or found.source not in CODES:
        known = " or ".join(REGIONS[code].example for code in CODES)
        die(f"{asked!r} is not the number of a law of an Australian state: write it as {known}. Find it with `fazan search --in au-qld WORDS`", EXIT_USAGE, tool=TOOL)
    kind = importlib.import_module(f"fazan.{READERS[found.source]}").Book if found.source in READERS else Book
    return kind(found.source, found.id)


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

    def open_site(self) -> None:
        """Reads the list of versions."""
        self.site = SITES[self.code]
        told = self._contents("inforce") or self._contents("repealed")
        if told is None:
            made = self._contents("asmade", "")
            if made is not None:
                die(f"{self.site.host} has {self.number}, {_plain(made.get('title'))}, only as it was made, with no version in force. It changes other laws, or it has not started: read https://{self.site.host}/view/html/asmade/{self.number}", EXIT_UPSTREAM, tool=TOOL)
            die(f"{self.site.host} has no {self.number}. Find the number with `fazan search --in {self.code} WORDS`", EXIT_NOT_FOUND, tool=TOOL)
        self.title = re.sub(r"\s*\(Repealed\)$", "", _plain(told.get("title")))
        self.repealed = _plain(told.get("repealed")) == "Y"
        self.ended = _day8(told.get("repeal.date")) or _day8(told.get("expiry.date")) or _day8(told.get("expired.date"))
        self.versions = []
        for row in _listed(told.get("version.info")):
            if _plain(row.get("print.type")) not in ("act.reprint", "reprint"):
                continue
            start, end = _day8(row.get("first.valid.date")), _day8(row.get("end.valid.date"))
            if not start:
                die(f"{self.site.host} gives a version of {self.number} without a day; try again later", EXIT_UPSTREAM, tool=TOOL)
            if start.startswith(NEVER):
                self.waiting = True
            elif start != end and not (self.ended and start >= self.ended):  # one that ends on its first day was corrected and replaced
                self.versions.append(Version(start, "" if end.startswith(NEVER) else end))
        if not self.versions:
            die(f"{self.site.host} lists no version of {self.number} with a text; look at {self.page()}", EXIT_UPSTREAM, tool=TOOL)
        self.versions.sort(key=lambda v: v.start)

    @property
    def year(self) -> str:
        """In which the law was made."""
        return self.number.split("-")[1]

    def _contents(self, status: str, day: str = "current/") -> dict[str, Any] | None:
        told = _data(self.code, ds=self.site.contents, expression=f"view/html/{status}/{day}{self.number}", subset="search")
        if told is not None and (_plain(told.get("id")).lower() != self.number.lower() or "version.info" not in told):
            die(f"{self.site.host} answered for {self.number} with something else; try again later", EXIT_UPSTREAM, tool=TOOL)
        return told

    def page(self, version: Version | None = None) -> str:
        """The address for people."""
        version = version or (self.versions[-1] if self.repealed and self.versions else None)
        return f"https://{self.site.host}/view/whole/html/inforce/{_iso(version.start) if version else 'current'}/{self.number}"

    def at(self, day: str) -> Version | None:
        """The version of a day; None when the site has none or two for it."""
        fits = [v for v in self.versions if v.start <= day and (not v.end or day < v.end)]
        return fits[0] if len(fits) == 1 else None

    def file(self, version: Version) -> File | str:
        """Its text, or why it cannot be read."""
        if version.start not in self.files:
            read = _parsed(self.code, self.number, f"view/xml/inforce/{_iso(version.start)}/{self.number}")
            if isinstance(read, File) and (read.start != version.start or not read.units):
                read = "the site gives a text of other days for it"
            self.files[version.start] = "the site lists that version and has no text of it" if read is None else read
        return self.files[version.start]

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

    # -- when a law of Tasmania started

    @cached_property
    def start(self) -> tuple[str, list[Unit]]:
        """(a day on which all of the act had started, "" when that is not known; the texts that say so)."""
        file = self.newest
        section = next((u for u in file.units if u.kind == "commence" or u.key == "2" and re.search(r"commence", u.title, re.I)), None) if file else None
        if section is None:
            return "", []
        words = " ".join(section.lines)
        whole = re.fullmatch(r"(?:\(1\) )?(?:This Act|These (?:regulations|rules|by-laws)|This order) (?:commences?|takes? effect|is taken to have commenced) on (.+?)\.", words, re.I)
        if whole and len(days := _law.dates_in(whole[1])) == 1 and re.fullmatch(_law.DATE, whole[1].strip(), re.I):
            return days[0], [section]
        if whole and re.fullmatch(r"the day on which this Act receives the Royal Assent", whole[1], re.I) and self.made:
            return self.made, [section]
        if not re.search(r"proclaim|proclamation", words, re.I):
            return "", [section]
        texts = [section]
        name = re.findall(r"[A-Za-z]{3,}|\d+", self.title)
        try:
            rows = _titles(self.code, ["Proclamation", *name], 30)
        except SystemExit:  # the start then stays open, and the program says so
            return "", texts
        for row in [r for r in rows if _plain(r.get("title")).lower() == f"proclamation under the {self.title}".lower()][:MAX_PROCLAMATIONS]:
            number = _plain(row.get("id"))
            if not re.fullmatch(r"sr-\d{4}-\w+", number, re.I):
                continue
            read = _parsed(self.code, number, f"view/xml/inforce/current/{number}")
            if not isinstance(read, File):
                continue
            unit = Unit(number, _plain(row.get("title")), "", lines=[u for x in read.units for u in x.lines] or _loose(read))
            texts.append(unit)
            said = re.search(r"\bfix(?:es)? (.+?) as the day on which (?:that|the|this) Act commences\b", " ".join(unit.lines), re.I)
            if said and len(days := _law.dates_in(said[1])) == 1:
                return days[0], texts
        return "", texts

    def unproven(self, day: str) -> str:
        """Why it is not known that a provision of Tasmania had started; "" when it is, or when the site marks it itself."""
        if self.site.marks_unstarted:
            return ""
        if self.made and _years_before(day, SETTLED) >= self.made:
            return ""
        whole, _ = self.start
        if whole and whole <= day:
            return ""
        return "the site does not mark sections that have not started, and no single day was found on which the whole act began: read section 2 and look for a proclamation"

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

    def as_made(self, maker: str) -> tuple[File | None | str, str]:
        """(an act that changed the law, as it was made; the address for people)."""
        return _parsed(self.code, maker, f"view/xml/asmade/{maker}"), f"https://{self.site.host}/view/html/asmade/{maker}"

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


def _loose(file: File) -> list[str]:
    """A proclamation has no sections: all its words."""
    root = etree.fromstring(file.body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
    return [t for e in root.iter("OPENINGWORDS", "TEXT") if e.tag == "OPENINGWORDS" or not any(a.tag == "OPENINGWORDS" for a in e.iterancestors()) if (t := _flat(e))]


# ---------------- commands ----------------


def cmd_search(a: argparse.Namespace) -> None:
    code = a.source
    if code not in CODES:
        _law.which("state", AUSTRALIA)
    words = re.findall(r"[^\W_]+", a.query)
    if not [w for w in words if w.lower() not in ("and", "or", "not")]:
        die("write one or more words of the title", EXIT_USAGE, tool=TOOL)
    if code in READERS:
        for row in importlib.import_module(f"fazan.{READERS[code]}").search(words)[: a.limit]:
            emit(row)
        return
    asked = max(a.limit, 40)
    found = [r for r in _titles(code, words, asked) if re.match(r"(?:act|sl|sr)-", _plain(r.get("id")), re.I)]
    over = {}
    if not found:
        over = {_plain(r.get("id")).lower(): r for r in _titles(code, words, asked, repealed=True)}
        found = list(over.values())
    if not found:
        die(f"No law of {REGIONS[code].name} has {a.query!r} in its title. Federal law: `fazan search --in au`", EXIT_NOT_FOUND, tool=TOOL)
    found.sort(key=lambda r: (not _plain(r.get("id")).lower().startswith("act-"), _plain(r.get("title")).startswith("Proclamation"), len(_plain(r.get("title"))), _plain(r.get("title"))))
    for r in found[: a.limit]:
        number, title = _plain(r.get("id")).lower(), re.sub(r"\s*\(Repealed\)$", "", _plain(r.get("title")))
        emit({"id": f"{code}/{number}", "title": title + (" (not in force: repealed)" if number in over else ""), "citation_url": f"https://{SITES[code].host}/view/html/{'repealed' if number in over else 'inforce'}/current/{number}"})


def _past(day: str) -> str:
    if day > _law._today8():
        die(f"{_iso(day)} is still to come: a later act can change what the site expects", EXIT_USAGE, tool=TOOL)
    return day


def _said(file: File) -> list[str]:
    """Notes of the site that change how the text is to be read. What is still to start is told apart."""
    return [t for t in file.said if not t.startswith("Amendments not yet in force")]


def cmd_text(a: argparse.Namespace) -> None:
    dated = re.search(r"/(\d{4}-\d\d-\d\d)/", a.id)  # the day in an address counts
    day = _past(_law._check_date8(a.as_of or (dated[1] if dated else None), "--as-of") or _law._today8())
    book = _book(a.id)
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
    _past(max(days.values()))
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
    texts = [p.partition("\n")[2] for _, passages, count in rules.values() if count for p in passages[-count:]]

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
        differs=differs or any(d > first for t in texts for d in applicable.rule_dates(t)),
        changing_acts=[{"id": act, "rules": rules[act][2]} for act in rules if act != "start"] + [{"id": f"{book.code}/{m}", "rules": None} for m in order if f"{book.code}/{m}" not in rules],
        gaps=gaps,
        source_url=held.url if isinstance(held, File) else book.page(),
        citation_url=book.page(shown),
        notes=notes,
    )


def add_parser(top: Any) -> None:
    named = ", ".join(REGIONS[code].name for code in CODES)
    p = top.add_parser("au-states", aliases=CODES, help=f"Laws of the Australian states: {named}. Use the code of the state in place of au-states. No federal law (au) and no court rulings")
    sub = p.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find laws by words of their title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A section or a whole law as it stood on a day")
    p.add_argument("id", help="au-qld/act-2008-073, or its address on the site")
    p.add_argument("--article", help='57A, "Schedule 1", "Schedule 1 section 302"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the rules on older cases", comparison)
    p.add_argument("id")
    p.add_argument("--article")
