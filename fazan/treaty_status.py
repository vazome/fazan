"""Which state is bound by a treaty, since when and with which reservations, as the depositary's own list says today:
`fazan law treaty hague 28 Morocco --with Spain` (HCCH) and `fazan law treaty un V-2 Spain` (UN Treaty Collection).

Both lists show only today. An accession to some Hague conventions counts only between the state and those that accepted it: the date in the main
table then says nothing about two given states, so the list of acceptances is read too. A state that is not found under the name asked for is never
called "not a party": the lists write names in their own way.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import html
import re
from typing import Any
import unicodedata

from lxml import etree

from fazan import _law, passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info, safe_filename, write_artifact
from fazan.const_courts import lines_of
from fazan.stored import local_day

TOOL = "law"
HCCH = "https://www.hcch.net"
STATUS = f"{HCCH}/en/instruments/conventions/status-table/"
UN = "https://treaties.un.org"
NOTE = passages.note("Fazan")
# Number of the convention: (number in the addresses of the HCCH, words for it). The heading of each page has to show the number.
HAGUE = {
    2: (33, "civil procedure 1954"), 11: (40, "form of wills 1961"), 12: (41, "apostille 1961"), 14: (17, "service abroad 1965"), 18: (80, "recognition of divorces 1970"), 19: (81, "traffic accidents 1971"),
    20: (82, "taking of evidence abroad 1970"), 23: (85, "recognition of maintenance decisions 1973"), 28: (24, "child abduction 1980"), 29: (91, "access to justice 1980"), 33: (69, "adoption 1993"), 34: (70, "protection of children 1996"),
    35: (71, "protection of adults 2000"), 37: (98, "choice of court 2005"), 38: (131, "child support 2007"), 39: (133, "maintenance protocol 2007"), 41: (137, "judgments 2019"),
}
_HEADS = ("Contracting Party", "S", "R/A/S", "Type", "EIF", "EXT", "Auth", "Res/D/N/DC")
_ROMAN = {r: n for n, r in enumerate("I II III IV V VI VII VIII IX X XI XII".split(), 1)}
_TYPES = {
    "R": "ratification", "A": "accession", "A*": "accession that counts only between this state and those that accepted it", "A**": "accession to which a state objected", "A EU": "accession by the European Union",
    "A EU*": "bound because the European Union acceded", "C": "continuation", "Su": "succession", "Den": "denunciation",
}
_MONTHS = {m: n for n, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def _flat(text: str) -> str:
    return " ".join(text.split())


def _plain(name: str) -> str:
    """A name without accents, signs and what stands in brackets."""
    name = "".join(c for c in unicodedata.normalize("NFKD", re.sub(r"\([^)]*\)", " ", name)) if not unicodedata.combining(c))
    return _flat(re.sub(r"[^\w]+", " ", name)).casefold().removeprefix("the ")


def _which(asked: str, names: list[str], where: str) -> str:
    """The name of the list that the user means. Never a guess: "Congo" can be two states."""
    exact = [n for n in names if _flat(n).casefold() == _flat(asked).casefold()] or [n for n in names if _plain(n) == _plain(asked)]
    if len(set(exact)) == 1:
        return exact[0]
    near = sorted({n for n in names if _plain(asked) and (_plain(asked) in _plain(n) or _plain(n) in _plain(asked))})
    hint = f"Names there that look like it: {', '.join(near[:8])}" if near else "Look for the name that the list uses, such as \"Türkiye\" or \"United States of America\""
    die(f"{asked!r} is not a name in {where}, which names {len(names)}. That does not show that the state is no party. {hint}", EXIT_NOT_FOUND, tool=TOOL)
    raise AssertionError("unreachable")


# ---------------- the Hague conventions ----------------


def _hague_day(text: str) -> str:
    """'1-XII-1983' as 1983-12-01, "" for an empty place. Another form ends the run."""
    text = _flat(text)
    if not text:
        return ""
    m = re.fullmatch(r"(\d{1,2})-([IVX]+)-(\d{4})", text)
    if not m or m[2] not in _ROMAN or not 1 <= int(m[1]) <= 31:
        die(f"the HCCH writes a day in a form this command does not know: {text[:60]!r}. Nothing was saved", EXIT_UPSTREAM, tool=TOOL)
    return f"{m[3]}-{_ROMAN[m[2]]:02d}-{int(m[1]):02d}"  # type: ignore[index]


@dataclass
class Page:
    doc: Any
    body: bytes
    url: str
    retrieved_at: str


def _hcch(path: str) -> Page:
    url = path if path.startswith("https://") else HCCH + path
    # robots.txt asks for ten seconds between two requests
    status, body, headers, final = cached_get(url, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=10.0, tool=TOOL)
    doc = _law._html_doc(body, headers) if status == 200 and body.strip() else None
    content = doc.xpath('//div[@class="page-content"]') if doc is not None else []
    if len(content) != 1 or not final.startswith(HCCH + "/"):
        die(f"the site of the HCCH answered HTTP {status} without the page expected, which says nothing about the convention: {url}", EXIT_UPSTREAM, tool=TOOL)
    return Page(content[0], body, final, headers[RETRIEVED_AT])


def _table(page: Page, heads: int) -> list[list[Any]]:
    tables = page.doc.xpath('.//table[.//tbody]')
    rows = [r.xpath("./td") for r in tables[0].xpath(".//tbody/tr")] if len(tables) == 1 else []
    if not rows or any(len(r) != heads for r in rows):
        die(f"the site of the HCCH answered in a form this command does not know, which says nothing about the convention: {page.url}", EXIT_UPSTREAM, tool=TOOL)
    return rows


@dataclass
class Party:
    name: str
    signed: str
    joined: str
    how: str
    since: str
    territories: bool
    articles: str
    links: dict[str, str]


def _party(cells: list[Any]) -> Party:
    said = [_flat(c.text_content()) for c in cells]
    how = re.sub(r"\s*\*", "*", said[3])
    if how and how not in _TYPES:
        die(f"the HCCH gives {said[0]} a sign that this command does not know: {how!r}. Nothing was saved", EXIT_UPSTREAM, tool=TOOL)
    links = {name: next(iter(cells[n].xpath(".//a/@href")), "") for name, n in (("type", 3), ("territories", 5), ("notes", 7))}
    links = {k: v for k, v in links.items() if v}
    if any(not v.startswith("/en/instruments/conventions/status-table/") for v in links.values()):
        die(f"the table of the HCCH links to another place than expected for {said[0]}. Nothing was saved", EXIT_UPSTREAM, tool=TOOL)
    return Party(said[0], _hague_day(said[1]), _hague_day(said[2]), how, _hague_day(said[4]), bool(said[5]), "".join(cells[7].xpath('.//span[@class="alleenprinten"]//text()')).strip(), links)


def _convention(asked: str) -> int:
    text = _plain(asked)
    if re.fullmatch(r"\d{1,2}", text) and int(text) in HAGUE:
        return int(text)
    words = set(text.split())
    found = [n for n, (_, name) in HAGUE.items() if not text.isdecimal() and words <= set(name.split())]
    if len(found) != 1:
        known = "; ".join(f"{n} {name}" for n, (_, name) in HAGUE.items())
        die(f"{asked!r} {'fits several conventions' if found else 'is no convention that this command knows'}. Give the number the HCCH uses: {known}. For the others: {HCCH}/en/instruments/conventions", EXIT_USAGE, tool=TOOL)
    return found[0]


def _accepted(page: Page, party: Party) -> dict[str, tuple[str, str]]:
    """{state: (accepted on, in force between the two since)} for an accession that others have to accept."""
    title = [_flat(h.text_content()) for h in page.doc.xpath(".//h2")]
    head = _flat("".join(page.doc.xpath(".//thead//th[1]//text()")))
    if title[:1] != [party.name] or "Accession accepted by" not in head:
        die(f"the page of acceptances is not that of {party.name}: {page.url}. Nothing was saved", EXIT_UPSTREAM, tool=TOOL)
    rows = [[_flat(c.text_content()) for c in r] for r in _table(page, 3)]
    out: dict[str, tuple[str, str]] = {}
    for name, day, since in rows:
        if name in out:
            die(f"the HCCH names {name} twice among the acceptances of {party.name}: read {page.url}", EXIT_UPSTREAM, tool=TOOL)
        out[name] = (_hague_day(day), _hague_day(since))
    return out


def _facts(p: Party) -> list[str]:
    gone = p.how == "Den"
    lines = [
        f"Signature: {p.signed or 'none in the table'}", f"Ratification, accession or succession: {p.joined or 'none in the table'}", f"Type: {p.how or 'none in the table'}{f' ({_TYPES[p.how]})' if p.how else ''}",
        f"Entry into force for {p.name}: {p.since or 'none in the table'}",
    ]
    if p.articles:
        lines.append(f"Reservations, declarations or notifications on: {p.articles}")
    today = _law._today8()
    if not p.since:
        lines.append(f"{NOTE}The table gives no day of entry into force for {p.name}.")
    elif p.since.replace("-", "") > today:
        lines.append(f"{NOTE}That day has not come yet: the convention is NOT YET IN FORCE for {p.name}.")
    if gone:
        lines.append(f"{NOTE}{p.name} denounced the convention. Read when that took effect.")
    if p.how in ("A*", "A**"):
        lines.append(f"{NOTE}The day above does not show that the convention counts between {p.name} and another given state.")
    if p.territories:
        lines.append(f"{NOTE}The convention was extended to territories, which are not printed here: {HCCH}{p.links.get('territories', '')}")
    return lines


def _pair(one: Party, other: Party, lists: dict[str, dict[str, tuple[str, str]]]) -> list[str]:
    """What the HCCH says about two states. Only its own dates, and no conclusion where it gives none."""
    lines, told = [], False
    for a, b in ((one, other), (other, one)):
        if a.name in lists:
            day = lists[a.name].get(b.name)
            told = told or bool(day)
            lines.append(f"Accession of {a.name} accepted by {b.name}: {day[0] or 'no day given'}. In force between the two since: {day[1] or 'no day given'}." if day else f"{b.name} is not in the list of states that accepted the accession of {a.name}.")
    if lists:
        if not told:
            lines.append(f"{NOTE}By these lists the convention is not shown to be in force between {one.name} and {other.name}. A territory or the European Union can stand there under another name.")
    elif "A**" in (one.how, other.how):
        lines.append(f"{NOTE}A state objected to an accession. Read below which one, and whether it withdrew the objection: until then the convention does not count between the two.")
    elif one.since and other.since and "Den" not in (one.how, other.how):
        lines.append(f"{NOTE}In force for both states since {max(one.since, other.since)}: Fazan took the later of the two days below. The HCCH gives no day for the pair.")
    else:
        lines.append(f"{NOTE}The table does not show the convention in force for both states.")
    return lines


def cmd_hague(a: argparse.Namespace) -> None:
    number = _convention(a.convention)
    cid = HAGUE[number][0]
    page = _hcch(f"{STATUS}?cid={cid}")
    title = _flat(next((h.text_content() for h in page.doc.xpath(".//h2")), ""))
    if not (m := re.match(r"0*(\d+): (.+)", title)) or int(m[1]) != number:
        die(f"the page of the HCCH shows {title[:80]!r}, not the convention {number}: {page.url}. Nothing was saved", EXIT_UPSTREAM, tool=TOOL)
    heads = [re.sub(r"\d+$", "", _flat(th.text_content())).strip() for th in page.doc.xpath(".//table//thead//th")]
    if tuple(heads) != _HEADS:
        die(f"the table of the HCCH has other columns than expected ({', '.join(heads)[:200]}). Nothing was saved: {page.url}", EXIT_UPSTREAM, tool=TOOL)
    parties = [_party(r) for r in _table(page, len(_HEADS))]
    text = _flat(page.doc.text_content())
    said = re.search(r"Number of Contracting Parties to this Convention: (\d+)", text)
    if not said or len(parties) < int(said[1]):
        die(f"the table of the HCCH is not whole: {len(parties)} rows for {said[1] if said else 'an unknown number of'} parties. Nothing was saved: {page.url}", EXIT_UPSTREAM, tool=TOOL)
    listed = re.search(r"Last update: (\d{1,2}-[IVX]+-\d{4})", text)
    where = f"the HCCH's table for convention {number}"
    names = [p.name for p in parties]
    chosen = [next(p for p in parties if p.name == _which(s, names, where)) for s in dict.fromkeys([a.state, *([a.other] if a.other else [])])]
    if a.other and len({p.name for p in chosen}) < 2:
        die("--with needs another state", EXIT_USAGE, tool=TOOL)

    parts, lists = [], {}
    for p in chosen:
        block = [f"## {p.name}", *_facts(p)]
        if p.how == "A*":
            if "/acceptances/" not in p.links.get("type", ""):
                die(f"the HCCH gives no list of the states that accepted the accession of {p.name}. Nothing was saved: {page.url}", EXIT_UPSTREAM, tool=TOOL)
            lists[p.name] = accepted = _accepted(_hcch(p.links["type"]), p)
            block += [f"### States that accepted the accession of {p.name}", *(f"{name}: accepted {day or 'no day given'}, in force between the two since {since or 'no day given'}" for name, (day, since) in accepted.items())]
        elif link := p.links.get("type"):
            block += [f"### What the HCCH says of the {_TYPES.get(p.how, 'type')}", *lines_of(_hcch(link).doc)]
        if link := p.links.get("notes"):
            block += [f"### Reservations, declarations and notifications of {p.name}", *lines_of(_hcch(link).doc)]
        parts.append(block)
    if len(chosen) == 2:
        between = _pair(chosen[0], chosen[1], lists)
        parts.insert(0, [f"## Between {chosen[0].name} and {chosen[1].name}", *between])
        info(" ".join(x.removeprefix(NOTE) for x in between), tool=TOOL)
    elif chosen[0].how in ("A*", "A**"):
        info(f"WARNING: the accession of {chosen[0].name} does not count towards every state: ask again with --with and the other state", tool=TOOL)
    name = f"Hague convention {number}: {m[2]}"
    _save(
        a, f"HCCH_{number}_{'_'.join(p.name for p in chosen)}", f"Status of the {name}", parts, page.body, page.url, page.retrieved_at,
        {
            "id": f"HCCH {number}", "convention": m[2], "states": ", ".join(p.name for p in chosen), "in_force_since": ", ".join(f"{p.name} {p.since or 'no day'}" for p in chosen), "list_updated": _hague_day(listed[1]) if listed else None,
            "credit": "Hague Conference on Private International Law (https://www.hcch.net)", "terms": "Free to copy with the source named, not for commercial purposes",
        },
        f"{STATUS}?cid={cid}",
    )


def _save(a: argparse.Namespace, name: str, title: str, parts: list[list[str]], body: bytes, url: str, retrieved_at: str, fields: dict[str, Any], page: str) -> None:
    day = local_day(retrieved_at)
    head = {"Citation URL": page, "Read on": _law._iso_date(day), **{k: v for k, v in fields.items() if v}}
    text = "\n\n".join(line for block in parts for line in block)
    md = f"# {title}\n\n" + "".join(f"- **{k}:** {v}\n" for k, v in head.items()) + f"\n---\n\n{NOTE}This is the depositary's list as it stood on {_law._iso_date(day)}. It does not show earlier states of the list.\n\n{text}\n"
    write_artifact(
        a.out, safe_filename(name) + ".md", md, kind="document", source_url=url, retrieved_at=retrieved_at, source_bytes=body, citation_url=page, version_or_as_of=day,
        extra={**fields, "jurisdiction": "international", "official": True, "identity": "confirmed", "title": title, "format": "markdown_from_html" if "hcch" in page else "markdown_from_xml"},
    )
    info("this shows the list of today. For a day in the past, compare the dates in it, and read the notes for what was changed or withdrawn since", tool=TOOL)


# ---------------- treaties deposited with the UN ----------------


def _said(node: Any) -> str:
    """The text of a place in the UN's file, which holds HTML written as text. The mark of a note stays as "[note 7]"."""
    text = html.unescape("".join(node.itertext())) if node is not None else ""
    text = re.sub(r"<superscript>\s*([\d,\s]+?)\s*</superscript>", lambda m: "".join(f" [note {n}]" for n in re.findall(r"\d+", m[1])), text)
    return _flat(re.sub(r"</?[a-zA-Z][^<>]*>", " ", text))


