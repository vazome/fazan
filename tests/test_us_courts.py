"""Offline tests for the US Supreme Court (us_courts, us_scotus, us_reports), on invented cases set as the Court sets its own."""
from __future__ import annotations

import json
import os
import struct
from unittest import mock

import httpx

from fazan import doubts, evidence, recheck, sources, us_lower, us_reports, us_scotus
from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase
from tests.us_print import Sheet, page, pdf

CITE = "Cite as: 570 U. S. 100 (2031)"
FRONT = [
    "KITE v. BALLOON WORKS", "certiorari to the united states court of appeals for", "the thirteenth circuit", "No. 30–101. Argued May 2, 2031—Decided June 9, 2031",
    "The Balloon Works sold kites without strings. ", "Held: A kite without a string is no kite at all. Pp. 101–102.",
    "Justice String delivered the opinion of the Court with respect to Part I, concluding that a kite", "without a string is defective.",
]
CASE = [
    page(100, "Syllabus", FRONT, size=9),
    page(101, "Opinion of the Court", [
        "\tAnna Example argued the cause for petitioner.", "\tJustice String delivered the opinion of the Court.", "\tWe granted certiorari to define what a kite is. The offi-",
        "cials filed a brief on the influence of the wind.^1 A kite that", "flies away is not lost while its owner holds the same",
    ], ["\t1 The first wind of the year is not at issue. It was filed", "too late in any event, as the parties concede in their", ], cite=CITE),
    page(102, "Wing, J., dissenting", [
        "string that he bought with it. The same string is enough.", "\tThe judgment is reversed.", "\tIt is so ordered.", "\tJustice Wing, with whom Justice Tail joins,* dissenting.",
        "\tA kite belongs to the wind and to nobody else.^1 The major-", "ity finds a string where there is none.",
    ], ["letters to the Clerk.", "\t*Justice Tail joins only Part I of this opinion.", "\t1 See any kite."]),
]


def volume(*cases: tuple[str, str, str], number: int = 570) -> bytes:
    items = "".join(
        f'<relatedItem type="constituent"><titleInfo><title>{name}, {number} U.S. {key.split("-")[2]} (2030)</title></titleInfo><extension><granuleClass>CASE</granuleClass><accessId>{key}</accessId>'
        f"<decisionDate>{day}</decisionDate></extension></relatedItem>" for key, name, day in cases
    )
    front = f'<relatedItem type="constituent"><extension><granuleClass>FRONTMATTER</granuleClass><accessId>USREPORTS-{number}-FrontMatter</accessId></extension></relatedItem>'
    return f'<mods xmlns="http://www.loc.gov/mods/v3">{front}{items}</mods>'.encode()


VOLUME = volume(("USREPORTS-570-7", "Rain v. Umbrella Co.", "2031-05-01"), ("USREPORTS-570-100", "Kite v. Balloon Works", "2030-01-01"), ("USREPORTS-570-140", "Hat v. Wind", "2031-06-10"), ("USREPORTS-570-140-2", "Cap v. Wind", "2031-06-10"), ("USREPORTS-570-300", "Coat v. Rain", "2031-06-10"))


def term(year: int, *rows: tuple[str, str, str, str, str]) -> str:
    lines = "".join(
        f"<tr><td>{n}</td><td>{day}</td><td>{docket}</td><td><a href='{link}' title=\"A holding by the editors.\">{name}</a></td><td>S</td><td><span>{cite}</span></td></tr>" for n, (day, docket, name, cite, link) in enumerate(rows, 1)
    )
    return f"<html><body><span> Term Year: {year}</span><table><tr><th>R-</th></tr>{lines}{lines}</table></body></html>"


TERMS = {
    "23": term(2023, ("6/28/24", "22-901", "Rope v. Knot", "601 U.S. 100", "/opinions/23pdf/601us1r01_aaaa.pdf"), ("6/29/24", "22-902", "Glue v. Tape", "601 U.S 150", "/opinions/23pdf/601us1r02_aaaa.pdf"), ("3/01/24", "141, Orig.", "Hill v. Dale", "601 U.S. 90", "/opinions/23pdf/601us1r03_aaaa.pdf")),
    "24": term(2024, ("1/10/25", "23-77", "Snow v. Shovel", "604/1", "/opinions/24pdf/23-77_abcd.pdf"), ("5/10/25", "141, Orig.", "Hill v. Dale", "604 U.S. 9", "/opinions/24pdf/604us1r09_aaaa.pdf")),
    "18": term(2018, ("6/20/19", "17-55", "Lamp v. Wick", "588 U.S. 20", "/opinions/preliminaryprint/588US1PP_final.pdf#page=2")),
}
ERROR = httpx.Response(200, text="<html><title>Error</title></html>", headers={"content-type": "text/html"})


class CourtCase(EsCase):
    def ask(self, *argv: str, files: dict[str, bytes] | None = None, volumes: dict[str, bytes] | None = None, answer: dict[str, httpx.Response] | None = None, found: str = "No items found for: x", year: int = 2024):
        volumes = {"570": VOLUME} if volumes is None else volumes

        def serve(request: httpx.Request) -> httpx.Response:
            host, path = request.url.host, request.url.path
            for part, special in (answer or {}).items():
                if part in str(request.url):
                    return special
            if host == "www.govinfo.gov" and path == "/error":
                return ERROR
            if host == "www.govinfo.gov" and path.startswith("/metadata/pkg/USREPORTS-"):
                body = volumes.get(path.split("-")[1].split("/")[0])
                return httpx.Response(200, content=body, headers={"content-type": "application/xml"}) if body else httpx.Response(302, headers={"location": "https://www.govinfo.gov/error"})
            if path.startswith("/opinions/slipopinion/"):
                return httpx.Response(200, text=TERMS.get(path[-2:]) or term(2000 + int(path[-2:]), (f"6/01/{int(path[-2:]) + 1}", "19-1", "Nobody v. None", "590 U.S. 1", "/opinions/19pdf/x.pdf")), headers={"content-type": "text/html; charset=utf-8"})
            if path == "/search.aspx":
                return httpx.Response(200, text=f"<html><body>{found}</body></html>", headers={"content-type": "text/html"})
            body = next((b for name, b in (files or {"USREPORTS-570-100.pdf": pdf(*CASE)}).items() if path.endswith(name)), None)
            return httpx.Response(200, content=body, headers={"content-type": "application/pdf"}) if body else httpx.Response(404, text="gone")

        with mock.patch("fazan._http.time.sleep"), mock.patch.object(us_scotus, "term_now", return_value=year), mock.patch.dict(os.environ, {us_lower.KEY: os.environ.get(us_lower.KEY, "") if os.environ.get(us_lower.KEY, "").startswith("kk-") else ""}):
            return self.run_cli(["us-courts", *argv], serve)

    def body(self) -> str:
        return evidence.read_source(next(self.out.glob("*.md")))[0]

    def checked(self, sentence: str) -> dict:
        answer = self.out.parent / "answer.md"
        answer.write_text(sentence.format(f"(out/{next(self.out.glob('*.md')).name})") + "\n")
        return evidence.verify(answer, {}, general=True)


