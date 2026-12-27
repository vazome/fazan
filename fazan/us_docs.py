"""US federal documents as published: the Federal Register since 1994, public laws since 1995, pages of the Statutes at Large.

Registered as `fazan law us-docs ...` by fazan/law.py. Each has one text and its own days. None shows today's law: a public law is saved as Congress
passed it, and a rule as its agency issued it, also when a court has struck it down since. The Code of Federal Regulations by date is `fazan law us`.
The pages of federalregister.gov for people lead programs to a human check, with status 200: only its API and its text files are asked.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import html
import json
import re
from typing import Any
from urllib.parse import urlsplit

from fazan import _law, us
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, die, emit, info, safe_filename, write_artifact
from fazan.passages import heading, note

TOOL = "law"
REGISTER_HOST, GPO_HOST = "www.federalregister.gov", "www.govinfo.gov"
DOCUMENTS = us.REGISTER.removesuffix(".json")
LINK = f"https://{GPO_HOST}/link/"
REGISTER_CREDIT = "Federal Register, Office of the Federal Register and U.S. Government Publishing Office (https://www.federalregister.gov). This text is not the legal edition: that is the PDF on govinfo.gov"
GPO_CREDIT = "U.S. Government Publishing Office (https://www.govinfo.gov). The PDF there is the authentic copy"
FIRST_DAY, FIRST_VOLUME, FIRST_ORDER = "19940101", 59, 12890  # of the Federal Register in its API
FIRST_CONGRESS = 104  # whose laws govinfo has as text
LAST_SCAN = 116  # volume of the Statutes at Large
MAX_PARTS = 3  # of the CFR whose later rules are looked up
MAX_TOLD = 12  # later documents named one by one
TYPES = {"rule": "RULE", "proposed": "PRORULE", "notice": "NOTICE", "presidential": "PRESDOCU"}
FIELDS = (
    "document_number", "title", "type", "subtype", "action", "dates", "abstract", "citation", "publication_date", "effective_on", "signing_date", "comments_close_on", "agencies", "cfr_references",
    "regulation_id_numbers", "corrections", "correction_of", "disposition_notes", "executive_order_number", "proclamation_number", "html_url", "pdf_url", "raw_text_url",
)
ROW = ("document_number", "title", "type", "action", "citation", "publication_date", "effective_on", "abstract", "html_url")
COURTS = "court rulings are not shown here: a rule or an order that a court has struck down or suspended stands in the Federal Register without any mark. Say in the answer whether you looked for rulings on it"
AS_PASSED = "this is the act as Congress passed it, not today's law: later acts may have changed or repealed its sections, and this text does not show it. The law as it stands now is in the US Code"
SCAN = "the words were read by a machine from a scan and hold reading errors: compare each quotation with the page of the PDF"

NUMBER = r"(?:[A-Z]\d{0,2}-)?(?:\d{4}|\d\d|[A-Z]\d{1,2})-\d{1,6}"  # 2024-08038, 94-290, E8-1234, C1-2026-13124
CITATION = r"\d{1,3} ?(?:FR|F\. ?R\.|Fed\. ?Reg\.) ?(?:\d{1,3},\d{3}|\d{1,6})"
LAW = r"(?:Pub(?:lic)?\.? ?L(?:aw)?\.?|P\.? ?L\.?) ?(?:No\.? ?)?\d{2,3}[-–]\d{1,4}"
STATUTE = r"\d{1,3} S(?:tat|TAT)\.? \d{1,5}"
ORDER = r"(?:E\.? ?O\.?|Executive Order|Proclamation|Proc\.)(?: No\.?)? ?\d{1,2},?\d{3}"
ADDRESS = (
    r"https?://(?:(?:www\.)?federalregister\.gov/(?:documents/\d{4}/\d\d/\d\d/|d/|citation/)|(?:www\.)?govinfo\.gov/(?:link/(?:plaw|statute|fr)/|content/pkg/(?:PLAW-\d+publ|STATUTE-\d+/|FR-\d{4}-)|app/details/PLAW-\d+publ))[\w./%?=&#-]+"
)
_IN_ADDRESS = (
    ("document", rf"federalregister\.gov/(?:documents/\d{{4}}/\d\d/\d\d|d)/({NUMBER})(?![\w-])()"), ("document", rf"/pkg/FR-[\d-]+/(?:html|pdf)/({NUMBER})\.()"),
    ("citation", r"/citation/(\d+)-FR-(\d+)"), ("citation", r"/link/fr/(\d+)/(\d+)"), ("law", r"/link/plaw/(\d+)/public/(\d+)"), ("law", r"PLAW-(\d+)publ(\d+)"),
    ("statute", r"/link/statute/(\d+)/(\d+)"), ("statute", r"/STATUTE-(\d+)-Pg(\d+)"),
)

_PAGE = re.compile(r"\s*\[\[Page (?:\d+ STAT\. )?(\w+)\]\]\s*")
_RULE_LINE = re.compile(r"\s*[-=_]{20,}\s*")
_ROW = re.compile(r"\S {3,}\S|\.{4,}")
_MARGIN = re.compile("\ue000(\\d+)\ue001")
_NOT_IN_CFR = re.compile(r"^(?:Editorial )?Note: .{0,200}\bnot (?:be (?:codified|published)|appear) in the (?:Code of Federal Regulations|annual)", re.I)
_LABELS = (
    ("summary", "SUMMARY: the agency's own summary, not the rule", re.compile(r"SUMMARY: ?")),
    ("dates", "DATES", re.compile(r"(?:EFFECTIVE |COMPLIANCE |APPLICABILITY )?DATES?(?: AND TIMES?)?: ?")),
    ("contact", "Addresses and contact", re.compile(r"(?:ADDRESS(?:ES)?|FOR FURTHER INFORMATION(?:,? CONTACT)?): ?")),
    ("preamble", "SUPPLEMENTARY INFORMATION: the agency's explanation, not the rule", re.compile(r"SUPPLEMENTARY INFORMATION: ?")),
)
# How the words of a rule begin, surest first. When none is found, all counts as explanation: a warning too many, not one too few.
_RULE_BEGINS = (
    re.compile(r"List of Subjects\b"),
    re.compile(r"(?:For the reasons|Accordingly|Therefore|In consideration of|Under the authority)\b.*\b(?:as follows|(?:is|are) (?:further )?amended|(?:is|are) removed)\b[^.]*[.:]$", re.S),
    re.compile(r"PART \d+[a-z]?--[A-Z]"),
)
_COMPLY = re.compile(r"\b(?:applicab|appl(?:y|ies)\b|compl(?:y|iance)\b|mandatory)", re.I)
_CHANGES = re.compile(r"\b(?:correct\w*|delay\w*|postpon\w*|withdr\w+|stay(?:ed|s|ing)?|resci\w+|suspen\w+|remov\w+|repeal\w*|technical amendment|extension of)\b", re.I)
_STARTS = re.compile(
    r"\b(?:tak(?:e|es|ing) effect|(?:be|become) effective|shall apply (?:to|with respect to|only|for|in|on|beginning|as)|effective (?:on|as of|date)|enter into force|sunset|cease to (?:have effect|be effective))\b", re.I
)
_SECTION = re.compile(r"(?:SEC\.|SECTION|Sec\.|Section) (\d[\w-]*)\. ?")
_UNIT = re.compile(r"(DIVISION|TITLE) ([A-Z0-9]+)--")


# ---------------- which document ----------------


@dataclass(frozen=True)
class Asked:
    kind: str  # document, citation, order, proclamation, law or statute
    first: str  # its number, or the volume, or the Congress
    second: str = ""  # the page, or the number of the law


def named(text: str) -> Asked | None:
    """What a number, a citation or an address names. A bare number of two digits can be a law of the 1970s or a document of the 1990s."""
    said = " ".join(text.split()).replace("–", "-")
    if re.match(r"https?://", said):
        return next((Asked(kind, m[1].upper(), m[2]) for kind, form in _IN_ADDRESS if re.fullmatch(ADDRESS, said) and (m := re.search(form, said))), None)
    if re.fullmatch(CITATION, said, re.I):
        volume, page = re.findall(r"\d+", said.replace(",", ""))
        return Asked("citation", volume, page)
    if re.fullmatch(STATUTE, said, re.I):
        return Asked("statute", *re.findall(r"\d+", said))
    if re.fullmatch(LAW, said, re.I) or re.fullmatch(r"1\d\d-\d{1,4}", said):
        congress, number = re.findall(r"\d+", said)
        return Asked("law", congress, str(int(number)))
    if re.fullmatch(ORDER, said, re.I):
        return Asked("proclamation" if said[0] in "Pp" else "order", re.sub(r"\D", "", said))
    if own := re.fullmatch(rf"FR ?Doc\.?(?: No\.?:?)? ?({NUMBER})", said, re.I):
        return Asked("document", own[1].upper())
    if bare := re.fullmatch(r"(\d\d)-(\d{1,5})", said):
        if 94 <= int(bare[1]) and int(bare[2]) >= 1000:  # no Congress of that time passed so many
            return Asked("document", said)
        if 94 <= int(bare[1]):
            die(f'{said} can be two things: write "Pub. L. {said}" for the law, or "FR Doc. {said}" for the document of the Federal Register', EXIT_USAGE, tool=TOOL)
        return Asked("law", bare[1], str(int(bare[2]))) if int(bare[1]) > 9 else Asked("document", said)
    return Asked("document", said.upper()) if re.fullmatch(NUMBER, said, re.I) else None


def _get(url: str, params: Any = None) -> tuple[int, bytes, str, str]:
    status, body, address, retrieved = us._get(url, params)
    if urlsplit(address).hostname != urlsplit(url).hostname:
        die(f"{urlsplit(url).hostname} led to {address.partition('?')[0]}, which is not the document but a check for people or another site. Try again later, or ask the user to open the PDF on govinfo.gov", EXIT_UPSTREAM, tool=TOOL)
    return status, body, address, retrieved


def _ask(url: str, params: list[tuple[str, Any]]) -> dict[str, Any] | None:
    """An answer of the API. None: it knows no such document."""
    status, body, address, _ = _get(url, params)
    if status == 404:
        return None
    try:
        found = json.loads(body)
    except ValueError:
        found = None
    if status == 400 and isinstance(found, dict) and found.get("errors"):
        die(f"the Federal Register does not take this question: {json.dumps(found['errors'])}", EXIT_USAGE, tool=TOOL)
    if status != 200 or not isinstance(found, dict):
        die(f"the Federal Register gave no usable answer for {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return found


def _rows(url: str, params: list[tuple[str, Any]], fields: tuple[str, ...]) -> tuple[list[dict[str, Any]], int]:
    found = _ask(url, [*params, *(("fields[]", f) for f in fields)]) or {}
    rows, total = found.get("results", []), found.get("count")
    if not isinstance(total, int) or not isinstance(rows, list) or total and not rows or any(not isinstance(r, dict) or not r.get("document_number") for r in rows):
        die("the Federal Register answered in a form that cannot be read; try again later", EXIT_UPSTREAM, tool=TOOL)
    return rows, total


# ---------------- the words ----------------


@dataclass
class Para:
    indent: int
    text: str
    row: bool = False  # of a table: printed as it came
    ours: list[str] = field(default_factory=list)  # note lines behind it


def _words(text: str) -> str:
    """Printer's signs as people see them. A raised figure behind a letter or digit is written ^2; the number of a footnote is left out of the sentence."""
    text = re.sub(r"(?<=\w)\\(\d+)\\", r"^\1", text)
    text = text[:1] + re.sub(r" ?\\\d+\\", "", text[1:])
    text = re.sub(r"\bSec\.  (?=\d)", "§ ", re.sub(r"\bSec\. Sec\.  (?=\d)", "§§ ", text)).replace("``", "“").replace("''", "”").replace("`", "‘")
    return " ".join(text.split())


