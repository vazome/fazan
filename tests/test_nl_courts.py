"""Offline tests for fazan/nl_courts.py, on small invented decisions in the form data.rechtspraak.nl gives them."""
from __future__ import annotations

from unittest import mock
from xml.sax.saxutils import escape

import httpx

from fazan import doubts, evidence, nl_courts, recheck, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase

KITE = "ECLI:NL:RBAMS:2023:99901"
ADVICE = "ECLI:NL:PHR:2023:99902"
PAGE = "https://uitspraken.rechtspraak.nl/details?id="
OWMS = "http://standaarden.overheid.nl/owms/terms/"
COURTS = [
    ("Hoge_Raad_der_Nederlanden", "Hoge Raad", "HR", "1838-01-01", ""), ("Rechtbank_Amsterdam", "Rechtbank Amsterdam", "RBAMS", "1913-01-01", ""), ("Gerechtshof_Amsterdam", "Gerechtshof Amsterdam", "GHAMS", "1913-01-01", ""),
    ("Rechtbank_s-Gravenhage", "Rechtbank 's-Gravenhage", "RBSGR", "1913-01-01", "2012-12-31"),
]
UNKNOWN = httpx.Response(404, json={"title": "Not Found", "status": 404})
TEXT = """<uitspraak.info><para>vonnis</para><bridgehead>RECHTBANK AMSTERDAM</bridgehead><parablock><para>De Vlieger B.V.,<?linebreak?>gevestigd te Amsterdam,</para></parablock></uitspraak.info>
<section><title><nr>1</nr>De feiten</title><paragroup><nr>1.1.</nr><para>De vlieger was <emphasis role="bold">rood</emphasis> en woog 10<superscript>3</superscript> gram.<footnote-ref linkend="a" /> Hij vloog.</para></paragroup></section>
<section><title><nr>2</nr>Het geschil</title><paragroup><nr>2.1.</nr><para>[eiser] vordert dat de vlieger wordt teruggegeven aan de wind.</para></paragroup></section>
<section role="overwegingen"><title><nr>3</nr>De beoordeling</title><paragroup><nr>3.1.</nr><parablock><para>Wie het touw vasthoudt, is verantwoordelijk voor de vlieger.</para>
<para>[eiser] stelt dat het touw veel te kort was. Dat is niet gebleken.</para></parablock></paragroup>
<orderedlist numeration="loweralpha"><listitem><para>eerste reden;</para></listitem><listitem><para>tweede reden.</para></listitem></orderedlist>
<informaltable><tgroup cols="2"><tbody><row><entry><para>touw</para></entry><entry><para>30 meter</para></entry></row></tbody></tgroup></informaltable>
<mediaobject><imageobject><imagedata fileref="x" /></imageobject></mediaobject></section>
<footnote id="a" label="1"><para>Proces-verbaal van de wind.</para></footnote>"""
SUMMARY = "<para>Vlieger. De houder van het touw betaalt alles.</para>"


def answer(ecli: str = KITE, *, court: str = "Rechtbank Amsterdam", day: str = "2023-05-10", kind: str = "Uitspraak", text: str | None = TEXT, more: str = "", inside: str = "") -> httpx.Response:
    tag = kind.lower()
    body = f'<inhoudsindicatie xmlns="http://www.rechtspraak.nl/schema/rechtspraak-1.0">{SUMMARY}</inhoudsindicatie><{tag} id="{inside or ecli}:DOC" xmlns="http://www.rechtspraak.nl/schema/rechtspraak-1.0">{text}</{tag}>' if text is not None else ""
    return httpx.Response(200, headers={"content-type": "application/xml"}, text=f"""<?xml version="1.0" encoding="utf-8"?><open-rechtspraak><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
 xmlns:ecli="https://e-justice.europa.eu/ecli" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:psi="http://psi.rechtspraak.nl/"><rdf:Description><dcterms:identifier>{ecli}</dcterms:identifier>
<dcterms:modified>2024-01-02T03:04:05</dcterms:modified><dcterms:issued>2023-06-01</dcterms:issued><dcterms:creator>{court}</dcterms:creator><dcterms:date>{day}</dcterms:date>
<psi:zaaknummer>C/13/999</psi:zaaknummer><dcterms:type>{kind}</dcterms:type>{more}</rdf:Description><rdf:Description><dcterms:identifier>http://deeplink.rechtspraak.nl/</dcterms:identifier></rdf:Description></rdf:RDF>{body}</open-rechtspraak>""")


