"""Laws of Bayern: `fazan law de-by search|text|applicable`.

BAYERN.RECHT gives an act as one page with today's words and "Text gilt ab". That day alone proves nothing: the press act has one of
2018 and words of 2019. The register of changes (Fortführungsnachweis) says for every act which articles a change touched and when the
changing act was made, not when it started. So an earlier day is proven when nothing in the register touched the article for ten years
before it, or when the whole act was quiet since; see `one_text`.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any
from urllib.parse import urljoin

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die
from fazan.act import recognise
from fazan.ch_cantons import covers
from fazan.de_laender import _DATE, _FINAL, Unit, Words, _flat, _numbered, _wanted, day8
from fazan.one_text import Change, Law, Provision, absent, add_parser as add_commands, ranked
from fazan.passages import heading

TOOL, CODE = "law", "de-by"
SITE = "https://www.gesetze-bayern.de/Content/Document/"
REGISTER = SITE + "ffn"
YEAR = 10000  # for YYYYMMDD: how long a change may wait for its start before "Text gilt ab" is trusted
COLLECTED = "19830101"  # the collection BayRS holds the law of this day; the register names no change from before
LIMITS = (
    "this source has only today's words. Its register names the articles that a change touched and the day the changing act was made, not the day it started. "
    "Say in the answer that older wordings were not found here. Federal law, by-laws of municipalities and rulings were not looked for",
)
_LINE = re.compile(r"\d+\)\s*(?P<what>.*?)\s*\((?P<act>[^()]*(?:\([^()]*\)[^()]*)*)\)\W*")
_MADE = re.compile(r"\b(\d{2})\.(\d{2})\.(\d{4})\b")
_RANGE = re.compile(r"(\d+)\s*[a-z]?\s*(?:bis|[-–])\s*(?:Art\.|§+)?\s*(\d+)")
_PLACE = re.compile(r"\d+(?:\s?[a-z](?![\w.]))?")
_ELSEWHERE = re.compile(r"(?:IÜ|Inhaltsübersicht|Überschrift|Anl(?:age|\.)?n?|Präambel|Fußnoten?|geänd\.?|geändert|aufgeh\.?|aufgehoben|eingef\.?|eingefügt|angef\.?|neu|gef\.?|gefasst|und|[\s,;.])*")
_ALL = re.compile(r"mehrfach|\bff\b|Teil|Abschn|Kap|Titel|Buch|alle|ganz|gesamt", re.I)


@dataclass(frozen=True)
class Entry:
    """An act in the register."""

    slug: str
    title: str
    changes: tuple[str, ...]


def _page(url: str) -> tuple[Any, bytes, str]:
    status, body, headers, _ = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    doc = _law._html_doc(body, {}) if status == 200 and body.strip() else None
    if doc is None:
        die(f"{url} gave no text (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return doc, body, headers[RETRIEVED_AT]


def register() -> dict[str, Entry]:
    """Every act and ordinance in force, by its name in small letters. One page of 1 MB."""
    held: dict[str, Entry] = {}
    slug, title, changes = "", "", []
    for row in [*_page(REGISTER)[0].xpath("//tr"), None]:
        links = row.xpath("./td[2]/a[@href]") if row is not None else []
        said = _flat(" ".join(row.xpath("string(./td[2])").split())) if row is not None else ""
        if row is None or links or not re.match(r"\d+\)", said):
            if slug:
                held.setdefault(slug.lower(), Entry(slug, title, tuple(changes)))
            slug, title, changes = "", "", []
            if links and re.fullmatch(r"\w+", links[0].get("href")):
                slug, title = links[0].get("href"), said
        elif slug:
            changes.append(said)
    if len(held) < 2:
        die(f"{REGISTER} did not give the list of laws; try again later", EXIT_UPSTREAM, tool=TOOL)
    return held


def touches(what: str, unit: Unit) -> bool:
    """Whether the words of the register can mean this article. Every number counts, also that of a paragraph: too many, never too few."""
    if _ALL.search(what) or not unit.kind:
        return True
    numbers = [re.sub(r"\s", "", n).lower() for n in _PLACE.findall(what)]
    if not numbers:
        return not _ELSEWHERE.fullmatch(what)
    first, _, last = unit.key.partition("–")
    mine = {int(re.match(r"\d+", k)[0]) for k in (first, last or first)}
    return any(re.match(r"\d+", n)[0] == n and int(n) in mine or covers(unit.key, n) for n in numbers) or any(int(a) <= n <= int(b) for a, b in _RANGE.findall(what) for n in mine)


def _change(line: str) -> tuple[str, Change]:
    """(what it touched, the act). A line that cannot be read counts as a change of the whole act, made today."""
    found = _LINE.fullmatch(line)
    days = ["".join(d[::-1]) for d in _MADE.findall(found["act"])] if found else []
    if not days:
        return "mehrfach", Change(f"{line} (register of changes)", _law._today8())
    return found["what"], Change(found["act"], max(days))


def _own(entry: Entry, units: list[Unit]) -> tuple[Change, str]:
    """(the act itself as its first change, the day it started when that is one certain day)."""
    days = [day8(d) for d in _DATE.findall(entry.title)]
    if not days:
        return Change("the act itself, without a day in the register", _law._today8()), ""
    made = days[-1]
    if re.search(r"BayRS|BayBS|berein", entry.title):
        return Change(f"the act as collected on {_law._iso_date(COLLECTED)}", max(made, COLLECTED)), ""
    if "Bekanntmachung" in entry.title:
        return Change(f"the new publication of {_law._iso_date(made)}", made), ""
    said = " ".join(line for u in units if u.kind and re.search(r"in-?\s?kraft", u.title, re.I) for line in u.lines)
    starts = {day8(d) for d in _DATE.findall(said)}
    begins = next(iter(starts)) if len(starts) == 1 and re.search(r"tritt am .{4,20}\d{4} in Kraft", said) and "abweichend" not in said.lower() else ""
    begins = begins if begins >= made else ""
    return Change("the act itself", made, begins), begins


def _units(doc: Any) -> list[Unit]:
    units: list[Unit] = []
    for block in doc.xpath("//*[@id='content']//div[@class='cont']"):
        heads = block.xpath("./div[@class='paraheading']")
        if not heads:
            continue  # the title of the act or of a chapter, with the list of its articles
        words = Words(SITE, {})
        feet = [_flat(e.text_content()) for e in block.xpath(".//*[contains(concat(' ',@class,' '),' fn ')]")]
        for link in block.xpath(".//*[contains(concat(' ',@class,' '),' fn ')] | .//a[contains(@class,'footnotelink')]"):
            link.drop_tree()
        number, title = (_flat(" ".join(words.said(e) for e in heads[0].xpath(f".//*[contains(@class,'{c}')]"))) for c in ("paranr", "paratitel"))
        unit = _numbered(number) or Unit("", f"part-{sum(not u.kind for u in units) + 1}", number or title or "Annex")
        unit.label, unit.title = number or unit.label, title if number else ""
        unit.lines = [line for e in block if isinstance(e.tag, str) and e is not heads[0] for line in words.lines(e)]
        unit.notes = [(note, "") for note in feet]
        units.append(unit)
    return units


def read(asked: str, article: str | None) -> Law:
    found = recognise(asked)
    if found is None or found.source != CODE:
        die(f"{asked!r} is not a law of Bayern: write de-by/ and its name on gesetze-bayern.de, such as de-by/BayPrG. Find it with `fazan search --in de-by WORDS`", EXIT_USAGE, tool=TOOL)
    entry = register().get(found.id.partition("/")[2].lower())
    if entry is None:
        die(f"the register of BAYERN.RECHT has no act or ordinance {found.id} in force. Find it with `fazan search --in de-by WORDS`. Administrative rules and repealed acts are not in it", EXIT_NOT_FOUND, tool=TOOL)
    link = SITE + entry.slug
    doc, body, came = _page(f"{link}/true")
    box = _flat(" ".join(doc.xpath("string(//*[@id='doc-metadata'])").split()))
    since = _DATE.search(box.partition("Text gilt ab")[2].partition("Fassung")[0])
    units = _units(doc)
    if not since or not units or not doc.xpath(f"//a[starts-with(@href,'/Content/Pdf/{entry.slug}?')]"):
        die(f"{link} did not give the text of {found.id} with its day; try again later", EXIT_UPSTREAM, tool=TOOL)
    said_since, today = day8(since.groups()), _law._today8()
    changes = [_change(line) for line in entry.changes]
    quote = _flat(" ".join(doc.xpath("string(//*[contains(@class,'standangabe')])").split()))
    last = [day8(d) for d in _DATE.findall(quote.partition("zuletzt")[2])]
    if last and max(last) > max((c.made for _, c in changes), default=""):
        changes.append(("mehrfach", Change(f"act of {_law._iso_date(max(last))}, not in the register yet", max(last))))
    own, begins = _own(entry, units)
    # Editors do not move "Text gilt ab" for every change, so the day is trusted only a year after the last act was made.
    shown = min(today, max([said_since, *(str(int(c.made) + YEAR) for c in (own, *(c for _, c in changes)))]))
    young = {c for _, c in changes if c.made > said_since and int(c.made) + YEAR > int(today)}
    rulings = [line for line, (what, _) in zip(entry.changes, changes) if not what]

    def provision(u: Unit) -> Provision:
        mine = [c for what, c in changes if what and touches(what, u)]
        return Provision(
            u.pid, u.label, u.title, tuple(u.lines), notes=tuple(words for words, _ in u.notes), changes=(own, *mine), coming=tuple(c for c in mine if c in young), begins=begins, gone=u.gone,
            open=tuple(f"the register names this for the whole act, without a change of words: {line}. Look at what it says" for line in rulings),
        )

    chosen = units
    if article:
        kind, key = _wanted(article)
        held = [u for u in units if covers(u.key, key) and u.kind] or [u for u in units if not u.kind and u.label.lower().startswith(key)]
        chosen = [u for u in held if u.kind == kind] or held
        if not chosen:
            absent(f"{CODE}/{entry.slug}", article, link)
    ends = [u for u in units if u.kind and _FINAL.search(u.title) and not u.gone and u not in chosen] if article else []
    name = f"{CODE}/{entry.slug}"
    return Law(
        name, re.sub(r" \(S\. .*", "", entry.title), link, f"{link}/true", came, body, shown, today, tuple(map(provision, chosen)), one=bool(article), limits=LIMITS,
        rules=tuple((name, heading(f"{u.pid} — {u.label}{f': {u.title}' if u.title else ''}", []), tuple(u.lines)) for u in ends),
    )


def find(query: str) -> list[dict[str, str]]:
    return ranked([{"id": f"{CODE}/{e.slug}", "title": e.title, "citation_url": urljoin(SITE, e.slug)} for e in register().values()], query)


def add_parser(top: Any) -> None:
    add_commands(top, CODE, "Laws of Bayern: today's words, and on earlier days when the register of changes shows that nothing touched them. No older wordings, no federal law", read, find)
