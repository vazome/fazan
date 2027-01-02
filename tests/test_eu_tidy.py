"""An EU text on the screen: the marks of its editors cut sentences into pieces. Invented words in the shape of a real page."""
from __future__ import annotations

import unittest

from fazan import quotes
from fazan.eu_articles import tidy

MARKED = """Article 15
1.
Drivers shall not use dirty sheets
►M6
or cards
◄
. The sheets
►M6
or cards
◄
shall be kept dry.
▼M6
Where a card is lost, the driver shall:
(a)
print the details of the lorry (
9
), and sign them;
—
(b)
tell the office.
▼B
2.
Every sheet counts.
No sheet may be used twice
;"""
CLEAN = """Article 15
1. Drivers shall not use dirty sheets or cards. The sheets or cards shall be kept dry.
Where a card is lost, the driver shall:
(a) print the details of the lorry (9), and sign them;
— (b) tell the office.
2. Every sheet counts.
No sheet may be used twice;"""


class Tidy(unittest.TestCase):
    def test_sentences_and_their_numbers_stand_on_one_line(self) -> None:
        self.assertEqual(tidy(MARKED), CLEAN)

    def test_no_word_is_lost_or_added(self) -> None:
        letters = lambda text: quotes.flat(text).replace(" ", "")  # noqa: E731
        self.assertEqual(letters(tidy(MARKED)), letters(MARKED))

    def test_a_mark_before_a_new_point_joins_nothing(self) -> None:
        self.assertEqual(tidy("Use of cards\n▼M6\nEvery driver has one:\n►M6\na) in the lorry;\n◄"), "Use of cards\nEvery driver has one:\na) in the lorry;")

    def test_a_text_without_marks_keeps_its_lines(self) -> None:
        plain = "Article 1\nSubject\nThis Regulation gives rights\nto passengers of trams.\nIt ends here."
        self.assertEqual(tidy(plain), plain)


if __name__ == "__main__":
    unittest.main()
