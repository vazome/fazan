"""Offline tests for fazan/ch_zh.py and fazan/ch_zh_pdf.py, on an invented law set like the PDFs of Zürich."""
from __future__ import annotations

import contextlib
import io
import json
import re
import unittest
from unittest import mock

from fazan import ch_cantons, ch_zh, law as law_command
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM
from fazan.act import recognise
from fazan.applicable import gap_id
from fazan.ch_zh_pdf import Text
from tests.country import CountryCase

BASE = "/de/politik-staat/gesetze-beschluesse/gesetzessammlung/zhlex-ls/erlass-"
TOP = 516.0
SCALE = 0.80  # PDFium gives a line of Helvetica more height than the font of the collection has
Item = tuple[float, float, str, float, bool]  # x, y, words, size, bold


class Sheet:
    """A law on pages of 420 by 595 points: the column of an odd page goes from 54 to 332, and that of an even page from 88 to 366."""

    def __init__(self, number: str = "999.1", stamp: str = "1. 7. 23 - 121") -> None:
        self.number, self.stamp, self.pages = number, stamp, []
        self.page()

    def page(self) -> "Sheet":
        self.y = TOP
        odd = len(self.pages) % 2 == 0
        self.left = 54.0 if odd else 88.0
        self.beside = 337.0 if odd else 20.0
        self.items: list[Item] = [(self.left, 539, "Bootsgesetz" if odd else self.number, 9, False), (self.left + 262, 539, self.number if odd else "Bootsgesetz", 9, False)]
        self.items += [(327, 50, str(len(self.pages) + 1), 9, False), (54, 50, self.stamp, 9, False)] if odd else [(88, 50, str(len(self.pages) + 1), 9, False)]
        self.pages.append(self.items)
        return self

    def put(self, x: float, words: str, size: float = 9, bold: bool = False, up: float = 0) -> "Sheet":
        self.items.append((self.left + x, self.y + up, words, size, bold))
        return self

    def down(self, by: float = 11) -> "Sheet":
        self.y -= by
        return self

    def line(self, x: float, words: str, size: float = 9, bold: bool = False) -> "Sheet":
        return self.put(x, words, size, bold).down(11 if size > 8 else 9)

    def begin(self, number: str, words: str, note: str = "", title: str = "", paragraph: str = "", bold: bool = False) -> "Sheet":
        """The first line of a provision: its number, the raised number of a note close behind, that of the paragraph apart from it."""
        self.down(5)
        if title:
            self.items.append((self.beside, self.y, title, 7.5, False))
        self.put(14, number, bold=bold)
        at = 14 + wide(number)
        if note:
            self.put(at, note, 5, up=3)
        if paragraph:
            self.put(at + 14, paragraph, 5, up=3)
        return self.put(at + 20, words).down()

    def counted(self, paragraph: str, words: str) -> "Sheet":
        return self.put(14, paragraph, 5, up=3).put(20, words).down()

    def notes(self, *said: str) -> "Sheet":
        self.down(20)
        for n, words in enumerate(said, 1):
            self.put(5, str(n), 4.5, up=2.4)
            for part in words.split("|"):
                self.line(12, part, 7.5)
        return self

    def pdf(self) -> bytes:
        """The smallest file that holds this: two fonts, and one stream of text for each page."""
        fixed = 3 + 2 * len(self.pages)
        parts = [b"<</Type/Catalog/Pages 2 0 R>>", f"<</Type/Pages/Count {len(self.pages)}/Kids[{' '.join(f'{3 + 2 * n} 0 R' for n in range(len(self.pages)))}]>>".encode()]
        for n, items in enumerate(self.pages):
            said = "\n".join(f"BT /F{2 if bold else 1} {size * SCALE:.2f} Tf 1 0 0 1 {x:.2f} {y:.2f} Tm ({re.sub(r'([()\\])', r'\\\1', words)}) Tj ET" for x, y, words, size, bold in items).encode("cp1252")
            parts += [f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 420 595]/Contents {4 + 2 * n} 0 R/Resources<</Font<</F1 {fixed} 0 R/F2 {fixed + 1} 0 R>>>>>>".encode(), b"<</Length %d>>stream\n%s\nendstream" % (len(said), said)]
        described = f"/FontDescriptor {fixed + 2} 0 R"  # its thick stems tell PDFium that the type is bold
        parts += [f"<</Type/Font/Subtype/Type1/BaseFont/{name}/Encoding/WinAnsiEncoding{more}>>".encode() for name, more in (("Helvetica", ""), ("Helvetica-Bold", described))]
        parts += [b"<</Type/FontDescriptor/FontName/Helvetica-Bold/Flags 32/StemV 150/Ascent 950/Descent -215/CapHeight 718/ItalicAngle 0/FontBBox[-170 -228 1003 962]>>"]
        out, places = b"%PDF-1.4\n", []
        for n, part in enumerate(parts, 1):
            places.append(len(out))
            out += b"%d 0 obj\n%s\nendobj\n" % (n, part)
        table = b"".join(b"%010d 00000 n \n" % at for at in places)
        return out + b"xref\n0 %d\n0000000000 65535 f \n%strailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(parts) + 1, table, len(parts) + 1, len(out))


