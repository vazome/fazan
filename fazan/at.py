"""Austrian federal law from RIS, the legal information system of the Federal Chancellery (CC BY 4.0): `fazan law at search|text|applicable`.

RIS keeps one document for each wording of a provision, with its first and last day. It files the transitional articles of an
amending act under the law they change, and its editors point to them. The publisher allows one request every two seconds
and none side by side.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, timedelta
import json
import re
import threading
from typing import Any, Iterable

from lxml import etree, html

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, now_iso, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note

TOOL = "law"
API = "https://data.bka.gv.at/ris/api/v2.6/Bundesrecht"
SITE = "https://www.ris.bka.gv.at/"
WHOLE = "https://ris.bka.gv.at/GeltendeFassung.wxe"  # the address the API itself gives for a whole act
NOTE = note("RIS")
IMAGE = "[IMAGE: see the page]"
SIGN = "[SIGN: see the page]"
MAX_RULES = 12  # provisions read for the rules of one comparison
LATER = "CHECK: RIS may show later words for this date"
MAX_GAZETTES = 8  # new gazettes opened to see whether they change the law
COMPLETE_SINCE = "20040101"  # since then the gazette itself is electronic, so a law without a recorded start of its file has every wording
_ONE_BY_ONE = threading.Lock()
_GAZETTE = re.compile(r"\b((?:BGBl|StGBl|RGBl|JGS|dRGBl)\.?(?: (?:I{1,3}))?(?: Nr\.| S)? ?|LGBl\.? ?(?:für \w+ )?(?:Nr\.? ?)?)(\d+/\d{4})")


@dataclass(frozen=True)
class Book:
    """A collection of laws in RIS, and what its fields are called: the federal one, or that of a state in `at_states`."""

    code: str = "at"
    name: str = ""  # of the state
    api: str = API
    laws: str = "BrKons"
    part: str = "Bundesrecht"
    page: str = "Bundesnormen"  # in the addresses of the site
    gazettes: str = "BgblAuth"
    gazette_number: str = "Bgblnummer"
    chosen: tuple[tuple[str, str], ...] = ()  # what each search has to say to stay in this collection
    acts: tuple[str, ...] = ("BG", "BVG")  # the kinds that are acts of a parliament

    def norms(self, number: str = "", *, pages: int = 0, **asked: str) -> list[Norm]:
        """The wordings a search finds. One that ends before it begins was never in force: a later act stopped it."""
        found = [_norm(hit, self) for hit in _ask(self.laws, pages=pages, api=self.api, **dict(self.chosen), **({"Gesetzesnummer": number} if number else {}), **asked)]
        if number and any(n.law != number for n in found):
            die(f"RIS answered with other laws than {number}; try again later", EXIT_UPSTREAM, tool=TOOL)
        if undated := next((n for n in found if not n.begins), None):
            die(f"RIS gives no start date for {undated.label} ({undated.page}), so no wording can be tied to a day", EXIT_UPSTREAM, tool=TOOL)
        return sorted((n for n in found if not n.ends or n.begins <= n.ends), key=lambda n: (n.begins, n.id))


# ---------------- names ----------------


@dataclass(frozen=True)
class Place:
    """A provision as it is named: "§ 16a", "Art. 7", "Art. 3 § 2", "Anl. 1", and the gazette of an amending act that wrote it."""

    article: str = ""
    section: str = ""
    annex: str | None = None
    gazette: str = ""  # "59/2021"

    @property
    def label(self) -> str:
        if self.annex is not None:
            return f"Anl. {self.annex}".strip()
        return " ".join(filter(None, [f"Art. {self.article}" if self.article else "", f"§ {self.section}" if self.section else ""]))


_NUMBER = r"\d+(?: ?[a-z]{1,2})?(?![a-z])"
_PLACE = re.compile(
    rf"(?:Art(?:ikel|\.)? ?(?P<article>{_NUMBER}|[IVXLC]+(?: ?[a-z])?)\b)? ?,? ?(?:(?:§+|Paragraph|Paragraf|par\.) ?(?P<section>{_NUMBER}))?"
    rf"|(?P<bare>{_NUMBER})|(?:Anl(?:age|\.)?|Anhang) ?(?P<annex>[\w./-]*)",
    re.I,
)
_PART = re.compile(r"[ ,]*(?:\((?!Anm)|\b(?:Abs(?:atz\b|\.| )|Z(?:iffer|\.)?(?= ?\d)|lit\.?|Satz)\s?).*")


def _arabic(number: str) -> str:
    """RIS writes Art. II as Art. 2."""
    number = number.replace(" ", "")
    roman = re.fullmatch(r"([IVXLC]+)([a-z]?)", number)
    if not roman:
        return number.lower() if number[:1].isdigit() else number
    values = [{"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}[c] for c in roman[1]]
    return f"{sum(-v if v < max(values[n:]) else v for n, v in enumerate(values))}{roman[2]}"


def place(text: str) -> Place | None:
    """A provision named the way people write it, without its paragraphs. A bare number has only `section`."""
    text = " ".join(text.split())
    gazette = _GAZETTE.search(text)
    text = _PART.sub("", text[: gazette.start()] if gazette else text).strip(" ,;.")
    found = _PLACE.fullmatch(text)
    if not found or not text:
        return None
    if found["annex"] is not None:
        return Place(annex=found["annex"].lower(), gazette=gazette[2] if gazette else "")
    return Place(_arabic(found["article"] or ""), _arabic(found["section"] or found["bare"] or ""), gazette=gazette[2] if gazette else "")


def _key(label: str) -> str:
    return re.sub(r"\s+", "", label).lower()


# ---------------- the lists of RIS ----------------


@dataclass(frozen=True)
class Norm:
    """One wording of a provision, as the list of RIS describes it."""

    id: str
    law: str
    label: str  # "§ 16a"
    title: str  # of the law
    kind: str  # of the law: BG, BVG, V, ...
    begins: str
    ends: str
    stem: str  # the gazette of the act this provision was first published in: "BGBl. Nr. 520/1981"
    changed_by: str  # the gazette of the act that wrote this wording: "BGBl. I Nr. 176/2023"
    repealed: bool  # that act did not write the wording, it ended it
    transitional: str  # "ÜR" for a transitional provision of an amending act, "EG" for a note on EU law
    notes: tuple[str, ...]
    page: str
    xml: str
    attached: tuple[str, ...]  # files that hold a part of the text, such as an annex in PDF
    history: str = ""  # of the head of a law: every act that changed it
    abbreviation: str = ""
    published: str = ""  # when RIS took it up; older documents do not say it
    ended_by: bool = False  # `changed_by` is the act that ended this wording

    def covers(self, day: str) -> bool:
        return self.begins <= day and (not self.ends or day <= self.ends)

    @property
    def block(self) -> str:
        """The name of the provision in our headings. Two amending acts can both have an "Art. 9"."""
        name = re.sub(r"[^\w/.-]+", "-", self.label.replace("§ ", "p").replace("Art. ", "art").replace("Anl. ", "anl")).strip("-")
        return f"{name}-{re.sub(r'\W+', '-', self.stem)}" if self.transitional else name

    @property
    def name(self) -> str:
        return f"{self.label} ({self.stem})" if self.transitional else self.label


def _get(url: str, **how: Any) -> tuple[int, bytes, dict[str, str], str]:
    with _ONE_BY_ONE:
        return cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL, **how)


def _list(value: Any) -> list[Any]:
    """One hit is an object, several are a list."""
    return value if isinstance(value, list) else [] if value is None else [value]


def answer(application: str, page: int, *, api: str = API, **asked: str) -> tuple[list[dict[str, Any]], int, int, str]:
    """(the hits on one page of a search, how many there are in all, the page RIS says it gave, the address asked).

    RIS says nothing of a parameter it does not know, so the callers look at what came back."""
    status, body, _, url = _get(api, params={"Applikation": application, **asked, "DokumenteProSeite": "OneHundred", "Seitennummer": str(page)})
    try:
        result = json.loads(body)["OgdSearchResult"] if status == 200 else {}
        if "Error" in result:
            die(f"RIS refused the search {url}: {result['Error'].get('Message', '')[:300]}", EXIT_UPSTREAM, tool=TOOL)
        found = result["OgdDocumentResults"]
        return [hit["Data"] for hit in _list(found.get("OgdDocumentReference"))], int(found["Hits"]["#text"]), int(found["Hits"]["@pageNumber"]), url
    except (ValueError, KeyError, TypeError, AttributeError):
        die(f"RIS gave no list for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    raise AssertionError("unreachable")


def _ask(application: str, *, pages: int = 0, api: str = API, **asked: str) -> list[dict[str, Any]]:
    """Every hit of a search, or those of its first pages."""
    out: list[dict[str, Any]] = []
    for page in range(1, 100):
        hits, total, at, url = answer(application, page, api=api, **asked)
        out += hits
        if at == page and (len(out) >= total or page == pages):
            if len(out) < total:
                info(f"WARNING: RIS has {total} hits and only {len(out)} were read: use more words", tool=TOOL)
            return out
        if not hits or at != page:
            break
    die(f"RIS announced more hits than it gave for {url}; try again later", EXIT_UPSTREAM, tool=TOOL)
    raise AssertionError("unreachable")


def _words(marked: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", marked).split())


def _norm(data: dict[str, Any], book: Book) -> Norm:
    meta = data["Metadaten"]
    federal = meta[book.part]
    own = federal[book.laws]
    if book.name and federal.get("Bundesland") != book.name:  # RIS says nothing of a state it does not understand
        die(f"RIS answered with a law of {federal.get('Bundesland')} and not of {book.name}; try again later", EXIT_UPSTREAM, tool=TOOL)
    day = lambda key: str(own.get(key) or "").replace("-", "")  # noqa: E731
    gazette = lambda kind: " ".join(f"{own.get(kind + 'Publikationsorgan') or ''} {own.get(kind + 'Bgblnummer') or ''}".split())  # noqa: E731
    files = _list((data.get("Dokumentliste") or {}).get("ContentReference"))
    addresses = [(f.get("ContentType"), u["DataType"], u["Url"]) for f in files for u in _list((f.get("Urls") or {}).get("ContentUrl"))]
    number = meta["Technisch"]["ID"]
    stem = gazette("Stammnorm")
    title = _words(federal.get("Kurztitel") or "")
    transitional = str(own.get("Uebergangsrecht") or "")
    if book.name and (transitional or re.search(r" ÜR(?: \d+)?$", title)):  # a state files such an article as if the first act had it
        title, transitional, stem = re.sub(r" ÜR(?: \d+)?$", "", title), "ÜR", gazette("Novellen") or stem
    relation, year = str(own.get("NovellenBeziehung") or ""), re.search(r"/(\d{4})$", gazette("Novellen"))
    repealed = relation.startswith(("aufgehoben", "wiederverlautbart") if book.name else "aufgehoben")
    return Norm(
        id=number,
        law=str(own.get("Gesetzesnummer") or ""),
        label=" ".join(str(own.get("ArtikelParagraphAnlage") or "").split()),
        title=title,
        kind=str(own.get("Typ") or ""),
        begins=day("Inkrafttretensdatum"),
        ends=day("Ausserkrafttretensdatum"),
        stem=stem,
        changed_by=gazette("Novellen") or stem,
        repealed=repealed,
        transitional=transitional,
        notes=tuple(filter(None, (_words(part) for key in ("Beachte", "Anmerkung") for part in re.split(r"<br\s*/?>\s*(?=\d+\. )", str(own.get(key) or ""))))),
        page=re.sub(r"^https?://(?:www\.)?ris\.bka", "https://www.ris.bka", federal.get("Eli") or own.get("Eli") or f"{SITE}Dokument.wxe?Abfrage={book.page}&Dokumentnummer={number}"),
        xml=next((url for kind, form, url in addresses if kind == "MainDocument" and form == "Xml"), ""),
        attached=tuple(url for kind, _, url in addresses if kind == "Attachment"),
        history=str(own.get("Aenderung") or ""),
        abbreviation=str(own.get("Abkuerzung") or ""),
        published=str((meta.get("Allgemein") or {}).get("Veroeffentlicht") or "").replace("-", ""),
        # Some states name at a wording the act that ended it, which is younger than its first day.
        ended_by=repealed or bool(book.name and year and year[1] > day("Inkrafttretensdatum")[:4]),
    )


def _span(kind: str, first: str, last: str = "") -> dict[str, str]:
    return {"Abschnitt.Von": first, "Abschnitt.Bis": last or first, "Abschnitt.Typ": kind}


@dataclass(frozen=True)
class Law:
    number: str
    heads: tuple[Norm, ...]  # RIS files the head of a law as its § 0
    book: Book = Book()

    @property
    def id(self) -> str:
        return f"{self.book.code}/{self.number}"

    @property
    def title(self) -> str:
        return self.heads[-1].title if self.heads else self.id

    @property
    def starts(self) -> str:
        return min((h.begins for h in self.heads), default="")

    @property
    def page(self) -> str:
        return f"{SITE}GeltendeFassung.wxe?Abfrage={self.book.page}&Gesetzesnummer={self.number}"

    @property
    def known_since(self) -> str:
        """The day from which RIS has every wording: it took up older laws as they stood on the day its editors note."""
        told = [re.search(r"Erfassungsstichtag: (\d{1,2})\. ?(\d{1,2})\. ?(\d{4})", n) for h in self.heads for n in h.notes]
        days = [f"{m[3]}{int(m[2]):02d}{int(m[1]):02d}" for m in told if m]
        return max(days, default=COMPLETE_SINCE)

    # What a state answers in another way, see `at_states`.

    def about(self, **asked: str) -> list[Norm]:
        """The wordings of its provisions that a search finds."""
        return self.book.norms(self.number, **asked)

    def absence(self, norms: list[Norm], day: str) -> tuple[str, str, tuple[tuple[str, bool], ...]]:
        """(state, mark, open points) of a provision that has no wording for a day."""
        before, after = [n for n in norms if n.begins <= day], [n for n in norms if n.begins > day]
        if before:
            return "not_in_force", f"NOT IN FORCE on this date: the last wording ended on {max(n.ends for n in before)}" + (f", the next starts on {after[0].begins}" if after else ""), ()
        nearest = after[0]
        if self.starts and self.starts <= day < self.known_since:
            told = f"on {_day(day)} {self.title} was in force, but the first wording of {nearest.label} in RIS starts on {_day(nearest.begins)}, and RIS does not hold every older one. Look in the gazette of the time: {self.page}"
            return "unknown", f"CHECK: RIS has no wording this old, its first one starts on {nearest.begins}", ((told, True),)
        return "not_yet_in_force", f"NOT YET IN FORCE on this date: starts {nearest.begins}", ()

    def doubt(self, norm: Norm, day: str) -> str:
        """Why the words of this wording may be later than the day. "" when nothing says so."""
        return ""

    def filed(self, acts: set[str]) -> list[tuple[Place, bool]]:
        """The articles of these amending acts that RIS files under the law, when nothing at the wording points to them. The form is that of `_references`."""
        return []

    def missing(self, day: str) -> list[str]:
        """What a text of the whole act for a day may lack."""
        return []

    def stems(self, norms: Iterable[Norm]) -> dict[str, re.Pattern[str]]:
        """What to search the new gazettes for, and how a line of a gazette names this law."""
        stems = {h.stem for h in self.heads[-1:]} or {n.stem for n in norms if not n.transitional}
        return {stem.split()[-1]: re.compile(rf"{re.escape(stem)}(?!\d)") for stem in filter(None, stems)}

    def passes_over(self, number: str, kind: str, listed: str) -> bool:
        """Whether a new gazette does not have to be read: RIS lists its change, or it cannot change this law."""
        known = {m[1].replace(" ", "") + m[2] for m in _GAZETTE.finditer(listed)}
        regulation = bool(self.heads) and self.heads[-1].kind.startswith("V")
        return number.replace(" ", "") in known or not number.startswith("BGBl. I Nr.") and not regulation  # only part I holds acts

    def undone(self, root: Any, named: re.Pattern[str]) -> list[list[Line]]:
        """The lines of a gazette that tell of the law without an instruction to change it, but mean that its words are no longer right."""
        return []

    def address(self, gazette: str) -> str:
        found = re.fullmatch(r"BGBl\. (?:(I{1,3}) )?Nr\. (\d+)/(\d{4})", gazette)
        return f"{SITE}eli/bgbl/{f'{found[1]}/' if found[1] else ''}{found[3]}/{found[2]}" if found else gazette


def _law_of(number: str) -> Law:
    return Law(number, tuple(n for n in Book().norms(number, **_span("Paragraph", "0")) if n.label == "§ 0"))


def _wordings(law: Law, article: str) -> list[Norm]:
    """Every wording of the provision that was asked for."""
    asked = place(article)
    if asked is None:
        die(f"{article!r} is not a provision: write 16a, \"Art. 7\", \"Art. 3 § 2\" or \"Anlage 1\"", EXIT_USAGE, tool=TOOL)
    if asked.annex is not None:
        digits = re.match(r"\d+", asked.annex)
        found = law.about(**(_span("Anlage", digits[0]) if digits else {"Suchworte": "Anlage"}))
    elif asked.section:
        found = law.about(**_span("Paragraph", re.match(r"\d+", asked.section)[0]))
    else:
        found = law.about(**_span("Artikel", re.match(r"\d+", asked.article)[0])) if asked.article[:1].isdigit() else []
    named = [n for n in found if _key(n.label) == _key(asked.label)]
    if not named and re.fullmatch(_NUMBER, article.strip(), re.I):  # "7" in a law of articles, such as the B-VG
        named = [n for n in law.about(**_span("Artikel", re.match(r"\d+", asked.section)[0])) if _key(n.label) == _key(f"Art. {asked.section}") and not n.transitional]
    if asked.gazette:
        named = [n for n in named if n.stem.endswith(f" {asked.gazette}")]
    elif own := [n for n in named if not n.transitional]:
        named = own  # an amending act can have an article of the same number
    if len({n.block for n in named}) > 1:
        die(f"{law.id} holds {asked.label} of several amending acts: write one of {', '.join(sorted({f'"{n.label}, {n.stem}"' for n in named}))}", EXIT_USAGE, tool=TOOL)
    if named:
        return named
    if not law.heads and not found and not law.about(**_span("Artikel", "1")):
        die(f"RIS has no law with the number {law.number}. Find it with `fazan search --in at WORDS`", EXIT_NOT_FOUND, tool=TOOL)
    near = sorted({f'"{n.label}"' for n in found if not n.transitional and asked.section and re.search(rf"§ {re.escape(asked.section)}$", n.label)})
    if near and not asked.article:
        die(f"in {law.id} a section is named with its article: write one of {', '.join(near)}", EXIT_USAGE, tool=TOOL)
    die(f"{law.id} ({law.title}) has no {asked.label} in RIS: look at {law.page}", EXIT_NOT_FOUND, tool=TOOL)
    raise AssertionError("unreachable")


# ---------------- the words of a document ----------------

# Both forms of a text, the XML of one provision and the page of a whole act, are first turned into lines with these signs.
_GLUE, _HEAD, _CELL, _SLANT, _UPRIGHT = "\x00", "\x01", "\x02", "\x03", "\x04"
_SIGNS = {"nbsp": " ", "tab": " ", "br": " ", "gdash": "-", "abstand": "\n", "binary": f" {IMAGE} ", "img": f" {IMAGE} ", "inhaltsvz": "", "col": "", "hr": "\n", "a": "", "colgroup": "", "amp": "&", "aw": "", "wechsel": ""}
_LINES = {"absatz", "listelem", "schlussteil", "tr", "li", "p", "div", "table", "liste", "ol", "ul", "h5"}


def _raw(node: Any) -> str:
    if not isinstance(node.tag, str):
        return ""
    name, classes = etree.QName(node).localname, (node.get("class") or "").split()
    if name in ("kzinhalt", "fzinhalt") or {"sr-only", "onlyScreenreader"} & {*classes}:
        return ""
    if name == "binary" or not len(node) and not (node.text or "").strip():
        if name in _SIGNS:
            return _SIGNS[name]
        # An empty box is nothing, but an empty sign that is not known here would be a word lost.
        return "" if name in _LINES | {"span", "td", "th", "i", "n", "super", "sub", "u", "symbol", "gldsym", "ueberschrift", "h4", "feld"} else SIGN if not node.text else node.text
    inside = (node.text or "") + "".join(_raw(child) + (child.tail or "") for child in node)
    if name in ("gldsym", "symbol") or any(c.startswith(("GldSymbol", "SymE", "Absatzzahl")) and c != "GldSymbolFloatLeft" for c in classes):
        return f"{'' if name == 'span' else chr(10)}{' '.join(inside.split())}{_GLUE}" if name != "gldsym" else f"{inside}{_GLUE}"
    if name == "ueberschrift" or any(c.startswith("Ueberschr") for c in classes):
        return f"\n{_HEAD}{' '.join(inside.split())}\n"
    if name in ("td", "th"):
        return f"{' '.join(inside.split())}{_CELL}"
    if name == "tr":
        return f"\n{' | '.join(cell.strip() for cell in inside.split(_CELL)[:-1])}\n"
    if name == "i" or "Kursiv" in classes:
        return f"{_SLANT}{inside}{_UPRIGHT}"
    return f"\n{inside}\n" if name in _LINES else inside


_REMARK = re.compile(r"\(Anm\.?(?: ?:| \d+\)|[^()]{0,20}:)(?:(?<=\))|[^()]*(?:\([^()]*(?:\([^()]*\)[^()]*)*\)[^()]*)*\))")


@dataclass(frozen=True)
class Text:
    title: str
    lines: tuple[str, ...]
    remarks: tuple[str, ...]  # what the editors wrote among the words of the law


def _text(raw: str) -> Text:
    titles, lines, remarks = [], [], []
    aside = False  # inside a remark that runs over several slanted lines, such as the amounts of today under the old ones
    for line in re.sub(rf"\s*{_GLUE}\s*", " ", raw).split("\n"):
        slanted = bool(line.strip()) and not re.search(r"\w", re.sub(rf"{_SLANT}[^{_UPRIGHT}]*{_UPRIGHT}", "", line))
        headed = line.startswith(_HEAD)
        line = " ".join(re.sub(rf"[{_HEAD}{_SLANT}{_UPRIGHT}]", "", line).split())
        if not line:
            continue
        running, aside = aside, slanted and (aside or bool(re.match(r"\(?_{3,}|\(?Anm\b", line)))
        if aside:
            line = line.replace("_", "").strip()
            if running and remarks:
                remarks[-1] = f"{remarks[-1]} {line}".strip("( ")
            else:
                remarks.append(line)
            continue
        found = _REMARK.findall(line)
        remarks += [r for r in found if not re.fullmatch(r"\(Anm\.? \d+\)", r)]
        line = " ".join(re.sub(r" (?=[,.;:)])", "", _REMARK.sub(" ", line)).split()) if found else line
        if line:
            (titles if headed and not lines else lines).append(line)
    return Text(" / ".join(titles), tuple(lines), tuple(remarks))


@dataclass(frozen=True)
class Page:
    text: Text
    url: str
    retrieved: str
    body: bytes


def _parsed(body: bytes, status: int, url: str) -> Any:
    try:
        root = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)) if status == 200 else None
    except etree.XMLSyntaxError:
        root = None
    if root is None or etree.QName(root).localname != "risdok":
        die(f"RIS gave no text for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return root


def _fields(root: Any) -> dict[str, list[Any]]:
    """The parts of a document by the title RIS prints above each: "Inkrafttretensdatum", "Text", ..."""
    out: dict[str, list[Any]] = {}
    at = ""
    for part in (part for section in root.iter("{*}abschnitt") for part in section):
        if isinstance(part.tag, str) and etree.QName(part).localname == "ueberschrift" and part.get("typ") == "titel" and not part.get("ct"):
            at = "".join(part.itertext()).strip()
        else:
            out.setdefault(at, []).append(part)
    return out


def _read(norm: Norm) -> Page:
    if not norm.xml:
        die(f"RIS names no text for {norm.label}: open {norm.page}", EXIT_UPSTREAM, tool=TOOL)
    status, body, headers, url = _get(norm.xml)
    root = _parsed(body, status, norm.xml)
    fields = _fields(root)
    said = lambda name: " ".join(" ".join("".join(e.itertext()) for e in fields.get(name, [])).split())  # noqa: E731
    # Not every document prints its number, but each one says which provision it holds and since when.
    if said("Dokumentnummer") not in ("", norm.id) or _key(said("§/Artikel/Anlage")) != _key(norm.label) or said("Inkrafttretensdatum") != ".".join(reversed(_day(norm.begins).split("-"))):
        die(f"RIS sent another document than {norm.id} for {url}; try again later", EXIT_UPSTREAM, tool=TOOL)
    return Page(_text("".join(_raw(part) for part in fields.get("Text", []))), url, headers[RETRIEVED_AT], body)


# ---------------- a provision on a day ----------------


def _day(day: str) -> str:
    return _law._iso_date(day)


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force or unknown
    printed: str
    plain: str  # to compare two dates
    norm: Norm  # the one read, or the nearest when there is none for the day
    page: Page | None = None
    gaps: tuple[tuple[str, bool], ...] = ()


def _named(norm: Norm, text: Text) -> str:
    """The provision with its title. Some states print its number as a line of the title."""
    title = " / ".join(part for part in text.title.split(" / ") if _key(part) not in (_key(norm.label), ""))
    return f"{norm.name}: {title}" if title else norm.name


def _printed(norm: Norm, text: Text, marks: Iterable[str] = (), *, twin: bool = False) -> str:
    """twin: several texts on one day, each under a name of its own."""
    checks = [*marks, *(["CHECK: a part of this provision is only in an attached file"] if norm.attached else []), *([] if text.lines else ["CHECK: RIS shows no words here, see the page"])]
    head = heading(f"{norm.block}{f'-{norm.id}' if twin else ''} — {_named(norm, text)}", [f"in force since {norm.begins}", *checks])
    told = [*norm.notes, *text.remarks, *(f"attached file: {url}" for url in norm.attached)]
    return "\n".join([head, *text.lines, "", *(NOTE + t for t in told)]).rstrip()


def _wording(law: Law, norms: list[Norm], day: str) -> list[Wording]:
    """What the provision said on a day. Several when RIS has more than one text for it."""
    valid = [n for n in norms if n.covers(day)]
    if not valid:
        nearest = next((n for n in reversed(norms) if n.begins <= day), norms[0])
        state, mark, gaps = law.absence(norms, day)
        return [Wording(state, heading(f"{nearest.block} — {nearest.name}", [mark]) + "\n[no words on this date]", state, nearest, gaps=gaps)]
    out = []
    for n in valid:
        page = _read(n)
        several = [f"CHECK: RIS has {len(valid)} texts for this date"] if len(valid) > 1 else []
        doubt = law.doubt(n, day)
        gaps = tuple((g, k) for g, k, so in (
            (f"RIS has {len(valid)} texts of {n.label} for {_day(day)}: compare them on the site, {n.page}", True, bool(several)),
            (f"a part of {n.label} is only in an attached file, which was not read: {', '.join(n.attached)}", False, bool(n.attached)),
            (doubt, True, bool(doubt)),
        ) if so)
        out.append(Wording("in_force", _printed(n, page.text, [*several, *([LATER] if doubt else [])], twin=len(valid) > 1), "\n".join(page.text.lines), n, page, gaps))
    return out


# ---------------- changes RIS has not worked in ----------------


@dataclass(frozen=True)
class Changing:
    """A new gazette that changes the law and is not in the list of changes RIS prints at its head."""

    told: str
    open: bool  # it changes the provision by the day, or nobody can tell that it does not
    starts: str = ""  # the day from which it changes the provision, when that is after the day asked for


def _pending(law: Law, norms: Iterable[Norm], day: str, asked: Place | None = None) -> list[Changing] | None:
    """New acts that change the law and are not in the list of changes RIS prints at its head. None: too many to look through.

    asked: the provision they have to touch. Without it each of them counts.
    RIS works a change in within weeks, so only the gazettes of the last year are searched, and none for a day before them."""
    today = date.fromisoformat(_day(_law._today8()))
    since = (today - timedelta(days=365)).isoformat()
    if _day(day) < since:
        return []
    book = law.book
    listed = " ".join([h.history + " " + h.changed_by for h in law.heads] + [n.changed_by for n in norms])
    out, opened = [], 0
    for word, named in law.stems(norms).items():
        for hit in _ask(book.gazettes, api=book.api, Suchworte=f"'{word}'", **dict(book.chosen), **{"Kundmachung.Von": since}):
            federal = hit["Metadaten"][book.part]
            told = federal[book.gazettes]
            number, issued = told[book.gazette_number], told.get("Ausgabedatum") or federal.get("Kundmachungsdatum") or ""
            if issued < since or law.passes_over(number, told.get("Typ") or "", listed):
                continue
            opened += 1
            if opened > MAX_GAZETTES:
                return None
            url = next((u["Url"] for f in _list(hit["Dokumentliste"]["ContentReference"]) if f["ContentType"] == "MainDocument" for u in _list(f["Urls"]["ContentUrl"]) if u["DataType"] == "Xml"), "")
            status, body, _, _ = _get(url)
            root = _parsed(body, status, url)
            parts = _changing_parts(root, named, law) or law.undone(root, named)
            if parts:
                name = f"{number} of {issued}, {_words(federal.get('Kurztitel') or '')[:160]} ({federal.get('Eli') or told.get('EuropeanLegislationIdentifier') or url})"
                touching = [part for part in parts if asked is None or _touches(part, asked)]
                starts = [_later(part, asked, day) if asked else "" for part in touching]
                out.append(Changing(name, bool(touching) and not all(starts), min(starts) if touching and all(starts) else ""))
    return out


@dataclass(frozen=True)
class Line:
    """A paragraph of a gazette."""

    kind: str  # as RIS calls it: novao1 is an instruction, abs a paragraph of the law, promkleinlsatz opens the changes of one law
    words: str


_DONE = r"(?:geändert|aufgehoben|eingefügt|angefügt|ersetzt|außer Kraft)"


def _changing_parts(root: Any, named: re.Pattern[str], law: Law) -> list[list[Line]]:
    """The parts of a gazette that change this law, each from the line that names the law to the line that names the next one.

    A gazette also names a law it does not change: "gemäß § 165 des Strafgesetzbuches, BGBl. Nr. 60/1974"."""
    lines = [Line(e.get("typ") or "", words) for e in root.iter("{*}absatz", "{*}ueberschrift", "{*}listelem", "{*}td") if (words := " ".join("".join(e.itertext()).split()))]
    out: list[list[Line]] = []
    lead = ""  # "Folgende Gesetze werden aufgehoben:", with the laws in a list below it
    inside = False
    for line in lines:
        opens = line.kind == "promkleinlsatz" or not line.words.startswith("„") and bool(re.search(r"\b(?:wird|werden)\b[^:]{0,60}\bgeändert:", line.words)) and bool(_GAZETTE.search(line.words))
        at = named.search(line.words)
        done = at and (re.search(rf"\b(?:wird|werden|tritt|treten)\b.{{0,120}}?\b{_DONE}", line.words[at.end() :]) or line.kind == "" and re.search(r"\b(?:geändert|aufgehoben|außer Kraft)", lead))
        if done and at and not _another_law(line.words[: at.start()], law):
            out.append([])
            inside = True
        elif opens:
            inside = False
        if inside:
            out[-1].append(line)
        lead = line.words if line.words.endswith(":") else lead if not line.kind else ""  # an item of a list has no kind
    return out


def _another_law(named: str, law: Law) -> bool:
    """Whether the words before the gazette name another law: the Fremdenpolizeigesetz and the Asylgesetz were made by one and the same."""
    longest = max(re.findall(r"\w+", law.title), key=len, default="").lower()
    if not longest or longest[:-2] in named.lower() or any(h.abbreviation and re.search(rf"(?<!\w){re.escape(h.abbreviation)}(?!\w)", named) for h in law.heads):
        return False
    return any(h.abbreviation for h in law.heads) and bool(re.search(r"[(–-] ?\w*[A-ZÄÖÜ]\w*[A-ZÄÖÜ][\w-]*(?: \d{4})?\)?\W*$", named))


_OWN_NAME = re.compile(r"\b(?:Inhaltsverzeichnis|Titel des|Titel lautet|Kurztitel|Langtitel|Abkürzung|Promulgationsklausel)")
# "§§ 11 ff.", "im gesamten Gesetz", "in allen übrigen Bestimmungen": more places than the numbers in the instruction.
_MORE_PLACES = re.compile(r"\d\w* ?ff?\.|\b(?:gesamte[nrs]?|ganze[nrs]?|alle[nr]?|übrigen|sämtliche[nrs]?|(?:nach)?folgenden §+)(?!\w)")
_ANY_PLACE = re.compile(r"§|\bArt(?:ikel|\.)|\bAnl(?:age|\.)|\bAnhang")


def _touches(part: list[Line], asked: Place) -> bool:
    """Whether a part of a gazette changes a provision, or can. An instruction that names no provision at all can be about any."""
    ordered = [line for line in part[1:] if line.kind.startswith("novao")]
    if not ordered:
        return True
    # Only words outside quotation marks are the instruction itself, and "§§ 10–14" is "§§ 10 bis 14".
    if any(_MORE_PLACES.search(re.sub(r"„[^“”]*[“”]", "", line.words)) or names(re.sub(r"(\d[a-z]?) ?[-–—] ?(?=\d)", r"\1 bis ", line.words), asked) for line in ordered):
        return True
    if any(not _ANY_PLACE.search(line.words) and not _OWN_NAME.search(line.words) for line in ordered):
        return True
    # A new chapter holds sections that no instruction names: they stand below it, each with its number.
    return any((found := re.match(r"„? ?((?:§|Art\.|Artikel|Anlage) ?\w+)", line.words)) and names(found[1], asked) for line in part[1:])


def _later(part: list[Line], asked: Place, day: str) -> str:
    """The day from which a part of a gazette changes a provision, when it is after the day asked for and nothing in the part says otherwise."""
    starts = [line.words for line in part[1:] if re.search(r"\bin Kraft\b|\bInkrafttreten\b|\bKundmachung\b|\b(?:rückwirkend|erstmals|erstmalig)\b", line.words)]
    # One rule on the start, for this provision or for the whole act: with several, or with an exception, a part of the change can begin earlier.
    if len(starts) != 1 or not (names(starts[0], asked) or _WHOLE_ACT.search(starts[0])) or starts[0].count("in Kraft") != 1 or re.search(r"Kundmachung|rückwirkend|erstmal|ausgenommen|Ausnahme|;", starts[0]):
        return ""
    days = _law.dates_in(starts[0])
    return min(days) if days and min(days) > day else ""


# ---------------- commands ----------------


def find_laws(query: str, book: Book = Book()) -> list[dict[str, str]]:
    """Laws by the words of their title or by their abbreviation, main laws in force first."""
    today = _law._today8()
    words = [w for w in re.findall(r"\w(?:[\w.-]*\w)?", query) if w.lower() not in ("und", "oder", "nicht")]  # commands of the search
    if not words:
        return []
    laws: dict[str, Norm] = {}
    # When no title has these words, those that begin with them: "Mietrecht" is in "Mietrechtsgesetz".
    for n in book.norms(pages=3, Titel=" ".join(words), **_span("Paragraph", "0")) or book.norms(pages=3, Titel=" ".join(f"{w}*" for w in words), **_span("Paragraph", "0")):
        if n.label == "§ 0":
            laws[n.law] = n  # the newest head
    plain = lambda s: re.sub(r"\W+", " ", s.lower()).strip()  # noqa: E731
    ended = lambda n: bool(n.ends) and n.ends < today  # noqa: E731
    order = lambda n: (ended(n), plain(query) not in (plain(n.title), plain(n.abbreviation)), n.kind not in book.acts, bool(re.search(r"novelle|änderung|kundmachung", n.title, re.I)), len(n.title))  # noqa: E731
    return [
        {"id": f"{book.code}/{n.law}", "title": n.title, "citation_url": Law(n.law, (), book).page, **({"vigencia_agotada": "S"} if ended(n) else {})}
        for n in sorted(laws.values(), key=order)
    ]


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"No Austrian federal law has {a.query!r} in its title", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def _request(a: argparse.Namespace) -> Law:
    named = recognise(a.id)
    if named is None or named.source != "at":
        die(f"{a.id!r} is not an Austrian law: write its Gesetzesnummer with at/ in front, such as at/10002531. Find it with `fazan search --in at WORDS`", EXIT_USAGE, tool=TOOL)
    return _law_of(named.id.partition("/")[2])


def _whole(law: Law, day: str) -> tuple[list[str], Page]:
    """Every provision of the law on a day: the words from the page of the whole act, the dates from the list."""
    norms = [n for n in law.about(**{"Fassung.FassungVom": _day(day)}) if n.label != "§ 0"]
    if not norms:
        known = f": it starts on {_day(law.starts)}" if law.starts > day else f": it ended on {_day(law.heads[-1].ends)}" if law.heads and "" < law.heads[-1].ends < day else ""
        die(f"RIS has no text of {law.id} for {_day(day)}{known}", EXIT_NOT_FOUND, tool=TOOL)
    status, body, headers, url = _get(WHOLE, params={"Abfrage": law.book.page, "Gesetzesnummer": law.number, "FassungVom": _day(day)})
    root = html.document_fromstring(body, parser=html.HTMLParser(encoding="utf-8")) if status == 200 and body.strip() else None
    shown = [] if root is None else [d for d in root.xpath("//div[@class='documentContent']") if d.xpath("./h2")]
    if not shown:
        die(f"RIS gave no text for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    texts: dict[str, list[Text]] = {}
    for label in root.xpath("//h3[contains(@id, 'HeaderTextField')]"):
        label.drop_tree()  # "Text", which the page shows above the first provision that has a note
    for d in shown:
        words = "".join(_raw(part) for part in d.xpath("./div[contains(@id, 'TextContainer')]"))
        texts.setdefault(_key(d.xpath("string(./h2)")), []).append(_text(words))
    listed: dict[str, list[Norm]] = {}
    for n in norms:
        listed.setdefault(_key(n.label), []).append(n)
    if {k: len(v) for k, v in texts.items() if k != "§0"} != {k: len(v) for k, v in listed.items()}:
        die(f"the page of {law.id} does not hold the same provisions as the list of RIS, so its dates are not certain: ask for one provision with --article", EXIT_UPSTREAM, tool=TOOL)
    out, order = [], [*texts]
    for n in sorted(norms, key=lambda n: order.index(_key(n.label))):  # as the law has them
        same, here = listed[_key(n.label)], texts[_key(n.label)]
        twins = [t for t in same if t.block == n.block]
        # Of two articles 9 each says from which act it is: "(Anm.: aus BGBl. I Nr. 50/2013, zu § 15)".
        mine = here if len(same) == 1 else [t for t in here if len(twins) == 1 and any(re.match(rf"\(Anm\.?: aus {re.escape(n.stem)}(?!\d)", x) for x in t.remarks)]
        doubt = [LATER] if law.doubt(n, day) else []
        if len(mine) == 1:
            out.append(_printed(n, mine[0], doubt))
        else:
            page = _read(n)
            out.append(_printed(n, page.text, [*doubt, *([f"CHECK: RIS has {len(twins)} texts for this date"] if len(twins) > 1 else [])], twin=len(twins) > 1))
    return out, Page(Text("", (), ()), url, headers[RETRIEVED_AT], body)


def cmd_text(a: argparse.Namespace) -> None:
    save_text(a, _request(a))


def save_text(a: argparse.Namespace, law: Law) -> None:
    day = _law._check_date8(a.as_of, "--as-of") or _law._today8()
    gaps: list[str] = []
    if a.article:
        norms = _wordings(law, a.article)
        found = _wording(law, norms, day)
        first = found[0]
        page, state, name, address = first.page, first.state, first.norm.name, first.norm.page
        printed, gaps = [w.printed for w in found], [g for w in found for g, _ in w.gaps]
        title = f"{first.norm.title}, {name}"
        url, retrieved, body = (page.url, page.retrieved, page.body) if page else (address, now_iso(), None)
    else:
        printed, page = _whole(law, day)
        norms, state, name, address, title = [], "in_force", "", f"{law.page}&FassungVom={_day(day)}", law.title
        url, retrieved, body = page.url, page.retrieved, page.body
        gaps = law.missing(day)
    changing = _pending(law, norms, day, _place_of(norms) if a.article else None)
    missing = None if changing is None else [c.told for c in changing if c.open]
    for told in (*(f"NOT IN THIS TEXT: {m}" for m in missing or []), *(["the search for new changes found too many gazettes to look through"] if missing is None else []), *gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {law.id}: {told}", tool=TOOL)
    head = [f"# {title}", "", f"- **Act:** `{law.id}`", f"- **Citation URL:** {address}", f"- **Text of:** {_day(day)}", f"- **Source:** {_law.CREDITS[law.book.code]}"]
    head += [f"- **WARNING, not in this text:** {m}" for m in missing or []] + [f"- **WARNING:** {g}" for g in gaps]
    head += [f"- **Note:** {_no_change(c, name)}" for c in changing or [] if not c.open]
    write_artifact(
        a.out,
        safe_filename(f"{law.id}{f'_{name}' if name else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(printed)]) + "\n",
        kind="law",
        source_url=url,
        retrieved_at=retrieved,
        source_bytes=body,
        citation_url=address,
        version_or_as_of=day,
        extra={"id": law.id, "jurisdiction": law.book.code, "official": True, "article": name or None, "act_status": state, "gaps": gaps, "unmerged_changes": missing},
    )


# ---------------- the rules ----------------


def _numbers(listed: str) -> list[tuple[str, str]]:
    """(first, last) of each number in a list such as "1, 5 und 12 bis 15"."""
    return [(m[1].lower(), (m[2] or m[1]).lower()) for m in re.finditer(rf"({_NUMBER})(?: bis ({_NUMBER}))?", listed)]


def names(text: str, asked: Place) -> bool:
    """Whether a rule names a provision, also inside a list: "§ 1 Abs. 2, §§ 5 und 12 bis 15 sowie § 16 Abs. 6"."""
    text = " ".join(text.split())
    several = rf"(?:(?:, | und | bis | oder )(?:{_NUMBER}|[a-z]\b)(?![./]))*"
    part = rf"\b(?:Abs|Z|lit|Nr|Satz|Anm)\.? (?:{_NUMBER}|[a-z]\b)(?:/\d+)?"
    many, one, wanted = (r"Anlagen|Anl\.", r"Anlage|Anl\.|Anhang", asked.annex) if asked.annex is not None else ("§§", "§§?", asked.section) if asked.section else (r"Artikeln?|Art\.", r"Artikels?|Art\.", asked.article)
    if not wanted:
        return bool(re.search(one, text))
    order = lambda number: (int(m[1]), m[2].strip()) if (m := re.fullmatch(r"(\d+)(.*)", number)) else (0, number)  # noqa: E731
    # In "§§ 1, 5 Abs. 2 und 16" the last number can be a section, in "§ 5 Abs. 2 und 16" it cannot.
    for sign, left in ((one, re.sub(part + several, "", text)), (many, re.sub(part, "", text))):
        for m in re.finditer(rf"(?:{sign}) ?({_NUMBER}(?:[\s,]*(?:und|bis|oder|sowie)?[\s,]*{_NUMBER}(?![./]))*)", left):
            if any(order(a) <= order(wanted) <= order(b) for a, b in _numbers(m[1])):
                return True
    return False


_STARTS = re.compile(r"Kraft\b|[Ii]nkrafttreten|in der Fassung|Rechtslage|bestehende|anhängig|abgeschlossen|Verträge")
_WHOLE_ACT = re.compile(r"\b[Dd]iese[srnm]? (?:Bundesgesetz|Bundesverfassungsgesetz|Gesetz|Verordnung)|\b[Dd]as Gesetz tritt")
_REFERENCE = re.compile(rf"(?:Art\. ?(?:\d+[a-z]?|[IVXLC]+)\b(?: §+ ?\d+[a-z]?\b)?|§+ ?\d+[a-z]?\b)(?:,? (?:Abs|Z|lit)\. ?[\w, ]*?(?:und \d+\w*)?)?(?: (?:II?I?\. )?Abschnitt[^,;]*)?(?P<of>,? (?:idF |BG |BVG |V )?{_GAZETTE.pattern})?(?P<other> (?=\w*[A-Z]\w*[A-Z])[\w-]+)?")


def _references(norms: Iterable[Norm]) -> list[tuple[Place, bool]]:
    """(provision, whether it stands in the law itself) that the editors' notes name. "§ 49b idF BGBl. ..." is one of the law itself."""
    out = []
    for n, told in ((n, re.split(r"\bEG(?:/EU)?:", told)[0]) for n in norms for told in n.notes):  # what follows there says which EU act it carries out
        for m in _REFERENCE.finditer(told):
            own = not m["of"] or "idF" in m["of"]
            if own and m["other"] and m["other"].strip() not in ("BGBl", n.abbreviation):
                continue  # "§ 29 KSchG" is in another law
            if found := place(told[m.start() : m.start("of") if m["of"] and own else m.start("other") if m["other"] else m.end()]):
                out.append((found, own))
    return list(dict.fromkeys(out))


