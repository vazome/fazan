"""Offline tests for fazan/efta_court.py, on invented cases in the form of the court's own site."""
from __future__ import annotations

import subprocess
from unittest import mock

import httpx

from fazan import _law, evidence, recheck, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase

TEXT = (
    "JUDGMENT OF THE COURT\n9 February 2021*\n(Kites – Directive 2004/38/EC of 29 April 2004 – String)\n\nIn Case E-901/20,\n\nREQUEST to the Court by a court of Norway, in the case between\nA Kite and The Wind, see Case E-5/04\n\n"
    "The EFTA Court gives the following\n\nJudgment\n\n40 The Kite argues that the wind has to pay.\n\n41 Whoever holds the string of a kite answers for the kite.\n"
)


def case(id: str, ref: str, *documents: str, day: str | None = "2021-02-09") -> dict:
    return {"id": id, "ref": ref, "parties": "A Kite v The Wind", "status": "Decided", "type": "Advisory Opinion", "judgmentDate": day, "documents": list(documents)}


def file(id: str, kind: str = "Judgment", language: str = "English") -> dict:
    return {"id": id, "title": f"901/20 {kind}", "docType": kind, "language": language, "date": "2013-04-02", "file": f"https://back.example/storage/imports/{id.replace('-', '')}.pdf"}


CASES = [case("c-1", "E-901/20", "d-1", "d-2", "d-3", "d-9"), case("c-2", "E-902/20", "d-4", "d-5"), case("c-3", "E-903/20"), case("c-4", "Joined Cases E-903/20 and E-904/20", "d-6"), case("c-5", "E-905/20", day=None), case("c-6", "E-901/20 COSTS", "d-7")]
FILES = [file("d-1"), file("d-2", "Press Release"), file("d-3", "Report for the Hearing"), file("d-4"), file("d-5", "Order of the Court"), file("d-6"), file("d-7", "Order of the Court"), file("d-9", language="Norwegian")]