class TestText(CourtCase):
    def test_a_case_is_read_by_citation_with_its_printed_day_and_what_nobody_knows(self) -> None:
        for asked in ("570 U.S. 100", "570 U. S. 100 (2031)", "Kite v. Balloon Works, 570 US 100, 101 (2031)", "USREPORTS-570-100", "https://www.govinfo.gov/link/usreports/570/100", "https://www.govinfo.gov/content/pkg/USREPORTS-570/pdf/USREPORTS-570-100.pdf"):
            with self.subTest(asked):
                code, rows, err = self.ask("text", asked)
                self.assertEqual((code, [r["format"] for r in rows]), (0, ["pdf", "markdown_from_pdf"]), err)
        r = rows[1]
        self.assertEqual((r["id"], r["kind"], r["official"], r["jurisdiction"], r["identity"], r["docket"]), ("570 U.S. 100", "judgment", True, "us", "confirmed", "30-101"))
        # The data of GovInfo says 1 January 2030, and its title the year of the term.
        self.assertEqual((r["decision_date"], r["version_or_as_of"], r["date_on_govinfo"], r["title"]), ("2031-06-09", "2031-06-09", "2030-01-01", "Kite v. Balloon Works"))
        self.assertIn("the case itself says 2031-06-09", err)
        self.assertIn("bound volume", r["print"])
        self.assertIn("reversed, vacated or overruled", r["later_history"])
        self.assertIn("reversed, vacated or overruled", err)
        body, record = evidence.read_source(next(self.out.glob("*.md")))
        self.assertIn("reversed, vacated or overruled", (self.out / record["file"]).read_text())
        self.assertEqual(recheck.fresh_command(record)[:3], ["law", "us-courts", "text"])

    def test_lost_letters_cut_words_footnotes_and_page_heads_do_not_stand_in_a_sentence(self) -> None:
        self.ask("text", "570 U.S. 100")
        body = self.body()
        self.assertIn("We granted certiorari to define what a kite is. The officials filed a brief on the influence of the wind.^1 A kite that flies away is not lost while its owner holds the same string that he bought with it.", body)
        self.assertIn("The majority finds a string", body)
        self.assertIn("[Footnote 1] The first wind of the year is not at issue. It was filed too late in any event, as the parties concede in their letters to the Clerk.", body)
        self.assertNotIn("Cite as", body)
        for quote, result in (
            ("A kite that flies away is not lost while its owner holds the same string that he bought with it", "passed"),
            ("A kite that flies away is lost while its owner holds the same string that he bought with it", "blocked"), ("We granted certiorari to defne what a kite is", "blocked"),
        ):
            told = self.checked(f'The Court held: "{quote}" [570 U.S. 100]{{}}.')
            self.assertEqual((told["result"], told["warnings"] if result == "passed" else []), (result, []), quote)

    def test_each_opinion_stands_under_its_author_and_other_words_than_the_courts_bring_a_warning(self) -> None:
        self.ask("text", "570 U.S. 100")
        self.assertEqual([x for x in self.body().splitlines() if x.startswith("## ")], [
            "## Syllabus and counsel (by the Reporter of Decisions, no part of the opinion)", "## Opinion of the Court — Justice String", "## Opinion of the Court — Justice String: footnotes",
            "## Dissent — Justice Wing", "## Dissent — Justice Wing: footnotes", "## Where each printed page begins",
        ])
        for sentence, warned in (
            ('The Court held: "A kite belongs to the wind and to nobody else" [570 U.S. 100]{}.', "Dissent — Justice Wing"),
            ('Justice Wing wrote in dissent: "A kite belongs to the wind and to nobody else" [570 U.S. 100]{}.', ""),
            ('The dissent was angry. The Court held: "A kite belongs to the wind and to nobody else" [570 U.S. 100]{}.', "Dissent"),
            ('The Court held: "A kite without a string is no kite at all" [570 U.S. 100]{}.', "Syllabus"),
            ('In its opinion the Court held: "A kite without a string is no kite at all" [570 U.S. 100]{}.', "Syllabus"),
            ('The syllabus says: "A kite without a string is no kite at all" [570 U.S. 100]{}.', ""),
            ('The Court held: "The first wind of the year is not at issue" [570 U.S. 100]{}.', ""),
        ):
            told = self.checked(sentence)
            self.assertEqual(told["result"], "passed", sentence)
            self.assertEqual(bool(told["warnings"]), bool(warned), sentence)
            self.assertIn(warned, " ".join(told["warnings"]))

    def test_a_page_inside_a_case_is_only_taken_when_the_case_prints_it(self) -> None:
        code, rows, err = self.ask("text", "570 U.S. 102")
        self.assertEqual((code, rows[1]["id"]), (0, "570 U.S. 100"))
        self.assertIn("begins last before it", err)
        for asked in ("570 U.S. 120", "570 U.S. 5", "570 U.S. 1200"):  # orders between two cases, before the first, after the last
            self.assertEqual(self.ask("text", asked)[:2], (EXIT_NOT_FOUND, []), asked)

    def test_two_cases_on_one_page_are_the_readers_choice(self) -> None:
        code, rows, err = self.ask("text", "570 U.S. 140")
        self.assertEqual((code, [r["title"] for r in rows]), (EXIT_USAGE, ["Hat v. Wind", "Cap v. Wind"]))
        code, rows, _ = self.ask("text", "USREPORTS-570-140-2", files={"USREPORTS-570-140-2.pdf": pdf(*CASE)})
        self.assertEqual((code, rows[1]["title"], rows[1]["identity"]), (0, "Cap v. Wind", "unconfirmed"))  # it prints 570 U.S. 100

    def test_nothing_there_and_a_fault_of_the_site_are_told_apart(self) -> None:
        self.assertEqual(self.ask("text", "999 U.S. 1")[:2], (EXIT_NOT_FOUND, []))
        broken = httpx.Response(200, text="<html>down</html>", headers={"content-type": "text/html"})
        for how in ({"/metadata/": httpx.Response(500)}, {"/metadata/": broken}, {"/metadata/": httpx.Response(200, content=b"<mods xmlns='http://www.loc.gov/mods/v3'/>")}, {".pdf": httpx.Response(404)}, {".pdf": ERROR}):
            self.assertEqual(self.ask("text", "570 U.S. 100", answer=how)[:2], (EXIT_UPSTREAM, []), how)
        for how in ({"slipopinion": httpx.Response(503)}, {"slipopinion/23": broken}, {"slipopinion/23": httpx.Response(200, text="<html>United States Reports, all volumes</html>")}):
            self.assertEqual(self.ask("text", "22-901", answer=how)[:2], (EXIT_UPSTREAM, []), how)
        for asked in ("banana", "22 F.3d 100", "https://www.supremecourt.gov/about", "2024 WL 1"):
            self.assertEqual(self.ask("text", asked)[0], EXIT_USAGE, asked)

    def test_a_docket_number_with_two_decisions_is_listed(self) -> None:
        code, rows, _ = self.ask("text", "141 Orig")
        self.assertEqual((code, [r["id"] for r in rows]), (EXIT_USAGE, ["601 U.S. 90", "604 U.S. 9"]))
        code, _, err = self.ask("text", "22-999")
        self.assertEqual(code, EXIT_NOT_FOUND)
        self.assertIn("does not show that there is none", err)
        self.assertEqual(self.ask("text", "14-556")[0], EXIT_NOT_FOUND)
        self.assertEqual(self.requests, [])  # no list is that old
        self.assertEqual(self.ask("text", "2-901")[0], EXIT_USAGE)

    def test_a_list_that_holds_another_term_is_a_fault_and_not_an_empty_answer(self) -> None:
        # The page is headed 2023 and has the cases of 2024.
        wrong = httpx.Response(200, text=TERMS["24"].replace("Term Year: 2024", "Term Year: 2023"), headers={"content-type": "text/html"})
        code, rows, err = self.ask("text", "22-999", answer={"slipopinion/23": wrong})
        self.assertEqual((code, rows), (EXIT_UPSTREAM, []))
        self.assertIn("another term", err)
        right = httpx.Response(200, text=TERMS["23"], headers={"content-type": "text/html"})
        code, rows, err = self.ask("text", "22-902", answer={"slipopinion/23?list=1": right, "slipopinion/23": wrong, "601us1r02": httpx.Response(200, content=pdf(*CASE), headers={"content-type": "application/pdf"})})
        self.assertEqual((code, rows[1]["title"]), (0, "Glue v. Tape"), err)

    def test_the_kind_of_print_is_told(self) -> None:
        cover = Sheet().at(240, 625, 11, "PRELIMINARY PRINT").at(200, 500, 9, "Rope v. Knot")
        printed = [page(100, "Syllabus", [*FRONT[:3], "No. 22–901. Argued May 2, 2024—Decided June 28, 2024"], size=9), *[page(n, label, ["\tJustice String delivered the opinion of the Court.", "\tA rope is defined by its knot and by nothing else.", "\tIt is so ordered."], cite="Cite as: 601 U. S. 100 (2024)", mark=True) for n, label in ((101, "Opinion of the Court"),)]]
        for asked in ("601 U.S. 100", "22-901", "No. 22–901"):
            code, rows, err = self.ask("text", asked, files={"601us1r01_aaaa.pdf": pdf(cover, *printed)})
            self.assertEqual((code, rows[1]["id"], rows[1]["identity"], rows[1]["decision_date"]), (0, "601 U.S. 100", "confirmed", "2024-06-28"), err)
            self.assertIn("preliminary print", rows[1]["print"])
        body = self.body()
        self.assertIn("A rope is defined by its knot and by nothing else.", body)
        self.assertNotIn("Pending", body)
        slip = [
            Sheet().at(160, 669, 9, "(Slip Opinion) OCTOBER TERM, 2024 1").at(288, 645, 9, "Syllabus").at(160, 600, 9, "No. 23–77. Argued May 2, 2024—Decided January 10, 2025").at(160, 589, 9, "Held: Snow is snow."),
            Sheet().at(160, 669, 9, "Cite as: 604 U. S. ____ (2025) 1").at(263, 645, 9, "Opinion of the Court").at(157, 620, 14, "SUPREME COURT OF THE UNITED STATES").at(170, 590, 11, "JUSTICE STRING delivered the opinion of the Court.").at(170, 577, 11, "Snow is not rain.").at(160, 564, 11, "It never was rain."),
            Sheet().at(160, 669, 9, "Cite as: 604 U. S. ____ (2025) 1").at(263, 645, 9, "WING, J., concurring").at(157, 620, 14, "SUPREME COURT OF THE UNITED STATES").at(170, 590, 11, "JUSTICE WING, concurring.").at(170, 577, 11, "Rain is not snow."),
        ]
        code, rows, err = self.ask("text", "23-77", files={"23-77_abcd.pdf": pdf(*slip)})
        self.assertEqual((code, rows[1]["id"], rows[1]["identity"], rows[1]["decision_date"]), (0, "23-77", "confirmed", "2025-01-10"), err)
        self.assertIn("slip opinion", rows[1]["print"])
        self.assertIn("## Concurrence — JUSTICE WING\n\nSUPREME COURT OF THE UNITED STATES", self.body())  # its title is no part of the opinion before it

    def test_an_unsigned_opinion_has_its_title_at_its_own_head(self) -> None:
        note = Sheet().at(240, 625, 11, "Reporter’s Note").at(160, 600, 9, "The attached opinion has been revised.")
        opinion = page(1, "Per Curiam", ["CASES ADJUDGED", "IN THE", "SUPREME COURT OF THE UNITED STATES", "AT", "OCTOBER TERM, 2024", "SNOW v. SHOVEL", "on petition for writ of certiorari to the united states court", "No. 23–77. Decided January 10, 2025", "\tPer Curiam.", "\tSnow was sued. A court below Decided May 1, 2020, that snow is rain."], cite="Cite as: 604 U. S. 1 (2025)")
        code, rows, err = self.ask("text", "23-77", files={"23-77_abcd.pdf": pdf(note, opinion)})
        self.assertEqual((code, rows[1]["decision_date"], rows[1]["docket"]), (0, "2025-01-10", "23-77"), err)

    def test_a_case_inside_a_larger_file_is_cut_out(self) -> None:
        def case(first: int, words: str) -> list[Sheet]:
            return [
                Sheet().at(160, 665, 9, f"OCTOBER TERM, 2018 {first}").at(280, 641, 9, "Syllabus").at(160, 600, 9, "No. 17–55. Argued May 2, 2019—Decided June 20, 2019"),
                page(first + 1, "Opinion of the Court", ["\tJustice String delivered the opinion of the Court.", f"\t{words}"], cite=f"Cite as: 588 U. S. {first} (2019)"),
            ]
        code, rows, err = self.ask("text", "588 U.S. 20", files={"588US1PP_final.pdf": pdf(Sheet().at(240, 625, 11, "PRELIMINARY PRINT"), *case(20, "A lamp needs a wick."), *case(22, "A wick needs no lamp."))})
        self.assertEqual((code, rows[1]["identity"], rows[1]["citation_url"][-7:]), (0, "confirmed", "#page=2"), err)
        self.assertIn("A lamp needs a wick", self.body())
        self.assertNotIn("A wick needs no lamp", self.body())

    def test_text_that_cannot_be_trusted_is_not_saved(self) -> None:
        # Nothing in the file shows the ligature: the text says "defne", and only the PDF is kept.
        code, rows, err = self.ask("text", "570 U.S. 100", files={"USREPORTS-570-100.pdf": pdf(*CASE, named=False)})
        self.assertEqual((code, [r["format"] for r in rows]), (0, ["pdf"]), err)
        self.assertIn("LETTERS MISSING", err)
        # A glyph called "fi" that is no wider than an "f" is not proved: the letter stays open, so that no quotation with it passes.
        self.ask("text", "570 U.S. 100", files={"USREPORTS-570-100.pdf": pdf(*CASE, narrow=True)})
        self.assertIn("de\ufffdne", self.body())
        code, rows, err = self.ask("text", "570 U.S. 100", files={"USREPORTS-570-100.pdf": pdf(*CASE, creator="ABBYY FineReader PDF 15")})
        self.assertTrue(rows[1]["machine_read"])
        self.assertIn("read by a machine", " ".join(self.checked('The Court held: "A kite that flies away is not lost" [570 U.S. 100]{}.')["warnings"]))


