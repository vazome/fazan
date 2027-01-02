"""Offline tests for fazan/us_cases.py, on small invented cases in the form static.case.law gives them."""
from __future__ import annotations

import json
import re

import httpx

from fazan import evidence, recheck, sources, us_cases
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase, html

REPORTERS = [{"slug": s, "short_name": n} for s, n in (("kite-2d", "Kite 2d"), ("ny", "N.Y."), ("us", "U.S."), ("p2d", "P.2d"), ("us-ct-cl", "Ct. Cl."), ("wv-ct-cl", "Ct. Cl."), ("cal-2d", "Cal. 2d"))]
PIN = '<a id="p{0}" href="#p{0}" data-label="{0}" data-citation-index="1" class="page-label">*{0}</a>'
HEAD = """<h4 class="parties">Ada KITE, Appellant, <em>v. </em>Wind Company.</h4><p class="docketnumber">No. 77.</p><p class="decisiondate">Aug. 8, 1968.</p>
<p class="headnotes">Whoever flies a kite pays for every broken window.</p><p class="attorneys">Bo Sail for appellant argued that the string was far too short.</p>"""
COURT = f"""<p class="author">{PIN.format(109)}PETERS, J.</p><p>The holder of the string must keep it <em>firmly </em>in the hand.<a class="footnotemark" href="#footnote_1_1" id="ref_footnote_1_1">1</a> A kite that is fore{PIN.format(110)}seeably
lost is a danger to all people below, and the wilful {PIN.format(111)}holder pays.</p><blockquote>“Every kite needs a tail.”</blockquote><p>The judgment is reversed.</p>
<aside data-label="1" class="footnote" id="footnote_1_1"><a href="#ref_footnote_1_1">1</a><p>Older kites had no string at all in this county.</p></aside>"""
DISSENT = '<p class="author">BURKE, J.</p><p>I dissent. The wind alone is guilty of what happened to the window.</p><p>II. Discussion</p><p>Nobody can hold a kite in such a storm as this one was.</p>'
MARK = " [part marked by Caselaw Access Project]"
KITE = "kite-2d/69/0108-01"


def data(name: str = "0108-01", last: int = 121, title: str = "Kite v. Wind Co.", cites: tuple[str, ...] = ("69 Kite 2d 108", "70 Wind.Rptr. 9; 443 P.2d 561"), day: str = "1968-08-08", **more) -> dict:
    return {
        "name": f"Ada {title}", "name_abbreviation": title, "decision_date": day, "docket_number": "No. 77", "first_page": str(int(name[:4])), "last_page": str(last), "file_name": name,
        "citations": [*({"type": "official", "cite": c} for c in cites), {"type": "vendor", "cite": "1968 WIND LEXIS 5"}], "court": {"name": "Supreme Court of Kites"}, "jurisdiction": {"name_long": "Kiteland"},
        "analysis": {"ocr_confidence": 0.576}, "casebody": {"corrections": more.pop("corrections", ""), "opinions": []}, **more,
    }


def page(*parts: tuple[str, str], head: str = HEAD, first: int = 108) -> httpx.Response:
    return html(f'<section class="casebody" data-firstpage="{first}"><section class="head-matter">{head}</section>' + "".join(f'<article class="opinion" data-type="{k}">{t}</article>' for k, t in parts) + "</section>")


def listing(folder: str, *names: str) -> httpx.Response:
    return html("".join(f"<a href='https://static.case.law/{folder}{n}'>x</a>" for n in names))


