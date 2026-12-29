"""Decisions of WIPO panels on domain names, which are no court: `fazan law courts search|text wipo ...`."""
from __future__ import annotations

import re
from urllib.parse import urlencode

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, RETRIEVED_AT, cached_get, die, info
from fazan.const_courts import BELOW, IMAGE, OWN, SEPARATE, TOOL, UNMARKED, Court, Decision, Found, Page, Query, _absent, _joined, _unread, _us_days, day_in, lines_of
from fazan.pdfium import Cuts

WIPO = "https://www.wipo.int/amc/en/domains/"
WIPO_COURT = "WIPO Arbitration and Mediation Center"
WIPO_NUMBER = r"D[A-Z]{0,5}(?:199|20\d)\d-\d{4}"
WIPO_ADDRESS = rf"//www\.wipo\.int/amc/en/domains/(?:search/(?:text|case)\.jsp\?(?:\S*&)?case=|decisions/\w+/\d{{4}}/)({WIPO_NUMBER})(?!\d)"
_WIPO_THEIRS = re.compile(r"\d\. .*(?:contention|argument|alegacion|alegaç|prétention|moyens des parties|vorbringen|vortrag|主張|主张|주장)", re.I)


def _wipo_parse(asked: str) -> str | None:
    m = re.search(WIPO_ADDRESS, asked, re.I) or re.fullmatch(rf"(?:(?:WIPO )?(?:case )?(?:no\.? ?)?)?({WIPO_NUMBER})", asked, re.I)
    return m[1].upper() if m else None


