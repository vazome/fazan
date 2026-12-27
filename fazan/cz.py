"""Czech law from the open data of e-Sbírka: `fazan law cz search|text|applicable`.

e-Sbírka dates the act as a whole: each version holds all its provisions, piece by piece, and a register tells which act changed
which piece. Three things it does not say plainly. The versions begin on the day of publication, not on the day the act starts:
that day stands in the file of acts. An act that started in parts tells so only in its own provision on the start (Účinnost).
And a new act is loaded up to 30 days after its publication: until then its changes are missing from the acts it changes.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import cached_property, lru_cache
import gzip
import json
import re
from typing import Any, Iterable
import unicodedata
import zlib

from lxml import html as lxml_html

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading

TOOL = "law"
DATA, WEB = "https://opendata.eselpoint.gov.cz/", "https://e-sbirka.gov.cz/"
ELI = DATA + "esel-esb/eli/cz/"
ACTS = DATA + "datove-sady-esbirka/006PravniAktMetadata.json.gz"  # 6 MB, made anew each night: fetched at most once a day
_PREFIX = "PREFIX p: <https://slovník.gov.cz/datový/sbírka/pojem/> "
MAX_RULES = 8  # changing acts read for the rules of one comparison
UNDATED = 5  # years for which a start "on the day of accession" or the like may still be ahead
IMAGE = "[IMAGE: see the official page]"
_COLLECTIONS = {"sb": "Sb.", "sm": "Sb. m. s.", "ul0": "Ú. l.", "ul1": "Ú. l. I"}
_RESTS = ("OZNREDAK", "SDELENI", "OZNAMENI", "NALEZ", "ZNENIUPL")  # kinds of notice: they come last in a search


# ---------------- what the site answers ----------------


def ask(query: str) -> tuple[list[dict[str, str]], str, bytes]:
    """(rows in no order, when they came, the answer). A failure, or an answer cut short, ends the run: it never means "nothing found".

    Never use ORDER BY: the server then puts wrong addresses beside the right words."""
    status, body, headers, _ = cached_get(
        DATA + "sparql", params={"query": _PREFIX + " ".join(query.split())}, headers={"Accept": "application/sparql-results+json"}, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL
    )
    try:
        rows = [{k: v["value"] for k, v in row.items()} for row in json.loads(body)["results"]["bindings"]] if status == 200 else None
    except (ValueError, KeyError, TypeError, AttributeError):
        rows = None
    if rows is None or any(k.lower() == "x-sql-state" for k in headers):
        die(f"e-Sbírka did not answer a question about its data (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return rows, headers[RETRIEVED_AT], body


def day8(value: str | None) -> str:
    return (value or "")[:10].replace("-", "")


def _date(day: str) -> date:
    return date.fromisoformat(_law._iso_date(day))


def _next(day: str) -> str:
    return (_date(day) + timedelta(days=1)).strftime("%Y%m%d") if day < "99991231" else day


@lru_cache(maxsize=1)
def _acts(body: bytes) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in json.loads(gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body)["položky"]:
        out.setdefault(r["akt-iri"].partition("eli/cz/")[2], []).append(r)
    if not out or "" in out:
        raise ValueError
    return out


def acts() -> dict[str, list[dict[str, Any]]]:
    """The file of all acts: titles, abbreviations, and from when to when each is in force. The query service has no titles."""
    status, body, _, _ = cached_get(ACTS, timeout=90.0, ttl_s=86400, min_interval_s=1.0, tool=TOOL)
    try:
        return _acts(body) if status == 200 else die(f"e-Sbírka did not give its list of acts (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    except (ValueError, KeyError, TypeError, OSError, EOFError, zlib.error):
        die("e-Sbírka gave a broken list of acts; try again later", EXIT_UPSTREAM, tool=TOOL)


# ---------------- an act ----------------


@dataclass(frozen=True)
class Period:
    starts: str  # "" when it depends on an event without a day
    ends: str  # the first day it is no longer in force


@dataclass(frozen=True)
class Act:
    path: str  # sb/2006/262
    citation: str  # 262/2006 Sb.
    title: str
    periods: tuple[Period, ...]  # the list of acts has some acts twice, and the two do not always agree
    kind: str
    law: bool  # a law or another act with rules, not a notice, a ruling or a treaty
    passed: str
    short: tuple[str, ...] = ()

    @property
    def id(self) -> str:
        return "cz/" + self.path.removeprefix("sb/")

    @property
    def starts(self) -> str:
        return min((p.starts for p in self.periods), default="")

    @property
    def ends(self) -> str:
        return max(p.ends for p in self.periods) if all(p.ends for p in self.periods) else ""

    def status(self, day: str) -> tuple[str, str]:
        """(state of the act on a day, what a heading has to say about it), before its own provision on the start is read."""
        def one(p: Period) -> tuple[str, str]:
            if p.ends and p.starts and p.ends <= p.starts:
                return "not_in_force", "NOT IN FORCE on this date: the act was repealed before it started"
            if p.ends and p.ends <= day:
                return "not_in_force", f"ACT NOT IN FORCE since {p.ends}"
            if not p.starts:
                return "unknown", "CHECK: the act starts on an event, and e-Sbírka does not give the day"
            return ("not_yet_in_force", f"NOT YET IN FORCE on this date: the act starts {p.starts}") if day < p.starts else ("in_force", "")

        told = {one(p) for p in self.periods}
        if len({state for state, _ in told}) > 1:
            return "unknown", "CHECK: e-Sbírka lists this act twice, with different days for its start or end"
        return min(told)

    @cached_property
    def changes(self) -> bool:
        """Whether its title says that it changes other acts."""
        return self.law and bool(re.search(r"\bmění\b|\bo změně\b|\bzměn[ayu]\b|\bo zrušení\b|\bzrušuj", self.title))

    @cached_property
    def names(self) -> set[str]:
        """The acts that its title says it changes. "se mění zákon č. 1/2000 Sb." names one; "zákona č. 2/1990 Sb." in such a title
        belongs to the name of another act, or made an earlier change. Only "o změně zákona č. ..." puts the changed act so."""
        if direct := re.search(r"\bse\s+(?:mění|doplňuj|zrušuj).*", self.title):
            found = _CHANGED.findall(direct[0])
        else:  # not "Vyhláška, kterou se provádí zákon č. 1/2000 Sb., o lodích a o změně zákona ...": there it is a name again
            later = None if re.search(r"\bse\s+(?:provád|stanov|vydáv|vyhlaš)", self.title) else re.search(r"\bo\s+(?:změn|doplněn|zrušen).*", self.title)
            found = _NUMBER.findall(re.sub(r"ve znění (?:zákona|vyhlášky|nařízení vlády) č\. .*?(?=,|$)", "", later[0])) if later else []
        return {f"{collection_of(c)}/{y}/{n}" for n, y, c in found}


_NUMBER = re.compile(r"(\d+)/(\d{4}) (Sb\. ?m\. ?s\.|Sb\.)")
_CHANGED = re.compile(rf"(?<!provádí )(?<!provádějí )(?<!provádějících )\b(?:zákon|zákony|zákoník|řád|vyhlášk[auy]|nařízení|opatření|dekret)\b(?:(?!\b(?:zákona|zákonů|č|prov[áe]d\w*)\b).){{0,200}}? č\. ?{_NUMBER.pattern}", re.I)


def collection_of(name: str) -> str:
    return "sm" if "m" in name else "sb"


def _act(row: dict[str, Any], *more: dict[str, Any]) -> Act:
    def period(r: dict[str, Any]) -> Period:
        starts, last, repealed = (day8(r.get(f"metadata-datum-{k}")) for k in ("účinnosti-od", "účinnosti-do", "zrušení"))
        if starts >= "3000":  # a stand-in for "on the day the treaty starts"
            starts = day8((r.get("metadata-účinnost-textem") or {}).get("účinnost-textem-skutečné-datum"))
        return Period(starts, min(filter(None, (_next(last) if last else "", repealed)), default=""))

    names = [x.get("další-název") or "" for x in row.get("metadata-další-název") or []] + [row.get("metadata-název-zkrácený") or "", row.get("metadata-název-citace") or ""]
    return Act(
        row["akt-iri"].partition("eli/cz/")[2], row["akt-citace"], " ".join(row["metadata-název"].split()), tuple(dict.fromkeys(period(r) for r in (row, *more))),
        row.get("cis-esb-podtyp-právní-akt-položka") or "", row.get("cis-esb-typ-právní-akt-položka") == "PRAVPRED", day8(row.get("metadata-datum-schválení")), tuple(n.strip() for n in names if n.strip()),
    )


def act_of(path: str) -> Act:
    rows = acts().get(path)
    if not rows:
        die(f"e-Sbírka has no act cz/{path.removeprefix('sb/')}. Find it with `fazan search --in cz WORDS`", EXIT_NOT_FOUND, tool=TOOL)
    return _act(*rows)


@dataclass(frozen=True)
class Version:
    path: str  # sb/2006/262/2024-01-01
    begins: str
    ends: str  # the last day; "" when none is given
    first_print: bool  # the act as it was published, without later changes

    @property
    def data(self) -> str:
        return ELI + self.path

    @property
    def page(self) -> str:
        return WEB + self.path


def versions_of(act: Act) -> list[Version]:
    """Oldest first, those of the future too. The text as published counts only where there is no other."""
    rows, _, _ = ask(f"""SELECT ?v ?from ?to ?kind ?last WHERE {{ <{ELI}{act.path}> p:má-znění ?v ; p:má-poslední-znění ?last . ?v p:má-typ-znění-právního-aktu ?kind .
        OPTIONAL {{ ?v p:účinnost-znění-od ?from }} OPTIONAL {{ ?v p:účinnost-znění-do ?to }} }}""")
    out = {}
    for r in rows:
        if not r["v"].startswith(f"{ELI}{act.path}/") or not r.get("from"):
            die(f"e-Sbírka sent a version that is not one of {act.id}, or has no day; try again later", EXIT_UPSTREAM, tool=TOOL)
        out[r["v"]] = Version(r["v"].removeprefix(ELI), day8(r["from"]), day8(r.get("to")), r["kind"].endswith("VYHLZNE"))
    if not rows or not {r["last"] for r in rows} <= set(out):
        die(f"e-Sbírka sent only a part of the versions of {act.id}; try again later", EXIT_UPSTREAM, tool=TOOL)
    return sorted([v for v in out.values() if not v.first_print] or out.values(), key=lambda v: (v.begins, v.path))


def version_of(act: Act, versions: list[Version], day: str) -> tuple[Version | None, str]:
    """(the version of a day, why there is none that can be read). Of an act that is over, its last one."""
    if act.ends and act.ends <= day:
        day = max((v.begins for v in versions if v.begins < act.ends), default=day)
    begun = [v for v in versions if v.begins <= day]
    if not begun:
        return None, f"e-Sbírka has no version of the act for {_law._iso_date(day)}; its first one is of {_law._iso_date(versions[0].begins)}"
    last = begun[-1]
    if last.ends and last.ends < day:
        return None, f"the last version of the act before {_law._iso_date(day)} ends on {_law._iso_date(last.ends)}, and none follows it"
    if len(begun) > 1 and (begun[-2].begins == last.begins or begun[-2].ends >= last.begins):
        return None, f"e-Sbírka has two versions of the act for {_law._iso_date(day)}: {begun[-2].page} and {last.page}"
    return last, ""


# ---------------- the text of a version ----------------


@dataclass(frozen=True)
class Piece:
    """A line or a heading of an act, and its place in the tree: (2, 13, 10, 2, 1)."""

    at: str  # /norma/cast_13/hlava_9/par_317/odst_1
    order: tuple[int, ...]
    kind: str
    text: str
    image: bool = False

    @property
    def lines(self) -> list[str]:
        return [*lines_of(self.text)] + ([IMAGE] if self.image and IMAGE not in lines_of(self.text) else [])


_FOOTNOTE = re.compile(r"\s*(?:<a\b[^>]*>\s*)?<sup>\s*\d+[a-z]*\s*</sup>\s*\)(?:\s*</a>)?")  # "předpisu⁶)": the notes explain and are not the law


@lru_cache(maxsize=20000)
def lines_of(source: str) -> tuple[str, ...]:
    """The words of a piece, without the marks of footnotes. A table gives a line for each row, its cells parted by " | "."""
    if "<" not in source and "&" not in source:
        return tuple(line for part in source.split("\n") if (line := " ".join(part.split())))
    root = lxml_html.fragment_fromstring(_FOOTNOTE.sub("", source), create_parent="div")
    out = [""]

    def walk(node: Any) -> None:
        for e in node:
            name = e.tag if isinstance(e.tag, str) else ""
            if name in ("img", "math", "svg", "object"):
                out[-1] += f" {IMAGE} "
            elif name == "tr":
                cells = [" ".join(" ".join(inner(c)).split()) for c in e if c.tag in ("td", "th")]
                out.extend([" | ".join(cells) if any(cells) else "", ""])
            elif name:
                if name in ("br", "p", "div", "li", "table"):
                    out.append("")
                out[-1] += e.text or ""
                walk(e)
                if name in ("p", "div", "li", "table"):
                    out.append("")
            out[-1] += e.tail or ""

    def inner(cell: Any) -> list[str]:
        nonlocal out
        held, out = out, [cell.text or ""]
        walk(cell)
        said, out = out, held
        return said

    out[-1] += root.text or ""
    walk(root)
    return tuple(line for part in out if (line := " ".join(re.sub("[\u00ad\u200b\ufeff]", "", part).split())))


@dataclass(frozen=True)
class Unit:
    """A section (§), an article (Čl.), an annex, or a passage without a number."""

    id: str
    key: str  # the same in every version: par_317
    label: str
    title: str
    lines: tuple[str, ...]
    at: str
    above: tuple[str, ...]  # the headings it stands under
    blocks: tuple[str, ...]  # what e-Sbírka calls the group it stands in or holds: transitional provisions, provisions on the start


_STARTS = re.compile(r"\bT(?:ento|ato|oto)\s+(?:ústavní\s+|zákonné\s+)?(?:zákon|vyhláška|nařízení|opatření|dekret|usnesení|úprava)\b[^.]{0,40}\b(?:nabýv|nabude|vstupuje)\w*\s+(?:v\s+)?(?:účinnosti|platnosti|platnost)", re.I)
_NUMBERED = ("Paragraf", "Clanek", "Hlavicka_priloha")
_PARTS = ("Cast", "Hlava", "Dil", "Oddil", "Pododdil")
_UNLOADED = "strukturovaných dat aktu do e-Sbírky"  # the notice that stands in place of a new act


@dataclass(frozen=True)
class Text:
    version: Version
    pieces: list[Piece] = field(repr=False, compare=False)
    published: str = ""  # the day of the first version of the act
    retrieved: str = ""
    body: bytes = field(default=b"", repr=False, compare=False)

    @property
    def unloaded(self) -> bool:
        return any(_UNLOADED in p.text for p in self.pieces if p.at.startswith("/prefix"))

    @cached_property
    def units(self) -> list[Unit]:
        """The whole act, without its opening words, signatures and footnotes."""
        by = {p.order: p for p in self.pieces}
        children: dict[tuple[int, ...], list[Piece]] = {}
        for p in self.pieces:  # in the order of the tree
            if p.order:
                children.setdefault(p.order[:-1], []).append(p)
        # A section can stand inside a heading, a heading inside a section, and a quoted section inside a changing act.
        holds = {p.order[:n] for p in self.pieces if p.kind == "Paragraf" and "/novela" not in p.at for n in range(len(p.order))}
        numbers = {p.order for p in self.pieces if p.kind in _NUMBERED and not (p.kind == "Clanek" and p.order in holds)}
        around = {o[:n] for o in numbers for n in range(len(o))}
        out: list[Unit] = []
        used: set[str] = set()

        def below(p: Piece) -> list[Piece]:
            return [x for c in children.get(p.order, ()) for x in (c, *below(c))]

        def headings(order: tuple[int, ...]) -> tuple[str, ...]:
            found = []
            for n in range(len(order) - 1, 0, -1):
                p = by[order[:n]]
                if p.kind in _PARTS or p.kind.startswith("Nadpis"):
                    found.append(" ".join([*p.lines, *(line for c in children.get(p.order, ()) if c.kind.startswith("Nadpis_pod") for line in c.lines)]))
            return tuple(found)

        def add(key: str, label: str, title: str, lines: list[str], first: Piece, held: list[Piece]) -> None:
            name, n = key, 1
            while name in used:
                n += 1
                name = f"{key}~{n}"
            used.add(name)
            blocks = tuple(dict.fromkeys(p.kind for p in (*(by[first.order[:n]] for n in range(1, len(first.order))), *held) if p.kind.startswith("Block_")))
            out.append(Unit(name, key, label, title, tuple(lines), first.at, headings(first.order), blocks))

        def numbered(p: Piece, title_above: str, beside: list[Piece]) -> None:
            held = [*below(p), *(x for b in beside for x in (b, *below(b)))]
            own = [c for c in children.get(p.order, ()) if c.kind == "Nadpis_pod"]
            title = " / ".join(line for c in own for line in c.lines) or title_above
            lines = [line for x in held if x not in own for line in x.lines]
            said = p.lines
            label = " ".join(said)
            if p.kind == "Hlavicka_priloha":
                named = re.match(r"Příloha(?:\s+č\.\s*\w+|\s+\d+\w*)?", label, re.I)
                title = label if named and named[0] != label else title
                label = named[0] if named else label[:60] or "Příloha"
                said = []
            elif label.startswith("§"):
                label = label.rstrip(".")  # "§ 1." in old acts
            if p.image:
                lines.insert(0, IMAGE)
            lost = [x for x in held if not x.lines and not x.kind.startswith("Block_")]
            if lost:
                lines.append("[a part of this provision has no words in the data: see the official page]")
            add(p.at.rpartition("/")[2], label or p.at.rpartition("/")[2], title, lines, p, held)

        def walk(p: Piece, title_above: str = "") -> None:
            loose: list[Piece] = []

            def flush() -> None:
                if loose:
                    lines = [line for x in loose for line in x.lines]
                    key = "preambule" if loose[0].kind == "Preambule" else "text_" + re.sub(r"\W+", "_", p.at.strip("/")).strip("_")
                    if lines:
                        add(key, "Preambule" if key == "preambule" else "Text bez čísla", "", lines, loose[0], loose)
                    loose.clear()

            row = children.get(p.order, [])
            taken = 0  # the words of an annex can stand beside its first line, not under it
            for n, c in enumerate(row):
                if n < taken:
                    continue
                if c.order in numbers:
                    flush()
                    taken = n + 1
                    while c.kind == "Hlavicka_priloha" and taken < len(row) and row[taken].order not in numbers | around and row[taken].kind not in _PARTS:
                        taken += 1
                    numbered(c, title_above, row[n + 1 : taken])
                elif c.kind.startswith("Nadpis") and c.order in around:
                    flush()
                    walk(c, " ".join(c.lines))
                elif c.kind == "Nadpis_nad":
                    title_above = " ".join(c.lines)
                elif c.kind in _PARTS or c.order in around or c.kind.startswith(("Virtual_", "Block_")):
                    if c.kind not in _PARTS and c.kind != "Clanek" and c.lines:
                        loose.append(c)
                    flush()
                    walk(c, title_above if c.kind.startswith("Block_") else "")
                    title_above = title_above if c.kind.startswith("Block_") else ""
                elif not c.kind.startswith("Nadpis_pod") or p.kind not in _PARTS:
                    loose += [c, *below(c)]
            flush()

        for top in children.get((), ()):
            if top.kind not in ("Virtual_Prefix", "Virtual_Postfix", "Virtual_PPC"):
                walk(top)
        return out

    @cached_property
    def start_rules(self) -> list[Unit]:
        """The provisions of the act on its own start."""
        named = [u for u in self.units if any("Ucinnost" in b for b in u.blocks) or re.search(r"\bÚčinnost\b", u.title)]
        return named or [u for u in self.units if _STARTS.search(" ".join(u.lines))]

    @cached_property
    def transitional(self) -> list[Unit]:
        named = [u for u in self.units if any("Prechodne" in b for b in u.blocks)]
        return named + [u for u in self.units if u not in named and re.search(r"přechodn", " ".join((u.title, *(() if named else u.above))), re.I)]

    @cached_property
    def parted(self) -> str:
        """What the act says of its start when it started in parts, else ""."""
        said = " ".join(line for u in self.start_rules for line in u.lines)
        return said if len(re.findall(r"nabýv\w+\s+účinnosti", said)) > 1 or re.search(r"výjimk|kromě", said) else ""


def read(version: Version, published: str = "") -> Text:
    """All pieces of a version. The server counts them too: a row that is missing, doubled or of another act ends the run."""
    rows, retrieved, body = ask(f"""SELECT ?n (STRAFTER(STR(?f), "{version.data}") AS ?at) ?order ?text (STRAFTER(STR(?k), "položka/") AS ?kind) ?cit (BOUND(?b) AS ?image) WHERE {{
        {{ SELECT (COUNT(DISTINCT ?g) AS ?n) WHERE {{ <{version.data}> p:má-fragment-znění ?g }} }}
        <{version.data}> p:má-fragment-znění ?f . OPTIONAL {{ ?f p:hierarchie-fragmentu-znění-právního-aktu ?order }} OPTIONAL {{ ?f p:citace-označení-fragmentu-znění-právního-aktu ?cit }}
        OPTIONAL {{ ?f p:obsahuje-fragment ?x . OPTIONAL {{ ?x p:text-fragmentu ?text }} OPTIONAL {{ ?x p:má-typ-fragmentu ?k }} OPTIONAL {{ ?x p:má-binární-soubor ?b }} }} }}""")
    pieces: dict[tuple[int, ...], Piece] = {}
    wrong = ""
    for r in rows:
        at, order = r.get("at", ""), r.get("order", "")
        if not at.startswith("/dokument") or not re.fullmatch(r"/(?:\d+/)*", order) or not r.get("kind"):
            wrong = "a row of another act or without its place"
            break
        piece = Piece(at.removeprefix("/dokument"), tuple(int(x) for x in order.strip("/").split("/") if x), r["kind"], r.get("text", ""), r.get("image") in ("1", "true"))
        # The number stands three times, in the address, the citation and the words: that shows an address put beside the words of another section.
        cited = re.match(r"§ ?(\d+\w*)", r.get("cit", ""))
        if piece.kind == "Paragraf" and cited and re.sub(r"\W", "", piece.at.rpartition("/par_")[2]).lower() != cited[1].lower() and "/novela/" not in piece.at:
            wrong = f"the address of another section beside § {cited[1]}"
            break
        if pieces.setdefault(piece.order, piece) != piece and pieces[piece.order].at != piece.at:
            wrong = "two pieces in one place"
            break
    if not wrong and rows:
        if len({p.at for p in pieces.values()}) != len(pieces) or {r["n"] for r in rows} != {str(len(pieces))}:
            wrong = f"{len(pieces)} pieces of {rows[0]['n']}"
        elif any(o and o[:-1] not in pieces for o in pieces):
            wrong = "a piece without the part it stands in"
    if wrong or not rows:
        die(f"e-Sbírka sent an incomplete or wrong text of {version.path} ({wrong or 'nothing'}); try again later. This does not say what the law is", EXIT_UPSTREAM, tool=TOOL)
    return Text(version, sorted(pieces.values(), key=lambda p: p.order), published, retrieved, body)


# ---------------- provisions by the name people give them ----------------

_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
_INSIDE = r"(?:\s*(?:,|\(|\b(?:odst|písm|pism|bod|věta)\b).*)?"


def _arabic(number: str) -> str:
    if not re.fullmatch(r"[IVXLC]+", number):
        return number.lower()
    values = [_ROMAN[c] for c in number]
    return str(sum(-v if any(w > v for w in values[n + 1 : n + 2]) else v for n, v in enumerate(values)))


def keys_of(article: str) -> list[str]:
    """Where a provision named the way people write it can be: "§ 317 odst. 1", "317a", "čl. II", "příloha č. 1"."""
    said = article.strip()
    if m := re.fullmatch(rf"(?:§+\s*|par(?:agraf)?[\s._]*)?(\d+)\s?([a-z]{{0,3}}){_INSIDE}", said, re.I):
        number = (m[1] + m[2]).lower()
        return [f"par_{number}", *([f"cl_{number}"] if said[0].isdigit() else [])]
    if m := re.fullmatch(rf"(?:čl(?:ánek|\.)?|cl)[\s._]*(\d+[a-z]*|[IVXLC]+){_INSIDE}", said, re.I):
        return [f"cl_{_arabic(m[1] if m[1][0].isdigit() else m[1].upper())}"]
    if m := re.fullmatch(r"p[řr][íi]loh[ay][\s._]*(?:č\.?\s*)?(\w*)(?:\s.*)?", said, re.I):
        return [f"priloha_{m[1].lower() or '0'}"]
    return [said]


def units_of(text: Text, article: str) -> list[Unit]:
    if keys_of(article)[0] == "priloha_0" and (annexes := [u for u in text.units if u.key.startswith("priloha_")]):
        return annexes  # "příloha" without a number: all of them
    for key in keys_of(article):
        if found := [u for u in text.units if key in (u.key.lower(), u.id)]:
            return found
    return []


def _label(article: str) -> str:
    kind, _, number = keys_of(article)[0].partition("_")
    return {"par": f"§ {number}", "cl": f"Čl. {number}", "priloha": f"Příloha {number}".removesuffix(" 0")}.get(kind, article) if number else article


# ---------------- an act that started in parts ----------------


def _numbers_in(words: str) -> tuple[set[str], list[tuple[int, int]]]:
    """(numbers that can be of sections, ranges of them). "§ 36, 319, § 322 odst. 1 a 3" gives 36, 319 and 322. A number too many does no harm, one too few does."""
    words = re.sub(r"\b(?:odst|písm|bod\w*|vět\w*)\.?\s*(?:1?\d|20)\b(?:(?:,|\s+a|\s+až)\s+(?:1?\d|20)\b(?!\w))*", " ", words)
    words = re.sub(r"\b\d+\.\s*[^\W\d_]+\s+\d{4}\b|\b\d+/\d{4}\b", " ", words)
    ranges = [(int(a), int(b)) for a, b in re.findall(r"(\d+)[a-z]*\s*(?:až|–|-)\s*(?:§\s*)?(\d+)", words)]
    return {n.lower() for n in re.findall(r"\b\d+[a-z]{0,2}\b", words)}, ranges


def names(words: str, key: str) -> bool:
    """Whether a passage can be about a provision: by its number, or in a range."""
    number = key.rpartition("_")[2].partition("~")[0]
    found, ranges = _numbers_in(words)
    digits = re.match(r"\d+", number)
    return number in found or bool(digits) and any(a <= int(digits[0]) <= b for a, b in ranges)


def own_start(act: Act, text: Text, unit: Unit, day: str) -> tuple[str, str]:
    """(state, mark) of a provision by the act's own provision on its start, ("", "") when that says nothing special about it."""
    said = text.parted
    if not said or unit in text.start_rules:
        return "", ""
    # A part or an annex named there can hold any provision.
    if not names(said, unit.key) and not re.search(r"\b(?:část|hlav[ay]|díl|oddíl|příloh|čl\.)", said, re.I):
        return "", ""
    if not act.starts or day < act.starts:
        return "unknown", f"CHECK: the act started in parts, most of it on {act.starts or 'a day not given'}: its provision on the start tells whether this one began earlier"
    later = [d for d in _law.dates_in(said) if d > day]
    # "on the first day of the third month after publication" is soon over, "on the day of accession" can take long.
    loose = [c for c in re.split(r"nabýv\w+\s+účinnosti", said)[1:] if not _law.dates_in(c[:120])]
    if later or any(int(day) - int(text.published or act.starts) < (20000 if "vyhlášen" in c[:160] else UNDATED * 10000) for c in loose):
        return "unknown", f"CHECK: the act started in parts{f', some of it only on {max(later)}' if later else ''}: its provision on the start tells whether this one had begun"
    return "", ""


