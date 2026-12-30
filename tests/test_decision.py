"""Offline tests of the one place where a comparison is decided: which dates in the printed rules make it a choice."""
from __future__ import annotations

from pathlib import Path
import re
import unittest

from fazan import applicable
from fazan.passages import COURTS, RULES, SECTION, heading, note

FIRST = "20240601"


def compared(rule: str = "", *, act: str = "de-nw/99901", name: str = "x", first: str = FIRST, title: str = "p_9 — § 9", **more: object) -> applicable.Comparison:
    body = [f"{SECTION}{FIRST} (day1)", "", heading("p_4 — § 4", ["in force since 20200101"]), "Ab dem 1. Januar 2025.", "", RULES, "", f"## {name}: Gesetz", "", heading(title, ["in force since 20250101"]), *rule.splitlines(), ""]
    return applicable.Comparison(act=act, article="4", title="x", body=body, act_status={"day1": "in_force"}, differs=False, changing_acts=[], gaps={}, source_url="u", citation_url="u", first=first, **more)


class Decision(unittest.TestCase):
    def test_a_later_day_in_a_rule_makes_a_choice(self) -> None:
        for act, said, decision in (
            ("de-nw/99901", "Gilt ab 01.07.2025.", "choose"),
            ("de-nw/99901", "Gilt ab 1. 7. 2025.", "choose"),
            ("de-nw/99901", "Gilt ab\n1. Juli 2025.", "choose"),
            ("de-nw/99901", "Gilt ab 01.06.2024.", "same"),  # the first date itself
            ("de-nw/99901", "Gilt ab 31.12.2023, Abschnitt 1.13.2025, 12.01.7.2025.", "same"),
            ("tr/1.5.6098", "01/07/2025 tarihinde yürürlüğe girer.", "choose"),
            ("tr/1.5.6098", "12/1/2024 tarihinde yürürlüğe girer.", "same"),  # 12 January: the day comes first
            ("nl/BWBR0005290", "Geldt vanaf 01-07-2025.", "choose"),
            ("us-tx/PR", "Applies from January 1, 2025.", "choose"),
            ("us-tx/PR", "Applies from 1/12/2023.", "same"),
            ("us-tx/PR", "Applies from 1/12/2024.", "choose"),  # 12 January or 1 December: nobody guesses which
            ("ca-on/90r17", "Applies from January 1, 2025.", "choose"),
            ("BOE-A-2010-1", "Se aplicará a partir del 1 de julio de 2025.", "choose"),
            ("de-nw/99901", f"{note('x')}Geändert am 1. Juli 2025.", "same"),
        ):
            with self.subTest(said):
                self.assertEqual(compared(said, act=act).decision, decision)

    def test_the_title_of_a_rule_counts_and_its_marks_do_not(self) -> None:
        self.assertEqual(compared(title="p_9 — § 9: Účinné od 1. januára 2025", act="sk/1").decision, "choose")
        self.assertEqual(compared(title="p_9 — § 9: Übergang").decision, "same")

    def test_the_wordings_and_the_list_of_judgments_are_no_rules(self) -> None:
        c = compared()
        c.body += [COURTS, "", f"{note('BOE')}Sentencia de 1 de julio de 2025"]
        self.assertEqual(c.decision, "same")

    def test_what_a_country_adds(self) -> None:
        delay = "This Act shall apply six months after its publication."
        self.assertEqual(compared(delay, act="32020L0001", name="32020L0001").decision, "same")
        self.assertEqual(compared(delay, act="32020L0001", name="32020L0001", act_starts={"32020L0001": "20230101"}).decision, "choose")
        self.assertEqual(compared(act="32020L0001", unprinted={"32020L0001": ["It shall apply from 1 July 2025."]}).decision, "choose")
        self.assertEqual(compared(rule_days=("20230101",)).decision, "same")
        self.assertEqual(compared(rule_days=("20230101", "20250101")).decision, "choose")
        self.assertEqual(compared("Gilt ab 01.07.2025.", counts=lambda words: "").decision, "same")

    def test_without_the_first_date_every_day_counts(self) -> None:
        self.assertEqual(compared("Gilt ab 01.07.1999.", first="").decision, "choose")

    def test_no_country_decides_for_itself(self) -> None:
        """Every module says only whether the words differ. A second opinion on the dates of the rules went wrong in five of them."""
        for path in Path(applicable.__file__).parent.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            if path.name != "applicable.py" and "Comparison(" in text:
                for call in re.findall(r"^        differs=.*", text, re.M):
                    self.assertNotRegex(call, r"rule_dates|later|us_dates|dates_in", path.name)


if __name__ == "__main__":
    unittest.main()
