"""Offline tests for fazan/uk_tribunals.py, on small invented decisions in the form GOV.UK gives them."""
from __future__ import annotations

import json
from unittest import mock

import httpx

from fazan import doubts, evidence, passages, recheck, sources, uk_tribunals
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase

ASSET = "https://assets.publishing.service.gov.uk/media/{}/x.pdf"
AAC = "/administrative-appeals-tribunal-decisions/qx-v-ministry-of-kites-2031-ukut-104-aac"
ET = "/employment-tribunal-decisions/m-example-v-kite-works-ltd-2499991-slash-2030"
TAX = "/tax-and-chancery-tribunal-decisions/kite-works-ltd-v-the-commissioners"
CMA = "/cma-cases/kite-works-slash-balloon-works-merger-inquiry"
TEXT = """Neutral Citation Number: [2031] UKUT 104 (AAC)
Appeal No. UA-2030-000777-PIP
Before: Upper Tribunal Judge Invented
On appeal from:
Decision Date:
26 March 2030
SUMMARY OF DECISION
The tribunal was wrong to ignore the claimant's wooden leg entirely.

See [2017] UKUT 9 (AAC).
Please note the Summary of Decision is included for the convenience of readers. It does not
form part of the decision. The Decision and Reasons of the judge follow.

DECISION
The decision of the Upper Tribunal is to allow the appeal.
The Appellant’s Submissions
The kite was at all times under the control of the wind.
Discussion
A person who holds the string controls the kite.
Authorised for issue on 4 December 2031
"""


def page(link: str, title: str, *files: str, day: str | None = "2031-12-04", kind: str = "utaac_decision", hidden: str = "", body: str | None = None, **more) -> dict:
    attached = [{"id": f"id{n}", "title": name, "content_type": "application/pdf", "url": ASSET.format(n)} for n, name in enumerate(files, 1)]
    return {
        "base_path": link, "title": title, "document_type": kind, "public_updated_at": "2032-01-20T10:00:00Z",
        "details": {"attachments": attached, "body": "".join(f["url"] for f in attached) if body is None else body,
                    "metadata": {"hidden_indexable_content": hidden, **({"tribunal_decision_decision_date": day} if day else {})}}, **more,
    }


PAGES = {
    AAC: page(AAC, "QX v Ministry of Kites: [2031] UKUT 104 (AAC)", "UA-2030-000777-PIP", hidden="Words of the hidden copy. " + TEXT),
    ET: page(ET, "M Example v Kite Works Ltd: 2499991/2030 and 2499992/2030", "Judgment", "Remedy", kind="employment_tribunal_decision"),
    TAX: page(TAX, "Kite Works Ltd v The Commissioners [2031] UKUT 00104 (TCC)", "Kite Works", kind="tax_tribunal_decision"),
    CMA: page(CMA, "Kite Works / Balloon Works merger inquiry", "Decision", kind="cma_case", day=None, body="No. ME/9999/31 id1"),
}


class TribunalCase(EsCase):
    def ask(self, *argv: str, pages: dict | None = None, pdf_text: str = TEXT, search=None, content: httpx.Response | None = None, asset: httpx.Response | None = None):
        pages = PAGES if pages is None else pages

        def serve(request: httpx.Request) -> httpx.Response:
            host, path = request.url.host, request.url.path
            if host == "assets.publishing.service.gov.uk":
                return asset or httpx.Response(200, content=b"%PDF-1.4 x", headers={"content-type": "application/pdf"})
            self.assertEqual(host, "www.gov.uk")  # never Find Case Law
            if path == "/api/search.json":
                if search:
                    return search
                q = request.url.params.get("q", "").strip('"')
                types = request.url.params.get_list("filter_document_type[]")
                hits = [p for p in pages.values() if p["document_type"] in types and q in " ".join((p["title"], p["details"]["body"], p["details"]["metadata"]["hidden_indexable_content"])).replace("[", "").replace("]", "")]
                return httpx.Response(200, json={"total": len(hits), "results": [
                    {"title": p["title"], "link": p["base_path"], "document_type": p["document_type"], "tribunal_decision_decision_date": p["details"]["metadata"].get("tribunal_decision_decision_date")} for p in hits]})
            if content:
                return content
            found = pages.get(path.removeprefix("/api/content"))
            return httpx.Response(200, json=found) if found else httpx.Response(404, text="<html>")

        return self.run_cli(["uk-tribunals", *argv], serve, pdf_text=pdf_text)

    def saved(self) -> tuple[str, dict]:
        return evidence.read_source(next(self.out.glob("*.md")))


