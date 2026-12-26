"""Kansas: the statutes as they read today, a page for each section, with a history that ends with the first day of the last act.

An act has to contain the whole section that it amends, and repeals the old one (article 2, § 16 of the constitution). So the words
of today are those of the last act alone, and its first day proves them, also when older acts stand in the history without a day.
The page with the list of chapters says up to which session the statutes go.
"""
from __future__ import annotations

from dataclasses import replace
from html import unescape
import json
import re
from typing import Any
from urllib.parse import quote, urlencode, urljoin

from lxml import etree

from fazan import _law
from fazan._http import EXIT_UPSTREAM, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, fetch, flat, unknown
from fazan.us_states_notes import Text, fits, lines_of, prove, within
from fazan.us_states_table import State

SITE = "https://ksrevisor.gov/"
FRONT = f"{SITE}ksa.html"
SEARCH = "https://api.ksrevisor.gov/api/statutes/search"  # what the search page of the site asks
ACTS = "https://www.sos.ks.gov/publications/session-laws.html"
_ACT = re.compile(r"^(?P<gone>Repealed,? |Expired,? |Transferred,? )?L\. (?P<year>\d{4})(?P<session>[^,;]*), ch\. ?(?P<number>\d+)(?P<rest>.*)$", re.I)
_DAY = re.compile(r"^(?P<day>[A-Z][a-z]+\.? \d{1,2})(?:, (?P<year>\d{4}))?$")
_OLDER = re.compile(r"^(?:G\. ?S\.|R\. ?S\.|K\. ?S\. ?A\.|C\. ?S\.|Comp\. Laws|Rev\. Stat\.|Code )")  # the codes before today's
_GONE = re.compile(r"\b(?:Repealed|Expired|Transferred|Reserved|Omitted)\b", re.I)
_REPLACED = re.compile(r"^Section was also amended by .{5,80}, but that version was repealed by [^;]+$")


def changes(history: str) -> list[Change]:
    """The acts in a history such as "L. 1977, ch. 179, § 5; L. 2009, ch. 115, § 1; July 1.": a day belongs to the act before it."""
    out: list[Change] = []
    for piece in (flat(p).rstrip(".") for p in history.split(";")):
        if m := _ACT.match(piece):
            special = bool(re.search(r"\bSp(?:ecial|\.)", m["session"] + m["rest"]))
            name = f"L. {m['year']}, ch. {m['number']}" + (" (special session)" if special else "")
            out.append(Change(name, f"l-{m['year']}{'-special' if special else ''}-ch-{m['number']}", m["year"], "", ACTS))
        elif (day := _DAY.match(piece)) and out and not out[-1].starts:
            found = us_dates(f"{day['day']}, {day['year'] or out[-1].made[:4]}")
            out[-1] = replace(out[-1], starts=found[0] if found else "")
        elif piece.startswith("R.S. 1923"):  # the revision that today's numbers come from
            out.append(Change("R.S. 1923", "rs-1923", "1923", "", ""))
        elif piece and not _OLDER.match(piece):  # not understood: it counts as an act without a day, of this year when it names none
            years = re.findall(r"\b(?:1[89]|20)\d\d\b", piece)
            out.append(Change(piece[:80], re.sub(r"\W+", "-", piece.lower())[:40].strip("-"), max(years, default=_law._today8()[:4]), "", ACTS))
    return out


