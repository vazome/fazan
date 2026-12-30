"""Irish acts from the Law Reform Commission and the Irish Statute Book: `fazan law ie search|text|applicable`.

The Commission keeps a revised text of the acts most used, and notes under each section which act changed it and the day that change
started. The Statute Book has a table for each act with the start of its sections and all later changes, and marks those that the
revised text lacks. So today's words are proven back to the last change of the section. For days before it, `ie_revisions` reads the
earlier revisions. Acts without a revised text are not read.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
import re
from typing import Any, Iterator

from lxml import html

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die
from fazan.act import recognise
from fazan.one_text import Change, Law, Provision, absent, add_parser as add_commands, ranked
from fazan.passages import heading

TOOL = "law"
REVISED = "https://revisedacts.lawreform.ie/"
BOOK = "https://www.irishstatutebook.ie/"
MAX_ACTS = 4  # changing acts read for their transitional rules
MAX_OWN = 6
LATE = 40  # days: the Statute Book brings its tables up to date about once a month
LIMITS = ("a change made after the day of the tables of the Irish Statute Book is missing. Say in the answer up to which day the source was checked",)
_SIGN = r"\d+[A-Z]{0,4}"
_ITEM = re.compile(rf"({_SIGN})(?:\([^)\s]*\))*")
_TEXTUAL = re.compile(r"\b(?<!may be )(?:amended|inserted|substituted|deleted|repealed|revoked|designated|renumbered|added|replaced|ceases|expired)\b", re.I)
_NUMBER = re.compile(r"\bS\.I\. No\.? \d+ of \d{4}|\b\d+[/.]\d{4}\b")
_DAY = re.compile(r"\((\d{1,2})\.(\d{1,2})\.(\d{4})")
_PENDING = re.compile(r"\bnot (?:yet )?(?:been )?commenced\b", re.I)
_GONE = re.compile(r"^\W*F?\d*\W*(?:repealed|deleted|revoked)\b", re.I)
_OWN_RULES = re.compile(r"\bcommencement\b(?! of)|transition|saving", re.I)
_WAITS = "the table of the Irish Statute Book says that it has not been commenced"
_DOTS = re.compile(r"[\s….\[\]]*")


def _flat(words: str) -> str:
    return re.sub(r" ([,;)])", r"\1", " ".join(words.replace("\xa0", " ").split()))


def _said(node: Any) -> str:
    return _flat(node.text_content())


def _has(name: str) -> str:
    return f"contains(concat(' ', normalize-space(@class), ' '), ' {name} ')"


def _page(url: str, pace: float) -> tuple[int, Any, bytes, str, str]:
    """(status, root, bytes, address, when)."""
    status, body, headers, final = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=pace, tool=TOOL)
    return status, html.document_fromstring(body or b"<html/>", parser=html.HTMLParser(encoding="utf-8", huge_tree=True)), body, final, headers.get(RETRIEVED_AT, "")


# ---------------- which sections a row or a note is about ----------------


def _order(number: str) -> tuple[int, str]:
    digits, letters = re.fullmatch(r"(\d+)([A-Z]*)", number).groups()
    return int(digits), letters


def _listed(text: str) -> tuple[list[tuple[str, str]], bool]:
    """([(first, last)], whether every word of it was understood) of "34(a)(i), 36-38 amended"."""
    out: list[tuple[str, str]] = []
    at = 0
    while found := _ITEM.match(text, at):
        first, at = found[1], found.end()
        if (span := re.compile(r"\s*[-–]\s*").match(text, at)) and (last := _ITEM.match(text, span.end())):
            out.append((first, last[1]))
            at = last.end()
        else:
            out.append((first, first))
            if span and (rest := re.compile(r"(?:\([^)\s]*\))+").match(text, span.end())):  # "25(5)-(7)"
                at = rest.end()
        while more := re.compile(r"\s*(?:,|and\b|&)\s*(?:\([^)\s]*\))+(?:\s*[-–]\s*(?:\([^)\s]*\))+)?").match(text, at):  # "12(1), (2)"
            at = more.end()
        joined = re.compile(r"\s*(?:,|and\b|&)\s*(?=\d)").match(text, at)
        if not joined:
            break
        at = joined.end()
    return out, bool(out)


def covers(how: str, pid: str) -> bool | None:
    """Whether a row of the Statute Book, such as "Ss. 3A-3C inserted", is about a provision. None: it is about the act, or cannot be read."""
    if len(parts := [part for part in re.split(r"(?=\b[Ss]ch(?:edules?|s)?\b)", how) if part.strip()]) > 1:  # "S. 9, Schs. 1, 2"
        told = [covers(part, pid) for part in parts]
        return True if True in told else None if set(told) == {None} else False
    if whole := re.match(r"[Ss]ch(?:edules?|s)?\b\.? ?", how):
        spans, _ = _listed(how[whole.end() :])
        return pid.startswith("sch") and (not spans or not pid[3:] or any(_order(a) <= _order(pid[3:]) <= _order(b) for a, b in spans))
    found = re.match(r"[Ss]s?\.? ?(?=\d)", how) or re.search(r"\(ss?\. ?(?=\d)", how)
    spans, read = _listed(how[found.end() :]) if found else ([], False)
    if not read:
        return None
    if pid.startswith("sch"):
        return False
    number = pid.removeprefix("s")
    return any(_order(a) <= _order(number) <= _order(b) for a, b in spans)


# ---------------- the table of the Statute Book ----------------


@dataclass(frozen=True)
class Effect:
    how: str  # "S. 34(a)(i) amended"
    by: str  # "3/2026, s. 12(1)(a)"
    starts: str  # "" when it has not started
    applied: bool  # False: the revised text does not hold it
    waits: bool  # the table says that it has not been commenced


@dataclass(frozen=True)
class Table:
    current: str  # the day up to which it was kept
    starts: tuple[tuple[str, str], ...]  # ("Ss. 1-11", day), without a day when the row says that they have not been commenced
    effects: tuple[Effect, ...]


def _rows(root: Any, name: str) -> Iterator[list[Any]]:
    for table in root.xpath(f"//*[@id='{name}']/following-sibling::table[1]"):
        for row in table.xpath(".//tr[td]"):
            yield row.xpath("./td")


def _table(year: str, number: str) -> Table:
    status, root, _, url, _ = _page(f"{BOOK}eli/isbc/{year}_{number}.html", 5.0)
    told = re.search(r"Updated to (\d{1,2} \w+ \d{4})", _flat(" ".join(root.itertext())))
    day = _law.dates_in(told[1]) if told else []
    if status != 200 or not day or not root.xpath("//*[@id='commencement']"):
        die(f"the Irish Statute Book gave no table of changes for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    starts = tuple((_said(r[0]), "" if any(_PENDING.search(_said(c)) for c in r[1:]) else max(_law.dates_in(_said(r[1])), default="?")) for r in _rows(root, "commencement") if len(r) > 1)
    effects = []
    how = ""
    for r in _rows(root, "effects"):
        cells = [*map(_said, r), "", "", ""]
        how = cells[0] or how
        unapplied = any("unapplied" in (c.get("class") or "").split() for c in r)
        effects.append(Effect(how, cells[1], max(_law.dates_in(cells[2]), default=""), not unapplied, bool(_PENDING.search(f"{cells[2]} {cells[3]}"))))
    return Table(day[0], starts, tuple(effects))


# ---------------- the revised text ----------------


def _name(by: str, titles: dict[str, str]) -> tuple[str, str]:
    """(the act as people cite it, its year) of the words of a row or a note."""
    found = _NUMBER.search(by)
    if not found:
        return by[:120] or "an act that is not named", ""
    number = found[0].replace(".", "/") if found[0][0].isdigit() else found[0]
    return (f"{titles[number]} ({number})" if number in titles else number if number.startswith("S") else f"act {number}"), number[-4:]


def _notes(node: Any) -> list[tuple[str, str, Any]]:
    """(its sign "F142", its words, the note) of the notes that stand right under a part of the act."""
    out = []
    for n in node.xpath(f"./div[{_has('annotations')}]//div[{_has('f-note')} or {_has('c-note')} or {_has('e-note')}]"):
        sign = "".join(n.xpath("string(./p[1])").split())
        out.append((sign, _said(n).removeprefix(sign).strip(), n))
    return out


def _above(node: Any) -> list[tuple[str, str, Any]]:
    """The notes on its part and chapter, without those on their headings only."""
    return [n for part in node.iterancestors("section") for n in _notes(part)]


def _titles(root: Any) -> dict[str, str]:
    """{"3/2026": "Residential Tenancies (Miscellaneous Provisions) Act 2026"}, from the notes."""
    out: dict[str, str] = {}
    for n in root.xpath(f"//div[{_has('f-note')} or {_has('c-note')} or {_has('e-note')}]//i"):
        if (number := re.match(r"\W*\((\d+)[/.](\d{4})\)", n.tail or "")) and re.search(r"\bAct\b", title := _said(n).strip(" ,")):
            out.setdefault(f"{number[1]}/{number[2]}", title)
    return out


def _change(sign: str, words: str, titles: dict[str, str]) -> Change:
    days = [f"{y}{int(m):02d}{int(d):02d}" for d, m, y in _DAY.findall(words)]
    by = words.partition(" by ")[2] or words
    name, year = _name(by, titles)
    return Change(name, year or _law._today8(), max(days, default=""))


def _lines(node: Any, pending: set[str]) -> tuple[list[str], bool]:
    """(the words line by line, whether words stand among them that are not in force)."""
    out: list[str] = []
    mixed = False
    for block in node:
        kind = (block.get("class") or "").split() if isinstance(block.tag, str) else ["note"]
        if {"note", "annotations", "title", "number"} & set(kind) or block.tag == "section":
            continue
        # A cell that stands alone in its row can hold a whole list: then each of its paragraphs is a line.
        for part in block.xpath(".//tr[not(.//tr)][count(./td[normalize-space()]) > 1 or not(.//p)] | .//p[not(ancestor::tr[count(./td[normalize-space()]) > 1])]") if block.tag in ("table", "div") else [block]:
            if part.xpath(".//img"):
                out.append("[IMAGE: see the page]")
            signs = {"".join(s.text_content().split()) for s in part.xpath(f".//span[{_has('commentary-reference')}]")}
            words = _words(part)
            if signs & pending:
                if _DOTS.fullmatch(re.sub(r"^(?:\d+[A-Z]*\.)?[\s—]*(?:\(\w+\)\s*)*", "", words)):
                    continue  # the text shows only dots in the place of words that have not started
                mixed = True
            if words and not re.fullmatch(r"[\s…]*", words):
                out.append(words)
    return out, mixed


def _words(part: Any) -> str:
    """The words without the signs and brackets of the editors. "…" stands where words were taken out."""
    if part.tag == "tr":
        return " | ".join(filter(None, (_words(c) for c in part.xpath("./td|./th"))))
    return _flat("".join(part.xpath(f".//text()[not(ancestor::span[{_has('commentary-reference')} or {_has('markup')}])]")))


def _provision(node: Any, table: Table, titles: dict[str, str]) -> Provision:
    schedule = "schedule" in (node.get("class") or "").split()
    number = re.sub(r"^SEC|\s|\.$", "", node.get("data-number") or "") or re.sub(r"^.*(?:SEC|SCHED)", "", node.get("id") or "")
    pid = f"{'sch' if schedule else 's'}{number}"
    own, above = _notes(node), _above(node)
    pending = pending_of([(sign, words) for sign, words, _ in own + above])
    heads = node.xpath(f"./div[{_has('title')}]")
    title = " ".join(_words(h) for h in heads)
    # A schedule can hold parts, which are sections of the page.
    blocks = [node, *(node.xpath(f".//section[{_has('part')} or {_has('chapter')}]") if schedule else [])]
    lines, mixed = [], False
    for b in blocks:
        if b is not node:
            lines += [w for h in b.xpath(f"./div[{_has('title')}]") if (w := _words(h))]
            own = own + _notes(b)
        held, unsure = _lines(b, pending)
        lines, mixed = lines + held, mixed or unsure
    label = f"{'Sch.' if schedule else 's.'} {number}".strip()
    return judged(pid, label, title, lines, mixed, [(sign, words) for sign, words, _ in own], [(sign, words) for sign, words, _ in above], table, titles)


def pending_of(notes: list[tuple[str, str]]) -> set[str]:
    return {sign for sign, words in notes if sign.startswith("F") and _PENDING.search(words)}


def judged(pid: str, label: str, title: str, lines: list[str], mixed: bool, own: list[tuple[str, str]], above: list[tuple[str, str]], table: Table, titles: dict[str, str]) -> Provision:
    """A provision with what its notes and the table say of its changes. mixed: words that are not in force stand among its lines."""
    pending = pending_of(own + above)
    changes: dict[tuple[str, str], Change] = {}
    for sign, words in own + above:
        if sign.startswith("F") and sign not in pending:
            c = _change(sign, words, titles)
            changes[c.name, c.starts] = c
    coming: dict[tuple[str, str], Change] = {}
    unclear = []
    mine = [e for e in table.effects if covers(e.how, pid) or covers(e.how, pid) is None and _TEXTUAL.search(e.how)]
    for e in mine:
        name, year = _name(e.by, titles)
        change = Change(name, year or e.starts or _law._today8(), e.starts, BOOK if not e.applied else "")
        if not _TEXTUAL.search(e.how):
            if not e.applied:
                unclear.append(f"{e.how} by {e.by}")
        elif e.applied and not e.waits and e.starts <= table.current:
            changes[name, e.starts] = change
        else:
            coming[name, e.starts] = change
    # The tables of older acts have no days. The notes give them, and then the row says nothing more.
    dated = {name for name, day in changes if day}
    changes = {key: c for key, c in changes.items() if c.starts or c.name not in dated}
    if pending and title and not any(re.search(r"\w", re.sub(rf"^{_SIGN}\W*", "", w)) for w in lines) and not [c for c in changes.values() if c.starts]:
        never = "the source says that this provision was added and has not been commenced"
    else:
        never = ""
    begins, starter, doubt = _begins(pid, mine, table)
    if pending and not never and not any(re.search(r"\w", re.sub(rf"^{_SIGN}\W*", "", w)) for w in lines):
        doubt = "its note says that it has not been commenced, and the table of the Irish Statute Book gives a day on which a change of it started"
    if doubt == _WAITS:
        never, doubt = never or doubt, ""
    parts = [] if starter == "the provision" else _parts(pid, table)
    foot = [f"{sign} {words}" for sign, words in own + above]
    gone = not never and not any(re.search(r"\w", re.sub(rf"^{_SIGN}\W*", "", w)) for w in lines) and any(_GONE.search(w) for s, w in own + above if s.startswith("F") and s not in pending)
    told = []
    if effects := [sign for sign, words in own + above if sign.startswith("C")]:
        told.append(f"other acts limit or change how this provision applies without changing its words. Read the notes {', '.join(effects[:12])} under it and see whether one is about your case")
    if unclear:
        told.append(f"the tables of the Irish Statute Book name effects that the notes under the text do not have yet: {'; '.join(unclear[:4])}")
    return Provision(
        pid, label, title, () if gone or never else tuple(lines), tuple(foot), tuple(sorted([*changes.values(), *parts], key=lambda c: c.earliest)), tuple(coming.values()), begins,
        never=never, gone=gone, open=tuple(told), starter=starter, doubt="words that have not been commenced stand among those in force, and they cannot be told apart here. Read the page" if mixed else doubt,
    )


def _begins(pid: str, mine: list[Effect], table: Table) -> tuple[str, str, str]:
    """(its first day, what started then, why it is not known whether it has started)."""
    form = r"Sch(?:edule|s)?\.?" if pid.startswith("sch") else r"Ss?\.?"
    added = [e for e in mine if re.fullmatch(rf"{form} ?[\dA-Z, –-]+ inserted\b.*", e.how)]
    if added:  # a number can be used again after a repeal: then the first day is not the first of this number
        first = min((e.starts for e in added if e.starts), default="")
        alone = len(added) == 1 and all(e.starts >= first for e in mine if _TEXTUAL.search(e.how) and e.starts)
        return (first if alone else ""), "the provision", ""
    days = sorted({day for which, day in table.starts if re.match(r"whole act\b", which, re.I) or covers(which, pid)})
    if days == [""]:
        return "", "", _WAITS
    if "" in days:
        return "", "", "the table of the Irish Statute Book says that a part of it has not been commenced, and the text does not show which words these are"
    if not days or "?" in days:
        return "", "", "the table of the Irish Statute Book gives no day on which it started. It can be a provision that was never commenced"
    # Parts that started on different days: the first is the start, and the last a change that nobody can place.
    return days[0], "the act" if len(days) == 1 else "the first part of the provision", ""


def _parts(pid: str, table: Table) -> list[Change]:
    days = sorted({day for which, day in table.starts if day.isdigit() and covers(which, pid)})
    return [Change("the start of another part of the provision", days[-1], days[-1], firm=True)] if len(days) > 1 else []


def _asked(article: str) -> str:
    said = " ".join(article.split())
    if found := re.fullmatch(r"(?:sch(?:edule)?s?\.? ?)(\d+[A-Za-z]?)?(?:\W.*)?", said, re.I):
        return f"sch{(found[1] or '').upper()}"
    if found := re.fullmatch(r"(?:ss?\.? ?|sect?(?:ion)?\.? ?|§ ?)?(\d+[A-Za-z]{0,4})(?: ?\(.*)?", said, re.I):
        return f"s{found[1].upper()}"
    die(f"{article!r} is not a provision: write 34, 35A or \"Sch. 1\"", EXIT_USAGE, tool=TOOL)


def read(asked: str, article: str | None) -> Law:
    found = recognise(asked)
    if not found or found.source != "ie":
        die(f"{asked!r} is not an Irish act: write ie/2004/act/27 for No. 27 of 2004, or its address on irishstatutebook.ie. Find it with `fazan search --in ie WORDS`", EXIT_USAGE, tool=TOOL)
    _, year, _, number = found.id.split("/")
    article = article or found.provision.strip("/").replace("/", " ")
    link = f"{REVISED}eli/{year}/act/{number}/revised/en/html"
    status, root, body, url, when = _page(link, 2.0)
    head = _flat(" ".join(root.itertext()))
    title = _flat(root.xpath("string(//title)").partition("|")[0])
    kept = re.search(rf"\bNumber {number} of {year}\b.*?\bUpdated to (\d{{1,2}} \w+ \d{{4}})", head)
    nodes = root.xpath(f"//section[{_has('sect')} or {_has('schedule')}]")
    if status == 404 or status == 200 and not nodes and "Law Reform" in head:
        die(f"the Law Reform Commission has no revised text of {found.id}, so its later changes are not worked in anywhere that is read here. The act as it was passed: {BOOK}eli/{year}/act/{number}/enacted/en/html", EXIT_NOT_FOUND, tool=TOOL)
    if status != 200 or not kept or not nodes:
        die(f"the Law Reform Commission gave no act that can be read for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    table = _table(year, number)
    titles = _titles(root)
    pid = _asked(article) if article else ""
    provisions = _numbered([_provision(n, table, titles) for n in nodes])
    chosen = [p for p in provisions if not pid or p.pid.partition("--")[0] == pid or pid == "sch" and p.pid.startswith("sch")]
    if pid and not chosen:
        absent(found.id, article, link)
    if pid == "sch" and len(chosen) > 1:
        die(f"{found.id} has {len(chosen)} schedules: ask with {', '.join(p.label for p in chosen)}", EXIT_USAGE, tool=TOOL)
    if pid.startswith("s") and not pid.startswith("sch"):
        link = f"{REVISED}eli/{year}/act/{number}/section/{pid[1:]}/revised/en/html"
    own = tuple(
        (found.id, heading(f"{p.pid} — {p.label}: {p.title}", []), p.lines) for p in provisions if pid and p not in chosen and p.lines and p.pid.startswith("s") and _OWN_RULES.search(p.title) and not p.doubt
    )[:MAX_OWN]
    shown = max(_law.dates_in(kept[1]))
    node = next((n for n, p in zip(nodes, provisions) if p in chosen), None)
    more = (lambda since: _rules(node, titles, since)) if pid and node is not None else None
    law = Law(found.id, title, link, url, when, body, shown, max(table.current, shown), tuple(chosen), one=bool(pid), limits=(*LIMITS, *_whole(root)), rules=own, more=more, late=LATE)
    from fazan.ie_revisions import Past
    return replace(law, older=Past(law, table, titles, tuple(provisions)).wording)


def _whole(root: Any) -> list[str]:
    """What the notes in front of the act tell of other acts that limit or change it as a whole."""
    told = [f"{sign} {words[:110].rsplit(' ', 1)[0]} ..." for part in root.xpath(f"//div[{_has('frontmatter')}]") for sign, words, _ in _notes(part) if sign.startswith("C")]
    return [f"other acts limit or change how the whole act applies. Read these notes at the front of the act and see whether one is about your case: {'; '.join(told)}"] if told else []


def _numbered(provisions: list[Provision]) -> list[Provision]:
    """Each with a name of its own: an act can hold two texts with one number."""
    seen: dict[str, int] = {}
    out = []
    for p in provisions:
        seen[p.pid] = seen.get(p.pid, 0) + 1
        out.append(replace(p, pid=f"{p.pid}--{seen[p.pid]}") if seen[p.pid] > 1 else p)
    return out


# ---------------- the rules of the changing acts ----------------


def _rules(node: Any, titles: dict[str, str], since: str) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    """The transitional subsections that the notes name, from the changing acts as they were passed. What is not found stays an open point of the comparison."""
    wanted: dict[tuple[str, str, str], set[str]] = {}
    days: dict[str, str] = {}
    keys: dict[str, str] = {}
    for sign, words, _ in _notes(node):
        told = re.search(r"subject to (?:a )?transitional provisions?\b(.*)", words)
        c = _change(sign, words, titles)
        act = re.search(r"\((\d+)[/.](\d{4})\), ss?\. ?(\d+[A-Z]*)", words)
        if not (sign.startswith("F") and told and act and c.starts > since):
            continue
        section = found[1] if (found := re.search(r"\bs\. ?(\d+[A-Z]*)\(", told[1])) else act[3]
        wanted.setdefault((act[2], act[1], section), set()).update(_subsections(told[1]))
        name = f"{act[1]}/{act[2]}"
        days[name] = max(days.get(name, ""), c.starts)
        keys[name] = c.key
    out = []
    newest = sorted(days, key=lambda n: days[n], reverse=True)[:MAX_ACTS]
    for (year, number, section), subs in sorted(wanted.items(), key=lambda w: days[f"{w[0][1]}/{w[0][0]}"], reverse=True):
        if f"{number}/{year}" not in newest or not subs:
            continue
        status, root, *_ = _page(f"{BOOK}eli/{year}/act/{number}/section/{section}/enacted/en/html", 5.0)
        held = _subsection_lines(root, subs) if status == 200 else {}
        if set(held) == subs:
            for sub, lines in held.items():
                out.append((keys[f"{number}/{year}"], heading(f"act-{number}-{year}-s{section}-{sub} — s. {section}({sub}) of {titles.get(f'{number}/{year}', f'act {number}/{year}')}, as it was passed", []), tuple(lines)))
    return tuple(out)


def _subsections(told: str) -> set[str]:
    out: set[str] = set()
    for a, b in re.findall(r"\(?(\d+[A-Z]?)\)(?:\s*[-–]\s*\((\d+[A-Z]?)\))?", re.sub(r"\bs\. ?\d+[A-Z]*(?=\()", "", told)):
        out |= {str(n) for n in range(int(a), int(b) + 1)} if b and a.isdigit() and b.isdigit() else {a, *([b] if b else [])}
    return out


def _subsection_lines(root: Any, wanted: set[str]) -> dict[str, list[str]]:
    """{"2": its lines}. New words that the act puts into another one stand in quotation marks and are left out."""
    out: dict[str, list[str]] = {}
    now, quoted = "", False
    for p in root.xpath("//div[@id='act']//p"):
        words = _said(p)
        words = re.sub(r"^\d+[A-Z]*\. ?(?:—|-)? ?(?=\()", "", words)
        if not quoted and (sub := re.match(r"\((\d+[A-Z]?)\)", words)):
            now = sub[1]
        if now in wanted and words:
            out.setdefault(now, []).append(words)
        opened, closed = words.rfind("“"), words.rfind("”")
        quoted = opened > closed or quoted and closed < 0
    return out


# ---------------- search ----------------


def find_acts(query: str) -> list[dict[str, str]]:
    status, root, _, url, _ = _page(f"{REVISED}revacts/alpha", 2.0)
    rows = {}
    for row in root.xpath("//tr[@data-eli]"):
        named = re.fullmatch(r"(\d{4})/act/(\d+)/(?:en|ga)", row.get("data-eli"))
        title = [_said(a) for a in row.xpath(".//td/a[contains(@href, '/front/')]")]
        if named and title:
            act = f"{named[1]}/act/{named[2]}"
            rows.setdefault(act, {"id": f"ie/{act}", "title": title[0], "citation_url": f"{REVISED}eli/{act}/revised/en/html"})
    if status != 200 or not rows:
        die(f"the Law Reform Commission gave no list of acts for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    if not (found := ranked(list(rows.values()), query)):
        die(f"none of the {len(rows)} Irish acts with a revised text has {query!r} in its title. Other acts are not read here: look on {BOOK}", EXIT_NOT_FOUND, tool=TOOL)
    return found


def add_parser(top: argparse._SubParsersAction) -> None:
    from fazan import ie_revisions
    about = "Irish acts with a revised text of the Law Reform Commission: today's words with the days on which they changed, and earlier revisions"
    ie_revisions.add_parser(add_commands(top, "ie", about, read, find_acts, older="Older words come from the earlier revisions"))
