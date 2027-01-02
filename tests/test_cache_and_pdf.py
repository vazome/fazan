"""Cache honesty in fazan/_http.py and usage errors in fazan/pdf_extract.py."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import httpx

from fazan import _http, archive, pdf_extract, recheck, stats


class CacheTest(unittest.TestCase):
    def test_recheck_reads_utf8_from_the_child_regardless_of_the_system_encoding(self) -> None:
        run = subprocess.run
        words = "Artículo — 法"
        script = f"import sys; sys.stdout.buffer.write({json.dumps({'title': words}, ensure_ascii=False).encode()!r})"
        with mock.patch.object(subprocess, "_text_encoding", return_value="cp1252"), \
             mock.patch.object(recheck.subprocess, "run", side_effect=lambda _, **how: run([sys.executable, "-c", script], **how)):
            self.assertEqual(recheck._fetch_again(["law", "boe", "text"], ".").records, [{"title": words}])

    def test_cache_hit_keeps_the_original_retrieval_time(self) -> None:
        client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"x")))
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}), \
             mock.patch.object(_http, "make_client", return_value=client):
            with mock.patch.object(_http, "now_iso", return_value="2023-11-14T22:13:20Z"):
                _http.cached_get("https://example.org/a", ttl_s=10**9)
            next(Path(tmp).rglob("http/*.entry")).touch()
            _, body, headers, _ = _http.cached_get("https://example.org/a", ttl_s=10**9)
        self.assertEqual((body, headers[_http.RETRIEVED_AT]), (b"x", "2023-11-14T22:13:20Z"))

    def test_damaged_or_wrong_cache_entries_are_fetched_again(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self._get(tmp, httpx.Response(200, content=b"good"))
            entry = next(Path(tmp).rglob("http/*.entry"))
            for damaged in (entry.read_bytes() + b"x", b"not json", b"", b"{}\nbody"):
                entry.write_bytes(damaged)
                self.assertEqual(self._get(tmp, httpx.Response(200, content=b"new"))[1], b"new")

    def test_parallel_writers_never_mix_two_answers(self) -> None:
        script = (
            "import sys, time, httpx\n"
            "from fazan import _http\n"
            "me = sys.argv[1]\n"
            "_http.make_client = lambda **k: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=me.encode(), headers={'x-me': me})))\n"
            "_http.rate_limit = lambda *a, **k: True\n"
            "for i in range(300):\n"
            "    _, body, headers, _ = _http.cached_get('https://example.org/a', ttl_s=60 if i % 2 else 1)\n"
            "    assert body.decode() == headers['x-me'], (body, headers)\n"
            "    for f in (_http.cache_dir() / 'http').glob('*.entry'):\n"
            "        for attempt in range(100):\n"
            "            try: f.unlink(missing_ok=True); break\n"
            "            except PermissionError as exc:\n"
            "                if getattr(exc, 'winerror', None) not in (5, 32) or attempt == 99: raise\n"
            "                time.sleep(0.01)\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "XDG_CACHE_HOME": tmp}
            runs = [subprocess.Popen([sys.executable, "-c", script, me], env=env, cwd=_http.repo_root(), stderr=subprocess.PIPE) for me in "AB"]
            for run in runs:
                _, err = run.communicate(timeout=60)
                self.assertEqual(run.returncode, 0, err.decode())

    def test_block_page_words_inside_real_json_are_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            body = b'{"text": "verify you are human"}'
            self.assertEqual(self._get(tmp, httpx.Response(200, content=body), headers={"Accept": "application/json"})[1], body)

    def _get(self, tmp: str, response: httpx.Response, url: str = "https://example.org/a", **kwargs) -> tuple:
        client = httpx.Client(transport=httpx.MockTransport(lambda r: response))
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}), mock.patch.object(_http, "make_client", return_value=client), \
             contextlib.redirect_stderr(io.StringIO()):
            return _http.cached_get(url, ttl_s=60, **kwargs)

    def test_block_pages_are_rejected_and_not_cached(self) -> None:
        for accept, body in (
            ("application/json", b"<html>maintenance</html>"),
            ("application/pdf;type=pdfa1a", b"<html>no</html>"),
            ("text/html", b"<html><title>Just a moment...</title>"),
        ):
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(SystemExit) as cm:
                    self._get(tmp, httpx.Response(200, content=body), headers={"Accept": accept})
                self.assertEqual(cm.exception.code, _http.EXIT_UPSTREAM)
                self.assertEqual(list(Path(tmp).rglob("http/*")), [])

    def test_a_body_refused_by_the_caller_is_neither_returned_nor_kept_in_the_cache(self) -> None:
        def check(body: bytes, headers: dict) -> str | None:
            return None if b"right" in body and headers["content-type"] == "text/html" else "the wrong document"

        kw = {"headers": {"Accept": "text/html"}, "check": check}
        with tempfile.TemporaryDirectory() as tmp:
            for body in (b"<p>wrong</p>", b"<p>right</p>"):
                answer = httpx.Response(200, content=body, headers={"content-type": "text/html"})
                if b"wrong" in body:
                    with self.assertRaises(SystemExit) as cm:
                        self._get(tmp, answer, **kw)
                    self.assertEqual(cm.exception.code, _http.EXIT_UPSTREAM)
                    self.assertEqual(list(Path(tmp).rglob("http/*")), [])
                    self._get(tmp, answer, headers=kw["headers"])  # an older version cached it unchecked
                else:
                    self.assertEqual(self._get(tmp, answer, **kw)[1], body)

    def test_empty_answers_are_not_cached(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self._get(tmp, httpx.Response(200, content=b" \n"))
            self.assertEqual(list(Path(tmp).rglob("http/*")), [])

    def test_cache_entry_from_the_future_is_fetched_again(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(_http, "now_iso", return_value="2999-01-01T00:00:00Z"):
                self._get(tmp, httpx.Response(200, content=b"old"))
            self.assertEqual(self._get(tmp, httpx.Response(200, content=b"new"))[1], b"new")

    def test_impossible_waits_are_dropped_or_capped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}):
            _http._host_lock("example.org").write_text(f"{_http.time.time() + 86400} {_http.time.time() + 86400}")
            self.assertTrue(_http.rate_limit("example.org", 0.1, max_wait_s=0))  # the clock was moved back a day
            _http.back_off("example.org", 365 * 86400)
            with _http._host_lock("example.org").open() as fh:
                self.assertAlmostEqual(_http._read_times(fh)[1], _http.time.time() + _http.MAX_PAUSE_S, delta=5)
            with mock.patch.object(_http.time, "sleep", side_effect=InterruptedError) as sleep, \
                 contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(InterruptedError):
                _http.rate_limit("example.org", 0.1)
            self.assertLessEqual(sleep.call_args[0][0], _http.MAX_PAUSE_S)
            self.assertIn("waiting", err.getvalue())
            with self.assertRaises(SystemExit) as cm:  # asked to wait a year: stop now instead of retrying early
                self._get(tmp, httpx.Response(429, headers={"retry-after": str(365 * 86400)}), url="https://other.example/")
            self.assertEqual(cm.exception.code, _http.EXIT_UPSTREAM)

    def test_the_longest_pause_is_kept_when_it_is_read_at_once(self) -> None:
        """It is written with six decimals, and rounded up it was longer than the longest one: then nobody waited."""
        for now in (1798908467.4716055, 1798908467.4716051):
            with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}), mock.patch.object(_http.time, "time", return_value=now):
                _http.back_off("example.org", 365 * 86400)
                with _http._host_lock("example.org").open() as fh:
                    self.assertAlmostEqual(_http._read_times(fh)[1], now + _http.MAX_PAUSE_S, delta=1)

    def test_http_429_pauses_the_host_for_every_process(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}):
            with self.assertRaises(SystemExit):
                self._get(tmp, httpx.Response(429), min_interval_s=0.1, no_wait_429=True)
            self.assertFalse(_http.rate_limit("example.org", 0.1, max_wait_s=30))
            self.assertFalse(_http.rate_limit("example.org", 0, max_wait_s=30))
            self.assertTrue(_http.rate_limit("other.example", 0.1, max_wait_s=30))

    def _busy(self, tmp: str, url: str, **headers: str) -> tuple[list[str], object, str]:
        """The requests sent to a site that answers 503, how the run ended, and what it said."""
        sent: list[str] = []

        def answer(request: httpx.Request) -> httpx.Response:
            sent.append(str(request.url))
            return httpx.Response(503, headers={k.replace("_", "-"): v for k, v in headers.items()})

        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}), mock.patch.object(_http.time, "sleep"), contextlib.redirect_stderr(io.StringIO()) as err, \
             mock.patch.object(_http, "make_client", side_effect=lambda **k: httpx.Client(transport=httpx.MockTransport(answer))):
            try:
                end: object = _http.cached_get(url, ttl_s=60, min_interval_s=0)[0]
            except SystemExit as stop:
                end = f"exit {stop.code}"
        return sent, end, err.getvalue()

    def test_a_site_that_says_when_it_is_back_is_left_alone_until_then(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sent, end, err = self._busy(tmp, "https://example.org/a", retry_after="7200")
            self.assertEqual((len(sent), end), (1, 503))
            self.assertIn("wait 7200s", err)
            sent, end, err = self._busy(tmp, "https://example.org/b")  # another question to the same site, with an interval of 0
            self.assertEqual((sent, end), ([], f"exit {_http.EXIT_UPSTREAM}"))
            self.assertRegex(err, r"come back after \d{4}-\d\d-\d\d \d\d:\d\d:\d\d UTC")
            self.assertEqual(len(self._busy(tmp, "https://other.example/")[0]), 3)
            now = _http.time.time()
            for later, asked in ((7000, 0), (7300, 3)):  # the whole time, also beyond an hour
                with mock.patch.object(_http.time, "time", return_value=now + later):
                    self.assertEqual(len(self._busy(tmp, "https://example.org/c")[0]), asked)

    def test_a_busy_site_that_names_no_time_or_a_short_one_is_asked_again(self) -> None:
        for headers in ({}, {"retry_after": "0"}, {"retry_after": "soon"}, {"retry_after": "0.5"}):
            with tempfile.TemporaryDirectory() as tmp:
                self.assertEqual([len(self._busy(tmp, f"https://example.org/{i}", **headers)[0]) for i in "ab"], [3, 3], headers)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}):
            _http.back_off("example.org", 10)
            self.assertFalse(_http.rate_limit("example.org", 0, max_wait_s=5))  # waited for, no end of the run

    def test_a_wait_of_a_minute_is_sat_out(self) -> None:
        """HUDOC answers 502 and asks for 60 seconds. An agent that was sent away tried eight other commands instead."""
        now = [1_800_000_000.0]
        starts: list[float] = []

        def answer(request: httpx.Request) -> httpx.Response:
            starts.append(now[0])
            return httpx.Response(502, headers={"retry-after": "60"}) if len(starts) == 1 else httpx.Response(200, content=b"report")

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}), contextlib.redirect_stderr(io.StringIO()), \
             mock.patch.object(_http.time, "time", side_effect=lambda: now[0]), mock.patch.object(_http.time, "sleep", side_effect=lambda s: now.__setitem__(0, now[0] + s)), \
             mock.patch.object(_http, "make_client", side_effect=lambda **k: httpx.Client(transport=httpx.MockTransport(answer))):
            self.assertEqual(_http.cached_get("https://example.org/a")[1], b"report")
        self.assertEqual(len(starts), 2)
        self.assertGreaterEqual(starts[1] - starts[0], 60)

    def test_a_429_with_a_very_long_wait_is_kept_whole(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}):
            with self.assertRaises(SystemExit):
                self._get(tmp, httpx.Response(429, headers={"retry-after": "7200"}))
            with _http._host_lock("example.org").open() as fh:
                self.assertAlmostEqual(_http._read_times(fh)[2], _http.time.time() + 7200, delta=5)

    def test_a_busy_robots_txt_does_not_close_the_site(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self._busy(tmp, "https://example.org/robots.txt", retry_after="7200")
            self.assertGreater(len(self._busy(tmp, "https://example.org/a")[0]), 0)

    def test_several_processes_that_miss_the_same_document_send_one_request(self) -> None:
        script = (
            "import os, sys, time, httpx\n"
            "from fazan import _http\n"
            "def answer(r):\n"
            "    open(sys.argv[1] + str(os.getpid()), 'x').close()\n"
            "    time.sleep(0.5)\n"
            "    return httpx.Response(200, content=b'law')\n"
            "_http.make_client = lambda **k: httpx.Client(transport=httpx.MockTransport(answer))\n"
            "sys.stdout.reconfigure(newline='\\n')\n"
            "print('ready', flush=True); sys.stdin.readline()\n"
            "assert _http.cached_get('https://example.org/a', ttl_s=int(sys.argv[2]))[1] == b'law'\n"
        )
        for ttl, requests in ((60, 1), (0, 4)):  # 0: each asks for the live text and gets its own
            with tempfile.TemporaryDirectory() as tmp:
                sent = Path(tmp) / "sent"
                runs = [subprocess.Popen([sys.executable, "-c", script, str(sent), str(ttl)], env={**os.environ, "XDG_CACHE_HOME": tmp}, cwd=_http.repo_root(),
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(4)]
                for run in runs:
                    self.assertEqual(run.stdout.readline(), b"ready\n")
                for run in runs:
                    run.stdin.write(b"\n")
                    run.stdin.flush()
                for run in runs:
                    _, err = run.communicate(timeout=60)
                    self.assertEqual(run.returncode, 0, err.decode())
                self.assertEqual(len(list(Path(tmp).glob("sent*"))), requests)  # on Windows, two that add to one file at once can lose a letter
                turns = list(Path(tmp).rglob("*.turn"))
                self.assertEqual(len(turns), int(os.name == "nt" and ttl > 0))
                for turn in turns:
                    with turn.open("a+b") as fh:
                        _http.lock(fh.fileno(), wait=False)

    def test_waiting_for_the_same_document_has_an_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}), mock.patch.object(_http, "TURN_S", 0.2):
            held = _http._take_turn("k", "example.org", "tool")
            self.assertIsNone(_http._take_turn("k", "example.org", "tool"))
            _http._end_turn(held)
            again = _http._take_turn("k", "example.org", "tool")
            self.assertIsNotNone(again)
            _http._end_turn(again)

    def test_waiting_for_a_slot_does_not_hold_the_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}):
            _http.rate_limit("example.org", 100)

            def sleep(_: float) -> None:
                self.assertFalse(_http.rate_limit("example.org", 1, max_wait_s=30))  # would deadlock before

            with mock.patch.object(_http.time, "sleep", side_effect=sleep):
                self.assertTrue(_http.rate_limit("example.org", 1))

    def test_retry_after_accepts_seconds_and_http_dates(self) -> None:
        self.assertEqual(_http._retry_after_s("120"), 120.0)
        self.assertGreater(_http._retry_after_s("Fri, 01 Jan 2999 00:00:00 GMT"), 10**9)
        for value in (None, "", "soon", "Fri, 01 Jan 1999 00:00:00 GMT"):
            self.assertEqual(_http._retry_after_s(value), 0.0)


class SecureRedirects(unittest.TestCase):
    def opened(self, first: str, then: str) -> list[str]:
        seen: list[str] = []

        def serve(request: httpx.Request) -> httpx.Response:
            seen.append(str(request.url))
            return httpx.Response(303, headers={"Location": then}) if len(seen) == 1 else httpx.Response(200, text="law")

        with _http.make_client() as client:
            client._transport = httpx.MockTransport(serve)
            client.get(first)
        return seen

    def test_the_eu_office_is_not_followed_to_an_address_without_encryption(self) -> None:
        """It sends an HTTPS request on to http://, where anybody on the way could change the words of the law."""
        celex, doc = "publications.europa.eu/resource/celex/32019L0771", "publications.europa.eu/resource/cellar/x/DOC_1"
        self.assertEqual(self.opened(f"https://{celex}", f"http://{doc}"), [f"https://{celex}", f"https://{doc}"])
        self.assertEqual(self.opened(f"https://{celex}", "http://old.example/x")[1], "http://old.example/x")  # another site may have nothing else


