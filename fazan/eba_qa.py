"""Questions and answers of the European Banking Authority on banking and payment law (Single Rulebook Q&A), by number:
`fazan law eba-qa text 2018_4233`.

An answer explains the law and is not law: Article 16b of the EBA's founding regulation says that it has no binding force. Some answers are written
by the European Commission. The question and its background are the words of whoever asked, so they stand under a heading that says so.
"""
from __future__ import annotations

import argparse
import re
from typing import Any

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info
from fazan.const_courts import lines_of

TOOL = "law"
PAGE = "https://www.eba.europa.eu/single-rule-book-qa/qna/view/publicId/"
NUMBER = r"20\d\d_\d{1,5}"
ADDRESS = rf"//(?:www\.)?eba\.europa\.eu/\S*/publicId/({NUMBER})(?!\w)"
NOT_LAW = "no binding force in law (Article 16b of Regulation (EU) No 1093/2010)"
_ASKED = "Submissions of the person who asked"  # `doubts` warns when words under this heading are quoted as an answer


def _day(text: str) -> str | None:
    m = re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", text)
    return f"{m[3]}-{m[2]}-{m[1]}" if m else None


def cmd_text(a: argparse.Namespace) -> None:
    m = re.search(ADDRESS, a.id) or re.fullmatch(rf"(?:EBA\s+)?(?:Q&A\s+)?({NUMBER})", a.id.strip(), re.I)
    if not m:
        die(f"{a.id!r} is no number of an EBA question: write it like 2018_4233, or give its address on eba.europa.eu", EXIT_USAGE, tool=TOOL)
    number = m[1]  # type: ignore[index]
    url = PAGE + number
    # robots.txt asks for ten seconds between two requests
    status, body, headers, final = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=10.0, tool=TOOL)
    if status in (404, 410):
        die(f"the EBA has no question {number} on its site: {url}. It can be one that was not published", EXIT_NOT_FOUND, tool=TOOL)
    doc = _law._html_doc(body, headers) if status == 200 and body.strip() else None
    if doc is None:
        die(f"the site of the EBA answered HTTP {status} without a page, which says nothing about the question: {url}", EXIT_UPSTREAM, tool=TOOL)
    sheet: dict[str, list[str]] = {}
    for term in doc.xpath('//article[contains(@class, "node--type-qa")]//dt'):
        value = term.getnext()
        if value is not None and value.tag == "dd":
            sheet[" ".join(term.text_content().split())] = lines_of(value)
    said = lambda name: " ".join(sheet.get(name, []))  # noqa: E731
    if not sheet:
        die(f"the site of the EBA answered in a form this command does not know, which says nothing about the question: {url}", EXIT_UPSTREAM, tool=TOOL)
    if said("Question ID") != number:
        die(f"the page shows the question {said('Question ID') or 'without a number'}, not {number}, so nothing was saved: {url}", EXIT_NOT_FOUND, tool=TOOL)
    state, by = said("Status"), said("Answer prepared by")
    answer = sheet.get("Final answer")
    if not answer:
        why = said("Rationale for rejection")
        die(f"the question {number} has no answer ({state or 'no status'}){f': {why[:300]}' if why else ''}. Nothing was saved: {url}", EXIT_NOT_FOUND, tool=TOOL)
    who = "European Commission" if "European Commission" in by else "European Banking Authority" if re.search(r"\bEBA\b", by) else "European Banking Authority or the European Commission"
    day = _day(said("Final publishing date"))
    info(f"an answer of the {who}. It has {NOT_LAW}: cite the act itself for the rule. It speaks of the act as it stood on the day of the answer", tool=TOOL)
    if state != "Final Q&A":
        info(f"WARNING: the status of this answer is {state!r}: it may no longer hold. Read the notes on the page: {url}", tool=TOOL)
    if not day:
        info("WARNING: the page gives no day for the answer", tool=TOOL)
    if note := said("Note to Q&A"):
        info(f"note of the EBA: {note[:400]}", tool=TOOL)
    about = ("Legal act", "Topic", "Article", "Paragraph", "Subparagraph", "COM Delegated or Implementing Acts/RTS/ITS/GLs/Recommendations", "Article/Paragraph")
    lines = [
        f"## EBA question and answer {number} ({state}): an explanation, not law", *(f"{name}: {said(name)}" for name in about if said(name)),
        f"## {_ASKED}: subject", *sheet.get("Subject matter", []), f"## {_ASKED}: question", *sheet.get("Question", []),
        *([f"## {_ASKED}: background", *sheet["Background on the question"]] if sheet.get("Background on the question") else []),
        f"## Findings of the {who}: final answer", *answer, *([by] if by else []), *([f"Note to Q&A: {note}"] if note else []),
    ]
    _law.save_document(
        a.out,
        f"EBA_QA_{number}",
        ".html",
        body,
        "\n\n".join(lines),
        kind="document",
        title=f"EBA Q&A {number}",
        fields={
            "id": number, "jurisdiction": "eu", "official": True, "title": said("Subject matter"), "answer_by": who, "status": state, "identity": "confirmed", "version_or_as_of": day, "asked_on": _day(said("Submission date")), "answered_on": day,
            "legal_act": said("Legal act"), "legal_value": NOT_LAW, "advice": True, "language": "English", "credit": "European Banking Authority (https://www.eba.europa.eu)", "terms": "Free to copy with the source named",
        },
        source_url=final,
        retrieved_at=headers[RETRIEVED_AT],
        citation_url=url,
        min_text=0,
    )


def add_parser(top: Any) -> None:
    p = top.add_parser("eba-qa", help="Answers of the European Banking Authority to questions on banking and payment law, by number; they are not law").add_subparsers(dest="cmd", required=True)
    p = p.add_parser("text", help="Download one question with its answer (the page and its text)")
    p.add_argument("id", help="2018_4233, or its address on eba.europa.eu")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