def paragraphs(page: bytes) -> list[Para]:
    """The paragraphs of a text file of the printing office: its lines are cut at 72 characters, and a line that goes on ends with a space or a hyphen."""
    raw = page.decode("utf-8", "replace")
    start, end = raw.find("<pre>"), raw.rfind("</pre>")
    if not 0 <= start < end:
        return []
    raw = re.sub(r'<a href="/cdn-cgi/l/email-protection.*?</a>', "[e-mail address: see the PDF]", raw[start + 5 : end], flags=re.S)
    raw = html.unescape(re.sub(r"</?(?:a|b|i|span|pre|html|head|body|title)\b[^>]*>", "", raw))
    raw = re.sub(r"[^\S\n]|[\x00-\x08\x0b-\x1f\x7f]", " ", raw)
    margin: list[str] = []

    def aside(m: re.Match[str]) -> str:
        margin.append(" ".join(m[1].split()))
        return f"\ue000{len(margin) - 1}\ue001"

    raw = re.sub(r"<<NOTE:(.*?)>>", aside, raw, flags=re.S)
    out: list[Para] = []
    held: Para | None = None
    closed, pages = False, []

    def close() -> None:
        nonlocal held
        if held is not None:
            asides = [f"{note('GPO margin')}{margin[int(n)]}" for n in _MARGIN.findall(held.text)]
            # A note can stand between a number and its full stop.
            text = re.sub(rf" ?{_MARGIN.pattern}(?: (?=\.))?", " ", held.text)
            held.text = re.sub(r"(?<=\d) (?=\. )", "", _words(text)) if asides else held.text.strip() if held.row else _words(text)
            held.ours = [*asides, *held.ours]
            out.append(held)
        held = None

    for line in raw.split("\n"):
        if m := _PAGE.fullmatch(line):
            pages.append(m[1])
            closed = True
            continue
        if not line.strip() or line == "0" or _RULE_LINE.fullmatch(line):  # a lone 0 is the printer's bullet before each instruction
            closed = True
            continue
        indent, row = len(line) - len(line.lstrip()), bool(_ROW.search(line)) and not line.lstrip().startswith(("Sec.", "\\"))
        text = line.lstrip()
        before = held.text if held is not None else ""
        cut = before.endswith(" ") or bool(re.search(r"[^\s-]-$", before))  # the line itself says that it goes on
        small = bool(re.match(r"[a-z(]", text)) and not re.match(r"\(?\w{1,5}[.)]", text) and not re.search(r"[.:;?!]$", before)
        # Over a page break the space at the end is mostly lost: a paragraph goes on when it has no end and the next line is no new one.
        across = bool(pages and held) and (bool(re.search(r"\S $", before)) or not re.search(r"[.:;?!”'\]]$", before.rstrip()) and (indent < held.indent >= 4 or bool(re.match(r"[a-z]", text))))
        if held is None or row or held.row or re.match(r"(?:SEC\.|SECTION) \d", text) or not (across if closed else cut or small):
            close()
            held = Para(indent, text, row)
            if pages and out:
                out[-1].ours += [f"{note('Fazan')}printed page {p} begins here" for p in pages]
        else:
            held.text = before + ("" if before.endswith((" ", "-")) else " ") + text
            held.ours += [f"{note('Fazan')}printed page {p} begins inside the words above" for p in pages]
        closed, pages = False, []
    close()
    return out


