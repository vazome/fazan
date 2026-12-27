"""Belgian law from Justel, the database of the Ministry of Justice: `fazan law be search|text|applicable`.

Justel prints a whole act, and under each article who changed it and from which day. Each change has a number, and the version
before it is kept. So the words of a day are found by going back to the version before the first change that had not begun.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import html
import re
from typing import Any, Iterable
from urllib.parse import quote

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.justel import GONE, Change, Note, Page, Unit, squeezed
from fazan.passages import RULES, SECTION, heading, note

TOOL = "law"
SITE = "https://www.ejustice.just.fgov.be/"
PAGES = SITE + "cgi_loi/"
NOTE = note("Justel")
LANGUAGES = ("fr", "nl")
MAX_RULES, MAX_PENDING, MAX_STEPS = 4, 2, 6  # pages read for one question: they are large, and the site is asked slowly

_FINAL = re.compile(r"transitoire|entrées? en vigueur|overgang|inwerkingtreding", re.I)
_BEGINNING = re.compile(
    r"en(?:tre|trent|trée) en vigueur|produi(?:t|sent) (?:ses|leurs) effets|in ?werking ?tre|(?:conclus?|introduite?s?|née?s?|survenue?s?|existante?s?|en cours)\b[^.]{0,60}\b(?:avant|après|à partir d|à compter d|pendant la période|à la date)"
    r"|(?:gesloten|ingesteld|ontstaan|lopende)\b[^.]{0,60}\b(?:voor|vóór|na|vanaf|op de datum)\b", re.I
)
_AMENDS = re.compile(r"^.{0,400}(?:modifications suivantes|rédigée?s? comme suit|remplacée?s? par ce qui suit|luidende|volgende wijzigingen)|^(?:§ 1er\. )?(?:(?:Dans|A|À|Au|L'|Les |In|Artikel|Het |De )[^.]{0,250}(?:remplacé|inséré|modifi|complété|abrogé|apportées|vervangen|ingevoegd|gewijzigd|aangevuld|opgeheven|aangebracht))", re.I | re.S)
_EXCEPT = re.compile(r"par dérogation|à l'exception|sauf|excepté|in afwijking|met uitzondering|behalve", re.I)
_SOME_CASES = re.compile(r"pour ce qui|en ce qui concerne|en tant qu|dans la mesure|wat betreft|voor zover|voor wat|uniquement|slechts", re.I)
_COURT = re.compile(r"cour (?:constitutionnelle|d'arbitrage)|conseil d'[ée]tat|grondwettelijk hof|arbitragehof|raad van state", re.I)
_ANNULS = re.compile(r"annul|vernietig|suspen|schors|viole|schend|arr[êe]t|arrest", re.I)
_NOT_DONE = re.compile(r"pas pu|kon(?:den)? niet|impossible|onmogelijk|UNCLEAR", re.I)
_NOT_WORKED_IN = "the editors could not work in a change"


# ---------------- pages ----------------


# Its answer to a number it does not know ends in the middle of the page, right after the number.
_UNKNOWN = re.compile(r'<span class="item">(?:Numac|Dossier num[^<:]*|Dossiernummer[^<:]*)\s*: [\w/-]+</span>(?:\s|</?(?:li|ol|nav|div)>)*$')


def _broken(status: int, body: bytes) -> str:
    """Why a page cannot be used. A page cut off in the middle would lose articles without a word."""
    if status != 200:
        return f"HTTP {status}"
    text = body.decode("cp1252", "replace")
    return "" if "</html>" in text[-400:].lower() and "Justel" in text or _UNKNOWN.search(text) else "the page is broken or not the one asked for"


def _get(url: str) -> tuple[str, str, bytes]:
    status, body, headers, _ = cached_get(url, timeout=120.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    if why := _broken(status, body):
        die(f"Justel gave no usable page for {url} ({why}); try again later. This does not say that the law does not exist", EXIT_UPSTREAM, tool=TOOL)
    return body.decode("cp1252", "replace"), headers[RETRIEVED_AT], body


def _page(number: str, lang: str, archive: int = 0, file_number: str = "") -> Page | None:
    """An act by its numac, or by the number of its file (2013-12-21/23). None: Justel has none."""
    by = f"cn_search={re.sub(r'[^0-9]', '', number)}" if "-" in number else f"numac_search={number}" + (f"&cn_search={file_number}" if file_number else "")
    url = f"{PAGES}article.pl?language={lang}&lg_txt={lang[0]}&{by}" + (f"&arch={archive:03d}" if archive else "")
    source, retrieved, body = _get(url)
    page = Page(source, url, retrieved, body, archive)
    if not page.numac:
        if not _UNKNOWN.search(source):
            die(f"Justel sent a page without the act for {url}; try again later", EXIT_UPSTREAM, tool=TOOL)
        return None
    if "-" not in number and page.numac != number:
        die(f"Justel sent {page.numac} instead of {number}; open {url}", EXIT_UPSTREAM, tool=TOOL)
    return page


# ---------------- a wording on a day ----------------


@dataclass(frozen=True)
class Wording:
    state: str
    printed: str
    plain: str = ""
    units: tuple[Unit, ...] = ()
    page: Page | None = None
    unread: str = ""  # why the words of this day are not known here
    doubts: tuple[str, ...] = ()
    lacks: tuple[str, ...] = ()  # those of the doubts that name a change these words do not hold, though it had begun
    cases: tuple[str, ...] = ()  # notes that say it holds, or was repealed, for some cases only


def _none(article: str, state: str, mark: str, words: str = "[no words on this date]", **more: Any) -> Wording:
    return Wording(state, f"{heading(f'art_{article.replace(chr(32), chr(95))} — Art. {article}', [mark])}\n{words}", state, **more)


def _doubts(unit: Unit, day: str) -> list[str]:
    """What in the notes stands against taking these words for the law of the day."""
    out = []
    for n in unit.changes:
        if n.late(day):
            out.append(f"these words hold a change that begins {_law._iso_date(n.starts) if n.starts else 'on a day still open'}: {n.text}")
        elif any(d > day for d in n.other_days) or n.open:
            out.append(f"a part of the change begins later or on a day still open: {n.text}")
        elif not n.starts and int(day[:4]) - int(n.made[:4]) < 2:
            out.append(f"the note on a recent change gives no start: {n.text}")
        if n.ends and n.ends <= day:
            out.append(f"a change was made for a time that is over: {n.text}")
    for said in (*unit.comments, *(n.text for n in unit.notes)):
        if _COURT.search(said) and _ANNULS.search(said):
            out.append(f"a court annulled or limited a part of these words: {said}")
        elif _NOT_DONE.search(said):
            out.append(f"{_NOT_WORKED_IN}, or their note cannot be read: {said}")
    for said in unit.comments:
        if re.search(r"en vigueur|inwerking", said, re.I) and any(d > day for d in (*_law.dates_in(said), *Note(said).other_days, Note(said).starts) if d):
            out.append(f"the editors note a later start: {said}")
    if unit.pictures:
        out.append("a part is printed as an image and missing here: open the page")
    if unit.future:
        out.append("Justel prints these words apart as future law")
    if unit.later and not any(n.open or n.late(day) for n in unit.notes):
        out.append("Justel still prints a future wording below this one, and no note says that it has yet to begin")
    return list(dict.fromkeys(out))


@dataclass
class Act:
    """An act as Justel holds it today, with the older versions that were asked for. Each page is fetched once."""

    now: Page
    lang: str
    older: dict[int, Page] = field(default_factory=dict)
    _table: tuple[int, dict[str, set[tuple[str, str]]]] = field(default_factory=lambda: (0, {}))

    @property
    def id(self) -> str:
        return f"be/{self.now.numac}"

    @property
    def made(self) -> str:
        return self.now.file_number[:8]

    @property
    def start(self) -> str:
        return min(_law.dates_in(self.now.start), default="")

    @property
    def start_doubt(self) -> str:
        """What the page says of the start beyond one day."""
        said = self.now.start
        return "" if len(_law.dates_in(said)) == 1 and not re.search(r"\w", re.sub(_law.DATE, "", said, flags=re.I)) else f"Justel says of the entry into force of the act: {said or 'nothing'}"

    def status(self, day: str) -> tuple[str, str]:
        if self.made and day < self.made:
            return "not_published", "NOT YET IN FORCE on this date: the act was not passed yet"
        if self.start and day < self.start:
            return "not_yet_in_force", f"NOT YET IN FORCE on this date: the act starts {self.start}"
        return ("in_force", "") if self.start else ("unknown", "CHECK: Justel gives no day for the entry into force of the act")

    def version(self, archive: int) -> Page:
        if archive not in self.older:
            page = _page(self.now.numac, self.lang, archive, self.now.file_number)
            if page is None or not page.order:
                die(f"Justel sent no text for the archived version {archive:03d} of {self.id}; open {self.now.address}", EXIT_UPSTREAM, tool=TOOL)
            self.older[archive] = page
        return self.older[archive]

    def before(self, change: Note, article: str) -> int:
        """The number of the version that this change ended, 0 when it cannot be told."""
        if change.number and change.number - 1 <= self.now.archives:
            archive = change.number - 1
            if archive and self.version(archive).ended and self.version(archive).ended[0].made == change.made:
                return archive
        if not self.now.archives:
            return 0
        rows = [c for c in self.version(self.now.archives).ended if c.made == change.made and any(squeezed(article) in self.now.listed(a) and until == change.starts for a, until in c.parts)]
        return (rows[0].archive or 0) if len(rows) == 1 else 0

    def wording(self, article: str, place: str, day: str) -> Wording:
        state, mark = self.status(day)
        if state in ("not_published", "not_yet_in_force"):
            return _none(article, state, mark)
        page = self.now
        seen: dict[Note, None] = {}
        for _ in range(MAX_STEPS):
            units = page.find(article, place)
            changes = list(dict.fromkeys(n for u in units for n in u.changes))
            seen |= dict.fromkeys(changes)
            late = [n for n in changes if n.late(day)]
            # The table of changes knows some that no note tells: the version before them is sure to hold the older words.
            told = [c for c in page.ended[1:] if any(until > day and squeezed(article) in page.listed(listed) for listed, until in c.parts)]
            if not late and not told:
                break
            target: dict[Any, int] = {n: self.before(n, article) for n in late} | {c: c.archive or 0 for c in told}
            if not all(target.values()) or page.archive and min(target.values()) >= page.archive:
                lost = next((n for n in late if not target[n]), None) or Note(f"the act of {told[0].made if told else late[0].made}")
                why = f"the words of {_law._iso_date(day)} could not be found: Justel keeps no version from before this change, or none that can be told: {lost.text}"
                return _none(article, "unknown", "CHECK: the words of this date could not be read, see the open point", f"[the words of {_law._iso_date(day)} could not be read]", unread=why)
            page = self.version(min(target.values()))
        else:
            return _none(article, "unknown", "CHECK: the words of this date could not be read, see the open point", f"[the words of {_law._iso_date(day)} could not be read]", unread=f"the words of {_law._iso_date(day)} lie too many versions back; open {self.now.address}")
        if not units and (begun := [n for n in seen if not n.late(day)]):  # inserted by the day, and not worked in when this version was kept
            return _none(article, "unknown", "CHECK: the words of this date could not be read, see the open point", f"[the words of {_law._iso_date(day)} could not be read]", unread=f"the version of the act for {_law._iso_date(day)} does not hold this article, though it had begun by the day: {begun[0].text}")
        if not units:
            return _none(article, "not_in_force", "NOT IN FORCE on this date: the act has no such provision in the version of this date", page=page)
        return self.read(units, page, day, self.absent(article, [n for u in units for n in u.changes], page, seen, day))

    def table(self) -> dict[str, set[tuple[str, str]]]:
        """Article -> (day the changing act was made, day the change began) in the tables of the versions read so far."""
        if self._table[0] != len(self.older):
            rows: dict[str, set[tuple[str, str]]] = {}
            for change in {c for p in self.older.values() for c in p.ended}:
                for listed, until in change.parts:
                    for name in self.now.listed(listed) if until else ():
                        rows.setdefault(name, set()).add((change.made, until))
            self._table = (len(self.older), rows)
        return self._table[1]

    def absent(self, article: str, held: Iterable[Note], page: Page, known: Iterable[Note], day: str) -> list[str]:
        """The changes begun by the day that the words of an older version do not hold.

        An archived version is the page as it stood when the next change came in: a change whose start lay ahead was often not
        worked in yet, whatever its number. Newer pages tell it in a note. When its note is gone, the table of changes does."""
        if not page.archive:
            return []
        have = {(n.made, n.starts) for n in held}
        out = [f"this change had begun by the day and is not in these words: {n.text}" for n in known if not n.late(day) and (n.made, n.starts) not in have]
        newest = max((n.starts for n in held if not n.late(day)), default="")
        rows = {(made, until) for made, until in self.table().get(squeezed(article), ()) if newest < until <= day}
        told = {(n.made, n.starts) for n in known} | {(n.made, n.starts) for u in self.now.find(article) for n in u.changes}  # also in the text of another region
        return out + [f"the act of {_law._iso_date(made)} had changed this from {_law._iso_date(until)}, and it is not in these words" for made, until in sorted(rows - have - told)]

    def read(self, units: Iterable[Unit], page: Page, day: str, extra: Iterable[str] = ()) -> Wording:
        """These provisions of one page as they are saved."""
        act_state, act_mark = self.status(day)
        printed, plain, doubts, lacks, cases, states, ids = [], [], [], [], [], [], set()
        since = max(self.now.archived_since, self.start) if self.now.archived_since > self.now.published else self.start
        for u in units:
            told = [*extra, *_doubts(u, day), *([self.start_doubt] if self.start_doubt and not any(n.starts for n in u.changes) else [])]
            if self.now.archived_since and day < self.now.archived_since and self.now.archived_since > self.now.published:
                told.append(f"Justel keeps the versions of this act from {_law._iso_date(self.now.archived_since)} on, and its notes on older changes are not complete")
            begun = [n for n in u.changes if not n.late(day)]
            dated, undated = max((n.starts for n in begun), default=""), max((n.made for n in begun if not n.starts), default="")
            some = [n.text for n in begun if GONE.search(n.text) and _SOME_CASES.search(n.text)]
            if u.empty and not some:
                state = "not_in_force"
                marks = [f"NOT IN FORCE on this date: repealed{f' from {dated}' if dated else ''}" if any(GONE.search(n.text) for n in begun) or GONE.search(" ".join(u.lines)) else "NOT IN FORCE on this date: Justel prints no words, see the notes"]
            else:
                state = "in_force"
                cases += [f"{u.label}: {text}" for text in some]
                if u.empty:
                    told.append("Justel prints no words here since they were repealed for some cases")
                marks = [f"in force since {dated}" if dated and dated >= undated else f"text of the act since {max(since, undated)}" if undated or since != self.start else f"in force since {since}"]
            marks = [m for m in (act_mark, *(f"CHECK: {re.sub(r'[;]', ',', d)}" for d in told), *marks) if m]
            pid = u.id
            while pid in ids:
                pid += "_again"
            ids.add(pid)
            notes = [f"{NOTE}{n}" for n in (*(n.text for n in u.notes), *u.comments, *(f"future law, not in force: {line}" for line in u.later))]
            printed.append("\n".join([heading(f"{pid} — {u.label}{f': {u.title}' if u.title else ''}", marks), *(u.lines or ["[no words on this date]"]), "", *notes]).rstrip())
            plain += [state, u.place, re.sub(r"\s+", "", "".join((u.title, *u.lines)))]
            states.append(state)
            doubts += [f"{u.label}: {d}" for d in told]
            lacks += [f"{u.label}: {d}" for d in (*extra, *(d for d in told if d.startswith(_NOT_WORKED_IN) and "UNCLEAR" not in d))]
        state = act_state if act_state != "in_force" else "in_force" if "in_force" in states else "not_in_force"
        return Wording(state, "\n\n".join(printed), "\n".join(plain), tuple(units), page, "", tuple(dict.fromkeys(doubts)), tuple(dict.fromkeys(lacks)), tuple(dict.fromkeys(cases)))

    def whole(self, day: str, lacking: dict[str, str]) -> Wording:
        """All of the act as it stood on a day. An act that changes in parts can have no version that holds exactly that: each article says so.

        lacking: article -> the change its text does not hold."""
        page = self.now
        if any(n.late(day) for u in page.units for n in u.changes) and page.archives:
            later = [row for row in self.version(page.archives).ended if any(until > day for _, until in row.parts)]  # one without a day is left to the note of its article
            if later:
                page = self.version(later[-1].archive or page.archives)
        known: dict[tuple[str, str], list[Note]] = {}
        for u in (*self.now.units, *(self.version(self.now.archives).units if page.archive else ())):
            known.setdefault((u.name, u.place), []).extend(u.changes)
        parts = []
        for u in page.units:
            extra = self.absent(u.name, u.changes, page, dict.fromkeys(known.pop((u.name, u.place), [])), day)
            parts.append(self.read([u], page, day, [*extra, *([lacking[squeezed(u.name)]] if squeezed(u.name) in lacking else [])]))
        for (name, _), notes in known.items():  # inserted since, and begun by the day
            if page.archive and (begun := [n for n in notes if not n.late(day)]):
                parts.append(_none(name, "in_force", f"CHECK: the version printed here does not hold this article, which had begun by the day: {begun[0].text}", "[fetch this article alone]", doubts=(f"Art. {name} is missing in this version of the act",)))
        if not parts:
            die(f"Justel has no text of {self.id} that can be read, perhaps only a picture of the official journal: look at {self.now.address}", EXIT_NOT_FOUND, tool=TOOL)
        over = {p.state for p in parts} == {"not_in_force"}
        state = self.status(day)[0]
        return Wording("not_in_force" if over else state, "\n\n".join(p.printed for p in parts), "", tuple(u for p in parts for u in p.units), page, "", tuple(d for p in parts for d in p.doubts), tuple(d for p in parts for d in p.lacks), tuple(c for p in parts for c in p.cases))

    def address(self, wording: Wording | None = None) -> str:
        return wording.page.url if wording and wording.page and wording.page.archive else self.now.address


# ---------------- changes the text does not hold ----------------


def _lacking(act: Act, units: Iterable[Unit], day: str) -> dict[Change, set[str]]:
    """The acts published by the day that today's page lists after the last change noted under an article -> the articles."""
    out: dict[Change, set[str]] = {}
    noted: dict[str, list[str]] = {}
    for u in units:
        noted.setdefault(squeezed(u.name), []).extend(n.made for n in u.changes)
    listed = [(c, act.now.listed(c.parts[0][0])) for c in act.now.changed_by]
    for name, made in noted.items():
        left = list(made)
        for change, names in listed:
            if name not in names:
                continue
            if change.made in left:
                break
            if max(left, default="") < change.published <= day:  # published before the last one noted was made: overtaken by it
                out.setdefault(change, set()).add(name)
    return out