def _nameless(text: str) -> str:
    return _flat(re.sub(r"\[note \d+\]", " ", text))


def _un_day(text: str) -> str:
    """'14 Aug 1978 a' as 1978-08-14."""
    m = re.match(r"(\d{1,2}) ([A-Z][a-z]{2}) (\d{4})(?!\d)", text)
    return f"{m[3]}-{_MONTHS[m[2]]:02d}-{int(m[1]):02d}" if m and m[2] in _MONTHS else ""


@dataclass
class Treaty:
    doc: Any
    body: bytes
    url: str
    retrieved_at: str
    rows: list[list[str]] = field(default_factory=list)


def _treaty(chapter: str, rest: str) -> Treaty:
    number = f"{chapter}-{rest}"
    early = chapter in ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI")
    for volume in ("I", "II") if early else ("II", "I"):
        url = f"{UN}/doc/Publication/MTDSG/Volume%20{volume}/Chapter%20{chapter}/{number}.en.xml"
        status, body, headers, final = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)  # the pace of its robots.txt
        if status == 200 and body.lstrip().startswith(b"<?xml"):
            break
        if status not in (200, 404) or status == 200 and "PageNotFound" not in final:
            die(f"the UN Treaty Collection answered HTTP {status} without its file, which says nothing about the treaty: {url}", EXIT_UPSTREAM, tool=TOOL)
    else:
        die(f"the UN Treaty Collection has no file for {number}. Look the number up at {UN}/Pages/ParticipationStatus.aspx: chapter, then number, such as V-2 or IV-9-b", EXIT_NOT_FOUND, tool=TOOL)
    try:
        doc = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False))
    except etree.XMLSyntaxError as exc:
        die(f"the file of the UN Treaty Collection for {number} cannot be read ({exc}). Nothing was saved: {final}", EXIT_UPSTREAM, tool=TOOL)
    t = Treaty(doc, body, final, headers[RETRIEVED_AT])
    own = [_said(doc.find(f".//ExternalData/{k}")) for k in ("Numsect", "Subnumsect")]
    if _said(doc.find(".//Chapter/Header")) != f"CHAPTER {chapter}" or [x.lower() for x in own if x] != rest.lower().split("-"):
        die(f"the file of the UN Treaty Collection is not that of {number}: {final}. Nothing was saved", EXIT_UPSTREAM, tool=TOOL)
    return t


