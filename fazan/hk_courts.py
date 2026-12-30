"""Judgments of the courts of Hong Kong, from the Legal Reference System of the Judiciary: `fazan law courts search|text hk ...`."""
from __future__ import annotations

import re
from urllib.parse import urlencode

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info
from fazan.const_courts import OWN, SEPARATE, TOOL, Court, Decision, Found, Page, Query, _absent, _joined, _parts, _unread, lines_of

HK = "https://legalref.judiciary.hk/lrs/common/"
HK_COURT = "Judiciary of Hong Kong"
HK_SHOWN = 10  # results on a page
HK_EXAMPLE = "[2024] HKCFA 1"
HK_CITATION = r"\[\d{4}\] ?HK(?:CFA|CA|CFI|CT|DC|FC|LT|LDT|LAB|MAGC|MC|CRC|SCT|OAT|LAT) ?\d{1,5}"
HK_ADDRESS = r"//legalref\.judiciary\.hk/lrs//?common/(?:ju|search)/\w+\.jsp\?(?:[^#\s]*&)?DIS=(\d{1,7})(?!\d)"
_HK_CASE = re.compile(r"([A-Z]{2,5}) ?0*(\d{1,6}[A-Z]?)/((?:18|19|20)\d\d)\b")
# "Date of Judgment: 5 January 2024", in a row of a table or in one line; 判案書日期：2024年1月5日
_HK_DAY = re.compile(r"^Dates? of ([^:|]{3,90}?)\s*[:：|]+\s*(.{6,120})$|^(判案|判決|裁決|判刑|宣判|頒布|裁定|頒佈)\w{0,12}(?:日期|日子)\s*[:：|]+\s*(.{6,60})$", re.I)
_HK_JUDGE = re.compile(r"^(?:The )?(?:Hon(?:ourable)?\.? )?(?:Chief Justice|(?:Mr|Mrs|Madam|Ms|Deputy) (?:High Court )?(?:Justice|Judge)|[A-Z][\w’' .-]{1,40},? (?:J\.?A\.?|V\.?-?P\.?|C\.?J\.?(?:HC)?|P\.?J\.?|N\.?P\.?J\.?|J\.?)\b).{0,80}?:?$")


def _hk_parse(asked: str) -> tuple[str, str] | None:
    """("DIS", the number of the page) or ("citation", "[2024] HKCFA 1")."""
    if m := re.search(HK_ADDRESS, asked, re.I) or re.fullmatch(r"DIS ?=? ?(\d{1,7})", asked, re.I):
        return "DIS", m[1]
    m = re.fullmatch(r"\[?(\d{4})\]? ?(HK[A-Z]{1,5}) ?0*(\d{1,5})", asked, re.I)
    number = f"[{m[1]}] {m[2].upper()} {m[3]}" if m else ""
    return ("citation", number) if re.fullmatch(HK_CITATION, number) else None