def _start_of(change: Change, lang: str) -> tuple[Page | None, str]:
    """(the changing act, when it begins as its page says). Found by its two dates and its kind, when only one act has them."""
    made, published = _law._iso_date(change.made), _law._iso_date(change.published)
    rows = [r for r in _rows(_get(f"{PAGES}rech_res.pl?language={lang}&ddd={made}&ddf={made}&pdd={published}&pdf={published}&{lang}={lang[0]}&trier=promulgation")[0]) if re.search(rf"\.\s*-\s*{re.escape(change.kind)}\b", r["title"], re.I) and not r["id"][7].isalpha()]
    page = _page(rows[0]["id"].removeprefix("be/"), lang) if len(rows) == 1 else None
    return page, min(_law.dates_in(page.start), default="") if page else ""


def _pending(act: Act, units: Iterable[Unit], day: str) -> tuple[dict[str, set[str]], list[str], list[Page]]:
    """(changes that may be in force by the day and are not in the text -> the articles, those that begin later, the acts that make them)."""
    missing: dict[str, set[str]] = {}
    later, pages = [], []
    for n, (change, names) in enumerate(_lacking(act, units, day).items()):
        told = f"{change.kind} of {_law._iso_date(change.made)}, published {_law._iso_date(change.published)}"
        page, start = _start_of(change, act.lang) if n < MAX_PENDING and change.made and change.published else (None, "")
        if page:
            told += f" (be/{page.numac})"
        if page and start > day:
            carriers = {u.name for u in page.units if names & _named_in(u, act.now)}
            early = _early(page)
            if early is None or carriers and len(names) == 1 and not carriers & early:
                later.append(f"{told} changes this from {_law._iso_date(start)}")
                pages.append(page)
                continue
            told += f", which begins {_law._iso_date(start)} but in parts earlier"
        missing[f"{told}: Justel lists it as a change, and no note under the words tells it"] = names
        if page:
            pages.append(page)
    return missing, later, pages


