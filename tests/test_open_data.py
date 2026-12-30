"""Offline tests for fazan/open_data.py and the guard for addresses that somebody else wrote, on invented sets."""
from __future__ import annotations

import http.server
import json
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest import mock

import httpcore
import httpx

from fazan import _http, evidence, open_data, recheck, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase

KITES = "11111111-aaaa-4bbb-8ccc-222222222222"
FILE = "f-1"
AT = "https://files.kites.example/kites.csv"
CSV = b"year,kites\n2023,41 kites were flown in the northern district\n"


def ckan(**other: object) -> dict:
    resource = {"id": FILE, "name": "Kites by year", "format": "CSV", "url": AT, "size": 60, "last_modified": "2024-03-02T10:00:00"}
    return {
        "id": KITES, "name": "kites", "title": "Kites flown", "notes": "<p>Kites\nby year</p>", "organization": {"title": "Ministry of Kites"}, "license_title": "Kite Licence 1.0", "license_url": "https://kites.example/licence",
        "metadata_modified": "2026-01-02T00:00:00", "resources": [resource], **other,
    }


def udata(**other: object) -> dict:
    return {"id": "k1", "slug": "cerfs-volants", "title": "Cerfs-volants", "description": "", "organization": {"name": "Ministère des cerfs-volants", "badges": [{"kind": "public-service"}]}, "license": "lov2", "last_update": "2025-05-05T00:00:00",
            "page": "https://www.data.gouv.fr/datasets/cerfs-volants", "resources": [{"id": FILE, "title": "cv.csv", "format": "csv", "url": AT}], **other}


def hub(country: str = "es", **other: object) -> dict:
    return {"id": "cometas", "title": {"es": "Cometas", "en": "Comets"}, "country": {"id": country}, "translation_meta": {"details": {"es": {"machine_translated": False}, "en": {"machine_translated": True}}},
            "publisher": {"name": "Ministerio de Cometas"}, "distributions": [{"id": FILE, "title": {"es": "Cometas CSV"}, "format": {"label": "CSV"}, "access_url": [AT], "license": {"resource": "https://kites.example/l"}}], **other}


def us(**other: object) -> dict:
    return {"slug": "kites", "title": "Kites", "organization": {"name": "City of Kites", "organization_type": "City Government"}, "dcat": {"publisher": {"name": "Kite Office"}, "accessLevel": "public", "modified": "2025-01-01", "distribution": [{"mediaType": "text/csv", "downloadURL": AT}]}, **other}


class PortalCase(EsCase):
    """`answers` maps a host to what it says: JSON, a response, or a function of the request. A search for the word that does not exist finds nothing."""

    def ask(self, *argv: str, host: str = "ckan.publishing.service.gov.uk", api: object = None, file: object = None, control: object = None, robots: str = "") -> tuple[int, list[dict], str]:
        def reply(given: object, request: httpx.Request) -> httpx.Response:
            given = given(request) if callable(given) else given
            return given if isinstance(given, httpx.Response) else httpx.Response(200, json=given)

        def serve(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text=robots) if robots else httpx.Response(404)
            if request.url.host != host:
                return reply(httpx.Response(200, content=CSV, headers={"content-type": "text/csv"}) if file is None else file, request)
            if request.url.params.get("q") == open_data.NO_WORD:
                nothing = {"success": True, "result": {"count": 0, "results": []}, "total": 0, "data": [], "results": [], "sort": "relevance"}
                return reply(nothing if control is None else control, request)
            return reply(api, request)

        if argv[0] == "get":
            self.saved = Path(self.enterContext(tempfile.TemporaryDirectory())) / "sources"
            argv = (*argv, "--out", str(self.saved))
        return self.run_cli(["open-data", *argv], serve)

    def get(self, *more: str, resource: dict | None = None, **how: object) -> tuple[int, list[dict], str]:
        about = ckan(**how.pop("about", {}))
        about["resources"][0].update(resource or {})
        return self.ask("get", "uk", KITES, FILE, *more, api={"success": True, "result": about}, **how)

    def files(self) -> list[str]:
        return sorted(p.name for p in self.saved.glob("*")) if self.saved.exists() else []

    def asked_hosts(self) -> set[str]:
        return {r.url.host for r in self.requests}


def many(*rows: dict, count: object = None) -> dict:
    return {"success": True, "result": {"count": len(rows) if count is None else count, "results": list(rows)}}


