"""Judgments of the courts of Ireland, from the site of the Courts Service: `fazan law courts search|text ie ...`.

One neutral citation can hold several judgments, each of one judge in a PDF of its own. So one judgment is read at a time, and where there are
several the reader chooses. The page of the site names the judges who agreed with a judgment, but not always, and it can leave a dissent
without any mark: a judgment is taken for that of the court only when the page shows a majority for it, or when it is the only one.

The terms let judgments be used again, and the Courts Service "reserves the right to block" automated agents. Requests go out one after the
other, slowly, under Fazan's own name, and a refusal ends the run.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any
import unicodedata
from urllib.parse import urlencode, urljoin

from fazan import _law, doubts
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info
from fazan.const_courts import BELOW, OWN, TOOL, Court, Decision, Found, Page, Query, _absent, _unread
from fazan.pdfium import Cuts

IE = "https://judgments.courts.ie/judgments"
IE_COURT = "courts of Ireland"
IE_SHOWN = 20  # results on a page
_CODES = {
    "IESCDET": "Supreme Court", "IESC": "Supreme Court", "IECA": "Court of Appeal", "IECCA": "Court of Criminal Appeal", "IEHC": "High Court", "IECCC": "Central Criminal Court", "IECC": "Circuit Court", "IEDC": "District Court",
}
_RANK = {"Supreme Court": 3, "Court of Appeal": 2, "Court of Criminal Appeal": 2}  # the others are courts of first instance here
IE_CITATION = rf"\[(?:19|20)\d\d\] (?:{'|'.join(_CODES)}) \d{{1,4}}"
IE_ADDRESS = r"//(?:judgments|www)\.courts\.ie/judgments/(\d+)(?![\w-])"
_FILE_ADDRESS = r"//(?:judgments|www)\.courts\.ie/judgments/documents/\d+"
_INTERVAL = 3.0

_MONTHS = list(_law.MONTHS)[:12]
_DAY = re.compile(rf"\b(\d{{1,2}})\s?(?:st|nd|rd|th)?,?\s+(?:day\s+of\s+)?({'|'.join(_MONTHS)}),?\s+(\d{{4}})\b", re.I)
_TITLED = r"(?:C\. ?J|J|P)\.?"
_PANEL = re.compile(rf"(?:(?:Mr|Ms|Mrs)\.? (?:Justice )?)?([^\W\d_][^\d,;:()]{{1,40}}?),? {_TITLED}")
# "JUDGMENT of Mr. Justice Kite delivered on ...", "Judgment delivered on the 19th day of January 2015, by Kite P.", "JOINT JUDGMENT of ..."
_OPENS = re.compile(r"(?:(?:\[?redacted\]?|unapproved|revised|corrected|joint|ex[- ]tempore|dissenting|concurring|separate|composite) )*(?:judgment|ruling|determination|decision)\b(?=.{0,160}\b(?:delivered|given|dated)\b|:? (?:of|by) (?:the )?(?:(?:Mr|Ms|Mrs)\.? |Chief |President )?(?:Justice|the Court)\b)", re.I)
_ORDER = re.compile(r"\b(?:unapproved|redact(?:ed|ions?)|revised|corrected|addendum|corrigendum)\b", re.I)
_CHANGED = re.compile(
    r"[^.]{0,120}\b(?:this|the present) (?:\w+ ){0,2}(?:judgment|ruling|version)(?: \w+){0,4} (?:revised|corrected|amended|redacted|anonymi[sz]ed)\b[^.]{0,80}"
    r"|[^.]{0,80}\bthis (?:(?:revised|corrected|amended|redacted) )+(?:judgment|version|ruling)\b[^.]{0,80}", re.I
)
_PARTS_WAY = r"(?:dissent|(?:cannot|can not|unable to|do not|not able to|regret that I do not) (?:\w+ ){0,3}(?:agree|concur|join|share)|disagree|differ|part company)"
_COURTS_BELOW = r"(?:High Court|Court of Appeal|Circuit Court|District Court|Special Criminal Court|trial judge|trial court)"
_BELOW_HEAD = re.compile(
    rf"\W*(?:(?:\d+|[IVX]+|[A-Z])[.)]? )?(?:the )?(?:(?:(?:judgments?|decisions?|rulings?|orders?|findings?|reasoning|determination|approach) (?:of|in|under appeal of|by) the (?:learned )?{_COURTS_BELOW}(?: judge)?"
    rf"|{_COURTS_BELOW}(?: judge)?(?:['’]s)? (?:judgments?|decisions?|rulings?|orders?|findings?|reasoning|determination|approach)|(?:judgment|decision|ruling|order) (?:under appeal|appealed(?: against| from)?)))\W*", re.I
)
_COMMON = frozenset("and anor ors the of for ireland attorney general director public prosecutions people dpp minister justice equality others another ltd limited plc dac company bank county council board commissioner state limited matter in re no".split())


def _plain(text: str) -> str:
    """Names as they can be compared: O’Donnell and O'Donnell, Mac Menamin and MacMenamin are the same."""
    return re.sub(r"[^a-z]", "", "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c)))


def _judges(told: str) -> list[str]:
    """The judges of a list such as "Hogan J., O'Donnell C.J."; the page writes "O'Donnell J; Dunne J." too."""
    return [part for x in re.split(r"[,;]", told) if (part := " ".join(x.split()))]


def _name(judge: str) -> str:
    return _plain(re.sub(rf"\s{_TITLED}$", "", judge.strip()))


def _days(text: str) -> list[str]:
    return [f"{y}-{_MONTHS.index(m.lower()) + 1:02d}-{int(d):02d}" for d, m, y in _DAY.findall(text)]


def _said(el: Any, path: str = ".") -> str:
    return " ".join(str(el.xpath(f"string({path})")).split())


@dataclass(frozen=True)
class _File:
    """One judgment on the page of a decision."""

    number: str
    judges: str
    label: str  # Judgment, Determination
    agree: list[str]
    dissent: list[str]
    marked: bool  # the site itself calls this one a dissent
    pdf: str
    other: str  # the kinds of file, when there is no PDF
    detail: str


@dataclass(frozen=True)
class _Record:
    citation: str
    court: str
    title: str
    day: str
    published: str
    status: str
    result: str
    records: list[tuple[str, str]]
    panel: list[str]
    files: list[_File]
    others: int
    summary: bool
    page: Page
    url: str


# ---------------- the site ----------------


def _ie_get(url: str) -> Page:
    status, body, headers, final = cached_get(url, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=_INTERVAL, tool=TOOL)
    if status in (401, 403, 429, 503):
        die(f"the site of the {IE_COURT} refused this program (HTTP {status}). The Courts Service may block automated agents, and Fazan does not go around that: ask the user to open {url}", EXIT_UPSTREAM, tool=TOOL)
    if status == 404:
        die(f"the site of the {IE_COURT} has no page {url}, which does not show that there is no such decision", EXIT_NOT_FOUND, tool=TOOL)
    doc = _law._html_doc(body, headers) if status == 200 and body.strip() else None
    if doc is None:
        die(f"the site of the {IE_COURT} answered HTTP {status} without a page, which says nothing about its decisions: {url}", EXIT_UPSTREAM, tool=TOOL)
    return Page(body, headers[RETRIEVED_AT], final, doc)


def _rows(asked: dict[str, str]) -> tuple[list[dict[str, str]], int]:
    """(the first page of results, how many there are)."""
    page = _ie_get(f"{IE}?{urlencode(asked)}")
    count, listed = _said(page.doc, '//*[@id="result-count"]').replace(",", ""), page.doc.xpath('//ul[@id="judgments-list"]/li')
    if count == "0" and not listed and re.search(r"No results match your (?:filters|search)\.", page.doc.text_content()):
        return [], 0
    rows = []
    for li in listed:
        told = _said(li)
        link = re.match(r"/judgments/(\d+)(?:\?|$)", li.xpath('string(.//a[contains(@class, "card-title")]/@href)'))
        day = next(iter(li.xpath('.//span[contains(., "Delivered:")]/time/@datetime')), "")
        cited = re.search(r"Neutral citation: (\[\d{4}\] [A-Z]+ \d+)(?: |$)", told)
        court = re.search(rf"Jurisdiction: ({'|'.join(sorted(set(_CODES.values()), key=len, reverse=True))})\b", told)
        if not link or not re.fullmatch(r"\d{4}-\d\d-\d\d", day) or not court:
            _unread(IE_COURT, page.url, "a row without its address, court or day")
        judges = re.search(r"Judges?: (.+?) Delivered:", told)
        url = f"{IE}/{link[1]}"  # type: ignore[index]
        rows.append({
            "id": cited[1] if cited else f"page {link[1]}", "decision_date": day, "title": _said(li, './/a[contains(@class, "card-title")]'), "court_of": court[1], "judges": judges[1] if judges else "",  # type: ignore[index]
            "type": _said(li, './/*[contains(@class, "courts-result-card__type")]'), "citation_url": url, "ask": cited[1] if cited else url,
        })
    if not count.isdigit() or not rows or len(rows) != min(int(count), IE_SHOWN):
        _unread(IE_COURT, page.url, f"{count or 'no'} results, {len(rows)} rows")
    return rows, int(count)


def _files(page: Page) -> tuple[list[_File], int]:
    """(the judgments, how many other papers stand beside them). The summary for the press stands in a place of its own and is not read."""
    files, others = [], 0
    for section in page.doc.xpath('//section[contains(@class, "courts-document-list")]'):
        main = section.get("aria-labelledby") == "main-documents-heading"
        for li in section.xpath('.//ul[contains(@class, "courts-document-list__items")]/li'):
            if not main:
                others += 1
                continue
            cells = li.xpath('./div[contains(@class, "row")]/div')
            links = {_said(a, './/*[contains(@class, "courts-file-link__text")]').upper(): a.get("href") for a in li.xpath('.//a[contains(@class, "courts-file-link")]')}
            number = next((m[1] for link in links.values() if (m := re.match(r"/judgments/documents/(\d+)", link or ""))), "")
            label = _said(li, './/*[contains(@class, "courts-document-list__label")]')
            if not number or not label:
                _unread(IE_COURT, page.url, "a judgment without its file")
            by = _cell(cells, "Judge")
            views: dict[str, list[str]] = {"concur": [], "dissent": []}
            marked = False
            view = _cell(cells, "Concur / dissent")
            for m in re.finditer(r"(Concurring|Dissenting)(.*?)(?=Concurring|Dissenting|$)", view):
                if m[1] == "Dissenting" and not _judges(m[2]):
                    marked = True
                views["concur" if m[1] == "Concurring" else "dissent"] += _judges(m[2])
            if view and not marked and not any(views.values()):
                marked = bool(re.search("dissent", view, re.I))
            files.append(_File(
                number, by, label, views["concur"], views["dissent"], marked, links.get("PDF") or "", ", ".join(k for k in links if k != "PDF"),
                " ".join(_said(d) for d in li.xpath('.//*[contains(@class, "courts-document-list__detail")]')),
            ))
    return files, others


def _cell(cells: list[Any], name: str) -> str:
    """What a cell of the list says, without its label, which stands there twice: for screens and for readers."""
    for c in cells:
        if (told := _said(c)).startswith(f"{name}:"):
            return re.sub(rf"^(?:{re.escape(name)}: ?)+", "", told)
    return ""


def _record(number: str) -> _Record:
    url = f"{IE}/{number}"
    page = _ie_get(url)
    pairs = [(_said(dt), _said(dt, "./following-sibling::dd[1]")) for dt in page.doc.xpath('//*[contains(@class, "courts-metadata")]//dt')]
    told = dict(pairs)

    def day(label: str) -> str:
        return next((d for dt in page.doc.xpath('//*[contains(@class, "courts-metadata")]//dt') if _said(dt) == label for d in dt.xpath("./following-sibling::dd[1]/time/@datetime")), "")

    files, others = _files(page)
    cited, court, delivered = told.get("Neutral citation", ""), told.get("Jurisdiction", ""), day("Date delivered")
    if court not in _CODES.values() or not re.fullmatch(r"\d{4}-\d\d-\d\d", delivered):
        _absent(IE_COURT, f"with the page {number}", url, "the page names no court or no day of delivery")
    if not files:
        die(f"the page of the {IE_COURT} shows no text of this decision, so nothing was saved: {url}", EXIT_UPSTREAM, tool=TOOL)
    return _Record(
        cited, court, _said(page.doc, "//h1"), delivered, day("Date published"), told.get("Status", ""), told.get("Result", ""), [(k, v) for k, v in pairs if k.endswith("record number") and v],
        _judges(told.get("Composition of the Court", "")), files, others, bool(page.doc.xpath('//*[@aria-labelledby="summary-documents-heading"]')), page, url,
    )


# ---------------- which judgment ----------------


def _ie_parse(asked: str) -> tuple[str, str, str] | None:
    """(kind, number, judge)."""
    if re.search(_FILE_ADDRESS, asked, re.I):
        return "file", asked, ""
    asked, _, which = asked.partition("#")
    if m := re.search(rf"{IE_ADDRESS}(?:\S*)(.*)", asked, re.I):
        return "page", m[1], f"#{which}" if which else m[2].strip(" ,")
    m = re.fullmatch(rf"(?:.{{1,200}}?,? )?({IE_CITATION})(?:,? (?:per )?([^\W\d_][^\[\]\d]{{1,80}}))?", asked.strip(), re.I)
    return ("citation", m[1].upper(), f"#{which}" if which else (m[2] or "").strip()) if m else None


def _choose(record: _Record, judge: str) -> _File:
    asked = record.citation or record.url
    if judge.startswith("#"):
        found = [f for f in record.files if f.number == judge[1:]]
    elif judge:
        name = _name(judge)
        found = [f for f in record.files if [_name(j) for j in _judges(f.judges)] == [name]] or [f for f in record.files if name in (_name(j) for j in _judges(f.judges))]
    else:
        found = record.files
    if len(found) == 1:
        return found[0]
    names = [f.judges for f in record.files]
    known = "; ".join(
        f"{f.label} of {f.judges or 'the court'}{', marked as a dissent' if f.marked else f', with {', '.join(f.agree)}' if f.agree else ''} (ask with \"{asked} {f.judges if f.judges and names.count(f.judges) == 1 and len(_judges(f.judges)) == 1 else '#' + f.number}\")"
        for f in record.files
    )
    if not found:
        die(f"{asked} has no judgment {judge}. It has: {known}", EXIT_NOT_FOUND, tool=TOOL)
    die(f"{asked} has {len(record.files)} judgments, and one judge does not speak for the others. Read the one you need, and see who agreed: {known}", EXIT_USAGE, tool=TOOL)
    raise AssertionError


# ---------------- the text ----------------


def _paragraphs(text: str) -> list[str]:
    """The lines of the PDF put together again. Its empty lines tell nothing: they stand inside sentences too."""
    lines, page = [], 0
    for line in (" ".join(x.split()) for x in text.replace("\f", "\n").splitlines()):
        if not line or re.fullmatch(r"(?:.{0,60}\b)?Page \d+ of \d+|[-–] ?\d+ ?[-–]", line, re.I):
            continue
        if re.fullmatch(r"\d{1,3}", line) and int(line) in (page + 1, page + 2):  # the number of a page
            page = int(line)
            continue
        lines.append(line)
    # How long a full line is: half of all the letters stand in lines at least so long, however many short ones a short decision has.
    longest = sorted(map(len, lines), reverse=True)
    full = 0.72 * next((n for i, n in enumerate(longest) if sum(longest[: i + 1]) * 2 >= sum(longest)), 0)
    out: list[str] = []
    before = ""
    for line in lines:
        begins = re.match(r"\d{1,3}\.(?:\d{1,3}\.?)*(?: |$)|\([a-z]{1,4}\) ", line) and not re.search(r"\b(?:ss?|para|paras|art|no|nos|section|paragraph|article|of|at|and|to)\.?$|,$", before, re.I)
        # A line that goes on is full, so a short one without a full stop is a heading. One that names a speaker is a heading after any line.
        heading = len(line) < full and _is_heading(line) and (re.search(r"[.:;?!”\"]$|\b\d{4}$", before) or doubts._by_party(line) or doubts._by_court(line) or _BELOW_HEAD.fullmatch(line))
        if before and re.fullmatch(r"\d{1,3}\.|\(?[a-z]{1,4}\)", before):
            out[-1] += f" {line}"
        elif before and (len(before) >= full and not begins and not heading and not _OPENS.match(line) or len(before) > 25 and re.match("[a-z]{2}", line) and not re.search(r"[.:;?!”\"]$", before)):
            out[-1] += f" {line}"
        else:
            out.append(line)
        before = line
    return out


def _is_heading(line: str) -> bool:
    return len(line) < 110 and bool(re.match(r"\W*[\dA-Z]", line)) and not re.search(r"[.,;:?!”\"]$", line) and bool(re.search(r"[^\W\d_]{3}", line))


def _parted(lines: list[str], after: str) -> list[str]:
    """Headings above the parts that tell what the court below said, and `after` where such a part ends."""
    out: list[str] = []
    below = False
    for line in lines:
        if _is_heading(line) and _BELOW_HEAD.fullmatch(line):
            out += [BELOW]
            below = True
        elif below and _is_heading(line):
            out.append(after)
            below = False
        out.append(line)
    return out


def _against(text: str, names: set[str]) -> str:
    """The first sentence in which a judge parts from the others, "" when none was found. To part from the judge below is no dissent."""
    whole = re.sub(r"\b(C\. ?J|JJ?|P|s|ss|v|No)\.(?= )", lambda m: m[1].replace(".", ""), text)  # the full stop of "Dunne J." ends no sentence
    for sentence in re.split(r"(?<=[.;?!])\s", whole):
        if not re.search(rf"\b(?:I|we)\b.{{0,80}}?\b{_PARTS_WAY}\b", sentence, re.I):
            continue
        others = {_plain(w) for name in re.findall(r"([^\W\d_][\w'’ -]{1,30}?),? (?:CJ|JJ?|P)\b", sentence) for w in (name, name.split()[-1])}
        if others & names or re.search(r"\b(?:I|we) (?:\w+ ){0,4}dissent|\bmajority\b|\bcolleagues?\b", sentence, re.I):
            return " ".join(sentence.split())[:300]
    return ""


def _heading(how: str, who: str) -> str:
    return f"## {how}, {who} (heading added by Fazan)"


DISSENT, ONE = "Dissent or disagreement", "Judgment of one judge of several"


def _ie_read(ref: tuple[str, str, str]) -> Decision:
    kind, number, judge = ref
    if kind == "file":
        die(f"this is the address of a file, which does not tell the day, the status or the other judgments. Give the neutral citation, such as [2021] IESC 12, or the address of the page of the decision, such as {IE}/12345", EXIT_USAGE, tool=TOOL)
    if kind == "citation":
        rows = [r for r in _rows({"neutralCitation": number})[0] if r["id"] == number]
        if not rows:
            die(f"the site of the {IE_COURT} shows no decision {number}. It need not hold every decision, so this does not show that there is none", EXIT_NOT_FOUND, tool=TOOL)
        if len(rows) > 1:
            die(f"the {IE_COURT} have more than one decision with the number {number}: " + "; ".join(f"{r['title'][:80]}, {r['judges'] or r['type']}, {r['decision_date']} (ask with \"{r['citation_url']}\")" for r in rows), EXIT_USAGE, tool=TOOL)
        record = _record(rows[0]["citation_url"].rsplit("/", 1)[1])
        if record.citation != number:
            _absent(IE_COURT, number, record.url, f"it is headed {record.citation or 'without a citation'}")
    else:
        record = _record(number)
    asked = record.citation or f"page {number}"
    if (code := re.match(r"\[\d{4}\] ([A-Z]+) ", record.citation)) and _CODES.get(code[1], record.court) != record.court:
        _absent(IE_COURT, asked, record.url, f"its number is not one of the {record.court}")
    file = _choose(record, judge)
    if not file.pdf:
        die(f"the site has this judgment only as {file.other or 'another file'}, which Fazan does not read, so nothing was saved. A person can open it: {record.url}", EXIT_UPSTREAM, tool=TOOL)
    pdf_url = urljoin(IE, file.pdf)
    status, body, headers, final = cached_get(pdf_url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=_INTERVAL, tool=TOOL)
    if status != 200 or not body.lstrip().startswith(b"%PDF"):
        die(f"the site of the {IE_COURT} answered HTTP {status} without a PDF, which says nothing about the decision; Fazan does not go around a refusal: {record.url}", EXIT_UPSTREAM, tool=TOOL)
    lines = _paragraphs((cuts := Cuts()).plain(_law.pdf_text(body)))
    if sum(map(len, lines)) < 300:
        die(f"the PDF of {asked} holds pictures of pages and no text, so nothing was saved. A person can read it there: {pdf_url}", EXIT_UPSTREAM, tool=TOOL)
    # A line of the front can go on in the next one, so the opening is looked for in a few of them.
    opens = next((n for n, line in enumerate(lines[:80]) if _OPENS.match(line)), None)
    front = " ".join(lines[: (opens + 2 if opens is not None else 25)])[:4000]
    same = {" ".join(c.split()) for c in re.findall(rf"\[\d{{4}}\]\s*{code[1]}\s*\d+", front)} if code else set()
    named = any(re.sub(r"\W", "", c) == re.sub(r"\W", "", record.citation) for c in same)
    if same and not named and (own := re.search(r"Neutral Citation(?: Number| No)?\W{0,4}(\[\d{4}\]\s*[A-Z]+\s*\d+)", front, re.I)):
        _absent(IE_COURT, asked, record.url, f"its text is headed {own[1]}")
    days = _days(front)
    opening = _days(" ".join(lines[opens : opens + 2])) if opens is not None else []
    in_text = record.day in days
    if not in_text:
        info(f"WARNING: the day of delivery, {record.day}, stands on the page of the site and not at the head of the text{f', which has {opening[0]}' if opening else ''}: compare it with the PDF", tool=TOOL)
    authors = _judges(file.judges)
    if authors and not any(_name(j) in _plain(front) or _plain(j.split()[0]) in _plain(front) for j in authors):
        info(f"WARNING: the site gives this judgment to {file.judges}, and that name was not found at the head of the text: see whose words you quote", tool=TOOL)

    # Whose words these are.
    seated = {_name(m[1]) for line in lines[:opens or 0] if (m := _PANEL.fullmatch(line))}
    everyone = {_name(j) for f in record.files for j in (*_judges(f.judges), *f.agree, *f.dissent)}
    panel = max((everyone, seated | everyone if len(seated) > 1 else set(), {_name(j) for j in record.panel} | everyone if record.panel else set()), key=len)
    known = bool(record.panel) or len(seated) > 1
    behind = {_name(j) for j in (*authors, *file.agree)}
    title = lines[opens] if opens is not None else ""
    collegial = record.court in _RANK or len(record.files) > 1
    words = " ".join(lines[opens or 0 :])  # a judge says so at the beginning or at the end; in between others are quoted
    against = _against(words if len(words) < 9000 else f"{words[:6000]} . {words[-3000:]}", panel - {_name(j) for j in authors}) if collegial and authors else ""
    majority = known and len(behind) * 2 > len(panel)
    who = f"{file.judges or 'judge not named'}, {asked}"
    later, beside = _same_case(record)
    apart = [_heading(DISSENT, who)] if file.marked or re.search(r"\bdissenting\b", title, re.I) or against and not majority else []
    if not apart and authors and not majority and (len(record.files) > 1 or beside and record.court in _RANK):
        apart = [_heading(ONE, who)]
    if apart:
        info(f"WARNING: {who}: {'this judgment parts from the others' if DISSENT in apart[0] else 'nothing on the page shows that a majority agreed with this judgment'}. Never quote it as the court; name the judge, and say that it is a dissent where it is one", tool=TOOL)
    if against:
        info(f"WARNING: the judge parts from others here: \"{against}\"", tool=TOOL)
    if len(record.files) > 1:
        info(f"this decision has {len(record.files)} judgments ({'; '.join(f.judges or f.label for f in record.files)}). The site can leave a dissent without a mark, so read the others before you say what the court held", tool=TOOL)
    elif record.court in _RANK and authors and not majority and not apart:
        info("the page shows this judgment alone and does not say who agreed. A dissent can have a number of its own: read how it ends", tool=TOOL)
    out = [*apart]
    for n, line in enumerate(_parted(lines, apart[0] if apart else OWN)):
        if opens is not None and n > opens + 9 and len(line) < 260 and _OPENS.match(line) and re.search(r"\b(?:delivered|given)\b", line) and _days(line):
            who = re.search(rf"(?:Justice|by) ([^\W\d_][\w'’ -]*?)(?:,? {_TITLED})?(?: (?:delivered|given)\b|[,.]|$)", line)
            out.append(_heading(ONE, f"{who[1] if who else 'judge not named'}, {asked}"))
            info("WARNING: a second judgment begins inside this PDF: see whose words you quote", tool=TOOL)
        out.append(line)
    if BELOW in out:
        info(f"what stands under \"{BELOW[3:]}\" is what the court tells of the judgment below. Fazan knows such parts by their headings only: long quotations from other judgments and from the parties stand in the other parts too", tool=TOOL)

    # In what state the text is.
    state = [record.status] if record.status else []
    marks = dict.fromkeys(m[0].lower() for m in _ORDER.finditer(" ".join((record.title, file.label, file.detail, " ".join(lines[: opens + 1 if opens is not None else 12])))))
    state += [m for m in marks if m not in (s.lower() for s in state)]
    changed = [" ".join(m[0].split())[:220] for m in _CHANGED.finditer(" ".join(lines))][:3]
    if record.status != "Approved" or marks or changed:
        info(f"WARNING: this may not be the full or the final text. Status on the site: {record.status or 'not given'}{f'; the text calls itself {', '.join(marks)}' if marks else ''}{''.join(f'; it says: "{c}"' for c in changed)}. Say so in the answer", tool=TOOL)
    if record.summary:
        info("the site has a summary of this decision too. It is not the judgment, and Fazan does not save it", tool=TOOL)
    if record.others:
        info(f"the page has {record.others} other paper(s) beside the judgments, not read: {record.url}", tool=TOOL)
    if "Determination" in file.label or code and code[1] == "IESCDET":
        info("this determination decides only whether the Supreme Court will hear an appeal: do not quote it as a ruling on the law", tool=TOOL)
    for told in later:
        info(f"WARNING: a later decision in what seems the same case: {told}. Read it before you rely on this one", tool=TOOL)
    gap = "the site does not mark a judgment that was appealed, reversed or overruled. Fazan looked for the record number, which finds only some later decisions of the case" if record.records else "the site does not mark a judgment that was appealed, reversed or overruled, and this one has no record number to look for"
    info(f"{gap}: ask the user to check for an appeal", tool=TOOL)
    several = len(record.files) > 1
    ask = f"{asked if record.citation else record.url} {f'#{file.number}' if several else ''}".strip()
    return Decision(
        f"{asked}{f' ({file.judges})' if several and file.judges else ''}", record.day, file.label, [f"# {record.title}, {asked}, {record.court}", *map(cuts.shown, out)], Page(body, headers[RETRIEVED_AT], final), record.url, ".pdf",
        fields={
            "court": f"{record.court} (Ireland)", "parties": record.title, "neutral_citation": record.citation or None, "judges": file.judges or None, "agreed": ", ".join(file.agree) or None, "result_on_page": record.result or None,
            "record_numbers": "; ".join(f"{k}: {v}" for k, v in record.records) or None, "published": record.published or None, "state_of_text": ", ".join(state) or None, "ask": ask,
            "identity": "confirmed" if named or in_text and any(re.sub(r"\W", "", v) in re.sub(r"\W", "", front) for _, v in record.records) else "unconfirmed",
            "day_read_in": "text and page of the site" if in_text else "page of the site", "judgments_in_decision": len(record.files), "gaps": [f"{asked}: {gap}"], "told_later": later,
        },
        file=re.sub(r"[\[\]]", "", asked).replace(" ", "_") + (f"_{file.number}" if several else ""),
    )


def _same_case(record: _Record) -> tuple[list[str], list[str]]:
    """(later decisions, decisions of the same court and day) that carry the record number of this one and share a name with it.

    The number also stands in decisions that only cite the case, and "45/23" can be the number of another one: so a name has to fit too."""
    def names(title: str) -> set[str]:
        return {w for w in re.findall(r"[^\W\d_]{3,}", title.lower()) if w not in _COMMON}

    number = next((v for k, v in record.records if k.startswith(record.court)), record.records[0][1] if record.records else "")
    number = re.split(r"[;,&]", number)[0].strip().replace('"', "")
    if len(re.sub(r"\D", "", number)) < 4:
        return [], []
    rows = [r for r in _rows({"q": f'"{number}"'})[0] if r["citation_url"] != record.url and names(r["title"]) & names(record.title)]
    told = [f"{r['id']}, {r['court_of']}, {r['decision_date']}, {r['title'][:80]}" for r in rows]
    later = [t for t, r in zip(told, rows) if r["decision_date"] > record.day]
    return later, [t for t, r in zip(told, rows) if (r["decision_date"], r["court_of"], r["type"]) == (record.day, record.court, "Judgment")]


def _ie_search(q: Query) -> Found:
    words = q.words.strip('"')
    if "*" in q.words:
        die("the search of the Irish courts is not known to take a *: write the word in the form you look for", EXIT_USAGE, tool=TOOL)
    days = {name: f"{day[:4]}-{day[4:6]}-{day[6:]}" for name, day in (("dateFrom", q.first), ("dateTo", q.last)) if day}
    by_number = re.fullmatch(IE_CITATION, words, re.I)
    rows, total = _rows({**({"neutralCitation": words.upper()} if by_number else {"q": q.words}), **days})
    if any(q.first and r["decision_date"].replace("-", "") < q.first or q.last and r["decision_date"].replace("-", "") > q.last for r in rows):
        _unread(IE_COURT, IE, "decisions of other days than those asked for")
    return Found(rows[: q.limit], total, "in the order of the site", f"the first {IE_SHOWN} at most: use more words, a phrase, or --from and --to")


COURTS = {
    "ie": Court(
        "Courts of Ireland", "English, or Irish", "not said: published by the Courts Service",
        "Courts Service of Ireland (https://www.courts.ie)", "Judgments may be reproduced free of charge when the Courts Service is named as the source and an extract is called one; the Courts Service reserves the right to block automated agents",
        "[2021] IESC 12", _ie_parse, _ie_read, _ie_search,
        "all the words are in the decision or in what the site tells of it; a phrase stands in quotes, and so does a number, such as '\"[2021] IESC 12\"' or a record number",
        most=IE_SHOWN,
    ),
}