# ---------------- changes that are not in the texts yet ----------------


def missing_changes(act: Act, versions: list[Version], day: str) -> tuple[list[str], list[str], list[str], list[str]]:
    """(changes in force on a day that no version holds, acts that say they change this one and nothing shows that they are in,
    new acts that do not say what they change, changes still to come)."""
    today, known = _law._today8(), acts()
    unloaded: set[str] = set()
    if day >= f"{int(today[:4]) - 1}0101":
        rows, _, _ = ask(f"""SELECT ?act WHERE {{ VALUES ?y {{ {' '.join(f'"{y}"^^<http://www.w3.org/2001/XMLSchema#gYear>' for y in (int(today[:4]), int(today[:4]) - 1))} }}
            ?act p:rok-předpisu ?y ; p:má-vyhlášené-znění ?v . ?v p:má-fragment-znění ?f . ?f p:obsahuje-fragment ?x . ?x p:text-fragmentu ?t . FILTER(CONTAINS(STR(?t), "{_UNLOADED}")) }}""")
        unloaded = {r["act"].partition("eli/cz/")[2] for r in rows}
        if today.startswith(day[:4]) and not unloaded <= set(known):
            info("WARNING: e-Sbírka has acts newer than its list of acts: a change published today can be missing here", tool=TOOL)
    begins = {v.begins for v in versions}
    missing, unclear, ahead, asked = [], [], [], []
    for path, listed in known.items():
        if path not in unloaded and act.citation not in (listed[0]["metadata-název"] or ""):
            continue
        other = _act(*listed)
        # "kterým se mění zákon č. 1/2000 Sb., o změně zákona č. 2/1990 Sb.": the second number belongs to the title of the first act.
        if any(act.citation in (known[p][0]["metadata-název"] or "") for p in other.names - {act.path} if p in known):
            continue
        if path == act.path or not other.changes or not other.starts or other.ends and other.ends <= other.starts:
            continue
        told = f"{other.citation} ({other.title[:160]}{'...' if len(other.title) > 160 else ''})"
        if path in unloaded:
            if act.path in other.names:
                (missing if other.starts <= day else ahead).append(f"{told}, in force {_law._iso_date(other.starts)}: {WEB}{path}")
            elif re.search(r"některé|někter|souvisej|další", other.title) and other.starts <= day:
                unclear.append(f"{told}, in force {_law._iso_date(other.starts)}: its title does not say which acts it changes, and its text is not in the open data yet: {WEB}{path}")
        elif act.path in other.names and versions[0].begins < other.starts <= day and other.starts not in begins:
            asked.append((path, f"{told}, in force {_law._iso_date(other.starts)}: its title names this act, but no version begins that day and the register does not show the change: {WEB}{path}"))
    if asked:  # its title says that it changes this act, and no version begins that day: did its changes come in on another day?
        rows, _, _ = ask(f"""SELECT ?act ?from ?kind WHERE {{ VALUES ?act {{ {' '.join(f'<{ELI}{path}>' for path, _ in asked)} }} ?act p:má-znění ?v . ?v p:účinnost-znění-od ?from ; p:má-typ-znění-právního-aktu ?kind }}""")
        came_in = set()
        for path, _ in asked:
            mine = [(day8(r["from"]), r["kind"].endswith("VYHLZNE")) for r in rows if r["act"] == ELI + path]
            published = min((d for d, first in mine if first), default=min((d for d, _ in mine), default=""))
            # An act published after the day listed as its start began some days later, mostly the fifteenth, or the year is a slip.
            listed_start = _act(*known[path]).starts
            late = published > listed_start and any(0 <= (_date(b) - _date(published)).days <= 31 or b == published[:4] + listed_start[4:] for b in begins)
            if late or any(d > published and d in begins for d, _ in mine):
                came_in.add(path)
        asked = [(path, told) for path, told in asked if path not in came_in]
    if asked:  # the register names it, though not every change is in there
        rows, _, _ = ask(f"""SELECT DISTINCT ?act WHERE {{ VALUES ?act {{ {' '.join(f'<{ELI}{path}>' for path, _ in asked)} }} ?act p:má-znění ?v . ?v p:má-fragment-znění ?n . ?l p:má-fragment-novely ?n .
            {{ ?l p:má-cíl ?t }} UNION {{ ?l p:má-zdroj ?t }} FILTER(STRSTARTS(STR(?t), "{ELI}{act.path}/")) }}""")
        held = {r["act"].partition("eli/cz/")[2] for r in rows}
        asked = [(path, told) for path, told in asked if path not in held]
    return missing, [told for _, told in asked], unclear, ahead


