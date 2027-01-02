"""PDFs without `pdftotext`, the order of their lines, and the hyphens at line ends. The PDFs are made here, with invented words."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import contextlib
import html
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
import tracemalloc
from unittest import mock
import unittest
import zlib

from fazan import _law, doctor, doubts, pdf_extract, pdfium, quotes, sources, us_states_editions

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


def rebuilt(body: bytes) -> bytes:
    """The same file with the places of its parts counted again."""
    body = body[: body.rindex(b"xref\n0", 0, body.rindex(b"startxref"))]
    at = [m.start() for m in re.finditer(rb"^\d+ 0 obj", body, re.M)]
    table = b"".join(b"%010d 00000 n \n" % x for x in at)
    return body + b"xref\n0 %d\n0000000000 65535 f \n%strailer<</Root 1 0 R/Size %d>>\nstartxref\n%d\n%%%%EOF" % (len(at) + 1, table, len(at) + 1, len(body))


def column(lines: list[str], x: float = 60, y: float = 700, step: float = 12) -> list[tuple[float, float, str]]:
    return [(x, y - step * n, line) for n, line in enumerate(lines)]


def without_pdftotext():
    return mock.patch.dict(os.environ, {"PATH": "/nowhere"})


def said_by(what, *args, **how):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        out = what(*args, **how)
    return out, err.getvalue()


class WithoutPdftotext(unittest.TestCase):
    def read(self, body: bytes) -> tuple[str, str]:
        with without_pdftotext():
            return said_by(_law.pdf_text, body)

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

    def test_short_columns_are_never_mixed_without_a_word(self) -> None:
        left, right = ["The owner shall pay", "the rent of the kite", "on the first of May."], ["The guest shall keep", "no more than ten dogs", "in the open garden."]
        rows = [line for n in range(3) for line in (column(left)[n], column(right, 320)[n])]
        self.assertIn("not certain", self.read(made(rows))[1])
        notes = [(60, 700, "The owner of the rented property shall pay"), (320, 700, "no rent"), (60, 688, "the full amount on the first day of May."), (320, 688, "is due.")]
        self.assertIn("not certain", self.read(made(notes))[1])
        uneven = [(60, 700, "The fee for the kite varies from 10-"), (320, 694, "30 euros may be deducted."), (60, 688, "20 euros on each day.")]
        self.assertIn("not certain", self.read(made(uneven))[1])
        for page in ([*column(RIGHT[:3], 320), *column(LEFT)], [*column(RIGHT, 320), *column(LEFT[:3])]):
            text, err = self.read(made(page))
            self.assertTrue("not certain" in err or text.splitlines()[0] == LEFT[0], text)

    def test_a_number_cut_at_the_end_of_a_column_takes_nothing_from_a_note(self) -> None:
        page = [*column([*LEFT, "for the pages 10-"]), *column(["2012 is the year of the note"], 60, 300), *column(["20 of the file", *RIGHT], 320)]
        self.assertNotIn("10-2012", self.read(made(page))[0])

    def test_a_word_set_with_spaced_letters_is_one_word_when_the_document_has_it(self) -> None:
        head = [(60, 700, "S"), (69, 700, "ubsection two tells of the kite.")]
        self.assertIn("S ubsection", self.read(made(head, ink="3 Tc "))[0])  # nothing in the file shows such a word
        told = made([*head, (60, 600, "The subsection applies to each kite.")], ink="3 Tc ")
        self.assertEqual(self.read(told)[0].splitlines(), ["Subsection two tells of the kite.", "The subsection applies to each kite."])
        # Not when both pieces are words of the document, nor when they stand further apart than its letters do.
        for one, x, two, other in (("a", 68, "part of the kite.", "It flies apart from a part of the town."), ("S", 71.5, "ubsection two of it.", "The subsection applies.")):
            text = self.read(made([(60, 700, one), (x, 700, two), (60, 600, other)], ink="3 Tc "))[0]
            self.assertIn(f"{one} {two}", text)

    def test_the_number_of_a_footnote_stands_apart_from_its_first_word(self) -> None:
        def note(number: str, words: str, rise: str = "4 Ts") -> str:  # the number is small and raised
            put = f"BT /F 6 Tf {rise} 60 300 Td ({number}) Tj /F 10 Tf 0 Ts ({words}) Tj ET "
            return self.read(made(column(LEFT), ink=put))[0].splitlines()[-1]

        self.assertEqual(note("101", "Employees may fly a kite."), "101 Employees may fly a kite.")
        self.assertEqual(note("10", "12 kites were lost."), "10 12 kites were lost.")  # and not 1012 kites
        # Other numbers before a letter stay as they are: on the line, or with a small ending.
        self.assertEqual(note("101", "Employees may fly a kite.", "0 Ts"), "101Employees may fly a kite.")
        for whole in ("5th kite", "300gg of kites", "12A of the act", "1012 kites"):
            self.assertEqual(self.read(made([(60, 700, whole)]))[0], whole)
        self.assertEqual(self.read(made([], ink="BT /F 10 Tf 60 700 Td (5) Tj /F 7 Tf 2 Ts (th) Tj /F 10 Tf 0 Ts ( kite) Tj ET "))[0], "5th kite")
        self.assertEqual(self.read(made([], ink="BT /F 6 Tf 4 Ts 60 700 Td (2) Tj /F 10 Tf 0 Ts (H and more) Tj ET "))[0], "2H and more")

    def test_damage_behind_two_filters_is_found(self) -> None:
        import base64
        def packed(data: bytes) -> bytes:
            body = made(column(["The first page."]), column(["The second page."]))
            words = body[body.index(b"stream\n") + 7 : body.index(b"\nendstream")]
            whole = zlib.compress(words)
            put = base64.a85encode(whole[:9] + b"\x00\xff\x00" + whole[12:] if data else whole) + b"~>"
            old = b"<</Length %d>>stream\n%s" % (len(words), words)
            return rebuilt(body.replace(old, b"<</Length %d/Filter[/ASCII85Decode/FlateDecode]/DecodeParms[null]>>stream\n%s" % (len(put), put)))
        self.assertIn("The first page.", self.read(packed(b""))[0])
        self.assertEqual(self.read(packed(b"x"))[0], "")
        odd = rebuilt(made(column(["The first page."])).replace(b">>stream", b"/Filter/NoSuchThing>>stream"))
        self.assertEqual(self.read(odd)[0], "")
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "odd.pdf").write_bytes(odd)
            out = io.StringIO()
            with without_pdftotext(), contextlib.redirect_stdout(out), mock.patch.object(sys, "argv", ["x", f"{folder}/odd.pdf", "--out", folder]):
                said_by(pdf_extract.main)
            self.assertEqual(json.loads(out.getvalue().splitlines()[-1])["damaged_pages"], [1])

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

    def with_pdftotext(self, text: str, *blocks: list[str]) -> tuple[str, str]:
        """What is read when pdftotext prints this text, and these blocks of lines with their hyphens."""
        page = "".join("<block x>" + "".join("<line x>" + "".join(f"<word x>{html.escape(w)}</word>" for w in line.split()) + "</line>" for line in block) + "</block>" for block in blocks)

        def run(command: list[str], **_: object) -> subprocess.CompletedProcess:
            return subprocess.CompletedProcess(command, 0, (f"<page x>{page}</page>" if "-bbox-layout" in command else text).encode(), b"")
        with mock.patch.object(_law.subprocess, "run", run):
            return said_by(_law.pdf_text, b"%PDF")

    def test_hyphens_that_pdftotext_drops_come_back(self) -> None:
        self.assertIn(f"{self.WHOLE}{pdfium.UNSURE}mill.", self.with_pdftotext(self.DROPPED, self.PAGE)[0])
        with without_pdftotext():
            self.assertIn(f"{self.WHOLE}{pdfium.UNSURE}mill.", said_by(_law.pdf_text, made(column(self.PAGE)))[0])

    def test_a_right_number_is_found_and_a_wrong_one_is_not(self) -> None:
        text = self.with_pdftotext(self.DROPPED, self.PAGE)[0]
        quotes.locate(text, "of kites, see pages 10-20 and sections 5(1)-(3)")
        for wrong in ("of kites, see pages 1020 and sections", "signed a choice-ofcourt clause for", "by a nonMember State, for 100"):
            with self.assertRaises(quotes.Problem, msg=wrong):
                quotes.locate(text, wrong)

    def test_a_hyphen_goes_to_its_own_place_among_equal_words(self) -> None:
        for text, blocks, right in (
            ("The fee is 1030 per day.\n\nThe fee is 1020 per day.\n\f", (["The fee is 1030 per day."], ["The fee is 10-", "20 per day."]), "The fee is 1030 per day.\n\nThe fee is 10-20 per day."),
            ("The number is 10 20 today.\nThe number is 1030 today.\n\f", (["The number is 10 -", "20 today.", "The number is 10-", "30 today."],), "The number is 10 - 20 today.\nThe number is 10-30 today."),
            ("From -50-20 units.\n\f", (["From -50-", "-20 units."],), "From -50--20 units."),
            ("The pages 102012 is a year.\n\f", (["The pages 10-"], ["2012 is a year."]), "The pages 10-\n2012 is a year."),
            ("See the pages 10-\n\f", (["See the pages 10-"],), "See the pages 10-"),
            ("The kite-\n- first\n\f", (["The kite-", "- first"],), "The kite-\n- first"),
        ):
            self.assertEqual(self.with_pdftotext(text, *blocks), (right, ""))

    def test_a_hyphen_that_finds_no_place_is_told(self) -> None:
        self.assertIn("page(s) 1, ", self.with_pdftotext("Quite other words 1020.\n\f", ["See the pages 10-", "20 of the file."])[1])
        with mock.patch.object(_law.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"An older pdftotext.\n\f", b"")):
            self.assertIn("could not be checked", said_by(_law.pdf_text, b"%PDF")[1])

    def test_another_word_does_not_settle_what_can_be_two_words(self) -> None:
        for other, start, end in (("must resign today", "re", "sign the lease"), ("must re-sign today", "re", "sign the lease"), ("an automatic refund", "re", "fund the kite")):
            lines = [f"The director has {other}.", f"The parties shall {start}-", f"{end} of recog\u00ad", "nised boats."]
            text = self.with_pdftotext(f"{lines[0]}\nThe parties shall {start}{end} of recog\u00ad\nnised boats.\n\f", lines)[0]
            self.assertIn(f"shall {start}{pdfium.UNSURE}{end} of recognised boats", text)
            with without_pdftotext():
                self.assertIn(f"shall {start}{pdfium.UNSURE}{end}", said_by(_law.pdf_text, made(column(lines[:3])))[0])

    def test_a_hyphen_that_pdftotext_kept_is_never_taken_out(self) -> None:
        for cut in ("The parties must re-sign the lease today.", "The parties must re-\nsign the lease today."):  # the second where a column ends
            text = self.with_pdftotext(f"{cut}\n\f", ["The parties must re-"], ["sign the lease today."])[0]
            self.assertEqual(text, f"The parties must re{pdfium.UNSURE}sign the lease today.")
        # Another word of the document can join the halves. That is a reason to doubt the hyphen, and no more.
        text = self.with_pdftotext("The windmill turns.\nThe old wind-\nmill stands.\n\f", ["The windmill turns.", "The old wind-"], ["mill stands."])[0]
        self.assertIn(f"The old wind{pdfium.UNSURE}mill stands.", text)
        with without_pdftotext():
            text = said_by(_law.pdf_text, made(column(["The parties must re-", "sign the lease today."])))[0]
            self.assertEqual(text, f"The parties must re{pdfium.UNSURE}sign the lease today.")

    def test_the_beginning_of_another_word_joins_no_two_words(self) -> None:
        known = ["The alpha form, methylkite and alphamethadol are listed.", "So are recognition and arrangement, or an alpha-", "methylkite. The arrange-", "ments stay."]
        text = self.with_pdftotext("\n".join(known).replace("-\n", "") + "\n\f", known)[0]
        self.assertIn(f"an alpha{pdfium.UNSURE}methylkite. The arrangements stay.", text)

    def test_a_reader_finds_a_day_in_a_cut_word_and_prints_the_sign(self) -> None:
        cuts = pdfium.Cuts()
        text = f"It starts on 1 Janu{pdfium.UNSURE}ary 2022, and all must re{pdfium.UNSURE}sign then. The board can resign today."
        self.assertEqual(_law.dates_in(cuts.plain(text)), ["20220101"])
        self.assertEqual(_law.dates_in(text), ["20220101"])
        self.assertEqual(cuts.shown(cuts.plain(text)), text)
        self.assertEqual(cuts.shown("Other words stay."), "Other words stay.")

    def test_a_page_is_found_by_a_cut_word_in_both_readings(self) -> None:
        for asked in ("the windmill turns", "the wind-mill turns"):
            self.assertTrue(sources._holds(asked, f"See: the wind{pdfium.UNSURE}mill turns."))
        self.assertFalse(sources._holds("the wind mill turns", f"See: the wind{pdfium.UNSURE}mill turns."))

    def test_a_hyphen_that_the_file_calls_soft_stays_in_a_number(self) -> None:
        self.assertEqual(self.with_pdftotext("The pages 10\u00ad\n20 of the recog\u00ad\nnised file.\n\f", ["The pages 10\u00ad", "20 of the recog\u00ad", "nised file."])[0], "The pages 10-20 of the recognised file.")

    def test_the_pdftotext_of_git_for_windows_is_as_good_as_none(self) -> None:
        def xpdf(command: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
            return subprocess.CompletedProcess(command, 0 if "-v" in command else 99, b"", b"pdftotext version 4.06 [www.xpdfreader.com]\nCopyright 1996-2025 Glyph & Cog, LLC\n")

        body = made(column(["The kite belongs to", "whoever holds the string."]))
        with mock.patch.object(_law.subprocess, "run", xpdf), mock.patch.object(_law.shutil, "which", lambda name: name):
            self.assertFalse(_law.has_pdftotext())
            self.assertIn("whoever holds the string.", _law.pdf_text(body))
            self.assertEqual(_law.pdftotext("-", body=body), ("", _law.NO_PDFTOTEXT))
            self.assertEqual(_law.scanned_pages(made(column(["A map"]), ink="60 100 400 500 re f ")), [1])
            self.assertEqual(doctor._pdf()[1], "OPTIONAL")

    @unittest.skipUnless(_law.has_pdftotext(), "needs pdftotext")
    def test_the_real_program_and_pdfium_agree(self) -> None:
        body = made(column(self.PAGE), [*column([*LEFT, "for the pages 10-"]), *column(["2012 is the year of the note"], 60, 300), *column(["20 of the file", *RIGHT], 320)])
        text = said_by(_law.pdf_text, body)[0]
        self.assertIn(f"{self.WHOLE}{pdfium.UNSURE}mill.", " ".join(text.split()))
        self.assertNotIn("10-2012", text)
        self.assertNotIn("102012", text)

    def test_signs_of_other_sources_are_no_line_ends(self) -> None:
        for text, wrong in (("A charge of 10[-]20 units is due each year.", "A charge of 1020 units is due"), (f"A charge of 10{pdfium.UNSURE}20 units is due each year.", "A charge of 1020 units is due"), ("The kite re[-]sign clause holds each year.", "The kite resign clause holds")):
            with self.assertRaises(quotes.Problem):
                quotes.locate(text, wrong)
        literal = made(column([f"The wind{pdfium.UNSURE.encode('cp1252').decode('cp1252')}mill turns."]))
        with without_pdftotext():
            self.assertNotIn(pdfium.UNSURE, said_by(_law.pdf_text, literal)[0])

    def test_many_digits_take_little_memory(self) -> None:
        tracemalloc.start()
        pdfium.Hyphens(["1" * 12000])
        most = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        self.assertLess(most, 2_000_000)

    def test_an_open_place_allows_both_readings_and_is_told(self) -> None:
        text = f"The kite is flown beside the wind{pdfium.UNSURE}mill of the town, and never at night."
        for quote in ("flown beside the windmill of the town", "flown beside the wind-mill of the town"):
            line = quotes.locate(text, quote)
            self.assertIn("wind-mill at the end of a line", doubts.of_line_end(text, quote, line))
        with self.assertRaises(quotes.Problem):
            quotes.locate(text, "flown beside the wind mill of the town")
        self.assertEqual(doubts.of_line_end(text, "and never at night", 0), "")
        far = "\n".join(["The kite is flown beside the old church", *["and over many other places of the wide town"] * 12, f"and at last beside the wind{pdfium.UNSURE}mill of the town."])
        for quote in ("flown beside the old church [...] at last beside the windmill of", f"at last beside the wind{pdfium.UNSURE}mill of the town"):
            self.assertIn("wind-mill at the end", doubts.of_line_end(far, quote, quotes.locate(far, quote)), quote)

    def test_each_place_has_its_own_reading(self) -> None:
        text = f"The parties may re{pdfium.UNSURE}sign or they may re{pdfium.UNSURE}sign the lease. " + "The kite is flown at noon. " * 40 + f"The directors resign, re{pdfium.UNSURE}sign{pdfium.UNSURE}ing the lease."
        for quote in ("may resign or they may re-sign the lease", "may re-sign or they may resign the lease", "The parties may resign [...] resign, re-signing the lease"):
            self.assertIn("re-sign", doubts.of_line_end(text, quote, quotes.locate(text, quote)), quote)
        for wrong in ("The directors re-sign, resigning the lease", "may re sign or they may resign the lease", "or they may re the lease or they"):
            with self.assertRaises(quotes.Problem, msg=wrong):
                quotes.locate(text, wrong)


class Skills(unittest.TestCase):
    def test_the_heads_of_the_skills_are_plain_yaml(self) -> None:
        for file in (Path(__file__).parent.parent / ".agents" / "skills").glob("*/SKILL.md"):
            for line in file.read_text(encoding="utf-8").split("---\n")[1].splitlines():
                name, _, value = line.partition(": ")
                self.assertFalse(": " in value and value[0] not in "\"'|>", f"{file.parent.name}: {name}")


if __name__ == "__main__":
    unittest.main()