def _named_in(unit: Unit, page: Page) -> set[str]:
    """The articles of an act that an article of another one names, also as "les articles 1582 à 1594"."""
    text = " ".join((unit.title, *unit.lines))
    ranges = re.findall(r"([\w./]*\d[\w./]*)\s+(?:à|tot(?: en met)?)\s+([\w./]*\d[\w./]*)", text)
    return {squeezed(n) for n in re.findall(r"[\w./]*\d[\w./]*", text)} | {n for first, last in ranges for n in page.listed(f"{first.strip('.')}-{last.strip('.')}")}


def _early(page: Page) -> set[str] | None:
    """The articles of an act that begin on another day than the act. None: it makes no exception."""
    out: set[str] = set()
    found = False
    for u in page.units:
        text = " ".join(u.lines)
        if not re.search(r"entre(?:nt)? en vigueur|in werking", text, re.I) or _AMENDS.match(text):
            continue
        for sentence in re.split(r"(?<=[.;])\s+(?=[A-Z§])", text):
            whole = re.match(r"(?:La|Le) (?:présente? |présent )|Deze wet|Dit ", sentence)
            if _EXCEPT.search(sentence) or not whole:
                found = True
                for first, last in re.findall(r"(\d+)(?:\s*(?:à|-|tot(?: en met)?)\s*(\d+))?", sentence.split("entre")[0].split("treden")[0].split("treedt")[0] if not whole else sentence):
                    out |= {str(n) for n in range(int(first), int(last or first) + 1)} if int(last or first) - int(first) < 1000 else {first}
    return out if found else None


