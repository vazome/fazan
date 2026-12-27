"""Portuguese law from Diário da República, the consolidated texts: `fazan law pt search|text|applicable`.

The site shows an act as it was *published* by a day: words that start in May stand there from the day of April on which the
gazette printed them. So the wording of a day is worked out here, from the list of changes with the start of each one. The
consolidated texts have no legal value, and most acts have none.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from functools import cached_property
import re
from typing import Any, Iterable
import unicodedata

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, now_iso, safe_filename, write_artifact
from fazan.act import PT_ELI, recognise
from fazan.dr import ROOT, WEB, Site, day8, plain
from fazan.passages import RULES, SECTION, heading, note

TOOL = "law"
NOTE = note("Diário da República")
LEFT_OUT = "[the provisions quoted here are left out]"
MAX_RULES = 8  # changing acts read for the rules of one comparison
MAX_DAYS = 8  # states of the act read to print a whole act as it stood on one day

_WORDING, _ENDS, _NO_CHANGE = {"Altera", "Adita", "Retifica", "Rectifica"}, {"Revoga", "Elimina", "Caduca"}, {"Nota", "Entrada Vigor"}
_FROM = re.compile(r"(?:em vigor|efeitos) a partir de (\d{4}-\d\d-\d\d)")
_EFFECTS = re.compile(r"efeitos a partir de (\d{4}-\d\d-\d\d)")
_FINAL = re.compile(r"transit[óo]ri|aplicação (?:da lei )?no tempo|aplicação temporal|entrada em vigor|início de vigência|produção de efeitos|\bvigência\b|regime de aplicação|salvaguarda", re.I)
_BEGINNING = re.compile(r"\b(?:presente|esta) (?:lei|diploma|decreto(?:-lei)?|portaria)\b[^.]{0,80}\b(?:entra(?:rá)? em vigor|produz(?:irá)? efeitos|aplica-se)|\bentra(?:m|rá)? em vigor\b", re.I)
_SIGNED = re.compile(r"^(?:Aprovad[ao] em|Promulgad[ao] em|Visto e aprovado|Publique-se)\b")
_MONTHS = {name: n % 12 + 1 for n, name in enumerate("janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split())}


def _site() -> Site:
    return Site(lambda url, **how: cached_get(url, **{"timeout": 90.0, "ttl_s": _law.FRESH_S, "min_interval_s": 1.0, "tool": TOOL, **how}), TOOL)


def _shift(day: str, days: int) -> str:
    return (date.fromisoformat(_law._iso_date(day)) + timedelta(days=days)).strftime("%Y%m%d")


def _slug(kind: str) -> str:
    """decreto-lei for "Decreto-Lei", acordao-tribunal-constitucional for "Acórdão do Tribunal Constitucional"."""
    bare = "".join(c for c in unicodedata.normalize("NFD", kind.lower()) if not unicodedata.combining(c))
    return "-".join(w for w in re.findall(r"[a-z]+", bare) if w not in ("de", "da", "do", "das", "dos"))


# ---------------- provisions by their names ----------------


def _name(told: str) -> str:
    """252-b for "Artigo 252.º-B", "art. 252 B" and "252-B"; other names keep their words: anexoi, tituloii."""
    bare = "".join(c for c in unicodedata.normalize("NFD", told.lower().replace("º", "").replace("°", "")) if not unicodedata.combining(c))
    bare = re.sub(r"^\s*(?:artigos?|arts?)\b\.?\s*", "", bare)
    if number := re.fullmatch(r"(\d+)[\s.]*(?:-?\s*([a-z]{1,2}))?[\s.]*", bare):
        return number[1] + (f"-{number[2]}" if number[2] else "")
    return re.sub(r"[^a-z0-9]", "", bare)


def _names(text: str, name: str) -> bool:
    """Whether a text of the editors names this article: "os arts. 34.º a 62.º" names the 40th too."""
    if not (own := re.fullmatch(r"(\d+)(?:-(\w+))?", name)):
        return False
    said = re.sub(r"\bn(?:\.?\s?[ºo°]s?|\.os)\.?\s*\d+(?:(?:,| e| a) \d+(?!\.?º))*", "", text)
    for first, letter, last in re.findall(r"(?<![\d/])(\d+)\.?º(?:-([A-Z]{1,2})\b)?(?: a (\d+)\.?º)?", said):
        if last and int(first) <= int(own[1]) <= int(last) or first == own[1] and letter.lower() == (own[2] or ""):
            return True
    return False


@dataclass(frozen=True)
class Unit:
    """A provision, or the heading of a part, in one state of the act."""

    label: str
    title: str
    path: tuple[str, ...]  # the parts it stands in: ("Anexo", "Livro I", "Título II")
    text: str
    version: str
    published: str
    state: int  # 6 valid, 4 repealed, 2 suspended, 3 unconstitutional; 1 and 5 are not in use
    kind: int
    told: str  # who changed it and from when. In the first state of the act this can speak of a later change
    notes: tuple[str, ...]
    id: str = ""

    @cached_property
    def area(self) -> str:
        """The annex it stands in: many codes are the annex of a law with articles of its own."""
        return " > ".join(p for p in self.path if p.lower().startswith("anexo"))

    @cached_property
    def key(self) -> tuple[str, str]:
        return _name(self.area), _name(self.label)

    @property
    def is_article(self) -> bool:
        return self.label.lower().startswith("art")


def _units(rows: list[dict[str, Any]]) -> list[Unit]:
    out: list[Unit] = []
    taken: Counter[str] = Counter()
    try:
        for row in rows:
            place, words = row["ConsolidacaoFragmento"], row["FragmentoVersao"]
            path = [p.strip() for p in place["FullName"].split(" > ")]
            unit = Unit(
                path[-1], plain(words["Epigrafe"] or ""), tuple(p for p in path[:-1] if p != "Diploma"), plain(words["Texto"]), str(words["Id"]), day8(words["DataVersao"]), int(words["VersaoEstadoId"]),
                int(place["GrupoTipoModificacaoEnumId"]), plain(place["AssociacaoDescription"] or "").replace("[L]", "").replace("[/L]", ""), tuple(" ".join(plain(n).split()) for n in row["Nota"]["List"]),
            )
            stem = "_".join(re.findall(r"\w+", f"{unit.area} {'' if not unit.is_article else 'art'} {_name(unit.label) or 'x'}".lower())) if unit.area or unit.is_article else _name(unit.label) or "x"
            taken[stem] += 1
            out.append(replace(unit, id=f"{stem}__{taken[stem]}" if taken[stem] > 1 else stem))
    except (KeyError, TypeError, ValueError, AttributeError) as why:
        die(f"diariodarepublica.pt sent provisions in a form not known here ({type(why).__name__} {why}): this says nothing about the law", EXIT_UPSTREAM, tool=TOOL)
    return out


@dataclass(frozen=True)
class Change:
    """One change of one provision."""

    kind: str  # Altera, Adita, Retifica, Revoga, Suspende, Nota, ...
    by: str  # "Lei n.º 13/2023"
    link: str  # /dr/detalhe/lei/13-2023-211340863
    published: str
    starts: str  # "" when the site gives no day
    version: str
    key: tuple[str, str]
    title: str = ""
    dated: bool = True  # whether the list is clear on the start
    placed: bool = True  # whether the list says in which part the provision stands. Of an inserted one it often does not
    text: str | None = None  # the words, when they were read on their own
    told: str = ""
    effects: str = ""


def _changes(rows: list[dict[str, Any]]) -> list[Change]:
    """Every change of every provision, in the order in which they were published."""
    out = []
    try:
        for act in rows:
            by = f"{act['TipoDiploma']} n.º {act['Numero']}" if act["Numero"] else f"{act['TipoDiploma']} of {act['DataPublicacao']}"
            for c in act["ModificacaoList"]["List"]:
                place = c["PathDestinoModificacao"] or ""
                area = " > ".join(p for p in place.split(" > ") if p.lower().startswith("anexo"))
                name = c["FragmentoDestinoModificacao"] or c["IdentificacaoFragmento"]
                out.append(Change(c["TipoModificacao"], by, act["LinkSitemap"], day8(act["DataPublicacao"]), day8(c["DataEntradaVigor"]), str(c["FragmentoVersaoDestinoId"]), (_name(area), _name(name)), plain(c["Epigrafe"] or ""), placed=place != "Diploma"))
    except (KeyError, TypeError, AttributeError) as why:
        die(f"diariodarepublica.pt listed the changes in a form not known here ({type(why).__name__} {why}): this says nothing about the law", EXIT_UPSTREAM, tool=TOOL)
    if any(not c.published for c in out):
        die("diariodarepublica.pt lists a change without the day it was published: this says nothing about the law", EXIT_UPSTREAM, tool=TOOL)
    merged: dict[tuple[str, str, tuple[str, str]], list[Change]] = {}
    for c in sorted(out, key=lambda c: c.published):  # the list comes newest first; `sorted` keeps the order within a day
        merged.setdefault((c.kind, c.version, c.key), []).append(c)
    # The list can hold one wording several times with several first days. Then only the day printed with the wording counts.
    return [replace(same[0], starts=min(days) if len(days := {c.starts for c in same if c.starts}) == 1 else "", dated=len({c.starts for c in same}) == 1) for same in merged.values()]


def _of(unit: Unit, changes: list[Change], units: list[Unit]) -> list[Change]:
    """The changes of a provision. One whose place the list leaves out belongs to the provision with its words, its title, or its name alone."""
    named = [u for u in units if u.key[1] == unit.key[1]]

    def mine(c: Change) -> bool:
        if c.placed or c.key[1] != unit.key[1]:
            return c.key == unit.key
        if owner := next((u for u in named if u.version == c.version), None) or next((u for u in named if _squeezed(u.title) == _squeezed(c.title)), None):
            return owner.key == unit.key
        return True  # it may be this one: its words then have to be found

    return [c for c in changes if mine(c)]


def _began(told: str, published: str) -> str:
    """The first day of an act: as the editors write it, or as its own last article counts it. "" when neither can be read here."""
    if found := re.match(r"\s*(\d{4}-\d\d-\d\d)\b", told):
        return day8(found[1])
    if re.search(r"\b(?:salvo|exce[pç]|sem prejuízo|artigos?\b|com exce)", told, re.I):
        return ""
    if re.search(r"dia (?:imediatamente )?(?:seguinte|imediato) (?:ao|à) d[ao] (?:sua )?publicação", told):
        return _shift(published, 1)
    if found := re.search(r"(\d+) dias (?:após|depois)(?: d?[ao])?(?: data d[ao])?(?: sua)? publicação", told):
        return _shift(published, int(found[1]))
    if re.search(r"(?:primeiro|1\.?º) dia do mês seguinte ao da (?:sua )?publicação", told):
        return _shift(published[:6] + "28", 4)[:6] + "01"
    if found := re.search(r"(\d{1,2})(?:\.?º)? de (\w+) de (\d{4})", told):
        return f"{found[3]}{_MONTHS[found[2].lower()]:02d}{int(found[1]):02d}" if found[2].lower() in _MONTHS else ""
    return ""


# ---------------- the act ----------------


@dataclass
class Law:
    id: str
    kind: str
    key: str  # 2009-34546475
    site: Site
    about: dict[str, Any]
    title: str = ""
    published: str = ""
    law: str = ""
    page: str = ""
    being_updated: bool = False
    states: dict[str, list[Unit]] = field(default_factory=dict)
    first: tuple[bytes, str, dict[str, str]] = (b"", "", {})

    @property
    def url(self) -> str:
        return f"{ROOT}legislacao-consolidada/{self.kind}/{self.key}"

    def state(self, published_by: str) -> list[Unit]:
        """The act with everything published by a day. Before its own publication the site would answer with its first words."""
        day = max(published_by, self.published)
        if day not in self.states:
            self.states[day] = _units(self.site.provisions(self.kind, self.key, _law._iso_date(day), self.about))
            self.first = self.first if self.first[0] else self.site.last
        return self.states[day]

    @cached_property
    def changes(self) -> list[Change]:
        return _changes(self.site.changes(self.key, self.law, _law._iso_date(_law._today8())))

    @cached_property
    def analysis(self) -> tuple[dict[str, Any], list[dict[str, Any]], bool]:
        return self.site.analysis(self.kind, self.page, self.law)

    @cached_property
    def starts(self) -> str:
        if day := _began(str(self.analysis[0].get("DataEntradaVigor") or ""), self.published):
            return day
        own = [u for u in self.state(self.published) if u.is_article and not u.area and re.search(r"entrada em vigor|vigência", u.title, re.I)]
        return _began(own[0].text, self.published) if len(own) == 1 else ""

    @cached_property
    def ends(self) -> tuple[str, str]:
        """(first day it is no longer in force, the act that ended it)."""
        ended = [c for c in self.changes if c.key == ("", "diploma") and c.kind in _ENDS]
        return (ended[-1].starts, ended[-1].by) if ended else ("", "")

    @property
    def end_unknown(self) -> bool:
        return bool(self.ends[1]) and not self.ends[0]

    def status(self, day: str) -> tuple[str, str]:
        """(state of the act on a day, what the headings have to say about it)."""
        if day < self.published:
            return "not_published", f"NOT YET IN FORCE on this date: the act was published on {self.published}"
        if self.starts and day < self.starts:
            return "not_yet_in_force", f"NOT YET IN FORCE on this date: the act starts {self.starts}"
        if self.ends[0] and self.ends[0] <= day:
            return "not_in_force", f"ACT NOT IN FORCE since {self.ends[0]}"
        if self.end_unknown:
            return "unknown", f"CHECK: {self.ends[1]} repeals this act, and the site gives no day"
        if not self.starts and day < _shift(self.published, 365):
            return "in_force", f"CHECK: the act was published on {self.published} and the day it starts could not be read: see its last articles"
        return "in_force", ""

    def unlisted(self, day: str) -> list[dict[str, str]]:
        """Acts that the editors list as changing this law, published by a day, and that are not worked into its text."""
        held = {c.link.rpartition("-")[2] for c in self.changes} | {self.law}
        out = []
        for row in self.analysis[1]:
            words = str(row.get("Texto") or "")
            if str(row.get("DiplomaLegisId")) not in held and (told := day8(row.get("Data"))) <= day:
                if any(c.published == told and re.search(rf"(?<!\d){re.escape(c.by.rpartition(' ')[2])}(?!\d)", words) for c in self.changes):
                    continue  # an act that is in the text already, listed a second time without a link
                out.append({"by": " ".join(plain(str(row.get("Diploma") or "")).split()) or "an act without a name", "published": told, "told": " ".join(plain(words).split())})
        return out


def _open(kind: str, key: str, name: str) -> Law:
    site = _site()
    about = site.about(kind, key)
    try:
        held = about["ConsolidadaConteudoDetalhe"]
        frag, law = held["DiplomaFrag"], held["DiplomaLegis"]
        number, published, page = str(law["Numero"]), day8(law["DataPublicacao"]), str(law["LinkSitemap"]).rpartition("/")[2]
        title = " ".join(f"{frag['ConteudoTitle'].strip()}: {frag['Designacao'] or plain(law['Sumario'])}".split())
        updated = bool(frag["EmAtualizacao"])
    except (KeyError, TypeError):
        die("diariodarepublica.pt described the act in a form not known here: this says nothing about the law", EXIT_UPSTREAM, tool=TOOL)
    if about.get("IsPublished") is not False and (not frag["ConteudoTitle"].strip() or not published or str(law["Id"]) in ("", "0")):
        die("diariodarepublica.pt left out what the act is: this says nothing about the law", EXIT_UPSTREAM, tool=TOOL)
    if about.get("IsPublished") is False:
        die(f"diariodarepublica.pt has no consolidated text open to the public at {ROOT}legislacao-consolidada/{kind}/{key}. The act itself may exist: look at {WEB}", EXIT_NOT_FOUND, tool=TOOL)
    # The service behind the lasting addresses gives some other act when it does not understand a question.
    if name and [number.partition("/")[0].upper(), key[:4]] != name.split("/")[1:]:
        die(f"diariodarepublica.pt answered {name} with {title}: this says nothing about the law asked for", EXIT_UPSTREAM, tool=TOOL)
    known = f"pt/{kind}/{number.partition('/')[0].upper()}/{key[:4]}" if kind in PT_ELI and re.fullmatch(r"\d+(?:-[A-Z]+\d*)?(?:/\d+)?", number, re.I) else f"pt/{kind}/{key}"
    return Law(known, kind, key, site, about, title, published, str(law["Id"]), page, updated)


def _find(number: str) -> Law:
    """The act of pt/lei/7/2009, or of pt/lei/2009-34546475, the key in the address of its page."""
    _, kind, rest = number.split("/", 2)
    if re.fullmatch(r"\d{4}-\d+", rest):
        return _open(kind, rest, "")
    site = _site()
    where = site.address(f"{PT_ELI[kind]}/{rest}/p/cons/{_law._today8()}/pt/html")
    if found := re.fullmatch(rf"{re.escape(ROOT)}legislacao-consolidada/([a-z-]+)/(\d{{4}}-\d+)", where):
        return _open(found[1], found[2], f"{kind}/{rest}")
    if where.rstrip("/") == WEB:
        die(
            f"diariodarepublica.pt has no consolidated text of {number}: it makes one for a part of the laws only. The act itself may exist and be in force: "
            f"look for it at {WEB}, or at https://data.dre.pt/eli/{PT_ELI[kind]}/{rest}. This program cannot compare it", EXIT_NOT_FOUND, tool=TOOL,
        )
    die(f"diariodarepublica.pt leads {number} to {where}, which is no consolidated text: this says nothing about the law", EXIT_UPSTREAM, tool=TOOL)
    raise AssertionError


# ---------------- the wording on a day ----------------


@dataclass(frozen=True)
class Wording:
    state: str
    printed: str
    plain: str
    unit: Unit | None = None
    change: Change | None = None  # the one that wrote the words; None for the first words
    doubts: tuple[str, ...] = ()
    unread: str = ""


@dataclass(frozen=True)
class Choice:
    """Which change wrote the words of a day."""

    change: Change | None
    marks: tuple[str, ...] = ()
    unsure: str = ""  # an old change without a start: taken as begun, and told
    later: Change | None = None  # published by the day, and not begun


def choose(changes: list[Change], day: str) -> Choice:
    """The last published change that has begun. What the site leaves open becomes a mark."""
    real = [c for c in changes if c.kind not in _NO_CHANGE]
    old = _shift(day, -3 * 365)
    begun = lambda c: bool(c.starts) and max(c.starts, c.effects) <= day or not c.starts and c.published <= old  # noqa: E731
    now = [n for n, c in enumerate(real) if begun(c)]
    waiting = [(n, c) for n, c in enumerate(real) if not begun(c) and c.published <= day]
    marks: list[str] = []
    if not now:
        undated = [c for _, c in waiting if not c.starts]
        if undated:
            return Choice(undated[-1], (f"CHECK: {undated[-1].by} was published on {undated[-1].published} and the site gives no day on which these words start",))
        return Choice(None, later=waiting[0][1] if waiting else None)
    last = now[-1]
    if undated := [c for n, c in waiting if n > last and not c.starts]:
        return Choice(undated[-1], (f"CHECK: {undated[-1].by} was published on {undated[-1].published} and the site gives no day on which these words start",))
    first_words = max((real[n] for n in now), key=lambda c: c.starts or c.published)
    if (first_words.starts or first_words.published) > (real[last].starts or real[last].published):
        marks.append(f"CHECK: {first_words.by}, published before these words, starts after them on {first_words.starts}: see which of the two applies")
    for n, c in waiting:
        if n < last:
            marks.append(f"CHECK: these words may hold a change by {c.by} that starts {c.starts or 'on a day the site does not give'}")
    c = real[last]
    return Choice(c, tuple(marks), "" if c.starts else f"the site gives no day on which the words of {c.by}, published on {_law._iso_date(c.published)}, start", next((w for n, w in waiting if n > last), None))


_NOT_IN = "is not worked into these words"


def _marks(law: Law, unit: Unit | None, choice: Choice, all_of_it: list[Change], unlisted: list[dict[str, str]], day: str) -> tuple[str, list[str]]:
    """(state of a provision on a day, what its heading says)."""
    c = choice.change
    if c and c.kind in _ENDS:
        return "not_in_force", [f"NOT IN FORCE on this date: repealed{f' from {c.starts}' if c.starts else ''} by {c.by}", *choice.marks]
    marks = list(choice.marks)
    if c and c.kind not in _WORDING:
        marks.append(f"CHECK: the site records {c.kind!r} by {c.by} from {c.starts or 'a day it does not give'}, and no end of it")
    elif unit and unit.state == 4 and not law.ends[1] and unit.published <= day:
        # Repealed with the section it stands in: the list names the section only.
        since = _FROM.findall(unit.told)
        if since and day8(since[-1]) <= day or not since and unit.published <= _shift(day, -3 * 365):
            return "not_in_force", [f"NOT IN FORCE on this date: repealed {f'from {day8(since[-1])}' if since else f'by an act published on {unit.published}'}"]
        marks.append(f"CHECK: an act published on {unit.published} repeals this provision{f' from {day8(since[-1])}' if since else ', and the site gives no day'}")
    elif unit and unit.state in (1, 2, 3, 5) or unit and unit.state not in (4, 6):
        marks.append(f"CHECK: the site calls these words {({2: 'suspended', 3: 'unconstitutional'}).get(unit.state, 'not checked yet')}")
    since = c.published if c else law.published
    for n in all_of_it:
        if n.kind == "Nota" and n.by.startswith("Acórdão") and since < n.published <= day:
            marks.append(f"CHECK: {n.by}, published on {n.published}, speaks of this provision: see the note")
    for u in unlisted:
        if since < u["published"] <= day:
            marks.append(f"CHECK: {_short(u['by'])}, published on {u['published']}, concerns this provision and {_NOT_IN}")
    if c:
        marks.append(f"in force since {c.effects if c.effects > c.starts else c.starts}" if c.starts else "in force since unknown")
    else:
        marks.append(f"in force since {law.starts}" if law.starts else f"text of the act since {law.published}")
    return "in_force", marks


def _short(by: str) -> str:
    return re.sub(r"[;\[\]]", " ", by.partition(" - ")[0]).strip()


def _printed(unit: Unit, marks: Iterable[str], words: str, notes: Iterable[str] = ()) -> str:
    label = f"{unit.area}, {unit.label}" if unit.area else unit.label
    head = heading(f"{unit.id} — {label}{f': {unit.title}' if unit.title else ''}", [re.sub(r";", ",", m) for m in marks if m])
    return "\n".join([head, words or "[no words on this date]", *([""] if notes else []), *(NOTE + n for n in notes)])


def _squeezed(text: str) -> str:
    return re.sub(r"\s+", "", text)


@dataclass
class Provision:
    """One provision through time."""

    law: Law
    unit: Unit  # as the act has it now, or had it last
    changes: list[Change]

    def words(self, choice: Choice) -> tuple[Unit | None, str | None]:
        """(the provision, its words); (None, None) when it did not exist yet; words None when they could not be read."""
        if choice.change is not None:
            return self.unit, choice.change.text
        real = [c for c in self.changes if c.kind not in _NO_CHANGE]
        if real and real[0].kind == "Adita":
            return None, None
        if not real and self.unit.published == self.law.published:
            return self.unit, self.unit.text
        unit = next((u for u in self.law.state(self.law.published) if u.key == self.unit.key), None)
        if real:
            return (unit, unit.text) if unit else (None, None)
        # The site copies untouched provisions into later states. Other words than the first ones were changed by an act it does not list.
        return (self.unit, unit.text) if unit and _squeezed(unit.text) == _squeezed(self.unit.text) else (self.unit, None)

    def on(self, day: str) -> Wording:
        state, mark = self.law.status(day)
        if state in ("not_published", "not_yet_in_force"):
            return Wording(state, _printed(self.unit, [mark], ""), state)
        name = self.unit.key[1]
        unlisted = [u for u in self.law.unlisted(day) if _names(u["told"], name) or not re.search(r"\d\.?º", u["told"])]
        choice = choose(self.changes, day)
        unit, words = self.words(choice)
        if unit is None:
            starts = choice.later or next((c for c in self.changes if c.kind not in _NO_CHANGE), None)
            told = f"NOT YET IN FORCE on this date: {starts.by} inserts it from {starts.starts or 'a day the site does not give'}" if starts else "NOT IN FORCE on this date: the act has no such provision"
            return Wording("not_in_force", _printed(self.unit, [told], ""), "not_in_force")
        if words is None:
            why = f"the words of {self.unit.label} on {_law._iso_date(day)}, written by {choice.change.by if choice.change else 'the act itself'}, could not be read"
            return Wording("unknown", _printed(unit, ["CHECK: the words of this date could not be read"], f"[the words of {_law._iso_date(day)} could not be read]"), why, unit, choice.change, unread=why)
        real = [c for c in self.changes if c.kind not in _NO_CHANGE]
        newest = choice.change is (real[-1] if real else None)
        own, marks = _marks(self.law, unit if newest else replace(unit, state=6), choice, self.changes, unlisted, day)
        if newest and _squeezed(words) != _squeezed(self.unit.text):
            marks.insert(0, "CHECK: the site shows other words as the newest ones: look at its page")
        if state != "in_force":
            own = state
        told = choice.change.told if choice.change else self.unit.told if not self.changes and self.unit.kind else ""
        notes = [*([told] if told else []), *self.unit.notes, *(f"{u['by']}: {u['told']}" for u in unlisted if any(_short(u["by"]) in m for m in marks))]
        doubts = [m.removeprefix("CHECK: ") for m in (mark, *marks) if m.startswith("CHECK")] + ([choice.unsure] if choice.unsure else [])
        if own == "not_in_force" and state == "in_force" and not choice.change:
            doubts.append(f"the act that repealed {self.unit.label} was not read for its transitional rules: {told}")
        shown = "" if own == "not_in_force" and state == "in_force" else words
        return Wording(own, _printed(unit, [mark, *marks], shown, notes), f"{own}\n{_squeezed(shown)}", unit, choice.change, tuple(doubts))


def _with_words(law: Law, changes: list[Change]) -> list[Change]:
    """The changes of one provision with the words that each of them left."""
    real = [c for c in changes if c.kind not in _NO_CHANGE]
    if not real:
        return changes
    rows = law.site.wordings(law.key, law.law, real[-1].version, _law._iso_date(_law._today8()))
    out = []
    for c in changes:
        if c.kind in _NO_CHANGE:
            out.append(c)
            continue
        told = [r for r in rows if day8(r.get("DataVersao")) == c.published and (not c.starts or not c.dated or not day8(r.get("DataEntradaVigor")) or day8(r["DataEntradaVigor"]) == c.starts)]
        number = c.by.rpartition(" ")[2]
        mine = [r for r in told if number in str(r.get("AssociacaoDescription"))] or told
        if len({_squeezed(plain(str(r.get("Texto") or ""))) for r in mine}) != 1:
            out.append(c)  # none, or two that differ: its words are then "could not be read"
            continue
        said = " ".join(plain(str(mine[0]["AssociacaoDescription"] or "")).replace("[L]", "").replace("[/L]", "").split())
        dated, effects = _FROM.findall(said), _EFFECTS.findall(said)
        begins = day8(mine[0].get("DataEntradaVigor")) or (day8(dated[0]) if dated else "")
        out.append(replace(c, text=plain(mine[0]["Texto"]), told=said, starts=begins or c.starts, effects=day8(effects[-1]) if effects else ""))
    return out


def _asked(law: Law, article: str) -> tuple[Unit, list[Change]]:
    """The provision a reader names: "366", "Artigo 10.º-A", "Anexo Artigo 10", "Diploma Artigo 10", "Anexo I"."""
    said = re.sub(r"\s*,?\s*\b(?:n\.?\s?[ºo°]s?|alíneas?|al\.)\s*.*$", "", article.strip(), flags=re.I)
    part, own = "", False
    if named := re.fullmatch(r"(?P<part>.*?)[\s,>]*\b(?P<article>(?:artigo|art\.?)\s*\d.*)", said, re.I):
        part, said = named["part"].strip(" ,>"), named["article"]
        own = _name(part) in ("diploma", "lei", "decretolei")
    name = _name(said)
    states = [law.state(_law._today8())]
    fits = lambda u: u.key[1] == name and (not part or (not u.area if own else _name(part) in (_name(u.area), _name(" ".join(u.path))))) or u.id == article.strip()  # noqa: E731
    found = [u for u in states[0] if fits(u)] or [u for u in law.state(law.published) if fits(u)]
    if not found:
        die(f"{law.id} ({law.title}) has no provision {article!r} in its consolidated text of today or in its first one. Look at {law.url}", EXIT_NOT_FOUND, tool=TOOL)
    if len(found) > 1:
        ways = "; ".join(f'--article "{u.id}" ({" > ".join((*u.path, u.label))}{f": {u.title}" if u.title else ""})' for u in found[:12])
        die(f"{law.id} has {len(found)} provisions called {article!r}. Name one of them: {ways}", EXIT_USAGE, tool=TOOL)
    unit = found[0]
    twins = [u for u in states[0] if u.key == unit.key]
    if len(twins) > 1:
        die(f"{law.id} has {len(twins)} provisions called {unit.label} in the same part, and the site does not tell their changes apart: compare them by eye at {law.url}", EXIT_UPSTREAM, tool=TOOL)
    return unit, _of(unit, law.changes, states[0] if unit in states[0] else found)


# ---------------- a whole act ----------------


def _whole(law: Law, day: str) -> tuple[str, list[str]]:
    """(the act as it stood on a day, what a reader has to know). A change published by the day and not begun is taken out again."""
    mark = law.status(day)[1]
    here = law.state(day)
    by_name: dict[str, tuple[list[Change], list[Unit]]] = {}
    for u in here:
        by_name.setdefault(u.key[1], ([], []))[1].append(u)
    for c in law.changes:
        by_name.setdefault(c.key[1], ([], []))[0].append(c)
    twins = {key for key, n in Counter(u.key for u in here).items() if n > 1}
    unlisted, printed, warnings = law.unlisted(day), [], []
    older: dict[str, dict[tuple[str, str], Unit]] = {}
    for u in here:
        changes = _of(u, *by_name[u.key[1]])
        real = [c for c in changes if c.kind not in _NO_CHANGE]
        if not u.is_article and not u.text:
            printed.append(f"### {u.id} — {u.label}{f': {u.title}' if u.title else ''}")  # the heading of a part: nothing to quote
            continue
        if u.key in twins and real:
            printed.append(_printed(u, [mark, "CHECK: several parts have this name, so its changes cannot be told apart"], u.text, u.notes))
            continue
        # The start of a change that the list leaves open can stand under the provision itself.
        dated = _FROM.findall(u.told) if day > law.published else []
        effects = _EFFECTS.findall(u.told) if day > law.published else []
        changes = [replace(c, starts=c.starts if c.starts and c.dated else day8(dated[0]) if dated else c.starts, effects=day8(effects[-1]) if effects else "") if c.version == u.version else c for c in changes]
        real = [c for c in changes if c.kind not in _NO_CHANGE]
        choice = choose(changes, day)
        if not changes and u.kind and u.state != 4 and day > law.published:
            printed.append(_printed(u, [mark, "CHECK: the site says that these words were changed, and does not list by which act from when"], u.text, u.notes))
            continue
        mine = [a for a in unlisted if _names(a["told"], u.key[1])]
        nth = real.index(choice.change) if choice.change else -1
        after = real[nth + 1] if nth + 1 < len(real) else None
        shown: Unit | None = u
        if choice.change is None and real and real[0].kind == "Adita":
            shown = None
        elif choice.change and choice.change.published > day:  # published later, and with effect from before the day
            source = choice.change.published
            shown = _from(law, older, source, u.key)
        elif after and after.published <= day:
            shown = _from(law, older, max(_shift(after.published, -1), law.published), u.key)
        if choice.change is None and choice.later and real[0].kind == "Adita":
            printed.append(_printed(u, [f"NOT YET IN FORCE on this date: {choice.later.by} inserts it from {choice.later.starts}"], ""))
            continue
        if shown is None or shown is not u and choice.change and shown.version != choice.change.version and shown.kind:
            printed.append(_printed(u, [mark, "CHECK: the words of this date could not be read. Ask for this provision alone"], ""))
            warnings.append(f"the words of {u.label} on this date could not be read")
            continue
        newest = choice.change is (real[-1] if real else None)
        own, marks = _marks(law, shown if newest else replace(shown, state=6), choice, changes, mine, day)
        printed.append(_printed(replace(shown, id=u.id), [mark, *marks], "" if own == "not_in_force" and not law.ends[1] else shown.text, u.notes))
    held = {u.key[1] for u in here}
    if late := sorted({c.by for c in law.changes if c.kind == "Adita" and c.key[1] not in held and c.published > day and c.starts and c.starts <= day}):
        warnings.append(f"provisions inserted later with effect from before this date are not in this text: {', '.join(late)}")
    return "\n\n".join(printed), warnings


def _from(law: Law, older: dict[str, dict[tuple[str, str], Unit]], day: str, key: tuple[str, str]) -> Unit | None:
    if day not in older:
        if len(older) >= MAX_DAYS:
            return None
        older[day] = {u.key: u for u in law.state(day)}
    return older[day].get(key)


# ---------------- rules ----------------


@dataclass(frozen=True)
class Article:
    label: str
    title: str
    lines: tuple[str, ...]


def _articles(page: str) -> list[Article]:
    """The articles of an act as it was published, without the articles of other acts that it quotes and without its annexes."""
    out: list[tuple[str, str, list[str]]] = []
    quoted = False
    for tag in re.findall(r"<p\b[^>]*>.*?</p>", page, re.S | re.I):
        line = " ".join(plain(tag).split())
        if not line:
            continue
        if _SIGNED.match(line) and not quoted:
            break
        was, quoted = quoted, (quoted or "«" in line) and not (line.count("»") >= line.count("«") + quoted)
        centred = "center" in tag[: tag.find(">")]
        if not was and not line.startswith("«") and centred and re.fullmatch(r"Artigo (?:\d+\.?º?(?:-[A-Z]+)?|único)", line, re.I):
            out.append((line, "", []))
        elif not was and centred and out and not out[-1][1] and not out[-1][2] and not line.startswith("«"):
            out[-1] = (out[-1][0], line, [])
        elif out and (was or line.startswith("«")):
            if out[-1][2][-1:] != [LEFT_OUT]:
                out[-1][2].append(LEFT_OUT)
        elif out:
            out[-1][2].append(line)
    return [Article(a, b, tuple(c)) for a, b, c in out]


def _rules_of(law: Law, changes: list[Change], first: str) -> tuple[list[tuple[str, str, list[str]]], dict[str, bool]]:
    """([(changing act, its address, its articles on the start)], what could not be read)."""
    links = {c.link: c for c in changes}  # the last change of each act
    order = sorted(links.values(), key=lambda c: c.published, reverse=True)
    gaps: dict[str, bool] = {}
    if left := order[MAX_RULES:]:
        gaps[f"these acts, which changed the provision, were not read: {', '.join(f'{c.by} ({WEB}{c.link})' for c in left)}"] = False
    out = []
    for c in order[:MAX_RULES]:
        found = re.fullmatch(r"/dr/detalhe/([a-z-]+)/([\w-]+-\d+)", c.link)
        if c.kind in ("Retifica", "Rectifica"):
            continue  # a correction says what is corrected; it counts from the day of the text it corrects
        if not found:
            gaps[f"{c.by}, which changed the provision, has no page that this program can read: look for its transitional provisions"] = True
            continue
        name, where = f"pt/{found[1]}/{found[2]}", WEB + c.link
        act = law.site.published(found[1], found[2])
        articles = _articles(str(act.get("TextoFormatado") or ""))
        if not articles:
            gaps[f"{c.by}, which changed the provision, has no text that this program can read: look for its transitional provisions in {act.get('URL_PDF') or where}"] = True
            continue
        kept = [a for a in articles if a.lines and (_FINAL.search(a.title) or _BEGINNING.search(" ".join(a.lines)))]
        if not kept:
            gaps[f"no provision on its start or on older cases was found in {c.by} ({where}), which changed the provision or ended the act: read its last articles"] = False
            continue
        parts = [heading(f"{'art_' + _name(a.label)} — {a.label}{f': {a.title}' if a.title else ''}", []) + "\n" + "\n".join(a.lines) for a in kept]
        out.append((name, c.by, parts))
    return out, gaps


# ---------------- commands ----------------


def find_laws(query: str) -> list[dict[str, str]]:
    """Consolidated acts by the words of their title, or by the abbreviation that the site puts behind it (CT, CC, NRAU)."""
    said = [w for w in re.findall(r"[^\W_][\w.'/-]*", query) if len(w) > 1]
    words = [w for w in said if w.lower() not in ("de", "da", "do", "das", "dos", "em", "no", "na")]
    if not words:
        return []
    # The site ranks "código do trabalho" by its first word alone; with the initials that end its own titles, the code comes first.
    initials = "".join(w[0] for w in words).upper() if len(words) > 1 else ""
    bare = lambda s: "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))  # noqa: E731
    out = []
    for n, r in enumerate(_site().search(" ".join([*words, initials]).strip())):
        key, kind = r.get("DiplomaFragmentadoId"), _slug(str(r.get("tipo") or ""))
        if not key or not kind or r.get("consolidacaoVisibility") != "PUBLIC" or not re.fullmatch(r"\d{4}", str(r.get("ano"))):
            continue
        number = str(r.get("numero") or "").partition("/")[0].upper()
        numbered = kind in PT_ELI and re.fullmatch(r"\d+(?:-[A-Z]+\d*)?", number) and str(r.get("numero")).count("/") < 2
        name = " ".join(plain(str(r.get("designacao") or r.get("sumario") or "")).split())
        have = bare(f"{r.get('tipo')} {r.get('numero')} {name} {plain(str(r.get('sumario') or ''))}")
        if not all(bare(w) in have for w in words):
            continue
        over = r.get("vigencia") in ("NAO_VIGENTE", "CADUCADO")
        exact = bare(name.partition(" - ")[0]) == bare(query.strip()) or bare(name).endswith(f"- {bare(query.strip())}")
        amends = bool(re.search(r"\b(?:altera|alteraç|revis)", name.lower()))
        title = f"{r.get('tipo')} n.º {r['numero']}: {name}" if r.get("numero") else f"{r.get('tipo')}: {name}"
        row = {"id": f"pt/{kind}/{number}/{r['ano']}" if numbered else f"pt/{kind}/{r['ano']}-{key}", "title": title, "citation_url": f"{ROOT}legislacao-consolidada/{kind}/{r['ano']}-{key}"}
        out.append(((not exact, over, amends, kind not in ("lei", "decreto-lei", "lei-organica", "decreto-aprovacao-constituicao"), not all(bare(w) in bare(name) for w in words), n), row | ({"vigencia_agotada": "S"} if over else {})))
    return [row for _, row in sorted(out, key=lambda o: o[0])]


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"no consolidated act on diariodarepublica.pt has {a.query!r} in its title. An act without a consolidated text is not found here: look at {WEB}", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def _request(a: argparse.Namespace) -> Law:
    found = recognise(a.id)
    if found is None or found.source != "pt":
        die(f"{a.id!r} is not a Portuguese law: write pt/ and its kind, number and year, such as pt/lei/7/2009 or pt/decreto-lei/47344/1966, or its address under {ROOT}legislacao-consolidada/. Find it with `fazan search --in pt WORDS`", EXIT_USAGE, tool=TOOL)
    return _find(found.id)


def _incomplete(law: Law) -> dict[str, bool]:
    gaps = {}
    if law.being_updated:
        gaps[f"the site says that it is working on this text now: look at {law.url}"] = True
    if not law.analysis[2]:
        gaps["the site did not send its whole list of the acts that changed this law"] = True
    return gaps


def _partly_later(law: Law, name: str = "") -> str:
    """What the editors say on the start of the act, when they name provisions that started on another day."""
    told = " ".join(plain(str(law.analysis[0].get("DataEntradaVigor") or "")).split())
    return told if len(told) > 12 and (not name or _names(told, name)) else ""


def cmd_text(a: argparse.Namespace) -> None:
    law = _request(a)
    day = _law._check_date8(a.as_of, "--as-of") or _law._today8()
    state, _ = law.status(day)
    if state in ("not_published", "not_yet_in_force"):
        die(f"{law.id} was not in force on {_law._iso_date(day)}: it was published on {_law._iso_date(law.published)}" + (f" and starts on {_law._iso_date(law.starts)}" if law.starts else ""), EXIT_NOT_FOUND, tool=TOOL)
    gaps = list(_incomplete(law))
    if a.article:
        unit, changes = _asked(law, a.article)
        found = Provision(law, unit, _with_words(law, changes)).on(day)
        if found.unread:
            die(f"{law.id}: {found.unread}. Look at {law.url}", EXIT_UPSTREAM, tool=TOOL)
        if found.unit is None and state == "in_force":
            die(f"{law.id} had no {unit.label} on {_law._iso_date(day)}: {found.printed.splitlines()[0].rpartition('[')[2].rstrip(']')}", EXIT_NOT_FOUND, tool=TOOL)
        printed, state, label = found.printed, found.state, f"{unit.area}, {unit.label}" if unit.area else unit.label
        gaps += found.doubts
        missing: list[str] = []  # each act that is not worked in is a mark on the words it concerns
        if (told := _partly_later(law, unit.key[1])) and found.change is None:
            gaps.append(f"the editors write on the start of this act: {told}")
    else:
        printed, gaps_here = _whole(law, day)
        gaps += gaps_here
        label = ""
        marked = sum(1 for line in printed.splitlines() if line.startswith("### ") and "CHECK:" in line)
        gaps += [f"{marked} provisions are marked CHECK in their heading"] if marked else []
        articles = {u.key[1] for u in law.state(day)}
        missing = [f"{u['by']}: {u['told']}" for u in law.unlisted(day) if not any(_names(u["told"], name) for name in articles)]
        if told := _partly_later(law):
            gaps.append(f"the editors write on the start of this act: {told}")
    if law.being_updated or not law.analysis[2]:
        missing = missing or list(_incomplete(law))
    for told in (*(f"NOT IN THIS TEXT: {m}" for m in missing), *gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {law.id}: {told}", tool=TOOL)
    head = [f"# {law.title}{f', {label}' if label else ''}", "", f"- **Act:** `{law.id}`", f"- **Citation URL:** {law.url}", f"- **Text of:** {_law._iso_date(day)}, worked out from the changes that had started by then", f"- **Source:** {_law.CREDITS['pt']}"]
    head += [f"- **WARNING, not in this text:** {m}" for m in missing] + [f"- **WARNING:** {g}" for g in gaps]
    body, _, headers = law.first
    write_artifact(
        a.out,
        safe_filename(f"{law.id}{f'_{label}' if label else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", printed]) + "\n",
        kind="law",
        source_url=law.url,
        retrieved_at=headers.get(RETRIEVED_AT) or now_iso(),
        source_bytes=body,
        citation_url=law.url,
        version_or_as_of=day,
        extra={"id": law.id, "jurisdiction": "pt", "official": True, "article": label or None, "act_status": state, "gaps": gaps, "unmerged_changes": missing},
    )


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    law = _request(a)
    if not a.article:
        die(f"which provision? For example `fazan compare {law.id} 1`", EXIT_USAGE, tool=TOOL)
    unit, changes = _asked(law, a.article)
    whole = Provision(law, unit, _with_words(law, changes))
    found = {day: whole.on(day) for day in sorted(set(days.values()))}
    first, last = min(found), max(found)
    label = f"{unit.area}, {unit.label}" if unit.area else unit.label

    gaps = _incomplete(law)
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
        gaps |= {w.unread: True} if w.unread else {}
        # Words that lack a change are not the law of the day, however equal they are: True, which makes the comparison incomplete.
        gaps |= {f"on {_law._iso_date(day)}: {doubt}": _NOT_IN in doubt for doubt in w.doubts}
        if w.change and w.change.published > day:
            gaps[f"the words of {_law._iso_date(day)} were published only on {_law._iso_date(w.change.published)} by {w.change.by}, which counts them from {_law._iso_date(w.change.starts)}: see whether that reaches your case"] = False
    if told := _partly_later(law, unit.key[1]):
        gaps[f"the editors write on the start of this act: {told}"] = False
    names = {day: [n for n, d in days.items() if d == day] for day in found}
    body = [line for words, same in by_words.items() for line in (*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", words, "")]

    read = [w for w in found.values() if not w.unread]
    recent = str(int(first) - applicable.RECENT)
    near = [c for c in whole.changes if c.kind not in _NO_CHANGE and (recent < (c.starts or c.published) <= last or first < c.published <= last)]
    ended = [c for c in law.changes if c.key == ("", "diploma") and c.kind in _ENDS and c.starts and recent < c.starts <= last]
    rules, unread = _rules_of(law, near + ended, first)
    gaps |= unread
    young = max(law.starts, law.published) > recent
    state = law.state(_law._today8())
    own = [u for u in state if u.is_article and u.key != unit.key and u.text and _FINAL.search(u.title) and (not u.area or re.search("transit", " ".join((u.title, *u.path[-1:])), re.I)) and (young or _names(u.text, unit.key[1]) and u.area == unit.area)]
    if own:
        rules.insert(0, (law.id, law.title, [_printed(u, [], u.text) for u in own]))
    said = [line for _, _, held in rules for part in held for line in part.splitlines() if not line.startswith((">", "#"))]
    later_rule = bool(near or ended) and any(first < d for d in applicable.rule_dates("\n".join(said)))
    notes = ["the consolidated text of Diário da República has no legal value: quote the act in the gazette when a word decides"]
    if later := sorted({c.starts for c in whole.changes if c.starts > days["today"]}):
        notes.append(f"this provision changes again from {_law._iso_date(later[0])}: that wording is not shown here")
    return applicable.Comparison(
        act=law.id,
        article=label,
        title=f"{law.title}, {label}",
        body=[*body, RULES, "", *(line for name, by, held in rules for line in (f"## {name}: {by}", "", *(part + "\n" for part in held)))],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({w.plain for w in read}) > 1 or later_rule,
        changing_acts=[{"id": name, "rules": len(held)} for name, _, held in rules],
        gaps=gaps,
        source_url=law.url,
        citation_url=law.url,
        notes=notes,
        recent=[name for name, _, _ in rules],
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("pt", help="Portuguese law from Diário da República, for acts with a consolidated text").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a consolidated act by the words of its title, or by its abbreviation")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day")
    p.add_argument("id", help="pt/lei/7/2009 (kind, number, year), or an address under diariodarepublica.pt/dr/legislacao-consolidada/")
    p.add_argument("--article", help='366, 10-A, "Anexo Artigo 10"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the transitional provisions", comparison)
    p.add_argument("id")
    p.add_argument("--article")
