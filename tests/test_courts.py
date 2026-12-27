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


class TestHongKong(CourtCase):
    country = "hk"
    BODY = (
        '<p><a href="/x.htm">Press Summary (English)</a></p><p>FACV No. 91 of 2024</p><p>[2024] HKCFA 901</p><p>IN THE COURT OF FINAL APPEAL</p>'
        "<table><tr><td>Date of Hearing:</td><td>28 November 2023</td></tr><tr><td>Date of Judgment:</td><td>5 January 2024</td></tr></table>"
        "<p>Chief Justice Kite:</p><p>1. The kite belongs to the person who holds the string.</p>{}"
    )
    DISSENT = "<p>Mr Justice Wind PJ (dissenting):</p><p>2. The kite belongs to nobody at all once it flies.</p><p>Chief Justice Kite:</p><p>3. By a majority the appeal is dismissed.</p>"

    def page(self, body: str, title: str = "FACV91/2024 KITE v. STRING") -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/html;charset=UTF-8"}, text=f'<html><head><title>{title}</title></head><body><form name="search_body"><table><tr><td>{body}</td></tr></table></form></body></html>')

    def site(self, body: str, known: tuple[str, ...] = ("[2024] HKCFA 901", courts.HK_EXAMPLE), **more: str) -> Any:
        def answer(request: httpx.Request) -> httpx.Response:
            if "jud_search_ncn" not in request.url.path:
                return self.page(body, **more)
            found = request.url.params["ncnValue"] in known and request.url.params.get("selDatabase") == "JU"
            script = '<script>window.location.href="https://legalref.judiciary.hk/lrs/common/ju/ju_frame.jsp?DIS=91&currpage=T";</script>' if found else ""
            return httpx.Response(200, headers={"content-type": "text/html"}, text=f"<html><head><title>Legal Reference System</title>{script}</head><body></body></html>")
        return answer

    def test_a_judgment_is_saved_by_citation_or_page(self) -> None:
        for asked in ("[2024] HKCFA 901", "2024 hkcfa 901", "DIS=91", "https://legalref.judiciary.hk/lrs/common/ju/ju_frame.jsp?DIS=91&currpage=T"):
            with self.subTest(asked):
                code, rows, err = self.ask(asked, self.site(self.BODY.format("")))
                self.assertEqual((code, len(rows)), (0, 2), err)
                r = rows[1]
                self.assertEqual((r["id"], r["kind"], r["jurisdiction"], r["decision_date"], r["file_numbers"], r["language"]), ("[2024] HKCFA 901", "judgment", "hk", "2024-01-05", "FACV 91/2024", "English"))
        self.assertNotIn("Press Summary", self.saved())
        self.assertEqual((self.check("The kite belongs to the person who holds the string")["result"], self.check("The kite belongs to the person who cuts the string")["result"]), ("passed", "blocked"))

    def test_a_dissent_is_set_apart_and_the_majority_is_not(self) -> None:
        self.ask("[2024] HKCFA 901", self.site(self.BODY.format(self.DISSENT)))
        self.assertIn("Separate opinion", " ".join(self.check("The kite belongs to nobody at all once it flies")["warnings"]))
        for own in ("The kite belongs to the person who holds the string", "By a majority the appeal is dismissed"):
            self.assertNotIn("Separate opinion", " ".join(self.check(own)["warnings"]))
        _, _, err = self.ask("[2024] HKCFA 901", self.site(self.BODY.format("<p>2. The court is divided, by a majority.</p>")))
        self.assertIn("does not mark which judge", err)

    def test_the_empty_page_means_nothing_found_only_when_the_site_finds_another(self) -> None:
        self.assertIn("does not show that there is none", self.refused("[2024] HKCFA 902", self.site("x"), EXIT_NOT_FOUND))
        self.assertIn("finds no citation at all", self.refused("[2024] HKCFA 902", self.site("x", known=()), EXIT_UPSTREAM))

    def test_the_days(self) -> None:
        for lines, day in (
            (["Dates of hearing: 23 & 24 February 1993", "Date of judgment: 24 February 1993", "Date of reasons handed down: 25 June 1993"], "1993-02-24"), (["Date of Hearing: | 3 May 2020"], ""),
            (["Date of Reasons for Judgment: | 9 May 2020"], "2020-05-09"), (["聆訊日期: | 2018年8月3日", "判案書日期: | 2019年1月14日"], "2019-01-14"), (["Date of Hearing and Judgment: 4 May 2020"], "2020-05-04"),
        ):
            with self.subTest(lines):
                self.assertEqual(courts._hk_day(lines), day)

    def test_what_does_not_prove_itself_is_not_saved(self) -> None:
        whole = self.BODY.format("")
        for body in (whole.replace("HKCFA 901", "HKCFA 902"), whole.replace("Date of Judgment", "Date of Filing"), whole.replace("January 2024", "January 2014"), ""):
            self.refused("[2024] HKCFA 901", self.site(body), EXIT_NOT_FOUND)
        self.refused("[2024] HKCFA 901", httpx.Response(500, text="<html>x</html>"), EXIT_UPSTREAM)
        self.refused("[2024] EWCA 1", self.site(whole), EXIT_USAGE)

    def test_search(self) -> None:
        row = (
            '<table><tr><td><div class="container-fluid"><div class="row"><div class="col-md-6"><a href="javascript:judpop1(\'x?\'+temp91);" class="searchfont result-caseno"><u>CACV91/2020</u></a></div>'
            '<div class="col-md-4"><span>Date</span>: 24/02/2021</div></div><div class="col-md-12">KITE v. STRING</div></div></td></tr></table>'
        )
        page = lambda told, rows: httpx.Response(200, headers={"content-type": "text/html"}, text=f"<html><body><p>Print Result: {told}</p>{rows}</body></html>")  # noqa: E731
        code, rows, err = self.find("kite", page("1 found", row))
        self.assertEqual((code, rows[0]["id"], rows[0]["decision_date"], rows[0]["title"], rows[0]["fetch"]), (0, "CACV91/2020", "2021-02-24", "KITE v. STRING", 'fazan law courts text hk "DIS=91"'), err)
        self.find('"adverse kite"', page("1 found", row))
        asked = self.requests[0].url.params
        self.assertEqual((asked["txtSearch"], asked["txtselectopt"]), ('"adverse kite"', "11"))  # with 1 the site takes a phrase for loose words
        self.find("adverse kite", page("1 found", row))
        self.assertEqual(self.requests[0].url.params["txtselectopt"], "1")  # and with 11 loose words for a phrase
        self.assertEqual(self.find('"adverse kite" string', page("1 found", row))[0], EXIT_USAGE)
        self.assertEqual(self.find("kite", page("0 found", "<p>No Record Found</p>"))[0], EXIT_NOT_FOUND)
        self.assertEqual(self.find("kite", page("7 found", row))[0], EXIT_UPSTREAM)
        self.assertEqual(self.find("kite", page("1 found", row), "--from", "20200101")[0], EXIT_USAGE)


class TestShared(unittest.TestCase):
    def test_the_checker_knows_the_headings(self) -> None:
        self.assertTrue(all(doubts._by_party(h) and not doubts._by_court(h) for h in (courts.BELOW, courts.UNMARKED, courts.SEPARATE)))
        self.assertTrue(doubts._by_court(courts.OWN) and not doubts._by_party(courts.OWN))

    def test_find_knows_the_numbers(self) -> None:
        for number, use in (
            ("NJA 2020 s. 397", 'text se "NJA 2020 S. 397"'), ("AD 2022 nr 55", 'text se "AD 2022 NR 55"'),
            ('[2024] HKCFA 1', 'text hk "[2024] HKCFA 1"'),
            ('https://legalref.judiciary.hk/lrs/common/ju/ju_frame.jsp?DIS=91&currpage=T', 'text hk DIS=91'),
        ):
            self.assertEqual(sources.find(number)[0]["use"], f"fazan law courts {use}")
