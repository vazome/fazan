"""West Virginia: the code as it reads today, with the bills that changed a section, and the text of these bills as they were passed.

The site names no day for its words, and its list of bills can miss one. So the words of the site are looked for in the bills: the
one that holds all of them, in the same order, proves them from its first day on. The head of a bill gives that day. When the last
bill listed has other words, nothing is proven, not even today's.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
import re
from typing import Any
from urllib.parse import urlencode

from fazan import _law
from fazan._http import EXIT_UPSTREAM, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_notes import KEPT_S, OLD
from fazan.us_states_table import State

SITE = "https://code.wvlegislature.gov/"
BILLS = "https://www.wvlegislature.gov/bill_status/"
MAX_BILLS = 4  # signed bills read to find the words
MAX_UNSIGNED = 6  # other bills looked at, to see whether one became law
_DAY = r"[A-Z][a-z]+ \d{1,2}, \d{4}"
_BILL = re.compile(r"bills_history\.cfm\?input=(\d+)&year=(\d{4})&sessiontype=(\w+)&btype=bill")
_SIGNED = re.compile(r"signed_bills/\d{4}[\\/](\d{4})-(\w+?)-([HS]B)(\d+)-", re.I)
_PASSED = re.compile(r"\[\s*Passed\s+(?P<passed>[^;\]]+?)\s*[;,]\s*(?:to be )?in\s+effect\s+(?P<start>[^\]]+)\]", re.I)
_REPEALED = re.compile(r"\bRepealed\b.*?(?:Acts,? (?P<year>\d{4}))?", re.I)


@dataclass(frozen=True)
class Bill:
    """A bill of the list. law: it was passed and signed. text: its words as passed, "" when there are none to read."""

    change: Change
    law: bool
    text: str = ""


def words_of(text: str) -> str:
    """The letters and numbers of a text, each word between blanks, to look for one text in another."""
    return f" {' '.join(re.findall(r'[a-z0-9]+', text.lower()))} "


def start_of(text: str) -> tuple[str, str]:
    """(the day a bill was passed, the day it starts) by its head, each "" when it is not plain."""
    head = _PASSED.search(flat(text[:6000]))
    passed = us_dates(head["passed"]) if head else []
    if head is None or len(passed) != 1:
        return "", ""
    said, named = head["start"], us_dates(head["start"])
    if re.fullmatch(r"from passage\.?", said.strip(), re.I):
        return passed[0], passed[0]
    if re.match(r"(?:90|ninety) days from passage\b", said, re.I):
        counted = (date.fromisoformat(_law._iso_date(passed[0])) + timedelta(days=90)).strftime("%Y%m%d")
        return passed[0], counted if named in ([], [counted]) else ""
    return passed[0], named[0] if len(named) == 1 and re.fullmatch(rf"(?:on )?{_DAY}\.?", said.strip()) else ""


class Section(Reader):
    @property
    def link(self) -> str:
        return f"{SITE}{self.section.upper()}/"

    def _document(self, page: Page, what: str) -> Any:
        """The page, with a break around each line, paragraph and cell of a table: the text of a bill has no other blank there."""
        root = _law._html_doc(re.sub(rb"</?(?:br|p|td|th|tr|div|li|h\d)\b", rb"\n\g<0>", page.body, flags=re.I), page.headers) if page.status == 200 else None
        if root is None:
            self.broken(page, what)
        return root

    def _text(self) -> tuple[str, tuple[str, ...], list[Bill], Page]:
        """(the title, the lines, the bills listed without their text, the newest first, the page)."""
        page = fetch(self.state, self.link)
        root = self._document(page, "no page")
        shown = root.xpath("//div[@id='chpsel-container']")
        if not shown:
            self.broken(page, "no code")
        # For a number that it does not have the site shows its front page.
        if "-".join(shown[0].get(f"data-{part}") or "" for part in "cas").upper() != self.section.upper():
            self.missing()
        held = root.xpath("//div[contains(concat(' ', @class, ' '), ' sectiontext ')]")
        heads = held[0].xpath("./h4") if len(held) == 1 else []
        named = re.match(rf"§\s*{re.escape(self.section)}\.?(?!\w)\s*(.*)", flat(heads[0].text_content()), re.I) if len(heads) == 1 else None
        if named is None:
            self.broken(page, "no section, or more than one")
        heads[0].drop_tree()
        lines = []
        for e in held[0].iter("p", "tr", "li", "pre", "h5", "h6", "img"):
            if e.tag == "img":
                lines.append("[IMAGE: see the page]")
            elif not any(up.tag in ("p", "tr", "li", "pre") for up in e.iterancestors()):
                lines.append(" | ".join(flat(c.text_content()) for c in e.iter("td", "th")) if e.tag == "tr" else flat(e.text_content()))
        lines = [line for line in lines if line]
        if words_of(" ".join(lines).replace("[IMAGE: see the page]", "")) != words_of(held[0].text_content()):
            self.broken(page, "words outside its paragraphs")
        signed = {(m[1], m[2].upper(), m[4]): m[3].upper() for a in root.xpath("//div[@id='codebills']//a[@href]") if (m := _SIGNED.search(a.get("href")))}
        listed = {(m[2], m[3].upper(), m[1]): flat(a.text_content()).rpartition(" ")[2][:2].upper() for a in root.xpath("//div[@id='codeaffected']//a[@href]") if (m := _BILL.search(a.get("href")))}
        bills = [Bill(self._change(*key, {**listed, **signed}[key]), key in signed) for key in {**signed, **listed}]
        return named[1].rstrip(". "), tuple(lines), sorted(bills, key=lambda b: (b.change.made, b.law), reverse=True), page

    @staticmethod
    def _change(year: str, session: str, number: str, kind: str) -> Change:
        when = {"RS": "regular session"}.get(session, f"special session {session.removesuffix('X')}")
        page = f"{BILLS}bills_history.cfm?{urlencode({'input': number, 'year': year, 'sessiontype': session, 'btype': 'bill'})}"
        return Change(f"{'House' if kind == 'HB' else 'Senate'} Bill {number} of the {when} {year}", f"{year}-{session.lower()}-{kind.lower()}{number}", year, "", page)

    def _open(self, bill: Bill) -> Bill:
        """The bill with its first day and its words as passed, both when the site has them."""
        page = fetch(self.state, bill.change.page)  # not kept for long: a bill can still become law
        root = self._document(page, "no bill")
        words = flat(root.text_content())
        if not re.search(rf"\b{bill.change.name.partition(' of ')[0]}\b", words) or f"Legislative Session: {bill.change.made}" not in words:
            self.broken(page, "another bill")
        law = bill.law or bool(re.search(r"\bChapter \d+, Acts\b", words))
        told = set(re.findall(rf"\bEffective [^()]{{3,60}} - \(({_DAY})\)", words))
        starts = us_dates(told.pop())[0] if len(told) == 1 else ""
        texts = [a.get("href") for a in root.xpath("//a[contains(@href, 'bills_text.cfm?')]") if re.search(r"(?:%20|[ +_])enr\w*\.html?&", a.get("href"), re.I)]
        text = ""
        if law and len(set(texts)) == 1:
            passed = fetch(self.state, f"{BILLS}{texts[0].rpartition('/')[2].replace(' ', '%20')}", ttl_s=KEPT_S)
            text = self._document(passed, "no text of a bill").text_content()
            made, first = start_of(text)
            starts = starts if starts == first or not first else first if not starts else ""  # when the two differ, the day is open
            return Bill(replace(bill.change, made=made or bill.change.made, starts=starts), law, text)
        return Bill(replace(bill.change, starts=starts), law)

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        title, lines, listed, page = self._text()
        notes = ("Bills listed for the section: " + "; ".join(b.change.name for b in listed if b.law),) if any(b.law for b in listed) else ()
        more: dict[str, Any] = {"title": title, "notes": notes, "page": page}
        if (gone := _REPEALED.match(title or (lines[0] if lines else ""))) and len(" ".join(lines)) < 200:
            year = re.search(r"\b(?:19|20)\d\d\b", " ".join([title, *lines]))
            return {d: [self._repealed(d, year[0] if year else "", gone[0], more)] for d in days}
        if not lines:
            self.broken(page, "no text")
        read: list[Bill] = []
        holds: Bill | None = None
        for bill in [b for b in listed if b.law][:MAX_BILLS]:
            read.append(self._open(bill))
            if all(words_of(x) in words_of(read[-1].text) for x in (self.section, " ".join(lines))):
                holds = read.pop()
                break
        since = holds.change.made[:4] if holds else read[-1].change.made[:4] if read else ""
        newer = [b for b in listed if not b.law and b.change.made >= since]
        read += [b for b in map(self._open, newer[:MAX_UNSIGNED]) if b.law]
        more["changes"] = tuple(b.change for b in ([holds] if holds else []) + read)
        told = (f"more bills on the section were brought in since {since} than were looked at. See at {self.link} whether one of them became law",) if len(newer) > MAX_UNSIGNED else ()
        return {d: [self._on(d, lines, holds, read, told, more)] for d in days}

    def _repealed(self, day: str, year: str, said: str, more: dict[str, Any]) -> Wording:
        if day == _law._today8() or year and int(f"{year}0101") + OLD <= int(day):
            return absent("not_in_force", f"the site says {flat(' '.join([more['title']]))!r}" if more["title"] else f"the site says {said!r}", **more)
        return unknown(f"{self.label}, {_law._iso_date(day)}: the section is repealed{f' by an act of {year}' if year else ''}, and the site gives no day for it. Look at {self.link}", **more)

    def _on(self, day: str, lines: tuple[str, ...], holds: Bill | None, others: list[Bill], told: tuple[str, ...], more: dict[str, Any]) -> Wording:
        about = f"{self.label}, {_law._iso_date(day)}"
        if holds is None:
            other = next((b for b in others if b.text), None)
            if other is None and day == _law._today8():
                return Wording("in_force", (f"text of the act since {day}",), lines=lines, open=(*told, "the text of the bills that made these words could not be read here, so they rest on the site alone, which gives no day for them"), **more)
            if other is None:
                return unknown(f"{about}: the site shows today's words only, and the text of the bills that made them could not be read here, so it is not known since when they hold. Look at {self.link}", **more)
            return unknown(f"{about}: the words on the site are not those of the bills listed there, the last one read being {other.change.name}, {other.change.when}. An act that is not listed can have changed them, or the site has not worked one in. Compare {self.link} with {other.change.page}", **more)
        first = holds.change.starts
        if not first:
            return unknown(f"{about}: these words come from {holds.change.name}, and its first day could not be read. See {holds.change.page}", **more)
        if day < first:
            why = "the site already shows the words of" if day == _law._today8() else "the site shows only the words since"
            return unknown(f"{about}: {why} {holds.change.name}, {holds.change.when}. Look for the words before it in the older bills listed at {self.link}", **more)
        later = [b.change for b in others if first <= (b.change.starts or f"{b.change.made[:4]}1231") and (b.change.starts or b.change.made.ljust(8, "0")) <= day]
        if later:
            return unknown(f"{about}: {later[0].name}, {later[0].when}, is listed for the section too, and the words on the site are not from it. The site may not have worked it in. Compare {self.link} with {later[0].page}", **more)
        return Wording("in_force", (f"in force since {first}",), lines=lines, open=told, **more)

    def stale(self, day: str) -> str:
        """The site gives no day at all, so this holds for every day of the last year."""
        return "the site gives no day up to which it has the acts, and its list of bills can miss one: a change of the last months can be missing" if int(day) + 10000 > int(_law._today8()) else ""

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """The search of the site, in one chapter when the query begins with its number."""
        first, _, rest = query.partition(" ")
        chapter = first.upper() if rest and re.fullmatch(r"\d{1,2}[A-Z]?", first, re.I) else "all"
        words = rest if chapter != "all" else query
        page = fetch(state, f"{SITE}?{urlencode({'q': chapter, 's': words})}")
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        told = root.xpath("//h3[@id='search-heading']") if root is not None else []
        if not told or "yielded" not in told[0].text_content():
            die(f"the site of the West Virginia code gave no usable answer to the search (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        found: list[tuple[int, dict[str, str]]] = []
        for row in root.xpath("//div[contains(@class, 'search-row')]"):
            named = re.match(r"§\s*([\w-]+)\.?\s*(.*)", flat("".join(row.xpath(".//div[@class='search-ref']//text()"))))
            if named and re.fullmatch(state.section, named[1], re.I):
                hits = sum(w.strip('"').lower() in named[2].lower() for w in words.split())
                found.append((-hits, {"id": f"{state.code}/{named[1]}", "title": f"W. Va. Code § {named[1]}: {named[2]}".rstrip(": "), "citation_url": f"{SITE}{named[1].upper()}/"}))
        return [row for _, row in sorted(found, key=lambda f: f[0])]