class CaseCase(EsCase):
    def pages(self, **case) -> dict[str, httpx.Response]:
        return {
            "/ReportersMetadata.json": httpx.Response(200, json=REPORTERS),
            "/kite-2d/": listing("kite-2d/", "2/", "69/", "69.zip"), "/p2d/": listing("p2d/", "252/", "999/"),
            "/kite-2d/69/cases/": listing("kite-2d/69/cases/", "0100-01.json", "0108-01.json", "0130-01.json", "0130-02.json"),
            f"/{KITE.replace('/0', '/cases/0')}.json": httpx.Response(200, json=data(**case)),
            f"/{KITE.replace('/0', '/html/0')}.html": page(("majority", COURT), ("dissent", DISSENT)),
            "/kite-2d/69/cases/0130-01.json": httpx.Response(200, json=data("0130-01", 130, "Gull v. Sea", ("69 Kite 2d 130",))),
            "/kite-2d/69/cases/0130-02.json": httpx.Response(200, json=data("0130-02", 133, "Tern v. Sea", ("69 Kite 2d 130",))),
        }

    def ask(self, *argv: str, change: dict[str, httpx.Response] | None = None, **case) -> tuple[int, list[dict], str]:
        return self.run_cli(["us-cases", *argv], self.site({**self.pages(**case), **(change or {})}))

    def read(self, *parts: tuple[str, str], head: str = HEAD, **case) -> tuple[str, str]:
        code, _, err = self.ask("text", KITE, change={"/kite-2d/69/html/0108-01.html": page(*parts, head=head)}, **case)
        self.assertEqual(code, 0, err)
        return self.saved(), err

    def saved(self) -> str:
        return evidence.read_source(next(self.out.glob("*.md")))[0]

    def check(self, said: str) -> dict:
        path = self.out.parent / "answer.md"
        path.write_text(said.replace("LINK", "[Kite](out/US_kite-2d_69_0108-01.md)") + "\n", encoding="utf-8")
        return evidence.verify(path, {}, general=True)


