"""The Northern Territory: each version of an act or of subordinate legislation as a Word file with its first and last day, from about 1997.

The endnotes of a file name, for each provision, the acts that changed it, and say when the parts of every act commenced. The site
leaves out changes that have not commenced. Whether a provision of the act itself had is read from the endnotes, and where they leave
it open, so does the program. An act that made a change is read as it was passed. Of a repealed law only the last text is read.
"""
from __future__ import annotations

from datetime import datetime
from functools import cached_property
import re
from typing import Any

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, die, now_iso
from fazan.au import _BY_SCHEDULE, _iso, _label, _slug, _years_before
from fazan.au_states import NEVER, SETTLED, TOOL, Rules, Site, Unit, Version, Wording, fetch
from fazan.au_states import Book as StateBook
from fazan.au_states import File as StateFile
from fazan.au_states_files import Paged, Piece, _order, covers, words
from fazan.msdoc import Paragraph, paragraphs

HOST = "legislation.nt.gov.au"
SITE = f"https://{HOST}"
LISTS = (f"{SITE}/en/LegislationPortal/Acts/By-Title", f"{SITE}/en/LegislationPortal/Subordinate-Legislation/By-Title")
_ROMAN = {"I": "1", "II": "2", "III": "3", "IV": "4", "V": "5", "VI": "6", "VII": "7", "VIII": "8", "IX": "9", "X": "10"}
_NAMED = re.compile(r"\((?P<kind>Act|SL) No\.? ?(?P<number>\d+)(?:,| of) (?P<year>\d{4})\)")
_BY = re.compile(r"(?:(?P<kind>Act|SL) )?\bNo\.? ?(?P<number>\d+), (?P<year>\d{4})(?P<rest>[^;]*)")
_HOW = re.compile(r"(?:^|\s)(?P<how>amd|corr|exp|ins|om|reloc|renum|rep|sub)\s+(?=(?:(?:Act|SL) )?No\b)")
_RANKS = {"chapter heading": 1, "part heading": 2, "division heading": 3, "subdivision heading": 4}


def _brackets(text: str) -> str:
    """Without what stands in brackets: the Gazette, and the rule that fixed the day. The number of a subsection stays: "s 7(2)"."""
    text = re.sub(r"(?<=[\dA-Z\]])\((\w{1,5})\)", r"[\1]", text)
    while (less := re.sub(r"\([^()]*\)", " ", text)) != text:
        text = less
    return re.sub(r"\[(\w{1,5})\]", r"(\1)", text)


def pieces(cell: str) -> list[Piece]:
    """When an act commenced: "s 10: 1 July 2007 (Gaz G26, p 3); rem: 17 May 2007". A day stays open where the words hold an exception."""
    unsure = bool(re.search(r"\b(?:except|other than|excluding)\b", cell, re.I))
    out: list[Piece] = []
    for part in _brackets(cell).split(";"):
        if not part.strip():
            continue
        listed, _, when = part.rpartition(":")
        days = _law.dates_in(when)
        day = NEVER if re.match(r"\s*(?:nc\b|not commenced)", when, re.I) else days[0] if len(days) == 1 and not unsure else ""
        # The other states write these short words with a capital letter.
        listed = re.sub(r"\b(?:pts?|chs?|divs?|schs?)\b", lambda m: m[0].capitalize(), re.sub(r"\bsdi?vs?\b", "Subdiv", listed.strip()))
        out.append((None if not listed or re.match(r"(?:rem|remainder|balance|rest)\b", listed, re.I) else listed, day))
    return out


