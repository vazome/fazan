"""Finnish law from Finlex, the database of the Ministry of Justice: `fazan law fi search|text|applicable`.

Finlex keeps a version of an act for each act that changed it, for most acts from about 2015 on. The version of a day is the one made
by the newest changing act that had begun. Changes in it that had not begun yet are told apart by the notes in the text (`fazan/finlex.py`).
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import re
from typing import Any, Iterable

from lxml import etree

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.finlex import Amendment, Document, Provision, _key, day_of, flat, number, start_days, written
from fazan.passages import RULES, SECTION, heading, note

TOOL = "law"
API = "https://opendata.finlex.fi/finlex/avoindata/v1/akn/fi/act/"
SITE = "https://www.finlex.fi/fi/lainsaadanto/"
NOTE = note("Finlex")
PAGE = 10  # rows of one answer to a search: Finlex allows no more
MAX_PAGES, MAX_NEW = 3, 5  # pages of one list, and amending acts opened to see whether the text lacks them
NO_WORDS = "[no words on this date]"
_OWN_START = re.compile(r"voimaantulo|siirtymä|soveltaminen (?:ennen|aikaisemp)", re.I)


# ---------------- questions to Finlex ----------------


def _get(path: str, params: dict[str, Any] | None = None) -> tuple[bytes, str, str] | None:
    """(answer, address, when it came). None: Finlex has nothing under this address."""
    status, body, headers, url = cached_get(API + path, params=params, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL)
    if status == 404:
        return None
    if status != 200:
        die(f"Finlex answered HTTP {status} for {url}; try again later. This does not say that the law does not exist", EXIT_UPSTREAM, tool=TOOL)
    return body, url, headers[RETRIEVED_AT]


def _document(path: str) -> Document | None:
    if (answer := _get(path)) is None:
        return None
    body, url, retrieved = answer
    try:
        doc = Document(body, url, retrieved)
    except etree.XMLSyntaxError:
        doc = None
    asked = "/".join(path.split("/")[1:3])
    if doc is None or not doc.usable or doc.act != asked:
        die(f"Finlex gave no usable text for {url}: the page is broken or not the one asked for; try again later", EXIT_UPSTREAM, tool=TOOL)
    return doc


def _listed(kind: str, params: dict[str, Any]) -> list[str]:
    """The addresses on one page of a list, such as 2001/55/fin@20190127."""
    answer = _get(f"{kind}/list", {"format": "json", "limit": PAGE, **params})
    try:
        return [re.fullmatch(rf".*/act/{kind}/(\d+/[\d-]+/\w+@\w*)", row["akn_uri"])[1] for row in json.loads(answer[0])]
    except (TypeError, ValueError, KeyError):
        die("Finlex answered with a list that cannot be read; try again later", EXIT_UPSTREAM, tool=TOOL)


# ---------------- a wording on a day ----------------


@dataclass(frozen=True)
class Wording:
    state: str
    printed: str
    plain: str
    provision: Provision | None = None
    doc: Document | None = None
    doubts: tuple[str, ...] = ()
    lacks: tuple[str, ...] = ()  # those of the doubts that say that these words can lack a change that had begun
    unread: str = ""  # why the words of this day are not known


@dataclass
class Act:
    """An act with the versions that were asked for. Each is fetched once."""

    latest: Document
    versions: dict[int, Document] = field(default_factory=dict)
    _read: dict[tuple[int, str], list[Provision]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.id = f"fi/{self.latest.act}"
        self.own = number(*self.latest.act.split("/"))
        self.amendments: dict[int, Amendment] = self.latest.amendments
        self.versions[self.latest.num] = self.latest
        self.start, self.end, self.said = self.latest.force
        numbers = [_key(p.number) for p in self.latest.provisions(_law._today8(), self.amendments) if p.kind == "section"]
        self.by_chapter = len(set(numbers)) < len(numbers)

    @property
    def page(self) -> str:
        return SITE + self.latest.act

    def status(self, day: str) -> tuple[str, str]:
        if self.latest.issued and day < self.latest.issued:
            return "not_published", "NOT YET IN FORCE on this date: the act was not passed yet"
        if self.start and day < self.start:
            return "not_yet_in_force", f"NOT YET IN FORCE on this date: the act starts {self.start}"
        if self.end and day > self.end:
            return "not_in_force", f"NOT IN FORCE on this date: the last day of the act was {self.end}"
        if self.latest.over and not self.end:
            return "unknown", "CHECK: the act is no longer in force, and Finlex does not say since when"
        return ("in_force", "") if self.start else ("unknown", "CHECK: Finlex gives no day for the entry into force of the act")

    def needed(self, day: str) -> int:
        """The version that holds every change begun by the day: a later one was made by an act that had not begun."""
        return max((a.num for a in self.amendments.values() if a.days and a.days[0] <= day), default=self.own)

    def version(self, num: int) -> Document:
        """The version of this number, or the first one after it that Finlex offers."""
        if num >= self.latest.num:
            return self.latest
        if num not in self.versions:
            doc = _document(f"statute-consolidated/{self.latest.act}/fin@{num}")
            if doc is None:
                year, no = self.latest.act.split("/")
                after = f"/akn/fi/act/statute-consolidated/{self.latest.act}/fin@{num - 1}"
                rows = _listed("statute-consolidated", {"startYear": year, "endYear": year, "documentNumber": no, "lastSeen": after})
                found = sorted(int(m[1]) for r in rows if (m := re.fullmatch(rf"{self.latest.act}/fin@(\d{{8}})", r)) and int(m[1]) >= num)
                if not found:
                    die(f"Finlex lists no version of {self.id} from {written(num)} on, though it has a newer one; try again later", EXIT_UPSTREAM, tool=TOOL)
                doc = self.versions.get(found[0]) or _document(f"statute-consolidated/{self.latest.act}/fin@{found[0]}")
                if doc is None:
                    die(f"Finlex lists a version {found[0]} of {self.id} and does not give it; try again later", EXIT_UPSTREAM, tool=TOOL)
            self.versions[num] = self.versions[doc.num] = doc
        return self.versions[num]

    def provisions(self, doc: Document, day: str) -> list[Provision]:
        if (doc.num, day) not in self._read:
            self._read[doc.num, day] = doc.provisions(day, self.amendments)
        return self._read[doc.num, day]

    def label(self, p: Provision) -> str:
        return p.label(self.by_chapter)

    def find(self, article: str, days: Iterable[str]) -> Provision:
        """The provision a person means, in the newest version or in one of the days."""
        wanted = _asked(article)
        for day in sorted(set(days), reverse=True):
            doc = self.latest if day == _law._today8() or self.status(day)[0] != "in_force" else self.version(self.needed(day))
            found = {p.id: p for p in self.provisions(doc, day) if _is(p, wanted)}
            if len(found) > 1:
                names = [f'"{p.chapter}:{p.number}"' if p.kind == "section" else p.id for p in found.values()]
                die(f"{self.id} has {len(found)} provisions with the number {article}, one in each chapter: write the chapter too, {', '.join(names[:12])}", EXIT_USAGE, tool=TOOL)
            if found:
                return next(iter(found.values()))
        gone = [p for p in self.provisions(self.latest, _law._today8()) if p.kind == "chapter"]
        hint = f". Repealed chapters stand there without their sections ({', '.join(p.chapter for p in gone)}): for one of them name a day on which it was in force" if gone else ""
        die(f"{self.id} has no {article!r} in the versions read: look at {self.page}{hint}", EXIT_NOT_FOUND, tool=TOOL)

    def wording(self, wanted: Provision, day: str) -> Wording:
        state, mark = self.status(day)
        name = f"{wanted.id} — {self.label(wanted)}"
        if state in ("not_published", "not_yet_in_force", "not_in_force"):
            return Wording(state, f"{heading(name, [mark])}\n{NO_WORDS}", state)
        num = self.needed(day)
        doc = self.version(num)
        for _ in range(2):
            p = next((p for p in self.provisions(doc, day) if p.id == wanted.id), None)
            if p is None or not p.begun:
                return self._absent(wanted, p, doc, day, name)
            if not p.late:
                break
            # The text of this version is already the later one, and no note keeps the older words: they stand in the version before.
            before = max((n for n in (self.own, *self.amendments) if n < min(p.late)), default=self.own)
            older = self.version(before)
            if older.num >= min(p.late) or any(n > before and n not in p.late for n in p.writers):
                break
            doc = older
        return self.read(p, doc, day)

    def _absent(self, wanted: Provision, p: Provision | None, doc: Document, day: str, name: str) -> Wording:
        parts = self.provisions(doc, day)
        gone = next((c for c in parts if c.kind in ("chapter", "part") and wanted.id.startswith(c.id + "__")), None)
        newest = p or next((x for x in self.provisions(self.latest, _law._today8()) if x.id == wanted.id), None)
        starts = min((self.amendments[n].days[-1] for n in (newest.writers if newest else ()) if n in self.amendments and self.amendments[n].days and self.amendments[n].days[-1] > day), default="")
        if gone:
            state, mark = "not_in_force", f"NOT IN FORCE on this date: repealed{f' from {gone.starts}' if gone.starts else ''}"
        elif starts:
            state, mark = "not_yet_in_force", f"NOT YET IN FORCE on this date: starts {starts}"
        else:
            state, mark = "not_in_force", "NOT IN FORCE on this date: the act has no such provision in the version of this date"
        return Wording(state, "\n".join([heading(name, [mark]), NO_WORDS, "", *(f"{NOTE}{n}" for n in (gone.notes if gone else ()))]).rstrip(), state, None, doc)

    def _lost(self, p: Provision, doc: Document, day: str) -> str:
        """Why the version read cannot show the words of the day, or ""."""
        if p.late:
            return f"act {written(min(p.late))} wrote a part of the words that Finlex prints, and it had not begun"
        need = self.needed(day)
        for a in self.amendments.values():
            # A version made later than the one asked for lacks what was replaced since, and a passing change is taken out without a trace.
            replaced = need < a.num <= doc.num and a.num not in p.settled
            passing = a.num <= doc.num and a.ends and a.days and a.days[0] <= day <= a.ends and a.num not in p.writers | p.settled and doc.num != need
            if (replaced or passing) and (says := a.touches(p)) is not False:
                return f"the oldest version that Finlex offers from then on was made by act {written(doc.num)}, and act {written(a.num)} {'changed this provision' if says else 'can have changed this provision'}: {a.says or 'the list of changes does not say which provisions it changed'}"
        return ""

    def _doubts(self, p: Provision, doc: Document, day: str) -> tuple[list[str], list[str]]:
        """(what stands against taking these words for the law of the day, what says that they can lack a change that had begun)."""
        out, lacks = list(p.doubts), []
        if any(day_of(d) > day for d in re.findall(r"\d{1,2}\.\d{1,2}\.\d{4}", self.said)):
            out.append(f"parts of the act started later than the act: {self.said}")
        # The editors put right later what they had left out of a version: the newest text shows it.
        # Words that held for a time only are no longer in it, so then there is nothing to compare.
        passing = any(a.ends and a.ends >= day for a in self.amendments.values() if a.num in p.writers | p.settled)
        newest = next((x for x in self.provisions(self.latest, day) if x.id == p.id and x.begun), None) if doc is not self.latest and not passing else None
        if newest and not newest.late:
            if "".join(newest.lines).replace(" ", "") != "".join(p.lines).replace(" ", ""):
                lacks.append(f"the newest version of Finlex prints other words for this date: compare the two, {self.latest.url}")
        elif newest:
            for num in sorted(newest.writers - newest.repealers - p.writers - p.settled):
                if num <= doc.num and num in self.amendments and self.amendments[num].begun(day):
                    lacks.append(f"the newest version of Finlex holds a change by act {written(num)}, which had begun, and the version of this date does not: compare the two, {self.latest.url}")
        for a in self.amendments.values():
            if a.num in p.writers | p.settled or a.touches(p) is not True:
                continue
            if a.ends and a.days and a.days[0] <= day <= a.ends:
                lacks.append(f"act {written(a.num)} changed this provision for a time, until {a.ends}, and no mark in the text shows it: {a.says}")
            elif a.days and a.begun(day) is None:
                out.append(f"act {written(a.num)} changed this provision, and its parts started on several days ({', '.join(a.days)}): {a.says}")
            elif not a.days and a.num // 10000 >= int(day[:4]) - 2:
                out.append(f"Finlex gives no day for the start of act {written(a.num)}, which changes this provision: {a.says}")
        return list(dict.fromkeys(out)), list(dict.fromkeys(lacks))

    def read(self, p: Provision, doc: Document, day: str) -> Wording:
        """A provision of one version as it is saved."""
        name = f"{p.id} — {self.label(p)}"
        if why := self._lost(p, doc, day):
            missing = f"[the words of {_law._iso_date(day)} could not be read]"
            return Wording("unknown", f"{heading(name, ['CHECK: the words of this date could not be read, see the open point'])}\n{missing}", "unknown", p, doc, unread=f"the words of {_law._iso_date(day)} are not known: {why}. Look at {self.page}")
        state, act_mark = self.status(day)
        open_, lacks = self._doubts(p, doc, day)
        doubts = [*open_, *lacks]
        begun = [a.days[-1] for a in self.amendments.values() if a.touches(p) and a.begun(day) and not (a.ends and a.ends < day)]
        since = max([p.starts, *begun, self.start])
        if p.repealed:
            state = "not_in_force" if state == "in_force" else state
            held = any("on kumottu" in n for n in p.notes)
            marks = [f"NOT IN FORCE on this date: repealed{f' from {p.starts}' if p.starts else ''}" if held else "NOT IN FORCE on this date: Finlex prints no words, see the notes"]
        else:
            marks = [f"in force since {since}" if since else "in force since unknown"]
        marks = [m for m in (act_mark, *(f"CHECK: {d.replace(';', ',')}" for d in doubts), *marks) if m]
        lines = [NO_WORDS] if p.repealed else list(p.lines)
        printed = "\n".join([heading(f"{name}{f': {p.title}' if p.title else ''}", marks), *lines, "", *(f"{NOTE}{n}" for n in p.notes)]).rstrip()
        return Wording(state, printed, "\n".join((state, "" if p.repealed else p.title, *lines)), p, doc, tuple(doubts), tuple(lacks))


def _asked(article: str) -> tuple[str, str, str]:
    """(kind, chapter, number) of "7:2", "7 luku 2 a §", "7 luvun 2 §:n 1 momentti", "liite 1", or a name such as chp_7__sec_2."""
    text = " ".join(article.replace("#", " ").split())
    if re.fullmatch(r"(?:part_\w+?__)?(?:chp_\w+?__)?sec_\w+|attachment_\w+", text):
        return "id", "", text
    if annex := re.fullmatch(r"liit(?:e|teen)\b\s*([\w.]*)", text, re.I):
        return "attachment", "", annex[1].strip(".")
    no = r"\d+ ?(?:[a-zåäö]\b)?"
    found = re.fullmatch(rf"(?:({no})\s*(?::|luku|luvun)\s*)?({no})(?:\s*§.*)?", text, re.I)
    if not found:
        die(f"{article!r} is not a provision: write 30, \"2 a\", 7:2 (chapter 7, section 2) or \"liite 1\"", EXIT_USAGE, tool=TOOL)
    return "section", (found[1] or "").strip(), found[2].strip()


def _is(p: Provision, wanted: tuple[str, str, str]) -> bool:
    kind, chapter, no = wanted
    if kind == "id":
        return p.id == no
    return p.kind == kind and _key(p.number) == _key(no) and (not chapter or _key(p.chapter) == _key(chapter))


# ---------------- changes the text does not hold ----------------


def _stem(title: str) -> str:
    """The part of a title that stays the same in the titles of the acts that change it: työsopimuslaki, "työsopimuslain muuttamisesta"."""
    rest = re.sub(r"^(?:Laki|Asetus|(?:Valtioneuvoston|Tasavallan presidentin|[^\W\d_]+ministeriön) (?:asetus|päätös))\s+(?=\w)", "", title, flags=re.I)
    if rest != title:
        return rest.rstrip(".")
    return re.sub(r"(?<=la)ki$|(?<=\w{4})\w$", "", title.rstrip("."))


def _pending(act: Act, wanted: Provision | None, day: str) -> tuple[list[str] | None, list[str]]:
    """(changes begun by the day that the newest text does not hold, those that begin later). None: it could not be found out.

    Finlex works the acts in by their number, so only acts published after the newest one worked in are looked for, by their title,
    and each is opened to see which act it changes and when."""
    rows: list[str] = []
    ask = {"langAndVersion": "fin@", "startYear": act.latest.num // 10000, "titleContains": _stem(act.latest.title)}
    for _ in range(MAX_PAGES):
        page = _listed("statute", ask | ({"lastSeen": f"/akn/fi/act/statute/{rows[-1]}"} if rows else {}))
        rows += page
        if len(page) < PAGE:
            break
    else:
        return None, []
    new = [r for r in rows if number(*r.split("/")[:2]) > act.latest.num and number(*r.split("/")[:2]) not in act.amendments]
    if len(new) > MAX_NEW:
        return None, []
    missing, later = [], []
    for row in new:
        doc = _document(f"statute/{row}")
        if doc is None:
            die(f"Finlex lists the act {row} and does not give it; try again later", EXIT_UPSTREAM, tool=TOOL)
        if not any(re.fullmatch(rf"/akn/fi/act/statute(?:-consolidated)?/{act.latest.act.partition('-')[0]}(?:-\d+)?", e.get("href") or "") for e in doc.root.iter("{*}affectedDocument")):
            continue
        num = number(*doc.act.split("/"))
        says = " ".join(flat(e) for e in doc.root.iterfind(".//{*}preamble//{*}block"))
        if wanted and Amendment(num, (), says=says).touches(wanted) is False:
            continue
        days = start_days(flat(p) for e in doc.root.iter("{*}hcontainer") if (e.get("eId") or "").startswith("entryIntoForce") for p in e.iter("{*}p"))
        told = f"act {written(num)}, {doc.title} (fi/{doc.act})"
        if days and days[0] > day:
            later.append(f"{told}, from {_law._iso_date(days[0])}")
        else:
            missing.append(f"{told}, {f'from {_law._iso_date(days[0])}' if days else 'which gives no day for its start'}")
    return missing, later


# ---------------- rules ----------------


def _rules(act: Act, seen: list[Provision], wanted: Provision, first: str, last: str) -> tuple[list[tuple[str, str, list[str]]], dict[str, bool]]:
    """([(act, its title, its rules as they are saved)], what could not be read), newest first."""
    recent = str(int(first) - applicable.RECENT)
    gaps: dict[str, bool] = {}
    out: list[tuple[str, str, list[str]]] = []
    if act.start > recent:
        own = [p for p in act.provisions(act.latest, _law._today8()) if p.kind == "section" and p.id != wanted.id and not p.repealed and (_OWN_START.search(p.title) or re.match(r"Tämä (?:laki|asetus) tulee voimaan", " ".join(p.lines)))]
        if own:
            out.append((act.id, act.latest.title, ["\n".join([heading(f"{p.id} — {act.label(p)}{f': {p.title}' if p.title else ''}", []), *p.lines]) for p in own]))
        else:
            gaps[f"no provision on the start of the act itself was found in it: look at {act.page}"] = False
    writers = {n for p in seen for n in p.writers | p.settled}
    chosen = {a.num for a in act.amendments.values() if (a.num in writers or a.touches(wanted)) and (not a.days or recent < a.days[-1] and a.days[0] <= last)}
    named = {written(n) for n in chosen}
    chosen |= {a.num for a in act.amendments.values() for m in re.findall(r"(\d+/\d{4}) voimaantulosäännö", a.says) if m in named}  # it moved the days of another one
    for num in sorted(chosen, reverse=True):
        name, lines, notes = act.latest.entry(num)
        if not lines:
            begun = act.amendments[num].days if num in act.amendments else ()
            gaps[f"what act {written(num)}, which changed this provision, says on its start is not printed in the text: read it at {SITE}saadoskokoelma/{num // 10000}/{num % 10000}"] = not begun or begun[-1] > first
            continue
        out.append((f"fi/{num // 10000}/{num % 10000}", f"act {written(num)}", ["\n".join([heading(f"entryIntoForce_{num} — L {name}", []), *lines, "", *(f"{NOTE}{n}" for n in notes)]).rstrip()]))
    return out, gaps


# ---------------- commands ----------------


def _found(params: dict[str, Any], words: list[str]) -> list[dict[str, str]]:
    """Acts whose title holds a string and all these words. The newest version of each comes with its text: the list alone names no titles."""
    rows: list[dict[str, str]] = []
    for _ in range(MAX_PAGES):
        answer = _get("statute-consolidated", {"limit": PAGE, "langAndVersion": "fin@latest", **params})
        try:
            root = etree.fromstring(answer[0], etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
        except (TypeError, etree.XMLSyntaxError):
            root = None
        if root is None or etree.QName(root).localname != "AknXmlList":
            die("Finlex answered the search with a page that cannot be read; try again later", EXIT_UPSTREAM, tool=TOOL)
        docs = [Document(b"", root=e) for e in root.iter("{*}akomaNtoso")]
        rows += [{"id": f"fi/{d.act}", "title": d.title, "citation_url": SITE + d.act} for d in docs if d.usable and all(w in d.title.casefold() for w in words)]
        if len(docs) < PAGE:
            return rows
        last = docs[-1]
        params = params | {"lastSeen": next(e.get("value") for e in last.root.iterfind(".//{*}FRBRExpression/{*}FRBRuri"))}
    info(f"the search found more laws than were read ({MAX_PAGES * PAGE}): add words of the title when the law is missing", tool=TOOL)
    return rows


def find_laws(query: str) -> list[dict[str, str]]:
    """Laws by the words of their Finnish title: acts in force first, then everything Finlex holds."""
    phrase = " ".join(query.split())
    words = [w.casefold() for w in re.findall(r"[\w-]+", phrase)]
    stems = [w[:-2] if len(w) > 6 else w for w in words]  # the endings change in a title: vuokraus, vuokrauksesta
    if not words:
        return []
    in_force = {"typeStatute": "act", "isInForce": "true"}
    rows: list[dict[str, str]] = []
    for text in dict.fromkeys((phrase, max(words, key=len), max(stems, key=len))):
        rows = _found({**in_force, "startYear": 1980, "titleContains": text}, stems) or _found({**in_force, "endYear": 1979, "titleContains": text}, stems) or _found({"titleContains": text}, stems)
        if rows:
            break

    def rank(r: dict[str, str]) -> tuple[Any, ...]:
        title = r["title"].casefold()
        return title != phrase.casefold(), bool(re.search(r"\b(?:muuttami|kumoami|voimaanpano|soveltami|täytäntöönpano|voimaantulo)\w*", title)), not re.match(r"laki\b|[\w-]+(?:laki|kaari)\b|suomen perustuslaki", title), len(title)

    return sorted({r["id"]: r for r in rows}.values(), key=rank)


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"No Finnish act has {a.query!r} in its title. Search in Finnish, with the form of the word that stands in the title", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def _request(a: argparse.Namespace) -> tuple[Act, str]:
    found = recognise(a.id)
    if found is None or found.source != "fi":
        die(f"{a.id!r} is not a Finnish act: write fi/, the year and the number, such as fi/2001/55 for act 55/2001, or its address on finlex.fi. Find it with `fazan search --in fi WORDS`", EXIT_USAGE, tool=TOOL)
    said = a.article or found.provision
    if said:
        _asked(said)  # a provision that cannot be read stops before anything is fetched
    number_ = found.id.removeprefix("fi/")
    doc = _document(f"statute-consolidated/{number_}/fin@latest")
    if doc is None:
        hint = ". In old years several acts share a number, and Finlex adds one to it: fi/1889/39-001" if int(number_[:4]) < 1950 and "-" not in number_ else ""
        die(f"Finlex has no consolidated text of {found.id}{hint}. An act that only changes others stands at {SITE}saadoskokoelma/{number_} as it was published", EXIT_NOT_FOUND, tool=TOOL)
    return Act(doc), said


def cmd_text(a: argparse.Namespace) -> None:
    act, article = _request(a)
    day, today = _law._check_date8(a.as_of, "--as-of") or _law._today8(), _law._today8()
    state, mark = act.status(day)
    if state in ("not_published", "not_yet_in_force", "not_in_force"):
        die(f"{act.id} was not in force on {_law._iso_date(day)}: {mark.partition(': ')[2]}. For its words name a day on which it was", EXIT_NOT_FOUND, tool=TOOL)
    wanted = act.find(article, [today, day]) if article else None
    if wanted:
        found = [act.wording(wanted, day)]
    else:
        doc = act.version(act.needed(day))
        parts = [p for p in act.provisions(doc, day) if p.begun and p.kind in ("section", "attachment")]
        found = [act.read(p, doc, day) for p in parts]
        found += [Wording("not_in_force", "\n".join([heading(f"{p.id} — {p.chapter or p.part} {'luku' if p.kind == 'chapter' else 'osa'}", ["NOT IN FORCE on this date: repealed"]), NO_WORDS, *(f"{NOTE}{n}" for n in p.notes)]), "", None, doc) for p in act.provisions(doc, day) if p.kind in ("chapter", "part")]
        if not parts:
            die(f"Finlex has no text of {act.id} that can be read: look at {act.page}", EXIT_NOT_FOUND, tool=TOOL)
    if wanted and found[0].unread:
        die(f"{act.id}: {found[0].unread}. This does not say that the provision was not in force", EXIT_UPSTREAM, tool=TOOL)
    missing, later = _pending(act, wanted, day)
    label = act.label(wanted) if wanted else ""
    gaps = [f"{f'{act.label(w.provision)}: ' if w.provision and not wanted else ''}{d}" for w in found for d in (*w.doubts, *([w.unread] if w.unread else []))]
    if not wanted and len(gaps) > 3:  # each heading says it
        gaps = [f"{len(gaps)} open points: look for CHECK in the headings"]
    if missing is None:
        gaps.append("it could not be found out whether the text lacks a change: Finlex lists too many newer acts with these words in the title")
    if wanted:
        state = found[0].state
    for told in (*(f"NOT IN THIS TEXT: {m}" for m in missing or []), *gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {act.id}: {told}", tool=TOOL)
    doc = found[0].doc or act.latest
    head = [f"# {act.latest.title}{f', {label}' if label else ''}", "", f"- **Act:** `{act.id}`", f"- **Citation URL:** {act.page}", f"- **Text of:** {_law._iso_date(day)}, in Finnish, from the version made by act {written(doc.num)}", f"- **Source:** {_law.CREDITS['fi']}"]
    head += [f"- **WARNING, not in this text:** {m}" for m in missing or []] + [f"- **WARNING:** {g}" for g in gaps] + [f"- **Later:** {x}" for x in later] + [f"- **Note on the act:** {n}" for n in act.latest.said_of_act]
    write_artifact(
        a.out,
        safe_filename(f"{act.id}{f'_{label}' if label else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(w.printed for w in found)]) + "\n",
        kind="law",
        source_url=doc.url,
        retrieved_at=doc.retrieved,
        source_bytes=doc.body,
        citation_url=act.page,
        version_or_as_of=day,
        extra={"id": act.id, "jurisdiction": "fi", "official": True, "article": label or None, "text_language": "fi", "act_status": state, "gaps": gaps, "unmerged_changes": missing},
    )


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    act, article = _request(a)
    if not article:
        die(f"which provision? For example `fazan compare {act.id} 1` or `fazan compare {act.id} 2:1` (chapter 2, section 1)", EXIT_USAGE, tool=TOOL)
    wanted = act.find(article, days.values())
    label = act.label(wanted)
    found = {day: act.wording(wanted, day) for day in sorted(set(days.values()))}
    first, last = min(found), max(found)
    names = {day: [n for n, d in days.items() if d == day] for day in found}

    gaps: dict[str, bool] = {}
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
        if w.unread:
            gaps[w.unread] = True
        gaps |= {f"on {_law._iso_date(day)}: {doubt}": doubt in w.lacks for doubt in w.doubts}
        if w.state == "unknown" and not w.unread:
            gaps[f"on {_law._iso_date(day)}: {act.status(day)[1].removeprefix('CHECK: ')}"] = False
    body = [line for words, same in by_words.items() for line in (*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", words, "")]

    missing, later = _pending(act, wanted, last)
    if missing is None:
        gaps["it could not be found out whether the text lacks a change: Finlex lists too many newer acts with these words in the title"] = True
    # Such a text is not the law of the last date, however equal the words are: True, which makes the comparison incomplete.
    gaps |= {f"this change is not in the text yet: {m}. The words printed are not the law from then on: read the change itself": True for m in missing or []}
    notes = [f"this provision changes again: {x}" for x in later]
    notes += [f"this provision changes again from {_law._iso_date(a_.days[0])}: act {written(a_.num)}, {a_.says}" for a_ in act.amendments.values() if a_.days and a_.days[0] > last and a_.touches(wanted)]
    notes += [f"on the act as a whole Finlex notes: {n}" for n in act.latest.said_of_act]
    if any(w.doc and w.doc.num > act.needed(day) for day, w in found.items() if not w.unread):
        notes.append("for some of these dates Finlex offers no version of its own. The words come from the next one after it: no mark in it and no entry in the list of changes tells of a change to this provision in between")
    notes.append("Finnish text. The Swedish one is equally valid and is not compared here")

    seen = [w.provision for w in found.values() if w.provision] + [p for p in act.provisions(act.latest, last) if p.id == wanted.id]
    rules, unread = _rules(act, seen, wanted, first, last)
    gaps |= unread
    said = [line for _, _, held in rules for part in held for line in part.splitlines() if not line.startswith((">", "#"))]
    changed = any(law != act.id for law, _, _ in rules)
    read = [w for w in found.values() if not w.unread]
    return applicable.Comparison(
        act=act.id,
        article=label,
        title=f"{act.latest.title}, {label}",
        body=[*body, RULES, "", *(line for law, title, held in rules for line in (f"## {law}: {title}", "", *(part + "\n" for part in held)))],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({w.plain for w in read}) > 1 or changed and any(first < d for d in applicable.rule_dates("\n".join(said))),
        changing_acts=[{"id": law, "rules": len(held)} for law, _, held in rules],
        gaps=gaps,
        source_url=act.latest.url,
        citation_url=act.page,
        notes=notes,
        recent=[law for law, _, _ in rules],
        own={"text_language": "fi"},
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("fi", help="Finnish law from Finlex: acts and decrees with a consolidated text, in Finnish").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by the words of its Finnish title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day")
    p.add_argument("id", help="fi/2001/55 (fi/, the year and the number of the act), or an address on finlex.fi")
    p.add_argument("--article", help='30, "2 a", 7:2 (chapter 7, section 2), "liite 1"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints what the changing acts say on older cases", comparison)
    p.add_argument("id")
    p.add_argument("--article")
