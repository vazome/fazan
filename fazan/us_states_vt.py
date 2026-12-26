"""Vermont: the statutes as they read today, with a history that gives most acts their first day.

An act without a day in the history starts on 1 July after it was passed (1 V.S.A. § 212), if it does not say otherwise: so a young
one is read. The address of a section has its chapter in it, and the page of the title tells which chapter that is. The site asks for
30 seconds between two requests. A text that starts or ends later stands beside the other one with its days in brackets.
"""
from __future__ import annotations

from dataclasses import replace
import itertools
import json
import re
from typing import Any
from urllib.parse import quote_plus

from fazan import _law
from fazan._http import EXIT_UPSTREAM, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_notes import KEPT_S, Text, dated, prove, undated
from fazan.us_states_table import State

SITE = "https://legislature.vermont.gov/"
MAX_READ = 3  # acts read for one question, each half a minute
CHAPTERS = 3  # opened for a number that fits more than one
_DAY = r"[A-Z][a-z]+\.? \d{1,2}, \d{4}"
_ACT = re.compile(r"\b(?P<year>\d{4})(?P<early> \(Sp(?:ec)?\. Sess\.\))?, No\.? ?(?P<number>\d+)(?: \((?P<session>[^)]*Sess\.)\))?(?P<rest>[^;]*)")
_EFF = re.compile(rf"\beff(?:ective|\.) (?P<day>{_DAY})")
_HISTORY = re.compile(r"\s*\((?:(?:Added|Amended|Recodified|Redesignated|Renumbered) \d{4}\b|\d{4}, No\. ?\d)")
_TIMED = re.compile(r"\[[^\]]*\b(?:effective|until|expires?|sunset|conting\w+|repealed on)\b[^\]]*\]", re.I)
_WHOLE = re.compile(rf"\[(?:(?:This )?[Ss]ection )?(?P<what>[Ee]ffective until|[Ee]ffective|[Rr]epealed effective) (?P<day>{_DAY})(?:; see also[^\]]*)?\.?\]")
_PART = re.compile(rf"\[Subsection \((?P<letter>[a-z]+)\) (?P<what>effective until|effective) (?P<day>{_DAY})(?:; see also[^\]]*)?\.?\]")
_CLAUSE = re.compile(rf"(?:\([a-z0-9]+\) ?)*(?P<who>(?:(?!shall take|except|other than)(?:[^.]|(?<=Sec)\.|(?<=Secs)\.|(?<=V\.S\.A)\.|(?<=V)\.|(?<=S)\.))*?) shall take effect (?:on )?(?P<day>passage|{_DAY})\.?")
_REST = re.compile(r"\b(?:this act|remaining|remainder|all other|other sections)\b", re.I)


def changes(history: str) -> list[Change]:
    """The acts in a history such as "Added 2005, No. 183 (Adj. Sess.), § 12; amended 2009, No. 54, § 31, eff. June 1, 2009."."""
    out = []
    for m in _ACT.finditer(history):
        session = m["session"] or ("Sp. Sess." if m["early"] else "")
        year = int(m["year"]) + session.startswith("Adj")  # the adjourned session is held in the year after
        days = [us_dates(d)[0] for d in _EFF.findall(m["rest"])]
        whole = days and len(days) == len(re.findall(r"\beff(?:ective|\.)", m["rest"]))
        page = ""
        if session in ("", "Adj. Sess.") and year >= 2009:  # older ones are not there in this form
            page = f"{SITE}Documents/{year + year % 2}/Docs/ACTS/ACT{int(m['number']):03d}/ACT{int(m['number']):03d}%20As%20Enacted.pdf"
        name = f"{m['year']}, No. {m['number']}" + (f" ({session})" if session else "")
        out.append(Change(f"Act {name}", "act-" + re.sub(r"\W+", "-", name).strip("-").lower(), str(year), max(days) if whole else "", page, page))
    return out


def _numbers(who: str) -> set[int]:
    """The sections of an act that a clause names: "Secs. 5–9 and 12"."""
    out: set[int] = set()
    for listed in re.findall(r"\bSecs?\. ((?:\d+[a-z]?(?:[-–]\d+[a-z]?)?(?:, and |, | and )?)+)", re.sub(r"\([^()]*\)", "", who)):
        for first, last in re.findall(r"(\d+)[a-z]?(?:[-–](\d+))?", listed):
            out |= set(range(int(first), min(int(last or first), int(first) + 500) + 1))
    return out


def _sections(said: str) -> list[str]:
    """The sections of an act that a history names: ", §§ 5, 6"."""
    listed = re.search(r"§§? ?((?:\d+[a-z]?(?:, | and |[-–])?)+)", said)
    return re.findall(r"\d+[a-z]?", listed[1]) if listed else []