def _print(paras: list[Para]) -> str:
    out: list[str] = []
    for n, p in enumerate(paras):
        text = f" {p.text}" if p.text.startswith(("#", ">", "---")) else p.text  # no line of theirs may look like one of ours
        out += [text, *p.ours, *([] if p.row and n + 1 < len(paras) and paras[n + 1].row and not p.ours else [""])]
    return "\n".join(out).rstrip()


Part = tuple[str, str, list[Para]]  # its name, what it is, its words


def parts_of(paras: list[Para], kind: str) -> tuple[list[Part], bool]:
    """(the parts of a document, whether the words of a rule were found in it). Only the last part of a rule is the rule: before it the agency explains."""
    if kind not in ("Rule", "Proposed Rule"):
        return [("text", "Text", paras)], False
    out: list[Part] = [("head", "Heading", [])]
    for p in paras:
        if out[-1][0] != "preamble" and (label := next(((name, told) for name, told, form in _LABELS if form.match(p.text)), None)) and label[0] != out[-1][0]:
            out.append((*label, []))
        out[-1][2].append(p)
    if out[-1][0] != "preamble":  # a correction, or a text without the usual headings
        return ([("text", "Text", paras)] if len(out) == 1 else out), False
    inside = out[-1][2]
    at = next((n for form in _RULE_BEGINS for n, p in enumerate(inside) if n and form.match(p.text)), None)
    if at is None:
        return out, False
    rule = inside[at:]
    del inside[at:]
    named_rule = "Text of the rule: the words that change the Code of Federal Regulations" if kind == "Rule" else "Proposed text: the words that the agency proposes, which are not law"
    left = next((n for n, p in enumerate(rule) if _NOT_IN_CFR.match(p.text)), len(rule))
    out.append(("rule", named_rule, rule[:left]))
    if rule[left:]:
        out.append(("appendix", "Appendix of the document that is not part of the rule: the agency's explanation", rule[left:]))
    return out, True


