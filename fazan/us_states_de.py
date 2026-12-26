"""Delaware: the code as it reads today, by chapters, and the session laws that its history links to.

The history gives volume and chapter of an act and no day. The act tells it: one without a word on its start is in force from the
day it was enacted (glossary of the Legislative Drafting Manual of the General Assembly). So today's words are proven back to the
last change. A text that starts or ends on a later day stands beside the other one with a mark in its heading.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
import re
from typing import Any
from urllib.parse import urljoin

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_notes import KEPT_S, OLD, Text, fits, prove
from fazan.us_states_table import State

SITE = "https://delcode.delaware.gov/"
ACTS = "https://legis.delaware.gov/SessionLaws"
MAX_DATED = 8  # acts read for their start
_DAY = r"[A-Z][a-z]+\.? \d{1,2}, \d{4}"
_ACT = re.compile(r"(?P<volume>\d{1,3}) Del\. Laws, c\. ?(?P<number>\d+)")
_MARK = re.compile(rf"\s*\[Effective (?P<until>until )?(?P<day>{_DAY})\]")
_ODD = re.compile(r"\[[^\]]*\b(?:effective|expir\w*|conting\w*|until|sunset)\b[^\]]*\]", re.I)
_SIGNED = re.compile(rf"^\s*(?:Approved|Enacted|Became law)[^\n]{{0,80}}?({_DAY})", re.M)
_LIMIT = re.compile(r"\b(?:takes?|taking|have|has) effect\b|\beffective\b(?! dates?\b)|\bimplemented\b|\bin force\b|\bexpires?\b|\bsunsets?\b|\bconting\w+|\bretroactive\w*", re.I)
_THIS = r"(?:Section \d+\. )?(?:This|The) Act (?:takes effect|shall take effect|is effective|shall be effective|becomes effective|shall become effective)"
_NOW = re.compile(rf"{_THIS} (?:immediately|(?:immediately )?(?:up)?on (?:its |the )?(?:enactment|signature|approval)[^.;]{{0,60}})\.")
_ON = re.compile(rf"{_THIS} (?:on )?(?P<day>{_DAY})\.")
_AFTER = re.compile(rf"{_THIS} (?P<n>\d+) days (?:after|following) (?:its |the )?(?:enactment|date of enactment)(?: into law)?\.")


def start_of(text: str) -> tuple[str, str]:
    """(the day an act was enacted, the day it starts), each "" when it is not plain. The lines are those of `Section.act_text`."""
    named = _SIGNED.search(text)
    if named is None:
        return "", ""
    signed = us_dates(named[1])[0]
    # Behind the words that change the code: the numbered sections, or a sentence on the act itself.
    own = [flat(s) for s in re.split(r"\n\s*(?=Section \d+\.\s)", text)[1:] if not re.match(r"\s*Section \d+\.\s+Amend\b", s)]
    said = [s for s in (*own, *(flat(x) for x in text.split("\n") if re.match(r"\s*This Act\b", x))) if _LIMIT.search(s)]
    said = list(dict.fromkeys(re.sub(r"^Section \d+\. ", "", s) for s in said))
    if not said:
        return signed, signed
    if len(said) == 1:
        if _NOW.fullmatch(said[0]):
            return signed, signed
        if on := _ON.fullmatch(said[0]):
            return signed, max(us_dates(on["day"])[0], signed)
        if after := _AFTER.fullmatch(said[0]):
            return signed, (date.fromisoformat(_law._iso_date(signed)) + timedelta(days=int(after["n"]))).strftime("%Y%m%d")
    return signed, ""


def changes(history: str) -> list[Change]:
    """The acts of a history. `made` is the first year of the two in which the acts of a volume were made."""
    out = []
    for volume, number in dict.fromkeys(_ACT.findall(history)):
        year = 2025 + 2 * (int(volume) - 85)  # volume 85: the 153rd General Assembly, 2025 and 2026
        page = f"{ACTS}?volume={volume}&chapter={number}"
        out.append(Change(f"{volume} Del. Laws, c. {number}", f"del-laws-{volume}-{number}", str(year), "", page, page))
    return out


class Section(Reader):
    worked = ""  # the day up to which the code has the acts
    _at = ""

    @property
    def link(self) -> str:
        return self._at or f"{SITE}title{self.act}/index.html"

    def _page(self, address: str) -> tuple[Any, Page]:
        page = fetch(self.state, address)
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        if root is None or not root.xpath("//div[@class='title-links' or @class='Section'] | //div[@id='CodeBody']"):
            self.broken(page, "no code")
        return root, page

    @staticmethod
    def _links(root: Any, page: Page, form: str) -> list[tuple[str, str, str]]:
        """(the number in the address, the address, the name) of the parts that a page lists."""
        found = {}
        for a in root.xpath("//div[@class='title-links']/a[@href]"):
            href = a.get("href").strip()
            if m := re.search(form, href, re.I):
                found.setdefault(m[1].upper(), (m[1].upper(), urljoin(page.url, href), flat(a.text_content())))
        return list(found.values())

    def _open(self) -> tuple[Any, Page]:
        """The page with the section. A chapter can hold numbers of the next hundreds, and its subchapters do not name theirs."""
        front, page = self._page(SITE)
        told = re.search(rf"all acts enacted as of ({_DAY})", flat(front.text_content()))
        if told is None:
            self.broken(page, "no word on how far the code is updated")
        self.worked = us_dates(told[1])[0]
        number = int(re.match(r"\d+", self.section)[0])
        root, page = self._page(f"{SITE}title{self.act}/index.html")
        chapters = sorted(((int(re.match(r"\d+", n)[0]), n, address) for n, address, _ in self._links(root, page, r"/c(\d+[a-z]?)/index\.html$") if int(re.match(r"\d+", n)[0]) <= number // 100), reverse=True)
        for _, _, address in [c for c in chapters if c[0] == chapters[0][0]][::-1] if chapters else []:  # chapter 4, then 4A
            root, page = self._page(address)
            subs = self._links(root, page, r"/(sc\d+[a-z]?)/index\.html$")
            low, high = 0, len(subs) - 1
            while subs and low <= high:
                middle = (low + high) // 2
                root, page = self._page(subs[middle][1])
                held = [int(re.match(r"\d+", i)[0]) for i in root.xpath("//div[@class='SectionHead']/@id") if re.match(r"\d", i)]
                if self.section in (i.upper() for i in root.xpath("//div[@class='SectionHead']/@id")) or held and min(held) <= number <= max(held):
                    break
                low, high = (middle + 1, high) if held and number > max(held) else (low, middle - 1)
            if self.section in (i.upper() for i in root.xpath("//div[@class='SectionHead']/@id")):
                self._at = page.url
                return root, page
        self.missing()

    def _version(self, part: Any, page: Page) -> tuple[str, str, str, Text, list[Change], bool]:
        """(its first day, the day it is over, a mark that is not a plain day, the text, its acts, whether the first brought it in)."""
        head = next(iter(part.xpath("./div[@class='SectionHead']")))
        title = re.sub(rf"^§\s*{re.escape(self.section)}\.\s*", "", flat(head.text_content()), flags=re.I)
        first = end = ""
        for m in _MARK.finditer(title):
            first, end = (first, us_dates(m["day"])[0]) if m["until"] else (us_dates(m["day"])[0], end)
        title = _MARK.sub("", title).rstrip(". ")
        lines, history = [], []
        for e in part.iterchildren():
            if e is head or not isinstance(e.tag, str):
                continue
            words = flat(e.text_content())
            if e.tag == "a":
                history.append(words)
            elif e.tag == "table":
                lines += [" | ".join(flat(c.text_content()) for c in row.iter("td", "th")) for row in e.iter("tr")]
            elif words:
                lines.append(words)
            if tail := flat(e.tail or ""):
                history.append(tail)
        told = re.sub(r"\s+;", ";", flat(f"{flat(head.tail or '')} {' '.join(history)}")).strip("; ")
        odd = next(iter(_ODD.findall(" ".join([title, *(x for x in lines if len(x) < 300)]))), "")
        gone = not lines or bool(re.search(r"\[(?:Repealed|Transferred|Expired|Reserved)", " ".join([title, *lines[:1]]), re.I))
        begins = bool(_ACT.match(told)) and not gone
        return first, end, odd, Text(title, tuple(lines), (told,) if told else (), page, gone), changes(told), begins

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        root, page = self._open()
        found = [self._version(part, page) for part in root.xpath("//div[@class='Section']") if (part.xpath("./div[@class='SectionHead']/@id") or [""])[0].upper() == self.section]
        read: dict[str, Change] = {}
        for *_, acts, _ in found:
            for c in self._to_read(acts, days):
                if c.key not in read:
                    signed, starts = start_of(self.act_text(c) or "")
                    read[c.key] = replace(c, made=signed or str(int(c.made) + 1), starts=starts)
        return {d: self._on(d, [(first, end, odd, text, [read.get(c.key) or self._late(c, d) for c in acts], begins and (acts[0].key in read or d < f"{acts[0].made}0101")) for first, end, odd, text, acts, begins in found]) for d in days}

    @staticmethod
    def _to_read(acts: list[Change], days: list[str]) -> list[Change]:
        """The acts that can have started in the three years before a day, or the last one before it."""
        out: dict[str, Change] = {}
        for day in days:
            before = [c for c in reversed(acts) if f"{c.made}0101" <= day]
            young = [c for c in before if int(f"{int(c.made) + 1}1231") + OLD > int(day)]
            out |= {c.key: c for c in young or before[:1]}
        return sorted(out.values(), key=lambda c: -int(c.made))[:MAX_DATED]

    @staticmethod
    def _late(c: Change, day: str) -> Change:
        """An act that was not read: of the second year of its volume, unless it is so old that the year does not matter."""
        return c if int(f"{int(c.made) + 1}1231") + OLD <= int(day) or f"{c.made}0101" > day else replace(c, made=str(int(c.made) + 1))

    def _on(self, day: str, found: list[tuple[str, str, str, Text, list[Change], bool]]) -> list[Wording]:
        about = f"{self.label}, {_law._iso_date(day)}"
        if odd := next((f for f in found if f[2]), None):
            return [unknown(f"{about}: the site marks the section with something other than a plain day: {odd[2][:200]!r}. Read {self.link}", title=odd[3].title, notes=odd[3].notes, changes=tuple(odd[4]), page=odd[3].page)]
        held = [f for f in found if (not f[0] or f[0] <= day) and (not f[1] or day < f[1])]
        if len(held) != 1:
            first, end, _, text, acts, begins = found[0]
            if not held and len(found) == 1 and first > day and begins and len(acts) == 1:
                return [absent("not_yet_in_force", f"it starts on {first}", title=text.title, page=text.page)]
            if not held and all(f[1] and f[1] <= day for f in found):
                return [absent("not_in_force", f"the site says that it was over on {end}", title=text.title, page=text.page)]
            return [unknown(f"{about}: the site has {'more than one text' if held else 'only words that start later'} for this day. Read {self.link}", title=text.title, page=text.page)]
        first, _, _, text, acts, begins = held[0]
        if first and acts:  # the mark gives the day on which its last act started
            acts = [*acts[:-1], replace(acts[-1], starts=first)]
        return [prove(self, day, text, acts, begins=begins)]

    def stale(self, day: str) -> str:
        return f"the site says that its code has the acts enacted up to {_law._iso_date(self.worked)}: a later act can be missing" if self.worked and day > self.worked else ""

    def act_text(self, change: Change) -> str | None:
        """The words of an act without those struck in it, a line for each paragraph."""
        page = fetch(self.state, change.text, ttl_s=KEPT_S)
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        volume, number = change.key.split("-")[2:]
        words = flat(" ".join(root.itertext())) if root is not None else ""
        if not re.search(rf"VOLUME {volume}\b.{{0,40}}CHAPTER {number}\b", words, re.I):
            if root is not None and "Session" in words and not re.search(r"VOLUME \d+", words):
                return None
            self.broken(page, "another act")
        for struck in root.xpath("//*[contains(@style, 'line-through')] | //s | //strike | //del"):
            struck.drop_tree()
        lines = [line for p in root.xpath("//div[contains(@class, 'sfContentBlock')]//p") if (line := flat(p.text_content()))]
        signed = [line for line in lines if _SIGNED.match(line)]
        return "\n".join([*signed, *(line for line in lines if line not in signed)])  # so that the day does not end the last rule

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """The site has no search of its own, so this goes by the names of titles, chapters and sections."""
        words = [w.strip('",.§') for w in query.split()]
        law = Section(state, "1", "101")
        root, page = law._page(SITE)
        titles = Section._links(root, page, r"title(\d+)/index\.html$")
        title = next((t for t in titles for w in words if t[0] == w), None) or max(titles, key=lambda t: fits(words, t[2]), default=None)
        if title is None or title[0] not in words and not fits(words, title[2]):
            die(f"name the title of the code first, as in `fazan search --in us-de 25 landlord obligations`. The titles: {'; '.join(t[2] for t in titles)}", EXIT_USAGE if titles else EXIT_UPSTREAM, tool=TOOL)
        words = [w for w in words if w != title[0]]
        root, page = law._page(title[1])
        chapters = sorted(Section._links(root, page, r"/c(\d+[a-z]?)/index\.html$"), key=lambda c: -fits(words, c[2]))
        rows: list[tuple[int, dict[str, str]]] = []
        for _, address, name in chapters[:2]:
            root, page = law._page(address)
            for head in root.xpath("//div[@class='SectionHead'][@id]"):
                number, told = head.get("id").upper(), re.sub(r"^§\s*\S+\s*", "", flat(head.text_content())).rstrip(".")
                if (fit := fits(words, told) * 2 + fits(words, name)) and re.fullmatch(state.section, number):
                    rows.append((-fit, {"id": f"{state.code}/{title[0]}/{number}", "title": f"{title[0]} Del. C. § {number}: {told} ({name})", "citation_url": page.url}))
        if not rows and chapters:
            die(f"no section with {query!r} in the names of the two nearest chapters of {title[2]}. The chapters: {'; '.join(c[2] for c in chapters)}", EXIT_NOT_FOUND, tool=TOOL)
        return list({r["id"]: r for _, r in sorted(rows, key=lambda r: r[0])}.values())