class WaybackLabelTest(unittest.TestCase):
    def _fetch(self, url: str, served: str, status: int = 200, body: bytes = b"<p>x</p>") -> dict:
        answer = (status, body, {_http.RETRIEVED_AT: "2026-01-01T00:00:00Z"}, served)
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(archive, "cached_get", return_value=answer), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            archive.cmd_fetch(argparse.Namespace(url=url, timestamp="2020", no_wait=True, extract_text=False, out=tmp))
        return json.loads(out.getvalue())

    def test_redirected_capture_cites_the_page_served(self) -> None:
        base = "https://web.archive.org/web/20201230235255id_/https://example.org"
        new = self._fetch("https://example.org/old", f"{base}/new")
        self.assertTrue(new["citation_url"].endswith("/https://example.org/new"))
        self.assertEqual((new["requested_url"], new["served_url"]), ("https://example.org/old", "https://example.org/new"))
        self.assertNotEqual(new["path"].rsplit("/")[-1], self._fetch("https://example.org/b", f"{base}/b")["path"].rsplit("/")[-1])

    def test_foreign_hosts_and_server_errors_are_upstream_failures(self) -> None:
        for served, status, body in (("https://evil.example/web/20201230235255id_/https://example.org/", 200, b"x"),
                                     ("https://web.archive.org/web/2id_/https://example.org/", 503, b"")):
            with self.assertRaises(SystemExit) as cm:
                self._fetch("https://example.org/", served, status, body)
            self.assertEqual(cm.exception.code, _http.EXIT_UPSTREAM)

    def test_record_names_the_capture_really_served(self) -> None:
        url = "https://example.org/"
        rec = self._fetch(url, f"https://web.archive.org/web/20201230235255id_/{url}")
        self.assertEqual((rec["version_or_as_of"], rec["requested_timestamp"]), ("20201230235255", "2020"))
        self.assertIn("/web/20201230235255/", rec["citation_url"])


