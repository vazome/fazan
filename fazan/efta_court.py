"""Decisions of the EFTA Court (EEA law for Iceland, Liechtenstein and Norway): `fazan law efta-court search|text`.

The addresses are those that the court's own pages use, and nobody documents them: an answer of another shape than expected is a failure,
never "not found". Only judgments, orders and decisions are read. Press releases, reports for the hearing and notifications are named by
the site beside them, and are never saved as the decision. The days the site gives for its files are often the day of the upload, so
the day is read in the PDF, like the number of the case.
"""
from __future__ import annotations

import argparse
import re
from typing import Any
from urllib.parse import quote

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, parse_json, safe_filename

TOOL = "law"
SITE = "https://eftacourt.int"
API = "https://api.eftacourt.int/api"
COURT = "EFTA Court"
KINDS = {"Judgment", "Order of the Court", "Order of the President", "Decision"}
LANGS = {"en": "English", "no": "Norwegian", "is": "Icelandic", "de": "German"}
CASE = r"E-\d{1,3}/\d\d(?: ?(?:COSTS(?: II)?|INT|R))?"
ADDRESS = r"//(?:www\.)?eftacourt\.int/cases/(c-[\w-]+|[eE]-\d{1,3}-\d\d)(?![\w-])"
_NUMBER = re.compile(r"\bE\s?[-‐‑–]\s?0*(\d{1,3})\s?/\s?(\d\d)(?!\d)")
_LIST = re.compile(rf"\W{{0,5}}(?:{_NUMBER.pattern}(?:\s*(?:,|;|&|\band\b|\bog\b|\bund\b|\bCase\b)\s*){{0,3}})*")
_MONTHS = {
    name: n % 12 + 1
    for n, name in enumerate(
        "januar februar mars april mai juni juli august september oktober november desember janúar febrúar mars apríl maí júní júlí ágúst september október nóvember desember".split()
    )
}
_HEAD = re.compile(r"\b(?:JUDGMENT|ORDER|DECISION|RULING|ADVISORY OPINION|DOM|DÓMUR|URTEIL|BESLUTNING|KJENNELSE|ÚRSKURÐUR|BESCHLUSS)\b")
_IN_CASE = re.compile(r"\b(?:In (?:Joined )?Cases?|I (?:forente |forenede |sameinuðum )?(?:saker|sak|mál\w*)|In den verbundenen Rechtssachen|In der Rechtssache|Í (?:sameinuðum )?mál\w*|(?-i:Sameinuð mál|Mál|Sak|Forente saker|Rechtssache))\b(?=\s*E\b)", re.I)


def _days(text: str) -> list[str]:
    """The days in the head of a decision, also with the Norwegian and Icelandic names of the months: "21. desember 2017"."""
    nordic = {f"{y}-{_MONTHS[m.lower()]:02d}-{int(d):02d}" for d, m, y in re.findall(rf"\b(\d{{1,2}})\. ?({'|'.join(_MONTHS)}) (\d{{4}})\b", text, re.I)}
    return sorted(nordic | {_law._iso_date(d) for d in _law.dates_in(text)})


def _get(path: str, *, ttl_s: int = _law.FRESH_S) -> Any:
    url = f"{API}/{path}"
    status, body, _, _ = cached_get(url, headers={"Accept": "application/json"}, timeout=90.0, ttl_s=ttl_s, min_interval_s=1.0, tool=TOOL)
    if status != 200:
        die(f"the site of the {COURT} answered HTTP {status}, which says nothing about the case: {url}. The address is not documented and may have changed", EXIT_UPSTREAM, tool=TOOL)
    answer = parse_json(body, f"the site of the {COURT}", tool=TOOL)
    if not isinstance(answer, list) or not answer and "search/" not in path:
        _strange(url)
    return answer


def _strange(url: str) -> None:
    die(f"the site of the {COURT} answered in a form this command does not know, which says nothing about the case: {url}", EXIT_UPSTREAM, tool=TOOL)


def _numbers(text: str) -> list[str]:
    return [f"E-{int(n)}/{y}" for n, y in _NUMBER.findall(text)]


def _load() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """(the cases, the decisions by their id). The pages of the court load the same two lists."""
    cases, files = _get("cases"), _get("downloads")
    try:
        for c in cases:
            c["ref"] = " ".join(c["ref"].split())
            c["documents"] = list(c["documents"] or [])
        decisions = {f["id"]: f for f in files if f["docType"] in KINDS and re.search(r"/storage/(?:imports|uploads)/\w+\.pdf$", f["file"] or "")}
        if not decisions:
            raise ValueError("no decision among the files")
    except (KeyError, TypeError, ValueError, AttributeError):
        _strange(f"{API}/cases")
    return cases, decisions