def _blocks(lines: Iterable[str]) -> list[list[str]]:
    """The lines of a provision by its paragraphs: "(2) ..." with the list under it."""
    out: list[list[str]] = []
    for line in lines:
        if not out or re.match(r"(?:(?:§|Art\.|Artikel) ?\w+\.? )?\(\d+[a-z]*\)", line):
            out.append([])
        out[-1].append(line)
    return out


def _extract(norm: Norm, page: Page, asked: Place, acts: set[str], *, referred: bool) -> list[str] | None:
    """The paragraphs of a rule that speak of the provision, of an act that changed it, or of the whole act. None: it has none."""
    blocks = _blocks(page.text.lines)
    about_all = {norm.stem.split()[-1]} & acts if norm.stem else set()
    speaks = [b for b in blocks if (text := " ".join(b)) and (_STARTS.search(text) or _law.dates_in(text)) and (names(text, asked) or any(re.search(rf"(?<!\d){re.escape(act)}(?!\d)", text) for act in acts) or about_all and _WHOLE_ACT.search(text))]
    if not speaks and norm.transitional and any(names(remark, asked) for remark in page.text.remarks):  # "(Anm.: aus BGBl. I Nr. 59/2021, zu § 16)"
        speaks = blocks
    if not speaks:
        speaks = blocks if referred else []
    if not speaks:
        return None
    kept = speaks if len(page.text.lines) > 12 else blocks
    left = [NOTE + f"{len(blocks) - len(kept)} other paragraphs of this provision do not name it and are left out here: {norm.page}"] if len(kept) < len(blocks) else []
    return [heading(f"{norm.block} — {_named(norm, page.text)}", [f"in force since {norm.begins}"]), *(line for b in kept for line in b), "", *(NOTE + r for r in page.text.remarks), *left]


