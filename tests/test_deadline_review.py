"""Offline tests for `fazan deadline`, `fazan review`, `fazan check --require-review`, and checker soundness."""
from __future__ import annotations

import contextlib
from datetime import date
import hashlib
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock

from fazan import deadline, doubts, evidence, kit, recheck, review
from fazan._http import EXIT_BLOCKED, EXIT_OK, EXIT_USAGE


def _run_cli(*args: str) -> tuple[int, str, str]:
    out, err, code = io.StringIO(), io.StringIO(), EXIT_OK
    with mock.patch("sys.argv", ["fazan", *args]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            kit.main()
        except SystemExit as exc:
            code = int(exc.code or 0)
    return code, out.getvalue(), err.getvalue()


class TestDeadline(unittest.TestCase):
    def test_answering_md_worked_examples_match_all_five_regimes(self) -> None:
        hols = {date(2026, 12, 25), date(2027, 1, 1), date(2027, 1, 6)}
        expected = {
            "eu": ("2027-01-04", "Monday 4 January 2027"),
            "civil": ("2027-01-02", "Saturday 2 January 2027"),
            "es-admin": ("2027-01-11", "Monday 11 January 2027"),
            "es-court": ("2027-01-20", "Wednesday 20 January 2027"),
            "ecthr": ("2027-01-02", "Saturday 2 January 2027"),
        }
        for regime, (iso, human) in expected.items():
            with self.subTest(regime=regime):
                res = deadline.compute(start=date(2026, 12, 23), days=10, regime=regime, holidays=hols)
                self.assertEqual((res["last_day"], res["last_day_human"]), (iso, human))
        self.assertEqual(deadline.compute(start=date(2026, 12, 23), days=10, regime="es-court", holidays=hols)["grace_day"], "2027-01-21")

    def test_historical_spanish_reforms_are_respected(self) -> None:
        # Pre-LO 19/2003 (before 2004-01-15): Saturdays, 24 Dec, and 31 Dec counted as court working days.
        self.assertEqual(deadline.compute(start=date(2003, 5, 8), days=5, regime="es-court")["last_day"], "2003-05-14")
        self.assertEqual(deadline.compute(start=date(2003, 12, 23), days=1, regime="es-court")["last_day"], "2003-12-24")
        # 2004-01-15..2022-12-23 (pre-LO 14/2022): Saturdays plus only 24 & 31 Dec were court-excluded (not 24 Dec-6 Jan).
        hols_2019 = {date(2019, 12, 25), date(2020, 1, 1)}
        self.assertEqual(deadline.compute(start=date(2019, 12, 20), days=5, regime="es-court", holidays=hols_2019)["last_day"], "2020-01-02")
        self.assertEqual(deadline.compute(start=date(2021, 12, 27), days=1, regime="es-court")["last_day"], "2021-12-28")
        # Pre-Law 39/2015 (before 2016-10-02): Saturdays counted as working days under Law 30/1992 art. 48 (7,8,9,11,12,13,14,15,16,18 May).
        self.assertEqual(deadline.compute(start=date(2015, 5, 6), days=10, regime="es-admin")["last_day"], "2015-05-18")
        self.assertEqual(deadline.compute(start=date(2015, 5, 6), days=10, regime="es-admin", holidays={date(2015, 5, 15)})["last_day"], "2015-05-19")

    def test_eu_art_3_5_minimum_two_working_days_and_working_days_override(self) -> None:
        # Reg. 1182/71 art. 3(5): >= 2 days must include at least 2 working days.
        self.assertEqual(deadline.compute(start=date(2026, 1, 9), days=2, regime="eu")["last_day"], "2026-01-13")
        self.assertEqual(deadline.compute(start=date(2026, 1, 9), days=2, regime="eu", holidays={date(2026, 1, 12)})["last_day"], "2026-01-14")
        self.assertEqual(deadline.compute(start=date(2026, 9, 4), days=2, regime="eu")["last_day"], "2026-09-08")
        self.assertEqual(deadline.compute(start=date(2026, 9, 4), days=3, regime="eu")["last_day"], "2026-09-08")
        # --working-days for EU and --calendar-days for es-admin (still rolling off Sunday).
        self.assertEqual(deadline.compute(start=date(2026, 9, 4), days=3, regime="eu", working_days=True)["last_day"], "2026-09-09")
        self.assertEqual(deadline.compute(start=date(2026, 9, 3), days=3, regime="es-admin", calendar_days=True)["last_day"], "2026-09-07")

    def test_august_recess_overrides_and_month_anchor_day_preservation(self) -> None:
        # 5 working days from 2026-07-31: skips August by default, counts August with --include-august.
        self.assertEqual(deadline.compute(start=date(2026, 7, 31), days=5, regime="es-court")["last_day"], "2026-09-07")
        self.assertEqual(deadline.compute(start=date(2026, 7, 31), days=5, regime="es-court", include_august=True)["last_day"], "2026-08-07")
        # Month-end clamping: 1 month from 31 Jan 2026 -> 28 Feb (Sat); civil stays, eu rolls to Mon 2 Mar.
        self.assertEqual(deadline.compute(start=date(2026, 1, 31), months=1, regime="civil")["last_day"], "2026-02-28")
        self.assertEqual(deadline.compute(start=date(2026, 1, 31), months=1, regime="eu")["last_day"], "2026-03-02")
        # --pause-august-months must NOT clamp intermediate short months (31 Jan + 2m -> 31 Mar, not 28 Mar; 31 Jul + 2m -> 31 Oct Sat -> 2 Nov).
        self.assertEqual(deadline.compute(start=date(2025, 1, 31), months=2, regime="es-court", pause_august_months=True)["last_day"], "2025-03-31")
        self.assertEqual(deadline.compute(start=date(2026, 7, 31), months=2, regime="es-court", pause_august_months=True)["last_day"], "2026-11-02")
        self.assertEqual(deadline.compute(start=date(2026, 7, 15), months=2, regime="es-court", pause_august_months=True)["last_day"], "2026-10-15")
        self.assertEqual(deadline.compute(start=date(2026, 8, 10), months=2, regime="es-court", pause_august_months=True)["last_day"], "2026-11-02")

    def test_cli_record_integrity_recheck_and_contradictory_deadline_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp) / "case"
            _run_cli("new", str(case), "delivery=2026-08-24")
            code, out, err = _run_cli("deadline", "--from", "2026-08-24", "--days", "14", "--regime", "eu", "--case", str(case))
            self.assertEqual(code, EXIT_OK, err)
            self.assertIn("Last day: Monday 7 September 2026 (2026-09-07)", out)
            self.assertNotIn('"sha256"', out)  # clean human stdout without raw JSON line
            saved = list((case / "sources").glob("deadline_eu_20260824_*.md"))
            self.assertEqual(len(saved), 1)
            self.assertIn("- **Flags:** none", saved[0].read_text(encoding="utf-8"))

            # Valid quotation passes without missing-deadline warning.
            answer = case / "answer.md"
            answer.write_text(
                f'The 14-day withdrawal deadline ends on "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                encoding="utf-8",
            )
            rep = evidence.verify(answer, {"delivery": "20260824"})
            self.assertEqual(rep["result"], "passed", rep)
            self.assertFalse(any("fazan deadline" in w for w in rep["warnings"]), rep["warnings"])

            # Contradictory dates beside the linked deadline record are BLOCKED across formats — including weekdays,
            # "from"/"on or before", start/event dates wrongly claimed as the deadline, and enactment-like wording.
            for wrong_prose, bad_iso in (
                (f'The 14-day withdrawal deadline expires on 20 September 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'The deadline expires on Monday 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'The deadline is on or before 20/09/2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'The deadline to withdraw from the contract is 20 Sep 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'The deadline, counted from delivery, is the 20th of September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'Send the notice on or before September 20 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'Under the directive you have a deadline of 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'The decision sets a deadline of 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'Your deadline is 24 August 2026 [deadline](sources/{saved[0].name}).\n', "2026-08-24"),
                (f'The withdrawal deadline is 1 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-01"),
                (f'The deadline expired on 7 August 2026 [deadline](sources/{saved[0].name}).\n', "2026-08-07"),
                (f'The deadline will be 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'The deadline expires at midnight on 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'The withdrawal period ends on 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'You must withdraw no later than 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'You must act no later than 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'You have to tell the seller by 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'The appeal must be lodged on or before 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'Debes actuar a más tardar el 20 de septiembre de 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'Vous devez agir au plus tard le 20 septembre 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'You must start the claim no later than 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'You must act promptly, but no later than 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'You must send your written withdrawal notice to the seller at its address no later than 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'You must not file later than 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'Notice must be given by 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'Le recours doit être déposé au plus tard le 20 septembre 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'Deberá actuar a más tardar el 20 de septiembre de 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'El consumidor debe enviar el aviso a más tardar el 20 de septiembre de 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'You have until 20 September 2026 to withdraw [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'You still have until Sunday 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'The consumer has until 20 September 2026 to send the notice [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'You can withdraw from the contract until 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'You may withdraw up to and including 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'Tienes hasta el 20 de septiembre de 2026 para desistir [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'El consumidor tiene de plazo hasta el 20 de septiembre de 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'Puedes desistir del contrato hasta el 20 de septiembre de 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'Vous avez jusqu’au 20 septembre 2026 pour vous rétracter [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'Deadline: 2026-09-20 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'The deadline ends 20 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'The deadline is 20 September [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'The withdrawal deadline ends on Sunday 20 September [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'El plazo termina el 20 de septiembre [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'El plazo vence el 20 de septiembre de 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-20"),
                (f'El plazo termina el 1 de septiembre de 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-01"),
                (f'The deadline is therefore 1 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-01"),
                (f'The right to withdraw lapses on 1 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-01"),
                (f'El plazo finalizó el 1 de septiembre de 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-01"),
                (f'El plazo terminó el martes 1 de septiembre de 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-01"),
                (f'El plazo acaba el 1 de septiembre de 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-01"),
                (f'El plazo expira el 1 de septiembre de 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-01"),
                (f'El plazo expiró el 1 de septiembre de 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-01"),
                (f'El plazo vencerá el 1 de septiembre de 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-01"),
                (f'The deadline passed on 1 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-01"),
                (f'The deadline would be 1 September 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-01"),
                (f'Le délai est le 1 septembre 2026 [deadline](sources/{saved[0].name}).\n', "2026-09-01"),
            ):
                with self.subTest(wrong_prose=wrong_prose[:50]):
                    answer.write_text(wrong_prose, encoding="utf-8")
                    rep_bad = evidence.verify(answer, {"delivery": "20260824", "notice": "20260901"})
                    self.assertEqual(rep_bad["result"], "blocked", rep_bad)
                    self.assertTrue(any(bad_iso in p["problem"] and "does not match the linked" in p["problem"] for p in rep_bad["problems"]), rep_bad["problems"])

            # Even unusual phrasing beside a linked deadline record warns on any unexplained date (zero silent passes).
            answer.write_text(
                f'For the withdrawal period, 20 September 2026 applies: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                encoding="utf-8",
            )
            rep_warn_odd = evidence.verify(answer, {"delivery": "20260824"})
            self.assertTrue(any("2026-09-20" in w for w in rep_warn_odd["warnings"]), rep_warn_odd["warnings"])

            # True event dates, enactment dates (incl. numbered acts), start-date prose, narrative/post-deadline actions do NOT false-block.
            for ok_prose in (
                f'Under the Act of 5 May 2020, Ley 39/2015, de 1 de octubre, and Regulation (EU) 2026/1 of 3 October 2026 the deadline is counted from delivery on 24 August 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'The deadline is 7 September: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'The 14-day deadline runs from the delivery note of 24 August 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'The deadline counted from the letter of 24 August 2026 is 7 September 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'El plazo empieza el 25 de agosto de 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'You missed the deadline, as the refusal of 10 September 2026 confirms: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'El plazo venció, pero el 10 de septiembre de 2026 presentó recurso: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'El plazo terminó y el 1 de septiembre de 2026 no había respuesta: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'You gave notice on 1 September 2026, before the deadline: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'The shop refused on 10 September 2026, after the deadline had passed: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'As of 25 December 2026 the deadline has passed: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'You tried to withdraw on 10 September 2026, too late: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'The appeal lodged on 10 September 2026 was late: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'This version of the rule applies until 31 December 2026; "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'You must act no later than 7 September 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'You must act before 8 September 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'The seller must refund you by 21 September 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'The refund must be made by 21 September 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'El vendedor debe enviar el reembolso a más tardar el 21 de septiembre de 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'You must return the goods, and the seller must refund you by 21 September 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'You must not wait by 20 September 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'You must keep the goods until 30 September 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'You have until 7 September 2026 to withdraw: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'The seller has until 21 September 2026 to refund you: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'You can keep using the headphones until 30 September 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'You can withdraw, and the seller has to refund you by 21 September 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'El vendedor tiene hasta el 21 de septiembre de 2026 para devolver el dinero: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'No puedes reclamar el reembolso hasta el 21 de septiembre de 2026: "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
                f'That refund is due by 15 September 2026; "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n',
            ):
                with self.subTest(ok_prose=ok_prose[:50]):
                    answer.write_text(ok_prose, encoding="utf-8")
                    rep_ok = evidence.verify(answer, {"delivery": "20260824", "notice": "20260901"})
                    self.assertEqual(rep_ok["result"], "passed", rep_ok)

            # Holidays may be listed in prose beside the linked record, but asserting a holiday AS the deadline BLOCKS!
            code, _, err = _run_cli("deadline", "--from", "2026-12-23", "--days", "10", "--regime", "es-admin", "--holidays", "2026-12-25,2027-01-01,2027-01-06", "--case", str(case))
            self.assertEqual(code, EXIT_OK, err)
            hol_file = next((case / "sources").glob("deadline_es-admin_*.md"))
            answer.write_text(
                f'Skipping the national holidays on 25 December 2026, 1 January 2027 and 6 January 2027, the 10-day administrative deadline ends on 11 January 2027: "Last day: Monday 11 January 2027 (2027-01-11)." [deadline](sources/{hol_file.name}).\n',
                encoding="utf-8",
            )
            self.assertEqual(evidence.verify(answer, {"delivery": "20261223"})["result"], "passed")
            answer.write_text(
                f'The administrative deadline ends on 6 January 2027: "Last day: Monday 11 January 2027 (2027-01-11)." [deadline](sources/{hol_file.name}).\n',
                encoding="utf-8",
            )
            rep_hol_bad = evidence.verify(answer, {"delivery": "20261223"})
            self.assertEqual(rep_hol_bad["result"], "blocked", rep_hol_bad)
            self.assertTrue(any("2027-01-06" in p["problem"] for p in rep_hol_bad["problems"]), rep_hol_bad["problems"])

            # An unrelated deadline citation does NOT silence a second uncomputed or contradictory deadline paragraph (including US dates, "until", and no-period phrasing).
            answer.write_text(
                f'The 14-day withdrawal deadline ends on "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{saved[0].name}).\n\n'
                "You must file within 25 days, by 2026-12-20.\n\n"
                "Your deadline is September 20, 2026.\n\n"
                "You must file by 21 September 2026.\n\n"
                "You have until 22 September 2026 to withdraw.\n\n"
                "You must file by 23 September.\n",
                encoding="utf-8",
            )
            rep_mix = evidence.verify(answer, {"delivery": "20260824"})
            self.assertTrue(any("2026-12-20" in w and "fazan deadline" in w for w in rep_mix["warnings"]), rep_mix["warnings"])
            self.assertTrue(any("2026-09-20" in w and "does not match" in w for w in rep_mix["warnings"]), rep_mix["warnings"])
            self.assertTrue(any("2026-09-21" in w and "does not match" in w for w in rep_mix["warnings"]), rep_mix["warnings"])
            self.assertTrue(any("2026-09-22" in w and "does not match" in w for w in rep_mix["warnings"]), rep_mix["warnings"])
            self.assertTrue(any("2026-09-23" in w and "does not match" in w for w in rep_mix["warnings"]), rep_mix["warnings"])

            # Changing case.toml dates triggers a stale-start warning on the old deadline record.
            rep_stale = evidence.verify(answer, {"delivery": "20260820"})
            self.assertTrue(any("not in case.toml events" in w for w in rep_stale["warnings"]), rep_stale["warnings"])

            # Recheck recomputes valid records as `same`, flags changed results, and rejects forged records without inputs.
            _, rec = evidence.read_source(saved[0])
            self.assertEqual(recheck._compare(rec, [], "", tmp)["state"], "same")
            self.assertEqual(recheck._compare({**rec, "deadline": "2099-01-01"}, [], "", tmp)["state"], "changed")
            self.assertEqual(recheck._compare({"source_url": "fazan://deadline", "file": "fake.md"}, [], "", tmp)["state"], "not_rechecked")

    def judged(self, *flags: str, **said: str) -> dict[str, dict]:
        """What the check says of each sentence, beside a calculation: 14 days from 24 August 2026 end on 7 September, unless `flags` say otherwise."""
        with tempfile.TemporaryDirectory() as tmp:
            case, out = Path(tmp) / "case", {}
            _run_cli("new", str(case), "delivery=2026-08-24")
            self.assertEqual(_run_cli("deadline", *(flags or ("--from", "2026-08-24", "--days", "14", "--regime", "eu")), "--case", str(case))[0], EXIT_OK)
            saved = next((case / "sources").glob("deadline_*.md")).name
            for name, sentence in said.items():
                (case / "answer.md").write_text(f"{sentence} [deadline](sources/{saved}).\n", encoding="utf-8")
                out[name] = evidence.verify(case / "answer.md", {"delivery": "20260824", "notice": "20260901"})
        return out

    def assertSays(self, wanted: str, words: str = "", *flags: str, sentences: tuple[str, ...]) -> None:
        """wanted: "blocked", "passed" (without a warning on dates) or "warned"."""
        for name, report in self.judged(*flags, **{f"n{n}": x for n, x in enumerate(sentences)}).items():
            with self.subTest(sentence=sentences[int(name[1:])]):
                told = " ".join(p["problem"] for p in report["problems"]) + " ".join(w for w in report["warnings"] if "date" in w)
                self.assertEqual("blocked" if report["result"] == "blocked" else "warned" if told else "passed", wanted, told)
                self.assertIn(words, told)

    def test_the_verb_may_after_a_number_is_no_month(self) -> None:
        self.assertSays("passed", sentences=(
            "The deadline under Article 5 may be extended.", "The deadline is 7 September 2026, and under Articles 3, 5 and 7 may change.", "The deadline in § 5 may move.",
            "The deadline for those under 18 may be longer.",
        ))
        # Where it can be the month it still is, also in small letters.
        self.assertSays("blocked", "2026-05-05", sentences=("The deadline is 5 may.", "The deadline is 5 May.", "The deadline is 5 may 2026.", "Under Article 5, the deadline is 5 may.", "Under Article 9, 5 may is the deadline."))

    def test_long_runs_of_digits_and_spaces_do_not_stall_the_check(self) -> None:
        start = time.monotonic()
        for text in ("Article " + "1" * 20000, "Article 5" + " " * 20000 + "x", "Articles " + "1, " * 8000 + "x"):
            self.assertNotIn("can", doubts._without_verb(text))
        self.assertLess(time.monotonic() - start, 2)

    def test_the_year_is_read_however_it_is_joined(self) -> None:
        """Without its year the date took the year of the calculation, and a deadline of another year passed."""
        self.assertSays("blocked", "2025-09-07", sentences=("The deadline is 7 September of 2025.", "The deadline is 7 September of the year 2025.", "El plazo termina el 7 de septiembre del año 2025.", "The deadline is September 7 of 2025."))
        self.assertSays("passed", sentences=("The deadline is 7 September of 2026.", "El plazo termina el 7 de septiembre del año 2026."))

    def test_a_date_with_the_month_first_is_read(self) -> None:
        """It was no date with the day first, and was skipped without a word."""
        self.assertSays("blocked", "2026-09-25", sentences=("The deadline is 9/25/2026.", "The deadline expires on 09/25/2026."))
        self.assertSays("warned", "2026-09-25", sentences=("The deadline is 7 September 2026, and the shop wrote on 9/25/2026.",))
        self.assertSays("passed", "", "--from", "2026-09-11", "--days", "14", "--regime", "eu", sentences=("The deadline is 9/25/2026.", "The deadline is 25/9/2026."))
        self.assertSays("blocked", "2026-07-09", sentences=("The deadline is 9/7/2026.",))
        self.assertSays("blocked", "does not exist", sentences=("The deadline is 31/09/2026.", "The deadline is 2/30/2026."))
        self.assertSays("passed", sentences=("The deadline is 7 September 2026, see file 40/50/2026.",))

    def test_a_deadline_in_numbers_that_can_be_two_days_does_not_pass(self) -> None:
        """9/10/2026 was read as 9 October without a word. The calculation here ends on 7 September 2026."""
        self.assertSays("passed", sentences=(
            "The deadline is 7 September 2026.", "The deadline is 2026-09-07.", "The deadline is 7.9.2026.",  # points: the day comes first
            "The deadline is Monday 7/9/2026.", "The deadline is Monday 9/7/2026.",  # 9 July and 7 September 2026: only one is a Monday
            "The deadline is 7 September 2026 (7/9/2026).", "The deadline is 9/7/2026 (7 September 2026).", "The deadline is 9/7/2026, that is, 2026-09-07.", "The deadline is 9/7/2026, i.e. 7 September 2026.",
            'The deadline is 7 September 2026. The form says "Last day: Monday 7 September 2026".', "The deadline is 7 September 2026, by a decision of 3/4/2020.",
        ))
        self.assertSays("passed", "", "--from", "2026-08-22", "--days", "14", "--regime", "civil", sentences=("The deadline is 5 September 2026.",))
        self.assertSays("passed", "", "--from", "2026-04-21", "--days", "14", "--regime", "civil", sentences=("The deadline is 5/5/2026.",))
        self.assertSays("passed", "", "--from", "2026-12-11", "--days", "14", "--regime", "civil", sentences=("The deadline is 25/12/2026.", "The deadline is 12/25/2026."))
        for said in ("7/9/2026", "9/7/2026"):
            self.assertSays("blocked", f"{said} can be 2026-", sentences=(f"The deadline is {said}.", f"You must file by {said}.", f"The last day is Thursday or {said}: the deadline is {said}."))
        self.assertSays("blocked", "2026-10-08 (month first)", sentences=("The deadline is 8/10/2026 or 10/8/2026.", "The deadline is 10/8/2026."))
        self.assertSays("warned", "3/4/2026 can be 2026-04-03 (day first) or 2026-03-04 (month first)", sentences=("The deadline is 7 September 2026, and the shop wrote on 3/4/2026.",))

    def test_a_date_of_the_case_in_numbers_is_told_with_both_readings(self) -> None:
        events = {"delivery": "20261009"}
        silent = ("Delivery on 9 October 2026.", "Delivery was 9 October 2026 (9/10/2026).", "Delivery on Friday 9/10/2026.", "The shop wrote on 3/4/2026.", "Delivery on 9.10.2026.", 'The form says "delivered on 9/10/2026".', "> Delivered on 9/10/2026")
        for answer in silent:
            self.assertEqual(doubts.of_dates(answer, events), [], answer)
        for answer in ("Delivery on 9/10/2026.", "The kite came on 10/9/2026."):
            told = doubts.of_dates(answer, events)
            self.assertEqual(len(told), 1, told)
            self.assertIn("In the case file delivery is 2026-10-09", told[0])
        self.assertIn("in the case file", " ".join(doubts.of_dates("The delivery on 3/4/2026 was late.", events)))
        self.assertEqual(doubts.of_dates("Delivery on 9/10/2026, notice on 10/9/2026.", {**events, "notice": "20260910"}), [])  # both are dates of the case

    def test_two_readings_of_a_date_are_told_without_a_calculation_too(self) -> None:
        for said, count in (("The deadline is 9/10/2026.", 1), ("The deadline is 25/12/2026.", 0), ("The kite cost 9/10/2026 euros.", 0)):
            problems, warnings = doubts.of_deadlines([], [said], {}, events={"delivery": "20260101"})
            self.assertEqual((problems, sum("can be" in w for w in warnings)), ([], count), said)
        report = self.judged(said="The deadline is 7/9/2026")["said"]  # told once, not again for the sentence without a quotation
        self.assertEqual(sum("can be" in x for x in [*(p["problem"] for p in report["problems"]), *report["warnings"]]), 1, report)

    def test_a_day_that_no_calendar_has_is_no_deadline(self) -> None:
        self.assertSays("blocked", "does not exist", sentences=("The deadline is 31 September 2026.", "The deadline is 31 September.", "The deadline is 29 February.", "El plazo termina el 31 de septiembre.", "Deadline: 2026-09-31."))
        self.assertSays("warned", "does not exist", sentences=("The deadline is 7 September 2026, and the shop wrote on 31 September.",))
        self.assertSays("passed", sentences=("The deadline is 7 September 2026, also for those over 65 may it be said.",))
        self.assertSays("passed", "", "--from", "2028-02-14", "--days", "15", "--regime", "eu", sentences=("The deadline is 29 February.",))

    def test_sentences_that_speak_of_the_deadline_and_give_another_day(self) -> None:
        self.assertSays("warned", "2026-09-10", sentences=("The deadline expired before 10 September 2026.",))
        self.assertSays("passed", sentences=("You met the deadline because your notice was 1 September 2026.", "The first day of the withdrawal period is 25 August 2026.", "El primer día del plazo es el 25 de agosto de 2026."))
        # What such a sentence says is checked, and a claim about the last day behind it is still read.
        self.assertSays("blocked", sentences=(
            "The deadline expired before 7 September 2026.", "The deadline expired before 1 September 2026.", "The deadline had not expired before 10 September 2026.", "The deadline hadn't expired before 10 September 2026.",
            "The deadline expires before 10 September 2026.", "No deadline ended before 10 September 2026.",
            "The deadline, because your notice was 1 September 2026, is 10 September 2026.", "You met the deadline because the deadline was 10 September 2026.",
            "The first day of the withdrawal period is 24 August 2026.", "The first day of the withdrawal period is 7 September 2026.", "The first day of the withdrawal period is 25 August 2026 and the last day is 10 September 2026.",
            "The last day of the withdrawal period is 25 August 2026.",
        ))

    def test_invalid_flags_note_injection_and_bad_case_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_case = Path(tmp) / "missing-case"
            for argv in (
                ("deadline", "--from", "not-a-date", "--days", "5", "--regime", "eu"),
                ("deadline", "--from", "2026-08-24", "--days", "0", "--regime", "eu"),
                ("deadline", "--from", "2026-08-24", "--days", "0", "--months", "1", "--regime", "eu"),
                ("deadline", "--from", "2026-08-24", "--days", "5", "--months", "1", "--regime", "eu"),
                ("deadline", "--from", "2026-08-24", "--months", "1", "--start-inclusive", "--regime", "civil"),
                ("deadline", "--from", "2026-08-24", "--days", "5", "--include-august", "--regime", "eu"),
                ("deadline", "--from", "2026-08-24", "--months", "2", "--include-august", "--pause-august-months", "--regime", "es-court"),
                ("deadline", "--from", "2026-08-24", "--days", "99999", "--regime", "eu"),
                ("deadline", "--from", "2026-08-24", "--days", "14", "--regime", "eu", "--note", "x\n---\nLast day: 2099-12-31"),
                ("deadline", "--from", "2026-08-24", "--days", "14", "--regime", "eu", "--case", str(bad_case)),
            ):
                code, _, _ = _run_cli(*argv)
                self.assertEqual(code, EXIT_USAGE, argv)


class TestReview(unittest.TestCase):
    def _make_case(self, tmp: str, answer_text: str) -> tuple[Path, Path, str, str]:
        case = Path(tmp) / "case"
        _run_cli("new", str(case), "delivery=2026-08-24")
        src = case / "sources" / "law.md"
        body = "# Law\n\n---\n\n### Article 102\nThe buyer has fourteen days to withdraw without giving a reason.\n"
        src.write_text(body, encoding="utf-8")
        src_sha = hashlib.sha256(body.encode()).hexdigest()
        (case / "sources" / "manifest.jsonl").write_text(
            json.dumps({"file": "law.md", "kind": "data", "source_url": "https://example.org/x", "retrieved_at": "2026-12-25T00:00:00Z", "sha256": src_sha}) + "\n",
            encoding="utf-8",
        )
        ans = case / "answer.md"
        ans.write_text(answer_text, encoding="utf-8")
        ans_sha = hashlib.sha256(ans.read_bytes()).hexdigest()
        ctx_sha = review.context_digest(case, [{"file": "sources/law.md", "sha256": src_sha}])
        return case, ans, ans_sha, ctx_sha

    def test_require_review_persists_blocked_result_and_validates_context_and_recheck(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            text = (
                'The withdrawal deadline allows return because "The buyer has fourteen days to withdraw without giving a reason." [Article 102](sources/law.md).\n'
                "Keep your purchase receipt ready when sending the notice.\n"
            )
            case, ans, sha, ctx = self._make_case(tmp, text)
            # `fazan review` before `fazan check` fails so the brief cannot omit cited sources from Context:.
            code, _, err = _run_cli("review", str(ans))
            self.assertEqual(code, EXIT_BLOCKED, err)
            self.assertIn("run `fazan check", err)

            # --require-review blocks when review.md is missing AND persists result="blocked" in answer.check.json.
            code, out, _ = _run_cli("check", str(ans), "--require-review")
            self.assertEqual(code, EXIT_BLOCKED, out)
            self.assertTrue(out.startswith("BLOCKED:"))
            saved_report = json.loads((case / "answer.check.json").read_text(encoding="utf-8"))
            self.assertEqual(saved_report["result"], "blocked")
            self.assertTrue(saved_report["review"]["required"])

            # `fazan review` now writes brief to stdout (with both Review of and Context) and status to stderr only.
            code, brief, err = _run_cli("review", str(ans))
            self.assertEqual(code, EXIT_OK, err)
            self.assertIn(f"Review of: {sha[:12]}", brief)
            self.assertIn(f"Context: {ctx[:12]}", brief)
            self.assertIn("do NOT invoke another second reader", brief)

            # Valid review.md passes and STILL prints NOT CHECKED BY PROGRAM (never replaces it).
            rev = case / "review.md"
            rev.write_text(
                f"Review of: {sha[:12]}\nContext: {ctx[:12]}\n\n"
                "### Part 1 — Independent lookup\nChecked BOE-A-2007-20555 art. 102 independently in a separate folder.\n\n"
                "### Part 2 — Audit\nNo problems found across all cited sentences.\n\n"
                "### Part 3 — Missing issues\nNone identified.\n\n"
                "2 sentences read, 2 without a problem\n",
                encoding="utf-8",
            )
            code, out, _ = _run_cli("check", str(ans), "--require-review")
            self.assertEqual(code, EXIT_OK, out)
            self.assertIn("Support for the conclusions: NOT CHECKED BY PROGRAM", out)
            self.assertIn("Second reader: review.md on file", out)
            saved_ok = json.loads((case / "answer.check.json").read_text(encoding="utf-8"))
            self.assertEqual(saved_ok["review"]["review_file"], "review.md")

            # `fazan recheck` from outside the case folder resolves relative review_file (tested end-to-end with a replayable deadline source).
            case2 = Path(tmp) / "recheck_case"
            _run_cli("new", str(case2), "delivery=2026-08-24")
            _run_cli("deadline", "--from", "2026-08-24", "--days", "14", "--regime", "eu", "--case", str(case2))
            dl_file = next((case2 / "sources").glob("deadline_eu_*.md"))
            ans2 = case2 / "answer.md"
            ans2.write_text(
                f'The 14-day withdrawal deadline ends on "Last day: Monday 7 September 2026 (2026-09-07)." [deadline](sources/{dl_file.name}).\n'
                "Keep your purchase receipt ready when sending the notice.\n",
                encoding="utf-8",
            )
            _run_cli("check", str(ans2))
            sha2 = hashlib.sha256(ans2.read_bytes()).hexdigest()
            dl_sha = json.loads((case2 / "answer.check.json").read_text(encoding="utf-8"))["dependencies"][0]["sha256"]
            ctx2 = review.context_digest(case2, [{"file": f"sources/{dl_file.name}", "sha256": dl_sha}])
            (case2 / "review.md").write_text(
                f"Review of: {sha2[:12]}\nContext: {ctx2[:12]}\n"
                "### Part 1\nChecked EU Reg. 1182/71 independently in a temp folder.\n"
                "### Part 2\nNo problems found.\n"
                "### Part 3\nNone identified.\n"
                "2 sentences read, 2 without a problem\n",
                encoding="utf-8",
            )
            code, out2, _ = _run_cli("check", str(ans2), "--require-review")
            self.assertEqual(code, EXIT_OK, out2)
            code, rec_out, rec_err = _run_cli("recheck", str(ans2))
            self.assertEqual(code, EXIT_OK, rec_out + rec_err)
            self.assertNotIn("not found", rec_out)

            # Structurally valid post-check edit to review.md is caught via review_sha256; stale Context: also blocks.
            rev2_text = (case2 / "review.md").read_text(encoding="utf-8")
            (case2 / "review.md").write_text(rev2_text.replace("in a temp folder", "in a fresh temp folder"), encoding="utf-8")
            code, rec_out, rec_err = _run_cli("recheck", str(ans2))
            self.assertEqual(code, EXIT_BLOCKED, rec_out + rec_err)
            self.assertIn("changed since last check", rec_out + rec_err)
            (case2 / "review.md").write_text(rev2_text.replace(ctx2[:12], "000000000000"), encoding="utf-8")
            code, rec_out, rec_err = _run_cli("recheck", str(ans2))
            self.assertEqual(code, EXIT_BLOCKED, rec_out + rec_err)
            self.assertIn("STALE for the case context", rec_out + rec_err)
            (case2 / "review.md").write_text(rev2_text, encoding="utf-8")

            (case2 / "case.toml").write_text('[events]\n"delivery" = 2026-08-20\n', encoding="utf-8")
            code, rec_out, rec_err = _run_cli("recheck", str(ans2))
            self.assertEqual(code, EXIT_BLOCKED, rec_out + rec_err)
            self.assertIn("dates in case.toml changed", rec_out + rec_err)
            code, out, _ = _run_cli("check", str(ans2), "--require-review")
            self.assertEqual(code, EXIT_BLOCKED, out)
            self.assertIn("STALE for the case context", out)

    def test_fabricated_inconsistent_and_undisclosed_findings_are_all_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            text = (
                'First point: "The buyer has fourteen days to withdraw without giving a reason." [Article 102](sources/law.md).\n'
                "Second point explains the scope of the consumer right in detail.\n\n"
                "## What is not settled\n"
                "- Looked up BOE only.\n"
            )
            case, ans, sha, ctx = self._make_case(tmp, text)
            rev = case / "review.md"

            # 1. 4-line stub with absurd sentence count (999) and missing Part 2 -> blocked.
            rev.write_text(f"Review of: {sha[:12]}\nPart 1\nPart 3\n999 sentences read, 999 without a problem\n", encoding="utf-8")
            res1 = review.validate_review(ans, context_sha=ctx)
            self.assertFalse(res1["ok"])
            self.assertTrue(any("Part 2" in p for p in res1["problems"]))
            self.assertTrue(any("exceeds" in p for p in res1["problems"]))

            # 2. Copied brief template -> blocked.
            rev.write_text(review.build_brief(ans, context_sha=ctx).replace("X sentences read, Y without a problem", "2 sentences read, 2 without a problem"), encoding="utf-8")
            self.assertFalse(review.validate_review(ans, context_sha=ctx)["ok"])

            # 3. `- **wrong**:` finding with "2 read, 2 without a problem" (inconsistent) -> blocked.
            rev.write_text(
                f"Review of: {sha[:12]}\nContext: {ctx[:12]}\n"
                "### Part 1\nLooked up BOE-A-2007-20555 art. 102 independently.\n"
                "### Part 2\n- **wrong**: sentence 2 misstates the deadline.\n"
                "### Part 3\nNone identified.\n"
                "2 sentences read, 2 without a problem\n",
                encoding="utf-8",
            )
            res3 = review.validate_review(ans, context_sha=ctx)
            self.assertFalse(res3["ok"])
            self.assertTrue(any("records 1 finding" in p for p in res3["problems"]), res3["problems"])

            # 4. Numbered `[R1] Verdict: wrong` STILL blocks even though `## What is not settled` already exists, until `[R1]` is disclosed!
            rev.write_text(
                f"Review of: {sha[:12]}\nContext: {ctx[:12]}\n"
                "### Part 1\nLooked up BOE-A-2007-20555 art. 102 independently.\n"
                "### Part 2\n- [R1] Verdict: wrong — sentence 2 overstates scope.\n"
                "### Part 3\nNone identified.\n"
                "2 sentences read, 1 without a problem\n",
                encoding="utf-8",
            )
            res4 = review.validate_review(ans, context_sha=ctx)
            self.assertFalse(res4["ok"])
            self.assertTrue(any("R1" in p for p in res4["problems"]), res4["problems"])

            # 5. Disclosing `[R1]` under a subheading inside `## What is not settled` passes (subheading does not truncate section).
            ans.write_text(text + "\n### Disclosed review items\n- [R1] Kept sentence 2 as user background note.\n", encoding="utf-8")
            new_sha = hashlib.sha256(ans.read_bytes()).hexdigest()
            rev.write_text(rev.read_text(encoding="utf-8").replace(sha[:12], new_sha[:12]), encoding="utf-8")
            self.assertTrue(review.validate_review(ans, context_sha=ctx)["ok"])

            # 6. Missing Context: line is blocked when context_sha is provided.
            rev.write_text(
                f"Review of: {new_sha[:12]}\n"
                "### Part 1\nChecked BOE-A-2007-20555 art. 102 independently.\n"
                "### Part 2\nNo problems found.\n"
                "### Part 3\nNone identified.\n"
                "2 sentences read, 2 without a problem\n",
                encoding="utf-8",
            )
            res6 = review.validate_review(ans, context_sha=ctx)
            self.assertFalse(res6["ok"])
            self.assertTrue(any("missing `Context:" in p for p in res6["problems"]), res6["problems"])

            # 7. Table of Part 2 / Part 3 finding formats — each asserts its specific problem text so no rule can silently regress.
            header = f"Review of: {new_sha[:12]}\nContext: {ctx[:12]}\n### Part 1\nChecked BOE-A-2007-20555 art. 102 independently.\n"
            for label, p2, p3, summary, expect in (
                ("bold Verdict:", "- [R2] **Verdict:** *wrong* — start date is wrong.", "None identified.", "2 sentences read, 1 without a problem", "not disclosed in `## What is not settled`: R2"),
                ("code verdict", "- [R2] Verdict: `wrong` — start date is wrong.", "None identified.", "2 sentences read, 2 without a problem", "Part 2 records 1 finding"),
                ("bare [R2] in Part 2", "- [R2] Sentence 2 misstates the deadline.", "None identified.", "2 sentences read, 1 without a problem", "not disclosed in `## What is not settled`: R2"),
                ("4-col table", "| R2 | Sentence 2 | sources/law.md | wrong (date off) |", "None identified.", "2 sentences read, 1 without a problem", "not disclosed in `## What is not settled`: R2"),
                ("table wrong + later supported note", "| R2 | S2 | wrong | supported by nothing cited |", "None identified.", "2 sentences read, 2 without a problem", "Part 2 records 1 finding"),
                ("table partly + later supported note", "| R3 | S3 | partly | supported only for goods |", "None identified.", "2 sentences read, 2 without a problem", "Part 2 records 1 finding"),
                ("unnumbered wrong-date table", "| 1 | Sentence 2 | wrong date |", "None identified.", "2 sentences read, 2 without a problem", "Part 2 records 1 finding"),
                ("Part 3 plain prose", "No problems found.", "- Missing decisive exception: sealed goods, art. 103.", "2 sentences read, 2 without a problem", "does not state `None identified.`"),
                ("Part 3 qualified none", "No problems found.", "None identified apart from the sealed-goods exception, art. 103.", "2 sentences read, 2 without a problem", "does not state `None identified.`"),
                ("Part 3 star bullet after none", "No problems found.", "None identified.\n* Missing exception under Art. 103.", "2 sentences read, 2 without a problem", "does not state `None identified.`"),
                ("Part 3 heading ID", "No problems found.", "#### [R3] Missing sealed-goods exception.", "2 sentences read, 2 without a problem", "not disclosed in `## What is not settled`: R3"),
                ("Part 3 bare R3:", "No problems found.", "- R3: Missing sealed-goods exception.", "2 sentences read, 2 without a problem", "not disclosed in `## What is not settled`: R3"),
                ("Part 3 table ID", "No problems found.", "| R3 | Missing sealed-goods exception |", "2 sentences read, 2 without a problem", "not disclosed in `## What is not settled`: R3"),
                ("unknown Verdict", "- [R2] **Verdict:** unsupported — not backed.", "None identified.", "2 sentences read, 2 without a problem", "unrecognized verdict 'unsupported'"),
                ("duplicate ID", "- [R1] Verdict: wrong — one.\n- [R1] Verdict: partly — two.", "None identified.", "2 sentences read, 0 without a problem", "reuses finding ID(s): R1"),
                ("count mismatch", "- [R1] Verdict: wrong — only one listed.", "None identified.", "4 sentences read, 1 without a problem", "lists only 1 finding"),
                ("Housing Act prose", "Part 3 of the Housing Act 1988 applies:\n- [R2] Verdict: wrong — missed.", "None identified.", "2 sentences read, 1 without a problem", "not disclosed in `## What is not settled`: R2"),
            ):
                with self.subTest(format=label):
                    rev.write_text(f"{header}### Part 2\n{p2}\n### Part 3\n{p3}\n{summary}\n", encoding="utf-8")
                    res = review.validate_review(ans, context_sha=ctx)
                    self.assertFalse(res["ok"], f"{label} unexpectedly passed")
                    self.assertTrue(any(expect in p for p in res["problems"]), f"{label}: expected {expect!r} in {res['problems']}")

            # 8. Honest formats (supported prose table, bold [R1], >80-char inline Verdict, multi-line heading with detail bullets or supported verdict, formatted summaries) pass.
            for label, p2, p3, summary in (
                ("supported table prose", "| S1 | The wrong landlord was sued and partly liable | supported |", "No issues identified.", "`2 sentences read, 2 without a problem`"),
                ("honest bold [R1]", "- **[R1]** **Verdict:** **wrong** — disclosed above.", "None identified.\n---", "**Summary:** 2 sentences read, 1 without a problem."),
                ("bold summary with period", "No problems found.", "None identified.", "### Summary\n**2 sentences read, 2 without a problem.**"),
                ("long >80-char [R1]", "- [R1] Sentence 2 describes a long consumer withdrawal rule across multiple clauses before stating Verdict: wrong — disclosed above.", "None identified.", "2 sentences read, 1 without a problem"),
                ("multi-line heading with detail", "#### [R1] Sentence 2\n- Source: sources/law.md\n- Verdict: no source — disclosed above.", "None identified.", "2 sentences read, 1 without a problem"),
                ("multi-line heading supported", "#### [R1] Sentence 2\n- Source: sources/law.md\n- Verdict: supported", "None identified.", "2 sentences read, 2 without a problem"),
                ("supported [R1] line", "- [R1] supported — matches source.", "None identified.", "2 sentences read, 2 without a problem"),
            ):
                with self.subTest(honest=label):
                    rev.write_text(f"{header}### Part 2\n{p2}\n### Part 3\n{p3}\n{summary}\n", encoding="utf-8")
                    res = review.validate_review(ans, context_sha=ctx)
                    self.assertTrue(res["ok"], f"{label} falsely blocked: {res['problems']}")

    def reviewed(self, part2: str, part3: str = "None identified.", summary: str = "2 sentences read, 2 without a problem") -> list[str]:
        """What is wrong with a review that is right in all else."""
        with tempfile.TemporaryDirectory() as tmp:
            case, ans, sha, ctx = self._make_case(tmp, "The buyer has fourteen days to withdraw from it.\nThe seller has to pay the money back.\n")
            (case / "review.md").write_text(
                f"Review of: {sha[:12]}\nContext: {ctx[:12]}\n### Part 1\nLooked up the rule on withdrawal on my own.\n### Part 2\n{part2}\n### Part 3\n{part3}\n{summary}\n", encoding="utf-8"
            )
            return review.validate_review(ans, context_sha=ctx)["problems"]

    def test_a_supported_row_can_name_the_place_and_have_a_note(self) -> None:
        table = "| ID | Sentence | Verdict | Note |\n|---|---|---|---|\n"
        for row in ("| R1 | It ends | supported (Art. 9) | |", "| R1 | It ends | Supported (see Article 9(1) and § 4, line 12). | |", "| R1 | It ends | supported | no source problem |", "| 1 | It ends | supported | No source problems found. |"):
            self.assertEqual(self.reviewed(table + row), [], row)
        for row in (
            "| R1 | It ends | supported (partly) | |", "| R1 | It ends | supported (Art. 9, but not the date) | |", "| R1 | It ends | supported (not) | |", "| R1 | It ends | supported () | |",
            "| R1 | It ends | supported (Art. 9) | wrong |", "| R1 | It ends | supported | no source |", "| R1 | It ends | supported | no source problem, date is wrong |", "| 1 | It ends | no source problem | |",
        ):
            self.assertNotEqual(self.reviewed(table + row), [], row)

    def test_the_summary_line_can_be_written_in_several_ways(self) -> None:
        line = "2 sentences read, 2 without a problem"
        for summary in (f"**Summary**: {line}", f"### Summary:\n{line}", f"Summary — {line}", f"### Summary\n{line}", f"**Summary:** {line}", f"### Summary: {line}", f"**Summary**\n\n{line}.", f"- Summary: {line}"):
            self.assertEqual(self.reviewed("No problems found.", summary=summary), [], summary)
        for summary in (f"Summary — the rule on refunds is missing. {line}", f"### Summary:\nThe rule on refunds is missing.\n{line}"):
            self.assertIn("without numbered IDs", " ".join(self.reviewed("No problems found.", summary=summary)), summary)

    def test_a_bad_verdict_in_other_words_is_not_skipped(self) -> None:
        for told in ("| 2 | It ends | not supported |", "| 2 | It ends | Incorrect: the date |", "| 2 | It ends | supported | incorrect |", "- Not supported: sentence 2", "- **incorrect** — sentence 2"):
            self.assertIn("unrecognized verdict", " ".join(self.reviewed(told)), told)
        # Words of the answer in a cell are no verdict.
        self.assertEqual(self.reviewed("| 2 | Incorrect data must be put right | supported |\n| 3 | False statements are a crime | supported |"), [])

    def test_review_only_audit_naming_draft_md_passes_but_nested_draft_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            text = (
                'Sentence 1 of draft.md correctly reflects "The buyer has fourteen days to withdraw without giving a reason." [Article 102](sources/law.md).\n'
            )
            case, ans, _, _ = self._make_case(tmp, text)
            (case / "draft.md").write_text("Original user draft text.\n", encoding="utf-8")
            code, out, _ = _run_cli("check", str(ans))
            self.assertEqual(code, EXIT_OK, out)
            self.assertTrue(out.startswith("QUOTATIONS MATCH:"))
            # Nested sources/draft.md must NOT be silently exempted by evidence.verify().
            (case / "sources" / "draft.md").write_text("Nested unlinked file.\n", encoding="utf-8")
            ans.write_text(text.replace("draft.md", "sources/draft.md"), encoding="utf-8")
            rep = evidence.verify(ans, {"delivery": "20260824"})
            self.assertEqual(rep["result"], "blocked", rep)
            self.assertTrue(any("sources/draft.md" in p["problem"] for p in rep["problems"]), rep["problems"])


if __name__ == "__main__":
    unittest.main()