class TestReading(CourtCase):
    def read(self, *sheets: Sheet, name: str = "") -> us_reports.Reading:
        return us_reports.read(us_reports.pages_of(pdf(*sheets)), name)

    def test_a_page_where_the_speaker_changes_unseen_is_marked(self) -> None:
        opening = ["\tJustice String and Justice Knot announced the judgment of the Court and delivered the", "opinion of the Court with respect to Part I, and an opinion with respect to Part II."]
        read = self.read(
            page(100, "Syllabus", FRONT, size=9), page(101, "Opinion of the Court", [*opening, "\tA kite is a kite, and that much is common ground."]),
            page(102, "Opinion of String and Knot, JJ.", ["\tThe wind may own it for a while."]), page(103, "Opinion of String and Knot, JJ.", ["\tNobody can own the wind itself."]),
            page(104, "Opinion of the Court", ["\tThe case is sent back."]), page(105, "Opinion of the Court", ["\tIt is so ordered."]),
        )
        self.assertEqual([(s.part.kind, s.paragraphs[-1][:20]) for s in read.sections[1:]], [
            ("court", "A kite is a kite, an"), ("mixed", "The wind may own it "), ("plurality", "Nobody can own the w"), ("mixed", "The case is sent bac"), ("court", "It is so ordered."),
        ])
        text = read.text
        for words, warned in (("The wind may own it for a while.", True), ("Nobody can own the wind itself.", True), ("It is so ordered.", False)):
            line = text.splitlines().index(words)
            self.assertEqual(bool(doubts.of_speaker(text, [line], words, f'The Court held: "{words}"')), warned, words)
        line = text.splitlines().index("Nobody can own the wind itself.")
        self.assertEqual(doubts.of_speaker(text, [line], "Nobody can own the wind itself.", 'The plurality said: "Nobody can own the wind itself."'), "")

    def test_a_page_without_a_head_is_nobodys(self) -> None:
        bare = Sheet().at(160, 619, 11, "Words that stand on a page without a head.")
        read = self.read(CASE[0], CASE[1], bare, page(103, "Wing, J., dissenting", ["\tA kite belongs to the wind."]))
        self.assertEqual([s.part.kind for s in read.sections], ["syllabus", "court", "unknown", "mixed"])
        read = self.read(CASE[0], CASE[1], bare, page(103, "Opinion of the Court", ["\tIt is so ordered."]))  # the same opinion before and after
        self.assertEqual([s.part.kind for s in read.sections], ["syllabus", "court"])
        old = self.read(Sheet().at(160, 665, 9, "FEBRUARY, 1803. 137").at(160, 619, 11, "Mr. Example, for the plaintiff, said that a kite is a kite."))
        self.assertEqual([s.part.kind for s in old.sections], ["unknown"])
        self.assertIn("could not be told apart", old.problems[0])
        self.assertIn("Speaker not told", doubts.of_speaker(old.text, [2], "a kite is a kite", 'The Court held: "a kite is a kite"'))

    def test_another_case_on_the_same_page_is_not_this_one(self) -> None:
        first = page(100, "Syllabus", ["and so the umbrella was returned to the owner of the hat by the court.", "\tAffirmed.", "KITE v. BALLOON WORKS.", "No. 9. Argued May 2, 1888. — Decided June 9, 1888.", "A kite needs a string."])
        last = page(102, "Opinion of the Court", ["\tIt is so ordered.", "HAT COMPANY", "v. WIND.".rjust(8), "HAT COMPANY v. WIND.", "A hat needs no string."])
        read = self.read(first, CASE[1], last, name="Kite v. Balloon Works")
        self.assertEqual([s.part.kind for s in read.sections], ["beside", "syllabus", "court", "beside"])
        self.assertIn("umbrella", read.sections[0].paragraphs[0])
        self.assertIn("A hat needs no string", " ".join(read.sections[-1].paragraphs))

    def test_openings_and_page_heads(self) -> None:
        for text, kind, by in (
            ("Mr. Justice Kite, after stating the case, delivered the opinion of the court.", "court", "Mr. Justice Kite"), ("Per Curiam.", "curiam", ""), ("Mr. Justice Wing dissenting.", "dissent", "Mr. Justice Wing"),
            ("Justice Kite announced the judgment of the Court and delivered an opinion, in which Justice Tail joins.", "plurality", "Justice Kite"),
            ("Justice Wing, with whom The Chief Justice and Justice Tail join as to Part I, concurring in part and dissenting in part.", "partly", "Justice Wing"), ("Chief Justice Kite, concurring in the judgment.", "judgment", "Chief Justice Kite"),
            ("Justi ce Wing, concurring.", "concurrence", "Justice Wing"), ("Statement of Justice Wing respecting the denial of certiorari.", "statement", "Justice Wing"), ("Justice Wing, Circuit Justice.", "chambers", "Justice Wing"),
        ):
            part = us_reports._opens(text)
            self.assertEqual((part and part.kind, part and part.by), (kind, by), text)
        for text in ("Justice Wing, dissenting, says that a kite is free.", "Justice Wing would deny the application.", "As Justice Wing said, dissenting.", "The dissent is wrong."):
            self.assertIsNone(us_reports._opens(text), text)
        for text, kind in (
            ("Opinion of the Court. 347 U. S.", "court"), ("436 Opinion of Kite, J.", "separate"), ("Dissenting Opinion: Wing, J.", "dissent"), ("t Dissenting Opinion: Wing, J.", "dissent"), ("Kite, C. J., concurring in judgment", "judgment"), ("Argument for Appellant.", "argument"),
            ("Appendix A to opinion of the Court", "court"), ("Statement of Wing, J.", "statement"), ("KITE, J., concurring in part and dissenting in part", "partly"), ("Syllabus", "syllabus"), ("Per Curiam", "curiam"),
        ):
            part = us_reports._label(text)
            self.assertEqual(part and part.kind, kind, text)
        for text in ("See ante, at 5 (Kite, J., dissenting)", "KITE v. BALLOON WORKS", "The Court held a hearing", "OCTOBER TERM, 2031"):
            self.assertIsNone(us_reports._label(text), text)

    def test_words_cut_at_a_line_end(self) -> None:
        join = us_reports._Joiner(["it was close to the same thing and the same-sex pair of a kind", "one purpose and some less kites of the back-door kind placed"]).paragraph
        for lines, whole in (
            (["the same-", "sex pair"], "the same-sex pair"), (["on pur-", "pose"], "on purpose"), (["a purpose-", "less kite"], "a purposeless kite"), (["the back-", "door"], "the back-door"), (["self-", "help"], "self-help"),
            (["re-", "placed"], "replaced"), (["Anglo-", "American"], "Anglo-American"), (["alterna\xad", "tive"], "alternative"), (["the end—", "it came"], "the end—it came"), (["face-to-", "kind"], "face-to-kind"),
        ):
            self.assertEqual(join(["x x " + lines[0], lines[1]])[4:], whole)

    def test_the_names_of_the_glyphs_are_read_from_the_font_itself(self) -> None:
        def index(*items: bytes) -> bytes:
            at, offsets = 1, [1]
            for x in items:
                at += len(x)
                offsets.append(at)
            return struct.pack(">HB", len(items), 1) + bytes(offsets) + b"".join(items) if items else b"\0\0"

        def number(n: int) -> bytes:
            return b"\x1c" + struct.pack(">h", n)

        for form in (0, 1):
            def font(charset: int, encoding: int, drawings: int) -> tuple[bytes, list[int]]:
                top = number(charset) + b"\x0f" + number(encoding) + b"\x10" + number(drawings) + b"\x11"
                out = b"\x01\x00\x04\x01" + index(b"Kite") + index(top) + index(b"kitemark") + index()
                places = [len(out)]
                out += bytes([form]) + (struct.pack(">HHH", 109, 8, 391) if form == 0 else struct.pack(">HBHBHB", 109, 0, 8, 0, 391, 0))  # fi, quoteright, kitemark
                places.append(len(out))
                out += b"\x00\x03" + bytes([0xAE, 146, 7]) if form == 0 else b"\x01\x03" + bytes([0xAE, 0, 146, 0, 7, 0])
                places.append(len(out))
                return out + index(b"\x0e", b"\x0e", b"\x0e", b"\x0e"), places
            _, places = font(1, 1, 1)
            self.assertEqual(us_reports._built_in(font(*places)[0]), {0xAE: "fi", 146: "quoteright", 7: "kitemark"}, form)


