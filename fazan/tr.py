"""Turkish law from the Mevzuat Bilgi Sistemi of the Presidency: `fazan law tr search|text|applicable`.

The site gives each act with today's words. Notes in the text name the act that wrote a paragraph ("(Değişik: 15/5/2008-5763/8 md.)"),
footnotes tell of changed words, and a table at the end says which act changed which articles and on which day each change started. So
today's words are proven back to the last change of the article. All three are read, and a change that only one of them tells counts too.
Provisions that start later are put into the text on the day they start, as the site says about itself.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import date, timedelta
import json
import re
from typing import Any

from lxml import html as lxml_html

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die
from fazan.act import recognise
from fazan.one_text import Change, Law, Provision, absent, add_parser as add_commands
from fazan.passages import heading

TOOL = "law"
SITE = "https://www.mevzuat.gov.tr/"
MAX_PAGE = 40_000_000
MAX_RULES = 12
LIMITS = (
    "this source has only today's text, and it gives no day on which it last looked at the act. It says that it works changes in daily, on the day they start. "
    "Look in the Resmî Gazete for changes of the last days, and say in the answer that older wordings were not found here",
)
KINDS = {"1": "Kanun", "4": "KHK"}
_D = r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})"
_MONTHS = {m: n for n, m in enumerate("ocak şubat mart nisan mayıs haziran temmuz ağustos eylül ekim kasım aralık".split(), 1)}
_WORDS = {w: n for n, w in enumerate("bir iki üç dört beş altı yedi sekiz dokuz on onbir oniki".split(), 1)} | {"onsekiz": 18, "otuz": 30, "altmış": 60, "doksan": 90}
_VERB = r"(?:De[ğg]i[şs]ik|DEĞİŞİK|Ek|EK|M[üu]lga|MÜLGA|[İI]ptal|İPTAL|Yeniden|Aynen|Düzenle\w*|Düzeltme|Kaldırıl\w*|Yürürlükten|Başlığı|Mükerrer)"
_NOTE = re.compile(rf"\(\s*{_VERB}\b(?:[^()]|\([^()]*\))*\)|\((?:[^()]|\([^()]*\))*?\d+/\d+/\d{{4}}\s*[-–](?:[^()]|\([^()]*\))*?\bmd\b(?:[^()]|\([^()]*\))*\)")
_BY = re.compile(rf"{_D}\s*[-–—]\s*(KHK)?[\s/–—-]*(\d+)", re.I)  # 15/5/2008-5763/8 md., 11/10/2011-KHK-665/28 md.
_BY_ACT = re.compile(rf"{_D}\s*(?:tarihli\s*ve|tarih\s*ve|tarihli|tarih)\s*(\d+)\s*sayılı\s*(Kanun\s*Hükmünde|KHK|Kanun|Kanın)", re.I)
_BY_COURT = re.compile(rf"Anayasa\s*Mahkemesi.{{0,20}}?{_D}.{{0,60}}?\bK\s*[.:]*\s*:?\s*(\d{{4}}/\d+)", re.I)
_BY_GAZETTE = re.compile(rf"{_D}\s*tarihli\s*ve\s*\d+\s*(?:\([^)]*\)\s*)?sayılı\s*Resm[iî]\s*Gazete.{{0,60}}?(\d+)\s*sayılı\s*(Cumhurbaşkanı|Bakanlar\s*Kurulu)\s*Karar", re.I)
_TELLS = re.compile(r"değiştir|eklen|çıkar|iptal|kaldırıl|düzelt|yürürlükten|uzatıl|ilga|mülga|işlenmiş|artırıl|belirlen", re.I)
_HEAD = re.compile(r"(?:(Ek\s*Geçici|Ek|Geçici|Mükerrer)\s*)?Madde\s*(\d+)\s*(?:/\s*([A-Za-zÇĞİÖŞÜçğıöşü]{1,2})(?![\w]))?(\s*[-–]\s*\d+(?=\s*[-–])|(?:\s*(?:ila|ilâ|ve|,)\s*\d+)*)\s*(?:[-–—.:]+|(?=\()|$)", re.I)
_BARE = re.compile(r"(?:(Ek\s*Geçici|Ek|Geçici|Mükerrer)\s*)?Madde\s*(\d+)()()\s+(?=[A-ZÇĞİÖŞÜ][a-zçğıöşü])", re.I)  # "MADDE 428 İşyerinin ...", without a dash
_TABLE = re.compile(r"^(?=.{0,250}$).*(?:YÜRÜRLÜ[ĞG]E\s*G[İI]R[İI][ŞS]\s*TAR[İI]H|EK\s*VE\s*DE[ĞG][İI]Ş[İI]KL[İI]K\s*GET[İI]REN)")  # in capitals: articles speak of the "yürürlüğe giriş tarihi" too
_UNPLACED = re.compile(r"İŞLENEMEYEN\s*HÜKÜM")
_NOT_ARTICLES = re.compile(r"başlı[kğ]|başlangıç|cetvel|liste|tablo|işlenemeyen|kanun(?:un)?\s*(?:adı|ismi)|^ek ?-", re.I)
_RULES = re.compile(r"yürürlü[kğ]|geçiş", re.I)
_KINDS_OF = {"ek geçici": "ekgeçici", "ek": "ek", "geçici": "geçici", "mükerrer": "mükerrer", "": ""}
_LABELS = {"ekgeçici": "Ek Geçici Madde", "ek": "Ek Madde", "geçici": "Geçici Madde", "mükerrer": "Mükerrer Madde", "": "Madde"}
_IMAGE = "[IMAGE: see the page]"
Key = tuple[str, str]  # ("geçici", "8"), ("", "10/a")


def _flat(words: str) -> str:
    return " ".join(re.sub(r"\xad(?=\s*-|\w)", "", words).replace("\xad", "-").split())


def _low(words: str) -> str:
    return words.replace("İ", "i").replace("I", "ı").lower()


def _day8(d: str, m: str, y: str) -> str:
    return f"{y}{int(m):02d}{int(d):02d}"


def _days(words: str) -> list[str]:
    """Days in numbers and in words, "1/7/2012" and "1 Temmuz 2012"."""
    named = [_day8(d, str(_MONTHS[_low(m)]), y) for d, m, y in re.findall(r"(\d{1,2})\s+([^\W\d_]+)\s+(\d{4})", words) if _low(m) in _MONTHS]
    return [_day8(*d) for d in re.findall(_D, words)] + named


# ---------------- the page ----------------


@dataclass(frozen=True)
class Block:
    """A paragraph or a table row, with the marks of the footnotes in it."""

    words: str
    marks: tuple[str, ...] = ()
    row: bool = False


def _words(node: Any, marks: list[str]) -> str:
    out = [node.text or ""]
    for child in node:
        if isinstance(child.tag, str):
            mark = re.fullmatch(r".*#_ftn(\d+)", child.get("href") or "") if child.tag == "a" else None
            if mark:
                marks.append(mark[1])
            elif child.tag == "img":
                out.append(f" {_IMAGE} ")
            elif child.tag == "br":
                out.append(" ")
            elif child.tag not in ("style", "script", "head"):
                out.append(_words(child, marks))
        out.append(child.tail or "")
    return "".join(out)


def _blocks(body: Any) -> list[Block]:
    out: list[Block] = []

    def add(node: Any, row: bool = False) -> None:
        marks: list[str] = []
        if row:
            words = " | ".join(_flat(_words(cell, marks)) for cell in node.xpath("./td | ./th"))
            words = words if words.strip(" |") else ""
        else:
            words = _flat(_words(node, marks))
        if words or marks:
            out.append(Block(words, tuple(marks), row))

    def walk(node: Any) -> None:
        for child in node:
            if not isinstance(child.tag, str) or child.tag in ("style", "script", "head", "link", "meta", "title"):
                continue
            if child.tag == "tr":
                # Many old acts are laid out in a table of one column: that is text.
                cells = child.xpath("./td | ./th")
                if len([c for c in cells if _flat("".join(c.itertext()))]) == 1:
                    for cell in cells:
                        walk(cell) if cell.xpath(".//p | .//div | .//table") else add(cell)
                else:
                    add(child, row=True)
            elif child.tag in ("p", "li", "h1", "h2", "h3", "h4", "h5", "h6") or child.tag not in ("table", "tbody", "thead") and not child.xpath(".//p | .//table | .//div | .//h1 | .//h2 | .//h3 | .//h4 | .//li"):
                add(child)
            else:
                walk(child)

    walk(body)
    return out


@dataclass(frozen=True)
class Row:
    """A line of the table of changes."""

    by: str  # "5763", "KHK/700", or the number of a judgment, "2019/73"
    name: str
    keys: frozenset[Key]
    everywhere: bool  # it names something that is no article and was not understood: it can be about any of them
    starts: str
    told: str


def _keys(cell: str) -> tuple[frozenset[Key], bool]:
    """(the articles a cell of the table names, whether it holds something that was not understood)."""
    keys: set[Key] = set()
    unclear = False
    kind = ""
    for part in re.split(r"[,;]|\bve\b|\bile\b", cell):
        part = _flat(part)
        if not part:
            continue
        said = re.match(r"(ek\s*geçici|ek|geçici|mükerrer)\b", _low(part))
        # In "Geçici Madde 1, 2" the 2 can be Geçici 2 or article 2: it counts as both.
        kinds = [_KINDS_OF[_flat(said[1])]] if said else sorted({"", kind})
        named = re.findall(r"(\d+)\s*(?:inci|ıncı|nci|ncı|üncü|uncu|ncu|ncü|[’'][a-zışğü]+)?\s*madde", _low(part)) or None
        span = re.search(r"(\d+)\s*(?:ila|ilâ|[-–])\s*(\d+)", part)
        if span and int(span[1]) < int(span[2]) < int(span[1]) + 2000:
            found = [str(n) for n in range(int(span[1]), int(span[2]) + 1)]
        elif named:
            found = named
        else:
            found = [n + (f"/{_low(letter)}" if letter else "") for n, letter in re.findall(r"(\d+)(?:\s*/\s*([A-Za-zÇĞİÖŞÜçğıöşü]{1,2})(?!\w))?", part)]
        if _NOT_ARTICLES.search(_low(part)) and not re.search(r"\d+\s*(?:$|\()", part):
            continue
        if not found:
            unclear = unclear or bool(re.search(r"[^\W\d_]{3}", part))
            continue
        kind = kinds[0] if said else kind
        keys |= {(k, n) for k in kinds for n in found}
    return frozenset(keys), unclear


def _number(cell: str) -> str:
    if court := re.search(r"K\s*[.:]*\s*:?\s*(\d{4}/\d+)", cell):
        return court[1]
    found = re.search(r"(KHK)?[\s/–-]*(\d+)", cell, re.I)
    return (f"KHK/{found[2]}" if found[1] else found[2]) if found else ""


def _table(tables: list[Any]) -> list[Row]:
    out: list[Row] = []
    for table in tables:
        grid = [[_flat(_words(c, [])) for c in tr.xpath("./td | ./th")] for tr in table.iter("tr")]
        at: dict[str, int] = {}
        for cells in grid:
            low = [_low(c) for c in cells]
            if not _days(" ".join(cells)) and any("maddele" in c or "hükümle" in c and "değiş" in c for c in low) and any("giriş" in c or "yürürlü" in c for c in low):
                at = {}
                for n, c in enumerate(low):
                    if "giriş" in c or "yürürlü" in c:
                        at["starts"] = n
                    elif "maddele" in c or "hükümle" in c:
                        at["keys"] = n
                    elif "gazete" in c:
                        at["gazette"] = n
                    elif "anayasa" in c and "kanun" not in c and "khk" not in c:
                        at["court"] = n
                    elif ("no" in c or "numara" in c or "sayı" in c or "kanun" in c) and "by" not in at:
                        at["by"] = n
                continue
            whole = {"starts", "keys", "by"} <= set(at)
            # A cell can reach over several rows: the act is then that of the row before.
            if whole and out and len(cells) == 2 and max(at.values()) == 2 and at["by"] == 0:
                cells = [out[-1].by, *cells]
            if not whole or len(cells) <= max(at.values()):
                if days := _days(" ".join(cells)):
                    out.append(Row("", "an act in a line of the table that could not be read", frozenset(), True, max(days), " | ".join(cells)))
                continue
            by, keys, starts = cells[at["by"]], cells[at["keys"]], cells[at["starts"]]
            if not re.search(r"\d", by) and "court" in at:
                by = cells[at["court"]]
            days = _days(starts)
            if "yayım" in _low(starts) and "gazette" in at:
                days += _days(cells[at["gazette"]])
            elif re.search(r"geçerli|itibaren", _low(starts)) and len(days) < 2:
                days = []  # "valid from an earlier day, on its publication": the day it was made known is not here
            named, unclear = _keys(keys)
            number = _number(by) or (out[-1].by if out and not by.strip("- ") else "")
            told = " | ".join(cells)
            out.append(Row(number, _named(number) if number else f"an act in the table: {told[:80]}", named, unclear or not named and not _NOT_ARTICLES.search(_low(keys)), max(days, default=""), told))
    return out


def _named(number: str) -> str:
    if number.startswith("KHK/"):
        return f"decree law (KHK) {number[4:]}"
    return f"judgment K.{number} of the Constitutional Court" if "/" in number else f"act {number}"


@dataclass
class Unit:
    key: Key | None  # None for text that stands in no article
    pid: str
    label: str
    title: str
    lines: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    marks: list[str] = field(default_factory=list)
    also: list[Key] = field(default_factory=list)  # "Madde 5 ila 10"
    unplaced: bool = False  # a rule of a later act that the editors print behind the law


@dataclass
class Act:
    title: str
    gazette: str  # the day it was made known
    units: list[Unit]
    rows: list[Row]
    foot: dict[str, str]
    has_table: bool


def _is_title(b: Block) -> bool:
    return not b.row and len(b.words) < 200 and not re.search(r"[.;,)…”\"]$", b.words) and not re.match(r"(?:[a-zçğıöşü]{1,2}|\d+)\)|[-–•]|\(\d+\)", b.words) and not _HEAD.match(b.words) and _IMAGE not in b.words


def _structural(words: str) -> bool:
    return words == words.replace("i", "İ").upper() and bool(re.search(r"[^\W\d_]{3}", words)) or bool(re.match(r"\w+ (?:bölüm|kısım|bap|kitap|fasıl|ayırım)\b", _low(words)))


def parse(page: str) -> Act | None:
    """The act of a page, or None when the page holds no act."""
    root = lxml_html.document_fromstring(page or "<html></html>", parser=lxml_html.HTMLParser(encoding="utf-8", huge_tree=True))
    body = root.find("body")
    if body is None:
        return None
    foot = {}
    for node in body.xpath("//*[starts-with(@id, 'ftn')]"):
        words = _flat(_words(node, []))
        foot[node.get("id")[3:]] = re.sub(r"^\[\d+\]\s*", "", words)
        node.drop_tree()
    # The tables of changes stand behind their heading and are no text of the law.
    tables, after = [], False
    for node in list(body.iter("p", "h1", "h2", "h3", "table")):
        if node.tag == "table":
            cells = _low(_flat(" ".join(node.itertext()))[:600])
            if after and "giriş" in cells or "yürürlüğe giriş" in cells and "madde" in cells and ("değiştir" in cells or "değişen" in cells):
                if not any(node in t.iterdescendants() for t in tables):
                    tables.append(node)
        elif _TABLE.search(_flat("".join(node.itertext()))) and not any(True for _ in node.iterancestors("table")):
            after = True
    for t in tables:
        t.drop_tree()
    blocks = _blocks(body)
    if not any(_HEAD.match(b.words) for b in blocks):
        return None
    first = next(n for n, b in enumerate(blocks) if _HEAD.match(b.words))
    head = _flat(" ".join(b.words for b in blocks[:first]))
    name = re.split(r"(?:Kanun(?:un)?|Kanun Hükmünde Kararnamenin|KHK[’'](?:nin|nın))\s*(?:Numarası|Tarihi|No|Kabul)|Kabul\s*Tarihi|Yetki\s*Kanun", head)[0]
    published = re.search(rf"Resm[iî]\s*Gazete.{{0,60}}?{_D}", head)
    units: list[Unit] = []
    loose = Unit(None, "başlangıç", "Başlangıç", "")
    masthead = True
    current = loose
    unplaced, over = False, False
    ended = False
    for n, b in enumerate(blocks):
        if _TABLE.search(b.words):
            over = True  # what follows is the heading of the table, and nothing else of the law
        if over:
            continue
        if _UNPLACED.search(b.words) and not b.row:
            unplaced, ended = True, False
            current = Unit(None, "işlenemeyen", "İşlenemeyen hükümler", "", unplaced=True, marks=list(b.marks))
            units.append(current)
            continue
        m = None if b.row or unplaced else _HEAD.match(b.words)
        if not m and not b.row and not unplaced and current.key and (bare := _BARE.match(b.words)):
            follows = int(bare[2]) == int(re.match(r"\d+", current.key[1])[0]) + 1 and _KINDS_OF[_flat(_low(bare[1] or ""))] == current.key[0]
            m = bare if follows else None  # any other line that begins so speaks of an article
        if m:
            kind = _KINDS_OF[_flat(_low(m[1] or ""))]
            number = str(int(m[2])) + (f"/{_low(m[3])}" if m[3] else "")
            title: list[str] = []
            marks: list[str] = []
            while current.lines and len(title) < 6 and _is_title(blocks[n - 1 - len(title)]) and not _HEAD.match(blocks[n - 1 - len(title)].words):
                before = blocks[n - 1 - len(title)]
                if current.lines[-1] != before.words:
                    break
                current.lines.pop()
                title.insert(0, before.words)
                for mark in before.marks:
                    marks.append(mark)
                    if mark in current.marks:
                        current.marks.remove(mark)
            if masthead and n and _is_title(blocks[n - 1]) and not _structural(blocks[n - 1].words) and not re.search(r"\d", blocks[n - 1].words):
                title, marks = [blocks[n - 1].words], list(blocks[n - 1].marks)
            label = f"{_LABELS[kind]} {number}"
            also = [int(x) for x in re.findall(r"\d+", m[4])]
            if also:
                label += _flat(m[4]) if m[4].strip().startswith(",") else f" {_flat(m[4])}"
                also = list(range(int(m[2]) + 1, also[0] + 1)) if re.search(r"il[aâ]|[-–]", m[4]) and also[0] < int(m[2]) + 2000 else also
            pid = f"{'-'.join(filter(None, [kind or 'madde', number.replace('/', '-')]))}"
            current = Unit((kind, number), pid, label, " / ".join(t for t in title if not _structural(t)), marks=marks, also=[(kind, str(x)) for x in also])
            units.append(current)
            masthead = False
            rest = b.words[m.end() :].strip()
            current.marks += b.marks
            _take(current, rest)
            ended = bool(re.search(r"yürütür\.?$", _low(rest)))
            continue
        if masthead and n < first and (not re.search(r"BAŞLANGIÇ|Başlangıç", " ".join(x.words for x in blocks[:n + 1]))):
            continue
        if not unplaced and current.key and ended and (b.row or _structural(b.words) or re.match(r"EK\b", b.words)):
            current = Unit(None, "ekler", "Ekler", "")
            units.append(current)
        current.marks += b.marks
        _take(current, b.words)
        ended = ended or bool(current.key and re.search(r"yürütür\.?$", _low(b.words)))
    if loose.lines:
        units.insert(0, loose)
    seen: dict[str, int] = {}
    for u in units:
        seen[u.pid] = seen.get(u.pid, 0) + 1
        if seen[u.pid] > 1:
            u.pid += f"-{seen[u.pid]}"
    return Act(_flat(re.sub(r"\[\d+\]", "", name)), _day8(*published.groups()) if published else "", units, _table(tables), foot, bool(tables))


def _take(unit: Unit, words: str) -> None:
    """A line of the law. The notes of the editors in it go to the notes."""
    if cut := re.match(rf"{_VERB}\s*:[^()]*\bmd\.\)", words):  # a note whose first bracket is missing
        unit.notes.append(cut[0])
        words = words[cut.end() :]
    for note in _NOTE.findall(words):
        if re.search(_D, note) or re.search(r"\bmd\b|sayılı|Karar", note):
            unit.notes.append(_flat(note))
            words = words.replace(note, " ")
    if words := re.sub(r"^\s*[-–—]+\s*$", "", _flat(words)):
        unit.lines.append(words)


# ---------------- which acts changed an article ----------------


def _start(act: Act, number: str, keys: list[Key]) -> str:
    """The day a change of this act started for these articles: the last one, when the table gives several."""
    rows = [r for r in act.rows if r.by == number]
    own = [r for r in rows if r.everywhere or r.keys & set(keys)] or rows
    return "" if any(not r.starts for r in own) else max((r.starts for r in own), default="")


def _told(note: str) -> list[tuple[str, str]]:
    """(number, day) of the acts that a note or a footnote names as having changed the text."""
    plain = re.sub(r"“[^”]*”|\"[^\"]*\"", " ", note)  # words of the law that it repeats can name other acts
    found = [(f"KHK/{n}" if khk else n, _day8(d, m, y)) for d, m, y, khk, n in _BY.findall(plain)]
    found += [(f"KHK/{n}" if re.match(r"KHK|Kanun\s*Hük", kind, re.I) else n, _day8(d, m, y)) for d, m, y, n, kind in _BY_ACT.findall(plain)]
    found += [(n, _day8(d, m, y)) for d, m, y, n in _BY_COURT.findall(plain)]
    return list(dict.fromkeys(found))


def changes(act: Act, unit: Unit) -> tuple[list[Change], list[Change]]:
    """(the changes that the words of a unit hold, those that the table announces for a later day)."""
    keys = [unit.key, *unit.also] if unit.key else []
    found: dict[str, Change] = {}
    today = _law._today8()

    def add(name: str, made: str, starts: str) -> None:
        if name not in found or starts > found[name].starts:
            found[name] = Change(name, made, starts)

    texts = [(n, True) for n in unit.notes] + [(act.foot[m], False) for m in unit.marks if m in act.foot]
    for words, inline in texts:
        named = _told(words)
        # "Bu Kararın ... yayımlanmasından başlayarak dokuz ay sonra (30/8/2027) yürürlüğe gir..."
        later = max((_day8(*d) for d in re.findall(rf"\(\s*{_D}\s*\)[^.]*yürürlüğe\s*gir", words)), default="")
        for number, made in named:
            add(_named(number), made, _start(act, number, keys) or later)
        for d, m, y, number, who in _BY_GAZETTE.findall(re.sub(r"“[^”]*”", " ", words)):
            add(f"decision {number} ({_flat(who)})", _day8(d, m, y), _day8(d, m, y))
            named.append((number, ""))
        if not named and (inline or _TELLS.search(words)):
            day = max((d for d in _days(words) if d <= today), default="")
            # A change told in a way not known here: with a day it counts from then on, without one as a change of today.
            add(f"a change that this note tells: {words[:120]!r}", day or today, "")
    for row in act.rows:
        if row.everywhere or row.keys & set(keys) or not keys:
            add(row.name, row.starts or today, row.starts)
    ordered = sorted(found.values(), key=lambda c: c.starts or c.made)
    return [c for c in ordered if c.starts <= today], [c for c in ordered if c.starts > today]


def _later(day: str, number: str, unit: str) -> str:
    """A day by which "N months after" this day is certainly over: one more is added, so that nobody has to guess here how the time is counted."""
    n = int(number) if number.isdigit() else _WORDS.get(number, 0)
    if not n:
        return ""
    if unit == "gün":
        return (date.fromisoformat(_law._iso_date(day)) + timedelta(days=n + 1)).strftime("%Y%m%d")
    months = int(day[4:6]) - 1 + n * (12 if unit == "yıl" else 1)
    first = date(int(day[:4]) + months // 12, months % 12 + 1, 1)
    return (first + timedelta(days=int(day[6:]))).strftime("%Y%m%d")


def begins(act: Act) -> tuple[str, list[Change]]:
    """(the one day on which the act started, or else the act itself as a change)."""
    made = act.gazette or _law._today8()
    said = [" ".join(u.lines) for u in act.units if u.key and not u.key[0] and re.search(r"yürürlüğe\s*girer|yürürlü[kğ]", _low(" ".join([u.title, *u.lines[:1]]))) and "gir" in _low(" ".join(u.lines))]
    words = _low(said[-1]).strip() if said else ""
    if act.gazette and re.fullmatch(r"(?:\(1\) )?bu (?:kanun|kanun hükmünde kararname)(?: hükümleri)?,? ?yayım(?:ı|landığı)? ?(?:tarihinde|gün(?:ü|ünde)?|tarihte) yürürlüğe girer\.?", words):
        return act.gazette, []
    days = _days(words)
    if len(days) == 1 and re.fullmatch(r"(?:\(1\) )?bu kanun,? \S+(?: \w+ \d{4})? tarihinde yürürlüğe girer\.?", words):
        return days[0], []
    # Different articles can start on different days: from the last of them on, all are in force. A day that somebody sets later is not known.
    late = [_later(act.gazette, n, unit) for n, unit in re.findall(r"yayım\w*(?: tarih\w*)?(?: itibaren)? (\w+) (gün|ay|yıl) sonra", words)] if act.gazette else []
    open_ = "" in late or not days and not late or len(re.findall(r"\bsonra\b", words)) != len(late) or re.search(r"karar|belirle|seçim|göreve|kurulu", words)
    starts = "" if open_ else max([made, *days, *late])
    return "", [Change("the act itself", made, starts, firm=True)]


# ---------------- an act ----------------


def _address(number: str, frame: bool = False) -> str:
    kind, order, n = number.split(".")
    return f"{SITE}{'anasayfa/MevzuatFihristDetayIframe' if frame else 'mevzuat'}?MevzuatTur={kind}&MevzuatNo={n}&MevzuatTertip={order}"


def _wanted(units: list[Unit], article: str) -> list[Unit]:
    said = _low(_flat(article))
    if said in ("başlangıç", "ekler", "işlenemeyen", "işlenemeyen hükümler"):
        return [u for u in units if not u.key and _low(u.pid).startswith(said.split()[0])]
    m = re.fullmatch(r"(?:(ek geçici|ek|geçici|gecici|mükerrer) ?)?(?:m(?:ad(?:de)?)?\b\.? ?)?(\d+)(?: ?/ ?(?:([a-zçğıöşü]{1,2})|\d+))?(?: ?/ ?\w+)*", said)
    if not m:
        return []
    key = (_KINDS_OF[(m[1] or "").replace("gecici", "geçici")], m[2] + (f"/{m[3]}" if m[3] else ""))
    return [u for u in units if u.key == key or key in u.also]


def read(asked: str, article: str | None) -> Law:
    named = recognise(asked)
    if not named or named.source != "tr":
        die(f"{asked!r} is not a Turkish act: write tr/1.5.4857 (kind, series and number, as the site does) or its address on mevzuat.gov.tr. The number of a law alone is not enough, since the numbers began anew. Find it with `fazan search --in tr WORDS`", EXIT_USAGE, tool=TOOL)
    number = named.id.partition("/")[2]
    if number.split(".")[0] not in KINDS:
        die(f"{named.id} is not a law (1) or a decree law (4): only these are read here. Open {_address(number)}", EXIT_USAGE, tool=TOOL)
    url = _address(number, frame=True)
    status, body, headers, final = cached_get(url, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, largest=MAX_PAGE, tool=TOOL)
    if status == 404 or re.search(r"ErrorPage\?code=404", final):
        die(f"mevzuat.gov.tr has no {named.id} in force. It can have been repealed, or belong to another series: find it with `fazan search --in tr WORDS`", EXIT_NOT_FOUND, tool=TOOL)
    act = parse(body.decode("utf-8", "replace")) if status == 200 else None
    if not act or not act.units or number.rpartition(".")[2] not in re.sub(r"<[^>]+>", " ", body.decode("utf-8", "replace")):
        die(f"mevzuat.gov.tr gave no text that can be read for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    chosen = _wanted(act.units, article) if article else act.units
    link = _address(number)
    if article and not chosen:
        absent(named.id, article, link)
    start, itself = begins(act)
    limits = list(LIMITS)
    if not act.has_table and any(changes(act, u)[0] for u in act.units):
        limits.append("the page has no table of the days on which changes started, or none that can be read: a change without a day is counted by the day of its act")

    def provision(u: Unit) -> Provision:
        done, coming = changes(act, u)
        notes = (*u.notes, *(act.foot[m] for m in dict.fromkeys(u.marks) if m in act.foot))
        gone = not u.lines and bool(re.search(r"M[üu]lga|MÜLGA|[İI]ptal|İPTAL|kaldırıl", " ".join(u.notes)))
        open_ = tuple(f"the table of the source announces a change of {u.label}: {c}. Whether these words hold it already is not said" for c in coming)
        if not u.lines and not gone:
            open_ += (f"the source shows no words of {u.label}, and no note says that it is repealed: look at {link}",)
        return Provision(u.pid, u.label, u.title, tuple(u.lines), notes, tuple([*itself, *done]), tuple(coming), start, gone=gone, open=open_)

    asked_for = [u.pid for u in chosen]
    return Law(named.id, act.title, link, url, headers.get(RETRIEVED_AT, ""), body, _law._today8(), "", tuple(provision(u) for u in chosen), one=bool(article), limits=tuple(limits),
               rules=_rules(act, named.id, asked_for, chosen) if article else ())


def _rules(act: Act, number: str, asked: list[str], chosen: list[Unit]) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    """The provisions on start and on older cases: those that the editors could not place, the temporary articles that name the article or
    came with an act that changed it, and the article on the start of the act."""
    names = {c.name for u in chosen for c in changes(act, u)[0]}
    wanted = {u.key[1] for u in chosen if u.key and not u.key[0]}
    out = []
    for u in act.units:
        if u.pid in asked or not u.lines:
            continue
        text = " ".join(u.lines)
        if u.unplaced:
            rank = 0
        elif u.key and u.key[0] in ("geçici", "ekgeçici"):
            cites = any(re.search(rf"(?<![\d/]){re.escape(w)}\s*(?:inci|ıncı|nci|ncı|üncü|uncu|ncu|ncü)?\s*(?:,|ve|madde)", _low(text)) for w in wanted)
            by = {_named(n) for note in u.notes for n, _ in _told(note)}
            if not cites and not by & names:
                continue
            rank = 1 if by & names else 2
        elif u.key and not u.key[0] and _RULES.search(_low(u.title or text[:60])) and re.search(r"yürürlüğe gir", _low(text)):
            rank = 3
        else:
            continue
        out.append((rank, (number, heading(f"{u.pid} — {u.label}{f': {u.title}' if u.title else ''}", []), tuple(u.lines))))
    return tuple(rule for _, rule in sorted(out, key=lambda o: o[0])[:MAX_RULES])


def find_laws(query: str) -> list[dict[str, str]]:
    """Laws, then decree laws, by the words of their title. A number alone finds the acts with this number."""
    out = []
    for kind, name in KINDS.items():
        # The fields of the search form of the site.
        form = {"MevzuatTur": {"Kanun": "Kanun", "KHK": "KHK"}[name], "AranacakIfade": "" if query.isdigit() else query, "AranacakYer": "2", "TamCumle": "false", "MevzuatNo": query if query.isdigit() else "", "BaslangicTarihi": "", "BitisTarihi": ""}
        asked = {"draw": 1, "columns": [], "order": [], "start": 0, "length": 50, "search": {"value": "", "regex": False}, "parameters": form}
        status, body, _, url = cached_get(f"{SITE}Anasayfa/MevzuatDatatable", json_body=asked, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL)
        try:
            rows = json.loads(body)["data"] if status == 200 else None
            found = [(str(r["mevzuatTur"]), str(r["mevzuatTertip"]), str(r["mevzuatNo"]), _flat(re.sub(r"<[^>]+>", "", r["mevAdi"]))) for r in rows]
        except (ValueError, KeyError, TypeError):
            die(f"mevzuat.gov.tr gave no list for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
        found = [f for f in found if f[0] == kind]
        low = _low(query)
        found.sort(key=lambda f: (low not in _low(f[3]), not _low(f[3]).startswith(low), "değişiklik" in _low(f[3]), len(f[3])))
        out += [{"id": f"tr/{k}.{o}.{n}", "title": title, "citation_url": _address(f"{k}.{o}.{n}")} for k, o, n, title in found]
    return out


def add_parser(top: argparse._SubParsersAction) -> None:
    add_commands(top, "tr", "Turkish laws from the Mevzuat Bilgi Sistemi: today's text, with the days on which each article changed", read, find_laws)
