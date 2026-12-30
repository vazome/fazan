"""Victoria: each numbered version of an act or of statutory rules as a Word file with its first day. In the tenancy act the
Word files begin on 1 July 2003; older versions are PDFs only and are not read.

A note beside each provision names the acts that changed it. The endnotes say when those acts commenced, and when the parts of the act
itself did: the first versions of an act print sections that had not commenced like all others. Some versions have a notice, with a
change that counts from an earlier day or a misprint; the text does not have it, so the notice is read too. The Word files are not the
authorised version, which is a PDF. All rights are reserved: one act is read for one question of a person (docs/source-terms.md).
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
import json
import re
from typing import Any, Iterator
from urllib.parse import urljoin, urlsplit

from fazan import _law, docx, msdoc, pdfium
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, RETRIEVED_AT, die, now_iso
from fazan.au import _BY_SCHEDULE, _SCHEDULE, _iso, _label, _years_before
from fazan.au_states import NEVER, SETTLED, TOOL, Rules, Site, Unit, Version, Wording, fetch
from fazan.au_states import Book as StateBook
from fazan.au_states import File as StateFile
from fazan.au_states_files import Paged, _order, covers, words
from fazan.au_states_nt import _in_part
from fazan.msdoc import Paragraph

HOST = "www.legislation.vic.gov.au"
SITE = f"https://{HOST}"
FILES = "content.legislation.vic.gov.au"
INDEX = f"{SITE}/api/tide/elasticsearch/content-legislation-vic-gov-au__production__sapi_node/_search"
EVERY = 2.0  # seconds between two requests, as robots.txt of the site asks
MAX_NOTICES = 4  # files of the notices of one version
_WAITS = "Amendments not yet in force"

# ---------------- when the parts of an act commenced ----------------

_LONG = r"\d{1,2} (?:January|February|March|April|May|June|July|August|September|October|November|December) \d{4}"
_SHORT = r"\d{1,2}\.\d{1,2}\.(?:\d{4}|\d\d)(?!\d)"
_INNER = r"(?:[^()]|\((?:[^()]|\([^()]*\))*\))*"
_AS_AMENDED = re.compile(rf"\((?:as|where)\s+(?:amended|inserted|substituted|re-?numbered)\b{_INNER}\)")
_ON = re.compile(rf"(?:\bon|^)\s*(?P<day>{_LONG}|{_SHORT})")
_NOT_YET = re.compile(r"\b(?:(?:has|have|had|was|were|is|are)\s+)?(?:not\s+yet|never|not)\s+(?:been\s+)?(?:proclaimed|commenced|come|came|in\s+operation|operational)\b", re.I)
_ALL = re.compile(r"(?:the )?(?:rest|remainder|balance|remaining provisions|whole|all)\b.*|(?:this |the )?(?:Act|Regulations|Rules)", re.I)
_EXCEPT = re.compile(r"\b(?:except|other than|excluding)\b(?: for)?", re.I)


@dataclass(frozen=True)
class Piece:
    listed: str | None  # the provisions it names, None for all the others
    left: str  # those that it excepts
    day: str  # "" when the words leave it open, NEVER when it has not commenced


def _day(text: str) -> str:
    """ "29.3.21" or "1 July 1998" """
    if found := re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})", text):
        d, m, y = found.groups()
        year = int(y) if len(y) == 4 else int(y) + (1900 if int(y) > int(_law._today8()[2:4]) + 5 else 2000)
        text = f"{year}{int(m):02d}{int(d):02d}"
        return text if int(m) in range(1, 13) and int(d) in range(1, 32) else ""
    return days[0] if len(days := _law.dates_in(text)) == 1 else ""


def _plain(listed: str) -> str:
    """The names of provisions as `covers` reads them: "Sections 1−10, Pt 2" becomes "ss 1–10, Pt 2"."""
    text = re.sub(r"[‐‑‒–—−]", "–", listed)
    text = re.sub(r"\b(?:Part|Pt|Division|Div|Subdivision|Subdiv)s?\.? ?[\w()]+ ?\((?:Headings? and )?((?:sections?|ss?|regulations?|regs?|rr?)\b[^()]*)\)", r"\1", text)
    text = re.sub(r"\(Sch" + _INNER + r"\)", " ", text)  # "s. 3(Sch. 1 item 10)": section 3 of that act
    for name, short in (("sections?|ss?", "s"), ("regulations?|regs?|rr?", "r"), ("clauses?|cll?s?", "cl"), ("schedules?|schs?", "Sch"), ("parts?|pts?", "Pt"), ("divisions?|divs?", "Div"), ("subdivisions?|subdivs?", "Subdiv"), ("chapters?|chs?", "Ch")):
        text = re.sub(rf"(?<![\w(])(?:{name})\b\.?(?=\s*\(?[\dA-Z])", short, text, flags=re.I)
    return text


def pieces(cell: str) -> list[Piece]:
    """When an act commenced: "Ss 52–54 on 4.12.19: s. 2(1); ss 46–49 on 2.3.20: Special Gazette (No. 91) 25.2.20 p. 1"."""
    out: list[Piece] = []
    text = " ".join(_AS_AMENDED.sub(" ", cell).split())
    for part in re.split(r";|\.\s+(?=[A-Z])(?!\w+ Gazette)", text):
        if not part.strip(" ."):
            continue
        found = list(_ON.finditer(part))
        waits = _NOT_YET.search(part)
        if waits and not found:
            listed, day = part[: waits.start()], NEVER
        elif len(found) == 1 and not waits:
            listed, day = part[: found[0].start()], _day(found[0]["day"])
        else:  # two days in one breath, or none
            listed, day = part.partition(":")[0], ""
        listed, *rest = _EXCEPT.split(listed, maxsplit=1)
        left = _plain(rest[0].strip(" (),")) if rest else ""
        listed = re.sub(r"[\s,:(]+$", "", listed).strip()
        out.append(Piece(None if not listed or _ALL.fullmatch(listed) else _plain(listed), left, day))
    return out


def _dotted(listed: str, key: str) -> str:
    """Some acts number their sections 2.4.7."""
    def order(n: str) -> list[tuple[int, str]]:
        return [_order(x) for x in n.split(".")]

    number = r"\d+[A-Z]*(?:\.\d+[A-Z]*)+"
    out = "no"
    for m in re.finditer(rf"({number})((?:\(\w+\))*)(?:\s*(?:–|\bto\b)\s*({number})((?:\(\w+\))*))?", listed):
        first, last = m[1].lower(), (m[3] or m[1]).lower()
        if key in (first, last):
            out = "part" if (m[2] if key == first else m[4]) or out == "part" else "yes"
        elif m[3] and order(first) < order(key) < order(last):
            out = "yes"
    return "open" if out == "no" and re.search(r"\b(?:Pt|Div|Subdiv|Ch)\b", listed) else out


def _held(listed: str, unit: Unit) -> str:
    """Whether a list of provisions holds this one: yes, part, no, or open."""
    if schedule := _BY_SCHEDULE.match(unit.key):
        found = re.finditer(r"\bSch\b\s*(?P<first>\d+[A-Z]*)?(?:\s*–\s*(?P<last>\d+[A-Z]*))?(?P<more>[^;]*?)(?=\bSch\b|$)", listed)
        for m in found:
            numbers = [m["first"] or "0", *re.findall(r"(?:,|\band\b)\s*(\d+[A-Z]*)", m["more"])]
            if schedule[1].upper() in numbers or m["last"] and _order(m["first"]) <= _order(schedule[1]) <= _order(m["last"]):
                return "open" if re.search(r"\b(?:cl|items?|Pt|Div)\b|\(", m["more"]) else "yes"
            if m["more"].strip(" ,and"):  # it can go on in a way that is not read here
                return "open"
        return "no"
    if not re.match(r"\d", unit.key):
        return "open"
    listed = _in_part(re.sub(r"\bSch\b[^;]*?(?=\b[sr] \d|$)", "", listed), unit)
    if not listed.strip(" ,and"):
        return "no"
    return _dotted(listed, unit.key) if "." in unit.key else covers(listed, unit.key)


def began(parts: list[Piece], unit: Unit) -> str:
    """The day on which a provision commenced, NEVER, or "" when the endnotes leave it open."""
    named: set[str] = set()
    rest: set[str] = set()
    for p in parts:
        left = _held(p.left, unit) if p.left else "no"
        how = "yes" if p.listed is None else _held(p.listed, unit)
        if left == "yes" or how == "no":
            continue
        if "open" in (left, how) or "part" in (left, how):
            return ""
        (rest if p.listed is None else named).add(p.day)
    days = named or rest
    return days.pop() if len(days) == 1 else ""


# ---------------- a file: its provisions ----------------

_NUMBER = r"\d+[A-Z]{0,5}(?:\.\d+[A-Z]{0,3})*"
_ACTION = re.compile(r"\b(?P<how>inserted|substituted|amended|repealed|revoked|re-?numbered|renumbered|expired|re-?enacted|relocated|omitted|lapsed)\b")
_MAKER = re.compile(r"(?P<sr>S\.\s?R\.\s?Nos?\.?)|(?P<act>\bNos?\.?)|(?<![\d/(.])(?P<number>\d{1,5})/(?P<year>\d{4})|(?<![\d/(.])(?P<old>\d{4,5})(?=\s(?:ss?|Pt|Sch)\b)")
_HEADED = re.compile(r"^(?P<title>.*?\b(?:Act|Regulations?|Rules?|Orders?|Code|Statute)\b.*?),?\s+(?P<sr>S\.\s?R\.\s?)?Nos?\.?\s?(?P<number>\d+)/(?P<year>\d{4})\b")
_RANKS = (("chapter", 1), ("part", 2), ("division", 3))
_SKIPPED = ("toc", "shoulder reference", "lines", "reprint", "date", "header", "footer")


def _id(sr: bool, number: str, year: str) -> str:
    return f"sr-{year}-{int(number)}" if sr else f"no-{int(number)}-of-{year}"


@dataclass(frozen=True)
class Law:
    """An entry of the table of amendments."""

    title: str
    assent: str
    parts: tuple[Piece, ...]


class File(Paged):
    """The text of one version with its endnotes, or an act as it was made."""

    def __init__(self, url: str, body: bytes, retrieved: str, passed: bool = False) -> None:
        super().__init__("au-vic", url, body, retrieved)
        self.laws: dict[str, Law] = {}  # no-45-of-2018 -> its entry
        self.parts: list[Piece] = []  # when the law itself commenced
        self.fresh: dict[str, set[str]] = {}  # provision -> the acts that wrote it anew
        self.lost: set[str] = set()  # provisions that the table at the front names and the text does not have
        self.day = self.own = ""
        self.passed = passed
        self.sides: list[str] = []
        self.notices: list[Notice] = []
        self.latest: dict[tuple[str, str], str] = {}  # (provision, act) -> the last day on which its change can have commenced
        listed: list[str] = []
        notes: list[Paragraph] = []
        state = "cover"
        for p in docx.paragraphs(body) if body[:2] == b"PK" else msdoc.paragraphs(body):
            style = p.style.partition(",")[0].lower()
            if state == "notes":
                notes.append(p)
            elif style.startswith("toc"):
                if style == "toc 3" and (found := re.match(rf"({_NUMBER})\s+(?!(?:Repealed|Revoked|Expired)\b)", p.text)):
                    listed.append(found[1].lower())
            elif state == "cover" and not self._opens(style):
                self._cover(words(p.text))
            elif p.text.strip().lower() == "endnotes" and self._opens(style):
                state = "notes"
            else:
                state = "text"
                self._read(style, p)
        self.lost = set(listed) - {u.key for u in self.units}
        self._endnotes(notes)
        self.left_out: list[tuple[set[str], str]] = []  # (provisions, a change that the office could not work into them)
        for told in docx.endnotes(body) if body[:2] == b"PK" else ():
            self._explained(told.replace("\n", " "))

    @staticmethod
    def _opens(style: str) -> bool:
        return style == "draft heading 1" or style.startswith(("heading -", "chapter heading"))

    def _cover(self, text: str) -> None:
        if found := re.match(rf"Version (?:incorporating amendments )?as at ({_LONG})$", text):
            self.day = _day(found[1])
        elif found := re.fullmatch(r"(S\.\s?R\.\s?)?No\.? ?(\d+)(?: of |/)(\d{4})", text):
            self.own = _id(bool(found[1]), found[2], found[3])
        elif found := re.fullmatch(rf"\[Assented to ({_LONG})\]", text):
            self.facts["assent.date"] = _iso(_day(found[1]))
        elif re.match(r"An Act (?:to|for|relating|about)\b", text) and not self.units:
            self._add("preamble", "Preamble", "").lines.append(text)

    def _read(self, style: str, p: Paragraph) -> None:
        text = words(p.text)
        if style in ("side note", docx.FRAMED):
            self.sides.append(text)
        elif style.startswith(_SKIPPED) or re.fullmatch(r"[*_═(–—\s]+", text):  # stars: what stood here is gone, as the note beside it says
            return
        elif self.passed and style.startswith(("amend", "amnd")):  # words to be put into another law
            if self.unit:
                self.unit.kind = "amend"
                self.line(text)
        elif style == "schedule title" and self.schedule and self.unit and not self.unit.title:
            self.unit.title = text
            self.heads[0] = f"{self.heads[0]}—{text}"
        elif style.startswith(("heading -", "chapter heading", "normal division", "schedule no")):
            if text.lower() in ("schedules", "schedule"):
                self.schedule, self.heads, self.unit = "", {}, None
            elif _SCHEDULE.match(text):
                self.open_schedule(text)
            else:
                self.head(next((n for name, n in _RANKS if text.lower().startswith(name)), 4), text)
        elif style == "draft heading 1":
            found = re.fullmatch(rf"({_NUMBER})\.?\s+(.*)", text)
            unit = self.section(found[1] if found else "", found[2] if found else text)
            if self.passed and re.search(r"\b(?:amended|inserted|substituted|repealed|revoked)\b|^(?:Further )?consequential amendments?\b", unit.title, re.I):
                unit.kind = "amend"
        else:
            self.line(text)
            if p.counted and self.unit:
                self.unit.notes.append(f"Word writes a number or a word before this line that is not in the file: {text[:60]}")

    # -- the endnotes

    def _endnotes(self, notes: list[Paragraph]) -> None:
        part, maker, first = "", "", False
        commenced: list[str] = []
        waiting: list[str] = []
        unsaid = True  # whether amendments wait for their start
        cells: dict[str, dict[str, str]] = {}
        titles: dict[str, str] = {}
        for p in notes:
            text = words(p.text)
            if p.style.lower() == "heading - endnotes" or re.fullmatch(r"(?:\d )?(?:General Information|Table of Amendments|Amendments Not in Operation|Explanatory Details)", text, re.I):
                part, first = re.sub(r"^\d+\.? ", "", text).lower(), False
            elif part == "general information":
                if found := re.search(rf"\b(?:was|were) (?:assented to|made) on ({_LONG})\b.*? and (?:came|comes?|will come) into operation\b(.*)", text):
                    self.facts["assent.date"] = _iso(_day(found[1]))
                    commenced, first = [re.sub(r"^\s*(?:as follows)?\s*:?", "", found[2])], True
                elif first and (p.style.startswith("Para_") or re.search(r"INTERPRETATION OF LEGISLATION|\bwill (?:sunset|expire)\b", text)):
                    first = False
                elif first:
                    commenced.append(text)
            elif part == "table of amendments":
                if not p.cells and (found := _HEADED.match(text)):
                    maker = _id(bool(found["sr"]), found["number"], found["year"])
                    titles.setdefault(maker, found["title"])
                elif maker and len(p.cells) > 1 and p.cells[0].endswith(":"):
                    held = cells.setdefault(maker, {})
                    label = p.cells[0].lower().rstrip(":")
                    held[label] = "; ".join(filter(None, (held.get(label), words(" ".join(p.cells[1:])))))
            elif part == "amendments not in operation":
                if "does not contain amendments" in text:
                    unsaid = False
                elif not p.cells and (found := _HEADED.match(text)):
                    unsaid = False
                    if (law := f"{found['title']}, No. {found['number']}/{found['year']}") not in waiting:
                        waiting.append(law)
        for unit in self.units if self.passed else ():  # "In section 5(1) of the Principal Act, for "landlord" substitute "renter"."
            if unit.lines and re.search(r"\b(?:insert|substitute|omit|(?:is|are) (?:repealed|revoked))\b", unit.lines[0]) and re.search(r"\bAct\b", unit.lines[0]):
                unit.kind = "amend"
        self.parts = pieces("; ".join(c for c in commenced if c.strip()))
        for maker, title in titles.items():
            held = cells.get(maker, {})
            assent = held.get("assent date") or held.get("date of making") or ""
            self.laws[maker] = Law(title, _day(assent.partition(":")[0].strip()), tuple(pieces(held.get("commencement date") or held.get("date of commencement") or "")))
        if waiting:
            self.said.append(f"{_WAITS}: {'; '.join(waiting[:12])}")
        elif unsaid and not self.passed:
            self.said.append(f"{_WAITS}: the file has no list of them, so look at the acts passed lately")
        self._sides()
        self.owned({law.title: maker for maker, law in self.laws.items() if maker != self.own})
        for unit in self.units:  # a rule can name the act only in its words
            if re.search(r"\b(?:transitional|savings?)\b", f"{unit.place} {unit.title}", re.I):
                unit.above |= {m for m, law in self.laws.items() if m != self.own and law.title in unit.plain}

    def starts(self, maker: str, rest: str) -> list[str]:
        """The days on which a change that "No. 45/2018 ss 22, 23" made can have commenced; "" among them for one that is not known."""
        if maker not in self.laws:
            return [""]
        parts = list(self.laws[maker].parts)
        by = re.match(rf"\s*(?:ss?|regs?|rr?)\.? ?({_NUMBER}(?:\s*(?:,|–|-|and)\s*{_NUMBER}(?!/))*)", re.sub(r"\([^()]*\)", " ", re.sub(r"\([^()]*\)", " ", rest)))
        numbers = re.findall(_NUMBER, by[1]) if by else []
        if not numbers and re.match(r"\s*(?:Sch|cl|item|Pt|Div)", rest) and any(p.listed is not None for p in parts):
            return [""]
        units = [Unit(n.lower(), "", "") for n in numbers] or [Unit("?", "", "")]
        # The change is in the text, so it commenced on one of the days that can be meant: "s. 342(1)–(12) on ..., s. 342(13) never proclaimed".
        days = {p.day for p in parts for u in units if p.listed is None or not numbers or _held(p.listed, u) != "no"} - {NEVER}
        if any(p.listed is not None and _held(p.listed, u) == "yes" for p in parts for u in units):
            days = {p.day for p in parts for u in units if p.listed is not None and _held(p.listed, u) != "no"} - {NEVER}
        return sorted(days)

    def _makers(self, text: str) -> list[tuple[str, str, list[str]]]:
        """(how, the act, the days it can have commenced) of each change that a note tells."""
        out: list[tuple[str, str, list[str]]] = []
        old = {maker.split("-")[1]: maker for maker in self.laws if maker.startswith("no-") and int(maker.split("-")[1]) > 3000}
        acts = list(_ACTION.finditer(text))
        for m, after in zip(acts, [*acts[1:], None]):
            said = text[m.end() : after.start() if after else len(text)]
            sr = False
            found = list(_MAKER.finditer(said))
            for x, then in zip(found, [*found[1:], None]):
                if x["sr"] or x["act"]:
                    sr = bool(x["sr"])
                    continue
                maker = old.get(x["old"], "") if x["old"] else _id(sr, x["number"], x["year"])
                if maker:
                    out.append((m["how"], maker, self.starts(maker, said[x.end() : then.start() if then else len(said)])))
        return out

    def _sides(self) -> None:
        """Puts the notes beside the text to their provisions, and adds those that are gone. A note names its provision: "S. 31(1)(a) amended by No. 45/2018 s. 22(1)."."""
        there = {u.key for u in self.units}
        for side in self.sides:
            text = _AS_AMENDED.sub(" ", side)
            acted = _ACTION.search(text)
            if not acted or re.match(r"Heading preceding\b", text):
                continue
            target = re.sub(r"^(?:New|Former) ", "", text[: acted.start()].strip())
            whole = [target] if re.fullmatch(rf"(?:[Ss]s?|[Rr]egs?|[Rr]r?)\.? ?{_NUMBER}(?:(?:\s*[,–−-]\s*|\s+and\s+){_NUMBER})*", target) else []
            if target.startswith(("Pt", "Ch", "Div", "Subdiv")):  # "Pt 2 Div. 1B (Heading and ss 30B–30E) inserted by"
                whole = [m[1] for m in re.finditer(r"\((?:Headings? and )?((?:ss?|regs?|rr?)\.? [^()]*)\)", text)]
                named = whole
            elif target.startswith("Sch"):
                named = [target]
                if re.fullmatch(rf"Schs?\.? ?{_NUMBER}(?: cll?s?\.? ?{_NUMBER})?|Schs?\.?", target):
                    whole = [target]
            else:  # "Note to s. 21", "S. 3(1) def. of bond"
                named = [m[0]] if (m := re.search(rf"\b(?:[Ss]s?|[Rr]egs?|[Rr]r?)\.? ?{_NUMBER}(?:(?:\([^()]*\))*(?:\s*[,–−-]\s*|\s+and\s+){_NUMBER})*", target)) else []
            if not named:
                continue
            told = self._makers(text)
            last = list(_ACTION.finditer(text))[-1]["how"]
            keys = {k for one in named for k in self._keys(one, there)}
            anew = {k for one in whole for k in self._keys(one, there)}
            for key in anew:
                for how, maker, _ in told:
                    if how in ("inserted", "substituted"):
                        self.fresh.setdefault(key, set()).add(maker)
                if key not in there and last in ("repealed", "revoked", "expired", "omitted", "lapsed"):
                    there.add(key)
                    self.units.append(Unit(key, _label(key), "", state="gone"))
            for unit in self.units:
                if unit.key in keys:
                    unit.notes.append(side)
                    for _, maker, days in told:
                        unit.makers[maker] = max(unit.makers.get(maker, ""), days[0] if len(days) == 1 else "")
                        self.latest[unit.key, maker] = min(self.latest.get((unit.key, maker), NEVER), days[-1] if days and days[0] else NEVER)
        self.lost -= {u.key for u in self.units}

    def _explained(self, told: str) -> None:
        """An explanatory detail: "S. 6 (repealed): The amendments proposed by section 342(3) ... are not included in this publication due to"."""
        label, _, rest = told.partition(":")
        why = rest.partition("because")[2].partition(". ")[0] if label.startswith("Table") else ""
        there = {u.key for u in self.units}
        named = re.findall(rf"\b(?:[Ss]s?\.|sections?) ?{_NUMBER}(?:(?:\([^()]*\))*(?:\s*[,–−-]\s*|\s+and\s+){_NUMBER})*", why or label) or ([label] if label.startswith("Sch") else [])
        keys = {k for one in named for k in self._keys(re.sub(r"^sections?", "s", one), there)}
        for unit in self.units:
            if unit.key in keys:
                unit.notes.append(f"explained at the end of the file: {told[:700]}")
        if "not included in this publication" in told:
            self.left_out.append((keys, told[:700]))

    def rules(self) -> Iterator[Unit]:
        """"Transitional housing" is a kind of dwelling here, and no rule on older cases."""
        for unit in super().rules():
            if re.search(r"\btransitional(?! (?:housing|accommodation|support)\b)|\bsaving|\bvalidation|\bdeclaratory|\bapplication of", f"{unit.place} {unit.title}", re.I):
                yield unit

    @staticmethod
    def _keys(target: str, there: set[str]) -> set[str]:
        """The provisions that "Ss 16–18", "Sch. 1 cl. 15" or "s. 3(1) def. of bond" names."""
        text = _plain(target)
        prefix = ""
        if text.startswith("Sch"):
            found = re.match(rf"Sch\b\.? ?({_NUMBER})?(.*)", text)
            prefix, inside = f"sch-{(found[1] or '0').lower()}", found[2] if found else ""
            if not (clause := re.search(rf"\b(?:cl|items?) ?({_NUMBER}.*)", inside)):
                return {prefix}
            text = clause[1]
        text = re.sub(r"\([^()]*\)", "", text)
        out: set[str] = set()
        for m in re.finditer(rf"(?<![\w.])({_NUMBER})(?:\s*–\s*({_NUMBER}))?", re.split(r"\bdefs?\b", text)[0]):
            first, last = m[1].lower(), (m[2] or m[1]).lower()
            out |= {first, last}
            if first != last:
                out |= {k for k in there if re.match(r"\d", k) and "." not in k + first and _order(first) < _order(k) < _order(last)}
                if first.isdigit() and last.isdigit() and int(last) - int(first) < 1000:
                    out |= {str(n) for n in range(int(first), int(last))}
                elif first[:-1] == last[:-1] and first[-1].isalpha() and last[-1].isalpha():
                    out |= {first[:-1] + chr(n) for n in range(ord(first[-1]), ord(last[-1]))}
        return {f"{prefix}-{k}" if prefix else k for k in out}


# ---------------- the site ----------------


def _nuxt(body: bytes) -> dict[str, Any]:
    """What a page of the site was made from: a list of values that point to each other by number. {} when it is another page."""
    found = re.search(rb"<script[^>]*__NUXT_DATA__[^>]*>(.*?)</script>", body, re.S)
    try:
        held = json.loads(found[1]) if found else None

        def value(n: Any, depth: int = 0) -> Any:
            if not isinstance(n, int) or n < 0 or depth > 60:
                return None
            v = held[n]
            if isinstance(v, dict):
                return {k: value(x, depth + 1) for k, x in v.items()}
            if isinstance(v, list):
                return (value(v[1], depth + 1) if len(v) > 1 else None) if v and isinstance(v[0], str) else [value(x, depth + 1) for x in v]
            return v

        data = value(held[held[0][1]]["data"]) if held else None  # what else stands there is about the looks of the page
    except (ValueError, LookupError, TypeError, AttributeError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def _fails(where: str, status: int) -> None:
    die(f"{HOST} gave no usable answer for {where} (HTTP {status}). If the page asks for a check that you are human, that check is yours to make; else try again later", EXIT_UPSTREAM, tool=TOOL)


def _page(path: str) -> dict[str, Any] | None:
    """The data of a page of the site, None when it has no such page."""
    status, body, _, where = fetch(SITE + path, every=EVERY)
    if status == 404:
        return None
    data = _nuxt(body) if status == 200 else {}
    law = next((v for k, v in data.items() if k.startswith("page-") and isinstance(v, dict)), None)
    if not law or not law.get("title"):
        _fails(where, status)
    return data | {"law": law}


def _asked(said: str, fields: str, size: int) -> list[dict[str, Any]]:
    """An answer of the index behind the search of the site."""
    status, body, _, where = fetch(INDEX, every=EVERY, q=said, _source=fields, size=str(size))
    try:
        rows = json.loads(body)["hits"]["hits"] if status == 200 else None
        out = [{k: v[0] if isinstance(v, list) and v else v for k, v in row["_source"].items()} for row in rows] if rows is not None else None
    except (ValueError, KeyError, TypeError, AttributeError):
        out = None
    if out is None:
        _fails(where, status)
    return out or []


def _path(row: dict[str, Any]) -> str:
    """ "/site-6/in-force/acts/crimes-act-1958" """
    return re.sub(r"^/site-\d+", "", str(row.get("url") or ""))


def _ours(address: str) -> str:
    """An address of the site itself, "" for any other: the links of a notice are written by hand."""
    address = urljoin(f"{SITE}/", address)
    return address if urlsplit(address).scheme == "https" and urlsplit(address).hostname in (HOST, FILES) else ""


def _word(files: Any) -> str:
    """The address of the Word file of a version, "" when there is none or more than one."""
    found = [str(f.get("url") or "") for f in files or () if isinstance(f, dict) and str(f.get("extension") or "").lower() in ("doc", "docx")]
    return _ours(found[0]) if len(found) == 1 else ""


def _file(address: str, passed: bool = False) -> File:
    status, body, headers, where = fetch(address, every=EVERY)
    file = File(where, body, headers.get(RETRIEVED_AT, now_iso()), passed) if status == 200 else None
    if file is None or not file.units:
        die(f"{HOST} gave no usable Word file at {where} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return file


# ---------------- a law through its versions ----------------


_OVER = re.compile(rf"(?:This|These|The) [^.]{{2,200}}? (?:was|were) (?:repealed|revoked) on (?P<day>{_LONG}) by .{{5,300}}", re.S)


@dataclass(frozen=True)
class Notice:
    text: str  # "" when it could not be read
    url: str

    def names(self, unit: Unit) -> bool:
        """Whether it can be about a provision: rather once too often than once too little."""
        if not self.text:
            return True
        text = re.sub(_LONG, " ", re.sub(r"[‐‑‒–—−]", "–", self.text))
        if unit.key == "act" or unit.key.startswith("sch") and re.search(r"\bSch", text) or not re.match(r"\d|sch", unit.key):
            return True
        if re.search(rf"(?<![\w.(]){re.escape(unit.key)}(?!\w)", text, re.I) or covers(_plain(re.sub(r"\([^()]*\)", "", text)), unit.key) == "yes":
            return True
        return any(re.search(rf"\b{m[1]}\b", text) for h in unit.place.split(" / ") if (m := re.match(r"((?:Part|Division|Chapter) [\dA-Z]+)\b", h)))


class Book(StateBook):
    site = Site(HOST)
    repealed = False
    over = ""  # the day of its end as a sentence beside the last version gives it

    def open_site(self) -> None:
        self.path = f"/in-force/{self.number}"
        page = _page(self.path)
        if page is None:
            self.path = f"/repealed-revoked/{self.number}"
            page = _page(self.path)
        if page is None:
            if _page(f"/as-made/{self.number}") is not None:
                die(f"{HOST} has {self.number} only as it was made, with no version in force. It changes other laws, or it has not commenced: read {SITE}/as-made/{self.number}", EXIT_UPSTREAM, tool=TOOL)
            die(f"{HOST} has no {self.number}. Find the number with `fazan search --in {self.code} WORDS`", EXIT_NOT_FOUND, tool=TOOL)
        law = page["law"]
        self.title = " ".join(str(law["title"]).split())
        details = law.get("details") or {}
        self.repealed = bool(details.get("status")) or not re.search(r"in[_ ]force", str(details.get("type")))
        self.docs: dict[str, tuple[str, str]] = {}  # first day -> (number of the version, its page)
        for row in law.get("versions") or ():
            start, number = str(row.get("date") or "").replace("-", "")[:8], str(row.get("version") or "")
            if not re.fullmatch(r"\d{8}", start) or not re.fullmatch(r"\d+[A-Z]*", number):
                die(f"{HOST} gives a version of {self.number} without its day or number: look at {self.page()}", EXIT_UPSTREAM, tool=TOOL)
            if start not in self.docs or _order(self.docs[start][0]) < _order(number):  # one of two for the same day was replaced on it
                self.docs[start] = (number, str(row.get("url") or f"{self.path}/{number}"))
        if not self.docs:
            die(f"{HOST} lists no version of {self.number} with a text: look at {self.page()}", EXIT_UPSTREAM, tool=TOOL)
        days = sorted(self.docs)
        if self.repealed:
            told = [r for r in _asked(f'uuid:"{law.get("nid")}"', "url,field_act_sr_status_date", 2) if _path(r).endswith(f"/{self.number.partition('/')[2]}")]
            self.ended = str(told[0].get("field_act_sr_status_date") or "").replace("-", "")[:8] if len(told) == 1 else ""
            if not re.fullmatch(r"\d{8}", self.ended) or self.ended < days[-1]:
                die(f"{HOST} does not say on which day {self.title} ended: look at {self.page()}", EXIT_UPSTREAM, tool=TOOL)
        self.versions = [Version(a, b) for a, b in zip(days, [*days[1:], self.ended])]

    @property
    def year(self) -> str:
        return found[0] if (found := re.search(r"\d{4}(?=(?:-\d)?$)", self.number)) else self.versions[0].start[:4]

    def page(self, version: Version | None = None) -> str:
        return SITE + (self.docs[version.start][1] if version and version.start in self.docs else self.path)

    def file(self, version: Version) -> StateFile | str:
        if version.start not in self.files:
            self.files[version.start] = self._load(version)
        return self.files[version.start]

    def _load(self, version: Version) -> StateFile | str:
        page = _page(self.docs[version.start][1])
        held = next((v for k, v in (page or {}).items() if k.startswith("in-force-") and isinstance(v, dict) and "version" in v), None)
        if held is None:
            die(f"{HOST} gave no files for the version of {_iso(version.start)}: look at {self.page(version)}", EXIT_UPSTREAM, tool=TOOL)
        address = _word(held.get("version"))
        if not address:
            return "the site has that version only as a PDF, or in several files, and these are not read here"
        read = _file(address)
        if read.day != version.start:
            return f"the file says {f'that it is the text of {_iso(read.day)}' if read.day else 'nothing about its day'}, and the list of the site says {_iso(version.start)}"
        read.facts |= {"first.valid.date": _iso(version.start), "title": self.title}
        read.notices = []
        for notice in _notices(str(held.get("notices") or "")):
            if over := _OVER.fullmatch(notice.text):
                self.ender, self.over = f"the site says: {notice.text.rstrip('.')}", _day(over["day"])
            else:
                read.notices.append(notice)
        for notice in read.notices:
            read.said.append(f"a notice stands beside it, {notice.url or self.page(version)}: {notice.text[:500] or 'it could not be read here'}")
        return read

    @cached_property
    def last(self) -> File | None:
        """The newest text, whose notes tell the most."""
        read = self.newest or (self.file(self.versions[-1]) if self.repealed else None)
        return read if isinstance(read, File) else None

    @cached_property
    def made(self) -> str:
        return self.last.made if self.last else next((f.made for f in self.read if f.made), "")

    def unproven(self, day: str) -> str:
        return ""

    def whole(self, day: str, units: tuple[Unit, ...] = (Unit("act", "The whole act", ""),)) -> Wording | tuple[Version, StateFile]:
        if self.ended and day == self.ended and not (self.last and self.over == day):
            return self._open(units, f"the site gives {_iso(day)} as the day on which the act ended, and not whether it was still in force on it")
        if day < self.versions[0].start and self.last and self.last.parts:
            days = [began(self.last.parts, u) for u in units] if units[0].key != "act" else [min((p.day for p in self.last.parts if p.day), default="")]
            if all(d and d > day for d in days):
                return self._bare(units, "not_yet_in_force", f"NOT YET IN FORCE on this date: the endnotes say that it {'has not commenced' if max(days) == NEVER else f'started on {max(days)}'}")
        return super().whole(day, units)

    def on(self, key: str, day: str, some: tuple[Unit, ...]) -> Wording:
        found = super().on(key, day, some)
        if found.version is None or found.state in ("unknown", "in_force"):  # words that are in force went through `held`
            return found
        if why := self._doubt(found.units[0], day, found.version):
            return self._open(found.units, why, found.version)
        return found

    def held(self, units: tuple[Unit, ...], day: str, version: Version) -> Wording:
        """The first day of a version is not that of each provision, so the endnotes have to say that these had commenced."""
        file = self.last or self.files[version.start]
        last = max((p.day or NEVER for p in file.parts), default="")
        for u in units:
            if why := self._doubt(u, day, version):
                return self._open(units, why, version)
            anew = [d for maker in file.fresh.get(u.key, ()) for x in file.by_key.get(u.key, ()) if (d := x.makers.get(maker))]
            if last and last <= day or any(d <= day for d in anew):
                continue
            if not file.parts:
                if not self.made or self.made > _years_before(day, SETTLED):
                    return self._open(units, "the endnotes do not say when the act commenced", version)
                continue
            start = began(file.parts, u)
            if start and start <= day:
                continue
            if start:
                return self._bare(units, "not_yet_in_force", f"NOT YET IN FORCE on this date: the file prints it, and its endnotes say that {'it has not commenced' if start == NEVER else f'it started on {start}'}", "", version)
            return self._open(units, "the act commenced in steps, and its endnotes leave open whether this provision had: read endnote 1", version)
        return Wording("in_force", units, f"text of the act since {version.start}", "", version)

    def _doubt(self, unit: Unit, day: str, version: Version) -> str:
        """Why the version of a day may not have the words of that day."""
        file = self.files.get(version.start)
        if not isinstance(file, File):
            return ""
        if unit.key in file.lost:
            return "the table of provisions of the file names it, and it was not found in the text"
        for notice in file.notices:
            if notice.names(unit):
                return f"a notice of the site about this version {'can be about this provision' if notice.text else 'could not be read here'}, and the text does not have what it says: {notice.url or self.page(version)}"
        if day > version.start and version.end and (gap := self._skipped(version)):
            return gap
        if self.last is None:
            return ""
        had = {m for u in file.by_key.get(unit.key, ()) for m in u.makers}
        for later in self.last.by_key.get(unit.key, ()):
            for maker in later.makers:
                start, law = self.last.latest.get((unit.key, maker), NEVER), self.last.laws.get(maker)
                # What was made and had commenced when the version was printed is in it, also when only a later note names it.
                if maker not in had and start <= day and law and (start > version.start or not law.assent or law.assent > version.start):
                    return f"{maker} ({law.title}) changed it, in force from {_iso(start)} at the latest, and the version of the day does not have that change"
        return ""

    def _skipped(self, version: Version) -> str:
        """Versions have numbers in a row. After a reprint the next ten begins: 067, 070."""
        after = next((n for start, (n, _) in sorted(self.docs.items()) if start == version.end), "")
        own, then = (int(re.match(r"\d+", n)[0]) if n else 0 for n in (self.docs[version.start][0], after))
        if not after or then <= own + 1 or then == (own // 10 + 1) * 10:
            return ""
        return f"the site does not list the versions between {self.docs[version.start][0]} and {after}, so the text can have changed before {_iso(version.end)}"

    def rules(self, key: str, makers: list[str], new: bool) -> tuple[Rules, dict[str, bool]]:
        out, gaps = super().rules(key, makers, new)
        for file in self.read:
            for keys, told in getattr(file, "left_out", ()):
                if key in keys:
                    gaps[f"an act changed this provision, and the change could not be worked into the text: {told}"] = False
        return out, gaps

    def as_made(self, maker: str) -> tuple[StateFile | None | str, str]:
        found = re.fullmatch(r"no-(\d+)-of-(\d{4})", maker)
        if not found:
            return "statutory rules that change others are not read here", f"{SITE}/as-made/statutory-rules"
        rows = _asked(f"type:act_as_made AND field_act_sr_number:{found[1]} AND legislation_year:{found[2]}", "title,url", 3)
        if len(rows) != 1 or not re.fullmatch(r"/as-made/acts/[a-z0-9-]+", _path(rows[0])):
            return None, f"{SITE}/as-made/acts"
        where = SITE + _path(rows[0])
        page = _page(_path(rows[0]))
        address = _word(page["law"].get("version")) if page else ""
        if not address:
            return "the site has it only as a PDF, or in several files", where
        file = _file(address, passed=True)
        file.facts["title"] = " ".join(str(rows[0].get("title") or "").split())
        return file, where

    def speaks(self, rule: Unit, made: StateFile) -> bool:
        """An act on many laws has rules that are not about this one."""
        name = re.split(r" (?:act|regulations|rules)\b", self.title.lower())[0]
        return name in " ".join((made.title, rule.place, rule.title, rule.plain)).lower()


def _notices(html: str) -> Iterator[Notice]:
    """The notices beside a version: a file for each, or words on the page."""
    if not html.strip():
        return
    doc = _law._html_doc(html.encode(), {"content-type": "text/html; charset=utf-8"})
    links = list(dict.fromkeys(a.get("href") or "" for a in doc.iter("a") if a.get("href"))) if doc is not None else []
    if not links:
        yield Notice(" ".join(doc.text_content().split()) if doc is not None else "", "")
        return
    for n, link in enumerate(links):
        address = _ours(link)
        if not address or n >= MAX_NOTICES:
            yield Notice("", address)
            continue
        status, body, _, _ = fetch(address, every=EVERY)
        yield Notice(_said(body) if status == 200 else "", address)


def _said(body: bytes) -> str:
    """All the words of a notice, "" when it cannot be read."""
    if body[:4] == b"%PDF":
        pages, problem = pdfium.read(body)
        return "" if problem or any(not p.text.strip() for p in pages) else " ".join(" ".join(p.text for p in pages).split())
    held = docx.paragraphs(body) if body[:2] == b"PK" else msdoc.paragraphs(body)
    return " ".join(words(p.text) for p in held)


# ---------------- search ----------------


def search(code: str, asked: list[str], limit: int) -> list[dict[str, str]]:
    """Laws by the words of their titles: those in force, and the repealed ones when none fits."""
    wanted = [w for w in asked if w.lower() not in ("and", "or", "not", "the", "of")]
    rows = _asked(" AND ".join(["type:(act_in_force OR sr_in_force)", *(f'title:"{w}"' for w in wanted)]), "title,url,type,field_act_sr_status", 200)
    for over in (False, True):
        out = []
        for r in rows:
            found = re.fullmatch(r"/(?:in-force|repealed-revoked)/((acts|statutory-rules)/[a-z0-9-]+)", _path(r))
            if not found or _path(r).startswith("/repealed") != over:
                continue
            title = " ".join(str(r.get("title") or "").split())
            out.append((found[2] != "acts", len(title), title, {"id": f"au-vic/{found[1]}", "title": title + (" (not in force: repealed)" if over else ""), "citation_url": SITE + _path(r)}))
        if out:
            return [row for *_, row in sorted(out, key=lambda r: r[:3])]
    die("No law of Victoria has all of these words in its title. Federal law: `fazan search --in au`", EXIT_NOT_FOUND, tool=TOOL)
