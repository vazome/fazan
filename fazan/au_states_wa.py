"""Western Australia: each version of an act or of regulations as HTML with its first and last day, from about 2005, CC BY 4.0.

The site leaves out what has not started, and says so in the text. A note under each provision names the acts that changed it; the table
at the end says when they began. Where the act does not hold the rules on older cases itself, the changing act is read as it was passed.
"""
from __future__ import annotations

from datetime import date, timedelta
import re
from typing import Any
from urllib.parse import quote

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, RETRIEVED_AT, die, now_iso
from fazan.au import _days_in, _iso, _slug
from fazan.au_states import NO_IMAGE, TOOL, Site, Unit, Version, fetch
from fazan.au_states import Book as StateBook
from fazan.au_states import File as StateFile
from fazan.au_states_files import Paged, Piece, began, words
from fazan.rtf import RAISED

HOST = "www.legislation.wa.gov.au"
SITE = f"https://{HOST}/legislation/statutes.nsf"
_DAY = r"\d{1,2} [A-Z][a-z]{2} \d{4}"
_ACT = re.compile(r"\bNo\. (?P<number>\d+) of (?P<year>\d{4})(?P<rest>[^;\]]*)")
_ORDER = re.compile(r"\bSL (?P<year>\d{4})/(?P<number>\d+)")
_SEE = re.compile(r"\((?:see|correction)\b(?:[^()]|\([^()]*\))*\)")
_WAITS = re.compile(r"\b(?:have|has) not come into operation\b", re.I)


def pieces(cell: str) -> list[Piece]:
    """When an act began: "s. 1 and 2: 1 Dec 2016 (see s. 2(a)); Act other than s. 1 and 2: 3 Jul 2017"."""
    out: list[Piece] = []
    for part in _SEE.sub(" ", cell).split(";"):
        if len(days := _days_in(part)) != 1:
            continue
        listed = re.split(r":\s*(?=\d{1,2} [A-Z])", part)[0].strip() if ":" in part else ""
        out.append((None if not listed or re.match(r"(?:the )?(?:Act|balance|remainder|rest)\b", listed) else listed, days[0]))
    return out


def _flat(e: Any) -> str:
    """The words of a paragraph; a raised sign is marked, a picture named."""
    if not isinstance(e.tag, str):
        return ""
    if e.tag == "img":
        return f" {NO_IMAGE} "
    if e.tag == "br":
        return " "
    out = (e.text or "") + "".join(_flat(c) + (c.tail or "") for c in e)
    if out.strip() and (e.tag == "sup" or re.search(r"\btop:\s*-", e.get("style") or "")):
        return RAISED + out.strip()
    return out


def _line(text: str) -> str:
    """The site loses the space behind a number: "(1)Subject to", "[29A.Deleted"."""
    text = words(text)
    text = re.sub(r"^(\[[\dA-Z, -]+\.)(?=[A-Z])", r"\1 ", text)
    text = re.sub(r"^((?:\(\w{1,6}\))+)(?=[^\s(])", r"\1 ", text)
    return re.sub(r"^([•·])(?=\S)", r"\1 ", text)


def _makers(note: str) -> list[tuple[str, str]]:
    """(act, the words behind it) for each change in "[Section 3 amended: No. 50 of 1988 s. 4; No. 57 of 1997 s. 39(10); SL 2024/75 r. 4.]"."""
    return [(f"no-{m['number']}-of-{m['year']}", m["rest"]) for m in _ACT.finditer(note)] + [(f"sl-{m['year']}-{int(m['number'])}", "") for m in _ORDER.finditer(note)]


