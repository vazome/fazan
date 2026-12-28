"""Australian federal law from the Federal Register of Legislation (CC BY 4.0): `fazan law au search|text|applicable`.

The register lists every version of an act with the days it held and the acts that made it, and keeps a file for most of them. It
says itself when a version has no file. A version begins on the day of a change, but the first one begins with the assent, which is
often before the sections start: that is read from the history at the end of the act. No state or territory law, no court rulings.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import cached_property
import io
import json
import re
from typing import Any, Iterable, Iterator
from urllib.parse import quote
import zipfile

from lxml import etree

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, now_iso, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note
from fazan.stored import local_day

TOOL = "law"
API = "https://api.prod.legislation.gov.au/v1/"
SITE = "https://www.legislation.gov.au/"
PAGE = 100  # versions in one answer
MAX_PAGES = 15
MAX_FILE, MAX_ALL = 60_000_000, 250_000_000  # bytes unpacked; the income tax act, the largest seen, has 33 million in 12 parts
MAX_MAKERS = 6  # amending acts read for the rules of one comparison
MAX_RULES = 15  # passages printed of one of them
OUR_NOTE = note("Fazan")
LIMITS = (
    "court rulings, changes that another law makes without altering this text (modifications), and the law of the states and territories are not shown here. "
    "Say in the answer whether you looked for them"
)
_KEPT = {"InForce"}
_OVER = {"Repealed": "was repealed", "Ceased": "ceased", "NeverEffective": "never took effect"}
_AIMED = re.compile(r"\b(?:transitional|savings?|application(?! (?:for|to|by|form|fee|is|must|may)\b))\b", re.I)
_OWN = re.compile(r"\b(?:transitional|savings?|application provisions?|application of (?:the )?(?:amendments|amending))\b", re.I)  # in the act itself, where "Application of this Division" is no such rule
_PLACES = r"(?:sub)?(?:sections?|regulations?|rules?|clauses?|paragraphs?|subparagraphs?)"
_FRAME = re.compile(r"\b(?:In this (?:section|clause|item|Part|Division|Schedule)|This (?:section|clause|item|subsection|subclause) (?:applies|does not apply)|Despite (?:sub)?(?:section|clause))\b")  # says what the rest of the rule means or covers
_NAMES_ANY = re.compile(rf"\b{_PLACES}\s+(?:\d|[A-Z]{{1,3}}\d)", re.I)
_MONTHS = {m[:3]: n for m, n in _law.MONTHS.items() if m in "january february march april may june july august september october november december".split()}
_DAY = re.compile(r"\b(\d{1,2}) (Jan|Feb|Mar|Apr|May|June?|July?|Aug|Sept?|Oct|Nov|Dec)[a-z]*\.? (\d{4})\b")


def _day8(stamp: Any) -> str:
    return stamp[:10].replace("-", "") if isinstance(stamp, str) and re.match(r"\d{4}-\d\d-\d\d", stamp) else ""


def _iso(day: str) -> str:
    return _law._iso_date(day)


def _days_in(text: str) -> list[str]:
    """Days written "7 Apr 2009", as the histories do, or in full."""
    return [f"{y}{_MONTHS[m[:3].lower()]:02d}{int(d):02d}" for d, m, y in _DAY.findall(text)]


def _slug(text: str) -> str:
    return re.sub(r"[^\w.]+", "-", text).strip("-.").lower()


# ---------------- asking the register ----------------


def _get(path: str, **params: Any) -> tuple[int, bytes, dict[str, str], str]:
    return cached_get(API + path, params=params or None, timeout=120.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)


def _json(path: str, **params: Any) -> Any:
    """The answer of the register, None when it knows nothing of the thing asked for (404)."""
    status, body, _, address = _get(path, **params)
    if status == 404:
        return None
    try:
        told = json.loads(body) if status == 200 else None
    except ValueError:
        told = None
    if not isinstance(told, dict):
        die(f"the Federal Register of Legislation gave no usable answer for {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return told


def _rows(told: Any) -> list[dict[str, Any]]:
    if told is None or not isinstance(told.get("value"), list) or not all(isinstance(row, dict) for row in told["value"]):
        die("the Federal Register of Legislation answered without a list; try again later", EXIT_UPSTREAM, tool=TOOL)
    return told["value"]


def _named(a: argparse.Namespace) -> str:
    """The register's id of the act asked for, such as C2004A03712."""
    found = recognise(a.id)
    if found is None or found.source != "au":
        die(f"{a.id!r} is not the id of an Australian federal law: write it with au/ in front, such as au/C2009A00028. Find it with `fazan search --in au WORDS`. Of the states, Queensland (au-qld), South Australia (au-sa), Tasmania (au-tas) and Western Australia (au-wa) are covered", EXIT_USAGE, tool=TOOL)
    number = found.id.removeprefix("au/")
    if number[5] == "C":  # one version of an act, with a number of its own
        rows = _rows(_json("versions", **{"$filter": f"registerId eq '{number}'", "$top": 2}))
        if not rows:
            die(f"the Federal Register of Legislation has no {number}", EXIT_NOT_FOUND, tool=TOOL)
        die(f"{number} is one version of an act, {rows[0].get('name')}, from {str(rows[0].get('start'))[:10]}. Use the act itself, au/{rows[0].get('titleId')}, and give the day of the case", EXIT_USAGE, tool=TOOL)
    return number


# ---------------- a file: its provisions and its history ----------------


@dataclass
class Unit:
    """A section, a clause of a schedule, an item of an amending act, or the text that stands under another heading."""

    key: str  # 13g, sch-1-3, sch-1-item-45
    label: str  # Section 13G, "Schedule 1, provision 3": some schedules have clauses, others sections
    title: str
    place: str = ""  # the headings above it
    lines: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def plain(self) -> str:
        return "\n".join(self.lines)

    @property
    def headed(self) -> str:
        return f"{self.key} — {self.label}" + (f": {self.title}" if self.title else "")


@dataclass(frozen=True)
class Law:
    """A row of the table of acts at the end of a compilation: the act itself or one that changed it."""

    name: str
    number: str  # "83, 2022", or the id of an instrument
    made: str
    starts: tuple[str, ...]  # "sch 1 (item 45): 13 Dec 2022"
    rules: str  # where its application, saving and transitional provisions stand; "" when the table has none


_BREAK = "\x1f"  # a new line inside a paragraph; no XML text can hold this sign


def _words(e: Any) -> str:
    """The words of one paragraph. A raised figure is written ^2, a picture by its description."""
    name, style = etree.QName(e).localname, e.get("style") or ""
    if re.search(r"display:\s*none", style):  # left over from the template of the office: "Do not delete"
        return ""
    if name == "br":
        return _BREAK
    if name == "img":
        return f" [IMAGE {' '.join((e.get('alt') or 'without a description').split())}: see the page] "
    out = (e.text or "") + "".join((_words(c) if isinstance(c.tag, str) else "") + (c.tail or "") for c in e)
    return "^" + out if out.strip() and re.search(r"vertical-align:\s*super", style) else out


