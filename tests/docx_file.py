"""Builds a small Word file (.docx) for tests: paragraphs with styles, rows of tables, frames, and notes at the end."""
from __future__ import annotations

import io
from xml.sax.saxutils import escape
import zipfile

Line = tuple[str, ...]  # (style, text), or ("row", cell, cell, ...); the text can hold XML of a run behind "<w:"
_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _run(text: str) -> str:
    return text if text.startswith("<w:") else f"<w:r><w:t xml:space='preserve'>{escape(text)}</w:t></w:r>".replace("\t", "</w:t><w:tab/><w:t xml:space='preserve'>")


def _paragraph(style: str, text: str) -> str:
    look = (f"<w:pStyle w:val='{escape(style.replace(' ', ''))}'/>" if style and style != "framed" else "") + ("<w:framePr w:w='1'/>" if style in ("Side Note", "framed") else "")
    return f"<w:p><w:pPr>{look}</w:pPr>{_run(text)}</w:p>"


def docx(*lines: Line, counted: set[str] = frozenset(), ends: tuple[tuple[str, ...], ...] = (), feet: tuple[tuple[str, ...], ...] = ()) -> bytes:
    """`counted`: styles whose paragraphs Word numbers itself. `ends`, `feet`: the notes at the end and at the foot of a page, by their paragraphs."""
    names = sorted({line[0] for line in lines} - {"row", "", "framed"})
    styles = "".join(
        f"<w:style w:styleId='{escape(n.replace(' ', ''))}'><w:name w:val='{escape(n)}'/>{'<w:pPr><w:numPr><w:numId w:val=\"3\"/></w:numPr></w:pPr>' if n in counted else ''}</w:style>" for n in names
    )
    body = "".join(
        "<w:tbl><w:tr>" + "".join(f"<w:tc>{_paragraph('', c)}</w:tc>" for c in line[1:]) + "</w:tr></w:tbl>" if line[0] == "row" else _paragraph(line[0], line[1]) for line in lines
    )
    notes = {kind: "".join(f"<w:{kind}>" + "".join(_paragraph("", p) for p in e) + f"</w:{kind}>" for e in held) for kind, held in (("endnote", ends), ("footnote", feet)) if held}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as book:
        book.writestr("word/styles.xml", f"<w:styles {_NS}>{styles}</w:styles>")
        book.writestr("word/document.xml", f"<w:document {_NS}><w:body>{body}</w:body></w:document>")
        for kind, held in notes.items():
            book.writestr(f"word/{kind}s.xml", f"<w:{kind}s {_NS}>{held}</w:{kind}s>")
    return out.getvalue()
