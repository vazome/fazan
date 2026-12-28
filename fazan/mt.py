"""Law of Malta from legislation.mt, the site of the State Advocate: `fazan law mt search|text|applicable`.

The site keeps versions of each chapter and each piece of subsidiary legislation as PDFs, from about the end of 2020, with their days. A
version can hold later changes than its day says, so it counts from the newest act that is named in it. The notes in the margin tell which
act changed an article. English and Maltese are both official, and this reads the English text.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
import json
import re
from typing import Any, Iterable
from urllib.parse import urlencode

from fazan import _law, pdfium
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die
from fazan.act import recognise
from fazan.dated_text import Act, By, Place, Text, Unit, Version, add_parser as add_commands, unique

TOOL = "law"
SITE = "https://legislation.mt/"
MAX_PDF = 60_000_000
_ENGLISH = {"Cookie": "_culture=en"}
_NUMBER = r"\d{1,4}[A-Z]{0,3}"
_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
_WROTE = r"(?:Provisions of this [\w-]+ )?(?:Amended|Added|Substituted|Repealed|Renumbered|Re-numbered|Deleted|Inserted|Re-numbered and amended) by"
_CITED = re.compile(r"(?P<ln>L\. ?N\. ?|G\. ?N\. ?)?\b(?P<n>\d{1,4}|[IVXLCDM]+)(?:\. ?| of )(?P<y>(?:18|19|20)\d\d)\b")
_SPEAKS = re.compile(
    r"(?:come|came|comes) into force|transitor|transitional|\bsavings?\b|(?:appl(?:y|ies)|has effect|have effect)[^.;]{0,160}\b(?:before|after|on or after|entry into force|coming into force|commencement)\b"
    r"|before (?:the )?(?:entry into force|coming into force|commencement)", re.I,
)
_NOT_YET = re.compile(r"not (?:yet )?(?:in|come into|been brought into) force", re.I)
_MATTERS = re.compile(r"in(?:to)? force|application of|transitor|saving|appl(?:y|ies)\b", re.I)


def _flat(words: str) -> str:
    return " ".join(words.split())


def _get(url: str, **how: Any) -> tuple[int, bytes, str]:
    status, body, headers, _ = cached_get(url, timeout=120.0, min_interval_s=1.5, tool=TOOL, headers=_ENGLISH, **{"ttl_s": _law.FRESH_S, **how})
    return status, body, headers.get(RETRIEVED_AT, "")


def roman(number: str) -> int:
    values = [_ROMAN[c] for c in number]
    return sum(-v if any(w > v for w in values[n + 1:n + 2]) else v for n, v in enumerate(values))


def cited(words: str) -> list[str]:
    """The acts that a note names, as the site numbers them: "XXXV.2023.65" -> "act/2023/35", "L.N. 338 of 2007" -> "ln/2007/338"."""
    out = []
    for m in _CITED.finditer(words):
        if m["n"].isdigit():
            if m["ln"] or " of " in m[0]:
                out.append(f"ln/{m['y']}/{int(m['n'])}")
        elif not m["ln"]:
            out.append(f"act/{m['y']}/{roman(m['n'])}")
    return list(dict.fromkeys(out))


def _named(act: str) -> str:
    kind, year, number = act.split("/")
    return f"{'Act' if kind == 'act' else 'Legal Notice'} {number} of {year}"


# ---------------- the words of a PDF ----------------


@dataclass
class _Row:
    page: int
    x0: float
    x1: float
    y: float
    text: str


@dataclass
class _Article:
    number: str
    page: int
    y: float
    rows: list[_Row] = field(default_factory=list)
    base: float = 0.0
    margin: list[str] = field(default_factory=list)


def _rows(pieces: list[pdfium.Piece], page: int) -> list[_Row]:
    """The lines of a column, from the top."""
    lines: list[list[pdfium.Piece]] = []
    raised = [p for p in pieces if re.fullmatch(r"st|nd|rd|th|\*", p.text)]  # "30th" with small letters above the line
    for p in sorted((p for p in pieces if p not in raised), key=lambda p: -p.y):
        if lines and abs(lines[-1][0].y - p.y) < 3:
            lines[-1].append(p)
        else:
            lines.append([p])
    for p in raised:
        beside = [line for line in lines if -2 < p.y - line[0].y < 8 and any(abs(p.x0 - x.x1) < 3 for x in line)]
        (min(beside, key=lambda line: abs(line[0].y - p.y)) if beside else lines[-1] if lines else lines.append([]) or lines[-1]).append(p)
    out: list[_Row] = []
    for line in lines:
        line.sort(key=lambda p: p.x0)
        r = _Row(page, line[0].x0, line[0].x1, line[0].y, line[0].text)
        for p in line[1:]:
            r.text += ("" if p.x0 - r.x1 < 0.8 or p in raised else " ") + p.text
            r.x1 = max(r.x1, p.x1)
        out.append(r)
    return out


def _columns(body: bytes) -> tuple[list[tuple[float, float, list[_Row], list[_Row]]], str]:
    """(for each page its left edge, the width of the text, the rows of the text and those of the margin; problem)."""
    sheets, problem = pdfium.pieces(body)
    if problem:
        return [], problem
    kept, edges = [], {0: Counter[int](), 1: Counter[int]()}
    gazette = bool(sheets) and "BE IT ENACTED" in " ".join(p.text for p in sheets[0])
    counted = Counter(n % 2 for n in range(len(sheets)))
    for n, sheet in enumerate(sheets):
        top = max((p.y for p in sheet), default=0.0)
        # The number of the chapter and of the page stand on the first line of each page.
        head = [p for p in sheet if p.y > top - 6]
        if re.search(r"CAP\.|S\. ?L\.|VERŻJONI|^\s*[AB] \d+", " ".join(p.text for p in head)) or n == 0 and len(head) == 1 and re.fullmatch(r"[AB] ?\d+", head[0].text):
            sheet = [p for p in sheet if p.y <= top - 6]
        sheet = [p for p in sheet if "VERŻJONI ELETTRONIKA" not in p.text and not re.fullmatch(r"[AB] \d{1,4}", p.text)]
        kept.append(sheet)
        full = Counter(round(p.x0) for p in sheet if p.x1 - p.x0 > 200 and re.search(r"[a-z]", p.text))
        edges[n % 2].update({x for x, k in full.items() if k > 1})
    # Full lines end at one place, also those that begin further in. The column of the Gazette is wider than that of the chapters.
    ends = {odd: Counter(round(p.x1) for n, sheet in enumerate(kept) if n % 2 == odd for p in sheet if p.x1 - p.x0 > 200 and re.search(r"[a-z]", p.text)) for odd in (0, 1)}
    out = []
    for n, sheet in enumerate(kept):
        # The edge of the text is the first place where many pages have full lines. The notes stand left of it on one side of a sheet,
        # and right of it on the other.
        often = [x for x, k in edges[n % 2].items() if k >= 0.4 * counted[n % 2]] or list(edges[n % 2])
        edge = float(min(often, default=0))
        right = float(max((x for x, k in ends[n % 2].items() if k >= 0.2 * max(ends[n % 2].values())), default=edge + 289))
        if gazette:  # its pages hold little but the words to be put in, which begin further in: its column is always this wide
            edge = right - 347
        width = right - edge
        aside = [p for p in sheet if p.x1 < edge - 1 or p.x0 > edge + width + 3]
        out.append((edge, width, _rows([p for p in sheet if p not in aside], n), _rows(aside, n)))
    return out, ""


def _order(number: str) -> tuple[int, str]:
    m = re.fullmatch(r"(\d+)([A-Z]*)", number)
    return (int(m[1]), m[2]) if m else (0, "")


_ARTICLE = re.compile(rf"^({_NUMBER})\. ?(\*?) ?(?=\S|$)")
_RANGE = re.compile(rf"^({_NUMBER}) ?(?:-|–|to|and) ?({_NUMBER})\. ?(?=(?:Repealed|Deleted)\b)", re.I)
_WERE = re.compile(rf"^Articles? ({_NUMBER})(?: (?:to|and|-) ({_NUMBER}))?,?(?: both inclusive,)? (?:was|were|have been|has been|are|is) (?:repealed|deleted)\b", re.I)
_MARK = re.compile(r"^(?:\([a-zA-Z0-9]{1,5}\)|[\"“][^\"”]+[\"”]|Provided\b|[–-] ?\S)")


def _paragraphs(rows: list[_Row], edge: float) -> tuple[str, ...]:
    out: list[str] = []
    before: _Row | None = None
    for r in rows:
        inset = before is not None and r.x0 > before.x0 + 4 and out and re.search(r"[.;:–-]$|[;,:] ?(?:or|and)$", out[-1])
        if not out or _MARK.match(r.text) and re.search(r"[.;:,–-]$|[;,:] ?(?:or|and)$", out[-1]) or inset or before is not None and r.x0 < before.x0 - 4 and re.search(r"[;:.]$", out[-1]):
            out.append(r.text)
        elif re.search(r"\w-$", out[-1]):
            out[-1] += r.text
        else:
            out[-1] += " " + r.text
        before = r
    return tuple(re.sub(r"^((?:\(\w{1,5}\) ?)+)(?=\w)", lambda m: m[0].replace(")", ") ").replace("  ", " "), _flat(p)) for p in out)


def units_of(body: bytes, *, days: dict[str, str] | None = None, notes_of: dict[str, str] | None = None) -> tuple[tuple[Unit, ...], str, set[str]]:
    """(the articles, why they are not whole, the acts named in the text). days: when each act was published."""
    pages, problem = _columns(body)
    if problem:
        return (), problem, set()
    head: list[str] = []
    items: list[_Article | tuple[str, list[_Row]]] = []
    marginal: list[_Row] = []
    prior: tuple[int, str] | None = None
    schedule: list[_Row] | None = None
    footnotes: dict[int, list[str]] = {}
    missing: list[str] = []
    refused: set[str] = set()  # numbers at the place of an article that were not taken for one
    # An act of the Gazette ends with this line, and the signatures and the price of the paper follow.
    end = next(((n, r.y) for n, (*_, rows, _) in enumerate(pages) for r in rows if r.text.startswith("Passed by the House of Representatives")), (len(pages), 0.0))
    for n, (edge, width, rows, aside) in enumerate(pages):
        rows, aside = ([r for r in part if n < end[0] or n == end[0] and r.y > end[1]] for part in (rows, aside))
        foot = False
        for r in rows:
            if re.match(r"\*+ ?\S", r.text) and all(x.y > 125 or x.y >= r.y or x.text.startswith("*") or x.x0 <= r.x0 + 20 for x in rows) and (r.y < 260 or foot):
                foot = True
                footnotes.setdefault(n, []).append(r.text)
                continue
            if foot:
                footnotes[n][-1] += " " + r.text
                continue
            middle = abs((r.x0 - edge) - (edge + width - r.x1)) < 16 and r.x0 > edge + 30
            if prior and r.x0 > edge + 30 and re.fullmatch(r"\*?(?:THE )?(?:[A-Z]+ )?(?:SCHEDULE|APPENDIX|ANNEX)S?(?: (?:[A-Z]|\d+|[IVX]+))?\*?|(?:First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth) Schedule", r.text):
                schedule = [r]
                items.append(("schedule", schedule))
                continue
            if schedule is not None:
                schedule.append(r)
                continue
            if prior and r.x0 - edge < 17 and (w := _WERE.match(r.text)) and _order(w[1]) > prior:
                items.append(_Article(f"{w[1]}-{w[2]}" if w[2] else w[1], n, r.y, [_Row(n, r.x0, r.x1, r.y, r.text)], edge))
                prior = _order(w[2] or w[1])
                continue
            m = _ARTICLE.match(r.text) if -4 < r.x0 - edge < 17 else None
            span = _RANGE.match(r.text) if -4 < r.x0 - edge < 17 else None
            number = (span or m)[1] if span or m else ""
            here = _order(number)
            follows = bool(number) and (prior is None and here[0] == 1 or prior is not None and here > prior and (here[0] - prior[0] <= 60 or 5 < r.x0 - edge < 15 and any(abs(x.y - r.y) < 4 for x in aside)))
            if number and not follows and prior and here > prior:
                refused.add(number)
            # A number that begins a line inside of a sentence is no article.
            last = items[-1] if items else None
            if follows and isinstance(last, _Article) and last.rows and re.search(r"(?:[a-z,]|\b(?:article|articles|and|or|of))$", last.rows[-1].text) and r.x0 - edge < 5:
                follows = False
            if follows:
                if prior and here[0] - prior[0] > 1:
                    missing += [str(k) for k in range(prior[0] + 1, here[0])]
                a = _Article(number if not span else f"{span[1]}-{span[2]}", n, r.y, base=edge)
                rest = r.text[(span or m).end():]
                star = "*" if m and m[2] else ""
                if rest or star:
                    a.rows.append(_Row(n, r.x0, r.x1, r.y, f"{star}{rest}"))
                items.append(a)
                prior = _order(span[2]) if span else here
            elif prior is None:
                head.append(r.text)
            elif middle and not re.match(r"[(\"“]", r.text) and (isinstance(last, tuple) or isinstance(last, _Article) and (not last.rows or re.search(r"[.*]$|[.;]\s*$", last.rows[-1].text))):
                if isinstance(last, tuple) and last[0] == "part":
                    last[1].append(r)
                else:
                    items.append(("part", [r]))
            elif isinstance(last, _Article):
                last.rows.append(r)
            elif isinstance(last, tuple):
                # A paragraph after a heading that starts no article belongs to the heading.
                last[1].append(r)
        marginal += aside
    articles = [i for i in items if isinstance(i, _Article)]
    # The notes of an article begin beside its first line. Those that run on below it belong to it still.
    block: list[_Row] = []
    blocks = []
    for r in marginal:
        if block and (r.page != block[-1].page or block[-1].y - r.y > 13):
            blocks.append(block)
            block = []
        block.append(r)
    for b in [*blocks, block]:
        if not b:
            continue
        near = [a for a in articles if a.page == b[0].page]
        first = [a for a in near if a.y >= b[0].y - 12] or [a for a in articles if a.page < b[0].page]
        if best := (min(near, key=lambda a: abs(a.y - b[0].y)) if near and min(abs(a.y - b[0].y) for a in near) < 12 else first[-1] if first else None):
            best.margin += [r.text for r in b]
    out: list[Unit] = [Unit("start", "Before the first article", "", tuple(map(_flat, head)))] if head else []
    every = set(cited(" ".join(head)))
    kind = "Regulation" if re.search(r"SUBSIDIARY LEGISLATION", " ".join(head[:4])) else "Article"
    for item in items:
        if isinstance(item, tuple):
            words = _paragraphs(item[1], 0) if item[0] == "schedule" else tuple(_flat(r.text) for r in item[1])
            if item[0] == "part":
                out.append(Unit("part-" + re.sub(r"\W+", "-", " ".join(words))[:50].strip("-"), " / ".join(words)[:300], "", ()))
            else:
                label = words[0].strip("* ") if words else "Schedule"
                nth = re.search(r"\b(\d+|[A-Z])$", label) or re.match(r"(\w+)(?= schedule)", label, re.I)
                numbers = {w: str(k) for k, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1)}
                key = "sch" + (numbers.get(nth[1].lower(), nth[1].lower()) if nth else "")
                out.append(Unit(key, label.title()[:120], "", tuple(_flat(r.text) for r in item[1][1:]), key, speaks=bool(_SPEAKS.search(" ".join(words)))))
            continue
        lines = _paragraphs(item.rows, item.base)
        margin = _flat(re.sub(r"(?<=[a-z])- (?=[a-z])", "", " ".join(item.margin)))
        whole = " ".join(lines)
        note = whole if re.match(rf"\W*(?:{_WROTE}|Repealed|Deleted)\b", whole, re.I) or _WERE.match(whole) else ""
        gone = bool(re.match(r"\W*(?:Repealed|Deleted)\b", note, re.I) or _WERE.match(whole))
        cut = re.search(rf"\b{_WROTE}\b|\b(?:Cap|S\. ?L|L\. ?N)\. ?\d", margin, re.I)
        title = _flat(margin[: cut.start()] if cut else margin).rstrip(".")
        history = _flat(margin[cut.start():]) if cut else ""
        acts = cited(re.sub(r"\bCap\. ?\d+[A-Z]?\.?", " ", f"{history} {note}"))
        every |= set(acts)
        page_notes = [f for p in sorted({item.page, *(r.page for r in item.rows)}) for f in footnotes.get(p, [])]
        # A star in a heading speaks of all that stands under it.
        starred = [f for f in page_notes if "*" in whole or not any("*" in " ".join(r.text for r in a.rows) for a in articles if a.page == item.page)]
        doubt = next((f"a footnote says of {kind.lower()} {item.number} or a part of it: {f!r}" for f in starred if _NOT_YET.search(f)), "")
        for number in (item.number.split("-") if "-" in item.number else [item.number]) if "-" not in item.number else [str(k) for k in range(_order(item.number.split("-")[0])[0], _order(item.number.split("-")[1])[0] + 1)]:
            out.append(Unit(
                f"art-{number}", f"{kind} {number}", title, () if gone else lines, number.lower(),
                tuple(x for x in (history, note if gone else "", *starred) if x),
                tuple(By(f"mt/{a}", (notes_of or {}).get(a) or _named(a), (days or {}).get(a) or f"{a.split('/')[1]}0101", f"{SITE}eli/{a}/eng") for a in acts),
                gone=gone, speaks=not gone and bool(_SPEAKS.search(f"{title} {whole}")), doubt=doubt,
                open=tuple(f"a footnote beside {kind.lower()} {number}: {f!r}" for f in starred if not doubt and _MATTERS.search(f)),
            ))
    out += [Unit(f"art-{k}", f"{kind} {k}", "", (), k, doubt=f"the program did not find {kind.lower()} {k} in the PDF: read it there") for k in dict.fromkeys([*missing, *sorted(refused, key=_order)]) if k.lower() not in {u.key for u in out}]
    if not articles:
        return tuple(out), "the program found no articles in the PDF", every
    return unique(out), "", every


# ---------------- an act ----------------


def _asked(asked: str) -> str:
    act = recognise(asked)
    if not act or act.source != "mt":
        die(f"{asked!r} is not an act of Malta: write mt/cap/452 for chapter 452, mt/sl/452.95 for subsidiary legislation, or its address on legislation.mt. Find it with `fazan search --in mt WORDS`", EXIT_USAGE, tool=TOOL)
    return act.id


def _data(page: str, name: str, url: str) -> list[dict[str, Any]]:
    m = re.search(rf"var {name} = (\[.*?\]);", page, re.S)
    try:
        rows = json.loads(m[1]) if m else None
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise ValueError
    except ValueError:
        die(f"the list of versions at {url} was not understood. Read the act there", EXIT_UPSTREAM, tool=TOOL)
    return rows


def _page(path: str) -> tuple[str, str]:
    url = f"{SITE}eli/{path}/eng"
    status, body, _ = _get(url)
    page = body.decode("utf-8", "replace")
    if status == 404 or status == 200 and "No legislation has been found with the given identifier" in page:
        die(f"legislation.mt has nothing at {url}. Find the act with `fazan search --in mt WORDS`", EXIT_NOT_FOUND, tool=TOOL)
    if status != 200 or "getpdf/" not in page:
        die(f"legislation.mt gave no act for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return page, url


def _pdf(snapshot: str) -> tuple[str, bytes, str]:
    url = f"{SITE}getpdf/{snapshot}"
    status, body, when = _get(url, largest=MAX_PDF)
    if status != 200 or not body.startswith(b"%PDF"):
        die(f"legislation.mt gave no PDF for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return url, body, when


def _title(page: str) -> str:
    import html
    m = re.search(r"<b>(?:Titolu|Title)</b>\s*:\s*<span>(.*?)</span>", page, re.S)
    return _flat(html.unescape(re.sub(r"<[^>]+>", " ", m[1]))) if m else ""


def _published(page: str, url: str) -> tuple[dict[str, str], dict[str, str]]:
    """(when each act on the line of changes was published, and its name with the notices that started it)."""
    import html
    days, names = {}, {}
    for row in _data(page, "group2Data", url):
        uri = str(row.get("uri") or "").removeprefix("eli/")
        told = _flat(re.sub(r"<[^>]+>", " ", re.sub(r"<!--.*?-->", " ", html.unescape(str(row.get("title") or "")), flags=re.S)))
        day = re.search(r"\b(\d\d)/(\d\d)/(\d{4})\b", told)
        if not re.fullmatch(r"(?:act|ln)/\d{4}/\d+", uri):
            continue
        if day:
            days[uri] = day[3] + day[2] + day[1]
        notices = list(dict.fromkeys(re.findall(r"\b(\d{1,4}) (?:tal-|of )(\d{4})\b", told)))
        partly = ", of which only a part is in force" if "partInForce" in str(row.get("className")) else ""
        names[uri] = f"{_named(uri)}{partly}" + (f" (started by Legal Notice{'s' if len(notices) > 1 else ''} {', '.join(f'{n} of {y}' for n, y in notices)})" if notices else "")
    return days, names


def open_act(asked: str) -> Act:
    number = _asked(asked)
    path = number.partition("/")[2]
    page, url = _page(path)
    title = _title(page)
    lines = _data(page, "group1Data", url)
    days, names = _published(page, url)
    today = _law._today8()
    began, over, coming = "", "", ""
    kept: list[tuple[str, str, str]] = []
    for row in lines:
        kind = str(row.get("className"))
        uri = re.fullmatch(rf"eli/{re.escape(path)}/(\d{{8}})(?:/\w+)?", str(row.get("uri") or ""))
        shown = re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", str(row.get("content") or ""))
        day = uri[1] if uri else shown[3] + shown[2] + shown[1] if shown else ""
        if not day:
            die(f"the list of versions at {url} was not understood. Read the act there", EXIT_UPSTREAM, tool=TOOL)
        if "vis-earliest" in kind:
            began = day
        if row.get("isRepealed") or "vis-repealed" in kind:
            over = min(over or day, day)
        elif row.get("snapshotID") and day <= today:
            kept.append((day, str(row["snapshotID"]), f"{SITE}eli/{path}/{day}/eng"))
        elif day > today:
            coming = coming or day
    kept.sort()

    held: dict[str, tuple[tuple[Unit, ...], str, set[str]]] = {}

    def parsed(snapshot: str, body: bytes) -> tuple[tuple[Unit, ...], str, set[str]]:
        if snapshot not in held:
            held[snapshot] = units_of(body, days=days, notes_of=names)
        return held[snapshot]

    def read(day: str, snapshot: str, link: str) -> Text:
        file, body, when = _pdf(snapshot)
        units, problem, acts = parsed(snapshot, body)
        doubts = [f"{link}: {problem}. Read the PDF: {file}"] if problem else []
        if later := [a for a in acts if days.get(a, "") > day and day != kept[-1][0]]:
            doubts.append(f"the text that the site dates {_law._iso_date(day)} already names {_named(later[0])}, which is younger: its day is not sound. Look at {link}")
        return Text(units, link, when, body, tuple(doubts))

    act = Act(number, title or number, url, [], began=began, over=over)
    act.versions = [Version(day, link, lambda v=(day, snapshot, link): read(*v)) for day, snapshot, link in kept]
    if not began and kept:
        act.limits = (f"legislation.mt does not say when {number} started",)
    if act.versions:
        newest = act.versions[-1]
        _, _, named = parsed(kept[-1][1], _pdf(kept[-1][1])[1])
        # The day of a text can be older than what it holds: it counts from the newest act that it names.
        true = max([newest.begins, *(days[a] for a in named if a in days and days[a] <= today)])
        if true > newest.begins:
            before = newest.begins
            younger = [a for a in named if before < days.get(a, "") <= today]
            told = f"the site dates its text of today {_law._iso_date(before)}, and the text names a change that was published on {_law._iso_date(true)}"
            if any("(started by " in names.get(a, "") for a in younger):
                true = today
                told += ", which a later notice started"
            act.versions[-1] = Version(true, newest.link, newest.read)
            act.limits += (f"{told}: it is used from {_law._iso_date(true)} only",)
            act.holes = (before,)  # the act changed on that day, and the text before it was over
        act.missing = {f"{names.get(a, _named(a))}, published on {_law._iso_date(d)}, is on the site's list of changes, and today's text does not name it: look whether it changes the provision": False for a, d in days.items() if a not in named and today >= d >= newest.begins}
        if any("partInForce" in str(r.get("className")) for r in lines):
            act.missing[f"legislation.mt says that only a part of {number} is in force, and not which: look for the notices that started it"] = True
    recent = (date.fromisoformat(_law._iso_date(today)) - timedelta(days=10)).strftime("%Y%m%d")
    if not over:
        act.missing[f"legislation.mt works a change in within some days: look in the Government Gazette for changes since {_law._iso_date(recent)}"] = False
    if coming:
        act.missing[f"legislation.mt already has a text that starts on {_law._iso_date(coming)}"] = False
    return act


def find(units: Iterable[Unit], article: str) -> list[Unit]:
    said = article.strip()
    if m := re.match(r"(?:sch(?:edule)?\.?)\s*(\w+)?$|(\w+) schedule$", said, re.I):
        numbers = {w: str(k) for k, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1)}
        word = (m[1] or m[2] or "").lower()
        key = "sch" + numbers.get(word, word)
    else:
        said = re.sub(r"^(?:articles?|arts?|regulations?|regs?|sections?|s|r)\b\.?\s*", "", said, flags=re.I)
        key = re.sub(r"\s*\(.*$", "", said).strip(" .").lower()
    return [u for u in units if u.key and u.key == key]


def rules(by: By) -> list[Unit] | None:
    """What a changing act says on its start and on older cases. Its PDF has the English text and the Maltese one."""
    path = by.page.removeprefix(f"{SITE}eli/").removesuffix("/eng")
    status, body, _ = _get(by.page)
    found = re.search(r"getpdf/(\w+)", body.decode("utf-8", "replace")) if status == 200 else None
    if not found or not path:
        return None
    units, problem, _ = units_of(_pdf(found[1])[1])
    # Words to be put into another act stand there with margin notes of their own between them: they are no text to quote.
    puts_in = re.compile(r"\b(?:shall|to) be (?:amended|substituted|added|inserted|replaced|renumbered|deleted)\b|\bfollowing new\b", re.I)
    return None if problem else [u for u in units if u.key and u.speaks and not u.gone and not puts_in.search(" ".join(u.lines))]


def search(query: str) -> list[dict[str, str]]:
    number = re.fullmatch(r"(?:cap\.?\s*|chapter\s*|s\.?l\.?\s*)?(\d+(?:\.\d+)?)", query.strip(), re.I)
    # The table of the site is asked as the page itself asks it.
    asked = {"draw": "1", "start": "0", "length": "100", "search[value]": "", "search[regex]": "false", "search[ChapterString]": number[1] if number else "", "search[TitleString]": "" if number else query, "search[ColumnString]": "Chapter", "order[0][column]": "1", "order[0][dir]": "asc"}
    for n, name in enumerate(("", "ChapterText", "ChapterTitle", "")):
        asked |= {f"columns[{n}][data]": name, f"columns[{n}][name]": "", f"columns[{n}][searchable]": "true", f"columns[{n}][orderable]": "true", f"columns[{n}][search][value]": "", f"columns[{n}][search][regex]": "false"}
    status, body, _, url = cached_get(
        f"{SITE}Legislations/LegislationPartial", body=urlencode(asked).encode(), timeout=60.0, min_interval_s=1.5, tool=TOOL,
        headers={**_ENGLISH, "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8", "X-Requested-With": "XMLHttpRequest"},
    )
    try:
        rows = [(str(r["ChapterText"]), _flat(str(r["ChapterTitle"])), str(r["URL"])) for r in json.loads(body)["data"]] if status == 200 else None
        acts = [(text, title, m[1]) for text, title, address in rows if (m := re.match(r"eli/((?:cap|sl|const)[^/]*(?:/[\d.]+)?)", address))]
    except (ValueError, KeyError, TypeError):
        die(f"legislation.mt gave no list for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    acts.sort(key=lambda r: (bool(re.search(r"\brepealed\b", r[1], re.I)), not r[2].startswith("cap"), len(r[1])))
    return [{"id": f"mt/{path}", "title": f"{title} ({text})", "citation_url": f"{SITE}eli/{path}/eng", **({"vigencia_agotada": "S"} if re.search(r"\brepealed\b", title, re.I) else {})} for text, title, path in acts]


def add_parser(top: Any) -> None:
    add_commands(top, Place("mt", "Chapters of the Laws of Malta and subsidiary legislation from legislation.mt, each as it stood on a day, from about the end of 2020", open_act, find, search, rules, all_noted=True))
