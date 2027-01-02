"""Tests for the source registry, `applicable` and the evidence gates. No network."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from fazan import run_cli
from fazan import _http, _law, applicable, boe, boe_applicable, doubts, eu, eu_applicable, eu_articles, evidence, hudoc, kit, law, passages, quotes, recheck, sources, stored
from tests.test_saved_source import as_an_older_edition_wrote_it

OLD = "El plazo para resolver el recurso sera de seis meses desde su presentacion."
NEW = "El plazo para resolver el recurso sera de tres meses desde su presentacion."
RULE = "Los recursos presentados antes de la entrada en vigor se resolveran conforme a la ley anterior."


def _version(day: str, norm: str, text: str, note: str = "") -> str:
    tail = f'<blockquote><p class="nota_pie">Redaccion anterior: "{note}"</p></blockquote>' if note else ""
    return f'<version fecha_publicacion="{day}" fecha_vigencia="{day}" id_norma="{norm}"><p>{text}</p>{tail}</version>'


ACT = (
    '<texto><bloque id="a5" titulo="Artículo 5">'
    + _version("20100101", "BOE-A-2010-1", OLD)
    + _version("20240101", "BOE-A-2023-9", NEW, OLD)
    + '</bloque><bloque id="a6" titulo="Artículo 6">'
    + _version("20100101", "BOE-A-2010-1", "Este articulo no ha cambiado nunca desde su publicacion.")
    + "</bloque></texto>"
).encode()
AMENDING = (
    '<texto><bloque id="a1" titulo="Artículo 1">' + _version("20240101", "BOE-A-2023-9", "Se modifica el articulo 5.")
    + '</bloque><bloque id="dt" titulo="Disposición transitoria única">' + _version("20240101", "BOE-A-2023-9", RULE)
    + "</bloque></texto>"
).encode()
NOW = "2026-12-22T10:00:00Z"


def _boe_get(path: str, *_: object, **__: object) -> tuple[bytes, str, str]:
    return (AMENDING if "BOE-A-2023-9" in path else ACT), "https://www.boe.es" + path, NOW


class Case(unittest.TestCase):
    """A folder with real tool output for one invented act that changed on 2024-01-01."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        meta = {"titulo": "Ley de prueba", "fecha_vigencia": "20100101", "vigencia_agotada": "N"}
        for target, value in (
            ("fazan.boe._boe_get", _boe_get),
            ("fazan.boe_applicable._boe_meta", lambda *_, **__: meta),
            ("fazan.boe._boe_json", lambda *_, **__: ({"data": [{**meta, "referencias": {"posteriores": None}}]}, "u", NOW)),
            ("fazan.boe._boe_index_blocks", lambda *_, **__: [{"id": "a5", "titulo": "Artículo 5"}, {"id": "a6", "titulo": "Artículo 6"}]),
            ("fazan._law._today8", lambda: "20261222"),
            ("fazan.applicable.now_iso", lambda: NOW),
        ):
            p = mock.patch(target, value)
            p.start()
            self.addCleanup(p.stop)

    def run_law(self, *argv: str) -> dict:
        out = io.StringIO()
        args = law.build_parser().parse_args([*argv, "--out", str(self.dir)])
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            args.fn(args)
        return json.loads(out.getvalue().splitlines()[-1])

    def compare(self, later: list[tuple[str, str, str]] | None, act: bytes = ACT, article: str = "5", types: dict[str, str] | None = None, state: str = "Finalizado") -> tuple[dict, str]:
        """`fazan law boe applicable` with BOE's list of later references given as (id, label, words); None for an answer without the list.

        types: what BOE says a document is, for the references whose label leaves that open."""
        def document(_: str, *, params: dict[str, str], **__: object) -> tuple[int, bytes, dict, str]:
            kind = (types or {}).get(params["id"])
            return (200 if kind else 503), f"<documento><metadatos><rango>{kind}</rango><departamento>Tribunal Constitucional</departamento></metadatos><texto><p>x</p></texto></documento>".encode(), {}, "u"

        def answer(path: str, *_: object, **__: object) -> tuple[dict, str, str]:
            rows = [{"id_norma": i, "relacion": {"codigo": "0", "texto": label}, "texto": words} for i, label, words in later or []]
            found = {"posteriores": [{"posterior": rows}] if "BOE-A-2010-1/" in path else None}
            return {"data": [{"titulo": "Ley de prueba", "fecha_vigencia": "20100101", "vigencia_agotada": "N", "estado_consolidacion": {"codigo": "4", "texto": state}, "referencias": None if later is None else found}]}, "u", NOW

        def text(path: str, *_: object, **__: object) -> tuple[bytes, str, str]:
            return (AMENDING if "BOE-A-2023-9" in path else act), "https://www.boe.es" + path, NOW

        with mock.patch("fazan.boe._boe_json", answer), mock.patch("fazan.boe._boe_get", text), mock.patch("fazan.boe_applicable.cached_get", document):
            r = self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", article, "--event", "filed=2023-05-01")
        return r, Path(r["path"]).read_text(encoding="utf-8")


