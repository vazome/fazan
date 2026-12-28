"""Laws of Costa Rica from SINALEVI of the Procuraduría General de la República: `fazan law cr search|text|applicable`.

SINALEVI keeps the whole text of a law after each change. It dates such a version by the day on which the changing act was signed, which
can be years before that act starts: the Código Procesal Civil was signed on 3 February 2016 and started on 8 October 2018. So no version
is taken by its own date. SINALEVI lists the acts that changed an article, and the record of each act has its start ("Fecha de vigencia
desde"). The words of a day are those of the version in which exactly the acts are worked in that had started. When a later act had
started and an earlier one had not, no version has the words of that day, and it blocks. A judgment changes the words too, and is not in
that list. So no version made after the day is read, unless an act signed later reached back to it.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import html
import json
import re
from typing import Any
import unicodedata

from lxml import html as lxml_html

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note
from fazan.starts import plus

TOOL = "law"
SITE = "https://sinalevi.go.cr"
NO_WORDS, UNREAD = "[no words on this date]", "[not known]"
OLD = 100000  # ten years, for YYYYMMDD
MAX_STARTS, MAX_RULES = 40, 4
LAWS = 8  # the kind "Ley" in the search
STARTS_LIMIT = (
    "SINALEVI gives one day of start for each act that changed the article, and this comparison rests on it. A part of an act can start on another day: read its transitional articles"
)
_MONTH_DAY = re.compile(r"(\d\d)/(\d\d)/(\d{4})")
_LATIN = r"bis|ter|qu[aá]ter|quinquies|sexies|septies|octies|nonies|decies"
_ARTICLE = re.compile(r"(?:ART[IÍ]CULO|Art[ií]culo|ARTICULO|TRANSITORIO|Transitorio)\b", re.U)
# What SINALEVI writes itself, in brackets.
_NOTE = re.compile(
    r"\(\s*(?:As[ií] (?:reformad|adicionad|modificad|corregid|interpretad|corrid|ampliad|derogad|anulad|suprimid|eliminad)|(?:TÁCITAMENTE |T[aá]citamente )?(?:Derogad|DEROGAD|Anulad|ANULAD|Reformad|Adicionad|Interpretad|Corregid|Corrid|Modificad|Ampliad|Suprimid|Eliminad|Trasladad)|Nota\b|NOTA\b"
    r"|Mediante (?:la |el |los )?(?:[Rr]esoluci|art[ií]culo|ley|voto|decreto|sentencia)|De conformidad con|El (?:antiguo|art[ií]culo|p[aá]rrafo|inciso)|Los nombres fueron|Esta (?:norma|ley)|Este (?:art[ií]culo|numeral|c[oó]digo)|La Sala Constitucional|Por (?:resoluci|voto|sentencia)|Suspendid|Prorrogad|Ver |El nombre de|Los nombres (?:referidos )?fueron|La (?:numeraci[oó]n|referencia|palabra|frase) |Este (?:T[ií]tulo|Cap[ií]tulo)"
    # Any other remark that names a numbered act or judgment and says what it did.
    r"|(?=[A-ZÁÉÍÓÚ])(?=[^()]{0,400}(?:[Ll]ey|[Dd]ecreto|[Rr]esoluci|[Vv]oto|[Ss]entencia|Sala Constitucional)[^()]{0,80}\bN[°ºo.])(?=[^()]{0,500}(?:\bfue(?:ron)?\b|traslad[oó]|señal[aó]|indic[aó]|estableci[oó]|le compete)))"
)
_GONE = re.compile(r"\(\s*(?:T[AÁ]CITAMENTE )?(?:Derogad|Anulad)[oa]s? por", re.I)  # not "Derogado parcialmente", "Derogado el inciso"
_MOVED = re.compile(r"antiguo art[ií]culo|corr(?:e|i[oó]|ido|iendo|iéndose) la numeraci[oó]n|corrid[oa] (?:la|su) numeraci|corri[oó] (?:la|su)|traslad(?:ad[oa]|[oó]|a) (?:del|el|al) (?:antiguo |presente |numeral |art[ií]culo |\d)|pas[oó] a ser|es ahora", re.I)
_COURT = re.compile(r"\banulad|inconstitucional", re.I)
_RULED = re.compile(rf"{_COURT.pattern}|sala constitucional|corte suprema|\bvoto n", re.I)


def _flat(words: str) -> str:
    return " ".join(words.replace("\xa0", " ").replace("\xad", "").split())


def _bare(words: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", words) if not unicodedata.combining(c)).lower()


def _iso(day: str) -> str:
    return _law._iso_date(day)


def _shown8(words: str) -> str:
    return "".join(reversed(m.groups())) if (m := _MONTH_DAY.search(words)) else ""


# ---------------- the site ----------------


def _asked(path: str, **params: Any) -> tuple[dict[str, Any], bytes, str, str]:
    """(the answer, its bytes, when it came, its address). The pages of SINALEVI ask for their parts this way."""
    url = f"{SITE}/{path}"
    status, body, headers, final = cached_get(url, params=params, json_body={}, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.2, tool=TOOL)
    try:
        held = json.loads(body) if status == 200 else None
    except ValueError:
        held = None
    if not isinstance(held, dict):
        die(f"SINALEVI gave no usable answer for {url} {params} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return held, body, headers[RETRIEVED_AT], final


def _rows(page: str, what: str) -> list[dict[str, Any]]:
    """The rows that a page of SINALEVI fills its list with."""
    at = page.find('"Data":[')
    if at < 0:
        die(f"SINALEVI gave {what} in a form that cannot be read here; try again later", EXIT_UPSTREAM, tool=TOOL)
    try:
        return json.JSONDecoder().raw_decode(page[at + 7 :])[0]
    except ValueError:
        die(f"SINALEVI gave {what} in a form that cannot be read here; try again later", EXIT_UPSTREAM, tool=TOOL)


def _words(fragment: str) -> str:
    return _flat(html.unescape(re.sub(r"<[^>]*>", " ", re.sub(r"(?s)<(style|script)\b.*?</\1>|<!--.*?-->", " ", fragment))))


@dataclass(frozen=True)
class _Card:
    """The record of a law, as it stands with one of its versions."""

    version: int  # the number SINALEVI gives this version
    name: str  # "Ley 7527 del 10/07/1995"
    title: str
    begins: str
    at: int
    of: int
    made: str  # the day on which the act that made this version was signed
    over: bool  # SINALEVI calls the law repealed


def _card(fragment: str, version: int, what: str) -> _Card:
    text = _words(fragment)
    m = re.search(r"Ficha de la Norma (?P<name>[^:]+: .+? del \d\d/\d\d/\d{4}) (?P<title>.*?) Datos Generales", text)
    of = re.search(r"Versión de la Norma: (\d+) de (\d+) del (\d\d/\d\d/\d{4})", text)
    if not m or not of:
        die(f"SINALEVI gave a record of {what} that cannot be read here; try again later", EXIT_UPSTREAM, tool=TOOL)
    begins = _shown8(b[1]) if (b := re.search(r"Fecha de vigencia desde: (\S+)", text)) else ""
    title = m["title"].strip()
    return _Card(version, m["name"].replace(": ", " "), re.sub(r"\s*\(Derogad[oa]\)$", "", title), begins, int(of[1]), int(of[2]), _shown8(of[3]), bool(re.search(r"\((?:Derogad|Anulad)[oa]\)", title)))


def _numbered(law: int, n: int) -> _Card:
    """The record of a law with its nth version."""
    held, _, _, _ = _asked("ResultadosNormativa/_BuscarVersionNorma", idFichaNorma=law, numeroVersion=n)
    if not held.get("html") or not held.get("idVersionNorma"):
        die(f"SINALEVI has no law with the number cr/{law}: find it with `fazan search --in cr WORDS`", EXIT_NOT_FOUND, tool=TOOL)
    card = _card(held["html"], int(held["idVersionNorma"]), f"cr/{law}")
    if card.at != n:
        die(f"SINALEVI gave version {card.at} of cr/{law} for version {n}; try again later", EXIT_UPSTREAM, tool=TOOL)
    return card


# ---------------- the text of a version ----------------


@dataclass
class _Article:
    pid: str
    label: str
    id: str  # the number SINALEVI gives it
    lines: list[str]
    notes: list[str]
    open: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Text:
    card: _Card
    articles: list[_Article]
    body: bytes
    retrieved: str
    url: str

    def find(self, pid: str) -> list[_Article]:
        return [a for a in self.articles if a.pid == pid]


_SKIPPED = re.compile(r"(?is)<!--.*?-->|<(style|script|head|title)\b.*?</\1>|</?(?:html|body|head|o:p|meta|link)\b[^>]*>|<!\[.*?\]>")
_LINK = re.compile(r'(?s)<a class="enlaceFicha"[^>]*?onclick="handleArticuloClick\((?P<n>\d+),\s*\d+,\s*\d+,\s*(?P<id>\d+)\)"[^>]*>\s*Ficha\s+(?P<name>[^<]*)</a>')
_BLOCKS = ("p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr")


def _lines(fragment: str) -> tuple[list[str], bool]:
    """(the paragraphs of a piece of a page made with Word, whether it has a picture)."""
    fragment = _SKIPPED.sub(" ", fragment)
    if not _words(fragment):
        return [], "<img" in fragment
    root = lxml_html.document_fromstring(f"<html><body>{fragment}</body></html>").find("body")  # its <div>s do not all close
    for br in root.xpath(".//br"):
        br.tail = "\n" + (br.tail or "")
    out: list[str] = []

    def walk(node: Any) -> None:
        if node.tag == "tr":
            out.append(" | ".join(c for c in (_flat(td.text_content()) for td in node.xpath("./td|./th")) if c))
        elif not isinstance(node.tag, str):
            pass
        elif not node.xpath(".//p|.//h1|.//h2|.//h3|.//h4|.//h5|.//h6|.//li|.//tr"):
            # The lines of the file are cut anywhere: only a <br> or a paragraph ends one.
            text = "".join(node.itertext())
            out.extend(map(_flat, text.split("\n\n")) if node.tag not in _BLOCKS else [_flat(text)])
        else:
            out.append(_flat(node.text or ""))
            for child in node:
                walk(child)
                out.append(_flat(child.tail or ""))

    walk(root)
    return [x for x in out if x], bool(root.xpath(".//img"))


def _balanced(text: str, at: int) -> int:
    """The end of the brackets that open at a place, 0 when they do not close. "aparte 3)" closes none."""
    depth = 0
    for i in range(at, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")" and not re.search(r"(?:^|[\s(])(?:\d{1,3}(?:\.\w)?|[a-zñ]|[ivx]{1,4})$", text[max(at, i - 6) : i]):
            depth -= 1
            if not depth:
                return i + 1
    # The last bracket of all can stand behind a number.
    return len(text.rstrip()) if text.rstrip().endswith(")") else 0


def _split(lines: list[str]) -> tuple[list[str], list[str], bool]:
    """(the words of the law, the notes of SINALEVI, whether every note was told apart)."""
    words, notes, sure = [], [], True
    at = 0
    while at < len(lines):
        line = lines[at]
        at += 1
        while m := _NOTE.search(line):
            end = _balanced(line, m.start())
            more = at
            while not end and more < len(lines) and more < at + 40:  # a note with paragraphs of its own
                line += "\n" + lines[more]
                more += 1
                end = _balanced(line, m.start())
            if not end:
                sure = False
                line = line.partition("\n")[0]
                break
            at = max(at, more)
            notes.append(_flat(line[m.start() : end]))
            line = (line[: m.start()].rstrip() + " " + line[end:].lstrip(" .\n")).strip()
        words += [x for x in map(_flat, line.split("\n")) if re.search(r"\w", x)]
    return words, notes, sure


def _pid(number: str, name: str) -> str:
    more = re.search(rf"\b({_LATIN}|[A-Z])\b(?! ?Transitorio)", re.sub(r"^Artículo\s+\d+", "", name), re.I)
    return ("t" if re.search(r"transitorio", name, re.I) else "") + number + (f"-{_bare(more[1])}" if more else "")


def _text(law: int, version: int, what: str) -> _Text:
    held, body, retrieved, url = _asked("ResultadosNormativa/_CargarTextoCompleto", idFichaNorma=law, version=version, busqueda="")
    page = str(held.get("html") or "")
    links = list(_LINK.finditer(page))
    shown = re.search(r"Versión de la Norma: (\d+) de (\d+)", _words(page[: links[0].start()] if links else page[:20000]))
    if not links or not shown:
        die(f"SINALEVI gave no text of {what} with articles that can be read here; try again later: {_link(law, version)}", EXIT_UPSTREAM, tool=TOOL)
    out: list[_Article] = []
    start = 0
    for m in links:
        name = _flat(html.unescape(m["name"]))
        lines, picture = _lines(page[start : m.start()])
        start = m.end()
        first = next((n for n, x in enumerate(lines) if _ARTICLE.match(x)), None)
        # The headings of a chapter stand before the first article in it.
        words, notes, sure = _split(lines[first:] if first is not None else lines)
        a = _Article(_pid(m["n"], name), name, m["id"], words, notes)
        if first is None and words:
            a.open.append(f"the text of {name} does not begin with its number, so a heading can stand among its words: compare it with the page")
        if not sure:
            a.open.append(f"a note of SINALEVI in {name} could not be told apart from the words of the law: compare it with the page before you quote")
        if picture:
            a.open.append(f"{name} has a picture that is not read here: look at the page")
        out.append(a)
    return _Text(_Card(version, "", "", "", int(shown[1]), int(shown[2]), "", False), out, body, retrieved, url)


def _link(law: int, version: int = 0, article: str = "") -> str:
    return f"{SITE}/ResultadosNormativa/Informacion?param1={law}" + (f"&param2={version}&param3={3 if article else 1}" if version else "") + (f"&param4={article}" if article else "")


# ---------------- the acts that changed it ----------------


@dataclass(frozen=True)
class _Act:
    id: int
    name: str  # "Ley 9354"
    signed: str
    title: str
    kinds: tuple[str, ...]  # Reforma total, Derogación, ...


def _acts(law: int, version: int) -> dict[str, list[_Act]]:
    """Article -> the acts that changed it, by the day of their signature. SINALEVI files changes of the whole law under article 0."""
    held, _, _, _ = _asked("ViewAfectacion/_CargarVistaNormaQueLaAfecto", idFichaNorma=law, version=version)
    if '"Data":[' not in str(held.get("html")) and re.search(r"Normativa que la afectó", _words(str(held.get("html")))):
        return {}
    out: dict[str, list[_Act]] = {}
    for row in _rows(str(held.get("html") or ""), "the list of acts that changed the law"):
        try:
            more = str(row["DescSubNumeroArticuloAfectado"] or "0").strip()
            pid = _pid(str(row["ArticuloAfectado"]), f"{row['DescTipoArticuloAfectado']} {'' if more == '0' else more}")
            for a in row["lstViewAfectacion"] or []:
                kinds = tuple(dict.fromkeys(str(b["DescTipoAfectacion"]) for b in a["lstViewAfectacion"] or [] if b["DescTipoAfectacion"]))
                out.setdefault(pid, []).append(_Act(int(a["IdFichaNorma"]), f"{a['DescTipoNorma']} {a['NumeroNormativa']}", str(a["FechaNormativa"])[:10].replace("-", ""), _flat(str(a["NombreNormativa"])), kinds))
        except (KeyError, TypeError, ValueError):
            die("SINALEVI gave the list of acts that changed the law in a form that cannot be read here; try again later", EXIT_UPSTREAM, tool=TOOL)
    return {pid: sorted(dict.fromkeys(acts), key=lambda a: (a.signed, a.id)) for pid, acts in out.items()}


def _rulings(law: int, version: int, pid: str) -> list[str]:
    """The judgments of the Constitutional Chamber that annulled or interpreted an article, by SINALEVI's list."""
    held, _, _, _ = _asked("ViewNormaCuestionada/_CargarNormasCuestionadas", idFichaNorma=law, version=version)
    page = str(held.get("html") or "")
    if '"Data":[' not in page:
        return []
    out = []
    for row in _rows(page, "the list of constitutional cases"):
        for case in row.get("lstViewNormaCuestionadas") or []:
            more = str(case.get("SubNumeroArticuloDesc") or "0").strip()
            if _pid(str(case.get("NumeroArticulo")), f"{case.get('TipoArticuloDesc')} {'' if more == '0' else more}") == pid:
                out += [f"{v['DescTipoAfectacion']}: judgment {str(v['NumeroSentencia']).strip()} of {str(v['FechaSentencia'])[:10]}" for v in case.get("lstViewVotosXNormaCuestionada") or [] if re.match(r"Anulad|Interpretad|Reforma", str(v["DescTipoAfectacion"]))]
    return list(dict.fromkeys(out))


