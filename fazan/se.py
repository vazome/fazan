"""Swedish law from the open data of the parliament: `fazan law se search|text|applicable`.

The parliament (Riksdagen) copies the consolidated texts of the government offices. A changed section ends with the act that last
changed it, "Lag (2022:835).", and the transitional provisions behind the text say when many of these acts started and what they
mean for older cases. A wording that is still to come stands beside today's with "/Träder i kraft I:2027-01-01/". Repealed acts stay,
with the day of their end. So today's words are proven back to the last change; earlier wordings are not here.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field, replace
import json
import re
from typing import Any

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die
from fazan.act import recognise
from fazan.one_text import Change, Law, Provision, absent, add_parser as add_commands, ranked
from fazan.passages import heading

TOOL = "law"
DATA = "https://data.riksdagen.se/"
MAX_RULES = 6
LIMITS = (
    "this is the parliament's copy of the text of the government offices, which has no earlier wordings: a section names only the act that changed it last. "
    "Say in the answer that a temporary change that has ended was not looked for",
)
_CHAPTER = re.compile(r"(?P<n>\d+(?: [a-z])?) ?kap\.\s*(?P<marks>(?:/[^/]{5,70}/\s*)*)(?P<title>(?![^\n]*§)(?:[A-ZÅÄÖ(\"”].*)?)", re.S | re.I)
_SECTION = re.compile(r"(?P<n>\d+(?: [a-z]{1,2})?) ?§ ?(?P<marks>\s*(?:/[^/]{5,70}/\s*)*)(?P<rest>.*)", re.S)
_MARK = re.compile(r"/\s*(?P<of>\w+ )?(?P<what>träder i kraft I|upphör att gälla U):\s*(?P<day>[^/]+?)\s*/", re.I)
_LAST = re.compile(r"(?:\b(?:Lag|Förordning|Balk|Kungörelse|Tillkännagivande)\s*)\((?P<n>\d{4}:\d+)\)\.?$", re.I)
_GLUED = re.compile(r"(\b(?:Lag|Förordning)\s*\(\d{4}:\d+\)\.) *\n(?=[A-ZÅÄÖ]).*", re.S)  # the next heading, on the line behind the act
_GONE = re.compile(r"^(?:paragrafen )?har (?:upphävts|upphört att gälla)\b.*?(?:\((?P<n>\d{4}:\d+)\))?", re.I)
_STARTS = re.compile(r"(?:träder|trädde|skall träda|ska träda) i\s+kraft\b[^.]*(?:\.(?!\s+[A-ZÅÄÖ\d])[^.]*)*", re.I)


def _flat(words: str) -> str:
    return " ".join(words.split())


def _joined(paragraph: str) -> str:
    """The lines of a paragraph as one. A word cut at a line end keeps its hyphen: nothing tells whether it has one."""
    out = ""
    for line in (_flat(x) for x in paragraph.split("\n")):
        if line:
            together = re.search(r"\w-$", out) and re.match(r"[\w(]", line) and not re.match(r"(?:och|eller|samt|respektive|till|resp\.)\b", line)
            out += line if together or not out else f" {line}"
    return out


def _cut_words(paragraph: str) -> list[str]:
    return [f"{a}{b}" for a, b in re.findall(r"(\w*[^\W\d]-) ?\n\s*(\w+)", paragraph) if b not in ("och", "eller", "samt", "respektive", "till")]


@dataclass
class _Section:
    chapter: str
    number: str
    starts: str = ""  # the day it says it will start, "?" when the government decides
    ends: str = ""
    paragraphs: list[str] = field(default_factory=list)
    unsure: bool = False  # a line in it looks like another section

    @property
    def pid(self) -> str:
        return ((f"{self.chapter}:" if self.chapter else "") + self.number).replace(" ", "")

    @property
    def label(self) -> str:
        return (f"{self.chapter} kap. " if self.chapter else "") + f"{self.number} §"


def _of_heading(mark: re.Match[str]) -> bool:
    return (mark["of"] or "").lower().startswith("rubrik")


def _marks(text: str) -> dict[str, str]:
    """{"starts": day, "ends": day}, "?" for a day that the government still decides. The marks of a heading say nothing about the words."""
    out = {}
    for m in _MARK.finditer(text):
        if not _of_heading(m):
            day = m["day"].replace("-", "")
            out["starts" if m["what"].lower().startswith("träder") else "ends"] = day if re.fullmatch(r"\d{8}", day) else "?"
    return out


def _order(number: str) -> tuple[int, str]:
    n, _, letter = number.partition(" ")
    return int(n), letter


def sections(text: str) -> tuple[list[_Section], dict[str, str], dict[str, list[str]]]:
    """(the sections, the marks on the whole act, act -> its transitional provisions)."""
    text = text.replace("\r", "")
    head, found, tail = text.rpartition("\nÖvergångsbestämmelser")
    if not found or not re.match(r"\s*\d{4}:\d+\s*\n", tail):
        head, tail = text, ""
    rules: dict[str, list[str]] = {}
    act = ""
    # Some files write the number of the next act right under the rules of the one before it.
    tail = re.sub(r"\n[ \t]*(\d{4}:\d+)[ \t]*(?=\n)", r"\n\n\1\n", tail)
    for part in re.split(r"\n\s*\n", tail):
        if re.fullmatch(r"\s*\d{4}:\d+\s*", part):
            act = part.strip()
        elif act and part.strip():
            rules.setdefault(act, []).append(_joined(part))
    out: list[_Section] = []
    whole: dict[str, str] = {}
    chapter, of_chapter, waiting = "", {}, {}
    for part in filter(str.strip, re.split(r"\n\s*\n", head)):
        part = part.strip()
        first = _MARK.match(part)
        while first and (rest := part[first.end() :].strip()) != part:  # marks that stand before a chapter, a heading or the act
            if _of_heading(first):
                break
            waiting |= _marks(first[0])
            part, first = rest, _MARK.match(rest)
        if not part:
            continue
        if not out and not chapter and waiting:
            whole, waiting = waiting, {}
        if (m := _CHAPTER.fullmatch(part)) and (m["title"] or m["marks"] or len(part) < 12):
            chapter, of_chapter, waiting = m["n"], waiting | _marks(m["marks"]), {}
            continue
        m = _SECTION.fullmatch(part)
        if m and not m["marks"].strip() and not re.match(r"[A-ZÅÄÖ\"”(\[/]|har upph|\d+\.|$", m["rest"], re.I if m["rest"].startswith("har upph") else 0):
            m = None  # "2 § gäller inte ..." is a sentence about a section
        if m:
            before = next((s for s in reversed(out) if s.chapter == chapter), None)
            if before and _order(m["n"]) < _order(before.number):
                before.unsure, m = True, None
        if m:
            marks = whole | of_chapter | waiting | _marks(m["marks"])
            out.append(_Section(chapter, m["n"], marks.get("starts", ""), marks.get("ends", ""), [m["rest"]] if m["rest"].strip() else []))
            waiting = {}
        elif out and out[-1].chapter == chapter:
            out[-1].paragraphs.append(part)
    return out, whole, rules


def _headings_off(paragraphs: list[str]) -> list[str]:
    """The paragraphs without the headings of the next section, which stand behind the act named last or have no full stop."""
    kept = [_GLUED.sub(r"\1", p) for p in paragraphs]
    for n in reversed(range(len(kept))):
        if _LAST.search(_flat(kept[n])):
            return kept[: n + 1]
    n = len(kept)
    while n > 1 and len(line := _flat(kept[n - 1])) < 160 and not re.search(r"[.:;,!?]$", line) and re.match(r"/?[A-ZÅÄÖ]", line):
        n -= 1
    return kept[:n] if re.search(r"[.!?)]$", _flat(kept[n - 1])) else kept


def _start_of(rule: list[str]) -> tuple[str, bool]:
    """(the day on which an act had started with all its parts, "" when it does not say so, whether it started in parts)."""
    told = [re.split(r"(?<=\d{4})\.\s", m[0])[0] for words in rule for m in _STARTS.finditer(words)]
    if not told or any("bestämmer" in x for x in told):
        return "", False
    first = _law.dates_in(told[0])
    days = [d for x in told for d in _law.dates_in(x)]  # a later sentence can give one section a later start
    parts = bool(re.search(r"i fråga om|i övrigt|såvitt avser|utom", told[0])) or bool(first) and max(days) > max(first)
    return (max(days), parts) if first else ("", False)


def _page(number: str) -> str:
    return f"{DATA}dokument/sfs-{number.replace(':', '-')}"


def _provision(versions: list[_Section], rules: dict[str, list[str]], begins: str, itself: list[Change], reprint: str, today: str) -> Provision:
    """The wording of today, with those that are still to come as changes."""
    here = [s for s in versions if s.starts <= today and s.starts != "?"]
    # A number that was free again and got a new section stands there twice, first as repealed.
    here = [s for s in here if not (s.paragraphs and _GONE.match(_flat(s.paragraphs[0])))] or here[-1:]
    s = max(here, key=lambda x: x.starts) if here else versions[0]
    twice = [x for x in here if x is not s and x.starts == s.starts and list(map(_joined, _headings_off(x.paragraphs))) != list(map(_joined, _headings_off(s.paragraphs)))]
    words = _headings_off(s.paragraphs)
    lines = [_joined(p) for p in words]
    named = _LAST.search(lines[-1]) if lines else None
    gone = _GONE.match(lines[0]) if len(lines) == 1 else None
    number = (named or gone and re.search(r"\((?P<n>\d{4}:\d+)\)", lines[0]) or {"n": ""})["n"]
    done = list(itself)
    told: list[str] = []
    if number:
        starts, parts = _start_of(rules.get(number, []))
        done.append(Change(f"SFS {number}", number[:4], s.starts or starts))
        if parts:
            told.append(f"SFS {number}, the last change, started in parts. The latest of its days is taken here: {rules[number][0][:300]!r}")
    elif s.starts:
        done.append(Change("the wording with a start of its own", s.starts, s.starts))
    elif reprint:
        done.append(Change(f"the act as printed again in {reprint}", re.search(r"\d{4}", reprint)[0]))
    if twice:
        told.append(f"the source has another text with the number {s.label}: {' / '.join(map(_joined, twice[0].paragraphs))[:300]!r}. Compare both with the page")
    if s.unsure:
        told.append(f"a line in the text of {s.label} looks like the start of another section: compare it with the page")
    coming = []
    for later in versions:
        if later is not s and (later.starts == "?" or later.starts > today):
            new = [_joined(x) for x in _headings_off(later.paragraphs)]
            by = _LAST.search(new[-1]) if new else None
            name = f"SFS {by['n']}" if by else "a new wording"
            coming.append(Change(f"{name}: {' / '.join(new)[:300]!r}", by["n"][:4] if by else today, "" if later.starts == "?" else later.starts))
    cut = [w for p in words for w in _cut_words(p)]
    notes = [f"last changed by SFS {number}"] if number else []
    notes += [f"the source cuts these words at the end of a line, and their hyphen may not belong to them: {', '.join(cut)}"] if cut else []
    notes += [f"still to come{f', from {_law._iso_date(c.starts)}' if c.starts else ', on a day that the government decides'}: {c.name}" for c in coming]
    notes += ["the words end on a day that the government decides"] if s.ends == "?" else []
    never = "" if here else "the source marks it as still to come" + (f", from {_law._iso_date(s.starts)}" if s.starts != "?" else ", on a day that the government decides")
    return Provision(s.pid, s.label, "", () if gone else tuple(lines), tuple(notes), tuple(done), tuple(coming), begins, "" if s.ends == "?" else s.ends, never, bool(gone), open=tuple(told))


def _wanted(found: list[_Section], article: str) -> list[_Section]:
    before, _, behind = article.lower().partition("§")  # "7 § första stycket"
    said = (before if re.search(r"\d", before) else behind).strip()
    m = re.fullmatch(r"(?:(\d+) ?([a-z])? ?(?:kap(?:itlet|\.)?|:) *)?(\d+) ?([a-z]{1,2})?", said)
    if not m:
        die(f"{article!r} is not a section: write 7, 2 a or, with a chapter, 12:46", EXIT_USAGE, tool=TOOL)
    chapter, number = (" ".join(filter(None, pair)) for pair in ((m[1], m[2]), (m[3], m[4])))
    same = [s for s in found if s.number == number and (not chapter or s.chapter == chapter)]
    if len(kinds := list(dict.fromkeys(s.pid for s in same))) > 1:
        die(f"this act has a section {number} in more than one chapter: write {', '.join(kinds[:5])}{' ...' if len(kinds) > 5 else ''}", EXIT_USAGE, tool=TOOL)
    return same


def read(asked: str, article: str | None) -> Law:
    named = recognise(asked)
    if not named or named.source != "se":
        die(f"{asked!r} is not a Swedish act: write se/1982:80, \"SFS 1982:80\" or its address on data.riksdagen.se. Find it with `fazan search --in se WORDS`", EXIT_USAGE, tool=TOOL)
    number = named.id.partition("/")[2]
    url = f"{_page(number)}.json"
    status, body, headers, _ = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    if status == 404:
        die(f"the parliament has no SFS {number}. Acts that only change another one are not in its data, and some old ones are missing too: look for it with `fazan search --in se WORDS`", EXIT_NOT_FOUND, tool=TOOL)
    try:
        held = json.loads(body)["dokumentstatus"] if status == 200 else None
        doc = held["dokument"]
        rows = held["dokuppgift"]["uppgift"]
        facts = {str(u["kod"]): _flat(str(u["text"] or "")) for u in (rows if isinstance(rows, list) else [rows])}
        right = doc["beteckning"] == number and doc["typ"] == "sfs"
        text, title, shown = str(doc["text"] or ""), _flat(doc["titel"]), str(doc["publicerad"])[:10].replace("-", "")
    except (ValueError, KeyError, TypeError):
        die(f"the parliament gave no usable answer for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    if not right or not re.fullmatch(r"\d{8}", shown):
        die(f"the parliament sent another document for {url}, or one without its day; try again later", EXIT_UPSTREAM, tool=TOOL)
    found, whole, rules = sections(text)
    if not found:
        die(f"the parliament's text of SFS {number} has no sections that can be read here: look at {_page(number)}.html", EXIT_UPSTREAM, tool=TOOL)
    today = _law._today8()
    made = facts.get("utfardad", "").replace("-", "")
    made = made if re.fullmatch(r"\d{8}", made) else number[:4]
    start, parts = _start_of(rules.get(number, []))
    if start and not parts:
        begins, itself = start, []
    else:  # an act of which only parts have started is proven from the last of its days
        begins, itself = "", [Change(f"SFS {number}, the act itself", made, start)]
    ended = facts.get("upphavd", "")[:10].replace("-", "")
    link = f"{_page(number)}.html"
    if article:
        chosen = _wanted(found, article)
        if not chosen:
            absent(named.id, article, link)
    else:
        chosen = found
    groups: dict[str, list[_Section]] = {}
    for s in chosen:
        groups.setdefault(s.pid, []).append(s)
    provisions = [_provision(g, rules, begins, itself, facts.get("omtryck", ""), today) for g in groups.values()]
    if re.fullmatch(r"\d{8}", ended):
        by = facts.get("upphnr", "")
        provisions = [replace(p, repealed=ended, notes=(*p.notes, f"the act was repealed from {_law._iso_date(ended)}{f' by {by}' if by else ''}")) for p in provisions]
    told = [f"{doc['subtitel'].strip()}: up to this act the changes are in the text"] if doc.get("subtitel") else []
    provisions = [replace(p, notes=(*p.notes, *told)) for p in provisions] if article else provisions
    return Law(named.id, title, link, url, headers[RETRIEVED_AT], body, shown, "", tuple(provisions), one=bool(article), limits=LIMITS, rules=_rules(provisions[0], rules, number) if article else ())


def _rules(p: Provision, rules: dict[str, list[str]], number: str) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    """The transitional provisions of the last change, and of each act whose own ones name the section, the newest first; those of the act itself last."""
    chapter, _, section = p.pid.rpartition(":")
    section = re.sub(r"(?<=\d)(?=[a-z])", " ", section)
    names = re.compile((rf"\b{re.sub(r'(?<=\d)(?=[a-z])', ' ', chapter)} kap\.[^.]{{0,80}}" if chapter else "") + rf"(?<![\w-]){section}(?: (?:och|eller|samt) \d+(?: [a-z])?)* ?§")
    last = {c.name.removeprefix("SFS ") for c in p.changes}
    acts = [n for n in reversed(rules) if n in last or n != number and any(names.search(words) for words in rules[n])][:MAX_RULES]
    return tuple((f"SFS-{n.replace(':', '-')}", heading(f"SFS-{n.replace(':', '-')} — Övergångsbestämmelser, SFS {n}", []), tuple(rules[n])) for n in dict.fromkeys([*acts, *([number] if number in rules else [])]))


def find_laws(query: str) -> list[dict[str, str]]:
    """Acts by the words of their title. The search of the parliament looks in the whole text: those with the words in the title are kept."""
    rows: list[dict[str, str]] = []
    for page in (1, 2, 3):
        status, body, _, _ = cached_get(f"{DATA}dokumentlista/", params={"sok": query, "doktyp": "sfs", "sort": "rel", "sortorder": "desc", "utformat": "json", "p": page}, timeout=60.0, ttl_s=1800, min_interval_s=1.0, tool=TOOL)
        try:
            held: dict[str, Any] = json.loads(body)["dokumentlista"] if status == 200 else {}
            found = held["dokument"] if int(held["@traffar"]) else []
            for r in found if isinstance(found, list) else [found]:
                rows.append({"id": f"se/{r['beteckning']}", "title": _flat(r["titel"]), "citation_url": f"{_page(r['beteckning'])}.html"})
            pages = int(held["@sidor"])
        except (ValueError, KeyError, TypeError):
            die(f"the search of the parliament gave no usable answer (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        if page >= pages or any(query.lower() in r["title"].lower() for r in rows):
            break
    return ranked(list({r["id"]: r for r in rows}.values()), query)


def add_parser(top: argparse._SubParsersAction) -> None:
    add_commands(top, "se", "Swedish acts and ordinances from the parliament's open data: today's text, with the act that last changed each section", read, find_laws)