def _in_part(listed: str, unit: Unit) -> str:
    """Puts the provision itself in place of the Part it stands in, and leaves out other Parts."""
    part = next((m[1] for h in unit.place.split(" / ") if (m := re.match(r"Part ([\dA-Z.]+)\b", h))), "")
    if not part or unit.key.startswith("sch"):
        return listed

    def said(m: re.Match[str]) -> str:
        numbers = re.findall(r"[\dA-Z.]+|–|-|\bto\b", m[1])
        inside = part in numbers or any(sign in ("–", "-", "to") and _order(a) < _order(part) < _order(b) for a, sign, b in zip(numbers, numbers[1:], numbers[2:]))
        return f"s {unit.key.upper()}" if inside else ""

    number = r"(?:\d[\dA-Z.]*|[IVX]+[A-Z]*)(?![a-z])"
    some = rf"{number}(?:\s*(?:, and|,|and|–|-|to)\s*{number})*"
    # "Pt 5, Div 2" of another Part says nothing here; of this one it leaves the provision open.
    listed = re.sub(rf"\bPts?\s+({number})(?:\s*,?\s*(?:and\s+)?(?:Div|Subdiv)s?\s+{some})+", lambda m: m[0] if m[1] == part else "", listed)
    return re.sub(rf"\bPts?\s+({some})(?![\dA-Z.]|\s*,?\s*(?:Div|Subdiv)|\s*(?:,|and|–|-|to)\s*\d)", said, listed)


def began(parts: list[Piece], unit: Unit) -> str:
    """The day on which a provision commenced, NEVER, or "" when the endnotes leave it open."""
    held: list[tuple[str, str]] = []
    inside = unit.key[found.end() + 1 :] if (found := _BY_SCHEDULE.match(unit.key)) else ""
    for listed, day in parts:
        if listed is not None:
            listed = _in_part(listed, unit)
            how = covers(listed, unit.key) if listed.strip(" ,and") else "no"
            # "ss 406 – 431" can be those of the code in the schedule.
            held.append(("open" if how == "no" and inside and covers(listed, inside) != "no" else how, day))
    rest = [day for listed, day in parts if listed is None]
    if any(how in ("part", "open") for how, _ in held):
        return ""
    days = {day for how, day in held if how == "yes"} or set(rest)
    return days.pop() if len(days) == 1 else ""


def _maker(m: re.Match[str], own: str = "") -> str:
    """The endnotes of regulations write "No. 26, 2003" for regulations and "Act No. 36, 2023" for an act."""
    return f"sl-{m['year']}-{int(m['number'])}" if m["kind"] == "SL" or not m["kind"] and own.startswith("sl-") else f"no-{int(m['number'])}-of-{m['year']}"