@dataclass
class _Law:
    number: int
    id: str
    first: _Card
    now: _Card
    text: _Text
    acts: dict[str, list[_Act]]
    texts: dict[int, _Text] = field(default_factory=dict)
    cards: dict[int, _Card] = field(default_factory=dict)
    begun: dict[int, _Card] = field(default_factory=dict)  # the first record of each act that changed it

    def changes(self, pid: str) -> list[_Act]:
        """The acts that can change the words. A ministry's yearly resolution on the rent stands in the list too, and only as a note in the text."""
        return [a for a in self.acts.get(pid, []) if not (self.now.name.startswith("Ley ") and re.match(r"Resoluci|Circular|Acuerdo", a.name))]

    def start(self, a: _Act) -> str:
        if a.id not in self.begun:
            self.begun[a.id] = _numbered(a.id, 1)
        return self.begun[a.id].begins

    def card(self, n: int) -> _Card:
        if n not in self.cards:
            self.cards[n] = _numbered(self.number, n)
        return self.cards[n]

    def signed_before(self, day: str) -> _Card:
        """The last version made by an act that was signed before a day."""
        low, high = 1, self.now.of
        while low < high:
            middle = (low + high + 1) // 2
            low, high = (middle, high) if self.card(middle).made < day else (low, middle - 1)
        return self.card(low)

    def version(self, card: _Card) -> _Text:
        if card.version == self.now.version:
            return self.text
        if card.version not in self.texts:
            self.texts[card.version] = _text(self.number, card.version, self.id)
        return self.texts[card.version]


