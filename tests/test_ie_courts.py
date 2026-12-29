"""Offline tests for fazan/ie_courts.py, on small invented judgments in the form of the site of the Irish Courts Service."""
from __future__ import annotations

from html import escape
from typing import Any
import unittest
from unittest import mock

import httpx

from fazan import _law, doubts, ie_courts, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.const_courts import BELOW, OWN
from tests.test_courts import CourtCase

CITED = "[2024] IESC 901"
FILL = "The facts are not in dispute between the parties, and they can be told in a few words before the question of law is reached in this case. " * 3


def text(judge: str, words: str, *, cited: str = CITED, opens: str = "JUDGMENT of Ms. Justice {} delivered on the 9th day of December, 2024", panel: str = "Kite J.\nString J.\nRope J.\nGale J.\nWind J.", record: str = "S:AP:IE:2024:000901") -> str:
    head = f"AN CHÚIRT UACHTARACH\nTHE SUPREME COURT\n{cited}\n{record}\n{panel}\nBetween/\nAda Loop\nAppellant\nand\nThe Harbour of Knots\nRespondent\n{opens.format(judge)}\nIntroduction\n1.\n\n{FILL}\n"
    return head + words + "\n"


MAJORITY = text("Kite", "The High Court judgment\n2. The judge there held that a kite always belongs to the wind that carries it.\nSubmissions of the appellant\n3. A kite belongs to nobody once the string is cut.\nDiscussion\n4. A kite is a chattel and it belongs to the person who holds the string.\nConclusion\n5. I would dismiss the appeal.")
DISSENT = text("Rope", "Discussion\n2. While I adopt the summary of the facts in the judgment which Kite J. has just delivered on behalf of the majority, I regret that I cannot agree with that reasoning.\n3. A kite that has lost its string is free and has no owner at all.")
AGREEING = text("Gale", "Discussion\n2. A string is a part of the kite and shares its fate in every case.")