# ---------------- the Federal Register ----------------


def _day(value: Any) -> str:
    return str(value) if value else "not given"


def _told(r: dict[str, Any], why: str) -> str:
    return f"{r['citation'] or r['document_number']} ({r['publication_date']}), {r['type']}{', ' + ' '.join(r['action'].split()).rstrip('.') if r.get('action') else ''}: {' '.join(r['title'].split())[:200]} [{why}]"


def _later(d: dict[str, Any]) -> tuple[list[dict[str, Any]], int, list[str]]:
    """(later documents that touch this one, how many more only change the same part, what was not looked up)."""
    since, own = d["publication_date"], d["document_number"]
    found: dict[str, dict[str, Any]] = {}
    gaps: list[str] = []

    def keep(r: dict[str, Any], why: str) -> None:
        if r["document_number"] != own and r["publication_date"] >= since:
            r = found.setdefault(r["document_number"], {**r, "why": []})
            r["why"].append(why)

    names = " | ".join(f'"{n}"' for n in (d["citation"], own, *(f"Executive Order {n}" for n in [d.get("executive_order_number")] if n)) if n)
    order: list[tuple[str, Any]] = [("conditions[publication_date][gte]", since), ("order", "newest"), ("per_page", 100)]
    rows, total = _rows(us.REGISTER, [("conditions[term]", names), *order], ROW)
    if total > len(rows):
        gaps.append(f"{total} later documents name this one, and only the newest {len(rows)} were read")
    for r in rows:
        keep(r, "names this document")
    for rin in (d["regulation_id_numbers"] or [])[:1]:
        for r in _rows(us.REGISTER, [("conditions[regulation_id_number]", rin), *order], ROW)[0]:
            keep(r, f"same rulemaking, RIN {rin}")
    parts = list(dict.fromkeys((str(c["title"]), str(c["part"])) for c in d["cfr_references"] or [] if c.get("title") and c.get("part"))) if d["type"] in ("Rule", "Proposed Rule") else []
    if len(parts) > MAX_PARTS:
        gaps.append(f"this document names {len(parts)} parts of the CFR, and later rules were looked up for the first {MAX_PARTS} only")
    for title, part in parts[:MAX_PARTS]:
        documents, unread = us._documents(us.Place(title, part), since.replace("-", ""))
        gaps += unread
        for x in documents:
            keep(
                {"document_number": x.number, "title": x.title, "type": "Rule", "action": x.action, "citation": x.cite, "publication_date": _law._iso_date(x.published), "abstract": x.abstract, "effective_on": x.effective and _law._iso_date(x.effective), "html_url": x.url},
                f"changes {title} CFR part {part}",
            )
    about = lambda r: f"{r['title']} {r.get('action') or ''} {r.get('abstract') or ''}"  # noqa: E731
    for r in found.values():
        if us._COURT.search(about(r)):
            r["why"].append("SPEAKS OF A COURT")
    touching = [r for r in found.values() if any(not w.startswith("changes ") for w in r["why"]) or _CHANGES.search(f"{r['title']} {r.get('action') or ''}")]
    order_of = {"Rule": 0, "Presidential Document": 1, "Proposed Rule": 2}
    touching.sort(key=lambda r: r["publication_date"], reverse=True)
    touching.sort(key=lambda r: ("SPEAKS OF A COURT" not in r["why"], order_of.get(r["type"], 3)))
    return touching, len(found) - len(touching), gaps


def _before_1994(what: str, where: str) -> None:
    die(f"{what} is older than the text of the Federal Register, which begins in 1994. {where}", EXIT_UPSTREAM, tool=TOOL)


def _document(asked: Asked) -> dict[str, Any]:
    """The one document with this number, citation or number of an order."""
    if asked.kind == "document":
        found = _ask(f"{DOCUMENTS}/{asked.first}.json", [("fields[]", f) for f in FIELDS])
        if found is None:
            die(f"the Federal Register has no document {asked.first} since 1994. One that is filed and not published yet is on https://{REGISTER_HOST}/public-inspection/current, which a person can open", EXIT_NOT_FOUND, tool=TOOL)
        if found.get("document_number") != asked.first:
            die(f"the Federal Register gave another document than {asked.first}; try again later", EXIT_UPSTREAM, tool=TOOL)
        return found
    if asked.kind == "citation":
        said = f"{asked.first} FR {asked.second}"
        if int(asked.first) < FIRST_VOLUME:
            _before_1994(said, f"The user can open the PDF of that page: {LINK}fr/{asked.first}/{asked.second}")
        rows = _rows(f"{DOCUMENTS}/{said.replace(' ', '%20')}.json", [], FIELDS)[0]
    else:
        order = asked.kind == "order"
        said = f"{'Executive Order' if order else 'Proclamation'} {asked.first}"
        if order and int(asked.first) < FIRST_ORDER:
            _before_1994(said, "The user can find it in https://www.archives.gov/federal-register/codification or by its page in the printed Federal Register")
        rows = _rows(us.REGISTER, [("conditions[type][]", "PRESDOCU"), ("conditions[presidential_document_type][]", "executive_order" if order else "proclamation"), ("conditions[term]", asked.first), ("per_page", 100)], FIELDS)[0]
        rows = [r for r in rows if str(r.get("executive_order_number" if order else "proclamation_number")) == asked.first]  # the word finds the order that revoked it too
    if not rows:
        die(f"the Federal Register has no document for {said} in its texts since 1994", EXIT_NOT_FOUND, tool=TOOL)
    if len(rows) > 1:
        for r in rows:
            _show(r)
        die(f"{len(rows)} documents stand on {said}: choose one of those listed, and ask with its number", EXIT_USAGE, tool=TOOL)
    return rows[0]


