"""South Dakota: the codified laws as they read today, with a history that gives a first day when it is not the usual one.

An act that does not say when it starts takes effect on 1 July after a regular session (SDCL 2-14-16). So a young act without a day in
the history is read, to see that it says nothing else. The site tells the day for which its laws stand. Rules of the Supreme Court
change some sections too, and an act that the voters rejected never held. The Code Commission may correct words without an act
(SDCL 2-16-9), which no history shows.
"""
from __future__ import annotations

from dataclasses import replace
import json
import re
from typing import Any
from urllib.parse import parse_qs, urlsplit

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_notes import KEPT_S, Text, fits, lines_of, prove, to_date, within
from fazan.us_states_table import State

SITE = "https://sdlegislature.gov/"
LAWS = f"{SITE}api/Statutes/"
FILES = "https://mylrc.sdlegislature.gov/api/Documents/"
MAX_DATED = 6  # acts read for their start
_DATE = r"[A-Z][a-z]+\.? \d{1,2}, \d{4}"
_ACT = re.compile(r"^SL (?P<year>\d{4})(?P<session>[^,;]*), ch\.? ?(?P<number>\d+)(?P<rest>.*)$")
_COURT = re.compile(r"^(?:as amended by |repealed )?\(?(?:Supreme Court|Sup\. ?Ct\.|SD RCP)", re.I)
_OLDER = re.compile(r"^(?:SDC|SDCL|CivC|CL|PolC|PenC|CCivP|CCrimP|CCrP|ProbC|JustC|RC|RCivC|RPolC|RPenC|RCCivP|RCCrP|RCCrimP|RProbC|RJustC)\b")  # the codes before today's
_GONE = re.compile(r"^(?:Repealed|Transferred|Rejected|Executed|Omitted|Obsolete|Superseded|Reserved|Expired)\b", re.I)
_PARTIAL = re.compile(r"\btext of (?:section|subdivision|subsection)\b|\beffective (?:until|through|from)\b|(?:^\W*|\()effective [A-Z][a-z]+ \d", re.I)
_LIMIT = re.compile(r"\beffective\b|\b(?:takes?|taking|into) effect\b|\bin (?:full )?force\b|\bemergency\b|\bexpires?\b|\bsunsets?\b|\bconting\w+|\bretroactive\w*", re.I)
_ON = re.compile(rf"(?:This|The) Act (?:is|becomes|shall be|shall become) effective (?:beginning )?(?:on )?({_DATE})\.")


def changes(history: str) -> list[Change]:
    """The acts and rules of court in a history such as "SL 1976, ch 267, § 3; SL 2011, ch 224, § 1, eff. Mar. 17, 2011."."""
    out = []
    for piece in (flat(p) for p in history.split(";")):
        words = re.sub(r"(\d{1,2})\. (\d{4})", r"\1, \2", piece.rstrip("."))  # "eff. Jan. 1. 2022"
        if not words or _OLDER.match(words) or re.search(r"\brejected\b", words):
            continue
        told = re.findall(rf"\beff(?:ective|\.) ({_DATE})", words)
        starts = max(d for t in told for d in us_dates(t)) if told and len(told) == len(re.findall(r"\beff(?:ective\b|\.)", words)) else ""
        if m := _ACT.match(words):
            special = bool(m["session"].strip())
            page = "" if special else f"{SITE}api/SessionLaws/{m['year']}/{m['number']}/null/null"
            out.append(Change(f"SL {m['year']}{m['session']}, ch {m['number']}", f"sl-{m['year']}{'-special' if special else ''}-ch-{m['number']}", m["year"], starts, page, page))
            continue
        years = re.findall(r"\b(?:1[89]|20)\d\d\b", words)
        if _COURT.match(words) and not years and (rule := re.search(r"\bRules? (\d\d)-\d", words)):
            years = [f"{'19' if rule[1] > '50' else '20'}{rule[1]}"]
        # What is not understood counts as an act without a day, of this year when it names none.
        out.append(Change(words[:100], re.sub(r"\W+", "-", words.lower())[:40].strip("-"), max(years, default=_law._today8()[:4]), starts, ""))
    if not out and re.match(r"(?:SDC|CivC|CL|PolC|PenC|R\w*C) ", history):  # older than the arrangement that SDCL 2-16-9.1 names
        out.append(Change("the South Dakota Compiled Laws of 1967", "compiled-laws-1967", "1967", "", ""))
    return out


