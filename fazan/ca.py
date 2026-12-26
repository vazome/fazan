"""Canadian federal acts and regulations from the files of the Department of Justice, `fazan law ca search|text|applicable`.

The department keeps one file for each act in its repository on GitHub, and writes it anew when the act changes: a commit is an
older file. The site for readers, laws-lois.justice.gc.ca, refuses programs and is never asked: it only serves as a link. The day
of a commit is no date of the law. Each element says since when it is in force and each file up to which day it is current;
what these dates leave open between two files is an open point. Provincial law and court rulings are not here.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import cached_property
import json
import re
from typing import Any
from urllib.parse import quote, unquote

from lxml import etree

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, now_iso, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note
from fazan.us import us_dates

TOOL = "law"
# Everything is read from these two addresses: this is why the records can call it official, whatever else GitHub holds.
REPOSITORY = "justicecanada/laws-lois-xml"
FILES = f"https://raw.githubusercontent.com/{REPOSITORY}/"
COMMITS = f"https://api.github.com/repos/{REPOSITORY}/commits"
SITE = "https://laws-lois.justice.gc.ca/"
CURRENT, EVERY = "lookup/lookup.xml", "lookup/lookupfull.xml"  # the acts in force, and all with the repealed ones
KEPT_S = 30 * 86400  # a file under the number of its commit never changes
MAX_PAGES = 5  # of the commits of a file, 100 each
MAX_COMING = 8  # coming changes told in a comparison
NOTE, OUR_NOTE = note("Justice Laws"), note("Fazan")
LIMITS = (
    "court rulings, provincial law and the changes of the last weeks are not shown here: the text goes on printing words that a court has struck down, without any mark, "
    "and the department brings its files up to date some weeks late. Say in the answer whether you looked for rulings and newer changes"
)
_LIMS = "{http://justice.gc.ca/lims}"
_INLINE = {
    "Emphasis", "Sub", "Sup", "XRefExternal", "XRefInternal", "DefinedTermEn", "DefinedTermFr", "DefinitionRef", "Language", "Repealed", "Leader", "LeaderRightJustified",
    "FormBlank", "LineBreak", "FormulaText", "FormulaTerm", "Label", "Separator", "Ins", "Del", "Fraction", "Numerator", "Denominator", "FootnoteRef", "Image", "AlternateText", "LongDescription",
}
_EDITORS = {"HistoricalNote", "Note", "MarginalNote", "Footnote"}  # marginal notes are no part of an act: Interpretation Act, s. 14
_REPEALED = re.compile(r"\[\s*(?:Repealed|Revoked|Abrogée?s?|Abrogation)\b[^\]]*\]", re.I)
_CITED = re.compile(r"\b(\d{4}), (?:c|ch)\. (\d+)|\b(?:SOR|DORS)[/-](\d+-\d+)|\b(?:SI|TR)[/-](\d+-\d+)")


def _day8(day: str | None) -> str:
    return day.replace("-", "") if day and re.fullmatch(r"\d{4}-\d\d-\d\d", day) else ""


def _iso(day: str) -> str:
    return _law._iso_date(day)


# ---------------- which act ----------------


@dataclass(frozen=True)
class Act:
    id: str  # ca/C-46, ca/SOR-2002-227, ca/CRC-870
    lang: str

    @property
    def regulation(self) -> bool:
        return not re.fullmatch(r"ca/[A-Z]-\d+(?:\.\d+)?", self.id)

    @property
    def name(self) -> str:
        """The name of its file: C-46, SOR-2002-227, DORS-2002-227, C.R.C.,_c._870."""
        kind, _, number = self.id.removeprefix("ca/").partition("-")
        if kind == "CRC":
            return f"C.R.C.,_{'c' if self.lang == 'en' else 'ch'}._{number}"
        return f"{ {'SOR': 'DORS', 'SI': 'TR'}.get(kind, kind) if self.lang == 'fr' else kind }-{number}"

    @property
    def place(self) -> str:
        return {"en": ("eng/acts", "eng/regulations"), "fr": ("fra/lois", "fra/reglements")}[self.lang][self.regulation]

    @property
    def path(self) -> str:
        return f"{self.place}/{self.name}.xml"

    def page(self, section: str = "") -> str:
        """The address for people."""
        return f"{SITE}{self.place}/{quote(self.name, safe=',')}/" + (f"{'section' if self.lang == 'en' else 'article'}-{quote(section)}.html" if section else "index.html")


def _numbered(told: str) -> str:
    """The number of an act or a regulation as its file or the list writes it, in the form used here."""
    found = recognise("ca/" + "".join(told.split()).replace("/", "-"))
    return found.id if found and found.source == "ca" else ""


def _named(a: argparse.Namespace) -> tuple[Act, str]:
    """(the act, the provision asked for)."""
    found = recognise(a.id)
    if found is None or found.source != "ca":
        die(f"{a.id!r} is not a number of a Canadian federal act or regulation: write ca/C-46, ca/SOR-2002-227 or ca/CRC-870. Find it with `fazan search --in ca WORDS`. Provincial law and the yearly amending acts are not covered", EXIT_USAGE, tool=TOOL)
    a.lang = a.lang or ("fr" if "/fra/" in a.id else "en")
    said = a.article or re.sub(r"^/(?:section|article)-(.+?)(?:-\d{8})?$", r"\1", unquote(found.provision))
    return Act(found.id, a.lang), " ".join(said.split())


# ---------------- asking GitHub ----------------


def _get(url: str, *, kept: bool = False, **how: Any) -> tuple[int, bytes, dict[str, str], str]:
    return cached_get(url, timeout=120.0, ttl_s=KEPT_S if kept else _law.FRESH_S, fixed=kept, min_interval_s=1.0, no_wait_429=True, tool=TOOL, **how)


def _xml(body: bytes) -> Any:
    try:
        return etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
    except (etree.XMLSyntaxError, ValueError):
        return None


def _commits(act: Act) -> list[tuple[str, str]]:
    """(day, commit) of every file of this act in the repository, oldest first."""
    out: list[tuple[str, str]] = []
    for page in range(1, MAX_PAGES + 1):
        status, body, headers, address = _get(COMMITS, params={"path": act.path, "per_page": 100, "page": page})
        if status in (403, 429):
            left = next((v for k, v in headers.items() if k.lower() == "x-ratelimit-remaining"), "")
            limit = left == "0" or b"rate limit" in body.lower()
            die("GitHub's limit is reached: it answers 60 questions an hour without a login, from one address. Try again in an hour" if limit else f"GitHub refused {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        try:
            rows = json.loads(body) if status == 200 else None
            found = [(_day8(r["commit"]["committer"]["date"][:10]), r["sha"]) for r in rows]
        except (ValueError, KeyError, TypeError):
            found = [("", "")]
        if not all(day and re.fullmatch(r"[0-9a-f]{40}", sha) for day, sha in found):
            die(f"GitHub gave no usable answer for {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        out += found
        if len(found) < 100:
            break
    else:
        die(f"{act.id} has more than {MAX_PAGES * 100} files in the repository, too many to read", EXIT_UPSTREAM, tool=TOOL)
    if not out:
        die(f"the Department of Justice has no file for {act.id}, now or since February 2021. Find the number with `fazan search --in ca WORDS`; provincial law and the yearly amending acts are not covered", EXIT_NOT_FOUND, tool=TOOL)
    return sorted(out[::-1], key=lambda c: c[0])


def _listed(path: str) -> Any:
    status, body, _, address = _get(f"{FILES}main/{path}")
    root = _xml(body) if status == 200 else None
    if root is None or root.tag != "Database" or root.find("Statutes/Statute") is None or root.find("Regulations/Regulation") is None:
        die(f"the list of acts at {address} could not be read (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return root


def _rows(root: Any, lang: str) -> list[tuple[str, str, str]]:
    """(number, title, day of the last consolidation) of every law in a list, in one language."""
    out = []
    for row in root.iterfind("*/*"):
        if row.findtext("Language") == lang and (number := _numbered(row.findtext("ChapterNumber") or row.findtext("AlphaNumber") or "")):
            out.append((number, " ".join((row.findtext("ShortTitle") or "").split()), row.findtext("LastConsolidationDate") or ""))
    return out


def _covered(act: Act) -> str:
    """The day up to which the department says that this act is brought up to date: a file is written anew only when the act changes.
    "" when no list names the act."""
    for path in (CURRENT, EVERY):
        for number, _, day in _rows(_listed(path), act.lang):
            if number == act.id and re.fullmatch(r"\d{8}", day):  # the day on which it was consolidated: current to the day before
                return (date.fromisoformat(_iso(day)) - timedelta(days=1)).strftime("%Y%m%d")
    return ""


# ---------------- the words of a provision ----------------


def _inline(e: Any) -> str:
    out = e.text or ""
    for child in e:
        out += _word(child, out[-1:]) + (child.tail or "")
    return out


def _word(e: Any, before: str) -> str:
    """The words of one element inside a line. A raised figure is written ^2, so that 10 to the power of 2 does not read 102."""
    if not isinstance(e.tag, str) or e.tag == "FootnoteRef" or e.tag in _EDITORS or e.get("in-force") == "no":
        return ""
    if e.tag == "Image":  # by its name, so that two dates with different pictures do not look the same
        return f" [IMAGE {re.split(r'[\\/]', e.get('source') or '')[-1]}: see the page] "
    if etree.QName(e).namespace and etree.QName(e).localname == "math":
        return f" [FORMULA {' '.join(' '.join(e.itertext()).split())}: see the page] "
    if e.tag in ("AlternateText", "LongDescription"):
        return ""
    if e.tag in ("Leader", "LeaderRightJustified", "FormBlank"):
        return " ... "
    words = _inline(e)
    if e.tag == "Sup":
        return "^" * bool(words.strip()) + words
    return words if e.tag in _INLINE and e.tag not in ("LineBreak", "Label", "FormulaTerm") else f" {words} "


def _lines(node: Any) -> tuple[list[str], list[str]]:
    """(the words of a provision line by line, what stands beside them and is not the law on this day)."""
    out: list[str] = []
    notes: list[str] = []
    held = ""

    def flush() -> None:
        nonlocal held
        if words := " ".join(held.split()):
            out.append(words)
        held = ""

    def walk(e: Any) -> None:
        nonlocal held
        held += e.text or ""
        for child in e:
            name = child.tag if isinstance(child.tag, str) else ""
            whole = "; ".join(" ".join("".join(x.itertext()).split()) for x in child) if name == "HistoricalNote" and len(child) else " ".join(" ".join(child.itertext()).split()) if name in _EDITORS or name and child.get("in-force") == "no" else ""
            if name and child.get("in-force") == "no":
                if whole:
                    notes.append(f"not in force on the day of this file: {whole}")
            elif name in _EDITORS:
                kind = {"HistoricalNote": "history", "MarginalNote": "marginal note", "Footnote": "footnote"}.get(name, "")
                if whole and not (name == "MarginalNote" and e is node):
                    notes.append(f"{kind}: {whole}" if kind else whole)
            elif name in _INLINE or name and etree.QName(child).localname == "math":
                held += _word(child, held[-1:])
            elif name == "row":
                flush()
                held += " | ".join(" ".join(" ".join(_lines(cell)[0]).split()) for cell in child)
                flush()
            elif name and not (name == "ScheduleFormHeading" and e is node):
                # The label and the words of a paragraph make one line.
                if not (name == "Text" and re.fullmatch(r"\s*\S{1,12}\s*", held)):
                    flush()
                walk(child)
                flush()
            held += child.tail or ""
        if e is node:
            flush()

    walk(node)
    return out, notes


@dataclass(frozen=True)
class Unit:
    """A section, a schedule or the preamble in one file."""

    node: Any = field(repr=False)
    label: str  # 347, 614 to 619, SCHEDULE 1.1
    kind: str  # section, schedule, or another part of the file

    @property
    def key(self) -> str:
        return _slug(self.label)

    def named(self, lang: str) -> str:
        return f"{'Section' if lang == 'en' else 'Article'} {self.label}" if self.kind == "section" else self.label

    @cached_property
    def title(self) -> str:
        if self.kind == "schedule":
            head = self.node.find("ScheduleFormHeading")
            return "" if head is None else " ".join(" ".join(" ".join(_inline(x).split()) for x in head.iter("TitleText", "OriginatingRef")).split())
        mark = self.node.find("MarginalNote")
        return "" if mark is None or self.kind != "section" else " ".join(" ".join(mark.itertext()).split())

    @cached_property
    def read(self) -> tuple[list[str], list[str]]:
        lines, notes = _lines(self.node)
        if self.kind == "section" and lines and self.node.find("Label") is not None:  # its number stands in the heading
            said = " ".join(_inline(self.node.find("Label")).split())
            lines = [x for x in [lines[0].removeprefix(said).strip(), *lines[1:]] if x]
        return lines, notes

    @property
    def plain(self) -> str:
        """To compare two dates; a footnote counts, a history does not."""
        return "\n".join([*self.read[0], *(n for n in self.read[1] if n.startswith("footnote"))])

    @cached_property
    def dates(self) -> list[str]:
        """Every day on which a part of it came into force. The section's own can stay old while a part inside has changed."""
        told = {_day8(e.get(f"{_LIMS}{name}")) for e in self.node.iter(etree.Element) for name in ("inforce-start-date", "lastAmendedDate")}
        return sorted(told - {""})

    @property
    def since(self) -> str:
        return self.dates[-1] if self.dates else ""

    @property
    def waiting(self) -> bool:
        """It stands among the sections of the act and is not in force."""
        return self.node.get("in-force") == "no"

    @property
    def repealed(self) -> bool:
        return bool(self.read[0]) and not _REPEALED.sub("", " ".join(self.read[0])).strip(" .")

    @cached_property
    def history(self) -> dict[str, str]:
        """What changed it, as the department lists it, with the day on which each change came into force."""
        rows = {" ".join("".join(e.itertext()).split()): _day8(e.get(f"{_LIMS}inforce-start-date")) for e in self.node.iter("HistoricalNoteSubItem")}
        rows |= {" ".join("".join(e.itertext()).split()): self._from(e) for e in self.node.iter("Repealed")}
        return rows

    def _from(self, e: Any) -> str:
        return next((day for x in (e, *e.iterancestors()) if (day := _day8(x.get(f"{_LIMS}inforce-start-date")))), "")