def _open(asked: str) -> _Law:
    named = recognise(asked)
    if not named or named.source != "cr":
        die(f"{asked!r} is not a law of Costa Rica: write cr/23655, the number that SINALEVI gives it, or its address there. Find it with `fazan search --in cr WORDS`", EXIT_USAGE, tool=TOOL)
    number = int(named.id.partition("/")[2])
    first = _numbered(number, 1)
    now = _numbered(number, first.of) if first.of > 1 else first
    if first.made > now.made:
        die(f"SINALEVI does not give the versions of {named.id} in the order of their days: open {_link(number)}", EXIT_UPSTREAM, tool=TOOL)
    text = _text(number, now.version, named.id)
    if (text.card.at, text.card.of) != (now.at, now.of):
        die(f"SINALEVI gave another version of {named.id} than was asked for; try again later", EXIT_UPSTREAM, tool=TOOL)
    return _Law(number, named.id, first, now, text, _acts(number, now.version), cards={1: first, first.of: now})


# ---------------- a day ----------------


@dataclass(frozen=True)
class _Wording:
    state: str
    printed: str
    same: str  # what is compared between two days
    gaps: tuple[tuple[str, bool], ...] = ()
    text: _Text | None = None
    article: _Article | None = None
    begun: tuple[_Act, ...] = ()


