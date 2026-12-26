"""Latvian law from Likumi.lv, kept by the official publisher Latvijas Vēstnesis: `fazan law lv search|text|applicable`.

The page of an act lists its versions with their first and last days, and each version has an address. For a day outside them the
site shows the nearest version without a word, so the day is matched against the list here, and a page has to say itself which
version it shows. A second page lists the acts that changed the act, and marks those worked into a version.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field, replace
import json
import re
from typing import Any, Iterable
from urllib.parse import quote

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note
from fazan.quotes import flat

TOOL = "law"
SITE = "https://likumi.lv"
NAME = "Likumi.lv"
NOTE = note(NAME)
IMAGE = "[IMAGE: see the page]"
FILE = "[ATTACHED FILE: see the page]"
NO_WORDS = "[no words on this date]"
PAGE = 20  # hits the search gives at once
MAX_PAGES = 3
MAX_ACTS = 4  # amending acts read for one question
MAX_RULES = 12
# The site also has the whole Civil Code on one page, where the articles are not marked. Each part is an act of its own there.
CIVIL_CODE = ("225418", ((25, "90224"), (381, "90223"), (840, "90222"), (1400, "90221"), (9999, "90220")))
_RAISED = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_PLAIN = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
_UP = "⁰¹²³⁴⁵⁶⁷⁸⁹"
_DOTTED = r"(\d\d)\.(\d\d)\.(\d{4})"


# ---------------- the words of a page ----------------


_BREAK = "\x01"
_BLOCKS = {"p", "div", "table", "tr", "li", "ul", "ol", "br", "hr", "center", "h1", "h2", "h3", "h4", "h5", "h6"}
_FURNITURE = {"panta-doc-npk", "info-icon-wrapper", "labojumu_pamats", "notify-msg"}
# What the editors write in brackets between the words of the law: "(izslēgts ar 04.03.2010. likumu)".
_EDITORS = re.compile(r"\((?=[^()]*\d\d\.\d\d\.\d{4})[^()]*(?:zslēgt|vītrot|zaudēj|redakcijā|grozījum|rozīt|atzīt|apildināt)[^()]*\)", re.I)
_GONE = re.compile(r"\W*(?:(?:Pants|Punkts|Pielikums|Nodaļa|Sadaļa|Daļa|Iedaļa|Apakšnodaļa) )?(?:izslēgt|svītrot|zaudējis spēku|zaudējusi spēku)", re.I)


def _tidy(text: str) -> str:
    return " ".join(re.sub("[\u200b\u00ad\ufeff]", "", text).split())


def _day(text: str | None) -> str:
    found = re.search(_DOTTED, text or "")
    return "".join(reversed(found.groups())) if found else ""


def _iso(day: str) -> str:
    return _law._iso_date(day)


def _classes(node: Any) -> list[str]:
    return (node.get("class") or "").split()


def _is_block(node: Any) -> bool:
    return node.tag == "div" and (node.get("class") or "").startswith("TV")


def _inline(node: Any) -> str:
    """The words of an element, with a line break where the page begins a new line. Provisions inside it are left to themselves."""
    if not isinstance(node.tag, str) or node.tag in ("script", "style") or _FURNITURE & {*_classes(node)}:
        return ""
    if node.tag == "img":
        return IMAGE
    if node.tag == "br":
        return _BREAK
    inside = (node.text or "") + "".join(("" if _is_block(c) else _inline(c)) + (c.tail or "") for c in node)
    if node.tag == "a" and re.search(r"/wwwraksti/.*\.\w{3,4}$", node.get("href") or "", re.I):
        return f"{inside} {FILE}"
    if node.tag in ("sup", "sub"):
        number = _tidy(inside)
        return number.translate(_RAISED) if node.tag == "sup" and number.isdigit() else inside
    if node.tag in ("td", "th"):
        return f"{_tidy(inside.replace(_BREAK, ' '))} | "
    if node.tag == "tr":
        return f"{_BREAK}{_tidy(inside).removesuffix('|').rstrip()}{_BREAK}"
    return f"{_BREAK}{inside}{_BREAK}" if node.tag in _BLOCKS else inside


def _lines(node: Any) -> list[str]:
    return [line for part in _inline(node).split(_BREAK) if (line := _tidy(part)).strip("| ")]


def _sources(node: Any) -> str:
    """The pictures and attached files of a text, whose content is not read."""
    return " ".join([*node.xpath(".//img/@src"), *(h for h in node.xpath(".//a/@href") if "/wwwraksti/" in h)])


@dataclass(frozen=True)
class Note:
    """What the editors write under a text: which acts changed it, and what begins when."""

    text: str
    acts: tuple[tuple[str, str], ...]  # (number of the act, "" when the note does not link it; the day it was made), oldest first
    begins: str = ""  # of the last of them
    ends: str = ""  # "Izslēgts no 01.01.2013. ar ... likumu": repealed only from that day

    @property
    def gone(self) -> bool:
        return bool(_GONE.match(self.text))

    def parts(self) -> list[tuple[str, str, bool]]:
        """[(what, day, already printed)] for "Pants stājas spēkā 01.07.2020.", "Otrās daļas jaunā redakcija stājas spēkā ..."."""
        out = []
        after = 0
        for m in re.finditer(rf"(?P<kas>\bkas )?stājas spēkā {_DOTTED}\.?", self.text):
            if not m["kas"]:
                what = self.text[after : m.start()].split("; ")[-1].strip("( .,")
                held = re.match(r"\s*un iekļaut\w*", self.text[m.end() :])  # worked into the version of that day, so not into this one
                out.append((what, "".join((m[4], m[3], m[2])), not held))
            after = m.end()
        return out


def _note(node: Any) -> Note:
    text = _tidy(_inline_note(node))
    links = [(day, found[1]) for a in node.iter("a") if (found := re.search(r"/ta/id/(\d+)[^/]*$", a.get("href") or "")) and (day := _day(a.text_content()))]
    ends = _day(found[0]) if (found := re.match(rf"\W*[Ii]zslēgt\w* no {_DOTTED}", text)) else ""
    acts = []
    for m in re.finditer(_DOTTED, re.split(r"\bkas stāj|\bSk\b|stājas spēkā", re.sub(rf"\bno {_DOTTED}\.? ar", "ar", text))[0]):
        day = _day(m[0])
        link = next((x for x in links if x[0] == day), None)
        if link:
            links.remove(link)
        acts.append((link[1] if link else "", day))
    begins = _day(found[0]) if (found := re.search(rf"kas (?:stājas|stājās) spēkā {_DOTTED}", text)) else ""
    return Note(text, tuple(acts), begins, ends)


def _inline_note(node: Any) -> str:
    """As `_inline`, for an element that is a note itself."""
    return (node.text or "") + "".join(_inline(c) + (c.tail or "") for c in node)


@dataclass(frozen=True)
class Provision:
    kind: str  # p: article or point, pn: transitional provision, piel: annex, "": a text without a number
    number: str  # "14¹"
    label: str  # "14.¹ pants"
    title: str
    lines: tuple[str, ...]
    remarks: tuple[str, ...]  # of the editors, inside the text
    notes: tuple[Note, ...]  # under the text, and under the chapters it stands in
    chapter: str = ""
    files: str = ""
    block: str = ""

    @property
    def text(self) -> str:
        return " ".join(filter(None, [self.title, *self.lines]))

    @property
    def gone(self) -> bool:
        return not self.lines and (any(n.gone for n in self.notes) or any(_GONE.match(re.sub(r"^[\d.\s⁰¹²³⁴⁵⁶⁷⁸⁹]+", "", r)) for r in self.remarks))

    @property
    def is_rule(self) -> bool:
        return self.kind == "pn" or self.kind == "p" and bool(re.search(r"noslēguma (?:jautāj|noteik)|pārejas noteik", self.chapter, re.I))


_NUMBER = re.compile(rf"(\d+)\s?\.?\s?([{_UP}]*)\s?\.?\s*(pants?\b|punkts\b)?\.?\s*")


def _split_remarks(lines: Iterable[str]) -> tuple[list[str], list[str]]:
    """(the words of the law, what the editors wrote among them)."""
    words, remarks = [], []
    for line in lines:
        said = _EDITORS.findall(line)
        rest = _tidy(_EDITORS.sub(" ", line)) if said else line
        if said and re.fullmatch(rf"[\W\d{_UP}]*", rest):  # only its number is left: "2) (izslēgts ...);"
            remarks.append(line)
            continue
        if said:
            place = re.match(rf"\(?[\d.{_UP}]+\)?", line)
            remarks += [_tidy(f"{place[0] if place else ''} {s}") for s in said]
        words.append(re.sub(r" (?=[;,.])", "", rest) if said else rest)
    return words, remarks


def _provision(node: Any, law: bool, chapter: str, above: tuple[Note, ...]) -> Provision:
    """One article or point. The number is read from its words: the site sometimes marks 159.¹ as 159."""
    transitional = node.get("data-pfx") == "pn"
    first = next((p for p in node if p.tag == "p" and "TVP" in _classes(p)), None)
    head = _tidy(_inline(first).replace(_BREAK, " ")) if first is not None else ""
    bold = first is not None and first.find(".//b") is not None
    found = _NUMBER.match(head)
    given = (node.get("data-num") or "").partition("_")
    number = found[1] + found[2] if found else given[0] + given[2].translate(_RAISED)
    title, lines = "", _lines(node)
    if found and (found[3] or "").startswith("pant"):
        # The title is the bold line. What follows it in the same paragraph is law.
        strong = _tidy("".join(_inline(b) for b in first.iter("b")).replace(_BREAK, " ")) if bold else ""
        title = _tidy(strong[m.end() :]) if (m := _NUMBER.match(strong)) else ""
        lead = " ".join(_lines(first))
        lines = lines[len(_lines(first)) :]
        rest = _tidy(lead[found.end() :].removeprefix(title))
        lines = [rest, *lines] if rest else lines
    words, remarks = _split_remarks(lines)
    dotted = re.sub(rf"(\d+)([{_UP}]*)", r"\1.\2", number)
    word = "punkts" if transitional or not law else "pants"
    notes = tuple(_note(p) for p in node if p.tag == "p" and "labojumu_pamats" in _classes(p))
    return Provision("pn" if transitional else "p", number, f"{'Pārejas noteikumu ' if transitional else ''}{dotted} {word}", title, tuple(words), tuple(remarks), notes + above, chapter, _sources(node))


def _provisions(body: Any, law: bool) -> list[Provision]:
    out: list[Provision] = []
    chapters: list[tuple[str, str, tuple[Note, ...]]] = []  # (its anchor, title, notes): the chapter na-1-2 stands in na-1
    annex = False
    for node in body.iter("div"):
        if not _is_block(node):
            continue
        kind = _classes(node)[0]
        notes = tuple(_note(p) for p in node if p.tag == "p" and "labojumu_pamats" in _classes(p))
        if kind == "TV218":
            words = _lines(node)
            anchor = next((a.get("name") for a in node.iter("a") if (a.get("name") or "").startswith("piel")), "") or ""
            told = re.search(rf"(\d+)\.?([{_UP}]*)\.?\s*pielikums|\b([IVX]+) pielikums", " ".join(words), re.I)
            if re.fullmatch(r"piel[\d_]+", anchor):
                base, _, up = anchor[4:].partition("_")
                number = base + up.translate(_RAISED)
            else:
                number = (told[1] or told[3] or "") + (told[2] or "") if told else ""
            label = f"{re.sub(rf'(\d+)([{_UP}]*)', r'\1.\2', number)} pielikums".strip() if number else "Pielikums"
            out.append(Provision("piel", number, label, " ".join(words), (), (), notes, "", _sources(node)))
            annex = True
        elif annex and kind != "TV213":  # its tables, headings and signatures follow the title
            words, remarks = _split_remarks(_lines(node))
            last = out[-1]
            out[-1] = replace(last, lines=(*last.lines, *words), remarks=(*last.remarks, *remarks), notes=(*last.notes, *notes), files=_tidy(f"{last.files} {_sources(node)}"))
        elif kind == "TV213":
            out.append(_provision(node, law, " / ".join(c[1] for c in chapters), tuple(n for c in chapters for n in c[2] if "nosaukum" not in n.text[:25])))
        elif kind in ("TV212", "TV214", "TV403"):
            anchor = next((a.get("name") for a in node.iter("a") if "satura_raditajs" in _classes(a)), "") or ""
            chapters = [c for c in chapters if kind == "TV212" and re.fullmatch(r"n[a-z\d_]*(?:-.*)?", c[0]) and anchor.startswith(c[0] + "-")]
            chapters.append((anchor, " ".join(_lines(node)), notes))
        elif kind != "TV207" and (words := _lines(node)):  # preamble, basis, start, signatures, list of directives
            out.append(Provision("", "", "", "", tuple(words), (), notes, chapters[-1][1] if chapters and kind == "TV208" else ""))
    if not out:  # an act printed as it was published: most acts that only change others
        words = [line for part in body if not (_FURNITURE & {*_classes(part)}) for line in _lines(part)]
        out = [Provision("", "", "", "", tuple(words), (), ())] if words else []
    return _named(out)


def _named(found: list[Provision]) -> list[Provision]:
    out, used = [], {}
    for p in found:
        base = f"{p.kind}{re.sub(rf'[{_UP}]+', lambda up: '_' + up[0].translate(_PLAIN), p.number)}" if p.kind else "teksts"
        used[base] = used.get(base, 0) + 1
        out.append(replace(p, block=base if used[base] == 1 else f"{base}-nr{used[base]}"))
    return out


# ---------------- pages ----------------


@dataclass(frozen=True)
class Version:
    begins: str
    ends: str  # its last day, "" when open


@dataclass
class Page:
    """One version of an act, with what the site says of the act as a whole."""

    act: str  # 26019
    begins: str  # of the version shown
    fields: dict[str, str]
    versions: list[Version]  # oldest first
    provisions: list[Provision]
    amended: bool  # whether the page has a list of acts that changed it
    ended_by: list[str]
    url: str
    retrieved: str
    body: bytes

    @property
    def title(self) -> str:
        name = self.fields.get("Nosaukums", "")
        number = self.fields.get("Numurs")
        return f"{self.fields.get('Izdevējs', '')} {self.fields.get('Veids', '')} Nr. {number} \"{name}\"" if number else name

    @property
    def start(self) -> str:
        return _day(self.fields.get("Stājas spēkā"))

    @property
    def made(self) -> str:
        return _day(self.fields.get("Pieņemts"))

    @property
    def over(self) -> str:
        """The first day on which the act is no longer in force."""
        return _day(self.fields.get("Zaudē spēku"))

    @property
    def marked(self) -> bool:
        return any(p.kind for p in self.provisions)

    def find(self, kind: str, number: str) -> list[Provision]:
        found = [p for p in self.provisions if (p.kind, p.number) == (kind, number)]
        return [p for p in found if not p.gone] or found[:1]

    def reused(self, kind: str, number: str) -> bool:
        """Whether the number was struck out and stands again before another rule."""
        return len({p.gone for p in self.provisions if (p.kind, p.number) == (kind, number)}) == 2


def _get(url: str) -> tuple[int, bytes, dict[str, str]]:
    status, body, headers, _ = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL)
    return status, body, headers


def _address(act: str, begins: str = "") -> str:
    return f"{SITE}/ta/id/{act}" + (f"/redakcijas-datums/{begins[:4]}/{begins[4:6]}/{begins[6:]}" if begins else "")


def _page(act: str, begins: str = "") -> Page:
    url = _address(act, begins)
    status, body, headers = _get(url)
    if status == 404 and "lapa nav atrodama" in body.decode("utf-8", "replace"):
        die(f"{NAME} has no act with the number {act}. Find it with `fazan search --in lv WORDS`", EXIT_NOT_FOUND, tool=TOOL)

    def broken(why: str) -> None:
        die(f"{NAME} gave no usable page for {url} ({why}); try again later, or open it in a browser. This does not say that the law does not exist", EXIT_UPSTREAM, tool=TOOL)

    if status != 200:
        broken(f"HTTP {status}")
    doc = _law._html_doc(body, headers) if b"</html>" in body[-200:].lower() else None
    if doc is None:
        broken("it is empty or cut off")
    told = {i: next(iter(doc.xpath(f"//div[@id='{i}']")), None) for i in ("doc_id", "ver_date", "version_date")}
    text = next(iter(doc.xpath("//div[@class='doc-body']")), None)
    if text is None or any(n is None for n in told.values()) or told["doc_id"].text_content().strip() != act:
        broken("it does not hold this act")
    shown = _day(told["version_date"].get("data-version_date"))
    if begins and shown != begins:
        broken(f"it shows the version of {shown or 'no day'}")
    try:
        rows = json.loads(told["ver_date"].text_content() or "{}").get("data") or []
        spans = [re.search(rf"{_DOTTED}\.\s*-\s*(?:{_DOTTED}|\.\.\.)", r["content"]) for r in rows]
        versions = sorted((Version("".join(s.groups()[2::-1]), "".join(s.groups()[5:2:-1]) if s[4] else "") for s in spans), key=lambda v: v.begins)
    except (ValueError, AttributeError, KeyError, TypeError):
        broken("its list of versions cannot be read")
    fields = {}
    for font in doc.xpath("//div[contains(@class, 'pase-container')]//font[contains(@class, 'fclg2')]"):
        name = _tidy(font.text_content()).rstrip(":")
        value = _tidy(font.getparent().text_content()).partition(":")[2]
        fields.setdefault(name, _tidy(value))
    law = "likums" in fields.get("Veids", "").lower() or "kodekss" in fields.get("Nosaukums", "").lower()
    ended_by = [m[1] for n in doc.xpath("//div[@class='notify-msg']") if "zaudējis spēku" in n.text_content() for a in n.iter("a") if (m := re.search(r"/ta/id/(\d+)", a.get("href") or ""))]
    provisions = _provisions(text, law)
    if not provisions:
        broken("it has no text that can be read")
    amended = bool(doc.xpath("//li[@saist-id='468']"))
    if not versions and (start := _day(fields.get("Stājas spēkā"))):  # never consolidated: one text, from the first day on
        versions = [Version(start, "")]
    return Page(act, shown, fields, versions, provisions, amended, ended_by, url, headers[RETRIEVED_AT], body)


@dataclass(frozen=True)
class Amendment:
    act: str
    title: str
    made: str
    begins: str
    over: str
    judgment: bool
    held: bool  # worked into the version asked for

    @property
    def told(self) -> str:
        return f"{self.title}, lv/{self.act}, {'made ' + _iso(self.made) if self.made else ''}{', in force since ' + _iso(self.begins) if self.begins else ', no day given for its start'}"


@dataclass
class Law:
    now: Page
    pages: dict[str, Page] = field(default_factory=dict)
    lists: dict[str, list[Amendment]] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return f"lv/{self.now.act}"

    def page(self, version: Version) -> Page:
        if version.begins == self.now.begins or len(self.now.versions) == 1:
            return self.now
        if version.begins not in self.pages:
            self.pages[version.begins] = _page(self.now.act, version.begins)
        return self.pages[version.begins]

    @property
    def read(self) -> list[Page]:
        return sorted([self.now, *self.pages.values()], key=lambda p: p.begins)

    def amendments(self, begins: str) -> list[Amendment]:
        """The acts that changed this one, with a sign for those in the version that began on a day."""
        if not self.now.amended:
            return []
        if begins not in self.lists:
            url = f"{SITE}/ajax/saistitie.php?do=show&doc_id={self.now.act}&type=468&version_date={begins[6:]}.{begins[4:6]}.{begins[:4]}&pants=0"
            status, body, headers = _get(url)
            doc = _law._html_doc(body, headers) if status == 200 else None
            rows = doc.xpath("//li[contains(@class, 'vlist')]") if doc is not None else []
            if not rows:
                die(f"{NAME} did not give the list of acts that changed {self.id} (HTTP {status}), so nobody can say whether this text is complete; try again later: {url}", EXIT_UPSTREAM, tool=TOOL)
            self.lists[begins] = [_amendment(r) for r in rows]
        return self.lists[begins]

    def missing(self, version: Version, day: str) -> list[Amendment]:
        """The changes in force on a day that the version for it does not hold."""
        return [a for a in self.amendments(version.begins) if not a.held and (a.begins or a.made) <= day and not (a.over and a.over <= day)]


def _fields(node: Any) -> dict[str, str]:
    """"Statuss: spēkā esošs" and the like, as the lists of the site give them for each act."""
    names = node.xpath(".//font[@class='fcw2']")
    return {_tidy(n.text_content()).rstrip(":"): _tidy(v.text_content()) for n in names if (v := n.getnext()) is not None}


def _amendment(row: Any) -> Amendment:
    link = next(a for a in row.xpath(".//div[contains(@class, 'text-container')]//a") if re.search(r"/ta/id/\d+", a.get("href") or ""))
    said = _fields(row)
    return Amendment(re.search(r"/ta/id/(\d+)", link.get("href"))[1], _tidy(link.text_content()), _day(said.get("Pieņemts")), _day(said.get("Stājas spēkā")), _day(said.get("Zaudē spēku")), said.get("Izdevējs") == "Satversmes tiesa", "ver_class" in _classes(row))


def _law_of(number: str) -> Law:
    page = _page(number)
    if page.fields.get("Izdevējs") == "Satversmes tiesa":
        die(f"{_address(number)} is a decision of the Constitutional Court, not a law: open it there, and save it with `fazan sources`", EXIT_USAGE, tool=TOOL)
    return Law(page)


# ---------------- a wording on a day ----------------


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force or unknown
    printed: str
    plain: str  # to compare two dates
    page: Page | None = None
    provision: Provision | None = None
    gaps: tuple[tuple[str, bool], ...] = ()


def _printed(p: Provision, marks: Iterable[str]) -> str:
    title = f": {p.title}" if p.title else ""
    notes = [NOTE + n for n in (*p.remarks, *(n.text for n in p.notes))]
    return "\n".join([heading(f"{p.block} — {p.label or 'Teksts'}{title}", marks), *(p.lines or (NO_WORDS,)), "", *notes]).rstrip()


_COURT = re.compile(r"atzīt\w* par (?:neatbilstoš|spēkā neesoš)|zaudē\w* spēku ar[^.]{0,40}Satversmes tiesas", re.I)


def _annulled(p: Provision, day: str) -> str:
    """The note that a court annulled or limited a part of the words by a day. A judgment often takes effect only later."""
    for said in (*(n.text for n in p.notes), *p.remarks):
        if found := _COURT.search(said):
            later = re.match(rf"[^.]{{0,40}}? no {_DOTTED}", said[found.start() :])
            if not later or _day(later[0]) <= day:
                return said
    return ""


_WHOLE = re.compile(r"(?:Pants|Punkts|Pielikums|Nodaļa|Sadaļa|Daļa|Iedaļa|Apakšnodaļa)", re.I)


def _starts(p: Provision, law: Law) -> dict[str, str]:
    """Act that changed the provision -> the day it began. An act that the note does not link is found by the day it was made."""
    known = {a.act: a for listed in law.lists.values() for a in listed}
    out: dict[str, str] = {}
    for n in p.notes:
        for at, (link, made) in enumerate(n.acts):
            for act in [link] if link else [a.act for a in known.values() if a.made == made] or [f"of {_iso(made)}"]:
                out[act] = (known[act].begins if act in known else "") or (n.begins if at == len(n.acts) - 1 else "")
    return out


def _read(law: Law, page: Page, p: Provision, day: str, twins: int = 1) -> Wording:
    marks, gaps, state = [], [], "in_force"
    late = [(what, begins, printed) for n in p.notes for what, begins, printed in n.parts() if begins > day]
    begun = max([d for d in _starts(p, law).values() if d and d <= day] + [d for n in p.notes for what, d, _ in n.parts() if d <= day and _WHOLE.fullmatch(what)], default="")
    if whole := next((d for what, d, _ in late if _WHOLE.fullmatch(what)), ""):
        state, marks = "not_yet_in_force", [f"NOT YET IN FORCE on this date: it starts {whole}"]
    elif p.gone and any(n.ends > day for n in p.notes):
        state, marks = "unknown", [f"CHECK: {NAME} prints no words, and the repeal begins later"]
        gaps.append((f"{NAME} prints no words for {p.label} on {_iso(day)}, though it was repealed only later: open {page.url}", True))
    elif p.gone:
        since = max([n.ends or n.begins for n in p.notes if n.gone] or [""])
        state, marks = "not_in_force", [f"NOT IN FORCE on this date: repealed{f' from {since}' if since else ''}"]
    else:
        marks.append(f"in force since {begun}" if begun else f"text of the act since {page.start or page.begins}")
        for what, begins, printed in late:
            if printed:
                marks.append(f"CHECK: a part begins on {begins}")
                gaps.append((f"{p.label} already holds a change that begins on {_iso(begins)}: {what}. Read the note under it", False))
        if not p.lines:
            marks.append(f"CHECK: {NAME} prints no words here, see the page")
            gaps.append((f"{NAME} prints no words for {p.label} and does not say that it was repealed: open {page.url}", True))
        if court := _annulled(p, day):
            marks.append("CHECK: the Constitutional Court annulled or limited a part of these words")
            gaps.append((f"the Constitutional Court annulled or limited a part of {p.label}, and the text still prints it: {court[-600:]}", False))
    if p.files:
        gaps.append((f"{p.label} holds pictures or attached files that were not read: open {page.url}#{p.block}", False))
    if twins > 1:
        marks.append(f"CHECK: this text has {twins} provisions of this number")
        gaps.append((f"{page.url} has {twins} provisions with the number {p.label}: say which one is meant", True))
    if page.reused(p.kind, p.number):
        gaps.append((f"in the text of {_iso(page.begins)} the number of {p.label} was struck out and used again, so it can stand for another rule than before: look for the old one under other numbers", False))
    if page.begins > _law._today8():
        gaps.append((f"the text of {_iso(page.begins)} starts in the future, and an act can still change it before that day", False))
    return Wording(state, _printed(p, marks), flat("\n".join([state, p.title, *p.lines, p.files])), page, p, tuple(gaps))


def _version_on(law: Law, day: str) -> Wording | Version:
    """The version for a day, or why there is none: then `printed` is the mark for the heading."""
    now = law.now
    unknown = lambda mark, gap: Wording("unknown", f"CHECK: {mark}", "unknown", gaps=((gap, True),))  # noqa: E731
    if now.over and day >= now.over:
        return Wording("not_in_force", f"NOT IN FORCE on this date: the act ended on {now.over}", "not_in_force")
    if (first := now.start or now.made) and day < first:
        return Wording("not_yet_in_force", f"NOT YET IN FORCE on this date: the act starts on {first}", "not_yet_in_force")
    if not now.start:
        return unknown("no day is given for the start of the act", f"{NAME} gives no day on which {law.id} came into force: open {now.url}")
    valid = [v for v in now.versions if v.begins <= day and (not v.ends or day <= v.ends)]
    if len(valid) == 1:
        return valid[0]
    if valid:
        return unknown(f"{NAME} lists {len(valid)} versions for this date", f"{NAME} lists {len(valid)} versions of {law.id} for {_iso(day)}, and nothing says which one counts: {now.url}")
    if now.versions and day < now.versions[0].begins:
        return unknown(f"{NAME} has no text this old, its first one starts on {now.versions[0].begins}", f"on {_iso(day)} this act was in force (since {_iso(now.start)}), but the first text on {NAME} starts on {_iso(now.versions[0].begins)}: look for the older words in the gazette of the time")
    return unknown(f"{NAME} lists no version for this date", f"{NAME} lists no version of {law.id} for {_iso(day)}: open {now.url}")


def _label(law: Law, kind: str, number: str) -> str:
    dotted = re.sub(rf"(\d+)([{_UP}]*)", r"\1.\2", number)
    word = next((p.label.rpartition(" ")[2] for p in law.now.provisions if p.kind == kind), "pants")
    return {"pn": f"Pārejas noteikumu {dotted} punkts", "piel": f"{dotted} pielikums".strip().capitalize()}.get(kind, f"{dotted} {word}")


def _nothing(law: Law, kind: str, number: str, mark: str) -> str:
    block = _named([Provision(kind, number, "", "", (), (), ())])[0].block
    return heading(f"{block} — {_label(law, kind, number)}", [mark]) + f"\n{NO_WORDS}"


def wordings(law: Law, kind: str, number: str, days: Iterable[str]) -> dict[str, list[Wording]]:
    """The provision on each day. A text that does not hold it is put in time by the texts that do."""
    out: dict[str, list[Wording]] = {}
    absent: dict[str, Page] = {}
    for day in sorted(set(days)):
        version = _version_on(law, day)
        if isinstance(version, Wording):
            out[day] = [replace(version, printed=_nothing(law, kind, number, version.printed))]
            continue
        law.amendments(version.begins)  # first: it dates the changes that the notes name
        page = law.page(version)
        found = page.find(kind, number)
        out[day] = [_read(law, page, p, day, len(found)) for p in found]
        if not found:
            absent[day] = page
    if not absent and any(w.provision for ws in out.values() for w in ws):
        return out
    held = [p.begins for p in law.read if p.find(kind, number)]
    for version in (law.now.versions[-1:] + law.now.versions[:1]) if not held else ():
        if not held and (page := law.page(version)).find(kind, number):
            held.append(page.begins)
    if not held:
        places = ", ".join(_iso(p.begins) for p in law.read if p.begins)
        die(f"{law.id} ({law.now.title}) has no {_label(law, kind, number)} in the texts of {places or 'its page'}: look at {law.now.url}", EXIT_NOT_FOUND, tool=TOOL)
    for day, page in absent.items():
        earlier = any(b <= day for b in held)
        state, mark = ("not_in_force", "NOT IN FORCE on this date: an older text of the act has this provision, the one of this day has not") if earlier else ("not_yet_in_force", "NOT YET IN FORCE on this date: the text of this day has no such provision, a later one has")
        out[day] = [Wording(state, _nothing(law, kind, number, mark), state, page)]
    return out


# ---------------- the acts that changed it ----------------


_LIST = rf"\d+\.[{_UP}]*(?:\s*(?:,|un|vai|–|-|līdz)\s*\d+\.[{_UP}]*)*"
_GROUPS = {"p": rf"(?P<list>{_LIST})\s*(?:pant|punkt)", "piel": rf"(?P<list>{_LIST})\s*pielikum", "pn": rf"pārejas noteikum\w*\s*(?P<list>{_LIST})\s*punkt"}


def _order(number: str) -> tuple[int, int]:
    found = re.match(rf"(\d+)\.?([{_UP}]*)", number)
    return (int(found[1]), int(found[2].translate(_PLAIN) or 0)) if found else (0, 0)


def names(text: str, kind: str, number: str) -> bool:
    """Whether a text names a provision, also inside a list: "40. un 53. pantā", "12.–15. pants"."""
    if kind == "piel" and not number:
        return "pielikum" in text.lower()
    for m in re.finditer(_GROUPS[kind], _tidy(text), re.I):
        for one in re.finditer(rf"(\d+\.[{_UP}]*)(?:\s*(?:–|-|līdz)\s*(\d+\.[{_UP}]*))?", m["list"]):
            if _order(one[1]) <= _order(number) <= _order(one[2] or one[1]):
                return True
    return False


_EVERYWHERE = re.compile(r"\bvis(?:ā|ās|os)\b[^.]{0,20}\b(?:likum|tekst|kodeks|noteikum|pant|punkt)|likuma tekstā|noteikumu tekstā", re.I)


def _own_lines(page: Page) -> list[str]:
    """What an amending act says itself, without the words it writes into other acts, which stand in quotation marks."""
    out, inside = [], False
    for line in (line for p in page.provisions for line in p.lines):
        opens = bool(re.match(r"[\"“”„«]", line))
        if re.match(r"(?:Likums|Kodekss|Noteikumi|Lēmums) stājas spēkā", line):  # its own last line, even when a quotation was not closed
            inside = False
        if not inside and not opens:
            out.append(line)
        inside = (inside or opens) and not re.search(r"[\"“”»][.;,]?$", line)
    return out


def _missing(law: Law, version: Version, day: str, kind: str, number: str) -> list[str]:
    """The changes that the text of a day lacks. For one provision only those that may touch it: the acts are read for that."""
    out = []
    for n, a in enumerate(law.missing(version, day)):
        if kind and n < MAX_ACTS and not a.judgment:
            text = " ".join(line for p in _page(a.act).provisions for line in p.lines)
            if not names(text, kind, number) and not _EVERYWHERE.search(text):
                continue
        out.append(a.told)
    return out


_START = re.compile(r"(?:stājas|stājušies|stāsies) spēkā|piemēro(?:jam|)\b|piemērojam|attiecinām|zaudē spēku", re.I)
_COMMAND = re.compile(rf"(?:\d+\.[\d.{_UP}]*\s*)?(?:Izteikt|Izslēgt|Papildināt|Aizstāt|Svītrot|Izdarīt|izteikt|izslēgt|papildināt|aizstāt|svītrot)\b")


@dataclass
class Rules:
    texts: dict[str, list[str]] = field(default_factory=dict)  # act -> its rules as they are printed
    titles: dict[str, str] = field(default_factory=dict)
    gaps: dict[str, bool] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def add(self, act: str, title: str, printed: Iterable[str]) -> None:
        self.titles.setdefault(act, title)
        held = self.texts.setdefault(act, [])
        held += [p for p in printed if p not in held]


def _from_act(rules: Rules, act: str, mentions: str = "") -> bool:
    """The provisions of an amending or repealing act on its start and on older cases. False: none was found."""
    page = _page(act)
    if page.marked:
        found = [p for p in page.provisions if p.lines and (not p.kind and _START.search(p.text) or p.is_rule and (_START.search(p.text) or mentions and mentions in p.text))]
        rules.add(f"lv/{act}", page.title, [_printed(p, [f"in force since {begun}" if (begun := max((n.begins for n in p.notes), default="")) else f"text of the act since {page.start or page.begins}"]) for p in found[:MAX_RULES]])
        if found[MAX_RULES:]:
            rules.gaps[f"these provisions of {page.title} ({page.url}) may say to which cases it applies, and were not printed: {', '.join(p.label for p in found[MAX_RULES:])}"] = False
    else:
        found = [line for line in _own_lines(page) if _START.search(line) and not _COMMAND.match(line)]
        if found:
            rules.add(f"lv/{act}", page.title, ["\n".join([heading("teksts — Teksts", ["as first published"]), *found])])
    if not found:
        rules.titles.pop(f"lv/{act}", None)
        rules.texts.pop(f"lv/{act}", None)
        rules.gaps[f"{page.title} ({page.url}) changed or ended this provision or a part of it, and no provision on its start or on older cases was found in it. Read its last provisions"] = False
    return bool(found)


def _rules(law: Law, kind: str, number: str, found: dict[str, list[Wording]], first: str, last: str) -> Rules:
    """The rules on the changes from shortly before the first date to the last."""
    out = Rules()
    recent = str(int(first) - applicable.RECENT)
    provisions = [w.provision for ws in found.values() for w in ws if w.provision]
    dated: dict[str, str] = {}
    for p in provisions:
        for act, begins in _starts(p, law).items():
            dated[act] = max(begins, dated.get(act, ""))
    for act in [a for a, begins in dated.items() if not begins]:
        made = act[3:].replace("-", "") if act.startswith("of ") else max((day for p in provisions for n in p.notes for a, day in n.acts if a == act), default="")
        if recent < made <= last:  # shortly before or between the dates, and nobody says from when
            out.gaps[f"an act of {_iso(made)}{'' if act.startswith('of ') else f' (lv/{act})'} changed this provision, and {NAME} gives no day for its start"] = False
            dated[act] = made
    changes = {act: begins for act, begins in dated.items() if act.isdigit() and recent < begins <= last}
    judgments = {a.act: a for listed in law.lists.values() for a in listed if a.judgment}
    page = max((w.page for ws in found.values() for w in ws if w.page), key=lambda p: p.begins, default=law.now)
    young = page.start > recent
    own, others, told = [], [], set()
    for p in page.provisions:
        if (p.kind, p.number) == (kind, number) or p.gone or not p.lines:
            continue
        by = {*_starts(p, law)} & {*changes}
        if p.is_rule and (names(p.text, kind, number) or by or young and _START.search(p.text)) or young and not p.kind and _START.search(p.text):
            own.append(p)
            told |= by
        elif p.is_rule:
            others.append(p)
    own.sort(key=lambda p: not names(p.text, kind, number))
    if own:
        printed = []
        for p in own[:MAX_RULES]:
            begun = max((d for d in _starts(p, law).values() if d), default="")
            printed.append(_printed(p, [f"in force since {begun}" if begun else f"text of the act since {page.start}"]))
        out.add(law.id, law.now.title, printed)
    if left := [*own[MAX_RULES:], *(others if changes else [])]:
        out.notes.append(f"{len(left)} more transitional provisions of the act are not printed: number{'s' * (len(left) > 1)} {', '.join(p.number for p in left[:60])}{', ...' if len(left) > 60 else ''} ({page.url})")
    newest = sorted(changes, key=lambda act: changes[act], reverse=True)
    for act in [a for a in newest if a in judgments]:
        out.gaps[f"a judgment of the Constitutional Court of {_iso(judgments[act].made)} is noted among the changes: {judgments[act].title} ({_address(act)}). It was not read: open it and see from when and to which cases it applies"] = False
    laws = [a for a in newest if a not in judgments]
    for act in laws[:MAX_ACTS]:
        before = dict(out.gaps)
        if not _from_act(out, act) and act in told:
            out.gaps = before  # its rule stands in the act itself
    if laws[MAX_ACTS:]:
        out.gaps[f"these amending acts were not read: {', '.join(_address(a) for a in laws[MAX_ACTS:])}"] = False
    if law.now.over and recent < law.now.over <= last:
        for act in law.now.ended_by[:2]:
            _from_act(out, act, law.now.fields.get("Nosaukums", ""))
        if not law.now.ended_by:
            out.gaps[f"the act ended on {_iso(law.now.over)}, and {law.now.url} names no act that did it"] = False
    return out


# ---------------- commands ----------------


def _hits(query: str, inflected: bool) -> tuple[list[dict[str, str]], int]:
    asked = {"loc1": int(inflected), "fraze1": 0, "vf_title": query, "st_groz": 1, "na_status1": 1, "na_status2": 1, "na_status3": 1, "vf_radit_nos": 1, "vf_sort_type": 0}
    data = quote(json.dumps(asked, ensure_ascii=False, separators=(",", ":")), safe="")
    rows: list[dict[str, str]] = []
    total = 0
    for page in range(MAX_PAGES):
        url = f"{SITE}/ajax/search_center.php?data={data}" + (f"&more={page * PAGE}" if page else "")
        status, body, headers = _get(url)
        text = body.decode("utf-8", "replace")
        if status == 200 and not page and "Nav atrasts neviens" in text:
            return [], 0
        doc = _law._html_doc(body, headers) if status == 200 else None
        here = []
        for li in doc.xpath("//li") if doc is not None else []:
            link = next((a for a in li.xpath(".//a[contains(@class, 'title-text')]") if re.search(r"/ta/id/\d+", a.get("href") or "")), None)
            if link is not None:
                here.append({**_fields(li), "id": re.search(r"/ta/id/(\d+)", link.get("href"))[1], "title": _tidy(link.text_content())})
        count = re.search(r"Atrast\w* (\d+)", text)
        total = int(count[1]) if count else total
        if not here or not total:
            die(f"{NAME} answered the search with a page that cannot be read (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        rows += here
        if len(rows) >= total:
            break
    return rows, total


def _plain(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def find_laws(query: str) -> list[dict[str, str]]:
    """Acts by the words of their title. Laws come before regulations, and those in force before those that ended."""
    query = _tidy(query)
    if not re.search(r"\w", query):
        return []
    rows, total = _hits(query, False)
    if not rows:  # the words with other endings: "darba likumā" for "darba likums"
        rows, total = _hits(query, True)
    if len(rows) < total:
        info(f"WARNING: {NAME} has {total} hits and only the newest {len(rows)} were read: use more words of the title", tool=TOOL)

    def rank(r: dict[str, str]) -> tuple[Any, ...]:
        return (
            r.get("Statuss") == "zaudējis spēku", _plain(r["title"]) != _plain(query), r.get("Veids") != "likums", r.get("Izdevējs") not in ("Saeima", "Ministru kabinets", "Satversmes Sapulce", "Augstākā Padome"),
            bool(re.match(r"Par |Grozījum", r["title"])), len(r["title"]),
        )

    laws = [r for r in rows if r.get("Izdevējs") != "Satversmes tiesa"]
    return [
        {
            "id": f"lv/{r['id']}",
            "title": r["title"] + (f" ({r['Izdevējs']} Nr. {r['Numurs']}, {r.get('Pieņemts', '')})" if r.get("Numurs") else ""),
            "citation_url": _address(r["id"]),
            **({"vigencia_agotada": "S"} if r.get("Statuss") == "zaudējis spēku" else {}),
        }
        for r in sorted(laws, key=rank)
    ]


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"No Latvian act has {a.query!r} in its title", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def place(text: str) -> tuple[str, str, str] | None:
    """(kind, number, point) of a provision as people write it: "155", "155. pants", "14^1", "14.¹ panta 2. daļa", "pn 25", "1. pielikums".

    `point` is set for "14.1", which is article 14.¹ of a law, but point 14.1 of a regulation."""
    said = _tidy(text).lstrip("#")
    if annex := re.fullmatch(rf"(?:(\d+)\.?(?:([{_UP}]+)|[\^_](\d+))?\.?\s*|([ivx]+)\s+)?(?:pielikums|piel\.?)(?:\s*(\d+)(?:([{_UP}]+)|[\^_](\d+))?)?\.?", said, re.I):
        number = annex[1] or annex[5] or (annex[4] or "").upper()
        return "piel", number + (annex[2] or annex[6] or (annex[3] or annex[7] or "").translate(_RAISED)), ""
    kind = "p"
    if transitional := re.match(r"(?:pārejas noteikum\w*|pn)\b\.?\s*|pn(?=\d)", said, re.I):
        kind, said = "pn", said[transitional.end() :]
    found = re.fullmatch(rf"(?:p(?=\d)|pants?\s+|punkts\s+)?(\d+)(?:\.?([{_UP}]+)|\.?[\^_](\d+)|\.(\d+)(?:\.\d+)*)?\.?\s*(?:(?:pant|punkt|apakšpunkt|p\.|\(|daļ).*)?", said, re.I)
    return (kind, found[1] + (found[2] or (found[3] or "").translate(_RAISED)), found[4] or "") if found else None


def _request(a: argparse.Namespace) -> tuple[Law, str, str]:
    named = recognise(a.id)
    if named is None or named.source != "lv":
        die(f"{a.id!r} is not a Latvian act: write lv/ and its number on likumi.lv, such as lv/26019, or its address there. Find it with `fazan search --in lv WORDS`", EXIT_USAGE, tool=TOOL)
    said = a.article or (named.provision if re.match(r"#(?:p|pn|piel)\d", named.provision) else "")
    asked = place(said) if said else ("", "", "")
    if asked is None:
        die(f"{said!r} is not a provision: write 155, \"14^1\" for a raised number, \"pn 25\" for a transitional provision or \"1. pielikums\" for an annex", EXIT_USAGE, tool=TOOL)
    kind, number, point = asked
    act = named.id.partition("/")[2]
    if act == CIVIL_CODE[0] and kind:
        part = next(id_ for last, id_ in CIVIL_CODE[1] if _order(number)[0] <= last) if kind == "p" else "90219"
        die(f"lv/{act} is the whole Civil Code on one page, where the articles are not marked. Ask for lv/{part}, the part with {said}", EXIT_USAGE, tool=TOOL)
    law = _law_of(act)
    if kind and not law.now.marked:
        die(f"{law.id} ({law.now.title}) is printed as it was published, and its provisions are not marked: read all of it with `fazan law lv text {law.id}`", EXIT_USAGE, tool=TOOL)
    if point:
        raised = number + point.translate(_RAISED)
        holds = [p for p in law.now.find(kind, number) if any(re.match(rf"{number}\.{point}\b", line) for line in (*p.lines, *p.remarks))]
        if holds and law.now.find(kind, raised):
            die(f"{law.id} has both a point {number}.{point}. and a number {_label(law, kind, raised)}: write {number} for the first, \"{number}^{point}\" for the second", EXIT_USAGE, tool=TOOL)
        if holds or not _label(law, kind, number).endswith("pants"):
            info(f"{number}.{point} is read as a part of {_label(law, kind, number)}. For a raised number write \"{number}^{point}\"", tool=TOOL)
        else:
            number = raised
    return law, kind, number


def cmd_text(a: argparse.Namespace) -> None:
    law, kind, number = _request(a)
    day = _law._check_date8(a.as_of, "--as-of") or _law._today8()
    version = _version_on(law, day)
    if kind:
        found = wordings(law, kind, number, [day])[day]
    elif isinstance(version, Wording):
        die(f"{NAME} has no text of {law.id} ({law.now.title}) for {_iso(day)}: {version.printed}", EXIT_UPSTREAM if version.state == "unknown" else EXIT_NOT_FOUND, tool=TOOL)
    else:
        law.amendments(version.begins)
        page = law.page(version)
        found = [_read(law, page, p, day) for p in page.provisions]
    page = found[0].page or law.now
    missing = _missing(law, version, day, kind, number) if isinstance(version, Version) else []
    state = found[0].state if kind else "in_force"
    gaps = list(dict.fromkeys(g for w in found for g, _ in w.gaps))
    if not kind and len(gaps) > 3:  # the headings say it
        gaps = [f"{len(gaps)} open points: look for CHECK in the headings and at the notes"]
    for told in (*(f"NOT IN THIS TEXT: {m}" for m in missing), *gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {law.id}: {told}", tool=TOOL)
    label = (found[0].provision.label if found[0].provision else _label(law, kind, number)) if kind else ""
    address = _address(law.now.act, version.begins if isinstance(version, Version) and len(law.now.versions) > 1 else "") + (f"#{found[0].provision.block}" if kind and found[0].provision else "")
    head = [f"# {law.now.title}{f', {label}' if label else ''}", "", f"- **Act:** `{law.id}`", f"- **Citation URL:** {address}", f"- **Text of:** {_iso(day)}", f"- **Source:** {_law.CREDITS['lv']}", *(f"- **WARNING, not in this text:** {m}" for m in missing), *(f"- **WARNING:** {g}" for g in gaps)]
    write_artifact(
        a.out,
        safe_filename(f"{law.id}{f'_{kind}{number.translate(_CARET)}' if kind else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(w.printed for w in found)]) + "\n",
        kind="law",
        source_url=page.url,
        retrieved_at=page.retrieved,
        source_bytes=page.body,
        citation_url=address,
        version_or_as_of=day,
        extra={"id": law.id, "jurisdiction": "lv", "official": True, "article": label or None, "act_status": state, "gaps": gaps, "unmerged_changes": missing},
    )


_CARET = str.maketrans({raised: f"^{n}" for n, raised in enumerate(_UP)})  # a file name must tell 14.¹ from 141


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    law, kind, number = _request(a)
    if not kind:
        die(f"which provision? For example `fazan compare {law.id} 1`, or `fazan compare {law.id} \"14^1\"` for a raised number", EXIT_USAGE, tool=TOOL)
    first, last = min(days.values()), max(days.values())
    found = wordings(law, kind, number, days.values())
    by_words: dict[str, list[str]] = {}
    for day, ws in found.items():
        by_words.setdefault("\n\n".join(w.printed for w in ws), []).append(day)
    body: list[str] = []
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name, d in days.items() if d == day), "", words, ""]
    gaps = {g: unread for ws in found.values() for w in ws for g, unread in w.gaps}
    for day in found:
        if isinstance(version := _version_on(law, day), Version):
            gaps |= {f"the text of {_iso(day)} does not hold this change yet: {m}. Read it": True for m in _missing(law, version, day, kind, number)}
    plains = {"\n\n".join(w.plain for w in ws) for ws in found.values()}
    rules = _rules(law, kind, number, found, first, last)
    gaps |= rules.gaps
    read = [w for ws in found.values() for w in ws if w.provision]
    begins = [d for w in read for d in (*_starts(w.provision, law).values(), *(d for n in w.provision.notes for _, d, _ in n.parts()))]
    label = read[-1].provision.label if read else _label(law, kind, number)
    if len(plains) > 1 and len({w.page.begins for w in read}) > 1 and not any(first < d <= last for d in begins):
        gaps[f"the words differ between the dates, and {NAME} does not note under {label} which act changed them: open the older text and look"] = False
    coming = {(what, d) for w in read for n in w.provision.notes for what, d, printed in n.parts() if d > last and not printed}
    ahead = [v for v in law.now.versions if v.begins > last]
    printed = [line for texts in rules.texts.values() for text in texts for line in text.splitlines() if not line.startswith((">", "#"))]
    later = any(first < d for line in printed for d in applicable.rule_dates(line))
    newest = read[-1] if read else None
    page = newest.page if newest else law.now
    return applicable.Comparison(
        act=law.id,
        article=label,
        title=f"{law.now.title}, {label}",
        body=[*body, RULES, "", *(part for act, texts in rules.texts.items() for part in (f"## {act}: {rules.titles[act]}", "", *(t + "\n" for t in texts)))],
        act_status={name: found[day][0].state for name, day in days.items()},
        differs=len(plains) > 1 or later and any(first < d for d in begins),
        changing_acts=[{"id": act, "rules": len(texts)} for act, texts in rules.texts.items()],
        gaps=gaps,
        source_url=page.url,
        citation_url=_address(law.now.act, page.begins if len(law.now.versions) > 1 else "") + (f"#{newest.provision.block}" if newest else ""),
        notes=[
            *(f"this provision changes again on {_iso(d)}: {what}" for what, d in sorted(coming, key=lambda c: c[1])),
            *([f"the act has a later version from {_iso(ahead[0].begins)}, which was not compared"] if ahead else []),
            *([f"the act ends on {_iso(law.now.over)}"] if law.now.over > last else []),
            *rules.notes,
        ],
        recent=[*rules.texts],
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("lv", help="Latvian law from Likumi.lv, each provision as it stood on a day, in Latvian").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find an act by Latvian words of its title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day")
    p.add_argument("id", help="lv/26019: the number of the act on likumi.lv with lv/ in front, or its address there")
    p.add_argument("--article", help='155, "14^1" for a raised number, "pn 25" for a transitional provision, "1. pielikums" for an annex')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the transitional provisions of the act and of the acts that changed it", comparison)
    p.add_argument("id")
    p.add_argument("--article")
