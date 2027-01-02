"""Offline tests for fazan/courts.py, on small invented decisions in the form of each court's site."""
from __future__ import annotations

import contextlib
from dataclasses import replace
import io
import json
import re
from typing import Any
from unittest import mock
import unittest

import httpx

from fazan import const_courts, courts, doubts, evidence, hk_courts, jp_courts, law, recheck, se_courts, sources, us_ny_courts, wipo_panels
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
        path.write_text(f'{said}: "{quote}" [decision](out/{source.name}).\n', encoding="utf-8")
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
        self.assertEqual(se_courts._se_speakers(lines, "HFD"), [const_courts.OWN, *lines[:3], const_courts.SEPARATE, *lines[3:5], const_courts.BELOW, *lines[5:]])
        self.assertEqual(se_courts._se_speakers([*lines[:3], *lines[5:]], "HFD"), [const_courts.OWN, *lines[:3], const_courts.BELOW, *lines[5:]])
        older = ["Länsrätten yttrade: nej.", "Regeringsrätten (2005-10-19, A, B) yttrade: ja."]
        self.assertEqual(se_courts._se_speakers(older, "REGR"), [const_courts.BELOW, older[0], const_courts.OWN, older[1]])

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

    def site(self, body: str, known: tuple[str, ...] = ("[2024] HKCFA 901", hk_courts.HK_EXAMPLE), **more: str) -> Any:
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
                self.assertEqual(hk_courts._hk_day(lines), day)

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


class TestEstonia(CourtCase):
    country = "ee"
    BODY = (
        "<p>RIIGIKOHUS<br>TSIVIILKOLLEEGIUM</p><p>KOHTUOTSUS<br>Eesti Vabariigi nimel</p><table><tr><td>Kohtuasja number</td><td>2-21-901</td></tr><tr><td>Otsuse kuupäev</td><td>Tartu, 16. detsember 2024</td></tr></table>"
        "<p>MENETLUSOSALISTE PÕHJENDUSED</p><p>3. Hageja leiab, et lohe kuulub tuulele ja mitte kellelegi teisele.</p><p>KOLLEEGIUMI SEISUKOHT</p><p>4. Lohe kuulub isikule, kes hoiab nööri käes.</p>"
    )
    CASE = "".join(f"<tr><td>{day}</td><td><a>{number}</a></td><td>{what}</td><td>{file}</td></tr>" for day, number, what, file in (("16.12.2024", "2-21-901/59", "Eriarvamus - Mari Maasikas", 9), ("16.12.2024", "2-21-901/58", "Kohtuotsus", 8)))

    def page(self, body: str, title: str = "2-21-901/58") -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=f'<html><head><meta name="description" content="LahendiDokument"><title>{title}</title></head><body><div id="print_nupp">Prindi</div><div>{body}</div></body></html>')

    def case(self) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=f'<html><body><div class="lahendi-erivaade__grupp"><table><tbody>{self.CASE}</tbody></table></div></body></html>')

    def test_a_ruling_is_saved_with_what_proves_it(self) -> None:
        for asked in ("2-21-901/58", "nr 2-21-901/58", "https://rikos.rik.ee/?asjaNr=2-21-901/58", "https://www.riigikohus.ee/et/lahendid/?asjaNr=2-21-901/58"):
            with self.subTest(asked):
                code, rows, err = self.ask(asked, self.page(self.BODY))
                self.assertEqual((code, len(rows)), (0, 2), err)
                self.assertEqual((rows[1]["id"], rows[1]["type"], rows[1]["jurisdiction"], rows[1]["decision_date"], rows[1]["kind"]), ("2-21-901/58", "Kohtuotsus", "ee", "2024-12-16", "judgment"))
        good = self.check("Lohe kuulub isikule, kes hoiab nööri käes")
        self.assertEqual((good["result"], [w for w in good["warnings"] if "own" in w]), ("passed", []))
        self.assertEqual(self.check("Lohe kuulub isikule, kes lõikab nööri läbi")["result"], "blocked")
        self.assertIn("PÕHJENDUSED", " ".join(self.check("lohe kuulub tuulele ja mitte kellelegi teisele")["warnings"]))

    def test_the_opinion_of_a_judge_is_a_document_of_its_own_and_never_the_ruling(self) -> None:
        body = "<p>Riigikohtunik Mari Maasika eriarvamus kohtuasjas nr 2-21-901</p><p>1. Kolleegium kohaldas valesti 22. jaanuari 2013. a määrust, sest lohe on vaba.</p>"
        code, rows, err = self.ask("2-21-901/59", lambda request: self.case() if request.url.params["asjaNr"] == "2-21-901" else self.page(body, "2-21-901/59"))
        self.assertEqual((code, rows[1]["type"], rows[1]["decision_date"]), (0, "Eriarvamus", "2024-12-16"), err)
        self.assertIn("Separate opinion", " ".join(self.check("Kolleegium kohaldas valesti")["warnings"]))
        _, _, err = self.ask("2-21-901/58", self.page(self.BODY + "<p>Eriarvamus 2-21-901/59</p>"))
        self.assertIn("opinions of their own: Eriarvamus 2-21-901/59", err)

    def test_a_case_with_several_documents_has_to_be_chosen(self) -> None:
        err = self.refused("2-21-901", self.case(), EXIT_USAGE)
        self.assertIn('Kohtuotsus of 2024-12-16 (ask with "2-21-901/58")', err)

    def test_an_old_case_whose_documents_all_have_its_number(self) -> None:
        """Only the number of the file tells the judgment from the opinions, and neither may be saved over the other."""
        def row(file: int, what: str) -> str:
            return f'<tr><td>12.07.2012</td><td><a>3-4-1-901-12</a></td><td>{what}</td><td>{file}</td></tr>'

        listed = httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=f'<html><body><div class="lahendi-erivaade__grupp"><table><tbody>{row(71, "Kohtuotsus")}{row(72, "Riigikohtunik Mari Maasika eriarvamus")}</tbody></table></div></body></html>')
        err = self.refused("3-4-1-901-12", listed, EXIT_USAGE)
        self.assertIn('Kohtuotsus of 2012-07-12 (ask with "3-4-1-901-12#71")', err)
        opinion = self.page("<p>Riigikohtunik Mari Maasika eriarvamus kohtuasjas nr 3-4-1-901-12</p><p>1. Riigikohtu üldkogu eksis, sest lohe on vaba.</p>", "3-4-1-901-12")
        code, rows, err = self.ask("3-4-1-901-12#72", lambda request: opinion if request.url.params.get("failObjektId") == "72" else listed)
        self.assertEqual((code, rows[1]["id"], rows[1]["type"], rows[1]["decision_date"]), (0, "3-4-1-901-12#72", "Eriarvamus", "2012-07-12"), err)
        self.assertIn("3-4-1-901-12_72", rows[1]["path"])

    def test_the_oldest_rulings_write_the_day_below_their_title(self) -> None:
        body = "<p>3-2-1-901-96</p><p>K O H T U O T S U S</p><p>Tartus, 27. septembril 1996. a.</p><p>Riigikohtu tsiviilkolleegium leidis, et 19. märtsil 1986. a. valmis lohe.</p>"
        code, rows, err = self.ask("3-2-1-901-96", self.page(body, "3-2-1-901-96"))
        self.assertEqual((code, rows[1]["decision_date"], rows[1]["type"]), (0, "1996-09-27", "Kohtuotsus"), err)

    def test_what_does_not_prove_itself_is_not_saved(self) -> None:
        self.refused("2-21-901/58", self.page(self.BODY, "2-21-902/58"), EXIT_NOT_FOUND)
        self.refused("2-21-901/58", self.page(self.BODY.replace("2-21-901", "2-21-902")), EXIT_NOT_FOUND)
        self.refused("2-21-901/58", self.page(self.BODY.replace("Otsuse kuupäev", "Istung")), EXIT_NOT_FOUND)
        self.refused("2-21-901/58", httpx.Response(200, text="<html><body>Hooldus</body></html>"), EXIT_UPSTREAM)
        self.refused("2-21-901/58", self.results(0, ""), EXIT_NOT_FOUND)
        self.refused("221901", self.page(self.BODY), EXIT_USAGE)

    def results(self, total: int, rows: str) -> httpx.Response:
        nothing = "" if total else "Antud otsing ei andud tulemusi."
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=f'<html><body><input name="asjaNr">{nothing}<table>{rows}</table><p>Tulemusi leiti kokku: {total}, lehe suurus: 25</p></body></html>')

    def test_search(self) -> None:
        row = "<tr><td>16.12.2024</td><td><a>2-21-901/58</a></td><td><b>Kohtuotsus</b> | Lohe</td><td>1</td></tr>"
        code, rows, err = self.find("lohe", self.results(1, row), "--from", "20240101")
        self.assertEqual((code, rows[0]["id"], rows[0]["decision_date"], self.requests[0].url.params["otsuseKpalgus"]), (0, "2-21-901/58", "2024-12-16", "01.01.2024"), err)
        self.assertEqual(self.find("lohe", self.results(0, ""))[0], EXIT_NOT_FOUND)
        self.assertEqual(self.find("lohe", self.results(3, row))[0], EXIT_UPSTREAM)
        self.assertEqual(self.find("lohe", self.results(1, row), "--from", "20250101")[0], EXIT_UPSTREAM)


