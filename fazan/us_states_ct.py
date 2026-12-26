"""Connecticut: the General Statutes revised to 1 January of each odd year since 2019, and the supplements of the even years.

A supplement holds only the sections that changed: a section that it does not list reads as in the revision before. A text that starts
later stands behind the other under "On and after ...". The history under a section names the acts, with their day when it is not
1 October; each section of an act tells its own day. The search of the legislature already holds the statutes of next year and says
whether an act of this year stands in the history of a section, but its texts open only within a session of a browser.
"""
from __future__ import annotations

from functools import cached_property
import re
from typing import Any
from urllib.parse import quote, urlencode

from fazan import _law
from fazan._http import EXIT_UPSTREAM, die
from fazan.us_states import _DOUBTED, TOOL, Change, Page, fetch, flat, sections_of
from fazan.us_states_editions import Edition, Start, Text, Yearly, layout, one_day
from fazan.us_states_table import State

SITE = "https://www.cga.ct.gov"
SEARCH = "https://search.cga.state.ct.us/r/statute/dtsearch.asp"
_NUMBER = r"\d{1,2}[a-z]?-\d+[a-z]*(?:-\d+[a-z]*)?"
_DATE = r"[A-Z][a-z]+ \d{1,2}, \d{4}"
_ACT = re.compile(r"(?P<session>(?:[A-Z][a-z]+\.? )?(?:\d+ )?Sp\. Sess\. )?(?P<kind>[PS]\.A\. )?(?P<number>\d\d-\d+)(?=[,;.)]|$)(?:, S(?:ec)?s?\. (?P<sections>[\d, –-]+))?")
_LATER = re.compile(rf"\*?\s*\(?Note: On and after ({_DATE}), (?:this section|section \S+),? .*?\bis to read as follows:$")
_ENDS = re.compile(rf"\*?\s*\(?Note: .*\bis repealed,? effective ({_DATE})\.?\)?$")
_GONE = re.compile(r"Sections? .{0,300}?\b(?:is|are) (?:repealed|obsolete|reserved)\b|(?:Transferred|Obsolete|Repealed)\b")
_EFFECTIVE = re.compile(r"\(Effective\s+[^()]*(?:\([^()]*\)[^()]*)*\)")
_NOTES = ("history", "cross-ref", "front-note", "annotation")


def _place(number: str) -> tuple[Any, ...]:
    """The order of numbers: 31-11k, 31-11l, 31-11uu, 31-12."""
    title, *rest = number.split("-")
    return title, *((int(m[1]), len(m[2]), m[2]) for m in (re.fullmatch(r"(\d+)([a-z]*)", x) for x in rest))


def _lists(words: str, section: str) -> bool:
    """Whether "Secs. 31-58 to 31-76o, 31-900" names a section."""
    spans = re.findall(rf"({_NUMBER})(?:\s+to\s+({_NUMBER}))?", words)
    return any(_place(first) <= _place(section) <= _place(last or first) for first, last in spans if first.split("-")[0] == section.split("-")[0])


def _words(e: Any) -> str:
    """The words of an element, with a mark for a picture."""
    out = e.text or ""
    for child in e:
        out += " [IMAGE: see the page] " if child.tag == "img" else " " if child.tag == "br" else _words(child) if isinstance(child.tag, str) else ""
        out += child.tail or ""
    return out


def acts_in(source: str) -> dict[str, tuple[str, ...]]:
    """"(1949 Rev., S. 3786; P.A. 13-25, S. 3; 13-117, S. 1.)" -> {"P.A. 13-25": ("3",), "P.A. 13-117": ("1",)}."""
    out: dict[str, tuple[str, ...]] = {}
    kind = session = ""
    for part in re.split(r";\s*", source.strip("()")):
        m = _ACT.match(part)
        if not m:
            kind = session = ""
            continue
        if m["kind"]:
            kind, session = m["kind"], m["session"] or ""
        if kind:
            key = f"{session}{kind}{m['number']}"
            out[key] = (*out.get(key, ()), *re.findall(r"\d+", m["sections"] or ""))
    return out


