"""Unit tests for the EU (CELLAR) and ECtHR (HUDOC) text commands in fazan/law.py."""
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

from fazan import _http, _law, eu, evidence, hudoc
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM
from tests.test_saved_source import as_an_older_edition_wrote_it

NO_FORMAT = b"cellar:x does not hold a content datastream of the requested type]"
UNKNOWN = b"Resource [system 'celex' - id 'X'] not found."


def page(text: str, title: str = "") -> bytes:
    return f"<html><head><title>{title}</title></head><body><p>{text}</p></body></html>".encode()


def identity(celex: str, text: str, title: str = "", base: str = "", dated: str = "") -> str:
    return eu._eu_identity(celex, base or celex, dated, _law._html_doc(page(text, title), {}))


class CliCase(unittest.TestCase):
    """Runs a command against fake servers; the real cache and checks of cached_get take part."""

    def run_cli(self, fn, ns: dict, serve) -> tuple[int, dict | None, str, str]:
        """(exit code, JSON record, stderr, saved text)"""
        out, err, code = io.StringIO(), io.StringIO(), 0
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        tmp = held.name
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": f"{tmp}/cache"}), \
             mock.patch.object(_http, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(serve))), \
             mock.patch.object(_http, "rate_limit", return_value=True), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                fn(argparse.Namespace(out=f"{tmp}/out", **ns))
            except SystemExit as exc:
                code = exc.code
            rec = json.loads(out.getvalue()) if out.getvalue() else None
            saved = Path(rec["path"]).read_text(encoding="utf-8") if rec and rec["path"].endswith(".md") else ""
            self.cached = b"".join(p.read_bytes() for p in Path(tmp).rglob("http/*"))
        return code, rec, err.getvalue(), saved

    def eu(self, celex: str, pages: dict[str, bytes | int], *, lang: str = "ENG", as_of: str | None = None, act: list | None = None,
           versions: list | None = None, langs: dict | None = None, base: str = "", accept: str = eu.CELLAR_FORMATS[0]):
        """pages: {CELEX: body or HTTP error}, all served as one format; langs: what CELLAR's SPARQL lists, None = lookup fails."""
        self.urls: list[str] = []

        def serve(request: httpx.Request) -> httpx.Response:
            self.urls.append(str(request.url))
            answer = pages.get(httpx.URL(request.url).path.rsplit("/celex/", 1)[-1])
            if answer is None:
                return httpx.Response(404, content=UNKNOWN)
            if isinstance(answer, int):
                return httpx.Response(answer if request.headers["accept"] == accept else 404, content=NO_FORMAT)
            if request.headers["accept"] != accept:
                return httpx.Response(404, content=NO_FORMAT)
            return httpx.Response(200, content=answer, headers={"content-type": "text/html"})

        def languages(celexes: list[str]) -> dict | None:
            return None if langs is None else {c: v for c, v in langs.items() if c in celexes}

        act = act or [{"doc": "2016-03-09", "entry": "2016-04-12", "end": "9999-12-31"}]
        with mock.patch.object(eu, "_cellar_sparql", return_value=([], act)), \
             mock.patch.object(eu, "_eu_consolidated_versions", return_value=versions or []), \
             mock.patch.object(eu, "_eu_base_celex", return_value=base), \
             mock.patch.object(eu, "_eu_languages", side_effect=languages):
            return self.run_cli(eu.cmd_eu_text, {"celex": celex, "lang": lang, "as_of": as_of}, serve)