def start_of(text: str, year: str) -> str:
    """The first day of an act of a regular session, "" when it is not plain."""
    if re.search(r"\bemergency is\b.{0,20}\bdeclared|\bfull force and effect\b", flat(text)):
        return ""
    said = [words for _, words in _own(text) if _LIMIT.search(words)]
    # A sentence on the act itself can also stand behind the last words for the code, without a number.
    said += [s for s in re.split(r"(?<=\.)\s+(?=[A-Z])", flat(text)) if re.search(r"\b[Tt]his Act\b", s) and _LIMIT.search(s) and not any(s in x for x in said)]
    if not said:
        return f"{year}0701"
    on = _ON.fullmatch(said[0]) if len(said) == 1 else None
    return us_dates(on[1])[0] if on else ""


def _own(text: str) -> list[tuple[str, str]]:
    """(number, words) of the sections of an act that do not give the code its words: those begin "That § 43-32-24 be AMENDED"."""
    found = list(re.finditer(r"^\s*Section\s+(\d+)\s*\.\s", text, re.M))
    ends = [*(m.start() for m in found[1:]), len(text)]
    parts = [(m[1], flat(text[m.end() : end])) for m, end in zip(found, ends)]
    return [(n, words) for n, words in parts if not re.match(r"That\b", words)]