def _flat(e: Any) -> str:
    return " ".join(_words(e).replace("\u2011", "-").replace(_BREAK, " ").split())  # its hyphens that do not break would stop a quotation


def _tag(e: Any) -> str:
    return etree.QName(e).localname if isinstance(e.tag, str) else ""


def _blocks(e: Any) -> Iterator[Any]:
    """The paragraphs, headings and tables of a page, in order."""
    for child in e:
        name = _tag(child)
        if name in ("p", "table") or re.fullmatch(r"h[1-6]", name) or name == "li" and not any(_tag(x) in ("p", "table", "ul", "ol") for x in child.iter(etree.Element)):
            yield child
        elif name:
            yield from _blocks(child)


def _cells(table: Any) -> list[list[list[str]]]:
    """A table by rows and cells, each cell by its paragraphs."""
    out = []
    for row in table.iter("{*}tr"):
        out.append([[t for b in ([*_blocks(cell)] or [cell]) for part in _words(b).split(_BREAK) if (t := " ".join(part.replace("\u2011", "-").split()))] for cell in row if _tag(cell) in ("td", "th")])
    return out


_SCHEDULE = re.compile(r"(?:the )?(?:(first|second|third|fourth|fifth|sixth) )?schedule\b\s*([\dA-Z][\w.-]*)?", re.I)
_ORDINALS = {w: str(n) for n, w in enumerate("first second third fourth fifth sixth".split(), 1)}


def _schedule_key(named: re.Match[str]) -> str:
    return f"sch-{_slug(named[2])}" if named[2] else f"sch-{_ORDINALS[named[1].lower()]}" if named[1] else "sch-0"


_BY_SCHEDULE = re.compile(r"sch-([\d.]+[a-z]*)(?=-|$)")  # sch-0 is a schedule without a number
_HISTORY = re.compile(r"ENotesHeading|NotesSection|TableOfActsHead|TableofActs|ENoteNo")


class File:
    """The text of one version of an act."""

    def __init__(self, pages: list[Any], url: str, body: bytes, retrieved: str) -> None:
        self.url, self.body, self.retrieved = url, body, retrieved
        self.units: list[Unit] = []
        self.listed: set[str] = set()  # the sections that its own table of contents names
        self.tables: list[Any] = []  # of the notes at the end
        self.after: list[tuple[str, str]] = []  # (class, words) of the paragraphs there
        self.schedule = ""
        for page in pages:
            self._read(page)
        seen: dict[str, int] = {}
        for unit in self.units:
            seen[unit.key] = seen.get(unit.key, 0) + 1
        self.twice = {key for key, times in seen.items() if times > 1}

    def _read(self, page: Any) -> None:
        unit: Unit | None = None  # each part of a long act begins with a cover and a table of contents
        heads: dict[int, str] = {}
        contents = ""  # the schedule that the table of contents has come to
        items = False  # in a schedule that amends other acts, headings of sections belong to the words to be inserted
        for e in _blocks(page):
            kind = e.get("class") or ""
            if self.after or _HISTORY.match(kind):
                if _tag(e) == "table":
                    self.tables.append(e)
                self.after.append((kind, _flat(e) if _tag(e) != "table" else ""))
                continue
            if _tag(e) == "table":
                if unit:
                    unit.lines += [" | ".join(" ".join(cell) for cell in row) for row in _cells(e) if any(row)]
                continue
            words = _flat(e)
            if re.search(r"TOC\d|TofSects", kind):
                if re.fullmatch(r"TOC[126]", kind) and (named := _SCHEDULE.match(words)):
                    contents = f"{_schedule_key(named)}-"
                if kind == "TOC5" and words:
                    self.listed.add(contents + _slug(words.split()[0]))
                continue
            if not words or kind == "Header":
                continue
            if kind == "2ndRd":  # the speech in parliament, printed behind the last item of an act
                unit = None
                continue
            level = int(m[1]) if (m := re.fullmatch(r"ActHead(\d)", kind) or re.fullmatch(r"h(\d)", _tag(e))) else 0
            if kind == "Schedule":  # in reprints of the 1990s
                level = 1
            if items and (1 <= level <= 5):
                level = 0
            if kind == "LongT" and not self.units:
                unit = self._add("preamble", "Preamble", "", "")
                unit.lines.append(words)
            elif level in (1, 2, 3, 4, 6, 7, 8, 9):
                rank = level - 5 if level > 5 else level
                heads = {n: h for n, h in heads.items() if n < rank} | {rank: words}
                unit = None
                if (named := _SCHEDULE.match(words)) and level in (1, 2, 6):
                    self.schedule = _schedule_key(named)
                    items = False
                    title = re.sub(r"^[\s—–:-]+", "", words[named.end():])
                    unit = self._add(self.schedule, self._schedule_name, title, "")
                elif level != 9:
                    unit = self._add("-".join(filter(None, (self.schedule, _slug(words)[:50].strip("-")))), words, "", " / ".join(heads[n] for n in sorted(heads) if n < rank))
            elif level == 5:
                number = "".join(_words(x) for x in e.iter("{*}span") if x.get("class") == "CharSectno").replace("\u2011", "-").strip()
                title = words.removeprefix(number).strip() if number else words
                unit = self._section(number, re.sub(r"\s*\[\s*see Notes?\b[^\]]*\]", "", title), heads)
            elif (kind in ("ItemHead", "Transitional")) and (numbered := re.match(r"(\d+[A-Z]*)\s+(.+)", words)) and self.schedule:
                items = True
                unit = self._add(f"{self.schedule}-item-{numbered[1].lower()}", f"{self._schedule_name}, item {numbered[1]}", numbered[2], " / ".join(heads[n] for n in sorted(heads)))
            elif unit:
                unit.lines.append(words)

    @property
    def _schedule_name(self) -> str:
        return "Schedule" + (f" {self.schedule[4:].upper()}" if self.schedule != "sch-0" else "")

    def _add(self, key: str, label: str, title: str, place: str) -> Unit:
        self.units.append(Unit(key, label, title, place))
        return self.units[-1]

    def _section(self, number: str, title: str, heads: dict[int, str]) -> Unit:
        place = " / ".join(heads[n] for n in sorted(heads))
        if not number:
            return self._add("-".join(filter(None, (self.schedule, _slug(title)[:50].strip("-")))), title, "", place)
        if self.schedule:
            return self._add(f"{self.schedule}-{_slug(number)}", f"{self._schedule_name}, provision {number}", title, place)
        return self._add(_slug(number), f"Section {number}", title, place)

    @cached_property
    def by_key(self) -> dict[str, Unit]:
        """Its provisions. Parts of a long act repeat the heading of a schedule, and what stands under it is one text."""
        out: dict[str, Unit] = {}
        for unit in self.units:
            out.setdefault(unit.key, unit)
        for key in [k for k in out if _BY_SCHEDULE.fullmatch(k)]:
            whole = Unit(key, out[key].label, out[key].title)
            for unit in self.units:
                if unit.key == key or unit.key.startswith(f"{key}-"):
                    if unit.key != key:
                        whole.lines.append(f"{OUR_NOTE}{unit.label}{f': {unit.title}' if unit.title else ''}")
                    whole.lines += unit.lines
            out[key] = whole
        return out

    @property
    def sections(self) -> list[Unit]:
        """What a reader can ask for: without headings that have no words of their own."""
        return [u for u in self.units if u.lines]

    # -- the notes at the end

    def _table(self, head: str) -> Iterator[list[list[str]]]:
        """The rows of the tables whose first rows hold this heading."""
        for table in self.tables:
            rows = _cells(table)
            at = next((n for n, row in enumerate(rows[:4]) if any(head in " ".join(cell).lower() for cell in row)), None)
            if at is not None:
                yield from rows[at:]

    @cached_property
    def laws(self) -> list[Law]:
        out: list[Law] = []
        columns: list[str] = []
        for row in (row for table in self.tables for row in _cells(table)):  # reprints put the head in a table of its own
            told = [" ".join(cell) for cell in row]
            if any("commencement" in t.lower() for t in told) and any("number" in t.lower() or "registration" in t.lower() for t in told):
                columns = [t.lower() for t in told]
                continue
            if any("provision affected" in t.lower() for t in told):
                columns = []
            if not columns or len(row) < len(columns):
                continue
            starts, rules, made = (next((n for n, c in enumerate(columns) if re.search(name, c)), None) for name in ("commencement", "application", "assent|registration|gazett"))
            number = next((f"{int(m[1])}, {m[2]}" for t in told[:2] if (m := re.fullmatch(r"(?:Act )?(?:No\.? )?(\d+),? (?:of )?(\d{4})", t))), "") or next((m[0] for t in told[:3] if (m := re.search(r"\bF\d{4}[A-Z]\d{5}\b", t))), "")
            if starts is None or not number:
                continue
            rule = told[rules] if rules is not None else ""
            out.append(Law(re.sub(r"\s*\([CF]\d{4}[A-Z]\d{5}\)", "", told[0]), number, (_days_in(told[made]) or [""])[0] if made is not None else "", tuple(row[starts]), "" if re.fullmatch(r"[\s—–-]*", rule) else rule))
        return out

    @cached_property
    def changes(self) -> list[tuple[str, str]]:
        """(provision, what changed it) of the table of amendments, a provision of a schedule with the schedule before it."""
        out: list[tuple[str, str]] = []
        schedule = ""
        for row in self._table("provision affected"):
            told = [re.sub(r"\.{2,}", " ", " ".join(cell)).strip() for cell in row]
            if len(told) != 2:
                continue
            place, how = told
            if m := re.match(r"(?:the )?sch(?:edule)?\.? ?([\dA-Z][\w.-]*)?", place, re.I):
                schedule = f"sch-{_slug(m[1])}" if m[1] else "sch-0"
            if place:
                out.append((f"{schedule} {place}".strip(), how))
            elif out and how:
                out[-1] = (out[-1][0], f"{out[-1][1]}; {how}")
        return out

    def history(self, key: str) -> str:
        """What the notes say of the changes to a provision: "ad No 155, 2000; am No 83, 2022"."""
        held = _BY_SCHEDULE.match(key)
        found: list[str] = []
        for place, how in self.changes:
            inside, _, rest = place.partition(" ") if place.startswith("sch") else ("", "", place)
            if held:
                own = key[held.end():].lstrip("-")
                if inside == held[0] and (not own or re.match(r"sch", rest, re.I) or _covers(rest, own)):
                    found.append(how)
            elif not inside and _covers(rest, key):
                found.append(how)
        return "; ".join(filter(None, found))

    def left_out(self, key: str) -> str:
        """An amendment that the office could not work into the text, because it does not fit the words."""
        return "the notes of the act say that an amendment of this provision could not be worked into the text (md not incorp): " + told if "not incorp" in (told := self.history(key)) else ""

    def table_a(self, number: str) -> list[str]:
        """The transitional provisions of an amending act that compilations until 2012 reprint at their end."""
        out: list[str] = []
        on = False
        num, _, year = number.partition(", ")
        for kind, words in self.after:
            if kind.startswith(("TableAHead", "TableA0")) or kind == "TableA":
                on = bool(re.search(rf"\(No\. ?{num}, {year}\)", words)) if num.isdigit() else False
            elif on and words:
                out.append(words)
        return out