class EuIdentityTest(unittest.TestCase):
    def test_the_document_asked_for_is_confirmed(self) -> None:
        for celex, text, title in (
            ("32011L0083", "22.11.2011 EN Official Journal L 304/64 DIRECTIVE 2011/83/EU repealing 97/7/EC", "L_2011304EN.01006401.xml"),
            ("32016R0679", "RÈGLEMENT (UE) 2016/679 DU PARLEMENT EUROPÉEN", "L_2016077FR.01000101.xml"),
            ("32007D0488", "Decision under Directive 92/119/EEC (2007/488/EC)", "L_2007182EN.01003401.xml"),
            ("31968R1612", "Regulation (EEC) No 1612/68 of the Council, L 257 , 19/10/1968", ""),
            ("32025D01688", "C series C/2025/1688 COUNCIL DECISION", "C_202501688EN.000101.fmx.xml"),
            ("52020PC0610", "Brussels, 23.9.2020 COM(2020) 610 final", ""),
            ("62015CJ0203", "Directive 2011/83/EU In Joined Cases C‑203/15 and C‑698/15", "62015CJ0203"),
            ("61974CJ0041", "Van Duyn v Home Office", "EUR-Lex - 61974J0041 - EN"),
            ("61970CJ0011", "Affaire 11-70.", ""),
            ("62002TO0308", "Case T-308/02", ""),
        ):
            self.assertEqual(identity(celex, text, title), "confirmed", celex)
        # The number may be split over tags, or be followed by the digits of the next paragraph.
        for body in (b"<p>Regulation 1215/<b>2012</b></p>", b"<p>Regulation 1215/2012</p><p>1. Text</p>"):
            self.assertEqual(eu._eu_identity("32012R1215", "32012R1215", "", _law._html_doc(body, {})), "confirmed")

    def test_a_provisional_judgment_names_its_case_after_the_acts_it_is_about(self) -> None:
        about = "Provisional text JUDGMENT OF THE COURT 3 June 2032 ( Reference for a preliminary ruling – Directive 2030/1/EU – Article 5(3) ) "
        for celex, text in (("62030CJ0123", about + "In Case C\u2011123/30, REQUEST"), ("62031CJ0045", "Edición provisional « Directiva 2030/2/CE » En el asunto C\u201145/31"), ("62030TJ0010", "Regulation 2016/679 In Case T-10/30,")):
            self.assertEqual(identity(celex, text), "confirmed", celex)
        for celex, text in (("62030CJ0123", about + "In Case C\u2011100/29, REQUEST ... see C\u2011123/30"), ("62030TJ0123", about + "In Case C\u2011123/30, REQUEST"), ("62030CJ0012", about + "In Case C\u2011123/30")):
            self.assertNotEqual(identity(celex, text), "confirmed", (celex, text))

    def test_a_text_that_only_cites_the_case_is_not_it(self) -> None:
        for celex, text in (
            ("62030TJ0123", "JUDGMENT OF THE COURT In Case C\u2011456/32 P, APPEAL against the judgment of the General Court in Case T\u2011123/30"),
            ("62030CJ0123", "JUDGMENT OF THE GENERAL COURT In Case T\u2011456/32, ACTION" + " words" * 1000 + " see Case C\u2011123/30"),
            ("62030CJ0123", "Commission Notice on kites" + " words" * 1000 + " see Case C\u2011123/30"),
        ):
            self.assertNotEqual(identity(celex, text), "confirmed", (celex, text[:60]))
        self.assertEqual(identity("62031CJ0045", "( Kites – Judgment in Case C\u20119/20 – Article 5 ) In Case C\u201145/31, REQUEST"), "confirmed")

    def test_another_or_generic_page_is_wrong(self) -> None:
        for celex, text, title in (
            ("32011L0083", "Service temporarily unavailable", "Publications Office"),
            ("32011L0083", "Regulation 1215/2012", ""),
            ("62018CJ0311", "Case C-311/18 Opinion", "62018CC0311"),
            ("61974CJ0041", "Opinion", "EUR-Lex - 61974C0041 - EN"),
            ("62018CJ0311", "Welcome", ""),
        ):
            self.assertEqual(identity(celex, text, title), "wrong", (celex, title))

    def test_a_document_without_a_dependable_number_is_kept_but_unconfirmed(self) -> None:
        for celex, text, title in (
            ("12016M004", "Official Journal C 202/18 Article 4", "C_2016202EN.01001801.xml"),
            ("32012D1218(01)", "DECISION OF THE BUREAU 1/2012", ""),
            ("32011L0083", "Regulation (EU) 2022/2065 repealing Directive 2011/83/EU", ""),
            ("62018CJ0404", "Case C‑404/18", "62018CJ0404_RES"),
        ):
            self.assertEqual(identity(celex, text, title), "unconfirmed", celex)

    def test_corrigenda_and_consolidated_texts_must_show_their_date(self) -> None:
        text = "2025/90417 14.10.2025 Corrigendum to Regulation (EU) 2022/1925"
        for celex, base, dated, title, expected in (
            ("32022R1925R(02)", "", "2025-10-14", "", "confirmed"),
            ("32022R1925R(03)", "", "2026-09-18", "", "unconfirmed"),
            ("02022R1925-20251014", "32022R1925", "2025-10-14", "Consolidated TEXT: 32022R1925 — EN — 14.10.2025", "confirmed"),
            ("02022R1925-20260101", "32022R1925", "2026-01-01", "Consolidated TEXT: 32022R1925 — EN — 14.10.2025", "unconfirmed"),
        ):
            self.assertEqual(identity(celex, text, title, base, dated), expected, celex)

    def test_unreadable_pdf_is_never_wrong(self) -> None:
        self.assertEqual(eu._eu_pdf_identity("32011L0083", "32011L0083", "", b"%PDF-1.7"), "unconfirmed")


