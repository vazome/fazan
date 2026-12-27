"""Swiss federal law from Fedlex: `fazan law ch search|text|applicable`.

Fedlex dates the act as a whole: each version holds all its articles. Its notes and its register tell which act changed an
article and when, but not every change of a word, so nothing is concluded from their silence. Versions from before about 2021
are PDF only and are not compared.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field, replace
import re
from typing import Any, Iterable

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.jolux import LANGUAGE, Change, Note, Site, Text, Unit, Version, article_key, day8, part_title, plain_title, quoted
from fazan.passages import RULES, SECTION, heading, note

TOOL = "law"
DATA, WEB = "https://fedlex.data.admin.ch/", "https://www.fedlex.admin.ch/"
NOTE = note("Fedlex")
LANGUAGES = {"de": "DEU", "fr": "FRA", "it": "ITA"}
MAX_RULES = 8  # changing acts read for the rules of one comparison
_STATES = {"1": "is no longer published in the collection", "2": "has lost its object", "5": "is suspended"}

_MONTHS = dict(jan=1, gen=1, feb=2, fév=2, mär=3, mar=3, apr=4, avr=4, mai=5, mag=5, jun=6, juin=6, giu=6, jul=7, juil=7, lug=7, aug=8, aoû=8, ago=8, sep=9, set=9, okt=10, oct=10, ott=10, nov=11, dez=12, déc=12, dic=12)
_DATE = r"(\d{1,2})(?:\.|er|°|º)?\s*([^\W\d_]+)\.?\s+(\d{4})"
_STARTS = re.compile(
    r"(?:in Kraft (?:seit|ab|vom|getreten am)|mit Wirkung (?:seit|ab|auf den|vom)|en vigueur (?:depuis le|du|dès le)|avec effet (?:au|du|dès le|depuis le|à partir du)"
    rf"|in vigore dal(?:l['’])?|con effetto dal(?:l['’])?)\s*{_DATE}", re.I
)
_ENDS = re.compile(rf"(?:in Kraft|Wirkung|en vigueur|effet|in vigore|effetto|verlängert|prorog\w+)\b[^;()]*?\b(?:bis(?: zum)?|jusqu['’]au|au|fino al(?:l['’])?|al(?:l['’])?)\s*{_DATE}", re.I)
_REPEALED = re.compile(r"aufgehoben|abrog", re.I)
_ELSEWHERE = re.compile(r"können unter|peuvent être consultée?s|possono essere consultat", re.I)
_FINAL = re.compile(r"Übergangs|Schlussbestimmung|Schlusstitel|Inkraft|In-Kraft|transitoire|finales?\b|entrée en vigueur|transitori|\bfinal[ei]\b|entrata in vigore", re.I)
_BEGINNING = re.compile(r"\b(?:tritt|treten|trat)\b[^.]*\bin Kraft\b|Inkrafttreten|entr(?:e|ent|ée)\b[^.]*\ben vigueur|entra(?:no|ta)?\b[^.]*\bin vigore", re.I)
_OTHER_ACTS = re.compile(r"(?:Aufhebung|Änderung)\b.*\b(?:Erlass|Recht)|(?:abrogation|modification)s?\b.*\b(?:actes|droit)|(?:abrogazione|modifica)\b.*\b(?:atti|diritto)", re.I)
_SIGNED = re.compile(r"\b(?:Präsident(?:in)?|Présidente?|Presidente|Bundeskanzler(?:in)?|Secrétaire|Sekretär(?:in)?|Segretari[oa]):", re.I)
_AMENDS = re.compile(r"wie folgt geändert|modifiée?s? comme suit|modificat[oaie] come segue", re.I)
_PARTS = {"schlt": "schlusstitel", "übest": "übergangsbestimmung", "uebest": "übergangsbestimmung", "schlb": "schlussbestimmung"}


def _site() -> Site:
    return Site("Fedlex", DATA + "sparqlendpoint", DATA, WEB, lambda url, **how: cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL, **how))


def _dates(form: re.Pattern[str], text: str) -> list[str]:
    out = []
    for d, name, y in form.findall(text):
        month = _MONTHS.get(name[:4].lower()) or _MONTHS.get(name[:3].lower())
        out += [f"{y}{month:02d}{int(d):02d}"] if month else []
    return out


# ---------------- the act a number names ----------------


@dataclass(frozen=True)
class Act:
    id: str
    uri: str
    state: str
    born: str
    starts: str
    ends: str  # the first day it is no longer in force
    others: tuple[tuple[str, str, str], ...] = ()  # acts that had, or will have, the same number: (id, first day, first day after the last)

    @property
    def path(self) -> str:
        return self.uri.removeprefix(DATA)

    def also(self, first: str, last: str) -> str:
        """The other acts of the number that were in force at some time between two days."""
        span = lambda a, b: f" (from {_law._iso_date(a)}" + (f" to {_law._iso_date(b)})" if b else ")") if a else ""  # noqa: E731
        return ", ".join(name + span(a, b) for name, a, b in self.others if a <= last and (not b or b > first))

    def status(self, day: str) -> tuple[str, str]:
        """(state on a day, what the heading has to say about it)."""
        if self.ends and self.ends <= day:
            return "not_in_force", f"ACT NOT IN FORCE since {self.ends}"
        if self.born and day < self.born:
            return "not_published", "NOT YET IN FORCE on this date: the act was not passed yet"
        if self.starts and day < self.starts:
            return "not_yet_in_force", f"NOT YET IN FORCE on this date: the act starts {self.starts}"
        if self.state == "0" and self.starts or self.state == "3" and self.ends:
            return "in_force", ""
        why = _STATES.get(self.state) or {"3": "is no longer in force, and Fedlex gives no day", "4": "is not yet in force", "0": "has no day of entry into force on Fedlex"}.get(self.state, "has no state on Fedlex")
        return "unknown", f"CHECK: this act {why}"


def _act(number: str) -> Act:
    """The act of a number. Fedlex gives the number of a repealed act to the next one, so the one that began last counts."""
    where = f"VALUES ?act {{ <{DATA}eli/{number}> }}" if number.startswith("cc/") else (
        f'{{ ?entry skos:notation ?n . FILTER(STR(?n) = "{number}") ?act jolux:classifiedByTaxonomyEntry ?entry }} UNION {{ ?act jolux:historicalLegalId ?h . FILTER(STR(?h) = "{number}") }}'
    )
    rows = _site().ask(f"""SELECT DISTINCT ?act ?state ?born ?starts ?ends ?number ?old {{ {where} ?act a jolux:ConsolidationAbstract .
        OPTIONAL {{ ?act jolux:inForceStatus ?state }} OPTIONAL {{ ?act jolux:dateDocument ?born }} OPTIONAL {{ ?act jolux:dateEntryInForce ?starts }}
        OPTIONAL {{ ?act jolux:dateNoLongerInForce ?ends }} OPTIONAL {{ ?act jolux:historicalLegalId ?old }}
        OPTIONAL {{ ?act jolux:classifiedByTaxonomyEntry ?e . ?e skos:notation ?number }} }}""")
    if not rows:
        die(f"Fedlex has no act with the number {number}. Find it with `fazan search --in ch WORDS`", EXIT_NOT_FOUND, tool=TOOL)
    today = _law._today8()
    found = {r["act"]: r for r in rows}
    begins = lambda r: day8(r.get("starts", "")) or "99999999"  # noqa: E731
    ranked = sorted(found.values(), key=lambda r: (not r.get("state"), begins(r) > today, -int(begins(r)) if begins(r) <= today else int(begins(r))))
    if number.startswith("cc/") and (told := ranked[0].get("number") or ranked[0].get("old")) and re.fullmatch(r"\d+(?:\.\d+)*", told):
        named = _act(told)
        return named if named.uri == ranked[0]["act"] else _made(ranked[0], f"ch/{number}", ())
    others = tuple((f"ch/{r['act'].removeprefix(DATA + 'eli/')}", day8(r.get("starts", "")), day8(r.get("ends", ""))) for r in ranked[1:] if r.get("state"))
    return _made(ranked[0], f"ch/{number}", others)


def _made(row: dict[str, str], name: str, others: tuple[tuple[str, str, str], ...]) -> Act:
    return Act(name, row["act"], row.get("state", "").rpartition("/")[2], day8(row.get("born", "")), day8(row.get("starts", "")), day8(row.get("ends", "")), others)


# ---------------- provisions by the name people give them ----------------


def _number(article: str) -> str:
    """329gbis for "Art. 329g bis Abs. 1", "" when no single article is named."""
    said = re.sub(r"^\s*(?:art(?:ikel|icle|icolo)?\b\.?|§)\s*", "", article.strip(), flags=re.I)
    said = re.sub(r"\s*(?:\(|,|\b(?:abs(?:atz)?|al|alinéa|cpv|capoverso|ziff(?:er)?|ch|let(?:tre)?|lett(?:era)?|bst|buchstabe|satz)\b\.?\s).*$", "", said, flags=re.I)
    key = re.sub(r"[\s_^]+", "", said).lower()
    return key if re.fullmatch(r"\d+[a-z]*", key) else ""


def _covers(label: str, key: str) -> bool:
    """Whether a heading of several repealed articles, "Art. 226a–226d" or "Art. 5 und 6", holds this one."""
    named = re.search(r"(\d+)\s*([a-z]*)\s*(–|-|und|et|e|,)\s*(\d*)\s*([a-z]*)\s*$", label)
    if not named:
        return False
    cut = lambda k: (int(re.match(r"\d+", k)[0]), k.lstrip("0123456789"))  # noqa: E731
    first, last = (int(named[1]), named[2]), (int(named[4] or named[1]), named[5])
    return first <= cut(key) <= last if named[3] in "–-" else cut(key) in (first, last)


def units_of(text: Text, article: str) -> list[Unit]:
    """The article, or the final part or annex: "329g", "Anhang I Art. 5", "Übergangsbestimmungen 16. Dezember 2005 Art. 2", "SchlT 1"."""
    if key := _number(article):
        own = [u for u in text.units if u.part is None and u.id.startswith("art_")]
        return [u for u in own if article_key(u.id) == key] or [u for u in own if _covers(u.label, key)]
    if exact := [u for u in text.units if u.id == article]:
        return exact
    named = re.fullmatch(r"(?P<part>\D.*?)(?:[\s,]+(?:Art\w*\.?\s*)(?P<article>\d+\s*\w*)|(?P<bare>(?<=SchlT)\s+\d+\w*))?", article.strip(), re.I)
    if not named:
        return []
    asked = [_PARTS.get(w, w) for w in re.findall(r"\w+", named["part"].lower())]
    inner = _number(named["article"] or named["bare"] or "")

    def fits(title: str) -> bool:
        have = re.findall(r"\w+", title.lower())
        return bool(have) and all(any(h == w or len(w) > 5 and h[:12] == w[:12] for h in have) for w in asked)

    parts = [u for u in text.units if u.part is not None and fits(part_title(u.part))]
    return [u for u in parts if article_key(u.id) == inner] if inner else parts


# ---------------- the wording on a day ----------------


@dataclass(frozen=True)
class Wording:
    state: str
    printed: str
    plain: str
    units: tuple[Unit, ...] = ()
    text: Text | None = None
    version: Version | None = None
    unread: str = ""  # why the words of this day are not known here
    doubts: tuple[str, ...] = ()


def version_of(act: Act, versions: list[Version], day: str) -> tuple[Version | None, str]:
    """(the version of a day, why there is none that can be read). Two can hold on one day: the later one counts."""
    if act.ends and act.ends <= day:
        day = max((v.begins for v in versions if v.begins < act.ends), default=day)
    begun = [v for v in versions if v.begins <= day]
    if not begun:
        return None, f"Fedlex has no version of the act for {_law._iso_date(day)}" + (f"; its first one is of {_law._iso_date(versions[0].begins)}" if versions else "")
    last = begun[-1]
    if last.ends and last.ends < day:
        return None, f"the last version of the act before {_law._iso_date(day)} ends on {_law._iso_date(last.ends)}, and none follows it"
    if len(begun) > 1 and begun[-2].begins == last.begins:
        return None, f"Fedlex has two versions of the act that both begin on {_law._iso_date(last.begins)}"
    if "xml" not in last.files:
        pdf = next((last.files[f] for f in ("pdf-a", "pdf", "docx", "doc") if f in last.files), "")
        where = f"open the official file {pdf}" if pdf else f"it is not there in this language, look at {last.uri.replace(DATA, WEB)}"
        return None, f"the text for {_law._iso_date(day)} (version of {_law._iso_date(last.begins)}) cannot be read by this program: {where}"
    return last, ""


def _squeezed(lines: Iterable[str]) -> str:
    """The files were made by two converters, which differ in white space, table cells and the dots of a repealed paragraph."""
    return re.sub(r"[\s|]+", "", "".join(lines)).replace("...", "…")


def _state(unit: Unit, day: str) -> tuple[str, list[str]]:
    """(state of a provision in the version of a day, marks)."""
    told = " ".join(n.text for n in unit.notes)
    if not re.search(r"\w", re.sub(r"(?m)^\s*\d+\s", "", "\n".join(unit.lines))):
        if _ELSEWHERE.search(told):
            return "in_force", ["CHECK: the words are not printed here, only in the official gazette, see the note"]
        if _REPEALED.search(told):
            since = max(_dates(_STARTS, told), default="")
            return "not_in_force", [f"NOT IN FORCE on this date: repealed{f' from {since}' if since else ''}"]
        return "not_in_force", ["NOT IN FORCE on this date: Fedlex prints no words, see the note"]
    whole = " ".join(n.text for n in (*unit.notes, *unit.notes_above))
    starts, ends = _dates(_STARTS, whole), _dates(_ENDS, whole)
    if late := [d for d in starts if d > day]:
        return "in_force", [f"CHECK: a note gives {max(late)} as the start of a part of these words"]
    if ends and max(ends) < day and max(starts, default="") <= max(ends):
        return "in_force", [f"CHECK: a note limits these words, or a part of them, to {max(ends)}"]
    return "in_force", []


def _printed(unit: Unit, marks: Iterable[str], signed: bool = True) -> str:
    notes = [f"{NOTE}{f'at {n.place}: ' if n.place else ''}{n.text}" for n in unit.notes]
    head = heading(f"{unit.id} — {unit.label}{f': {unit.title}' if unit.title else ''}", filter(None, marks))
    return "\n".join([head, *([line for line in unit.lines if signed or not _SIGNED.search(line)] or ["[no words on this date]"]), "", *notes]).rstrip()


def _label(article: str) -> str:
    return f"Art. {_number(article)}" if _number(article) else article


def _none(article: str, state: str, mark: str, **more: Any) -> Wording:
    name = re.sub(r"\W+", "_", article).strip("_")
    return Wording(state, heading(f"{name} — {_label(article)}", [mark]) + "\n[no words on this date]", state, **more)


def _read(act: Act, text: Text, version: Version, units: list[Unit], day: str) -> Wording:
    state, mark = act.status(day)
    printed, plain, doubts, states = [], [], [], []
    for u in units:
        own, marks = _state(u, day)
        states.append(own)
        doubts += [f"{u.label}: {m.removeprefix('CHECK: ')}" for m in marks if m.startswith("CHECK")]
        printed.append(_printed(u, [mark, *marks, f"text of the act since {version.begins}" if own == "in_force" else ""]))
        plain += [own, _squeezed(u.lines)]
    if mark.startswith("CHECK"):
        doubts.append(mark.removeprefix("CHECK: "))
    state = state if state != "in_force" else "in_force" if "in_force" in states else "not_in_force"
    return Wording(state, "\n\n".join(printed), "\n".join([state, *plain]), tuple(units), text, version, "", tuple(doubts))


@dataclass
class Book:
    """An act with its versions. Each text is fetched once."""

    act: Act
    lang: str
    versions: list[Version] = field(default_factory=list)
    texts: dict[str, Text] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.versions = _site().versions(self.act.uri, LANGUAGES[self.lang])

    def text(self, version: Version) -> Text:
        if version.uri not in self.texts:
            self.texts[version.uri] = _site().text(version.files["xml"])
        return self.texts[version.uri]

    def wording(self, article: str, day: str) -> Wording:
        state, mark = self.act.status(day)
        if state in ("not_published", "not_yet_in_force"):
            return _none(article, state, mark)
        version, why = version_of(self.act, self.versions, day)
        if version is None:
            w = _none(article, "unknown", "CHECK: the words of this date could not be read, see the open point", unread=why)
            # Two days that could not be read must never look like two days with the same words.
            return replace(w, printed=w.printed.replace("[no words on this date]", f"[the words of {_law._iso_date(day)} could not be read]"))
        text = self.text(version)
        if units := units_of(text, article):
            return _read(self.act, text, version, units, day)
        return _none(article, "not_in_force", "NOT IN FORCE on this date: the act has no such provision in the version of this date", text=text, version=version)

    def page(self, version: Version | None, unit: Unit | None = None) -> str:
        path = (version.uri if version else self.act.uri).replace(DATA, WEB)
        return f"{path}/{self.lang}" + (f"#{unit.id}" if unit else "")


# ---------------- changes ----------------


@dataclass(frozen=True)
class Amendment:
    by: str  # eli/oc/2023/680
    date: str


def _mine(change: Change, key: str) -> bool:
    return bool(key) and change.provision.startswith("art_") and article_key(change.provision) == key


def _from_notes(notes: Iterable[Note]) -> list[Amendment]:
    """The acts of the official gazette that the notes name, each with the start told just before it."""
    out = []
    for n in notes:
        for said, uri in n.refs:
            if uri.startswith(DATA + "eli/oc/") and (starts := _dates(_STARTS, said)):
                out.append(Amendment(_gazette(uri), starts[-1]))
    return out


def _gazette(uri: str) -> str:
    named = re.match(r"eli/oc/[^/]+/[^/]+", uri.removeprefix(DATA))
    return named[0] if named else uri.removeprefix(DATA)


def _own_rules(act: Act, texts: list[Text], amendments: list[Amendment], key: str, young: bool) -> tuple[list[Unit], set[str]]:
    """(final provisions of the act on these changes, on this article or, for a young act, on its own start; the changes they are about)."""
    wanted = {a.by for a in amendments}
    out: dict[str, Unit] = {}
    covered: set[str] = set()
    for text in texts:
        for u in text.units:
            if u.key in out or not any(_FINAL.search(h) for h in u.headings) or _OTHER_ACTS.search(u.title) or not re.search(r"\w", "".join(u.lines)):
                continue
            about = {_gazette(uri) for n in (*u.notes, *u.notes_above) for _, uri in n.refs if "/eli/oc/" in uri} & wanted if u.part is not None else set()
            names = u.part is not None and key and re.search(rf"(?<![\w.]){key}(?!\w)", " ".join(u.lines))
            if about or names or young and u.part is None:
                out[u.key] = u
                covered |= about
    return list(out.values()), covered


def _gazette_rules(amendments: list[Amendment], first: str, covered: set[str], lang: str) -> tuple[list[tuple[str, str, list[str]]], dict[str, bool]]:
    """([(changing act, title, its provisions on the start)], what could not be read)."""
    order = sorted({a.by: a.date for a in amendments}.items(), key=lambda a: a[1], reverse=True)
    gaps: dict[str, bool] = {}
    if left := order[MAX_RULES:]:
        gaps[f"these acts, which changed the provision, were not read: {', '.join(WEB + by for by, _ in left)}"] = False
    found = _site().published([DATA + by for by, _ in order[:MAX_RULES]], LANGUAGES[lang])
    out = []
    for by, date in order[:MAX_RULES]:
        title, files = found.get(DATA + by, ("", {}))
        if "xml" not in files:
            if by not in covered:
                where = files.get("pdf-a") or files.get("pdf") or f"{WEB}{by}/{lang}"
                gaps[f"{title or by}, which changed the provision from {_law._iso_date(date)}, cannot be read by this program: look for its transitional provisions in {where}"] = date > first
            continue
        units = [u for u in _site().text(files["xml"]).units if not _AMENDS.search(" ".join(u.lines[:1])) and (any(_FINAL.search(h) for h in u.headings) or _FINAL.search(" ".join(u.lines[:1])) or _BEGINNING.search(" ".join(u.lines)))]
        out.append((by, title, [_printed(u, [], signed=False) for u in units if u.lines and u.id != "preamble"]))
    return out, gaps


# ---------------- commands ----------------


def find_laws(query: str) -> list[dict[str, str]]:
    """Laws by the words of their title in German, French or Italian, or by their abbreviation. Those in force come first."""
    said = re.findall(r"[\w.'’-]+", query.lower())
    if not said:
        return []
    # "or" is in half of all titles: a word of three letters has to stand alone, one of four has to begin there.
    edge = r"(^|[^a-zà-ÿ])"
    has = " && ".join(f"REGEX(STR(?title), {quoted(edge + re.escape(w) + (r'($|[^a-zà-ÿ])' if len(w) < 4 else ''))}, \"i\")" if len(w) < 5 else f"CONTAINS(LCASE(STR(?title)), {quoted(w)})" for w in said)
    rows = _site().ask(f"""SELECT DISTINCT ?act ?title ?short ?state ?ends ?number ?old ?lang {{ VALUES ?lang {{ {' '.join(f'<{LANGUAGE}{code}>' for code in LANGUAGES.values())} }}
        ?text jolux:language ?lang ; jolux:title ?title . ?act jolux:isRealizedBy ?text ; a jolux:ConsolidationAbstract ; jolux:inForceStatus ?state .
        OPTIONAL {{ ?text jolux:titleShort ?short }} FILTER(({has}) || LCASE(STR(?short)) = {quoted(query.lower().strip())})
        OPTIONAL {{ ?act jolux:dateNoLongerInForce ?ends }} OPTIONAL {{ ?act jolux:historicalLegalId ?old }} OPTIONAL {{ ?act jolux:classifiedByTaxonomyEntry ?e . ?e skos:notation ?number }} }}""")
    order = list(LANGUAGES.values())
    acts: dict[str, dict[str, str]] = {}
    for r in sorted(rows, key=lambda r: order.index(r["lang"].rpartition("/")[2])):
        acts.setdefault(r["act"], r)
    out = []
    for uri, r in acts.items():
        over = r["state"].endswith("/3")
        number = r.get("number") or r.get("old") or ""
        # The number of a repealed act can be the one of its successor by now.
        name = f"ch/{number}" if number and not over else f"ch/{uri.removeprefix(DATA + 'eli/')}"
        title = plain_title(r["title"])
        rank = (over, (r.get("short") or "").lower() != query.lower().strip() and not re.search(rf"\({re.escape(query.strip())}[,)]", title, re.I), bool(re.search(r"\b(?:Änderung|Aufhebung|modification|modifica)\b", title)), number.startswith("0."), number.count("."), len(title))
        out.append((rank, {"id": name, "title": title, "citation_url": uri.replace(DATA, WEB), **({"vigencia_agotada": "S", "ended": day8(r.get("ends", ""))} if over else {})}))
    return [row for _, row in sorted(out, key=lambda o: o[0])]


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"No Swiss federal law has {a.query!r} in its title", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def _request(a: argparse.Namespace) -> tuple[Act, str]:
    found = recognise(a.id)
    if found is None or found.source != "ch":
        die(f"{a.id!r} is not a Swiss law: write ch/ and its number in the Systematic Compilation (SR/RS), such as ch/220, or its address on fedlex.admin.ch. Find it with `fazan search --in ch WORDS`", EXIT_USAGE, tool=TOOL)
    anchor = found.provision.removeprefix("#")
    article = a.article or (anchor if not re.fullmatch(r"art_[\w-]+", anchor) else _number(re.sub(r"_", "", anchor[4:])) or anchor)
    return _act(found.id.removeprefix("ch/")), article


def _missing(book: Book, article: str, read: Iterable[Wording]) -> None:
    """Ends the run when no version read has the provision."""
    texts = [w for w in read if w.version]
    if texts and not any(w.units for w in texts):
        old = " Older versions cannot be read by this program." if any(w.unread for w in read) else ""
        die(f"{book.act.id} has no provision {article!r} in the versions of {', '.join(sorted({_law._iso_date(w.version.begins) for w in texts}))}.{old} Look at {book.page(None)}", EXIT_NOT_FOUND, tool=TOOL)


def _pending(changes: list[Change], version: Version, day: str, key: str) -> list[str]:
    """Changes in force by the day that began after the version did, so that its text cannot hold them."""
    return [
        f"{_gazette(c.by)}: {c.provision.rstrip('_')} changed from {_law._iso_date(c.date)}"
        for c in changes
        if version.begins < c.date <= day and c.kind in ("1", "2", "5", "6") and (not key or _mine(c, key) or not c.provision.startswith("art_"))
    ]


def cmd_text(a: argparse.Namespace) -> None:
    act, article = _request(a)
    dated = re.search(r"/(\d{8})(?=[/#]|$)", a.id)  # the day and the language of an address count
    day = _law._check_date8(a.as_of or (dated[1] if dated else None), "--as-of") or _law._today8()
    if spoken := re.search(r"/(de|fr|it)/?(?=#|$)", a.id):
        a.lang = a.lang or spoken[1]
    a.lang = a.lang or "de"
    book = Book(act, a.lang)
    if act.status(day)[0] in ("not_published", "not_yet_in_force"):
        die(f"{act.id} was not in force on {_law._iso_date(day)}: it starts on {_law._iso_date(act.starts) if act.starts else 'a day Fedlex does not give'}" + (f". The number was then the one of {before}" if (before := act.also(day, day)) else ""), EXIT_NOT_FOUND, tool=TOOL)
    version, why = version_of(act, book.versions, day)
    if version is None:
        die(f"{act.id}: {why}. This does not say that the act was not in force", EXIT_UPSTREAM, tool=TOOL)
    text = book.text(version)
    if article:
        found = book.wording(article, day)
        if not found.units:
            _missing(book, article, [found, *([book.wording(article, _law._today8())] if day != _law._today8() else [])])
    else:
        found = _read(act, text, version, text.units, day)
        if not found.units:
            die(f"Fedlex sent a text of {act.id} without any provision; open {book.page(version)}", EXIT_UPSTREAM, tool=TOOL)
    missing = _pending(_site().changes(act.uri), version, day, _number(article))
    title = _title(act, a.lang)
    label = found.units[0].label if article and found.units else article
    gaps = list(found.doubts)
    if not article and len(gaps) > 1:  # each heading says it
        gaps = [f"{len(gaps)} provisions are marked CHECK in their heading"]
    for told in (*(f"NOT IN THIS TEXT: {m}" for m in missing), *gaps, *([] if found.state == "in_force" else [found.state.replace("_", " ").upper()])):
        info(f"WARNING: {act.id}: {told}", tool=TOOL)
    page = book.page(version, found.units[0] if article and found.units else None)
    head = [f"# {title}{f', {label}' if article else ''}", "", f"- **Act:** `{act.id}`", f"- **Citation URL:** {page}", f"- **Text of:** {_law._iso_date(day)}, version of the act from {_law._iso_date(version.begins)}", f"- **Source:** {_law.CREDITS['ch']}"]
    head += [f"- **WARNING, not in this text:** {m}" for m in missing] + [f"- **WARNING:** {g}" for g in gaps]
    write_artifact(
        a.out,
        safe_filename(f"{act.id}{f'_{label}' if article else ''}{f'_{a.lang}' if a.lang != 'de' else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", found.printed]) + "\n",
        kind="law",
        source_url=text.url,
        retrieved_at=text.retrieved,
        source_bytes=text.body,
        citation_url=page,
        version_or_as_of=day,
        extra={"id": act.id, "jurisdiction": "ch", "official": True, "article": label or None, "text_language": a.lang, "act_status": found.state, "gaps": gaps, "unmerged_changes": missing},
    )


def _title(act: Act, lang: str) -> str:
    return _site().published([act.uri], LANGUAGES[lang]).get(act.uri, ("", {}))[0] or act.id


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    act, article = _request(a)
    if not article:
        die(f"which provision? For example `fazan compare {act.id} 1` or `fazan compare {act.id} \"Anhang 1\"`", EXIT_USAGE, tool=TOOL)
    book, key = Book(act, a.lang), _number(article)
    found = {day: book.wording(article, day) for day in sorted(set(days.values()))}
    _missing(book, article, found.values())
    first, last = min(found), max(found)
    recent = str(int(first) - applicable.RECENT)
    register = [c for c in _site().changes(act.uri) if _mine(c, key)]
    units = [u for w in found.values() for u in w.units]
    label = next((u.label for w in reversed(found.values()) for u in w.units), _label(article)) if len({u.key for u in units}) < 2 or key else article
    changes = list(dict.fromkeys([*(Amendment(_gazette(c.by), c.date) for c in register if c.date), *_from_notes(n for u in units for n in (*u.notes, *u.notes_above))]))
    near = [c for c in changes if recent < c.date <= last]

    gaps: dict[str, bool] = {}
    notes: list[str] = []
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
        if w.unread:
            known = sorted({_law._iso_date(c.date) for c in changes if c.date > day})
            gaps[f"{w.unread}. Compare it by eye" + (f"; Fedlex names changes of this provision after that day, from {', '.join(known)}" if known else "")] = True
        gaps |= {f"on {_law._iso_date(day)}: {doubt}": False for doubt in w.doubts}
        if w.version:
            # Such words are not the law of the day, however equal they are: True, which makes the comparison incomplete.
            gaps |= {f"the text for {_law._iso_date(day)} does not hold this change yet: {m}. Read it": True for m in _pending(register, w.version, day, key)}
    gaps |= {f"Fedlex lists a change of this provision by {WEB}{_gazette(c.by)} without a date: read when it starts": True for c in register if not c.date}
    names = {day: [n for n, d in days.items() if d == day] for day in found}
    body = [line for words, same in by_words.items() for line in (*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", words, "")]

    read = [(day, w) for day, w in found.items() if not w.unread]
    for (before, one), (after, two) in zip(read, read[1:]):
        between = [c for c in changes if before < c.date <= after]
        if one.units and two.units and one.state == two.state == "in_force":
            if one.plain != two.plain and not between:
                gaps[f"the words of {_law._iso_date(before)} and {_law._iso_date(after)} are not the same, but Fedlex names no act that changed them: compare them, it can be a word changed in the whole act or a correction by the editors"] = False
            elif one.plain == two.plain and between and any(before < c.date <= after and c.kind in ("1", "2") for c in register):
                gaps[f"Fedlex lists a change from {_law._iso_date(between[-1].date)} ({WEB}{between[-1].by}), but these words are the same before and after: it can concern another language, all three bind equally"] = False
    if later := sorted({c.date for c in changes if c.date > days["today"]}):
        notes.append(f"this provision changes again from {_law._iso_date(later[0])}: a future wording is not shown here")
    if others := act.also(first, last):
        gaps[f"on dates of this case the number {act.id.removeprefix('ch/')} was also the one of {others}: compare that act too"] = False
    if a.lang == "de":
        notes.append("German text. The French and Italian ones bind equally: `fazan law ch text NUMBER --article A --lang fr`")

    texts = list({w.text.url: w.text for _, w in reversed(read) if w.text}.values())
    own, covered = _own_rules(act, texts, near, key, bool(act.starts) and act.starts > recent)
    own = [u for u in own if u.key not in {x.key for x in units}]
    gazette, unread = _gazette_rules(near, first, covered, a.lang)
    gaps |= unread
    title = _title(act, a.lang)
    rules = [(act.id, title, [_printed(u, []) for u in own]), *gazette]
    # A rule that names a day after the first event can still send the case to the older words, however equal they are.
    said = [line for law, _, held in rules for part in held for line in part.splitlines() if not line.startswith((">", "#"))]
    later_rule = bool(near) and any(first < d for d in applicable.rule_dates("\n".join(said)))
    page = book.page(found[last].version, next(iter(found[last].units), None))
    return applicable.Comparison(
        act=act.id,
        article=label,
        title=f"{title}, {label}",
        body=[*body, RULES, "", *(line for law, name, held in rules if held for line in (f"## {law}: {name}", "", *(part + "\n" for part in held)))],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({w.plain for _, w in read}) > 1 or later_rule,
        changing_acts=[{"id": law, "rules": len(held)} for law, _, held in rules if held],
        gaps=gaps,
        source_url=texts[0].url if texts else page,
        citation_url=page,
        notes=notes,
        recent=[law for law, _, held in rules if held],
        own={"text_language": a.lang},  # `lang` is the one of an EU text
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("ch", help="Swiss federal law from Fedlex: acts, ordinances and treaties, in German, French or Italian").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by the words of its title, or by its abbreviation")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day (for most acts from 2021 on)")
    p.add_argument("id", help="ch/220 (ch/ and the SR number), or an address on fedlex.admin.ch")
    p.add_argument("--article", help='329g, "Anhang 1", "Übergangsbestimmungen 16. Dezember 2005 Art. 2"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--lang", choices=list(LANGUAGES), help="default: the one of the address, or de")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the transitional provisions", comparison)
    p.add_argument("id")
    p.add_argument("--article")
    p.add_argument("--lang", default="de", choices=list(LANGUAGES), help="`fazan compare` uses German")