class TestCzechSupremeCourt(CourtCase):
    country = "cz"
    PAGE, OTHER = "A" * 32, "B" * 32
    BODY = "<p>25 Cdo 901/2020</p><p>ROZSUDEK</p><p>Nejvyšší soud rozhodl takto:</p><p>Drak patří tomu, kdo drží provázek v ruce.</p><p>V Brně dne 19. ledna 2021</p>"

    def decision(self, body: str, name: str = "25 Cdo 901/2020", day: str = "01/19/2021", label: str = "Spisová značka", nth: int = 1) -> httpx.Response:
        rows = {"Soud": "Nejvyšší soud", "Datum rozhodnutí": day, label: name, "ECLI": f"ECLI:CZ:NS:2021:25.CDO.901.2020.{nth}", "Typ rozhodnutí": "Rozsudek", "Heslo": "Drak"}
        table = "".join(f"<tr><td>{k}:</td><td>{v}</td></tr>" for k, v in rows.items())
        return httpx.Response(200, headers={"content-type": "text/html; charset=UTF-8"}, text=f'<html><body><div class="tlacitko">Zpět</div><table id="box-table-a">{table}</table>{body}</body></html>')

    def results(self, *names: str, told: str = "") -> httpx.Response:
        rows = "".join(f'<a class="odk" href="/Judikatura/judikatura_ns.nsf/WebSearch/{n}?openDocument">{name}</a>' for n, name in zip((self.PAGE, self.OTHER), names))
        said = told or {0: "Nebyly nalezeny žádné výsledky vyhledávání.", 1: "Byl nalezen jeden výsledek vyhledávání."}.get(len(names), f"Výsledky 1 - {len(names)} z {len(names)} zobrazovaných dokumentů.")
        return httpx.Response(200, headers={"content-type": "text/html; charset=UTF-8"}, text=f"<html><body><p>{said}</p>{rows}</body></html>")

    def site(self, body: str, *names: str, **more: Any) -> Any:
        return lambda request: self.results(*(names or ("25 Cdo 901/2020",))) if "WebSearch1" in request.url.path else self.decision(body, nth=2 if self.OTHER in request.url.path else 1, **more)

    def test_a_decision_is_saved_by_each_of_its_names(self) -> None:
        for asked in ("25 Cdo 901/2020", "sp. zn. 25 Cdo 901/2020", "ECLI:CZ:NS:2021:25.CDO.901.2020.1", self.PAGE, f"https://rozhodnuti.nsoud.cz/Judikatura/judikatura_ns.nsf/WebSearch/{self.PAGE}?openDocument"):
            with self.subTest(asked):
                code, rows, err = self.ask(asked, self.site(self.BODY))
                self.assertEqual((code, len(rows)), (0, 2), err)
                r = rows[1]
                self.assertEqual((r["id"], r["ecli"], r["decision_date"], r["jurisdiction"], r["identity"], r["court"]), ("25 Cdo 901/2020", "ECLI:CZ:NS:2021:25.CDO.901.2020.1", "2021-01-19", "cz", "confirmed", "Nejvyšší soud"))
        self.assertIn("> [Nejvyšší soud note, not law] Heslo: Drak", self.saved())
        self.assertEqual((self.check("Drak patří tomu, kdo drží provázek v ruce")["result"], self.check("Drak patří tomu, kdo pustí provázek z ruky")["result"]), ("passed", "blocked"))

    def test_an_insolvency_case_has_another_label_and_spelling(self) -> None:
        body = self.BODY.replace("25 Cdo 901/2020", "29 NSČR 901/2020-B-1")
        code, rows, err = self.ask("29 NSČR 901/2020", self.site(body, "29 NSCR 901/2020", name="29 NSCR 901/2020", label="Senátní značka"))
        self.assertEqual((code, rows[1]["identity"]), (0, "confirmed"), err)

    def test_two_decisions_in_a_case_have_to_be_chosen(self) -> None:
        err = self.refused("25 Cdo 901/2020", self.site(self.BODY, "25 Cdo 901/2020", "25 Cdo 901/2020"), EXIT_USAGE)
        self.assertIn('ask with "ECLI:CZ:NS:2021:25.CDO.901.2020.2"', err)

    def test_what_does_not_prove_itself_is_not_saved(self) -> None:
        self.refused("25 Cdo 901/2020", self.results(), EXIT_NOT_FOUND)
        self.refused("25 Cdo 901/2020", self.results("25 Cdo 9012/2020"), EXIT_NOT_FOUND)
        self.refused("25 Cdo 901/2020", self.results(told="Údržba"), EXIT_UPSTREAM)
        self.refused("25 Cdo 901/2020", self.site(self.BODY, day=""), EXIT_NOT_FOUND)
        self.refused("25 Cdo 901/2020", httpx.Response(500, text="Field is too large"), EXIT_UPSTREAM)
        self.refused("25/2020", self.results(), EXIT_USAGE)
        _, rows, err = self.ask(self.PAGE, self.site("<p>Drak letí.</p>"))
        self.assertEqual(rows[1]["identity"], "unconfirmed")
        self.assertIn("not in the text of the decision", err)

    def test_search(self) -> None:
        code, rows, err = self.find('drak* "pustit provázek"', self.results("25 Cdo 901/2020"), "--from", "20200101", "--limit", "3")
        self.assertEqual((code, rows[0]["id"], rows[0]["fetch"]), (0, "25 Cdo 901/2020", f'fazan law courts text cz "{self.PAGE}"'), err)
        asked = self.requests[0].url.params
        self.assertEqual((asked["Query"], asked["Count"]), ('[datum_rozhodnuti]>=01.01.2020 AND ([ARozhodnutiRT]=(drak* AND "pustit provázek"))', "20"))
        self.assertEqual(self.find("drak", self.results())[0], EXIT_NOT_FOUND)


