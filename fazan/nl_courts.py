"""Decisions of the Dutch courts from Open Data van de Rechtspraak (data.rechtspraak.nl): `fazan law nl-courts list|text`.

The service finds decisions by court and day, never by words or case number, and says nothing of a parameter it does not know:
it then gives everything, so each answer is compared with what was asked. It knows millions of ECLIs, but has a text for a part of them
only. The summary (inhoudsindicatie) is by the editors and is kept as a note. A `conclusie` is advice to the court and is saved as that.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import re
from textwrap import shorten
from typing import Any
from urllib.parse import unquote

from lxml import etree

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename
from fazan.passages import note

TOOL = "law"
SITE = "https://data.rechtspraak.nl"
PAGE = "https://uitspraken.rechtspraak.nl/details?id="  # for people
SEARCH = "https://uitspraken.rechtspraak.nl/"
CREDIT = "Raad voor de Rechtspraak, Open Data van de Rechtspraak (https://data.rechtspraak.nl)"
NOTE = note("Rechtspraak.nl")
ECLI = r"ECLI:NL:[A-Z]{2,12}:\d{4}:[A-Z0-9]{1,25}"
ADDRESS = rf"(?:uitspraken|deeplink|data)\.rechtspraak\.nl/(?:details|inziendocument|uitspraak|uitspraken/content)/?\?(?:[^#\s]*&)?id=({ECLI})(?![\w.])"
_LJN = re.compile(r"(?:LJN\W*)?([A-Z]{2}\d{4})", re.I)
AREAS = {"civil": "civielRecht", "administrative": "bestuursrecht", "criminal": "strafrecht", "international": "internationaalPubliekrecht"}
PARTIAL = "Only a part of all decisions is published there, so this does not show that there is none"
NO_WORDS = f"The service of the Dutch courts cannot search by words or by case number: a person can do that at {SEARCH}. Then ask here with the ECLI, or list a court by day with `fazan law nl-courts list`"


def _text(el: Any) -> str:
    return " ".join("".join(el.itertext()).split()) if el is not None else ""


def _name(el: Any) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _get(path: str, params: Any = None, *, ttl_s: int = _law.FRESH_S) -> tuple[int, bytes, dict[str, str], str]:
    return cached_get(f"{SITE}/{path}", params=params, headers={"Accept": "application/xml"}, timeout=90.0, ttl_s=ttl_s, min_interval_s=1.0, tool=TOOL)


def _xml(status: int, body: bytes, url: str, root: str) -> Any:
    """The answer, when it is the XML expected. Anything else is a failure of the site, never "not found"."""
    if status != 200:
        die(f"the service of the Dutch courts answered HTTP {status}, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)
    try:
        found = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
    except etree.XMLSyntaxError:
        found = None
    if found is None or _name(found) != root:
        _strange(url)
    return found


def _strange(url: str) -> None:
    die(f"the service of the Dutch courts answered in a form this command does not know, which says nothing about the decision: {url}", EXIT_UPSTREAM, tool=TOOL)


# ---------------- list ----------------


@dataclass(frozen=True)
class Court:
    address: str  # how the service names it
    name: str
    code: str  # in the ECLI
    begins: str
    ends: str


def _courts() -> list[Court]:
    status, body, _, url = _get("Waardelijst/Instanties", ttl_s=7 * 86400)
    rows = [{_name(c): _text(c) for c in row} for row in _xml(status, body, url, "Instanties")]
    found = [Court(r["Identifier"], r["Naam"], r["Afkorting"], r.get("BeginDate", ""), r.get("EndDate", "")) for r in rows if r.get("Identifier") and r.get("Naam") and r.get("Afkorting")]
    if not found:
        _strange(url)
    return found


def _plain(name: str) -> str:
    return " ".join(re.findall(r"\w+", name.casefold()))


def _court(asked: str) -> Court:
    """The one court meant by its code or its name."""
    courts, want = _courts(), _plain(asked)
    found = [c for c in courts if want in (_plain(c.code), _plain(c.name))] or [c for c in courts if want and set(want.split()) <= set(_plain(c.name).split())]
    if len(found) == 1 and found[0].code != "XX":
        return found[0]
    if len(found) > 1:
        die(f"{asked!r} fits several courts, ask with one code: {'; '.join(f'{c.code} = {c.name}' for c in found[:20])}{' ...' if len(found) > 20 else ''}", EXIT_USAGE, tool=TOOL)
    die(f"{asked!r} is no Dutch court of this service. Use the code in an ECLI or the Dutch name: HR (Hoge Raad), PHR (advice to the Hoge Raad), RVS (Raad van State), CRVB, CBB, GHAMS (Gerechtshof Amsterdam), RBAMS (Rechtbank Amsterdam)", EXIT_USAGE, tool=TOOL)
    raise AssertionError("unreachable")


@dataclass(frozen=True)
class Entry:
    ecli: str
    court: str
    day: str  # YYYY-MM-DD
    number: str
    summary: str


def _feed(params: list[tuple[str, str]], limit: int) -> tuple[list[Entry], int]:
    """(the decisions of a list, how many there are)."""
    status, body, _, url = _get("uitspraken/zoeken", [*params, ("max", str(limit)), ("sort", "DESC")])
    feed = _xml(status, body, url, "feed")
    count = re.search(r": (\d+)$", _text(feed.find("{*}subtitle")))
    found = []
    for e in feed.iterfind("{*}entry"):
        ecli = _text(e.find("{*}id"))
        title = re.fullmatch(rf"({ECLI}), (.+?), (\d\d)-(\d\d)-(\d{{4}})(?:, (.*))?", _text(e.find("{*}title")))
        if not title or title[1] != ecli:
            _strange(url)
        found.append(Entry(ecli, title[2], f"{title[5]}-{title[4]}-{title[3]}", title[6] or "", _text(e.find("{*}summary"))))  # type: ignore[index]
    if not count or len(found) != min(int(count[1]), limit):
        _strange(url)
    return found, int(count[1])  # type: ignore[index]


def _show(e: Entry) -> None:
    emit({
        "id": e.ecli, "title": f"{e.court}, {e.ecli}", "court": e.court, "decision_date": e.day, "file_number": e.number, "summary_by_editors": shorten(e.summary, 400, placeholder=" ..."),
        "citation_url": PAGE + e.ecli, "fetch": f"fazan law nl-courts text {e.ecli}",
    })


def cmd_list(a: argparse.Namespace) -> None:
    frm, to = (_law._check_date8(d, flag) for d, flag in ((a.frm, "--from"), (a.to, "--to")))
    first, last = _law._iso_date(frm or ""), _law._iso_date(to or _law._today8())
    if a.limit < 1 or a.limit > 100:
        die("--limit goes from 1 to 100: ask for fewer days, never for the whole list", EXIT_USAGE, tool=TOOL)
    if first > last:
        die("--from is later than --to, or than today", EXIT_USAGE, tool=TOOL)
    court = _court(a.court)
    params = [("creator", court.address), ("date", first), ("date", last), ("return", "DOC")]
    if a.area:
        params.append(("subject", f"http://psi.rechtspraak.nl/rechtsgebied#{AREAS[a.area]}"))
    found, total = _feed(params, a.limit)
    if any(not first <= e.day <= last or (e.ecli.split(":")[2] != court.code and _plain(e.court) != _plain(court.name)) for e in found):
        die("the service of the Dutch courts gave decisions of other courts or days than those asked for, so its answer cannot be used", EXIT_UPSTREAM, tool=TOOL)
    if first < court.begins or court.ends and last > court.ends:
        info(f"{court.name} gave decisions from {court.begins}{f' to {court.ends}' if court.ends else ' on'}. Many courts merged in 2013 under new names, and the service does not add the old or new court by itself", tool=TOOL)
    if not found:
        die(f"no decision of {court.name} from {first} to {last}{' in this area of law' if a.area else ''} has a text on the service. {PARTIAL}. {NO_WORDS}", EXIT_NOT_FOUND, tool=TOOL)
    more = " Ask for fewer days to see the others." if total > len(found) else ""
    info(
        f"{total} decision(s) with a text, {len(found)} shown, those changed last on the site first.{more} `summary_by_editors` is not by the court: never quote it as the decision. "
        "Decisions without a published text are not listed", tool=TOOL,
    )
    for e in found:
        _show(e)


def cmd_search(a: argparse.Namespace) -> None:
    die(NO_WORDS, EXIT_USAGE, tool=TOOL)


# ---------------- one decision ----------------


_INLINE = {"emphasis", "superscript", "subscript", "link", "ulink", "phrase", "remark", "citetitle", "quote", "inlinemediaobject", "imageobject", "footnote-ref", "alt", "textobject"}
_RAISED = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")
IMAGE = "[IMAGE: see the page]"


def _item(el: Any) -> str:
    """What the page prints before an entry of a list: "- ", "2. ", "b. " or "iv. "."""
    around = el.getparent()
    if _name(around) != "orderedlist":
        return "- "
    n, style = [e for e in around if _name(e) == "listitem"].index(el) + 1, around.get("numeration") or "arabic"
    letter = chr(96 + n) if n <= 26 else str(n)
    roman = f"{'x' * (n // 10)}{('', 'i', 'ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix')[n % 10]}" if n < 40 else str(n)
    mark = {"loweralpha": letter, "upperalpha": letter.upper(), "lowerroman": roman, "upperroman": roman.upper()}.get(style, str(n))
    return f"{mark}. "


@dataclass
class _Page:
    """Writes a document out line by line. Nothing is left out: footnotes follow the paragraph they stand in."""

    lines: list[str] = field(default_factory=list)
    buffer: list[str] = field(default_factory=list)
    footnotes: list[Any] = field(default_factory=list)
    number: str = ""  # of the paragraph that comes next
    counted: int = 0

    def end(self, *, heading: bool = False) -> None:
        text, self.buffer = " ".join("".join(self.buffer).split()), []
        if text:
            line, self.number = f"{self.number} {text}".strip(), ""
            self.lines.append(f"## {line}" if heading and len(line) < 150 else line)
        waiting, self.footnotes = self.footnotes, []
        for f in waiting:
            self.counted += 1
            words = _Page()
            words.read(f)
            words.end()
            self.lines.append(f"[footnote {f.get('label') or self.counted}] {' '.join(words.lines)}")

    def read(self, el: Any) -> None:
        self.buffer.append(el.text or "")
        for child in el:
            self.child(child)
            self.buffer.append(child.tail or "")

    def child(self, el: Any) -> None:
        name = _name(el)
        if not name:  # <?linebreak?> or a comment
            self.buffer.append(" ")
        elif name == "footnote":
            self.footnotes.append(el)
        elif name == "nr":
            if self.number:  # a number with no words of its own
                self.lines.append(self.number)
            self.number = _text(el)
        elif name == "row":
            self.end()
            cells = []
            for cell in el:
                inner = _Page(counted=self.counted)
                inner.read(cell)
                inner.end()
                self.counted = inner.counted
                cells.append(" ".join(x.removeprefix("## ") for x in inner.lines))
            self.lines.append(" | ".join(cells).strip(" |"))
        elif name == "imagedata":
            self.buffer.append(f" {IMAGE} ")
        elif name == "superscript" and re.fullmatch(r"[\d+-]+", _text(el)):
            self.buffer.append(_text(el).translate(_RAISED))  # "10⁶" must not become 106
        elif name in _INLINE:
            self.read(el)
        else:
            self.end()
            if name == "listitem":
                self.buffer.append(_item(el))
                for n, part in enumerate(el):
                    if n or not _name(part) == "para":
                        self.child(part)
                    else:
                        self.read(part)
            else:
                self.read(el)
            self.end(heading=name in ("title", "bridgehead"))


def _written(el: Any) -> list[str]:
    page = _Page()
    page.read(el)
    page.end()
    return [*(line for line in page.lines if line not in ("", "-")), *([page.number] if page.number else [])]


def _by_ljn(ljn: str) -> str:
    """The ECLI that took the place of a number from before 2013."""
    found, total = _feed([("replaces", ljn)], 20)
    if len(found) == 1 and total == 1:
        return found[0].ecli
    if not found:
        die(f"the service of the Dutch courts knows no decision with the old number {ljn}. {PARTIAL}. {NO_WORDS}", EXIT_NOT_FOUND, tool=TOOL)
    if total > len(found):
        die(f"the service of the Dutch courts gave {total} decisions for the old number {ljn}: its search has changed, so this shows nothing", EXIT_UPSTREAM, tool=TOOL)
    for e in found:
        _show(e)
    die(f"{total} decisions took the place of the old number {ljn}: choose one, and ask with its ECLI", EXIT_USAGE, tool=TOOL)
    raise AssertionError("unreachable")


def _resolve(asked: str) -> str:
    text = " ".join(unquote(asked).split())
    if address := re.search(ADDRESS, text, re.I):
        text = address[1]
    if re.fullmatch(ECLI, text, re.I):
        if text.upper().startswith("ECLI:NL:XX:"):
            die(f"{text.upper()} is a Dutch number for the decision of a foreign court: read it at that court. {PAGE}{text.upper()} may say which it is", EXIT_USAGE, tool=TOOL)
        return text.upper()
    if old := _LJN.fullmatch(text):
        return _by_ljn(old[1].upper())
    die(f"{asked!r} is no number this command can read: write an ECLI (ECLI:NL:RVS:2022:93), its address on rechtspraak.nl, or an old LJN (AB1234). {NO_WORDS}", EXIT_USAGE, tool=TOOL)
    raise AssertionError("unreachable")


def _relations(about: Any) -> tuple[list[str], list[str]]:
    """(later, other) decisions in the same case that the data name, with the outcome."""
    later, other = [], []
    for r in about.iterfind("{*}relation"):
        stage = next((v for k, v in r.attrib.items() if etree.QName(k).localname == "aanleg"), "")
        (later if stage.endswith("/latereAanleg") else other).append(_text(r))
    return later, other


def cmd_text(a: argparse.Namespace) -> None:
    ecli = _resolve(a.id)
    status, body, headers, url = _get("uitspraken/content", {"id": ecli})
    if status == 404:
        try:
            unknown = json.loads(body).get("status") == 404
        except (ValueError, AttributeError):
            unknown = False  # an address that has moved answers 404 with nothing in it
        if unknown:
            die(f"the service of the Dutch courts does not know {ecli}. Compare it with where you read it", EXIT_NOT_FOUND, tool=TOOL)
    root = _xml(status, body, url, "open-rechtspraak")
    about = root.find("{*}RDF/{*}Description")
    said = lambda name: _text(about.find(f"{{*}}{name}"))  # noqa: E731
    if about is None or said("identifier") != ecli:
        die(f"the service of the Dutch courts answered with something that is not the decision {ecli}: {url}", EXIT_UPSTREAM, tool=TOOL)
    if new := said("isReplacedBy"):
        die(f"{ecli} was given by mistake and withdrawn. The decision now has the number {new}: ask with that", EXIT_NOT_FOUND, tool=TOOL)
    document = next((e for e in root if _name(e) in ("uitspraak", "conclusie")), None)
    court, day, kind = said("creator"), said("date"), said("type")
    numbers = ", ".join(_text(n) for n in about.iterfind("{*}zaaknummer"))
    if not court or not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
        _strange(url)
    later, other = _relations(about)
    advice = kind == "Conclusie" or (document is not None and _name(document) == "conclusie")
    lines = _written(document) if document is not None else []
    if not lines:
        named = f". The data name: {'; '.join([*later, *other])}" if later or other else ""
        die(
            f"{ecli} exists ({court}, {day}, {numbers or 'no case number'}), but the service has only its data and no text, so nothing was saved{named}. "
            + ("Disciplinary decisions are printed at https://tuchtrecht.overheid.nl/" if ecli.split(":")[2].startswith("T") else f"It may be printed in a law journal, and the court can be asked for a copy: {PAGE}{ecli}"), EXIT_NOT_FOUND, tool=TOOL,
        )
    if not (document.get("id") or "").startswith(f"{ecli}:"):
        die(f"the text in the answer of the service does not carry the number {ecli}: {url}", EXIT_UPSTREAM, tool=TOOL)

    certain = day[:4] == ecli.split(":")[3] and day.replace("-", "") <= _law._today8()
    if not certain:
        info(f"WARNING: the data give {day} as the day of decision, which does not fit the number {ecli}: read the day in the decision before you cite it", tool=TOOL)
    if advice:
        info("WARNING: this is a conclusie, the advice of an advocate general, and not a judgment: never write that the court held these words. The court may have decided otherwise", tool=TOOL)
    if ecli.split(":")[2].startswith("O"):
        info("WARNING: this is a court of the Caribbean part of the Kingdom, which applies the law of its own islands: it can differ from the law of the Netherlands", tool=TOOL)
    if later:
        info(f"WARNING: the data name what came later in this case: {'; '.join(later)}. Read it before you rely on this one", tool=TOOL)
    else:
        info("the data name no later decision in this case. That does not show that there was none, or that nobody appealed", tool=TOOL)
    if other:
        info(f"other decisions in this case that the data name: {'; '.join(other)}", tool=TOOL)
    if pictures := sum(line.count(IMAGE) for line in lines):
        info(f"WARNING: {pictures} image(s) are not in the text saved: look at them on {PAGE}{ecli}", tool=TOOL)
    if len(" ".join(lines)) < _law.MIN_TEXT:
        info(f"WARNING: the text published is very short, maybe not the whole decision: compare it with {PAGE}{ecli}", tool=TOOL)
    summary = next((e for e in root if _name(e) == "inhoudsindicatie"), None)
    notes = [f"{NOTE}Summary by the editors (inhoudsindicatie): {line.removeprefix('## ')}" for line in (_written(summary) if summary is not None else []) if re.search(r"\w", line)]
    if notes:
        info("the lines marked `Rechtspraak.nl note, not law` are the editors' summary: do not quote them as the decision", tool=TOOL)
    label = "Conclusie: advice to the court, not a judgment" if advice else kind or "Uitspraak"
    _law.save_document(
        a.out,
        safe_filename(ecli.replace(":", "_")),
        ".xml",
        body,
        "\n\n".join([f"## {court}, {ecli} ({label})", *lines, *notes]),  # `doubts` reads the court from this heading
        kind="document" if advice else "judgment",
        title=f"{court}, {day}, {ecli}",
        fields={
            "id": ecli, "jurisdiction": "nl", "official": True, "court": court, "title": f"{court}, {day}, {numbers}", "type": label, "advice": advice, "file_numbers": numbers, "ecli": ecli, "identity": "confirmed",
            "version_or_as_of": day if certain else None, "decision_date": day if certain else None, "published_on_site": said("issued"), "last_change_on_site": said("modified"),
            "later_decisions": "; ".join(later), "other_decisions_in_the_case": "; ".join(other), "credit": CREDIT,
        },
        source_url=url,
        retrieved_at=headers[RETRIEVED_AT],
        citation_url=PAGE + ecli,
        min_text=0,
    )


def add_parser(top: Any) -> None:
    nl = top.add_parser("nl-courts", help="Decisions of the Dutch courts by ECLI, or listed by court and day, from Open Data van de Rechtspraak; no search by words").add_subparsers(dest="cmd", required=True)
    p = nl.add_parser("list", help="List the published decisions of one court by day, with the editors' summaries", description=f"Lists the decisions of one court that have a text. {NO_WORDS}.")
    p.add_argument("--court", required=True, help="the code in the ECLI (HR, RVS, CRVB, CBB, GHAMS, RBAMS; PHR for advice to the Hoge Raad), or the Dutch name")
    p.add_argument("--from", dest="frm", required=True, help="Decided on or after YYYYMMDD")
    p.add_argument("--to", help="Decided on or before YYYYMMDD (default: today)")
    p.add_argument("--area", choices=list(AREAS), help="area of law; tax and social security belong to administrative")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_list)
    p = nl.add_parser("search", help="Not possible here: says where a person can search by words", description=NO_WORDS)
    p.add_argument("query", nargs="*")
    p.set_defaults(fn=cmd_search)
    p = nl.add_parser("text", help="Download one decision, or one advice of an advocate general (official XML and its text)")
    p.add_argument("id", help="ECLI:NL:..., its address on rechtspraak.nl, or an old LJN such as AB1234")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
