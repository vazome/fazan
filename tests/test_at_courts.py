"""Decisions of Austrian courts from RIS, on small invented cases: what is saved, what only leads to a decision, and what stops a wrong answer."""
from __future__ import annotations

import json
from unittest import mock

import httpx

from fazan import at, at_courts, doubts, evidence, recheck, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase

KITE = "JJT_20310329_OGH0002_0100OB00999_30M0000_000"
EARLIER = "JJT_20300913_OGH0002_0100OB00999_30M0000_000"
NOTE_ON_KITE = "JJR_20310329_OGH0002_0100OB00999_30M0000_001"
DAY = "2021-03-29"


def part(title: str, ct: str, *lines: str) -> str:
    return f'<ueberschrift typ="titel">{title}</ueberschrift>' + "".join(f'<absatz typ="erltext" ct="{ct}">{line}</absatz>' for line in lines)


def paper(number: str, day: str, *parts: str, ecli: str = "", organ: str = "Gericht") -> str:
    """A document in the XML of RIS, with the running head that it repeats on each page."""
    head = f'<kzinhalt typ="p"><absatz typ="kz">Kopfzeile <feld>{day}</feld></absatz></kzinhalt>'
    day = ".".join(reversed(day.split("-")))
    return (
        f'<?xml version="1.0" encoding="utf-8"?><risdok xmlns="http://www.bka.gv.at"><metadaten/><nutzdaten><abschnitt nr="1">{head}{part(organ, "gericht", "OGH")}{part("Entscheidungsdatum", "entscheidungsdatum", day)}'
        f'{part("Geschäftszahl", "gz", number)}{head}{"".join(parts)}{part("European Case Law Identifier", "ecli", ecli) if ecli else ""}</abschnitt></nutzdaten><layoutdaten/></risdok>'
    )


def doc(number: str, case: str, day: str = DAY, *, app: str = "Justiz", kind: str | None = "Text", ecli: str = "", xml: str = "", **own) -> dict:
    address = f"https://ogd.ris.bka.gv.at/Dokumente/{app}/{number}/{number}"
    data = {
        "Metadaten": {"Technisch": {"ID": number, "Applikation": app}, "Judikatur": {
            **({"Dokumenttyp": kind} if kind else {}), "Geschaeftszahl": {"item": case}, "Entscheidungsdatum": day, **({"EuropeanCaseLawIdentifier": ecli} if ecli else {}), app: {"Gericht": "OGH", **own}}},
        "Dokumentliste": {"ContentReference": {"ContentType": "MainDocument", "Urls": {"ContentUrl": [{"DataType": "Xml", "Url": f"{address}.xml"}, {"DataType": "Html", "Url": f"{address}.html"}]}}},
    }
    return {"app": app, "data": data, "url": f"{address}.xml", "xml": xml or paper(case, day, part("Spruch", "spruch", "Der Drachen bleibt am Boden."), ecli=ecli)}


ECLI = "ECLI:AT:OGH0002:2021:0100OB00999.30M.0329.000"
RULING = paper(
    "10Ob999/30m", DAY,
    part("Kopf", "kopf", "Der Oberste Gerichtshof hat durch den Vizepräsidenten Univ.<gdash/>Prof. Dr. Erfunden den Beschluss gefasst:"),
    part("Norm", "norm", "ABGB §99999"),
    part("Spruch", "spruch", "Dem Revisionsrekurs wird Folge gegeben."),
    part("Text", "text", "Begründung:", "[1] Der Kläger habe die Schnur immer festgehalten.", "[Anmerkung Bearbeiter: Die Namen aller Drachen wurden geändert.] Drachen <amp/> Sohn"),
    part("Rechtliche Beurteilung", "rechtlichebeurteilung", "[2] Wer die Schnur hält, beherrscht den Drachen<fnzeichen>1</fnzeichen> im Sinn des B<gdash/>VG.<aw/>", "\uf0b7<tab/>Wind"),
    "<fnen><fntext nr=\"1\"> Erfunden, Drachenrecht 7.</fntext></fnen>",
    ecli=ECLI,
)


