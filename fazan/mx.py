"""Federal laws of Mexico from the Chamber of Deputies: `fazan law mx search|text|applicable`.

The Chamber (LeyesBiblio) keeps one PDF for each law, with today's text. Under a changed article, paragraph or fraction it writes the days
on which the changes were published in the Diario Oficial de la Federación: "Artículo reformado DOF 27-12-2022". A change is worked in
as soon as it is published, also when it starts later. The transitional articles of the law and, from 1998, of every decree that changed
it stand behind the text, each decree under the day of its publication: there the start of a change is read. So today's words are proven
back to the last change; earlier wordings are not here.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
import html
import re
import unicodedata

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die
from fazan.act import recognise
from fazan.one_text import Change, Law, Provision, absent, add_parser as add_commands
from fazan.passages import heading, is_note, note as note_of
from fazan.pdfium import Cuts

TOOL = "law"
SITE = "https://www.diputados.gob.mx/LeyesBiblio/"
MAX_RULES = 6
_DAY = r"\d\d-\d\d-\d{4}"
_ONE_DAY = re.compile(_DAY)
_LATIN = r"(?i:bis|ter|qu[aá]ter|quinquies|quintus|sexies|sextus|septies|s[eé]ptimus|octies|octavus|nonies|decies)"
# "76.-", "1o.", "4o.-A.", "283 Quáter.-", "899-F.-", "77 bis 35 A.-", "268 Bis-1.-", "84E.-"
_NUMBER = rf"(?P<n>\d+)(?:\s?[oO]\b\.?|\s?[º°]\.?)?(?P<rest>(?:[ -]?(?:{_LATIN}\b|[A-ZÑ]{{1,2}}\b|(?<=[ -])\d{{1,3}}\b)|(?<=\.)-[A-Z]\b)*)"
_ARTICLE = re.compile(rf"(?:Art[ií]culo|ART[IÍ]CULO)\s+{_NUMBER}\s*(?P<end>\.\s?[-–—]?|[-–—:]|$)\s*(?P<words>.*)")
_LIKE_ARTICLE = re.compile(r"(?:Art[ií]culos?|ART[IÍ]CULOS?)\s+\d+\S*(?!\s+(?:de|del|y|o|a|fracci)\b)")
_ORDINAL = r"(?:[IVXLC]+|\d+[oaº°]?|(?i:[uú]nic[oa]|primer[oa]?|segund[oa]|tercer[oa]?|cuart[oa]|quint[oa]|sext[oa]|s[eé]ptim[oa]|octav[oa]|noven[oa]|(?:und[eé]|duod[eé])?cim[oa]|d[eé]cim[oa](?: ?[a-z]+)?|vig[eé]sim[oa](?: [a-z]+)?|trig[eé]sim[oa](?: [a-z]+)?|preliminar|especial))"
_HEAD = re.compile(rf"Últimas? Reformas? DOF {_DAY}|Secretaría General|Secretaría de Servicios Parlamentarios|(?:Nueva Ley|Nuevo C[oó]digo|Sin reforma\w*).{{0,30}}DOF {_DAY}")
_LEVELS = {"libro": 0, "parte": 1, "titulo": 2, "capitulo": 3, "seccion": 4}
_DIVISION = re.compile(rf"(?P<kind>LIBRO|PARTE|T[IÍ]TULO|CAP[IÍ]TULO|SECCI[OÓ]N|Libro|Parte|T[ií]tulo|Cap[ií]tulo|Secci[oó]n)\s+{_ORDINAL}(?!\w)(?:[ -]+(?:{_LATIN}|[A-Z])\b)?\s*(?:$|[.:–-].*|[A-ZÁÉÍÓÚ(].*)")
_TRANSITIONAL = re.compile(r"(?:ART[IÍ]CULOS? |DISPOSICIONES )?TRANSITORI[OA]S?(?: DE .*| DEL .*)?[.:]?|(?:Art[ií]culos? |Disposiciones )?Transitori[oa]s?[.:]?")
_DECREES = re.compile(r"ART[IÍ]CULOS TRANSITORIOS DE (?:LOS )?DECRETOS DE REFORMA")
_PUBLISHED = re.compile(r"Publicad[oa]s? en el Diario Oficial de la Federación el (.{8,40})")
_NEXT_DECREE = re.compile(r"(?:DECRETO|ACUERDO|RESOLUCI[OÓ]N|LEY|FE DE|FE de|Fe de erratas|SENTENCIA|DECLARATORIA|Declaratoria|OFICIO|NOTIFICACI[OÓ]N|PUNTOS|ANEXO|ACLARACI[OÓ]N|C[OÓ]DIGO|CONSTITUCI[OÓ]N|AVISO|NOTA)\b")
_SIGNED = re.compile(r"(?:SAL[OÓ]N DE SESIONES|(?:Ciudad de )?M[eé]xico,? ?(?:D\. ?F\.|,? Distrito Federal)?,? ?(?:a )?\d|En cumplimiento de lo dispuesto por la fracci[oó]n I del [Aa]rt[ií]culo 89)")
# What the Chamber writes itself. Its lines stand under the words they are about, in smaller letters.
_NOTE = re.compile(
    r"(?:Art[ií]culos?|Fracci[oó]n(?:es)?|P[aá]rrafos?|Incisos?|Subincisos?|Numeral(?:es)?|Apartados?|Bases?|Cap[ií]tulos?|Secci[oó]n(?:es)?|T[ií]tulos?|Libros?|Ep[ií]grafes?|Denominaci[oó]n|Tablas?|Tarifas?|Tabulador|Cuotas?|Montos?|Multas?|Cantidad(?:es)?"
    r"|Fe de erratas|Reformas?|Suspensi[oó]n provisional|Encabezado|Rubro|Anexos?|Punto|Sustancias?|Enunciado|Definici[oó]n|L[ií]nea|Porci[oó]n)\b(?P<about>.*)", re.I,
)
_DEED = re.compile(r"\b(?:reformad|adicionad|derogad|recorrid|reubicad|compilad|actualizad|declarad|original|publicad|vinculad|reestructurad|suspensi|erratas|derog[oó]|modificad|suprimid|abrogad|corregid)", re.I)
_MORE = re.compile(rf"(?:{_DAY}|DOF ?{_DAY}|\(antes |(?:Reformad|Adicionad|Derogad|Recorrid|Reubicad|Compilad|Actualizad|Declarad|Denominación|Fe de erratas|Republicad|Fracción reformad|Artículo reformad)\w*.*DOF ?{_DAY})")
_NOT_WORDS = re.compile(r"denominaci|numeraci|ep[ií]grafe", re.I)
_CHANGED = re.compile(r"reformad|adicionad|derogad|recorrid|reestructurad|modificad|erratas|declarad", re.I)
_INVALID = re.compile(r"inv[aá]lid|invalidez|inconstitucional", re.I)
_GONE = re.compile(r"\W*(?:se )?derog(?:a|an|ad[oa]s?)\W*", re.I)
_MARKER = re.compile(r"(?:[IVXLCDM]+(?: (?:Bis|Ter|Qu[aá]ter)(?: \d+)?)?[.)]|[A-Za-z][.)]|\d{1,3}[.)])(?:\s|$)")
_AMOUNTS = re.compile(r"Miscel[aá]nea Fiscal para (?:el (?:ejercicio|año)(?: fiscal)?(?: de)? )?(20\d\d)", re.I)
_COUNT = {
    name: n for n, name in {
        1: "un", 2: "dos", 3: "tres", 4: "cuatro", 5: "cinco", 6: "seis", 7: "siete", 8: "ocho", 9: "nueve", 10: "diez", 12: "doce", 15: "quince", 18: "dieciocho", 20: "veinte", 24: "veinticuatro",
        30: "treinta", 40: "cuarenta", 45: "cuarenta y cinco", 60: "sesenta", 90: "noventa", 100: "cien", 120: "ciento veinte", 150: "ciento cincuenta", 180: "ciento ochenta", 270: "doscientos setenta",
        360: "trescientos sesenta", 365: "trescientos sesenta y cinco",
    }.items()
}
_AFTER = re.compile(rf"\b(?P<n>\d{{1,3}}|{'|'.join(sorted(_COUNT, key=len, reverse=True))})\s*(?:\([^)]*\) )?(?P<unit>d[ií]as?|mes(?:es)?|años?)(?P<kind> naturales| h[aá]biles)?(?P<then>[^.;]{{0,60}}?publicaci[oó]n)", re.I)
_STARTS = re.compile(r"entrar[aáeé]n? en vigor|entrar[aá]n? en vigencia|iniciar[aá]n? su vigencia|comenzar[aá]n? a regir|surtir[aá]n? (?:sus )?efectos(?! exclusiv)|estar[aá]n? en vigor", re.I)
_BUT = re.compile(r"excepci[oó]n|\bsalvo\b|\bexcepto\b", re.I)
_PARTS = re.compile(r"excepci[oó]n|\bsalvo\b|\bexcepto\b|sin perjuicio|a m[aá]s tardar|gradual|\by (?:el|la|los|las|lo) (?:art|dem|prev)", re.I)


def _flat(words: str) -> str:
    return " ".join(words.split())


def _bare(words: str) -> str:
    """Small letters without accents. It keeps the length of the text."""
    return "".join(unicodedata.normalize("NFD", c)[0] for c in words).lower()


def _day8(day: str) -> str:
    return day[6:] + day[3:5] + day[:2]


def _real(day: str) -> bool:
    try:
        return bool(date.fromisoformat(_law._iso_date(day)))
    except ValueError:
        return False


# ---------------- the list of laws ----------------


@dataclass(frozen=True)
class _Row:
    slug: str
    pdf: str
    title: str
    made: str  # the day it was published
    last: str  # the day of its last change, "" without one
    told: str  # what the list says beside the title: that it is repealed, or invalid


def _index() -> tuple[list[_Row], str]:
    """(the laws in force, the day of the last change of any of them)."""
    url = f"{SITE}index.htm"
    status, body, _, _ = cached_get(url, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL)
    page = body.decode("cp1252", "replace") if status == 200 else ""
    plain = lambda part: _flat(html.unescape(re.sub(r"<[^>]*>", " ", part)))  # noqa: E731
    rows: list[_Row] = []
    for tr in re.split(r"(?i)<tr\b", page)[1:]:
        cells = re.split(r"(?i)<td\b[^>]*>", tr.partition("</tr>")[0])[1:]
        ref, pdf = re.search(r'href="ref/(\w+)\.htm"', tr), re.search(r'href="(pdf/[\w.-]+\.pdf)"', tr)
        if not ref or not pdf or len(cells) < 3:
            continue
        name, _, rest = plain(cells[1]).partition(" DOF ")
        made, last = (["".join(reversed(d.split("/"))) for d in re.findall(r"\d\d/\d\d/\d{4}", part)] for part in (rest, plain(cells[2])))
        rows.append(_Row(ref[1].lower(), pdf[1], name, made[0] if made else "", last[0] if last else "", rest))
    fresh = _law.dates_in(m[1]) if (m := re.search(r"Última reforma publicada en el Diario Oficial de la Federación el (.{8,40})", plain(page))) else []
    if len(rows) < 1 or not fresh:
        die(f"the list of laws of the Chamber of Deputies could not be read (HTTP {status}): {url}. Try again later", EXIT_UPSTREAM, tool=TOOL)
    return rows, fresh[0]


# ---------------- the PDF ----------------


def _lines(body: bytes, url: str, cuts: Cuts) -> tuple[list[str], str]:
    """(the lines of the PDF without the head and foot of its pages, the day of the last change that it names). Every page must be there."""
    text = cuts.plain(_law.pdf_text(body))
    feet = re.findall(r"(?m)^[ \t]*(\d+) de (\d+)[ \t]*$", text)
    total = max((int(n) for _, n in feet), default=0)
    count = [int(n) for n, of in feet if int(of) == total]
    if not total or len(count) != total or count != list(range(count[0], count[0] + total)):  # a budget law begins with page 4
        die(f"the PDF of this law could not be read whole: {len(count)} of its {total or '?'} pages were found in order. Open {url}", EXIT_UPSTREAM, tool=TOOL)
    out: list[str] = []
    dated = [_day8(d) for d in re.findall(rf"Últimas? Reformas? DOF ({_DAY})", text)]
    for page in re.split(rf"(?m)^[ \t]*\d+ de {total}[ \t]*$", text):
        rows = [_flat(x) for x in page.replace("\f", "\n").split("\n")]
        # The title, the Chamber, the day of the last change and two offices. On a page with a table they can stand behind it.
        if (at := next((n for n, x in enumerate(rows) if x.startswith("CÁMARA DE DIPUTADOS DEL H. CONGRESO")), -1)) >= 0:
            top = at
            while top and rows[top - 1] and rows[top - 1] == rows[top - 1].upper() and at - top < 6:
                top -= 1
            rows = rows[:top] + [x for x in rows[at + 1 :] if not _HEAD.fullmatch(x)]
        out += rows
    return out, max(dated, default="")


def _is_note(line: str) -> bool:
    m = _NOTE.match(line)
    return bool(m and _DEED.search(line[:170]) and _ONE_DAY.search(line)) or line.startswith("Reforma DOF")


def _remark(lines: list[str], at: int) -> int:
    """The end of a "Nota:" of the Chamber that begins at a line, which names a day of the gazette; else 0. The tables of some laws have a "Nota:" of their own."""
    if not lines[at].startswith("Nota:"):
        return 0
    end = at + 1
    while end < min(len(lines), at + 20) and not re.search(r"[.”\"]$", lines[end - 1]):
        end += 1
    return end if re.search(rf"DOF ?{_DAY}", " ".join(lines[at:end])) else 0


def _with_notes(lines: list[str]) -> list[tuple[str, bool]]:
    """[(line, whether the Chamber wrote it)], a note that goes over several lines as one."""
    out: list[tuple[str, bool]] = []
    at = 0
    while at < len(lines):
        line = lines[at]
        if end := _remark(lines, at):
            out.append((_flat(" ".join(lines[at:end])), True))
            at = end
            continue
        at += 1
        if not line:
            continue
        follows = [x for x in lines[at : at + 4] if x]
        note = _is_note(line)
        # The day of a long note can stand on its second line only.
        if not note and len(line) > 90 and _NOTE.match(line) and _DEED.search(line) and follows and re.search(rf"DOF ?{_DAY}|^{_DAY}", follows[0]) and not _is_note(follows[0]):
            note = True
        if note:
            while at < len(lines):
                after = lines[at]
                if not after:
                    if line.count("(") > line.count(")") or line.endswith(","):
                        at += 1
                        continue
                    break
                open_ = line.count("(") > line.count(")") or line.endswith(",") or not _ONE_DAY.search(line)
                wide = len(lines[at - 1]) > 100 and after[:1].islower()
                if not (open_ or wide or _MORE.match(after)) or _ARTICLE.match(after) or _is_note(after) and not open_:
                    break
                line += f" {after}"
                at += 1
        out.append((line, note))
    return out


@dataclass
class _Article:
    pid: str
    label: str
    rows: list[tuple[str, bool]]
    above: list[str] = field(default_factory=list)  # notes on the chapters it stands in
    doubts: list[str] = field(default_factory=list)
    behind: list[str] = field(default_factory=list)  # headings that stand after it


def _pid(n: str, rest: str) -> str:
    """283-quater. Ñ is a letter of its own: article 353-Ñ stands beside 353-N."""
    return "-".join([n, *re.findall(r"[a-zñ]+|\d+", "".join(c if c == "ñ" else _bare(c) for c in rest.lower()))])


def _ended(line: str) -> bool:
    return bool(re.search(r"[.:;,)…”\"]\W*$|\b[yo]$", line))


def _articles(rows: list[tuple[str, bool]]) -> list[_Article]:
    out: list[_Article] = []
    active: dict[int, list[str]] = {}
    zone: list[tuple[str, bool]] | None = None  # the lines from a chapter heading to the next article
    level, last = 9, 0
    before, was_note = "", True

    def close() -> None:
        nonlocal zone
        if zone is None:
            return
        # Notes on articles, or many lines: these were the words of the article and no heading.
        if out and (len(zone) > 40 or any(note and re.match(r"(?:Art|Fracc|P[aá]rr|Inciso|Numeral)", line) for line, note in zone)):
            out[-1].rows += zone
            out[-1].doubts.append(f"a line in the text of article {out[-1].label} looks like the heading of a chapter: {zone[0][0][:80]!r}")
        zone = None

    for line, note in rows:
        m = None if note else _ARTICLE.fullmatch(line)
        inside = not was_note and not _ended(before)  # the line before goes on
        if m and (not m["end"] and m["words"] or inside and int(m["n"]) not in (last, last + 1) or line[0].islower()):
            m = None
        if m:
            close()
            last = int(m["n"])
            label = _flat(line[: m.end("rest")].split(None, 1)[1])
            out.append(_Article(_pid(m["n"], m["rest"]), label, [(m["words"], False)] if m["words"] else [], [n for key in sorted(active) for n in active[key]]))
        elif not note and not inside and (d := _DIVISION.fullmatch(line)):
            if zone is None:
                zone = []
            level = _LEVELS[_bare(d["kind"])]
            active = {k: v for k, v in active.items() if k < level}
            zone.append((line, note))
        elif zone is not None:
            zone.append((line, note))
            if note and re.match(r"(?:Cap|Secc|T[ií]t|Libro|Fe de erratas|Reforma)", line):
                active.setdefault(level, []).append(line)
        elif out:
            if _LIKE_ARTICLE.match(line) and not note and not inside:
                out[-1].doubts.append(f"a line in the text of article {out[-1].label} looks like the start of another article: {line[:80]!r}")
            out[-1].rows.append((line, note))
        before, was_note = line, note
    close()
    for a in out:
        _headings_off(a)
    return out


def _headings_off(a: _Article) -> None:
    """A heading of the next article stands behind this one: a short line without a full stop, after a finished sentence or a note."""
    while len(a.rows) > 1:
        line, note = a.rows[-1]
        if note and re.match(r"Ep[ií]grafe", line):
            a.behind.insert(0, a.rows.pop()[0])
            continue
        before, noted = a.rows[-2]
        if note or len(line) > 120 or not re.match(r"[A-ZÁÉÍÓÚÑ]", line) or re.search(r"[\d.:;,)…”\"]$", line) or not (noted or re.search(r"[.…”\"]$", before)):
            return
        a.behind.insert(0, a.rows.pop()[0])


def _joined(rows: list[tuple[str, bool]]) -> tuple[list[str], list[str]]:
    """(the paragraphs of an article, the notes of the Chamber)."""
    words: list[str] = []
    fresh = True
    for line, note in rows:
        if note:
            fresh = True
            continue
        if words and not fresh and (re.fullmatch(_MARKER.pattern, words[-1]) or not (_ended(words[-1]) and (_MARKER.match(line) or re.search(r"[.:;)…”\"]$", words[-1]) and re.match(r"[A-ZÁÉÍÓÚÑ“\"(¿]", line)))):
            words[-1] += f" {line}"
        else:
            words.append(line)
        fresh = False
    return words, [line for line, note in rows if note]


# ---------------- when a change started ----------------


def _working_day(day: str) -> str:
    """The next day that is no weekend and no public holiday of the federal labour law (article 74)."""
    at = date.fromisoformat(_law._iso_date(day)) + timedelta(days=1)
    while at.weekday() > 4 or (at.month, at.day) in ((1, 1), (5, 1), (9, 16), (12, 25)) or at.weekday() == 0 and (at.month, (at.day - 1) // 7) in ((2, 0), (3, 2), (11, 2)):
        at += timedelta(days=1)
    return at.strftime("%Y%m%d")


def _shifted(day: str, n: int, unit: str) -> str:
    start = date.fromisoformat(_law._iso_date(day))
    if unit.startswith("d"):
        return (start + timedelta(days=n + 1)).strftime("%Y%m%d")
    months = start.month - 1 + n * (12 if unit.startswith("a") else 1)
    first = date(start.year + months // 12, months % 12 + 1, 1)
    return (first + timedelta(days=start.day)).strftime("%Y%m%d")  # the day after: one too late rather than one too early


def _one_start(sentence: str, published: str) -> str:
    """The day that a sentence gives for a start, "" when it cannot be told. With more than one it is the latest: "el 1 de enero de 2023,
    o al día siguiente de su publicación, si esta fuera en el año 2023"."""
    after = sentence[m.start() :] if (m := _STARTS.search(sentence)) else sentence
    told = _bare(after)
    days = [] if "publicad" in told else _law.dates_in(after)
    if "publicacion" in told:
        if re.search(r"\bdia habil siguiente", told):
            days.append(_working_day(published))
        elif re.search(r"\bdia siguiente|\bsiguiente dia", told):
            if "habil" in told:
                return ""
            days.append(_shifted(published, 0, "d"))
        if re.search(r"\b1 de enero del (?:ano )?(?:siguiente|posterior)", told):
            days.append(f"{int(published[:4]) + 1}0101")
        if m := _AFTER.search(told):
            if "habil" in (m["kind"] or "") + m["then"]:
                return ""
            days.append(_shifted(published, int(m["n"]) if m["n"].isdigit() else _COUNT[m["n"].lower()], m["unit"]))
        if not days and re.search(r"dia de su publicacion|a partir de su publicacion|en la fecha de su publicacion|al momento de su publicacion", told):
            days.append(published)
    return max(days, default="")