# ---------------- the wording on a day ----------------


@dataclass(frozen=True)
class Wording:
    state: str
    printed: str
    plain: str
    units: tuple[Unit, ...] = ()
    text: Text | None = None
    unread: str = ""  # why the words of this day are not known here
    doubts: tuple[str, ...] = ()

    @property
    def version(self) -> Version | None:
        return self.text.version if self.text else None


def _printed(unit: Unit, marks: Iterable[str] = ()) -> str:
    return "\n".join([heading(f"{unit.id} — {unit.label}{f': {unit.title}' if unit.title else ''}", filter(None, marks)), *(unit.lines or ["[no words on this date]"])])


def _none(article: str, state: str, mark: str, said: str = "[no words on this date]", **more: Any) -> Wording:
    return Wording(state, heading(f"{re.sub(r'[^0-9A-Za-z_]+', '_', keys_of(article)[0]).strip('_')} — {_label(article)}", [mark]) + "\n" + said, state, **more)


def _read(act: Act, text: Text, units: list[Unit], day: str) -> Wording:
    state, mark = act.status(day)
    printed, plain, doubts, states = [], [], [], []
    for u in units:
        own, own_mark = own_start(act, text, u, day) if state in ("in_force", "not_yet_in_force") else ("", "")
        marks = [own_mark or mark]
        now = own or state
        if now == "in_force" and re.fullmatch(r"\W*(?:zrušen[aoyi]?|zrušuje se|zrušují se)?\W*", " ".join(u.lines), re.I):
            now, marks = "not_in_force", ["NOT IN FORCE on this date: e-Sbírka prints it as repealed or without words"]
        if IMAGE in " ".join(u.lines) or any(line.startswith("[a part of") for line in u.lines):
            doubts.append(f"{u.label} has a part that is an image or has no words in the data: read it on the official page")
        if now == "in_force":
            marks.append(f"text of the act since {text.version.begins}")
        if text.version.first_print:
            marks.append("as first published")
        doubts += [f"{u.label}: {m.removeprefix('CHECK: ')}" for m in marks if m.startswith("CHECK")]
        states.append(now)
        printed.append(_printed(u, marks))
        plain += [now, *u.lines]
    whole = states[0] if len(set(states)) == 1 else "in_force" if "in_force" in states else "unknown" if "unknown" in states else state
    return Wording(whole, "\n\n".join(printed), "\n".join([whole, *plain]), tuple(units), text, "", tuple(dict.fromkeys(doubts)))


