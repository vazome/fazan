"""South Australia: each version of an act or of regulations as an RTF file with its first and last day, CC BY 4.0.

The file ends with a history that names, for each provision, the acts that changed it and from which day, and reprints their rules on
older cases. The site prints sections that have not started like all others: the history says when the parts of the act began, and
where it leaves that open, so does the program. Versions from before about 2003 are PDFs only and are not read.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from functools import cached_property
import re
from typing import Any
from urllib.parse import unquote

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, RETRIEVED_AT, die, info, now_iso
from fazan.au import OUR_NOTE, _choose, _iso, _label, _passage, _slug, _years_before
from fazan.au_states import NEVER, SETTLED, TOOL, Rules, Site, Unit, Version, Wording, fetch, own_rules
from fazan.au_states import Book as StateBook
from fazan.au_states_files import Paged, Piece, _order, began, words
from fazan.rtf import Paragraph, paragraphs

HOST = "www.legislation.sa.gov.au"
SITE = f"https://{HOST}"
FILES = f"{SITE}/_legislation-documents/lz/c"
EVERY = 10.0  # seconds between two requests, as robots.txt of the site asks
MAX_LETTERS = 2  # of the words searched for: each is a page of titles
_DATE = r"\d{1,2}\.\d{1,2}\.\d{4}"
_LONG = r"\d{1,2} [A-Z][a-z]+ \d{4}"
_GAZETTE = re.compile(r"\((?=[^()]*(?:\([^()]*\))?[^()]*Gazette)(?:[^()]|\([^()]*\))*\)")
_WHOLE = re.compile(r"\b(?:inserted|substituted) by\b")
_OUT = re.compile(r"\b(?:deleted|expired|omitted|repealed|revoked)\b")
_WAITS = "uncommenced"
# The line above a reprinted rule: "Statutes Amendment (Appeals) Act 2013, Sch 1—Transitional provision". A definition can begin in bold too.
_LAW = re.compile(r"(?!.*(?:;|\bmeans\b))[A-Z].*\b(?:Act|Regulations|Rules)\b.* \d{4}(?: \(No \d+ of \d{4}\))?(?:, (?:Schs?|Pts?|ss?|Div|Ch)\b.*)?$")


def _day(text: str) -> str:
    """ "24.11.2003" """
    d, m, y = text.split(".")
    return f"{y}{int(m):02d}{int(d):02d}"


def pieces(cell: str) -> list[Piece]:
    """When an act began: "26.2.2018 except ss 17, 18 and 21 to 58—22.10.2018"."""
    said = _GAZETTE.sub(" ", cell)
    out: list[Piece] = []
    end = 0
    for m in re.finditer(rf"{_DATE}|{_WAITS}", said):
        listed: str | None = None
        if (before := said[end : m.start()].rstrip()).endswith(("—", "–")):
            listed = re.split(r"\bexcept\b", before[:-1])[-1].strip(" ;,")
            if re.search(r"\b(?:remainder|rest|balance|remaining)\b", listed):
                listed = None
        out.append((listed, NEVER if m[0] == _WAITS else _day(m[0])))
        end = m.end()
    return out


@dataclass(frozen=True)
class Law:
    """A row of the table of acts: the act itself, or one that changed it."""

    title: str
    assent: str
    began: str  # as the table writes it


@dataclass(frozen=True)
class Change:
    """A row of the table of provisions."""

    label: str
    path: tuple[tuple[str, str], ...]  # (("Part", "5"), ("Division", "7")); () when it names provisions
    keys: tuple[tuple[str, str], ...]  # (first, last) of each range
    whole: bool  # not only a subsection or a heading of it
    old: bool  # of a wording that was replaced since
    how: str  # "amended by 41/2023 s 48(1)"
    when: str

    def meets(self, unit: Unit) -> bool:
        if self.path:
            heads = unit.place.split(" / ")
            fits = [any(re.match(rf"{kind} {number}\b", h) for h in heads) for kind, number in self.path]
            return all(fits) and heads[0].startswith(self.path[0][0])  # "Pt 2" alone is no Part of a chapter, nor of a schedule
        return any(first == unit.key or first < last and _between(first, unit.key, last) for first, last in self.keys)

    @property
    def maker(self) -> str:
        found = re.search(r"\bby (\d+)/(\d{4})\b", self.how)
        return f"no-{found[1]}-of-{found[2]}" if found else ""

    def day(self, key: str) -> str:
        """From when it counts: "" when the row leaves that open, NEVER when it waits."""
        return began(pieces(self.when), key)


def _between(first: str, key: str, last: str) -> bool:
    place = lambda k: k.rpartition("-")[0]  # noqa: E731
    return place(first) == place(key) == place(last) and _order(first.rpartition("-")[2]) <= _order(key.rpartition("-")[2]) <= _order(last.rpartition("-")[2])


_KINDS = {"Ch": "Chapter", "Pt": "Part", "Div": "Division", "Subdiv": "Subdivision"}


def _targets(label: str, schedule: str) -> tuple[tuple[tuple[str, str], ...], tuple[tuple[str, str], ...], bool, str]:
    """(path, ranges of keys, whether whole provisions are meant, the schedule it stands in) of "ss 85B—85D", "Sch 1 cl 5(2)", "Pt 5 Div 7"."""
    if found := re.match(r"Schs?\b\s*(\d+[A-Z]*)?", label):
        schedule, label = f"sch-{(found[1] or '0').lower()}", label[found.end() :].strip()
        if not label:
            return (), ((schedule, schedule),), True, schedule
    elif re.match(r"(?:ss?|rr?|Ch)\b", label):  # "Pt 2" under "Sch 1" is a part of that schedule
        schedule = ""
    if path := tuple((_KINDS[k], n) for k, n in re.findall(r"\b(Ch|Pt|Div|Subdiv) (\w+)", label)):
        if schedule:
            return (), ((schedule, schedule),), False, schedule
        return path, (), "heading" not in label, schedule
    if not re.match(r"(?:ss?|rr?|cll?) ?\d", label):
        return (), (), False, schedule
    whole = "(" not in label and "heading" not in label
    bare = re.sub(r"\([^()]*\)", "", label)
    prefix = f"{schedule}-" if schedule else ""
    return (), tuple((prefix + a.lower(), prefix + (b or a).lower()) for a, b in re.findall(r"(\d+[A-Z]*)(?:\s*(?:—|–|to)\s*(\d+[A-Z]*))?", bare)), whole, schedule


_RANKS = ("chapterhead", "parthead", "divisionhead", "subdivisionhead")
_NUMBERED = re.compile(r"(\d+[A-Z]{0,3}(?:\.\d+)?)\s*[—–-]\s*(.*)")


class File(Paged):
    """The text of one version, with its history."""

    def __init__(self, url: str, body: bytes, retrieved: str) -> None:
        super().__init__("au-sa", url, body, retrieved)
        self.laws: dict[str, Law] = {}  # no-41-of-2023 -> its row; the first is the act itself
        self.changes: list[Change] = []
        self.reprinted: list[Unit] = []  # rules on older cases of the acts that changed it
        told = re.search(rb"\{\\doccomm ([^{}]*)\}", body)
        self.span = tuple(map(_day, re.findall(_DATE, told[1].decode("latin-1")))) if told else ()
        history: list[Paragraph] = []
        state = "cover"
        for p in paragraphs(body):
            if state == "end" or p.style.startswith("leghistoryhead"):
                state = "end"
                history.append(p)
            elif p.style.startswith("contentshead"):
                state = "contents"
            elif state == "contents" and not (p.style or p.bold and p.size >= 32):
                continue
            elif state == "cover":
                if re.match(r"(?:An )?Act (?:to|for|relating)\b", p.text):
                    self._add("preamble", "Preamble", "").lines.append(words(p.text))
            else:
                state = "text"
                self._read(p)
        self._history(history)
        first = next(iter(self.laws.values()), None)
        if first:
            self.facts["title"] = first.title
            self.facts["assent.date"] = _iso(first.assent) if first.assent else ""

    def _read(self, p: Paragraph) -> None:
        text = words(p.text)
        rank = next((n for n, name in enumerate(_RANKS, 1) if name in p.style), 0)
        if "schedulehead" in p.style or not p.style and p.bold and p.size >= 32 and re.match(r"(?:Schedule|Appendix)\b", text):
            self.open_schedule(text)
        elif "subdivisionhead" in p.style:
            self.head(4, text)
        elif rank:
            self.head(rank, text)
        elif "clausehead" in p.style:
            found = _NUMBERED.fullmatch(text)
            self.section(found[1] if found else "", found[2] if found else text)
        elif text:
            self.line(text)

    # -- the history

    def _history(self, history: list[Paragraph]) -> None:
        part, own, schedule = "", "", ""
        targets: tuple[Any, ...] = ((), (), False)
        label = ""
        rule: Unit | None = None
        for p in history:
            if p.style.startswith("historyhead"):
                part, own, rule = p.text, "", None
            elif re.match(r"(?:Principal|New) ", part) and p.cells and re.fullmatch(r"\d{4}", p.cells[0]):
                year, number, *rest = p.cells
                title = next((words(c) for c in rest if re.search(r"\b(?:Act|Regulations|Rules)\b.*\d{4}", c) and "Gazette" not in c[:8]), "")
                assent = rest[1] if len(rest) == 3 and re.fullmatch(_DATE, rest[1]) else ""
                self.laws.setdefault(f"no-{number}-of-{year}", Law(re.sub(r" as amended by .*", "", title), _day(assent) if assent else "", rest[-1]))
            elif re.match(r"Provisions? (?:amended|varied)", part) and len(p.cells) == 3 and p.cells[0] != "Provision":
                said, how, when = map(words, p.cells)
                if said:
                    old = re.search(r"\bbefore (?:its )?(?:substitution|deletion|expiry|revocation)\b", said)
                    path, keys, whole, now = _targets(said[: old.start()].strip() if old else said, schedule)
                    if path or keys:
                        targets, schedule = (path, keys, whole and not old), now
                        label = said
                    else:  # a heading, or a term that the section above defines
                        targets = ((), (), False) if "preceding" in said else (*targets[:2], False)
                        label = said
                if how:
                    self.changes.append(Change(label, targets[0], targets[1], targets[2], "before" in label, how, when))
            elif part.startswith("Transitional"):
                if "clausehead" in p.style:
                    found = _NUMBERED.fullmatch(words(p.text))
                    number, title = (found[1], found[2]) if found else ("", words(p.text))
                    rule = Unit(_slug(f"{own}-{number or title}")[:80], f"{own}, provision {number}" if number else own, title, own)
                    self.reprinted.append(rule)
                elif p.bold and _LAW.match(p.text):
                    own, rule = words(p.text), None
                    if found := re.search(r"—(?:Transitional|Saving)", own):  # "..., Sch 1—Transitional provision": the rule follows at once
                        rule = Unit(_slug(own)[:80], own[: found.start()], own[found.start() + 1 :], own)
                        self.reprinted.append(rule)
                elif rule:
                    rule.lines.append(words(p.text))
        titles = {law.title: maker for maker, law in self.laws.items() if law.title and maker != self.own}
        self.owned(titles)
        for unit in self.reprinted:
            numbered = {f"no-{n}-of-{y}" for n, y in re.findall(r"\(No (\d+) of (\d{4})\)", unit.place)}
            unit.above = frozenset(numbered or {maker for title, maker in titles.items() if unit.place.startswith(title)})
        self._marked()

    @cached_property
    def own(self) -> str:
        return next(iter(self.laws), "")

    def _marked(self) -> None:
        """Puts the history of each provision to it, and adds those that are gone."""
        there = {u.key for u in self.units}
        for c in self.changes:
            if c.old or c.path or not c.whole or not _OUT.search(c.how):
                continue
            for first, last in c.keys:
                listed = [first] if first == last else [str(n) for n in range(int(first), int(last) + 1)] if first.isdigit() and last.isdigit() else []
                for key in listed:
                    if key not in there and (day := c.day(key)) and day != NEVER:
                        there.add(key)
                        self.units.append(Unit(key, _label(key), "", state="gone"))
        waiting = set()
        for c in self.changes:
            for unit in self.units:
                if not c.meets(unit) or c.path and not c.whole:
                    continue
                day = c.day(unit.key)
                if day == NEVER:
                    waiting.add(f"{c.label} {c.how}")
                    unit.notes.append(f"not in force yet, so not in the text above: {c.label} {c.how}")
                    continue
                unit.notes.append(f"{c.label} {c.how}, {c.when}")
                if c.maker:
                    unit.makers[c.maker] = max(day, unit.makers.get(c.maker, ""))
        if waiting:
            self.said.append(f"Amendments not yet in force: {'; '.join(sorted(waiting)[:8])}")

    def fresh(self, key: str) -> str:
        """The last day on which the whole provision was written anew, "" when it never was."""
        unit = next((u for u in self.units if u.key == key), Unit(key, "", ""))
        days = [c.day(key) for c in self.changes if c.whole and _WHOLE.search(c.how) and c.meets(unit)]
        return max((d for d in days if d != NEVER), default="")


# ---------------- a law through its versions ----------------


class Book(StateBook):
    site = Site(HOST)
    asleep = False  # nothing of it has started

    def open_site(self) -> None:
        kind, _, name = self.number.partition("/")
        self.folder = f"{kind}/{name}"
        status, body, headers, address = fetch(f"{SITE}/lz", every=EVERY, path=f"/c/{self.folder}")
        doc = _law._html_doc(body, headers) if status == 200 else None
        if doc is None and status != 404:
            die(f"{HOST} gave no usable answer for {address} (HTTP {status}). If the page asks for a check that you are human, that check is yours to make; else try again later", EXIT_UPSTREAM, tool=TOOL)
        text = " ".join(doc.text_content().split()) if doc is not None else ""
        self.links: dict[str, str] = {}
        rows = []  # (first day, last day, folder of its files), "" and "" for the current one
        for a in doc.iter("a") if doc is not None else ():
            found = re.search(rf"/_legislation-documents/lz/c/{re.escape(self.folder)}/([^/]+)/([^/]+)$", unquote(a.get("href") or ""))
            if found and found[1] not in self.links:
                self.links[found[1]] = ""
            if found and found[2].endswith(".rtf"):
                self.links[found[1]] = f"{FILES}/{self.folder}/{found[1]}/{found[2]}"
        if not self.links:
            if doc is None or "Title Error" in text:
                die(f"{HOST} has no {self.number}. Find the number with `fazan search --in {self.code} WORDS`", EXIT_NOT_FOUND, tool=TOOL)
            die(f"{HOST} gave a page for {self.number} without any version: look at {address}", EXIT_UPSTREAM, tool=TOOL)
        spans = [(_law.dates_in(a), _law.dates_in(b)) for a, b in re.findall(rf"\((?:Historical )?({_LONG}) - ({_LONG})(?:, Authorised)?\)", text)]
        by_end = {b[0]: a[0] for a, b in spans if len(a) == len(b) == 1}
        self.title = next((" ".join(h.text_content().split()) for h in doc.iter("h1", "h2") if re.search(r"\b\d{4}\b", h.text_content())), "")
        ceased = re.search(r"\s*\[(?:ceased|expired|repealed|revoked)\]$", self.title, re.I)
        self.title = self.title[: ceased.start()] if ceased else self.title
        self.asleep = "This legislation has not come into operation" in text
        for name in self.links:
            if name != "current":
                end = _day(".".join(reversed(name.split("_")[0].split("."))))
                if end not in by_end:
                    die(f"{HOST} lists a version of {self.number} to {_iso(end)} without its first day: look at {address}", EXIT_UPSTREAM, tool=TOOL)
                rows.append((by_end[end], end, name))
        self.folders = {start: name for start, _, name in rows}
        self.versions = sorted((Version(start, _next(end)) for start, end, _ in rows), key=lambda v: v.start)
        if "current" in self.links and not self.asleep:
            start = self.versions[-1].end if self.versions else self._first()
            self.versions.append(Version(start, ""))
            self.folders[start] = "current"
        elif ceased and self.versions:
            self.ended = self.versions[-1].end
        if ceased and (told := re.search(rf"\b((?:Repealed|Revoked|Expired|Ceased)\b[^.]*? {_DATE}(?: (?:by|under) .{{5,160}}?\d{{4}})?)", text)):
            self.ender = f"the site says: {told[1]}"

    def _first(self) -> str:
        """The first day of a law that has one version only: its file says it."""
        self.folders = {"": "current"}
        file = self._load("")
        if not isinstance(file, File) or len(file.span) != 1:
            die(f"{HOST} does not say since when its only version of {self.number} has been in force: look at {self.page()}", EXIT_UPSTREAM, tool=TOOL)
        self.files[file.span[0]] = file
        return file.span[0]

    @property
    def year(self) -> str:
        return found[0] if (found := re.search(r"\d{4}$", self.number)) else self.versions[0].start[:4]

    def page(self, version: Version | None = None) -> str:
        return f"{SITE}/lz?path=/c/{self.folder}"

    def _load(self, start: str) -> File | str:
        address = self.links[self.folders[start]]
        if not address:
            return "the site has that version only as a PDF, which is not read here"
        status, body, headers, address = fetch(address, every=EVERY)
        file = File(address, body, headers.get(RETRIEVED_AT, now_iso())) if status == 200 and body.startswith(b"{\\rtf") else None
        if file is None or not file.units or not file.laws:
            die(f"{HOST} gave no usable text at {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        file.facts["first.valid.date"] = _iso(start) if start else ""
        return file

    def file(self, version: Version) -> File | str:
        if version.start not in self.files:
            read = self._load(version.start)
            if isinstance(read, File) and (read.span[:1] != (version.start,) or version.end and _next(read.span[-1]) != version.end):
                read = "the file of the site says that it is of other days"
            self.files[version.start] = read
        return self.files[version.start]

    @cached_property
    def start(self) -> tuple[str, list[Unit]]:
        return "", []

    def whole(self, day: str, units: tuple[Unit, ...] = (Unit("act", "The whole act", ""),)) -> Wording | tuple[Version, File]:
        if self.asleep:
            return self._bare(units, "not_yet_in_force", "NOT YET IN FORCE on this date: the site says that nothing of the act has come into operation")
        return super().whole(day, units)

    def held(self, units: tuple[Unit, ...], day: str, version: Version) -> Wording:
        """The site prints sections that have not started like all others, so the history has to say that these had."""
        file = self.newest or self.files[version.start]
        law = file.laws[file.own]
        parts = pieces(law.began)
        last = max((d for _, d in parts), default="")
        for u in units:
            if last and last <= day or (fresh := file.fresh(u.key)) and fresh <= day:
                continue
            if not parts:
                if not law.assent or law.assent > _years_before(day, SETTLED):
                    return self._open(units, "the history of the act does not say when it began", version)
                continue
            start = began(parts, u.key)
            if start and start <= day:
                continue
            if start:
                return self._bare(units, "not_yet_in_force", f"NOT YET IN FORCE on this date: the site prints it, and its history says that {'it has not started' if start == NEVER else f'it started on {start}'}", "", version)
            return self._open(units, f"the act began in steps, and the site prints sections that had not started like all others. Its history leaves open whether this one had: {law.began[:400]}", version)
        return Wording("in_force", units, f"text of the act since {version.start}", "", version)

    def rules(self, key: str, makers: list[str], new: bool) -> tuple[Rules, dict[str, bool]]:
        out, gaps, covered = own_rules(self, key, makers, new)
        file = self.newest or (self.read[-1] if self.read else None)
        if file is None:
            return out, gaps | ({f"the history of the act could not be read, which reprints the rules on older cases: look at {self.page()}": True} if self.versions else {})
        for maker in makers:
            title = file.laws[maker].title if maker in file.laws else ""
            named = f"Act or regulations {maker.replace('-', ' ').replace('no', 'No')}" + (f" ({title})" if title else "")
            aimed = [u for u in file.reprinted if maker in u.above]
            fit, rest = _choose(aimed, key)
            told = "its rules on older cases stand in the act itself" if maker in covered else "the site reprints no rule of it on older cases for this provision"
            out[f"{self.code}/{maker}"] = (title or named, [_passage(u, key) for u in fit] or [f"{OUR_NOTE}{told}"], len(fit))
            if rest:
                gaps[f"{named} has more rules on older cases, not printed here: {'; '.join(f'{u.label} ({u.title})' for u in rest[:10])}. See whether one is about your case: they stand at the end of the act at {self.page()}"] = False
            elif not aimed and maker not in covered:
                gaps[f"{named} changed this provision, and the end of the act, where the site reprints rules on older cases, has none of it. Look at that act as it was made"] = False
        if loose := [u for u in file.rules() if not u.above and u.key != key and not new]:
            gaps[f"the act has provisions on older cases of its own that name no law which changed it: {'; '.join(f'{u.label} ({u.title})' for u in loose[:8])}. See whether one is about your case"] = False
        if stray := [u for u in file.reprinted if not u.above]:
            gaps[f"the site reprints rules on older cases without a law that it names as a change: {'; '.join(u.label for u in stray[:8])}. See whether one is about your case"] = False
        return out, gaps


def _next(day: str) -> str:
    return (date.fromisoformat(_iso(day)) + timedelta(days=1)).strftime("%Y%m%d")


# ---------------- search ----------------


def search(code: str, asked: list[str], limit: int) -> list[dict[str, str]]:
    """Laws by the words of their titles, from the lists that the site keeps by first letter. Its own search refuses programs."""
    letters = list(dict.fromkeys(w[0].upper() for w in asked if w[0].isascii() and w[0].isalpha() and w.lower() not in ("and", "or", "not", "the", "of")))
    wanted = {_slug(w) for w in asked} - {"and", "or", "not", "the", "of"}
    out: list[tuple[bool, bool, int, dict[str, str]]] = []
    looked = []
    for letter in letters[:MAX_LETTERS]:
        looked.append(letter)
        for path, kind in (("acts", "act"), ("regulations-and-rules", "")):
            more = {"meta_resourceClass": kind} if kind else {}
            status, body, headers, address = fetch(f"{SITE}/legislation/{path}/consolidated", every=EVERY, collection="sagov~sp-legsa-search", **more, meta_resourceVersionType="consolidated", meta_resourceTitleAZ=letter)
            doc = _law._html_doc(body, headers) if status == 200 else None
            rows = doc.xpath("//a[contains(@title, '/lz?path=/c/')]") if doc is not None else []
            if doc is None or not rows and "resourceTitleAZ" not in body.decode("utf-8", "replace"):
                die(f"{HOST} gave no usable answer for {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
            for a in rows:
                where = unquote(a.get("title")).partition("path=/c/")[2]
                title = " ".join(a.text_content().split())
                if not re.match(r"[ar]/", where) or not wanted <= set(_slug(title.replace("'", "").replace("’", "")).split("-")):
                    continue
                over = "Ceased" in (a.getparent().text_content() or "").replace(title, "")
                number = f"{where[0]}/{_slug(where[2:]).replace('.', '-').replace('--', '-')}"
                out.append((over, where[0] != "a", len(title), {"id": f"au-sa/{number}", "title": title + (" (not in force: ceased)" if over else ""), "citation_url": f"{SITE}/lz?path=/c/{number}"}))
        if out:
            break
    if not out:
        die(f"No law of South Australia whose title begins with {' or '.join(letters[:MAX_LETTERS]) or 'one of these letters'} has all of these words. Write the first word of the title too: the lists of the site go by first letter, and its own search refuses programs. Federal law: `fazan search --in au`", EXIT_NOT_FOUND, tool=TOOL)
    if len(letters) > len(looked):
        info(f"only titles that begin with {' or '.join(looked)} were looked at", tool=TOOL)
    return [row for *_, row in sorted(out, key=lambda r: (*r[:3], r[3]["title"]))]

