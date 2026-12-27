"""Ontario, for `ca_provinces`: e-Laws. The page is built by a program in the browser, which asks an interface that answers with JSON:
the law of each period with its first and last day, and in each section of a statute the acts that changed it, with their days.
Regulations are kept the same way, without the days in each section. Provisions not in force are printed too, in classes with a Y."""
from __future__ import annotations

import json
import re
from typing import Any

from lxml import html as lxml_html

from fazan.ca_provinces import REWRITES, STARTS, Change, Editions, Page, Period, Unit, broken, day_of, flat, ranked, rows_of, words_of
from fazan.regions import Region

SITE = "https://www.ontario.ca"
API = f"{SITE}/laws/api/v2/legislation/en"
_NUMBER = re.compile(r"(\d+(?:\.\d+)*)\.?(?:\s*(?:[-–]|to)\s*(\d+(?:\.\d+)*)\b\.?)?(?=\s|\(|$)\s*")
# "2013, c. 3, s. 20." or "O. Reg. 562/17, s. 12." behind the words: where they come from, no part of them.
_CITED = re.compile(r"(?:(?<=[.;:,)”])|^)\s*((?:(?:R\.S\.O\. )?\d{4}, c\. ?[A-Z.]*\d+[^”]*?, (?:s|ss|Sched|Table)\.? .*|(?:O|R\.R\.O\. \d{4},) ?\.? ?Reg\. \d+(?:/\d+)?, (?:s|ss|Sched|Table)\.? .*))$")
_WHEN = re.compile(r"(.*?) ?-\s*(\d{1,2})/(\d{1,2})/(\d{4})$")
_HEADINGS = {"heading", "partnum", "toc", "line", "msonormal", "tocpartcenter", "tocheadcenter", "tocid", "headingx"}


def _json(page: Page) -> Any:
    try:
        return json.loads(page.body)
    except ValueError:
        return None


def _history(node: Any) -> list[Change]:
    """The acts in a line of "Section Amendments with date in force (d/m/y)"."""
    links = {flat(words_of(a)).strip(): a.get("href") or "" for a in node.iter("a")}
    out = []
    for told in flat(words_of(node)).split(";"):
        told = told.strip()
        pending = re.fullmatch(r"(.*?) ?- ?not in force", told)
        found = pending or _WHEN.fullmatch(told)
        if not found or "no effect" in told:
            continue
        name = found[1].strip()
        href = next((links[t] for t in links if t and (t == name or name.startswith(t))), "")
        year = re.match(r"\d{4}", name)
        starts = "" if pending else f"{found[4]}{int(found[3]):02d}{int(found[2]):02d}"
        out.append(Change(name, year[0] if year else starts[:4], starts, href if href.startswith("/laws/") else "", SITE + href if href.startswith("/laws/") else "", bool(pending)))
    return out


def _blocks(node: Any) -> Any:
    """Every paragraph and table, in order."""
    for child in node:
        if child.tag in ("p", "table"):
            yield child
        elif isinstance(child.tag, str):
            yield from _blocks(child)


class _Open:
    """A section while it is read."""

    def __init__(self, label: str, title: str = "", waiting: bool = False) -> None:
        self.label, self.title, self.waiting = label, title, waiting
        self.lines: list[str] = []
        self.notes: list[str] = []
        self.changes: list[Change] = []

    def done(self) -> Unit:
        out = bool(self.lines) and self.lines[0].startswith(("Omitted", "Spent", "Lapsed", "Expired"))
        return Unit(self.label, self.title, tuple(self.lines), tuple(dict.fromkeys(self.notes)), tuple(self.changes), self.waiting, out)


