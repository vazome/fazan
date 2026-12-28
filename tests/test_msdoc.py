"""Offline tests for fazan/msdoc.py, on small Word files built in tests/msdoc_file.py."""
from __future__ import annotations

import unittest

from fazan.msdoc import paragraphs
from fazan.rtf import RAISED as MARK
from tests.msdoc_file import HIDDEN, RAISED, doc

LINES = (("Heading", "7 Lanterns"), ("Normal", "A keeper’s lamp – 5 m"), ("row", "Penalty", "20 units"), ("Normal", "The end."))


class OldWord(unittest.TestCase):
    def test_words_styles_and_rows(self) -> None:
        for narrow in (False, True):
            held = paragraphs(doc(*LINES, narrow=narrow))
            self.assertEqual([p.text for p in held], ["7 Lanterns", "A keeper’s lamp – 5 m", "Penalty | 20 units", "The end."])
            self.assertEqual([p.style for p in held], ["Heading", "Normal", "", "Normal"])
            self.assertEqual(held[2].cells, ("Penalty", "20 units"))

    def test_a_long_file(self) -> None:
        """Its streams stand in the file itself, and its settings on several pages."""
        held = paragraphs(doc(*((("Heading" if n % 5 == 0 else "Normal"), f"{n} " + "word " * 30) for n in range(200))))
        self.assertEqual((len(held), held[195].style, held[196].style, held[199].text[:8]), (200, "Heading", "Normal", "199 word"))

    def test_hidden_letters_are_left_out_and_raised_ones_are_marked(self) -> None:
        self.assertEqual(paragraphs(doc(("Normal", f"40 m{RAISED}2 {HIDDEN}x{HIDDEN}ylight")))[0].text, f"40 m{MARK}2 light")

    def test_the_code_of_a_field_is_no_text(self) -> None:
        self.assertEqual(paragraphs(doc(("Normal", "see \x13 REF a \\h \x14section 7\x15 here\x1e!")))[0].text, "see section 7 here-!")

    def test_a_number_that_word_counts_is_told(self) -> None:
        held = paragraphs(doc(*LINES, counted={"Heading"}))
        self.assertEqual([p.counted for p in held], [True, False, False, False])

    def test_a_file_that_is_not_whole_gives_nothing(self) -> None:
        whole = doc(*LINES)
        for body in (b"", b"<html>no</html>", whole[:700], whole[:-600], doc(*LINES, locked=True)):
            self.assertEqual(paragraphs(body), [])


if __name__ == "__main__":
    unittest.main()