def _joined(lines: Iterable[str]) -> list[str]:
    """The entries of a cell on commencement. One entry can be broken over several lines."""
    out: list[str] = []
    open_ = ""
    for line in lines:
        open_ = f"{open_} {line}".strip()
        if _days_in(open_) or re.search(r"assent|awaiting|\bsee\b|repealed|never", open_, re.I):
            out.append(open_)
            open_ = ""
    return out + [open_] * bool(open_)


def _order(number: str) -> tuple[tuple[int, str], ...]:
    """To compare numbers: 13 < 13G < 13GA < 14, and 8-1 < 8-10."""
    return tuple((int(n), letters) for n, letters in re.findall(r"(\d+)([a-z]*)", number.lower()))


def _covers(told: str, key: str) -> bool:
    """Whether "s 3-40", "Ss. 9-11", "Note to s 11" or "s 41-43, 50, 58" names a section."""
    if not re.match(r"[a-z]{0,3}\d", key):
        return False
    told = re.sub(r"\([^()]*\)", "", told.replace("–", "-").replace("\u2011", "-"))
    words = re.sub(r"^.*?\b(?:ss?|rr?|regs?|sections?|regulations?|rules?|cl?c?|clauses?|to)\b\.?\s*", "", told, flags=re.I) if re.search(r"[a-z]{1,}\.?\s", told, re.I) else told
    for part in re.split(r"\s*(?:,|\band\b|&)\s*", words.lower()):
        part = part.strip(" .")
        if part == key:
            return True
        ends = re.fullmatch(r"(\d+[a-z]*)(?:-| to )(\d+[a-z]*)", part)
        if ends and "-" not in key and "." not in key and _order(ends[1]) <= _order(key) <= _order(ends[2]):
            return True
    return False