# ---------------- rules ----------------


def _rules_of(page: Page, hinted: Iterable[str] = (), article: str = "", young: bool = True) -> list[Unit]:
    """The provisions of an act on its start and on older cases. In a code only the headings tell them: its articles speak of contracts "concluded before" all the time."""
    out, last = [], 0
    counted = any(u.name == "1" for u in page.units)
    for u in page.units:
        text = " ".join(u.lines)
        if counted and u.name not in hinted:  # an article that the act only quotes, to insert it elsewhere, breaks the order
            at = int(re.match(r"\d*", u.name)[0] or 0) if re.fullmatch(r"\d+(?:/\d+|[a-z]+)?", u.name) else 0
            if not last <= at <= last + 5:
                continue
            last = at
        if u.empty:
            continue
        under = any(_FINAL.search(h) for h in u.headings) or bool(_FINAL.search(u.title))
        plain = page.numac[4:5] != "A" and bool(_BEGINNING.search(text)) and not _AMENDS.match(text)
        names = bool(article) and bool(re.search(rf"(?<![\w.]){re.escape(article)}(?![\w/])", text))
        if u.name in hinted or (young and (under or plain) or under and names):
            out.append(u)
    return out


def _printed_rule(unit: Unit) -> str:
    notes = [f"{NOTE}{n}" for n in (*(n.text for n in unit.notes), *unit.comments)]
    return "\n".join([heading(f"{unit.id} — {unit.label}{f': {unit.title}' if unit.title else ''}", []), *unit.lines, "", *notes]).rstrip()


