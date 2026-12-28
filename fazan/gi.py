"""Law of Gibraltar from the site of its Government: `fazan law gi search|text|applicable`.

The site keeps the versions of each act as PDFs, many of them back to 1984, with the day each began. Each PDF starts with a table: when the act
started, by sections where it did so in stages, and which acts changed which sections on which day. The day of a version can be
earlier than the start of the act, so the start is read from the table. The table names only the changes whose words are still there: a repealed
subsection is missing from it, so it never proves that words are old. The paper Gazette is the authentic text.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from difflib import SequenceMatcher
import html
import re
from typing import Any, Iterable, Iterator
from urllib.parse import quote

from lxml import html as lxml_html

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die
from fazan.act import recognise
from fazan.dated_text import NEVER, Act, By, Place, Text, Unit, Version, add_parser as add_commands, unique

TOOL = "law"
SITE = "https://www.gibraltarlaws.gov.gi/"
MAX_PDF = 60_000_000
_NUMBER = r"\d{1,4}[A-Z]{0,4}"
_DAY = re.compile(r"(?<!\d)(\d{1,2})\.(\d{1,2})\.(\d{4})\d{0,2}(?=\s|$)")  # a digit behind the year is the mark of a footnote
_ENTRY = re.compile(r"^\s*(?:(?P<kind>Act|LN)s?\.?\s*)?(?P<number>\d{4}[-/]\d{1,4})(?!\d)\s*(?P<rest>.*)$")
_GONE = r"(?:Repealed|Deleted|Omitted|Revoked|Spent|Not (?:in )?use[d]?)"
_SPEAKS = re.compile(
    r"comes? into (?:operation|force)|transitional|\bsavings?\b|(?:appl(?:y|ies)|has effect|have effect)[^.;]{0,160}\b(?:before|after|on or after|commencement|coming into)\b"
    r"|(?:immediately )?before (?:the )?(?:commencement|coming into operation|this act)", re.I,
)
_COMMON = {"act", "acts", "regulations", "regulation", "rules", "order", "amendment", "gibraltar", "notice", "the", "and", "of"}
_FOOT = re.compile(r"^\s*(?:©\s*Government of Gibraltar.*|Page \d+ of \d+|This version is out of date\.?)\s*$")


def _flat(words: str) -> str:
    return " ".join(words.split())


def _get(url: str, **how: Any) -> tuple[int, bytes, str, str]:
    status, body, headers, final = cached_get(url, timeout=120.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL, **how)
    return status, body, final, headers.get(RETRIEVED_AT, "")


def _days(words: str) -> list[str]:
    return [f"{y}{int(m):02}{int(d):02}" for d, m, y in _DAY.findall(words) if 1 <= int(m) <= 12 and 1 <= int(d) <= 31]


def _own(text: str) -> str:
    """The number of the act, or of the legal notice: "2011-23" or "2005/106"."""
    m = re.search(r"\bAct\.?\s*No\.?\s*(\d{4}[-/]\d+)|^\s*LN\.?\s*(\d{4}/\d+)\s*(?:$|\s{3,}Commencement)", text[:4000], re.M)
    return (m[1] or m[2]) if m else ""


def _sheets(text: str) -> list[list[str]]:
    """The lines of each page from its left margin, without what is printed on every page."""
    own = _own(text)
    named_ = r"(?:^\s*|\s{3,})\d{4}[-/]\d+(?:\s{2,}|\s*$)"
    head = re.compile(rf"(?:^|\s){re.escape(own)}(?:\s|$)|{named_}" if own else named_)
    out, margin = [], 0
    for n, page in enumerate(text.split("\f")):
        lines = ["" if _FOOT.match(line) else line.rstrip() for line in page.split("\n")]
        first = next((n for n, line in enumerate(lines) if line), 0)
        # The number of the act and its short name stand at the top of each page but the first; a long name takes two lines.
        if n and head.search(lines[first]) and "ommencement" not in lines[first]:
            until = first + 1
            # A regulation has the line of its act above its own.
            until += until < len(lines) and bool(own and re.match(rf"\s*(?:\S.*\s)?{re.escape(own)}(?:\s|$)", lines[until]))
            while until < len(lines) and re.match(r"\s{14,}\S", lines[until]) and not re.match(r"\s*(?:PART|SCHEDULE|ARRANGEMENT|CHAPTER)\b", lines[until], re.I):
                until += 1
            lines[first:until] = [""] * (until - first)
        # Old texts name the English source of a section beside its number.
        lines = [re.sub(r"^\(\d{4} c[^)]*\)\.?(?=\s{2,}\d)", lambda m: " " * len(m[0]), line) for line in lines]
        indents = [len(line) - len(line.lstrip()) for line in lines if line]
        if indents and (indents.count(min(indents)) > 1 or any(re.match(rf"\s{{{min(indents)}}}{_NUMBER}\.", line) for line in lines)):
            margin = min(indents)
        out.append([line[min(margin, len(line) - len(line.lstrip())):] for line in lines])
    return out


# ---------------- the table at the start ----------------


def _order(number: str) -> tuple[int, str]:
    n = re.fullmatch(r"(\d+)([A-Z]*)", number)
    return (int(n[1]), n[2]) if n else (0, "")


def named(words: str) -> list[tuple[str, str]] | None:
    """The sections that "ss. 2(1), 45A-45O, 65D & Sch. 3" names, as pairs of first and last. None when some of it was not understood."""
    out: list[tuple[str, str]] = []
    words = re.sub(r"[‐-―]", "-", words)
    words = re.sub(r"-\s+", "-", words)
    schedules = False
    for part in re.split(r"[,;&]|\band\b", re.sub(r"\([^()]*\)", "", words)):
        part = part.strip(" .")
        if m := re.match(r"(?:Schs?|Schedules?)\b\.?\s*", part, re.I):
            schedules, part = True, part[m.end():]
            if not part:
                out.append(("sch", "sch"))
                continue
        elif m := re.match(r"(?:ss?|sections?|regs?|regulations?|rr?|rules?|arts?|articles?)\b\.?\s*(?=\d)", part, re.I):
            schedules, part = False, part[m.end():]
        part = re.sub(r"\bParas?\b.*$", "", part).strip(" .")
        if not part or part == "-":
            continue
        m = re.fullmatch(rf"({_NUMBER})\s*(?:-\s*({_NUMBER})?)?", part, re.I)
        if not m:
            return None
        first, last = m[1].upper(), (m[2] or m[1]).upper()
        out.append((f"sch{first}", f"sch{last}") if schedules else (first, last))
    return out


def covers(spans: list[tuple[str, str]], key: str) -> bool:
    kind, number = ("sch", key[3:]) if key.startswith("sch") else ("", key)
    for a, b in spans:
        if a.startswith("sch") != bool(kind):
            continue
        a, b = a.removeprefix("sch"), b.removeprefix("sch")
        if kind and (not a or not number) or _order(a) <= _order(number) <= _order(b):
            return True
    return False


@dataclass(frozen=True)
class Row:
    number: str  # "2025-09", or "2018/148" for a legal notice
    kind: str  # "Act" or "LN"
    words: str
    day: str  # "" when the table gives none


@dataclass(frozen=True)
class Head:
    starts: tuple[tuple[str, str], ...]  # (what started, the day or NEVER)
    assent: str
    rows: tuple[Row, ...]


def head_of(text: str) -> Head | None:
    """The table before the arrangement of sections."""
    top = re.split(r"\n\s*(?:ARRANGEMENT OF|DERIVATION OF)\b", "\n".join(line for sheet in _sheets(text) for line in sheet), maxsplit=1)[0]
    lines = [line for line in top.split("\n") if line]
    begin = next((n for n, line in enumerate(lines[:30]) if "ommencement" in line and (re.search(r"\bNo\.?\s*\d{4}[-/]\d+", line) or re.match(r"\s*(?:LN\.?\s*\d{4}/\d+\s*)?(?:Notice of )?Commencement\b.*\S", line))), None)
    end = next((n for n, line in enumerate(lines) if re.search(r"\b(?:Amending|enactments)\b", line) or begin is not None and n > begin and re.match(r"\s*(?:Transposing|English sources|Implementing|With which|consolidated)\b", line)), len(lines))
    if begin is None:
        return None
    starts: list[tuple[str, str]] = []
    assent, held = "", ""
    for line in lines[begin:end]:
        days = _days(line)
        if re.search(r"\bAssent\b", line):
            assent = days[-1] if days else assent
            continue
        held += " " + _DAY.sub(" ", re.sub(r"(?:Act|LN|G\.?N)s?\.?\s*(?:No\.?)?\s*\d{4}[-/]\d+", " ", line, count=1) if line is lines[begin] else line)
        never = re.search(r"not (?:yet )?in (?:force|operation)|not (?:yet )?commenced|to be (?:appointed|notified)", line, re.I)
        if days or never:
            scope = re.sub(r"(?:Notice of )?Commencement|not (?:yet )?(?:in (?:force|operation)|commenced)|\(?\bLNs?\.?\s*\d{4}/\d+\)?|Notice of", " ", held, flags=re.I)
            starts.append((_flat(scope).strip("() -–"), days[-1] if days else NEVER))
            held = ""
    rows: list[Row] = []
    kind, open_ = "", False
    # An act that was put together from older ones names those first.
    end = next((n for n, line in enumerate(lines) if n >= end and re.search(r"\bAmending\b", line)), len(lines))
    for line in lines[end:]:
        if re.match(r"\s*(?:Transposing|English sources?|Implementing|Repealed|Expired|EU Legislation|Derivation)\b.*:?\s*$", line, re.I):
            break
        if (m := _ENTRY.match(line)) and (m["kind"] or kind or rows):
            kind = m["kind"] or kind
            days = _days(m["rest"])
            rows.append(Row(m["number"], kind, _flat(_DAY.sub(" ", m["rest"])), days[-1] if days else ""))
            open_ = True
        elif rows and open_ and re.match(r"\s{8,}\S", line):
            days = _days(line)
            r = rows[-1]
            rows[-1] = replace(r, words=_flat(f"{r.words} {_DAY.sub(' ', line)}"), day=days[-1] if days else r.day)
        else:
            open_ = False
    return Head(tuple(starts), assent, tuple(rows))


def start_of(head: Head, key: str) -> str | None:
    """When a section started, by the table: the day, or NEVER. None when that was not understood."""
    rest = ""
    for scope, day in head.starts:
        if not scope:
            rest = rest or day
            continue
        others = re.match(r"\(?all (?:other |the )*(?:remaining|other|remainder)|(?:the )?remain", scope, re.I)
        if others and not re.search(r"\d", scope):
            rest = day
            continue
        if m := re.match(r"\(?(?:all|act|whole act)?\s*(?:sections? |provisions? )?(?:except|other than|save)[^\d]*?(?=\bss?\b|\bSch|\d)(.*)", scope, re.I):
            spans = named(m[1])
            if spans is None:
                return None
            if not covers(spans, key):
                return day
            continue
        spans = named(scope)
        if spans is None:
            return None
        if covers(spans, key):
            return day
    return rest or (NEVER if head.starts else None)


# ---------------- the words ----------------


def _blocks(text: str) -> Iterator[tuple[int, list[str]]]:
    """(indent, lines) of each paragraph, without what is printed on every page. A paragraph that a page cuts is put together."""
    held: list[tuple[int, list[str]]] = []
    for lines in _sheets(text):
        cut = bool(held)
        block: list[str] = []
        for line in [*lines, ""]:
            if line:
                block.append(line)
            elif block:
                indent = min(len(b) - len(b.lstrip()) for b in block)
                if len(block) > 1 and re.fullmatch(r"\s{0,3}\d{1,2}", block[0]):
                    block = [f"[footnote {block[0].strip()}: {_flat(' '.join(block[1:]))}]"]
                before = held[-1][1][-1].rstrip() if held else ""
                if cut and re.search(r"[\w,’'”\")]$", before) and not re.search(r"\b(?:or|and)$", before) and re.match(r"\s*[a-z]", block[0]) and indent < 20:
                    held[-1][1].extend(block)
                else:
                    held.append((indent, block))
                cut, block = False, []
    yield from held


def _joined(lines: list[str]) -> tuple[str, ...]:
    if len(lines) > 1 and sum(bool(re.search(r"\S {4,}\S", line)) for line in lines) > 1:
        return tuple(re.sub(r" {3,}", " | ", line.strip()) for line in lines)  # a table
    out = ""
    for line in lines:
        out += line.strip() if not out or re.search(r"\w-$", out) else " " + line.strip()
    return (_flat(out),)


def _like(a: str, b: str) -> bool:
    a, b = (re.sub(r"\W+", "", x).lower() for x in (a, b))
    return bool(a and b) and (a == b or a.startswith(b) or b.startswith(a) or SequenceMatcher(None, a, b, autojunk=False).ratio() > 0.75)


def _titled(tail: list[tuple[int, list[str]]]) -> bool:
    """The last paragraph looks like the title of the next section, also when the list at the start has other words for it."""
    words = _flat(" ".join(tail[-1][1]))
    before = tail[-2][1][-1].rstrip() if len(tail) > 1 else "."
    return len(words) < 160 and bool(re.match(r"[A-Z“‘\"][^;]*$", words)) and not re.search(r"[:,]$|\b(?:shall|must|may)\b", words) and bool(re.search(r"[.”’)]$", before))


_SECTION = re.compile(rf"^\s{{0,3}}({_NUMBER})(?:\s?\.\s*(?=\()|\.(?=\s|$)|(?=\(1\)))\s*(.*)$", re.S)
_SPAN = re.compile(rf"^\s{{0,3}}({_NUMBER})\.?\s*(?:to|and|-|–|,)\s*({_NUMBER})\.?\s*{_GONE}\b", re.I)
_SCHEDULE = re.compile(r"^\s*(?:THE\s+)?(?:(?:FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH)\s+)?(?:SCHEDULE|Schedule|APPENDIX|ANNEX)\b\s*(\d+[A-Z]*)?\.?\s*(?:$|[-–.(\n])")
_NTH = {w: str(n) for n, w in enumerate("FIRST SECOND THIRD FOURTH FIFTH SIXTH SEVENTH EIGHTH NINTH TENTH".split(), 1)}


def units_of(text: str) -> tuple[Unit, ...]:
    blocks = list(_blocks(text))
    begin = next((n for n, (_, lines) in enumerate(blocks) if re.match(r"\s*ARRANGEMENT OF\b", lines[0])), None)
    list_: dict[str, str] = {}
    start = 0
    if begin is not None:
        for n in range(begin + 1, len(blocks)):
            rows: list[str] = []
            for line in blocks[n][1]:  # a title that takes two lines goes on below itself
                if re.match(rf"\s{{0,3}}{_NUMBER}\b", line) or not rows:
                    rows.append(line)
                else:
                    rows[-1] += " " + line.strip()
            again = False
            for row in rows:
                if not (m := re.match(rf"\s{{0,3}}({_NUMBER})\.?\s+(.*)$|\s{{0,3}}({_NUMBER})\.\s*(\(.*)$", row, re.S)):
                    continue
                number = m[1] or m[3]
                if list_ and number == next(iter(list_)) or m[3]:  # the text itself begins
                    again = True
                    break
                list_[number] = _flat(m[2])
            if again:
                start = n
                break
        # The title above the first section belongs to it.
        while start > begin + 1 and not _SCHEDULE.match(blocks[start - 1][1][0]) and not re.match(rf"\s{{0,3}}{_NUMBER}\.", blocks[start - 1][1][0]) and start and blocks[start - 1][0] < 4:
            start -= 1
    # A title and its section can stand without a line between them.
    split: list[tuple[int, list[str]]] = []
    for n, (indent, lines) in enumerate(blocks[start:], start):
        title = lambda words, m: _like(words, list_[m[1]]) if m[1] in list_ else not list_ and len(words) < 100 and bool(re.match(r"[A-Z][^;:]*\.$", words))  # noqa: E731
        at = next((i for i in range(1, len(lines)) if (m := _SECTION.match(lines[i])) and title(" ".join(lines[:i]).strip(), m)), 0) if indent <= 3 else 0
        after = _SECTION.match(blocks[n + 1][1][0]) if not at and indent <= 3 and len(lines) > 1 and n + 1 < len(blocks) else None
        if after and lines[-2].endswith(".") and title(lines[-1].strip(), after):
            at = len(lines) - 1
        split += [(indent, lines[:at]), (indent, lines[at:])] if at else [(indent, lines)]
    order = sorted(map(_order, list_))
    name = " ".join(" ".join(lines) for _, lines in blocks[:3])
    kind = next((k for w, k in (("Regulations", "Regulation"), ("Rules", "Rule"), ("Order", "Article")) if "/" in _own(text) and re.search(rf"\b{w}\b", name, re.I)), "Section")

    out: list[Unit] = []
    now: dict[str, Any] | None = None
    seen: set[str] = set()
    prior = (0, "")

    def close() -> None:
        if now:
            lines = tuple(line for block in now["blocks"] for line in _joined(block[1]))
            words = " ".join(lines)
            gone = bool(re.fullmatch(rf"\W*{_GONE}\W*", words, re.I))
            out.append(Unit(now["pid"], now["label"], now["title"], () if gone else lines, now["key"], (words,) if gone else (), gone=gone, speaks=bool(_SPEAKS.search(f"{now['title']} {words}"))))

    schedules = False
    for indent, lines in split:
        whole = "\n".join(lines)
        done = not order or prior >= order[-1]
        if indent >= 8 and done and (m := _SCHEDULE.match(lines[0])) or schedules and indent >= 8 and (m := _SCHEDULE.match(lines[0])):
            close()
            schedules = True
            nth = next((v for w, v in _NTH.items() if re.search(rf"\b{w}\b", lines[0])), "")
            number = m[1] or nth
            now = {"pid": f"sch-{number or 'only'}", "label": f"Schedule {number}".strip(), "title": _flat(" ".join(lines[1:]))[:200], "key": f"sch{number}", "blocks": []}
            continue
        if not schedules and (m := _SPAN.match(whole)):
            close()
            now = None
            for number in sorted({m[1], m[2], *(x for x in map(str, range(_order(m[1])[0], _order(m[2])[0] + 1)))}, key=_order):
                if _order(m[1]) <= _order(number) <= _order(m[2]):
                    seen.add(number)
                    out.append(Unit(f"s-{number}", f"{kind} {number}", "", (), number, (_flat(whole),), gone=True))
            prior = _order(m[2])
            continue
        m = None if schedules or indent > 3 else _SECTION.match(whole)
        following = next((o for o in order if o > prior), None)
        if m and _order(m[1]) > prior and (m[1] in list_ or (following is None or _order(m[1]) < following) and _order(m[1])[0] <= prior[0] + 1):
            number = m[1]
            title, tail = "", now["blocks"] if now else []
            own = len(tail) == 1 and bool(now and now["key"])  # the only words of the section before
            if tail and not own and tail[-1][0] <= 3 and (number in list_ and _like(" ".join(tail[-1][1]), list_[number]) or _titled(tail)):
                title = _flat(" ".join(tail.pop()[1]))
            above: list[str] = []
            while tail and tail[-1][0] >= 10 and len(" ".join(tail[-1][1]).split()) < 25 and re.match(r"\s*[A-Z0-9]", tail[-1][1][0]) and not re.search(r"[;:,]\s*$", tail[-1][1][-1]) and (title or number in list_):
                above.insert(0, _flat(" ".join(tail.pop()[1])))
            if now and now["key"] == "" and not tail:
                now = None
            close()
            if above:
                out.append(Unit(f"part-before-{number}", " / ".join(above)[:200], "", ()))
            seen.add(number)
            prior = _order(number)
            body = [lines[0][lines[0].index(m[1]) + len(m[1]):].lstrip(". "), *lines[1:]]
            now = {"pid": f"s-{number}", "label": f"{kind} {number}", "title": title.rstrip("."), "key": number, "blocks": [(indent, body)]}
        elif now is None:
            now = {"pid": "words", "label": "Words outside the sections", "title": "", "key": "", "blocks": [(indent, lines)]}
        else:
            now["blocks"].append((indent, lines))
    close()
    for number, title in list_.items():
        if number not in seen and re.match(rf"\W*{_GONE}\b", title, re.I):
            out.append(Unit(f"s-{number}", f"{kind} {number}", "", (), number, (title,), gone=True))
        elif number not in seen:
            out.append(Unit(f"s-{number}", f"{kind} {number}", title, (), number, doubt=f"the list at the start of the act names {kind.lower()} {number}, and the program did not find it in the text of the PDF: read it there"))
    return unique(out)


def _pdf(url: str) -> tuple[str, bytes, str, str]:
    """(text by lines, the PDF, when it was read, why the text is not whole)."""
    status, body, _, when = _get(url, largest=MAX_PDF)
    if status != 200 or not body.startswith(b"%PDF"):
        die(f"the site of the laws of Gibraltar gave no PDF for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    text, problem = _law.pdftotext("-", "-layout", body=body)
    if problem == _law.NO_PDFTOTEXT:
        die(f"{problem}. The laws of Gibraltar are PDFs, and their sections are told apart by the place of the words on the page", EXIT_USAGE, tool=TOOL)
    return text, body, when, problem or ("" if len(text.split()) > 40 else "the PDF is a picture without words")


def _read(url: str, link: str) -> Text:
    text, body, when, problem = _pdf(url)
    units = [] if problem else list(units_of(text))
    head = head_of(text)
    if head:
        units = [replace(u, changed_by=tuple(By(f"gi/{r.number}", f"{'LN' if r.kind == 'LN' else 'Act'} {r.number}", r.day) for r in head.rows if r.day and covers(named(r.words) or [], u.key))) if u.key else u for u in units]
        undated = _undated(head)
        units = [replace(u, doubt=u.doubt or f"the table of the act names {r.kind} {r.number} for {u.label} without a day of its start: look whether that change was in force") if (r := next((r for r in undated if u.key and covers(named(r.words) or [], u.key)), None)) else u for u in units]
    if not problem and not any(u.key for u in units):
        problem = "the program found no sections in it"
    return Text(tuple(units), link, when, body, (f"{link}: {problem}. Read the PDF: {url}",) if problem else ())


def _undated(head: Head) -> list[Row]:
    """Changes without a day that stand after one with a day: the old ones at the top have none either."""
    first = next((n for n, r in enumerate(head.rows) if r.day), len(head.rows))
    return [r for r in head.rows[first:] if not r.day and (named(r.words) != [])]


# ---------------- an act ----------------


def _slug(asked: str) -> tuple[str, str]:
    act = recognise(asked)
    if not act or act.source != "gi":
        die(f"{asked!r} is not an act of Gibraltar: write gi/employment-act-9, or its address on gibraltarlaws.gov.gi. Find it with `fazan search --in gi WORDS`", EXIT_USAGE, tool=TOOL)
    return act.id, act.id.partition("/")[2]


def _page(slug: str) -> tuple[Any, str]:
    url = f"{SITE}legislations/{slug}"
    status, body, _, _ = _get(url)
    if status == 404:
        die(f"the site of the laws of Gibraltar has no {url}. Find the act with `fazan search --in gi WORDS`", EXIT_NOT_FOUND, tool=TOOL)
    root = lxml_html.document_fromstring(body or b"<html/>", parser=lxml_html.HTMLParser(encoding="utf-8", huge_tree=True))
    if status != 200 or not root.xpath("//*[@id='legislation-content']"):
        die(f"the site of the laws of Gibraltar gave no act for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return root, url


def _files(root: Any, url: str) -> list[tuple[str, str, str]]:
    """(the day, the page, the PDF) of each version."""
    out = []
    for box in root.xpath("//div[contains(@class, 'law-modal')]"):
        links = [m for a in box.xpath(".//a/@href") if (m := re.search(r"/version/(\d\d)-(\d\d)-(\d{4})$", a))]
        files = [m[1] for f in box.xpath(".//iframe/@data-pdf | .//iframe/@src") if (m := re.search(r"#(?:\.\./)*(uploads/.+\.pdf)$", f, re.I))]
        if links and files:
            d, m, y = links[0].groups()
            out.append((f"{y}{m}{d}", f"{url}/version/{d}-{m}-{y}", SITE + quote(html.unescape(files[0]), safe="/()%")))
    return sorted(set(out))


def _now(root: Any) -> str:
    found = [m[1] for f in root.xpath("//*[@id='legislation-content']//iframe/@src") if (m := re.search(r"#(?:\.\./)*(uploads/.+\.pdf)$", f, re.I))]
    return SITE + quote(html.unescape(found[0]), safe="/()%") if found else ""


def _listed(root: Any) -> dict[str, tuple[str, str, str]]:
    """The acts that change this one, by number: (name, day of the act, address)."""
    out = {}
    for row in root.xpath("//*[@id='connected-legislation']//div[@class='tr']"):
        cells = [_flat(c.text_content()) for c in row.xpath("./div")]
        links = row.xpath(".//a/@href")
        if len(cells) >= 4 and links:
            day = _law.dates_in(cells[3])
            out[cells[0]] = (cells[1], day[0] if day else "", links[0])
    return out


def open_act(asked: str) -> Act:
    number, slug = _slug(asked)
    root, url = _page(slug)
    title = _flat(" ".join(root.xpath("//*[@id='legislationContent']//button/text()")))
    files = _files(root, url)
    now = _now(root)
    if not files or now and now not in {f for *_, f in files}:
        die(f"the list of versions at {url} was not understood: the text of today is not in it. Read the act there", EXIT_UPSTREAM, tool=TOOL)
    changing = _listed(root)

    def read(file: str, link: str) -> Text:
        text = _read(file, link)
        name = lambda b: replace(b, id=f"gi/{c[2].rstrip('/').rpartition('/')[2]}", name=c[0], page=c[2]) if (c := changing.get(b.id.removeprefix("gi/"))) else b  # noqa: E731
        return replace(text, units=tuple(replace(u, changed_by=tuple(map(name, u.changed_by))) for u in text.units))

    versions = [Version(day, link, lambda file=file, link=link: read(file, link)) for day, link, file in files if day <= _law._today8()]
    act = Act(number, title, url, versions)
    head = head_of(_pdf(files[-1][2])[0])
    if head is None or not head.starts:
        # The oldest acts and the ones of the Gazette have no table: the first day of the first text is all there is.
        act.limits = (f"the PDF of {number} has no table of its start and its changes that a program can read: look at the act for the day it started",)
    else:
        act.made = head.assent
        act.began = min(day for _, day in head.starts)
        if early := [v for v in act.versions if v.begins <= act.began]:
            # A text can be on the site before the act starts.
            act.versions = [replace(early[-1], begins=act.began), *(v for v in act.versions if v.begins > act.began)]
        kept = {day for day, *_ in files}
        first = act.versions[0].begins if act.versions else NEVER
        act.holes = tuple(sorted({r.day for r in head.rows if r.day and r.day > first and r.day not in kept}))
        known = {r.number for r in head.rows}
        newest = act.versions[-1].begins if act.versions else ""
        act.missing = {f"the site lists {name} of {_law._iso_date(day)} as changing the act, and the table of today's text does not name it: look whether it changes the provision": False for n, (name, day, _) in changing.items() if n not in known and day and day >= newest}
        act.missing |= {f"the table of the act has a line that the program did not understand: {r.kind} {r.number}, {r.words[:120]!r} of {_law._iso_date(r.day)}. Look whether it changes the provision": False for r in head.rows if r.day and named(r.words) is None}
    if any(_flat(p.text_content()).lower() in ("repealed", "revoked") for p in root.xpath("//*[@id='legislation-content']//*[not(*)]")):
        act.unsure = f"the site says that the act is repealed, and gives no day. Find the act that repealed it, and until when it held: {url}"
    return act


def refine(act: Act, version: Version, units: list[Unit]) -> list[Unit]:
    """When each section started. Today's table tells it best: an older one does not know the later stages."""
    newest = act.versions[-1].text
    head = head_of(_law.pdftotext("-", "-layout", body=newest.body)[0]) if newest.body else None
    if head is None or len({day for _, day in head.starts}) < 2 and not any(scope for scope, _ in head.starts):
        return units
    out = []
    for u in units:
        day = start_of(head, u.key) if u.key else ""
        if day is None:
            told = "; ".join(f"{scope or 'the act'}: {'not in force' if d == NEVER else _law._iso_date(d)}" for scope, d in head.starts)
            out.append(replace(u, doubt=u.doubt or f"the act started in stages, and the program did not understand when {u.label} did: {told}"))
        else:
            out.append(replace(u, starts=day if day > act.began else ""))
    return out