class File(Paged):
    """The text of one version with its endnotes, or an act as it was passed."""

    def __init__(self, url: str, body: bytes, retrieved: str, passed: bool = False) -> None:
        super().__init__("au-nt", url, body, retrieved)
        self.laws: dict[str, tuple[str, str, str]] = {}  # no-45-of-1999 -> (title, day of assent, when it commenced); the first is the law itself
        self.fresh: dict[str, set[str]] = {}  # provision -> the acts that wrote it anew
        self.elsewhere: list[str] = []  # rules on older cases that stand in other acts
        self.day = ""  # "As in force at 1 August 2025"
        self.passed = passed
        held = paragraphs(body)
        # An act as it was passed has its numbers only in the table of provisions: Word counts them.
        heads = [p for p in held if p.style == "Section Heading"]
        listed = [m[1] for p in held if p.style == "TOC 5" and (m := re.match(r"(\d+[A-Z]*)\s", p.text))]
        self.counted = iter(listed if len(listed) == len(heads) else [""] * len(heads))
        notes: list[Paragraph] = []
        state = "cover"
        for p in held:
            if state == "notes" or p.style == "EndNotes":
                state = "notes"
                notes.append(p)
            elif p.style.startswith("TOC"):
                continue
            elif state == "cover" and p.style != "LongTitle" and self._rank(p) is None and not self._heads(p):
                if (found := re.match(r"As in force at (.+)", p.text)) and len(days := _law.dates_in(found[1])) == 1:
                    self.day = days[0]
            else:
                state = "text"
                self._read(p)
        self._endnotes(notes)

    @staticmethod
    def _rank(p: Paragraph) -> int | None:
        return _RANKS.get(p.style.partition(",")[0].lower())

    def _heads(self, p: Paragraph) -> bool:
        return p.style in ("Section Heading", "Schedule Heading") or p.style == "New Section Heading" and not self.passed

    def _read(self, p: Paragraph) -> None:
        text = words(p.text)
        if p.style == "LongTitle":
            (self.units[0] if self.units else self._add("preamble", "Preamble", "")).lines.append(text)
        elif rank := self._rank(p):
            self.head(rank, text)
        elif p.style == "Schedule Heading":
            self._schedule(text)
        elif self._heads(p):
            found = re.fullmatch(r"(\d+[A-Z]{0,4}(?:\.\d+)?)\.?\s+(.*)", text)
            number = found[1] if found else next(self.counted, "") if p.style == "Section Heading" else ""
            unit = self.section(number, found[2] if found else text)
            if re.search(r"\b(?:amended|inserted|replaced|repealed|omitted)\b", unit.title) and self.passed:
                unit.kind = "amend"
        else:
            if self.passed and self.unit and p.style.startswith(("New ", "Amending ")):
                self.unit.kind = "amend"
            self.line(text)
            if p.counted:
                self.unit.notes.append(f"the number before these words is not in the file: {text[:60]}")

    def _schedule(self, text: str) -> None:
        """The Criminal Code Act has a Schedule I, which is the code, and a Schedule 1. The second gets a key of its own."""
        there = {u.key for u in self.units}
        self.open_schedule(re.sub(r"(?<=Schedule )([IVX]+)\b", lambda m: _ROMAN.get(m[1], m[1]), text))
        if self.schedule in there and self.unit:
            self.schedule = f"{self.schedule}.2"
            self.unit.key, self.unit.label = self.schedule, f"{self.unit.label} (the second one)"

    # -- the endnotes

    def _endnotes(self, notes: list[Paragraph]) -> None:
        part, maker, pending = "", "", ""
        rows: list[tuple[str, str]] = []  # (provisions, how they were changed)
        for p in notes:
            text = words(p.text)
            if found := re.fullmatch(r"\d+ ([A-Z][A-Z ]{5,})", text):
                part, pending = found[1], ""
            elif part == "LIST OF LEGISLATION":
                cells = [words(c) for c in p.cells] or [text]
                if found := _NAMED.search(cells[0]):
                    maker = _maker(found)
                    title = cells[0][: found.start()].strip()
                    if maker in self.laws:  # it stands there a second time below an act that it changed
                        continue
                    self.laws[maker] = (title, "", "")
                elif maker and len(cells) > 1 and cells[0] in ("Assent date", "Notified", "Commenced"):
                    title, assent, start = self.laws[maker]
                    if cells[0] == "Commenced":
                        self.laws[maker] = (title, assent, start or cells[1])
                    else:
                        self.laws[maker] = (title, assent or (days[0] if len(days := _law.dates_in(cells[1])) == 1 else ""), start)
            elif part == "GENERAL AMENDMENTS":
                if (found := _NAMED.search(text)) and "to:" in text:
                    rows.append((text.partition("to:")[2].strip(), f"amd {found[0].strip('()')}"))
            elif part == "LIST OF AMENDMENTS":
                text = text.replace(" | ", " ")
                if re.fullmatch(r"SCHEDULE [IVX\d]+", text):  # what follows is about provisions of that schedule
                    rows.append((text.replace("SCHEDULE", "sch"), ""))
                    pending = ""
                    continue
                found = _HOW.search(text)
                if found is None:
                    pending = f"{pending} {text}".strip()
                    continue
                what = f"{pending} {text[: found.start()]}".strip() or (next((w for w, how in reversed(rows) if how), ""))
                rows.append((what, text[found.start() :].strip()))
                pending = ""
            elif part == "SAVINGS AND TRANSITIONAL PROVISIONS" and _NAMED.search(text):
                self.elsewhere.append(text)
        if self.laws:
            title, assent, _ = next(iter(self.laws.values()))
            self.facts |= {"title": title, "assent.date": _iso(assent) if assent else ""}
        self.owned({title: maker for maker, (title, _, _) in self.laws.items() if title and maker != self.own})
        self._mark(rows)

    @property
    def own(self) -> str:
        return next(iter(self.laws), "")

    def _mark(self, rows: list[tuple[str, str]]) -> None:
        there = {u.key for u in self.units}
        schedule = ""
        last: dict[str, str] = {}
        for what, how in rows:
            general = " and sch" in what or "," in what
            if found := re.match(r"schs? (\d+[A-Z]*|[IVX]+)\b", what, re.I):
                schedule = f"sch-{_ROMAN.get(found[1], found[1]).lower()}"
            if re.search(r"\bhdg\b", what) or not re.match(r"(?:ss?|rr?|cll?|schs?|bls?)\s?\d|schs?\b", what):
                continue
            if not how:
                continue
            keys = {u.key for u in self.units if self._means(what, u, schedule, there, general)}
            if not keys and (one := re.fullmatch(r"(?:ss?|rr?|cll?|bls?)\s?(\d+[A-Z]*)(?:\s*–\s*(\d+[A-Z]*))?", what)):  # it is gone
                prefix = f"{schedule}-" if schedule else ""
                many = range(int(one[1]), int(one[2]) + 1) if one[2] and one[1].isdigit() and one[2].isdigit() else ()
                keys = {prefix + str(n).lower() for n in many or filter(None, one.groups())}
            for key in keys:
                last[key] = how.split()[0]
                for m in _BY.finditer(how):
                    maker = _maker(m, self.own)
                    if how.split()[0] in ("ins", "sub"):
                        self.fresh.setdefault(key, set()).add(maker)
                for unit in [u for u in self.units if u.key == key]:
                    unit.notes.append(f"{what if len(what) < 60 else 'changed in a formal way:'} {how}")
                    for m in _BY.finditer(how):
                        maker = _maker(m, self.own)
                        unit.makers[maker] = max(unit.makers.get(maker, ""), self.starts(maker, m["rest"]))
        for key, how in last.items():
            if key not in there and how in ("rep", "exp", "om"):
                self.units.append(Unit(key, _label(key), "", state="gone"))

    @staticmethod
    def _means(what: str, unit: Unit, schedule: str, there: set[str], general: bool) -> bool:
        """Whether a row is about a provision. Behind "sch 1" the sections are those of the code in it, when it has them."""
        what = re.sub(r"\bschs?\b", "Sch", what)
        held = _BY_SCHEDULE.match(unit.key)
        if what.startswith("Sch") and not general:
            return bool(held) and held[0] == schedule and unit.key == held[0]
        if held:
            inside = unit.key[held.end() + 1 :]
            return bool(inside) and (general and "Sch" in what or held[0] == schedule) and covers(what.partition("Sch")[2] if general and "Sch" in what else what, inside) in ("yes", "part")
        if schedule and not general and any(f"{schedule}-{n.lower()}" in there for n in re.findall(r"\d+[A-Z]*", what)):
            return False
        return covers(what.partition("Sch")[0], unit.key) in ("yes", "part")

    def starts(self, maker: str, rest: str) -> str:
        """The day of a change that "No. 14, 2005, s 22" made; "" when the endnotes leave it open."""
        parts = pieces(self.laws[maker][2]) if maker in self.laws else []
        by = re.findall(r"\b(?:ss?|rr?|regs?) (\d+[A-Z]*)", rest)
        days = {began(parts, Unit(n.lower(), "", "")) for n in by} or {began(parts, Unit("?", "", ""))}
        return day if len(days) == 1 and (day := days.pop()) != NEVER else ""


