"""The first day of a change, as far as a source lets anybody know it. For sources that file a text under the day a change was made."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable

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