def units_of(content: str) -> list[Unit]:
    root = lxml_html.fragment_fromstring(content, create_parent="div")
    out: list[_Open] = []
    head, headed = "", False  # the headnote that waits for its section, and whether the last heading closed the section
    for node in _blocks(root):
        if node.tag == "table":
            if any((p.get("class") or "").lstrip("Y").startswith("TOC") for p in node.iter("p")):
                continue
            if out:
                out[-1].lines += rows_of(node)
            continue
        kind = re.sub(r"-e$", "", ((node.get("class") or "").split() or [""])[0])
        waiting = bool(re.match(r"Y[A-Za-z]", kind))
        kind = kind[1:].lower() if waiting else kind.lower()
        if kind == "footnoteleft":
            if out and "amendments-heading" not in node.get("class"):
                out[-1].changes += _history(node)
            continue
        cites = []
        for span in node.xpath(".//span[@class='citation']"):
            if kind not in ("pnote", "procpnote"):
                cites.append(flat("".join(span.itertext())))
                span.drop_tree()
        words = flat(words_of(node))
        if cites:  # what stood between two of them
            words = re.sub(r"(?<=[.;:,)”])(?:\s*[;.])+$", "", words)
        if not cites and (told := _CITED.search(words)):
            cites, words = [told[1]], words[: told.start()].rstrip()
        if not words and not cites:
            continue
        if kind == "headnote" or kind == "procheadnote":
            head, headed = words, True
            continue
        if re.sub(r"\d+$", "", kind) in _HEADINGS:
            if kind == "headingx" and out:
                out[-1].lines.append(words)
            continue
        if kind == "schedule":
            label = re.match(r"((?i:schedule)(?: (?:[A-Z]|\d[\d.]*[A-Z]?)(?=\s|$))?)\s*(.*)", words)
            out.append(_Open(label[1].capitalize() if label else words[:40], label[2] if label else "", waiting))
            head = ""
            continue
        if kind == "section" and (number := _NUMBER.match(words)):
            out.append(_Open(f"{number[1]}-{number[2]}" if number[2] else number[1], head, waiting))
            head, words = "", words[number.end() :]
        elif kind == "section" and re.match(r"\d", words):
            out.append(_Open(words.split()[0], head, waiting))  # a number of an unknown shape: its own heading, never a part of the section before
            head = ""
        if not out:
            if kind != "preamble":
                continue
            out.append(_Open("Preamble"))
        now = out[-1]
        if head and headed:
            now.notes.append(f"heading: {head}")
            head = ""
        now.notes += [f"history: {c}" for c in cites if c]
        if kind in ("pnote", "note", "footnote", "procpnote"):
            now.notes.append(words)
        elif waiting and not now.waiting:
            now.notes.append(f"not in force: {words}")
        elif words:
            now.lines.append(words)
    return [u.done() for u in out]