def start_of(text: str, sections: list[str]) -> tuple[str, str]:
    """(the day an act was passed, the day on which its named sections start), each "" when it is not plain."""
    signed = re.search(rf"^\s*(?:Date (?:the )?Governor signed (?:the )?bill|Became law)[^\n]*?({_DAY})", text, re.M)
    passed = us_dates(signed[1])[0] if signed else ""
    body = text[: signed.start()] if signed else text
    found = list(re.finditer(r"^\s*Sec\. \d+[a-z]?\.\s+(?:[A-Z;, ]*\b)?EFFECTIVE DATES?\b[A-Z;, ]*[ .]*$", body, re.M))
    if not passed or len(found) > 1:
        return passed, ""
    if not found:  # 1 V.S.A. § 212
        return passed, "" if re.search(r"\btakes? effect\b|EFFECTIVE DATE", body) else f"{int(passed[:4]) + (passed[4:] >= '0701')}0701"
    clauses = re.split(r"(?<=\.) (?=\([a-z0-9]+\) )", flat(body[found[0].end() :]))
    named: dict[str, set[str]] = {n: set() for n in sections}
    rest = set()
    for clause in clauses:
        m = _CLAUSE.fullmatch(clause.strip())
        if m is None:
            return passed, ""
        day = passed if m["day"] == "passage" else max(us_dates(m["day"])[0], passed)
        who = re.sub(r" \((?:[^()]|\([^()]*\))*\)", "", m["who"])  # "Sec. 5 (9 V.S.A. § 4461(b); deposits)"
        numbers = _numbers(who)
        if re.search(r"\bsub(?:section|division)|\d[a-z]?\(|\d[a-z]\b", who):  # a part of a section, or one put in between
            return passed, ""
        if _REST.search(who):
            rest.add(day)
        elif not numbers and not re.fullmatch(r"This section", who, re.I):
            return passed, ""
        for n in named:
            if n.isdigit() and int(n) in numbers:
                named[n].add(day)
    if not sections:  # the history names no section of the act: only one day for all of it will do
        return passed, rest.pop() if len(clauses) == 1 and rest else ""
    days = set().union(*(own or (rest if n.isdigit() else {""}) or {""} for n, own in named.items()))
    return passed, days.pop() if len(days) == 1 else ""


