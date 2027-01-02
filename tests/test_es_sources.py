"""Unit tests for fazan/es_sources.py: Constitutional Court, DOGC and AEPD, against fake servers."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock
from urllib.parse import parse_qs

import httpx

from fazan import _http, _law, es_sources, evidence, law, recheck, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_saved_source import as_an_older_edition_wrote_it

DECISION = """<html><head><title>x</title></head><body>
<li id="resolucion-identifier"><h2>SENTENCIA 148/2021, de 14 de julio <span>(BOE núm. 182)</span></h2></li>
<li id="resolucionECLI-identifier"><label class="ecli">ECLI:ES:TC:2021:148</label></li>
<div id="complete_resolucion"><p>El Pleno del Tribunal Constitucional</p><h4>I. Antecedentes</h4>
<p><span>1. </span>Mediante escrito registrado en este tribunal.</p>
<table><tr><td><p>Celda uno</p></td><td>Celda dos</td></tr></table><ul><li><p>Punto</p></li></ul></div>
<div id="ficha-tecnica"><table>
<tr><th>Número y fecha BOE</th><td><a href="http://www.boe.es/boe/dias/2021/07/31/pdfs/BOE-A-2021-13032.pdf">182</a></td></tr>
<tr><th>Fecha de resolución</th><td>14/07/2021</td></tr>
<tr><td>Resumen</td><td>Texto de los editores</td></tr></table></div></body></html>"""
FORM = '<html><body><p>Buscador</p><input name="__RequestVerificationToken" value="tok"/>{}</body></html>'
ACT = {
    "n_mero_de_control": "23303029", "rang_de_norma": "Llei", "n_mero_de_diari": "9574", "vig_ncia_de_la_norma": "Vigent",
    "t_tol_de_la_norma": "Llei 9/2025, de 14 de novembre, de mesures", "t_tol_de_la_norma_es": "Ley 9/2025, de 14 de noviembre, de medidas",
    "data_del_document": "2025-12-29T00:00:00.000", "data_de_publicaci_del_diari": "2025-12-31T00:00:00.000",
    "format_pdf": {"url": "https://portaljuridic.gencat.cat/eli/es-ct/l/2025/11/14/9/dof/cat/pdf"},
    "url_es_formato_pdf": {"url": "https://portaljuridic.gencat.cat/eli/es-ct/l/2025/11/14/9/dof/spa/rdf"},
}
SPANISH_PDF = "https://portaljuridic.gencat.cat/eli/es-ct/l/2025/11/14/9/dof/spa/pdf"


def result_page(first: int, count: int, total: int) -> str:
    rows = "".join(
        f'<li><a class="resolucion-item" href="/HJ/es/Resolucion/Show/{900 + n}">Pleno. SENTENCIA {n}/2020, de 1 de enero</a>'
        "<table><tr><td>Tipo de Proceso</td><td>Recurso de amparo</td></tr></table></li>"
        for n in range(first, first + count)
    )
    found = f"Se han encontrado <b>{total}</b> resultados" if total != 1 else "Se ha encontrado <b>1</b> resultado"
    return f'<html><body><p>{found}</p><ul id="resolution-list">{rows}</ul></body></html>'


class EsCase(unittest.TestCase):
    def run_cli(self, argv: list[str], serve, *, pdf_text: str = "") -> tuple[int, list[dict], str]:
        """(exit code, JSON lines, stderr). Runs the real parser, cache and robots check; the folder is kept in self.out."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "out"
        self.requests: list[httpx.Request] = []

        def answer(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return serve(request)

        if {"text", "rows"} & {*argv}:
            argv = [*argv, "--out", str(self.out)]
        out, err, code = io.StringIO(), io.StringIO(), 0
        with (
            mock.patch.dict(os.environ, {"XDG_CACHE_HOME": f"{tmp.name}/cache"}),
            mock.patch.object(_http, "make_client", side_effect=lambda **k: httpx.Client(transport=httpx.MockTransport(answer), follow_redirects=k.get("follow_redirects", True))),
            mock.patch.object(_http, "rate_limit", return_value=True),
            mock.patch.object(_law.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, pdf_text.encode(), b"")),
            mock.patch("sys.argv", ["law", *argv]),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            try:
                a = law.build_parser().parse_args(argv)
                a.fn(a)
            except SystemExit as exc:
                code = exc.code
        return code, [json.loads(line) for line in out.getvalue().splitlines()], err.getvalue()

    @staticmethod
    def site(pages: dict[str, httpx.Response], robots: str = "User-agent: *\nDisallow:"):
        def serve(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text=robots)
            return pages.get(request.url.path, httpx.Response(404, text="missing"))

        return serve


def html(text: str) -> httpx.Response:
    return httpx.Response(200, content=text.encode(), headers={"content-type": "text/html; charset=utf-8"})


class TestConstitutionalCourt(EsCase):
    SHOW = "/HJ/es/Resolucion/Show/SENTENCIA/2021/148"

    def test_citations_and_eclis(self) -> None:
        for text, ref in (
            ("STC 148/2021", ("STC", 148, 2021)), ("atc  40/2020", ("ATC", 40, 2020)), ("DTC 1/2004", ("DTC", 1, 2004)),
            ("ECLI:ES:TC:2021:148", ("STC", 148, 2021)), ("ECLI:ES:TC:2020:40A", ("ATC", 40, 2020)), ("ECLI:ES:TC:2004:1D", ("DTC", 1, 2004)),
            ("148/2021", None), ("STS 148/2021", None), ("ECLI:ES:TS:2021:148", None),
        ):
            self.assertEqual(es_sources._tc_ref(text), ref, text)
        self.assertEqual(es_sources._tc_heading_ref("Pleno. DECLARACIÓN 1/2004, de 13 de diciembre"), ("DTC", 1, 2004))
        self.assertIsNone(es_sources._tc_heading_ref("AUTO 5/1981 BIS, de 1 de enero"))

    def test_text_keeps_the_decision_and_leaves_out_the_editors_sheet(self) -> None:
        code, rows, _ = self.run_cli(["es", "tc", "text", "STC 148/2021"], self.site({self.SHOW: html(DECISION)}))
        self.assertEqual((code, rows[0]["ecli"], rows[0]["boe_id"], rows[0]["version_or_as_of"], rows[0]["identity"]), (0, "ECLI:ES:TC:2021:148", "BOE-A-2021-13032", "2021-07-14", "confirmed"))
        body, record = evidence.read_source(self.out / "STC_148_2021.md")
        self.assertEqual(
            [x for x in body.splitlines() if x],
            ["El Pleno del Tribunal Constitucional", "## I. Antecedentes", "1. Mediante escrito registrado en este tribunal.", "Celda uno Celda dos", "Punto"],
        )
        self.assertIn("source_sha256", record)
        self.assertEqual(recheck.fresh_command(record), ["law", "es", "tc", "text", "STC 148/2021"])
        self.assertFalse(evidence.is_legislation(record))
        answer = self.out.parent / "answer.md"
        answer.write_text('The court says "Mediante escrito registrado en este tribunal" [STC 148/2021](out/STC_148_2021.md).\n', encoding="utf-8")
        self.assertEqual(evidence.verify(answer, {}, general=True)["problems"], [])

    def test_unknown_or_other_decisions_are_never_saved(self) -> None:
        def unknown(request: httpx.Request) -> httpx.Response:  # the site sends unknown numbers to its search page with HTTP 200
            if request.url.path.startswith("/HJ/es/Resolucion"):
                return httpx.Response(302, headers={"location": "/HJ/es/Busqueda/Index"})
            return html(FORM.format("")) if "Busqueda" in request.url.path else httpx.Response(404)

        self.assertEqual(self.run_cli(["es", "tc", "text", "STC 148/2021"], unknown)[:2], (EXIT_NOT_FOUND, []))
        other = html(DECISION.replace("2021:148", "2021:149"))
        self.assertEqual(self.run_cli(["es", "tc", "text", "STC 148/2021"], self.site({self.SHOW: other}))[:2], (EXIT_UPSTREAM, []))
        self.assertEqual(self.run_cli(["es", "tc", "text", "148/2021"], self.site({}))[:2], (EXIT_USAGE, []))

    def search(self, first_page: str, *argv: str):
        def serve(request: httpx.Request) -> httpx.Response:
            if request.method == "POST":
                self.form = parse_qs(request.content.decode())
                return html(first_page)
            if request.url.path.endswith("/List"):
                return html(result_page(11, 2, 12))
            return html(FORM.format(""))

        return self.run_cli(["es", "tc", "search", *argv], serve)

    def test_search_sends_the_form_and_reads_further_pages(self) -> None:
        code, rows, _ = self.search(result_page(1, 10, 12), "impuesto", "--type", "stc", "--from", "2020-01-31", "--limit", "11")
        self.assertEqual((code, len(rows), rows[0]["id"], rows[10]["fetch"]), (0, 11, "STC 1/2020", 'fazan law es tc text "STC 11/2020"'))
        self.assertEqual((rows[0]["ecli"], rows[0]["process"]), ("ECLI:ES:TC:2020:1", "Recurso de amparo"))
        self.assertEqual(self.form, {"TIPO_RESOLUCION": ["SENTENCIA"], "TIPO_BUSQUEDA_LIBRE": ["0"], "BUSQUEDA_LIBRE": ["impuesto"], "FECHA_DESDE": ["31/01/2020"], "__RequestVerificationToken": ["tok"]})

    def test_search_with_one_none_or_an_unreadable_answer(self) -> None:
        self.assertEqual(len(self.search(result_page(1, 1, 1), "impuesto")[1]), 1)
        self.assertEqual(self.search(FORM.format("No se han encontrado resultados"), "zzz")[0], EXIT_NOT_FOUND)
        self.assertEqual(self.search(FORM.format("Mantenimiento"), "impuesto")[0], EXIT_UPSTREAM)


class TestDogc(EsCase):
    API = "/resource/n6hn-rmy7.json"

    def serve(self, acts: list[dict], robots: str):
        return self.site({self.API: httpx.Response(200, json=acts), "/eli/es-ct/l/2025/11/14/9/dof/spa/pdf": httpx.Response(200, content=b"%PDF-1.7 x")}, robots)

    def test_the_spanish_pdf_address_is_repaired(self) -> None:
        self.assertEqual(es_sources._dogc_pdf(ACT, "spa"), SPANISH_PDF)
        self.assertEqual(es_sources._dogc_pdf({**ACT, "url_es_formato_pdf": {"url": SPANISH_PDF}}, "spa"), SPANISH_PDF)
        code, rows, _ = self.run_cli(["es", "dogc", "search", "9/2025"], self.serve([ACT], ""))
        self.assertEqual((code, rows[0]["pdf_spa"], rows[0]["published"], rows[0]["fetch"]), (0, SPANISH_PDF, "2025-12-31", 'fazan law es dogc text "23303029"'))
        self.assertEqual(self.run_cli(["es", "dogc", "search", "zzz"], self.serve([], ""))[0], EXIT_NOT_FOUND)

    def test_one_pdf_is_saved_with_its_text_but_never_passes_as_dated_law(self) -> None:
        text = "Ley 9/2025, de 14 de noviembre, de medidas. " + "Los artículos prevén que las leyes son promulgadas. " * 6
        code, rows, _ = self.run_cli(["es", "dogc", "text", "23303029"], self.serve([ACT], "User-agent: *\nDisallow: /"), pdf_text=text)
        self.assertEqual([r.url.path for r in self.requests], [self.API, "/eli/es-ct/l/2025/11/14/9/dof/spa/pdf"])  # one document, nothing else
        self.assertEqual((code, [r["format"] for r in rows]), (0, ["pdf", "markdown_from_pdf"]))
        self.assertEqual((rows[1]["source_sha256"], rows[1]["identity"], rows[1]["wording"], rows[1]["act_status"]), (rows[0]["sha256"], "confirmed", "as_published", "unknown"))
        answer = self.out.parent / "answer.md"
        answer.write_text('The law says "Los artículos prevén que las leyes son promulgadas" [Ley 9/2025](out/DOGC_23303029_spa.md).\n', encoding="utf-8")
        self.assertEqual((rows[1]["jurisdiction"], rows[1]["official"]), ("es", True))
        told = lambda: [p["problem"] for p in evidence.verify(answer, {}, general=True)["problems"]]  # noqa: E731
        self.assertEqual([p[:27] for p in told()], ["DOGC gives programs no date"])
        as_an_older_edition_wrote_it(self.out)
        self.assertEqual([p[:27] for p in told()], ["DOGC gives programs no date"])

    def test_a_consolidated_text_is_recognised(self) -> None:
        self.assertEqual(es_sources._dogc_wording("Llei 9/2025\n\nTEXT CONSOLIDAT\n\nVigència 18/06/2026 -"), {"wording": "consolidated", "version_or_as_of": "20260618"})
        self.assertEqual(es_sources._dogc_wording("Ley 9/2025, de medidas")["wording"], "as_published")

    def test_bad_control_numbers(self) -> None:
        self.assertEqual(self.run_cli(["es", "dogc", "text", "x' OR '1'='1"], self.serve([ACT], ""))[0], EXIT_USAGE)
        self.assertEqual(self.run_cli(["es", "dogc", "text", "1"], self.serve([], ""))[0], EXIT_NOT_FOUND)


class TestAepd(EsCase):
    ROBOTS = "User-agent: *\nDisallow: */documento/ps-*.pdf*\nDisallow: */informes-y-resoluciones/resoluciones?*"
    LIST = """<html><body><article class="node node--type-resolucion-reclamacion"><div class="field--name-title"><h2>PS-00498-2025</h2></div>
<div class="field--name-body"><p>Resolución sobre cámaras de vídeo</p></div><div class="field--name-fichero"><a href="/documento/ps-00498-2025.pdf">x</a></div>
<div class="field--name-fecha-publicacion"><time datetime="2026-12-02T12:57:59Z">2</time></div></article></body></html>"""
    SITEMAP = """<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://www.aepd.es/preguntas/camaras-en-garajes</loc><lastmod>2026-10-09T00:00:00+01:00</lastmod></url>
<url><loc>https://www.aepd.es/guias/guia-camaras.pdf</loc><lastmod>2023-06-08T00:00:00+01:00</lastmod></url>
<url><loc>https://www.aepd.es/guias/guia-camaras.pdf</loc><lastmod>2023-06-08T00:00:00+01:00</lastmod></url></urlset>"""

    def test_addresses(self) -> None:
        for text in ("PS-00498-2025", "ps/498/2025", "https://www.aepd.es/documento/ps-00498-2025.pdf"):
            self.assertEqual(es_sources._aepd_url(text), "https://www.aepd.es/documento/ps-00498-2025.pdf")
        for text in ("cookies", "https://www.aepd.es/guias", "https://aepd.example/a.pdf", "http://www.aepd.es/a.pdf"):
            self.assertIsNone(es_sources._aepd_url(text))

    def test_search_uses_only_open_addresses_and_says_what_it_missed(self) -> None:
        pages = {"/informes-y-resoluciones/resoluciones": html(self.LIST), "/sitemap.xml": httpx.Response(200, content=self.SITEMAP.encode())}
        code, rows, err = self.run_cli(["es", "aepd", "search", "Cámaras"], self.site(pages, self.ROBOTS))
        self.assertEqual((code, [r["id"] for r in rows]), (0, ["PS-00498-2025", "guias/guia-camaras.pdf", "preguntas/camaras-en-garajes"]))
        self.assertEqual([r["fetch"].split()[1] for r in rows], ["law", "law", "sources"])
        self.assertFalse([r for r in self.requests if r.url.query])
        self.assertIn("search_api_fulltext=C%C3%A1maras", err)
        code, _, err = self.run_cli(["es", "aepd", "search", "drones"], self.site(pages, self.ROBOTS))
        self.assertEqual(code, EXIT_NOT_FOUND)
        self.assertIn("does not show that no resolution exists", err)

    def test_search_survives_a_failing_list_but_not_a_failing_sitemap(self) -> None:
        sitemap = {"/sitemap.xml": httpx.Response(200, content=self.SITEMAP.encode())}
        code, rows, err = self.run_cli(["es", "aepd", "search", "camaras"], self.site(sitemap))
        self.assertEqual((code, len(rows)), (0, 2))
        self.assertIn("could not be read", err)
        self.assertEqual(self.run_cli(["es", "aepd", "search", "camaras"], self.site({}))[0], EXIT_UPSTREAM)

    def test_text_reads_one_resolution_of_any_kind_and_records_the_case_number(self) -> None:
        pages = {f"/documento/{n}-00065-2025.pdf": httpx.Response(200, content=b"%PDF-1.7 x") for n in ("ai", "ps")}
        text = "Expediente N.º: EXP202502774 RESOLUCIÓN DE ARCHIVO DE ACTUACIONES. " + "Hechos probados del procedimiento. " * 8
        for kind in ("AI", "PS"):
            code, rows, _ = self.run_cli(["es", "aepd", "text", f"{kind}-00065-2025"], self.site(pages, self.ROBOTS), pdf_text=text)
            self.assertEqual((code, rows[1]["expediente"], rows[1]["identity"], rows[1]["source_sha256"]), (0, "EXP202502774", "unconfirmed", rows[0]["sha256"]))
            self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.run_cli(["es", "aepd", "text", "AI-00001-2025"], self.site(pages, self.ROBOTS))[0], EXIT_NOT_FOUND)

    def test_a_block_page_is_not_saved(self) -> None:
        blocked = {"/documento/ai-00065-2025.pdf": html("<html><body>Acceso Bloqueado</body></html>")}
        self.assertEqual(self.run_cli(["es", "aepd", "text", "AI-00065-2025"], self.site(blocked, self.ROBOTS))[:2], (EXIT_UPSTREAM, []))


class TestRegistry(unittest.TestCase):
    def test_find_names_the_commands(self) -> None:
        for query, use in (
            ("ECLI:ES:TC:2020:40A", "fazan law es tc text ECLI:ES:TC:2020:40A"), ("Tribunal Constitucional", 'fazan law es tc search "<words>"'),
            ("DOGC", 'fazan law es dogc search "<words>"'), ("AEPD", 'fazan law es aepd search "<words>"'),
        ):
            self.assertEqual((sources.find(query)[0]["answer"], sources.find(query)[0]["use"]), ("TOOL", use))


if __name__ == "__main__":
    unittest.main()
