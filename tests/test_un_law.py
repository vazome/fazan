"""Offline tests for fazan/un_law.py (UN treaty bodies) and for how UN addresses are routed."""
from __future__ import annotations

import argparse
import contextlib
import io
import unittest
from unittest import mock
import zipfile

import httpx

from tests.test_es_sources import EsCase, html
from fazan import _http, evidence, recheck, sources, un_law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE

SYMBOL = "CAT/C/13/D/10/1993"
TEXT = f"United Nations\n{SYMBOL}\n21 November 1994\n" + "The Committee against Torture considers the communication inadmissible. " * 6
PDF = httpx.Response(200, content=b"%PDF-1.4 x", headers={"content-type": "application/pdf"})
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def docx(symbol: str = SYMBOL) -> bytes:
    body = f"<w:p><w:r><w:t>{symbol}</w:t></w:r></w:p><w:p><w:r><w:t>Covenant on</w:t><w:br/><w:t>Civil Rights, 9</w:t><w:noBreakHyphen/><w:t>1</w:t></w:r></w:p>"
    body += "<w:p><w:r><w:t>The Committee finds a violation of the Convention. </w:t></w:r></w:p>" * 6
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{body}</w:body></w:document>")
        z.writestr("word/footnotes.xml", f"<w:footnotes {W}><w:footnote><w:p><w:r><w:t>See note one.</w:t></w:r></w:p></w:footnote></w:footnotes>")
    return out.getvalue()


def file_list(*files: tuple[str, str, str], symbol: str = SYMBOL) -> httpx.Response:
    """OHCHR's page of files: (language, kind, address)."""
    rows = "".join(f'<tr><td>x</td><td><a id="c_lnkDocx" href="#"></a><a id="c_lnk{kind}" href="{url}"></a></td><td>{symbol}</td><td>{lang}</td></tr>' for lang, kind, url in files)
    return html(f"<html><body><table><tr><td><table>{rows}</table></td></tr></table><p>UN Treaty Body Database</p></body></html>")


class UnCase(EsCase):
    def text(self, *argv: str, ods: httpx.Response | None = None, tbdb: httpx.Response | None = None, store: httpx.Response | None = None, case: httpx.Response | None = None, pdf_text: str = TEXT):
        def serve(request: httpx.Request) -> httpx.Response:
            host, path = request.url.host, request.url.path
            if path == "/error":
                return html("<html><body>Error page</body></html>")
            if host == "documents.un.org":
                return ods or httpx.Response(302, headers={"location": "https://documents.un.org/error"})
            found = {"tbinternet.ohchr.org": tbdb or file_list(), "docstore.ohchr.org": store, "juris.ohchr.org": case}[host]
            return found or httpx.Response(404)

        return self.run_cli(["un", "text", *argv], serve, pdf_text=pdf_text)

    def hosts(self) -> list[str]:
        return [r.url.host for r in self.requests if r.url.path != "/error"]