@dataclass
class Book:
    """An act with its versions. Each text is fetched once."""

    act: Act
    versions: list[Version] = field(default_factory=list)
    texts: dict[str, Text] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.versions = versions_of(self.act)

    def text(self, version: Version) -> Text:
        if version.path not in self.texts:
            self.texts[version.path] = found = read(version, self.versions[0].begins)
            if found.unloaded or not found.units:
                why = "the ministry has up to 30 days to load a new act" if found.unloaded else "the data hold no provisions of it"
                die(f"the text of {self.act.id} is not in the open data yet or at all ({why}): read it at {version.page}", EXIT_UPSTREAM, tool=TOOL)
        return self.texts[version.path]

    def wording(self, article: str, day: str) -> Wording:
        if day < self.versions[0].begins:
            return _none(article, "not_published", "NOT YET IN FORCE on this date: the act was not published yet")
        version, why = version_of(self.act, self.versions, day)
        if version is None:
            # Two days that could not be read must never look like two days with the same words.
            return _none(article, "unknown", "CHECK: the words of this date could not be read, see the open point", f"[the words of {_law._iso_date(day)} could not be read]", unread=why)
        text = self.text(version)
        if units := units_of(text, article):
            return _read(self.act, text, units, day)
        state, mark = self.act.status(day)
        if state in ("in_force", "unknown"):
            state, mark = "not_in_force", "NOT IN FORCE on this date: the act has no such provision in the version of this date"
        return _none(article, state, mark, text=text)