class EuTextTest(CliCase):
    DIRECTIVE = page("DIRECTIVE 2011/83/EU protección")

    def test_a_saved_text_can_be_quoted(self) -> None:
        words = "The keeper of a lighthouse shall light the lamp before sunset."
        with mock.patch.object(eu, "_eu_amended", return_value=False):
            code, rec, err, _ = self.eu("32011L0083", {"32011L0083": page(f"DIRECTIVE 2011/83/EU</p><p>Article 1</p><p>{words}")}, langs={})
        self.assertEqual((code, rec["jurisdiction"], rec["official"], rec["unmerged_changes"]), (0, "eu", True, []), err)
        saved = Path(rec["path"])
        answer = saved.parent / "answer.md"
        told = lambda said: evidence.verify(answer, {}, general=True)["problems"] if answer.write_text(f'It says "{said}" [Art. 1]({saved.name}).') else None  # noqa: E731
        for step in (lambda: None, lambda: as_an_older_edition_wrote_it(saved.parent)):
            step()
            self.assertEqual(told(words), [])
            self.assertIn("not found", told(words.replace("sunset", "midnight"))[0]["problem"])

    def test_an_amended_act_without_a_day_is_not_taken_for_the_law_of_today(self) -> None:
        for amended, told in ((True, "NOT TODAY'S WORDING: this is the act as first published"), (None, "CHECK: the search for acts that amended 32011L0083 failed"), (False, "")):
            with self.subTest(amended=amended), mock.patch.object(eu, "_eu_amended", return_value=amended):
                code, rec, err, _ = self.eu("32011L0083", {"32011L0083": self.DIRECTIVE}, langs={})
                self.assertEqual(code, 0, err)
                text = Path(rec["path"]).read_text(encoding="utf-8")
                for shown in (err, text):
                    self.assertEqual("as first published" in shown, bool(told), shown)
                    self.assertIn(told, shown)

    def test_wrong_page_exits_4_and_is_not_cached(self) -> None:
        code, rec, err, _ = self.eu("32011L0083", {"32011L0083": page("Service unavailable")}, langs={})
        self.assertEqual((code, rec, self.cached), (EXIT_UPSTREAM, None, b""))
        self.assertIn("not 32011L0083", err)

    def test_unconfirmed_document_is_saved_with_a_warning(self) -> None:
        code, rec, err, _ = self.eu("12016M004", {"12016M004": page("Article 4")}, langs={})
        self.assertEqual((code, rec["identity"]), (0, "unconfirmed"))
        self.assertIn("does not clearly identify itself", err)

    def test_page_without_a_charset_is_read_as_utf8(self) -> None:
        _, rec, _, saved = self.eu("32011L0083", {"32011L0083": self.DIRECTIVE}, langs={})
        self.assertIn("protección", saved)
        self.assertEqual(rec["identity"], "confirmed")
        self.assertIn("ñ", _law._html_doc(b"<p>\xf1</p>", {"content-type": "text/html; charset=ISO-8859-1"}).text_content())

    def test_corrigenda_are_named_with_dates_and_languages(self) -> None:
        langs = {"32011L0083R(01)": ("2015-02-05", ["ELL"]), "32011L0083R(02)": ("2016-07-23", ["ENG", "SPA"])}
        _, rec, err, saved = self.eu("32011L0083", {"32011L0083": self.DIRECTIVE}, langs=langs)
        self.assertEqual([c["celex"] for c in rec["corrigenda"]], list(langs))
        for text in (err, saved):
            self.assertIn("32011L0083R(02) (2016-07-23); other languages only: 32011L0083R(01) (2015-02-05: ELL)", text)
        with mock.patch.object(eu, "_eu_amended", return_value=False):
            _, rec, err, saved = self.eu("32011L0083", {"32011L0083": self.DIRECTIVE}, langs={})
        self.assertEqual((rec["corrigenda"], "WARNING" in err + saved), ([], False))

    def test_failed_corrigenda_lookup_is_stated(self) -> None:
        _, rec, err, saved = self.eu("32011L0083", {"32011L0083": self.DIRECTIVE}, langs=None)
        self.assertIsNone(rec["corrigenda"])
        for text in (err, saved):
            self.assertIn("search for corrigenda to 32011L0083 failed", text)

    def test_consolidated_text_warns_only_of_later_corrigenda_it_does_not_list(self) -> None:
        celex = "02011L0083-20160101"
        langs = {"32011L0083R(01)": ("2015-02-05", ["ENG"]), "32011L0083R(02)": ("2017-02-25", ["ENG"]), "32011L0083R(03)": ("2018-05-23", ["ENG"])}
        body = page("02011L0083 — EN — 01.01.2016 Directive 2011/83/EU Corrected by: Corrigendum, OJ L 49, 25.2.2017", "Consolidated TEXT: 32011L0083 — EN — 01.01.2016")
        _, rec, err, _ = self.eu(celex, {celex: body}, langs=langs, base="32011L0083")
        self.assertEqual([(c["celex"][-4:], c["listed_in_text"]) for c in rec["corrigenda"]], [("(02)", True), ("(03)", False)])
        self.assertIn("citing: 32011L0083R(03) (2018-05-23)", err)
        self.assertNotIn("R(02)", err)

    def test_corrigendum_is_escaped_downloaded_and_its_languages_named(self) -> None:
        celex, act = "32022R1925R(02)", [{"doc": "2025-10-14"}]
        body = page("2025/90417 14.10.2025 Corrigendum to Regulation (EU) 2022/1925")
        code, rec, _, _ = self.eu(celex, {celex: body}, act=act, langs={})
        self.assertIn("/celex/32022R1925R%2802%29", self.urls[0])
        self.assertEqual((code, rec["version_or_as_of"], rec["act_status"], rec["identity"]), (0, "corrigendum", "not_applicable", "confirmed"))
        code, rec, err, _ = self.eu(celex, {celex: 404}, act=act, langs={celex: ("2025-10-14", ["GLE", "SWE"])})
        self.assertEqual((code, rec), (EXIT_NOT_FOUND, None))
        self.assertIn("Languages with a text: GLE, SWE", err)

    def test_missing_language_falls_back_to_an_older_version_then_the_act(self) -> None:
        new, old = "02011L0083-20200101", "02011L0083-20160101"
        versions = [{"date": "2020-01-01", "cons_celex": new}, {"date": "2016-01-01", "cons_celex": old}]
        old_page = page("Directive 2011/83/EU", "Consolidated TEXT: 32011L0083 — EN — 01.01.2016")
        for old_langs, pages, delivered in ((["ENG"], {new: 404, old: old_page}, old), (["ELL"], {new: 404, "32011L0083": self.DIRECTIVE}, "32011L0083")):
            code, rec, err, saved = self.eu("32011L0083", pages, as_of="20210101", versions=versions,
                                            act=[{"doc": "2011-10-25", "entry": "2011-12-12", "end": "9999-12-31"}],
                                            langs={new: ("2020-01-01", ["FRA"]), old: ("2016-01-01", old_langs)})
            self.assertEqual((code, rec["celex"]), (0, delivered))
            self.assertEqual(rec["language_fallback"], {"wanted": new, "delivered": delivered, "wanted_langs": ["FRA"]})
            for text in (err, saved):
                self.assertIn(f"NOT THE WORDING OF 2021-01-01: {new} has no ENG text (languages: FRA)", text)

    def test_changes_that_no_text_holds_are_named(self) -> None:
        for amending, told in ((["32011R0002"], "Read the acts that amended it: 32011R0002"), (None, "CHECK: the search for acts that amended"), ([], "")):
            with mock.patch.object(eu, "_eu_amending", return_value=amending):
                code, rec, err, saved = self.eu("32011L0083", {"32011L0083": self.DIRECTIVE}, as_of="20210101", langs={}, act=[{"doc": "2011-10-25", "entry": "2011-12-12", "end": "9999-12-31"}])
            self.assertEqual((code, rec.get("unmerged_changes", [])), (0, amending))
            for text in (err, saved):
                self.assertEqual((told in text, "NOT THE WORDING" in text), (True, bool(amending)))

    def test_an_act_counts_as_amending_from_the_day_it_took_effect(self) -> None:
        rows = [{"c": "32011R0002", "d": "2011-01-05", "entry": "2012-01-01"}, {"c": "32010R0001", "d": "2010-01-05"}, {"c": "32011R0002R(01)", "d": "2010-01-05"}]
        with mock.patch.object(eu, "_cellar_sparql", return_value=([], rows)):
            self.assertEqual(eu._eu_amending("32009R0001", "2011-12-31"), ["32010R0001"])
            self.assertEqual(eu._eu_amending("32009R0001", "2012-01-01"), ["32010R0001", "32011R0002"])

    def test_server_error_is_not_reported_as_missing(self) -> None:
        code, _, err, _ = self.eu("32011L0083", {"32011L0083": 500}, langs={})
        self.assertEqual(code, EXIT_UPSTREAM)
        self.assertIn("HTTP 500", err)

    def test_as_of_before_a_judgment_exists(self) -> None:
        body, act = page("Case C‑311/18", "62018CJ0311"), [{"doc": "2020-12-17"}]
        self.assertEqual(self.eu("62018CJ0311", {"62018CJ0311": body}, as_of="20190101", act=act)[0], EXIT_NOT_FOUND)
        code, rec, _, _ = self.eu("62018CJ0311", {"62018CJ0311": body}, as_of="20210101", act=act)
        self.assertEqual((code, rec["act_status"], rec["corrigenda"]), (0, "not_applicable", None))

    def test_older_consolidated_version_names_the_newer_one(self) -> None:
        celex = "02016R0679-20160504"
        versions = [{"date": "2999-01-01", "cons_celex": "02016R0679-29990101"}, {"date": "2025-09-01", "cons_celex": "02016R0679-20250901"}, {"date": "2016-05-04", "cons_celex": celex}]
        body = page("Regulation (EU) 2016/679", "Consolidated TEXT: 32016R0679 — EN — 04.05.2016")
        _, _, err, saved = self.eu(celex, {celex: body}, versions=versions, base="32016R0679", langs={})
        for text in (err, saved):
            self.assertIn("NOT THE LATEST WORDING: 02016R0679-20250901", text)
        self.assertNotIn("NOT THE LATEST", self.eu(celex, {celex: body}, versions=versions[2:], base="32016R0679", langs={})[2])


