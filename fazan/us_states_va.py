"""Virginia: the Code of Virginia as it reads today, from the web service of its Division of Legislative Automated Systems.

The history under a section gives acts by year and chapter, without days. § 1-214 of the code starts an act of a regular session on
1 July unless the act names a later day, so the act is read for its start. The acts up to 2024 can be read, the later ones only by
a person: the days after such a change stay unproven for three years, today apart. A version that starts later stands
beside the one of today, with its day in the title.
"""
from __future__ import annotations

from dataclasses import replace
import json
import re
from typing import Any
from urllib.parse import quote

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_notes import KEPT_S, Text, dated, prove, to_date
from fazan.us_states_table import State

API = "https://law.lis.virginia.gov/api/"
PAGE = "https://law.lis.virginia.gov/vacode/"
ACTS = "https://legacylis.virginia.gov/cgi-bin/legp604.exe?"
MAX_DATED = 8  # acts read for their start
_LINK = r"(?:⟦[^⟧]*⟧)?"
_ACT = re.compile(rf"\b(?P<year>\d{{4}})(?:, (?P<special>(?:Sp|Ex)\. ?Sess\.(?:,? ?[IVX]+)?))?, cc?\. ?(?P<numbers>\d+{_LINK}(?:(?:, and |, | and )\d+{_LINK}(?!\d*, cc?\.))*)")
_D = r"[A-Z][a-z]+ \d{1,2}, \d{4}"
_SPAN = re.compile(rf"\((?:Effective (?P<first>{_D})(?: until (?P<end>{_D}))?|(?:Effective until|Expires|Repealed effective) (?P<last>{_D}))\)\s*")
_HISTORY = re.compile(r"(?:Code \d{4}|\d{4}, |Repealed\b)")
_CLAUSE = re.compile(r"^\s*(\d+)\.\s+(?=That\b)", re.M)
_WHEN = re.compile(r"\beffective\b(?! dates?\b)|\bin force\b|\btakes? effect\b|\bbecome law\b|\breenacted\b", re.I)
_WHOLE = re.compile(rf"That (?:the provisions of )?this act (?:shall|is to) (?:become effective|take effect)(?: beginning)? (?:on|beginning) (?P<day>{_D})\.?")


def start_of(text: str, special: bool = False) -> str:
    """The day an act starts, "" when it is not plain. Its lines are those of `Section.act_text`.

    Without a clause an act of a special session starts some months after its end, which the act does not tell: "?"."""
    named = re.search(r"\[(?:Approved|Became law[^\]]*?) ([A-Z][a-z]+ \d{1,2}, \d{4})\]|^\s*(?:Approved|Became law\D*) ([A-Z][a-z]+ \d{1,2}, \d{4})", text, re.M)
    clauses = [flat(c) for c in re.split(r"^Section \d+\. ", text, flags=re.M)[1:]]
    if not named or not clauses:
        return ""
    signed = us_dates(named[0])[0]
    says = [c for n, c in enumerate(clauses) if n and _WHEN.search(c)]
    if not says and special:
        return "?"
    if not says:
        return f"{signed[:4]}0701" if signed[4:] < "0701" else ""
    if len(says) == 1 and re.fullmatch(r"That an emergency exists and this act is in force from its passage\.?", says[0]):
        return signed
    whole = _WHOLE.fullmatch(says[0]) if len(says) == 1 else None
    return us_dates(whole["day"])[0] if whole else ""


def changes(history: str) -> list[Change]:
    """The acts of a history in which the address of an act stands behind its number, as in 2023, c. 450⟦https://...⟧."""
    out = []
    for m in _ACT.finditer(history):
        special = flat(m["special"] or "")
        for number, link in re.findall(r"(\d+)(?:⟦([^⟧]*)⟧)?", m["numbers"]):
            old = re.search(r"legp604\.exe\?(\w+\+ful\+CHAP\d+)$", link)
            text = f"{ACTS}{old[1]}" if old else ""
            name = f"{m['year']} Acts of Assembly, {special + ', ' if special else ''}c. {number}"
            key = "-".join(["acts", m["year"], *([re.sub(r"\W+", "", special).lower()] if special else []), number])
            out.append(Change(key=key, name=name, made=m["year"], starts="", page=text or link, text=text))
    return out