def _known(law: _Law, a: _Act, day: str) -> str:
    """The start of an act, "" when SINALEVI gives none. One signed more than ten years before the day is not asked for."""
    return law.start(a) if a.signed > str(int(day) - OLD) else a.signed


def _number(a: _Act) -> str:
    return a.name.rpartition(" ")[2]


def on(law: _Law, pid: str, label: str, day: str) -> _Wording:
    """An article on a day."""
    def plain(state: str, mark: str, *gaps: tuple[str, bool]) -> _Wording:
        return _Wording(state, heading(f"{pid} — {label}", [mark]) + f"\n{UNREAD if state == 'unknown' else NO_WORDS}", state, gaps)

    def unknown(why: str) -> _Wording:
        return plain("unknown", "CHECK: the source does not prove the words of this date", (f"{label} of {law.id}, {_iso(day)}: {why}. Open {_link(law.number)}", True))

    if not law.first.begins:
        return unknown("SINALEVI gives no day of start for the law itself")
    if day < law.first.begins:
        return plain("not_yet_in_force", f"NOT YET IN FORCE on this date: the law started on {law.first.begins}")
    acts = law.changes(pid)
    starts = {a: _known(law, a, day) for a in acts}
    if unread := [a for a, s in starts.items() if not s and a.signed <= day]:
        return unknown(f"SINALEVI gives no day of start for {', '.join(f'{a.name} of {_iso(a.signed)}' for a in unread)}, which changed it")
    begun = [a for a in acts if starts[a] and starts[a] <= day]
    waiting = [a for a in acts if not starts[a] or starts[a] > day]
    if waiting and begun and max(a.signed for a in begun) >= (first := min(waiting, key=lambda a: a.signed)).signed:
        late = [a for a in begun if a.signed >= first.signed]
        return unknown(f"{first.name}, signed on {_iso(first.signed)}, had not started on this day, and {late[0].name}, signed on {_iso(late[0].signed)}, had. The versions follow the days of signature, so none has the words of this day")
    last = max(begun, key=lambda a: a.signed) if begun else None
    card = law.signed_before(min([plus(max(day, last.signed if last else ""), 1), *(a.signed for a in waiting)]))
    if waiting and (card.made >= min(a.signed for a in waiting) or last and card.made < last.signed):
        return unknown("SINALEVI has no version of the law between the change that had started and the next one")
    text = law.version(card)
    found = text.find(pid)
    if not found:
        return plain("not_yet_in_force", "NOT YET IN FORCE on this date: the text of this day has no such article, a later one has") if waiting else unknown("the newest text does not hold this article")
    if len(found) > 1:
        return unknown(f"the text has {len(found)} articles of this number")
    a = found[0]
    told = " ".join(a.notes)
    if held := [w for w in waiting if re.search(rf"(?<!\d){re.escape(_number(w))}(?!\d)", told) and len(_number(w)) > 2]:
        return unknown(f"the text of SINALEVI already names {held[0].name}, which had not started")
    ruled = bool(_RULED.search(told))
    since = "" if ruled else max(law.first.begins, law.start(last)) if last and law.start(last) else "" if last else law.first.begins
    gaps = [(x, False) for x in a.open]
    if last and any(k.startswith("Reforma total") for k in last.kinds) and _number(last) not in told:
        gaps.append((f"SINALEVI says that {last.name} of {_iso(last.signed)} changed {label}, and no note in the article names it: compare the text with that act", False))
    if _MOVED.search(told):
        gaps.append((f"a note of SINALEVI says that numbers were moved, so {label} can have been another rule before: {told[:300]!r}", False))
    notes = [f"{note('SINALEVI')}{n}" for n in a.notes]
    if not a.lines or len(a.lines) == 1 and len(a.lines[0]) < 200 and any(map(_GONE.match, a.notes)):  # its number and title stay
        gone = next((x for x in reversed(begun) if any(k.startswith("Derogaci") for k in x.kinds)), None)
        if gone or _COURT.search(told) or re.search(r"derogad", told, re.I):
            mark = f"NOT IN FORCE on this date: repealed or annulled{f' from {law.start(gone)}' if gone else ''}"
            return _Wording("not_in_force", "\n".join([heading(f"{pid} — {label}", [mark]), NO_WORDS, "", *notes]), "not_in_force", tuple(gaps), text, a, tuple(begun))
        return unknown("SINALEVI prints no words for it and does not say that it was repealed")
    if law.now.over and not any(k.startswith("Derogaci") for w in waiting for k in w.kinds):  # the act that repealed the article had not started
        ends = [law.start(x) for listed in law.acts.values() for x in listed if any(k.startswith("Derogaci") for k in x.kinds) and x.signed > str(int(law.now.made) - OLD)]
        if not ends or not all(ends) or day >= min(ends):
            return unknown("SINALEVI calls the whole law repealed, and the day of its end cannot be told here for this article")
    marks = [f"in force since {since}" if since else f"text of the act on {day}"]
    if _COURT.search(told):
        marks.append("CHECK: a court annulled or limited a part of these words")
    if ruled:
        gaps.append((f"a note of SINALEVI tells of a judgment on {label}, and a judgment can change the words from a day that is not told here: {told[:400]!r}. Read it", False))
    printed = "\n".join([heading(f"{pid} — {label}", marks), *a.lines, *([""] if notes else []), *notes])
    return _Wording("in_force", printed, "\n".join(a.lines), tuple(gaps), text, a, tuple(begun))


