"""Utah: the versions of a section since 2014, each a file with its first and last day, from the site of the Legislature.

The page of a section names the version of today and those to come, and a second list the earlier ones with their last day. Some
versions in that list never took effect: they were replaced before their first day. The two days in the name of a file come in no
fixed order, so the first day is read in the file (`effdate`). The site asks for ten seconds between two requests: files whose name
holds only later days than the one asked for are not opened. Only the version of today names the act that made it.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from functools import cached_property
import json
import re
from typing import Any
from urllib.parse import quote

from lxml import etree

from fazan import _law
from fazan._http import EXIT_UPSTREAM, die
from fazan.us_states import TOOL, Change, Page, Reader, Wording, absent, fetch, flat, unknown
from fazan.us_states_table import State

SITE = "https://le.utah.gov/"
OLDER = f"{SITE}UtahCode/historicalajax.jsp?section="
SEARCH = f"{SITE}servlet/solrproxy9"
LAWS = f"{SITE}documents/laws-recent.htm"
BEFORE = "18000101"  # stands in a name for "before the records begin"
_ROW = re.compile(r'<li><a href="[^"]*?oc=(/xcode/[\w/.-]+)\.html"[^>]*>\s*\((\w+) (\d{1,2}/\d{1,2}/\d{4})\)\s*</a>(.*?)</li>', re.S)
_NOW = re.compile(r"\['([\w.-]+)\.html','([^']*)','[^']*'\]")


def _day(text: str) -> str:
    return datetime.strptime(text.strip(), "%m/%d/%Y").strftime("%Y%m%d")


def _got(state: State, url: str, sign: bytes, **how: Any) -> Page:
    """An answer that holds a sign, or that is a plain "not found" (404)."""
    bad = lambda body, headers=None: None if sign in body else "a page in another form"  # noqa: E731
    page = fetch(state, url, check=bad, **how)
    if page.status != 404 and (why := f"HTTP {page.status}" if page.status != 200 else bad(page.body)):
        die(f"the site of the Utah Code gave {why} for {url}. This does not say whether the section exists; try again later", EXIT_UPSTREAM, tool=TOOL)
    return page


@dataclass(frozen=True)
class Entry:
    """A version in one of the two lists."""

    path: str  # its address without the ending
    how: str  # Superseded, Repealed, Renumbered; "" for one of today or to come
    ends: str  # "" when the list gives none
    after: str = ""  # what the list says behind it: "Renumbered to 10-20-102"
    starts: str = ""  # of a version to come

    @property
    def named(self) -> tuple[str, str]:
        found = re.search(r"_(\d{8})(\d{8})", self.path)
        return (found[1], found[2]) if found else ("", "")


@dataclass(frozen=True)
class Text:
    begins: str  # "" before the records begin, "?" when the source does not say it
    ends: str
    clash: str
    title: str
    lines: tuple[str, ...]
    histories: tuple[tuple[str, str, str], ...]  # words, session, chapter
    page: Page

    def covers(self, day: str) -> bool:
        return self.begins <= day and (not self.ends or day < self.ends)


def _lines(section: Any) -> list[str]:
    """The words, a line for each numbered part."""

    def walk(e: Any) -> str:
        if not isinstance(e.tag, str) or e.tag in ("effdate", "enddate", "histories") or e.tag == "catchline" and e.getparent() is section:
            return ""
        if e.tag == "img":
            return " [IMAGE: see the page] "
        inner = (e.text or "").replace("\n", " ") + "".join(walk(c) + (c.tail or "").replace("\n", " ") for c in e)
        if e.tag == "subsection":
            number = re.search(r"\([^()]*\)$", e.get("number") or "")
            return f"\n{number[0] if number else e.get('number') or ''} {inner.lstrip(' ')}\n"
        if e.tag in ("td", "th"):
            return " ".join(inner.split()) + " | "
        return "\n" if e.tag in ("eol", "br") else f"\n{inner}\n" if e.tag in ("tr", "table", "p") else " " if e.tag == "tab" else inner

    return [line for part in walk(section).split("\n") if (line := flat(part).removesuffix(" |").strip())]


class Section(Reader):
    @cached_property
    def _place(self) -> tuple[str, str]:
        """(folder, name of the section in it): 41-6a-502 is xcode/Title41/Chapter6a/ and 41-6a-S502."""
        title, chapter, number = self.section.split("-")
        return f"{SITE}xcode/Title{title}/Chapter{chapter}/", f"{title}-{chapter}-S{number}"

    @property
    def link(self) -> str:
        return "".join(self._place) + ".html"

    @cached_property
    def _entries(self) -> tuple[list[Entry], list[Entry]]:
        """(the earlier versions, the oldest end first, those of today and to come)."""
        page = _got(self.state, self.link, b"var versionArr = [")
        now = []
        if page.status == 200:
            listed = re.search(r"var versionArr = \[(.*?)\];", page.body.decode("utf-8", "replace"), re.S)
            now = [Entry(self._place[0].removeprefix(SITE[:-1]) + m[1], "", "", starts=_day(m[2].removeprefix("Effective ")) if m[2].startswith("Effective ") else "") for m in _NOW.finditer(listed[1])] if listed else []
            if not listed or len(now) != listed[1].count("['"):
                self.broken(page, "a list of versions in a new form")
        older = _got(self.state, f"{OLDER}{self.section}&date=", f"Results for {self.section}:".encode())
        said = older.body.decode("utf-8", "replace")
        old = sorted((Entry(m[1], m[2], _day(m[3]), flat(re.sub(r"<[^>]+>", " ", m[4]))) for m in _ROW.finditer(said)), key=lambda e: e.ends)
        none = "No historical versions found" in said
        if older.status != 200 or len(old) != said.count("<li>") - none or not old and not none:
            self.broken(older, "a list of earlier versions in a new form")
        if not old and not now:
            if page.status == 404:
                self.missing()
            self.broken(page, "neither a text nor earlier versions")
        return old, now

    def _of(self, e: Entry) -> Text:
        held = self.__dict__.setdefault("_texts", {})
        if e not in held:
            page = _got(self.state, f"{SITE[:-1]}{e.path}.xml", b"<section ")
            try:
                root = etree.fromstring(page.body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)) if page.status == 200 else None
            except etree.XMLSyntaxError:
                root = None
            if root is None or root.tag != "section" or (root.get("number") or "").lower() != self.section.lower():
                self.broken(page, "no text of the section")
            histories = tuple((flat("".join(h.itertext())), h.xpath("string(modchap/@sess)"), h.xpath("string(modchap)")) for h in root.iterfind("histories/history"))
            begins, ends = (_day(x) if (x := root.findtext(tag)) and x.strip() else "" for tag in ("effdate", "enddate"))
            late = [h for h, *_ in histories if any(year >= self.state.first[:4] for year in re.findall(r"\b(?:19|20)\d\d\b", h))]
            if not begins and (e.named != (BEFORE, BEFORE) or late):
                begins = "?"
            lines = _lines(root)
            if not lines:
                self.broken(page, "a section without words")
            held[e] = Text(begins, ends or e.ends, f"{ends} and {e.ends}" if ends and e.ends and ends != e.ends else "", flat("".join(root.find("catchline").itertext())).rstrip(".") if root.find("catchline") is not None else "", tuple(lines), histories, page)
        return held[e]

    # -- a day

    def _changes(self, t: Text) -> tuple[Change, ...]:
        starts = t.begins if t.begins != "?" else ""
        if not t.histories:
            return (Change(f"the act that made the words of {_law._iso_date(starts)}, which the site does not name", f"ut-{starts}", starts, starts, LAWS),) if starts else ()
        out = []
        for words, session, chapter in t.histories:
            year = session[:4] or next(iter(re.findall(r"\b(?:19|20)\d\d\b", words)), "")
            if year:
                made_it = starts and int(starts[:4]) - 1 <= int(year) <= int(starts[:4])
                out.append(Change(f"Laws of Utah {year}, {words[0].lower()}{words[1:]}", f"ut-{session}-ch.{chapter}", year, starts if made_it else "", LAWS))
        return tuple(out)

    def _on(self, day: str) -> Wording:
        old, now = self._entries
        on = _law._iso_date(day)
        if day < self.state.first:
            return unknown(f"the site keeps the wordings since {_law._iso_date(self.state.first)}, and {on} is before it. Look for the older code at the Utah State Library, https://onlinelibrary.utah.gov")
        later = [e for e in old if e.ends > day] + now
        read = [(e, self._of(e)) for e in later if min(e.named) <= day and e.starts <= day]
        read = [(e, t) for e, t in read if not (t.ends and t.begins not in ("", "?") and t.ends <= t.begins)]  # never took effect
        page = read[0][1].page if read else None
        if day >= _law._today8():  # the page calls one version the current one, also when its file gives no first day
            read = [(e, replace(t, begins=day) if t.begins == "?" and e in now else t) for e, t in read]
        if doubt := next((t for _, t in read if t.clash or t.begins == "?"), None):
            why = f"two last days ({doubt.clash})" if doubt.clash else "no first day"
            return unknown(f"the site gives {why} for a version of {self.cite} that can hold on {on} ({doubt.page.url}). Look at {self.link}", page=doubt.page)
        held = [t for _, t in read if t.covers(day)]
        if len(held) > 1:
            return unknown(f"the site has {len(held)} versions of {self.cite} for {on}: {', '.join(t.page.url for t in held)}. Which one was the law is not proven", page=page)
        if held:
            t = held[0]
            mark = f"in force since {t.begins}" if t.begins else f"text of the act since {self.state.first}"
            return Wording("in_force", (mark,), title=t.title, lines=t.lines, notes=tuple(h for h, *_ in t.histories), changes=self._changes(t), page=t.page)
        return self._none(day, [e for e in old if e.ends <= day], later)

    def _none(self, day: str, earlier: list[Entry], later: list[Entry]) -> Wording:
        """No version covers the day: gone, not there yet, or a hole in the list."""
        on = _law._iso_date(day)
        if earlier:
            last = [e for e in earlier if e.ends == earlier[-1].ends]
            gone = next((e for e in last if e.how in ("Repealed", "Renumbered")), None)
            if gone:
                to = (re.search(r"\d\w*-\w+-[\w.]+", gone.after) or [""])[0]
                return absent(
                    "not_in_force", f"{gone.how.lower()} on {gone.ends}{f', now § {to}' if to else ''}",
                    open=(f"{self.label} was renumbered{f' to § {to}' if to else ''} on {_law._iso_date(gone.ends)}: compare the new number too",) if gone.how == "Renumbered" else (),
                )
            return unknown(f"the last version of {self.cite} before {on} ended on {_law._iso_date(earlier[-1].ends)}, and the site has none that follows it. Look at {self.link}")
        for e in later:  # the oldest that took effect
            t = self._of(e)
            if t.begins == "?" or t.clash:
                break
            if t.ends and t.ends <= t.begins:
                continue
            if any(re.match(r"Renumbered", h) for h, *_ in t.histories):
                return unknown(f"{self.cite} has its number since {_law._iso_date(t.begins)} only ({'; '.join(h for h, *_ in t.histories)}). What stood under the old number on {on} is to be compared by that number", page=t.page)
            sure = len(t.histories) == 1 and t.histories[0][0].startswith("Enacted")
            return absent("not_yet_in_force", f"the code has it from {t.begins}", page=t.page, open=() if sure else (f"{self.label} begins on {_law._iso_date(t.begins)}. Whether the rule stood under another number before, the site does not say",))
        return unknown(f"the site does not say when the oldest version of {self.cite} began. Look at {self.link}")

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        return {day: [self._on(day)] for day in sorted(days)}

    def act_text(self, change: Change) -> str | None:
        return None  # the session laws come as one large file a year

    def stale(self, day: str) -> str:
        year = _law._today8()[:4]
        if f"{year}0115" <= day and _law._today8() <= f"{year}0531":
            return f"the Legislature met from January {year}: an act of that session that began when it was signed can be missing. Look at {SITE}"
        return ""

    # -- search

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        """Sections with all the words, as the search of the site ranks them. It takes its parameters written for an address twice."""
        words = " ".join(re.findall(r"[\w'-]+", query))
        asked = {"defType": "edismax", "mm": "100%", "q": words, "fl": "title,url", "qf": "title^3 text", "pf": "title^4.5 text^3", "wt": "json", "fq": "category:Code", "start": "0", "rows": "40"}
        page = _got(state, SEARCH, b'"response"', params={k: quote(v, safe="") for k, v in asked.items()})
        try:
            docs = json.loads(page.body)["response"]["docs"]
        except (ValueError, KeyError, TypeError):
            die(f"the search of the Utah Code gave no usable answer (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        out = {}
        for d in docs:
            title, url = flat(str(d.get("title") or "")), str(d.get("url") or "")
            named = re.match(rf"({state.section})\s+(.*)", title)
            if named and re.fullmatch(rf"{SITE}xcode/Title\w+/Chapter\w+/[\w.-]+\.html", url):
                out.setdefault(named[1], {"id": f"{state.code}/{named[1].partition('-')[0]}/{named[1]}", "title": f"Utah Code § {named[1]}. {named[2]}", "citation_url": url})
        return list(out.values())