class File(Paged):
    """The text of one version, or of an act as it was passed."""

    def __init__(self, url: str, body: bytes, headers: dict[str, str], retrieved: str) -> None:
        super().__init__("au-wa", url, body, retrieved)
        self.laws: dict[str, tuple[str, str]] = {}  # no-11-of-2024 -> (title, when it began); the first is the act itself
        self.writers: dict[int, frozenset[str]] = {}  # of the headings above
        doc = _law._html_doc(body, headers)
        self.name = " ".join((doc.findtext(".//title") or "").split()) if doc is not None else ""
        self.part = "cover"
        self.waiting = False  # in the table of what has not started
        self.reprint: Unit | None = None
        for e in doc.iter("p", "table") if doc is not None else ():
            if any(a.tag == "table" for a in e.iterancestors()):
                continue
            if e.tag == "table":
                self._table(e)
            else:
                self._read((e.get("class") or "").split(" ")[0].removesuffix("-P"), e)
        self.owned({title: maker for maker, (title, _) in self.laws.items() if title and maker != next(iter(self.laws))})
        for unit in self.units:
            for maker, rest in [(m, r) for told in unit.notes for m, r in _makers(told)]:
                cell = pieces(self.laws[maker][1]) if maker in self.laws else []
                days = {began(cell, n.lower()) for n in re.findall(r"\bs\. (\d+[A-Z]*)", rest)} or {began(cell, "?")}
                unit.makers[maker] = max(unit.makers.get(maker, ""), days.pop() if len(days) == 1 else "")

    def _read(self, kind: str, e: Any) -> None:
        text = _flat(e)
        flat = _line(text)
        if not flat or kind.startswith(("TOC", "WA", "NameofAct", "Arrangement", "NoteHeading", "Enactment", "ABillFor", "DefinedTerms")):
            return
        if kind == "AssentDate":
            self.facts["assent.date"] = _iso(d[0]) if (d := _law.dates_in(flat)) else ""
        elif self.part == "notes" or kind == "nHeading2":
            self._note(kind, flat)
        elif kind == "LongTitle":
            unit = self.units[0] if self.units else self._add("preamble", "Preamble", "")
            unit.lines.append(flat)
        elif found := re.fullmatch(r"(y?)(?:Schedule)?Heading(\d?)", kind):
            self._heading(int(found[2] or 1), flat, "Schedule" in kind)
        elif "Ednote" in kind:
            self._left_out(kind, flat)
        elif "Footnoteheading" in kind:
            rank = max(self.heads, default=0)
            self.writers[rank] = frozenset(m for m, _ in _makers(flat))
        elif "Footnote" in kind:
            if self.units:
                (self.unit or self.units[-1]).notes.append(flat)
        else:
            self.line(flat)
            self.unit.above |= self._above

    @property
    def _above(self) -> frozenset[str]:
        return frozenset(m for ms in self.writers.values() for m in ms)

    def _heading(self, rank: int, text: str, schedule: bool) -> None:
        if schedule and rank == 1:
            self.writers = {}
            self.open_schedule(text)
        elif rank == 5:
            found = re.fullmatch(r"(\d+[A-Z]{0,3}(?:\.\d+)?)\.?\s*(.*)", text)
            self.section(found[1] if found else "", found[2] if found else text).above = self._above
        else:
            self.writers = {n: w for n, w in self.writers.items() if n < rank}
            self.head(rank, text)

    def _left_out(self, kind: str, text: str) -> None:
        """ "[29A. Deleted: No. 60 of 2011 s. 26.]", "[(2) deleted]", "[Parts 2-7 have not come into operation.]"."""
        waits = bool(_WAITS.search(text))
        found = re.match(r"\[((?:\d+[A-Z]{0,3}(?:, |-| and |, and )?)+)\.\s*\S", text)
        if not found or "section" not in kind.lower() or "sub" in kind.lower():
            if self.unit and kind.lstrip("y") in ("Ednotesubsection", "Ednotepara", "Ednotesubpara", "Ednotedefinition", "Ednoteitem"):
                self.unit.notes.append(f"not in force yet, so left out above: {text}" if waits else text)
            elif waits:
                self.said.append(f"The site leaves out what has not started: {text}")
            return
        numbers: list[str] = []
        for first, last in re.findall(r"(\d+[A-Z]*)(?:-(\d+[A-Z]*))?", found[1]):
            numbers += [str(n) for n in range(int(first), int(last) + 1)] if last and first.isdigit() and last.isdigit() else [first, *([last] if last else [])]
        for number in numbers:
            unit = self.section(number, "")
            unit.state = "unstarted" if waits else "gone"
            unit.notes.append(text)
        self.unit = None

    def _table(self, e: Any) -> None:
        rows = [[_line(_flat(c)) for c in row if c.tag in ("td", "th")] for row in e.iter("tr")]
        if self.part == "notes":
            for row in rows:
                if len(row) == 4 and (number := re.match(r"(\d+) of (\d{4})\b", row[1])) and row[0] != "Short title":
                    maker, title = f"no-{number[1]}-of-{number[2]}", re.match(r"(.*?\b\d{4})\b(?! \()|.*", row[0])[0]
                    if self.waiting:
                        self.said.append(f"Amendments not yet in force: {row[0]}: {row[3]}")
                        continue
                    if not self.laws:
                        self.facts |= {"title": title, "assent.date": _iso(d[0]) if (d := _days_in(row[2])) else ""}
                    title, cell = self.laws.get(maker, (title, ""))
                    self.laws[maker] = (title, "; ".join(filter(None, (cell, row[3]))))
                elif len(row) == 2 and (order := _ORDER.search(row[0])) and not self.waiting:
                    self.laws[f"sl-{order['year']}-{int(order['number'])}"] = (row[0], row[1])
            return
        for row in rows:
            if any(row):
                self.line(" | ".join(filter(None, row)))

    def _note(self, kind: str, text: str) -> None:
        """What stands behind the law: tables, and the words of other acts "read as follows"."""
        if self.part != "notes":
            self.part, self.unit, self.schedule, self.heads = "notes", None, "", {}
        if kind.startswith("nHeading"):
            self.waiting = text.startswith("Uncommenced")
            self.reprint = None
        elif kind == "nNote":
            self.reprint = None
            text = re.sub(r"^\^?\d+[A-Z]? ?(?=[A-Z])", "", text)
            if "as follows" in text and (named := re.match(r"(?:The )?(.*? \d{4})\b", text)):
                self.reprint = Unit(_slug(f"note-{text}")[:60].strip("-"), re.sub(r"(?:,? which)? reads? as follows.*", "", text), "", "Transitional provisions in the notes")
                self.reprint.title = named[1]
                self.units.append(self.reprint)
        elif kind.startswith("nz") and self.reprint:
            self.reprint.lines.append(text)


