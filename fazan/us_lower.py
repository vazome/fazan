"""Decisions of the lower US federal courts from the collection USCOURTS of GovInfo: read by court and docket number, and searched with a free key.

Every court prints in its own way. Where a line names the judge who speaks ("KITE, Circuit Judge, dissenting:"), each opinion gets a heading of its own;
where a paper speaks of a dissent and none can be told apart, no part of it is given to the court.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter
from collections.abc import Callable
from datetime import date
from typing import Any

from fazan import _law, us_reports
from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename
from fazan.us_reports import Line, Part, Reading, Section
from fazan.us_scotus import CREDIT, GOVINFO, LATER, MODS, TOOL, _DAY, _MONTHS, govinfo_xml, one, pdf, scanned

KEY = "GOVINFO_API_KEY"
GET_KEY = "Free: give a name and an email address at https://api.data.gov/signup/ and the key comes at once"
API = "https://api.govinfo.gov/search"

# ---------------- courts ----------------

_STATES = dict(x.split(":") for x in (
    "ala:al alaska:ak ariz:az ark:ar cal:ca colo:co conn:ct del:de fla:fl ga:ga haw:hi idaho:id ill:il ind:in iowa:ia kan:ks ky:ky la:la me:me md:md mass:ma mich:mi minn:mn miss:ms mo:mo mont:mt neb:ne nev:nv nh:nh nj:nj nm:nm ny:ny nc:nc nd:nd "
    "ohio:oh okla:ok or:or pa:pa ri:ri sc:sc sd:sd tenn:tn tex:tx utah:ut vt:vt va:va wash:wa wva:wv wis:wi wyo:wy dc:dc pr:pr vi:vi guam:gu nmi:nmi"
).split())
APPEALS = {**{f"ca{n}": str(n) + {1: "st", 2: "nd", 3: "rd"}.get(n, "th") + " Cir." for n in range(1, 12)}, "caDC": "D.C. Cir.", "ca13": "Fed. Cir."}
_OTHERS = {"cofc": "Fed. Cl.", "cit": "Ct. Int'l Trade", "jpml": "J.P.M.L."}
_DISTRICTS = frozenset((
    "akd almd alnd alsd ared arwd azd cacd caed cand casd cod ctd dcd ded flmd flnd flsd gamd gand gasd gud hid iand iasd idd ilcd ilnd ilsd innd insd ksd kyed kywd laed lamd lawd mad mdd med mied miwd mnd moed mowd msnd mssd mtd "
    "nced ncmd ncwd ndd ned nhd njd nmd nmid nvd nyed nynd nysd nywd ohnd ohsd oked oknd okwd ord paed pamd pawd prd rid scd sdd tned tnmd tnwd txed txnd txsd txwd utd vaed vawd vid vtd waed wawd wied wiwd wvnd wvsd wyd"
).split())
_CODES = {
    **{f"{part}d{name}": f"{code}{part}d" for name, code in _STATES.items() for part in "nsewmc"}, **{f"d{name}": f"{code}d" for name, code in _STATES.items()},
    **{re.sub(r"\W", "", name).lower(): code for code, name in {**APPEALS, **_OTHERS}.items()}, "cafc": "ca13", "2dcir": "ca2", "3dcir": "ca3",
}
# District courts with nothing on GovInfo in December 2026, and those whose papers stop.
MISSING = {
    "cacd": "C.D. Cal.", "flmd": "M.D. Fla.", "gasd": "S.D. Ga.", "ilcd": "C.D. Ill.", "innd": "N.D. Ind.", "iasd": "S.D. Iowa", "lawd": "W.D. La.", "msnd": "N.D. Miss.", "mssd": "S.D. Miss.", "nvd": "D. Nev.", "nysd": "S.D.N.Y.", "nced": "E.D.N.C.",
    "oknd": "N.D. Okla.", "scd": "D.S.C.", "vaed": "E.D. Va.", "vawd": "W.D. Va.", "wawd": "W.D. Wash.", "wvsd": "S.D. W. Va.", "wied": "E.D. Wis.",
}
_STOPPED = {"almd": 2019, "ilnd": 2025, "wyb": 2022, "sdd": 2023, "vib": 2024}
GAPS = (
    f"GovInfo has only a part of the decisions, for most courts from about 2004 on. Nothing from {len(MISSING)} of the 94 district courts ({', '.join(MISSING.values())}), and nothing from the Tax Court or from state courts"
)
_CASE = re.compile(r"(?P<court>ca\d{1,2}|\d{1,2}(?:st|nd|rd|th|d) Cir\.?|[A-Za-z][A-Za-z.' ]*?),? (?:Nos?\. ?)?(?P<docket>[\d:_]*\d{2,4}-[\w-]*\d[\w-]*)", re.I)
_ID = re.compile(r"(?:https?://\S*?)?\b(USCOURTS-([a-z]+\d*)-([\w-]+?))(?:\.pdf|/mods\.xml|/\S*|\?.*)?", re.I)


def court_code(name: str) -> str:
    """The code of a court on GovInfo, "" when the name is none of a federal court."""
    plain = re.sub(r"[\W_]", "", name).lower()
    codes = {c.lower(): c for c in (*APPEALS, *_OTHERS, *_DISTRICTS, *(c[:-1] + "b" for c in _DISTRICTS))}  # the b stands for its bankruptcy court
    code = codes.get(plain) or _CODES.get(plain, "")
    return code if code in codes.values() else ""  # California has no "D. Cal."


def docket_id(code: str, docket: str) -> str:
    """The number as GovInfo writes it: 20-1411 of a court of appeals is 20-01411, and 5:22-cv-08861-BLF of a district court is 5_22-cv-08861."""
    if code in APPEALS:
        if found := re.fullmatch(r"(?:20)?(\d\d)-(\d{1,5})(?:-[a-z]{2,3})?", docket, re.I):
            return f"{found[1]}-{int(found[2]):05d}"
    elif found := re.fullmatch(r"(\d{1,2})[:_](\d\d)-([a-z]{1,4})-(\d{1,6})(?:-\w+)*", docket, re.I):
        return f"{found[1]}_{found[2]}-{found[3].upper() if code == 'jpml' else found[3].lower()}-{int(found[4]):05d}"
    elif code == "cofc" and (found := re.fullmatch(r"(\d\d)-(\d{1,5})([CV])?", docket, re.I)):
        return f"1_{found[1]}-{'vv' if (found[3] or '').upper() == 'V' else 'cv'}-{int(found[2]):05d}"
    elif re.fullmatch(r"\d\d-[a-z]{2,4}-\d+(?:-\w+)*", docket, re.I):
        die(f"the number {docket} lacks the office of the court that stands before it, as in 5:22-cv-08861: it is on the first page of every paper of the case, and `fazan law us-courts search` can find it", EXIT_USAGE, tool=TOOL)
    die(f"{docket!r} is no docket number of this court: use 20-1411 for a court of appeals, 5:22-cv-08861 for a district court", EXIT_USAGE, tool=TOOL)


def asked_for(asked: str) -> tuple[str, str] | None:
    """(package, paper or "") of a number of a lower court; None when it is none."""
    if found := _ID.fullmatch(asked):
        code = court_code(found[2]) or found[2]  # GovInfo tells caDC from cadc
        whole = f"USCOURTS-{code}-{found[3].upper() if code == 'jpml' else found[3].lower()}"
        paper = re.fullmatch(r"(USCOURTS-[A-Za-z]+\d*-(?:\d\d-\d{5}|\d+_\d\d-[A-Za-z]+-\d{5,}))-\d+", whole)
        return (paper[1], whole) if paper else (whole, "")
    if (found := _CASE.fullmatch(asked)) and (code := court_code(found["court"])):
        return f"USCOURTS-{code}-{docket_id(code, found['docket'])}", ""
    return None


# ---------------- the print ----------------

# The line that the clerk's system prints on each page. It has capitals, the docket number, and a number behind the next word: "appeal was filed on May 3" is text.
_STAMP = re.compile(
    r"^\W*(?:USCA ?\d* |Appellate |USDC \w+ |United States Court of Appeals )?(?-i:Case|CASE|Appeal|Document):? ?(?:#|No\. ?)?(?:\d+:)?\d[\w-]*\b.{0,60}?(?-i:\bDoc(?:ument|\.)?|\b(?:Date )?Filed|\bDktEntry|\bID|\bPage) ?[:#]{0,2} ?#?\d.*"
    r"|^\W*(?:<pageID>|Page ?ID ?[.#:].*|Entry ID: \d+|Date Filed: [\d/]+)\W*$", re.I
)
_STAMPED = re.compile(r"(?<!\d)(\d{1,2})/(\d{1,2})/((?:20|19)?\d{2})(?!\d)")
_NUMBER = re.compile(r"\W{0,3}(?:page )?\d{1,3}(?: of \d{1,3})?\W{0,3}", re.I)
_TITLE = r"(?:(?:Senior|Chief|Acting|United States|U\. ?S\.|Circuit|District|Bankruptcy|Magistrate|Appellate|Presiding|Court of International Trade) )*(?:Judges?|Justices?)|C\. ?J\.|JJ?\."
_NAMED = re.compile(rf"(?P<who>[A-Z][^\d()\[\]:;“”\"]{{2,160}}?),? \(?(?P<title>{_TITLE})(?P<rest>.*)", re.S)
_WITH = r"(?:,? \(?(?:joined by|with whom|whom) (?:(?!concurring|dissent)[^:;()]){3,400}?)?"
_WRITES = re.compile(_WITH + r"(?:\^\d+|[*†‡\s])*(?::|\.(?=\s|$|[*†‡^]))")
_ASIDE = re.compile(_WITH + r",? ?\(?(?P<how>(?:[^.:;()]{0,200}?\b)?(?:concurring|dissenting|dubitante)\b[^.:;()]{0,160})\)?(?:[.:]|$)", re.I)
_ASIDE_HEAD = re.compile(r"\W*((?:SEPARATE )?(?:PARTIAL )?(?:CONCURRENCE|DISSENT|CONCURRING|DISSENTING)(?: (?:OPINION|IN|THE|PART|AND|JUDGMENT|RESULT|PARTIAL|CONCURRING|DISSENTING|DISSENT|CONCURRENCE))*)\W*")
_NOT_A_NAME = re.compile(r"(?:(?:Senior|Chief|Acting|United States|Circuit|District|Bankruptcy|Magistrate|Presiding|Judges?|,| )+$|(?:Before|The|In|See|Judge|Hon|Honorable|As|Present|On|For|Appeal|Opinion|Order|Signed|But|And|If|When|While|Although|Our|This|That|Id|Cf|Accord|Argued|Submitted)\b)")
_SPEAKS_OF = re.compile(r"\bdissent(?:s|ed|ing)?\b|\bconcurr(?:ing|ence)\b", re.I)
_I_DISSENT = re.compile(r"\bI (?:must |would |also |thus |therefore |respectfully |reluctantly )*(?:dissent|concur)\b", re.I)
_UNPUBLISHED = re.compile(r"[^.\n]{0,80}\b(?:not for publication|not to be published|do not publish|non-?precedential|not precedential|unpublished|unreported|not binding precedent|not appropriate for publication|not recommended for (?:full-text )?publication|(?:do|does) not have precedential effect)\b[^.\n]{0,80}", re.I)
# Some courts and clerks write a later step on the paper itself, or in the docket: "VACATED BY EN BANC ORDER", "Certiorari granted by Supreme Court".
_LATER_STEP = re.compile(
    r"\*\*\s*(?:vacated|withdrawn|superseded)\b[^\]\n]{0,80}|\b(?:vacated|reversed|affirmed|withdrawn|superseded|amended) (?:by|on)\b[^\]\n.]{0,100}|\bcertiorari (?:granted|denied)\b[^\]\n.]{0,60}|\brehearing en banc (?:is )?granted\b[^\]\n.]{0,60}", re.I
)
_COURT_NAMED = re.compile(r"COURT\s+OF\s+APPEALS|DISTRICT\s+COURT|COURT\s+OF\s+FEDERAL\s+CLAIMS|COURT\s+OF\s+INTERNATIONAL\s+TRADE|BANKRUPTCY\s+COURT|JUDICIAL\s+PANEL|BANKRUPTCY\s+APPELLATE", re.I)


def opens(text: str) -> Part | None:
    """The opinion that a paragraph opens: "KITE, Circuit Judge, dissenting: ..."."""
    text = text.strip()
    if re.match(r"PER CURIAM(?:\W|$)", text):
        return Part("curiam")
    found = _NAMED.match(text[:900])
    if not found or _NOT_A_NAME.match(found["who"]):
        return None
    who, by = found["who"], " ".join(f"{found['who']}, {found['title']}".split())
    capitals = re.search(r"\b[A-Z][A-Z’'-]{2,}", who)
    if aside := _ASIDE.match(found["rest"]):
        return Part(us_reports._how(aside["how"]) if "dubitante" not in aside["how"].lower() else "separate", by) if capitals or re.fullmatch(r"(?:[A-Z][\w.’'-]* ){0,4}[A-Z][\w’'-]+", who) else None
    if not _WRITES.match(found["rest"]) or found["title"].endswith(("s", "JJ.")):
        return None
    if capitals and len(who) < 60 or "Judge" in found["title"] and re.fullmatch(r"(?:[A-Z][\w.’'-]* ){0,3}[A-Z][\w’'-]+", who):
        return Part("court", by) if "Judge" in found["title"] else None  # "KITE, J., delivered the opinion of the court" stands in a list before the opinion
    return None


def _without_margin(lines: list[Line]) -> list[Line]:
    """The lines without the numbers 1 to 28 that some courts print beside them."""
    wanted, hits = 1, []
    for n, line in enumerate(lines):
        if re.match(rf"{wanted}(?: |$)", line.text) and (not hits or abs(line.x0 - lines[hits[0]].x0) < 12):
            hits.append(n)
            wanted += 1
    if len(hits) < 15:
        return lines
    out = []
    for n, line in enumerate(lines):
        if n not in hits:
            out.append(line)
        elif rest := line.text.partition(" ")[2]:
            out.append(Line(line.y, line.size, line.word, line.x1, rest, line.word))
    return out


def _bare(pages: list[list[Line]], stamp: re.Pattern[str] = _STAMP) -> tuple[list[list[Line]], list[str], list[Part | None]]:
    """(pages without stamps, page heads and numbers; the stamps; the opinion that the head of each page names)."""
    stamps, laid = [], []
    for lines in pages:
        stamps += [line.text for line in lines if stamp.match(line.text)]
        laid.append(_without_margin([line for line in lines if not stamp.match(line.text)]))

    def key(line: Line) -> str:
        return re.sub(r"\d+", "#", line.text)

    seen = Counter(k for lines in laid for k in {key(x) for x in (*lines[:3], *lines[-2:])})
    labels: list[Part | None] = []
    for n, lines in enumerate(laid):
        def furniture(line: Line) -> bool:
            return bool(_NUMBER.fullmatch(line.text)) or seen[key(line)] >= 3

        top = 0
        while top < min(3, len(lines)) and furniture(lines[top]):
            top += 1
        end = len(lines)
        while end > max(top, len(lines) - 2) and furniture(lines[end - 1]):
            end -= 1
        heads = [" ".join(re.sub(r"\b\d\d-\d{3,5}\b|\b\d{1,3}\b", " ", line.text).split()) for line in lines[:3]]
        # A running head has the number of the page or of the case beside it; a line of the text that cites "Kite, J., dissenting" has not.
        named = [(at, part) for at, h in enumerate(heads) if re.search(r"\d", lines[at].text) and not re.search(r"[()]", lines[at].text) and (part := us_reports._label(h)) and part.kind not in ("syllabus", "argument") and not (re.search(r"[.:]$", lines[at].text) and opens(lines[at].text))]
        labels.append(named[0][1] if named else None)
        if named:  # "KITE, J., dissenting", on fewer than three pages
            top = max(top, named[0][0] + 1)
        laid[n] = lines[top:end]
    return laid, stamps, labels


def _split(lines: list[Line]) -> tuple[list[Line], list[Line]]:
    """(text, footnotes) of a page: footnotes are smaller, or begin with a raised number."""
    note = next((n for n, line in enumerate(lines) if n and re.match(r"\^\d{1,3} \S", line.text)), len(lines))
    return lines[:note], lines[note:]


def _pieces(lines: list[Line], left: float, opens: Callable[[str], Part | None] = opens) -> list[tuple[bool, list[str]]]:
    """The paragraphs of a page; the opening line of an opinion begins one wherever it stands."""
    out: list[tuple[bool, list[str]]] = []
    right, start = max((x.x1 for x in lines), default=0.0), 0
    for n in range(1, len(lines)):
        above, line = lines[n - 1], lines[n]
        fresh = above.x1 < right - 40 or re.search(r"[.:;*_)”]$", above.text)
        if fresh and (_ASIDE_HEAD.fullmatch(line.text) or _ASIDE_HEAD.fullmatch(above.text) or opens(" ".join(x.text for x in lines[n : n + 6]))):
            out += us_reports._paragraphs(lines[start:n], left)
            start = n
            if out and n < len(lines):
                out.append((True, []))
    out += us_reports._paragraphs(lines[start:], left)
    merged: list[tuple[bool, list[str]]] = []
    forced = False
    for begins, words in out:
        if not words:
            forced = True
            continue
        merged.append((begins or forced, words))
        forced = False
    return merged


def read(pages: list[list[Line]], *, appeal: bool, clerk: str = "", opens: Callable[[str], Part | None] = opens, stamp: re.Pattern[str] = _STAMP) -> Reading:
    """The opinions of one paper. clerk: what the docket says about it, which can name a dissent. opens, stamp: how the courts of a state open an opinion and mark a page."""
    laid, _, labels = _bare(pages, stamp)
    sizes: Counter[float] = Counter()
    for lines in laid:
        for line in lines:
            sizes[line.size] += len(line.text)
    usual = max((size for size, n in sizes.items() if n > 0.2 * sum(sizes.values())), default=0.0)
    joiner = us_reports._Joiner(line.text for lines in laid for line in lines)
    sections = [Section(Part("front"))]
    index: list[tuple[int | None, str, str]] = []
    problems: list[str] = []
    opening, heading = "", ""
    unseen: set[str] = set()
    for n, lines in enumerate(laid):
        page = us_reports._page(lines, usual)
        body, raised = _split(page.body) if not page.head else _split(lines)
        small = [*raised, *page.small] if not page.head else raised
        first = len(sections)
        for begins, words in _pieces(body, page.left, opens):
            text = joiner.paragraph(words)
            if re.fullmatch(r"[\W_]*_[\W_]*|[-–—=\s]+", text):  # a drawn line
                continue
            if named := _ASIDE_HEAD.fullmatch(text):
                heading = named[1]
                sections.append(Section(Part(us_reports._how(heading)), [text]))
                continue
            opened = opens(text)
            if opened and opened.kind in us_reports.THE_COURT:
                if heading:
                    opened = Part(us_reports._how(heading), opened.by)
                elif opening and not us_reports._alike(opened.by, sections[-1].part.by):
                    opened = Part("separate", opened.by) if opened.by else None  # a second opinion that does not say what it is
                else:
                    opening = opened.by or "PER CURIAM"
            if opened:
                if heading and len(sections[-1].paragraphs) == 1:
                    sections[-1].part = opened
                    sections[-1].paragraphs.append(text)
                else:
                    sections.append(Section(opened, [text]))
                heading = ""
                continue
            heading = ""
            if not begins and sections[-1].paragraphs:
                sections[-1].paragraphs[-1] = joiner.join(sections[-1].paragraphs[-1], text)
            else:
                sections[-1].paragraphs.append(text)
        told = labels[n]
        if told and told.kind not in us_reports.THE_COURT and not any(us_reports._same(told, s.part) for s in sections[max(first - 1, 0) :]):
            unseen.add(told.name)
        owner = sections[-1]
        for begins, words in us_reports._paragraphs(small, min((x.x0 for x in small), default=0.0), notes=True):
            text = joiner.paragraph(words)
            if mark := us_reports._NEW_NOTE.match(text) if begins or words[0].startswith("^") else None:
                call = f"^{mark[1]}"
                owner = next((s for s in reversed(sections[max(first - 1, 0) :]) if any(re.search(re.escape(call) + r"(?!\d)", p) for p in s.paragraphs)), sections[-1])
                owner.notes.append(f"[Footnote {mark[1]}] {text[mark.end():].strip()}")
            elif owner.notes and not begins:
                owner.notes[-1] = joiner.join(owner.notes[-1], text)
            else:
                owner.notes.append(text)
        index.append((n + 1, sections[-1].part.heading[3:], " ".join(" ".join(x.text for x in body[:2]).split()[:9])))
    if not opening and not any(s.part.kind != "front" for s in sections):
        named = _COURT_NAMED.search("\n".join(line.text for lines in laid[:3] for line in lines))  # a paper that names no court can be an attachment
        sections[0].part = Part("court" if named else "unknown")
        problems.append("no line names the judge who wrote it, so the title and the names of counsel stand together with the words of the court")
    elif not opening:
        sections[0].part = Part("unknown")
        problems.append("the line that opens the opinion of the court was not found")
    front = "\n".join(p for p in sections[0].paragraphs) if opening else ""
    aside = [s for s in sections if s.part.kind not in ("front", "unknown", *us_reports.THE_COURT)]
    spoken = _SPEAKS_OF.search(f"{front}\n{clerk}") if appeal else re.search(r"\bdissent(?:s|ing)\b", clerk, re.I)
    own = [s for s in sections if s.part.kind in us_reports.THE_COURT]
    if unseen or spoken and not aside or any(_I_DISSENT.search(re.sub(r"“[^”]*”", "", p)) for s in own for p in s.paragraphs):
        for s in own:
            s.part = Part("unknown")
        problems.append("a concurrence or a dissent is in this paper, and the place where it begins could not be told: see in the PDF whose words you quote")
    sections = us_reports._merged([s for s in sections if s.paragraphs or s.notes])
    index = [(n, part if not own or own[0].part.kind != "unknown" else "see the PDF", words) for n, part, words in index]
    whole = "\n".join(p for s in sections for p in (*s.paragraphs, *s.notes))
    if damaged := us_reports._DAMAGED.findall(whole):
        problems.insert(0, f"LETTERS MISSING: {len(damaged)} words such as {damaged[0]!r}")
    return Reading(sections, index, [], opening, problems, front)


def _days(pages: list[list[Line]]) -> tuple[set[str], set[str]]:
    """(days in the stamps of the court, days that the first pages call the day of decision)."""
    stamped = set()
    for lines in pages[:3]:
        for line in lines:
            if _STAMP.match(line.text):
                stamped |= {f"{int(y) if len(y) == 4 else 2000 + int(y)}-{int(m):02d}-{int(d):02d}" for m, d, y in _STAMPED.findall(line.text)}
    front = " ".join(line.text for lines in pages[:3] for line in lines)
    named = re.finditer(rf"\b(?:Decided|Filed|Dated):? (?:on )?(?=({_DAY.pattern[2:-2]}))", front, re.I)
    return stamped, {f"{y}-{_MONTHS.index(m) + 1:02d}-{int(d):02d}" for found in named for m, d, y in _DAY.findall(found[1])}


# ---------------- one paper ----------------


def _papers(root: Any) -> list[dict[str, str]]:
    out = []
    for item in root.iter(f"{MODS}relatedItem"):
        key = one(item, "accessId")
        if item.get("type") == "constituent" and key.startswith("USCOURTS-"):
            out.append({"id": key, "title": one(item, "title"), "court": one(item, "courtName"), "decision_date": one(item, "dateIssued"), "docket_entry": one(item, "docketText") or one(item, "subTitle")})
    return out


def text(a: Any, package: str, paper: str) -> None:
    code, docket = re.match(r"USCOURTS-([A-Za-z]+\d*)-(.+)", package).groups()  # type: ignore[union-attr]
    shown = docket.replace("_", ":", 1) if "_" in docket else f"{docket[:3]}{int(docket[3:])}" if re.fullmatch(r"\d\d-\d{5}", docket) else docket
    root = govinfo_xml(f"{GOVINFO}/metadata/pkg/{package}/mods.xml")
    if root is None:
        lacks = f"GovInfo has nothing from this court ({MISSING[code]})" if code in MISSING else f"its papers from this court stop in {_STOPPED[code]}" if code in _STOPPED else "for cases decided together it can stand under the first number only"
        die(f"GovInfo has no decision of {code} under the docket number {shown}. This does not show that there is none: {lacks}. {GAPS}", EXIT_NOT_FOUND, tool=TOOL)
    papers = _papers(root)
    if not papers:
        die(f"GovInfo names no paper for {package}: its data has another form than expected", EXIT_UPSTREAM, tool=TOOL)
    found = [p for p in papers if p["id"] == paper] if paper else papers
    if not found:
        die(f"GovInfo has no paper {paper}; under this docket number it has {papers[0]['id']} to {papers[-1]['id']}", EXIT_NOT_FOUND, tool=TOOL)
    if len(found) > 1:
        for p in found:
            emit({**p, "docket": shown, "docket_entry": p["docket_entry"][:160], "fetch": f"fazan law us-courts text {p['id']}"})
        die(f"{len(found)} papers have this docket number: choose one of those listed, and ask with its id. The docket entry is a note of the clerk, not the decision", EXIT_USAGE, tool=TOOL)
    _save(a, found[0], papers, package, code, shown)


def _save(a: Any, paper: dict[str, str], papers: list[dict[str, str]], package: str, code: str, docket: str) -> None:
    url = f"{GOVINFO}/content/pkg/{package}/pdf/{paper['id']}.pdf"
    body, headers, final_url = pdf(url)
    try:
        pages = us_reports.pages_of(body)
    except Exception as exc:  # pdfminer has many errors for a damaged file
        info(f"WARNING: the PDF could not be read ({type(exc).__name__})", tool=TOOL)
        pages = []
    clerk = paper["docket_entry"]
    reading = read(pages, appeal=code in APPEALS, clerk=clerk)
    printed = "\n".join(line.text for lines in pages[:3] for line in lines)
    unstamped = "\n".join(line.text for lines in pages[:3] for line in lines if not _STAMP.match(line.text))
    doubts = [p for p in reading.problems if not p.startswith("LETTERS MISSING")]
    lost = next((p for p in reading.problems if p.startswith("LETTERS MISSING")), "")
    words = f"{reading.text}\n\n{us_reports.page_list(reading)}" if sum(len(p) for s in reading.sections for p in s.paragraphs) > 40 else ""
    if lost:
        words = ""
        info(f"WARNING: {lost}. The text of this PDF cannot be trusted, so only the PDF is saved: read it there", tool=TOOL)
    elif not words:
        info("WARNING: the PDF holds pictures of pages and no text, so only the PDF is saved: read it there", tool=TOOL)
    elif us_reports.LOST in words:
        doubts.append("some letters of the PDF could not be read: they stand as \ufffd in the text")
    scan = scanned(body)
    if scan and words:
        doubts.insert(0, "CHECK: the words were read by a machine from pictures of the pages, and some letters are wrong: compare each quotation with the PDF")
    if words and not _COURT_NAMED.search(unstamped):
        doubts.append("the first pages do not name the court, so this can be an attachment and not a decision: look at the PDF")
    if re.search(r"report\s+(?:and|&)\s+recommendation|findings\s+and\s+recommendation|proposed\s+findings", f"{unstamped[:3000]}\n{clerk[:300]}", re.I):
        doubts.append("this looks like the recommendation of a magistrate judge, or speaks of one: only a judge's order that adopts it decides")
    first = "\n".join(line.text for lines in pages[:1] for line in lines[:15] if not _STAMP.match(line.text))
    if steps := dict.fromkeys(" ".join(m[0].split()) for m in _LATER_STEP.finditer(f"{first}\n{clerk}")):
        doubts.append(f"the paper or its docket entry tells of a later step, or of what became of the decision: \"{'"; "'.join(steps)}\"")
    day = paper["decision_date"]
    stamped, named = _days(pages)
    if (stamped or named) and day not in stamped | named:
        doubts.append(f"GovInfo dates the paper {day or 'not at all'}, and its first pages say {', '.join(sorted(stamped | named))}: check the day of decision")
        day = ""
    elif not stamped | named:
        doubts.append(f"no day of decision could be read on the first pages; GovInfo says {day}")
    others = [p for p in papers if p["id"] != paper["id"] and p["decision_date"] >= paper["decision_date"]]
    if others:
        doubts.append(f"GovInfo has {len(others)} more of the same day or later under this docket number, and one can amend or replace this paper: " + "; ".join(f"{p['id']} of {p['decision_date']} ({p['docket_entry'][:70]})" for p in others[:3]))
    limits = _UNPUBLISHED.search(unstamped) or _UNPUBLISHED.search(clerk)
    for doubt in doubts:
        info(f"WARNING: {doubt}", tool=TOOL)
    if limits:
        info(f"the paper limits its use as a precedent: {' '.join(limits[0].split())}", tool=TOOL)
    info(LATER, tool=TOOL)
    core = re.sub(r"^\d+:", "", docket)
    year, _, number = core.rpartition("-")
    identity = "confirmed" if re.search(rf"(?<!\d){re.escape(year)}-0*{int(number)}(?!\d)", printed, re.I) or code == "cofc" and re.search(rf"\b{year[:2]}-0*{int(number)}[CV]?\b", printed) else "unconfirmed"
    if words:
        _law._warn_identity(identity, docket)
    fields = {
        "id": paper["id"], "jurisdiction": "us", "official": True, "court": paper["court"], "title": paper["title"], "docket": docket, "identity": identity, "version_or_as_of": day or None, "decision_date": day or None,
        "print": "paper of the court as deposited with GovInfo; reporters such as F.4th and F. Supp. 3d can print later corrections", "later_history": LATER,
        **({"opinion_of_the_court": reading.opening} if reading.opening else {}), **({"publication": " ".join(limits[0].split())} if limits else {}), **({"doubts": "; ".join(doubts)} if doubts else {}),
        **({"machine_read": True} if scan else {}), **({"docket_entry": f"note of the clerk, not the decision: {clerk[:600]}"} if clerk else {}), **({"date_on_govinfo": paper["decision_date"]} if not day else {}), "credit": CREDIT,
    }
    name = re.sub(r"[^\w-]+", "_", paper["title"])[:50].strip("_")
    _law.save_document(
        a.out, safe_filename(f"US_{paper['id'].removeprefix('USCOURTS-')}_{name}"), ".pdf", body, words, kind="judgment", title=f"{paper['title']}, No. {docket} ({paper['court']}{f', {day}' if day else ''})",
        fields=fields, scans=bool(words), source_url=final_url, retrieved_at=headers[RETRIEVED_AT], citation_url=f"{GOVINFO}/app/details/{package}/{paper['id']}",
    )


# ---------------- search ----------------


def key() -> str:
    """The person's own key for the search of GovInfo, "" when there is none."""
    value = os.environ.get(KEY, "").strip()
    if value and not (value.isascii() and value.isprintable()):  # a library that rejects a header quotes it in its error
        die(f"{KEY} holds characters that no key has: copy it again", EXIT_CREDS, tool=TOOL)
    if value.upper() == "DEMO_KEY":
        die(f"DEMO_KEY is a trial key that everybody shares, and it stops after a few questions. Set {KEY} to a key of your own. {GET_KEY}", EXIT_CREDS, tool=TOOL)
    return value