class EuLookupTest(unittest.TestCase):
    def _status(self, cutoff: str, celex: str = "31997L0007", **dates: list[str]) -> tuple[str, str]:
        rows = [{"doc": "1997-05-20", k: v} for k, values in dates.items() for v in values]
        with mock.patch.object(eu, "_cellar_sparql", return_value=([], rows)):
            return eu._eu_act_status(celex, cutoff)[:2]

    def test_several_end_dates_are_uncertain_between_the_first_and_the_last(self) -> None:
        dates = {"entry": ["1997-06-04"], "end": ["2014-06-12", "2030-12-31"]}
        self.assertEqual([self._status(d, **dates)[0] for d in ("2014-06-12", "2016-01-01", "2031-01-01")], ["in_force", "unknown", "not_in_force"])
        self.assertIn("2014-06-12, 2030-12-31", self._status("2016-01-01", **dates)[1])

    def test_placeholder_dates_are_ignored(self) -> None:
        self.assertEqual(self._status("2021-12-20", entry=["1001-01-01", "2022-01-19"], end=["9999-12-31"])[0], "not_yet_in_force")
        self.assertEqual(self._status("2021-12-20", entry=["1001-01-01"], end=["9999-12-31"])[0], "unknown")

    def test_base_act_keeps_its_own_sector(self) -> None:
        for answers, expected in (
            ([["22000A1215(01)"]], "22000A1215(01)"),
            ([["32000O0007", "32000A1215(01)"]], "32000A1215(01)"),
            ([[], ["22000A1215(01)"]], "22000A1215(01)"),
            ([[], []], "32000A1215(01)"),
        ):
            with mock.patch.object(eu, "_cellar_sparql", side_effect=[([], [{"c": c} for c in a]) for a in answers]):
                self.assertEqual(eu._eu_base_celex("02000A1215(01)-20170101"), expected)

    def test_languages_are_grouped_and_long_lists_are_split(self) -> None:
        rows = [{"c": "X", "d": "2020-01-01", "l": f"http://x/language/{lang}"} for lang in ("SPA", "ENG")]
        with mock.patch.object(eu, "_cellar_sparql", side_effect=[([], rows), ([], [{"c": "Y", "d": "", "l": ""}])]) as sparql:
            self.assertEqual(eu._eu_languages(["X"] * 101), {"X": ("2020-01-01", ["ENG", "SPA"]), "Y": ("", [])})
        self.assertEqual(sparql.call_count, 2)