class TestUnText(UnCase):
    STORE = "https://docstore.ohchr.org/SelfServices/FilesHandler.ashx?enc=x"

    def test_a_symbol_is_read_from_the_official_document_system(self) -> None:
        code, rows, _ = self.text("cat/c/13/d/10/1993", "--lang", "es", ods=PDF)
        self.assertEqual((code, [r["format"] for r in rows], self.hosts()), (0, ["pdf", "markdown_from_pdf"], ["documents.un.org"]))
        self.assertEqual(dict(self.requests[0].url.params), {"s": SYMBOL, "l": "es", "t": "pdf"})
        self.assertEqual((rows[1]["id"], rows[1]["identity"], rows[1]["citation_url"]), (SYMBOL, "confirmed", f"https://docs.un.org/es/{SYMBOL}"))
        self.assertEqual(rows[1]["source_sha256"], rows[0]["sha256"])
        body, record = evidence.read_source(self.out / "UN_CAT_C_13_D_10_1993_es.md")
        self.assertFalse(evidence.is_legislation(record))
        self.assertEqual(recheck.fresh_command(record), ["law", "un", "text", "cat/c/13/d/10/1993", "--lang", "es"])
        answer = self.out.parent / "answer.md"
        for quote, result in (("considers the communication inadmissible", "passed"), ("considers the communication admissible", "blocked")):
            answer.write_text(f'The Committee "{quote}" [CAT 10/1993](out/UN_CAT_C_13_D_10_1993_es.md).\n')
            self.assertEqual(evidence.verify(answer, {}, general=True)["result"], result)

    def test_an_old_symbol_or_a_scan_is_read_from_the_treaty_body_database(self) -> None:
        listed = file_list(("en", "Pdf", self.STORE), ("fr", "Pdf", "https://documents.un.org/api/symbol/access?s=x"))
        code, rows, _ = self.text(SYMBOL, tbdb=listed, store=PDF)
        self.assertEqual((code, self.hosts()), (0, ["documents.un.org", "tbinternet.ohchr.org", "docstore.ohchr.org"]))
        self.assertIn("tbinternet.ohchr.org", rows[1]["citation_url"])  # docs.un.org would show an error page
        code, rows, err = self.text(SYMBOL, "--lang", "fr", tbdb=listed)
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        self.assertIn("has it in: en", err)
        code, rows, err = self.text(SYMBOL, ods=PDF, tbdb=listed, store=PDF, pdf_text="")  # both are scans
        self.assertEqual((code, [r["format"] for r in rows], rows[0]["identity"]), (0, ["pdf"], "unconfirmed"))
        self.assertIn("OCR", err)
        code, rows, _ = self.text(SYMBOL, ods=PDF, tbdb=file_list(("en", "Docx", self.STORE)), store=httpx.Response(200, content=docx()), pdf_text="")
        self.assertEqual((code, rows[0]["format"], rows[0]["citation_url"]), (0, "docx", f"https://docs.un.org/en/{SYMBOL}"))

    def test_the_first_bytes_decide_how_a_file_is_read(self) -> None:
        word = httpx.Response(200, content=docx(), headers={"content-type": "application/msword", "content-disposition": "attachment; filename=G18.doc"})
        code, rows, _ = self.text(SYMBOL, tbdb=file_list(("en", "Doc", self.STORE)), store=word)
        self.assertEqual((code, [r["format"] for r in rows], rows[1]["identity"]), (0, ["docx", "markdown_from_docx"], "confirmed"))
        body, _ = evidence.read_source(self.out / "UN_CAT_C_13_D_10_1993_en.md")
        self.assertIn("Covenant on Civil Rights, 9-1", body)
        self.assertIn("See note one.", body)
        page = f'<?xml version="1.0" encoding="utf-16"?><html><body><p>{SYMBOL}</p><p>é</p></body></html>'.encode("utf-16")
        self.assertEqual(un_law._read(page, {}), (".html", f"{SYMBOL}é"))
        self.assertEqual(un_law._read(b"\xd0\xcf\x11\xe0 old", {}), (".doc", ""))
        self.assertEqual(un_law._read(b"PK\x03\x04 broken", {}), (".docx", ""))

    def test_pages_that_are_not_the_document_are_never_saved(self) -> None:
        wrong = html("<html><body>" + "<p>Please sign in to continue to the document store.</p>" * 9 + "</body></html>")
        self.assertEqual(self.text(SYMBOL, tbdb=file_list(("en", "Html", self.STORE)), store=wrong)[:2], (EXIT_UPSTREAM, []))
        self.assertEqual(self.text(SYMBOL, ods=wrong)[:2], (EXIT_UPSTREAM, []))
        self.assertEqual(self.text(SYMBOL, tbdb=file_list(("en", "Pdf", self.STORE), symbol="CAT/C/13/D/11/1993"), store=PDF)[:2], (EXIT_NOT_FOUND, []))
        for bad in ("A/RES/217", "STC 1/2020", "https://example.org/casedetails/1"):
            self.assertEqual(self.text(bad)[:2], (EXIT_USAGE, []))
            self.assertEqual(self.requests, [])

    def test_a_text_that_only_cites_the_symbol_is_not_confirmed(self) -> None:
        for text, named in ((f"{SYMBOL}* United Nations", True), ("CAT/C/13/D/10/\n1993 x", True), (f"{SYMBOL}/Rev.1", False), (f"{SYMBOL}4", False), ("x " * 2000 + SYMBOL, False)):
            self.assertEqual(un_law._names(text, SYMBOL), named, text[:40])

    def test_a_case_of_the_jurisprudence_database(self) -> None:
        page = html(f'<html><body><h1 class="un-style-page-title">A. E. M. v. Spain</h1><p class="un-style-detail-symbol"><strong>{SYMBOL}</strong></p></body></html>')
        address = "https://juris.ohchr.org/casedetails/55/en-US"
        for asked in (address, "55", "https://juris.ohchr.org/en/casedetails/55"):
            code, rows, _ = self.text(asked, ods=PDF, case=page)
            self.assertEqual((code, rows[0]["id"], rows[0]["case_title"], rows[0]["citation_url"]), (0, SYMBOL, "A. E. M. v. Spain", address))
        self.assertEqual(self.text("99", case=html("<html><body><h1>Oops... error occured</h1></body></html>"))[:2], (EXIT_NOT_FOUND, []))


