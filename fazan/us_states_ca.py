"""California: the codes as they stood in the archives of the Legislative Counsel, one for each two-year session since 2011.

An archive holds one text of each section, the day that text took effect, and the day on which the code was last worked in. The
text is proven between these two days. A text that began after one archive and was replaced before the next stands in neither, and
the later row does not say so: the days between are not proven. The archives are zip files of up to a gigabyte, so only the parts
needed are fetched: the list of sections, the directory up to the file of the section, and that file. The site for readers,
leginfo.legislature.ca.gov, asks for a human check: no program here opens it.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
import re
import struct
from typing import Any, Callable
import zlib

from lxml import etree

from fazan import _law
from fazan._http import EXIT_UPSTREAM, die, info, run_memo
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_table import State

HOST = "https://downloads.leginfo.legislature.ca.gov/"
SITE = "https://leginfo.legislature.ca.gov/faces/"
FIRST = 2011  # the first archive with the texts of the codes
DAY, LONG = 86400, 400 * 86400  # the newest archive is made anew each week; a closed one stays as it is
TAIL, HEAD, PIECE = 1 << 16, 1 << 14, 1 << 22  # bytes: the end of a zip, the tables at the head of its directory, a part of the rest
MAX_PACKED, MAX_FILE = 12 << 20, 90_000_000
LATE = 45  # days after which the newest archive is too old to say what the law is today
TABLE, HEADINGS = "LAW_SECTION_TBL.dat", "LAW_TOC_TBL.dat"
_ON = r"(?P<day>[A-Z][a-z]+ \d{1,2}, \d{4})"
_BEGINS = re.compile(rf"(?:Section )?(?:effective|operative)(?: on)? {_ON}(?!,? or sooner)", re.I)
_ENDS = re.compile(rf"(?:Section )?(?:repealed(?: as of| on)?|inoperative(?: on)?|superseded(?: on)?) {_ON}", re.I)
_TOLD = re.compile(r"\((?:AB|SB|ACA|SCA|ABX|SBX|Prop)\b|See |Note:|Approved |Applicable |Added |Amended |Enacted |Repealed (?:\(in |and )|Renumbered ")
_IF_BEGINS = re.compile(r"\b(?:effective|operative)\b", re.I)


class Stale(Exception):
    """The parts of an archive do not fit together: it was made anew between two requests."""


@dataclass(frozen=True)
class Row:
    """One text of a section, as the list of an archive has it."""

    version: str  # the same in every archive that holds this text
    begins: str  # "" when the list does not say it
    ends: str
    history: str
    file: str
    year: str  # of the act that last changed it
    chapter: str
    seen: str  # the day on which the code was last worked in
    unsure: str = ""  # a condition for its start
    ending: str = ""  # a condition for its end

    def holds(self, day: str) -> bool:
        return self._began(day) and not ("" < self.ends <= day) and not self.unsure

    def _began(self, day: str) -> bool:
        # Without a day of its own, a text began at the latest on the second 1 January after its act.
        return self.begins <= day if self.begins else bool(self.year) and f"{int(self.year) + 2}0101" <= day

    @property
    def mark(self) -> str:
        return f"in force since {self.begins}" if self.begins else f"text of the act since {int(self.year) + 2}0101"


def row_of(cells: list[str]) -> Row:
    """A line of the list. The history gives days in sentences parted by three spaces: "Effective January 1, 2024.   Operative ..."."""
    history = cells[13]
    begins, ends, unsure, ending = [], [], "", ""
    for said in (flat(p) for p in re.split(r"(?<=[.\])])\s{2,}", history)):
        if not said or _TOLD.match(said):
            continue
        if found := _BEGINS.match(said):
            begins += us_dates(found["day"])
        elif found := _ENDS.match(said):
            ends += us_dates(found["day"])
        elif _IF_BEGINS.search(said) and not re.search(r"\binoperative\b|\bsuperseded\b|\brepealed\b", said, re.I):
            unsure = unsure or said
        else:
            ending = ending or said
    if not begins and re.fullmatch(r"\d{4}-\d\d-\d\d .*", cells[6]):
        begins = [cells[6][:10].replace("-", "")]
    year = cells[3] or (last[-1] if (last := re.findall(r"(?:Stats\. |Enacted )(\d{4})", history)) else "")
    return Row(cells[7], max(begins, default=""), min(ends, default=""), flat(history), cells[14], year, cells[4], cells[17][:10].replace("-", ""), unsure, ending)


def _cells(line: str) -> list[str]:
    """The fields of a line: parted by tabs, text between backticks, NULL for nothing."""
    out = [(m[1].replace("``", "`") if m[1] is not None else m[2]) for m in re.finditer(r"(?:^|\t)(?:`((?:[^`]|``)*)`|([^\t]*))", line)]
    return ["" if c == "NULL" else c for c in out]


@dataclass(frozen=True)
class Entry:
    packed: int
    size: int
    crc: int
    at: int


class Archive:
    """pubinfo_2023.zip, read by parts."""

    def __init__(self, state: State, year: int, age: int, closed: bool) -> None:
        self.state, self.year, self.age, self.closed = state, year, age, closed
        self.url = f"{HOST}pubinfo_{year}.zip"
        self.made = ""

    def _part(self, first: int | None, last: int) -> Page:
        page = fetch(self.state, self.url, span=(first, last), ttl_s=LONG if self.closed else self.age, fixed=self.closed)
        if page.status == 416:
            raise Stale(self.url)
        if page.status != 206:
            die(f"{HOST} did not give a part of {self.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        made = f"{page.headers.get('content-range', '').rpartition('/')[2]} {page.headers.get('last-modified', '')}"
        if self.made and made != self.made:
            raise Stale(self.url)
        self.made = made
        return page

    @cached_property
    def _directory(self) -> tuple[int, int]:
        """(where the directory of the zip begins, where it ends). With more than 65,535 files its place stands in a second record."""
        tail = self._part(None, TAIL).body
        end = tail.rfind(b"PK\x05\x06")
        if end >= 0 and len(tail) >= end + 22:
            length, start = struct.unpack("<2L", tail[end + 12 : end + 20])
            if start == 0xFFFFFFFF or length == 0xFFFFFFFF or tail[max(end - 20, 0) : end].startswith(b"PK\x06\x07"):
                more = tail.rfind(b"PK\x06\x06", 0, end)
                length, start = struct.unpack("<2Q", tail[more + 40 : more + 56]) if more >= 0 else (0, 0)
            size = int(self.made.partition(" ")[0] or 0)
            if length and start + length <= size - 22:
                return start, start + length
        die(f"{self.url} is a zip file whose directory cannot be read", EXIT_UPSTREAM, tool=TOOL)

    def _entry(self, name: str) -> Entry:
        """The place of a file, looked for part by part: the tables stand first, the other files in no order."""
        start, end = self._directory
        kept = b""
        at, step = start, HEAD if name.endswith(".dat") else PIECE
        while at < end:
            body = kept + self._part(at, min(at + step, end) - 1).body
            found = body.find(name.encode())
            while found >= 0:
                head = body[found - 46 : found] if found >= 46 else b""
                if head[:4] == b"PK\x01\x02" and struct.unpack("<H", head[28:30])[0] == len(name):
                    method, _, crc, packed, size = struct.unpack("<H4s3L", head[10:28])
                    place = struct.unpack("<L", head[42:46])[0]
                    if method != 8 or packed > MAX_PACKED or size > MAX_FILE or place == 0xFFFFFFFF:
                        die(f"{name} in {self.url} is larger than any seen there, or packed in a way not known here", EXIT_UPSTREAM, tool=TOOL)
                    return Entry(packed, size, crc, place)
                found = body.find(name.encode(), found + 1)
            kept, at, step = body[-200:], at + step, PIECE
        raise Stale(name)

    def file(self, name: str) -> tuple[bytes, Page]:
        """One file, unpacked in memory within limits."""
        entry = self._entry(name)
        page = self._part(entry.at, entry.at + 30 + len(name) + 256 + entry.packed)
        body = page.body
        if body[:4] != b"PK\x03\x04" or body[30 : 30 + len(name)] != name.encode():
            raise Stale(name)
        named, extra = struct.unpack("<2H", body[26:30])
        packed = body[30 + named + extra : 30 + named + extra + entry.packed]
        try:
            out = zlib.decompressobj(-15).decompress(packed, MAX_FILE + 1)
        except zlib.error:
            raise Stale(name) from None
        if len(out) != entry.size or zlib.crc32(out) != entry.crc:
            raise Stale(name)
        return out, page

    @cached_property
    def _table(self) -> bytes:
        return run_memo(("california", self.url, self.made or self._directory and self.made), lambda: self.file(TABLE)[0])

    def rows(self, code: str, section: str) -> list[Row]:
        """The texts of a section. A number in brackets is a second one that the Legislative Counsel sets apart."""
        form = re.compile(rb"^`[^`]*`\t`" + code.encode() + rb"`\t`\[?" + re.escape(section.encode()) + rb"\.?\]?`\t.*$", re.M | re.I)
        cells = [_cells(m[0].decode("utf-8", "replace")) for m in form.finditer(self._table)]
        if any(len(c) != 18 for c in cells):
            die(f"the list of sections in {self.url} has a form not known here", EXIT_UPSTREAM, tool=TOOL)
        return [row_of(c) for c in cells if c[15] == "Y"]

    def seen(self, code: str) -> str:
        """The day on which a code was last worked in: the list gives one for all its sections."""
        found = re.search(rb"^`[^`]*`\t`" + code.encode() + rb"`\t.*\t(\d{4}-\d\d-\d\d) [\d:]+\s*$", self._table, re.M)
        if not found:
            die(f"the list of sections in {self.url} does not have the code {code}", EXIT_UPSTREAM, tool=TOOL)
        return found[1].decode().replace("-", "")


def _archives(state: State, age: int) -> dict[int, Archive]:
    """The archives that the page of the site lists, by the first year of their session."""
    page = fetch(state, HOST, ttl_s=age)
    years = sorted({int(y) for y in re.findall(r'href="pubinfo_(\d{4})\.zip"', page.body.decode("utf-8", "replace"))}) if page.status == 200 else []
    if not years or years[-1] < FIRST:
        die(f"{HOST} gave no list of archives (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return {y: Archive(state, y, age, y != years[-1] and int(_law._today8()) >= int(f"{y + 2}0201")) for y in years if y >= FIRST}


def _fitting(work: Callable[[int], Any]) -> Any:
    """Work with the archives. When their parts do not fit together, everything that can have changed is fetched once more."""
    try:
        return work(DAY)
    except Stale:
        info("the newest archive of California was made anew since the last look: fetching its parts again", tool=TOOL)
    try:
        return work(1)
    except Stale as exc:
        die(f"the parts of an archive of California do not fit together ({exc}), perhaps because it is being made anew: try again in an hour", EXIT_UPSTREAM, tool=TOOL)


def _lines(root: Any) -> list[str]:
    def words(e: Any) -> str:
        name = etree.QName(e).localname if isinstance(e.tag, str) else ""
        if not name:
            return ""
        if name in ("img", "graphic", "math"):
            return " [IMAGE: see the page] "
        inside = (e.text or "") + "".join(words(c) + (c.tail or "") for c in e)
        if name == "br" or "Space" in (e.get("class") or ""):
            return f" {inside} "
        return f"^{inside}" if name == "sup" and inside.strip() else inside

    out = []
    for e in root.iter("{*}p", "{*}tr", "{*}h1", "{*}h2", "{*}h3", "{*}h4"):
        if etree.QName(e).localname == "tr":
            out.append(" | ".join(flat(words(c)) for c in e))
        elif not any(isinstance(up.tag, str) and etree.QName(up).localname == "tr" for up in e.iterancestors()):
            out.append(flat(words(e)))
    return [x for x in out if x]


class Section(Reader):
    archives: dict[int, Archive]

    @property
    def link(self) -> str:
        return f"{SITE}codes_displaySection.xhtml?lawCode={self.act}&sectionNum={self.section}."

    def _changes(self, *rows: Row) -> tuple[Change, ...]:
        out = {}
        for r in rows:
            if not r.year or not r.chapter:
                continue
            bill = re.search(r"\(([AS]B[X\d]*) (\d+)\)", r.history)
            session = int(r.year) - (int(r.year) + 1) % 2
            page = f"{SITE}billTextClient.xhtml?bill_id={session}{session + 1}0{bill[1]}{bill[2]}" if bill and bill[1] in ("AB", "SB") and session >= 1999 else f"{SITE}billSearchClient.xhtml"
            key = f"Stats.{r.year}-ch.{r.chapter}"
            out[key] = Change(f"Stats. {r.year}, Ch. {r.chapter}{f' ({bill[1]} {bill[2]})' if bill else ''}", key, r.year, r.begins, page)
        return tuple(out.values())

    def _shown(self, archive: Archive, rows: list[Row], day: str) -> list[Wording]:
        out = []
        for n, r in enumerate(rows, 1):
            body, page = archive.file(r.file)
            try:
                root = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
            except etree.XMLSyntaxError:
                root = None
            lines = _lines(root) if root is not None else []
            page = Page(body, f"{archive.url}#{r.file}", page.retrieved, page.status)
            if not lines:
                self.broken(page, "no text")
            told = [f"the history of {self.label} names a condition for its end: {r.ending!r}. See whether it was met by {_law._iso_date(day)}"] if r.ending else []
            if day > r.seen:
                told.append(f"the newest archive has this code as of {_law._iso_date(r.seen)}. A change that started after that is not in it. Look at {self.link}")
            out.append(Wording("in_force", (r.mark,), lines=tuple(lines), notes=(f"History: {r.history}",), open=tuple(told), changes=self._changes(r), page=page, part=f"-no-{n}" if n > 1 else ""))
        return out

    def _on(self, day: str) -> list[Wording]:
        """The section on a day; empty when neither the archive that covers it nor the one before has it."""
        years = sorted(self.archives)
        newest = self.archives[years[-1]]
        if held := [r for r in newest.rows(self.act, self.section) if r.holds(day)]:
            return self._shown(newest, held, day)  # this text already stood then
        session = max(int(day[:4]) - (int(day[:4]) + 1) % 2, FIRST)
        fit = [y for y in years if y >= session] or years[-1:]
        year = next((y for y in fit if self.archives[y].seen(self.act) >= day), fit[-1])
        archive = self.archives[year]
        rows = archive.rows(self.act, self.section)
        if held := [r for r in rows if r.holds(day)]:
            return self._shown(archive, held, day)
        earlier = self.archives.get(year - 2)
        before = earlier.rows(self.act, self.section) if earlier else []
        about = f"{self.label}, {_law._iso_date(day)}"
        more = {"notes": tuple(f"History in the archive of {y}: {r.history}" for y, rs in ((year, rows), (year - 2, before)) for r in rs), "changes": self._changes(*rows, *before)}
        until = f"the archive of the session {year - 2} knows the law up to {_law._iso_date(earlier.seen(self.act))}" if earlier else "no archive is older than that of 2011"
        if any(r.unsure for r in rows):
            return [unknown(f"{about}: when the text began depends on something the archive does not tell: {'; '.join(r.unsure for r in rows if r.unsure)}. Look at {self.link}", **more)]
        if over := [r for r in rows if "" < r.ends <= day]:
            if len(over) == len(rows):
                return [absent("not_in_force", f"over from {max(r.ends for r in over)} by the history of the section", **more)]
        if rows:
            start = min(r.begins or f"{int(r.year or 0) + 2}0101" for r in rows)
            new = all(re.match(r"Added by |Enacted by ", r.history) for r in rows)
            if new and earlier and not before and start > day and all(r.begins for r in rows):
                return [absent("not_yet_in_force", f"it was added from {start}", **more)]
            return [unknown(f"{about}: the words of this day are not proven. The archive of the session {year} has a text that began on {_law._iso_date(start)}, and {until}. A text that held between these two stands in no archive. An act of those years can hold it: {SITE}billSearchClient.xhtml", **more)]
        if before:
            ends = [r.ends for r in before if r.ends]
            if len(ends) == len(before) and max(ends) <= day:
                return [absent("not_in_force", f"over from {max(ends)} by the history of the section, and no longer in the archive after it", **more)]
            if day < archive.seen(self.act):
                return [unknown(f"{about}: the section is no longer in the archive of the session {year}, and it stood in the one before. The archives do not tell the day of its repeal. {until[0].upper()}{until[1:]}. Look at {self.link}", **more)]
        return []

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        def work(age: int) -> dict[str, list[Wording]]:
            self.archives = _archives(self.state, age)
            info("reading parts of the archives of California: up to 25 MB for each session the first time, kept on disk after that", tool=TOOL)
            found = {d: self._on(d) for d in days}
            there = [d for d, ws in found.items() if ws]
            if not there and not self._on(_law._today8()):
                self.missing()
            for d in found:
                if not found[d] and d < (seen := self.archives[min(self.archives)].seen(self.act)):
                    found[d] = [unknown(f"{self.label}, {_law._iso_date(d)}: the first archive knows the law of {_law._iso_date(seen)} and does not have this number. Whether it was used before cannot be told. Look at {self.link}")]
                elif not found[d]:
                    gone = any(x < d for x in there)
                    found[d] = [absent("not_in_force", "not in the archive that covers it") if gone else absent("not_yet_in_force", "not in the archive that covers it")]
            return found

        return _fitting(work)

    def stale(self, day: str) -> str:
        from datetime import date

        newest = self.archives[max(self.archives)]
        seen = newest.seen(self.act)
        apart = (date.fromisoformat(_law._iso_date(day)) - date.fromisoformat(_law._iso_date(seen))).days
        return f"the newest archive has this code as of {_law._iso_date(seen)}, {apart} days before: a change since then is missing. Look at {self.link}" if apart > LATE else ""

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """Divisions, chapters and articles of the codes with all the words in their heading, with the sections they hold."""
        words = re.findall(r"\w+", query.lower())

        def work(age: int) -> list[dict[str, str]]:
            archives = _archives(state, age)
            table = archives[max(archives)].file(HEADINGS)[0].decode("utf-8", "replace")
            rows = []
            for line in table.splitlines():
                if not all(w in line.lower() for w in words):
                    continue
                cells = _cells(line)
                if len(cells) != 19 or cells[0] not in state.codes or cells[7] != "Y":
                    continue
                name, _, held = cells[6].partition(" [")
                if not all(re.search(rf"\b{re.escape(w)}", name, re.I) for w in words):
                    continue
                ends = re.findall(r"\d[\w.]*\w|\d", held)
                about = f" (sections {ends[0]} to {ends[-1]})" if ends else ""
                first = f"/{ends[0]}" if ends and re.fullmatch(state.section, ends[0]) else ""
                rows.append((cells[14] != "Y", len(name), {"id": f"{state.code}/{cells[0]}{first}", "title": f"California {state.codes[cells[0]][0]}, {flat(name)}{about}", "citation_url": f"{SITE}codesTOCSelected.xhtml?tocCode={cells[0]}"}))
            return [row for *_, row in sorted(rows, key=lambda r: r[:2])]

        return _fitting(work)
