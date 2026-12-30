"""Laws of Queensland and Tasmania, whose sites run on one platform, for `au_states`.

It lists every version of a law with the days it held, and gives each as XML with the history of every section. Queensland marks sections
that have not started; Tasmania prints them like the others, so there the proclamations are read. Queensland has its older versions only as
converted PDFs, without sections: for those days the comparison stays incomplete.
"""
from __future__ import annotations

from functools import cached_property
import json
import re
from typing import Any, Iterable

from lxml import etree

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, RETRIEVED_AT, die, now_iso
from fazan.au import _SCHEDULE, _day8, _iso, _label, _schedule_key, _slug, _years_before
from fazan.au_states import NEVER, NO_IMAGE, SETTLED, TOOL, Site, Unit, Version, _clean, fetch
from fazan.au_states import Book as StateBook
from fazan.au_states import File as StateFile

MAX_PROCLAMATIONS = 4
_QLD_HOLDERS = {"chapter", "part", "division", "subdivision", "schedules", "schedule", "codechapter", "codechapterdivision", "codechaptersubdivision", "clausegroup", "body", "wrapper"}
_TAS_HOLDERS = {"PART", "DIVISION", "SUBDIVISION", "CHAPTER", "C.CHAPTER", "SCHEDULE", "S.PART", "S.DIVISION", "APPENDIX", "FORM", "BODY", "TAIL"}
_GONE = {"repealed", "expired", "omitted", "YESOMIT", "YESSPENT"}  # spent: amendments of other laws, already carried out
SITES = {
    "au-qld": Site("www.legislation.qld.gov.au", "OQPC-TocDataSource", "OQPC-FragTocRelationIdxDatasource", True, True),
    "au-tas": Site("www.legislation.tas.gov.au", "EnAct-TocDataSource", "EnAct-FragTocRelationIdxDatasource", False, False),
}


# ---------------- asking a site ----------------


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


class File(StateFile):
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


def _loose(file: File) -> list[str]:
    """A proclamation has no sections: all its words."""
    root = etree.fromstring(file.body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
    return [t for e in root.iter("OPENINGWORDS", "TEXT") if e.tag == "OPENINGWORDS" or not any(a.tag == "OPENINGWORDS" for a in e.iterancestors()) if (t := _flat(e))]


# ---------------- a law through its versions ----------------


class Book(StateBook):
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

    def file(self, version: Version) -> File | str:
        """Its text, or why it cannot be read."""
        if version.start not in self.files:
            read = _parsed(self.code, self.number, f"view/xml/inforce/{_iso(version.start)}/{self.number}")
            if isinstance(read, File) and (read.start != version.start or not read.units):
                read = "the site gives a text of other days for it"
            self.files[version.start] = "the site lists that version and has no text of it" if read is None else read
        return self.files[version.start]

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

    def as_made(self, maker: str) -> tuple[File | None | str, str]:
        """(an act that changed the law, as it was made; the address for people)."""
        return _parsed(self.code, maker, f"view/xml/asmade/{maker}"), f"https://{self.site.host}/view/html/asmade/{maker}"


# ---------------- search ----------------


def search(code: str, asked: list[str], limit: int) -> list[dict[str, str]]:
    """Laws by the words of their titles, those in force first; the repealed ones only when there is no other."""
    most = max(limit, 40)
    found = [r for r in _titles(code, asked, most) if re.match(r"(?:act|sl|sr)-", _plain(r.get("id")), re.I)]
    over = {}
    if not found:
        over = {_plain(r.get("id")).lower(): r for r in _titles(code, asked, most, repealed=True)}
        found = list(over.values())
    found.sort(key=lambda r: (not _plain(r.get("id")).lower().startswith("act-"), _plain(r.get("title")).startswith("Proclamation"), len(_plain(r.get("title"))), _plain(r.get("title"))))
    out = []
    for r in found[:limit]:
        number, title = _plain(r.get("id")).lower(), re.sub(r"\s*\(Repealed\)$", "", _plain(r.get("title")))
        out.append({"id": f"{code}/{number}", "title": title + (" (not in force: repealed)" if number in over else ""), "citation_url": f"https://{SITES[code].host}/view/html/{'repealed' if number in over else 'inforce'}/current/{number}"})
    return out
