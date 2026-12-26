"""Maryland: the code by yearly editions, and the open data on each session that name the sections every act touched.

The site of the General Assembly keeps the text of every section for each regular session since 2019: the law as it is in effect on
1 January of that year. So a day stands between two editions. When they have the same words, these are the words of the day. When they
differ, the data of the sessions name the acts on the section, and each act says when it takes effect. The text that people see
on the site is the newest edition, which can be some months ahead of today.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
import json
import re
from typing import Any
from urllib.parse import urlencode

from fazan import _law, applicable
from fazan._http import EXIT_UPSTREAM, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_notes import KEPT_S
from fazan.us_states_table import State

SITE = "https://mgaleg.maryland.gov"
FIRST = 2019  # the first edition
MAX_READ = 10  # acts read for their start in one year
_DAY = r"[A-Z][a-z]+ \d{1,2}, \d{4}"
_STARTS = re.compile(rf"this Act shall take effect (?P<day>{_DAY})\.")
_STARTS_NOW = re.compile(r"this Act is an emergency measure.{0,300}?shall take effect from the date it is enacted\.")
_APPROVED = re.compile(rf"(?:Approved by the Governor|Enacted under [^.]{{0,90}}?), ({_DAY})\.")
_LIMIT = re.compile(r"\b(?:shall take effect|effective)\b(?! dates?\b)", re.I)
_HEAD = re.compile(r"^SECTION (?:\d+\. )*(\d+)\.\s+(?=(?:AND )?BE IT)", re.M)  # "SECTION 3. 6.": the first number was struck
_STRUCK = "the PDF of an act of Maryland shows words that were struck beside the new ones, and a program cannot tell them apart. Compare a rule with the PDF of its act before you quote it"
_MARK = re.compile(rf"(?P<sign>//|\*\*)\s*(?P<what>EFFECTIVE UNTIL|EFFECTIVE|TAKES EFFECT)\s+(?P<day>{_DAY})\s+PER\s+CHAPTERS?\s+[\w, ]+?\s*(?P=sign)", re.I | re.S)


@dataclass(frozen=True)
class Version:
    """One of the texts that an edition has for the section."""

    first: str  # its first day by the mark of the site, "" when it was in effect when the edition was made
    last: str  # its last day
    lines: tuple[str, ...]
    sharp: bool = False  # the first day is one of an act that takes effect, not the one on which another act ends

    @property
    def plain(self) -> str:
        return Wording("in_force", (), lines=self.lines).plain


@dataclass(frozen=True)
class Edition:
    year: int
    versions: tuple[Version, ...]  # none: the edition does not have the section
    page: Page
    odd: str = ""  # a mark at the text that is not known here: nothing is proven by this edition

    @property
    def held(self) -> Version | None:
        """What is in effect on 1 January."""
        return next((v for v in self.versions if not v.first), None)

    @property
    def plain(self) -> str:
        return self.held.plain if self.held else ""


@dataclass(frozen=True)
class Event:
    """A day on which the words can have changed: before `until` the old ones hold, from `since` the new ones."""

    until: str
    since: str


def order(number: str) -> tuple[Any, ...]:
    """To tell whether 14-1005 stands in "14-1001 through 14-1014"."""
    return tuple((int(n), "") if n else (0, s) for n, s in re.findall(r"(\d+)|([A-Z]+)", number.upper()))


def touches(listed: str, section: str) -> bool:
    first, _, last = listed.replace("–", "-").partition(" through ")
    if not last:
        return first.upper() == section
    a, b, x = order(first), order(last), order(section)
    return len(a) == len(b) and a <= x and (x <= b or x[: len(b)] == b)


def start_of(text: str) -> str:
    """The day an act starts, "" when it is not one plain day. Its lines are those of `Section.act_text`."""
    clauses = [flat(c) for c in re.split(r"^SECTION \d+\. ", text, flags=re.M)[1:]]
    says = [c for c in clauses if _LIMIT.search(c)]
    signed = _APPROVED.search(text)
    if len(says) != 1 or re.search(r"\b(?:except|subject to|contingent)\b", says[0], re.I):
        return ""
    if now := _STARTS_NOW.search(says[0]):
        return us_dates(signed[1])[0] if signed and now else ""
    plain = _STARTS.search(says[0])
    return us_dates(plain["day"])[0] if plain and len(_LIMIT.findall(says[0])) == 1 else ""


class Section(Reader):
    def __init__(self, state: State, act: str, section: str) -> None:
        super().__init__(state, act, section)
        self._bills: dict[int, list[Change]] = {}

    @property
    def link(self) -> str:
        return f"{SITE}/mgawebsite/Laws/StatuteText?{urlencode({'article': self.act.lower(), 'section': self.section, 'enactments': 'false'})}"

    # -- editions

    def _edition(self, year: int) -> Edition | None:
        """None: the edition of that year is not out."""
        page = fetch(self.state, f"{SITE}/{year}RS/Statute_Web/{self.act.lower()}/{self.section}.pdf")
        if page.status == 404:  # the edition does not have the section, or there is no edition: § 1-101 of General Provisions tells
            known = fetch(self.state, f"{SITE}/{year}RS/Statute_Web/ggp/1-101.pdf")
            if known.status == 404:
                return None
            if known.status != 200 or not known.body.startswith(b"%PDF"):
                self.broken(known, "no edition")
            return Edition(year, (), page)
        text, problem = _law.pdftotext("-", "-layout", body=page.body) if page.status == 200 else ("", "no answer")
        versions, odd = self._versions(text) if not problem else ((), "")
        if not versions and not odd:
            self.broken(page, "no text of the section")
        return Edition(year, versions, page, odd)

    def _versions(self, text: str) -> tuple[tuple[Version, ...], str]:
        """(the texts in a file, a mark that is not known). A new paragraph is set in, and what follows the end of a page is not."""
        parts: list[tuple[str, list[str]]] = []
        apart = True
        for line in re.sub(r"\s*\n\s*-\d+-[ \t]*\n(?:[ \t]*\n)*", "\n", text).split("\n"):
            words = flat(line)
            if not words:
                apart = True
                continue
            if words == "[Previous][Next]":
                continue
            if named := re.match(r"§([\w.–-]+?)\.(?= |$)", words):
                if named[1].replace("–", "-").upper() != self.section:
                    return (), ""
                parts.append(("", []))
                words = words[named.end() :].strip()
                apart = True
            elif not parts:
                continue  # the name of the article
            if words == "IN EFFECT" or not words:
                continue
            marks, paragraphs = parts[-1]
            if words.startswith(("//", "**")) or marks.count("//") % 2 or marks.count("**") % 2:
                parts[-1] = (f"{marks} {words}", paragraphs)
            elif apart or line.startswith("     "):
                paragraphs.append(words)
                apart = False
            else:
                paragraphs[-1] += f" {words}"
        found = []
        for marks, paragraphs in parts:
            first = last = ""
            sharp = False
            for m in _MARK.finditer(marks):
                day = us_dates(m["day"].title())[0]
                first, last = (first, day) if "UNTIL" in m["what"].upper() else (day, last)
                sharp = sharp or m["what"].upper().startswith("TAKES")
            if other := _MARK.sub("", marks).strip():
                return (), other
            if not paragraphs:
                return (), ""
            found.append(Version(first, last, tuple(paragraphs), sharp))
        return (tuple(found), "") if sum(not v.first for v in found) <= 1 else ((), "more than one text without a day")

    # -- the acts of a session

    def _acts(self, year: int) -> list[Change]:
        """The acts of the sessions of a year that touched the section, with the day of their start."""
        if year in self._bills:
            return self._bills[year]
        about = fetch(self.state, f"{SITE}/mgawebsite/Laws/About", ttl_s=86400)
        codes = sorted(set(re.findall(r"/(20\d\d(?:rs|s\d))/misc/billsmasterlist/legislation\.json", about.body.decode("utf-8", "replace"))))
        if about.status != 200 or f"{FIRST}rs" not in codes:
            self.broken(about, "no list of sessions")
        found = [c for code in codes if code.startswith(str(year)) for c in self._listed(code)]
        # An act without a plain day keeps "" and leaves the days of its year open.
        self._bills[year] = [replace(c, starts=start_of(self.act_text(c) or "")) if n < MAX_READ else c for n, c in enumerate(found)]
        return self._bills[year]

    def _listed(self, code: str) -> list[Change]:
        over = int(code[:4]) < int(_law._today8()[:4])
        page = fetch(self.state, f"{SITE}/{code}/misc/billsmasterlist/legislation.json", ttl_s=KEPT_S if over else 86400)
        try:
            bills = json.loads(page.body.decode("utf-8-sig")) if page.status == 200 else None
        except ValueError:
            bills = None
        if not isinstance(bills, list) or any("Statutes" not in b or "ChapterNumber" not in b for b in bills):
            self.broken(page, "no data on its session")
        out = []
        for b in bills:
            chapter = re.search(r"\d+", b["ChapterNumber"] or "")
            if chapter and any(s["Article"]["Code"].upper() == self.act and touches(x["Section"], self.section) for s in b["Statutes"] or [] for x in s["Sections"]):
                file = f"{SITE}/{code[:4]}{code[4:].upper()}/Chapters_noln/CH_{int(chapter[0])}_{b['BillNumber'].lower()}e.pdf"
                special = "" if code.endswith("rs") else f", special session {code[-1]}"
                out.append(Change(f"Chapter {int(chapter[0])} of {code[:4]}{special}", f"chapter-{int(chapter[0])}-of-{code}", code[:4], "", file, file))
        return sorted(out, key=lambda c: int(c.key.split("-")[1]))

    # -- the days

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        fit = [d for d in days if int(d[:4]) >= FIRST]
        if not fit:
            fit = [_law._today8()]
        first = max(int(min(fit)[:4]) - applicable.RECENT // 10000, FIRST)
        held = {y: self._edition(y) for y in range(first, int(max(fit)[:4]) + 2)}
        if not any(e and (e.versions or e.odd) for e in held.values()):
            now = int(_law._today8()[:4])
            newest = (self._edition(now + 1) if now + 1 not in held else None) or (self._edition(now) if now not in held else None)
            if newest is None or not (newest.versions or newest.odd):
                self.missing()
            held[newest.year] = newest
        acts = [c for y in held if (after := held.get(y + 1)) and (before := held[y]) and not after.odd and not before.odd and before.plain != after.plain for c in self._acts(y) if not c.starts or f"{y}0101" < c.starts <= f"{y + 1}0101"]
        return {d: [self._on(d, held, tuple(acts))] for d in days}

    def _on(self, day: str, held: dict[int, Edition | None], acts: tuple[Change, ...]) -> Wording:
        about, year = f"{self.label}, {_law._iso_date(day)}", int(day[:4])
        if year < FIRST:
            return unknown(f"{about}: the editions of the Maryland code on the site begin with 1 January {FIRST}. Look at {self.link}", changes=acts)
        before, after = held[year], held.get(year + 1)
        if before is None:
            return unknown(f"{about}: the site has no edition of the code for {year}. Look at {self.link}", changes=acts)
        if odd := next((e for e in (before, after) if e and e.odd), None):
            return unknown(f"{about}: the edition of {odd.year} marks the section in a way that is not known here: {odd.odd!r}. Read {odd.page.url}", changes=acts, page=odd.page)
        if after and before.plain == after.plain:
            return self._shown(day, before, held, acts)
        events = [Event(d, d if v.sharp and d == v.first else _next(d)) for v in before.versions for d in (v.first, v.last) if d.startswith(str(year))]
        made = self._acts(year)
        events += [Event(c.starts, c.starts) for c in made if f"{year}0101" < c.starts <= f"{year + 1}0101"]
        named = "; ".join(f"{c.name}{f', in effect from {_law._iso_date(c.starts)}' if c.starts else ''}: {c.page}" for c in made)
        both = f"The editions of 1 January {year} and {year + 1} have different words" if after else f"The edition of 1 January {year + 1} is not out"
        if unsure := [c for c in made if not c.starts]:
            return unknown(f"{about}: {both}, and the day on which {' and '.join(c.name for c in unsure)} took effect could not be read by program. {named}", changes=acts, page=before.page)
        if not events and after:
            return unknown(f"{about}: {both}, and the data of the session name no act on the section. Look at {before.page.url} and {after.page.url}", changes=acts, page=before.page)
        if all(day < e.until for e in events):
            return self._shown(day, before, held, acts)
        if after and all(day >= e.since for e in events):
            return self._shown(day, after, held, acts, max(e.since for e in events))
        return unknown(f"{about}: {both}, and the day stands between two changes, on the edge of one, or behind one that no edition has. {named or 'The marks in ' + before.page.url + ' name them'}", changes=acts, page=before.page)

    def _shown(self, day: str, edition: Edition, held: dict[int, Edition | None], acts: tuple[Change, ...], since: str = "") -> Wording:
        text = edition.held
        if text is None:
            later = any(e and e.year > int(day[:4]) and e.held for e in held.values())
            earlier = any(e and e.year <= int(day[:4]) and e.held for e in held.values())
            if later and earlier:
                return unknown(f"{self.label}, {_law._iso_date(day)}: the edition of {edition.year} does not have the section, but one before and one after it do. Look at {self.link}", changes=acts, page=edition.page)
            starts = next((c.starts for c in acts if c.starts > day), "")
            return absent("not_yet_in_force" if later else "not_in_force", f"the edition of {edition.year} does not have the section" + (f", and {starts} is the first day of a later act" if later and starts else f"; it was over from {since}" if since else ""), changes=acts, page=edition.page)
        last = since or max((c.starts for c in acts if c.starts and c.starts <= day), default="")
        if any(not c.starts and last[:4] <= c.made <= day[:4] for c in acts):
            last = ""
        return Wording("in_force", (f"in force since {last}" if last else f"text of the act since {edition.year}0101",), lines=text.lines, open=(_STRUCK,) if acts else (), changes=acts, page=edition.page)

    def act_text(self, change: Change) -> str | None:
        """The act without the sections that only give the code its new words, a line for each of its own rules."""
        page = fetch(self.state, change.text, ttl_s=KEPT_S)
        if page.status == 404:  # a bill passed without a change has a t in place of the e
            page = fetch(self.state, re.sub(r"e\.pdf$", "t.pdf", change.text), ttl_s=KEPT_S)
        if page.status == 404:
            return None
        words = _law.pdf_text(page.body) if page.status == 200 else ""
        words = re.sub(r"^[ \t]*(?:[–-]\d+[–-]|\d{4} LAWS OF MARYLAND|Ch\. \d+|[A-Z .’'-]+, Governor)[ \t]*$", "", words.replace("\xa0", " "), flags=re.M)
        found = list(_HEAD.finditer(words))
        if not found:
            self.broken(page, "no act")
        ends = [*(m.start() for m in found[1:]), len(words)]
        body = [f"SECTION {m[1]}. {flat(words[m.end() : end])}" for m, end in zip(found, ends) if not re.match(r"(?:AND )?BE IT (?:FURTHER )?ENACTED.{0,60}?That the Laws of Maryland read as follows", flat(words[m.end() : end]))]
        last = body.pop() if body else ""
        signed = _APPROVED.search(last)
        return "\n".join([words[: found[0].start()], *body, *([last[: signed.start()].strip(), signed[0]] if signed else [last])])

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """The search in all files of the site, of which those of the code count. The words of the newest edition come first."""
        page = fetch(state, f"{SITE}/mgawebsite/Search/FullText?{urlencode({'dropXSL': 'no', 'isadvanced': 'n', 'rpp': 500, 'pr': 'mgasearch', 'query': query, 'order': 'r', 'page': 1})}")
        body = page.body.decode("utf-8", "replace")
        if page.status != 200 or "Results" not in body:
            die(f"the site of the Maryland General Assembly gave no usable answer for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        found: dict[str, dict[str, str]] = {}
        for code, number in re.findall(r"/20\d\dRS/Statute_\w+/(\w+)/([\w.-]+)\.pdf", body, re.I):
            code, number = code.upper(), number.upper()
            if code in state.codes and re.fullmatch(state.section, number):
                key = f"{state.code}/{code}/{number}"
                found.setdefault(key, {"id": key, "title": f"Md. Code, {state.codes[code][0]} § {number}", "citation_url": Section(state, code, number).link})
        return list(found.values())


def _next(day: str) -> str:
    return (date.fromisoformat(_law._iso_date(day)) + timedelta(days=1)).strftime("%Y%m%d")
