"""Decisions of constitutional courts, each from the site of the court itself: `fazan law const-courts search|text COUNTRY ...`.

A number in an address proves nothing: these sites answer HTTP 200 for a decision they do not have, and set the number asked for on the
empty page. So the number, the court and the day are read in the decision, and a page that does not show all three is not saved. What the
editors of a site add (summaries, index words, press releases) is left out or marked as a note, and a separate opinion gets a heading.

A search reads one page of results. The sites do not say when they could not read a word, and then have "nothing": so words of a form that
was seen to do this are refused, and only the sentence with which a site says that it has nothing counts as nothing.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import html
import io
import json
import re
import textwrap
from typing import Any, Callable, Iterable
import unicodedata
from urllib.parse import urlencode
import zipfile

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename
from fazan.passages import note

TOOL = "law"
MOST = 80  # decisions shown by one search: Fazan reads single ones, never the whole list
IMAGE = "[IMAGE: see the page]"
SEPARATE = "## Separate opinion, not the decision of the court (heading added by Fazan)"
BELOW = "## Court below, parties or a draft, not the deciding court (heading added by Fazan)"
OWN = "## The court's own words (heading added by Fazan)"
UNMARKED = "## Speaker not marked: the court, a party or a court below (heading added by Fazan)"
_RAISED = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_BLOCKS = {"p", "div", "li", "ul", "ol", "tr", "table", "blockquote", "section", "article", "pre", "dl", "dt", "dd", "h1", "h2", "h3", "h4", "h5", "h6", "hr"}


@dataclass(frozen=True)
class Page:
    body: bytes
    retrieved_at: str
    url: str
    doc: Any = None


@dataclass(frozen=True)
class Decision:
    """A decision whose number and day were read in its own text."""

    id: str
    day: str  # YYYY-MM-DD
    kind: str  # as the court calls it
    lines: list[str]
    page: Page
    citation_url: str
    ext: str = ".html"
    fields: dict[str, Any] = field(default_factory=dict)
    file: str = ""  # the name of the file, where the number has letters that a file name cannot keep


@dataclass(frozen=True)
class Court:
    name: str
    language: str
    authentic: str  # what the site says about its own text
    credit: str
    terms: str
    example: str
    parse: Callable[[str], Any]  # the number asked for, or None when it is not one of this court
    read: Callable[[Any], Decision]
    search: Callable[[Query], Found] | None  # None: only a person can search there, and `by_hand` says how
    about: str  # how its search takes the words
    # What its search cannot do. `cmd_search` refuses by these and `register` writes the help from them.
    by_hand: str = ""
    undated: str = ""  # why it cannot be asked by days
    most: int = MOST  # so many decisions it shows at most
    most_of: str = ""  # when `most` counts something broader than decisions (e.g. mixed site pages)


@dataclass(frozen=True)
class Query:
    words: str  # with straight quotation marks around a phrase
    first: str  # YYYYMMDD, or "" when no day was named
    last: str
    limit: int


@dataclass(frozen=True)
class Found:
    """One page of results. Nothing found is an empty list and a total of 0, and only when the site said so."""

    rows: list[dict[str, str]]  # id, decision_date or year, citation_url and what else the list tells
    total: int
    order: str
    note: str = ""


# ---------------- shared ----------------


def _get(url: str, court: str, hint: str = "") -> Page:
    status, body, headers, final = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    if status in (404, 410):
        die(f"the site of the {court} has no page for this number: {url}. This does not show that there is no such decision{hint}", EXIT_NOT_FOUND, tool=TOOL)
    doc = _law._html_doc(body, headers) if status == 200 and body.strip() else None
    if doc is None:
        die(f"the site of the {court} answered HTTP {status} without a page, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)
    return Page(body, headers[RETRIEVED_AT], final, doc)


def _absent(court: str, asked: str, url: str, why: str) -> None:
    die(f"the page of the {court} does not show the decision {asked} ({why}), so nothing was saved: {url}", EXIT_NOT_FOUND, tool=TOOL)


def _several(court: str, asked: str, found: Iterable[tuple[str, str]]) -> None:
    die(f"the {court} has more than one decision with the number {asked}: " + "; ".join(f"{what} (ask with \"{ask}\")" for ask, what in found), EXIT_USAGE, tool=TOOL)


_US_DAY = re.compile(rf"\b({'|'.join(list(_law.MONTHS)[:12])}) (\d{{1,2}}), ?(\d{{4}})\b", re.I)


def _us_days(text: str) -> list[str]:
    """The days written as May 8, 2009, in their order, as YYYY-MM-DD."""
    return [f"{m[3]}-{_law.MONTHS[m[1].lower()]:02d}-{int(m[2]):02d}" for m in _US_DAY.finditer(text)]


def _joined(text: str) -> str:
    return re.sub(r"[\s\u00a0]+", "", text).upper()


def lines_of(root: Any) -> list[str]:
    """The text of a part of a page, one line for each paragraph, row or <br>. Nothing is left out."""
    def words(text: str | None) -> str:
        return re.sub(r"\s+", " ", text or "")

    def inside(el: Any) -> str:
        return words(el.text) + "".join(read(c) + words(c.tail) for c in el)

    def read(el: Any) -> str:
        if not isinstance(el.tag, str):
            return ""
        if el.tag == "br":
            return "\n"
        if el.tag == "img":
            return f" {IMAGE} "
        inner = inside(el)
        if el.tag == "sup" and re.fullmatch(r"\s*\d+\s*", inner):
            return inner.strip().translate(_RAISED)  # "10⁶" must not become 106
        if el.tag in ("td", "th") and len(el.getparent()) > 1:  # a row of one cell only sets the page
            return f" {' '.join(inner.split())} |"
        if el.tag == "li":
            around = el.getparent()
            mark = f"{[e for e in around if e.tag == 'li'].index(el) + 1}." if around is not None and around.tag == "ol" else "-"
            return f"\n{mark} {inner.strip()}\n"
        return f"\n{inner}\n" if el.tag in _BLOCKS else inner

    lines = (" ".join(line.split()).strip(" |") for line in _law.join_soft_hyphens(inside(root)).split("\n"))
    return [line for line in lines if line]


def day_in(text: str) -> list[str]:
    """The days written in a text, in words or as 26. 11. 2008, as YYYY-MM-DD."""
    numeric = {f"{y}{int(m):02d}{int(d):02d}" for d, m, y in re.findall(r"\b(\d{1,2})\. ?(\d{1,2})\. ?(\d{4})\b", text)}
    return [_law._iso_date(d) for d in sorted({*_law.dates_in(text), *numeric})]


def _day_first(day: str, sign: str) -> str:
    return sign.join((day[6:], day[4:6], day[:4])) if day else ""


def _results(url: str, court: str, form: dict[str, str] | None = None, headers: dict[str, str] | None = None) -> Page:
    """A page of a search. form: what the search form of the site sends."""
    posted = {"body": urlencode(form).encode(), "headers": {"Content-Type": "application/x-www-form-urlencoded", **(headers or {})}} if form is not None else {}
    status, body, answer, final = cached_get(url, timeout=90.0, min_interval_s=1.5, tool=TOOL, **posted)
    doc = _law._html_doc(body, answer) if status == 200 and body.strip() else None
    if doc is None:
        die(f"the search of the {court} answered HTTP {status} without a page, which says nothing about its decisions; try again later: {url}", EXIT_UPSTREAM, tool=TOOL)
    return Page(body, answer[RETRIEVED_AT], final, doc)


def _unread(court: str, url: str, why: str) -> None:
    die(f"the search of the {court} answered in a form this command does not know ({why}), which says nothing about its decisions: {url}", EXIT_UPSTREAM, tool=TOOL)


# ---------------- Portugal ----------------

PT = "https://www.tribunalconstitucional.pt/tc/acordaos/"
PT_ADDRESS = r"//(?:www\.)?tribunalconstitucional\.pt/tc/acordaos/((?:19|20)\d{6})\.html"
PT_NUMBER = r"AC[ÓO]RD[ÃA]O(?: DO (?:TC|TRIBUNAL CONSTITUCIONAL))?(?: N\.?[ºO°]?\.?)? ?\d{1,4}/(?:\d{4}|\d\d)(?: DO (?:TC|TRIBUNAL CONSTITUCIONAL))?"
_PT_HEAD = re.compile(r"\bAC[ÓO]RD[ÃA]O\s*N[\W ºo]*(\d{1,4})\s*/\s*(\d{4}|\d\d)\b", re.I)
_PT_SIGNED = re.compile(r"^\W*(?:Lisboa|Tribunal Constitucional|Palácio Ratton|Porto|Coimbra|Évora)\b\D{0,60}(?=\d)", re.I)
_PT_OPINION = re.compile(r"^\W*(?:declaraç(?:ão|ões)(?: conjunta)?(?: de (?:voto|vencido))?|voto(?: de vencid[oa]| vencid[oa])?)\b.{0,60}$", re.I)


def _pt_parse(asked: str) -> tuple[int, int] | None:
    if address := re.search(PT_ADDRESS, asked, re.I) or re.fullmatch(r"((?:19|20)\d{6})", asked):
        return int(address[1][4:]), int(address[1][:4])
    if not (m := re.fullmatch(rf"(?:{PT_NUMBER}|\d{{1,4}}/(?:\d{{4}}|\d\d))", asked, re.I)):
        return None
    number, year = re.search(r"(\d+)/(\d+)", m[0]).groups()  # type: ignore[union-attr]
    return int(number), _year(year)


def _year(year: str) -> int:
    return int(year) if len(year) == 4 else int(year) + (1900 if int(year) > 50 else 2000)


def _pt_read(ref: tuple[int, int]) -> Decision:
    number, year = ref
    asked, court = f"{number}/{year}", "Constitutional Court of Portugal"
    url = f"{PT}{year}{number:04d}.html"
    page = _get(url, court)
    places = page.doc.xpath('//div[contains(concat(" ", @class, " "), " textoacordao ")]')
    lines = lines_of(places[0]) if places else []
    head = _PT_HEAD.search("\n".join(lines[:12]))
    if not head or "tribunal constitucional" not in " ".join(lines).lower():
        _absent(court, asked, url, "it has no text with a number, as for a number that was not given or not published")
    if (int(head[1]), _year(head[2])) != ref:  # type: ignore[index]
        _absent(court, asked, url, f"its text is headed {head[0]}")  # type: ignore[index]
    # The words of an earlier decision, quoted with its place and day, can come first; opinions, some with a day of their own, come last.
    opinions = [n for n, line in enumerate(lines) if _PT_OPINION.match(line)]
    signed = [n for n, line in enumerate(lines) if _PT_SIGNED.match(line) and day_in(line[:120])]
    first = [n for n in signed if not any(o < n for o in opinions)] or signed[:1]
    day = day_in(lines[first[-1]][:120])[0] if first else ""
    if day[:4] != str(year):
        _absent(court, asked, url, "the day of decision could not be read in its text")
    after = first[-1] + 1
    # The first long paragraph after the names, when these speak of a dissent and it has no title of its own.
    untitled = next((n for n in range(after, len(lines)) if len(lines[n]) > 250), len(lines))
    dissent = re.search(r"\bvencid[oa]\b|\bdeclaração\b", " ".join(lines[first[-1] : untitled]), re.I)
    start = min([o for o in opinions if o >= after] + ([untitled] if dissent else []), default=len(lines))
    out = lines[:start]
    for n in range(start, len(lines)):
        out += [SEPARATE, lines[n]] if n == start or n in opinions else [lines[n]]
    if dissent and start == len(lines):
        info("WARNING: the signatures speak of a dissent or a separate opinion, and none was found in the text: look at the page", tool=TOOL)
    return Decision(f"Acórdão {asked}", day, "Acórdão", out, page, url, fields={"separate_opinions": out.count(SEPARATE)})


PT_SEARCH = "https://acordaosv22.tribunalconstitucional.pt/PesquisaAcordao/ActualizaGridAcordaos"
PT_MOST = 1000  # the site counts no further, and then leaves decisions out, newer ones too
PT_SHOWN = 10  # rows on its page of results


def _pt_search(q: Query) -> Found:
    court = "Constitutional Court of Portugal"
    form = {"TextoAPesquisar": q.words, "DataAcordaoInicio": _day_first(q.first, "-"), "DataAcordaoFim": _day_first(q.last, "-")}
    page = _results(PT_SEARCH, court, form, {"X-Requested-With": "XMLHttpRequest"})  # the page of the site sends it so
    told = " ".join(page.doc.text_content().split())
    if "Não resultou da pesquisa qualquer registo" in told:
        return Found([], 0, "")
    count = re.search(r"Resultado da pesquisa: (\d+) registos?\.", told)
    rows = []
    for tr in page.doc.xpath('//table[@id="gridAcordaos"]/tbody/tr'):
        cells = [" ".join(td.text_content().split()) for td in tr.xpath("./td")]
        link = next(iter(tr.xpath("./td[1]//a/@href")), "")
        ref = _pt_parse(cells[0]) if cells else None
        if ref is None or len(cells) != 8 or cells[1] != str(ref[1]) or _pt_parse(link) != ref:
            _unread(court, PT_SEARCH, "a row without its number")
        number, year = ref  # type: ignore[misc]
        rows.append({"id": f"Acórdão {number}/{year}", "year": str(year), "title": f"{cells[6]}, {cells[5]}", "file_numbers": cells[2], "citation_url": f"{PT}{year}{number:04d}.html", "ask": f"{number}/{year}"})
    if not count or len(rows) != min(int(count[1]), PT_SHOWN) or not 0 < int(count[1]) <= PT_MOST:  # a form field that it no longer knows brings every decision it has
        _unread(court, PT_SEARCH, f"{count[1] if count else 'no'} results, {len(rows)} rows")
    if any(q.first and r["year"] < q.first[:4] or q.last and r["year"] > q.last[:4] for r in rows):
        _unread(court, PT_SEARCH, "decisions of other years than those asked for")
    total = int(count[1])  # type: ignore[index]
    note = f"the site stops at {PT_MOST} and then leaves decisions out, newer ones too: use a phrase in quotes, more words, or --from and --to" if total == PT_MOST else ""
    return Found(rows[: q.limit], total, "in the order of the site", note)


# ---------------- France ----------------

FR = "https://www.conseil-constitutionnel.fr/decision/"
FR_ADDRESS = r"//(?:www\.)?conseil-constitutionnel\.fr/(?:decision/\d{4}/|node/)?(\d{4,}(?:_\d+)*[A-Z]{1,5}\d{0,2})(?:\.htm)?(?![\w.])"
FR_NUMBER = r"\d{2}(?:\d\d)?-\d{1,5}(?:/\d{1,5})* (?:DC|QPC|LP|LOM|FNR|L|AN|SEN|PDR|ELEC|REF|ORGA|RIP|I|D|AR16)"
FR_ECLI = r"ECLI:FR:CC:\d{4}:\d{2,4}\.\d+\.[A-Z]{1,4}\d{0,2}"
FR_NOTE = note("Conseil constitutionnel")
FR_SHOWN = 20  # pages in its list of results, comments and other pages among them
_FR_HEAD = re.compile(rf"Décision n° ({FR_NUMBER}) du (.+)")
_FR_EDITORS = re.compile(r"(?:JORF n°|Journal officiel du |Recueil, p\.|ECLI ?:)")


def _fr_parse(asked: str) -> str | None:
    """The number as the site writes it: "2020-858/859 QPC", "71-44 DC"."""
    if address := re.search(FR_ADDRESS, asked, re.I) or re.fullmatch(r"(\d{4,}(?:_\d+)*[A-Z]{1,5}\d{0,2})", asked, re.I):
        # "7144DC" is 71-44 DC, "2023849DC" 2023-849 DC: the year has four digits since 2000
        m = re.fullmatch(r"((?:20\d\d)|\d\d)(\d+(?:_\d+)*)([A-Z]+\d*)", address[1], re.I)
        return f"{m[1]}-{m[2].replace('_', '/')} {m[3].upper()}" if m else None
    if ecli := re.fullmatch(r"ECLI:FR:CC:\d{4}:(\d+)\.(\d+)\.(\w+)", re.sub(r"\s", "", asked), re.I):
        return f"{ecli[1].removeprefix('19') if len(ecli[1]) == 4 else ecli[1]}-{ecli[2]} {ecli[3].upper()}"  # 1999.419.DC is 99-419 DC
    text = re.sub(r"^(?:décision )?(?:n(?:°|o|º)s? ?)?(?=\d)", "", re.sub(r"\s*/\s*", "/", asked), flags=re.I).upper()
    return text if re.fullmatch(FR_NUMBER, text) else None


def _fr_read(number: str) -> Decision:
    court = "Conseil constitutionnel"
    short, count, kind = re.fullmatch(r"(\d+)-(\S+) (\w+)", number).groups()  # type: ignore[union-attr]
    url = f"{FR}{_year(short)}/{short}{count.replace('/', '_')}{kind}.htm"
    page = _get(url, court, ". A decision on joined cases has all their numbers: 2020-858/859 QPC")
    heads = [" ".join(h.text_content().split()) for h in page.doc.xpath("//article//h1 | //h1")]
    head = next((m for h in heads if (m := _FR_HEAD.fullmatch(h))), None)
    places = page.doc.xpath('//article//div[contains(@class, "field--name-field-contenu-original")]')
    lines = lines_of(places[0]) if places else []
    if not head or not lines:
        _absent(court, number, url, "it has no heading with a number, or no text")
    ecli = re.search(r"ECLI ?: ?FR ?: ?CC ?: ?(\d{4}) ?: ?(\d+)\.(\d+)\.(\w+)", "\n".join(lines[-6:]))
    if head[1] != number or ecli and (_year(ecli[2]), ecli[3], ecli[4]) != (_year(short), count.split("/")[0], kind):  # type: ignore[index]
        _absent(court, number, url, f"it holds the decision {head[1]}{f', {ecli[0]}' if ecli else ''}")  # type: ignore[index]
    text = " ".join(lines)
    if not ecli and number not in text:
        _absent(court, number, url, "its text does not carry the number")
    days = day_in(head[2])  # type: ignore[index]
    if len(days) != 1 or int(days[0][:4]) - _year(short) not in range(4):
        _absent(court, number, url, "its heading has no day")
    if days[0] not in day_in(text):
        info(f"WARNING: the day {days[0]} stands in the heading of the page, not in the text of the decision", tool=TOOL)
    # What follows the last words of the court: where it was printed, and its ECLI.
    end = next((n for n in range(max(0, len(lines) - 6), len(lines)) if _FR_EDITORS.match(lines[n])), len(lines))
    return Decision(
        number, days[0], "Décision", [*lines[:end], *(FR_NOTE + line for line in lines[end:])], page, url,
        fields={"ecli": re.sub(r"\s", "", ecli[0]) if ecli else None, "day_read_in": "text and heading" if days[0] in day_in(text) else "heading"},
    )


FR_SEARCH = "https://www.conseil-constitutionnel.fr/recherche"


def _fr_search(q: Query) -> Found:
    court = "Conseil constitutionnel"
    page = _results(f"{FR_SEARCH}?{urlencode({'text': q.words})}", court)
    told = " ".join(page.doc.text_content().split())
    if "Il n'y a pas de résultats correspondant à votre recherche" in told:
        return Found([], 0, "")
    count = re.search(r"(\d[\d ]*) résultats? Trier par", told)
    listed = page.doc.xpath('//article[contains(@class, "node--view-mode-search-result")]')
    if not count or not listed:
        _unread(court, page.url, "no count or no results")
    rows = []
    for e in listed:
        a = next(iter(e.xpath("./a[@title]")), None)
        head = _FR_HEAD.fullmatch(" ".join(a.get("title").split())) if a is not None else None
        if head is None or "node--type-decision" not in e.get("class"):
            continue  # a comment, a page about a decision, an issue of a review
        days, about = day_in(head[2]), " ".join(" ".join(x.text_content() for x in e.xpath('.//div[contains(@class, "titre-complet") or contains(@class, "solution")]')).split())
        rows.append({"id": head[1], **({"decision_date": days[0]} if days else {}), "title": about, "citation_url": "https://www.conseil-constitutionnel.fr" + a.get("href"), "ask": head[1]})
    total = int(count[1].replace(" ", ""))  # type: ignore[index]
    return Found(rows[: q.limit], total, "those that fit best first", f"the site counts all its pages, comments too: {len(rows)} of the first {len(listed)} are decisions" + (". A person can look through the others there" if total > len(listed) else ""))


# ---------------- Italy ----------------

# The court's site for readers sends programs to a human check, so nothing here opens it. The court gives every decision as open data too,
# in three archives made for programs: the smallest is 14 MB, the largest 57, and the server sends them whole only.
IT = "https://dati.cortecostituzionale.it/opendata/distribuzione/pronunce/"
IT_PAGE = "https://www.cortecostituzionale.it/actionSchedaPronuncia.do?param_ecli="  # for people
IT_ADDRESS = r"//(?:www\.)?cortecostituzionale\.it/\S*(?:[?&]param_ecli=(?=ECLI)|\?(?=anno=))(ECLI:IT:COST:\d{4}:\d+|anno=\d{4}&numero=\d+)"
IT_ECLI = r"ECLI:IT:COST:\d{4}:\d{1,4}"
IT_KINDS = {"S": "Sentenza", "O": "Ordinanza", "D": "Decreto"}
IT_ARCHIVES = ((1956, 1980, "P_json1956_1980.zip"), (1981, 2000, "P_json1981_2000.zip"), (2001, 9999, "P_json2001_oggi.zip"))
_IT_DECIDED = re.compile(r"Così\s+(?:deciso|pronunciato)\b.{0,200}?\b(?:il|l'|lì)\s*(\d.{0,25}?\d{4})", re.I | re.S)
_IT_FILED = re.compile(r"Depositat[ao]\s+in\s+cancelleria\s+(?:il|l'|lì)\s*(\d.{0,25}?\d{4})", re.I | re.S)


def _it_parse(asked: str) -> tuple[int, int, str] | None:
    """(number, year, "S" or "O" when the kind was named)."""
    if m := re.search(r"ECLI:IT:COST:(\d{4}):(\d{1,4})(?!\d)", asked, re.I) or re.search(r"\banno=(\d{4})&numero=(\d{1,4})(?!\d)", asked):
        return int(m[2]), int(m[1]), ""
    m = re.fullmatch(r"(?:(sentenza|ordinanza|decreto|sent\.|ord\.)\s*)?(?:(?:n\.|n°|num\.)\s*)?(\d{1,4})\s*(?:/|del )\s*(\d{4})", asked, re.I)
    return (int(m[2]), int(m[3]), (m[1] or "")[:1].upper()) if m else None


def _it_records(year: int) -> tuple[list[dict[str, str]], str, str]:
    """(the decisions of a year, the address of the archive, when it came)."""
    by_year, url, retrieved = _it_years(year, year)
    return by_year[year], url, retrieved


def _it_years(year: int, last: int) -> tuple[dict[int, list[dict[str, str]]], str, str]:
    """(the decisions of these years, all of one archive, its address, when it came)."""
    name = next((n for first, last, n in IT_ARCHIVES if first <= year <= last), "")
    if not name or year > int(_law._today8()[:4]):
        die(f"the Constitutional Court of Italy has decisions from 1956 to today, and none of {year}", EXIT_USAGE, tool=TOOL)
    url = IT + name
    info("reading the open data of the court: up to 57 MB, kept for a day", tool=TOOL)
    status, body, headers, final = cached_get(url, timeout=180.0, ttl_s=86400, min_interval_s=2.0, largest=150_000_000, tool=TOOL)
    if status != 200:
        die(f"the open data of the Constitutional Court of Italy answered HTTP {status}, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as whole:
            out = {y: _it_year(whole, y) for y in range(year, last + 1)}
    except (zipfile.BadZipFile, StopIteration, ValueError, KeyError, TypeError, IndexError):
        die(f"the open data of the Constitutional Court of Italy came in a form this command does not know, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)
    return out, final, headers[RETRIEVED_AT]


def _it_year(whole: zipfile.ZipFile, year: int) -> list[dict[str, str]]:
    inner = next(n for n in whole.namelist() if re.search(rf"(?<!\d){year}(?!\d)", n))
    with zipfile.ZipFile(io.BytesIO(whole.read(inner))) as one:
        raw = one.read(one.namelist()[0])
    try:
        told = raw.decode("utf-8")
    except UnicodeDecodeError:
        told = raw.decode("cp1252")
    rows = json.loads(told)["elenco_pronunce"]
    if not rows or not all(isinstance(r[k], str) for r in rows for k in ("numero_pronuncia", "anno_pronuncia", "ecli", "epigrafe", "testo", "dispositivo", "tipologia_pronuncia")):
        raise ValueError("records without the known fields")
    return rows


def _bare(text: str) -> str:
    """Without accents and capitals, and with one kind of space and apostrophe."""
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", text.replace("’", "'").casefold()) if not unicodedata.combining(c)).split())


def _it_search(q: Query) -> Found:
    """The open data hold the whole texts, so the words are looked for here."""
    today = _law._today8()
    newest = IT_ARCHIVES[-1][0]
    first, last = int((q.first or f"{newest}0101")[:4]), int((q.last or today)[:4])
    if q.last and not q.first:
        first = next((a for a, b, _ in IT_ARCHIVES if a <= last <= b), last)
    wanted = [re.compile(rf"(?<!\w){re.escape(_bare(w.strip(chr(34))).rstrip('*'))}{'' if w.endswith('*') else r'(?!\w)'}") for w in _parts(q.words)]
    rows = []
    # A decision made in December bears the number of the next year.
    span = [(max(first, a), min(last + bool(q.last), b, int(today[:4]))) for a, b, _ in IT_ARCHIVES]
    for a, b in reversed([s for s in span if s[0] <= s[1]]):
        for year, held in _it_years(a, b)[0].items():
            for r in held:
                day = "-".join(reversed(r.get("data_decisione", "").split("/")))
                if q.first and day.replace("-", "") < q.first or q.last and day.replace("-", "") > q.last:
                    continue
                text = _bare(html.unescape(" ".join(r[k] for k in ("epigrafe", "testo", "dispositivo"))))
                if all(w.search(text) for w in wanted):
                    rows.append({"id": r["ecli"], "decision_date": day, "title": f"{IT_KINDS.get(r['tipologia_pronuncia'], r['tipologia_pronuncia'])} {r['numero_pronuncia']}/{year}", "citation_url": IT_PAGE + r["ecli"], "ask": f"{r['numero_pronuncia']}/{year}"})
    rows.sort(key=lambda r: (r["decision_date"], len(r["ask"]), r["ask"]), reverse=True)
    return Found(rows[: q.limit], len(rows), "the newest first", "" if q.first or q.last else f"searched: the decisions since {newest}. For older ones, from 1956 on, give --from")


def _it_lines(text: str, wrapped: bool) -> list[str]:
    """The paragraphs. The texts from before about 2002 are cut into lines of one width, and there a paragraph begins with spaces."""
    text = html.unescape(text.replace("&#13;", "\n\n")).replace("\r\n", "\n").replace("\t", " ")
    parts = re.split(r"\n(?=\s{3,}\S)|\n\s*\n" if wrapped else r"\n", text)
    return [line for p in parts if (line := " ".join(p.split())) and line != ":"]


def _it_read(ref: tuple[int, int, str]) -> Decision:
    number, year, kind = ref
    court, asked, ecli = "Constitutional Court of Italy", f"{number}/{year}", f"ECLI:IT:COST:{year}:{number}"
    rows, url, retrieved = _it_records(year)
    found = [r for r in rows if (r["numero_pronuncia"], r["anno_pronuncia"]) == (str(number), str(year))]
    if not found:
        die(f"the open data of the {court} have {len(rows)} decisions of {year}, and none with the number {number}. The archive is made anew once a week", EXIT_NOT_FOUND, tool=TOOL)
    r = found[0]
    if len(found) > 1 or r["ecli"] != ecli:
        _absent(court, asked, url, f"{len(found)} records have this number, the first with {r['ecli']}")
    form = IT_KINDS.get(r["tipologia_pronuncia"], r["tipologia_pronuncia"])
    if kind and kind != form[:1]:
        die(f"the decision {asked} of the {court} is a {form.lower()}. The two kinds share one count: compare it with where you read it", EXIT_USAGE, tool=TOOL)
    parts = [r[k] for k in ("epigrafe", "testo", "dispositivo")]
    wrapped = max((len(x.strip()) for p in parts for x in html.unescape(p).splitlines()), default=0) <= 100
    end = " ".join(html.unescape(r["dispositivo"]).split())
    if "LA CORTE COSTITUZIONALE" not in end.upper():
        _absent(court, asked, url, "its text does not name the court")
    read = lambda pattern: next(iter(day_in(m[1])), "") if (m := list(pattern.finditer(end))[-1:]) and (m := m[0]) else ""  # noqa: E731
    recorded = {k: "-".join(reversed(r.get(k, "").split("/"))) for k in ("data_decisione", "data_deposito")}
    decided, filed = read(_IT_DECIDED), read(_IT_FILED)
    if decided and recorded["data_decisione"] and decided != recorded["data_decisione"]:
        info(f"WARNING: the text says that the decision was made on {decided}, the data of the court say {recorded['data_decisione']}: the day of the text is taken", tool=TOOL)
    if not decided:
        info("WARNING: the text gives no day of decision, so the day is that of the court's data: compare it before you cite it", tool=TOOL)
    info("the open data leave out the titles of the parts (\"Ritenuto in fatto\", \"Considerato in diritto\"): what a party or a court below said can look like the court's own words", tool=TOOL)
    day, filed = decided or recorded["data_decisione"], filed or recorded["data_deposito"]
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", day) or int(day[:4]) not in (year, year - 1) or filed[:4] != str(year):
        _absent(court, asked, url, "its text and its data give no day that fits the number")
    head = [f"## Corte costituzionale, {ecli} ({form})"]
    college = _it_lines(r.get("collegio", ""), True)
    return Decision(
        ecli, day, form, [*head, *([" ".join(college)] if college else []), *(line for p in parts for line in _it_lines(p, wrapped))],
        Page(json.dumps(r, ensure_ascii=False, indent=1).encode(), retrieved, url), IT_PAGE + ecli, ".json",
        {"ecli": ecli, "file_numbers": asked, "filed": filed, "day_read_in": "text" if decided else "data of the court", "cut_from": f"{url.rsplit('/', 1)[1]}: the record of this decision, unchanged"},
    )


# ---------------- Czechia ----------------

CZ = "https://nalus.usoud.cz/Search/GetText.aspx?sz="
CZ_ADDRESS = r"//nalus\.usoud\.cz(?::443)?/Search/(?:GetText|ResultDetail)\.aspx\?(?:[^#\s]*&)?sz=((?:Pl|St|[1-4])-\d{1,5}-\d\d(?:_\d+)?)(?!\w)"
CZ_NUMBER = r"(?:PL|I|II|III|IV)\. ?[ÚU]S(?: ?-? ?ST\.)? ?\d{1,5}/\d\d(?: ?#\d{1,2})?"
CZ_ECLI = r"ECLI:CZ:US:\d{4}:(?:PL\.US(?:-ST)?|[1-4]\.US)\.\d{1,5}\.\d\d(?:\.\d{1,2})?(?![.\d])"
CZ_NOTE = note("NALUS")
_SENATES = {"I": "1", "II": "2", "III": "3", "IV": "4"}
_CZ_OPINION = re.compile(r"^\W*(?:(?:\d{1,2}|[IVX]{1,4})[.)]\s*)?(?:Společné |Částečně )*(?:Odlišn|Souhlasn|Konkurující|Doplňující|Disent)\w*(?: stanovisk\w*)?\b.{0,200}$", re.I)


@dataclass(frozen=True)
class CzechRef:
    senate: str  # Pl, St (an opinion of the full court) or 1 to 4, as in the address
    number: int
    year: str  # two digits
    nth: int = 0  # which decision in this case; 0: not said
    decided: str = ""  # the year, when the ECLI gives it

    @property
    def name(self) -> str:
        court = {"Pl": "Pl. ÚS", "St": "Pl. ÚS-st."}.get(self.senate) or f"{next(k for k, v in _SENATES.items() if v == self.senate)}. ÚS"
        return f"{court} {self.number}/{self.year}"


def _cz_parse(asked: str) -> CzechRef | None:
    if m := re.search(CZ_ADDRESS, asked, re.I) or re.fullmatch(r"((?:Pl|St|[1-4])-\d{1,5}-\d\d(?:_\d+)?)", asked, re.I):
        senate, number, rest = m[1].split("-")
        year, _, nth = rest.partition("_")
        return CzechRef(senate.capitalize(), int(number), year, int(nth or 0))
    if re.fullmatch(CZ_ECLI, asked, re.I):
        _, _, _, decided, rest = asked.split(":")
        senate, kind, number, year, *nth = rest.split(".")  # cases of the first years have no last number
        return CzechRef("St" if kind.upper() == "US-ST" else senate.capitalize(), int(number), year, int(nth[0]) if nth else 0, decided)
    m = re.fullmatch(r"(?:sp\. ?zn\. ?)?(PL|I|II|III|IV)\. ?[ÚU]S( ?-? ?ST\.)? ?(\d{1,5})/(\d\d)(?: ?#(\d{1,2}))?", asked, re.I)
    if not m or m[2] and m[1].upper() != "PL":
        return None
    return CzechRef("St" if m[2] else "Pl" if m[1].upper() == "PL" else _SENATES[m[1].upper()], int(m[3]), m[4], int(m[5] or 0))


def _cz_url(ref: CzechRef, nth: int) -> str:
    """nth 0: the address without a last number, which only the cases of the first years have."""
    return f"{CZ}{ref.senate}-{ref.number}-{ref.year}{f'_{nth}' if nth else ''}"


def _cz_page(ref: CzechRef, nth: int) -> tuple[Page, str, str]:
    """(the page, the number and the day in its head). For a number it does not have, the site gives a page with an empty head."""
    page = _get(_cz_url(ref, nth), "Constitutional Court of Czechia")
    if not (heads := page.doc.xpath('//*[@id="lblRegistrySign"]')) or not page.doc.xpath('//td[@class="DocContent"]'):
        die(f"the site of the Constitutional Court of Czechia answered in a form this command does not know, which says nothing about the decision: {page.url}", EXIT_UPSTREAM, tool=TOOL)
    number, _, day = " ".join(heads[0].text_content().split()).partition(" ze dne ")
    return page, number, day


def _cz_read(ref: CzechRef) -> Decision:
    court = "Constitutional Court of Czechia"
    page, number, day = _cz_page(ref, ref.nth or 1)
    url = _cz_url(ref, ref.nth or 1)
    if not number and not ref.nth and (older := _cz_page(ref, 0))[1]:
        (page, number, day), url = older, _cz_url(ref, 0)
    if not number:
        _absent(court, ref.name, url, "it has no number and no text, as for a number that the site does not know")
    if re.sub(r"\s", "", number) != re.sub(r"\s", "", ref.name):
        _absent(court, ref.name, url, f"it is headed {number}")
    if not ref.nth and (second := _cz_page(ref, 2))[1]:
        die(f"the case {ref.name} has more than one decision: of {day} (ask with \"{ref.name} #1\"), of {second[2]} (\"{ref.name} #2\"), and maybe later ones (#3 ...)", EXIT_USAGE, tool=TOOL)
    said = lambda name: " ".join(" ".join(e.text_content() for e in page.doc.xpath(f'//*[@id="{name}"]')).split())  # noqa: E731
    lines = lines_of(page.doc.xpath('//td[@class="DocContent"]')[0])
    days, text = day_in(day), " ".join(lines)
    if len(days) != 1 or days[0] not in day_in(text):
        _absent(court, ref.name, url, f"the day in its head ({day or 'none'}) does not stand in its text")
    if ref.decided and ref.decided != days[0][:4]:
        _absent(court, ref.name, url, f"it was decided in {days[0][:4]}, not in {ref.decided} as the ECLI says")
    # The page prints its own number in the first lines, when it prints one at all.
    own = re.search(r"sp\. ?zn\. ?((?:Pl|I|II|III|IV)\. ?ÚS(?: ?-? ?st\.)? ?\d+/\d\d)", " ".join(lines[:3])[:1200])
    if own and re.sub(r"\s", "", own[1]) != re.sub(r"\s", "", ref.name):
        info(f"WARNING: the first lines of the text name {own[1]}: see that this is the decision you mean", tool=TOOL)
    out: list[str] = []
    for n, line in enumerate(lines):
        if n > 5 and _CZ_OPINION.match(line) and not line.endswith((".", ",", ";", ":")):
            out.append(SEPARATE)
        out.append(line)
    form, printed, known = said("lblDecisionForm"), said("lblParallelQuotation"), said("lblPopularName")
    notes = [f"{CZ_NOTE}{label}: {words}" for label, words in (("Printed as", printed), ("Known as", known)) if words]
    return Decision(
        f"{ref.name}{f' #{ref.nth}' if ref.nth > 1 else ''}", days[0], form.capitalize(), [f"## Ústavní soud, {ref.name} ({form.lower()})", *out, *notes], page, url,
        fields={"file_numbers": ref.name, "decision_in_the_case": ref.nth or 1, "printed_as": printed, "separate_opinions": out.count(SEPARATE)},
    )


CZ_SEARCH = "https://nalus.usoud.cz/Search/Search.aspx"


def _cz_search(q: Query) -> Found:
    court = "Constitutional Court of Czechia"
    form = next(iter(_results(CZ_SEARCH, court).doc.xpath('//form[@id="aspnetForm"]')), None)
    if form is None:
        _unread(court, CZ_SEARCH, "no search form")
    # What a browser sends: every field as the page sets it, without its buttons.
    sent = {e.name: "on" if e.get("type") == "checkbox" else e.value or "" for e in form.inputs if e.name and e.get("type") not in ("submit", "image", "button") and not e.get("disabled") and (e.get("type") != "checkbox" or e.checked)}  # type: ignore[union-attr]
    name = lambda field: f"ctl00$MainContent${field}"  # noqa: E731
    if missing := [f for f in ("text", "decidedFrom", "decidedTo", "resultsPageSize") if name(f) not in sent]:
        _unread(court, CZ_SEARCH, f"its form has no field {', '.join(missing)}")
    sent |= {name("text"): q.words, name("decidedFrom"): _day_first(q.first, "."), name("decidedTo"): _day_first(q.last, "."), name("resultsPageSize"): next(str(n) for n in (20, 40, 80) if n >= q.limit), name("but_search"): "Vyhledat"}
    page = _results(CZ_SEARCH, court, sent)
    told = " ".join(page.doc.text_content().split())
    if "Pro zadaná kritéria nebyly nalezeny žádné záznamy" in told:
        return Found([], 0, "")
    count = re.search(r"Výsledky \d+ - \d+ z celkem (\d+)", told)
    rows = []
    for tr in page.doc.xpath("//tr[td/a[contains(@href, 'ResultDetail.aspx')]]"):
        cells = tr.xpath("./td")
        # The row below holds the lasting address of the decision, among its buttons.
        link = next((found for x in tr.xpath("./following-sibling::tr[1]//@onclick") if (found := re.search(CZ_ADDRESS, x, re.I))), None)
        ref = _cz_parse(link[0]) if link else None
        ecli = re.search(r"ECLI:CZ:US:\d{4}:(?:PL|[1-4])\.US(?:-st)?[.\d]*\d", cells[1].text_content(), re.I)
        days = day_in(next(iter(cells[3].xpath("./b/text()")), "")) if ref and len(cells) > 6 else []
        if not days or re.sub(r"\s", "", ref.name) not in re.sub(r"\s", "", cells[1].text_content()):  # type: ignore[union-attr]
            _unread(court, CZ_SEARCH, "a row without its number or day")
        form_, result = lines_of(cells[5])[:1], lines_of(cells[6])  # below the form stands how important the court holds it
        name_ = f"{ref.name}{f' #{ref.nth}' if ref.nth else ''}"  # type: ignore[union-attr]
        rows.append({
            "id": name_, "decision_date": days[0], "title": ": ".join(filter(None, ("".join(form_), ", ".join(result)))), **({"ecli": ecli[0]} if ecli else {}),
            "citation_url": f"{CZ}{link[1]}", "ask": name_,  # type: ignore[index]
        })
    if not count or len(rows) != min(int(count[1]), int(sent[name("resultsPageSize")])):
        _unread(court, CZ_SEARCH, f"{count[1] if count else 'no'} results, {len(rows)} rows")
    if any(q.first and r["decision_date"].replace("-", "") < q.first or q.last and r["decision_date"].replace("-", "") > q.last for r in rows):
        _unread(court, CZ_SEARCH, "decisions of other days than those asked for")
    return Found(rows[: q.limit], int(count[1]), "the newest first")  # type: ignore[index]


COURTS = {
    "pt": Court(
        "Tribunal Constitucional (Portugal)", "Portuguese", "no: the official version is the one in the archives of the court",
        "Tribunal Constitucional, Portugal (https://www.tribunalconstitucional.pt)", "Free to copy without aim of profit, with the source named", "268/2023", _pt_parse, _pt_read, _pt_search,
        "all the words are in the decision, other forms of a word count too, and accents matter; a phrase stands in quotes",
        most=PT_SHOWN,
    ),
    "fr": Court(
        "Conseil constitutionnel (France)", "French", "published by the court itself; of the laws it reprints, only the Journal officiel counts",
        "Conseil constitutionnel (https://www.conseil-constitutionnel.fr)", "Free to copy: name the site, the number and the day, and do not change the words", "2023-849 DC", _fr_parse, _fr_read, _fr_search,
        "all the words are on the page, and other forms of a word can count too; a phrase stands in quotes",
        undated="the search of the Conseil constitutionnel is not asked by days here: leave out --from and --to, and look at the day of each result", most=FR_SHOWN,
        most_of="site pages (comments and other pages included)",
    ),
    "it": Court(
        "Corte costituzionale (Italy)", "Italian", "not said: open data of the court",
        "Corte costituzionale, dati aperti (https://dati.cortecostituzionale.it), CC BY-SA 3.0", "Name the source, say what you changed, and share a changed copy under the same licence", "1/2020", _it_parse, _it_read, _it_search,
        "all the words are in the decision, in this form only: write tribut* for other endings. Accents and capitals do not matter; a phrase stands in quotes",
    ),
    "cz": Court(
        "Ústavní soud (Czechia)", "Czech", "no: only the signed originals and official copies are authentic",
        "Ústavní soud, NALUS (https://nalus.usoud.cz), available there free of charge; not an authentic text", "Free to use: name the source, say that it is free there, and that the text is not authentic", "Pl. ÚS 24/10", _cz_parse, _cz_read, _cz_search,
        "all the words are in the decision, in this form only: write spořiteln* for other endings. Accents matter; a phrase stands in quotes",
    ),
}


# ---------------- the command ----------------


def _parts(words: str) -> list[str]:
    return re.findall(r'"[^"]+"|\S+', words)


def _asked_words(query: str) -> str:
    """The words as a search takes them. A site that cannot read a sign answers that it has nothing, so such words end the run here."""
    words = " ".join(re.sub("[“”„«»]", '"', query).split())
    if not re.search(r"\w", words):
        die("give the words to search for", EXIT_USAGE, tool=TOOL)
    if not re.fullmatch(r'(?:"[^"]*\w[^"]*"|[^\s"]+)(?: (?:"[^"]*\w[^"]*"|[^\s"]+))*', words):
        die(f"the quotation marks in {query!r} do not fit: a phrase has one before it and one behind it", EXIT_USAGE, tool=TOOL)
    for part in _parts(words):
        if part.startswith('"'):
            continue
        if part in ("AND", "OR", "NOT", "NEAR"):
            die(f"{part} is not a word this search takes: leave it out, and for one or the other search twice", EXIT_USAGE, tool=TOOL)
        if not re.fullmatch(r"\w+(?:[-/]\w+)*\*?", part):
            die(f"write {part!r} without its signs, or put it in quotes with the words beside it, such as '\"§ 57\"' or '\"čl. 36\"': a site that cannot read a sign says that it has nothing", EXIT_USAGE, tool=TOOL)
    return words


def cmd_search(a: argparse.Namespace) -> None:
    court = a.table[a.country]
    first, last = (_law._check_date8(d, flag) or "" for d, flag in ((a.frm, "--from"), (a.to, "--to")))
    if not 1 <= a.limit <= MOST:
        die(f"--limit goes from 1 to {MOST}: read single decisions, never the whole list", EXIT_USAGE, tool=TOOL)
    if first and last and first > last:
        die("--from is later than --to", EXIT_USAGE, tool=TOOL)
    words = _asked_words(a.query)
    if court.search is None:
        die(court.by_hand, EXIT_USAGE, tool=TOOL)
    if court.undated and (first or last):
        die(court.undated, EXIT_USAGE, tool=TOOL)
    found = court.search(Query(words, first, last, min(a.limit, court.most)))  # type: ignore[misc]
    how = f"{court.about}" + (f". {found.note[:1].upper()}{found.note[1:]}" if found.note else "")
    if not found.rows:
        none = "has no decision for this search" if not found.total else f"found {found.total} page{'s' * (found.total > 1)} with these words, and no decision among the first ones"
        die(f"{court.name} {none}. That does not show that there is none: {how}", EXIT_NOT_FOUND, tool=TOOL)
    for r in found.rows:
        ask = r["ask"]
        emit({**{k: v for k, v in r.items() if k != "ask"}, "court": court.name, "fetch": f'fazan law {a.name} text {a.country} "{ask}"'})
    info(f"{found.total} found, {len(found.rows)} shown, {found.order}. {how[:1].upper()}{how[1:]}", tool=TOOL)


def cmd_text(a: argparse.Namespace) -> None:
    court = a.table[a.country]
    asked = " ".join(a.id.split())
    if (ref := court.parse(asked)) is None:
        die(f"{a.id!r} is no number of the {court.name}: write it like {court.example}, or give the address on the site of the court", EXIT_USAGE, tool=TOOL)
    d = court.read(ref)
    if d.day.replace("-", "") > _law._today8():
        die(f"the day read in the decision ({d.day}) has not come yet, so the text was not read rightly: {d.citation_url}", EXIT_UPSTREAM, tool=TOOL)
    text = "\n\n".join(d.lines)
    if SEPARATE in d.lines:
        info(f"what stands under \"{SEPARATE[3:]}\" are the words of single judges: never quote them as the decision", tool=TOOL)
    if pictures := text.count(IMAGE):
        info(f"WARNING: {pictures} image(s) are not in the text saved: look at them on {d.citation_url}", tool=TOOL)
    if len(text) < _law.MIN_TEXT:
        info(f"WARNING: the text is very short, maybe not the whole decision: compare it with {d.citation_url}", tool=TOOL)
    info("read around the words you quote: the text also tells what the parties said. It names no later decision", tool=TOOL)
    _law.save_document(
        a.out,
        safe_filename("".join(c for c in unicodedata.normalize("NFKD", f"{a.country.upper()}_{a.prefix}{d.file or d.id}") if not unicodedata.combining(c)).replace(". ", "_")),
        d.ext,
        d.page.body,
        text,
        kind="judgment",
        title=f"{d.fields.get('court', court.name)}, {d.id}, {d.day}",
        fields={
            "id": d.id, "jurisdiction": a.country.partition("-")[0], "official": True, "court": court.name, "title": f"{d.id}, {d.day}", "type": d.kind, "identity": "confirmed", "version_or_as_of": d.day, "decision_date": d.day,
            "language": court.language, "authentic": court.authentic, **d.fields, "credit": court.credit, "terms": court.terms,
        },
        source_url=d.page.url,
        retrieved_at=d.page.retrieved_at,
        citation_url=d.citation_url,
        min_text=0,
    )


def _and(codes: list[str]) -> str:
    return " and ".join(filter(None, (", ".join(codes[:-1]), codes[-1])))


def _court_entry(code: str, text: str) -> str:
    return "\n".join(textwrap.wrap(f"{code:<10}{text}", 100, initial_indent="  ", subsequent_indent=" " * 12, break_on_hyphens=False))


def _search_entry(code: str, c: Court) -> str:
    limits: list[str] = []
    if c.search is not None:
        if c.undated:
            limits.append("no --from/--to")
        if c.most_of:
            limits.append(f"only decisions among the first {c.most} {c.most_of}")
        elif c.most < MOST:
            limits.append(f"at most {c.most} results")
    tail = ""
    if limits:
        joined = "; ".join(limits)
        tail = f" {joined[0].upper()}{joined[1:]}."
    return _court_entry(code, f"{c.name}: {c.about}.{tail}")


def register(top: Any, name: str, prefix: str, courts: dict[str, Court], about: str) -> None:
    """The commands `fazan law <name> search|text` over a table of courts."""
    by_hand, undated = ([code for code, c in courts.items() if held(c)] for held in (lambda c: c.search is None, lambda c: c.undated))
    days = f" (not for {_and(undated)})" if undated else ""
    capped = sorted((c.most, code, c) for code, c in courts.items() if c.most < MOST or c.most_of)
    parts = [
        f"{code} only decisions among its first {most} {c.most_of}"
        if c.most_of
        else (f"{code} shows {most} at most" if i == 0 else f"{code} {most}")
        for i, (most, code, c) in enumerate(capped)
    ]
    shown = f"; {', '.join(parts)}" if parts else ""
    search_lines = "\n".join(_search_entry(code, c) for code, c in courts.items())
    text_lines = "\n".join(_court_entry(code, f"{c.name}: e.g. {c.example!r}") for code, c in courts.items())
    sub = top.add_parser(
        name,
        help=f"{about}, by words or by number ({', '.join(courts)})",
        description=f"{about} ({', '.join(courts)}). Run `fazan law {name} search --help` or `text --help` to see each court.",
    ).add_subparsers(dest="cmd", required=True)
    p = sub.add_parser(
        "search",
        help="Find decisions by words in their text",
        description=f"Lists the first decisions that the site finds.\n\nCourts:\n{search_lines}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "country",
        choices=list(courts),
        metavar="COURT",
        help=f"Court code from the list above. {_and(by_hand)} cannot be searched here: search on the site and use `text` for what you find" if by_hand else "Court code from the list above",
    )
    p.add_argument("query", help="words in the language of the court; a phrase, and what holds a sign, in quotes: '\"čl. 36\" soud'")
    p.add_argument("--from", dest="frm", metavar="YYYY-MM-DD", help=f"YYYY-MM-DD (or YYYYMMDD): decided on or after this day{days}")
    p.add_argument("--to", metavar="YYYY-MM-DD", help=f"YYYY-MM-DD (or YYYYMMDD): decided on or before this day{days}")
    p.add_argument("--limit", type=int, default=20, help=f"1 to {MOST} (default: 20){shown}")
    p.set_defaults(fn=cmd_search, table=courts, name=name)
    p = sub.add_parser(
        "text",
        help="Download one decision (the page of the court and its text)",
        description=f"Saves one decision, when its number, court and day can be read in it.\n\nCourts:\n{text_lines}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("country", choices=list(courts), metavar="COURT", help="Court code from the list above")
    p.add_argument("id", help="Decision number as the court writes it (see examples above), or its address on the court's site")
    p.add_argument("--out", default="./sources", help="Output directory (default: ./sources)")
    p.set_defaults(fn=cmd_text, table=courts, name=name, prefix=prefix)


def add_parser(top: Any) -> None:
    register(top, "const-courts", "CC_", COURTS, "Decisions of constitutional courts")
