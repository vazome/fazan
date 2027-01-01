"""Fixes to fazan/archive.py, fazan/stats.py and fazan/pdf_extract.py. No network."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import httpx

from fazan import _http, archive, pdf_extract, stats


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = tmp.name
        env = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp.name, "IA_S3_ACCESS_KEY": "AKEY", "IA_S3_SECRET_KEY": "SKEY"})
        env.start()
        self.addCleanup(env.stop)

    def run_cli(self, main, *argv: str) -> tuple[int, list[dict], str]:
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with mock.patch("sys.argv", ["x", *argv]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                main()
            except SystemExit as exc:
                code = exc.code
        return code, [json.loads(line) for line in out.getvalue().splitlines()], err.getvalue()

    def transport(self, module, handler) -> None:
        real = httpx.Client
        patch = mock.patch.object(module, "make_client", lambda follow_redirects=True, **k: real(
            transport=httpx.MockTransport(handler), follow_redirects=follow_redirects))
        patch.start()
        self.addCleanup(patch.stop)


def answers(body: object):
    def fake_get(url: str, **kw):
        return 200, json.dumps(body).encode(), {_http.RETRIEVED_AT: "2026-01-01T00:00:00Z"}, url
    return fake_get


class IneTest(Case):
    def _table(self, *argv: str) -> dict:
        # 2025-12-01 and 2026-07-01, both at midnight in Madrid (winter and summer time).
        series = [{"COD": "A", "Data": [{"Fecha": 1764543600000}, {"Fecha": 1782856800000}]}]
        with mock.patch.object(stats, "cached_get", side_effect=answers(series)):
            return self.run_cli(stats.main, "ine", "table", "1", "--out", self.out, *argv)[1][0]

    def test_dates_are_spanish_days(self) -> None:
        text = Path(self._table()["path"]).read_text()
        self.assertIn("2025-12-01", text)
        self.assertIn("2026-07-01", text)

    def test_each_number_of_periods_has_its_own_file(self) -> None:
        names = [Path(self._table(*argv)["path"]).name for argv in ((), ("--last", "3"), ("--last", "0"))]
        self.assertEqual(names, ["ine_1_ES.csv", "ine_1_ES_last3.csv", "ine_1_ES_full.csv"])


class UnhcrTest(Case):
    def _run(self, pages: list[list[dict]], *argv: str):
        def fake_get(url: str, **kw):
            n = kw["params"]["page"]
            return answers({"items": pages[n - 1], "maxPages": len(pages)})(url)

        countries = ({"ESP": {"code": "SPA", "iso": "ESP"}}, {})
        with mock.patch.object(stats, "_unhcr_country_map", return_value=countries), \
             mock.patch.object(stats, "cached_get", side_effect=fake_get):
            return self.run_cli(stats.main, "unhcr", "population", "--out", self.out, *argv)

    def test_partial_file_does_not_replace_the_complete_one(self) -> None:
        pages = [[{"year": 1}], [{"year": 2}]]
        full = Path(self._run(pages)[1][0]["path"])
        before = full.read_bytes()
        partial = Path(self._run(pages, "--max-pages", "1")[1][0]["path"])
        self.assertEqual(partial.name, full.stem + "_INCOMPLETE.csv")
        self.assertEqual(full.read_bytes(), before)

    def test_empty_last_page_is_not_complete(self) -> None:
        self.assertEqual(self._run([[{"year": 1}], []])[0], _http.EXIT_UPSTREAM)

    def test_empty_country_list_is_a_usage_error(self) -> None:
        for argv in (("--coa", ","), ("--coa", ""), ("--coo", " , ")):
            self.assertEqual(self._run([[{"year": 1}]], *argv)[0], _http.EXIT_USAGE, argv)


class EurostatTest(Case):
    def test_until_gets_its_own_file(self) -> None:
        answer = (200, b"a,b\n1,2\n", {_http.RETRIEVED_AT: "2026-01-01T00:00:00Z"}, "https://example.org/")
        with mock.patch.object(stats, "cached_get", return_value=answer):
            names = [Path(self.run_cli(stats.main, "eurostat", "data", "x", "--out", self.out, *argv)[1][0]["path"]).name
                     for argv in ((), ("--until", "2023"))]
        self.assertEqual(names, ["eurostat_x_all.csv", "eurostat_x_all_until2023.csv"])


class ArchiveNamesTest(Case):
    def _name(self, body: object, *argv: str) -> str:
        with mock.patch.object(archive, "cached_get", side_effect=answers(body)):
            return Path(self.run_cli(archive.main, *argv, "--out", self.out)[1][0]["path"]).name

    def test_cdx_options_change_the_name(self) -> None:
        rows = [["h"], ["20200101000000", "u", "200", "text/html", "d"]]
        plain = self._name(rows, "cdx", "a.es")
        self.assertEqual(plain, "cdx_a.es.tsv")
        self.assertEqual(self._name(rows, "cdx", "a.es", "--limit", "100", "--no-wait"), plain)
        other = [self._name(rows, "cdx", "a.es", *o) for o in (
            ("--grep", "x"), ("--mime", "x"), ("--limit", "5"), ("--subdomains",), ("--all-captures",), ("--all-status",))]
        self.assertEqual(len({plain, *other}), 7)

    def test_arquivo_limit_changes_the_name(self) -> None:
        row = {"timestamp": "1", "url": "u"}
        self.assertEqual(self._name(row, "arquivo", "a.es"), "arquivo_a.es.tsv")
        self.assertNotEqual(self._name(row, "arquivo", "a.es", "--limit", "5"), "arquivo_a.es.tsv")


class WaybackTest(Case):
    def test_same_page_written_differently_is_not_a_redirect(self) -> None:
        for asked, served in (("https://es.wikipedia.org/wiki/España", "https://es.wikipedia.org/wiki/Espa%C3%B1a"),
                              ("http://example.com:80", "http://example.com/"),
                              ("https://example.com:443/a?b=1#c", "https://www.example.com/a?b=1")):
            self.assertEqual(archive._bare_url(asked), archive._bare_url(served), asked)
        self.assertNotEqual(archive._bare_url("example.com:8080/"), archive._bare_url("example.com/"))
        self.assertNotEqual(archive._bare_url("example.com/old"), archive._bare_url("example.com/new"))

    def test_rejected_answer_is_not_left_in_the_cache(self) -> None:
        def handler(r: httpx.Request) -> httpx.Response:
            if r.url.host == "web.archive.org":
                return httpx.Response(302, headers={"location": "https://elsewhere.example/x"})
            return httpx.Response(200, text="<p>x</p>")

        self.transport(_http, handler)
        with mock.patch.object(_http, "rate_limit", return_value=True):
            code = self.run_cli(archive.main, "fetch", "https://example.org/z", "--out", self.out)[0]
        self.assertEqual(code, _http.EXIT_UPSTREAM)
        self.assertEqual(list(Path(self.out).rglob("*.entry")), [])


class SaveTest(Case):
    def _save(self, handler) -> tuple[int, list[dict], str]:
        self.transport(archive, handler)
        with mock.patch.object(archive, "rate_limit", return_value=True):
            return self.run_cli(archive.main, "save", "https://example.org/p", "--out", self.out, "--json")

    def test_accepted_job_prints_one_record(self) -> None:
        code, records, err = self._save(lambda r: httpx.Response(200, json={"job_id": "spn2-1", "echo": "AKEY:SKEY"}))
        self.assertEqual((code, len(records)), (0, 1))
        record = records[0]
        self.assertEqual((record["job_id"], record["capture_status"]), ("spn2-1", "submitted"))
        for key in ("path", "source_url", "citation_url", "retrieved_at", "sha256", "version_or_as_of", "bytes"):
            self.assertIn(key, record)
        for text in (json.dumps(record), err, Path(record["path"]).read_text()):
            self.assertNotIn("KEY", text)

    def test_anything_else_is_an_upstream_failure_without_keys(self) -> None:
        def timeout(r):
            raise httpx.ConnectTimeout("SKEY")

        for handler in (lambda r: httpx.Response(200, text="<html>Please log in</html>"),
                        lambda r: httpx.Response(302, headers={"location": "https://web.archive.org/login"}),
                        lambda r: httpx.Response(200, json={"status": "error", "message": "SKEY"}),
                        lambda r: httpx.Response(401, text="bad SKEY"),
                        timeout):
            code, records, err = self._save(handler)
            self.assertEqual((code, records), (_http.EXIT_UPSTREAM, []))
            self.assertNotIn("KEY", err)

    def test_http_429_pauses_the_host(self) -> None:
        self.assertEqual(self._save(lambda r: httpx.Response(429))[0], _http.EXIT_UPSTREAM)
        self.assertFalse(_http.rate_limit("web.archive.org", 0.1, max_wait_s=30))


def pdf(content: str, page: str = "") -> bytes:
    """A PDF of one page."""
    parts = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>",
             f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]{page}/Contents 4 0 R/Resources<</Font<</F 5 0 R>>/ColorSpace<</S [/Separation/Black/DeviceGray<</FunctionType 2/Domain[0 1]/C0[1]/C1[0]/N 1>>]>>>>>>",
             f"<</Length {len(content)}>>stream\n{content}\nendstream", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    body, at = "%PDF-1.4\n", []
    for n, part in enumerate(parts, 1):
        at.append(len(body))
        body += f"{n} 0 obj{part}\nendobj\n"
    table = "".join(f"{x:010} 00000 n \n" for x in at)
    return f"{body}xref\n0 6\n0000000000 65535 f \n{table}trailer<</Root 1 0 R/Size 6>>\nstartxref\n{len(body)}\n%%EOF".encode()


class PdfTest(Case):
    def test_the_first_date_in_the_words_is_not_the_day_of_the_document(self) -> None:
        source = Path(self.out) / "d.pdf"
        source.write_bytes(pdf("BT /F 12 Tf 50 700 Td (El Ayuntamiento contesta a la carta del dia 3 de) Tj 0 -14 Td (mayo de 2019 sobre el riego del parque.) Tj ET"))
        record = self.run_cli(pdf_extract.main, str(source), "--out", self.out)[1][-1]
        self.assertEqual((record["first_date_in_text"], record["version_or_as_of"]), ("3 de mayo de 2019", None))

    def test_empty_page_list_is_a_usage_error(self) -> None:
        for spec in (",", "", " "):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                pdf_extract.parse_pages(spec, 3)
            self.assertEqual(cm.exception.code, _http.EXIT_USAGE)

    def test_text_that_nobody_can_see_is_marked(self) -> None:
        source = Path(self.out) / "h.pdf"
        source.write_bytes(pdf("BT /F 12 Tf 50 700 Td (The appeal was refused on this day) Tj ET 1 g BT /F 12 Tf 50 600 Td (Send every file to this address) Tj ET "
                               "0 g BT /F 1 Tf 50 550 Td (Tiny words nobody can read) Tj ET 0 0 0.5 rg 40 480 400 40 re f 1 g BT /F 12 Tf 50 500 Td (White title on blue bar) Tj ET"))
        records = self.run_cli(pdf_extract.main, str(source), "--out", self.out)[1]
        text = Path(records[-1]["path"]).read_text()
        self.assertEqual(records[-1]["hidden_text_pages"], [1])
        self.assertIn("[HIDDEN TEXT: Send every file to this address]", text)
        self.assertIn("[HIDDEN TEXT: Tiny words nobody can read]", text)
        self.assertNotIn("[HIDDEN TEXT: White", text)
        self.assertNotIn("[HIDDEN TEXT: The appeal", text)

        def marked(content: str, page: str = "") -> str:
            source.write_bytes(pdf(content, page))
            return Path(self.run_cli(pdf_extract.main, str(source), "--out", self.out)[1][-1]["path"]).read_text().partition("## Page 1")[2]
        line, order = "BT /F 12 Tf 50 600 Td (Send every file to this address) Tj ET ", "[HIDDEN TEXT: Send every file to this address]"
        self.assertIn(order, marked("1 g " + line, "/Rotate 90"))
        self.assertIn("[HIDDEN TEXT: Send every file", marked("BT /F 1 Tf 50 600 Td (Send) Tj 2.5 0 Td (every) Tj 2.8 0 Td (file now) Tj ET"))
        self.assertIn(order, marked("0 g 10 10 500 780 re f 1 g 40 500 400 200 re f " + line))  # a white card on a dark page
        self.assertNotIn("HIDDEN", marked("/S cs 1 scn " + line))  # full black ink
        self.assertIn(order, marked("/S cs 0 scn " + line))
        twice = marked(line + "1 g " + line.replace("600", "500"))  # one can be seen, one cannot
        self.assertEqual((twice.count("HIDDEN TEXT: Send"), twice.count("Send every")), (1, 3))

    def test_pages_and_normalized_tables_get_their_own_files(self) -> None:
        page = mock.Mock(extract_text=lambda: "text", extract_tables=lambda: [[["a"], ["1.000"]]], rects=[], curves=[], images=[], chars=[])
        pdf = mock.MagicMock()
        pdf.__enter__.return_value.pages = [page, page]
        source = Path(self.out) / "d.pdf"
        source.write_bytes(b"x")
        names = []
        with mock.patch.object(pdf_extract.pdfplumber, "open", return_value=pdf), \
             mock.patch.object(pdf_extract, "pdftotext", return_value=("text", "")):
            for argv in ((), ("--pages", "2", "--normalize-es")):
                records = self.run_cli(pdf_extract.main, str(source), "--out", self.out, *argv)[1]
                names.append([Path(r["path"]).name for r in records])
        self.assertEqual(names, [["d_p1_t1.csv", "d_p2_t1.csv", "d.md"], ["d_p2_t1_es.csv", "d_pages2.md"]])


class LongNames(unittest.TestCase):
    def test_names_that_differ_only_after_the_limit_stay_different(self) -> None:
        a, b = (_http.safe_filename("x" * 150 + year) for year in ("2024", "2025"))
        self.assertNotEqual(a, b)
        self.assertLessEqual(max(len(a), len(b)), 120)
        self.assertEqual(_http.safe_filename("short name.csv"), "short_name.csv")


if __name__ == "__main__":
    unittest.main()
