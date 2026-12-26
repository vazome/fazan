"""Estonian law from Riigi Teataja, the official gazette (CC BY-SA 4.0): `fazan law ee search|text|applicable`.

The gazette itself publishes the consolidated texts, so they are the law. Each version of an act is a document with a number
of its own and its first and last day; a second number, which no address takes, ties the versions together. Only the two
calls that the publisher describes for programs are used: the search by title, and the text of one document.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import dataclass, field, replace
from functools import cached_property
import hashlib
import json
import re
from typing import Any, Iterable

from lxml import etree, html

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note
from fazan.quotes import flat

TOOL = "law"
SITE = "https://www.riigiteataja.ee"
SEARCH = f"{SITE}/api/oigusakt_otsing/1/otsi"
NAME = "Riigi Teataja"
NOTE = note(NAME)
IMAGE = "[IMAGE: see the page]"
SIGN = "[SIGN: see the page]"
FILE = "[ATTACHED FILE: see the page]"
COMPLETE_SINCE = "20020601"  # since then every version is published; older ones are not there
PAGE = 500  # the most hits the search gives at once
MAX_PAGES = 4
MAX_ACTS = 6  # amending acts read for the rules of one comparison
MAX_RULES = 12  # provisions printed from one act
_RAISED, _LOWERED = (str.maketrans("0123456789+-", signs) for signs in ("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "₀₁₂₃₄₅₆₇₈₉₊₋"))
_PLAIN = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
_NUMBER = r"\d+[⁰¹²³⁴⁵⁶⁷⁸⁹]*"


# ---------------- the words of a document ----------------


def _name(node: Any) -> str:
    return etree.QName(node).localname if isinstance(node.tag, str) else ""


def _child(node: Any, name: str) -> Any:
    return next((c for c in node if _name(c) == name), None)


def _tidy(text: str) -> str:
    return " ".join(text.split())


_BREAK = "\x01"  # where the page begins a new line; the line breaks of the file mean nothing
_NOTES = {"muutmismarge", "veaparandus", "normtehnmarkus"}
_BLOCKS = {"p", "div", "table", "tr", "li", "ul", "ol", "br", "hr", "h1", "h2", "h3", "h4", "h5", "h6"}
_EMPTY_IS_NOTHING = {"tavatekst", "sisuTekst", "kuvatavNr", "kuvatavTekst", "viide", "viideURID", "viideURI", "HTMLKonteiner", "loige", "p", "b", "i", "u", "em", "strong", "span", "font", "a", "td", "th", "tr", "col", "colgroup", "tbody", "thead", "table", "div", "sup", "sub"}


def _inline(node: Any) -> str:
    """The words of an element, with a line break where the page begins a new line. The notes of the editors are left out."""
    name = _name(node)
    if not name or name in _NOTES or name == "viideURID":
        return ""
    if name in ("HTMLKonteiner", "kuvatavNr", "kuvatavTekst") and not len(node):  # HTML, or a raised number, written as text
        return _html(node.text or "")
    if name in ("img", "pilt", "fail"):
        return FILE if name == "fail" else IMAGE
    if name in ("reavahetus", "br", "hr"):
        return _BREAK if name != "reavahetus" else " "
    if not len(node) and not (node.text or "").strip() and name not in _EMPTY_IS_NOTHING and not name.endswith(("Nr", "Pealkiri")):
        return SIGN  # an empty element that is not known here would be a word lost
    layout = name in ("sisuTekst", "preambul", "viide", "loige", "alampunkt")  # white space between their parts is only the layout of the file
    parts, before = [node.text or "" if (node.text or "").strip() or not layout else ""], ""
    for child in node:
        words = _inline(child)
        if before == _name(child) == "tavatekst" and not re.match(r"\s*[,.;:)]", words):
            parts.append(" ")
        parts.append(words)
        parts.append(child.tail or "" if (child.tail or "").strip() or not layout else "")
        before = _name(child)
    inside = "".join(parts)
    if name in ("sup", "sub"):
        return inside.strip().translate(_RAISED if name == "sup" else _LOWERED)  # "§ 14¹" must not become § 141
    if name in ("td", "th"):
        return f"{_tidy(inside.replace(_BREAK, ' '))} | "
    if name == "tr":
        return f"{_BREAK}{_tidy(inside).removesuffix('|').rstrip()}{_BREAK}"
    return f"{_BREAK}{inside}{_BREAK}" if name in _BLOCKS else inside


def _html(text: str) -> str:
    if "<" not in text and "&" not in text:
        return text
    return _inline(html.fragment_fromstring(text, create_parent="span"))


def _lines_of(node: Any) -> list[str]:
    return [line for part in _inline(node).split(_BREAK) if (line := _tidy(part))]


def _words(node: Any) -> str:
    return "" if node is None else " ".join(_lines_of(node))


def _day(text: str | None) -> str:
    """"2018-06-30+03:00" is a day in Estonia: the zone changes nothing."""
    found = re.match(r"\s*(\d{4})-(\d\d)-(\d\d)", text or "")
    return "".join(found.groups()) if found else ""


def _dotted(day: str) -> str:
    return f"{day[6:]}.{day[4:6]}.{day[:4]}"


@dataclass(frozen=True)
class Change:
    """What the editors note beside a text: the act that wrote it, or ended it, and since when."""

    act: str  # the number of the amending act, "" when none is given
    begins: str
    text: str
    ended: bool


def _change(node: Any) -> Change:
    out, act, begins = [], "", ""
    for part in node:
        name = _name(part)
        if name == "avaldamismarge":
            get = lambda key: _words(_child(part, key))  # noqa: E731, B023
            act = get("aktViide") or act
            issue = f", {_dotted(_day(get('avaldamineKuupaev')))}, {get('RTartikkel')}" if get("avaldamineKuupaev") else f" {', '.join(filter(None, (get('RTaasta'), get('RTnr'), get('RTartikkel'))))}"
            out.append(get("RTosa") + issue)
        elif name == "joustumine":
            begins = _day(part.text)
            out.append(f"- jõust. {_dotted(begins)}" if begins else _words(part))
        elif name != "aktikuupaev":
            out.append(_words(part))
    told = re.sub(r" (?=[,.;\]])", "", _tidy(" ".join(out)))
    return Change(act, begins, told, bool(re.match(r"kehtetu", told, re.I)))


@dataclass(frozen=True)
class Provision:
    first: str  # "29", "139⁸", or "Lisa 1" for an annex; "" for a text without a number
    last: str  # of a range that stands in one place: "§ 220–221", else the same as `first`
    title: str
    lines: tuple[str, ...]
    notes: tuple[str, ...]
    changes: tuple[Change, ...]
    chapter: str = ""
    state: str = "in_force"  # not_in_force: repealed; left_out: the editors do not print it; range: the first of a run with one fate
    file: str = ""  # what an attached file holds, as a fingerprint
    block: str = ""

    @property
    def label(self) -> str:
        if not self.first:
            return self.title or "Tekst"
        numbers = self.first if self.first == self.last else f"{self.first}–{self.last}"
        return numbers if self.first.startswith("Lisa") else f"§ {numbers}"

    def holds(self, number: str) -> bool:
        if self.first.startswith("Lisa") or number.startswith("Lisa") or not self.first:
            return self.first.lower() == number.lower()
        return _order(self.first) <= _order(number) <= _order(self.last)

    @property
    def text(self) -> str:
        return " ".join(filter(None, [self.title, *self.lines]))

    @property
    def ended(self) -> Change | None:
        return next((c for c in self.changes if c.ended), None) if self.state == "not_in_force" else None


def _order(number: str) -> tuple[int, int]:
    found = re.match(r"(\d+)([⁰¹²³⁴⁵⁶⁷⁸⁹]*)", number)
    return (int(found[1]), int(found[2].translate(_PLAIN) or 0)) if found else (0, 0)


def _body(node: Any, number: str = "") -> tuple[list[str], list[str], list[Change]]:
    """(lines of the law, notes of the editors, the changes they name) of a provision, a paragraph or a point in it."""
    lines: list[str] = []
    notes: list[str] = []
    changes: list[Change] = []
    waiting = own = _words(_child(node, "kuvatavNr")) if _name(node) != "paragrahv" else ""
    if not own and _name(node) == "loige" and (plain := _words(_child(node, "loigeNr"))):
        waiting = own = f"({plain})"
    place = _tidy(f"{number} {own}")

    def tell(part: Any) -> None:
        said = [part] if _name(part) in _NOTES else [n for n in part.iterdescendants() if _name(n) in _NOTES]
        for one in said:
            if _name(one) == "muutmismarge":
                changes.append(_change(one))
                notes.append(_tidy(f"{place} [{changes[-1].text.rstrip(']')}]"))
            else:
                notes.append(_tidy(f"{place} {_words(_child(one, 'veaparandusTekst')) or _words(_child(one, 'normtehnmarkusTekst'))}"))

    for part in node:
        name = _name(part)
        if not name or name.endswith("Nr"):
            continue
        if name.endswith("Pealkiri") or name in _NOTES:
            tell(part)
        elif name in ("sisuTekst", "tavatekst", "preambul", "HTMLKonteiner", "viide"):
            told = _lines_of(part)
            if told and waiting:
                told[0], waiting = f"{waiting} {told[0]}", ""
            lines += told
            tell(part)
        else:  # a paragraph, a point, or a part of one
            inner = _body(part, place)
            if inner[0] and waiting:
                inner[0][0], waiting = f"{waiting} {inner[0][0]}", ""
            lines += inner[0]
            notes += inner[1]
            changes += inner[2]
    return lines, notes, changes


_LEFT_OUT = re.compile(r"\[?\s*käesolevast tekstist välja jäetud\.?\s*\]?", re.I)
_DASH = re.compile(r"[\s–—-]*")


def _paragraph(node: Any, chapter: str, above: Change | None) -> Provision:
    """above: the note that ends the whole part the provision stands in."""
    nr = _child(node, "paragrahvNr")
    told = _tidy(nr.text or "") if nr is not None else ""
    shown = re.sub(r"[§\s.]", "", _words(_child(node, "kuvatavNr")))
    number = told + (nr.get("ylaIndeks") or "").translate(_RAISED) if told else shown
    if re.search(r"[–—-]", shown):  # only what is shown has the raised numbers of both ends
        number = shown
    ends = re.fullmatch(rf"({_NUMBER})(?:[–—-]({_NUMBER}))?", number)
    if not ends:
        die(f"{NAME} numbers a provision {number or shown!r}, which this program cannot read", EXIT_UPSTREAM, tool=TOOL)
    lines, notes, changes = _body(node)
    title = _words(_child(node, "paragrahvPealkiri"))
    state = "in_force"
    if lines and _LEFT_OUT.fullmatch(" ".join(lines)):
        state, lines = "left_out", []
    elif _DASH.fullmatch("".join(lines)):
        lines = []
        if any(c.ended for c in changes):
            state = "not_in_force"
        elif above:
            state, changes = "not_in_force" if title else "range", [above]
            notes.append(f"[{above.text}]")
        elif not title:
            state = "range"  # "§ 140. –" before "§ 189. [left out]" stands for all from 140 to 189
    return Provision(ends[1], ends[2] or ends[1], title, tuple(lines), tuple(notes), tuple(changes), chapter, state)


def _provisions(root: Any) -> list[Provision]:
    """Everything an act holds: its paragraphs, the texts without a number, and its annexes."""
    out: list[Provision] = []

    def walk(node: Any, chapter: str, above: Change | None = None) -> None:
        notes = [_change(n) for part in node if _name(part) == "muutmismarge" or _name(part).endswith("Pealkiri") for n in part.iter() if _name(n) == "muutmismarge"]
        above = next((c for c in notes if c.ended), above)
        for part in node:
            name = _name(part)
            if name == "paragrahv":
                out.append(_paragraph(part, chapter, above))
            elif name in ("osa", "peatykk", "jagu", "jaotis", "alljaotis"):
                walk(part, _tidy(f"{chapter} {_words(_child(part, f'{name}Pealkiri'))}"), above)
            elif name and not name.endswith(("Nr", "Pealkiri")) and name not in _NOTES:
                whole = etree.Element("sisu")  # so that a text and its notes are read as they are inside a provision
                whole.append(deepcopy(part))
                lines, notes, changes = _body(whole)
                if lines or notes:
                    out.append(Provision("", "", "Preambul" if name == "preambul" else "", tuple(lines), tuple(notes), tuple(changes), chapter))

    for sisu in (p for p in root if _name(p) == "sisu"):
        walk(sisu, "")
    for n, annex in enumerate((p for p in root if _name(p) == "lisaViide"), 1):
        files = [hashlib.sha256("".join(f.itertext()).encode()).hexdigest()[:16] for f in annex.iter() if _name(f) == "fail"]
        names = [_words(p) for p in annex.iter() if _name(p) == "lisaNimi"]
        shown = _tidy(" ".join(_words(p) for p in annex if _name(p) == "lisaViit").replace(FILE, ""))
        changes = [_change(m) for m in annex.iter() if _name(m) == "muutmismarge"]
        number = found[0] if (found := re.match(rf"Lisa {_NUMBER}", shown)) else f"Lisa {n}"
        out.append(Provision(number, number, " ".join(names), (FILE,) if files else tuple(filter(None, [shown.removeprefix(number).strip()])), tuple(f"[{c.text}]" for c in changes), tuple(changes), file=" ".join(files)))
    return _named(out)


def _block(*numbers: str) -> str:
    """"para139b8", as the site names § 139⁸ in its addresses."""
    if numbers[0].startswith("Lisa"):
        return "lisa" + numbers[0][5:].translate(_PLAIN)
    return "para" + "-".join(re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda i: "b" + i[0].translate(_PLAIN), n) for n in numbers)


def _named(found: list[Provision]) -> list[Provision]:
    """The same with each range closed, and a block id for each that no other has."""
    out: list[Provision] = []
    used: dict[str, int] = {}
    open_ = ""
    for at, p in enumerate(found):
        if p.state == "range":
            if not open_ and at + 1 < len(found) and found[at + 1].state in ("left_out", "not_in_force", "range"):
                open_ = p.first
                continue
            p = replace(p, state="not_in_force" if p.changes else "left_out")
        if open_:
            p, open_ = replace(p, first=open_), ""
        base = _block(*dict.fromkeys((p.first, p.last))) if p.first else "preambul" if p.title == "Preambul" else "tekst"
        used[base] = used.get(base, 0) + 1
        out.append(replace(p, block=base if used[base] == 1 else f"{base}-nr{used[base]}"))
    return out


# ---------------- documents and laws ----------------


@dataclass
class Document:
    """One version of an act, or an act as it was first published."""

    id: str
    root: Any
    url: str
    retrieved: str
    body: bytes

    def meta(self, *path: str) -> str:
        node = _child(self.root, "metaandmed")
        for name in path:
            node = _child(node, name) if node is not None else None
        return _tidy(node.text or "") if node is not None else ""

    @property
    def group(self) -> str:
        return self.meta("terviktekstiGrupiID")

    @property
    def title(self) -> str:
        return _words(next((p for p in self.root.iter() if _name(p) == "pealkiri"), None))

    @property
    def as_published(self) -> bool:
        return self.meta("tekstiliik") == "algtekst"

    @property
    def never_in_force(self) -> bool:
        return "mitte jõustunud" in self.meta("kehtivus", "tavatekstLopp").lower()

    @property
    def begins(self) -> str:
        return _day(self.meta("kehtivus", "kehtivuseAlgus"))

    @property
    def ends(self) -> str:
        return _day(self.meta("kehtivus", "kehtivuseLopp"))

    @property
    def act_began(self) -> str:
        """The day the act itself came into force, whatever version this is."""
        return _day(self.meta("vastuvoetud", "joustumine"))

    @property
    def adopted(self) -> str:
        return _day(self.meta("vastuvoetud", "aktikuupaev"))

    @cached_property
    def provisions(self) -> list[Provision]:
        return _provisions(self.root)

    @property
    def page(self) -> str:
        return f"{SITE}/akt/{self.id}"

    def find(self, number: str) -> list[Provision]:
        return [p for p in self.provisions if p.first and p.holds(number)]


def _get(url: str, **how: Any) -> tuple[int, bytes, dict[str, str], str]:
    return cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL, **how)


def _document(number: str) -> Document:
    status, body, headers, url = _get(f"{SITE}/public-api/api/v1/akt/{number}/xml")
    try:
        root = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)) if status == 200 else None
    except etree.XMLSyntaxError:
        root = None
    if root is None or _name(root) != "oigusakt":
        die(f"{NAME} gave no text for {SITE}/akt/{number} (HTTP {status}). It answers the same when it has no document of this number: check the number, or try again later", EXIT_UPSTREAM, tool=TOOL)
    found = Document(number, root, url, headers[RETRIEVED_AT], body)
    if found.meta("globaalID") != number:
        die(f"{NAME} sent another document than {number} for {url}; try again later", EXIT_UPSTREAM, tool=TOOL)
    return found


@dataclass(frozen=True)
class Version:
    id: str
    group: str
    title: str
    kind: str  # seadus, määrus, ...
    abbreviation: str
    begins: str
    ends: str
    repeal: bool  # not a text: it only says that the act was repealed, and has no last day
    never: bool  # replaced before its first day, so it was never law, though it has a first day and no last one

    def covers(self, day: str) -> bool:
        return self.begins <= day and (not self.ends or day <= self.ends)


def _versions(**asked: str) -> tuple[list[Version], int]:
    """(the versions a search finds, how many there are). The search looks for the words inside the titles."""
    rows: list[dict[str, Any]] = []
    total = 0
    for page in range(1, MAX_PAGES + 1):
        status, body, _, url = _get(SEARCH, params={"leht": str(page), "limiit": str(PAGE), **asked})
        try:
            answer = json.loads(body) if status == 200 else {}
            if answer["staatus"] != "OK":
                raise ValueError
            total = int(answer["metaandmed"]["kokku"])
            here = [
                Version(str(a["globaalID"]), str(a["terviktekstID"]), _tidy(_html(a["pealkiri"])), a.get("liik") or "", a.get("lyhend") or "", _day(a["kehtivus"]["algus"]), _day(a["kehtivus"]["lopp"]), bool(a["kehtivKehtetus"]), bool(a["mitteJoustunud"]))
                for a in answer["aktid"]
            ]
        except (ValueError, KeyError, TypeError):
            die(f"{NAME} gave no list for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        rows += here
        if len(rows) >= total:
            return rows, total
        if not here:
            die(f"{NAME} announced more hits than it gave for {url}; try again later", EXIT_UPSTREAM, tool=TOOL)
    return rows, total


@dataclass
class Law:
    asked: Document
    versions: list[Version]  # those that were or will be in force, oldest first
    others: list[Version]  # what else the search found under this title
    read: dict[str, Document] = field(default_factory=dict)

    @property
    def id(self) -> str:
        """The number of the oldest version: it stays the same when new ones are added."""
        return f"ee/{self.versions[0].id if self.versions else self.asked.id}"

    @property
    def title(self) -> str:
        return self.versions[-1].title if self.versions else self.asked.title

    def document(self, version: Version) -> Document:
        found = self.read[version.id] = self.read.get(version.id) or _document(version.id)
        if (found.group, found.begins, found.ends) != (version.group, version.begins, version.ends) or found.never_in_force:
            die(f"{NAME} gives other dates for {found.page} in its list than in the text, so no day can be tied to it: open the page", EXIT_UPSTREAM, tool=TOOL)
        return found

    @cached_property
    def texts(self) -> list[Version]:
        return [v for v in self.versions if not v.repeal]

    @cached_property
    def began(self) -> str:
        """The day the act came into force, "" when no text says it."""
        told = self.asked.act_began or (self.document(self.texts[0]).act_began if self.texts else "")
        return min(filter(None, (told, self.versions[0].begins)), default="") if told else ""


def _law_of(number: str) -> Law:
    asked = _document(number)
    if asked.as_published:
        return Law(asked, [], [], {number: asked})
    rows, total = _versions(pealkiri=asked.title)
    if len(rows) < total:
        die(f"{NAME} has {total} documents with {asked.title!r} in their title, too many to find the versions of this act", EXIT_UPSTREAM, tool=TOOL)
    if short := asked.meta("lyhend"):  # an act can change its title, and keeps its abbreviation
        rows += [v for v in _versions(lyhend=short)[0] if v.id not in {r.id for r in rows}]
    own = sorted((v for v in rows if v.group == asked.group and not v.never), key=lambda v: (v.begins, v.id))
    others = [v for v in rows if v.group != asked.group]
    if asked.never_in_force or any(v.id == number and v.never for v in rows):
        same = {v.group: v for v in sorted(others, key=lambda v: v.begins) if not v.never and v.title == asked.title}
        there = " or ".join(f"ee/{v.id}" for v in same.values())
        die(f"{SITE}/akt/{number} never came into force: another version replaced it before its first day, so it was never law. {f'Use {there}' if there else 'Find the act with `fazan search --in ee WORDS`'}", EXIT_NOT_FOUND, tool=TOOL)
    if number not in {v.id for v in own}:
        die(f"{NAME} does not list {SITE}/akt/{number} among the versions of {asked.title!r}, so its place in time is not certain; try again later", EXIT_UPSTREAM, tool=TOOL)
    if undated := next((v for v in own if not v.begins), None):
        die(f"{NAME} gives no first day for {SITE}/akt/{undated.id}, so no text of this act can be tied to a day", EXIT_UPSTREAM, tool=TOOL)
    return Law(asked, own, others, {number: asked})


# ---------------- a provision on a day ----------------


_iso = _law._iso_date
NO_WORDS = "[no words on this date]"


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force or unknown
    printed: str
    plain: str  # to compare two dates
    document: Document | None = None
    provision: Provision | None = None
    gaps: tuple[tuple[str, bool], ...] = ()


def _printed(p: Provision, marks: Iterable[str]) -> str:
    title = p.title if p.first else ""
    return "\n".join([heading(f"{p.block} — {p.label}{f': {title}' if title else ''}", marks), *(p.lines or (NO_WORDS,)), "", *(NOTE + n for n in p.notes)]).rstrip()


def _nothing(number: str, mark: str) -> str:
    return heading(f"{_block(number)} — {_label(number)}", [mark]) + f"\n{NO_WORDS}"


def _read(doc: Document, p: Provision, twins: int = 1) -> Wording:
    marks, gaps, state = [f"text of the act since {doc.begins}"], [], "in_force"
    if p.state == "not_in_force":
        since = p.ended.begins if p.ended else ""
        state, marks = "not_in_force", [f"NOT IN FORCE on this date: repealed{f' from {since}' if since else ''}"]
    elif p.state == "left_out":
        state, marks = "unknown", [f"CHECK: {NAME} leaves this provision out of its text"]
        original = doc.root.findtext("{*}metaandmed/{*}vastuvoetud/{*}avaldamismarge/{*}aktViide")
        gaps.append((f"{NAME} leaves {p.label} out of the text of {_iso(doc.begins)} and does not say that it was repealed. Often it only changed other acts. Read it in the act as first published{f': {SITE}/akt/{original}' if original else ''}", True))
    elif not p.lines:
        marks.append(f"CHECK: {NAME} shows no words here, see the page")
        gaps.append((f"{NAME} shows no words for {p.label} in {doc.page}: open the page", True))
    if p.file:
        marks.append("CHECK: the words are only in an attached file")
        gaps.append((f"{p.label} is a file that was not read: open {doc.page}", False))
    if doc.begins > _law._today8():
        gaps.append((f"the text of {_iso(doc.begins)} ({doc.page}) starts in the future. {NAME} can still replace it before that day, and then it never comes into force", False))
    if twins > 1:
        marks.append(f"CHECK: this text has {twins} provisions of this number")
        gaps.append((f"{doc.page} has {twins} provisions with the number {p.label}: say which one is meant", True))
    for q in doc.provisions:  # "Õiend": a correction of the gazette, printed at the end of the act
        if not q.first and q.title != "Preambul" and p.first and names(q.text, p.first):
            gaps.append((f"a text without a number in {doc.page} speaks of {p.label}, perhaps a correction. Read it: {q.text[:300]}", False))
    return Wording(state, _printed(p, marks), flat("\n".join([state, *p.lines, p.file])), doc, p, tuple(gaps))


def _version_on(law: Law, day: str) -> Wording | Version:
    """The version of the act for a day, or why there is none: then `printed` is the mark for the heading."""
    valid = [v for v in law.versions if v.covers(day)]
    texts = [v for v in valid if not v.repeal]
    if len(valid) == 1 and texts:
        return texts[0]
    if len(valid) > 1:
        pages = ", ".join(f"{SITE}/akt/{v.id}" for v in valid)
        return Wording("unknown", f"CHECK: {NAME} has {len(valid)} texts of the act for this date", "unknown", gaps=((f"{NAME} has {len(valid)} texts of this act for {_iso(day)}, and nothing says which one counts: {pages}", True),))
    if valid:
        return Wording("not_in_force", f"NOT IN FORCE on this date: the act was repealed from {valid[0].begins}", "not_in_force")
    before = [v for v in law.versions if v.begins <= day]
    if before:
        last = max(before, key=lambda v: v.ends)
        return Wording("unknown", f"CHECK: {NAME} lists no text for this date, the last one ended on {last.ends}", "unknown", gaps=((f"the text of {_iso(last.begins)} ended on {_iso(last.ends)}, and {NAME} lists none for {_iso(day)} under this title. The act may have ended, or go on under another title: {SITE}/akt/{last.id}", True),))
    first = law.versions[0]
    if law.began and day < law.began or not law.began and law.asked.adopted and day < law.asked.adopted:
        return Wording("not_yet_in_force", f"NOT YET IN FORCE on this date: the act starts on {law.began or first.begins}", "not_yet_in_force")
    since = f"since {_iso(law.began)}" if law.began else "perhaps"
    return Wording("unknown", f"CHECK: {NAME} has no text this old, its first one starts on {first.begins}", "unknown", gaps=((f"on {_iso(day)} this act was in force ({since}), but the first text in {NAME} starts on {_iso(first.begins)}. It has every version only from {_iso(COMPLETE_SINCE)}: look for the older words in the gazette of the time", True),))


def _on(law: Law, number: str, day: str) -> list[Wording] | None:
    """What the provision said on a day, several when the act has more than one of this number. None: the text of that day has no such provision."""
    version = _version_on(law, day)
    if isinstance(version, Wording):
        return [replace(version, printed=_nothing(number, version.printed))]
    doc = law.document(version)
    found = doc.find(number)
    return [_read(doc, p, len(found)) for p in found] or None


def _label(number: str) -> str:
    return number if number.startswith("Lisa") else f"§ {number}"


def wordings(law: Law, number: str, days: Iterable[str]) -> dict[str, list[Wording]]:
    """The provision on each day. A text that does not hold it is put in time by the texts that do."""
    found = {day: _on(law, number, day) for day in sorted(set(days))}
    missing = [day for day, w in found.items() if w is None]
    if missing:
        held = [law.read[v.id].begins for v in law.texts if v.id in law.read and law.read[v.id].find(number)]
        for v in (law.texts[-1], law.texts[0]):  # the newest text and the oldest
            if not held and law.document(v).find(number):
                held.append(v.begins)
        if not held:
            die(f"{law.id} ({law.title}) has no {_label(number)} in the texts of {', '.join(_iso(law.read[v.id].begins) for v in law.texts if v.id in law.read)}: look at {law.asked.page}", EXIT_NOT_FOUND, tool=TOOL)
        for day in missing:
            here = next(law.read[v.id] for v in law.texts if v.covers(day))
            earlier = any(b <= day for b in held)
            state, mark = ("not_in_force", "NOT IN FORCE on this date: an older text of the act has this provision, the one of this day has not") if earlier else ("not_yet_in_force", "NOT YET IN FORCE on this date: the text of this day has no such provision, a later one has")
            found[day] = [Wording(state, _nothing(number, mark), state, here)]
    return {day: w for day, w in found.items() if w}


# ---------------- commands ----------------


def _plain(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def find_laws(query: str) -> list[dict[str, str]]:
    """Laws by words of their title that stand together, or by their abbreviation. Laws before regulations, those in force first."""
    query, today = _tidy(query), _law._today8()
    if not re.search(r"\w", query):
        return []
    known = {"mitteJoustunud": "false", "kov": "false"}  # kov: the many regulations of towns and parishes
    rows, total = _versions(pealkiri=query, kehtiv=_iso(today), **known)
    if len(rows) < total:
        info(f"WARNING: {NAME} has {total} hits and only {len(rows)} were read: use more words", tool=TOOL)
    if total * 10 <= PAGE * MAX_PAGES:  # the acts that ended, and the lasting number of each: only when the list is short
        older, all_ = _versions(pealkiri=query, **known)
        rows = older if len(older) == all_ else rows
    if re.fullmatch(r"\w{2,8}", query):
        rows += [v for v in _versions(lyhend=query, **known)[0] if v.id not in {r.id for r in rows}]
    groups: dict[str, list[Version]] = {}
    for v in sorted(rows, key=lambda v: (v.begins, v.id)):
        if not v.never:
            groups.setdefault(v.group, []).append(v)
    out = []
    for found in groups.values():
        now = [v for v in found if v.begins <= today] or found[:1]
        ended = now[-1].repeal or bool(now[-1].ends) and now[-1].ends < today
        exact = _plain(query) in (_plain(now[-1].title), _plain(now[-1].abbreviation))
        only_changes = bool(re.search(r"ratifitseeri|muutmi|heakskiitmi|ühinemi", now[-1].title, re.I))
        row = {"id": f"ee/{found[0].id}", "title": now[-1].title, "citation_url": f"{SITE}/akt/{now[-1].id}", **({"vigencia_agotada": "S"} if ended else {})}
        out.append(((ended, not exact, now[-1].kind != "seadus", only_changes, len(now[-1].title)), row))
    return [row for _, row in sorted(out, key=lambda o: o[0])]


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"No Estonian law has {a.query!r} in its title. The words must stand together as in the title", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def place(text: str) -> str | None:
    """The number of a provision named the way people write it: "29", "§ 139⁸ lg 1", "139^8", "para139b8lg1", "Lisa 1"."""
    said = _tidy(text)
    if annex := re.fullmatch(r"lisa ?(\d+)([⁰¹²³⁴⁵⁶⁷⁸⁹]*)", said, re.I):
        return f"Lisa {annex[1]}{annex[2]}"
    found = re.fullmatch(r"(?:§+|#?para(?:grahv)?|par\.)? ?(\d+)(?:([⁰¹²³⁴⁵⁶⁷⁸⁹]+)|(?:\^|b|<sup>)(\d+)(?:</sup>)?)?\.?(?:[ ,]*(?:\(|lg|lõi|p\b|p(?=\d)|punkt).*)?", said, re.I)
    return found[1] + (found[2] or (found[3] or "").translate(_RAISED)) if found else None


def _request(a: argparse.Namespace) -> tuple[Law, str]:
    named = recognise(a.id)
    if named is None or named.source != "ee":
        die(f"{a.id!r} is not an Estonian law: write the number of any version of it with ee/ in front, such as ee/13198023, or its address on riigiteataja.ee. Find it with `fazan search --in ee WORDS`", EXIT_USAGE, tool=TOOL)
    said = a.article or named.provision
    number = place(said) if said else ""
    if number is None:
        die(f"{said!r} is not a provision: write 29, \"§ 139^8\" for a raised number, or \"Lisa 1\" for an annex", EXIT_USAGE, tool=TOOL)
    return _law_of(named.id.partition("/")[2]), number


def cmd_text(a: argparse.Namespace) -> None:
    law, number = _request(a)
    day = _law._check_date8(a.as_of, "--as-of") or _law._today8()
    missing: list[str] | None = []  # a version holds every change in force: the gazette publishes it with the act that makes the change
    if law.asked.as_published:
        doc, missing = law.asked, None
        found = [Wording("unknown", _printed(p, ["as first published"]), "") for p in _split_all(doc) if not number or p.first and p.holds(number)]
        info(f"WARNING: {law.id}: this is an act as it was first published. {NAME} says that such a text cannot be relied on later as the law in force", tool=TOOL)
    elif number:
        found = wordings(law, number, [day])[day]
        doc = found[0].document or law.asked
    else:
        version = _version_on(law, day)
        if isinstance(version, Wording):
            for gap, _ in version.gaps:
                info(f"WARNING: {law.id}: {gap}", tool=TOOL)
            die(f"{NAME} has no text of {law.id} ({law.title}) for {_iso(day)}: {version.printed}", EXIT_NOT_FOUND, tool=TOOL)
        doc = law.document(version)
        found = [_read(doc, p, len(doc.find(p.first)) if p.first else 1) for p in doc.provisions]
    if not found:
        die(f"{law.id} ({law.title}) has no {_label(number) if number else 'text that can be read'}: look at {doc.page}", EXIT_NOT_FOUND, tool=TOOL)
    state = found[0].state if number or law.asked.as_published else "in_force"
    gaps = list(dict.fromkeys(g for w in found for g, _ in w.gaps))
    for told in (*gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {law.id}: {told}", tool=TOOL)
    label = found[0].provision.label if number and found[0].provision else _label(number) if number else ""
    address = doc.page + (f"#{found[0].provision.block}" if number and found[0].provision else "")
    head = [f"# {doc.title}{f', {label}' if label else ''}", "", f"- **Act:** `{law.id}`", f"- **Citation URL:** {address}", f"- **Text of:** {_iso(day)}", f"- **Source:** {_law.CREDITS['ee']}", *(f"- **WARNING:** {g}" for g in gaps)]
    footnotes = [] if number else [NOTE + _words(_child(n, "normtehnmarkusTekst")) for n in doc.root if _name(n) == "normtehnmarkus"]
    write_artifact(
        a.out,
        safe_filename(f"{law.id}{f'_{label.translate(_CARET)}' if label else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(w.printed for w in found), "", *footnotes]).rstrip() + "\n",
        kind="law",
        source_url=doc.url,
        retrieved_at=doc.retrieved,
        source_bytes=doc.body,
        citation_url=address,
        version_or_as_of=day,
        extra={"id": law.id, "jurisdiction": "ee", "official": True, "article": label or None, "act_status": state, "gaps": gaps, "unmerged_changes": missing},
    )


_CARET = str.maketrans({raised: f"^{n}" for n, raised in enumerate("⁰¹²³⁴⁵⁶⁷⁸⁹")})  # a file name must tell § 14¹ from § 141


# ---------------- the rules ----------------


_LAW_OF = r"\w*(?:seaduse|seadustiku|määruse|direktiivi|konventsiooni|lepingu)"
_MENTION = re.compile(rf"(?:§+(?:-\w+)?|\bparagrahv\w*)\s*(?P<list>{_NUMBER}(?:\s*(?:,|ja|ning|või|kuni|–|-)\s*(?:§+(?:-\w+)?\s*)?{_NUMBER})*)")


def names(text: str, number: str, of: str = "") -> bool:
    """Whether a text names a provision, also inside a list: "§-des 43 ja 43¹", "§-de 117–129". `of`: only as one of that
    law, which stands in the genitive before it; without it, one of the act itself."""
    if number.startswith("Lisa"):
        return bool(re.search(rf"\b{number}(?!\d)", text, re.I))
    text = _tidy(text)
    for m in _MENTION.finditer(text):
        before = text[: m.start()].rstrip().lower()
        if of:
            nearest = list(re.finditer(rf"{_LAW_OF}\b", before[-120:]))
            if not nearest or not before[-120:][: nearest[-1].end()].endswith(of.lower()):
                continue
        elif re.search(rf"{_LAW_OF}$", before) and not re.search(r"käesoleva \w+$", before):
            continue
        for one in re.finditer(rf"({_NUMBER})(?:\s*(?:–|-|kuni)\s*({_NUMBER}))?", m["list"]):
            if _order(one[1]) <= _order(number) <= _order(one[2] or one[1]):
                return True
    return False


_RULE_CHAPTER = re.compile(r"rakendussät|üleminekusät|lõppsät|rakendamine", re.I)
_RULE_TITLE = re.compile(r"^jõustumi|(?:seaduse|seadustiku|määruse|akti) (?:jõustumi|rakendami)|rakendussät|üleminekusät|kohaldamine enne|\benne\b.*\b(?:jõustumist|sõlmitud|tekkinud)", re.I)
_RULE_WORDS = re.compile(r"jõustu|\benne\b|kohaldatakse|kehtinud|redaktsioon", re.I)


_STARTS = re.compile(rf"(?:\bkäesolev \w+|\w*seadus|\bmäärus|(?:§+(?:-\w+)?|punkt\w*) {_NUMBER}[^.]*) jõustu(?:b|vad)\b", re.I)


def _is_rule(p: Provision) -> bool:
    return p.state == "in_force" and bool(p.first and not p.file and (_RULE_CHAPTER.search(p.chapter) or _RULE_TITLE.search(p.title)))


def _extract(p: Provision, speaks: Any) -> tuple[Provision, int]:
    """Of a long rule only the paragraphs that speak of the provision, and how many were left out."""
    blocks: list[list[str]] = []
    for line in p.lines:
        if not blocks or re.match(rf"\({_NUMBER}\)", line):
            blocks.append([])
        blocks[-1].append(line)
    kept = [b for b in blocks if speaks(" ".join(b))] if len(p.lines) > 12 else blocks
    kept = kept or blocks
    return replace(p, lines=tuple(line for b in kept for line in b)), len(blocks) - len(kept)


def _genitive(title: str) -> str:
    """"Võlaõigusseadus" -> "võlaõigusseaduse", the way other acts name it. "" for a title of another form."""
    return title.lower() + ("e" if title.lower().endswith("seadus") else "u") if title.lower().endswith(("seadus", "seadustik")) else ""


@dataclass
class Rules:
    texts: dict[str, list[str]] = field(default_factory=dict)  # act -> its rules as they are printed
    titles: dict[str, str] = field(default_factory=dict)
    gaps: dict[str, bool] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def add(self, act: str, title: str, rules: list[tuple[Provision, int]], mark: str, page: str) -> None:
        self.titles.setdefault(act, title)
        held = self.texts.setdefault(act, [])
        for p, left in rules[:MAX_RULES]:
            printed = _printed(p, [mark]) + (f"\n{NOTE}{left} other paragraphs of this provision do not name it and are left out here: {page}#{p.block}" if left else "")
            if printed not in held:
                held.append(printed)
        if over := rules[MAX_RULES:]:
            self.gaps[f"these provisions of {title} ({page}) may say to which cases it applies, and were not printed: {', '.join(p.label for p, _ in over)}"] = False


def _split(p: Provision) -> list[Provision]:
    """An older act is one text without marks. Its own paragraphs begin a line and count on from 1; between them stand those it writes into other acts."""
    out: list[tuple[str, str, list[str], str]] = []
    chapter, closed = "", False
    for line in p.lines:
        if (own := re.match(rf"§ ?({_NUMBER})\.\s*(.*)", line)) and own[1] == str(len(out) + 1):
            out.append((own[1], own[2], [], chapter))
            closed = False
        elif re.match(r"\d+\. ?(?:osa|peatükk|jagu)\b", line, re.I) or closed and chapter and line.isupper():
            chapter, closed = line if not closed else f"{chapter} {line}", True
        elif re.match(r"\W*(?:Riigikogu (?:ase)?esimees|Peaminister|õiend\b)", line, re.I):
            closed = True  # the signature and the corrections of the gazette
        elif out and not closed:
            out[-1][2].append(line)
    return _named([Provision(n, n, title if lines else "", tuple(lines or [title]), (), (), over) for n, title, lines, over in out if lines or title])


def _split_all(doc: Document) -> list[Provision]:
    return [q for p in doc.provisions for q in ([p] if p.first else _split(p) or [p])]


def _act_rules(doc: Document, old: str) -> list[tuple[Provision, int]]:
    """What an amending act, or a new act that ended an older one, says about its start and about earlier cases."""
    all_ = _split_all(doc)
    writes = lambda p: re.search(r"muutmine\s*$", p.title) or re.search(r"tehakse järgmis\w+ muudatus|(?:muudetakse ja sõnastatakse|täiendatakse \S.{0,80}) järgmi(?:ses|selt)", p.text)  # noqa: E731
    ends_another = lambda p: re.search(r"kehtetuks tunnistami", p.title, re.I) and not (old and old in p.text.lower())  # noqa: E731
    found = [p for p in all_ if not writes(p) and not ends_another(p) and p.lines and (_is_rule(p) or _STARTS.search(p.text) or old and old in p.text.lower())]
    return [(p, 0) for p in found]


def _rules(law: Law, number: str, found: dict[str, list[Wording]], first: str, last: str) -> Rules:
    """The rules on the changes from shortly before the first date to the last."""
    out = Rules()
    recent = str(int(first) - applicable.RECENT)
    changes = {c.act or c.text: c for ws in found.values() for w in ws if w.provision for c in w.provision.changes if recent < c.begins <= last}
    ended = next((v for v in law.versions if v.repeal and recent < v.begins <= last), None)
    young = bool(law.began) and law.began > recent
    current = max((d for w in found.values() for one in w if (d := one.document)), key=lambda d: d.begins, default=None)
    if ended:
        doc = law.document(ended)
        said = " ".join(p.text for p in doc.provisions)
        out.notes.append(f"{NAME} on the end of the act: {said}")
        links = re.findall(r"""href=["'](?:\./|[^"']*/akt/)?(\d{4,12})["']""", "".join(doc.root.itertext())) or [c.act for p in doc.provisions for c in p.changes if c.act]
        changes |= {act: Change(act, ended.begins, said, True) for act in links}
        if not links:
            out.gaps[f"the act was repealed from {_iso(ended.begins)}, and {doc.page} names no act that did it"] = False
    old = _genitive(law.title)
    told: set[str] = set()  # amending acts with a rule in the law itself
    if current:
        own = []
        for p in current.provisions:
            by = {c.act for c in p.changes} & {*changes}
            if _is_rule(p) and not p.holds(number) and (names(p.text, number) or by or young and _RULE_WORDS.search(p.text)):
                own.append((p, by))
        if own:
            speaks = lambda text: names(text, number)  # noqa: E731
            out.add(law.id, current.title, [_extract(p, speaks) for p, _ in own], f"text of the act since {current.begins}", current.page)
            told |= {act for _, by in own for act in by}
        others = [p for p in current.provisions if _is_rule(p) and p not in [q for q, _ in own] and not p.holds(number)]
        if others and (changes or len({w.plain for ws in found.values() for w in ws}) > 1):
            listed = "; ".join(f"{p.label} {p.title}".strip() for p in others[:25])
            out.notes.append(f"the act has {len(others)} more implementing provisions that do not name {_label(number)}: {listed}{'; ...' if len(others) > 25 else ''} ({current.page})")
    # The law of obligations and the penal code have their transitional rules in an act of their own.
    for group in {v.group for v in law.others if old and not v.never and v.kind == "seadus" and v.title.lower().startswith(old) and v.title.lower().endswith("rakendamise seadus")}:
        beside = [v for v in law.others if v.group == group and not v.never and not v.repeal and v.begins <= max(last, first)]
        if not beside:
            continue
        version = max(beside, key=lambda v: v.begins)
        doc = _document(version.id)
        speaks = lambda text: names(text, number, old)  # noqa: E731
        hits = [p for p in doc.provisions if p.first and p.state == "in_force" and (speaks(p.text) or {c.act for c in p.changes} & {*changes} or young and _RULE_WORDS.search(p.text))]
        if hits:
            oldest = min((v for v in law.others if v.group == group and not v.never), key=lambda v: (v.begins, v.id))
            out.add(f"ee/{oldest.id}", doc.title, [_extract(p, speaks) for p in hits], f"text of the act since {doc.begins}", doc.page)
            told |= {c.act for p in hits for c in p.changes}
        out.notes.append(f"{doc.title} ({doc.page}) holds the transitional rules of this act{'' if hits else f', and none of them names {_label(number)}'}")
    newest = sorted(changes.values(), key=lambda c: c.begins, reverse=True)
    for change in newest[:MAX_ACTS]:
        if not change.act.isdigit():
            out.gaps[f"the change that starts on {_iso(change.begins)} names no act that can be opened: {change.text}"] = False
            continue
        doc = _document(change.act)
        if rules := _act_rules(doc, old if ended else ""):
            out.add(f"ee/{change.act}", doc.title, rules, "as first published", doc.page)
        elif change.act not in told:
            out.gaps[f"{doc.title} ({doc.page}) changed or ended this provision or a part of it from {_iso(change.begins)}, and no provision on its start or on older cases was found in it. Read its last provisions"] = False
    if left := newest[MAX_ACTS:]:
        out.gaps[f"these amending acts were not read: {', '.join(f'{SITE}/akt/{c.act}' if c.act.isdigit() else c.text for c in left)}"] = False
    return out


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    law, number = _request(a)
    if law.asked.as_published:
        die(f"{law.asked.page} is an act as it was first published, which has no versions to compare. Find the act it changes with `fazan search --in ee WORDS`, or read this one with `fazan law ee text {law.id}`", EXIT_USAGE, tool=TOOL)
    if not number:
        die(f"which provision? For example `fazan compare {law.id} 29`, or `fazan compare {law.id} \"139^8\"` for a raised number", EXIT_USAGE, tool=TOOL)
    first, last = min(days.values()), max(days.values())
    found = wordings(law, number, days.values())
    by_words: dict[str, list[str]] = {}
    for day, ws in found.items():
        by_words.setdefault("\n\n".join(w.printed for w in ws), []).append(day)
    body: list[str] = []
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name, d in days.items() if d == day), "", words, ""]
    gaps = {g: unread for ws in found.values() for w in ws for g, unread in w.gaps}
    plains = {"\n\n".join(w.plain for w in ws) for ws in found.values()}
    documents = {w.document.id for ws in found.values() for w in ws if w.document}
    if len(documents) > 1 and any(sign in w.printed for sign in (IMAGE, SIGN) for ws in found.values() for w in ws):
        gaps[f"{_label(number)} holds pictures or signs that were not read, and the document changed between the dates: compare them on the site"] = True
    if len({w.provision.file for ws in found.values() for w in ws if w.provision}) > 1:
        gaps[f"the attached file of {_label(number)} is not the same on every date, and it was not read"] = True
    rules = _rules(law, number, found, first, last)
    gaps |= rules.gaps
    changed = [c for ws in found.values() for w in ws if w.provision for c in w.provision.changes]
    if len(plains) > 1 and len(documents) > 1 and not any(first < c.begins <= last for c in changed):
        gaps[f"the words differ between the dates, and {NAME} does not note beside {_label(number)} which act changed them: open the older text and look"] = False
    courts = list(dict.fromkeys(n for ws in found.values() for w in ws if w.provision for n in w.provision.notes if "Riigikohtu" in n))
    printed = [line for texts in rules.texts.values() for text in texts for line in text.splitlines() if not line.startswith((">", "#"))]
    later = any(first < d for line in printed for d in applicable.rule_dates(line))
    newest = next((w for day in sorted(found, reverse=True) for w in found[day] if w.document), None)
    label = newest.provision.label if newest and newest.provision else _label(number)
    page = f"{newest.document.page}#{newest.provision.block}" if newest and newest.document and newest.provision else law.asked.page
    return applicable.Comparison(
        act=law.id,
        article=label,
        title=f"{law.title}, {label}",
        body=[*body, RULES, "", *(part for act, texts in rules.texts.items() for part in (f"## {act}: {rules.titles[act]}", "", *(t + "\n" for t in texts)))],
        act_status={name: found[day][0].state for name, day in days.items()},
        differs=len(plains) > 1 or later and any(first < c.begins for c in changed),
        changing_acts=[{"id": act, "rules": len(texts)} for act, texts in rules.texts.items()],
        gaps=gaps,
        source_url=newest.document.url if newest and newest.document else law.asked.url,
        citation_url=page,
        notes=[*(f"{NAME} notes a decision of the Supreme Court: {n}" for n in courts), *rules.notes],
        recent=[*rules.texts],
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("ee", help="Estonian law from Riigi Teataja, each provision as it stood on a day, in Estonian").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by Estonian words of its title, or by its abbreviation")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day")
    p.add_argument("id", help="ee/13198023: the number of any version of the act with ee/ in front, or its address on riigiteataja.ee")
    p.add_argument("--article", help='29, "139^8" for a raised number, "Lisa 1" for an annex')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the implementing provisions of the act and of the acts that changed it", comparison)
    p.add_argument("id")
    p.add_argument("--article")
