"""Offline tests for fazan/de_courts.py, on small invented decisions in the form the German portal gives them."""
from __future__ import annotations

import argparse
from unittest import mock

import httpx

from fazan import de_courts, doubts, evidence, law, passages, recheck, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase

API = "/v1/rechtsprechung"
KITE, COSTS = "KORE999990001", "KORE999990002"
ECLI = "ECLI:DE:BGH:2031:040331UVIIIZR999.30.0"
XML = """<?xml version="1.0" encoding="utf-8"?>
<akn:akomaNtoso xmlns:akn="http://docs.oasis-open.org/legaldocml/ns/akn/3.0" xmlns:ris="http://rechtsinformationen.bund.de/schema/ris/0.1">
 <akn:judgment name="/akn/ontology/de/concept/documenttype/bund/rechtsprechung/{what}"><akn:meta><akn:identification><akn:FRBRWork>
  <akn:FRBRalias name="dokumentnummer" value="{doc}"/><akn:FRBRalias name="ecli" value="{ecli}"/>
  <akn:FRBRalias name="aktenzeichen" value="VIII ZR 999/30"/><akn:FRBRalias name="aktenzeichen" value="7 A 2/30 (7 A 14/29)"/>
  <akn:FRBRdate date="{day}" name="entscheidungsdatum"/></akn:FRBRWork></akn:identification>{later}</akn:meta>
  <akn:judgmentBody>{body}</akn:judgmentBody></akn:judgment></akn:akomaNtoso>"""
P = '<akn:hcontainer name="Randnummer"><akn:num>{}</akn:num><akn:content>{}</akn:content></akn:hcontainer>'
PART = '<akn:{} ris:domainTerm="{}">{}</akn:{}>'


def part(tag: str, term: str, *inner: str) -> str:
    return PART.format(tag, term, "\n   ".join(inner), tag)


HEADNOTE = part("introduction", "Leitsatz", '<akn:p>Wer die Schnur hält, haftet für den Drachen <akn:ref class="border-number-link" href="#randnummer-5">5</akn:ref>.</akn:p>')
TENOR = part("decision", "Tenor", "<akn:p>Die Revision wird zurückgewiesen.</akn:p>")
FACTS = part("background", "Tatbestand", P.format(1, "<akn:p>Der Kläger ließ am See einen roten Drachen steigen.</akn:p>"))
REASONS = part(
    "motivation", "Entscheidungsgründe", "<akn:p>A.</akn:p>",
    P.format(2, "<akn:p>Das Berufungsgericht hat zur Begründung ausgeführt:</akn:p>"),
    P.format(3, "<akn:p>Der Drachen sei allein vom Wind bewegt worden.</akn:p>"),
    "<akn:foreign><ris:h1>B.</ris:h1></akn:foreign>",
    P.format(4, "<akn:p>Diese Beurteilung hält der Nachprüfung nicht stand.</akn:p>"),
    P.format(5, '<akn:p>Den Drachen beherrscht,<akn:br/>wer die <akn:i>Schnur</akn:i> hält, auch bei 10<akn:sup>6</akn:sup> m<akn:sup>2</akn:sup>.</akn:p><akn:p>Zweiter Absatz.</akn:p>'),
    "<akn:foreign><ris:table><ris:tr><ris:td><akn:p>Länge</akn:p></ris:td><ris:td><akn:p>12</akn:p><akn:p>m</akn:p></ris:td></ris:tr>"
    "<ris:tr><ris:td><akn:foreign><ris:table><ris:tr><ris:td>innen</ris:td><ris:td>1</ris:td></ris:tr><ris:tr><ris:td>unten</ris:td><ris:td>2</ris:td></ris:tr></ris:table></akn:foreign></ris:td></ris:tr></ris:table></akn:foreign>",
    "<akn:unheardOf>Fremdes Element.</akn:unheardOf>",
)
DISSENT = part("motivation", "Abweichende Meinung", "<akn:p>Abweichende Meinung der Richterin Erfunden</akn:p>", P.format(1, "<akn:p>Ich halte allein den Wind für verantwortlich.</akn:p>"))
LATER = (
    '<akn:analysis><ris:nachgehendeEntscheidung><ris:dokumenttyp>Beschluss</ris:dokumenttyp><ris:entscheidungsdatum>2032-01-10</ris:entscheidungsdatum>'
    '<ris:aktenzeichen>1 BvR 999/31</ris:aktenzeichen><ris:gericht showAs="BVerfG"/></ris:nachgehendeEntscheidung></akn:analysis>'
)