class TestCzechAdministrativeCourt(CourtCase):
    country = "cz-admin"
    TEXT = "<div>[OBRÁZEK]ČESKÁ REPUBLIKA</div><div>5 As 901/2020 - 45</div><p>Vymezení věci</p><p>Žalobce tvrdí, že drak je volný jako vítr.</p><p>Posouzení věci Nejvyšším správním soudem</p><p>Drak patří tomu, kdo drží provázek v ruce.</p><p>V Brně dne 16. listopadu 2021</p>"
    FORM = "".join(
        f'<input name="vyhledavaciSekce[0].vyhledavaciPodminka[2].vyhledavaciPodminkaHodnota[{n}].TechnickyNazev" value="{field}"><input name="vyhledavaciSekce[0].vyhledavaciPodminka[2].vyhledavaciPodminkaHodnota[{n}].{kind}" value="">'
        for n, (field, kind) in enumerate((("oznacenivecidelenesenat", "HodnotaText"), ("oznacenivecideleneporadovecislo", "HodnotaCislo"), ("oznacenivecidelenerok", "HodnotaCislo"), ("oznacenivecidelenecislojednaci", "HodnotaCislo"), ("textDokumentu", "HodnotaText")))
    )

    def site(self, *rows: tuple[str, str, str], text: str = "", detail: str = "5 As 901/2020- 45", total: int | None = None) -> Any:
        def page(body: str) -> httpx.Response:
            return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=f"<html><body>{body}</body></html>")

        def answer(request: httpx.Request) -> httpx.Response:
            if "DokumentDetail" in request.url.path:
                return page(f"<p>Soud (senát) : tříčlenný senát NSS Soudce zpravodaj : X ECLI : ECLI:CZ:NSS:2021:5.AS.901.2020.45 Právní věta : ne Datum vydání rozhodnutí : 16.11.2021 Druh dokumentu : Rozsudek Číslo jednací : {detail} Spisová značka : 5 As 901/2020 Datum : 16.11.2021</p>")
            if "DokumentOriginal" in request.url.path:
                return page(text or self.TEXT)
            if request.method == "GET":
                return page(f'<p>Hledání</p><form method="post">{self.FORM}</form>')
            found = "".join(f'<tr><td>1</td><td></td><td>16.11.2021</td><td>{name}</td><td>{court}</td><td>Rozsudek</td><td>zamítnuto</td><td><a href="/DokumentDetail/Index/{n}">x</a></td></tr>' for n, name, court in rows)
            return page(f"<p>Počet nalezených záznamů: {len(rows) if total is None else total}</p><table><tr><th>#</th><th>Datum</th></tr>{found}</table>")
        return answer

    ROW = ("91", "5 As 901/2020 - 45", "tříčlenný senát NSS")

    def test_a_decision_is_saved_by_each_of_its_names(self) -> None:
        for asked in ("5 As 901/2020 - 45", "čj. 5 As 901/2020-45", "5 As 901/2020", "ECLI:CZ:NSS:2021:5.AS.901.2020.45", "ID=91", "https://vyhledavac.nssoud.cz/DokumentDetail/Index/91"):
            with self.subTest(asked):
                code, rows, err = self.ask(asked, self.site(self.ROW))
                self.assertEqual((code, len(rows)), (0, 2), err)
                r = rows[1]
                self.assertEqual((r["id"], r["ecli"], r["decision_date"], r["jurisdiction"], r["court"]), ("5 As 901/2020 - 45", "ECLI:CZ:NSS:2021:5.AS.901.2020.45", "2021-11-16", "cz", "Nejvyšší správní soud (tříčlenný senát NSS)"))
        good = self.check("Drak patří tomu, kdo drží provázek v ruce")
        self.assertEqual((good["result"], [w for w in good["warnings"] if "own" in w]), ("passed", []))
        self.assertIn("Vymezení věci", " ".join(self.check("drak je volný jako vítr")["warnings"]))

    def test_the_register_is_compared_in_the_results(self) -> None:
        code, rows, err = self.ask("5 As 901/2020 - 45", self.site(("90", "5 Afs 901/2020 - 45", "tříčlenný senát NSS"), self.ROW))
        self.assertEqual((code, rows[1]["id"]), (0, "5 As 901/2020 - 45"), err)
        self.refused("5 Azs 901/2020 - 45", self.site(self.ROW), EXIT_NOT_FOUND)

    def test_several_decisions_have_to_be_chosen(self) -> None:
        err = self.refused("5 As 901/2020", self.site(self.ROW, ("92", "5 As 901/2020 - 12", "tříčlenný senát NSS")), EXIT_USAGE)
        self.assertIn('ask with "ID=92"', err)

    def test_what_does_not_prove_itself_is_not_saved(self) -> None:
        self.refused("5 As 901/2020 - 45", self.site(), EXIT_NOT_FOUND)
        self.refused("5 As 901/2020 - 45", self.site(self.ROW, detail="5 As 902/2020- 45"), EXIT_NOT_FOUND)
        self.refused("5 As 901/2020 - 45", self.site(self.ROW, text=self.TEXT.replace("901/2020", "902/2020")), EXIT_NOT_FOUND)
        self.refused("5 As 901/2020 - 45", self.site(self.ROW, total=9), EXIT_UPSTREAM)
        self.refused("5 As 901/2020 - 45", httpx.Response(200, text="<html><body>Odstávka</body></html>"), EXIT_UPSTREAM)

    def test_search(self) -> None:
        code, rows, err = self.find("drak", self.site(self.ROW, ("92", "10 A 90/2020 - 12", "Městský soud v Praze")))
        self.assertEqual((code, [r["court_of"] for r in rows], rows[0]["fetch"]), (0, ["tříčlenný senát NSS", "Městský soud v Praze"], 'fazan law courts text cz-admin "ID=91"'), err)
        self.assertEqual(self.find("drak", self.site())[0], EXIT_NOT_FOUND)
        self.assertEqual(self.find("drak", self.site(), "--from", "20200101")[0], EXIT_USAGE)


class TestShared(unittest.TestCase):
    def test_the_checker_knows_the_headings(self) -> None:
        self.assertTrue(all(doubts._by_party(h) and not doubts._by_court(h) for h in (const_courts.BELOW, const_courts.UNMARKED, const_courts.SEPARATE)))
        self.assertTrue(doubts._by_court(const_courts.OWN) and not doubts._by_party(const_courts.OWN))

    def test_find_knows_the_numbers(self) -> None:
        for number, use in (
            ("NJA 2020 s. 397", 'text se "NJA 2020 S. 397"'), ("AD 2022 nr 55", 'text se "AD 2022 NR 55"'),
            ('[2024] HKCFA 1', 'text hk "[2024] HKCFA 1"'),
            ('https://legalref.judiciary.hk/lrs/common/ju/ju_frame.jsp?DIS=91&currpage=T', 'text hk DIS=91'),
            ('https://rikos.rik.ee/?asjaNr=2-21-901/58', 'text ee 2-21-901/58'),
            ('25 Cdo 1017/2004', 'text cz "25 CDO 1017/2004"'),
            ('ECLI:CZ:NS:2005:25.CDO.1017.2004.1', 'text cz ECLI:CZ:NS:2005:25.CDO.1017.2004.1'),
            ('5 As 194/2014 - 45', 'text cz-admin "5 AS 194/2014 - 45"'),
            ('ECLI:CZ:NSS:2016:5.AS.194.2014.45', 'text cz-admin ECLI:CZ:NSS:2016:5.AS.194.2014.45'),
            ('https://vyhledavac.nssoud.cz/DokumentDetail/Index/91', 'text cz-admin ID=91'),
        ):
            self.assertEqual(sources.find(number)[0]["use"], f"fazan law courts {use}")

