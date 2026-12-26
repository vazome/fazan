"""South Carolina: the code of laws as it reads today, a page for each chapter, with a history that gives most acts their first day.

Today's words are proven back to the last change. A text that starts or ends on a later day stands beside the other one with a
line on it. Acts since about 2018 carry the number of their bill in the history, and by it the act is read for its own rules.
"""
from __future__ import annotations

from html import unescape
import re
from urllib.parse import quote, urlencode

from fazan import _law
from fazan._http import EXIT_UPSTREAM, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_notes import KEPT_S, Text, prove
from fazan.us_states_table import State

CHAPTERS = 3  # opened for one search
SITE = "https://www.scstatehouse.gov/"
_DAY = r"[A-Z][a-z]+ \d{1,2}, \d{4}"
_ACT = re.compile(r"\b(?P<year>\d{4}) Act No\. ?(?P<number>\d+)(?: \((?P<bill>[HS]\. ?\d+)[^)]*\))?(?P<rest>[^;]*)")
_EFF = re.compile(rf"\beff(?:ective|\.)? (?:upon approval \([^)]*?\bon )?(?P<day>{_DAY})")
_SECTION = re.compile(r"<span[^>]*bold[^>]*>\s*SECTION\s+([\w.-]+?)\.\s*</span>")
_SPAN = re.compile(rf"Section effective (?P<until>until )?(?P<day>{_DAY})\.(?:\s*See,? also,? .*)?", re.I)
_PARTIAL = re.compile(r"\beffective (?:until|from|[A-Z][a-z]+ \d)|\bText of\b", re.I)
_GONE = re.compile(r"^(?:Repealed|Reserved|Omitted|Expired|Transferred|Redesignated)\b", re.I)


def changes(history: str) -> list[Change]:
    """The acts in a history such as "1986 Act No. 380, SECTION 1, eff April 21, 1986; ..."."""
    out = []
    for m in _ACT.finditer(history):
        year = int(m["year"])
        days = [us_dates(d)[0] for d in _EFF.findall(m["rest"])]
        whole = days and len(days) == len(re.findall(r"\beff\b", m["rest"]))
        page = ""
        if m["bill"]:
            first = year - 1 + year % 2  # a session has two years and begins in the odd one
            page = f"{SITE}sess{126 + (first - 2025) // 2}_{first}-{first + 1}/bills/{re.sub(r'\D', '', m['bill'])}.htm"
        out.append(Change(f"Act {m['number']} of {year}", f"act-{m['number']}-of-{year}", m["year"], max(days) if whole else "", page, page))
    return out


