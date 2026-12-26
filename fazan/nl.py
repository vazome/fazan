"""Dutch law from the Basiswettenbestand (BWB, CC0), the texts behind wetten.overheid.nl: `fazan law nl search|text|applicable`.

One XML file holds a whole act for a span of days, and a second one (WTI) every change of each article, with the Staatsblad
that made it. BWB rewrites the text of past days, when it corrects an error or when a law works back, so one day can have two
texts: here counts the one BWB holds valid now, and the reader is told when people read other words on that day.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
import re
from typing import Any, Iterable

from lxml import etree

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note

TOOL = "law"
REPOSITORY = "https://repository.officiele-overheidspublicaties.nl/"
SITE = "https://wetten.overheid.nl/"
SEARCH = "https://zoekservice.overheid.nl/sru/Search"
BWB_NOTE = note("BWB")
CIVIL_CODE_TRANSITION = "BWBR0002565"  # Overgangswet nieuw Burgerlijk Wetboek: when each book of the Civil Code covers older facts
OPEN = "99991231"
MAX_PAPERS = 20  # issues of the Staatsblad read for one comparison
NO_WORDS = "[no words on this date]"

_NOT_WORDS = {"meta-data", "redactie", "noot.nr"}
_INLINE = {"nadruk", "intref", "extref", "sup", "inf", "label", "nr", "titel", "subtitel", "eindref", "nootref", "unl", "ovl", "noot", "noot.al", "noot.lijst"}
_IMAGES = {"plaatje", "illustratie", "formule", "figuur"}
_PARTS = ("artikel", "wijzig-artikel", "art", "wart")  # the last two: the Staatsblad until 2009
_TRANSITION = re.compile(r"overgangs|blij(?:ft|ven)\b.{0,250}?van (?:overeenkomstige )?toepassing|zoals\b.{0,80}?\bluidden?\b|(?:niet|slechts|alleen|eerst|uitsluitend) van toepassing op.{0,200}?(?:voor|na|vóór|vanaf)\b|(?:voor|vóór|na) (?:de (?:datum|dag) van |het tijdstip van )?(?:de )?inwerkingtreding", re.I)
_REPORT = re.compile(r"\bverslag over de doeltreffendheid", re.I)  # to parliament: decides no case
_START = re.compile(r"\b(?:treedt|treden)\b.{0,250}?\bin\s?werking|\bin\s?werking\s?(?:treedt|treden)\b|\bwerkt?(?:en)?\b.{0,80}?\bterug\b", re.I)
_IN_STEPS = re.compile(r"^Treedt\b.*\b(?:uitzondering|behalve|voor zover|voor (?:de|het|een)\b.*\bin werking)", re.I)
_NEW = {"nieuw", "nieuwe-regeling"}


def _day(value: str | None) -> str:
    return (value or "").replace("-", "")


def _words(node: Any) -> str:
    return " ".join("".join(node.itertext()).split()) if node is not None else ""


# ---------------- one document ----------------


def _fetch(path: str, root: str, *others: str) -> tuple[Any, bytes, str] | None:
    """(the document, its bytes, when it was fetched). None: the repository has none under this address."""
    url = REPOSITORY + path
    # An unknown address leads to itself for ever, so no redirect is followed.
    status, body, headers, _ = cached_get(url, timeout=120.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, follow_redirects=False, tool=TOOL)
    if status in (301, 302, 404, 410):
        return None
    try:
        doc = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)) if status == 200 else None
    except etree.XMLSyntaxError:
        doc = None
    if doc is None or doc.tag not in (root, *others):
        die(f"the Basiswettenbestand gave no text for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return doc, body, headers[RETRIEVED_AT]


def _lines(node: Any) -> list[str]:
    """The text of a provision line by line, each with its number as the page has it: "1 a. overeenkomsten die ...". What the editors put in is left out."""
    out: list[str] = []
    held: list[str] = []
    number: list[str] = []

    def end() -> None:
        words = " ".join("".join(held).split())
        held.clear()
        if words:
            out.append(" ".join([*number, words]))
            number.clear()

    def walk(e: Any) -> None:
        if not isinstance(e.tag, str) or e.tag in _NOT_WORDS or e.tag == "kop" and e.getparent() is node:
            return
        if e.tag in ("lidnr", "li.nr") or e.tag == "nr" and e.getparent().tag in ("lid", "li"):
            end()
            if told := _words(e):
                number.append(told if e.tag == "li.nr" or e.getparent().tag == "li" else told.rstrip("."))
        elif e.tag == "row":
            end()
            out.append(" | ".join(" ".join(_lines(cell)) for cell in e if isinstance(cell.tag, str)))
        elif e.tag in _IMAGES:
            held.append(" [IMAGE: see the page] ")
        else:
            inline = e.tag in _INLINE
            if not inline:
                end()
            held.append(e.text or "")
            for child in e:
                walk(child)
                held.append(child.tail or "")
            if e.tag in ("label", "nr", "titel", "noot"):
                held.append(" ")
            if not inline:
                end()
            if e.tag in ("lid", "li") and number:  # all its words are the editors'
                out.append(" ".join([*number, "[no words of the law here, see the note below]"]))
                number.clear()

    walk(node)
    end()
    return out


def _editors(node: Any) -> list[tuple[str, str]]:
    """(kind, words) of what the editors wrote inside the text: "extra" beside the words of the law, "vervanging" in their place."""
    out = []
    for e in node.iter("redactie"):
        numbers = [_words(n) for a in reversed(list(e.iterancestors("lid", "li"))) for n in a.iterchildren("lidnr", "li.nr")]
        out.append((e.get("type", ""), " ".join([*numbers, _words(e)])))
    return out


def _path(node: Any) -> str:
    return node.get("bwb-ng-variabel-deel") or ""


def _label(node: Any) -> str:
    return node.get("label") or {"aanhef": "Aanhef", "wetsluiting": "Slot"}.get(node.tag, node.tag.capitalize())


def _key(label: str) -> str:
    return re.sub(r"\s+", "", label).casefold()


def _provisions(node: Any) -> list[Any]:
    """All of an act: each article, and each part that has none, such as an annex."""
    if not isinstance(node.tag, str) or node.tag in _NOT_WORDS | {"kop", "intitule", "citeertitel"}:
        return []
    if node.tag == "artikel" and node.get("label"):
        return [node]
    if not any(a.get("label") for a in node.iterdescendants("artikel")):
        return [node] if _lines(node) or _editors(node) else []
    return [part for child in node for part in _provisions(child)]


# ---------------- an act and its history ----------------


@dataclass(frozen=True)
class Version:
    """The text of an act for a span of days, both included, and the days on which BWB showed it."""

    label: str
    begins: str
    ends: str
    seen_from: str
    seen_until: str

    @property
    def valid(self) -> bool:
        return self.seen_until == OPEN

    @property
    def order(self) -> tuple[str, str, int]:
        return self.begins, self.seen_from, int(self.label.rpartition("_")[2] or 0)


@dataclass(frozen=True)
class Change:
    """One change of an article by one act, as the WTI lists it."""

    date: str  # "" while the act that made it has not started
    back: str  # the day it works back to, or ""
    kinds: tuple[str, ...]
    label: str  # the name of the article after it
    source: str  # stb-2014-216, "" when it is not told
    started_by: str
    remarks: tuple[str, ...]
    bill: str

    @property
    def counts_from(self) -> str:
        return min(filter(None, (self.date, self.back)), default="")

    @property
    def told(self) -> str:
        return f"{_paper_name(self.source) or 'an act that BWB does not name'}, {', '.join(self.kinds)}, in force {_law._iso_date(self.date) if self.date else 'on a day not set yet'}" + (f" and working back to {_law._iso_date(self.back)}" if self.back else "")


def _paper(source: Any) -> str:
    """The number of an issue of the Staatsblad or Staatscourant, as its address has it."""
    issue = source.find(".//bekendmaking") if source is not None else None
    if issue is None:
        return ""
    if issue.get("urlidentifier"):
        return issue.get("urlidentifier")
    year, number = issue.findtext("publicatiejaar"), issue.findtext("publicatienummer")
    return f"{issue.get('soort', '').lower()}-{year}-{number}" if year and number else ""


def _paper_name(paper: str) -> str:
    found = re.fullmatch(r"([a-z]+)-(\d{4})-(.+)", paper)
    return f"{found[1].capitalize()}. {found[2]}, {found[3]}" if found else paper


def _changes(element: Any) -> list[Change]:
    out = []
    for moment in element.iterchildren("datum"):
        for d in moment.iterchildren("details"):
            back = [_day(e.get("waarde")) for e in d.iter("terugwerkende-kracht-datum") if e.get("waarde")]
            out.append(Change(
                _day(moment.get("waarde")), min(back, default=""), tuple(_words(b) for b in d.iterchildren("betreft")), moment.get("label") or "",
                _paper(d.find("ontstaansbron")), _paper(d.find("inwerkingtreding")), tuple(filter(None, (_words(o) for o in d.iter("opmerking")))), d.findtext(".//dossiernummer") or "",
            ))
    return sorted(out, key=lambda c: c.date or OPEN)


@dataclass
class Law:
    id: str
    versions: list[Version]
    starts: str
    history: Any  # the WTI
    _held: dict[str, tuple[Any, bytes, str]] = field(default_factory=dict)
    _by_element: dict[str, list[Change]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for e in self.history.iterfind("wijzigingen/regelingelementen/regelingelement"):
            self._by_element[e.get("label-id") or ""] = _changes(e)

    @property
    def title(self) -> str:
        return _words(self.history.find("algemene-informatie/citeertitel")) or _words(self.history.find(".//{http://purl.org/dc/terms/}title")) or self.id

    @property
    def book(self) -> str:
        """The number of a book of the Civil Code, whose articles people write as 7:668a."""
        found = re.fullmatch(r"Burgerlijk Wetboek Boek (\w+)", self.title)
        return found[1] if found else ""

    @property
    def published(self) -> str:
        days = [_day(p.text) for d in self.history.iterfind("wijzigingen/regeling/datum/details") if d.findtext("betreft") == "nieuwe-regeling" for p in d.iterfind("ontstaansbron//publicatiedatum")]
        return min(filter(None, days), default="")

    def on(self, day: str) -> tuple[Version | None, str]:
        """(the text for a day, why it is not certain)."""
        here = sorted((v for v in self.versions if v.begins <= day <= v.ends), key=lambda v: v.order)
        valid = [v for v in here if v.valid]
        if len(valid) > 1:
            return valid[-1], f"BWB holds {len(valid)} texts valid for this day ({', '.join(v.label for v in valid)}) and does not say which one counts"
        if not valid and here:
            return max(here, key=lambda v: (v.seen_until, v.order)), "BWB withdrew its text for this day and gives no other"
        return (valid[0] if valid else None), ""

    def read_then(self, day: str, now: Version) -> Version | None:
        """The text that people read on the day itself, or the first one they got for it, when BWB has replaced it since."""
        others = sorted((v for v in self.versions if v.begins <= day <= v.ends and v.label != now.label and v.seen_from < now.seen_from), key=lambda v: v.seen_from)
        return next((v for v in others if v.seen_from <= day <= v.seen_until), others[0] if others and now.seen_from > day else None)

    def doc(self, version: Version) -> tuple[Any, bytes, str]:
        if version.label not in self._held:
            self._held[version.label] = _fetch(self.address(version), "toestand") or die(f"the Basiswettenbestand lists the text {version.label} of {self.id}, but does not give it; try again later", EXIT_UPSTREAM, tool=TOOL)
        return self._held[version.label]

    def address(self, version: Version) -> str:
        return f"bwb/{self.id}/{version.label}/xml/{self.id}_{version.label}.xml"

    def provisions(self, version: Version) -> list[Any]:
        root = self.doc(version)[0].find("wetgeving")
        if root is None:
            die(f"the Basiswettenbestand sent a file for {self.id} without the text of the act; try again later", EXIT_UPSTREAM, tool=TOOL)
        return [part for child in root for part in _provisions(child)]

    def changes(self, element: str) -> list[Change] | None:
        """The changes of an article that were made or are due. None: the WTI does not know it."""
        return None if element not in self._by_element else [c for c in self._by_element[element] if "Aanhangig" not in c.kinds]

    def bills(self, element: str) -> list[str]:
        return list(dict.fromkeys(c.bill for c in self._by_element.get(element, []) if "Aanhangig" in c.kinds))

    def called(self, key: str) -> list[tuple[str, Change]]:
        """Every dated change after which an article had this name, with the article, oldest first."""
        found = [(e, c) for e, changes in self._by_element.items() for c in changes if c.date and _key(c.label) == key and "Aanhangig" not in c.kinds]
        return sorted(found, key=lambda f: f[1].date)

    def page(self, version: Version | None, node: Any = None) -> str:
        """The page for people. The site has one for the first day of each text, and none for the days after it."""
        return f"{SITE}{self.id}{f'/{_law._iso_date(version.begins)}' if version else ''}" + (f"#{_path(node).strip('/').replace('/', '_')}" if node is not None and _path(node) else "")


def load(act: str) -> Law:
    manifest = _fetch(f"bwb/{act}/manifest.xml", "work")
    if manifest is None:
        die(f"the Basiswettenbestand has no act {act}. Find its number with `fazan search --in nl WORDS`", EXIT_NOT_FOUND, tool=TOOL)
    versions = []
    for e in manifest[0].iterfind("expression"):
        told = {k: _day(e.findtext(f"metadata/{k}")) for k in ("datum_inwerkingtreding", "einddatum", "zichtdatum_start", "zichtdatum_eind")}
        if told["datum_inwerkingtreding"] and any(i.get("_deleted") != "true" for i in e.iter("item")):
            versions.append(Version(e.get("label", ""), told["datum_inwerkingtreding"], told["einddatum"] or OPEN, told["zichtdatum_start"], told["zichtdatum_eind"] or OPEN))
    history = _fetch(f"bwb/{act}/{act}.WTI", "wetstechnische-informatie")
    if not versions or history is None:
        die(f"the Basiswettenbestand has the number {act}, but {'no text' if not versions else 'not the list of its changes'}; look at {SITE}{act}", EXIT_UPSTREAM, tool=TOOL)
    return Law(act, sorted(versions, key=lambda v: v.order), _day(manifest[0].findtext("metadata/datum_inwerkingtreding")), history[0])


# ---------------- names of provisions ----------------


def _steps(path: str) -> str:
    """A path to compare with another: an address has "_" between the steps, and a step can have one too."""
    return "/" + _key(path).replace("_", "/").strip("/")


def asked_for(law: Law, article: str) -> tuple[str, str]:
    """(the name looked for, the path it has to end with or "") of "668a", "7:668a", "Artikel 5:20, eerste lid", "bijlage 2" or "Hoofdstuk2/Artikel1"."""
    if article.startswith("#") or "/" in article:
        path = re.split(r"/(?:lid|onderdeel)[^/]*", _steps(article.lstrip("#")))[0]
        last = re.search(r".*/((?:artikel|bijlage).*)", path)  # two articles of one number are Artikel10_1 and Artikel10_2
        return last[1].replace("/", "_") if last else path.rpartition("/")[2], path
    said = re.sub(r"(?:,|\s)\s*(?:(?:leden|lid|onder|onderdeel|sub)\b|[a-z]+de lid\b|[a-z]+ste lid\b).*$", "", article.strip(), flags=re.I)
    said = re.sub(r"^(?:art(?:ikel|icle)?\b\.?)\s*", "", said, flags=re.I)
    if (named := re.fullmatch(r"(\d+[A-Z]?):(\w+)", said)) and law.book:
        if named[1].upper() != law.book.upper():
            die(f"{article} is in Book {named[1]} of the Civil Code, and {law.id} is Book {law.book}: `fazan search --in nl burgerlijk wetboek` gives the number of each book", EXIT_USAGE, tool=TOOL)
        said = named[2]
    if not re.fullmatch(r"[\w.:\- ]+", said) or not said:
        die(f"{article!r} is not a provision: write 5, 7:668a, 5:20, 3.111 or \"bijlage 1\"", EXIT_USAGE, tool=TOOL)
    return _key(said if re.match(r"[^\W\d]{4,}", said) else f"artikel{said}"), ""


def _named(law: Law, version: Version, name: str, path: str) -> list[Any]:
    """The provisions with this name in a text: one, or the same one several times when it differs by case."""
    all_of_it = law.provisions(version)
    found = [n for n in all_of_it if _key(_label(n)) == name or _path(n).casefold().rpartition("/")[2] == name]
    if path:  # the article may have stood in another chapter on another day
        found = [n for n in all_of_it if _steps(_path(n)).endswith(path)] or found
    places = dict.fromkeys(_path(n) for n in found)
    if len(places) > 1:
        die(f"{law.id} has {len(places)} provisions of this name. Write the one you mean: {', '.join(p.strip('/') for p in places)}", EXIT_USAGE, tool=TOOL)
    return found


def _full(law: Law, label: str) -> str:
    """The name as people cite it: articles of the Civil Code with their book."""
    return re.sub(r"^Artikel (?=\d)", f"Artikel {law.book}:", label) if law.book else label


# ---------------- a wording on a day ----------------


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force, not_published or unknown
    printed: str  # heading and lines as they are saved
    plain: str  # to compare two dates
    element: str = ""  # the number BWB keeps for an article whatever its name
    node: Any = None
    version: Version | None = None
    doubts: tuple[str, ...] = ()  # each for the reader to judge
    missing: tuple[str, ...] | None = ()  # changes that count on the day and are not in the text; None: not known
    unread: str = ""  # why BWB cannot tell the words of this day

    def marked(self, why: str) -> str:
        """The same with a doubt in the heading, for a text that stands alone."""
        first, _, rest = self.printed.partition("\n")
        return (f"{first[:-1]}; CHECK: {why}]" if first.endswith("]") else f"{first} [CHECK: {why}]") + "\n" + rest


_MARK = {"not_yet_in_force": "NOT YET IN FORCE on this date", "not_published": "NOT YET IN FORCE on this date", "not_in_force": "NOT IN FORCE on this date"}


def _nothing(name: str, state: str, why: str, version: Version | None = None) -> Wording:
    """A day for which there are no words, and why."""
    mark = f"{_MARK[state]}: {why}" if state in _MARK else f"CHECK: {why}"
    return Wording(state, heading(name, [mark]) + f"\n{NO_WORDS}", state, version=version, unread=why if state == "unknown" else "")


def _read(law: Law, version: Version, node: Any, day: str, block: str = "", certain: str = "") -> Wording:
    status, formal = node.get("status", "goed"), max((_day(e.get("inwerking")) for e in node.iter() if isinstance(e.tag, str) and e.get("inwerking")), default="")
    back = min((_day(e.get("isodatum")) for e in node.iterfind("meta-data/brondata/inwerkingtreding/terugwerkend.datum") if e.get("isodatum")), default="")
    begins = back if formal > day >= back > "" else formal
    lines, inside = _lines(node), _editors(node)
    doubts = [f"BWB's editors wrote beside these words: «{words}» Say whether that touches your case" for kind, words in inside if kind == "extra"]
    known = law.changes(node.get("label-id") or "")
    missing = None if known is None else tuple(c.told for c in known if "" < formal < c.date and "" < c.counts_from <= day)
    if not missing:  # otherwise the change is told there
        doubts += [f"a later law changed these words with effect back to an earlier day: {_words(e.find('.//gegenereerde-tekst')) or 'see the page'}" for e in node.iter("terugwerkende-kracht")]
    why = certain
    if status == "vervallen":
        state, mark = "not_in_force", f"NOT IN FORCE on this date: repealed{f' from {begins}' if begins else ''}"
    elif status == "nogniet" or not begins and status == "goed":
        state, mark = "not_yet_in_force", "NOT YET IN FORCE on this date: BWB prints it without a start"
    elif status != "goed" or begins > day or not lines:
        state = "unknown"
        why = why or (f"BWB gives it the status {status}, which this program does not know" if status != "goed" else "BWB prints words that started later" if begins > day else "BWB prints no words of the law here, only a note")
        mark = f"in force since {begins}" if begins <= day else ""
    else:
        state, mark = "in_force", f"in force since {begins}"
    title = _words(node.find("kop/titel"))
    pid = block or (_path(node).strip("/").rpartition("/")[2] or node.tag).replace(" ", "")
    head = heading(f"{pid} — {_full(law, _label(node))}{f': {title}' if title else ''}", filter(None, [mark, f"CHECK: {why}" if why else ""]))
    if state == "not_in_force":
        lines = [NO_WORDS]
    remarks = [_words(e) for e in node.iterfind("meta-data//opmerkingen-inhoud")]
    back_words = [f"working back: {line}" for e in node.iter("terugwerkende-kracht-opmerkingen") for line in _lines(e)]
    notes = [f"{BWB_NOTE}{words}" for words in dict.fromkeys([*(w for _, w in inside), *remarks, *back_words]) if words and words.casefold() != "vervallen"]
    return Wording(state, "\n".join([head, *lines, *([""] if notes else []), *notes]), "\n".join([state, *lines, *(w for _, w in inside)]), node.get("label-id") or "", node, version, tuple(doubts), missing, why)


def _outside(law: Law, day: str) -> tuple[str, str]:
    """(state, why) of the whole act on a day for which BWB holds no text."""
    first, last = law.versions[0].begins, max(v.ends for v in law.versions)
    if law.published and day < law.published:
        return "not_published", "the act was not published yet"
    if law.starts and day < law.starts:
        return "not_yet_in_force", f"the act starts on {_law._iso_date(law.starts)}"
    if day > last:
        return "not_in_force", f"the act ended, and {_law._iso_date(last)} was its last day"
    if day < first:
        return "unknown", f"BWB holds texts of this act from {_law._iso_date(first)} only"
    return "unknown", "BWB holds texts for days before and after this one, and none for it"


def wording(law: Law, name: str, path: str, day: str) -> list[Wording] | None:
    """The provision as it stood on a day, several when the text has it for different cases. None: the act never had it."""
    version, certain = law.on(day)
    past = law.called(name)
    shown = past[-1][1].label if past else name
    block = f"{re.sub(r'\s+', '', shown)} — {_full(law, shown)}"
    if version is None:
        state, why = _outside(law, day)
        first = law.versions[0]
        if state == "unknown" and day < first.begins:
            # The oldest text also tells the words of earlier days, back to the last change before it.
            nodes = _named(law, first, name, path)
            stood = [n for n in nodes if "" < _day(n.get("inwerking")) <= day and not any(day < c.date <= first.begins for c in law.changes(n.get("label-id") or "") or [])]
            if nodes and len(stood) == len(nodes) and all(law.changes(n.get("label-id") or "") for n in nodes):
                return [_read(law, first, n, day) for n in nodes]
            if past and day < past[0][1].counts_from and _NEW & set(past[0][1].kinds):
                state, why = "not_yet_in_force", f"it starts on {_law._iso_date(past[0][1].counts_from)}"
        if not past and not any(_named(law, v, name, path) for v in (first, law.versions[-1])):
            return None
        return [_nothing(block, state, why)]
    if nodes := _named(law, version, name, path):
        return [_read(law, version, n, day, certain=certain) for n in nodes]
    if not past:
        return None
    before = [c for _, c in past if c.date <= day]
    if before:
        return [_nothing(block, "not_in_force", f"it is not in the text of this day; its last change was on {_law._iso_date(before[-1].date)}", version)]
    return [_nothing(block, "not_yet_in_force", f"it starts on {_law._iso_date(past[0][1].date)}", version)]


def _replaced(law: Law, name: str, path: str, day: str, now: list[Wording]) -> tuple[str, list[str]]:
    """(what to tell, the lines that people read then) when BWB replaced the words of this day since. ("", []): it did not."""
    version = now[0].version
    then = law.read_then(day, version) if version else None
    if then is None:
        return "", []
    old = [_read(law, then, n, day) for n in _named(law, then, name, path)]
    if [w.plain for w in old] == [w.plain for w in now if w.node is not None]:
        return "", []
    kept = {line for w in now for line in w.plain.splitlines()}
    lines = [line for w in old for line in w.plain.splitlines()[1:] if line not in kept]
    told = f"people read other words for {_law._iso_date(day)} than these: BWB replaced its text for that day on {_law._iso_date(version.seen_from)}, to correct it or because a law worked back. Say which words you use"
    return told, [f"{BWB_NOTE}shown until {_law._iso_date(then.seen_until)}: {line}" for line in lines or ["the provision was not there, or only its status differed"]]


# ---------------- the acts that made the changes ----------------


@dataclass(frozen=True)
class Paper:
    """An issue of the Staatsblad with the articles of its own, not those it writes into other acts."""

    id: str
    title: str
    articles: tuple[Any, ...]


def paper(number: str) -> Paper | None:
    """None: there is no XML of it."""
    found = re.fullmatch(r"(stb|stcrt|trb)-(\d{4})-[\w-]+", number)
    doc = _fetch(f"officielepublicaties/{found[1]}/{found[2]}/{number}/1/xml/{number}.xml", "officiele-publicatie", "staatsbl", "staatscr", "stcrt", "stcart", "tractbl") if found else None
    if doc is None:
        return None
    outside = {*_PARTS, "nota-toelichting", "backm", "nawerk"}
    own = [a for a in doc[0].iter(*_PARTS) if not any(x.tag in outside for x in a.iterancestors())]
    return Paper(number, _words(next(doc[0].iter("intitule"), None)) or _paper_name(number), tuple(own))


def _number(article: Any) -> str:
    said = " ".join(filter(None, (_words(article.find(f"kop/{part}")) for part in ("label", "nr"))))
    return re.sub(r"^art(?:ikel)?\.?\s*", "", said, flags=re.I).strip(" .")


def named_in(remark: str) -> dict[str, list[str]]:
    """Issue -> its articles that a remark of the editors names: "Artikelen XXII, eerste lid, en XXIIe, van Stb. 2014/216 bevatten overgangsrecht"."""
    out: dict[str, list[str]] = {}
    for kind, year, number, article in re.findall(r"\bBij (Stb|Stcrt|Trb)\.?\s*(\d{4})/(\d+) is in artikel (\w+)", remark):
        out.setdefault(f"{kind.lower()}-{year}-{number}", []).append(article)
    for listed, kind, year, number in re.findall(r"\bart(?:ikel(?:en)?|t?\.)\s((?:(?!\bart(?:ikel|\.)).)*?)\bvan (?:de |het )?(Stb|Stcrt|Trb)\.?\s*(\d{4})\s*[/,]\s*(?:nr\.?\s*)?(\d+)", remark, re.I):
        listed = re.sub(r"\b(?:onder(?:deel|delen)?|sub|lid|leden)\s+[\w°]+(?:(?:,| en)\s+[\w°](?=[,\s]))*|\b\w+\s+(?:lid|leden)\b", " ", listed)
        out.setdefault(f"{kind.lower()}-{year}-{number}", []).extend(re.findall(r"\b(?:[IVXLC]+[A-Za-z]{0,3}|\d+[a-z]{0,2}(?:[.:]\d+[a-z]{0,2})?)\b", listed))
    return out


def _names(text: str, number: str) -> bool:
    """Whether a rule names the provision compared: "de artikelen 667, 668a en 669"."""
    return bool(re.search(rf"\bart(?:ikel(?:en)?|\.)\s+(?:[\w.:]+(?:,? (?:eerste|tweede|derde|\w+de|\w+ste) lid)?(?:,| en| of| tot en met)+\s+)*(?:\d\w?:)?{re.escape(number)}(?![\w.:]*\w)", text, re.I))


@dataclass
class Found:
    titles: dict[str, str] = field(default_factory=dict)
    texts: dict[str, list[str]] = field(default_factory=dict)
    gaps: dict[str, bool] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def add(self, act: str, title: str, text: str) -> None:
        self.titles.setdefault(act, title)
        if text not in self.texts.setdefault(act, []):
            self.texts[act].append(text)


def _printed(article: Any) -> str:
    label, title = (" ".join(filter(None, (_words(article.find(f"kop/{part}")).rstrip(".") for part in parts))) for parts in (("label", "nr"), ("titel",)))
    if title.casefold() == "artikel":  # "Enig artikel"
        label, title = f"{label} {title}", ""
    label = label or "Artikel"
    return "\n".join([heading(f"{re.sub(r'\s+', '', label)} — {label}{f': {title}' if title else ''}", []), *_lines(article)])


def _rules_of_papers(changes: Iterable[Change], number: str, first: str, civil: bool, found: Found) -> None:
    """The rules on older cases and on the start, in the acts that made these changes and the decrees that started them."""
    papers: dict[str, Paper | None] = {}
    for c in changes:
        wanted: dict[str, list[str]] = {}
        for remark in c.remarks:
            for issue, articles in named_in(remark).items():
                wanted.setdefault(issue, []).extend(articles)
            if _IN_STEPS.search(remark):
                found.gaps[f"BWB's editors say that the change of {_law._iso_date(c.date)} did not start for every case on that day: {remark}"] = False
            elif _TRANSITION.search(remark) or named_in(remark):
                found.notes.append(f"BWB's editors say of the change of {_law._iso_date(c.date)}: {remark}")
        between = c.date > first
        if not c.source:
            found.gaps[f"BWB does not say which act made the change of {_law._iso_date(c.date)}, so its rules on older cases were not read"] = between
        for issue in filter(None, dict.fromkeys([c.source, c.started_by, *wanted])):
            if issue not in papers:
                if len(papers) == MAX_PAPERS:
                    found.gaps[f"{_paper_name(issue)}, which changed or started these words, was not read: this program reads {MAX_PAPERS} issues for one comparison"] = between
                    continue
                papers[issue] = paper(issue)
            issued = papers[issue]
            if issued is None:
                found.gaps[f"{_paper_name(issue)}, which changed or started these words on {_law._iso_date(c.date)}, has no text that a program can read: open https://zoek.officielebekendmakingen.nl/{issue}.html and look for its rules on older cases"] = between
                continue
            aside = []
            for article in issued.articles:
                text, amends = " ".join(_lines(article)), article.tag in ("wijzig-artikel", "wart")
                if _number(article) in wanted.get(issue, []):
                    pass
                elif amends:
                    if not (civil and re.search(r"Overgangswet nieuw B", text[:300])):
                        continue
                elif _TRANSITION.search(f"{_words(article.find('kop'))} {text}") and not _names(text, number) and re.search(r"\bartikel(?:en)? \d", text, re.I):
                    aside.append(_number(article))
                    continue
                elif _REPORT.search(text) or not _TRANSITION.search(f"{_words(article.find('kop'))} {text}") and not _START.search(text):
                    continue
                found.add(issue, issued.title, _printed(article))
            if aside:
                found.notes.append(f"{_paper_name(issue)} also has rules on older cases for other provisions, in its articles {', '.join(aside)}: https://zoek.officielebekendmakingen.nl/{issue}.html")
            for lost in [n for n in wanted.get(issue, []) if n not in map(_number, issued.articles)]:
                found.gaps[f"BWB's editors name article {lost} of {_paper_name(issue)} as a rule on older cases, and it was not found there: open https://zoek.officielebekendmakingen.nl/{issue}.html"] = between


def _rules_of_acts(law: Law, version: Version, compared: set[str], number: str, day: str, recent: str, found: Found, *, book: str = "") -> None:
    """The rules on older cases that stand in the act itself, or for the Civil Code in its transitional act (book: whose rules count there)."""
    for n in law.provisions(version):
        if n.tag != "artikel" or n.get("label-id") in compared or n.get("status") != "goed":
            continue
        text = " ".join(_lines(n))
        above = " ".join(_words(e) for e in (n.find("kop/titel"), *(a.find("kop/titel") for a in n.iterancestors())) if e is not None)
        named = _names(text, number)
        if book:
            wanted = named and re.search(rf"\bBoek {book}\b", f"{above} {text}")
        else:
            young = _day(n.get("inwerking")) > recent
            wanted = named and _TRANSITION.search(f"{above} {text}") or young and (re.search("overgangs", above, re.I) or _START.search(text) and len(text) < 1500 and not named)
        if wanted:
            found.add(law.id, law.title, _read(law, version, n, day).printed)


# ---------------- commands ----------------


def _ask(query: str) -> tuple[int, list[Any]]:
    status, body, _, _ = cached_get(
        SEARCH, params={"operation": "searchRetrieve", "version": "2.0", "x-connection": "BWB", "maximumRecords": 300, "query": query},
        headers={"Accept": "application/xml"}, timeout=60.0, ttl_s=1800, min_interval_s=1.0, tool=TOOL,  # without this header the answer comes as an error, HTTP 406
    )
    try:
        doc = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)) if status == 200 else None
    except etree.XMLSyntaxError:
        doc = None
    count = None if doc is None else doc.findtext("{*}numberOfRecords")
    if count is None or not count.isdecimal():
        die(f"the search of overheid.nl did not answer as expected (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return int(count), list(doc.iter("{http://standaarden.overheid.nl/sru}originalData"))


def find_laws(query: str) -> list[dict[str, str]]:
    """Acts by the words of their title: those in force first, then statutes before decrees and rules."""
    words = " ".join(re.findall(r"[\w.'-]+", query))
    if not re.search(r"\w", words):
        die(f"{query!r} has no words to search for", EXIT_USAGE, tool=TOOL)
    today = _law._iso_date(_law._today8())
    named = f'overheidbwb.titel all "{words}"'
    rows: dict[str, dict[str, str]] = {}
    ranks: dict[str, tuple[Any, ...]] = {}
    plain = lambda s: re.sub(r"\W+", " ", s.casefold()).strip()  # noqa: E731
    # The index has a record for each text of an act, so the acts of today are asked for by themselves.
    for over, asked in ((False, f"{named} and overheidbwb.geldigheidsdatum={today} and overheidbwb.zichtdatum={today}"), (True, named)):
        count, records = _ask(asked)
        if count > len(records):
            info(f"the search found {count} texts and {len(records)} were read: use more words of the title if the act is not listed", tool=TOOL)
        ended: dict[str, str] = {}
        for r in records:
            act, title, kind = (r.findtext(f".//{{http://purl.org/dc/terms/}}{f}") or "" for f in ("identifier", "title", "type"))
            if not re.fullmatch(r"BWBR\d{7}", act) or act in rows and act not in ended:
                continue
            until = r.findtext(".//{*}geldigheidsperiode_einddatum") or ""
            if act in ended and until <= ended[act]:
                continue
            ended[act] = until
            rows[act] = {"id": act, "title": " ".join(title.split()), "citation_url": SITE + act, **({"vigencia_agotada": "S"} if over and _day(until) < _day(today) else {})}
            changes = bool(re.search(r"\b(?:wijzig|aanpassing|invoering|verzamel|reparatie|intrekking)", title, re.I))
            ranks[act] = (plain(title) != plain(query), plain(query) not in plain(title), "vigencia_agotada" in rows[act], changes, kind not in ("wet", "rijkswet"), len(title))
    return sorted(rows.values(), key=lambda r: ranks[r["id"]])


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"No Dutch act has {a.query!r} in its title", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def _request(a: argparse.Namespace) -> tuple[Law, str]:
    found = recognise(a.id)
    if not found or found.source != "nl":
        die(f"{a.id!r} is not a Dutch act: write its number, such as BWBR0005290, or its address on wetten.overheid.nl. Find it with `fazan search --in nl WORDS`", EXIT_USAGE, tool=TOOL)
    return load(found.id), a.article or found.provision


def _never(law: Law, article: str) -> None:
    die(f"{law.title} ({law.id}) has no {article.lstrip('#')} and BWB knows of none in its past: look at {SITE}{law.id}", EXIT_NOT_FOUND, tool=TOOL)


def cmd_text(a: argparse.Namespace) -> None:
    dated = re.search(r"[?&]g=(\d{4}-\d\d-\d\d)", a.id) or re.search(r"BWBR\d{7}/(\d{4}-\d\d-\d\d)", a.id)  # the date in an address counts
    day = _law._check_date8(a.as_of or (dated[1] if dated else None), "--as-of") or _law._today8()
    law, article = _request(a)
    version, certain = law.on(day)
    if article:
        name, path = asked_for(law, article)
        found = wording(law, name, path, day) or _never(law, article)
    elif version is None:
        found = [_nothing(f"act — {law.title}", *_outside(law, day))]
    else:
        nodes = law.provisions(version)
        twice = Counter(_path(n).rpartition("/")[2] for n in nodes)
        blocks = [last if twice[last := _path(n).rpartition("/")[2]] == 1 else _path(n).strip("/").replace("/", "_") for n in nodes]
        seen: Counter[str] = Counter()
        found = []
        for n, block in zip(nodes, blocks):
            seen[block] += 1
            found.append(_read(law, version, n, day, f"{block}-{seen[block]}" if block and seen[block] > 1 else block, certain))
        if not found:
            die(f"the Basiswettenbestand has no readable text of {law.id}: look at {law.page(version)}", EXIT_NOT_FOUND, tool=TOOL)
    printed = []
    old = {}
    if not article and version and (then := law.read_then(day, version)):
        old = {n.get("label-id"): _read(law, then, n, day).plain for n in law.provisions(then)}
    for w in found:
        text = w.printed
        if article and _replaced(law, name, path, day, found)[0] or old and w.element and old.get(w.element) != w.plain:
            text = w.marked("people read other words on this day, `fazan compare` shows both")
        elif w.doubts and w.state == "in_force":
            text = w.marked("these words may not be the ones for your case, see the notes and `fazan compare`")
        printed.append(text)
    gaps = [d for w in found for d in w.doubts]
    missing = None if any(w.missing is None for w in found) else list(dict.fromkeys(m for w in found for m in w.missing or ()))
    state = found[0].state if article or len(found) == 1 else "in_force" if any(w.state == "in_force" for w in found) else found[0].state
    label = _full(law, _label(found[0].node)) if article and found[0].node is not None else article.lstrip("#") if article else None
    told = [f"NOT IN THIS TEXT: {m}" for m in missing or ()] + (["BWB does not list the changes of every part of this text"] if missing is None else []) + gaps + ([] if state == "in_force" else [state.replace("_", " ").upper()])
    for line in told:
        info(f"WARNING: {law.id}: {line}", tool=TOOL)
    source = found[0].version or version or law.versions[0]
    held = law.doc(source)
    page = law.page(found[0].version or version, found[0].node if article else None)
    head = [f"# {law.title}{f', {label}' if label else ''}", "", f"- **Act:** `{law.id}`", f"- **Citation URL:** {page}", f"- **Text of:** {_law._iso_date(day)}", f"- **Source:** {_law.CREDITS['nl']}", *(f"- **WARNING:** {line}" for line in told)]
    write_artifact(
        a.out,
        safe_filename(f"{law.id}{f'_{label}' if label else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(printed)]) + "\n",
        kind="law",
        source_url=REPOSITORY + law.address(source),
        retrieved_at=held[2],
        source_bytes=held[1],
        citation_url=page,
        version_or_as_of=day,
        extra={"id": law.id, "jurisdiction": "nl", "official": True, "article": label, "act_status": "not_yet_in_force" if state == "not_published" else state, "gaps": gaps, "unmerged_changes": missing},
    )


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    law, article = _request(a)
    if not article:
        die(f"which provision? For example `fazan compare {law.id} 5` or `fazan compare {law.id} \"bijlage 1\"`", EXIT_USAGE, tool=TOOL)
    name, path = asked_for(law, article)
    found = {day: wording(law, name, path, day) for day in sorted(set(days.values()))}
    if not any(found.values()):
        _never(law, article)
    first, last = min(found), max(found)
    gaps: dict[str, bool] = {}
    body: list[str] = []
    printed: dict[str, list[str]] = {}
    for day, held in found.items():
        if held is None:  # the list of changes does not know the name either, so nothing says why it is missing here
            held = found[day] = [_nothing(f"{re.sub(r'\s+', '', article)} — {article}", "unknown", "BWB has it on another day of this case and does not say when it came or went")]
        replaced, old = _replaced(law, name, path, day, held)
        if replaced:
            gaps[replaced] = False
        for w in held:
            gaps |= {d: False for d in w.doubts}
            gaps |= {f"the text for {_law._iso_date(day)} does not hold this change: {m}. Its words can stand in the notes below that text; if not, read that act": False for m in w.missing or ()}
            if w.missing is None:
                gaps[f"BWB lists no changes of this provision, so nothing shows whether its text for {_law._iso_date(day)} is complete"] = True
            if w.unread:
                gaps[f"the words of {_law._iso_date(day)} are not known: {w.unread}. Look at {law.page(w.version, w.node)}"] = True
        if len(held) > 1:
            gaps[f"for {_law._iso_date(day)} BWB prints this provision more than once: say which text is yours"] = False
        printed.setdefault("\n\n".join([*(w.printed for w in held), *(["\n".join(old)] if old else [])]), []).append(day)
    for words, same in printed.items():
        body += [*(f"{SECTION}{day} ({n})" for day in same for n, d in days.items() if d == day), "", words, ""]
    held_nodes = [w for ws in found.values() for w in ws if w.node is not None]
    elements = {w.element for w in held_nodes} | {e for e, _ in law.called(name)}
    if len({w.element for w in held_nodes}) > 1:
        gaps[f"another provision had this number before: BWB does not treat the texts of {', '.join(_law._iso_date(d) for d, ws in found.items() if ws[0].node is not None)} as one article. Look for the older or newer number of yours"] = False
    recent = str(int(first) - applicable.RECENT)
    history = sorted((c for e in elements for c in law.changes(e) or []), key=lambda c: c.date, reverse=True)
    notes = [f"already published: {c.told}" for c in reversed(history) if not c.date or c.date > last]
    if bills := list(dict.fromkeys(b for e in elements for b in law.bills(e))):
        notes.append(f"bills before parliament would change it: {', '.join(f'Kamerstukken {b}' for b in bills)}")
    dated = [c for c in history if recent < c.date <= last]
    dated.sort(key=lambda c: c.date <= first)  # those between the dates of the case first
    rules = Found()
    number = re.sub(r"^artikel", "", name)
    _rules_of_papers([c for c in dated if "nieuwe-regeling" not in c.kinds], number, first, bool(law.book), rules)
    newest = law.on(last)[0] or max(law.versions, key=lambda v: (v.valid, v.order))
    _rules_of_acts(law, newest, elements, number, last, recent, rules)
    changed = any(c.date > first for c in dated)
    if law.book and changed:
        other = load(CIVIL_CODE_TRANSITION)
        if (current := other.on(last)[0]) is not None:
            _rules_of_acts(other, current, set(), number, last, recent, rules, book=law.book)
        notes.append(f"{other.title} ({other.id}) says for each book of the Civil Code which older facts it covers. Only its articles that name this provision are below")
    gaps |= rules.gaps
    printed_rules = [part for act, title in rules.titles.items() for part in (f"## {act}: {title}", "", *(t + "\n" for t in rules.texts[act]))]
    later = any(first < d for ts in rules.texts.values() for t in ts for d in applicable.rule_dates("\n".join(x for x in t.splitlines() if not x.startswith((">", "#")))))
    shown = max(held_nodes, key=lambda w: w.version.order, default=None) if held_nodes else None
    label = _full(law, _label(shown.node)) if shown else next((_full(law, c.label) for _, c in reversed(law.called(name))), article)
    return applicable.Comparison(
        act=law.id,
        article=label,
        title=f"{law.title}, {label}",
        body=[*body, RULES, "", *printed_rules],
        act_status={event: found[day][0].state for event, day in days.items()},
        differs=len({"\n".join(w.plain for w in ws) for ws in found.values()}) > 1 or later and changed,
        changing_acts=[{"id": act, "rules": len(rules.texts[act])} for act in rules.titles],
        gaps=gaps,
        source_url=REPOSITORY + law.address(newest),
        citation_url=law.page(shown.version if shown else None, shown.node if shown else None),
        notes=list(dict.fromkeys([*notes, *rules.notes])),
        recent=list(rules.titles),
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("nl", help="Dutch law from the Basiswettenbestand (wetten.overheid.nl): acts, decrees and ministerial rules").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find an act by the words of its title, in Dutch")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day")
    p.add_argument("id", help="BWBR0005290, or an address on wetten.overheid.nl, also of one article")
    p.add_argument("--article", help='5, 7:668a (Civil Code), 5:20, 3.111, "bijlage 1"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the rules on older cases from the Staatsblad", comparison)
    p.add_argument("id")
    p.add_argument("--article", help='5, 7:668a (Civil Code), 5:20, 3.111, "bijlage 1"')