def find(units: Iterable[Unit], article: str) -> list[Unit]:
    said = article.strip()
    if m := re.match(r"(?:sch(?:edule)?s?\.?)\s*(\d+[A-Za-z]*)?$", said, re.I):
        key = f"sch{(m[1] or '').upper()}"
    else:
        said = re.sub(r"^(?:sections?|ss?|regulations?|regs?|rules?|r|articles?|arts?)\b\.?\s*", "", said, flags=re.I)
        key = re.sub(r"\s*\(.*$", "", said).strip(" .").upper()
    return [u for u in units if u.key and u.key == key]


def rules(by: By) -> list[Unit] | None:
    """What a changing act says on its start and on older cases."""
    if not by.page.startswith(f"{SITE}legislations/"):
        return None
    root, _ = _page(by.page.rstrip("/").rpartition("/")[2])
    file = _now(root)
    if not file:
        return None
    text, _, _, problem = _pdf(file)
    return None if problem else [u for u in units_of(text) if u.key and u.speaks and not u.gone and len(" ".join(u.lines)) < 6000]


def search(query: str) -> list[dict[str, str]]:
    # The site looks for the words as they stand side by side, brackets included. So it is asked for one word, and the rest is looked at here.
    words = re.findall(r"\w+", query.lower())
    asked = {"title": max(words, key=lambda w: (w not in _COMMON, len(w))), "title_only": "on", "types[]": ["1", "3", "4"]}
    if number := re.fullmatch(r"\d{4}[-/]\d+", query.strip()):
        words, asked = [number[0]], {"reference": number[0]}
    status, body, _, url = cached_get(f"{SITE}legislations", params=asked, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL)
    root = lxml_html.document_fromstring(body or b"<html/>", parser=lxml_html.HTMLParser(encoding="utf-8", huge_tree=True))
    if status != 200 or not root.xpath("//form[@id='filterForm']"):
        die(f"the site of the laws of Gibraltar gave no list for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    rows = []
    for row in root.xpath("//div[@class='tr'][@data-href]"):
        cells = {_flat(c.xpath("string(./h6)")).lower(): _flat(c.xpath("string(./p)")) for c in row.xpath("./div")}
        rows.append((cells.get("type", ""), cells.get("title", ""), cells.get("number", ""), row.get("data-href")))
    rows = [r for r in rows if set(words) <= {r[2].lower(), *re.findall(r"\w+", r[1].lower())}]
    rows.sort(key=lambda r: (r[0].lower() == "repealed", r[0].lower() != "act", len(r[1])))
    return [{"id": f"gi/{href.rstrip('/').rpartition('/')[2]}", "title": f"{title} ({number}, {kind})", "citation_url": href, **({"vigencia_agotada": "S"} if kind.lower() == "repealed" else {})} for kind, title, number, href in rows]


def add_parser(top: Any) -> None:
    add_commands(top, Place("gi", "Acts and regulations of Gibraltar from the site of its Government, each as it stood on a day, many from 1984", open_act, find, search, rules, refine))