class TestSearch(PortalCase):
    def test_a_set_says_whose_it_is(self) -> None:
        code, rows, err = self.ask("search", "kites", "--in", "uk", api=many(ckan(), count=7))
        self.assertEqual(code, 0, err)
        r = rows[0]
        self.assertEqual((r["id"], r["title"], r["publisher"], r["official"], r["matches"], r["portal"], r["portal_host"]), (KITES, "Kites flown", "Ministry of Kites", None, 7, "uk", "ckan.publishing.service.gov.uk"))
        self.assertEqual(r["licence"], "Kite Licence 1.0 (https://kites.example/licence)")
        self.assertEqual(r["updated"], "not stated")  # the day the portal changed its entry is no day of the data
        self.assertIn("7 found for 'kites', 1 shown", err)

    def test_each_kind_of_portal(self) -> None:
        for code_, host, api, title in (
            ("fr", "www.data.gouv.fr", {"total": 1, "data": [udata()]}, "Cerfs-volants"),
            ("eu", "data.europa.eu", {"result": {"count": 1, "results": [hub()]}}, "Cometas"),
            ("us", "catalog.data.gov", {"results": [us()], "sort": "relevance"}, "Kites"),
        ):
            with self.subTest(code_):
                code, rows, err = self.ask("search", "kites", "--in", code_, host=host, api=api, control={"result": {"count": 0, "results": []}} if code_ == "eu" else None)
                self.assertEqual((code, [r["title"] for r in rows]), (0, [title]), err)

    def test_a_machine_translation_is_no_title(self) -> None:
        _, rows, _ = self.ask("search", "cometas", "--in", "eu", host="data.europa.eu", api={"result": {"count": 1, "results": [hub()]}}, control={"result": {"count": 0, "results": []}})
        self.assertEqual((rows[0]["title"], rows[0]["title_by_machine"]), ("Cometas", "Comets"))

    def test_the_us_catalogue_gives_no_total(self) -> None:
        _, rows, err = self.ask("search", "kites", "--in", "us", "--limit", "1", host="catalog.data.gov", api={"results": [us()], "sort": "relevance", "after": "x"})
        self.assertIsNone(rows[0]["matches"])
        self.assertIn("more than 1 found", err)

    def test_a_portal_that_ignores_the_words_shows_nothing(self) -> None:
        code, rows, err = self.ask("search", "kites", "--in", "uk", api=many(ckan()), control=many(ckan(), count=60000))
        self.assertEqual((code, rows), (EXIT_UPSTREAM, []))
        self.assertIn("ignores the words", err)

    def test_a_portal_that_ignores_the_country_shows_nothing(self) -> None:
        none = {"result": {"count": 0, "results": []}}
        code, rows, err = self.ask("search", "cometas", "--in", "es", host="data.europa.eu", api={"result": {"count": 2, "results": [hub(), hub("gr")]}}, control=none)
        self.assertEqual((code, rows), (EXIT_UPSTREAM, []))
        code, rows, err = self.ask("search", "cometas", "--in", "es", host="data.europa.eu", api={"result": {"count": 1, "results": [hub()]}}, control=none)
        self.assertEqual((code, len(rows)), (0, 1), err)
        self.assertIn("limited to Spain", err)
        self.assertEqual({json.loads(r.url.params["facets"])["country"][0] for r in self.requests}, {"es"})

    def test_a_failure_is_not_an_empty_result(self) -> None:
        page = httpx.Response(200, text="<!DOCTYPE html><html><title>Sitio en mantenimiento</title></html>")
        for wrong in (
            page, httpx.Response(900, text="<html>maintenance</html>"), httpx.Response(403, text="no"), httpx.Response(404, text="<html>gone</html>"), httpx.Response(404, json={"success": False}),
            {"success": False, "result": {"count": 0, "results": []}}, {"success": True}, {"success": True, "result": {"results": []}}, {"success": True, "result": {"count": "0", "results": []}},
            {"success": True, "result": {"count": 5, "results": []}}, {"success": True, "result": {"count": 0, "results": [ckan()]}}, {"success": True, "result": {"count": 1, "results": ["x"]}}, [], many(ckan(), ckan(), ckan()),
            many(ckan(id="")),
        ):
            with self.subTest(str(wrong)[:80]):
                code, rows, err = self.ask("search", "kites", "--in", "uk", "--limit", "2", api=wrong)
                self.assertEqual((code, rows), (EXIT_UPSTREAM, []), err)
                self.assertNotIn("No set matched", err)

    def test_nothing_found(self) -> None:
        code, rows, err = self.ask("search", "kites", "--in", "uk", api=many())
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        self.assertIn("does not show that no authority keeps such data", err)

    def test_an_answer_of_another_host_is_not_used(self) -> None:
        moved = httpx.Response(302, headers={"location": "https://elsewhere.example/api"})
        code, _, err = self.ask("search", "kites", "--in", "uk", api=moved, file=many())
        self.assertEqual(code, EXIT_UPSTREAM, err)

    def test_signs_of_a_query_language_are_no_words(self) -> None:
        self.assertEqual(open_data._words('title:kites AND (x) "red kite"'), 'title kites AND x "red kite"')
        self.assertEqual(open_data._words("habitação 住宅 child-care -x"), "habitação 住宅 child-care x")
        for query in ("*:*", "  ", '"'):
            self.assertEqual(self.ask("search", query, "--in", "uk", api=many(ckan()))[0], EXIT_USAGE)
            self.assertEqual(self.requests, [])

    def test_an_unknown_portal(self) -> None:
        for code_ in ("au", "mx", "https://data.gov.au"):
            self.assertEqual(self.ask("search", "kites", "--in", code_)[0], EXIT_USAGE)


def norwegian(**other: object) -> dict:
    return {"id": "0a1b2c3d-1111-2222-3333-444455556666", "title": {"en": None, "nb": "Drager"}, "publisher": {"name": "DRAGETILSYNET", "prefLabel": {"nb": "Dragetilsynet"}}, "accessRights": {"code": "RESTRICTED"}, "modified": "2024-05-05", "distribution": [
        {"title": {"nb": "Drager CSV"}, "fdkFormat": [{"code": "CSV", "name": "CSV"}], "downloadURL": [AT], "license": [{"uri": "https://kites.example/nlod", "prefLabel": {"en": "Kite Licence"}}]}], **other}


DCT, DCAT, TYPE = "http://purl.org/dc/terms/", "http://www.w3.org/ns/dcat#", "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"


def swedish(files: bool = True) -> dict:
    """The graph of one entry. The publisher has a name only in the answer to another question."""
    said = lambda *v: [{"type": "literal", "value": x, **({"lang": lang} if lang else {})} for x, lang in v]  # noqa: E731
    graph = {"https://kites.example/set": {TYPE: said((f"{DCAT}Dataset", "")), f"{DCT}title": said(("Kites", "en"), ("Drakar", "sv")), f"{DCT}publisher": said(("https://kites.example/board", "")), f"{DCT}modified": said(("2026-05-28T08:00:00", ""))}}
    if files:
        graph["https://kites.example/file"] = {TYPE: said((f"{DCAT}Distribution", "")), f"{DCAT}accessURL": said((AT, "")), f"{DCT}format": said(("text/csv", "")), f"{DCT}license": said(("https://kites.example/cc0", ""))}
        graph |= BOARD
    return graph


BOARD = {"https://kites.example/board": {"http://xmlns.com/foaf/0.1/name": [{"type": "literal", "value": "Drakverket"}]}}


def swedish_rows(*graphs: dict) -> dict:
    return {"offset": 0, "limit": 10, "results": len(graphs), "resource": {"children": [{"contextId": "91", "entryId": str(n), "metadata": g} for n, g in enumerate(graphs, 7)]}}