class TestEfta(EsCase):
    def ask(self, *argv: str, text: str = TEXT, pdf: httpx.Response | None = None, cases: httpx.Response | None = None, found: object = ()) -> tuple[int, list[dict], str]:
        def serve(request: httpx.Request) -> httpx.Response:
            if request.url.host == "api.eftacourt.int":
                name = request.url.path.removeprefix("/api/")
                return {"cases": cases or httpx.Response(200, json=CASES), "downloads": httpx.Response(200, json=FILES), "search/documents": httpx.Response(200, json=found)}[name]
            self.assertEqual(request.url.host, "eftacourt.int")
            return pdf or httpx.Response(200, content=b"%PDF-1.7 x", headers={"content-type": "application/pdf"})

        with mock.patch.object(_law, "pdf_text", return_value=text), mock.patch.object(_law, "told_scans", return_value={}):
            return self.run_cli(["efta-court", *argv], serve)

    def test_a_decision_is_saved_with_what_proves_it(self) -> None:
        for asked in ("E-901/20", "e-901/20", "https://eftacourt.int/cases/c-1"):
            with self.subTest(asked):
                code, rows, err = self.ask("text", asked)
                self.assertEqual((code, [r["format"] for r in rows]), (0, ["pdf", "markdown_from_pdf"]), err)
                r = rows[1]
                self.assertEqual((r["id"], r["kind"], r["official"], r["type"], r["decision_date"], r["language"], r["document"]), ("E-901/20", "judgment", True, "Judgment", "2021-02-09", "English", "d-1"))
        self.assertIn("/files/d1.pdf/", str(self.requests[-1].url))
        name = next(self.out.glob("*.md")).name
        path = self.out.parent / "answer.md"
        for quote, result in (("Whoever holds the string of a kite answers for the kite", "passed"), ("Whoever cuts the string of a kite answers for the kite", "blocked")):
            path.write_text(f'The Court held: "{quote}" [E-901/20](out/{name}).\n')
            self.assertEqual(evidence.verify(path, {}, general=True)["result"], result)
        self.assertEqual(recheck.fresh_command(evidence.read_source(next(self.out.glob("*.md")))[1])[:3], ["law", "efta-court", "text"])

    def test_a_case_with_several_decisions_has_to_be_chosen(self) -> None:
        code, rows, err = self.ask("text", "E-902/20")
        self.assertEqual((code, [r["document"] for r in rows], self.out.exists()), (EXIT_USAGE, ["d-4", "d-5"], False))
        self.assertIn("--document", err)
        self.assertEqual(self.ask("text", "E-902/20", "--document", "d-5", text=TEXT.replace("901/20", "902/20"))[0], 0)
        self.assertEqual(self.ask("text", "E-901/20", "--document", "d-2")[0], EXIT_NOT_FOUND)  # a press release is never given as the decision

    def test_joined_cases_and_what_the_site_does_not_have(self) -> None:
        code, rows, err = self.ask("text", "E-903/20", text=TEXT.replace("Case E-901/20", "Joined Cases E-903/20 and E-904/20"))
        self.assertEqual((code, rows[1]["file_numbers"]), (0, "E-903/20, E-904/20"), err)
        for asked, told in (("E-905/20", "no decision in it"), ("E-999/20", "has no case")):
            code, rows, err = self.ask("text", asked)
            self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
            self.assertIn(told, err)
        self.assertIn("English, Norwegian", self.ask("text", "E-901/20", "--lang", "de")[2])

    def test_a_pdf_that_does_not_prove_itself_is_not_saved(self) -> None:
        for name, text in {
            "another case": TEXT.replace("Case E-901/20", "Case E-902/20"), "only cited": TEXT.replace("Case E-901/20", "Case E-902/20").replace("E-5/04", "E-901/20"), "no title": TEXT.replace("JUDGMENT OF THE COURT", "Press release 1/21"),
            "no day": TEXT.replace("9 February 2021*\n", "").replace("29 April 2004", "2004"), "no court": TEXT.replace("EFTA", "Kite"), "scan": "",
        }.items():
            with self.subTest(name):
                code, rows, err = self.ask("text", "E-901/20", text=text)
                self.assertEqual((code, rows, self.out.exists()), (EXIT_NOT_FOUND, [], False), err)
        code, rows, err = self.ask("text", "E-901/20", text=TEXT.replace("9 February 2021*", "8 February 2021"))
        self.assertIn("WARNING: the PDF is dated 2021-02-08", err)

    def test_the_languages_of_the_court(self) -> None:
        head = {"is": "DÓMUR DÓMSTÓLSINS\n21. desember 2017*\n(Flugdrekar)\nMál E-901/20,\n", "no": "DOMSTOLENS DOM\n21. desember 2017\n(Drager)\nI sak E-901/20,\n", "de": "URTEIL DES GERICHTSHOFS\n21. Dezember 2017\n(Drachen)\nIn der Rechtssache E-901/20,\n"}
        names = {"is": "Icelandic", "no": "Norwegian", "de": "German"}
        for lang, words in head.items():
            files = [{**file("d-1", language=names[lang])}]
            with mock.patch.dict(globals(), {"FILES": files}):
                code, rows, err = self.ask("text", "E-901/20", "--lang", lang, text=words + "EFTA " + "Flugdreki. " * 40)
            self.assertEqual((code, rows and rows[1]["decision_date"]), (0, "2017-12-21"), err)

    def test_a_pdf_without_a_setting_for_its_layers_is_read(self) -> None:
        for told, text in ((b"Syntax Error: Expected the default config, but wasn't able to find it, or it isn't a Dictionary", "kite"), (b"Syntax Error: Unknown font tag 'F1'", "")):
            with mock.patch.object(_law.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"kite", told)):
                self.assertEqual(_law.pdftotext("-", body=b"x")[0], text)

    def test_a_failure_or_another_shape_is_never_not_found(self) -> None:
        for n, answer in enumerate((httpx.Response(500), httpx.Response(404, text="x"), httpx.Response(200, json=[]), httpx.Response(200, json={"a": 1}), httpx.Response(200, json=[{"id": 1}]), httpx.Response(200, text="<html>"))):
            self.assertEqual(self.ask("text", "E-901/20", cases=answer)[:2], (EXIT_UPSTREAM, []), n)
        self.assertEqual(self.ask("text", "E-901/20", pdf=httpx.Response(404, text="x"))[0], EXIT_UPSTREAM)
        self.assertEqual(self.ask("text", "C-901/20")[0], EXIT_USAGE)

    def test_the_search_lists_decisions_only(self) -> None:
        code, rows, err = self.ask("search", "kite string", found=["d-1", "d-2", "d-3"])
        self.assertEqual((code, [(r["id"], r["document"]) for r in rows]), (0, [("E-901/20", "d-1")]), err)
        self.assertEqual(self.ask("search", "kite", found=["d-2"])[0], EXIT_NOT_FOUND)
        self.assertEqual(self.ask("search", "kite", found={"error": 1})[0], EXIT_UPSTREAM)

    def test_find_names_the_command(self) -> None:
        self.assertEqual(sources.find("E-1/20")[0]["use"], 'fazan law efta-court text "E-1/20"')
        self.assertEqual(sources.find("https://eftacourt.int/cases/c-wp-6553")[0]["use"], "fazan law efta-court text https://eftacourt.int/cases/c-wp-6553")