def _show(r: dict[str, Any]) -> None:
    emit(
        dict(id=r["document_number"], title=" ".join(r["title"].split()), type=r["type"], action=r.get("action"), citation=r["citation"], publication_date=r["publication_date"], effective_date=r.get("effective_on"),
             citation_url=r["html_url"], fetch=f"fazan law us-docs text {r['document_number']}")
    )


def _published(d: dict[str, Any], out: str) -> None:
    """Save one document of the Federal Register."""
    number, kind, title = d["document_number"], d["type"], " ".join(d["title"].split())
    if not d.get("raw_text_url"):
        die(f"the Federal Register has no text of {number}. The user can open {d.get('pdf_url') or d['html_url']}", EXIT_UPSTREAM, tool=TOOL)
    status, body, address, retrieved = _get(d["raw_text_url"])
    paras = paragraphs(body) if status == 200 else []
    whole = "\n".join(p.text for p in paras)
    if not paras or not re.search(rf"\[FR Doc No: {re.escape(number)}\]", whole):
        die(f"the Federal Register gave no text that names itself {number} at {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    filed = re.search(rf"\[FR Doc\. {re.escape(number)}\s+Filed ([^\]]+)\]", whole)
    parts, has_rule = parts_of(paras, kind)
    if d["type"] == "Presidential Document" and (n := d.get("executive_order_number") or d.get("proclamation_number")):
        title = f"{'Executive Order' if d.get('executive_order_number') else 'Proclamation'} {n}: {title}"

    fate = " ".join((d.get("disposition_notes") or "").split())
    ended = bool(re.search(r"\b(?:Revoked|Superseded|Rescinded|Terminated)(?! in part)\b[^;:]{0,20}\bby\b", fate, re.I))
    first, gaps = [], []
    if ended:
        first.append(f"REVOKED. The Federal Register notes on it: {fate}")
    elif fate:
        first.append(f"the Federal Register notes on it: {fate}")
    if kind == "Proposed Rule":
        first.append("this is a PROPOSED rule. It is not law and binds nobody: look for the final rule among the later documents, or for a withdrawal")
    elif kind == "Notice":
        first.append("this is a NOTICE, not a rule. It does not change the Code of Federal Regulations: what it binds depends on the act it rests on")
    elif kind not in ("Rule", "Presidential Document"):
        first.append(f"the Federal Register calls this {kind!r}: it is not a rule")
    starts = d.get("effective_on")
    if starts and starts.replace("-", "") > _law._today8():
        first.append(f"NOT IN EFFECT YET: its effective date is {starts}")
    dates = " ".join((d.get("dates") or "").split())
    others = [_law._iso_date(x) for x in us.us_dates(dates) if _law._iso_date(x) != starts]
    if starts and others:
        first.append(f"the DATES name more days than the effective date ({', '.join(others)}): read them for the provision you quote")
    if of := d.get("correction_of"):
        first.append(f"this corrects another document, {of.rpartition('/')[2]}: read both")
    if fixes := [url.rpartition("/")[2] for url in d.get("corrections") or []]:
        gaps.append(f"this document was corrected by {', '.join(fixes)}, and the text here does not hold the correction: read it with `fazan law us-docs text {fixes[0]}`")
    if kind == "Rule" and not has_rule:
        gaps.append("no words that change the Code of Federal Regulations were found in it, so nothing here is marked as the text of a rule: an interpretive rule only explains, and a correction changes another document")
    if not filed:
        gaps.append("the line that ends every document is missing, so the text may be cut: compare it with the PDF")
    if re.search(r"\[GRAPHIC\]|\[TIFF OMITTED\]|GRAPHIC\(S\) NOT AVAILABLE", whole):
        gaps.append("pictures, formulas or tables printed as pictures are missing from this text: see the PDF")
    later, others_on_part, unread = _later(d)
    gaps += [*unread, *([COURTS] if kind in ("Rule", "Presidential Document") else [])]
    if spoken := [r for r in later if "SPEAKS OF A COURT" in r["why"]]:
        gaps.insert(0, f"a later document speaks of a court, and may carry out a ruling on this one: read {'; '.join(_told(r, ', '.join(r['why'])) for r in spoken[:3])}")
    listed = [_told(r, ", ".join(r["why"])) for r in later[:MAX_TOLD]]
    found = [f"- **Later document:** {x}. `fazan law us-docs text {r['document_number']}`" for x, r in zip(listed, later)]
    if more := len(later) - len(listed):
        found.append(f"- **Later documents, not listed:** {more} more that name this one or correct, delay or remove something")
    if others_on_part:
        found.append(f"- **Later rules on the same part of the CFR, not listed:** {others_on_part}")
    if not later:
        found.append("- **Later documents:** none found that name this one, belong to the same rulemaking, or correct, delay or withdraw something in the same part of the CFR")

    for told in (*first, *gaps, *(f"later document: {x}" for x in listed)):
        info(f"WARNING: {number}: {told}", tool=TOOL)
    comply = " ".join(s for s in re.split(r"(?<=[.;]) (?=[A-Z])", dates) if _COMPLY.search(s)) if starts or others else ""
    page = d.get("pdf_url") or d["html_url"]
    head = [
        f"# {'[REVOKED] ' if ended else ''}{title}", "",
        *(f"- **WARNING:** {x}" for x in first),
        f"- **Document:** {number}, {d['citation'] or 'no citation given'}; {kind}{f', {d['subtype']}' if d.get('subtype') else ''}{f'; {d['action']}' if d.get('action') else ''}",
        f"- **Agency:** {'; '.join(a.get('name') or a.get('raw_name') or '' for a in d.get('agencies') or []) or 'not given'}",
        f"- **Published:** {_day(d['publication_date'])}", f"- **Effective date:** {_day(starts)}", f"- **Days to apply or comply, from the DATES:** {comply or 'not given'}", f"- **Signed:** {_day(d.get('signing_date'))}",
        f"- **Filed for public inspection:** {' '.join(filed[1].split()) if filed else 'not given'}", *([f"- **Comments close:** {d['comments_close_on']}"] if d.get("comments_close_on") else []), f"- **DATES as printed:** {dates or 'not given'}",
        f"- **Citation URL:** {page}", f"- **Source:** {REGISTER_CREDIT}", *(f"- **WARNING:** {g}" for g in gaps), *found, "", "---", "",
    ]
    write_artifact(
        out, safe_filename(f"US_FR_{number}.md"), "\n".join(head) + "\n\n".join(f"{heading(f'{name} — {told}', [])}\n\n{_print(words)}" for name, told, words in parts if words) + "\n",
        kind="document", source_url=address, retrieved_at=retrieved, source_bytes=body, citation_url=page, version_or_as_of=d["publication_date"].replace("-", ""),
        extra={
            "id": number, "jurisdiction": "us", "official": True, "title": title, "identity": "confirmed", "publication": kind.lower(), "citation": d["citation"], "publication_date": d["publication_date"], "effective_date": starts,
            "signing_date": d.get("signing_date"), "revoked": fate if ended else None, "later_documents": [r["document_number"] for r in later], "gaps": gaps, "credit": REGISTER_CREDIT,
        },
    )


