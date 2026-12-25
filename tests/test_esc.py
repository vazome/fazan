"""Offline tests for HUDOC-ESC (European Social Charter)."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import httpx

from fazan import _http, hudoc
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM

COMPLAINT = {
    "escdcidentifier": "cc-206-2022-dmerits-en",
    "esccontentstoreid": "cc-206-2022-dmerits-en.docx",
    "esccontentstoretype": "DOCX",
    "esctitle": "Decision on the merits: DCI\nv. Spain, Complaint No. 206/2022",
    "esccomplnum": "206/2022",
    "escdatedec": "2025-07-02",
    "escpublicationdate": "2025-11-12",
}
CONCLUSION = {"escdcidentifier": "XXII-3/def/ESP/2/1/EN", "esccontentstoreid": "xmlesc2hudoc_XXII-3.xml", "esccontentstoretype": "XML", "esctitle": "Conclusions XXII-3 - Spain - Article 2-1", "esccomplnum": None}
REPORT = {"escdcidentifier": "CR_2016_AND_ENG", "esccontentstoreid": "CR_2016_AND_ENG.pdf", "esccontentstoretype": "PDF", "esctitle": None, "esccomplnum": None}


class EscTest(unittest.TestCase):
    def run_cli(self, fn, body: bytes = b"", status: int = 200, meta: dict | None = None, **ns):
        """(exit code, JSON records, stderr, saved Markdown); self.requests holds what was asked."""
        self.requests: list[httpx.URL] = []

        def serve(request: httpx.Request) -> httpx.Response:
            self.requests.append(request.url)
            if "query/results" in request.url.path:
                return httpx.Response(200, json={"results": [{"columns": meta}] if meta else []})
            return httpx.Response(status, content=body, headers={"content-type": "text/html; charset=utf-8"})

        out, err, code = io.StringIO(), io.StringIO(), 0
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": f"{tmp}/cache"}), \
             mock.patch.object(_http, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(serve))), \
             mock.patch.object(_http, "rate_limit", return_value=True), mock.patch.object(_http.time, "sleep"), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                fn(argparse.Namespace(out=f"{tmp}/out", site="esc", **ns))
            except SystemExit as exc:
                code = exc.code
            recs = [json.loads(line) for line in out.getvalue().splitlines()]
            saved = "".join(p.read_text(encoding="utf-8") for p in Path(tmp).glob("out/*.md"))
        return code, recs, err.getvalue(), saved

    def test_search_filters_by_state_and_language(self) -> None:
        ns = {"query": "education", "limit": 5}
        code, recs, err, _ = self.run_cli(hudoc.cmd_hudoc_search, meta=COMPLAINT, respondent="Spain", lang="eng", **ns)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.requests[0].params["query"], 'contentsitename:ESC AND "education" AND escdclanguage:"ENG" AND escstateparty:"ESP"')
        self.assertEqual(recs[0]["title"], "Decision on the merits: DCI v. Spain, Complaint No. 206/2022")
        self.assertEqual(recs[0]["fetch"], 'fazan law hudoc text "cc-206-2022-dmerits-en" --site esc')
        self.run_cli(hudoc.cmd_hudoc_search, meta=COMPLAINT, respondent=None, lang="ALL", **ns)
        self.assertEqual(self.requests[0].params["query"], 'contentsitename:ESC AND "education"')
        self.assertEqual(self.run_cli(hudoc.cmd_hudoc_search, respondent=None, lang="ALL", **ns)[0], EXIT_NOT_FOUND)

    def test_complaint_is_confirmed_by_its_number(self) -> None:
        for body, identity in ((b"<p>Complaint No. 206/2022</p>", "confirmed"), (b"<p>Complaint No. 1/1998</p>", "unconfirmed")):
            code, recs, err, saved = self.run_cli(hudoc.cmd_hudoc_text, body, meta=COMPLAINT, itemid="cc-206-2022-dmerits-en")
            self.assertEqual((code, recs[0]["identity"], "WARNING" in err), (0, identity, identity != "confirmed"))
            self.assertEqual((recs[0]["adopted_date"], recs[0]["published_date"]), ("2025-07-02", "2025-11-12"))
            self.assertIn("- **Adopted:** 2025-07-02\n- **Published:** 2025-11-12\n", saved)
            self.assertTrue(saved.startswith("# Decision on the merits: DCI v. Spain, Complaint No. 206/2022\n"))

    def test_conclusion_is_asked_by_its_own_id_and_keeps_every_heading(self) -> None:
        body = b"<h6>On-call periods (Article 2-1, XXII-3)</h6><p>The report submitted by Spain.</p><stitle>Follow-up</stitle>"
        code, recs, _, saved = self.run_cli(hudoc.cmd_hudoc_text, body, meta=CONCLUSION, itemid="XXII-3/def/ESP/2/1/EN")
        self.assertEqual((code, recs[0]["identity"]), (0, "confirmed"))
        self.assertEqual(dict(self.requests[-1].params), {"library": "ESC", "id": "XXII-3/def/ESP/2/1/EN"})  # the stored XML holds many conclusions
        self.assertIn("On-call periods (Article 2-1, XXII-3)\n\nThe report submitted by Spain.\n\nFollow-up", saved)
        # Mere mention of "Spain" without article/cycle must remain unconfirmed
        code2, recs2, _, _ = self.run_cli(hudoc.cmd_hudoc_text, b"<p>Unrelated note about Spain.</p>", meta=CONCLUSION, itemid="XXII-3/def/ESP/2/1/EN")
        self.assertEqual((code2, recs2[0]["identity"]), (0, "unconfirmed"))

    def test_state_report_saves_the_pdf_and_its_text(self) -> None:
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=0, stderr=b"", stdout=b"Report of Andorra. " * 20)):
            code, recs, err, saved = self.run_cli(hudoc.cmd_hudoc_text, b"%PDF-1.5 x", meta=REPORT, itemid="CR_2016_AND_ENG")
        self.assertEqual((code, [Path(r["path"]).suffix for r in recs]), (0, [".pdf", ".md"]))
        self.assertEqual(recs[1]["source_sha256"], recs[0]["sha256"])
        self.assertIn("Report of Andorra", saved)
        self.assertIn("- **itemid:** CR_2016_AND_ENG", saved)
        self.assertEqual(recs[0]["identity"], "unconfirmed")  # the database gives these reports no title
        self.assertIn("WARNING", err)

    def test_missing_document_and_broken_server_differ(self) -> None:
        self.assertEqual(self.run_cli(hudoc.cmd_hudoc_text, status=204, itemid="cc-999-2099-x-en")[:2], (EXIT_NOT_FOUND, []))
        self.assertEqual(self.run_cli(hudoc.cmd_hudoc_text, b"error", 502, itemid="cc-206-2022-dmerits-en")[:2], (EXIT_UPSTREAM, []))


if __name__ == "__main__":
    unittest.main()