class TestApplicable(Case):
    def test_change_between_events_needs_a_choice_and_prints_the_rule(self) -> None:
        r = self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", "5", "--event", "filed=2023-05-01")
        self.assertEqual((r["decision"], r["rules_found"]), ("choose", 1))
        text = Path(r["path"]).read_text(encoding="utf-8")
        self.assertIn(RULE, text)
        self.assertLess(text.index(OLD), text.index("## In force on 20261222"))

    def test_unchanged_article_is_the_same(self) -> None:
        r = self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", "6", "--event", "filed=2023-05-01")
        self.assertEqual((r["decision"], r["rules_found"], r["gaps"]), ("same", 0, []))

    def test_the_text_of_an_article_tells_boes_warning_about_when_it_applies(self) -> None:
        """An agent read 16 weeks of leave where a transitional provision gave 12: BOE's note stood in the file, unseen."""
        note = b'<blockquote><p class="nota_pie">T\xc3\xa9ngase en cuenta que se aplicar\xc3\xa1 seg\xc3\xban la disposici\xc3\xb3n transitoria primera.</p></blockquote></version>'
        act = ACT.replace(b"publicacion.</p></version>", b"publicacion.</p>" + note)
        for body, told in ((act, True), (ACT, False)):
            err = io.StringIO()
            args = law.build_parser().parse_args(["boe", "text", "BOE-A-2010-1", "--article", "6", "--out", str(self.dir)])
            with mock.patch("fazan.boe._boe_get", lambda path, *_, body=body, **__: (body, "https://www.boe.es" + path, NOW)), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                args.fn(args)
            self.assertEqual("BOE says: Téngase en cuenta que se aplicará según la disposición transitoria primera" in err.getvalue(), told, err.getvalue())
        saved = next(p for p in self.dir.glob("BOE-A-2010-1*.md")).read_text(encoding="utf-8")
        self.assertIn("**In force from:** `20100101` (a provision can start later: see its heading)", saved)

    def test_a_search_without_result_says_what_was_searched(self) -> None:
        old = {"data": [{"identificador": "BOE-A-2007-20555", "titulo": "x", "fecha_publicacion": "20071130"}]}
        for options, answer, wanted in (
            (["consumidores", "--from", "20260101"], old, "1 matched before date filtering"),
            (["consumidores"], {"data": []}, "only the titles of acts, not their text (`--field texto` does that)"),
            (["consumidores", "--field", "texto"], {"data": []}, "BOE searched the text of acts"),
        ):
            err = io.StringIO()
            args = law.build_parser().parse_args(["boe", "search", *options])
            with mock.patch("fazan.boe._boe_json", lambda *_, answer=answer, **__: (answer, "u", NOW)), contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
                args.fn(args)
            self.assertIn(wanted, err.getvalue())
            self.assertIn("does not show that no such law exists", err.getvalue())

    def test_a_search_of_eu_titles_without_result_proves_nothing(self) -> None:
        err = io.StringIO()
        args = law.build_parser().parse_args(["eu", "search", "zebra crossings"])
        with mock.patch("fazan.eu._cellar_sparql", lambda *_, **__: ([], [])), contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            args.fn(args)
        self.assertIn("every word has to be in the title", err.getvalue())
        self.assertIn("does not show that no such act exists", err.getvalue())

    def test_out_is_a_folder_and_not_a_file(self) -> None:
        args = law.build_parser().parse_args(["boe", "text", "BOE-A-2010-1", "--out", str(self.dir / "act.md")])
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            args.fn(args)
        self.assertIn("--out is a folder", err.getvalue())
        self.assertFalse((self.dir / "act.md").exists())

    def test_a_text_that_boe_has_not_kept_up_to_date_is_in_doubt(self) -> None:
        later = [("BOC-j-2026-9", "SE MODIFICA", "el art. 6.4, por Decreto-ley 8/2026"), ("BOE-A-2023-9", "SE MODIFICA", "el art. 5")]
        self.assertEqual([self.compare(later, article="6")[0][k] for k in ("decision", "doubts", "gaps")], ["same", [], []])
        r, text = self.compare(later, article="6", state="Desactualizado")
        self.assertIn("out of date (Desactualizado)", r["doubts"][0])
        self.assertEqual(len(r["gaps"]), 1)  # BOE-A-2023-9 wrote a wording that is printed
        self.assertRegex(r["gaps"][0], r"names the provision compared.*BOC-j-2026-9")
        self.assertIn("**Doubt:**", text)

    def test_a_suspension_that_names_the_article_is_in_doubt_and_a_mere_challenge_is_not(self) -> None:
        for words, doubted in (("7/2026, contra los arts. 2 y 6.3, con suspensión desde el 23 de diciembre de 2026", True), ("7/2026, contra el art. 8, con suspensión", False), ("8/2026: el art. 6 es conforme siempre que se interprete en el sentido indicado", True), ("7/2026, por supuesta inconstitucionalidad del art. 6", False)):
            r, text = self.compare([("BOE-A-2026-3", "Recurso", words)], article="6")
            self.assertEqual((bool(r["doubts"]), len(r["gaps"])), (doubted, 1), words)
            self.assertEqual("as if nothing had happened" in r["gaps"][0], doubted)

    def test_words_written_shortly_before_the_case_come_with_the_rules_of_their_act(self) -> None:
        for limit, recent in ((30000, ["BOE-A-2023-9"]), (10000, [])):
            with mock.patch("fazan.applicable.RECENT", limit):
                r = self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", "5", "--event", "filed=2026-06-01")
            self.assertEqual((r["decision"], r["recent"], bool(r["rules_found"])), ("same", recent, bool(recent)))
            shown = kit.describe(self.dir, {**r, "path": Path(r["path"]).name}, {})
            self.assertEqual((RULE in shown, "add its date and compare again" in shown), (bool(recent),) * 2)

    def test_a_later_start_in_the_acts_own_rules_is_never_the_same(self) -> None:
        """The wording stood unchanged since 2010, but the act said that it applies later (Ley 39/2015, article 17)."""
        for rule in ("El archivo producira efectos a partir del dia 2 de abril de 2025.", "El archivo producira efectos a los dos años de su publicacion."):
            with mock.patch("fazan.boe_applicable._boe_rule_blocks", return_value=([("df", rule)], [])):
                r = self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", "6", "--event", "filed=2012-05-01")
            self.assertEqual(r["decision"], "choose", rule)

    def test_removed_article_is_never_the_same_law(self) -> None:
        with mock.patch("fazan.boe._boe_removed_from", return_value=("20150701", "20150701")):
            r = self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", "6", "--event", "filed=2023-05-01")
        self.assertEqual(r["decision"], "choose")

    @mock.patch("fazan._http.time.sleep", new=lambda seconds: None)  # the pause before a second try
    def test_what_could_not_be_read_is_incomplete_not_the_same(self) -> None:
        with (
            mock.patch("fazan.eu._eu_consolidated_versions", return_value=[]),
            mock.patch("fazan.eu._eu_act_status", return_value=("in_force", "", "2016-04-27")),
            mock.patch("fazan.eu._eu_corrigenda", return_value=[]),
            mock.patch("fazan.eu._eu_amended", return_value=False),
            mock.patch("fazan.eu_applicable._eu_changing_acts", return_value=[]),
            mock.patch("fazan.eu._eu_text", return_value="Artikel 6\nRechtmäßigkeit\nArtikel 99\nSie gilt ab dem 25. Mai 2018."),
        ):
            r = self.run_law("eu", "applicable", "32016R0679", "--article", "6", "--event", "used=2017-07-01", "--lang", "FRA")
        self.assertEqual(r["decision"], "incomplete")

    def test_judgment_is_bound_to_a_provision_by_boes_link_and_never_dropped(self) -> None:
        act = (
            '<texto><bloque id="ac" titulo="Artículo cincuenta y ocho bis">'
            '<version fecha_publicacion="20100101" fecha_vigencia="20100101" id_norma="BOE-A-2010-1"><p>' + OLD + "</p>"
            '<blockquote><p>Se declara la nulidad del inciso indicado por Sentencia del TC 9/2012. Ref. BOE-A-2012-9</p></blockquote></version>'
            # BOE makes a new wording for the judgment and writes its id with another section letter in the note.
            '<version fecha_publicacion="20240201" fecha_vigencia="20240201" id_norma="BOE-A-2024-7"><p>' + OLD + "</p>"
            '<blockquote><p>Se declara inconstitucional y nulo el apartado 1 por Sentencia 7/2024. Ref. BOE-T-2024-7</p></blockquote></version>'
            '</bloque><bloque id="a6" titulo="Artículo 6">'
            '<version fecha_publicacion="20100101" fecha_vigencia="20100101" id_norma="BOE-A-2010-1"><p>Otro.</p>'
            '<blockquote><p>Se declara la nulidad del apartado 2. Ref. BOE-A-2025-6</p></blockquote></version></bloque></texto>'
        ).encode()
        later = [
            ("BOE-A-2024-7", "SE DECLARA", "en el Recurso 1/2023, inconstitucional y nulo el art. 58 bis.1"),
            ("BOE-A-2025-6", "SE DECLARA", "la nulidad del art. 6.2"),
            ("BOE-A-2026-1", "Recurso", "1/2026 promovido contra determinados preceptos"),
            ("BOE-A-2026-2", "ETIQUETA NUEVA", "por supuesta inconstitucionalidad del art. 99"),
        ]
        with mock.patch("fazan.boe._boe_index_blocks", lambda *_, **__: [{"id": "ac", "titulo": "Artículo cincuenta y ocho bis"}]):
            r, text = self.compare(later, act, "58 bis")
            more, _ = self.compare([*later, ("BOE-A-2026-3", "Cuestión", "3/2026")], act, "58 bis")
        here = [g for g in r["gaps"] if "cincuenta y ocho bis:" in g]
        self.assertEqual([g[:12] for g in here], ["BOE-A-2012-9", "BOE-A-2024-7"])  # the first stands only in the note of an old wording
        self.assertIn("inconstitucional y nulo el apartado 1", here[1])
        self.assertEqual(r["decision"], "same")  # a judgment is not an amending act whose rules have to be read
        self.assertEqual([a["id"] for a in r["changing_acts"]], ["BOE-A-2010-1"])
        self.assertIn("BOE-A-2025-6 on BOE-A-2010-1 (Artículo 6)", text)
        self.assertNotIn("BOE-A-2025-6", " ".join(r["gaps"]))
        group = [g for g in r["gaps"] if "to no provision" in g]
        self.assertEqual((len(r["gaps"]), len(group)), (3, 1))
        self.assertTrue(group[0].startswith("2 court ruling(s)"))
        for ref in ("BOE-A-2026-1 on", "BOE-A-2026-2 on"):
            self.assertIn(ref, text)
        self.assertNotIn(group[0], more["gaps"])  # one more challenge asks for a new look
        with self.assertRaisesRegex(evidence.Problem, "note by the editors"):
            quotes.locate(text, "promovido contra determinados preceptos")

    def test_law_about_a_court_is_still_an_amending_act(self) -> None:
        r, text = self.compare([("BOE-A-2023-9", "SE MODIFICA", "el art. 5, sobre el recurso de inconstitucionalidad")], types={"BOE-A-2023-9": "Ley"})
        self.assertEqual((r["decision"], r["gaps"]), ("choose", []))
        self.assertIn(RULE, text)

    def test_the_document_itself_decides_an_unclear_reference(self) -> None:
        """A mention of a court must not remove an amending act, and a new label must not hide a judgment."""
        row = ("BOE-A-2023-9", "SE SUSPENDE", "el art. 5, sobre el Tribunal Supremo, por Ley 1/2023")
        r, text = self.compare([row], types={"BOE-A-2023-9": "Ley"})
        self.assertEqual((r["gaps"], RULE in text), ([], True))
        r, text = self.compare([row])  # BOE does not answer: both readings stay
        self.assertEqual((len(r["gaps"]), RULE in text), (1, True))
        for label, kind, gaps in (("SE DICTA", "Declaración", 1), ("ETIQUETA NUEVA", "Sentencia", 1), ("ETIQUETA NUEVA", "Orden", 0), ("ETIQUETA NUEVA", "", 1)):
            r, _ = self.compare([("BOE-A-2026-2", label, "que no existe contradiccion con el Tratado")], article="6", types={"BOE-A-2026-2": kind})
            self.assertEqual(len(r["gaps"]), gaps, (label, kind))

    def test_a_broken_row_is_kept_and_leaves_the_comparison_incomplete(self) -> None:
        for row in (("", "SE DECLARA", "la nulidad"), ("BOE-A-2026-99", "", "la desestimacion"), ("BOE-A-2026-99", "SE DECLARA", ""), ("", "", "")):
            r, text = self.compare([row], article="6")
            self.assertEqual(r["decision"], "incomplete", row)
            self.assertIn(row[2] or row[0], text)

    def test_a_judgment_on_the_whole_act_counts_for_every_provision(self) -> None:
        opening = '<texto><bloque id="preambulo" tipo="nota_inicial" titulo=""><version fecha_publicacion="20240201" fecha_vigencia="20240201"><p>Norma declarada nula por Sentencia del TC 7/2024. Ref. BOE-A-2024-7</p></version></bloque>'
        act = ACT.replace(b"<texto>", opening.encode(), 1)
        self.assertIn(b"nota_inicial", act)
        r, _ = self.compare([("BOE-A-2024-7", "SE DECLARA", "la nulidad de lo indicado")], act, "6")
        self.assertIn("the whole act", " ".join(r["doubts"]))
        self.assertEqual([g.split(": ")[0] for g in r["gaps"]], ["BOE-A-2024-7 on BOE-A-2010-1, the whole act"])
        r, _ = self.compare([("BOE-A-2024-8", "Recurso", "8/2024 planteado en relación con la norma, con suspensión")], article="6")
        self.assertIn("the whole act", r["gaps"][0])
        text, _ = boe._extract_boe_xml(act)
        self.assertIn(passages.BOE_NOTE + "Norma declarada nula", text)

    def test_two_challenges_in_one_document_are_two_and_keep_their_words(self) -> None:
        one, two = ("BOE-A-2024-5", "Recurso", "1/2024 contra el art. 5"), ("BOE-A-2024-5", "Recurso", "2/2024 contra el art. 6")
        gap = lambda rows, **how: self.compare(rows, article="6", **how)[0]["gaps"]  # noqa: E731
        self.assertNotEqual(gap([one]), gap([one, two]))
        self.assertEqual(gap([one]), gap([("BOE-T-2024-5", *one[1:])]))
        note = "Se declara la nulidad del apartado 2. " + "Con el alcance indicado. " * 30 + "Ref. BOE-A-2024-5"
        act = ACT.replace(b"</version></bloque></texto>", f"<blockquote><p>{note}</p></blockquote></version></bloque></texto>".encode())
        self.assertIn(b"Con el alcance", act)
        gaps = gap([one, two], act=act)
        self.assertEqual(len(gaps), 2)
        self.assertTrue(all(note in g for g in gaps))
        self.assertIn("2/2024 contra el art. 6", gaps[1])

    def test_no_list_of_later_judgments_is_incomplete(self) -> None:
        r, _ = self.compare(None, article="6")
        self.assertEqual(r["decision"], "incomplete")
        self.assertIn("later acts and judgments on BOE-A-2010-1 could not be read", r["gaps"][0])

    def test_general_entry_into_force_delay_does_not_retrigger_after_act_started(self) -> None:
        df4 = ["El presente real decreto entrará en vigor a los seis meses de su publicación en el BOE."]
        self.assertFalse(applicable.starts_later(df4, "20261015", "20250520"))
        self.assertTrue(applicable.starts_later(df4, "20250410", "20250520"))
        partial = ["El presente real decreto entrará en vigor al día siguiente. No obstante, el capítulo III entrará en vigor a los dos años de su publicación."]
        self.assertTrue(applicable.starts_later(partial, "20261015", "20250520"))
        proto15 = ["El artículo 4 del presente Protocolo entrará en vigor tras la expiración de un periodo de seis meses siguientes a la fecha de entrada en vigor."]
        self.assertTrue(applicable.starts_later(proto15, "20220128", "20210801"))

    def test_diario_applicable_and_evidence_pass_for_non_consolidated_act(self) -> None:
        diario_xml = (
            b'<?xml version="1.0" encoding="UTF-8"?><documento>'
            b'<metadatos><identificador>BOE-A-2026-99901</identificador><titulo>Real Decreto de prueba</titulo>'
            b'<fecha_publicacion>20260311</fecha_publicacion><fecha_vigencia>20260312</fecha_vigencia>'
            b'<vigencia_agotada>N</vigencia_agotada><url_eli>https://www.boe.es/eli/es/rd/2026/03/10/222</url_eli></metadatos>'
            b'<analisis><referencias><anteriores/><posteriores/></referencias></analisis>'
            b'<texto><p>Disposici\xc3\xb3n transitoria segunda. Las solicitudes presentadas antes de la entrada en vigor requerir\xc3\xa1n \xc3\xbanicamente un modelo firmado.</p>'
            b'<p>Disposici\xc3\xb3n final segunda. El presente real decreto entrar\xc3\xa1 en vigor el d\xc3\xada siguiente al de su publicaci\xc3\xb3n.</p></texto></documento>'
        )
        with (
            mock.patch("fazan.boe._boe_json", return_value=(None, "u", NOW)),
            mock.patch("fazan.boe_applicable.cached_get", return_value=(200, diario_xml, {_http.RETRIEVED_AT: NOW}, "https://www.boe.es/diario_boe/xml.php?id=BOE-A-2026-99901")),
            mock.patch("fazan.boe.cached_get", return_value=(200, diario_xml, {_http.RETRIEVED_AT: NOW}, "https://www.boe.es/diario_boe/xml.php?id=BOE-A-2026-99901")),
        ):
            app = self.run_law("boe", "applicable", "BOE-A-2026-99901", "--event", "decided=2026-05-12")
            txt = self.run_law("boe", "text", "BOE-A-2026-99901")
            self.assertEqual((app["consolidated"], app["decision"], app["rules_found"]), (False, "same", 2))
            self.assertEqual((txt["consolidated"], txt["amended"]), (False, False))
            for saved in (app, txt):  # the credit BOE asks for; "informativo" is for consolidated texts only
                head = (self.dir / Path(saved["path"]).name).read_text(encoding="utf-8").partition("\n---\n")[0]
                self.assertIn("Basado en datos de la Agencia Estatal Boletín Oficial del Estado", head)
                self.assertNotIn("informativo", head)
            (self.dir / "answer.md").write_text(
                f'Only a signed form is needed: "Las solicitudes presentadas antes de la entrada en vigor requerirán únicamente un modelo firmado." [RD 222/2026]({Path(txt["path"]).name}#decided)\n'
            , encoding="utf-8")
            report = evidence.verify(self.dir / "answer.md", {"decided": "20260512"})
            self.assertEqual(report["result"], "passed", report["problems"])

    def test_an_act_without_a_date_in_boe_starts_when_its_own_words_say(self) -> None:
        start = "La presente Instrucción será aplicada desde el día 2 de agosto de 2026, sin perjuicio de lo dispuesto en el artículo 12.1 del Reglamento (UE) 2022/2065."
        rule = "Los formularios en papel se admiten durante el primer año completo."
        self.assertEqual(boe._own_start([rule, start]), ("20260802", start))
        for text in (
            ["La presente Orden entrará en vigor el 1 de julio de 2026, salvo el artículo 5."],
            ["La presente Orden entrará en vigor el 1 de julio de 2026.", "No obstante, el artículo 5 será aplicable desde el 1 de enero de 2027."],
            ["La presente Orden entrará en vigor el 1 de julio de 2026.", "La presente Orden surtirá efectos desde el 1 de enero de 2026."],
            ["La presente Orden será aplicable hasta el 1 de julio de 2026."],
            ["El Reglamento (UE) 2022/2065 será aplicable desde el 2 de agosto de 2026."],
            ["Se modifica así: «La presente Orden entrará en vigor el 1 de julio de 2026.»"],
        ):
            self.assertEqual(boe._own_start(text), ("", ""), text)
        xml = (
            "<documento><metadatos><identificador>BOE-A-2026-99902</identificador><titulo>Instrucción de prueba</titulo><fecha_publicacion>20260803</fecha_publicacion>"
            f"<fecha_vigencia/><vigencia_agotada>N</vigencia_agotada></metadatos><analisis><referencias><anteriores/><posteriores/></referencias></analisis><texto><p>{rule}</p><p>{start}</p></texto></documento>"
        ).encode()
        with (
            mock.patch("fazan.boe._boe_json", return_value=(None, "u", NOW)),
            mock.patch("fazan.boe_applicable.cached_get", return_value=(200, xml, {_http.RETRIEVED_AT: NOW}, "https://www.boe.es/diario_boe/xml.php?id=BOE-A-2026-99902")),
        ):
            app = self.run_law("boe", "applicable", "BOE-A-2026-99902", "--event", "asked=2025-03-03", "--event", "reply=2026-08-07")
        self.assertEqual((app["act_status"], app["decision"], app["rules_found"]), ({"asked": "not_yet_in_force", "reply": "in_force", "today": "in_force"}, "choose", 1))
        name, days = Path(app["path"]).name, {"asked": "20250303", "reply": "20260807"}
        quoted = f'It says "{rule}" [Instruction]({name}#reply).\n'
        (self.dir / "answer.md").write_text(quoted, encoding="utf-8")
        self.assertEqual(evidence.verify(self.dir / "answer.md", days)["result"], "blocked")
        (self.dir / "answer.md").write_text(quoted + f'\nIt "será aplicada desde el día 2 de agosto de 2026" [start]({name}#rule).\n', encoding="utf-8")
        report = evidence.verify(self.dir / "answer.md", days)
        self.assertEqual(report["result"], "passed", report["problems"])
        self.assertIn("read from its own words", " ".join(report["warnings"]))

    def test_boe_meta_analysis_falls_back_to_diario_xml(self) -> None:
        diario_xml = (
            b'<?xml version="1.0" encoding="UTF-8"?><documento>'
            b'<metadatos><identificador>BOE-A-2021-7554</identificador><titulo>Protocolo 15</titulo></metadatos>'
            b'<analisis><materias><materia>Derechos Humanos</materia></materias>'
            b'<referencias><anteriores><anterior referencia="BOE-A-1999-10148"><palabra>MODIFICA</palabra><texto>el art. 35</texto></anterior></anteriores>'
            b'<posteriores/></referencias></analisis><texto><p>Art\xc3\xadculo 8. Entrada en vigor.</p></texto></documento>'
        )
        out = io.StringIO()
        args = law.build_parser().parse_args(["boe", "meta", "BOE-A-2021-7554", "--analysis"])
        with (
            mock.patch("fazan.boe._boe_json", return_value=(None, "u", NOW)),
            mock.patch("fazan.boe.cached_get", return_value=(200, diario_xml, {_http.RETRIEVED_AT: NOW}, "https://www.boe.es/diario_boe/xml.php?id=BOE-A-2021-7554")),
            contextlib.redirect_stdout(out),
        ):
            args.fn(args)
        data = json.loads(out.getvalue())
        self.assertEqual(data["referencias"]["anteriores"][0]["id_norma"], "BOE-A-1999-10148")

    def test_eu_search_splits_slash_numbers_and_hudoc_splits_multiword_queries(self) -> None:
        captured: list[str] = []
        args = law.build_parser().parse_args(["eu", "search", "2022/1925", "--sector", "3"])
        with (
            mock.patch("fazan.eu._cellar_sparql", side_effect=lambda q, **_: (captured.append(q) or ([], [{"celex": "32022R1925", "date": "2022-09-14", "title": "Regulation (EU) 2022/1925"}]))),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            args.fn(args)
        self.assertIn('"2022" AND "1925"', captured[0])
        self.assertEqual(hudoc._hudoc_query_terms('"1 February 2022" "four-month"'), ['"1 February 2022"', '"four-month"'])
        self.assertEqual(hudoc._hudoc_query_terms("Protocol No. 15 four months"), ['"Protocol"', '"No"', '"15"', '"four"', '"months"'])

    def test_eu_acts_before_those_that_only_change_them(self) -> None:
        asked: list[str] = []
        titles = {"32031R0005": ("Regulation (EU) 2031/5 of 2 May 2031 amending Regulation (EU) 2030/100 on lamps", "1"), "32020L0009": ("Directive (EU) 2020/9 on lamps", "0"), "32030R0100": ("Regulation (EU) 2030/100 on lamps in towers, amending Directive (EU) 2020/9", "1"),
                  "32030D0001": ("Decision 2030/1 on lamps", "1"), "32031Y0001(01)": ("Notice on lamps", "")}
        rows = [{"celex": c, "title": title, "date": "2031-01-01", **({"force": force} if force else {})} for c, (title, force) in titles.items()]
        out = io.StringIO()
        args = law.build_parser().parse_args(["eu", "search", "lamps", "--acts"])
        with mock.patch("fazan.eu._cellar_sparql", side_effect=lambda q, **_: (asked.append(q) or ([], rows))), contextlib.redirect_stdout(out):
            args.fn(args)
        found = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([r["celex"] for r in found], ["32030R0100", "32030D0001", "32031Y0001(01)", "32020L0009", "32031R0005"])
        self.assertEqual([r.get("in_force") for r in found], [True, True, None, False, True])
        self.assertIn(r'^3[0-9]{4}[A-Z]+[0-9]+(\\([0-9]+\\))?$', asked[0], "no corrigendum")
        for text, changes in {"Council Regulation (EC) No 1/99 of 1 May 1999 amending the Staff Rules on pay": True, "Directive 2031/1/EU of 1 May 2031 on the safety of toys and repealing Directive 2009/48/EC": False, "Reglamento (UE) 2031/5 por el que se modifica el Reglamento (UE) 2030/1 relativo a faros": True}.items():
            self.assertEqual(bool(eu._CHANGES_ANOTHER.match(text)), changes, text)

    def test_new_wording_inside_an_amending_act_is_law_not_a_note(self) -> None:
        block = '<bloque id="a1" titulo="Artículo 1"><version fecha_publicacion="20200101" fecha_vigencia="20200101"><p>Queda redactado:</p><blockquote class="sangrado"><p>El plazo es de un mes.</p></blockquote><blockquote><p class="nota_pie">Se modifica.</p></blockquote></version></bloque>'
        text, _ = boe._extract_boe_xml(block.encode(), as_of="20210101")
        self.assertIn("\nEl plazo es de un mes.", text)
        self.assertIn(passages.BOE_NOTE + "Se modifica.", text)

    def test_annulled_words_are_marked_in_the_heading(self) -> None:
        block = '<bloque id="a1" titulo="Artículo 1"><version fecha_publicacion="20200101" fecha_vigencia="20200101"><p>Texto.</p><blockquote><p>{}</p></blockquote></version></bloque>'
        for note, marked in (("Se declara la nulidad del inciso destacado por Sentencia del TS.", True), ("Se declara inconstitucional y nulo el apartado 2.", True), ("Se modifica por el art. 2.", False)):
            text, _ = boe._extract_boe_xml(block.format(note).encode(), as_of="20210101")
            self.assertEqual(passages.ANNULLED in text, marked, note)
            self.assertIn(passages.BOE_NOTE + note, text)

    def test_a_change_that_starts_after_the_date_of_its_wording_is_a_gap_with_its_rules(self) -> None:
        note = "<blockquote><p>Téngase en cuenta que esta modificación, Ref. BOE-A-2023-9, entra en vigor el 1 de febrero de 2025.</p></blockquote></version>"
        r, text = self.compare([], ACT.replace(b"</version>", note.encode()), article="6")
        self.assertIn("starts on 20250201", " ".join(r["gaps"]))
        self.assertEqual((r["decision"], [a["id"] for a in r["changing_acts"]]), ("choose", ["BOE-A-2010-1", "BOE-A-2023-9"]))

    def test_unreadable_amending_act_is_a_gap_not_silence(self) -> None:
        with mock.patch("fazan.boe_applicable.boe_rules", side_effect=SystemExit(4)):
            r = self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", "5", "--event", "filed=2023-05-01")
        self.assertIsNone(r["changing_acts"][-1]["rules"])
        self.assertIn("could not be read", " ".join(r["gaps"]))

    @mock.patch("fazan._http.time.sleep", new=lambda seconds: None)  # the pause before a second try
    def test_repealed_act_is_never_the_same_law(self) -> None:
        """An order placed after the repeal: the act has one status on both dates, yet another act governs."""
        with (
            mock.patch("fazan.eu._eu_consolidated_versions", return_value=[]),
            mock.patch("fazan.eu._eu_act_status", return_value=("not_in_force", "ended", "2011-10-25")),
            mock.patch("fazan.eu_applicable._eu_changing_acts", return_value=[{"c": "32022R1925"}]),
            mock.patch("fazan.eu_applicable._eu_rules", return_value=(["rule"], {}, [])),
            mock.patch("fazan.eu._eu_text", return_value="Article 1\nx"),
            mock.patch("fazan.eu._eu_amending", side_effect=[[], ["32015R0002"]]),
        ):
            r = self.run_law("eu", "applicable", "32012R1215", "--event", "order=2026-08-07")
            amended = self.run_law("eu", "applicable", "32012R1215", "--event", "order=2026-08-07")
        self.assertEqual(r["decision"], "choose")
        self.assertEqual(amended["decision"], "incomplete")
        self.assertIn("without what these acts changed: 32015R0002", " ".join(amended["gaps"]))

    def test_repealing_act_is_kept_even_if_it_entered_into_force_before_the_event(self) -> None:
        rows = [
            {"c": "32022R1925", "p": "x#resource_legal_repeals_resource_legal", "entry": "2022-11-01"},
            {"c": "32015R0001", "p": "x#resource_legal_amends_resource_legal", "entry": "2015-01-01"},
        ]
        with mock.patch("fazan.eu._cellar_sparql", return_value=([], rows)):
            self.assertEqual([r["c"] for r in eu_applicable._eu_changing_acts("32012R1215", "20260807")], ["32022R1925"])

    def test_eu_articles_ignore_cross_references(self) -> None:
        text = "Article 1\nScope\nas in\nArticle 9\nof the Charter\nArticle 2\nEntry into force\nIt shall apply from 2 August 2026.\nArticle 2a\nInserted"
        self.assertEqual(list(eu_articles.articles(text)), ["1", "2", "2a"])
        text = "Artículo 1\nObjeto\nArtículo 3\nTras un artículo suprimido\nArtículo 3\nbis\nInsertado\nANEXO I\nLista"
        self.assertEqual(list(eu_articles.articles(text)), ["1", "3", "3 bis"])
        self.assertNotIn("Lista", eu_articles.articles(text)["3 bis"])

    def test_dates_in_three_languages(self) -> None:
        self.assertEqual(_law.dates_in("2 August 2026, 1 de julio de 2025 et 1er août 2024"), ["20240801", "20250701", "20260802"])

    def test_eu_rules_includes_historical_transitional_wording_when_amended_later(self) -> None:
        versions = [
            {"cons_celex": "02024R1689-20260727", "date": "2026-07-27"},
            {"cons_celex": "02024R1689-20240801", "date": "2024-08-01"},
        ]
        texts = {
            "02024R1689-20260727": "Article 1\nScope\nX\nArticle 113\nEntry into force and application\nIt shall apply from 2 December 2027.",
            "02024R1689-20240801": "Article 1\nScope\nX\nArticle 113\nEntry into force and application\nIt shall apply from 2 August 2026.",
        }
        with (
            mock.patch("fazan.eu._eu_consolidated_versions", return_value=versions),
            mock.patch("fazan.eu._eu_corrigenda", return_value=[]),
            mock.patch("fazan.eu._eu_text", side_effect=lambda c, *_: texts.get(c)),
        ):
            passages, gaps, _ = eu_applicable._eu_rules("32024R1689", "ENG", days=["20250915"])
        self.assertEqual(gaps, {})
        joined = "\n".join(passages)
        self.assertIn("2 December 2027", joined)
        self.assertIn("2 August 2026", joined)
        self.assertIn("earlier wording as of 2025-09-15", joined)


class TestEvidence(Case):
    def setUp(self) -> None:
        super().setUp()
        self.rule_file = Path(self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", "5", "--event", "filed=2023-05-01")["path"]).name
        self.old = Path(self.run_law("boe", "text", "BOE-A-2010-1", "--article", "5", "--as-of", "2023-05-01")["path"]).name
        self.new = Path(self.run_law("boe", "text", "BOE-A-2010-1", "--article", "5")["path"]).name
        self.events = {"filed": "20230501"}
        self.good_answer = (
            f'Six months apply: "{OLD}" [Art. 5]({self.old}#filed)\n\n'
            f'The transitional rule keeps the prior wording: "{RULE}" [Rule]({self.rule_file}#rule)\n'
        )

    def verify(self, answer: str, events: dict[str, str] | None = None, *, general: bool = False) -> dict:
        (self.dir / "answer.md").write_text(answer, encoding="utf-8")
        return evidence.verify(self.dir / "answer.md", {} if general else (self.events if events is None else events), general=general)

    def blocked(self, answer: str, words: str, events: dict[str, str] | None = None, *, general: bool = False) -> None:
        report = self.verify(answer, events, general=general)
        self.assertEqual(report["result"], "blocked", report)
        self.assertIn(words, " ".join(p["problem"] for p in report["problems"]))

    def test_a_link_without_a_date_to_a_text_saved_alone_names_the_comparison_at_once(self) -> None:
        self.blocked(f'"{OLD}" [Art. 5]({self.old})\n\n"{RULE}" [Rule]({self.rule_file}#rule)', "cite the file that `fazan compare` makes")
        told = " ".join(p["problem"] for p in self.verify(f'"{OLD}" [Art. 5]({self.rule_file})\n\n"{RULE}" [Rule]({self.rule_file}#rule)')["problems"])
        self.assertIn("needs a governing-date fragment", told)
        self.assertNotIn("cite the file that", told)

    def test_a_warning_reads_the_wording_of_the_date_named(self) -> None:
        turned = NEW.replace("recurso sera de tres meses", "recurso no sera de seis meses") + " salvo que exista acuerdo."
        act = ACT.replace(NEW.encode(), turned.encode())
        name = Path(self.compare([], act)[0]["path"]).name
        rule = f' The rule: "{RULE}" [Rule]({name}#rule).'
        for day, warned in (("filed", False), ("today", True)):
            report = self.verify(f'It says "sera de seis meses desde su presentacion" [Art. 5]({name}#{day}).' + rule)
            self.assertEqual('"no"' in " ".join(report["warnings"]), warned, report)

    def test_a_date_dropped_from_the_case_is_told_also_for_a_text_saved_by_itself(self) -> None:
        self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", "6", "--event", "filed=2023-05-01", "--event", "reply=2026-06-01")
        text = Path(self.run_law("boe", "text", "BOE-A-2010-1", "--article", "6", "--as-of", "2023-05-01")["path"]).name
        report = self.verify(f'"Este articulo no ha cambiado nunca desde su publicacion." [Art. 6]({text}#filed)')
        self.assertIn("reply 2026-06-01", " ".join(report["warnings"]), report)

    def test_without_any_rule_the_answer_has_to_say_so(self) -> None:
        with mock.patch("fazan.boe_applicable._Rules.add_changing"):
            r = self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", "5", "--event", "filed=2023-05-01", "--event", "signed=2022-05-01")
        self.assertEqual((r["decision"], r["rules_found"], r["gaps"]), ("choose", 0, [applicable.NO_RULE]))
        name, events = Path(r["path"]).name, {**self.events, "signed": "20220501"}
        said = f'It says "{OLD}" [Art. 5]({name}#signed).'
        self.blocked(said, "no rule in the acts read", events)
        report = self.verify(said + f" No rule tells which date governs; this answer takes the signature [open point]({name}#{applicable.gap_id(applicable.NO_RULE)}).", events)
        self.assertEqual(report["result"], "passed", report["problems"])

    def test_a_general_question_cannot_hide_the_dates_of_a_case(self) -> None:
        self.blocked(self.good_answer, "put it back under [events]", general=True)

    def test_every_sentence_without_a_quotation_is_listed_in_full(self) -> None:
        long = "The last day to go to court was Friday 21 October 2026 and " + "nobody checked this sentence " * 4 + "at all"
        report = self.verify(f'# Title\n\n{long}. It says "{OLD}" [Art. 5]({self.old}#filed). See the law too [Art. 5]({self.old}#filed).\n\n1. New.\n2. The court is the Supreme Court.\n')
        self.assertEqual(report["without_a_quotation"], [f"{long}.", "See the law too Art. 5. [link without a quotation]", "The court is the Supreme Court."])
        self.assertEqual(report["counted"], {"quotations": 1, "links": 2})

    def test_sentences_right_after_a_link_or_with_a_date_first_are_listed(self) -> None:
        report = self.verify(f'"{OLD}." [Art. 5]({self.old}#filed) The shop must always refund the price. 25 October 2026 is the last day. No appeal exists.\n')
        self.assertEqual(report["without_a_quotation"], ["The shop must always refund the price.", "25 October 2026 is the last day.", "No appeal exists."])

    def test_doubtful_quotations_and_dates_are_shown_and_do_not_block(self) -> None:
        law = "### a5 — Artículo 5 [vigente desde 20100101]\nEl plazo no correrá durante el mes de agosto. Contará desde la notificación de la resolución expresa o en que deba entenderse desestimado."
        self.assertIn('"no"', doubts.of_quotation(law, "correrá durante el mes de agosto", 1, ""))
        self.assertIn("o en que deba", doubts.of_quotation(law, "Contará desde la notificación de la resolución expresa", 1, ""))
        self.assertEqual(doubts.of_quotation(law, "Contará desde la notificación de la resolución expresa", 1, "o en que deba entenderse desestimado"), "")  # quoted elsewhere
        self.assertEqual(doubts.of_quotation(law, "El plazo no correrá durante el mes de agosto", 1, ""), "")
        self.assertIn("Article 5", doubts.of_label("Article 58", law, 1, "x"))
        self.assertEqual([doubts.of_label(label, law, 1, "x") for label in ("Articles 5 and 6", "the rule")], ["", ""])
        self.assertEqual([bool(doubts.of_label(label, law, 1, "x")) for label in ("Articles 4 and 5", "para. 2", "Art 99", "§ 99", "Articles 3 to 9")], [False, False, True, True, False])
        self.assertIn("salvo que", doubts.of_quotation("El plazo será de dos meses conforme al art. 30, salvo que la norma disponga otro.", "El plazo será de dos meses", 0, ""))
        self.assertIn("salvo que", doubts.of_quotation("El plazo para recurrir, salvo que exista acuerdo, será de dos meses.", "El plazo para recurrir, [...] será de dos meses", 0, ""))
        self.assertIn("No,", doubts.of_quotation("No, en este caso el plazo será de dos meses.", "el plazo será de dos meses", 0, ""))
        chamber = "2. The parties’ submissions to the Grand Chamber\nIt ends early.\n3. The Grand Chamber’s assessment\nIt ends on Sunday."
        self.assertEqual([bool(doubts.of_speaker(chamber, [n], "x", "")) for n in (1, 3)], [True, False])
        for number in ("", "1. ", "II. ", "III ", "IV.", "A. ", "1.2. ", "XVIII. B. "):
            self.assertTrue(doubts.of_speaker(f"## {number}Concurring opinion\nIt ends early.", [1], "x", ""), number)
        self.assertEqual(doubts.of_dates("The reply came after 19 December 2018.", {"reply": "20190110"}), [])
        ruling = "## I. Antecedentes\nEl plazo es de tres meses.\n## II. Fundamentos jurídicos\nEl plazo es de dos meses."
        self.assertIn("Antecedentes", doubts.of_speaker(ruling, [1], "x", "The court held this"))
        self.assertEqual([doubts.of_speaker(ruling, *a) for a in (([1], "x", "The applicant argued this"), ([3], "x", ""), ([1, 3], "x", ""))], ["", "", ""])
        answer = "The reply on 7 August 2026.\n\nThe last day was Monday 12 October 2026.\n\nTwo months end on 12 October."
        events = {"reply": "20260807"}
        self.assertEqual(doubts.of_dates(answer, events), [])
        self.assertIn("Antecedentes", doubts.of_speaker(ruling, [1], "x", "According to the Court, in this tax claim"))
        self.assertEqual(doubts.of_dates("The last day is Friday 12 October, under Law 39/2015 and Act 2018/5.", events), ["12 October is not a Friday"])
        self.assertEqual(doubts.of_dates("## Answer\n\nUntil 12 October.\n\n## Why\n\nIt ends on 2026-10-12.\n\n## Against\n\nA judgment of 10 June 2025.", events), [])
        self.assertIn("no date of the opening", " ".join(doubts.of_dates("## Answer\n\nUntil 2026-11-12.\n\n## Why\n\nIt ends on 2026-10-12.", events)))
        for old, new, told in (("Monday", "Friday", "not a Friday"), ("7 August", "25 August", "2026-08-07 in the case file"), ("Monday 12 October", "Thursday 12 November", "no date of the opening")):
            self.assertIn(told, " ".join(doubts.of_dates(answer.replace(old, new), events)))
        report = self.verify(self.good_answer.replace("[Art. 5]", "[Art. 7]"))
        self.assertEqual(report["result"], "passed", report["problems"])
        self.assertIn("Art. 7", " ".join(report["warnings"]))

    def test_quotations_of_one_word_are_listed_in_one_line(self) -> None:
        """The trader "must" pay stood beside a law that says "may", and nothing told that the word was not compared."""
        link = f"[Art. 5]({self.old}#filed)"
        word = OLD.split()[3]
        silent = (
            f'The rule says "{OLD}" {link}.', f'The rule says "{OLD}" {link}. The word "{word}" decides.',  # the sentence around it is quoted
            f'The case "BOE-A-2010-1" and the note "draft.md" are not quotations. "{OLD}" {link}.', f'It is "30" days. "{OLD}" {link}.', f"The parties' notice and the shop's reply. \"{OLD}\" {link}.",
        )
        for answer in silent:
            self.assertEqual(quotes.one_word_quotes(answer), [], answer)
        told = lambda answer: [w for w in self.verify(answer)["warnings"] if "one word" in w]  # noqa: E731
        for answer, words in (
            (f'The trader "must" pay {link}.', '"must"'),
            (f'The trader «debe» pay, and “shall” {link}.\n\nA "Landlord" is anybody. It "must" be so.\n\n> must', '"debe", "shall", "Landlord", "must"'),
            (f"The trader 'must' pay {link}.", '"must"'), (f'The trader "must." {link}', '"must"'), (f'It "and/or" {link}', '"and/or"'),
            (f'"{OLD}" {link}, and the other law says "{word}" [B]({self.new}).', f'"{word}"'),  # another file has to say it too
        ):
            self.assertEqual([w.partition("nothing: ")[2].partition(". Quote")[0] for w in told(answer)], [words], answer)
        # The word is no proof, and does not count as a quotation that was compared.
        self.assertEqual(self.verify(f'The trader "must" pay {link}.')["counted"]["quotations"], 0)

    def test_a_long_run_of_numerals_does_not_stall_the_check(self) -> None:
        code = "from fazan import doubts; [doubts.of_speaker((run * 100)[:100] + '!\\nIt ends.', [1], 'x', '') for run in ('c', 'c.', 'c ', 'cc.')]"
        subprocess.run([sys.executable, "-c", code], check=True, timeout=20)

    def test_good_answers_pass(self) -> None:
        self.assertEqual(self.verify(self.good_answer)["problems"], [])
        today_answer = f'Three months apply today: "{NEW}" [Art. 5]({self.new})\n'
        with mock.patch.object(evidence, "read_source", side_effect=self._read_as_of_today):
            self.assertEqual(self.verify(today_answer, general=True)["problems"], [])

    @staticmethod
    def _read_as_of_today(path: Path, _read=evidence.read_source) -> tuple[str, dict]:
        body, record = _read(path)
        return body, {**record, "retrieved_at": NOW}

    def test_planted_errors_are_blocked(self) -> None:
        for words, answer, events in (
            ("not found word for word", f'"{OLD.replace("seis", "tres")}" [Art. 5]({self.old}#filed)\n\n"{RULE}" [Rule]({self.rule_file}#rule)', None),
            ("quote the deciding sentence", f'"{OLD}" [Art. 5]({self.old}#filed)', None),
            ("not found word for word", f'"{OLD}" [Art. 5]({self.old}#filed)\n\n"{RULE.replace("anterior", "nueva")}" [Rule]({self.rule_file}#rule)', None),
            ("not the article itself", f'"{OLD}" [Art. 5]({self.old}#filed)\n\n"{OLD}" [Rule]({self.rule_file}#rule)', None),
            ("not for 20230501", f'"{NEW}" [Art. 5]({self.new}#filed)\n\n"{RULE}" [Rule]({self.rule_file}#rule)', None),
            ("note by the editors", f'"{OLD}" [Art. 5]({self.new}#today)\n\n"{RULE}" [Rule]({self.rule_file}#rule)', None),
            ("no `applicable` comparison", f'"{OLD}" [Art. 5]({self.old}#filed)', {"filed": "20230501", "decided": "20240501"}),
            ("does not exist", f'"{OLD}" [Missing](none.md#filed)', None),
            ("needs a governing-date fragment", f'"{OLD}" [Art. 5]({self.old})\n\n"{RULE}" [Rule]({self.rule_file}#rule)', None),
            ("quoted text has no citation", f'"{OLD}"', None),
        ):
            with self.subTest(words):
                self.blocked(answer, words, events)

    def test_six_adversarial_bypasses_are_all_blocked(self) -> None:
        # 1 & 2: Short altered numeric quote ("€900") AND full quote altered when text has "€400"
        rows = [json.loads(x) for x in (self.dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines()]
        for row in rows:
            if row["file"] in (self.old, self.rule_file):  # the text and its comparison hold the same words
                path = self.dir / row["file"]
                path.write_text(path.read_text(encoding="utf-8").replace("seis meses", "400 euros"), encoding="utf-8")
                row["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        (self.dir / "manifest.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        self.blocked(f'The threshold is "900 euros". [Art. 5]({self.old}#filed)\n\n"{RULE}" [Rule]({self.rule_file}#rule)', "not found word for word")
        self.assertEqual(self.verify(f'The threshold is "400 euros". [Art. 5]({self.old}#filed)\n\n"{RULE}" [Rule]({self.rule_file}#rule)')["problems"], [])

        # 3: Correct quotation attached to the WRONG citation link in its paragraph
        self.blocked(
            f'"{NEW}" [Wrong file]({self.old}#filed)\n\n"{NEW}" [Right file]({self.new}#today)\n\n"{RULE}" [Rule]({self.rule_file}#rule)',
            "not found word for word",
        )

        # 4: `decision: incomplete` MUST be blocked even when a `#rule` is supplied
        rows = [json.loads(x) for x in (self.dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines()]
        for row in rows:
            if row["file"] == self.rule_file:
                row["decision"] = "incomplete"
        (self.dir / "manifest.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        self.blocked(
            f'The threshold is "400 euros". [Art. 5]({self.old}#filed)\n\n"{RULE}" [Rule]({self.rule_file}#rule)',
            "is incomplete",
        )

        # 5: Generated diagnostic message cannot pass as `#rule`
        rows = [json.loads(x) for x in (self.dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines()]
        for row in rows:
            if row["file"] == self.rule_file:
                row["decision"] = "choose"
        (self.dir / "manifest.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        app_path = self.dir / self.rule_file
        app_path.write_text(app_path.read_text(encoding="utf-8") + "\nNo transitional or entry-into-force provision found in this act.\n", encoding="utf-8")
        rows = [json.loads(x) for x in (self.dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines()]
        for row in rows:
            if row["file"] == self.rule_file:
                row["sha256"] = hashlib.sha256(app_path.read_bytes()).hexdigest()
        (self.dir / "manifest.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        self.blocked(
            f'The threshold is "400 euros". [Art. 5]({self.old}#filed)\n\n"No transitional or entry-into-force provision found in this act." [Rule]({self.rule_file}#rule)',
            "generated diagnostic text",
        )

    def test_sentence_replaced_by_a_corrigendum_is_blocked(self) -> None:
        wrong, right = "Applications registered before 1 July 2026 follow the old act.", "Applications registered before 2 August 2026 follow the old act."
        body = f"### X Article 84\n{wrong}\n### CORRIGENDUM X\nfor:\n'{wrong}'\n,\nread:\n'{right}'."
        self.assertEqual(quotes.corrected_pairs(body), [(wrong.strip("."), right.strip("."))])
        quotes.not_corrected(right, quotes.corrected_pairs(body))
        for quote in (wrong, f"2. {wrong} And more."):
            with self.assertRaisesRegex(evidence.Problem, "corrigendum replaced"):
                quotes.not_corrected(quote, quotes.corrected_pairs(body))
        self.assertEqual(quotes.corrected_pairs("for: '1 July 2026', read: '2 August 2026'."), [("1 July 2026", "2 August 2026")])

    def test_partly_annulled_article_needs_its_own_note_not_another_provisions_note(self) -> None:
        path = self.dir / self.old
        note = "Se declara la nulidad del inciso destacado por Sentencia del TS de 8 de julio de 2026."
        other_note = "Se declara la nulidad de otro precepto distinto por Sentencia del TC de 1 de enero de 2020."
        text = (
            path.read_text(encoding="utf-8")
            .replace("[new wording", f"[{passages.ANNULLED}; new wording")
            .replace(OLD, f"{OLD}\n{passages.BOE_NOTE}{note}\n### a99 — Artículo 99\nOtro texto.\n{passages.BOE_NOTE}{other_note}")
        )
        path.write_text(text, encoding="utf-8")
        rows = [json.loads(x) for x in (self.dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines()]
        for row in rows:
            if row["file"] == self.old:
                row["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        (self.dir / "manifest.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        self.blocked(self.good_answer, "a court annulled part")
        # Bug C: quoting a note from another provision (a99) must STILL be blocked
        self.blocked(self.good_answer + f'\n"{other_note}" [Other note]({self.old}#annulment)\n', "a court annulled part")
        # Quoting this provision's own annulment note passes
        self.assertEqual(self.verify(self.good_answer + f'\n"{note}" [Annulment note]({self.old}#annulment)\n')["problems"], [])

    def test_quotation_ignores_change_marks_of_consolidated_eu_texts(self) -> None:
        self.assertEqual(quotes.locate("This Regulation shall apply\n▼M1\nfrom ►C1 2 August 2026 ◄ onwards.", "This Regulation shall apply from 2 August 2026 onwards."), 0)

    def test_file_changed_after_download_is_blocked(self) -> None:
        path = self.dir / self.old
        path.write_text(path.read_text(encoding="utf-8").replace("seis", "dos"), encoding="utf-8")
        self.blocked(f'"{OLD.replace("seis", "dos")}" [Art. 5]({self.old}#filed)\n\n"{RULE}" [Rule]({self.rule_file}#rule)', "changed after the download")

    def test_comparison_of_another_article_is_blocked(self) -> None:
        # Remove the a5 applicable record so only a6's applicable file exists
        (self.dir / self.rule_file).unlink()
        rows = [json.loads(x) for x in (self.dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines() if json.loads(x)["file"] != self.rule_file]
        (self.dir / "manifest.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", "6", "--event", "filed=2023-05-01")
        self.blocked(f'"{OLD}" [Art. 5]({self.old}#filed)', "but the quotation is from a5")

    def test_what_the_commands_save_can_be_quoted(self) -> None:
        journal = (
            "<documento><metadatos><titulo>Instruccion de prueba</titulo><fecha_publicacion>20230101</fecha_publicacion><fecha_vigencia>20230102</fecha_vigencia></metadatos>"
            f"<texto><p>Artículo 1.</p><p>{NEW}</p></texto><analisis><referencias><posteriores/></referencias></analisis></documento>"
        ).encode()
        consolidated = self.run_law("boe", "text", "BOE-A-2010-1", "--article", "5")
        with mock.patch("fazan.boe._boe_json", return_value=(None, "u", NOW)), mock.patch("fazan.boe.cached_get", return_value=(200, journal, {_http.RETRIEVED_AT: NOW}, "https://www.boe.es/x")):
            published = self.run_law("boe", "text", "BOE-A-2023-7")
        compared = self.compare([], article="6")[0]
        self.assertEqual([(r["kind"], r["jurisdiction"], r["official"]) for r in (consolidated, published, compared)], [("law", "es", True), ("law", "es", True), ("comparison", "es", True)])
        for step in (lambda: None, lambda: as_an_older_edition_wrote_it(self.dir)):
            step()
            for name in (Path(r["path"]).name for r in (consolidated, published)):
                self.assertEqual(self.verify(f'"{NEW}" [Art.]({name}).', general=True)["problems"], [], name)
                self.blocked(f'"{NEW.replace("tres", "nueve")}" [Art.]({name}).', "not found", general=True)
            answer = f'"Este articulo no ha cambiado nunca desde su publicacion." [Art. 6]({Path(compared["path"]).name}#filed,today).'
            self.assertEqual(self.verify(answer)["problems"], [])
            self.blocked(answer.replace("nunca", "mucho"), "not found")

    def test_a_comparison_from_elsewhere_blocks_also_where_nobody_cites_it(self) -> None:
        name = Path(self.compare([], article="6")[0]["path"]).name
        text = Path(self.run_law("boe", "text", "BOE-A-2010-1", "--article", "6")["path"]).name
        answer = f'"Este articulo no ha cambiado nunca desde su publicacion." [Art. 6]({text}#filed,today).'
        self.assertEqual(self.verify(answer)["problems"], [])
        manifest = self.dir / "manifest.jsonl"
        rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
        manifest.write_text("".join(json.dumps({**row, "official": None} if row["file"] == name else row) + "\n" for row in rows), encoding="utf-8")
        self.blocked(answer, f"{name} does not say that it comes from the official source")

    def test_title_of_a_provision_is_not_a_rule(self) -> None:
        self.assertTrue(evidence._only_a_title(["Disposición final cuarta. Entrada en vigor.", "Esta ley entra en vigor mañana."], 0, "Disposición final cuarta. Entrada en vigor."))
        self.assertFalse(evidence._only_a_title(["Disposición final cuarta. Entrada en vigor.", "Esta ley entra en vigor mañana."], 1, "Esta ley entra en vigor mañana."))

    def test_quoted_rule_does_not_excuse_a_wording_of_another_day(self) -> None:
        """A repealed act kept alive by a rule must still be quoted as it stood on the day."""
        body = "### a5 — Artículo 5 [ACT NOT IN FORCE since 20250520; vigente desde 20220816]\nTexto."
        record = {"act_status": "not_in_force", "version_or_as_of": "20261222", "retrieved_at": NOW, "file": "x.md", "id": "BOE-A-2010-1"}
        with self.assertRaisesRegex(evidence.Problem, "not for 20180101") as wrong:
            evidence.wording_covers(body, record, 1, "20180101")
        self.assertNotIsInstance(wrong.exception, evidence.NotInForce)
        with self.assertRaises(evidence.NotInForce):
            evidence.wording_covers(body, record, 1, "20230101")

    def test_the_reader_understands_every_heading_the_writers_make(self) -> None:
        version = lambda since, words, note="": f'<version fecha_publicacion="{since}" fecha_vigencia="{since}" id_norma="BOE-A-2010-1"><p>{words}</p>{note}</version>'  # noqa: E731
        act = (
            '<texto><bloque id="a5" titulo="Artículo 5">' + version("20100101", OLD, "<blockquote><p>Se declara la nulidad del apartado 2 por Sentencia 1/2020. Ref. BOE-A-2020-1</p></blockquote>")
            + '</bloque><bloque id="a6" titulo="Artículo 6">' + version("20300101", NEW) + "</bloque></texto>"
        ).encode()
        text, _ = boe._extract_boe_xml(act, act_note="ACT NOT IN FORCE since 20250520")
        first, second = [p for p in passages.read(text) if p.heading]
        self.assertEqual((first.provision, first.begins, first.annulled, first.act_over, first.marked, len(first.court_notes)), ("a5", "20100101", True, True, False, 1))
        self.assertEqual((second.provision, second.annulled, second.marked), ("a6", False, True))
        saved = (self.dir / self.rule_file).read_text(encoding="utf-8").partition("\n---\n")[2]
        parts = passages.read(saved)
        self.assertEqual([p.days for p in parts if p.provision == "a5"], [("20230501",), ("20261222",)])
        self.assertTrue(passages.at(parts, saved[: saved.index(RULE)].count("\n")).rule)
        self.assertEqual([n for p in parts for n in range(p.start, p.end)], list(range(len(saved.splitlines()))))  # every line once

    def test_every_gap_of_the_comparison_is_addressed(self) -> None:
        judgment = boe_applicable._Ref("BOE-A-2025-7", "SE DECLARA", "la nulidad del art. 5", True)
        with mock.patch("fazan.boe_applicable._boe_later", side_effect=lambda act: boe_applicable._Later([judgment] if act == "BOE-A-2010-1" else [], True)):
            name = Path(self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", "5", "--event", "filed=2023-05-01")["path"]).name
        gap = applicable.gap_id(stored.load_manifest(self.dir)[name]["gaps"][0])
        self.assertIn(gap, (self.dir / name).read_text(encoding="utf-8"))
        ans = f'"{OLD}" [Art. 5]({self.old}#filed)\n\n"{RULE}" [Rule]({name}#rule)\n'
        self.blocked(ans, "open gap")
        self.assertEqual(self.verify(ans + f"\nJudgment BOE-A-2025-7 was checked and concerns paragraph 9. [Closed {gap}]({name}#{gap})\n")["problems"], [])

    def test_blockquote_binds_to_following_citation_and_rejects_alteration(self) -> None:
        self.assertEqual(self.verify(f"> {OLD}\n\n[Art. 5]({self.old}#filed)\n\n> {RULE}\n\n[Rule]({self.rule_file}#rule)\n")["problems"], [])
        self.blocked(f"> {OLD.replace('seis', 'nueve')}\n\n[Art. 5]({self.old}#filed)\n\n> {RULE}\n\n[Rule]({self.rule_file}#rule)\n", "not found word for word")

    def test_a_quotation_that_holds_a_quoted_word_is_still_checked(self) -> None:
        def words(text: str) -> list[str]:
            return [q[2] for q in quotes._read_quotes(text)]

        for said in ('"“Berth” means a place for a boat."', '“"Berth" means a place for a boat.”', '““Berth” means a place for a boat.”', '""Berth" means a place for a boat."'):
            with self.subTest(said):
                self.assertEqual(words(f"The law says: {said} [§ 5]"), ['Berth" means a place for a boat'])
        two = '"The first one is this rule." is “not the same” as "the second one is that rule."'
        self.assertEqual(words(two), ["The first one is this rule", "not the same", "the second one is that rule"])

    def test_no_sources_is_not_a_pass(self) -> None:
        self.blocked("All fine.", "no stored source is cited", general=True)

    def test_version_fetched_by_number_and_proposals_are_not_todays_law(self) -> None:
        record = {"celex": "02016R0679-20170301", "act_status": "in_force", "retrieved_at": NOW, "requested_as_of": None}
        with self.assertRaisesRegex(evidence.Problem, "fetched by its number"):
            evidence.wording_covers("", record, 0, "20261222")
        evidence.wording_covers("", {**record, "requested_as_of": "20261222"}, 0, "20261222")
        with self.assertRaisesRegex(evidence.Problem, "not a law in force"):
            evidence.wording_covers("", {"celex": "52020PC0610", "act_status": "not_applicable", "retrieved_at": NOW}, 0, "20261222")

    def test_copy_must_be_told(self) -> None:
        for record in ({"via": "firecrawl", "copied_at": "2026-12-21", "retrieved_at": NOW}, {"source_url": "https://web.archive.org/web/2024id_/https://x", "retrieved_at": NOW}):
            self.assertTrue(evidence._copied_through(record))
        self.assertIsNone(evidence._copied_through({"via": "t3-browser", "source_url": "https://www.poderjudicial.es/x", "retrieved_at": NOW}))

    def test_first_published_text_of_an_amended_act_is_blocked(self) -> None:
        record = {"celex": "32016R0679", "act_status": "in_force", "retrieved_at": NOW, "requested_as_of": None}
        with self.assertRaisesRegex(evidence.Problem, "later acts amend it"):
            evidence.wording_covers("", {**record, "amended": True}, 0, "20261222")
        evidence.wording_covers("", {**record, "amended": False}, 0, "20261222")

    def test_quotation_may_not_cross_a_heading_or_hide_words(self) -> None:
        body = "### a\nThe first rule of this act applies.\n### b\nThe second rule of this act applies."
        with self.assertRaises(evidence.Problem):
            quotes.locate(body, "The first rule of this act applies. [...] The second rule of this act applies.")
        self.assertEqual(quotes.locate(body, "The second rule of this act"), 3)
        with self.assertRaises(evidence.Problem):  # the second piece may not overlap the first
            quotes.locate(body, "The second rule of this act [...] rule of this act applies.")

    def test_the_eu_answers_to_the_names_of_its_sites_and_can_be_asked_again(self) -> None:
        for name in ("cellar", "eurlex"):
            asked = ["law", name, "applicable", "32011L0083", "--event", "act=2024-01-01"]
            self.assertEqual(recheck.fresh_command({"retrieved_at": NOW, "command": asked}), asked)
            with mock.patch.object(applicable, "compare") as run:
                law.build_parser.cache_clear()  # a menu built before knows the real one
                self.addCleanup(law.build_parser.cache_clear)
                self.assertEqual(recheck._fetch_again(asked, "out").code, 0)
            self.assertEqual((run.call_args[0][0].celex, run.call_args[1]["country"]), ("32011L0083", eu_applicable.comparison))

    def test_recheck_asks_for_todays_law_again_and_blocks_mutating_commands(self) -> None:
        record = {"retrieved_at": NOW, "command": ["law", "boe", "text", "X", "--as-of", "2026-12-22", "--out", "s"]}
        with mock.patch("fazan._law._today8", lambda: "20261230"):
            self.assertEqual(recheck.fresh_command(record), ["law", "boe", "text", "X", "--as-of", "20261230"])
            cached = {**record, "retrieved_at": "2026-12-01T10:00:00Z", "asked_at": NOW}  # a text from the cache
            self.assertEqual(recheck.fresh_command(cached)[-1], "20261230")
        record["command"][5] = "2023-05-01"
        self.assertEqual(recheck.fresh_command(record), ["law", "boe", "text", "X", "--as-of", "2023-05-01"])
        for forbidden in (["rm", "-r"], ["sources", "add", "x.pdf"], ["sources", "refresh"], ["archive", "save", "https://example.org"]):
            self.assertIsNone(recheck.fresh_command({"retrieved_at": NOW, "command": forbidden}), forbidden)
        self.assertEqual(recheck.fresh_command({"retrieved_at": NOW, "command": ["archive", "fetch", "https://example.org"]}), ["archive", "fetch", "https://example.org"])

    def test_a_source_that_did_not_change_is_the_same_when_the_command_is_run_again(self) -> None:
        def get(out: str) -> None:  # what a command saves: its file as it came, and the text made from it
            for name, words in (("kite.html", b"<p>Kites may fly here.</p>"), ("kite.md", b"Kites may fly here.\n")):
                _http.write_artifact(out, name, words, kind="document", source_url="https://example.org/kite", retrieved_at=NOW, extra={"official": True, "identity": "confirmed", "act_status": "not_applicable", "gaps": []})

        def typed(argv: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            out = io.StringIO()
            with mock.patch.object(sys, "argv", ["sources", *argv[3:]]), contextlib.redirect_stdout(out):
                run_cli(lambda: get(argv[argv.index("--out") + 1]))
            return subprocess.CompletedProcess(argv, 0, out.getvalue(), "")

        folder, out = self.dir / "kites", io.StringIO()
        typed(["", "", "", "get", "https://example.org/kite", "--out", str(folder)])
        with mock.patch.object(recheck.subprocess, "run", side_effect=typed), contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as end:
            recheck._recheck_directory(folder)
        rows = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([(r["file"], r["state"]) for r in rows], [("kite.html", "same"), ("kite.md", "same")], rows)
        self.assertEqual(end.exception.code, 0)

    def test_recheck_answer_rejects_stale_answer_and_directory_audit_marks_quotes_unchecked(self) -> None:
        ans = self.dir / "answer.md"
        ans.write_text(self.good_answer, encoding="utf-8")
        report = evidence.verify(ans, self.events)
        self.assertEqual(report["result"], "passed")
        ans.with_suffix(".check.json").write_text(json.dumps(report), encoding="utf-8")
        # Editing answer.md after verify must fail recheck until re-verified
        ans.write_text(self.good_answer + "\nUnverified edit.\n", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            evidence.cmd_recheck(argparse.Namespace(target=str(ans)))
        self.assertEqual(stop.exception.code, evidence.EXIT_BLOCKED)

        # Directory audit rechecks manifest entries and explicitly sets quotes_checked=False
        out = io.StringIO()
        with mock.patch.object(recheck, "_fetch_again", return_value=_http.Call(code=_http.EXIT_UPSTREAM, error="offline")), contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            evidence.cmd_recheck(argparse.Namespace(target=str(self.dir)))
        rows = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
        self.assertTrue(rows)
        self.assertTrue(all(r["quotes_checked"] is False for r in rows))

    def test_v2_friction_fixes_inline_rule_superset_events_unquoted_disambiguation_and_block_alias(self) -> None:
        # 1. Single paragraph with both `asof` link and `#rule` link: `#rule` must not be starved
        inline = f'The law states "{OLD}" [Art. 5]({self.old}#filed) and the rule states "{RULE}" [Rule]({self.rule_file}#rule).\n'
        self.assertEqual(self.verify(inline)["problems"], [])

        # 2. Unquoted citation to `a5` when `a6` (`same`) is also in manifest must resolve unambiguously to `a5`
        self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", "6", "--event", "filed=2023-05-01")
        unquoted = f'Article 5 sets a six-month deadline [Art. 5]({self.old}#filed).\n\n"{RULE}" [Rule]({self.rule_file}#rule)\n'
        self.assertEqual(self.verify(unquoted)["problems"], [])

        # 3. Superset applicable event set (`filed` + `decided`) satisfies subset (`filed` only)
        sup_app = Path(self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", "6", "--event", "filed=2023-05-01", "--event", "decided=2024-05-01")["path"]).name
        a6_txt = Path(self.run_law("boe", "text", "BOE-A-2010-1", "--article", "6", "--as-of", "2023-05-01")["path"]).name
        self.assertEqual(
            self.verify(f'Article 6 is unchanged: "Este articulo no ha cambiado nunca desde su publicacion." [Art. 6]({a6_txt}#filed) [Comparison]({sup_app})\n')["problems"],
            [],
        )

        # 4. Short BOE block aliases (dt5 / df7) resolve across both numeric (dt-5) and spelled (dfseptima) BOE IDs
        blocks = [{"id": "dt-5", "titulo": "Disposición transitoria quinta"}, {"id": "dfseptima", "titulo": "Disposición final séptima"}]
        self.assertEqual([b["id"] for b in boe._resolve_boe_articles(blocks, "dt5,df7", "BOE-A-2024-1")], ["dt-5", "dfseptima"])

    def test_corrigendum_file_allows_quoting_replaced_text_and_direct_applicable_wins(self) -> None:
        # 1. Citing a corrigendum file directly may quote both `for:` and `read:` to explain the correction
        corr = self.dir / "32022R1925R_02__ENG.md"
        corr_text = "# Corrigendum\n\n---\nfor:\n'It shall apply from 1 July 2026.'\n,\nread:\n'It shall apply from 2 August 2026.'\n"
        corr.write_text(corr_text, encoding="utf-8")
        corr_rec = {
            "file": corr.name, "sha256": hashlib.sha256(corr.read_bytes()).hexdigest(),
            "celex": "32022R1925R(02)", "lang": "ENG", "act_status": "not_applicable",
            "retrieved_at": NOW, "source_url": "https://publications.europa.eu/resource/celex/32022R1925R%2802%29",
        }
        # 2. Direct applicable for BOE-A-2023-9 (`same`) beats indirect BOE-A-2010-1 (`choose`, changing_acts=[BOE-A-2023-9])
        direct_app = self.dir / "BOE-A-2023-9_applicable_direct.md"
        direct_app.write_text("# Which law applied\n\n---\n## In force on 20230501 (filed)\n\n### a1 — Artículo 1 [vigente desde 20230101]\nSe modifica el articulo 5 en todos sus terminos.\n\n## Transitional and application rules\n\n## BOE-A-2023-9\n", encoding="utf-8")
        direct_txt = self.dir / "BOE-A-2023-9_a1.md"
        direct_txt.write_text("# Amending\n\n---\n### a1 — Artículo 1 [vigente desde 20230101]\nSe modifica el articulo 5 en todos sus terminos.\n", encoding="utf-8")
        extra_recs = [
            corr_rec,
            {
                "file": direct_app.name, "sha256": hashlib.sha256(direct_app.read_bytes()).hexdigest(),
                "id": "BOE-A-2023-9", "article": "1", "events": {"filed": "20230501"}, "decision": "same",
                "rules_found": 0, "changing_acts": [{"id": "BOE-A-2023-9", "rules": 0}], "gaps": [],
                "kind": "comparison", "version_or_as_of": "applicable", "edition": passages.edition("es"), "today": "20261222", "retrieved_at": NOW, "source_url": "https://www.boe.es/x",
            },
            {
                "file": direct_txt.name, "sha256": hashlib.sha256(direct_txt.read_bytes()).hexdigest(),
                "id": "BOE-A-2023-9", "consolidated": True, "act_status": "in_force",
                "version_or_as_of": "20230501", "retrieved_at": NOW, "source_url": "https://www.boe.es/y",
            },
        ]
        with (self.dir / "manifest.jsonl").open("a", encoding="utf-8") as fh:
            for r in extra_recs:
                fh.write(json.dumps(r) + "\n")
        ans = (
            f'The corrigendum replaced "It shall apply from 1 July 2026." with "It shall apply from 2 August 2026." [Corrigendum]({corr.name})\n\n'
            f'The amending act says "Se modifica el articulo 5 en todos sus terminos." [Art. 1]({direct_txt.name}#filed)\n'
        )
        self.assertEqual(self.verify(ans)["problems"], [])

    def test_recheck_sees_changed_words_and_status(self) -> None:
        body, record = evidence.read_source(self.dir / self.old)
        record["command"] = ["law", "boe", "text", "X"]
        fresh = self.dir / "fresh"
        fresh.mkdir()

        def compare(text: str, **new: object) -> dict:
            (fresh / self.old).write_text("h\n\n---\n" + text, encoding="utf-8")
            row = {**record, **new, "path": str(fresh / self.old)}
            with mock.patch.object(recheck, "_fetch_again", return_value=_http.Call([row])):
                return recheck._compare(record, [OLD], body, str(fresh))

        self.assertEqual(compare(body)["state"], "same")
        self.assertEqual(compare(body.replace("seis", "tres"))["state"], "changed")
        self.assertEqual(compare(body, act_status="not_in_force")["state"], "changed")
        self.assertEqual(compare(body + "\nOtra frase.")["state"], "text_changed_elsewhere")
        self.assertEqual(compare(body, official=False)["state"], "changed")
        told = {k: record.pop(k) for k in ("jurisdiction", "official")}  # an older record: the law did not change because the new one says more
        self.assertEqual(compare(body, **told)["state"], "same")
        record |= told
        # `check` refuses a text with these, so the recheck may not call it the same.
        self.assertIn("ukpga/2026/9", str(compare(body, unmerged_changes=["ukpga/2026/9"])["changes"]))
        self.assertIn("failed this time", str(compare(body, unmerged_changes=None)["changes"]))
        self.assertEqual(compare(body, unmerged_changes=[])["state"], "same")
        self.assertEqual(compare(body, status_in_open_data="Derogada")["state"], "changed")
        with mock.patch.object(recheck, "_fetch_again", return_value=_http.Call(code=_http.EXIT_UPSTREAM, error="HTTP 503")):
            self.assertEqual(recheck._compare(record, [OLD], body, str(fresh))["state"], "not_rechecked")


    def test_recheck_finds_a_newer_version_and_ignores_the_day_of_the_comparison(self) -> None:
        fresh = self.dir / "fresh"
        fresh.mkdir()
        (fresh / "new.md").write_text("h\n\n---\nThe period is two months for everybody.", encoding="utf-8")
        record = {"file": "old.md", "celex": "02016R0679-20250901", "lang": "ENG", "citation_url": "a", "retrieved_at": NOW, "command": ["law", "eu", "text", "32016R0679"]}
        new = {**record, "celex": "02016R0679-20270101", "citation_url": "b", "path": str(fresh / "new.md")}
        with mock.patch.object(recheck, "_fetch_again", return_value=_http.Call([new])):
            self.assertEqual(recheck._compare(record, ["The period is six months for everybody."], "x", str(fresh))["state"], "changed")
        body, record = evidence.read_source(self.dir / self.rule_file)
        record["command"] = ["law", "boe", "applicable", "X"]
        (fresh / self.rule_file).write_text("h\n\n---\n" + body.replace("20261222 (today)", "20261230 (today)"), encoding="utf-8")
        with mock.patch.object(recheck, "_fetch_again", return_value=_http.Call([{**record, "path": str(fresh / self.rule_file)}])):
            self.assertEqual(recheck._compare(record, [RULE], body, str(fresh))["state"], "same")

    def test_dogc_dated_error_names_dogc_not_boe(self) -> None:
        dogc = {"file": "DOGC_23303029_spa.md", "id": "23303029", "dogc": "9574", "act_status": "unknown", "retrieved_at": NOW}
        with self.assertRaises(evidence.Problem) as ctx:
            evidence.wording_covers("Text body", dogc, 0, "20260101")
        self.assertIn("DOGC", str(ctx.exception))
        self.assertNotIn("BOE gives no start date", str(ctx.exception))

    def test_recheck_directory_compares_binary_pdf_by_hash(self) -> None:
        sub = self.dir / "bin_audit"
        sub.mkdir()
        pdf_bytes = b"%PDF-1.4 sample"
        pdf_path = sub / "doc.pdf"
        pdf_path.write_bytes(pdf_bytes)
        sha = hashlib.sha256(pdf_bytes).hexdigest()
        rec = {
            "file": "doc.pdf", "path": str(pdf_path), "sha256": sha, "citation_url": "https://example.org/doc.pdf",
            "retrieved_at": NOW, "command": ["law", "un", "text", "CEDAW/C/75/D/138/2018"],
        }
        (sub / _http.MANIFEST).write_text(json.dumps(rec) + "\n", encoding="utf-8")
        out = io.StringIO()
        with mock.patch.object(recheck, "_fetch_again", return_value=_http.Call([rec])), contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as stop:
            evidence.cmd_recheck(argparse.Namespace(target=str(sub)))
        self.assertEqual(stop.exception.code, 0)
        self.assertEqual(json.loads(out.getvalue().strip())["state"], "same")
        out2 = io.StringIO()
        with mock.patch.object(recheck, "_fetch_again", return_value=_http.Call([{**rec, "sha256": "0" * 64}])), contextlib.redirect_stdout(out2), self.assertRaises(SystemExit) as stop2:
            evidence.cmd_recheck(argparse.Namespace(target=str(sub)))
        self.assertEqual(stop2.exception.code, evidence.EXIT_BLOCKED)
        self.assertEqual(json.loads(out2.getvalue().strip())["state"], "changed")


class TestSources(unittest.TestCase):
    def test_every_identifier_pattern_matches_its_example_first(self) -> None:
        for _, pattern, example, answer, use in sources.IDENTIFIERS:
            with self.subTest(example):
                self.assertTrue(re.fullmatch(pattern, example))
                self.assertEqual(sources.find(example)[0]["use"], use.format(id=example))

    def test_registry_is_consistent(self) -> None:
        bodies, rows = sources.registry()
        self.assertGreater(len(bodies), 1900)
        self.assertEqual(len({s["id"] for s in rows}), len(rows))
        for s in rows:
            self.assertTrue(set(s["bodies"]) <= set(bodies), s["id"])
            self.assertIn(s["automation"], ("allowed", "browser", "person_only"))
            self.assertEqual(s["automation"] == "person_only", "reason" in s, s["id"])

    def test_find_never_guesses(self) -> None:
        self.assertEqual(sources.find("no such office")[0]["answer"], "UNKNOWN")
        self.assertEqual(sources.find("ombudsman")[0]["answer"], "AMBIGUOUS")
        self.assertEqual(sources.find("EASO")[0]["replaced_by"], ["EUAA"])
        self.assertIn("fazan law eu search --author EUAA", [r["use"] for r in sources.find("European Union Agency for Asylum")])
        self.assertNotIn("TOOL", [r["answer"] for r in sources.find("EDPB")])

    def test_the_law_of_a_country_is_found_by_its_name(self) -> None:
        for query, wanted in (("Poland", "pl/laws"), ("Germany Mietrecht", "de/laws"), ("tenancy law in England", "uk/legislation"), ("Croatia", "eu/n-lex"), ("Czechia", "cz/laws"), ("Slovakia", "sk/laws")):
            self.assertEqual(sources.find(query)[0]["source"], wanted, query)
        self.assertTrue(sources.is_national_law("https://www.legislation.gov.uk/ukpga/2015/15/section/9"))
        for url in ("https://www.boe.es/x", "https://example.org/x", ""):
            self.assertFalse(sources.is_national_law(url), url)

    def test_an_error_page_is_not_the_document(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            sources._check_destination("https://example.org/law/1", "https://example.org/dr/error")
        self.assertIn("error page", err.getvalue())

    def test_acts_named_the_way_people_cite_them(self) -> None:
        for name, use in (
            ("Regulation (EU) No 1215/2012", 'fazan law eu text "32012R1215"'),
            ("Reglamento (UE) 2022/2065", 'fazan law eu text "32022R2065"'),
            ("Directive 95/46/EC", 'fazan law eu text "31995L0046"'),
            ("Regulation (EC) No 1408/71", 'fazan law eu text "31971R1408"'),
            ("Regulation (EC) 2006/2004", 'fazan law eu text "32004R2006"'),
            ("https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX%3A32022R1925R%2802%29", 'fazan law eu text "32022R1925R(02)"'),
            ("Real Decreto 1007/2023", 'fazan law boe search "real decreto 1007/2023"'),
            ("Protocol 15 ECHR", 'web search: site:boe.es "Protocolo" "15" Convenio Derechos Humanos ratificación; then law boe text <its BOE-A number>'),
            ("CETS 213", "fazan sources get https://www.coe.int/en/web/conventions/full-list?module=treaty-detail&treatynum=213"),
        ):
            self.assertEqual(sources.find(name)[0]["use"], use)

    def test_get_leaves_blocked_sites_to_a_person(self) -> None:
        for url, robots in (("https://www.poderjudicial.es/search/x", True), ("https://example.org/a", False)):
            args = argparse.Namespace(url=url, lang="ENG", out="unused", expect=None)
            with (
                mock.patch.object(sources, "_robots_allow", return_value=robots),
                mock.patch.object(sources, "cached_get", side_effect=AssertionError("must not download")),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as stop,
            ):
                sources.cmd_get(args)
            self.assertEqual(stop.exception.code, _http.EXIT_UPSTREAM)

    def test_get_marks_an_unknown_site_as_a_lead(self) -> None:
        page = ("<html><body><article>" + "".join(f"<p>Paragraph {n} explains rule {n} of the tax procedure in plain words.</p>" for n in range(12)) + "</article></body></html>").encode()
        with tempfile.TemporaryDirectory() as out:
            args = argparse.Namespace(url="https://blog.example.org/post", lang="ENG", out=out, expect=None)
            with (
                mock.patch.object(sources, "_robots_allow", return_value=True),
                mock.patch.object(sources, "cached_get", return_value=(200, page, {"content-type": "text/html", _http.RETRIEVED_AT: NOW}, args.url)),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                sources.cmd_get(args)
            self.assertEqual({r["official"] for r in stored.load_manifest(Path(out)).values()}, {False})


    def test_add_refuses_a_page_that_is_not_the_document(self) -> None:
        """An archived court page can open and hold only the legal notice."""
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "page.html"
            page.write_text("<html><body><article>" + "".join(f"<p>Aviso {n}: las resoluciones se difunden para su consulta por los usuarios.</p>" for n in range(12)) + "</article></body></html>", encoding="utf-8")
            args = argparse.Namespace(file=str(page), url="https://www.poderjudicial.es/search/x", via="t3-browser", expect="ECLI:ES:TS:2026:3113", copied_at=None, out=tmp)
            quiet = lambda: (contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()))  # noqa: E731
            out, err = quiet()
            with out, err, self.assertRaises(SystemExit):
                sources.cmd_add(args)
            self.assertEqual(stored.load_manifest(Path(tmp)), {})
            args.expect = "se difunden para su consulta"
            out, err = quiet()
            with out, err:
                sources.cmd_add(args)
            self.assertEqual({(r["via"], r["official"]) for r in stored.load_manifest(Path(tmp)).values()}, {("t3-browser", True)})

    def test_a_file_of_a_site_that_needs_a_browser_is_downloaded(self) -> None:
        for path, direct, opened in (("/doc/Figures_01.PDF", 1, 0), ("/en/decisions", 0, 1)):
            args = argparse.Namespace(url=f"https://www.ombudsman.europa.eu{path}", lang="ENG", out="unused", expect=None)
            with (
                mock.patch.object(sources, "_robots_allow", return_value=True), mock.patch.object(sources, "rate_limit", return_value=True),
                mock.patch.object(sources, "_get_direct") as get, mock.patch.object(sources, "_headless", return_value=(None, "blocked")) as browser,
                contextlib.redirect_stderr(io.StringIO()), contextlib.suppress(SystemExit),
            ):
                sources.cmd_get(args)
            self.assertEqual((get.call_count, browser.call_count), (direct, opened), path)

    def test_browser_is_not_used_around_a_pause_or_for_a_missing_page(self) -> None:
        for code, pause, opened in ((_http.EXIT_UPSTREAM, False, 0), (_http.EXIT_NOT_FOUND, True, 0), (_http.EXIT_UPSTREAM, True, 1)):
            args = argparse.Namespace(url="https://example.org/a", lang="ENG", out="unused", expect=None)
            with (
                mock.patch.object(sources, "_robots_allow", return_value=True),
                mock.patch.object(sources, "_get_direct", side_effect=SystemExit(code)),
                mock.patch.object(sources, "rate_limit", return_value=pause),
                mock.patch.object(sources, "_headless", return_value=(None, "blocked")) as browser,
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                sources.cmd_get(args)
            self.assertEqual(browser.call_count, opened)


class TestRecheckCache(unittest.TestCase):
    def test_no_cache_skips_everything_but_fixed_documents(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp, _http.NO_CACHE: "1"}):
            client = mock.MagicMock()
            client.__enter__.return_value.get.side_effect = lambda url, **_: mock.Mock(status_code=200, content=b"x", headers={}, url=url)
            with mock.patch("fazan._http.make_client", return_value=client):
                for _ in range(2):
                    _http.cached_get("https://a.example/x", ttl_s=99)
                self.assertEqual(client.__enter__.return_value.get.call_count, 2)
                for _ in range(2):
                    _http.cached_get("https://a.example/y", ttl_s=99, fixed=True)
                self.assertEqual(client.__enter__.return_value.get.call_count, 3)


if __name__ == "__main__":
    unittest.main()
