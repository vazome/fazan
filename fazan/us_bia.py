"""Precedent decisions of the US Board of Immigration Appeals and the Attorney General: `fazan law courts search|text us-bia ...`.

The Justice Department lists them by volume. The list also tells which later decision overruled or changed one, and that is told with it.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
import re
from urllib.parse import urljoin

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info
from fazan.const_courts import SEPARATE, TOOL, Court, Decision, Found, Page, Query, _absent, _parts, _unread, _us_days
from fazan.passages import note
from fazan.pdfium import Cuts

BIA = "https://www.justice.gov"
BIA_COURT = "US Board of Immigration Appeals"
BIA_NUMBER = r"\d{1,2} ?I\.? ?(?:&|AND) ?N\.?,? ?DEC\.? ?\d{1,4}"
BIA_NOTE = note("Justice Department list")
BIA_LATER = "a later decision, a court of appeals or a change of the law can have overruled this one, for the whole country or for one circuit: look for that before you rely on it"
_BIA_CITE = re.compile(r"\b(\d{1,2}) I ?&? ?N (?:Dec\.? ?)?(\d{1,4})\b")
_BIA_BY = {"BIA": "Board of Immigration Appeals", "A.G.": "Attorney General", "AAO": "Administrative Appeals Office", "DIR": "Director of the Executive Office for Immigration Review"}
_BIA_TREATED = re.compile(r"\b(?:overrul|supersed|vacat|modif|withdr[ae]w|revers|abrogat|disapprov|stayed|no longer|clarif|limited)\w*", re.I)
_BIA_SEPARATE = re.compile(r"(?:(?:PARTIALLY |PARTLY )?(?:CONCURRING|DISSENTING)\b.{0,40}\bOPINION\b|(?-i:[A-Z][A-Z' -]{2,40}), (?:[\w ]{0,60}), (?:concurring|dissenting)\b).{0,120}$", re.I)
_BIA_FIRST, _BIA_FEW = 10, 8  # the site lists no volume before 10 by its number; and how many of the newest volumes are read in one run


@dataclass(frozen=True)
class _Entry:
    """A decision in the list of a volume."""

    volume: int
    page: int
    name: str
    by: str  # "BIA", "A.G." ...
    year: str
    told: str  # what the list adds in brackets, such as "overruled in part by ..."
    serial: str  # the number of the interim decision
    file: str
    summary: str

    @property
    def id(self) -> str:
        return f"{self.volume} I&N Dec. {self.page}"


def _bia_parse(asked: str) -> tuple[int, int] | None:
    m = re.fullmatch(rf"(?:(?:in re|matter of)?\b.{{0,120}}?,? )?({BIA_NUMBER})(?:, \d{{1,4}}(?:[-–]\d{{1,4}})?)?(?: \([^()]{{2,30}}\))?", asked, re.I)
    found = re.findall(r"\d+", m[1]) if m else []
    return (int(found[0]), int(found[1])) if found else None


def _bia_volume(volume: int) -> tuple[list[_Entry], str]:
    """(the decisions of a volume, the address of its list). No decisions: the volume has none yet, or no list."""
    url = f"{BIA}/eoir/{'' if volume > 26 else 'precedent-decisions-'}volume-{volume}"
    status, body, headers, _ = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL)
    doc = _law._html_doc(body, headers) if status in (200, 404) and body.strip() else None
    title = " ".join("".join(doc.xpath("//head/title/text()")).split()) if doc is not None else ""
    if "Page not found" in title:
        return [], url
    if status != 200 or not title.endswith(f"Volume {volume}"):
        die(f"the site of the US Justice Department answered HTTP {status} without the list of volume {volume}, which says nothing about its decisions: {url}", EXIT_UPSTREAM, tool=TOOL)
    out: list[_Entry] = []
    for part in doc.xpath('//*[contains(@class, "field_body")]//*[self::tr or self::p or self::li][not(ancestor::tr)]'):  # type: ignore[union-attr]
        text = " ".join(part.text_content().split())
        links = [a for a in part.xpath(".//a[@href]") if re.search(r"\.pdf\b|/(?:dl|download)\b", a.get("href"))]
        m = re.match(r"(.*?),? ?(\d{1,2}) I ?&? ?N ?(?:Dec\.? ?)?(\d{1,4}) ?\(([^()]*?) ?(\d{4})\) ?(.*?) ?(?:ID ?)?(\d{3,4}) ?\(?I?P[DF]", text) if part.tag == "tr" and links else None
        if m and int(m[2]) == volume:
            told = re.sub(r"^\(([^()]*(?:\([^()]*\)[^()]*)*)\)$", r"\1", m[6].strip(" ,"))
            by = next((b for b in _BIA_BY if m[4].startswith(b.rstrip("."))), m[4])
            # A row can also link the decision that vacated this one, so the link with the number of the decision counts.
            file = next((a for a in links if m[7] in a.text_content()), links[-1]).get("href")
            out.append(_Entry(volume, int(m[3]), m[1].strip(" ,"), by, m[5], told, m[7], file, ""))
        elif out and text and part.tag != "tr":
            out[-1] = replace(out[-1], summary=f"{out[-1].summary} {text}".strip())
    if not out and doc.xpath('//*[contains(@class, "field_body")]//a[contains(@href, ".pdf") or contains(@href, "/dl")]'):  # type: ignore[union-attr]
        _unread(BIA_COURT, url, "no row with a citation")
    return out, url


def _bia_newest() -> list[tuple[list[_Entry], str]]:
    """The newest volumes, the last one first."""
    out = []
    for volume in range(29, 60):
        rows, url = _bia_volume(volume)
        if not rows:
            break
        out.append((rows, url))
    if not out:
        _unread(BIA_COURT, f"{BIA}/eoir/volume-29", "the list of volume 29 is empty")
    last = out[-1][0][0].volume
    out += [_bia_volume(v) for v in range(28, last - _BIA_FEW, -1)]
    return sorted(out, key=lambda v: -v[0][0].volume if v[0] else 0)


def _bia_said(entry: _Entry, volumes: Iterable[list[_Entry]]) -> list[str]:
    """What the lists say about a decision in the entries of others, where a word such as "overruled" stands near its citation."""
    out = []
    for other in (e for rows in volumes for e in rows if e.id != entry.id):
        for m in _BIA_CITE.finditer(other.summary):
            near = other.summary[max(0, m.start() - 250) : m.end() + 250]
            if (int(m[1]), int(m[2])) == (entry.volume, entry.page) and _BIA_TREATED.search(near):
                out.append(f"{other.name}, {other.id} ({other.by} {other.year}): ... {near.strip()} ...")
                break
    return out


def _bia_lines(text: str, entry: _Entry) -> tuple[list[str], str]:
    """(the lines of a decision, its headnotes). The line on top of each page and the page numbers are left out, so that a sentence can go over a page."""
    lines = [x for line in text.replace("\f", "\n").splitlines() if (x := " ".join(line.split()))]
    running = re.compile(rf"(?:Cite as {entry.volume} I&N Dec\.? {entry.page} .{{0,40}}?)?(?:Interim Decision ?\W? ?{entry.serial})?")
    out: list[str] = []
    page = entry.page
    for n, line in enumerate(lines):
        if line == str(page):  # the pages are counted, so that no other number is taken for one
            page += 1
        elif not (n > 8 and running.fullmatch(line) or line == "Page" and lines[n + 1 : n + 2] == [str(page)]):
            out.append(line)
    counsel = next((n for n, line in enumerate(out[:120]) if re.match(r"(?:ON BEHALF OF|FOR (?:THE )?(?:RESPONDENT|APPLICANT|PETITIONER|APPELLANT|DEPARTMENT|SERVICE)|BEFORE:|BEFORE THE ATTORNEY GENERAL)", line, re.I)), 0)
    office = next((n for n, line in enumerate(out[:counsel]) if re.fullmatch(r"(?:Board of Immigration Appeals|Office of the Attorney General)", line)), None)
    if office is None or office + 1 >= counsel:
        return out, ""
    return out[: office + 1] + out[counsel:], " ".join(out[office + 1 : counsel])


def _bia_read(ref: tuple[int, int]) -> Decision:
    volume, number = ref
    asked = f"{volume} I&N Dec. {number}"
    if volume < _BIA_FIRST:
        die(f"the Justice Department has no list of volume {volume} by its number: ask the user to open {BIA}/eoir/ag-bia-decisions or a law library for {asked}", EXIT_NOT_FOUND, tool=TOOL)
    newest = _bia_newest()
    rows, url = next(((r, u) for r, u in newest if r and r[0].volume == volume), None) or _bia_volume(volume)
    entry = next((e for e in rows if e.page == number), None)
    if entry is None:
        inside = max((e for e in rows if e.page < number), key=lambda e: e.page, default=None)
        hint = f" A decision is asked for by its first page; before this page begins {inside.id}, {inside.name}" if inside else ""
        die(f"the list of volume {volume} has no decision that begins on page {number}: {url}.{hint}", EXIT_NOT_FOUND, tool=TOOL)
    file = urljoin(BIA, entry.file)  # type: ignore[union-attr]
    status, body, headers, final = cached_get(file, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL)
    if status != 200 or not body.startswith(b"%PDF"):
        die(f"the site of the US Justice Department answered HTTP {status} without the PDF of {asked}: {file}", EXIT_UPSTREAM, tool=TOOL)
    lines, headnotes = _bia_lines((cuts := Cuts()).plain(_law.pdf_text(body)), entry)  # type: ignore[arg-type]
    head = " ".join(lines[:40])
    named = (volume, number) in {(int(a), int(b)) for a, b in _BIA_CITE.findall(head)} or bool(re.search(rf"Interim Decision ?#? ?{entry.serial}\b", " ".join(lines), re.I))  # type: ignore[union-attr]
    # "Decided May 2, 2007, as amended June 1, 2007": the later day is that of the text.
    days = [d for line in lines[:60] if re.search(r"\b(?:Decided|Dated|Amended)\b", line, re.I) for d in _us_days(line)]
    day = next((d for d in reversed(days) if d[:4] == entry.year), "")  # type: ignore[union-attr]
    if not lines or not day:
        why = f"no day of {entry.year}, the year in the list, can be read in it" if lines else "it has no text"  # type: ignore[union-attr]
        _absent(BIA_COURT, asked, file, f"{why}. Old volumes are scans with wrong letters: a person can read the PDF, and save it with `fazan sources add`")
    if not named:
        info(f"WARNING: the text does not name {asked}: the citation stands only in the list of the Justice Department. Compare name and day: {entry.name}, {day}", tool=TOOL)  # type: ignore[union-attr]
    if volume < 21:
        info("WARNING: this is a scan, and its letters were read by a machine: compare each quotation with the PDF", tool=TOOL)
    out: list[str] = []
    for n, line in enumerate(lines):
        if n > 12 and _BIA_SEPARATE.match(line):
            out.append(SEPARATE)
        out.append(line)
    if out.count(SEPARATE) < len(re.findall(r"\b(?:Concurring|Dissenting)\b.{0,40}?Opinion:", " ".join(lines[:80]), re.I)) or SEPARATE not in out and re.search(r"\b(?:Concurring|Dissenting)\b.{0,40}Opinion\b", " ".join(lines[:80]), re.I):
        info("WARNING: single members wrote opinions of their own, and the place where they begin was not found: see whose words you quote", tool=TOOL)
    read = [r for r, _ in newest if r and r[0].volume >= volume]
    said = list(dict.fromkeys(_bia_said(entry, [rows, *read])))  # type: ignore[arg-type]
    notes = [f"{BIA_NOTE}{t}" for t in (*([f"The entry of this decision adds: {entry.told}"] if entry.told else []), *(f"Another entry names this decision: {s}" for s in said))]  # type: ignore[union-attr]
    notes += [f"{note('Headnotes')}{headnotes}"] if headnotes else []
    lists = f"the lists of volume {volume}" + (f" and of volumes {max(volume + 1, read[-1][0].volume)} to {read[0][0].volume}" if read and read[0][0].volume != volume else "")
    if entry.told or said:  # type: ignore[union-attr]
        info(f"WARNING: {lists} say more about this decision; read it before you rely on it: " + " | ".join(filter(None, (entry.told, *said))), tool=TOOL)  # type: ignore[union-attr]
    else:
        info(f"{lists} do not say that {asked} was overruled or changed. They name only what the Board or the Attorney General did", tool=TOOL)
    info(f"WARNING: {BIA_LATER}", tool=TOOL)
    by = _BIA_BY.get(entry.by, entry.by)  # type: ignore[union-attr]
    return Decision(
        asked, day, "precedent decision", [f"## {by}, Matter of {entry.name}, {asked} ({entry.by} {entry.year})", *map(cuts.shown, out), *notes], Page(body, headers[RETRIEVED_AT], final), file, ".pdf",  # type: ignore[union-attr]
        {
            "court": by, "parties": f"Matter of {entry.name}", "identity": "confirmed" if named else "unconfirmed", "interim_decision": entry.serial, "separate_opinions": out.count(SEPARATE),  # type: ignore[union-attr]
            "gaps": [f"{asked}: {BIA_LATER}"], "told_later": list(filter(None, (entry.told, *said))),  # type: ignore[union-attr]
        },
    )


def _bia_search(q: Query) -> Found:
    if "*" in q.words:
        die("this search takes no *: write the beginning of the word, which is enough", EXIT_USAGE, tool=TOOL)
    words = [re.compile(rf"(?<!\w){re.escape(p.strip(chr(34)))}", re.I) for p in _parts(q.words)]
    volumes = [rows for rows, _ in _bia_newest() if rows]
    found = [e for rows in volumes for e in rows if all(w.search(f"{e.name} {e.id} {e.summary}") for w in words)]
    return Found(
        [{"id": e.id, "year": e.year, "title": f"Matter of {e.name} ({e.by} {e.year})", "summary": e.summary[:300], **({"list_says": e.told} if e.told else {}), "citation_url": urljoin(BIA, e.file), "ask": e.id} for e in found[: q.limit]],
        len(found), "the newest first", f"only volumes {volumes[-1][0].volume} to {volumes[0][0].volume} were searched, {volumes[-1][0].year} to today; the summary is not the decision",
    )


COURTS = {
    "us-bia": Court(
        "Board of Immigration Appeals and Attorney General (United States)", "English", "not said: published by the US Justice Department",
        "US Department of Justice, Executive Office for Immigration Review (https://www.justice.gov/eoir)", "A work of the US government: free to use", "24 I&N Dec. 824", _bia_parse, _bia_read, _bia_search,
        "the words are in the name or in the summary that the list of the Justice Department gives, not in the decision itself",
        undated="the lists of the Justice Department give only the year of a decision: leave out --from and --to",
    ),
}
