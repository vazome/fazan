"""The text of a Word file of the years 1997 to 2003 (.doc), as `rtf.paragraphs` gives it for RTF. Nothing in it is run.

The file is a small file system. One stream has the letters, another says where they stand, which style a paragraph has and which
letters are hidden. Only the main text is read: no headers, notes or text boxes. The numbers that Word counts itself are not in the
letters; such a paragraph has `counted`, so that the reader can tell that something is missing. Layout: Microsoft, [MS-DOC], [MS-CFB].
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import struct
from typing import Iterator

from fazan.rtf import IMAGE, RAISED

_CELL = "\x07"
_SIZES = {0: 1, 1: 1, 2: 2, 3: 4, 4: 2, 5: 2, 7: 3}  # of what stands behind a code, by its three highest bits
_VANISH, _DELETED, _RAISE, _BOLD, _IN_TABLE, _ROW_END, _LIST = 0x083C, 0x0800, 0x2A48, 0x0835, 0x2416, 0x2417, 0x460B
_SIGNS = {"\t": " ", "\x0b": " ", "\x1e": "-", "\x1f": "", "\x01": f" {IMAGE} ", "\x08": f" {IMAGE} ", "\xa0": " "}


class Broken(ValueError):
    """Not a whole file of this kind."""


@dataclass(frozen=True)
class Paragraph:
    text: str
    style: str = ""
    bold: bool = False
    cells: tuple[str, ...] = ()  # of a row of a table
    counted: bool = False  # Word writes a number before it that is not in the text


def _streams(body: bytes) -> dict[str, bytes]:
    if body[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise Broken("no file system")
    size, small = 1 << struct.unpack_from("<H", body, 30)[0], 1 << struct.unpack_from("<H", body, 32)[0]
    directory, _, limit, mini_fat, _, more, count = struct.unpack_from("<IIIIIII", body, 48)
    if size not in (512, 4096) or small != 64:
        raise Broken("sizes")

    def sector(n: int) -> bytes:
        out = body[(n + 1) * size : (n + 2) * size]
        if not out:
            raise Broken("a part is missing")
        return out.ljust(size, b"\0")

    listed = list(struct.unpack_from("<109I", body, 76))
    for _ in range(count):
        part = struct.unpack(f"<{size // 4}I", sector(more))
        listed += part[:-1]
        more = part[-1]
    fat = [n for at in listed if at < 0xFFFFFFFA for n in struct.unpack(f"<{size // 4}I", sector(at))]

    def chain(first: int, table: list[int]) -> Iterator[int]:
        seen = 0
        while first < 0xFFFFFFFA:
            if first >= len(table) or (seen := seen + 1) > len(table):
                raise Broken("a chain leads nowhere")
            yield first
            first = table[first]

    whole = lambda first: b"".join(sector(n) for n in chain(first, fat))  # noqa: E731
    entries = whole(directory)
    minis = whole(mini_fat) if mini_fat < 0xFFFFFFFA else b""
    mini_table = list(struct.unpack(f"<{len(minis) // 4}I", minis))
    root, out = b"", {}
    for at in range(0, len(entries), 128):
        length, kind = struct.unpack_from("<HB", entries, at + 64)
        first, held = struct.unpack_from("<II", entries, at + 116)
        if kind == 5:
            root = whole(first) if first < 0xFFFFFFFA else b""
        elif kind == 2:
            name = entries[at : at + max(0, length - 2)].decode("utf-16-le", "replace")
            out[name] = (b"".join(root[n * 64 : n * 64 + 64] for n in chain(first, mini_table)) if held < limit else whole(first))[:held]
    return out


def _codes(grpprl: bytes) -> dict[int, int]:
    """The settings of a paragraph or of some letters: code -> value, for those that fit a number."""
    out: dict[int, int] = {}
    at = 0
    while at + 2 <= len(grpprl):
        code = struct.unpack_from("<H", grpprl, at)[0]
        at += 2
        kind = code >> 13
        if kind == 6:
            if at >= len(grpprl):
                break
            at += 1 + struct.unpack_from("<H", grpprl, at)[0] if code == 0xD608 and at + 2 <= len(grpprl) else 1 + grpprl[at]
            continue
        out[code] = int.from_bytes(grpprl[at : at + _SIZES[kind]], "little")
        at += _SIZES[kind]
    return out


class _Runs:
    """Settings by the place of the letters in the file, from pages of 512 bytes."""

    def __init__(self, main: bytes, table: bytes, letters: bool) -> None:
        self.starts: list[int] = []
        self.held: list[tuple[int, int, dict[int, int]]] = []  # (end, style, settings)
        n = (len(table) - 4) // 8
        for page in struct.unpack_from(f"<{n}I", table, 4 * (n + 1)) if n > 0 else ():
            block = main[(page & 0x3FFFFF) * 512 :][:512]
            if len(block) < 512:
                raise Broken("a page of settings is missing")
            count = block[511]
            places = struct.unpack_from(f"<{count + 1}I", block)
            for i in range(count):
                at = 2 * block[4 * (count + 1) + i * (1 if letters else 13)]
                style, grpprl = 0, b""
                if at and letters:
                    grpprl = block[at + 1 : at + 1 + block[at]]
                elif at:
                    long = block[at] == 0
                    start = at + (2 if long else 1)
                    papx = block[start : start + (2 * block[at + 1] if long else 2 * block[at] - 1)]
                    style, grpprl = int.from_bytes(papx[:2], "little"), papx[2:]
                self.starts.append(places[i])
                self.held.append((places[i + 1], style, _codes(grpprl)))
        order = sorted(range(len(self.starts)), key=self.starts.__getitem__)
        self.starts, self.held = [self.starts[i] for i in order], [self.held[i] for i in order]

    def at(self, place: int) -> tuple[int, int, dict[int, int]]:
        i = bisect_right(self.starts, place) - 1
        return self.held[i] if i >= 0 and place < self.held[i][0] else (place + 1, 0, {})


def _styles(sheet: bytes) -> tuple[list[str], set[int]]:
    """(the names of the styles, those whose paragraphs Word counts)."""
    head = struct.unpack_from("<H", sheet)[0]
    count, base = struct.unpack_from("<HH", sheet, 2)
    out, at = [], 2 + head
    listed: dict[int, int] = {}
    above: dict[int, int] = {}
    for n in range(count):
        if at + 2 > len(sheet):
            break
        length = struct.unpack_from("<H", sheet, at)[0]
        std = sheet[at + 2 : at + 2 + length]
        named = struct.unpack_from("<H", std, base)[0] if len(std) >= base + 2 else 0
        out.append(std[base + 2 : base + 2 + 2 * named].decode("utf-16-le", "replace"))
        if len(std) >= base + 2 and struct.unpack_from("<H", std, 2)[0] & 15 == 1:  # a style of paragraphs
            above[n] = struct.unpack_from("<H", std, 2)[0] >> 4
            look = base + 4 + 2 * named
            if look + 4 <= len(std):
                codes = _codes(std[look + 4 : look + 2 + struct.unpack_from("<H", std, look)[0]])
                if _LIST in codes:
                    listed[n] = codes[_LIST]
        at += 2 + length + length % 2
    counted = set()
    for n in above:
        at, steps = n, 0
        while at not in listed and at in above and steps < 20:
            at, steps = above[at], steps + 1
        if listed.get(at):
            counted.add(n)
    return out, counted


def paragraphs(body: bytes) -> list[Paragraph]:
    """The paragraphs and rows of a file. [] when it is not whole, or locked with a password."""
    try:
        return _read(_streams(body))
    except (Broken, struct.error, IndexError, UnicodeDecodeError):
        return []


def _read(streams: dict[str, bytes]) -> list[Paragraph]:
    main = streams.get("WordDocument", b"")
    if len(main) < 0x1AA or struct.unpack_from("<H", main)[0] != 0xA5EC:
        raise Broken("no Word file")
    flags = struct.unpack_from("<H", main, 0x0A)[0]
    if flags & 0x0100:
        raise Broken("locked")
    side = streams.get("1Table" if flags & 0x0200 else "0Table", b"")

    def part(at: int) -> bytes:
        first, length = struct.unpack_from("<II", main, at)
        if first + length > len(side):
            raise Broken("a table is missing")
        return side[first : first + length]

    letters, looks, (sheet, listed) = _Runs(main, part(0xFA), True), _Runs(main, part(0x102), False), _styles(part(0xA2))
    left = struct.unpack_from("<I", main, 0x4C)[0]
    clx, at = part(0x1A2), 0
    while clx[at] == 1:
        at += 3 + struct.unpack_from("<H", clx, at + 1)[0]
    if clx[at] != 2:
        raise Broken("no list of pieces")
    plc = clx[at + 5 : at + 5 + struct.unpack_from("<I", clx, at + 1)[0]]
    count = (len(plc) - 4) // 12
    ends = struct.unpack_from(f"<{count + 1}I", plc)

    out: list[Paragraph] = []
    said: list[str] = []
    row: list[str] = []
    row_text: list[str] = []
    bold: bool | None = None
    fields: list[bool] = []  # whether the result of each open field has begun

    def close(style: int, look: dict[int, int], cell: bool) -> None:
        nonlocal said, row, row_text, bold
        words = " ".join("".join(said).split())
        if look.get(_ROW_END):
            if any(row):
                out.append(Paragraph(" | ".join(c for c in row if c), cells=tuple(row)))
            row, row_text = [], []
        elif cell:
            row.append(" ".join(filter(None, (*row_text, words))))
            row_text = []
        elif look.get(_IN_TABLE):
            row_text.append(words)
        elif words:
            out.append(Paragraph(words, sheet[style] if style < len(sheet) else "", bool(bold), (), bool(look.get(_LIST, style in listed))))
        said, bold = [], None

    for i in range(count):
        length = min(ends[i + 1], left) - ends[i]
        if length <= 0:
            break
        place = struct.unpack_from("<I", plc, 4 * (count + 1) + 8 * i + 2)[0]
        narrow = bool(place & 0x40000000)
        wide = 1 if narrow else 2
        place = (place & 0x3FFFFFFF) // 2 if narrow else place
        raw = main[place : place + length * wide]
        if len(raw) < length * wide:
            raise Broken("letters are missing")
        text = "".join(bytes([b]).decode("cp1252", "replace") if b >= 0x80 else chr(b) for b in raw) if narrow else raw.decode("utf-16-le", "replace") if not any(0xD8 <= b <= 0xDF for b in raw[1::2]) else None
        if text is None:
            raise Broken("signs outside the plain set")
        end, look = 0, {}
        for n, sign in enumerate(text):
            here = place + n * wide
            if here >= end:
                end, _, look = letters.at(here)
            if sign in "\r\x07\x0c":
                _, style, how = looks.at(here)
                close(style, how, sign == _CELL)
                continue
            if sign == "\x13":
                fields.append(False)
            elif sign == "\x14" and fields:
                fields[-1] = True
            elif sign == "\x15" and fields:
                fields.pop()
            elif look.get(_VANISH) or look.get(_DELETED) or not all(fields) or sign < " " and sign not in _SIGNS:
                continue
            else:
                if bold is None and sign.strip():
                    bold = look.get(_BOLD) == 1
                raised = look.get(_RAISE) == 1 and sign.strip()
                said.append((RAISED if raised and not (said and said[-1].startswith(RAISED)) else "") + _SIGNS.get(sign, sign) if not (raised and said and said[-1].startswith(RAISED)) else sign)
                if raised and len(said) > 1 and said[-2].startswith(RAISED):
                    said[-2:] = [said[-2] + said[-1]]
    if left > ends[-1]:
        raise Broken("the text is cut off")
    close(0, {}, False)
    return out
