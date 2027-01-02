"""The text of a Word file (.docx), as `msdoc.paragraphs` gives it for the older kind. Nothing in it is run.

The file is a zip with XML in it. `paragraphs` reads the main text with its tables: no headers, notes
or text boxes. Text that Word hides or keeps as deleted is left out.
"""
from __future__ import annotations

import io
import re
from typing import Any, Iterator
import zipfile

from lxml import etree

from fazan.msdoc import Paragraph
from fazan.rtf import IMAGE, RAISED

MAX_PART = 120_000_000  # bytes unpacked; the text of the Crimes Act 1958 of Victoria, the largest seen, has about 10 million
FRAMED = "framed"  # the style given to a paragraph without one that stands in a frame beside the text
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_PICTURES = {"drawing", "pict", "object", "oMath", "oMathPara"}
_GONE = {"del", "moveFrom", "instrText", "delText", "rPr", "pPr"}


def _part(book: zipfile.ZipFile, name: str) -> Any:
    with book.open(name) as held:
        text = held.read(MAX_PART + 1)  # what the list in the file says of the size is not to be trusted
    if len(text) > MAX_PART:
        raise ValueError("too large")
    return etree.fromstring(text, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))


def _on(e: Any) -> bool:
    return e is not None and e.get(f"{_W}val") not in ("0", "false", "off", "none")


def _tag(e: Any) -> str:
    return etree.QName(e).localname if isinstance(e.tag, str) else ""


def _sign(e: Any) -> str:
    """A letter of a font. In a font of signs, whose places start at F000, it means nothing without the font."""
    try:
        place = int(e.get(f"{_W}char") or "", 16)
    except ValueError:
        return f" {IMAGE} "
    return "•" if place in (0xF0B7, 0xF0A7) else chr(place) if 0x20 <= place < 0xD800 and "Symbol" not in (e.get(f"{_W}font") or "") else f" {IMAGE} "


def _raw(e: Any) -> str:
    name = _tag(e)
    if name in _GONE or not name:
        return ""
    if name in _PICTURES:
        return f" {IMAGE} "
    if name == "AlternateContent":  # the same thing twice, for new and for old programs
        return _raw(e[0]) if len(e) else ""
    if name == "t":
        return e.text or ""
    if name in ("tab", "br", "cr", "ptab"):
        return " "
    if name == "noBreakHyphen":
        return "-"
    if name == "sym":
        return _sign(e)
    out = "".join(_raw(c) for c in e)
    if name == "r" and (look := e.find(f"{_W}rPr")) is not None:
        if _on(look.find(f"{_W}vanish")):
            return ""
        up = look.find(f"{_W}vertAlign")
        if up is not None and up.get(f"{_W}val") == "superscript" and out.strip():
            return RAISED + out
    return out


def _words(e: Any) -> str:
    text = _raw(e)
    while (joined := re.sub(rf"({RAISED}\S*){RAISED}", r"\1", text)) != text:  # one raised figure in two pieces
        text = joined
    return " ".join(text.split())


def _blocks(e: Any) -> Iterator[Any]:
    for child in e:
        name = _tag(child)
        if name in ("p", "tbl"):
            yield child
        elif name not in ("del", "moveFrom", "sectPr", ""):
            yield from _blocks(child)


def _styles(sheet: Any) -> tuple[dict[str, str], set[str]]:
    """(id -> name, the ids of those whose paragraphs Word counts)."""
    names, above, counts = {}, {}, {}
    for s in sheet.iter(f"{_W}style"):
        own, name, base = s.get(f"{_W}styleId") or "", s.find(f"{_W}name"), s.find(f"{_W}basedOn")
        names[own] = name.get(f"{_W}val") or "" if name is not None else ""
        above[own] = base.get(f"{_W}val") if base is not None else ""
        if (number := s.find(f"{_W}pPr/{_W}numPr/{_W}numId")) is not None:
            counts[own] = number.get(f"{_W}val") != "0"
    out = set()
    for own in names:
        at, steps = own, 0
        while at not in counts and at in above and steps < 20:
            at, steps = above[at], steps + 1
        if counts.get(at):
            out.add(own)
    return names, out


def endnotes(body: bytes, part: str = "word/endnotes.xml") -> list[str]:
    """The notes that Word puts at the end, a line for each paragraph. [] when there are none, or when the file is not whole."""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as book:
            held = _part(book, part) if part in book.namelist() else ()
    except (zipfile.BadZipFile, etree.XMLSyntaxError, KeyError, ValueError, RuntimeError, NotImplementedError, EOFError, OSError):
        return []
    return [text for e in held if (text := "\n".join(filter(None, (_words(p) for p in e.iter(f"{_W}p")))))]


def footnotes(body: bytes) -> list[str]:
    """The notes at the foot of the pages, where a brief has most of its citations."""
    return endnotes(body, "word/footnotes.xml")


def paragraphs(body: bytes) -> list[Paragraph]:
    """The paragraphs and rows of a file. [] when it is not whole, or locked with a password."""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as book:
            names, counted = _styles(_part(book, "word/styles.xml"))
            text = _part(book, "word/document.xml").find(f"{_W}body")
    except (zipfile.BadZipFile, etree.XMLSyntaxError, KeyError, ValueError, RuntimeError, NotImplementedError, EOFError, OSError):
        return []
    out: list[Paragraph] = []
    for e in _blocks(text) if text is not None else ():
        if _tag(e) == "tbl":
            for row in e.iter(f"{_W}tr"):
                cells = tuple(" ".join(filter(None, (_words(p) for p in _blocks(cell) if _tag(p) == "p"))) for cell in row.iter(f"{_W}tc"))
                if any(cells):
                    out.append(Paragraph(" | ".join(filter(None, cells)), cells=cells))
            continue
        if not (words := _words(e)):
            continue
        look = e.find(f"{_W}pPr")
        style = look.find(f"{_W}pStyle") if look is not None else None
        own = style.get(f"{_W}val") or "" if style is not None else ""
        number = look.find(f"{_W}numPr/{_W}numId") if look is not None else None
        framed = look is not None and look.find(f"{_W}framePr") is not None
        out.append(Paragraph(words, names.get(own, "") or (FRAMED if framed else ""), False, (), number.get(f"{_W}val") != "0" if number is not None else own in counted))
    return out