class Statute(Editions):
    dated = True

    @staticmethod
    def search(region: Region, query: str) -> list[dict[str, str]]:
        params = {"text": query, "selection": "current", "result": "statute,regulation", "page": 1, "pageSize": 50, "sort": "Relevance", "highlight": "", "searchWithin": "title"}
        page = Statute.fetch(region, f"{API}/advanced-search", params=params)
        told = _json(page)
        try:
            found = [x["_source"] for x in told["hits"]["hits"]]
            rows = []
            for x in found:
                law, number = x["alias"]["en"].split("/")[:2]
                title = flat(x["title"]["en"])
                if law == "regulation":
                    title = f"{x['volume']['en']}: {title} (under the {x['act']['en']})"
                rows.append({"id": f"{region.code}/{number.lower()}", "title": title, "citation_url": f"{SITE}/laws/{law}/{number}"})
        except (KeyError, TypeError, ValueError):
            broken(region, page, "no list of laws")
        return ranked(rows, query)

    @property
    def path(self) -> str:
        return f"{'regulation' if self.number.isdigit() else 'statute'}/{self.number}"

    def link(self, key: str = "") -> str:
        return f"{SITE}/laws/{self.path}"

    def _text(self, ref: str) -> tuple[Page, dict[str, Any], list[Unit]]:
        page = self.get(f"{API}/doc-search/{ref}")
        if page.status == 404 and ref == self.path:
            self.none()
        told = _json(page) if page.status == 200 else None
        if not isinstance(told, dict) or str(told.get("alias")).lower() != ref.lower() or not isinstance(told.get("content"), str):
            self.broken(page, "no usable text")
        units = units_of(told["content"])
        if not units:
            self.broken(page, "a text without sections")
        return page, told, units

    def load(self) -> None:
        self.today, told, self.units = self._text(self.path)
        self.title = flat(str(told.get("title")))
        if self.number.isdigit():
            self.title = f"{told.get('volume')}: {self.title} (under the {(told.get('actName') or {}).get('en')})"
        listed = self.get(f"{API}/act-versions/{self.path}")
        try:
            held = _json(listed)["aggregations"]["all"]["versions"]["hits"]["hits"]
            rows = [x["_source"] for x in held["hits"]]
            whole = held["total"]["value"] == len(rows)
            self.periods = [Period(x["dateFrom"]["en"][:10].replace("-", ""), x.get("dateTo", {}).get("en", "")[:10].replace("-", ""), x["alias"]["en"]) for x in rows]
        except (KeyError, TypeError, ValueError):
            whole = False
        if not whole or [p.ref.lower() for p in self.periods if not p.last] != [self.path]:
            self.broken(listed, "no whole list of earlier texts")
        if told.get("dateFrom", "")[:10].replace("-", "") != next(p.first for p in self.periods if not p.last):
            self.broken(listed, "a list of earlier texts that does not fit the text")
        current = self.get(f"{API}/currency-date")
        self.covered = day_of(current.body.decode("utf-8", "replace")) if current.status == 200 else ""
        if not self.covered:
            self.broken(current, "no day up to which the laws are kept")
        if year := re.search(r"\bS\.O\. (\d{4}), c\.", self.title):
            self.made = f"{year[1]}0101"
        if told.get("state") != "current":
            why = flat(str(told.get("description")))
            day = day_of(m[0]) if (m := re.search(r"(?:repealed|revoked) (?:on|effective) [A-Z][a-z]+ \d{1,2}, \d{4}", why)) else ""
            self.repealed = day if day == next(p.first for p in self.periods if not p.last) else ""
            self.ended = "" if self.repealed else f"e-Laws keeps this law among those that are repealed, revoked or spent, and gives no day that the program can read: {why[:200]}. Look at {self.link()}"

    def edition(self, period: Period) -> tuple[Page, list[Unit]]:
        page, told, units = self._text(period.ref)
        if str(told.get("dateFrom"))[:10].replace("-", "") != period.first:
            self.broken(page, "the text of another period")
        return page, units

    def rules(self, change: Change) -> list[Unit] | None:
        found = re.fullmatch(r"/laws/((?:statute|regulation)/\w+)(?:#(?:sched(\w+?)s\w*)?.*)?", change.text)
        if not found:
            return None
        page = self.get(f"{API}/doc-search/{found[1].lower()}")
        told = _json(page) if page.status == 200 else None
        if not isinstance(told, dict) or not isinstance(told.get("content"), str):
            return None
        return starts_of(told["content"], re.sub(r"\D.*", "", found[2] or "") if found[2] and found[2][0].isdigit() else (found[2] or "").upper())


def starts_of(content: str, schedule: str) -> list[Unit]:
    """The provisions on start and older cases in an act as it was passed: those before its schedules, and those of the schedule that changed the law."""
    root = lxml_html.fragment_fromstring(content, create_parent="div")
    here, head = "", ""
    out: list[tuple[str, str, list[str]]] = []
    taking = False
    for node in _blocks(root):
        kind = re.sub(r"-e$", "", ((node.get("class") or "").split() or [""])[0]).lower()
        if node.tag == "table":
            continue
        words = flat(words_of(node))
        if kind == "pschedule":
            named = re.match(r"(?i)schedule ([\w.]+)", words)
            here, head, taking = named[1].upper() if named else "?", "", False
        elif kind == "headnote":
            head = words
        elif kind == "psection":  # a provision of the act itself; those it puts into other laws are of other classes
            number = _NUMBER.match(words)
            taking = bool(number and STARTS.search(head) and here in ("", schedule) and not REWRITES.search(words))
            if taking and number:
                out.append((f"{'Schedule ' + here + ', s. ' if here else ''}{number[1]}", head, [words[number.end() :]]))
            head = ""
        elif words:
            head = ""  # it stood over a provision for another law
            if taking:
                out[-1][2].append(words)
    return [Unit(label, title, tuple(lines)) for label, title, lines in out]
