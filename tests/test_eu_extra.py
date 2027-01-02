"""Unit tests for fazan/eu_extra.py: European Parliament open data and the Commission's infringement register, against fake servers."""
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

from fazan import _http, eu_extra, evidence, law, recheck, sources, stored
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE

FILE_TYPE = "http://publications.europa.eu/resource/authority/file-type/"
REFERENCE = {
    "memberState": [{"key": "ES", "language": "EN", "title": "Spain"}, {"key": "ES", "language": "ES", "title": "España"}, {"key": "EL", "language": "EN", "title": "Greece"}],
    "dg": [{"key": "ENER", "language": "EN", "title": "Energy and Grid Affairs"}, {"key": "ENV", "language": "EN", "title": "Environment"}],
    "policyArea": [{"key": "ENER-98", "language": "EN", "title": "Renewables"}, {"key": "ENER-105", "language": "EN", "title": "Energy efficiency"}, {"key": "ENV-1", "language": "EN", "title": "Air"}],
    "flag": [{"key": k, "language": lang, "title": t} for k, lang, t in (("Yes", "EN", "Yes"), ("No", "EN", "No"), ("Yes", "ES", "Sí"), ("No", "ES", "No"))],
}
REF = "INFR(2022)2158"


def decision(day: str, kind: str, ref: str = REF, **more: object) -> dict:
    return {"infringementNumber": ref, "memberState": "Spain", "title": "Energy  Efficiency Directive (EU) 2023/1791", "leadDg": "Energy and Grid Affairs",
            "activeInfringementCase": "Yes", "decisionDate": day, "decisionType": kind, "policyAreas": ["Renewables", None], **more}


DECISIONS = [
    decision("12/11/2024", "Referral to Court Art. 258 TFEU", normalCuriaReference="C-616/26", normalCuriaReferenceURL="http://curia.europa.eu/C-616/26"),
    decision("2/07/2020", "Formal notice Art. 258 TFEU", memo="INF-20-1212", memoURL="https://ec.europa.eu/INF_20_1212"),
]
CASE = {**DECISIONS[0], "decisions": DECISIONS, "policyAreas": None, "caseType": "Non-conformity", "nonCommunicationCase": "No"}


def answer(rows: list[dict], total: int | None = None) -> dict:
    return {"records": rows, "totalRows": len(rows) if total is None else total}


def work(ep_id: str = "TA-9-2024-0100", langs: tuple[str, ...] = ("en", "es"), **more: object) -> dict:
    return {
        "id": f"eli/dl/doc/{ep_id}", "identifier": ep_id, "document_date": "2024-04-10", "work_type": "def/ep-document-types/TEXT_ADOPTED",
        "title_dcterms": {"en": "Energy savings ", "es": "Ahorro de energía"},
        "is_realized_by": [
            {"id": f"eli/dl/doc/{ep_id}/{x}", "is_embodied_by": [{"format": FILE_TYPE + "PDF", "is_exemplified_by": f"distribution/doc/{ep_id}_{x}.pdf"}]} for x in langs
        ],
        **more,
    }


PROCEDURE = {
    "id": "eli/dl/proc/2017-0777A", "process_id": "2017-0777A", "process_type": "def/ep-procedure-types/COD", "label": "2017/0777A(COD)",
    "process_title": {"es": "Ahorro de energía", "en": "Energy savings"}, "current_stage": "x/RDG1",
    "consists_of": [
        {"id": "eli/dl/event/B", "activity_date": "2019-03-13", "had_activity_type": "def/ep-activities/PUBLICATION_OFFICIAL_JOURNAL"},
        {"id": "eli/dl/event/A", "activity_date": "2018-04-17", "had_activity_type": "def/ep-activities/TABLING_PLENARY", "based_on_a_realization_of": ["eli/dl/doc/A-8-2017-0999"]},
    ],
    "had_participation": [{"id": "p/1", "participation_role": "def/ep-roles/RAPPORTEUR", "had_participant_person": ["person/96852"], "politicalGroup": "org/PPE", "activity_date": "2017-10-02"}],
}