class HudocTest(CliCase):
    def hudoc(self, body: bytes, status: int = 200, **meta: str):
        def serve(request: httpx.Request) -> httpx.Response:
            if "query/results" in request.url.path:
                return httpx.Response(200, json={"results": [{"columns": meta}] if meta else []})
            return httpx.Response(status, content=body, headers={"content-type": "text/html"})

        return self.run_cli(hudoc.cmd_hudoc_text, {"itemid": "001-1"}, serve)

    def test_judgment_is_identified_by_application_number(self) -> None:
        body = "<p>Requête no 4321/10 et 4322/10, arrêt, voir 1234/99</p>".encode()
        code, rec, _, saved = self.hudoc(body, appno="4321/10;4322/10", doctype="HFJUD")
        self.assertEqual((code, rec["identity"]), (0, "confirmed"))
        self.assertIn("Requête", saved)
        self.assertIn("© ECHR-CEDH", saved.partition("\n---\n")[0])

    def test_inline_tags_do_not_insert_space_before_punctuation_or_hyphens(self) -> None:
        body = (
            b"<html><body>"
            b"<p>Application no. 4321/10</p>"
            b"<li><span><em>Holds</em></span><span>, by nine votes to two, that there has been a violation;</span></li>"
            b"<p><span>applicants nos. 2</span><span>&#x2011;</span><span>5 and six</span><span>&#x2011;</span><span>month limit</span></p>"
            b"<p>First line<br/>Second line<!-- comment -->end</p>"
            b"</body></html>"
        )
        code, rec, _, saved = self.hudoc(body, appno="4321/10", doctype="HEJUD")
        self.assertEqual((code, rec["identity"]), (0, "confirmed"))
        self.assertIn("Holds, by nine votes to two, that there has been a violation;", saved)
        self.assertNotIn("Holds ,", saved)
        self.assertIn("applicants nos. 2\u20115 and six\u2011month limit", saved)
        self.assertIn("First line Second lineend", saved)

        # Side databases (ESC/EXEC/CPT) also preserve inline punctuation spacing.
        def serve_exec(request: httpx.Request) -> httpx.Response:
            if "query/results" in request.url.path:
                return httpx.Response(200, json={"results": [{"columns": {"execidentifier": "004-1", "execcontentstoreid": "004-1.docx", "execcontentstoretype": "DOCX", "exectitle": "Case 4321/10"}}]})
            return httpx.Response(200, content=b"<p><em>Decides</em>, in 4321/10, to close the examination.</p>", headers={"content-type": "text/html"})

        _, _, _, site_saved = self.run_cli(hudoc.cmd_hudoc_text, {"itemid": "004-1", "site": "exec"}, serve_exec)
        self.assertIn("Decides, in 4321/10, to close the examination.", site_saved)
        self.assertNotIn("Decides ,", site_saved)

    def test_wrong_judgment_exits_4_and_is_not_cached(self) -> None:
        for body in (b"<p>Maintenance</p>", b"<p>Application no. 1234/99</p>"):
            code, rec, err, _ = self.hudoc(body, appno="4321/10", doctype="HEJUD")
            self.assertEqual((code, rec), (EXIT_UPSTREAM, None))
            self.assertIn("not 001-1", err)
            self.assertNotIn(body, self.cached)

    def test_documents_that_may_lack_the_number_are_kept_with_a_warning(self) -> None:
        for meta in ({"appno": "1918/63", "doctype": "HEDEC"}, {"appno": "", "doctype": "HEJUD"}, {}):
            code, rec, err, _ = self.hudoc(b"<p>THE FACTS 1211/61</p>", **meta)
            self.assertEqual((code, rec["identity"]), (0, "unconfirmed"))
            self.assertIn("WARNING", err)

    def test_page_without_text_exits_4_and_is_not_cached(self) -> None:
        for body in (b"<!-- nothing -->", b"<html><body></body></html>", b"<script>x()</script><p>\xc2\xa0</p>", b""):
            code, rec, _, _ = self.hudoc(body, appno="1/99", doctype="HEJUD")
            self.assertEqual((code, rec), (EXIT_UPSTREAM, None), body)
            self.assertNotIn(b"<", self.cached)
        self.assertEqual(self.hudoc(b"", status=204)[0], EXIT_NOT_FOUND)

    def test_hudoc_exec_resolves_content_store_id_for_docx_and_pdf(self) -> None:
        seen_urls: list[str] = []

        def serve_docx(request: httpx.Request) -> httpx.Response:
            seen_urls.append(str(request.url))
            if "query/results" in request.url.path:
                return httpx.Response(200, json={"results": [{"columns": {"execidentifier": "004-65935", "execcontentstoreid": "004-65935.docx", "execcontentstoretype": "DOCX", "exectitle": "Case summary 004-65935 (Application No. 41427/14)"}}]})
            return httpx.Response(200, content=b"<p>Execution closed in Application No. 41427/14.</p>", headers={"content-type": "text/html"})

        code, rec, _, saved = self.run_cli(hudoc.cmd_hudoc_text, {"itemid": "004-65935", "site": "exec"}, serve_docx)
        self.assertEqual((code, rec["identity"]), (0, "confirmed"))
        self.assertIn("id=004-65935.docx", seen_urls[-1])
        self.assertIn("Execution closed", saved)

        # Unrelated body lacking identifier/appno/case name must NOT be confirmed even if index has a title
        def serve_wrong_docx(request: httpx.Request) -> httpx.Response:
            if "query/results" in request.url.path:
                return httpx.Response(200, json={"results": [{"columns": {"execidentifier": "004-65935", "execcontentstoreid": "004-65935.docx", "execcontentstoretype": "DOCX", "exectitle": "Case summary"}}]})
            return httpx.Response(200, content=b"<p>Generic maintenance notice.</p>", headers={"content-type": "text/html"})

        code_w, rec_w, _, _ = self.run_cli(hudoc.cmd_hudoc_text, {"itemid": "004-65935", "site": "exec"}, serve_wrong_docx)
        self.assertEqual((code_w, rec_w["identity"]), (0, "unconfirmed"))

        seen_urls.clear()

        def serve_pdf(request: httpx.Request) -> httpx.Response:
            seen_urls.append(str(request.url))
            if "query/results" in request.url.path:
                return httpx.Response(200, json={"results": [{"columns": {"execidentifier": "DH-DD(2018)536E", "execcontentstoreid": "09125948802158bd", "execcontentstoretype": "PDF", "exectitle": "Spain Action Report"}}]})
            return httpx.Response(200, content=b"%PDF-1.6\nfake", headers={"content-type": "application/pdf"})

        out, err, code = io.StringIO(), io.StringIO(), 0
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": f"{tmp}/cache"}), \
             mock.patch.object(_http, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(serve_pdf))), \
             mock.patch.object(_http, "rate_limit", return_value=True), \
             mock.patch("subprocess.run", return_value=mock.Mock(returncode=0, stderr=b"", stdout=b"Action report body text. " * 20)), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            hudoc.cmd_hudoc_text(argparse.Namespace(out=f"{tmp}/out", itemid="DH-DD(2018)536E", site="exec"))
            recs = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(recs), 2)
        self.assertTrue(recs[0]["path"].endswith(".pdf"))
        self.assertTrue(recs[1]["path"].endswith(".md"))
        self.assertIn("id=09125948802158bd", seen_urls[-1])


if __name__ == "__main__":
    unittest.main()