def page_of(act: Act, version: Version | None, unit: Unit | None = None) -> str:
    return (version.page if version else WEB + act.path) + (f"#{unit.key}" if unit else "")


# ---------------- which acts changed a provision ----------------


@dataclass(frozen=True)
class Change:
    by: str  # sb/2023/281
    version: str  # sb/2023/281/2023-10-01, the text of the changing act
    at: str  # /novela/cast_1/cl_1/bod_35
    date: str
    kind: str
    before: str
    after: str


def _change(r: dict[str, str]) -> Change:
    version, _, at = r.get("by", "").removeprefix(ELI).partition("/dokument")
    return Change(version.rpartition("/")[0], version, at, day8(r.get("date")), r["kind"], r.get("before", "").removeprefix(ELI), r.get("after", "").removeprefix(ELI))


def changes_of(act: Act, units: Iterable[Unit]) -> list[Change]:
    """What the register says of a provision and of the parts it stands in, oldest first."""
    places = {u.at for u in units}
    if not places:
        return []
    ends = sorted({p.rpartition("/")[2] for p in places})
    above = sorted({part for p in places for n in range(2, p.count("/")) if not (part := "/".join(p.split("/")[: n + 1])).endswith(("/norma", "/novela", "/prilohy"))})
    if not all(re.fullmatch(r"[\w/().-]+", x) for x in (*ends, *above)):
        die(f"e-Sbírka uses an address this program does not know: {ends}", EXIT_UPSTREAM, tool=TOOL)
    mine = "|".join(re.escape(e).replace("\\", "\\\\") for e in ends)
    part = "".join(f' || STRENDS(STR(?f), "/dokument{a}")' for a in above)
    rows, _, _ = ask(f"""SELECT DISTINCT ?l (STRAFTER(STR(?k), "položka/") AS ?kind) ?date ?by ?before ?after WHERE {{ <{ELI}{act.path}> p:má-znění ?v . ?v p:má-fragment-znění ?f .
        FILTER(REGEX(STR(?f), "/({mine})(/|$)"){part}) {{ ?l p:má-cíl ?f }} UNION {{ ?l p:má-zdroj ?f }} ?l p:má-typ-novelizační-instrukce ?k .
        OPTIONAL {{ ?l p:má-účinnost-konsolidační-vazby-od ?date }} OPTIONAL {{ ?l p:má-fragment-novely ?by }} OPTIONAL {{ ?l p:má-zdroj ?before }} OPTIONAL {{ ?l p:má-cíl ?after }} }}""")
    out = set()
    for r in rows:
        c = _change(r)
        if not any(x.startswith(act.path + "/") for x in (c.before, c.after)):
            die(f"e-Sbírka sent a change of another act for {act.id}; try again later", EXIT_UPSTREAM, tool=TOOL)
        own = any(re.search(rf"/(?:{'|'.join(map(re.escape, ends))})(?:/|$)", x) for x in (c.before, c.after))
        if own or c.kind != "UPRAVUJE":  # a new heading of the chapter does not change the section
            out.add(c)
    return sorted(out, key=lambda c: (c.date, c.by, c.at, c.after))