def _address(f: dict[str, Any]) -> str:
    return f"{SITE}/files/{f['file'].rsplit('/', 1)[1]}/{quote(re.sub(r'[^0-9A-Za-z() ]+', '-', f['title'] or 'document').strip())}.pdf"


def _show(case: dict[str, Any], f: dict[str, Any]) -> None:
    emit({
        "id": case["ref"], "title": case.get("parties"), "type": f["docType"], "language": f["language"], "decided_by_the_site": case.get("judgmentDate"), "document": f["id"],
        "citation_url": f"{SITE}/cases/{case['id']}", "fetch": f'fazan law efta-court text "{case["ref"]}" --document {f["id"]}',
    })


def cmd_search(a: argparse.Namespace) -> None:
    if not 1 <= a.limit <= 50:
        die("--limit goes from 1 to 50: read single decisions, never the whole list", EXIT_USAGE, tool=TOOL)
    if not a.query.strip():
        die("give words of the decision", EXIT_USAGE, tool=TOOL)
    ids = _get(f"search/documents?q={quote(a.query, safe='')}&lang={a.lang.upper()}")
    cases, decisions = _load()
    if not all(isinstance(i, str) for i in ids):
        _strange(f"{API}/search/documents")
    found = sorted(((c, decisions[i]) for c in cases for i in c["documents"] if i in set(ids) & set(decisions)), key=lambda x: x[0].get("judgmentDate") or "", reverse=True)
    if not found:
        die(f"no decision of the {COURT} in {LANGS[a.lang]} has these words on its site, which finds {len(ids)} other document(s). Try fewer words", EXIT_NOT_FOUND, tool=TOOL)
    info(f"{len(found)} found, {min(len(found), a.limit)} shown, the newest first. The words can stand in what a party says. The day is the one the site gives for the case: `text` reads it in the decision", tool=TOOL)
    for case, f in found[: a.limit]:
        _show(case, f)


def _case(asked: str, cases: list[dict[str, Any]], decisions: dict[str, Any], lang: str) -> tuple[dict[str, Any], list[dict[str, Any]], str]:
    """(the case, its decisions in this language, the number asked for)."""
    if address := re.search(ADDRESS, asked, re.I):
        chosen = [c for c in cases if c["id"].lower() == address[1].lower()]
        number = (_numbers(chosen[0]["ref"]) if chosen else _numbers(re.sub(r"(?<=\d)-(?=\d\d$)", "/", address[1].upper())) or [address[1]])[0]
        if not chosen:
            asked = number
    if not re.search(ADDRESS, asked, re.I):
        chosen, number = [], (_numbers(asked.upper()) or [""])[0]
        plain = lambda s: re.sub(r"\bE-0*", "E-", s.upper().replace(" ", ""))  # noqa: E731
        chosen = [c for c in cases if plain(c["ref"]) == plain(asked)]
        # The decision on joined cases can stand only under all the numbers together.
        if re.fullmatch(r"E-\d+/\d\d", plain(asked)):
            chosen += [c for c in cases if c not in chosen and number in _numbers(c["ref"]) and len(_numbers(c["ref"])) > 1]
    if not chosen:
        die(f"the site of the {COURT} has no case {asked}. It has {len(cases)} cases, from 1994 on", EXIT_NOT_FOUND, tool=TOOL)
    for case in chosen:
        if own := [decisions[i] for i in dict.fromkeys(case["documents"]) if i in decisions]:
            here = [f for f in own if f["language"] == LANGS[lang]]
            if not here:
                die(f"the site has no decision in {LANGS[lang]} for {case['ref']}, only in {', '.join(sorted({str(f['language']) for f in own}))}: choose with --lang", EXIT_NOT_FOUND, tool=TOOL)
            return case, here, number
    die(f"the site of the {COURT} has the case {chosen[0]['ref']} ({chosen[0].get('status')}), but no decision in it: {SITE}/cases/{chosen[0]['id']}. It may be pending, withdrawn or joined to another case", EXIT_NOT_FOUND, tool=TOOL)
    raise AssertionError("unreachable")


