"""One regression test for every false pass and false block found in review round 3."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

import httpx
from lxml import html as lxml_html

from fazan import _http, _law, applicable, boe, boe_applicable, es_sources, eu, eu_applicable, eu_articles, evidence, hudoc, passages, pdf_extract, quotes, recheck, sources, stored
from test_framework import ACT, NEW, NOW, OLD, RULE, Case, _version
from test_round2_hardening import _write_src

COURT_NOTE = "Se declara inconstitucional y nulo el apartado 1 por Sentencia del TC 7/2024. Ref. BOE-T-2024-7"
OTHER_NOTE = "Se añade por la disposición final 3.2 de la Ley Orgánica 3/2018. Ref. BOE-A-2018-16673"


class TestRound3(Case):
    def setUp(self) -> None:
        super().setUp()
        self.events = {"filed": "20230501"}

    def problems(self, answer: str, events: dict[str, str] | None = None) -> str:
        """All problems of an answer about the case, or about today's law when events is {}."""
        (self.dir / "answer.md").write_text(answer, encoding="utf-8")
        events = self.events if events is None else events
        return " | ".join(p["problem"] for p in evidence.verify(self.dir / "answer.md", events, general=not events)["problems"])

    def comparison(self, decision: str, gaps: list[str]) -> str:
        body = (
            f"{passages.SECTION}20230501 (filed)\n\n### a5 — Artículo 5 [vigente desde 20100101]\n{OLD}\n\n"
            f"{passages.SECTION}20261222 (today)\n\n### a5 — Artículo 5 [vigente desde 20240101]\n{NEW}\n\n"
            f"{passages.RULES}\n\n## BOE-A-2023-9: Ley\n\n{RULE}\n"
        )
        return _write_src(self.dir, "app.md", f"# x\n\n---\n\n{body}", {
            "kind": "comparison", "id": "BOE-A-2010-1", "article": "5", "version_or_as_of": "applicable", "edition": passages.edition("es"), "today": "20261222", "events": self.events, "decision": decision,
            "act_status": {"filed": "in_force", "today": "in_force"}, "rules_found": 1, "changing_acts": [{"id": "BOE-A-2023-9", "rules": 1}], "gaps": gaps,
            "retrieved_at": NOW,
        }).name

    def test_gap_or_rule_link_alone_does_not_excuse_the_rest_of_the_comparison(self) -> None:
        name = self.comparison("incomplete", ["one judgment unread", "another judgment unread"])
        gap, other = (applicable.gap_id(g) for g in ("one judgment unread", "another judgment unread"))
        wrong_day = self.problems(f'The law said "{NEW}" [Art. 5]({name}#{gap})\n')
        for words in ("needs a governing-date fragment", "is incomplete", other):
            self.assertIn(words, wrong_day)
        for general in (None, {}):
            rule_only = self.problems(f'"{RULE}" [Rule]({name}#rule)\n', general)
            for words in ("is incomplete", gap, other):
                self.assertIn(words, rule_only)

    def test_gap_told_in_the_same_paragraph_as_the_quotation(self) -> None:
        name = self.comparison("choose", ["one judgment unread"])
        gap = applicable.gap_id("one judgment unread")
        for links in (f"[Art. 5]({name}#filed) [open]({name}#{gap})", f"[open]({name}#{gap}) [Art. 5]({name}#filed)"):
            self.assertEqual(self.problems(f'"{OLD}" {links}\n\n"{RULE}" [Rule]({name}#rule)\n'), "")

    def test_law_page_saved_without_dates_is_refused(self) -> None:
        for i, url in enumerate((
            "https://www.boe.es/buscar/act.php?id=BOE-A-2007-20555",
            "https://www.boe.es/eli/es/rdlg/2007/11/16/1",
            "https://web.archive.org/web/2020id_/https://www.boe.es/buscar/act.php?id=BOE-A-2007-20555",
            "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32011L0083",
            "https://www.boe.es/buscar/doc.php?id=DOGC-f-2017-90456",  # a regional law
            "https://publications.europa.eu/resource/cellar/3e485e15-11bd-11e6-ba9a-01aa75ed71a1",  # the GDPR under a number that says nothing
        )):
            page = _write_src(self.dir, f"p{i}.md", f"# p\n\n---\n\n{OLD}\n", {"source_url": url, "citation_url": url, "official": True, "command": ["sources", "get", url]})
            for events in (None, {}):
                self.assertIn("so its dates and status cannot be checked", self.problems(f'"{OLD}" [copy]({page.name}#filed)\n', events), url)
        for i, (url, kind) in enumerate((("https://www.boe.es/buscar/doc.php?id=BOE-A-2019-1", "judgment"), ("https://www.coe.int/boe.es-report", "page"))):
            page = _write_src(self.dir, f"q{i}.md", f"# p\n\n---\n\n{OLD}\n", {"source_url": url, "citation_url": url, "official": True, "kind": kind})
            self.assertEqual(self.problems(f'"{OLD}" [page]({page.name})\n'), "", url)

    def test_only_the_judgment_itself_answers_for_an_annulment(self) -> None:
        """LOREG 197: one note names the amending act and the judgment, and a second judgment concerns another paragraph."""
        notes = [
            "Se declara la nulidad del apartado 1.a), en la redacción dada por la Ley Orgánica 2/2011. Ref. BOE-A-2011-1639, por Sentencia del TC 134/2025. Ref. BOE-A-2025-14587",
            "Se declara la inconstitucionalidad y nulidad del párrafo tercero, por Sentencia del TC 151/2017. Ref. BOE-A-2018-613",
        ]
        law = _write_src(self.dir, "a197.md", f"# x\n\n---\n\n### a197 — Artículo 197 [{passages.ANNULLED} or limited by a court; vigente desde 20110130]\n{OLD}\n" + "\n".join(passages.BOE_NOTE + n for n in notes) + "\n", {
            "kind": "law", "id": "BOE-A-1985-11672", "consolidated": True, "act_status": "in_force", "version_or_as_of": "20261222"}).name
        doc = lambda n, kind, ref, **more: _write_src(self.dir, n, f"# x\n\n---\n\nTexto del documento {ref} completo.\n", {"kind": kind, "id": ref, "act_status": "in_force", "consolidated": False, "rango": "", "version_or_as_of": "x", "fecha_vigencia": "20110130", **more}).name  # noqa: E731
        amending, one, two = doc("l.md", "law", "BOE-A-2011-1639"), doc("s1.md", "judgment", "BOE-A-2025-14587"), doc("s2.md", "judgment", "STC_151_2017", boe_id="BOE-A-2018-613")
        quote = f'"{OLD}" [law]({law})\n\n'
        blocked = lambda rest: self.problems(quote + rest, {}).count("cite that judgment")  # noqa: E731
        self.assertEqual(blocked(f"See [act]({amending})."), 2)
        self.assertIn("what the court decided", self.problems(quote + f'"en la redacción dada por la Ley Orgánica 2/2011" [note]({law}#annulment)', {}))
        self.assertEqual(blocked(f"See [STC]({one})."), 1)
        self.assertEqual(blocked(f"See [STC]({one}) and [STC]({two})."), 0)
        self.assertEqual(blocked(f'See [STC]({one}). "{notes[1][:95]}" [note]({law}#annulment)'), 0)

    def test_older_files_of_a_court_are_not_taken_for_laws(self) -> None:
        for title, kind in (("Pleno. Sentencia 101/2012, de 8 de mayo", "judgment"), ("Declaración del Pleno del Tribunal Constitucional 1/2004", "judgment"), ("Declaración sobre el estado de alarma", "law"), ("Ley 1/2020", "law")):
            self.assertEqual(stored.kind_of({"act_status": "in_force", "consolidated": False}, f"# {title}\n"), kind, title)
        meta = {"rango": "Declaración", "departamento": "Tribunal Constitucional"}
        self.assertEqual([boe.is_judicial(m) for m in (meta, {**meta, "departamento": "Ministerio"}, {**meta, "rango": ""})], [True, False, None])

    def test_a_rule_and_its_gap_can_share_a_paragraph(self) -> None:
        gap = "BOE-A-2025-7 on BOE-A-2010-1, Artículo 5: SE DECLARA la nulidad"
        body = "".join(f"{passages.SECTION}{day} ({name})\n\n### a5 — Artículo 5 [vigente desde {since}]\n{words}\n\n" for day, name, since, words in (("20230501", "filed", "20100101", OLD), ("20261223", "today", "20240101", NEW)))
        name = _write_src(self.dir, "app.md", f"# x\n\n---\n\n{body}{passages.RULES}\n\n{RULE}\n", {
            "kind": "comparison", "id": "BOE-A-2010-1", "article": "5", "version_or_as_of": "applicable", "edition": passages.edition("es"), "today": "20261222", "events": self.events, "decision": "choose", "rules_found": 1,
            "act_status": {"filed": "in_force", "today": "in_force"}, "changing_acts": [], "gaps": [gap]}).name
        self.assertEqual(self.problems(f'"{OLD}" [law]({name}#filed)\n\n"{RULE}" [rule]({name}#rule), still [open]({name}#{applicable.gap_id(gap)})\n'), "")

    def test_annulment_needs_the_note_about_the_judgment(self) -> None:
        art = _write_src(
            self.dir, "ann.md",
            f"# x\n\n---\n\n### ac — Artículo 58 bis [{passages.ANNULLED} or limited by a court; vigente desde 20200101]\n{OLD}\n{passages.BOE_NOTE}{COURT_NOTE}\n{passages.BOE_NOTE}{OTHER_NOTE}\n",
            {"id": "BOE-A-1985-1", "act_status": "in_force", "version_or_as_of": "20261223"},
        ).name
        quote = f'"{OLD}" [Art. 58 bis]({art})\n\n'
        self.assertIn("a court annulled part", self.problems(quote, {}))
        self.assertIn("a court annulled part", self.problems(quote + f'"{OTHER_NOTE}" [note]({art}#annulment)\n', {}))
        self.assertEqual(self.problems(quote + f'"{COURT_NOTE}" [note]({art}#annulment)\n', {}), "")
        # Citing the judgment also does, though BOE's note gives its number with another section letter; the amending act does not.
        for ref, title, kind, ok in (("BOE-A-2024-7", "Pleno. Sentencia 7/2024", "Sentencia", True), ("BOE-A-2018-16673", "Ley Orgánica 3/2018", "Ley Orgánica", False)):
            doc = _write_src(self.dir, f"{ref}.md", f"# {title}\n\n---\n\n{RULE}\n", {
                "id": ref, "consolidated": False, "act_status": "in_force", "amended": False, "rango": kind, "fecha_vigencia": "20100101", "version_or_as_of": "diario_original",
            }).name
            self.assertEqual("a court annulled part" in self.problems(quote + f'"{RULE}" [doc]({doc})\n', {}), not ok, ref)

    def test_judgment_published_in_boe_is_not_legislation(self) -> None:
        judgment = _write_src(self.dir, "stc.md", f"# Pleno. Sentencia 76/2019, de 22 de mayo\n\n---\n\n{RULE}\n", {
            "id": "BOE-A-2019-9548", "consolidated": False, "act_status": "unknown", "rango": "Sentencia", "version_or_as_of": "diario_original",
        }).name
        for frag in ("", "#case"):
            self.assertEqual(self.problems(f'"{RULE}" [STC 76/2019]({judgment}{frag})\n'), "")

    def test_the_law_of_another_country_is_told_to_have_no_checked_date(self) -> None:
        page = _write_src(self.dir, "uk.md", f"# x\n\n---\n\n{OLD}\n", {"kind": "page", "official": True, "citation_url": "https://www.legislation.gov.uk/ukpga/2015/15/section/9"}).name
        answer = self.dir / "answer.md"
        answer.write_text(f'"{OLD}" [s 9]({page})\n', encoding="utf-8")
        self.assertEqual(evidence.verify(answer, {"sold": "20200101"})["dates_not_checked"], [page])
        self.assertEqual(evidence.verify(answer, {}, general=True)["dates_not_checked"], [])

    def test_a_first_wording_with_later_changes_is_not_todays_law(self) -> None:
        text = _write_src(self.dir, "act.md", f"# x\n\n---\n\n{OLD}\n", {
            "celex": "32012R0001", "lang": "ENG", "act_status": "in_force", "amended": True, "requested_as_of": _law._today8(), "language_fallback": None, "corrigenda": [], "unmerged_changes": ["32015R0002"],
        }).name
        self.assertIn("quote the act that made them (32015R0002)", self.problems(f'"{OLD}" [act]({text})\n', {}))

    def test_text_of_a_pdf_keeps_everything_known_about_the_download(self) -> None:
        pdf = _write_src(self.dir, "act.pdf", "%PDF-1.4 x", {
            "celex": "32022R1925", "lang": "ENG", "act_status": "in_force", "amended": False, "requested_as_of": "20260601", "language_fallback": None,
            "corrigenda": [{"celex": "32022R1925R(02)", "date": "2026-05-01", "langs": ["ENG"], "listed_in_text": False}],
        })
        sha = stored.load_manifest(self.dir)["act.pdf"]["sha256"]
        text = _write_src(self.dir, "act.md", f"# x\n\n---\n\n{OLD}\n", {"source_url": f"file://{pdf}", "source_sha256": sha, "derived_from": "act.pdf"}).name
        self.assertIn("corrigendum 32022R1925R(02)", self.problems(f'"{OLD}" [act]({text})\n', {}))

    def test_earlier_eu_amendment_with_unreadable_versions_or_a_delay_is_never_the_same(self) -> None:
        act = "Article 1\nEntry into force\nIt shall enter into force in 2013."
        rule = "Article 1\nEntry into force\nIt shall enter into force in 2019."
        texts = {"32019R0001": rule}
        newer = [{"cons_celex": "02019R0001-20230101", "date": "2023-01-01"}, {"cons_celex": "02019R0001-20190101", "date": "2019-01-01"}]
        cases = {
            "newest unreadable": (newer, {**texts, "02019R0001-20190101": rule}, "incomplete"),
            "wording of the event unreadable": (newer[:1], {"02019R0001-20230101": rule}, "incomplete"),
            "relative delay": ([], {**texts, "32019R0001": "Article 1\nEntry into force\nIt shall apply 24 months after entry into force."}, "choose"),
            "read in full": (newer, {**texts, "02019R0001-20190101": rule, "02019R0001-20230101": rule}, "same"),
        }
        for name, (versions, readable, wanted) in cases.items():
            with (
                mock.patch("fazan.eu._eu_consolidated_versions", side_effect=lambda c, v=versions: v if c == "32019R0001" else [{"cons_celex": "02012R1215-20190101", "date": "2019-01-01"}]),
                mock.patch("fazan.eu._eu_act_status", return_value=("in_force", "", "2011-10-25")),
                mock.patch("fazan.eu._eu_corrigenda", return_value=[]),
                mock.patch("fazan.eu._eu_amended", side_effect=lambda c, until="", n=name: c == "32019R0001" and n != "relative delay"),
                mock.patch("fazan.eu_applicable._eu_changing_acts", return_value=[{"c": "32019R0001", "p": "x_amends_x", "entry": "2019-01-01", "earlier": "yes"}]),
                mock.patch("fazan.eu._eu_text", side_effect=lambda c, *_, t=readable: act if "2012R1215" in c else t.get(c)),
                mock.patch("fazan.eu._eu_page", return_value=None),
            ):
                r = self.run_law("eu", "applicable", "32012R1215", "--event", "a=2020-01-01")
            self.assertEqual(r["decision"], wanted, (name, r["gaps"]))

    def test_no_lock_no_write(self) -> None:
        with mock.patch.object(_http.os, "open", side_effect=PermissionError(13, "Permission denied")), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            _http.write_artifact(self.dir, "new.md", "x", kind="page", source_url="https://example.org", retrieved_at=NOW)
        self.assertEqual([p.name for p in self.dir.iterdir() if "new.md" in p.name], [])

    def test_a_pdf_read_in_part_gives_no_text(self) -> None:
        err = io.StringIO()
        with mock.patch.object(_law.subprocess, "run", return_value=subprocess.CompletedProcess([], 3, b"half of the act", b"broken xref")), contextlib.redirect_stderr(err):
            self.assertEqual(_law.pdf_text(b"%PDF-1.4 x"), "")
        self.assertIn("broken xref", err.getvalue())

    @mock.patch("fazan._http.time.sleep", new=lambda seconds: None)  # the pause before a second try
    def test_unreadable_earlier_eu_amendment_is_told(self) -> None:
        def rules(celex: str, *_: object, **__: object) -> tuple[list[str], dict[str, bool], list[str]]:
            return (["### x Article 9\nEntry into force"], {}, []) if celex == "32012R1215" else ([], {f"{celex}: any wording at all": True}, [])  # the flag decides, not the words

        with (
            mock.patch("fazan.eu._eu_consolidated_versions", return_value=[{"cons_celex": "02012R1215-20190101", "date": "2019-01-01"}]),
            mock.patch("fazan.eu._eu_act_status", return_value=("in_force", "", "2011-10-25")),
            mock.patch("fazan.eu_applicable._eu_changing_acts", return_value=[{"c": "32019R0001", "p": "x_amends_x", "entry": "2019-01-01", "earlier": "yes"}]),
            mock.patch("fazan.eu_applicable._eu_rules", side_effect=rules),
            mock.patch("fazan.eu._eu_text", return_value="Article 1\nx"),
            mock.patch("fazan.eu._eu_page", return_value=None),
        ):
            r = self.run_law("eu", "applicable", "32012R1215", "--event", "a=2020-01-01")
        self.assertEqual(r["decision"], "incomplete")
        self.assertIn("32019R0001", r["gaps"][0])

    def test_newest_record_describes_the_file_that_is_there(self) -> None:
        """The first writer is held just before its record is written, while a second one writes the same file."""
        waiting, go, real = threading.Event(), threading.Event(), _http.now_iso

        def slow() -> str:
            if threading.current_thread().name == "first":
                waiting.set()
                go.wait(5)
            return real()

        def write(text: str) -> None:
            _http.write_artifact(self.dir, "same.md", text, kind="page", source_url="https://example.org", retrieved_at=NOW)

        with mock.patch.object(_http, "now_iso", slow), contextlib.redirect_stdout(io.StringIO()):
            first = threading.Thread(target=write, args=("A",), name="first")
            first.start()
            waiting.wait(5)
            write("B")
            go.set()
            first.join()
        self.assertEqual(evidence.read_source(Path(self.dir) / "same.md")[0], "A")

    def test_recheck_on_a_later_day_finds_the_same_law_unchanged(self) -> None:
        act = '<texto><bloque id="a5" titulo="Artículo 5">{}</bloque><bloque id="a9" titulo="Artículo 9" fecha_caducidad="20150701">{}</bloque></texto>'
        version = '<version fecha_publicacion="{0}" fecha_vigencia="{0}" id_norma="BOE-A-2010-1"><p>' + OLD + "</p></version>"
        xml = act.format(version.format("20100101") + version.format("20990101"), version.format("20100101")).encode()
        for argv in (["boe", "text", "BOE-A-2010-1"], ["boe", "text", "BOE-A-2010-1", "--as-of", "2026-12-22"]):
            with mock.patch("fazan.boe._boe_get", return_value=(xml, "https://www.boe.es/x", NOW)), mock.patch.object(sys, "argv", ["law", *argv]):
                name = Path(self.run_law(*argv)["path"]).name
                body, record = evidence.read_source(self.dir / name)
                record = {**record, "asked_at": "2026-12-22T10:00:00Z"}
                with mock.patch("fazan._law._today8", lambda: "20261230"):
                    again = recheck.fresh_command(record)[1:]
                    new = self.run_law(*again)
                    state = recheck._compare(record, [OLD], body, "", prefetched=_http.Call([new]))
            self.assertEqual(state["state"], "same", state)

    def test_single_quotation_marks_and_headings_are_checked(self) -> None:
        file = _write_src(self.dir, "x.md", f"# x\n\n---\n\n{OLD}\nThe applicants' rights and the states' duties are balanced here.\n", {"kind": "document"}).name
        false = OLD.replace("seis", "nueve")
        for text in (f"‘{false}’ [x]({file})", f"'{false}' [x]({file})", f'## The law says "{false}"\n\nSee [x]({file})', f'## The law says "{false}"\nSee [x]({file})'):
            self.assertIn("not found word for word", self.problems(text), text)
        for text in (f"‘{OLD}’ [x]({file})", f'## The law says "{OLD}"\n\nSee [x]({file})', f"## Plain title\n\nThe applicants' rights are balanced against the states' duties [x]({file})", f"‘applicants’ rights’ [x]({file})".replace("s’ ", "s' ")):
            self.assertEqual(self.problems(text), "", text)

    def test_sentence_kept_by_a_later_wording_can_be_quoted_for_either_date(self) -> None:
        body = "".join(
            f"{passages.SECTION}{day} ({name})\n\n### a5 — Artículo 5 [vigente desde {since}]\n{changed}\n{RULE}\n\n"
            for day, name, since, changed in (("20230501", "filed", "20100101", OLD), ("20261223", "today", "20240101", NEW))
        )
        name = _write_src(self.dir, "app.md", f"# x\n\n---\n\n{body}{passages.RULES}\n", {
            "kind": "comparison", "id": "BOE-A-2010-1", "article": "5", "version_or_as_of": "applicable", "edition": passages.edition("es"), "today": "20261223", "events": self.events, "decision": "same", "rules_found": 0,
            "act_status": {"filed": "in_force", "today": "in_force"}, "changing_acts": [], "gaps": [],
        }).name
        for frag in ("filed", "today"):
            self.assertEqual(self.problems(f'"{RULE}" [Art. 5]({name}#{frag})\n'), "", frag)
        self.assertIn("not of 20261223", self.problems(f'"{OLD}" [Art. 5]({name}#today)\n'))

    def test_skipped_words_may_not_join_two_eu_articles(self) -> None:
        body = f"Article 1\nScope\n{OLD}\nMore text.\nArticle 2\nOther\n{RULE}"
        with self.assertRaises(evidence.Problem):
            quotes.locate(body, f"{OLD} [...] {RULE}")
        self.assertEqual(quotes.locate(body, "El plazo para resolver el recurso [...] More text.".replace("More text.", "meses desde su presentacion.")), 2)

    def test_cpt_report_of_another_country_and_year_is_not_confirmed(self) -> None:
        text = "CPT/Inf (2021) 27 Report to the Spanish Government on the visit to Spain carried out by the CPT from 14 to 28 September 2020"
        self.assertEqual(hudoc._exec_cpt_identity("p-esp-20200914-en", "", text), "confirmed")
        self.assertEqual(hudoc._exec_cpt_identity("p-fra-20201201-en", "", text), "unconfirmed")

    def test_forbidden_redirect_never_opens_the_browser(self) -> None:
        args = argparse.Namespace(url="https://open.example/doc", out=str(self.dir), expect=None, lang="ENG")
        answer = (200, b"<html>x</html>", {_http.RETRIEVED_AT: NOW, "content-type": "text/html"}, "https://www.poderjudicial.es/search/indexAN.jsp")
        with (
            mock.patch.object(sources, "cached_get", return_value=answer), mock.patch.object(sources, "_robots_allow", return_value=True),
            mock.patch.object(sources, "rate_limit", return_value=True), mock.patch.object(sources, "_headless") as browser,
            contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop,
        ):
            sources.cmd_get(args)
        self.assertEqual(stop.exception.code, _http.EXIT_UPSTREAM)
        browser.assert_not_called()

    def test_scorer_wants_a_real_quotation(self) -> None:
        from evals.score import quoted

        text = "Se declara la nulidad del artículo 101 del Reglamento. Véase la página 1010 del Diario."
        self.assertTrue(quoted(text, "la nulidad del artículo 101 del", r"\b101\b"))
        for quote in ("101", "Véase la página 101", "Véase la página 1010 del Diario"):
            self.assertFalse(quoted(text, quote, r"\b101\b"), quote)

    # -- the final check of the round; the numbers are those of its findings

    def eu(self, changing: dict[str, str], *, event: str = "20160101", versions: dict[str, list[dict[str, str]]] | None = None, texts: dict[str, str] | None = None, article: str = "1", **events: str) -> dict:
        """`fazan law eu applicable` on an act changed by 32014L0052 before the event."""
        texts = {"02011L0092-20140515": "Article 1\nScope\nOne wording.\nArticle 2\nEntry into force\nIt shall enter into force in 2012.", **changing, **(texts or {})}
        versions = {"32011L0092": [{"cons_celex": "02011L0092-20140515", "date": "2014-05-15"}], **(versions or {})}
        argv = ["eu", "applicable", "32011L0092", "--article", article, "--event", f"facts={event}"]
        for name, day in events.items():
            argv += ["--event", f"{name}={day}"]
        with (
            mock.patch("fazan.eu._eu_consolidated_versions", side_effect=lambda c: versions.get(c, [])),
            mock.patch("fazan.eu._eu_act_status", return_value=("in_force", "", "2011-12-13")),
            mock.patch("fazan.eu._eu_corrigenda", return_value=[]),
            mock.patch("fazan.eu._eu_page", return_value=None),
            mock.patch("fazan.eu._eu_amended", side_effect=lambda c, until="": c in versions and c != "32011L0092"),
            mock.patch("fazan.eu_applicable._eu_changing_acts", return_value=[{"c": c, "p": "x_amends_x", "entry": "2014-05-15", "earlier": "yes"} for c in changing]),
            mock.patch("fazan.eu._eu_text", side_effect=lambda c, *_: texts.get(c)),
        ):
            return self.run_law(*argv)

    def test_1_untitled_transition_of_an_amending_act_is_never_dropped(self) -> None:
        amends = "Article 1\nDirective 2011/92/EU is amended as follows:\nArticle 4 is replaced by the following:\nArticle 4a\nNew words.\n"
        end = "Article {}\nThis Directive shall enter into force on the twentieth day following that of its publication.\nArticle {}\nThis Directive is addressed to the Member States.\nDone at Strasbourg, 16 April 2014."
        rules = (
            "Projects in respect of which the determination was initiated before 16 May 2017 shall be subject to the obligations prior to its amendment by this Directive.",
            "Goods already on the shelves need no new label until 1 June 2017.",  # no known word announces this one
        )
        for rule in rules:
            r = self.eu({"32014L0052": amends + f"Article 2\n{rule}\n" + end.format(3, 4)})
            self.assertEqual(r["decision"], "choose", rule)
            self.assertIn(rule, Path(r["path"]).read_text(encoding="utf-8"))
        for harmless in ("", "Article 2\nReview\nThe Commission shall report by 16 May 2019 on the application of this Directive.\n"):
            r = self.eu({"32014L0052": amends + harmless + end.format(*((3, 4) if harmless else (2, 3)))})
            self.assertEqual((r["decision"], r["gaps"]), ("same", []), harmless)
            self.assertIn("32014L0052", r["notes"][0])

    def test_the_article_compared_is_one_of_the_act_and_whole(self) -> None:
        text = "Article 1\nAct X is amended as follows:\n(1) Article 6 is replaced by the following:\nArticle 2\nWicks\nA wick shall be long.\n(2) Annex I is deleted.\n{}Article {}\nEntry into force\nIt shall enter into force in 2012.\nDone at Brussels, 1 May 2010."
        r = self.eu({}, texts={"02011L0092-20140515": text.format("", 2)})
        body = Path(r["path"]).read_text(encoding="utf-8").partition(passages.RULES)[0]
        self.assertNotIn("also prints articles", " ".join(r["gaps"]))
        self.assertIn("(2) Annex I is deleted.", body)

        r = self.eu({}, texts={"02011L0092-20140515": text.format("", 2)}, article="2")
        self.assertEqual(r["gaps"], [])
        self.assertIn("It shall enter into force in 2012.", Path(r["path"]).read_text(encoding="utf-8").partition(passages.RULES)[0])
        r = self.eu({}, texts={"02011L0092-20140515": text.format("", 2).replace("the following:", "other words.")}, article="2")
        self.assertIn("which words are article 2 of this one is not certain", " ".join(r["gaps"]))
        self.assertNotIn("A wick shall be long.", Path(r["path"]).read_text(encoding="utf-8").partition(passages.RULES)[0])

    def test_where_an_article_stands(self) -> None:
        def words(text: str, number: str) -> str:
            found = eu_articles.find_article(text, number)
            self.assertIsNotNone(found, number)
            self.assertEqual((found.twin, found.inside), (None, ""), number)
            return "\n".join(text.splitlines()[found.start : found.end])

        end = "Done at Brussels, 1 May 2020."
        for heading in ("SECTION 4\nRight to object", "CHAPTER II\nJURISDICTION\nSection 1\nGeneral provisions"):
            act = f"Article 1\nScope\nOne.\nArticle 2\nData\nTwo.\n{heading}\nArticle 3\nObjecting\nThree.\n{end}"
            self.assertEqual(words(act, "2"), "Article 2\nData\nTwo.", heading)
        inserted = f"Article 1\nScope\nOne.\nArticle 1a\nMore\nOne a.\nArticle 2\nEntry\nTwo.\n{end}"
        self.assertEqual((words(inserted, "1"), words(inserted, "1a")), ("Article 1\nScope\nOne.", "Article 1a\nMore\nOne a."))
        # An act that writes another article into an older act, between its own 1 and 2.
        amending = f"Article 1\nAct X is amended:\nArticle 5 is replaced:\nArticle 6\nInserted\nSix.\n;\n(2) more of article 1;\nArticle 2\nEntry into force\nTwo.\n{end}"
        self.assertIn("(2) more of article 1;", words(amending, "1"))
        self.assertEqual(words(amending, "2"), "Article 2\nEntry into force\nTwo.")
        self.assertEqual(eu_articles.find_article(amending, "6").inside, "1")
        self.assertIsNone(eu_articles.find_article(amending, "7"))
        self.assertEqual((list(eu_articles.act_articles(amending)), list(eu_articles.act_articles(inserted))), (["1", "2"], ["1", "1a", "2"]))

    def test_articles_written_into_another_act_are_never_those_of_this_one(self) -> None:
        end = "Article 3\nEntry into force\nNow.\nDone at Brussels, 1 May 2020."

        def own(text: str) -> dict[str, str]:
            lines = text.splitlines()
            return {n: " ".join(lines[a:b]) for n, (a, b) in eu_articles.act_articles(text).items()}

        quoting = f"Article 1\nKites\n(1) Article 5 is replaced by:\nArticle 5\nTails\nLong.\nArticle 2\nLamps\n(1) Article 2 is replaced by:\nArticle 2\nWicks\nShort.\n(2) Annex I goes.\n{end}"
        self.assertEqual(own(quoting), {"1": "Article 1 Kites (1) Article 5 is replaced by: Article 5 Tails Long.", "2": "Article 2 Lamps (1) Article 2 is replaced by: Article 2 Wicks Short. (2) Annex I goes.",
                                        "3": "Article 3 Entry into force Now."})
        unmarked = quoting.replace("replaced by:", "replaced.")
        found = {n: eu_articles.find_article(unmarked, n) for n in "123"}
        self.assertEqual([f.sure for f in found.values()], [False, False, True])
        self.assertIsNotNone(found["1"].or_end)
        self.assertIsNotNone(found["2"].twin)

        # The quotation marks say where a quotation of several articles ends. One that is never closed hides no article of the act.
        for close in ("’;", "’.", ""):
            marked = f"Article 1\nKites\nReplaced:\n‘Article 2\nTails\nA ‘tail’;\nArticle 3\nWings\nWide.{close}\nArticle 2\n‘Lamps’\nReplaced:\n‘Article 9\nWicks\nShort.’\n{end}"
            self.assertEqual({n: w[:22] for n, w in own(marked).items()}, {"1": "Article 1 Kites Replac", "2": "Article 2 ‘Lamps’ Repl", "3": "Article 3 Entry into f"}, close)
            self.assertIn("Wide.", own(marked)["1"])

        for name in ("6a", "1a"):
            inserting = f"Article 1\nKites\n(1) These Articles are inserted:\nArticle {name}\nTails\nLong.\nArticle 1b\nWings\nWide.\n(2) Annex I goes.\nArticle 2\nLamps\nLit.\n{end}"
            self.assertEqual(list(own(inserting)), ["1", "2", "3"], name)
            self.assertIn("(2) Annex I goes.", own(inserting)["1"])
            self.assertEqual(eu_articles.find_article(inserting, name).inside, "1")

    def test_what_stands_below_an_act_has_articles_of_its_own(self) -> None:
        act, other = "Article 1\nKites\nOne.\nArticle 2\nEntry\nTwo.", "Article 1\nA\nX.\nArticle 2\nB\nY.\nArticle 3\nC\nZ."
        for between in ("Done at Brussels, 1 May 2020.\nANNEX\nAGREEMENT", "ANNEX I\nRules", "### CORRIGENDUM 1", "### Footnotes"):
            text = f"{act}\n{between}\n{other}\nDone at Geneva, 1 April 2020."
            with self.subTest(between):
                self.assertEqual(eu_articles.act_articles(text), {"1": (0, 3), "2": (3, 6)})
                self.assertIsNone(eu_articles.find_article(text, "3"))
        named = f"Article 1\nKites\nOne.\nANNEX I\nis replaced.\nArticle 2\nEntry\nTwo.\n{other}"
        self.assertIn("2", eu_articles.act_articles(named))

    def test_a_quotation_is_looked_up_in_the_article_of_the_act(self) -> None:
        body = "Article 1\nKites\n(1) Article 6 is replaced by:\nArticle 6\nTails\nLong.\n(2) Annex I goes.\nArticle 2\nEntry\nNow.\nDone at Brussels, 1 May 2020."
        for line, article in ((6, "1"), (9, "2")):
            self.assertEqual(recheck.standing(body, line)["provision"], article)
            compared = {"id": "32030L0001", "celex": "32030L0001", "article": article, "kind": "comparison"}
            self.assertEqual(evidence.same_provision(("", compared), body, {"id": "32030L0001", "celex": "32030L0001", "kind": "law"}, line), "")

    def test_1_own_articles_of_an_act_that_inserts_others(self) -> None:
        text = "Article 1\nAct X is amended:\nArticle 9a\nInserted\nArticle 9b\nInserted\nArticle 2\nOwn rule.\nArticle 3\nEntry\nDone at Brussels, 1 May 2020.\nANNEX\nArticle 1\nArticle 1\nArticle 12\nArticle 11"
        self.assertEqual(list(eu_articles.own_articles(text)), ["1", "2", "3"])
        table = "Article 1\nScope\nx\nArticle 2\nEntry into force\nx\nArticle 3\nRepeal\nx\nANNEX\nArticle 1\nArticle 1\n—\nArticle 2\nThe end"
        self.assertEqual(list(eu_articles.own_articles(table)), ["1", "2", "3"])
        self.assertNotIn("The end", eu_articles.own_articles(table)["3"])
        rule = "The Regulation shall apply to applications filed after its entry into force."
        long = "Article 1\nAct Y is amended as follows:\n" + "word\n" * 4000 + rule
        self.assertIn(long, eu_applicable._printed("X", "1", long))  # never shortened
        for limit in ("AIFMs managing AIFs constituted before 15 April 2024 shall be deemed to comply.", "For the first three years of the application of the measures, undertakings may explain."):
            self.assertEqual(list(eu_articles.rule_articles(f"Article 1\nAct Y is amended as follows:\n{limit}\nArticle 2\nScope\nx")), ["1"], limit)

    def test_2_annulment_words_must_tell_one_judgment_from_another(self) -> None:
        notes = [f"Se declara la inconstitucionalidad y nulidad del {part} por Sentencia del TC {n}/2024. Ref. BOE-A-2024-{n}" for part, n in (("parrafo tercero", 7), ("parrafo segundo", 8))]
        law = _write_src(self.dir, "act.md", f"# x\n\n---\n\n### a5 — Artículo 5 [{passages.ANNULLED}; vigente desde 20100101]\n{OLD}\n" + "\n".join(passages.BOE_NOTE + n for n in notes) + "\n", {
            "id": "BOE-A-2010-1", "consolidated": True, "act_status": "in_force", "version_or_as_of": "20261222", "retrieved_at": NOW,
        }).name
        text = f'"{OLD}" [Art. 5]({law})\n\n'
        self.assertIn("the number or date of its judgment", self.problems(text + f'"Se declara la inconstitucionalidad y nulidad del parrafo" [note]({law}#annulment)', {}))
        one = f'"{notes[0]}" [note]({law}#annulment)'
        self.assertIn("8/2024", self.problems(text + one, {}))
        self.assertEqual(self.problems(text + one + f'\n\n"{notes[1]}" [note]({law}#annulment)', {}), "")

    def test_2_judgment_between_two_dates_is_told_for_both(self) -> None:
        version = '<version fecha_publicacion="{0}" fecha_vigencia="{0}" id_norma="{1}"><p>' + OLD + "</p>{2}</version>"
        act = (
            '<texto><bloque id="a5" titulo="Artículo 5">' + version.format("20100101", "BOE-A-2010-1", "")
            + version.format("20240201", "BOE-A-2024-7", f"<blockquote><p>{COURT_NOTE}</p></blockquote>") + "</bloque></texto>"
        ).encode()
        r, text = self.compare([("BOE-T-2024-7", "SE DECLARA", "la nulidad")], act)
        self.assertEqual((r["decision"], text.count(passages.SECTION)), ("same", 2))
        name, gaps = Path(r["path"]).name, " ".join(f"[open]({Path(r['path']).name}#{applicable.gap_id(g)})" for g in r["gaps"])
        for date in ("filed", "today"):  # a court can annul a wording from the start, so its note counts for the older date too
            self.assertIn("a court annulled part", self.problems(f'"{OLD}" [5]({name}#{date})\n\n{gaps}'), date)
            self.assertEqual(self.problems(f'"{OLD}" [5]({name}#{date})\n\n{gaps}\n\n"{COURT_NOTE}" [note]({name}#annulment)'), "", date)

    def test_3_headings_and_single_quotes_hide_nothing(self) -> None:
        file = _write_src(self.dir, "x.md", f"# x\n\n---\n\n{OLD}\n", {"kind": "document"}).name
        for text in (f'## "999999999"\n\n[x]({file})', f"'999999999'\n[x]({file})", f"'This isn't what the document says' [x]({file})", f"'The applicants' rights are all gone' [x]({file})", f'[x]({file})\n\n## "999999999"'):
            self.assertRegex(self.problems(text), "not found word for word|has no citation", text)
        gap = self.comparison("incomplete", ["one judgment unread"])
        self.assertIn("is incomplete", self.problems(f'## [comparison]({gap})\n\n"{OLD}" [x]({file})'))

    def test_4_a_correction_beside_the_act_does_not_save_the_wrong_words(self) -> None:
        wrong, right = "It shall apply from 1 July 2026 in every Member State.", "It shall apply from 2 August 2026 in every Member State."
        act = _write_src(self.dir, "act.md", f"# x\n\n---\n\nArticle 1\nApplication\n{wrong}\n", {
            "celex": "32022R1925", "lang": "ENG", "act_status": "in_force", "amended": False, "requested_as_of": None, "language_fallback": None,
            "corrigenda": [{"celex": "32022R1925R(02)", "date": "2026-05-01", "langs": ["ENG"], "listed_in_text": False}],
        }).name
        fix = _write_src(self.dir, "fix.md", f"# x\n\n---\n\nfor:\n'{wrong}'\nread:\n'{right}'\n", {"celex": "32022R1925R(02)", "lang": "ENG", "act_status": "not_applicable"}).name
        for links in (f"[act]({act}) [fix]({fix})", f"[fix]({fix}) [act]({act})"):
            self.assertIn("a corrigendum replaced", self.problems(f'"{wrong}" {links}', {}))
        self.assertEqual(self.problems(f'First "{wrong}" [fix]({fix}), now "{right}" [fix]({fix}).', {}), "")
        new = _write_src(self.dir, "new.md", f"# x\n\n---\n\nArticle 1\nApplication\n{right}\n", {
            "celex": "02022R1925-20260601", "lang": "ENG", "act_status": "in_force", "requested_as_of": "20261222", "language_fallback": None, "corrigenda": [], "retrieved_at": NOW,
        }).name  # the consolidated act no longer holds the wrong words, so only the correction does
        self.assertIn("a corrigendum replaced", self.problems(f'"{wrong}" [act]({new}) [fix]({fix})', {}))
        self.assertEqual(self.problems(f'First "{wrong}" [fix]({fix}), now "{right}" [act]({new}).', {}), "")
        self.assertEqual(self.problems(f'"2026 in every Member State" [act]({act}) [fix]({fix})', {}), "")  # both wordings say that

    def test_4_only_changed_words_are_wrong(self) -> None:
        pair = [("Member States shall apply this Act from 1 July 2026 at the latest", "Member States shall apply this Act from 2 August 2026 at the latest")]
        for fine in ("Member States shall apply this Act", "2026 at the latest", "so that Member States shall apply this Act"):
            quotes.not_corrected(fine, pair)
        for bad in ("apply this Act from 1 July 2026", "from 1 July 2026 at the latest. The Commission", "Member States shall apply this Act [...] 1 July 2026 at the latest"):
            with self.assertRaises(quotes.Superseded):
                quotes.not_corrected(bad, pair)

    def test_5_each_quotation_is_checked_for_the_date_of_its_own_link(self) -> None:
        name = self.comparison("choose", [])
        rule = f'\n\n"{RULE}" [Rule]({name}#rule)'
        link = {d: f"[5]({name}#{d})" for d in ("filed", "today")}
        shapes = (
            '"{0}" {1} and "{2}" {3}.', '"{0}" ({1}); "{2}" ({3}).', '{1}: "{0}". {3}: "{2}"', 'As {1} had it, "{0}"; since then "{2}" ({3})', "{1} says «{0}», while {3} says «{2}»",
            "- {1}: '{0}'\n- {3}: '{2}'", "> {0}\n{1}\n\n> {2}\n{3}", '## {1}\n"{0}"\n\n## {3}\n\n"{2}"',
        )
        words = {"filed": OLD, "today": NEW}
        for shape in shapes:
            for a, b in (("filed", "today"), ("today", "filed")):
                for x, y in ((OLD, NEW), (NEW, OLD), (OLD, OLD), (NEW, NEW)):
                    found = self.problems(shape.format(x, link[a], y, link[b]) + rule)
                    self.assertEqual(not found, (x, y) == (words[a], words[b]), (shape, a, b, x, y, found))
        for links in (f"{link['today']} {link['filed']}", f"{link['filed']} {link['today']}", f"[5]({name}#today,filed)", f"[5]({name}#filed,today)"):
            self.assertIn("not of 20230501", self.problems(f'"{NEW}" {links}{rule}'), links)
        self.assertEqual(self.problems(f'"{NEW}" {link["today"]} "{RULE}" [Rule]({name}#rule)'), "")

    def test_5_words_of_one_version_beside_the_link_to_another(self) -> None:
        self.comparison("same", [])
        texts = [
            _write_src(self.dir, f"v{day}.md", f"# x\n\n---\n\n### a5 — Artículo 5 [vigente desde {since}]\n{words}\n", {"id": "BOE-A-2010-1", "consolidated": True, "act_status": "in_force", "version_or_as_of": day, "retrieved_at": NOW}).name
            for day, since, words in (("20230501", "20100101", OLD), ("20261222", "20240101", NEW))
        ]
        self.assertEqual(self.problems(f'"{OLD}" [then]({texts[0]}#filed) and "{NEW}" [now]({texts[1]}#today)'), "")
        then, now, wrong = f"[then]({texts[0]}#filed)", f"[now]({texts[1]}#today)", "the link beside them"
        self.assertIn(wrong, self.problems(f'"{NEW}" {then} and "{OLD}" {now}'))
        for answer in (f'"{NEW}" {then} {now}', f'In 2023, "{NEW}" {then}. Compare {now}.', f'"{NEW}" {then}. Today, "tres meses desde su presentacion" {now}.', f'{then} says "{NEW}". {now} says the same.'):
            self.assertIn(wrong, self.problems(answer), answer)
        for answer in (f'"{NEW}" {now}. The {then} version did not.', f'The {then} version differs. Today: "{NEW}" {now}.', f'"{OLD}" {then}. Compare {now}.'):
            self.assertEqual(self.problems(answer), "", answer)

    def test_words_of_a_rule_do_not_excuse_the_date_link_beside_them(self) -> None:
        name = self.comparison("choose", [])
        text = (self.dir / name).read_text(encoding="utf-8").partition("---\n\n")[2] + f"\n### BOE-A-2023-9 a1\n{NEW}\n"
        record = {k: v for k, v in stored.load_manifest(self.dir)[name].items() if k not in ("file", "path", "sha256", "bytes")}
        _write_src(self.dir, name, f"# x\n\n---\n\n{text}", record)
        for gap in (" ", "\n\n"):
            self.assertIn("not of 20230501", self.problems(f'It said "{NEW}" [5]({name}#filed).{gap}For older cases, "{RULE}" [rule]({name}#rule).'), repr(gap))

    def test_every_link_of_an_answer_is_read_or_refused(self) -> None:
        name = self.comparison("same", ["one judgment unread"])
        for answer in (f'See [x]({name} "Article 5")', f"See [x](<{name}>)"):
            self.assertIn("open gap", self.problems(answer), answer)
        definitions = (f"[c]: {name}", f"[C]: <{name}> 'x'", f"[c]:{name} (Art. 5)", f"[c]:\n  {name.replace('.', '%2E')}", f"[c]: {name.replace('.', chr(92) + '.')}", f"> [c]: {name}", f"- [c\nd]: {name.replace('.', '%2E')}")
        for answer in (*(f"See [the comparison][c].\n\n{d}" for d in definitions), f"See [[2023]]({name})", f'See <a href="{name}">x</a>'):
            self.assertIn("cannot be read", self.problems(answer), answer)
        units, _ = quotes.parse_units(f'Text[^1].\n\n[^1]: See "{OLD}" [x]({name})')
        self.assertEqual([u.quotes for u in units], [[(OLD.strip("."), False)]])  # a footnote is text, not the target of a link

        self.assertEqual(quotes.unread_links("See [the site][s].\n\n[s]: https://www.boe.es/\n\n[Article 5](x.md): words. [^1]\n\n[^1]: A note."), [])

    def test_second_judgment_that_says_the_same_has_to_be_told(self) -> None:
        second = "En el mismo sentido, la Sentencia del TC 137/2010, de 16 de diciembre. Ref. BOE-A-2011-1000"
        name = _write_src(self.dir, "a5.md", f"# x\n\n---\n\n### a5 — Artículo 5 [{passages.ANNULLED}; vigente desde 20100101]\n{OLD}\n{passages.BOE_NOTE}{COURT_NOTE}\n{passages.BOE_NOTE}{second}\n", {
            "kind": "law", "id": "BOE-A-2010-1", "consolidated": True, "act_status": "in_force", "version_or_as_of": "20261222", "retrieved_at": NOW}).name
        answer = f'"{OLD}" [5]({name})\n\n"{COURT_NOTE}" [note]({name}#annulment)'
        self.assertIn("137/2010", self.problems(answer, {}))
        self.assertEqual(self.problems(f'{answer}\n\n"{second}" [note]({name}#annulment)', {}), "")

    def test_a_correction_in_another_language_corrects_nothing(self) -> None:
        act = _write_src(self.dir, "act.md", "# x\n\n---\n\nArtículo 1\nSe aplicará a partir del 1 de julio de 2026\n", {
            "kind": "law", "celex": "32022R1925", "lang": "SPA", "act_status": "in_force", "amended": False, "requested_as_of": None, "language_fallback": None,
            "corrigenda": [{"celex": "32022R1925R(02)", "date": "2025-10-14", "langs": ["ENG", "SPA"], "listed_in_text": False}]}).name
        for lang, for_, read, told in (("ENG", "1 July 2026", "2 August 2026", "is cited in ENG"), ("SPA", "1 de julio de 2026", "2 de agosto de 2026", "a corrigendum replaced")):
            fix = _write_src(self.dir, f"fix{lang}.md", f"# x\n\n---\n\nfor:\n'{for_}'\nread:\n'{read}'\n", {"kind": "corrigendum", "celex": "32022R1925R(02)", "lang": lang, "act_status": "not_applicable"}).name
            self.assertIn(told, self.problems(f'"Se aplicará a partir del 1 de julio de 2026" [1]({act})\n\n[fix]({fix})', {}))

    def test_comparison_of_an_older_version_is_refused(self) -> None:
        name = self.comparison("same", [])
        record = {k: v for k, v in stored.load_manifest(self.dir)[name].items() if k not in ("file", "path", "sha256", "bytes", "edition")}
        _write_src(self.dir, name, (self.dir / name).read_text(encoding="utf-8"), record)
        self.assertIn("run it again", self.problems(f'"{OLD}" [5]({name}#filed)'))

    def test_comparison_keeps_its_own_today(self) -> None:
        self.assertEqual(self.compare([])[0]["today"], "20261222")
        self.assertEqual(stored.day_of({"today": "20261224", "retrieved_at": "2026-12-23T23:12:00Z"}), "20261224")

    def test_rule_that_only_the_english_text_gives_away(self) -> None:
        odd = "Article 66\n1. This Regulation shall apply only to proceedings instituted on or after 10 January 2015."
        spanish = "Artículo 66\n1. Las normas presentes valen solo para demandas nuevas."
        head = lambda word: "\n".join(f"{word} {n}\nTexto de {n}." for n in range(1, 66)) + "\n"  # noqa: E731
        with mock.patch("fazan.eu._eu_text", return_value=head("Article") + odd):
            for words, kept, lost in ((head("Artículo") + spanish, ["66"], []), (head("Artículo"), [], ["66"])):
                found, missing, compared = eu_applicable._rules_in(words, "32012R1215", "32012R1215", "", "SPA", False)
                self.assertEqual((list(found), missing, compared), (kept, lost, [odd]))
        with mock.patch("fazan.eu._eu_text", return_value=f"Article 1\nOne\nArticle 1b\n{odd}"):
            self.assertEqual(eu_applicable._rules_in("Artículo 1\nUno\nArtículo 1 ter\nTexto.", "x", "x", "", "SPA", False), ({"1 ter": "Artículo 1 ter\nTexto."}, [], [f"Article 1b\n{odd}"]))
        with mock.patch("fazan.eu._eu_text", return_value=None):
            self.assertIsNone(eu_applicable._rules_in(head("Artículo") + spanish, "x", "x", "", "SPA", False)[2])
        for amended, compared in ((False, True), (True, False), (None, False)):
            with mock.patch("fazan.eu._eu_text", side_effect=lambda version, *_: head("Article") + odd if version == "32008L0048" else None), mock.patch("fazan.eu._eu_amended", return_value=amended):
                self.assertEqual(eu_applicable._rules_in(head("Artículo") + spanish, "02008L0048-20111220", "32008L0048", "2011-12-20", "SPA", False)[2] is not None, compared)
        self.assertNotIn("Hecho", eu_articles.articles("Artículo 1\nUno\nHecho en Bruselas, el 1 de enero de 2020.\nx")["1"])

    def test_6_every_governing_version_of_a_rule_is_read(self) -> None:
        versions = {"32014L0052": [{"cons_celex": f"02014L0052-{y}0101", "date": f"{y}-01-01"} for y in (2024, 2021, 2019)]}
        rule = "Article 1\nEntry into force\nIt shall enter into force in 2014."
        texts = {f"02014L0052-{y}0101": rule for y in (2024, 2021, 2019)}
        read = lambda t: self.eu({"32014L0052": rule}, event="20200101", filed="20220101", versions=versions, texts=t)  # noqa: E731
        self.assertEqual(read(texts)["decision"], "same")
        for gone in texts:
            r = read({k: v for k, v in texts.items() if k != gone})
            self.assertEqual(r["decision"], "incomplete", gone)
            self.assertIn(gone, " ".join(r["gaps"]))

    def test_7_reference_outside_boes_layout_is_kept_and_told(self) -> None:
        row = {"id_norma": "BOE-A-2025-5", "relacion": "SE DECLARA", "texto": "la nulidad"}
        for groups, complete, refs in (([row], False, 1), ([{"posterior": row}], True, 1), ([{}], False, 0), (["x"], False, 0), ([], True, 0), (None, True, 0)):
            with mock.patch("fazan.boe._boe_json", return_value=({"data": {"referencias": {"posteriores": groups}}}, "u", NOW)):
                later = boe_applicable._boe_later("BOE-A-2010-1")
            self.assertEqual((later.complete, len(later.refs)), (complete, refs), groups)

    def test_8_a_record_that_contradicts_itself_is_refused(self) -> None:
        comparison = {"id": "BOE-A-2010-1", "version_or_as_of": "applicable", "edition": passages.edition("es"), "today": "20261222", "events": self.events, "decision": "incomplete", "gaps": ["x"], "act_status": {"filed": "in_force"}}
        law = {"id": "BOE-A-2010-1", "act_status": "in_force", "version_or_as_of": "20261222"}
        for record, kinds in (
            (comparison, ("document", "judgment", "law", "unknown")), (law, ("document", "page", "data", "comparison", "corrigendum")),
            ({**law, "rango": "Ley"}, ("judgment",)), ({**law, "consolidated": True}, ("judgment",)), ({"celex": "32011L0083", "act_status": "in_force"}, ("judgment", "document", "corrigendum")),
            ({"celex": "32022R1925R(02)", "act_status": "not_applicable"}, ("document", "law")),
        ):
            for kind in kinds:
                file = _write_src(self.dir, "k.md", f"# x\n\n---\n\n{OLD}\n", {**record, "kind": kind}).name
                self.assertIn("contradicts itself", self.problems(f'"{OLD}" [x]({file}#filed)'), (record, kind))
        for kind, record in (("comparison", comparison), ("law", law), ("judgment", {**law, "rango": "Sentencia"}), ("judgment", {"celex": "62018CJ0311", "act_status": "not_applicable"})):
            self.assertEqual(stored.kind_of({**record, "kind": kind}, ""), kind)

    def test_8_recheck_tells_a_changed_kind(self) -> None:
        file = _write_src(self.dir, "k.md", f"# x\n\n---\n\n{OLD}\n", {"celex": "62018CC0311", "act_status": "not_applicable", "kind": "judgment"})
        body, record = stored.read_source(file)
        self.assertIn("kind: judgment -> document", recheck._compare(record, [], body, "", prefetched=_http.Call([{**record, "kind": "document"}]))["changes"])

    def test_9_no_answer_of_a_forbidden_address_opens_the_browser(self) -> None:
        args = argparse.Namespace(url="https://open.example/doc", out=str(self.dir), expect=None, lang="ENG")
        for status, body in ((403, b"denied"), (200, b""), (500, b"error"), (404, b"")):
            answer = (status, body, {_http.RETRIEVED_AT: NOW}, "https://www.poderjudicial.es/search/indexAN.jsp")
            with (
                mock.patch.object(sources, "cached_get", return_value=answer), mock.patch.object(sources, "_robots_allow", return_value=True),
                mock.patch.object(sources, "rate_limit", return_value=True), mock.patch.object(sources, "_headless") as browser,
                contextlib.redirect_stderr(io.StringIO()), self.assertRaises(sources.Refused),
            ):
                sources.cmd_get(args)
            browser.assert_not_called()

    def test_9_a_redirect_is_judged_before_it_is_followed(self) -> None:
        opened, told = [], []

        def answer(request: httpx.Request) -> httpx.Response:
            opened.append(str(request.url))
            return httpx.Response(302, headers={"location": "/closed"}) if request.url.path == "/doc" else httpx.Response(200, text="x")

        def refuse(place: str) -> None:
            told.append(place)
            raise sources.Refused(4)

        with _http.make_client(on_redirect=refuse) as client:
            client._transport, client._mounts = httpx.MockTransport(answer), {}
            with self.assertRaises(sources.Refused):
                client.get("https://open.example/doc")
        self.assertEqual((opened, told), (["https://open.example/doc"], ["https://open.example/closed"]))

    def test_10_poppler_reports_damage_and_still_ends_well(self) -> None:
        for told, kept in ((b"Syntax Error (351): Bad FCHECK in flate stream", False), (b"Syntax Error: Bad ICCBased color space", True), (b"Syntax Warning: Invalid Font Weight", True)):
            with mock.patch.object(_law.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"part of the act", told)), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(bool(_law.pdf_text(b"%PDF-1.4 x")), kept, told)

    def test_11_skipped_words_stop_at_any_heading(self) -> None:
        for heading in ("Article 2", "Article 2.", "Article\n2", "Article 8", "Artículo 2 bis", "Artículo 2. Plazos.", "ANNEX I", "Disposición final primera. Entrada en vigor."):
            with self.assertRaises(evidence.Problem, msg=heading):
                quotes.locate(f"Article 1\nScope\n{OLD}\n{heading}\nOther\n{RULE}", f"{OLD} [...] {RULE}")
        self.assertEqual(quotes.locate(f"Article 1\nScope\n{OLD}\nArticle 5 of Regulation (EU) 1/2020 applies.\n{RULE}", f"{OLD} [...] {RULE}"), 2)

    def test_12_cpt_report_needs_the_country_and_the_whole_date(self) -> None:
        spain = "CPT/Inf (2021) 27 Report to the Spanish Government on the visit to Spain carried out by the CPT from 14 to 28 September 2020"
        for iid in ("p-fra-20200914-en", "p-esp-20201214-en", "p-fra-20201214-en", "p-esp-20190914-en"):
            self.assertEqual(hudoc._exec_cpt_identity(iid, "", spain), "unconfirmed", iid)
        for iid, text in (
            ("p-fra-20191204-fr", "CPT/Inf (2021) 14 Rapport relatif à la visite effectuée en France par le CPT du 4 au 18 décembre 2019"),
            ("p-mda-20200128-en", "CPT/Inf (2020) 27 Report on the visit to the Republic of Moldova carried out by the CPT from 28 January to 7 February 2020"),
        ):
            self.assertEqual(hudoc._exec_cpt_identity(iid, "", text), "confirmed", iid)
        spain = "CPT/Inf (2021) 27 Report on the visit to Spain from 14 to 28 September 2020. Strasbourg, 9 November 2021"
        for wrong in ("p-esp-20200928-en", "p-esp-20211109-en"):  # the end of the visit, the date of publication
            self.assertEqual(hudoc._exec_cpt_identity(wrong, "", spain), "unconfirmed", wrong)

    def test_13_words_that_moved_into_a_note_are_no_longer_the_law(self) -> None:
        def after(old: str, new: str, quote: str) -> dict:
            path = _write_src(self.dir, "act.md", f"# x\n\n---\n\n{new}\n", {"id": "BOE-A-2010-1", "kind": "law", "act_status": "in_force"})
            record = {**stored.load_manifest(self.dir)["act.md"], "path": str(path)}
            return recheck._compare(record, [quote], old, "", prefetched=_http.Call([record]))

        note = passages.BOE_NOTE + COURT_NOTE
        self.assertIn("only in a note", str(after(f"{OLD}\n{RULE}", f"{RULE}\n{passages.BOE_NOTE}{OLD}", OLD).get("changes")))
        self.assertEqual(after(f"{OLD}\n{note}", f"{NEW}\n{note}", COURT_NOTE)["state"], "text_changed_elsewhere")
        self.assertEqual(after(f"{OLD}\n{note}", OLD, COURT_NOTE)["state"], "changed")

    def test_opinion_of_an_advocate_general_is_not_a_judgment(self) -> None:
        for celex, kind in (("62018CJ0311", "judgment"), ("62018TO0001", "judgment"), ("62017CV0001", "judgment"), ("62018CC0311", "document"), ("62018CN0311", "document")):
            self.assertEqual(stored.kind_of({"celex": celex, "act_status": "not_applicable"}, ""), kind, celex)

    def test_recheck_of_extracted_text_asks_for_the_pdf_again(self) -> None:
        pdf = _write_src(self.dir, "act.pdf", "%PDF-1.4 x", {"kind": "document", "command": ["law", "un", "text", "X"]})
        origin = stored.load_manifest(self.dir)["act.pdf"]
        text = _write_src(self.dir, "act.md", f"# x\n\n---\n\n{OLD}\n", {"source_url": f"file://{pdf}", "source_sha256": origin["sha256"], "kind": "page", "command": ["pdf-extract", "act.pdf"]})
        body, record = stored.read_source(text)
        self.assertEqual(recheck.fresh_command(recheck._download_of(record)), ["law", "un", "text", "X"])
        self.assertEqual(recheck._compare(record, [OLD], body, "", prefetched=_http.Call([origin]))["state"], "same")
        for now, state in ((OLD, "text_changed_elsewhere"), (NEW, "changed"), ("", "not_rechecked")):
            with mock.patch.object(_law, "pdf_text", return_value=now):
                self.assertEqual(recheck._compare(record, [OLD], body, "", prefetched=_http.Call([{**origin, "sha256": "0"}]))["state"], state, now)
        # The PDF was fetched again since, and the text still comes from the old one.
        newer = {**origin, "sha256": "0"}
        with mock.patch.object(recheck, "_download_of", return_value=newer), mock.patch.object(_law, "pdf_text", return_value=NEW):
            self.assertEqual(recheck._compare(record, [OLD], body, "", prefetched=_http.Call([newer]))["state"], "changed")
        (self.dir / "answer.md").write_text(f'"{OLD}" [x](act.md)', encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as out, mock.patch.object(recheck, "_fetch_again", return_value=_http.Call(code=_http.EXIT_UPSTREAM, error="no answer")):
            for run in (evidence.cmd_verify, recheck.cmd_recheck):
                with self.assertRaises(SystemExit):
                    run(argparse.Namespace(answer=str(self.dir / "answer.md"), target=str(self.dir / "answer.md"), general=True, event=None))
        self.assertIn('"state": "not_rechecked"', out.getvalue())
        self.assertIn('"quotes_checked": false', out.getvalue().splitlines()[-1])

    @unittest.skipUnless(hasattr(time, "tzset"), "needs POSIX tzset to change the process time zone")
    def test_today_is_the_day_of_the_local_calendar(self) -> None:
        with mock.patch.dict(os.environ, {"TZ": "Europe/Madrid"}):
            time.tzset()
            try:
                self.assertEqual(stored.local_day("2026-12-22T23:30:00Z"), "20261223")
                with mock.patch("fazan._law._today8", lambda: "20261224"):
                    command = recheck.fresh_command({"command": ["law", "boe", "text", "X", "--as-of", "20261223"], "retrieved_at": NOW, "asked_at": "2026-12-22T23:30:00Z"})
            finally:
                os.environ.pop("TZ")
                time.tzset()
        self.assertEqual(command[-1], "20261224")

    def test_sentence_of_an_untitled_article_is_a_rule_and_a_title_is_not(self) -> None:
        section = ["Article 4", "This Directive shall enter into force on the twentieth day following that of its publication in the", "Official Journal", "Article 5", "Entry into force and application", "for financial years starting on or after 1 January 2024:", "Article 4 of this Directive shall apply from 1 January 2024 for certain years."]
        for at, words, title in (
            (1, "This Directive shall enter into force on the twentieth day following that of its publication", False),
            (4, "Entry into force and application", True),
            (3, "Article 5 Entry into force and application", True),
            (5, "for financial years starting on or after 1 January 2024", False),
            (6, "from 1 January 2024 for certain years", False),  # a sentence can begin with "Article 4" too
        ):
            self.assertEqual(evidence._only_a_title(section, at, words), title, words)
        long = "Disposición transitoria decimosexta. Régimen transitorio aplicable a las pérdidas " + "por deterioro de los valores " * 12 + "iniciados con anterioridad a 1 de enero de 2013."
        self.assertTrue(evidence._only_a_title([long, "1. La reversión se integrará."], 0, "Régimen transitorio aplicable a las pérdidas por deterioro"))
        for title in ("Disposición transitoria primera. Normativa aplicable a los procedimientos en curso.", "Disposición final cuarta. Entrada en vigor."):
            self.assertTrue(evidence._only_a_title([title], 0, title.partition(". ")[2]), title)


    def test_a_note_names_each_judgment_and_no_law(self) -> None:
        for note, want in (
            ("Se declara la nulidad del apartado 1.a), en la redacción dada por la Ley Orgánica 2/2011, de 28 de enero. Ref. BOE-A-2011-1639, por Sentencia del TC 134/2025, de 10 de junio. Ref. BOE-A-2025-14587", {"BOE-A-2025-14587": "134/2025"}),
            ("En el mismo sentido, la Sentencia del TC 137/2010, de 16 de diciembre Ref. BOE-A-2011-1000 y según el fundamento jurídico 2, la Sentencia del TC 138/2010, de 16 de diciembre. Ref. BOE-A-2011-1001", {"BOE-A-2011-1000": "137/2010", "BOE-A-2011-1001": "138/2010"}),
            ("las Sentencias del TC 137/2010, de 16 de diciembre. Ref. BOE-A-2011-1000 y 138/2010, de 16 de diciembre. Ref. BOE-A-2011-1001", {"BOE-A-2011-1000": "137/2010", "BOE-A-2011-1001": "138/2010"}),
            ("Se declara que el apartado 1.i) no es inconstitucional, por Sentencia del TC 31/2010, de 28 de junio. Ref. BOE-A-2010-11409", {"BOE-A-2010-11409": "31/2010"}),
            ("Se anula por Sentencias del TS de 15 de julio de 2010. Ref. BOE-A-2010-16300 y Ref. BOE-A-2010-16301", {"BOE-A-2010-16300": "15 de julio de 2010", "BOE-A-2010-16301": "15 de julio de 2010"}),
            ("Se mantiene la suspensión, por auto del TC de 20 de marzo de 2018. Ref. BOE-A-2018-4315.", {"BOE-A-2018-4315": "20 de marzo de 2018"}),
            ("Téngase en cuenta la Sentencia del TC 67/2024, de 23 de abril, por la que se declara la nulidad de la disposición final 1 de la Ley 22/2021. Ref. BOE-A-2024-10945", {"BOE-A-2024-10945": "67/2024"}),
            ("Se modifica por el art. 2 de la Ley 8/2015, de 22 de julio, Ref. BOE-A-2015-8222., en cumplimiento de la Sentencia del TC 132/2010.", {}),
            ("4. Las sentencias que declaren la nulidad serán recurribles.", {}),
            (OTHER_NOTE, {}),
        ):
            self.assertEqual(passages.judgments(note), want, note)
        self.assertEqual(passages.tells("la Sentencia del TC 138/2010, de 16 de diciembre", "En el mismo sentido, la Sentencia del TC 138/2010, de 16 de diciembre. Ref. BOE-A-2011-1001"), set())  # not what it decided

    def test_a_ruling_listed_by_a_comparison_is_told_by_its_line(self) -> None:
        line = "BOE-A-2012-12961 on BOE-A-1985-12666, Artículo 5: SE DECLARA la desestimación del Recurso 1916/2004, por Sentencia 163/2012, de 20 de septiembre"
        self.assertEqual(passages.judgments(line), {"BOE-A-2012-12961": "163/2012"})
        self.assertEqual(passages.tells(line, line), {"BOE-A-2012-12961"})
        self.assertEqual(passages.tells("SE DECLARA la desestimación del Recurso 1916/2004", line), set())

    def test_each_judgment_of_a_note_has_to_be_told_even_without_a_mark(self) -> None:
        note = "En el mismo sentido, según el fundamento jurídico 10, la Sentencia del TC 137/2010, de 16 de diciembre Ref. BOE-A-2011-1000 y según el fundamento jurídico 2, la Sentencia del TC 138/2010, de 16 de diciembre. Ref. BOE-A-2011-1001"
        name = _write_src(self.dir, "a5.md", f"# x\n\n---\n\n### a5 — Artículo 5 [vigente desde 20100101]\n{OLD}\n{passages.BOE_NOTE}{note}\n", {
            "kind": "law", "id": "BOE-A-2010-1", "consolidated": True, "act_status": "in_force", "version_or_as_of": "20261222", "retrieved_at": NOW}).name
        one = _write_src(self.dir, "stc.md", "# x\n\n---\n\nx\n", {"kind": "judgment", "id": "BOE-A-2011-1001"}).name
        answer = f'"{OLD}" [5]({name})\n\n[STC]({one})'
        found = self.problems(answer, {})
        self.assertIn("(BOE-A-2011-1000)", found)
        self.assertNotIn("(BOE-A-2011-1001)", found)
        self.assertEqual(self.problems(f'{answer}\n\n"{note.partition(" Ref.")[0]}" [note]({name}#annulment)', {}), "")

    def test_footnotes_are_not_the_last_article(self) -> None:
        page = lxml_html.fromstring('<body><p>Article 1</p><p>Scope</p><p>Article 2</p><p>It shall apply from 1 May 2020.</p><p class="oj-note">(1) OJ L 1, p. 1.</p><p class="oj-note">(2) As last amended.</p></body>')
        text = eu._eu_lines(page)
        self.assertEqual(text.count(passages.FOOTNOTES), 1)
        self.assertEqual(eu_articles.articles(text)["2"], "Article 2\nIt shall apply from 1 May 2020.")

    def test_footnotes_of_inserted_words_stay_in_their_article(self) -> None:
        note = '<p class="oj-note">(*1) OJ L 1, p. 1.</p>'
        page = "<body><p>Article 1</p><p>In Directive X, the following is inserted:</p><p>‘Words (*1)’</p>{}<p>It shall apply from 1 May 2020.</p>{}</body>"
        within, after = (eu._eu_lines(lxml_html.fromstring(page.format(*where))) for where in ((note, ""), ("", note)))
        self.assertNotIn(passages.FOOTNOTES, within)
        self.assertTrue(eu_articles.articles(within)["1"].endswith("It shall apply from 1 May 2020."))
        self.assertNotIn("OJ L 1", eu_articles.articles(after)["1"])

    def test_one_quotation_for_a_date_and_a_rule_has_to_be_both(self) -> None:
        name = self.comparison("choose", [])
        for links in (f"[5]({name}#filed) [rule]({name}#rule)", f"[rule]({name}#rule) [5]({name}#filed)"):
            self.assertIn("not in app.md#filed, the link beside them, but in app.md#rule", self.problems(f'"{RULE}" {links}'), links)
        self.assertIn("different things", self.problems(f'"{RULE}" [rule]({name}#rule,filed)'))

    def test_a_correction_counts_where_it_was_made(self) -> None:
        old, new = "Article 85 shall apply from 1 July 2026", "Article 85 shall apply from 2 August 2026"
        body = f"Article 22\nThe period in Article 39(1) counts.\nArticle 85\n{old}. However, Articles 7 to 15 apply later.\nThe period referred to in Article 39(1) of this Regulation."
        pairs = [(old, new), ("The period referred to in Article 39(1) of this Regulation", "The period referred to in Article 46(2) of this Regulation")]
        for bad, why in (("1 July 2026. However, Articles 7 to 15", "replaced this"), ("from 1 July 2026", "replaced this"), ("Article 39(1)", "several places")):
            with self.assertRaises(quotes.Superseded) as raised:
                quotes.not_corrected(bad, pairs, body)
            self.assertIn(why, str(raised.exception))
        for fine in ("The period in Article 39(1) counts", "Article 85 shall apply from", "2026. However, Articles 7 to 15 apply later"):
            quotes.not_corrected(fine, pairs, body)

    def test_the_rule_of_each_date_is_printed(self) -> None:
        act = ACT.replace(b"</texto>", ('<bloque id="df" titulo="Disposición final séptima. Entrada en vigor">' + "".join(
            f'<version fecha_publicacion="{day}" fecha_vigencia="{day}" id_norma="BOE-A-{day[:4]}-1"><p>Entrará en vigor el día siguiente. El registro producirá efectos el 2 de {month}.</p></version>'
            for day, month in (("20100101", "octubre de 2020"), ("20240201", "abril de 2021"))
        ) + "</bloque></texto>").encode())
        text = self.compare([], act)[1]
        for month in ("octubre de 2020", "abril de 2021"):
            self.assertIn(month, text.partition(passages.RULES)[2])

    def test_a_far_source_does_not_save_a_misplaced_quotation(self) -> None:
        one, two = (_write_src(self.dir, f"{n}.md", f"# x\n\n---\n\n{words}\n", {"kind": "document"}).name for n, words in (("one", OLD), ("two", NEW)))
        self.assertIn("the link beside them", self.problems(f'"{NEW}" [one]({one}). Also see [two]({two}).', {}))
        for answer in (f'"{NEW}" [two]({two}). Also see [one]({one}).', f'"{NEW}" ([one]({one}) and [two]({two})).', f'"{NEW}" [two]({two}), which replaced [one]({one}).'):
            self.assertEqual(self.problems(answer, {}), "", answer)

    def test_no_stored_file_is_named_without_a_link_that_is_read(self) -> None:
        name = self.comparison("same", ["one judgment unread"])
        other = _write_src(self.dir, "other.md", "# x\n\n---\n\nx\n", {"kind": "document"}).name
        for answer in (f"[x][c]\n\n[c]:\n  {name}", f"[x][c]\n\n[c]: {name} (Art. 5)", f"[x][c]\n\n[c]: {other}\n[c]: {name}", f"[x](file://{self.dir / name})", f"See {name}."):
            self.assertTrue(self.problems(f"{answer}\n\n[y]({other})"), answer)

    def test_a_communicated_case_is_not_a_judgment(self) -> None:
        page = b"<html><body><p>STATEMENT OF FACTS</p></body></html>"
        for doctype, kind in (("HECOM", "document"), ("HEJUD", "judgment")):
            with mock.patch("fazan.hudoc._hudoc_metadata", return_value={"doctype": doctype}), \
                 mock.patch("fazan.hudoc.cached_get", return_value=(200, page, {_http.RETRIEVED_AT: NOW, "content-type": "text/html"}, "https://hudoc.echr.coe.int/x")):
                self.assertEqual(self.run_law("hudoc", "text", "001-1")["kind"], kind)

    # -- the sixth list

    def test_a_date_link_that_stands_with_a_rule_link_claims_the_words_too(self) -> None:
        name = self.comparison("choose", [])
        dated = _write_src(self.dir, "a5.md", f"# x\n\n---\n\n### a5 — Artículo 5 [vigente desde 20100101]\n{OLD}\n", {
            "kind": "law", "id": "BOE-A-2010-1", "consolidated": True, "act_status": "in_force", "version_or_as_of": "20230501", "retrieved_at": NOW}).name
        for links in (f"[5]({dated}#filed) [rule]({name}#rule)", f"[rule]({name}#rule), [5]({dated}#filed)"):
            self.assertIn("the link beside them", self.problems(f'"{RULE}" {links}'), links)
        self.assertIn("a rule in its own sentence", self.problems(f'Under [5]({dated}#filed), "{RULE}" [rule]({name}#rule).'))

    def test_a_later_link_of_the_sentence_does_not_save_a_misplaced_quotation(self) -> None:
        one, two = (_write_src(self.dir, f"{n}.md", f"# x\n\n---\n\n{words}\n", {"kind": "document"}).name for n, words in (("one", OLD), ("two", NEW)))
        for answer in (f'"{NEW}" [one]({one}), see also [two]({two}).', f'"{NEW}" [one]({one}), which replaced [two]({two}).', f'[two]({two}) is cited in [one]({one}): "{NEW}"', f'"{NEW}", as in [one]({one}) and later on in [two]({two})'):
            self.assertIn("the link beside them", self.problems(answer, {}), answer)
        for answer in (f'"{NEW}" [one]({one}), [two]({two}).', f'"{NEW}" [two]({two}), which replaced [one]({one}).', f'As [one]({one}) shows, "{NEW}" [two]({two}).', f'"{NEW}"\n\n## [two]({two})', f'"{NEW}". Both [one]({one}) and [two]({two}) speak of it.'):
            self.assertNotIn("the link beside them", self.problems(answer, {}), answer)

    @mock.patch("fazan._http.time.sleep", new=lambda seconds: None)  # the pause before a second try
    def test_french_dates_and_dates_only_english_gives_away(self) -> None:
        self.assertEqual(_law.dates_in("à partir du 1\ner\njanvier 2022 et le 1.º de enero de 2020"), ["20200101", "20220101"])
        self.assertEqual(_law.dates_in("5 personas de 2020"), [])
        for lang, rule in (("FRA", "Article 2\nTransposition\nIls appliquent ces dispositions à partir du 1\ner\njanvier 2022."), ("SPA", "Artículo 2\nTransposición\nLas disposiciones se usan pasado el día 1.1.2022.")):
            texts = {"ENG": "Article 1\nScope\nArticle 2\nTransposition\nThey shall apply those measures from 1 January 2022.", lang: f"Article 1\nx\n{rule}"}
            with mock.patch("fazan.eu._eu_consolidated_versions", return_value=[]), mock.patch("fazan.eu._eu_act_status", return_value=("in_force", "", "2019-05-20")), \
                 mock.patch("fazan.eu._eu_corrigenda", return_value=[]), mock.patch("fazan.eu._eu_amended", return_value=False), \
                 mock.patch("fazan.eu_applicable._eu_changing_acts", return_value=[]), mock.patch("fazan.eu._eu_text", side_effect=lambda c, b, d, asked, t=texts: t[asked]):
                self.assertEqual(self.run_law("eu", "applicable", "32019L0770", "--article", "1", "--event", "a=2021-08-01", "--lang", lang)["decision"], "choose", lang)

    def test_chapter_headings_and_signed_acts_end_an_article(self) -> None:
        text = "Article 1\nScope\nThis applies.\nCHAPTER II\nFINAL PROVISIONS\nArticle 2\nIn Chapter I the following is inserted:\n‘CHAPTER Ia\nNew rules apply.’\nArticle 3\nIt shall apply from 1 May 2020.\nDone at Brussels, 1 April 2020.\nANNEX I\nArticle 4\nBaggage\nCompensation."
        found = eu_articles.articles(text)
        self.assertEqual(list(found), ["1", "2", "3"])
        self.assertEqual(found["1"], "Article 1\nScope\nThis applies.")
        self.assertIn("New rules", found["2"])
        self.assertTrue(found["3"].endswith("2020.") and "Done" not in found["3"])

    def test_a_correction_printed_otherwise_than_the_act(self) -> None:
        act = "Article 2\n‘package travel’ means services listed in the 1990 Council Directive on Package Travel\nArticle 5\nLa petición deberá motivarse y, cuando proceda, un criterio que pudiera implicar la responsabilidad del Estado."
        pairs = [('"package travel" means services listed in the 1990 Council Directive on Package Travel', '"package travel" means services listed in the Council Directive on Package Travel'),
                 ("La petición […] un criterio que pudiera implicar la responsabilidad", "La petición […] un criterio que pueda implicar la responsabilidad")]
        printed = f"{act}\n### CORRIGENDUM x\nfor: {pairs[0][0]}, read: {pairs[0][1]}. for: {pairs[1][0]}, read: {pairs[1][1]}"
        for body in (act, printed):
            for bad in ("(23) ‘package travel’ means services listed in the 1990 Council Directive"[5:], "deberá motivarse y, cuando proceda, un criterio que pudiera implicar la responsabilidad del Estado"):
                with self.assertRaises(quotes.Superseded, msg=bad):
                    quotes.not_corrected(bad, pairs, body)
            for fine in ("operations referred to in the", "La petición deberá motivarse y, cuando proceda, un criterio", pairs[1][1].split("] ")[1]):
                quotes.not_corrected(fine, pairs, body)

    def test_a_judgment_without_an_id_is_told_and_leaves_a_gap(self) -> None:
        both = "Se declara, siempre que se interprete así, por Sentencias del TC 137/2010, de 16 de diciembre, y 138/2010, de 16 de diciembre."
        self.assertEqual(set(passages.judgments(both)), {"137/2010", "138/2010"})
        amended = "Se declara la nulidad, en la redacción dada por la Ley Orgánica 2/2011. Ref. BOE-A-2011-1639, por Sentencia del TC 134/2025."
        self.assertEqual(passages.judgments(amended), {"134/2025": "134/2025"})
        self.assertEqual(passages.judgments("Se declara por Sentencia del TC 134/2025 nulo, en la redacción de la Ley Orgánica 2/2011. Ref. BOE-A-2011-1639"), {"134/2025": "134/2025"})
        self.assertEqual(passages.judgments("Se modifica en cumplimiento de la Sentencia del TC 132/2010, de 2 de diciembre."), {})
        for note, count in ((both, 2), (amended, 1), ("En el mismo sentido, SSTC 137/2010, Ref. BOE-A-2011-1000 y 138/2010, Ref. BOE-A-2011-1001.", 2)):
            act = ACT.replace("</version>".encode(), f"<blockquote><p>{note}</p></blockquote></version>".encode(), 1)
            r, _ = self.compare([], act, types={"BOE-A-2011-1639": "Ley Orgánica"})
            self.assertEqual(len(r["gaps"]), count, (note, r["gaps"]))

    def test_a_note_on_one_provision_says_nothing_of_another(self) -> None:
        note = "Se declara la nulidad de los apartados {}, por Sentencia del TC 926/2025, de 29 de enero. Ref. BOE-A-2025-99904"
        name = _write_src(self.dir, "a.md", "# x\n\n---\n\n" + "".join(f"### a{n} — Artículo {n} [vigente desde 20100101]\n{words}\n{passages.BOE_NOTE}{note.format(n)}\n\n" for n, words in ((5, OLD), (6, NEW))), {
            "kind": "law", "id": "BOE-A-2010-1", "consolidated": True, "act_status": "in_force", "version_or_as_of": "20261222", "retrieved_at": NOW}).name
        for told, wrong in ((5, False), (6, True)):
            self.assertEqual("a court annulled" in self.problems(f'"{OLD}" [5]({name})\n\n"{note.format(told)}" [note]({name}#annulment)', {}), wrong)
        ruling = _write_src(self.dir, "stc.md", "# x\n\n---\nECLI:ES:TC:2025:926\nx\n", {"kind": "judgment", "id": "BOE-A-2025-99904"}).name
        self.assertEqual(self.problems(f'"{OLD}" [5]({name})\n\nSee [STC]({ruling}).', {}), "")

    def test_a_rule_with_poor_boe_data_is_still_found(self) -> None:
        def act(title: str, *versions: tuple[str, str]) -> bytes:
            words = "".join(f"<version {dated}><p>{text}</p></version>" for dated, text in versions)
            return ACT.replace(b"</texto>", f'<bloque id="d1" titulo="{title}">{words}</bloque></texto>'.encode())
        dated = 'fecha_publicacion="20100101" fecha_vigencia="20100101" id_norma="BOE-A-2010-1"'
        late = "será aplicable a partir del 1 de marzo de 2025."
        for name, xml in (("no title", act("", (dated, f"Disposición transitoria primera. Este procedimiento {late}"))), ("other words", act("Disposición final segunda", (dated, f"Disposición final segunda. Este procedimiento {late}")))):
            self.assertEqual(self.compare([], xml, article="6")[0]["decision"], "choose", name)
        r, _ = self.compare([], act("Disposición transitoria primera", (dated, "Este procedimiento sigue."), ('fecha_publicacion="20220101" id_norma="BOE-A-2022-1"', f"Este procedimiento {late}")), article="6")
        self.assertIn("20220101", " ".join(r["gaps"]))

    # -- the seventh list

    def test_a_date_in_the_sentence_of_a_rule_of_the_same_act_claims_its_words(self) -> None:
        body = f"{passages.SECTION}20230501 (filed)\n\n### 32010L0001 Article 2\n{OLD}\n\n{passages.RULES}\n\n## 32010L0001\n\n### 02010L0001-20250101 Article 2\n{RULE}\n"
        name = _write_src(self.dir, "app.md", f"# x\n\n---\n\n{body}", {
            "kind": "comparison", "id": "32010L0001", "lang": "ENG", "article": "2", "version_or_as_of": "applicable", "edition": passages.edition("eu"), "today": "20261222", "events": self.events,
            "decision": "choose", "act_status": {"filed": "in_force", "today": "in_force"}, "rules_found": 1, "changing_acts": [], "gaps": [], "retrieved_at": NOW}).name
        dated = _write_src(self.dir, "act.md", f"# x\n\n---\n\nArticle 1\nx\nArticle 2\n{OLD}\n", {
            "celex": "32010L0001", "lang": "ENG", "act_status": "in_force", "amended": False, "requested_as_of": "20230501", "language_fallback": None, "corrigenda": []}).name
        for answer in ('{0} "{2}" {1}', '{0}: "{2}" {1}', 'Under {0}, "{2}" {1}.', '"{2}" {1}, see {0}.'):
            self.assertIn("a rule in its own sentence", self.problems(answer.format(f"[2]({dated}#filed)", f"[rule]({name}#rule)", RULE)), answer)
        self.assertEqual(self.problems(f'"{OLD}" [2]({dated}#filed). "{RULE}" [rule]({name}#rule).'), "")

    def test_the_nearer_link_is_meant_and_two_as_near_both_speak(self) -> None:
        one, two = (_write_src(self.dir, f"{n}.md", f"# x\n\n---\n\n{words}\n", {"kind": "document"}).name for n, words in (("one", OLD), ("two", NEW)))
        for answer in ('{0} concerns appeals, while "{2}" is from {1}.', '{0} "{2}" {1}', '"{2}" is what {1} says, not {0}.', '{0} provides that "{2}", and {1} adds "{3}".', '"{2}" is in {1}; "{3}" is in {0}.'):
            wrong = self.problems(answer.format(f"[two]({two})", f"[one]({one})", NEW, OLD), {})
            self.assertEqual("the link beside them" in wrong, not answer.startswith("{0} provides"), answer)
        for answer in ('{0} concerns appeals, while "{2}" is from {1}.', '{0} provides that "{3}", and {1} adds "{2}".', '{0} says "{3}" and {1} says "{2}".', '"{3}" is in {0}, and "{2}" is in {1}.'):
            self.assertEqual(self.problems(answer.format(f"[one]({one})", f"[two]({two})", NEW, OLD), {}), "", answer)

    def test_german_quotation_marks_are_read(self) -> None:
        file = _write_src(self.dir, "x.md", f"# x\n\n---\n\n{OLD}\n", {"kind": "document"}).name
        for marks in ("„{}“", "„{}”", "‚{}‘", "»{}«"):
            self.assertIn("not found word for word", self.problems(f"{marks.format(NEW)} [x]({file})", {}), marks)
            self.assertEqual(self.problems(f"{marks.format(OLD)} [x]({file})", {}), "", marks)

    def test_eu_law_in_a_language_that_is_not_read_is_refused(self) -> None:
        with self.assertRaises(SystemExit) as stop:
            applicable.compare(argparse.Namespace(celex="32016R0679", article="6", event=["a=2020-01-01"], lang="deu", out=str(self.dir)), eu_applicable.comparison)
        self.assertEqual(stop.exception.code, _http.EXIT_USAGE)
        base = {"celex": "32022R1925", "act_status": "in_force", "amended": False, "requested_as_of": None, "language_fallback": None, "corrigenda": []}
        act, fix, case = (_write_src(self.dir, f"{n}.md", f"# x\n\n---\n\n{OLD}\n", {**base, "lang": "ITA", **more}).name for n, more in (
            ("act", {}), ("fix", {"celex": "32022R1925R(02)", "act_status": "not_applicable"}), ("case", {"celex": "62018CJ0311", "act_status": "not_applicable"})))
        for name, refused in ((act, True), (fix, True), (case, False)):
            self.assertEqual("only recognised in" in self.problems(f'"{OLD}" [x]({name})', {}), refused, name)
        french = _write_src(self.dir, "fr.md", "# x\n\n---\n\nArticle premier\nObjet\nIl est applicable à partir du 1er juillet 2026.\n\n### CORRIGENDUM 32022R1925R(02) (x)\nau lieu de:\n«Il est applicable à partir du 1er juillet 2026.»\nlire:\n«Il est applicable à partir du 2 août 2026.»\n", {**base, "lang": "FRA"}).name
        for old in ("1er", "1 er"):
            self.assertTrue(self.problems(f'"Il est applicable à partir du {old} juillet 2026" [85]({french})', {}), old)
        self.assertEqual(self.problems(f'"Il est applicable à partir du 2 août 2026" [85]({french})', {}), "")
        fix = _write_src(self.dir, "fix.md", "# x\n\n---\n\nArticle 5 is replaced.\n", {**base, "celex": "32022R1925R(02)", "act_status": "not_applicable", "lang": "ENG"})
        (self.dir / "a.md").write_text(f"[fix]({fix.name})", encoding="utf-8")
        self.assertIn("compare them by hand", str(evidence.verify(self.dir / "a.md", {}, general=True)["warnings"]))

    def test_article_premier_is_the_first_one(self) -> None:
        text = "Article premier\nObjet\nLa directive vise le marché.\nArticle 2\nDéfinitions\nx"
        for scan in (eu_articles.articles, eu_articles.own_articles):
            self.assertEqual(list(scan(text)), ["1", "2"])
        self.assertEqual([eu_articles.article_name(n) for n in ("Article premier", "Artículo único", "5 bis")], ["1", "1", "5 bis"])

    def test_a_rule_is_found_anywhere_in_a_provision_and_the_rest_is_listed(self) -> None:
        def act(*blocks: tuple[str, str, str]) -> bytes:
            return ACT.replace(b"</texto>", ("".join(f'<bloque id="{i}" titulo="{title}">' + _version("20100101", "BOE-A-2010-1", f"{title}. {words}") + "</bloque>" for i, title, words in blocks) + "</texto>").encode())
        late = "será aplicable a partir del 1 de marzo de 2025."
        far = "Texto sin fechas. " * 60 + f"Este régimen {late}"
        for name, blocks, article, decision in (
            ("additional, names the article", (("da", "Disposición adicional primera", f"Lo previsto en el artículo 6 {late}"),), "6", "choose"),
            ("additional, names another", (("da", "Disposición adicional primera", f"Lo previsto en el artículo 7 {late}"),), "6", "same"),
            ("final, late in its text", (("df", "Disposición final segunda", f"El artículo 6 queda así. {far}"),), "6", "choose"),
            ("the provision compared", (("df", "Disposición final segunda", far),), "disposición final segunda", "choose"),
        ):
            index = [{"id": "a6", "titulo": "Artículo 6"}, *({"id": i, "titulo": title} for i, title, _ in blocks)]
            with mock.patch("fazan.boe._boe_index_blocks", lambda *_, _index=index, **__: _index):
                r, text = self.compare([], act(*blocks), article=article)
            self.assertEqual(r["decision"], decision, name)
            self.assertEqual("1 de marzo de 2025" in text.partition(passages.RULES)[2], decision == "choose", name)
            self.assertEqual("hold a date and do not name" in " ".join(r["notes"]), decision == "same", name)
        self.assertFalse(boe_applicable._names(["Artículo 8"]).search("el artículo 82 y el artículo 8 bis"))
        for words, there in (("en el párrafo b) del artículo 82.1 de esta ley", True), ("los artículos 16.2, 17 bis y 82", True), ("los arts. 81 a 82", True), ("el artículo 5, a partir del 82", False), ("el artículo 7 de la Ley 82/2003", False)):
            self.assertEqual(bool(boe_applicable._names(["Artículo 82"]).search(words)), there, words)
        text = f"x\n\nDisposición adicional única. Del artículo 6\nEl artículo 6 {late}\n\nDisposición final primera. Otra\n{far}"
        self.assertEqual([len(found) for found in boe_applicable._boe_diario_rules_from_text(text, boe_applicable._names(["6"]))], [1, 1])

    def test_a_gap_does_not_tell_the_judgment_on_a_quoted_rule(self) -> None:
        gap = "BOE-T-2024-7 on the rule"
        body = f"{passages.SECTION}20230501 (filed)\n\n### a5 — Artículo 5 [vigente desde 20100101]\n{OLD}\n\n{passages.RULES}\n\n## BOE-A-2010-1: Ley\n\n### dt — Disposición transitoria [vigente desde 20240201]\n{NEW}\n{passages.BOE_NOTE}{COURT_NOTE}\n\n### dt — Disposición transitoria [vigente desde 20100101]\n{RULE}\n"
        name = _write_src(self.dir, "app.md", f"# x\n\n---\n\n{body}", {
            "kind": "comparison", "id": "BOE-A-2010-1", "article": "5", "version_or_as_of": "applicable", "edition": passages.edition("es"), "today": "20261222", "events": self.events,
            "decision": "choose", "act_status": {"filed": "in_force", "today": "in_force"}, "rules_found": 2, "changing_acts": [], "gaps": [gap], "retrieved_at": NOW}).name
        answer = f'"{OLD}" [5]({name}#filed)\n\n"{RULE}" [rule]({name}#rule)\n\n[open]({name}#{applicable.gap_id(gap)})'
        self.assertIn("a court annulled part", self.problems(answer))
        self.assertEqual(self.problems(f'{answer}\n\n"{COURT_NOTE}" [note]({name}#annulment)'), "")

    def test_decisions_listed_below_a_note_share_its_words(self) -> None:
        listed = [f"Sentencia del TC {n}/2007, de 19 de diciembre. Ref. BOE-T-2008-{n}." for n in (259, 260)]
        notes = "".join(f"{passages.BOE_NOTE}{n}\n" for n in ("En el mismo sentido se pronuncian:", *listed, "Se modifica por la Ley 8/2000. Ref. BOE-A-2000-1."))
        name = _write_src(self.dir, "a7.md", f"# x\n\n---\n\n### a7 — Artículo 7 [vigente desde 20100101]\n{OLD}\n{notes}", {
            "kind": "law", "id": "BOE-A-2010-1", "consolidated": True, "act_status": "in_force", "version_or_as_of": "20261222", "retrieved_at": NOW}).name
        def told(*quoted: str) -> str:
            return self.problems("\n\n".join([f'"{OLD}" [7]({name})', *(f'"{q}" [note]({name}#annulment)' for q in quoted)]), {})
        self.assertIn("what the court decided", told(*(n.partition(",")[0] for n in listed)))
        self.assertIn("(BOE-T-2008-260)", told(f"En el mismo sentido se pronuncian: {listed[0]}"))
        self.assertEqual(told(f"En el mismo sentido se pronuncian: {' '.join(listed)}"), "")
        self.assertEqual(told(f"En el mismo sentido se pronuncian: {listed[0]}", f"En el mismo sentido se pronuncian: [...] {listed[1]}"), "")

    def test_a_date_link_to_a_comparison_means_the_wording_of_that_date(self) -> None:
        def file(old_rule: str) -> str:
            body = f"{passages.SECTION}20230501 (filed)\n\n### 32010L0001 Article 2\n{old_rule}\n\n{passages.SECTION}20261222 (today)\n\n### 02010L0001-20250101 Article 2\n{RULE}\n\n{passages.RULES}\n\n## 32010L0001\n\n### 02010L0001-20250101 Article 2\n{RULE}\n"
            return _write_src(self.dir, "app.md", f"# x\n\n---\n\n{body}", {
                "kind": "comparison", "id": "32010L0001", "lang": "ENG", "article": "2", "version_or_as_of": "applicable", "edition": passages.edition("eu"), "today": "20261222", "events": self.events,
                "decision": "choose", "act_status": {"filed": "in_force", "today": "in_force"}, "rules_found": 1, "changing_acts": [], "gaps": [], "retrieved_at": NOW}).name
        for old_rule, date, passes in ((OLD, "filed", False), (OLD, "today", True), (OLD, "filed,today", False), (RULE, "filed", True)):
            name = file(old_rule)
            for answer in ('[2]({0}#{1}) states that "{2}" [rule]({0}#rule)', '[2]({0}#{1}): "{2}" [rule]({0}#rule)'):
                self.assertEqual("a rule in its own sentence" not in self.problems(answer.format(name, date, RULE)), passes, (old_rule, date, answer))

    def test_a_judgment_in_the_comparison_counts_for_a_text_saved_by_itself(self) -> None:
        gap = "BOE-T-2024-7 on the article"
        body = f"{passages.SECTION}20230501 (filed)\n\n### a5 — Artículo 5 [vigente desde 20100101]\n{OLD}\n\n{passages.SECTION}20261222 (today)\n\n### a5 — Artículo 5 [vigente desde 20240201]\n(Anulado)\n{passages.BOE_NOTE}{COURT_NOTE}\n\n{passages.RULES}\n\n## BOE-A-2010-1: Ley\n\n{RULE}\n"
        name = _write_src(self.dir, "app.md", f"# x\n\n---\n\n{body}", {
            "kind": "comparison", "id": "BOE-A-2010-1", "article": "5", "version_or_as_of": "applicable", "edition": passages.edition("es"), "today": "20261222", "events": self.events,
            "decision": "choose", "act_status": {"filed": "in_force", "today": "in_force"}, "rules_found": 1, "changing_acts": [], "gaps": [gap], "retrieved_at": NOW}).name
        saved = _write_src(self.dir, "a5.md", f"# x\n\n---\n\n### a5 — Artículo 5 [vigente desde 20100101]\n{OLD}\n", {
            "kind": "law", "id": "BOE-A-2010-1", "consolidated": True, "act_status": "in_force", "version_or_as_of": "20230501", "retrieved_at": NOW}).name
        answer = f'"{OLD}" [5]({saved}#filed)\n\n"{RULE}" [rule]({name}#rule)\n\n[open]({name}#{applicable.gap_id(gap)})'
        self.assertEqual(self.problems(answer).count("a court annulled part"), 1)
        self.assertEqual(self.problems(f'{answer}\n\n"{COURT_NOTE}" [note]({name}#annulment)'), "")

    def test_recheck_finds_words_from_a_list_of_decisions(self) -> None:
        notes = "".join(f"{passages.BOE_NOTE}{n}\n" for n in ("En el mismo sentido se pronuncian:", "Sentencia del TC 901/2007. Ref. BOE-T-2008-1.", "Sentencia del TC 902/2007. Ref. BOE-T-2008-2."))
        for quote, there in (("En el mismo sentido se pronuncian: Sentencia del TC 901/2007", True), ("En el mismo sentido se pronuncian: [...] Sentencia del TC 902/2007", True), ("En el mismo sentido se pronuncian: [...] Sentencia del TC 903/2007", False)):
            self.assertEqual(recheck._in_a_note(f"### a7 — Artículo 7\n{OLD}\n{notes}", quote), there, quote)

    def test_small_gaps_of_the_seventh_list(self) -> None:
        name = self.comparison("same", ["one judgment unread"])
        other = _write_src(self.dir, "a_b.md", "# Pleno. Sentencia 137/2010, de 16 de diciembre\n\n---\n\nx\n", {"kind": "judgment", "id": "BOE-A-2011-1000"}).name
        self.assertIn("app.md is named", self.problems(f"[x][^c]\n\n[^c]:<{name.replace('.', '&#46;')}>\n\n[y]({other})"))
        self.assertEqual(self.problems(f"[{other}]({other})", {}), "")
        self.assertIn("app.md is named", self.problems(f"[{name}]({other})"))
        act = _write_src(self.dir, "act.md", f"# x\n\n---\n\n### a5 — Artículo 5 [vigente desde 20100101]\n{OLD}\n{passages.BOE_NOTE}Se declara nulo por Sentencia del TC 137/2010.\n", {
            "kind": "law", "id": "BOE-A-2010-1", "consolidated": True, "act_status": "in_force", "version_or_as_of": "20261222", "retrieved_at": NOW}).name
        self.assertEqual(self.problems(f'"{OLD}" [5]({act})\n\n[STC]({other})', {}), "")
        self.assertIn("du 1er janvier 2022", eu._eu_lines(lxml_html.fromstring("<p>à partir du 1<span>er</span> janvier 2022</p>")))
        with mock.patch("fazan.eu._cellar_sparql", return_value=("u", [{"cons_celex": "02019L0770-20250101"}])):
            self.assertEqual(eu._eu_consolidated_versions("32019L0770")[0]["date"], "2025-01-01")
        with mock.patch("fazan.eu._cellar_sparql", return_value=("u", [{"c": "32019L0770R(02)"}])):
            self.assertFalse(eu._eu_amended("32019L0770"))

    # -- the ninth check

    def test_articles_go_on_after_a_hole_of_deleted_ones(self) -> None:
        def text(word: str, inserted: tuple[str, ...], annex: str) -> str:
            head = [f"{word} {n}\n1.\nWords of {n}." for n in (1, 2)] + [f"{word} 5\n1.\n{word} 3 shall not apply to it."] + [f"{word} 5{i}\n1.\nMore." for i in inserted]
            table = f"{annex}\nTABLE\n" + "\n".join(f"{word} {n}, first paragraph\n{word} {n}" for n in (6, 41, 42, 43))
            return "\n".join([*head, "—————", f"{word} 40\n1.\nThe last one.", table]) + "\nend"
        latin = list(_law.LATIN)
        for word, inserted, annex in (("Article", (*"abcdefghijklmnopqrstuvwxyz", "za"), "ANNEX I"), ("Artículo", (*(f"\n{o}" for o in latin), "\nseptvicies bis"), "ANEXO I")):
            found = eu_articles.articles(text(word, inserted, annex))
            self.assertEqual([re.sub(r" (\w+)", lambda m: _law.LATIN[m[1]], n) for n in found], ["1", "2", "5", *(f"5{c}" for c in "abcdefghijklmnopqrstuvwxyz"), "5za", "40"], word)
            self.assertTrue(found["40"].endswith("The last one."))
        reference = "Article 1\nWords.\n—————\nas set out in\nArticle 40\nThe same.\nArticle 2\nMore."
        self.assertEqual(list(eu_articles.articles(reference)), ["1", "2"])

    def test_a_rule_is_printed_in_all_its_wordings(self) -> None:
        note = "Se declara inconstitucional y nula por la Sentencia del TC 40/2026, de 24 de junio. Ref. BOE-A-2026-13752"
        act = ACT.replace(b"</texto>", (
            '<bloque id="df-5" titulo="Disposición final quinta"><version fecha_publicacion="20100101" fecha_vigencia="20100101" id_norma="BOE-A-2010-1"><p>Entrará en vigor el 1 de enero de 2010.</p></version>'
            f'<version fecha_publicacion="20260625" fecha_vigencia="20260625" id_norma="BOE-A-2026-13752"><p>(Anulada)</p><blockquote><p>{note}</p></blockquote></version></bloque></texto>').encode())
        rules = self.compare([], act)[1].partition(passages.RULES)[2]
        self.assertIn("Entrará en vigor el 1 de enero de 2010.", rules)
        self.assertIn(passages.BOE_NOTE + note, rules)

    def test_a_judgment_on_the_whole_act_counts_for_each_provision(self) -> None:
        note = "Norma declarada inconstitucional y nula por Sentencia del TC 30/2018, de 22 de marzo. Ref. BOE-A-2018-5057"
        act = ACT.replace(b"<texto>", f'<texto><bloque id="preambulo" tipo="nota_inicial" titulo=""><p>{note}</p></bloque>'.encode())
        printed = self.compare([], act)[1].partition(passages.RULES)[2]
        self.assertIn(f"### {passages.WHOLE} — BOE's note on the whole act\n{passages.BOE_NOTE}{note}", printed)
        body = f"{passages.SECTION}20230501 (filed)\n\n### a5 — Artículo 5 [vigente desde 20100101]\n{OLD}\n\n{passages.RULES}{printed}"
        name = _write_src(self.dir, "app.md", f"# x\n\n---\n\n{body}", {
            "kind": "comparison", "id": "BOE-A-2010-1", "article": "5", "version_or_as_of": "applicable", "edition": passages.edition("es"), "today": "20261222", "events": self.events,
            "decision": "same", "act_status": {"filed": "in_force", "today": "in_force"}, "rules_found": 0, "changing_acts": [], "gaps": [], "retrieved_at": NOW}).name
        answer = f'"{OLD}" [5]({name}#filed)'
        self.assertIn("(BOE-A-2018-5057)", self.problems(answer))
        self.assertEqual(self.problems(f'{answer}\n\n"{note}" [note]({name}#annulment)'), "")

    def test_a_law_repealed_but_for_some_provisions_is_not_the_same_on_every_date(self) -> None:
        """Until January 2027 the comparison of an article of such a law said SAME WORDING and COMPLETE, and not a word of the repeal."""
        note = "Norma derogada, excepto las disposiciones finales 2 y 4, por la disposición derogatoria única del Real Decreto 9/2015, de 24 de julio. Ref. BOE-A-2015-99."
        spared = f'<version fecha_publicacion="20240725" fecha_vigencia="20240725" id_norma="BOE-A-2015-99"><p>{note}</p></version>'
        record, text = self.compare([], ACT.replace(b"<texto>", f'<texto><bloque id="no" tipo="nota_inicial" titulo="">{spared}</bloque>'.encode()))[:2]
        self.assertEqual((record["decision"], record["act_status"]["filed"], record["act_status"]["today"]), ("choose", "in_force", "not_in_force"))
        self.assertIn("ACT NOT IN FORCE since 20240725", text)

    def test_a_date_beside_a_rule_of_an_amending_act_claims_its_words(self) -> None:
        name = self.comparison("choose", [])
        for answer in ('On [5]({0}#filed) the law said "{1}" [rule]({0}#rule).', '"{1}" [rule]({0}#rule), as [5]({0}#filed) shows.'):
            self.assertIn("a rule in its own sentence", self.problems(answer.format(name, RULE)), answer)
        # A link with a quotation of its own claims that one only.
        self.assertEqual(self.problems(f'It said "{OLD}" [5]({name}#filed) and the rule says "{RULE}" [rule]({name}#rule).'), "")

    def test_a_name_with_a_verb_is_still_a_name(self) -> None:
        title = "Disposición transitoria segunda. Igualdad entre mujeres y hombres que son parte del contrato."
        law = "Este capítulo no es de aplicación a los contratos anteriores."
        self.assertTrue(evidence._only_a_title([title, law], 0, title))
        for line, below in ((f"Disposición transitoria única. {law}", ""), (f"Disposición transitoria única. {law}", "### a6 — Artículo 6"), ("Disposición final. Esta ley entrará en vigor mañana.", law)):
            self.assertFalse(evidence._only_a_title([line, below], 0, line), line)

    def test_a_sentence_can_start_with_a_link(self) -> None:
        name = self.comparison("choose", [])
        for start in ("{0}: ", "{0}, which governs older cases, provides ", "{0} — ", '{0} ('):
            for before in (f'It said "{OLD}" [5]({name}#filed).', f'It said "{OLD}" [5]({name}#filed).\n\nThe term was that of [5]({name}#filed).'):
                self.assertEqual(self.problems(f'{before} {start.format(f"[Rule]({name}#rule)")}"{RULE}".'), "", before + start)
        one, two = (_write_src(self.dir, f"{n}.md", f"# x\n\n---\n\n{words}\n", {"kind": "document"}).name for n, words in (("one", OLD), ("two", NEW)))
        for answer in ('"{2}" is the text. {0}, {1}.', '"{2}" is the text. {0} and {1}', '"{2}." {0}, see also {1}.'):
            self.assertEqual(self.problems(answer.format(f"[1]({one})", f"[2]({two})", OLD), {}), "", answer)

    def test_small_gaps_of_the_ninth_check(self) -> None:
        self.assertEqual(quotes.named_files("See [sources/foo.md#facts](sources/foo.md#facts)."), [])
        body = "### CORRIGENDUM 1\nau lieu de: «le 29 avril», lire: «le 30 avril».\n### CORRIGENDUM 2\nle 29 avril"
        self.assertEqual(quotes.corrected_pairs(body), [("le 29 avril", "le 30 avril")])

    # -- the tenth check

    def test_inserted_articles_are_the_same_in_every_language(self) -> None:
        def text(word: str, names: list[str]) -> str:
            return "\n".join([f"{word} 1\nx", *(f"{word} 2{n}\n1.\nWords of {i}." for i, n in enumerate(["", *names])), f"{word} 3\ny", "end"])
        english = eu_articles.articles(text("Article", ["a", "aa", "ab", "ac", "b", " c"]))
        self.assertEqual(list(english), ["1", "2", "2a", "2aa", "2ab", "2ac", "2b", "2c", "3"])
        for word, names in (
            ("Artículo", ["\nbis", "\nbis\nbis", "\nbis\nter", "\nbis quater", "\nter", "\nquinto"]),
            ("Article", ["\nbis", "\noctovicies", "\nter vicies", "\nnovosexagies", "\nquarter", "\nquinquesquadragies"]),
        ):
            own = eu_articles.articles(text(word, names))
            pairs = eu_articles.in_english(own, english)
            self.assertEqual([own[pairs[n]].rpartition("Words of ")[2] for n in english if n.startswith("2")], [f"{i}." for i in range(7)], word)
        self.assertEqual(eu_articles.in_english(["8", "8 bis", "8 ter"], ["8", "8b"]), {"8": "8", "8b": "8 ter"})  # one is missing: by name

    def test_an_article_named_twice_keeps_its_first_words(self) -> None:
        found = eu_articles.articles("Article 1\nx\nArticle 1\nbis\nThe rule.\nas set out in\nArticle 1\nbis\nof it.\nArticle 2\ny\nend")
        self.assertEqual(list(found), ["1", "1 bis", "2"])
        self.assertIn("The rule.", found["1 bis"])

    def test_a_quotation_without_a_link_does_not_free_the_date_beside_a_rule(self) -> None:
        name = self.comparison("choose", [])
        for answer in ('It said "{1}". On that day, [5]({0}#filed) already said "{2}" [rule]({0}#rule).', '"{2}." [rule]({0}#rule) applied on that day under [5]({0}#filed).\n\n"{1}" [5]({0}#filed).'):
            self.assertIn("a rule in its own sentence", self.problems(answer.format(name, OLD, RULE.rstrip("."))), answer)
        for start in ("{0}, which governs, says ", "{0} — ", "{0} ("):
            answer = f'[5]({name}#filed) says "{OLD.rstrip(".")}." {start.format(f"[Rule]({name}#rule)")}"{RULE}"'
            self.assertEqual(self.problems(answer), "", answer)

    def test_the_title_of_an_eu_article_is_a_title_wherever_its_number_stands(self) -> None:
        for above, title in (("Article 75\nquater", "Non-conformité, amendes et astreintes"), ("Article 4a", "Counterparties that are subject to the obligation"), ("Sección 2\nbis", "Simplificación de las obligaciones"), ("Article 451a\n▼M8", "50 % required stable funding factor")):
            lines = f"{above}\n{title}\n1.\nIt applies.".splitlines()
            self.assertTrue(evidence._only_a_title(lines, len(lines) - 3, title), title)
        self.assertFalse(evidence._only_a_title(["Article 101a", "1. Where an authorisation has been granted by the Council", "("], 1, "Where an authorisation has been granted"))

    # -- found by the evals of 24 December 2026

    def test_dogc_consolidated_text_passes_when_its_printed_date_is_quoted(self) -> None:
        def answer(more: str, general: bool = True, **fields: str) -> str:
            name = _write_src(self.dir, "DOGC_1_cat.md", "# x\n\n---\n\nTEXT CONSOLIDAT\nVigència 18/06/2026 Preàmbul\nEls aparells vells paguen un impost anual.\n", {
                "kind": "law", "id": "1", "dogc": "9574", "act_status": "unknown", "retrieved_at": NOW, "wording": "consolidated", "status_in_open_data": "Vigent", "version_or_as_of": "20260618", **fields}).name
            return self.problems(f'The law says "Els aparells vells paguen un impost anual." [Llei]({name}#today){more.format(name)}\n', {} if general else None)
        told = '\n\nThe PDF prints "Vigència 18/06/2026" [Llei]({0}).'
        self.assertEqual(answer(told), "")
        for wrong in (answer(""), answer(told, wording="as_published"), answer(told, status_in_open_data="Derogat"), answer(told, version_or_as_of="20991231"), answer(told, version_or_as_of="20260101"), answer(told, general=False)):
            self.assertTrue(wrong)

    def test_a_rule_quoted_from_one_comparison_says_nothing_of_another(self) -> None:
        # "This Act enters into force one year after its publication" stands in both, and another rule decides in the second.
        name = self.comparison("choose", [])
        record = {k: v for k, v in evidence.load_manifest(self.dir)[name].items() if k not in ("file", "sha256", "path")}
        _write_src(self.dir, "other.md", (self.dir / name).read_text(encoding="utf-8"), record)
        answer = f'"{RULE}" [Rule]({name}#rule){{}} decides.\n\nIt said "{OLD}" [5](other.md#filed).\n'
        self.assertIn("quote the deciding sentence", self.problems(answer.format("")))
        self.assertEqual(self.problems(answer.format(" [Rule](other.md#rule)")), "")

    def test_a_second_quotation_in_the_sentence_hides_no_date_link(self) -> None:
        name = self.comparison("choose", [])
        text = _write_src(self.dir, "BOE-A-1999-1.md", "# x\n\n---\n\nUnas palabras de otra ley que no decide nada.\n", {"kind": "law", "id": "BOE-A-1999-1", "retrieved_at": NOW, "version_or_as_of": "20230501"}).name
        for between in ("", f' and [another]({text}#filed) ("Unas palabras de otra ley que no decide nada")', f', and "Unas palabras de otra ley que no decide nada" ([another]({text}#filed))'):
            for sentence in (f'On that day "{RULE}" [rule]({name}#rule){between} was already the rule in [the Act]({name}#filed).', f'[The rule]({name}#rule) says "{RULE}"{between}, so [the Act]({name}#filed) already applied.'):
                self.assertIn("a rule in its own sentence", self.problems(sentence + "\n"), sentence)

    def test_each_row_of_a_table_is_a_sentence(self) -> None:
        name = self.comparison("choose", [])
        rows = f'| Date | Text | Result |\n|---|---|---|\n| then | [Article 5]({name}#filed): "{OLD}" | "{RULE}" [rule]({name}#rule) |\n| {{}} |\n'
        self.assertEqual(self.problems(rows.format(f"today | [Article 5]({name}#today) | changed")), "")
        self.assertIn("a rule in its own sentence", self.problems(rows.format(f'then | [Article 5]({name}#filed) | "{RULE}" [rule]({name}#rule)')))

    def test_a_title_quoted_as_a_rule_is_called_a_title(self) -> None:
        name = self.comparison("choose", [])
        body = (self.dir / name).read_text(encoding="utf-8").replace(NEW, NEW + "\nDisposición final cuarta. Entrada en vigor.").replace(RULE, "Disposición final cuarta. Entrada en vigor.\n" + RULE)
        _write_src(self.dir, name, body, {k: v for k, v in evidence.load_manifest(self.dir)[name].items() if k not in ("file", "sha256", "path")})
        self.assertIn("only the title", self.problems(f'"Disposición final cuarta. Entrada en vigor" [rule]({name}#rule) decides, and [Article 5]({name}#today) applies.\n'))

    def test_boe_act_without_text_names_its_pdf(self) -> None:
        xml = b"<documento><metadatos><identificador>BOE-A-1980-1</identificador><url_pdf>https://www.boe.es/a.pdf</url_pdf></metadatos><texto/></documento>"
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            boe._extract_boe_diario_xml(xml, "BOE-A-1980-1")
        self.assertIn("https://www.boe.es/a.pdf", err.getvalue())

    def test_judgments_that_a_dogc_text_reports_on_the_provision_have_to_be_told(self) -> None:
        body = (
            "TEXT CONSOLIDAT\nVigència 18/06/2026 Preàmbul\nArticle 1. Objecte\nAquesta llei regula els aparells vells del país.\nArticle 10\nEl contracte dura cinc anys com a mínim en tots els casos.\nArticle 11\nLes empreses comuniquen els seus aparells al registre.\n"
            "Afectacions passives (3)\nPart dispositiva de la sentència 30/2024, de 8 d'octubre:\nDeclarar inconstitucional i nul l'incís «cinc anys com a mínim en tots els casos» de l'art. 10.\n"
            "Article 10 declarat inconstitucional i nul per la Sentència\n30/2024, de 8 d'octubre.\nArticle 1 Qüestió d'inconstitucionalitat núm. 4172-2025 admesa a tràmit\nArticles 11 i 12 declarats inconstitucionals i nuls per la Sentència 31/2024, de 9 d'octubre.\n"
        )
        name = _write_src(self.dir, "DOGC_1_cat.md", f"# x\n\n---\n\n{body}", {"kind": "law", "id": "1", "dogc": "9574", "act_status": "unknown", "retrieved_at": NOW, "wording": "consolidated", "status_in_open_data": "Vigent", "version_or_as_of": "20260618"}).name
        def answer(words: str, more: str = "") -> str:
            return self.problems(f'The law says "{words}" [Llei]({name}#today).\n\nThe PDF prints "Vigència 18/06/2026" [Llei]({name}).{more}\n', {})
        self.assertEqual(answer("Aquesta llei regula els aparells vells del país"), "")
        for words, ref in (("El contracte dura cinc anys com a mínim en tots els casos", "30/2024"), ("Les empreses comuniquen els seus aparells al registre", "31/2024"), ("cinc anys com a mínim en tots els casos» de l'art. 10", "30/2024")):
            self.assertIn(ref, answer(words), words)
        self.assertEqual(answer("El contracte dura cinc anys com a mínim en tots els casos", f'\n\nBut "Article 10 declarat inconstitucional i nul per la Sentència 30/2024" [Llei]({name}).'), "")

    def test_dogc_notes_as_the_gazette_writes_them(self) -> None:
        # Shapes of the Consumer Code and Acts 17/2015, 18/2017 and 16/2017, shortened.
        kept = "Article 252-5\nEl contracte de subministrament dura un any sencer.\nArticle 252-5 bis\nEl contracte de manteniment dura dos anys sencers.\nArticle 252\nEl contracte de transport dura tres anys sencers.\n"
        body = (
            "TEXT CONSOLIDAT\nVigència 18/06/2026 Preàmbul\n" + kept +
            "Article 7\nL'Institut Català de les Dones depèn del departament.\nArticle únic\nLes persones consumidores reben les factures en català.\nArticle 52\nEl departament autoritza totes les activitats del comerç.\n"
            "Disposició addicional vint-i-unena\nEls concerts de sanitat duren com a màxim deu anys.\nDisposicions transitòries\nPrimera\nEls expedients oberts segueixen la llei anterior sempre.\nAfectacions passives (9)\n"
            "Article 252-5 apartat sisè declarat inconstitucional i nul per Sentència 54/2018, de 24 de maig de 2018\nArticle 252-5 apartat dos declarat no inconstitucional per la Sentència 54/2018, interpretat segons el FJ 4\n"
            "Article 7 modificat per la Llei 1/2020\nDictada sentència en el recurs 2257-2016. Els articles 33 i 44 són inconstitucionals i nuls.\nRelacionada amb la Llei 2/2020, inconstitucional en part\n"
            "Article únic apartat 2 declarat inconstitucional i nul per la Sentència 28/2022, de 24 de febrer\nArticle 52 Apartat 1 declarat constitucional si s'interpreta segons el FJ 16 a) de la Sentència 87/2019\n"
            "Disposició addicional vint-i-unena declarada inconstitucional i nul·la\nDisposició transitòria primera declarada inconstitucional i nul·la per la Sentència 117/2022, de 29 de setembre\n"
        )
        name = _write_src(self.dir, "DOGC_1_cat.md", f"# x\n\n---\n\n{body}", {"kind": "law", "id": "1", "dogc": "9574", "act_status": "unknown", "retrieved_at": NOW, "wording": "consolidated", "status_in_open_data": "Vigent", "version_or_as_of": "20260618"}).name
        def answer(words: str, note: str = "Vigència 18/06/2026", at: str = "./") -> str:
            return self.problems(f'The law says "{words}" [Llei]({name}#today).\n\nThe PDF prints "Vigència 18/06/2026" [Llei]({name}), and also "{note}" [Llei]({at}{name}).\n', {})
        for free in ("El contracte de manteniment dura dos anys sencers", "El contracte de transport dura tres anys sencers", "L'Institut Català de les Dones depèn del departament"):
            self.assertEqual(answer(free), "", free)
        supply = "El contracte de subministrament dura un any sencer"
        for words, ref, note in (
            (supply, "54/2018", "Article 252-5 apartat sisè declarat inconstitucional i nul per Sentència 54/2018"),
            (supply, "54/2018", "Article 252-5 apartat dos declarat no inconstitucional per la Sentència 54/2018, interpretat segons el FJ 4"),
            ("Les persones consumidores reben les factures en català", "28/2022", "Article únic apartat 2 declarat inconstitucional i nul per la Sentència 28/2022"),
            ("El departament autoritza totes les activitats del comerç", "87/2019", "declarat constitucional si s'interpreta segons el FJ 16 a) de la Sentència 87/2019"),
            ("Els concerts de sanitat duren com a màxim deu anys", "no number given", "Disposició addicional vint-i-unena declarada inconstitucional i nul·la"),
            ("Els expedients oberts segueixen la llei anterior sempre", "117/2022", "declarada inconstitucional i nul·la per la Sentència 117/2022"),
        ):
            self.assertIn(ref, answer(words), words)
            self.assertEqual(answer(words, note), "", note)
        for elsewhere in ("Article únic apartat 2 declarat inconstitucional i nul per la Sentència 28/2022", "Sentència 54/2018, de 24 de maig de 2018"):  # another provision, or not what was decided
            self.assertIn("54/2018", answer(supply, elsewhere), elsewhere)

    def test_what_does_not_tell_a_dogc_ruling(self) -> None:
        # Shapes of Act 10/2014 and Decree-law 17/2019: a quoted article stands under a heading of its own.
        body = (
            "TEXT CONSOLIDAT\nVigència 18/06/2026 Preàmbul\nArticle 3\nLes consultes populars són de caràcter general.\nArticle 4\nEs modifica l'article 7 de la Llei 22/2010, que resta redactat de la manera següent:\n"
            "Article 7\nEls aparells vells es revisen obligatòriament.\nArticle 5\nEs modifica la Llei 16/2017.\nArticle 2\nEls contractes nous duren set anys sencers.\nArticle 6\nLes multes arriben a deu mil euros.\nAfectacions passives (3)\n"
            "Article 3 declarat inconstitucional i nul per la Sentència 31/2015, de 25 de febrer de 2015. Recurs d'inconstitucionalitat 5829-2014\nArticle 4 declarat inconstitucional i nul per la Sentència 99/2021, de 28 de gener\nArticle 5 declarat inconstitucional i nul per la Sentència 17/2021, de 28 de gener\n"
        )
        name = _write_src(self.dir, "DOGC_1_cat.md", f"# x\n\n---\n\n{body}", {"kind": "law", "id": "1", "dogc": "9574", "act_status": "unknown", "retrieved_at": NOW, "wording": "consolidated", "status_in_open_data": "Vigent", "version_or_as_of": "20260618"}).name
        def answer(words: str, note: str = "Vigència 18/06/2026") -> str:
            return self.problems(f'The law says "{words}" [Llei]({name}#today).\n\nThe PDF prints "Vigència 18/06/2026" [Llei]({name}), and also "{note}" [Llei]({name}).\n', {})
        self.assertIn("31/2015", answer("Les consultes populars són de caràcter general", "Sentència 31/2015, de 25 de febrer de 2015. Recurs d'inconstitucionalitat 5829-2014"))  # only the name of the case
        self.assertEqual(answer("Les consultes populars són de caràcter general", "Article 3 declarat inconstitucional i nul per la Sentència 31/2015"), "")
        self.assertIn("99/2021", answer("Els aparells vells es revisen obligatòriament"))  # quoted after a colon
        self.assertIn("17/2021", answer("Els contractes nous duren set anys sencers"))  # quoted, by its lower number
        self.assertEqual(answer("Les multes arriben a deu mil euros"), "")

    def test_dogc_rulings_in_the_words_of_more_laws(self) -> None:
        # Shapes of Acts 22/2005, 22/2010, 10/2014, 3/2015, 4/2010, 5/2012, 5/2017 and 2/2014, shortened.
        body = (
            "TEXT CONSOLIDAT\nVigència 18/06/2026 Preàmbul\nTítol I\nDisposicions generals de les consultes\nArticle 1\nLes consultes es convoquen per decret del president.\nTítol II\nArticle 2\nLa llengua normal de les emissions és el català.\n"
            "Article 3\nEls propietaris comuniquen els aparells vells.\nArticle 4\nLes consultes es promouen per iniciativa ciutadana.\nArticle 5\nEl registre dels contractes és públic i gratuït.\n"
            "Capítol 262-6\nLes empreses contesten en un termini d'un mes.\nDisposicions addicionals\nPrimera\nEl Govern aprova un inventari cada quatre anys.\nSegona\nEl Govern signa un contracte programa nou.\nTercera\nEl personal laboral conserva els seus drets.\n"
            "Disposició transitòria vuitena\nEls expedients antics acaben segons aquesta\ndisposició addicional. Mentrestant el Govern publica una llista provisional.\nAfectacions passives (9)\n"
            "Títol I Declarat inconstitucional i nul per la Sentència 51/2017, de 10 de maig\nArticle 2 declarat constitucional sempre que s'interpretin en els termes del FJ 6 de la Sentència 86/2017\n"
            "Article 3 Apartat 2 deixada sense efecte la seva modificació per la Sentència 99/2021, de 28 de gener\nArticle 4 declarat no inconstitucional per Sentència 31/2015, de 25 de febrer, sempre que s'interpreti que es limita a les consultes sectorials\n"
            "Article 5 recurs desestimat per Sentència 43/2019\nSecció primera declarada inconstitucional i nul·la per Sentència 44/2019\nArticle 5 modificació deixada sense efecte per ACORD de la Mesa del Parlament\n"
            "Capítol 262-6 apartat segon declarat inconstitucional i nul per Sentència 54/2018\nDisposició addicional Primera declarada constitucional si s'interpreta segons el FJ 7 de la Sentència del Tribunal Constitucional 128/2016\n"
            "Disposició addicional Quarta declarada inconstitucional i nul·la per la Sentència del Tribunal Constitucional 129/2016\nApartat u de la disposició addicional tercera declarat inconstitucional i nul per la Sentència 177/2019\nDisposició transitòria vuitena declarada inconstitucional i nul·la per la Sentència 73/2016\n"
        )
        name = _write_src(self.dir, "DOGC_1_cat.md", f"# x\n\n---\n\n{body}", {"kind": "law", "id": "1", "dogc": "9574", "act_status": "unknown", "retrieved_at": NOW, "wording": "consolidated", "status_in_open_data": "Vigent", "version_or_as_of": "20260618"}).name
        def answer(words: str, note: str = "Vigència 18/06/2026") -> str:
            return self.problems(f'The law says "{words}" [Llei]({name}#today).\n\nThe PDF prints "Vigència 18/06/2026" [Llei]({name}), and also "{note}" [Llei]({name}).\n', {})
        govern = "El Govern aprova un inventari cada quatre anys"
        for words, ref, short, told in (
            ("Disposicions generals de les consultes", "51/2017", "Títol I Declarat inconstitucional", "Títol I Declarat inconstitucional i nul per la Sentència 51/2017"),
            ("Les consultes es convoquen per decret", "51/2017", "Títol I Declarat inconstitucional", "Títol I Declarat inconstitucional i nul per la Sentència 51/2017"),
            ("La llengua normal de les emissions és el català", "86/2017", "Article 2 declarat constitucional", "sempre que s'interpretin en els termes del FJ 6 de la Sentència 86/2017"),
            ("Els propietaris comuniquen els aparells vells", "99/2021", "Article 3 Apartat 2 deixada sense efecte", "deixada sense efecte la seva modificació per la Sentència 99/2021"),
            ("Les consultes es promouen per iniciativa ciutadana", "31/2015", "Article 4 declarat no inconstitucional per Sentència 31/2015", "per Sentència 31/2015, de 25 de febrer, sempre que s'interpreti que es limita a les consultes sectorials"),
            ("Les empreses contesten en un termini d'un mes", "54/2018", "Capítol 262-6 apartat segon declarat", "Capítol 262-6 apartat segon declarat inconstitucional i nul per Sentència 54/2018"),
            (govern, "128/2016", "Disposició addicional Primera declarada constitucional si s'interpreta segons el FJ 7", "si s'interpreta segons el FJ 7 de la Sentència del Tribunal Constitucional 128/2016"),
            (govern, "128/2016", "Disposició addicional Quarta declarada inconstitucional i nul·la per la Sentència del Tribunal Constitucional 129/2016", "si s'interpreta segons el FJ 7 de la Sentència del Tribunal Constitucional 128/2016"),
            ("El personal laboral conserva els seus drets", "177/2019", "Apartat u de la disposició addicional tercera", "Apartat u de la disposició addicional tercera declarat inconstitucional i nul per la Sentència 177/2019"),
            ("Mentrestant el Govern publica una llista provisional", "73/2016", "Disposició transitòria vuitena declarada", "Disposició transitòria vuitena declarada inconstitucional i nul·la per la Sentència 73/2016"),
        ):
            self.assertIn(ref, answer(words), words)
            self.assertIn(ref, answer(words, short), short)
            self.assertEqual(answer(words, told), "", told)
        for free in ("El registre dels contractes és públic i gratuït", "El Govern signa un contracte programa nou"):
            self.assertEqual(answer(free), "", free)

    def test_a_dogc_pdf_of_another_gazette_is_not_saved(self) -> None:
        row = {"n_mero_de_control": "1", "t_tol_de_la_norma": "LLEI 1/2018, del 8 de maig, de modificació", "n_mero_de_diari": "7615", "format_pdf": {"url": "https://portaljuridic.gencat.cat/eli/es-ct/l/2018/05/08/1/dof/cat/pdf"}}
        for issue, text, saved in (("34", "", False), ("7615", "", True), ("34", "LLEI 1/2018, del 8 de maig", True)):
            answer = (200, b"%PDF-1.4", {_http.RETRIEVED_AT: NOW}, f"https://portaldogc.gencat.cat/utilsEADOP/PDF/{issue}/1.pdf")
            with mock.patch.object(es_sources, "_dogc_query", return_value=[row]), mock.patch.object(es_sources, "cached_get", return_value=answer), mock.patch.object(es_sources, "pdf_text", return_value=text), \
                 mock.patch.object(es_sources, "save_document") as save, contextlib.redirect_stderr(io.StringIO()) as err:
                try:
                    es_sources.cmd_dogc_text(argparse.Namespace(id="1", lang="cat", out=str(self.dir)))
                except SystemExit as stop:
                    self.assertEqual(stop.code, _http.EXIT_UPSTREAM)
                    self.assertIn("DOGC 34", err.getvalue())
            self.assertEqual(save.called, saved, (issue, text))

    def test_what_the_extraction_of_a_page_leaves_out_is_kept(self) -> None:
        story = "".join(f"<p>The agency reported number {n} of the year on its work with people who were forced to flee.</p>" for n in range(9))
        page = f"<html><body><header><h2>Chad passes a new tax law</h2></header><nav><p>Donate</p></nav><article><h1>Report</h1>{story}</article></body></html>"
        text, rest = _law.page_text(page.encode())
        self.assertIn("number 8 of the year", text)
        whole = text + rest
        for words in ("Chad passes a new tax law", "number 8 of the year"):
            self.assertEqual(whole.count(words), 1, words)
        self.assertEqual(_law.page_text(b"")[1], "")

    def test_skipped_words_may_not_join_two_dogc_articles_or_a_capital_letter_one(self) -> None:
        for heading in ("Article 111-2", "Article 5. Objecte", "Disposició addicional primera", "Article 82B"):
            with self.assertRaises(evidence.Problem, msg=heading):
                quotes.locate(f"Article 82a\n{OLD}\n{heading}\n{RULE}", f"{OLD} [...] {RULE}")

    def test_a_second_quotation_does_not_borrow_the_source_of_another_sentence_or_row(self) -> None:
        a = _write_src(self.dir, "a.md", f"# x\n\n---\n\n{OLD}\n", {"kind": "judgment", "id": "001-1", "retrieved_at": NOW}).name
        b = _write_src(self.dir, "b.md", f"# x\n\n---\n\n{NEW}\n", {"kind": "judgment", "id": "001-2", "retrieved_at": NOW}).name
        for wrong in (
            f'[First]({a}) held "{OLD}". The later one held "{OLD}" and "{NEW}" ([Second]({b})).\n',
            f'| Case | Held |\n|---|---|\n| [First]({a}) | "{OLD}" |\n| 2023 | "{OLD}" and "{NEW}" ([Second]({b})) |\n',
        ):
            self.assertIn(f"not in {b}", self.problems(wrong, {}), wrong)
            self.assertEqual(self.problems(wrong.replace(f'"{OLD}" and ', ""), {}), "", wrong)

    def test_an_inserted_article_with_a_capital_letter_is_an_article(self) -> None:
        text = "\n".join(f"Article {n}\nTitle\nThe words of article {n} stand here." for n in ("1", "2", "2a", "2B", "3"))
        self.assertEqual(list(eu_articles.article_lines(text)), ["1", "2", "2a", "2b", "3"])
        self.assertEqual({eu_articles.article_name(n) for n in ("Article 2B", "2b", "art. 2B")}, {"2b"})

    def test_the_name_of_a_part_is_only_a_title(self) -> None:
        for number in ("PART VII", "Subsection 2", "SOUS-SECTION 2", "Parte II"):
            self.assertTrue(evidence._only_a_title([number, "TRANSITIONAL PROVISIONS AND FINAL PROVISIONS", "Article 48"], 1, "TRANSITIONAL PROVISIONS AND FINAL PROVISIONS"), number)

    def test_only_article_numbers_count_as_naming_the_article(self) -> None:
        lines = ["SE DECLARA en el art. 1, por Sentencia 110/2018, de 17 de octubre", "en relación al art. 171.4, párrafo 17", "CUESTIONES acumuladas 8300 y 17/2008, art. 153.1", "la disposición final 17 de la Ley 1/2024", "contra los arts. 3 y 17", "las disposiciones adicionales 1, 3 y 17"]
        courts = [boe_applicable._Courts(unplaced=[(f"BOE-A-2020-{i}", f"BOE-A-2020-{i} on X: {line}") for i, line in enumerate(lines)])]
        printed, gaps = boe_applicable._court_section(courts, "17")
        self.assertIn("where the first 1 name", gaps[0])
        self.assertIn(lines[4], next(line for line in printed if line.startswith(passages.BOE_NOTE)))
        self.assertIn("where the first 3 name", boe_applicable._court_section(courts, "df17")[1][0])

    def test_a_boe_note_that_a_change_starts_later_is_told(self) -> None:
        # Real notes: BOE dates the wording by the act that made it, and the change itself starts later.
        text = "### a35 — Artículo 35 [vigente desde 20210801; norma BOE-A-2021-1]\nEl plazo es de cuatro meses.\n" + passages.BOE_NOTE
        dated = "Téngase en cuenta que esta actualización del apartado 1, establecida por el art. 4 del Protocolo, Ref. BOE-A-2021-1, entra en vigor el 1 de febrero de 2022, pasado un plazo"
        self.assertEqual(boe_applicable.told_later(text + dated, "20220128"), [(dated, "20220201")])
        self.assertEqual(boe_applicable.told_later(text + dated, "20220201"), [])
        for waits in ("Téngase en cuenta que esta modificación entrará en vigor cuando se apruebe su desarrollo reglamentario", "Téngase en cuenta que esta última actualización no entrará en vigor hasta que no se apruebe su desarrollo reglamentario"):
            self.assertEqual(boe_applicable.told_later(text + waits, "20220128"), [(waits, "")])
        for other in ("Téngase en cuenta que esta modificación entra en vigor el día de su publicación, según establece la disposición final sexta", "Se modifica por la Ley 1/2021, que entra en vigor el 1 de febrero de 2030"):
            self.assertEqual(boe_applicable.told_later(text + other, "20220128"), [], other)
        self.assertEqual(boe_applicable.told_later("El apartado 2 entrará en vigor el 1 de febrero de 2030.", "20220128"), [])  # the law itself is no note

    def test_dt1_is_the_first_transitional_provision_not_the_only_one_of_an_annex(self) -> None:
        blocks = [{"id": "dt", "titulo": "Disposición transitoria primera"}, {"id": "dt-6", "titulo": "Disposición transitoria única"}]
        self.assertEqual([b["id"] for b in boe._resolve_boe_articles(blocks, "dt1", "X")], ["dt"])
        self.assertEqual([b["id"] for b in boe._resolve_boe_articles(blocks[1:], "dt1", "X")], ["dt-6"])

    def test_a_case_name_finds_the_case_before_judgments_that_cite_it(self) -> None:
        asked: list[str] = []
        def get(url: str, *, params: dict[str, object], **_: object) -> tuple[int, bytes, dict[str, str], str]:
            asked.append(str(params["query"]))
            ids = ["001-9", "001-1"] if "docname:" not in asked[-1] else [] if "exit ban" in asked[-1] else ["001-1"]
            return 200, json.dumps({"results": [{"columns": {"itemid": i}} for i in ids]}).encode(), {}, url
        def search(query: str) -> list[str]:
            asked.clear()
            with mock.patch.object(hudoc, "cached_get", get), contextlib.redirect_stdout(io.StringIO()) as out:
                hudoc.cmd_hudoc_search(argparse.Namespace(query=query, lang="ENG", respondent=None, limit=5, site=None))
            return [json.loads(line)["itemid"] for line in out.getvalue().splitlines()]
        self.assertEqual(search('"Saakashvili v. Georgia"'), ["001-1", "001-9"])
        self.assertEqual(asked[0], 'contentsitename:ECHR AND languageisocode:"ENG" AND docname:"Saakashvili v. Georgia"')
        for name in ("Saakashvili v. Georgia [GC]", "Saakashvili V. Georgia"):
            self.assertEqual(search(name), ["001-1", "001-9"], name)
            self.assertNotIn("[GC]", asked[0])
        self.assertEqual(search("Saakashvili and Others v. the Republic of Georgia exit ban"), ["001-1", "001-9"])  # a name and words of the subject
        self.assertIn('docname:"Saakashvili and Others v. the Republic of Georgia"', asked[1])
        self.assertEqual((search("four month limit"), len(asked)), (["001-9", "001-1"], 1))

    def test_pages_that_show_more_than_their_words_are_told(self) -> None:
        # (readable words, share of the page that is dark): text, letter with a header only, the same drawn as curves, blank with a logo, title page, photo beside text
        pages = [(400, 7), (34, 3.5), (0, 5), (12, .5), (25, 1.4), (300, 30)]
        def run(command: tuple[str, ...], **_: object) -> mock.Mock:
            if command[0] == "pdftotext":
                return mock.Mock(stdout=b"".join(b"word " * words + b"\f" for words, _ in pages), stderr=b"")
            dark = int(pages[int(command[command.index("-f") + 1]) - 1][1] * 10)
            return mock.Mock(stdout=b"P5\n10 100\n255\n" + b"\x00" * dark + b"\xff" * (1000 - dark), stderr=b"")
        with mock.patch.object(_law.subprocess, "run", run):
            self.assertEqual(_law.scanned_pages(b"%PDF"), [2, 3])
        def japanese(command: tuple[str, ...], **_: object) -> mock.Mock:  # a full page without one space, and a page with a header only
            return mock.Mock(stdout="\f".join(("凧は糸を持つ者に属する。" * 60, "凧の図", "")).encode() if command[0] == "pdftotext" else b"P5\n10 100\n255\n" + b"\x00" * 70 + b"\xff" * 930, stderr=b"")
        with mock.patch.object(_law.subprocess, "run", japanese):
            self.assertEqual(_law.scanned_pages(b"%PDF"), [2])
        with mock.patch.object(_law.subprocess, "run", side_effect=FileNotFoundError), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(_law.scanned_pages(b"%PDF"), [])
        self.assertIn("could not be searched", err.getvalue())

    def test_a_block_page_is_never_stored(self) -> None:
        said = "This website is using a security service to protect itself from online attacks. Please include the Cloudflare Ray ID found at the bottom of this page."
        self.assertTrue(sources._CHALLENGE.search(said))
        denied = 'You don\'t have permission to access "https://open.example/doc" on this server. Reference #18.79ab3341.1766324065'
        for kind, body in (("text/plain", said), ("text/html", f"<html><body><h1>Access Denied</h1><p>{denied}</p><p>{'https://errors.example/ ' * 9}</p></body></html>")):
            with self.assertRaises(SystemExit) as stop, contextlib.redirect_stderr(io.StringIO()):
                sources._store(argparse.Namespace(out=str(self.dir / "new"), expect=None), "https://open.example/doc", None, body.encode(), kind, "https://open.example/doc", NOW, {})
            self.assertEqual(stop.exception.code, _http.EXIT_UPSTREAM, kind)

    def test_only_protocols_of_the_strasbourg_convention_are_sent_to_strasbourg(self) -> None:
        for query, ours in (("Protocol No. 15", True), ("Protocolo 4 CEDH", True), ("Protocol 1 to the Geneva Convention", False), ("Optional Protocol 1 to the Covenant on Civil and Political Rights", False), ("Protocol No. 1 to the African Charter on Human Rights", False)):
            self.assertEqual("Convenio Derechos Humanos" in str(sources.find(query)), ours, query)

    def test_text_of_a_stored_pdf_keeps_its_web_address(self) -> None:
        pdf = self.dir / "treaty.pdf"
        page = mock.Mock(rects=[], curves=[], images=[], chars=[], **{"extract_text.return_value": "The period of four months shall apply."})
        opened = mock.MagicMock(pages=[page])
        opened.__enter__.return_value = opened
        _write_src(self.dir, pdf.name, "%PDF-1.7 x", {"kind": "document", "citation_url": "https://rm.coe.int/treaty", "retrieved_at": NOW})
        for expected in ("https://rm.coe.int/treaty", f"file://{pdf.resolve().as_posix()}"):
            with contextlib.redirect_stdout(io.StringIO()) as out, mock.patch.object(sys, "argv", ["pdf-extract", str(pdf), "--out", str(self.dir / "o"), "--no-tables"]), \
                 mock.patch.object(pdf_extract.pdfplumber, "open", return_value=opened), mock.patch.object(pdf_extract, "pdftotext", return_value=("The period of four months shall apply.", "")):
                pdf_extract.main()
            self.assertEqual(json.loads(out.getvalue().splitlines()[-1])["citation_url"], expected)
            pdf.write_bytes(pdf.read_bytes() + b"\n")  # replaced after the download

    def test_a_case_reads_ten_days_of_the_gazette(self) -> None:
        (self.dir / "case.toml").write_text("", encoding="utf-8")
        def day(date: str, more: bool = False, found: bool = True, sub: str = ".") -> None:
            with contextlib.chdir(self.dir / sub), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                 mock.patch.object(boe, "_boe_json", return_value=({"identificador": "BOE-A-2026-1", "titulo": "x"} if found else {}, "", None)):
                boe.cmd_boe_sumario(argparse.Namespace(date=date, limit=5, more=more))
        (self.dir / "sources").mkdir(exist_ok=True)
        with self.assertRaises(SystemExit):
            day("20251231", found=False)  # a day without a gazette is not counted
        for n in range(1, 11):
            day(f"202601{n:02}", sub="sources" if n % 2 else ".")
        day("20260101")  # a day already read costs nothing
        with self.assertRaises(SystemExit) as stop:
            day("20260111")
        self.assertEqual(stop.exception.code, _http.EXIT_USAGE)
        day("20260111", more=True)

    def test_a_cut_quotation_says_so(self) -> None:
        self.assertEqual(quotes.cut("Version 19"), "'Version 19'")
        self.assertTrue(quotes.cut("a" * 81).endswith("a…'"))

    def test_help_and_skills_do_not_give_away_the_answers_of_the_evals(self) -> None:
        root = Path(__file__).parents[1]
        answers = {i.upper() for case in json.loads((root / "evals/discovery_cases.json").read_text(encoding="utf-8")) for i in case["doc_ids"]} | {"32022R1925R(02)", "STS 868/2026", "2026:3113", "12 JUNE 2026"}
        files = [root / "AGENTS.md", *(p for p in (root / ".agents").rglob("*.*") if p.suffix in (".md", ".json")), *(root / "fazan").glob("*.py"), root / "fazan/registry/sources.toml"]
        told = [(f.name, a) for f in files for a in answers if a in f.read_text(encoding="utf-8").upper()]
        dated = {str(v) for case in json.loads((root / "evals/dated_law.json").read_text(encoding="utf-8")) for v in case["fields"].values() if re.search(r"\d{4}.\d{4}", str(v))}
        # A reference may name the acts in force, as it should; an example has no need to.
        told += [(f.name, a) for f in files if f.name in ("SKILL.md", "law.py", "evidence.py", "sources.py") for a in dated if a in f.read_text(encoding="utf-8")]
        self.assertEqual([(f, a) for f, a in told if (f, a) != ("hudoc.py", "P-ESP-20200914-EN")], [])  # explains a pattern, in the source only

    def test_dated_law_eval_keys_accept_q19_amending_act_and_q29_case_date_wording(self) -> None:
        from evals.score import KEY, score

        by_q = {k["q"]: k for k in KEY}
        q19 = by_q[19]
        q19_sentence = "Subject to paragraph 3 of this Article, Articles 3 to 13, Articles 16 to 24 and Articles 26, 31 and 32 shall apply from 30 December 2026."
        q19_texts = {tuple(cmd): q19_sentence for r in q19["rules"] for cmd in r["texts"]}
        for act in ("32023R1115", "32025R2650"):
            res = score(q19, {"q": 19, "fields": {"already_apply": "no", "apply_from": "2026-12-30"}, "rule_act": act, "rule_quote": q19_sentence}, q19_texts)
            self.assertEqual(res, {"q": 19, "fields": True, "rule_act": True, "sentence": True}, act)

        q29 = by_q[29]
        q29_2024 = "From 18 August 2024, portable batteries, whether or not incorporated into appliances, shall not contain more than 0,01 % of lead (expressed as lead metal) by weight."
        q29_2026 = "From 18 August 2024, portable batteries, whether or not present in and incorporated into appliances, shall not contain more than 0,01 % of lead (expressed as lead metal) by weight."
        q29_texts = {tuple(cmd): (q29_2024 if "2024-09-01" in cmd else q29_2026) for r in q29["rules"] for cmd in r["texts"]}
        self.assertIn(("law", "eu", "text", "32023R1542", "--as-of", "2024-09-01", "--lang", "ENG"), q29_texts)
        for quote in (q29_2024, q29_2026):
            res = score(q29, {"q": 29, "fields": {"already_forbidden": "yes", "forbidden_from": "2024-08-18"}, "rule_act": "32023R1542", "rule_quote": quote}, q29_texts)
            self.assertEqual(res, {"q": 29, "fields": True, "rule_act": True, "sentence": True}, quote)

    def test_dated_law_eval_key_accepts_the_one_euro_company_that_could_already_be_founded(self) -> None:
        from evals.score import KEY, score

        q24 = next(k for k in KEY if k["q"] == 24)
        sentence = "podrán constituirse sociedades de responsabilidad limitada con una cifra de capital social inferior al mínimo legal en los términos previstos en el artículo siguiente."
        texts = {tuple(cmd): sentence for r in q24["rules"] for cmd in r["texts"]}
        for act in ("BOE-A-2013-10074", "BOE-A-2010-10544"):
            res = score(q24, {"q": 24, "fields": {"possible_on_that_day": "yes", "possible_from": "2013-09-29"}, "rule_act": act, "rule_quote": sentence}, texts)
            self.assertEqual(res, {"q": 24, "fields": True, "rule_act": True, "sentence": True}, act)


    def test_eval_accepts_the_act_that_wrote_the_sentence_and_the_marks_of_a_saved_page(self) -> None:
        from evals.score import KEY, act_id, quoted, score

        for q, act, fields, sentence in (
            (5, "BOE-A-2019-3244", {"weeks": 12}, "A partir de 1 de enero de 2020, en el caso de nacimiento, el otro progenitor contará con un periodo de suspensión total de doce semanas"),
            (10, "BOE-A-2020-11043", {"in_effect_on_that_day": "no", "effective_from": "2021-04-02"}, "archivo único electrónico producirán efectos a partir del día 2 de abril de 2021"),
        ):
            key = next(k for k in KEY if k["q"] == q)
            texts = {tuple(cmd): sentence for r in key["rules"] for cmd in r["texts"]}
            self.assertEqual(score(key, {"q": q, "fields": fields, "rule_act": act, "rule_quote": sentence}, texts), {"q": q, "fields": True, "rule_act": True, "sentence": True})
        self.assertTrue(quoted("| 8. Utilizar, sujetando con la mano, dispositivos de telefonía móvil. | 6 | | 9. Arrojar |", "Utilizar, sujetando con la mano, dispositivos de telefonía móvil.\t6", "mano"))
        self.assertTrue(quoted("el anexo I bis , parte I, punto 1.13.", "el anexo I bis, parte I, punto 1.13.", "anexo"))
        for mark in ("[…]", "[...]", "(…)", "…", "..."):  # words left out, however they are marked
            self.assertTrue(quoted("The tenant is obliged to leave the flat within three months.", f"{mark} obliged to leave the flat {mark} three months", "obliged"), mark)
            self.assertFalse(quoted("The tenant is obliged to leave the flat within three months.", f"{mark} obliged to leave the flat {mark} four months", "obliged"), mark)
        noted = "1. Adopts its position as set out3; 2. Asks for an answer within 30 days."  # a footnote number stuck to the word
        self.assertTrue(quoted(noted, "Adopts its position as set out;", "position"))
        self.assertFalse(quoted(noted, "Asks for an answer within days.", "answer"))
        self.assertTrue(quoted("y por ello su duración no podrá ser superior a seis meses.", "Su duración no podrá ser superior a seis meses", "seis"))
        self.assertFalse(quoted("y por ello su duración no podrá ser superior a seis meses.", "Su Duración no podrá ser superior a seis meses", "seis"))
        self.assertTrue(quoted("Holds, by sixteen votes to one, that", "7. Holds, by sixteen votes to one", "sixteen"))
        self.assertEqual(act_id("CETS:213"), "CETS 213")
        self.assertFalse(quoted("el anexo I bis , parte I, punto 1.13.", "el anexo I bis, parte II, punto 1.13.", "anexo"))



if __name__ == "__main__":
    unittest.main()