class TestOtherForms(PortalCase):
    """Norway, Sweden and the portals that run on Socrata."""

    ID = norwegian()["id"]

    def norway(self, *argv: str, found: object = None, one: object = None, control: object = None) -> tuple[int, list[dict], str]:
        nothing = {"hits": [], "page": {"totalElements": 0}}

        def search(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.method, "POST")
            asked = json.loads(request.content)["query"] != open_data.NO_WORD
            given = (nothing if found is None else found) if asked else (nothing if control is None else control)
            return given if isinstance(given, httpx.Response) else httpx.Response(200, json=given)

        def file(request: httpx.Request) -> httpx.Response:
            return search(request) if request.url.host == "search.api.fellesdatakatalog.digdir.no" else httpx.Response(200, content=CSV)

        return self.ask(*argv, host="resource.api.fellesdatakatalog.digdir.no", api=one, file=file)

    def test_norway(self) -> None:
        code, (r,), err = self.norway("search", "drager", "--in", "no", found={"hits": [norwegian()], "page": {"totalElements": 5}})
        self.assertEqual((code, r["title"], r["publisher"], r["matches"], r["access"], r["licence"]), (0, "Drager", "Dragetilsynet", 5, "RESTRICTED", "see `show`"), err)
        self.assertNotIn("files", r)  # the search does not tell them, and none would be wrong
        code, (r,), err = self.norway("get", "no", self.ID, self.norway("show", "no", self.ID, one=norwegian())[1][1]["file"], one=norwegian())
        self.assertEqual((code, r["licence"], r["portal"]), (0, "Kite Licence (https://kites.example/nlod)", "no"), err)

    def test_norway_when_it_fails(self) -> None:
        good = {"hits": [norwegian()], "page": {"totalElements": 1}}
        for wrong in (httpx.Response(405), httpx.Response(200, text="<html>x</html>"), {"hits": []}, {"page": {"totalElements": 0}}, {"hits": [], "page": {"totalElements": 4}}, {"hits": [norwegian(id="")], "page": {"totalElements": 1}}):
            code, rows, err = self.norway("search", "drager", "--in", "no", found=wrong)
            self.assertEqual((code, rows), (EXIT_UPSTREAM, []), err)
        self.assertEqual(self.norway("search", "drager", "--in", "no", found=good, control=good)[0], EXIT_UPSTREAM)  # it ignores the words
        self.assertEqual(self.norway("show", "no", self.ID, one=httpx.Response(404))[0], EXIT_NOT_FOUND)
        for wrong in (httpx.Response(404, text="<html>gone</html>"), httpx.Response(500), norwegian(id="other")):
            self.assertEqual(self.norway("show", "no", self.ID, one=wrong)[0], EXIT_UPSTREAM)

    def sweden(self, *argv: str, found: object = None, one: object = None, control: int = 0) -> tuple[int, list[dict], str]:
        def api(request: httpx.Request) -> httpx.Response:
            query = request.url.params.get("query", "")
            if request.url.path != "/store/search":
                given = one
            elif "resource:(" in query:
                given = swedish_rows(BOARD)
            else:
                given = {**swedish_rows(), "results": control} if open_data.NO_WORD in query and not control else swedish_rows(swedish(False)) if open_data.NO_WORD in query else found
            return given if isinstance(given, httpx.Response) else httpx.Response(200, json=given)

        return self.ask(*argv, host="admin.dataportal.se", api=api)

    def test_sweden(self) -> None:
        code, (r,), err = self.sweden("search", 'drakar OR "röd drake"', "--in", "se", found=swedish_rows(swedish(False)))
        self.assertEqual((code, r["id"], r["title"], r["publisher"], r["updated"]), (0, "91_7", "Drakar", "Drakverket", "2026-05-28"), err)
        asked = self.requests[0].url.params["query"]
        self.assertIn('AND (title:"OR" OR', asked)  # a word of the user is never an order to the search
        self.assertIn('title:"röd drake"', asked)
        code, rows, err = self.sweden("show", "se", "91_7", one=swedish())
        self.assertEqual((code, rows[0]["publisher"], rows[1]["url"], rows[1]["licence"]), (0, "Drakverket", AT, "https://kites.example/cc0"), err)

    def test_sweden_when_it_fails(self) -> None:
        two = {**swedish(False), "https://kites.example/two": swedish(False)["https://kites.example/set"]}
        for wrong in (httpx.Response(500), httpx.Response(200, text="<html>x</html>"), {"results": 3}, {"results": 3, "resource": {"children": []}}, swedish_rows(two), swedish_rows({})):
            code, rows, err = self.sweden("search", "drakar", "--in", "se", found=wrong)
            self.assertEqual((code, rows), (EXIT_UPSTREAM, []), err)
        self.assertEqual(self.sweden("search", "drakar", "--in", "se", found=swedish_rows(swedish(False)), control=1)[0], EXIT_UPSTREAM)
        self.assertEqual(self.sweden("show", "se", "91_7", one=httpx.Response(404, json={"status": 404, "error": "No entry with id '7' found in context '91'"}))[0], EXIT_NOT_FOUND)
        for wrong in (httpx.Response(404, text="gone"), {}, two):
            self.assertEqual(self.sweden("show", "se", "91_7", one=wrong)[0], EXIT_UPSTREAM)
        for id_ in ("91", "../x", "91_7/x"):
            self.assertEqual(self.sweden("show", "se", id_, one=swedish())[0], EXIT_USAGE)

    def socrata(self, *argv: str, domain: str = "www.datos.gov.co", kind: str = "dataset", provenance: str = "official", control: int = 0, **about: object) -> tuple[int, list[dict], str]:
        row = {"resource": {"id": "ab12-cd34", "name": "Cometas", "attribution": "Ministerio de Cometas", "type": kind, "provenance": provenance, "data_updated_at": "2026-12-02T20:19:55.000Z"}, "metadata": {"domain": domain, "license": "See Terms of Use"}}

        def other(request: httpx.Request) -> httpx.Response:
            if request.url.host == "api.us.socrata.com":
                rows = [row] if request.url.params["q"] != open_data.NO_WORD or control else []
                return httpx.Response(200, json={"results": rows, "resultSetSize": len(rows)})
            return httpx.Response(200, content=CSV, headers={"content-type": "text/csv"})

        def portal(request: httpx.Request) -> httpx.Response:
            if request.url.path.startswith("/resource/"):
                return httpx.Response(200, content=CSV, headers={"content-type": "text/csv"})
            return httpx.Response(200, json={"id": "ab12-cd34", "name": "Cometas", "assetType": kind, "viewType": "tabular" if kind == "dataset" else "href", "provenance": provenance, "columns": [], **about})

        return self.ask(*argv, host="www.datos.gov.co", api=portal, file=other)

    def test_socrata(self) -> None:
        code, (r,), err = self.socrata("search", "cometas", "--in", "co")
        self.assertEqual((code, r["title"], r["official"], r["licence"], r["formats"]), (0, "Cometas", True, "not stated", ["CSV"]), err)
        self.assertEqual(self.socrata("search", "cometas", "--in", "co", provenance="community")[1][0]["official"], False)
        self.assertEqual(self.socrata("search", "cometas", "--in", "co", domain="data.kites.example")[0], EXIT_UPSTREAM)
        self.assertEqual(self.socrata("search", "cometas", "--in", "co", control=1)[0], EXIT_UPSTREAM)
        code, (r,), err = self.socrata("get", "co", "ab12-cd34", "csv", license={"name": "CC BY"})
        self.assertEqual((code, r["licence"], r["official"]), (0, "CC BY", True), err)
        self.assertIn("limit=50000000", str(self.requests[-1].url).replace("%24", "$"))  # else it sends a thousand rows and is silent about the others

    def test_socrata_without_rows(self) -> None:
        code, rows, err = self.socrata("show", "co", "ab12-cd34", kind="href")
        self.assertEqual((code, len(rows), rows[0]["what"], rows[0]["files"]), (0, 1, "link to another site", 0), err)
        self.assertEqual(self.socrata("show", "co", "ab12-cd34", id="zz12-cd34")[0], EXIT_UPSTREAM)

    def test_a_set_that_nobody_may_have_yet(self) -> None:
        for level, told in (("under_review", "under_review"), ("open", None)):
            _, rows, _ = self.ask("search", "kites", "--in", "ca-on", host="data.ontario.ca", api=many(ckan(access_level=level)))
            self.assertEqual(rows[0].get("access"), told)

    def test_every_portal_has_a_reader_and_an_address_of_a_set(self) -> None:
        for code_, p in open_data.PORTALS.items():
            self.assertIn(p.reader, open_data.READERS)
            for address in (p.api, p.page, p.terms, p.finder):
                self.assertTrue(address == "" or address.startswith("https://"), (code_, address))
            self.assertNotIn(code_, open_data.THROUGH_EU)


