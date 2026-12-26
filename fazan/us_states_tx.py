"""Texas: the text of a section on any day since 2004, from the calls that the site of the Legislative Council makes itself.

They are not documented. A question they do not understand gets an empty list with HTTP 200, so a list without entries is a failure
of the site and never "no such section". The ids of a section can differ between two days, so the lists are asked for each day.
"""
from __future__ import annotations

from functools import cached_property
import json
import re
from typing import Any
from urllib.parse import quote

from lxml import html as lxml_html

from fazan import _law
from fazan._http import EXIT_UPSTREAM, die, info
from fazan.us import us_dates
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_table import State

API = "https://tcss.legis.texas.gov/api/"
SITE = "https://statutes.capitol.texas.gov/"
CODE_IDS = {
    "AG": 1, "AL": 2, "BC": 4, "BO": 32, "CP": 6, "CR": 7, "ED": 9, "EL": 10, "ES": 35, "FA": 11, "FI": 12, "GV": 13, "HS": 15, "HR": 14, "IN": 17, "LA": 18, "LG": 19, "NR": 21, "OC": 22, "PW": 26, "PE": 24,
    "PR": 25, "SD": 33, "TX": 28, "TN": 27, "UT": 29, "WA": 30,
}
MAX_CHAPTERS = 2  # of a search, whose sections are listed
_HISTORY = re.compile(r"(?:(?:Added|Amended|Reenacted|Redesignated|Renumbered|Transferred|Repealed|Text)\b.{0,80}\bActs \d{4}|Amended by:?$|Acts \d{4}, )")
_ACT = re.compile(r"Acts (?P<year>\d{4}), (?P<leg>\d+)\w\w Leg\.(?P<rest>.*?)(?=Acts \d{4}, |$)")
_LABEL = re.compile(r"(?:For )?text of (?:the )?\w+ (?:as|effective|before|after)\b|For expiration of\b", re.I)
_UNTIL = re.compile(r"\beffective (until|on|from)\b", re.I)


