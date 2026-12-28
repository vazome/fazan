"""What the Australian states share whose versions are files with a history at the end: the provisions of such a file, and on which day
the parts of an act began. South Australia writes "1.7.2024 except ss 5 and 7—9—1.3.2025", Western Australia "s. 1 and 2: 21 Jan 1988".
"""
from __future__ import annotations

import re

from fazan.au import _SCHEDULE, _label, _schedule_key, _slug
from fazan.au_states import File, Unit
from fazan.rtf import RAISED

# ---------------- when the parts of an act began ----------------

Piece = tuple[str | None, str]  # (the provisions it names, None for all the others; the day, au_states.NEVER for one not fixed yet)
_BRACKETS = r"\((?:[^()]|\([^()]*\))*\)"
_ASIDE = re.compile(r"\((?:as|being|see|to the extent)\b(?:[^()]|\([^()]*\))*\)|\((?=[^()]*(?:Gazette|\bSL \d{4}))(?:[^()]|\([^()]*\))*\)", re.I)
_LISTED = re.compile(
    r"(?P<kind>\b(?:ss?|rr?|cll?|sections?|regulations?|clauses?)\b\.?(?=\s*\d))"
    r"|(?P<wide>\b(?:Pts?|Chs?|Divs?|Subdivs?|Parts?|Chapters?|Divisions?)\b\.?\s*\w+(?![\w\s.]*\((?:ss?|rr?|cll?)\b))"
    r"|(?P<schedule>\bSch(?:s|edules?)?\b\.?)|(?P<n>(?<![\w(])\d+[A-Z]*(?:\.\d+)?)(?P<sub>(?:\(\w+\))*)|(?P<loose>\(\w{1,6}\))|(?P<to>[—–-]|\bto\b)",
)


def _order(number: str) -> tuple[int, str]:
    found = re.match(r"(\d+)(.*)", number.lower())
    return (int(found[1]), found[2]) if found else (0, number.lower())


def covers(listed: str, key: str) -> str:
    """Whether a list such as "ss 4, 5(1), 6—23 and Sch 1" holds a section: yes, part, no, or open when it names whole Parts."""
    if key.startswith("sch"):
        return "open" if re.search(r"\bSch", listed) else "no"
    if not re.match(r"\d", key):
        return "open"
    out, wide, sections, before, ranged = "no", False, True, "", False
    for m in _LISTED.finditer(_ASIDE.sub(" ", listed)):
        if m["kind"]:
            sections, before, ranged = m["kind"][0].lower() in "sr", "", False
        elif m["schedule"]:
            sections, before, ranged = False, "", False
        elif m["wide"]:
            wide, sections, before, ranged = True, False, "", False  # "Pts 4, 9 and 10" names no section 9
        elif m["loose"]:  # "24(2)—(5), 38": more of section 24
            before, ranged = "", False
        elif m["to"]:
            ranged = bool(before)
        elif sections:
            number = m["n"].lower()
            if number == key:
                out = "part" if m["sub"] or out == "part" else "yes"
            elif ranged and _order(before) < _order(key) < _order(number):
                out = "yes"
            before, ranged = number, False
    return "open" if out == "no" and wide else out


def began(pieces: list[Piece], key: str) -> str:
    """The day on which a provision began, au_states.NEVER, or "" when these words leave it open."""
    if len(pieces) == 1 and pieces[0][0] is None:
        return pieces[0][1]
    held = [(covers(listed, key), day) for listed, day in pieces if listed is not None]
    rest = [day for listed, day in pieces if listed is None]
    if any(how in ("part", "open") for how, _ in held):
        return ""
    days = {day for how, day in held if how == "yes"} or (set(rest) if len(rest) == 1 else set())
    return days.pop() if len(days) == 1 else ""


# ---------------- a file: its provisions ----------------


def words(text: str) -> str:
    """A raised figure that points to a note is left out, since it is no word of the law; any other is written ^2."""
    text = re.sub(rf"(?<=[a-z]{{3}})(?P<stop>[.,;:)”\"']*)\s?{RAISED}\d{{1,2}}(?!\d)", r"\g<stop>", text)
    return " ".join(text.replace(f" {RAISED}", "^").replace(RAISED, "^").replace("\u2011", "-").split())


class Paged(File):
    """A file that a reader goes through from the top: it tells of each heading and each line."""

    def __init__(self, code: str, url: str, body: bytes, retrieved: str, **facts: str) -> None:
        self.code, self.url, self.body, self.retrieved = code, url, body, retrieved
        self.facts = {"in.force": "allinforce"} | {k.replace("_", "."): v for k, v in facts.items()}
        self.units: list[Unit] = []
        self.said: list[str] = []
        self.schedule = ""
        self.heads: dict[int, str] = {}
        self.unit: Unit | None = None

    def _add(self, key: str, label: str, title: str) -> Unit:
        self.unit = Unit(key, label, title, " / ".join(self.heads[n] for n in sorted(self.heads)))
        self.units.append(self.unit)
        return self.unit

    def head(self, rank: int, text: str) -> None:
        """A Part, a Division or another heading that holds provisions."""
        self.heads = {n: h for n, h in self.heads.items() if n < rank} | {rank: text}
        self.unit = None

    def open_schedule(self, text: str) -> None:
        named = _SCHEDULE.match(text)
        self.schedule = _schedule_key(named) if named else _slug(text)[:50].strip("-")
        self.heads = {}
        self._add(self.schedule, _label(self.schedule) if named else text, re.sub(r"^[\s—–:-]+", "", text[named.end() :]) if named else "")
        self.heads = {0: text}

    def section(self, number: str, title: str) -> Unit:
        key = "-".join(filter(None, (self.schedule, _slug(number or title)[:50].strip("-"))))
        return self._add(key, _label(key) if number else title, title if number else "")

    def line(self, text: str) -> None:
        """Words of the provision that is open, or of the heading when they stand right under it."""
        if self.unit is None:
            last = self.heads[max(self.heads)] if self.heads else "Preamble"
            self._add("-".join(filter(None, (self.schedule, _slug(last)[:50].strip("-")))), last, "")
        self.unit.lines.append(text)

    def owned(self, titles: dict[str, str]) -> None:
        """Tells which provisions speak of an act that changed this one: "Transitional provisions for the Housing Amendment Act 2021"."""
        for unit in self.units:
            place = f"{unit.place} / {unit.title}"
            unit.above = unit.above | {maker for title, maker in titles.items() if title in place}
