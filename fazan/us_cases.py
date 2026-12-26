"""Older US cases, federal and state, by reporter citation, from the Caselaw Access Project of the Harvard Law School Library
(static.case.law): `fazan law us-cases text CITATION`.

A library scanned the printed reports and a program read the scans. This is no official source, and the reading has mistakes, so every
file is saved with official=False and `check` does not accept it for a judgment. The archive has plain files and no search: a citation
is looked up in its list of reporters, then in the list of cases of one volume. A whole volume is never fetched. The words come from the
HTML page of the case, which tells footnotes, page numbers and headnotes apart; the data come from its JSON file.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import re
from typing import Any

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, parse_json, safe_filename
from fazan.passages import note

TOOL = "law"
SITE = "https://static.case.law"
CREDIT = "Caselaw Access Project, Harvard Law School Library (https://case.law), CC0 1.0"
NOTE = note("Caselaw Access Project")
LISTS_S = 7 * 86400  # the archive is finished: its lists hardly change
MAX_NAMED = 10  # cases of one page that are looked up for their names
ADDRESS = r"static\.case\.law/([a-z0-9-]+/\w+/(?:cases|html)/\d{4,}-\d+)"
OPEN = (
    "this text is a library's scan of the printed reports, read by a program, and no official source: compare every word you use with the official reporter, "
    "at the page given, before you rely on it"
)
LATER = (
    "it is not known whether this case was later overruled, reversed or vacated: the archive lists the cases that this one cites, never those that came after it. "
    "Check it with a citator or in a law library"
)
NOT_ALL = "The archive ends between about 2011 and 2020, for many reporters much earlier, and has gaps, so this does not show that there is no such case"
REGIONAL = "A case can be there only under the reports of its own state and not under a regional reporter (P.2d, N.E.2d, So. 2d and the like): try its other citations"
NO_WORDS = (
    "The archive has no search by words, names or docket numbers. A person can search at https://www.courtlistener.com/ or https://scholar.google.com/ (Case law), "
    'and then ask here with the citation: fazan law us-cases text "69 Cal. 2d 108"'
)
_CITATION = re.compile(r"(?:^|\s)(\d{1,4})\s+([A-Za-z][^\d]*(?:\d(?:d|nd|rd|th)\b[^\d]*)?)\s+(\d{1,5})(?:\s*\([^)]*\))?\s*$", re.I)
_PLACE = re.compile(r"(?:(?:https?://)?static\.case\.law)?/?([a-z0-9-]+)/(\w+)/(?:(?:cases|html)/)?(\d{4,}-\d+)(?:\.json|\.html)?(?:#\S*)?")
_ALIASES = {"fed": "f", "fed2d": "f2d", "fed3d": "f3d", "fedsupp": "fsupp", "fedsupp2d": "fsupp2d", "fedsupp3d": "fsupp3d", "fedappx": "fappx"}
_MONTHS = "January February March April May June July August September October November December".split()


@dataclass(frozen=True)
class Citation:
    volume: str
    reporter: str  # as it was written
    page: int

    def __str__(self) -> str:
        return f"{self.volume} {self.reporter} {self.page}"

    @property
    def key(self) -> tuple[str, str, int]:
        return self.volume, _plain(self.reporter), self.page


@dataclass(frozen=True)
class Place:
    """One case file of the archive."""

    slug: str
    volume: str
    name: str  # "0108-01": first page, number on that page

    @property
    def first(self) -> int:
        return int(self.name.partition("-")[0])

    @property
    def data(self) -> str:
        return f"{SITE}/{self.slug}/{self.volume}/cases/{self.name}.json"

    @property
    def page(self) -> str:
        return f"{SITE}/{self.slug}/{self.volume}/html/{self.name}.html"

    def __str__(self) -> str:
        return f"{self.slug}/{self.volume}/{self.name}"


def _plain(reporter: str) -> str:
    """"Cal.2d", "Cal. 2d" and "CAL 2d" are one abbreviation."""
    short = re.sub(r"[^a-z0-9]", "", reporter.lower())
    short = re.sub(r"(\d)(?:nd|rd)", r"\1d", short)
    return _ALIASES.get(short, short)


def citations(text: str) -> list[Citation]:
    """The reporter citations in what somebody wrote: "Kite v. Wind, 69 Cal. 2d 108, 113, 443 P.2d 561 (1968)"."""
    found = [Citation(str(int(m[1])), " ".join(m[2].split()), int(m[3])) for part in re.split(r"[,;]", text) if (m := _CITATION.search(part))]
    return list({c.key: c for c in found}.values())


# ---------------- the lists of the archive ----------------


def _get(url: str, *, ttl_s: int = _law.FRESH_S) -> tuple[bytes, dict[str, str]]:
    """A file that the archive itself names, so its absence is a fault of the archive and never "not found"."""
    status, body, headers, _ = cached_get(url, timeout=90.0, ttl_s=ttl_s, min_interval_s=1.0, tool=TOOL)
    if status != 200:
        die(f"the Caselaw Access Project answered HTTP {status}, which says nothing about the case: {url}", EXIT_UPSTREAM, tool=TOOL)
    return body, headers


def _strange(url: str) -> None:
    die(f"the Caselaw Access Project answered in a form this command does not know, which says nothing about the case: {url}", EXIT_UPSTREAM, tool=TOOL)


def _reporters() -> dict[str, str]:
    """slug -> abbreviation, from the archive's own list. Two reporters can share one abbreviation."""
    url = f"{SITE}/ReportersMetadata.json"
    rows = parse_json(_get(url, ttl_s=LISTS_S)[0], "the Caselaw Access Project", tool=TOOL)
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) and r.get("slug") and r.get("short_name") for r in rows):
        _strange(url)
    return {r["slug"]: r["short_name"] for r in rows}


