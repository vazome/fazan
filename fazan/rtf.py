"""The text of an RTF file. Only words are taken: pictures, fields and embedded objects are left out, and nothing in it is run.

`rtf_text` gives plain lines. `paragraphs` keeps for each one what tells a heading from a rule: the name of its style, the size and
weight of its letters, and the cells of a row.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

_TOKEN = re.compile(r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|[\r\n]+|([^\\{}\r\n]+)")
_SIGNS = {"par": "\n", "line": "\n", "sect": "\n", "page": "\n", "row": "\n", "tab": "\t", "cell": " | ", "endash": "–", "emdash": "—", "lquote": "‘", "rquote": "’", "ldblquote": "“", "rdblquote": "”", "bullet": "•", "emspace": " ", "enspace": " "}
_HIDDEN = {
    "fonttbl", "colortbl", "stylesheet", "info", "object", "objdata", "fldinst", "header", "headerf", "headerl", "headerr", "footer", "footerf", "footerl", "footerr", "filetbl", "revtbl", "bkmkstart", "bkmkend", "listtable", "listoverridetable",
}
IMAGE = "[IMAGE: see the page]"


def rtf_text(body: bytes) -> str:
    """The text of an RTF file, a line for each paragraph. A picture leaves a mark. "" when the file is not whole."""
    text = body.decode("latin-1")
    out: list[str] = []
    groups: list[tuple[bool, int]] = []
    hidden, spare, drop = False, 1, 0  # spare: signs behind a \u for programs that do not know it
    for m in _TOKEN.finditer(text):
        word, number, code, sign, brace, plain = m.groups()
        if brace == "{":
            groups.append((hidden, spare))
        elif brace == "}":
            if not groups:
                return ""
            hidden, spare = groups.pop()
            drop = 0
        elif word == "pict" and not hidden:
            out.append(IMAGE)
            hidden = True
        elif sign == "*" or word in _HIDDEN:
            hidden = True
        elif word == "uc":
            spare = int(number or 1)
        elif hidden:
            continue
        elif word == "u" and number:
            out.append(chr(int(number) % 65536))
            drop = spare
        elif word in _SIGNS:
            out.append(_SIGNS[word])
        elif code:
            if drop:
                drop -= 1
            else:
                out.append(bytes([int(code, 16)]).decode("cp1252", "replace"))
        elif sign in ("~", "_", "{", "}", "\\", "\r", "\n"):
            out.append({"~": " ", "_": "-", "\r": "\n"}.get(sign, sign))
        elif plain:
            out.append(plain[drop:])
            drop = max(0, drop - len(plain))
    return "" if groups or not text.startswith("{\\rtf") else "".join(out)


@dataclass(frozen=True)
class Paragraph:
    text: str  # with one space for any white space
    style: str = ""  # its name in the table of styles
    size: int = 0  # of its first letter, in half points
    bold: bool = False
    cells: tuple[str, ...] = ()  # of a row of a table


RAISED = "\x11"  # stands before a raised sign
_CELL = "\x12"


def paragraphs(body: bytes) -> list[Paragraph]:
    """The paragraphs and rows of a file. [] when it is not whole."""
    text = body.decode("latin-1")
    names = {n: " ".join(name.split()) for n, name in re.findall(r"\{\\s(\d+)\\[^{}]*?([^\\{};]*);\}", text[: 200_000])}
    names = {n: re.sub(r"^(?:[a-z]+-?\d* )+(?=\S)", "", name) if name.startswith("fi") else name for n, name in names.items()}
    out: list[Paragraph] = []
    groups: list[tuple[bool, int, int, bool, bool]] = []
    hidden, spare, size, bold, raised, drop = False, 1, 0, False, False, 0
    said: list[str] = []
    style, head, table = "", (0, False), False

    def say(words: str) -> None:
        nonlocal head
        if not "".join(said).strip():
            head = (size, bold)
        said.append(RAISED + words.strip() if raised and words.strip() else words)

    def close() -> None:
        nonlocal said
        words = "".join(said)
        cells = tuple(" ".join(c.split()) for c in words.split(_CELL)[:-1]) if _CELL in words else ()
        if flat := " | ".join(c for c in cells if c) if cells else " ".join(words.split()):
            out.append(Paragraph(flat, "" if cells else names.get(style, ""), *head, cells))
        said = []

    for m in _TOKEN.finditer(text):
        word, number, code, sign, brace, plain = m.groups()
        if brace == "{":
            groups.append((hidden, spare, size, bold, raised))
        elif brace == "}":
            if not groups:
                return []
            hidden, spare, size, bold, raised = groups.pop()
            drop = 0
        elif word in ("pict", "shppict") and (not hidden or word == "shppict"):
            say(f" {IMAGE} ")
            hidden = True
        elif sign == "*" or word in _HIDDEN or word == "nonshppict" or word in ("v", "deleted") and number != "0":
            hidden = True
        elif word == "uc":
            spare = int(number or 1)
        elif hidden:
            continue
        elif word == "pard":
            style, table = "", False
        elif word == "s":
            style = number or ""
        elif word == "intbl":
            table = True
        elif word == "plain":
            size, bold, raised = 0, False, False
        elif word == "fs":
            size = int(number or 0)
        elif word == "b":
            bold = number != "0"
        elif word in ("up", "super"):
            raised = number != "0"
        elif word == "nosupersub":
            raised = False
        elif word == "u" and number:
            say(chr(int(number) % 65536))
            drop = spare
        elif word == "cell":
            said.append(_CELL)
        elif word in ("par", "line") and table:
            said.append(" ")
        elif word in ("par", "sect", "page", "row"):
            close()
        elif word in _SIGNS:
            said.append(" " if _SIGNS[word].isspace() else _SIGNS[word])
        elif code:
            if drop:
                drop -= 1
            else:
                say(bytes([int(code, 16)]).decode("cp1252", "replace"))
        elif sign in ("~", "_", "{", "}", "\\", "\r", "\n"):
            say({"~": " ", "_": "-", "\r": " ", "\n": " "}.get(sign, sign))
        elif plain:
            if rest := plain[drop:]:
                say(rest)
            drop = max(0, drop - len(plain))
    close()
    return [] if groups or not text.startswith("{\\rtf") else out