class TestText(TribunalCase):
    def test_a_decision_is_the_text_of_its_pdf_with_its_own_number_and_day(self) -> None:
        for asked in ("[2031] UKUT 104 (AAC)", "2031 ukut 0104 (aac)", "UA-2030-000777-PIP", AAC, f"https://www.gov.uk{AAC}/", f"www.gov.uk{AAC}?x=1"):
            with self.subTest(asked):
                code, rows, _ = self.ask("text", asked)
                self.assertEqual((code, [r["format"] for r in rows]), (0, ["pdf", "markdown_from_pdf"]))
                r = rows[1]
                self.assertEqual((r["id"], r["kind"], r["official"], r["jurisdiction"], r["identity"]), ("[2031] UKUT 104 (AAC)", "judgment", True, "uk", "confirmed"))
                self.assertEqual((r["version_or_as_of"], r["decision_date"], r["citation_url"]), ("2031-12-04", "2031-12-04", f"https://www.gov.uk{AAC}"))
        body, record = self.saved()
        self.assertNotIn("hidden copy", body)
        self.assertIn("Open Government Licence", (self.out / record["file"]).read_text())
        self.assertEqual(recheck.fresh_command(record)[:3], ["law", "uk-tribunals", "text"])

    def test_a_right_quotation_passes_and_a_wrong_word_a_summary_or_the_page_blocks(self) -> None:
        self.ask("text", "[2031] UKUT 104 (AAC)")
        name, answer = next(self.out.glob("*.md")).name, self.out.parent / "answer.md"
        for quote, result in (
            ("A person who holds the string controls the kite", "passed"),
            ("A person who drops the string controls the kite", "blocked"),
            ("The tribunal was wrong to ignore the claimant's wooden leg", "blocked"),
        ):
            answer.write_text(f'The tribunal held: "{quote}" [2031 UKUT 104](out/{name}).\n')
            self.assertEqual(evidence.verify(answer, {}, general=True)["result"], result, quote)
        answer.write_text(f'The tribunal held: "The kite was at all times under the control of the wind" [2031 UKUT 104](out/{name}).\n')
        self.assertIn("Submissions", " ".join(evidence.verify(answer, {}, general=True)["warnings"]))

    def test_the_summary_ends_where_the_decision_starts(self) -> None:
        text = uk_tribunals._summary_as_notes(TEXT)
        notes = [line for line in text.splitlines() if passages.is_note(line)]
        self.assertEqual((len(notes), notes[-1].endswith("The Decision and Reasons of the judge follow.")), (5, True))
        self.assertIn("\nDECISION\nThe decision of the Upper Tribunal is to allow", text)
        for other in (  # nothing says that this summary is no part of the decision, or the words come much later, about something else
            "SUMMARY\nThe appeal is allowed.\nDECISION\nThe annex does not form part of the decision.", "In summary, the letter does not form part of the decision."):
            self.assertEqual(uk_tribunals._summary_as_notes(other), other)

    def test_the_day_on_the_page_is_only_taken_when_the_document_agrees(self) -> None:
        doubt = uk_tribunals._doubt_of_day
        self.assertEqual(doubt("2031-12-04", TEXT), "")  # the date under "On appeal from:" belongs to the decision below
        self.assertEqual(doubt("2031-06-03", "Heard on 3/06/2031"), "")
        self.assertIn("2031-04-14", doubt("2031-04-15", "Judgment date: 14 April 2031\n" + "x\n" * 3000 + "RELEASE DATE: 15 April 2031"))
        self.assertIn("2031-05-31", doubt("2031-06-02", "Judgment handed down on Friday 31 May 2031, sent on 2 June 2031"))
        self.assertEqual(doubt("2031-06-10", "Hearing date:\nHeard in:\nDecision date:\n\n9 May 2031\nBath\n10 June 2031"), "")  # two columns
        self.assertIn("not found", doubt("2021-12-04", TEXT))
        self.assertIn("no text", doubt("2031-12-04", ""))
        self.assertIn("no date", doubt(None, TEXT))
        code, rows, err = self.ask("text", AAC, pages={AAC: page(AAC, "QX: [2031] UKUT 104 (AAC)", "f", day="2021-12-04")})
        self.assertEqual((code, rows[1]["version_or_as_of"], rows[1]["decision_date"], rows[1]["date_on_gov_uk"]), (0, None, None, "2021-12-04"))
        self.assertIn("read the date in the document", err)

    def test_a_page_with_several_documents_asks_which(self) -> None:
        code, rows, err = self.ask("text", "2499991/2030")
        self.assertEqual((code, [r["document"] for r in rows], rows[1]["fetch"]), (EXIT_USAGE, [1, 2], f"fazan law uk-tribunals text {ET} --document 2"))
        self.assertIn("2 documents", err)
        code, rows, err = self.ask("text", "2499992/2030", "--document", "2", pdf_text="Case Number: 2499991/2030 and 2499992/30\n4 December 2031\n" + "The remedy is a new kite. " * 20)
        self.assertEqual((code, rows[1]["document"], rows[1]["identity"]), (0, "2 of 2: Remedy", "confirmed"))
        self.assertIsNone(rows[1]["decision_date"])  # one date for both: whose it is, nobody says
        self.assertIn("one date", err)
        self.assertEqual(self.ask("text", ET, "--document", "3")[0], EXIT_NOT_FOUND)

    def test_one_number_in_two_chambers_is_the_readers_choice(self) -> None:
        code, rows, err = self.ask("text", "[2031] UKUT 104")
        self.assertEqual((code, {r["id"] for r in rows}), (EXIT_USAGE, {"[2031] UKUT 104 (AAC)", "[2031] UKUT 00104 (TCC)"}))
        self.assertIn("choose", err)
        code, rows, _ = self.ask("text", "[2031] UKUT 104 (TCC)", pdf_text="[2031] UKUT 00104 (TCC)\nJudgment date: 4 December 2031\n" + "The kite is taxed. " * 20)
        self.assertEqual((code, rows[1]["id"], rows[1]["identity"]), (0, "[2031] UKUT 00104 (TCC)", "confirmed"))

    def test_a_decision_that_only_mentions_the_number_is_not_it(self) -> None:
        other = {AAC: page(AAC, "QX: [2031] UKUT 104 (AAC)", "f", hidden="[2031] UKUT 104 (AAC) follows 2029 UKUT 5 (AAC) and 2411111/2029" + "x" * 1500 + " 2422222/2029")}
        for number in ("[2029] UKUT 5 (AAC)", "2422222/2029"):
            code, rows, err = self.ask("text", number, pages=other)
            self.assertEqual((code, rows), (EXIT_NOT_FOUND, []), number)
            self.assertIn("1 other decisions mention it", err)
        self.assertFalse(uk_tribunals._names("2499991/2030", "12499991/2030"))
        self.assertFalse(uk_tribunals._names("[2031] UKUT 10 (AAC)", "[2031] UKUT 104 (AAC)"))
        self.assertFalse(uk_tribunals._names("[2031] EAT 104", "[2031] UKUT 104 (AAC)"))

    def test_another_document_or_a_scan_is_never_confirmed(self) -> None:
        code, rows, err = self.ask("text", AAC, pdf_text=TEXT.replace("[2031] UKUT 104", "[2031] UKUT 105"))
        self.assertEqual((code, rows[1]["identity"]), (0, "unconfirmed"))
        self.assertIn("does not clearly identify itself", err)
        code, rows, err = self.ask("text", AAC, pdf_text="")
        self.assertEqual((code, [r["format"] for r in rows], rows[0]["identity"], rows[0]["decision_date"]), (0, ["pdf"], "unconfirmed", None))
        self.assertIn("OCR", err)

    def test_a_cma_document_is_no_judgment(self) -> None:
        for asked in (CMA, "ME/9999/31"):
            code, rows, err = self.ask("text", asked, pdf_text="ME/9999/31\n" + "The merger may go ahead. " * 20)
            self.assertEqual((code, rows[1]["kind"], rows[1]["version_or_as_of"]), (0, "document", None))
            self.assertIn("not a judgment", err)

    def test_missing_failing_and_not_covered_are_told_apart(self) -> None:
        for asked, code in (
            ("[2031] UKUT 999 (AAC)", EXIT_NOT_FOUND), ("2499999/2030", EXIT_NOT_FOUND), (AAC + "-x", EXIT_NOT_FOUND),
            ("[2031] UKUT 104 (IAC)", EXIT_USAGE), ("[2031] UKSC 5", EXIT_USAGE), ("banana", EXIT_USAGE), ("https://www.gov.uk/kites", EXIT_USAGE),
        ):
            self.assertEqual(self.ask("text", asked)[:2], (code, []), asked)
        broken = httpx.Response(200, text="<html>down</html>")
        for asked, how in (
            ("[2031] UKUT 104 (AAC)", {"search": httpx.Response(422)}), ("[2031] UKUT 104 (AAC)", {"search": broken}), ("[2031] UKUT 104 (AAC)", {"search": httpx.Response(200, json={"x": 1})}),
            (AAC, {"content": httpx.Response(403)}), (AAC, {"content": broken}), (AAC, {"content": httpx.Response(200, json={"document_type": "guide", "title": "Kites", "details": {}})}),
            (AAC, {"asset": httpx.Response(404)}), (AAC, {"asset": broken}),
        ):
            self.assertEqual(self.ask("text", asked, **how)[:2], (EXIT_UPSTREAM, []), how)
        self.assertEqual(self.ask("text", AAC, content=httpx.Response(410))[0], EXIT_NOT_FOUND)
        self.assertEqual(self.ask("text", AAC, pages={AAC: page(AAC, "QX: [2031] UKUT 104 (AAC)")})[0], EXIT_NOT_FOUND)

    def test_what_the_page_says_against_a_document_is_told(self) -> None:
        withdrawn = page(AAC, "QX: [2031] UKUT 104 (AAC)", "f", withdrawn_notice={"explanation": "wrong file"})
        code, rows, err = self.ask("text", AAC, pages={AAC: withdrawn})
        self.assertEqual((code, rows[1]["withdrawn"]), (0, True))
        self.assertIn("withdrawn", err)
        self.assertIn("no longer shows this document", self.ask("text", AAC, pages={AAC: page(AAC, "QX: [2031] UKUT 104 (AAC)", "f", body="other")})[2])
        elsewhere = page(AAC, "QX: [2031] UKUT 104 (AAC)", "f")
        elsewhere["details"]["attachments"][0]["url"] = "https://assets.publishing.service.gov.uk.example.org/x.pdf"
        self.assertEqual(self.ask("text", AAC, pages={AAC: elsewhere})[0], EXIT_UPSTREAM)


