"""Offline tests for fazan/trademark.py against fake servers. The marks and owners are invented; the shapes are the offices' own (EUIPO's OpenAPI, OEPM's WSDL)."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs

import httpx
from lxml import etree

from tests.test_es_sources import EsCase
from fazan import evidence, recheck, sources, trademark
from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE

SECRET = "s3cret-Value/42"
KEYS = {"EUIPO_CLIENT_ID": "id-778899", "EUIPO_CLIENT_SECRET": SECRET, "OEPM_USER": "user-778899", "OEPM_PASSWORD": f"{SECRET}<&ñ", "USPTO_API_KEY": SECRET, "INPI_USERNAME": "user-778899", "INPI_PASSWORD": SECRET}
FOUND = {
    "applicationNumber": "099000001", "markFeature": "WORD", "markBasis": "EU_TRADEMARK", "niceClasses": [9, 42], "wordMarkSpecification": {"verbalElement": "BLIMPORA"},
    "applicants": [{"office": "EM", "name": "Quellmoor Testing GmbH"}], "applicationDate": "2020-01-02", "registrationDate": "2020-06-03", "expiryDate": "2030-01-02", "status": "REGISTERED",
}
RECORD = {
    **{k: v for k, v in FOUND.items() if k != "niceClasses"}, "applicationLanguage": "en", "statusDate": "2020-06-04",
    "goodsAndServices": [{"classNumber": 9, "description": [{"language": "en", "terms": ["Computer software", "Tape recorders"]}]}],
}


def listing(*marks: dict, total: int | None = None) -> httpx.Response:
    return httpx.Response(200, json={"trademarks": list(marks), "size": 20, "page": 0, "totalPages": 1, "totalElements": len(marks) if total is None else total})


def spanish(*numbers: str, total: int | None = None, status: str = "OK", why: str = "") -> httpx.Response:
    signs = "".join(
        f"<signoDistintivoList><id><modalidad>M</modalidad><numero>{n}</numero><bis></bis></id><situacion>CONCEDIDA</situacion><fechaSituacion>2021-02-03T00:00:00+01:00</fechaSituacion>"
        "<denominacion>BLIMPORA</denominacion><tipoMarca>MIXTO</tipoMarca><primerTitular>Prueba Inventada SL</primerTitular>"
        f"<claseDeNiza><clase>25</clase><descripcion>{'Ropa. ' * 100}</descripcion></claseDeNiza><enlaceCEO>https://ceo.oepm.es/x?n={n}</enlaceCEO></signoDistintivoList>"
        for n in numbers
    )
    return soap(
        '<n:r xmlns:n="http://webservice.localizador.oepm.es/"><return>'
        f"<resultStatus><status>{status}</status><descriptionStatus>{why}</descriptionStatus><numRegs>{len(numbers) if total is None else total}</numRegs></resultStatus>{signs}</return></n:r>"
    )


def soap(body: str, status: int = 200) -> httpx.Response:
    return httpx.Response(status, text=f'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>{body}</s:Body></s:Envelope>', headers={"content-type": "text/xml"})


class MarkCase(EsCase):
    def ask(self, *argv: str, answer: httpx.Response | None = None, login: httpx.Response | None = None, keys: dict[str, str] = KEYS, pdf_text: str = ""):
        def serve(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/accessToken"):
                return login or httpx.Response(200, json={"access_token": "tok-556677", "token_type": "bearer"})
            return answer or httpx.Response(404)

        with mock.patch.dict(os.environ, {**dict.fromkeys(KEYS, ""), **keys}):
            code, rows, err = self.run_cli(["trademark", *argv], serve, pdf_text=pdf_text)
        for told in (json.dumps(rows, ensure_ascii=False), err, *(f.read_text("utf-8", "replace") for f in self.out.parent.rglob("*") if f.is_file())):
            for secret in (*filter(None, keys.values()), "tok-556677"):
                self.assertNotIn(secret, told)
        self.assertNotIn("verified", err)
        return code, rows, err


class TestSearch(MarkCase):
    def test_eu_rows_have_the_shared_fields_and_the_search_tries_other_capitals(self) -> None:
        code, rows, err = self.ask("search", "Blimpora", "--office", "eu", answer=listing(FOUND))
        self.assertEqual((code, len(rows)), (0, 1))
        r = rows[0]
        self.assertEqual(
            [r[k] for k in ("number", "mark", "owner", "status", "filing_date", "registration_date", "expiry_date", "territory", "match", "not_given")],
            ["099000001", "BLIMPORA", "Quellmoor Testing GmbH", "REGISTERED", "2020-01-02", "2020-06-03", "2030-01-02", "European Union", "contains", ["status_date"]],
        )
        self.assertEqual((r["classes"][0], r["citation_url"]), ({"class": 9, "goods_services": None}, "https://euipo.europa.eu/eSearch/#details/trademarks/099000001"))
        self.assertIn("EUIPO", err)
        self.assertIn("Not checked: names that look or sound alike", err)
        login, asked = self.requests
        self.assertEqual(parse_qs(login.content.decode()), {"client_id": ["id-778899"], "client_secret": [SECRET], "grant_type": ["client_credentials"], "scope": ["uid"]})
        self.assertEqual((asked.headers["authorization"], asked.headers["x-ibm-client-id"], asked.url.params["size"]), ("Bearer tok-556677", "id-778899", "20"))
        field = "wordMarkSpecification.verbalElement=="
        self.assertEqual(asked.url.params["query"], f"{field}*Blimpora* or {field}*BLIMPORA* or {field}*blimpora*")
        self.ask("search", 'BLIM "PORA"', "--office", "eu", "--match", "exact", answer=listing(FOUND))
        self.assertTrue(self.requests[1].url.params["query"].startswith(rf'{field}"BLIM \"PORA\"" or '))

    def test_nothing_found_never_reads_as_a_free_name(self) -> None:
        for office, empty in (("eu", listing()), ("es", spanish())):
            code, rows, err = self.ask("search", "Blim Pora", "--office", office, answer=empty)
            self.assertEqual((code, rows), (EXIT_NOT_FOUND, []), err)
            for words in ("contains 'Blim Pora'", trademark.OFFICES[office].register, "does not show that a name can be used", trademark.NOT_CHECKED, "each of its words"):
                self.assertIn(words, err)
            self.assertNotRegex(err, r"(?i)\b(?:free|safe|available)\b")

    def test_a_cut_list_says_so(self) -> None:
        for office, some in (("eu", listing(FOUND, FOUND, total=57)), ("es", spanish("9000001", "9000002", total=57))):
            code, rows, err = self.ask("search", "blimpora", "--office", office, "--limit", "2", answer=some)
            self.assertEqual((code, len(rows)), (0, 2))
            self.assertIn("THE LIST IS NOT COMPLETE: only 2 of 57", err)

    def test_a_failure_never_looks_like_an_empty_list(self) -> None:
        problem = httpx.Response(400, json={"title": "Invalid request parameter", "detail": f"Unknown operator {SECRET}"})
        page = httpx.Response(200, text="<html>Request unsuccessful</html>")
        bad = {
            "eu": [problem, page, httpx.Response(500), httpx.Response(404), httpx.Response(200, json={}), httpx.Response(200, json=[]), listing(total=3), listing({"x": 1}),
                   httpx.Response(302, headers={"location": "https://euipo.europa.eu/error/revise.html"})],
            "es": [page, httpx.Response(500), httpx.Response(404), soap(""), spanish(total=3), spanish(status="ERROR", why="Servicio no disponible"), httpx.Response(200, text="<a>cut"),
                   soap("<s:Fault><faultstring>Error interno</faultstring></s:Fault>", 500), httpx.Response(307, headers={"location": "https://example.org/"})],
        }
        for office, answers in bad.items():
            for answer in answers:
                with self.subTest(office=office, answer=answer.text[:80], status=answer.status_code):
                    code, rows, err = self.ask("search", "blimpora", "--office", office, answer=answer)
                    self.assertEqual((code, rows), (EXIT_UPSTREAM, []), err)
                    self.assertNotIn("no mark", err)
                    self.assertNotIn("example.org", [r.url.host for r in self.requests])  # keys do not follow a redirect

    def test_missing_wrong_and_damaged_keys(self) -> None:
        for office, name, where in (("eu", "EUIPO_CLIENT_SECRET", "dev.euipo.europa.eu"), ("es", "OEPM_PASSWORD", "acceso-a-servicios-web")):
            code, rows, err = self.ask("search", "blimpora", "--office", office, keys={k: v for k, v in KEYS.items() if k != name})
            self.assertEqual((code, rows, self.requests), (EXIT_CREDS, [], []))
            for words in (name, where, "nothing was looked up", "fazan sources add"):
                self.assertIn(words, err)
            code, _, err = self.ask("search", "blimpora", "--office", office, keys={**KEYS, name: "two\nlines-of-a-key"})
            self.assertEqual((code, self.requests), (EXIT_CREDS, []), err)
        refused = httpx.Response(401, json={"error": "invalid_client"})
        self.assertEqual(self.ask("search", "blimpora", "--office", "eu", login=refused)[0], EXIT_CREDS)
        self.assertEqual(self.ask("search", "blimpora", "--office", "eu", answer=refused)[0], EXIT_CREDS)
        self.assertEqual(self.ask("search", "blimpora", "--office", "eu", login=httpx.Response(200, json={}))[0], EXIT_UPSTREAM)
        wrong = soap("<s:Fault><faultstring>Usuario y/o contraseña no validos</faultstring></s:Fault>", 500)
        self.assertEqual(self.ask("search", "blimpora", "--office", "es", answer=wrong)[0], EXIT_CREDS)

    def test_the_question_to_oepm(self) -> None:
        code, rows, _ = self.ask("search", "Blim & Pora", "--office", "es", "--match", "exact", answer=spanish("9000001"))
        self.assertEqual((code, rows[0]["number"], rows[0]["status_date"], rows[0]["citation_url"]), (0, "M9000001", "2021-02-03", "https://ceo.oepm.es/x?n=9000001"))
        self.assertTrue(rows[0]["classes"][0]["goods_services"].endswith(" [...]"))
        self.assertEqual(rows[0]["not_given"], ["filing_date", "registration_date", "expiry_date"])
        sent = etree.fromstring(self.requests[0].content)
        said = {t: sent.findtext(f".//{t}") for t in ("usuario", "pass", "modalidad", "denominacion/denominacion", "criterio", "pagNum", "regsPag")}
        self.assertEqual(list(said.values()), ["user-778899", f"{SECRET}<&ñ", "TODAS", "Blim & Pora", "CONSISTA_EN", "1", "20"])

    def test_registers_for_people_only_say_what_to_do(self) -> None:
        for office in ("us", "uk", "wipo"):
            code, rows, err = self.ask("search", "blimpora", "--office", office)
            self.assertEqual((code, rows, self.requests), (EXIT_UPSTREAM, [], []))
            self.assertIn(trademark.OFFICES[office].page, err)
            self.assertIn("fazan sources add FILE.pdf", err)
        self.assertEqual(self.ask("text", "1", "--office", "uk")[0], EXIT_UPSTREAM)
        for argv in (("search", "*", "--office", "eu"), ("search", "a*b", "--office", "eu"), ("search", "a", "--office", "eu", "--limit", "101"), ("text", "12", "--office", "us"), ("text", "x", "--office", "eu"), ("text", "123", "--office", "es")):
            self.assertEqual((self.ask(*argv)[0], self.requests), (EXIT_USAGE, []), argv)

    def test_open_shows_only_the_offices_own_page_and_sends_nothing(self) -> None:
        for windows, screen, starts, said in ((True, "", None, "asked your browser"), (True, "", OSError("Exec format error"), "yourself"), (False, ":0", None, "asked your browser"), (False, "", None, "no browser could be started")):
            opener = mock.Mock(**{"exists.return_value": windows, "__str__": lambda _: "explorer.exe"})
            with (
                self.subTest(windows=windows, screen=screen, starts=starts),
                mock.patch.object(trademark, "WINDOWS_OPENER", opener), mock.patch.object(trademark.sys, "platform", "linux"),
                mock.patch.dict(os.environ, {"DISPLAY": screen, "WAYLAND_DISPLAY": ""}),
                mock.patch.object(trademark.subprocess, "Popen", side_effect=starts) as popen, mock.patch.object(trademark.webbrowser, "open", return_value=True) as browser,
            ):
                for argv in (("search", "blimpora"), ("text", "UK00009999999")):
                    code, rows, err = self.ask(*argv, "--office", "uk", "--open")
                    self.assertEqual((code, rows, self.requests), (EXIT_UPSTREAM, [], []))
                    self.assertIn(said, err)
                page = trademark.OFFICES["uk"].page
                self.assertEqual([c.args[0] for c in popen.call_args_list], [["explorer.exe", page]] * 2 if windows else [])
                self.assertEqual([c.args[0] for c in browser.call_args_list], [page] * 2 if screen else [])

    def test_the_registry_names_the_command(self) -> None:
        for query in ("EUIPO", "OEPM", "USPTO", "INPI"):
            self.assertIn("fazan law trademark", " ".join(r["use"] for r in sources.find(query)), query)
        for query, answer, page in (("WIPO", "PERSON", "https://branddb.wipo.int/"), ("UK IPO", "AGENT", "https://trademarks.ipo.gov.uk/")):  # WIPO's terms forbid automated queries, also in a browser
            self.assertIn((answer, page), [(r["answer"], r["use"]) for r in sources.find(query)])
        self.assertEqual(sources._source_for_url("https://euipo.europa.eu/eSearch/#details/trademarks/099000001")["id"], "eu/trademarks")
        self.assertIsNone(sources._source_for_url("https://euipo.europa.eu/ohimportal/en/guidelines"))  # EUIPO's other pages stay readable


def french(*marks: dict[str, object], count: int | None = None) -> httpx.Response:
    """INPI's list, as people with real accounts described it."""
    results = [{"documentId": str(n), "fields": [{"name": k, "value": None if isinstance(v, list) else v, "values": v if isinstance(v, list) else None} for k, v in m.items() if k != "href"], **({"xml": {"href": m["href"]}} if "href" in m else {})} for n, m in enumerate(marks)]
    return httpx.Response(200, json={"metadata": {"count": len(marks) if count is None else count, "position": 0}, "results": results})


