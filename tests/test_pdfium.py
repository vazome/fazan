"""PDFs without `pdftotext`, the order of their lines, and the hyphens at line ends. The PDFs are made here, with invented words."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from unittest import mock
import unittest
import zlib

from fazan import _law, doubts, pdf_extract, pdfium, quotes, sources, us_states_editions

LEFT = [f"left column line {n} speaks of kites" for n in "one two three four five six seven eight nine ten".split()]
RIGHT = [f"right column line {n} speaks of boats" for n in "one two three four five six seven eight nine ten".split()]


def made(*pages: list[tuple[float, float, str]], pack: bool = False, ink: str = "") -> bytes:
    """A PDF whose pages have these (x, y, words), in this order in the file."""
    parts = ["<</Type/Catalog/Pages 2 0 R>>", f"<</Type/Pages/Count {len(pages)}/Kids[{' '.join(f'{4 + 2 * n} 0 R' for n in range(len(pages)))}]>>",
             "<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"]
    for n, lines in enumerate(pages):
        words = ink + " ".join("BT /F 10 Tf {} {} Td ({}) Tj ET".format(x, y, t.replace("(", "\\(").replace(")", "\\)")) for x, y, t in lines)
        data = zlib.compress(words.encode("cp1252")).decode("latin-1") if pack else words
        parts += [f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents {5 + 2 * n} 0 R/Resources<</Font<</F 3 0 R>>>>>>",
                  f"<</Length {len(data.encode('latin-1'))}{'/Filter/FlateDecode' if pack else ''}>>stream\n{data}\nendstream"]
    body, at = "%PDF-1.4\n", []
    for n, part in enumerate(parts, 1):
        at.append(len(body))
        body += f"{n} 0 obj{part}\nendobj\n"
    table = "".join(f"{x:010} 00000 n \n" for x in at)
    return f"{body}xref\n0 {len(parts) + 1}\n0000000000 65535 f \n{table}trailer<</Root 1 0 R/Size {len(parts) + 1}>>\nstartxref\n{len(body)}\n%%EOF".encode("latin-1")


def column(lines: list[str], x: float = 60, y: float = 700, step: float = 12) -> list[tuple[float, float, str]]:
    return [(x, y - step * n, line) for n, line in enumerate(lines)]


def without_pdftotext():
    return mock.patch.object(_law.shutil, "which", return_value=None)


def said_by(what, *args, **how):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        out = what(*args, **how)
    return out, err.getvalue()


class WithoutPdftotext(unittest.TestCase):
    def read(self, body: bytes, **how: bool) -> tuple[str, str]:
        with without_pdftotext():
            return said_by(_law.pdf_text, body, **how)

    def test_the_words_of_every_page_are_read(self) -> None:
        text, err = self.read(made(column(["The appeal has to be made", "within four months."]), column(["A second page."])))
        self.assertEqual((text, err), ("The appeal has to be made\nwithin four months.\n\nA second page.", ""))

    def test_a_right_column_told_first_goes_to_the_right_place(self) -> None:
        text, err = self.read(made([*column(RIGHT, 320), *column(LEFT)]))
        self.assertEqual((text.splitlines(), err), ([*LEFT, *RIGHT], ""))

    def test_an_order_that_is_not_certain_is_told(self) -> None:
        mixed = [line for n in (5, 1, 8, 3, 0, 9, 2, 7, 4, 6) for line in (column(RIGHT, 320)[n], column(LEFT)[9 - n])]
        body = made(column(LEFT), mixed)
        self.assertIn("order of the text on page(s) 2 is not certain", self.read(body)[1])
        with without_pdftotext():
            self.assertEqual(said_by(_law.told_scans, body, "x.pdf")[0], {"check_reading_order_pages": [2]})

    def test_the_last_lines_of_a_column_are_no_footer(self) -> None:
        # Both columns end with a paragraph of its own, set in, and the number of the page is told last.
        page = [*column(LEFT * 4, step=15), (75, 80, "the left column ends here"), *column(RIGHT * 4, 320, step=15), (335, 80, "the right column ends here"), (290, 800, "12")]
        text, _ = self.read(made(page))
        self.assertEqual(text.splitlines(), ["12", *LEFT * 4, "the left column ends here", *RIGHT * 4, "the right column ends here"])

    def test_notes_in_the_margin_are_no_reason_for_doubt(self) -> None:
        body = column([f"(line {n}) and the kite shall be flown only over the open fields of the town" for n in range(20)], 150)
        notes = [(60, 700 - 12 * 14, "Definition."), (60, 700 - 12 * 5, "Deadline."), (60, 700, "Kites.")]
        self.assertEqual(self.read(made([*body, *notes]))[1], "")
        # A number set out to the left belongs to the text beside it.
        self.assertIn("not certain", self.read(made([*body, (130, 700 - 12 * 14, "(3)"), (130, 700 - 12 * 5, "(2)"), (130, 700, "(1)")]))[1])

    def test_a_damaged_file_gives_no_text(self) -> None:
        body = made(column(LEFT), column(RIGHT), pack=True)
        self.assertTrue(self.read(body)[0])
        at = body.rindex(b"stream\n", 0, body.rindex(b"endstream")) + 40
        broken = body[:at] + b"\x00\xff\x00\xff\x00\xff" + body[at + 6 :]
        self.assertEqual(pdfium.read(broken)[1], "")  # PDFium reads on and says nothing
        for damaged in (broken, body[: len(body) // 2], b"%PDF-1.4 x"):
            text, err = self.read(damaged)
            self.assertEqual(text, "")
            self.assertIn("cannot be read whole", err)

    def test_pages_that_show_more_than_their_words_are_found(self) -> None:
        with without_pdftotext():
            self.assertEqual(_law.scanned_pages(made(column(["a header"]), ink="50 300 400 200 re f ")), [1])
            self.assertEqual(_law.scanned_pages(made(column(["a header"]))), [])

    def test_a_law_that_needs_the_indents_says_what_is_missing(self) -> None:
        err = io.StringIO()
        with without_pdftotext(), contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            us_states_editions.layout(made(column(LEFT)))
        self.assertIn("pdftotext is not installed", err.getvalue())

    def test_pdf_extract_and_expect(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "kites.pdf"
            file.write_bytes(made([*column(RIGHT, 320), *column(LEFT)], column(["See pages 10-", "20 of the file."])))
            out = io.StringIO()
            with without_pdftotext(), contextlib.redirect_stdout(out), mock.patch.object(sys, "argv", ["x", str(file), "--out", folder]):
                said_by(pdf_extract.main)
            text = Path(json.loads(out.getvalue().splitlines()[-1])["path"]).read_text()
            self.assertIn("\n".join([*LEFT, *RIGHT]), text)
            self.assertIn("See pages 10-20 of the file.", text)
            a = argparse.Namespace(file=str(file), url="https://www.boe.es/x.pdf", via="user", expect="left column line two", copied_at=None, out=str(Path(folder) / "out"))
            with without_pdftotext(), contextlib.redirect_stdout(io.StringIO()):
                said_by(sources.cmd_add, a)
            self.assertTrue(list((Path(folder) / "out").glob("*.pdf")))

    def test_two_threads_never_use_pdfium_together(self) -> None:
        inside, most, count = 0, 0, threading.Lock()
        import pypdfium2
        real = pypdfium2.PdfDocument

        def opened(body: bytes) -> object:
            nonlocal inside, most
            with count:
                inside += 1
                most = max(most, inside)
            time.sleep(0.01)
            with count:
                inside -= 1
            return real(body)
        files = [made(column([f"file {n}"])) for n in range(8)]
        with mock.patch.object(pypdfium2, "PdfDocument", opened), ThreadPoolExecutor(4) as pool:
            texts = [pages[0].text.strip() for pages, _ in pool.map(pdfium.read, files)]
        self.assertEqual((most, texts), (1, [f"file {n}" for n in range(8)]))


class LineEnds(unittest.TestCase):
    PAGE = ["It is a choice-of-court clause, and the recognition is asked.", "The parties signed a choice-of-", "court clause for the recog-", "nition of kites, see pages 10-",
            "20 and sections 5(1)-", "(3) of Law 116-", "4, by a non-", "Member State, for 100 -", "200 euros and the wind-", "mill."]
    # What pdftotext 26.01 makes of this page.
    DROPPED = ("It is a choice-of-court clause, and the recognition is asked.\nThe parties signed a choice-ofcourt clause for the recognition of kites, see pages 1020 and sections 5(1)(3) of "
               "Law 1164, by a nonMember State, for 100 200 euros and the windmill.\n\n\f")
    WHOLE = "a choice-of-court clause for the recognition of kites, see pages 10-20 and sections 5(1)-(3) of Law 116-4, by a non-Member State, for 100 - 200 euros and the wind"

    def with_pdftotext(self, text: str, body: bytes, **how: bool) -> str:
        with mock.patch.object(_law.shutil, "which", return_value="x"), mock.patch.object(_law.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, text.encode(), b"")):
            return said_by(_law.pdf_text, body, **how)[0]

    def test_hyphens_that_pdftotext_drops_come_back(self) -> None:
        body = made(column(self.PAGE))
        self.assertIn(self.WHOLE + "[-]mill.", self.with_pdftotext(self.DROPPED, body, marks=True))
        self.assertIn(self.WHOLE + "mill.", self.with_pdftotext(self.DROPPED, body))
        with without_pdftotext():
            self.assertIn(self.WHOLE + "[-]mill.", said_by(_law.pdf_text, body, marks=True)[0])

    def test_a_right_number_is_found_and_a_wrong_one_is_not(self) -> None:
        text = self.with_pdftotext(self.DROPPED, made(column(self.PAGE)), marks=True)
        quotes.locate(text, "of kites, see pages 10-20 and sections 5(1)-(3)")
        for wrong in ("of kites, see pages 1020 and sections", "signed a choice-ofcourt clause for", "by a nonMember State, for 100"):
            with self.assertRaises(quotes.Problem, msg=wrong):
                quotes.locate(text, wrong)

    def test_the_same_letters_without_a_line_end_stay(self) -> None:
        page = ["Form 1020 is sent with the pages 10-", "20 of the file."]
        self.assertIn("Form 1020 is sent with the pages 10-20 of", self.with_pdftotext("Form 1020 is sent with the pages 1020 of the file.\n\f", made(column(page))))

    def test_a_file_with_soft_hyphens_tells_the_others_apart(self) -> None:
        body = made(column(["Kites of a well-", "known town in recog-", "nition of the wind."]))
        self.assertIn("a well-known town in recognition of", self.with_pdftotext("Kites of a wellknown town in recog\u00ad\nnition of the wind.\n\f", body, marks=True))

    def test_an_open_place_allows_both_readings_and_is_told(self) -> None:
        text = "The kite is flown beside the wind[-]mill of the town, and never at night."
        for quote in ("flown beside the windmill of the town", "flown beside the wind-mill of the town"):
            line = quotes.locate(text, quote)
            self.assertIn("wind-mill at the end of a line", doubts.of_line_end(text, quote, line))
        with self.assertRaises(quotes.Problem):
            quotes.locate(text, "flown beside the wind mill of the town")
        self.assertEqual(doubts.of_line_end(text, "and never at night", 0), "")


if __name__ == "__main__":
    unittest.main()