class TestUnSearch(EsCase):
    MARC = """<?xml version="1.0"?><!-- Search-Engine-Total-Number-Of-Results: 7 --><collection xmlns="http://www.loc.gov/MARC21/slim"><record>
<datafield tag="191" ind1=" " ind2=" "><subfield code="a">E/C.12/75/D/901/2019</subfield><subfield code="b">E/C.12/</subfield></datafield>
<datafield tag="191" ind1=" " ind2=" "><subfield code="a">E/C.12/75/D/902/2019</subfield></datafield>
<datafield tag="245" ind1="1" ind2="0"><subfield code="a">Decision adopted by the Committee</subfield></datafield>
<datafield tag="269" ind1=" " ind2=" "><subfield code="a">2024-03-21</subfield></datafield></record></collection>"""

    def search(self, answer: httpx.Response, *argv: str):
        return self.run_cli(["un", "search", *argv], lambda _: answer)

    def test_search_reads_the_catalogue_and_names_the_command(self) -> None:
        code, rows, err = self.search(httpx.Response(200, text=self.MARC), 'school AND ("right to education")', "--committee", "cescr", "--state", "Spain", "--limit", "3")
        self.assertEqual((code, rows[0]["fetch"], rows[0]["date"], len(rows[0]["all_symbols"])), (0, 'fazan law un text "E/C.12/75/D/901/2019"', "2024-03-21", 2))
        self.assertEqual(self.requests[0].url.params["p"], r'191__a:/^(E\/C\.12)\/.*\/D\// and school and "right to education" and "Spain"')
        self.assertEqual((self.requests[0].url.params["rg"], self.requests[0].url.host), ("3", "digitallibrary.un.org"))
        self.assertIn("7 records", err)
        self.assertIn("not the decisions", err)

    def test_no_match_and_no_answer_differ(self) -> None:
        empty = httpx.Response(200, text='<collection xmlns="http://www.loc.gov/MARC21/slim"></collection>')
        code, _, err = self.search(empty, "zzz")
        self.assertEqual(code, EXIT_NOT_FOUND)
        self.assertIn("does not show that no decision exists", err)
        for answer in (httpx.Response(202), httpx.Response(200, text="<html><p>x")):
            code, _, err = self.search(answer, "zzz")
            self.assertEqual(code, EXIT_UPSTREAM)
            self.assertIn("https://juris.ohchr.org", err)
        self.assertEqual(self.search(empty, "()")[0], EXIT_USAGE)


class TestRouting(unittest.TestCase):
    def test_symbols_and_addresses_lead_to_the_command(self) -> None:
        for symbol in ("E/C.12/66/D/903/2018", "CAT/C/75/D/9044/2020", "CCPR/C/122/D/9175/2012", "CRC/C/79/D/911/2017", "CEDAW/C/75/D/138/2018"):
            for query in (symbol, f"https://docs.un.org/en/{symbol}", f"https://undocs.org/{symbol}"):
                self.assertEqual((sources.find(query)[0]["answer"], sources.find(query)[0]["use"]), ("TOOL", f'fazan law un text "{symbol}"'))
        self.assertEqual(sources.find("https://juris.ohchr.org/casedetails/2483/en-US")[0]["use"], "fazan law un text 2483")
        self.assertEqual(sources.find("CESCR")[0]["use"], 'fazan law un search "<words>"')
        self.assertEqual(sources.find("https://www.aepd.es/documento/ps-00498-2025.pdf")[0]["use"], 'fazan law es aepd text "https://www.aepd.es/documento/ps-00498-2025.pdf"')
        self.assertEqual(sources.find("https://portaljuridic.gencat.cat/eli/x")[0]["use"], 'fazan law es dogc search "<words>"')

    def test_sources_get_leaves_these_hosts_to_the_command(self) -> None:
        for url in ("https://juris.ohchr.org/casedetails/2483/en-US", "https://docs.un.org/en/E/C.12/61/D/905/2015"):
            err = io.StringIO()
            with mock.patch.object(_http, "make_client", side_effect=AssertionError("network used")), contextlib.redirect_stderr(err), \
                 self.assertRaises(SystemExit) as stop:
                sources.cmd_get(argparse.Namespace(url=url, out="unused", expect=None, lang="ENG"))
            self.assertEqual(stop.exception.code, EXIT_UPSTREAM)
            self.assertIn("fazan law un text", err.getvalue())


if __name__ == "__main__":
    unittest.main()
