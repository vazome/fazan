"""The first day of a change, as far as a source lets anybody know it. For sources that file a text under the day a change was made."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import re
from typing import Any, Iterable

from fazan import _law

NEVER = "99991231"


@dataclass(frozen=True)
class Start:
    """`sure` is a day by which the change had started, `earliest` one before which it had not."""

    earliest: str
    sure: str
    told: str = ""  # what the day rests on, when the reader has to know it

    @property
    def certain(self) -> bool:
        return self.earliest == self.sure


def on_day(day: str) -> Start:
    return Start(day, day)


def wide(starts: Iterable[Start]) -> Start:
    held = list(starts)
    return Start(min(s.earliest for s in held), max(s.sure for s in held))


def plus(day: str, days: int = 0, months: int = 0) -> str:
    start = date.fromisoformat(_law._iso_date(day))
    year, month = divmod(start.year * 12 + start.month - 1 + months, 12)
    for last in range(start.day, 0, -1):
        try:
            return (date(year, month + 1, last) + timedelta(days)).strftime("%Y%m%d")
        except ValueError:
            continue
    raise AssertionError(day)


# ---------------- the closing section of an act, in German, French or Italian ----------------

_CLOSING = re.compile(r"in-?\s?kraft|en vigueur|in vigore", re.I)
_BEGIN = re.compile(r"\b(?:tritt|treten)\b.*?\bin\s+Kraft\b|\bentre(?:nt|ra|ront)?\b.{0,30}?en vigueur|\bentra(?:no)?\b.{0,30}?in vigore", re.I | re.S)
_MONTH = "|".join(_law.MONTHS)
_SENTENCE = re.compile(rf"(?<=[a-zäöüß)])\.\s+(?=[A-ZÄÖÜ§])|\s(?=\(\d{{1,2}}\)\s)|(?:^|\s)\d{{1,2}}\.\s+(?!(?:{_MONTH})\b)(?=(?-i:[A-ZÄÖÜ§]))", re.I)
_REST = re.compile(r"\b(?:übrigen?|restlichen?|autres dispositions|altre disposizioni|rimanenti)\b", re.I)
_EXCEPT = re.compile(r"\b(?:mit Ausnahme|ausgenommen|à l[’']exception|ad eccezione)\b(.*)", re.I | re.S)
_SOON = re.compile(r"\b(?:Verkündung|Kundmachung|Veröffentlichung|Publikation|publication|pubblicazione)\b", re.I)
_SIGN = r"(?:§+|\bArt(?:\.|ikeln?|icles?|icol[oi])?(?=\s*\d))"
_PIECE = re.compile(
    r"\b(?:Abs(?:atz(?:es)?|ätzen?|\.)|al(?:inéas?|\.)|cpv\.)\s*\d+[a-z]*(?:\s*(?:bis|[-–])\s*\d+[a-z]*)?"
    r"|\b(?:Satz|Sätzen?|Halbsatz|Nr\.|Nummern?|Ziff(?:ern?|\.)|Buchst(?:aben?|\.)|Bst\.|lit\.|let\.|lett\.|ch\.)\s*(?:\d+|[a-z])\b(?:\s*(?:bis|und|et|e|[-–])\s*(?:\d+|[a-z])\b)*", re.I
)


def names(sentence: str, key: str) -> bool:
    """Whether a sentence names a section such as "5", "42a" or "5bis", alone or in "§§ 5 bis 9". A number that may be one counts."""
    bare = re.sub(rf"\([^()]*\)|\b\d{{1,2}}(?:\.|er|º|°)?\s+(?:{_MONTH})\s+\d{{4}}", " ", sentence, flags=re.I)
    bare = _PIECE.sub(" ", bare)
    sign, whole = re.search(_SIGN, bare, re.I), re.match(r"\d+", key)
    if not sign or not whole:
        return False
    said = bare[sign.end() :]
    if any(int(a) <= int(whole[0]) <= int(b) for a, b in re.findall(r"(\d+)[a-z]*\s*(?:bis|à|[-–])\s*(\d+)", said)):
        return True
    return key.lower() in {re.sub(r"\s", "", n).lower() for n in re.findall(r"(?<![\w.])\d+(?:bis|ter|quater|quinquies|\s?[a-z])?(?!\w)", said, re.I)}


def apart(units: Iterable[Any], key: str, day: str) -> tuple[str, str]:
    """An act can start in steps, and the source then dates its first text from the first step.

    (the sentence by which this section, or a part of it, had not surely started on the day, or ""; the last day, up to this one, on which a part of it started, or "")."""
    held = list(units)
    said = [s for n, u in enumerate(held) if _CLOSING.search(u.title) or n >= len(held) - 3 for s in _SENTENCE.split(" ".join(u.lines)) if s and _BEGIN.search(s)]
    started = ""
    for s in said:
        days, named = _law.dates_in(s), names(s, key)
        if days and max(days) > day and (named or _REST.search(s)):
            return s, ""
        if days and (named or _REST.search(s)):
            started = max(started, *days)
        if not days and named and not _SOON.search(s) and re.match(rf"\W*(?:(?:Die|Der|Das|Les?|L[’']|Gli|Il)\s*)?{_SIGN}", s, re.I):
            return s, ""  # "§ 5 starts together with the act on ..."
    for s in said:
        if (left := _EXCEPT.search(s)) and names(left[1], key) and not any(names(other, key) for other in said if other is not s):
            return s, ""
    return "", started