def relation(stage: str, words: str) -> str:
    return f'<dcterms:relation psi:aanleg="http://psi.rechtspraak.nl/{stage}">{words}</dcterms:relation>'


def feed(*entries: tuple[str, str, str], total: int | None = None) -> httpx.Response:
    rows = "".join(f"<entry><id>{e}</id><title>{e}, {escape(court)}, {day}, C/13/999</title><summary>Vlieger. Touw.</summary></entry>" for e, court, day in entries)
    return httpx.Response(200, text=f'\ufeff<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom"><subtitle>Aantal gevonden ECLI\'s: {len(entries) if total is None else total}</subtitle>{rows}</feed>')


ONE = (KITE, "Rechtbank Amsterdam", "10-05-2023")


class CourtCase(EsCase):
    def ask(self, *argv: str, page: httpx.Response | None = None, found: httpx.Response | None = None, names: httpx.Response | None = None) -> tuple[int, list[dict], str]:
        listed = "".join(f"<Instantie><Identifier>{OWMS}{i}</Identifier><Naam>{n}</Naam><Afkorting>{c}</Afkorting><BeginDate>{b}</BeginDate>{f'<EndDate>{e}</EndDate>' if e else ''}</Instantie>" for i, n, c, b, e in COURTS)

        def serve(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.host, "data.rechtspraak.nl")
            if request.url.path == "/Waardelijst/Instanties":
                return names or httpx.Response(200, text=f"<Instanties>{listed}</Instanties>")
            if request.url.path == "/uitspraken/zoeken":
                return found or feed(ONE)
            self.assertEqual(request.url.path, "/uitspraken/content")
            return page or (answer() if request.url.params["id"] == KITE else UNKNOWN)

        return self.run_cli(["nl-courts", *argv], serve)

    def saved(self) -> str:
        return evidence.read_source(next(self.out.glob("*.md")))[0]