def _hk_get(path: str) -> Page:
    status, body, headers, final = cached_get(HK + path, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    if status != 200 or b"<html" not in body[:3000].lower():
        die(f"the site of the {HK_COURT} answered HTTP {status} without a page, which says nothing about the decision: {HK}{path}", EXIT_UPSTREAM, tool=TOOL)
    return Page(body, headers[RETRIEVED_AT], final, _law._html_doc(body, headers))


def _hk_sent_on(citation: str) -> str:
    """The number of the page to which the site sends a reader of this citation, or "" when it answers with its empty page."""
    page = _hk_get(f"search/jud_search_ncn.jsp?{urlencode({'ncnValue': citation, 'ncnParagraph': '', 'ncnLanguage': 'en', 'selDatabase': 'JU'})}")
    if sent := re.search(rb"location\.href\s*=\s*\"[^\"]*[?&]DIS=(\d+)", page.body):
        return sent[1].decode()
    if (" ".join(page.doc.text_content().split()) if page.doc is not None else "") not in ("", "Legal Reference System"):
        _unread(HK_COURT, page.url, "neither a decision nor the empty page")
    return ""


def _hk_page_number(citation: str) -> str:
    """The site gives the same empty page for a citation it does not have and for a question it could not read. A citation that it has tells which."""
    if number := _hk_sent_on(citation):
        return number
    if citation == HK_EXAMPLE or not _hk_sent_on(HK_EXAMPLE):
        die(f"the site of the {HK_COURT} finds no citation at all now, which says nothing about {citation}; try again later", EXIT_UPSTREAM, tool=TOOL)
    die(f"the site of the {HK_COURT} has no page for {citation}. Not every ruling is published there, so this does not show that there is none", EXIT_NOT_FOUND, tool=TOOL)


def _hk_day(lines: list[str]) -> str:
    """The day of the judgment. A judgment can name days of hearing, of judgment and of its reasons."""
    found: dict[str, str] = {}
    for line in lines:
        if not (m := _HK_DAY.match(line)):
            continue
        what, days = (m[1] or m[3]).lower(), _law.dates_in(m[2] or m[4])
        if days and not (what.startswith("hearing") and not re.search(r"judgment|decision|ruling|sentence", what)) and "submission" not in what and "filing" not in what:
            found.setdefault("reasons" if "reason" in what and not re.search(r"judgment|decision|ruling", what.partition("reason")[0]) else "decided", _law._iso_date(days[-1]))
    return found.get("decided") or found.get("reasons", "")


def _hk_read(ref: tuple[str, str]) -> Decision:
    form, asked = ref
    number = asked if form == "DIS" else _hk_page_number(asked)
    page = _hk_get(f"ju/ju_body.jsp?{urlencode({'DIS': number, 'AH': '', 'QS': '', 'FN': '', 'currpage': 'T'})}")
    url = f"{HK}ju/ju_frame.jsp?DIS={number}&currpage=T"
    places = page.doc.xpath('//form[@name="search_body"]') if page.doc is not None else []
    if not places:
        _absent(HK_COURT, asked, url, "it has no text")
    for link in places[0].xpath('.//a[starts-with(normalize-space(), "Press Summary")]'):
        link.drop_tree()  # by the court's staff, for the press
    lines = lines_of(places[0])
    head, title = " ".join(lines[:40]), " ".join("".join(page.doc.xpath("//title/text()")).split())
    citation = asked if form == "citation" else next(iter(re.findall(HK_CITATION, " ".join(lines[:15]))), "")
    if citation and _joined(citation) not in _joined(head):
        _absent(HK_COURT, asked, url, f"its first lines do not name {citation}; it is headed {title[:80]}")
    case = _HK_CASE.match(title)
    if not citation and not case:
        _absent(HK_COURT, asked, url, "it shows neither a citation nor a case number")
    day = _hk_day(lines)
    if not day:
        _absent(HK_COURT, asked, url, "the day of the judgment could not be read in its text")
    if citation and abs(int(day[:4]) - int(citation[1:5])) > 1:
        _absent(HK_COURT, asked, url, f"its day, {day}, does not fit the year of {citation}")
    text = " ".join(lines)
    chinese = len(re.findall(r"[\u4e00-\u9fff]", text)) > len(text) / 4
    speakers = [n for n, line in enumerate(lines) if n > 5 and len(line) < 110 and _HK_JUDGE.match(line) and line.endswith((":", ")"))]
    out: list[str] = []
    for n, line in enumerate(lines):
        if n in speakers:
            out.append(SEPARATE if re.search(r"\bdissent", line, re.I) else OWN)
        out.append(line)
    if OWN not in out or SEPARATE not in out:
        out = [line for line in out if line != OWN]
    if SEPARATE not in out and re.search(r"\bdissent(?:s|ed|ing)?\b|\bby a majority\b|反對意見|異議判詞", text, re.I):
        info("WARNING: the text speaks of a dissent or a majority, and does not mark which judge it is: see whose words you quote", tool=TOOL)
    if len(speakers) > 1:
        info(f"{len(speakers)} judges speak in this judgment: name the one you quote, and see that the others agree", tool=TOOL)
    name = f"{case[1]} {case[2]}/{case[3]}" if case else ""
    return Decision(
        citation or name, day, "Judgment", [f"## Hong Kong, {citation or name}: {title}", *out], page, url,
        fields={"neutral_citation": citation, "file_numbers": name, "language": "Chinese" if chinese else "English", "separate_opinions": out.count(SEPARATE)},
    )


def _hk_search(q: Query) -> Found:
    # Counted on 27 December 2026: 11 finds the words as one phrase, with quotes or without; 1 finds each of the words, in all its forms.
    phrase = q.words.startswith('"') and len(_parts(q.words)) == 1
    if '"' in q.words and not phrase:
        die("the search of the Judiciary of Hong Kong takes one phrase in quotes, or words without quotes, and not both", EXIT_USAGE, tool=TOOL)
    page = _hk_get(f"search/search_result.jsp?{urlencode({'stem': 1, 'txtselectopt': 11 if phrase else 1, 'selDatabase': 'JU', 'selall': 1, 'isadvsearch': 0, 'selallct': 1, 'txtSearch': q.words})}")
    told = " ".join(page.doc.text_content().split()) if page.doc is not None else ""
    count = re.search(r"Result: (\d+) found", told)
    if count and count[1] == "0" and "No Record Found" in told:
        return Found([], 0, "")
    rows = []
    for a in page.doc.xpath('//a[contains(@class, "result-caseno")]') if page.doc is not None else []:
        dis = re.search(r"temp(\d+)\b", a.get("href") or "")
        box = next(iter(a.xpath('ancestor::div[contains(@class, "container-fluid")][1]')), None)
        cells = [" ".join(e.text_content().split()) for e in box.xpath('.//div[contains(@class, "col-md")]')] if box is not None else []
        day = next((m for c in cells if (m := re.fullmatch(r"Date ?: ?(\d\d)/(\d\d)/(\d{4})", c))), None)
        if not dis or not day or len(cells) < 3:
            _unread(HK_COURT, page.url, "a row without its number or day")
        rows.append({
            "id": " ".join(a.text_content().split()), "decision_date": f"{day[3]}-{day[2]}-{day[1]}", "title": cells[2], "citation_url": f"{HK}ju/ju_frame.jsp?DIS={dis[1]}&currpage=T", "ask": f"DIS={dis[1]}",  # type: ignore[index]
        })
    if not count or len(rows) != min(int(count[1]), HK_SHOWN):
        _unread(HK_COURT, page.url, f"{count[1] if count else 'no'} results, {len(rows)} rows")
    return Found(rows[: q.limit], int(count[1]), "those that fit best first", f"the first {HK_SHOWN} at most")  # type: ignore[index]


COURTS = {
    "hk": Court(
        "Judiciary of Hong Kong", "English", "not said: published by the Judiciary",
        "Judiciary of the Hong Kong SAR, Legal Reference System (https://legalref.judiciary.hk)", "For private study and research; ask the Judiciary before you use judgments commercially", HK_EXAMPLE, _hk_parse, _hk_read, _hk_search,
        "one phrase in quotes is found as it stands; of words without quotes, one is enough, in any of its forms",
        undated="the search of the Judiciary of Hong Kong is not asked by days here: leave out --from and --to, and look at the day of each result", most=HK_SHOWN,
    ),
}
