"""Law of Chile from Ley Chile, the database of the Library of the National Congress: `fazan law cl search|text|applicable`.

Ley Chile keeps every version of a law, each with the days on which it was in force. Its API needs a key of the user, which goes in the
address: `cached_get` keeps it out of everything that is saved, printed or logged. What was found on 29 December 2026:

  - Only service 7.2 (JSON) gives whole articles. Service 7 (XML) stops some of them in the middle of a word and does not say so.
  - `vigencia` holds the days of a version. `fecha_version` is the day of publication of a change, which can be months earlier.
  - A version that waits for an event has the invented day 2222-02-02. Here it has no day (`NEVER`).
  - For a day before the first version the service answers HTTP 200 with a few lines of the text and without a first day.
  - Service 80 lists a changing act under the version that it ended. Its own `inicioVigencia` is the day that counts.
  - The words of an article can run ahead of the law. Since 26 April 2024 article 22 of the Labour Code reads "cuarenta horas", and the
    act that wrote it sets 44, 42 and then 40 hours. Only a note of the Library says so, so a note about time never leaves "the same".
  - The Library's notes stand inside the sentences, sometimes inside a word. They are marked, and are taken out here. They are its own
    work, so they are not copied: the reader is told where one stands.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from functools import cached_property
import json
import os
import re
from typing import Any, Iterable, Iterator
from urllib.parse import urlencode

from lxml import etree, html as lxml_html

from fazan import _law
from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info
from fazan.act import recognise
from fazan.dated_text import IMAGE, NEVER, Act, By, Place, Text, Unit, Version, add_parser as add_commands, unique

TOOL = "law"
API = "https://www.bcn.cl/leychile/api/v1/servicio"
SITE = "https://www.bcn.cl/leychile/navegar"
KEY = "LEYCHILE_API_KEY"
GET_KEY = "Free, 500 requests a day: ask for a key of your own at https://www.bcn.cl/leychile/privado/admin/api/solicitud"
A_DAY = (500, 86400.0)
MOST = 60_000_000
FOUND = 50  # laws asked for in one search
LONG_START = 5  # years in which a change can still start in steps
PDF = "[PDF: see the page]"
_LAST_REAL = "21000101"  # a day after this one was invented by the source
_MONTHS = {m: n for n, m in enumerate("ENE FEB MAR ABR MAY JUN JUL AGO SEP OCT NOV DIC".split(), 1)}
_NOTES = {"n", "np", "rnp"}
_A_NOTE = " or ".join(f"contains(concat(' ', normalize-space(@class), ' '), ' {c} ')" for c in sorted(_NOTES))
_KNOWN = {"p", "ab", "img-responsive"}
_GONE = re.compile(r"(?:art[íi]culo|art\.?)\s*(\S.{0,40}?)[\s.\-–°º]+\(?(?:derogad[oa]|suprimid[oa]|suprime|supr[íi]mese|eliminad[oa])\)?[\s.\-–]*", re.I)
_TIMED = re.compile(r"vigencia|vigente|en vigor|\brig(?:e|en|ió|ieron|irá|irán)\b|a regir|gradual|implement|transitori|a contar|a partir|diferid|plazo", re.I)
_STARTS = r"(?:entrar[áa]n?|entren?|comenzar[áa]n?|empezar[áa]n?) (?:a regir|en vigencia|en vigor|a producir efectos)|\bregir[áa]n?\b|\brigen?\b"
_SPEAKS = re.compile(
    rf"{_STARTS}|entrada en (?:vigencia|vigor)|(?:con anterioridad|con posterioridad|anteriores|posteriores) a (?:la|esta|dicha) (?:fecha|vigencia|publicaci[óo]n|entrada|ley)"
    r"|(?:se aplicar[áa]n?|ser[áa]n? aplicables?|producir[áa]n? efectos)[^.;]{0,160}\b(?:vigencia|publicaci[óo]n|fecha|contar|partir)"
    r"|continuar[áa]n? (?:rigi[ée]ndose|vigentes?|en vigencia)|mantendr[áa]n? (?:su )?(?:vigencia|vigentes?)", re.I,
)
_STARTING = re.compile(_STARTS, re.I)
_PART = re.compile(r"\bart[íi]culos?\b|\bt[íi]tulos?\b|\bnumeral|\binciso|\bletras?\b|gradual|excepci[óo]n|\bsalvo\b|no obstante|sin perjuicio", re.I)
_COUNT = {w: n for n, w in enumerate("un dos tres cuatro cinco seis siete ocho nueve diez once doce".split(), 1)} | {
    w: n for n, w in enumerate("primer segundo tercer cuarto quinto sexto séptimo octavo noveno décimo undécimo duodécimo".split(), 1)} | {
    "uno": 1, "una": 1, "dieciocho": 18, "veinticuatro": 24, "treinta": 30, "treinta y seis": 36, "sesenta": 60, "noventa": 90, "ciento veinte": 120, "ciento ochenta": 180}
_DELAY = re.compile(rf"\b(\d{{1,3}}|{'|'.join(sorted(_COUNT, key=len, reverse=True))}) (d[íi]as?|mes(?:es)?|años?)\b", re.I)


def key() -> str:
    """The person's own key; ends the run when there is none."""
    value = os.environ.get(KEY, "").strip()
    if not value:
        die(f"nothing was looked up: the laws of Chile need a key of your own in the environment variable {KEY}. {GET_KEY}", EXIT_CREDS, tool=TOOL)
    if not (value.isascii() and value.isprintable()):
        die(f"{KEY} holds characters that no key has: copy it again", EXIT_CREDS, tool=TOOL)
    return value


