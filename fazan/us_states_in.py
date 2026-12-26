"""Indiana: the yearly editions of the Indiana Code since 2017, one PDF for each chapter.

An edition comes out when the laws of the spring session start, most of them on 1 July (Indiana Code § 1-1-3-3): so it stands for that
day. A text that starts or ends later is marked with its day, and stands beside the other. The edition does not say on which day
before 1 July a change of its year started, and the acts have no plain address: such days are told as not proven. The pages of the
site are drawn by script, and it answers 200 with an empty page for a file that is not there.
"""
from __future__ import annotations

from functools import cached_property
import json
import re

from fazan import _law
from fazan._http import EXIT_UPSTREAM, EXIT_USAGE, die
from fazan.us_states import TOOL, Change, Page, fetch, flat
from fazan.us_states_editions import Edition, Start, Text, Yearly, indent, layout, paragraphs
from fazan.us_states_table import State

SITE = "https://iga.in.gov"
_ACT = re.compile(r"P\.L\.(\d+-\d{4}(?:\(ss\d?\))?)(?:, SECS?\.(\d+))?")
_HISTORY = re.compile(r"\s*(?:Formerly: |\[Pre-|As added by |As amended by |Amended by |Repealed by )")
_MARK = re.compile(r"(?P<gone>This repeal of )?.*?\beffective (?:(?P<since>\d+-\d+-\d{4})(?: until (?P<until>\d+-\d+-\d{4}))?|until (?P<only>\d+-\d+-\d{4}))\.?$")
# Search needs the name of a title first: the contents of all titles together are too much to fetch for one question.
TITLES = {
    "1": "General Provisions", "2": "General Assembly", "3": "Elections", "4": "State Offices and Administration", "5": "State and Local Administration", "6": "Taxation", "7.1": "Alcohol and Tobacco",
    "8": "Utilities and Transportation", "9": "Motor Vehicles", "10": "Public Safety", "11": "Corrections", "12": "Human Services", "13": "Environment", "14": "Natural and Cultural Resources", "15": "Agriculture and Animals",
    "16": "Health", "20": "Education", "21": "Higher Education", "22": "Labor and Safety", "23": "Business and Other Associations", "24": "Trade Regulation", "25": "Professions and Occupations", "26": "Commercial Law",
    "27": "Insurance", "28": "Financial Institutions", "29": "Probate", "30": "Trusts and Fiduciaries", "31": "Family Law and Juvenile Law", "32": "Property", "33": "Courts and Court Officers", "34": "Civil Law and Procedure",
    "35": "Criminal Law and Procedure", "36": "Local Government",
}


def _day(written: str | None) -> str:
    """7-1-2027 -> 20270701."""
    month, day, year = (written or "--").split("-")
    return f"{year}{month:0>2}{day:0>2}" if year else ""


def _begins(before: str, line: str, after: str) -> bool:
    """A paragraph of the PDF: the lines under a number keep its indent, and each page has indents of its own."""
    ended = re.search(r"(?:[.;:,]|\b(?:and|or))$", before.rstrip())
    if re.match(r"\s+\([\w.]{1,6}\) ", line):
        return bool(ended)
    return bool(ended) and indent(line) > indent(after) and not re.match(r"\s*\([\w.]{1,6}\) ", after)


