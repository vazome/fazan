"""Decisions of the courts of the State of New York, from its Law Reporting Bureau: `fazan law courts text us-ny ...`. A person has to search there.

The bureau gives web pages. The other states, which give PDFs, stand in `us_state_courts`.
"""
from __future__ import annotations

import re

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, RETRIEVED_AT, cached_get, die, info
from fazan.const_courts import OWN, SEPARATE, TOOL, Court, Decision, Page, _absent, _us_days, lines_of

NY = "https://www.nycourts.gov/reporter/3dseries/"
NY_COURT = "New York State Law Reporting Bureau"
NY_NUMBER = r"20\d\d N\.? ?Y\.? ?SLIP ?OP\.? ?\d{5}(?: ?\(U\))?"
NY_ADDRESS = r"//(?:www\.)?(?:nycourts\.gov|courts\.state\.ny\.us)/reporter/3dseries/20\d\d/(20\d\d_\d{5})\.htm"
_NY_PAGE = re.compile(r"\s*(?:\{\*\*[^{}]{1,40}\}|\[\*\d{1,3}\])\s*")  # where a page of the printed reports or of the slip opinion begins
_NY_JUDGE = re.compile(r"(?:(?:Chief |Presiding |Acting )*(?:Judge|Justice) )?[A-Z][\w.'’ -]{1,40}(?:, (?:Ch\. ?|P\. ?|A\. ?|S\. ?)*J\.?(?:P\.|S\.C\.|C\.C\.)?)? ?\((?P<how>[^()]*\b(?:dissenting|concurring)\b[^()]*)\)\W", re.I)
_NY_VOTE = re.compile(  # how the judges voted, in the words of the reporter: it names them, and nobody says "I" in it
    r"(?!.*\b(?:I|my|me|majority|would)\b)(?:Concur\W|All concur\b|(?:(?:Chief|Presiding|Associate|Acting) )*(?:Judge|Justice)s? [A-Z]|[A-Z][\w.'’-]*(?:,? (?:and )?[A-Z][\w.'’-]*)*, JJ?\.).{0,380}(?:\bconcurs?\b|\bdissents? (?:in|and)\b|JJ\.)"
)
_NY_NOTES = "## Speaker not marked: notes of the court or of a separate opinion (heading added by Fazan)"


def _ny_parse(asked: str) -> tuple[str, str] | None:
    if m := re.search(NY_ADDRESS, asked, re.I) or re.fullmatch(r"(20\d\d_\d{5})", asked):
        year, _, number = m[1].partition("_")
        return year, number
    m = re.fullmatch(rf"(?:.{{1,120}}?,? )?({NY_NUMBER})", asked, re.I)
    found = re.findall(r"\d+", m[1]) if m else []
    return (found[0], found[1]) if found else None