class Section(Reader):
    worked = ""  # the day for which the site says that its laws stand

    @property
    def link(self) -> str:
        return f"{SITE}Statutes/{self.section}"

    def _json(self, page: Page, kind: type) -> Any:
        try:
            held = json.loads(page.body) if page.status == 200 else None
        except ValueError:
            held = None
        if not isinstance(held, kind) or not held:
            self.broken(page, "no usable answer")
        return held

    def _part(self, number: str) -> tuple[dict[str, Any], list[str], Page] | None:
        """A title, chapter or section with its lines, None when the site has none with this number."""
        page = fetch(self.state, f"{LAWS}Statute/{number}")
        if page.status == 404:
            return None
        held = self._json(page, dict)
        if held.get("Statute") != number:
            self.broken(page, "another section")
        return held, lines_of(str(held.get("Html") or "")), page

    def _range(self) -> tuple[str, Page] | None:
        """What the chapter says of a number that is gone: "22-22-8 to 22-22-10. Repealed by ..." has a page for its first one only."""
        found = self._part(self.section.rpartition("-")[0])
        for line in found[1] if found else ():
            for m in re.finditer(r"([\dA-Z.-]+\d[A-Z]?)(, | to )([\dA-Z.-]+\d[A-Z]?)\. ((?:Repealed|Transferred|Rejected|Executed|Omitted|Superseded|Reserved)\b.*)", line):
                if self.section in (m[1], m[3]) or m[2] == " to " and within(self.section, m[1], m[3]):
                    return m[4], found[2]
        return None

    def _text(self) -> tuple[Text, list[Change], str]:
        """(the text, its acts, a line that limits the text to some days)."""
        found = self._part(self.section)
        if found is None:
            if (gone := self._range()) is None:
                self.missing()
            return Text("", (), (gone[0],), gone[1], True), changes(re.sub(r"^.*?\bby (?=SL )", "", gone[0])), ""
        held, lines, page = found
        number = re.escape(self.section)
        title = re.sub(rf"^{number}(?:(?:, | to )[\dA-Z.-]+\d[A-Z]?)?\.\s*", "", flat(str(held.get("CatchLine") or ""))).strip()
        source = next((n for n, line in enumerate(lines) if line.startswith("Source:")), len(lines))
        words, notes = lines[:source], lines[source:]
        # The number, sometimes twice, and the title stand before the words, on lines of their own or not.
        head = 0
        for said in (number + r"\s*\.?", number + r"\s*\.?", re.escape(title.rstrip(". ")) + r"\s*\.?" if title else ""):
            if said and words and (m := re.match(said + r"(?:\s+|$)", words[0])):
                words = [rest, *words[1:]] if (rest := words[0][m.end() :]) else words[1:]
                head += 1
        if not head and words:
            self.broken(page, "no text with the number of the section")
        if words and _GONE.match(title) and flat(" ".join(words)).rstrip(". ") == title.rstrip(". "):
            words = []
        if not words and _GONE.match(title):
            return Text(title.rstrip("."), (), (title,), page, True), changes(re.sub(r"^.*?\bby (?=SL )", "", title)), ""
        if not words:
            return Text(title, (), tuple(notes), page), [], "the site has no words for this number, only a title. In the rules of court its paragraphs, such as 15-6-12(b), are sections of their own, which are not read here"
        if not notes:
            self.broken(page, "no history")
        partial = next((x for x in [title, *words, *notes[1:]] if len(x) < 250 and _PARTIAL.search(x) and (x is title or x in notes or re.match(r"\W*(?:Text|Effective|Section|This section)\b", x, re.I))), "")
        return Text(title.rstrip(". "), tuple(words), tuple(notes), page, current=True), changes(re.sub(r"^Source:\s*", "", notes[0])), partial

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        front = fetch(self.state, f"{LAWS}LastStatuesEffectiveDate")
        told = re.match(r"(\d{4})-(\d\d)-(\d\d)T", str(self._json(front, str)))
        if told is None:
            self.broken(front, "no day for which its laws stand")
        self.worked = "".join(told.groups())
        text, acts, partial = self._text()
        read: dict[str, str] = {}
        for day in days:
            for c in to_date(acts, day)[:MAX_DATED]:
                if c.key not in read and c.text:
                    words = self.act_text(c)
                    read[c.key] = start_of(words, c.made) if words else ""
        acts = [c if c.starts else replace(c, starts=read.get(c.key, "")) for c in acts]
        return {d: [self._on(d, text, acts, partial)] for d in days}

    def _on(self, day: str, text: Text, acts: list[Change], partial: str) -> Wording:
        if partial:
            return unknown(f"{self.label}, {_law._iso_date(day)}: {partial[:300]!r}. Read {self.link}", title=text.title, notes=text.notes, changes=tuple(acts), page=text.page)
        if text.gone and re.match("Rejected", text.notes[0], re.I):
            return absent("not_in_force", f"it never was, the site says {text.notes[0]!r}", title=text.title, notes=text.notes, page=text.page)
        history = text.notes[0]
        begins = not text.gone and bool(re.match(r"Source:\s*SL \d", history)) and not re.search(r"\bSDCL?\b|\brejected\b|\b[Tt]ransferred\b", history)
        return prove(self, day, text, acts, begins=begins)

    def stale(self, day: str) -> str:
        return f"the site says that its laws are those in effect on {_law._iso_date(self.worked)}: a later act can be missing" if self.worked and day > self.worked else ""

    def act_text(self, change: Change) -> str | None:
        """The words of an act. The site sends on to a page of the older ones, or to its viewer with the number of a PDF file."""
        sent = fetch(self.state, change.text, ttl_s=KEPT_S, follow_redirects=False)
        address = sent.headers.get("location", "") if sent.status in (301, 302, 303, 307, 308) else ""
        if not address and sent.status not in (200, 204, 404):
            self.broken(sent, "no act")
        parts = urlsplit(address)
        number = parse_qs(parts.query).get("documentid", [""])[0]
        if number.isdigit() and parts.fragment in ("", "page=1"):  # another page: a scan of the whole volume
            address = f"{FILES}{number}.pdf"
        elif not re.match(re.escape(FILES) + r"SessionLaw/\d+\.html$", address):
            return None
        page = fetch(self.state, address, ttl_s=KEPT_S)
        if page.status == 404:
            return None
        words = ""
        if page.status == 200 and page.body.startswith(b"%PDF"):
            words = re.sub(r"^\s*(?:Underscores indicate new language\.|Overstrikes indicate deleted language\.|\d+)\s*$", "", _law.pdf_text(page.body), flags=re.M)
        elif page.status == 200:
            root = _law._html_doc(re.sub(rb"<!--.*?-->", b"", page.body, flags=re.S), page.headers)
            words = root.text_content().replace("\xa0", " ") if root is not None else ""
        if not re.search(rf"\bchapter {change.key.rpartition('-')[2]}\b", words[:1500], re.I) or "BE IT ENACTED" not in words:
            self.broken(page, "another act")
        words = re.sub(r"^\s*Section\s+(\d+)\s*\.", r"\nSection \1. ", words, flags=re.M)
        return re.split(r"^\s*(?:Signed|Vetoed|Became law|Filed)\b[^\n]*\d{4}", words, flags=re.M)[0]

    def rules(self, words: str) -> tuple[list[tuple[str, str]], list[str]]:
        kept = _own(words)
        return super().rules("\n".join(f"Section {n}. {said}" for n, said in kept))

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """The site searches by Google, so this goes by the names of titles, chapters and sections."""
        words = [w.strip('",.§') for w in query.split()]
        law = Section(state, "1", "1-1-1")
        page = fetch(state, f"{LAWS}Title")
        titles = [(str(t.get("Statute")), flat(str(t.get("CatchLine")))) for t in law._json(page, list) if isinstance(t, dict)]
        title = next((t for t in titles for w in words if t[0] == w.upper()), None) or max(titles, key=lambda t: fits(words, t[1]), default=None)
        if title is None or title[0] not in [w.upper() for w in words] and not fits(words, title[1]):
            die(f"name the title of the code first, as in `fazan search --in us-sd 43 lease security deposit`. The titles: {'; '.join(' '.join(t) for t in titles)}", EXIT_USAGE if titles else EXIT_UPSTREAM, tool=TOOL)
        words = [w for w in words if w.upper() != title[0]]
        found = law._part(title[0])
        chapters: dict[str, str] = {}
        for line in found[1] if found else ():
            if line.startswith("CHAPTER "):  # behind the list stand the chapters themselves
                break
            if m := re.match(r"0?(\d{1,2}[A-Z]?) (?=[A-Z])(.+)$", line):
                chapters.setdefault(f"{title[0]}-{m[1]}", m[2])
        if not chapters:
            law.broken(page, "no chapters")
        rows: list[tuple[int, dict[str, str]]] = []
        for number, name in sorted(chapters.items(), key=lambda c: -fits(words, c[1]))[:2]:
            held = law._part(number)
            for line in held[1] if held else ():
                m = re.match(rf"({re.escape(number)}-\d[\dA-Z.]*) (?=\S)(.+)$", line)
                if m and re.fullmatch(state.section, m[1]) and (fit := fits(words, m[2]) * 2 + fits(words, name)) and all(r["id"] != f"{state.code}/{m[1]}" for _, r in rows):
                    rows.append((-fit, {"id": f"{state.code}/{m[1]}", "title": f"SDCL {m[1]}: {m[2].rstrip('. ')} ({name})", "citation_url": f"{SITE}Statutes/{m[1]}"}))
        if not rows:
            die(f"no section with {query!r} in the names of the two nearest chapters of title {' '.join(title)}. The chapters: {'; '.join(' '.join(c) for c in chapters.items())}", EXIT_NOT_FOUND, tool=TOOL)
        return [r for _, r in sorted(rows, key=lambda r: r[0])]