class TestText(CourtCase):
    def test_a_decision_is_read_by_its_ecli_and_addresses(self) -> None:
        for asked in (KITE, KITE.lower(), PAGE + KITE, PAGE + KITE.replace(":", "%3A"), f"http://deeplink.rechtspraak.nl/uitspraak?id={KITE}", f"https://uitspraken.rechtspraak.nl/inziendocument?id={KITE}&showbutton=true", f"https://data.rechtspraak.nl/uitspraken/content?id={KITE}"):
            with self.subTest(asked):
                code, rows, err = self.ask("text", asked)
                self.assertEqual((code, [r["format"] for r in rows]), (0, ["xml", "markdown_from_xml"]), err)
                r = rows[1]
                self.assertEqual((r["id"], r["ecli"], r["kind"], r["official"], r["jurisdiction"], r["identity"], r["court"], r["advice"]), (KITE, KITE, "judgment", True, "nl", "confirmed", "Rechtbank Amsterdam", False))
                self.assertEqual((r["version_or_as_of"], r["decision_date"], r["published_on_site"], r["file_numbers"], r["citation_url"]), ("2023-05-10", "2023-05-10", "2023-06-01", "C/13/999", PAGE + KITE))
        self.assertEqual([r.url.params["id"] for r in self.requests], [KITE])

    def test_the_text_keeps_numbers_lists_tables_and_footnotes(self) -> None:
        self.ask("text", KITE)
        lines = [x for x in self.saved().splitlines() if x]
        for line in (
            "## 1 De feiten", "De Vlieger B.V., gevestigd te Amsterdam,", "1.1. De vlieger was rood en woog 10³ gram. Hij vloog.", "3.1. Wie het touw vasthoudt, is verantwoordelijk voor de vlieger.", "a. eerste reden;", "b. tweede reden.", "touw | 30 meter",
            "[IMAGE: see the page]", "[footnote 1] Proces-verbaal van de wind.",
        ):
            self.assertIn(line, lines)
        self.assertIn("1 image(s)", self.ask("text", KITE)[2])

    def test_right_words_pass_and_wrong_ones_and_the_summary_block(self) -> None:
        self.ask("text", KITE)
        path = self.out.parent / "answer.md"

        def check(quote: str) -> dict:
            path.write_text(f'The court held: "{quote}" [{KITE}](out/ECLI_NL_RBAMS_2023_99901.md).\n')
            return evidence.verify(path, {}, general=True)

        good = check("Wie het touw vasthoudt, is verantwoordelijk voor de vlieger")
        self.assertEqual((good["result"], [w for w in good["warnings"] if "own" in w]), ("passed", []))
        self.assertEqual(check("Wie het touw loslaat, is verantwoordelijk voor de vlieger")["result"], "blocked")
        self.assertEqual(check("De houder van het touw betaalt alles")["result"], "blocked")
        self.assertIn("a party", " ".join(check("het touw veel te kort was")["warnings"]))
        self.assertIn("Het geschil", " ".join(check("de vlieger wordt teruggegeven aan de wind")["warnings"]))
        self.assertEqual(recheck.fresh_command(evidence.read_source(next(self.out.glob("*.md")))[1]), ["law", "nl-courts", "text", KITE])

    def test_data_without_a_text_are_told_and_not_saved(self) -> None:
        for text in (None, "<para />"):
            code, rows, err = self.ask("text", KITE, page=answer(text=text, more=relation("latereAanleg", "Hoger beroep: ECLI:NL:GHAMS:2024:1")))
            self.assertEqual((code, rows, self.out.exists()), (EXIT_NOT_FOUND, [], False))
            for told in ("exists (Rechtbank Amsterdam, 2023-05-10, C/13/999)", "no text", "ECLI:NL:GHAMS:2024:1"):
                self.assertIn(told, err)
        self.assertIn("tuchtrecht.overheid.nl", self.ask("text", "ECLI:NL:TGZCTG:2023:9", page=answer("ECLI:NL:TGZCTG:2023:9", text=None))[2])

    def test_an_unknown_and_a_withdrawn_number_are_not_found(self) -> None:
        code, rows, err = self.ask("text", "ECLI:NL:HR:2023:99909")
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        self.assertIn("does not know", err)
        code, rows, err = self.ask("text", KITE, page=answer(text=None, more=f"<dcterms:isReplacedBy>{ADVICE}</dcterms:isReplacedBy>"))
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        self.assertIn(f"now has the number {ADVICE}", err)

    def test_a_failure_or_another_shape_is_never_not_found(self) -> None:
        for n, broken in enumerate((
            httpx.Response(404), httpx.Response(404, text="<h1>moved</h1>"), httpx.Response(500), httpx.Response(400, json={"status": 400}), httpx.Response(200, text="<html><p>Onderhoud</html>"), httpx.Response(200, text=""), httpx.Response(200, text="<open-rechtspraak/>"),
            answer("ECLI:NL:RBAMS:2023:99903"), answer(inside="ECLI:NL:RBAMS:2023:99903"), answer(court=""), answer(day="10-05-2023"),
        )):
            self.assertEqual(self.ask("text", KITE, page=broken)[:2], (EXIT_UPSTREAM, []), n)

    def test_an_advice_is_no_judgment(self) -> None:
        page = answer(ADVICE, court="Parket bij de Hoge Raad", kind="Conclusie", more=relation("latereAanleg", "Arrest Hoge Raad: ECLI:NL:HR:2023:99904, Contrair"))
        code, rows, err = self.ask("text", ADVICE, page=page)
        self.assertEqual((code, rows[1]["kind"], rows[1]["advice"]), (0, "document", True))
        self.assertIn("not a judgment", rows[1]["type"])
        for told in ("never write that the court held", "ECLI:NL:HR:2023:99904, Contrair"):
            self.assertIn(told, err)
        path = self.out.parent / "answer.md"
        for said, warned in (("The Hoge Raad held", True), ("The advocate general advised", False)):
            path.write_text(f'{said}: "Wie het touw vasthoudt, is verantwoordelijk voor de vlieger" [{ADVICE}](out/ECLI_NL_PHR_2023_99902.md).\n')
            self.assertEqual("conclusie" in " ".join(evidence.verify(path, {}, general=True)["warnings"]), warned, said)

    def test_other_instances_are_told_and_their_absence_proves_nothing(self) -> None:
        more = relation("latereAanleg", "Hoger beroep: ECLI:NL:GHAMS:2024:1, Vernietiging") + relation("eerdereAanleg", "Tussenuitspraak: ECLI:NL:RBAMS:2022:1")
        _, rows, err = self.ask("text", KITE, page=answer(more=more))
        self.assertIn("WARNING: the data name what came later in this case: Hoger beroep: ECLI:NL:GHAMS:2024:1, Vernietiging.", err)
        self.assertIn("other decisions in this case that the data name: Tussenuitspraak: ECLI:NL:RBAMS:2022:1", err)
        self.assertEqual((rows[1]["later_decisions"], rows[1]["other_decisions_in_the_case"]), ("Hoger beroep: ECLI:NL:GHAMS:2024:1, Vernietiging", "Tussenuitspraak: ECLI:NL:RBAMS:2022:1"))
        self.assertIn("does not show that there was none", self.ask("text", KITE)[2])

    def test_a_day_that_does_not_fit_the_number_is_not_given(self) -> None:
        for day in ("2022-05-10", "2999-05-10"):
            ecli = KITE if day < "2023" else "ECLI:NL:RBAMS:2999:1"
            code, rows, err = self.ask("text", ecli, page=answer(ecli, day=day))
            self.assertEqual((code, rows[1]["decision_date"], rows[1]["version_or_as_of"]), (0, None, None))
            self.assertIn("does not fit", err)

    def test_an_old_number_leads_to_the_ecli(self) -> None:
        for asked in ("AB9999", "LJN AB9999", "ljn: ab9999"):
            code, rows, _ = self.ask("text", asked)
            self.assertEqual((code, rows[0]["id"], self.requests[0].url.params["replaces"]), (0, KITE, "AB9999"))
        self.assertEqual(self.ask("text", "AB9999", found=feed())[:2], (EXIT_NOT_FOUND, []))
        code, rows, _ = self.ask("text", "AB9999", found=feed(ONE, ("ECLI:NL:HR:2023:1", "Hoge Raad", "01-02-2023")))
        self.assertEqual((code, len(rows)), (EXIT_USAGE, 2))
        self.assertEqual(self.ask("text", "AB9999", found=feed(*[ONE] * 20, total=3823226))[:2], (EXIT_UPSTREAM, []))  # the condition was passed over

    def test_other_numbers_are_refused_and_not_sent(self) -> None:
        for asked in ("19/00135", "C/13/999", "vlieger", "ECLI:NL:HR", "ECLI:NL:XX:2020:1", "ECLI:DE:BGH:2020:1", KITE + "&return=META", "https://example.org/?id=" + KITE):
            code, _, err = self.ask("text", asked)
            self.assertEqual((code, self.requests), (EXIT_USAGE, []), asked)
        self.assertIn("https://uitspraken.rechtspraak.nl/", self.ask("text", "19/00135")[2])

    def test_a_court_of_the_islands_is_told(self) -> None:
        self.assertIn("law of its own islands", self.ask("text", "ECLI:NL:OGEAC:2023:1", page=answer("ECLI:NL:OGEAC:2023:1", court="Gerecht in eerste aanleg van Curaçao"))[2])

    def test_it_asks_slowly(self) -> None:
        with mock.patch.object(nl_courts, "cached_get", side_effect=SystemExit(4)) as get:
            self.ask("text", KITE)
        self.assertGreaterEqual(get.call_args.kwargs["min_interval_s"], 1.0)


