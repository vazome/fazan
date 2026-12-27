"""Offline tests for fazan/courts.py, on small invented decisions in the form of each court's site."""
from __future__ import annotations

import json
from typing import Any
import unittest

import httpx

from fazan import courts, doubts, evidence, recheck, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase


class CourtCase(EsCase):
    country = ""

    def ask(self, number: str, serve: Any) -> tuple[int, list[dict], str]:
        return self.run_cli(["courts", "text", self.country, number], serve if callable(serve) else lambda request: serve)

    def find(self, words: str, serve: Any, *more: str) -> tuple[int, list[dict], str]:
        return self.run_cli(["courts", "search", self.country, words, *more], serve if callable(serve) else lambda request: serve)

    def saved(self) -> str:
        return evidence.read_source(next(self.out.glob("*.md")))[0]

    def check(self, quote: str, said: str = "The court held") -> dict:
        path, source = self.out.parent / "answer.md", next(self.out.glob("*.md"))
        path.write_text(f'{said}: "{quote}" [decision](out/{source.name}).\n')
        return evidence.verify(path, {}, general=True)

    def refused(self, number: str, serve: Any, code: int) -> str:
        found, rows, err = self.ask(number, serve)
        self.assertEqual((found, rows, self.out.exists()), (code, [], False), err)
        return err


