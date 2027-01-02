"""The text of a .docx file, on small files built here."""
from __future__ import annotations

import unittest
from unittest import mock

from fazan import docx as reader
from fazan.rtf import IMAGE, RAISED
from tests.docx_file import docx


def run(inner: str) -> str:
    return f"<w:r>{inner}</w:r>"


class Docx(unittest.TestCase):
    def one(self, text: str) -> str:
        return reader.paragraphs(docx(("Body", text)))[0].text

    def test_paragraphs_rows_and_styles(self) -> None:
        held = reader.paragraphs(docx(("Draft Heading 1", "\t7\tLanterns"), ("", ""), ("Side Note", "S. 7 amended"), ("framed", "beside"), ("row", "Assent Date:", "11.5.23")))
        self.assertEqual([(p.style, p.text) for p in held], [("Draft Heading 1", "7 Lanterns"), ("Side Note", "S. 7 amended"), (reader.FRAMED, "beside"), ("", "Assent Date: | 11.5.23")])
        self.assertEqual(held[-1].cells, ("Assent Date:", "11.5.23"))

    def test_a_number_that_word_writes_is_told(self) -> None:
        held = reader.paragraphs(docx(("Penalty", "10 penalty units."), ("Body", "x"), counted={"Penalty"}))
        self.assertEqual([p.counted for p in held], [True, False])

    def test_hidden_and_deleted_words_are_left_out(self) -> None:
        self.assertEqual(self.one(run("<w:t>one </w:t>") + run("<w:rPr><w:vanish/></w:rPr><w:t>hidden </w:t>") + "<w:del>" + run("<w:delText>gone </w:delText><w:t>gone</w:t>") + "</w:del>" + run("<w:t>two</w:t>")), "one two")
        self.assertEqual(self.one(run('<w:rPr><w:vanish w:val="0"/></w:rPr><w:t>shown</w:t>')), "shown")

    def test_signs(self) -> None:
        self.assertEqual(self.one(run("<w:t>non</w:t><w:noBreakHyphen/><w:t>local</w:t>")), "non-local")
        self.assertEqual(self.one(run("<w:t>m</w:t>") + run('<w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>2</w:t>')), f"m{RAISED}2")
        self.assertEqual(self.one(run('<w:sym w:font="Symbol" w:char="F0B7"/><w:t> x</w:t>')), "• x")
        self.assertEqual(self.one(run('<w:sym w:font="Symbol" w:char="F0A3"/><w:t>x</w:t>')), f"{IMAGE} x")
        self.assertEqual(self.one(run("<w:drawing><w:t>a box</w:t></w:drawing><w:t>x</w:t>")), f"{IMAGE} x")

    def test_a_broken_or_too_large_file_gives_nothing(self) -> None:
        whole = docx(("Body", "x"), ends=(("S. 7: told", "more"),))
        self.assertEqual(reader.endnotes(whole), ["S. 7: told\nmore"])
        self.assertEqual(reader.endnotes(docx(("Body", "x"))), [])
        feet = docx(("Body", "x"), feet=(("see s. 9",), ("one", "two")))
        self.assertEqual((reader.footnotes(feet), reader.endnotes(feet)), (["see s. 9", "one\ntwo"], []))
        for broken in (b"", b"PK\x03\x04", whole[:200], b"<html>"):
            self.assertEqual((reader.paragraphs(broken), reader.endnotes(broken)), ([], []))
        with mock.patch.object(reader, "MAX_PART", 50):
            self.assertEqual((reader.paragraphs(whole), reader.endnotes(whole)), ([], []))


if __name__ == "__main__":
    unittest.main()
