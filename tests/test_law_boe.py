"""Unit tests for BOE improvements in fazan/law.py."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from fazan import _law, boe, eu, law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT


SAMPLE_DIARIO_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<documento fecha_actualizacion="20261117092601">
  <metadatos>
    <identificador>BOE-A-2026-99903</identificador>
    <titulo>Ley 9/2025, de 14 de noviembre, de medidas en materia de consumo.</titulo>
    <fecha_publicacion>20260310</fecha_publicacion>
    <fecha_vigencia>20260101</fecha_vigencia>
    <vigencia_agotada>N</vigencia_agotada>
    <fecha_derogacion/>
    <url_eli>https://www.boe.es/eli/es-ct/l/2025/11/14/9</url_eli>
  </metadatos>
  <analisis>
    <notas><nota>SHOULD NOT APPEAR IN BODY</nota></notas>
  </analisis>
  <texto>
    <p class="articulo">Art\xc3\xadculo 66 ter. Etiqueta del precio.</p>
    <p class="parrafo">Texto real del precepto.</p>
  </texto>
</documento>
"""

SAMPLE_ERROR_XML = b"""<?xml version="1.0"?>
<error><descripcion>Documento con referencia desconocida.</descripcion></error>
"""


class TestLawBoe(unittest.TestCase):
    def test_resolve_article_handles_nbsp_accents_and_multiple(self) -> None:
        blocks = [
            {"id": "a1-2", "titulo": "Art\u00edculo\u00a010"},
            {"id": "a6-5", "titulo": "Art\u00edculo 66 ter."},
            {"id": "dt", "titulo": "Disposici\u00f3n transitoria primera"},
        ]
        res = boe._resolve_boe_articles(blocks, "10, 66 ter, Disposicion transitoria primera", "BOE-TEST")
        self.assertEqual([b["id"] for b in res], ["a1-2", "a6-5", "dt"])

    def test_resolve_article_handles_latin_ordinal_spacing(self) -> None:
        blocks = [
            {"id": "a333bis", "titulo": "Art\u00edculo 333 bis."},
            {"id": "a66ter", "titulo": "Art\u00edculo 66ter"},
            {"id": "a10q", "titulo": "Art\u00edculo 10 qu\u00e1ter"},
            {"id": "a10quin", "titulo": "Art\u00edculo 10 quinquies"},
            {"id": "a348bis", "titulo": "Art\u00edculo trescientos cuarenta y ocho bis"},
        ]
        res = boe._resolve_boe_articles(blocks, "333bis, 66 ter, 10quater, 10-quinquies, 348bis", "BOE-A-1889-4763")
        self.assertEqual([b["id"] for b in res], ["a333bis", "a66ter", "a10q", "a10quin", "a348bis"])
        # Exact block ID still resolves even though it contains a digit before "bis"
        res_id = boe._resolve_boe_articles(blocks, "a333bis", "BOE-A-1889-4763")
        self.assertEqual([b["id"] for b in res_id], ["a333bis"])

    def test_boe_search_zero_matches_reports_date_filter_and_and_hint(self) -> None:
        # Matches exist before --from/--to date filtering
        dated_items = [
            {"identificador": "BOE-A-2021-1", "titulo": "Ley de prueba", "fecha_publicacion": "20210501"},
            {"identificador": "BOE-A-2022-2", "titulo": "Ley de prueba dos", "fecha_publicacion": "20220501"},
        ]
        ns = argparse.Namespace(query="prueba", field="titulo", raw=False, frm="20240101", to="20241231", limit=20)
        stderr = io.StringIO()
        with mock.patch.object(boe, "_boe_json", return_value=({"data": dated_items}, "https://example/s", "2026-01-02T03:04:05Z")), \
             contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as cm:
            boe.cmd_boe_search(ns)
        self.assertEqual(cm.exception.code, EXIT_NOT_FOUND)
        msg = stderr.getvalue()
        self.assertIn("--from 20240101 --to 20241231", msg)
        self.assertIn("2 matched before date filtering", msg)

        # Zero matches even before date filtering, with multiple ANDed words
        ns2 = argparse.Namespace(query="ley reforma codigo civil", field="titulo", raw=False, frm="20240101", to=None, limit=20)
        stderr2 = io.StringIO()
        with mock.patch.object(boe, "_boe_json", return_value=({"data": []}, "https://example/s", "2026-01-02T03:04:05Z")), \
             contextlib.redirect_stderr(stderr2), self.assertRaises(SystemExit) as cm2:
            boe.cmd_boe_search(ns2)
        self.assertEqual(cm2.exception.code, EXIT_NOT_FOUND)
        msg2 = stderr2.getvalue()
        self.assertIn("--from 20240101", msg2)
        self.assertIn("AND", msg2)
        self.assertIn("fewer words", msg2)

    def test_diario_xml_extracts_texto_only(self) -> None:
        meta, body = boe._extract_boe_diario_xml(SAMPLE_DIARIO_XML, "BOE-A-2026-99903")
        self.assertEqual(meta["url_eli"], "https://www.boe.es/eli/es-ct/l/2025/11/14/9")
        self.assertIn("Artículo 66 ter", body)
        self.assertIn("Texto real del precepto.", body)
        self.assertNotIn("SHOULD NOT APPEAR IN BODY", body)

    def test_diario_xml_rejects_error_root_even_on_http_200(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as cm:
            boe._extract_boe_diario_xml(SAMPLE_ERROR_XML, "BOE-A-9999-99999")
        self.assertEqual(cm.exception.code, EXIT_NOT_FOUND)
        self.assertIn("Documento con referencia desconocida", stderr.getvalue())

    def test_diario_xml_rejects_another_document(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            boe._extract_boe_diario_xml(b"<documento><metadatos><identificador>BOE-A-2020-1</identificador></metadatos><texto><p>x</p></texto></documento>", "BOE-A-2020-2")
        self.assertEqual(cm.exception.code, EXIT_UPSTREAM)

    def test_diario_fallback_rejects_as_of_block_article(self) -> None:
        for kwargs in (
            {"as_of": "20200101"},
            {"block": ["a1"]},
            {"article": "1"},
            {"all_versions": True},
        ):
            ns = argparse.Namespace(
                id="BOE-A-2026-99903",
                as_of=kwargs.get("as_of"),
                block=kwargs.get("block"),
                article=kwargs.get("article"),
                all_versions=kwargs.get("all_versions", False),
                out="/tmp",
            )
            stderr = io.StringIO()
            with mock.patch.object(boe, "_boe_json", return_value=(None, "https://example/404", "2026-01-02T03:04:05Z")):
                with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as cm:
                    boe.cmd_boe_text(ns)
            self.assertEqual(cm.exception.code, EXIT_USAGE)
            self.assertIn("cannot be used", stderr.getvalue())

    def test_index_prints_truncation_notice_on_stderr(self) -> None:
        fake_blocks = [{"id": f"a{i}", "titulo": f"Art\u00edculo {i}", "fecha_actualizacion": "20260101"} for i in range(1, 251)]
        ns = argparse.Namespace(id="BOE-A-2000-323", limit=200)
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(boe, "_boe_index_blocks", return_value=fake_blocks):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                boe.cmd_boe_index(ns)
        self.assertEqual(len(stdout.getvalue().strip().splitlines()), 200)
        self.assertIn("showing 200 of 250 blocks", stderr.getvalue())

    def test_desactualizado_emits_warning_and_json_status(self) -> None:
        fake_meta = {
            "data": [
                {
                    "titulo": "Ley 22/2010",
                    "url_eli": "https://www.boe.es/eli/es-ct/l/2010/07/20/22",
                    "vigencia_agotada": "N",
                    "fecha_actualizacion": "20261119T133621Z",
                    "estado_consolidacion": {"codigo": "4", "texto": "Desactualizado"},
                }
            ]
        }
        fake_xml = b"<texto><bloque id='a6-5' titulo='Art\xc3\xadculo 66 ter'><version fecha_vigencia='20260101'><p>Hola</p></version></bloque></texto>"
        with tempfile.TemporaryDirectory() as tmp:
            ns = argparse.Namespace(
                id="BOE-A-2010-99905",
                as_of=None,
                block=["a6-5"],
                article=None,
                all_versions=False,
                out=tmp,
            )
            stdout, stderr = io.StringIO(), io.StringIO()
            with mock.patch.object(boe, "_boe_json", return_value=(fake_meta, "https://example/meta", "2026-01-02T03:04:05Z")), \
                 mock.patch.object(boe, "_boe_get", return_value=(fake_xml, "https://example/a6-5", "2026-01-02T03:04:05Z")):
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    boe.cmd_boe_text(ns)
            rec = json.loads(stdout.getvalue().strip())
            self.assertEqual(rec["estado_consolidacion"], "Desactualizado")
            self.assertTrue(rec["consolidated"])
            self.assertEqual(rec["retrieved_at"], "2026-01-02T03:04:05Z")
            self.assertIn("may lag recent amendments", stderr.getvalue())
            self.assertTrue(Path(rec["path"]).is_file())


class RowTest(unittest.TestCase):
    def test_empty_cells_of_a_table_stay(self) -> None:
        """A table of public holidays: the place of a mark says which region it belongs to."""
        table = boe.etree.fromstring('<table><tr><th rowspan="2">Day</th><th colspan="2">Regions</th></tr><tr><th>Aragon</th><th>Galicia</th></tr><tr><td>7 December</td><td/><td><p>**</p></td></tr></table>')
        self.assertEqual([boe._row(tr) for tr in table], ["| Day | Regions |  |", "|  | Aragon | Galicia |", "| 7 December |  | ** |"])


def _boe_xml(*blocks: str) -> bytes:
    return ("<texto>" + "".join(blocks) + "</texto>").encode()


def _version(vigencia: str, text: str, publicada: str = "20000101") -> str:
    return f"<version id_norma='N' fecha_publicacion='{publicada}' fecha_vigencia='{vigencia}'><p>{text}</p></version>"


class TestBoeInForce(unittest.TestCase):
    REMOVED = "<bloque id='a107' titulo='Art 107' fecha_caducidad='20131204'>" + _version("19850703", "viejo") + "</bloque>"
    # Another article changed on the same day, which is how BOE's data show that 20131204 is the real date.
    LIVE = "<bloque id='a1' titulo='Art 1'>" + _version("19850703", "vigente") + _version("20131204", "vigente hoy", "20130629") + "</bloque>"

    def test_removed_block_is_listed_not_printed_after_removal(self) -> None:
        for as_of in (None, "20131204"):
            body, counts = boe._extract_boe_xml(_boe_xml(self.LIVE, self.REMOVED), as_of=as_of)
            self.assertIn("vigente", body)
            self.assertNotIn("viejo", body)
            self.assertIn("a107 — Art 107: removed since 20131204", body)
            self.assertEqual((counts["included"], counts["removed"]), (1, 1))

    def test_removed_block_is_normal_text_before_removal(self) -> None:
        body, counts = boe._extract_boe_xml(_boe_xml(self.REMOVED), as_of="20131203")
        self.assertIn("viejo", body)
        self.assertNotIn("NOT IN FORCE", body)
        self.assertEqual(counts["removed"], 0)

    def test_requested_or_historical_removed_block_is_marked(self) -> None:
        for kwargs in ({"show_removed": True}, {"all_versions": True}):
            body, _ = boe._extract_boe_xml(_boe_xml(self.LIVE, self.REMOVED), **kwargs)
            self.assertIn("REMOVED since 20131204, NOT IN FORCE", body)
            self.assertIn("viejo", body)

    def test_last_wording_starting_after_caducidad_still_applies_until_replaced(self) -> None:
        block = "<bloque id='a301' fecha_caducidad='20210603'>" + _version("19831115", "uno") + _version("20210903", "dos") + "</bloque>"
        self.assertIn("uno", boe._extract_boe_xml(_boe_xml(block), as_of="20210801")[0])
        self.assertIn("removed since 20210903", boe._extract_boe_xml(_boe_xml(block), as_of="20210903")[0])

    def test_removal_without_usable_date_is_uncertain_in_the_past(self) -> None:
        block = "<bloque id='x' fecha_caducidad='00000001'>" + _version("19550815", "t") + "</bloque>"
        self.assertIn("removed (date not given by BOE)", boe._extract_boe_xml(_boe_xml(block))[0])
        body, counts = boe._extract_boe_xml(_boe_xml(block), as_of="19800101")
        self.assertIn("CHECK: later removed on a date BOE does not give", body)
        self.assertEqual((counts["removed"], counts["undated"]), (0, 1))

    def test_act_status_covers_repealed_expired_and_future_acts(self) -> None:
        repealed = {"vigencia_agotada": "S", "fecha_derogacion": "20210402", "fecha_vigencia": "19930227"}
        expired = {"vigencia_agotada": "S", "fecha_vigencia": "20210326"}
        for meta, cutoff, status in (
            (repealed, _law._today8(), "not_in_force"),
            (repealed, "20210402", "not_in_force"),
            (repealed, "20210401", "in_force"),
            ({"vigencia_agotada": "N", "fecha_anulacion": "20200101", "fecha_vigencia": "20100101"}, "20200101", "not_in_force"),
            (expired, _law._today8(), "not_in_force"),
            (expired, "20220101", "unknown"),
            ({"vigencia_agotada": "N", "fecha_vigencia": "29990101"}, _law._today8(), "not_yet_in_force"),
            (expired, "20200101", "not_yet_in_force"),
            ({"vigencia_agotada": "N"}, _law._today8(), "unknown"),
            ({"vigencia_agotada": "N", "fecha_vigencia": "20100101"}, _law._today8(), "in_force"),
        ):
            self.assertEqual(boe._boe_act_status(meta, cutoff)[0], status, (meta, cutoff))

    def _run_text(self, meta: dict, note: str = "", **kwargs) -> tuple[dict, str, str]:
        ns = argparse.Namespace(**{"id": "BOE-A-1992-26318", "as_of": None, "block": ["a1"], "article": None, "all_versions": False, **kwargs})
        out, err = io.StringIO(), io.StringIO()
        xml = _boe_xml(f"<bloque id='no' tipo='nota_inicial'><p>{note}</p></bloque><bloque id='a1' titulo='Art 1'>" + _version("19930227", "objeto") + _version("29990101", "futuro") + "</bloque>")
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(boe, "_boe_json", return_value=({"data": [meta]}, "https://example/m", "2026-01-02T03:04:05Z")), \
             mock.patch.object(boe, "_boe_get", return_value=(xml, "https://example/a1", "2026-01-02T03:04:05Z")), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            ns.out = tmp
            boe.cmd_boe_text(ns)
            rec = json.loads(out.getvalue())
            return rec, Path(rec["path"]).read_text(encoding="utf-8"), err.getvalue()

    def test_a_later_wording_of_one_provision_is_told(self) -> None:
        meta = {"vigencia_agotada": "N", "fecha_vigencia": "19930227"}
        for today, how in (("20260101", "--all-versions"), ("29990102", "--as-of 2999-01-01")):
            with mock.patch.object(_law, "_today8", return_value=today):
                self.assertIn(f"these words change on 2999-01-01, and a day that they set can move with it. Read the later wording too: {how}\n", self._run_text(meta, as_of="20200101")[2])
        for quiet in ({"all_versions": True}, {"block": None}):
            self.assertNotIn("these words change on", self._run_text(meta, **quiet)[2])

    def test_a_whole_act_names_the_final_provisions_that_change_later(self) -> None:
        meta, two = {"vigencia_agotada": "N", "fecha_vigencia": "20150101"}, _version("20150101", "el 2 de octubre") + _version("20200805", "el 2 de abril")
        xml = _boe_xml("".join(f"<bloque id='{i}' titulo='{t}'>{two}</bloque>" for i, t in (("a1", "Artículo 1"), ("df", "Disposición final séptima"))))
        for asked, told in ({"as_of": "20200115"}, True), ({}, False):
            with mock.patch.object(sys.modules[__name__], "_boe_xml", return_value=xml):
                err = self._run_text(meta, block=None, **asked)[2]
            self.assertEqual("change later, and a day that they set can move with them: Disposición final séptima (2020-08-05). Read" in err, told, err)

    def test_every_block_asked_for_is_saved(self) -> None:
        def saved(*typed: str) -> list[str]:
            a = law.build_parser().parse_args(["boe", "text", "BOE-A-1992-26318", *typed])
            with mock.patch.object(boe, "_boe_json", return_value=({"data": [{}]}, "u", "t")), mock.patch.object(boe, "_write_boe_consolidated_artifact") as write:
                boe.cmd_boe_text(a)
            return [call.kwargs["block_id"] for call in write.call_args_list]

        self.assertEqual(saved("--block", "dt", "--block", "dt-2, df", "--block", "dt"), ["dt", "dt-2", "df"])
        self.assertEqual(saved(), [None])

    def test_a_short_name_given_as_a_block_is_told_apart(self) -> None:
        a, err = argparse.Namespace(id="BOE-A-1992-26318"), io.StringIO()
        with mock.patch.object(boe, "_boe_get", return_value=(None, "u", "t")), mock.patch.object(boe, "_boe_index_blocks", return_value=[{"id": "dttercera", "titulo": "Disposición transitoria tercera"}]), \
             contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            boe._write_boe_consolidated_artifact(a, {}, as_of=None, block_id="dt3")
        self.assertIn("use --article dt3", err.getvalue())

    def test_a_comparison_refuses_a_second_block_or_article(self) -> None:
        for flag in ("--block", "--article"):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
                law.build_parser().parse_args(["boe", "applicable", "BOE-A-1992-26318", "--event", "a=2020-01-01", flag, "a1", flag, "a2"])
            self.assertIn(f"{flag} is given twice", err.getvalue())

    def test_a_disposition_by_its_short_name(self) -> None:
        kinds = {"dt": "transitoria", "df": "final", "da": "adicional"}
        blocks = [{"id": f"{k}-{n}", "titulo": f"Disposición {name} {word}"} for k, name in kinds.items() for n, word in ((4, "cuarta"), (13, "decimotercera"), (21, "vigésima primera"))]
        for asked, wanted in (("DF cuarta", "df-4"), ("transitoria decimotercera", "dt-13"), ("adicional 4", "da-4"), ("disposición final 13", "df-13"), ("dt vigésima primera", "dt-21"), ("Disposición final cuarta", "df-4")):
            self.assertEqual([b["id"] for b in boe._resolve_boe_articles(blocks, asked, "X")], [wanted], asked)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            boe._resolve_boe_articles(blocks, "final quinta", "X")

    def test_article_of_a_repealed_act_is_never_shown_as_in_force(self) -> None:
        meta = {"titulo": "Ley 30/1992", "vigencia_agotada": "S", "fecha_derogacion": "20210402", "fecha_vigencia": "19930227"}
        rec, text, err = self._run_text(meta)
        self.assertEqual(rec["act_status"], "not_in_force")
        heading = next(line for line in text.splitlines() if line.startswith("### "))
        for place in (text.split("---")[0], heading, err):
            self.assertIn("ACT NOT IN FORCE since 20210402", place)
        self.assertNotIn("in force on", text)
        rec, text, _ = self._run_text(meta, as_of="20150101")
        self.assertEqual(rec["act_status"], "in_force")
        self.assertNotIn("NOT IN FORCE", text)

    def test_act_repealed_in_stages_is_uncertain_between_them(self) -> None:
        note = "Norma derogada, con efectos de 2 de octubre de 2016, por la Ley 39/2015. No obstante, hasta el 2 de abril de 2021 ..."
        meta = {"vigencia_agotada": "S", "fecha_derogacion": "20210402", "fecha_vigencia": "19930227"}
        for cutoff, status in (("20161001", "in_force"), ("20161002", "unknown"), ("20210401", "unknown"), ("20210402", "not_in_force")):
            self.assertEqual(boe._boe_act_status(meta, cutoff, note)[0], status, cutoff)
        rec, text, err = self._run_text(meta, as_of="20180101", note=note)
        self.assertEqual(rec["act_status"], "unknown")
        heading = next(line for line in text.splitlines() if line.startswith("### "))
        for place in (heading, err):
            self.assertIn("CHECK: act repealed from 20161002", place)

    SPARED = "Norma derogada, {} las disposiciones finales 2 y 4, por la disposición derogatoria única del Real Decreto 9/2015, de 24 de julio. Ref. BOE-A-2015-99#dd ."

    def _opening(self, *texts: tuple[str, str]) -> tuple[str, str]:
        return boe.opening_note(boe.etree.fromstring(_boe_xml("<bloque id='co' tipo='nota_inicial'>" + "".join(_version(day, words, day) for day, words in texts) + "</bloque>")))

    def test_a_law_repealed_but_for_some_provisions_is_not_in_force(self) -> None:
        """BOE's data say "N" to "repealed" then, and give no day. Until January 2027 such a law counted as in force."""
        meta = {"vigencia_agotada": "N", "fecha_vigencia": "20060728"}
        for word in ("excepto", "salvo"):
            note, day = self._opening(("20060728", "Incluye la corrección de errores publicada en el BOE núm. 100."), ("20150725", self.SPARED.format(word)))
            self.assertEqual(day, "20150725")
            for provision, status in (("a53", "not_in_force"), ("a53bis", "not_in_force"), ("dfsegunda", "unknown"), ("", "unknown")):
                self.assertEqual(boe._boe_act_status(meta, "20150725", note, day, provision)[0], status, provision)
                self.assertEqual(boe._boe_act_status(meta, "20150724", note, day, provision)[0], "in_force", provision)

    def test_an_article_is_only_called_ended_where_the_note_leaves_no_doubt(self) -> None:
        end = "por la disposición derogatoria única de la Ley 6/2023, de 2 de noviembre."
        for spared, ended in (
            ("salvo las disposiciones adicionales tercera, cuarta y quinta, con efectos de 21 de agosto de 2016, ", True), ("excepto las disposiciones adicionales 7, 9, 24 y finales 1, 3, ", True), ("excepto sus disposiciones adicionales, transitorias y finales, ", True),
            ("salvo el art. 59 bis y la disposición adicional décima, ", False), ("salvo los artículos 5, 12 y 19 a 22 y la disposición final, ", False), ("salvo el capítulo VI del título III, ", False),
            ("salvo las disposiciones modificativas de otras normas, ", False), ("en lo que se oponga a esta ley, ", False), ("", False),
        ):
            note, day = self._opening(("20160821", f"Norma derogada, {spared}{end}"))
            self.assertEqual(boe._boe_act_status({"fecha_vigencia": "20060728"}, "20270101", note, day, "a5")[0], "not_in_force" if ended else "unknown", spared)
        still = self.SPARED.format("salvo") + " Téngase en cuenta que el capítulo VII mantendrá su vigencia hasta el 31 de diciembre de 2035."
        self.assertEqual(boe._boe_act_status({"fecha_vigencia": "20060728"}, "20270101", *self._opening(("20160821", still)), "a5")[0], "unknown")
        wider = self._opening(("20150620", "Norma derogada, salvo el art. 5, " + end), ("20151113", self.SPARED.format("salvo")))
        self.assertEqual((wider[1], boe._boe_act_status({"fecha_vigencia": "20060728"}, "20150701", *wider, "a5")[0]), ("20150620", "unknown"), "the first text of the note spared article 5")

    def test_the_day_on_which_a_law_ended_in_part(self) -> None:
        for words, day in (
            ("Norma derogada, salvo el art. 59 bis y la disposición adicional décima, con efectos de 3 de diciembre de 2023, por la disposición derogatoria única", "20231203"),
            ("Norma derogada, salvo el capítulo VI del título III, relativo al patrimonio documental, desde el 21 de mayo de 2019, según establece", "20190521"),
            ("Norma derogada, salvo el art. 5, por la Ley 4/2017, de 13 de julio. Téngase en cuenta que el art. 5 ha quedado derogado, con efectos desde el 12 de septiembre de 2020", "20170901"),
            ("Téngase en cuenta que el art. 5 ha quedado derogado, con efectos desde el 12 de septiembre de 2020", ""),
        ):
            self.assertEqual(self._opening(("20170901", words))[1], day, words)
        undated = boe.opening_note(boe.etree.fromstring(_boe_xml("<bloque id='no' tipo='nota_inicial'><p>Norma derogada, salvo el art. 5.</p></bloque>")))
        self.assertEqual(boe._boe_act_status({"fecha_vigencia": "20060728"}, "20270101", *undated)[0], "unknown", "a repeal without a day is told, and not passed over")
        whole = boe._boe_act_status({"fecha_vigencia": "20060728", "fecha_derogacion": "20190122"}, "20190110", "Norma derogada por Acuerdo del Congreso de los Diputados.", "20190101")
        self.assertEqual(whole[0], "in_force", "a law that ended as a whole has its day in BOE's data")

    def test_one_article_of_a_law_repealed_in_part_is_saved_with_its_end(self) -> None:
        """An article is fetched alone: the note on the whole act stands in another block, whose ID is not always the same."""
        opening = _boe_xml("<bloque id='co' tipo='nota_inicial'>" + _version("20150725", self.SPARED.format("excepto")) + "</bloque>")
        article = _boe_xml("<bloque id='a1' titulo='Art 1'>" + _version("20060728", "objeto") + "</bloque>")
        meta = {"vigencia_agotada": "N", "fecha_vigencia": "20060728"}
        with mock.patch.object(boe, "_boe_index_blocks", return_value=[{"id": "co", "titulo": ""}, {"id": "a1", "titulo": "Art 1"}]), tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(boe, "_boe_get", side_effect=lambda path, *_, **__: (opening if path.endswith("/co") else article, "https://example/a1", "2026-01-02T03:04:05Z")), \
             mock.patch.object(boe, "_boe_json", return_value=({"data": [meta]}, "https://example/m", "2026-01-02T03:04:05Z")), \
             contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            boe.cmd_boe_text(argparse.Namespace(id="BOE-A-2006-9", as_of=None, block=["a1"], article=None, all_versions=False, out=tmp))
            saved = Path(json.loads(out.getvalue())["path"]).read_text(encoding="utf-8")
        self.assertEqual(json.loads(out.getvalue())["act_status"], "not_in_force")
        for place in (err.getvalue(), next(line for line in saved.splitlines() if line.startswith("### "))):
            self.assertIn("ACT NOT IN FORCE since 20150725", place)

    def test_last_published_wording_wins_over_a_later_start_date(self) -> None:
        # A change published in January starts in April; a ruling published in between is the newer text.
        block = ("<bloque id='a71'>" + _version("20230526", "viejo", "20230525") + _version("20250403", "enero", "20250103")
                 + _version("20250228", "anulado", "20250228") + "</bloque>")
        for as_of, check in (("20250301", True), ("20250403", False)):
            body, _ = boe._extract_boe_xml(_boe_xml(block), as_of=as_of)
            self.assertIn("anulado", body)
            self.assertNotIn("enero", body)
            self.assertEqual("CHECK: this text may already contain a change" in body, check)
        self.assertIn("viejo", boe._extract_boe_xml(_boe_xml(block), as_of="20250110")[0])

    def test_removal_takes_effect_with_the_act_that_removes_not_on_its_publication(self) -> None:
        gone = "<bloque id='a617' fecha_caducidad='20150331'>" + _version("19960524", "falta") + "</bloque>"
        other = "<bloque id='a1'>" + _version("19960524", "uno") + _version("20150701", "dos", "20150331") + "</bloque>"
        body, counts = boe._extract_boe_xml(_boe_xml(gone, other), as_of="20150515")
        self.assertIn("falta", body)
        self.assertNotIn("NOT IN FORCE", body)
        self.assertIn("a617: removed since 20150701", boe._extract_boe_xml(_boe_xml(gone, other), as_of="20150701")[0])
        body, counts = boe._extract_boe_xml(_boe_xml(gone), as_of="20150515")
        self.assertIn("CHECK: removed by an act that took effect between 20150331 and 20160331", body)
        self.assertEqual((counts["removed"], counts["undated"]), (0, 1))

    def test_provision_that_starts_before_its_act_is_not_marked_as_future(self) -> None:
        blocks = "<bloque id='df-2'>" + _version("20260717", "ya") + "</bloque>", "<bloque id='a1'>" + _version("29990101", "luego") + "</bloque>"
        body, counts = boe._extract_boe_xml(_boe_xml(*blocks), act_note="ACT NOT YET IN FORCE, starts 29990101", act_starts="29990101")
        early, late = (line for line in body.splitlines() if line.startswith("### "))
        self.assertNotIn("NOT YET IN FORCE", early)
        self.assertIn("NOT YET IN FORCE", late)
        self.assertEqual((counts["included"], counts["future"], counts["skipped"]), (2, 1, 0))

    def test_bad_identifiers_and_foreign_answers_get_the_right_exit_code(self) -> None:
        ns = argparse.Namespace(id="FOO", as_of=None, block=None, article=None, all_versions=False, out="/tmp")
        cases = [(lambda: boe.cmd_boe_text(ns), EXIT_USAGE), (lambda: boe._extract_boe_diario_xml(b"<html><p>x</p></html>", "BOE-A-2020-1"), EXIT_UPSTREAM)]
        for body in (b"[]", b"null"):
            answer = mock.patch.object(boe, "_boe_get", return_value=(body, "https://example/x", "2026-01-02T03:04:05Z"))

            def ask(answer=answer) -> None:
                with answer:
                    boe._boe_json("/x")

            cases.append((ask, EXIT_UPSTREAM))
        for call, code in cases:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                call()
            self.assertEqual(cm.exception.code, code)

    def test_all_versions_is_marked_as_history_and_excludes_as_of(self) -> None:
        meta = {"vigencia_agotada": "N", "fecha_vigencia": "19930227"}
        rec, text, _ = self._run_text(meta, all_versions=True)
        self.assertIn("NOT the law of one date", text)
        self.assertIn("NOT YET IN FORCE, starts 29990101", text)
        self.assertIn("_all-versions", rec["path"])
        with self.assertRaises(SystemExit) as cm:
            self._run_text(meta, all_versions=True, as_of="20200101")
        self.assertEqual(cm.exception.code, EXIT_USAGE)

    def test_answers_that_are_not_law_text_and_impossible_dates_are_refused(self) -> None:
        for body in (b"<html><p>Access Denied</p></html>", b"<html><p>broken", b""):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                boe._extract_boe_xml(body)
            self.assertEqual(cm.exception.code, EXIT_UPSTREAM)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            _law._check_date8("20261359", "--as-of")
        self.assertEqual(cm.exception.code, EXIT_USAGE)

    def test_future_wording_is_never_presented_as_current(self) -> None:
        both = "<bloque id='a1'>" + _version("20000101", "actual") + _version("29990101", "futuro") + "</bloque>"
        body, _ = boe._extract_boe_xml(_boe_xml(both))
        self.assertIn("actual", body)
        self.assertNotIn("futuro", body)
        self.assertIn("new wording from 29990101", body)
        only = "<bloque id='a1'>" + _version("29990101", "futuro") + "</bloque>"
        body, counts = boe._extract_boe_xml(_boe_xml(only))
        self.assertIn("NOT YET IN FORCE, starts 29990101", body)
        self.assertEqual(counts["future"], 1)
        body, _ = boe._extract_boe_xml(_boe_xml(only), as_of="20200101")
        self.assertNotIn("futuro", body)
        self.assertIn("first wording from 29990101", body)

    def test_undated_wording_is_flagged_only_when_newer(self) -> None:
        dated = _version("20200101", "fechado", "20191201")
        body, counts = boe._extract_boe_xml(_boe_xml("<bloque id='n'>" + dated + _version("", "sinfecha", "20260218") + "</bloque>"))
        self.assertIn("fechado", body)
        self.assertIn("CHECK: newer wording published 20260218", body)
        self.assertEqual(counts["undated"], 1)
        _, counts = boe._extract_boe_xml(_boe_xml("<bloque id='n'>" + dated + _version("", "sinfecha", "20000518") + "</bloque>"))
        self.assertEqual(counts["undated"], 0)

    def test_article_number_matches_spelled_out_titles(self) -> None:
        titles = {"1": "Artículo primero", "22": "Artículo veintidós", "31": "Artículo treinta y uno", "100": "Artículo cien",
                  "107": "Artículo ciento siete", "348 bis": "Artículo trescientos cuarenta y ocho bis", "541": "Artículo quinientos cuarenta y uno"}
        titles["1902"] = "Art 1902"
        blocks = [{"id": k, "titulo": v} for k, v in titles.items()]
        self.assertEqual([b["id"] for b in boe._resolve_boe_articles(blocks, ",".join(titles), "T")], list(titles))


class TestEuVersionLabel(unittest.TestCase):
    ACT = [{"doc": "2016-03-09", "entry": "2016-04-12", "end": "9999-12-31"}]

    def _run(self, as_of: str | None, versions: list[dict[str, str]], celex: str = "32016R0679", act: list | None = None) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            ns = argparse.Namespace(celex=celex, lang="ENG", as_of=as_of, out=tmp)
            out = io.StringIO()
            answer = (200, b"<html><body><p>Text</p></body></html>", {RETRIEVED_AT: "2026-01-02T03:04:05Z"}, "https://example/x")
            with mock.patch.object(eu, "_eu_consolidated_versions", return_value=versions), \
                 mock.patch.object(eu, "_cellar_sparql", return_value=([], act or self.ACT)), \
                 mock.patch.object(eu, "_eu_base_celex", return_value="32016R0679"), \
                 mock.patch.object(eu, "_eu_languages", return_value={}), \
                 mock.patch.object(eu, "cached_get", return_value=answer), \
                 contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                eu.cmd_eu_text(ns)
            return json.loads(out.getvalue())

    def test_base_act_is_not_labelled_with_the_requested_date(self) -> None:
        rec = self._run("20160401", [{"date": "2019-05-01", "cons_celex": "02016R0679-20190501"}])
        self.assertEqual((rec["version_or_as_of"], rec["requested_as_of"]), ("base_act_as_published", "20160401"))
        self.assertEqual(rec["retrieved_at"], "2026-01-02T03:04:05Z")
        self.assertEqual(rec["source_sha256"], hashlib.sha256(b"<html><body><p>Text</p></body></html>").hexdigest())

    def _run_formats(self, answers: dict[str, tuple[int, bytes]]) -> tuple[dict | None, list[str], str]:
        asked: list[str] = []

        def fake_get(url: str, **kw):
            asked.append(kw["headers"]["Accept"])
            status, body = answers.get(asked[-1], (404, b"cellar:x does not hold a content datastream of the requested type]"))
            return status, body, {RETRIEVED_AT: "2026-01-02T03:04:05Z"}, "https://example/x"

        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(eu, "cached_get", side_effect=fake_get), \
             mock.patch.object(eu, "_eu_languages", return_value={"62025CJ0402": ("", ["FRA"])}), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                eu.cmd_eu_text(argparse.Namespace(celex="62025CJ0402", lang="ENG", as_of=None, out=tmp))
            except SystemExit as exc:
                self.assertEqual(exc.code, EXIT_NOT_FOUND)
        return (json.loads(out.getvalue()) if out.getvalue() else None), asked, err.getvalue()

    def test_judgment_held_only_as_html_or_pdf_is_found(self) -> None:
        rec, _, _ = self._run_formats({"text/html": (200, b"<html><body><p>Judgment</p></body></html>")})
        self.assertEqual(rec["format"], "markdown_from_html")
        rec, _, _ = self._run_formats({"application/pdf;type=pdfa1a": (200, b"%PDF-1.7")})
        self.assertEqual(rec["format"], "pdf")

    def test_unknown_document_and_missing_language_are_told_apart(self) -> None:
        rec, asked, err = self._run_formats({eu.CELLAR_FORMATS[0]: (404, b"Resource [system 'celex' - id 'X'] not found.")})
        self.assertIsNone(rec)
        self.assertEqual(len(asked), 1)
        self.assertIn("does not know this CELEX", err)
        _, asked, err = self._run_formats({})
        self.assertEqual(len(asked), len(eu.CELLAR_FORMATS))
        self.assertIn("try another --lang. Languages with a text: FRA", err)

    def test_consolidated_version_and_date_before_the_act(self) -> None:
        rec = self._run("20200101", [{"date": "2019-05-01", "cons_celex": "02016R0679-20190501"}])
        self.assertEqual((rec["celex"], rec["version_or_as_of"]), ("02016R0679-20190501", "consolidated:2019-05-01"))
        for before_the_act in ("20100101", "20160308"):
            with self.assertRaises(SystemExit) as cm:
                self._run(before_the_act, [])
            self.assertEqual(cm.exception.code, EXIT_NOT_FOUND)

    def test_as_of_also_governs_a_consolidated_celex(self) -> None:
        versions = [{"date": "2019-05-01", "cons_celex": "02016R0679-20190501"}, {"date": "", "cons_celex": "02016R0679-X"},
                    {"date": "2017-03-01", "cons_celex": "02016R0679-20170301"}]
        rec = self._run("20180101", versions, celex="02016R0679-20190501")
        self.assertEqual((rec["celex"], rec["version_or_as_of"]), ("02016R0679-20170301", "consolidated:2017-03-01"))
        rec = self._run("20160501", versions, celex="02016R0679-20190501")
        self.assertEqual((rec["celex"], rec["version_or_as_of"]), ("32016R0679", "base_act_as_published"))
        rec = self._run(None, versions, celex="02016R0679-20190501")
        self.assertEqual((rec["celex"], rec["version_or_as_of"]), ("02016R0679-20190501", "consolidated:2019-05-01"))

    def test_status_of_eu_acts(self) -> None:
        ended = [{"doc": "2011-10-25", "entry": "2011-12-12", "end": "2026-08-01"}]
        for as_of, act, status in (("20260801", ended, "in_force"), ("20260802", ended, "not_in_force"),
                                   ("20111101", ended, "not_yet_in_force"), ("20160501", None, "in_force")):
            celex = "32011L0083" if act else "32016R0679"
            self.assertEqual(self._run(as_of, [], celex=celex, act=act)["act_status"], status)


if __name__ == "__main__":
    unittest.main()
