"""PDFs read with PDFium, which is installed with Fazan, when `pdftotext` is missing. And the hyphens at line ends, for both programs.

PDFium gives the words in the order of the file. That can be another order than a reader's, so each page is compared with the places of its lines.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
import html
import io
import math
import re
import threading
from typing import Any
import zlib

CUT = "\ufffe"  # where PDFium found a hyphen at the end of a line
APART = "\ue0f0"  # a space that PDFium put itself between two letters no further apart than others in a word of that line: it can be a heading with spaced letters
UNSURE = "[¬]"  # shown where nothing tells whether a word cut at a line end has a hyphen. A sign that no source prints, and between letters only
_LOCK = threading.Lock()  # PDFium breaks when two threads use it, also for two files


@dataclass(frozen=True)
class Page:
    text: str
    ordered: bool = True  # False: the lines can stand in another order than on the page
    dark: float = 0.0  # percent of the page, when asked for


@dataclass(frozen=True)
class _Line:
    text: str  # with the character that ends it: CUT, a new line, or a space when more follows on the same height
    x0: float
    x1: float
    top: float
    bottom: float  # both count downwards

    def above(self, other: _Line) -> bool:
        return self.bottom <= other.top + 0.3 * min(self.bottom - self.top, other.bottom - other.top)

    def shares_column(self, other: _Line) -> bool:
        return min(self.x1, other.x1) - max(self.x0, other.x0) > 1


@lru_cache(maxsize=2)  # a file is asked for its text, its hyphens and its scans
def read(body: bytes, *, places: bool = False, dark: bool = False) -> tuple[list[Page], str]:
    """(the pages, problem). places: put the lines in the order of a reader, and say where that is not certain."""
    import pypdfium2
    with _LOCK:
        try:
            doc = pypdfium2.PdfDocument(body)
        except pypdfium2.PdfiumError as exc:
            return [], f"this PDF cannot be opened ({exc})"
        try:
            return [_page(doc, n, places, dark) for n in range(len(doc))], ""
        except pypdfium2.PdfiumError as exc:
            return [], f"a page of this PDF cannot be read ({exc})"
        finally:
            doc.close()  # here and not when Python cleans up, which could be in another thread


@dataclass(frozen=True)
class Piece:
    """Letters that stand together on one line, with the spaces that are typed in the file and no others."""

    text: str
    x0: float
    x1: float
    y: float  # the line they stand on, counted upwards


@lru_cache(maxsize=2)
def pieces(body: bytes) -> tuple[list[list[Piece]], str]:
    """(the pieces of each page in the order of the file, problem). For texts with words set in spaced letters: other programs take a wide
    gap for a space and cut such a word into its letters. Where a gap is wider than any space the line is cut into two pieces."""
    import ctypes
    import pypdfium2
    from pypdfium2 import raw
    out: list[list[Piece]] = []
    with _LOCK:
        try:
            doc = pypdfium2.PdfDocument(body)
        except pypdfium2.PdfiumError as exc:
            return [], f"this PDF cannot be opened ({exc})"
        left, right, low, high, x, y = (ctypes.c_double() for _ in range(6))
        try:
            for n in range(len(doc)):
                page = doc[n]
                words = page.get_textpage()
                found: list[Piece] = []
                letters, at = "", (0.0, 0.0, 0.0)
                for i in range(raw.FPDFText_CountChars(words)):
                    code = raw.FPDFText_GetUnicode(words, i)
                    if raw.FPDFText_IsGenerated(words, i) == 1 or code in (10, 13):
                        continue
                    letter = {0: "\ufffd", 2: "-", 0xFFFE: "-"}.get(code) or chr(code)
                    if not raw.FPDFText_GetCharBox(words, i, left, right, low, high) or not raw.FPDFText_GetCharOrigin(words, i, x, y):
                        continue
                    if letter.isspace():
                        letters += " " if letters else ""
                        continue
                    if letters and (abs(y.value - at[2]) > 1.5 or not -1 < left.value - at[1] < 6):
                        found.append(Piece(letters.rstrip(), *at))
                        letters = ""
                    at = (at[0] if letters else left.value, right.value, y.value)
                    letters += letter
                if letters.strip():
                    found.append(Piece(letters.rstrip(), *at))
                out.append(found)
                words.close()
                page.close()
        except pypdfium2.PdfiumError as exc:
            return [], f"a page of this PDF cannot be read ({exc})"
        finally:
            doc.close()
    return out, ""


def damage(body: bytes) -> str:
    """What is broken in a PDF. PDFium reads the rest and says nothing. pdfminer comes with pdfplumber."""
    from pdfminer.pdfdocument import PDFDocument
    from pdfminer.pdfpage import PDFPage
    from pdfminer.pdfparser import PDFParser
    from pdfminer.ascii85 import ascii85decode, asciihexdecode
    from pdfminer.lzw import lzwdecode
    from pdfminer.pdftypes import PDFStream, resolve1
    from pdfminer.runlength import rldecode
    unpack = {"ASCII85Decode": ascii85decode, "A85": ascii85decode, "ASCIIHexDecode": asciihexdecode, "AHx": asciihexdecode, "LZWDecode": lzwdecode, "LZW": lzwdecode, "RunLengthDecode": rldecode, "RL": rldecode}
    try:
        doc = PDFDocument(PDFParser(io.BytesIO(body)), fallback=False)
        for n in {n for table in doc.xrefs for n in table.get_objids() if table.get_pos(n)[0] is None}:  # the others are inside of these
            part = doc.getobj(n)
            kind = {getattr(resolve1(part.get(k)), "name", "") for k in ("Type", "Subtype")} if isinstance(part, PDFStream) else {"no data"}
            if kind & {"no data", "Image", "Metadata", "XRef"} or (data := part.rawdata) is None:  # the last is never encrypted, and was read already
                continue
            data = part.decipher(part.objid, part.genno, data, part.attrs) if part.decipher else data
            packed = resolve1(part.get("Filter")) or []  # not get_filters(), which leaves out those without parameters
            for name in (getattr(resolve1(x), "name", str(x)) for x in (packed if isinstance(packed, list) else [packed])):
                if name in ("FlateDecode", "Fl"):
                    flate = zlib.decompressobj()
                    data = flate.decompress(data)
                    if not flate.eof:
                        return f"part {n} of the file ends too early"
                elif name in unpack:
                    data = unpack[name](data)
                else:
                    return f"part {n} of the file is packed in a way that is not known here ({name})"
        for page in PDFPage.create_pages(doc):
            if not all(isinstance(resolve1(part), PDFStream) for part in page.contents):
                return "the words of a page are missing"
    except Exception as exc:  # any fault of a broken file
        return f"{type(exc).__name__}: {exc}"[:200]
    return ""


def _page(doc: Any, n: int, places: bool, dark: bool) -> Page:
    from pypdfium2 import raw
    page = doc[n]
    words = page.get_textpage()
    try:
        text, count = words.get_text_range(), words.count_chars()
        if len(text) != count:  # it leaves out letters that the file does not tell
            text = "".join(chr(code) if (code := raw.FPDFText_GetUnicode(words, i)) else "\ufffd" for i in range(count)).replace("\x02", CUT)
        ordered = True
        if places:
            lines, aside = _lines(words, text)
            lines, ordered = arrange(lines)
            text = "".join(line.text for line in [*lines, *aside])
        shade = 0.0
        if dark:
            picture = page.render(scale=20 / 72, grayscale=True)
            dots = bytes(picture.buffer)
            shade = 100 * sum(dot < 170 for dot in dots) / len(dots) if dots else 0.0
            picture.close()
    finally:
        words.close()
        page.close()
    text = text.encode("utf-16", "surrogatepass").decode("utf-16", "replace").replace("\r\n", "\n")
    return Page(text.replace(UNSURE, "(¬)"), ordered, shade)


# ---------------- the order of the lines ----------------


def _lines(words: Any, text: str) -> tuple[list[_Line], list[_Line]]:
    """(the lines in the order of the file, those that stand turned beside them, such as a stamp in the margin)."""
    from pypdfium2 import raw
    found = [(m, int(raw.FPDFText_GetCharAngle(words, m.start() + len(m[1]) - len(m[1].lstrip())) / 1.5707 + 0.5) % 4) for m in re.finditer(rf"([^\r\n{CUT}]*)(\r\n|[\r\n{CUT}]|$)", text) if m[1].strip()]
    text = text.replace(APART, " ")
    usual = max(range(4), key=lambda a: sum(len(m[1]) for m, turned in found if turned == a))

    def box(i: int, turned: int) -> tuple[float, float, float, float]:
        x0, y0, x1, y1 = words.get_charbox(i, loose=True)
        return ((x0, -y1, x1, -y0), (-y1, -x1, -y0, -x0), (-x1, y0, -x0, y1), (y0, x0, y1, x1))[turned]

    def noted(word: str, at: int, turned: int) -> str:
        """The first word of a line, with a space behind the small raised number of a footnote: "101Employees"."""
        for n in range(1, len(digits[0]) + 1 if (digits := re.match(r"\d{1,3}", word)) else 0):
            (_, top, _, bottom), (_, next_top, _, next_bottom) = box(at + n - 1, turned), box(at + n, turned) if n < len(word) else (0, 0, 0, 0)
            tall = next_bottom - next_top
            if bottom - top < 0.88 * tall and next_bottom - bottom > 0.2 * tall:
                return f"{word[:n]} {word[n:]}" if re.match(r"\d|[^\W\d_]{2}", word[n:]) else word
        return word

    def closed(start: int, line: str, turned: int) -> str:
        """The line with APART for each space that may stand inside a word."""
        gap = lambda i, j: box(start + j, turned)[0] - box(start + i, turned)[2]  # noqa: E731
        spaces = [m.start() for m in re.finditer(r"(?<=\S) (?=\S)", line)]
        own = [n for n in spaces if raw.FPDFText_IsGenerated(words, start + n) == 1 and line[n - 1].isalpha() and line[n + 1].isalpha()]
        if not own or len(own) == len(spaces):
            return line  # only beside a space of the file itself can another one be called too narrow
        room = 0.6 * min(gap(n - 1, n + 1) for n in spaces if n not in own)
        letters = [gap(m.start(), m.start() + 1) for m in re.finditer(r"[^\W\d_](?=[^\W\d_])", line)]
        near = {n for n in own if 0 <= gap(n - 1, n + 1) < room and gap(n - 1, n + 1) <= 1.1 * max(letters, default=room)}
        return "".join(APART if n in near else c for n, c in enumerate(line))

    out: tuple[list[_Line], list[_Line]] = [], []
    for whole, turned in found:
        parts: list[list[Any]] = []
        line = closed(whole.start(), whole[1], turned)
        for word in re.finditer(rf"[^\s{APART}]+", line):
            a, b = box(whole.start() + word.start(), turned), box(whole.start() + word.end() - 1, turned)
            x0, top, x1, bottom = min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])
            said = noted(word[0], whole.start() + word.start(), turned) if not re.search(r"\w", line[: word.start()]) else word[0]
            if parts and 0 <= x0 - parts[-1][3] < 1.2 * (bottom - top):
                parts[-1][0] += (APART if line[word.start() - 1] == APART else " ") + said
                parts[-1][2:] = [min(parts[-1][2], top), max(parts[-1][3], x1), max(parts[-1][4], bottom)]
            else:
                parts.append([said, x0, top, x1, bottom])
        for n, (said, x0, top, x1, bottom) in enumerate(parts):
            out[turned != usual].append(_Line(said + (" " if n + 1 < len(parts) else CUT if whole[2] == CUT else "\n"), x0, x1, top, bottom))
    return out


def arrange(lines: list[_Line]) -> tuple[list[_Line], bool]:
    """(the lines as a reader takes them, whether that is certain). What stands apart at the top or the bottom of the page goes there."""
    some = list(range(len(lines)))
    top = _apart(some, lines, False)
    some = [n for n in some if n not in top]
    end = _apart(some, lines, True)
    order, sure = _order([n for n in some if n not in end], lines)
    out = [lines[n] for n in (*top, *order, *end)]
    for n, (a, b) in enumerate(zip(out, out[1:])):
        if a.text.endswith(" ") and b.x0 < a.x1:
            out[n] = replace(a, text=a.text[:-1] + "\n")
        elif re.search(rf"\d[{CUT}-]\s*$", a.text) and not (a.shares_column(b) and 0 < b.bottom - a.bottom < 2.5 * (a.bottom - a.top)):
            out[n] = replace(a, text=re.sub(r"\W+$", "", a.text) + "-\n\n")  # the number that comes next can be another one
    return out, sure


def _apart(some: list[int], lines: list[_Line], bottom: bool) -> list[int]:
    """The header or the footer of a page: at most four rows in its outer eighth, with an empty strip between them and the rest."""
    if not some:
        return []
    near = (lambda n: -lines[n].bottom) if bottom else (lambda n: lines[n].top)  # how far from the edge a line begins and ends
    far = (lambda n: -lines[n].top) if bottom else (lambda n: lines[n].bottom)
    inward = sorted(some, key=near)
    edge, last = near(inward[0]), max(map(far, some))
    reached = edge
    for i, n in enumerate(inward):
        height = lines[n].bottom - lines[n].top
        if i and near(n) - reached > 0.8 * height and reached - edge < min((last - edge) / 8, 4.5 * height):
            found = sorted(inward[:i])
            wide = _width(some, lines)
            for run in _runs(found, some):
                # The heading or the last paragraph of a column can stand apart too. The file has those in the middle, and they are narrow.
                if run[0] != some[0] and run[-1] != some[-1] and _width(run, lines) < 0.6 * wide:
                    return []
            return [m for row in _rows(found, lines) for m in row]
        reached = max(reached, far(n))
    return []


def _width(some: list[int], lines: list[_Line]) -> float:
    return max((lines[n].x1 for n in some), default=0) - min((lines[n].x0 for n in some), default=0)


def _runs(part: list[int], some: list[int]) -> list[list[int]]:
    """The pieces of `part` that `some` has without a break."""
    after = dict(zip(some, some[1:]))
    runs: list[list[int]] = []
    for n in part:
        if runs and after.get(runs[-1][-1]) == n:
            runs[-1].append(n)
        else:
            runs.append([n])
    return runs


def _order(some: list[int], lines: list[_Line]) -> tuple[list[int], bool]:
    blocks, columns = _blocks(some, lines)
    wanted = [n for block in blocks for n in block]
    if _side_by_side(blocks, some, lines):
        return some, False
    if wanted == some or not columns and not _goes_back(some, lines):
        return some, not _broken(some, lines)  # nothing is told before what stands over it
    # Columns are certain when the file has most of each in one piece; the rows of a table go across.
    whole = all(2 * max(map(len, _runs(block, some))) >= len(block) if columns and len(block) > 3 else len(_runs(block, some)) == 1 for block in blocks)
    return (wanted, True) if whole and not _broken(wanted, lines) else (some, False)


def _goes_back(some: list[int], lines: list[_Line]) -> bool:
    """Whether a line is told before one that stands over it. The notes in the margin of a law can come in any order, each in one piece."""
    note = _notes(some, lines)
    for i, a in enumerate(some):
        for b in some[i + 1 :]:
            if lines[b].above(lines[a]) and lines[a].shares_column(lines[b]) and not (a in note and b in note and lines[a].top - lines[b].bottom > 0.5 * (lines[a].bottom - lines[a].top)):
                return True
    return False


def _side_by_side(blocks: list[list[int]], some: list[int], lines: list[_Line]) -> bool:
    """Whether running text stands beside other text in two rows or more: short columns or a table, and nothing tells which."""
    note = _notes(some, lines)
    rows = 0
    for block in blocks:
        text = [n for n in block if len(re.findall(r"[^\W\d_]{2,}", lines[n].text)) > 1 and n not in note]
        rows += sum(len(row) > 1 for row in _rows(text, lines))
    return rows > 1


def _broken(some: list[int], lines: list[_Line]) -> bool:
    """Whether running text from beside a line comes between it and the line right under it."""
    text = [len(re.findall(r"[^\W\d_]{2,}", lines[n].text)) > 1 for n in some]
    for i, (a, b) in enumerate(zip(some, some[1:])):
        x, y = lines[a], lines[b]
        if text[i] and text[i + 1] and not x.shares_column(y) and any(lines[c].shares_column(x) and x.above(lines[c]) and lines[c].top - x.bottom < 0.8 * (x.bottom - x.top) for c in some[i + 2 : i + 6]):
            return True
    return False


def _notes(some: list[int], lines: list[_Line]) -> set[int]:
    """The lines that stand in the margin beside the text."""
    texts = sorted((n for n in some if lines[n].x1 - lines[n].x0 > 0.4 * _width(some, lines)), key=lambda n: lines[n].x0)
    left = lines[texts[len(texts) // 10]].x0 if texts else -math.inf
    right = max((lines[n].x1 for n in texts), default=math.inf)
    narrow = 0.25 * _width(some, lines)
    return {n for n in some if lines[n].x1 - lines[n].x0 < narrow and (lines[n].x0 > right - 2 or lines[n].x1 < left + 2 and re.search(r"[^\W\d_]{3}", lines[n].text))}  # a number before a text is part of it


def _rows(some: list[int], lines: list[_Line]) -> list[list[int]]:
    middle = lambda n: (lines[n].top + lines[n].bottom) / 2  # noqa: E731
    rows: list[list[int]] = []
    for n in sorted(some, key=middle):
        if rows and middle(n) - middle(rows[-1][0]) < 0.5 * min(lines[m].bottom - lines[m].top for m in (n, rows[-1][0])):
            rows[-1].append(n)
        else:
            rows.append([n])
    return [sorted(row, key=lambda n: lines[n].x0) for row in rows]


def _blocks(some: list[int], lines: list[_Line]) -> tuple[list[list[int]], bool]:
    """(the lines in pieces that are read one after the other, whether there are columns among them)."""
    some = sorted(some, key=lambda n: lines[n].top + lines[n].bottom)
    gap = _gap(some, lines)
    if gap is None:
        return _rows(some, lines), False
    out: list[list[int]] = []
    part: list[int] = []
    for n in [*some, -1]:
        if n >= 0 and not lines[n].x0 < gap < lines[n].x1:
            part.append(n)
            continue
        sides = [m for m in part if lines[m].x1 <= gap], [m for m in part if lines[m].x0 >= gap]
        for side in sides if all(sides) else [part]:
            pieces = _blocks(side, lines)[0] if side else []
            out += [[m for piece in pieces for m in piece]] if all(sides) and _gap(side, lines) is None else pieces
        out += [[n]] if n >= 0 else []
        part = []
    return out, True


def _gap(some: list[int], lines: list[_Line]) -> float | None:
    """Where the space between two columns of running text is. Narrow notes in the margin and the short cells of a table are no columns."""
    wide = _width(some, lines)
    best, found = 3, None
    for start, times in Counter(round(lines[n].x0) for n in some).items():
        if times < 4:
            continue
        at = start - 1.5
        left, right = [lines[n] for n in some if lines[n].x1 <= at], [lines[n] for n in some if lines[n].x0 >= at]
        if min(len(left), len(right)) < 4 or min(sorted(x.x1 - x.x0 for x in side)[len(side) // 2] for side in (left, right)) < 0.2 * wide:
            continue
        ends = [x.bottom for x in right]  # sorted, since `some` runs down the page
        beside = sum((i := bisect_left(ends, x.top + 1)) < len(right) and right[i].top < x.bottom - 1 for x in left)
        if beside > best:
            best, found = beside, min([at, *(lines[n].x0 - 1.5 for n in some if lines[n].x0 > max(x.x1 for x in left if x.x1 - x.x0 >= 0.2 * wide))])
    return found


# ---------------- hyphens at line ends ----------------

_WORD = r"[^\W_]+"
_AND = frozenset("and or und oder bzw. et ou y e o u i en of".split())
_AT_END = re.compile(rf"([^\s{CUT}]*[^\s{CUT}-])( ?)(?:{CUT}|-(?= ?\n(?!\n)))\s*(?=([^\s{CUT}]+))")
_PIECES = re.compile(rf"[^\W\d_]+(?:{APART}[^\W\d_]+)+")
_SIGNED = re.compile(rf"[^\W\d_]+(?:{re.escape(UNSURE)}[^\W\d_]+)*")
_NO_LETTER = re.compile(r"[\s\u00ad-]")
# A hyphen after these can make another word of the same letters: "re-sign" and "resign", "co-op" and "coop".
_FRONT = frozenset("re co pre pro ex over under extra".split())


class Hyphens:
    """Tells of a word that a line end cut whether its hyphen belongs to it, by the other words of the same document."""

    def __init__(self, texts: list[str]) -> None:
        joined = "\n".join(texts)
        whole = re.sub(rf"\S*(?:{CUT}|[\u00ad-]\n)\s*\S*", " ", _PIECES.sub(" ", joined)).lower()
        self.words = set(re.findall(_WORD, whole))
        self.sorted = sorted(self.words)
        self.pairs = set(re.findall(rf"(?=(?<![^\W_])({_WORD})-({_WORD}))", whole))
        self.pairs_begin = {(a, b[:3]) for a, b in self.pairs}

    def whole(self, pieces: re.Match[str]) -> str:
        """"S" and "ubsection" as one word, when the document has that word elsewhere and does not have one of the pieces."""
        found = pieces[0].lower().split(APART)
        one = len("".join(found)) > 2 and "".join(found) in self.words and (any(p not in self.words for p in found) or all(len(p) == 1 for p in found))
        return pieces[0].replace(APART, "" if one else " ")

    def between(self, before: str, after: str) -> str:
        """What stands between the two halves: a hyphen, nothing or, when nothing tells, UNSURE."""
        if before[-1].isdigit() and after.lower() in _AND:
            return "- "  # "in 24-/and 48-hour periods"
        if not before[-1].isalpha() or not after[0].isalpha() or before[-1].islower() and after[0].isupper():
            return "-"  # no word is cut there: "10-/20", "(1)-/(3)", "non-/Member"
        a, b = re.findall(_WORD, before)[-1].lower(), re.findall(_WORD, after)[0].lower()
        if a in _FRONT:
            return UNSURE
        joined, apart = a + b in self.words, (a, b) in self.pairs
        if not joined and not apart and len(b) > 2:  # another form of the word can show it: "arrangement" for "arrange-/ments"
            begin = (a + b)[: len(a) + 3]
            n = bisect_left(self.sorted, begin)
            joined, apart = n < len(self.sorted) and self.sorted[n].startswith(begin), (a, b[:3]) in self.pairs_begin
            if joined and a in self.words and b in self.words:  # "alpha" and "methylphenethylamine", which "alphamethadol" does not join
                return UNSURE
        return "-" if apart and not joined else "" if joined and not apart else UNSURE

    def settled(self, text: str) -> str:
        """A text that PDFium read, without its own signs, and with UNSURE where nothing tells."""
        def put(m: re.Match[str]) -> str:
            if m[2]:
                return f"{m[1]} - "
            if m[1][-1].isalpha() and m[3][0].isdigit() or not re.search(_WORD, m[3]):  # the number of a paragraph can stand there: "produc-/14 tion"
                return f"{m[1]}-\n"
            return m[1] + self.between(m[1], m[3])
        return _AT_END.sub(put, _PIECES.sub(self.whole, text).replace(APART, " ")).replace(CUT, "-\n")

    def restored(self, text: str, blocks: list[list[str]]) -> tuple[str, bool]:
        """(a page that `pdftotext` read, with the hyphens that it dropped at line ends, whether that is certain). blocks: the same page from `lines_of`.
        A hyphen that it kept is never taken out: at most UNSURE stands there.

        Both have the same letters in the same order, so the letters before a line end are counted to find its place."""
        text = text.replace(UNSURE, "(¬)")
        at = [n for n, c in enumerate(text) if not _NO_LETTER.match(c)]
        lines = [(line.replace(UNSURE, "(¬)"), n) for n, block in enumerate(blocks) for line in block]
        letters = [_NO_LETTER.sub("", line) for line, _ in lines]
        if "".join(text[n] for n in at) != "".join(letters):
            return text, False
        out, done, count, whole = [], 0, 0, True
        for n, (line, block) in enumerate(lines):
            count += len(letters[n])
            if not line.endswith("-"):
                continue
            follows, its_block = lines[n + 1] if n + 1 < len(lines) else ("", -1)
            start, stop = at[count - 1] + 1 if count else 0, at[count] if count < len(at) else len(text)
            found, ends, begins = text[start:stop].count("-"), len(line) - len(line.rstrip("-")), re.match(r"[\s-]*", follows)[0]
            if start < done or not letters[n] or follows and not letters[n + 1] or found not in (ends + begins.count("-"), ends + begins.count("-") - 1):
                whole &= found >= ends  # a line of signs only
                continue
            dropped, before = found < ends + begins.count("-"), line.rstrip("-")
            if before.endswith(" "):
                said = f" {'-' * ends} {begins}"
            elif ends > 1 or " " in begins or not follows or its_block != block and not (before[-1].isalpha() and follows[0].isalpha()):
                if not dropped:
                    continue
                said = f"{'-' * ends}\n{begins}"  # what stands behind it need not go on from here
            else:
                said = self.between(before.split()[-1], follows.split()[0])
                said = (said if said or dropped else UNSURE) + begins
            out += [text[done:start], said]
            done = stop
        return "".join(out) + text[done:], whole


class Cuts:
    """The words of a PDF that have UNSURE in them. A reader looks for days and headings in what `plain` gives, where such a word stands whole, and
    prints what can be quoted with `shown`, which puts the sign back."""

    def __init__(self) -> None:
        self.words: list[str] = []
        self.signed: list[str] = []  # the same words, with the sign
        self.cut: set[str] = set()

    def plain(self, text: str) -> str:
        found = [*_SIGNED.findall(text), "", "", ""]
        self.signed += found
        self.words += [w.replace(UNSURE, "") for w in found]
        self.cut |= {w.replace(UNSURE, "") for w in found if UNSURE in w}
        return text.replace(UNSURE, "")

    def shown(self, words: str) -> str:
        """These words with the signs, each where the same words stand around it in the text."""
        own = _SIGNED.findall(words)
        if self.cut.isdisjoint(own):
            return words
        around = lambda some, n: (some[max(0, n - 3) : n], some[n + 1 : n + 4])  # noqa: E731
        n = iter(range(len(own)))

        def put(m: re.Match[str]) -> str:
            here = next(n)
            if m[0] not in self.cut:
                return m[0]
            same = [i for i, word in enumerate(self.words) if word == m[0]]
            beside = [i for i in same if any(a and a == b for a, b in zip(around(self.words, i), around(own, here)))]
            return next((self.signed[i] for i in beside or same if UNSURE in self.signed[i]), m[0])
        return _SIGNED.sub(put, words)


def lines_of(layout: str) -> list[list[list[str]]]:
    """The lines of each block of each page in what `pdftotext -bbox-layout` prints: in its usual order, and with their hyphens."""
    return [
        [[" ".join(html.unescape(word) for word in re.findall(r"<word [^>]*>(.*?)</word>", line, re.S)) for line in re.findall(r"<line .*?</line>", block, re.S)] for block in re.findall(r"<block .*?</block>", page, re.S)]
        for page in re.split(r"<page ", layout)[1:]
    ]
