"""Laws of the canton of Genève: `fazan law ch-ge search|text|applicable`.

SIL Genève gives an act as one page with today's words. The table at its end names every change since the act was made: the articles, the
day of the decision and the first day. So a day is proven when no change of the article started after it; see `one_text`. The table also
says which articles of the act itself started on another day ("autre date d'entrée en vigueur"). What cannot be read in it counts for
every article: too many, never too few.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Iterable
import unicodedata

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die
from fazan.act import recognise
from fazan.ch_cantons import _wanted, covers, key_of
from fazan.one_text import Change, Law, Provision, absent, add_parser as add_commands
from fazan.passages import heading
from fazan.starts import apart

TOOL, CODE = "law", "ch-ge"
SITE = "https://silgeneve.ch/legis/program/books/rsg/"
EVERY = 5.0  # seconds between two requests, as robots.txt of the site asks
LIMITS = (
    "this source has only today's words. Its table tells which articles each act changed and since when. Say in the answer that older wordings were not found here. "
    "Changes so new that the collection does not hold them, federal law, rules of the communes and rulings were not looked for",
)
_IMAGE = "[IMAGE: see the page]"
_RAISED = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_DAY = re.compile(r"(\d\d)\.(\d\d)\.(\d{4})")
_KIND = re.compile(r"\b(n\.\s?t|n|a|d)\.\s*:")
_NUMBER = r"\d+[A-Z]{0,2}(?:bis|ter|quater|quinquies|sexies|septies|octies)?"
_ITEM = re.compile(rf"(?P<first>{_NUMBER})(?:\s*[-–à]\s*(?P<last>{_NUMBER}))?(?P<part>(?:/|\s*\(|\s+\D).*)?")
_ELSEWHERE = re.compile(r"(?:\d+°\s*cons|cons\b|considérant|chap|section|sous-section|titre|partie|livre|paragraphe|intitulé|préambule|note)", re.I)
_ANNEX = re.compile(r"ann(?:exes?|\.)|tableau|tarif", re.I)
_COURT = re.compile(r"\[[^\]]*\]|\((?:Arrêts?|Décisions?)\b(?:[^()]|\([^()]*\))*\)")
# "rectification selon 7C/1, B 2 05 (4/1)" or "remplacement de « a » par « b » : 3/1": the articles come after it. Without any, the words stay, and count for all.
_WHY = re.compile(r"\brectifications? selon \S+, [A-Z] \d+ \d+(?:\.\d+)?(?=\W+\w)|\b(?:rectifications?|dénominations?|remplacements?|selon)\b[^(:;]*(?=[(:]\s*\d)", re.I)
_RULES = re.compile(r"transitoire|entrée en vigueur|droit applicable", re.I)


def _flat(text: str) -> str:
    return " ".join(text.replace("\u2011", "-").split())


def _days(text: str) -> list[str]:
    return ["".join(d[::-1]) for d in _DAY.findall(text)]


@dataclass
class Unit:
    key: str  # 2a, 80–82, "" for what is no article
    pid: str
    label: str
    title: str = ""
    lines: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Row:
    """A line of the table at the end."""

    number: str  # "55", or "a" for a remark
    said: str
    made: str
    starts: str  # "" when it gives no day

    @property
    def name(self) -> str:
        return f"change no. {self.number} of the act, decided on {_law._iso_date(self.made)}"


def items(said: str) -> list[tuple[str, str]]:
    """(kind, what) of a line such as "n. : (d. : 1/2d-e >> 1/2e-f) 1/2d; n.t. : 10/3 phr. 2; a. : 14". The kind is "" where none stands."""
    said = re.sub(r"(?<=\w) \(([a-z-]+)\)", r" \1", _WHY.sub(" ", _COURT.sub(" ", said)))  # "31C (note)": the brackets belong to the number
    marks = list(_KIND.finditer(said))
    out = []
    for n, m in enumerate([None, *marks]):
        words = said[m.end() if m else 0 : marks[n].start() if n < len(marks) else len(said)]
        kind = re.sub(r"\s", "", m[1]) if m else ""
        for part in re.split(r"[,;()]|>>", words):
            if part := part.strip(" .:\u00a0"):
                out.append((kind, part))
    return out or [("", said)]


def touches(what: str, unit: Unit) -> str:
    """Whether an item of the table is about a unit: "whole", "part" or ""."""
    if _ELSEWHERE.match(what):
        return ""
    if _ANNEX.match(what):
        return "part" if not unit.key and unit.pid != "ingress" else ""
    found = _ITEM.fullmatch(what)
    if not found:
        return "part"
    if not unit.key:
        return ""
    first, last = key_of(found["first"]), key_of(found["last"] or "")
    if covers(unit.key, first) or last and (covers(f"{first}–{last}", unit.key) or covers(unit.key, last)):
        return "part" if found["part"] else "whole"
    return ""


class Page:
    """An act of the collection."""

    def __init__(self, doc: Any) -> None:
        self.units: list[Unit] = [Unit("", "ingress", "Ingress")]
        self.rows: list[Row] = []
        self.title = self.number = self.shown = self.begins = self.made = ""
        self.fault = ""
        self.counted = 0
        unit: Unit | None = self.units[0]
        for e in doc.iter("p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "table"):
            if any(a.tag == "table" for a in e.iterancestors()):
                continue
            kind = (e.get("class") or "").lower()
            if e.tag == "table":
                rows = [[_flat(self._words(c)) for c in r if c.tag in ("td", "th")] for r in e.iter("tr")]
                if rows and rows[0] and rows[0][0].startswith("RSG") and "vigueur" in rows[0][-1]:
                    self._table(rows[1:])
                    unit = None
                elif not self.title and len(rows[0]) == 2:
                    self.title, self.number = rows[0]
                elif unit is not None:
                    unit.lines += [" | ".join(filter(None, r)) for r in rows if any(r)]
                continue
            text = _flat(self._words(e))
            if not text:
                continue
            if not self.title:
                if "modifications au" in text and (days := _law.dates_in(text)):
                    self.shown = days[0]
            elif kind == "date" and not self.made:
                self.made = (_law.dates_in(text) or [""])[0]
            elif kind == "vigueur":
                self.begins = (_law.dates_in(text) or [""])[0]
            elif kind == "article" and re.match(r"\[?Art\b", text):
                unit = self._article(text)
            elif re.match(r"(?:chapitre|section|titre|partie|livre|paragraphe)", kind):
                unit = None
            elif kind.startswith("annexe") or re.fullmatch(r"ANNEXES?\b.{0,80}", text):
                unit = self._other(text)
            elif unit is None:
                self._other("Words outside the articles").lines.append(text)
                unit = self.units[-1]
            else:
                unit.lines.append(text)
        self.units = [u for u in self.units if u.lines or u.key]

    def _words(self, e: Any, first: bool = True) -> str:
        """The words of an element, without the numbers that lead to the table. The raised number of a paragraph stays a plain one."""
        out = e.text or ""
        for c in e:
            if isinstance(c.tag, str):
                if c.tag == "a" and re.search(r"#FN\w+$", c.get("href") or ""):
                    pass
                elif c.tag == "img":
                    out += f" {_IMAGE} "
                elif c.tag == "br":
                    out += " "
                else:
                    said = self._words(c, first and not out.strip())
                    out += said.translate(_RAISED) if c.tag == "sup" and said.strip().isdigit() and not (first and not out.strip()) else f"{said} " if c.tag in ("p", "div") else said
            out += c.tail or ""
        return out

    def _other(self, label: str) -> Unit:
        self.counted += 1
        self.units.append(Unit("", f"part-{self.counted}", label[:100]))
        return self.units[-1]

    def _article(self, text: str) -> Unit:
        if text.startswith("["):  # "[Art. 44, 45, 46]": numbers that stand empty
            self.units += [Unit(key_of(n), f"art_{key_of(n)}", f"Art. {n}") for n in re.findall(_NUMBER, text)]
            return self.units[-1]
        found = re.match(rf"Art\.?\s*(?P<number>{_NUMBER}(?:\s*(?:à|et|[-–])\s*{_NUMBER})?)(?![\w/])\s*(?P<title>.*)", text)
        if not found:
            return self._other(text)
        number = re.sub(r"\s*(?:à|et|-|–)\s*", "–", found["number"])
        self.units.append(Unit(key_of(number), f"art_{key_of(number)}", f"Art. {number}", found["title"]))
        return self.units[-1]

    def _table(self, rows: list[list[str]]) -> None:
        number = ""
        for cells in rows:
            if len(cells) < 3 or not cells[0]:
                continue
            said, made, starts = cells[0], _days(cells[-2]), _days(cells[-1])
            if not self.rows and not number and said.startswith(self.number):
                begins = starts[0] if len(starts) == 1 else ""
                self.made = made[0] if made else self.made
                if begins != self.begins:
                    self.fault = "the page gives two different days for the start of the act"
                continue
            if re.match(r"Modifications?\b", said):
                continue
            found = re.match(r"(\d+|[a-z])\s?\.\s+(?=\S)(?!\s*:)", said)
            if found and not _KIND.match(said):
                number, said = found[1], said[found.end() :]
            elif not (_KIND.match(said) or number.isalpha()):
                continue  # a title of literature on the act
            day = made[0] if made else self.rows[-1].made if self.rows and self.rows[-1].number == number else starts[0] if starts else ""
            if not day and number.isalpha():
                day = max(_days(said), default="")
            self.rows.append(Row(number, said, day or _law._today8(), starts[0] if len(starts) == 1 else ""))


def _open(number: str) -> tuple[Page, str, bytes, str]:
    url = f"{SITE}htm/rsg_{number}.htm"
    status, body, headers, _ = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=EVERY, tool=TOOL)
    if status == 404:
        die(f"the collection of Genève has no act in force with the number {CODE}/{number}. Find it with `fazan search --in {CODE} WORDS`. A repealed act is not in it", EXIT_NOT_FOUND, tool=TOOL)
    page = _parsed(body) if status == 200 else None
    if page is None or not page.title or not page.begins or not any(u.key for u in page.units) or re.sub(r"\W", "", page.number).lower() != re.sub(r"[\Wp_]", "", number):
        die(f"{url} did not give the text of {CODE}/{number} with its days (HTTP {status}); try again later, or look at it yourself", EXIT_UPSTREAM, tool=TOOL)
    return page, url, body, headers[RETRIEVED_AT]


def _parsed(body: bytes) -> Page | None:
    # The server names no charset; the page does.
    doc = _law._html_doc(body, {"content-type": "charset=windows-1252"} if re.search(rb"charset=windows-1252", body[:2000]) else {})
    return Page(doc) if doc is not None else None


def dated(page: Page, unit: Unit) -> Provision:
    """A provision with all that the table says of its days."""
    today = _law._today8()
    own = f"the act of {_law._iso_date(page.made)}" if page.made else "the act itself"
    changes: list[Change] = []
    coming: list[Change] = []
    told: list[str] = []
    notes: list[str] = []
    begins, starter, gone, known = page.begins, "the act", False, False
    aside = False  # the table gives it a first day of its own
    for row in page.rows:
        if remark := re.match(r"ad ([^:]+):\s*(.*)", row.said):
            how = [h for part in re.split(r",|\bet\b", remark[1]) if (h := touches(part.strip(), unit))]
            if not how:
                continue
            notes.append(f"{row.number}. {row.said}" + (f" ({_law._iso_date(row.starts)})" if row.starts else ""))
            if "autre date" in remark[2]:
                aside, known = True, True
                if "whole" in how and row.starts:
                    begins, starter = row.starts, "this article"
                else:
                    changes.append(Change(f"a part of this article of {own}", row.made, row.starts, firm=True))
            elif re.search(r"suppression|supprimé|annul|abrog", remark[2]):
                changes.append(Change(f"remark {row.number} of the collection: {remark[2][:160]}", row.made, row.starts))
            else:
                told.append(f"the collection has a remark on this article: {remark[2][:300]}. See what it means for your case")
            continue
        if row.number.isalpha() and not _KIND.search(row.said):
            told.append(f"the collection says of the whole table of changes: {row.said[:400]}")
            continue
        mine = [(kind, how) for kind, what in items(row.said) if (how := touches(what, unit))]
        if not mine:
            continue
        notes.append(f"{row.number}. {row.said[:400]} (decided {_law._iso_date(row.made)}, {f'in force {_law._iso_date(row.starts)}' if row.starts else 'without a first day'})")
        if court := _COURT.search(row.said):
            told.append(f"a court decided on {row.name}: {court[0][:300]}. Read what it means for the words of this article")
        change = Change(row.name, row.made, row.starts)
        if row.starts > max(today, page.shown):
            coming.append(change)
            continue
        if ("n", "whole") in mine and not known and row.starts and not any(kind == "d" for kind, _ in mine):
            begins, starter, aside = row.starts, "this article", True
        elif ("n", "whole") in mine and gone:
            gone = False
        known = True
        if any(kind == "a" and how == "whole" for kind, how in mine):
            gone = True
        changes.append(change)
        if row.starts and row.starts < row.made:
            told.append(f"{row.name} counts from {_law._iso_date(row.starts)}, a day before it. Until the decision the law said something else: say so if a day of your case lies in between")
    if page.shown > page.begins and not any(page.shown in (r.starts, r.made) for r in page.rows):
        changes.append(Change(f"a change that started on {_law._iso_date(page.shown)}, which the page names at its top and not in its table", page.shown, page.shown))
    if not aside and unit.key:
        said, _ = apart((u for u in page.units if u.key), unit.key, page.begins)
        if said:
            changes.insert(0, Change(f"the act itself, whose closing article sets this one apart: {said[:200]}", page.made or page.begins, firm=True))
    words = bool(re.search(r"\w", "\n".join(unit.lines)))
    doubt = page.fault
    if not words and unit.key and not gone:
        doubt = doubt or "the page prints no words for it, and its table does not say that it is repealed"
    return Provision(
        unit.pid, unit.label, unit.title, tuple(unit.lines), notes=tuple(notes), changes=tuple(changes), coming=tuple(coming), begins=begins, starter=starter,
        gone=gone and not words, open=tuple(told), doubt=doubt,
    )


def _sorted(changes: Iterable[Change]) -> tuple[Change, ...]:
    return tuple(sorted(changes, key=lambda c: c.starts or c.made))


def read(asked: str, article: str | None) -> Law:
    found = recognise(asked)
    if found is None or found.source != CODE:
        die(f"{asked!r} is not an act of Genève: write {CODE}/i4_05 for rs/GE I 4 05, and {CODE}/i4_05p01 for I 4 05.01. Find it with `fazan search --in {CODE} WORDS`", EXIT_USAGE, tool=TOOL)
    number = found.id.partition("/")[2]
    page, url, body, came = _open(number)
    chosen = page.units
    if article:
        key = _wanted(article)
        chosen = [u for u in page.units if u.key and covers(u.key, key)] or [u for u in page.units if not u.key and u.label.lower().startswith(article.strip().lower())]
        if not chosen:
            absent(f"{CODE}/{number}", article, url)
    ends = [u for u in page.units if u.key and _RULES.search(u.title) and u.lines and u not in chosen] if article else []
    name = f"{CODE}/{number}"
    today = _law._today8()
    return Law(
        name, f"{page.title}, rs/GE {page.number}", url, url, came, body, today, "", tuple(dated(page, u) for u in chosen), one=bool(article), limits=LIMITS,
        rules=tuple((name, heading(f"{u.pid} — {u.label}{f': {u.title}' if u.title else ''}", []), tuple(u.lines)) for u in ends),
    )


def _bare(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.lower().replace("’", "'")) if not unicodedata.combining(c))


def find(query: str) -> list[dict[str, str]]:
    """Acts by the words of their title, with or without accents: laws before regulations, short titles first."""
    url = f"{SITE}content.htm"
    status, body, _, _ = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=EVERY, tool=TOOL)
    doc = _law._html_doc(body, {"content-type": "charset=windows-1252"} if b"charset=windows-1252" in body[:2000] else {}) if status == 200 else None
    rows = []
    for a in doc.iter("a") if doc is not None else ():
        file = re.fullmatch(r"htm/rsg_([a-z]\d+_\d+(?:p\d+)?)\.htm", a.get("href") or "")
        if file:
            rows.append({"id": f"{CODE}/{file[1]}", "title": re.sub(r"^([A-Z] \d+ \d+(?:\.\d+)?) (.*)", r"\2, rs/GE \1", _flat(a.text_content())), "citation_url": f"{SITE}htm/rsg_{file[1]}.htm"})
    if not rows:
        die(f"{url} did not give the list of acts (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    words = _bare(query).split()
    held = {r["id"]: r for r in rows if all(w in _bare(r["title"]) for w in words)}
    return sorted(held.values(), key=lambda r: (_bare(query) not in _bare(r["title"]), "p" in r["id"].partition("/")[2], len(r["title"])))


def add_parser(top: Any) -> None:
    add_commands(top, CODE, "Laws of the canton of Genève, in French: today's words, and on earlier days when the table of changes shows that nothing changed them since. No older wordings, no federal law", read, find)