class UnhcrPagesTest(unittest.TestCase):
    def _run(self, pages: list[list[dict]], max_pages: int = 20) -> tuple[dict, str]:
        def fake_get(url: str, **kw):
            n = kw["params"]["page"]
            body = json.dumps({"items": pages[n - 1], "maxPages": len(pages)}).encode()
            return 200, body, {_http.RETRIEVED_AT: f"2026-01-0{n}T00:00:00Z"}, f"https://example.org/?page={n}"

        out = io.StringIO()
        ns = argparse.Namespace(what="population", coa=None, coo=None, frm=None, to=None, max_pages=max_pages)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(stats, "_unhcr_country_map", return_value=({}, {})), \
             mock.patch.object(stats, "cached_get", side_effect=fake_get), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            ns.out = tmp
            stats.cmd_unhcr(ns)
            rec = json.loads(out.getvalue())
            return rec, Path(rec["path"]).read_text(encoding="utf-8")

    def test_all_pages_and_columns_are_kept_and_gaps_are_reported(self) -> None:
        rec, text = self._run([[{"year": 1}], [{"year": 2, "late": 7}]])
        self.assertEqual((rec["complete"], rec["rows"], len(rec["page_urls"])), (True, 2, 2))
        self.assertIn("year,late", text)
        self.assertFalse(self._run([[{"year": 1}], [{"year": 2}]], max_pages=1)[0]["complete"])
        with self.assertRaises(SystemExit) as cm:
            self._run([[{"year": 1}], [], [{"year": 3}]])
        self.assertEqual(cm.exception.code, _http.EXIT_UPSTREAM)


