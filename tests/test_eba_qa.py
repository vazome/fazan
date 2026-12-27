"""Offline tests for fazan/eba_qa.py, on an invented question in the form of the EBA's page."""
from __future__ import annotations

import httpx

from fazan import evidence, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase, html

SHEET = {
    "Question ID": "2018_99901", "Legal act": "Directive 2015/2366/EU (PSD2)", "Subject matter": "Kites", "Question": "<p>May a bank fly a kite at night?</p>", "Background on the question": "<p>We think that banks own the wind.</p>",
    "Submission date": "06/09/2018", "Final publishing date": "06/09/2019", "Final answer": "<p>A bank may fly a kite only by day.</p>", "Status": "Final Q&amp;A", "Answer prepared by": "Answer prepared by the EBA.",
}


def page(**changed: str) -> httpx.Response:
    sheet = {**SHEET, **{k.replace("_", " "): v for k, v in changed.items()}}
    return html(f"<html><body><h1>Q&amp;A 2018_99901</h1><article class='node node--type-qa'><dl>{''.join(f'<dt>{k}</dt> <dd>{v}</dd>' for k, v in sheet.items() if v)}</dl></article></body></html>")


class TestEba(EsCase):
    def ask(self, answer: httpx.Response, number: str = "2018_99901") -> tuple[int, list[dict], str]:
        return self.run_cli(["eba-qa", "text", number], lambda request: answer)

    def test_an_answer_is_saved_as_a_document_and_not_as_law(self) -> None:
        for asked in ("2018_99901", "EBA Q&A 2018_99901", "https://www.eba.europa.eu/single-rule-book-qa/qna/view/publicId/2018_99901"):
            code, rows, err = self.ask(page(), asked)
            self.assertEqual((code, len(rows)), (0, 2), err)
        r = rows[1]
        self.assertEqual((r["id"], r["kind"], r["official"], r["answered_on"], r["asked_on"], r["answer_by"]), ("2018_99901", "document", True, "2019-09-06", "2018-09-06", "European Banking Authority"))
        self.assertIn("no binding force", r["legal_value"])
        path = self.out.parent / "answer.md"

        def check(quote: str) -> dict:
            path.write_text(f'The EBA says: "{quote}" [Q&A](out/EBA_QA_2018_99901.md).\n')
            return evidence.verify(path, {}, general=True)

        good = check("A bank may fly a kite only by day")
        self.assertEqual((good["result"], [w for w in good["warnings"] if "own" in w]), ("passed", []))
        self.assertEqual(check("A bank may fly a kite only by night")["result"], "blocked")
        self.assertIn("person who asked", " ".join(check("We think that banks own the wind")["warnings"]))

    def test_who_answered_and_what_became_of_it_are_told(self) -> None:
        _, rows, _ = self.ask(page(Answer_prepared_by="Answer prepared by the European Commission because it is a matter of interpretation of Union law."))
        self.assertEqual(rows[1]["answer_by"], "European Commission")
        _, rows, err = self.ask(page(Status="Archive", Final_publishing_date="", **{"Note_to_Q&A": "Archived in 2021."}))
        self.assertEqual((rows[1]["status"], rows[1]["version_or_as_of"]), ("Archive", None))
        for told in ("may no longer hold", "no day for the answer", "Archived in 2021"):
            self.assertIn(told, err)

    def test_what_is_no_answer_is_not_saved(self) -> None:
        for name, answer, code in (
            ("another question", page(Question_ID="2018_99902"), EXIT_NOT_FOUND), ("no number", page(Question_ID=""), EXIT_NOT_FOUND), ("rejected", page(Final_answer="", Status="Rejected question", Rationale_for_rejection="Too windy."), EXIT_NOT_FOUND),
            ("unknown", httpx.Response(404, text="x"), EXIT_NOT_FOUND), ("another page", html("<h1>Maintenance</h1>"), EXIT_UPSTREAM), ("empty", httpx.Response(200, text=""), EXIT_UPSTREAM), ("error", httpx.Response(403, text="x"), EXIT_UPSTREAM),
        ):
            with self.subTest(name):
                found, rows, err = self.ask(answer)
                self.assertEqual((found, rows, self.out.exists()), (code, [], False), err)
        self.assertEqual(self.ask(page(), "2018-99901")[0], EXIT_USAGE)

    def test_find_names_the_command(self) -> None:
        for asked in ("2018_4233", "https://www.eba.europa.eu/single-rule-book-qa/qna/view/publicId/2018_4233"):
            self.assertEqual(sources.find(asked)[0]["use"], "fazan law eba-qa text 2018_4233")
