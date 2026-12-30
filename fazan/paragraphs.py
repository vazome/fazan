"""The numbers that the publisher of a judgment prints before its paragraphs. A number that is not certain is never given."""
from __future__ import annotations

from bisect import bisect_right
from functools import lru_cache
import re
from typing import NamedTuple

# How a paragraph shows its number: on a line of its own, before its words, or run together with them (EUR-Lex, about 1975 to 1980).
_FORMS = (
    re.compile(r"(\d{1,4})\s*$"),
    re.compile(r"(\d{1,4})\.\s*$"),
    re.compile(r"(\d{1,4})\s+(?=\d{0,2} ?[^\W\d_a-zß-öø-ÿ]|[\"'“‘«(\[])"),
    re.compile(r"(\d{1,4})\s?\.\s+(?=\S)"),
    re.compile(r"\[(\d{1,4})\]"),
    re.compile(r"(\d{1,4})(?=[^\W\d_a-zß-öø-ÿ]{2})"),
)
# "..., paragraph" / "35" / "and the case-law cited": the number of a paragraph in another judgment, on a line of its own.
_CITED_BEFORE = re.compile(r"(?:\b(?:paragraphs?|paras?\.?|points?|apartados?|puntos?|and|to|et|à|y|a|e|n[o°º]?\.?|pages?|p\.|articles?|art[ií]culos?)|[,(\[/§–-])\s*$", re.I)
_CITED_AFTER = re.compile(r"\s*[,;.)\]:/–-]")
_END = re.compile(r"^\W*(?:on those grounds|en virtud de todo lo expuesto|par ces motifs|for these reasons|operative part|fallo|dispositif)\b", re.I)
FEWEST = 5  # fewer numbers can be a list inside a text without numbered paragraphs


class Numbering(NamedTuple):
    """Where each paragraph can begin: first[n - 1] is the earliest line for number n, last[n - 1] the latest. Equal lines are certain."""

    first: tuple[int, ...]
    last: tuple[int, ...]
    end: int  # the first line after the last paragraph
    closed: bool = True  # no other numbers follow it, as those of a dissent do

    def at(self, line: int) -> tuple[int, ...]:
        """The numbers that the paragraph of this line can have: one when it is certain, none before the first and after the last paragraph."""
        if not self.first or line < self.first[0] or line >= self.end:
            return ()
        lowest = bisect_right(self.last, line)  # every one up to here has begun
        return tuple(range(max(lowest, 1), bisect_right(self.first, line) + 1))

    def begins(self, line: int) -> bool:
        """Whether a paragraph certainly begins on this line."""
        at = bisect_right(self.first, line) - 1
        return at >= 0 and self.first[at] == self.last[at] == line


NONE = Numbering((), (), 0)


@lru_cache(maxsize=32)
def numbering(body: str) -> Numbering:
    """The numbers 1, 2, 3 ... of the paragraphs of a judgment. NONE when it has none, or when they do not run through its text."""
    lines = body.splitlines()
    size = [0]
    for line in lines:
        size.append(size[-1] + len(line))
    best = NONE
    for form in _FORMS:
        places: dict[int, list[int]] = {}
        for at, line in enumerate(lines):
            if not (m := form.match(line)):
                continue
            above = next((x for x in reversed(lines[max(0, at - 3) : at]) if x.strip()), "")
            below = next((x for x in lines[at + 1 : at + 4] if x.strip()), "") if m.end() == len(line) else ""
            if not _CITED_BEFORE.search(above) and not _CITED_AFTER.match(below):
                places.setdefault(int(m[1]), []).append(at)
        first: list[int] = []
        missing: set[int] = set()  # a number that the publisher left out: the text goes from 71 to 73
        after = lambda number: next((x for x in places.get(number, ()) if not first or x > first[-1]), None)  # noqa: E731
        while True:
            if (at := after(len(first) + 1)) is None:
                if not first or len(missing) == 3 or after(len(first) + 2) is None:
                    break
                missing.add(len(first) + 1)
                at = first[-1] + 1
            first.append(at)
        if len(first) < max(FEWEST, len(best.first) + 1):
            continue
        last = [max(places[len(first)])]
        for number in range(len(first) - 1, 0, -1):
            last.append(last[-1] if number in missing else max(x for x in places[number] if x < last[-1]))
        end = next((n for n in range(first[-1] + 1, len(lines)) if _END.match(lines[n]) or lines[n].startswith("#")), len(lines))
        if size[first[-1]] - size[first[0]] >= size[-1] / 2:
            end = max(end, last[0] + 1)
            best = Numbering(tuple(first), tuple(reversed(last)), end, not any(x > first[-1] for found in places.values() for x in found))
    return best