@dataclass(frozen=True)
class _Start:
    """A sentence that says when a decree, or a part of it, starts."""

    words: str
    day: str  # "" when it gives none that can be told
    about: frozenset[str]  # the numbers of the articles it is about, when it names them
    elsewhere: bool  # it is about another law that the same decree changed
    but: frozenset[str] = frozenset()  # the numbers of the articles it leaves out, whose start may stand in no other sentence


def _numbers(words: str) -> frozenset[str]:
    """The articles that some words name, with those inside a range. None when they name a chapter too: which articles stand in it is not told."""
    if not re.search(r"\bart[ií]culos? \d", words, re.I) or re.search(r"\b(?:cap[ií]tulo|t[ií]tulo|secci[oó]n|libro)", words, re.I):
        return frozenset()
    out = set(re.findall(r"(?<![\d/-])\d{1,4}(?![\d/])", words))
    for a, b in re.findall(r"(?<![\d/-])(\d{1,4})\S*(?: [A-Z]\w*)? (?:al?|hasta el) (\d{1,4})", words):
        out |= {str(n) for n in range(int(a), int(b) + 1)}
    return frozenset(out)


def _starts(rules: list[str], published: str, title: str) -> list[_Start]:
    text = re.sub(r"\b1(?:[oº°]\.|\.[oº°])", "1", _flat(" ".join(x for x in rules if not is_note(x))))
    text = re.sub(r"\b[Pp]rimero de (?=[a-z]+ de)", "1 de ", re.sub(r"\bdel año (?=\d{4})", "de ", text))
    text = re.sub(r"\b(D|F|No|Art|Lic|Sen|Dip|núm)\.", r"\1", text)
    out = []
    for s in re.split(r"(?<=[.;])\s+", text):
        if found := list(_STARTS.finditer(s)):
            subject = s[: found[0].start()]
            # A sentence with more than one start counts only when it names its days.
            day = "" if len(found) > 1 and not _law.dates_in(s) else _one_start(s, published)
            law = re.search(r"\b(?:reformas?|adiciones|modificaciones|disposiciones)\b[^.;]{0,60}? (?:al?|a la|del?|de la) ((?:Ley|C[oó]digo)(?: [A-ZÁÉÍÓÚ]\w+| (?:de|del|la|las|los|el|y|para|sobre|en|al)\b)+)", subject)
            other = bool(law) and _bare(law[1]).split(" de los estados")[0].strip() not in _bare(title)
            out.append(_Start(s, day, _numbers(subject), other, _numbers(s[left.end() :]) if (left := _BUT.search(s)) else frozenset()))
    return out