def cmd_text(a: argparse.Namespace) -> None:
    asked = " ".join(a.id.split())
    if not re.fullmatch(CASE, asked, re.I) and not re.search(ADDRESS, asked, re.I):
        die(f"{a.id!r} is no case of the {COURT}: write E-1/20, or the address of the case on eftacourt.int. The Court of Justice of the EU has C-1/20: `fazan law eu text`", EXIT_USAGE, tool=TOOL)
    case, files, number = _case(asked, *_load(), a.lang)
    if a.document:
        files = [f for f in files if f["id"] == a.document] or die(f"the case {case['ref']} has no decision {a.document} in {LANGS[a.lang]}", EXIT_NOT_FOUND, tool=TOOL)  # type: ignore[assignment]
    if len(files) > 1:
        for f in files:
            _show(case, f)
        die(f"{case['ref']} has {len(files)} decisions in {LANGS[a.lang]}, such as a judgment and an order that corrects it: choose one of those listed with --document", EXIT_USAGE, tool=TOOL)
    f, page = files[0], f"{SITE}/cases/{case['id']}"
    status, body, headers, url = cached_get(_address(f), headers={"Accept": "application/pdf"}, timeout=120.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    if status != 200 or not body.lstrip().startswith(b"%PDF"):
        die(f"HTTP {status} or no PDF at {url}", EXIT_UPSTREAM, tool=TOOL)
    text = _law.pdf_text(body, marks=True)
    if len(text) < _law.MIN_TEXT:
        die(f"the PDF has no readable text (a scan?), so nothing shows that it is the decision {number}, and nothing was saved. Read it at {page}", EXIT_NOT_FOUND, tool=TOOL)

    head = text[:6000]
    title = _HEAD.search(head[:1500])
    opening = _IN_CASE.search(head)
    # The unbroken list in "In Joined Cases E-5/04, E-6/04 and E-7/04", and never a case that the text cites after it.
    named = list(dict.fromkeys(_numbers(_LIST.match(head[opening.end() :])[0]))) if opening else []  # type: ignore[index]
    # The day stands under the title. The subject comes after it in brackets, and can name the day of a directive.
    under = head[title.start() : opening.start()].partition("(")[0] if title and opening and title.start() < opening.start() else ""
    days = _days(under)
    if not title or number not in named or "EFTA" not in text or len(days) != 1:
        why = "no title" if not title else f"it names the case(s) {', '.join(named) or 'none'}" if number not in named else "no single day" if len(days) != 1 else "it does not name the court"
        die(f"the PDF does not show that it is the decision {number} of the {COURT} ({why}), so nothing was saved: {page}", EXIT_NOT_FOUND, tool=TOOL)
    day = days[0]
    if day.replace("-", "") > _law._today8():
        die(f"the day read in the PDF ({day}) has not come yet, so it was not read rightly: {page}", EXIT_UPSTREAM, tool=TOOL)
    if (told := case.get("judgmentDate")) and told != day:
        info(f"WARNING: the PDF is dated {day}, and the site gives {told} for the case: it may be another decision in the case than you mean", tool=TOOL)
    if "Rectif" in str(f["title"]) or "ectification" in head[:1500]:
        info("WARNING: this order corrects another decision: read both", tool=TOOL)
    if a.lang != "en":
        info("this is a language version other than English: compare a word that decides with the English one", tool=TOOL)
    info("read around the words you quote: the text also tells what the parties said", tool=TOOL)
    _law.save_document(
        a.out,
        safe_filename(f"EFTA_{'_'.join(named)}_{f['docType']}_{day}_{a.lang}"),
        ".pdf",
        body,
        text,
        kind="judgment",
        title=f"{COURT}, {', '.join(named)}, {day}",
        fields={
            "id": number, "jurisdiction": "efta", "official": True, "court": COURT, "title": " ".join(str(case.get("parties") or case["ref"]).split()), "type": f["docType"], "procedure": case.get("type"), "file_numbers": ", ".join(named),
            "identity": "confirmed", "version_or_as_of": day, "decision_date": day, "language": LANGS[a.lang], "authentic": "not said on the site", "document": f["id"], "credit": f"{COURT} ({SITE})",
            "terms": "The site states no terms of reuse",
        },
        source_url=url,
        retrieved_at=headers[RETRIEVED_AT],
        citation_url=page,
        min_text=0,
    )


def add_parser(top: Any) -> None:
    ef = top.add_parser("efta-court", help="Judgments and orders of the EFTA Court (EEA law for Iceland, Liechtenstein and Norway)").add_subparsers(dest="cmd", required=True)
    p = ef.add_parser("search", help="Search the text of the decisions by words", description="Asks the search of the court's own site. It lists judgments, orders and decisions, not press releases or reports for the hearing.")
    p.add_argument("query", help='words, or "a phrase"')
    p.add_argument("--lang", choices=list(LANGS), default="en")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(fn=cmd_search)
    p = ef.add_parser("text", help="Download one decision (the PDF of the court and its text)")
    p.add_argument("id", help='"E-1/20", "E-9/04 COSTS", or the address of the case on eftacourt.int')
    p.add_argument("--lang", choices=list(LANGS), default="en", help="language of the text (default: English)")
    p.add_argument("--document", metavar="ID", help="which one, when a case has several, such as a judgment and an order")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
