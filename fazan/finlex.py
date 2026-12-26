"""The documents of Finlex, the law database of Finland, read for `fazan/fi.py`: nothing is fetched here.

A version of an act is named after the act that changed it, by that act's number: 20190127 is act 127 of 2019. It can print two
wordings of one part, the newer one first, then a note with the day on which it starts, then the older one. Each part that was changed
says by which act, and the act lists all of these with their days.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from functools import cached_property, lru_cache
import re
from typing import Any, Iterable

from lxml import etree

from fazan._law import dates_in

_NS = "{http://data.finlex.fi/schema/finlex}"
_DAY = r"\d{1,2}\.\d{1,2}\.\d{4}"
_BY = r"[^\W\d_]+[:.]lla"  # "L:lla", by an act; "A:lla", by a decree
_PARTS = ("part", "chapter", "section", "subsection", "paragraph", "subparagraph")
# What the editors write behind the newer of two wordings, or behind a part that was added.
_CHANGED = re.compile(
    rf"(?:{_BY} (?P<act>\d+/\d{{4}}) (?:muutettu|lisätty|kumottu) .{{1,60}}?|.{{1,60}}? (?:on|oli) {_BY} (?P<act2>\d+/\d{{4}}) väliaikaisesti muutetussa muodossaan)"
    rf" (?:(?:tulee|tuli) voimaan (?:(?P<start>{_DAY})|(?P<open>asetuksella \w+ ajankohtana))|(?:(?:on|oli) väliaikaisesti )?voimassa (?P<since>{_DAY}) ?[–-] ?(?P<until>{_DAY}))"
    r"\s?\.{0,2}(?P<older> Aiempi sanamuoto kuul\w+:\s*(?P<words>.*))?"
)
# What stands in the place of a part that was repealed.
_REPEALED = re.compile(rf"(?:.{{1,40}} (?:§|luku|osa|momentti|kohta|alakohta|liite)|Liite\b.{{0,20}}) on kumottu {_BY} {_DAY}/\d+(?:, joka (?:tulee|tuli) voimaan (?P<start>{_DAY}))?\s?[.,]?(?P<older> Aiempi sanamuoto kuul\w+:)?")
# What stands in the place of a part that held for a time only.
_ENDED = re.compile(rf".{{1,40}} oli väliaikaisesti voimassa {_DAY} ?[–-] ?{_DAY} {_BY} \d+/\d{{4}}\s?\.?")
_ON_TIME = re.compile(r"\btul(?:ee|i|evat|ivat)\b.*\bvoimaan\b|\bvoimassa\b|\bAiempi\b|väliaikais", re.I)
_OTHER_LAW = re.compile(r"(?:Ks\. |Tämä laki |(?:L|A)\b |[^\W\d_]+(?:L|A) )(?!.*Aiempi)")
_STARTS = re.compile(r"\btul(?:ee|evat)\b[^.]*\bvoimaan\b|\bvoimaan\b[^.]*\btul(?:ee|evat)\b", re.I)


def flat(node: Any) -> str:
    return " ".join("".join(node.itertext()).split())


def name(node: Any) -> str:
    return etree.QName(node).localname if isinstance(node.tag, str) else ""


def base(eid: str) -> str:
    """The name of a part without the versions in it: chp_1__sec_3av20230403__subsec_1v20260412 is chp_1__sec_3a__subsec_1."""
    return re.sub(r"v\d{8}(?:-\d+)?(?=__|$)", "", eid)


def day_of(printed: str) -> str:
    """1.7.2019 as 20190701."""
    d, m, y = printed.split(".")
    return f"{y}{int(m):02d}{int(d):02d}"


def number(year: str, no: str) -> int:
    """An act as Finlex numbers its versions: 127 of 2019 is 20190127, 39-001 of 1889 is 18890039."""
    return int(year) * 10000 + int(no.partition("-")[0])


def written(num: int) -> str:
    return f"{num % 10000}/{num // 10000}"


def is_note(node: Any) -> bool:
    return node.get("name") in ("noteAuthorial", "noteEditorialSource")


@dataclass(frozen=True)
class Amendment:
    """An act that changed this one, as Finlex lists it."""

    num: int
    days: tuple[str, ...]  # the day it started; several when parts of it started on days of their own; () when no day is given
    ends: str = ""
    says: str = ""  # which provisions it changed: "muutt. 7 luvun 2 §:ää; lis. 3 luvun 6 §"

    @property
    def id(self) -> str:
        return f"fi/{self.num // 10000}/{self.num % 10000}"

    def begun(self, day: str) -> bool | None:
        """None: only a part of it had, or its start is not known."""
        return None if not self.days or self.days[0] <= day < self.days[-1] else day >= self.days[-1]

    def touches(self, provision: Provision) -> bool | None:
        """Whether it changed a provision, as the editors list it. None: they do not say, or not in a way that can be read."""
        return _touches(self.says, provision.kind, provision.chapter, provision.number)


@lru_cache(maxsize=None)
def _named(says: str) -> tuple[str, tuple[tuple[int, str], ...], tuple[tuple[str, tuple[int, str], tuple[int, str]], ...], bool]:
    """(the note without the names of other acts, chapters changed as a whole, sections as (chapter, first, last), whether all of it was read)."""
    text = re.sub(r"\([^)]*\)|\b(?:L|A)\s\d+/\d{4}(?: voimaantulosäännö\w+)?", " ", says)
    chapters = r"((?:\d+(?: [a-z]\b)?(?:, | ja ))*\d+(?: [a-z]\b)?) luku\b"
    whole = tuple(_key(c) for listed in re.findall(chapters, text) for c in re.split(r", | ja ", listed))
    chapter, numbers, sections, read = "", [], [], True
    for token in re.finditer(r"(?P<chapter>\d+(?: [a-z]\b)?) luvun|(?P<range>(?P<a>\d+(?: [a-z]\b)?) ?[–-] ?(?P<b>\d+(?: [a-z]\b)?|[a-z]\b))|(?P<one>\d+(?: [a-z]\b)?)|(?P<end>§)", re.sub(chapters, " ", text)):
        if token["chapter"]:
            chapter = token["chapter"]
        elif token["range"]:
            last = token["b"] if token["b"][0].isdigit() else f"{_key(token['a'])[0]} {token['b']}"
            numbers.append((_key(token["a"]), _key(last)))
        elif token["one"]:
            numbers.append((_key(token["one"]),) * 2)
        else:
            read = read and bool(numbers)
            sections += [(chapter, a, b) for a, b in numbers]
            numbers = []
    return text, whole, tuple(sections), read and not numbers


@lru_cache(maxsize=None)
def _touches(says: str, kind: str, chapter: str, no: str) -> bool | None:
    text, whole, sections, read = _named(says)
    if not re.search(r"\w", re.sub(r"\b(?:muutt|kum|lis)\b", "", text)):
        return False if "voimaantulosäännö" in says else None
    if kind == "attachment":
        return True if re.search(r"\bliit", text, re.I) else False if "§" in text else None
    if re.search(r"\b(?:osa|osan|osasto\w*|nimike)\b", text):
        return None
    if chapter and _key(chapter) in whole:
        return True
    if any(a <= _key(no) <= b and (not within or not chapter or _key(within) == _key(chapter)) for within, a, b in sections):
        return True
    return False if read and (sections or whole) else None


def _key(no: str) -> tuple[int, str]:
    found = re.fullmatch(r"(\d+) ?([a-z]*)", no.strip().lower())
    return (int(found[1]), found[2]) if found else (0, no)


@dataclass(frozen=True)
class Provision:
    """A section, or an annex, on one day: its words, and what stands against them."""

    kind: str  # section or attachment
    id: str
    number: str  # "2 a", "3.1"
    chapter: str = ""
    part: str = ""
    title: str = ""
    lines: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    repealed: bool = False
    starts: str = ""  # of these words; "" when no change is noted
    begun: bool = True  # whether it stood in the act on the day
    writers: frozenset[int] = frozenset()  # the acts that wrote parts of it, or repealed them
    repealers: frozenset[int] = frozenset()  # those that only repealed a part: older versions often do not mark that
    settled: frozenset[int] = frozenset()  # those for which a note tells the day
    late: frozenset[int] = frozenset()  # those that had not begun, though their words are printed and no note tells the older ones
    doubts: tuple[str, ...] = ()

    def label(self, with_chapter: bool) -> str:
        if self.kind == "attachment":
            return f"Liite {self.number}".strip()
        return f"{f'{self.chapter} luku ' if with_chapter and self.chapter else ''}{self.number} §"


@dataclass
class _Reading:
    """What is met while the wording of one day is put together."""

    day: str
    amendments: dict[int, Amendment]
    notes: list[str] = field(default_factory=list)
    doubts: list[str] = field(default_factory=list)
    starts: list[str] = field(default_factory=list)
    writers: set[int] = field(default_factory=set)
    standing: set[int] = field(default_factory=set)  # those that wrote words which are still there
    settled: set[int] = field(default_factory=set)
    late: set[int] = field(default_factory=set)
    begun: bool = True

    def fresh(self) -> _Reading:
        return _Reading(self.day, self.amendments)

    def take(self, other: _Reading) -> _Reading:
        for own, its in ((self.notes, other.notes), (self.doubts, other.doubts), (self.starts, other.starts)):
            own += [x for x in its if x not in own]
        for held, more in ((self.writers, other.writers), (self.standing, other.standing), (self.settled, other.settled), (self.late, other.late)):
            held |= more
        return self

    def written(self, node: Any, told: bool = False) -> None:
        """Take in the act that wrote a part. told: a note gives the day of these words."""
        marks = [node.get(_NS + "originalVersion", "").strip("@")] if node.get(_NS + "originalVersion") else []
        for num in {int(m[:8]) for m in marks if re.match(r"\d{8}", m)}:
            self.act(num, told)

    def act(self, num: int, told: bool = False) -> None:
        self.writers.add(num)
        change = self.amendments.get(num) or Amendment(num, ())
        begun = change.begun(self.day)
        if told:
            self.settled.add(num)
        elif begun is False:
            self.late.add(num)
        elif begun is None:
            self.doubts.append(f"Finlex gives no single day for the start of act {written(num)}, which wrote a part of these words" + (f": {', '.join(change.days)}" if change.days else ""))
        elif change.ends and change.ends < self.day:
            self.doubts.append(f"act {written(num)}, which wrote a part of these words, was in force only until {change.ends}")
        if begun and not told:
            self.starts.append(change.days[-1])


def _valid(note: str, reading: _Reading) -> tuple[bool, bool, str] | None:
    """(whether the words before a note stood on the day, whether the older ones follow, the older ones when the note holds them)."""
    found = _CHANGED.fullmatch(note) or _REPEALED.fullmatch(note)
    if not found or found.re is _REPEALED and not found["start"]:
        return None
    said = found.groupdict()
    start, until = said.get("start") or said.get("since"), said.get("until")
    start, until = day_of(start) if start else "", day_of(until) if until else ""
    act = said.get("act") or said.get("act2")
    change = reading.amendments.get(number(*reversed(act.split("/")))) if act else None
    stood = bool(start) and start <= reading.day and (not until or reading.day <= until)
    if change and change.days:
        reading.settled.add(change.num)
        # Its start can have been moved after this version was made, or the time for which it held can have been made longer. The list
        # gives an end only when all of the act has one: without it the end in the note is the one of this part.
        moved = start not in change.days if start else True
        now = stood
        if moved or until and change.ends not in ("", until):
            now = change.begun(reading.day) and not (change.ends or until or reading.day) < reading.day
        if now is None or bool(now) != stood:
            reading.doubts.append(f"the note on act {written(change.num)} and Finlex's list of changes give different days: {note}")
            stood = stood if now is None else bool(now)
    if stood and start:
        reading.starts.append(start)
    return stood, bool(said.get("older")), said.get("words") or ""


@dataclass
class _Part:
    """A part of a provision or of an act, with what is said of it on the day."""

    node: Any
    said: _Reading
    words: str | None = None  # when only a note holds them
    stood: bool = True  # False: it was added later, and nothing stood in its place


def _children(node: Any, reading: _Reading) -> list[_Part]:
    """The parts of a node as they stood on the day.

    Of two wordings of one part the first whose time had come is taken. A part is known by its name and its number, since the older
    wording does not always follow at once, and the names of two parts are sometimes mixed up."""
    rows: list[tuple[Any, tuple[str, str], list[str]]] = []
    for child in node:
        if not name(child):
            continue
        if is_note(child):
            (rows[-1][2] if rows else reading.notes).append(flat(child))
            continue
        no = child.find("{*}num")
        rows.append((child, (base(child.get("eId") or f"{name(child)}{len(rows)}"), flat(no) if no is not None else ""), []))
    out: dict[tuple[str, str], list[_Part]] = {}
    told: dict[tuple[str, str], bool] = {}  # part -> whether a note or a repeal leads from the wording taken to an older one
    older_next = False
    for child, key, notes in rows:
        part = _Part(child, reading.fresh())
        repeal = _gone(child) if name(child) in _PARTS else ""
        verdicts = []
        for n in filter(None, (repeal, *notes)):
            if verdict := _valid(n, part.said):
                verdicts.append(verdict)
            elif n == repeal and (_REPEALED.fullmatch(n) or _ENDED.fullmatch(n)):
                continue  # it stands since the act that repealed it began, like any other change
            elif n == repeal or _ON_TIME.search(n) and not _OTHER_LAW.match(n) and "oikaistu" not in n:
                part.said.doubts.append(f"a note of the editors on the time of these words could not be read: {n}")
        if older_next and key not in out:
            part.said.doubts.append("the older wording printed here belongs to no part that can be told")
        older_next = any(older and not words for _, older, words in verdicts)
        part.said.notes += notes
        before = out.setdefault(key, [])
        if before and before[-1].stood:
            if not told[key] and SequenceMatcher(None, flat(before[-1].node), flat(child), autojunk=False).ratio() < 0.5:
                part.said.notes += notes  # a part was put in, and the one behind it kept its name: both stand
                part.said.written(child)
                part.said.standing |= part.said.writers
                before.append(part)
            elif not told[key]:
                before[-1].said.doubts.append("Finlex prints two wordings of a part and does not say which one stood on this day")
                before.append(part)
            continue
        part.stood = all(stood for stood, _, _ in verdicts)
        if not part.stood and (words := next((words for _, _, words in verdicts if words), "")):
            part.stood, part.words = True, words
        elif part.stood:
            part.said.written(child, bool(verdicts) or bool(_ENDED.fullmatch(repeal)))
            part.said.standing |= set() if repeal else part.said.writers
        elif older_next:
            part.said.doubts.append("the older wording that a note names was not found")
        if before:  # the note on the newer wording says until when this one stood
            older = before.pop().said
            older.doubts = [d for d in older.doubts if not d.startswith("the older wording that")]
            part.said = older.take(part.said)
        told[key] = bool(verdicts)
        before.append(part)
    return [part for parts in out.values() for part in parts]


def _gone(node: Any) -> str:
    """What the editors write in the place of a part that was repealed or that held for a time only, "" for one that stands.

    Such a part has one paragraph and nothing else: the words also stand at the head of a chapter whose first section was repealed."""
    kids = [c for c in node if name(c) and name(c) != "num" and not is_note(c)]
    if len(kids) == 1 and name(kids[0]) == "subsection" and name(node) == "section" and "§ o" in flat(kids[0])[:12]:
        return _gone(kids[0])
    if len(kids) != 1 or name(kids[0]) != "content" or len(kids[0]) != 1:
        return ""
    said = flat(kids[0])
    return said if re.match(rf".{{1,45}} (?:on kumottu|oli väliaikaisesti voimassa .{{1,30}}) {_BY} ", said) else ""


def _words(node: Any, reading: _Reading) -> str:
    """The words of a paragraph without the marks of the editors, which lead to the act that wrote it: "(17.12.2020/1040)"."""
    out = [node.text or ""]
    for child in node:
        if name(child) == "img":
            out.append("[IMAGE: see the page]")
        elif name(child) == "ref" and (mark := re.match(r"#entryIntoForce_(\d{8})", child.get("href") or "")):
            reading.act(int(mark[1]))
        elif name(child):
            out.append(_words(child, reading))
        out.append(child.tail or "")
    return "".join(out)


def _lines(node: Any, reading: _Reading, older: str | None = None) -> list[str]:
    """A part line by line: "1) työntekijän sairautta"."""
    kind = name(node)
    if older is not None:
        return [older]
    if kind in ("p", "num", "heading", "crossHeading"):
        return [words] if (words := " ".join(_words(node, reading).split())) else []
    if kind == "tr":
        return [" | ".join(" ".join(_words(cell, reading).split()) for cell in node)]
    if kind == "block" and node.get("name") == "image" or kind == "img":
        return ["[IMAGE: see the page]"]
    if kind in _PARTS and (gone := _gone(node)):
        reading.notes.append(gone)
        return []
    out: list[str] = []
    no = ""
    for part in _children(node, reading):
        reading.take(part.said)
        if not part.stood:
            continue
        if name(part.node) == "num":
            no = " ".join(_words(part.node, reading).split())
        elif said := _lines(part.node, reading, part.words):
            out += [f"{no} {said[0]}".strip(), *said[1:]]
            no = ""
    return out


def _provision(node: Any, kind: str, reading: _Reading, chapter: str, part: str, above: str) -> Provision:
    """A section or an annex with what the parts of the act around it say too."""
    title, no, lines = "", "", []
    if repealed := _gone(node):
        reading.notes.append(repealed)
    for held in _children(node, reading):
        reading.take(held.said)
        if not held.stood:
            continue
        if name(held.node) == "num":
            no = " ".join(_words(held.node, reading).split())
        elif name(held.node) == "heading":
            title = " ".join(_lines(held.node, reading, held.words))
        elif not repealed:
            lines += _lines(held.node, reading, held.words)
    if kind == "attachment":
        said = re.match(r"Liite\s*([\d.]+(?: [a-z]\b)?|[A-Z]\b|[IVX]+\b)?[:.]?\s*(.*)", title, re.I)
        no, title = (said[1] or "", said[2]) if said else ("", title)
    if any("[IMAGE" in line for line in lines):
        reading.doubts.append("a part is an image and missing here: open the page")
    return Provision(
        kind, base(node.get("eId") or ""), no.replace("§", "").strip(), chapter, part, title or (above if kind == "section" else ""), tuple(lines), tuple(dict.fromkeys(reading.notes)),
        bool(repealed) or kind == "section" and not lines, max(reading.starts, default=""), True, frozenset(reading.writers), frozenset(reading.writers - reading.standing), frozenset(reading.settled), frozenset(reading.late), tuple(dict.fromkeys(reading.doubts)),
    )


class Document:
    """One version of an act, or an act as it was published."""

    def __init__(self, body: bytes, url: str = "", retrieved: str = "", root: Any = None) -> None:
        self.body, self.url, self.retrieved = body, url, retrieved
        self.root = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)) if root is None else root
        self.meta = self.root.find(".//{*}meta/{*}proprietary")
        self.body_node = self.root.find(".//{*}act/{*}body")

    @property
    def usable(self) -> bool:
        return bool(self.act and self.title) and self.meta is not None and self.body_node is not None

    @cached_property
    def act(self) -> str:
        """2001/55"""
        found = re.fullmatch(r"/akn/fi/act/statute(?:-consolidated)?/(\d{4}/\d+(?:-\d+)?)", next((e.get("value", "") for e in self.root.iterfind(".//{*}FRBRWork/{*}FRBRuri")), ""))
        return found[1] if found else ""

    @cached_property
    def num(self) -> int:
        """The number of this version: the act that made it, or the act itself when nothing has changed it. It is taken from the
        address of the version: the field `FRBRversionNumber` can name an earlier act than the last one worked in."""
        said = re.search(r"@(\d{8})$", next((e.get("value", "") for e in self.root.iterfind(".//{*}FRBRExpression/{*}FRBRuri")), ""))
        return int(said[1]) if said else number(*self.act.split("/"))

    @property
    def title(self) -> str:
        found = self.root.find(".//{*}preface//{*}docTitle")
        return flat(found) if found is not None else ""

    @property
    def said_of_act(self) -> list[str]:
        return [flat(e) for e in self.root.iterfind(".//{*}preface//*") if is_note(e)]

    @property
    def issued(self) -> str:
        return next((e.get("date", "").replace("-", "") for e in self.root.iterfind(".//{*}FRBRWork/{*}FRBRdate") if e.get("name") == "dateIssued"), "")

    @cached_property
    def force(self) -> tuple[str, str, str]:
        """(the day the act started, its last day, what the editors add to them)."""
        own = self.meta.find(_NS + "inForce")
        get = lambda tag: next((e.get("date", "").replace("-", "") for e in (own.iter(_NS + tag) if own is not None else ())), "")  # noqa: E731
        said = " ".join(filter(None, (flat(e) for e in (own.iter(_NS + "noteEditorial") if own is not None else ()))))
        return get("dateEntryIntoForce"), get("dateInForceEnd"), said

    @property
    def over(self) -> bool:
        said = self.meta.find(_NS + "isInForce")
        return said is not None and said.get("value") == "false"

    def entry(self, num: int) -> tuple[str, list[str], list[str]]:
        """(name, lines, notes) of what the act `num` says on its own start and on older cases. No lines: it is not printed here."""
        heads, lines, notes = [], [], []
        for held in self.root.iter("{*}hcontainer"):
            if not re.fullmatch(rf"entryIntoForce_{num}(?:-\d+)?", held.get("eId") or ""):
                continue
            heads += [flat(h).rstrip(":") for h in held.iterchildren("{*}heading")]
            for p in held.iterfind("{*}content/*"):
                words = flat(p)
                preparatory = re.match(r"(?:HE|LA|KM|LVM|\w+VM|EV) \d+/\d{4}", words)
                (notes if is_note(p) or preparatory else lines).append(words) if words else None
        return (heads or [written(num)])[0], lines, notes

    @cached_property
    def amendments(self) -> dict[int, Amendment]:
        out: dict[int, Amendment] = {}
        for row in self.meta.iterfind(f"{_NS}amendedBy/{_NS}statuteReference"):
            ref = row.find(_NS + "ref")
            found = re.search(r"/statute/(\d{4})/(\d+(?:-\d+)?)", ref.get("href") or "") if ref is not None else None
            if found:
                num = number(*found.groups())
                days = {e.get("date", "").replace("-", "") for e in row.iter(_NS + "dateEntryIntoForce")} - {""}
                ends = max((e.get("date", "").replace("-", "") for e in row.iter(_NS + "dateInForceEnd")), default="")
                days |= {day_of(d) for e in row.iterfind(f"{_NS}inForce/{_NS}noteEditorial") for d in re.findall(_DAY, flat(e))}
                out[num] = Amendment(num, self._days(num, days), ends, "; ".join(flat(e) for e in row.iterchildren(_NS + "noteEditorial")))
        # The text can name an act that the list has not taken in yet.
        marks = {int(m[1]) for e in self.body_node.iter() if (m := re.match(r"@(\d{8})", e.get(_NS + "originalVersion") or ""))}
        return out | {num: Amendment(num, self._days(num, set())) for num in marks - set(out)}

    def _days(self, num: int, listed: set[str]) -> tuple[str, ...]:
        """The list gives one day also for an act of which some parts start later: the act itself says it."""
        return tuple(sorted(listed | set(start_days(self.entry(num)[1]))))

    def provisions(self, day: str, amendments: dict[int, Amendment]) -> list[Provision]:
        """All sections and annexes as they stood on a day."""
        out: list[Provision] = []

        def walk(node: Any, reading: _Reading, chapter: str, part: str) -> None:
            above = ""
            for held in _children(node, _Reading(day, amendments)):
                child, kind = held.node, name(held.node)
                here = reading.fresh().take(reading).take(held.said)
                no = child.find("{*}num")
                said = re.sub(r"\s*(?:luku|osa)\b.*", "", flat(no)) if no is not None else ""
                if kind == "crossHeading":
                    above = " ".join(_lines(child, here, held.words)) if held.stood else above
                elif kind == "section" or child.get("name") == "attachment":
                    out.append(replace(_provision(child, "section" if kind == "section" else "attachment", here, chapter, part, above), begun=held.stood and here.begun))
                elif kind in ("chapter", "part") and _gone(child):
                    out.append(Provision(kind, base(child.get("eId") or ""), "", said if kind == "chapter" else chapter, said if kind == "part" else part, notes=(_gone(child),), repealed=True, starts=max(here.starts, default="")))
                elif kind in ("chapter", "part") or child.get("name") in ("statuteProvisionsWrapper", "attachments"):
                    here.begun = reading.begun and held.stood
                    walk(child, here, said if kind == "chapter" else chapter, said if kind == "part" else part)

        walk(self.body_node, _Reading(day, amendments), "", "")
        return out


def start_days(lines: Iterable[str]) -> list[str]:
    """The days in the sentences that say when an act, or a part of it, starts."""
    sentences = (re.sub(r"\bvoimassa\b.*", "", s) for line in lines for s in re.split(r"(?<=[.;])\s+(?=[A-ZÅÄÖ])", line))  # not until when it holds
    return sorted({d for s in sentences if _STARTS.search(s) for d in dates_in(s)})