def _flat(words: str) -> str:
    return " ".join(words.split())


# ---------------- the service ----------------


@dataclass(frozen=True)
class Answer:
    status: int
    body: bytes
    url: str
    when: str


def _not_json(body: bytes, _headers: Any = None) -> str | None:
    try:
        said = json.loads(body) if body.strip() else {}
    except ValueError:
        return "no readable answer"
    return None if isinstance(said, dict) else "an answer in another form"


def _not_xml(body: bytes, _headers: Any = None) -> str | None:
    try:
        return None if not body.strip() or _xml(body).tag in ("Versiones", "Normas") else "an answer in another form"
    except etree.XMLSyntaxError:
        return "no readable answer"


def _xml(body: bytes) -> Any:
    return etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))


def _ask(service: str, **asked: str) -> Answer:
    params = {name: value for name, value in asked.items() if value}
    status, body, headers, _ = cached_get(
        f"{API}/{service}/", params=params, secret={"secret": key()}, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.1, largest=MOST, quota=A_DAY,
        check=_not_json if service == "7.2" else _not_xml, tool=TOOL,
    )
    url = f"{API}/{service}/?{urlencode(params)}"
    if status == 401 and body.strip():
        die(f"Ley Chile did not accept the key in {KEY} (HTTP 401). {GET_KEY}", EXIT_CREDS, tool=TOOL)
    if status in (401, 403):
        die(f"the server of Ley Chile refused this program (HTTP {status}) and said nothing about the key. This does not say whether the law exists; try again later", EXIT_UPSTREAM, tool=TOOL)
    return Answer(status, body, url, headers.get(RETRIEVED_AT, ""))


def _failed(a: Answer, what: str) -> None:
    told = "an empty answer" if a.status == 200 else f"HTTP {a.status}"
    die(f"Ley Chile gave {told} for {what} ({a.url}). This says nothing about the law; try again later", EXIT_UPSTREAM, tool=TOOL)


def _day(iso: object) -> str:
    """A day of the service as YYYYMMDD: "" when there is none, NEVER for an invented one."""
    if not iso:
        return ""
    day = date.fromisoformat(str(iso)).strftime("%Y%m%d")
    return NEVER if day >= _LAST_REAL else day


def _published(said: str) -> str:
    """"15-ENE-2024" -> "2024-01-15"."""
    m = re.fullmatch(r"(\d{1,2})-([A-Z]{3})-(\d{4})", said.strip().upper())
    return f"{m[3]}-{_MONTHS[m[2]]:02d}-{int(m[1]):02d}" if m and m[2] in _MONTHS else ""


def _named(kind: str, number: str) -> str:
    """"Ley 21.643", "DFL 1"."""
    kind = {"ley": "Ley", "dfl": "DFL", "dto": "Decreto", "dl": "DL"}.get(kind.strip().lower(), kind.strip())
    number = number.strip()
    return f"{kind} {int(number):,}".replace(",", ".") if kind == "Ley" and number.isdigit() else f"{kind} {number}"


def link(number: str, day: str = "") -> str:
    return f"{SITE}?idNorma={number.removeprefix('cl/')}" + (f"&idVersion={_law._iso_date(day)}" if day and day != NEVER else "")


