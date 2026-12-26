"""US Supreme Court: one case by its citation or docket number, and the lists and search of supremecourt.gov. Used by fazan/us_courts.py.

The bound United States Reports are on GovInfo, case by case; later cases are on supremecourt.gov as a preliminary print or a slip opinion.
GovInfo's data for a case comes in part from outside databases and holds errors: the year in its citation is that of the term, and some days are
wrong. So the day of the decision is the one printed in the case. A number that does not exist gives a page with HTTP 200, never a 404.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO
import re
from typing import Any
from urllib.parse import urljoin

from lxml import etree
from pdfminer.pdfdocument import PDFDocument
from pdfminer.pdfparser import PDFParser

from fazan import _law, us_reports
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename

TOOL = "law"
GOVINFO = "https://www.govinfo.gov"
SITE = "https://www.supremecourt.gov"
COURT = "Supreme Court of the United States"
CREDIT = "Works of the US government: https://www.govinfo.gov/about/policies"
LATER = "NOT KNOWN: Fazan does not know whether this decision was later reversed, vacated or overruled. Check it with a citator or a law library before you rely on it"
FIRST_LIST = 2018  # the oldest term with a list of its own; before it come the bound volumes
DAY_S = 86400
CITATION = r"(\d{1,3}) ?U\.? ?S\.? ?(\d{1,4})"
DOCKET = r"\d{2}[-–]\d{1,5}|\d{2}A\d{1,4}|\d{1,3},? ?Orig\.?"
FILE = r"(?:https?://)?(?:www\.)?supremecourt\.gov(/opinions/(?:\d\dpdf|boundvolumes|preliminaryprint)/[\w.-]+\.pdf)(?:#page=(\d+))?"
MODS = "{http://www.loc.gov/mods/v3}"
_MONTHS = "January February March April May June July August September October November December".split()
_DAY = re.compile(rf"\b({'|'.join(_MONTHS)}) (\d{{1,2}}), ?(\d{{4}})\b")
_XML = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
PRINTS = {
    "bound": "bound volume of the United States Reports (GovInfo)",
    "preliminary": "preliminary print: still subject to correction, and replaced later by the bound volume",
    "slip": "slip opinion: still subject to correction, and replaced later by the preliminary print and the bound volume",
}


def get(url: str, accept: str, *, params: Any = None, ttl_s: int = _law.FRESH_S) -> tuple[int, bytes, dict[str, str], str]:
    return cached_get(url, params=params, headers={"Accept": accept}, timeout=120.0, ttl_s=ttl_s, min_interval_s=1.0, tool=TOOL)


def govinfo_xml(url: str) -> Any:
    """The data of GovInfo, or None when it does not have the thing: it then sends us to its error page, with HTTP 200."""
    status, body, _, final_url = get(url, "*/*")
    if status == 404 or status == 200 and re.fullmatch(r"https://www\.govinfo\.gov/error/?", final_url):
        return None
    if status != 200:
        die(f"GovInfo answered HTTP {status}: {url}", EXIT_UPSTREAM, tool=TOOL)
    try:
        root = etree.fromstring(body, _XML)
    except etree.XMLSyntaxError:
        root = None
    if root is None or root.tag != f"{MODS}mods":
        die(f"GovInfo answered with something that is not its data: {url}", EXIT_UPSTREAM, tool=TOOL)
    return root


def pdf(url: str) -> tuple[bytes, dict[str, str], str]:
    """A PDF that a list of the source names, so its absence is a fault of the site."""
    status, body, headers, final_url = get(url, "application/pdf")
    if status != 200 or not body.lstrip().startswith(b"%PDF"):
        die(f"HTTP {status} or no PDF at {url}", EXIT_UPSTREAM, tool=TOOL)
    return body, headers, final_url


def one(el: Any, path: str) -> str:
    found = el.find(f".//{MODS}{path}")
    return " ".join("".join(found.itertext()).split()) if found is not None else ""


# ---------------- bound volumes ----------------


@dataclass(frozen=True)
class Case:
    volume: int
    page: int
    key: str  # of GovInfo; two short cases can begin on one page
    name: str
    day: str  # as GovInfo gives it

    @property
    def citation(self) -> str:
        return f"{self.volume} U.S. {self.page}"

    @property
    def url(self) -> str:
        return f"{GOVINFO}/content/pkg/USREPORTS-{self.volume}/pdf/{self.key}.pdf"


def volume(number: int) -> list[Case] | None:
    """The cases of a bound volume in the order of their pages, or None when GovInfo does not have the volume."""
    root = govinfo_xml(f"{GOVINFO}/metadata/pkg/USREPORTS-{number}/mods.xml")
    if root is None:
        return None
    cases = []
    for item in root.iter(f"{MODS}relatedItem"):
        key = one(item, "accessId")
        found = re.fullmatch(rf"USREPORTS-{number}-(\d+)(?:-\d+)?", key)
        if item.get("type") == "constituent" and found and one(item, "granuleClass") == "CASE":
            name = re.sub(rf",? {number} U\. ?S\..*$", "", one(item, "title"))
            cases.append(Case(number, int(found[1]), key, name, one(item, "decisionDate")))
    if not cases:
        die(f"GovInfo gives no cases for volume {number}: its data has another form than expected", EXIT_UPSTREAM, tool=TOOL)
    return sorted(cases, key=lambda c: (c.page, c.key))


# ---------------- lists of supremecourt.gov ----------------


@dataclass(frozen=True)
class Row:
    """A line of the list of one term."""

    term: int
    day: str
    docket: str
    name: str
    citation: str  # "" until the case has its page
    url: str
    revised: str

    @property
    def id(self) -> str:
        return self.citation or self.docket

    @property
    def place(self) -> tuple[int, int]:
        found = re.fullmatch(CITATION, self.citation)
        return (int(found[1]), int(found[2])) if found else (0, 0)


def term_now() -> int:
    today = date.today()
    return today.year if today.month >= 10 else today.year - 1


def rows_of(term: int) -> list[Row]:
    """The list of a term. For a term without a list the site shows another page, with HTTP 200."""
    if not FIRST_LIST <= term <= term_now():
        return []
    url = f"{SITE}/opinions/slipopinion/{term % 100:02d}"
    out = _rows_at(url, term)
    # On 26 December 2026 the page headed "Term Year: 2024" held the cases of 2026. With a parameter the site made it anew, and it was right.
    if any(not f"{term}-09-01" <= r.day <= f"{term + 1}-10-07" for r in out):
        out = _rows_at(f"{url}?list=1", term)
        if wrong := next((r for r in out if not f"{term}-09-01" <= r.day <= f"{term + 1}-10-07"), None):
            die(f"supremecourt.gov shows cases of another term in its list of the term {term} ({wrong.name}, {wrong.day}): try again later", EXIT_UPSTREAM, tool=TOOL)
    if not out and term < term_now():
        die(f"the list of the term {term} on supremecourt.gov has another form than expected", EXIT_UPSTREAM, tool=TOOL)
    return out


def _rows_at(url: str, term: int) -> list[Row]:
    status, body, headers, final_url = get(url, "text/html", ttl_s=_law.FRESH_S if term >= term_now() - 1 else DAY_S)
    if status != 200:
        die(f"supremecourt.gov answered HTTP {status}: {url}", EXIT_UPSTREAM, tool=TOOL)
    doc = _law._html_doc(body, headers)
    if doc is None or f"Term Year: {term}" not in " ".join(doc.text_content().split()):
        if term == term_now():  # in its first weeks a term has no list yet
            return []
        die(f"supremecourt.gov did not give its list of the term {term}: {final_url}", EXIT_UPSTREAM, tool=TOOL)
    out = []
    for tr in doc.xpath("//tr[td]"):
        cells = [" ".join(td.text_content().split()) for td in tr.xpath("./td")]
        link = tr.xpath("./td[4]//a[contains(@href, '.pdf')]/@href")
        if len(cells) != 6 or not link or not (day := re.fullmatch(r"(\d{1,2}/\d{1,2}/\d{2})\D?", cells[1])):
            continue
        name = " ".join(tr.xpath("./td[4]//a[contains(@href, '.pdf')]")[0].text_content().split())
        cited = re.fullmatch(CITATION, cells[5])
        revised = re.search(r"Revisions?: *([\d/, ]+)", cells[3])
        row = Row(term, datetime.strptime(day[1], "%m/%d/%y").date().isoformat(), cells[2], name, f"{int(cited[1])} U.S. {int(cited[2])}" if cited else "", urljoin(url, link[0]), revised[1].strip() if revised else "")
        if row not in out:  # the page can print a row twice
            out.append(row)
    return out


def show(r: Row) -> None:
    emit(dict(id=r.id, title=r.name, court=COURT, docket=r.docket, decision_date=r.day, citation_url=r.url, fetch=f'fazan law us-courts text "{r.id}"'))


# ---------------- one case ----------------


def _printed_day(front: str) -> str:
    """The day the case itself gives for its decision, "" when it gives none or more than one."""
    days = {f"{y}-{_MONTHS.index(m) + 1:02d}-{int(d):02d}" for found in re.finditer(rf"\bDecided\W{{1,3}}({_DAY.pattern[2:-2]})", front) for m, d, y in _DAY.findall(found[1])}
    return days.pop() if len(days) == 1 else ""


def _dockets(front: str) -> list[str]:
    """The numbers in the title of a case: "Nos. 14–556 and 14–562. Argued ...". """
    title = re.search(rf"\bNos?\. ((?:(?:{DOCKET})(?:, |,? and |; |\W{{1,3}}(?=\d))?)+)", front)
    return [x.replace("–", "-") for x in re.findall(DOCKET, title[1])] if title else []


def scanned(body: bytes) -> bool:
    """Whether the words of a PDF were read from pictures of the pages."""
    try:
        told = " ".join(str(v) for part in PDFDocument(PDFParser(BytesIO(body))).info for v in part.values())
    except Exception:  # pdfminer has many errors for a damaged file; the text is read, or refused, elsewhere
        return False
    return bool(re.search(r"FineReader|Paper Capture|OCR|Tesseract", told, re.I))


def cut_out(pages: list[list[us_reports.Line]], vol: int, page: int) -> list[list[us_reports.Line]]:
    """The pages of one case from a file that goes on with other cases: up to a page whose head names another first page."""
    for n, lines in enumerate(pages[1:], 1):
        head = " ".join(line.text for line in lines[:2])
        cited = re.search(rf"Cite as: {vol} ?U\. ?S\. (\d+)", head)
        if cited and int(cited[1]) != page or n > 1 and re.search(r"OCTOBER TERM", head):
            return pages[: n - 1 if cited and re.search(r"OCTOBER TERM", " ".join(line.text for line in pages[n - 1][:2])) and n > 1 else n]
    return pages


def save(a: Any, *, number: str, name: str, body: bytes, headers: dict[str, str], final_url: str, url: str, state: str, told_day: str, whose: str, pin: int | None = None, start: int = 0, extra: dict[str, Any] | None = None) -> None:
    """Read a case and save it with what is known about it. state: a key of PRINTS; told_day: the day `whose` data gives."""
    try:
        pages = us_reports.pages_of(body, start)
    except Exception as exc:  # pdfminer has many errors for a damaged file
        info(f"WARNING: the PDF could not be read ({type(exc).__name__})", tool=TOOL)
        pages = []
    cited = re.fullmatch(CITATION, number)
    if start and cited:
        pages = cut_out(pages, int(cited[1]), int(cited[2]))
    whole = " ".join(line.text for lines in pages for line in lines[:8])
    if state != "bound":
        state = "slip" if re.search(r"Slip Opinion|U\. ?S\. ?_{2,}", whole) else "preliminary"
    reading = us_reports.read(pages, name)
    front = " ".join(reading.front.split()) or whole
    # An unsigned opinion without a syllabus has its title, "No. 23-167. Decided November 4, 2024", at its own head.
    ruling = next((" ".join(s.paragraphs)[:1500] for s in reading.sections if s.part.kind in us_reports.THE_COURT), "")
    title = found[0] if (found := re.search(rf"\bNos?\. (?:{DOCKET})\b[^.]{{0,60}}\. Decided {_DAY.pattern[2:]}", ruling)) else ""
    day = _printed_day(front) or _printed_day(whole) or _printed_day(title)
    if pin is not None and pin not in {n for n, *_ in reading.pages}:
        die(f"{number} ({name}) begins before page {pin}, but no page of it carries that number, so it is not known in which case page {pin} is. Ask with the first page of the case", EXIT_NOT_FOUND, tool=TOOL)
    scan = scanned(body)
    dockets = _dockets(front) or _dockets(whole) or _dockets(title)
    text = f"{reading.text}\n\n{us_reports.page_list(reading)}" if reading.sections else ""
    if lost := next((p for p in reading.problems if p.startswith("LETTERS MISSING")), ""):
        info(f"WARNING: {lost}. The text of this PDF cannot be trusted, so only the PDF is saved: read it there", tool=TOOL)
        text = ""
    elif us_reports.LOST in text:
        info("WARNING: some letters of the PDF could not be read: they stand as \ufffd in the text", tool=TOOL)
    doubts = [p for p in reading.problems if p != lost]
    if scan:
        doubts.insert(0, "CHECK: the words were read by a machine from pictures of the pages, and some letters are wrong: compare each quotation with the PDF")
    if not day:
        doubts.append(f"the case does not print one day of decision that can be read{f'; {whose} says {told_day}' if told_day else ''}")
    elif told_day and told_day != day:
        doubts.append(f"{whose} dates the decision {told_day}, and the case itself says {day}: the printed day is taken")
    for doubt in doubts:
        info(f"WARNING: {doubt}", tool=TOOL)
    if state != "bound":
        info(f"this is the {PRINTS[state]}", tool=TOOL)
    info(LATER, tool=TOOL)
    if cited:
        vol, page = int(cited[1]), int(cited[2])
        named = re.search(rf"\b{vol} ?U\. ?S\. ?{page}\b", whole) or re.search(rf"\b{vol} ?U\. ?S\b", whole + " ".join(reading.heads)) and any(n == page for n, *_ in reading.pages[:1])
        # The oldest volumes print no citation on their pages; the number of the page and the parties are all they have.
        identity = "confirmed" if named else "unconfirmed"
    else:
        identity = "confirmed" if number.replace("–", "-") in whole.replace("–", "-") else "unconfirmed"
    if text:
        _law._warn_identity(identity, number)
    fields = {
        "id": number, "jurisdiction": "us", "official": True, "court": COURT, "title": name, "docket": ", ".join(dockets), "identity": identity, "version_or_as_of": day or None, "decision_date": day or None,
        "print": PRINTS[state], "later_history": LATER, **({"opinion_of_the_court": reading.opening[:600]} if reading.opening else {}),
        **({"doubts": "; ".join(doubts)} if doubts else {}), **({"machine_read": True} if scan else {}), **(extra or {}), "credit": CREDIT,
    }
    if whose == "GovInfo" and told_day:
        fields["date_on_govinfo"] = told_day
    _law.save_document(
        a.out, safe_filename(f"US_{number}_{name}"[:80].replace(" ", "_").replace(".", "")), ".pdf", body, text, kind="judgment", title=f"{name}, {number}" + (f" ({day[:4]})" if day else ""),
        fields=fields, scans=not start, source_url=final_url, retrieved_at=headers[RETRIEVED_AT], citation_url=url,
    )


def _bound(a: Any, case: Case, pin: int | None) -> None:
    body, headers, final_url = pdf(case.url)
    save(a, number=case.citation, name=case.name, body=body, headers=headers, final_url=final_url, url=f"{GOVINFO}/link/usreports/{case.volume}/{case.page}" if case.key.count("-") == 2 else case.url, state="bound", told_day=case.day, whose="GovInfo", pin=pin)


def _listed(a: Any, row: Row, pin: int | None = None) -> None:
    address, _, page = row.url.partition("#page=")
    body, headers, final_url = pdf(address)
    save(a, number=row.id, name=row.name, body=body, headers=headers, final_url=final_url, url=row.url, state="", told_day=row.day, whose="the list of supremecourt.gov", pin=pin, start=int(page or 1) - 1,
         extra={"revised": row.revised} if row.revised else None)


def by_citation(a: Any, vol: int, page: int, key: str = "") -> None:
    """The case that begins on this page, or, when the pages of the case prove it, the one that this page is in."""
    cases = volume(vol)
    if cases:
        found = [c for c in cases if c.page == page and (not key or c.key == key)]
        if len(found) > 1:
            for c in found:
                emit(dict(id=c.key, title=c.name, court=COURT, citation=c.citation, citation_url=c.url, fetch=f"fazan law us-courts text {c.key}"))
            die(f"{len(found)} cases begin on this page: choose one of those listed, and ask with its id", EXIT_USAGE, tool=TOOL)
        if found:
            return _bound(a, found[0], None)
        earlier = [c for c in cases if c.page < page]
        after = [c for c in cases if c.page > page]
        if not earlier or not after and page > cases[-1].page + 400:
            die(f"no case of volume {vol} on GovInfo begins on page {page}" + (f"; the first begins on page {cases[0].page}" if not earlier else f"; the last begins on page {cases[-1].page}"), EXIT_NOT_FOUND, tool=TOOL)
        near = [c for c in earlier if c.page == earlier[-1].page][-1]
        info(f"no case begins at {vol} U.S. {page}. Looking whether that page is inside {near.citation} ({near.name}), which begins last before it", tool=TOOL)
        return _bound(a, near, page)
    guess = 2018 + (vol - 586) // 3  # three volumes a term, up to now
    if guess >= FIRST_LIST:
        for term in (guess, guess + 1, guess - 1):
            rows = [r for r in rows_of(term) if r.place[0] == vol]
            if found := [r for r in rows if r.place[1] == page]:
                return _listed(a, found[0])
            earlier = sorted((r for r in rows if r.place[1] < page), key=lambda r: r.place)
            if earlier and any(r.place[1] > page for r in rows):
                info(f"no case begins at {vol} U.S. {page}. Looking whether that page is inside {earlier[-1].citation} ({earlier[-1].name}), which begins last before it", tool=TOOL)
                return _listed(a, earlier[-1], page)
    die(
        f"no case was found at {vol} U.S. {page}. GovInfo has the volumes 2 to 587, and the lists of supremecourt.gov go on from there; the newest cases have no page yet, so ask for them with the docket number, such as 24-7", EXIT_NOT_FOUND, tool=TOOL,
    )


def by_docket(a: Any, asked: str) -> None:
    number = re.sub(r",? ?Orig\.?$", ", Orig.", asked.replace("–", "-"), flags=re.I).upper().replace("ORIG", "Orig")
    year = re.match(r"(\d{2})[-A]", number)
    # A case is decided in the term of its number or in one of the next two; an application of the summer still in the term before.
    terms = range(2000 + int(year[1]) - 1, 2000 + int(year[1]) + 3) if year else range(FIRST_LIST, term_now() + 1)
    lists = [t for t in terms if FIRST_LIST <= t <= term_now()]
    found = [r for t in lists for r in rows_of(t) if re.search(rf"(?<![\w-]){re.escape(number)}(?![\w-])", r.docket)]
    if len(found) == 1:
        return _listed(a, found[0])
    for r in found:
        show(r)
    if found:
        die(f"the docket number {number} has {len(found)} decisions: choose one of those listed, and ask with its citation", EXIT_USAGE, tool=TOOL)
    die(
        f"no decision with the docket number {number} is in the lists of supremecourt.gov" + (f" (terms {lists[0]} to {lists[-1]})" if lists else ", which begin with the term 2018")
        + f". This does not show that there is none: the lists name one number of cases decided together, leave out cases that the Court declined to hear, and begin in October 2018. Ask with the citation, such as \"576 U.S. 644\". For a lower court, put the court before the number: \"ca7 {number}\"", EXIT_NOT_FOUND, tool=TOOL,
    )


def by_file(a: Any, path: str, page: int) -> None:
    """A PDF of the site itself, such as the slip opinion of an older case."""
    if row := next((r for t in [2000 + int(m[1])] if FIRST_LIST <= t <= term_now() for r in rows_of(t) if r.url.partition("#")[0].endswith(path)), None) if (m := re.match(r"/opinions/(\d\d)pdf/", path)) else None:
        return _listed(a, row)
    if not m:
        die("this file holds a whole part of a volume: ask with the citation of the case", EXIT_USAGE, tool=TOOL)
    status, body, headers, final_url = get(SITE + path, "application/pdf")
    if status == 404 or status == 200 and not body.lstrip().startswith(b"%PDF") and "error" in final_url.lower():
        die(f"supremecourt.gov has no file {path}", EXIT_NOT_FOUND, tool=TOOL)
    if status != 200 or not body.lstrip().startswith(b"%PDF"):
        die(f"HTTP {status} or no PDF at {SITE}{path}", EXIT_UPSTREAM, tool=TOOL)
    name = path.rsplit("/", 1)[1]
    number = found[0] if (found := re.match(r"\d{2}-\d{1,5}|\d{2}a\d{1,4}", name)) else name.removesuffix(".pdf")
    info("this file is not in the list of decisions of its term. It can be an older print, or an opinion on an order such as a denial of certiorari: read its first page before you cite it", tool=TOOL)
    save(a, number=number.upper(), name=f"No. {number.upper()}", body=body, headers=headers, final_url=final_url, url=SITE + path, state="", told_day="", whose="")


# ---------------- search ----------------


def search(words: str, limit: int, old_cases: Callable[[str, int], list[dict[str, Any]] | None]) -> None:
    """Cases since the term 2018 by the words of their name, PDFs that the site's own search finds, and with a key the bound volumes on GovInfo (old_cases)."""
    wanted = [w for w in re.findall(r"[^\W_]+", words.casefold()) if w not in ("v", "vs", "versus", "the", "of", "in", "re")]
    if not wanted:
        die("give words of the case name or of the opinion", EXIT_USAGE, tool=TOOL)
    rows = [r for t in range(term_now(), FIRST_LIST - 1, -1) for r in rows_of(t)]
    named = [r for r in rows if set(wanted) <= set(re.findall(r"[^\W_]+", r.name.casefold()))]
    status, body, headers, final_url = get(f"{SITE}/search.aspx", "text/html", params={"Search": words, "type": "Site"})
    if status != 200:
        die(f"the search of supremecourt.gov answered HTTP {status}: {final_url}", EXIT_UPSTREAM, tool=TOOL)
    doc = _law._html_doc(body, headers)
    told = " ".join(doc.text_content().split()) if doc is not None else ""
    count = re.search(r"(\d+\+?) items? found", told)
    if not count and "No items found for" not in told:
        die("the search of supremecourt.gov answered with something that is not a list of results", EXIT_UPSTREAM, tool=TOOL)
    by_file_name = {r.url.partition("#")[0].rsplit("/", 1)[1].lower(): r for r in rows if "#" not in r.url}
    hits: list[Row | str] = list(named)
    for link in doc.xpath("//fieldset//a/@href"):
        if found := re.fullmatch(FILE, link):
            hit = by_file_name.get(found[1].rsplit("/", 1)[1].lower()) or SITE + found[1]
            if hit not in hits and "diff" not in found[1]:
                hits.append(hit)
    old = old_cases(words, limit)
    how = "" if old is not None else " To search the cases up to 2018 too, set GOVINFO_API_KEY (`fazan doctor` says how to get one, free)."
    if not hits and not old:
        die(
            f"no case since October 2018 has these words in its name, and the first page of the site's own search ({count[1] if count else 'no'} hits, of every kind) has no opinion. This does not show that there is none: "
            f"ask for an older case with its citation, such as \"576 U.S. 644\".{how}", EXIT_NOT_FOUND, tool=TOOL,
        )
    info(
        f"{len(named)} by name since October 2018, the rest from the first page of the search of supremecourt.gov ({count[1] if count else 'no'} hits of every kind). It is no complete list, and holds few opinions from before 2018."
        + (how if old is None else f" {len(old)} from the bound volumes up to 2018 on GovInfo.") + f" {LATER}", tool=TOOL,
    )
    for hit in hits[:limit]:
        if isinstance(hit, Row):
            show(hit)
        else:
            emit(dict(id=hit.rsplit("/", 1)[1], court=COURT, note="not in the list of its term: an older print, or an opinion on an order", citation_url=hit, fetch=f"fazan law us-courts text {hit}"))
    for r in old or []:
        found = re.search(CITATION, str(r.get("title")))
        emit(dict(id=f"{int(found[1])} U.S. {int(found[2])}" if found else r["granuleId"], title=r.get("title"), court=COURT, citation_url=f"{GOVINFO}/app/details/{r.get('packageId')}/{r['granuleId']}", fetch=f"fazan law us-courts text {r['granuleId']}"))