def wide(words: str) -> float:
    """How far 9 point Helvetica reaches, near enough: before SCALE, figures and § take 5 points, a dot or a space 2.5."""
    return SCALE * sum(2.5 if c in ". " else 6.5 if c.isupper() else 3.0 if c in "rt" else 5.0 for c in words)


OLD, NEW = "Wer ein Boot vermietet, meldet dies der Gemeinde.", "Wer ein Boot vermietet, meldet dies dem Kanton."
SAVING = "Verträge aus der Zeit vor der Änderung folgen § 4 in der alten Fassung."
MADE = "Fassung gemäss G vom 7. Juni 2022 (OS 77, 50; ABl 2022-01-07). In Kraft seit|1. Januar 2023."


def first(stamp: str = "1. 1. 22 - 115") -> Sheet:
    return Sheet(stamp=stamp).line(0, "Bootsgesetz", 12, True).line(0, "(vom 4. Mai 2015)").begin("§ 4.", OLD, title="Meldung", paragraph="1").counted("2", "Die Meldung ist frei.").begin("§ 5.", "Die Gebühr beträgt 20 Franken.", title="Gebühr")


def second(stamp: str = "1. 1. 23 - 119", note: str = MADE) -> Sheet:
    s = Sheet(stamp=stamp).line(0, "Bootsgesetz", 12, True).line(0, "(vom 4. Mai 2015)")
    s.line(0, "Erster Teil: Vermietung", 9, True).begin("§ 4.", NEW, "1", "Meldung", "1").counted("2", "Die Meldung ist frei.")
    s.begin("§ 5.", "", "2").begin("§ 6 a.", "Der Kanton führt die Aufsicht.", "3", "Aufsicht")
    s.down(8).line(0, "Übergangsbestimmung zur Änderung vom 7. Juni 2022", 9, True).line(0, "(OS 77, 50)").line(14, SAVING)
    return s.notes(note, "Aufgehoben durch G vom 7. Juni 2022 (OS 77, 50). In Kraft seit 1. Januar 2023.", "Eingefügt durch G vom 7. Juni 2022 (OS 77, 50). In Kraft seit 1. Januar 2023.")


def address(supplement: int, made: str = "2015_05_04", starts: str = "2016_01_01") -> str:
    return f"{BASE}999_1-{made}-{starts}-{supplement:03}.html"


def page(rows: list[tuple[str, str]], file: str) -> bytes:
    """rows: (address, the words of the list)."""
    listed = "".join(f"<li><a href='{link}'><input value='x'/><label>{told}</label></a></li>" for link, told in rows)
    return f"<html><body><ul>{listed}</ul><a download href='{file}'>PDF</a></body></html>".encode()


def opens(n: int) -> str:
    return f"https://www.notes.zh.ch/appl/zhlex_r.nsf/OpenAttachment?Open&amp;docid={n:032}&amp;file=999.1_4.5.15_{n}.pdf"


def stored(n: int) -> str:
    return f"https://www.notes.zh.ch/appl/zhlex_r.nsf/WebView/{n:032}/$File/999.1_4.5.15_{n}.pdf"


ROWS = [(address(119), "119  (aktuell)"), (address(115), "115  (in Kraft bis 01.01.2023)")]


SEARCH = f"{ch_zh.SEARCH}?includeRepealedEnactments=on&referenceNumber=999.1"