# ---------------- the words of a version ----------------


_ACCENTS = str.maketrans("áéíóúü", "aeiouu")  # the ñ stays: the Labour Code has an article 183 N and an article 183 Ñ
_ONES = {"primer": 1, "segund": 2, "tercer": 3, "cuart": 4, "quint": 5, "sext": 6, "septim": 7, "octav": 8, "noven": 9, "decim": 10, "undecim": 11, "duodecim": 12}
_TENS = {"decim": 10, "vigesim": 20, "trigesim": 30, "cuadragesim": 40, "quincuagesim": 50, "sexagesim": 60}


def _ordinal(word: str) -> int:
    """"decimoquinta" -> 15, "vigésimo primero" -> 21; 0 for another word."""
    stem = re.sub(r"[oa]?$", "", word.replace(" ", ""))
    if stem in _ONES or stem in _TENS:
        return _ONES.get(stem) or _TENS[stem]
    for ten, n in _TENS.items():
        rest = re.sub(r"^[oa]", "", stem.removeprefix(ten)) if stem.startswith(ten) else ""
        if rest in _ONES or f"o{rest}" in _ONES:
            return n + (_ONES.get(rest) or _ONES[f"o{rest}"])
    return 0


def _key(number: str) -> str:
    """A number as it is compared: "1º", "primero" and "1.o" are 1; "183-A" and "183 a" are 183a; "1.545" is 1545; "primero transitorio" is 1t."""
    said = _flat(number.lower().translate(_ACCENTS))
    said, passing = re.subn(r"\b(?:disposicion(?:es)? )?transitori[oa]s?\b", " ", said)
    said = _flat(said).strip(" .-–")
    if m := re.match(r"[a-zñ]+(?: [a-zñ]+)?", said):  # two words first: "decimo quinto"
        for words in (m[0], m[0].partition(" ")[0]):
            if n := _ordinal(words):
                said = f"{n}{said[len(words):]}"
                break
    said = re.sub(r"^(\d+)\s*(?:\.?[º°ª]|\.o\b)", r"\1", said)
    said = re.sub(r"^(\d{1,3})\.(\d{3})(?!\d)", r"\1\2", said)
    return re.sub(r"(?<!\d)\.|\.(?!\d)|[\s\-–º°]", "", said) + ("t" if passing else "")


_PROVISION = re.compile(r"(?:art[íi]culo(?P<many>s)?|arts?\.?|disposici[óo]n(?= transitoria))\s*(?P<number>\S.*?)(?:\s*\((?P<of>[^()]*)\))?", re.I)


def _split(name: str) -> tuple[str, str]:
    """(number, what stands in brackets) of a provision: "Artículo 1545 (DEL ART. 2)". ("", "") when the name is none."""
    m = _PROVISION.fullmatch(_flat(name))
    number = _key(m["number"]) if m else ""
    return (number, re.sub(r"[\W_]", "", (m["of"] or "").lower().translate(_ACCENTS))) if m and re.search(r"\d" if m["many"] else r"\d|^(?:unico|final)|^t$", number) else ("", "")


@dataclass(frozen=True)
class Words:
    lines: tuple[str, ...]
    notes: tuple[str, ...]  # of the Library, for this program only
    cited: tuple[str, ...]  # the days on which the acts named in the margin were published
    odd: str = ""  # marks that are not known here