WORLD = {"ApplicationNumber": "9000001", "Mark": "Blim&apos;Pora SUN", "DEPOSANT": "Quellmoor Testing GmbH", "ukey": "TMINT|9000001", "ExpiryDate": "20310203", "ClassNumber": ["9", "42"], "DesignatedCountryCode": ["GB", "EM"], "href": "/services/apidiffusion/api/marques/notice/WO9000001"}
NOTICE = """<?xml version="1.0" encoding="UTF-8"?><TradeMark xmlns="http://www.wipo.int/standards/trademarks" operationCode="Update"><RegistrationOfficeCode>WO</RegistrationOfficeCode><ApplicationNumber>9000001</ApplicationNumber>
<RegistrationDate>2021-02-03</RegistrationDate><ExpiryDate>2031-02-03</ExpiryDate><MarkFeature>Word</MarkFeature><DesignatedCountryDetails><DesignatedCountry><DesignatedCountryCode>GB</DesignatedCountryCode></DesignatedCountry></DesignatedCountryDetails>
<WordMarkSpecification><MarkVerbalElementText>BLIMPORA</MarkVerbalElementText></WordMarkSpecification>
<ClassDescription><ClassNumber>9</ClassNumber><GoodsServicesDescription languageCode="en">Computer software; tape recorders</GoodsServicesDescription></ClassDescription>
<Applicant><FormattedName><OrganizationName>Quellmoor Testing GmbH</OrganizationName></FormattedName></Applicant></TradeMark>"""