class TestImmigrationAppeals(CourtCase):
    country = "us-bia"
    ROW = '<table><tr><td><strong>{name},</strong> {cite} ({by}){told}</td><td><a href="{file}">ID {serial}</a> (PDF)</td></tr></table><p>{summary}</p><hr>'
    PDF = (
        "Cite as 28 I&N Dec. 901 (BIA 2021)      Interim Decision #9011\n\nMatter of A-KITE-, Respondent\nDecided May 8, 2021\nU.S. Department of Justice\nExecutive Office for Immigration Review\nBoard of Immigration Appeals\n\n"
        "(1) A kite is no aircraft for the summary.\nFOR RESPONDENT: Pro se\nBEFORE: Board Panel: WIND and ROPE, Board Members;\nDissenting Opinion: STRING, Board Member.\nWIND, Board Member:\n"
        "The respondent argues that a kite is a home. We hold that a kite belongs to the person who holds\n901\n\fCite as 28 I&N Dec. 901 (BIA 2021)      Interim Decision #9011\nthe string, under section\n212\nof the Act.\n"
        "DISSENTING OPINION: Ann String, Board Member\nI would hold that a kite belongs to nobody at all.\n902\n"
    )

    def row(self, cite: str, summary: str, name: str = "A-KITE-", by: str = "BIA 2021", told: str = "", file: str = "/eoir/media/9/dl?inline", serial: str = "9011") -> str:
        return self.ROW.format(name=name, cite=cite.replace("&", "&amp;"), by=by, told=told, file=file, serial=serial, summary=summary)

    def site(self, lists: dict[int, str], pdf: httpx.Response | None = None) -> Any:
        def answer(request: httpx.Request) -> httpx.Response:
            if "volume-" not in request.url.path:
                return pdf or httpx.Response(200, content=b"%PDF-1.4 kite")
            volume = int(request.url.path.rpartition("-")[2])
            title = f"Executive Office for Immigration Review | Volume {volume}" if volume < 31 else "Department of Justice | Page not found"
            return httpx.Response(200, headers={"content-type": "text/html; charset=UTF-8"}, text=f'<html><head><title>{title}</title></head><body><svg><title>Logo</title></svg><div class="field_body">{lists.get(volume, "")}</div></body></html>')
        return answer

    def lists(self, later: str = "Kites.", **own: str) -> dict[int, str]:
        return {28: self.row("28 I&N Dec. 901", "A kite is no aircraft.", **own), 29: self.row("29 I&N Dec. 77", later, name="B-WIND-", by="A.G. 2025", serial="9099")}

    def read(self, lists: dict[int, str], asked: str = "28 I&N Dec. 901", **more: Any) -> tuple[int, list[dict], str]:
        return self.run_cli(["courts", "text", "us-bia", asked], self.site(lists, **more), pdf_text=self.PDF)

    def test_a_decision_goes_over_its_pages_and_says_that_it_can_be_overruled(self) -> None:
        for asked in ("28 I&N Dec. 901", "Matter of A-Kite-, 28 I. & N. Dec. 901, 902 (BIA 2021)", "28 I & N Dec 901"):
            with self.subTest(asked):
                code, rows, err = self.read(self.lists(), asked)
                self.assertEqual(code, 0, err)
                r = rows[1]
                self.assertEqual((r["id"], r["decision_date"], r["court"], r["identity"], r["jurisdiction"], r["told_later"]), ("28 I&N Dec. 901", "2021-05-08", "Board of Immigration Appeals", "confirmed", "us", []))
        self.assertIn("do not say that 28 I&N Dec. 901 was overruled", err)
        self.assertIn("a court of appeals or a change of the law can have overruled this one", err)
        good = self.check("a kite belongs to the person who holds the string, under section 212 of the Act")
        self.assertEqual(good["result"], "passed", good)
        self.assertIn("can have overruled this one", " ".join(good["warnings"]))
        self.assertEqual(self.check("a kite belongs to the person who sold the string")["result"], "blocked")
        self.assertIn("DISSENTING OPINION", " ".join(self.check("I would hold that a kite belongs to nobody at all")["warnings"]))
        self.assertEqual(self.check("A kite is no aircraft for the summary")["result"], "blocked")  # a headnote

    def test_a_heading_that_a_line_end_cuts_is_found_and_a_cut_word_is_told(self) -> None:
        with mock.patch.object(type(self), "PDF", self.PDF.replace("DISSENTING", "DIS[¬]SENTING").replace("nobody at all", "no wind[¬]mill at all")):
            self.assertEqual(self.read(self.lists())[1][1]["separate_opinions"], 1)
        r = self.check("I would hold that a kite belongs to no windmill at all")
        self.assertEqual(r["result"], "passed", r)
        self.assertIn("wind-mill at the end of a line", " ".join(r["warnings"]))

    def test_what_the_lists_say_of_a_later_decision_reaches_the_reader_and_the_check(self) -> None:
        _, rows, err = self.read(self.lists("(1) Matter of A-KITE-, 28 I&N Dec. 901 (BIA 2021), is overruled in its entirety."))
        self.assertIn("is overruled in its entirety", err)
        self.assertIn("B-WIND-, 29 I&N Dec. 77 (A.G. 2025)", rows[1]["told_later"][0])
        self.assertNotIn("do not say that", err)
        self.assertIn("is overruled in its entirety", " ".join(self.check("a kite belongs to the person who holds the string")["warnings"]))
        self.assertEqual(self.read(self.lists("Matter of A-KITE-, 28 I&N Dec. 901 (BIA 2021), followed."))[1][1]["told_later"], [])

    def test_a_row_that_also_links_the_decision_that_vacated_it(self) -> None:
        told = ', <a href="/eoir/vll/other.pdf">vacated, 29 I&amp;N Dec. 77 (A.G. 2025)</a>'
        _, rows, err = self.read(self.lists(told=told, file="/eoir/own.pdf"))
        self.assertEqual((rows[1]["citation_url"], rows[1]["told_later"]), ("https://www.justice.gov/eoir/own.pdf", ["vacated, 29 I&N Dec. 77 (A.G. 2025)"]), err)

    def test_nothing_is_saved_when_the_list_or_the_day_is_missing(self) -> None:
        def ask(lists: dict[int, str], asked: str = "28 I&N Dec. 901", **more: Any) -> tuple[int, str]:
            code, rows, err = self.read(lists, asked, **more)
            self.assertEqual((rows, self.out.exists()), ([], False))
            return code, err
        code, err = ask(self.lists(), "28 I&N Dec. 902")
        self.assertEqual(code, EXIT_NOT_FOUND)
        self.assertIn("before this page begins 28 I&N Dec. 901", err)
        self.assertEqual(ask(self.lists(), "9 I&N Dec. 12")[0], EXIT_NOT_FOUND)
        self.assertEqual(ask(self.lists(by="BIA 2019"))[0], EXIT_NOT_FOUND)  # a scan with a wrong year
        self.assertEqual(ask({})[0], EXIT_UPSTREAM)
        self.assertEqual(ask({29: '<p><a href="/x.pdf">Kites</a></p>'})[0], EXIT_UPSTREAM)
        self.assertEqual(ask(self.lists(), pdf=httpx.Response(200, text="<html>Sorry</html>"))[0], EXIT_UPSTREAM)
        self.refused("28 Kite Dec. 901", self.site({}), EXIT_USAGE)

    def test_search_reads_the_lists(self) -> None:
        code, rows, err = self.find("aircraft", self.site(self.lists()))
        self.assertEqual((code, [r["id"] for r in rows], rows[0]["fetch"]), (0, ["28 I&N Dec. 901"], 'fazan law courts text us-bia "28 I&N Dec. 901"'), err)
        self.assertIn("volumes 28 to 29 were searched", err)
        self.assertEqual(self.find("balloon", self.site(self.lists()))[0], EXIT_NOT_FOUND)
        self.assertEqual(self.find("kite", self.site(self.lists()), "--from", "20200101")[0], EXIT_USAGE)

    def test_find_names_the_command(self) -> None:
        self.assertIn("us-bia", sources.find("27 I&N Dec. 825")[0]["use"])