class Zurich(CountryCase):
    not_alone = ("Übergangsbestimmung zur Änderung vom 7. Juni 2022",)
    module, act, article, place = ch_cantons, "ch-zh/999.1", "4", "ch-zh"

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.object(ch_zh, "cached_get", self.get)
        patch.start()
        self.addCleanup(patch.stop)
        self.site[SEARCH] = json.dumps({"data": [{"link": address(119), "referenceNumber": "999.1", "enactmentTitle": "Bootsgesetz", "enactmentDate": "04.05.2015", "withdrawalDate": ""}]}).encode()
        self.hold(ROWS, {115: first(), 119: second()})

    def hold(self, rows: list[tuple[str, str]], files: dict[int, Sheet]) -> None:
        for link, told in rows:
            n = int(told[:3])
            self.site[ch_zh.SITE + link] = page(rows, opens(n) if n in files else "https://www.notes.zh.ch/appl/zhlex_r.nsf/WebRT/ABC")
        self.site.update({stored(n): sheet.pdf() for n, sheet in files.items()})

    def points(self, record: dict[str, object]) -> str:
        return " ".join(f"Not looked into: [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])

    def fails(self, code: int, words: str, *args: str) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as stop, mock.patch("sys.argv", ["law", self.code, *args, "--out", str(self.dir / "sources")]):
            law_command.main()
        self.assertEqual(stop.exception.code, code, err.getvalue())
        self.assertIn(words, err.getvalue())

    # ---------------- comparisons ----------------

    def test_two_wordings_and_the_checks_on_a_quotation(self) -> None:
        days = ("2022-05-01", "2023-05-01")
        record, saved = self.compare(*days)
        self.assertEqual((record["article"], set(record["act_status"].values()), record["rules_found"]), ("§ 4", {"in_force"}, 1), saved)
        self.assertIn(f"### art_4 — § 4: Meldung [text of the act since 20220101]\n1 {OLD}\n2 Die Meldung ist frei.", saved)
        self.assertIn(f"### art_4 — § 4: Meldung [text of the act since 20230101]\n1 {NEW}\n2 Die Meldung ist frei.", saved)
        self.assertIn("decided 2022-06-07, in force from 2023-01-01 (OS 77, 50): § 4 changed", saved)
        self.assertIn(SAVING, saved)
        rest = f'"{SAVING}" [rule]({self.file(record)}#rule). {self.points(record)}'
        said = self.check(f'"{OLD}" [§ 4]({self.file(record)}#day1). {rest}', *days)
        self.assertTrue(said.startswith("passed"), said)
        self.assertIn("not of 20230501", self.check(f'"{OLD}" [§ 4]({self.file(record)}#day2). {rest}', *days))
        self.assertIn("not found word for word", self.check(f'"{OLD.replace("Boot", "Schiff")}" [§ 4]({self.file(record)}#day1). {rest}', *days))

    def test_a_change_between_two_supplements_is_told_by_the_next_text_only(self) -> None:
        self.hold(ROWS, {115: first(), 119: second(note=MADE.replace("1. Januar 2023", "1. November 2022"))})
        self.assertEqual(self.run_law("text", self.act, "--article", "4", "--as-of", "20221031")[0]["act_status"], "in_force")
        self.fails(EXIT_UPSTREAM, "lacks a change that the next one, of 2023-01-01, dates before that day", "text", self.act, "--article", "4", "--as-of", "20221101")

    def test_a_provision_that_began_between_two_supplements_is_not_called_absent(self) -> None:
        new = second()
        new.items[:] = [(x, y, words.replace("1. Januar 2023.", "1. November 2022."), size, bold) for x, y, words, size, bold in new.items]
        self.hold(ROWS, {115: first(), 119: new})
        self.fails(EXIT_UPSTREAM, "lacks a change", "text", self.act, "--article", "§ 6 a", "--as-of", "20221115")
        self.assertEqual(self.run_law("text", self.act, "--article", "§ 6 a", "--as-of", "20220601")[0]["act_status"], "not_in_force")

    def test_a_text_that_holds_a_later_change_is_not_the_text_of_the_day(self) -> None:
        self.hold(ROWS, {115: first(), 119: second(note=MADE.replace("1. Januar 2023", "1. Februar 2023"))})
        self.fails(EXIT_UPSTREAM, "holds a change that started later", "text", self.act, "--article", "4", "--as-of", "20230115")

    def test_a_provision_whose_note_says_that_it_waits(self) -> None:
        """The act on information of 2007 (170.4): §§ 30-33 started before the rest, whose note said "Noch nicht in Kraft."."""
        for note, states in (("Noch nicht in Kraft.", ("in_force", "unknown")), ("In Kraft seit 1. Oktober 2022 (OS 77, 60).", ("in_force", "unknown"))):
            sheet = first()
            sheet.begin("§ 6.", "Der Kanton führt die Aufsicht.", "2", "Aufsicht").notes("OS 70, 12.", note)
            self.hold(ROWS, {115: sheet, 119: second()})
            self.assertEqual(tuple(self.compare("2022-05-01", article=n)[0]["act_status"]["day1"] for n in ("5", "6")), states, note)

    def test_an_act_that_started_in_steps(self) -> None:
        sheet = first().notes("Inkrafttreten: 1. Januar 2022, § 5: 1. Oktober 2022.")
        self.hold(ROWS, {115: sheet, 119: second()})
        self.assertEqual([self.compare(day, article="5")[0]["act_status"]["day1"] for day in ("2022-05-01", "2022-10-01")], ["unknown", "in_force"])

    def test_the_stamp_on_the_pages_must_fit_the_number_of_the_supplement(self) -> None:
        """The site gave the file of supplement 115 for number 116 of the constitution."""
        for stamp, told in (("1. 1. 22 - 114", "its pages say 2022-01-01, supplement 114"), ("1. 4. 22 - 115", "its pages say 2022-04-01"), ("ohne Tag", "its pages do not give one day")):
            with self.subTest(stamp):
                self.hold(ROWS, {115: first(stamp), 119: second()})
                self.fails(EXIT_UPSTREAM, told, "text", self.act, "--article", "4", "--as-of", "20220501")

    def test_repealed_and_missing_provisions(self) -> None:
        record, saved = self.run_law("text", self.act, "--article", "5", "--as-of", "20230501")
        self.assertEqual(record["act_status"], "not_in_force")
        self.assertIn("repealed from 20230101", saved)
        self.fails(EXIT_NOT_FOUND, "has no provision '99'", "text", self.act, "--article", "99", "--as-of", "20230501")

    def test_an_older_web_page_is_not_read(self) -> None:
        self.hold([*ROWS, (address(33, "1999_03_01", "2000_01_01"), "033  (in Kraft bis 31.12.2002)")], {115: first(), 119: second()})
        self.fails(EXIT_UPSTREAM, "is no PDF but an older web page", "text", self.act, "--article", "4", "--as-of", "20020601")

    # ---------------- the list of texts ----------------

    def law(self, rows: list[tuple[str, str]]) -> ch_zh.Law:
        self.hold(rows, {115: first(), 119: second()})
        self.site[SEARCH] = json.dumps({"data": [{"link": rows[0][0], "referenceNumber": "999.1", "enactmentTitle": "Bootsgesetz", "withdrawalDate": ""}]}).encode()
        return ch_zh.Law(ch_cantons.CANTONS["ch-zh"], "999.1", "de")

    def test_the_first_day_of_a_supplement(self) -> None:
        self.assertEqual([ch_zh.first_day(n) for n in (39, 60, 115, 121, 129, 132)], ["20030101", "20080401", "20220101", "20230701", "20250701", "20260401"])

    def test_days_of_texts_acts_and_an_end(self) -> None:
        rows = [(address(119), "119  (in Kraft bis 01.01.2025)"), (address(115), "115  (in Kraft bis 01.01.2023)"), (address(107, "2001_03_05", "2002_01_01"), "107  (in Kraft bis 31.12.2015)")]
        law = self.law(rows)
        self.assertEqual([(v.id, v.begins, v.ends) for v in law.versions], [(107, "20200101", "20211231"), (115, "20220101", "20221231"), (119, "20230101", "20241231")])
        self.assertEqual(law.on("20250101")[1], "not_in_force")
        self.assertEqual(ch_cantons.Law.on(law, "20241231")[1], "in_force")

    def test_a_number_and_an_address(self) -> None:
        for said in ("ch-zh/999.1", ch_zh.SITE + address(119), "http://www.zhlex.zh.ch/Erlass.html?Open&Ordnr=999.1", "http://www.zhlex.zh.ch/Erlass.html?Open&Ordnr=999.1,04.05.2015,01.01.2016,119"):
            self.assertEqual(recognise(said).id, "ch-zh/999.1", said)

    # ---------------- a page ----------------

    def read(self, sheet: Sheet) -> Text:
        text = Text(sheet.pdf(), "999.1")
        self.assertEqual(text.fault, "")
        return text

    def unit(self, text: Text, key: str) -> object:
        return next(u for u in text.units if u.key == key)

    def test_numbers_of_notes_and_of_paragraphs_are_told_apart(self) -> None:
        text = self.read(second())
        unit = self.unit(text, "4")
        self.assertEqual((unit.lines, unit.title, unit.above, text.unsure), ([f"1 {NEW}", "2 Die Meldung ist frei."], "Meldung", ("Erster Teil: Vermietung",), {}))
        self.assertIn("(1) Fassung gemäss G vom 7. Juni 2022 (OS 77, 50; ABl 2022-01-07). In Kraft seit 1. Januar 2023.", unit.notes)
        self.assertEqual([(c.element, c.kind, c.decided, c.starts, c.source) for c in text.about("4")], [("§ 4", "changed", "20220607", "20230101", "OS 77, 50")])
        self.assertEqual((text.title, text.stamp), ("Bootsgesetz", ("20230101", 119)))

    def test_a_note_with_two_days_before_its_source(self) -> None:
        text = self.read(second(note="Fassung gemäss V über den Ausgleich ab 1. Januar 2024 vom 28. Juni 2023|(OS 78, 319). In Kraft seit 1. Januar 2024."))
        self.assertEqual([(c.decided, c.starts) for c in text.about("4")], [("20230628", "20240101")])

    def test_words_go_on_over_a_page_and_a_line_end(self) -> None:
        sheet = Sheet().begin("§ 4.", "Einkommens- und Vermögenssteuern der natür-", title="Steuern").line(0, "lichen Personen, die Bei-")
        sheet.page().line(0, "träge und die öffentlich-rechtlichen Gebühren")
        self.assertEqual(self.unit(self.read(sheet), "4").lines, ["Einkommens- und Vermögenssteuern der natürlichen Personen, die Beiträge und die öffentlich-rechtlichen Gebühren"])

    def test_a_table_with_cells_of_two_lines_is_not_put_in_an_order(self) -> None:
        text = self.read(Sheet().begin("§ 4.", "Es gelten folgende Ansätze:").put(0, "Boote mit grossem Motor").line(150, "dreissig Franken im").put(0, "oder mit einem Segel").line(150, "Jahr und je Boot"))
        self.assertIn("cells of more than one line", " ".join(text.unsure.values()))
        self.assertNotIn("Segel", " ".join(self.unit(text, "4").lines))
        plain = self.read(Sheet().begin("§ 4.", "Es gelten folgende Ansätze:").put(0, "Boote").line(150, "Fr. 30").put(0, "Segel").line(150, "Fr. 20"))
        self.assertEqual((self.unit(plain, "4").lines, plain.unsure), (["Es gelten folgende Ansätze:", "Boote Fr. 30", "Segel Fr. 20"], {}))

    def test_a_page_set_in_another_way_is_unsure(self) -> None:
        sheet = Sheet().begin("§ 4.", OLD)
        sheet.items[:2] = [(54, 539, "Karte", 9, False)]
        self.assertIn("a page without the usual header", self.read(sheet).unsure.values())

    def test_a_paragraph_sign_in_the_rules_of_a_later_act_begins_no_provision(self) -> None:
        text = self.read(second().page().line(0, "Übergangsbestimmungen zur Änderung vom 1. April 2024", 9, True).begin("§ 4.", "Dieser Paragraph gehört der Änderung.", paragraph="1"))
        self.assertEqual([u.key for u in text.units].count("4"), 1)
        self.assertEqual(text.units[-1].lines, ["§ 4. 1 Dieser Paragraph gehört der Änderung."])

    def test_an_annex_is_a_provision_of_its_own(self) -> None:
        self.hold(ROWS, {115: first(), 119: second().page().line(0, "Anhang 1", 9, True).line(0, "Boote mit Motor: Fr. 30")})
        record, saved = self.run_law("text", self.act, "--article", "Anhang 1", "--as-of", "20230501")
        self.assertEqual((record["act_status"], record["article"]), ("in_force", "Anhang 1"))
        self.assertIn("Boote mit Motor: Fr. 30", saved)


del CountryCase
if __name__ == "__main__":
    unittest.main()