KOREAN = "uddi:1111aaaa-22bb"


def korean_list(*ids: str, words: str = "연", total: int | None = None, kind: str = "FILE") -> httpx.Response:
    rows = "".join(f'''<div class="apply-result-item"><span data-ext="CSV">CSV</span><a href="/data/{i}/fileData.do">
        연날리기부_<em>연</em>날리기 현황 </a><ul><li><strong>제공기관</strong> 연날리기부 </li><li><strong>수정일</strong> 2025-07-25</li></ul></div>''' for i in ids)
    rows = rows or '<div class="apply-result-item"><div>검색 결과가 없습니다.</div></div>'
    words = words.replace('"', "&#34;")
    return httpx.Response(200, headers={"content-type": "text/html;charset=UTF-8"}, text=f'''<html><input type="hidden" id="detail-search-form-keyword" value="{words}" name="keyword">
        <input type="hidden" id="detail-search-form-d-type" name="dType" value="{kind}"><p>파일데이터 <span>
        ({len(ids) if total is None else total:,}건) </span></p>{rows}</html>''')


def korean_page(files: str, **other: object) -> httpx.Response:
    about = {"@type": "Dataset", "identifier": "77", "name": "연날리기 현황", "alternateName": "연날리기 현황_20201231", "description": "연도별 <br/>현황", "encodingFormat": "CSV", "creator": {"name": "연날리기부"}, "datePublished": "2020-09-27",
             "dateModified": "2025-07-25", "license": {"name": "이용허락범위 제한 없음", "url": "https://www.data.go.kr/policy"}, **other}
    return httpx.Response(200, text=f'<html><script type="application/ld+json">{json.dumps(about, ensure_ascii=False)}</script>{files}</html>')


KOREAN_BUTTON = f"""<button onclick="fileDetailObj.fn_fileDataDown('77', '{KOREAN}', '','1',\n '1')">다운로드</button>"""


