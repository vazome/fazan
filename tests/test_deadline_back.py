"""Counting back from a day, such as a hearing: `fazan deadline --before`."""
from __future__ import annotations

import contextlib
from datetime import date
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from fazan import deadline, evidence, kit, recheck

HEARING = "2026-06-15"  # a Monday


def back(regime: str, day: str = HEARING, *, holidays: tuple[str, ...] = (), **how: object) -> dict[str, object]:
    return deadline.compute(start=date.fromisoformat(day), regime=regime, before=True, holidays={date.fromisoformat(h) for h in holidays}, **how)  # type: ignore[arg-type]


class CountingBack(unittest.TestCase):
    def refused(self, *args: object, **how: object) -> str:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            back(*args, **how)  # type: ignore[arg-type]
        return err.getvalue()

    def run_kit(self, *args: str) -> str:
        out = io.StringIO()
        with mock.patch("sys.argv", ["fazan", "deadline", *args]), contextlib.redirect_stdout(out):
            kit.main()
        return out.getvalue()

    def test_the_day_itself_is_not_counted_and_whole_days_can_be_asked_for(self) -> None:
        for regime in deadline.REGIMES:
            self.assertEqual(back(regime, "2026-06-12", days=3)["last_day"], "2026-06-09", regime)
        self.assertEqual(back("eu", days=5, full_days=True)["last_day"], "2026-06-09")
        self.assertEqual(back("eu", days=5)["other_reading"], "2026-06-09")
        self.assertEqual(back("eu", days=5, start_inclusive=True)["last_day"], "2026-06-11")
        self.assertEqual(back("civil", months=1)["last_day"], "2026-05-15")
        self.assertEqual(back("civil", years=4)["last_day"], "2022-06-15")

    def test_eu_law_leaves_the_end_on_a_day_off(self) -> None:
        result = back("eu", days=8)
        self.assertEqual((result["last_day"], result["day_off"], result["possible_days"]), ("2026-06-07", "weekend", {}))
        self.assertIn("Art. 3(4), second subparagraph", self.refused("eu", days=8, if_day_off="later"))

    def test_eu_law_wants_two_working_days_also_backwards(self) -> None:
        result = back("eu", days=2)
        self.assertEqual((result["last_day"], [s["date"] for s in result["skipped"]]), ("2026-06-11", []))
        self.assertEqual(back("eu", days=2, holidays=("2026-06-12",))["last_day"], "2026-06-10")
        result = back("eu", "2026-06-16", days=2, holidays=("2026-06-12",))
        self.assertEqual((result["last_day"], [s["date"] for s in result["skipped"]]), ("2026-06-11", ["2026-06-13", "2026-06-12"]))
        self.assertEqual(back("eu", days=1)["last_day"], "2026-06-14")

    def test_where_the_law_is_silent_both_days_are_shown_and_the_earlier_one_is_taken(self) -> None:
        for regime, how, days in (
            ("civil", {"days": 8}, {"earlier": "2026-06-05", "stay": "2026-06-07"}),
            ("ecthr", {"days": 8}, {"earlier": "2026-06-05", "stay": "2026-06-07"}),
            ("es-admin", {"days": 8, "calendar_days": True}, {"earlier": "2026-06-05", "later": "2026-06-08"}),
            ("es-court", {"months": 3, "holidays": ("2026-03-16",)}, {"earlier": "2026-03-13", "later": "2026-03-17"}),
            ("es-admin", {"days": 2, "calendar_days": True}, {"earlier": "2026-06-12", "stay": "2026-06-13"}),  # behind it only the hearing itself
        ):
            result = back(regime, **how)
            self.assertEqual((result["possible_days"], result["last_day"]), (days, days["earlier"]), regime)
            told = deadline.format_markdown(result)
            self.assertIn("NOT SETTLED", told)
            for day in days.values():
                self.assertIn(day, told)
            self.assertRegex(told, "no rule on counting back|says nothing on counting back")
        self.assertIn("no working day is left", self.refused("es-admin", days=2, calendar_days=True, if_day_off="later"))

    def test_the_user_chooses_the_direction(self) -> None:
        for how, day in (("earlier", "2026-06-05"), ("later", "2026-06-08"), ("stay", "2026-06-07")):
            result = back("civil", days=8, if_day_off=how)
            self.assertEqual((result["last_day"], result["possible_days"]), (day, {}))
            self.assertIn("as you chose with --if-day-off", deadline.format_markdown(result))

    def test_working_days_skip_days_off_and_each_is_named(self) -> None:
        result = back("es-admin", days=5, holidays=("2026-06-11",))
        self.assertEqual((result["last_day"], result["possible_days"]), ("2026-06-05", {}))
        self.assertEqual([s["date"] for s in result["skipped"]], ["2026-06-14", "2026-06-13", "2026-06-11", "2026-06-07", "2026-06-06"])
        told = deadline.format_markdown(back("es-court", "2026-09-03", days=5))
        self.assertIn("Last day: Wednesday 29 July 2026 (2026-07-29).", told)
        self.assertEqual(told.count("2026-08-"), 31)
        self.assertNotIn("rolling", deadline.format_markdown(back("eu", days=8)))

    def test_the_end_of_a_month_august_and_the_old_law(self) -> None:
        result = back("es-court", "2026-10-31", months=2, holidays=("2026-01-01",))
        self.assertEqual((result["possible_days"], result["grace_day"]), ({"earlier": "2026-07-31", "later": "2026-09-01"}, None))
        self.assertIn("crosses August", " ".join(result["warnings"]))
        self.assertIn("has no day 31", " ".join(back("eu", "2026-03-31", months=1)["warnings"]))
        result = back("es-admin", "2016-10-04", days=3)  # Saturday 1 October 2016 was still a working day
        self.assertEqual(result["last_day"], "2016-09-30")
        self.assertIn("Part of the period is before 2016-10-02", " ".join(result["warnings"]))

    def test_options_that_do_not_fit(self) -> None:
        self.assertIn("choose one", self.refused("eu", days=5, full_days=True, start_inclusive=True))
        self.assertIn("cannot be used with --before", self.refused("es-court", months=1, pause_august_months=True))
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            deadline.compute(start=date(2026, 6, 15), regime="civil", days=5, if_day_off="later")
        self.assertIn("only to counting back", err.getvalue())
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            deadline.compute(start=date(2026, 6, 15), regime="civil", days=-5)
        self.assertIn("use --before", err.getvalue())
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            self.run_kit("--from", HEARING, "--before", HEARING, "--days", "5", "--regime", "eu")

    def test_the_record_is_checked_like_any_other(self) -> None:
        with tempfile.TemporaryDirectory() as held:
            case = Path(held)
            (case / "case.toml").write_text(f'[events]\nhearing = "{HEARING}"\n', encoding="utf-8")
            said = self.run_kit("--before", HEARING, "--days", "8", "--regime", "civil", "--case", str(case))
            self.assertIn("Last day: Friday 5 June 2026", said)
            self.assertIn("NOT SETTLED", said)
            self.assertIn("Skipped:  2026-06-07 Sunday (weekend), 2026-06-06 Saturday (weekend)", said)
            record = json.loads((case / "sources" / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[-1])
            link = f"[calculation](sources/{record['file']})"

            def check(words: str) -> dict[str, object]:
                (case / "answer.md").write_text(f"{words} {link}\n", encoding="utf-8")
                return evidence.verify(case / "answer.md", {"hearing": HEARING.replace("-", "")})

            right = check("The deadline is eight days before 15 June 2026, so the last day is 5 June 2026.")
            self.assertEqual(right["result"], "passed", right["problems"])
            self.assertIn("the law does not say where this period counted back ends (2026-06-05 or 2026-06-07)", " ".join(right["warnings"]))
            self.assertEqual(check("The last day is 7 June 2026.")["result"], "blocked")
            self.assertEqual(check("The deadline is 15 June 2026.")["result"], "blocked")
            self.assertEqual(check("The first day of the period is 16 June 2026.")["result"], "blocked")
            self.assertEqual(deadline.recompute_record(record)["last_day"], record["deadline"])
            self.assertEqual(recheck._compare(record, [], "", str(case / "sources"))["state"], "same")
            self.assertEqual(recheck._compare(record | {"deadline": "2026-06-08"}, [], "", str(case / "sources"))["state"], "changed")


if __name__ == "__main__":
    unittest.main()