def _by(doc: Any, path: str, name: str) -> list[Any]:
    return [n for n in doc.iterfind(path) if _nameless(_said(n.find("Participant"))) == name]


def cmd_un(a: argparse.Namespace) -> None:
    asked = re.sub(r"[.\s]+", "-", a.treaty.strip()).strip("-")
    m = re.fullmatch(r"([IVX]+)-(\d{1,3}(?:-[a-z](?:-\d{1,2})?)?)", asked, re.I)
    if not m:
        die(f"{a.treaty!r} is no number of the UN Treaty Collection: write the chapter and the number, such as V-2 (refugees) or IV-11 (rights of the child)", EXIT_USAGE, tool=TOOL)
    chapter, rest = m[1].upper(), m[2].lower()  # type: ignore[index]
    t = _treaty(chapter, rest)
    doc, number = t.doc, f"{chapter}-{rest}"
    title = _said(doc.find(".//ExternalData/Titlesect")) or _said(doc.find(".//ExternalData/Subtitlesect"))
    tables = doc.findall(".//Participants/Table")
    heads = [_said(e) for e in tables[0].iterfind(".//Thead/Row/Entry")] if len(tables) == 1 else []
    rows = [[_said(e) for e in r.iterfind("Entry")] for r in tables[0].iterfind(".//Tbody/Rows/Row")] if heads else []
    if not title or len(heads) < 2 or not _nameless(heads[0]).startswith("Participant") or not rows or any(len(r) != len(heads) for r in rows):
        die(f"the file of the UN Treaty Collection has a form that this command does not know: {t.url}. Nothing was saved", EXIT_UPSTREAM, tool=TOOL)
    said = _said(doc.find(".//Status/Parties"))
    if not said.isdecimal() or len(rows) < int(said):
        die(f"the list of the UN is not whole: {len(rows)} rows for {said or 'an unknown number of'} parties. Nothing was saved: {t.url}", EXIT_UPSTREAM, tool=TOOL)
    names = [_nameless(r[0]) for r in rows]
    name = _which(a.state, names, f"the UN's list for {number}")
    if names.count(name) != 1:
        die(f"the list of the UN names {name} {names.count(name)} times: read {t.url}", EXIT_UPSTREAM, tool=TOOL)
    row = rows[names.index(name)]
    force = _said(doc.find(".//ExternalData/EIF/Labeltext"))
    block = [f"## {name}", *(f"{_nameless(h)}: {v or 'none in the list'}" for h, v in zip(heads[1:], row[1:], strict=True))]
    joined = [_un_day(v) for h, v in zip(heads[1:], row[1:], strict=True) if not re.match(r"Signature\b", h)]
    if not any(joined):
        block.append(f"{NOTE}The list gives no day on which {name} joined. A signature alone does not bind.")
        info(f"WARNING: the list gives no day on which {name} joined the treaty. A signature alone does not bind", tool=TOOL)
    else:
        block.append(f"{NOTE}These are the days on which the papers were deposited. The list does not give the day the treaty began to bind {name}: count it with the final clauses of the treaty.")
        info(f"the list gives the day of the deposit, not the day the treaty began to bind {name}: count that with the final clauses of the treaty", tool=TOOL)
    if row[0] != name:
        block.append(f"See {', '.join(re.findall(r'note [0-9]+', row[0]))} below.")
    found = 0
    for path, label in (
        (".//Declarations/Declaration", "Declarations and reservations"), (".//DeclarationsUnderArticle/Declaration", "Declarations under an article"), (".//Objections/Objection", "Objections made to other states"), (".//Notifications/Notification", "Notifications"),
    ):
        for node in _by(doc, path, name):
            lines = [x for x in (_said(c) for c in node if c.tag != "Participant") if x]
            found += 1
            block += [f"### {label} of {name}", *(lines or ["Only a note, see below."])]
            if (own := _said(node.find("Participant"))) != name:
                block.append(f"See {', '.join(re.findall(r'note [0-9]+', own))} below.")
    for node in _by(doc, ".//TerritorialApplications/Application", name):
        block += [f"### Territories named by {name}", f"{_said(node.find('DateNotification'))}: {_said(node.find('Territories'))}"]
    for table in doc.iterfind(".//SpecialTables/Table"):
        for r in table.iterfind(".//Row"):
            cells = [_said(c) for c in r.iterfind("Column")]
            if cells and _nameless(cells[0]) == name:
                block += ["### " + _flat(" ".join(_said(x) for x in table.findall("Title"))), "; ".join(cells)]
    wanted = set(re.findall(r"\[note (\d+)\]", "\n".join(block))) | {n for x in block if x.startswith("See note") for n in re.findall(r"\d+", x)}
    notes = {_said(n.find("index")): _said(n.find("text")) for n in doc.iterfind(".//EndNotes/Note")}
    if missing := sorted(wanted - set(notes)):
        info(f"WARNING: the file does not hold note {', '.join(missing)}: read {t.url}", tool=TOOL)
    if wanted & set(notes):
        block += ["## Notes of the UN", *(f"Note {n}: {notes[n]}" for n in sorted(wanted & set(notes), key=int))]
    if others := [n for n in doc.iterfind(".//Objections/Objection") if re.search(rf"\b{re.escape(name)}\b", _said(n)) and _nameless(_said(n.find("Participant"))) != name]:
        by = ", ".join(dict.fromkeys(_nameless(_said(n.find("Participant"))) for n in others))
        block.insert(1, f"{NOTE}Objections of these states name {name} and are not printed here: {by}.")
    if not found:
        block.append(f"{NOTE}The file holds no declaration, reservation or objection under the name {name}.")
    page = f"{UN}/Pages/ViewDetails.aspx?src=TREATY&mtdsg_no={number}&chapter={_law_chapter(chapter)}&clang=_en"
    _save(
        a, f"UNTC_{number}_{name}", f"Status of {title}", [["## The treaty", title, _said(doc.find(".//ExternalData/Conclusion")), f"Entry into force of the treaty: {force or 'not stated'}", f"Parties: {said}"], block], t.body, t.url, t.retrieved_at,
        {
            "id": f"UNTC {number}", "convention": title, "states": name, "joined_on": ", ".join(d for d in joined if d) or None, "credit": "United Nations Treaty Collection (https://treaties.un.org)",
            "terms": "Personal, non-commercial use; no redistribution",
        },
        page,
    )