class ReadingOrderTest(unittest.TestCase):
    def test_soft_hyphens_are_joined_but_real_hyphens_stay(self) -> None:
        self.assertEqual(pdf_extract.join_soft_hyphens("res\u00ad\npetan el sub-\ncapítulo"), "respetan el sub-\ncapítulo")

    def test_agreement_drops_when_columns_are_interleaved(self) -> None:
        left, right = [f"l{i}" for i in range(40)], [f"r{i}" for i in range(40)]
        mixed = [w for i in range(0, 40, 4) for w in left[i : i + 4] + right[i : i + 4]]
        good = " ".join(left + right)
        self.assertEqual(pdf_extract._order_agreement(good, good), 1.0)
        self.assertLess(pdf_extract._order_agreement(good, " ".join(mixed)), 0.8)


class PdfErrorsTest(unittest.TestCase):
    def _exit_code(self, *argv: str) -> int:
        with mock.patch("sys.argv", ["pdf-extract", *argv]), contextlib.redirect_stderr(io.StringIO()), \
             self.assertRaises(SystemExit) as cm:
            pdf_extract.main()
        return cm.exception.code

    def test_corrupt_pdf_and_bad_pages_are_usage_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.pdf"
            bad.write_bytes(b"not a pdf")
            self.assertEqual(self._exit_code(str(bad), "--out", tmp), _http.EXIT_USAGE)
        for spec in ("abc", "1-", "-3", "1-2-3"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                pdf_extract.parse_pages(spec, 9)
            self.assertEqual(cm.exception.code, _http.EXIT_USAGE)
        self.assertEqual(pdf_extract.parse_pages("1-3, 5", 9), [1, 2, 3, 5])


if __name__ == "__main__":
    unittest.main()