def _start_of(starts: list[_Start], number: str = "") -> tuple[str, bool, list[str]]:
    """(the day on which a decree had started with all its parts that can touch an article, "" when that cannot be told; whether it
    started in parts; the sentences that name other articles or another law, for the reader to judge)."""
    left = [s for s in starts if number and (s.elsewhere or s.about and number not in s.about)]
    counted = [s for s in starts if s not in left]
    if not counted or not all(s.day for s in counted) or any(number in s.but and len(_law.dates_in(s.words)) < 2 for s in counted):
        return "", False, []
    return max(s.day for s in counted), len({s.day for s in counted}) > 1 or any(_PARTS.search(s.words) for s in counted), [s.words for s in left]


def _paragraphs(lines: list[str]) -> list[str]:
    """The transitional articles, with the notes of the Chamber on lines of their own."""
    out: list[str] = []
    held: list[tuple[str, bool]] = []
    for line, told in [*_with_notes(lines), ("", True)]:
        if not told:
            held.append((line, False))
            continue
        out += _joined(held)[0] + ([note_of("diputados.gob.mx") + line] if line else [])
        held = []
    return out


def _unsigned(lines: list[str]) -> list[str]:
    end = next((n for n, x in enumerate(lines) if _SIGNED.match(x)), len(lines))
    return lines[:end]