def _open(body: bytes) -> list[Any] | None:
    """The pages of an ePub in their order, None when it is broken. It is read in memory, within limits, and never unpacked to disk."""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as book:
            named = {int(m[1]): entry for entry in book.infolist() if (m := re.fullmatch(r"OEBPS/document_(\d+)/document_\1\.html", entry.filename))}
            if sorted(named) != list(range(1, len(named) + 1)) or not named or sum(e.file_size for e in named.values()) > MAX_ALL:
                return None
            pages = []
            for n in sorted(named):
                with book.open(named[n]) as held:
                    text = held.read(MAX_FILE + 1)  # what the list in the file says of the size is not to be trusted
                if len(text) > MAX_FILE:
                    return None
                root = etree.fromstring(text, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
                pages.append(root.find("{*}body"))
            return None if any(p is None for p in pages) else pages
    except (zipfile.BadZipFile, etree.XMLSyntaxError, ValueError, RuntimeError, NotImplementedError, EOFError, OSError):
        return None


# ---------------- an act and its versions ----------------


@dataclass(frozen=True)
class Reason:
    """A law that made a version."""

    id: str
    name: str
    number: str  # as the notes at the end of an act write it: "83, 2022"
    told: str  # "sch 1 (item 45) of the Privacy ... Act 2022"


@dataclass(frozen=True)
class Version:
    start: str
    end: str  # the first day after it; "" for the last one
    also: str  # another start the register gives for a change made for the past
    number: str  # C2022C00361; "" when the register has no file
    status: str
    lacks: bool  # the register says that changes are missing from it
    name: str
    reasons: tuple[Reason, ...]


def _version(row: dict[str, Any]) -> Version:
    reasons = []
    for r in row.get("reasons") or []:
        by = r.get("affectedByTitle") or {}
        number = f"{by['number']}, {by['year']}" if by.get("number") and by.get("year") else str(by.get("titleId") or "")
        reasons.append(Reason(str(by.get("titleId") or ""), str(by.get("name") or ""), number, " ".join(re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", str(r.get("markdown") or "")).split())))
    return Version(_day8(row.get("start")), _day8(row.get("end")), _day8(row.get("retrospectiveStart")), str(row.get("registerId") or ""), str(row.get("status")), row.get("hasUnincorporatedAmendments") is not False, " ".join(str(row.get("name") or "").split()), tuple(reasons))


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force or unknown
    unit: Unit
    mark: str
    why: str = ""  # what is open
    since: str = ""
    version: Version | None = None

    @property
    def first(self) -> bool:
        """The act itself, not a later change of it, had not started."""
        return self.state == "not_yet_in_force" and "not in the act yet" not in self.mark

    @property
    def plain(self) -> str:
        return self.unit.plain if self.state == "in_force" else self.state

    def printed(self, since: str = "") -> str:
        """since: the start of an older version with the same words."""
        if self.state != "in_force":
            return heading(self.unit.headed if self.state != "not_yet_in_force" else f"{self.unit.key} — {self.unit.label}", [self.mark]) + ("\n[could not be read]" if self.state == "unknown" else "\n[no words on this date]")
        return "\n".join([heading(self.unit.headed, [f"text of the act since {since or self.since}"]), *self.unit.lines, *self.unit.notes])


class Book:
    """An act or instrument through its versions."""

    def __init__(self, number: str) -> None:
        self.number, self.id = number, f"au/{number}"
        self.versions: list[Version] = []
        for page in range(MAX_PAGES):
            rows = _rows(_json("versions", **{"$filter": f"titleId eq '{number}'", "$orderby": "start", "$top": PAGE, "$skip": page * PAGE}))
            self.versions += [_version(row) for row in rows]
            if len(rows) < PAGE:
                break
        else:
            die(f"{self.id} has more than {MAX_PAGES * PAGE} versions, too many to read", EXIT_UPSTREAM, tool=TOOL)
        if not self.versions:
            die(f"the Federal Register of Legislation has no {number}. Find the id with `fazan search --in au WORDS`; the law of the states and territories is not there", EXIT_NOT_FOUND, tool=TOOL)
        if any(not v.start for v in self.versions):
            die(f"the Federal Register of Legislation gives a version of {self.id} without a day; try again later", EXIT_UPSTREAM, tool=TOOL)
        self.versions.sort(key=lambda v: v.start)
        self.files: dict[str, File | None] = {}

    @cached_property
    def about(self) -> dict[str, Any]:
        """What the register says of the law as a whole."""
        return _json(f"titles('{self.number}')") or die(f"the Federal Register of Legislation stopped giving {self.id}", EXIT_UPSTREAM, tool=TOOL)

    @cached_property
    def today(self) -> Version:
        now = _law._today8()
        return next((v for v in reversed(self.versions) if v.start <= now), self.versions[0])

    @property
    def title(self) -> str:
        return self.today.name or self.id

    def page(self, version: Version | None = None) -> str:
        """The address for people."""
        return f"{SITE}{self.number}/{_iso(version.start) if version else 'latest'}/text"

    def at(self, day: str) -> Version | None:
        """The version of a day; None when the register has none or two for it."""
        fits = [v for v in self.versions if v.start <= day and (not v.end or day < v.end)]
        return fits[0] if len(fits) == 1 else None

    def file(self, version: Version) -> File | None:
        """Its text. None: the register has it only as a PDF or a Word file, or not at all."""
        if not version.number:
            return None
        if version.number not in self.files:
            where = f"documents/find(titleid='{self.number}',asat={_iso(version.start)},type='Primary',format='Epub',uniqueTypeNumber=0,volumeNumber=0,rectificationVersionNumber=0)"
            status, body, headers, address = _get(where)
            if status == 404:
                self.files[version.number] = None
                return None
            sent = re.search(r'filename="?([CF]\d{4}[A-Z]\d{5})', next((v for k, v in headers.items() if k.lower() == "content-disposition"), ""))
            pages = _open(body) if status == 200 and (not sent or sent[1] == version.number) else None
            if pages is None:
                die(f"the Federal Register of Legislation gave no usable file at {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
            self.files[version.number] = File(pages, address, body, headers.get(RETRIEVED_AT, now_iso()))
        return self.files[version.number]

    @cached_property
    def newest(self) -> tuple[Version, File] | None:
        """The last version until today with a text that can be read: its notes tell the whole history."""
        for v in reversed([v for v in self.versions if v.start <= self.today.start]):
            if v.number:
                file = self.file(v)
                return (v, file) if file and file.sections else None
        return None

    # -- when the first words started

    @cached_property
    def begins(self) -> list[tuple[str, str]]:
        """(provisions, day) from the notes at the end or from the table in section 2. "" for all or the rest; the day is "" when it is not told."""
        if self.newest is None:
            return []
        file = self.newest[1]
        first = next((law for law in file.laws if law.name.lower().startswith(self.versions[0].name.lower()) or law.number == f"{self.about.get('number')}, {self.about.get('year')}"), None)
        made = _day8(self.about.get("makingDate"))
        out: list[tuple[str, str]] = []
        for told in _joined(first.starts) if first else ():
            what, _, when = told.partition(":") if re.match(r"(?:ss?|rr?|regs?|sch|pt|div|ch|remainder|items?)\b", told, re.I) else ("", "", told)
            day = (_days_in(when) or [made if re.search(r"royal assent", when, re.I) else ""])[0]
            out.append(("" if re.match(r"remainder", what, re.I) else what.strip(), day))
        if out and any(day for _, day in out):
            return out
        section = next((u for u in file.units if u.key in ("2", "1.2", "1.02", "1-2") and re.search(r"commence", u.title, re.I)), None)
        if section is None:
            return []
        rows = [line.split(" | ") for line in section.lines if re.match(r"\d+\w*\. .+ \| ", line)]
        for row in rows:
            what = re.sub(r"^\d+\w*\.\s*", "", row[0])
            what = "" if re.search(r"whole of|not elsewhere covered", what, re.I) and len(rows) == 1 else re.split(r"\s+and anything", what)[0]
            out.append((re.sub(r"\bsections?\b", "s", re.sub(r"\bschedules?\b", "sch", what.replace(" to ", "-"), flags=re.I), flags=re.I), (_days_in(row[-1]) or _days_in(" ".join(row[1:])) or [""])[0]))
        if not rows and (words := section.plain):
            registered = _day8(self.about.get("asMadeRegisteredAt"))
            day = (_days_in(words) or [""])[0] if len(set(_days_in(words))) == 1 else ""
            told = re.search(r"\bday (after )?[^.]*?(royal assent|registered|registration)", words, re.I)
            if not day and told and (base := made if "assent" in told[2].lower() else registered):
                day = (date.fromisoformat(_iso(base)) + timedelta(days=bool(told[1] or re.search(r"\bafter\b", told[0], re.I)))).strftime("%Y%m%d")
            out = [("", day)]
        return out

    def started(self, key: str, day: str) -> tuple[str, str]:
        """(state, day or what is open) of the first words of a provision, which the register dates from the assent."""
        known = [when for _, when in self.begins]
        if known and all(known) and max(known) <= day:
            return "in_force", ""
        schedule = _BY_SCHEDULE.match(key)
        own = [when for what, when in self.begins if what and (bool(re.match(rf"sch\.? .*(?<![\w.]){re.escape(schedule[1])}(?![\w.])", what, re.I)) if schedule and schedule[1] != "0" else re.match(r"sch\b", what, re.I) if schedule else re.match(r"(?:ss?|rr?|regs?)\b", what, re.I) and _covers(what, key))]
        vague = any(re.match(r"(?:pt|div|ch|part|chapter|division)", what, re.I) for what, _ in self.begins)
        own = own or ([when for what, when in self.begins if not what] if not vague else [])
        if own and all(own):
            return ("in_force", "") if max(own) <= day else ("not_yet_in_force", min(d for d in own if d > day)) if min(own) > day else ("unknown", "parts of it started on different days")
        return "unknown", "the register does not tell when it started"

    # -- one provision on a day

    def _bare(self, unit: Unit, state: str, mark: str, why: str = "", version: Version | None = None) -> Wording:
        return Wording(state, Unit(unit.key, unit.label, unit.title), mark, why, "", version)

    def _open(self, unit: Unit, why: str, version: Version | None = None) -> Wording:
        return self._bare(unit, "unknown", "CHECK: the register leaves open what it said on this date", f"{unit.label}: {why}. Look at {self.page(version)}", version)

    def whole(self, day: str) -> Wording | Version:
        """The version of a day, or why no provision can have words then."""
        unit = Unit("act", "The whole act", "")
        if day < self.versions[0].start:
            return self._bare(unit, "not_yet_in_force", f"NOT YET IN FORCE on this date: the register has it from {self.versions[0].start}")
        version = self.at(day)
        if version is None:
            return self._open(unit, f"the register has no single version for {_iso(day)}")
        dates = sorted({version.start, version.also} - {""})
        if len(dates) > 1 and dates[0] <= day < dates[1]:
            return self._open(unit, f"the register gives two days for this version, {_iso(dates[0])} and {_iso(dates[1])}", version)
        if version.status not in _KEPT:
            if version.status not in _OVER:
                return self._open(unit, f"the register calls it {version.status!r}, which is not known here", version)
            return self._bare(unit, "not_in_force", f"NOT IN FORCE on this date: the whole act {_OVER[version.status]}, since {version.start}", "", version)
        if not version.number:
            made_by = "; ".join(r.told for r in version.reasons) or "changes it does not name"
            return self._open(unit, f"from {_iso(version.start)}{f' until {_iso(version.end)}' if version.end else ''} the act was changed by {made_by}, and the register has no text of that time", version)
        file = self.file(version)
        if file is None:
            return self._open(unit, f"the register has the version of {_iso(version.start)} only in a form that is not read here", version)
        if not file.sections or all(u.key == "preamble" for u in file.sections):
            return self._open(unit, f"the file of the version of {_iso(version.start)} does not mark where a section begins, as most acts as made before 1996", version)
        return version

    def on(self, key: str, day: str, some: Unit) -> Wording:
        """some: the provision as another version has it, for its name."""
        version = self.whole(day)
        if isinstance(version, Wording):
            return Wording(version.state, Unit(some.key, some.label, some.title), version.mark, version.why.replace("The whole act", some.label, 1), "", version.version)
        file = self.file(version)
        unit = file.by_key.get(key)
        if key in file.twice and not _BY_SCHEDULE.fullmatch(key):
            return self._open(some, f"the version of {_iso(version.start)} has this number more than once", version)
        if unit is None:
            if key in file.listed:
                return self._open(some, f"the version of {_iso(version.start)} lists it and its text could not be found", version)
            earlier = any(f and key in f.by_key for v in self.versions if v.start < version.start for f in [self.files.get(v.number)])
            return self._bare(some, "not_in_force", "NOT IN FORCE on this date: no longer in the act", "", version) if earlier else self._bare(some, "not_yet_in_force", "NOT YET IN FORCE on this date: not in the act yet", "", version)
        if not unit.lines:
            return self._open(unit, "the file prints no words here", version)
        state, told = self.started(key, day)
        if state == "not_yet_in_force":
            return self._bare(unit, state, f"NOT YET IN FORCE on this date: in the act since {self.versions[0].start}, and in force from {told}", "", version)
        if state == "unknown" and int(day) < int(self.versions[0].start) + 20000:  # two years: an act that waits for a proclamation starts within one, or never
            return self._open(unit, f"the register has the act from {_iso(self.versions[0].start)}, which is the day it was made or registered, and {told}. Read its section on commencement", version)
        return Wording("in_force", unit, "", "", version.start, version)

    def late(self, day: str) -> str:
        """What is open about the start of the first words, long after it."""
        known = [when for _, when in self.begins]
        return "" if known and all(known) or self.versions[-1].start < "1901" else "the register does not tell a day for the start of every provision: some can still wait for it. Read the section on commencement"

    def find(self, said: str, days: Iterable[str]) -> tuple[str, Unit]:
        """(key, the provision in the newest text that has it); ends the run when no text of these days has it."""
        key = _key(said)
        read: list[File] = [self.newest[1]] if self.newest else []
        for day in sorted(days, reverse=True):
            if (v := self.at(day)) and v.status in _KEPT and (file := self.file(v)) and file not in read:
                read.append(file)
        for file in read:
            if key in file.by_key:
                return key, file.by_key[key]
        inside = {k: file.by_key[k] for file in reversed(read) for k in file.by_key if (held := _BY_SCHEDULE.match(k)) and k[held.end() + 1 :] == key}
        if len(inside) == 1:  # the Criminal Code is the schedule of an act: people write section 135.1
            return next(iter(inside.items()))
        if inside:
            die(f"{self.id} has {key} in several schedules: write {' or '.join(repr(u.label) for u in inside.values())}", EXIT_USAGE, tool=TOOL)
        named = [u for file in read for u in file.units if key in file.listed]
        blank = Unit(key, _label(key), "")
        if named or not any(f.sections for f in read):
            return key, blank
        shown = ", ".join(_iso(day) for day in sorted(days))
        die(f"{self.id} has no {_label(key)} in the versions read for {shown}: look at {self.page()}", EXIT_NOT_FOUND, tool=TOOL)


def _label(key: str) -> str:
    if held := _BY_SCHEDULE.match(key):
        inside = key[held.end() + 1 :]
        return "Schedule" + (f" {held[1].upper()}" if held[1] != "0" else "") + (f", provision {inside.upper()}" if inside else "")
    return f"Section {key.upper()}" if re.match(r"[a-z]{0,3}\d", key) else key


def _key(said: str) -> str:
    """The key of a provision as people write it: "s 13G(3)" is 13g, "Schedule 2, section 18" is sch-2-18."""
    said = " ".join(said.replace("\u2011", "-").replace("–", "-").split())
    word = r"(?:sections?|ss?|regulations?|regs?|r|rules?|clauses?|cl|items?|paragraphs?|para|provision)\b\.?\s*"
    number = r"[A-Za-z]{0,3}\d[\w.-]*"
    if found := re.fullmatch(rf"(?:schedule|sch)\b\.?(?:\s*(\d[\w.]*))?(?:,?\s*({word})({number})(?:\s*\(.*\))?)?", said, re.I):
        item = "item" if (found[2] or "").lower().startswith("item") else ""
        return "-".join(filter(None, ("sch", (found[1] or "0").strip(".").lower(), item, (found[3] or "").strip(".-").lower())))
    if found := re.fullmatch(rf"(?:{word})?({number})(?:\s*\(.*\))?", said, re.I):
        return found[1].strip(".-").lower()
    if re.fullmatch(r"preamble|dictionary", said, re.I):
        return said.lower()
    die(f'{said!r} is not a provision: write 13G, 8-1, 135.1, "Schedule 1" or "Schedule 2 section 18"', EXIT_USAGE, tool=TOOL)


# ---------------- the rules ----------------


def _cites(how: str) -> set[str]:
    """The laws in a history: "am Nos. 11 and 116, 1990; No 83, 2022" gives "11, 1990", "116, 1990", "83, 2022"."""
    out = set(re.findall(r"\bF\d{4}[A-Z]\d{5}\b", how))
    for part in re.split(r";", how):
        for numbers, year in re.findall(r"(?<!\d)(\d+(?:(?:, | and )\d+)*), ?(\d{4})\b", part):
            out |= {f"{n}, {year}" for n in re.findall(r"\d+", numbers)}
    return out


def _names(words: str, key: str) -> bool:
    """Whether a rule speaks of a provision: "Section 13G", "subsections 6(1) and 13G(2)"."""
    held = _BY_SCHEDULE.match(key)
    number = key[held.end() + 1 :] if held else key
    if not number:
        return bool(re.search(r"\bschedule" + (rf" {re.escape(held[1])}" if held[1] != "0" else "") + r"\b", words, re.I))
    return bool(re.search(rf"\b(?:{_PLACES}|principles?)\s(?:[^.;:]{{0,120}}?[\s(])?{re.escape(number)}(?![\w-]|\.\d)", words, re.I))


def _passage(unit: Unit, key: str) -> str:
    """A rule as it is printed. An item can hold a paragraph for each provision that an act changed: only those that can be about this one are shown."""
    parts: list[list[str]] = []
    for line in unit.lines:
        if not parts or re.match(r"\(\d+[A-Z]*\) ", line):
            parts.append([])
        parts[-1].append(line)
    kept = [p for p in parts if _names("\n".join(p), key) or _FRAME.search("\n".join(p)) or not _NAMES_ANY.search("\n".join(p))] if _names(unit.plain, key) else parts
    left = [f"{OUR_NOTE}{len(parts) - len(kept)} more paragraphs of it, about other provisions, are left out"] if len(kept) < len(parts) else []
    return "\n".join([heading(unit.headed, []), *(line for p in kept for line in p), *left])


def _pointed(file: File, told: str) -> list[Unit]:
    """The provisions that "Sch 1 (items 3, 45-47) and s 5" names in an amending act."""
    out: list[Unit] = []
    for kind, numbers, inner in re.findall(r"\b(ss?|sch(?:edules?)?|sections?)\b\.? ?(\d[\w-]*(?:(?:, | and )\d[\w-]*(?!, \d{4}))*)(?:\s?\(([^()]*)\))?", told, re.I):
        for number in re.findall(r"\d[\w-]*", numbers):
            if kind.lower().startswith("sch"):
                key = f"sch-{number.lower()}"
                items = re.sub(r"^.*?\bitems?\b\s*", "", inner, flags=re.I) if re.search(r"\bitem", inner, re.I) else ""
                out += [u for u in file.sections if u.key.startswith(f"{key}-item-") and (not items or _covers(items, u.key.removeprefix(f"{key}-item-"))) or not items and (u.key == key or u.key.startswith(f"{key}-"))]
            else:
                out += [u for u in file.sections if not u.key.startswith("sch") and _covers(number, u.key)]
    return list({id(u): u for u in out}.values())


def _choose(units: list[Unit], key: str) -> tuple[list[Unit], list[Unit]]:
    """(those that speak of the provision or of no other one, the rest)."""
    fit = [u for u in units if _names(u.plain, key) or not _NAMES_ANY.search(u.plain)]
    fit.sort(key=lambda u: not _names(u.plain, key))
    return fit[:MAX_RULES], [u for u in units if u not in fit[:MAX_RULES]]


def _maker_rules(maker: Reason, law: Law | None, book: Book, files: list[File], key: str) -> tuple[list[str] | None, dict[str, bool]]:
    """(the rules of an amending act, None when they could not be read; what is open)."""
    if law and not law.rules:
        return [], {}
    printed = next((lines for f in files if (lines := f.table_a(maker.number))), [])
    if printed:
        return ["\n".join([heading("table-a — as the compilation of that time reprints it", []), *printed])], {}
    where = f"au/{maker.id} ({maker.name})"
    try:
        other = Book(maker.id)
        newest = other.newest
    except SystemExit:
        newest = None
    if newest is None:
        named = f", {law.rules}," if law else ""
        return None, {f"the application and transitional provisions{named} of {where}, which changed this provision, could not be read: look at {SITE}{maker.id}/latest/text": True}
    file = newest[1]
    units = _pointed(file, law.rules) if law else []
    if law and re.search(r"\b(?:sch|ss?|item)", law.rules, re.I) and not units:
        return None, {f"the register names {law.rules} of {where} as application or transitional provisions, and they were not found in its text: look at {SITE}{maker.id}/latest/text": True}
    if not units:
        units = [u for u in file.sections if _AIMED.search(f"{u.title} {u.place}")]
    fit, rest = _choose(units, key)
    gaps: dict[str, bool] = {}
    if rest and (not fit or len(fit) == MAX_RULES):
        gaps[f"{where} has more application and transitional provisions, not printed here: {'; '.join(u.label for u in rest[:10])}{f' and {len(rest) - 10} more' if len(rest) > 10 else ''}. See whether one is about your case"] = False
    elif not units:
        gaps[f"no application or transitional provision was found in {where}, which changed this law: look at {SITE}{maker.id}/latest/text"] = False
    return [_passage(u, key) for u in fit], gaps


def _own_rules(file: File, key: str, makers: list[Reason], young: File | None) -> tuple[list[str], dict[str, bool]]:
    """The rules that the act itself holds: some acts collect those of every amendment in schedules at their end.

    young: the oldest text read of an act that was new at the time of the case, which had only the rules on its own start."""
    fit: list[Unit] = []
    beside: list[Unit] = []
    for u in file.sections:
        if u.key == key or u.key.startswith(f"{key}-") or all(line.startswith("Note:") for line in u.lines):
            continue
        held = _BY_SCHEDULE.match(u.key)
        above = f"{file.by_key[held[0]].title if held and held[0] in file.by_key else ''} {u.place} {u.title}"
        made = any(m.name and m.name.replace("\u2011", "-").lower() in above.lower() for m in makers)
        if _names(u.plain, key) and (made or _OWN.search(above)):
            fit.append(u)
        elif made:
            beside.append(u)
        elif young and u.key in young.by_key and (_OWN.search(u.title) or u.key in ("2", "1.2", "1.02", "1-2") and re.search(r"commence", u.title, re.I)):
            fit.append(u)
    gaps = {}
    if beside and not any(u.key.startswith("sch") for u in fit):
        gaps[f"the act keeps rules on the changes made by {', '.join(dict.fromkeys(m.name for m in makers))} in its schedules, and none of them names this provision: {'; '.join(f'{u.label} ({u.title})' for u in beside[:12])}{f' and {len(beside) - 12} more' if len(beside) > 12 else ''}. See whether one is about your case"] = False
    return [_passage(u, key) for u in fit[:MAX_RULES]], gaps


# ---------------- commands ----------------


def cmd_search(a: argparse.Namespace) -> None:
    words = re.findall(r"[\w-]+", a.query)
    if not words:
        die("write one or more words of the title", EXIT_USAGE, tool=TOOL)
    named = ",".join(f'text("{w}",name,contains)' for w in words)
    found: list[dict[str, Any]] = []
    for only in ("pointintime(Latest),type(Principal)", "pointintime(Latest)"):  # the acts themselves; then those that amend
        criteria = quote(f"and({named},{only})", safe="(),")
        found = _rows(_json(f"titles/search(criteria='{criteria}')", **{"$top": 100}))
        found = [r for r in found if recognise(f"au/{r.get('id')}") and r.get("collection") != "ContinuedLaw"]  # that one is law of a territory
        if found:
            break
    if not found:
        die(f"No Australian federal law has {a.query!r} in its title. State and territory law is not searched", EXIT_NOT_FOUND, tool=TOOL)
    found.sort(key=lambda r: (r.get("status") not in _KEPT, r.get("collection") != "Act", len(str(r.get("name"))), str(r.get("name"))))
    for r in found[: a.limit]:
        over = "" if r.get("status") in _KEPT else f" (not in force: {str(r.get('status')).lower()})"
        emit({"id": f"au/{r['id']}", "title": " ".join(str(r.get("name")).split()) + over, "citation_url": f"{SITE}{r['id']}/latest/text"})


def _downloaded(stamp: str) -> str:
    return f"downloaded on {_iso(local_day(stamp))}"


def cmd_text(a: argparse.Namespace) -> None:
    number = _named(a)
    dated = re.search(r"/(\d{4}-\d\d-\d\d)(?:/|$)", a.id)  # the day in an address counts
    today = _law._today8()
    day = _law._check_date8(a.as_of or (dated[1] if dated else None), "--as-of") or today
    if day > today:
        die(f"{_iso(day)} is still to come: a later act can change what the register expects", EXIT_USAGE, tool=TOOL)
    book = Book(number)
    if a.article:
        key, some = book.find(a.article, [day])
        found = [book.on(key, day, some)]
    else:
        version = book.whole(day)
        if isinstance(version, Wording):
            found = [version]
        else:
            file = book.file(version)
            seen: dict[str, int] = {}
            found = []
            for unit in file.sections:
                seen[unit.key] = seen.get(unit.key, 0) + 1
                if _BY_SCHEDULE.fullmatch(unit.key) or unit.key in file.twice:  # each part by itself, not the schedule as a whole
                    own = Unit(unit.key if unit.key not in file.twice else f"{unit.key}-no-{seen[unit.key]}", unit.label, unit.title, "", unit.lines)
                    state, told = book.started(unit.key, day)
                    found.append(Wording("in_force", own, "", "", version.start, version) if state == "in_force" else book._open(own, told, version) if state == "unknown" else book._bare(own, state, f"NOT YET IN FORCE on this date: in force from {told}", "", version))
                else:
                    found.append(book.on(unit.key, day, unit))
    if len(found) == 1 and found[0].state == "unknown":
        die(f"{book.id}, {_iso(day)}: {found[0].why}", EXIT_UPSTREAM, tool=TOOL)
    version = found[0].version
    file = book.files.get(version.number) if version else None
    one = found[0] if len(found) == 1 else None
    state = one.state if one else "in_force" if any(w.state == "in_force" for w in found) else found[0].state
    missing: list[str] = []
    if version and version.lacks:
        missing.append("the register says that this version lacks changes that are in force, and does not say which")
    if version is book.today and book.about.get("hasCommencedUnincorporatedAmendments") is not False:
        missing.append("the register says that changes in force are not worked into its newest text yet")
    if file and one and a.article and (told := file.left_out(key)):
        missing.append(told)
    gaps = [w.why for w in found if w.why] + ([told] if (told := book.late(day)) and state == "in_force" else [])
    for told in (*(f"NOT IN THIS TEXT: {m}" for m in missing), *gaps[:5], *([f"{len(gaps) - 5} more provisions are marked CHECK"] if len(gaps) > 5 else []), *([] if state == "in_force" else [state.replace("_", " ").upper()]), LIMITS):
        info(f"WARNING: {book.id}: {told}", tool=TOOL)
    unit = one.unit if one and a.article else None
    page = book.page(version)
    retrieved = file.retrieved if file else now_iso()
    name = version.name if version else book.title
    head = [
        f"# {name}{f', {unit.label}' if unit else ''}", "", f"- **Act:** `{book.id}`", f"- **Citation URL:** {page}", f"- **Text of:** {_iso(day)}",
        *([f"- **Version:** {version.number}, from {_iso(version.start)}"] if version and version.number else []),
        f"- **Source:** {_law.CREDITS['au']} {_downloaded(retrieved).capitalize()}.", *(f"- **WARNING, not in this text:** {m}" for m in missing), *(f"- **WARNING:** {g}" for g in (LIMITS, *gaps[:20])),
    ]
    write_artifact(
        a.out,
        safe_filename(f"{book.id}{f'_{unit.key}' if unit else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(w.printed() for w in found)]) + "\n",
        kind="law",
        source_url=file.url if file else f"{API}versions?$filter=titleId eq '{number}'",
        retrieved_at=retrieved,
        source_bytes=file.body if file else None,
        citation_url=page,
        version_or_as_of=day,
        extra={"id": book.id, "jurisdiction": "au", "official": True, "article": unit.label if unit else None, "act_status": state, "gaps": [LIMITS, *gaps], "unmerged_changes": missing},
    )


def _years_before(day: str, years: int) -> str:
    return f"{int(day[:4]) - years}{day[4:]}".replace("0229", "0228")


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    number = _named(a)
    if not a.article:
        die(f"which section? For example `fazan compare au/{number} 1` or `fazan compare au/{number} \"Schedule 1\"`", EXIT_USAGE, tool=TOOL)
    book = Book(number)
    today = days["today"]
    names = {day: [n for n, d in days.items() if d == day] for day in sorted(set(days.values()))}
    key, some = book.find(a.article, names)
    found = {day: book.on(key, day, some) for day in names}
    gaps: dict[str, bool] = {LIMITS: False}
    for day, w in found.items():
        if w.why:
            gaps[w.why] = True
        if day > today:
            gaps[f"{_iso(day)} is still to come: the words shown for it are what the register expects now, and a later act can change them"] = True
        if w.state == "in_force" and (told := book.file(w.version).left_out(key)):
            gaps[told] = False
        if w.state == "in_force" and w.version.lacks:
            gaps[f"the register says that its version of {_iso(w.version.start)} lacks changes that were in force: look at {book.page(w.version)}"] = True
    if book.about.get("hasCommencedUnincorporatedAmendments") is not False:
        gaps["the register says that changes in force are not worked into its newest text yet"] = True
    if any(w.state == "in_force" for w in found.values()) and (told := book.late(min(names))):
        gaps[told] = False

    body: list[str] = []
    runs: list[tuple[list[str], Wording]] = []  # days in a row with the same words
    for day, w in found.items():
        if runs and (runs[-1][1].state, runs[-1][1].plain, runs[-1][1].mark) == (w.state, w.plain, w.mark):
            runs[-1][0].append(day)
        else:
            runs.append(([day], w))
    for same, w in runs:
        body += [*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", w.printed(), ""]

    first, last = min(days.values()), min(max(days.values()), today)
    since = _years_before(first, 3)
    near = [(v, r) for v in book.versions if since < v.start <= last for r in v.reasons if r.id]
    files = [f for f in book.files.values() if f]
    laws: dict[str, Law] = {}
    for f in reversed(files):
        for law in f.laws:
            if law.number not in laws or law.rules:
                laws[law.number] = law
    cited = _cites("; ".join(f.history(key) for f in files))
    makers: dict[str, Reason] = {}
    within: set[str] = set()  # those between the first day and the last
    for v, r in near:
        ends = v.status not in _KEPT
        if r.id != number and (r.number in cited or r.id in cited or ends):
            makers.setdefault(r.id, r)
            within |= {r.id} if v.start > first else set()
    differs = len({(w.state, w.plain) for w in found.values()}) > 1
    changed = len({(w.state, w.plain) for w in found.values() if not w.first}) > 1  # not only from the act itself, on its first day
    if changed and not within and all(w.state != "unknown" for w in found.values()):
        others = list(dict.fromkeys(r.told for v, r in near if v.start > first))
        gaps[f"the words changed and the notes of the act do not name the law that did it. Laws that changed the act between the dates: {'; '.join(others[:8]) or 'none named'}{f' and {len(others) - 8} more' if len(others) > 8 else ''}"] = False
    order = sorted(makers.values(), key=lambda r: r.id not in within)
    rules: dict[str, list[str] | None] = {}
    newest = book.newest[1] if book.newest else None
    if newest:
        young = next((f for v in book.versions if (f := book.files.get(v.number))), None) if book.versions[0].start > since else None
        own, more = _own_rules(newest, key, order, young)
        gaps |= more
        if own:
            rules[number] = own
    for n, maker in enumerate(order):
        if n == MAX_MAKERS:
            gaps[f"these laws changed the provision too, and their transitional provisions were not read: {'; '.join(r.told for r in order[n:])}"] = True
            break
        rules[maker.id], more = _maker_rules(maker, laws.get(maker.number) or laws.get(maker.id), book, files, key)
        gaps |= more
    texts = [p.partition("\n")[2] for passages in rules.values() for p in passages or []]
    titles = {number: "the act itself", **{r.id: r.name for r in order}}
    printed = [line for maker, passages in rules.items() if passages for line in (f"## au/{maker}: {titles[maker]}", "", *("\n".join([p, ""]) for p in passages))]

    notes = []
    if order:
        notes.append("general rules on repealed and amended provisions: Acts Interpretation Act 1901, au/C1901A00002, section 7")
    coming = [v for v in book.versions if v.start > today]
    notes += [f"a change of the act is to come on {_iso(v.start)}: {'; '.join(r.told for r in v.reasons)}" for v in coming[:4]]
    shown = next((w.version for w in reversed(found.values()) if w.version and w.version.number), None)
    held = book.files.get(shown.number) if shown else None
    if held:
        notes.append(f"the text of {_iso(shown.start)} was {_downloaded(held.retrieved)}")
    if len({v.name for w in found.values() if (v := w.version)}) > 1:
        notes.append(f"the act was called {found[min(names)].version.name if found[min(names)].version else ''} on {_iso(min(names))}")
    return applicable.Comparison(
        act=book.id,
        article=some.label,
        title=f"{book.title}, {some.label}",
        body=[*body, RULES, "", *printed],
        act_status={name: found[day].state for name, day in days.items()},
        differs=differs or applicable.starts_later(texts, first, ""),
        changing_acts=[{"id": f"au/{maker}", "rules": None if passages is None else len(passages)} for maker, passages in rules.items()],
        gaps=gaps,
        source_url=held.url if held else f"{API}versions?$filter=titleId eq '{number}'",
        citation_url=book.page(shown),
        notes=notes,
        recent=[f"au/{r.id}" for r in order] + ([book.id] if rules.get(number) else []),
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("au", help="Australian federal acts and instruments from the Federal Register of Legislation, compared by date. No state or territory law, no court rulings").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a federal act or instrument by the words of its title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A section, a schedule or a whole act, as it stood on a day")
    p.add_argument("id", help="au/C2009A00028, or an address on legislation.gov.au")
    p.add_argument("--article", help='13G, 8-1, 135.1, "Schedule 1" or "Schedule 2 section 18"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the application and transitional provisions", comparison)
    p.add_argument("id")
    p.add_argument("--article")
