"""Offline tests for fazan/trademark.py against fake servers. The marks and owners are invented; the shapes are the offices' own (EUIPO's OpenAPI, OEPM's WSDL)."""
from __future__ import annotations

import base64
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
        basic = base64.b64encode(f"{keys.get('EUIPO_CLIENT_ID')}:{keys.get('EUIPO_CLIENT_SECRET')}".encode()).decode()
        for told in (json.dumps(rows, ensure_ascii=False), err, *(f.read_text("utf-8", "replace") for f in self.out.parent.rglob("*") if f.is_file()), *(str(r.url) for r in self.requests)):
            for secret in (*filter(None, keys.values()), "tok-556677", basic):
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
        self.assertEqual(parse_qs(login.content.decode()), {"grant_type": ["client_credentials"], "scope": ["uid"]})
        self.assertEqual(base64.b64decode(login.headers["authorization"].removeprefix("Basic ")).decode(), f"id-778899:{SECRET}")
        self.assertEqual((asked.headers["authorization"], asked.headers["x-ibm-client-id"], asked.url.params["size"]), ("Bearer tok-556677", "id-778899", "20"))
        field = "wordMarkSpecification.verbalElement=="
        self.assertEqual(asked.url.params["query"], f"{field}*Blimpora* or {field}*BLIMPORA* or {field}*blimpora*")
        code, _, err = self.ask("search", "Blim Pora", "--office", "eu", answer=listing({**FOUND, "wordMarkSpecification": {"verbalElement": "BLIM-PORA"}}, {**FOUND, "wordMarkSpecification": {"verbalElement": "BLIMXPORA"}}))
        self.assertIn(f"{field}*blim?pora* or", self.requests[1].url.params["query"])  # EUIPO found 9 marks for "coca cola" and 84 with the hyphen and as one word
        self.assertIn(f"{field}*blimpora*", self.requests[1].url.params["query"])
        self.assertIn("1 record(s)", err)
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
        for argv in (("search", "*", "--office", "eu"), ("search", "a*b", "--office", "eu"), ("search", "a", "--office", "eu", "--limit", "101"), ("search", "a", "--office", "eu", "--origin", "ES"), ("search", "a", "--office", "tmview", "--origin", "UK"), ("text", "M1000001", "--office", "tmview"), ("text", "12", "--office", "us"), ("text", "x", "--office", "eu"), ("text", "123", "--office", "es")):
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
        self.assertIn("--office tmview", " ".join(r["use"] for r in sources.find("TMview")))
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
    UPDATED = httpx.Response(200, json={"collectionMetadata": {k: {"year": "2021", "month": "03", "day": "5"} for k in ("TMINT", "CTMARK", "FMARK")}})

    def inpi(self, *argv: str, answer: httpx.Response, login: int = 200, updated: httpx.Response = UPDATED):
        def serve(request: httpx.Request) -> httpx.Response:
            step = len(self.requests)
            if step == 1:
                return httpx.Response(401, headers=[("set-cookie", "XSRF-TOKEN=x1; Path=/"), ("set-cookie", "__cf_bm=q; Expires=Fri, 25 Dec 2026 06:43:26 GMT")])
            if step == 2:
                return httpx.Response(login, headers=[("set-cookie", "access_token=tok-556677; HttpOnly"), ("set-cookie", "refresh_token=ref; HttpOnly"), ("set-cookie", "XSRF-TOKEN=x2; Path=/")] if login == 200 else [])
            return updated if request.url.path.endswith("/marques/metadata") else answer

        with mock.patch.dict(os.environ, KEYS):
            code, rows, err = self.run_cli(["trademark", *argv, "--office", "inpi"], serve)
        for told in (json.dumps(rows), err, *(f.read_text("utf-8", "replace") for f in self.out.parent.rglob("*") if f.is_file())):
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
        first, login, asked, _ = self.requests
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

    def test_the_day_of_inpis_last_update_is_inpis_own_or_said_to_be_unknown(self) -> None:
        """Its licence asks for that day; our own day in its place would be false."""
        notice = httpx.Response(200, content=NOTICE.encode())
        _, rows, _ = self.inpi("text", "WO9000001", answer=notice)
        self.assertEqual((rows[1]["register_updated"], rows[1]["register_updated_note"]), ("2021-03-05", "the day INPI gives for the last update of this collection"))
        self.assertIn("2021-03-05", (self.out / "TM_inpi_WO9000001.md").read_text().partition("\n---\n")[0])
        self.assertNotIn("2021-03-05", (self.out / "TM_inpi_WO9000001.md").read_text().partition("\n---\n")[2])  # else each recheck shows a change
        newer = NOTICE.replace("<MarkFeature>", "<PublicationDate>2021-04-01</PublicationDate><MarkFeature>")
        self.assertIn("a later one, 2021-04-01", self.inpi("text", "WO9000001", answer=httpx.Response(200, content=newer.encode()))[1][1]["register_updated_note"])
        for silent in (httpx.Response(404), httpx.Response(522), httpx.Response(200, json={"collectionMetadata": {"TMINT": {"year": "x"}}}), httpx.Response(200, json=[])):
            with mock.patch("fazan._http.time.sleep"):
                code, rows, _ = self.inpi("text", "WO9000001", answer=notice, updated=silent)
            self.assertEqual((code, rows[1]["register_updated"], rows[1]["register_updated_note"]), (0, None, "INPI did not give the day of the last update"))
        self.assertEqual(self.inpi("search", "blimpora", answer=french(WORLD))[1][0]["register_updated"], "2021-03-05")
        self.assertEqual(self.requests[-1].headers["accept"], "application/json")  # to */* INPI gives no JSON

    def test_a_wipo_owner_in_free_form_and_old_french_goods_without_a_class(self) -> None:
        free = NOTICE.replace("<FormattedName><OrganizationName>Quellmoor Testing GmbH</OrganizationName></FormattedName>", "<FreeFormatName><FreeFormatNameDetails><FreeFormatNameLine>Quellmoor</FreeFormatNameLine><FreeFormatNameLine>Testing AG</FreeFormatNameLine></FreeFormatNameDetails></FreeFormatName>")
        self.assertEqual(self.inpi("text", "WO9000001", answer=httpx.Response(200, content=free.encode()))[1][1]["owner"], "Quellmoor Testing AG")
        old = NOTICE.replace("<ClassNumber>9</ClassNumber>", "<ClassNumber>00</ClassNumber>").replace("</ClassDescription>", "</ClassDescription><ClassDescription><ClassNumber>18</ClassNumber></ClassDescription>")
        _, rows, _ = self.inpi("text", "WO9000001", answer=httpx.Response(200, content=old.encode()))
        self.assertEqual(rows[1]["classes"], [18])
        text = (self.out / "TM_inpi_WO9000001.md").read_text()
        self.assertIn("Goods and services, without a class: Computer software", text)
        self.assertNotIn("Class 0", text)

    def test_a_short_fault_of_cloudflare_is_asked_again(self) -> None:
        answers = iter([httpx.Response(522), french(WORLD)])
        with mock.patch("fazan._http.time.sleep"):
            step = iter([httpx.Response(401, headers={"set-cookie": "XSRF-TOKEN=x1"}), httpx.Response(200, headers={"set-cookie": "access_token=tok-556677"})])
            with mock.patch.dict(os.environ, KEYS):
                code, rows, err = self.run_cli(["trademark", "search", "blimpora", "--office", "inpi"], lambda q: self.UPDATED if q.url.path.endswith("/metadata") else next(answers) if q.url.path.endswith("/search") else next(step))
        self.assertEqual((code, len(rows)), (0, 1), err)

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
            ("us", "99000001", httpx.Response(404, text="The status is currently unavailable or data has not yet loaded into the database."), EXIT_UPSTREAM), ("tmview", "ES500000009000001", httpx.Response(404), EXIT_UPSTREAM), ("us", "99000001", httpx.Response(500), EXIT_UPSTREAM), ("us", "99000001", httpx.Response(403), EXIT_CREDS),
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

    def us(self, number: str, xml: str, pdf_text: str = "US Serial Number: 99000001\n" + "invented goods " * 20):
        def serve(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/download.pdf"):
                return httpx.Response(200, content=b"%PDF-1.4 x", headers={"content-type": "application/pdf"})
            return httpx.Response(200, content=xml.encode(), headers={"content-type": "application/xml"})

        with mock.patch.dict(os.environ, KEYS):
            code, rows, err = self.run_cli(["trademark", "text", number, "--office", "us"], serve, pdf_text=pdf_text)
        for told in (json.dumps(rows), err, *(f.read_text("utf-8", "replace") for f in self.out.parent.rglob("*") if f.is_file()), *(str(r.url) for r in self.requests)):
            self.assertNotIn(SECRET, told)
        return code, rows, err

    def test_a_us_record_has_its_fields_from_the_xml_and_keeps_the_pdf(self) -> None:
        code, rows, err = self.us("99/000,001", US_XML)
        self.assertEqual((code, [Path(r["path"]).name for r in rows]), (0, ["TM_us_99000001.xml", "TM_us_99000001.md", "TM_us_99000001.pdf"]), err)
        xml, pdf = self.requests
        self.assertEqual([str(r.url) for r in (xml, pdf)], [f"https://tsdrapi.uspto.gov/ts/cd/casestatus/sn99000001/{end}" for end in ("info", "download.pdf")])
        self.assertEqual((xml.headers["uspto-api-key"], xml.headers["accept"]), (SECRET, "application/xml"))  # without it TSDR sometimes sends JSON
        self.assertEqual(
            {k: rows[1][k] for k in ("number", "registration_number", "mark", "owner", "status", "status_date", "filing_date", "registration_date", "renewal_date", "classes", "not_given")},
            {"number": "99000001", "registration_number": "900001", "mark": "BLIMPORA", "owner": "Quellmoor Testing Inc.; Second Testing LLC", "status": "The registration has been renewed.", "status_date": "2024-05-15",
             "filing_date": "2010-04-22", "registration_date": "2011-07-03", "renewal_date": "2021-07-03", "classes": [32, 35], "not_given": ["expiry_date"]},
        )
        text = (self.out / "TM_us_99000001.md").read_text()
        for words in ("Class 32: BEVERAGES", "Class 35: Shops [status of this class: CANCELLED]", "History 2024-05-15: NOTICE OF RENEWAL"):
            self.assertIn(words, text)
        for words in ("OTHER MARK", "First Owner", "Class 45"):
            self.assertNotIn(words, text)
        self.assertEqual((rows[2]["made_on_request"], rows[2]["identity"]), (True, "confirmed"))
        # USPTO prints the time in the PDF, so the audit of a folder would call it changed each time.
        def audit(again: recheck.Call) -> tuple[int, dict[str, str]]:
            with mock.patch.object(recheck, "_fetch_again", return_value=again), mock.patch.object(recheck, "emit") as emit, self.assertRaises(SystemExit) as stop:
                recheck._recheck_directory(self.out)
            return stop.exception.code, {Path(c.args[0]["file"]).suffix: c.args[0]["state"] for c in emit.call_args_list}
        self.assertEqual(audit(recheck.Call(records=rows)), (0, {".xml": "same", ".md": "same", ".pdf": "skipped"}))
        # The PDF is passed over only for a record beside it that was checked.
        self.assertEqual(audit(recheck.Call(code=EXIT_UPSTREAM, error="HTTP 503")), (EXIT_UPSTREAM, {".xml": "not_rechecked", ".md": "not_rechecked", ".pdf": "skipped"}))
        manifest = self.out / "manifest.jsonl"
        manifest.write_text("".join(line for line in manifest.read_text().splitlines(True) if ".pdf" in line))
        self.assertEqual(audit(recheck.Call(records=rows)), (EXIT_UPSTREAM, {".pdf": "not_rechecked"}))

    def test_a_us_mark_is_found_by_its_registration_number(self) -> None:
        for number in ("900001", "0,900,001", "RN900001"):
            code, rows, err = self.us(number, US_XML)
            self.assertEqual((code, rows[0]["number"], self.requests[0].url.path.split("/")[-2]), (0, "99000001", "rn0900001"), err)

    def test_another_us_record_or_pdf_is_not_saved(self) -> None:
        for number, xml, text in (("99000002", US_XML, ""), ("900002", US_XML, ""), ("99000001", "<html/>", ""), ("99000001", "{}", ""), ("99000001", US_XML, "US Serial Number: 99000002 " * 20)):
            with self.subTest(number=number, xml=xml[:9]):
                code, rows, _ = self.us(number, xml, text)
                self.assertEqual((code, rows, self.out.exists()), (EXIT_UPSTREAM, [], False))

    def test_a_us_404_is_not_taken_for_no_such_mark(self) -> None:
        code, _, err = self.ask("text", "99000001", "--office", "us", answer=httpx.Response(404, text="The status is currently unavailable or data has not yet loaded into the database."))
        self.assertEqual(code, EXIT_UPSTREAM)
        self.assertIn("currently unavailable", err)
        self.assertNotIn("no record", err)


# The traps of real TSDR files: the marks, owners and numbers of other cases in the history, a former US class before the class of Nice, and every past owner.
US_XML = """<?xml version="1.0"?><t:TrademarkTransaction xmlns:t="http://www.wipo.int/standards/XMLSchema/ST96/Trademark" xmlns:c="http://www.wipo.int/standards/XMLSchema/ST96/Common"><t:TrademarkTransactionBody><t:TransactionContentBag><t:TransactionData><t:TrademarkBag><t:Trademark>
<t:AssociatedMarkBag><t:AssociatedMark><t:RegistrationNumber>7</t:RegistrationNumber></t:AssociatedMark></t:AssociatedMarkBag>
<c:ApplicationNumber><c:IPOfficeCode>US</c:IPOfficeCode><c:ApplicationNumberText>99000001</c:ApplicationNumberText></c:ApplicationNumber><c:RegistrationNumber>900001</c:RegistrationNumber>
<t:ApplicationDate>2010-04-22-05:00</t:ApplicationDate><c:RegistrationDate>2011-07-03</c:RegistrationDate><t:MarkCurrentStatusDate>2024-05-15</t:MarkCurrentStatusDate><t:MarkCategory>Trademark</t:MarkCategory>
<t:LegalProceedingsBag><t:WordMarkSpecification><t:MarkVerbalElementText>OTHER MARK</t:MarkVerbalElementText></t:WordMarkSpecification></t:LegalProceedingsBag>
<t:MarkRepresentation><t:MarkReproduction><t:WordMarkSpecification><t:MarkVerbalElementText>BLIMPORA</t:MarkVerbalElementText></t:WordMarkSpecification></t:MarkReproduction></t:MarkRepresentation>
<t:GoodsServicesBag><t:GoodsServices><t:GoodsServicesClassificationBag><t:GoodsServicesClassification><t:ClassificationKindCode>Primary</t:ClassificationKindCode><t:ClassNumber>045</t:ClassNumber></t:GoodsServicesClassification>
<t:GoodsServicesClassification><t:ClassificationKindCode>Nice</t:ClassificationKindCode><t:ClassNumber>032</t:ClassNumber></t:GoodsServicesClassification></t:GoodsServicesClassificationBag>
<t:ClassDescriptionBag><t:ClassDescription><t:ClassNumber>045</t:ClassNumber><t:GoodsServicesDescriptionText>BEVERAGES</t:GoodsServicesDescriptionText></t:ClassDescription>
<t:ClassDescription><t:NationalStatusBag><t:NationalStatus><t:NationalStatusExternalDescriptionText>ACTIVE</t:NationalStatusExternalDescriptionText></t:NationalStatus></t:NationalStatusBag></t:ClassDescription></t:ClassDescriptionBag></t:GoodsServices>
<t:GoodsServices><t:GoodsServicesClassificationBag><t:GoodsServicesClassification><t:ClassificationKindCode>Nice</t:ClassificationKindCode><t:ClassNumber>035</t:ClassNumber></t:GoodsServicesClassification></t:GoodsServicesClassificationBag>
<t:ClassDescriptionBag><t:ClassDescription><t:GoodsServicesDescriptionText>Shops</t:GoodsServicesDescriptionText></t:ClassDescription>
<t:ClassDescription><t:NationalStatusBag><t:NationalStatus><t:NationalStatusExternalDescriptionText>CANCELLED</t:NationalStatusExternalDescriptionText></t:NationalStatus></t:NationalStatusBag></t:ClassDescription></t:ClassDescriptionBag></t:GoodsServices></t:GoodsServicesBag>
<t:ApplicantBag><t:Applicant c:sequenceNumber="31"><c:Contact><c:Name><c:EntityName>Quellmoor Testing Inc.</c:EntityName></c:Name></c:Contact></t:Applicant><t:Applicant c:sequenceNumber="31"><c:Contact><c:Name><c:EntityName>Second Testing LLC</c:EntityName></c:Name></c:Contact></t:Applicant>
<t:Applicant c:sequenceNumber="10"><c:Contact><c:Name><c:EntityName>First Owner</c:EntityName></c:Name></c:Contact></t:Applicant></t:ApplicantBag>
<t:MarkEventBag><t:MarkEvent><t:NationalMarkEvent><t:MarkEventDescriptionText>NOTICE OF RENEWAL</t:MarkEventDescriptionText></t:NationalMarkEvent><t:MarkEventDate>2024-05-15</t:MarkEventDate></t:MarkEvent></t:MarkEventBag>
<t:NationalTrademarkInformation><t:MarkCurrentStatusExternalDescriptionText>The registration has been renewed.</t:MarkCurrentStatusExternalDescriptionText><t:RenewalDate>2021-07-03</t:RenewalDate></t:NationalTrademarkInformation>
</t:Trademark></t:TrademarkBag></t:TransactionData></t:TransactionContentBag></t:TrademarkTransactionBody></t:TrademarkTransaction>"""


def copied(n: int, office: str = "ES") -> dict:
    """A mark in TMview's list, in the shape of its sandbox."""
    return {"st13": f"{office}50000000900{n:04}", "registrationOffice": office, "applicationNumber": f"M900{n:04}", "markFeature": "WORD", "niceClasses": [9], "wordMarkSpecification": {"verbalElement": "BLIMPORA"},
            "applicants": [{"identifier": "1", "name": "Prueba Inventada SL"}], "applicationDate": "2018-11-16", "territories": [office], "status": "REGISTERED", "score": 6.1}


class TestTmview(MarkCase):
    def test_a_row_names_the_office_of_origin_and_says_that_no_day_of_update_is_known(self) -> None:
        code, rows, err = self.ask("search", "blimpora", "--office", "tmview", "--origin", "es", answer=listing(copied(1)))
        self.assertEqual((code, rows[0]["number"], rows[0]["office_of_origin"], rows[0]["number_at_origin"], rows[0]["territory"], rows[0]["register_updated"]), (0, "ES500000009000001", "ES", "M9000001", "ES", None), err)
        self.assertIn("copy in TMview (EUIPO) of the register of the office ES", rows[0]["register"])
        self.assertIn("does not say when", rows[0]["register_updated_note"])
        asked = self.requests[1]
        self.assertEqual((asked.url.host, asked.url.path, asked.headers["x-ibm-client-id"]), ("api.euipo.europa.eu", "/tmview-search/trademarks", "id-778899"))
        self.assertEqual(asked.url.params["query"], "registrationOffice==ES and (wordMarkSpecification.verbalElement==*blimpora*)")
        code, rows, err = self.ask("search", "blimpora", "--office", "tmview", "--origin", "ES", answer=listing())
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        self.assertIn("from the office ES", err)

    def test_tmviews_or_between_words_does_not_reach_the_rows(self) -> None:
        """TMview takes *coca cola* for "coca or cola": 3501 Spanish marks in the sandbox, BICOCA among them, where 31 have both words."""
        marks = [{**copied(n), "wordMarkSpecification": {"verbalElement": words}} for n, words in enumerate(("BLIM-PORA", "Blimpora Sun", "BLIM DE PORA", "BLIMO"))]
        code, rows, err = self.ask("search", "Blim Pora", "--office", "tmview", answer=listing(*marks))
        self.assertEqual((code, [r["mark"] for r in rows]), (0, ["BLIM-PORA", "Blimpora Sun"]), err)
        self.assertEqual(self.requests[1].url.params["query"], "(wordMarkSpecification.verbalElement==*Blim* and wordMarkSpecification.verbalElement==*Pora*)")
        self.assertIn("2 record(s)", err)
        code, rows, err = self.ask("search", "Blim Pora", "--office", "tmview", answer=listing(marks[3], total=900))
        self.assertEqual((code, rows), (EXIT_UPSTREAM, []))
        self.assertNotIn("no mark", err)
        self.ask("search", "l'Blimpora", "--office", "tmview", answer=listing())
        self.assertEqual(self.requests[1].url.params["query"], "(wordMarkSpecification.verbalElement==*Blimpora*)")

    def test_more_than_one_page_is_read_and_a_cut_list_says_so(self) -> None:
        def serve(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/accessToken"):
                return httpx.Response(200, json={"access_token": "tok-556677"})
            page, size = int(request.url.params["page"]), int(request.url.params["size"])
            self.assertLessEqual(size, 50)  # TMview answers HTTP 400 to more
            return listing(*(copied(page * size + n) for n in range(size)), total=108)

        with mock.patch.dict(os.environ, KEYS):
            code, rows, err = self.run_cli(["trademark", "search", "blimpora", "--office", "tmview", "--limit", "60"], serve)
        self.assertEqual((code, len({r["number"] for r in rows}), len(self.requests)), (0, 60, 3), err)
        self.assertIn("THE LIST IS NOT COMPLETE: only 60 of up to 108", err)

    def test_an_answer_that_cannot_be_read_is_a_failure(self) -> None:
        for answer in (httpx.Response(404), httpx.Response(400, json={"title": "Invalid"}), httpx.Response(502), listing(total=3), listing({"x": 1}), listing(copied(1, "FR")), httpx.Response(200, json={})):
            with mock.patch("fazan._http.time.sleep"):
                code, rows, err = self.ask("search", "blimpora", "--office", "tmview", "--origin", "ES", answer=answer)
            self.assertEqual((code, rows), (EXIT_UPSTREAM, []), err)

    def test_a_record_is_saved_with_its_goods(self) -> None:
        record = {
            "st13": "ES500000009000001", "registrationOffice": "ES", "applicationNumber": "M9000001", "markFeature": "Combined", "wordMarkSpecification": {"verbalElement": "BLIMPORA"}, "status": "Registered", "statusDate": "2019-06-17",
            "goodsAndServices": [{"classificationKind": "Nice", "classDescriptions": [{"classNumber": "29", "description": [{"language": "es", "terms": ["CARNE", "FRUTAS"]}]}, {"classNumber": 30, "description": {"language": "es", "terms": ["PAN"]}}]}],
            "applicationDate": "2018-11-16", "registrationDate": "2019-06-11", "applicants": [{"office": "ES", "organizationName": "Prueba Inventada SL"}],
        }
        code, rows, err = self.ask("text", "ES500000009000001", "--office", "tmview", answer=httpx.Response(200, json=record))
        self.assertEqual((code, rows[1]["owner"], rows[1]["classes"], rows[1]["status_date"], rows[1]["register_updated"]), (0, "Prueba Inventada SL", [29, 30], "2019-06-17", None), err)
        text = (self.out / "TM_tmview_ES500000009000001.md").read_text()
        for words in ("Class 29: es: CARNE; FRUTAS", "Class 30: es: PAN", "TMview does not say when"):
            self.assertIn(words, text)
        code, rows, _ = self.ask("text", "ES500000009000002", "--office", "tmview", answer=httpx.Response(200, json=record))
        self.assertEqual((code, rows, self.out.exists()), (EXIT_UPSTREAM, [], False))

    def test_the_product_knows_no_sandbox(self) -> None:
        """EUIPO's sandbox holds test data. Only tests/euipo_sandbox.py goes there."""
        for file in Path(trademark.__file__).parent.rglob("*.py"):
            self.assertNotIn("sandbox.euipo", file.read_text("utf-8"), file.name)
