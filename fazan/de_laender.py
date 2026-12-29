"""Laws of German states: `fazan law de-nw search|text|applicable`, and de-sn, de-by.

Nordrhein-Westfalen and Sachsen keep each wording of an act as a page of its own with its first and last day; both are read here. The
footnotes of a section name the acts that changed it, in Nordrhein-Westfalen with the day of the start, so that a missing version is
noticed. Bayern has only today's text: `fazan/de_by.py`. The states on the portal of juris reserve automated reading and are not read.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import cached_property
import json
import re
from typing import Any, Iterable
from urllib.parse import urljoin

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.ch_cantons import covers
from fazan.passages import RULES, SECTION, heading, note
from fazan.quotes import cut
from fazan.regions import GERMANY, Region
from fazan.starts import apart

TOOL = "law"
STATES = {r.code: r for r in GERMANY if r.module == "de_laender"}
NW, SN = "https://recht.nrw.de", "https://www.revosax.sachsen.de"
SITES = {"de-nw": NW, "de-sn": SN}
NOTHING, UNREAD = "[no words on this date]", "[not known]"
MAX_RULES, MAX_NAMED, MAX_ACTS = 12, 6, 3
LIMITS = "federal law, by-laws of municipalities, and rulings can decide the case too, and were not looked for"
_MONTH = "Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember"
_DAY = rf"(?:(\d{{1,2}})\. ?(\d{{1,2}})\. ?(\d{{4}})|(\d{{1,2}})\. ?({_MONTH}) (\d{{4}}))"
_DATE = re.compile(_DAY)
_MADE = re.compile(rf"(?:\bvom|\bv\.) ?{_DAY}")
_STARTS = re.compile(rf"\b(?:in Kraft (?:ge)?treten|Inkrafttreten|in Kraft) (?:am|ab|seit|mit Wirkung vom) {_DAY}", re.I)
_NUMBER = re.compile(r"\s*(?P<kind>§+|Art(?:ikel|\.)?)\s*(?P<number>\d+(?:\s?[a-z](?![\w.]))?(?:\s*(?:bis|und|[-–])\s*(?:§\s*)?\d+(?:\s?[a-z](?![\w.]))?)?)(?![\w.])\s*(?P<title>.*)", re.S)
_GONE = re.compile(r"\W*(?:aufgehoben|weggefallen|entfallen|gestrichen|gegenstandslos|nicht (?:mehr )?belegt)\W*", re.I)
_FINAL = re.compile(r"[üu]bergang|[üu]berleitung|in-?\s?kraft|außer-?kraft|schlussvorschrift|schlussbestimmung|anwendungsvorschrift|altfälle", re.I)
_OTHER_ACTS = re.compile(r"(?:[Ää]nderung|Aufhebung|Anpassung|Neufassung)\b", re.I)
_CHAPTER = re.compile(r"(?:(?:\w+(?:er|tes|es)|\d+\.?|[IVX]+\.?|[A-Z]\.)\s*)?(?:Teil|Kapitel|Abschnitt|Unterabschnitt|Titel|Buch)\b", re.I)
_SUPER = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def _flat(text: str) -> str:
    return " ".join(text.replace("\u00ad", "").split())


def _bare(text: str) -> str:
    """Words without spaces: the older texts of Nordrhein-Westfalen are Word files with other spaces than the pages."""
    return re.sub(r"\s+", "", text)


def day8(found: tuple[str, ...]) -> str:
    d, m, y, d2, name, y2 = found
    return f"{y}{int(m):02d}{int(d):02d}" if y else f"{y2}{_law.MONTHS[name.lower()]:02d}{int(d2):02d}"


def _first_day(text: str) -> str:
    found = _DATE.search(text)
    return day8(found.groups()) if found else ""


def _before(day: str) -> str:
    return (date.fromisoformat(_law._iso_date(day)) - timedelta(days=1)).strftime("%Y%m%d")


@dataclass(frozen=True)
class Change:
    """An act that changed a section, as a footnote names it."""

    made: str
    starts: str  # "" where the source does not give it: always in Sachsen
    page: str = ""

    def __str__(self) -> str:
        return f"act of {_law._iso_date(self.made)}" + (f", in force from {_law._iso_date(self.starts)}" if self.starts else "") + (f" ({self.page})" if self.page else "")


def changes_in(notes: Iterable[tuple[str, str]]) -> tuple[Change, ...]:
    """The acts named in footnotes, each with the day of its start when one stands before the next act."""
    out: list[Change] = []
    for words, page in notes:
        acts = list(_MADE.finditer(words))
        for n, act in enumerate(acts):
            rest = words[act.end() : acts[n + 1].start() if n + 1 < len(acts) else len(words)]
            start = _STARTS.search(rest)
            out.append(Change(day8(act.groups()), day8(start.groups()) if start else "", page))
    named = {(c.made, c.starts) for c in out if c.page}
    return tuple(dict.fromkeys(c for c in out if c.page or (c.made, c.starts) not in named))


@dataclass
class Unit:
    kind: str  # "§", "Artikel", or "" for what has no number: a preamble, an annex
    key: str  # "42a", "73–75", "part-1"
    label: str
    title: str = ""
    lines: list[str] = field(default_factory=list)
    notes: list[tuple[str, str]] = field(default_factory=list)  # (words, address of the act they name)
    above: tuple[str, ...] = ()

    @property
    def pid(self) -> str:
        return {"§": "p_", "Artikel": "art_"}.get(self.kind, "") + self.key

    @property
    def gone(self) -> bool:
        said = _flat(" ".join((self.title, *self.lines)))
        return bool(self.kind) and (not said or bool(_GONE.fullmatch(said)))

    @cached_property
    def changes(self) -> tuple[Change, ...]:
        return changes_in(self.notes)


def _key(number: str) -> str:
    return re.sub(r"\s*(?:bis|und|[-–])\s*(?:§\s*)?", "–", _flat(number)).replace(" ", "").lower()


def _numbered(words: str) -> Unit | None:
    found = _NUMBER.fullmatch(words)
    if not found:
        return None
    kind = "§" if found["kind"].startswith("§") else "Artikel"
    return Unit(kind, _key(found["number"]), f"{found['kind'].replace('Art.', 'Artikel')} {_flat(found['number'])}", _flat(found["title"]))


@dataclass(frozen=True)
class Text:
    units: tuple[Unit, ...]
    url: str  # where the words were read
    retrieved: str
    body: bytes


@dataclass(frozen=True)
class Version:
    begins: str
    ends: str  # "" when none is given
    link: str  # "" when the site cannot show it


# ---------------- what the two sites have in common ----------------


class Law:
    """An act with its versions. A state says how to find them and how to read one."""

    region: Region
    title: str
    versions: list[Version]
    over = ""  # the source's own words that the act is repealed
    made = ""  # the day of the act
    republished = False  # the number holds the act only from a new publication on: its older words have another number
    parts: tuple[str, ...] = ()  # the days on which different parts of the act started

    def __init__(self, region: Region, number: str) -> None:
        self.region, self.number, self.id = region, number, f"{region.code}/{number}"
        self.site = SITES[region.code]
        self.texts: dict[str, Text | str] = {}

    def fetch(self, url: str, **how: Any) -> tuple[int, bytes, str]:
        status, body, headers, _ = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL, **how)
        self.came = headers[RETRIEVED_AT]
        return status, body, url

    def page(self, url: str) -> Any:
        status, body, _ = self.fetch(url)
        doc = _law._html_doc(body, {}) if status == 200 and body.strip() else None
        if doc is None:
            die(f"{url} gave no text (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        self.body = body
        return doc

    def read(self, version: Version) -> Text | str:
        """The text of a version, or why it cannot be read here."""
        raise NotImplementedError

    def text(self, version: Version) -> Text | str:
        if version.begins not in self.texts:
            self.texts[version.begins] = self.read(version)
        return self.texts[version.begins]

    def original(self) -> bool:
        """Whether the first version is the act as it was first made."""
        raise NotImplementedError

    @property
    def now(self) -> Version | None:
        """The version of today, or the last one of a repealed act."""
        past = [v for v in self.versions if v.begins <= _law._today8()]
        return past[-1] if past else None

    def on(self, day: str) -> tuple[Version | None, str, str]:
        """(the version of a day, the state of the act without one, why there is none). State unknown: the source does not tell."""
        about = f"{self.id}, {_law._iso_date(day)}"
        fit = [v for v in self.versions if v.begins <= day and (not v.ends or day <= v.ends)]
        if len(fit) > 1:
            return None, "unknown", f"{about}: the source has two texts for this day: {', '.join(v.link or _law._iso_date(v.begins) for v in fit)}"
        if fit:
            started = [d for d in self.parts if d <= day]
            if self.parts and len(started) < len(self.parts):
                return None, "unknown", f"{about}: the act started in parts, on {' and '.join(map(_law._iso_date, self.parts))}, and the source does not mark which sections were in force on that day. Read its last sections and its history at {self.link}"
            return fit[0], "in_force", ""
        first, last = self.versions[0], self.versions[-1]
        if day < first.begins:
            if self.republished:
                return None, "unknown", f"{about}: this number has the act only as it was published anew, from {_law._iso_date(first.begins)}. Its older words can stand under another number: `fazan search --in {self.region.code} WORDS`"
            if self.made and day < self.made:
                return None, "not_published", f"the act was made on {_law._iso_date(self.made)}"
            if self.made and self.original():
                return None, "not_yet_in_force", f"the act starts on {_law._iso_date(first.begins)}"
            return None, "unknown", f"{about}: the first text of the source is of {_law._iso_date(first.begins)}, and the act is older. Look for an older text in the gazette"
        if last.ends and day > last.ends and self.over:
            return None, "not_in_force", self.over
        if last.ends and day > last.ends:
            return None, "unknown", f"{about}: the last text of the source ended on {_law._iso_date(last.ends)}, and the source does not say what came after it. Look at {self.link}"
        return None, "unknown", f"{about}: no text of the source holds this day. See the list at {self.link}"

    def _doubt(self, version: Version, u: Unit, day: str) -> str:
        """Why the words of this version are not those of the day, "" when nothing says so."""
        if late := [c for c in u.changes if c.starts > day]:
            return f"the text for {_law._iso_date(day)} holds a change that started later: {_named(late)}. The words of that day are not here"
        newest = self.now
        if newest is None or newest == version or not isinstance(text := self.text(newest), Text):
            return ""
        known = {c.made for c in u.changes}
        later = [c for other in text.units if other.kind == u.kind and covers(other.key, u.key.partition("–")[0]) for c in other.changes]
        lacking = [c for c in later if version.begins < c.starts <= day and c.made not in known]
        return f"the text for {_law._iso_date(day)} lacks a change that a later text dates before that day: {_named(lacking)}. Read that act" if lacking else ""

    def judged(self, version: Version, u: Unit, day: str) -> tuple[str, str, str, tuple[str, ...]]:
        """(state, printed, why the words are not known, open points) of one section of a version."""
        name = f"{u.pid} — {u.label}{f': {u.title}' if u.title else ''}"
        if why := self._doubt(version, u, day):
            return "unknown", heading(name, ["CHECK: the source does not prove the words of this date"]) + f"\n{UNREAD}", f"{self.id}, {u.label}: {why}", ()
        text = self.text(version)
        later, since = apart((x for x in text.units if x is not u), u.key.partition("–")[0], day) if u.kind and isinstance(text, Text) else ("", "")
        if later:
            return "unknown", heading(name, ["CHECK: the source does not prove the words of this date"]) + f"\n{UNREAD}", f"{self.id}, {u.label}: the act started in steps, and this section, or a part of it, may not have started on {_law._iso_date(day)}: {cut(later, 300)}", ()
        back = [c for c in u.changes if c.made > day]
        told = [f"{u.label}: this text of {_law._iso_date(day)} holds a change that was made only after that day: {_named(back)}. It was given effect from before, or the editors put it in early. On that day itself other words stood in the law"] if back else []
        notes = [f"{note(self.site.partition('://')[2].removeprefix('www.'))}{words}" for words, _ in dict.fromkeys(u.notes)]
        mark = "NOT IN FORCE on this date: repealed" if u.gone else f"text of the act since {max(version.begins, since)}"
        lines = [NOTHING] if u.gone else u.lines or ["[only a heading]"]
        return "not_in_force" if u.gone else "in_force", "\n".join([heading(name, [mark]), *lines, *(["", *notes] if notes else [])]), "", tuple(told)

    def changing(self, change: Change) -> list[Unit] | None:
        """The last sections of an act that changed this one, None when they cannot be read here."""
        return None


def _named(changes: Iterable[Change]) -> str:
    listed = list(dict.fromkeys(changes))
    return "; ".join(map(str, listed[:MAX_NAMED])) + (f"; and {len(listed) - MAX_NAMED} more" if len(listed) > MAX_NAMED else "")


class Words:
    """The lines of a page, without the numbers of sentences and footnotes. What a footnote says goes to `notes`."""

    def __init__(self, base: str, feet: dict[str, Any]) -> None:
        self.base, self.feet = base, feet
        self.notes: list[tuple[str, str]] = []

    def _raw(self, node: Any) -> str:
        out = [node.text or ""]
        for e in node:
            if isinstance(e.tag, str):
                target = (e.get("href") or "") if e.tag == "a" else ""
                if target.startswith("#") and target[1:] in self.feet:
                    self.notes += [n for n in self.foot(self.feet[target[1:]]) if n not in self.notes]
                elif e.tag == "img":
                    out.append(" [IMAGE: see the page] ")
                elif e.tag == "sup" and "satz" in (e.get("class") or ""):
                    pass
                else:
                    words = self._raw(e)
                    out.append(words.translate(_SUPER) if e.tag == "sup" and words.strip().isdigit() else f" {words} " if e.tag in ("br", "p", "div", "li", "dt", "dd", "tr", "td") else words)
            out.append(e.tail or "")
        return "".join(out)

    def said(self, node: Any) -> str:
        words = _flat(self._raw(node))
        return _flat(re.sub(r"\(\s*Fn[\s\d,]*\)", "", words))

    def foot(self, node: Any) -> list[tuple[str, str]]:
        """One note for each act that it names, so that each act keeps its address."""
        words = _flat(node.text_content())
        links = [(_flat(a.text_content()), urljoin(self.base, a.get("href"))) for a in node.xpath(".//a[@href]") if not (a.get("href") or "").startswith("#")]
        parts = [p for p in re.split(r"(?<=[);])\s*(?:;|,? und)\s+(?=(?:durch|geändert|eingefügt|aufgehoben))|;\s+", words) if p.strip()]
        out = []
        for part in parts:
            page = next((href for said, href in links if said and said in part), "")
            out.append((_flat(part), page))
        return out

    def lines(self, node: Any) -> list[str]:
        """The lines of a block and of the blocks in it."""
        if node.tag == "table":
            rows = [[self.said(c) for c in row.xpath("./td|./th")] for row in node.xpath(".//tr")]
            return [line for row in rows if (line := " | ".join(row)).strip(" |")]
        if node.tag == "dl":
            out: list[str] = []
            mark = ""
            for e in node:
                held = self.lines(e) if e.tag == "dd" else []
                # In a nested list Sachsen writes "a)" into a column of its own, behind an empty first one.
                if e.tag == "dt" or len(held) == 1 and re.fullmatch(r"\w{1,3}[).]|[–-]", held[0]):
                    mark = _flat(f"{mark} {held[0] if held else self.said(e)}")
                elif held:
                    out += [_flat(f"{mark} {held[0]}"), *held[1:]]
                    mark = ""
            return out + ([mark] if mark else [])
        blocks = [e for e in node if e.tag in ("p", "dl", "table", "ul", "ol", "li", "div", "section", "blockquote")]
        if not blocks:
            return [words] if (words := self.said(node)) else []
        out = [_flat(node.text)] if (node.text or "").strip() else []
        loose: list[str] = []
        for e in node:
            if e in blocks:
                out += [_flat("".join(loose))] if "".join(loose).strip() else []
                loose = [e.tail or ""]
                out += self.lines(e)
            elif isinstance(e.tag, str):
                loose += [self._raw(e), e.tail or ""]
        return out + ([_flat("".join(loose))] if "".join(loose).strip() else [])


# ---------------- Nordrhein-Westfalen ----------------


class NordrheinWestfalen(Law):
    def __init__(self, region: Region, number: str) -> None:
        super().__init__(region, number)
        self.link = f"{NW}/taxonomy/term/{number}"
        status, body, _ = self.fetch(self.link)
        if status == 404:
            die(f"recht.nrw.de has no act with the number {number}. Find it with `fazan search --in de-nw WORDS`", EXIT_NOT_FOUND, tool=TOOL)
        # The address of an act answers with a page that sends a browser on to its newest text.
        sent = re.search(r"url=(https://recht\.nrw\.de/(?:lrgv|lrmb)/[^\"'<>\s]+)", body.decode("utf-8", "replace")) if status == 200 else None
        if not sent:
            die(f"{self.link} did not lead to a text (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        self.first = sent[1]
        self.pages: dict[str, Any] = {}
        doc = self._doc(self.first)
        if self.number not in _terms(doc):
            die(f"{self.first} is not a text of {self.id}; try again later", EXIT_UPSTREAM, tool=TOOL)
        self.title = _flat(" ".join(doc.xpath("//h1")[0].itertext())) if doc.xpath("//h1") else self.id
        self.made = _boxed(doc, "Ausfertigungsdatum")
        quote = _flat(" ".join(doc.xpath("string((//div[contains(@class,'full-quote-content')])[1])").split()))
        self.republished = bool(re.search(r"Neufassung|Fassung der Bekanntmachung", f"{self.title} {quote}"))
        self.history = [_flat(n.text_content()) for n in doc.xpath("//*[@id='changeHistory']//*[contains(@class,'field-footnote-description')]")]
        opening = re.split(r"[;,]\s*(?:zuletzt )?(?:geändert|neu gefasst|aufgehoben)|\bgeändert durch", self.history[0])[0] if self.history else ""
        starts = sorted({day8(d) for d in _DATE.findall(opening[at.start() :])}) if (at := re.search(r"in Kraft (?:ge)?treten", opening, re.I)) else []
        self.started = starts
        self.parts = tuple(starts) if len(starts) > 1 else ()
        self.versions = self._versions(doc)
        self._end(doc)

    def _doc(self, url: str) -> Any:
        if url not in self.pages:
            self.pages[url] = (self.page(url), self.came, self.body)
        return self.pages[url][0]

    def _versions(self, doc: Any) -> list[Version]:
        rows: dict[str, str] = {}
        for item in doc.xpath("//*[@id='versions']//li"):
            said = _flat(item.text_content())
            if not (day := _first_day(said)):
                continue
            links = [urljoin(NW, h) for h in item.xpath(".//a/@href") if h.startswith("/lr")]
            rows[day] = links[0] if links else self.first if "aktuelle Seite" in said else ""
        mine = _boxed(doc, "Gültig ab")
        if not mine or rows.setdefault(mine, self.first) != self.first:
            die(f"{self.first} does not say since when it applies: nothing can be said about dates", EXIT_UPSTREAM, tool=TOOL)
        days = sorted(rows)
        return [Version(d, _before(days[n + 1]) if n + 1 < len(days) else "", rows[d]) for n, d in enumerate(days)]

    def _end(self, doc: Any) -> None:
        """The last day of an act that is over. The list of versions does not give it, only the page of the last one."""
        last = self.versions[-1]
        if not last.link:
            return
        end = _boxed(self._doc(last.link), "Gültig bis")
        if end:
            self.versions[-1] = Version(last.begins, end, last.link)
            gone = next((h[h.lower().find("obsolet") :] for h in self.history if "obsolet" in h.lower()), "")
            self.over = f"its last day was {_law._iso_date(end)}{f'. {gone}' if gone else ''}"
        elif last.begins <= _law._today8() and self._historic(doc):
            die(f"recht.nrw.de marks {self.id} as no longer in force and does not say since when: {last.link}. Look for the act that repealed it", EXIT_UPSTREAM, tool=TOOL)

    def _historic(self, doc: Any) -> bool:
        """Whether the search of the site calls the last text historic. Its page does not say so."""
        node = re.search(r'"currentPath":"node\\?/(\d+)"', self.body.decode("utf-8", "replace"))
        if not node:
            die(f"{self.first} does not show whether the act is still in force; look at the page", EXIT_UPSTREAM, tool=TOOL)
        hits = _asked({"size": 1, "_source": ["field_historically"], "query": {"ids": {"values": [f"entity:node/{node[1]}:de"]}}})
        if not hits:
            die(f"the search of recht.nrw.de does not know {self.first}, so nothing shows whether the act is still in force; look at the page", EXIT_UPSTREAM, tool=TOOL)
        return bool((hits[0].get("field_historically") or [False])[0])

    def original(self) -> bool:
        return self.versions[0].begins in self.started

    def read(self, version: Version) -> Text | str:
        if not version.link:
            return f"recht.nrw.de says that it cannot show the text from {_law._iso_date(version.begins)} (\"nicht darstellbar\"). Look for it in the gazette: {self.link}"
        doc = self._doc(version.link)
        if self.number not in _terms(doc) or _boxed(doc, "Gültig ab") != version.begins:
            die(f"{version.link} is not the text of {self.id} from {_law._iso_date(version.begins)}; try again later", EXIT_UPSTREAM, tool=TOOL)
        _, came, body = self.pages[version.link]
        if sections := doc.xpath("//section[contains(@class,'legaldoc-article')]"):
            return Text(tuple(self._sections(sections)), version.link, came, body)
        files = [urljoin(NW, h) for h in doc.xpath("//li[contains(@class,'download')]//a/@href")]
        if files and files[0].endswith(".htm"):
            word = self.page(files[0])
            units = self._word(word)
            if units:
                return Text(tuple(units), files[0], self.came, self.body)
        return f"the text from {_law._iso_date(version.begins)} is a file that is not read here: {(files or [version.link])[0]}. Open it and compare it by eye"

    def _sections(self, sections: list[Any]) -> list[Unit]:
        units: list[Unit] = []
        above: tuple[str, ...] = ()
        for s in sections:
            words = Words(NW, {})
            number = _flat(" ".join(s.xpath("string(.//*[contains(@class,'field--field_num')])").split()))
            title = words.said(h[0]) if (h := s.xpath(".//*[contains(@class,'field--field_headline')]")) else ""
            feet = [n for f in s.xpath(".//*[contains(@class,'footnote-item')]//*[contains(@class,'field-footnote-description')]") for n in words.foot(f)]
            published = [urljoin(NW, h) for h in s.xpath(".//*[contains(@class,'footnote-item')]//*[contains(@class,'field--field_reference')]//a/@href")]
            lines = [line for f in s.xpath(".//*[contains(@class,'field--name-field-text')][not(ancestor::*[contains(@class,'footnote')])]") for line in words.lines(f)]
            if len(published) == 1:
                feet = [(w, p or (published[0] if n == len(feet) - 1 else "")) for n, (w, p) in enumerate(feet)]
            unit = _numbered(number) if number else None
            if unit is None:
                if all(_CHAPTER.match(line) or len(line) < 120 for line in lines) and any(_CHAPTER.match(line) for line in lines) and not number:
                    above = tuple(lines)
                    continue
                count = sum(not u.kind for u in units) + 1
                unit = Unit("", f"part-{count}", number or (lines[0][:60] if lines and not title else title) or f"Part {count}")
                title = title if number else ""
            unit.title, unit.lines, unit.notes, unit.above = title or unit.title, lines, feet, above
            if unit.kind or unit.lines:
                units.append(unit)
        return units

    def _word(self, doc: Any) -> list[Unit]:
        """An older text, which the site keeps as a Word file: each section starts with a paragraph of the class lrdetail."""
        feet = {}
        for row in doc.xpath("//table//tr[.//a[starts-with(@name,'FN')]]"):
            cells = row.xpath("./td")
            for name in row.xpath(".//a/@name"):
                feet[name] = cells[-1]
        units: list[Unit] = []
        above: tuple[str, ...] = ()
        words = Words(NW, feet)
        for e in doc.xpath("//*[self::p or self::table or self::h1 or self::h2 or self::h3][not(ancestor::table)]"):
            if e.tag == "table":
                if e.xpath(".//a[starts-with(@name,'FN')]"):
                    break
                if units:
                    units[-1].lines += words.lines(e)
                    units[-1].notes = words.notes
                continue
            if e.get("class") == "lrdetail":
                words = Words(NW, feet)
                if unit := _numbered(words.said(e)):
                    unit.notes, unit.above = words.notes, above
                    units.append(unit)
                    continue
            said = words.said(e)
            if said and _CHAPTER.match(said) and len(said) < 200 and "center" in (e.get("align") or e.get("style") or ""):
                above = (said,)
            elif said and units:
                units[-1].lines.append(said)
                units[-1].notes = words.notes
        return units


def _terms(doc: Any) -> set[str]:
    return {h.rpartition("/")[2] for h in doc.xpath("//a[contains(@href,'/taxonomy/term/')]/@href")}


def _boxed(doc: Any, name: str) -> str:
    """A day in the box at the head of a page."""
    held = doc.xpath("//*[@id='block-rnrw-legal-document-info-box']//*[contains(@class,'field__label')][normalize-space()=$n]/following-sibling::*[1]", n=name)
    return _first_day(_flat(held[0].text_content())) if held else ""


def _asked(query: dict[str, Any]) -> list[dict[str, Any]]:
    """What the search of recht.nrw.de answers, as its own page asks it."""
    url = f"{NW}/search-middleware/opensearch_internet/_search"
    status, body, _, _ = cached_get(url, json_body=query, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    try:
        data = json.loads(body) if status == 200 else None
    except ValueError:
        data = None
    hits = data.get("hits") if isinstance(data, dict) else None
    if not isinstance(hits, dict) or not isinstance(hits.get("hits"), list) or data.get("timed_out"):
        die(f"{url} gave no answer (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return [h["_source"] for h in hits["hits"] if isinstance(h.get("_source"), dict)]


def _search_nw(query: str, limit: int) -> list[dict[str, str]]:
    """The newest text of each act with these words in its title. The number of an act stands only on its page, so few are opened."""
    fields = ["field_long_title", "field_short_title", "field_abbreviation"]
    found = _asked({
        "size": 60,
        "_source": ["url", "title", "field_historically", "field_effective_from", "field_document_type_name", *fields],
        "query": {"bool": {
            "must": [{"bool": {"should": [{"wildcard": {f: {"value": f"*{w}*", "case_insensitive": True}}} for f in fields] + [{"match": {f: {"query": w}}} for f in fields]}} for w in re.findall(r"[\w-]+", query)],
            "filter": [{"exists": {"field": "field_effective_from"}}],
        }},
    })
    one = lambda h, name: _flat(str((h.get(name) or [""])[0]))  # noqa: E731
    acts = []
    for h in found:
        title = one(h, "field_long_title") or one(h, "title")
        short = " – ".join(x for x in (one(h, "field_short_title"), one(h, "field_abbreviation")) if x)
        full = f"{title} ({short})" if short and short not in title else title
        kind = one(h, "field_document_type_name")
        over = bool((h.get("field_historically") or [False])[0])
        acts.append(((over, kind != "Gesetz", bool(_OTHER_ACTS.search(title)), query.lower() not in full.lower(), len(title)), full, one(h, "url"), over))
    rows: dict[str, dict[str, str]] = {}
    for _, title, path, over in sorted(acts, key=lambda a: a[0]):
        if len(rows) >= limit:
            break
        if not re.fullmatch(r"/lr(?:gv|mb)/[\w/-]+", path):
            continue
        status, body, _, _ = cached_get(NW + path, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
        doc = _law._html_doc(body, {}) if status == 200 else None
        for term in _terms(doc) if doc is not None else ():
            rows.setdefault(term, {"id": f"de-nw/{term}", "title": title, "citation_url": f"{NW}/taxonomy/term/{term}", **({"vigencia_agotada": "S"} if over else {})})
    return list(rows.values())


# ---------------- Sachsen ----------------


class Sachsen(Law):
    def __init__(self, region: Region, number: str) -> None:
        super().__init__(region, number)
        self.link = f"{SN}/vorschrift/{number}"
        doc = self.page(self.link)
        if not self._mine(doc):
            # The address of an act that was replaced leads to its successor; its own texts keep theirs.
            self.link = f"{SN}/vorschrift/{number}.1"
            doc = self.page(self.link)
        if not self._mine(doc):
            if "nicht hinterlegt" in doc.text_content():
                die(f"REVOSax has no act with the number {number}. Find it with `fazan search --in de-sn WORDS`", EXIT_NOT_FOUND, tool=TOOL)
            die(f"{self.link} did not give the texts of {self.id}; try again later", EXIT_UPSTREAM, tool=TOOL)
        self.versions = []
        for a in self._mine(doc):
            days = [day8(d) for d in _DATE.findall(a.text_content())]
            if not days:
                die(f"{self.link} gives a text without its first day: nothing can be said about dates", EXIT_UPSTREAM, tool=TOOL)
            self.versions.append(Version(days[0], days[1] if len(days) > 1 else "", urljoin(SN, a.get("href"))))
        self.versions.sort(key=lambda v: v.begins)
        self.docs = {self.link: (doc, self.came, self.body)}
        newest = self._doc((self.now or self.versions[-1]).link)
        self.title, _, quote = _quoted(newest)
        self.title = self.title or self.id
        self.made = _first_day(quote)
        said = _flat(" ".join(b.text_content() for b in newest.xpath("//div[@class='box']") if "Gültigkeitszeitraum" in b.text_content()))
        over = re.search(rf"außer Kraft mit Ablauf des:? {_DAY}", said, re.I)
        self.over = f"repealed at the end of {_law._iso_date(day8(over.groups()))}" if over else ""

    def _mine(self, doc: Any) -> list[Any]:
        """The links to the texts of this act."""
        return [a for a in doc.xpath("//*[@id='historic-versions']//a[@href]") if re.fullmatch(rf"/vorschrift/{self.number}\.\d+", a.get("href"))]

    def _doc(self, url: str) -> Any:
        if url not in self.docs:
            self.docs[url] = (self.page(url), self.came, self.body)
        return self.docs[url][0]

    def original(self) -> bool:
        """The first text names no change in its full citation."""
        title, _, quote = _quoted(self._doc(self.versions[0].link))
        self.made = _first_day(quote) or self.made
        return bool(quote) and not re.search(r"geändert|Fassung der Bekanntmachung", quote)

    def read(self, version: Version) -> Text | str:
        doc = self._doc(version.link)
        box = _flat(" ".join(b.text_content() for b in doc.xpath("//div[@class='box']") if "Gültigkeitszeitraum" in b.text_content()))
        if _first_day(box.partition("gültig ab")[2]) != version.begins:
            die(f"{version.link} is not the text of {self.id} from {_law._iso_date(version.begins)}; try again later", EXIT_UPSTREAM, tool=TOOL)
        _, came, body = self.docs[version.link]
        units = _saxon(doc)
        if not units:
            return f"the text from {_law._iso_date(version.begins)} has no sections that can be told apart: {version.link}. Open it and compare it by eye"
        return Text(tuple(units), version.link, came, body)

    def changing(self, change: Change) -> list[Unit] | None:
        found = re.fullmatch(rf"({SN}/vorschrift/\d+)(?:[.#][\w.]*)?", change.page)
        if not found:
            return None
        status, body, _ = self.fetch(found[1])
        doc = _law._html_doc(body, {}) if status == 200 else None
        units = _saxon(doc) if doc is not None else []
        # A page of another act can come back: the number of a replaced act leads to its successor.
        if not units or not doc.xpath(f"//*[@id='historic-versions']//a[starts-with(@href,'{found[1].removeprefix(SN)}.')]"):
            return None
        # A short act has only "Artikel 2" above "Dieses Gesetz tritt ... in Kraft".
        return [u for u in units if u.kind and not u.gone and (_FINAL.search(u.title) or not u.title and u in units[-3:] and re.search(r"\btr(?:itt|eten)\b.{0,200}\bin Kraft", " ".join(u.lines)))]


def _quoted(doc: Any) -> tuple[str, str, str]:
    """(title, "Vollzitat", what stands behind it)."""
    held = [_flat(e.text_content()) for e in doc.xpath("//main//*[contains(text(),'Vollzitat:')]") or doc.xpath("//*[contains(text(),'Vollzitat:')]")]
    title = _flat(" ".join(doc.xpath("//title/text()"))).partition(" - ")[2]
    quote = held[0].partition("Vollzitat:")[2].strip() if held else ""
    name = re.split(r" (?:vom \d|in der Fassung)", quote)[0]
    return name or title, "Vollzitat", quote


def _saxon(doc: Any) -> list[Unit]:
    feet = {e.get("id"): e for e in doc.xpath("//footer[contains(@class,'fussnoten')]//dd[@id] | //*[starts-with(@id,'FNID')]")}
    units: list[Unit] = []
    above: dict[int, str] = {}
    for s in doc.xpath("//article//section[@data-level]"):
        level = int(s.get("data-level") or 1)
        words = Words(SN, feet)
        blocks = [e for e in s if isinstance(e.tag, str) and e.tag != "section"]
        heads = [e for e in blocks if re.fullmatch(r"h\d", e.tag)][:1]
        title = _flat(s.get("title") or (heads[0].text_content() if heads else ""))
        for h in heads:
            words.said(h)  # for its footnotes
        lines = [line for e in blocks if e not in heads for line in words.lines(e)]
        unit = _numbered(title)
        above = {n: t for n, t in above.items() if n < level}
        if unit is None:
            above[level] = title
            if not lines:
                continue
            count = sum(not u.kind for u in units) + 1
            unit = Unit("", f"part-{count}", title or f"Part {count}")
        unit.lines, unit.notes, unit.above = lines, words.notes, tuple(above.values())
        units.append(unit)
    return units


def _search_sn(query: str, limit: int) -> list[dict[str, str]]:
    today = _law._today8()
    rows: dict[str, dict[str, str]] = {}
    for day in (f"{today[6:]}.{today[4:6]}.{today[:4]}", ""):  # those in force first, then all
        ask = [("search_request[mode]", "fullsearch"), ("search_request[search_text]", query), ("search_request[title_search]", "1"), *((("search_request[categories][]", c) for c in ("G", "VO", "VwV", "StV", "ZuG"))), *([("search_request[valid_day_de]", day)] if day else [])]
        status, body, _, _ = cached_get(f"{SN}/suche", params=ask, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
        doc = _law._html_doc(body, {}) if status == 200 else None
        if doc is None or not re.search(r"\d+ Treffer|keine Treffer|Trefferliste", doc.text_content()):
            die(f"{SN}/suche gave no list of laws (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        for a in doc.xpath("//main//a[@href]"):
            if not (found := re.fullmatch(r"/vorschrift/(\d+)(?:-[\w%-]+|\.\d+)?", a.get("href"))) or found[1] in rows:
                continue
            short, said = _flat(a.text_content()), []
            for line in a.xpath("(ancestor::div[contains(@class,'result_hit')]//p)[2]//text()"):
                if re.search(r"Bl\.? .*\b\d{4}\b|Vorschriftentyp|Fsn-Nr", line):
                    break
                said.append(line)
            long = _flat("".join(said))
            rows[found[1]] = {"id": f"de-sn/{found[1]}", "title": f"{long} ({short})" if long and long != short else short, "citation_url": f"{SN}/vorschrift/{found[1]}", **({} if day else {"vigencia_agotada": "S"})}
    return sorted(rows.values(), key=lambda r: ("vigencia_agotada" in r, bool(_OTHER_ACTS.match(r["title"])), query.lower() not in r["title"].lower(), "verordnung" in r["title"].lower(), len(r["title"])))[:limit]


READERS = {"de-nw": NordrheinWestfalen, "de-sn": Sachsen}
SEARCH = {"de-nw": _search_nw, "de-sn": _search_sn}


# ---------------- the wording of a day ----------------


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force, not_published or unknown
    printed: str
    plain: str = ""
    version: Version | None = None
    units: tuple[Unit, ...] = ()
    unread: str = ""  # why the words of the day are not known
    open: tuple[str, ...] = ()  # for the reader to judge
    text: Text | None = None


def _wanted(article: str) -> tuple[str, str]:
    """(kind, key) of a section as people write it: "§ 6 Abs. 2", "6", "Art. 14", "42 a"."""
    found = re.match(r"\s*(§+|art(?:ikel|\.)?)?\s*(\d+(?:\s?[a-z](?![\w.]))?)", article, re.I)
    if not found:
        return "", _flat(article).lower()
    return "" if not found[1] else "§" if found[1].startswith("§") else "Artikel", _key(found[2])


def find_units(text: Text, article: str) -> list[Unit]:
    kind, key = _wanted(article)
    held = [u for u in text.units if u.kind and covers(u.key, key)] or [u for u in text.units if not u.kind and (u.key == key or u.label.lower().startswith(key))]
    return [u for u in held if u.kind == kind] or held


def wording(law: Law, article: str, day: str) -> Wording:
    kind, key = _wanted(article)
    name = f"{Unit(kind or '§', key, '').pid if key[:1].isdigit() else re.sub(r'\W+', '-', key)} — {article}"
    unknown = heading(name, ["CHECK: the source does not prove the words of this date"]) + f"\n{UNREAD}"
    version, state, why = law.on(day)
    if version is None and state == "unknown":
        return Wording(state, unknown, unread=why)
    if version is None:
        mark = "NOT YET IN FORCE" if state == "not_yet_in_force" else "NOT IN FORCE"
        return Wording(state, heading(name, [f"{mark} on this date: {re.sub(r'[;\[\]]', ',', why)}"]) + f"\n{NOTHING}", state)
    text = law.text(version)
    if isinstance(text, str):
        return Wording("unknown", unknown, version=version, unread=f"{law.id}, {_law._iso_date(day)}: {text}")
    units = find_units(text, article)
    if not units:
        return Wording("not_in_force", heading(name, ["NOT IN FORCE on this date: the text of the act has no such provision"]) + f"\n{NOTHING}", "not_in_force", version, text=text)
    read = [law.judged(version, u, day) for u in units]
    states = [r[0] for r in read]
    told = [t for r in read for t in r[3]]
    if len(units) > 1:
        told.append(f"on {_law._iso_date(day)} the act has {len(units)} provisions with the number {units[0].label}: say which one is about your case")
    plain = "\n".join(line for s, u in zip(states, units) for line in (s, *([] if u.gone else [_bare("".join(u.lines))])))
    state = "unknown" if "unknown" in states else "in_force" if "in_force" in states else states[0]
    return Wording(state, "\n\n".join(r[1] for r in read), plain, version, tuple(units), next((r[2] for r in read if r[2]), ""), tuple(told), text)


# ---------------- commands ----------------


def _request(a: argparse.Namespace) -> tuple[Law, str]:
    found = recognise(a.id)
    if found is None or found.source not in STATES:
        c = STATES.get(a.source) or next(iter(STATES.values()))
        die(f"{a.id!r} is not a law of a German state that is read here: write the code of the state and the number of the act on its site, such as {c.example}. Find it with `fazan search --in {c.code} WORDS`", EXIT_USAGE, tool=TOOL)
    if a.source in STATES and found.source != a.source:
        die(f"{a.id} is a law of {STATES[found.source].name}: ask `fazan law {found.source}`", EXIT_USAGE, tool=TOOL)
    return READERS[found.source](STATES[found.source], found.id.partition("/")[2]), a.article or ""


def _past(law: Law, day: str) -> None:
    if day > _law._today8():
        coming = next((v.begins for v in law.versions if v.begins > _law._today8()), "")
        die(f"{_law._iso_date(day)} is still to come: nobody can say yet what the law will be" + (f". The source announces a text from {_law._iso_date(coming)}: {law.link}" if coming else ""), EXIT_USAGE, tool=TOOL)


def _missing(law: Law, article: str, read: Iterable[Wording]) -> None:
    """Ends the run when no text that was read has the provision, and none stayed unread."""
    read = list(read)
    texts = [w for w in read if w.text]
    if not texts or any(w.units or w.unread for w in read):
        return
    die(f"{law.id} has no provision {article!r} in the texts of {', '.join(sorted({_law._iso_date(w.version.begins) for w in texts if w.version}))}. Look at {law.link}", EXIT_NOT_FOUND, tool=TOOL)


def cmd_search(a: argparse.Namespace) -> None:
    if a.source not in STATES:
        _law.which("German state", GERMANY)
    state, query = STATES[a.source], _flat(a.query)
    if not re.search(r"\w", query):
        die("write one or more words of the title", EXIT_USAGE, tool=TOOL)
    rows = SEARCH[state.code](query, min(a.limit, 5) if state.code == "de-nw" else a.limit)
    if not rows:
        die(f"No law of {state.name} has {query!r} in its title. The titles are German", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows:
        emit(r)


def cmd_text(a: argparse.Namespace) -> None:
    law, article = _request(a)
    day = _law._check_date8(a.as_of, "--as-of") or _law._today8()
    _past(law, day)
    version, state, why = law.on(day)
    if version is None:
        die(why if state == "unknown" else f"{law.id} was not in force on {_law._iso_date(day)}: {why}", EXIT_UPSTREAM if state == "unknown" else EXIT_NOT_FOUND, tool=TOOL)
    text = law.text(version)
    if isinstance(text, str):
        die(f"{law.id}, {_law._iso_date(day)}: {text}", EXIT_UPSTREAM, tool=TOOL)
    label, gaps = "", [LIMITS]
    if article:
        w = wording(law, article, day)
        if w.unread:
            die(w.unread, EXIT_UPSTREAM, tool=TOOL)
        if not w.units:
            _missing(law, article, [w, *([wording(law, article, _law._today8())] if day != _law._today8() else [])])
        printed, state, label = w.printed, w.state, w.units[0].label if w.units else article
        gaps += w.open
    else:
        read = [law.judged(version, u, day) for u in text.units]
        printed = "\n\n".join(r[1] for r in read)
        if unread := sum(bool(r[2]) for r in read):
            gaps.append(f"{unread} of the {len(read)} provisions have no words here, because the source does not prove them for that day. Ask for one with --article to see why")
        told = list(dict.fromkeys(t for r in read for t in r[3]))
        gaps += told if len(told) < 3 else [f"{len(told)} provisions have an open point on their dates. Ask for one with --article to see it"]
    for told in (*gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {law.id}: {told}", tool=TOOL)
    head = [f"# {law.title}{f', {label}' if label else ''}", "", f"- **Act:** `{law.id}` ({law.region.name})", f"- **Citation URL:** {version.link}", f"- **Text of:** {_law._iso_date(day)}, version from {_law._iso_date(version.begins)}", f"- **Source:** {law.region.credit}", *(f"- **WARNING:** {g}" for g in gaps)]
    write_artifact(
        a.out,
        safe_filename(f"{law.id}{f'_{label}' if label else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", printed]) + "\n",
        kind="law",
        source_url=text.url,
        retrieved_at=text.retrieved,
        source_bytes=text.body,
        citation_url=version.link,
        version_or_as_of=day,
        extra={"id": law.id, "jurisdiction": law.region.code, "official": True, "article": label or None, "act_status": state, "gaps": gaps, "unmerged_changes": []},
    )


def _own_rules(text: Text, wanted: str, near: list[Change], young: bool, shown: set[str]) -> list[Unit]:
    """The rules of the act on its own start and on older cases: those that name the provision or an act that changed it, or all when the act is young."""
    days = {c.made for c in near} | {c.starts for c in near if c.starts}
    out = []
    for u in text.units:
        # Without a title of its own, a section has only the one of its chapter to go by.
        if not u.kind or u.pid in shown or u.gone or not _FINAL.search(u.title or " ".join(u.above[-1:])) or _OTHER_ACTS.match(u.title):
            continue
        said = " ".join(u.lines)
        names = re.search(rf"(?:§+|\bArt(?:\.|ikeln?))[^;:]{{0,60}}?(?<![\w.]){re.escape(wanted)}(?![\w]|\.\d)", said)
        if young or names or days & {day8(d) for d in _DATE.findall(said)}:
            out.append(u)
    return out


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    law, article = _request(a)
    if not article:
        die(f"which provision? For example `fazan compare {law.region.example} {law.region.article}`", EXIT_USAGE, tool=TOOL)
    _past(law, max(days.values()))
    names = {day: [n for n, d in days.items() if d == day] for day in sorted(set(days.values()))}
    found = {day: wording(law, article, day) for day in names}
    _missing(law, article, found.values())
    first, last = min(names), max(names)
    gaps: dict[str, bool] = {LIMITS: False}
    notes: list[str] = []
    body: list[str] = []
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
        gaps |= {w.unread: True} if w.unread else {}
        gaps |= dict.fromkeys(w.open, False)
        if w.state in ("not_published", "not_yet_in_force"):
            gaps[f"on {_law._iso_date(day)} this act was not in force, and an older act can have governed then. Look for it: this number does not lead to it"] = False
        if w.version is None and w.state == "not_in_force":
            gaps[f"on {_law._iso_date(day)} this act was no longer in force, and a newer act can govern then. Look for it: `fazan search --in {law.region.code} WORDS`"] = False
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", words, ""]
    recent = str(int(first) - applicable.RECENT)
    changes = list({(c.made, c.starts): c for c in sorted((c for w in found.values() for u in w.units for c in u.changes), key=lambda c: bool(c.page))}.values())
    near = sorted((c for c in changes if recent < (c.starts or c.made) <= last), key=lambda c: c.starts or c.made, reverse=True)
    texts = [w for w in reversed(found.values()) if w.text and w.version]
    shown = {u.pid for w in texts for u in w.units}
    wanted = _wanted(article)[1]
    young = bool(law.versions) and law.versions[0].begins > recent
    own: dict[str, Unit] = {}
    for w in {w.version.begins: w for w in texts}.values():
        for u in _own_rules(w.text, wanted, near, young, shown):
            own.setdefault(u.pid + _bare("".join(u.lines)), u)
    rules: dict[str, list[Unit]] = {law.id: list(own.values())} if own else {}
    if len(own) > MAX_RULES:
        gaps[f"the act has more rules on its start and on older cases than are printed here: {', '.join(u.label for u in list(own.values())[MAX_RULES:])}"] = False
    unread: list[Change] = []
    acts = list({c.page.partition("#")[0] or c.made: c for c in near}.values())
    for n, c in enumerate(acts):
        units = law.changing(c) if n < MAX_ACTS else None
        if units is None:
            unread.append(c)
        else:
            rules[f"{law.region.code}/{c.page.partition('#')[0].rpartition('/')[2]}"] = units
    if unread:
        gaps[f"what these changing acts say about older cases was not read here: {_named(unread)}. Open them and look for a rule on their start"] = False
    if empty := [act for act, units in rules.items() if not units]:
        gaps[f"no rule on its start was found in {', '.join(empty)}: look at the end of the act"] = False
    rules = {act: units[:MAX_RULES] for act, units in rules.items() if units}
    if later := next((v.begins for v in law.versions if v.begins > days["today"]), ""):
        notes.append(f"the source announces a text of the act from {_law._iso_date(later)}: it is not shown here")
    source = note(law.site.partition("://")[2].removeprefix("www."))
    ruled: list[str] = []
    for act, units in rules.items():
        ruled += [f"## {act}", "", *(x for u in units for x in (heading(f"{u.pid} — {u.label}{f': {u.title}' if u.title else ''}", []), *u.lines, *(f"{source}{w}" for w, _ in u.notes), ""))]
    known = [w for w in found.values() if not w.unread]
    label = next((u.label for w in reversed(found.values()) for u in w.units), article)
    said = " ".join(line for units in rules.values() for u in units for line in u.lines)
    newest = texts[0] if texts else None
    return applicable.Comparison(
        act=law.id,
        article=label,
        title=f"{law.title} ({law.region.name}), {label}",
        body=[*body, RULES, "", *ruled],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({w.plain for w in known}) > 1 or bool(near) and any(first < d for d in applicable.rule_dates(said)),
        changing_acts=[{"id": act, "rules": len(units)} for act, units in rules.items()],
        gaps=gaps,
        source_url=newest.text.url if newest else law.link,
        citation_url=newest.version.link if newest else law.link,
        notes=notes,
        recent=list(rules) if near else [],
        own={"official": True},
    )


def add_parser(top: Any) -> None:
    listed = ", ".join(r.name for r in STATES.values())
    p = top.add_parser("de-laender", aliases=list(STATES), help=f"Laws of German states by date: {listed}. Use the code of the state in place of de-laender. No federal law, no by-laws of municipalities, no rulings")
    sub = p.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by the words of its title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20, help="for de-nw at most 5, since each act found has to be opened")
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole law, as it stood on a day")
    p.add_argument("id", help="de-sn/1779 (the code of the state and the number of the act on its site), or the address of the act")
    p.add_argument("--article", help='6, "§ 42a", "Artikel 14"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the rules on the start of the changes", comparison)
    p.add_argument("id")
    p.add_argument("--article")