class Section(Reader):
    through = ""  # the year of the last session that the code has

    @property
    def link(self) -> str:
        title, chapter, _ = self.section.split("-", 2)
        letter = chapter.lstrip("0123456789")
        return f"{SITE}code/t{int(title):02d}c{int(chapter.removesuffix(letter)):03d}{letter}.php"

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        front = fetch(self.state, f"{SITE}code/statmast.php")
        told = re.search(r"current through the (\d{4}) (?:Regular )?Session", flat(re.sub(r"<[^>]+>", " ", front.body.decode("utf-8", "replace"))))
        if front.status != 200 or told is None:
            self.broken(front, "no word on how far the code is updated")
        self.through = told[1]
        page = fetch(self.state, self.link)
        if page.status == 404:
            self.missing()
        body = page.body.decode("utf-8", "replace")
        found = list(_SECTION.finditer(body))
        if page.status != 200 or not found:
            self.broken(page, "no sections")
        ends = [*(m.start() for m in found[1:]), next((i for mark in ('<div id="footer', "South Carolina Legislative Services Agency") if (i := body.find(mark, found[-1].end())) > 0), len(body))]
        mine = [self._version(body[m.end() : end], page) for m, end in zip(found, ends) if m[1].upper() == self.section]
        if not mine:
            self.missing()
        return {d: self._on(d, mine) for d in days}

    def _version(self, part: str, page: Page) -> tuple[str, str, str, Text, list[Change], bool]:
        """(its first day, the day it is over, a mark that speaks of a part of it, the text, its acts, whether the first brought it in)."""
        lines = []
        for line in re.split(r"(?:<br\s*/?>\s*)+|</tr>", part):
            root = _law._html_doc(re.sub(r"</t[dh]>", " | ", f"<div>{line}</div>").encode(), {})
            for heading in root.xpath("//div[contains(@style, 'center')]") if root is not None else ():
                heading.drop_tree()  # the name of the next article
            if root is not None and (words := flat(root.text_content()).strip("| ")):
                lines.append(words)
        title, lines = (lines[0] if lines else "").rstrip("."), lines[1:]
        first = end = partial = ""
        while lines and len(lines[0]) < 300 and (_SPAN.fullmatch(lines[0]) or _PARTIAL.search(lines[0]) and re.match(r"(?:Section|Text|This section|\()", lines[0])):
            said = lines.pop(0)
            if span := _SPAN.fullmatch(said):
                first, end = ("", us_dates(span["day"])[0]) if span["until"] else (us_dates(span["day"])[0], end)
            else:
                partial = said
        partial = partial or next((x for x in lines if len(x) < 200 and re.match(r"(?:Text of )?\([A-Za-z0-9]+\)[^.]{0,60}\beffective (?:until|from|[A-Z][a-z]+ \d)", x)), "")
        at = next((n for n, line in enumerate(lines) if line.startswith("HISTORY:")), len(lines))
        words, notes = lines[:at], lines[at:]
        history = notes[0].removeprefix("HISTORY:").strip() if notes else title
        gone = bool(_GONE.match(title)) or not words
        text = Text(title, tuple(words), tuple(notes) if notes else (title,), page, gone)
        return first, end, partial, text, changes(history), bool(re.match(r"\d{4} Act No", history)) and not gone

    def _on(self, day: str, found: list[tuple[str, str, str, Text, list[Change], bool]]) -> list[Wording]:
        about = f"{self.label}, {_law._iso_date(day)}"
        held = [f for f in found if (not f[0] or f[0] <= day) and (not f[1] or day < f[1])]
        if not held:
            first, end, _, text, acts, begins = found[0]
            if first > day and begins and len(found) == 1 and len({c.made for c in acts}) == 1:
                return [absent("not_yet_in_force", f"it starts on {first}", title=text.title, page=text.page)]
            if all(f[1] and f[1] <= day for f in found):
                return [absent("not_in_force", f"the site says that it was over on {end}", title=text.title, page=text.page)]
            return [unknown(f"{about}: the site has only words that start later, on {first}. Look at {self.link}", title=text.title, page=text.page)]
        if len(held) > 1:
            return [unknown(f"{about}: the site has more than one text for this day and does not say which one holds. Look at {self.link}", page=held[0][3].page)]
        first, _, partial, text, acts, begins = held[0]
        if partial:
            return [unknown(f"{about}: the site shows a part of the section in more than one wording, by days: {partial[:200]!r}. Read {self.link}", title=text.title, notes=text.notes, changes=tuple(acts), page=text.page)]
        told = tuple(f"a note of the site speaks of the start or of older cases: {n[:400]!r}. Read it" for n in text.notes[1:] if re.search(r"\btakes? effect\b|\bappl(?:y|ies|icable) (?:only )?(?:to|for)\b|\bsavings?\b|\bretroactiv", n))
        return [prove(self, day, text, acts, begins=begins, told=told)]

    def stale(self, day: str) -> str:
        return f"the site says that its code is current through the session of {self.through}: a later act can be missing" if self.through and day >= f"{int(self.through) + 1}0101" else ""

    def act_text(self, change: Change) -> str | None:
        page = fetch(self.state, change.text, ttl_s=KEPT_S)
        if page.status == 404:
            return None
        root = _law._html_doc(re.sub(rb"<(?:br|/p|/div)\b", rb"\n\g<0>", page.body), page.headers) if page.status == 200 else None
        words = root.text_content().replace("\xa0", " ") if root is not None else ""
        if not re.search(rf"\bAct No\. {change.name.split()[1]}\b", words):
            self.broken(page, "another act")
        return re.split(r"^\s*Ratified the\b", words, flags=re.M)[0]

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """The search of the site names chapters. The first of them are opened, for the sections with the words."""
        words = query.strip('" ')
        page = fetch(state, f"{SITE}query.php?{urlencode({'op': 'codeoflawssearch', 'searchtext': words, 'conid': 0, 'start': 0, 'perpage': 20, 'category': 'CODEOFLAWS'}, quote_via=quote)}")
        body = page.body.decode("utf-8", "replace")
        if page.status != 200 or not re.search(r"\d+ match(?:es)? found|No match|no documents", body, re.I):
            die(f"the site of the South Carolina code gave no usable answer for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        found: list[tuple[int, dict[str, str]]] = []
        for key, name in list(dict(re.findall(r"[?&]key=(\d+-\d+[A-Z]?)[^>]*>([^<]+)</a>", body)).items())[:CHAPTERS]:
            law = Section(state, key.partition("-")[0], f"{key}-1")
            held = fetch(state, law.link)
            text = held.body.decode("utf-8", "replace")
            marks = list(_SECTION.finditer(text))
            if held.status != 200 or not marks:
                law.broken(held, "no sections")
            for m, end in zip(marks, [*(x.start() for x in marks[1:]), len(text)]):
                part = flat(unescape(re.sub(r"<[^>]+>", " ", text[m.end() : end]))).partition("HISTORY:")[0]
                fit = (2 if words.lower() in part.lower() else 0) + (1 if all(w.lower() in part.lower() for w in words.split()) else 0)
                if fit and re.fullmatch(state.section, m[1]) and all(r["id"] != f"{state.code}/{m[1]}" for _, r in found):
                    title = flat(unescape(re.sub(r"<[^>]+>", " ", re.split(r"<br", text[m.end() : end])[0]))).rstrip(".")
                    found.append((-fit - (3 if words.lower() in title.lower() else 0), {"id": f"{state.code}/{m[1]}", "title": f"S.C. Code § {m[1]}: {title} ({flat(name)})", "citation_url": law.link}))
        return [row for _, row in sorted(found, key=lambda f: f[0])]