class TestKorea(PortalCase):
    HOST = "www.data.go.kr"

    def search(self, answer: object, control: object = None, words: str = "연") -> tuple[int, list[dict], str]:
        def api(request: httpx.Request) -> object:
            if request.url.params["keyword"] == open_data.NO_WORD:
                return korean_list(words=open_data.NO_WORD) if control is None else control
            return answer
        return self.ask("search", words, "--in", "kr", "--limit", "2", host=self.HOST, api=api)

    def test_search(self) -> None:
        code, rows, err = self.search(korean_list("77", "78", total=1234))
        self.assertEqual(code, 0, err)
        r = rows[0]
        self.assertEqual((r["id"], r["title"], r["publisher"], r["matches"], r["licence"], len(rows)), ("77", "연날리기부_연날리기 현황", "연날리기부", 1234, "see `show`", 2))
        self.assertEqual(r["updated"], "not stated")  # the page has only the day when the entry changed
        self.assertEqual(self.search(korean_list("77", words='"연 날리기"'), words='"연 날리기"')[0], 0)

    def test_nothing_found(self) -> None:
        code, rows, err = self.search(korean_list())
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []), err)

    def test_a_failure_is_not_an_empty_result(self) -> None:
        for answer in (
            httpx.Response(200, text="<html>점검 중</html>"), httpx.Response(404, text="<html></html>"), httpx.Response(500), korean_list(words="다른 말"), korean_list("77", kind="API"),
            korean_list(total=5), korean_list("77", total=0), korean_list("77", "78", "79"), httpx.Response(200, text=korean_list("77").text.replace("/data/77/", "/other/77/")),
        ):
            code, rows, err = self.search(answer)
            self.assertEqual((code, rows), (EXIT_UPSTREAM, []), err)

    def test_a_portal_that_ignores_the_words_shows_nothing(self) -> None:
        self.assertEqual(self.search(korean_list("77"), control=korean_list("77", words=open_data.NO_WORD))[:2], (EXIT_UPSTREAM, []))

    def show(self, answer: object, set_id: str = "77") -> tuple[int, list[dict], str]:
        return self.ask("show", "kr", set_id, host=self.HOST, api=answer)

    def test_show(self) -> None:
        code, (about, file), err = self.show(korean_page(KOREAN_BUTTON * 2))
        self.assertEqual(code, 0, err)
        self.assertEqual((about["licence"], about["publisher"], about["updated"], about["entry_changed"], about["about"]), ("이용허락범위 제한 없음 (https://www.data.go.kr/policy)", "연날리기부", "not stated", "2025-07-25", "연도별 현황"))
        self.assertEqual((file["file"], file["name"], file["format"], file["fetch"]), (KOREAN, "연날리기 현황_20201231", "CSV", f"fazan law open-data get kr 77 {KOREAN}"))

    def test_a_file_that_the_authority_keeps_itself(self) -> None:
        code, rows, err = self.show(korean_page("""<button onclick="fn_fileDataGoLink('77')"></button><strong class="key">URL</strong><div><a href="#">http://kites.example/a?b=1&amp;amp;c=2</a></div>"""))
        self.assertEqual((code, rows[1]["url"], rows[1]["host"]), (0, "http://kites.example/a?b=1&c=2", "kites.example"), err)

    def test_show_when_it_fails(self) -> None:
        self.assertEqual(self.show(httpx.Response(404, text="<p>요청하신 페이지를 찾을 수 없습니다.</p>"))[0], EXIT_NOT_FOUND)
        for answer in (httpx.Response(404, text="gone"), httpx.Response(200, text="<html>"), korean_page(""), korean_page(KOREAN_BUTTON, identifier="78"), httpx.Response(200, text='<script type="application/ld+json">[1]</script>')):
            code, rows, err = self.show(answer)
            self.assertEqual((code, rows), (EXIT_UPSTREAM, []), err)
        self.assertEqual(self.show(korean_page(KOREAN_BUTTON), "../77")[0], EXIT_USAGE)
        self.assertEqual(self.requests, [])

    def fetch(self, *, limit: object = None, where: object = None, content: bytes = CSV) -> tuple[int, list[dict], str]:
        def api(request: httpx.Request) -> object:
            match request.url.path:
                case "/data/77/fileData.do":
                    return korean_page(KOREAN_BUTTON)
                case "/tcs/dss/selectFileDataDownload.do":
                    return {"status": True, "atchFileId": "FILE_09", "fileDetailSn": "1"} if where is None else where
                case "/cmm/cmm/check-limit.json":
                    self.assertEqual((request.method, request.content), ("POST", b"atchFileId=FILE_09&fileDetailSn=1"))
                    return {"needCaptcha": False} if limit is None else limit
                case "/cmm/cmm/fileDownload.do":
                    name = 'attachment; filename="연날리기.csv"'.encode()  # as it is sent, not in the form of the standard
                    return httpx.Response(200, content=content, headers=[(b"content-type", b"application/octet-stream"), (b"content-disposition", name)])
            raise AssertionError(request.url)
        return self.ask("get", "kr", "77", KOREAN, host=self.HOST, api=api)

    def test_get(self) -> None:
        code, (record,), err = self.fetch()
        self.assertEqual(code, 0, err)
        self.assertTrue(record["path"].endswith(".csv"), record)
        self.assertEqual((record["source_url"], record["dataset"], record["licence"]), ("https://www.data.go.kr/cmm/cmm/fileDownload.do?atchFileId=FILE_09&fileDetailSn=1", "kr:77", "이용허락범위 제한 없음 (https://www.data.go.kr/policy)"))
        self.assertNotIn("UTF-8", err)

    def test_letters_that_are_not_utf8_are_told(self) -> None:
        code, _, err = self.fetch(content="연도,건수\n2020,41\n".encode("cp949"))
        self.assertEqual(code, 0, err)
        self.assertIn("not stored as UTF-8", err)

    def test_a_check_for_people_is_never_passed(self) -> None:
        for limit in ({"needCaptcha": True}, {}, {"needCaptcha": None}, [], httpx.Response(200, text="<html>"), httpx.Response(403, json={"needCaptcha": False})):
            code, rows, err = self.fetch(limit=limit)
            self.assertEqual((code, rows, self.files()), (EXIT_UPSTREAM, [], []), err)
            self.assertNotIn("/cmm/cmm/fileDownload.do", [r.url.path for r in self.requests])

    def test_no_file_behind_the_button(self) -> None:
        for where in ({"status": False, "error": "x"}, {"status": True}, {"status": True, "atchFileId": "../a", "fileDetailSn": "1"}, [], httpx.Response(200, text="<html>")):
            code, rows, err = self.fetch(where=where)
            self.assertEqual((code, rows, self.files()), (EXIT_UPSTREAM, [], []), err)