def docs() -> list[dict]:
    lead = {"item": {"Geschaeftszahl": "10 Ob 999/30m", "Gericht": "OGH", "Entscheidungsdatum": DAY, "DokumentUrl": f"https://ogd.ris.bka.gv.at/Dokument.wxe?Abfrage=Justiz&Dokumentnummer={KITE}"}}
    return [
        doc(KITE, "10Ob999/30m", ecli=ECLI, xml=RULING),
        doc(NOTE_ON_KITE, "10Ob999/30m; 1Ob1/31a", kind="Rechtssatz", ecli="ECLI:AT:OGH0002:2021:RS0999999", Entscheidungstexte=lead),
        doc("JJT_19", "7Ob917/11 (7Ob918/11)", "2011-03-21"),
        doc("JJR_19", "3Ob45/76", "1976-03-21", kind="Rechtssatz", Entscheidungstexte={"item": []}),
        doc("JWT_2028060032_20190915X00", "2018/06/9932", "2019-09-15", app="Vwgh", ecli="ECLI:AT:VWGH:2019:2018069932.X00", xml=paper("2018/06/9932", "2019-09-15", part("Begründung", "begruendung", "Der Wind war stark."))),
        doc("JWT_2028060032_20180922A00", "AW 2018/06/9932", "2018-09-22", app="Vwgh"),
        doc("JWR_2028060032_20190915X01", "2018/06/9932", "2019-09-15", app="Vwgh", kind="Rechtssatz", ecli="ECLI:AT:VWGH:2019:2018069932.X01"),
        doc("DSBT_1", "DSB-D999.270/0009-DSB/2018", "2018-12-05", app="Dsk", Gericht=None, EntscheidendeBehoerde="Datenschutzbehörde", Entscheidungsart="BescheidBeschwerde", Kurzinformation="Drachen",
            xml=paper("DSB-D999.270/0009-DSB/2018", "2018-12-05", part("Anfechtung beim BVwG/VwGH/VfGH", "vwghvfgh", "Dieser Bescheid ist rechtskräftig."), part("Text", "text", "Die Beschwerde wird abgewiesen."), organ="Entscheidende Behörde")),
        doc("GBK_I_1", "B-GBK I/999/26", app="Gbk", kind=None, Gericht=None, Kommission="Gleichbehandlungskommission", Entscheidungsart="Gutachten"),
        doc("JUT_VO_1", "9-9-99/00", "3001-04-25", app="Uvs", Gericht=None, EntscheidendeBehoerde="UVS Vorarlberg"),
    ]


class CourtCase(EsCase):
    def ask(self, *argv: str, held: list[dict] | None = None, api: httpx.Response | None = None, text: httpx.Response | None = None, ignore: tuple[str, ...] = ()):
        """RIS as it is: it searches the headnotes when no type is named, and says nothing of a parameter it does not know (`ignore`)."""
        held = docs() if held is None else held

        def serve(request: httpx.Request) -> httpx.Response:
            if request.url.host == "ogd.ris.bka.gv.at":
                return text or httpx.Response(200, text=next(d["xml"] for d in held if d["url"] == str(request.url)))
            self.assertEqual((request.url.host, request.url.path), ("data.bka.gv.at", "/ris/api/v2.6/Judikatur"))
            if api:
                return api
            p = {k: v for k, v in request.url.params.items() if k not in ignore}
            wanted = {kind for kind, name in (("Text", "Dokumenttyp.SucheInEntscheidungstexten"), ("Rechtssatz", "Dokumenttyp.SucheInRechtssaetzen")) if p.get(name) == "true"} or {"Rechtssatz"}
            hits = []
            for d in (d for d in held if d["app"] == p["Applikation"]):
                case = d["data"]["Metadaten"]["Judikatur"]
                squeezed = str(case["Geschaeftszahl"]["item"]).replace(" ", "").lower()
                if (
                    case.get("Dokumenttyp", "Text") in wanted and p.get("Geschaeftszahl", "").replace(" ", "").lower() in squeezed
                    and p.get("EntscheidungsdatumVon", "0") <= case["Entscheidungsdatum"] <= p.get("EntscheidungsdatumBis", "9")
                    and p.get("Suchworte", "").strip('"').lower() in (json.dumps(d["data"]) + d["xml"]).lower()
                ):
                    hits.append(d["data"])
            shown = hits[:100]
            found = {"Hits": {"#text": str(len(hits)), "@pageNumber": "1"}, **({"OgdDocumentReference": [{"Data": h} for h in shown] if len(shown) > 1 else {"Data": shown[0]}} if shown else {})}
            return httpx.Response(200, json={"OgdSearchResult": {"OgdDocumentResults": found}})

        return self.run_cli(["at-courts", *argv], serve)

    def saved(self) -> tuple[str, dict]:
        return evidence.read_source(next(self.out.glob("*.md")))