class TestIreland(CourtCase):
    country = "ie"

    def file(self, number: int, judge: str, *, agree: str = "", dissent: str = "", label: str = "Judgment", kind: str = "PDF") -> str:
        view = "".join(f"<div>{word}</div><div>{names}</div>" for word, names in (("Concurring", agree), ("Dissenting", dissent)) if names)
        view = f'<div class="col-sm-2"><span class="sr-only">Concur / dissent: </span><span><strong>Concur / dissent: </strong></span>{view}</div>' if view else ""
        return (
            f'<li><div class="row"><div class="col-sm-3"><span class="sr-only">Judge: </span><span><strong>Judge: </strong></span>{escape(judge)}</div>'
            f'<div class="col-sm-6"><span class="sr-only">Document: </span><strong class="courts-document-list__label">{label}</strong><span class="courts-document-list__detail">Published: <time datetime="2024-12-10">10 Dec 2024</time></span></div>'
            f'{view}<div class="col-sm-3 courts-document-list__formats"><a class="courts-file-link" href="/judgments/documents/{number}"><span class="courts-file-link__text">{kind}</span> <span class="courts-file-link__size">9 KB</span></a></div></div></li>'
        )

    def record(self, *files: str, cited: str = CITED, court: str = "Supreme Court", status: str = "Approved", number: str = "2023 901 JR", panel: str = "", title: str = "Loop -v- Harbour of Knots") -> str:
        def item(name: str, value: str) -> str:
            return f"<div class='courts-metadata__item'><dt>{name}</dt><dd>{value}</dd></div>" if value else ""

        return (
            f"<html><body><h1>{title}</h1><section class='courts-metadata'><dl>{item('Jurisdiction', court)}{item('Status', status)}{item('Neutral citation', cited)}{item(f'{court} record number', number)}"
            f"{item('Date delivered', '<time datetime=2024-12-09>9 Dec 2024</time>')}{item('Date published', '<time datetime=2024-12-10>10 Dec 2024</time>')}{item('Composition of the Court', panel)}</dl></section>"
            "<section aria-labelledby='summary-documents-heading'><a href='/judgments/documents/99'>Judgment summary (PDF)</a></section>"
            f"<section class='courts-document-list' aria-labelledby='main-documents-heading'><ul class='courts-document-list__items'>{''.join(files)}</ul></section>"
            f"<section class='courts-document-list' aria-labelledby='other'><ul class='courts-document-list__items'>{self.file(98, 'Signed copy')}</ul></section></body></html>"
        )

    def row(self, number: int = 900, cited: str = CITED, *, court: str = "Supreme Court", day: str = "2024-12-09", title: str = "Loop -v- Harbour of Knots") -> str:
        return (
            f'<li class="card"><h3><a class="card-title" href="/judgments/{number}?returnUrl=x">{title}</a></h3><span class="courts-result-card__type">Judgment</span><p><span><span>Jurisdiction: </span> {court} </span><span><span>Judge: </span>Kite J. </span>'
            f'<span>Delivered: <time datetime="{day}">x</time></span> <span>Published: <time datetime="2024-12-10">y</time></span><span><span>Neutral citation: </span> {cited} </span></p></li>'
        )

    def listed(self, *rows: str, count: int | None = None) -> str:
        none = "" if rows else "<p>No results match your filters.</p>"
        return f'<html><body><span id="result-count">{len(rows) if count is None else count}</span><ul id="judgments-list">{"".join(rows)}</ul>{none}</body></html>'

    def site(self, record: str = "", *, rows: list[str] | None = None, later: list[str] | None = None, pdf: httpx.Response | None = None) -> Any:
        def answer(request: httpx.Request) -> httpx.Response:
            path, asked = request.url.path, request.url.params
            if "/documents/" in path:
                self.opened = path
                return pdf or httpx.Response(200, content=b"%PDF-1.4", headers={"content-type": "application/pdf"})
            if path != "/judgments":
                return httpx.Response(200, text=record)
            return httpx.Response(200, text=self.listed(*(([self.row()] if rows is None else rows) if "neutralCitation" in asked else (later or []))))
        return answer

    def read(self, asked: str, words: str, record: str = "", **more: Any) -> tuple[int, list[dict], str]:
        with mock.patch.object(_law, "told_scans", return_value={}):
            return self.run_cli(["courts", "text", "ie", asked], self.site(record or self.three(), **more), pdf_text=words)

    def three(self) -> str:
        return self.record(self.file(1, "Kite J.", agree="String J., Wind J."), self.file(2, "Gale J."), self.file(3, "Rope J."))

    def test_a_word_that_a_line_end_cuts_is_told(self) -> None:
        self.read(f"{CITED} Kite J.", MAJORITY.replace("holds the string", "holds the wind[¬]mill"))
        for read in ("windmill", "wind-mill"):
            r = self.check(f"A kite is a chattel and it belongs to the person who holds the {read}")
            self.assertEqual(r["result"], "passed")
            self.assertIn("wind-mill at the end of a line", " ".join(r["warnings"]))

    def warned(self, quote: str, said: str = "The court held") -> str:
        r = self.check(quote, said)
        self.assertEqual(r["result"], "passed", r)
        return " ".join(w for w in r["warnings"] if "stand under" in w)

    def test_a_judgment_with_which_a_majority_agreed(self) -> None:
        code, rows, err = self.read(f"{CITED} Kite J.", MAJORITY)
        self.assertEqual(code, 0, err)
        r = rows[1]
        self.assertEqual(
            (r["id"], r["court"], r["decision_date"], r["published"], r["judges"], r["agreed"], r["state_of_text"], r["identity"], r["official"], r["jurisdiction"], r["judgments_in_decision"]),
            (f"{CITED} (Kite J.)", "Supreme Court (Ireland)", "2024-12-09", "2024-12-10", "Kite J.", "String J., Wind J.", "Approved", "confirmed", True, "ie", 3),
        )
        self.assertEqual(self.warned("A kite is a chattel and it belongs to the person who holds the string"), "")
        self.assertEqual(self.check("A kite is a chattel and it belongs to the person who cuts the string")["result"], "blocked")
        self.assertIn("Submissions of the appellant", self.warned("A kite belongs to nobody once the string is cut"))
        self.assertIn("Court below", self.warned("The judge there held that a kite always belongs to the wind that carries it"))
        self.assertEqual({q.url.path for q in self.requests}, {"/judgments", "/judgments/900", "/judgments/documents/1"})  # no summary, no signed copy

    def test_several_judgments_are_listed_and_never_chosen_for_the_reader(self) -> None:
        for asked in (CITED, f"{CITED} Knot J."):
            with self.subTest(asked):
                code, rows, err = self.read(asked, MAJORITY)
                self.assertEqual((code, rows), (EXIT_USAGE if asked == CITED else EXIT_NOT_FOUND, []))
                self.assertIn(f'Judgment of Kite J., with String J., Wind J. (ask with "{CITED} Kite J.")', err)
                self.assertIn("Rope J.", err)
        same = self.record(self.file(1, "Kite J."), self.file(2, "Kite J.", label="Addendum"))
        self.assertIn(f'"{CITED} #2"', self.read(f"{CITED} Kite J.", MAJORITY, same)[2])
        self.assertEqual((self.read(f"{CITED} #2", MAJORITY, same)[0], self.opened), (0, "/judgments/documents/2"))
        joint = self.record(self.file(1, "Kite J; Gale J."), self.file(2, "Gale J."))
        self.assertEqual((self.read(f"{CITED} Gale J.", AGREEING, joint)[0], self.opened), (0, "/judgments/documents/2"))

    def test_a_dissent_that_the_site_does_not_mark(self) -> None:
        code, _, err = self.read(f"{CITED} Rope J.", DISSENT)
        self.assertEqual(code, 0, err)
        self.assertIn("parts from the others", err)
        quote = "A kite that has lost its string is free and has no owner at all"  # under "Discussion", which is no proof that the court speaks
        self.assertIn("Dissent or disagreement, Rope J.", self.warned(quote))
        self.assertIn("Dissent or disagreement", self.warned(quote, "Rope J. held"))
        self.assertEqual(self.warned(quote, "Rope J., dissenting, said"), "")

    def test_a_dissent_that_the_site_marks(self) -> None:
        plain = text("Rope", "Discussion\n2. A kite that has lost its string is free and has no owner at all.")
        for view in ({"dissent": " "}, {"dissent": "<b></b>"}):
            code, _, err = self.read(f"{CITED} Rope J.", plain, self.record(self.file(1, "Kite J.", agree="String J., Wind J."), self.file(3, "Rope J.", **view)))
            self.assertIn("Dissent or disagreement, Rope J.", self.saved(), err)

    def test_a_judgment_for_which_the_page_shows_no_majority(self) -> None:
        self.read(f"{CITED} Gale J.", AGREEING)
        quote = "A string is a part of the kite and shares its fate in every case"
        self.assertIn("Judgment of one judge of several, Gale J.", self.warned(quote))
        self.assertEqual(self.warned(quote, "Gale J. added"), "")
        self.assertIn("Judgment of one judge", self.warned(quote, f"In {CITED} the Supreme Court held"))  # the citation names no judge
        # Two judges of three on the page are no majority, when the head of the text names five.
        self.read(f"{CITED} Gale J.", AGREEING, self.record(self.file(2, "Gale J.", agree="Wind J."), self.file(3, "Rope J.")))
        self.assertIn("Judgment of one judge of several", self.saved())

    def test_a_dissent_with_a_number_of_its_own(self) -> None:
        alone = self.record(self.file(3, "Rope J."), panel="Kite J., Rope J., Gale J.")
        self.assertIn("Dissent or disagreement", self.read(CITED, DISSENT, alone)[2] and self.saved())
        plain = text("Rope", "Discussion\n2. A string is a part of the kite and shares its fate in every case.")
        self.assertIn("does not say who agreed", self.read(CITED, plain, alone)[2])
        self.assertNotIn("heading added", self.saved())
        self.read(CITED, plain, alone, later=[self.row(901, "[2024] IESC 902")])
        self.assertIn("Judgment of one judge of several", self.saved())

    def test_to_part_from_the_judge_below_is_no_dissent(self) -> None:
        names = {"kite", "gale"}
        self.assertEqual(ie_courts._against("I cannot agree with the trial judge. Counsel said that I should differ. Kite J. agrees with me.", names), "")
        for said in ("I respectfully dissent.", "I am unable to agree with Kite J. on this.", "We cannot agree with our colleagues.", "I do not agree with the conclusion of Gale J."):
            self.assertTrue(ie_courts._against(f"First. {said} Last.", names), said)

    def test_a_second_judgment_inside_one_file(self) -> None:
        two = MAJORITY + FILL + "\nJudgment of Mr. Justice Rope delivered on the 9th day of December, 2024\n6. A kite that has lost its string is free and has no owner at all.\n"
        self.assertIn("a second judgment begins", self.read(CITED, two, self.record(self.file(1, "Kite J."), panel="Kite J., Rope J., Gale J."))[2])
        quote = "A kite that has lost its string is free and has no owner at all"
        self.assertIn("Judgment of one judge of several, Rope", self.warned(quote))
        self.assertIn("Judgment of one judge of several, Rope", self.warned(quote, "In its judgment of December the court held, per Justice Kite,"))
        self.assertEqual(self.warned(quote, "Rope J. added"), "")

    def test_text_that_is_not_final(self) -> None:
        one = self.file(1, "Kite J.")
        self.assertNotIn("not be the full or the final text", self.read(CITED, MAJORITY, self.record(one))[2])
        _, rows, err = self.read(CITED, "UNAPPROVED REDACTED JUDGMENT\n" + MAJORITY, self.record(one, status="Unapproved"))
        self.assertIn("Status on the site: Unapproved; the text calls itself unapproved, redacted", err)
        self.assertEqual(rows[1]["state_of_text"], "Unapproved, redacted")
        self.assertIn("This judgment was revised on 3 January", self.read(CITED, MAJORITY + "This judgment was revised on 3 January to correct a name.\n", self.record(one))[2])

    def test_later_decisions_in_the_same_case(self) -> None:
        high = text("Kite", "2. A kite is a chattel and it belongs to the person who holds the string.", cited="[2024] IEHC 901", panel="", record="2023 901 JR").replace("SUPREME", "HIGH")
        page = self.record(self.file(1, "Kite J."), cited="[2024] IEHC 901", court="High Court")
        found = [self.row(901, "[2025] IESC 5", day="2025-05-05"), self.row(902, "[2025] IESC 6", day="2025-06-05", title="Sail -v- Mast"), self.row(903, "[2023] IEHC 7", court="High Court", day="2023-01-05")]
        code, rows, err = self.read("[2024] IEHC 901", high, page, rows=[self.row(900, "[2024] IEHC 901", court="High Court")], later=found)
        self.assertEqual(code, 0, err)
        self.assertEqual(rows[1]["told_later"], ["[2025] IESC 5, Supreme Court, 2025-05-05, Loop -v- Harbour of Knots"])
        told = " ".join(self.check("A kite is a chattel and it belongs to the person who holds the string")["warnings"])
        self.assertIn("[2025] IESC 5", told)
        self.assertIn("does not mark a judgment that was appealed", told)
        self.assertEqual(self.read("[2024] IEHC 901", high, page, rows=[self.row(900, "[2024] IEHC 901", court="High Court")])[1][1]["told_later"], [])

    def test_what_is_not_the_decision_asked_for(self) -> None:
        one = self.record(self.file(1, "Kite J."))
        def ends(code: int, words: str = MAJORITY, record: str = one, asked: str = CITED, **more: Any) -> str:
            found, rows, err = self.read(asked, words, record, **more)
            self.assertEqual((found, rows, self.out.exists()), (code, [], False), err)
            return err

        self.assertIn("does not show that there is none", ends(EXIT_NOT_FOUND, rows=[]))
        ends(EXIT_NOT_FOUND, rows=[self.row(cited="[2024] IESC 90")])
        ends(EXIT_NOT_FOUND, record=self.record(self.file(1, "Kite J."), cited="[2024] IESC 902"))
        ends(EXIT_NOT_FOUND, record=self.record(self.file(1, "Kite J."), court="High Court"))
        ends(EXIT_NOT_FOUND, MAJORITY.replace(CITED, "Neutral Citation Number: [2024] IESC 902"))
        self.assertIn("more than one decision", ends(EXIT_USAGE, rows=[self.row(), self.row(901)]))
        self.assertIn("pictures of pages", ends(EXIT_UPSTREAM, "3"))
        self.assertIn("only as DOCX", ends(EXIT_UPSTREAM, record=self.record(self.file(1, "Kite J.", kind="DOCX"))))
        ends(EXIT_UPSTREAM, pdf=httpx.Response(200, text="<html>Just a moment...</html>"))
        ends(EXIT_UPSTREAM, record=self.record())
        ends(EXIT_USAGE, asked="https://judgments.courts.ie/judgments/documents/1")
        ends(EXIT_USAGE, asked="[2024] UKSC 1")

    def test_a_refusal_ends_the_run(self) -> None:
        for status in (401, 403):
            code, rows, err = self.run_cli(["courts", "text", "ie", CITED], lambda request: httpx.Response(status, text="<html>Just a moment...</html>"))
            self.assertEqual((code, rows, len(self.requests)), (EXIT_UPSTREAM, [], 1))
            self.assertIn("does not go around that", err)

    def test_a_day_or_number_that_only_the_page_gives(self) -> None:
        one = self.record(self.file(1, "Kite J."), number="S:AP:IE:2024:000901")
        rows, err = self.read(CITED, MAJORITY.replace("9th day of December, 2024", "last day of term").replace(CITED, ""), one)[1:]
        self.assertIn("not at the head of the text", err)
        self.assertEqual((rows[1]["day_read_in"], rows[1]["identity"]), ("page of the site", "unconfirmed"))
        self.assertEqual(self.read(CITED, MAJORITY.replace(CITED, ""), one)[1][1]["identity"], "confirmed")

    def test_the_lines_of_a_page_become_paragraphs(self) -> None:
        full = "a line of the print that goes on to the very end of the page and then"
        self.assertEqual(
            ie_courts._paragraphs(f"Heading\n1.\n\n{full}\n\n{full}\n1\nends here.\n(a) {full}\nstops.\n- 2 -\nPage 3 of 9\n2. Next {full}.\nDiscussion\n{full}\nin 2024\n"),
            ["Heading", f"1. {full} {full} ends here.", f"(a) {full} stops.", f"2. Next {full}.", "Discussion", f"{full} in 2024"],
        )
        # A heading below a full line keeps its place, or the words of a party lose their mark.
        self.assertEqual(ie_courts._paragraphs(f"{full}\n{full}.\nThe fate of a kite whose string was cut\n{full}\nSubmissions on behalf of the Harbour\n{full}\n")[1::2], ["The fate of a kite whose string was cut", "Submissions on behalf of the Harbour"])
        self.assertEqual(ie_courts._paragraphs(f"{full}\nI would allow his appeal against the\ndecision of the Court of Appeal.\n")[-1], f"{full} I would allow his appeal against the decision of the Court of Appeal.")

    def test_headings_that_the_check_reads(self) -> None:
        for line in ("The High Court judgment", "2. Judgment of the High Court", "The decision of the trial judge", "The High Court’s findings"):
            self.assertEqual(ie_courts._parted([line, "Words.", "The issue"], OWN), [BELOW, line, "Words.", OWN, "The issue"])
        self.assertEqual(ie_courts._parted(["decision of the Court of Appeal."], OWN), ["decision of the Court of Appeal."])  # the end of a sentence
        self.assertTrue(all(doubts._by_party(x) for x in ("Submissions on behalf of the Respondent", "The plaintiff's submissions")))
        self.assertTrue(doubts._by_court("Discussion/Decision"))

    def test_search(self) -> None:
        code, rows, err = self.find('"cut string"', lambda request: httpx.Response(200, text=self.listed(self.row())), "--from", "20240101")
        self.assertEqual(code, 0, err)
        self.assertEqual((rows[0]["id"], rows[0]["decision_date"], rows[0]["court_of"], rows[0]["fetch"]), (CITED, "2024-12-09", "Supreme Court", f'fazan law courts text ie "{CITED}"'))
        self.assertEqual(dict(self.requests[0].url.params), {"q": '"cut string"', "dateFrom": "2024-01-01"})
        self.find(f'"{CITED}"', lambda request: httpx.Response(200, text=self.listed(self.row())))
        self.assertEqual(dict(self.requests[0].url.params), {"neutralCitation": CITED})
        self.assertEqual(self.find("kite", lambda request: httpx.Response(200, text=self.listed()))[0], EXIT_NOT_FOUND)
        for broken in ("<html>Sorry</html>", self.listed(self.row(), count=7), self.listed().replace("No results match your filters.", ""), self.listed(self.row(day=""))):
            self.assertEqual(self.find("kite", lambda request: httpx.Response(200, text=broken))[0], EXIT_UPSTREAM)
        self.assertEqual(self.find("kite", lambda request: httpx.Response(200, text=self.listed(self.row())), "--from", "20250101")[0], EXIT_UPSTREAM)
        self.assertEqual(self.find("kit*", lambda request: httpx.Response(200, text=self.listed()))[0], EXIT_USAGE)

    def test_the_source_finder_knows_the_numbers(self) -> None:
        for asked, use in ((CITED, f'"{CITED}"'), ("https://judgments.courts.ie/judgments/900", "https://judgments.courts.ie/judgments/900")):
            self.assertEqual(sources.find(asked)[0]["use"], f"fazan law courts text ie {use}")
        self.assertEqual(sources.find("Irish Supreme Court")[0]["source"], "ie/judgments")


if __name__ == "__main__":
    unittest.main()