def _repealed_by(act: Act) -> list[Change]:
    rows, _, _ = ask(f"""SELECT DISTINCT ?l ("ZRUSPRED" AS ?kind) ?date ?by ?before WHERE {{ ?l p:má-typ-novelizační-instrukce <{DATA}esel-esb/cis-esb-typ-novelizační-instrukce/položka/ZRUSPRED> ; p:má-zdroj ?before .
        FILTER(STRSTARTS(STR(?before), "{ELI}{act.path}/")) OPTIONAL {{ ?l p:má-účinnost-konsolidační-vazby-od ?date }} OPTIONAL {{ ?l p:má-fragment-novely ?by }} }}""")
    return sorted({c for c in map(_change, rows) if c.by}, key=lambda c: (c.date, c.by))


def _rules_in(text: Text, places: list[str]) -> list[Unit]:
    """The transitional provisions beside a change, and those on the start of the whole changing act."""
    parts = {m[0] for p in places if (m := re.match(r"/(?:novela|norma)/cast_[^/]+/", p))}
    changing = {m[0] for p in places if (m := re.match(r".*?/(?:cl|par)_[^/]+(?=/|$)", p))}
    return [u for u in text.units if u in text.start_rules or u in text.transitional and u.at not in changing and (not parts or any(u.at.startswith(p) for p in parts))]