def _law_chapter(roman: str) -> int:
    values = [{"I": 1, "V": 5, "X": 10}[c] for c in roman]
    return sum(-v if v < max(values[i:], default=0) else v for i, v in enumerate(values))


def add_parser(top: Any) -> None:
    group = top.add_parser("treaty", help="Which state is bound by a Hague convention or a UN treaty, since when, with which reservations").add_subparsers(dest="cmd", required=True)
    p = group.add_parser(
        "hague", help="Status of a Hague convention for a state, or between two states (service abroad, child abduction, apostille)",
        description="Reads the status table of the HCCH. It waits ten seconds between two pages, as the site asks. Known conventions: " + "; ".join(f"{n} {name}" for n, (_, name) in HAGUE.items()),
    )
    p.add_argument("convention", help='number the HCCH uses, such as 28, or words such as "child abduction"')
    p.add_argument("state", help="name in English, as the HCCH writes it")
    p.add_argument("--with", dest="other", metavar="STATE", help="the other state of the case: some accessions count only between two given states")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_hague)
    p = group.add_parser("un", help="Status of a treaty deposited with the UN for a state", description="Reads the file that the UN Treaty Collection publishes for a treaty.")
    p.add_argument("treaty", help="chapter and number in the UN Treaty Collection: V-2 (refugees), IV-11 (rights of the child), XXII-1 (arbitral awards)")
    p.add_argument("state", help="name in English, as the UN writes it")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_un)
