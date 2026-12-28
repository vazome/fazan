"""Small invented PDFs, set as the US courts set theirs: each line at its place, with fonts that tell their letters rightly or wrongly."""
from __future__ import annotations

from dataclasses import dataclass, field

WATERMARK = "Page Proof Pending Publication"
_LIGATURES = {"fi": "\xae", "fl": "\xaf"}


def _escaped(text: str) -> bytes:
    for letters, code in _LIGATURES.items():
        text = text.replace(letters, code)
    text = text.replace("“", "\xaa").replace("”", "\xba").replace("’", "'").replace("—", "\xd0").replace("–", "\xb1")
    return text.encode("latin-1").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


@dataclass
class Sheet:
    """One page. Lines are (x, y, size, words); a tuple more than one line long is set by `body`."""

    lines: list[tuple[float, float, float, str]] = field(default_factory=list)
    mark: bool = False

    def at(self, x: float, y: float, size: float, words: str) -> Sheet:
        self.lines.append((x, y, size, words))
        return self


def page(number: int, label: str, body: list[str], notes: list[str] = (), *, cite: str = "", name: str = "KITE v. BALLOON WORKS", size: float = 11, mark: bool = False) -> Sheet:
    """A page of the United States Reports. A line that begins with a tab opens a paragraph."""
    sheet = Sheet(mark=mark).at(160, 665, 9, cite + f" {number}" if cite else f"{number} {name}").at(280, 641, 9, label)
    y = 619.0
    for line in body:
        sheet.at(170 if line.startswith("\t") else 160, y, size, line.strip("\t"))
        y -= 13 if size > 10 else 11
    y -= 12
    for line in notes:
        sheet.at(169 if line.startswith("\t") else 160, y, 9, line.strip("\t"))
        y -= 11
    return sheet


def pdf(*sheets: Sheet, wrong: bool = True, named: bool = True, narrow: bool = False, creator: str = "SYSTEM400") -> bytes:
    """wrong: the table for copying says that "fi" is "f"; named: the font names its glyphs; narrow: the glyph called "fi" is no wider than an "f"."""
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    def stream(data: bytes) -> int:
        return add(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(data), data))

    catalog, tree = add(b""), add(b"")
    letter = "0066" if wrong else "00660069"
    table = stream(
        f"/CIDInit /ProcSet findresource begin\nbegincmap\n1 begincodespacerange\n<20> <d0>\nendcodespacerange\n7 beginbfchar\n<ae> <{letter}>\n<af> <0066>\n<aa> <201C>\n<ba> <201D>\n<b1> <2013>\n<b6> <00B6>\n<d0> <2014>\nendbfchar\n"
        "1 beginbfrange\n<20> <7a> <0020>\nendbfrange\nendcmap\nend".encode()
    )
    widths = [500] * 256
    widths[0x20], widths[0x66], widths[0xAE], widths[0xAF] = 250, 300, 300 if narrow else 560, 560
    names = b"/Encoding << /Type /Encoding /Differences [ 170 /quotedblleft 174 /fi /fl 177 /endash 186 /quotedblright 208 /emdash ] >>" if named else b""
    descriptor = add(b"<< /Type /FontDescriptor /FontName /Kite /Flags 4 /Ascent 700 /Descent -200 /FontBBox [0 -200 1000 700] >>")
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Kite /FirstChar 0 /LastChar 255 /Widths [%s] /FontDescriptor %d 0 R /ToUnicode %d 0 R %s >>" % (" ".join(map(str, widths)).encode(), descriptor, table, names))
    kids = []
    for sheet in sheets:
        ops = [b"BT /F1 %.1f Tf 1 0 0 1 %.1f %.1f Tm (%s) Tj ET" % (size, x, y, _escaped(words)) for x, y, size, words in sheet.lines]
        if sheet.mark:  # drawn over the text, on the line of its third row
            ops.insert(len(ops) // 2, b"BT /F1 11 Tf 1 0 0 1 163 %.1f Tm (%s) Tj ET" % (sheet.lines[min(4, len(sheet.lines) - 1)][1], WATERMARK.encode()))
        content = stream(b"\n".join(ops))
        kids.append(add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R >>" % (tree, font, content)))
    objects[catalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % tree
    objects[tree - 1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(kids), b" ".join(b"%d 0 R" % k for k in kids))
    about = add(b"<< /Creator (%s) >>" % creator.encode())
    out, places = b"%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % p for p in places)
    return out + b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, catalog, about, start)