# ---------------- commands ----------------


def _rows(source: str) -> list[dict[str, str]]:
    out = []
    for numac, title in re.findall(r'<a href="[^"]*numac_search=(\w+)[^"]*" class="list-item--title">(.*?)</a>', source, re.S):
        words = " ".join(re.sub(r"<[^<>]*>", "", html.unescape(title)).split())
        out.append({"id": f"be/{numac.upper()}", "title": words, "citation_url": f"{PAGES}article.pl?language=fr&lg_txt=f&numac_search={numac.upper()}"})
    return out


def find_laws(query: str) -> list[dict[str, str]]:
    """Laws by the words of their title, in French, else in Dutch. Of a long list the newest and the oldest are read."""
    words = quote(" ".join(re.findall(r"\w+", query)), encoding="latin-1", errors="replace")
    if not words:
        return []
    for lang in LANGUAGES:
        source = _get(f"{PAGES}rech_res.pl?language={lang}&text1={words}&chercher=c&{lang}={lang[0]}&trier=promulgation")[0]
        rows = _rows(source)
        if not rows and not re.search(r"Aucun texte ne correspond|Geen (?:enkele )?tekst", source):
            die("Justel answered the search with a page that cannot be read; try again later", EXIT_UPSTREAM, tool=TOOL)
        last = max((int(n) for n in re.findall(r'page=(\d+)[^"]*" class="pagination-button pagination-last"', source)), default=1)
        if rows and last > 1:
            info(f"the search has {last} pages; only the first (newest) and the last (oldest) are read: add words of the title when the law is missing", tool=TOOL)
            rows += _rows(_get(f"{PAGES}list.pl?language={lang}&sum_date=&page={last}&trier=promulgation&{lang}={lang[0]}&text1={words}&chercher=c")[0])
        if rows:
            break
    acts = {r["id"]: r | {"citation_url": r["citation_url"].replace("language=fr&lg_txt=f", f"language={lang}&lg_txt={lang[0]}")} for r in rows}

    def rank(r: dict[str, str]) -> tuple[Any, ...]:
        title = r["title"].partition("- ")[2] or r["title"]
        return (
            bool(re.search(r"traduction allemande|langue allemande|duitse vertaling", title, re.I)),
            bool(re.search(r"\b(?:modifi|complét|abroge|exécution|portant [^.]{0,30}modif|wijzig|uitvoering)\w*", title, re.I)),
            not re.match(r"(?:\[?\w+\]? )?(?:Code|Loi|Décret|Ordonnance|Constitution|Wetboek|Burgerlijk|Wet|Decreet|Ordonnantie|Grondwet)", title, re.I),
            len(title),
        )

    return sorted(acts.values(), key=rank)


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"No Belgian act has {a.query!r} in its title, in French or in Dutch", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def _article(said: str) -> tuple[str, str]:
    """(number, region) of "art. VI.47, § 2", "1385bis", "1716 Région flamande", "annexe 1"."""
    text = " ".join(said.replace("_", " ").split())
    text = re.sub(r"^art(?:icle|ikel)?\b\.?\s*", "", text, flags=re.I)
    if annex := re.match(r"(?:annexe|bijlage)\s*(\w*)", text, re.I):
        return "N" + annex[1], ""
    named = re.match(r"((?:[IVXLC]+\.)?[A-Z]?\d*(?:[./:-]\d+)*(?:\s?(?:bis|ter|quater|quinquies|sexies|septies|octies|nonies|decies|\w*decies|vicies))?(?:er\b)?[\w/]*)", text, re.I)
    number = re.sub(r"\s|(?<=\d)er$", "", named[1]) if named else ""
    if not re.search(r"\d|^N$", number):
        die(f"{said!r} is not a provision: write VI.47, 1385bis, 5.1 or \"annexe 1\"", EXIT_USAGE, tool=TOOL)
    place = re.search(r"\b(?:région|region|gewest|communauté|wallon|waals|fla|vlaam|brux|brussel)\w*.*", text[named.end() :], re.I)
    number = re.sub(r"^[ivxlc]+(?=\.)", lambda r: r[0].upper(), number, flags=re.I)
    return number, place[0] if place else ""