class TestBelgium(CourtCase):
    country = "be"
    CASS = "ECLI:BE:CASS:2020:ARR.20200109.1N.91"
    TEXT = (
        "<p>Nr. C.19.0091.N</p><p>I. RECHTSPLEGING VOOR HET HOF</p><p>Het beroep is gericht tegen een arrest.</p><p>II. CASSATIEMIDDEL</p><p>De eiser meent dat de vlieger van niemand is.</p>"
        "<p>III. BESLISSING VAN HET HOF</p><p>1. De vlieger behoort toe aan wie het touw vasthoudt.</p><p>Dit arrest is gewezen te Brussel en uitgesproken op 9 januari 2020.</p>"
        "<p>VERZOEKSCHRIFT</p><p>De beslissing van het hof van beroep miskent de aard van de vlieger.</p><p>BEOORDELING</p><p>Volgens de eiser is elke vlieger vrij.</p>"
        '<p><a href="/JUPORTAwork/x.pdf">PDF document</a></p>'
    )

    def page(self, text: str = TEXT, ecli: str = CASS, number: str = "C.19.0091.N", lang: str = "nl", versions: str = "Vertaling FR", linked: str = "", day: str = "09 januari 2020", court: str = "Hof van Cassatie") -> httpx.Response:
        cells = "".join(f"<tr><td><p>{k}:</p></td><td><p>{v}</p></td></tr>" for k, v in (("ECLI nr", ecli), ("Rolnummer", number), ("Versie(s)", versions)))
        return httpx.Response(200, headers={"content-type": "text/html; charset=UTF-8"}, text=(
            f'<html lang="{lang}"><body><div><div><img src="x.png">{court}</div><fieldset><legend>Vonnis/arrest van {day}</legend><table>{cells}</table></fieldset>'
            f"<fieldset><legend>Fiche</legend><p>Een vlieger is een zaak volgens de fiche.</p></fieldset><fieldset><legend>Tekst van de beslissing</legend><div>{text}</div></fieldset>"
            f"<fieldset><legend>Gerelateerde publicatie(s)</legend><p>{linked}</p></fieldset></div></body></html>"
        ))

    def test_only_the_decision_of_the_court_passes_as_its_words(self) -> None:
        for asked in (self.CASS, self.CASS.lower(), f"https://juportal.be/content/{self.CASS}/NL", f"{self.CASS} NL"):
            code, rows, err = self.ask(asked, self.page())
            self.assertEqual(code, 0, err)
        r = rows[1]
        self.assertEqual((r["ecli"], r["court"], r["decision_date"], r["identity"], r["language"], r["jurisdiction"]), (self.CASS, "Hof van Cassatie", "2020-01-09", "confirmed", "Dutch", "be"))
        good = self.check("De vlieger behoort toe aan wie het touw vasthoudt")
        self.assertEqual((good["result"], [w for w in good["warnings"] if "stand under" in w]), ("passed", []))
        self.assertEqual(self.check("De vlieger behoort toe aan wie het touw loslaat")["result"], "blocked")
        self.assertEqual(self.check("Een vlieger is een zaak volgens de fiche")["result"], "blocked")
        for quote in ("De eiser meent dat de vlieger van niemand is", "De beslissing van het hof van beroep miskent de aard van de vlieger", "Volgens de eiser is elke vlieger vrij"):  # the request stands after the decision
            with self.subTest(quote):
                self.assertIn("Court below, parties", " ".join(self.check(quote)["warnings"]))

    def test_the_constitutional_court_by_number(self) -> None:
        ecli = "ECLI:BE:GHCC:2024:ARR.007"
        text = "Arrest nr. 7/2024 van 11 januari 2024<br>III. In rechte<br>- A -<br>A.1. De Ministerraad meent dat vliegers verboden zijn.<br>- B -<br>B.1. Vliegers zijn niet verboden.<br>Om die redenen, het Hof verwerpt het beroep."
        page = self.page(text, ecli, "7/2024", versions="Versie FR", day="11 januari 2024", court="Grondwettelijk Hof")
        for asked in ("7/2024", "arrest nr. 7/2024", "Grondwettelijk Hof 11 januari 2024, nr. 7/2024", "https://www.const-court.be/7/2024.pdf", ecli):
            with self.subTest(asked):
                self.assertEqual(self.ask(asked, page)[1][1]["ecli"], ecli)
                self.assertTrue(str(self.requests[0].url).endswith(ecli))
        self.assertIn("Court below, parties", " ".join(self.check("De Ministerraad meent dat vliegers verboden zijn")["warnings"]))
        self.assertNotIn("stand under", " ".join(self.check("Vliegers zijn niet verboden")["warnings"]))

    def test_a_translation_an_advice_and_a_more_recent_decision_are_told(self) -> None:
        _, _, err = self.ask(f"{self.CASS}/FR", self.page(lang="fr", versions="Original NL", linked=f"zie ook recenter: {self.CASS}2 geciteerd door: {self.CASS}3"))
        self.assertIn(f'The original is Dutch: ask for "{self.CASS} NL"', err)
        self.assertIn(f"more recent decision on the same question: {self.CASS}2.", err)
        told = " ".join(self.check("De vlieger behoort toe aan wie het touw vasthoudt")["warnings"])
        self.assertIn("this is a translation", told)
        self.assertIn("more recent decision", told)
        advice = "ECLI:BE:CASS:2020:CONC.20200109.1N.91"
        _, _, err = self.ask(advice, self.page("<p>C.19.0091.N</p><p>Conclusie van advocaat-generaal A. Vlieger</p><p>De vlieger is naar mijn mening vrij.</p>", advice))
        self.assertIn("advice of an advocate general", err)
        self.assertIn("Advice of the advocate general", " ".join(self.check("De vlieger is naar mijn mening vrij")["warnings"]))
        self.assertNotIn("Advice of the advocate general", " ".join(self.check("De vlieger is naar mijn mening vrij", "The advocate general advised")["warnings"]))

    def test_a_court_whose_reasons_are_not_marked(self) -> None:
        ecli = "ECLI:BE:CTGNT:2020:ARR.20200109.9"
        _, _, err = self.ask(ecli, self.page("<p>AR C.19.0091.N</p><p>De werkgever meent dat de vlieger van hem is.</p>", ecli))
        self.assertIn("cannot tell in this decision where the court itself begins", err)
        self.assertIn("Speaker not marked", " ".join(self.check("De werkgever meent dat de vlieger van hem is")["warnings"]))

    def test_nothing_is_saved_without_the_decision(self) -> None:
        self.refused(self.CASS, httpx.Response(404, text=f"<h2>ECLI number {self.CASS} NOT FOUND </h2>"), EXIT_NOT_FOUND)
        self.refused(self.CASS, httpx.Response(404, text="<h1>Not Found</h1>"), EXIT_UPSTREAM)
        self.refused(self.CASS, httpx.Response(200, text="<html><body>Onderhoud</body></html>"), EXIT_UPSTREAM)
        self.refused(self.CASS, self.page(ecli="ECLI:BE:CASS:2020:ARR.20200109.1N.92"), EXIT_NOT_FOUND)
        self.assertIn("no German text", self.refused(f"{self.CASS}/DE", self.page(), EXIT_NOT_FOUND))
        self.assertIn("a summary and no text", self.refused(self.CASS, self.page('<p><a href="/JUPORTAwork/x.pdf">PDF document</a></p>'), EXIT_NOT_FOUND))
        self.refused("C.19.0091.N", self.page(), EXIT_USAGE)

    def test_the_search_is_left_to_a_person(self) -> None:
        code, rows, err = self.find("vlieger", self.page())
        self.assertEqual((code, rows, self.requests), (EXIT_USAGE, [], []))
        self.assertIn("you are no robot", err)
        self.assertIn("courts text be", sources.find(self.CASS)[0]["use"])
        self.assertIn("courts text be", sources.find(f"https://juportal.be/content/{self.CASS}/NL")[0]["use"])