class TestText(CourtCase):
    def test_a_decision_is_found_by_each_of_its_names(self) -> None:
        page = f"https://www.ris.bka.gv.at/Dokument.wxe?Abfrage=Justiz&Dokumentnummer={KITE}"
        for asked in ("10 Ob 999/30m", "10Ob999/30M", "OGH 10 Ob 999/30m", ECLI, ECLI.lower(), KITE, page, f"https://ogd.ris.bka.gv.at/Dokumente/Justiz/{KITE}/{KITE}.html"):
            with self.subTest(asked):
                code, rows, _ = self.ask("text", asked)
                self.assertEqual((code, [r["format"] for r in rows]), (0, ["xml", "markdown_from_xml"]))
                r = rows[1]
                self.assertEqual((r["id"], r["kind"], r["official"], r["jurisdiction"], r["identity"], r["ecli"]), ("10Ob999/30m", "judgment", True, "at", "confirmed", ECLI))
                self.assertEqual((r["version_or_as_of"], r["decision_date"], r["citation_url"]), (DAY, DAY, page))
        _, record = self.saved()
        self.assertEqual(recheck.fresh_command(record)[:3], ["law", "at-courts", "text"])

    def test_the_words_are_those_of_the_page(self) -> None:
        self.ask("text", KITE)
        body, _ = self.saved()
        for line in (
            "Der Oberste Gerichtshof hat durch den Vizepräsidenten Univ.-Prof. Dr. Erfunden den Beschluss gefasst:", "Drachen & Sohn", "• Wind",
            "[2] Wer die Schnur hält, beherrscht den Drachen [1] im Sinn des B-VG.", "[1] Erfunden, Drachenrecht 7.",
        ):
            self.assertIn(f"\n{line}\n", f"{body}\n")
        self.assertNotIn("Kopfzeile", body)
        self.assertNotIn(at.SIGN, body)

    def test_quotations(self) -> None:
        self.ask("text", KITE)
        name, answer = next(self.out.glob("*.md")).name, self.out.parent / "answer.md"

        def check(quote: str) -> dict:
            answer.write_text(f'The court held: "{quote}" [10 Ob 999/30m](out/{name}).\n', encoding="utf-8")
            return evidence.verify(answer, {}, general=True)

        self.assertEqual(check("Wer die Schnur hält, beherrscht den Drachen")["result"], "passed")
        self.assertFalse(check("Wer die Schnur hält, beherrscht den Drachen")["warnings"])
        for wrong in ("Wer die Schnur verliert, beherrscht den Drachen", "ABGB §99999", "Die Namen aller Drachen wurden geändert."):
            self.assertEqual(check(wrong)["result"], "blocked", wrong)
        self.assertIn("before the court's own assessment", " ".join(check("Der Kläger habe die Schnur immer festgehalten")["warnings"]))

    def test_several_decisions_with_one_number_are_the_readers_choice(self) -> None:
        code, rows, err = self.ask("text", "10 Ob 999/30m", held=[*docs(), doc(EARLIER, "10Ob999/30m", "2020-09-13")])
        self.assertEqual((code, [(r["decision_date"], r["fetch"]) for r in rows]), (EXIT_USAGE, [(DAY, f"fazan law at-courts text {KITE}"), ("2020-09-13", f"fazan law at-courts text {EARLIER}")]))
        self.assertIn("2 decisions", err)

    def test_a_second_number_names_the_decision_and_a_longer_one_does_not(self) -> None:
        code, rows, _ = self.ask("text", "7 Ob 918/11")
        self.assertEqual((code, rows[1]["id"], rows[1]["identity"]), (0, "7Ob917/11 (7Ob918/11)", "confirmed"))
        code, rows, _ = self.ask("text", "2018/06/9932")  # RIS gives "AW 2018/06/9932" too, which is another case
        self.assertEqual((code, rows[1]["decision_date"]), (0, "2019-09-15"))
        code, rows, err = self.ask("text", "2018/06/9932", held=[d for d in docs() if "X0" not in d["url"]])
        self.assertEqual((code, [r["id"] for r in rows]), (EXIT_USAGE, ["AW 2018/06/9932"]))
        self.assertIn("no decision has exactly", err)

    def test_a_headnote_is_never_saved_but_leads_to_the_decision(self) -> None:
        for asked, target in ((NOTE_ON_KITE, KITE), ("RS0999999", KITE), ("ECLI:AT:OGH0002:2021:RS0999999", KITE), ("JWR_2028060032_20190915X01", "JWT_2028060032_20190915X00"), ("ECLI:AT:VWGH:2019:2018069932.X01", "JWT_2028060032_20190915X00")):
            with self.subTest(asked):
                code, rows, err = self.ask("text", asked)
                self.assertEqual((code, [r["fetch"] for r in rows], self.out.exists()), (EXIT_USAGE, [f"fazan law at-courts text {target}"], False))
                self.assertIn("nothing was saved", err)
        code, rows, err = self.ask("text", "3 Ob 45/76")
        self.assertEqual((code, rows, self.out.exists()), (EXIT_NOT_FOUND, [], False))
        self.assertIn("only a headnote", err)

    def test_the_kind_of_document_is_asked_for_and_looked_at(self) -> None:
        """Without the type RIS searches only headnotes."""
        self.ask("text", KITE)
        self.assertEqual(self.requests[0].url.params["Dokumenttyp.SucheInEntscheidungstexten"], "true")
        code, rows, _ = self.ask("text", "10 Ob 999/30m", ignore=("Dokumenttyp.SucheInEntscheidungstexten",))
        self.assertEqual((code, rows, self.out.exists()), (EXIT_UPSTREAM, [], False))

    def test_a_question_that_ris_did_not_understand_finds_nothing(self) -> None:
        many = [doc(f"JJT_{n}", f"1Ob{n}/30a") for n in range(140)]
        code, rows, err = self.ask("text", "10 Ob 999/30m", held=many, ignore=("Geschaeftszahl",))
        self.assertEqual((code, rows), (EXIT_UPSTREAM, []))
        self.assertIn("did not understand", err)
        code, rows, _ = self.ask("text", "10 Ob 999/30m", held=many[:3], ignore=("Geschaeftszahl",))
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))

    def test_an_authority_gives_no_judgment(self) -> None:
        for asked, body in (("DSB-D999.270/0009-DSB/2018", "Datenschutzbehörde"), ("B-GBK I/999/26", "Gleichbehandlungskommission")):
            code, rows, err = self.ask("text", asked)
            self.assertEqual((code, rows[1]["kind"], rows[1]["court"]), (0, "document", body))
            self.assertIn("not a judgment", err)
        self.ask("text", "DSB-D999.270/0009-DSB/2018")
        self.assertIn("> [RIS note, not law] Anfechtung beim BVwG/VwGH/VfGH: Dieser Bescheid ist rechtskräftig.", self.saved()[0])
        court = [doc("DSBT_2", "W999 9999999-1", app="Dsk", Gericht=None, EntscheidendeBehoerde="Bundesverwaltungsgericht")]
        self.assertEqual(self.ask("text", "DSBT_2", held=court)[1][1]["kind"], "judgment")

    def test_an_impossible_day_is_left_out(self) -> None:
        code, rows, err = self.ask("text", "9-9-99/00", "--court", "uvs")
        self.assertEqual((code, rows[1]["decision_date"], rows[1]["version_or_as_of"], rows[1]["date_on_ris"]), (0, None, None, "3001-04-25"))
        self.assertIn("cannot be right", err)

    def test_an_ecli_the_text_does_not_print(self) -> None:
        code, rows, _ = self.ask("text", "ECLI:AT:VWGH:2019:2018069932.X00")
        self.assertEqual((code, rows[1]["identity"]), (0, "confirmed"))  # it holds the case number, which the text prints
        other = doc(KITE, "10Ob999/30m", ecli=ECLI, xml=RULING.replace(ECLI, "ECLI:AT:OGH0002:2021:0100OB00998.30M.0329.000"))
        code, rows, err = self.ask("text", ECLI, held=[other])
        self.assertEqual((code, rows[1]["identity"]), (0, "unconfirmed"))
        self.assertIn("does not clearly identify itself", err)

    def test_another_or_an_empty_document_is_not_saved(self) -> None:
        for xml in (RULING.replace("10Ob999/30m", "10Ob998/30m"), RULING.replace("29.03.2021", "30.03.2021"), paper("10Ob999/30m", DAY, part("Leitsatz", "leitsatz", "Drachen"))):
            code, rows, _ = self.ask("text", KITE, held=[doc(KITE, "10Ob999/30m", xml=xml)])
            self.assertEqual((code, rows, self.out.exists()), (EXIT_UPSTREAM, [], False))

    def test_a_picture_is_told(self) -> None:
        xml = paper("10Ob999/30m", DAY, part("Spruch", "spruch", "Das Bild: <binary><src>/a.png</src></binary>"))
        code, rows, err = self.ask("text", KITE, held=[doc(KITE, "10Ob999/30m", xml=xml)])
        self.assertEqual((code, "pictures" in rows[1]["not_read"], "a part of this decision" in err), (0, True, True))

    @mock.patch("fazan._http.time.sleep", new=lambda seconds: None)  # the pause before a second try
    def test_missing_failing_and_unknown_are_told_apart(self) -> None:
        for asked, code in (
            ("99 Ob 999/99z", EXIT_NOT_FOUND), (KITE.replace("999", "998"), EXIT_NOT_FOUND), ("ECLI:AT:VFGH:2031:G1.2031", EXIT_NOT_FOUND),
            ("banana", EXIT_USAGE), ("BGBl. I Nr. 1/2020", EXIT_USAGE), ("ECLI:AT:XYZ:2031:1", EXIT_USAGE), ("9-9-99/00", EXIT_USAGE),
        ):
            self.assertEqual(self.ask("text", asked)[:2], (code, []), asked)
        refused = httpx.Response(200, json={"OgdSearchResult": {"Error": {"Message": "Schema"}}})
        announced = httpx.Response(200, json={"OgdSearchResult": {"OgdDocumentResults": {"Hits": {"#text": "1", "@pageNumber": "1"}}}})
        for how in ({"api": httpx.Response(503)}, {"api": httpx.Response(200, text="<html>")}, {"api": refused}, {"api": announced}, {"text": httpx.Response(404)}, {"text": httpx.Response(200, text="<html/>")}):
            self.assertEqual(self.ask("text", KITE, **how)[:2], (EXIT_UPSTREAM, []), how)

    def test_each_form_of_number_goes_to_its_court(self) -> None:
        for number, court in (
            ("1 R 76/21d", "Justiz"), ("G 139/2019", "Vfgh"), ("W I-6/2016", "Vfgh"), ("B1404/03", "Vfgh"), ("Ra 2015/08/0143", "Vwgh"), ("89/16/0082", "Vwgh"), ("W101 2345895-1/2E", "Bvwg"),
            ("LVwG-2026/33/2670-6", "Lvwg"), ("K122.011/0016-DSK/2013", "Dsk"), ("B5 420.141-2/2012", "AsylGH"), ("611.811/0010-BKS/2013", "Bks"), ("VKS-961040/13", "Verg"), ("US 8B/2013/14-4", "Umse"), ("A1-PVAB/26", "Pvak"),
        ):
            self.assertEqual([c.application for c in at_courts._asked(number, None).courts], [court], number)
        self.assertEqual([c.application for c in at_courts._asked("2026-0.863.263", None).courts], ["Dsk", "Dok"])
        self.assertEqual((at_courts._asked("W101 2345895-1/2E", None).value, at_courts._asked("B5 420.141-2/2012", None).value), ("W101 2345895-1", "B5 420141-2/2012"))


