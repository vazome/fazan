"""Law of Malta, on a small invented chapter: its page, and its PDFs as the pieces of text that PDFium finds."""
from __future__ import annotations

import json
import unittest
from unittest import mock

from fazan import mt, pdfium
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from fazan.applicable import gap_id
from tests.country import CountryCase
from tests.test_pdfium import made

ACT = "mt/cap/990"
PAGE = f"{mt.SITE}eli/cap/990/eng"
OLD = "The owner of a bicycle shall give a helmet to the person who hires it, and shall keep a record of it."
NEW = "The owner of a bicycle shall give a helmet and a lamp to the person who hires it, and shall keep a record of it."
RULE = "This Act shall apply only to contracts of hire that are made after its coming into force."


def sheet(n: int, *lines: tuple[str, str], gazette: bool = False) -> list[list[object]]:
    """A page. Kinds of lines: p begins a paragraph, t goes on with it, a is an indented point, h a heading, m a note in the margin beside the
    next line, f a footnote."""
    width = 347 if gazette else 289
    edge = (172 if gazette else 126) if n % 2 == 0 else 85 if gazette else 180
    top = "A 100" if gazette else f"CAP. 990. {n + 1}"
    out: list[list[object]] = [[top, edge, edge + 60, 735.0]]
    y, beside = 700.0, 700.0
    for kind, text in lines:
        if kind == "m":
            out.append([text, edge + width + 11 if n % 2 == 0 else edge - 74, edge + width + 61 if n % 2 == 0 else edge - 14, min(y, beside)])
            beside = min(y, beside) - 8
            continue
        if kind == "f":
            y = 128.0
        half = len(text) * 2.5
        x0 = {"p": edge + 10, "t": edge, "a": edge + 34, "f": edge + 1, "h": edge + width / 2 - half}[kind]
        out.append([text, x0, edge + width if len(text) > 50 else x0 + 2 * half, y])
        y -= 11
        if kind == "h":
            y -= 10
            beside = y
        elif beside > y + 20:
            beside = y
    return out


def pdf(*pages: list[list[object]]) -> bytes:
    return b"%PDF" + json.dumps(pages).encode()


def read(body: bytes) -> tuple[list[list[pdfium.Piece]], str]:
    return [[pdfium.Piece(str(t), float(a), float(b), float(y)) for t, a, b, y in page] for page in json.loads(body[4:])], ""


def split(words: str, first: int = 58) -> list[tuple[str, str]]:
    cut = words.rfind(" ", 0, first)
    return [("p", words[:cut]), *([("t", words[cut + 1:])] if words[cut + 1:] else [])]


FILL = [("p", "3. A person who hires a bicycle shall bring it back to the owner on the day"), ("t", "that is written in the contract of hire, in the state in which it was given to"), ("t", "him.")]


def chapter(two: str, *notes: str, extra: tuple[tuple[str, str], ...] = (), foot: str = "") -> bytes:
    return pdf(
        sheet(0, ("h", "CHAPTER 990"), ("h", "BICYCLE HIRE ACT"), ("p", "ACT III of 2010, as amended by Acts XX of 2012 and nothing else at all."), ("p", "Part I Of bicycles and of the persons who hire them, and their owners 1-5")),
        sheet(1, ("m", "Short title."), ("p", "1. The short title of this Act is the Bicycle Hire Act."), ("h", "PART I"), ("m", "Helmets."), *(("m", n) for n in notes), *split(f"2. (1) {two}"), ("p", "(2) The record shall have -"), ("a", "(a) the name of the person; and"), ("a", "(b) the day."), ("p", "")),
        sheet(2, *FILL, ("p", "4. The owner may ask for a deposit."), *extra, ("p", "5. Repealed by: XX.2012.4."), *([("f", foot)] if foot else [])),
    )


FIRST = chapter(OLD)
SECOND = chapter(NEW, "Amended by:", "XX.2022.2.", extra=(("m", "Lamps."), ("m", "Added by:"), ("m", "XX.2022.3."), ("p", "4A. The lamp shall be white and shall be seen from a hundred metres in the dark."), ("t", "It shall be fixed to the front of the bicycle and never to the helmet of a man.")))
CHANGE = pdf(
    sheet(0, ("h", "ACT No. XX of 2022"), ("p", "BE IT ENACTED by the President, by and with the advice and consent of the House"), ("t", "of Representatives, in this present Parliament assembled, and by its authority:-"), ("m", "Short title."), ("p", "1. (1) The short title of this Act is the Bicycle Hire (Amendment) Act, 2022, and"),
          ("t", "it shall be read as one with the Bicycle Hire Act, hereinafter the principal Act."), ("p", f"(2) {RULE}"), gazette=True),
    sheet(1, ("m", "Amendment of"), ("m", "article 2."), ("p", "2. In article 2 of the principal Act the words \"and a lamp\" shall be added after"), ("t", "the word \"helmet\", and this shall apply before and after the coming into force."), ("p", "Passed by the House of Representatives at Sitting No. 1 of the 1st December, 2022."), ("p", "Price 1 euro, printed at the press of the Government, and applies after today."), gazette=True),
)