def _decrees(lines: list[str]) -> dict[str, list[list[str]]]:
    """Day of publication -> the transitional articles of each decree published that day."""
    at = [n for n, x in enumerate(lines) if (m := _PUBLISHED.fullmatch(x)) and _law.dates_in(re.sub(r"\b1[oº°]\.?", "1", m[1]))]
    out: dict[str, list[list[str]]] = {}
    for n, end in zip(at, [*at[1:], len(lines)]):
        day = _law.dates_in(re.sub(r"\b1[oº°]\.?", "1", _PUBLISHED.fullmatch(lines[n])[1]))[0]
        block = lines[n + 1 : end]
        if end < len(lines):  # the title of the next decree
            title = next((k for k in reversed(range(max(0, len(block) - 60), len(block))) if _NEXT_DECREE.match(block[k]) and (not k or not block[k - 1])), None)
            block = block[:title] if title is not None else block
        first = next((k for k, x in enumerate(block) if _TRANSITIONAL.fullmatch(x)), None)
        # The amounts of the tax code are published each December, without a transitional article.
        amounts = first is None and _AMOUNTS.search(" ".join(block[:12])) is not None
        out.setdefault(day, []).append(_paragraphs(_unsigned(block[first + 1 :])) if first is not None else _paragraphs(_unsigned([x for x in block if x != "Atentamente."])) if amounts else [])
    return out