def _wanted(law: _Law, article: str) -> tuple[str, str]:
    """(the block, the label) of an article that some text of the law has."""
    said = re.sub(r"^\s*(?:art[ií]culo|art\.?)\s*", "", article, flags=re.I).strip(" .-º°")
    m = re.fullmatch(rf"(?P<t>transitorio\s*)?(?P<n>\d+)\s*[º°]?[ -]*(?P<more>{_LATIN}|[A-Z])?(?P<u>\s*transitorio)?", said, re.I)
    if not m:
        die(f"{article!r} is not an article: write 67, \"94 bis\" or \"transitorio 2\"", EXIT_USAGE, tool=TOOL)
    pid = ("t" if m["t"] or m["u"] else "") + m["n"] + (f"-{_bare(m['more'])}" if m["more"] else "")
    found = law.text.find(pid)
    if not found:
        die(f"{law.id} ({law.now.name}, {law.now.title}) has no article {article} in its newest text: look at {_link(law.number, law.now.version)}", EXIT_NOT_FOUND, tool=TOOL)
    return pid, found[0].label


# ---------------- commands ----------------


def _past(day: str) -> None:
    if day > _law._today8():
        die(f"{_iso(day)} is still to come: nobody can say yet what the law will be", EXIT_USAGE, tool=TOOL)