def ask(secret: str, query: str, limit: int) -> tuple[int, list[dict[str, Any]]]:
    status, body, _, _ = cached_get(
        API, json_body={"query": query, "pageSize": limit, "offsetMark": "*", "sorts": [{"field": "score", "sortOrder": "DESC"}]}, headers={"X-Api-Key": secret, "Accept": "application/json"},
        timeout=90.0, min_interval_s=1.0, follow_redirects=False, tool=TOOL,
    )
    if status in (401, 403):
        die(f"GovInfo did not accept the key in {KEY} (HTTP {status}). {GET_KEY}", EXIT_CREDS, tool=TOOL)
    if status == 429:
        die("GovInfo has had too many questions with this key: wait an hour. This says nothing about the decision", EXIT_UPSTREAM, tool=TOOL)
    try:
        got = json.loads(body) if status == 200 else None
        count, rows = int(got["count"]), got["results"]  # type: ignore[index]
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows) or count and not rows:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        die(f"the search of GovInfo answered HTTP {status} with something that is not a list of results", EXIT_UPSTREAM, tool=TOOL)
    return count, rows


def plain(words: str) -> str:
    """The words without what the search of GovInfo reads as a command. AND, OR and NOT keep their meaning, in small letters too."""
    if words.count('"') % 2:  # a quotation that never ends takes in the filters behind it, and nothing is found
        info("a quotation mark without its partner was left out of the search", tool=TOOL)
        words = words.replace('"', " ")
    return " ".join(re.sub(r'[^\w\s"\'’.&-]', " ", words).split())