def _volumes(slug: str) -> list[str]:
    url = f"{SITE}/{slug}/"
    found = re.findall(rf"/{re.escape(slug)}/([\w-]+)/['\"]", _get(url, ttl_s=LISTS_S)[0].decode("utf-8", "replace"))
    if not found:
        _strange(url)
    return list(dict.fromkeys(found))


def _cases(slug: str, volume: str) -> list[Place]:
    url = f"{SITE}/{slug}/{volume}/cases/"
    found = re.findall(r"/cases/(\d{4,}-\d+)\.json['\"]", _get(url, ttl_s=LISTS_S)[0].decode("utf-8", "replace"))
    if not found:
        _strange(url)
    return [Place(slug, volume, name) for name in dict.fromkeys(found)]


# ---------------- one case ----------------


def _facts(place: Place) -> dict[str, Any]:
    """The data of a case, when they are those of the case asked for."""
    case = parse_json(_get(place.data)[0], "the Caselaw Access Project", tool=TOOL)
    good = isinstance(case, dict) and all(isinstance(case.get(k), t) for k, t in (("name_abbreviation", str), ("citations", list), ("court", dict), ("casebody", dict)))
    if not good or case.get("file_name", place.name) != place.name or str(case.get("first_page")) != str(place.first) or not str(case.get("last_page")).isdigit():
        _strange(place.data)
    return case


def _printed(case: dict[str, Any]) -> list[str]:
    """The citations that the archive gives for a case. One entry can hold two: "69 Cal.Rptr. 579; 442 P.2d 659"."""
    return [" ".join(c.split()) for row in case["citations"] if row.get("type") != "vendor" for c in str(row.get("cite") or "").split(";") if c.strip()]


def _show(place: Place, case: dict[str, Any] | None) -> None:
    told = {} if case is None else {
        "title": case["name_abbreviation"], "court": case["court"].get("name"), "decision_date": case.get("decision_date"), "docket_number": case.get("docket_number"),
        "pages": f"{case['first_page']}-{case['last_page']}", "citations": _printed(case),
    }
    emit({"id": str(place), **told, "citation_url": place.page, "fetch": f"fazan law us-cases text {place}"})


