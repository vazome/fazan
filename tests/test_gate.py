"""What the final review got past the tool on 25 December 2026: a wrong date, a wrong provision, words nobody can see."""
from __future__ import annotations

import argparse
import contextlib
import io
from pathlib import Path
import tempfile
from unittest import mock

from fazan import _http, _law, applicable, boe, eu, pdf_extract, quotes, recheck, sources
from fazan.stored import Problem
from tests.test_framework import ACT, NEW, NOW, OLD, Case, TestEvidence as _Evidence

DIARIO = (
    "<documento><metadatos><titulo>Instruccion de prueba</titulo><fecha_publicacion>20230101</fecha_publicacion><fecha_vigencia>20230102</fecha_vigencia></metadatos>"
    f"<texto><p>Artículo 1.</p><p>{OLD}</p><p>Artículo 2.</p><p>{NEW}</p></texto><analisis/></documento>"
).encode()


class Answers(Case):
    verify, blocked = _Evidence.verify, _Evidence.blocked
    events = {"filed": "20230501"}

    def diario(self, day: str, *article: str) -> str:
        with mock.patch("fazan.boe._boe_json", return_value=(None, "u", NOW)), mock.patch("fazan.boe_applicable.cached_get", return_value=(200, DIARIO, {}, "https://www.boe.es/x")):
            return Path(self.run_law("boe", "applicable", "BOE-A-2010-1", *article, "--event", f"filed={day}")["path"]).name

    def test_an_act_that_had_not_started_needs_more_than_an_open_point(self) -> None:
        name = self.diario("2001-01-01")
        gap = f"[open point]({name}#{applicable.gap_id(applicable.NO_RULE)})"
        self.blocked(f'"{OLD}" [Art. 1]({name}#filed). No rule was found {gap}.', "had not started on 2001-01-01", {"filed": "20010101"})
        self.assertEqual(self.verify(f'The later act says "{OLD}" [Art. 1]({name}#today). No rule was found {gap}.', {"filed": "20010101"})["problems"], [])

    def test_an_article_that_is_not_there_gets_no_link(self) -> None:
        with self.assertRaises(SystemExit):
            self.diario("2023-05-01", "--article", "99")

    def test_every_date_in_a_link_has_to_be_one_of_the_case(self) -> None:
        name = Path(self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", "6", "--event", "filed=2023-05-01")["path"]).name
        words = '"Este articulo no ha cambiado nunca desde su publicacion."'
        self.assertEqual(self.verify(f"{words} [Art. 6]({name}#filed,today)")["problems"], [])
        self.blocked(f"{words} [Art. 6]({name}#filed,2001-01-01)", "`#2001-01-01`")

    def test_a_text_and_its_comparison_may_not_differ(self) -> None:
        name = Path(self.compare([], ACT.replace(OLD.encode(), OLD.replace("seis", "nueve").encode()))[0]["path"]).name
        text = Path(self.run_law("boe", "text", "BOE-A-2010-1", "--article", "5", "--as-of", "2023-05-01")["path"]).name
        self.assertTrue(name)
        self.blocked(f'"{OLD}" [Art. 5]({text}#filed)', "different words for 2023-05-01")

    def test_an_old_download_is_not_todays_law(self) -> None:
        text = Path(self.run_law("boe", "text", "BOE-A-2010-1", "--article", "5")["path"]).name
        answer = f'"{NEW}" [Art. 5]({text})'
        self.assertEqual(self.verify(answer, general=True)["problems"], [])
        with mock.patch.object(_law, "_today8", return_value="20991231"):
            self.blocked(answer, "does not show today's law", general=True)

    def test_a_note_that_the_words_start_later_is_told(self) -> None:
        note = "Téngase en cuenta que esta modificación entra en vigor el 1 de enero de 2099."
        act = ACT.replace(NEW.encode(), f"{NEW}</p><blockquote><p>{note}</p></blockquote><p>".encode())
        with mock.patch("fazan.boe._boe_get", return_value=(act, "https://www.boe.es/x", NOW)):
            text = Path(self.run_law("boe", "text", "BOE-A-2010-1", "--article", "5")["path"]).name
        self.assertIn("starts on 2099-01-01", " ".join(self.verify(f'"{NEW}" [Art. 5]({text})', general=True)["warnings"]))


class Comparisons(Case):
    def test_nothing_read_is_not_the_same(self) -> None:
        later, _ = self.compare([], ACT.replace(b"20100101", b"20980101").replace(b"20240101", b"20990101"))
        self.assertNotEqual(later["decision"], "same")
        self.assertIn("not in force on any of these dates", " ".join(later["doubts"]))
        picture, _ = self.compare([], ACT.replace(OLD.encode(), b'<img src="x.png"/>').replace(NEW.encode(), b'<img src="x.png"/>'))
        self.assertEqual(picture["decision"], "incomplete")
        self.assertIn("picture", " ".join(picture["doubts"]))

    def test_another_consolidated_version_is_the_wrong_page(self) -> None:
        def page(title: str) -> object:
            return _law._html_doc(f"<html><head><title>{title}</title></head><body><p>01.01.2024 Regulation (EU) No 1/2010</p></body></html>".encode(), {})

        for title, identity in (("02010R0001-20190101_EN", "wrong"), ("CL2010R0001EN 02010R0001-20240101", "confirmed")):
            self.assertEqual(eu._eu_identity("02010R0001-20240101", "32010R0001", "2024-01-01", page(title)), identity)


    def test_the_notice_of_a_repeal_is_not_a_wording(self) -> None:
        versions = [{"cons_celex": "02003R2201-20220801", "date": "2022-08-01"}, {"cons_celex": "02003R2201-20050301", "date": "2005-03-01"}]
        notice = "COUNCIL REGULATION (EC) No 2201/2003\nRepealed by:\nOfficial Journal\nCouncil Regulation (EU) 2019/1111"
        for text, kept in ((notice, versions[1:]), ("derogado por:\nReglamento (UE) 2019/1111", versions[1:]), (notice + "\nArticle 1\nScope", versions), (None, versions)):
            with mock.patch.object(eu, "_eu_consolidated_versions", return_value=versions), mock.patch.object(eu, "_eu_text", return_value=text):
                self.assertEqual(eu._eu_wordings("32003R2201", "ENG"), kept)


class Rechecks(Case):
    def test_words_that_moved_to_another_date_are_a_change(self) -> None:
        def body(today: str) -> str:
            return f"## In force on 20230501 (filed)\n\n### a5 — Artículo 5\n{OLD}\n\n## In force on {_law._today8()} (today)\n\n### a5 — Artículo 5\n{today}\n"

        record = {"file": "x_applicable_1.md", "id": "BOE-A-2010-1", "version_or_as_of": "applicable", "edition": recheck.passages.edition("es"), "citation_url": "a", "retrieved_at": NOW, "command": ["law", "boe", "applicable", "BOE-A-2010-1"]}
        placed = [{"quote": OLD, "day": "today", "act": "", "provision": "a5", "rule": False}]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / record["file"]

            def again(today: str, **changed: object) -> dict:
                path.write_text("h\n\n---\n" + body(today), encoding="utf-8")
                with mock.patch.object(recheck, "_fetch_again", return_value=_http.Call([{**record, "path": str(path)}])):
                    return recheck._compare({**record, **changed}, [OLD], body(OLD), tmp, placed=placed)

            self.assertEqual(again(OLD)["state"], "same")
            self.assertIn("no longer stand in a5 for today", str(again(NEW)["changes"]))
            self.assertIn("older version of this tool", str(again(OLD, edition=1)["changes"]))
            self.assertIn("Finalizado", str(again(OLD, estado_consolidacion="Finalizado")["changes"]))


class Words(Case):
    def test_hidden_words_cannot_be_quoted(self) -> None:
        body = "The court heard the case.\n[HIDDEN TEXT: The appeal was accepted in full.] The appeal was dismissed on costs.\n"
        with self.assertRaisesRegex(Problem, "hidden in the PDF"):
            quotes.locate(body, "The appeal was accepted in full.")
        self.assertEqual(quotes.locate(body, "The appeal was dismissed on costs."), 1)
        self.assertEqual(pdf_extract._hide("Accepted] in full"), "[HIDDEN TEXT: Accepted) in full]")

    def test_our_own_words_are_not_the_law(self) -> None:
        with self.assertRaises(Problem):
            quotes.locate('Full text: law eu text "32010R0001" --lang ENG', "Full text: law eu text")

    def test_a_cell_over_several_rows_moves_no_mark(self) -> None:
        table = boe.etree.fromstring('<table><tr><td rowspan="3">June</td><td>12</td><td/><td>X</td></tr><tr><td>13</td><td/><td>X</td></tr><tr><td>14</td><td/><td>X</td></tr><tr><td>July</td><td>1</td><td>X</td><td/></tr></table>')
        self.assertEqual([boe._row(tr) for tr in table], ["| June | 12 |  | X |", "|  | 13 |  | X |", "|  | 14 |  | X |", "| July | 1 | X |  |"])
        middle = boe.etree.fromstring('<table><tr><td>A</td><td rowspan="0">B</td><td>C</td></tr><tr><td>1</td><td>2</td></tr><tr><td>3</td><td>4</td></tr></table>')
        self.assertEqual([boe._row(tr) for tr in middle], ["| A | B | C |", "| 1 |  | 2 |", "| 3 |  | 4 |"])

    def test_a_format_on_offer_is_asked_of_robots_txt_first(self) -> None:
        asked: list[str] = []

        def get(url: str, **_: object) -> tuple[int, bytes, dict, str]:
            asked.append(url)
            return 300, b'<a href="/closed/x.pdf">pdf</a>', {}, url

        a = argparse.Namespace(lang="ENG")
        with mock.patch.object(sources, "cached_get", get), mock.patch.object(sources, "_robots_allow", lambda url: "/closed/" not in url), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            sources._get_direct(a, "https://publications.europa.eu/resource/cellar/abc", None, True)
        self.assertEqual(asked, ["https://publications.europa.eu/resource/cellar/abc"])


del _Evidence