def _request(a: argparse.Namespace) -> tuple[Act, str, str]:
    found = recognise(a.id)
    if found is None or found.source != "be":
        die(f"{a.id!r} is not a Belgian act: write be/ and its numac, such as be/2013A11134, be/ and the number of its file, such as be/2013-02-28/19, or its address eli/.../justel. Find it with `fazan search --in be WORDS`", EXIT_USAGE, tool=TOOL)
    said = a.article or found.provision.removeprefix("#")
    number, place = _article(said) if said else ("", "")
    page = _page(found.id.removeprefix("be/"), a.lang)
    if page is None:
        die(f"Justel has no act with the number {found.id}. Find it with `fazan search --in be WORDS`. The number of a file is written with its signs: be/2013-02-28/19", EXIT_NOT_FOUND, tool=TOOL)
    if number and not page.find(number, place):
        there = f" with a text for {place!r}" if place and page.find(number) else ""
        die(f"{page.numac} has no article {number}{there} on Justel: look at {page.address}", EXIT_NOT_FOUND, tool=TOOL)
    return Act(page, a.lang), number, place


def cmd_text(a: argparse.Namespace) -> None:
    act, article, place = _request(a)
    day = _law._check_date8(a.as_of, "--as-of") or _law._today8()
    state = act.status(day)[0]
    if state in ("not_published", "not_yet_in_force"):
        die(f"{act.id} was not in force on {_law._iso_date(day)}: it starts on {_law._iso_date(act.start) if act.start else 'a day Justel does not give'}", EXIT_NOT_FOUND, tool=TOOL)
    missing, later, _ = _pending(act, act.now.find(article, place) if article else act.now.units, day)
    found = act.wording(article, place, day) if article else act.whole(day, {name: told for told, names in missing.items() for name in names})
    if found.unread:
        die(f"{act.id}: {found.unread}. This does not say that the act was not in force", EXIT_UPSTREAM, tool=TOOL)
    if not article:
        missing = {}  # each article that lacks one says it in its heading
    label = f"Art. {article}" if article else ""
    gaps = [*found.doubts, *(f"holds for some cases only: {c}" for c in found.cases)]
    if not article and len(gaps) > 3:  # each heading says it
        gaps = [f"{len(gaps)} open points: look for CHECK in the headings and at the notes"]
    if article and not place and len({u.place for u in found.units}) > 1:
        gaps.append("regions have texts of their own for this article: say which one is yours")
    elif article and len(found.units) > 1:
        gaps.append(f"the act has {len(found.units)} articles with this number: say which one you mean")
    for told in (*(f"NOT IN THIS TEXT: {m}" for m in missing), *gaps, *([] if found.state == "in_force" else [found.state.replace("_", " ").upper()])):
        info(f"WARNING: {act.id}: {told}", tool=TOOL)
    page = found.page or act.now
    version = f"archived version {page.archive:03d}" if page.archive else "today's page"
    head = [f"# {act.now.title}{f', {label}' if label else ''}", "", f"- **Act:** `{act.id}`", f"- **Citation URL:** {act.address(found)}", f"- **Text of:** {_law._iso_date(day)}, from {version} of the act", f"- **Source:** {_law.CREDITS['be']}"]
    head += [f"- **WARNING, not in this text:** {m}" for m in missing] + [f"- **WARNING:** {g}" for g in gaps] + [f"- **Later:** {x}" for x in later] + [f"- **Note on the act:** {n}" for n in act.now.title_notes]
    write_artifact(
        a.out,
        safe_filename(f"{act.id}{f'_{label}' if label else ''}{f'_{place}' if place else ''}{f'_{a.lang}' if a.lang != 'fr' else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", found.printed]) + "\n",
        kind="law",
        source_url=page.url,
        retrieved_at=page.retrieved,
        source_bytes=page.body,
        citation_url=act.address(found),
        version_or_as_of=day,
        extra={"id": act.id, "jurisdiction": "be", "official": True, "article": label or None, "text_language": a.lang, "act_status": found.state, "gaps": gaps, "unmerged_changes": list(missing)},
    )