def xml(body: str = HEADNOTE + TENOR + FACTS + REASONS, *, doc: str = KITE, what: str = "entscheidung", day: str = "2031-03-04", later: str = "") -> str:
    return XML.format(body=body, doc=doc, what=what, day=day, later=later, ecli=ECLI)


def item(doc: str = KITE, day: str = "2031-03-04", **more) -> dict:
    return {
        "documentNumber": doc, "ecli": ECLI if doc == KITE else None, "headline": f"BGH, Urteil vom {day} - VIII ZR 999/30", "titleLine": "(Drachen)", "decisionDate": day,
        "fileNumbers": ["VIII ZR 999/30", "7 A 2/30 (7 A 14/29)"], "courtType": "BGH", "courtName": "BGH", "documentType": "Urteil", "@id": f"{API}/{doc}", **more,
    }


def about(doc: str = KITE, **more) -> dict:
    return {
        "dokumentNummer": doc, "kurztitel": "BGH, Urteil vom 4. März 2031 - VIII ZR 999/30", "datum": "2031-03-04", "datumsTyp": "Entscheidungsdatum", "gericht": "BGH", "dokumenttyp": "Urteil",
        "vorabdokument": False, "encoding": [{"encodingFormat": "application/xml", "contentUrl": f"{API}/{doc}/{doc}.xml"}], **more,
    }


class CourtCase(EsCase):
    def ask(self, *argv: str, items: list | None = None, search=None, page=None, file=None):
        items = [item()] if items is None else items

        def serve(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.host, "testphase.rechtsinformationen.bund.de")
            path = request.url.path
            if path == API:
                return search or httpx.Response(200, json={"totalItems": len(items), "member": [{"item": i} for i in items]})
            if path.endswith(".xml"):
                return file if isinstance(file, httpx.Response) else httpx.Response(200, text=file or xml(), headers={"content-type": "application/xml"})
            return page if isinstance(page, httpx.Response) else httpx.Response(200, json=page or about()) if path == f"{API}/{KITE}" else httpx.Response(404)

        return self.run_cli(["de-courts", *argv], serve)

    def saved(self) -> tuple[str, dict]:
        return evidence.read_source(next(self.out.glob("*.md")))


