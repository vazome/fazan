"""UK tribunal decisions and CMA cases on GOV.UK: a search and one decision, through its content API and its search API.
GOV.UK documents both, but may change the search without notice.

Registered as `fazan law uk-tribunals ...` by fazan/law.py. The words saved are those of the official PDF. GOV.UK also holds a plain
copy of many decisions for its own search, and summaries by its editors: neither is ever saved as the decision. Find Case Law
(caselaw.nationalarchives.gov.uk) refuses AI agents, so nothing here asks it anything.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import re
from typing import Any

from fazan import _law, passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, parse_json, safe_filename
from fazan._law import FRESH_S, pdf_text, save_document

TOOL = "law"
ROOT = "https://www.gov.uk"
FIND_CASE_LAW = "https://caselaw.nationalarchives.gov.uk"
DAY = "tribunal_decision_decision_date"
_ASSETS = re.compile(r"https://assets\.(?:publishing\.service|digital\.cabinet-office)\.gov\.uk/\S+")


@dataclass(frozen=True)
class Kind:
    document_type: str  # as the search of GOV.UK calls it
    folder: str  # of its addresses
    court: str  # as GOV.UK calls it: the oldest decisions are by the predecessors of today's chambers


KINDS = {
    "employment": Kind("employment_tribunal_decision", "employment-tribunal-decisions", "Employment Tribunal"),
    "employment-appeal": Kind("employment_appeal_tribunal_decision", "employment-appeal-tribunal-decisions", "Employment Appeal Tribunal"),
    "administrative-appeals": Kind("utaac_decision", "administrative-appeals-tribunal-decisions", "Upper Tribunal (Administrative Appeals Chamber)"),
    "tax": Kind("tax_tribunal_decision", "tax-and-chancery-tribunal-decisions", "Tax and Chancery Tribunal"),
    "asylum-support": Kind("asylum_support_decision", "asylum-support-tribunal-decisions", "Asylum Support Tribunal"),
    "property": Kind("residential_property_tribunal_decision", "residential-property-tribunal-decisions", "Residential Property Tribunal"),
    "cma": Kind("cma_case", "cma-cases", "Competition and Markets Authority"),
}
_BY_TYPE = {k.document_type: k for k in KINDS.values()}
ADDRESS = rf"/(?:{'|'.join(k.folder for k in KINDS.values())})/[\w.-]+"
_NEUTRAL = re.compile(r"\[?\b((?:19|20)\d\d)\]?\s*(UKUT|EAT)\s*0*(\d{1,5})\b(?:\s*\(?(AAC|TCC|IAC|LC)\b\)?)?", re.I)
# Case numbers as the titles write them, the most particular first.
_CASE = re.compile(
    r"\b(?:(?:UK)?EAT(?:PA)?S?/\d{4}/\d\d(?:/\w{2,4}\b)?|AS/\d\d/\d\d/\d{4,6}|[A-Z]{3}/\d\d[A-Z]{2}/[A-Z0-9]{3}/\d{4}/\d{4}"
    r"|UA-\d{4}-(?:[A-Z]{2,3}-)?\d{6}-[A-Z]{1,5}|(?:S/)?\d{5,7}/\d{4}|[A-Z]{1,6}/\d{1,4}/\d{4})\b"
)
_NUMBER = re.compile(r"(?=.*\d)[A-Z0-9]+(?:[/-][A-Z0-9]+){1,5}", re.I)
# The Upper Tribunal prints a summary that says itself that it is no part of the decision.
_SUMMARY = re.compile(r"^[ \t]*SUMMARY\b[^\n]*\n(?:(?!^[ \t]*(?:REASONS FOR )?DECISION[ \t]*$).)*?not\s+form\s+part\s+of\s+the\s+(?:decision|judgment)\b[^\n]*", re.M | re.S)
# The day a decision gives itself, in its first lines. After "On appeal from:" stands the day of the decision appealed against.
_OWN_DAY = re.compile(rf"\b(?:(?:judgment|decision) date|date of (?:the )?(?:judgment|decision)|judgment (?:given|handed down)(?: on)?)\s*:?\s*(?:\w+day,? )?({_law.DAY})", re.I)
_SUMMARY_NOTE = passages.note("Upper Tribunal summary")

Neutral = tuple[str, str, int, str]  # year, UKUT or EAT, number, chamber or ""


def _neutrals(text: str) -> list[Neutral]:
    return [(m[1], m[2].upper(), int(m[3]), (m[4] or "").upper()) for m in _NEUTRAL.finditer(text)]


def _same(a: Neutral, b: Neutral) -> bool:
    return a[:3] == b[:3] and (a[3] == b[3] or not a[3] or not b[3])


def _names(number: str, text: str, *, own: bool = False) -> bool:
    """Whether a text carries this citation or case number. own: the text is the head of a decision, whose first citation is its own."""
    if asked := _NEUTRAL.fullmatch(number):
        found = _neutrals(text)
        return any(_same(_neutrals(asked[0])[0], n) for n in (found[:1] if own else found))
    # "6040026/2025" is printed as "6040026/25" too.
    short = re.fullmatch(r"(\d{5,7}/)20(\d\d)", number)
    form = rf"{short[1]}(?:20)?{short[2]}" if short else re.escape(number)
    return bool(re.search(rf"(?<!\w){form}(?!\w)", text, re.I))


def _get(url: str, params: Any = None, accept: str = "application/json") -> tuple[int, bytes, dict[str, str], str]:
    return cached_get(url, params=params, headers={"Accept": accept}, timeout=90.0, ttl_s=FRESH_S, min_interval_s=1.0, tool=TOOL)


def _ask(kinds: list[Kind], words: str, limit: int, frm: str | None = None, to: str | None = None) -> tuple[list[dict[str, Any]], int]:
    params = [("filter_document_type[]", k.document_type) for k in kinds] + [("fields", f"title,link,{DAY},opened_date,closed_date"), ("count", str(limit))]
    if words:
        params.append(("q", words))
    else:
        params.append(("order", f"-{DAY}"))
    if days := ",".join(f"{name}:{_law._iso_date(d)}" for name, d in (("from", frm), ("to", to)) if d):
        params.append((f"filter_{DAY}", days))
    status, body, _, url = _get(f"{ROOT}/api/search.json", params)
    if status != 200:
        die(f"the search of GOV.UK answered HTTP {status}: {url}", EXIT_UPSTREAM, tool=TOOL)
    answer = parse_json(body, "the search of GOV.UK", tool=TOOL)
    rows, total = (answer.get("results"), answer.get("total")) if isinstance(answer, dict) else (None, None)
    if not isinstance(rows, list) or not isinstance(total, int):
        die("the search of GOV.UK answered with something that is not a result list", EXIT_UPSTREAM, tool=TOOL)
    return [r for r in rows if r.get("document_type") in _BY_TYPE and re.fullmatch(ADDRESS, r.get("link") or "")], total


def _number_in(title: str) -> str | None:
    """The number a title gives, as people cite it."""
    if found := _NEUTRAL.search(title):
        chamber = f" ({found[4].upper()})" if found[4] else ""
        digits = re.search(r"(\d+)\b(?:\s*\(?[A-Z]+\)?)?$", found[0], re.I)
        return f"[{found[1]}] {found[2].upper()} {digits[1] if digits else found[3]}{chamber}"
    found = _CASE.search(title)
    return found[0] if found else None


def _show(r: dict[str, Any]) -> None:
    kind = _BY_TYPE[r["document_type"]]
    dates = {"decision_date": r.get(DAY)} if kind is not KINDS["cma"] else {"opened": r.get("opened_date"), "closed": r.get("closed_date")}
    emit(dict(id=_number_in(r["title"]) or r["link"], title=" ".join(r["title"].split()), court=kind.court, **dates, citation_url=ROOT + r["link"], fetch=f"fazan law uk-tribunals text {r['link']}"))


def cmd_search(a: argparse.Namespace) -> None:
    frm, to = (_law._check_date8(d, flag) for d, flag in ((a.frm, "--from"), (a.to, "--to")))
    words = a.query.strip()
    if a.limit < 1 or a.limit > 100:
        die("--limit goes from 1 to 100: read single decisions, never the whole list", EXIT_USAGE, tool=TOOL)
    if frm and to and frm > to:
        die("--from is later than --to", EXIT_USAGE, tool=TOOL)
    if a.kind == "cma" and (frm or to):
        die("GOV.UK gives no date of decision for a CMA case: search without --from and --to, and read the dates in the results", EXIT_USAGE, tool=TOOL)
    if not words and not (frm or to):
        die("give words, or days with --from and --to", EXIT_USAGE, tool=TOOL)
    dated = bool(frm or to or not words)
    kinds = [KINDS[a.kind]] if a.kind else [k for name, k in KINDS.items() if not (dated and name == "cma")]
    rows, total = _ask(kinds, words, a.limit, frm, to)
    if not total:
        die(f"GOV.UK has nothing for this search. That does not show that no decision exists: it has few from before 2015, and a person can also search {FIND_CASE_LAW}", EXIT_NOT_FOUND, tool=TOOL)
    if not rows:
        die("the search of GOV.UK found decisions, but gave none that can be read", EXIT_UPSTREAM, tool=TOOL)
    info(
        f"{total} found, {len(rows)} shown. Words in any order also find weaker matches: put a phrase in quotes. The dates come from GOV.UK, and some are wrong: `text` compares them with the document"
        + ("" if a.kind and a.kind not in ("tax", "cma") else ". Of tax decisions and CMA cases it searches the title and the page, not the documents"),
        tool=TOOL,
    )
    for r in rows:
        _show(r)


def _page(link: str) -> tuple[dict[str, Any], Kind]:
    """What GOV.UK says about one decision."""
    status, body, _, _ = _get(f"{ROOT}/api/content{link}")
    if status in (404, 410):
        die(f"GOV.UK has no page {ROOT}{link}" + (" any more: it was taken down" if status == 410 else ""), EXIT_NOT_FOUND, tool=TOOL)
    if status != 200:
        die(f"GOV.UK answered HTTP {status} for {link}", EXIT_UPSTREAM, tool=TOOL)
    page = parse_json(body, "GOV.UK", tool=TOOL)
    kind = _BY_TYPE.get(page.get("document_type") or "") if isinstance(page, dict) else None
    if not kind or not page.get("title") or not isinstance(page.get("details"), dict):
        die(f"GOV.UK answered with something that is neither a tribunal decision nor a CMA case: {ROOT}{link}", EXIT_UPSTREAM, tool=TOOL)
    return page, kind


def _carried_by(link: str, number: str) -> bool:
    """Whether a decision whose title does not give the number has it on its file or in its first lines, or a CMA case on its page."""
    page, kind = _page(link)
    details = page["details"]
    if kind is KINDS["cma"] and _names(number, str(details.get("body"))):
        return True
    head = str((details.get("metadata") or {}).get("hidden_indexable_content") or "")[:1500]
    return any(_names(number, str(f.get("title") or "")) for f in details.get("attachments") or []) or _names(number, head, own=True)


def _resolve(number: str) -> str:
    """The address of the one decision with this number. Ends the run when there is none, or more than one."""
    kinds, asked = list(KINDS.values()), [number]
    if neutral := _NEUTRAL.fullmatch(number):
        year, court, n, chamber = _neutrals(neutral[0])[0]
        if chamber in ("IAC", "LC"):
            die(f"GOV.UK does not publish the decisions of this chamber of the Upper Tribunal. Ask the user to open {FIND_CASE_LAW}", EXIT_USAGE, tool=TOOL)
        names = ("employment-appeal",) if court == "EAT" else ("administrative-appeals", "tax") if not chamber else ("administrative-appeals",) if chamber == "AAC" else ("tax",)
        kinds = [KINDS[name] for name in names]
        # The search does not know that 127 and 00127 are one number, and the titles have all three forms.
        asked = list(dict.fromkeys(f"{year} {court} {form}" for form in ((f"{n:05d}", f"{n:04d}", str(n)) if chamber == "TCC" else (str(n), f"{n:04d}", f"{n:05d}"))))
    found: dict[str, dict[str, Any]] = {}
    mention: dict[str, dict[str, Any]] = {}
    for form in asked:
        for r in _ask(kinds, f'"{form}"', 50)[0]:
            (found if _names(number, r["title"]) else mention).setdefault(r["link"], r)
        # Without its chamber, one number can belong to two decisions: ask for every form.
        if found and not (neutral and not chamber and court == "UKUT"):
            break
    if not found:
        found = {link: r for link, r in list(mention.items())[:4] if _carried_by(link, number)}
    if not found:
        told = f"; {len(mention)} other decisions mention it" if mention else ""
        die(
            f"GOV.UK has no decision with the number {number}{told}. This does not show that there is none: it has few from before 2015, tax decisions are found there by "
            f"citation and not by case number, and a person can also search {FIND_CASE_LAW}", EXIT_NOT_FOUND, tool=TOOL,
        )
    if len(found) > 1:
        for r in found.values():
            _show(r)
        die(f"{len(found)} pages have the number {number}: choose one of those listed, and ask with its address", EXIT_USAGE, tool=TOOL)
    return next(iter(found))


def _choose(page: dict[str, Any], link: str, wanted: int | None) -> tuple[dict[str, Any], int, int]:
    """(the document, its place, how many there are). A page can hold the judgment, its reasons and a later ruling, each a decision of its own."""
    details = page["details"]
    files = [f for f in details.get("attachments") or [] if f.get("url")]
    if not files:
        die(f"the page has no document: {ROOT}{link}", EXIT_NOT_FOUND, tool=TOOL)
    if wanted is None and len(files) == 1:
        wanted = 1
    if wanted is None:
        for n, f in enumerate(files, 1):
            emit(dict(document=n, title=f.get("title"), url=f["url"], fetch=f"fazan law uk-tribunals text {link} --document {n}"))
        die(f"{ROOT}{link} holds {len(files)} documents: choose one of those listed with --document", EXIT_USAGE, tool=TOOL)
    if not 1 <= wanted <= len(files):
        die(f"the page has {len(files)} document(s), so there is no --document {wanted}", EXIT_NOT_FOUND, tool=TOOL)
    chosen, body = files[wanted - 1], str(details.get("body"))
    if chosen["url"] not in body and str(chosen.get("id")) not in body:
        info("WARNING: the page itself no longer shows this document, so it may have been replaced: look at the page", tool=TOOL)
    return chosen, wanted, len(files)


def _summary_as_notes(text: str) -> str:
    return _SUMMARY.sub(lambda m: "\n".join(_SUMMARY_NOTE + line.strip() if line.strip() else "" for line in m[0].splitlines()) + "\n", text, count=1)


def _doubt_of_day(day: str | None, text: str) -> str:
    """Why the date on GOV.UK cannot be taken for that of the decision, or "". It can be a typing error, or the day the decision was sent out."""
    if not day:
        return "GOV.UK gives no date for this decision"
    if not text:
        return f"GOV.UK dates this decision {day}, and the document has no text to compare that with"
    head = " ".join(text[:3000].split())
    own = _OWN_DAY.search(re.split(r"\bon appeal from ?:", head, flags=re.I)[0])
    # A column of labels ("Hearing date: Heard in: Decision date:") comes before its values, so the day beside the last one is that of the first.
    if own and not head[: own.start()].rstrip().endswith(":") and (printed := _law._iso_date(_law.dates_in(own[1])[0])) != day:
        return f"GOV.UK dates this decision {day}, but the document seems to say {printed}"
    ends = f"{head} \n {' '.join(text[-3000:].split())}"
    numeric = {f"{y}-{int(m):02d}-{int(d):02d}" for d, m, y in re.findall(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b", ends)}
    return "" if day.replace("-", "") in _law.dates_in(ends) or day in numeric else f"GOV.UK dates this decision {day}, and that day was not found at the start or end of the document"


def cmd_text(a: argparse.Namespace) -> None:
    asked = " ".join(a.id.split())
    address = re.fullmatch(rf"(?:(?:https?://)?(?:www\.)?gov\.uk)?({ADDRESS})/?(?:[?#].*)?", asked)
    if not address and not _NEUTRAL.fullmatch(asked) and not _NUMBER.fullmatch(asked):
        die(
            f"{a.id!r} is not a number this command knows: use \"[2023] UKUT 104 (AAC)\", \"[2024] EAT 140\", a case number such as 2401491/2024, or the address of the decision on GOV.UK. "
            f"The judgments of the courts are at {FIND_CASE_LAW}, which only a person may open", EXIT_USAGE, tool=TOOL,
        )
    link = address[1] if address else _resolve(asked)
    page, kind = _page(link)
    title = " ".join(page["title"].split())
    if page.get("withdrawn_notice"):
        info("WARNING: GOV.UK has marked this page as withdrawn: read why on the page before you cite it", tool=TOOL)
    chosen, n, total = _choose(page, link, a.document)
    name = " ".join(str(chosen.get("title") or "").split())
    if chosen.get("content_type") != "application/pdf" or not _ASSETS.fullmatch(chosen["url"]):
        die(f"{name!r} is not a PDF of GOV.UK, and only those are read here. Ask the user to open {ROOT}{link}", EXIT_UPSTREAM, tool=TOOL)
    status, body, headers, final_url = _get(chosen["url"], accept="application/pdf")
    if status != 200 or not body.lstrip().startswith(b"%PDF"):  # the page names the file, so its absence is a fault of the site
        die(f"HTTP {status} or no PDF at {chosen['url']}", EXIT_UPSTREAM, tool=TOOL)
    text = pdf_text(body, marks=True)

    number = _number_in(title) or _number_in(name)
    wanted = None if address else asked
    known = wanted or number
    identity = "confirmed" if known and _names(known, text[:3000], own=True) else "unconfirmed"
    cma = kind is KINDS["cma"]
    metadata = page["details"].get("metadata") or {}
    day = None if cma else metadata.get(DAY)
    doubt = "" if cma else f"GOV.UK gives one date ({day}) for the {total} documents of this page" if total > 1 else _doubt_of_day(day, text)
    decided = None if cma or doubt else day
    if cma:
        info("this is a document of an authority, not a judgment. GOV.UK gives the dates of the case, not of the document: take that from its text", tool=TOOL)
    elif doubt:
        info(f"WARNING: {doubt}: read the date in the document before you cite it", tool=TOOL)
    if text:
        _law._warn_identity(identity, known or title)
    fields = {
        "id": number or link.rsplit("/", 1)[1], "jurisdiction": "uk", "official": True, "court": kind.court, "title": title, "identity": identity, "version_or_as_of": decided,
        **({"case_opened": metadata.get("opened_date"), "case_closed": metadata.get("closed_date")} if cma else {"decision_date": decided, "date_on_gov_uk": day}),
        "credit": _law.CREDITS["uk"],
    }
    if total > 1:
        fields["document"] = f"{n} of {total}: {name}"
    if page.get("withdrawn_notice"):
        fields["withdrawn"] = True
    if not cma:
        fields["left_out"] = "the summary on the page of GOV.UK, which is not part of the decision"
    save_document(
        a.out,
        safe_filename(f"UK_{link.rsplit('/', 1)[1]}" + (f"_{n}" if total > 1 else "")),
        ".pdf",
        body,
        _summary_as_notes(text),
        kind="document" if cma else "judgment",
        title=title,
        fields=fields,
        source_url=final_url,
        retrieved_at=headers[RETRIEVED_AT],
        citation_url=ROOT + link,
    )


def add_parser(top: Any) -> None:
    uk = top.add_parser("uk-tribunals", help="UK tribunal decisions (employment, benefits, tax, asylum support, residential property) and CMA cases on GOV.UK").add_subparsers(dest="cmd", required=True)
    p = uk.add_parser("search", help="Search the decisions by words and by the day they were made")
    p.add_argument("query", nargs="?", default="", help='Words, or "a phrase"; optional with --from or --to')
    p.add_argument("--kind", choices=list(KINDS), help="administrative-appeals = benefits, special needs, information rights; cma = competition cases, which are not judgments; default: all")
    p.add_argument("--from", dest="frm", help="Decided on or after YYYYMMDD; not for cma")
    p.add_argument("--to", help="Decided on or before YYYYMMDD; not for cma")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(fn=cmd_search)
    p = uk.add_parser("text", help="Download one decision (official PDF and its text)")
    p.add_argument("id", help='"[2023] UKUT 104 (AAC)", "[2024] EAT 140", a case number such as 2401491/2024, or the address on GOV.UK')
    p.add_argument("--document", type=int, metavar="N", help="which one, when a page holds several, such as a judgment and its reasons")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