def _places(asked: Citation, reporters: dict[str, str]) -> tuple[list[Place], str]:
    """(the cases that begin on this page, or else the ones around it when their data prove it; why there is none)."""
    slugs = [slug for slug, short in reporters.items() if asked.key[1] in (_plain(short), _plain(slug))]
    if not slugs:
        return [], f"the archive has no reporter with the abbreviation {asked.reporter!r}. Its own list: {SITE}/"
    why, found = [], []
    for slug in slugs:
        name, volumes = reporters[slug], _volumes(slug)
        if asked.volume not in volumes:
            numbers = sorted(int(v) for v in volumes if v.isdigit())
            why.append(f"the archive has no volume {asked.volume} of {name}" + (f" ({len(volumes)} volumes, from {numbers[0]} to {numbers[-1]})" if numbers else ""))
            continue
        cases = _cases(slug, asked.volume)
        if begins := [p for p in cases if p.first == asked.page]:
            found += begins
            continue
        before = max((p.first for p in cases if p.first < asked.page), default=None)
        around = [p for p in cases if p.first == before][:MAX_NAMED]
        held = [p for p in around if int(_facts(p)["last_page"]) >= asked.page]
        if held:
            info(f"no case begins on page {asked.page} of volume {asked.volume} ({name}). The page lies inside the case that begins on page {before}, as its data say", tool=TOOL)
            found += held
        else:
            why.append(f"the archive has volume {asked.volume} of {name}, but no case that begins on page {asked.page} or goes over it")
    return found, "; ".join(why)


def _resolve(text: str) -> tuple[Place, list[Citation]]:
    """The one case meant, and the citations it was asked by. Ends the run when there is none, or more than one."""
    asked = citations(text)
    address = _PLACE.fullmatch(text)
    if not address and not asked:
        die(f"{text!r} is no reporter citation: write volume, reporter and first page, such as \"69 Cal. 2d 108\" or \"248 N.Y. 339\". {NO_WORDS}", EXIT_USAGE, tool=TOOL)
    if address and address[1] == "us" or any(c.key[1] == "us" for c in asked):
        die(
            "the decisions of the Supreme Court in the United States Reports have an official source, so they are not read from this scan: use `fazan law us-courts text \"<volume> U.S. <page>\"`, "
            "or the volume at https://www.govinfo.gov/app/collection/usreports", EXIT_USAGE, tool=TOOL,
        )
    if address:
        place = Place(address[1], address[2], address[3])
        if place.slug not in _reporters() or place.volume not in _volumes(place.slug) or place not in _cases(place.slug, place.volume):
            die(f"the archive has no case {place}. {NOT_ALL}", EXIT_NOT_FOUND, tool=TOOL)
        return place, []
    reporters = _reporters()
    found: dict[Place, None] = {}
    missing = []
    for c in asked:
        places, why = _places(c, reporters)
        found |= dict.fromkeys(places)
        if not places:
            missing.append(f"{c}: {why}")
    if not found:
        die(f"{'. '.join(missing)}. {NOT_ALL}. {REGIONAL}", EXIT_NOT_FOUND, tool=TOOL)
    for told in missing:
        info(f"{told}. The case was read by its other citation", tool=TOOL)
    if len(found) > 1:
        for n, place in enumerate(found):
            _show(place, _facts(place) if n < MAX_NAMED else None)
        die(f"{len(found)} cases fit {'; '.join(map(str, asked))}: choose one of those listed, and ask with its id", EXIT_USAGE, tool=TOOL)
    return next(iter(found)), asked


# ---------------- the words ----------------

_INLINE = {"a", "abbr", "b", "br", "cite", "em", "i", "img", "q", "s", "small", "span", "strong", "sub", "sup", "u"}
# What the reporter or counsel wrote. Everything in the head of a case is theirs.
_NOT_THE_COURT = {"headnotes", "headnote", "syllabus", "summary", "attorneys", "history", "disposition"}
_PIN = "\ue000"  # where a new page of the book begins, while a line is read
IMAGE = "[IMAGE: see the page]"