def search(words: str, court: str, since: str, until: str, limit: int) -> None:
    code = "" if court == "all" else court_code(court)
    if court != "all" and not code:
        die(f"{court!r} is no court this command knows: use a code such as ca9, cand or nyed, a name such as \"9th Cir.\" or \"N.D. Cal.\", or all", EXIT_USAGE, tool=TOOL)
    if code in MISSING:
        die(f"GovInfo has nothing from {MISSING[code]}, so nothing was searched. This does not show that there is no decision: look on the site of the court, or ask a law library", EXIT_NOT_FOUND, tool=TOOL)
    if not (words := plain(words)):
        die("give words of the decision or of its title", EXIT_USAGE, tool=TOOL)
    if not (secret := key()):
        die(
            f"nothing was searched: the search of the lower federal courts needs a key of your own in the environment variable {KEY}. {GET_KEY}. Without a key you can read a decision when you know its court and docket number: "
            'fazan law us-courts text "ca7 20-1411". Supreme Court cases need no key either', EXIT_CREDS, tool=TOOL,
        )
    # Without the brackets one "or" or "not" in the words switches off the collection, the court and the days.
    query = f"collection:USCOURTS ({words})" + (f" courtcode:{code}" if code else "") + (f" publishdate:range({since or '1980-01-01'},{until or date.today().isoformat()})" if since or until else "")
    count, rows = ask(secret, query, limit)
    if any(not str(r.get("packageId")).startswith(f"USCOURTS-{code}-" if code else "USCOURTS-") for r in rows):
        die("GovInfo gave decisions of other courts than the one asked for, so its list cannot be used. Try other words", EXIT_UPSTREAM, tool=TOOL)
    if not count:
        die(f"GovInfo found nothing. This does not show that there is no decision. {GAPS}", EXIT_NOT_FOUND, tool=TOOL)
    info(f"{count} hits, {len(rows)} shown, best first. {GAPS}. {LATER}", tool=TOOL)
    for r in rows:
        paper = str(r.get("granuleId") or r.get("packageId") or "")
        emit(dict(id=paper, title=r.get("title"), court=", ".join(r.get("governmentAuthor") or []), decision_date=r.get("dateIssued"), citation_url=f"{GOVINFO}/app/details/{r.get('packageId')}/{paper}", fetch=f"fazan law us-courts text {paper}"))


def old_cases(words: str, limit: int) -> list[dict[str, Any]] | None:
    """Supreme Court cases of the bound volumes whose words match; None without a key."""
    if not (secret := key()):
        return None
    _, rows = ask(secret, f"collection:USREPORTS ({plain(words)})", limit)
    return [r for r in rows if re.fullmatch(r"USREPORTS-\d+-\d+(?:-\d+)?", str(r.get("granuleId")))]