def _slug(label: str) -> str:
    return re.sub(r"[^\w.]+", "-", label).strip("-").lower()


def _number(said: str) -> str:
    """The key of a provision as people write it: "s. 347(1)" is 347, "Schedule I" is schedule-i. A paragraph gives its section."""
    if re.match(r"(?:schedule|annexe|form|formulaire|preamble|préambule|order|décret)\b", said, re.I):
        return _slug(said)
    number = re.sub(r"^(?:sections?|articles?|ss?\.|arts?\.|§+)\s*", "", said, flags=re.I)
    number = re.sub(r"(?:\s*\([^()]*\))+$", "", number)
    if not re.fullmatch(r"(?:[A-Z]{1,2}\.)?\d[\w.-]*(?: (?:to|and|à|et) \d[\w.]*)?", number, re.I):
        die(f'{said!r} is not a provision: write 347, 177.1, B.01.001 or "Schedule 1"', EXIT_USAGE, tool=TOOL)
    return _slug(number)


def _between(key: str, label: str) -> bool:
    """Whether a number falls under a joint heading such as "614 to 619" or "672.65 and 672.66"."""
    ends = re.fullmatch(r"([\d.]*?)(\d+) (to|and|à|et) \1(\d+)", label)
    if not ends or not (own := re.fullmatch(rf"{re.escape(ends[1])}(\d+)", key)):
        return False
    first, last, n = int(ends[2]), int(ends[4]), int(own[1])
    return first <= n <= last if ends[3] in ("to", "à") else n in (first, last)