class TestWipoPanels(CourtCase):
    country = "wipo"
    LINES = (
        "ADMINISTRATIVE PANEL DECISION\nKite Ltd v. A. String\nCase No. D2024-9001\n1. The Parties\nThe Complainant is Kite Ltd.\n2. The Domain Name and Registrar\nThe name is <kite.example>.\n3. Procedural History\nThe due date was under paragraph\n"
        "5, the day after.\n4. Factual Background\nNone.\n5. Parties’ Contentions\nA. Complainant\nThe Respondent flew the name in bad\npage 2\nfaith at all times.\n6. Discussion and Findings\nThe Panel finds that a passive kite can be used in bad faith.\n"
        "7. Decision\nThe Complaint is denied.\nDate: February 19, 2024\nDissenting Opinion\nThe name should be transferred without any delay.\n"
    )

    def site(self, *, day: str = "February 19, 2024", known: bool = True, text: httpx.Response | None = None, results: str = "") -> Any:
        def answer(request: httpx.Request) -> httpx.Response:
            if "fulltext" in request.url.path:
                return httpx.Response(200, text=f"<html><body><h1>Full Text Search on WIPO Panel Decisions</h1>{results}</body></html>")
            if request.url.path.endswith("text.jsp"):
                return text or httpx.Response(200, content=b"%PDF-1.4 kite")
            rows = "".join(f"<tr><td><b>{k}</b></td><td>{v}</td></tr>" for k, v in (("WIPO Case Number", "D2024-9001"), ("Domain name(s)", "kite.example"), ("Complainant", "Kite Ltd"), ("Respondent", "A. String"), ("Decision Date", day), ("Decision", "Complaint denied")))
            return httpx.Response(200, text=f"<html><body><h2>WIPO Case Summary</h2>{f'<table>{rows}</table>' if known else 'The case you requested does not exist.'}</body></html>")
        return answer

    def read(self, asked: str = "D2024-9001", **more: Any) -> tuple[int, list[dict], str]:
        return self.run_cli(["courts", "text", "wipo", asked], self.site(**more), pdf_text=self.LINES)

    def test_the_contentions_are_not_the_view_of_the_panel(self) -> None:
        for asked in ("D2024-9001", "WIPO Case No. d2024-9001", "https://www.wipo.int/amc/en/domains/decisions/pdf/2024/d2024-9001.pdf", "https://www.wipo.int/amc/en/domains/search/text.jsp?case=D2024-9001"):
            code, rows, err = self.read(asked)
            self.assertEqual(code, 0, err)
        r = rows[1]
        self.assertEqual((r["id"], r["decision_date"], r["outcome"], r["court"], r["day_read_in"], r["jurisdiction"]), ("D2024-9001", "2024-02-19", "Complaint denied", "WIPO administrative panel", "text", "international"))
        self.assertIn("of no court", err)
        good = self.check("The Panel finds that a passive kite can be used in bad faith", "The panel held")
        self.assertEqual((good["result"], [w for w in good["warnings"] if "stand under" in w]), ("passed", []))
        self.assertEqual(self.check("The Panel finds that a passive kite can be used in good faith")["result"], "blocked")
        self.assertIn("stand under", " ".join(self.check("The Respondent flew the name in bad faith at all times", "The panel held")["warnings"]))  # over a page
        self.assertIn("stand under", " ".join(self.check("The name should be transferred without any delay", "The panel held")["warnings"]))

    def test_sections_of_other_decisions(self) -> None:
        older = ["1. The Parties", "2. The Domain Name", "3. History", "4. Facts", "5. Relevant Provisions", "6. Parties’ Contentions", "6.1 The kite is ours.", "7. Findings", "7.1 No."]
        self.assertEqual(wipo_panels._wipo_speakers(older), [*older[:5], const_courts.BELOW, *older[5:7], const_courts.OWN, *older[7:]])
        self.assertEqual(wipo_panels._wipo_speakers(["Kite v. String", "The panel says no."])[0], const_courts.UNMARKED)

    def test_a_case_without_a_decision(self) -> None:
        for more, code in (({"known": False}, EXIT_NOT_FOUND), ({"day": ""}, EXIT_NOT_FOUND), ({"text": httpx.Response(404, text="<html>Page Not Found</html>")}, EXIT_UPSTREAM), ({"text": httpx.Response(200, text="<html><body>Case No. D2024-9002</body></html>")}, EXIT_NOT_FOUND)):
            with self.subTest(more):
                found, rows, err = self.read(**more)
                self.assertEqual((found, rows, self.out.exists()), (code, [], False), err)
        self.refused("D2024-9002", self.site(), EXIT_UPSTREAM)  # the site shows another case
        self.refused("2024-9001", self.site(), EXIT_USAGE)

    def test_search(self) -> None:
        row = '<div class="listing"><h3><a href="x">WIPO Domain Name Decision D2024-9001 for kite.example</a> (15 KB)</h3><div>Kite</div><p class="listing__content secondary">2024-02-19 - Case Details</p></div>'
        code, rows, err = self.find('"passive kite"', self.site(results=f"<p>Found 1,234 document(s)s</p>{row}"), "--limit", "5")
        self.assertEqual((code, rows[0]["id"], rows[0]["decision_date"], rows[0]["title"]), (0, "D2024-9001", "2024-02-19", "kite.example"), err)
        self.assertIn("1234 found, 1 shown", err)
        self.assertEqual(self.find("kite", self.site(results="<p>Found 0 document(s)</p>"))[0], EXIT_NOT_FOUND)
        self.assertEqual(self.find("kite", self.site(results="<p>Sorry</p>"))[0], EXIT_UPSTREAM)
        self.assertEqual(self.find("kite", self.site(), "--to", "20200101")[0], EXIT_USAGE)
        self.assertIn("courts text wipo", sources.find("D2024-0001")[0]["use"])


