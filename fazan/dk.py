"""Law of Denmark from Retsinformation, the legal information system of the state: `fazan law dk search|text|applicable`.

Denmark has no text of a law for every day. Now and then a law is printed again with its changes (lovbekendtgørelse, LBK: an edition here).
Between two editions the acts that change it stand apart. The site lists all of them in order, each act names the sections it changes, and
its last sections say when it starts. So the words of one section on one day are known in two cases: no change of it had started since the
edition before, whose words then held, or all changes of it had started by then, and the next edition has their words. Otherwise it is
told that they are not known, with the act that changed them. Editions from before about 2009 have no text that a program can read.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field, replace
from functools import cached_property
import json
import re
from typing import Any, Iterable

from lxml import etree

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, now_iso, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note
from fazan.starts import NEVER, Start, on_day, plus, wide

TOOL = "law"
SITE = "https://www.retsinformation.dk"
NOTE = note("Retsinformation")
PACE_S = 2.0
IMAGE = "[IMAGE: see the page]"
NO_WORDS = "[no words on this date]"
MAX_CHANGES = 20  # acts between two editions that are read for one question
LATE = 730  # days after which an act that the site calls historic is surely over: the mark can come before the end, when the act that repeals it is made
PRINTING = 30  # days within which an act was surely in the gazette after it was signed

_LETTER = r"\s?[a-zæøåA-ZÆØÅ](?![\wæøå])"  # older laws write § 23 A
_ONE = re.compile(rf"(\d+)({_LETTER})?")
_QUOTED = re.compile(r"»[^«]*«")
_CITED = re.compile(r"\bnr\.\s*(\d+)\s+af\s+\d{1,2}\.\s*[a-z]+\s+(\d{4})", re.I)
_BEGINS = re.compile(r"\btræder\b.*?\bi kraft\b|\bikrafttræde(?:n|lse|lsen|lsestidspunkt\w*)\b", re.I)
_BY_MINISTER = re.compile(r"\b(?:fastsætter|bestemmer|fastsættes|bestemmes)\b", re.I)
_AFTER_PRINTING = re.compile(r"\bdagen efter\b|\bstraks\b|\bved (?:bekendtgørelsen|offentliggørelsen)\b", re.I)
_ISLANDS = re.compile(r"Færøerne|Grønland")
_APPLIES = re.compile(r"\bi kraft\b|\bfinder\b.*\banvendelse\b|\bhar virkning\b|\bhidtil|\bikrafttræden\b", re.I | re.S)
_ALL_OVER = re.compile(r"\boveralt\b|\bflere steder\b|\bhele loven\b|\bloven i øvrigt\b", re.I)
_CHAPTER = re.compile(r"\bkapitel\s+(\d++|[ivxl]++)(\s[a-zæøå](?![\wæøå]))?+(?!\s*[-–,]|\s+(?:og|til)\s+\d)", re.I)
_NO_SECTION = re.compile(r"\bbilag|\btitel|\bfodnote|\boverskrift", re.I)
_WAITS = re.compile(r"ikrafttræd|\b(?:træde\w*|sættes) i kraft\b", re.I)
_GONE = re.compile(r"\(?(?:Ophæve[ts]|Bortfaldet|Udgået)\.?\)?\.?", re.I)
_LEFT_OUT = re.compile(r"\(?Udelades\.?\)?\.?", re.I)
_NOT_IN_IT = re.compile(r"\bikke\b[^.]{0,80}\b(?:indarbejde\w*|medtage\w*|indskreve\w*|optage\w*)|\bindarbejde\w*[^.]{0,60}\bikke\b", re.I)
_ENDS = re.compile(rf"\b(?:ophæves|bortfalder|udløber)\b[^.»]{{0,40}}?\b(?:den|pr\.)\s+({_law.DAY})|\b(?:gælder|virkning)\b[^.»]{{0,40}}?\b(?:indtil|til og med|til)\s+(?:den\s+)?({_law.DAY})", re.I)
_ENDS_WITH = re.compile(r"\b(?:ophæves|bortfalder|udløber|gælder|virkning)\b[^.»]{0,40}?\budgangen af\s+(?:([a-z]+)\s+)?(\d{4})\b", re.I)
_SKIPPED = {"Meta", "Hymne", "UnderskriftGruppe"}

Section = tuple[int, str]  # (2, "a") for § 2 a


def _tidy(text: str) -> str:
    return " ".join(re.sub("[\u200b\u00ad\ufeff]", "", text).split())


def _iso(day: str) -> str:
    return _law._iso_date(day)


def _section(number: str, letter: str) -> Section:
    return int(number), (letter or "").strip().lower()


def sections_in(text: str) -> tuple[set[Section], list[tuple[Section, Section]]]:
    """The sections that a text names, and the ranges. It rather finds too many: behind "§§" the numbers of paragraphs count too.
    A single "i" can be a letter or the word "in", so both are taken."""
    found: set[Section] = set()
    spans: list[tuple[Section, Section]] = []
    text = _QUOTED.sub(" ", text)
    for sign in re.finditer(r"§+", text):
        rest = text[sign.end() :]
        if sign[0] == "§":
            hits = [m] if (m := re.match(rf"\s*{_ONE.pattern}", rest)) else []
            while hits and (m := re.compile(rf"(?:\s*,|\s+og|\s+eller)\s*{_ONE.pattern}(?!\.)").match(rest, hits[-1].end())):  # "§ 4 og 5"
                hits.append(m)
            pairs = re.match(rf"\s*{_ONE.pattern}\s*[-–]\s*{_ONE.pattern}", rest)
        else:
            rest = re.split(r"§|[:;]|\b(?:ændres|ophæves|indsættes|affattes|udgår|træder|finder)\b", rest)[0]
            hits, pairs = list(_ONE.finditer(rest)), None
            spans += [(_section(*m.groups()[:2]), _section(*m.groups()[2:])) for m in re.finditer(rf"{_ONE.pattern}\s*(?:[-–]|til)\s*{_ONE.pattern}", rest)]
            spans += [((int(m[1]), m[2].lower()), (int(m[1]), m[3].lower())) for m in re.finditer(r"(\d+)\s?([a-zæøå])\s*[-–]\s*([a-zæøå])(?!\w)", rest, re.I)]  # "§§ 5 a-c"
        if pairs:
            spans.append((_section(*pairs.groups()[:2]), _section(*pairs.groups()[2:])))
        for m in hits:
            found.add(_section(m[1], m[2]))
            if (m[2] or "").strip().lower() == "i":
                found.add(_section(m[1], ""))
    return found, spans


def names(text: str, wanted: Section) -> bool:
    found, spans = sections_in(text)
    return wanted in found or any(a <= wanted <= b for a, b in spans)


# ---------------- the words of a document ----------------


@dataclass
class Unit:
    """A section, an annex, or a part of an act that changes another."""

    block: str
    label: str
    title: str = ""
    lines: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    chapter: str = ""  # "6a"
    span: tuple[Section, Section] | None = None  # (first, last): "§§ 49-53. (Udelades)" is one unit

    @property
    def plain(self) -> str:
        return "\n".join(self.lines)

    @property
    def gone(self) -> bool:
        return not self.lines or all(_GONE.fullmatch(line) for line in self.lines)

    @property
    def left_out(self) -> bool:
        return bool(self.lines) and all(_LEFT_OUT.fullmatch(re.sub(r"^Stk\. [\d -]+\. ?", "", line)) for line in self.lines)


def _words(node: Any) -> str:
    """The words of a line. The parts of one line stand in elements of their own, with the spaces they need."""
    return "".join((c.text or "") if c.tag == "Char" else IMAGE if _is_image(c) else _words(c) for c in node if isinstance(c.tag, str) and c.tag != "Nota")


def _is_image(node: Any) -> bool:
    return bool(re.search(r"billede|grafik|image|img|figur", str(node.tag), re.I))


def _fill(node: Any, unit: Unit) -> None:
    """Writes the lines below a node into a unit: a new line for each paragraph, point and row."""
    fresh = True

    def say(text: str, begin: bool) -> None:
        nonlocal fresh
        if not text:
            return
        if begin or fresh or not unit.lines:
            unit.lines.append(text)
        else:
            unit.lines[-1] += f" {text}"
        fresh = False

    def walk(at: Any) -> None:
        nonlocal fresh
        for child in at:
            if not isinstance(child.tag, str):
                continue
            if child.tag == "Nota":
                unit.notes.append(_tidy(" ".join(child.itertext())))
            elif _is_image(child):
                say(IMAGE, True)
            elif child.tag == "Explicatus":
                fresh = True
                say(_tidy("".join(child.itertext())), True)
            elif child.tag == "Linea":
                say(_tidy(_words(child)), False)
            elif re.fullmatch(r"(?:tr|row|r(?:ae|æ)kke|tabelr\w*)", child.tag, re.I):
                say(" | ".join(_tidy(" ".join(cell.itertext())) for cell in child), True)
                fresh = True
            else:
                if child.tag in ("Stk", "Indentatio", "Index", "Rubrica"):
                    fresh = True
                walk(child)
                if child.tag in ("Stk", "Indentatio", "Index", "Rubrica"):
                    fresh = True

    walk(node)


def _first(node: Any, tag: str) -> Any:
    return next((c for c in node if c.tag == tag), None)


def _unit(node: Any, prefix: str = "", told: str = "") -> Unit:
    """A section of an act."""
    sign = _first(node, "Explicatus")
    label = _tidy("".join(sign.itertext())).rstrip(".") if sign is not None else "§"
    found = list(_ONE.finditer(label))
    span = (_section(*found[0].groups()), _section(*found[-1].groups())) if found else None
    unit = Unit(prefix + "p" + "-".join(f"{m[1]}{(m[2] or '').strip().lower()}" for m in found), f"{told}{label}", span=span)
    _fill(node, unit)
    if unit.lines and sign is not None:
        unit.lines = [rest for rest in [_tidy(unit.lines[0].removeprefix(_tidy("".join(sign.itertext()))))] if rest] + unit.lines[1:]
    return unit


@dataclass
class Merged:
    """What an edition says of a change it holds: the act, the sections and the rules on the start."""

    act: str  # "2015/52"
    said: str
    touches: str  # "Lovændringen vedrører § 2 a", or "" when the edition does not tell
    unit: Unit

    def concerns(self, wanted: Section | None) -> bool:
        return not self.touches or wanted is None or names(self.touches, wanted)


@dataclass(frozen=True)
class Step:
    """One numbered change in an act that changes another."""

    number: str
    said: str  # "I § 11, stk. 1, ændres ... til: ..."
    fresh: str  # the new words, when they stand apart
    brings: frozenset[Section]

    def touches(self, wanted: Section | None, unit: Unit | None = None) -> bool:
        """`unit` is the section as the edition before has it, or None when that has no such section."""
        plain = _QUOTED.sub(" ", self.said)
        if wanted is None:  # an annex
            return "bilag" in plain.lower() or bool(_ALL_OVER.search(plain))
        if wanted in self.brings or names(self.said, wanted):
            return True
        if _ALL_OVER.search(plain):  # words that change wherever they stand
            words = [w[1:-1].strip().lower() for w in _QUOTED.findall(re.sub(r"\btil:?\s*»[^«]*«", " ", self.said))]
            return not words or unit is not None and any(w in unit.plain.lower() for w in words)
        if re.search(r"\b(?:kapit\w+|afsnit)\b", plain, re.I):
            return self._chapter_touches(plain, unit)
        return "§" not in plain and not _NO_SECTION.search(plain)

    def _chapter_touches(self, plain: str, unit: Unit | None) -> bool:
        if re.match(r"(?:I )?overskriften (?:til|for|før) kapitel\b", plain, re.I) or self.brings and re.match(r"(?:efter|før) kapitel\b[^§]*\bindsættes\b", plain, re.I):
            return False  # its heading, or new sections beside it
        named = {_chapter(m[1] + (m[2] or "")) for m in _CHAPTER.finditer(plain)}
        if len(named) != len(re.findall(r"\b(?:kapit\w+|afsnit)\b", plain, re.I)) or unit is None or not unit.chapter:
            return unit is not None or not re.search(r"\bophæves\b", plain)
        return unit.chapter in named


@dataclass
class Doc:
    """One document of the gazette."""

    number: str  # "2017/1002"
    kind: str
    title: str
    popular: str
    signed: str
    historic: str  # since when the site calls it historic, or "": for the last edition the law is over, but not always from that day
    id: str
    later: list[str]  # the acts that changed it later, by the head of the document
    opening: str
    units: list[Unit]
    merged: list[Merged]
    changes: list[tuple[str, str, list[Step]]]  # (section, its first words, its steps)
    ending: list[Unit]
    amending: list[Unit]  # the sections of `changes`, as they are printed
    url: str
    retrieved: str
    body: bytes

    @property
    def told(self) -> str:
        year, number = self.number.split("/")
        return f"{'lovbekendtgørelse' if self.kind.startswith('LBK') else 'lov'} nr. {number}/{year}"

    @property
    def page(self) -> str:
        return f"{SITE}/eli/lta/{self.number}"

    @cached_property
    def holds(self) -> set[str]:
        """The acts whose changes an edition holds, by its first sentence."""
        return set(_cited(self.opening.partition(". ")[0] if not _CITED.search(self.opening) else re.split(r"(?<=\d{4})\.\s", self.opening)[0]))

    @cached_property
    def lacks(self) -> tuple[list[str], bool]:
        """(acts whose changes the edition says it leaves out, whether it says so without naming one)."""
        said = [s for s in re.split(r"(?<=[a-zæøå)\d]{2})\.\s+(?=[A-ZÆØÅ])", self.opening) if _NOT_IN_IT.search(s)]
        acts = [a for s in said for a in _cited(s)]
        return acts, bool(said) and not acts

    def find(self, wanted: Section | None, block: str) -> Unit | None:
        if wanted is None:
            return next((u for u in self.units if u.block == block), None)
        return next((u for u in [*self.units, *self.amending] if u.span and u.span[0] <= wanted <= u.span[1]), None)


def _chapter(name: str) -> str:
    return re.sub(r"\s+", "", name).lower()


def _cited(text: str) -> list[str]:
    return list(dict.fromkeys(f"{year}/{int(number)}" for number, year in _CITED.findall(text)))


def _get(path: str) -> tuple[int, bytes, str, str]:
    url = f"{SITE}/{path}"
    status, body, headers, _ = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=PACE_S, tool=TOOL)
    return status, body, headers.get(RETRIEVED_AT, ""), url


def _broken(url: str, why: str) -> None:
    die(f"Retsinformation gave no usable answer for {url} ({why}); try again later, or open it in a browser. This does not say that the act does not exist", EXIT_UPSTREAM, tool=TOOL)


def _json(path: str) -> Any:
    status, body, _, url = _get(path)
    try:
        if status != 200:
            raise ValueError(f"HTTP {status}")
        return json.loads(body)
    except ValueError as exc:
        _broken(url, str(exc))


def read(number: str) -> Doc:
    status, body, when, url = _get(f"eli/lta/{number}/xml")
    if status == 404:
        die(f"Retsinformation has no act dk/{number}. Find it with `fazan search --in dk WORDS`", EXIT_NOT_FOUND, tool=TOOL)
    if status != 200:
        _broken(url, f"HTTP {status}")
    try:
        root = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True, remove_comments=True))
    except etree.XMLSyntaxError:
        _broken(url, "it is not whole")
    meta = root.find("Meta")
    say = lambda tag: _tidy(meta.findtext(tag) or "").replace("\\n", " ")  # noqa: E731
    if meta is None or f"{say('Year')}/{say('Number')}" != number or not re.fullmatch(r"\d{4}-\d\d-\d\d", say("DiesSigni")):
        _broken(url, "it is not the act asked for")
    # A20180171130 is no. 1711 of 2018. What stands behind the number is the kind of document.
    later = [f"{m[1]}/{int(m[2])}" for a in meta.findall("Ref_Accn") if (m := re.fullmatch(r"A(\d{4})(\d{5})\d\d", _tidy(a.text or "")))]
    if len(later) != len(meta.findall("Ref_Accn")):
        later.append("")  # a change that is not named by a number of the gazette
    mark = (say("DateOfHistoricMark").replace("-", "") or _law._today8()) if say("Status") == "Historic" else ""
    doc = Doc(number, say("DocumentType").partition("#")[0], say("DocumentTitle"), say("PopularTitle"), say("DiesSigni").replace("-", ""), mark, say("UniqueDocumentId"), later, "", [], [], [], [], [], url, when, body)
    content = root.find("DokumentIndhold")
    if content is not None:
        _read_content(content, doc)
    for n, annex in enumerate(root.iter("Bilag"), 1):
        unit = Unit(f"bilag{n}", f"Bilag {n}")
        _fill(annex, unit)
        doc.units.append(unit)
    return doc


def _read_content(content: Any, doc: Doc) -> None:
    opening = content.find("Indledning")
    doc.opening = _tidy(" ".join(_words(line) for line in opening.iter("Linea"))) if opening is not None else ""

    def walk(node: Any, title: str, chapter: str = "", above: tuple[str, ...] = ()) -> None:
        for child in node:
            if not isinstance(child.tag, str) or child.tag in _SKIPPED:
                continue
            if child.tag == "Rubrica":  # a note on a heading is about every section below it
                above += tuple(_tidy(" ".join(n.itertext())) for n in child.iter("Nota"))
            if child.tag == "Rubrica" and node.tag == "ParagrafGruppe":
                title = _tidy(" ".join(_words(line) for line in child.iter("Linea")))
            elif child.tag == "Paragraf":
                unit = _unit(child)
                unit.chapter = chapter
                unit.notes = [*above, *unit.notes]
                unit.title, title = title, ""  # the heading stands before the first section of its group only
                doc.units.append(unit)
            elif child.tag == "AendringCentreretParagraf":
                doc.changes.append(_change(child))
                doc.amending.append(_unit(child))
            elif child.tag == "IkraftCentreretParagraf":
                doc.ending.append(_unit(child, f"LOV-{doc.number.replace('/', '-')}-", f"{doc.told}, "))
            elif child.tag == "Ikraft":
                doc.merged += _merged(child)
            elif child.tag != "Bilag":
                walk(child, title, _chapter(child.get("localId") or "") if child.tag == "Kapitel" else chapter, above)

    walk(content, "")
    seen: dict[str, int] = {}
    for unit in doc.units:
        seen[unit.block] = seen.get(unit.block, 0) + 1
        if seen[unit.block] > 1:
            unit.block = f"{unit.block}-nr{seen[unit.block]}"


def _change(node: Any) -> tuple[str, str, list[Step]]:
    sign = _tidy(node.findtext("Explicatus") or "")
    lead = " ".join(_tidy(_words(line)) for part in node if part.tag == "Exitus" for line in part.iter("Linea"))
    steps = []
    for item in node.iter("AendringsNummer"):
        said = " ".join(_tidy(_words(line)) for d in item.iter("AendringDefinition") for line in d.iter("Linea"))
        fresh = Unit("", "")
        for action in item.iter("AendringAktion"):
            _fill(action, fresh)
        brings = frozenset(_section(m[1], m[2]) for p in item.iter("Paragraf") if (m := _ONE.search(_tidy(p.findtext("Explicatus") or ""))))
        steps.append(Step(_tidy(item.findtext("Explicatus") or ""), said, fresh.plain, brings))
    if not steps:  # a single change without a number, or a form that is not known here
        steps = [Step("", _tidy(" ".join(node.itertext())), "", frozenset())]
    return (m[1] + (m[2] or "").strip() if (m := _ONE.search(sign)) else ""), lead, steps


def _merged(node: Any) -> list[Merged]:
    """An edition ends with the rules on the start of each change that it holds."""
    head = " ".join(_tidy(_words(line)) for part in node if part.tag == "Exitus" for line in part if line.tag == "Linea")
    notes = [_tidy(" ".join(n.itertext())) for part in node if part.tag == "Exitus" for n in part.iter("Nota")]
    act = next(iter(_cited(head)), "")
    if not act:
        return []
    year, number = act.split("/")
    touches = " ".join(n for n in notes if re.search(r"vedrører|ændre[tr]|indsat|ophæve", n) and "§" in n)
    return [Merged(act, head, touches, _unit(p, f"LOV-{year}-{number}-", f"lov nr. {number}/{year}, ")) for p in node.iter("IkraftCentreretParagraf")]


# ---------------- when a change starts ----------------


def _sentences(units: Iterable[Unit]) -> list[str]:
    return [s for u in units for line in u.lines for s in re.split(r"(?<=[a-zæøå)\d]{2})\.\s+(?=[A-ZÆØÅ§])", line)]


def _of_others(sentence: str, mine: Section) -> bool:
    """A sentence on the start or end of other sections of the act only. One that names a section of the changed law can be about ours:
    "§ 79 a i lov om social service, som affattet ved denne lovs § 1, nr. 5, træder i kraft den 1. juli 2019"."""
    told = re.sub(r"\bjf\. dog\b.*", "", sentence)
    return "§" in re.split(r"\bi lov\b", told)[0] and not names(told, mine) and not re.search(r"\bi (?:lov\b|\w+lov(?:en)?\b)(?! nr\.)", told)


def ends_of(units: Iterable[Unit], signed: str, own: str = "", wanted: Section | None = None) -> list[str]:
    """The days on which an act says that it, or a part of it, ends again: "Loven ophæves den 1. juli 2021".

    `own` is its section that holds a change, `wanted` a section of the law itself: what is said of others only is left out."""
    mine = _section(*_ONE.fullmatch(own).groups()) if own and _ONE.fullmatch(own) else wanted
    out: list[str] = []
    for sentence in _sentences(units):
        if _ISLANDS.search(sentence) or mine and _of_others(sentence, mine):
            continue
        if wanted and not names(sentence, wanted) and not re.search(r"\bloven\b|\bdenne lov\b", sentence, re.I):
            continue  # "Tilladelsen bortfalder den ..." is a rule on something else
        said = [_law.dates_in(m[1] or m[2]) for m in _ENDS.finditer(sentence)]
        said += [[plus(first[0], months=1)] for m in _ENDS_WITH.finditer(sentence) if (first := _law.dates_in(f"1. {m[1] or 'december'} {m[2]}"))]  # "med udgangen af juni 2021"
        out += [d for days in said for d in days if d > signed]
    return sorted(set(out))


def start_of(units: Iterable[Unit], signed: str, own: str = "") -> Start:
    """When an act starts, by its last sections. `own` is its section that holds the change asked about: what is said of other sections only is left out.

    Several days make a span: the change had not started before the first of them and surely had on the last."""
    found: list[Start] = []
    mine = _section(*_ONE.fullmatch(own).groups()) if own and _ONE.fullmatch(own) else None
    for sentence in _sentences(units):
        if not _BEGINS.search(sentence) or _ISLANDS.search(sentence):
            continue
        days = _law.dates_in(sentence)
        if mine and _of_others(sentence, mine):
            continue
        if re.search(r"\b(?:før|inden|efter|indtil) (?:lovens|denne lovs) ikrafttræden", sentence) and not re.search(r"\btræder\b", sentence):
            continue  # about older cases, not about the start
        if _BY_MINISTER.search(sentence):
            found.append(Start(signed, NEVER))
        elif days and re.search(r"\btræder\b", sentence):
            found += [on_day(d) for d in days if d >= signed] or [Start(signed, plus(signed, PRINTING))]
        elif _AFTER_PRINTING.search(sentence):
            found.append(Start(signed, plus(signed, PRINTING)))
        elif re.search(r"\btræder\b", sentence):
            found.append(Start(signed, NEVER))
    return wide(found) if found else Start(signed, NEVER)


# ---------------- a law with its editions and changes ----------------


@dataclass(frozen=True)
class Item:
    """A row of the list that the site keeps of the editions and changes of a law."""

    number: str
    edition: bool
    first: bool  # the law as it was made
    signed: str
    faults: tuple[str, ...]


@dataclass(frozen=True)
class Touch:
    """A change of one section between two editions."""

    act: str
    section: str
    steps: tuple[Step, ...]
    start: Start
    doc: Doc
    altered: str = ""  # an act that changed the changing act itself
    ends: tuple[str, ...] = ()  # the days on which the change, or a part of it, ends again

    @property
    def told(self) -> str:
        where, did = (f"§ {self.section} of ", "changed it") if self.section else ("", "changed or repealed the law")
        if self.altered:
            when = f"and dk/{self.altered} changed that act later, so its words and its start are not read here"
        elif self.start.sure == NEVER:
            when = "and the act names no day for its start that a program can read"
        elif self.start.certain:
            when = f"from {_iso(self.start.earliest)}"
        else:
            when = f"with a start between {_iso(self.start.earliest)} and {_iso(self.start.sure)}"
        if self.ends:
            when += f", and says that this ends on {', '.join(map(_iso, self.ends))}"
        return f"{where}{self.doc.told} {did}, {when} ({self.doc.page})"


@dataclass
class Law:
    items: list[Item]
    docs: dict[str, Doc]

    @property
    def id(self) -> str:
        return f"dk/{self.items[0].number}"

    @cached_property
    def numbers(self) -> set[str]:
        return {i.number for i in self.items if i.edition}

    @property
    def newest(self) -> Doc:
        return self.doc(next(i.number for i in reversed(self.items) if i.edition))

    @property
    def title(self) -> str:
        doc = self.newest
        return f"{doc.title}{f' ({doc.popular})' if doc.popular and doc.popular not in doc.title else ''}"

    def doc(self, number: str) -> Doc:
        if number not in self.docs:
            self.docs[number] = read(number)
        return self.docs[number]

    def around(self, day: str) -> tuple[int | None, int | None]:
        """The places of the edition before a day and of the one after it."""
        places = [n for n, i in enumerate(self.items) if i.edition]
        before = [n for n in places if self.items[n].signed <= day]
        after = [n for n in places if self.items[n].signed > day]
        return before[-1] if before else None, after[0] if after else None

    def between(self, at: int, end: int | None) -> tuple[list[str], list[str]]:
        """(the acts that may have changed an edition before the next one, what keeps that list from being whole)."""
        edition = self.doc(self.items[at].number)
        acts = [i.number for i in self.items[at + 1 : end] if not i.edition] + edition.later
        faults = [f for i in self.items[at : end if end is None else end + 1] for f in i.faults]
        if end is not None:
            acts += sorted(self.doc(self.items[end].number).holds - edition.holds)
        left, vague = edition.lacks
        acts += left
        if vague:
            faults.append(f"{edition.told} says that it leaves out a change, without its number")
        if edition.holds:  # an older act that the edition does not name can still wait
            previous = max((n for n in range(at) if self.items[n].edition), default=0)
            acts += [i.number for i in self.items[previous:at] if not i.edition and i.number not in edition.holds]
        if "" in acts:
            faults.append("the site names a change that has no number in the gazette")
        return [a for a in dict.fromkeys(acts) if a and a not in self.numbers and (a in left or a not in edition.holds)], faults

    def touches(self, act: str, wanted: Section | None, unit: Unit | None = None, depth: int = 0) -> list[Touch]:
        doc = self.doc(act)
        begins = start_of([*doc.units, *doc.ending], doc.signed)
        out, listed = [], {i.number for i in self.items}
        for own, lead, steps in doc.changes:
            law = next(iter(_cited(lead)), "")
            direct = re.match(r"I (?:midlertidig )?lov nr\.", lead)
            if law in self.numbers:
                touching = tuple(s for s in steps if s.touches(wanted, unit))
            elif direct and law in listed and law != act and depth < 2:  # it changes an act that changed this law
                theirs = self._sections_of(law, wanted, unit, depth + 1)
                touching = tuple(s for s in steps if wanted is not None and names(s.said, wanted) or any(p is None or s.touches(p, Unit("", "")) for p in theirs))
            else:
                touching = None
            if touching is None:
                continue
            if touching:
                altered = self._altered(doc, own)
                start = Start(doc.signed, NEVER) if altered else start_of([*doc.units, *doc.ending], doc.signed, own)
                out.append(Touch(act, own, tuple(touching), start, doc, altered, tuple(ends_of([*doc.units, *doc.ending], doc.signed, own))))
            else:
                out.append(None)
        if not out:  # it repeals or changes this law in words of its own
            return [Touch(act, "", (), begins, doc)]
        return [t for t in out if t]

    def _sections_of(self, act: str, wanted: Section | None, unit: Unit | None, depth: int) -> list[Section | None]:
        """The sections of an act that touch this section. None: they are not known.

        For an act without text, an edition that holds its changes names them: "§ 14 i lov nr. 542 af 24. juni 2005"."""
        year, number = act.split("/")
        found = [t.section for t in self.touches(act, wanted, unit, depth)]
        if "" not in found:
            return [_section(*_ONE.fullmatch(own).groups()) for own in found]
        for doc in [d for d in self.docs.values() if act in d.holds]:
            if told := re.search(rf"(§+[^§]*?)\s+i lov nr\. {number} af \d+\. \w+ {year}\b", doc.opening):
                single, spans = sections_in(told[1])
                return [None] if spans else list(single)
        return [None]

    def _altered(self, doc: Doc, own: str) -> str:
        """The act that changed this section of a changing act, or its rules on the start, after it was made."""
        parts = [u.span[0] for u in [*doc.units, *doc.ending] if u.span and _BEGINS.search(u.plain)]
        parts += [_section(*_ONE.fullmatch(own).groups())] if _ONE.fullmatch(own) else []
        for act in doc.later:
            if not act:
                return doc.number
            mine = [steps for _, lead, steps in self.doc(act).changes if doc.number in _cited(lead)[:1]]
            if not mine or any(s.touches(p) for steps in mine for s in steps for p in parts):
                return act
        return ""


def _law_of(number: str) -> Law:
    doc = read(number)
    if doc.kind.startswith("LOV Æ"):
        die(f"dk/{number} only changes other laws: it can be read on {doc.page}. Name the law that it changes, or find that law with `fazan search --in dk WORDS`", EXIT_USAGE, tool=TOOL)
    rows = _json(f"api/document/{doc.id}/timeline")
    items: list[Item] = []
    held: set[str] = set()  # what stands in the list already: the site puts an act again behind an edition that leaves it out
    for row in rows if isinstance(rows, list) else []:
        found = re.fullmatch(r"/eli/lta/(\d{4}/\d+)", str(row.get("href")))
        day = re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", str(row.get("signatureDate")))
        if not found or not day:
            _broken(f"{SITE}/api/document/{doc.id}/timeline", "a line of the list of changes cannot be read")
        faults = [*row.get("errorsBeforeItem", []), *row.get("errorsAfterItem", []), *(["a document stands out of its order in the list of changes"] if row.get("isOutOfOrder") and found[1] not in held else [])]
        faults = [f for f in faults if "optræder derfor flere gange" not in f]  # an act that is listed twice is read once
        items.append(Item(found[1], str(row.get("documentType")).startswith("LBK") or bool(row.get("isMainLaw")), bool(row.get("isMainLaw")), "".join(reversed(day.groups())), tuple(map(_tidy, faults))))
        held.add(found[1])
    if number not in {i.number for i in items if i.edition}:
        _broken(f"{SITE}/api/document/{doc.id}/timeline", "the list of changes does not hold the act itself")
    items = items[next(n for n, i in enumerate(items) if i.edition) :]
    return Law([replace(items[0], faults=()), *items[1:]], {number: doc})  # what the site says before the first edition is about older ones


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force or unknown
    unit: Unit | None = None
    marks: tuple[str, ...] = ()
    doc: Doc | None = None
    unread: tuple[str, ...] = ()
    missing: tuple[Touch, ...] = ()  # changes that had, or may have, started and stand in no edition for the day
    seen: tuple[Touch, ...] = ()

    def printed(self, name: str) -> str:
        unit = self.unit or Unit(_block(name), name)
        return _print(unit, self.marks)

    @property
    def words(self) -> str:
        return self.unit.plain if self.unit else ""


def _print(unit: Unit, marks: Iterable[str]) -> str:
    return "\n".join([heading(f"{unit.block} — {unit.label}{f': {unit.title}' if unit.title else ''}", marks), *(unit.lines or [NO_WORDS]), *(NOTE + n for n in unit.notes)])


def _block(name: str) -> str:
    found = _ONE.search(name)
    return f"{'bilag' if name.lower().startswith('bilag') else 'p'}{found[1]}{(found[2] or '').strip()}" if found else "text"


def _own_start(edition: Doc, item: Item, wanted: Section | None, day: str) -> tuple[str, str, str]:
    """(state, mark, why it is not known) by what the law says about its own start. For a law in force the mark is the day it started, or ""."""
    first = [u for u in edition.units if re.search(r"\b(?:loven|denne lov)\b.*\btræder\b.*\bi kraft\b", u.plain, re.I | re.S)]
    if not first:
        return ("in_force", "", "") if not item.first else ("unknown", "CHECK: the start of the act could not be read", f"{edition.told} does not say when it starts in words that a program can read: {edition.page}")
    lines = [line for line in first[0].lines if _BEGINS.search(line) and not _ISLANDS.search(line)]
    general: list[str] = []
    special: list[str] = []
    for sentence in (s for line in lines for s in re.split(r"(?<=[a-zæøå)\d]{2})\.\s+(?=[A-ZÆØÅ§])", line)):
        if not re.search(r"\btræder\b", sentence):
            continue
        subject = re.sub(r"\bjf\. dog\b.*", "", re.sub(r"^Stk\. \d+\. ", "", sentence))
        if "§" not in subject:
            general.append(sentence)
        elif wanted and names(subject, wanted):
            special.append(sentence)
    said = special or general
    days = [d for s in said for d in _law.dates_in(s)]
    if days and day < min(days):
        return "not_yet_in_force", f"NOT YET IN FORCE on this date: {'it' if special else 'the act'} starts on {min(days)}", ""
    if days and day < max(days):
        return "unknown", "CHECK: the start of the act could not be read", f"by {edition.told} it starts in steps, between {_iso(min(days))} and {_iso(max(days))}: read {first[0].label} on {edition.page}"
    if item.first and not days and (any(_BY_MINISTER.search(s) for s in said) or not any(_AFTER_PRINTING.search(s) for s in said) or day < plus(edition.signed, PRINTING)):
        return "unknown", "CHECK: the start of the act could not be read", f"{edition.told} names no day for its start: read {first[0].label} on {edition.page}"
    return "in_force", max(days, default="") if item.first else "", ""


def wording(law: Law, name: str, day: str) -> Wording:
    """A section on a day. `name` is its label, as "§ 2 a"."""
    wanted = _section(*_ONE.search(name).groups()) if name.startswith("§") else None
    block = _block(name)
    at, end = law.around(day)
    if at is None:
        if law.items[0].first:
            return Wording("not_yet_in_force", None, (f"NOT YET IN FORCE on this date: the act was signed on {law.items[0].signed}",))
        return Wording("unknown", None, ("CHECK: no edition is this old",), None, (f"the list of Retsinformation begins with dk/{law.items[0].number}, signed on {_iso(law.items[0].signed)}, and says nothing of {_iso(day)}",))
    item = law.items[at]
    edition = law.doc(item.number)
    over = edition.historic if end is None else ""
    if over and day > plus(over, LATE):
        return Wording("not_in_force", None, (f"NOT IN FORCE on this date: Retsinformation calls the act historic since {over}",), edition)
    if not edition.units:
        return Wording("unknown", None, ("CHECK: the words of this date could not be read",), edition, (f"{edition.told} has no text on Retsinformation that a program can read: open {edition.page}",))
    state, mark, why = _own_start(edition, item, wanted, day)
    if state != "in_force":
        return Wording(state, edition.find(wanted, block), (mark,), edition, (why,) if why else ())

    unread = []
    if over:
        unread.append(f"the law is over, and Retsinformation calls it historic since {_iso(over)}, which is not always the day on which it ended: find the act that repealed it, from {edition.page}")
    acts, faults = law.between(at, end)
    unread += [f"the list of changes on Retsinformation may not be whole: {f}" for f in faults]
    if len(acts) > MAX_CHANGES:
        unread.append(f"{len(acts)} acts stand between two editions, more than are read here: look at the list on {edition.page}")
        acts = []
    unit = edition.find(wanted, block)
    # An edition can hold a change that had not started when it was printed.
    unread += [f"{edition.told} already holds a change of {m.act} that started on {_iso(d)}: {edition.page}" for m in edition.merged if m.concerns(wanted) for line in m.unit.lines if re.search(r"\btræder\b.*\bi kraft\b", line) and not _ISLANDS.search(line) for d in _law.dates_in(line) if d > day]
    found = tuple(t for act in acts for t in law.touches(act, wanted, unit))
    if found:  # "overalt i loven ændres »X«" can also change words that another of these acts brought
        brought = [line for t in found for s in t.steps for line in (*(q[1:-1] for q in _QUOTED.findall(s.said)), *s.fresh.splitlines())]
        found = tuple(t for act in acts for t in law.touches(act, wanted, replace(unit or Unit(block, name), lines=[*(unit.lines if unit else []), *brought])))
    started = tuple(t for t in found if t.start.earliest <= day)
    doc, begins, missing = edition, max(edition.signed, mark), ()
    if started:
        following = law.doc(law.items[end].number) if end is not None else None
        settled = following is not None and following.units and not following.lacks[1] and all(t.start.sure <= day and t.act in following.holds and t.act not in following.lacks[0] for t in found)
        # Words that end again are not those of the next edition, unless both days lie on the same side of the end.
        settled = settled and following is not None and all((e <= day) == (e <= following.signed) for t in found for e in t.ends)
        if settled and following is not None:
            doc, unit, begins = following, following.find(wanted, block), max(t.start.sure for t in found)
        else:
            missing = started
            unread += [t.told + (". No edition has its words yet" if following is None else ". The next edition holds a later change too, so it does not show the words of this date") for t in started]
    # An act can end by itself, or a part of it can: the site prints the words all the same.
    over_by = [(doc.told, e) for e in ends_of(doc.units, "", wanted=wanted)] + [(f"lov nr. {m.act.partition('/')[2]}/{m.act[:4]}", e) for m in doc.merged if m.concerns(wanted) for e in ends_of([m.unit], "")]
    unread += [f"{told} says that it, or a part of it, ends on {_iso(e)}, and the words printed are older: read its last sections, from {doc.page}" for told, e in dict.fromkeys(over_by) if doc.signed < e <= day]
    # An edition also prints words that have not started, with a note that says so.
    unread += [f"a note of {doc.told} speaks of the start of these words: {n[:400]}" for n in (unit.notes if unit else ()) if _WAITS.search(n)]
    if unit and unit.left_out:
        unread.append(f"{doc.told} leaves the words of {name} out (Udelades): find them in the law as it was made")
    if unit and IMAGE in unit.plain:
        unread.append(f"{name} holds pictures that were not read: look at {doc.page}")
    marks = ("CHECK: these may not be the words of this date",) if unread else ()
    if unit is None or unit.gone:
        told = "repealed" if unit else "the act has no such section on this date"
        return Wording("unknown" if unread else "not_in_force", unit, marks or (f"NOT IN FORCE on this date: {told}",), doc, tuple(unread), missing, found)
    return Wording("in_force", unit, (*marks, f"text of the act since {begins}"), doc, tuple(unread), missing, found)


def asked_name(article: str) -> str:
    """"§ 2a, stk. 3" as "§ 2 a", "bilag 1" as "Bilag 1"."""
    text = _tidy(article)
    if annex := re.fullmatch(r"bilag\s*(\d+)", text, re.I):
        return f"Bilag {annex[1]}"
    found = re.fullmatch(rf"(?:§\s*|p|paragraf\s+)?{_ONE.pattern}(?:[ ,]*(?:stk|nr|litra|pkt|\d+\. pkt)\b.*)?", text, re.I)
    if not found:
        die(f"{article!r} is not a section: write 2 a, \"§ 2 a\" or \"bilag 1\"", EXIT_USAGE, tool=TOOL)
    letter = (found[2] or "").strip().lower()
    return f"§ {found[1]}{f' {letter}' if letter else ''}"


def _absent(law: Law, name: str, found: Iterable[Wording]) -> None:
    """Ends the run when the law has no such section on any of the days, nor today."""
    found = list(found)
    if any(w.unit or w.unread for w in found) or not any(w.doc for w in found):
        return
    wanted = _section(*_ONE.search(name).groups()) if name.startswith("§") else None
    if law.newest.find(wanted, _block(name)):
        return
    die(f"{law.id} ({law.title}) has no {name} on these dates: look at {law.newest.page}", EXIT_NOT_FOUND, tool=TOOL)


# ---------------- comparison ----------------


def _instruction(t: Touch) -> list[Unit]:
    """What an act that no edition holds yet says about the section."""
    base = f"LOV-{t.act.replace('/', '-')}-p{t.section or '0'}"
    return [Unit(f"{base}-nr{s.number.rstrip('.') or n}", f"{t.doc.told}, § {t.section}, nr. {s.number.rstrip('.') or n}", "", [s.said, *s.fresh.splitlines()]) for n, s in enumerate(t.steps, 1)]


def _speaks(units: Iterable[Unit]) -> list[Unit]:
    """The sections that say when a change starts and for which cases, without those on Greenland and the Faroe Islands alone."""
    return [u for u in units if any(_APPLIES.search(line) and not _ISLANDS.search(line) for line in u.lines)]


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    law = _request(a)
    if not a.article:
        die(f"which section? For example `fazan compare {law.id} \"§ 1\"`", EXIT_USAGE, tool=TOOL)
    name = asked_name(a.article)
    wanted = _section(*_ONE.search(name).groups()) if name.startswith("§") else None
    found = {day: wording(law, name, day) for day in sorted(set(days.values()))}
    _absent(law, name, found.values())
    first, last = min(found), max(found)
    printed: dict[str, list[str]] = {}
    for day, w in found.items():
        printed.setdefault(w.printed(name), []).append(day)
    body: list[str] = []
    for words, same in printed.items():
        body += [*(f"{SECTION}{day} ({event})" for day in same for event, d in days.items() if d == day), "", words, ""]
    gaps: dict[str, bool] = {f"{_iso(day)}: {why}": True for day, w in found.items() for why in w.unread}

    recent = str(int(first) - applicable.RECENT)
    rules: dict[str, list[Unit]] = {}
    missing = {(t.act, t.section): t for w in found.values() for t in w.missing}
    for w in found.values():
        for t in w.seen:
            if recent < t.doc.signed <= last and t.act not in rules:
                rules[t.act] = [*(u for m in missing.values() if m.act == t.act for u in _instruction(m)), *_speaks([*t.doc.ending, *(u for u in t.doc.units if _BEGINS.search(u.plain))])]
    for doc in {w.doc.number: w.doc for w in reversed(found.values()) if w.doc}.values():
        for m in doc.merged:
            if m.act not in {t.act for w in found.values() for t in w.seen} and m.concerns(wanted) and recent[:4] <= m.act[:4] and _speaks([m.unit]) and m.unit not in rules.get(m.act, []) and m.unit.block not in {u.block for u in rules.get(m.act, [])}:
                rules.setdefault(m.act, []).append(m.unit)
    newest = next((w.doc for w in reversed(found.values()) if w.doc and w.doc.units), None)
    if newest and law.items[0].first and law.items[0].signed > recent:
        rules[law.items[0].number] = [u for u in _speaks(newest.units) if _BEGINS.search(u.plain) and u.label != name]
    for act in [act for act, units in rules.items() if not units]:
        gaps[f"dk/{act}, which changed the section, shows no rule on its start or on older cases that a program can read: {SITE}/eli/lta/{act}"] = False
    if len({(w.state, w.words) for w in found.values()}) > 1 and not any(w.unread for w in found.values()):
        # Changes from between other editions than the two around a date: their rules stand at the end of the edition that holds them.
        skipped = [i.number for i in law.items if i.edition and first < i.signed <= last and i.number not in law.docs]
        if skipped:
            gaps[f"these editions lie between the dates and were not read for their rules: {', '.join(f'dk/{n}' for n in skipped)}"] = False
    later = any(first < d for units in rules.values() for u in units for d in applicable.rule_dates(" ".join(u.lines)) if not _ISLANDS.search(u.plain))
    shown = next((w.unit for w in reversed(found.values()) if w.unit), None) or Unit(_block(name), name)
    at_end = found[last].doc or law.newest
    return applicable.Comparison(
        act=law.id,
        article=shown.label,
        title=f"{law.title}, {shown.label}",
        body=[*body, RULES, "", *(line for act, units in rules.items() if units for line in (f"## dk/{act}: nr. {act.partition('/')[2]} of {act[:4]}", "", *(part for u in units for part in (_print(u, []), ""))))],
        act_status={event: found[day].state for event, day in days.items()},
        differs=len({(w.state, w.words) for w in found.values()}) > 1 or later,
        changing_acts=[{"id": f"dk/{act}", "rules": len(units)} for act, units in rules.items() if units],
        gaps=gaps,
        source_url=at_end.url,
        citation_url=at_end.page,
        recent=[f"dk/{act}" for act, units in rules.items() if units and act != law.items[0].number],
        own={"official": True},
    )


# ---------------- commands ----------------


def _request(a: argparse.Namespace) -> Law:
    named = recognise(a.id)
    if named is None or named.source != "dk":
        die(f"{a.id!r} is not an act of Denmark: write dk/ with its year and number in Lovtidende A, such as dk/2017/1002. Find it with `fazan search --in dk WORDS`", EXIT_USAGE, tool=TOOL)
    return _law_of(named.id.partition("/")[2])


def find_laws(query: str) -> list[dict[str, str]]:
    """Laws and their editions by words, as the site ranks them: those in force first."""
    words = " ".join(re.findall(r"[\w§.-]+", query))
    if not words:
        return []
    params = {"dt": ["10", "30"], "t": words}  # the kinds: a law, and a law printed again with its changes
    status, body, _, url = cached_get(f"{SITE}/api/documentsearch", params=params, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=PACE_S, tool=TOOL)
    try:
        found = json.loads(body) if status == 200 else {}
        rows = found["documents"]
        if found.get("isError"):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        _broken(url, f"HTTP {status}, no list of results")
    out, old = [], {}
    for row in rows:
        link = re.fullmatch(r"/eli/lta/(\d{4}/\d+)", str(row.get("retsinfoLink")))
        if not link:
            continue
        popular = _tidy(row.get("popularTitle") or "")
        told = _tidy(row.get("title") or "").replace("\\n", " ")
        out.append({
            "id": f"dk/{link[1]}", "title": f"{told}{f' ({popular})' if popular and popular not in told else ''}, {_tidy(row.get('shortName') or '')}", "citation_url": f"{SITE}/eli/lta/{link[1]}",
        })
        old[f"dk/{link[1]}"] = bool(row.get("isHistoryFlag"))
        if row.get("isHistoryFlag"):  # the site marks an edition so as soon as there is a newer one, also when the law goes on
            out[-1]["title"] += " [replaced by a later edition, or over]"
    return sorted(out, key=lambda r: old[r["id"]])


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"No Danish law was found for {a.query!r}", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def cmd_text(a: argparse.Namespace) -> None:
    law = _request(a)
    day = _law._check_date8(a.as_of, "--as-of") or _law._today8()
    if a.article:
        name = asked_name(a.article)
        found = [(name, wording(law, name, day))]
        _absent(law, name, [found[0][1]])
        state = found[0][1].state
    else:
        at, end = law.around(day)
        if at is None:
            die(f"{law.id}: Retsinformation has no text of it for {_iso(day)}: its list begins on {_iso(law.items[0].signed)}", EXIT_NOT_FOUND, tool=TOOL)
        units = {u.label: u for n in (at, end) if n is not None for u in [*law.doc(law.items[n].number).units, *law.doc(law.items[n].number).amending]}
        if not units:
            die(f"{law.id}: {law.doc(law.items[at].number).told} has no text that a program can read: open {law.doc(law.items[at].number).page}", EXIT_UPSTREAM, tool=TOOL)
        names_ = [label if label.startswith(("§ ", "Bilag")) else f"§ {_ONE.search(label)[0]}" for label in units if _ONE.search(label)]
        order = lambda n: (n.startswith("Bilag"), _section(*_ONE.search(n).groups()))  # noqa: E731
        found = [(n, wording(law, n, day)) for n in sorted(dict.fromkeys(names_), key=order)]
        # A section of the next edition that did not exist yet is no part of the act on that day.
        found = [(n, w) for n, w in found if w.unit or w.unread]
        states = {w.state for _, w in found}
        state = "in_force" if "in_force" in states else next(iter(states), "unknown")
        if state in ("not_yet_in_force", "not_in_force") or not found:
            die(f"{law.id}: {next((w.marks[0] for _, w in found if w.marks), 'NOT IN FORCE on this date')}. See {law.newest.page}", EXIT_NOT_FOUND, tool=TOOL)
    gaps = list(dict.fromkeys(why if a.article else f"{n}: {why}" for n, w in found for why in w.unread))
    missing = list(dict.fromkeys(t.told if a.article else f"{n}: {t.told}" for n, w in found for t in w.missing))
    doc = next((w.doc for _, w in found if w.doc), None)
    label = (found[0][1].unit or Unit("", found[0][0])).label if a.article else ""
    for told in (*gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {law.id}: {told}", tool=TOOL)
    title = f"{law.title}{f', {label}' if label else ''}"
    page = doc.page if doc else law.newest.page
    head = [f"# {title}", "", f"- **Act:** `{law.id}`", f"- **Citation URL:** {page}", f"- **Text of:** {_iso(day)}", f"- **Source:** {_law.CREDITS['dk']}", *(f"- **WARNING:** {g}" for g in gaps)]
    write_artifact(
        a.out,
        safe_filename(f"{law.id}{f'_{_block(found[0][0])}' if a.article else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(w.printed(n) for n, w in found)]) + "\n",
        kind="law",
        source_url=doc.url if doc else law.newest.url,
        retrieved_at=doc.retrieved if doc else now_iso(),
        source_bytes=doc.body if doc else None,
        citation_url=page,
        version_or_as_of=day,
        extra={"id": law.id, "jurisdiction": "dk", "official": True, "article": label or None, "act_status": state, "gaps": gaps, "unmerged_changes": missing},
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("dk", help="Law of Denmark from Retsinformation: a section as it stood on a day, where its editions and changes prove it").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by words, such as the name people use for it")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A section, or a whole law, as it stood on a day")
    p.add_argument("id", help="dk/2017/1002, the number of any edition of the law, or its address on retsinformation.dk")
    p.add_argument("--article", help='"2 a", "§ 2 a" or "bilag 1"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the rules of the acts that changed the section", comparison)
    p.add_argument("id")
    p.add_argument("--article")