class TestInpi(MarkCase):
    def inpi(self, *argv: str, answer: httpx.Response, login: int = 200):
        def serve(request: httpx.Request) -> httpx.Response:
            step = len(self.requests)
            if step == 1:
                return httpx.Response(401, headers=[("set-cookie", "XSRF-TOKEN=x1; Path=/"), ("set-cookie", "__cf_bm=q; Expires=Fri, 25 Dec 2026 06:43:26 GMT")])
            if step == 2:
                return httpx.Response(login, headers=[("set-cookie", "access_token=tok-556677; HttpOnly"), ("set-cookie", "refresh_token=ref; HttpOnly"), ("set-cookie", "XSRF-TOKEN=x2; Path=/")] if login == 200 else [])
            return answer

        with mock.patch.dict(os.environ, KEYS):
            code, rows, err = self.run_cli(["trademark", *argv, "--office", "inpi"], serve)
        for told in (json.dumps(rows), err):
            for secret in ("user-778899", SECRET, "tok-556677"):
                self.assertNotIn(secret, told)
        return code, rows, err

    def test_one_search_reads_france_and_the_eu_and_wipo_copies(self) -> None:
        noise = {"ApplicationNumber": "7", "Mark": "BLIMP SORA", "ukey": "FMARK|7"}
        france = {"ApplicationNumber": "4000001", "Mark": "Blimpora", "MarkCurrentStatusCode": "Marque expir&#233;e", "DEPOSANT": ["A", "B"], "ukey": "FMARK|4000001"}
        code, rows, err = self.inpi("search", "blimpora", answer=french(WORLD, noise, france))
        self.assertEqual((code, [r["number"] for r in rows]), (0, ["WO9000001", "FR4000001"]), err)
        world, paris = rows
        self.assertEqual([world[k] for k in ("mark", "status", "expiry_date", "territory", "citation_url")], ["Blim'Pora SUN", None, "2031-02-03", "GB, EM", "https://data.inpi.fr/marques/WO9000001"])
        self.assertIn("WIPO", world["register"])
        self.assertIn("status", world["not_given"])
        self.assertEqual((paris["status"], paris["owner"], paris["territory"]), ("Marque expirée", "A; B", "France"))
        first, login, asked = self.requests
        self.assertEqual(json.loads(login.content), {"username": "user-778899", "password": SECRET, "rememberMe": True})
        self.assertEqual((login.headers["x-xsrf-token"], asked.headers["x-xsrf-token"]), ("x1", "x2"))
        for part in ("XSRF-TOKEN=x2", "access_token=tok-556677", "session_token=ref"):
            self.assertIn(part, asked.headers["cookie"])
        said = json.loads(asked.content)
        self.assertEqual((said["collections"], said["size"]), (["FR", "EU", "WO"], 200))
        self.assertIn('[Mark_Exp="blimpora"]', said["query"])
        self.assertIn("[NGram_Mark=blimpora]", said["query"])
        self.assertEqual([r["number"] for r in self.inpi("search", "BLIMPORA", "--match", "exact", answer=french(WORLD, france))[1]], ["FR4000001"])

    def test_a_list_cut_short_is_never_shown_as_complete_or_empty(self) -> None:
        code, rows, err = self.inpi("search", "blimpora", answer=french(WORLD, count=500))
        self.assertEqual((code, len(rows)), (0, 1))
        self.assertIn("THE LIST IS NOT COMPLETE", err)
        other = {"ApplicationNumber": "7", "Mark": "OTHER", "ukey": "FMARK|7"}
        self.assertEqual(self.inpi("search", "blimpora", answer=french(other, count=500))[0], EXIT_UPSTREAM)
        self.assertEqual(self.inpi("search", "blimpora", answer=french(other))[0], EXIT_NOT_FOUND)

    def test_failures_say_nothing_about_the_name(self) -> None:
        unknown = {"ApplicationNumber": "7", "Mark": "BLIMPORA", "ukey": "NEWKIND|7"}
        for answer, login, wanted in ((french(), 401, EXIT_CREDS), (french(), 500, EXIT_UPSTREAM), (httpx.Response(403), 200, EXIT_CREDS), (httpx.Response(405), 200, EXIT_UPSTREAM), (httpx.Response(404), 200, EXIT_UPSTREAM), (httpx.Response(200, json={}), 200, EXIT_UPSTREAM), (french(unknown), 200, EXIT_UPSTREAM)):
            with self.subTest(status=answer.status_code, login=login):
                code, rows, _ = self.inpi("search", "blimpora", answer=answer, login=login)
                self.assertEqual((code, rows), (wanted, []))

    def test_a_record_is_saved_only_when_it_is_the_one_asked_for(self) -> None:
        code, rows, err = self.inpi("text", "wo 9000001", answer=httpx.Response(200, content=NOTICE.encode()))
        self.assertEqual((code, [Path(r["path"]).name for r in rows]), (0, ["TM_inpi_WO9000001.xml", "TM_inpi_WO9000001.md"]), err)
        self.assertEqual([rows[1][k] for k in ("mark", "owner", "territory", "registration_date", "expiry_date", "classes")], ["BLIMPORA", "Quellmoor Testing GmbH", "GB", "2021-02-03", "2031-02-03", [9]])
        self.assertIn("Class 9: Computer software; tape recorders", (self.out / "TM_inpi_WO9000001.md").read_text())
        for number, answer, wanted in (("WO9000002", httpx.Response(200, content=NOTICE.encode()), EXIT_UPSTREAM), ("WO9000001", httpx.Response(404), EXIT_NOT_FOUND), ("WO9000001", httpx.Response(200, text="<html>sorry"), EXIT_UPSTREAM), ("9000001", httpx.Response(200), EXIT_USAGE)):
            code, rows, _ = self.inpi("text", number, answer=answer)
            self.assertEqual((code, rows, self.out.exists()), (wanted, [], False))


