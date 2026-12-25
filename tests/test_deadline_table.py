"""Every regime with every option on the dates where the rules change: the results must stay exactly as they were."""
from __future__ import annotations

import contextlib
from datetime import date
import hashlib
import io
import itertools
import json
import unittest

from fazan import deadline

OPTIONS = ("start_inclusive", "include_august", "include_christmas", "pause_august_months", "calendar_days", "working_days")
PERIODS = [("days", 1), ("days", 2), ("days", 10), ("days", 30), ("months", 1), ("months", 2), ("months", 13), ("years", 1)]
STARTS = [
    "2003-12-23", "2004-01-14", "2004-01-15", "2004-12-23", "2004-02-29",  # Saturdays, 24 and 31 December (2004)
    "2015-07-31", "2016-09-23", "2016-10-01", "2016-10-02",  # Saturdays in administrative procedure (2016)
    "2021-12-23", "2022-12-21", "2022-12-24", "2025-12-30",  # Christmas recess (2022)
    "2026-01-31", "2026-07-15", "2026-07-31", "2026-08-10", "2026-08-31", "2026-09-04", "2026-09-05",  # month ends, August, Friday, Saturday
]
HOLIDAYS = [(), ("2004-01-19", "2016-10-03", "2022-12-26", "2026-01-06", "2026-03-02", "2026-09-07", "2026-10-12")]

# regime, start, period, options: last day, day of grace, number of days skipped, number of warnings
ROWS = [
    ("eu", "2026-09-04", ("days", 2), (), "2026-09-08", None, 0, 1),
    ("eu", "2026-09-04", ("days", 2), ("working_days",), "2026-09-08", None, 2, 1),
    ("eu", "2026-01-31", ("months", 1), (), "2026-03-02", None, 2, 1),
    ("eu", "2026-07-31", ("days", 10), ("start_inclusive",), "2026-08-10", None, 1, 1),
    ("civil", "2026-01-31", ("months", 1), (), "2026-02-28", None, 0, 0),
    ("civil", "2004-02-29", ("years", 1), (), "2005-02-28", None, 0, 0),
    ("civil", "2026-09-04", ("days", 1), (), "2026-09-05", None, 0, 0),
    ("es-admin", "2016-09-23", ("days", 10), (), "2016-10-05", None, 2, 2),
    ("es-admin", "2016-10-01", ("days", 10), (), "2016-10-14", None, 3, 2),
    ("es-admin", "2016-10-02", ("days", 10), (), "2016-10-14", None, 2, 1),
    ("es-admin", "2026-09-04", ("days", 1), ("calendar_days",), "2026-09-07", None, 2, 1),
    ("es-admin", "2026-07-31", ("days", 10), (), "2026-08-14", None, 4, 1),
    ("es-admin", "2026-07-31", ("months", 1), (), "2026-08-31", None, 0, 1),
    ("es-court", "2003-12-23", ("days", 1), (), "2003-12-24", "2003-12-25", 0, 2),
    ("es-court", "2004-01-15", ("days", 2), (), "2004-01-19", "2004-01-20", 2, 2),
    ("es-court", "2004-12-23", ("days", 1), (), "2004-12-27", "2004-12-28", 3, 2),
    ("es-court", "2021-12-23", ("days", 10), (), "2022-01-10", "2022-01-11", 8, 2),
    ("es-court", "2022-12-21", ("days", 10), (), "2023-01-18", "2023-01-19", 18, 2),
    ("es-court", "2022-12-21", ("days", 10), ("include_christmas",), "2023-01-04", "2023-01-05", 4, 2),
    ("es-court", "2026-07-31", ("days", 10), (), "2026-09-14", "2026-09-15", 35, 1),
    ("es-court", "2026-07-31", ("days", 10), ("include_august",), "2026-08-14", "2026-08-17", 4, 1),
    ("es-court", "2026-07-15", ("months", 1), (), "2026-09-01", "2026-09-02", 17, 2),
    ("es-court", "2026-07-15", ("months", 2), ("pause_august_months",), "2026-10-15", "2026-10-16", 1, 1),
    ("es-court", "2026-08-10", ("months", 2), ("pause_august_months",), "2026-11-02", "2026-11-03", 2, 1),
    ("es-court", "2026-01-31", ("months", 1), (), "2026-03-02", "2026-03-03", 2, 1),
    ("ecthr", "2026-09-04", ("days", 1), (), "2026-09-05", None, 0, 0),
    ("ecthr", "2026-07-31", ("months", 2), (), "2026-09-30", None, 0, 0),
    ("ecthr", "2026-01-31", ("months", 1), (), "2026-02-28", None, 0, 0),
]
DIGESTS = {
    "eu": "14c87531b4a7794f",
    "civil": "e19198abd072417b",
    "es-admin": "89b59297063c4440",
    "es-court": "081ffe3bf5c19801",
    "ecthr": "91a8a072857e80ab",
}


def _result(regime: str, start: str, period: tuple[str, int], options: tuple[str, ...], holidays: tuple[str, ...] = ()) -> object:
    """What compute returns, or the message with which it refuses."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        try:
            return deadline.compute(
                start=date.fromisoformat(start), regime=regime, holidays={date.fromisoformat(h) for h in holidays},
                **{period[0]: period[1]}, **dict.fromkeys(options, True),
            )
        except SystemExit as exc:
            return [exc.code, err.getvalue()]


class TestDeadlineTable(unittest.TestCase):
    maxDiff = None

    def test_the_dates_on_which_the_rules_change(self) -> None:
        for regime, start, period, options, *expected in ROWS:
            with self.subTest(regime=regime, start=start, period=period, options=options):
                r = _result(regime, start, period, options)
                self.assertIsInstance(r, dict)
                self.assertEqual([r["last_day"], r["grace_day"], len(r["skipped"]), len(r["warnings"])], expected)

    def test_all_combinations_give_the_same_complete_results(self) -> None:
        """One digest for each regime over whole results and refusals: a changed word or date changes it."""
        sets_of_options = [s for n in range(3) for s in itertools.combinations(OPTIONS, n)]
        found = {}
        for regime in deadline.REGIMES:
            digest = hashlib.sha256()
            for case in itertools.product(STARTS, PERIODS, sets_of_options, HOLIDAYS):
                digest.update(json.dumps(_result(regime, *case), sort_keys=True).encode())
            found[regime] = digest.hexdigest()[:16]
        self.assertEqual(found, DIGESTS)


if __name__ == "__main__":
    unittest.main()