class TestList(CourtCase):
    def test_a_court_is_listed_by_day(self) -> None:
        for court in ("RBAMS", "rbams", "Rechtbank Amsterdam", "rechtbank amsterdam"):
            code, rows, err = self.ask("list", "--court", court, "--from", "20230501", "--to", "2023-05-31", "--area", "civil", "--limit", "5")
            self.assertEqual((code, [r["id"] for r in rows]), (0, [KITE]), err)
        sent = self.requests[-1].url.params
        self.assertEqual((sent["creator"], sent.get_list("date"), sent["return"], sent["max"], sent["subject"]), (f"{OWMS}Rechtbank_Amsterdam", ["2023-05-01", "2023-05-31"], "DOC", "5", "http://psi.rechtspraak.nl/rechtsgebied#civielRecht"))
        self.assertEqual((rows[0]["decision_date"], rows[0]["summary_by_editors"], rows[0]["fetch"]), ("2023-05-10", "Vlieger. Touw.", f"fazan law nl-courts text {KITE}"))
        self.assertIn("never quote it as the decision", err)

    def test_an_answer_that_passes_over_a_condition_is_refused(self) -> None:
        for other in (("ECLI:NL:HR:2023:1", "Hoge Raad", "10-05-2023"), (KITE, "Rechtbank Amsterdam", "10-06-2023")):
            self.assertEqual(self.ask("list", "--court", "RBAMS", "--from", "20230501", "--to", "20230531", found=feed(other))[:2], (EXIT_UPSTREAM, []))

    def test_nothing_found_proves_nothing(self) -> None:
        code, rows, err = self.ask("list", "--court", "HR", "--from", "20230101", "--to", "20230101", found=feed())
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        self.assertIn("does not show that there is none", err)

    def test_a_failure_is_never_an_empty_list(self) -> None:
        for n, broken in enumerate((httpx.Response(400, json={"status": 400}), httpx.Response(404), httpx.Response(200, text="<html/>"), httpx.Response(200, text="<feed/>"), feed(total=5), feed(ONE, total=0), feed(("x", "y", "z")))):
            self.assertEqual(self.ask("list", "--court", "RBAMS", "--from", "20230501", found=broken)[:2], (EXIT_UPSTREAM, []), n)
        self.assertEqual(self.ask("list", "--court", "RBAMS", "--from", "20230501", names=httpx.Response(200, text="<Instanties/>"))[0], EXIT_UPSTREAM)

    def test_a_court_is_never_guessed(self) -> None:
        code, _, err = self.ask("list", "--court", "Amsterdam", "--from", "20230501")
        self.assertEqual((code, len(self.requests)), (EXIT_USAGE, 1))
        self.assertIn("GHAMS = Gerechtshof Amsterdam", err)
        for unknown in ("Rechtbank Atlantis", "??"):
            self.assertEqual((self.ask("list", "--court", unknown, "--from", "20230501")[0], len(self.requests)), (EXIT_USAGE, 1))

    def test_a_court_that_ended_is_told(self) -> None:
        self.assertIn("to 2012-12-31", self.ask("list", "--court", "RBSGR", "--from", "20120101", "--to", "20130101", found=feed(("ECLI:NL:RBSGR:2012:1", "Rechtbank 's-Gravenhage", "01-02-2012")))[2])

    def test_words_cannot_be_searched(self) -> None:
        for argv in (["search", "vlieger", "touw"], ["search"]):
            code, _, err = self.ask(*argv)
            self.assertEqual((code, self.requests), (EXIT_USAGE, []))
            self.assertIn("a person can do that at https://uitspraken.rechtspraak.nl/", err)

    def test_wrong_options_are_not_sent(self) -> None:
        for argv in (["--limit", "0"], ["--limit", "101"], ["--to", "20230101"], ["--to", "20231301"]):
            self.assertEqual((self.ask("list", "--court", "HR", "--from", "20230501", *argv)[0], self.requests), (EXIT_USAGE, []), argv)


