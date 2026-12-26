"""Decisions of the German federal courts from the federal legal information portal: a search and one decision, through its API.
A trial service: it says itself that its dataset is not complete, and its addresses have changed before.

Registered as `fazan law de-courts ...` by fazan/law.py. The words saved are those of the official XML. The headnote (Leitsatz) is written
or approved by the judges, but is no part of the reasons: it is kept as notes that nobody can quote as the decision, and so is
everything else that is not the operative part, the facts, the reasons or a dissent.
"""
from __future__ import annotations

import argparse
import re
from typing import Any, Iterator
from urllib.parse import unquote

from lxml import etree

from fazan import _law, passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, parse_json, safe_filename
from fazan._law import FRESH_S, save_document

TOOL = "law"
ROOT = "https://testphase.rechtsinformationen.bund.de"
API = "/v1/rechtsprechung"
PAGE = f"{ROOT}/gerichtsentscheidungen/"  # for people
CREDIT = "Rechtsinformationen des Bundes, trial service of the Federal Ministry of Justice and the Federal Office of Justice (https://testphase.rechtsinformationen.bund.de)"
COURTS = {
    "BVerfG": "Federal Constitutional Court", "BGH": "Federal Court of Justice", "BVerwG": "Federal Administrative Court", "BFH": "Federal Fiscal Court",
    "BAG": "Federal Labour Court", "BSG": "Federal Social Court", "BPatG": "Federal Patent Court",
}
_DOCUMENT = r"[A-Z]{4}[A-Z0-9]{9}"
# The page for people, the API, and the older site rechtsprechung-im-internet.de, which has the same document numbers.
ADDRESS = rf"(?:testphase\.rechtsinformationen\.bund\.de/(?:gerichtsentscheidungen|v1/rechtsprechung)/|rechtsprechung-im-internet\.de/\S*doc\.?id=(?:jb-)?)({_DOCUMENT})\b"
ECLI = rf"ECLI:DE:(?:{'|'.join(COURTS)}):\d{{4}}:[A-Z0-9.]+"
# "VIII ZR 220/10", "28 W (pat) 50/18", "B 14 AS 5/20 R", "7 A 2.15"
_FILE_NUMBER = re.compile(r"(?=.*[A-Z])[A-Z0-9][\w()-]*(?: [\w().+-]+){0,5}? ?\d+[/.]\d\d(?: [\w()]+){0,3}", re.I)
# The parts in the words of the judges, and their names in the source.
DECISION = ("Tenor", "Tatbestand", "Entscheidungsgründe", "Gründe", "Abweichende Meinung")
_BLOCKS = {"p", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol", "div", "hcontainer", "content", "foreign", "td", "th", "embeddedStructure", "block"}
_RAISED = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")
_LOWERED = str.maketrans("0123456789+-", "₀₁₂₃₄₅₆₇₈₉₊₋")
_RIS = "{http://rechtsinformationen.bund.de/schema/ris/0.1}"
INCOMPLETE = "That does not show that there is none: the portal is a trial service, says that its dataset is not yet complete, had nothing from before 2010 when this was written, and has federal courts only"


def _get(url: str, params: Any = None, accept: str = "application/json") -> tuple[int, bytes, dict[str, str], str]:
    return cached_get(url, params=params, headers={"Accept": accept}, timeout=90.0, ttl_s=FRESH_S, min_interval_s=1.0, tool=TOOL)


def _ask(params: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    """(the decisions found, how many there are). The address of the search has moved before, so anything but a list is a failure, never "nothing found"."""
    status, body, _, url = _get(ROOT + API, params)
    if status != 200:
        die(f"the search of the German portal answered HTTP {status}, which says nothing about the decision: {url}" + (". Its address may have changed" if status in (404, 410) else ""), EXIT_UPSTREAM, tool=TOOL)
    answer = parse_json(body, "the search of the German portal", tool=TOOL)
    members, total = (answer.get("member"), answer.get("totalItems")) if isinstance(answer, dict) else (None, None)
    rows = [m.get("item") if isinstance(m, dict) else None for m in members] if isinstance(members, list) else []
    readable = all(isinstance(r, dict) and re.fullmatch(_DOCUMENT, str(r.get("documentNumber"))) and isinstance(r.get("fileNumbers"), list) for r in rows)
    if not isinstance(members, list) or not isinstance(total, int) or not readable or bool(total) != bool(rows):
        die("the search of the German portal answered with something that is not a result list", EXIT_UPSTREAM, tool=TOOL)
    # A condition that the portal no longer knows would be passed over in silence, and other decisions come back.
    for r in rows:
        day = str(r.get("decisionDate"))
        if (
            ("court" in params and r.get("courtType") != params["court"]) or ("dateFrom" in params and day < params["dateFrom"]) or ("dateTo" in params and day > params["dateTo"])
            or ("ecli" in params and str(r.get("ecli")).casefold() != params["ecli"].casefold()) or ("fileNumber" in params and not _has(params["fileNumber"], r["fileNumbers"]))
        ):
            die("the search of the German portal answered with decisions that do not fit what was asked, so its answer cannot be used", EXIT_UPSTREAM, tool=TOOL)
    return rows, total


def _has(number: str, numbers: list[Any]) -> bool:
    """Whether a file number is among these. One entry can hold two: "7 A 2/15 (7 A 14/12)"."""
    return any(re.search(rf"(?<![\w/.]){re.escape(number)}(?![\w/])", " ".join(str(n).split()), re.I) for n in numbers)


def _file_number(asked: str) -> str:
    """As the portal writes it: the Federal Administrative Court itself has a full stop, "7 A 2.15"."""
    return re.sub(r"(\d)\.(\d\d)(?!\d)", r"\1/\2", asked)


def _show(r: dict[str, Any]) -> None:
    emit({
        "id": r["documentNumber"], "title": r.get("headline"), "court": r.get("courtName") or r.get("courtType"), "decision_date": r.get("decisionDate"), "type": r.get("documentType"),
        "file_numbers": r["fileNumbers"], "ecli": r.get("ecli"), "about": r.get("titleLine"), "citation_url": PAGE + r["documentNumber"], "fetch": f"fazan law de-courts text {r['documentNumber']}",
    })


def cmd_search(a: argparse.Namespace) -> None:
    frm, to = (_law._check_date8(d, flag) for d, flag in ((a.frm, "--from"), (a.to, "--to")))
    words, number, ecli = (" ".join((x or "").split()) for x in (a.query, a.file_number, a.ecli))
    if a.limit < 1 or a.limit > 100:
        die("--limit goes from 1 to 100: read single decisions, never the whole list", EXIT_USAGE, tool=TOOL)
    if frm and to and frm > to:
        die("--from is later than --to", EXIT_USAGE, tool=TOOL)
    if not (words or number or ecli or frm or to):
        die("give words, --file-number, --ecli, or days with --from and --to", EXIT_USAGE, tool=TOOL)
    if number and not _FILE_NUMBER.fullmatch(number):
        die(f"{number!r} is not a German file number: write it like \"VIII ZR 220/10\", with its spaces", EXIT_USAGE, tool=TOOL)
    if ecli and not re.fullmatch(ECLI, ecli, re.I):
        die(f"{ecli!r} is not the ECLI of a German federal court ({', '.join(COURTS)})", EXIT_USAGE, tool=TOOL)
    params: dict[str, Any] = {
        "searchTerm": words, "fileNumber": _file_number(number), "ecli": ecli, "court": a.court, "typeGroup": a.type,
        "dateFrom": frm and _law._iso_date(frm), "dateTo": to and _law._iso_date(to), "sort": "" if words else "-date",
    }
    rows, total = _ask({**{k: v for k, v in params.items() if v}, "size": a.limit})
    if not rows:
        die(f"the German portal has nothing for this search. {INCOMPLETE}", EXIT_NOT_FOUND, tool=TOOL)
    info(
        f"{total}{' or more' if total >= 10000 else ''} found, {len(rows)} shown. All words must be in a decision, in any order and form: put a phrase in quotes. "
        "The portal is a trial service and its dataset is not yet complete. `about` is the editors' line, not the court's", tool=TOOL,
    )
    for r in rows:
        _show(r)


def _resolve(asked: str) -> str:
    """The document number of the one decision with this ECLI or file number. Ends the run when there is none, or more than one."""
    ecli = bool(re.fullmatch(ECLI, asked, re.I))
    rows, total = _ask({"ecli" if ecli else "fileNumber": asked if ecli else _file_number(asked), "size": 100})
    if not rows:
        hint = "Older decisions have no ECLI there: ask with the file number" if ecli else 'Write the number with its spaces, like "VIII ZR 220/10"'
        die(f"the German portal has no decision {asked}. {INCOMPLETE}. {hint}", EXIT_NOT_FOUND, tool=TOOL)
    if len(rows) > 1:
        for r in sorted(rows, key=lambda r: str(r.get("decisionDate"))):
            _show(r)
        die(f"{total} decisions have the number {asked}: choose one of those listed by its date, and ask with its id", EXIT_USAGE, tool=TOOL)
    return rows[0]["documentNumber"]


def _about(document: str) -> dict[str, Any]:
    """What the portal says about one decision."""
    status, body, _, url = _get(f"{ROOT}{API}/{document}")
    if status == 404:
        # An address that has moved gives the same bare 404 as an unknown number, so see whether decisions are still kept under this one.
        rows, _ = _ask({"size": 1})
        if rows and rows[0].get("@id") == f"{API}/{rows[0]['documentNumber']}":
            die(f"the German portal has no document {document}. {INCOMPLETE}", EXIT_NOT_FOUND, tool=TOOL)
    if status != 200:
        die(f"the German portal answered HTTP {status}, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)
    about = parse_json(body, "the German portal", tool=TOOL)
    if not isinstance(about, dict) or about.get("dokumentNummer") != document or not isinstance(about.get("encoding"), list):
        die(f"the German portal answered with something that is not the decision {document}", EXIT_UPSTREAM, tool=TOOL)
    return about


def _name(el: Any) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _inline(el: Any, *, links: bool = True) -> str:
    """The words of an element on one line. links: also the paragraph numbers that the portal adds to a headnote as links."""
    def walk(e: Any) -> Iterator[str]:
        name = _name(e)
        if name == "img":
            yield " [IMAGE: not in this text] "
        elif name == "br":
            yield " "
        elif name and (links or "border-number-link" not in (e.get("class") or "")):
            gap = " " if name in _BLOCKS else ""
            yield gap
            inner = [e.text or "", *(part for child in e for part in (*walk(child), child.tail or ""))]
            whole = "".join(inner).strip()
            small = {"sup": _RAISED, "sub": _LOWERED}.get(name)  # "10⁶" must not become 106
            yield from [whole.translate(small)] if small and re.fullmatch(r"[\d+-]+", whole) else inner
            yield gap
    return " ".join("".join(walk(el)).split())


def _lines(el: Any) -> Iterator[str]:
    """The paragraphs of a part, each with its number, its headings and the rows of its tables. Nothing is left out."""
    name = _name(el)
    if name == "hcontainer" and (num := next((c for c in el if _name(c) == "num"), None)) is not None:
        rest = [line for c in el if c is not num for line in _lines(c)]
        yield f"[{_inline(num)}] {rest[0] if rest else ''}".strip()
        yield from rest[1:]
    elif re.fullmatch(r"h[1-6]", name):
        yield f"### {_inline(el)}"
    elif name == "tr" and el.find(".//{*}tr") is not None:  # a table inside a cell keeps its own rows
        for cell in el:
            yield from _lines(cell)
    elif name == "tr":
        yield " | ".join(_inline(cell) for cell in el).strip(" |")
    elif name not in _BLOCKS - {"p", "li"} and name not in ("motivation", "decision", "background", "introduction", "tbody", "thead", "tfoot"):
        yield _inline(el)
    else:
        if el.text and el.text.strip():
            yield " ".join(el.text.split())
        for child in el:
            yield from _lines(child)
            if child.tail and child.tail.strip():
                yield " ".join(child.tail.split())


def _decision(root: Any) -> tuple[str, list[str], list[str]]:
    """(the text, the parts of the decision in it, the parts kept as notes)."""
    out, kept, notes = [], [], []
    for part in root.iterfind(".//{*}judgmentBody/*"):
        if not _name(part):
            continue
        term = part.get(f"{_RIS}domainTerm") or _name(part)
        if term in DECISION:
            kept.append(term)
            out += [f"## {term}", *(line for line in _lines(part) if line)]
        else:
            notes.append(term)
            mark = passages.note(term)
            out += [mark + text for child in part if _name(child) and (text := _inline(child, links=False))]
    return "\n\n".join(out), kept, notes


def _later(root: Any) -> list[str]:
    """The later decisions in the same case that the portal names."""
    out = []
    for ref in root.iterfind(".//{*}nachgehendeEntscheidung"):
        court = ref.find("{*}gericht")
        said = lambda name: " ".join((ref.findtext(f"{{*}}{name}") or "").split())  # noqa: E731
        out.append(" ".join(filter(None, (court.get("showAs") if court is not None else "", said("dokumenttyp"), said("entscheidungsdatum"), said("aktenzeichen")))))
    return out


def cmd_text(a: argparse.Namespace) -> None:
    asked = re.sub(r" u\. ?a\.$", "", " ".join(a.id.split()))  # "and others", after the first of several numbers
    address = re.search(ADDRESS, unquote(asked), re.I)
    document = address[1].upper() if address else asked.upper() if re.fullmatch(_DOCUMENT, asked, re.I) else None
    if not document and not re.fullmatch(ECLI, asked, re.I) and not _FILE_NUMBER.fullmatch(asked):
        die(
            f"{a.id!r} is not a number this command knows: use a file number (\"VIII ZR 220/10\"), an ECLI of a federal court (ECLI:DE:BGH:...), a document number (KORE303362011) or the address on the portal. "
            f"It has {', '.join(COURTS)} only: courts of the states are not there", EXIT_USAGE, tool=TOOL,
        )
    wanted = None if document else asked
    document = document or _resolve(asked)
    about = _about(document)
    link = next((str(e.get("contentUrl")) for e in about["encoding"] if isinstance(e, dict) and e.get("encodingFormat") == "application/xml"), "")
    if not re.fullmatch(rf"/v\d+/[\w/-]+/{document}\.xml", link):
        die(f"the German portal names no XML of {document}. Ask the user to open {PAGE}{document}", EXIT_UPSTREAM, tool=TOOL)
    status, body, headers, final_url = _get(ROOT + link, accept="application/xml")
    if status != 200:  # the portal names the file, so its absence is a fault of the site
        die(f"HTTP {status} for {ROOT}{link}", EXIT_UPSTREAM, tool=TOOL)
    root = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
    judgment = root.find("{*}judgment")
    named: dict[str, list[str]] = {}
    for alias in root.iterfind(".//{*}FRBRWork/{*}FRBRalias"):
        named.setdefault(alias.get("name") or "", []).append(" ".join((alias.get("value") or "").split()))
    numbers, ecli = named.get("aktenzeichen", []), next(iter(named.get("ecli", [])), None)
    if judgment is None or named.get("dokumentnummer") != [document]:
        die(f"the German portal answered with something that is not the decision {document}", EXIT_UPSTREAM, tool=TOOL)
    if "anhaengig" in (judgment.get("name") or ""):
        die(f"{document} is a pending case: the portal holds the question before the court, and no decision yet. Read it at {PAGE}{document}", EXIT_NOT_FOUND, tool=TOOL)
    if wanted and not (_has(_file_number(wanted), numbers) or (ecli or "").casefold() == wanted.casefold()):
        die(f"the document {document} does not carry the number {wanted}", EXIT_UPSTREAM, tool=TOOL)
    text, kept, notes = _decision(root)
    if not kept:
        die(f"the German portal has no words of this decision, only {', '.join(notes) or 'its number'}: {PAGE}{document}", EXIT_NOT_FOUND, tool=TOOL)

    days = {d.get("date") for d in root.iterfind(".//{*}FRBRWork/{*}FRBRdate") if d.get("name") == "entscheidungsdatum"}
    day = about.get("datum") if about.get("datumsTyp") == "Entscheidungsdatum" and days == {about.get("datum")} else None
    if not day:
        info(f"WARNING: the portal gives no certain day of decision ({about.get('datumsTyp')}: {about.get('datum')}): read it in the decision before you cite it", tool=TOOL)
    if about.get("vorabdokument"):
        info("WARNING: this is an early version (Vorabdokument): the portal may still change it. Fetch it again before you use it", tool=TOOL)
    if "Tenor" not in kept:
        info("WARNING: the portal gives this decision without its operative part (Tenor): say so in the answer, and look for the order on the page of the court", tool=TOOL)
    if not {"Entscheidungsgründe", "Gründe"} & set(kept):
        info(f"WARNING: the portal gives no reasons for this decision, only {', '.join(kept)}", tool=TOOL)
    if "Abweichende Meinung" in kept:
        info("a dissent stands at the end, with paragraph numbers that start again at 1: its words are not the court's", tool=TOOL)
    if pictures := text.count("[IMAGE: not in this text]"):
        info(f"WARNING: {pictures} image(s) are not in the text saved: look at them on {PAGE}{document}", tool=TOOL)
    if "Sonstiger Langtext" in notes:
        info("WARNING: the portal adds a remark to this decision (Sonstiger Langtext), which can tell of a correction: read it in the notes of the text", tool=TOOL)
    if later := _later(root):
        info(f"WARNING: the portal names later decisions in this case: {'; '.join(later)}. Read what they decided before you rely on this one", tool=TOOL)
    save_document(
        a.out,
        safe_filename(f"DE_{document}"),
        ".xml",
        body,
        text,
        kind="judgment",
        title=" ".join(str(about.get("kurztitel") or document).split()),
        fields={
            "id": document, "jurisdiction": "de", "official": True, "court": about.get("courtName") or about.get("gericht"), "title": about.get("kurztitel"), "type": about.get("dokumenttyp"),
            "file_numbers": ", ".join(numbers), "ecli": ecli, "identity": "confirmed", "version_or_as_of": day, "decision_date": day, "later_decisions": "; ".join(later),
            "early_version": bool(about.get("vorabdokument")), "not_the_decision": ", ".join(notes), "credit": CREDIT,
        },
        source_url=final_url,
        retrieved_at=headers[RETRIEVED_AT],
        citation_url=PAGE + document,
        min_text=0,
    )


def add_parser(top: Any) -> None:
    de = top.add_parser("de-courts", help="Decisions of the German federal courts (BVerfG, BGH, BVerwG, BFH, BAG, BSG, BPatG), from the federal portal's trial service").add_subparsers(dest="cmd", required=True)
    p = de.add_parser("search", help="Search the decisions by words, file number, ECLI, court and day")
    p.add_argument("query", nargs="?", default="", help='German words, or "a phrase"; optional with another condition')
    p.add_argument("--file-number", help='Aktenzeichen, like "VIII ZR 220/10"; several decisions can share one')
    p.add_argument("--ecli", help="ECLI:DE:...; older decisions have none there")
    p.add_argument("--court", choices=list(COURTS), help="; ".join(f"{k} = {v}" for k, v in COURTS.items()))
    p.add_argument("--type", choices=["Urteil", "Beschluss"], help="judgment or order; default: every kind")
    p.add_argument("--from", dest="frm", help="Decided on or after YYYYMMDD")
    p.add_argument("--to", help="Decided on or before YYYYMMDD")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(fn=cmd_search)
    p = de.add_parser("text", help="Download one decision (official XML and its text)")
    p.add_argument("id", help='file number ("VIII ZR 220/10"), ECLI, document number (KORE303362011) or address on the portal')
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