class Section(Reader):
    through = ""  # the year of the last session that the statutes have
    _at = ""

    @property
    def link(self) -> str:
        return self._at or f"{SITE}statutes/ksa_ch{self.act}.html"

    def _open(self) -> Page:
        """The page of the section. A repealed range, 44-120 through 44-123, has one page, under its first number."""
        front = fetch(self.state, FRONT)
        told = re.search(r"include amendments and new laws enacted during the (\d{4}) (?:regular )?legislative session", flat(re.sub(r"<[^>]+>", " ", front.body.decode("utf-8", "replace"))))
        if front.status != 200 or told is None:
            self.broken(front, "no word on how far the statutes are updated")
        self.through = told[1]
        chapter = fetch(self.state, self.link)
        if chapter.status == 404:
            self.missing()
        root = _law._html_doc(chapter.body, chapter.headers) if chapter.status == 200 else None
        rows = [(flat(a.getparent().text or ""), a.get("href")) for a in root.xpath("//li/a[contains(@href, '/statutes/chapters/')]")] if root is not None else []
        if not rows:
            self.broken(chapter, "no sections")
        for number, address in rows:
            first, _, last = number.lower().partition(" through ")
            if self.section in re.split(r",? and | to |, ", first) or last and within(self.section, first, last):
                self._at = urljoin(SITE, address)
                return fetch(self.state, self._at)
        self.missing()

    def _text(self, page: Page) -> tuple[Text, list[Change], list[str]]:
        """(the text, its acts, the notes of the revisor on its versions)."""
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        held = next(iter(root.xpath("//div[@id='print']")), None) if root is not None else None
        numbers = held.xpath(".//span[@class='stat_number']") if held is not None else []
        if len(numbers) != 1 or not re.match(r"\d", flat(numbers[0].text_content())):
            self.broken(page, "no text with one number")
        number = flat(numbers[0].text_content()).rstrip(".").lower()
        first, _, last = number.partition(" through ")
        if self.section not in re.split(r",? and | to |, ", first) and not (last and within(self.section, first, last)):
            self.broken(page, "another section")
        title = flat(" ".join(s.text_content() for s in held.xpath(".//span[@class='stat_caption']")))
        history = []
        for p in held.xpath(".//p[@class='ksa_stat_hist']"):
            history.append(re.sub(r"^History:\s*", "", flat(p.text_content())))
            p.drop_tree()
        for span in [*numbers, *held.xpath(".//span[@class='stat_caption']")]:
            span.drop_tree()
        markup = etree.tostring(held, encoding="unicode", method="html", with_tail=False)
        lines = lines_of(re.sub(r'(?=<span class="ksa_stat_8pt_right")', " | ", markup))  # the second column of a table
        told = " ".join(history)
        if not told:
            self.broken(page, "no history")
        notes: list[str] = []
        others: list[str] = []
        part = ""
        for p in root.xpath("//p[starts-with(@class, 'ksa_8pt')]"):
            words = flat(p.text_content())
            if p.get("class") != "ksa_8pt_body":
                part = words
            elif "Revisor" in part:
                notes.append(words)
            elif re.search(r"\bunconstitutional", words, re.I):
                others.append(words)
        gone = not lines and bool(_GONE.search(f"{title} {told}"))
        if not lines and not gone:
            self.broken(page, "no words")
        title = flat(re.sub(r"\[See Revisor.s Notes?\]", "", title)).rstrip(".")
        return Text(title, tuple(lines), (f"History: {told}", *notes, *others), page, gone), changes(told), notes

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        text, acts, notes = self._text(self._open())
        return {d: [self._on(d, text, acts, notes)] for d in days}

    def _on(self, day: str, text: Text, acts: list[Change], notes: list[str]) -> Wording:
        more: dict[str, Any] = {"title": text.title, "notes": text.notes, "changes": tuple(acts), "page": text.page}
        notes = [n for n in notes if not _REPLACED.match(n)]
        for note in notes:  # "CAUTION: Section was amended by L. 2026, ch. 105, § 5, to be effective on July 1, 2028."
            if note.startswith("CAUTION") and any(d <= day for d in us_dates(note)):
                return unknown(f"{self.label}, {_law._iso_date(day)}: the revisor notes at the text: {note[:300]!r}. That day had come, and the words can still be the old ones. Read {self.link}", **more)
        told = tuple(f"the revisor notes at the text: {n[:300]!r}. Read what it names" for n in notes if not (n.startswith("CAUTION") and us_dates(n)))
        begins = text.notes[0].startswith("History: L. ") and not re.search(r"\b[KGR]\. ?S\.|transferred", text.notes[0], re.I) and not notes and not text.gone
        last = acts[-1:]
        held = last if last and last[0].starts and last[0].starts <= day else acts
        return replace(prove(self, day, text, held, begins=begins, told=told), changes=tuple(acts))

    def stale(self, day: str) -> str:
        return f"the site says that its statutes have the acts of the {self.through} session: a later act can be missing" if self.through and day >= f"{int(self.through) + 1}0101" else ""

    def act_text(self, change: Change) -> str | None:
        return None  # the session laws are whole volumes, on the site of the secretary of state

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """The search of the site, which does not rank: sections with the words in their title come first."""
        words = re.findall(r"\w+", query)
        found: list[dict[str, Any]] = []
        for asked in dict.fromkeys([f'"{" ".join(words)}"', " ".join(words)]):  # the phrase, then the single words
            page = fetch(state, f"{SEARCH}?{urlencode({'query': asked, 'limit': 100, 'offset': 0}, quote_via=quote)}")
            try:
                found = json.loads(page.body)["results"] if page.status == 200 else None
                found = [{k: str(r.get(k) or "") for k in ("statute_number", "title", "url")} for r in found]
            except (ValueError, KeyError, TypeError, AttributeError):
                die(f"the search of the Kansas statutes gave no usable answer for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
            if found:
                break
        rows = []
        for r in found:
            number, title, address = r["statute_number"].lower(), flat(unescape(r["title"])).rstrip("."), r["url"]
            if re.fullmatch(state.section, number) and re.match(r"https://(?:www\.)?ksrevisor\.gov/", address):
                phrase = " ".join(words).lower()
                rows.append((-3 * (phrase in title.lower()) - fits(words, title), {"id": f"{state.code}/{number}", "title": f"K.S.A. {number}: {title}", "citation_url": address}))
        return [row for _, row in sorted(rows, key=lambda r: r[0])]