class TestShow(PortalCase):
    def test_files_chosen_by_name(self) -> None:
        many_files = [{"id": f"f{n}", "name": f"Kites{n}.zip", "url": AT, "format": "ZIP"} for n in range(open_data.MAX_FILES + 9)]
        code, rows, err = self.ask("show", "uk", KITES, "--named", f"kites{open_data.MAX_FILES + 8} ZIP", api={"success": True, "result": ckan(resources=many_files)})
        self.assertEqual((code, [r["file"] for r in rows[1:]], rows[0]["files"]), (0, [f"f{open_data.MAX_FILES + 8}"], len(many_files)), err)
        self.assertIn(f"1 of {len(many_files)} files", err)

    def show(self, about: dict, **how: object) -> tuple[int, list[dict], str]:
        return self.ask("show", "uk", KITES, api={"success": True, "result": about}, **how)

    def test_files_with_their_real_host(self) -> None:
        code, (head, f), err = self.show(ckan())
        self.assertEqual((code, head["about"], head["files"]), (0, "Kites by year", 1), err)
        self.assertEqual((f["file"], f["host"], f["bytes"], f["updated"], f["licence"]), (FILE, "files.kites.example", 60, "2024-03-02", "Kite Licence 1.0 (https://kites.example/licence)"))
        self.assertEqual(f["fetch"], f"fazan law open-data get uk {KITES} {FILE}")
        self.assertEqual(self.asked_hosts(), {"ckan.publishing.service.gov.uk"})  # `show` opens no file

    def test_a_missing_licence_is_told(self) -> None:
        for title in (None, "", "notspecified", "License not specified"):
            _, rows, err = self.show(ckan(license_title=title, license_url=None))
            self.assertEqual((rows[0]["licence"], rows[1]["licence"]), ("not stated", "not stated"))
            self.assertIn("does not mean that the set is free", err)

    def test_licences_that_differ_by_file(self) -> None:
        files = [{"id": "a", "url": AT, "license": "A"}, {"id": "b", "url": AT, "license": "B"}, {"id": "c", "url": AT}]
        _, rows, _ = self.show(ckan(license_title="", license_url="", resources=files))
        self.assertEqual(rows[0]["licence"], "A; B, differs by file, and not stated for some files")

    def test_a_private_publisher(self) -> None:
        for given, name, official in (({"organization": None, "owner": {"first_name": "Ada", "last_name": "Kite"}}, "a private user of the portal", False), ({"organization": {"name": "Kite Ltd", "badges": [{"kind": "company"}]}}, "Kite Ltd", False), ({}, "Ministère des cerfs-volants", None)):
            _, rows, err = self.ask("show", "fr", "k1", host="www.data.gouv.fr", api=udata(**given))
            self.assertEqual((rows[0]["publisher"], rows[0]["official"]), (name, official))
            self.assertNotIn("Ada", json.dumps(rows) + err)

    def test_another_set_or_none(self) -> None:
        self.assertEqual(self.show(ckan(id="other", name="other"))[0], EXIT_UPSTREAM)
        missing = httpx.Response(404, json={"success": False, "error": {"__type": "Not Found Error"}})
        self.assertEqual(self.ask("show", "uk", KITES, api=missing)[0], EXIT_NOT_FOUND)
        for gone in (httpx.Response(404, text="<html>x</html>"), httpx.Response(404, json={"success": False}), {"success": True}):
            self.assertEqual(self.ask("show", "uk", KITES, api=gone)[0], EXIT_UPSTREAM)

    def test_a_set_of_another_country(self) -> None:
        self.assertEqual(self.ask("show", "es", "cometas", host="data.europa.eu", api={"result": hub("gr")})[0], EXIT_NOT_FOUND)

    def test_an_id_cannot_leave_its_place_in_the_address(self) -> None:
        self.ask("show", "fr", "../../users/me?x=1", host="www.data.gouv.fr", api=udata())
        self.assertEqual(self.requests[0].url.raw_path, b"/api/1/datasets/..%2F..%2Fusers%2Fme%3Fx%3D1/")

    def test_a_file_without_an_id_keeps_its_mark(self) -> None:
        other = {"mediaType": "text/csv", "downloadURL": "https://files.kites.example/new.csv"}
        before, after = us(), us()
        after["dcat"] = {**after["dcat"], "distribution": [other, *after["dcat"]["distribution"]]}
        marks = [self.ask("show", "us", "kites", host="catalog.data.gov", api={"results": [x], "total": 1})[1][-1]["file"] for x in (before, after)]
        self.assertEqual(marks[0], marks[1])

    def test_an_address_that_will_not_be_opened(self) -> None:
        for url in ("ftp://files.kites.example/a.csv", "javascript:alert(1)", "https://u:p@files.kites.example/a", "https://[x", ""):
            _, rows, _ = self.show(ckan(resources=[{"id": FILE, "url": url}]))
            with self.subTest(url):
                self.assertIn("not_opened", rows[1])
                self.assertNotIn("fetch", rows[1])