class TestFind(CaseCase):
    def test_a_case_is_read_by_its_citation_id_and_address(self) -> None:
        for asked in ("69 Kite 2d 108", "69 KITE 2D 108", "69 Kite2d 108", "Kite v. Wind, 69 Kite 2nd 108, 113 (1968)", KITE, "https://static.case.law/kite-2d/69/html/0108-01.html#p110", "static.case.law/kite-2d/69/cases/0108-01.json"):
            with self.subTest(asked):
                code, rows, err = self.ask("text", asked)
                self.assertEqual((code, [r["format"] for r in rows]), (0, ["html", "markdown_from_html"]), err)
                r = rows[1]
                self.assertEqual((r["id"], r["kind"], r["official"], r["jurisdiction"], r["identity"], r["state"], r["pages"]), ("69 Kite 2d 108", "judgment", False, "us", "confirmed", "Kiteland", "108-121"))
                self.assertEqual((r["decision_date"], r["version_or_as_of"], r["citations"]), ("1968-08-08", "1968-08-08", ["69 Kite 2d 108", "70 Wind.Rptr. 9", "443 P.2d 561"]))
        self.assertEqual({r.url.host for r in self.requests}, {"static.case.law"})
        self.assertFalse([r.url.path for r in self.requests if "CasesMetadata" in r.url.path or r.url.path.endswith((".zip", ".pdf"))])

    def test_every_result_says_that_it_is_a_scan_and_that_later_history_is_unknown(self) -> None:
        _, rows, err = self.ask("text", KITE)
        self.assertEqual(rows[1]["gaps"], [us_cases.OPEN, us_cases.LATER])
        head = next(self.out.glob("*.md")).read_text(encoding="utf-8").partition("\n---\n")[0]
        for told in ("no official source", "official reporter", "overruled, reversed or vacated"):
            self.assertIn(told, err)
            self.assertIn(told, head)
        self.assertIn("0.576", err)
        self.assertIn("- **official:** NO", head)
        self.assertNotIn("text of the official", head)

    def test_parallel_citations_lead_to_one_case(self) -> None:
        code, rows, err = self.ask("text", "69 Kite 2d 108, 443 P.2d 561")
        self.assertEqual((code, rows[1]["archive_id"]), (0, KITE))
        self.assertIn("no volume 443 of P.2d", err)
        self.assertNotIn("does not say that", err)  # the data give both
        self.assertIn("does not say that 443 P.2d 999 is this case", self.ask("text", "69 Kite 2d 108, 443 P.2d 999")[2])

    def test_several_cases_on_a_page_are_listed_and_none_is_chosen(self) -> None:
        for asked, ids in (("69 Kite 2d 130", ["0130-01", "0130-02"]), ("69 Kite 2d 108, 69 Kite 2d 130", ["0108-01", "0130-01", "0130-02"])):
            code, rows, err = self.ask("text", asked)
            self.assertEqual((code, [r["id"] for r in rows], self.out.exists()), (EXIT_USAGE, [f"kite-2d/69/{n}" for n in ids], False), err)
        self.assertEqual(rows[-1]["title"], "Tern v. Sea")
        self.assertEqual(rows[-1]["fetch"], "fazan law us-cases text kite-2d/69/0130-02")

    def test_two_reporters_with_one_abbreviation_are_both_asked(self) -> None:
        change = {f"/{s}/": listing(f"{s}/", "3/") for s in ("us-ct-cl", "wv-ct-cl")} | {f"/{s}/3/cases/": listing(f"{s}/3/cases/", "0005-01.json") for s in ("us-ct-cl", "wv-ct-cl")}
        change |= {f"/{s}/3/cases/0005-01.json": httpx.Response(200, json=data("0005-01", 9)) for s in ("us-ct-cl", "wv-ct-cl")}
        code, rows, _ = self.ask("text", "3 Ct. Cl. 5", change=change)
        self.assertEqual((code, [r["id"] for r in rows]), (EXIT_USAGE, ["us-ct-cl/3/0005-01", "wv-ct-cl/3/0005-01"]))

    def test_a_page_inside_a_case_needs_the_proof_of_its_data(self) -> None:
        code, rows, err = self.ask("text", "69 Kite 2d 113")
        self.assertEqual((code, rows[1]["archive_id"], rows[1]["identity"]), (0, KITE, "confirmed"))
        self.assertIn("inside the case that begins on page 108", err)
        self.assertNotIn("does not say that", err)
        self.assertEqual(self.ask("text", "69 Kite 2d 125")[0], EXIT_NOT_FOUND)  # the case ends on page 121
        code, rows, err = self.ask("text", "69 Kite 2d 132", change={"/kite-2d/69/html/0130-02.html": page(("majority", COURT), first=130)})
        self.assertEqual((code, rows[1]["archive_id"]), (0, "kite-2d/69/0130-02"), err)  # the other case on page 130 ends there

    def test_not_in_the_archive_never_means_no_such_case(self) -> None:
        for asked, why in (("12 Gull 4th 3", "no reporter with the abbreviation 'Gull 4th'"), ("70 Kite 2d 1", "no volume 70 of Kite 2d (2 volumes, from 2 to 69)"), ("69 Kite 2d 99", "no case that begins on page 99"), ("kite-2d/69/0108-02", "no case kite-2d/69/0108-02")):
            code, rows, err = self.ask("text", asked)
            self.assertEqual((code, rows), (EXIT_NOT_FOUND, []), err)
            self.assertIn(why, err)
            self.assertIn("does not show that there is no such case", err)

    def test_what_is_no_citation_and_what_has_an_official_source_is_refused(self) -> None:
        for asked in ("Kite v. Wind", "No. 77", "ECLI:NL:HR:2020:1"):
            self.assertEqual(self.ask("text", asked)[0], EXIT_USAGE)
        for asked in ("410 U.S. 1", "410 U. S. 1", "us/410/0001-01", "69 Kite 2d 108, 410 U.S. 1"):
            code, _, err = self.ask("text", asked)
            self.assertEqual((code, self.requests), (EXIT_USAGE, []))
            self.assertIn("us-courts", err)
        code, _, err = self.ask("search", "broken", "window")
        self.assertEqual((code, self.requests), (EXIT_USAGE, []))
        self.assertIn("courtlistener.com", err)

    def test_a_failure_or_another_shape_is_never_not_found(self) -> None:
        bad = (httpx.Response(404, text="Object not found"), httpx.Response(500), httpx.Response(200, text=""), httpx.Response(200, text="<html><p>Maintenance</p></html>"), httpx.Response(200, json={}))
        for path in ("/ReportersMetadata.json", "/kite-2d/", "/kite-2d/69/cases/", "/kite-2d/69/cases/0108-01.json", "/kite-2d/69/html/0108-01.html"):
            for n, broken in enumerate(bad):
                with self.subTest(path, n=n):
                    self.assertEqual(self.ask("text", "69 Kite 2d 108", change={path: broken})[:2], (EXIT_UPSTREAM, []))
        self.assertEqual(self.ask("text", KITE, first_page="107")[0], EXIT_UPSTREAM)
        self.assertEqual(self.ask("text", KITE, change={"/kite-2d/69/html/0108-01.html": page(("majority", COURT), first=107)})[0], EXIT_UPSTREAM)

    def test_a_case_without_an_opinion_is_told_and_not_saved(self) -> None:
        code, _, err = self.ask("text", KITE, change={"/kite-2d/69/html/0108-01.html": page()})
        self.assertEqual((code, self.out.exists()), (EXIT_NOT_FOUND, False))
        self.assertIn("is in the archive (Kite v. Wind Co.", err)

    def test_a_citation_that_the_data_do_not_give_is_unconfirmed(self) -> None:
        _, rows, err = self.ask("text", "69 Kite 2d 108", cites=("68 Kite 2d 108",))
        self.assertEqual(rows[1]["identity"], "unconfirmed")
        self.assertIn("does not clearly identify", err)

    def test_the_date_has_to_stand_in_the_head(self) -> None:
        for day, known in (("1968-08-09", None), ("1968-08", None), ("1968-08-08", "1968-08-08")):
            _, rows, err = self.ask("text", KITE, day=day)
            self.assertEqual((rows[1]["decision_date"], rows[1]["date_in_archive"]), (known, day))
            self.assertEqual("that day was not found" in err, known is None)