# ---------------- public laws ----------------


def sections(paras: list[Para]) -> list[tuple[str, str, str, list[Para]]]:
    """(number, title, the division and title of the act it stands in, its words) of each section; first, with no number, what stands before them.
    The table of contents writes "Sec. 5." at the edge, a heading "SEC. 5.", and an old act "Sec. 5." at the head of the words themselves."""
    def opens(p: Para) -> re.Match[str] | None:
        return _SECTION.match(p.text) if not p.row and (p.text.startswith("SEC") or p.indent == 4) else None

    listing = False  # read backwards: a title belongs to the table of contents when a line of the table follows it
    real: set[int] = set()
    for n in reversed(range(len(paras))):
        if opens(paras[n]):
            listing = False
        elif not paras[n].indent and re.match(r"Sec\. \d", paras[n].text):
            listing = True
        elif not listing and _UNIT.match(paras[n].text):
            real.add(n)
    out: list[tuple[str, str, str, list[Para]]] = [("", "", "", [])]
    division = title = ""
    for n, p in enumerate(paras):
        if n in real:
            unit = _UNIT.match(p.text)
            division, title = (f"Division {unit[2]}", "") if unit[1] == "DIVISION" else (division, f"Title {unit[2]}")
        place = ", ".join(filter(None, (division, title)))
        if p.text.startswith("LEGISLATIVE HISTORY--"):
            out.append(("", "Legislative history, not a part of the act", "", [p]))
        elif (m := opens(p)) and (m[1], place) != (out[-1][0], out[-1][2]):  # a table repeats the heading of its section
            headed = p.text.startswith("SEC") and not re.search(r"[a-z]{3}", p.text)
            out.append((m[1], p.text[m.end() :] if headed else "", place, [Para(p.indent, "", ours=p.ours)] if headed and p.ours else [] if headed else [p]))
        else:
            out[-1][3].append(p)
    return out


