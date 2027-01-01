"""The harness of the hard questions: what counts as right, and what its tables say. No model and no site is asked."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from evals import hard, paired

RULE = {"act": "Act 5/2010", "act_like": r"5/2010|2010/5", "addresses": ["https://law.example/5-2010"], "must_say": "within ten working days", "sentence": "The notice shall be given within ten working days of the sale."}
QUESTION = {"question": "How many days?", "fields": {"days": "10", "from": "2011-02-01", "late": "no"}, "accept": {"days": ["10", "ten"]}, "rules": [RULE]}
TEXT = "Act 5/2010\n1. The notice shall be given within ten wor-\nking days of the sale.\n2. Other."


class Marks(unittest.TestCase):
    def mark(self, **change) -> dict:
        answer = {"fields": {"days": "10", "from": "2011-02-01", "late": "no"}, "rule_act": "Act No 2010/5", "rule_quote": RULE["sentence"]} | change
        with mock.patch.object(hard, "words_of", return_value=TEXT):
            return hard.mark(QUESTION, answer)

    def test_one_amount_in_several_spellings(self) -> None:
        for text in ("1,650", "€1,650", "1650.00", "1.650", "1650 euros", "EUR 1 650"):
            self.assertTrue(hard.same(text, ["1650"]), text)
        for text in ("165", "16500", "1,65", "about 1650 or 1700", ""):
            self.assertFalse(hard.same(text, ["1650"]), text)

    def test_a_day_is_compared_as_written_and_yes_as_true(self) -> None:
        self.assertFalse(hard.same("2011-02-02", ["2011-02-01"]))
        self.assertTrue(hard.same(True, ["yes"]) and hard.same("No", ["no"]))
        self.assertFalse(hard.same("yes", ["no"]))

    def test_right_needs_every_value(self) -> None:
        self.assertTrue(self.mark()["right"])
        self.assertTrue(self.mark(fields={"days": 10, "from": "2011-02-01", "late": False})["right"])
        self.assertFalse(self.mark(fields={"days": "10", "from": "2011-02-01"})["right"])
        self.assertFalse(self.mark(fields="10")["right"])

    def test_a_sentence_broken_at_the_end_of_a_line_is_found(self) -> None:
        self.assertEqual((self.mark()["sentence"], self.mark()["act"]), (True, True))

    def test_a_sentence_that_no_listed_text_has_is_told_apart(self) -> None:
        other = self.mark(rule_quote="Everybody shall give the notice within ten working days of the sale.")
        self.assertEqual((other["sentence"], other["elsewhere"]), (False, True))

    def test_a_true_sentence_that_does_not_decide_does_not_count(self) -> None:
        other = self.mark(rule_quote="2. Other.")
        self.assertEqual((other["sentence"], other["elsewhere"]), (False, False))


class Chance(unittest.TestCase):
    def test_many_pairs_are_tried_at_random_and_few_exactly(self) -> None:
        self.assertEqual(paired.chance([1.0] * 8), paired.flip_test([1.0] * 8))
        self.assertLess(paired.chance([1.0] * 24), .001)
        self.assertGreater(paired.chance([1.0, -1.0] * 12), .9)
        self.assertAlmostEqual(paired.chance([1.0] * 12 + [-1.0] * 4 + [0.0] * 8), paired.sign_test(12, 4), delta=.01)


class Table(unittest.TestCase):
    def test_the_newest_session_counts_and_no_question_is_printed(self) -> None:
        with tempfile.TemporaryDirectory() as held, mock.patch.object(hard, "words_of", return_value=TEXT):
            out = Path(held)
            for side, usd, days in (("without", 3.0, "12"), ("with", 1.0, "10")):
                key = hard.key_of("haiku", hard.prompt(QUESTION, side == "with"))
                for n, value, status in ((1, "99", "finished"), (2, days, "finished"), (3, "77", "failed")):
                    work = out / f"{side}-haiku/T01/{key}-{n}/work"
                    work.mkdir(parents=True)
                    (work / "answers.json").write_text(json.dumps({"fields": {**QUESTION["fields"], "days": value}, "rule_act": "5/2010", "rule_quote": RULE["sentence"]}))
                    (work.parent / "result.json").write_text(json.dumps({"status": status, "usd_searches": usd, "sec": 10, "turns": 4}))
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                hard.tell(hard.table(out, {"T01": QUESTION}, False))
        self.assertRegex(said.getvalue(), r"with-haiku +1/1 right, 1 with the deciding sentence")
        self.assertRegex(said.getvalue(), r"without-haiku +0/1 right")
        self.assertIn("x3.00 less", said.getvalue())
        self.assertNotIn("How many", said.getvalue())
        self.assertNotIn("ten working", said.getvalue())


if __name__ == "__main__":
    unittest.main()