class TestSearch(CourtCase):
    def test_names_come_first_and_the_words_of_the_site_after(self) -> None:
        found = "3 items found. Page: 1 of 1 <fieldset><a href='https://www.supremecourt.gov/about.aspx'>x</a></fieldset>" + "".join(
            f"<fieldset><a href='https://www.supremecourt.gov/opinions/{x}'>x</a></fieldset>" for x in ("23pdf/601us1r02_aaaa.pdf", "23pdf/22-901_slip.pdf", "23pdf/601us1r01_aaaa.pdf"))
        code, rows, err = self.ask("search", "Rope v. Knot", found=found)
        self.assertEqual((code, [r["id"] for r in rows]), (0, ["601 U.S. 100", "601 U.S. 150", "22-901_slip.pdf"]), err)
        self.assertEqual((rows[0]["decision_date"], rows[0]["fetch"]), ("2024-06-28", 'fazan law us-courts text "601 U.S. 100"'))
        self.assertIn("no complete list", err)
        self.assertIn("reversed, vacated or overruled", err)

    def test_nothing_found_and_no_answer_differ(self) -> None:
        code, _, err = self.ask("search", "submarine")
        self.assertEqual(code, EXIT_NOT_FOUND)
        self.assertIn("does not show that there is none", err)
        self.assertEqual(self.ask("search", "submarine", found="Service down")[0], EXIT_UPSTREAM)
        self.assertEqual(self.ask("search", "submarine", answer={"search.aspx": httpx.Response(500)})[0], EXIT_UPSTREAM)
        for argv in (["x", "--limit", "0"], ["x", "--limit", "900"], ["the"]):
            self.assertEqual((self.ask("search", *argv)[0], self.requests), (EXIT_USAGE, []), argv)

    def test_numbers_and_addresses_lead_to_the_command(self) -> None:
        for number in ("570 U.S. 100", "570 U. S. 100 (2031)", "https://www.govinfo.gov/link/usreports/570/100", "https://www.govinfo.gov/content/pkg/USREPORTS-570/pdf/USREPORTS-570-100.pdf", "https://www.supremecourt.gov/opinions/23pdf/601us1r01_aaaa.pdf"):
            self.assertIn("fazan law us-courts text", sources.find(number)[0]["use"], number)
        self.assertIn("us-courts", sources.find("US Supreme Court")[0]["use"])