class File:
    """An act as one file of the department shows it."""

    def __init__(self, act: Act, commit: str, committed: str, root: Any, url: str, body: bytes, retrieved: str) -> None:
        self.act, self.commit, self.committed, self.root, self.url, self.body, self.retrieved = act, commit, committed, root, url, body, retrieved
        self.current = _day8(root.get(f"{_LIMS}current-date"))  # the last day it speaks for

    @cached_property
    def title(self) -> str:
        told = self.root.find("Identification/ShortTitle")
        told = told if told is not None else self.root.find("Identification/LongTitle")
        return " ".join(" ".join(told.itertext()).split()) if told is not None else self.act.id

    @cached_property
    def made(self) -> str:
        """The day of royal assent or of registration; "" where the file has none, as for the revised statutes of 1985."""
        for d in self.root.xpath("Identification/BillHistory/Stages[@stage='assented-to']/Date | Identification/RegistrationDate/Date"):
            if all((d.findtext(part) or "").isdigit() for part in ("YYYY", "MM", "DD")):
                return f"{int(d.findtext('YYYY')):04d}{int(d.findtext('MM')):02d}{int(d.findtext('DD')):02d}"
        return ""

    @cached_property
    def over(self) -> tuple[str, str] | None:
        """(day, words) of the repeal of the whole act. The file goes on saying in-force="yes"."""
        e = self.root.find("Repealed")
        return None if e is None else (_day8(e.get(f"{_LIMS}inforce-start-date")), " ".join("".join(e.itertext()).split()))

    @cached_property
    def units(self) -> list[Unit]:
        """Everything that is law, in order. The coming and the transitional provisions stand in two schedules of their own, with
        the numbers of sections again: they are never read as the act."""
        out: list[Unit] = []
        for e in self.root:
            if e.tag in ("Introduction", "Order"):
                name = {"Introduction": ("Preamble", "Préambule"), "Order": ("Order", "Décret")}[e.tag][self.act.lang == "fr"]
                out.append(Unit(e, name, "part"))
            elif e.tag == "Schedule" and e.get("id") not in ("RelatedProvs", "NifProvs"):
                out.append(self._schedule(e, len(out)))
            elif e.tag == "Body":
                for x in e:
                    if x.tag == "Section" and x.find("Label") is not None:
                        out.append(Unit(x, " ".join(_inline(x.find("Label")).split()), "section"))
                    elif x.tag == "Schedule":
                        out.append(self._schedule(x, len(out)))
                    elif isinstance(x.tag, str) and x.tag not in ("Heading", *_EDITORS) and "".join(x.itertext()).strip():
                        out.append(Unit(x, f"Text {len(out) + 1}", "part"))
        return out

    def _schedule(self, e: Any, at: int) -> Unit:
        head = e.find("ScheduleFormHeading/Label")
        return Unit(e, (" ".join(_inline(head).split()) if head is not None else "") or f"{'Schedule' if self.act.lang == 'en' else 'Annexe'} without a number {at + 1}", "schedule")

    @cached_property
    def _by_key(self) -> dict[str, list[Unit]]:
        out: dict[str, list[Unit]] = {}
        for unit in self.units:
            out.setdefault(unit.key, []).append(unit)
        return out

    def find(self, key: str) -> list[Unit]:
        return self._by_key.get(key) or [u for u in self.units if u.kind == "section" and _between(key, u.label)]

    def beside(self, which: str) -> list[tuple[str, list[str], Any]]:
        """(citation, words, element) of the related provisions (RelatedProvs) or of the changes to come (NifProvs)."""
        out = []
        for e in self.root.iterfind(f"Schedule[@id='{which}']//RelatedOrNotInForce"):
            cite = " ".join("".join((h.itertext() if (h := e.find("Heading")) is not None else [])).split()).lstrip("— ")
            lines = [line for part in e if part.tag != "Heading" for line in _lines(part)[0]]
            out.append((cite, lines, e))
        return out