class TestText(CourtCase):
    def test_a_decision_is_read_by_every_number_it_has(self) -> None:
        for asked in ("VIII ZR 999/30", "viii  zr 999/30", "7 A 2.30", "7 A 14/29", "VIII ZR 999/30 u.a.", ECLI, ECLI.upper(), KITE, KITE.lower(),
                      f"https://testphase.rechtsinformationen.bund.de/gerichtsentscheidungen/{KITE}", f"https://testphase.rechtsinformationen.bund.de{API}/{KITE}/{KITE}.html",
                      f"https://www.rechtsprechung-im-internet.de/jportal/?quelle=jlink&docid=jb-{KITE}&psml=x"):
            with self.subTest(asked):
                code, rows, err = self.ask("text", asked)
                self.assertEqual((code, [r["format"] for r in rows]), (0, ["xml", "markdown_from_xml"]), err)
                r = rows[1]
                self.assertEqual((r["id"], r["kind"], r["official"], r["jurisdiction"], r["identity"], r["court"], r["ecli"]), (KITE, "judgment", True, "de", "confirmed", "BGH", ECLI))
                self.assertEqual((r["version_or_as_of"], r["decision_date"], r["citation_url"]), ("2031-03-04", "2031-03-04", f"https://testphase.rechtsinformationen.bund.de/gerichtsentscheidungen/{KITE}"))
        self.ask("text", "7 A 2.30")
        self.assertEqual(self.requests[0].url.params["fileNumber"], "7 A 2/30")
        body, record = self.saved()
        self.assertIn("trial service", (self.out / record["file"]).read_text(encoding="utf-8"))
        self.assertIn("## Tenor", body)
        self.assertEqual(recheck.fresh_command(record)[:3], ["law", "de-courts", "text"])

    def test_every_part_stands_under_its_name_and_nothing_is_lost(self) -> None:
        self.ask("text", KITE, file=xml(HEADNOTE + TENOR + FACTS + REASONS + DISSENT))
        lines = [line for line in self.saved()[0].splitlines() if line]
        self.assertEqual(lines, [
            passages.note("Leitsatz") + "Wer die Schnur hält, haftet für den Drachen .", "## Tenor", "Die Revision wird zurückgewiesen.", "## Tatbestand", "[1] Der Kläger ließ am See einen roten Drachen steigen.",
            "## Entscheidungsgründe", "A.", "[2] Das Berufungsgericht hat zur Begründung ausgeführt:", "[3] Der Drachen sei allein vom Wind bewegt worden.", "### B.",
            "[4] Diese Beurteilung hält der Nachprüfung nicht stand.", "[5] Den Drachen beherrscht, wer die Schnur hält, auch bei 10⁶ m².", "Zweiter Absatz.", "Länge | 12 m", "innen | 1", "unten | 2",
            "Fremdes Element.", "## Abweichende Meinung", "Abweichende Meinung der Richterin Erfunden", "[1] Ich halte allein den Wind für verantwortlich.",
        ])

    def test_right_words_pass_and_a_wrong_word_or_the_headnote_blocks(self) -> None:
        self.ask("text", KITE, file=xml(HEADNOTE + TENOR + FACTS + REASONS + DISSENT))
        answer = self.out.parent / "answer.md"

        def check(quote: str, said: str = "The court held") -> dict:
            answer.write_text(f'{said}: "{quote}" [VIII ZR 999/30](out/DE_{KITE}.md).\n', encoding="utf-8")
            return evidence.verify(answer, {}, general=True)

        for quote, result in (("Diese Beurteilung hält der Nachprüfung nicht stand", "passed"), ("Diese Beurteilung hält der Nachprüfung durchaus stand", "blocked"), ("Wer die Schnur hält, haftet für den Drachen", "blocked")):
            self.assertEqual(check(quote)["result"], result, quote)
        self.assertNotIn("own", " ".join(check("Diese Beurteilung hält der Nachprüfung nicht stand")["warnings"]))
        for quote, told in (("Der Kläger ließ am See einen roten Drachen steigen", "Tatbestand"), ("Der Drachen sei allein vom Wind bewegt worden", "court below"), ("Ich halte allein den Wind für verantwortlich", "Abweichende")):
            self.assertIn(told, " ".join(check(quote)["warnings"]), quote)

    def test_what_is_missing_or_added_is_told(self) -> None:
        image = part("motivation", "Gründe", P.format(1, '<akn:p>Der Drachen <akn:img alt="Abbildung" src="bild1.jpg"/> ist rot.</akn:p>'))
        remark = part("motivation", "Sonstiger Langtext", "<akn:p>Der Tenor wurde berichtigt.</akn:p>")
        for file, page, told in (
            (xml(FACTS + REASONS), None, "without its operative part"), (xml(TENOR), None, "no reasons"), (xml(TENOR + image), None, "1 image(s)"), (xml(TENOR + REASONS + DISSENT), None, "a dissent"),
            (xml(TENOR + REASONS + remark), None, "Sonstiger Langtext"), (xml(later=LATER), None, "BVerfG Beschluss 2032-01-10 1 BvR 999/31"), (xml(), about(vorabdokument=True), "early version"),
        ):
            code, rows, err = self.ask("text", KITE, file=file, page=page)
            self.assertEqual(code, 0)
            self.assertIn(told, err)
        self.ask("text", KITE, file=xml(TENOR + REASONS + remark))
        self.assertIn(passages.note("Sonstiger Langtext") + "Der Tenor wurde berichtigt.", self.saved()[0])
        self.assertEqual(self.ask("text", KITE)[2], "")  # nothing to tell about a whole decision

    def test_a_day_that_is_not_certainly_that_of_the_decision_is_not_given(self) -> None:
        for page, file in ((about(datumsTyp="Zustellungsdatum"), xml()), (about(), xml(day="2031-03-05"))):
            code, rows, err = self.ask("text", KITE, page=page, file=file)
            self.assertEqual((code, rows[1]["version_or_as_of"], rows[1]["decision_date"]), (0, None, None))
            self.assertIn("no certain day", err)

    def test_several_decisions_with_one_number_are_listed(self) -> None:
        code, rows, err = self.ask("text", "VIII ZR 999/30", items=[item(COSTS, "2031-09-01"), item()])
        self.assertEqual((code, [r["id"] for r in rows], rows[0]["fetch"]), (EXIT_USAGE, [KITE, COSTS], f"fazan law de-courts text {KITE}"))
        self.assertIn("choose", err)

    def test_a_pending_case_or_a_headnote_alone_is_no_decision(self) -> None:
        code, rows, err = self.ask("text", KITE, file=xml(part("motivation", "Rechtsfrage (gesamt)", "<akn:p>Haftet der Wind?</akn:p>"), what="anhaengiges-verfahren"))
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        self.assertIn("pending", err)
        code, rows, err = self.ask("text", KITE, file=xml(HEADNOTE))
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        self.assertIn("only Leitsatz", err)

    def test_an_unknown_number_and_a_moved_address_are_told_apart(self) -> None:
        for asked in ("VIII ZR 998/30", ECLI.replace("999", "998")):
            code, _, err = self.ask("text", asked, items=[])
            self.assertEqual(code, EXIT_NOT_FOUND)
            self.assertIn("does not show that there is none", err)
        self.assertEqual(self.ask("text", COSTS)[0], EXIT_NOT_FOUND)
        self.assertEqual(self.ask("text", COSTS, items=[item(**{"@id": f"/v2/decisions/{KITE}"})])[0], EXIT_UPSTREAM)
        gone = httpx.Response(410, json={"errors": [{"code": "gone", "message": "Use /v2 instead."}]})
        for asked, how in (
            (COSTS, {"search": httpx.Response(404)}), (KITE, {"page": gone}), (KITE, {"page": httpx.Response(200, text="<html>")}), (KITE, {"page": about(COSTS)}), (KITE, {"page": about(encoding=[])}),
            (KITE, {"file": httpx.Response(404)}), (KITE, {"file": xml(doc=COSTS)}), ("VIII ZR 999/30", {"search": gone}), ("VIII ZR 999/30", {"search": httpx.Response(404)}),
            ("VIII ZR 99/30", {}), (ECLI.replace("999", "998"), {}),  # the portal passed over the condition
            ("I ZR 5/30", {"items": [item(fileNumbers=["I ZR 5/30"])]}),  # the document carries another number than the list
        ):
            self.assertEqual(self.ask("text", asked, **how)[:2], (EXIT_UPSTREAM, []), (asked, how))

        with self.assertRaises(SystemExit) as end:  # `law` ends every run on such a file
            law._do(argparse.Namespace(fn=lambda _: self.ask("text", KITE, file="<a><b></a>")))
        self.assertEqual(end.exception.code, EXIT_UPSTREAM)

    def test_other_numbers_are_refused_and_not_sent(self) -> None:
        for asked in ("banana", "ECLI:DE:OLGHAM:2031:0304.5U7.30.00", "ECLI:AT:OGH0002:2031:X", "2031", "https://example.org/x"):
            self.assertEqual((self.ask("text", asked)[0], self.requests), (EXIT_USAGE, []), asked)
        for number in ("28 W (pat) 50/18", "B 14 AS 5/20 R", "X ZR 11/20", "10 ABR 33/15", "AnwZ (Brfg) 1/20", "GmS-OGB 1/10", "1 StR 5/20", "2 BvR 780/16", "4 Ni 5/20 (EP)", "II R 12/20", "VIIIZR 220/10"):
            self.assertTrue(de_courts._FILE_NUMBER.fullmatch(number), number)
        self.assertFalse(de_courts._has("VIII ZR 99/3", ["VIII ZR 99/30"]))
        self.assertFalse(de_courts._has("I ZR 99/30", ["VIII ZR 99/30"]))


