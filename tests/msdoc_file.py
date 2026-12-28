"""Builds a small Word file of the old kind (.doc) for tests: letters, styles, rows of tables, hidden and raised letters."""
from __future__ import annotations

import struct

Line = tuple[str, str] | tuple[str, ...]  # (style, text), or ("row", cell, cell, ...)
HIDDEN, RAISED = "\ue000", "\ue001"  # before a letter: it is hidden, or raised
_END, _FREE = 0xFFFFFFFE, 0xFFFFFFFF


def _pages(runs: list[tuple[int, int, bytes]], width: int, first: int) -> tuple[bytes, bytes]:
    """(pages of settings, the list of them). `width`: bytes of an entry beside the place of its settings."""
    pages, starts = [], []
    for at in range(0, len(runs), 12):
        some = runs[at : at + 12]
        page = bytearray(512)
        struct.pack_into(f"<{len(some) + 1}I", page, 0, *(a for a, _, _ in some), some[-1][1])
        end = 510
        for n, (_, _, held) in enumerate(some):
            if held:
                end = (end - len(held)) & ~1
                page[end : end + len(held)] = held
                page[4 * (len(some) + 1) + n * width] = end // 2
        page[511] = len(some)
        pages.append(bytes(page))
        starts.append(some[0][0])
    return b"".join(pages), struct.pack(f"<{len(starts) + 1}I", *starts, runs[-1][1]) + struct.pack(f"<{len(pages)}I", *range(first, first + len(pages)))


def _sheet(names: list[str], counted: set[str]) -> bytes:
    out = struct.pack("<HHH", 4, len(names), 10)
    for name in names:
        codes = struct.pack("<HH", 0x460B, 1) if name in counted else b""
        std = struct.pack("<HHHHH", 0, 0xFFF1, 1, 0, 0) + struct.pack("<H", len(name)) + name.encode("utf-16-le") + b"\0\0" + struct.pack("<HH", 2 + len(codes), 0) + codes
        out += struct.pack("<H", len(std)) + std + b"\0" * (len(std) % 2)
    return out


def doc(*lines: Line, counted: set[str] = frozenset(), narrow: bool = False, locked: bool = False) -> bytes:
    """`narrow`: a byte for each letter. `counted`: styles whose paragraphs Word numbers itself."""
    names = list(dict.fromkeys(["Normal", *(line[0] for line in lines if line[0] != "row")]))
    text, looks, letters = "", [], []
    for line in lines:
        parts = [(c + "\x07", struct.pack("<HB", 0x2416, 1), 0) for c in line[1:]] + [("\x07", struct.pack("<HBHB", 0x2416, 1, 0x2417, 1), 0)] if line[0] == "row" else [(line[1] + "\r", b"", names.index(line[0]))]
        for words, codes, style in parts:
            begin = len(text)
            sign = b""
            for c in words:
                if c in (HIDDEN, RAISED):
                    sign = struct.pack("<HB", *((0x083C, 1) if c == HIDDEN else (0x2A48, 1)))
                    continue
                letters.append((len(text), sign))
                text += c
                sign = b""
            looks.append((begin, len(text), struct.pack("<H", style) + codes))
    wide = 1 if narrow else 2
    body = text.encode("cp1252" if narrow else "utf-16-le")
    start = 1024
    place = lambda n: start + n * wide  # noqa: E731
    runs: list[tuple[int, int, bytes]] = []
    for n, sign in letters:
        if runs and runs[-1][2][1:] == sign:
            runs[-1] = (runs[-1][0], place(n + 1), runs[-1][2])
        else:
            runs.append((place(n), place(n + 1), bytes([len(sign)]) + sign if sign else b""))
    main = bytearray(1024) + body
    main += b"\0" * (-len(main) % 512)
    chpx, chpx_list = _pages(runs, 1, len(main) // 512)
    main += chpx
    # The length of the settings of a paragraph is counted in pairs of bytes.
    papx = [(place(a), place(b), (bytes([len(held) // 2 + 1]) + held if len(held) % 2 else bytes([0, len(held) // 2]) + held)) for a, b, held in looks]
    papx_pages, papx_list = _pages(papx, 13, len(main) // 512)
    main += papx_pages
    piece = struct.pack("<II", 0, len(text)) + struct.pack("<HIH", 0, (start * 2) | 0x40000000 if narrow else start, 0)
    table = bytearray()
    struct.pack_into("<HHHHHH", main, 0, 0xA5EC, 0xC1, 0, 0, 0, 0x0100 if locked else 0)
    struct.pack_into("<I", main, 0x4C, len(text))
    for at, held in ((0xA2, _sheet(names, set(counted))), (0xFA, chpx_list), (0x102, papx_list), (0x1A2, b"\x02" + struct.pack("<I", len(piece)) + piece)):
        struct.pack_into("<II", main, at, len(table), len(held))
        table += held
    return _file_system({"WordDocument": bytes(main), "0Table": bytes(table)})


def _file_system(streams: dict[str, bytes]) -> bytes:
    """Streams under 4096 bytes go into the stream of small ones, as Word does it."""
    minis, mini_table, sectors, fat = b"", [], [], []

    def store(held: bytes) -> int:
        first = len(sectors)
        count = max(1, -(-len(held) // 512))
        sectors.extend(held[n * 512 : n * 512 + 512].ljust(512, b"\0") for n in range(count))
        fat.extend([*range(first + 1, first + count), _END])
        return first

    rows = []
    for name, held in streams.items():
        if len(held) < 4096:
            first, count = len(mini_table), -(-len(held) // 64)
            minis += held.ljust(count * 64, b"\0")
            mini_table += [*range(first + 1, first + count), _END]
        else:
            first = store(held)
        rows.append((name, 2, first, len(held)))
    root = store(minis) if minis else _END
    table = struct.pack(f"<{len(mini_table)}I", *mini_table)
    mini_fat = store(table.ljust(-(-len(table) // 512) * 512, b"\xff")) if mini_table else _END
    entries = b""
    for name, kind, first, length in [("Root Entry", 5, root, len(minis)), *rows]:
        said = (name + "\0").encode("utf-16-le")
        entries += said.ljust(64, b"\0") + struct.pack("<HBB", len(said), kind, 1) + b"\xff" * 12 + b"\0" * 36 + struct.pack("<III", first, length, 0)
    directory = store(entries)
    own = len(sectors)
    count = 1
    while (own + count) > count * 128:
        count += 1
    fat += [0xFFFFFFFD] * count
    whole = struct.pack(f"<{len(fat)}I", *fat).ljust(count * 512, b"\xff")
    head = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 16 + struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6) + b"\0" * 10 + struct.pack("<IIIIIIII", count, directory, 0, 4096, mini_fat, 1, _END, 0)
    listed = [*range(own, own + count)]
    return head + struct.pack("<109I", *listed, *[_FREE] * (109 - count)) + b"".join(sectors) + whole