def _changing_acts(changes: list[Note], first: str, lang: str, article: str) -> tuple[list[tuple[str, str, list[str]]], dict[str, bool]]:
    """([(changing act, title, its provisions on the start)], what could not be read), newest first."""
    starts: dict[str, str] = {}
    for n in changes:
        starts[n.act or n.text] = max(n.starts, starts.get(n.act or n.text, ""))
    order = sorted(starts, key=lambda act: starts[act], reverse=True)
    gaps: dict[str, bool] = {}
    if left := order[MAX_RULES:]:
        gaps[f"these acts, which changed the provision, were not read: {', '.join(left)}"] = False
    out = []
    for name in order[:MAX_RULES]:
        page = _page(name, lang) if re.fullmatch(r"\d{4}-\d\d-\d\d/\d+", name) else None
        if page is None or not page.order:
            gaps[f"the act {name}, which changed the provision from {_law._iso_date(starts[name])}, could not be read on Justel: look for its transitional provisions"] = starts[name] > first
            continue
        hinted = {n for c in changes if c.act == name for said in re.findall(r"(?:transitoires?|précisions|voir (?:aussi|également)|overgangsbepaling\w*|zie(?: ook)?)\D{0,20}art\.?\s*([\d, etn-]+)", c.text, re.I) for n in re.findall(r"\d+", said)}
        out.append((f"be/{page.numac}", page.title, [_printed_rule(u) for u in _rules_of(page, hinted, article)]))
    return out, gaps


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    act, article, place = _request(a)
    if not article:
        die(f"which provision? For example `fazan compare {act.id} 1` or `fazan compare {act.id} \"annexe 1\"`", EXIT_USAGE, tool=TOOL)
    found = {day: act.wording(article, place, day) for day in sorted(set(days.values()))}
    first, last = min(found), max(found)
    recent = str(int(first) - applicable.RECENT)
    names = {day: [n for n, d in days.items() if d == day] for day in found}

    gaps: dict[str, bool] = {}
    notes: list[str] = []
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
        if w.unread:
            gaps[w.unread] = True
        gaps |= {f"on {_law._iso_date(day)}: {doubt}": doubt in w.lacks for doubt in w.doubts}
        gaps |= {f"on {_law._iso_date(day)} these words hold for some cases only: {case}. Say which case is yours": False for case in w.cases}
        if len({u.place for u in w.units}) > 1:
            gaps["regions have texts of their own for this article: say which one is yours, or name it, as in \"1716 Région wallonne\""] = False
        elif len(w.units) > 1:
            gaps[f"on {_law._iso_date(day)} the act has {len(w.units)} articles with this number: say which one you mean"] = False
    body = [line for words, same in by_words.items() for line in (*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", words, "")]

    current = act.now.find(article, place)
    missing, later, coming = _pending(act, current, last)
    # Nobody can tell from Justel that these words are the law of the last date: True, which makes the comparison incomplete.
    gaps |= {f"this change is not in the text, and Justel does not show that it begins later: {m}. Read the change itself": True for m in missing}
    notes += [f"this provision changes again: {x}" for x in later]
    units = [u for w in found.values() for u in w.units]
    changes = list(dict.fromkeys(n for u in (*units, *current) for n in u.changes))
    notes += [f"this provision changes again: {n.text}" for n in changes if n.late(last)]
    notes += [f"on the act as a whole Justel notes: {n}" for n in act.now.title_notes if not re.search(r"Consultation des versions|Raadpleging van", n)]
    if act.now.future(article):
        notes.append("Justel also prints a future wording of this article, which is not shown here")
    notes.append(f"{'French' if a.lang == 'fr' else 'Dutch'} text. The French and the Dutch one are equally valid: `fazan law be text {act.id} --article {article} --lang {'nl' if a.lang == 'fr' else 'fr'}`")

    near = [n for n in changes if n.starts and recent < n.starts <= last]
    young = act.start > recent or act.made > recent
    own = [u for u in _rules_of(act.now, (), article, young) if u.name != article]
    rules = [(act.id, act.now.title, [_printed_rule(u) for u in own])]
    if young and act.now.numac[4] == "A" and (law := _page(act.now.numac[:4] + "0" + act.now.numac[5:], a.lang)):
        rules.append((f"be/{law.numac}", law.title, [_printed_rule(u) for u in _rules_of(law)]))  # the law that enacted a code or a book of one
    changing, unread = _changing_acts(near, first, a.lang, article)
    gaps |= unread
    rules += [r for r in changing if r[0] not in {x[0] for x in rules}]
    rules += [(f"be/{p.numac}", p.title, [_printed_rule(u) for u in _rules_of(p)]) for p in coming if any(f"be/{p.numac}" in m for m in missing)]
    said = [line for _, _, held in rules for part in held for line in part.splitlines() if not line.startswith((">", "#"))]
    later_rule = bool(near) and any(first < d for d in applicable.rule_dates("\n".join(said)))
    read = [w for w in found.values() if not w.unread]
    label = f"Art. {article}" + (f" ({place})" if place else "")
    return applicable.Comparison(
        act=act.id,
        article=label,
        title=f"{act.now.title}, {label}",
        body=[*body, RULES, "", *(line for law, name, held in rules if held for line in (f"## {law}: {name}", "", *(part + "\n" for part in held)))],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({w.plain for w in read}) > 1 or later_rule,
        changing_acts=[{"id": law, "rules": len(held)} for law, _, held in rules if held],
        gaps=gaps,
        source_url=act.now.url,
        citation_url=act.now.address,
        notes=notes,
        recent=[law for law, _, held in rules[1:] if held],
        own={"text_language": a.lang},
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("be", help="Belgian law from Justel: federal, regional and community acts and decrees, in French or Dutch").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by the words of its title, in French or Dutch")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day")
    p.add_argument("id", help="be/2013A11134 (be/ and the numac), be/2013-02-28/19 (the number of the file), or an address eli/.../justel")
    p.add_argument("--article", help='VI.47, 1385bis, 5.1, "1716 Région wallonne", "annexe 1"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--lang", default="fr", choices=LANGUAGES)
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the transitional provisions", comparison)
    p.add_argument("id")
    p.add_argument("--article")
    p.add_argument("--lang", default="fr", choices=LANGUAGES, help="`fazan compare` uses French")