STAMP = "Case: 31-4567 Document: 59 Filed: 06/09/2031 Pages: 3"


def leaf(number: int, *lines: str, stamp: str = STAMP, size: float = 12, notes: tuple[str, ...] = ()) -> Sheet:
    """A page of a court of appeals: the stamp of the clerk, the head with the number, the lines."""
    sheet = Sheet().at(116, 755, 12, stamp).at(144, 700, size, f"No. 31-4567 {number}")
    y = 660.0
    for line in lines:
        sheet.at(162 if line.startswith("\t") else 144, y, size, line.strip("\t"))
        y -= 15
    for line in notes:
        sheet.at(144, y - 10, 9, line)
        y -= 11
    return sheet


OPENING = ("In the United States Court of Appeals", "KITE,", "v.", "BALLOON WORKS.", "ARGUED MAY 2, 2031 — DECIDED JUNE 9, 2031", "\tBefore STRING, KNOT, and WING, Circuit Judges.")
MAJORITY = ("\tSTRING, Circuit Judge. Kite bought a string from the Balloon Works, and it broke on the first windy day of the", "year. The district court found for the Balloon Works. We think that a string which breaks is no string at", "all, and so we reverse.^1 The case goes back to the district court for a new trial on the question of the")
APPEAL = [
    leaf(1, *OPENING), leaf(2, *MAJORITY, notes=("1 Nobody asks us about the colour of the kite.",)),
    leaf(3, "damages that Kite asks for.", "REVERSED AND REMANDED.", "\tWING, Circuit Judge, with whom Judge TAIL joins, dissenting. A string that breaks was still a string on the", "day when it was sold, and nobody promised more than that."),
]
CLERK = "Filed opinion of the court by Judge String. REVERSED. Judge Wing dissenting."


def package(key: str, *papers: tuple[str, str, str], title: str = "Kite v. Balloon Works", court: str = "United States Court of Appeals for the Seventh Circuit") -> bytes:
    items = "".join(
        f'<relatedItem type="constituent"><titleInfo><title>{title}</title><subTitle>{entry}</subTitle></titleInfo><extension><courtName>{court}</courtName><accessId>{key}-{n}</accessId><dateIssued>{day}</dateIssued><docketText>{entry}</docketText></extension></relatedItem>'
        for n, day, entry in papers
    )
    return f'<mods xmlns="http://www.loc.gov/mods/v3">{items}</mods>'.encode()


