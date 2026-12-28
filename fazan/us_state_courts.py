"""Decisions of the appeal courts of single US states, each from the site of its courts: rows of `fazan law courts search|text us-il ...`.

New York stands in `courts`, since its reporter gives web pages. The courts here give PDFs. `us_lower` reads them, and each state adds how its
judges open an opinion: a heading before each opinion says whose it is, and `doubts` reads these headings.

A list names the day on which an opinion was put on the site, which can be a day later, so the day of decision is the one printed in the opinion.
No site here tells whether a decision was later reversed or overruled, and every result says so.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
import re
from typing import Any
from urllib.parse import quote, urlencode, urljoin

from fazan import _law, us_lower, us_reports
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info
from fazan.const_courts import TOOL, Court, Decision, Found, Page, Query, _absent, _get, _results, _unread, lines_of
from fazan.us_reports import Line, Part
from fazan.us_scotus import LATER, scanned

NO_STAMP = re.compile(r"(?!)")  # these courts print none, and a line such as "appeal was filed in May" is text
_WHO = r"(?P<who>[^\W\d_a-z][\w.’' -]{1,60}?)"
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_DAY = re.compile(rf"\b({'|'.join(_MONTHS)})[a-z]*\.? (\d{{1,2}}), ?(\d{{4}})\b", re.I)


def _days(text: str) -> list[str]:
    """The days written as May 8, 2009 or Feb. 15, 2024, in their order, as YYYY-MM-DD."""
    return [f"{y}-{_MONTHS.index(m.lower()) + 1:02d}-{int(d):02d}" for m, d, y in _DAY.findall(text)]


def _slashed(day: str) -> str:
    """12/3/2026 or 12/03/26 as 2026-12-03."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4}|\d\d)", day.strip())
    return f"{m[3] if len(m[3]) == 4 else f'20{m[3]}'}-{int(m[1]):02d}-{int(m[2]):02d}" if m else ""


def _opener(aside: str, court: str) -> Callable[[str], Part | None]:
    """How the judges of a state open an opinion of their own, and that of the court."""
    apart, own = re.compile(aside, re.S), re.compile(rf"(?:PER CURIAM\b|{court})", re.S)

    def opens(text: str) -> Part | None:
        text = text.strip()
        if m := apart.match(text[:500]):
            return Part(us_reports._how(m["how"]), " ".join(m["who"].split())) if re.search(r"[^\W\d_a-z]{2}", m["who"]) else None
        if not (m := own.match(text[:300])):
            return None
        who = " ".join((m.groupdict().get("who") or "").split())
        if who and not re.search(r"[^\W\d_a-z]{2}", who):
            return None
        return Part("curiam") if text.startswith("PER CURIAM") else Part("court", who)

    return opens


def _marked(lines: list[Line]) -> list[Line]:
    """Illinois prints the number of a paragraph in the margin or at it: here such a line stands further in, so that a paragraph begins."""
    out, last = [], 0.0
    for line in lines:
        if re.match(r"¶ ?\d{1,4}\b", line.text):
            last = 40.0 if last == 30.0 else 30.0
            usual = min((x.x0 for x in lines if x.x1 - x.x0 > 200 and not x.text.startswith("¶")), default=line.x0)
            line = replace(line, x0=usual + last)
        out.append(line)
    return out