class TestSearch(CourtCase):
    def test_conditions_are_passed_on(self) -> None:
        code, rows, err = self.ask("search", "Drachen Schnur", "--court", "BGH", "--type", "Urteil", "--from", "20310101", "--to", "2031-12-31", "--limit", "3")
        self.assertEqual((code, rows[0]["id"], rows[0]["decision_date"], rows[0]["fetch"]), (0, KITE, "2031-03-04", f"fazan law de-courts text {KITE}"))
        self.assertEqual(dict(self.requests[0].url.params), {"searchTerm": "Drachen Schnur", "court": "BGH", "typeGroup": "Urteil", "dateFrom": "2031-01-01", "dateTo": "2031-12-31", "size": "3"})
        self.assertIn("not yet complete", err)
        self.ask("search", "--file-number", "7 A 2.30")
        self.assertEqual(dict(self.requests[0].url.params), {"fileNumber": "7 A 2/30", "sort": "-date", "size": "10"})
        self.assertEqual(self.ask("search", "--ecli", ECLI)[0], 0)

    def test_nothing_found_proves_nothing_and_a_failure_is_no_answer(self) -> None:
        code, _, err = self.ask("search", "Unterseeboot", items=[])
        self.assertEqual(code, EXIT_NOT_FOUND)
        self.assertIn("does not show that there is none", err)
        for answer in (httpx.Response(404), httpx.Response(410, json={"errors": []}), httpx.Response(422), httpx.Response(200, text="<html>"), httpx.Response(200, json=[]), httpx.Response(200, json={"totalItems": 0}),
                       httpx.Response(200, json={"totalItems": 5, "member": []}), httpx.Response(200, json={"totalItems": 1, "member": [{"item": {"x": 1}}]})):
            self.assertEqual(self.ask("search", "Drachen", search=answer)[:2], (EXIT_UPSTREAM, []), answer)

    def test_an_answer_that_passes_over_a_condition_is_refused(self) -> None:
        for argv in (["--court", "BAG"], ["--from", "20310401"], ["--to", "20310101"], ["--file-number", "VIII ZR 1/30"], ["--ecli", ECLI + "1"]):
            code, rows, err = self.ask("search", "Drachen", *argv)
            self.assertEqual((code, rows), (EXIT_UPSTREAM, []), argv)
            self.assertIn("do not fit", err)

    def test_what_cannot_be_asked_is_refused_and_not_sent(self) -> None:
        for argv in ([""], ["x", "--limit", "0"], ["x", "--limit", "101"], ["x", "--from", "20311301"], ["x", "--from", "20320101", "--to", "20310101"], ["--file-number", "x"], ["--ecli", "ECLI:DE:LGX:2031:1"]):
            self.assertEqual((self.ask("search", *argv)[0], self.requests), (EXIT_USAGE, []), argv)

    def test_it_asks_slowly(self) -> None:
        with mock.patch.object(de_courts, "cached_get", side_effect=SystemExit(4)) as get:
            self.ask("text", KITE)
        self.assertGreaterEqual(get.call_args.kwargs["min_interval_s"], 1.0)