# ---------------- a law ----------------


@dataclass(frozen=True)
class _File:
    articles: list[_Article]
    own: list[str]  # the transitional articles of the law itself
    decrees: dict[str, list[list[str]]]
    title: str
    starts: dict[str, list[list[_Start]]]


def _of_amounts(rules: list[str], day: str) -> list[_Start]:
    """Yearly amounts apply from 1 January of their year (article 17-A of the tax code)."""
    year = _AMOUNTS.search(" ".join(rules[:4]))
    return [_Start("", f"{year[1]}0101", frozenset(), False)] if year else []


def _file(lines: list[str], url: str, title: str) -> _File:
    first = next((n for n, x in enumerate(lines) if _TRANSITIONAL.fullmatch(x) or _DECREES.match(x)), len(lines))
    decrees = next((n for n, x in enumerate(lines) if _DECREES.match(x)), len(lines))
    articles = _articles(_with_notes(lines[:first]))
    if not articles:
        die(f"the PDF of this law has no articles that can be read here: open {url}", EXIT_UPSTREAM, tool=TOOL)
    held = _decrees(lines[decrees:])
    starts = {day: [_of_amounts(rules, day) or _starts(rules, day, title) for rules in several] for day, several in held.items()}
    return _File(articles, _paragraphs(_unsigned(lines[first + 1 : decrees])), held, title, starts)