class Cli(unittest.TestCase):
    def run_cli(self, *args: str, serve) -> tuple[int, list[dict], str, dict[str, bytes]]:
        """(exit code, JSON records, stderr, {file name: bytes}). serve(request) gives an httpx.Response, or None for 404."""
        self.asked: list[httpx.Request] = []

        def handle(request: httpx.Request) -> httpx.Response:
            self.asked.append(request)
            return serve(request) or httpx.Response(404)

        out, err, code = io.StringIO(), io.StringIO(), 0
        with tempfile.TemporaryDirectory() as tmp:
            argv = ["law", "eu", *args, *(["--out", f"{tmp}/out", "--json"] if args[1] == "text" else [])]
            with (
                mock.patch.dict(os.environ, {"XDG_CACHE_HOME": f"{tmp}/cache"}),
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(_http, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(handle))),
                mock.patch.object(_http, "rate_limit", return_value=True) as self.limits,
                contextlib.redirect_stdout(out),
                contextlib.redirect_stderr(err),
            ):
                try:
                    law.main()
                except SystemExit as exc:
                    code = exc.code
            self.manifest = stored.load_manifest(Path(tmp) / "out")
            files = {p.name: p.read_bytes() for p in (Path(tmp) / "out").glob("*")
                     if p.name not in (_http.MANIFEST, _http.MANIFEST_LOCK)}
        return code, [json.loads(line) for line in out.getvalue().splitlines()], err.getvalue(), files


