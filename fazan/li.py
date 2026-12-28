"""Law of Liechtenstein from Lilex, the collection of the government's legal service: `fazan law li search|text|applicable`.

Lilex dates the act as a whole: each version holds all its articles, with its first and last day. Its footnotes name the acts that
changed an article, and the last pages keep the transitional rules of those acts. Many acts have no version from before about 2008.
The consolidated text is for information: only the gazette (Landesgesetzblatt, LGBl.) counts.

The site sets a cookie with a script of its firewall. The pages come without it, and Fazan never answers it.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field, replace
from functools import cached_property
import re
from typing import Any, Iterable

from lxml import html

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, now_iso, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note
from fazan.quotes import cut
from fazan.starts import apart

TOOL = "law"
SITE = "https://www.gesetze.li/"
NOTE = note("Lilex")
MAX_RULES = 8  # changing acts read for the rules of one comparison
MAX_BETWEEN = 6  # versions between the dates of a case that are read for their footnotes
IMAGE = "[IMAGE: see the page]"
NO_WORDS = "[no words on this date]"
_SUFFIX = r"(?:bis|ter|quater|quinquies|sexies|septies|octies)"
_NUMBER = rf"\d+ ?(?:{_SUFFIX}|[a-z]{{1,2}})?(?![a-z])"
_GAZETTE = re.compile(r"LGBl\.? ?(\d{4}) Nr\.? ?(\d+)")
_FINAL = re.compile(r"Übergang|Inkraft|In-Kraft|Schlussbestimmung|Anwendbar", re.I)
_IN_FORCE = re.compile(r"\b(?:tritt|treten)\b.*\bin Kraft\b", re.I | re.S)
_BEGINS = re.compile(r"\b(?:tritt|treten)\b.*\bin Kraft\b|\bfinde[tn]\b.*\bAnwendung\b", re.I | re.S)
_AMENDS = re.compile(r"wird wie folgt abgeändert|werden wie folgt abgeändert|lautet richtigerweise|wird aufgehoben:|Abänderung bisherigen Rechts", re.I)


def gazette(year: str, number: str) -> str:
    return f"{year}.{int(number):03d}"


def _told(number: str) -> str:
    """2025.015 as people cite it."""
    return f"LGBl. {number[:4]} Nr. {int(number[5:])}"


def _file(number: str) -> str:
    """The name of an act in the addresses of the site: 1921.015 is 1921015000."""
    return number.replace(".", "") + "000"


def _day8(day: str) -> str:
    return "".join(reversed(day.strip().split(".")))


def _get(path: str, **params: str) -> tuple[int, str, str, str, bytes]:
    """(status, page, address, when, bytes)."""
    status, body, headers, url = cached_get(SITE + path, params=params or None, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL)
    return status, body.decode("utf-8", "replace"), url, headers.get(RETRIEVED_AT, ""), body


def _tree(page: str) -> Any:
    root = html.document_fromstring(page or "<html></html>")
    for bad in root.xpath("//script|//style|//comment()"):
        bad.drop_tree()
    return root


def _flat(node: Any) -> str:
    return " ".join("".join(node.itertext()).split())


# ---------------- the lists of the site ----------------


def _rows(path: str, **params: str) -> list[tuple[str, str, str]]:
    """(gazette number, number in the systematic register, title) of each hit. An answer without a list and without "keine Treffer" is no answer."""
    status, page, url, _, _ = _get(path, **params)
    root = _tree(page)
    rows = [(cells[0], cells[1], cells[2]) for tr in root.xpath("//table[contains(@class, 'results')]//tbody/tr") if len(cells := [_flat(td) for td in tr.xpath("./td")]) >= 3]
    if status != 200 or not rows and not root.xpath("//*[contains(@class, 'keintreffer')]"):
        die(f"Lilex gave no list for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    said = root.xpath("string(//*[contains(@class, 'alert') and contains(@class, 'treffer') and not(contains(@class, 'keintreffer'))]//span)").strip()
    if said.isdigit() and int(said) != len(rows):
        die(f"Lilex announced {said} hits and gave {len(rows)} for {url}; try again later", EXIT_UPSTREAM, tool=TOOL)
    return rows


def _asked(words: str, place: str, *, over: bool = False, number: str = "") -> list[tuple[str, str, str]]:
    # The site shows its help instead of a list when one of these fields is not sent.
    day = _law._today8()
    more = {"compl_list": "0"} if over else {}
    return _rows("konso/suche", search_text=words, search_loc=place, lrnr="", lgblid_von=number, observe_date=f"{day[6:]}.{day[4:6]}.{day[:4]}", **more)


def find_laws(query: str) -> list[dict[str, str]]:
    """Acts by the words of their title or by their abbreviation, those in force first."""
    words = " ".join(re.findall(r"[\w.-]+", query))
    if not re.search(r"\w", words):
        return []
    known = {number: (register, title) for number, register, title in [*_asked(words, "titel", over=True), *_asked(words, "abk_list", over=True)]}
    if not known:
        return []
    now = {number for number, _, _ in [*_asked(words, "titel"), *_asked(words, "abk_list")]}
    named = lambda title: bool(re.search(rf"(?:^|[(;,] ?){re.escape(words)}\b", title, re.I))  # noqa: E731
    # The register begins with 0. for treaties, and gives an ordinance a longer number than its act.
    order = lambda n: (n not in now, not named(known[n][1]), known[n][0].startswith("0."), bool(re.search(r"^(?:Verordnung|Kundmachung|Finanzbeschluss)", known[n][1])), len(known[n][1]))  # noqa: E731
    return [{"id": f"li/{n}", "title": known[n][1], "citation_url": f"{SITE}konso/{n}", **({} if n in now else {"vigencia_agotada": "S"})} for n in sorted(known, key=order)]


@dataclass(frozen=True)
class Version:
    number: str  # as the site counts them
    begins: str
    ends: str  # "" for the one without an end


# ---------------- the words of a page ----------------


@dataclass(frozen=True)
class Unit:
    """An article, or words that stand outside the articles."""

    pid: str
    label: str
    title: str
    lines: tuple[str, ...]
    notes: tuple[str, ...] = ()
    changed_by: tuple[str, ...] = ()  # the acts its footnotes name: "2025.015"
    path: tuple[tuple[str, str], ...] = ()  # (("par", "1090"), ("art", "1")), or empty outside the articles
    act: str = ""  # the act that brought this rule, for the pages behind the law itself

    @property
    def gone(self) -> bool:
        return bool(self.lines) and all(re.fullmatch(r"(?:\d+\) ?)?\[?Aufgehoben\]?\.?", line, re.I) for line in self.lines)


_BLOCKS = {"abs", "ab", "bst1", "bst2", "bst3", "ziff", "sacht", "einl"}


def _raw(node: Any, notes: list[str]) -> str:
    """The words of a node with a line break around each block. The signs of footnotes go to `notes`."""
    if not isinstance(node.tag, str):
        return ""
    if node.tag == "a" and re.fullmatch(r"#fn\d+", node.get("href") or ""):
        notes.append(node.get("href")[3:])
        return ""
    if node.tag in ("img", "object", "svg"):
        return f" {IMAGE} "
    if node.tag == "br":
        return "\n" + (node.text or "") + "".join(_raw(c, notes) + (c.tail or "") for c in node)
    if node.tag == "tr":
        cells = [" ".join(_raw(c, notes).split()) for c in node.xpath("./td|./th")]
        return "\n" + " | ".join(cells) + "\n"
    inside = (node.text or "") + "".join(_raw(c, notes) + (c.tail or "") for c in node)
    return f"\n{inside}\n" if node.tag in ("div", "p", "table", "li", "ul", "ol") else inside


def _lines(raw: str) -> tuple[str, ...]:
    return tuple(line for part in raw.split("\n") if (line := " ".join(part.split())) and line.strip(".… "))  # "..." stands for the parts of an act that are left out


def _slug(text: str) -> str:
    return re.sub(r"[^\w.]+", "-", text).strip("-.")


def units_of(page: str) -> list[Unit]:
    """The articles of a page in their order, and every other word of the law in units of their own, so that no rule is lost. Headings of chapters are left out."""
    body = _tree(page).find("body")
    if body is None:
        return []
    told: dict[str, tuple[str, tuple[str, ...]]] = {}
    for foot in body.xpath("//div[@class='fntext']"):
        names = foot.xpath("./a[starts-with(@name, 'fn')]")
        number = names[0].get("name")[2:] if names else ""
        words = re.sub(rf"^{number}\s*", "", _flat(foot))
        told[number] = (words, tuple(gazette(*m) for m in _GAZETTE.findall(words)))
        foot.drop_tree()
    out: list[Unit] = []
    act, main, first, head = "", "", "", ""

    def add(pid: str, label: str, title: str, lines: tuple[str, ...], marks: list[str], path: tuple[tuple[str, str], ...] = ()) -> None:
        notes = tuple(told[m][0] for m in marks if m in told)
        by = tuple(dict.fromkeys(g for m in marks if m in told for g in told[m][1]))
        if not path and out and out[-1].pid == pid and not out[-1].path:  # loose lines that follow each other
            out[-1] = replace(out[-1], lines=out[-1].lines + lines, notes=out[-1].notes + notes, changed_by=out[-1].changed_by + by)
        else:
            out.append(Unit(pid, label, title, lines, notes, by, path, act))

    def walk(node: Any) -> None:
        nonlocal act, main, first, head
        for el in node:
            if not isinstance(el.tag, str) or el.tag == "hr":
                continue
            kind = (el.get("class") or "").split()[0] if el.get("class") else ""
            if el.tag == "table" and (issue := re.search(r"Jahrgang (\d{4}) ?Nr\. ?(\d+)", _flat(el))):
                act, main, head = (gazette(*issue.groups()), "", "") if out or first else ("", "", "")
                first = first or "begun"
            elif kind == "art":
                name = next((a.get("name") for a in el.iter("a") if re.match(r"(?:art|par):", a.get("name") or "")), "")
                sort, _, number = name.partition(":")
                marks: list[str] = []
                titles = [t for t in el.xpath("./div[@class='sacht']")]
                title = " / ".join(" ".join(_raw(t, marks).split()) for t in titles)
                for t in titles:
                    t.drop_tree()
                lines = _lines(_raw(el, marks))
                sign = "§" if sort == "par" else "Art."
                own = f"{sign} {number}"
                if not number:
                    add(_slug(f"{f'LGBl-{act}' if act else 'text'}-{head or 'Text'}"), f"{_told(act)}, {head or 'Text'}" if act else head or "Text", "", lines, marks)
                    continue
                if lines and re.fullmatch(rf"(?:§+|Art\.) ?{re.escape(number)}", lines[0]):
                    lines = lines[1:]
                elif lines:
                    lines = (re.sub(rf"^(?:§+|Art\.) ?{re.escape(number)}\s*", "", lines[0]), *lines[1:])
                # "§ 1090" of the civil code holds articles of its own, from 1 on. The kind that comes first is that of the law.
                order = main.partition(":")[0]
                nested = bool(order) and sort != order
                if not nested:
                    main = name
                path = ((order, main.partition(":")[2]), (sort, number)) if nested else ((sort, number),)
                label = f"{'§' if order == 'par' else 'Art.'} {path[0][1]} {own}" if nested else own
                add("-".join(filter(None, [f"LGBl-{act}" if act else "", *(f"{'p' if k == 'par' else 'art'}{_slug(n)}" for k, n in path)])), f"{_told(act)} {label}" if act else label, title, lines, marks, path)
            elif re.fullmatch(r"tit\w*|sacht", kind):
                words = " ".join(_raw(el, marks := []).split())
                head = f"{head} {words}" if kind == "tit1ue" else words
                if act and any(m in told for m in marks):
                    add(f"LGBl-{act}-{_slug(head)}", f"{_told(act)}, {head}", "", (), marks)
            elif kind in ("htit1", "htit2", "vom") or el.tag == "table" and not el.xpath(".//td"):
                continue
            elif kind in _BLOCKS or el.tag in ("table", "p", "ul", "ol") or not len(el) and _flat(el) or kind.startswith("gez"):
                if not re.fullmatch(r"[.…\s]*", _flat(el)) and not kind.startswith("gez"):
                    marks = []
                    lines = _lines(_raw(el, marks))
                    where = head or ("Einleitung" if not main else "Schluss")
                    if act:
                        add(f"LGBl-{act}-{_slug(where)}", f"{_told(act)}, {where}", "", lines, marks)
                    else:
                        add(_slug(f"text-{where}")[:80], where, "", lines, marks)
            else:
                walk(el)

    walk(body)
    seen: dict[str, int] = {}
    for n, u in enumerate(out):
        seen[u.pid] = seen.get(u.pid, 0) + 1
        if seen[u.pid] > 1:
            out[n] = replace(u, pid=f"{u.pid}-{seen[u.pid]}")
    return [u for u in out if u.lines]


def _same(number: str) -> str:
    return re.sub(r"\s+", "", number).lower()


def asked_path(article: str) -> list[tuple[str, str]] | None:
    """"§ 1090 Art. 1 Abs. 2" as [("par", "1090"), ("art", "1")]. A number without a sign has "" in its place."""
    text = re.sub(r"[ ,]*(?:\(|\b(?:Abs(?:atz\b|\.| )|Bst\.?|Ziff(?:er\b|\.)?|Satz\b|lit\.?)).*", "", " ".join(article.split()), flags=re.I)
    if not re.fullmatch(rf"(?:(?:Art(?:ikel|\.)?|§+|Paragra[pf]h?)? ?{_NUMBER}[ ,]*)+", text, re.I):
        return None
    return [("" if not sign else "par" if sign[0] in "§Pp" else "art", _same(number)) for sign, number in re.findall(rf"(Art(?:ikel|\.)?|§+|Paragra[pf]h?)? ?({_NUMBER})", text, re.I)]


def _holds(number: str, wanted: str) -> bool:
    """Whether the number of an article, such as "29 bis 32" or "545 und 546", is the one asked for."""
    if _same(number) == wanted:
        return True
    span = re.fullmatch(r"(\d+)\w* ?(?:bis|-|–) ?(\d+)\w*", number)
    if span and wanted.isdigit():
        return int(span[1]) <= int(wanted) <= int(span[2])
    return bool(re.search(r" und |,", number)) and wanted in [_same(part) for part in re.split(r" und |,", number)]


def find_units(units: Iterable[Unit], article: str) -> list[Unit]:
    units = list(units)
    if issue := _GAZETTE.search(article):
        number, rest = gazette(*issue.groups()), article[issue.end() :].strip(" ,")
        mine = [u for u in units if u.act == number]
        if not rest:
            return mine
        path = asked_path(rest)
        return [u for u in mine if (path and len(u.path) == len(path) and all(_holds(n, w) for (_, n), (_, w) in zip(u.path, path))) or u.label.endswith(rest)]
    path = asked_path(article)
    if path is None:
        return [u for u in units if not u.act and u.label.lower() == article.strip().lower()]
    return [u for u in units if not u.act and len(u.path) == len(path) and all((not k or k == kind) and _holds(n, w) for (kind, n), (k, w) in zip(u.path, path))]


# ---------------- an act ----------------


@dataclass
class Act:
    number: str
    title: str
    register: str
    versions: list[Version]
    texts: dict[str, "Text"] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return f"li/{self.number}"

    @property
    def page(self) -> str:
        return f"{SITE}konso/{self.number}"

    def link(self, version: Version | None) -> str:
        return f"{SITE}konso/{_file(self.number)}?version={version.number}" if version else self.page

    def text(self, version: Version) -> "Text":
        if version.number not in self.texts:
            status, page, url, when, body = _get(f"konso/html/{_file(self.number)}", version=version.number)
            # Every page of a text names the number of the act in the systematic register.
            if status != 200 or self.register not in re.findall(r'<meta name="keywords" content="([^"]*)"', page):
                die(f"Lilex gave no text for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
            # A version that nobody entered is a page with this word and no law.
            units = [] if re.search(r"Platzhalter \d{10}", page) else units_of(page)
            issued = re.search(r"ausgegeben am (\d{1,2}\. \w+ \d{4}|\d\d\.\d\d\.\d{4})", " ".join(_flat(_tree(page)).split()))
            day = "" if not issued else _day8(issued[1]) if re.fullmatch(r"[\d.]+", issued[1]) else next(iter(_law.dates_in(issued[1])), "")
            self.texts[version.number] = Text(tuple(units), url, when, body, day)
        return self.texts[version.number]

    @cached_property
    def starts(self) -> dict[str, str]:
        """The first day of the version that each act of the gazette wrote."""
        status, page, url, _, _ = _get(f"konso/{_file(self.number)}/meta", version=self.versions[-1].number)
        rows = [tr.xpath("./td") for tr in _tree(page).xpath("//table[contains(@class, 'chronologie')]//tbody/tr")]
        found = {number: _day8(day) for cells in rows if len(cells) > 1 and re.fullmatch(r"\d\d\.\d\d\.\d{4}", day := _flat(cells[0])[:10]) for number in re.findall(r"\d{4}\.\d+", _flat(cells[1]))}
        if status != 200 or not found:
            die(f"Lilex gave no list of changes for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        return found


@dataclass(frozen=True)
class Text:
    units: tuple[Unit, ...]
    url: str
    retrieved: str
    body: bytes
    issued: str  # the day of the gazette of the act


def _act(number: str) -> Act:
    status, page, url, _, _ = _get(f"konso/{number}")
    root = _tree(page)
    title = " ".join(root.xpath("string(//h2[contains(@class, 'law-title')])").split())
    options = root.xpath("//select[@name='version']/option")
    if status != 200 or not title or not options:
        # The site answers a number it does not have with the page it shows when it is down, so its search has to tell the two apart.
        if not _asked("", "text", over=True, number=number):
            die(f"Lilex has no act with the number {number}. Find it with `fazan search --in li WORDS`", EXIT_NOT_FOUND, tool=TOOL)
        die(f"Lilex gave no act for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    versions = []
    for option in options:
        dates = re.findall(r"\d\d\.\d\d\.\d{4}", _flat(option))
        if not dates or not (option.get("value") or "").isdigit():
            die(f"Lilex gives a version of {url} without a day: {_flat(option)!r}", EXIT_UPSTREAM, tool=TOOL)
        versions.append(Version(option.get("value"), _day8(dates[0]), _day8(dates[1]) if len(dates) > 1 else ""))
    register = " ".join(root.xpath("string(//a[contains(@href, 'gebietssystematik?lrstart=')])").split())
    return Act(number, title, register, sorted(versions, key=lambda v: (v.begins, int(v.number))))


@dataclass(frozen=True)
class Wording:
    state: str  # in_force, not_yet_in_force, not_in_force or unknown
    printed: str
    plain: str
    units: tuple[Unit, ...] = ()
    version: Version | None = None
    unread: str = ""  # why the words of the day are not known


def _printed(u: Unit, marks: Iterable[str]) -> str:
    head = heading(f"{u.pid} — {u.label}{f': {u.title}' if u.title else ''}", marks)
    return "\n".join([head, *(u.lines or (NO_WORDS,)), *([""] if u.notes else []), *(NOTE + n for n in u.notes)])


def _iso(day: str) -> str:
    return _law._iso_date(day)


def _version(act: Act, day: str) -> tuple[Version | None, str, str, str]:
    """(the version of a day, or else the state of the act, its mark, and why it is not known)."""
    valid = [v for v in act.versions if v.begins <= day and (not v.ends or day <= v.ends)]
    if len(valid) == 1:
        return valid[0], "in_force", "", ""
    if valid:
        return None, "unknown", "CHECK: the words of this date could not be read", f"Lilex has {len(valid)} versions of {act.id} for {_iso(day)}: compare them on {act.page}"
    first, last = act.versions[0], act.versions[-1]
    if day < first.begins:
        text = act.text(first)
        # Many old acts have no version from before 2008, so the first version is the start of the act only when the act says so.
        own = [u for u in text.units if not u.act and _IN_FORCE.search(" ".join(u.lines)) and first.begins in _law.dates_in(" ".join(u.lines))]
        if text.issued and day < text.issued or own or text.issued == first.begins:
            return None, "not_yet_in_force", f"NOT YET IN FORCE on this date: the act starts on {first.begins}", ""
        return None, "unknown", "CHECK: Lilex has no version of the act this old", f"the first version of {act.id} on Lilex starts on {_iso(first.begins)}, and the act is of {act.number[:4]}. For {_iso(day)} look in the gazette: {SITE}chrono/{act.number}"
    if last.ends and last.ends < day:
        return None, "not_in_force", f"NOT IN FORCE on this date: the last version of the act ended on {last.ends}", ""
    return None, "unknown", "CHECK: Lilex has no version of the act for this date", f"Lilex has no version of {act.id} for {_iso(day)}, but earlier and later ones: look at {act.page}"


def _name(article: str) -> tuple[str, str]:
    path = asked_path(article)
    if not path:
        return _slug(article) or "text", article
    return "-".join(f"{'p' if k == 'par' else 'art'}{n}" for k, n in path), " ".join(f"{'§' if k == 'par' else 'Art.'} {n}" for k, n in path)


def _none(article: str, state: str, mark: str, day: str, version: Version | None = None, unread: str = "") -> Wording:
    pid, label = _name(article)
    # Two days that could not be read must never look like two days with the same words.
    words = f"[the words of {_iso(day)} could not be read]" if unread else NO_WORDS
    return Wording(state, heading(f"{pid} — {label}", [mark]) + f"\n{words}", words if unread else state, (), version, unread)


def wording(act: Act, article: str, day: str) -> Wording:
    version, state, mark, unread = _version(act, day)
    if version is None:
        return _none(article, state, mark, day, None, unread)
    text = act.text(version)
    if not text.units:
        return _none(article, "unknown", "CHECK: the words of this date could not be read", day, version, f"Lilex has no text of the version of {_iso(version.begins)} that a program can read: open {act.link(version)} or its PDF")
    units = find_units(text.units, article)
    if not units:
        return _none(article, "not_in_force", "NOT IN FORCE on this date: the act has no such provision in the version of this date", day, version)
    gone = all(u.gone for u in units)
    since = version.begins
    for key in {u.path[0][1] for u in units if len(u.path) == 1}:
        later, started = apart((u for u in text.units if u not in units and not u.act), key, day)
        if later:
            return _none(article, "unknown", "CHECK: the source does not prove the words of this date", day, version, f"{act.id}: the act started in steps, and this provision, or a part of it, may not have started on {_iso(day)}: {cut(later, 300)}")
        since = max(since, started)
    marks = ["NOT IN FORCE on this date: repealed"] if gone else [*([f"CHECK: the act has {len(units)} provisions of this number"] if len(units) > 1 and len({u.path for u in units}) < len(units) else []), f"text of the act since {since}"]
    return Wording("not_in_force" if gone else "in_force", "\n\n".join(_printed(u, marks) for u in units), "\n\n".join("\n".join([u.title, *u.lines]) for u in units), tuple(units), version)


def _absent(act: Act, article: str, found: Iterable[Wording]) -> None:
    """Ends the run when no version that was read has the provision."""
    found = list(found)
    if any(w.units or w.unread for w in found) or not any(w.version for w in found):
        return
    if find_units(act.text(act.versions[-1]).units, article):
        return  # it came later
    text = act.text(next(w.version for w in reversed(found) if w.version))
    path = asked_path(article)
    if path is None and not _GAZETTE.search(article):
        die(f"{article!r} is not a provision: write 7, \"Art. 13bis\", \"§ 1090 Art. 1\" or \"LGBl. 2025 Nr. 15\"", EXIT_USAGE, tool=TOOL)
    near = [f'"{u.label}"' for u in text.units if path and len(path) == 1 and len(u.path) == 2 and _holds(u.path[1][1], path[0][1]) and path[0][0] in ("", u.path[1][0])]
    if near:
        die(f"in {act.id} this number stands inside other provisions: write one of {', '.join(near[:8])}", EXIT_USAGE, tool=TOOL)
    die(f"{act.id} ({act.title}) has no {article} in the versions of these dates: look at {act.page}", EXIT_NOT_FOUND, tool=TOOL)


# ---------------- what the text may lack, and the rules ----------------


def pending(act: Act, day: str) -> list[str]:
    """Acts of the gazette that change this one and wrote no version of it by the list of Lilex, unless they start later.

    The gazette is asked for the number of the act in the systematic register, which its changes bear too."""
    today = _law._today8()
    if act.versions[-1].ends or int(day[:4]) < int(today[:4]) - 1:  # Lilex says that it is kept up to date each day
        return []
    out = []
    for number, register, title in _rows("chrono/suche", search_text="", search_loc="text", lrnr=act.register, lgblid_von=f"{int(today[:4]) - 1}.001", lgblid_bis=""):
        if register != act.register or number in act.starts or number == act.number or int(number[:4]) < int(today[:4]) - 1:
            continue
        held = gazette_units(number)
        words = " ".join(line for u in held for line in u.lines)
        year, issue = act.number.split(".")
        if held and gazette(year, issue) not in [gazette(*m) for m in _GAZETTE.findall(words)]:
            continue  # several acts can share one number of the register
        starts = [d for u in held for line in u.lines if _IN_FORCE.search(line) for d in _law.dates_in(line)]
        if not starts or min(starts) <= day:
            out.append(f"{_told(number)}, {title} ({SITE}chrono/{number})")
    return out


def gazette_units(number: str) -> list[Unit]:
    """The parts of an act as the gazette printed it. [] when it is not there as a page."""
    status, page, _, _, _ = _get(f"chrono/html/{_file(number)}")
    if status != 200 or "Liechtensteinisches Landesgesetzblatt" not in page:
        return []
    return [replace(u, act=number, pid=f"LGBl-{number}-{u.pid.removeprefix('text-')}", label=f"{_told(number)}, {u.label}") for u in units_of(page)]


def _speaks(u: Unit) -> bool:
    """Whether a part of a changing act tells its start or what holds for older cases, and is not itself a new wording."""
    words = " ".join(u.lines)
    return not _AMENDS.search(f"{u.label} {words[:300]}") and bool(_FINAL.search(f"{u.label} {u.title}") or _BEGINS.search(words))


def rules_of(number: str, text: Text | None) -> list[Unit]:
    printed = gazette_units(number)
    cut = next((n for n, u in enumerate(printed) if re.search(r", II\.", u.label)), 0)  # part I holds the new words
    found = [u for u in printed[cut:] if _speaks(u)]
    kept = [u for u in text.units if u.act == number] if text else []
    held = {line for u in found for line in u.lines}
    return found + [u for u in kept if not set(u.lines) <= held]


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    act = _request(a)
    if not a.article:
        die(f"which provision? For example `fazan compare {act.id} 7` or `fazan compare li/1003.001 \"§ 1090 Art. 1\"`", EXIT_USAGE, tool=TOOL)
    found = {day: wording(act, a.article, day) for day in sorted(set(days.values()))}
    _absent(act, a.article, found.values())
    first, last = min(found), max(found)
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
    body: list[str] = []
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name, d in days.items() if d == day), "", words, ""]
    gaps: dict[str, bool] = {w.unread: True for w in found.values() if w.unread}
    if any(len(w.units) > 1 and len({u.path for u in w.units}) < len(w.units) for w in found.values()):
        gaps[f"{act.id} has several provisions with the number {a.article}: say which one is about your case"] = True
    if any(IMAGE in w.plain for w in found.values()) and len({w.version for w in found.values()}) > 1:
        gaps[f"{a.article} holds pictures that were not read: compare them on {act.page}"] = True
    gaps |= {f"Lilex has not worked this act in yet: {told}. Read it, with its rule on the start": True for told in pending(act, last)}

    recent = str(int(first) - applicable.RECENT)
    units = [u for w in found.values() for u in w.units]
    # A footnote names the last change of a paragraph and no longer the one before it, so the versions between the dates are read too.
    seen = {w.version for w in found.values()}
    between = [v for v in act.versions if first < v.begins <= last and v not in seen]
    units += [u for v in between[-MAX_BETWEEN:] for u in find_units(act.text(v).units, a.article)]
    if between[:-MAX_BETWEEN]:
        gaps[f"Lilex has {len(between)} more versions of the act between the dates, and only the newest {MAX_BETWEEN} were read: an act that changed the provision before {_iso(between[-MAX_BETWEEN].begins)} can be missing here. Look at {act.page}"] = False
    named = {g for u in units for g in u.changed_by}
    dated = {g: act.starts.get(g, "") for g in named if g != act.number}
    near = sorted((g for g, day in dated.items() if (recent < day <= last if day else f"{g[:4]}1231" > recent)), reverse=True)
    newest = next((act.text(w.version) for w in reversed(found.values()) if w.version), None)
    rules: list[tuple[str, list[Unit]]] = []
    for g in near[:MAX_RULES]:
        if held := rules_of(g, newest):
            rules.append((g, held))
        else:
            gaps[f"{_told(g)}, which changed the provision{f' from {_iso(dated[g])}' if dated[g] else ''}, shows no rule on its start or on older cases that a program can read: open {SITE}chrono/{g}"] = False
    if near[MAX_RULES:]:
        gaps[f"these acts, which changed the provision, were not read: {', '.join(map(_told, near[MAX_RULES:]))}"] = False
    own = [u for u in newest.units if not u.act and u.path and u not in units and (_FINAL.search(u.title) or _IN_FORCE.search(" ".join(u.lines)))] if newest and newest.issued > recent else []
    if own:
        rules.append((act.number, own))
    plains = {(w.state, w.plain) for w in found.values()}
    if len(plains) > 1 and not any(first < (day or f"{g[:4]}1231") for g, day in dated.items()) and not any(w.unread for w in found.values()) and {w.state for w in found.values()} == {"in_force"}:
        gaps["the words differ, and no footnote of Lilex names an act that changed them between these dates: look at the difference, and at the list of changes under \"LGBl/Materialien\" on the page"] = False
    later = any(first < day for g, held in rules for u in held for day in applicable.rule_dates(" ".join(u.lines)) if g == act.number or first < dated.get(g, "") <= last)
    shown = next((w for w in reversed(found.values()) if w.units), None)
    label = " / ".join(dict.fromkeys(u.label for u in shown.units)) if shown and len(shown.units) < 4 else _name(a.article)[1]
    at_end = found[last]
    return applicable.Comparison(
        act=act.id,
        article=label,
        title=f"{act.title}, {label}",
        body=[*body, RULES, "", *(line for g, held in rules for line in (f"## li/{g}: {_told(g)}", "", *(part for u in held for part in (_printed(u, []), ""))))],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len(plains) > 1 or later,
        changing_acts=[{"id": f"li/{g}", "rules": len(held)} for g, held in rules],
        gaps=gaps,
        source_url=act.text(at_end.version).url if at_end.version else act.page,
        citation_url=act.link(at_end.version),
        recent=[f"li/{g}" for g, _ in rules],
        own={"official": True},
    )


# ---------------- commands ----------------


def _request(a: argparse.Namespace) -> Act:
    named = recognise(a.id)
    if named is None or named.source != "li":
        die(f"{a.id!r} is not an act of Liechtenstein: write li/ and its number in the gazette, such as li/1921.015 for LGBl. 1921 Nr. 15. Find it with `fazan search --in li WORDS`", EXIT_USAGE, tool=TOOL)
    return _act(named.id.partition("/")[2])


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"No act of Liechtenstein has {a.query!r} in its title or as its abbreviation", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def cmd_text(a: argparse.Namespace) -> None:
    act = _request(a)
    day = _law._check_date8(a.as_of, "--as-of") or _law._today8()
    if a.article:
        w = wording(act, a.article, day)
        _absent(act, a.article, [w])
        version, state, printed, label = w.version, w.state, [w.printed], " / ".join(dict.fromkeys(u.label for u in w.units)) if w.units and len(w.units) < 4 else _name(a.article)[1]
        gaps = [w.unread] if w.unread else []
    else:
        version, state, mark, unread = _version(act, day)
        if version is None:
            die(f"{act.id}: {unread or f'{mark}. See {act.page}'}", EXIT_UPSTREAM if unread else EXIT_NOT_FOUND, tool=TOOL)
        units = act.text(version).units
        if not units:
            die(f"Lilex has no text of {act.id} for {_iso(day)} that a program can read: open {act.link(version)} or its PDF", EXIT_UPSTREAM, tool=TOOL)
        printed, label, gaps = [_printed(u, ["NOT IN FORCE on this date: repealed"] if u.gone else [f"text of the act since {version.begins}"]) for u in units], "", []
    missing = pending(act, day)
    for told in (*(f"NOT IN THIS TEXT: {m}" for m in missing), *gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {act.id}: {told}", tool=TOOL)
    text = act.text(version) if version else None
    title = f"{act.title}{f', {label}' if label else ''}"
    head = [f"# {title}", "", f"- **Act:** `{act.id}`", f"- **Citation URL:** {act.link(version)}", f"- **Text of:** {_iso(day)}", f"- **Source:** {_law.CREDITS['li']}"]
    head += [f"- **WARNING, not in this text:** {m}" for m in missing] + [f"- **WARNING:** {g}" for g in gaps]
    write_artifact(
        a.out,
        safe_filename(f"{act.id}{f'_{_name(a.article)[0]}' if a.article else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(printed)]) + "\n",
        kind="law",
        source_url=text.url if text else act.page,
        retrieved_at=text.retrieved if text else now_iso(),
        source_bytes=text.body if text else None,
        citation_url=act.link(version),
        version_or_as_of=day,
        extra={"id": act.id, "jurisdiction": "li", "official": True, "article": label or None, "act_status": state, "gaps": gaps, "unmerged_changes": missing},
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("li", help="Law of Liechtenstein from Lilex, each act as it stood on a day").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find an act by the words of its title or by its abbreviation")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day")
    p.add_argument("id", help='li/1921.015, "LGBl. 1921 Nr. 15", or the address of the act on gesetze.li')
    p.add_argument("--article", help='7, "Art. 13bis", "§ 1090 Art. 1", or "LGBl. 2025 Nr. 15" for the transitional rules of an act that changed it')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the rules of the acts that changed the provision", comparison)
    p.add_argument("id")
    p.add_argument("--article")