def _rules(law: Law, asked: Place, norms: list[Norm], first: str, last: str) -> tuple[list[tuple[Norm, list[str]]], dict[str, bool]]:
    """The rules on the changes from shortly before the first date to the last, and what could not be found."""
    recent = str(int(first) - applicable.RECENT)
    changes = [n for n in norms if recent < n.begins <= last or n.ended_by and recent < n.ends < last]
    if not changes:
        return [], {}
    today = _law._today8()
    acts = {gazette: n for n in changes for gazette in [n.changed_by.split()[-1]] if n.changed_by}
    referred = list(dict.fromkeys([*_references(changes), *law.filed({*acts})]))
    number = asked.annex or asked.section or asked.article
    new_law = law.starts > recent
    words = "Kraft" if new_law else f"{number or 'Anlage'} und (Kraft oder (Fassung und (anzuwenden oder anwendbar oder gilt oder gelten)))"
    newest: dict[str, Norm] = {}
    for n in law.about(Suchworte=words):
        if n.begins <= today and n.label != "§ 0" and n.block not in {c.block for c in changes}:
            newest[n.block] = n
    gaps: dict[str, bool] = {}
    wanted: list[tuple[Norm, bool]] = []
    for at, own in referred:
        if own and _key(at.label) == _key(asked.label) or not own and at.gazette not in acts:
            continue  # an older transitional rule, or a gazette that only sets amounts: the note itself is printed
        fits = lambda n: _key(n.label) == _key(at.label) and (not n.transitional if own else n.stem.endswith(f" {at.gazette}"))  # noqa: E731, B023
        there = next((n for n in newest.values() if fits(n)), None)
        if there is None:
            kind, value = ("Paragraph", at.section) if at.section else ("Artikel", at.article)
            there = next((n for n in reversed(law.about(**_span(kind, re.match(r"\d+", value)[0]))) if fits(n) and n.begins <= today), None)
        if there is None:
            gaps[f"RIS names {at.label}{f', BGBl. {at.gazette}' if at.gazette else ''} beside this provision, but it was not found under this law: open {acts[at.gazette].page if at.gazette in acts else law.page}"] = not own  # a reference without a gazette can be to another law
        elif there.begins > recent and there not in [n for n, _ in wanted]:
            wanted.append((there, True))
    # Final provisions stand at the end of a law, so the highest numbers come first.
    size = lambda n: int((re.findall(r"\d+", n.label) or ["0"])[-1])  # noqa: E731
    others = [n for n in newest.values() if (n.begins > recent or new_law) and n.transitional != "EG" and n not in [w for w, _ in wanted]]
    wanted += [(n, False) for n in sorted(others, key=lambda n: (not n.transitional, -size(n)))]
    out = []
    for n, named in wanted[:MAX_RULES]:
        if words_ := _extract(n, _read(n), asked, {*acts}, referred=named):
            out.append((n, words_))
    if left := [n.name for n, _ in wanted[MAX_RULES:]]:
        gaps[f"these provisions, which may set a start for {asked.label}, were not read: {', '.join(left)}"] = False
    told = " ".join(line for _, lines in out for line in lines)
    for act, n in acts.items():
        if not re.search(rf"(?<!\d){re.escape(act)}(?!\d)", told) and not (new_law and out and n.changed_by == n.stem):
            did = f"ended the wording of {_day(n.ends)}" if n.ended_by and n.ends else f"wrote the wording that starts on {_day(n.begins)}"
            gaps[f"{n.changed_by} {did}, and RIS shows no rule that names that act. Read its last provisions: {law.address(n.changed_by)}"] = False
    return out, gaps