def _wipo_get(path: str) -> tuple[int, Page, dict[str, str]]:
    status, body, headers, final = cached_get(WIPO + path, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    return status, Page(body, headers[RETRIEVED_AT], final, _law._html_doc(body, headers) if body.strip() and not body.startswith(b"%PDF") else None), headers


def _wipo_speakers(lines: list[str]) -> list[str]:
    """The lines of a decision, with a heading before the part that tells what the parties say, and one before the part behind it."""
    parts, last = [], 0
    for n, line in enumerate(lines):
        if (m := re.match(r"(\d)\. ?\S", line)) and int(m[1]) == last + 1 and len(line) < 90 and not line.endswith((".", ",", ";")):
            parts.append(n)
            last += 1
    theirs = next((k for k, n in enumerate(parts) if _WIPO_THEIRS.match(lines[n])), None)
    if theirs is None or theirs + 1 >= len(parts):
        return [UNMARKED, *lines]
    a, b = parts[theirs], parts[theirs + 1]
    out = [*lines[:a], BELOW, *lines[a:b], OWN]
    for line in lines[b:]:
        if len(line) < 80 and re.match(r"(?:partial(?:ly)? )?(?:dissent(?:ing opinion)?|concurring opinion|separate opinion|opinion dissidente|voto particular)\b", line, re.I):
            out.append(SEPARATE)
        out.append(line)
    return out


def _wipo_read(number: str) -> Decision:
    status, page, _ = _wipo_get(f"search/case.jsp?case={number}")
    told = " ".join(page.doc.text_content().split()) if page.doc is not None else ""
    if status == 200 and "The case you requested does not exist" in told:
        die(f"WIPO has no case {number}. Cases of other providers, such as the Forum or the Czech Arbitration Court, are not there", EXIT_NOT_FOUND, tool=TOOL)
    cells = [[" ".join(td.text_content().split()) for td in tr.xpath("./td")] for tr in page.doc.xpath("//tr")] if page.doc is not None else []
    head = {c[0]: c[1] for c in cells if len(c) == 2}
    if status != 200 or head.get("WIPO Case Number", "").upper() != number:
        die(f"the site of WIPO answered HTTP {status} without the details of the case, which says nothing about the decision: {page.url}", EXIT_UPSTREAM, tool=TOOL)
    result = head.get("Decision", "")
    day = next(iter(_us_days(head.get("Decision Date", ""))), "")
    if not day:
        die(f"WIPO names no day of a decision in the case {number} ({result or 'no result told'}). It can be open still, or have ended without a decision: {page.url}", EXIT_NOT_FOUND, tool=TOOL)
    status, text_page, headers = _wipo_get(f"search/text.jsp?case={number}")
    pdf = text_page.body.startswith(b"%PDF")
    if status != 200 or not pdf and text_page.doc is None:
        die(f"the site of WIPO answered HTTP {status} without the text of {number}, though it names a decision of {day}: {page.url}", EXIT_UPSTREAM, tool=TOOL)
    cuts = Cuts()
    if pdf:
        lines = [x for line in cuts.plain(_law.pdf_text(text_page.body)).replace("\f", "\n").splitlines() if (x := " ".join(line.split())) and not re.fullmatch(r"page \d{1,3}", x)]
    else:
        lines = lines_of(text_page.doc.xpath("//body")[0])
        lines = lines[1:] if lines[:1] == [IMAGE] else lines  # the sign of WIPO
    text = " ".join(lines)
    if _joined(number) not in _joined(" ".join(lines[:40])):
        _absent(WIPO_COURT, number, text_page.url, "its first lines do not name the case")
    in_text = day in _us_days(text) or day in day_in(text)
    if not in_text:
        info(f"WARNING: the day {day} stands in the details of the case, and could not be read in the text of the decision", tool=TOOL)
    marked = _wipo_speakers(lines)
    if UNMARKED in marked:
        info("WARNING: Fazan cannot tell in this decision where the panel itself begins to speak: see whose words you quote", tool=TOOL)
    info("this is the decision of a panel under the rules for domain names, and of no court. It binds no other panel, and a court can decide the same dispute anew", tool=TOOL)
    names = head.get("Domain name(s)", "")
    return Decision(
        number, day, "panel decision on a domain name, not of a court", [f"## WIPO panel, Case No. {number}: {names[:200]}", *map(cuts.shown, marked)], text_page, f"{WIPO}search/text.jsp?case={number}", ".pdf" if pdf else ".html",
        {
            "court": "WIPO administrative panel", "file_numbers": number, "parties": f"{head.get('Complainant', '')} v. {head.get('Respondent', '')}"[:300], "domain_names": names[:500], "outcome": result, "panel": head.get("Panelist"),
            "jurisdiction": "international", "language": "see the text", "day_read_in": "text" if in_text else "details of the case", "separate_opinions": marked.count(SEPARATE),
        },
    )


def _wipo_search(q: Query) -> Found:
    status, page, _ = _wipo_get(f"search/fulltext_decisions.jsp?{urlencode({'q': q.words, 'rows': q.limit})}")
    told = " ".join(page.doc.text_content().split()) if page.doc is not None else ""
    if status != 200 or "Full Text Search on WIPO Panel Decisions" not in told:
        _unread(WIPO_COURT, page.url, f"HTTP {status}")
    count = re.search(r"Found ([\d,]+) document", told)
    if count and count[1] == "0":
        return Found([], 0, "")
    rows = []
    for box in page.doc.xpath('//div[@class="listing"]'):  # type: ignore[union-attr]
        title = " ".join(box.xpath("string(.//h3)").split())
        number, day = re.search(rf"\bDecision ({WIPO_NUMBER})(?: for (.+?))?(?: \(\d+ [KM]B\))?$", title, re.I), re.search(r"\b\d{4}-\d\d-\d\d\b", box.xpath('string(.//p[contains(@class, "secondary")])'))
        if not number or not day:
            _unread(WIPO_COURT, page.url, "a row without its number or day")
        rows.append({"id": number[1].upper(), "decision_date": day[0], "title": (number[2] or "")[:200], "citation_url": f"{WIPO}search/text.jsp?case={number[1].upper()}", "ask": number[1].upper()})  # type: ignore[index]
    total = int(count[1].replace(",", "")) if count else 0
    if not rows or total < len(rows):
        _unread(WIPO_COURT, page.url, f"{total or 'no'} results, {len(rows)} rows")
    return Found(rows[: q.limit], total, "those that fit best first")


COURTS = {
    "wipo": Court(
        "WIPO domain name panels (UDRP)", "English, or that of the case", "not said: published by WIPO",
        "WIPO Arbitration and Mediation Center (https://www.wipo.int/amc/en/domains/)", "CC BY 4.0 unless a text says otherwise: name WIPO, and say what you changed", "D2000-0003", _wipo_parse, _wipo_read, _wipo_search,
        "the words are in the decision, and other forms of a word can count too; a phrase stands in quotes",
        undated="the search of WIPO takes no days: leave out --from and --to, and look at the day of each result",
    ),
}