def page(*versions: tuple[str, str], began: str = "20100301", changes: tuple[tuple[str, str, str], ...] = (("act/2022/20", "20/12/2022", ""),), name: str = "Bicycle Hire Act", path: str = "cap/990") -> bytes:
    """versions: (day, class); changes: (act, the day it was published, more words)."""
    dmy = lambda d: f"{d[6:]}/{d[4:6]}/{d[:4]}"  # noqa: E731
    first = [{"snapshotID": None, "content": dmy(began), "uri": None, "className": "vis-earliest-custom vis-no-click", "isRepealed": False}] if began else []
    kept = [{"snapshotID": f"v{d}", "content": dmy(d), "uri": f"eli/{path}/{d}/eng", "className": c, "isRepealed": "repealed" in c} for d, c in versions]
    acts = [{"uri": f"eli/{a}", "className": "vis-neutral-custom", "title": f"<div><!--Publish--> Data tal-Pubblikazzjoni : {d} {more}</div>"} for a, d, more in changes]
    return f"<b>Titolu</b>:\n<span>{name}</span> getpdf/x\nvar group1Data = {json.dumps(first + kept)};\nvar group2Data = {json.dumps(acts)};".encode()


class Malta(CountryCase):
    module, act, article = mt, ACT, "2"

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.object(pdfium, "pieces", read)
        patch.start()
        self.addCleanup(patch.stop)
        self.site[PAGE] = page(("20201211", "vis-neutral-custom"), ("20221220", "vis-inForce-custom"))
        self.site[f"{mt.SITE}getpdf/v20201211"], self.site[f"{mt.SITE}getpdf/v20221220"] = FIRST, SECOND
        self.site[f"{mt.SITE}eli/act/2022/20/eng"] = b"getpdf/act20"
        self.site[f"{mt.SITE}getpdf/act20"] = CHANGE

    def stops(self, code: int, *args: str) -> None:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code, args)

    def told(self, record: dict[str, object]) -> str:
        return " ".join(f"Not looked into: [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])

    def state(self, *days: str, article: str = "2") -> list[str]:
        return list(self.compare(*days, article=article)[0]["act_status"].values())

    def test_two_wordings_and_the_rule_of_the_changing_act(self) -> None:
        days = ("2022-12-19", "2022-12-20")
        record, text = self.compare(*days)
        self.assertEqual((record["decision"], record["article"]), ("choose", "Article 2"))
        self.assertIn(f"(2) {RULE}", text)
        self.assertNotIn("Price 1 euro", text)
        self.assertNotIn("shall be added after", text)
        file = self.file(record)
        answer = f"“{{}}” [Article 2]({file}#day{{}}). “{RULE}” [rule]({file}#rule). {self.told(record)}"
        self.assertTrue(self.check(answer.format(OLD, 1), *days).startswith("passed"), self.check(answer.format(OLD, 1), *days))
        self.assertTrue(self.check(answer.format(NEW, 2), *days).startswith("passed"))
        self.assertIn("blocked", self.check(answer.format(OLD, 2), *days))
        self.assertIn("not found word for word", self.check(answer.format(OLD.replace("helmet", "vest"), 1), *days))

    def test_before_the_act_and_before_the_first_text(self) -> None:
        self.assertEqual(self.state("2010-02-28", "2015-01-01", "2021-01-01"), ["not_yet_in_force", "unknown", "in_force", "in_force"])
        self.assertIn("text of the act on 20210101", self.compare("2021-01-01")[1])
        self.stops(EXIT_UPSTREAM, "text", ACT, "--article", "2", "--as-of", "20150101")

    def test_a_repealed_chapter_and_a_repealed_article(self) -> None:
        self.assertEqual(self.state("2021-01-01", article="5"), ["not_in_force"] * 2)
        self.assertEqual(self.state("2021-01-01", "2023-01-01", article="4A"), ["not_in_force", "in_force", "in_force"])
        self.site[PAGE] = page(("20201211", "vis-neutral-custom"), ("20230501", "vis-repealed-custom"))
        self.assertEqual(self.state("2023-04-30", "2023-05-01"), ["in_force", "not_in_force", "not_in_force"])

    def test_a_text_younger_than_its_day_counts_from_the_newest_act_in_it(self) -> None:
        # The site dates the only text 2020, and it holds a change of 2022.
        self.site[PAGE] = page(("20201211", "vis-inForce-custom"))
        self.site[f"{mt.SITE}getpdf/v20201211"] = SECOND
        self.assertEqual(self.state("2021-01-01", "2022-12-20"), ["unknown", "in_force", "in_force"])
        # The text before it was over on the day that the site gives, whatever was put into the newest one since.
        self.site[PAGE] = page(("20201211", "vis-neutral-custom"), ("20210601", "vis-inForce-custom"))
        self.site[f"{mt.SITE}getpdf/v20201211"], self.site[f"{mt.SITE}getpdf/v20210601"] = FIRST, SECOND
        self.assertEqual(self.state("2021-05-31", "2021-06-01", "2022-12-19", "2022-12-20"), ["in_force", "unknown", "unknown", "in_force", "in_force"])
        # A change that a later notice started was not in force on the day of its publication.
        self.site[PAGE] = page(("20201211", "vis-neutral-custom"), ("20210601", "vis-inForce-custom"), changes=(("act/2022/20", "20/12/2022", "Promulgat(i) bl-Avviż(i) Legali 7 tal-2023"),))
        self.assertEqual(self.state("2022-12-20", "2025-01-01"), ["unknown", "unknown", "in_force"])
        self.site[f"{mt.SITE}getpdf/v20201211"] = SECOND
        # An older text of that kind cannot be used at all.
        self.site[PAGE] = page(("20201211", "vis-neutral-custom"), ("20230101", "vis-inForce-custom"))
        self.site[f"{mt.SITE}getpdf/v20230101"] = SECOND
        self.assertEqual(self.compare("2021-01-01", "2023-01-01")[0]["decision"], "incomplete")

    def test_a_change_that_the_text_does_not_name_is_told(self) -> None:
        self.site[PAGE] = page(("20201211", "vis-neutral-custom"), ("20221220", "vis-inForce-custom"), changes=(("act/2022/20", "20/12/2022", "Promulgat(i) bl-Avviż(i) Legali 7 tal-2023"), ("act/2026/9", "01/12/2026", "")))
        gaps = " ".join(self.compare("2023-01-01")[0]["gaps"])
        self.assertIn("Act 9 of 2026, published on 2026-12-01", gaps)
        self.assertIn("## mt/act/2022/20: Act 20 of 2022 (started by Legal Notice 7 of 2023)", self.compare("2023-01-01")[1])

    def test_a_chapter_only_partly_in_force_blocks(self) -> None:
        self.site[PAGE] = page(("20201211", "vis-neutral-custom"), ("20221220", "vis-partInForce-custom"))
        self.assertEqual(self.compare("2023-01-01")[0]["decision"], "incomplete")

    def test_a_footnote_that_a_part_is_not_in_force_blocks(self) -> None:
        self.site[f"{mt.SITE}getpdf/v20221220"] = chapter(NEW, extra=(("p", "4A.* The lamp shall be white and shall be seen from a hundred metres in the dark."),), foot="*this article is not yet in force.")
        self.assertEqual(self.compare("2023-01-01", article="4A")[0]["decision"], "incomplete")
        self.assertNotEqual(self.compare("2023-01-01", article="3")[0]["decision"], "incomplete")
        whole = self.run_law("text", ACT, "--as-of", "20230101")[1]  # the whole chapter marks that article and no other
        self.assertEqual([line.partition(" — ")[0] for line in whole.splitlines() if "CHECK:" in line], ["### art-4A"])
        self.site[f"{mt.SITE}getpdf/v20221220"] = chapter(NEW, extra=(("p", "4A.* The lamp shall be white and shall be seen from a hundred metres in the dark."),), foot="*For the application of this article see article 9 of Act I of 2011.")
        self.assertIn("For the application of this article", " ".join(self.compare("2023-01-01", article="4A")[0]["gaps"]))

    def test_every_word_goes_to_its_place(self) -> None:
        text = self.run_law("text", ACT, "--as-of", "20230101")[1]
        self.assertIn(f"### art-2 — Article 2: Helmets [text of the act since 20221220]\n(1) {NEW}\n(2) The record shall have -\n(a) the name of the person; and\n(b) the day.\n", text)
        self.assertIn("> [legislation.mt note, not law] Amended by: XX.2022.2.", text)
        self.assertIn("### art-4A — Article 4A: Lamps [", text)
        self.assertIn("in the state in which it was given to him.\n", text)

    def test_the_wide_column_of_the_gazette_keeps_the_ends_of_its_lines(self) -> None:
        wide = read(CHANGE)[0]
        # A line that is cut into two pieces near its end, as wide gaps cut it.
        wide[0] = [p if not p.text.startswith("it shall be read") else pdfium.Piece("it shall be read as one with the Bicycle Hire Act, hereinafter the", p.x0, p.x1 - 60, p.y) for p in wide[0]]
        y = next(p.y for p in wide[0] if p.text.startswith("it shall be read"))
        wide[0].append(pdfium.Piece("principal Act.", 172 + 347 - 50, 172 + 347, y))
        with mock.patch.object(pdfium, "pieces", lambda body: (wide, "")):
            self.assertIn("hereinafter the principal Act. (2)", " ".join(mt.units_of(b"")[0][1].lines))

    def test_articles_that_were_repealed_together_and_one_that_is_missing(self) -> None:
        body = chapter(OLD, extra=(("p", "Articles 6 to 90, both inclusive, were repealed by Act XXI of 1993."), ("p", "91. The owner may ask for a deposit before he gives the bicycle to anybody."), ("p", "93. The deposit shall be given back on the day that the bicycle comes back.")))
        units = {u.key: u for u in mt.units_of(body)[0]}
        self.assertTrue(units["6"].gone and units["90"].gone)
        self.assertEqual(units["50"].changed_by[0].id, "mt/act/1993/21")
        self.assertFalse(units["91"].gone)
        self.assertIn("did not find article 92", units["92"].doubt)

    def test_names_of_acts_in_the_margin(self) -> None:
        self.assertEqual(mt.cited("Amended by: XVI. 2012.2; XLIX.1981.4; L.N. 338 of 2007; IX.2003.12."), ["act/2012/16", "act/1981/49", "ln/2007/338", "act/2003/9"])

    def test_what_failed(self) -> None:
        self.site[f"{mt.SITE}eli/cap/991/eng"] = b"<p>No legislation has been found with the given identifier</p>"
        self.stops(EXIT_NOT_FOUND, "text", "mt/cap/991")
        self.stops(EXIT_NOT_FOUND, "text", ACT, "--article", "77")
        self.stops(EXIT_USAGE, "text", "Cap. 990")
        self.stops(EXIT_USAGE, "text", ACT, "--as-of", "20270101")
        self.site[f"{mt.SITE}getpdf/v20221220"] = b"<html>busy</html>"
        self.stops(EXIT_UPSTREAM, "text", ACT, "--article", "2")
        self.site[f"{mt.SITE}getpdf/v20221220"] = pdf([["only a picture", 100, 180, 500.0]])
        self.stops(EXIT_UPSTREAM, "text", ACT, "--article", "2")
        self.site[PAGE] = b"<html>getpdf/ busy</html>"
        self.stops(EXIT_UPSTREAM, "text", ACT, "--article", "2")

    def test_search(self) -> None:
        rows = [("S.L. 990.01", "Bicycle Hire (Fees) Regulations", "eli/sl/990.1/eng/portalpdf"), ("Cap. 12", "Old Bicycle Act <i>Repealed by Act I of 2001</i>", "eli/cap/12/eng/portalpdf"), ("Cap. 990", "Bicycle Hire Act", "eli/cap/990/eng/portalpdf")]
        self.site[f"{mt.SITE}Legislations/LegislationPartial"] = json.dumps({"data": [{"ChapterText": a, "ChapterTitle": b, "URL": c} for a, b, c in rows]}).encode()
        found = self.search("bicycle")
        self.assertEqual([r["id"] for r in found], [ACT, "mt/sl/990.1", "mt/cap/12"])
        self.assertEqual(found[2]["vigencia_agotada"], "S")
        self.site[f"{mt.SITE}Legislations/LegislationPartial"] = b"<title>Error</title>"
        with self.assertRaises(SystemExit) as stop:
            self.search("bicycle")
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)

    def test_names_of_an_act(self) -> None:
        for said in (ACT, PAGE, f"{mt.SITE}eli/cap/990/20221220/eng", f"{mt.SITE}eli/cap/990", "Cap. 990, Laws of Malta", "Chapter 990 of the Laws of Malta"):
            self.assertEqual(recognise(said).id, ACT, said)
        self.assertIsNone(recognise("Cap. 486"))
        self.assertEqual(recognise(f"{mt.SITE}eli/sl/452.95/eng/portalpdf").id, "mt/sl/452.95")


class Pieces(unittest.TestCase):
    def test_a_word_in_spaced_letters_stays_whole(self) -> None:
        pages, problem = pdfium.pieces(made([(60, 700, "The organisation of owners"), (400, 700, "Note.")], ink="4 Tc "))
        self.assertEqual((problem, [p.text for p in pages[0]]), ("", ["The", "organisation", "of", "owners", "Note."]))
        self.assertAlmostEqual(pages[0][-1].x0, 400, delta=2)

    def test_a_file_that_is_no_pdf(self) -> None:
        self.assertIn("cannot be opened", pdfium.pieces(b"%PDF nothing")[1])


if __name__ == "__main__":
    unittest.main()