def _json(state: State, path: str, holds: type, **how: Any) -> tuple[Any, Page]:
    page = fetch(state, API + path, **how)
    try:
        found = json.loads(page.body) if page.status == 200 else None
    except ValueError:
        found = None
    if not isinstance(found, holds):
        die(f"the site of the Texas statutes gave no usable answer for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return found, page


def _listed(state: State, path: str) -> list[dict[str, str]]:
    """The entries of a list. The first is only the words "Select ...", and a list of nothing else is an error of the site."""
    found, page = _json(state, f"StatutesByDate/{path}", list)
    rows = [r for r in found if isinstance(r, dict) and r.get("url")]
    if not rows or not all(re.fullmatch(r"\d+\.\d+", str(r.get("value"))) for r in rows):
        die(f"the site of the Texas statutes gave an empty list for {page.url}; try again later", EXIT_UPSTREAM, tool=TOOL)
    return rows


def _sections(state: State, act: str, chapter: str, day: str) -> list[dict[str, str]]:
    """The sections of a chapter on a day; none when the code has no such chapter then."""
    on = _law._iso_date(day)
    held = next((r for r in _listed(state, f"GetChapters/{CODE_IDS[act]}/CH/{on}") if r["url"].upper() == chapter), None)
    return _listed(state, f"GetArtSecList/{CODE_IDS[act]}/{act}/{'AS' if act == 'CR' else 'SE'}/{held['value'].partition('.')[0]}/{on}") if held else []


def _words(e: Any) -> str:
    """The words of a paragraph, with the address of each link behind it in ⟦⟧."""
    out = e.text or ""
    for child in e:
        if child.tag == "img":
            out += " [IMAGE: see the page] "
        elif child.tag == "br":
            out += " "
        elif isinstance(child.tag, str):
            out += _words(child) + (f"⟦{child.get('href')}⟧" if child.tag == "a" and child.get("href") else "")
        out += child.tail or ""
    return out


def _paragraphs(root: Any) -> list[str]:
    out: list[str] = []
    for e in root.iter("p", "tr", "img"):
        if e.tag == "tr":
            out.append(" | ".join(flat(_words(cell)) for cell in e.iter("td", "th")))
        elif e.tag == "img":
            if not any(up.tag in ("p", "tr") for up in e.iterancestors()):
                out.append("[IMAGE: see the page]")
        elif not any(up.tag == "tr" for up in e.iterancestors()):
            out.append(flat(_words(e)))
    return [p for p in out if p]


_UNLINKED = re.compile(r"⟦[^⟧]*⟧")


def changes(history: str) -> tuple[Change, ...]:
    """The acts in the history of a section: "Acts 2019, 86th Leg., R.S., Ch. 629 (S.B. 1414), Sec. 1, eff. September 1, 2019."."""
    out = []
    for m in _ACT.finditer(history):
        rest = _UNLINKED.sub("", m["rest"])
        chapter = re.search(r"\b[Cc]h\. (\d+)", rest)
        bill = re.search(r"\((?:H|S)\.\w?\.?\w?\.? ?\d+\)", rest)
        starts = us_dates(rest[began.start() :]) if (began := re.search(r"\beff\. ", rest)) else []
        session = re.search(r"\b(R\.S\.|\d\w\w C\.S\.)", rest)
        leg = f"{m['leg']}{'th' if m['leg'][-2:-1] == '1' else {'1': 'st', '2': 'nd', '3': 'rd'}.get(m['leg'][-1], 'th')}"
        name = f"Acts {m['year']}, {leg} Leg." + (f", {session[1]}" if session else "") + (f", ch. {chapter[1]}" if chapter else "") + (f" {bill[0]}" if bill else "")
        # The older links name another host of the Legislature, which leads to this one.
        linked = re.search(r"⟦https?://(?:www\.legis\.state\.tx\.us|capitol\.texas\.gov)(/tlodocs/\w+/billtext/html/\w+\.HTM)⟧", m["rest"], re.I)
        address = f"https://capitol.texas.gov{linked[1]}" if linked else ""
        key = f"Acts-{m['year']}-{session[1].replace(' ', '') if session else ''}-ch.{chapter[1] if chapter else '?'}"
        out.append(Change(name, key, m["year"], starts[-1] if starts else "", address or SITE, address))
    return tuple(out)


class Section(Reader):
    @property
    def chapter(self) -> str:
        return self.section.partition(".")[0]

    @property
    def label(self) -> str:
        return f"{'Art.' if self.act == 'CR' else '§'} {self.section}"

    @property
    def cite(self) -> str:
        return f"Texas {self.law} {self.label}"

    @property
    def link(self) -> str:
        return f"{SITE}Docs/{self.act}/htm/{self.act}.{self.chapter}.htm#{self.section}"

    # -- the text

    def _of(self, day: str) -> list[Wording]:
        """The section on a day; empty when the code does not have it then."""
        rows = [r for r in _sections(self.state, self.act, self.chapter, day) if r["url"].upper() == self.section]
        return [self._body(r["value"], day, f"-no-{n}" if n > 1 else "") for n, r in enumerate(rows, 1)]

    def _body(self, value: str, day: str, part: str) -> Wording:
        found, page = _json(self.state, f"StatutesByDate/GetStatuteBody/{value.replace('.', '/')}/{_law._iso_date(day)}", dict)
        words = found.get("statuteBody")
        root = lxml_html.document_fromstring(words) if found.get("hadText") and isinstance(words, str) and words.strip() else None
        held = _paragraphs(root) if root is not None else []
        head = next((n for n, p in enumerate(held) if re.match(rf"(?:Sec|Art)\. ?{re.escape(self.section)}\.", p, re.I)), None)
        if head is None:
            self.broken(page, "no text")
        end = len(held)
        while end > head + 1 and _HISTORY.match(held[end - 1]):
            end -= 1
        said = " ".join(held[end:])
        lines, notes, doubts, told = [], [], [], []
        for p in (*held[:head], *held[head:end]):
            p = _UNLINKED.sub("", p)
            if not _LABEL.match(p):
                lines.append(p)
                continue
            notes.append(p)
            limit, dates = _UNTIL.search(p), us_dates(p)
            if limit and dates:
                if (day >= dates[-1]) if limit[1].lower() == "until" else (day < dates[-1]):
                    doubts.append(p)
            else:
                told.append(f"the site says of a part of {self.label}: {p!r}. Two acts can have given it two texts: see which one is about your case")
        title, lines = self._titled(lines)
        acts = changes(said)
        notes += [x for p in held[end:] if (x := _UNLINKED.sub("", p)) != "Amended by:"]
        more = {"title": title, "notes": tuple(notes), "changes": acts, "page": page, "part": part}
        if doubts:
            return unknown(f"the site gave {self.cite} for {_law._iso_date(day)} with a part that it dates otherwise ({'; '.join(doubts)}). Look at {self.link}", **more)
        if not re.search(r"\w", " ".join(lines)):
            return unknown(f"the site gave {self.cite} for {_law._iso_date(day)} without words. Look at {self.link}", **more)
        begun = [c.starts for c in acts if "" < c.starts <= day]
        mark = f"in force since {max(begun)}" if begun and all(c.starts for c in acts) else f"text of the act since {day}"
        return Wording("in_force", (mark,), lines=tuple(lines), open=tuple(dict.fromkeys(told)), **more)

    def _titled(self, lines: list[str]) -> tuple[str, list[str]]:
        """The title in capitals, which stands in one paragraph with the first words, and the lines without it."""
        at = next(n for n, p in enumerate(lines) if re.match(r"(?:Sec|Art)\. ", p, re.I))
        rest = lines[at].partition(self.section)[2].lstrip(". ") if self.section in lines[at] else re.sub(r"^\w+\. ?\S+\s*", "", lines[at])
        named = re.match(r"(?:\[[^\]]*\]\.? ?)?([^a-z]+?)\.(?=\s+(?:\(|[\"“]?[A-Z][a-z]|[\"“]?[A-Z]\s[a-z\"“])|\s*$)", rest)
        title = flat(named[1]) if named else ""
        return title, [p for p in (*lines[:at], flat(rest[named.end() :]) if named else rest, *lines[at + 1 :]) if p]

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        early = [d for d in days if d < self.state.first]
        found = {d: self._of(d) for d in days if d not in early}
        today = _law._today8()
        known = {**found, **({today: self._of(today)} if today not in found and not any(found.values()) else {})}
        if not any(known.values()):
            self.missing()
        for day in [d for d in found if not found[d]]:
            later = next((w[0] for d, w in sorted(known.items()) if d > day and w), None)
            if any(d < day and w for d, w in known.items()) and not later:
                found[day] = [absent("not_in_force", "no longer in the code")]
            elif later and later.changes and (began := min(c.about for c in later.changes)) > day:
                found[day] = [absent("not_yet_in_force", f"the code has it from {began}")]
            else:
                found[day] = [unknown(f"the code has no {self.label} on {_law._iso_date(day)}, and the history of the later text does not say why. It may have had another number: read the history")]
        for day in early:
            found[day] = [unknown(f"the site shows the law from {_law._iso_date(self.state.first)} on, and {_law._iso_date(day)} is before it. Look for the session laws in the Legislative Reference Library of Texas, https://lrl.texas.gov")]
        return dict(sorted(found.items()))

    # -- the acts

    def act_text(self, change: Change) -> str | None:
        page = fetch(self.state, change.text)
        if page.status == 404:
            return None
        root = _law._html_doc(page.body, page.headers) if page.status == 200 else None
        if root is None or "BE IT ENACTED" not in flat(root.text_content()):
            self.broken(page, "no act")
        for gone in root.xpath("//strike|//s|//del"):
            gone.drop_tree()
        return "\n".join(flat(row.text_content()) for row in root.iter("tr"))

    @cached_property
    def _through(self) -> tuple[str, int]:
        """(what the site says of its state, the year of the last session it has worked in, 0 when that cannot be read)."""
        page = fetch(self.state, f"{API}GetProperty/StatutesCurrentMsg")
        said = flat(page.body.decode("utf-8", "replace")) if page.status == 200 else ""
        year = re.search(r"statutes available on this website are current through [^.]*?(\d{4})\.", said)
        return (year[0] if year else ""), int(year[1]) if year else 0

    def stale(self, day: str) -> str:
        said, year = self._through
        if not year:
            return "the site did not say up to which session its text goes: a new act may be missing"
        following = year + 1 + year % 2  # the Legislature meets in January of each odd year
        if int(day[:4]) >= following:
            return f"{said[0].upper()}{said[1:]} A regular session began in January {following}: an act of it can already be law and missing here. Look at https://capitol.texas.gov"
        return ""

    # -- search

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """Chapters with the words side by side, else with all of them, and the sections of the first ones with a word in their title.
        The site lists chapters by the alphabet and by the page, so the name of a code in front ("property code late fee") helps."""
        only = next((code for code, (name, _) in state.codes.items() if query.lower().replace("&", "and").startswith(name.lower().replace("&", "and"))), "")
        words = re.findall(r"[\w'-]+", query[len(state.codes[only][0]) :] if only else query) or [query]
        rows: list[dict[str, str]] = []
        for asked in dict.fromkeys((f'"{" ".join(words)}"', " and ".join(words))):
            found, _ = _json(state, f"TCASSearch/GetPage/1/{only or 'ZZ'}/{quote(asked)}", list)
            rows = [r for r in found if r.get("DocumentCode") in CODE_IDS and re.search(r"\|\w+\.\w+&", str(r.get("DocViewer")))]
            if rows:
                break
        if len(rows) > 10 and not only:
            info("the site lists chapters by the alphabet, and more than its first page can have these words: put the name of a code first, such as `property code late fee`", tool=TOOL)
        has = lambda text: sum(bool(re.search(rf"\b{re.escape(w)}", text, re.I)) for w in words)  # noqa: E731
        rows.sort(key=lambda r: -has(r["Title"]))
        out: list[dict[str, str]] = []
        chapters: list[dict[str, str]] = []
        for r in rows:
            act, chapter = re.search(r"\|(\w+)\.(\w+)&", r["DocViewer"]).groups()
            title = re.sub(r"^.*? (?=CHAPTER )", "", flat(r["Title"]))
            chapters.append({"id": f"{state.code}/{act}", "title": f"Texas {state.codes[act][0]}, {title}", "citation_url": f"{SITE}Docs/{act}/htm/{act}.{chapter}.htm"})
            if len(chapters) <= MAX_CHAPTERS:
                held = [s for s in _sections(state, act, chapter.upper(), _law._today8()) if has(s["text"])]
                for s in sorted(held, key=lambda s: -has(s["text"])):
                    out.append({"id": f"{state.code}/{act}/{s['url']}", "title": f"Texas {state.codes[act][0]}, {flat(s['text'])}", "citation_url": f"{SITE}Docs/{act}/htm/{act}.{chapter}.htm#{s['url']}"})
        return [*out[:10], *chapters]
