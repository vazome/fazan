"""Unit tests for fazan/coi.py: ecoi.net search and document download against a fake server."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import httpx

from fazan import _http, coi, evidence, recheck, sources, stored
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE

LISTS = {
    "country": [{"id": "dom", "text": "Dominican Republic"}, {"id": "cog", "text": "Congo"}, {"id": "cod", "text": "Congo, Democratic Republic"}],
    "documentTypeId": [{"id": 11591, "text": "Response"}],
    "srcId": [{"id": 1, "text": "Human Rights Centre", "abbr": "HRC"}, {"id": 2, "text": "UN Human Rights Council", "abbr": "HRC"}],
    "lang": [{"id": "en", "text": "English"}],
}
SORRY = '<div class="doc-listelement well">Sorry! Your search query can not be processed!</div>'
NOTHING = '<div class="doc-listelement well">No documents were found.</div>'
PDF_URL = "/en/file/local/7/report."


def hit(n: int, href: str) -> str:
    return (
        f'<li class="doc-listelement" data-ecoi-id="{n}"><p class="doc-metadata">March 2025 | <span class="doc-sources"><a href="/en/source/1.html">DIS &ndash; Danish'
        ' Service<span></span></a>, <a href="/en/source/2.html">Migrationsverket</a> <small>(Author)</small></span></p><p class="doc-metadata">Dominican Republic, Haiti</p>'
        f'<h4><span>About it</span></h4><p class="doc-origtitle"><a href="{href}">Title {n}</a> <small>(Special or Analytical Report, English)</small></p>'
        f'<div class="doc-buttons clearfix"><a class="file  no-tracking" href="{href}">x</a><a class="doc-internal" href="/en/document/{n}.html">ID {n}</a></div></li>'
    )


def document(n: int, content: str, published: str = "March 2025") -> bytes:
    return (
        f'<html><head><meta name="dc.identifier" content="{n}"><meta name="description" content="What it is about"><meta name="dc.coverage" content="Dominican Republic">'
        '<meta name="dc.title" content="Dominican Republic; Floods"><meta name="dc.source" content="https://us.dk/report.pdf"><meta name="dc.language" content="en">'
        '<meta name="dc.date" content="2025-03-01"><meta name="dc.creator" content="Danish Service"><meta name="dc.creator" content="Swedish Agency"></head><body>'
        f'<div class="col-md-9 document-content"><h2 class="original-title">Dominican Republic; Floods</h2>{content}</div><div class="document-metadata"><dl>'
        f"<dt>Published:</dt><dd>{published}<dd><dt>Document type:</dt><dd>Response<dd></dl></div><footer>Footer words</footer></body></html>"
    ).encode()


class TestEcoi(unittest.TestCase):
    def run_cli(self, *args: str, pages: dict[str, bytes | int] | None = None, results: list[dict] | None = None):
        """(exit code, JSON records, stderr, {file name: bytes}); pages by path, results = successive answers of the search."""
        self.asked: list[httpx.QueryParams] = []
        answers = iter(results or [])

        def serve(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if "/list/" in path:
                return httpx.Response(200, json={"results": LISTS[path.rsplit("/", 1)[1]]})
            if path.endswith("/search-v2"):
                self.asked.append(request.url.params)
                return httpx.Response(200, json=next(answers))
            answer = (pages or {}).get(path, 404)
            return httpx.Response(answer) if isinstance(answer, int) else httpx.Response(200, content=answer)

        out, err, code = io.StringIO(), io.StringIO(), 0
        with tempfile.TemporaryDirectory() as tmp:
            argv = ["coi", "ecoi", *args, *(["--out", f"{tmp}/out", "--json"] if args[0] == "text" else [])]
            with (
                mock.patch.dict(os.environ, {"XDG_CACHE_HOME": f"{tmp}/cache"}),
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(_http, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(serve))),
                mock.patch.object(_http, "rate_limit", return_value=True),
                contextlib.redirect_stdout(out),
                contextlib.redirect_stderr(err),
            ):
                try:
                    coi.main()
                except SystemExit as exc:
                    code = exc.code
            self.manifest = stored.load_manifest(Path(tmp) / "out")
            files = {p.name: p.read_bytes() for p in (Path(tmp) / "out").glob("ecoi_*")}
        return code, [json.loads(line) for line in out.getvalue().splitlines()], err.getvalue(), files

    def test_search_tells_hosted_documents_from_links(self) -> None:
        found = "".join((hit(7, PDF_URL + "pdf"), hit(8, "https://example.org/a?b=1")))
        code, rows, err, _ = self.run_cli("search", "floods", results=[{"pages": 1, "hits": 2, "content": f"<ul>{found}</ul>"}])
        self.assertEqual(code, 0)
        self.assertEqual([r["fetch"] for r in rows], ["fazan coi ecoi text 7", 'fazan sources get "https://example.org/a?b=1"'])
        first = rows[0]
        self.assertEqual((first["published"], first["publishers"]), ("March 2025", ["DIS – Danish Service", "Migrationsverket"]))
        self.assertEqual((first["title"], first["type"], first["language"], first["countries"]), ("Title 7", "Special or Analytical Report", "English", "Dominican Republic, Haiti"))
        self.assertIn("2 of 2", err)

    def test_search_sends_the_codes_the_site_knows_and_stops_at_the_limit(self) -> None:
        page = {"pages": 9, "hits": 20, "content": "".join(hit(n, f"/en/document/{n}.html") for n in range(1, 4))}
        code, rows, _, _ = self.run_cli("search", "x", "--country", "DOM", "--type", "response", "--from", "20250101", "--limit", "4", results=[page, page])
        self.assertEqual((code, len(rows), len(self.asked)), (0, 4, 2))
        self.assertEqual((self.asked[1]["country[]"], self.asked[1]["documentTypeId[]"], self.asked[1]["page"]), ("dom", "11591", "2"))
        self.assertEqual(self.asked[0]["lower_origPublicationDate"], "2025-01-01")

    def test_search_never_shows_a_mistake_as_no_documents(self) -> None:
        for args, results, wanted in (
            (["x", "--country", "zzz"], [], EXIT_USAGE),
            (["x", "--source", "HRC"], [], EXIT_USAGE),  # two publishers share the abbreviation
            (["x", "--from", "2025-02-30"], [], EXIT_USAGE),
            (["x", "--limit", "51"], [], EXIT_USAGE),
            ([" "], [], EXIT_USAGE),
            (['"x'], [{"pages": 0, "hits": 0, "content": SORRY}], EXIT_USAGE),
            (["x"], [{"pages": 0, "hits": 0, "content": NOTHING}], EXIT_NOT_FOUND),
            (["x"], [{"pages": 3, "hits": 30, "content": "<table>new design</table>"}], EXIT_UPSTREAM),
        ):
            with self.subTest(args=args, results=results):
                code, rows, _, _ = self.run_cli("search", *args, results=results)
                self.assertEqual((code, rows), (wanted, []))

    def test_an_exact_name_wins_over_a_longer_one(self) -> None:
        self.run_cli("search", "x", "--country", "Congo", "--country", "dominican", results=[{"pages": 0, "hits": 0, "content": NOTHING}])
        self.assertEqual(self.asked[0].get_list("country[]"), ["cog", "dom"])

    def test_text_keeps_every_word_and_can_be_quoted(self) -> None:
        body = (
            '<div><p>First <b>bold</b> words<br>next line.</p><h3>Part <i>two</i></h3><table><tr><td>Draft</td><td>27 years</td></tr></table>'
            '<ul><li><p>Item one</p></li></ul><img src="data:x"><p>See <a href="/en/file/local/9/annex.pdf">the annex</a>.</p></div>'
        )
        page = document(7, body)
        code, rows, _, files = self.run_cli("text", "https://www.ecoi.net/en/document/7.html", pages={"/en/document/7.html": page})
        self.assertEqual((code, list(files)), (0, ["ecoi_7.md"]))
        head, _, text = files["ecoi_7.md"].decode().partition("\n---\n")
        self.assertEqual(text.strip().split("\n\n"), ["First bold words", "next line.", "## Part two", "Draft | 27 years |", "Item one", "See the annex."])
        self.assertIn("- **Publisher:** Danish Service; Swedish Agency", head)
        self.assertIn("(not part of the document):** What it is about", head)
        self.assertEqual(rows[0]["source_sha256"], hashlib.sha256(page).hexdigest())
        self.assertEqual((rows[0]["version_or_as_of"], rows[0]["original_url"]), ("2025-03", "https://us.dk/report.pdf"))  # not 2025-03-01
        # Neither an act nor a non-official copy for `evidence`, and `recheck` can ask again.
        record = self.manifest["ecoi_7.md"]
        self.assertFalse(evidence.is_legislation(record))
        self.assertEqual(recheck.fresh_command(record), ["coi", "ecoi", "text", "https://www.ecoi.net/en/document/7.html"])
        self.assertIn(record["command"][0], recheck._MODULES)

    def test_a_full_date_is_kept(self) -> None:
        for shown, kept in (("1 March 2025", "2025-03-01"), ("2025", "2025")):
            _, rows, _, _ = self.run_cli("text", "7", pages={"/en/document/7.html": document(7, "<p>Words</p>", shown)})
            self.assertEqual(rows[0]["version_or_as_of"], kept)

    def test_a_hosted_pdf_is_saved_with_its_text_whatever_its_address_says(self) -> None:
        for ending in ("pdf", ""):
            page = document(7, f'<a href="{PDF_URL}{ending}">https://www.ecoi.net{PDF_URL}{ending}</a>')
            with mock.patch.object(coi, "pdf_text", return_value="Words of the report"):
                code, rows, _, files = self.run_cli("text", "#7", pages={"/en/document/7.html": page, PDF_URL + ending: b"%PDF-1.7 x"})
            self.assertEqual((code, sorted(files)), (0, ["ecoi_7.md", "ecoi_7.pdf"]))
            pdf, md = rows
            self.assertEqual((md["source_sha256"], md["derived_from"], md["citation_url"]), (pdf["sha256"], "ecoi_7.pdf", pdf["citation_url"]))
            self.assertTrue(files["ecoi_7.md"].decode().endswith("\n---\n\nWords of the report\n"))

    def test_text_refuses_what_is_not_the_document(self) -> None:
        link = '<p class="link"><a href="https://us.dk/report.pdf">https://us.dk/report.pdf</a></p>'
        file = f'<a href="{PDF_URL}pdf">x</a>'
        for ref, pages, wanted, said in (
            ("7", {}, EXIT_NOT_FOUND, "no public document 7"),
            ("7", {"/en/document/7.html": document(7, link)}, EXIT_NOT_FOUND, 'fazan sources get "https://us.dk/report.pdf"'),
            ("7", {"/en/document/7.html": document(8, "<p>Other</p>")}, EXIT_UPSTREAM, "not document 7"),
            ("7", {"/en/document/7.html": 403}, EXIT_UPSTREAM, "HTTP 403"),
            ("7", {"/en/document/7.html": document(7, file)}, EXIT_NOT_FOUND, "HTTP 404"),
            ("7", {"/en/document/7.html": document(7, file), PDF_URL + "pdf": b"<html>Log in</html>"}, EXIT_UPSTREAM, "web page instead"),
            ("https://example.org/document/7", {}, EXIT_USAGE, "not an ecoi.net"),
        ):
            with self.subTest(said):
                code, rows, err, files = self.run_cli("text", ref, pages=pages)
                self.assertEqual((code, rows, files), (wanted, [], {}))
                self.assertIn(said, err)

    def test_sources_find_names_the_command(self) -> None:
        for url in ("https://www.ecoi.net/en/document/2122621.html", "https://www.ecoi.net/en/file/local/2122621/report.pdf", "https://www.ecoi.net/doc/2122621"):
            self.assertEqual(sources.find(url)[0]["use"], "fazan coi ecoi text 2122621")
        self.assertTrue(sources.find("ecoi.net")[0]["use"].startswith("fazan coi ecoi search"))


if __name__ == "__main__":
    unittest.main()