# ---------------- a law through its versions ----------------


def _page(name: str) -> Any:
    """A page of the site, None when it has none. It answers for a wrong number too, with an empty page."""
    status, body, headers, address = fetch(f"{SITE}/{name}.html")
    doc = _law._html_doc(body, headers) if status == 200 else None
    if doc is None and status != 404 or doc is not None and "Western Australian Legislation" not in doc.text_content():
        die(f"{HOST} gave no usable answer for {address} (HTTP {status}). If the page asks for a check that you are human, that check is yours to make; else try again later", EXIT_UPSTREAM, tool=TOOL)
    return doc


def _rows(doc: Any) -> list[tuple[list[str], str]]:
    """(cells, the name of its HTML file) of each row."""
    out = []
    for row in doc.iter("tr") if doc is not None else ():
        link = next((m[1] for a in row.iter("a") if (m := re.search(r"query=(mrdoc_\d+)\.htm$", a.get("href") or ""))), "")
        out.append(([" ".join(c.text_content().split()) for c in row.findall("td")], link))
    return out


def _file(name: str) -> File:
    status, body, headers, address = fetch(f"{SITE}/RedirectURL?OpenAgent&query={name}.htm")
    file = File(address, body, headers, headers.get(RETRIEVED_AT, now_iso())) if status == 200 and b"<" in body[:200] else None
    if file is None or not file.units:
        die(f"{HOST} gave no usable text at {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return file


class Book(StateBook):
    site = Site(HOST)

    def open_site(self) -> None:
        self.docs: dict[str, tuple[str, str]] = {}  # first day -> (its file, the mark of the version)
        self.versions = []
        named = False
        for cells, link in _rows(_page(f"law_{self.number}_currencies")):
            if len(cells) < 4 or len(start := _days_in(cells[1])) != 1:
                continue
            named, self.title = True, self.title or cells[0]
            end = _days_in(cells[2])
            if not end and cells[2] != "Current":  # "Repealed", "Expired": from that day the law was over
                if not re.fullmatch(r"[A-Z][a-z]+(?: [a-z]+)*", cells[2]):
                    die(f"{HOST} gives a version of {self.number} without its last day: look at {self.page()}", EXIT_UPSTREAM, tool=TOOL)
                self.ended = start[0]
                self.ender = f"the site says only {cells[2].lower()!r}"
                continue
            self.docs[start[0]] = (link, cells[3])
            self.versions.append(Version(start[0], _next(end[0]) if end else ""))
        if not named:
            die(f"{HOST} has no {self.number}. Find the number with `fazan search --in {self.code} WORDS`", EXIT_NOT_FOUND, tool=TOOL)
        if not self.versions:
            die(f"{HOST} has {self.number}, {self.title}, only as it was when it ended on {self.ended}: look at {self.page()}", EXIT_UPSTREAM, tool=TOOL)
        self.versions.sort(key=lambda v: v.start)

    @property
    def year(self) -> str:
        return found[0] if (found := re.search(r"\b\d{4}\b", self.title)) else self.versions[0].start[:4]

    def page(self, version: Version | None = None) -> str:
        return f"{SITE}/law_{self.number}_currencies.html"

    def file(self, version: Version) -> StateFile | str:
        if version.start not in self.files:
            link, mark = self.docs[version.start]
            read: StateFile | str = _file(link) if link else "the site has that version only as a PDF or a Word file, which is not read here"
            if isinstance(read, File):
                if mark not in read.name:
                    read = "the file of the site says that it is another version"
                else:
                    read.facts["first.valid.date"] = _iso(version.start)
            self.files[version.start] = read
        return self.files[version.start]

    def unproven(self, day: str) -> str:
        return ""

    def as_made(self, maker: str) -> tuple[StateFile | None | str, str]:
        found = re.fullmatch(r"no-(\d+)-of-(\d{4})", maker)
        if not found:
            return "regulations that change others are not read here", f"{SITE}/asmade.html"
        where = f"{SITE}/aspassed_{found[2]}.html"
        for cells, link in _rows(_page(f"aspassed_{found[2]}")):
            if cells and cells[0].isdigit() and int(cells[0]) == int(found[1]) and link:
                file = _file(link)
                file.facts["title"] = cells[1]
                return file, where
        return None, where

    def speaks(self, rule: Unit, made: StateFile) -> bool:
        """An act on transport can change one line of the Criminal Code: its rules on taxis are not about that line."""
        name = re.split(r" (?:Act|Regulations|Rules)\b", self.title)[0]
        return name in " ".join((made.title, rule.place, rule.title, rule.plain))


def _next(day: str) -> str:
    return (date.fromisoformat(_iso(day)) + timedelta(days=1)).strftime("%Y%m%d")


# ---------------- search ----------------


def search(code: str, asked: list[str], limit: int) -> list[dict[str, str]]:
    """Laws by the words of their titles, in force or not."""
    today = _law._today8()
    said = " and ".join(f'"{w}"' for w in asked if w.lower() not in ("and", "or", "not"))
    status, body, headers, address = fetch(
        f"{SITE}/Website?OpenNavigator&query=ASSearch&acts=y&subs=y&searchtype=Title&if=y&nif=y&exactphrase=&allwords={quote(said)}&anywords=&woutwords=&pdfsearchstring=&day={today[6:]}&month={today[4:6]}&year={today[:4]}"
    )
    doc = _law._html_doc(body, headers) if status == 200 else None
    if doc is None or "FTSearch" not in doc.text_content():
        die(f"{HOST} gave no usable answer for {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    out = []
    for a in doc.iter("a"):
        found = re.match(r"law_([as]\d+)\.html", a.get("href") or "")
        if found:
            out.append({"id": f"au-wa/{found[1]}", "title": " ".join(a.text_content().split()), "citation_url": f"{SITE}/law_{found[1]}.html"})
    if not out:
        die("No law of Western Australia has all of these words in its title. Federal law: `fazan search --in au`", EXIT_NOT_FOUND, tool=TOOL)
    return sorted({r["id"]: r for r in out}.values(), key=lambda r: ("/s" in r["id"], len(r["title"]), r["title"]))