class Section(Reader):
    through = ""  # the last session that the site has worked in
    chapter = ""
    _found = ""

    @property
    def link(self) -> str:
        return self._found or f"{SITE}statutes/title/{self._title}"

    @property
    def _title(self) -> str:
        number = re.match(r"\d+", self.act)[0]
        return f"{int(number):02d}{self.act[len(number) :]}"

    def _body(self, address: str) -> tuple[Any, Page]:
        page = fetch(self.state, address)
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        main = next(iter(root.xpath("//*[@id='main-content']")), None) if root is not None else None
        told = re.search(r"now include the actions of the (\d{4}) session", flat(main.text_content())) if main is not None else None
        if told is None:
            self.broken(page, "no statutes")
        self.through = told[1]
        return main, page

    def _open(self) -> tuple[Any, Page]:
        main, page = self._body(f"{SITE}statutes/title/{self._title}")
        number, letters = re.fullmatch(r"(\d+)([a-z]*)", self.section).groups()
        fit = []
        for a in main.xpath(f".//a[contains(@href, '/statutes/chapter/{self._title}/')]"):
            held = re.search(r"Contains: §§? ?(\d+)[a-z]* ?[-–] ?(\d+)", flat(a.getparent().text_content()))
            if held and int(held[1]) <= int(number) <= int(held[2]):
                fit.append(("Repealed" in a.text_content(), int(held[2]) - int(held[1]), a.get("href").rpartition("/")[2]))
        for _, _, chapter in sorted(fit)[:CHAPTERS]:
            address = f"{SITE}statutes/section/{self._title}/{chapter}/{int(number):05d}{letters}"
            main, page = self._body(address)
            if main.xpath(".//ul[contains(@class, 'statutes-detail')]/li"):
                if not re.search(rf"\(Cite as: 0?{re.escape(self.act)} V\.S\.A\. § {re.escape(self.section)}\)", flat(main.text_content())):
                    self.broken(page, "another section")
                self.chapter, self._found = chapter.lstrip("0"), address
                return main, page
        self.missing()

    def _version(self, item: Any, page: Page) -> tuple[str, str, str, Text, list[Change], bool, dict[int, tuple[str, str]]]:
        """(its first day, the day it is over, a mark that is no plain day, the text, its acts, whether the first brought it in,
        the lines that hold only for a time)."""
        lines: list[tuple[float, str]] = []
        for e in item.iter("p", "center", "tr", "li", "pre", "img"):
            if e is item or any(up.tag in ("tr", "p", "li", "pre") for up in itertools.takewhile(lambda up: up is not item, e.iterancestors())):
                continue
            words = "[IMAGE: see the page]" if e.tag == "img" else " | ".join(flat(c.text_content()) for c in e.iter("td", "th")) if e.tag == "tr" else flat(e.text_content())
            indent = re.search(r"text-indent: ?([\d.]+)", e.get("style") or "")
            if words:
                lines.append((float(indent[1]) if indent else -1.0, words))
        if not lines or not re.match(r"§", lines[0][1]):
            self.broken(page, "no text of the section")
        title = re.sub(r"^§§?\s*\d+[a-z]*(?:(?:, | and |[-–])\d+[a-z]*)*\.\s*", "", lines.pop(0)[1])
        first = end = odd = ""
        while lines and _WHOLE.fullmatch(lines[0][1]):
            title += f" {lines.pop(0)[1]}"
        for m in _WHOLE.finditer(title):
            first, end = (us_dates(m["day"])[0], end) if m["what"].lower() == "effective" else (first, us_dates(m["day"])[0])
        title = _WHOLE.sub("", title).strip()
        odd = next(iter(_TIMED.findall(title)), "")
        gone = bool(re.match(r"\[?(?:Repealed|Reserved|Omitted|Expired|Transferred|Recodified|Redesignated|Renumbered|Deleted)\b", title))
        history = title if gone else ""
        if lines and (told := list(_HISTORY.finditer(lines[-1][1]))):
            words = lines[-1][1]
            history = words[told[-1].start() :].strip().removeprefix("(").removesuffix(")")
            lines[-1] = (lines[-1][0], words[: told[-1].start()])
        spans: dict[int, tuple[str, str]] = {}  # number of a line -> its first day, the day it is over
        kept: list[str] = []
        now: tuple[str, str, float] | None = None
        for indent, words in lines:
            if m := _PART.fullmatch(words):
                day = us_dates(m["day"])[0]
                now = (day, "", -1.0) if m["what"] == "effective" else ("", day, -1.0)
                letter = m["letter"]
                continue
            if now and now[2] < 0:  # the first line under a mark
                if not words.startswith(f"({letter})") or indent < 0:
                    odd = odd or "a mark on a subsection that is not there"
                now = (*now[:2], indent)
            elif now and 0 <= indent <= now[2]:  # the next subsection
                now = None
            if not words:
                continue
            if now:
                spans[len(kept)] = now[:2]
            kept.append(words)
        odd = odd or next((m[0] for x in kept for m in [_TIMED.search(x)] if m), "")
        text = Text(title.rstrip("."), tuple(kept), (history,) if history else (), page, gone or not kept, True)
        return first, end, odd, text, changes(history), history.startswith("Added "), spans

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        main, page = self._open()
        found = [self._version(item, page) for item in main.xpath(".//ul[contains(@class, 'statutes-detail')]/li")]
        today = _law._today8()
        need = {c.key: (c, f[3].notes[0]) for d in days if d != today for f in found for c in undated(f[4], d)}
        starts: dict[str, str] = {}
        passed: dict[str, str] = {}
        for c, history in sorted(need.values(), key=lambda n: n[0].made, reverse=True)[:MAX_READ]:
            said = next(m["rest"] for m in _ACT.finditer(history) if (x := changes(m[0])) and x[0].key == c.key)
            text = "" if not c.text or re.search(r"\beff", said) else self.act_text(c) or ""
            passed[c.key], starts[c.key] = start_of(text, _sections(said)) if text else ("", "")
        found = [(*f[:4], [replace(c, made=passed.get(c.key) or c.made) for c in dated(f[4], starts)], *f[5:]) for f in found]
        read = sorted({c.key: c for f in found for c in f[4]}.values(), key=lambda c: c.about)[-2:]
        few = {c.key for c in read} | set(need)  # the acts opened for their rules: each takes half a minute
        found = [(*f[:4], [c if c.key in few else replace(c, text="") for c in f[4]], *f[5:]) for f in found]
        return {d: [self._on(d, found)] for d in days}

    def _on(self, day: str, found: list[tuple[str, str, str, Text, list[Change], bool, dict[int, tuple[str, str]]]]) -> Wording:
        about = f"{self.label}, {_law._iso_date(day)}"
        if odd := next((f for f in found if f[2]), None):
            return unknown(f"{about}: the site marks the section or a part of it with something other than a plain day: {odd[2][:200]!r}. Read {self.link}", title=odd[3].title, notes=odd[3].notes, changes=tuple(odd[4]), page=odd[3].page)
        there = [f for f in found if not f[3].gone]
        # The number can have stood for an older section, repealed since: before that the first act of the new one proves nothing.
        free = all(f[4] and f[4][-1].about <= day for f in found if f[3].gone)
        held = [f for f in there or found if (not f[0] or f[0] <= day) and (not f[1] or day < f[1])]
        if not held:
            first, end, _, text, acts, begins, _ = there[0]
            more: dict[str, Any] = {"title": text.title, "notes": text.notes, "changes": tuple(acts), "page": text.page}
            if all(f[1] and f[1] <= day for f in there):
                return absent("not_in_force", f"the site says that it was over on {end}", **more)
            if begins and free and len(there) == 1 and len({c.made for c in acts}) == 1:
                return absent("not_yet_in_force", f"it starts on {first}", **more)
            return unknown(f"{about}: the site has only words that start later, on {first}. Look at {self.link}", **more)
        if len(held) > 1:
            return unknown(f"{about}: the site has more than one text for this day and does not say which one holds. Look at {self.link}", page=held[0][3].page)
        first, end, _, text, acts, begins, spans = held[0]
        if first and acts and not acts[-1].starts:
            acts = [*acts[:-1], replace(acts[-1], starts=first)]
        # An act that starts later stands behind the lines with that day, which are left out here.
        missing = tuple(c.key for c in acts if c.starts > day and c.starts in {end, *(d for d, _ in spans.values())})
        lines = tuple(x for n, x in enumerate(text.lines) if n not in spans or spans[n][0] <= day and not "" < spans[n][1] <= day)
        proven = prove(self, day, replace(text, lines=lines), acts, begins=begins and free, missing=missing)
        # Words can also change on the day of a mark by an older act, which said so in advance.
        turned = max((d for d in (first, *(x for span in spans.values() for x in span)) if "" < d <= day), default="")
        if proven.state == "in_force" and turned > max((c.starts for c in acts if c.starts <= day), default=""):
            proven = replace(proven, marks=(f"in force since {turned}",))
        return proven

    def stale(self, day: str) -> str:
        return f"the site says that its statutes include the session of {self.through}: a later act can be missing" if self.through and day >= f"{int(self.through) + 1}0101" else ""

    def act_text(self, change: Change) -> str | None:
        page = fetch(self.state, change.text, ttl_s=KEPT_S)
        if page.status == 404:
            return None
        text = _law.pdf_text(page.body) if page.status == 200 and page.body.startswith(b"%PDF") else ""
        if not re.search(rf"^\s*No\. {re.search(r'No. (\d+)', change.name)[1]}\b", text, re.M):
            self.broken(page, "another act")
        return re.sub(r"^\s*(?:No\. \d+\s*\n\s*\d{4}|No\. \d+|Page \d+ of \d+|VT LEG #.*)\s*$", "", text, flags=re.M)

    def rules(self, words: str) -> tuple[list[tuple[str, str]], list[str]]:
        body = re.split(r"^\s*(?:Date (?:the )?Governor signed|Became law)", words, flags=re.M)[0]
        return super().rules(re.sub(r"\* \* \*[^*]*\* \* \*", "", re.sub(r"^(\s*)Sec\. (\d+[a-z]?)\.", lambda m: f"{m[1]}Section {m[2].upper()}.", body, flags=re.M)))

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """The site looks through the text, in one title when the first word is its number."""
        first, _, rest = query.partition(" ")
        number = re.fullmatch(r"(\d{1,2})([A-Ca-c]?)", first) if rest else None
        title, words = (f"{int(number[1]):02d}{number[2].upper()}", rest) if number else ("", query)
        page = fetch(state, f"{SITE}statutes/loadStatuteSearchResults/?Keywords={quote_plus(words)}&Title={title}")
        try:
            rows = json.loads(page.body)["data"] if page.status == 200 else None
        except (ValueError, KeyError, TypeError):
            rows = None
        if not isinstance(rows, list):
            die(f"the search of the Vermont statutes gave no usable answer for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        return [row for r in rows if (row := _row(state, r))]


def _row(state: State, r: Any) -> dict[str, str] | None:
    """One line of its answer, None when it is not a section that Fazan reads, as those of the Uniform Commercial Code."""
    m = re.fullmatch(rf"(?P<act>{state.act}) V\.S\.A\. § (?P<section>{state.section})\. (?P<name>.+)", flat(str(r.get("Section") or ""))) if isinstance(r, dict) else None
    if m is None or not re.fullmatch(r"\d{2}[A-C]?", str(r.get("Parent"))) or not re.fullmatch(r"\w+", str(r.get("ChapterId"))) or not re.fullmatch(r"\w+", str(r.get("Name"))):
        return None
    return {"id": f"{state.code}/{m['act']}/{m['section']}", "title": f"{m['act']} V.S.A. § {m['section']}: {m['name']} ({flat(str(r.get('Chapter')))})", "citation_url": f"{SITE}statutes/section/{r['Parent']}/{r['ChapterId']}/{r['Name']}"}