class TestSearch(TribunalCase):
    def test_words_and_days_are_passed_on(self) -> None:
        code, rows, err = self.ask("search", "Kites", "--kind", "administrative-appeals", "--from", "20310101", "--to", "2031-12-31", "--limit", "3")
        self.assertEqual((code, rows[0]["id"], rows[0]["decision_date"], rows[0]["fetch"]), (0, "[2031] UKUT 104 (AAC)", "2031-12-04", f"fazan law uk-tribunals text {AAC}"))
        sent = self.requests[0].url.params
        self.assertEqual((sent["q"], sent["count"], sent["filter_tribunal_decision_decision_date"]), ("Kites", "3", "from:2031-01-01,to:2031-12-31"))
        self.assertEqual(sent.get_list("filter_document_type[]"), ["utaac_decision"])
        self.assertIn("some are wrong", err)
        self.ask("search", "--from", "20310101")
        self.assertEqual(self.requests[0].url.params["order"], "-tribunal_decision_decision_date")
        self.assertNotIn("cma_case", self.requests[0].url.params.get_list("filter_document_type[]"))
        self.ask("search", "Kite")
        self.assertIn("cma_case", self.requests[0].url.params.get_list("filter_document_type[]"))

    def test_what_the_source_cannot_do_is_refused_and_not_sent(self) -> None:
        for argv in (["x", "--kind", "cma", "--from", "20310101"], [""], ["x", "--limit", "0"], ["x", "--limit", "5000"], ["x", "--from", "20311301"], ["x", "--from", "20320101", "--to", "20310101"]):
            self.assertEqual((self.ask("search", *argv)[0], self.requests), (EXIT_USAGE, []), argv)

    def test_nothing_found_and_no_answer_differ(self) -> None:
        code, _, err = self.ask("search", "submarine")
        self.assertEqual(code, EXIT_NOT_FOUND)
        self.assertIn("does not show that no decision exists", err)
        for answer in (httpx.Response(422), httpx.Response(200, text="<html>"), httpx.Response(200, json=[])):
            self.assertEqual(self.ask("search", "Kites", search=answer)[0], EXIT_UPSTREAM)