class TestSearch(CourtCase):
    def test_words_days_and_court(self) -> None:
        code, rows, err = self.ask("search", "Schnur", "--from", "20210101", "--to", "2021-12-31")
        self.assertEqual((code, [r["id"] for r in rows], [r.url.params["Applikation"] for r in self.requests]), (0, ["10Ob999/30m"], ["Justiz", "Vfgh", "Vwgh"]))
        sent = self.requests[0].url.params
        self.assertEqual((sent["Suchworte"], sent["EntscheidungsdatumVon"], sent["EntscheidungsdatumBis"], sent["Dokumenttyp.SucheInEntscheidungstexten"]), ("Schnur", "2021-01-01", "2021-12-31", "true"))
        self.assertIn("Ask for the others with --court", err)
        code, rows, _ = self.ask("search", "Beschwerde", "--court", "dsk")
        self.assertEqual((code, rows[0]["note_by_editors"], len(self.requests)), (0, "Drachen", 1))

    def test_an_answer_to_another_question_is_no_result(self) -> None:
        for ignored in ("EntscheidungsdatumVon", "Dokumenttyp.SucheInEntscheidungstexten"):
            self.assertEqual(self.ask("search", "--from", "20200101", "--court", "justiz", ignore=(ignored,))[:2], (EXIT_UPSTREAM, []), ignored)

    def test_what_cannot_be_asked_is_not_sent(self) -> None:
        for argv in ([""], ["x", "--limit", "0"], ["x", "--limit", "5000"], ["x", "--from", "20311301"], ["x", "--from", "20320101", "--to", "20310101"]):
            self.assertEqual((self.ask("search", *argv)[0], self.requests), (EXIT_USAGE, []), argv)

    def test_nothing_found(self) -> None:
        code, rows, err = self.ask("search", "Unterseeboot")
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        self.assertIn("does not show that there is none", err)

    def test_it_asks_at_the_pace_of_ris(self) -> None:
        with mock.patch.object(at, "cached_get", side_effect=SystemExit(4)) as get:
            self.ask("search", "Drachen")
        self.assertGreaterEqual(get.call_args.kwargs["min_interval_s"], 2.0)