COURT, PLURALITY, CONCURRENCE, DISSENT, BOTH = "Opinion of the court", "Plurality opinion", "Concurrence", "Dissent", "Concurrence in part and dissent in part"
_TITLE = r"(?:(?:Chief|Presiding|Vice|Associate|Senior|Circuit|District|Acting) )*(?:Justice|Judge|Chancellor)"
_JUDGE = rf"(?:(?:Mr\.?|Mrs\.?|Madam) )?(?:{_TITLE} )?[A-Z][\w.'’-]*(?: [A-Z][\w.'’-]*){{0,3}}(?:, (?:(?:[A-Z][a-z]?\. ?){{0,3}}JJ?\.|{_TITLE}))?"
# "BURKE, J., dissenting." or "Mr. Justice Gray (concurring in part)." at the start of a paragraph: another judge takes the word.
_OPENS = re.compile(rf"(?P<who>{_JUDGE})(?:,? ?\(|, ?|(?<=J\.) )(?P<how>(?:(?:specially|partially|respectfully) )?(?:concurring|dissenting)\b[^.:)]{{0,80}})\)?[.:)]")
_FIRST_PERSON = re.compile(r"\W*(?P<how>(?:concurring|dissenting)\b[^.:)]{0,80}[.:)]|I (?:must |respectfully |therefore )*(?:dissent|concur)\b)")


def heading(part: str, who: str) -> str:
    """`doubts` reads from this line whose words stand below it."""
    return f"## {part}{f': {who}' if who else ''} [part marked by Caselaw Access Project]"


def _part(kind: str) -> str:
    """The name of a part, from the archive's word for it ("concurring-in-part-and-dissenting-in-part") or the judge's own ("dissenting")."""
    concurs, dissents = "concur" in kind.lower(), "dissent" in kind.lower()
    if concurs or dissents:
        return BOTH if concurs and dissents else DISSENT if dissents else CONCURRENCE
    return {"majority": COURT, "unanimous": COURT, "per-curiam": COURT, "plurality": PLURALITY}.get(kind, f"Other part ({kind or 'not named'})")


@dataclass
class _Page:
    """Reads the page of a case line by line. Nothing is left out: what is not the court's goes to the notes."""

    lines: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    pages: list[tuple[str, str]] = field(default_factory=list)  # (page of the book, the words it begins with)
    parts: list[tuple[str, str]] = field(default_factory=list)  # (part, judge)
    buffer: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)  # of the pins in the buffer
    waiting: list[str] = field(default_factory=list)  # pages that began at the end of a line

    def end(self) -> str:
        """The line read so far, without the page numbers printed into it."""
        text, self.buffer = " ".join("".join(self.buffer).split()), []
        labels, self.labels = [*self.waiting, *self.labels], []
        pieces = text.split(_PIN)
        starts = [" ".join("".join(pieces[n:]).split()[:8]) for n in range(len(pieces))]
        starts = [starts[0]] * len(self.waiting) + starts[1:]
        self.waiting = [label for label, words in zip(labels, starts) if not words]
        self.pages += [(label, words) for label, words in zip(labels, starts) if words]
        line = " ".join("".join(pieces).split())
        # A line of the source must not pass for a heading or a note of ours: both begin at the first character.
        return f" {line}" if line.startswith(("#", ">", "---", "[footnote")) else line

    def words(self, el: Any) -> None:
        self.buffer.append((el.text or "").replace(_PIN, ""))
        for child in el:
            kind = child.get("class") if isinstance(child.tag, str) else None
            if kind == "page-label":
                if child.get("data-citation-index", "1") == "1":  # others count the pages of a second reporter
                    self.buffer.append(_PIN)
                    self.labels.append(child.get("data-label") or "?")
            elif kind == "footnotemark" or not isinstance(child.tag, str):
                pass
            elif child.tag == "img":
                self.buffer.append(f" {IMAGE} ")
            elif child.tag == "br":
                self.buffer.append(" ")
            else:
                self.words(child)
                if child.tag not in _INLINE:
                    self.buffer.append(" ")
            self.buffer.append((child.tail or "").replace(_PIN, ""))

    def blocks(self, el: Any) -> list[tuple[str, str]]:
        """(class, line) of each paragraph below an element."""
        out: list[tuple[str, str]] = []

        def close(kind: str) -> None:
            if line := self.end():
                out.append((kind, line))

        if not any(isinstance(c.tag, str) and c.tag not in _INLINE for c in el):
            self.words(el)
            close(el.get("class") or "")
            return out
        self.buffer.append(el.text or "")
        for child in el:
            if isinstance(child.tag, str) and child.tag not in _INLINE:
                close(el.get("class") or "")
                if child.tag == "aside":
                    for mark in child.xpath("./a[starts-with(@href, '#ref_')]"):
                        mark.drop_tree()
                    found = [line.strip() for _, line in self.blocks(child)]
                    out += [("footnote", f"[footnote {child.get('data-label') or '?'}] {line}" if not n else line) for n, line in enumerate(found)]
                elif child.tag == "tr":
                    cells = [" ".join(line for _, line in self.blocks(cell)) for cell in child]
                    out.append(("", " | ".join(cells)))
                else:
                    out += self.blocks(child)
            else:
                holder = type(el)()
                tail, child.tail = child.tail, None
                holder.append(child)
                self.words(holder)
                self.buffer.append(tail or "")
                continue
            self.buffer.append(child.tail or "")
        close(el.get("class") or "")
        return out

    def begin(self, part: str, who: str) -> None:
        who = who.strip(" ,;:#[]")
        self.parts.append((part, who))
        self.lines.append(heading(part, who))

    def opinion(self, el: Any) -> None:
        blocks = self.blocks(el)
        who = " ".join(line for kind, line in blocks if kind == "author")
        part = _part(el.get("data-type") or "")
        body = [n for n, (kind, _) in enumerate(blocks) if kind not in _NOT_THE_COURT | {"author", "footnote"}]
        first = body[0] if body else None
        # The archive can call a part the court's although the judge says otherwise in its first words.
        said = _part(who) if re.search("concurring|dissenting", who) else _part(own["how"]) if first is not None and (own := _FIRST_PERSON.match(blocks[first][1])) else ""
        self.begin(said if part == COURT and said else part, who)
        for n, (kind, line) in enumerate(blocks):
            if kind in _NOT_THE_COURT:
                self.notes.append(line)
                continue
            if kind != "footnote" and self.parts[-1][0] == COURT and n != first:
                if opens := _OPENS.match(line):
                    self.begin(_part(opens["how"]), opens["who"])
                elif own := _FIRST_PERSON.match(line):
                    self.begin(_part(own["how"]), "")
            self.lines.append(line)