def _dates(said: str) -> list[str]:
    out = []
    for d, m, y in re.findall(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", said):
        try:
            out.append(date(int(y), int(m), int(d)).strftime("%Y%m%d"))
        except ValueError:
            continue
    return out


def words_of(part: str) -> Words:
    """The words of the law in one part of a version, without the notes that the Library set between them."""
    if not part.strip():
        return Words((), (), ())
    root = lxml_html.fragment_fromstring(part, create_parent="div")
    classes = lambda e: set((e.get("class") or "").split())  # noqa: E731
    notes, cited = [], []
    for e in root.xpath(f".//*[{_A_NOTE}][not(ancestor::*[{_A_NOTE}])]"):
        said = _flat(" ".join(e.itertext()))
        if "np" in classes(e):
            notes.append(said)
        elif "n" in classes(e):
            cited += _dates(said)
        e.drop_tree()  # keeps the words behind it, also when they go on in the middle of a word
    odd = sorted({c for e in root.iter() if isinstance(e.tag, str) for c in classes(e)} - _KNOWN)
    out: list[str] = []
    held: list[str] = []

    def flush() -> None:
        if words := _flat("".join(held)):
            out.append(words)
        held.clear()

    def walk(e: Any) -> None:
        held.append(e.text or "")
        for child in e:
            if isinstance(child.tag, str):
                block = child.tag in ("div", "p", "li", "tr", "table", "ul", "ol")
                if block or child.tag == "br":
                    flush()
                if child.tag in ("img", "object", "svg"):
                    held.append(f" {IMAGE} ")
                elif "ab" in classes(child):
                    held.append(f" {PDF} ")
                elif child.tag in ("td", "th"):
                    walk(child)
                    held.append(" | ")
                else:
                    walk(child)
                if block:
                    flush()
            held.append(child.tail or "")

    walk(root)
    flush()
    return Words(tuple(out), tuple(notes), tuple(cited), ", ".join(odd))


@dataclass(frozen=True)
class Part:
    code: str
    name: str
    above: tuple[str, ...]
    words: Words
    holds: int  # parts below it


def _parts(said: dict[str, Any]) -> Iterator[Part]:
    """The parts of a version in their order. The names stand in a list of their own, by the number of the part."""
    names: dict[str, tuple[str, tuple[str, ...]]] = {}

    def name(rows: list[dict[str, Any]], above: tuple[str, ...]) -> None:
        for row in rows:
            names[str(row["i"])] = (_flat(str(row["n"])), above)
            name(row.get("h") or [], (*above, _flat(str(row["n"]))))

    def read(rows: list[dict[str, Any]]) -> Iterator[Part]:
        for row in rows:
            code = str(row["i"])
            yield Part(code, *names.pop(code), words_of(str(row["t"] or "")), len(row.get("h") or []))
            yield from read(row.get("h") or [])

    name(said["estructura"], ())
    yield from read(said["html"])
    if names:
        raise ValueError(f"no words for {len(names)} parts")


def _cut(lines: tuple[str, ...]) -> str:
    """A last line that breaks off: a sentence without its full stop. "" for a short one, as in a list or a table."""
    last = lines[-1] if lines else ""
    return last[-50:] if len(last) > 60 and re.search(r"[\w,]$", last) else ""


def units_of(said: dict[str, Any], page: str, end: str) -> tuple[Unit, ...]:
    """The provisions of a version, and its headings and other words. end: the last day of the version."""
    out = []
    act_page = page.partition("&")[0]  # one note, told once for all versions that have it
    for part in _parts(said):
        number, _ = _split(part.name)
        w = part.words
        text = " ".join(w.lines)
        gone = bool(number and (m := _GONE.fullmatch(text)) and _key(m[1]) == number.removesuffix("t"))
        doubt = ""
        if w.odd:
            doubt = f"the text of {part.name} has marks that this program does not know ({w.odd}): read it at {page}"
        elif PDF in text:
            doubt = f"words of {part.name} stand only in a PDF: read them at {page}"
        elif number and part.holds:
            doubt = f"{part.name} holds {part.holds} other parts, which are not shown with it: ask for each one, or read them at {page}"
        elif number and not w.lines:
            doubt = f"Ley Chile gives no words of {part.name}: look at {page}"
        elif number and not gone and (cut := _cut(w.lines)):
            doubt = f"{part.name} ends without a full stop in Ley Chile ({cut!r}), so words can be missing: compare it with {page} and with the Diario Oficial"
        elif late := [d for d in w.cited if end < d <= _law._today8()]:
            doubt = f"the text of {part.name} already names an act published on {_law._iso_date(max(late))}, after the last day of this version: its day is not sound. Look at {page}"
        until, hints = "", []
        for told in w.notes:
            days, timed = _dates(told), bool(_TIMED.search(told))
            latest = max(days, default="")
            until = max(until, NEVER if timed and not latest else f"{int(latest[:4]) + LONG_START}{latest[4:]}" if timed else latest)
            hints.append(
                f"a note of the Library beside {part.name} speaks of when these words or a change of them apply{f', by an act of {_law._iso_date(latest)}' if latest else ''}. The words can already be those of a later day: "
                f"read the note at {act_page}, and the rule of that act" if timed else f"the Library has a note on {part.name}{f' that names {_law._iso_date(latest)}' if latest else ''}, such as a later act that interprets it: read it at {act_page}"
            )
        passing = "transitori" in f"{' '.join(part.above)} {part.name}".lower()
        own = re.sub(r"[\"“«][^\"”»]*[\"”»]", " ", text)  # an act that changes others quotes their new words
        out.append(Unit(
            re.sub(r"[^\w.-]+", "-", f"art-{number}{f'-p{part.code}' if '(' in part.name else ''}" if number else part.name[:60]).strip("-") or f"part-{part.code}",
            part.name[:200], "", () if gone else w.lines, number, gone=gone, code=part.code, doubt=doubt, until=until, open=tuple(dict.fromkeys(hints)),
            speaks=bool(number and not gone and (passing or _SPEAKS.search(own))),
        ))
    return unique(out)


# ---------------- an act ----------------


def _number(asked: str) -> str:
    named = recognise(asked)
    if not named or named.source != "cl":
        die(
            f"{asked!r} is not a number of Ley Chile: write cl/207436, with the idNorma that stands in the address of the law on bcn.cl. The number of the law itself is another one: "
            "`fazan search --in cl 21643` finds it", EXIT_USAGE, tool=TOOL,
        )
    return named.id


def _law_text(number: str, day: str = "") -> tuple[Answer, dict[str, Any]]:
    """What service 7.2 says of a law, today or in the version that began on a day."""
    a = _ask("7.2", idNorma=number.removeprefix("cl/"), idVersion=_law._iso_date(day) if day else "")
    if b"no se encuentra en nuestra Base de Datos" in a.body or a.status == 200 and not a.body.strip() and not day:
        die(f"Ley Chile has no {number}. Find the law with `fazan search --in cl WORDS`", EXIT_NOT_FOUND, tool=TOOL)
    if a.status != 200 or not a.body.strip():
        _failed(a, f"{number}{f' from {_law._iso_date(day)}' if day else ''}")
    said = json.loads(a.body)
    try:
        if str(said["metadatos"]["id_norma"]) != number.removeprefix("cl/") or not isinstance(said["html"], list) or not isinstance(said["estructura"], list):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        _misread(a, "it is not the law that was asked for")
    return a, said


def _misread(a: Answer, why: object) -> None:
    die(f"the answer of Ley Chile for {a.url} was not understood ({why}). Read the law at {SITE}", EXIT_UPSTREAM, tool=TOOL)


def _text(number: str, begins: str, end: str, a: Answer, said: dict[str, Any]) -> Text:
    page = link(number, begins)
    try:
        if _day((said["metadatos"].get("vigencia") or {}).get("inicio_vigencia")) != begins:
            die(f"Ley Chile gave another version of {number} than the one of {_law._iso_date(begins)} that was asked for ({a.url}): nothing was compared. Try again later", EXIT_UPSTREAM, tool=TOOL)
        units = units_of(said, page, end)
    except (ValueError, KeyError, TypeError, AttributeError, etree.LxmlError) as exc:
        _misread(a, exc)
    if only_pdf(units):
        return Text((), a.url, a.when, a.body, (f"Ley Chile has the text of {number} from {_law._iso_date(begins)} only as a PDF, which was not read: open {page}",))
    return Text(units, a.url, a.when, a.body, () if any(u.lines for u in units) else (f"Ley Chile has no words of this version that a program can read: open {page}",))


def only_pdf(units: Iterable[Unit]) -> bool:
    return any("disponible solamente en formato PDF" in " ".join(u.lines) for u in units)


@dataclass(frozen=True)
class Row:
    """A version of a law or of one part of it, as service 80 lists it."""

    begins: str
    ends: str  # "" for the last one
    first: bool  # the source calls it the original text


def _rows(number: str, part: str = "") -> tuple[list[Row], list[By]] | None:
    """(the versions from the oldest, the acts that made them with the day of each one's start). None when the service does not have it."""
    a = _ask("80", idNorma=number.removeprefix("cl/"), idParte=part)
    if a.status != 200 or not a.body.strip():
        return None
    try:
        root = _xml(a.body)
        if root.get("id_norma") != number.removeprefix("cl/"):
            raise ValueError("it is about another law")
        rows = [Row(_day(v.get("vigenteDesde")), _day(v.get("vigenteHasta")), v.get("tipoVersion") in ("Texto Original", "Única")) for v in root]
        rows = [replace(r, begins=NEVER) if "Evento" in str(v.get("tipoVersion")) else r for r, v in zip(rows, root)]
        acts: dict[tuple[str, str], By] = {}
        for m in root.iter("Modificatoria"):
            by = f"cl/{int(m.get('idNorma') or '')}"
            day, out = _day(m.get("inicioVigencia")), _published(m.get("fechaPublicacion") or "")
            name = _named(m.get("tipoNorma") or "act", m.get("nroNorma") or "")
            acts[by, day] = By(by, f"{name}{f', published on {out}' if out else ''}", day, link(by))
    except (ValueError, TypeError) as exc:
        _misread(a, exc)
    return sorted(rows, key=lambda r: r.begins), sorted(acts.values(), key=lambda b: b.day)


def _after(day: str, count: str, unit: str) -> str:
    """A day on which so much time after this one is certainly over."""
    n = int(count) if count.isdigit() else _COUNT[count.lower()]
    days = {"d": 1, "m": 31, "a": 366}[unit[0].lower()] * n
    # "el primer día del mes subsiguiente" ends two months later at most
    return (date.fromisoformat(_law._iso_date(day)) + timedelta(days=days + 62)).strftime("%Y%m%d")


def _steps(u: Unit, start: str, published: str) -> str:
    """The last day on which a part of an act or of a change can still start, by a rule of the act that names a day or a delay. "" when it has none."""
    text = " ".join(u.lines)
    if not u.speaks or not _STARTING.search(text) or not _PART.search(re.sub(r"^art[íi]culo", "", text, flags=re.I)):
        return ""
    return max([d for d in _law.dates_in(text) if d > start] + [_after(published or start, n, unit) for n, unit in _DELAY.findall(text)], default="")


def staged(units: Iterable[Unit], start: str, published: str) -> tuple[str, str]:
    """(day, article) when a new act says that some of its provisions start later than the others: the source gives the act one first day."""
    late = max(((_steps(u, start, published), u.label) for u in units), default=("", ""))
    return late if late[0] > start else ("", "")


@dataclass(frozen=True)
class Record:
    """What Ley Chile says of a law as a whole."""

    number: str
    said: dict[str, Any]

    def get(self, name: str) -> Any:
        return self.said["metadatos"].get(name)

    @cached_property
    def title(self) -> str:
        kinds = self.get("tipos_numeros") or [{}]
        number = _named(str(kinds[0].get("descripcion") or ""), str(kinds[0].get("numero") or ""))
        return ", ".join(x for x in (number if re.search(r"\d", number) else "", _flat(str(self.get("titulo_norma") or ""))) if x) or self.number

    @cached_property
    def rows(self) -> list[Row]:
        """The versions, the oldest first."""
        out = []
        for v in self.get("vigencias"):
            kind = str(v.get("tipo_version_s"))
            begins = _day(v["desde"])
            if not begins:
                raise ValueError("a version without a first day")
            out.append(Row(NEVER if "Evento" in kind else begins, _day(v.get("hasta")), kind in ("Texto Original", "Única") or "Diferida" in kind))
        if not out:
            raise ValueError("no versions")
        return sorted(out, key=lambda r: r.begins)

    def unclear(self) -> tuple[tuple[str, str], ...]:
        out = []
        if by := self.get("refundido_por"):
            day = re.search(r"\b(\d\d)-(\d\d)-(\d{4})\b", str(by))
            since = f"{day[3]}{day[2]}{day[1]}" if day else ""
            out.append((since, f"Ley Chile says that a consolidated text took the place of {self.number}: {_flat(str(by)[: day.start()] if day else str(by))}{f', published on {_law._iso_date(since)}' if since else ''}. For the days since then compare that text: find it with `fazan search --in cl WORDS`"))
        if self.get("derogacion_tacita"):
            out.append(("", f"Ley Chile notes that a later law may have repealed {self.number}, or a part of it, without saying so: look at {link(self.number)}"))
        if self.get("derogado") and not self.get("fecha_derogacion"):
            out.append(("", f"Ley Chile calls {self.number} repealed and gives no day for it: look at {link(self.number)}"))
        return tuple(out)


def open_act(asked: str) -> Act:
    number = _number(asked)
    today = _law._today8()
    answer, said = _law_text(number)
    law = Record(number, said)
    try:
        rows, over, now = law.rows, _day(law.get("fecha_derogacion")) if law.get("derogado") else "", _day((law.get("vigencia") or {}).get("inicio_vigencia"))
        act = Act(number, law.title, link(number), [], over=over, unclear=law.unclear())
        made = _day(law.get("fecha_publicacion"))
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        _misread(answer, exc)

    def read(begins: str, end: str) -> Text:
        return _text(number, begins, end, *((answer, said) if begins == now else _law_text(number, begins)))

    begun = [r for r in rows if r.begins <= today]
    act.versions = [Version(r.begins, link(number, r.begins), lambda r=r: read(r.begins, r.ends or today)) for r in begun if not over or r.begins < over]
    follows = [*(r.begins for r in rows[1:]), NEVER]
    act.holes = tuple(_next(r.ends) for r, after in zip(rows, follows) if r.ends not in ("", NEVER) and _next(r.ends) < after)
    act.began = rows[0].begins if rows[0].first else ""
    if len(begun) == 1 and act.versions and only_pdf([Unit("", "", "", words_of(str(p.get("t") or "")).lines) for p in said["html"] if isinstance(p, dict)]):
        die(" ".join([f"Ley Chile has the text of {number} ({act.title}) only as a PDF, which this program does not read: open {act.link}.", *(why for _, why in act.unclear)]), EXIT_UPSTREAM, tool=TOOL)
    if law.get("refunde_a") and act.began:
        act.before = f"{number} is a consolidated text that started on {_law._iso_date(act.began)}. For the days before, Ley Chile names the older text: {_flat(str(law.get('refunde_a')))}"
    limits = []
    if over:
        act.ended_by = lambda: _enders(number, over)
        limits.append(f"Ley Chile says that {number} was repealed on {_law._iso_date(over)}. The act that did it can keep it for older cases, or for a part of the country: read its transitional articles")
    if act.began == NEVER:
        limits.append(f"{number} waits for an event, and the day of its start is open: read its transitional articles at {act.link}")
    try:
        if any(words_of(str(p.get("t") or "")).notes for p in said["html"][:1]):
            limits.append(f"the Library has a note at the head of {number}, on the law as a whole: read it at {act.link}")
    except (AttributeError, etree.LxmlError) as exc:
        _misread(answer, exc)
    act.limits = tuple(limits)
    if not over:
        act.missing = {"Ley Chile does not say how soon it takes in a new law: a change published in the last days can be missing": False}
    if act.versions and act.began and int(today[:4]) - int(act.began[:4]) < 8:
        act.staged = staged(act.versions[0].text.units, act.began, made)
    return act


def _next(day: str) -> str:
    return (date.fromisoformat(_law._iso_date(day)) + timedelta(days=1)).strftime("%Y%m%d")


def _enders(number: str, over: str) -> list[By]:
    held = _rows(number)
    return [b for b in held[1] if b.day == over] if held else []


def refine(act: Act, version: Version, units: list[Unit]) -> list[Unit]:
    """The first day of the words of a provision and the acts that changed it, from the list that the source keeps for it."""
    if len(units) > 1 and len({u.key for u in units}) == 1 and units[0].key:
        ways = "; ".join(f"{u.code} for {u.label}" for u in units)
        return [replace(u, open=(*u.open, f"to take one of them, give `--article` the number of the part: {ways}")) for u in units]
    after = next((v.begins for v in act.versions if v.begins > version.begins), NEVER)
    return [_dated(act, version, u, after) if len(units) < 4 else u for u in units]


def _dated(act: Act, version: Version, u: Unit, after: str) -> Unit:
    doubt = lambda why: replace(u, doubt=u.doubt or f"{why}. Look at {version.link}")  # noqa: E731
    held = _rows(act.id, u.code)
    if held is None:
        return doubt(f"Ley Chile gave no list of the versions of {u.label}, so it is not known when its words began or who changed them")
    rows, acts = held
    today = _law._today8()
    since = max((r.begins for r in rows if r.begins < after and r.begins <= today), default="")
    if not since:
        return doubt(f"Ley Chile prints {u.label} in a version older than the first day that it gives for it")
    if since > version.begins:
        return doubt(f"Ley Chile has other words of {u.label} from {_law._iso_date(since)}, and no text of the law from that day")
    if (ends := next(r.ends for r in rows if r.begins == since)) and ends < version.begins:
        return doubt(f"Ley Chile says that the words of {u.label} ended on {_law._iso_date(ends)}, and still prints them")
    more = []
    if since > rows[0].begins and not any(b.day == since for b in acts):
        more.append(f"Ley Chile dates the words of {u.label} from {_law._iso_date(since)} and names no act for them: look for it in the Diario Oficial")
    if undated := [b.name for b in acts if not b.day]:
        more.append(f"Ley Chile names acts that changed {u.label} and gives no day for them: {', '.join(undated)}")
    for day in sorted({r.begins for r in rows if r.begins > today}):
        by = ", ".join(b.name for b in acts if b.day == day)
        more.append(f"Ley Chile already has other words of {u.label} that {'wait for an event, so the day of their start is open' if day == NEVER else f'start on {_law._iso_date(day)}'}{f' ({by})' if by else ''}")
    begins = {r.begins for r in rows}
    return replace(
        u, ended_by=tuple(b for b in acts if since < b.day <= today and b.day not in begins), changed_by=tuple(b for b in acts if b.day and b.day <= since), open=(*u.open, *more),
        # The first version of an old law says nothing on when its words began.
        since=since if since > act.versions[0].begins or act.began == since else "",
    )


def find(units: Iterable[Unit], article: str) -> list[Unit]:
    units = list(units)
    said = _flat(article)
    if re.fullmatch(r"\d{5,}", said):
        return [u for u in units if u.code == said]
    words = re.sub(r"\s*\(?\bdel art[^()]*\)?$", lambda m: f" ({m[0].strip(' ()')})", said, flags=re.I)  # "1 del art. 2" as the source writes it
    words = re.sub(r"(?<=\w)[,.]?\s+(?:incisos?|inc\.|letras?|literal|numeral(?:es)?|n[úu]meros?|n[°º]|p[áa]rrafos?)\s*[\w(].*$", "", words, flags=re.I)
    number, of = _split(words if _split(words)[0] else f"art. {words}")
    if found := [u for u in units if u.key and u.key == number]:
        return [u for u in found if _split(u.label)[1] == of] if of else found
    return [u for u in units if not u.key and u.label.lower() in (said.lower(), f"artículo {words.lower()}")]


def rules(by: By) -> list[Unit] | None:
    """The articles of a changing act on its start and on older cases, without those that only write new words into other laws."""
    a = _ask("7.2", idNorma=by.id.removeprefix("cl/"))
    if a.status != 200 or not a.body.strip():
        return None
    try:
        said = json.loads(a.body)
        units, published = units_of(said, by.page, _law._today8()), _day(said["metadatos"].get("fecha_publicacion"))
    except (ValueError, KeyError, TypeError, AttributeError, etree.LxmlError):
        return None
    return None if only_pdf(units) else [replace(u, until=_steps(u, by.day, published)) for u in units if u.speaks]


# ---------------- search ----------------


def search(query: str) -> list[dict[str, str]]:
    number = re.sub(r"(?<=\d)\.(?=\d{3}\b)", "", query)
    law_no = m[1] if (m := re.fullmatch(r"(?:ley )?(?:n[°ºo.]* ?)?(\d{1,6})", number.strip(), re.I)) else ""
    a = _ask("61", cadena=law_no or query, cantidad=str(FOUND))
    if a.status != 200 or not a.body.strip():
        _failed(a, f"a search for {query!r}")
    rows, order = [], []
    try:
        root = _xml(a.body)
        for n, law in enumerate(root):
            of: dict[str, str] = {}
            for e in law.iter():
                of.setdefault(str(e.tag), _flat(e.text or ""))  # a law can have several numbers: the first counts
            title = _flat(law.findtext("TituloNorma") or "")
            kind, no = of.get("Abreviacion", ""), of.get("Numero", "")
            named = _named(kind, no) if re.search(r"\d", no) else ""
            ident = f"cl/{int(of['IdNorma'])}"
            rows.append({"id": ident, "title": ", ".join(x for x in (named, title) if x), "published": _published(of.get("FechaPublicacion", "")), "citation_url": link(ident)})
            order.append((not (law_no and no == law_no and kind.lower() == "ley"), not (law_no and no == law_no), n))
        total = int(root.get("total") or len(rows))
    except (ValueError, KeyError) as exc:
        _misread(a, exc)
    if total > len(rows):
        info(f"Ley Chile found {total} and gave the first {len(rows)}: add a word when yours is not there", tool=TOOL)
    return [row for _, row in sorted(zip(order, rows), key=lambda r: r[0])]


def add_parser(top: Any) -> None:
    add_commands(top, Place(
        "cl", f"Laws, codes and decrees of Chile from Ley Chile, each as it stood on a day (needs a free key in {KEY})", open_act, find, search, rules, refine,
        all_noted=True, name="Ley Chile, Biblioteca del Congreso Nacional", strict=True,
    ))