class TestRouting(EsCase):
    def test_numbers_and_addresses_lead_to_the_command(self) -> None:
        for number in (ECLI, "ECLI:AT:DSB:2018:DSB.D999.270.0009.DSB.2018", "10 Ob 999/30m", "14Os106/26h", "9 ObA 107/14x", "Ra 2015/08/0143", "W101 2345895-1"):
            self.assertIn("fazan law at-courts text", sources.find(number)[0]["use"], number)
        page = f"https://www.ris.bka.gv.at/Dokument.wxe?Abfrage=Justiz&Dokumentnummer={KITE}"
        self.assertEqual(sources.find(page)[0]["use"], f"fazan law at-courts text {KITE}")
        self.assertFalse(sources.is_national_law(page))
        law = "https://www.ris.bka.gv.at/Dokument.wxe?Abfrage=Bundesnormen&Dokumentnummer=NOR40000001"
        self.assertTrue(sources.is_national_law(law))
        self.assertNotIn("at-courts", sources.find(law)[0]["use"])
        self.assertIn("at-courts search", sources.find("Oberster Gerichtshof")[0]["use"])
        self.assertIn("--court dsk", sources.find("Datenschutzbehörde")[0]["use"])
        self.assertIn("fazan search --in at", sources.find("Austria")[0]["use"])


class TestSpeaker(EsCase):
    def test_headings_of_austrian_decisions_tell_who_speaks(self) -> None:
        def told(text: str) -> bool:
            text += "\nDer Drachen flog davon."
            return bool(doubts.of_speaker(text, [text.count("\n")], "x", "The court held this"))

        for heading in ("A. Vorbringen der Parteien und Verfahrensgang", "I. Verfahrensgang:", "III. Antragsvorbringen und Vorverfahren", "I. Antrag", "II. Sachverhalt, Beschwerdevorbringen und Vorverfahren", "## Text (before the court's own assessment)"):
            self.assertTrue(told(heading), heading)
            for court in ("## Rechtliche Beurteilung", "II. Das Bundesverwaltungsgericht hat erwogen:", "1. Feststellungen:", "2. Beweiswürdigung:", "IV. Erwägungen", "D. In rechtlicher Hinsicht folgt daraus:", "II. Rechtslage", "C. Sachverhaltsfeststellungen"):
                self.assertFalse(told(f"{heading}\nWorte.\n{court}"), f"{heading} / {court}")
        self.assertFalse(told("Der Antrag wird abgewiesen"))