class TestNewYork(CourtCase):
    country = "us-ny"

    def page(self, *, number: str = "2024 NY Slip Op 90123 [99 NY3d 217]", day: str = "December 19, 2024", court: str = "Court of Appeals", state: str = "As corrected through Wednesday, May 8, 2025", dissent: str = "Rope, J. (dissenting).") -> httpx.Response:
        head = "".join(f'<tr><td align="center">{x}</td></tr>' for x in ("<B>Kite v String</B>", number, day, "Wind, J.", court, "Published by New York State Law Reporting Bureau pursuant to Judiciary Law &sect; 431.", state))
        return httpx.Response(200, headers={"content-type": "text/html"}, text=(
            f"<HTML><HEAD><TITLE>Kite v String (2024 NY Slip Op 90123)</TITLE></HEAD><BODY><table>{head}</table><font>[*1]</font><p>A. Kite, Appellant,</p><p>v</p><p>B. String, Respondent.</p><p>{{**99 NY3d at 219}} OPINION OF THE COURT</p><p>Wind, J.</p>"
            f"<p>A kite is a chattel[*2] and belongs to {{**99 NY3d at 220}}the person who holds the string.</p><p>{dissent}</p><p>I dissent and vote to reverse.</p><p>I would hold that a kite belongs to nobody at all.[FN1]</p>"
            "<p>Judges Gale and Breeze concur. Judge Rope dissents in an opinion.</p><p>Order affirmed, with costs to the kite.</p><p>Footnotes</p><p>Footnote 1:The string was never found by anybody.</p></BODY></HTML>"
        ))

    def test_a_decision_without_the_marks_of_its_pages(self) -> None:
        for asked in ("2024 NY Slip Op 90123", "Kite v String, 2024 N.Y. Slip Op. 90123(U)", "https://www.nycourts.gov/reporter/3dseries/2024/2024_90123.htm"):
            with self.subTest(asked):
                code, rows, err = self.ask(asked, self.page())
                self.assertEqual(code, 0, err)
        r = rows[1]
        self.assertEqual((r["id"], r["decision_date"], r["court"], r["reported_as"], r["jurisdiction"], r["separate_opinions"]), ("2024 NY Slip Op 90123", "2024-12-19", "Court of Appeals (New York)", "99 NY3d 217", "us", 1))
        good = self.check("A kite is a chattel and belongs to the person who holds the string")
        self.assertEqual((good["result"], [w for w in good["warnings"] if "stand under" in w]), ("passed", []))
        self.assertEqual(self.check("A kite is a chattel and belongs to the person who cut the string")["result"], "blocked")
        self.assertIn("Separate opinion", " ".join(self.check("I would hold that a kite belongs to nobody at all")["warnings"]))
        self.assertNotIn("stand under", " ".join(self.check("Order affirmed, with costs to the kite")["warnings"]))
        self.assertIn("Speaker not marked", " ".join(self.check("The string was never found by anybody")["warnings"]))  # a note of the dissent, printed after the vote

    def test_two_opinions_of_single_judges_of_which_one_was_found(self) -> None:
        one = self.page()
        two = self.page(dissent="Knot writes for himself: a kite with two strings has two owners.</p><p>Rope, J. (dissenting).")
        two = httpx.Response(200, content=two.content.replace(b"concur. Judge Rope", b"concur. Judge Knot concurs in result in a separate concurring opinion. Judge Rope"), headers={"content-type": "text/html"})
        self.assertNotIn("single judges wrote", self.ask("2024 NY Slip Op 90123", one)[2])
        self.assertIn("single judges wrote 2 opinions, and Fazan found where 1", self.ask("2024 NY Slip Op 90123", two)[2])

    def test_the_line_of_the_votes(self) -> None:
        for line in ("Chief Judge Wind and Judges Gale and Breeze concur. Judge Rope dissents in an opinion.", "Wind, J.P., Gale and Rope, JJ., concur.", "WIND, J.P., GALE, BREEZE and ROPE, JJ., concur.", "Concur—Wind, J.P., Gale, Rope, JJ."):
            self.assertTrue(us_ny_courts._NY_VOTE.match(line), line)
        for line in ("I dissent and vote to reverse.", "Judge Wind and the majority concur in a rule that nobody asked for.", "Other courts concur in this view."):
            self.assertFalse(us_ny_courts._NY_VOTE.match(line), line)

    def test_an_opinion_that_will_not_be_printed_and_a_dissent_that_was_not_found(self) -> None:
        _, rows, err = self.ask("2024 NY Slip Op 90123", self.page(number="2024 NY Slip Op 90123(U)", state="This opinion is uncorrected and will not be published in the printed Official Reports.", dissent="Rope writes:"))
        self.assertEqual(rows[1]["id"], "2024 NY Slip Op 90123(U)")
        self.assertIn("uncorrected and will not be published", err)
        self.assertIn("did not find where it begins", err)

    def test_a_missing_page_answers_200(self) -> None:
        gone = httpx.Response(200, text="<html><title>404 ERROR - N.Y. State Courts</title><body>Sorry</body></html>")
        self.assertIn("does not show that there is none", self.refused("2024 NY Slip Op 90123", gone, EXIT_NOT_FOUND))
        self.refused("2024 NY Slip Op 90123", httpx.Response(403, text="<html><title>Just a moment...</title></html>"), EXIT_UPSTREAM)
        self.refused("2024 NY Slip Op 90123", self.page(number="2024 NY Slip Op 90124"), EXIT_NOT_FOUND)
        self.refused("2024 NY Slip Op 90123", self.page(day="soon"), EXIT_NOT_FOUND)
        self.refused("2024 NY Slip Op 90123", self.page(court="Kite Club"), EXIT_NOT_FOUND)
        self.refused("99 NY3d 217", self.page(), EXIT_USAGE)

    def test_the_search_is_left_to_a_person(self) -> None:
        self.assertEqual((self.find("kite", self.page())[0], self.requests), (EXIT_USAGE, []))
        self.assertIn("courts text us-ny", sources.find("2024 NY Slip Op 01234")[0]["use"])


class TestJapan(CourtCase):
    country = "jp"
    WIDE = "凧は風のある日に糸を持つ者がこれを揚げるときにその者に属するものと解するのが相当であっ"  # a full line of the print goes on in the next
    TEXT = (
        "令和６年（受）第９０１号\n令和６年１２月９日\n\n凧返還請求事件\n\n第三小法廷判決\n\n主\n\n文\n\n１\n\n本件上告を棄却する。\n理\n\n由\n\n上告代理人の上告受理申立て理由について\n１\n\n本件は、凧の返還を求める事案である。\n- 1 - \n"
        "２\n\n原審は、凧は風に属するとして、上告人の請求を棄却した。しかしながら、原審の上記判断は是認することができない。\n３\n\n"
        f"{WIDE}\nて、このことは糸の長さによらない。\n４\n\nよって、裁判官風野太郎の反対意見があるほか、裁判官全員一致の意見で、主文のとおり判決する。\n裁判官風野太郎の反対意見は、次のとおりである。\n凧は誰のものでもないと考える。\n"
        "(裁判長裁判官\n糸川花子\n\n裁判官\n\n風野太郎)\n"
    )

    def site(self, *, rows: int = 1, number: str = "令和6(受)901", day: str = "令和6年12月9日", iso: str = "2024-12-09", court: str = "最高裁判所第三小法廷", pdf: bytes = b"%PDF-1.4") -> Any:
        row = f'<tr><th><a href="./../90001/detail2/index.html">最高裁判例</a></th><td><p>\n{number}\n凧返還請求事件</p><p>{day} {court} 判決 棄却 東京高等裁判所 令和5(ネ)1</p></td></tr>'
        metas = {"composite_jiken_number": number, "judge_date_wareki": day, "judge_date": f"{iso} 00:00:00", "court_name": court, "pdf_url": "https://www.courts.go.jp/assets/hanrei/hanrei-pdf-90001.pdf", "judge_type_name": "判決", "jiken_name": "凧返還請求事件"}

        def answer(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith(".pdf"):
                return httpx.Response(200, content=pdf)
            if "search2" in request.url.path:
                self.assertEqual(request.url.params["courtCaseType"], "1")  # without it the site says that it has nothing
                found = f"<p>{rows}件中 1～{rows}件を表示</p><table>{row * rows}</table>" if rows else "<p>該当する裁判例がありませんでした。</p>"
                return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=f"<html><body><p>※「該当する裁判例がありませんでした。」と表示された場合</p>{found}</body></html>")
            return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text="<html><head>" + "".join(f'<meta name="{k}" content="{v}">' for k, v in metas.items()) + "</head><body><dl><dt>裁判要旨</dt><dd>凧は糸を持つ者に属する。</dd></dl></body></html>")
        return answer

    def read(self, asked: str = "令和6(受)901", text: str = "", **more: Any) -> tuple[int, list[dict], str]:
        return self.run_cli(["courts", "text", "jp", asked], self.site(**more), pdf_text=text or self.TEXT)

    def test_a_decision_and_whose_words_it_holds(self) -> None:
        for asked in ("令和6(受)901", "令和６年（受）第９０１号", "最高裁 令和6年(受)第901号", "https://www.courts.go.jp/hanrei/90001/detail2/index.html", "https://www.courts.go.jp/app/hanrei_jp/detail2?id=90001"):
            with self.subTest(asked):
                code, rows, err = self.read(asked)
                self.assertEqual(code, 0, err)
        r = rows[1]
        self.assertEqual((r["id"], r["decision_date"], r["jurisdiction"], r["type"], r["separate_opinions"]), ("令和6(受)901", "2024-12-09", "jp", "判決", 1))
        self.assertTrue(r["path"].endswith("2024-12-09_90001.md"), r["path"])  # 昭和6(オ)901 must not overwrite it
        good = self.check("その者に属するものと解するのが相当であって、このことは糸の長さによらない。")  # over the end of a printed line
        self.assertEqual((good["result"], [w for w in good["warnings"] if "stand under" in w]), ("passed", []))
        self.assertEqual(self.check("その者に属するものと解するのが相当であって、このことは風の強さによらない。")["result"], "blocked")
        self.assertIn("Separate opinion", " ".join(self.check("凧は誰のものでもないと考える。")["warnings"]))
        self.assertIn("Court below", " ".join(self.check("凧は風に属するとして、上告人の請求を棄却した。")["warnings"]))
        self.assertNotIn("stand under", " ".join(self.check("原審の上記判断は是認することができない。")["warnings"]))
        self.assertEqual(self.check("凧は糸を持つ者に属する。")["result"], "blocked")  # the summary of the editors

    def test_lines_and_readings(self) -> None:
        cut = "凧は風のある日に糸を持つ者がこれを揚げるときにその者に属すると解されるのであり前記２"
        self.assertEqual(jp_courts._jp_paragraphs(f"{cut}\n(1)\nのとおり 購 われた凧についても同じである。\nあ\n３\n\n次の点\n"), [f"{cut}(1)のとおり購われた凧についても同じである。", "あ", "３ 次の点"])
        self.assertEqual(jp_courts._jp_paragraphs(f"{cut}\nあがな\n\n号の凧も同じである。"), [f"{cut}号の凧も同じである。"])
        told = ["２ 原審は、次のとおり判断した。", "(1) 凧は風に属する。", "３ 凧は糸に属する。"]
        self.assertEqual(jp_courts._jp_speakers(told), [const_courts.BELOW, *told[:2], const_courts.OWN, told[2]])

    def test_the_reasons_of_the_court_below_are_not_those_of_the_court(self) -> None:
        """What follows "judged as follows" can stand in paragraphs without a number, and hold a "however" of its own."""
        below = ["２ 原審は、上記事実関係の下において、要旨次のとおり判断し、上告人の請求を棄却した。", "凧は風に属する。", "しかし、糸の長い凧は別である。", "したがって、本件の凧は誰のものでもない。"]
        for own in (["３ しかしながら、原審の上記判断は是認することができない。", "凧は糸に属する。"], ["しかしながら、原審の右判断は是認することができない。", "凧は糸に属する。"], ["３ 凧は糸に属する。"]):
            self.assertEqual(jp_courts._jp_speakers([*below, *own]), [const_courts.BELOW, *below, const_courts.OWN, *own])
        inner = ["(2) 原審は、次のとおり判断した。", "ア 凧は風に属する。", "風は公のものである。", "(3) 凧は糸に属する。"]
        self.assertEqual(jp_courts._jp_speakers(inner), [const_courts.BELOW, *inner[:3], const_courts.OWN, inner[3]])

    def test_what_is_not_the_decision_asked_for(self) -> None:
        for more, code in (({"rows": 0}, EXIT_NOT_FOUND), ({"rows": 2}, EXIT_USAGE), ({"number": "令和6(受)902"}, EXIT_NOT_FOUND), ({"iso": "2024-12-10"}, EXIT_NOT_FOUND), ({"court": "東京高等裁判所"}, EXIT_NOT_FOUND), ({"pdf": b"<html>"}, EXIT_UPSTREAM), ({"text": self.TEXT.replace("９０１", "９０２")}, EXIT_NOT_FOUND), ({"asked": "令和6(ヘ)901"}, EXIT_USAGE)):
            with self.subTest(more):
                found, rows, err = self.read(**more)
                self.assertEqual((found, rows, self.out.exists()), (code, [], False), err)
        self.refused("901", self.site(), EXIT_USAGE)

    def test_an_opinion_that_was_not_found_is_told(self) -> None:
        self.assertIn("did not find where it begins", self.read(text=self.TEXT.replace("反対意見は、次のとおりである。", "反対意見。"))[2])

    def test_search(self) -> None:
        code, rows, err = self.find("凧 糸", self.site(), "--from", "20190501", "--to", "20241231")
        self.assertEqual((code, rows[0]["id"], rows[0]["decision_date"]), (0, "令和6(受)901", "2024-12-09"), err)
        asked = self.requests[-1].url.params
        self.assertEqual([asked[k] for k in ("query1", "query2", "filter[judgeGengoFrom]", "filter[judgeYearFrom]", "filter[judgeYearTo]")], ["凧", "糸", "令和", "1", "6"])
        self.assertEqual(self.find("凧", self.site(rows=0))[0], EXIT_NOT_FOUND)
        self.assertEqual(self.find("凧", self.site(), "--to", "20201231")[0], EXIT_UPSTREAM)  # the site did not keep to the days
        self.assertEqual(self.find("凧 糸 風", self.site())[0], EXIT_USAGE)
        self.assertEqual(self.find("凧", lambda request: httpx.Response(200, text="<html><body>Sorry</body></html>"))[0], EXIT_UPSTREAM)
        self.assertIn("courts text jp", sources.find("平成24年(受)第2280号")[0]["use"])


