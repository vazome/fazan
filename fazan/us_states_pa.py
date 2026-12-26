"""Pennsylvania: the consolidated statutes as they read today, with dated notes on every change.

The site keeps no earlier words. The history under a section gives each act and when it took effect, so today's words are proven
back to the last change and no further: for an earlier day the notes only tell what was changed since. A change that has not started
yet, or whose start is not given, leaves open what today's text shows. The older law outside the consolidated titles (cited "P.S.")
is not here.
"""
from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
import re
from typing import Any
from urllib.parse import quote, urlencode

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, die
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_table import State

SITE = "https://www.palegis.us/statutes/"
OLD = 30000  # three years, for YYYYMMDD: an act without a given start that is older than this is an open point, a younger one blocks
_DAY = r"[A-Z][a-z]+\.? \d{1,2}, \d{4}"
_ACT = re.compile(rf"(?P<day>{_DAY}), (?:(?P<special>\d*)(?:st|nd|rd|th)? ?Sp\. ?Sess\.[^,]*, )?P\. ?L\. ?(?P<page>\d+), (?:No\. ?(?P<number>\d+))(?P<rest>[^;]*)")
_ENACTED = re.compile(rf"Enactment\. (?:Unless otherwise noted, )?(?P<what>[^.]*?) (?:was|were) added (?P<day>{_DAY}), P\. ?L\. ?\d+, No\. ?(?P<number>\d+), effective (?P<when>[^.;]+)")


def starts(day: str, when: str) -> tuple[str, bool]:
    """(the day that "eff. 60 days", "eff. imd." or "eff. Jan. 1, 2027" means for an act of this day, whether it was counted here)."""
    when = flat(when).lower()
    if re.match(r"(?:imd|immediately)", when):
        return day, False
    if found := re.match(r"(?:in )?(\d+) (day|month|year)s?\b", when):
        first, n = date.fromisoformat(_law._iso_date(day)), int(found[1])
        if found[2] == "day":
            return (first + timedelta(days=n)).strftime("%Y%m%d"), True
        months = first.month - 1 + n * (12 if found[2] == "year" else 1)
        year, month = first.year + months // 12, months % 12 + 1
        return f"{year}{month:02d}{min(first.day, monthrange(year, month)[1]):02d}", True
    dates = us_dates(when.title())
    return (dates[0], False) if len(dates) == 1 else ("", False)


def changes(history: str) -> tuple[tuple[Change, bool], ...]:
    """The acts in a history such as "(Dec. 9, 2002, P.L.1759, No.218, eff. 60 days; ...)", each with whether its start was counted here."""
    out = []
    for m in _ACT.finditer(history):
        made = us_dates(m["day"])[0]
        when = re.search(r"\beff\. ?(.*)$", flat(m["rest"]).rstrip(")"))
        start, counted = starts(made, when[1]) if when else ("", False)
        out.append((_change(made, m["number"], start, m["special"]), counted))
    return tuple(out)


def _change(made: str, number: str, start: str, special: str | None = None) -> Change:
    session = "0" if special is None else special or "1"
    page = f"{SITE}unconsolidated/law-information/view-statute?{urlencode({'txtType': 'HTM', 'SessYr': made[:4], 'ActNum': f'{int(number):04d}.', 'SessInd': session})}"
    name = f"Act {int(number)} of {made[:4]}" + (f", special session {session}" if session != "0" else "")
    return Change(name, name.replace(",", "").replace(" ", "-"), made, start, page, page.replace("?", "?iFrame=true&"))