class TestGet(PortalCase):
    def test_the_record_names_the_portal_and_the_real_host(self) -> None:
        code, (r,), err = self.get()
        self.assertEqual(code, 0, err)
        self.assertEqual((r["kind"], r["official"], r["portal"], r["portal_host"], r["file_host"], r["source_url"]), ("data", None, "uk", "ckan.publishing.service.gov.uk", "files.kites.example", AT))
        self.assertEqual((r["licence"], r["dataset"], r["citation_url"]), ("Kite Licence 1.0 (https://kites.example/licence)", f"uk:{KITES}", f"https://www.data.gov.uk/dataset/{KITES}/kites"))
        self.assertTrue({"id", "celex", "act_status", "jurisdiction"}.isdisjoint(r))
        self.assertEqual(Path(r["path"]).read_bytes(), CSV)
        self.assertIn("name private people", err)

    def test_hostile_addresses_are_not_opened(self) -> None:
        for url in ("ftp://files.kites.example/a", "file:///etc/passwd", "https://u:p@files.kites.example/a", "https://files.kites.example\\@evil.example/", "gopher://x/"):
            with self.subTest(url):
                code, rows, err = self.get(resource={"url": url})
                self.assertEqual((code, rows, self.files()), (EXIT_UPSTREAM, [], []), err)
                self.assertEqual(self.asked_hosts(), {"ckan.publishing.service.gov.uk"})

    def test_http_is_asked_for_over_https(self) -> None:
        code, (r,), err = self.get(resource={"url": "http://files.kites.example:80/kites.csv"})
        self.assertEqual((code, r["source_url"]), (0, AT), err)
        self.assertEqual({q.url.scheme for q in self.requests}, {"https"})

    def test_a_redirect_is_checked_like_the_first_address(self) -> None:
        def to(place: str):
            return lambda q: httpx.Response(302, headers={"location": place}) if q.url.path == "/kites.csv" else httpx.Response(200, content=CSV)

        for place in ("http://other.example/x", "file:///etc/passwd", "https://a:b@other.example/x"):
            code, rows, err = self.get(file=to(place))
            self.assertEqual((code, rows, self.files()), (EXIT_UPSTREAM, [], []), err)
            self.assertNotIn("other.example", self.asked_hosts())
        code, (r,), err = self.get(file=to("https://store.example/x?sig=SECRET&se=1"))
        self.assertEqual((code, r["file_host"], r["source_url"]), (0, "store.example", "https://store.example/x"), err)
        self.assertNotIn("SECRET", err + (self.saved / "manifest.jsonl").read_text())
        code, _, err = self.get(file=lambda q: httpx.Response(302, headers={"location": q.url.path + "x"}))
        self.assertEqual(code, EXIT_UPSTREAM)
        self.assertIn("more than 5 times", err)

    def test_every_request_to_another_host_is_guarded(self) -> None:
        guarded: dict[str, set[bool]] = {}
        real = _http.cached_get

        def watch(url: str, **how: object):
            guarded.setdefault(httpx.URL(url).host, set()).add(bool(how.get("foreign")))
            return real(url, **how)

        with mock.patch.object(open_data, "cached_get", watch), mock.patch.object(sources, "cached_get", watch):
            code, _, err = self.get(file=lambda q: httpx.Response(302, headers={"location": "https://store.example/x"}) if q.url.host == "files.kites.example" else httpx.Response(200, content=CSV))
        self.assertEqual(code, 0, err)
        self.assertEqual((guarded["files.kites.example"], guarded["store.example"]), ({True}, {True}))

    def test_robots_and_sites_for_people_only(self) -> None:
        code, _, err = self.get(robots="User-agent: *\nDisallow: /")
        self.assertEqual((code, self.files()), (EXIT_UPSTREAM, []))
        self.assertIn("robots.txt", err)
        with mock.patch.object(sources, "_source_for_url", return_value={"id": "x", "url": AT, "holds": "", "checked": "", "automation": "person_only", "reason": "human check"}):
            self.assertEqual(self.get()[0], EXIT_UPSTREAM)

    def test_the_store_of_the_portal_itself_is_part_of_it(self) -> None:
        for host, wanted in (("static.data.gouv.fr", 0), ("files.kites.example", EXIT_UPSTREAM), ("static.data.gouv.fr.evil.example", EXIT_UPSTREAM)):
            about = udata(resources=[{"id": FILE, "title": "cv.csv", "format": "csv", "url": f"https://{host}/cv.csv"}])
            self.assertEqual(self.ask("get", "fr", "k1", FILE, host="www.data.gouv.fr", api=about, robots="User-agent: *\nDisallow: /")[0], wanted, host)

    def test_a_law_is_sent_to_its_own_command(self) -> None:
        for url in ("https://www.boe.es/buscar/act.php?id=BOE-A-2015-11430", "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32016R0679"):
            code, rows, err = self.get(resource={"url": url})
            self.assertEqual((code, rows), (EXIT_USAGE, []))
            self.assertIn("fazan law", err)

    def test_the_size_limit(self) -> None:
        code, _, err = self.get("--max-mb", "1", resource={"size": 2_000_000})
        self.assertEqual((code, self.asked_hosts()), (EXIT_USAGE, {"ckan.publishing.service.gov.uk"}), err)
        code, _, err = self.get("--max-mb", "1", file=httpx.Response(200, content=b"x" * 1_000_001))  # the portal said 60 bytes
        self.assertEqual((code, self.files()), (EXIT_UPSTREAM, []))
        self.assertIn("--max-mb raises", err)
        self.assertEqual(self.get("--max-mb", "201")[0], EXIT_USAGE)

    def test_what_is_no_file_is_not_saved(self) -> None:
        for body, kind in (
            (b"<!DOCTYPE html><html>Log in</html>", "text/csv"), (b"\xef\xbb\xbf<HTML lang=en>", "text/csv"), (b"please log in", "text/html; charset=utf-8"), (b"", "text/csv"), (b'{"error": "no such table"}', "application/json"),
            (b"<?xml version='1.0'?><Error>denied</Error>", "text/xml"), (b"<?xml version='1.0'?><WFS_Capabilities version='2.0.0'>", "text/xml"),
        ):
            with self.subTest(body):
                code, rows, err = self.get(file=httpx.Response(200, content=body, headers={"content-type": kind}))
                self.assertEqual((code, rows, self.files()), (EXIT_UPSTREAM, [], []), err)
        for stated in ("XML", "HTML", ""):
            code, _, err = self.get(resource={"format": stated}, file=httpx.Response(200, content=b"<?xml version='1.0'?><!DOCTYPE html><html><p>Log in</p></html>"))
            self.assertEqual((code, self.files()), (EXIT_UPSTREAM, []))
            self.assertIn("is a web page", err)
        self.assertEqual(self.get(resource={"format": "WMS"}, file=httpx.Response(200, content=b"<WMS_Capabilities >"))[0], EXIT_UPSTREAM)
        self.assertEqual(self.get(file=httpx.Response(404))[0], EXIT_NOT_FOUND)

    def test_the_ending_comes_from_the_bytes(self) -> None:
        for body, stated, ending in (
            (b"PK\x03\x04rest", "XLSX", ".xlsx"), (b"PK\x03\x04rest", "CSV", ".zip"), (b"%PDF-1.7", "CSV", ".pdf"), (b"a;b", "CSV", ".csv"), (b"a;b", "sh", ".txt"), (b"#!/bin/sh\nrm", "exe", ".txt"), (b"MZ\0\0", "CSV", ".bin"),
            (b"[1]", "GeoJSON", ".json"), (b"<rdf/>", "RDF", ".xml"), (b"\x1f\x8b\x08", "CSV", ".gz"),
        ):
            self.assertEqual(open_data._ending(body, stated, ""), ending)

    def test_files_that_cannot_be_told_apart(self) -> None:
        twice = [{"id": FILE, "url": AT}, {"id": FILE, "url": AT + "?2"}]
        self.assertEqual(self.get(about={"resources": twice})[0], EXIT_UPSTREAM)
        self.assertEqual(self.ask("get", "uk", KITES, "f-9", api={"success": True, "result": ckan()})[0], EXIT_NOT_FOUND)


