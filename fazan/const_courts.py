"""Decisions of constitutional courts by number, each from the site of the court itself: `fazan law const-courts text COUNTRY NUMBER`.

A number in an address proves nothing: these sites answer HTTP 200 for a decision they do not have, and set the number asked for on the
empty page. So the number, the court and the day are read in the decision, and a page that does not show all three is not saved. What the
editors of a site add (summaries, index words, press releases) is left out or marked as a note, and a separate opinion gets a heading.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import re
from typing import Any, Callable

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info, safe_filename

TOOL = "law"
IMAGE = "[IMAGE: see the page]"
SEPARATE = "## Separate opinion, not the decision of the court (heading added by Fazan)"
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


# ---------------- shared ----------------


def _get(url: str, court: str) -> Page:
    status, body, headers, final = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    if status in (404, 410):
        die(f"the site of the {court} has no page for this number: {url}. This does not show that there is no such decision", EXIT_NOT_FOUND, tool=TOOL)
    doc = _law._html_doc(body, headers) if status == 200 and body.strip() else None
    if doc is None:
        die(f"the site of the {court} answered HTTP {status} without a page, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)
    return Page(body, headers[RETRIEVED_AT], final, doc)


def _absent(court: str, asked: str, url: str, why: str) -> None:
    die(f"the page of the {court} does not show the decision {asked} ({why}), so nothing was saved: {url}", EXIT_NOT_FOUND, tool=TOOL)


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


COURTS = {
    "pt": Court(
        "Tribunal Constitucional (Portugal)", "Portuguese", "no: the official version is the one in the archives of the court",
        "Tribunal Constitucional, Portugal (https://www.tribunalconstitucional.pt)", "Free to copy without aim of profit, with the source named", "268/2023", _pt_parse, _pt_read,
    ),
}


# ---------------- the command ----------------


def cmd_text(a: argparse.Namespace) -> None:
    court = COURTS[a.country]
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
    info("the parties' views are not marked in this text, and later decisions are not named: read around the words you quote", tool=TOOL)
    _law.save_document(
        a.out,
        safe_filename(f"{a.country.upper()}_CC_{re.sub(r'^[^0-9]*(?=[0-9]+/)', '', d.id)}"),
        d.ext,
        d.page.body,
        text,
        kind="judgment",
        title=f"{court.name}, {d.id}, {d.day}",
        fields={
            "id": d.id, "jurisdiction": a.country, "official": True, "court": court.name, "title": f"{d.id}, {d.day}", "type": d.kind, "identity": "confirmed", "version_or_as_of": d.day, "decision_date": d.day,
            "language": court.language, "authentic": court.authentic, **d.fields, "credit": court.credit, "terms": court.terms,
        },
        source_url=d.page.url,
        retrieved_at=d.page.retrieved_at,
        citation_url=d.citation_url,
        min_text=0,
    )


def add_parser(top: Any) -> None:
    names = "; ".join(f"{code} = {c.name}" for code, c in COURTS.items())
    p = top.add_parser("const-courts", help=f"Decisions of constitutional courts by number ({', '.join(COURTS)})").add_subparsers(dest="cmd", required=True)
    p = p.add_parser("text", help="Download one decision (the page of the court and its text)", description=f"Saves one decision, when its number, court and day can be read in it. {names}. No search by words.")
    p.add_argument("country", choices=list(COURTS))
    p.add_argument("id", help="the number as the court writes it, or its address there: " + ", ".join(f"{code} {c.example!r}" for code, c in COURTS.items()))
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