def gazette_rules(book: Book, near: list[Change], first: str) -> tuple[list[tuple[Act, list[Unit]]], dict[str, bool]]:
    """([(changing act, its transitional provisions and those on the start)], what could not be read), the latest change first."""
    gaps: dict[str, bool] = {}
    by: dict[str, list[Change]] = {}
    for c in sorted(near, key=lambda c: c.date, reverse=True):
        by.setdefault(c.by, []).append(c)
    if left := list(by)[MAX_RULES:]:
        gaps[f"these acts, which changed the provision, were not read: {', '.join(WEB + b for b in left)}"] = False
    out = []
    for path in list(by)[:MAX_RULES]:
        other, version = act_of(path), max(c.version for c in by[path])
        text = read(Version(version, by[path][0].date, "", False))
        rules = _rules_in(text, [c.at for c in by[path]])
        if rules:
            out.append((other, rules))
        else:
            gaps[f"{other.citation}, which changed the provision from {_law._iso_date(by[path][0].date)}, shows no transitional provision and none on its start: read {WEB}{version}"] = by[path][0].date > first and text.unloaded
    return out, gaps


# ---------------- commands ----------------


def _plain(text: str) -> str:
    """Without accents and capitals, so that "zakonik prace" finds the Zákoník práce."""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def find_laws(query: str) -> list[dict[str, str]]:
    """Laws by the words of their title, or by their abbreviation: main laws in force first."""
    said = re.findall(r"[\w/]+", _plain(query))
    if not said:
        return []
    asked, today, out = " ".join(said), _law._today8(), []
    for listed in acts().values():
        row = listed[0]
        title = _plain(row["metadata-název"] or "")
        short = [_plain(x.get("další-název") or "").strip() for x in row.get("metadata-další-název") or []]
        if not (asked in short or all(re.search(rf"(?<!\w){re.escape(w)}", title) for w in said)):
            continue
        act = _act(*listed)
        over = bool(act.ends) and act.ends <= today
        exact = asked in (_plain(n) for n in act.short)
        rank = (act.changes and not exact, over, act.kind in _RESTS or not act.law, not exact, act.kind not in ("ZAKON", "ZAKONUST"), act.path[:3] != "sb/", len(act.title), -int(act.path.split("/")[1]))
        out.append((rank, {"id": act.id, "title": f"{act.title} ({act.citation})", "citation_url": WEB + act.path, **({"vigencia_agotada": "S", "ended": act.ends} if over else {})}))
    return [r for _, r in sorted(out, key=lambda o: o[0])]