class TestWhatASearchCannotDo(EsCase):
    """The row of a court says it once, and both the refusals and the help come from there."""

    TABLES = {"courts": courts.COURTS, "const-courts": const_courts.COURTS}

    def help_of(self, table: str, cmd: str = "search", columns: int = 10000) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.dict("os.environ", {"COLUMNS": str(columns)}), self.assertRaises(SystemExit):
            law.build_parser().parse_args([table, cmd, "--help"])
        return out.getvalue()

    def search(self, table: str, code: str, *more: str) -> tuple[int, str]:
        found, _, err = self.run_cli([table, "search", code, "kite", *more], lambda request: httpx.Response(500, text="broken"))
        return found, err

    def test_who_is_searched_by_hand_and_who_without_days(self) -> None:
        self.assertEqual([code for code, c in courts.COURTS.items() if c.search is None], ["be", "us-ny", "us-me"])
        self.assertEqual([code for code, c in courts.COURTS.items() if c.undated], ["hk", "cz-admin", "us-bia", "wipo", "us-sd"])
        self.assertEqual([code for code, c in const_courts.COURTS.items() if c.search is None or c.undated], ["fr"])

    def test_the_request_is_refused_before_the_site_is_asked(self) -> None:
        for table, held in self.TABLES.items():
            for code, court in held.items():
                with self.subTest(code):
                    self.assertEqual(court.search is None, bool(court.by_hand))
                    self.assertFalse(court.by_hand and court.undated, "a court that is not searched has no days to refuse")
                    found, err = self.search(table, code)
                    self.assertEqual((found, bool(self.requests)), (EXIT_USAGE, False) if court.by_hand else (EXIT_UPSTREAM, True), err)
                    self.assertIn(court.by_hand, err)
                    found, err = self.search(table, code, "--from", "20240101", "--to", "20241231")
                    refused = court.by_hand or court.undated
                    self.assertEqual((found, bool(self.requests)), (EXIT_USAGE, False) if refused else (EXIT_UPSTREAM, True), err)
                    self.assertIn(refused, err)

    def test_the_help_says_the_same(self) -> None:
        said = self.help_of("courts")
        self.assertIn("be, us-ny and us-me cannot be searched here", said)
        self.assertEqual(said.count("(not for hk, cz-admin, us-bia, wipo and us-sd)"), 2)
        self.assertIn("hk shows 10 at most, ie 20, us-sd 20, ee 25, jp 30, cz-admin 40", said)
        said = self.help_of("const-courts")
        self.assertNotIn("cannot be searched", said)
        self.assertEqual(said.count("(not for fr)"), 2)
        self.assertIn("pt shows 10 at most, fr only decisions among its first 20 site pages (comments and other pages included)", said)
        self.assertIn("only decisions among the first 20 site pages (comments and other pages included)", " ".join(said.split()))

    def test_help_entries_fit_100_columns(self) -> None:
        for table, held in self.TABLES.items():
            for cmd in ("search", "text"):
                with self.subTest(table=table, cmd=cmd):
                    said = self.help_of(table, cmd, columns=100)
                    courts_block = said.split("\nCourts:\n", 1)[1].split("\n\npositional arguments:", 1)[0]
                    for line in courts_block.splitlines():
                        self.assertLessEqual(len(line), 100, line)
                    for code in held:
                        self.assertRegex(courts_block, rf"(?m)^  {re.escape(code)}\s+")

    def test_no_court_is_asked_for_more_than_it_shows(self) -> None:
        for table, held in self.TABLES.items():
            for code, court in held.items():
                if court.search is None:
                    continue
                asked: list[int] = []
                row = replace(court, search=lambda q: asked.append(q.limit) or const_courts.Found([], 0, ""))
                with self.subTest(code), mock.patch.dict(held, {code: row}):
                    self.search(table, code, "--limit", "80")
                    self.assertEqual(asked, [court.most])