class Section(Reader):
    def __init__(self, state: State, act: str, section: str) -> None:
        super().__init__(state, act, section)
        number = re.fullmatch(r"(\d+[A-Z]?)(\d\d)(?:\.(\d+))?", section)
        if number is None:  # § 7 of a title without chapters
            self.missing()
        self.chapter = number[1]
        self.place = {"ttl": act, "div": "0", "chpt": number[1], "sctn": str(int(number[2])), "subsctn": number[3] or "0"}

    def _address(self, place: dict[str, str]) -> str:
        return f"{SITE}consolidated/view-statute?{urlencode({'txtType': 'HTM', **place})}"

    @property
    def link(self) -> str:
        return self._address(self.place)

    def missing(self) -> None:
        die(f"there is no {self.cite} in the consolidated statutes: look at {SITE}consolidated. Much law of Pennsylvania stands outside them, cited as P.S.", EXIT_NOT_FOUND, tool=TOOL)

    def _page(self, place: dict[str, str]) -> tuple[Any, Page]:
        """(the text part of a page, the page). None: the site says that there is no such section."""
        page = fetch(self.state, self._address(place).replace("?", "?iFrame=true&"))
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        held = next(iter(root.xpath("//div[@class='BodyContainer']")), None) if root is not None else None
        if held is None and not (root is not None and "could not be found" in flat(root.text_content())):
            self.broken(page, "no text")
        return held, page

    def _enacted(self) -> tuple[Change, bool] | None:
        """When the chapter was made, for a section that no act has changed since."""
        held, _ = self._page({"ttl": self.act, "div": "0", "chpt": self.chapter})
        if held is None:
            return None
        found = next((m for m in _ENACTED.finditer(flat(held.text_content())) if re.search(rf"\bChapter {self.chapter}\b", m["what"])), None)
        if found is None:
            return None
        made = us_dates(found["day"])[0]
        start, counted = starts(made, found["when"])
        return _change(made, found["number"], start), counted

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        held, page = self._page(self.place)
        if held is None:
            self.missing()
        lines, notes, title = self._parts(held, page)
        history = notes[0] if notes and _ACT.search(notes[0]) else ""
        dated = changes(history)
        added = bool(dated) and bool(re.search(rf"Act {dated[0][0].name.split()[1]} added (?:sections?|chapter|subchapter)\b", " ".join(notes[1:])))
        if not dated and (first := self._enacted()):
            dated, added = (first,), True
        return {d: [self._on(d, dated, added, {"title": title, "notes": tuple(notes), "changes": tuple(c for c, _ in dated), "page": page}, lines)] for d in days}

    def _parts(self, held: Any, page: Page) -> tuple[list[str], list[str], str]:
        """(lines, notes, title). A hidden mark such as 75c3804v divides the words from the notes."""
        lines: list[str] = []
        notes: list[str] = []
        named: list[str] = []
        under = lines
        for e in held.iter("div", "p", "tr", "img"):
            if e.tag == "div":
                if e.get("class") == "Comment" and re.fullmatch(r"\S+v", flat(e.text_content())):
                    under = notes
                continue
            if e.tag == "p" and any(up.tag == "tr" for up in e.iterancestors()):
                continue
            if e.tag == "img":
                under.append("[IMAGE: see the page]")
                continue
            words = " | ".join(flat(c.text_content()) for c in e.iter("td", "th")) if e.tag == "tr" else flat(e.text_content())
            if words.startswith("§") and under is lines:
                named.append(words)
            elif words:
                under.append(words)
        if len(named) != 1 or not re.match(rf"§ {re.escape(self.section)}\.(?!\d)", named[0]):
            self.broken(page, "more than one text, or another section,")
        return lines, notes, named[0].partition(f"{self.section}.")[2].strip().rstrip(".")

    def _on(self, day: str, dated: tuple[tuple[Change, bool], ...], added: bool, more: dict[str, Any], lines: list[str]) -> Wording:
        about = f"{self.label}, {_law._iso_date(day)}"
        if not dated:
            return unknown(f"{about}: the site shows only today's words, and no history from which to see since when they hold. Look at {self.link}", **more)
        first = dated[0][0]
        if added and day < first.starts:
            return absent("not_yet_in_force", f"{first.name} added it from {first.starts}", **more)
        after = [c for c, _ in dated if c.starts > day]
        if after:
            told = "; ".join(f"{c.name} ({c.when}): {self._what(c, more["notes"]).rstrip(".")}" for c in after)
            if all(c.starts > _law._today8() for c in after):
                return unknown(f"{about}: a change was made and starts later, and the site does not say whether its text already has it. {told}. Look at {self.link}", **more)
            return unknown(f"{about}: the site keeps only today's words, and the section was changed after that day. {told}. The words before a change can stand in the act that made it: {after[0].page}", **more)
        open_ones = [c for c, _ in dated if not c.starts and c.made <= day]
        if young := [c for c in open_ones if int(c.made) + OLD > int(day)] or [c for c, _ in dated if not c.starts and c.made > day]:
            return unknown(f"{about}: the history does not give the day on which {' and '.join(c.name for c in young)} took effect, so the words of this day are not proven. Read the notes at {self.link}, and the act at {young[0].page}", **more)
        last = max(c.starts for c, _ in dated if c.starts) if any(c.starts for c, _ in dated) else ""
        told = [f"the history gives no day for the start of {c.name}, which is more than three years older than {_law._iso_date(day)}: see whether it had started" for c in open_ones]
        edge = [c for c, counted in dated if counted and abs((date.fromisoformat(_law._iso_date(c.starts)) - date.fromisoformat(_law._iso_date(day))).days) <= 1]
        told += [f"the start of {c.name} was counted here from the day of the act ({_law._iso_date(c.made)}) and falls on {_law._iso_date(c.starts)}, a day beside this one: count it again" for c in edge]
        told += [f"the notes of the site say: {n[:400]!r}. Read it" for n in more["notes"][1:] if re.search(r"special provisions relating to (?:[\w ,]*\b)?(?:applicab|effective|transition|retroactiv|existing|savings?|continuation)", n, re.I)]
        if not lines or re.search(r"\((?:Repealed|Deleted by amendment|Reserved|Expired)\)$", more["title"], re.I):
            return absent("not_in_force", f"repealed or taken out{f' from {last}' if last else ''}", **more)
        mark = f"in force since {last}" if last else f"text of the act since {day}"
        return Wording("in_force", (mark,), lines=tuple(lines), open=tuple(told), **more)

    @staticmethod
    def _what(change: Change, notes: tuple[str, ...]) -> str:
        """What the notes say that an act changed."""
        number = change.name.split()[1]
        found = next((m[0] for n in notes if n.startswith(f"{change.made[:4]} ") and (m := re.search(rf"\bAct {number} (?:amended|added|repealed|carried|reenacted|deleted|renumbered|overlooked).*?\.(?=\s+[A-Z]|$)", n))), "")
        return found or "what it changed is not told"

    # -- the acts

    def act_text(self, change: Change) -> str | None:
        page = fetch(self.state, change.text)
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        held = next(iter(root.xpath("//div[@class='BodyContainer']")), None) if root is not None else None
        if held is None:
            if page.status == 404 or root is not None and "could not be found" in flat(root.text_content()):
                return None
            self.broken(page, "no act")
        return "\n".join(flat(p.text_content()) for p in held.iter("p"))

    # -- search

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        words = query.strip('" ')
        for asked in dict.fromkeys((f'"{words}"', words)):
            page = fetch(state, f"{SITE}consolidated/keyword-search-results?{urlencode({'keywords': asked}, quote_via=quote)}")
            root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
            if root is None or "consolidated statutes returned" not in flat(root.text_content()):
                die(f"the site of the Pennsylvania statutes gave no usable answer for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
            found: dict[str, dict[str, str]] = {}
            for link in root.xpath("//a[contains(@href, 'view-statute')]"):
                named = re.match(r"Section (\S+?)(?:\.0)? - Title (\d+) - (.+)", flat(link.text_content()))
                if named and re.fullmatch(state.section, named[1]):
                    code = f"{state.code}/{named[2]}/{named[1]}"
                    found.setdefault(code, {"id": code, "title": f"{named[2]} Pa.C.S. § {named[1]} ({named[3].capitalize()})", "citation_url": Section(state, named[2], named[1]).link})
            if found:
                return list(found.values())
        return []