class Section(Yearly):
    chapter_page = ""
    changed_since = False  # after the newest edition: then no words are shown for its later days, and nothing is stale

    @property
    def law(self) -> str:
        return "General Statutes"

    @property
    def link(self) -> str:
        year = self.newest - (self.newest + 1) % 2
        return f"{SITE}/{year}/pub/{self.chapter_page}#sec_{self.section}" if self.chapter_page else f"{SITE}/{year}/pub/{_title(self.act)}"

    @cached_property
    def newest(self) -> int:
        year = int(_law._today8()[:4])
        for y in (year, year - 1):
            page = fetch(self.state, f"{_folder(y)}/titles.htm")
            if page.status == 200:
                if f"evised to January 1, {y}" not in flat(self._root(page).text_content()):
                    self.unread(page, f"no list of the titles of {y}")
                return y
            if page.status != 404:
                break
        self.unread(page, "no list of titles")
        return 0

    def _root(self, page: Page) -> Any:
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        if root is None:
            self.unread(page, "no usable page")
        return root

    def edition(self, year: int) -> Edition | None:
        page = fetch(self.state, f"{_folder(year)}/{_title(self.act)}")
        listed: list[str] = []
        if page.status != 404:
            root = self._root(page)
            rows = [r for r in root.xpath("//tr[.//a[contains(@class, 'toc_ch_link')]]")]
            if not rows:
                self.unread(page, "no list of chapters")
            listed = [r.xpath(".//a[contains(@class, 'toc_ch_link')]/@href")[0] for r in rows if _lists(_words(r), self.section)]
        elif year % 2:
            known = self._root(fetch(self.state, f"{_folder(year)}/titles.htm"))
            if known.xpath(f"//a[@href='{_title(self.act)}']"):
                self.unread(page, "no list of chapters")
            return None
        for file in dict.fromkeys(listed):
            if not re.fullmatch(r"[\w.-]+\.htm", file):
                self.unread(page, "an address of a chapter that is not known here")
            chapter = fetch(self.state, f"{_folder(year)}/{file}")
            if found := self._found(year, chapter):
                if year % 2:
                    self.chapter_page = file
                return found
        if year % 2:
            return None
        if listed:
            self.unread(page, "a list with the section, but no text of it,")
        before = self._held(year - 1)  # not in the supplement: unchanged
        return Edition(year, before.texts, before.acts, before.page) if before else None

    def _found(self, year: int, page: Page) -> Edition | None:
        root = self._root(page)
        heads = root.xpath("//p[span[contains(@class, 'catchln')][@id]]")
        if not heads:
            self.unread(page, "a chapter without sections")
        for head in heads:
            span = head.xpath("./span[contains(@class, 'catchln')]")[0]
            named = re.findall(_NUMBER, span.get("id"))
            if self.section in named or "_to_" in span.get("id") and len(named) == 2 and _lists(" to ".join(named), self.section):
                texts, acts = self._texts(head, flat(_words(span)), page)
                return Edition(year, tuple(texts), acts, page) if texts else None
        return None

    def _texts(self, head: Any, named: str, page: Page) -> tuple[list[Text], dict[str, tuple[str, ...]]]:
        title = re.sub(rf"^Secs?\. .*?{_NUMBER}\.(?:\s*\(Formerly [^)]*\)\.)?\s*(?=\S|$)", "", named).strip(" .*")
        first = flat(_words(head))[len(named) :].strip(" *")
        blocks: list[tuple[str, str]] = [("", first)] if first else []
        for e in head.itersiblings():
            kind = e.get("class") or "" if isinstance(e.tag, str) else ""
            if e.tag == "table" and "nav_tbl" in kind or e.tag in ("h1", "h2", "h3", "h4") or e.xpath("./span[contains(@class, 'catchln')][@id]"):
                break
            if e.tag == "table" or e.xpath(".//table"):
                blocks += [(kind, " | ".join(flat(_words(c)) for c in row.xpath("./td|./th"))) for row in e.xpath(".//tr")]
            elif isinstance(e.tag, str):
                blocks.append((kind, flat(_words(e))))
        parts: list[dict[str, Any]] = [{"since": "", "until": "", "lines": [], "notes": []}]
        acts: dict[str, tuple[str, ...]] = {}
        closed = False  # behind the source of a text only notes stand
        for kind, words in blocks:
            now = parts[-1]
            if not words:
                continue
            if later := _LATER.match(words):
                now["until"] = one_day(later[1])
                parts.append({"since": now["until"], "until": "", "lines": [], "notes": [words]})
                closed = False
            elif ends := _ENDS.match(words):
                now["until"] = one_day(ends[1])
                now["notes"].append(words)
                parts.append({"since": now["until"], "until": "", "lines": [words], "notes": []})
                closed = True
            elif kind.startswith("source"):
                now["notes"].append(words)
                for key, sections in acts_in(words).items():
                    acts[key] = tuple(dict.fromkeys((*acts.get(key, ()), *sections)))
                closed = True
            elif kind.startswith(_NOTES):
                if not kind.startswith("annotation") or _DOUBTED.search(words):
                    now["notes"].append(words)
            elif re.match(r"\*?\s*\(?Note:", words) and re.search(r"\b[Oo]n and after\b|\beffective\b|\brepealed\b", words):
                self.unread(page, f"a note that is not known here, {words[:200]!r},")
            else:
                now["notes" if closed else "lines"].append(words)
        texts = []
        for part in parts:
            lines = part["lines"]
            if part["since"] and lines and not part["lines"][0].startswith(("Note", "*Note")):
                opened = re.sub(rf"^[“\"]?Sec\. {re.escape(self.section)}\.\s*", "", lines[0])
                opened = opened[len(title) :].lstrip(" .") if opened.startswith(title) else opened
                lines = [opened, *lines[1:]]
                lines[-1] = re.sub(r"[”\"]$", "", lines[-1]) if lines[-1].count("”") > lines[-1].count("“") else lines[-1]
                lines = [x for x in lines if x]
            whole = " ".join(lines)
            if re.fullmatch(r"Reserved for future use\.?", whole):
                continue
            gone = whole if len(whole) < 600 and (_GONE.match(whole) or _ENDS.match(whole)) else ""
            if not lines:
                self.unread(page, "a section without its words")
            texts.append(Text(title, () if gone else tuple(lines), tuple(part["notes"]), part["since"], part["until"], f"the edition says {gone!r}" if gone else ""))
        return texts, acts

    # -- the acts

    def change(self, key: str) -> Change:
        year, number = re.search(r"(\d\d)-(\d+)$", key).groups()
        year = f"{'19' if int(year) > 50 else '20'}{year}"
        kind = "Special Act" if "S.A." in key else "Public Act"
        page = f"{SITE}/asp/cgabillstatus/cgabillstatus.asp?{urlencode({'selBillType': kind, 'which_year': year, 'bill_num': number})}"
        plain = key.startswith("P.A.")  # an act of a special session has a number of its own that this address does not know
        return Change(key, key.replace(" ", ""), year, "", page if plain else f"{SITE}/asp/CGATodayFileCopies/CGAAllPA.asp", page if plain and year >= "2010" else "")

    def _act(self, c: Change) -> dict[str, str] | None:
        """The sections of an act: its page names the file."""
        page = fetch(self.state, c.text)
        if page.status == 404:
            return None
        if page.status != 200 or b"cgabillstatus" not in page.body.lower():
            self.unread(page, "no page of this act")
        number = c.name.rpartition("-")[2]
        file = re.search(rf"{c.made}PA-{number:0>5}-R\w+-\w+-PA(?=\.)", page.body.decode("utf-8", "replace"))
        if not file:
            return None
        act = fetch(self.state, f"{SITE}/{c.made}/ACT/pa/pdf/{file[0]}.pdf")
        text = layout(act.body) if act.status == 200 else ""
        if not re.search(rf"Public Act No\. {re.escape(c.name.removeprefix('P.A. '))}\b", text):
            if act.status == 404 or act.body.startswith(b"%PDF"):
                return None
            self.unread(act, "no text of this act")
        text = re.sub(r"^\s*(?:(?:Substitute )?(?:House|Senate) Bill No\. \d+|Public Act No\. \S+\s+\d+ of \d+)\s*$", "", text, flags=re.M)
        return dict(sections_of(re.sub(r"^(\s*)Sec\. (\d+)\.", r"\1Section \2.", text, flags=re.M)))

    def _mine(self, act: dict[str, str], e: Edition | None, key: str) -> dict[str, str]:
        numbers = e.acts.get(key, ()) if e else ()
        named = re.compile(rf"(?<![\w-]){re.escape(self.section)}(?![\w-])")
        return {n: words for n, words in act.items() if (not numbers or n in numbers) and named.search(words[:3000])}

    def start(self, key: str, e: Edition) -> Start:
        for t in e.texts:
            if t.gone and list(e.acts)[-1:] == [key] and (day := one_day(" ".join(re.findall(rf"effective ({_DATE})", t.gone)))):
                return Start(day, day)
        history = next((n for t in e.texts for n in t.notes if n.startswith("History:") and key in n), "")
        told = re.search(rf"{re.escape(key)}(?!\d)(.*?)(?=; (?:[A-Z][a-z]+\.? )?(?:\d+ )?(?:Sp\. Sess\. )?[PS]\.A\. |$)", history)
        days = set(re.findall(rf"\beffective ({_DATE})", told[1])) if told else set()
        if len(days) == 1:
            day = one_day(days.pop())
            return Start(day, day)
        c = self.change(key)
        act = self._act(c) if c.text and not days else None
        clauses = [m[0] if (m := _EFFECTIVE.search(words)) else "" for words in self._mine(act, e, key).values()] if act else []
        starts = {one_day(m[1]) if (m := re.match(rf"\(Effective ({_DATE})\b", x)) else "" for x in clauses}
        if len(starts) == 1 and "" not in starts:
            day = starts.pop()
            return Start(day, day)
        return Start("", "", (f"it says {' / '.join(filter(None, clauses))[:300]!r}" if any(clauses) else "neither the history nor the act could be read for one day") + f", see {c.page}")

    def act_text(self, change: Change) -> str | None:
        """The start of each section that changed this one, which can also say whom it covers, and the sections that are not themselves law of the code."""
        act = self._act(change)
        if act is None:
            return None
        held = next((e for y, e in sorted(self.__dict__.get("_editions", {}).items()) if e and change.name in e.acts), None)
        mine = self._mine(act, held, change.name)
        out = []
        for n, words in act.items():
            if n in mine and (m := _EFFECTIVE.search(words)):
                out.append(f"Section {n}. {m[0]}")
            elif n not in mine and not words.startswith("(NEW)") and (self.section in words or re.search(r"\bthis act\b", words)):
                out.append(f"Section {n}. {words}")
        return "\n".join(out)

    # -- after the newest edition

    def _indexed(self, request: str) -> list[dict[str, str]]:
        asked = {"posted": "posted", "name": "", "requestopt": "phrase", "sort": "name", "sortorder": "ascend", "db": "SURL", "number": self.section, "request": request}
        return [r for r in _results(self.state, asked) if r["number"] == self.section]

    def after_newest(self, e: Edition | None, day: str) -> str:
        about = f"{self.label}, {_law._iso_date(day)}"
        if int(day[:4]) > self.newest:
            return super().after_newest(e, day)
        there = self._indexed("")
        if not there and e is None:
            return ""
        if not there or int(there[0]["year"]) <= self.newest:
            return f"{about}: the statutes after {_law._iso_date(self._stands(self.newest))} are not out, and the search of the legislature does not tell whether an act changed the section since. Look at {self.link}"
        if e is None or self._indexed(f"P.A. {self.newest % 100:02}"):
            self.changed_since = True
            return f"{about}: an act of {self.newest} changed the section, and its new words are not published yet by date. Look for the section and its source at {SEARCH.replace('dtsearch.asp', 'dtsearch_form.asp')}"
        return ""

    def stale(self, day: str) -> str:
        if day <= self._stands(self.newest) or self.changed_since:
            return ""
        return f"the newest edition gives the law of {_law._iso_date(self._stands(self.newest))}. The search of the legislature names no act of {self.newest} for {self.label}, but the words of today were not compared. Look at {SEARCH.replace('dtsearch.asp', 'dtsearch_form.asp')}"

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """Sections with the phrase, else with all the words, in their text."""
        for how in ("phrase", "all"):
            rows = _results(state, {"posted": "posted", "name": "", "number": "", "requestopt": how, "sort": "hits", "sortorder": "descend", "db": "SURK", "request": query})
            found = [{"id": f"{state.code}/{r['number']}", "title": f"Conn. Gen. Stat. {r['title'].rstrip('.')}", "citation_url": f"{SITE}/current/pub/{_title(r['number'].split('-')[0])}"} for r in rows if re.fullmatch(state.section, r["number"])]
            if found:
                return found
        return []


def _folder(year: int) -> str:
    return f"{SITE}/{year}/{'pub' if year % 2 else 'sup'}"


def _title(act: str) -> str:
    number, letter = re.fullmatch(r"(\d+)([a-z]?)", act).groups()
    return f"title_{number:0>2}{letter}.htm"


def _results(state: State, asked: dict[str, str]) -> list[dict[str, str]]:
    """The first page of the search of the legislature."""
    page = fetch(state, f"{SEARCH}?{urlencode(asked, quote_via=quote)}")
    root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
    if root is None or "document(s) retrieved" not in root.text_content():
        die(f"the search of the Connecticut General Assembly gave no usable answer for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    out = []
    for row in root.xpath("//tr[td]"):
        cells = [flat(c.text_content()) for c in row.xpath("./td")]
        if len(cells) == 8 and re.fullmatch(r"\d{4}", cells[2]):
            out.append({"year": cells[2], "number": cells[4], "title": cells[6]})
    return out
