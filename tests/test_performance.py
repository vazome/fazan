"""Offline tests for HTTP pooling, single-flight run_cache, lazy imports, and in-process compare safety."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import httpx

from fazan import _http, kit, law, stored


class PerformanceSafetyTests(unittest.TestCase):
    def test_pooled_client_blocks_cookies_across_redirects_and_concurrent_threads(self) -> None:
        seen_cookies: list[str] = []
        lock = threading.Lock()

        def serve(request: httpx.Request) -> httpx.Response:
            with lock:
                seen_cookies.append(request.headers.get("cookie", ""))
            if request.url.path == "/bounce":
                return httpx.Response(302, headers={"location": "/final", "set-cookie": "sid=redirect_leak; Path=/"})
            return httpx.Response(200, content=b"public-body", headers={"set-cookie": "sid=thread_leak; Path=/", "content-type": "text/plain"})

        # Build the real pooled client via _pool_client() with a mock transport so _NoCookieJar is tested end-to-end offline.
        orig_pool = _http._POOL
        _http._POOL = None

        def _cleanup() -> None:
            if _http._POOL is not None:
                _http._POOL.close()
            _http._POOL = orig_pool

        self.addCleanup(_cleanup)

        with mock.patch.object(_http, "_DEFAULT_MAKE_CLIENT", return_value=httpx.Client(transport=httpx.MockTransport(serve), follow_redirects=True)):
            pool_client = _http._pool_client()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}):
            with ThreadPoolExecutor(6) as pool:
                list(pool.map(lambda i: _http.cached_get(f"https://example.org/{'bounce' if i % 2 == 0 else 'final'}", ttl_s=0), range(12)))
        self.assertEqual(len(seen_cookies), 18)  # 6 bounces + 6 followed redirects + 6 direct /final calls
        self.assertTrue(all(c == "" for c in seen_cookies), seen_cookies)
        self.assertEqual(len(pool_client.cookies), 0)

    def test_run_cache_deduplicates_concurrent_live_fetches_and_clears_on_exit(self) -> None:
        calls = 0
        lock = threading.Lock()

        def serve(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            with lock:
                calls += 1
            time.sleep(0.03)
            return httpx.Response(200, content=b"statute-body", headers={"content-type": "text/plain"})

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}), mock.patch.object(
            _http, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(serve))
        ):
            with _http.run_cache(), ThreadPoolExecutor(4) as pool:
                results = list(pool.map(_http.with_ctx(lambda _: _http.cached_get("https://example.org/act", ttl_s=0)), range(4)))
            self.assertEqual(calls, 1)
            self.assertEqual([r[1] for r in results], [b"statute-body"] * 4)
            _http.cached_get("https://example.org/act", ttl_s=0)
            self.assertEqual(calls, 2)

    def test_run_cache_never_serves_disk_hit_to_ttl_zero_caller(self) -> None:
        version = [b"old-body"]

        def serve(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=version[0], headers={"content-type": "text/plain"})

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}), mock.patch.object(
            _http, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(serve))
        ):
            # Populate disk cache with old-body, then backdate retrieved_at by 10 minutes.
            self.assertEqual(_http.cached_get("https://example.org/doc", ttl_s=3600)[1], b"old-body")
            cache_files = list((Path(tmp) / "fazan" / "http").glob("*.entry"))
            self.assertEqual(len(cache_files), 1)
            head, _, body = cache_files[0].read_bytes().partition(b"\n")
            import json
            meta = json.loads(head)
            meta["retrieved_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 600))
            aged_entry = json.dumps(meta).encode() + b"\n" + body
            cache_files[0].write_bytes(aged_entry)
            version[0] = b"fresh-body"
            with _http.run_cache():
                # Caller 1 (ttl=3600) accepts the 10-minute-old disk hit.
                self.assertEqual(_http.cached_get("https://example.org/doc", ttl_s=3600)[1], b"old-body")
                # Caller 2 (ttl=0) demands a live fetch and must NOT get old-body.
                self.assertEqual(_http.cached_get("https://example.org/doc", ttl_s=0)[1], b"fresh-body")

            # Restore aged disk entry and verify a shorter-TTL (ttl=60) caller also bypasses the 10-minute-old hit in run_cache.
            cache_files[0].write_bytes(aged_entry)
            version[0] = b"shorter-ttl-fresh"
            with _http.run_cache():
                self.assertEqual(_http.cached_get("https://example.org/doc", ttl_s=3600)[1], b"old-body")
                self.assertEqual(_http.cached_get("https://example.org/doc", ttl_s=60)[1], b"shorter-ttl-fresh")

    def test_run_cache_excludes_auth_headers_post_body_and_errors(self) -> None:
        calls = 0

        def serve(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            if request.url.path == "/fail":
                return httpx.Response(404, content=b"missing")
            return httpx.Response(200, content=b"ok")

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}), mock.patch.object(
            _http, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(serve))
        ), _http.run_cache():
            _http.cached_get("https://example.org/auth", body=b"secret=1")
            _http.cached_get("https://example.org/auth", body=b"secret=1")
            _http.cached_get("https://example.org/bearer", headers={"Authorization": "Bearer tok"})
            _http.cached_get("https://example.org/bearer", headers={"Authorization": "Bearer tok"})
            _http.cached_get("https://example.org/fail", ttl_s=0)
            _http.cached_get("https://example.org/fail", ttl_s=0)
            self.assertEqual(calls, 6)

    def test_run_memo_reentrant_does_not_deadlock_and_manifest_survives_unicode_line_separator(self) -> None:
        # Both outside and inside run_cache, nested run_memo calls must complete without deadlock.
        self.assertEqual(_http.run_memo("k", lambda: _http.run_memo("k", lambda: 42)), 42)
        with _http.run_cache():
            self.assertEqual(_http.run_memo("k", lambda: _http.run_memo("k", lambda: 99)), 99)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "sources"
            with _http.capture_call(["law", "boe", "text"]):
                _http.write_artifact(out, "a.md", "body", kind="data", source_url="https://example.org/a", retrieved_at="2026-12-25T00:00:00Z", extra={"note": "line1\u2028line2"})
            manifest = stored.load_manifest(out)
            self.assertEqual(manifest["a.md"]["note"], "line1\u2028line2")
            self.assertEqual(manifest["a.md"]["path"], "sources/a.md")

    def test_kit_import_stays_free_of_heavy_libraries(self) -> None:
        code = "import sys, fazan.kit; bad = [m for m in ('httpx', 'lxml', 'pdfplumber', 'trafilatura') if m in sys.modules]; print(','.join(bad)); raise SystemExit(bool(bad))"
        run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=Path(__file__).resolve().parent.parent)
        self.assertEqual(run.returncode, 0, f"heavy imports leaked on startup: {run.stdout.strip()} {run.stderr.strip()}")

    def test_multi_article_compare_dedups_fetches_and_isolates_malformed_xml_crash(self) -> None:
        meta_ok = {"status": {"code": "200"}, "data": {"identificador": "BOE-A-2020-90001", "titulo": "Ley de prueba", "fecha_publicacion": "20200101", "fecha_vigencia": "20200102", "vigencia_agotada": "N", "estado_consolidacion": {"codigo": "3", "texto": "Finalizado"}, "url_eli": "https://www.boe.es/eli/es/l/2020/01/01/1"}}
        meta_bad = {**meta_ok, "data": {**meta_ok["data"], "identificador": "BOE-A-2020-90002"}}
        index = {"status": {"code": "200"}, "data": [{"id": f"a{n}", "titulo": f"Artículo {n}"} for n in (1, 2, 3)]}
        analisis = {"status": {"code": "200"}, "data": {"referencias": {"posteriores": []}}}
        xml = (
            b"<response><data><texto>"
            + b"".join(
                f'<bloque id="a{n}" tipo="precepto" titulo="Art\xc3\xadculo {n}"><version id_norma="BOE-A-2020-90001" fecha_publicacion="20200101" fecha_vigencia="20200102"><p>Art\xc3\xadculo {n}. Regla de prueba n\xc3\xbamero {n}.</p></version></bloque>'.encode("utf-8")
                for n in (1, 2, 3)
            )
            + b"</texto></data></response>"
        )
        seen: dict[str, int] = {}
        lock = threading.Lock()

        def serve(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            with lock:
                seen[path] = seen.get(path, 0) + 1
            if "90002" in path:
                if path.endswith("/metadatos"):
                    return httpx.Response(200, json=meta_bad)
                if path.endswith("/texto/indice"):
                    return httpx.Response(200, json=index)
                if path.endswith("/analisis"):
                    return httpx.Response(200, json=analisis)
                if path.endswith("/texto"):
                    return httpx.Response(200, content=b"<broken><xml", headers={"content-type": "application/xml"})
            if path.endswith("/metadatos"):
                return httpx.Response(200, json=meta_ok)
            if path.endswith("/texto/indice"):
                return httpx.Response(200, json=index)
            if path.endswith("/analisis"):
                return httpx.Response(200, json=analisis)
            if path.endswith("/texto"):
                return httpx.Response(200, content=xml, headers={"content-type": "application/xml"})
            return httpx.Response(404)

        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp) / "case"
            env = {"XDG_CACHE_HOME": str(Path(tmp) / "cache")}
            with mock.patch.dict(os.environ, env), mock.patch.object(
                _http, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(serve))
            ):
                with mock.patch("sys.argv", ["fazan", "new", str(case), "order=2025-01-01"]), contextlib.redirect_stdout(io.StringIO()):
                    kit.main()
                out2, err2 = io.StringIO(), io.StringIO()
                with mock.patch("sys.argv", ["fazan", "compare", "--case", str(case), "BOE-A-2020-90001", "1", "2", "3", "BOE-A-2020-90002", "1"]), contextlib.redirect_stdout(out2), contextlib.redirect_stderr(err2):
                    with self.assertRaises(SystemExit) as stop:
                        kit.main()
            # Valid act fetched ONCE; malformed XML in 90002 isolated into FAILED without losing 90001's results or its file.
            self.assertEqual(stop.exception.code, _http.EXIT_UPSTREAM)
            self.assertEqual(seen.get("/datosabiertos/api/legislacion-consolidada/id/BOE-A-2020-90001/metadatos"), 1, seen)
            self.assertEqual(seen.get("/datosabiertos/api/legislacion-consolidada/id/BOE-A-2020-90001/texto"), 1, seen)
            self.assertEqual(seen.get("/datosabiertos/api/legislacion-consolidada/id/BOE-A-2020-90001/analisis"), 1, seen)
            self.assertIn("FAILED:", out2.getvalue())
            self.assertIn("Cite: [Article 1](sources/BOE-A-2020-90001_applicable_", out2.getvalue())
            self.assertEqual(len(list((case / "compared").glob("BOE-A-2020-90001_1-2-3_BOE-A-2020-90002_1_2025-01-01_*.txt"))), 1)
            manifest = stored.load_manifest(case / "sources")
            self.assertEqual(len(manifest), 3)
            for rec in manifest.values():
                self.assertTrue(rec["path"].startswith("sources/"), rec["path"])
                self.assertNotIn("--out", rec["command"])

            # A wrong argument is an error for the caller, and nothing of it reaches the screen.
            with contextlib.redirect_stderr(io.StringIO()) as screen:
                bad_run = law.run(["boe", "applicable", "--unknown-flag"])
            self.assertEqual((bad_run.code, screen.getvalue()), (_http.EXIT_USAGE, ""))
            self.assertIn("required", bad_run.error)


if __name__ == "__main__":
    unittest.main()