class LowerCase(CourtCase):
    ONE = package("USCOURTS-ca7-31-04567", ("0", "2031-06-09", CLERK))

    def low(self, *argv: str, mods: bytes | None = None, sheets: list[Sheet] | None = None, hits: httpx.Response | None = None, key: str = ""):
        def serve(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if request.url.host == "api.govinfo.gov":
                self.asked = request
                return hits or httpx.Response(500)
            if url == "https://www.govinfo.gov/error":
                return ERROR
            if "/metadata/pkg/USCOURTS-" in url and mods is not None:
                return httpx.Response(200, content=mods, headers={"content-type": "application/xml"})
            if url.endswith(".pdf") and sheets is not None:
                return httpx.Response(200, content=pdf(*sheets), headers={"content-type": "application/pdf"})
            return httpx.Response(302, headers={"location": "https://www.govinfo.gov/error"})

        with mock.patch.dict(os.environ, {us_lower.KEY: key}):
            return self.run_cli(["us-courts", *argv], serve)


class TestLowerCourts(LowerCase):
    def test_only_the_stamp_of_the_clerk_is_taken_for_one(self) -> None:
        """A line of the opinion that a stamp swallows is lost without a word."""
        for line in (
            STAMP, "Case 5:31-cv-08861-BLF Document 74 Filed 06/09/31 Page 1 of 1", "USCA4 Appeal: 31-1234 Doc: 34 Filed: 06/09/2031 Pg: 1 of 20", "Case 31-1234, Document 123-1, 06/09/2031, 2834123, Page1 of 20",
            "USCA Case #31-1234 Document #1850000 Filed: 06/09/2031 Page 1 of 20", "USCA11 Case: 31-12345 Date Filed: 06/09/2031 Page: 1 of 9", "Appellate Case: 31-1234 Document: 010110 Date Filed: 06/09/2031 Page: 1",
            "Case: 31-12345, 06/09/2031, ID: 11223344, DktEntry: 45-1, Page 1 of 20", "Case: 31-12345 Document: 00515 Page: 1 Date Filed: 06/09/2031", "Case 5:31-cv-00012-ABC-DEF Doc #: 12 Filed: 06/09/31 1 of 9. PageID #: 1234", "PageID.123",
        ):
            self.assertTrue(us_lower._STAMP.match(line), line)
        for line in (
            "appeal was timely filed on May 3, 2031, and the kite", "Appeal was filed on 3 May 2031.", "case filed by the owner of the kite", "Case No. 31-4567 was filed in May", "document filed under seal shows",
            "Document 74, filed on June 9, tells of the wind", "case, the document 12 days later", "Case 31-4567, which the owner filed 3 days late,",
        ):
            self.assertFalse(us_lower._STAMP.match(line), line)

    def test_a_court_and_a_docket_number_find_one_paper(self) -> None:
        for asked in ("ca7 31-4567", "7th Cir. No. 31-4567", "CA7 31-04567", "USCOURTS-ca7-31-04567", "USCOURTS-CA7-31-04567-0", "https://www.govinfo.gov/content/pkg/USCOURTS-ca7-31-04567/pdf/USCOURTS-ca7-31-04567-0.pdf", "https://www.govinfo.gov/app/details/USCOURTS-ca7-31-04567/USCOURTS-ca7-31-04567-0"):
            with self.subTest(asked):
                code, rows, err = self.low("text", asked, mods=self.ONE, sheets=APPEAL)
                self.assertEqual((code, [r["format"] for r in rows]), (0, ["pdf", "markdown_from_pdf"]), err)
                self.assertTrue(self.requests[0].url.path.endswith("/USCOURTS-ca7-31-04567/mods.xml"))
        r = rows[1]
        self.assertEqual((r["id"], r["docket"], r["identity"], r["decision_date"], r["kind"], r["official"]), ("USCOURTS-ca7-31-04567-0", "31-4567", "confirmed", "2031-06-09", "judgment", True))
        self.assertIn("reversed, vacated or overruled", r["later_history"])
        self.assertIn("reversed, vacated or overruled", err)
        self.assertIn("note of the clerk", r["docket_entry"])

    def test_the_names_of_courts(self) -> None:
        for name, code in (
            ("N.D. Cal.", "cand"), ("S.D.N.Y.", "nysd"), ("D.D.C.", "dcd"), ("D. Mass.", "mad"), ("D.N.D.", "ndd"), ("W.D. Wash.", "wawd"), ("D.C. Cir.", "caDC"), ("cadc", "caDC"), ("Fed. Cir.", "ca13"), ("2d Cir.", "ca2"), ("11th Cir.", "ca11"), ("Fed. Cl.", "cofc"),
            ("canb", "canb"), ("NYED", "nyed"), ("D. Cal.", ""), ("ca12", ""), ("cad", ""), ("Tax Court", ""), ("N.Y.", ""),
        ):
            self.assertEqual(us_lower.court_code(name), code, name)
        self.assertEqual(len(us_lower._DISTRICTS), 94)
        self.assertLess(set(us_lower.MISSING), us_lower._DISTRICTS)
        for asked, number in (
            ("N.D. Cal. 5:31-cv-08861-BLF", "USCOURTS-cand-5_31-cv-08861"), ("cand 5:31-cv-861", "USCOURTS-cand-5_31-cv-00861"), ("Fed. Cl. No. 31-877C", "USCOURTS-cofc-1_31-cv-00877"), ("Fed. Cl. 31-12V", "USCOURTS-cofc-1_31-vv-00012"),
            ("D.C. Cir. 31-5331", "USCOURTS-caDC-31-05331"), ("Fed. Cir. 2031-1194", "USCOURTS-ca13-31-01194"), ("2d Cir. 31-3270-cv", "USCOURTS-ca2-31-03270"), ("jpml 1:31-f-02942", "USCOURTS-jpml-1_31-F-02942"),
        ):
            self.assertEqual(us_lower.asked_for(asked), (number, ""), asked)
        for asked in ("31-4567", "Tax Court 31-4567", "570 U.S. 100"):
            self.assertIsNone(us_lower.asked_for(asked), asked)

    def test_a_number_that_cannot_be_right_is_not_asked_for(self) -> None:
        for asked, told in (("N.D. Cal. 31-cv-08861", "lacks the office"), ("ca7 1:31-cv-08861", "no docket number of this court"), ("123 F.3d 45", "private reporter"), ("2031 WL 123456", "private reporter"), ("ca12 31-4567", "not a number this command knows")):
            code, _, err = self.low("text", asked)
            self.assertEqual((code, self.requests), (EXIT_USAGE, []), asked)
            self.assertIn(told, err)

    def test_nothing_there_is_no_proof_and_a_fault_is_no_answer(self) -> None:
        code, rows, err = self.low("text", "ca7 31-4567")
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        for told in ("does not show that there is none", "S.D.N.Y.", "C.D. Cal.", "Tax Court"):
            self.assertIn(told, err)
        self.assertIn("nothing from this court (S.D.N.Y.)", self.low("text", "S.D.N.Y. 1:31-cv-00001")[2])
        self.assertIn("stop in 2019", self.low("text", "M.D. Ala. 1:31-cv-00001")[2])
        self.assertEqual(self.low("text", "ca7 31-4567", mods=b"<html>down</html>")[0], EXIT_UPSTREAM)
        self.assertEqual(self.low("text", "ca7 31-4567", mods=package("x"))[0], EXIT_UPSTREAM)
        self.assertEqual(self.low("text", "ca7 31-4567", mods=self.ONE)[0], EXIT_UPSTREAM)  # the paper it names is not there
        self.assertEqual(self.low("text", "USCOURTS-ca7-31-04567-9", mods=self.ONE, sheets=APPEAL)[0], EXIT_NOT_FOUND)

    def test_many_papers_of_one_docket_are_listed_and_never_chosen(self) -> None:
        many = package("USCOURTS-ca7-31-04567", ("0", "2031-06-09", CLERK), ("1", "2031-09-01", "AMENDED OPINION filed, superseding the opinion of 6/9/31."))
        code, rows, err = self.low("text", "ca7 31-4567", mods=many, sheets=APPEAL)
        self.assertEqual((code, [r["id"][-2:] for r in rows], [r["decision_date"] for r in rows]), (EXIT_USAGE, ["-0", "-1"], ["2031-06-09", "2031-09-01"]))
        self.assertEqual(list(self.out.glob("*")) if self.out.exists() else [], [])
        code, rows, err = self.low("text", "USCOURTS-ca7-31-04567-0", mods=many, sheets=APPEAL)
        self.assertEqual(code, 0)
        self.assertIn("1 more of the same day or later", err)
        self.assertIn("AMENDED OPINION", rows[1]["doubts"])

    def test_each_opinion_has_its_judge_and_a_dissent_is_not_the_court(self) -> None:
        self.low("text", "ca7 31-4567", mods=self.ONE, sheets=APPEAL)
        body = self.body()
        self.assertEqual([x for x in body.splitlines() if x.startswith("## ")][:4], [
            "## Title, counsel and summary printed before the opinion (not the Court)", "## Opinion of the Court — STRING, Circuit Judge", "## Opinion of the Court — STRING, Circuit Judge: footnotes", "## Dissent — WING, Circuit Judge",
        ])
        self.assertIn("for a new trial on the question of the damages that Kite asks for.", body)  # over the turn of the page, its stamp, head and footnote
        self.assertNotIn("Document: 59", body)
        for words, result, warned in (
            ("We think that a string which breaks is no string at all", "passed", False), ("A string that breaks was still a string on the day when it was sold", "passed", True), ("We think that a string which breaks is a string", "blocked", False),
        ):
            told = self.checked(f'The court held: "{words}" [No. 31-4567]{{}}.')
            self.assertEqual((told["result"], bool(told["warnings"]) if result == "passed" else warned), (result, warned), words)

    def test_a_dissent_that_cannot_be_placed_takes_the_whole_paper_from_the_court(self) -> None:
        hidden = [*APPEAL[:2], leaf(3, "damages that Kite asks for.", "Judge Wing does not agree.", "A string that breaks was still a string. I respectfully dissent.")]
        for sheets, clerk in ((hidden, "Opinion filed."), ([*APPEAL[:2], leaf(3, "damages that Kite asks for.")], CLERK)):
            code, rows, err = self.low("text", "ca7 31-4567", mods=package("USCOURTS-ca7-31-04567", ("0", "2031-06-09", clerk)), sheets=sheets)
            self.assertIn("the place where it begins could not be told", err)
            self.assertNotIn("## Opinion of the Court", self.body())
            told = self.checked('The court held: "We think that a string which breaks is no string at all" [No. 31-4567]{}.')
            self.assertIn("Speaker not told", " ".join(told["warnings"]))

    def test_lines_that_open_an_opinion(self) -> None:
        for text, kind, by in (
            ("STRING, Circuit Judge:", "court", "STRING, Circuit Judge"), ("String, Circuit Judge: The case is short.", "court", "String, Circuit Judge"), ("PER CURIAM.", "curiam", ""), ("JOHN M. STRING, JR., Senior Circuit Judge.", "court", "JOHN M. STRING, JR., Senior Circuit Judge"),
            ("Anna S. String, Circuit Judge, joined by Knot, Chief Judge, and Tail, Circuit Judges:", "court", "Anna S. String, Circuit Judge"), ("WING, J., concurring in part and dissenting in part.", "partly", "WING, J."),
            ("WING, Circuit Judge, joined by E. Grady TAIL, Circuit Judge, dissenting:", "dissent", "WING, Circuit Judge"), ("WING, Circuit Judge (Dissenting).", "dissent", "WING, Circuit Judge"), ("WING, Circuit Judge, concurring in the judgment:", "judgment", "WING, Circuit Judge"),
            ("WING, Circuit Judge, dissenting-in-part.", "dissent", "WING, Circuit Judge"),
        ):
            part = us_lower.opens(text)
            self.assertEqual((part and part.kind, part and part.by), (kind, by), text)
        for text in (
            "Before STRING, KNOT, and WING, Circuit Judges.", "String and Knot, Circuit Judges.", "District Judge.", "STRING, J., delivered the opinion of the court, in which KNOT, J., joined.", "See Kite, 5 F.3d at 7 (WING, J., dissenting).",
            "Anna Gonzalez String, District Judge, Presiding", "The dissent is wrong.", "Judge Wing, dissenting, says that a kite is free.",
        ):
            self.assertIsNone(us_lower.opens(text), text)

    def test_numbers_in_the_margin_are_no_part_of_the_sentence(self) -> None:
        sheet = Sheet().at(106, 770, 12, "Case 5:31-cv-08861-BLF Document 74 Filed 06/09/31 Page 1 of 1")
        words = ["UNITED STATES DISTRICT COURT", "NORTHERN DISTRICT OF CALIFORNIA", "", *["Kite asks for an order against the Balloon Works, and the court"] * 1, "grants it in 28 days from now."] + [""] * 22 + ["IT IS SO ORDERED."]
        for n, line in enumerate(words, 1):
            sheet.at(74 if n < 10 else 68, 720 - 24 * n, 12, str(n))
            if line:
                sheet.at(108, 720 - 24 * n, 12, line)
        mods = package("USCOURTS-cand-5_31-cv-08861", ("0", "2031-06-09", "ORDER GRANTING MOTION. (Filed on 6/9/2031)"), court="United States District Court Northern District of California")
        code, rows, err = self.low("text", "N.D. Cal. 5:31-cv-08861", mods=mods, sheets=[sheet])
        self.assertEqual((code, rows[1]["identity"], rows[1]["decision_date"], rows[1]["docket"]), (0, "confirmed", "2031-06-09", "5:31-cv-08861"), err)
        self.assertIn("against the Balloon Works, and the court grants it in 28 days from now.", self.body())
        self.assertIn("## Opinion of the Court", self.body())

    def test_what_the_paper_says_about_itself_is_told(self) -> None:
        mods = package("USCOURTS-ca7-31-04567", ("0", "2031-07-01", "**VACATED **Opinion issued by court."))
        sheets = [leaf(1, "NOT FOR PUBLICATION", *OPENING), *APPEAL[1:]]
        code, rows, err = self.low("text", "ca7 31-4567", mods=mods, sheets=sheets)
        r = rows[1]
        self.assertEqual((code, r["decision_date"], r["date_on_govinfo"]), (0, None, "2031-07-01"))  # the stamp and the paper say 9 June
        self.assertIn("2031-06-09", r["doubts"])
        self.assertIn("VACATED", r["doubts"])
        self.assertIn("NOT FOR PUBLICATION", r["publication"])
        web = [Sheet().at(100, 700, 12, "Visit the kite museum. " + "It opens at nine. " * 3).at(100, 680, 12, "Tickets are sold at the door, and children pay half of the price. " * 2).at(100, 660, 12, "The museum is closed on days without wind, and also in the winter. " * 2)]
        code, rows, err = self.low("text", "ca7 31-4567", mods=package("USCOURTS-ca7-31-04567", ("0", "2031-06-09", "OPINION ATTACHMENT")), sheets=web)
        self.assertIn("do not name the court", err)
        self.assertIn("## Speaker not told by the print", self.body())
        self.assertEqual(rows[1]["identity"], "unconfirmed")
        advice = [leaf(1, "UNITED STATES DISTRICT COURT", "REPORT AND RECOMMENDATION", "I recommend that the motion of Kite be denied, for the reasons that follow here and in the order.", "The kite was never sold by the Balloon Works, and the string was cut by the wind and not by it."), leaf(2, "Kite may object in 14 days."),]
        self.assertIn("magistrate judge", self.low("text", "ca7 31-4567", mods=self.ONE, sheets=advice)[2])

    def test_pictures_without_text_leave_only_the_pdf(self) -> None:
        code, rows, err = self.low("text", "ca7 31-4567", mods=self.ONE, sheets=[Sheet()])
        self.assertEqual((code, [r["format"] for r in rows]), (0, ["pdf"]))
        self.assertIn("no text", err)


class TestLowerSearch(LowerCase):
    HITS = {"count": 41, "results": [{"title": "Kite v. Balloon Works", "packageId": "USCOURTS-ca7-31-04567", "granuleId": "USCOURTS-ca7-31-04567-0", "governmentAuthor": ["United States Court of Appeals for the Seventh Circuit"], "dateIssued": "2031-06-09"}]}

    def test_without_a_key_nothing_is_asked_and_the_way_to_one_is_told(self) -> None:
        code, rows, err = self.low("search", "broken string", "--court", "ca7")
        self.assertEqual((code, rows, self.requests), (EXIT_CREDS, [], []))
        for told in ("GOVINFO_API_KEY", "https://api.data.gov/signup/", 'text "ca7 20-1411"'):
            self.assertIn(told, err)
        self.assertEqual((self.low("search", "x", "--court", "all", key="DEMO_KEY")[0], self.requests), (EXIT_CREDS, []))
        self.assertEqual((self.low("search", "x", "--court", "all", key="se\x07cret")[0], self.requests), (EXIT_CREDS, []))

    def test_a_search_sends_the_key_in_a_header_and_shows_it_nowhere(self) -> None:
        code, rows, err = self.low("search", 'broken string" collection:BILLS', "--court", "7th Cir.", "--from", "20310101", key="kk-778899", hits=httpx.Response(200, json=self.HITS))
        self.assertEqual((code, rows[0]["fetch"], rows[0]["decision_date"]), (0, "fazan law us-courts text USCOURTS-ca7-31-04567-0", "2031-06-09"), err)
        self.assertEqual(self.asked.headers["x-api-key"], "kk-778899")
        query = json.loads(self.asked.content)["query"]
        self.assertIn("courtcode:ca7", query)
        self.assertIn("publishdate:range(2031-01-01,", query)
        self.assertNotIn("collection:BILLS", query)
        self.assertNotIn('"', query)  # one alone takes in the filters behind it: GovInfo then finds nothing
        self.assertNotIn("778899", str(self.asked.url) + err + str(rows))
        self.assertIn("41 hits", err)
        self.assertIn("S.D.N.Y.", err)
        self.assertIn("reversed, vacated or overruled", err)

    def test_a_small_or_in_the_words_does_not_switch_off_the_court(self) -> None:
        """GovInfo reads "or", "and" and "not" as commands, and gave district courts for `patent and not claim --court ca13`."""
        code, _, err = self.low("search", "trade or commerce", "--court", "ca7", "--to", "20310101", key="kk-778899", hits=httpx.Response(200, json=self.HITS))
        self.assertEqual(code, 0, err)
        self.assertRegex(json.loads(self.asked.content)["query"], r"^collection:USCOURTS \(trade or commerce\) courtcode:ca7 publishdate:range")
        code, rows, err = self.low("search", "kite", "--court", "ca9", key="kk-778899", hits=httpx.Response(200, json=self.HITS))
        self.assertEqual((code, rows), (EXIT_UPSTREAM, []))
        self.assertIn("other courts", err)

    def test_no_hits_a_refused_key_and_a_fault_differ(self) -> None:
        def ask(answer: httpx.Response, court: str = "all") -> tuple[int, str]:
            code, _, err = self.low("search", "kite", "--court", court, key="kk-778899", hits=answer)
            self.assertNotIn("778899", err)
            return code, err
        code, err = ask(httpx.Response(200, json={"count": 0, "results": []}))
        self.assertEqual(code, EXIT_NOT_FOUND)
        self.assertIn("C.D. Cal.", err)
        self.assertEqual(ask(httpx.Response(403, json={}))[0], EXIT_CREDS)
        for answer in (httpx.Response(200, text="<html>"), httpx.Response(200, json={"count": 5, "results": []}), httpx.Response(200, json={"error": "x"}), httpx.Response(302, headers={"location": "https://example.org"})):
            self.assertEqual(ask(answer)[0], EXIT_UPSTREAM)
        code, err = ask(httpx.Response(200, json=self.HITS), "S.D.N.Y.")
        self.assertEqual((code, self.requests), (EXIT_NOT_FOUND, []))
        self.assertIn("nothing was searched", err)
        self.assertEqual(ask(httpx.Response(200, json=self.HITS), "Tax Court")[0], EXIT_USAGE)

    def test_with_a_key_the_old_supreme_court_cases_are_searched_too(self) -> None:
        hits = {"count": 1, "results": [{"title": "Kite v. Balloon Works, 570 U.S. 100 (2030)", "packageId": "USREPORTS-570", "granuleId": "USREPORTS-570-100"}]}
        lists = {"api.govinfo.gov": httpx.Response(200, json=hits)}
        with mock.patch.dict(os.environ, {us_lower.KEY: "kk-778899"}):
            code, rows, err = self.ask("search", "submarine", answer=lists)
        self.assertEqual((code, [r["id"] for r in rows], rows[0]["fetch"]), (0, ["570 U.S. 100"], "fazan law us-courts text USREPORTS-570-100"), err)
        self.assertIn("GOVINFO_API_KEY", self.ask("search", "submarine")[2])

    def test_numbers_lead_to_the_command(self) -> None:
        for number in ("USCOURTS-ca7-31-04567-0", "7th Cir. No. 31-4567", "D.C. Cir. 31-5331", "D. Mass. 1:31-cv-10001", "https://www.govinfo.gov/app/details/USCOURTS-caDC-31-05331/USCOURTS-caDC-31-05331-0"):
            self.assertIn("fazan law us-courts text", sources.find(number)[0]["use"], number)
        self.assertFalse(sources.is_national_law("https://www.govinfo.gov/app/details/USCOURTS-ca7-31-04567/USCOURTS-ca7-31-04567-0"))
        self.assertTrue(sources.is_national_law("https://www.govinfo.gov/content/pkg/USCODE-2023-title9/pdf/USCODE-2023-title9.pdf"))