def _court_gaps(law: _Law, pid: str) -> dict[str, bool]:
    told = _rulings(law.number, law.now.version, pid)
    return {f"SINALEVI lists judgments of the Constitutional Chamber that touch this article, and the text can still print what they annulled: {'; '.join(told[-6:])}. Read them": False} if told else {}


def _head(law: _Law) -> str:
    return f"{law.now.name}, {law.now.title}"


def cmd_text(a: argparse.Namespace) -> None:
    day = _law._check_date8(a.as_of, "--as-of") or _law._today8()
    _past(day)
    law = _open(a.id)
    if a.article:
        chosen = [_wanted(law, a.article)]
    elif day != _law._today8():
        die("an earlier day needs one article: add --article. Each article has its own changes", EXIT_USAGE, tool=TOOL)
    else:
        chosen = [(x.pid, x.label) for x in law.text.articles]
        recent = {x.id for listed in law.acts.values() for x in listed if x.signed > str(int(day) - OLD)}
        if len(recent) > MAX_STARTS:
            die(f"{len(recent)} acts of the last ten years changed this law, too many to ask for the start of each: add --article", EXIT_USAGE, tool=TOOL)
    found = [on(law, pid, label, day) for pid, label in chosen]
    gaps = {g: hard for w in found for g, hard in w.gaps}
    if len(found) == 1 and found[0].state == "unknown":
        die(next(iter(gaps)), EXIT_UPSTREAM, tool=TOOL)
    if a.article:
        gaps |= _court_gaps(law, chosen[0][0])
    if any(w.begun for w in found):
        gaps[STARTS_LIMIT] = False
    states = {w.state for w in found}
    state = "in_force" if "in_force" in states else sorted(states)[0]
    for told in (*gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {law.id}: {told}", tool=TOOL)
    text = found[0].text or law.text
    label = chosen[0][1] if a.article else ""
    link = _link(law.number, *((text.card.version, found[0].article.id) if a.article and found[0].article else (law.now.version,)))
    head = [f"# {_head(law)}{f', {label}' if label else ''}", "", f"- **Act:** `{law.id}`", f"- **Citation URL:** {link}", f"- **Text of:** {_iso(day)}", f"- **Source:** {_law.CREDITS['cr']}", *(f"- **WARNING:** {g}" for g in gaps)]
    write_artifact(
        a.out,
        safe_filename(f"{law.id}{f'_{chosen[0][0]}' if label else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(w.printed for w in found)]) + "\n",
        kind="law",
        source_url=text.url,
        retrieved_at=text.retrieved,
        source_bytes=text.body,
        citation_url=link,
        version_or_as_of=day,
        extra={"id": law.id, "jurisdiction": "cr", "official": True, "article": label or None, "act_status": state, "gaps": list(gaps), "unmerged_changes": []},
    )


def _rule_lines(a: _Article) -> list[str]:
    return a.lines + [f"{note('SINALEVI')}{n}" for n in a.notes]


def _rules(law: _Law, changes: list[_Act]) -> tuple[list[str], list[dict[str, Any]], dict[str, bool]]:
    """The transitional articles of the acts that changed the article around the days of the case, and their words on the start; then those of the law itself."""
    out: list[str] = []
    listed: list[dict[str, Any]] = []
    gaps: dict[str, bool] = {}
    for a in changes[:MAX_RULES]:
        law.start(a)
        text = _text(a.id, law.begun[a.id].version, a.name)
        rules = [x for x in text.articles if x.pid.startswith("t")]
        last = [x for x in text.articles if not x.pid.startswith("t") and any(re.search(r"\b[Rr]ige\b|\bRIGE\b|entrará? en vig|vigencia a partir", line) for line in x.lines)]
        key = f"cr/{a.id}"
        listed.append({"id": key, "rules": len(rules) + len(last)})
        out += [f"## {key}", ""]
        for x in (*last, *rules):
            out += [heading(f"{key}-{x.pid} — {a.name}, {x.label}", []), *_rule_lines(x), ""]
        if not rules and not last:
            gaps[f"{a.name} of {_iso(a.signed)} ({_link(a.id)}) has no transitional article in SINALEVI, and its words on its start may stand in another article: look into it"] = False
    if more := changes[MAX_RULES:]:
        gaps[f"what these acts say about older cases was not read here: {', '.join(f'{a.name} ({_link(a.id)})' for a in more)}"] = False
    if own := [x for x in law.text.articles if x.pid.startswith("t") and x.lines]:
        listed.append({"id": law.id, "rules": len(own)})
        out += [f"## {law.id}", ""]
        for x in own:
            out += [heading(f"{law.id}-{x.pid} — {law.now.name}, {x.label}", []), *_rule_lines(x), ""]
    return out, listed, gaps


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    _past(max(days.values()))
    law = _open(a.id)
    if not a.article:
        die(f"which article? For example `fazan compare {law.id} 67`", EXIT_USAGE, tool=TOOL)
    pid, label = _wanted(law, a.article)
    names = {day: [n for n, d in days.items() if d == day] for day in sorted(set(days.values()))}
    found = {day: on(law, pid, label, day) for day in names}
    gaps = {g: hard for w in found.values() for g, hard in w.gaps} | _court_gaps(law, pid)
    body: list[str] = []
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", words, ""]
    first = min(names)
    acts = law.changes(pid)
    if acts:
        gaps[STARTS_LIMIT] = False
    changes = sorted((x for x in acts if x.signed > str(int(first) - OLD) and x.signed <= max(names) and law.start(x) > str(int(first) - applicable.RECENT)), key=law.start, reverse=True)
    rules, listed, more = _rules(law, changes)
    waiting = [x for x in acts if x.signed > str(int(first) - OLD) and law.start(x) > max(names)]
    if waiting:
        gaps[f"an act that has not started yet changes {label}: {', '.join(f'{x.name} from {_iso(law.start(x))}' for x in waiting)}. Its words are not in the comparison"] = False
    now = found[max(names)]
    text = now.text or law.text
    return applicable.Comparison(
        act=law.id,
        article=label,
        title=f"{_head(law)}, {label}",
        body=[*body, RULES, "", *rules],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({w.same for w in found.values()}) > 1,
        changing_acts=listed,
        gaps=gaps | more,
        source_url=text.url,
        citation_url=_link(law.number, text.card.version, now.article.id if now.article else ""),
        recent=[f"cr/{x.id}" for x in changes if law.start(x) <= first],
        own={"official": True},
    )


def cmd_search(a: argparse.Namespace) -> None:
    query = re.sub(r"[^\w,.\-\"' ]", " ", " ".join(a.query.split()))
    if not any(c.isalnum() for c in query):
        die("write one or more words of the title, with their accents, or the number of the law", EXIT_USAGE, tool=TOOL)
    asked = {
        "pagina": 1, "radioBtnGroup": 1, "opcionSelected": 1, "textBuscar": query[:250], "textAnnio": "", "selectedBuscarEn": "F", "TipoNorma": "" if a.all else LAWS,
        "TipoPronunciamiento": "", "ClaseAsunto": "", "cantidadResultados": 100,
    }
    url = f"{SITE}/BusquedaSimple/Resultados"
    status, body, _, _ = cached_get(url, params=asked, timeout=60.0, ttl_s=1800, min_interval_s=1.2, tool=TOOL)
    if status != 200:
        die(f"the search of SINALEVI gave no usable answer (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    page = body.decode("utf-8", "replace")
    rows = _rows(page, "the results") if '"Data":[' in page or "Resultados para" not in page else []
    words = _bare(query).split()
    kept = {}
    for r in rows:
        more = str(r.get("IdSubNumeroNormativa") or "0").strip()
        name = f"{r['NombreTipoNorma']} {r['NumeroNormativa']}{'' if more == '0' else f'-{more}'} del {r['stringFechaNormativa']}"
        title = _flat(str(r["NombreNormativa"]))
        state = str(r.get("EstadoNorma") or "")
        kept[r["IdFichaNorma"]] = {"id": f"cr/{r['IdFichaNorma']}", "title": f"{name}: {title}{'' if state in ('Vigente', '') else f' ({state})'}", "citation_url": _link(r["IdFichaNorma"])}
    # A law that only changes another has its name too: "Reforma Código de Trabajo". So the title that says nothing more stands first.
    changes = re.compile(r": (?:reforma|adici|modific|deroga|interpreta|aprueba)", re.I)
    out = sorted(kept.values(), key=lambda r: (not all(w in _bare(r["title"]) for w in words), bool(changes.search(r["title"])), "(Derogado)" in r["title"], len(r["title"])))
    if not out:
        die(f"SINALEVI has no {'act' if a.all else 'law'} with {query!r} in its record. It needs accents: \"código\", not \"codigo\"{'' if a.all else '. Decrees and regulations: add --all'}", EXIT_NOT_FOUND, tool=TOOL)
    for r in out[: a.limit]:
        emit(r)


def add_parser(top: argparse._SubParsersAction) -> None:
    sub = top.add_parser("cr", help="Laws of Costa Rica from SINALEVI: the text of an article on a day, by the start of each act that changed it").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by the words of its title or by its number, such as 7527")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--all", action="store_true", help="decrees, regulations and treaties too")
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="An article on a day, or the whole law today")
    p.add_argument("id", help="cr/23655 (the number SINALEVI gives the law), or its address")
    p.add_argument("--article", help='the number of an article: 67, "94 bis", "transitorio 2"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "The words of an article on the dates of a case, with the transitional articles of the acts that changed it", comparison)
    p.add_argument("id")
    p.add_argument("--article")