class TestRouting(EsCase):
    def test_numbers_and_addresses_lead_to_the_command(self) -> None:
        for number in ("[2031] UKUT 104 (AAC)", "[2031] UKUT 00104 (TCC)", "[2031] EAT 14", "2499991/2030", "UKEAT/0999/16/JOJ", "UA-2030-000777-PIP", "AS/12/10/99999", "HAV/00MW/LDC/2030/0004"):
            self.assertIn("fazan law uk-tribunals text", sources.find(number)[0]["use"], number)
        for kind in uk_tribunals.KINDS.values():
            self.assertEqual(sources.find(f"https://www.gov.uk/{kind.folder}/a-v-b")[0]["use"], f"fazan law uk-tribunals text /{kind.folder}/a-v-b")
        self.assertEqual(sources.find("https://www.gov.uk/browse/benefits")[0]["answer"], "GENERIC")
        for number in ("[2031] UKSC 5", "[2031] UKUT 12 (IAC)", "[2031] EWCA Civ 7"):
            self.assertEqual(sources.find(number)[0]["answer"], "PERSON", number)
        for body in ("Employment Tribunal", "CMA", "Employment Appeal Tribunal"):
            self.assertIn("uk-tribunals search", sources.find(body)[0]["use"], body)
        self.assertEqual({r["answer"] for r in sources.find("Upper Tribunal")}, {"TOOL", "PERSON"})
        self.assertEqual(sources.find("https://caselaw.nationalarchives.gov.uk/uksc/2031/5")[0]["answer"], "PERSON")


