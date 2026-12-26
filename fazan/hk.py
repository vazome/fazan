"""Hong Kong law from the open data of Hong Kong e-Legislation on DATA.GOV.HK: `fazan law hk search|text|applicable`.

Two lists name every version of every ordinance since 30 June 1997, the past ones and the current one. The texts stand in zip files
of up to a gigabyte, so only the directory of a zip and the one file asked for are fetched, by their place in it. Each section
tells its state and the day of its wording. The ordinances that amend others are not in these data, so their transitional
provisions are always an open point. The site of e-Legislation itself is for people: no program here opens it.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
from functools import cached_property
import re
import struct
from typing import Any, Callable, Iterable
from urllib.parse import quote
import zlib

from lxml import etree

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, run_memo, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note

TOOL = "law"
DATA = "https://resource.data.one.gov.hk/doj/data/"
SITE = "https://www.elegislation.gov.hk/"
FIRST = "19970630"  # the data begin on this day, whatever the age of the ordinance
DAY = 86400  # the lists and zips are made anew about once a week: they are fetched at most once a day
STALE = 14  # days after which a list that should be weekly is too old to say what is in force
TAIL = 1 << 20  # the end of a zip, with its whole directory: the largest seen has 830 kB
MAX_DIRECTORY, MAX_PACKED, MAX_FILE = 8 << 20, 8 << 20, 60_000_000  # bytes; the largest text seen has 0.9 and 6.9 million
MAX_RULES = 15
HK_NOTE, OUR_NOTE = note("e-Legislation"), note("Fazan")
LIMITS = (
    "e-Legislation's open data do not hold the ordinances that amend others, so what those say about older cases could not be read. Court rulings, and instruments such as the Basic Law, "
    "are not shown here either. Say in the answer whether you looked for them"
)
_OWN = re.compile(r"\b(?:transitional|savings?(?! (?:of rights|account))|application of (?:the )?amendments?)\b", re.I)
_TELLS = re.compile(r"\b(?:appl(?:y|ies|ication)|transitional|saving|in so far as|deemed|retroactive\w*|has effect subject to)\b", re.I)
_PARTLY = re.compile(r"\bnot yet (?:in|come into|brought into) operation|\bexcept in so far as", re.I)
_MAKER = re.compile(r"(?P<kind>L\.N\.|E\.R\.|G\.N\.)?\s*(?P<number>\d+) of (?P<year>\d{4})")
_OVER = {"repealed": "repealed", "omittedAsExpired": "expired, and left out by the publisher", "expired": "expired", "notAdopted": "not adopted as a law of the Hong Kong Special Administrative Region", "suspended": "suspended"}
_SPENT = "CHECK: left out by the publisher as spent, which is not a repeal"


class Stale(Exception):
    """The lists and the zip files do not fit together: one of them was made anew after the other was fetched."""


def _iso(day: str) -> str:
    return _law._iso_date(day)


# ---------------- the lists of versions ----------------


@dataclass(frozen=True)
class Version:
    day: str
    hour: str  # "110000" when it began during the day
    category: str  # InEffect, NotYetInEffect or NoLongerInEffect
    pencil: bool
    zip: str
    name: str  # of its file in the zip
    page: str  # its address for people

    @property
    def midday(self) -> bool:
        return self.hour > "000100"  # one second after midnight only sets two changes of one day in order


@dataclass(frozen=True)
class Chapter:
    number: str  # 486, 485N
    title: str
    kind: str  # O ordinance, S made under one, I instrument
    versions: tuple[Version, ...]


@dataclass(frozen=True)
class Listing:
    updated: str
    chapters: dict[str, Chapter]


def _parser() -> etree.XMLParser:
    return etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)


def _cut_off(body: bytes, headers: dict[str, str]) -> str | None:
    return None if body.rstrip().endswith(b"</Listing>") else "something else than its whole list of laws"


def _version(row: Any) -> Version:
    began = row.find("VersionDate")
    stamp = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)", (began.text or "").strip())
    address, folder, name = (row.findtext(tag) or "" for tag in ("DataResourceUrl", "FileLocation", "FileName"))
    if not stamp or not re.fullmatch(re.escape(DATA) + r"\w+\.zip", address) or began.get("isPencilMarked") not in ("true", "false"):
        raise ValueError(name)
    page = row.findtext("Web") or ""
    return Version("".join(stamp.groups()[:3]), "".join(stamp.groups()[3:]), began.get("statusCategory") or "", began.get("isPencilMarked") == "true", address, f"{folder}/{name}", page if page.startswith(SITE) else SITE)


def _listing(which: str, age: int) -> Listing:
    """The list of the past versions (p) or of the current ones (c)."""
    url = f"{DATA}hkel_list_{which}_all_en.xml"
    status, body, _, _ = cached_get(url, timeout=90.0, ttl_s=age, min_interval_s=1.0, check=_cut_off, tool=TOOL)

    def read() -> Listing:
        root = etree.fromstring(body, _parser())
        updated = root.get("UpdatedDateTime", "")[:10].replace("-", "")
        chapters = {}
        for c in root.iter("Chapter"):
            number = c.findtext("CapNo") or ""
            if number in chapters or not re.fullmatch(r"\d{8}", updated):
                raise ValueError(number)
            chapters[number] = Chapter(number, " ".join((c.findtext("ChapterTitleEnglish") or "").split()), c.findtext("LegislationType") or "", tuple(_version(v) for v in c.iter("Version")))
        return Listing(updated, chapters)

    try:
        if status == 200:
            return run_memo(("hk list", which, hash(body)), read)
    except (etree.XMLSyntaxError, ValueError, AttributeError):
        pass
    die(f"DATA.GOV.HK gave no usable list of Hong Kong laws at {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)


# ---------------- one file out of a zip ----------------


@dataclass(frozen=True)
class Entry:
    name: bytes
    method: int
    crc: int
    packed: int
    size: int
    at: int


def _bytes(address: str, span: tuple[int | None, int], age: int) -> tuple[bytes, dict[str, str]]:
    status, body, headers, _ = cached_get(address, timeout=90.0, ttl_s=age, min_interval_s=1.0, span=span, tool=TOOL)
    if status == 416:  # the file has become shorter
        raise Stale(address)
    if status != 206:
        die(f"DATA.GOV.HK did not give a part of {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return body, headers


def _directory(address: str, age: int) -> dict[str, Entry | None]:
    """The files of a zip by name, read from its end. None for a name that stands there twice."""
    tail, headers = _bytes(address, (None, TAIL), age)
    broken = f"DATA.GOV.HK sent a zip file whose directory cannot be read: {address}"
    end = tail.rfind(b"PK\x05\x06")
    size = int(headers.get("content-range", "/0").rpartition("/")[2])
    if end < 0 or len(tail) < end + 22:
        die(broken, EXIT_UPSTREAM, tool=TOOL)
    _, _, _, _, count, length, start, _ = struct.unpack("<4s4H2LH", tail[end : end + 22])
    before = size - len(tail)  # bytes of the file before the ones we have
    if count == 0xFFFF or length > MAX_DIRECTORY or start + length != before + end:
        die(broken, EXIT_UPSTREAM, tool=TOOL)
    held = tail[start - before : end] if start >= before else _bytes(address, (start, before - 1), age)[0] + tail[:end]
    out: dict[str, Entry | None] = {}
    at = 0
    try:
        for _ in range(count):
            mark, _, _, flags, method, _, _, crc, packed, unpacked, named, extra, said, _, _, _, offset = struct.unpack("<4s6H3L5H2L", held[at : at + 46])
            name = held[at + 46 : at + 46 + named]
            if mark != b"PK\x01\x02" or len(name) != named:
                raise ValueError
            key = name.decode("utf-8").replace("\\", "/")
            out[key] = None if key in out or flags & 1 else Entry(name, method, crc, packed, unpacked, offset)
            at += 46 + named + extra + said
    except (struct.error, ValueError):
        die(broken, EXIT_UPSTREAM, tool=TOOL)
    return out


def _unpacked(address: str, name: str, age: int) -> tuple[bytes, str]:
    """(one file of a zip, when it was fetched). It is read in memory within limits and never written to disk as it came."""
    entry = _directory(address, age).get(name)
    if entry is None:
        raise Stale(name)
    if entry.packed > MAX_PACKED or entry.size > MAX_FILE or entry.method not in (0, 8):
        die(f"{name} in {address} is larger than any law seen there, or packed in a way not known here", EXIT_UPSTREAM, tool=TOOL)
    # The header before a file repeats its name and can have more fields than the directory: 256 bytes are kept for them.
    body, headers = _bytes(address, (entry.at, entry.at + 30 + len(entry.name) + 256 + entry.packed), age)
    if len(body) < 30 or body[:4] != b"PK\x03\x04":
        raise Stale(name)
    named, extra = struct.unpack("<2H", body[26:30])
    start = 30 + named + extra
    if body[30 : 30 + named] != entry.name or len(body) < start + entry.packed:
        raise Stale(name)
    packed = body[start : start + entry.packed]
    try:
        text = zlib.decompressobj(-15).decompress(packed, MAX_FILE + 1) if entry.method == 8 else packed
    except zlib.error:
        raise Stale(name) from None
    if len(text) != entry.size or zlib.crc32(text) != entry.crc:
        raise Stale(name)
    return text, headers[RETRIEVED_AT]


# ---------------- the text of a version ----------------


_NOTES = {"sourceNote", "editorialNote", "referenceNote", "note", "commencementNote"}
_BLOCKS = {
    "section", "subsection", "paragraph", "subparagraph", "def", "leadIn", "content", "continued", "proviso", "text", "p", "item", "level", "part", "division", "subdivision",
    "quotedStructure", "amendingFormula", "action", "statutoryNote", "notes", "center", "caption", "schedule", "annex", "article", "li",
}


def _name(e: Any) -> str:
    return etree.QName(e).localname if isinstance(e.tag, str) else ""


def _flat(words: str) -> str:
    return " ".join(words.split())


def _without_notes(e: Any) -> str:
    return (e.text or "") + "".join((_without_notes(c) if _name(c) not in _NOTES | {""} else "") + (c.tail or "") for c in e)


class _Writer:
    """The words of a provision line by line, each with its numbers: "(2)(a) the person discloses ...". What the editors wrote goes to the notes."""

    def __init__(self, node: Any) -> None:
        self.lines: list[str] = []
        self.notes: list[str] = []
        self.words: list[str] = []
        self.numbers: list[str] = []  # not printed yet
        self.place: list[str] = []
        self._walk(node, True)
        self._end()

    def _end(self) -> None:
        if words := _flat("".join(self.words)):
            self.lines.append(" ".join(filter(None, ["".join(self.numbers), words])))
            self.numbers.clear()
        self.words.clear()

    def _inline(self, e: Any) -> str:
        """The words of an element without parts of its own."""
        name = _name(e)
        if name in _NOTES:
            if told := _flat("".join(e.itertext())):
                self.notes.append(f"{HK_NOTE}{''.join(self.place)}{': ' if self.place else ''}{told}")
            return " "
        if name in ("marker", "br"):
            return " "
        if name == "img":
            return " [IMAGE: see the page] "
        if name == "math":
            return " [FORMULA: see the page] "
        if name == "fillIn":
            return " ___ "
        out = (e.text or "") + "".join((self._inline(c) if _name(c) else "") + (c.tail or "") for c in e)
        return "^" + out if name == "sup" and out.strip() else out

    def _title(self, e: Any) -> None:
        self._end()
        if words := _flat(self._inline(e)):  # a title inside a schedule is no rule: nobody may quote it as one
            self.lines.append(OUR_NOTE + " ".join(filter(None, ["".join(self.numbers), words])))
            self.numbers.clear()

    def _table(self, table: Any) -> None:
        self._end()
        for row in table.iter("{*}tr"):
            if next(row.iterancestors("{*}table")) is table:
                cells = [_flat(self._inline(cell)) for cell in row if _name(cell) in ("td", "th")]
                if any(cells):
                    self.words.append(" | ".join(cells))
                    self._end()

    def _walk(self, node: Any, top: bool = False) -> None:
        self.words.append(node.text or "")
        for child in node:
            name = _name(child)
            if name == "num":
                told = _flat(self._inline(child))
                if told and not top:
                    self.numbers.append(told)
            elif name in ("heading", "crossHeading"):
                if top and name == "heading":
                    self._inline(child)  # for its notes: the title stands in the heading of the passage
                else:
                    self._title(child)
            elif name == "table":
                self._table(child)
            elif name in _BLOCKS or name and name not in _NOTES and any(_name(x) in _BLOCKS or _name(x) == "table" for x in child.iterdescendants()):
                self._end()
                held, number = len(self.numbers), child.find("{*}num")
                own = _flat("".join(number.itertext())) if number is not None else ""
                self.place += [own] * bool(own)
                self._walk(child)
                self._end()
                del self.numbers[held:]  # a part that has only a note, such as "(Repealed 32 of 2021 s. 6)"
                if own:
                    self.place.pop()
            elif name:
                self.words.append(self._inline(child))
            self.words.append(child.tail or "")


class Unit:
    """A section, or a schedule, or a section inside a schedule, in one version."""

    def __init__(self, node: Any, key: str, label: str, dated: Any) -> None:
        """dated: the element that tells the state: a section in a schedule has none of its own."""
        self.node, self.key, self.label = node, key, label
        self.within = ""  # the schedule it stands in
        self.reason = dated.get("reason") or "inEffect" if dated.get("status") else ""
        self.start = (dated.get("startPeriod") or "")[:10].replace("-", "")
        self.around = next((n.get("reason") or "" for n in dated.iterancestors() if n.get("status") and n.get("reason") != "inEffect"), "")
        head = node.find("{*}heading")
        self.title = "" if head is None else _flat(_without_notes(head))

    @cached_property
    def _read(self) -> _Writer:
        return _Writer(self.node)

    @property
    def lines(self) -> list[str]:
        return self._read.lines

    @property
    def notes(self) -> list[str]:
        return self._read.notes

    @property
    def headed(self) -> str:
        return f"{self.key} — {self.label}" + (f": {self.title}" if self.title else "")

    @cached_property
    def makers(self) -> dict[str, str]:
        """The laws that its notes name as having written or changed it."""
        return _makers("; ".join("".join(e.itertext()) for e in self.node.iter("{*}sourceNote")))


def _makers(told: str) -> dict[str, str]:
    """The laws in a note: "Amended 32 of 2021 s. 6" gives "32 of 2021" -> hk/2021/32. Editorial records (E.R.) change no law."""
    out = {}
    for m in _MAKER.finditer(_flat(told)):
        if m["kind"] != "E.R.":
            kind = m["kind"] or ""
            out[f"{kind} {m['number']} of {m['year']}".strip()] = f"hk/{m['year']}/{kind.replace('.', '').lower()}{m['number']}"
    return out


def _order(number: str) -> tuple[int, str]:
    found = re.match(r"(\d+)([A-Z]*)", number.upper())
    return (int(found[1]), found[2]) if found else (0, "")


class File:
    """The text of one version."""

    def __init__(self, root: Any, body: bytes, retrieved: str, url: str) -> None:
        self.body, self.retrieved, self.url = body, retrieved, url
        self.status = _flat(root.findtext(".//{*}docStatus") or "")
        self.units: list[Unit] = []  # what the law is made of: its sections, then its schedules
        self.inside: list[Unit] = []  # the sections in its schedules
        self.said = ""  # of a file that holds a notice in place of the law
        seen: dict[str, int] = {}
        main = root.find("{*}main")
        for e in main.iter("{*}section", "{*}schedule"):
            above = [_name(n) for n in e.iterancestors()]
            if "quotedStructure" in above or "statutoryNote" in above or "section" in above:  # words for another law, or a part of a section
                continue
            key = re.sub(r"\s+", "", e.get("temporalId") or f"{_name(e)}-without-number")
            seen[key] = seen.get(key, 0) + 1
            if seen[key] > 1:
                key = f"{key}-no-{seen[key]}"
            schedule = e if _name(e) == "schedule" else next(e.iterancestors("{*}schedule"), None)
            number = _number(e)
            if schedule is None:
                order = re.match(r"\W*order\b", "".join(e.find("{*}num").itertext()), re.I) if number else None  # the Rules of the High Court
                self.units.append(Unit(e, key, f"{'Order' if order else 'Section'} {number}" if number else "A section without a number", e))
            elif e is schedule:
                self.units.append(Unit(e, key, f"Schedule {number}".strip(), e))
            else:
                key = re.sub(r"_(\d+[A-Z]*)(?=$|-no-)", r"_s\1", key)  # sch1_4, as the files before the year of a format change have it
                self.inside.append(Unit(e, key, f"Schedule {_number(schedule)}".strip() + f", section {number}", schedule))
                self.inside[-1].within = schedule.get("temporalId") or ""
        self.twice = {key for key, times in seen.items() if times > 1}
        if not self.units:
            self.said = _flat(" ".join("".join(e.itertext()) for e in main))[:400]

    def find(self, wanted: str) -> list[Unit]:
        """The provisions that a name can mean: "s64", "sch1", "sch1_s4", also inside a part of the schedule. A range such as "12-13." covers its numbers."""
        schedule, _, section = wanted.partition("_s") if wanted.startswith("sch") else ("", "", wanted)
        if not section:
            return [u for u in self.units if u.key.lower() == wanted.lower()] or [u for u in self.units if wanted == "sch" and u.key.startswith("sch")]
        among = [u for u in self.inside if u.within.lower() in (schedule.lower(), f"{schedule}0")] if schedule else [u for u in self.units if not u.key.startswith("sch")]
        number = section if schedule else wanted[1:]
        return [u for u in among if _number(u.node).upper() == number.upper()] or [
            u for u in among if (ends := re.match(r"(\d+[A-Z]*)\s*[-–—]\s*(\d+[A-Z]*)\W*$", _number(u.node))) and _order(ends[1]) <= _order(number) <= _order(ends[2])
        ]


def _number(e: Any) -> str:
    """The number of a section or schedule as it is printed, without the star of a note: "64", "14AAB", "2"."""
    num = e.find("{*}num")
    words = "" if num is None else _flat("".join(num.itertext()))
    if _name(e) == "schedule":
        return "" if num is None or num.get("value") in (None, "", "0") else num.get("value")
    return re.sub(r"^\W+|^\W*ORDER\s+|[\s.)*#+＊]+$", "", words, flags=re.I)


# ---------------- an ordinance and its versions ----------------


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force or unknown
    unit: Unit | None
    name: tuple[str, str]  # (key, label)
    marks: tuple[str, ...] = ()
    unread: str = ""  # why the words of this day are not known
    open: tuple[str, ...] = ()  # for the reader to judge
    version: Version | None = None

    @property
    def lines(self) -> list[str]:
        shown = self.unit and (self.state in ("in_force", "not_yet_in_force"))
        return self.unit.lines if shown and self.unit.lines else ["[could not be read]" if self.unread else "[no words on this date]"]

    @property
    def plain(self) -> str:
        """Without the breaks of lines and our own marks on titles, which differ between the older and the newer files."""
        return _flat(" ".join([self.state, *(line.removeprefix(OUR_NOTE) for line in self.lines)]))

    def printed(self, marks: tuple[str, ...] = ()) -> str:
        head = self.unit.headed if self.unit else f"{self.name[0]} — {self.name[1]}"
        return "\n".join([heading(head, marks or self.marks), *self.lines, *(self.unit.notes if self.unit else [])])


class Book:
    """An ordinance, or a law made under one, through its versions."""

    def __init__(self, number: str, age: int) -> None:
        self.number, self.id, self.age = number, f"hk/{number}", age
        past, current = _listing("p", age), _listing("c", age)
        chapter = current.chapters.get(number)
        if chapter is None:
            if number in past.chapters:
                raise Stale(self.id)
            die(f"Hong Kong e-Legislation has no Cap. {number}. Find the number with `fazan search --in hk WORDS`", EXIT_NOT_FOUND, tool=TOOL)
        before = past.chapters[number].versions if number in past.chapters else ()
        self.title, self.updated = chapter.title, current.updated
        self.versions = sorted((*before, *chapter.versions), key=lambda v: (v.day, v.hour))
        if len(chapter.versions) != 1 or self.versions[-1] is not chapter.versions[0] or past.updated != current.updated:
            raise Stale(f"the lists of the past and the current versions of {self.id}")  # a version could be in neither
        self.files: dict[str, File] = {}

    @property
    def page(self) -> str:
        return f"{SITE}hk/cap{self.number}!en"

    def file(self, version: Version) -> File:
        if version.name not in self.files:
            body, retrieved = _unpacked(version.zip, version.name, self.age)
            try:
                root = etree.fromstring(body, _parser())
            except etree.XMLSyntaxError:
                root = None
            if root is None or root.find("{*}main") is None or root.findtext(".//{*}docNumber") != self.number:
                die(f"the file {version.name} on DATA.GOV.HK is not the text of {self.id}; try again later", EXIT_UPSTREAM, tool=TOOL)
            self.files[version.name] = File(root, body, retrieved, f"{version.zip}#{quote(version.name)}")
        return self.files[version.name]

    def of(self, day: str) -> list[Version]:
        """The versions that held on a day: more than one when the law changed during it."""
        held = [v for v in self.versions if v.day <= day]
        out = held[-1:]
        while out and out[0].day == day and out[0].midday and len(out) < len(held):
            out = held[-len(out) - 1 :]
        return out

    def outside(self, day: str, name: tuple[str, str]) -> Wording | None:
        """What can be said of a day before the first version."""
        first = self.versions[0]
        if first.day <= day:
            return None
        if first.day <= FIRST or first.category == "NoLongerInEffect":
            why = "the data of e-Legislation begin on 30 June 1997" if first.day <= FIRST else f"the first version in the data, of {_iso(first.day)}, already says that the law is over"
            return Wording("unknown", None, name, ("CHECK: the source does not tell what it said on this date",), f"{name[1]}, {_iso(day)}: {why}. Look at {self.page}")
        return Wording("not_yet_in_force", None, name, (f"NOT YET IN FORCE on this date: e-Legislation has the law from {first.day}",))

    def _unknown(self, version: Version, name: tuple[str, str], day: str, why: str) -> Wording:
        return Wording("unknown", None, name, ("CHECK: the source leaves open what it said on this date",), f"{name[1]}, {_iso(day)}: {why}. Look at {version.page}", version=version)

    def _within(self, version: Version, find: Callable[[File], Unit | None], name: tuple[str, str], day: str) -> Wording:
        """A provision in one version."""
        file = self.file(version)
        unit = find(file)
        name = (unit.key, unit.label) if unit else name
        if version.category == "NoLongerInEffect":
            if re.search(r"spent", file.status, re.I):
                return Wording("unknown", unit, name, (_SPENT,), "", (self._spent(name[1], day),), version)
            return Wording("not_in_force", unit, name, (f"NOT IN FORCE on this date: e-Legislation calls the whole law {file.status or 'no longer in effect'!r} in its version of {version.day}",), version=version)
        if version.category == "NotYetInEffect":
            return Wording("not_yet_in_force", unit, name, (f"NOT YET IN FORCE on this date: e-Legislation calls the whole law {file.status or 'not yet in effect'!r}",), version=version)
        if version.category != "InEffect":
            return self._unknown(version, name, day, f"e-Legislation gives the law a state not known here, {version.category!r}")
        if not file.units:
            return self._unknown(version, name, day, f"the version of {_iso(version.day)} holds a notice and not the law: {file.said!r}")
        if unit is None:
            return self._absent(version, name, find, day)
        if unit.key in file.twice or "-no-" in unit.key:
            return self._unknown(version, name, day, "the version has this number more than once")
        if later := next((f for v in self.versions if v.day > version.day and (f := self.files.get(v.name)) and (u := find(f)) and version.day < u.start <= day), None):
            return self._unknown(version, name, day, f"a later version says that its words began on {_iso(find(later).start)}, and the list has no version of that day")
        since = f"in force since {unit.start}" if unit.start > FIRST else f"text of the act since {version.day}"
        if unit.reason == "notYetInOperation":
            return Wording("not_yet_in_force", unit, name, ("NOT YET IN FORCE on this date: e-Legislation marks it as not yet in operation",), version=version)
        if unit.reason in _OVER:
            return Wording("not_in_force", unit, name, (f"NOT IN FORCE on this date: {_OVER[unit.reason]}",), version=version)
        if unit.reason == "omittedAsSpent":
            return Wording("unknown", unit, name, (_SPENT,), "", (self._spent(name[1], day),), version)
        if unit.reason != "inEffect":
            return self._unknown(version, name, day, f"e-Legislation gives it a state not known here, {unit.reason!r}")
        doubts, told = [], []
        if unit.around:
            doubts.append("CHECK: the source marks it as in operation, and the part of the law around it not")
            told.append(f"{name[1]}, {_iso(day)}: e-Legislation marks it as in operation and the part it stands in as {unit.around!r}. Look at {version.page}")
        for line in unit.notes:
            words = line.removeprefix(HK_NOTE)
            if _PARTLY.search(words) and not any(d.startswith("CHECK: a part") for d in doubts):
                doubts.append("CHECK: a part of it was not in operation, see the notes under it")
            if _TELLS.search(words) or _PARTLY.search(words):
                told.append(f"the editors of e-Legislation say of {name[1]}: {words[:400]}{' ...' if len(words) > 400 else ''}")
        return Wording("in_force", unit, name, (since, *doubts), "", tuple(dict.fromkeys(told)), version)

    def _spent(self, label: str, day: str) -> str:
        return f"{label}, {_iso(day)}: the publisher left the words out because they had done their work. That is not a repeal. An older version can still have them: compare an earlier date"

    def _absent(self, version: Version, name: tuple[str, str], find: Callable[[File], Unit | None], day: str) -> Wording:
        if "_s" in name[0] and any(u.key.lower() == name[0].partition("_")[0].lower() for u in self.file(version).units):
            return self._unknown(version, name, day, f"the version of {_iso(version.day)} has the schedule and marks no such section in it. Ask for the whole schedule")
        others = [(v, u) for v in self.versions if v is not version and (f := self.files.get(v.name)) and (u := find(f))]
        if hole := next((u for v, u in others if v.day > version.day and version.day < u.start <= day), None):
            return self._unknown(version, name, day, f"a later version says that its words began on {_iso(hole.start)}, and the list has no version of that day")
        if any(v.day < version.day for v, _ in others):
            return Wording("not_in_force", None, name, ("NOT IN FORCE on this date: no longer in the law",), version=version)
        return Wording("not_yet_in_force", None, name, ("NOT YET IN FORCE on this date: not in the law yet",), version=version)

    def on(self, day: str, find: Callable[[File], Unit | None], name: tuple[str, str]) -> Wording:
        """A provision on a day."""
        if early := self.outside(day, name):
            return early
        held = self.of(day)
        found = [self._within(v, find, name, day) for v in held]
        if held[0].day == day and held[0].midday or len({w.plain for w in found}) > 1:
            began = next(v for v in held if v.midday and v.day == day)
            return self._unknown(held[-1], found[-1].name, day, f"the law changed during that day, at {began.hour[:2]}:{began.hour[2:4]}, and the words before and after are not the same")
        return found[-1]

    def open_points(self, version: Version | None) -> dict[str, bool]:
        """What the lists leave open on a version."""
        out = {}
        if version and version.pencil:
            out[f"e-Legislation puts a pencil mark on the version of {_iso(version.day)}, and the data do not say what for: a change may be missing from the text. Look at {version.page}"] = True
        if version is self.versions[-1] and (date.fromisoformat(_iso(_law._today8())) - date.fromisoformat(_iso(self.updated))).days > STALE:
            out[f"the list of Hong Kong laws was last made on {_iso(self.updated)}: a later change is not in it. Look at {self.page}"] = True
        return out


def _wanted(said: str) -> str:
    """The key of a provision as people write it: "s. 64(2)" is s64, "Schedule 1, section 4" is sch1_s4."""
    said = _flat(said)
    word = r"(?:sections?|ss?|regulations?|regs?|rules?|r|articles?|art|paragraphs?|paras?|by-?laws?|clauses?|cl)\b\.?\s*"
    number = r"\d+[A-Z]*"
    if found := re.fullmatch(rf"(?:schedule|sch)\b\.?\s*({number})?(?:,?\s*(?:part \w+,?\s*)?(?:{word})({number})(?:\s*\(.*\))?)?", said, re.I):
        return f"sch{(found[1] or '').upper()}" + (f"_s{found[2].upper()}" if found[2] else "")
    if found := re.fullmatch(rf"(?:order|o\.)\s*({number})(?:\W.*)?|(?:{word})?({number})(?:\s*\(.*\))?", said, re.I):
        return f"s{(found[1] or found[2]).upper()}"
    if found := re.fullmatch(r"/?(s|sch)(\d+[A-Z]*)(?:_\w+)?", said, re.I):  # the end of an address
        return f"{found[1].lower()}{found[2].upper()}"
    die(f'{said!r} is not a provision: write 64, "section 64", "Schedule 1", "Schedule 1 section 4" or "Order 14"', EXIT_USAGE, tool=TOOL)


def _named(key: str) -> str:
    schedule, _, section = key.partition("_s") if key.startswith("sch") else ("", "", key[1:])
    return f"Schedule {schedule[3:]}".strip() + (f", section {section}" if section else "") if schedule else f"Section {section}"


def _chosen(book: Book, said: str, days: Iterable[str]) -> tuple[Callable[[File], Unit | None], tuple[str, str]]:
    """(how to find a provision in any version, its key and name); ends the run when no version of these days, nor the current one, has it."""
    wanted = _wanted(said)

    def find(file: File) -> Unit | None:
        found = file.find(wanted)
        if len(found) > 1:
            if len({re.sub(r"-no-\d+$", "", u.key) for u in found}) == 1:
                return found[-1]  # the same number twice, which is told
            die(f"{book.id} has more than one {_named(wanted)}: {', '.join(u.label for u in found[:12])}. Ask for a whole schedule", EXIT_USAGE, tool=TOOL)
        return found[0] if found else None

    versions = {v.name: v for day in days for v in book.of(day)}
    notices = False
    for v in sorted(versions.values(), key=lambda v: v.day, reverse=True):
        if unit := find(book.file(v)):
            return find, (unit.key, unit.label)
        notices = notices or not book.file(v).units
    if book.versions[-1].name not in versions and (unit := find(book.file(book.versions[-1]))):
        return find, (unit.key, unit.label)
    if notices or not book.file(book.versions[-1]).units:  # nobody can say that a law without its text lacks a provision
        return find, (wanted, _named(wanted))
    die(f"{book.id} has no {_named(wanted)} in the versions read: look at {book.page}", EXIT_NOT_FOUND, tool=TOOL)


# ---------------- the rules ----------------


def _speaks_of(unit: Unit, key: str) -> bool:
    """Whether a rule names the provision: "section 64", "sections 12 and 64(2)"."""
    schedule, _, section = key.partition("_") if key.startswith("sch") else ("", "", key)
    words = "\n".join(unit.lines)
    if schedule:
        return bool(re.search(rf"\bSchedules? (?:[^.;]{{0,60}}\b)?{re.escape(schedule[3:])}\b", words)) if schedule[3:] else False
    return bool(re.search(rf"\b(?:sections?|regulations?|rules?) (?:[^.;:]{{0,120}}?[\s(])?{re.escape(section[1:])}(?!\w|\.\d)", words, re.I))


def _own_rules(book: Book, key: str, makers: dict[str, str], young: bool) -> tuple[list[Unit], list[Unit]]:
    """(the transitional and savings provisions of the law itself that belong to a change of the provision, the others)."""
    held: dict[str, Unit] = {}
    parts: dict[str, list[Unit]] = {}
    for v in reversed(book.versions):  # a rule can have been left out later as spent
        if not (file := book.files.get(v.name)):
            continue
        for u in file.units:
            around = " ".join(_flat("".join(n.find("{*}heading").itertext())) for n in u.node.iterancestors("{*}part", "{*}division", "{*}subdivision") if n.find("{*}heading") is not None)
            if u.key != key and not key.startswith(f"{u.key}_") and u.key not in held and u.reason == "inEffect" and u.lines and _OWN.search(f"{u.title} {around}"):
                held[u.key] = u
                parts[u.key] = [i for i in file.inside if i.key.startswith(f"{u.key}_")]
    years = {m[-4:] for m in makers}
    fit: list[Unit] = []
    beside: list[Unit] = []
    for u in held.values():
        belongs = young or bool(set(u.makers) & set(makers)) or any(y in u.title for y in years)
        inside = [i for i in parts[u.key] if i.lines]
        if len(inside) > MAX_RULES:  # a long schedule, such as the one of the Companies Ordinance: only what names the provision
            naming = [i for i in inside if _speaks_of(i, key)]
            fit += naming
            beside += [u] * (belongs and not naming)
        elif belongs or _speaks_of(u, key):
            fit.append(u)
        elif makers:
            beside.append(u)
    fit.sort(key=lambda u: not _speaks_of(u, key))
    return fit[:MAX_RULES], [*fit[MAX_RULES:], *beside]


# ---------------- commands ----------------


def _asked(a: argparse.Namespace) -> tuple[str, str]:
    """(the chapter number, the provision that an address names)."""
    found = recognise(a.id)
    if found is None or found.source != "hk":
        die(f"{a.id!r} is not the number of a Hong Kong law: write the chapter number with hk/ in front, such as hk/486 for Cap. 486. Find it with `fazan search --in hk WORDS`", EXIT_USAGE, tool=TOOL)
    number = found.id.removeprefix("hk/")
    if "/" in number:
        die(f"{found.id} is a law by its year and number, which amends others or was not given a chapter yet. The open data of e-Legislation do not have it: open {SITE}{found.id}", EXIT_USAGE, tool=TOOL)
    if number.startswith("A"):
        die(f"{found.id} is an instrument, such as the Basic Law. Its file does not mark where an article begins, so it is not read here: open {SITE}{found.id}!en", EXIT_USAGE, tool=TOOL)
    return number, found.provision


def _with_book(number: str, work: Callable[[Book], Any]) -> Any:
    """Work with a law. When the lists and zips kept since this morning do not fit together, everything is fetched once more."""
    try:
        return work(Book(number, DAY))
    except Stale:
        info("the files on DATA.GOV.HK were made anew since the last look: fetching the lists again", tool=TOOL)
    try:
        return work(Book(number, 1))
    except Stale as exc:
        die(f"DATA.GOV.HK's lists and files do not fit together ({exc}), perhaps because they are being made anew: try again in an hour", EXIT_UPSTREAM, tool=TOOL)


def cmd_search(a: argparse.Namespace) -> None:
    words = re.findall(r"\w+", a.query.lower())
    if not words:
        die("write one or more words of the title", EXIT_USAGE, tool=TOOL)
    over = re.compile(r"\((?:repealed|omitted|expired|not adopted|suspended|replaced|rearranged)", re.I)
    found = [c for c in _listing("c", DAY).chapters.values() if c.kind != "I" and all(re.search(rf"\b{re.escape(w)}", c.title.lower()) for w in words)]
    if not found:
        die(f"No ordinance of Hong Kong, nor a law made under one, has {a.query!r} in its title. Instruments such as the Basic Law are not searched", EXIT_NOT_FOUND, tool=TOOL)
    found.sort(key=lambda c: (bool(over.search(c.title)), c.kind != "O", len(c.title), _order(c.number)))
    for c in found[: a.limit]:
        emit({"id": f"hk/{c.number}", "title": c.title, "citation_url": f"{SITE}hk/cap{c.number}!en"})


def _all_of(book: Book, day: str) -> list[Wording]:
    """Every provision on a day, or what is to be said of the whole law."""
    name = ("act", "The whole law")
    if early := book.outside(day, name):
        return [early]
    version = book.of(day)[-1]
    file = book.file(version)
    if not file.units:
        return [book.on(day, lambda _: None, name)]
    out = []
    for unit in file.units:
        def same(f: File, key: str = unit.key) -> Unit | None:
            return next((u for u in f.units if u.key == key), None)
        out.append(book.on(day, same, (unit.key, unit.label)))
    return out


def cmd_text(a: argparse.Namespace) -> None:
    number, inner = _asked(a)
    dated = re.search(r"@(\d{4}-\d\d-\d\d)", a.id)  # the day in an address counts
    today = _law._today8()
    day = _law._check_date8(a.as_of or (dated[1] if dated else None), "--as-of") or today
    if day > today:
        die(f"{_iso(day)} is still to come: the data have no text for it", EXIT_USAGE, tool=TOOL)
    _with_book(number, lambda book: _save_text(a, book, a.article or inner, day))


def _save_text(a: argparse.Namespace, book: Book, article: str, day: str) -> None:
    if article:
        find, name = _chosen(book, article, [day])
        found = [book.on(day, find, name)]
    else:
        found = _all_of(book, day)
    one = found[0] if len(found) == 1 else None
    if one and one.unread:
        die(f"{book.id}: {one.unread}", EXIT_UPSTREAM, tool=TOOL)
    version = next((w.version for w in found if w.version), None)
    file = book.files[version.name] if version else None
    state = one.state if one else "in_force" if any(w.state == "in_force" for w in found) else found[0].state
    points = book.open_points(version)
    gaps = [LIMITS, *points, *dict.fromkeys(g for w in found for g in ((w.unread,) if w.unread else ()) + w.open)]
    for told in (*gaps[:6], *([f"{len(gaps) - 6} more open points stand at the head of the file"] if len(gaps) > 6 else []), *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {book.id}: {told}", tool=TOOL)
    page = version.page if version else book.page
    label = found[0].name[1] if article else None
    retrieved = file.retrieved if file else _listed_at(book)
    head = [
        f"# {book.title}{f', {label}' if label else ''}", "", f"- **Act:** `{book.id}` (Cap. {book.number})", f"- **Citation URL:** {page}", f"- **Text of:** {_iso(day)}",
        *([f"- **Version:** from {_iso(version.day)}"] if version else []), f"- **Source:** {_law.CREDITS['hk']}", f"- **Data of:** {_iso(book.updated)}. A change that started later is not in them.",
        *(f"- **WARNING:** {g}" for g in gaps[:30]),
    ]
    write_artifact(
        a.out,
        safe_filename(f"{book.id}{f'_{found[0].name[0]}' if article else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(w.printed() for w in found)]) + "\n",
        kind="law",
        source_url=file.url if file else f"{DATA}hkel_list_c_all_en.xml",
        retrieved_at=retrieved,
        source_bytes=file.body if file else None,
        citation_url=page,
        version_or_as_of=day,
        extra={"id": book.id, "jurisdiction": "hk", "official": True, "article": label, "act_status": state, "gaps": gaps, "unmerged_changes": None if points else []},
    )


def _listed_at(book: Book) -> str:
    return cached_get(f"{DATA}hkel_list_c_all_en.xml", timeout=90.0, ttl_s=book.age, min_interval_s=1.0, check=_cut_off, tool=TOOL)[2][RETRIEVED_AT]


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    number, inner = _asked(a)
    if not a.article and not inner:
        die(f"which section? For example `fazan compare hk/{number} 1` or `fazan compare hk/{number} \"Schedule 1\"`", EXIT_USAGE, tool=TOOL)
    if late := [d for d in days.values() if d > days["today"]]:
        die(f"{_iso(late[0])} is still to come: the data have no text for it", EXIT_USAGE, tool=TOOL)
    return _with_book(number, lambda book: _compared(book, a.article or inner, days))


def _compared(book: Book, article: str, days: dict[str, str]) -> applicable.Comparison:
    names = {day: [n for n, d in days.items() if d == day] for day in sorted(set(days.values()))}
    find, name = _chosen(book, article, names)
    for day in names:  # all are read first: a later version can show that one before it is missing
        for v in book.of(day):
            book.file(v)
    found = {day: book.on(day, find, name) for day in names}
    gaps: dict[str, bool] = {LIMITS: False}
    for w in found.values():
        gaps |= {w.unread: True} if w.unread else {}
        gaps |= {told: False for told in w.open} | book.open_points(w.version)

    body: list[str] = []
    runs: list[tuple[list[str], Wording]] = []  # days in a row with the same words
    for day, w in found.items():
        if runs and (runs[-1][1].plain, runs[-1][1].marks[1:], runs[-1][1].unread) == (w.plain, w.marks[1:], w.unread) and (w.state == "in_force" or runs[-1][1].marks == w.marks):
            runs[-1][0].append(day)
        else:
            runs.append(([day], w))
    for same, w in runs:
        body += [*(f"{SECTION}{day} ({n})" for day in same for n in names[day]), "", w.printed(), ""]

    first = min(names)
    differs = len({w.plain for w in found.values()}) > 1
    cited: dict[str, str] = {}
    for w in found.values():
        cited |= w.unit.makers if w.unit else _makers(book.file(w.version).said) if w.version else {}
    early = found[first].unit
    between = {m: where for m, where in cited.items() if early is not None and m not in early.makers or early is None and m[-4:] >= first[:4]}
    recent = {m: where for m, where in cited.items() if m not in between and int(first[:4]) - 3 <= int(m[-4:]) <= int(first[:4])}
    for told, laws in (("changed it between the dates", between), ("changed it in the years before the first date, or later in the same year", recent)):
        if laws:
            listed = "; ".join(f"{m} ({SITE}{where})" for m, where in laws.items())
            gaps[f"by the notes of {name[1]}, these laws {told}: {listed}. They are not in the open data, so what they say about earlier cases was not read. Open them and look for transitional, savings and application provisions"] = False
    if differs and not between and all(w.state != "unknown" for w in found.values()):
        gaps[f"the words or the state changed, and the notes of {name[1]} name no law that did it between the dates. Look at {book.page}"] = False
    young = book.versions[0].day > FIRST and int(book.versions[0].day) > int(first) - applicable.RECENT
    rules, beside = _own_rules(book, name[0], between | recent, young)
    if beside and (differs or between or recent):
        shown = [f"{u.label}{f' ({u.title})' if u.title else ''}" for u in beside]
        gaps[f"the law has more transitional or savings provisions, not printed here: {'; '.join(shown[:12])}{f' and {len(shown) - 12} more' if len(shown) > 12 else ''}. See whether one is about your case"] = False

    notes = [f"the data are of {_iso(book.updated)} and are made anew about once a week: a change that started later is not in them"]
    titles = list(dict.fromkeys(w.unit.title for w in found.values() if w.unit and w.unit.title and w.state == "in_force"))
    if len(titles) > 1:
        notes.append(f"its heading changed too: {' / '.join(titles)}")
    if differs:
        notes.append("general rules on repealed and amended provisions: Interpretation and General Clauses Ordinance, hk/1, section 23")
    version = next((w.version for w in reversed(found.values()) if w.version), None)
    held = book.files.get(version.name) if version else None
    texts = ["\n".join(u.lines) for u in rules]
    return applicable.Comparison(
        act=book.id,
        article=name[1],
        title=f"{book.title} (Cap. {book.number}), {name[1]}",
        body=[*body, RULES, "", *([f"## {book.id}: the law itself", ""] if rules else []), *("\n".join([heading(u.headed, []), *u.lines, *u.notes, ""]) for u in rules)],
        act_status={n: found[day].state for n, day in days.items()},
        differs=differs or applicable.starts_later(texts, first, ""),
        changing_acts=[{"id": book.id, "rules": len(rules)}] if rules else [],
        gaps=gaps,
        source_url=held.url if held else f"{DATA}hkel_list_c_all_en.xml",
        citation_url=version.page if version else book.page,
        notes=notes,
        recent=[book.id] if rules else [],
        own={"data_of": book.updated},
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("hk", help="Ordinances of Hong Kong and the laws made under them, compared by date since 30 June 1997. No Basic Law, no court rulings").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by the words of its English title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A section, a schedule or a whole law, as it stood on a day")
    p.add_argument("id", help="hk/486 for Cap. 486, hk/485N, or an address on elegislation.gov.hk")
    p.add_argument("--article", help='64, "Schedule 1" or "Schedule 1 section 4"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the transitional provisions that the law itself holds", comparison)
    p.add_argument("id")
    p.add_argument("--article")