class TestParliament(Cli):
    def ep(self, *args: str, pages: dict[str, object] | None = None, text: str = "TEXTS ADOPTED\nP9_TA(2024)0100\nThe European Parliament"):
        def serve(request: httpx.Request) -> httpx.Response | None:
            path = request.url.path.removeprefix("/api/v2/")
            if path.startswith("/distribution/"):
                return httpx.Response(200, content=b"%PDF-1.7 fake")
            got = (pages or {}).get(path)
            if callable(got):
                got = got(request)
            return got if isinstance(got, httpx.Response) or got is None else httpx.Response(200, json=got)

        with mock.patch.object(eu_extra, "pdf_text", return_value=text):
            return self.run_cli("ep", *args, serve=serve)

    def test_numbers_as_printed_become_the_ids_of_the_api(self) -> None:
        for given, ep_id, kind in (
            ("P9_TA(2024)0100", "TA-9-2024-0100", "adopted-texts"), ("T9-0100/2024", "TA-9-2024-0100", "adopted-texts"), ("ta-9-2024-0100", "TA-9-2024-0100", "adopted-texts"),
            ("A9-0029/2024", "A-9-2024-0029", "documents"), ("RC-B9-0526/2023", "RC-9-2023-0526", "documents"), ("TA-9-2024-0100-COR01", "TA-9-2024-0100-COR01", "documents"),
            ("2017/0777A(COD)", "2017-0777A", "procedures"), ("2017-0777", "2017-0777", "procedures"), ("124936", "124936", "meps"),
        ):
            with self.subTest(given):
                self.assertEqual((eu_extra._ep_id(given), eu_extra._ep_type(ep_id)), (ep_id, kind))
        for bad in ("../meps", "a/b", "renewables", ""):
            with self.subTest(bad), self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                eu_extra._ep_id(bad)

    def test_adopted_text_is_saved_with_its_pdf_and_provenance(self) -> None:
        r = work(notation_publicRegister="P9_TA(2024)0100", inverse_corrects=[{"id": "eli/dl/doc/TA-9-2024-0100-COR01"}], inverse_created_a_realization_of=["eli/dl/event/X", "eli/dl/proc/2017-0777A"])
        code, rows, err, files = self.ep("text", "P9_TA(2024)0100", "--lang", "SPA", pages={"adopted-texts/TA-9-2024-0100": {"data": [r]}})
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(files), ["EP_TA-9-2024-0100_ES.md", "EP_TA-9-2024-0100_ES.pdf"])
        row, body = rows[1], files["EP_TA-9-2024-0100_ES.md"].decode()
        self.assertEqual((row["identity"], row["version_or_as_of"], row["corrected_by"]), ("confirmed", "2024-04-10", ["TA-9-2024-0100-COR01"]))
        self.assertEqual(row["sha256"], hashlib.sha256(files["EP_TA-9-2024-0100_ES.md"]).hexdigest())
        self.assertEqual(row["source_sha256"], hashlib.sha256(files["EP_TA-9-2024-0100_ES.pdf"]).hexdigest())
        self.assertEqual(row["citation_url"], "https://data.europarl.europa.eu/eli/dl/doc/TA-9-2024-0100")
        self.assertIn("- Title: Ahorro de energía\n", body)
        self.assertIn("- Procedure: 2017-0777A\n", body)
        self.assertIn("fazan law eu ep text TA-9-2024-0100-COR01", err)
        self.assertEqual(set(self.manifest), set(files))
        self.assertEqual((self.asked[0].url.params["format"], self.asked[0].headers["accept"]), ("application/ld+json", "application/ld+json"))
        self.assertEqual({c.args[1] for c in self.limits.call_args_list}, {2.0})

    def test_a_text_that_does_not_name_itself_is_unconfirmed(self) -> None:
        code, rows, err, _ = self.ep("text", "TA-9-2024-0100", pages={"adopted-texts/TA-9-2024-0100": {"data": [work()]}}, text="Something else")
        self.assertEqual((code, rows[-1]["identity"]), (0, "unconfirmed"))
        self.assertIn("does not clearly identify itself", err)

    def test_a_number_split_by_line_breaks_and_special_hyphens_still_counts(self) -> None:
        _, rows, _, _ = self.ep("text", "A9-0029/2024", pages={"documents/A-9-2024-0029": {"data": [work("A-9-2024-0029")]}}, text="A9\u20110029/\n2024")
        self.assertEqual(rows[-1]["identity"], "confirmed")

    def test_wrong_missing_and_untranslated_records_save_nothing(self) -> None:
        page = "adopted-texts/TA-9-2024-0100"
        for pages, extra, want in (
            ({page: {"data": [work("TA-9-2024-0178")]}}, [], EXIT_UPSTREAM),
            ({}, [], EXIT_NOT_FOUND),
            ({page: httpx.Response(204)}, [], EXIT_NOT_FOUND),
            ({page: httpx.Response(500, json={"message": "x"})}, [], EXIT_UPSTREAM),
            ({page: httpx.Response(200, content=b"<rdf:RDF/>")}, [], EXIT_UPSTREAM),
            ({page: {"data": [work()]}}, ["--lang", "FR"], EXIT_NOT_FOUND),
            ({page: {"data": [work()]}}, ["--lang", "XX"], EXIT_USAGE),
        ):
            with self.subTest(want=want, extra=extra):
                code, rows, err, files = self.ep("text", "TA-9-2024-0100", *extra, pages=pages)
                self.assertEqual((code, rows, files), (want, [], {}), err)
        self.assertIn("languages with one: EN, ES", self.ep("text", "TA-9-2024-0100", "--lang", "FR", pages={page: {"data": [work()]}})[2])

    def test_procedure_reads_the_same_whatever_the_order_of_the_answer(self) -> None:
        def text(r: dict) -> str:
            code, rows, err, files = self.ep("text", "2017/0777A(COD)", "--lang", "ES", pages={"procedures/2017-0777A": {"data": [r]}})
            self.assertEqual((code, rows[0]["identity"], rows[0]["version_or_as_of"]), (0, "confirmed", "2019-03-13"), err)
            return files["EP_2017-0777A_ES.md"].decode()

        first = text(PROCEDURE)
        self.assertEqual(first, text({**PROCEDURE, "consists_of": PROCEDURE["consists_of"][::-1]}))
        self.assertLess(first.index("- 2018-04-17: TABLING_PLENARY (documents: A-8-2017-0999) [A]"), first.index("- 2019-03-13: PUBLICATION_OFFICIAL_JOURNAL [B]"))
        self.assertIn("- RAPPORTEUR: MEP 96852, PPE, 2017-10-02", first)

    def test_mep_functions(self) -> None:
        mep = {"id": "person/7", "identifier": "7", "label": "Ana LÓPEZ", "citizenship": "x/ESP", "bday": "1966-12-17",
               "hasMembership": [{"id": "m/2", "role": "r/CHAIR", "organization": "org/1", "memberDuring": {"startDate": "2024-07-16"}}, {"id": "m/1", "role": "r/MEMBER", "organization": "org/2"}]}
        code, _, _, files = self.ep("text", "7", pages={"meps/7": {"data": [mep]}})
        body = files["EP_7_EN.md"].decode()
        self.assertEqual(code, 0)
        self.assertIn("- 2024-07-16 to today: CHAIR, org/1", body)
        self.assertNotIn("1966", body)

    def test_search_of_adopted_texts_runs_on_the_server(self) -> None:
        code, rows, err, _ = self.ep("search", "renovables", "--lang", "ES", "--year", "2024", pages={"adopted-texts": {"data": [work()], "meta": {"total": 32}}})
        sent = self.asked[0].url.params
        self.assertEqual((sent["text"], sent["search-language"], sent["year"], sent["limit"]), ("renovables", "es", "2024", "10"))
        self.assertEqual((code, rows[0]["title"], rows[0]["fetch"]), (0, "Ahorro de energía", "fazan law eu ep text TA-9-2024-0100 --lang ES"))
        self.assertIn("32 matches", err)
        self.assertEqual(self.ep("search", "zz", pages={"adopted-texts": httpx.Response(204)})[0], EXIT_NOT_FOUND)

    def test_search_of_procedures_adds_titles_and_notices_an_ignored_filter(self) -> None:
        def pages(ids: list[str], total: int) -> dict:
            return {"procedures": {"data": [{"process_id": i} for i in ids], "meta": {"total": total}}, "procedures/2017-0777A": {"data": [PROCEDURE]}}

        code, rows, _, _ = self.ep("search", "savings", "--type", "procedures", "--year", "2017", pages=pages(["2017-0777A"], 7))
        self.assertEqual((code, rows[0]["title"], rows[0]["reference"]), (0, "Energy savings", "2017/0777A(COD)"))
        self.assertEqual(self.ep("search", "x", "--type", "procedures", pages=pages(["2017-0777A"], 10000))[0], EXIT_UPSTREAM)
        self.assertEqual(self.ep("search", "x", "--type", "procedures", "--year", "2020", pages=pages(["2017-0777A"], 7))[0], EXIT_UPSTREAM)

    def test_search_of_documents_reads_the_titles_in_batches_and_says_what_it_covered(self) -> None:
        ids = [f"A-9-2023-{n:04d}" for n in range(1, 61)]
        listing = {"data": [{"identifier": i, "work_type": "def/x/REPORT_PLENARY"} for i in ids]}

        def batch(request: httpx.Request) -> dict:
            wanted = request.url.path.rsplit("/", 1)[1].split(",")
            return {"data": [{"id": f"eli/dl/doc/{i}", "title_dcterms": {"en": "Report on RENÉWABLES rules" if i.endswith(("0005", "0060")) else "Other"}} for i in wanted]}

        chunks = [",".join(sorted(ids, reverse=True)[s : s + 50]) for s in (0, 50)]
        pages = {"documents": listing, **{f"documents/{c}": batch for c in chunks}}
        code, rows, err, _ = self.ep("search", "renewables rules", "--type", "documents", "--year", "2023", pages=pages)
        self.assertEqual((code, [r["id"] for r in rows]), (0, ["A-9-2023-0060", "A-9-2023-0005"]))
        self.assertIn("titles of 60 of 60", err)
        self.assertNotIn("PARTIAL", err)
        _, rows, err, _ = self.ep("search", "renewables rules", "--type", "documents", "--year", "2023", "--limit", "1", pages=pages)
        self.assertEqual(len(rows), 1)
        self.assertIn("PARTIAL: titles of 50 of 60", err)
        self.assertEqual(self.ep("search", "x", "--type", "documents")[0], EXIT_USAGE)
        self.assertEqual(self.ep("search", "x", "--type", "documents", "--year", "2022", pages=pages)[0], EXIT_UPSTREAM)

    def test_search_of_meps_ignores_accents_and_word_order(self) -> None:
        pages = {"meps": {"data": [{"identifier": "7", "label": "Ana LÓPEZ"}, {"identifier": "8", "label": "Ana RUIZ"}]}}
        code, rows, err, _ = self.ep("search", "lopez ana", "--type", "meps", pages=pages)
        self.assertEqual((code, [r["id"] for r in rows]), (0, ["7"]))
        self.assertIn("1 matches among the names of 2", err)
        self.assertEqual(self.ep("search", "ana", "--type", "meps", "--year", "2020", pages=pages)[0], EXIT_USAGE)