def _change(day: str, file: _File, link: str, number: str) -> tuple[Change, list[str]]:
    """(a change by the day of its publication, what the reader has to know about its start)."""
    name, made = f"DOF {day}", _day8(day)
    found = [_start_of(starts, number) for starts in file.starts.get(made, [])]
    known = bool(found) and all(s for s, _, _ in found)
    change = Change(name, made, max(s for s, _, _ in found) if known else "", link, firm=True)
    if not known:
        return change, []
    told = [f"a part of what was published in {name} starts on a day of its own, and by its words it is not about article {number}: {words[:400]!r}. Read it" for _, _, left in found for words in left]
    # Shorter working hours came into the text at once, and the decree lets them begin year by year.
    if later := [x for rules in file.decrees[made] for x in rules if not is_note(x) and (any(d > _law._today8() for d in _law.dates_in(x)) or re.search(r"\bgradual", x, re.I) and number in _numbers(x))]:
        told.append(f"the transitional articles of {name} name days still to come or a gradual start, so today's words may not apply in full yet: {later[0][:300]!r}. Read them all")
    if any(p for _, p, _ in found) or len({s for s, _, _ in found}) > 1:
        told.append(f"what was published in {name} started in parts, or more than one decree was published that day. The latest of the days is taken here, {_law._iso_date(change.starts)}: read the transitional articles")
    return change, told