class TestCheck(PortalCase):
    def check(self) -> dict:
        answer = self.saved.parent / "answer.md"
        name = next(self.saved.glob("uk_*")).name
        answer.write_text(f'The table says "41 kites were flown in the northern district" [Kites](sources/{name}).\n', encoding="utf-8")
        return evidence.verify(answer, {"visit": "20240108"})

    def test_data_is_never_taken_for_law(self) -> None:
        # the names a stranger gives a set and a file cannot make it an act either
        for about in ({}, {"id": KITES, "name": "32016R0679", "title": "32016R0679"}):
            self.get(about=about)
            _, record = evidence.read_source(next(self.saved.glob("uk_*")))
            self.assertFalse(evidence.is_legislation(record))
            told = self.check()
            self.assertEqual(told["problems"], [])
            self.assertTrue(any("no official text of a law" in w for w in told["warnings"]), told)

    def test_the_file_of_a_private_user_is_blocked(self) -> None:
        with mock.patch.dict(open_data.READERS, {"ckan": (None, lambda portal, set_id: {**open_data._ckan_set(portal, ckan()), "official": False})}):
            self.get()
        self.assertEqual(self.check()["result"], "blocked")

    def test_it_can_be_asked_again(self) -> None:
        _, (r,), _ = self.get()
        command = ["law", "open-data", "get", "uk", KITES, FILE]
        self.assertEqual(recheck.fresh_command({**r, "command": [*command, "--out", "x"]}), command)


class TestForeignAddress(unittest.TestCase):
    """The guard itself, without the fake transport of the other tests."""

    def refused(self, url: str, **how: object) -> str:
        with self.assertRaises(_http.Stop) as stop, mock.patch.object(_http, "rate_limit", return_value=True), mock.patch("sys.stderr"):
            _http.cached_get(url, foreign=True, retries=0, **how)
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)
        return stop.exception.reason

    def test_which_addresses_are_public(self) -> None:
        for inside in (
            "127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1", "255.255.255.255", "::1", "::", "fe80::1", "fe80::1%eth0", "fc00::1", "ff02::1",
            "::ffff:127.0.0.1", "::ffff:10.0.0.1", "64:ff9b::7f00:1", "64:ff9b::a00:1", "2002:7f00:1::", "2002:a00:1::1", "localhost", "",
        ):
            self.assertFalse(_http.is_public(inside), inside)
        for outside in ("8.8.8.8", "2606:4700:4700::1111", "64:ff9b::808:808"):
            self.assertTrue(_http.is_public(outside), outside)

    def test_the_address_is_checked_before_its_name_is_looked_up(self) -> None:
        with mock.patch.object(_http.socket, "getaddrinfo") as asked:
            for url in ("http://kites.example/", "ftp://kites.example/", "https://a:b@kites.example/", "https:///x", "https://[x/"):
                self.assertIn("was not opened", self.refused(url))
        asked.assert_not_called()

    def test_a_name_that_leads_inside_is_not_connected_to(self) -> None:
        for places in (["127.0.0.1"], ["8.8.8.8", "10.0.0.1"], ["::1"]):
            found = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (p, 443)) for p in places]
            with mock.patch.object(_http.socket, "getaddrinfo", return_value=found), mock.patch.object(httpcore.SyncBackend, "connect_tcp") as connect:
                self.assertIn("not on the open internet", self.refused("https://data.kites.example/a.csv"))
                connect.assert_not_called()

    def test_the_connection_goes_to_the_address_that_was_checked(self) -> None:
        answers = [[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))], [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]]
        with mock.patch.object(_http.socket, "getaddrinfo", side_effect=answers) as asked, mock.patch.object(httpcore.SyncBackend, "connect_tcp", side_effect=httpcore.ConnectError("closed")) as connect:
            self.assertIn("closed", self.refused("https://data.kites.example/a.csv"))
        self.assertEqual((asked.call_count, connect.call_args.args[0]), (1, "8.8.8.8"))

    def test_a_server_on_this_computer_is_never_reached(self) -> None:
        reached: list[str] = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                reached.append(self.path)

            do_CONNECT = do_GET

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        port = server.server_port
        with mock.patch.dict("os.environ", {"HTTPS_PROXY": f"http://127.0.0.1:{port}", "ALL_PROXY": f"http://127.0.0.1:{port}"}):  # a proxy would look the name up itself
            for url in (f"https://127.0.0.1:{port}/", f"https://localhost:{port}/", f"https://[::ffff:127.0.0.1]:{port}/", "https://x.gob.es.localhost/"):
                self.refused(url)
        self.assertEqual(reached, [])

    def test_the_hosts_with_their_own_certificates_are_guarded_too(self) -> None:
        with _http.make_client(foreign=True) as client:
            for url in ("https://kites.example/", "https://a.gob.es/", "https://portaldogc.gencat.cat/"):
                self.assertIsInstance(client._transport_for_url(httpx.URL(url))._pool._network_backend, _http._PublicOnly)

    def test_a_redirect_to_an_address_without_encryption(self) -> None:
        with mock.patch.object(httpx.HTTPTransport, "handle_request", return_value=httpx.Response(302, headers={"location": "http://kites.example/"})):
            self.assertIn("only https", self.refused("https://kites.example/"))


if __name__ == "__main__":
    unittest.main()