def cmd_search(a: argparse.Namespace) -> None:
    rows = find_laws(a.query)
    if not rows:
        die(f"No Czech act has {a.query!r} in its title", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def _request(a: argparse.Namespace) -> tuple[Act, str]:
    found = recognise(a.id)
    if found is None or found.source != "cz":
        die(f"{a.id!r} is not a Czech act: write cz/, the year and the number, such as cz/2012/89, \"89/2012 Sb.\", or its address on e-sbirka.gov.cz. Find it with `fazan search --in cz WORDS`", EXIT_USAGE, tool=TOOL)
    named = re.findall(r"(?:par|cl|priloha)_[\w]+", found.provision)
    path = found.id.removeprefix("cz/")
    return act_of(path if path[:1].isalpha() else f"sb/{path}"), a.article or (named[0] if named else "")


def _missing(book: Book, article: str, read_ones: Iterable[Wording]) -> None:
    """Ends the run when no version read has the provision."""
    texts = [w for w in read_ones if w.version]
    if texts and not any(w.units for w in texts):
        die(f"{book.act.id} has no provision {article!r} in the versions of {', '.join(sorted({_law._iso_date(w.version.begins) for w in texts}))}; another version may have it. Look at {page_of(book.act, texts[-1].version)}", EXIT_NOT_FOUND, tool=TOOL)


def cmd_text(a: argparse.Namespace) -> None:
    act, article = _request(a)
    dated = re.search(r"/(\d{4}-\d\d-\d\d)(?=[/#?]|$)", a.id)  # the day in an address counts
    day = _law._check_date8(a.as_of or (dated[1] if dated and dated[1] > "0001" else None), "--as-of") or _law._today8()
    book = Book(act)
    if day < book.versions[0].begins:
        die(f"{act.id} was not published yet on {_law._iso_date(day)}: that was on {_law._iso_date(book.versions[0].begins)}", EXIT_NOT_FOUND, tool=TOOL)
    version, why = version_of(act, book.versions, day)
    if version is None:
        die(f"{act.id}: {why}. This does not say that the act was not in force", EXIT_UPSTREAM, tool=TOOL)
    text = book.text(version)
    if article:
        found = book.wording(article, day)
        if not found.units:
            today = _law._today8()
            _missing(book, article, [found, *([book.wording(article, today)] if day != today else [])])
    else:
        found = _read(act, text, text.units, day)
    missing, unseen, unnamed, ahead = missing_changes(act, book.versions, day) if not act.ends or act.ends > day else ([], [], [], [])
    unclear = [*unseen, *unnamed]
    if unclear:
        info(f"WARNING: {act.id}: nobody can tell from the open data whether this text holds the changes of: {'; '.join(unclear)}. A comparison (`fazan compare`) lets the answer tell this", tool=TOOL)
    if version.first_print:
        info(f"WARNING: {act.id}: e-Sbírka has only the text as published and does not say whether it was changed later", tool=TOOL)
    label = found.units[0].label if article and found.units else article
    gaps = list(found.doubts)
    if not article and len(gaps) > 3:  # each heading says it
        gaps = [f"{len(gaps)} provisions are marked CHECK in their heading, or have an image"]
    for told in (*(f"NOT IN THIS TEXT: {m}" for m in missing), *gaps, *([] if found.state == "in_force" else [found.state.replace("_", " ").upper()])):
        info(f"WARNING: {act.id}: {told}", tool=TOOL)
    page = page_of(act, version, found.units[0] if article and found.units else None)
    head = [f"# {act.title} ({act.citation}){f', {label}' if article else ''}", "", f"- **Act:** `{act.id}`", f"- **Citation URL:** {page}", f"- **Text of:** {_law._iso_date(day)}, version of the act from {_law._iso_date(version.begins)}", f"- **Source:** {_law.CREDITS['cz']}"]
    head += [f"- **WARNING, not in this text:** {m}" for m in missing] + [f"- **WARNING, nobody can tell whether this text holds the changes of:** {u}" for u in unclear] + [f"- **WARNING:** {g}" for g in gaps] + [f"- **Still to come:** {x}" for x in ahead]
    write_artifact(
        a.out,
        safe_filename(f"{act.id}{f'_{label}' if article else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", found.printed]) + "\n",
        kind="law",
        source_url=version.data,
        retrieved_at=text.retrieved,
        source_bytes=text.body,
        citation_url=page,
        version_or_as_of=day,
        extra={
            "id": act.id, "jurisdiction": "cz", "official": True, "article": label or None, "act_status": found.state, "gaps": gaps,
            "unmerged_changes": missing or (None if unclear or version.first_print else []),
        },
    )


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    act, article = _request(a)
    if not article:
        die(f"which provision? For example `fazan compare {act.id} 1` or `fazan compare {act.id} \"příloha 1\"`", EXIT_USAGE, tool=TOOL)
    book = Book(act)
    found = {day: book.wording(article, day) for day in sorted(set(days.values()))}
    _missing(book, article, found.values())
    first, last = min(found), max(found)
    recent = str(int(first) - applicable.RECENT)
    units = [u for w in found.values() for u in w.units]
    label = next((u.label for w in reversed(found.values()) for u in w.units), _label(article))
    key = units[-1].key if units else keys_of(article)[0]
    changes = changes_of(act, units)
    near = [c for c in changes if recent < c.date <= last and c.by]

    gaps: dict[str, bool] = {}
    notes: list[str] = []
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(w.printed, []).append(day)
        if w.unread:
            gaps[f"{w.unread}. Compare it by eye"] = True
        gaps |= {f"on {_law._iso_date(day)}: {doubt}": False for doubt in w.doubts}
        if w.version and w.version.first_print:
            gaps["e-Sbírka has only the text as published and does not say whether it was changed later: look for later changes"] = True
        if len({u.id for u in w.units}) > 1:
            gaps[f"on {_law._iso_date(day)} the act has {len(w.units)} provisions of this name: say which one is yours"] = False
    names_ = {day: [n for n, d in days.items() if d == day] for day in found}
    body = [line for words, same in by_words.items() for line in (*(f"{SECTION}{day} ({name})" for day in same for name in names_[day]), "", words, "")]

    alive = [d for d in found if not act.ends or d < act.ends]
    if alive:
        missing, unseen, unnamed, ahead = missing_changes(act, book.versions, max(alive))
        # These name this act, and nothing says which of its provisions they change: True, which makes the comparison incomplete.
        gaps |= {f"the text does not hold this change yet, and the open data do not say which provisions it changes: {m}. Read it": True for m in missing}
        gaps |= {f"nobody can tell from the open data whether the texts hold the changes of this act. Read it: {u}": True for u in unseen}
        # A new act on "some laws" stands beside every law of the country for weeks (on 27 December 2026 two such acts beside each of 15 laws
        # looked at), so it is an open point that the answer has to deal with.
        gaps |= {f"nobody can tell from the open data whether this act changes anything here. Read it: {u}": False for u in unnamed}
        notes += [f"published, but not in force and not in the texts yet: {x}" for x in ahead]
    read_ones = [(day, w) for day, w in found.items() if not w.unread]
    for (before, one), (after, two) in zip(read_ones, read_ones[1:]):
        between = [c for c in changes if before < c.date <= after]
        if one.units and two.units and one.state == two.state == "in_force":
            if one.plain != two.plain and not between:
                gaps[f"the words of {_law._iso_date(before)} and {_law._iso_date(after)} are not the same, but the register names no act that changed them: compare them, and look for the act on {page_of(act, two.version)}"] = False
            elif one.plain == two.plain and between:
                gaps[f"the register lists a change from {_law._iso_date(between[-1].date)} ({WEB}{between[-1].by}), but these words are the same before and after: it can concern the heading or a footnote"] = False
    if moved := [c for c in near if c.kind == "PRECISLUJE"]:
        gaps[f"it got another number from {_law._iso_date(moved[-1].date)}: before {moved[-1].before.partition('/dokument')[2] or '?'}, after {moved[-1].after.partition('/dokument')[2] or '?'}. Compare the other number too"] = False
    if later := sorted({c.date for c in changes if c.date > days["today"]}):
        notes.append(f"this provision changes again from {_law._iso_date(later[0])}: a future wording is not shown here")
    notes += [f"the Constitutional Court decided on a request about it, see what it said: {o.title} ({o.citation}), {WEB}{o.path}" for o in _rulings(act, key, last)]

    texts = list({w.version.path: w.text for _, w in reversed(read_ones) if w.text}.values())
    own: dict[str, Unit] = {}
    young = not act.starts or act.starts > recent
    for text in texts:
        for u in text.units:
            if u.key != key and (u in text.transitional or u in text.start_rules) and (young or names(" ".join(u.lines), key) and re.search(r"účinnost|platnost|dosavadní|přede dnem", " ".join(u.lines))):
                own.setdefault(u.key, u)
    if act.ends and first <= act.ends <= last or act.ends and act.ends > recent and act.ends <= last:
        if repealed := _repealed_by(act):
            near = [*near, *repealed]
        else:
            gaps["e-Sbírka does not name the act that repealed this one: look for its transitional provisions"] = False
    changing, unread = gazette_rules(book, near, first)
    gaps |= unread
    rules = [(act, list(own.values())), *((o, held) for o, held in changing if o.path != act.path)]
    said = "\n".join(line for _, held in rules for u in held for line in u.lines)
    # A rule that names a day after the first event can still send the case to the older words, however equal they are.
    later_rule = bool(near) and any(first < d for d in applicable.rule_dates(said))
    newest = found[last]
    page = page_of(act, newest.version, next(iter(newest.units), None))
    return applicable.Comparison(
        act=act.id,
        article=label,
        title=f"{act.title} ({act.citation}), {label}",
        body=[*body, RULES, "", *(line for law, held in rules if held for line in (f"## {law.id}: {law.title}", "", *(_printed(u) + "\n" for u in held)))],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({w.plain for _, w in read_ones}) > 1 or later_rule,
        changing_acts=[{"id": law.id, "rules": len(held)} for law, held in rules if held],
        gaps=gaps,
        source_url=texts[0].version.data if texts else ELI + act.path,
        citation_url=page,
        notes=notes,
        recent=[law.id for law, held in rules if held],
    )


def _rulings(act: Act, key: str, last: str) -> list[Act]:
    """Judgments of the Constitutional Court whose title names the provision. Whether the court annulled it stands in the judgment."""
    if not key.startswith(("par_", "cl_")):
        return []
    rows = [_act(r) for r, *_ in acts().values() if r.get("cis-esb-podtyp-právní-akt-položka") == "NALEZ" and act.citation in (r["metadata-název"] or "")]
    return sorted((o for o in rows if o.passed <= last and names(re.sub(r"sp\. zn\. [^,]*? ve věci", "", o.title), key)), key=lambda o: o.passed)


def add_parser(top: Any) -> None:
    sub = top.add_parser("cz", help="Czech law from e-Sbírka: acts, decrees and government orders, each version since the act was published").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by the words of its title, or by its abbreviation (accents may be left out)")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="A provision, or a whole act, as it stood on a day")
    p.add_argument("id", help='cz/2012/89 (year, then number), "89/2012 Sb.", or an address on e-sbirka.gov.cz')
    p.add_argument("--article", help='"§ 38", 38a, "čl. 10", "příloha 1"')
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the transitional provisions", comparison)
    p.add_argument("id")
    p.add_argument("--article")