def _days(a: _Article) -> list[str]:
    """The days of publication of all that changed an article, with the chapters it stands in."""
    found = [d for line, note in a.rows if note or "DOF" in line for d in _ONE_DAY.findall(line)]
    for line in a.above:
        # "Capítulo adicionado DOF 01-12-2012. Denominación reformada DOF 01-05-2019": the second says nothing about the articles.
        found += [d for part in re.split(r"\.\s+(?=[A-Z])", line) if _CHANGED.search(part) and not _NOT_WORDS.search(part) for d in _ONE_DAY.findall(part)]
    return sorted({d for d in found if _real(_day8(d))}, key=_day8)


def _provision(a: _Article, file: _File, begins: str, itself: list[Change], row: _Row, link: str) -> Provision:
    words, notes = _joined(a.rows)
    gone = len(words) == 1 and bool(_GONE.fullmatch(words[0]))
    told = list(a.doubts)
    done = list(itself)
    for day in _days(a):
        if _day8(day) == row.made:
            continue
        change, open_ = _change(day, file, link, a.pid.partition("-")[0])
        done.append(change)
        if change.starts > str(int(_law._today8()) - 100000):
            told += open_
    if sum(bool(re.fullmatch(r"[\d$., %-]+", line)) for line, note in a.rows if not note) > 7:
        told.append(f"article {a.label} has a table, and its rows are not laid out here: compare its numbers with the PDF")
    if invalid := [n for n in notes if _INVALID.search(n)]:
        told.append(f"the Supreme Court declared words of article {a.label} invalid, and the text still prints them: {' / '.join(invalid)[:500]!r}. Read the judgment")
    notes += [f"on the part it stands in: {n}" for n in a.above] + [f"a heading that stands behind the article: {n}" for n in a.behind]
    return Provision(a.pid, f"Artículo {a.label}", "", () if gone else tuple(words), tuple(notes), tuple(done), (), begins, gone=gone, open=tuple(told), struck="the Supreme Court declared a part of these words invalid" if invalid else "")


def _wanted(articles: list[_Article], article: str) -> list[_Article]:
    said = re.sub(r"(?i)^\s*(?:art[ií]culo|art\.?)\s*", "", article).strip(" .-")
    said = re.sub(r"(?<=\d)([a-zñ]{1,2})$", lambda m: m[0] if m[0] == "o" else m[0].upper(), re.sub(r"(?<=[ -])[a-zñ]{1,2}$", lambda m: m[0].upper(), said))
    m = re.fullmatch(_NUMBER, said)
    if not m:
        die(f"{article!r} is not an article: write 76, \"283 Quáter\" or 899-F. A paragraph or fraction stands in the text of its article, and the transitional articles stand in a comparison, under the rules", EXIT_USAGE, tool=TOOL)
    pid = _pid(m["n"], m["rest"])
    return [a for a in articles if a.pid == pid]


def _rules(p: Provision, file: _File, row: _Row) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    """The transitional articles of the last changes, and of each decree whose own ones name the article, the newest first; those of the law itself last."""
    number = re.escape(p.pid.split("-")[0])
    tail = "".join(rf"[ .-]*{re.escape(x)}" for x in p.pid.split("-")[1:])
    names = re.compile(rf"\bart[ií]culos?\b[^.;]{{0,120}}?(?<!\d){number}(?:o\.?|º)?{tail}(?![\d-])", re.I)
    last = [c.made for c in sorted(p.changes, key=lambda c: c.made, reverse=True)][:3]
    days = [d for d in sorted(file.decrees, reverse=True) if d in last or any(names.search(_bare(x)) for rules in file.decrees[d] for x in rules)]
    out = []
    for d in days[:MAX_RULES]:
        for n, rules in enumerate(filter(None, file.decrees[d])):
            shown = f"{d[6:]}-{d[4:6]}-{d[:4]}"
            key = f"DOF-{shown}"
            out.append((key, heading(f"{key}{f'-{n + 1}' if n else ''} — Transitorios, DOF {shown}", []), tuple(rules)))
    if file.own:
        shown = f"DOF-{row.made[6:]}-{row.made[4:6]}-{row.made[:4]}" if row.made else row.slug
        out.append((shown, heading(f"{shown} — Transitorios de la ley", []), tuple(file.own)))
    return tuple(out)