class TestInfringements(Cli):
    def infr(self, *args: str, cases: dict | None = None, decisions: dict | None = None):
        def serve(request: httpx.Request) -> httpx.Response | None:
            path = request.url.path.rsplit("/api/", 1)[1]
            if path == "referencedata/loadAll":
                return httpx.Response(200, json=REFERENCE)
            self.assertEqual(request.method, "POST")
            return httpx.Response(200, json={"infringements": cases, "decisions": decisions}[path] or answer([]))

        code, rows, err, files = self.run_cli("infringements", *args, serve=serve)
        self.sent = [json.loads(r.content) for r in self.asked if r.method == "POST"]
        return code, rows, err, files

    def test_a_search_waits_once_and_says_so(self) -> None:
        def hangs(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("no answer", request=request)

        code, rows, err, _ = self.run_cli("infringements", "search", "kites", serve=hangs)
        self.assertEqual((code, rows, len(self.asked)), (EXIT_UPSTREAM, [], 1))
        self.assertIn(f"{eu_extra.INFR_WAIT_S} seconds to answer", err)

    def test_text_joins_the_case_and_its_decisions(self) -> None:
        code, rows, err, files = self.infr("text", "infr(2022)2158", cases=answer([CASE]), decisions=answer(DECISIONS))
        self.assertEqual(code, 0, err)
        row, body = rows[0], files["INFR_2022_2158_EN.md"].decode()
        self.assertEqual((row["identity"], row["decisions"], row["version_or_as_of"], row["court_references"]), ("confirmed", 2, "2024-11-12", ["C-616/26"]))
        self.assertEqual(row["source_sha256"], hashlib.sha256(httpx.Response(200, json=answer([CASE])).content).hexdigest())
        self.assertEqual(row["decisions_sha256"], hashlib.sha256(httpx.Response(200, json=answer(DECISIONS)).content).hexdigest())
        self.assertEqual(self.sent[0], {"refId": REF, "langCode": "EN", "page": 0, "size": 500})
        self.assertIn("not judgments of the Court of Justice", body.partition("\n---\n")[0])
        self.assertLess(body.index("- 2020-07-02 (printed 2/07/2020): Formal notice Art. 258 TFEU; memo INF-20-1212 <"), body.index("- 2024-11-12"))
        self.assertIn("Court of Justice case C-616/26", body)
        self.assertIn("- Topics: Renewables\n", body)
        self.assertEqual({c.args[1] for c in self.limits.call_args_list}, {1.0})

    def test_text_saves_nothing_incomplete_or_foreign(self) -> None:
        for name, cases, decisions, want in (
            ("unknown", answer([]), answer([]), EXIT_NOT_FOUND),
            ("another case", answer([{**CASE, "infringementNumber": "INFR(2022)9999"}]), answer(DECISIONS), EXIT_UPSTREAM),
            ("a decision is missing", answer([CASE]), answer(DECISIONS[:1]), EXIT_UPSTREAM),
            ("more pages", answer([CASE]), answer(DECISIONS, total=501), EXIT_UPSTREAM),
            ("new format", {"rows": []}, answer(DECISIONS), EXIT_UPSTREAM),
        ):
            with self.subTest(name):
                code, rows, _, files = self.infr("text", REF, cases=cases, decisions=decisions)
                self.assertEqual((code, rows, files), (want, [], {}))
        self.assertEqual(self.infr("text", "2022/2158")[0], EXIT_USAGE)

    def test_a_register_that_never_answers_is_asked_once_and_said_so(self) -> None:
        def serve(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("no answer", request=request)

        code, rows, err, files = self.run_cli("infringements", "text", REF, serve=serve)
        self.assertEqual((code, rows, files, len(self.asked)), (EXIT_UPSTREAM, [], {}, 1))
        self.assertIn("seconds to answer", err)
        self.assertIn("ReadTimeout", err)

    def test_search_sends_the_filters_the_register_really_applies(self) -> None:
        for args, want in (
            (["consumer", "--country", "ESP"], {"title": "consumer", "memberState": "ES"}),
            (["--country", "españa", "--policy", "ener", "--active-only"], {"memberState": "ES", "dg": "ENER", "activeCase": True}),
            (["--policy", "renewables"], {"dg": "ENER", "policyArea": "ENER-98"}),  # a topic without its policy area is ignored
            (["--policy", "grid affairs"], {"dg": "ENER"}),
            (["--country", "GRC"], {"memberState": "EL"}),
            (["infr(2022)2158"], {"refId": REF}),
            (["--ref", REF], {"refId": REF}),
        ):
            with self.subTest(args):
                code, rows, err, _ = self.infr("search", *args, cases=answer([CASE], total=9))
                self.assertEqual(code, 0, err)
                self.assertEqual({k: v for k, v in self.sent[0].items() if k not in ("page", "size", "sortColumns", "order", "langCode")}, want)
                self.assertIn("1 of 9 cases", err)
        self.assertEqual(rows[0]["latest_decision"], {"date": "2024-11-12", "type": "Referral to Court Art. 258 TFEU"})
        self.assertEqual((rows[0]["status"], rows[0]["fetch"]), ("active", f'fazan law eu infringements text "{REF}" --lang EN'))

    def test_search_reads_a_translated_status_and_single_decisions(self) -> None:
        _, rows, _, _ = self.infr("search", "x", "--lang", "ES", cases=answer([{**CASE, "activeInfringementCase": "Sí"}]))
        self.assertEqual((rows[0]["status"], self.sent[0]["langCode"]), ("active", "ES"))
        _, rows, err, _ = self.infr("search", "x", "--decisions", decisions=answer(DECISIONS))
        self.assertEqual([r["decision"]["date"] for r in rows], ["2024-11-12", "2020-07-02"])
        self.assertIn("2 of 2 decisions", err)

    def test_search_refuses_what_the_register_would_answer_with_everything_or_nothing(self) -> None:
        for args in ([], ["x", "--country", "Narnia"], ["x", "--policy", "energy"], ["x", "--policy", "zz"], ["x", "--ref", "2221"], ["x", "--limit", "0"], ["x", "--lang", "CA"]):
            with self.subTest(args):
                self.assertEqual(self.infr("search", *args, cases=answer([CASE]))[0], EXIT_USAGE)
                self.assertEqual(self.sent, [])
        self.assertEqual(self.infr("search", "zz", cases=answer([]))[0], EXIT_NOT_FOUND)


class TestAround(unittest.TestCase):
    def test_a_posted_question_has_its_own_cache_entry(self) -> None:
        seen = []

        def serve(request: httpx.Request) -> httpx.Response:
            seen.append((request.method, request.content))
            return httpx.Response(200, json={"n": len(seen)})

        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}),
            mock.patch.object(_http, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(serve))),
        ):
            url = "https://example.org/api"
            got = [_http.cached_post_json(url, {"q": q}, ttl_s=60)[1] for q in (1, 2, 1)]
            got.append(_http.cached_get(url, ttl_s=60)[1])
            os.environ[_http.NO_CACHE] = "1"
            got.append(_http.cached_post_json(url, {"q": 1}, ttl_s=60)[1])
        self.assertEqual([json.loads(g)["n"] for g in got], [1, 2, 1, 3, 4])
        self.assertEqual([m for m, _ in seen], ["POST", "POST", "GET", "POST"])

    def test_find_and_registry(self) -> None:
        self.assertEqual(sources.find("infr(2020)2221")[0]["use"], 'fazan law eu infringements text "INFR(2020)2221"')
        self.assertIn("fazan law eu ep search", sources.find("European Parliament")[0]["use"])
        self.assertIn("fazan law eu infringements search", sources.find("European Commission")[0]["use"])
        # ec.europa.eu holds far more than the register: other pages there must not be recorded as coming from it.
        self.assertIsNone(sources._source_for_url("https://ec.europa.eu/commission/presscorner/detail/EN/INF_20_1212"))
        self.assertEqual(sources._source_for_url(eu_extra.INFR + "?refId=x")["id"], "eu/commission-infringements")

    def test_verify_and_recheck_accept_a_saved_case(self) -> None:
        def serve(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=answer(DECISIONS) if request.url.path.endswith("/decisions") else answer([CASE]))

        def save(out: str) -> list[dict]:
            shown = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["law", "eu", "infringements", "text", REF, "--out", out, "--json"]),
                mock.patch.object(_http, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(serve))),
                mock.patch.object(_http, "rate_limit", return_value=True),
                contextlib.redirect_stdout(shown),
            ):
                law.main()
            return [json.loads(line) for line in shown.getvalue().splitlines()]

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": f"{tmp}/cache"}):
            save(f"{tmp}/sources")
            note = Path(tmp) / "answer.md"
            quote = "Title: Energy Efficiency Directive (EU) 2023/1791"
            note.write_text(f'The register says "{quote}" [case](sources/INFR_2022_2158_EN.md).\n', encoding="utf-8")
            self.assertEqual(evidence.verify(note, {}, general=True)["problems"], [])
            self.assertEqual(evidence.verify(note, {"order": "20240101"})["problems"], [])
            note.write_text('The register says "The Court of Justice condemned Spain for this" [case](sources/INFR_2022_2158_EN.md).\n', encoding="utf-8")
            self.assertEqual(evidence.verify(note, {}, general=True)["result"], "blocked")

            body, record = evidence.read_source(Path(tmp) / "sources" / "INFR_2022_2158_EN.md")
            self.assertEqual(recheck.fresh_command(record), ["law", "eu", "infringements", "text", REF])
            again = _http.Call(save(f"{tmp}/again"))
            self.assertEqual(recheck._compare(record, [quote], body, tmp, prefetched=again)["state"], "same")


if __name__ == "__main__":
    unittest.main()