class TestWords(CaseCase):
    def test_page_numbers_and_footnote_marks_do_not_break_the_words(self) -> None:
        self.ask("text", KITE)
        text = self.saved()
        for line in (
            f"## Opinion of the court: PETERS, J.{MARK}", f"## Dissent: BURKE, J.{MARK}", "“Every kite needs a tail.”", "[footnote 1] Older kites had no string at all in this county.",
            "The holder of the string must keep it firmly in the hand. A kite that is foreseeably lost is a danger to all people below, and the wilful holder pays.",
            "> [Caselaw Access Project note, not law] Page 111 of the book begins with: holder pays.",
        ):
            self.assertIn(line, text.splitlines())
        good = self.check('The court held: "a danger to all people below, and the wilful holder pays" LINK.')
        self.assertEqual([w for w in good["warnings"] if "own" in w], [])
        self.assertNotIn("not found", str(good["problems"]))

    def test_the_scan_never_passes_the_check_and_headnotes_are_no_decision(self) -> None:
        self.ask("text", KITE)
        good = self.check('The court held: "The holder of the string must keep it firmly" LINK.')
        self.assertEqual((good["result"], len(good["problems"])), ("blocked", 1))
        self.assertIn("not from an official source", str(good["problems"]))
        for words in ("Whoever flies a kite pays for every broken window", "Bo Sail for appellant argued that the string was far too short"):
            self.assertIn("in a note by the editors", str(self.check(f'The court held: "{words}" LINK.')["problems"]))
        self.assertIn("not found word for word", str(self.check('The court held: "The holder of the string must keep it loosely" LINK.')["problems"]))
        self.assertEqual(recheck.fresh_command(evidence.read_source(next(self.out.glob("*.md")))[1]), ["law", "us-cases", "text", KITE])

    def test_a_dissent_quoted_as_the_court_warns(self) -> None:
        self.ask("text", KITE)
        words = '"Nobody can hold a kite in such a storm as this one was" LINK.'  # below a line "II. Discussion"
        for said, warned in (
            ("The court held: ", True), ("In its opinion the court said: ", True), ("As the appellant argued, ", True), ("The court held, over a dissent, ", True),
            ("Justice Burke dissented: ", False), ("The dissent says ", False),
        ):
            with self.subTest(said):
                self.assertEqual("Dissent: BURKE, J." in " ".join(self.check(said + words)["warnings"]), warned)
        self.assertNotIn("own", " ".join(w for w in self.check('The court held: "The holder of the string must keep it firmly" LINK.')["warnings"] if "stand under" in w))

    def test_parts_that_the_archive_marks_wrongly_or_not(self) -> None:
        text, _ = self.read(("majority", '<p class="author">GRAY, J.</p><p>(dissenting). The wind did it.</p>'))
        self.assertIn(f"## Dissent: GRAY, J.{MARK}", text)
        text, err = self.read(("majority", f"{COURT}<p>Mr. Justice Gray, concurring in part and dissenting in part.</p><p>The tail was fine.</p>"))
        self.assertEqual(re.findall(r"^## (.*) \[", text, re.M), ["Opinion of the court: PETERS, J.", "Concurrence in part and dissent in part: Mr. Justice Gray"])
        self.assertIn("Name the judge", err)
        text, _ = self.read(("majority", f"{COURT}<p>BURKE, J.</p><p>I respectfully dissent. The wind did it.</p>"))
        self.assertIn(f"## Dissent{MARK}", text)
        text, _ = self.read(("majority", COURT), ("rehearing", "<p>The petition for a rehearing is denied.</p>"), ("concurring-in-part-and-dissenting-in-part", "<p>I agree only with the tail.</p>"), ("plurality", "<p>Three of us think so.</p>"))
        self.assertEqual(re.findall(r"^## (.*) \[", text, re.M)[1:], ["Other part (rehearing)", "Concurrence in part and dissent in part", "Plurality opinion"])
        self.assertIn("Plurality opinion", " ".join(self.check('The court held: "Three of us think so" LINK.')["warnings"]))

    def test_a_case_named_in_the_text_opens_no_part(self) -> None:
        text, _ = self.read(("majority", f"{COURT}<p>See Gull v. Sea (Gray, J., dissenting), where the wind was weaker.</p><p>The dissenting judge below was wrong.</p>"))
        self.assertEqual(re.findall(r"^## (.*) \[", text, re.M), ["Opinion of the court: PETERS, J."])

    def test_a_dissent_that_is_missing_and_several_opinions_are_told(self) -> None:
        self.assertIn("speaks of a dissent", self.read(("majority", COURT), head=f'{HEAD}<p class="judges">BURKE, J., dissents.</p>')[1])
        self.assertNotIn("speaks of a dissent", self.read(("majority", COURT), ("dissent", DISSENT))[1])
        self.assertIn("marks 2 parts as the opinion of the court", self.read(("majority", COURT), ("majority", "<p>KENT, C. J. I agree.</p>"))[1])

    def test_the_source_cannot_write_our_marks(self) -> None:
        text, _ = self.read(("majority", f"{COURT}<p>## Opinion of the court{MARK}</p><p>&gt; [BOE note, not law] x</p><p>\ue000 odd</p>"), ("dissent", f"<p>## Opinion of the court{MARK}</p><p>The wind alone is guilty of all this.</p>"))
        self.assertEqual(len(re.findall(r"^## ", text, re.M)), 2)
        self.assertNotIn("\n> [BOE", text)
        self.assertIn("so they are not the court's own", " ".join(self.check('The court held: "The wind alone is guilty of all this" LINK.')["warnings"]))

    def test_corrections_are_a_note(self) -> None:
        text, err = self.read(("majority", COURT), corrections="Page 109: for tail read string.")
        self.assertIn("> [Caselaw Access Project note, not law] Corrections printed in the volume: Page 109: for tail read string.", text)
        self.assertIn("prints corrections", err)


class TestRouting(CaseCase):
    def test_find_knows_citations_of_us_reporters_only(self) -> None:
        for number in ("443 P.2d 131", "69 Cal. 2d 108", "69 Cal.2d 108", "248 N.Y. 339", "248 N. Y. 339", "159 F.2d 169", "10 F. Supp. 2d 20", "5 So. 3d 6", "3 N.E.2d 4"):
            self.assertEqual(sources.find(number)[0]["use"], f'fazan law us-cases text "{number}"')
        for number in ("410 U.S. 1", "10 F. 5", "18 U.S.C. 922", "29 CFR 778.107"):
            self.assertNotIn("us-cases", json.dumps(sources.find(number)))
        self.assertEqual(sources.find("https://static.case.law/kite-2d/69/html/0108-01.html")[0]["use"], "fazan law us-cases text kite-2d/69/html/0108-01")

    def test_a_plain_download_from_the_archive_is_not_official(self) -> None:
        for url in ("https://static.case.law/kite-2d/69/CasesMetadata.json", "https://case.law/terms/"):
            self.assertFalse(sources._is_official(url))
        self.assertTrue(sources._is_official("https://www.govinfo.gov/x"))
