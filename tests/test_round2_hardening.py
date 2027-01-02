"""Negative regression tests for every verified finding of the second audit."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import httpx

from fazan import _http, applicable, coi, es_sources, eu, eu_applicable, eu_extra, evidence, hudoc, passages, recheck, sources, un_law
from fazan._http import EXIT_UPSTREAM, EXIT_USAGE, MANIFEST

NOW = "2026-12-23T07:00:00Z"


def _write_src(folder: Path, name: str, text: str, extra: dict) -> Path:
    p = folder / name
    p.write_text(text, encoding="utf-8")
    raw = p.read_bytes()
    rec = {
        "file": name,
        "path": str(p),
        "source_url": extra.get("source_url", f"https://www.boe.es/{name}"),
        "citation_url": extra.get("citation_url", f"https://www.boe.es/{name}"),
        "retrieved_at": NOW,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
        "command": extra.get("command", ["law", "boe", "text", "BOE-A-2000-1"]),
        **extra,
    }
    with (folder / MANIFEST).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")
    return p


class TestEvidenceRound2Hardening(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.src = self.base / "sources"
        self.src.mkdir()
        self.new_body = "### Artículo 5 [vigente desde 20240101]\n\nThe period to file is 30 days for all applicants."
        self.new_file = _write_src(
            self.src,
            "BOE-A-2000-1_art5.md",
            f"# Act\n\n---\n\n{self.new_body}\n",
            {"id": "BOE-A-2000-1", "act_status": "in_force", "version_or_as_of": "20261223"},
        )
        self.app_body = (
            "## Wording on 20230501 (filed)\n\n"
            "### Artículo 5 [vigente desde 20200101]\n\nThe period to file is 15 days for all applicants.\n\n"
            "## Wording on 20261223 (today)\n\n"
            f"{self.new_body}\n\n"
            f"{passages.RULES}\n\n"
            "## BOE-A-2024-99: Amending Act\n\n"
            "No transitional or entry-into-force provision found in this act.\n"
        )
        self.gap_text = "BOE-A-2025-777 on BOE-A-2000-1: annulled Article 5 in part"
        self.app_file = _write_src(
            self.src,
            "BOE-A-2000-1_applicable_aaaa1111.md",
            f"# Applicable\n\n---\n\n{self.app_body}\n",
            {
                "id": "BOE-A-2000-1",
                "article": "5",
                "version_or_as_of": "applicable", "edition": passages.edition("es"),
                "events": {"filed": "20230501"},
                "act_status": {"filed": "in_force", "today": "in_force"},
                "decision": "choose",
                "rules_found": 0,
                "changing_acts": [{"id": "BOE-A-2024-99", "rules": 0}],
                "gaps": [self.gap_text],
            },
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _verify(self, md: str, events: dict[str, str] | None = None, *, general: bool = False) -> dict:
        ans = self.base / "answer.md"
        ans.write_text(md, encoding="utf-8")
        return evidence.verify(ans, events or {}, general=general)

    def test_fragment_escape_hatches_blocked_on_legislation(self) -> None:
        for frag in ("filed", "filed,annulment", "filed,gap-000000", "filed,corrigendum", "fact", "case", "corrigendum"):
            rep = self._verify(
                f'"The period to file is 30 days for all applicants." [Art. 5](sources/{self.new_file.name}#{frag})',
                {"filed": "20230501"},
            )
            self.assertEqual(rep["result"], "blocked", f"fragment #{frag} bypassed verify")

    def test_altered_numbers_inline_backticks_guillemets_and_heading_blocks_caught(self) -> None:
        for bad_quote in (
            '"0 days"',
            '"3"',
            '"The period to file is 3"',
            '"The period to file is 30 `business` days"',
            '"The period «999» to file is 30 days"',
            '"tres meses"',
        ):
            rep = self._verify(f'{bad_quote} [Art. 5](sources/{self.new_file.name})', general=True)
            self.assertEqual(rep["result"], "blocked", f"altered quote {bad_quote} slipped past verify")
        # Heading without trailing blank line must NOT hide fabricated quotes or broken links
        rep_head = self._verify('## Conclusion\n"TOTAL FABRICATION 999 YEARS" [Missing](sources/does_not_exist.md)', general=True)
        self.assertEqual(rep_head["result"], "blocked")

    def test_separate_corrigendum_and_partial_overlap_blocked(self) -> None:
        act = _write_src(
            self.src,
            "32022R1925_ENG.md",
            "# Reg\n\n---\n\n1. This Regulation shall apply from 1 July 2026. 2. However, Article 10 shall apply earlier.\n",
            {
                "celex": "32022R1925",
                "lang": "ENG",
                "act_status": "in_force",
                "amended": False,
                "corrigenda": [{"celex": "32022R1925R(02)", "date": "2026-05-01", "langs": ["ENG"], "listed_in_text": False}],
            },
        )
        corr = _write_src(
            self.src,
            "32022R1925R_02__ENG.md",
            "# Corr\n\n---\n\nfor: '1. This Regulation shall apply from 1 July 2026', read: '1. This Regulation shall apply from 2 August 2026'.\n",
            {"celex": "32022R1925R(02)", "lang": "ENG", "act_status": "not_applicable"},
        )
        # Citing the corrigendum file must NOT allow quoting the superseded 1 July text from the base act
        rep = self._verify(
            f'"This Regulation shall apply from 1 July 2026. 2. However, Article 10 shall apply earlier." '
            f'[Act](sources/{act.name}) [Corr](sources/{corr.name})',
            general=True,
        )
        self.assertEqual(rep["result"], "blocked")
        # Fake prose #corrigendum on base act must NOT suppress unread corrigendum
        rep_fake = self._verify(
            f'"However, Article 10 shall apply earlier." [Act](sources/{act.name}) [32022R1925R(02)](sources/{act.name}#corrigendum)',
            general=True,
        )
        self.assertEqual(rep_fake["result"], "blocked")

    def test_partial_generated_diagnostic_and_unrelated_gap_and_short_annulment_blocked(self) -> None:
        # Partial diagnostic sentence must not satisfy #rule
        rep_diag = self._verify(
            f'"No transitional or entry-into-force provision" [Rule](sources/{self.app_file.name}#rule)',
            {"filed": "20230501"},
        )
        self.assertEqual(rep_diag["result"], "blocked")
        # Placing a real gap ID on an UNRELATED source must not clear the gap on app_file
        gid = applicable.gap_id(self.gap_text)
        rep_gap = self._verify(
            f'"The period to file is 30 days for all applicants." [Art](sources/{self.new_file.name}#{gid})',
            {"filed": "20230501"},
        )
        self.assertEqual(rep_gap["result"], "blocked")
        # Short 4-char year "2023" must not satisfy #annulment
        ann = _write_src(
            self.src,
            "BOE-A-2024-1_ann.md",
            f"# Act\n\n---\n\n### Artículo 10 [vigente desde 20240101; {passages.ANNULLED}]\n\n"
            f"The agency may not hold seasonal permits.\n\n"
            f"{passages.BOE_NOTE}Declarado nulo parcialmente por Sentencia del TS BOE-A-2026-19632 de 2023.\n",
            {"id": "BOE-A-2024-1", "act_status": "in_force", "version_or_as_of": "20261223"},
        )
        rep_ann = self._verify(
            f'"The agency may not hold seasonal permits." [Art 10](sources/{ann.name}) "2023" [Note](sources/{ann.name}#annulment)',
            general=True,
        )
        self.assertEqual(rep_ann["result"], "blocked")
        # Unquoted citation to ANNULLED IN PART or REMOVED article must also be blocked
        rep_unq = self._verify(f"See [Art 10](sources/{ann.name}) for the prohibition.", general=True)
        self.assertEqual(rep_unq["result"], "blocked")

    def test_recheck_rejects_blocked_report_replaced_dep_and_detects_annulment_and_crlf(self) -> None:
        ans = self.base / "answer.md"
        # 1. Blocked verify -> recheck must exit EXIT_BLOCKED, not 0
        ans.write_text(f'"Invented 90 days wording here." [Art](sources/{self.new_file.name})\n', encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as stop:
            evidence.cmd_verify(argparse.Namespace(answer=str(ans), event=None, general=True))
        self.assertEqual(stop.exception.code, evidence.EXIT_BLOCKED)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop_r:
            evidence.cmd_recheck(argparse.Namespace(target=str(ans)))
        self.assertEqual(stop_r.exception.code, evidence.EXIT_BLOCKED)

        # 2. CRLF answer passes verify and immediate recheck (no hash mismatch)
        ans.write_bytes(f'"The period to file is 30 days for all applicants." [Art](sources/{self.new_file.name})\r\n'.encode("utf-8"))
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as stop_ok:
            evidence.cmd_verify(argparse.Namespace(answer=str(ans), event=None, general=True))
        self.assertEqual(stop_ok.exception.code, 0)

        # 3. Replacing source file + manifest after verify must be caught as changed by recheck
        _write_src(
            self.src,
            self.new_file.name,
            f"# Act\n\n---\n\n{self.new_body} EXCEPT IN WINTER.\n",
            {"id": "BOE-A-2000-1", "act_status": "in_force", "version_or_as_of": "20261223", "official": False},
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as stop_dep:
            evidence.cmd_recheck(argparse.Namespace(target=str(ans)))
        self.assertEqual(stop_dep.exception.code, evidence.EXIT_BLOCKED)
        self.assertEqual(json.loads(out.getvalue().strip())["state"], "changed")

        # 4. Newly added ANNULLED IN PART heading during recheck returns changed (not text_changed_elsewhere)
        fresh = self.base / "fresh"
        fresh.mkdir()
        ann_new = fresh / self.new_file.name
        ann_new.write_text(
            f"# Act\n\n---\n\n### Artículo 5 [vigente desde 20240101; {passages.ANNULLED}]\n\nThe period to file is 30 days for all applicants.\n",
            encoding="utf-8",
        )
        rec = {"file": self.new_file.name, "id": "BOE-A-2000-1", "act_status": "in_force", "citation_url": "https://www.boe.es/x", "retrieved_at": NOW, "command": ["law", "boe", "text", "BOE-A-2000-1"]}
        with mock.patch.object(recheck, "_fetch_again", return_value=_http.Call([{**rec, "path": str(ann_new)}])):
            res = recheck._compare(rec, ["The period to file is 30 days for all applicants."], self.new_body, str(fresh))
        self.assertEqual(res["state"], "changed")

    def test_copy_disclosure_ignores_hidden_filename_and_spanish_archivo(self) -> None:
        cp = _write_src(
            self.src,
            "web-archive.md",
            "# Page\n\n---\n\nLa resolución acordó el archivo de actuaciones por falta de pruebas.\n",
            {"via": "web-archive", "official": True},
        )
        rep = self._verify(
            f'Resolución de archivo: "La resolución acordó el archivo de actuaciones por falta de pruebas." [Source](sources/{cp.name})',
            general=True,
        )
        self.assertEqual(rep["result"], "blocked")

    def test_pdf_extract_preserves_dogc_status_and_catches_tampered_pdf(self) -> None:
        pdf = self.src / "DOGC_1.pdf"
        pdf.write_bytes(b"%PDF-1.4 original bytes")
        sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
        with (self.src / MANIFEST).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "file": pdf.name, "path": str(pdf), "sha256": sha, "source_url": "https://portaldogc.gencat.cat/x.pdf",
                "citation_url": "https://portaljuridic.gencat.cat/x", "retrieved_at": NOW, "bytes": len(pdf.read_bytes()),
                "dogc": "9574", "act_status": "unknown", "identity": "unconfirmed",
            }) + "\n")
        md = _write_src(
            self.src,
            "DOGC_1.md",
            "# DOGC\n\n---\n\nArtículo 1. Objeto de la ley de medidas en materia de consumo.\n",
            {"source_url": f"file://{pdf}", "source_sha256": sha, "derived_from": pdf.name},
        )
        # Inheriting DOGC act_status=unknown blocks dated citation
        rep = self._verify(f'"Artículo 1. Objeto de la ley de medidas en materia de consumo." [DOGC](sources/{md.name}#filed)', {"filed": "19990101"})
        self.assertEqual(rep["result"], "blocked")
        # Tampering the underlying PDF on disk must block even --general
        pdf.write_bytes(b"%PDF-1.4 TAMPERED BYTES")
        rep_tamp = self._verify(f'"Artículo 1. Objeto de la ley de medidas en materia de consumo." [DOGC](sources/{md.name})', general=True)
        self.assertEqual(rep_tamp["result"], "blocked")


class TestAdaptersRound2Hardening(unittest.TestCase):
    def test_http_parallel_threads_do_not_collide_on_tmp_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            def worker(i: int) -> None:
                for j in range(25):
                    _http.write_artifact(tmp, "shared.md", f"content {i}-{j}", kind="page", source_url="https://example.org", retrieved_at=NOW)

            with contextlib.redirect_stdout(io.StringIO()), ThreadPoolExecutor(6) as pool:
                list(pool.map(worker, range(6)))

    def test_cached_post_json_rejects_none_payload(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            _http.cached_post_json("https://example.org/api", None)
        self.assertEqual(stop.exception.code, EXIT_USAGE)

    def test_coi_blocks_external_attachment_host(self) -> None:
        page = (
            '<html><head><meta name="dc.identifier" content="999"><meta name="dc.title" content="Test"></head>'
            '<body><div class="document-content">'
            '<a href="https://evil.example/file/local/999/evil.pdf">PDF</a>'
            '</div></body></html>'
        ).encode()
        seen: list[str] = []

        def serve(req: httpx.Request) -> httpx.Response:
            seen.append(str(req.url))
            return httpx.Response(200, content=page, headers={"content-type": "text/html"})

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": f"{tmp}/c"}), \
             mock.patch.object(_http, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(serve))), \
             mock.patch.object(_http, "rate_limit", return_value=True), \
             contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            coi.cmd_ecoi_text(argparse.Namespace(id="999", out=f"{tmp}/out"))
        self.assertTrue(all("evil.example" not in u for u in seen))

    def test_dogc_rejects_external_hostname_in_pdf_url(self) -> None:
        row = {"n_mero_de_control": "1", "url_es_formato_pdf": {"url": "https://evil.example/eli/es-ct/l/2025/1/dof/spa/rdf"}}
        self.assertIsNone(es_sources._dogc_pdf(row, "spa", required=False))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            es_sources._dogc_pdf(row, "spa", required=True)
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)

    def test_tc_ignores_body_ecli_citation_of_another_ruling(self) -> None:
        html = (
            '<html><body>'
            '<li id="resolucion-identifier"><h2>Pleno. AUTO 5/1981 bis</h2></li>'
            '<div id="complete_resolucion"><p>Véase lo resuelto en ECLI:ES:TC:1980:99 sobre admisión.</p></div>'
            '</body></html>'
        ).encode()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": f"{tmp}/c"}), \
             mock.patch.object(_http, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=html, headers={"content-type": "text/html"})))), \
             mock.patch.object(_http, "rate_limit", return_value=True), \
             mock.patch.object(sources, "_robots_allow", return_value=True), \
             contextlib.redirect_stdout(out := io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            es_sources.cmd_tc_text(argparse.Namespace(id="12345", out=f"{tmp}/out"))
        rec = json.loads(out.getvalue().strip())
        self.assertNotEqual(rec["id"], "STC 99/1980")
        self.assertEqual(rec["identity"], "unconfirmed")

    def test_eu_and_hudoc_reject_sparql_and_lucene_injection(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop1:
            eu.cmd_eu_search(argparse.Namespace(query="tax", author=None, lang="ENG> . ?x ?y ?z #", sector="3", limit=5))
        self.assertEqual(stop1.exception.code, EXIT_USAGE)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop2:
            hudoc.cmd_hudoc_search(argparse.Namespace(query="tax", lang="ENG", respondent='ESP" OR "1', limit=5, site=None))
        self.assertEqual(stop2.exception.code, EXIT_USAGE)

    def test_sources_get_blocks_redirect_to_person_only_and_avoids_filename_collision(self) -> None:
        def serve_redir(req: httpx.Request) -> httpx.Response:
            if "open.example" in str(req.url):
                return httpx.Response(302, headers={"location": "https://www.poderjudicial.es/search/indexAN.jsp"})
            return httpx.Response(200, content=b"<html><body><p>" + b"judgment text " * 30 + b"</p></body></html>", headers={"content-type": "text/html"})

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": f"{tmp}/c"}), \
             mock.patch.object(_http, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(serve_redir), follow_redirects=True)), \
             mock.patch.object(_http, "rate_limit", return_value=True), \
             mock.patch.object(sources, "_robots_allow", return_value=True), \
             contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            sources._get_direct(argparse.Namespace(url="https://open.example/doc", out=f"{tmp}/out", expect=None, lang="ENG"), "https://open.example/doc", None, False)
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)

        # Distinct paths /a/b and /a_b must not collide
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out := io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            sources._store(argparse.Namespace(expect=None, out=tmp), "https://www.boe.es/a/b", None, b"first", "text/plain", "https://www.boe.es/a/b", NOW, {})
            sources._store(argparse.Namespace(expect=None, out=tmp), "https://www.boe.es/a_b", None, b"second", "text/plain", "https://www.boe.es/a_b", NOW, {})
        paths = [json.loads(ln)["path"] for ln in out.getvalue().splitlines()]
        self.assertEqual(len(set(paths)), 2)

    def test_applicable_eu_rules_flags_obsolete_fallback(self) -> None:
        versions = [
            {"cons_celex": "02020R0001-20260101", "date": "2026-01-01"},
            {"cons_celex": "02020R0001-20240101", "date": "2024-01-01"},
            {"cons_celex": "02020R0001-20220101", "date": "2022-01-01"},
        ]

        def fake_text(celex: str, *_args) -> str | None:
            if celex == "02020R0001-20260101":
                return "Article 1\nEntry into force\nNew 2026 wording.\n"
            if celex == "02020R0001-20240101":
                return None  # unavailable governing consolidation!
            if celex == "02020R0001-20220101":
                return "Article 1\nEntry into force\nOld 2022 wording.\n"
            return None

        with mock.patch.object(eu, "_eu_consolidated_versions", return_value=versions), \
             mock.patch.object(eu, "_eu_corrigenda", return_value=[]), \
             mock.patch.object(eu, "_eu_text", side_effect=fake_text):
            keep, gaps, _ = eu_applicable._eu_rules("32020R0001", "ENG", days=["20250501"])
        self.assertTrue(any("02020R0001-20240101" in g for g in gaps))
        self.assertFalse(any("as of 2025-05-01" in k for k in keep))

    def test_infringements_rejects_mismatched_decision_dates_with_same_count(self) -> None:
        case = {"infringementNumber": "INFR(2020)2221", "memberState": "Denmark", "title": "Test", "decisions": [{"decisionDate": "02/07/2020", "decisionType": "A"}, {"decisionDate": "01/05/2023", "decisionType": "B"}]}
        bad_decs = [{"infringementNumber": "INFR(2020)2221", "decisionDate": "02/07/2020", "decisionType": "A"}, {"infringementNumber": "INFR(2020)2221", "decisionDate": "02/07/2020", "decisionType": "A"}]
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(eu_extra, "_infr_post", side_effect=[([case], 1, b"{}", {"x-retrieved-at": NOW}, "u1"), (bad_decs, 2, b"{}", {"x-retrieved-at": NOW}, "u2")]), \
             contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            eu_extra.cmd_infr_text(argparse.Namespace(id="INFR(2020)2221", lang="EN", out=tmp))
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)

    def test_un_search_skips_record_without_symbol_and_read_handles_leading_space_pdf(self) -> None:
        self.assertEqual(un_law._read(b"\n  %PDF-1.5 x", {})[0], ".pdf")
        xml = b'<collection><record><datafield tag="245"><subfield code="a">No symbol</subfield></datafield></record><record><datafield tag="191"><subfield code="a">E/C.12/61/D/905/2015</subfield></datafield></record></collection>'
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": f"{tmp}/c"}), \
             mock.patch.object(_http, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=xml)))), \
             mock.patch.object(_http, "rate_limit", return_value=True), \
             contextlib.redirect_stdout(out := io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            un_law.cmd_un_search(argparse.Namespace(query="education", committee="CESCR", state="Spain", limit=5))
        rows = [json.loads(ln) for ln in out.getvalue().splitlines()]
        self.assertEqual([r["id"] for r in rows], ["E/C.12/61/D/905/2015"])


if __name__ == "__main__":
    unittest.main()
