"""The PDFs of the collection of Zürich (LS), read by the places and sizes of their letters.

Every page since 2003 is set alike. The header reaches from one side of the text column to the other. The titles of the provisions stand
beside the column in small type. A raised number with a space before it counts a paragraph; one that touches a word leads to a note at
the end. The note names the act that made the change and its first day. A page that is set in another way is said to be unsure.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from fazan import _law, pdfium
from fazan.ch_cantons import _SUPER, Change, Unit, covers, key_of

NOT_READ = "[the words are only in the PDF]"
BODY, SMALL, RAISED = 8.7, 8.2, 6.2  # heights of a line of the text; small type and raised numbers stay under the other two
WIDE = 14.0  # a wider space than any between two words of a line
_HEAD = re.compile(r"(§§?\s?|Art\.\s?)(\d+(?:\s?(?:bis|ter|quater|quinquies|sexies)(?!\w)|\s?[a-z](?![\w.]*\w))?(?:\s?[–-]\s?\d+(?:\s?[a-z](?!\w))?)?)\.?(?=\s|$)")
_ITEM = re.compile(r"(?:[a-z]{1,2}(?:bis|ter|quater)?[.)]|\d{1,2}(?:bis|ter)?[.)]|[–—-])(?=\s|$)")
_LEVELS = (re.compile(r"\w+ter Teil\b|Teil \w+|\d+\. Teil\b|[IVX]+\. Teil\b"), re.compile(r"\w+(?:ter|tes) (?:Abschnitt|Kapitel|Titel)\b|\d+\. (?:Abschnitt|Kapitel|Titel)\b"), re.compile(r"(?:[A-Z]|[IVX]+|\d+)\. "))
_LATER = re.compile(r"(?:Übergangs|Schluss|Inkraft)\w*.*\b(?:Änderung|Gesetz|vom|gemäss|zum|zur)\b|Übergangsbestimmung(?:en)?$|Anhang\b|Anhänge\b", re.I)
_STAMP = re.compile(r"(\d{1,2})\. ?(\d{1,2})\. ?(\d\d) ?[-–] ?(\d{1,3})$")
_PAIRED = re.compile(r"(?:lich|sch|ig|al|iv|ell|är|nicht|halb|links|rechts|alt|neu)$", re.I)
STARTED = "in force"  # what a note says that tells a first day and no change
WAITS = re.compile(r"\bnoch nicht in Kraft\b|\bnicht in Kraft (?:gesetzt|getreten)\b", re.I)
_KIND = re.compile(r"(Eingefügt|Fassung|Aufgehoben|Nummerierung|Geändert|Berichtigt|Ergänzt|Titel|Wortlaut|Bezeichnung|Ausdruck)", re.I)


@dataclass
class Row:
    """A line of the text column: its words, and where they begin."""

    text: str
    x: float  # from the left side of the column
    bold: bool  # its first letter
    small: bool
    number: str = ""  # of a paragraph
    refs: tuple[str, ...] = ()  # the notes that it leads to
    after: float = 0.0  # where the words behind the first one begin
    cut: bool = False  # the line ends inside a word
    table: bool = False
    y: float = 0.0
    tall: float = BODY
    wordy: int = 0  # the pieces with words, where wide spaces part it
    fault: str = ""


@dataclass
class _Letter:
    char: str
    x0: float
    x1: float
    y: float
    tall: float
    bold: bool
    space: bool = False  # before it
    tight: bool = False  # only a raised number stood between it and the letter before


@dataclass
class Page:
    rows: list[Row] = field(default_factory=list)
    margin: list[tuple[float, str, bool]] = field(default_factory=list)
    stamp: tuple[str, int] | None = None
    fault: str = ""


def _letters(page: Any) -> list[_Letter]:
    import ctypes
    from pypdfium2 import raw
    words = page.get_textpage()
    try:
        out: list[_Letter] = []
        space = False
        x, y = ctypes.c_double(), ctypes.c_double()
        for n in range(words.count_chars()):
            code = raw.FPDFText_GetUnicode(words, n)
            char = chr(code) if code else "\ufffd"
            if raw.FPDFText_IsGenerated(words, n) == 1 or char.isspace():
                space = True
                continue
            x0, y0, x1, y1 = words.get_charbox(n, loose=True)
            raw.FPDFText_GetCharOrigin(words, n, x, y)
            if abs(raw.FPDFText_GetCharAngle(words, n)) > 0.1:
                y0 = y1 - 1.0  # turned: with this height its line is told as one of small signs
            out.append(_Letter("\ufffe" if char == "\x02" else char, x0, x1, y.value, y1 - y0, raw.FPDFText_GetFontWeight(words, n) >= 600, space))
            space = False
        return out
    finally:
        words.close()


def _lines(letters: list[_Letter]) -> list[list[_Letter]]:
    """The letters by line, from the top. A raised number goes to the line under it."""
    base = sorted((c for c in letters if c.tall >= RAISED), key=lambda c: -c.y)
    lines: list[list[_Letter]] = []
    for c in base:
        if lines and abs(lines[-1][0].y - c.y) < 1.2:
            lines[-1].append(c)
        else:
            lines.append([c])
    for c in (c for c in letters if c.tall < RAISED):
        near = [line for line in lines if 0.8 < c.y - line[0].y < 4.5]
        # Text and margin can stand on lines a little apart: the number goes to the one with a letter beside it.
        best = min(near, key=lambda line: min(min(abs(c.x0 - k.x1), abs(k.x0 - c.x1)) for k in line), default=None)
        if best is None:
            lines.append([c])
        else:
            best.append(c)
    for line in lines:
        line.sort(key=lambda c: c.x0)
    return sorted(lines, key=lambda line: -next((c.y for c in line if c.tall >= RAISED), line[0].y))


def _pieces(line: list[_Letter]) -> list[list[_Letter]]:
    out: list[list[_Letter]] = []
    for c in line:
        if out and c.x0 - out[-1][-1].x1 < WIDE:
            out[-1].append(c)
        else:
            out.append([c])
    return out


def _said(letters: list[_Letter]) -> str:
    out = ""
    for before, c in zip([None, *letters], letters):
        out += (" " if before and not c.tight and (c.space or c.x0 - before.x1 > 1.5) and c.x0 - before.x1 > 0.4 else "") + c.char
    return out


def _row(line: list[_Letter], left: float) -> Row:
    """One line of the column, with its raised numbers told apart."""
    plain: list[_Letter] = []
    refs: list[str] = []
    number, run = "", []
    first = line[0].x0
    marks: list[tuple[int, list[_Letter]]] = []
    for c in line:
        if c.tall >= RAISED:
            plain.append(c)
            run = []
        elif run and c.x0 - run[-1].x1 < 2.0:
            run.append(c)
        else:
            run = [c]
            marks.append((len(plain), run))
    for at, found in sorted(marks, key=lambda m: -m[0]):
        said = "".join(c.char for c in found)
        before = plain[at - 1] if at else None
        apart = before is None or found[0].x0 - before.x1 > 2.0
        if re.fullmatch(r"\d{1,2}(?:bis|ter|quater|quinquies|sexies|septies|octies)?", said) and apart and not number and (before is None or _HEAD.fullmatch(_said(plain[:at]))):
            number = said
        elif re.fullmatch(r"\d{1,3}(?:[,;]?\d{1,3})*[,;]?", said) and not (re.search(r"(?:^|\W)[kcdm]?m$", _said(plain[:at])) and said in ("2", "3")):
            refs += re.findall(r"\d{1,3}", said)[::-1]
            if at < len(plain) and not plain[at].space and plain[at].x0 - found[-1].x1 < 1.5:
                plain[at].tight = True
        else:  # the exponent of a unit, or a raised letter
            plain[at:at] = [_Letter(c.char.translate(_SUPER), c.x0, c.x1, plain[0].y if plain else c.y, BODY, False, c.space) for c in found]
    text = re.sub(r"(?<=\w)-$", "\ufffe", _said(plain))
    pieces = [p for p in _pieces(plain) if p]
    said = [_said(p) for p in pieces]
    if len(said) > 1 and (_ITEM.fullmatch(said[0]) or _HEAD.fullmatch(said[0])):
        said = [" ".join(said[:2]), *said[2:]]
    words = re.match(r"\S+\s+", text)
    count = len(re.sub(r"\s", "", words[0])) if words else 0
    tall = sorted(c.tall for c in plain)[len(plain) // 2] if plain else 0.0
    return Row(
        text.rstrip("\ufffe"), first - left, bool(plain) and plain[0].bold, bool(plain) and tall < SMALL, number, tuple(refs[::-1]),
        plain[count].x0 - left if count < len(plain) else 0.0, text.endswith("\ufffe"), len(said) > 1, plain[0].y if plain else line[0].y, tall,
        sum(len(re.findall(r"[^\W\d_]{3,}", p)) > 1 for p in said),
    )


def read_page(page: Any, number: str) -> Page:
    lines = _lines(_letters(page))
    if len(lines) < 2:
        return Page(fault="a page without words")
    head, *lines = lines
    title = _said(head)
    if number not in title.split() or head[-1].x1 - head[0].x0 < 200:
        return Page(fault="a page without the usual header")
    left, right = head[0].x0, head[-1].x1
    out = Page()
    foot = _said(lines[-1])
    if re.search(r"(?:^|\s)\d+$|^\d+(?:\s|$)", foot):
        for piece in _pieces(lines.pop()):
            if m := _STAMP.search(_said(piece)):
                out.stamp = f"20{m[3]}{int(m[2]):02}{int(m[1]):02}", int(m[4])
    for line in lines:
        beside = [c for c in line if c.x1 < left - 2 or c.x0 > right + 2]
        column = [c for c in line if not (c.x1 < left - 2 or c.x0 > right + 2)]
        if beside:
            told = _said([c for c in beside if c.tall >= RAISED])
            # The raised numbers of the margin lead to notes on the title alone.
            out.margin.append((beside[0].y, told.rstrip("\ufffe"), told.endswith("\ufffe")))
        if any(c.tall >= RAISED for c in column):
            out.rows.append(_row(column, left))
        elif column:
            out.rows.append(Row("", 0.0, False, False, fault="a fraction or small signs", y=column[0].y))
    return out


def _mixed(rows: list[Row], n: int) -> bool:
    """Whether a table has cells of more than one line here: nothing tells then which words go together."""
    row = rows[n]
    if not row.table:
        return False
    near = [r for r in (rows[n - 1] if n else None, rows[n + 1] if n + 1 < len(rows) else None) if r and r.text and abs(r.y - row.y) < 11.5]
    return any(r.x > 40 or r.wordy > 1 and row.wordy > 1 for r in near)


def _change(element: str, note: str) -> list[Change]:
    """What a note says of a change: "Fassung gemäss G vom 24. April 2017 (OS 72, 547; ABl 2016-07-08). In Kraft seit 1. Januar 2018"."""
    made, _, behind = note.partition("(OS")
    # "V über den Ausgleich der kalten Progression ab 1. Januar 2012 vom 22. Juni 2011": the day of the act comes last.
    decided = (_law.dates_in((re.findall(r"\d{1,2}\.\s*[^\W\d_]+\s+\d{4}", made) or [""])[-1]) or [""])[0]
    source = re.match(r"\s*([\d, ]+\d)", behind)
    starts = [d for m in re.finditer(r"[Ii]n Kraft (?:getreten )?(?:seit|ab|am)\s+(\d{1,2}\.\s*\w+\s+\d{4})", note) for d in _law.dates_in(m[1])]
    if not (kind := _KIND.match(note)):  # "In Kraft seit 1. Oktober 2008 (OS 63, 317).": a provision that started apart from the others
        return [Change(element, STARTED, "", "", d) for d in starts]
    return [Change(element, kind[1].lower() if kind[1] != "Fassung" else "changed", f"OS {source[1]}" if source else "", decided, d) for d in starts or [""]]


@dataclass
class Provision(Unit):
    counted: list[int] = field(default_factory=list)  # the numbers of its paragraphs
    late: bool = False  # rules of a later act, or an annex: a paragraph sign in it begins no provision of the act itself

    @property
    def pid(self) -> str:
        return f"art_{self.key}" if self.key.startswith("anhang") else super().pid


class Text:
    """The provisions of one version, with the changes that their notes name."""

    annexes: list[str] = []

    def __init__(self, body: bytes, number: str) -> None:
        import pypdfium2
        self.units: list[Unit] = []
        self.changes: list[Change] = []
        self.title = ""
        self.passed: set[str] = set()  # numbers that begin a line and were not taken for a provision
        self.unsure: dict[int, str] = {}  # the units whose words can be out of order or not whole
        self.fault = pdfium.damage(body)
        pages: list[Page] = []
        if not self.fault:
            with pdfium._LOCK:
                doc = pypdfium2.PdfDocument(body)
                try:
                    for n in range(len(doc)):
                        page = doc[n]
                        try:
                            pages.append(read_page(page, number))
                        finally:
                            page.close()
                finally:
                    doc.close()
        stamps = {p.stamp for p in pages if p.stamp}
        self.stamp = stamps.pop() if len(stamps) == 1 else None
        self.feet: dict[str, str] = {}
        self._hyphens = pdfium.Hyphens(["\n".join(r.text + (pdfium.CUT if r.cut else "") for r in p.rows) for p in pages])
        self._walk(pages)

    def _join(self, before: str, cut: bool, after: str) -> str:
        """Two lines as one. A line end inside a word leaves open whether the word has a hyphen of its own."""
        if not cut or not before or not after:
            return f"{before}{'-' if cut else ''} {after}".strip()
        first = after.split()[0]
        if first.lower().rstrip(",;.") in ("und", "oder", "bzw", "sowie", "als", "noch"):
            return f"{before}- {after}"
        if not re.match(r"\w", first) or not re.search(r"\w$", before):
            return f"{before}-{after}"
        last = re.findall(r"[^\W_]+", before)[-1]
        said = self._hyphens.between(before.split()[-1], first)
        if said == pdfium.UNSURE:
            # A German word has a hyphen of its own before a capital, or after an adjective: "AHV-Ausgleichskasse", "öffentlich-rechtlich".
            said = "-" if first[0].isupper() else said if _PAIRED.search(last) and len(first) > 4 else ""
        return before + said + after

    def _walk(self, pages: list[Page]) -> None:
        unit = Provision("ingress", "Ingress")
        self.units.append(unit)
        refs: dict[int, list[str]] = {0: []}
        above: list[tuple[int, str]] = []
        begun: list[tuple[int, int, float]] = []  # the unit, its page and its height on it
        mode, note, heading, cut, item = "text", "", None, False, -1.0
        for at, page in enumerate(pages):
            if page.fault and mode != "notes":
                self.unsure[len(self.units) - 1] = page.fault
            if mode == "star":
                mode = "text"
            for n, row in enumerate(page.rows):
                here = len(self.units) - 1
                if row.fault:
                    if mode != "notes":
                        self.unsure.setdefault(here, row.fault)
                    continue
                if mode == "notes" or row.small and row.number and row.number == "1" and _KIND.match(row.text) or row.small and row.number == "1" and re.match(r"(?:OS|LS|SR|ABl|GS|ZG)\b|Inkraft", row.text):
                    if not row.small and row.text and mode == "notes":
                        mode = "text"  # an annex behind the notes
                    else:
                        mode = "notes"
                        if row.number or row.refs and row.x < 14:
                            note = row.number or row.refs[0]
                            self.feet.setdefault(note, "")
                            self.feet[note] = row.text
                        elif note:
                            self.feet[note] = self._join(self.feet[note], cut, row.text)
                        cut = row.cut
                        continue
                if row.small and row.text.startswith("*") or mode == "star":
                    if mode != "star":
                        unit.notes.append(row.text)
                    else:
                        unit.notes[-1] = self._join(unit.notes[-1], cut, row.text)
                    mode, cut = "star", row.cut
                    continue
                named = _HEAD.match(row.text)
                key = key_of(re.sub(r"\s", "", named[2]).replace("-", "–")) if named else ""
                if named and 11 < row.x < 17 and not unit.late and (named[0].endswith(".") or named[1].startswith("Art") and row.bold):
                    unit = Provision(key, f"{named[1].strip()} {re.sub(r'(?<=[a-z])\s?–|–\s?', '–', named[2])}", above=tuple(t for _, t in above))
                    self.units.append(unit)
                    here = len(self.units) - 1
                    refs[here] = [*row.refs]
                    begun.append((here, at, row.y))
                    rest = row.text[named.end():].strip()
                    unit.lines += [f"{row.number} {rest}".strip()] if rest or row.number else []
                    unit.counted += [int(re.match(r"\d+", row.number)[0])] if row.number else []
                    heading, cut, item = None, row.cut, -1.0
                    if page.fault:
                        self.unsure[here] = page.fault
                    continue
                if named and row.x > 11 and (named[0].endswith(".") or row.bold):
                    self.passed.add(key)
                if unit.key == "ingress" and row.tall > 10 and not above:
                    self.title = self._join(self.title, cut, row.text)
                    cut = row.cut
                    continue
                if row.bold and not row.small and not row.number and row.x < 60 and not (named and row.x > 11):
                    if _LATER.match(row.text) and unit.key != "ingress":
                        annex = re.match(r"(Anh[aä]nge?)(?: (\d+[a-z]?|[A-Z])(?!\w))?", row.text)
                        label = annex[0] if annex else row.text
                        code = "-".join(annex[0].lower().split()) if annex else f"end-{sum(u.key.startswith('end-') for u in self.units) + 1}"
                        unit = Provision(code, label, row.text.removeprefix(label).strip() if annex else row.text)
                        unit.late = True
                        self.units.append(unit)
                        refs[len(self.units) - 1] = [*row.refs]
                        above, heading = [], unit
                    elif heading is unit and unit.late and not unit.lines:
                        unit.title = self._join(unit.title, cut, row.text)
                    elif unit.late:
                        unit.lines.append(row.text)
                    elif isinstance(heading, int) and not any(p.match(row.text) for p in _LEVELS):
                        above[-1] = (heading, self._join(above[-1][1], cut, row.text))
                    else:
                        heading = next((k for k, p in enumerate(_LEVELS) if p.match(row.text)), len(_LEVELS))
                        above = [*(a for a in above if a[0] < heading), (heading, row.text)]
                    cut = row.cut
                    continue
                refs[here] += row.refs
                unit.counted += [int(re.match(r"\d+", row.number)[0])] if row.number else []
                if not heading == unit:
                    heading = None
                if _mixed(page.rows, n):
                    self.unsure.setdefault(here, "a table with cells of more than one line")
                fresh = not unit.lines or row.number or row.table or _ITEM.match(row.text) and row.after - row.x > 6 or not cut and 11 < row.x < 17 and abs(row.x - item) > 2
                if _ITEM.match(row.text):
                    item = row.after
                elif row.number:
                    item = -1.0
                if not unit.lines or fresh and not (cut and not row.number and not _ITEM.match(row.text)):
                    if cut and unit.lines:
                        unit.lines[-1] += "-"
                    sign = named if named and row.number else None  # "§ 2." stands before the number of its first paragraph
                    unit.lines.append(f"{sign[0]} {row.number}{row.text[sign.end():]}" if sign else f"{row.number} {row.text}".strip())
                else:
                    unit.lines[-1] = self._join(unit.lines[-1], cut, row.text)
                cut = row.cut
        self._titles(pages, begun)
        for n, unit in enumerate(self.units):
            for ref in dict.fromkeys(refs.get(n, [])):
                if ref in self.feet:
                    unit.notes.append(f"({ref}) {self.feet[ref]}")
                    self.changes += _change(unit.label, self.feet[ref])
                else:
                    self.unsure[n] = f"the note {ref} was not found"
            if not unit.late and unit.counted != sorted(unit.counted) and n not in self.unsure:
                self.unsure[n] = "the numbers of the paragraphs do not follow one another"
            if n in self.unsure:
                unit.lines = [NOT_READ]  # words in a wrong order must not look like a text to quote

    def _titles(self, pages: list[Page], begun: list[tuple[int, int, float]]) -> None:
        """The words in the margin, given to the provision that begins on the same line or stands last before them."""
        for at, page in enumerate(pages):
            mine = sorted((b for b in begun if b[1] == at), key=lambda b: -b[2])
            open_: dict[int, tuple[str, bool]] = {}
            for y, words, cut in sorted(page.margin, key=lambda m: -m[0]):
                over = [b for b in mine if b[2] > y - 2]
                if not over:
                    continue  # a title repeated for a provision that began on the page before
                n = over[-1][0]
                before, was_cut = open_.get(n, ("", False))
                open_[n] = self._join(before, was_cut, words), cut
            for n, (words, _) in open_.items():
                self.units[n].title = words.replace(pdfium.UNSURE, "")

    @property
    def steps(self) -> tuple[str, str]:
        """(the last first day, the note) when the act started in steps: "Inkrafttreten: 1. Januar 2012, §§ 5-7: 1. Juli 2012."."""
        for note in self.feet.values():
            if re.match(r"Inkraft|In Kraft", note) and (len(days := _law.dates_in(note.partition("(OS")[0])) > 1 or days and re.search(r"§|\bArt\.", note)):
                return max(days), note
        return "", ""

    def about(self, wanted: str) -> list[Change]:
        labels = {u.label for u in self.units if covers(u.key, wanted)}
        return list(dict.fromkeys(c for c in self.changes if c.element in labels))