def _law_text(asked: Asked, section: str | None, out: str) -> None:
    congress, number = asked.first, asked.second
    name = f"Pub. L. {congress}-{number}"
    if int(congress) < FIRST_CONGRESS:
        die(f'govinfo.gov has the texts of public laws from the {FIRST_CONGRESS}th Congress (1995) on, and {name} is older. Give its page in the Statutes at Large, such as "78 Stat. 241": the notes of the US Code name it', EXIT_UPSTREAM, tool=TOOL)
    package = f"PLAW-{congress}publ{number}"
    status, body, address, retrieved = _get(f"{LINK}plaw/{congress}/public/{number}?link-type=html")
    if status == 400 and b"Govinfo Link Service Error" in body:
        die(f"govinfo.gov has no {name}. There is none with this number, or it is too new to be there", EXIT_NOT_FOUND, tool=TOOL)
    paras = paragraphs(body) if status == 200 and package in address else []
    if not paras or not any(re.fullmatch(rf"\[{congress}\w\w Congress Public Law {number}\]", p.text) for p in paras[:5]):
        die(f"govinfo.gov gave no text that names itself {name} at {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    signed = next((days[0] for p in reversed(paras) if p.text.startswith("Approved ") and (days := us.us_dates(p.text))), "")
    printed = next((days[0] for p in paras[:40] for line in p.ours if (days := us.us_dates(line))), "")
    day, gaps = signed or printed, [AS_PASSED]
    if signed and printed and signed != printed:
        gaps.append(f"the text gives two days for this law, {_law._iso_date(printed)} and {_law._iso_date(signed)}: look at the PDF")
    if not any(p.text == "<all>" for p in paras[-3:]):
        gaps.append("the mark that ends every law is missing, so the text may be cut: compare it with the PDF")
    found = sections(paras)
    chosen = found
    if section:
        wanted = re.sub(r"^(?:sections?|sec\.|§+)\s*", "", section.strip(), flags=re.I)
        chosen = [s for s in found if s[0].lower() == wanted.lower()]
        if not chosen:
            die(f"{name} has no section {wanted}. It has {len([s for s in found if s[0]])}: {', '.join(dict.fromkeys(s[0] for s in found if s[0]))[:600]}", EXIT_NOT_FOUND, tool=TOOL)
        if len(chosen) > 1:
            gaps.append(f"{len(chosen)} sections of this law have the number {wanted} ({'; '.join(s[2] or 'no division' for s in chosen)}): name the division")
    # The words an act puts into another one stand in quotation marks, and can have a start of their own: the act's own words come first.
    starts = [(s[0], " ".join(sorted((x.text for x in s[3] if _STARTS.search(x.text)), key=lambda t: t.startswith("“")))) for s in chosen]
    starts = [(n, words) for n, words in starts if n and words]
    told = "; ".join(f"section {n}: {words[:500]}" for n, words in starts[:3]) if section else ", ".join(dict.fromkeys(n for n, _ in starts[:80]))
    rest = "" if section or len(starts) <= 80 else f" and {len(starts) - 80} more"
    when = f"{told}{rest}" if starts else "no words on a start were found here" + (": look at the other sections too, such as one named EFFECTIVE DATE" if section else "")
    cited = " ".join(m[1].decode().split()) if (m := re.search(rb"\[\[Page (\d+ STAT\. \d+)\]\]", body[:20000])) else ""
    title = " ".join(next((x.text for x in paras[:40] if re.match(r"(?:To|Making|An Act (?:to|To)|Joint resolution|Providing)\b", x.text)), "").split())
    page = f"https://{GPO_HOST}/content/pkg/{package}/pdf/{package}.pdf"
    for g in (*gaps, f"when it starts: {when[:400]}"):
        info(f"WARNING: {name}: {g}", tool=TOOL)
    head = [
        f"# {name}{f', section {chosen[0][0]}' if section else ''}{f': {title[:300]}' if title else ''}", "", f"- **WARNING:** {gaps[0]}",
        f"- **Law:** {name}{f', {cited}' if cited else ''}", f"- **Became law on:** {_law._iso_date(day) if day else 'not given'}", f"- **{'What it says of its start' if section else 'Sections that speak of a start or of cases they apply to'}:** {when}",
        f"- **Citation URL:** {page}", f"- **Source:** {GPO_CREDIT}", *(f"- **WARNING:** {g}" for g in gaps[1:]), "", "---", "",
    ]
    seen: dict[str, int] = {}
    blocks = []
    for n, headed, where, words in chosen:
        seen[n] = seen.get(n, 0) + 1
        block = (f"s{n}" + (f"-{seen[n]}" if seen[n] > 1 else "")) if n else "history" if headed else "opening"
        label = f"Section {n}{f': {headed}' if headed else ''}{f' ({where})' if where else ''}" if n else headed or "Before the sections"
        blocks.append(f"{heading(f'{block} — {label}', [])}\n\n{_print(words)}".rstrip())
    write_artifact(
        out, safe_filename(f"US_PL_{congress}-{number}{f'_s{chosen[0][0]}' if section else ''}.md"), "\n".join(head) + "\n\n".join(blocks) + "\n",
        kind="document", source_url=address, retrieved_at=retrieved, source_bytes=body, citation_url=page, version_or_as_of=day or None,
        extra={
            "id": name, "jurisdiction": "us", "official": True, "title": title or name, "identity": "confirmed", "publication": "public law", "citation": cited or None, "law_date": _law._iso_date(day) if day else None,
            "section": chosen[0][0] if section else None, "gaps": gaps, "credit": GPO_CREDIT,
        },
    )


def _statute(asked: Asked, out: str) -> None:
    """The act that a page of the Statutes at Large belongs to: the PDF, and the words in it."""
    volume, page = asked.first, asked.second
    name = f"{volume} Stat. {page}"
    status, body, address, retrieved = _get(f"{LINK}statute/{volume}/{page}")
    if status == 400 and b"Govinfo Link Service Error" in body:
        die(f"govinfo.gov finds nothing for {name}. That does not show that there is no such page: it may not be in its collection", EXIT_NOT_FOUND, tool=TOOL)
    begins = re.search(rf"/STATUTE-{volume}-Pg(\d+)", address)
    if status != 200 or not body.lstrip().startswith(b"%PDF") or not begins:
        die(f"govinfo.gov gave no PDF for {name} at {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    text, scan = _law.pdf_text(body, marks=True), int(volume) <= LAST_SCAN
    head = text[:3000]
    law = re.search(r"public law (\d{2,3})[-–—](\d{1,4})\b", head, re.I)
    day = next(iter(us.us_dates(re.sub(r"\b([A-Z][A-Z]+)\b", lambda m: m[0].capitalize(), " ".join(head[:400].split())))), "")
    identity = "confirmed" if re.search(rf"\b{volume} STAT\. ?(?:{begins[1]}\b|\])", head, re.I) else "unconfirmed"
    gaps = [AS_PASSED, *([SCAN] if scan else []), "another act can begin on the same page: look whether this is the one you mean"]
    if begins[1] != page:
        gaps.append(f"the act begins on page {begins[1]}, and page {page} is inside it")
    if law and int(law[1]) >= FIRST_CONGRESS:
        gaps.append(f'a cleaner text is there: `fazan law us-docs text "Pub. L. {law[1]}-{law[2]}"`')
    for g in gaps:
        info(f"WARNING: {name}: {g}", tool=TOOL)
    _law._warn_identity(identity, name)
    _law.save_document(
        out, safe_filename(f"US_STAT_{volume}_{begins[1]}"), ".pdf", body, text, kind="document", title=f"{f'Pub. L. {law[1]}-{law[2]}, ' if law else ''}{volume} Stat. {begins[1]}",
        fields={
            "id": f"{volume} Stat. {begins[1]}", "jurisdiction": "us", "official": True, "identity": identity, "publication": "statutes at large", "law_date": _law._iso_date(day) if day else "not given", "version_or_as_of": day or None,
            "gaps": gaps, "credit": GPO_CREDIT,
        },
        source_url=address.partition("#")[0], retrieved_at=retrieved, citation_url=address.partition("#")[0],
    )


# ---------------- commands ----------------


def cmd_search(a: argparse.Namespace) -> None:
    frm, to = (_law._check_date8(d, flag) for d, flag in ((a.frm, "--from"), (a.to, "--to")))
    if not 1 <= a.limit <= 100:
        die("--limit goes from 1 to 100: read single documents, never the whole list", EXIT_USAGE, tool=TOOL)
    if frm and to and frm > to:
        die("--from is later than --to", EXIT_USAGE, tool=TOOL)
    if to and to < FIRST_DAY:
        _before_1994("That time", f'Earlier issues are PDFs without a search here: a person can look in https://{GPO_HOST}/app/collection/fr, or give the page, such as "41 FR 5000"')
    part = re.fullmatch(r"(?:us/)?(\d{1,2})(?:/| C\.?F\.?R\.? (?:part )?)(\d+[a-z]?(?:-\d+)*)", a.part.strip(), re.I) if a.part else None
    if a.part and not part:
        die(f"{a.part!r} is not a part of the CFR: write 29/541", EXIT_USAGE, tool=TOOL)
    words = a.query.strip()
    if not (words or frm or to or part):
        die("give words, days with --from and --to, or a part with --part", EXIT_USAGE, tool=TOOL)
    asked = [
        *([("conditions[term]", words)] if words else []), *([("conditions[type][]", TYPES[a.type])] if a.type else []), *([("conditions[agencies][]", a.agency)] if a.agency else []),
        *([("conditions[publication_date][gte]", _law._iso_date(frm))] if frm else []), *([("conditions[publication_date][lte]", _law._iso_date(to))] if to else []),
        *([("conditions[cfr][title]", part[1]), ("conditions[cfr][part]", part[2])] if part else []),
    ]
    rows, total = _rows(us.REGISTER, [*asked, ("order", "relevance" if words else "newest"), ("per_page", a.limit)], ROW)
    if not rows:
        die("the Federal Register has no document for this search since 1994. Public laws are not searched here: read them by number", EXIT_NOT_FOUND, tool=TOOL)
    info(f"{total if total < 10000 else 'over 10000'} documents found, {len(rows)} shown. The days are those of publication. Public laws are not searched here", tool=TOOL)
    for r in rows:
        _show(r)


def cmd_text(a: argparse.Namespace) -> None:
    asked = named(a.id)
    if asked is None:
        die(f'{a.id!r} is not a number this command knows: use 2024-08038, "89 FR 32842", "EO 14067", "Pub. L. 116-283", "78 Stat. 241", or an address on federalregister.gov or govinfo.gov', EXIT_USAGE, tool=TOOL)
    if a.section and asked.kind != "law":
        die("--section is for public laws only", EXIT_USAGE, tool=TOOL)
    if asked.kind == "law":
        _law_text(asked, a.section, a.out)
    elif asked.kind == "statute":
        _statute(asked, a.out)
    else:
        _published(_document(asked), a.out)


def add_parser(top: Any) -> None:
    docs = top.add_parser("us-docs", help="US federal documents as published: Federal Register (rules, proposed rules, notices, orders of the president) and public laws as passed; not today's law").add_subparsers(dest="cmd", required=True)
    p = docs.add_parser("search", help="Search the Federal Register since 1994 by words, day of publication, kind, agency or part of the CFR; public laws are read by number")
    p.add_argument("query", nargs="?", default="", help='Words, or "a phrase"; optional with --from, --to or --part')
    p.add_argument("--type", choices=list(TYPES), help="proposed = proposed rules, presidential = executive orders, proclamations and memoranda; default: all")
    p.add_argument("--from", dest="frm", help="Published on or after YYYYMMDD; give one day twice for that day alone")
    p.add_argument("--to", help="Published on or before YYYYMMDD")
    p.add_argument("--part", help="Part of the Code of Federal Regulations that it names, such as 29/541")
    p.add_argument("--agency", help="Agency as the Federal Register writes it in its addresses, such as labor-department")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(fn=cmd_search)
    p = docs.add_parser("text", help="Download one document, with its days and the later documents that touch it, or one public law as passed")
    p.add_argument("id", help='Document number (2024-08038), "89 FR 32842", "EO 14067", "Proclamation 9844", "Pub. L. 116-283", "78 Stat. 241", or an address on federalregister.gov or govinfo.gov')
    p.add_argument("--section", help="Only this section of a public law")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