# ---------------- a law through its versions ----------------


def _day(text: str) -> str:
    """ "28/07/2016" """
    try:
        return datetime.strptime(text.strip(), "%d/%m/%Y").strftime("%Y%m%d")
    except ValueError:
        return ""


def _page(address: str, **params: str) -> tuple[Any, str]:
    """(a page of the site, None when it has none; its address)."""
    status, body, headers, where = fetch(address, **params)
    doc = _law._html_doc(body, headers) if status == 200 else None
    if doc is None and status != 404 or doc is not None and "Northern Territory Legislation" not in doc.text_content():
        die(f"{HOST} gave no usable answer for {where} (HTTP {status}). If the page asks for a check that you are human, that check is yours to make; else try again later", EXIT_UPSTREAM, tool=TOOL)
    return doc, where


def _file(address: str, passed: bool = False) -> File:
    status, body, headers, where = fetch(address)
    file = File(where, body, headers.get(RETRIEVED_AT, now_iso()), passed) if status == 200 else None
    if file is None or not file.units:
        die(f"{HOST} gave no usable Word file at {where} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return file


def _word(doc: Any) -> str:
    """The address of the Word file on the page of a law."""
    return next((f"{SITE}/api/sitecore/{m[1]}" for a in doc.iter("a") if (m := re.search(r"/api/sitecore/((?:Act/Word(?:_History)?|Bill/AWord)\?id=\d+)$", a.get("href") or ""))), "")


def _item(link: str) -> str:
    """The number that the site gives to a page, in the links that it leaves unfinished: "~/link.aspx?_id=2EF2..."."""
    found = re.search(r"link\.aspx\?_id=([0-9A-F]{32})\b", link)
    return f"{SITE}/~/link.aspx?_id={found[1]}&_z=z" if found else ""


def _titles(address: str) -> list[tuple[str, str]]:
    """(title, link) of each law in a list of the site."""
    doc, where = _page(address)
    rows = [(" ".join(a.text_content().split()), a.get("href") or "") for a in doc.iter("a") if "replaceHistory" in (a.get("onclick") or "")] if doc is not None else []
    if not rows:
        die(f"{HOST} gave no list of laws at {where}; try again later", EXIT_UPSTREAM, tool=TOOL)
    return rows


class Book(StateBook):
    site = Site(HOST)
    gone = False  # a repealed law, of which only the last text is read

    def open_site(self) -> None:
        self.address = f"{SITE}/en/Legislation/{self.number}"
        doc, _ = _page(self.address)
        if doc is None:
            self._repealed()
            return
        self.title = self._named(doc)
        history = next((m[1] for a in doc.iter("a") if (m := re.search(r"/Pages/Act History\?itemId=([0-9a-f-]{36})$", (a.get("href") or "").replace("%20", " ")))), "")
        word = _word(doc)
        if not word:
            die(f"{HOST} gives no Word file of {self.number}: look at {self.address}", EXIT_UPSTREAM, tool=TOOL)
        self.docs: dict[str, str] = {}
        rows: list[Version] = []
        if history:
            listed, where = _page(f"{SITE}/Pages/Act%20History", itemId=history)
            for row in listed.iter("tr") if listed is not None else ():
                cells = [" ".join(c.text_content().split()) for c in row.findall("td")]
                if len(cells) < 5:
                    continue
                start, end = _day(cells[1]), _day(cells[2])
                if not start or not end:
                    die(f"{HOST} gives a version of {self.number} without its days: look at {where}", EXIT_UPSTREAM, tool=TOOL)
                if start < end:
                    self.docs[start] = _word(row)
                    rows.append(Version(start, end))
        file = _file(word)
        if not file.day:
            die(f"the current file of {self.number} does not say since when it has been in force: look at {self.address}", EXIT_UPSTREAM, tool=TOOL)
        self._keep(file.day, file)
        self.docs[file.day] = word
        self.versions = sorted([*(v for v in rows if v.start != file.day), Version(file.day, "")], key=lambda v: v.start)

    def _keep(self, start: str, file: File) -> None:
        file.facts["first.valid.date"] = _iso(start)
        self.files[start] = file

    @staticmethod
    def _named(doc: Any) -> str:
        return next((t for h in doc.iter("h3") if (t := " ".join(h.text_content().split()))), "")

    def _repealed(self) -> None:
        """Its page has no address by its title, so the lists of repealed laws are read."""
        held = [(title, link) for address in LISTS for title, link in _titles(f"{address}?status=repealed") if _slug(title.replace("'", "").replace("’", "")) == self.number]
        if not held:
            die(f"{HOST} has no {self.number}. Find the number with `fazan search --in {self.code} WORDS`", EXIT_NOT_FOUND, tool=TOOL)
        if len(held) > 1:
            die(f"{HOST} has {len(held)} repealed laws with the title {held[0][0]}: look at {LISTS[0]}?status=repealed", EXIT_USAGE, tool=TOOL)
        self.gone, self.address = True, _item(held[0][1])
        doc, _ = _page(self.address) if self.address else (None, "")
        told = " ".join(doc.text_content().split()) if doc is not None else ""
        start, end = (_day(m[1]) if (m := re.search(rf"{name}: (\d\d/\d\d/\d{{4}})", told)) else "" for name in ("Commencement", "End Date"))
        word = _word(doc) if doc is not None else ""
        if not start or not end or not word:
            die(f"{HOST} does not give the last text of {held[0][0]} with its days: look at {self.address or LISTS[0]}", EXIT_UPSTREAM, tool=TOOL)
        self.title, self.ended = held[0][0], end
        if by := re.search(r"This instrument has been (.{5,300}? commenced on the \d\d/\d\d/\d{4})", told):
            self.ender = f"the site says: {by[1]}"
        self.docs, self.versions = {start: word}, [Version(start, end)]

    @property
    def year(self) -> str:
        return found[0] if (found := re.search(r"\d{4}$", self.number)) else self.versions[0].start[:4]

    def page(self, version: Version | None = None) -> str:
        return self.address

    def file(self, version: Version) -> StateFile | str:
        if version.start not in self.files:
            address = self.docs[version.start]
            read = _file(address) if address else None
            if read is None:
                self.files[version.start] = "the site gives no Word file of that version"
            elif read.day != version.start:
                self.files[version.start] = f"the file says {f'that it is the text of {_iso(read.day)}' if read.day else 'nothing about its day'}, and the list of the site says {_iso(version.start)}"
            else:
                self._keep(version.start, read)
        return self.files[version.start]

    @cached_property
    def last(self) -> File | None:
        """The newest text that is read, whose endnotes tell the most."""
        read = self.newest or (self.file(self.versions[-1]) if self.gone else None)
        return read if isinstance(read, File) else None

    @cached_property
    def parts(self) -> list[Piece]:
        """When the law itself commenced."""
        return pieces(self.last.laws[self.last.own][2]) if self.last and self.last.own else []

    def whole(self, day: str, units: tuple[Unit, ...] = (Unit("act", "The whole act", ""),)) -> Wording | tuple[Version, StateFile]:
        if day < self.versions[0].start:
            first = min((d for _, d in self.parts), default="")
            if first and day < first:
                return self._bare(units, "not_yet_in_force", f"NOT YET IN FORCE on this date: the act {'has not commenced' if first == NEVER else f'started on {first}'}")
            if self.gone:
                return self._open(units, f"the act is repealed, and only its last text, from {_iso(self.versions[0].start)}, is read here. Older ones are listed by title at {SITE}/en/LegislationPortal/Superseded-Reprints")
        return super().whole(day, units)

    def held(self, units: tuple[Unit, ...], day: str, version: Version) -> Wording:
        """The first day of an act is not that of each provision, so the endnotes have to say that these had commenced."""
        file = self.last or self.files[version.start]
        own = file.laws.get(file.own, ("", "", ""))
        last = max((d or NEVER for _, d in self.parts), default="")
        for u in units:
            if why := self._backwards(u, day):
                return self._open(units, why, version)
            anew = [d for maker in file.fresh.get(u.key, ()) for x in file.by_key.get(u.key, ()) if (d := x.makers.get(maker))]
            if last and last <= day or any(d <= day for d in anew):
                continue
            if not self.parts:
                if not own[1] or own[1] > _years_before(day, SETTLED):
                    return self._open(units, "the endnotes of the act do not say when it commenced", version)
                continue
            start = began(self.parts, u)
            if start and start <= day:
                continue
            if start:
                return self._bare(units, "not_yet_in_force", f"NOT YET IN FORCE on this date: the file prints it, and its endnotes say that {'it has not commenced' if start == NEVER else f'it started on {start}'}", "", version)
            return self._open(units, f"the act commenced in steps, and its endnotes leave open whether this provision had: {own[2][:400]}", version)
        return Wording("in_force", units, f"text of the act since {version.start}", "", version)

    def _backwards(self, unit: Unit, day: str) -> str:
        """A change can count from a day before its act was passed. The version of that day does not have it."""
        if self.last is None:
            return ""
        for later in self.last.by_key.get(unit.key, ()):
            for maker, start in later.makers.items():
                assent = self.last.laws.get(maker, ("", "", ""))[1]
                if start and start <= day < assent and maker not in unit.makers:
                    return f"{maker} ({self.last.laws[maker][0]}) was passed on {_iso(assent)} and changed it with effect from {_iso(start)}. The version of the day does not have that change"
        return ""

    def rules(self, key: str, makers: list[str], new: bool) -> tuple[Rules, dict[str, bool]]:
        out, gaps = super().rules(key, makers, new)
        if self.last and self.last.elsewhere:
            gaps[f"the endnotes name rules on older cases that stand in other acts: {'; '.join(self.last.elsewhere[:12])}. See whether one is about your case"] = False
        return out, gaps

    def as_made(self, maker: str) -> tuple[StateFile | None | str, str]:
        where = f"{SITE}/en/LegislationPortal/Acts/By-Year"
        found = re.fullmatch(r"no-(\d+)-of-(\d{4})", maker)
        if not found:
            return "subordinate legislation that changes others is not read here", f"{SITE}/en/LegislationPortal/Subordinate-Legislation/By-Year"
        doc, _ = _page(where)
        for row in doc.iter("tr") if doc is not None else ():
            link = next((a for a in row.iter("a") if f"'header_{found[2]}'" in (a.get("onclick") or "")), None)
            if link is None or found[1] not in [" ".join(c.text_content().split()) for c in row.findall("td")]:
                continue
            address = f"{_item(link.get('href') or '')}&format=assented"
            page, _ = _page(address)
            word = _word(page) if page is not None else ""
            if not word:
                return "the site gives no Word file of it", address
            file = _file(word, passed=True)
            file.facts["title"] = " ".join(link.text_content().split())
            return file, address
        return None, where

    def speaks(self, rule: Unit, made: StateFile) -> bool:
        """An act on many laws has rules that are not about this one."""
        name = re.split(r" (?:act|regulations|rules|by-laws)\b", self.title.lower())[0]
        return name in " ".join((made.title, rule.place, rule.title, rule.plain)).lower()


# ---------------- search ----------------


def search(code: str, asked: list[str], limit: int) -> list[dict[str, str]]:
    """Laws by the words of their titles, from the lists of the site: those in force, and the repealed ones when none fits."""
    wanted = {_slug(w) for w in asked} - {"and", "or", "not", "the", "of"}
    for status in ("", "?status=repealed"):
        out = []
        for n, address in enumerate(LISTS):
            for title, link in _titles(f"{address}{status}"):
                bare = _slug(title.replace("'", "").replace("’", ""))
                if not wanted <= set(bare.split("-")):
                    continue
                found = re.fullmatch(r"/en/Legislation/([\w-]+)", link)
                number, page = (_slug(found[1]), SITE + link) if found else (bare, _item(link))
                out.append((n, len(title), {"id": f"au-nt/{number}", "title": title + (" (not in force: repealed)" if status else ""), "citation_url": page}))
        if out:
            return [row for *_, row in sorted(out, key=lambda r: (r[0], r[1], r[2]["title"]))]
    die("No law of the Northern Territory has all of these words in its title. Federal law: `fazan search --in au`", EXIT_NOT_FOUND, tool=TOOL)
