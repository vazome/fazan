"""Maine: the revised statutes as they read today, one page for each section, and the service of the state for its session laws.

The history names acts by the first year of a legislature, without days. An act starts on the general day of its session, which the
Revisor lists for the sessions since 2019, unless it is an emergency act or names a day of its own: so the act is read. Corrections
in a revisor's report start on 1 October (Title 1, § 95). A paragraph that starts or ends later stands beside the other one with its day.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import json
import re
from typing import Any
from urllib.parse import urlencode

from fazan import _law
from fazan._http import EXIT_UPSTREAM, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, rules_of, unknown
from fazan.us_states_notes import KEPT_S, Text, in_second_year, prove, to_read
from fazan.us_states_table import State

ROOT = "https://legislature.maine.gov"
SITE = f"{ROOT}/statutes/"
LAWS = f"{ROOT}/ros/LawsOfMaine/"
MAX_DATED = 8  # acts read for their start
SELF_REPEAL = 10  # years after which a part that repealed itself on an unknown day is an open point and no longer stops a day
_KINDS = {"PL": ("ACTPUB", "Public Law"), "P&SL": ("ACTPS", "Private and Special Law"), "IB": ("IB", "Initiated Bill"), "RR": ("", "Revisor's Report")}
_ITEM = re.compile(r"(?P<kind>P&SL|PL|IB|RR) (?P<year>\d{4}), c\. (?P<number>\d+)(?P<rest>[^()]*)\((?P<what>[A-Z]+)\)")
_ITSELF = re.compile(r"(?:MRSA )?T\. ?\d+[^()]*\(RP\)")
_MARK = re.compile(r"(?:\(?[\dA-Za-z-]+[.)]\s*)?((?:\((?:TEXT|CONFLICT)\b(?:[^()]|\([^()]*\))*\)\s*)+)")
_SPAN = re.compile(r"\(TEXT (?:EFFECTIVE|REPEALED)\b[^()]*\)\s*")
_WHEN = re.compile(r"TEXT (?P<what>EFFECTIVE UNTIL|EFFECTIVE|REPEALED) (?P<m>\d{1,2})/(?P<d>\d{1,2})/(?P<y>\d\d)\b[^()]*")
_DAY = r"[A-Z][A-Za-z]+ \d{1,2}, \d{4}"
_PART = re.compile(r"^\s*Sec\. ((?:[A-Z]+-)?\d+)\.\s", re.M)
_CHANGES = re.compile(r"^(?:\S+ (?:MRSA|M\.R\.S\.)|(?:PL|P&SL|Resolve) \d{4})\b|\b(?:is|are) (?:further )?(?:amended|enacted|repealed)\b")
_LIMIT = re.compile(r"\b(?:takes?|taking|have|has) effect\b|\beffective\b(?! dates?\b)|\bconting\w+", re.I)
_OWN = re.compile(rf"(?:Effective date\. )?This (?:Act|Part|legislation) takes effect (?:on )?(?P<day>{_DAY})\.")
_ENACTED = re.compile(r"\bthis (?:legislation|Act) takes effect (?:when approved|immediately)(?P<but>, except as otherwise indicated)?\.", re.I)


def sections_of_act(text: str) -> list[tuple[str, str]]:
    """(number, words) of the sections of an act: "4", or "B-15" in an act with parts."""
    found = list(_PART.finditer(text))
    ends = [*(m.start() for m in found[1:]), len(text)]
    return [(m[1], flat(text[m.end() : end])) for m, end in zip(found, ends)]


def start_of(text: str, parts: set[str], general: str) -> tuple[str, str]:
    """(the day an act was approved, the day it starts for the parts that the history names), each "" when it is not plain."""
    named = re.search(_DAY, text[:400], re.I)
    signed = next(iter(us_dates(named[0].title())), "") if named else ""
    law, _, clause = text.partition("\nEmergency clause.")
    said = [flat(w) for n, w in sections_of_act(law) if not _CHANGES.search(w[:300]) and _LIMIT.search(w) and (not parts or n.rpartition("-")[0] in {"", *parts})]
    emergency = re.search(r"^\s*Emergency preamble\.", text, re.M)
    if said:
        own = _OWN.fullmatch(said[0]) if len(set(said)) == 1 else None
        return signed, max(us_dates(own["day"])[0], signed) if own else ""
    if emergency:
        return signed, signed if _ENACTED.search(flat(clause)) else ""
    return signed, general


def changes(history: str) -> list[Change]:
    """The acts of a history, the oldest first. `made` is the first year of the legislature that made them."""
    out = {}
    for m in _ITEM.finditer(history):
        key = f"{m['kind'].lower().replace('&', '')}-{m['year']}-{m['number']}"
        out[key] = Change(f"{_KINDS[m['kind']][1]} {m['year']}, c. {m['number']}", key, m["year"], "", f"{LAWS}#Law/{_legislature(m['year'])}", key)
    return sorted(out.values(), key=lambda c: c.made)


def _legislature(year: str) -> int:
    return 131 + (int(year) - 2023) // 2


def _parts(history: str, key: str) -> set[str]:
    """The parts of an act that changed the section: "Pt. B, §10", or "§B22" in an older history."""
    rests = [m["rest"] for m in _ITEM.finditer(history) if f"{m['kind'].lower().replace('&', '')}-{m['year']}-{m['number']}" == key]
    return {p for r in rests for p in re.findall(r"Pt\. ([A-Z]+)|§([A-Z]+)\d", r) for p in p if p}


def _of(e: Any, name: str) -> bool:
    return name in (e.get("class") or "").split()


class Section(Reader):
    current = ""  # the day up to which the site says it is current
    _at = ""

    @property
    def link(self) -> str:
        return self._at or f"{SITE}{self.act}/title{self.act}sec{self.section}.html"

    # ---------------- the page of a section ----------------

    def _pages(self) -> list[Page]:
        """The page of the section, or one for each text when the number has more than one."""
        front = fetch(self.state, SITE)
        told = re.search(rf"is current through ({_DAY})", flat(front.body.decode("utf-8", "replace")))
        if front.status != 200 or told is None:
            self.broken(front, "no word on how far the statutes are updated")
        self.current = us_dates(told[1])[0]
        page = fetch(self.state, self.link)
        if page.status == 200:
            return [page]
        found: list[Page] = []
        while page.status == 404 and len(found) < 5:
            more = fetch(self.state, f"{SITE}{self.act}/title{self.act}sec{self.section}-{len(found) + 1}.html")
            if more.status != 200:
                page = more
                break
            found.append(more)
        if page.status != 404:
            self.broken(page, "no page")
        if not found:
            self.missing()
        self._at = found[-1].url
        return found

    def _root(self, page: Page) -> Any:
        root = _law._html_doc(page.body, page.headers)
        held = next(iter(root.xpath("//div[contains(@class, 'MRSSection') and .//h3]")), None) if root is not None else None
        head = flat("".join(held.xpath("./h3[1]//text()"))) if held is not None else ""
        if not re.match(rf"§\s*{re.escape(self.section)}\.(?!\d)", head) or not held.xpath(".//div[@class='qhistory']"):
            self.broken(page, "no such section")
        return held

    def _text(self, page: Page, held: Any, day: str) -> tuple[str, str, str, Text, str]:
        """(its first day, the day it is over, what is no plain day, the text for the day, its history)."""
        held = deepcopy(held)
        title = re.sub(rf"^§\s*{re.escape(self.section)}\.\s*", "", flat("".join(held.xpath("./h3[1]//text()")))).rstrip(".")
        blips = [flat(e.text_content()) for e in held.xpath("./div[@class='headnote_blip']")]
        history = flat(" ".join(held.xpath(".//div[@class='qhistory_list']//text()")))
        first = end = odd = ""
        for said in blips:
            if m := _WHEN.search(said):
                first, end = (_short(m), end) if m["what"] == "EFFECTIVE" else (first, _short(m))
            elif re.search(r"\b(?:EFFECTIVE|CONFLICT|CONTINGEN\w+|TEXT)\b", said):
                odd = said
        gone = any(re.match(r"\((?:REPEALED|REALLOCATED TO|EXPIRED)\b", said) for said in blips)
        varies, seen = bool(held.xpath("./div[@class='note'][contains(., 'VARYING EFFECTIVE DATES') or contains(., 'CONFLICT')]")), bool(first or end)
        marks: list[str] = []
        for unit in held.xpath(".//div[@class='MRSSubSection' or contains(@class, 'MRSLetteredPara') or contains(@class, 'MRSSubPara') or contains(@class, 'MRSIndentedPara')]"):
            if not (m := _MARK.match(flat(unit.text_content()))):
                continue
            days = {w["what"]: _short(w) for w in _WHEN.finditer(m[1])}
            if len(days) != len(re.findall(r"\((?:TEXT|CONFLICT)\b", m[1])):
                odd = odd or m[1].strip()
                continue
            seen = True
            ends = [d for what, d in days.items() if what != "EFFECTIVE"]
            if day < days.get("EFFECTIVE", "") or ends and min(ends) <= day:
                unit.getparent().remove(unit)
                continue
            marks.append(m[1].strip())
            for e in unit.iter():  # the mark is not law
                e.text, e.tail = (x and _SPAN.sub("", x) for x in (e.text, e.tail))
        if varies and not seen:
            odd = odd or "contains text with varying effective dates"
        for e in held.xpath("./h3[1] | ./div[@class='headnote_blip' or @class='note' or @class='qhistory']"):
            e.getparent().remove(e)
        lines: list[str] = []
        parts: list[str] = []
        _walk(held, lines, parts)
        if left := re.search(r"\((?:TEXT (?:EFFECTIVE|REPEALED)|CONFLICT)\b.{0,80}", " ".join(lines)):
            odd = odd or left[0]
        itself = [p for p in parts if _ITSELF.search(p)]
        notes = tuple(x for x in (*blips, *(f"a part of this text has the mark {m}" for m in marks), f"SECTION HISTORY {history}", *(f"a part that is gone: {p}" for p in itself)) if x)
        told = [x for x in lines if re.match(r"\W*REVISOR.S NOTE", x)]
        text = Text(title, tuple(x for x in lines if x not in told), (*notes, *told), page, gone or not lines)
        return first, end, odd, text, history

    # ---------------- the acts ----------------

    def _json(self, asked: str, **with_: Any) -> list[dict[str, Any]]:
        page = fetch(self.state, f"{LAWS}breeze/Law/{asked}?{urlencode(with_)}", ttl_s=KEPT_S)
        try:
            rows = json.loads(page.body) if page.status == 200 else None
        except ValueError:
            rows = None
        if not isinstance(rows, list):
            self.broken(page, "no list")
        return rows

    def _act(self, key: str) -> tuple[str, str]:
        """(the text of an act, its session), "" when the service has no text of it."""
        held = self.__dict__.setdefault("_acts", {})
        if key not in held:
            held[key] = self._find(key)
        return held[key]

    def _find(self, key: str) -> tuple[str, str]:
        kind, year, number = key.split("-")
        types = {k.lower().replace("&", ""): t for k, (t, _) in _KINDS.items()}
        term = _legislature(year)
        if not types[kind] or term < 117:  # nothing older is there
            return "", ""
        for session in [s["SessionId"] for s in self._json("getSessions", LegislatureTerm=term)]:
            kinds = self._json("getLawTypes", LegislatureTerm=term, SessionId=session)
            if not any(k["LawType"] == types[kind] and k["StartingChapter"] <= int(number) <= k["EndingChapter"] for k in kinds):
                continue
            rows = self._json("getLawGroup", legislatureTerm=term, sessionId=session, lawType=types[kind], startingChapter=number, endingChapter=number)
            row = next((r for r in rows if str(r["ChapterNumber"]) == number and r["LegislatureNum"] == term), None)
            if row is None:
                continue
            if not row["DocumentId"]:
                return "", session
            page = fetch(self.state, f"{LAWS}breeze/Law/getDocById/?{urlencode({'docId': row['DocumentId']})}", ttl_s=KEPT_S)
            text = _law.pdf_text(page.body) if page.status == 200 and page.body.startswith(b"%PDF") else ""
            if not re.search(r"STATE OF MAINE", text):
                self.broken(page, "no act")
            return re.sub(r"^[ \t]*(?:Page \d+ - \S+|PART [A-Z]+)[ \t]*$", "", text, flags=re.M), session
        return "", ""

    def _general(self, year: str) -> tuple[dict[str, str], dict[str, str]]:
        """(session -> the general day on which its acts start, chapter of a revisor's report -> its address), as the Revisor lists them."""
        term = _legislature(year)
        ending = "th" if term % 100 in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(term % 10, "th")
        page = fetch(self.state, f"{ROOT}/ros/LOM/LOM{term}{ending}/otherDocuments.html")
        if page.status == 404:
            return {}, {}
        if page.status != 200:
            self.broken(page, "no list of days")
        body = page.body.decode("utf-8", "replace")
        words = flat(re.sub(r"<[^>]+>", "", re.sub(r"(?s)<!--.*?-->", "", body)))
        days = {f"{kind[0]}{n}": us_dates(day)[0] for n, kind, day in re.findall(rf"(\d)(?:st|nd|rd|th) (Regular|Special) Session: ({_DAY})", words)}
        reports = dict(re.findall(rf"Revisor's Rpt {year} Ch\. (\d+) - <a href=\"(https://legislature\.maine\.gov/doc/\d+)\"", body))
        return days, reports

    def _dated(self, c: Change, history: str) -> Change:
        """An act with the day it was made and the day it starts, as far as the source tells them."""
        kind, year, number = c.key.split("-")
        parts = _parts(history, c.key)
        if kind == "rr":  # chapter 1 is the report of the first year, chapter 2 that of the second
            made = str(int(year) + (number == "2"))
            address = self._general(year)[1].get(number, "") if number in "12" else ""
            page = fetch(self.state, address, ttl_s=KEPT_S) if address else None
            text = _law.pdf_text(page.body) if page and page.status == 200 and page.body.startswith(b"%PDF") else ""
            named = re.search(rf"REVISOR.S REPORT {year}\s+Chapter {number}\b", text)
            own = [w for n, w in sections_of_act(text) if re.match(r"(?:Effective date|Retroactiv)", w) and (not parts or n.rpartition("-")[0] in {"", *parts})]
            return replace(c, made=made, starts=f"{made}1001" if named and not own else "", page=address or c.page, text="")
        text, session = self._act(c.key)
        signed, starts = start_of(text, parts, self._general(year)[0].get(session, "")) if text else ("", "")
        made = signed or (str(int(year) + 1) if session[-1:] != "1" else year)
        return replace(c, made=made, starts=starts, page=f"{LAWS}#Law/{_legislature(year)}/{session}/{_KINDS[{'pl': 'PL', 'psl': 'P&SL', 'ib': 'IB'}[kind]][0]}/{number}" if session else c.page)

    def _itself(self, history: str, day: str) -> tuple[str, str]:
        """(why a part that repealed itself leaves a day open, what is only told). `history` is the note on that part."""
        acts = changes(history)
        maker = acts[-1] if acts else None
        text = self._act(maker.key)[0] if maker and maker.key[:2] != "rr" else ""
        days = set(re.findall(rf"\bThis (?:sub)?(?:section|paragraph|subparagraph|chapter) is repealed(?: on)? ({_DAY})", flat(text)))
        if len(days) == 1:
            over = us_dates(days.pop())[0]
            return (f"a part of it repealed itself on {_law._iso_date(over)}, and the site no longer has its words ({history})" if day < over else ""), ""
        told = f"a part of the section repealed itself on a day that is not told ({history}): on {_law._iso_date(day)} it can still have been there"
        return ("", told) if maker and int(maker.made) + SELF_REPEAL < int(day[:4]) else (told, "")

    # ---------------- a day ----------------

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        pages = [(p, self._root(p)) for p in self._pages()]
        histories = [self._text(p, held, days[0])[4] for p, held in pages]
        dates: dict[str, Change] = {}
        for history in histories:
            for c in to_read(changes(history), days, MAX_DATED):
                if c.key not in dates:
                    dates[c.key] = self._dated(c, history)
        return {d: self._on(d, pages, dates) for d in days}

    def _on(self, day: str, pages: list[tuple[Page, Any]], dates: dict[str, Change]) -> list[Wording]:
        about = f"{self.label}, {_law._iso_date(day)}"
        found = [self._text(p, held, day) for p, held in pages]
        if odd := next((f for f in found if f[2]), None):
            return [unknown(f"{about}: the site marks the section or a part of it with something other than a plain day: {odd[2][:200]!r}. Read {odd[3].page.url}", title=odd[3].title, notes=odd[3].notes, changes=tuple(changes(odd[4])), page=odd[3].page)]
        held = [f for f in found if (not f[0] or f[0] <= day) and (not f[1] or day < f[1])]
        there = [f for f in held if not f[3].gone]
        if len(there) > 1:
            return [unknown(f"{about}: the site has {len(there)} texts with this number. Look at {' and '.join(f[3].page.url for f in there)}", page=there[0][3].page)]
        first, end, _, text, history = (there or held or found)[0]
        acts = [dates.get(c.key) or in_second_year(c, day) for c in changes(history)]
        if not held:
            if end and end <= day:
                return [absent("not_in_force", f"the site says that it was over on {end}", title=text.title, notes=text.notes, page=text.page)]
            if len(found) == 1 and history.partition(")")[0].endswith("(NEW") and len({c.made[:4] for c in acts}) == 1:
                return [absent("not_yet_in_force", f"it starts on {first}", title=text.title, notes=text.notes, page=text.page)]
            return [unknown(f"{about}: the site has only words that start later, on {first}. Look at {self.link}", title=text.title, notes=text.notes, page=text.page)]
        if first and acts:  # the mark gives the day on which its last act started
            acts = [*acts[:-1], replace(acts[-1], starts=first)]
        acts = self._moved(acts, history)
        # A change that starts after the day of the site has a mark at each of its texts, and these were left out above.
        marked = any("VARYING" in x for x in held[0][3].page.body.decode("utf-8", "replace").split("\n"))
        missing = tuple(c.key for c in acts if marked and c.starts > max(self.current, day))
        for note in (n.removeprefix("a part that is gone: ") for n in text.notes if n.startswith("a part that is gone: ")):
            stops, told = self._itself(note, day) if day < self.current else ("", "")
            if stops:
                return [unknown(f"{about}: {stops}", title=text.title, notes=text.notes, changes=tuple(acts), page=text.page)]
            text = replace(text, notes=(*text.notes, told)) if told else text
        # The site marks each text that starts later than its own day, so the acts behind the other ones had started by then.
        sure = {c.key: self.current for c in acts}
        told = tuple(n for n in text.notes if "repealed itself on a day" in n or re.match(r"\W*REVISOR.S NOTE", n))
        begins = history.partition(")")[0].endswith("(NEW") and not re.search(r"\((?:RAL|RNU)\)", history)
        return [prove(self, day, replace(text, notes=tuple(n for n in text.notes if n not in told)), acts, begins=begins, missing=missing, sure=sure, told=told)]

    @staticmethod
    def _moved(acts: list[Change], history: str) -> list[Change]:
        """An act that the history has only as (AFF) can have moved the start of an act before it, so that one is not known any more."""
        what: dict[str, set[str]] = {}
        for m in _ITEM.finditer(history):
            what.setdefault(f"{m['kind'].lower().replace('&', '')}-{m['year']}-{m['number']}", set()).add(m["what"])
        out = list(acts)
        for n, c in enumerate(acts):
            if what.get(c.key) == {"AFF"}:
                out[:n] = [replace(x, starts="") if int(c.made[:4]) - int(x.made[:4]) <= 3 else x for x in out[:n]]
        return out

    def stale(self, day: str) -> str:
        return f"the site says that its statutes are current through {_law._iso_date(self.current)}: a later act can be missing" if self.current and day > self.current else ""

    def act_text(self, change: Change) -> str | None:
        text, _ = self._act(change.text)
        return text.partition("\nEmergency clause.")[0] or None

    def rules(self, words: str) -> tuple[list[tuple[str, str]], list[str]]:
        """The sections of an act are "Sec. 4." or "Sec. B-15.": of an act with parts only those that change the section count."""
        found = sections_of_act(words)
        mine = {n.rpartition("-")[0] for n, w in found if re.match(rf"{re.escape(self.act)} MRSA .*?§ ?{re.escape(self.section)}(?![\w-])", w[:200])}
        found = [(n, w) for n, w in found if not mine or n.rpartition("-")[0] in {"", *mine}]
        rules, others = rules_of("\n".join(f"Section {n}. {w}" for n, (_, w) in enumerate(found, 1)), self.section)
        return [(found[int(n) - 1][0], w) for n, w in rules], [found[int(n) - 1][0] for n in others]

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """The site looks through the text, in one title when the first word is its number."""
        first, _, rest = query.partition(" ")
        title, words = (first.upper(), rest) if rest and re.fullmatch(state.act, first, re.I) else ("", query)
        body = urlencode({"querytext": words, "title": title, "section": "", "Submit": "Search"}).encode()
        page = fetch(state, f"{SITE}search.asp", body=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
        text = page.body.decode("cp1252", "replace")
        if page.status != 200 or "Searching Maine Revised Statutes" not in text:
            die(f"the search of the Maine statutes gave no usable answer for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        rows: dict[str, dict[str, str]] = {}
        for href, name in re.findall(r'class="result_title" href="/legis/statutes/([^"]+)">(.*?)</a>', text, re.S):
            named = re.fullmatch(r"Title (\S+), \W*([\w-]+):\W*(.*)", flat(re.sub(r"<[^>]+>|&nbsp;", " ", name)))
            if named and re.fullmatch(state.act, named[1]) and re.fullmatch(state.section, named[2]):
                rows.setdefault(f"{state.code}/{named[1]}/{named[2]}", {"id": f"{state.code}/{named[1]}/{named[2]}", "title": f"{named[1]} M.R.S. § {named[2]}: {named[3]}", "citation_url": f"{SITE}{href}"})
        return list(rows.values())


def _short(m: re.Match[str]) -> str:
    """12/31/27 as a day. The marks speak of days that are near."""
    return f"20{m['y']}{int(m['m']):02d}{int(m['d']):02d}"


def _walk(e: Any, lines: list[str], parts: list[str]) -> None:
    """The lines of a part of the page, each block on its own line, and the notes on what happened to it."""
    held = [e.text or ""]

    def close() -> None:
        if (words := flat("".join(held))) and not re.fullmatch(r"\(?[\dA-Za-z-]+[.)](?: \(REPEALED\))?", words):  # a letter without words was repealed
            lines.append(words)
        held.clear()

    for child in e:
        if not isinstance(child.tag, str):
            pass
        elif _of(child, "bhistory"):
            if note := flat(child.text_content()):
                parts.append(note.strip("[]"))
        elif child.tag in ("div", "p", "li", "ul", "ol"):
            close()
            _walk(child, lines, parts)
        elif child.tag == "table":
            close()
            lines.extend(" | ".join(flat(c.text_content()) for c in row.iter("td", "th")) for row in child.iter("tr"))
        elif child.tag == "img":
            held.append("[IMAGE: see the page]")
        else:
            held.append(child.text_content())
        held.append(child.tail or "")
    close()