def _pdf(url: str, court: str) -> Page:
    status, body, headers, final = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    if status == 404:
        die(f"the site of the {court} has no page {url}, which does not show that there is no such decision", EXIT_NOT_FOUND, tool=TOOL)
    if status != 200 or not body.lstrip().startswith(b"%PDF"):
        die(f"the site of the {court} answered HTTP {status} without a PDF, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)
    return Page(body, headers[RETRIEVED_AT], final)


def _head_of(page: Page, court: str, asked: str) -> tuple[list[list[Line]], str]:
    """(the lines of each page, the words of the first pages)."""
    try:
        pages = us_reports.pages_of(page.body)
    except Exception as exc:  # pdfminer has many errors for a damaged file
        die(f"the PDF of the {court} for {asked} could not be read ({type(exc).__name__}): {page.url}", EXIT_UPSTREAM, tool=TOOL)
    if sum(len(line.text) for lines in pages for line in lines) < 200:
        die(f"the PDF of the {court} for {asked} holds pictures of pages and no text, so nothing was saved. A person can read it there: {page.url}", EXIT_UPSTREAM, tool=TOOL)
    return pages, " ".join(line.text for lines in pages[:4] for line in lines)


def _opinions(pages: list[list[Line]], page: Page, opens: Callable[[str], Part | None], title: str, *, apart: int = 0, clerk: str = "") -> tuple[list[str], dict[str, Any]]:
    """(the lines to save, what the fields say of the opinions). apart: how many opinions of single judges the court itself names."""
    reading = us_lower.read(pages, appeal=True, clerk=clerk, opens=opens, stamp=NO_STAMP)
    if lost := next((p for p in reading.problems if p.startswith("LETTERS MISSING")), ""):
        die(f"{lost}. The text of this PDF cannot be trusted, so nothing was saved: a person has to read it at {page.url}", EXIT_UPSTREAM, tool=TOOL)
    aside = [s for s in reading.sections if s.part.kind not in ("front", "unknown", *us_reports.THE_COURT)]
    doubts = list(reading.problems)
    if len(aside) < apart and not any("could not be told" in p for p in doubts):
        for s in reading.sections:
            if s.part.kind in us_reports.THE_COURT:
                s.part = Part("unknown")
        doubts.append(f"the court names opinions of single judges: {apart}. Fazan found where {len(aside)} of them begin: see in the PDF whose words you quote")
    for s in reading.sections:  # a paragraph after a block quotation can hang on it
        s.paragraphs = [x for p in s.paragraphs for x in re.split(r"(?<=\S) (?=\[¶ ?\d{1,4}\.?\] )", p)]
    if us_reports.LOST in reading.text:
        doubts.append("some letters of the PDF could not be read: they stand as \ufffd in the text")
    if scanned(page.body):
        doubts.append("CHECK: the words were read by a machine from pictures of the pages, and some letters are wrong: compare each quotation with the PDF")
    for doubt in doubts:
        info(f"WARNING: {doubt}", tool=TOOL)
    if aside:
        info(f"with the decision are printed: {'; '.join(s.part.name for s in aside)}. These are the words of single judges: never quote them as the court", tool=TOOL)
    info(LATER, tool=TOOL)
    return [f"# {title}", *reading.text.split("\n\n")], {"separate_opinions": len(aside), "later_history": LATER, **({"doubts": "; ".join(doubts)} if doubts else {})}


def _no_days(q: Query, state: str) -> None:
    if q.first or q.last:
        die(f"the list of {state} is not asked by days here: leave out --from and --to, and look at the day of each result", EXIT_USAGE, tool=TOOL)


def _plain(words: str) -> list[str]:
    return [w.lower() for w in re.findall(r"\w[\w’'.-]*", words)]


# ---------------- Illinois ----------------

IL = "https://www.illinoiscourts.gov/top-level-opinions/"
IL_COURT = "Illinois courts"
IL_NUMBER = r"20\d\d IL (?:APP\.? ?\([1-5](?:ST|ND|RD|TH|D)\) )?\d{4,7}(?:WC)?(?:-[A-Z]{1,2}){0,2}"
IL_SHOWN = 150  # how many rows the site puts on a page
_IL = "ctl00$ctl04$"
_il_opens = _opener(
    rf"(?:¶ ?\d+ )?(?:(?:PRESIDING|CHIEF|SPECIAL) )*JUSTICE {_WHO}(?:, (?:with whom|joined by) [^:]{{3,200}}?)?, (?P<how>[a-z ,]{{0,60}}(?:concurring|dissenting)[^:]{{0,160}}):",
    r"(?:OPINION|ORDER)(?=$| ¶ ?1\b)",
)


def _il_parse(asked: str) -> str | None:
    if not (m := re.fullmatch(rf"(?:.{{1,160}}?,? )?({IL_NUMBER})", asked, re.I)):
        return None
    m = re.fullmatch(r"(\d{4}) IL (?:APP\.? ?\((\d)\w+\) )?(\S+)", m[1], re.I)
    district = f"App ({m[2]}{'st' if m[2] == '1' else 'd' if m[2] in '23' else 'th'}) " if m[2] else ""  # type: ignore[index]
    return f"{m[1]} IL {district}{m[3].upper()}"  # type: ignore[index]


def _il_form(page: Page) -> dict[str, str]:
    fields = {str(i.get("name")): i.get("value") or "" for i in page.doc.xpath('//input[@type="hidden" and @name]')}
    if "__VIEWSTATE" not in fields or f"{_IL}hdnSortDirection" not in fields:
        _unread(IL_COURT, page.url, "its form is another one")
    return fields


def _il_rows(words: str, first: str = "", last: str = "", *, oldest: bool) -> tuple[list[dict[str, str]], bool]:
    """(the rows of the first page, whether there are more pages). The site looks for the words as one phrase, in the text of the opinions too."""
    page = _get(IL, IL_COURT)
    told = {f"{_IL}txtFilterName": words, f"{_IL}ddlFilterCourtType": "", f"{_IL}ddlFilterType": "", f"{_IL}ddlFilterStatus": "", f"{_IL}hdnSortDirection": "ASC" if oldest else "DESC", "__EVENTARGUMENT": ""}
    if first or last:
        # The fields for the days are there only after this choice; without them the site keeps to the last six months and does not say so.
        page = _results(IL, IL_COURT, {**_il_form(page), **told, f"{_IL}ddlFilterFilingDate": "Custom Date Range", "__EVENTTARGET": f"{_IL}ddlFilterFilingDate"})
        if not page.doc.xpath(f'//input[@name="{_IL}txtFilterFilingFrom"]'):
            _unread(IL_COURT, IL, "no fields for the days")
        span = {f"{_IL}{name}": f"{day[4:6]}/{day[6:]}/{day[:4]}" for name, day in (("txtFilterFilingFrom", first or "19960101"), ("txtFilterFilingTo", last or _law._today8()))}
    else:
        span = {}
    page = _results(IL, IL_COURT, {**_il_form(page), **told, **span, f"{_IL}ddlFilterFilingDate": "Custom Date Range" if span else "Search All Years", "__EVENTTARGET": f"{_IL}btnSearch"})
    rows = []
    for tr in page.doc.xpath('//table[contains(@id, "gvDecisions")]//tr[.//a[contains(@href, "/resources/")]]'):
        cells, link = [" ".join(td.text_content().split()) for td in tr.xpath("./td")], tr.xpath('string(.//a[contains(@href, "/resources/")]/@href)')
        if len(cells) < 6 or not _slashed(cells[2]):
            _unread(IL_COURT, IL, "a row without its day")
        rows.append({"title": cells[0], "id": cells[1], "decision_date": _slashed(cells[2]), "court_of": cells[3], "type": cells[4], "status": cells[5], "url": urljoin(IL, quote(link, safe="/:%?=&()"))})
    if not rows and "No listings were found" not in page.doc.text_content():
        _unread(IL_COURT, IL, "neither results nor the sentence that there are none")
    if any(first and r["decision_date"].replace("-", "") < first or last and r["decision_date"].replace("-", "") > last for r in rows):
        _unread(IL_COURT, IL, "decisions of other days than those asked for")
    return rows, bool(re.search(r"Page\$2\b", page.body.decode("utf-8", "replace")))


def _il_read(number: str) -> Decision:
    def key(text: str) -> str:
        return re.sub(r"[\s.]+", "", text).upper()

    # The search finds the decisions that cite this one as well. They came later, so it stands first among the oldest.
    listed, _ = _il_rows(number, oldest=True)
    rows = [r for r in listed if key(r["id"]) == key(number)]
    if not rows:
        near = [r for r in listed if key(r["id"]).startswith(key(number))]
        other = f". It has {', '.join(dict.fromkeys(r['id'] for r in near))}: ask for that number if you mean it" if near else ""
        die(f"the site of the {IL_COURT} shows no decision {number}{other or '. Numbers of this kind begin in 2011, and the site need not hold every decision, so this does not show that there is none'}", EXIT_NOT_FOUND, tool=TOOL)
    row = rows[-1]
    if len(rows) > 1:
        info(f"WARNING: the site lists {len(rows)} papers with this number, of {', '.join(r['decision_date'] for r in rows)}: the last one is read", tool=TOOL)
    page = _pdf(row["url"], IL_COURT)
    pages, head = _head_of(page, IL_COURT, number)
    if key(number) not in key(head):
        _absent(IL_COURT, number, page.url, "its first pages do not carry the number")
    front = head.partition(" ¶ 1 ")[0]
    if row["decision_date"] not in _days(front):
        info(f"WARNING: the day {row['decision_date']} stands in the list of the site and was not found on the first page of the decision: compare it with the PDF", tool=TOOL)
    apart = len(re.findall(r"\b(?:dissented|concurred)\b[^.]{0,80}?, with (?:partial )?opinion", front)) if row["type"] == "Opinion" else 0
    lines, told = _opinions([_marked(x) for x in pages], page, _il_opens, f"{row['title']}, {row['id']}", apart=apart)
    if row["status"] != "Final":
        info(f"WARNING: the site calls this text \"{row['status']}\": it is not the final one, and a slip opinion can still change", tool=TOOL)
    if row["type"] != "Opinion":
        info("WARNING: this is an order under Rule 23, not a published opinion: it is no precedent, and Rule 23(e) says when it may be cited. Say so in the answer", tool=TOOL)
    return Decision(
        row["id"], row["decision_date"], row["type"], lines, page, row["url"], ".pdf",
        fields={"court": f"{row['court_of']} (Illinois)", "parties": row["title"], "state_of_text": row["status"], "day_read_in": "text" if row["decision_date"] in _days(front) else "list of the site", **told},
    )


def _il_search(q: Query) -> Found:
    if q.words.count('"') not in (0, 2) or q.words.count('"') == 2 and not (q.words.startswith('"') and q.words.endswith('"')) or "*" in q.words:
        die("the search of the Illinois courts takes one phrase and finds it as it stands: give the words that follow each other, without *", EXIT_USAGE, tool=TOOL)
    listed, more = _il_rows(q.words.strip('"'), q.first, q.last, oldest=False)
    rows = [{**{k: v for k, v in r.items() if k != "url"}, "citation_url": r["url"], "ask": r["id"]} for r in listed if re.fullmatch(IL_NUMBER, r["id"], re.I)]
    old = len(listed) - len(rows)
    notes = ([f"the site shows {len(listed)} on its first page and has more: use more words, or --from and --to"] if more else []) + ([f"{old} older ones have no number of this kind, so a person has to open them at {IL}"] if old else [])
    return Found(rows[: q.limit], len(listed), "the newest first", ". ".join(notes))


# ---------------- South Dakota ----------------

SD = "https://ujs.sd.gov/supreme-court/opinions/"
SD_COURT = "Supreme Court of South Dakota"
SD_NUMBER = r"(?:199[6-9]|20\d\d) S\. ?D\. \d{1,3}|(?:199[6-9]|20\d\d) SD \d{1,3}"
_SD_TITLE = re.compile(r"(?:\[Archive\] )?(?P<name>.+?),? (?P<year>\d{4}) ?S\.? ?D\.? ?(?P<number>\d{1,3})\W*", re.I)
_SD_TITLED = r"(?:(?:Retired|Acting|Surrogate|Circuit|Chief|Court|Supreme) )*(?:Justice|Judge)"
_sd_opens = _opener(
    rf"{_WHO}, {_SD_TITLED}(?:, [^()]{{3,120}})? ?\((?P<how>[^()]*(?:concurring|dissenting)[^()]*)\)",
    rf"{_WHO}, {_SD_TITLED}(?: \((?:on reassignment|[^()]*majority[^()]*)\))?\.?(?=$| \[¶)",
)


def _sd_parse(asked: str) -> tuple[int, int] | None:
    m = re.fullmatch(rf"(?:.{{1,160}}?,? )?({SD_NUMBER})", asked, re.I)
    found = re.findall(r"\d+", m[1]) if m else []
    return (int(found[0]), int(found[1])) if found else None


def _sd_rows(asked: dict[str, str]) -> tuple[list[dict[str, str]], int]:
    """(the ten rows of a page of the list, how many there are)."""
    page = _get(f"{SD}?{urlencode(asked)}", SD_COURT)
    rows = []
    for tr in page.doc.xpath('//tr[.//a[contains(@href, "/media/")]]'):
        a = tr.xpath('.//a[contains(@href, "/media/")]')[0]
        title, day = _SD_TITLE.fullmatch(" ".join(a.text_content().split())), _slashed(" ".join(tr.xpath("string(./td[1])").split()))
        if not day:
            _unread(SD_COURT, page.url, "a row without its day")
        if title:  # a few titles have no number
            rows.append({"year": title["year"], "number": title["number"], "name": title["name"], "day": day, "url": urljoin(SD, a.get("href"))})
    told = " ".join(page.doc.text_content().split())
    count = re.search(r"Showing [\d,]+-[\d,]+ of ([\d,]+)", told)
    if rows and not count or not rows and not re.search(r"Supreme Court Opinions", told):
        _unread(SD_COURT, page.url, "no count")
    return rows, int(count[1].replace(",", "")) if count else 0


def _sd_row(year: int, number: int) -> dict[str, str]:
    """The list has ten opinions on a page, the last of the year first, and the archive apart from what is new."""
    for archive in ("true", "false"):
        asked = {"archive": archive, "year": str(year)}
        rows, total = _sd_rows(asked)
        # The numbers fall one by one, so the page of a number can be told; a gap or an opinion filed late moves it a little.
        highest = max((int(r["number"]) for r in rows), default=0)
        guess = (highest - number) // 10 + 1
        pages = dict.fromkeys(p for p in (1, guess, guess - 1, guess + 1) if 1 <= p <= (total + 9) // 10) if highest >= number else {}
        for p in pages:
            got = rows if p == 1 else _sd_rows({**asked, "page": str(p)})[0]
            if found := next((r for r in got if (int(r["year"]), int(r["number"])) == (year, number)), None):
                return found
    die(f"the list of the {SD_COURT} shows no opinion {year} S.D. {number}. It begins in 2006, so this does not show that there is none", EXIT_NOT_FOUND, tool=TOOL)


def _sd_read(ref: tuple[int, int]) -> Decision:
    year, number = ref
    asked = f"{year} S.D. {number}"
    row = _sd_row(year, number)
    page = _pdf(row["url"], SD_COURT)
    pages, head = _head_of(page, SD_COURT, asked)
    if not re.search(rf"\b{year} ?S\. ?D\.? ?{number}\b|\b{year} ?SD ?{number}\b", head[:600]):
        _absent(SD_COURT, asked, page.url, "its first page does not carry the number")
    filed = re.search(r"OPINION FILED:? (\d{1,2}/\d{1,2}/\d{2,4}|[A-Z][A-Za-z]+ \d{1,2}, ?\d{4})", head)
    day = (_slashed(filed[1]) or next(iter(_days(filed[1])), "")) if filed else ""
    if not day or abs(int(day[:4]) - year) > 1:
        _absent(SD_COURT, asked, page.url, "the day of the opinion could not be read in its text")
    if day != row["day"]:
        info(f"the opinion says that it was filed on {day}, and the list of the site has {row['day']}: the day of the opinion is taken", tool=TOOL)
    whole = " ".join(line.text for lines in pages for line in lines)
    votes = re.findall(r"\[¶\d+\.\] [^\[]{0,200}?\b(?:Justice|Judge)s?, (?:dissents?\b|concurs? (?:specially|in part)\b)(?![^\[]{0,40}without (?:writing|opinion))", whole)
    lines, told = _opinions(pages, page, _sd_opens, f"{row['name']}, {asked}", apart=len(votes))
    info("WARNING: this is a slip opinion, \"subject to revision and correction\": the bound volumes of the North Western Reporter are the official text", tool=TOOL)
    return Decision(asked, day, "opinion", lines, page, row["url"], ".pdf", fields={"court": SD_COURT, "parties": row["name"], "state_of_text": "slip opinion", "day_on_list": row["day"], **told})


def _sd_search(q: Query) -> Found:
    _no_days(q, "South Dakota")
    words = _plain(q.words)
    rows: list[dict[str, str]] = []
    total = 0
    # The site takes one word as enough. It is asked for the longest, and the others are looked for in the names that it gives.
    for archive in ("false", "true"):
        got, count = _sd_rows({"keywords": max(words, key=len), "archive": archive})
        rows += got
        total += count
    fit = [r for r in rows if all(w in r["name"].lower() for w in words)]
    note = f"the site has {total} with \"{max(words, key=len)}\", and only the {len(rows)} newest were looked through: use a rarer word" if total > len(rows) else ""
    return Found([
        {"id": f"{r['year']} S.D. {r['number']}", "date_on_list": r["day"], "title": r["name"], "citation_url": r["url"], "ask": f"{r['year']} S.D. {r['number']}"} for r in fit[: q.limit]
    ], len(fit), "the newest first", note)


# ---------------- Maine ----------------

ME = "https://www.courts.maine.gov/courts/sjc/"
ME_COURT = "Supreme Judicial Court of Maine"
ME_NUMBER = r"(?:199[7-9]|20\d\d) ME \d{1,3}"
ME_ADDRESS = r"//www\.courts\.maine\.gov/courts/sjc/lawcourt/20\d\d/(\d\dme\d{3})\.pdf"
_ME_TITLED = r"(?:[ACRS]\.)*J\."
_me_opens = _opener(
    rf"{_WHO}, {_ME_TITLED}(?:, (?:with whom|joined by) .{{3,200}}?)?, (?P<how>(?:concurring|dissenting)[^.\[]{{0,160}})(?:\.|$)",
    rf"{_WHO}, {_ME_TITLED}(?:\^\d+|\*)?(?=$| \[¶)",
)


def _me_parse(asked: str) -> tuple[int, int] | None:
    if address := re.search(ME_ADDRESS, asked, re.I):
        return 2000 + int(address[1][:2]), int(address[1][4:])
    m = re.fullmatch(rf"(?:.{{1,160}}?,? )?({ME_NUMBER})", asked, re.I)
    found = re.findall(r"\d+", m[1]) if m else []
    return (int(found[0]), int(found[1])) if found else None


def _me_read(ref: tuple[int, int]) -> Decision:
    year, number = ref
    asked, url = f"{year} ME {number}", f"{ME}lawcourt/{year}/{year % 100:02d}me{number:03d}.pdf"
    if year < 2019:
        die(f"the site of the {ME_COURT} keeps its opinions at these addresses since 2019, so Fazan cannot read {asked} there. For old cases see: fazan law us-cases --help", EXIT_NOT_FOUND, tool=TOOL)
    page = _pdf(url, ME_COURT)
    pages, head = _head_of(page, ME_COURT, asked)
    if not re.search(rf"Decision: ?{asked}\b", head):
        _absent(ME_COURT, asked, url, "its first page does not carry the number")
    decided = re.search(r"\bDecided: ?([A-Z][a-z]+ \d{1,2}, \d{4})", head)
    day = next(iter(_days(decided[1])), "") if decided else ""
    if not day:
        _absent(ME_COURT, asked, url, "the day of decision could not be read in its text")
    if revised := re.search(r"\b(?:Revised|Corrected|As amended)\b:? ?[^.]{0,40}", head[:600]):
        info(f"WARNING: the first page says: {revised[0].strip()}", tool=TOOL)
    # "Majority: KITE, J. Concurrence: ROPE, J. Dissent: KNOT, J." stand under the names of the panel.
    apart = len(re.findall(r"\b(?:Dissent|Concurrence|Concurring|Dissenting)\b[^:.\[]{0,60}: ?(?=[A-Z]{2})", head.partition("[¶1]")[0]))
    lines, told = _opinions(pages, page, _me_opens, asked, apart=apart)
    first = next((n for n, line in enumerate(lines) if n > 1 and line.startswith("## ")), len(lines))
    named = re.search(r"\bPanel: ?.*?\bJJ?\.(?:\^\d+|\*)? (.{5,300})$", " ".join(lines[2:first]))
    name = named[1] if named else ""
    if name:
        lines[0] = f"# {name}, {asked}"
    return Decision(asked, day, "opinion", lines, page, url, ".pdf", fields={"court": ME_COURT, **({"parties": name} if name else {}), **told})


def _me_search(q: Query) -> Found:
    die(f"the list of opinions of the {ME_COURT} does not reach programs whole, so Fazan does not search there: ask the user to look at {ME}opinions.html, and read the decision here by its number, such as 2024 ME 10", EXIT_USAGE, tool=TOOL)


# ---------------- Washington State ----------------

WA = "https://www.courts.wa.gov/opinions/"
WA_COURT = "Washington State courts"
WA_NUMBER = r"\d{2,3},?\d{3}-\d(?:-(?:III|II|I))?"
WA_ADDRESS = r"//www\.courts\.wa\.gov/opinions/(?:index\.cfm\?(?:[^#\s]*&)?filename=|pdf/)(\d{6,7})(?!\d)"
_WA_TITLED = r"(?:[ACPS]\. ?)*J\.(?: ?P\. ?T\.)?"
_wa_opens = _opener(
    rf"{_WHO}, {_WA_TITLED}(?:\^\d+|\*)? ?\((?P<how>[^()]*(?:concurring|dissenting)[^()]*)\)",
    rf"{_WHO}, {_WA_TITLED}(?:\^\d+|\*)? ?[—–-]",
)


def _wa_parse(asked: str) -> str | None:
    """The docket number without its signs: 101,576-3 is 1015763."""
    if address := re.search(WA_ADDRESS, asked, re.I):
        return address[1]
    m = re.fullmatch(rf"(?:.{{1,160}}?,? )?(?:Nos?\. ?)?({WA_NUMBER})", asked, re.I)
    return re.sub(r"\D", "", re.sub(r"-I+$", "", m[1].upper())) if m else None


def _wa_read(digits: str) -> Decision:
    asked = f"{digits[:-1]}-{digits[-1]}"
    sheet = _get(f"{WA}index.cfm?{urlencode({'fa': 'opinions.showOpinion', 'filename': f'{digits}MAJ'})}", WA_COURT)
    told = " ".join(lines_of(sheet.doc.xpath("//body")[0]))
    if "requested opinion can not be found" in told:
        die(f"the site of the {WA_COURT} has no opinion for No. {asked}. It holds those filed since 2013 or so, and takes some away, so this does not show that there is none", EXIT_NOT_FOUND, tool=TOOL)
    said = re.search(r"Docket Number: \|? ?([\d,]+-\d)\b.*?Title of Case: \|? ?(.+?) \|? ?File Date: \|? ?(\d\d/\d\d/\d{4})", told)
    link = next((x for x in sheet.doc.xpath("//a/@href") if re.match(r"/opinions/pdf/.+\.pdf$", x, re.I)), "")
    if not said or not link or re.sub(r"\D", "", said[1]) != digits:
        die(f"the site of the {WA_COURT} answered in a form this command does not know, which says nothing about No. {asked}: {sheet.url}", EXIT_UPSTREAM, tool=TOOL)
    name, day = said[2].strip(" |"), _slashed(said[3])
    page = _pdf(urljoin(WA, quote(link, safe="/%")), WA_COURT)
    pages, head = _head_of(page, WA_COURT, asked)
    if not re.search(rf"(?<!\d){digits[:-4]},?{digits[-4:-1]}-{digits[-1]}(?!\d)", head):
        _absent(WA_COURT, asked, page.url, "its first pages do not carry the number")
    court = re.search(r"Supreme Court|Court of Appeals(?: Division (?:III|II|I)\b)?", told[told.find("Opinion Information Sheet") :])
    apart = len(re.findall(r"\b(?:Dissent|Concurrence|Concurring|Concur)\w*(?: in [\w ]{2,30})? Author\b", told))
    lines, more = _opinions(pages, page, _wa_opens, f"{name}, No. {asked}", apart=apart, clerk="dissent" if re.search(r"\bDissent(?:ing|ed)?(?: in part)?:", told) else "")
    if day not in _days(head):
        info(f"WARNING: the day {day} stands on the information sheet of the site and was not found on the first pages of the decision: compare it with the PDF", tool=TOOL)
    if re.search(r"ORDER (?:AMENDING|PUBLISHING|GRANTING|DENYING|WITHDRAWING|MODIFYING|CHANGING|CORRECTING)|\bORDER\b[^.]{0,80}\b(?:RECONSIDERATION|PUBLISH)", head):
        info("WARNING: an order that came later, such as one that amends the opinion, is printed before it: read what it changes before you quote", tool=TOOL)
    if replaced := "has since been revised for publication" in head:
        info("WARNING: the court says that this slip opinion \"has since been revised for publication\". The official text stands in the printed reports, and words can differ", tool=TOOL)
    else:
        info("WARNING: this is a slip opinion: the court can still change it", tool=TOOL)
    limits = bool(re.search(r"UNPUBLISHED OPINION|\bunpublished\b", re.sub(r"NOTICE: SLIP OPINION.{0,2500}?is linked there\.?|that is linked there", "", head)))
    if limits:
        info("WARNING: an unpublished opinion of the Court of Appeals is no precedent; General Rule 14.1 says when it may be cited. Say so in the answer", tool=TOOL)
    return Decision(
        f"No. {asked}", day, "unpublished opinion" if limits else "opinion", lines, page, sheet.url, ".pdf",
        fields={
            "court": f"{court[0] if court else 'Appeal court'} (Washington State)", "parties": name, "state_of_text": "slip opinion, since revised for the official reports" if replaced else "slip opinion",
            "day_read_in": "text and information sheet" if day in _days(head) else "information sheet of the site", **more,
        },
    )


def _wa_search(q: Query) -> Found:
    this = int(_law._today8()[:4])
    first, last = int((q.first or f"{this}")[:4]) if q.first else int((q.last or f"{this}")[:4]), int((q.last or f"{this}")[:4])
    if first < 2013 or last - first > 2:
        die("the lists of Washington State are read a year at a time, from 2013 on: ask for three years at most, with --from and --to", EXIT_USAGE, tool=TOOL)
    words, rows = _plain(q.words), []
    for year in range(last, first - 1, -1):
        for level, name in (("S", "Supreme Court"), ("C", "Court of Appeals, published")):
            page = _get(f"{WA}index.cfm?{urlencode({'fa': 'opinions.byYear', 'fileYear': year, 'crtLevel': level, 'pubStatus': 'PUB'})}", WA_COURT)
            found = page.doc.xpath('//tr[./td//a[contains(@href, "showOpinion")]]')
            if not found and f"{year}" not in page.doc.text_content():
                _unread(WA_COURT, page.url, "no list of the year")
            for tr in found:
                cells = [" ".join(td.text_content().split()) for td in tr.xpath("./td")]
                number, day = next((c for c in cells if re.match(r"[\d,]+-\d\b", c)), ""), next(iter(_days(cells[0])), "")
                if len(cells) < 4 or not number or not day:
                    _unread(WA_COURT, page.url, "a row without its number or day")
                title = cells[-2].lstrip("* ")
                if all(w in title.lower() for w in words) and not (q.first and day.replace("-", "") < q.first or q.last and day.replace("-", "") > q.last):
                    number = re.match(r"[\d,]+-\d", number)[0].replace(",", "")  # type: ignore[index]
                    rows.append({"id": f"No. {number}", "decision_date": day, "title": title[:200], "court_of": name, "citation_url": urljoin(WA, tr.xpath('string(.//a[contains(@href, "showOpinion")]/@href)')), "ask": number})
    rows.sort(key=lambda r: r["decision_date"], reverse=True)
    return Found(rows[: q.limit], len(rows), "the newest first", f"names of {first if first == last else f'{first} to {last}'} were looked through; unpublished opinions are not in these lists")


COURTS = {
    "us-il": Court(
        "Courts of Illinois", "English", "yes, once the site calls it Final: the state publishes its Official Reports there",
        "Illinois Courts (https://www.illinoiscourts.gov)", "No terms of reuse found", "2019 IL 123186", _il_parse, _il_read, _il_search,
        "the words are one phrase, found as it stands in the name or in the text of the opinion",
    ),
    "us-sd": Court(
        "Supreme Court of South Dakota", "English", "no: the bound volumes of the North Western Reporter are official",
        "South Dakota Unified Judicial System (https://ujs.sd.gov)", "No terms of reuse found", "2009 S.D. 41", _sd_parse, _sd_read, _sd_search,
        "all the words are in the name of the case, not in the opinion",
    ),
    "us-me": Court(
        "Supreme Judicial Court of Maine", "English", "not said: published by the court",
        "State of Maine Judicial Branch (https://www.courts.maine.gov)", "No terms of reuse found", "2024 ME 10", _me_parse, _me_read, _me_search,
        "no search here, only reading by number, from 2019 on: the list of the court does not reach programs whole",
    ),
    "us-wa": Court(
        "Courts of Washington State", "English", "no: these are slip opinions, and the printed Washington Reports are official",
        "Washington State Courts (https://www.courts.wa.gov/opinions/)", "No terms of reuse found", "101576-3", _wa_parse, _wa_read, _wa_search,
        "all the words are in the name of the case, not in the opinion; without days, this year only",
    ),
}