def _ny_read(ref: tuple[str, str]) -> Decision:
    year, number = ref
    asked, url = f"{year} NY Slip Op {number}", f"{NY}{year}/{year}_{number}.htm"
    status, body, headers, final = cached_get(url, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    doc = _law._html_doc(body, headers) if status in (200, 404) and body.strip() else None
    title = " ".join(doc.xpath("string(//title)").split()) if doc is not None else ""
    if status == 404 or title.startswith("404 ERROR"):  # the site answers HTTP 200 for a page it does not have
        die(
            f"the site of the {NY_COURT} has no page for {asked}. It begins at the end of 2003, and holds many decisions of trial courts, those numbered 30000 to 39999, only as a PDF elsewhere, "
            "so this does not show that there is none", EXIT_NOT_FOUND, tool=TOOL,
        )
    if status != 200 or doc is None or not re.search(r"NY ?Slip ?Op", title):
        die(f"the site of the {NY_COURT} answered HTTP {status} without a decision, which says nothing about {asked}. When it shows a check for people, the user can open the page: {url}", EXIT_UPSTREAM, tool=TOOL)
    lines = [x for line in lines_of(doc.xpath("//body")[0]) if (x := _NY_PAGE.sub(" ", line).strip())]
    head = " ".join(lines[:10])
    named = re.search(rf"\b{year} NY ?Slip ?Op ?{number}(\(U\))?", head)
    if not named:
        _absent(NY_COURT, asked, url, f"it is headed {title[:100]}")
    day = next((d for line in lines[:10] if re.fullmatch(r"(?:Decided on )?[A-Z][a-z]+ \d{1,2}, \d{4}", line) for d in _us_days(line)), "")
    if not day:
        _absent(NY_COURT, asked, url, "its heading gives no day")
    court = next((line for line in lines[1:10] if re.match(r"(?:Court of Appeals|Appellate (?:Division|Term)|(?:Supreme|Surrogate|County|Family|City|Civil|Criminal|District|Justice|Town|Village)\w*(?:['’]s)? Court|Court of Claims)\b", line)), "")
    if not court:
        _absent(NY_COURT, asked, url, "its heading names no court")
    out: list[str] = []
    apart = False
    for n, line in enumerate(lines):
        if n > 10 and (_NY_JUDGE.match(line) or re.match(r".{0,120}\bwho (?:dissents?|concurs?)\b.{0,60}\b(?:memorandum|opinion)\b", line)):
            out.append(SEPARATE)
            apart = True
        elif line == "Footnotes" and SEPARATE in out:  # the notes of all the opinions stand together at the end
            out.append(_NY_NOTES)
            apart = False
        elif apart and len(line) < 400 and _NY_VOTE.match(line):
            out.append(OWN)
            apart = False
        out.append(line)
    text = " ".join(lines)
    if SEPARATE not in out and re.search(r"\bdissents?\b(?:(?! from the)).{0,60}\b(?:opinion|memorandum)\b|\((?:dissenting|concurring)", text):
        info("WARNING: the text speaks of a dissent or a concurring opinion, and Fazan did not find where it begins: see whose words you quote", tool=TOOL)
    votes = len(re.findall(r"\b(?:Judge|Justice|J\.) [\w.'’-]*,? ?(?:concurs|dissents)\b[^.]{0,80}?\bin an? (?:\w+ ){0,3}(?:opinion|memorandum)\b", text))
    if out.count(SEPARATE) and votes > out.count(SEPARATE):
        info(f"WARNING: by the votes at the end single judges wrote {votes} opinions, and Fazan found where {out.count(SEPARATE)} of them begin: see whose words you quote", tool=TOOL)
    if _NY_NOTES in out:
        info("the notes at the end belong to the court or to a separate opinion: look for the number of the note in the text to see whose it is", tool=TOOL)
    printed = re.search(rf"{number}(?:\(U\))? ?\[([^\]]+)\]", head)
    state = next((line for line in lines[:12] if re.match(r"This opinion is uncorrected", line)), "") or next((line for line in lines[:12] if line.startswith("As corrected through")), "")
    if "uncorrected" in state:
        info(f"WARNING: the page says: {state}", tool=TOOL)
    info("the marks for the pages of the printed reports are left out of the text: for a pin cite, look at the page", tool=TOOL)
    citation = f"{asked}{'(U)' if named[1] else ''}"  # type: ignore[index]
    return Decision(
        citation, day, "decision", [f"## New York, {court}: {title}", *out], Page(body, headers[RETRIEVED_AT], final), url,
        fields={"court": f"{court} (New York)", "parties": title.partition(" (20")[0], "reported_as": printed[1] if printed else None, "state_of_text": state or None, "separate_opinions": out.count(SEPARATE)},
    )


COURTS = {
    "us-ny": Court(
        "Courts of the State of New York", "English", "not said: published by the State Reporter; the printed Official Reports count",
        "New York State Law Reporting Bureau (https://www.nycourts.gov/reporter/)", "Published under section 431 of the Judiciary Law; no terms of reuse found", "2020 NY Slip Op 00999", _ny_parse, _ny_read, None,
        "no search here, only reading by slip opinion number: the site asks for a person before it searches",
        by_hand="the search of the New York reports asks for a check that only a person can pass, so Fazan does not search there: ask the user to search at https://www.nycourts.gov/reporter/, and read the decision here by its number, such as 2020 NY Slip Op 00999",
    ),
}