class TestRouting(EsCase):
    def test_numbers_addresses_and_names_lead_to_the_command(self) -> None:
        for number in (ECLI, "ECLI:DE:BVerfG:2031:rs20310505.2bvr999930", "VIII ZR 999/30", "IVa ZR 9/30", "2 BvR 999/30", "3 StR 9/30", "10 AZR 99/30", "B 14 AS 5/30 R", "28 W (pat) 50/30",
                       f"https://testphase.rechtsinformationen.bund.de/gerichtsentscheidungen/{KITE}", f"https://www.rechtsprechung-im-internet.de/jportal/portal/page/bsjrsprod.psml?doc.id=jb-{KITE}&doc.part=L"):
            self.assertIn("fazan law de-courts text", sources.find(number)[0]["use"], number)
        for name in ("BGH", "Bundesverfassungsgericht", "BAG", "BSG", "German federal courts"):
            self.assertIn("de-courts search", sources.find(name)[0]["use"], name)
        self.assertEqual(sources.find("ECLI:DE:OLGHAM:2031:0304.5U7.30.00")[0]["answer"], "PERSON")
        self.assertEqual(sources.find("Germany")[0]["source"], "de/laws")


class TestSpeaker(EsCase):
    def told(self, *paragraphs: str, quote: str = "", said: str = "The court held", over: str = "## Gründe") -> str:
        body = "\n".join([over, *paragraphs])
        quote = quote or paragraphs[-1]
        return doubts.of_speaker(body, [body[: body.index(quote)].count("\n")], quote, said)

    def test_german_reasons_that_report_somebody_else_are_told(self) -> None:
        opening = "[1] Das Berufungsgericht hat zur Begründung seiner Entscheidung im Wesentlichen ausgeführt:"
        for paragraphs in (
            ("[2] Der Beschwerdeführer trägt vor, der Wind habe den Drachen geholt.",), ("[2] Die Revision rügt, der Drachen fehle.",), ("[2] Nach Ansicht der Klägerin fliegt der Drachen selbst.",),
            ("[2] Die Beklagte macht im Revisionsverfahren weiter geltend, der Drachen fliege.",), ("[2] Der Drachen sei frei geflogen.",),
        ):
            self.assertIn("court below", self.told(*paragraphs), paragraphs)
        for quote in ("Die Kläger seien am See gewesen", "Die Revision macht geltend, der Drachen fehle"):  # who speaks stands in the quotation, not in the answer
            self.assertIn("court below", self.told(f"[2] {quote}.", quote=quote, said=f'The court held: "{quote}" [Rn. 2](x.md)'))
        self.assertIn("court below", self.told("A.", opening, "[2] Der Drachen flog. Das müsse genügen.", quote="Der Drachen flog"))
        self.assertEqual(self.told("A.", opening, "B.", "[3] Der Drachen flog. Das müsse genügen.", quote="Der Drachen flog"), "")

    def test_the_courts_own_words_are_not_doubted(self) -> None:
        for paragraph in ("[3] Der Drachen fliegt, es sei denn, der Wind fehlt.", "[3] Mit Recht hat das Berufungsgericht angenommen, dass der Drachen flog.", "[3] Der Senat hat bereits ausgeführt, dass der Drachen flog."):
            self.assertEqual(self.told(paragraph), "", paragraph)
        self.assertEqual(self.told("[2] Die Revision rügt, der Drachen fehle. Das trifft nicht zu.", quote="Das trifft nicht zu"), "")
        self.assertEqual(self.told("[2] Die Revision rügt, der Drachen fehle.", said="The court of appeal's view was attacked"), "")
        self.assertEqual(self.told("Il drone sei habe.", over="## Motivi"), "")  # only in German reasons

    def test_headings_of_german_judgments_tell_who_speaks(self) -> None:
        for heading, others in (("## Tatbestand", True), ("## Abweichende Meinung", True), ("## Tenor", False), ("## Gründe", False), ("## Entscheidungsgründe", False)):
            self.assertEqual(bool(self.told("[1] Der Drachen flog.", over=heading)), others, heading)
            self.assertFalse(self.told("## Gründe", "[1] Der Drachen flog.", over=heading), heading)