class TestSweden(CourtCase):
    country = "se"
    ID = "11111111-2222-3333-4444-555555555555"
    REPORT = (
        "<p>Granköpings tingsrätt</p><p>Tingsrätten (rådmannen A.B.) anförde i dom den 3 mars 2019 följande.</p><p>DOMSKÄL</p><p>Den som håller i snöret äger draken enligt tingsrätten.</p>"
        "<p>Högsta domstolen</p><p>Föredraganden, justitiesekreteraren C.D., föreslog i betänkande att HD skulle meddela följande dom.</p><p>Draken tillhör vinden enligt förslaget.</p>"
        "<p>HD (justitieråden E.F. och G.H., referent) meddelade den 3 april 2020 följande dom.</p><p>DOMSKÄL</p><p>1. Draken till­hör den som har byggt den, även när snöret brister.</p>"
        "<p>Justitierådet I.J. var skiljaktig och anförde följande.</p><p>Draken tillhör ingen alls när snöret brister.</p>"
    )

    def record(self, **more: Any) -> dict[str, Any]:
        return {
            "id": self.ID, "domstol": {"domstolKod": "HDO", "domstolNamn": "Högsta domstolen"}, "avgorandedatum": "2020-04-03", "malNummerLista": ["B 91-19"], "referatNummerLista": ["NJA 2020 s. 901", "NJA 2020:91"],
            "publiceringsform": "REFERAT", "typ": "PREJUDIKAT", "innehall": self.REPORT + "<p>Mål nr: B 91-19.</p>", "sammanfattning": "En drake slet sig.", "bilagaLista": [], **more,
        }

    def serve(self, *records: dict[str, Any], total: int | None = None) -> Any:
        def answer(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/sok"):
                return httpx.Response(200, json={"total": len(records) if total is None else total, "publiceringLista": list(records)})
            if request.url.path.endswith("/publiceringar"):
                return httpx.Response(200, json=list(records))
            return httpx.Response(200, json=records[0]) if records else httpx.Response(200, text="")
        return answer

    def test_a_report_is_saved_by_each_of_its_numbers(self) -> None:
        for asked in ("NJA 2020 s. 901", "nja 2020 s 901", "NJA 2020 s.901", "NJA 2020:91", "B 91-19", "mål nr B 91-19", self.ID):
            with self.subTest(asked):
                code, rows, err = self.ask(asked, self.serve(self.record()))
                self.assertEqual((code, [r["format"] for r in rows]), (0, ["json", "markdown_from_json"]), err)
                r = rows[1]
                self.assertEqual((r["id"], r["kind"], r["official"], r["jurisdiction"], r["decision_date"], r["court"], r["identity"]), ("NJA 2020 s. 901", "judgment", True, "se", "2020-04-03", "Högsta domstolen", "confirmed"))
        self.assertIn("note, not law] Summary: En drake", self.saved())
        self.assertEqual(recheck.fresh_command(evidence.read_source(next(self.out.glob("*.md")))[1]), ["law", "courts", "text", "se", self.ID])

    def test_the_words_of_a_court_below_are_never_taken_for_the_deciding_courts(self) -> None:
        self.ask("NJA 2020 s. 901", self.serve(self.record()))
        good = self.check("Draken tillhör den som har byggt den, även när snöret brister")
        self.assertEqual((good["result"], [w for w in good["warnings"] if "own" in w]), ("passed", []))
        self.assertEqual(self.check("Draken tillhör den som har köpt den, även när snöret brister")["result"], "blocked")
        for quote, heading in (("Den som håller i snöret äger draken enligt tingsrätten", "Court below"), ("Draken tillhör vinden enligt förslaget", "Court below"), ("Draken tillhör ingen alls när snöret brister", "Separate opinion")):
            with self.subTest(quote):
                self.assertIn(heading, " ".join(self.check(quote)["warnings"]))
        self.assertNotIn("Court below", " ".join(self.check("Den som håller i snöret äger draken enligt tingsrätten", "The district court held")["warnings"]))

    def test_the_administrative_court_speaks_first_and_the_courts_below_last(self) -> None:
        lines = ["Bakgrund", "1. En drake fastnade.", "I avgörandet deltog justitieråden A och B (skiljaktig).", "Justitierådet B var skiljaktig och anförde följande.", "Nej.", "Kammarrätten i Granköping (2019-01-02, C):", "Draken är fri."]
        self.assertEqual(courts._se_speakers(lines, "HFD"), [courts.OWN, *lines[:3], courts.SEPARATE, *lines[3:5], courts.BELOW, *lines[5:]])
        self.assertEqual(courts._se_speakers([*lines[:3], *lines[5:]], "HFD"), [courts.OWN, *lines[:3], courts.BELOW, *lines[5:]])
        older = ["Länsrätten yttrade: nej.", "Regeringsrätten (2005-10-19, A, B) yttrade: ja."]
        self.assertEqual(courts._se_speakers(older, "REGR"), [courts.BELOW, older[0], courts.OWN, older[1]])

    def test_a_report_that_does_not_tell_who_speaks_says_so(self) -> None:
        body = "<p>Förbundet menar att draken är fri.</p><p>Arbetsdomstolen finner att draken är bunden vid snöret.</p>"
        _, _, err = self.ask("AD 2020 nr 91", self.serve(self.record(domstol={"domstolKod": "ADO", "domstolNamn": "Arbetsdomstolen"}, referatNummerLista=["AD 2020 nr 91"], innehall=body)))
        self.assertIn("could not be read where the deciding court begins", err)
        self.assertIn("names none of its numbers", err)
        told = self.check("Förbundet menar att draken är fri")
        self.assertIn("Speaker not marked", " ".join(told["warnings"]))
        self.assertIn("does not clearly name itself", " ".join(told["warnings"]))

    def test_the_decisions_that_only_cite_a_number_are_not_the_decision(self) -> None:
        other = self.record(id="99999999-2222-3333-4444-555555555555", referatNummerLista=["NJA 2020 s. 990"], innehall="<p>Se NJA 2020 s. 901.</p>")
        self.assertIn("does not show that there is none", self.refused("NJA 2020 s. 901", self.serve(other), EXIT_NOT_FOUND))
        err = self.refused("B 91-19", self.serve(self.record(), self.record(id=other["id"], publiceringsform="DOM_ELLER_BESLUT")), EXIT_USAGE)
        self.assertIn(f'ask with "{other["id"]}"', err)

    def test_a_broken_answer_is_never_a_missing_decision(self) -> None:
        for page in (httpx.Response(500, text="x"), httpx.Response(200, text="<html>Underhåll</html>"), httpx.Response(200, json={"total": 3, "publiceringLista": []}), httpx.Response(200, json={"fel": 1})):
            self.refused("NJA 2020 s. 901", page, EXIT_UPSTREAM)
        self.refused(self.ID, self.serve(), EXIT_NOT_FOUND)
        self.refused("NJA 2020 s. 901", self.serve(self.record(innehall="")), EXIT_NOT_FOUND)
        self.refused("NJA 2020", self.serve(), EXIT_USAGE)

    def test_search(self) -> None:
        code, rows, err = self.find('drake "brustet snöre"', self.serve(self.record(), total=7), "--from", "20200101", "--to", "20201231")
        self.assertEqual((code, rows[0]["id"], rows[0]["fetch"]), (0, "NJA 2020 s. 901", 'fazan law courts text se "NJA 2020 s. 901"'), err)
        sent = json.loads(self.requests[0].content)
        self.assertEqual((sent["sokfras"]["andLista"], sent["sokfras"]["exaktFras"], sent["filter"]), (["drake"], "brustet snöre", {"intervall": {"fromDatum": "2020-01-01", "toDatum": "2020-12-31"}}))
        self.assertIn("7 found, 1 shown", err)
        self.assertEqual(self.find("drake", self.serve())[0], EXIT_NOT_FOUND)
        self.assertEqual(self.find("drake", self.serve(self.record()), "--from", "20210101")[0], EXIT_UPSTREAM)
        self.assertEqual(self.find("drak*", self.serve())[0], EXIT_USAGE)


class TestShared(unittest.TestCase):
    def test_the_checker_knows_the_headings(self) -> None:
        self.assertTrue(all(doubts._by_party(h) and not doubts._by_court(h) for h in (courts.BELOW, courts.UNMARKED, courts.SEPARATE)))
        self.assertTrue(doubts._by_court(courts.OWN) and not doubts._by_party(courts.OWN))

    def test_find_knows_the_numbers(self) -> None:
        for number, use in (("NJA 2020 s. 397", 'text se "NJA 2020 S. 397"'), ("AD 2022 nr 55", 'text se "AD 2022 NR 55"')):
            self.assertEqual(sources.find(number)[0]["use"], f"fazan law courts {use}")
