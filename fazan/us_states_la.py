"""Louisiana: the revised statutes and codes as they read today, with the acts that changed them.

The site finds a section by the form "View a Specific Law", so three requests are needed for one. The history under a section names
its acts, with a first day only when it is not the usual 1 August. The page of the state on an act gives the day for the others. So
today's words are proven back to the last change. The original act of an old section is not in its history: before the first act
listed the words are not known, and it is not said that there were none.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlencode

from fazan import _law
from fazan._http import EXIT_UPSTREAM, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, fetch, flat, unknown
from fazan.us_states_notes import KEPT_S, OLD, Text, dated, prove, to_date
from fazan.us_states_table import State

SITE = "https://legis.la.gov/legis/"
FORM = f"{SITE}LawSearch.aspx"
FIELD = "ctl00$ctl00$PageBody$PageContent$"
MAX_DATED = 8  # acts whose page is read for their start
FIRST_PAGE = 1997  # the first session with a page for each act
_POSTED = {"Content-Type": "application/x-www-form-urlencoded"}
_DAY = r"[A-Z][a-z]+\.? \d{1,2}, \d{4}"
_ACT = re.compile(r"Acts (?P<year>\d{4})(?:, (?P<extra>\d)(?:st|nd|rd|d|th) (?:Ex|Extraordinary)\.? ?Sess(?:ion|\.))?, No\. ?(?P<number>\d+)(?P<rest>[^;]*)")
_HISTORY = re.compile(r"^(?:Added by |Amended by |Redesignated |Acts \d{4}, )")
_REPEALED = re.compile(r"^(?:\[?(?:Repealed|Reserved|Blank|Expired|Terminated|Null)\b)", re.I)
_NOTE = re.compile(r"^\W*(?:NOTE\b|See Acts\b|This (?:Section|Article|Chapter|Part) (?:is |shall be )?(?:eff|repealed|terminat))", re.I)
_LIMITED = re.compile(rf"\b(?:until|through|eff(?:ective|\.)|terminat\w+|expires?|null and void)\b(?P<day>[^;.]*?{_DAY})?", re.I)


def changes(history: str) -> list[Change]:
    """The acts in a history such as "Acts 2006, No. 141, §1; Acts 2014, No. 163, §1, eff. May 22, 2014."."""
    out = []
    for m in _ACT.finditer(history):
        year, extra, number = m["year"], m["extra"], int(m["number"])
        told = re.findall(rf"\beff(?:ective|\.) ({_DAY})", m["rest"])
        # Some sections of an act can have a day of their own: then the last one counts, and none when a section has no day.
        whole = told and all(re.search(rf"\beff(?:ective|\.) {_DAY}", part) for part in m["rest"].split("§")[1:] if part.strip())
        page = f"{SITE}BillInfo.aspx?{urlencode({'s': f'{year[2:]}{extra}ES' if extra else f'{year[2:]}RS', 'b': f'ACT{number}', 'sbi': 'y'})}" if int(year) >= FIRST_PAGE else ""
        name = f"Acts {year}, No. {number}" + (f", special session {extra}" if extra else "")
        out.append(Change(name, f"acts-{year}{f'-{extra}es' if extra else ''}-{number}", year, max(d for x in told for d in us_dates(x)) if whole else "", page, page))
    return out


def _fields(page: Page, name: str) -> tuple[dict[str, str], Any]:
    """(the hidden fields of a page with a form, the page)."""
    root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
    held = {i.get("name"): i.get("value") or "" for i in root.xpath("//input[@type='hidden'][@name]")} if root is not None else {}
    if "__VIEWSTATE" not in held:
        die(f"the site of {name} gave no form for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return held, root


def _post(state: State, url: str, fields: dict[str, str]) -> Page:
    return fetch(state, url, body=urlencode(fields).encode(), headers=_POSTED)


class Section(Reader):
    through = ""  # "2025 First Extraordinary Session": how far the site has worked in the acts
    found = FORM

    @property
    def link(self) -> str:
        return self.found

    @property
    def label(self) -> str:
        return f"§ {self.section}" if self.act == "RS" else f"Article {self.section}"

    @property
    def cite(self) -> str:
        return f"La. R.S. {self.section}" if self.act == "RS" else f"Louisiana {self.law} art. {self.section}"

    def _open(self) -> Page:
        """The page of the section, by the form of the site."""
        page = fetch(self.state, FORM)
        held, root = _fields(page, self.state.name)
        told = re.search(r"Laws have been updated through the (\d{4} [\w ]*?Session)", flat(root.text_content()))
        if told is None:
            self.broken(page, "no word on how far it is updated")
        self.through = told[1]
        held, _ = _fields(_post(self.state, FORM, {**held, "__EVENTTARGET": f"{FIELD}ddlLawBodies", f"{FIELD}ddlLawBodies": self.act}), self.state.name)
        first, _, second = self.section.partition(":")
        numbers = {f"{FIELD}tbFirstNumber": first, **({f"{FIELD}tbSecondNumber": second} if second else {})}
        page = _post(self.state, FORM, {**held, "__EVENTTARGET": "", f"{FIELD}ddlLawBodies": self.act, **numbers, f"{FIELD}btnViewLaw": "View"})
        if page.status == 200 and b"The law was not found" in page.body:
            self.missing()
        if not re.search(r"/Law\.aspx\?d=\d+", page.url):
            self.broken(page, "no section")
        self.found = f"{SITE}Law.aspx?d={re.search(r'd=(\d+)', page.url)[1]}"
        return page

    def _text(self, page: Page) -> tuple[Text, list[Change], bool, tuple[str, ...]]:
        """(the text, its acts, whether the first act brought it in, the notes of the site, which can limit it)."""
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        named = flat("".join(root.xpath("//span[contains(@id, 'LabelName')]//text()"))) if root is not None else ""
        held = next(iter(root.xpath("//span[contains(@id, 'LabelDocument')]")), None) if root is not None else None
        if named.upper() != f"{self.act} {self.section}" or held is None:
            self.broken(page, "another section or no text")
        lines: list[str] = []
        for e in held.iter("p", "tr", "img", "pre", "li"):
            if any(up.tag in ("tr", "p", "li") for up in e.iterancestors()) and e.tag != "img":
                continue
            words = "[IMAGE: see the page]" if e.tag == "img" else " | ".join(flat(c.text_content()) for c in e.iter("td", "th")) if e.tag == "tr" else flat(e.text_content())
            if words:
                lines.append(words)
        if not lines:
            self.broken(page, "no text")
        number = re.escape(self.section.partition(":")[2] or self.section)
        start = next((n for n, line in enumerate(lines) if re.match(rf"(?:§|Art\.|Article)\s*{number}\.", line)), -1)
        if start < 0 or sum(bool(re.match(rf"(?:§|Art\.|Article)\s*{number}\.(?!\d)", line)) for line in lines) != 1:
            if start < 0:
                self.broken(page, "no text with the number of the section")
            return Text("", (), (), page), [], False, ("it has more than one text with this number, effective on different days",)
        title = re.sub(rf"^(?:§|Art\.|Article)\s*{number}\.\s*", "", lines[start])
        body = lines[start + 1 :]
        # What stands before the number are the names of the parts of the law.
        notes: list[str] = []
        remarks: list[str] = []
        while body and (_HISTORY.match(body[-1]) or _NOTE.match(body[-1])):
            (remarks if _NOTE.match(body[-1]) else notes).insert(0, body.pop())
        remarks += [line for line in body if _NOTE.match(line)]
        body = [line for line in body if not _NOTE.match(line)]
        if _REPEALED.match(title):
            return Text("", (), (title, *notes, *remarks), page, True), changes(title), False, ()
        if self.act != "RS" and not body:  # an article whose words stand on the line of its number
            title, body = "", [title]
        acts = changes(" ".join(notes))
        begins = bool(notes) and notes[0].startswith("Added by ")
        return Text(title.rstrip("."), tuple(body), (*notes, *remarks), page), sorted(acts, key=lambda c: c.made), begins, tuple(remarks)

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        text, acts, begins, remarks = self._text(self._open())
        starts: dict[str, str] = {}
        for day in days:
            for c in to_date(acts, day)[:MAX_DATED]:
                if c.key not in starts and c.page:
                    starts[c.key] = self._start(c)
        acts = dated(acts, starts)
        return {d: [self._on(d, text, acts, begins, remarks)] for d in days}

    def _on(self, day: str, text: Text, acts: list[Change], begins: bool, remarks: tuple[str, ...]) -> Wording:
        """A note that a text or a part of it holds from or until a day leaves the days before that day, and three years after it, open."""
        for said in remarks:
            for m in _LIMITED.finditer(said):
                if not m["day"] or us_dates(m["day"])[-1] > f"{int(day) - OLD}":
                    return unknown(f"{self.label}, {_law._iso_date(day)}: the site notes at the text: {said[:300]!r}. So it can be another one on this day. Read {self.link}", title=text.title, notes=text.notes, changes=tuple(acts), page=text.page)
        told = tuple(f"the site notes: {said[:300]!r}. Read what it names" for said in remarks)
        return prove(self, day, text, acts, begins=begins, told=told)

    def _bill(self, change: Change) -> tuple[Any, Page]:
        page = fetch(self.state, change.page, ttl_s=KEPT_S)
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        words = flat(root.text_content()) if root is not None else ""
        number = change.key.rpartition("-")[2]
        if not re.search(rf"\bAct (?:No\. )?{number}\b", words) or f"{change.made} " not in flat("".join(root.xpath("//span[contains(@id, 'LabelSession')]//text()"))) + " ":
            self.broken(page, "no act")
        return root, page

    def _start(self, change: Change) -> str:
        """The first day by the page of the act, "" when it says "See Act" or nothing."""
        root, _ = self._bill(change)
        days = set(re.findall(r"Effective date:? (\d{1,2})[/-](\d{1,2})[/-](\d{4})\.", flat(root.text_content())))
        month, day, year = next(iter(days)) if len(days) == 1 else ("", "", "")
        return f"{year}{month:0>2}{day:0>2}" if year else ""

    def stale(self, day: str) -> str:
        return f"the site says that its laws are updated through the {self.through} and goes on with the later acts one by one: one that already holds can be missing" if self.through and day >= f"{int(self.through[:4]) + 1}0101" else ""

    def act_text(self, change: Change) -> str | None:
        root, _ = self._bill(change)
        number = change.key.rpartition("-")[2]
        found = next((a.get("href") for a in root.xpath("//a[contains(@href, 'ViewDocument.aspx?d=')]") if re.search(rf"\bAct(?: {number})?$", flat(a.text_content()))), None)
        if found is None:
            return None
        page = fetch(self.state, f"{SITE}{found.rpartition('/')[2]}", ttl_s=KEPT_S)
        words = _law.pdf_text(page.body) if page.status == 200 and page.body.startswith(b"%PDF") else ""
        if not words:
            self.broken(page, "no act")
        # Lines are numbered in the margin of some acts, and each page repeats the number of the bill.
        words = re.sub(r"^[ \t]*(?:\d{1,2}|Page \d+ of \d+|ENROLLED|(?:HB|SB) NO\. \d+)[ \t]*$", "", words, flags=re.M)
        return re.split(r"^\s*(?:SPEAKER OF THE HOUSE|PRESIDENT OF THE SENATE)", words, flags=re.M)[0]

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        page = fetch(state, FORM)
        held, root = _fields(page, state.name)
        names = {flat(label.text_content()): label.get("for") for label in root.xpath("//label[contains(@for, 'cbLaws')]")}
        boxes = {names[n].rpartition("_")[2]: "on" for _, (n, *_) in state.codes.items() if n in names}
        fields = {**held, **{f"{FIELD}cbLaws${n}": on for n, on in boxes.items()}, f"{FIELD}ddlLawBodies": "RS", f"{FIELD}tbText": query, f"{FIELD}btnSearchText": "Search"}
        page = _post(state, f"{SITE}LawSearchList.aspx", fields)
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        if not boxes or root is None or "in this list" not in flat(root.text_content()) and "Search for" not in flat(root.text_content()):
            die(f"the site of Louisiana gave no usable answer to the search (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        found: dict[str, dict[str, str]] = {}
        for a in root.xpath("//a[@href]"):
            if not (number := re.fullmatch(r"law\.aspx\?d=(\d+)", a.get("href"), re.I)):
                continue
            words, address = flat(a.text_content()), f"{SITE}Law.aspx?d={number[1]}"
            if address in found:  # the second link of a row has the name of the section
                found[address]["title"] += f": {words}"
            elif (named := re.fullmatch(r"([A-Z]+) (\S+)", words)) and named[1] in state.codes and re.fullmatch(state.section, named[2]):
                found[address] = {"id": f"{state.code}/{named[1]}/{named[2]}", "title": f"La. {words}", "citation_url": address}
        return list(found.values())
