"""Slovak law from Slov-Lex, the portal of the Ministry of Justice: `fazan law sk search|text|applicable`.

Slov-Lex dates the act as a whole: a table lists its versions, each with the acts that changed it, and each version is one page.
A page holds only what was in force on its days: a provision that starts later is left out until then. The site does not say
which act changed which provision, so the day of a change is found by reading versions between two dates. Rulings of the
Constitutional Court stand in the table only when they changed the text: the others are found by their title.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import cached_property
import json
import re
from typing import Any, Iterable
import unicodedata

from lxml import etree, html as lxml_html

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading

TOOL = "law"
SITE = "https://static.slov-lex.sk/static/SK/ZZ/"
SEARCH = "https://api-gateway.slov-lex.sk/vyhladavanie/predpisZbierky/rozsirene"  # what the search page of the portal asks
FIRST = "vyhlasene_znenie"  # the act as it was published
MAX_STEPS = 8  # versions read to find the days of the changes: each is a page of 1 to 5 MB
MAX_RULES = 4  # changing acts read for the rules of one comparison
MAX_PRINTED = 25  # transitional provisions printed of one act: a new code has a hundred
NEW = 60  # days in which a published act may still be missing from the table of the act it changes
IMAGE = "[IMAGE: see the official page]"
_NUMBERED = ("paragraf", "clanok", "ustavnyclanok", "priloha")
_HOLDERS = ("text", "text2", "blokTextu", "citat")  # words, or the parts that a changing act quotes
_RULINGS = ("Nález", "Uznesenie")
# "Tento zákon nadobúda účinnosť 1. novembra 2022", not "Pracovný poriadok nadobúda účinnosť dňom, ktorý je v ňom určený"
_STARTS = re.compile(r"\bT(?:ento|áto|oto)\s+(?:\w+\s+)?(?:zákon|vyhláška|nariadenie|opatrenie|uznesenie|výnos|dekrét|oznámenie|rozhodnutie)\b[^.]{0,60}\b(?:nadobúda|nadobudne)\s[^.]{0,60}\bú?činnosť", re.I)
_TRANSITIONAL = re.compile(r"prechodn", re.I)


# ---------------- what the site answers ----------------


def _get(url: str, missing: str = "") -> tuple[Any, str, bytes] | None:
    """(page, when it came, its bytes). None: the site has no such page. Any other failure, or a page cut short, ends the run."""
    status, body, headers, _ = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    if status == 404:
        return None
    doc = None
    if status == 200 and b"</html>" in body[-200:].lower():
        try:
            doc = lxml_html.document_fromstring(body, parser=lxml_html.HTMLParser(encoding="utf-8", huge_tree=True))
        except (etree.ParserError, etree.XMLSyntaxError):
            pass
    if doc is None:
        die(f"Slov-Lex gave no usable page for {url} (HTTP {status}); try again later. This does not say that the law does not exist", EXIT_UPSTREAM, tool=TOOL)
    return doc, headers[RETRIEVED_AT], body


def _asked(params: dict[str, Any]) -> tuple[list[dict[str, Any]], int] | None:
    """(acts, how many there are in all) from the search of the portal. None: it did not answer."""
    status, body, _, _ = cached_get(SEARCH, params=params, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    try:
        found = json.loads(body) if status == 200 else None
        # Corrections of a printing error have a number of another form, 2013/c66-r1, and are no acts.
        return [{**d, "path": at[1], "nazov": _flat(d["nazov"])} for d in found["docs"] if (at := re.fullmatch(r"/SK/ZZ/(\d{4}/\d+)(?:/.*)?", d["iri"]))], int(found["numFound"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def _flat(text: str) -> str:
    return " ".join(text.split())


def _next(day: str) -> str:
    return (date.fromisoformat(_law._iso_date(day)) + timedelta(days=1)).strftime("%Y%m%d") if day < "99991231" else day


def _back(day: str, days: int) -> str:
    return (date.fromisoformat(_law._iso_date(day)) - timedelta(days=days)).strftime("%Y%m%d")


# ---------------- the text of a version ----------------


def _kind(node: Any) -> str:
    return (node.get("class") or "").partition(" ")[0] if isinstance(node.tag, str) else ""


def _is_part(node: Any) -> bool:
    return "Skupina" in (node.get("class") or "").split() if isinstance(node.tag, str) else False


_UNITS = re.compile(r"(?:^|[\s(])(?:mm|cm|dm|m|km|s)$")


def words(node: Any, notes: set[str]) -> list[str]:
    """The words under a node, without the marks of footnotes. A table gives a line for each row, its cells parted by " | "."""
    out = [node.text or ""]

    def walk(parent: Any) -> None:
        for e in parent:
            name = e.tag if isinstance(e.tag, str) else ""
            tail = e.tail or ""
            if name == "a" and (e.get("href") or "").startswith("#poznamky."):
                mark = e.text_content()
                out[-1] += re.sub(r"^\s*\w+\s*\)?", "", mark)
                if ")" not in mark and tail.lstrip().startswith(")"):
                    tail = tail.lstrip()[1:]
            elif name == "a" and "priloha" in (e.get("class") or ""):
                out.extend([f"[ANNEX FILE, not read here: {_flat(e.text_content())}]", ""])
            elif name == "sup" and tail.lstrip().startswith(")") and _flat(e.text_content()) in notes and not _UNITS.search(out[-1]):
                tail = tail.lstrip()[1:]  # a mark without a link
            elif name in ("img", "svg", "math", "object"):
                out[-1] += f" {IMAGE} "
            elif name == "tr":
                cells = [_flat(" ".join(words(c, notes))) for c in e if c.tag in ("td", "th")]
                out.extend([" | ".join(cells) if any(cells) else "", ""])
            elif name:
                block = name in ("br", "p", "div", "li", "table")
                if block:
                    out.append("")
                out[-1] += e.text or ""
                walk(e)
                if block and name != "br":
                    out.append("")
            out[-1] += tail

    walk(node)
    return [line for part in out if (line := _flat(re.sub("[\u00ad\u200b\ufeff]", "", part)))]


def lines_of(nodes: Iterable[Any], notes: set[str], lead: str | None = "") -> list[str]:
    """The lines of a provision: "(1) Zamestnávateľ ...", each with its own number before it. lead: the words before the first node."""
    out: list[str] = []
    label = ""

    def add(lines: list[str]) -> None:
        nonlocal label
        if lines and label:
            lines = [f"{label} {lines[0]}", *lines[1:]]
            label = ""
        out.extend(lines)

    add([_flat(lead)] if (lead or "").strip() else [])
    for e in nodes:
        kind = _kind(e)
        if kind.endswith("Oznacenie"):
            if label:
                out.append(label)
            label = " ".join(words(e, notes))
        elif _is_part(e) or kind in _HOLDERS and any(_is_part(x) or _kind(x) in _HOLDERS for x in e):
            add(lines_of(e, notes, e.text))
        elif isinstance(e.tag, str):
            add(words(e, notes))
        if (e.tail or "").strip():
            add([_flat(e.tail)])
    if label:
        out.append(label)
    return out


@dataclass(frozen=True)
class Unit:
    """A section (§), an article (Čl.), an annex, or words without a number."""

    id: str
    key: str  # the same in every version: paragraf-152
    label: str
    title: str
    lines: tuple[str, ...]
    above: tuple[str, ...]  # the headings it stands under
    anchor: str

    @property
    def text(self) -> str:
        return " ".join(self.lines)

    @property
    def starts(self) -> bool:
        """Whether it says when the act, or a part of it, starts. An amendment that is quoted in it does not count."""
        return self.title.lower() == "účinnosť" or bool(_STARTS.search(re.sub(r"„.*?[“”]", "", self.text)))

    @property
    def transitional(self) -> bool:
        """By its title, or by the chapter it stands in: that often holds other provisions too."""
        if _TRANSITIONAL.search(self.title):
            return True
        older = not self.title or re.search(r"účinn|doteraj|\bpred(?:o dňom)?\b|začat", self.text, re.I)
        return bool(_TRANSITIONAL.search(" ".join(self.above)) and older and not re.search(r"spoločn|splnomocňovac|zrušovac|záverečn|účinnosť", self.title, re.I))


@dataclass(frozen=True)
class Page:
    """One version of an act, with what the site says of the act."""

    url: str
    doc: Any = field(repr=False, compare=False)
    retrieved: str = ""
    body: bytes = field(default=b"", repr=False, compare=False)

    def told(self, name: str) -> str:
        """A line of the table on the act: "Názov:"."""
        return _flat(next(iter(self.doc.xpath('//table[@id="InfoTable"]//tr[td[1][starts-with(normalize-space(.), $n)]]/td[2]', n=name)), etree.Element("x")).xpath("string(.)"))

    @property
    def title(self) -> str:
        return self.told("Názov")

    @property
    def citation(self) -> str:
        return self.told("Číslo predpisu")

    @property
    def published(self) -> str:
        found = re.fullmatch(r"(\d\d)\.(\d\d)\.(\d{4})", self.told("Dátum vyhlásenia"))
        return f"{found[3]}{found[2]}{found[1]}" if found else ""

    @property
    def repealed_by(self) -> list[str]:
        """Year and number of the acts that repealed this one, as the page lists them."""
        lists = self.doc.xpath('//button[contains(@class, "accordion_relations") and contains(., "Predpis je zrušený")]/following-sibling::div[1]')
        return list(dict.fromkeys(m[1] for box in lists for link in box.xpath(".//a/@href") if (m := re.search(r"/ZZ/(\d{4}/\d+)", link))))

    @cached_property
    def units(self) -> list[Unit]:
        """The whole act, without signatures and footnotes."""
        notes = {_flat(e.text_content()).rstrip(")") for e in self.doc.xpath('//div[@id="poznamky"]//div[@class="poznamkaOznacenie"]')}
        out: list[Unit] = []
        used: set[str] = set()
        act = self.doc.get_element_by_id("predpis")

        def add(key: str, label: str, title: str, lines: list[str], above: tuple[str, ...], anchor: str) -> None:
            name, n = key, 1
            while name in used:
                n += 1
                name = f"{key}~{n}"
            used.add(name)
            out.append(Unit(name, key, label, title, tuple(lines), above, anchor))

        def head(part: Any, end: str) -> str:
            return " ".join(line for e in part if _kind(e) == _kind(part) + end for line in words(e, notes))

        def numbered(part: Any, above: tuple[str, ...], group: str) -> None:
            kind, label, title = _kind(part), head(part, "Oznacenie"), head(part, "Nadpis") or ("" if _law.dates_in(group) else group)  # a dated heading goes on to sections of other years
            lines = lines_of([e for e in part if _kind(e) not in (kind + "Oznacenie", kind + "Nadpis")], notes, part.text)
            anchor = part.get("id") or ""
            if kind == "priloha":
                named = re.match(r"Príloha(?:\s+č\.\s*(\w+))?", label, re.I)
                key = f"priloha-{named[1].lower()}" if named and named[1] else "priloha"
                title = title or label if not named or label != named[0] else title
                label = _flat(named[0]) if named else label[:60] or "Príloha"
            else:
                number = re.search(r"-(\d+\w*)$", anchor)
                key = f"{'paragraf' if kind == 'paragraf' else 'clanok'}-{number[1].lower()}" if number else re.sub(r"\W+", "_", label).strip("_").lower() or kind
            add(key, label or key, title, lines, above, anchor)

        def walk(parent: Any, above: tuple[str, ...], group: str) -> None:
            loose: list[str] = []
            first = ""

            def flush() -> None:
                nonlocal first
                if loose:
                    add("text", "Text bez čísla", "", [*loose], above, first)
                    loose.clear()
                first = ""

            for e in parent:
                kind = _kind(e)
                inner = _is_part(e) and any(_kind(x) in _NUMBERED and _is_part(x) and not _quoted(x, e) for x in e.iterdescendants("div"))
                if kind in _NUMBERED and _is_part(e) and not inner:
                    flush()
                    numbered(e, above, group)
                elif inner:
                    flush()
                    named = _flat(f"{head(e, 'Oznacenie')} {head(e, 'Nadpis')}")
                    walk(e, (*above, named), named if kind == "skupinaParagrafov" else "")
                elif kind.endswith(("Oznacenie", "Nadpis")) or parent is act and (kind.startswith("predpis") or kind == "text2"):
                    continue
                elif isinstance(e.tag, str):
                    first = first or e.get("id") or ""
                    loose.extend(lines_of([e], notes))
            flush()

        walk(act, (), "")
        for annexes in self.doc.xpath('//div[@id="prilohy"]'):
            walk(annexes, (), "")
        if not any(u.key != "text" for u in out):  # a notice: its words can stand where other acts have their signatures
            for e in act:
                if _kind(e) == "text2" and (said := words(e, notes)):
                    add("text", "Text bez čísla", "", said, (), e.get("id") or "")
        return out


def _quoted(node: Any, top: Any) -> bool:
    """Whether a section stands inside the words that a changing act puts into another one."""
    for up in node.iterancestors():
        if up is top:
            return False
        if _kind(up) in ("citat", "blokTextu"):
            return True
    return False


# ---------------- an act and its versions ----------------


@dataclass(frozen=True)
class Version:
    name: str  # 20230101, the end of its address
    begins: str
    ends: str  # the last day, "" when none is given
    by: tuple[str, ...]  # the pages of the acts that changed it, 2022/350/20221101


def _versions(doc: Any, path: str) -> list[Version]:
    """The table of an act, oldest first. The act as published comes first and has no days."""
    out = []
    for row in doc.xpath('//tr[contains(concat(" ", @class, " "), " effectivenessHistoryItem ")]'):
        at = re.fullmatch(rf"/SK/ZZ/{path}/({FIRST}|\d{{8}})", row.get("data-iri") or "")
        begins, ends = ((row.get(f"data-ucinnost{k}") or "").replace("-", "") for k in ("od", "do"))
        if not at or at[1] != FIRST and not re.fullmatch(r"\d{8}", begins) or ends and not re.fullmatch(r"\d{8}", ends):
            die(f"Slov-Lex sent a table of versions of sk/{path} that cannot be read; try again later", EXIT_UPSTREAM, tool=TOOL)
        by = [m[1] for link in row.xpath("./td[3]//a/@href") if (m := re.search(r"ZZ/(\d{4}/[\w-]+(?:/\w+)?)", link))]
        out.append(Version(at[1], begins, ends, tuple(dict.fromkeys(by))))
    return sorted(out, key=lambda v: (v.begins, v.name != FIRST))


@dataclass(frozen=True)
class Wording:
    state: str
    printed: str
    plain: str
    units: tuple[Unit, ...] = ()
    page: Page | None = None
    version: Version | None = None
    unread: str = ""  # why the words of this day are not known here
    doubts: tuple[str, ...] = ()


@dataclass
class Act:
    """An act with its versions. Each page is fetched once."""

    path: str  # 2001/311
    dated: list[Version] = field(default_factory=list)
    pages: dict[str, Page] = field(default_factory=dict)

    def __post_init__(self) -> None:
        got = _get(f"{SITE}{self.path}/")
        if got is None:
            die(f"Slov-Lex has no act {self.id}. Its collection starts in 1945. Find an act with `fazan search --in sk WORDS`", EXIT_NOT_FOUND, tool=TOOL)
        listed = _versions(got[0], self.path)
        if not listed:
            die(f"Slov-Lex sent no versions of {self.id}; try again later", EXIT_UPSTREAM, tool=TOOL)
        self.dated = [v for v in listed if v.begins]

    @property
    def id(self) -> str:
        return f"sk/{self.path}"

    @property
    def starts(self) -> str:
        return self.dated[0].begins if self.dated else ""

    @property
    def over(self) -> str:
        """The first day it is no longer in force, "" when none is known."""
        return _next(self.dated[-1].ends) if self.dated and self.dated[-1].ends else ""

    @property
    def changed_by(self) -> set[str]:
        return {"/".join(by.split("/")[:2]) for v in self.dated for by in v.by}

    def page(self, name: str) -> Page:
        if name not in self.pages:
            url = f"{SITE}{self.path}/{name}.html"
            got = _get(url)
            page = Page(url, *got) if got else None
            if page is None or page.doc.xpath('string(//*[@id="iri"]/@data-iri)') != f"/SK/ZZ/{self.path}/{name}" or not page.doc.xpath('//div[@id="predpis"]') or not page.title:
                die(f"Slov-Lex did not send the version it lists at {url}; try again later. This does not say what the law is", EXIT_UPSTREAM, tool=TOOL)
            self.pages[name] = page
        return self.pages[name]

    def any_page(self) -> Page:
        return next(reversed(self.pages.values())) if self.pages else self.page(self.version(_law._today8())[0].name if self.version(_law._today8())[0] else FIRST)

    def version(self, day: str) -> tuple[Version | None, str]:
        """(the version of a day, why there is none that can be read). Of an act that is over, its last one."""
        begun = [v for v in self.dated if v.begins <= day]
        if not begun:
            return None, "the act has no version with a day" if not self.dated else "the act had not started"
        last = begun[-1]
        if last.ends and last.ends < day and last is not self.dated[-1]:
            return None, f"the version of {_law._iso_date(last.begins)} ends on {_law._iso_date(last.ends)}, and the next one starts after {_law._iso_date(day)}"
        if len(begun) > 1 and (begun[-2].begins == last.begins or begun[-2].ends >= last.begins):
            return None, f"Slov-Lex lists two versions for {_law._iso_date(day)}: those of {_law._iso_date(begun[-2].begins)} and {_law._iso_date(last.begins)}"
        return last, ""

    def wording(self, article: str, day: str) -> Wording:
        """A provision, or with "" the whole act, on a day."""
        version, why = self.version(day)
        state, mark = "in_force", ""
        if version is None and self.dated and day >= self.starts:
            # Two days that could not be read must never look like two days with the same words.
            return _none(article, "unknown", "CHECK: the words of this date could not be read, see the open point", f"[the words of {_law._iso_date(day)} could not be read]", unread=f"the words of {_law._iso_date(day)} could not be read: {why}")
        page = self.page(version.name if version else FIRST)
        if version is None:
            if page.published and day < page.published:
                return _none(article, "not_published", "NOT YET IN FORCE on this date: the act was not published yet")
            if self.dated:
                state, mark = "not_yet_in_force", f"NOT YET IN FORCE on this date: the act starts {self.starts}"
            else:
                state, mark = "unknown", "CHECK: Slov-Lex gives no day for the start of this act"
        elif self.over and day >= self.over:
            state, mark = "not_in_force", f"ACT NOT IN FORCE since {self.over}"
        units = units_of(page, article) if article else page.units
        if not units:
            if state in ("in_force", "unknown"):
                state, mark = "not_in_force", "NOT IN FORCE on this date: the act has no such provision in the version of this date"
            return _none(article, state, mark, page=page, version=version)
        return self._read(units, page, version, state, mark)

    def _read(self, units: list[Unit], page: Page, version: Version | None, state: str, mark: str) -> Wording:
        printed, plain, doubts = [], [], []
        for u in units:
            marks = [mark]
            if IMAGE in u.text:
                doubts.append(f"{u.label} has a part that is an image: read it on the official page")
            if "[ANNEX FILE" in u.text:
                doubts.append(f"{u.label} has a part that is a file of its own and is not read here: open it on the official page")
            if not u.lines:
                marks.append("CHECK: Slov-Lex prints no words here")
                doubts.append(f"{u.label}: Slov-Lex prints no words here")
            if state == "in_force" and version:
                marks.append(f"text of the act since {version.begins}")
            if version is None:
                marks.append("as first published")
            printed.append(_printed(u, marks))
            plain += [u.key, *u.lines]
        if version is None and not self.dated:
            doubts.append("Slov-Lex gives no day for the start of this act, and only the text as published")
        return Wording(state, "\n\n".join(printed), "\n".join([state, *plain]), tuple(units), page, version, "", tuple(dict.fromkeys(doubts)))

    def address(self, wording: Wording) -> str:
        """The page of a wording. It goes to one provision when one was asked for."""
        if not wording.page:
            return f"{SITE}{self.path}/"
        return wording.page.url + (f"#{wording.units[0].anchor}" if len(wording.units) == 1 and wording.units[0].anchor else "")


def _printed(unit: Unit, marks: Iterable[str] = ()) -> str:
    return "\n".join([heading(f"{unit.id} — {unit.label}{f': {unit.title}' if unit.title else ''}", filter(None, marks)), *(unit.lines or ["[no words on this date]"])])


def _none(article: str, state: str, mark: str, said: str = "[no words on this date]", **more: Any) -> Wording:
    return Wording(state, heading(f"{key_of(article) if article else 'act'} — {_label(article) if article else 'Celý predpis'}", [mark]) + "\n" + said, f"{state}\n{said}", **more)


# ---------------- provisions by the name people give them ----------------

_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
_INSIDE = r"(?:\s*(?:,|\(|\b(?:ods|odsek|písm|pism|bod|veta)\b).*)?"


def _arabic(number: str) -> str:
    if not re.fullmatch(r"[IVXLC]+", number, re.I):
        return number.lower()
    values = [_ROMAN[c] for c in number.upper()]
    return str(sum(-v if values[n + 1 : n + 2] and values[n + 1] > v else v for n, v in enumerate(values)))


def key_of(article: str) -> str:
    """"§ 152 ods. 4" -> paragraf-152, "čl. 141a" -> clanok-141a, "príloha č. 1a" -> priloha-1a. "" when it is no name of a provision."""
    said = " ".join(article.replace("_", " ").split())
    if m := re.fullmatch(rf"(?:§+\s*|par(?:agraf)?\b[\s.-]*)?(\d+)\s?([a-z]{{0,3}}){_INSIDE}", said, re.I):
        return f"paragraf-{(m[1] + m[2]).lower()}"
    if m := re.fullmatch(rf"(?:čl(?:ánok|\.)?|cl(?:anok|\.)?)[\s.-]*(\d+\s?[a-z]{{0,3}}|[IVXLC]+){_INSIDE}", said, re.I):
        return f"clanok-{_arabic(m[1].replace(' ', ''))}"
    if m := re.fullmatch(r"pr[íi]loh[ay][\s-]*(?:č\.?\s*)?(\w*)(?:\s.*)?", said, re.I):
        return f"priloha-{m[1].lower()}".rstrip("-")
    return "text" if said.lower() in ("text", "text bez čísla", "preambula") else ""


def units_of(page: Page, article: str) -> list[Unit]:
    key = key_of(article)
    if found := [u for u in page.units if u.key == key]:
        return found
    if key == "priloha":  # "príloha" without a number: all of them
        return [u for u in page.units if u.key.startswith("priloha")]
    # The Constitution and the acts that change others have articles (Čl.) and no sections: "12" is one of them.
    if article.strip()[:1].isdigit() and not any(u.key.startswith("paragraf-") for u in page.units):
        return [u for u in page.units if u.key == key.replace("paragraf-", "clanok-")]
    return []


def _label(article: str) -> str:
    kind, _, number = key_of(article).partition("-")
    return _flat({"paragraf": f"§ {number}", "clanok": f"Čl. {number}", "priloha": f"Príloha č. {number}" if number else "Príloha"}.get(kind, article))


def names(said: str, key: str) -> bool:
    """Whether a passage names a section or an article, alone, in a list or in a range: "§ 5 ods. 2 až 5 a § 241 až 250"."""
    kind, _, number = key.partition("-")
    if kind not in ("paragraf", "clanok") or not number:
        return kind == "priloha" and bool(re.search(r"príloh", said, re.I))
    said = re.sub(r"\b(?:ods|písm|bod\w*|odsek\w*|viet\w*|vet\w*)\.?\s*(?:\d+|[a-z]\))(?:(?:,|\s+a|\s+až|\s+alebo)\s+(?:\d+\b(?![a-z]|/)|[a-z]\)))*", " ", said)
    sign = r"§+" if kind == "paragraf" else r"\bčl(?:ánk\w+|\.)"
    for held in re.findall(rf"{sign}\s*(\d+[a-z]*(?:\s*(?:,|až|a|alebo|-|–)\s*(?:{sign}\s*)?\d+[a-z]*(?![\w/]))*)", said, re.I):
        if number in re.findall(r"\d+[a-z]*", held):
            return True
        digits = int(re.match(r"\d*", number)[0] or 0)
        if any(int(a) <= digits < int(b) + number.isdigit() for a, b in re.findall(rf"(\d+)[a-z]*\s*(?:až|-|–)\s*(?:{sign}\s*)?(\d+)", held)):
            return True
    return False


# ---------------- what the table of versions does not tell ----------------


@dataclass(frozen=True)
class Beside:
    """Acts whose title names this one and that its table of versions does not list."""

    asked: bool  # False: the search did not answer
    changes: tuple[tuple[str, str], ...] = ()  # (first day, what it is): new acts that change this one
    rulings: tuple[tuple[str, str, str], ...] = ()  # (day it was published, title, what it is), of the Constitutional Court


def beside(act: Act) -> Beside:
    year, number = act.path.split("/")
    cited = f"{number}/{year}"
    got = _asked({"nazov": f'"{cited}"', "rows": 300, "start": 0})
    if got is None or got[1] > 300:
        return Beside(False)
    since = _back(_law._today8(), NEW)
    changes, rulings = [], []
    for d in got[0]:
        title = d["nazov"]
        if d["path"] in act.changed_by or d["path"] == act.path or not re.search(rf"(?<!\d){cited}(?!\d)", title):
            continue
        published, begins = ((d.get(k) or "")[:10].replace("-", "") for k in ("vyhlaseny", "ucinnyOd"))
        told = f"{title} ({_flat(d.get('cislo') or d['path'])}), {SITE}{d['path']}/"
        if d.get("typPredp_value") in _RULINGS:
            rulings.append((published, title, told))
        elif published >= since and (named := re.search(r"\b(?:men[ií]a?|dopĺňa(?:jú)?|zmene|doplnení|zrušuj[eú])\b.*", title)) and (first := re.search(r"\d+/\d{4}", named[0])) and first[0] == cited:
            changes.append((begins, told))  # one published long ago and not listed never came into force
    return Beside(True, tuple(sorted(changes)), tuple(sorted(rulings)))


def _open_rulings(found: Beside, act: Act, key: str, first: str, last: str) -> list[str]:
    """Rulings of the years before the last day that can touch a provision: they name it, or name none of this act."""
    year, number = act.path.split("/")
    out = []
    for published, title, told in found.rulings:
        if not str(int(first) - applicable.RECENT) < published <= last:
            continue
        # "§ 48 ods. 6 zákona č. 311/2001 Z. z." names it; "čl. II bodu 1 zákona č. 416/2025 Z. z., ktorým sa mení zákon č. 300/2005" does not say which.
        before = re.split(rf"(?<!\d){number}/{year}(?!\d)", title)[0]
        ours = re.split(r"\d+/\d{4}", before)[-1]
        if not key or names(ours, key) or not re.search(r"§|\bčl\.", ours):
            out.append(told)
    return out


# ---------------- rules ----------------


@dataclass(frozen=True)
class Law:
    id: str
    title: str
    rules: tuple[Unit, ...]


def _changing(by: str) -> Page | None:
    """The page of a changing act, as the table of versions links it."""
    got = _get(f"{SITE}{by if by.count('/') == 2 else f'{by}/{FIRST}'}.html")
    page = Page(f"{SITE}{by}.html", *got) if got else None
    return page if page and page.doc.xpath('//div[@id="predpis"]') and page.title else None


def _touches(page: Page, act: Act, key: str) -> bool:
    """Whether a changing act names the provision in the part about this act."""
    year, number = act.path.split("/")
    for u in page.units:
        if re.search(rf"(?<!\d){number}/{year}(?!\d)", u.text[:4000]) and names(u.text, key):
            return True
    return False


def _rules_in(page: Page, act: Act) -> list[Unit]:
    """The provisions of another act on its start, and its transitional ones that name this act."""
    year, number = act.path.split("/")
    return [u for u in page.units if len(u.text) < 6000 and u.starts or u.transitional and re.search(rf"(?<!\d){number}/{year}(?!\d)", u.text)]


def _own_rules(page: Page, key: str, days: set[str], young: bool, recent: str) -> tuple[list[Unit], list[str]]:
    """(the transitional provisions of the act itself for the changes of these days, "k úpravám účinným od 1. novembra 2022", or that
    name the provision, the labels of those that name it and speak of a change long before the case)."""
    out, old = [], []
    for u in page.units:
        if u.key == key or not (u.transitional or u.starts):
            continue
        titled = _law.dates_in(u.title)
        dated = set(titled or _law.dates_in(u.text))
        if young and not titled or dated & days:
            out.append(u)
        elif u.transitional and names(u.text, key):
            if titled and max(titled) <= recent:
                old.append(u.label)
            else:
                out.append(u)
    return out, old


# ---------------- commands ----------------


def _plain(text: str) -> str:
    """Without accents and capitals, so that "zakonnik prace" finds the Zákonník práce."""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def _stem(word: str) -> str:
    """"ochrana spotrebiteľa" is "o ochrane spotrebiteľa" in the title of the act."""
    return word[: len(word) - (2 if len(word) > 6 else 1 if len(word) > 4 else 0)]


def find_laws(query: str) -> list[dict[str, str]]:
    """Laws by the words of their title, or by their number: main laws first. Of a long list the search gives the best hundred."""
    said = re.findall(r"[\w/]+", _plain(query))
    if not said:
        return []
    got = _asked({"text": " ".join(re.findall(r"[\w/]+", query)), "rows": 100, "start": 0})
    if got is None:
        die("the search of Slov-Lex did not answer; try again later. This does not say that there is no such law", EXIT_UPSTREAM, tool=TOOL)
    found, today = [], _law._today8()
    for d in got[0]:
        title, cited = _plain(d["nazov"]), _flat(d.get("cislo") or "")
        number = next((w for w in said if re.fullmatch(r"\d+/\d{4}", w)), "")
        if not (number and cited.startswith(number + " ") or all(re.search(rf"(?<!\w){re.escape(_stem(w))}", title) for w in said)):
            continue
        changes = bool(re.search(r"\bktor(?:ým|ou) sa (?:men|dopĺň|zruš)", d["nazov"]))
        kind = d.get("typPredp_value") or ""
        exact = all(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", title) for w in said)
        ends, stands = ((d.get(k) or "")[:10].replace("-", "") for k in ("ucinnyDo", "zodpovedajucaUcinnost"))
        over, ahead = bool(ends) and ends < today, stands > today  # the search gives the version of today, or the nearest one to it
        rank = (not (number and cited.startswith(number + " ")), changes, kind not in ("Zákon", "Ústavný zákon", "Ústava"), over or ahead, not exact, len(title), -int(d["path"][:4]))
        found.append((rank, {"id": f"sk/{d['path']}", "title": f"{d['nazov']} ({cited})", "citation_url": f"{SITE}{d['path']}/", **({"vigencia_agotada": "S", "ended": _next(ends)} if over else {"starts": stands} if ahead else {})}))
    if got[1] > len(got[0]):
        info(f"Slov-Lex has {got[1]} acts with some of these words in their text; only the titles of the first {len(got[0])} were looked through: add words of the title, or give the number, when the law is missing", tool=TOOL)
    return [r for _, r in sorted(found, key=lambda f: f[0])]


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"none of the acts that Slov-Lex gives for {a.query!r} has these words in its title. Try the Slovak words of the title, or the number", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def _request(a: argparse.Namespace) -> tuple[Act, str]:
    found = recognise(a.id)
    if found is None or found.source != "sk":
        die(f"{a.id!r} is not a Slovak act: write sk/, the year and the number, such as sk/2001/311, \"311/2001 Z. z.\", or its address on slov-lex.sk. Find it with `fazan search --in sk WORDS`", EXIT_USAGE, tool=TOOL)
    named = re.search(r"(paragraf|clanok|priloha)-(\w+)", found.provision)
    article = a.article or (f"{ {'paragraf': '§', 'clanok': 'čl.', 'priloha': 'príloha'}[named[1]]} {named[2]}" if named and named[1] != "priloha" else "")
    if article and not key_of(article):
        die(f"{article!r} is not a provision: write 152, \"§ 13a\", \"čl. 12\" or \"príloha 1\"", EXIT_USAGE, tool=TOOL)
    return Act(found.id.removeprefix("sk/")), article


def _missing(act: Act, article: str, read_ones: Iterable[Wording]) -> None:
    """Ends the run when no version read has the provision."""
    read_ones = [w for w in read_ones if w.page]
    if read_ones and not any(w.units for w in read_ones):
        read = ", ".join(sorted({_law._iso_date(w.version.begins) if w.version else "its publication" for w in read_ones}))
        die(f"{act.id} has no provision {article!r} in the versions of {read}; another version may have it. Look at {act.address(read_ones[-1])}", EXIT_NOT_FOUND, tool=TOOL)


def cmd_text(a: argparse.Namespace) -> None:
    act, article = _request(a)
    dated = re.search(r"/(\d{8})(?=(?:\.html)?(?:[#?]|$))", a.id)  # the day in an address counts
    day = _law._check_date8(a.as_of or (dated[1] if dated else None), "--as-of") or _law._today8()
    found = act.wording(article, day)
    if found.unread:
        die(f"{act.id}: {found.unread}. This does not say that the act was not in force", EXIT_UPSTREAM, tool=TOOL)
    if found.state == "not_published":
        die(f"{act.id} was not published yet on {_law._iso_date(day)}: that was on {_law._iso_date(act.page(FIRST).published)}", EXIT_NOT_FOUND, tool=TOOL)
    if article and not found.units:
        today = _law._today8()
        _missing(act, article, [found, *([act.wording(article, today)] if day != today else [])])
    near = beside(act) if found.state == "in_force" else Beside(True)
    missing = [told for begins, told in near.changes if begins <= day]
    rulings = _open_rulings(near, act, key_of(article) if article else "", day, day)
    gaps = list(found.doubts)
    if not article and len(gaps) > 3:
        gaps = [f"{len(gaps)} provisions have an image, a file of its own or no words: look for [IMAGE and [ANNEX FILE"]
    if not near.asked:
        info(f"WARNING: {act.id}: the search of Slov-Lex did not answer, so nobody looked for new changes and rulings of the Constitutional Court. Try again later", tool=TOOL)
    if rulings:
        info(f"WARNING: {act.id}: the Constitutional Court decided on a request that can touch this text, and the table of versions does not list it: {'; '.join(rulings)}. A comparison (`fazan compare`) lets the answer tell this", tool=TOOL)
    for told in (*(f"NOT IN THIS TEXT: {m}" for m in missing), *gaps, *([] if found.state == "in_force" else [found.state.replace("_", " ").upper()])):
        info(f"WARNING: {act.id}: {told}", tool=TOOL)
    page = found.page
    label = found.units[0].label if article and len(found.units) == 1 else _label(article) if article else ""
    version = f"version of the act from {_law._iso_date(found.version.begins)}" if found.version else "the act as published"
    head = [f"# {page.title} ({page.citation}){f', {label}' if label else ''}", "", f"- **Act:** `{act.id}`", f"- **Citation URL:** {act.address(found)}", f"- **Text of:** {_law._iso_date(day)}, {version}", f"- **Source:** {_law.CREDITS['sk']}"]
    head += [f"- **WARNING, not in this text:** {m}" for m in missing] + [f"- **WARNING, a ruling that can touch this text:** {r}" for r in rulings] + [f"- **WARNING:** {g}" for g in gaps]
    write_artifact(
        a.out,
        safe_filename(f"{act.id}{f'_{label}' if label else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", found.printed]) + "\n",
        kind="law",
        source_url=page.url,
        retrieved_at=page.retrieved,
        source_bytes=page.body,
        citation_url=act.address(found),
        version_or_as_of=day,
        extra={
            "id": act.id, "jurisdiction": "sk", "official": True, "article": label or None, "act_status": found.state, "gaps": gaps,
            "unmerged_changes": missing or (None if rulings or not near.asked or not act.dated else []),
        },
    )


def _change_days(act: Act, article: str, days: list[str]) -> tuple[list[Version], list[list[Version]]]:
    """(the versions that brought other words between these days, stretches in which a change lies that was not looked for further).

    Of several changes in one stretch the search finds one for sure: the words of both ends are compared, then those in the middle."""
    left = MAX_STEPS
    found: list[Version] = []
    wide: list[list[Version]] = []

    def look(before: str, after: str) -> None:
        nonlocal left
        between = [v for v in act.dated if before < v.begins <= after]
        if not between or act.wording(article, before).plain == act.wording(article, after).plain:
            return
        if len(between) == 1:
            found.append(between[0])
            return
        middle = between[(len(between) - 1) // 2]
        if middle.name not in act.pages:
            if not left:
                wide.append(between)
                return
            left -= 1
        look(before, middle.begins)
        look(middle.begins, after)

    for before, after in reversed([*zip(days, days[1:])]):  # the years before the case come last
        look(before, after)
    return found, wide


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    act, article = _request(a)
    if not article:
        die(f"which provision? For example `fazan compare {act.id} 1` or `fazan compare {act.id} \"príloha 1\"`", EXIT_USAGE, tool=TOOL)
    found = {day: act.wording(article, day) for day in sorted(set(days.values()))}
    _missing(act, article, found.values())
    first, last = min(found), max(found)
    recent = str(int(first) - applicable.RECENT)
    units = [u for w in found.values() for u in w.units]
    label = units[-1].label if units and len({u.label for u in units}) == 1 else _label(article)
    key = units[-1].key if units else key_of(article)

    gaps: dict[str, bool] = {}
    notes: list[str] = []
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
        if w.unread:
            gaps[w.unread] = True
        gaps |= {f"on {_law._iso_date(day)}: {doubt}": "is not read here" in doubt or "is an image" in doubt for doubt in w.doubts}
        if len({u.id for u in w.units}) > 1:
            gaps[f"on {_law._iso_date(day)} the act has {len(w.units)} provisions of this name: say which one is yours"] = False
    named = {day: [n for n, d in days.items() if d == day] for day in found}
    body = [line for said, same in by_words.items() for line in (*(f"{SECTION}{day} ({name})" for day in same for name in named[day]), "", said, "")]

    near = beside(act)
    if not near.asked:
        gaps["the search of Slov-Lex did not answer, so nobody looked for new changes and rulings of the Constitutional Court: try again later"] = True
    # These name this act, and their titles do not say which of its provisions they change: True, which makes the comparison incomplete.
    gaps |= {f"the text does not hold this change yet: {told}. Read it": True for begins, told in near.changes if begins <= last}
    notes += [f"published, but not in force and not in the table of versions yet: {told}" for begins, told in near.changes if begins > last]
    gaps |= {f"the Constitutional Court decided on a request that can touch this provision, and the table of versions does not list it. See what it said: {told}": False for told in _open_rulings(near, act, key, first, last)}

    # The words of three years before the first date tell whether a young change can still have a rule for older cases.
    read_ones = {day: w for day, w in found.items() if not w.unread}
    marks = [day for day in read_ones if day >= act.starts] if act.dated else []
    if marks and act.starts < marks[0]:
        earlier = max(act.starts, _day_back(recent))
        if act.version(earlier)[0]:
            marks = [earlier, *marks]
    changed, wide = _change_days(act, article, marks)
    for stretch in wide:
        gaps[f"the words changed between {_law._iso_date(stretch[0].begins)} and {_law._iso_date(stretch[-1].begins)}, and the day was not looked for: too many versions. See {SITE}{act.path}/"] = False
    over = act.over and act.over <= last
    if later := [v for v in act.dated if v.begins > days["today"]]:
        notes.append(f"the act changes again from {_law._iso_date(later[0].begins)}: whether this provision does is not looked at here")
    if act.over and act.over > last:
        notes.append(f"the act ends on {_law._iso_date(act.over)}")

    rules: list[Law] = []
    newest = found[last].page or act.any_page()
    title = f"{newest.title} ({newest.citation})"
    young = not act.starts or act.starts > recent
    starts = {v.begins for v in changed} | {v.begins for stretch in wide for v in stretch}
    own: dict[str, Unit] = {}
    older: dict[str, None] = {}
    for page in {id(p): p for w in reversed(read_ones.values()) if (p := w.page)}.values():
        held, old = _own_rules(page, key, starts, young, recent)
        for u in held:
            own.setdefault(u.key if u.key != "text" else u.id, u)
        older |= dict.fromkeys(old)
    rules.append(Law(act.id, title, tuple(own.values())))
    if older:
        notes.append(f"transitional provisions for changes of long before these dates name it too, and are not printed here: {', '.join(older)}")

    by = list({"/".join(b.split("/")[:2]): b for v in sorted(changed, key=lambda v: v.begins) for b in v.by}.values())[::-1]  # of an act that came in on two days the later page
    if left := by[MAX_RULES:]:
        gaps[f"these acts, which changed the act on the days this provision changed, were not read: {', '.join(SITE + '/'.join(b.split('/')[:2]) + '/' for b in left)}"] = False
    read_acts: list[tuple[str, Page]] = []
    for b in by[:MAX_RULES]:
        if page := _changing(b):
            read_acts.append((b, page))
        else:
            gaps[f"the changing act {SITE}{b}.html could not be read: look for its provision on the start"] = any(b in v.by and v.begins > first for v in changed)
    # The table names the acts of a day, not which of them changed what: those that name the provision come first.
    touching = [(b, p) for b, p in read_acts if _touches(p, act, key)] or read_acts
    for b, page in touching:
        rules.append(Law(f"sk/{'/'.join(b.split('/')[:2])}", f"{page.title} ({page.citation})", tuple(_rules_in(page, act))))
    for v in changed:
        notes.append(f"the words changed on {_law._iso_date(v.begins)}" + (f", when these acts changed the act: {', '.join('sk/' + '/'.join(b.split('/')[:2]) for b in v.by)}" if v.by else ": the table names no other act, so a part of the act itself started then"))
    if over:
        enders = newest.repealed_by
        for path in enders[:2]:
            if page := _changing(path):
                held = [u for u in page.units if u.starts or u.transitional]
                rules.append(Law(f"sk/{path}", f"{page.title} ({page.citation})", tuple(held[:MAX_PRINTED])))
                if len(held) > MAX_PRINTED:
                    gaps[f"{page.citation}, which repealed the act, has {len(held)} transitional provisions, and {MAX_PRINTED} are printed here: read the others on {page.url}"] = False
            else:
                gaps[f"{SITE}{path}/, which repealed the act, could not be read: look for its transitional provisions"] = True
        if not enders:
            gaps["Slov-Lex does not name the act that repealed this one: look for its transitional provisions"] = False

    said = "\n".join(line for law in rules for u in law.rules for line in (u.title, *u.lines))
    # A rule that names a day after the first event can still send the case to the older words, however equal they are.
    later_rule = bool(changed) and any(first < d <= last for d in applicable.rule_dates(said))
    return applicable.Comparison(
        act=act.id,
        article=label,
        title=f"{title}, {label}",
        body=[*body, RULES, "", *(line for law in rules if law.rules for line in (f"## {law.id}: {law.title}", "", *(_printed(u) + "\n" for u in law.rules)))],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({w.plain for w in read_ones.values()}) > 1 or later_rule,
        changing_acts=[{"id": law.id, "rules": len(law.rules)} for law in rules if law.rules],
        gaps=gaps,
        source_url=newest.url,
        citation_url=act.address(found[last]),
        notes=notes,
        recent=[law.id for law in rules if law.rules],
    )


def _day_back(day: str) -> str:
    """A day three years back can be 29 February of a year that has none."""
    try:
        date.fromisoformat(_law._iso_date(day))
        return day
    except ValueError:
        return day[:6] + "28"


def add_parser(top: Any) -> None:
    sub = top.add_parser("sk", help="Slovak law from Slov-Lex: acts, decrees and government orders, each version since the act was published").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by the words of its title, or by its number (accents may be left out)")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day")
    p.add_argument("id", help='sk/2001/311 (year, then number), "311/2001 Z. z.", or an address on slov-lex.sk')
    p.add_argument("--article", help='"§ 13", 13a, "čl. 12", "príloha 1"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the transitional provisions", comparison)
    p.add_argument("id")
    p.add_argument("--article")