def _place_of(norms: list[Norm]) -> Place:
    return place(norms[-1].label) or Place(section=norms[-1].label)


def _no_change(c: Changing, label: str) -> str:
    return f"RIS has not worked this act into the law yet: {c.told}. " + (f"It changes {label} from {_day(c.starts)}" if c.starts else f"No instruction in it is about {label}")


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    return compared(a, days, _request(a))


def compared(a: argparse.Namespace, days: dict[str, str], law: Law) -> applicable.Comparison:
    if not a.article:
        die(f"which provision? For example `fazan compare {law.id} 16` or `fazan compare {law.id} \"Art. 3 § 2\"`", EXIT_USAGE, tool=TOOL)
    norms = _wordings(law, a.article)
    asked = _place_of(norms)
    first, last = min(days.values()), max(days.values())
    found = {day: _wording(law, norms, day) for day in sorted(set(days.values()))}
    by_words: dict[str, list[str]] = {}
    for day, wordings in found.items():
        by_words.setdefault("\n\n".join(w.printed for w in wordings), []).append(day)
    body: list[str] = []
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name, d in days.items() if d == day), "", words, ""]
    gaps = {g: unread for wordings in found.values() for w in wordings for g, unread in w.gaps}
    plains = {day: "\n\n".join(w.plain for w in wordings) for day, wordings in found.items()}
    documents = {w.norm.id for wordings in found.values() for w in wordings if w.page}
    if len(documents) > 1 and any(IMAGE in p or SIGN in p for p in plains.values()):
        gaps[f"{norms[-1].label} holds pictures or signs that were not read, and the document changed between the dates: compare them on the site"] = True
    if len({w.norm.attached for wordings in found.values() for w in wordings if w.page}) > 1:
        gaps[f"the attached files of {norms[-1].label} are not the same on every date, and they were not read"] = True
    changing = _pending(law, norms, last, asked)
    # Words that lack a change are not the law of the last date, however equal they are: True, which makes the comparison incomplete.
    gaps |= {f"RIS has not worked this act into the law yet, and it changes {norms[-1].label} or can change it: {c.told}. Read it, with its rule on the start": True for c in changing or [] if c.open}
    if changing is None:
        gaps["too many new gazettes name this law to see whether RIS has worked in every change"] = True
    rules, unread = _rules(law, asked, norms, first, last)
    gaps |= unread
    # Which paragraph was dropped when can be read in the file; amounts of today under the old ones must not be missed.
    notes = [f"RIS notes, for the wording since {_day(w.norm.begins)}: {told}" for wordings in found.values() for w in wordings if w.page for told in (*w.norm.notes, *(t for t in w.page.text.remarks if re.search(r"Euro|\bEUR\b|€|Schilling", t)))]
    notes = [n for at, n in enumerate(notes) if n.partition(": ")[2] not in {m.partition(": ")[2] for m in notes[:at]}]
    notes += [_no_change(c, norms[-1].label) for c in changing or [] if not c.open]
    rule_lines = [line for _, lines in rules for line in [*lines, ""]]
    later = any(first < d for line in rule_lines if not line.startswith((">", "#")) for d in applicable.rule_dates(line))
    newest = found[max(found)][0]
    return applicable.Comparison(
        act=law.id,
        article=norms[-1].name,
        title=f"{norms[-1].title}, {norms[-1].name}",
        body=[*body, RULES, "", *([f"## {law.id}: {law.title}", "", *rule_lines] if rules else [])],
        act_status={name: found[day][0].state for name, day in days.items()},
        differs=len(set(plains.values())) > 1 or later and any(first < n.begins <= last for n in norms),
        changing_acts=[{"id": law.id, "rules": len(rules)}] if rules else [],
        gaps=gaps,
        source_url=newest.page.url if newest.page else newest.norm.xml or law.page,
        citation_url=newest.norm.page,
        notes=notes,
        recent=[law.id] if rules else [],
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("at", help="Austrian federal law from RIS, each provision as it stood on a day").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by the words of its title or by its abbreviation")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day")
    p.add_argument("id", help="at/10002531: the Gesetzesnummer with at/ in front, or the address of the act on ris.bka.gv.at")
    p.add_argument("--article", help='16a, "Art. 7", "Art. 3 § 2", "Anlage 1"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the transitional rules RIS files under the law", comparison)
    p.add_argument("id")
    p.add_argument("--article")