class Section(Reader):
    @property
    def link(self) -> str:
        return f"{PAGE}{self.section}/"

    def missing(self) -> None:
        die(f"the Code of Virginia has no § {self.section} today. A section that was moved to another number or repealed long ago is not shown either: look at {self.link}", EXIT_NOT_FOUND, tool=TOOL)

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        page = fetch(self.state, f"{API}CoVSectionsGetSectionDetailsJson/{quote(self.section)}")
        rows = _json(self, page).get("ChapterList")
        if rows == []:
            self.missing()
        if not rows or any(r.get("SectionNumber") != self.section or not r.get("Body") for r in rows):
            self.broken(page, "another section or no text")
        found = [self._version(r, page) for r in rows]
        starts = self._starts([c for _, _, _, cs, _ in found for c in cs], days)
        # A special session is over when the next regular one begins, in January, and § 1-214 starts its acts on the first day of the fourth month after.
        sure = {k: f"{int(k.split('-')[1]) + 1}0501" for k, s in starts.items() if s == "?"}
        return {d: self._on(d, [(first, end, text, dated(cs, {k: s for k, s in starts.items() if s != "?"}), begins) for first, end, text, cs, begins in found], sure) for d in days}

    def _version(self, row: dict[str, Any], page: Page) -> tuple[str, str, Text, list[Change], bool]:
        """(its first day, the day it is over, the text, its acts, whether the first act brought it in). "?" for a day that is not told."""
        title, first, end = flat(row["SectionTitle"] or ""), "", ""
        while m := _SPAN.match(title):
            first = us_dates(m["first"])[0] if m["first"] else first
            end = us_dates(m["end"] or m["last"])[0] if m["end"] or m["last"] else end
            title = title[m.end() :]
        if re.match(r"\([^)]*(?:effective|expir|conting|repeal|delayed|until)", title, re.I):
            first = "?"
        root = _law._html_doc(row["Body"].encode(), {})
        if root is None:
            self.broken(page, "no text")
        lines: list[str] = []
        notes: list[str] = []
        history = ""
        for e in root.iter("p", "tr", "li", "img", "pre"):
            if e.tag != "tr" and any(up.tag == "tr" for up in e.iterancestors()):
                continue
            words = "[IMAGE: see the page]" if e.tag == "img" else " | ".join(flat(c.text_content()) for c in e.iter("td", "th")) if e.tag == "tr" else flat(e.text_content())
            if not words:
                continue
            if e.get("class") == "sidenote":
                notes.append(words)
                continue
            lines.append(words)
            for a in e.iter("a"):
                a.tail = f"⟦{a.get('href')}⟧{a.tail or ''}"
            history = flat(e.text_content()).replace(" ⟦", "⟦")
        if lines and _HISTORY.match(lines[-1]) and _ACT.search(history):
            notes.insert(0, lines.pop())
        else:
            history = ""
        gone = not lines or bool(re.match(r"\[?(?:Repealed|Reserved|Expired|Not set out)\b", title, re.I))
        begins = bool(re.match(r"\d{4}, ", history)) and not gone
        acts = changes(history)
        if gone and (told := re.search(rf"\beffective ({_D})", history)):
            acts = [replace(c, starts=us_dates(told[1])[0]) for c in acts]
        return first, end, Text(title, tuple(lines), tuple(notes), page, gone, True), acts, begins

    def _starts(self, acts: list[Change], days: list[str]) -> dict[str, str]:
        """Act -> the day of its start, for the days before today. One act that cannot be read leaves a day open, so then none is read for it."""
        out: dict[str, str] = {}
        by_year = sorted({c.key: c for c in acts}.values(), key=lambda c: c.made)
        for day in days:
            needed = to_date(by_year, day) if day != _law._today8() else []
            if len(needed) > MAX_DATED or not all(c.text for c in needed):
                continue
            for c in needed:
                if c.key not in out:
                    out[c.key] = start_of(self.act_text(c) or "", "Sess" in c.name)
        return out

    def _on(self, day: str, found: list[tuple[str, str, Text, list[Change], bool]], sure: dict[str, str]) -> list[Wording]:
        about = f"{self.label}, {_law._iso_date(day)}"
        if open_ones := [t for first, _, t, _, _ in found if first == "?"]:
            return [unknown(f"{about}: the title of the section speaks of a start or an end that depends on something else: {open_ones[0].title!r}. Read {self.link}", title=open_ones[0].title, page=open_ones[0].page)]
        held = [f for f in found if (not f[0] or f[0] <= day) and (not f[1] or day < f[1])]
        if not held:
            first, end, text, acts, begins = found[0]
            if all(f[1] and f[1] <= day for f in found):
                return [absent("not_in_force", f"its title says that it was over on {max(f[1] for f in found)}", title=text.title, page=text.page)]
            if len(found) == 1 and begins and len({c.made for c in acts}) == 1:
                return [absent("not_yet_in_force", f"it starts on {first}", title=text.title, page=text.page)]
            return [unknown(f"{about}: the site has only words that start later, on {first}. Look at {self.link}", title=text.title, page=text.page)]
        if len(held) > 1:
            return [unknown(f"{about}: the site has more than one text for this day and does not say which one holds. Look at {self.link}", page=held[0][2].page)]
        first, _, text, acts, begins = held[0]
        if first:  # the title gives the day: its last acts started then
            acts = [c if c.made != acts[-1].made else replace(c, starts=first) for c in acts]
        told = () if day == _law._today8() else ("the site of Virginia warns that its history can leave out acts whose words have expired. A change for a limited time would then not show for a day in the past",)
        return [prove(self, day, text, acts, begins=begins, sure=sure, told=told)]

    def stale(self, day: str) -> str:
        year = _law._today8()[:4]
        return f"the session of {year} is not worked in for sure before 1 July: an act in force from its passage can be missing" if day == _law._today8() and f"{year}0101" <= day < f"{year}0701" else ""

    def act_text(self, change: Change) -> str | None:
        """The numbered clauses of an act as "Section 2. That ...", which is the form that `rules_of` reads, below its day of approval."""
        page = fetch(self.state, change.text, ttl_s=KEPT_S)
        if page.status == 404:
            return None
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        words = root.text_content().replace("\xa0", " ").replace("\r", "") if root is not None else ""
        # The lines of the page are broken in the middle of sentences, and a line of the code can begin with a number too.
        found, last = [], 0
        for m in _CLAUSE.finditer(words):
            if int(m[1]) == last + 1:
                found.append(m)
                last += 1
        if not found:
            if root is not None and page.status == 200 and "Virginia" not in words:
                return None
            self.broken(page, "no act")
        ends = [*(m.start() for m in found[1:]), len(words)]
        return "\n".join([flat(words[: found[0].start()]).replace("Approved", "\nApproved").replace("Became law", "\nBecame law"), *(f"Section {m[1]}. {flat(words[m.end() : end])}" for m, end in zip(found, ends))])

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """The search of the site is a program of its own, so this goes by the names of titles, chapters and sections."""
        titles = _json(state, page := fetch(state, f"{API}CoVTitlesGetListOfJson"))
        if not isinstance(titles, list) or not titles:
            _failed(state, page)
        words = [w.strip('",.§') for w in query.split()]
        title = next((t for t in titles for w in words if t["TitleNumber"].lower() == w.lower()), None)
        if title is None:
            ranked = sorted(titles, key=lambda t: -_fits(words, t["TitleName"]))
            if not _fits(words, ranked[0]["TitleName"]):
                named = "; ".join(f"{t['TitleNumber']} {t['TitleName']}" for t in titles)
                die(f"name the title of the code first, as in `fazan search --in us-va 55.1 rental agreement`. The titles: {named}", EXIT_USAGE, tool=TOOL)
            title = ranked[0]
        else:
            words = [w for w in words if w.lower() != title["TitleNumber"].lower()]
        number = title["TitleNumber"]
        chapters = _json(state, page := fetch(state, f"{API}CoVChaptersGetListOfJson/{quote(number)}")).get("ChapterList")
        if not chapters:
            _failed(state, page)
        best = sorted(chapters, key=lambda c: -_fits(words, c["ChapterName"]))[:2]
        rows: dict[str, tuple[int, str]] = {}
        for c in best:
            of_chapter = _fits(words, c["ChapterName"])
            if not of_chapter:
                continue
            held = _json(state, fetch(state, f"{API}CoVSectionsGetListOfJson/{quote(number)}/{quote(c['ChapterNum'])}"))
            for s in (s for a in held.get("ArticleList") or [] for p in a["SubPartList"] for s in p["SectionList"]):
                rows.setdefault(s["SectionNumber"], (_fits(words, s["SectionTitle"]), f"Va. Code § {s['SectionNumber']}: {_SPAN.sub('', s['SectionTitle'])} ({c['ChapterName']})"))
        return [
            {"id": f"{state.code}/{n}", "title": told, "citation_url": f"{PAGE}{n}/"}
            for n, (_, told) in sorted(rows.items(), key=lambda r: -r[1][0]) if re.fullmatch(state.section, n)
        ]


def _fits(words: list[str], name: str) -> int:
    held = {w[:6] for w in re.findall(r"[a-z]{3,}", name.lower())}
    return len({w.lower()[:6] for w in words if len(w) > 2 and w.lower() not in ("and", "the", "for")} & held)


def _failed(state: State, page: Page) -> None:
    die(f"the site of {state.name} gave no usable answer for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)


def _json(asked: State | Reader, page: Page) -> Any:
    try:
        if page.status == 200:
            return json.loads(page.body)
    except ValueError:
        pass
    _failed(asked if isinstance(asked, State) else asked.state, page)