class TestSpeaker(EsCase):
    def test_headings_of_uk_tribunals_tell_who_speaks(self) -> None:
        def told(heading: str) -> bool:
            text = f"{heading}\nThe kite flew away."
            return bool(doubts.of_speaker(text, [text.count("\n")], "x", "The tribunal held this"))

        for heading in ("The Respondents’ Submissions", "Appellant's submissions", "The Claimant’s Case", "Grounds of Appeal", "The grounds of appeal and the parties’ submissions", "SUMMARY", "SUMMARY OF DECISION"):
            self.assertTrue(told(heading), heading)
            for court in ("Discussion and conclusions", "HIS HONOUR JUDGE INVENTED", "THE HONOURABLE MR JUSTICE KITE", "REASONS FOR DECISION", "4. Analysis", "Disposal"):
                self.assertFalse(told(f"{heading}\nWords.\n{court}"), f"{heading} / {court}")
        # lines of a paragraph that was broken by the PDF
        for line in ("respondent’s submissions were made too late, and the", "submissions that it had received from the", "Summary"):
            self.assertFalse(told(line), line)


class TestRecord(TribunalCase):
    def test_it_asks_slowly(self) -> None:
        with mock.patch.object(uk_tribunals, "cached_get", side_effect=SystemExit(4)) as get:
            self.ask("text", AAC)
        self.assertGreaterEqual(get.call_args.kwargs["min_interval_s"], 1.0)
        json.dumps(PAGES)