def _changed(later: File) -> list[str]:
    """The days in the list of recent changes of a file."""
    return sorted({_day8("".join(e.itertext()).strip()) for e in later.root.iter("AmendmentDate")} - {""})


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force, or unknown when the files leave it open
    printed: str
    plain: str = ""
    why: str = ""  # what is open
    unit: Unit | None = None
    file: File | None = None


class Book:
    """An act through the files of the department."""

    def __init__(self, act: Act) -> None:
        self.act = act
        self.commits = _commits(act)
        self.files: dict[int, File | None] = {}
        self.last = next((n for n in reversed(range(len(self.commits))) if self.file(n)), None)
        if self.last is None:
            die(f"none of the files of {act.id} could be read from GitHub; try again later", EXIT_UPSTREAM, tool=TOOL)
        self.newest = self.files[self.last]
        # A file that was taken out of the repository, or that no list names, speaks for its own days only.
        listed = _covered(act) if self.last == len(self.commits) - 1 else ""
        self.covered = max(self.newest.current, listed)
        self.dropped = not listed

    def file(self, n: int) -> File | None:
        """None: the commit took the file out."""
        if n not in self.files:
            committed, sha = self.commits[n]
            status, body, headers, address = _get(f"{FILES}{sha}/{quote(self.act.path)}", kept=True)
            if status == 404 and n:
                self.files[n] = None
                return None
            root = _xml(body) if status == 200 else None
            if root is None or root.tag not in ("Statute", "Regulation") or not _day8(root.get(f"{_LIMS}current-date")) or self._other(root):
                die(f"GitHub gave no usable file at {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
            self.files[n] = File(self.act, sha, committed, root, address, body, headers.get(RETRIEVED_AT, now_iso()))
        return self.files[n]

    def _other(self, root: Any) -> bool:
        told = root.findtext("Identification/Chapter/ConsolidatedNumber") or root.findtext("Identification/InstrumentNumber") or ""
        return _numbered(told) != self.act.id

    def at(self, day: str) -> tuple[File, File | None]:
        """(the first file that speaks for a day, the one before it). A file is written after the last day it speaks for, sometimes half a year."""
        n = next((n for n, (committed, _) in enumerate(self.commits) if committed >= day and n <= self.last), self.last)
        while n < self.last and ((held := self.file(n)) is None or held.current < day):
            n += 1
        before = next((f for m in reversed(range(n)) if (f := self.file(m))), None) if n else None
        return self.file(n) or self.newest, before

    def _find(self, held: File, key: str) -> Unit | None:
        found = held.find(key)
        if len(found) > 1:
            die(f"{self.act.id} has several provisions called {found[0].label}: read the whole act with `fazan law ca text {self.act.id}`, or look at {self.act.page()}", EXIT_USAGE, tool=TOOL)
        return found[0] if found else None

    def exists(self, key: str, days: list[str]) -> str:
        """The number and title of a provision as its newest file has it; ends the run when no file that was read has it."""
        read = [self.newest, *(f for day in days for f in self.at(day) if f)]
        for held in read:
            if unit := self._find(held, key):
                return unit.named(self.act.lang)
        if any(held.over and not held.units for held in read):  # the file of a repealed act can be empty: nobody can say what was in it
            return self._gone(key).named(self.act.lang)
        shown = ", ".join(sorted({_iso(f.current) for f in read}))
        die(f"{self.act.id} has no {key} in the files that speak for the days asked, current to {shown}: look at {self.act.page()}", EXIT_NOT_FOUND, tool=TOOL)

    def _gone(self, key: str) -> Unit:
        return Unit(self.newest.root, key, "section" if key[0].isdigit() else "part")

    def _bare(self, unit: Unit, state: str, mark: str, file: File, why: str = "", told: str = "") -> Wording:
        """A provision without words to quote."""
        head = heading(f"{unit.key} — {unit.named(self.act.lang)}" + (f": {unit.title}" if unit.title and state != "not_yet_in_force" else ""), [mark])
        return Wording(state, f"{head}\n{'[could not be read]' if state == 'unknown' else '[no words on this date]'}" + (f"\n{NOTE}{told}" if told else ""), state, why, unit, file)

    def _open(self, unit: Unit, file: File, why: str) -> Wording:
        return self._bare(unit, "unknown", "CHECK: the files leave open what it said on this date", file, f"{unit.named(self.act.lang)}: {why}. The page shows earlier versions to people: {self.act.page(unit.label if unit.kind == 'section' else '')}")

    def _words(self, unit: Unit, file: File, day: str) -> Wording:
        if unit.waiting:
            return self._bare(unit, "not_yet_in_force", "NOT YET IN FORCE on this date: enacted, and not started", file)
        if unit.repealed:
            return self._bare(unit, "not_in_force", f"NOT IN FORCE on this date: repealed, since {unit.since}", file, told=" ".join(unit.read[0]))
        lines, notes = unit.read
        if not lines:
            return self._bare(unit, "unknown", "CHECK: the file prints no words here", file, f"{unit.named(self.act.lang)}: the file prints no words")
        now = self.newest.find(unit.key)
        if len(now) == 1 and (later := [d for d in now[0].dates if unit.since < d <= day]) and file is not self.newest:
            return self._open(unit, file, f"a later file dates a change to {_iso(later[-1])}, and the file that speaks for {_iso(day)} does not have it: it can have been made for the past")
        head = heading(f"{unit.key} — {unit.named(self.act.lang)}" + (f": {unit.title}" if unit.title else ""), [f"in force since {unit.since}"])
        return Wording("in_force", "\n".join([head, *lines, *(NOTE + n for n in notes)]), unit.plain, "", unit, file)

    def on(self, key: str, day: str) -> Wording:
        """One provision on a day, as far as the files show it."""
        file, before = self.at(day)
        unit, old = self._find(file, key), self._find(before, key) if before else None
        now = self._find(self.newest, key)
        some = unit or old or now or (self._gone(key) if any(f and f.over and not f.units for f in (file, before, self.newest)) else None)
        if some is None:
            die(f"{self.act.id} has no {key} for {_iso(day)}: look at {self.act.page()}", EXIT_NOT_FOUND, tool=TOOL)
        if file.made and file.made > day:
            return self._bare(some, "not_yet_in_force", f"NOT YET IN FORCE on this date: the act was made on {file.made}", file)
        if file.over:
            ended, told = file.over
            if not ended:
                return self._open(some, file, f"the whole act is marked {told}, without a day")
            if ended <= day:
                return self._bare(some, "not_in_force", f"NOT IN FORCE on this date: the whole act was repealed, since {ended}", file, told=told)
        # The words began before this day and the file was made after it, or no change is known since.
        if unit and unit.waiting and (file.current >= day or file is self.newest):
            return self._words(unit, file, day)
        if unit and unit.since and unit.since <= day:
            return self._words(unit, file, day)
        # They began later: the file before it can show what stood there.
        starts = unit.dates[0] if unit and unit.dates else ""
        if before is None:
            if unit is None and now and now.dates and now.dates[0] > day:
                return self._bare(now, "not_yet_in_force", f"NOT YET IN FORCE on this date: in force from {now.dates[0]}", file)
            return self._open(some, file, f"it changed on {_iso(unit.since)}, and the department keeps no older file" if unit and unit.since else f"the first file, current to {_iso(file.current)}, says nothing of {_iso(day)}")
        changed = _changed(file)
        quiet = bool(changed) and changed[0] <= before.current and not any(before.current < d <= day for d in changed)  # no change of the act between the file before and this day
        if old is None:
            if starts > day and not unit.repealed:
                return self._bare(unit, "not_yet_in_force", f"NOT YET IN FORCE on this date: in force from {starts}", file)
            if unit is None and file.current <= day:
                return self._bare(some, "not_in_force", "NOT IN FORCE on this date: no longer in the act", file)
            if unit is None and now and now.dates and now.dates[0] > day:
                return self._bare(now, "not_yet_in_force", f"NOT YET IN FORCE on this date: in force from {now.dates[0]}", file)
            return self._open(some, file, f"it is in neither of the files current to {_iso(before.current)} and {_iso(file.current)} as it stood on {_iso(day)}")
        if unit is None and file.current <= day:
            return self._bare(old, "not_in_force", "NOT IN FORCE on this date: no longer in the act", file)
        if old.waiting:
            if starts > day:
                return self._bare(unit, "not_yet_in_force", f"NOT YET IN FORCE on this date: in force from {starts}", file)
            return self._open(some, file, f"it was not in force in the file current to {_iso(before.current)}, and when it started is not told")
        unseen = [d for d in (unit.dates if unit else []) if old.since < d <= day]
        whole = unit is not None and bool(unit.dates) and set(old.history) <= set(unit.history)
        if not old.since or old.since > day or unseen or not (quiet or whole):
            why = f"the file current to {_iso(before.current)} has older words, and the next one, current to {_iso(file.current)}, "
            return self._open(old, before, why + (f"tells of a change on {_iso(unseen[-1])} whose words it does not keep" if unseen else f"does not tell whether they still stood on {_iso(day)}"))
        return self._words(old, before, day)


# ---------------- the rules ----------------


def _cites(told: str) -> list[str]:
    """The acts and regulations named in a history: 2023-c-26, SOR-2020-91."""
    return [f"{m[1]}-c-{m[2]}" if m[1] else f"SOR-{m[3]}" if m[3] else f"SI-{m[4]}" for m in _CITED.finditer(told)]


def _names(words: str, key: str) -> bool:
    return bool(re.search(rf"(?<![\w.]){re.escape(key)}(?![\w-]|\.\d)", words, re.I))


def _years_before(day: str, years: int) -> str:
    return f"{int(day[:4]) - years}{day[4:]}".replace("0229", "0228")


def _rules(book: Book, key: str, units: list[Unit], first: str, last: str) -> tuple[dict[str, list[str]], list[str], list[str]]:
    """({who made the rules: their passages}, the changes near the case, days of a change without its act)."""
    since = _years_before(first, 3)
    history: dict[str, str] = {}
    for unit in units:
        history |= unit.history
    near = {told: day for told, day in history.items() if since < day <= last}
    makers = dict.fromkeys(cite for told in near for cite in _cites(told))
    # The first words of an act have no history: they came with the act itself.
    dated = {d for unit in units for d in unit.dates if first < d <= last and (unit.history or d != unit.dates[0])}
    unnamed = sorted(d for d in dated if d not in near.values())
    out: dict[str, list[str]] = {maker: [] for maker in makers}
    for n, (cite, lines, _) in enumerate(book.newest.beside("RelatedProvs"), 1):
        maker = next(iter(_cites(cite)), "")
        year = re.match(r"(?:SOR-|SI-)?(\d{4})", maker)
        if maker in makers or maker and year and year[1] >= since[:4] and _names(" ".join(lines), key):
            out.setdefault(maker, []).append("\n".join([heading(f"related-{n} — {cite}", []), *lines]))
    own = [
        u for u in book.newest.units
        if u.kind == "section" and u.node.get("type") in ("transitional", "CIF") and not u.waiting and not u.repealed and u.since and (since < u.since or _names(" ".join(u.read[0]), key)) and u.since <= last
    ]
    if own:
        out[book.act.id] = ["\n".join([heading(f"{u.key} — {u.named(book.act.lang)}" + (f": {u.title}" if u.title else ""), [f"in force since {u.since}"]), *u.read[0]]) for u in own]
    return out, list(makers), unnamed


def _dropped(book: Book) -> str:
    return f"the department no longer lists this law, and its last file is current to {_iso(book.newest.current)}: whether it is still in force is not told"


def _coming(book: Book, key: str) -> list[str]:
    """Changes to this provision that were enacted and are not in force."""
    out = []
    for cite, lines, e in book.newest.beside("NifProvs"):
        if any(_slug("".join(s.itertext())) == key for s in e.iterfind(".//AmendedText//Section/Label")) or _names(" ".join(lines), key):
            out.append(f"enacted and not in force on {_iso(book.newest.current)}, it can concern this provision: {cite}")
    return out[:MAX_COMING] + ([f"{len(out) - MAX_COMING} more changes to come may concern it: see the end of the act on {book.act.page()}"] if len(out) > MAX_COMING else [])


# ---------------- commands ----------------


def cmd_search(a: argparse.Namespace) -> None:
    asked = re.findall(r"\w+", a.query.lower())
    lang = a.lang or "en"

    def rows(path: str) -> list[tuple[tuple[Any, ...], str, str]]:
        out = []
        for number, title, _ in _rows(_listed(path), lang):
            words = re.findall(r"\w+", title.lower())
            if asked and all(any(w.startswith(q) for w in words) for q in asked):
                out.append(((Act(number, lang).regulation, sum(w not in words for w in asked), len(words), title), number, title))
        return sorted(out)

    found, over = rows(CURRENT), ""
    if not found:
        found, over = rows(EVERY), " (not among the laws in force)"
    if not found:
        die(f"No Canadian federal act or regulation has {a.query!r} in its title. Provincial law is not searched", EXIT_NOT_FOUND, tool=TOOL)
    for _, number, title in found[: a.limit]:
        emit({"id": number, "title": title + over, "citation_url": Act(number, lang).page()})


def cmd_text(a: argparse.Namespace) -> None:
    act, said = _named(a)
    dated = re.search(r"-(\d{8})\.html", a.id)  # the day in an address counts
    today = _law._today8()
    asked = _law._check_date8(a.as_of or (dated[1] if dated else None), "--as-of")
    if asked and asked > today:
        die(f"{_iso(asked)} is still to come: the files show past days only", EXIT_USAGE, tool=TOOL)
    book = Book(act)
    day = asked or min(today, book.covered)
    if said:
        key = _number(said)
        book.exists(key, [day])
        found = [book.on(key, day)]
        if found[0].state == "unknown":
            die(f"{act.id}, {_iso(day)}: {found[0].why}", EXIT_UPSTREAM, tool=TOOL)
    else:
        found = _whole(book, day)
    file = found[0].file or book.newest
    state = found[0].state if said else "in_force" if any(w.state == "in_force" for w in found) else found[0].state
    missing = None if day > book.covered else []
    gaps = [w.why for w in found if w.why] + ([_dropped(book)] if book.dropped else [])
    late = f"the files speak for days up to {_iso(book.covered)}; changes after it are not known here"
    for told in (*([late] if missing is None or not asked else []), *gaps[:5], *([f"{len(gaps) - 5} more provisions are marked CHECK"] if len(gaps) > 5 else []), *([] if state == "in_force" else [state.replace("_", " ").upper()]), LIMITS):
        info(f"WARNING: {act.id}: {told}", tool=TOOL)
    unit = found[0].unit if said else None
    page = act.page(unit.label if unit and unit.kind == "section" else "")
    head = [
        f"# {file.title}{f', {unit.named(act.lang)}' if unit else ''}", "", f"- **Act:** `{act.id}`", f"- **Citation URL:** {page}", f"- **Text of:** {_iso(day)}", f"- **File:** current to {_iso(file.current)}",
        f"- **Source:** {_law.CREDITS['ca']}", f"- **WARNING:** {LIMITS}", *([f"- **WARNING:** {late}"] if missing is None else []), *(f"- **WARNING:** {g}" for g in gaps[:20]),
    ]
    write_artifact(
        a.out,
        safe_filename(f"{act.id}{f'_{unit.key}' if unit else ''}{'_fr' if act.lang == 'fr' else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(w.printed for w in found)]) + "\n",
        kind="law",
        source_url=file.url,
        retrieved_at=file.retrieved,
        source_bytes=file.body,
        citation_url=page,
        version_or_as_of=day,
        extra={"id": act.id, "jurisdiction": "ca", "official": True, "article": unit.named(act.lang) if unit else None, "text_language": act.lang, "act_status": state, "gaps": [LIMITS, *gaps], "unmerged_changes": missing},
    )


def _whole(book: Book, day: str) -> list[Wording]:
    """The whole act on a day, each provision by its own dates."""
    file, before = book.at(day)
    units = [*file.units, *(u for u in (before.units if before and file.current > day else []) if not file.find(u.key))]
    if not units and file.over:
        units = [Unit(file.root.find("Repealed"), "Act" if book.act.lang == "en" else "Loi", "part")]
    if not units:
        die(f"{book.act.id} has no provisions in the file current to {_iso(file.current)}: look at {book.act.page()}", EXIT_UPSTREAM, tool=TOOL)
    out = []
    seen: dict[str, int] = {}
    for unit in units:
        seen[unit.key] = seen.get(unit.key, 0) + 1
        if len(file.find(unit.key)) < 2 and not (before and len(before.find(unit.key)) > 1) and len(book.newest.find(unit.key)) < 2 and unit.node.tag != "Repealed":
            out.append(book.on(unit.key, day))
            continue
        # Several of one name cannot be followed from file to file: only the dates in this one speak.
        own = Unit(unit.node, f"{unit.label} no. {seen[unit.key]}" if len(file.find(unit.key)) > 1 else unit.label, unit.kind)
        if file.made > day or file.over and file.over[0] and file.over[0] <= day:
            state, mark = ("not_yet_in_force", f"NOT YET IN FORCE on this date: the act was made on {file.made}") if file.made > day else ("not_in_force", f"NOT IN FORCE on this date: the whole act was repealed, since {file.over[0]}")
            out.append(book._bare(own, state, mark, file, told=file.over[1] if state == "not_in_force" else ""))
        elif own.node.tag != "Repealed" and (own.waiting or own.since and own.since <= day):
            out.append(book._words(own, file, day))
        else:
            out.append(book._open(own, file, "its words began later, and it cannot be followed to an older file"))
    return out


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    act, said = _named(a)
    if not said:
        die(f"which section? For example `fazan compare {act.id} 1` or `fazan compare {act.id} \"Schedule 1\"`", EXIT_USAGE, tool=TOOL)
    key = _number(said)
    book = Book(act)
    names = {day: [n for n, d in days.items() if d == day] for day in sorted(set(days.values()))}
    label = book.exists(key, list(names))
    gaps: dict[str, bool] = {LIMITS: False}
    found = {day: book.on(key, day) for day in names}
    body: list[str] = []
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
        if w.state == "unknown":
            gaps[w.why] = True
        if day > book.covered and names[day] != ["today"]:
            gaps[f"the files speak for days up to {_iso(book.covered)}: what {_iso(day)} says could not be read, and the words shown for it are the last ones known"] = True
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", words, ""]
    if book.dropped:
        gaps[_dropped(book)] = True
    first, last = min(days.values()), max(days.values())
    now = book.newest.find(key)
    units = [w.unit for w in found.values() if w.unit] + now
    rules, makers, unnamed = _rules(book, key, units, first, last)
    if unnamed:
        gaps[f"the file dates a change to {', '.join(map(_iso, unnamed))} and does not name the act that made it, so its transitional rules were not looked for"] = False
    read = [w for w in found.values() if w.state == "in_force"]
    if any(x.unit.since == y.unit.since and x.plain != y.plain for x in read for y in read):
        gaps["the words are not the same on every date, though the files give no day for a change: the editors can have corrected them"] = False
    texts = [passage.partition("\n")[2] for passages in rules.values() for passage in passages]
    later = applicable.starts_later(texts, first, "") or any(first < d for told in texts for d in us_dates(told))  # "January 1, 2024" in English
    notes = [f"the department says that the act is up to date to {_iso(book.covered)}; the file it wrote last is current to {_iso(book.newest.current)}"]
    notes += _coming(book, key)
    if makers:
        notes.append("general rules on repealed and replaced provisions: Interpretation Act, ca/I-21, sections 43 and 44")
    printed = [line for maker, passages in rules.items() if passages for line in (f"## {maker}: " + ("the act itself" if maker == act.id else "transitional and related provisions"), "", *("\n".join([p, ""]) for p in passages))]
    section = next((u.label for u in now or units if u.kind == "section"), "")
    source = next((w.file for w in reversed(found.values()) if w.file), book.newest)
    return applicable.Comparison(
        act=act.id,
        article=label,
        title=f"{book.newest.title}, {label}",
        body=[*body, RULES, "", *printed],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({(w.state, w.plain) for w in found.values()}) > 1 or later,
        changing_acts=[{"id": maker, "rules": len(passages)} for maker, passages in rules.items()],
        gaps=gaps,
        source_url=source.url,
        citation_url=act.page(section),
        notes=notes,
        recent=makers,
        own={"text_language": act.lang, "official": True},  # read from the repository of the department: see FILES
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("ca", help="Canadian federal acts and regulations from the files of the Department of Justice, compared by date from about 2021. No provincial law, no court rulings").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find an act or a regulation by the words of its title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--lang", choices=["en", "fr"], help="language of the titles (default: en)")
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A section, a schedule or a whole act, as it stood on a day")
    p.add_argument("id", help="ca/C-46, ca/SOR-2002-227, ca/CRC-870, or an address on laws-lois.justice.gc.ca")
    p.add_argument("--article", help='347, 177.1, B.01.001 or "Schedule 1"')
    p.add_argument("--as-of", help="YYYYMMDD (default: the last day for which the files speak)")
    p.add_argument("--lang", choices=["en", "fr"], help="default: the one of the address, or en; both bind equally")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the transitional provisions", comparison)
    p.add_argument("id")
    p.add_argument("--article")
    p.add_argument("--lang", choices=["en", "fr"], help="default: en, which `fazan compare` uses")
