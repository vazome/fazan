"""US federal regulations: the Code of Federal Regulations from ecfr.gov, `fazan law us search|text|applicable`. The statutes
(the US Code, ids such as us/usc/29/207) go through the same commands and are read by `usc.py`.

eCFR gives each section as it stood on a day since January 2017. A version counts from the day its amendment took effect, also
when the editors entered it later. eCFR says nothing of courts: a rule that a judge has struck down stays in the text until the
agency takes it out. When a new wording starts, and for whom, stands in the DATES of the document in the Federal Register.
State law and court rulings are not here.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import re
from typing import Any
from urllib.parse import quote, unquote

from lxml import etree

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, now_iso, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note

TOOL = "law"
SITE = "https://www.ecfr.gov/"
VERSIONS = f"{SITE}api/versioner/v1/"
REGISTER = "https://www.federalregister.gov/api/v1/documents.json"
FIRST = "20170103"  # by this day the first inventory of every title was in; the dates of that inventory are not those of its wordings
NOTE, REGISTER_NOTE, OUR_NOTE = note("eCFR"), note("Federal Register"), note("Fazan")
COURTS = (
    "court rulings are not shown here: eCFR goes on printing a rule that a court has struck down or suspended, without any mark. "
    "Say in the answer whether you looked for rulings on this provision, and that statutes and state law were not compared here"
)
MAX_PAGES = 20  # of the list of versions of a part, 1000 each
MAX_REGISTER = 3  # pages of documents that changed a part, 1000 each
MAX_GUESSED = 3  # documents tied to a new wording by its day alone
_MONTHS = "January February March April May June July August September October November December".split()
_DATE = re.compile(rf"\b({'|'.join(f'{m[:3]}(?:{m[3:]}|t?\\.)' if m != 'May' else m for m in _MONTHS)})\s+(\d{{1,2}}),\s+(\d{{4}})\b")
_CITE = re.compile(r"\b(\d{1,3}) FR (\d{1,6})\b")
_COURT = re.compile(r"\b(?:courts?|vacat\w+|judgments?|enjoin\w*|injunction|struck down|set aside|remand\w*)\b", re.I)
_INLINE = {"I", "E", "SU", "sup", "sub", "FR", "AC", "strong", "em", "b", "i", "u", "span", "br", "a", "FTREF", "img", "MATH"}
# Written by the editors, or about where the words come from. EFFDNOT can print a text that is not in force yet, or no longer.
_EDITORS = {"CITA", "AUTH", "SOURCE", "SECAUTH", "PARAUTH", "EFFDNOT", "EFFDNOTP", "EDNOTE", "XREF", "CROSSREF", "APPRO"}


# ---------------- asking the two sites ----------------


def _get(url: str, params: dict[str, Any] | None = None) -> tuple[int, bytes, str, str]:
    status, body, headers, address = cached_get(url, params=params, timeout=120.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    return status, body, address, headers[RETRIEVED_AT]


def _json(url: str, holds: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """A JSON answer that has the field `holds`; anything else is a failure of the site."""
    status, body, address, _ = _get(url, params)
    try:
        found = json.loads(body) if status == 200 else None
    except ValueError:
        found = None
    if not isinstance(found, dict) or holds not in found:
        die(f"ecfr.gov gave no usable answer for {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return found


def _iso8(day: str) -> str:
    return day.replace("-", "")


def _years_before(day: str, years: int) -> str:
    return f"{int(day[:4]) - years}{day[4:]}".replace("0229", "0228")


def _covered(title: str) -> str:
    """The last day up to which eCFR has worked in the changes of a title."""
    found = _json(f"{VERSIONS}titles.json", "titles")
    row = next((t for t in found["titles"] if str(t.get("number")) == title), None)
    if row is None or row.get("reserved"):
        die(f"the Code of Federal Regulations has no title {title}" + (": it is reserved" if row else ""), EXIT_NOT_FOUND, tool=TOOL)
    if row.get("processing_in_progress") or not row.get("up_to_date_as_of"):
        die(f"ecfr.gov is working on title {title} at the moment; try again later", EXIT_UPSTREAM, tool=TOOL)
    return _iso8(row["up_to_date_as_of"])


@dataclass(frozen=True)
class Version:
    day: str  # when the amendment took effect; in the first inventory, a day of the title as a whole
    entered: str
    name: str  # of the section or appendix: "541.600"
    kind: str  # section or appendix
    substantive: bool
    removed: bool


def _versions(title: str, part: str, **of: str) -> list[Version]:
    """Every version of one section or appendix, or of all in a part, oldest first."""
    rows: list[dict[str, Any]] = []
    for page in range(1, MAX_PAGES + 1):
        found = _json(f"{VERSIONS}versions/title-{title}.json", "content_versions", {"part": part, **of, **({"page": page} if page > 1 else {})})
        rows += found["content_versions"]
        if page >= int(found.get("meta", {}).get("total_pages") or 1):
            break
    else:
        die(f"{title} CFR part {part} has too many versions to read; name a section", EXIT_UPSTREAM, tool=TOOL)
    # A section moved to another subpart is removed and added on one day: the one that is there counts.
    return sorted((Version(_iso8(r["date"]), _iso8(r["issue_date"]), r["identifier"], r["type"], r["substantive"], r["removed"]) for r in rows), key=lambda v: (v.day, v.entered, not v.removed))


@dataclass(frozen=True)
class Page:
    root: Any
    url: str
    retrieved: str
    body: bytes


def _full(title: str, part: str, day: str, **of: str) -> Page | None:
    """A section, an appendix or a whole part as it stood on a day. None: eCFR says that it has none."""
    status, body, address, retrieved = _get(f"{VERSIONS}full/{_law._iso_date(day)}/title-{title}.xml", {"part": part, **of})
    if status == 404 and b"No matching content found" in body:
        return None
    try:
        root = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)) if status == 200 else None
    except etree.XMLSyntaxError:
        root = None
    if root is None or root.get("N") != (next(iter(of.values())) if of else part):
        die(f"ecfr.gov gave no text for {address} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return Page(root, address, retrieved, body)


# ---------------- the words of a provision ----------------


def _word(e: Any, before: str) -> str:
    """The words of one element inside a line. A raised figure is written ^2, so that 10 to the power of 2 does not read 102."""
    if not isinstance(e.tag, str) or e.tag in _EDITORS:
        return ""
    if e.tag == "img":  # by its name, so that two dates with different pictures do not look the same
        return f"[IMAGE {(e.get('src') or '').rpartition('/')[2]}: see the page]"
    words = _inline(e)
    if e.tag == "FR" or e.tag == "sup" and (e.tail or "").lstrip().startswith("⁄"):  # 1 1/2, not 11/2
        return (" " if before.isdigit() else "") + words
    if e.tag in ("sup", "SU") or e.tag == "E" and (e.get("T") or "").startswith("51"):
        return "^" * bool(words.strip()) + words
    return words if e.tag in _INLINE and e.tag != "br" else f" {words} "


def _inline(node: Any) -> str:
    out = node.text or ""
    for child in node:
        out += _word(child, out[-1:]) + (child.tail or "")
    return out


def _lines(node: Any, editors: bool = False) -> list[str]:
    """The words of a provision line by line; with `editors`, those that its editors added instead."""
    out: list[str] = []
    held = ""

    def flush() -> None:
        nonlocal held
        if words := " ".join(held.split()):
            out.append(words)
        held = ""

    def walk(e: Any, law: bool) -> None:
        nonlocal held
        wanted = law != editors
        held += (e.text or "") * wanted
        for child in e:
            name = child.tag if isinstance(child.tag, str) else ""
            if name in _INLINE:
                held += _word(child, held[-1:]) * wanted
            elif name == "TR":
                flush()
                held += " | ".join(" ".join(_inline(cell).split()) for cell in child) * wanted
                flush()
            elif name and name != "HEAD":
                flush()
                walk(child, law and name not in _EDITORS)
                flush()
            held += (child.tail or "") * wanted
        flush()

    walk(node, True)
    return out


def _head(node: Any) -> str:
    return " ".join(_inline(h).split()) if (h := node.find("HEAD")) is not None else ""


def _label(name: str, kind: str) -> str:
    return f"§ {name}" if kind == "section" else name


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force, or unknown when eCFR cannot show the day
    printed: str
    plain: str  # to compare two dates
    cites: frozenset[tuple[int, int]] = frozenset()  # (volume, page) of the Federal Register that its history names
    pending: frozenset[tuple[int, int]] = frozenset()  # and of coming changes it links to
    limits: tuple[str, ...] = ()  # notes on a start, an end or a delay of these words
    page: Page | None = None


def _block(name: str, kind: str) -> str:
    return name if kind == "section" else re.sub(r"[^\w.]+", "-", name).strip("-")


def _without_words(name: str, kind: str, state: str, mark: str, title: str = "", notes: tuple[str, ...] = (), page: Page | None = None) -> Wording:
    head = heading(f"{_block(name, kind)} — {_label(name, kind)}{f': {title}' if title else ''}", [mark])
    return Wording(state, "\n".join([head, "[no words on this date]" if state != "unknown" else "[could not be read]", *notes]), state, page=page)


def _read(page: Page, node: Any, versions: list[Version], day: str) -> Wording:
    """versions: those of this provision."""
    name, kind = node.get("N"), (node.get("TYPE") or "SECTION").lower()
    now = next((v for v in reversed(versions) if v.day <= day), None)
    title = re.sub(r"^[\s—–:-]+", "", _head(node).removeprefix("§").strip().removeprefix(name))
    lines, told = _lines(node), _lines(node, editors=True)
    notes = [NOTE + words for words in told]
    links = [" ".join("".join(x.itertext()).split()) for x in node.iter("XREF")]
    pending = frozenset((int(v), int(p)) for words in links for v, p in _CITE.findall(words))
    if not re.search(r"\w", " ".join(lines)):
        if links:  # an empty place, made for a text that was published and has not started
            return _without_words(name, kind, "not_yet_in_force", "NOT YET IN FORCE on this date: eCFR only links to a text to come", "", tuple(notes), page)
        if re.search(r"\[(?:reserved|removed)", _head(node), re.I) or not title:
            return _without_words(name, kind, "not_in_force", "NOT IN FORCE on this date: reserved, without a text" + (f" since {now.day}" if now and now.day > FIRST else ""), "", tuple(notes), page)
        return _without_words(name, kind, "unknown", "CHECK: eCFR prints no words here", title, tuple(notes), page)
    if now is None:
        marks = ["CHECK: the list of versions does not say since when these words hold"]
    else:
        marks = [f"in force since {now.day}" if now.day > FIRST else f"text of the act since {FIRST}"]
        if now.day <= FIRST:
            notes.append(f"{OUR_NOTE}these words are older than {_law._iso_date(FIRST)}, or began on it: eCFR keeps nothing from before")
        elif any(_iso8(x.get("ID") or "")[:8] == now.day for x in node.iter("XREF")):
            notes.append(f"{OUR_NOTE}eCFR counts a version from {_law._iso_date(now.day)} because it added the link to a coming change: the words can be older")
    limits = tuple(" ".join(" ".join(e.itertext()).split()) for e in node.iter("EFFDNOT", "EFFDNOTP"))
    cites = frozenset((int(v), int(p)) for e in node.iter("CITA") for v, p in _CITE.findall("".join(e.itertext())))
    head = heading(f"{_block(name, kind)} — {_label(name, kind)}{f': {title}' if title else ''}", marks)
    return Wording("in_force" if now else "unknown", "\n".join([head, *lines, "", *notes]).rstrip(), "\n".join(lines), cites, pending, limits, page)


# ---------------- which provision ----------------


@dataclass(frozen=True)
class Place:
    title: str
    part: str
    name: str = ""  # of a section or appendix as eCFR writes it; "" for the whole part
    kind: str = "section"

    @property
    def act(self) -> str:
        return f"us/{self.title}/{self.part}"

    @property
    def query(self) -> dict[str, str]:
        return {self.kind: self.name} if self.name else {}

    @property
    def cited(self) -> str:
        """The address on eCFR for people."""
        end = "" if not self.name else f"/section-{self.name}" if self.kind == "section" else f"/appendix-{quote(self.name)}"
        return f"{SITE}current/title-{self.title}/part-{self.part}{end}"


def _named(a: argparse.Namespace) -> tuple[Place, list[str]]:
    """(the part, the ways its provision can be written). The parentheses in § 1.401(k)-1 belong to its number, those in § 541.600(a) name a paragraph."""
    found = recognise(a.id)
    if found is None or found.source != "us":
        die(f"{a.id!r} is not a part of the US Code of Federal Regulations: write title and part, such as us/29/541, or an address on ecfr.gov. A section of the statutes is us/usc/29/207. Find either with `fazan search --in us WORDS`. State law is not covered", EXIT_USAGE, tool=TOOL)
    place = Place(*found.id.split("/")[1:])
    held = unquote(found.provision)
    said = f"{place.part}{held}" if held.startswith(".") else next((x.partition("-")[2] for x in held.split("/") if x.startswith(("section-", "appendix-"))), "")
    said = " ".join((a.article or said).split())
    if not said:
        return place, []
    if re.match(r"(?:appendix|supplement|table|figure|exhibit|annex|schedule|attachment)\b", said, re.I):
        return place, [said]
    number = re.sub(r"^(?:§+|sections?|sec\.|s\.)\s*", "", said, flags=re.I)
    if not re.fullmatch(r"\d[\w.()-]*", number):
        die(f'{said!r} is not a provision: write 541.600, 600 or "appendix A"', EXIT_USAGE, tool=TOOL)
    if not number.startswith(f"{place.part}."):
        if "." in number:
            die(f"§ {number} is not in part {place.part}: the part is the number before the full stop", EXIT_USAGE, tool=TOOL)
        number = f"{place.part}.{number}"
    return place, list(dict.fromkeys([re.sub(r"(?:\([^()]*\))+$", "", number), number]))


def _provision(place: Place, said: list[str]) -> tuple[Place, list[Version]]:
    """The provision as eCFR names it, with its versions."""
    if said[0][0].isdigit():
        for number in said:
            if versions := _versions(place.title, place.part, section=number):
                return Place(place.title, place.part, versions[-1].name), versions
    else:  # "appendix A" for "Appendix A to Part 1026"
        plain = lambda s: re.sub(r"\W+", " ", s.lower()).strip() + " "  # noqa: E731
        held = [v for v in _versions(place.title, place.part) if v.kind == "appendix" and plain(v.name).startswith(plain(said[0]))]
        names = list(dict.fromkeys(v.name for v in held))
        names = [n for n in names if plain(n) == plain(said[0])] or names
        if len(names) > 1:
            die(f"{place.act} has several: {'; '.join(names[:20])}. Write the whole name", EXIT_USAGE, tool=TOOL)
        if names:
            return Place(place.title, place.part, names[0], "appendix"), [v for v in held if v.name == names[0]]
    die(f"{place.title} CFR part {place.part} has no {said[0]} on ecfr.gov, now or since {_law._iso_date(FIRST)}: look at {place.cited}", EXIT_NOT_FOUND, tool=TOOL)


def _part_title(place: Place, day: str) -> str:
    """"29 CFR Part 541: Defining and ...", as far as eCFR has the part on that day."""
    status, body, *_ = _get(f"{VERSIONS}structure/{_law._iso_date(day)}/title-{place.title}.json", {"part": place.part})
    told = ""
    try:
        nodes = [json.loads(body)] if status == 200 else []
        while nodes and not told:
            node = nodes.pop()
            told = node["label_description"] if node.get("type") == "part" else ""
            nodes += node.get("children") or []
    except (ValueError, KeyError, TypeError):
        pass  # the words do not depend on it
    return f"{place.title} CFR Part {place.part}{f': {told}' if told else ''}"


def _on(place: Place, versions: list[Version], day: str) -> Wording:
    """One provision on a day that eCFR covers."""
    page = _full(place.title, place.part, day, **place.query)
    if page is not None:
        return _read(page, page.root, versions, day)
    now = next((v for v in reversed(versions) if v.day <= day), None)
    if now is None:
        return _without_words(place.name, place.kind, "not_yet_in_force", f"NOT YET IN FORCE on this date: eCFR first lists it on {versions[0].day}")
    if not now.removed:
        die(f"ecfr.gov lists {_label(place.name, place.kind)} for {_law._iso_date(day)} and gives no text of it; try again later", EXIT_UPSTREAM, tool=TOOL)
    return _without_words(place.name, place.kind, "not_in_force", f"NOT IN FORCE on this date: removed from {now.day}")


def _before(place: Place, day: str) -> str:
    """Where else to look for a day before eCFR begins."""
    yearly = f"https://www.govinfo.gov/link/cfr/{place.title}/{place.part}?" + (f"sectionnum={quote(place.name.partition('.')[2])}&" if place.kind == "section" and place.name else "") + f"year={day[:4]}"
    return f"eCFR cannot show {_law._iso_date(day)}: its record begins on {_law._iso_date(FIRST)}. The printed yearly edition shows one day of that year: {yearly}"


# ---------------- the Federal Register ----------------


@dataclass(frozen=True)
class Document:
    """A rule in the Federal Register that names the part among those it changes."""

    number: str
    title: str
    cite: str
    volume: int
    pages: tuple[int, int]
    published: str
    effective: str  # "" when it gives no day
    dates: str
    action: str
    abstract: str
    url: str

    def holds(self, cites: frozenset[tuple[int, int]]) -> bool:
        return any(volume == self.volume and self.pages[0] <= page <= self.pages[1] for volume, page in cites)

    @property
    def told(self) -> str:
        return f"{self.cite} ({self.published and _law._iso_date(self.published)}), {self.title[:200]}"


def _documents(place: Place, since: str) -> tuple[list[Document], dict[str, bool]]:
    """(the rules published since a day that name this part, the open point when the list is not whole)."""
    fields = ("document_number", "title", "citation", "volume", "start_page", "end_page", "publication_date", "effective_on", "dates", "action", "abstract", "html_url")
    asked = {
        "conditions[cfr][title]": place.title, "conditions[cfr][part]": place.part, "conditions[type][]": "RULE", "conditions[publication_date][gte]": _law._iso_date(since),
        "order": "newest", "per_page": 1000,
    }
    out: list[Document] = []
    for page in range(1, MAX_REGISTER + 1):
        status, body, *_ = _get(f"{REGISTER}?{'&'.join(f'fields[]={f}' for f in fields)}&{'&'.join(f'{k}={v}' for k, v in {**asked, 'page': page}.items())}")
        try:
            found = json.loads(body) if status == 200 else {}
            for r in found.get("results", []):  # left out when there are none
                out.append(Document(
                    r["document_number"], " ".join(r["title"].split()), r["citation"] or "", int(r["volume"] or 0), (int(r["start_page"] or 0), int(r["end_page"] or 0)), _iso8(r["publication_date"]),
                    _iso8(r["effective_on"] or ""), " ".join((r["dates"] or "").split()), r["action"] or "", " ".join((r["abstract"] or "").split()), r["html_url"],
                ))
            total = int(found["count"])
        except (ValueError, KeyError, TypeError):
            return out, {f"the Federal Register gave no usable answer (HTTP {status}), so the rules on when a wording starts were not all read. Try again later": True}
        if len(out) >= total:
            return out, {}
    return out, {f"the Federal Register lists {total} rules on this part since {_law._iso_date(since)}, and only the newest {len(out)} were read": False}


def us_dates(text: str) -> list[str]:
    """Dates written the American way, as YYYYMMDD."""
    return sorted({f"{y}{next(n for n, name in enumerate(_MONTHS, 1) if name[:3] == m[:3]):02d}{int(d):02d}" for m, d, y in _DATE.findall(text)})


def _late(documents: list[Document], covered: str, day: str) -> list[str]:
    """Rules in force by a day that eCFR has not reached, published after the last day it covers."""
    return [
        f"{d.told}, {'in force ' + _law._iso_date(d.effective) if d.effective else 'without a day of its start'}: it changes this part, and eCFR has worked in the changes up to {_law._iso_date(covered)} only"
        for d in documents if covered < d.published <= day and d.effective <= day
    ]


def _linked(w: Wording, documents: list[Document], day: str) -> tuple[dict[str, Document | None], list[str]]:
    """({change in force by a day that the text only links to: its rule}, coming changes). eCFR works a change in on the day it
    starts and takes the link away, but a change for a limited time stays a link while it is in force."""
    missing: dict[str, Document | None] = {}
    coming: list[str] = []
    for cite in sorted(w.pending):
        d = next((d for d in documents if d.holds(frozenset([cite]))), None)
        if d is None:
            missing[f"the change at {cite[0]} FR {cite[1]}, to which the text links: when it starts could not be read"] = None
        elif d.effective <= day:
            missing[f"{d.told}, {'in force ' + _law._iso_date(d.effective) if d.effective else 'without a day of its start'}: the text only links to it. Read it: {d.url}"] = d
        else:
            coming.append(f"a change was published and starts later, on {_law._iso_date(d.effective)}: {d.told}")
    return missing, coming


# ---------------- commands ----------------


def find_parts(query: str) -> list[dict[str, str]]:
    """Parts of the Code: first those with the words in their title, then those whose sections have them."""
    found = _json(f"{SITE}api/search/v1/counts/hierarchy", "children", {"query": query, "date": "current"})
    rows: list[tuple[tuple[Any, ...], dict[str, str]]] = []
    plain = lambda s: re.findall(r"\w+", s.lower())  # noqa: E731
    asked = plain(query)

    def walk(node: dict[str, Any], title: str) -> None:
        title = node["hierarchy"] if node["level"] == "title" else title
        if node["level"] == "part" and node.get("hierarchy"):
            name = " ".join(re.sub(r"</?strong>", "", node.get("heading") or "").split())
            place, words = Place(title, node["hierarchy"]), plain(name)
            has = sum(any(w.startswith(q) for w in words) for q in asked)
            rows.append(((-has, -(node.get("max_score") or 0)), {"id": place.act, "title": f"{title} CFR Part {place.part}: {name}", "citation_url": place.cited}))
        for child in node.get("children") or []:
            walk(child, title)

    try:
        for top in found["children"]:
            walk(top, "")
    except (KeyError, TypeError):
        die("ecfr.gov search answered in a form that cannot be read; try again later", EXIT_UPSTREAM, tool=TOOL)
    return [row for _, row in sorted(rows, key=lambda r: r[0])]


def _statute(a: argparse.Namespace) -> bool:
    return bool((found := recognise(a.id)) and found.id.startswith("us/usc/"))


def cmd_search(a: argparse.Namespace) -> None:
    from fazan import usc

    acts = usc.find_acts(a.query)[: max(1, a.limit * 3 // 4)]  # the rest is for the regulations
    for r in acts:
        emit(r)
    rows = find_parts(a.query)
    if not rows and not acts:
        die(f"No act has {a.query!r} in its popular name, and no federal regulation has it. The words of the statutes themselves, and state law, are not searched", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit - len(acts)]:
        emit(r)


def cmd_text(a: argparse.Namespace) -> None:
    if _statute(a):
        from fazan import usc

        return usc.cmd_text(a)
    place, said = _named(a)
    dated = re.search(r"/on/(\d{4}-\d\d-\d\d)/", a.id)  # the date in an address counts
    today = _law._today8()
    day = _law._check_date8(a.as_of or (dated[1] if dated else None), "--as-of") or today
    if day > today:
        die(f"{_law._iso_date(day)} is still to come: eCFR shows past days only", EXIT_USAGE, tool=TOOL)
    covered = _covered(place.title)
    shown = min(day, covered)
    if said:
        place, versions = _provision(place, said)
    if day < FIRST:
        die(_before(place, day), EXIT_UPSTREAM, tool=TOOL)
    if said:
        found = [_on(place, versions, shown)]
        page = found[0].page
        address = f"{VERSIONS}full/{_law._iso_date(shown)}/title-{place.title}.xml?part={place.part}&{place.kind}={quote(place.name)}"
        title = f"{_part_title(place, shown)}, {_label(place.name, place.kind)}"
        above: list[str] = []
    else:
        page = _full(place.title, place.part, shown)
        if page is None:
            die(f"{place.title} CFR part {place.part} has no text on ecfr.gov for {_law._iso_date(shown)}: look at {place.cited}", EXIT_NOT_FOUND, tool=TOOL)
        held: dict[str, list[Version]] = {}
        for v in _versions(place.title, place.part):
            held.setdefault(v.name, []).append(v)
        found = [_read(page, n, held.get(n.get("N"), []), shown) for n in page.root.iter("DIV8", "DIV9")]
        if not found:
            die(f"{place.title} CFR part {place.part} is reserved: it has no sections on {_law._iso_date(shown)}", EXIT_NOT_FOUND, tool=TOOL)
        address, title = page.url, f"{place.title} CFR {_head(page.root)}"
        above = [NOTE + words for e in page.root.iterchildren("AUTH", "SOURCE") for words in _lines(e)]
    missing: list[str] = []
    unread: dict[str, bool] = {}
    linked = any(w.pending for w in found)
    if day > covered or linked:
        documents, unread = _documents(place, _years_before(shown, 3) if linked else covered)  # a change can be published long before it starts
        missing = list(dict.fromkeys([*_late(documents, covered, day), *(told for w in found for told in _linked(w, documents, day)[0])]))
    gaps = [f"the editors limit these words in time: {limit[:400]}" for w in found for limit in w.limits]
    state = found[0].state if said else "in_force" if any(w.state == "in_force" for w in found) else "not_in_force"
    for told in (*(f"NOT IN THIS TEXT: {m}" for m in missing), *unread, *gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()]), COURTS):
        info(f"WARNING: {place.act}: {told}", tool=TOOL)
    head = [
        f"# {title}", "", f"- **Act:** `{place.act}`", f"- **Citation URL:** {place.cited}", f"- **Text of:** {_law._iso_date(day)}" + (f" (eCFR has worked in the changes up to {_law._iso_date(covered)})" if day > covered else ""),
        f"- **Source:** {_law.CREDITS['us']}", f"- **WARNING:** {COURTS}", *(f"- **WARNING, not in this text:** {m}" for m in missing), *(f"- **WARNING:** {g}" for g in [*unread, *gaps]),
    ]
    write_artifact(
        a.out,
        safe_filename(f"{place.act}{f'_{_block(place.name, place.kind)}' if place.name else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", *above, *([""] if above else []), "\n\n".join(w.printed for w in found)]) + "\n",
        kind="law",
        source_url=address,
        retrieved_at=page.retrieved if page else now_iso(),
        source_bytes=page.body if page else None,
        citation_url=place.cited,
        version_or_as_of=day,
        extra={"id": place.act, "jurisdiction": "us", "official": True, "article": _label(place.name, place.kind) if place.name else None, "act_status": state, "gaps": [COURTS, *gaps], "unmerged_changes": None if unread else missing},
    )


def _changes(versions: list[Version], first: str, last: str) -> list[str]:
    """The days on which a wording started that a case can depend on: between its dates, or shortly before the first."""
    recent = max(FIRST, _years_before(first, 3))
    return sorted({v.day for v in versions if v.substantive and recent < v.day <= last})


def _tied(documents: list[Document], cites: frozenset[tuple[int, int]], changes: list[str]) -> tuple[list[tuple[Document, bool]], list[str]]:
    """([(document, whether the history of the provision names it)], days of a new wording to which no document fits)."""
    named = [d for d in documents if d.holds(cites) and (not changes or d.effective >= changes[0] or d.published >= changes[0] or not d.effective)]
    if not changes:
        return [], []
    out = [(d, True) for d in named]
    for day in changes:
        if any(day in (d.effective, d.published) for d in named):
            continue
        guessed = [d for d in documents if day in (d.effective, d.published)]
        out += [(d, False) for d in guessed[:MAX_GUESSED] if (d, False) not in out]
    days = {x for d, _ in out for x in (d.effective, d.published)}
    return sorted(out, key=lambda o: (o[0].published, o[0].number)), [day for day in changes if day not in days]


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    if _statute(a):
        from fazan import usc

        return usc.comparison(a, days)
    place, said = _named(a)
    if not said:
        die(f"which section? For example `fazan compare {place.act} {place.part}.1` or `fazan compare {place.act} \"appendix A\"`", EXIT_USAGE, tool=TOOL)
    covered, today = _covered(place.title), days["today"]
    place, versions = _provision(place, said)
    gaps: dict[str, bool] = {COURTS: False}
    names = {day: [n for n, d in days.items() if d == day] for day in sorted(set(days.values()))}
    found: dict[str, Wording] = {}
    read: dict[Version | None, Wording] = {}
    for day in names:
        if day < FIRST:
            found[day] = _without_words(place.name, place.kind, "unknown", f"CHECK: eCFR has nothing from before {FIRST}")
            gaps[_before(place, day)] = True
            continue
        if day > today:
            gaps[f"{_law._iso_date(day)} is still to come: the words shown for it are those of today"] = True
        now = next((v for v in reversed(versions) if v.day <= min(day, covered)), None)
        if now not in read:
            read[now] = _on(place, versions, min(day, covered))
        found[day] = read[now]
    body: list[str] = []
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", words, ""]
    first, last = min(days.values()), max(days.values())
    for limit in dict.fromkeys(limit for w in found.values() for limit in w.limits):
        when = ", ".join(_law._iso_date(day) for day, w in found.items() if limit in w.limits)
        gaps[f"a note of the editors limits the words of {when} in time: {limit[:400]} Say what that means for your case"] = False

    # What the Federal Register says of the changes, and of the days that eCFR has not reached.
    changes = _changes(versions, max(first, FIRST), last)
    documents, unread = _documents(place, _years_before(min([covered, *changes]), 2))  # a rule can be published long before it starts
    gaps |= unread
    cites = frozenset(c for w in found.values() for c in w.cites)
    tied, untied = _tied(documents, cites, changes)
    if untied and not unread:
        gaps[f"eCFR has a new wording from {', '.join(map(_law._iso_date, untied))}, and no rule in the Federal Register could be tied to it, so nothing says which cases it covers. Look at the history on {place.cited}"] = False
    late = _late(documents, covered, last)
    # Words that lack a change in force are not the law of the day, however equal they are: True, which makes the comparison incomplete.
    gaps |= {f"not in the text yet: {told}. Read whether it changes {_label(place.name, place.kind)}": True for told in late}
    apart: dict[str, list[str]] = {}  # changes in force that the words of some days leave out
    unknown: set[str] = set()  # those of them whose rule was not found
    coming: list[str] = []
    for day, w in found.items():
        missing, later_ones = _linked(w, documents, day)
        coming += later_ones if day == last else []
        for told, d in missing.items():
            apart.setdefault(told, []).append(day)
            unknown |= set() if d else {told}
            if d and all(d != x for x, _ in tied):
                tied.append((d, True))
    gaps |= {f"NOT IN THE TEXT of {', '.join(map(_law._iso_date, when))}: {told}": told in unknown for told, when in apart.items()}
    rules: list[str] = []
    for d, sure in tied:
        if _COURT.search(f"{d.title} {d.action} {d.dates} {d.abstract}"):
            gaps[f"{d.told} speaks of a court. The words printed before {_law._iso_date(d.effective or d.published)} may have been struck down or suspended while eCFR still printed them. Read it: {d.url}"] = False
        if not d.dates:
            gaps[f"{d.told} gives no dates of its start: read {d.url}"] = False
            continue
        why = f"named in the history or the links of {_label(place.name, place.kind)}" if sure else f"tied to the new wording by its day alone: it changed part {place.part}, and whether it changed {_label(place.name, place.kind)} is not told"
        rules += [f"## {d.number}: {d.title}", "", heading(f"dates-{d.number} — {d.cite}, {d.action.rstrip('.') or 'Rule'}, dates", []), d.dates, f"{REGISTER_NOTE}{why}; {d.url}", *([f"{REGISTER_NOTE}summary: {d.abstract}"] if d.abstract else []), ""]
    later = any(day > first for d, _ in tied for day in us_dates(d.dates))
    notes = [f"eCFR has worked in the changes up to {_law._iso_date(covered)}" + ("" if late or unread else f", and no rule on part {place.part} started after that")] if last > covered else []
    notes += coming
    ruled = [d for d, _ in tied]
    return applicable.Comparison(
        act=place.act,
        article=_label(place.name, place.kind),
        title=f"{_part_title(place, covered)}, {_label(place.name, place.kind)}",
        body=[*body, RULES, "", *rules],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({(w.state, w.plain) for w in found.values()}) > 1 or later or bool(apart),
        changing_acts=[{"id": d.number, "rules": int(bool(d.dates))} for d in ruled],
        gaps=gaps,
        source_url=next((w.page.url for w in reversed(found.values()) if w.page), place.cited),
        citation_url=place.cited,
        notes=notes,
        recent=[d.number for d in ruled],
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("us", help="US federal statutes (United States Code) and regulations (Code of Federal Regulations, day by day since January 2017). No state law, no court rulings").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find an act by its popular name, and a part of the regulations by the words of its title or sections")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A section of the statutes, or a section, an appendix or a whole part of the regulations, as it stood on a day")
    p.add_argument("id", help='statutes: us/usc/29/207 or "29 U.S.C. 207"; regulations, by title and part: us/29/541 or "29 CFR 541.600"; or an official address')
    p.add_argument("--article", help='207 after us/usc/29; 541.600, 600 or "appendix A" after us/29/541')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the dates of the rules that changed it", comparison)
    p.add_argument("id")
    p.add_argument("--article")