def read(asked: str, article: str | None) -> Law:
    named = recognise(asked)
    if not named or named.source != "mx":
        die(f"{asked!r} is not a federal law of Mexico: write mx/lft or its address on www.diputados.gob.mx/LeyesBiblio/ref/. Find it with `fazan search --in mx WORDS`", EXIT_USAGE, tool=TOOL)
    slug = named.id.partition("/")[2]
    rows, fresh = _index()
    row = next((r for r in rows if r.slug == slug), None)
    if not row:
        die(f"the Chamber of Deputies has no law {slug!r} among those in force: find it with `fazan search --in mx WORDS`. Repealed laws are on {SITE}abroga.htm, which is not read here", EXIT_NOT_FOUND, tool=TOOL)
    url, link = SITE + row.pdf, f"{SITE}ref/{slug}.htm"
    status, body, headers, _ = cached_get(url, timeout=120.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL)
    if status != 200 or not body.startswith(b"%PDF"):
        die(f"the Chamber of Deputies gave no PDF for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    cuts = Cuts()
    lines, dated = _lines(body, url, cuts)
    file = _file(lines, url, row.title)
    limits = [
        f"this is the Chamber's compilation, which has no earlier wordings, and only the Diario Oficial de la Federación counts. Its list goes up to the changes published on {_law._iso_date(fresh)}: "
        "say in the answer that a later one was not looked for",
    ]
    # The head of the first page tells the changes and the judgments that this print knows.
    head = lines[: next((n for n, x in enumerate(lines[:80]) if re.match(r"\W*Al margen", x) or _ARTICLE.fullmatch(x)), 40)]
    known = [_day8(d) for x in head for d in _ONE_DAY.findall(x)] + _law.dates_in(re.sub(r"\b1[oº°]\.?", "1", " ".join(head)))
    court = " ".join(x for n, x in enumerate(head) if _INVALID.search(x) or n and _INVALID.search(head[n - 1]) and not _PUBLISHED.search(x))
    late = [Change(f"the change of {_law._iso_date(row.last)}, which the list names and the PDF does not hold", row.last, row.last, link)] if row.last and row.last > max(dated, row.made) and row.last not in known else []
    start, parts, _ = _start_of(_starts(file.own, row.made, row.title)) if row.made else ("", False, [])
    begins, itself = (start, []) if start and not parts else ("", [Change("the law itself", row.made or "19170205", start, link, firm=True)])
    over = re.search(r"(?i)\babrogad\w* el (\d\d)/(\d\d)/(\d{4})", row.told)
    doubt = "" if over or not re.search(r"(?i)abroga|invalidez|recupera", row.told) else f"the list of laws says of this one: {row.told[:200]!r}"
    if article:
        chosen = _wanted(file.articles, article)
        if not chosen:
            absent(named.id, f"article {article}", link)
    else:
        chosen = file.articles
    provisions = [_provision(a, file, begins, itself, row, link) for a in chosen]
    provisions = [
        replace(p, lines=tuple(map(cuts.shown, p.lines)), coming=tuple(late), repealed="".join(reversed(over.groups())) if over else "", struck=p.struck or ("the list of laws says that it is repealed or invalid" if doubt else ""), open=(*p.open, *([doubt] if doubt else []), *([f"the head of the law tells of a judgment of the Supreme Court: {court[:400]!r}. See whether it is about {p.label}"] if court else [])))
        for p in provisions
    ]
    return Law(named.id, row.title, link, url, headers[RETRIEVED_AT], body, _law._today8(), "", tuple(provisions), one=bool(article), limits=tuple(limits), rules=tuple((key, head, tuple(map(cuts.shown, rules))) for key, head, rules in _rules(provisions[0], file, row)) if article else ())


def find_laws(query: str) -> list[dict[str, str]]:
    """Laws in force by the words of their title, with or without accents. The shortest title first: "Ley Federal del Trabajo" before laws that only name it."""
    words = _bare(query).split()
    rows = [r for r in _index()[0] if all(w in _bare(r.title) for w in words)]
    return [{"id": f"mx/{r.slug}", "title": r.title, "citation_url": f"{SITE}ref/{r.slug}.htm"} for r in sorted(rows, key=lambda r: (_bare(query) not in _bare(r.title), len(r.title)))]


def add_parser(top: argparse._SubParsersAction) -> None:
    add_commands(top, "mx", "Federal laws of Mexico from the Chamber of Deputies: today's text, with the day of each change of an article", read, find_laws)