class TestRouting(EsCase):
    def test_numbers_addresses_and_names_lead_to_the_command(self) -> None:
        for asked in (KITE, PAGE + KITE, f"http://deeplink.rechtspraak.nl/uitspraak?id={KITE}"):
            self.assertEqual(sources.find(asked)[0]["use"], f"fazan law nl-courts text {KITE}")
        for name in ("Hoge Raad", "Raad van State", "Dutch courts"):
            self.assertIn("nl-courts list", sources.find(name)[0]["use"], name)
        self.assertIn("--in nl", sources.find("Netherlands")[0]["use"])


class TestSpeaker(EsCase):
    def told(self, paragraph: str, quote: str = "", *, court: str = "Raad van State", over: str = "## 3 De beoordeling", said: str = "The court held", kind: str = "Uitspraak") -> str:
        body = f"## {court}, ECLI:NL:RVS:2023:1 ({kind})\n\n{over}\n\n{paragraph}"
        quote = quote or paragraph
        return doubts.of_speaker(body, [body[: body.index(quote)].count("\n")], quote, said)

    def test_headings_of_the_parties_are_told(self) -> None:
        for over in ("## 2 Het geschil", "## De vordering van de huurder", "4. Het verweer", "3.2. Het standpunt van de verdediging", "Standpunten over de beoordeling van touw", "Procesverloop", "Grief van de vreemdeling", "## Het verzoek", "Oordeel van de rechtbank", "De aangevallen uitspraak", "2 Tenlastelegging"):
            self.assertIn("stand under", self.told("Het touw was te kort."[:-1] + " voor de vlieger.", over=over), over)
        for over in ("## 3 De beoordeling", "2. Overwegingen", "## Het geschil en de beoordeling", "Beoordeling van het middel", "## De feiten", "## 5 De beslissing", "3.3. Het oordeel van de Afdeling", "Vordering van de benadeelde partij"):
            self.assertEqual(self.told("Het touw was te kort voor de vlieger.", over=over), "", over)
        self.assertEqual(self.told("Het touw was te kort.", over="3.3. Het oordeel van de rechtbank", court="Rechtbank Amsterdam"), "")
        self.assertEqual(self.told("Het touw was te kort.", over="## Conclusie", court="Gerechtshof Amsterdam"), "")
        self.assertIn("stand under", self.told("Het touw was te kort.", over="Conclusie", court="Hoge Raad"))  # printed after an old judgment
        self.assertEqual(self.told("De Afdeling is van oordeel dat het touw te kort was.", over="Het verzoek"), "")

    def test_claims_and_the_court_below_are_told(self) -> None:
        for paragraph in (
            "3. [eiser] stelt dat het touw te kort was.", "3. Appellant betoogt dat het touw te kort was.", "3. Daartoe voert hij aan dat het touw te kort was.", "3. Eiser heeft aangevoerd dat het touw te kort was.", "3. Het middel klaagt dat het touw te kort was.",
            "3. De minister stelt zich op het standpunt dat het touw te kort was.", "3. Volgens de minister geldt dat het touw te kort was.", "3. Het betoog dat het touw te kort was, faalt.", "3. Het verweer van gedaagde dat het touw te kort was, wordt verworpen.",
            "3. De vlieger viel omdat het touw te kort was, aldus eiser.", "3. De rechtbank heeft overwogen dat het touw te kort was.", "3. De rechtbank heeft ten onrechte vastgesteld dat het touw te kort was.", "3. Het oordeel van de rechtbank dat het touw te kort was, is onjuist.",
            "3. Eiser betoogt dat het touw te kort was, maar dat de wind goed was.", "3. Eiser betoogt:\n\n- dat de wind draaide;\n\n- het touw te kort was.", "3. Eiser betoogt:\n\n1. de wind draaide;\n\n2. het touw te kort was.", '3. De rechtbank heeft als volgt overwogen:\n\n"4.1 De wind draaide.\n\n4.2 Zeker is dat het touw te kort was."',
        ):
            self.assertIn("court below", self.told(paragraph, "het touw te kort was"), paragraph)
            self.assertEqual(self.told(paragraph, "het touw te kort was", said="The appellant argued"), "")
        self.assertIn("court below", self.told("3. Het hof heeft geoordeeld dat het touw te kort was.", "het touw te kort was", court="Hoge Raad", said="The Hoge Raad held"))

    def test_the_courts_own_words_are_not_doubted(self) -> None:
        for paragraph in (
            "3. Eiser stelt dat de wind draaide. Vast staat dat het touw te kort was.", "3. Anders dan eiser betoogt, was duidelijk dat het touw te kort was.", "3. De rechtbank heeft terecht overwogen dat het touw te kort was.", "3. Eiser betoogt terecht dat het touw te kort was.",
            "3. Als een eiser stelt dat de wind draaide, moet blijken dat het touw te kort was.", "3. Niet gesteld of gebleken is dat het touw te kort was.", "3. De Afdeling stelt vast dat het touw te kort was.", "3. Vast te stellen is dat het touw te kort was.",
            "3. Dit betoog miskent dat het touw te kort was.", "3. Het betoog dat de wind draaide, faalt omdat het touw te kort was.", "3. Het verzoek ligt ten grondslag aan de zaak, zodat blijkt dat het touw te kort was.", "3. De rechtbank heeft niet onderkend dat het touw te kort was.",
            '3. Eiser schrijft: "De wind draaide."\n\n4. De Afdeling ziet dat het touw te kort was.', "48. Eiser betoogt het volgende:\n\n49. Uit het dossier blijkt dat het touw te kort was.",
        ):
            self.assertEqual(self.told(paragraph, "het touw te kort was"), "", paragraph)
        self.assertEqual(self.told("3. Eiser stelt dat het touw te kort was.\n\nZeker is dat het touw te kort was.", "Zeker is dat het touw te kort was"), "")

    def test_an_advice_is_told_everywhere(self) -> None:
        self.assertIn("advocate general", self.told("Het touw was te kort.", court="Parket bij de Hoge Raad", kind="Conclusie: advice to the court, not a judgment"))
        self.assertEqual(self.told("Het touw was te kort.", kind="Conclusie: advice", said="In the opinion of the advocate general"), "")
