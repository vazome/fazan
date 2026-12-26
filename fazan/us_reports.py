"""The text of a PDF of the US Supreme Court: who speaks on each page, and the letters that the file itself gets wrong.

Read glyph by glyph with pdfminer, which pdfplumber brings, since `pdftotext` fails here in four ways:
- Many files since about 2010 say in their table for copying (`ToUnicode`) that the glyph "fi" is "f", so "define" is read as "defne" and
  "filed" as "fled". The font names each glyph, and that name chooses the drawing on the page: the name is taken, never a word list.
- Preliminary prints carry "Page Proof Pending Publication" inside their lines. It is one run in the file, and is taken out whole.
- Footnotes stand in the middle of the sentence that goes on overleaf. They are set in smaller type, and come after the opinion here.
- The head of each page names the opinion that it holds. A page where that changes without an opening line is marked, not guessed.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import partial
from io import BytesIO
import logging
import re
import struct
from typing import Any, Iterable

from pdfminer.converter import PDFLayoutAnalyzer
from pdfminer.encodingdb import name2unicode
from pdfminer.layout import LTChar, LTContainer
from pdfminer.pdffont import CFFFont, PDFSimpleFont
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
from pdfminer.pdfpage import PDFPage
from pdfminer.pdftypes import resolve1, stream_value

from fazan.passages import note

logging.getLogger("pdfminer").setLevel(logging.ERROR)  # it reports small faults of fonts that change no letter
LOST = "\ufffd"  # a letter that the file does not tell
_LIGATURES = {"ff": "ff", "fi": "fi", "fl": "fl", "ffi": "ffi", "ffl": "ffl"}
_JOINED = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "\xa0": " "})
WATERMARK = re.compile(r"Page\s*Proof\s*Pending\s*Publication")
# Only to notice that letters are still missing, never to put them back. "fled" is a word too and is not here.
_DAMAGED = re.compile(r"\b(?:defn(?:e|i)\w*|fnd(?:s|ing|ings)?|offc(?:e|i)\w*|suffc\w+|frst|specifc\w*|benefts?|justif(?:ed|cation)|confict\w*|infuence\w*|signifcan\w+)\b", re.I)


# ---------------- letters ----------------


def _built_in(data: bytes) -> dict[int, str]:
    """The names of the glyphs by code, from the font file itself (CFF). pdfminer reads the index of the file, but not these two tables rightly."""
    font = CFFFont("", BytesIO(data))
    (charset,), (encoding,) = font.top_dict.get(15, [0]), font.top_dict.get(16, [0])
    if int(charset) < 3 or int(encoding) < 2:  # one of the tables of the standard, which pdfminer has
        return {}

    def name(sid: int) -> str:
        got = font.getstr(sid)
        return got.decode("latin-1") if isinstance(got, bytes) else got

    names, at, form = [".notdef"], int(charset) + 1, data[int(charset)]
    while len(names) < font.nglyphs:
        first = struct.unpack_from(">H", data, at)[0]
        more = 0 if form == 0 else data[at + 2] if form == 1 else struct.unpack_from(">H", data, at + 2)[0]
        names += [name(first + n) for n in range(more + 1)]
        at += 2 + form
    form, count, at = data[int(encoding)], data[int(encoding) + 1], int(encoding) + 2
    if form & 127 == 0:
        return {data[at + n]: names[n + 1] for n in range(count)}
    codes = [code for n in range(count) for code in range(data[at + 2 * n], data[at + 2 * n] + data[at + 2 * n + 1] + 1)]
    return dict(zip(codes, names[1:]))


def _names(spec: Any) -> dict[int, str]:
    """The name of the glyph that each code draws, as far as the PDF tells it."""
    out: dict[int, str] = {}
    file = (resolve1(spec.get("FontDescriptor")) or {}).get("FontFile3")
    if file is not None:
        try:
            out = _built_in(stream_value(file).get_data())
        except (AssertionError, IndexError, KeyError, TypeError, ValueError, struct.error):  # a font of another make: the PDF's own tables stay
            out = {}
    encoding = resolve1(spec.get("Encoding"))
    code = 0
    for x in resolve1(encoding.get("Differences") or []) if isinstance(encoding, dict) else []:
        x = resolve1(x)
        if isinstance(x, int):
            code = x
        else:
            named = getattr(x, "name", "")
            out[code] = named.decode("latin-1") if isinstance(named, bytes) else named
            code += 1
    return out


def _letters(font: PDFSimpleFont, names: dict[int, str], told: Any, code: int) -> str:
    """What a code stands for: the name of its glyph first, then what the table for copying says."""
    name = names.get(code, "")
    if name in _LIGATURES:
        f = next((c for c, n in names.items() if n == "f"), ord("f"))
        # The proof that the glyph really draws two letters or more: it is wider than an "f".
        return _LIGATURES[name] if font.char_width(code) > 1.2 * font.char_width(f) else LOST
    if name and name != ".notdef":
        try:
            return name2unicode(name)
        except (KeyError, ValueError):
            pass
    try:
        return told(code)
    except Exception:  # pdfminer: PDFUnicodeNotDefined
        return LOST


class _Fonts(PDFResourceManager):
    def get_font(self, objid: Any, spec: Any) -> Any:
        font = super().get_font(objid, spec)
        if isinstance(font, PDFSimpleFont) and not hasattr(font, "fazan"):
            font.fazan = True  # type: ignore[attr-defined]
            font.to_unichr = partial(_letters, font, _names(spec), font.to_unichr)  # type: ignore[method-assign]
        return font


class _Pages(PDFLayoutAnalyzer):
    def __init__(self, fonts: PDFResourceManager) -> None:
        super().__init__(fonts, laparams=None)
        self.pages: list[list[LTChar]] = []

    def receive_layout(self, ltpage: Any) -> None:
        out: list[LTChar] = []

        def walk(items: Iterable[Any]) -> None:
            for x in items:
                if isinstance(x, LTChar):
                    out.append(x)
                elif isinstance(x, LTContainer):
                    walk(x)

        walk(ltpage)
        self.pages.append(out)


# ---------------- lines ----------------


@dataclass
class Line:
    y: float
    size: float  # of most of its letters
    x0: float
    x1: float
    text: str
    word: float = 0.0  # where its second word begins


def _printed(chars: list[LTChar]) -> list[LTChar]:
    """The letters of a page without the watermark, which is one run in the file wherever it is drawn."""
    whole = "".join(c.get_text()[:1] or " " for c in chars)
    for mark in reversed(list(WATERMARK.finditer(whole))):
        chars = chars[: mark.start()] + chars[mark.end() :]
    return [c for c in chars if c.upright and abs(c.matrix[1]) < 0.05 * abs(c.matrix[0] or 1)]


def _lines(chars: list[LTChar]) -> list[Line]:
    """The lines of a page from top to bottom. The file sets one line after another; scans can stand askew, so each letter is compared with the one before."""
    runs: list[list[LTChar]] = []
    for c in _printed(chars):
        last = runs[-1][-1] if runs else None
        if last is not None and abs(last.matrix[5] - c.matrix[5]) < 0.55 * max(last.size, c.size) and c.x0 > last.x0 - 2:
            runs[-1].append(c)
        else:
            runs.append([c])
    rows: list[list[LTChar]] = []
    middle = lambda r: sorted(c.matrix[5] for c in r)[len(r) // 2]  # noqa: E731
    for run in sorted((r for r in runs if any(c.get_text().strip() for c in r)), key=middle, reverse=True):
        # The first letter of a line, a number at the margin or a word in other type can be a run of its own.
        beside = next((r for r in rows[-3:] if abs(middle(r) - middle(run)) < 0.35 * max(run[0].size, r[0].size) and (min(c.x0 for c in run) > max(c.x1 for c in r) - 3 or max(c.x1 for c in run) < min(c.x0 for c in r) + 3)), None)
        if beside is None:
            rows.append(run)
        else:
            beside.extend(run)
    # Most files have the spaces between words; in some only the gap shows them.
    spaced = sum(c.get_text() == " " for c in chars) > 0.06 * len(chars)
    return [line for row in rows if (line := _line(row, 0.6 if spaced else 0.12)).text]


def _line(row: list[LTChar], gap: float) -> Line:
    row = sorted(row, key=lambda c: c.x0)
    seen = [c for c in row if c.get_text().strip()]
    size = Counter(round(c.size, 1) for c in seen).most_common(1)[0][0]
    base = Counter(round(c.matrix[5], 1) for c in seen if abs(c.size - size) < 0.6).most_common(1)[0][0]
    out, last, raised = "", None, False
    for n, c in enumerate(row):
        text = c.get_text().translate(_JOINED)
        if not text.strip() and last is not None:
            following = next((x for x in row[n + 1 :] if x.get_text().strip()), None)
            if following is None or following.x0 - last.x1 < 0.07 * size:  # nothing to see between the letters: a scan reads small capitals as "Justi ce"
                continue
        if last is not None and text.strip() and out[-1:].strip() and c.x0 - last.x1 > gap * size:
            out += " "
        up = bool(text.strip()) and c.size < 0.85 * size and c.matrix[5] - base > 0.12 * size and text.strip().isdigit()
        if up and not raised:
            out += "^"  # the call of a footnote: the figure is no part of the words
        raised = up or raised and not text.strip()
        out += text
        last = c if text.strip() else last
    out = re.sub(r"(?<=[“‘]) +(?=[“‘])|(?<=[”’]) +(?=[”’])", "", " ".join(out.split()))  # thin spaces between quotation marks
    word = next((b.x0 for a, b in zip(row, row[1:]) if b.get_text().strip() and (not a.get_text().strip() or b.x0 - a.x1 > gap * size)), seen[0].x0)
    return Line(base, size, seen[0].x0, seen[-1].x1, out, word)


# ---------------- pages ----------------

_NAME = r"[A-Z][\w.’' -]{1,30}?"
_JUSTICES = rf"{_NAME}(?:, {_NAME}){{0,8}}(?:,? and {_NAME})?,? ?(?:C\. ?J|JJ?|Circuit Justice)[.,]?"
_HOW = r"(?:concurring|dissenting|in|the|part|parts|judgments?|result|and|as|to|opinion|from|denial|dismissal|grant|of|certiorari|writ|application|applications|for|stay|vacatur|respecting|with|respect|nos?\.|numbers|[IVX]+(?:[–-][A-Z0-9]+)*|\d+[–-]\d+|,|;)"
_LABEL = re.compile(
    rf"(?P<syllabus>syllabus)|(?P<counsel>counsel\b.*|names of counsel|argument for .+|statement of the case|statement of facts)|(?P<court>(?:appendix (?:[A-Z] )?to )?opinion of the court)|(?P<curiam>per curiam)"
    rf"|(?P<statement>statement of (?-i:{_JUSTICES}))|(?P<separate>(?:appendix (?:[A-Z] )?to )?(?:plurality )?opinion of (?-i:{_JUSTICES})|(?-i:{_JUSTICES}),? (?:in chambers|separate opinion)|opinion in chambers)"
    rf"|(?P<other>(?:appendix (?:[A-Z] )?to )?(?:(?-i:{_JUSTICES}),? {_HOW}(?: ?{_HOW})*|(?:dissenting|concurring) opinion ?[:;.] ?(?-i:{_JUSTICES})|(?-i:{_JUSTICES}),? (?:dissenting|concurring)\b.*)|appendix to opinion of (?-i:{_JUSTICES}))",
    re.I,
)
_HEAD = re.compile(r"cite as:|october term|\bv\.? |^in re\b|^ex parte\b|\bterm,? \d{4}|^\d{1,4}$|slip opinion", re.I)
_SLIP_TITLE = "SUPREMECOURTOFTHEUNITEDSTATES"
_MARGIN = re.compile(r"^\W*\d{1,4}\W+(?=\D)|\W*\b\d{1,3} ?U\. ?S\.?\W*$|^\W*\d{1,3} ?U\. ?S\.?\W+(?=\D)")
_TITLE = r"(?:m[a-z][a-z]?\.? )?(?:the )?(?:chief )?justice "
_PERSON = r"(?:the chief justice|" + _TITLE + r"(?P<{0}>[\w’' .-]{{2,30}}?))"
_DELIVERED = re.compile(rf"{_PERSON.format('by')}(?:, justice [\w’' ]+?)*(?:,? and justice [\w’' ]+?)?,? (?:after .{{0,300}}?,? )?(?P<did>delivered|announced|read) (?:the|an|their) (?:following )?(?:opinion|judgment|decision|conclusion)", re.I)
_SEPARATE = re.compile(
    rf"(?P<statement>statement of )?{_PERSON.format('by')},?(?: (?:with )?whom .{{3,250}}?\bjoins?(?: .{{1,120}}?)??,)? ?(?:filed an? .{{0,40}}?|delivered an? .{{0,40}}?)?(?P<how>{_HOW}(?: ?{_HOW})*)\.?", re.I | re.S
)


@dataclass(frozen=True)
class Part:
    """One opinion, or what the reporter wrote before it."""

    kind: str
    by: str = ""

    @property
    def name(self) -> str:
        return SPEAKERS[self.kind] + (f", {self.by}" if self.by else "")

    @property
    def heading(self) -> str:
        """`doubts` reads these headings back: see SPEAKERS."""
        return f"## {SPEAKERS[self.kind]}" + (f" — {self.by}" if self.by else "")


# How each part is called in a saved file.
SPEAKERS = {
    "syllabus": "Syllabus and counsel (by the Reporter of Decisions, no part of the opinion)",
    "argument": "Statement and arguments printed before the opinion (not the Court)",
    "court": "Opinion of the Court",
    "curiam": "Opinion of the Court (per curiam)",
    "plurality": "Plurality opinion (not an opinion of the Court)",
    "concurrence": "Concurrence",
    "judgment": "Concurrence in the judgment",
    "partly": "Opinion concurring in part and dissenting in part",
    "dissent": "Dissent",
    "statement": "Statement of a Justice",
    "separate": "Separate opinion",
    "chambers": "Opinion of one Justice in chambers",
    "mixed": "Two opinions on one page, and the page does not tell where one ends",
    "unknown": "Speaker not told by the print",
    "beside": "Another case on the same page",
    "front": "Title, counsel and summary printed before the opinion (not the Court)",
}
THE_COURT = ("court", "curiam")


def _how(words: str) -> str:
    concurs, dissents = "concurring" in words.lower(), "dissent" in words.lower()
    if concurs and dissents:
        return "partly"
    if dissents:
        return "dissent"
    if concurs:
        return "judgment" if re.search(r"\bin (?:the )?(?:judgments?|result)\b", words, re.I) else "concurrence"
    return "statement"


def _who(words: str) -> str:
    return " ".join(re.sub(r"^\W+|(?<=\w)[,;: ]+$", "", words).split())


def _label(text: str) -> Part | None:
    """The part that a line in the head of a page names."""
    words = _MARGIN.sub("", _MARGIN.sub("", text)).strip(" .,*_—-|•'’")
    # A scan can put a stray letter before it.
    found = _LABEL.fullmatch(words) or _LABEL.fullmatch(words + ".") or _LABEL.fullmatch(re.sub(r"^\S{1,2} ", "", words) + ".")
    if not found or len(words) > 150:
        return None
    kind = found.lastgroup or ""
    if kind == "counsel":
        return Part("argument" if re.match(r"argument|statement", words, re.I) else "syllabus")
    if kind in ("syllabus", "court", "curiam"):
        return Part(kind)
    named = re.search(_JUSTICES, words[re.match(r"(?:.* of |.*[:;.] ?(?=[A-Z]\w+, ))?", words)[0].__len__() if re.match(r"(?:appendix|opinion|statement|plurality|dissenting|concurring)", words, re.I) else 0 :] + ".")
    by = _who(named[0]) if named else ""
    if "chambers" in words.lower():
        return Part("chambers", by)
    if kind == "other":
        return Part(_how(words) if re.search(r"concurring|dissent", words, re.I) else "separate", by)
    return Part("plurality" if words.lower().startswith("plurality") else kind, by)


def _letters_of(by: str) -> str:
    """The names alone, run together: a scan can put a space inside one."""
    return re.sub(r"[^a-z]", "", re.sub(r"\b(?:mr|mrs|me)\b\.?|\bchief\b|\bjust ?i ?c ?e\b|\bc\. ?j\b|\bj ?j?\b|\band\b|\b(?:senior|circuit|district) judges?\b|\bjudges?\b", "", by.lower()))


def _surnames(by: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[^\W\d_](?:[^\W\d_]|[’'])+", by.replace("’", "'")) if w.lower() not in ("and", "jj", "justice", "chief", "circuit", "mr", "the", "judge", "judges", "senior", "district", "joined", "whom", "with")}


def _alike(a: str, b: str) -> bool:
    """Whether two lists of Justices share a name. A scan can read one letter wrongly."""
    if len(x := _letters_of(a)) > 3 and len(y := _letters_of(b)) > 3 and SequenceMatcher(None, x, y).ratio() > 0.8:
        return True
    return any(x == y or min(len(x), len(y)) > 4 and SequenceMatcher(None, x, y).ratio() > 0.8 for x in _surnames(a) for y in _surnames(b))


def _same(a: Part, b: Part) -> bool:
    """Whether a page head means the part that is running. A head can be shorter than the opening line ("Opinion of Kite, J.")."""
    if a.kind == b.kind and (not a.by or not b.by or _alike(a.by, b.by)):
        return True
    if {a.kind, b.kind} <= {"court", "curiam"}:
        return True
    single = {"concurrence", "judgment", "partly", "dissent", "separate", "statement", "chambers"}
    return a.kind in single and b.kind in single and _alike(a.by, b.by)


@dataclass
class Page:
    head: list[str]
    label: Part | None
    body: list[Line]
    small: list[Line]  # its footnotes
    left: float
    new_print: bool  # begins with the title of a slip opinion


def _page(lines: list[Line], usual: float = 0.0) -> Page:
    """usual: the size of the type of the opinions, which tells footnotes from text."""
    lines = [line for line in lines if not re.search(r"PAGES\s+\w*PGT|^\[?\w+\]? \d\d-\d\d-\d\d", line.text)]
    top = 0
    label = None
    for n, line in enumerate(lines[:4]):
        if (label := _label(line.text)) or n and _HEAD.search(lines[0].text) and _label(f"{lines[n - 1].text} {line.text}"):
            label = label or _label(f"{lines[n - 1].text} {line.text}")
            top = n + 1
            break
    if not label and lines and _HEAD.search(lines[0].text):
        top = 1
    head, rest = [line.text for line in lines[:top]], lines[top:]
    end = max((n for n, line in enumerate(rest) if line.size > 0.9 * usual), default=-1) + 1
    body = rest[:end]
    # The margin: the furthest left where a long line begins, so that a stray mark of a scan does not count.
    long = [line.x0 for line in body if line.x1 - line.x0 > 0.6 * max(other.x1 - other.x0 for other in body)]
    left = min(long, default=0.0)
    caption = any(line.text.replace(" ", "") == _SLIP_TITLE for line in rest[:8])
    return Page(head, label, body, rest[end:], left, caption)


# ---------------- the opinion ----------------


@dataclass
class Section:
    part: Part
    paragraphs: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def alone(self) -> bool:
        """Whether it holds one page only, whose speaker is in doubt."""
        return self.part.kind in ("mixed", "unknown", "beside")


@dataclass
class Reading:
    """A decision read from its PDF."""

    sections: list[Section]
    pages: list[tuple[int | None, str, str]]  # printed number, heading of the part, first words
    heads: list[str]
    opening: str  # "Justice Kite delivered the opinion of the Court, in which ..."
    problems: list[str]
    front: str  # all that stands before the first opinion

    @property
    def text(self) -> str:
        out = []
        for s in self.sections:
            out.append(s.part.heading)
            out += s.paragraphs
            if s.notes:
                out += [f"{s.part.heading}: footnotes", *s.notes]
        return "\n\n".join(out)


def _paragraphs(lines: list[Line], left: float, notes: bool = False) -> list[tuple[bool, list[str]]]:
    """(whether it begins here, its lines). A paragraph opens with a line further in, or after a larger gap; a footnote also with its mark."""
    out: list[tuple[bool, list[str]]] = []
    right = max((line.x1 for line in lines), default=0.0)
    steps = sorted(a.y - b.y for a, b in zip(lines, lines[1:]))
    usual = steps[len(steps) // 2] if steps else 0.0
    for n, line in enumerate(lines):
        above = lines[n - 1] if n else None
        inside = line.x0 - left > 4
        begins = inside and (above is None or above.x0 < line.x0 - 4 or above.x0 > line.x0 + 4 or above.x1 < right - 25 or _opens(above.text) or notes and _MARKED.match(line.text)) or above is not None and above.y - line.y > (1.08 if inside else 1.3) * usual
        if begins or not out:
            out.append((begins, [line.text]))
        else:
            out[-1][1].append(line.text)
    return out


# When the decision itself does not show the word whole: "self-/help" keeps its hyphen, "re-/placed" and "purpose-/less" do not.
_STANDS_BEFORE = frozenset("self well ill ex then half all non so-called".split())
_BEGINS = frozenset("a ac ad al an as at be can com con de dis en for fore im in inter mis on out over per pre pro re sub sup to trans un under up with".split())
_SMALL = frozenset("a an and as at by for in of on or the to up".split())  # "face-to-/kind"
_ENDS = frozenset("able age al ally an ance ant ate ed en ence ent er ers ever ful hood ible ic ical ing ion is ism ist ity ize less like ly man ment ments ness or ous self selves ship side some son th tion ty ward wards".split())


class _Joiner:
    """Puts words together that a line end cut. Some files mark the cut with a soft hyphen; in the others a hyphen can be a part of the word."""

    def __init__(self, lines: Iterable[str]) -> None:
        self.words: Counter[str] = Counter()
        for line in lines:
            tokens = line.split()
            whole = tokens[1:-1] if len(tokens) > 2 else []  # the first and the last can be halves
            for t in whole:
                self.words[t.strip(".,;:!?()[]“”‘’\"'").lower()] += 1
        self.parts = {p for w in self.words for p in ([w] if "-" not in w else [])}

    def join(self, a: str, b: str) -> str:
        if a.endswith("\xad"):
            return a[:-1] + b
        cut = re.search(r"([\w’'-]+)-$", a)
        after = re.match(r"[\w’'-]+", b)
        if not cut or not after:
            return a + b if re.search(r"[—–/]$", a) or b[:1] == "—" and a[-1:] != " " else f"{a} {b}"
        first, second = cut[1].lower(), after[0].lower()
        end, start = first.split("-")[-1], second.split("-")[0]
        words = end in self.parts and start in self.parts  # both are words of this decision: "same-/sex"
        together, apart = self.words[first + second], self.words[f"{first}-{second}"]
        if not after[0][0].islower() or cut[1][-1].isdigit():  # "Anglo-/American", "24-/hour"
            keep = True
        elif together != apart:
            keep = apart > together
        elif end != first or start != second:  # "face-to-/face"
            keep = words or end in _SMALL
        else:
            keep = first in _STANDS_BEFORE or words and first not in _BEGINS and second not in _ENDS
        return a + b if keep else a[:-1] + b

    def paragraph(self, lines: list[str]) -> str:
        out = lines[0]
        for line in lines[1:]:
            out = self.join(out, line)
        return out.replace("\xad", "")


def _opens(paragraph: str) -> Part | None:
    """The opinion that a paragraph opens: "Justice Kite, with whom Justice String joins, dissenting." """
    text = re.sub(r"\bJ ?u ?s ?t ?i ?c ?e\b", "Justice", re.sub(r"\^\d+|[*†‡]", "", paragraph).strip())
    if re.fullmatch(r"per curiam\W*", text, re.I):
        return Part("curiam")
    if found := re.fullmatch(rf"({_TITLE}[\w’' .-]{{2,30}}), Circuit Justice\.?", text, re.I):
        return Part("chambers", _who(found[1]))
    if found := _DELIVERED.match(text):
        by = _who(re.split(r",? (?:after .*?)?(?:delivered|announced|read) (?:the|an|their)\b", text, flags=re.I)[0])
        own = re.search(r"(?:delivered|read) the (?:following )?(?:opinion|judgment|decision|conclusion)\b|opinion of the court", text[:700], re.I)
        return Part("court" if own else "plurality", by)
    if len(text) < 500 and (found := _SEPARATE.fullmatch(text)) and (found["statement"] or re.search(r"concurring|dissent|respecting", found["how"], re.I)):
        return Part("statement" if found["statement"] else _how(found["how"]), _who(re.sub(r"^statement of ", "", re.split(r",? (?:with )?whom |,? (?:concurring|dissenting|respecting|filed|delivered)\b", text, flags=re.I)[0], flags=re.I)))
    return None


_MARKED = re.compile(r"\^?(\d{1,2}|[*†‡§]+) ?(?!U\.|F\.|S\.)[A-Z“]")
_NEW_NOTE = re.compile(r"\^?(\d{1,3}|[*†‡§]+)(?=\D)")


def _printed_number(head: list[str]) -> int | None:
    for text in head[:2]:
        if found := re.match(r"(\d{1,4})(?=\D|$)", text) or re.search(r"(?<!\d)(\d{1,4})$", text):
            if not re.search(r"term,? \d{4}$", text, re.I):
                return int(found[1])
    return None


def pages_of(body: bytes, first: int = 0) -> list[list[Line]]:
    """The lines of every page from `first` on."""
    fonts = _Fonts()
    device = _Pages(fonts)
    interpreter = PDFPageInterpreter(fonts, device)
    for n, page in enumerate(PDFPage.get_pages(BytesIO(body))):
        if n >= first:
            interpreter.process_page(page)
    return [_lines(chars) for chars in device.pages]


def read(pages: list[list[Line]], name: str = "") -> Reading:
    """The opinions of one decision. name: the parties, to find where the case begins on a page that it shares with another one."""
    laid = [_page(lines) for lines in pages]
    sizes: Counter[float] = Counter()
    for page in laid:
        if page.label and page.label.kind not in ("syllabus", "argument"):
            for line in page.body:
                if line.text.replace(" ", "") != _SLIP_TITLE:
                    sizes[line.size] += len(line.text)
    # Scans measure one size a little differently from line to line; footnotes can hold more words than the opinion, but never larger ones.
    usual = max((size for size, n in sizes.items() if n > 0.15 * sum(sizes.values())), default=0.0)
    laid = [_page(lines, 0.0 if page.label and page.label.kind == "syllabus" else usual) for lines, page in zip(pages, laid)]
    problems: list[str] = []
    joiner = _Joiner(line.text for p in laid for line in (*p.body, *p.small))
    if laid and any("PRELIMINARY PRINT" in line.text.upper() for line in pages[0]):  # its cover
        laid = laid[1:]
    sections: list[Section] = [Section(Part("syllabus"))]
    index: list[tuple[int | None, str, str]] = []
    opening = ""
    begun = False  # whether an opinion has begun
    labelled = any(p.label for p in laid)
    if not labelled:
        sections = [Section(Part("unknown"))]
        problems.append("the pages do not say whose words they print, so counsel, reporter and Court could not be told apart")
    note_owner = sections[0]
    last_note = 0

    def start(part: Part) -> None:
        if sections[-1].part != part:
            sections.append(Section(part))

    before, after = _shared(laid, name)
    running = sections[0].part  # the opinion that goes on from page to page; a page of its own can stand between
    for n, page in enumerate(laid):
        body = page.body
        if n == 0 and before:
            sections.insert(0, Section(Part("beside"), [joiner.paragraph(x) for _, x in _paragraphs(body[:before], page.left)]))
            body = body[before:]
        rest: list[Line] = []
        if n == len(laid) - 1 and after is not None:
            rest, body = body[after:], body[:after]
        paragraphs = _paragraphs(body, page.left)
        texts = [joiner.paragraph(x) for _, x in paragraphs]
        # A syllabus tells in the same words who delivered what.
        found = [_opens(t) for t in texts] if labelled and not (page.label and page.label.kind == "syllabus") else [None] * len(texts)
        last = next((f for f in reversed(found) if f), None)
        told = None if begun and page.label and page.label.kind in ("syllabus", "argument") else page.label  # the next case, on the last page
        if begun or last or not labelled:
            pass
        elif told and told.kind == "argument":
            running = told
        elif told and told.kind not in ("syllabus", *THE_COURT):  # counsel and briefs stand under the head of the Court too
            running, begun = told, True
        if last and page.new_print:  # a slip opinion begins on a page of its own, with its title above the opening
            running = next(f for f in found if f)
        elif begun and not last and labelled:
            if told is None:
                coming = next((p.label for p in laid[n + 1 :] if p.label), None)
                if coming and not _same(coming, running):
                    sections.append(Section(Part("unknown")))
            elif not _same(named := _named(told, opening), running):
                if not page.new_print:
                    sections.append(Section(Part("mixed", f"{running.name}; {named.name}")))
                running = named
        if not sections[-1].alone or sections[-1].paragraphs or sections[-1].notes:
            start(running)
        lead = sections[-1]
        calls: dict[str, Section] = {}
        for (begins, _), text, opened in zip(paragraphs, texts, found):
            if opened:
                begun = True
                if not opening and opened.kind in ("court", "plurality", "curiam"):
                    opening = text
                running = opened
                start(opened)
            now = sections[-1]
            if not begins and now.paragraphs and not opened:
                now.paragraphs[-1] = joiner.join(now.paragraphs[-1], text)
            else:
                now.paragraphs.append(text)
            for call in re.findall(r"\^(\d{1,3})|([*†‡])", text):
                calls.setdefault(call[0] or call[1], now)
        if last and told and told.kind not in ("syllabus", "argument") and not _same(_named(told, opening), running):  # the opening of a further opinion was not seen
            sections[-1].part = Part("mixed", f"{running.name}; {_named(told, opening).name}")
            running = _named(told, opening)
        for begins, lines in _paragraphs(page.small, min((line.x0 for line in page.small), default=0.0), notes=True):
            text = joiner.paragraph(lines)
            mark = _NEW_NOTE.match(text)
            if begins and mark:
                number = mark[1]
                fits = calls.get(number)
                note_owner = fits or (lead if number.isdigit() and int(number) == last_note + 1 else sections[-1])
                last_note = int(number) if number.isdigit() else last_note
                note_owner.notes.append(f"[Footnote {number}] {text[mark.end():].strip()}")
            elif note_owner.notes and not begins:
                note_owner.notes[-1] = joiner.join(note_owner.notes[-1], text)
            else:
                note_owner.notes.append(text)
        if rest:
            sections.append(Section(Part("beside"), [joiner.paragraph(x) for _, x in _paragraphs(rest, page.left)]))
        index.append((_printed_number(page.head), sections[-1].part.heading[3:], " ".join(" ".join(line.text for line in body[:2]).split()[:9])))
    sections = _merged([s for s in sections if s.paragraphs or s.notes])
    front = "\n".join(p for s in sections if s.part.kind in ("syllabus", "argument", "unknown") for p in (*s.paragraphs, *s.notes))
    whole = "\n".join(p for s in sections for p in (*s.paragraphs, *s.notes))
    if damaged := _DAMAGED.findall(whole):
        problems.insert(0, f"LETTERS MISSING: {len(damaged)} words such as {damaged[0]!r}")
    if WATERMARK.search(whole) or re.search(r"PageProof", whole):
        problems.insert(0, "LETTERS MISSING: the watermark could not be taken out of the lines")
    if any(s.part.kind == "mixed" for s in sections):
        problems.append("on some pages two opinions meet, and the print does not tell where one ends: those pages stand under a heading of their own")
    if any(s.part.kind == "unknown" for s in sections) and labelled:
        problems.append("some pages have no readable head, so it is not known whose words they print")
    return Reading(sections, index, [" | ".join(p.head) for p in laid], opening, problems, front)


def _named(label: Part, opening: str) -> Part:
    """The part a page head names. "Opinion of Kite, J." is a plurality when that Justice announced the judgment."""
    if label.kind == "separate" and opening and re.search(r"announced the judgment|opinion with respect to", opening, re.I):
        openers = _surnames(re.split(r"\b(?:delivered|announced)\b", opening, flags=re.I)[0])
        if _alike(label.by, " ".join(openers)):
            return Part("plurality", label.by)
    if label.kind == "court" and (own := _opens(opening)):
        return Part("court", own.by)
    return label


def _merged(sections: list[Section]) -> list[Section]:
    out: list[Section] = []
    for s in sections:
        if out and out[-1].part == s.part and s.part.kind != "mixed":
            out[-1].paragraphs += s.paragraphs
            out[-1].notes += s.notes
        else:
            out.append(s)
    return out


_CASE_TITLE = re.compile(r"(?=.*[A-Z]{3})[^a-z]*(?:\b(?:et|al|ux|ex|rel|and|the|of)\b[^a-z]*)*\bv[.s]?s?\.? [^a-z]*(?:\b(?:et|al|ux|ex|rel|and|the|of)\b[^a-z]*)*|(?:IN RE|EX PARTE|MATTER OF) [^a-z]+")


def _shared(laid: list[Page], name: str) -> tuple[int, int | None]:
    """(lines of another case above this one on its first page, line of the last page where the next case begins). Old volumes begin a case in the middle of a page."""
    words = {w for w in re.findall(r"[A-Z]{4,}", name.upper())}
    before, after = 0, None
    if laid and words:
        body = laid[0].body
        at = next((n for n, line in enumerate(body) if _CASE_TITLE.fullmatch(line.text) and words & set(re.findall(r"[A-Z]{4,}", line.text))), 0)
        before = at if any(re.search(r"(?:\b[a-z]+[ ,;.]+){4}", line.text) for line in body[:at]) else 0  # and not the title of a volume, in capitals
        body = laid[-1].body if len(laid) > 1 else []
        after = next((n for n, line in enumerate(body) if n > 1 and _CASE_TITLE.fullmatch(line.text) and not words & set(re.findall(r"[A-Z]{4,}", line.text))), None)
        while after and after > 2 and re.search("[A-Z]{3}", body[after - 1].text) and not re.search("[a-z]{2}", body[after - 1].text):  # its title takes several lines
            after -= 1
    return before, after


def page_list(reading: Reading) -> str:
    """Where each printed page begins, for a pin cite. As notes, so that nobody quotes them and no sentence is cut."""
    mark = note("page list")
    rows = [f"{mark}{number or 'page without a number'} ({part}): {words}" for number, part, words in reading.pages if words]
    return "\n".join(["## Where each printed page begins", "", *rows])
