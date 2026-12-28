"""Manitoba, for `ca_provinces`: the Continuing Consolidation of the Statutes. The page of an act has today's text, the day since when
it holds, and links to the text of each earlier period from about 2009 on. The pages have two layouts: a row for each subsection with
English and French side by side, and an older one in English. An archived text never has a change that was made later for the past."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin

from lxml import html as lxml_html

from fazan.ca_provinces import REWRITES, STARTS, Change, Editions, Page, Period, Unit, broken, day_of, flat, ranked, rows_of, words_of
from fazan.regions import Region

SITE = "https://web2.gov.mb.ca/laws/statutes/"
_NUMBER = re.compile(r"(\d+(?:\.\d+)*)(?:\s*(?:to|and|-|–)\s*(\d+(?:\.\d+)*))?\s*(\(.*)?$")
_ACT = re.compile(r"S\.M\. ?(\d{4})(?:-\d\d)?, c\. ?\d+[^;]*")
# What stands in the place of a section that was enacted and has not started: "Not yet proclaimed.", "[not proclaimed, but repealed by S.M. 2013, c. 54]"
_WAITS = re.compile(r"(?:(?:\([\w.]+\)(?: (?:to|and) \([\w.]+\))?)?\W*Not (?:yet )?(?:proclaimed|in force)\b[^;]{0,120}?)+\W*", re.I)
# The site puts an empty link for robots into the middle of words. It is not followed, and it is no part of the law.
_DECOY = re.compile(rb'<a href="/40x-page\.html">\s*</a>')
_HEADINGS = {"part", "partheading", "part_title", "centred1", "center", "division", "subdiv", "chapter", "title", "single", "hi", "notehead"}


def _doc(page: Page) -> Any:
    held = lxml_html.document_fromstring(_DECOY.sub(b"", page.body), parser=lxml_html.HTMLParser(encoding="utf-8"))
    found = held.xpath("//*[@id='content']")
    return found[0] if found else None


def _changes(node: Any, url: str) -> list[Change]:
    out = []
    for a in node.iter("a"):
        name = flat(words_of(a)).rstrip(" .;")
        if (told := _ACT.fullmatch(name)) and a.get("href"):
            address = urljoin(url, a.get("href"))
            out.append(Change(name, told[1], text=address.partition("#")[0], page=address))
    return out


class _Reading:
    def __init__(self, url: str) -> None:
        self.url = url
        self.found: list[dict[str, Any]] = []
        self.head = ""

    def start(self, number: str, rest: str) -> None:
        """A number of a section or a subsection: "7", "7(1.1)", "19 and 20"."""
        told = _NUMBER.fullmatch(flat(number))
        label = number if not told else f"{told[1]}-{told[2]}" if told[2] and not re.search(r"\band\b", number) else f"{told[1]} and {told[2]}" if told[2] else told[1]
        line = flat(f"{(told and told[3]) or ''} {rest}")
        if self.found and self.found[-1]["label"] == label:
            if self.head:
                self.found[-1]["notes"].append(f"heading: {self.head}")
        else:
            self.found.append({"label": label, "title": self.head, "lines": [], "notes": [], "changes": [], "out": False})
        self.head = ""
        self.line(line)

    def line(self, words: str) -> None:
        if words and self.found:
            lines = self.found[-1]["lines"]
            if lines and re.fullmatch(r"\([\w.]+\)|\d+\.", lines[-1]):  # a number on a line of its own belongs to the words behind it
                lines[-1] += f" {words}"
            else:
                lines.append(words)

    def paragraph(self, p: Any) -> None:
        kind = (p.get("class") or "").split()
        name = kind[0].lower() if kind else ""
        words = flat(words_of(p))
        if not words:
            return
        if name.startswith("secheading"):
            self.head = words
        elif p.tag in ("h1", "h2", "h3", "h4", "h5", "h6") or name in _HEADINGS:
            if told := re.match(r"((?:SCHEDULE|APPENDIX)(?: [A-Z\d]+(?=\s|$))?)\s*(.*)", words):
                self.found.append({"label": told[1].capitalize() if " " not in told[1] else told[1].split()[0].capitalize() + " " + told[1].split()[1], "title": told[2], "lines": [], "notes": [], "changes": [], "out": False})
            self.head = ""
        elif name in ("note", "end_note", "note2") and self.found:
            self.found[-1]["notes"].append(words)
            self.found[-1]["changes"] += _changes(p, self.url)
        elif spans := p.xpath("./span[contains(@class, 'secnum')] | self::p[contains(@class, 'sec_note')]/span[contains(@class, 'num')]"):
            number = flat(words_of(spans[0]))
            rest = flat((spans[0].tail or "") + "".join(words_of(x) + (x.tail or "") for x in spans[0].itersiblings()))
            self.start(number, rest)
            self.found[-1]["out"] = "sec_note" in kind
        elif len(p) == 1 and p[0].tag == "a" and re.search(r"f\.php#", p[0].get("href") or "") and not (p.text or p[0].tail or "").strip():
            self.start(words, "")  # the older layout: the number is a link to the French text, and the words follow
        elif (told := re.match(r"(\d+(?:\.\d+)*)(\(\d[\d.]*\))?\s+", words)) and not name and (self.head or self.found and told[2] and self.found[-1]["label"] == told[1]):
            self.start(told[0], words[told.end() :])  # the older layout again: a number without a link
        else:
            self.line(words)

    def units(self) -> list[Unit]:
        return [Unit(u["label"], u["title"], tuple(u["lines"]), tuple(u["notes"]), tuple(dict.fromkeys(u["changes"])), waiting=bool(_WAITS.fullmatch(" ".join(u["lines"]))), left_out=u["out"] or bool(u["lines"]) and u["lines"][0].startswith("NOTE")) for u in self.found]


def units_of(content: Any, url: str) -> list[Unit]:
    read = _Reading(url)
    rows = content.xpath(".//div[contains(@class, 'regcol-e')]")
    todo = rows or [content]

    def walk(node: Any) -> None:
        for child in node:
            if child.tag == "details":
                continue  # the history, the list of texts and the contents
            if child.tag == "table":
                if "xnote" in (child.get("class") or "") and read.found:
                    read.found[-1]["notes"].append(flat(" ".join(words_of(p) for p in child.iter("p"))))
                elif read.found:
                    for row in rows_of(child):
                        read.line(row)
            elif child.tag in ("p", "h1", "h2", "h3", "h4", "h5", "h6"):
                read.paragraph(child)
            elif isinstance(child.tag, str) and child.tag not in ("form", "input", "script", "style"):
                walk(child)

    for node in todo:
        walk(node)
    return read.units()


class Statute(Editions):
    limits = ("an earlier text of Manitoba's site does not show a change that was made later for the past. The end of each amending act says whether it is one",)

    @staticmethod
    def search(region: Region, query: str) -> list[dict[str, str]]:
        page = Statute.fetch(region, f"{SITE}index_ccsm.php")
        rows = []
        if page.status == 200:
            for a in lxml_html.document_fromstring(_DECOY.sub(b"", page.body), parser=lxml_html.HTMLParser(encoding="utf-8")).iter("a"):
                if found := re.fullmatch(r"ccsm/([a-z]\d+(?:-\d+)?)\.php\?lang=en", a.get("href") or ""):
                    rows.append({"id": f"{region.code}/{found[1]}", "title": flat(words_of(a)), "citation_url": urljoin(page.url, a.get("href"))})
        if not rows:
            broken(region, page, "no list of acts")
        return ranked(rows, query)

    def link(self, key: str = "") -> str:
        return f"{SITE}ccsm/{self.number}.php?lang=en" + (f"#{key}" if key[:1].isdigit() else "")

    def load(self) -> None:
        self.today = self.get(f"{SITE}ccsm/{self.number}.php", params={"lang": "en"})
        if self.today.status == 404:
            self.none()
        content = _doc(self.today) if self.today.status == 200 and self.today.body else None
        words = flat(content.text_content()) if content is not None else ""
        told = re.search(r"current as of ([A-Z][a-z]+ \d{1,2}, \d{4})\s*\.\s*It has been in effect since ([A-Z][a-z]+ \d{1,2}, \d{4})", words)
        self.units = units_of(content, self.today.url) if told else []
        if not told or not self.units:
            self.broken(self.today, "no usable text")
        self.covered, since = day_of(told[1]), day_of(told[2])
        named = lxml_html.document_fromstring(self.today.body, parser=lxml_html.HTMLParser(encoding="utf-8")).xpath("string(//meta[@name='ActEn']/@content)")
        if not re.search(rf"\bc\. {re.escape(self.number.replace('-', '.'))}$", named, re.I):
            self.broken(self.today, "the page of another act")
        self.title = named
        made = re.search(r"\(Assented to ([A-Z][a-z]+ \d{1,2}, \d{4})\)", words)
        self.made = day_of(made[1]) if made else ""
        self.periods = [Period(since, "", "")]
        for a in content.iter("a"):
            href = a.get("href") or ""
            if found := re.search(rf"/archive/{re.escape(self.number)}\((\d{{4}}-\d\d-\d\d)\)e?\.php\?df=(\d{{4}}-\d\d-\d\d)$", href):
                self.periods.append(Period(found[2].replace("-", ""), found[1].replace("-", ""), urljoin(self.today.url, href)))

    def edition(self, period: Period) -> tuple[Page, list[Unit]]:
        page = self.get(period.ref)
        content = _doc(page) if page.status == 200 and page.body else None
        told = re.search(r"was current from (\w+ \d{1,2}, \d{4}) to (\w+ \d{1,2}, \d{4})", flat(content.text_content())) if content is not None else None
        units = units_of(content, page.url) if told else []
        if not told or (day_of(told[1]), day_of(told[2])) != (period.first, period.last) or not units:
            self.broken(page, "no usable text of an earlier period")
        return page, units

    def rules(self, change: Change) -> list[Unit] | None:
        page = self.get(change.text)
        content = _doc(page) if page.status == 200 and page.body else None
        if content is None:
            return None
        return [u for u in units_of(content, page.url) if STARTS.search(u.title) and u.lines and not REWRITES.search(u.lines[0])]