class TestText(MarkCase):
    def test_an_eu_record_is_evidence_that_can_be_quoted_and_rechecked(self) -> None:
        code, rows, err = self.ask("text", "99000001", "--office", "eu", answer=httpx.Response(200, json=RECORD))
        self.assertEqual((code, [Path(r["path"]).name for r in rows]), (0, ["TM_eu_099000001.json", "TM_eu_099000001.md"]), err)
        self.assertEqual(json.loads((self.out / "TM_eu_099000001.json").read_text()), RECORD)
        self.assertEqual((rows[1]["mark"], rows[1]["classes"], rows[1]["kind"], rows[1]["source_sha256"]), ("BLIMPORA", [9], "data", rows[0]["sha256"]))
        body, record = evidence.read_source(self.out / "TM_eu_099000001.md")
        self.assertIn("Class 9: en: Computer software; Tape recorders", body)
        self.assertIn("Expiry date: 2030-01-02", body)
        self.assertEqual(recheck.fresh_command(record), ["law", "trademark", "text", "99000001", "--office", "eu"])
        answer = self.out.parent / "answer.md"
        for quote, result in (("Computer software; Tape recorders", "passed"), ("Computer hardware; Tape recorders", "blocked")):
            answer.write_text(f'The mark covers "{quote}" [record](out/TM_eu_099000001.md).\n')
            self.assertEqual(evidence.verify(answer, {}, general=True)["result"], result)

    def test_a_wrong_or_missing_record_is_not_saved(self) -> None:
        other = {**copy.deepcopy(RECORD), "applicationNumber": "099000002"}
        for office, number, answer, wanted in (
            ("eu", "099000001", httpx.Response(200, json=other), EXIT_UPSTREAM), ("eu", "099000001", httpx.Response(200, json={}), EXIT_UPSTREAM), ("eu", "099000001", httpx.Response(404), EXIT_NOT_FOUND),
            ("es", "M9000001", spanish("9000002"), EXIT_UPSTREAM), ("es", "M9000001", spanish(), EXIT_NOT_FOUND), ("es", "M9000001", httpx.Response(500), EXIT_UPSTREAM),
            ("us", "99000001", httpx.Response(404), EXIT_NOT_FOUND), ("us", "99000001", httpx.Response(500), EXIT_UPSTREAM), ("us", "99000001", httpx.Response(403), EXIT_CREDS),
            ("us", "99000001", httpx.Response(200, text="<html>sign in</html>"), EXIT_UPSTREAM),
        ):
            with self.subTest(office=office, status=answer.status_code):
                code, rows, err = self.ask("text", number, "--office", office, answer=answer)
                self.assertEqual((code, rows, self.out.exists()), (wanted, [], False), err)

    def test_a_spanish_record_says_which_dates_the_register_did_not_give(self) -> None:
        code, rows, err = self.ask("text", "m-09000001", "--office", "es", answer=spanish("9000001"))
        self.assertEqual((code, rows[1]["owner"], rows[1]["filing_date"]), (0, "Prueba Inventada SL", None))
        asked = etree.fromstring(self.requests[0].content).find(".//{*}buscarExpediente")
        self.assertEqual([(e.tag, [c.text for c in e]) for e in asked], [("signoDistintivoId", ["M", "09000001", None]), ("paginado", ["1", "10"])])  # the names in OEPM's WSDL
        self.assertIn("did not give: filing_date, registration_date, expiry_date", err)
        saved = (self.out / "TM_es_M9000001.xml").read_text()
        self.assertTrue(etree.fromstring(saved.encode()).tag.endswith("signoDistintivoList"))
        self.assertNotIn("resultStatus", saved)

    def test_a_us_record_is_the_offices_pdf(self) -> None:
        pdf = httpx.Response(200, content=b"%PDF-1.4 x", headers={"content-type": "application/pdf"})
        text = "Mark: BLIMPORA\nUS Serial Number: 99000001\n" + "International Class 009: invented goods. " * 10
        code, rows, err = self.ask("text", "99/000,001", "--office", "us", answer=pdf, pdf_text=text)
        self.assertEqual((code, [r["format"] for r in rows], rows[1]["identity"]), (0, ["pdf", "markdown_from_pdf"], "confirmed"), err)
        self.assertEqual((str(self.requests[0].url), self.requests[0].headers["uspto-api-key"]), ("https://tsdrapi.uspto.gov/ts/cd/casestatus/sn99000001/download.pdf", SECRET))
        self.assertEqual(self.ask("text", "99000001", "--office", "us", answer=pdf, pdf_text=text.replace("99000001", "99000002"))[1][1]["identity"], "unconfirmed")