class Section(Yearly):
    stands = "0701"

    @property
    def law(self) -> str:
        return "Code"

    @property
    def link(self) -> str:
        return f"{SITE}/laws/{self.newest}/ic/titles/{self.act}#{self.section}"

    @cached_property
    def newest(self) -> int:
        year = int(_law._today8()[:4])
        for y in (year, year - 1):
            if self._file(y) or _contents(self.state, y, self.act)[0] is not None:
                return y
        self.unread(self._chapter(year), "no edition of this title")
        return 0

    def _chapter(self, year: int) -> Page:
        title, article, chapter, _ = self.section.split("-")
        return fetch(self.state, f"{SITE}/ic/{year}/Title_{title}/Article_{article}/Chapter_{chapter}.pdf")

    def _file(self, year: int) -> Page | None:
        """The chapter in an edition, None when the site shows the empty page of a file that is not there."""
        page = self._chapter(year)
        if page.status == 200 and page.body.startswith(b"%PDF"):
            return page
        if not _empty(page):
            self.unread(page, "no chapter")
        return None

    def edition(self, year: int) -> Edition | None:
        page = self._file(year)
        if page is None:
            held, contents = _contents(self.state, year, self.act)
            if held is None:
                self.unread(contents, f"no contents of the title in the edition of {year}")
            if any(re.sub(r"-[a-z]$", "", str(row.get("number"))) == self.section for row in held):
                self.unread(contents, "a section in its contents, but not its chapter,")
            return None
        lines = layout(page.body).splitlines()
        if f"Indiana Code {year}" not in map(flat, lines):
            self.unread(page, f"no text of the edition of {year}")
        lines = [x for x in lines if x.strip() and flat(x) != f"Indiana Code {year}"]
        heads = [n for n, x in enumerate(lines) if re.match(r"IC \d[\d.]*-\S+(?:\s{2,}|$)", x)]
        whole = self.section.rpartition("-")[0]
        if not heads or lines[heads[0]].split()[1] != whole:
            self.unread(page, "another chapter")
        texts, acts = [], {}
        for n, start in enumerate(heads):
            if lines[start].split()[1] != self.section:
                continue
            text, named = self._text(lines[start : heads[n + 1] if n + 1 < len(heads) else len(lines)], page)
            texts.append(text)
            for key, sections in named.items():
                acts[key] = tuple(dict.fromkeys((*acts.get(key, ()), *sections)))
        if not texts and len(heads) == 1 and (gone := re.search(r"Chapter \S+ (Repealed|Expired)\b(.*)", flat(" ".join(lines)))):
            words = flat(gone[2])
            texts, acts = [Text(gone[1], (), (words,) if words else (), gone=f"the edition says of its whole chapter {gone[1]!r}")], _acts(words)
        return Edition(year, tuple(texts), acts, page) if texts else None

    def _text(self, lines: list[str], page: Page) -> tuple[Text, dict[str, tuple[str, ...]]]:
        begins = next((n for n, x in enumerate(lines) if n and re.match(r"\s+(?:Note: |Sec\. )", x) or n and _HISTORY.match(x)), len(lines))
        title = flat(" ".join(lines[:begins])).removeprefix(f"IC {self.section}").strip(" .")
        body = next((n for n, x in enumerate(lines) if n >= begins and re.match(r"\s+Sec\. ", x)), None)
        end = next((n for n in range(body or begins, len(lines)) if _HISTORY.match(lines[n]) and (indent(lines[n]) == 0 or "[Pre-" in lines[n])), len(lines))
        history = flat(" ".join(lines[end:]))
        told = flat(" ".join(lines[begins : end if body is None else body])).removeprefix("Note: ")
        own = told.partition(" See also ")[0]
        mark = _MARK.match(own)
        if "effective" in own and not mark:
            self.unread(page, f"a mark that is not known here, {own[:200]!r},")
        since, until = (_day(mark["since"]), _day(mark["until"] or mark["only"])) if mark else ("", "")
        words = paragraphs(lines[body:end], _begins) if body is not None else []
        words = [re.sub(rf"^Sec\. {re.escape(self.section.rpartition('-')[2])}\. ?", "", words[0]), *words[1:]] if words else []
        gone = "" if words else re.match(r"(?:Repealed|Expired|Transferred|Reserved|Renumbered)\b", title)
        if not history or not words and not gone:
            self.unread(page, "a section without its words or its history")
        return Text(title, tuple(w for w in words if w), (*([told] if told else []), history), since, until, f"the edition says {title!r}: {history[-200:]!r}" if gone else ""), _acts(history)

    def change(self, key: str) -> Change:
        # The site has no plain address for one act: its page of acts leads to them by number.
        return Change(key, key, re.search(r"-(\d{4})", key)[1], "", f"{SITE}/laws/acts")

    def start(self, key: str, e: Edition) -> Start:
        year = self.change(key).made
        return Start(f"{year}0101", f"{year}0701", f"it starts on 1 July {year} unless it names another day, and the edition does not say")

    def after_newest(self, e: Edition | None, day: str) -> str:
        """The next regular session begins in January: until then only a special session can change the law, with the open point of `stale`."""
        return "" if day[:4] == str(self.newest) else super().after_newest(e, day)

    def act_text(self, change: Change) -> str | None:
        return None

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """Sections of one or two titles, named in the question by number or by a word of their name, with the other words in their heading."""
        words = re.findall(r"[\w.]+", query.lower())
        named = {t: {w for w in words if w == t or w in re.findall(r"\w+", name.lower()) and w not in ("and", "of", "other", "code")} for t, name in TITLES.items()}
        titles = [t for t, _ in sorted(named.items(), key=lambda x: -len(x[1])) if named[t]]
        titles = [t for t in titles if len(named[t]) == len(named[titles[0]])]
        if not titles or len(titles) > 2:
            die(f"name one title of the Indiana Code before the words, for example `fazan search --in us-in labor wages` or `22 wages`: {'; '.join(f'{t} {n}' for t, n in TITLES.items())}", EXIT_USAGE, tool=TOOL)
        out = []
        for t in titles:
            year = int(_law._today8()[:4])
            held, page = _contents(state, year, t)
            if held is None:
                held, page = _contents(state, year - 1, t)
            if held is None:
                die(f"the site of Indiana gave no contents of title {t} for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
            rest = [w for w in words if w not in named[t]]
            chapter = ""
            for row in held:
                name = flat(str(row.get("name")))
                number = re.sub(r"-[a-z]$", "", str(row.get("number")))
                chapter = name if row.get("type") == "chapter" else chapter
                if row.get("type") == "section" and re.fullmatch(state.section, number) and name != "Repealed" and all(re.search(rf"\b{re.escape(w)}", f"{name} {chapter}", re.I) for w in rest):
                    hit = {"id": f"{state.code}/{number}", "title": f"Indiana Code § {number}: {name} ({chapter})", "citation_url": f"{SITE}/laws/{row.get('year')}/ic/titles/{t}#{number}"}
                    out += [(sum(not re.search(rf"\b{re.escape(w)}", name, re.I) for w in rest), hit)] if hit not in [h for _, h in out] else []
        return [hit for _, hit in sorted(out, key=lambda x: x[0])]


def _acts(history: str) -> dict[str, tuple[str, ...]]:
    out: dict[str, tuple[str, ...]] = {}
    for m in _ACT.finditer(history):
        out[f"P.L.{m[1]}"] = (*out.get(f"P.L.{m[1]}", ()), *([m[2]] if m[2] else []))
    return out


def _empty(page: Page) -> bool:
    return page.status == 404 or page.status == 200 and len(page.body) < 5000 and b'id="root"' in page.body


def _contents(state: State, year: int, title: str) -> tuple[list[dict[str, object]] | None, Page]:
    """The titles, chapters and sections of a title in an edition. None: the site does not have it."""
    page = fetch(state, f"{SITE}/ic/{year}/Title_{title}.json")
    try:
        rows = json.loads(page.body) if page.status == 200 else None
    except ValueError:
        rows = None
    if not isinstance(rows, list) or not rows:
        if not _empty(page):
            die(f"the site of Indiana gave no contents for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        return None, page
    return rows, page