def _read(body: bytes, headers: dict[str, str], place: Place) -> _Page:
    doc = _law._html_doc(body, headers)
    found = doc.xpath("//section[@class='casebody']") if doc is not None else []
    if len(found) != 1 or found[0].get("data-firstpage") != str(place.first):
        _strange(place.page)
    page = _Page()
    for el in found[0]:
        if el.tag == "article":
            page.opinion(el)
        elif isinstance(el.tag, str):
            page.notes += [line for _, line in page.blocks(el)]
    return page


def _day_printed(day: str, text: str) -> bool:
    year, month, of_month = day.split("-")
    name = _MONTHS[int(month) - 1]
    return bool(re.search(rf"\b{name[:3]}(?:{name[3:]}|\w?\.)? {int(of_month)}(?:st|nd|rd|th)?,? {year}\b|\b{int(of_month)}(?:st|nd|rd|th)? (?:of |day of )?{name},? {year}\b", text, re.I))


def cmd_text(a: argparse.Namespace) -> None:
    place, asked = _resolve(" ".join(a.id.split()))
    case = _facts(place)
    body, headers = _get(place.page)
    page = _read(body, headers, place)
    printed = _printed(case)
    name, court, day = case["name_abbreviation"], str(case["court"].get("name") or ""), str(case.get("decision_date") or "")
    own = {c.key for text in printed for c in citations(text)}
    if not page.lines or not any(not line.startswith("## ") for line in page.lines):
        die(f"{place} is in the archive ({name}, {court}, {day}), but without the text of an opinion, so nothing was saved: {place.page}", EXIT_NOT_FOUND, tool=TOOL)

    # The scan does not print its own citation, so it is the list of citations of the case that has to carry the one asked for.
    begins = [c for c in asked if c.page == place.first]
    identity = "confirmed" if own and (not begins or any(c.key in own for c in begins)) else "unconfirmed"
    _law._warn_identity(identity, str(place))
    for c in asked:
        if c.key not in own and c not in begins and not place.first < c.page <= int(case["last_page"]):
            info(f"WARNING: the archive does not say that {c} is this case: it gives {', '.join(printed)}", tool=TOOL)

    info(f"WARNING: {OPEN}. The archive rates the reading of this case {(case.get('analysis') or {}).get('ocr_confidence', 'not at all')} (1 is the best), and texts rated 1 have wrong letters too", tool=TOOL)
    info(f"WARNING: {LATER}", tool=TOOL)
    certain = bool(re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])-\d\d", day)) and _day_printed(day, " ".join([*page.notes, *page.lines[:6], *page.lines[-6:]]))
    if not certain:
        info(f"WARNING: the archive dates this case {day or 'not at all'}, and that day was not found in the head or at the end of the text: read the date in the official reporter", tool=TOOL)
    kinds = [part for part, _ in page.parts]
    if kinds.count(COURT) > 1:
        info(f"WARNING: the archive marks {kinds.count(COURT)} parts as the opinion of the court. In old cases each judge spoke in turn: read which one, if any, speaks for all", tool=TOOL)
    if any(kind != COURT for kind in kinds):
        info(f"parts of this text: {'; '.join(f'{kind} ({who})' if who else kind for kind, who in page.parts)}. Name the judge when you use another part than the opinion of the court", tool=TOOL)
    if not {DISSENT, BOTH} & set(kinds) and any(re.search(r"\bdissent(?:s|ed|ing)?\b", line) for line in [*page.notes, *page.lines] if len(line) < 200):
        info("WARNING: the text speaks of a dissent, and no part is marked as one: it can be missing here, or stand under the opinion of the court without a mark", tool=TOOL)
    corrections = " ".join(str(case["casebody"].get("corrections") or "").split())
    if corrections:
        info("WARNING: the volume prints corrections to this case, which stand at the end of the file as a note", tool=TOOL)

    notes = [
        *(f"{NOTE}Printed around the decision by the reporter (names, headnotes, summary, counsel): {line.strip()}" for line in page.notes),
        *([f"{NOTE}Corrections printed in the volume: {corrections}"] if corrections else []),
        *(f"{NOTE}Page {label} of the book begins with: {words}" for label, words in page.pages),
    ]
    official_citation = next(iter(printed), str(place))
    _law.save_document(
        a.out,
        safe_filename(f"US_{str(place).replace('/', '_')}"),
        ".html",
        body,
        "\n\n".join([*page.lines, *notes]),
        kind="judgment",
        title=f"{name}, {official_citation} ({court}, {day})",
        fields={
            "id": official_citation, "jurisdiction": "us", "official": False, "gaps": [OPEN, LATER], "court": court, "state": (case.get("jurisdiction") or {}).get("name_long"), "title": " ".join(str(case.get("name") or name).split()),
            "identity": identity, "citations": printed, "docket_number": case.get("docket_number"), "pages": f"{case['first_page']}-{case['last_page']}",
            "version_or_as_of": day if certain else None, "decision_date": day if certain else None, "date_in_archive": day,
            "parts": [f"{kind}: {who}" if who else kind for kind, who in page.parts], "reading_measure": (case.get("analysis") or {}).get("ocr_confidence"), "archive_id": str(place), "data_url": place.data, "credit": CREDIT,
        },
        source_url=place.page,
        retrieved_at=headers[RETRIEVED_AT],
        citation_url=place.page,
        min_text=0,
    )


def cmd_search(a: argparse.Namespace) -> None:
    die(NO_WORDS, EXIT_USAGE, tool=TOOL)


def add_parser(top: Any) -> None:
    us = top.add_parser("us-cases", help="Older US cases, state and federal, by reporter citation, from Harvard's scan of the printed reports (not official); no search by words").add_subparsers(dest="cmd", required=True)
    p = us.add_parser("search", help="Not possible here: says where a person can search by words", description=NO_WORDS)
    p.add_argument("query", nargs="*")
    p.set_defaults(fn=cmd_search)
    p = us.add_parser("text", help="Read one case by its reporter citation", description=f"Reads one case. {NOT_ALL}. {REGIONAL}.")
    p.add_argument("id", help='"69 Cal. 2d 108", "248 N.Y. 339", several citations of one case with commas between them, or the id or address of a case in the archive')
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
