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

from fazan import _http, _law, boe, eu, law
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
            with mock.patch.object(boe, "_boe_json", return_value=(None, "https://example/404", "2026-01-02T03:04:05Z")), mock.patch.object(boe, "whole", return_value=None):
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

    def test_the_act_stands_alone_in_its_answer_and_is_asked_for_anew(self) -> None:
        """The answer of the BOE holds ELI data with elements called `version` too, and an act read from the store must not stand for a new one."""
        act = b"<response><data><metadatos><identificador>BOE-A-2020-1</identificador></metadatos><analisis/><metadata-eli><version>x</version></metadata-eli><texto><bloque id='a1' titulo='Art 1'><version fecha_vigencia='20200101' fecha_publicacion='20191201'><p>Uno.</p></version></bloque></texto></data></response>"
        asked = []
        with mock.patch.object(boe, "_boe_get", lambda path, _, ttl_s=0, **__: asked.append(ttl_s) or (act, "u", "t")), _http.run_cache():
            stored, fresh, again = boe.whole("BOE-A-2020-1", ttl_s=900), boe.whole("BOE-A-2020-1"), boe.whole("BOE-A-2020-1")
        self.assertEqual((asked, fresh is again, fresh is stored), ([900, 0], True, False))
        self.assertEqual((len(fresh.root.xpath("//*[local-name()='version']")), boe._boe_versions(fresh.root), fresh.index), (1, boe._boe_versions(stored.root), [{"id": "a1", "titulo": "Art 1"}]))

    def test_every_block_asked_for_is_saved(self) -> None:
        def saved(*typed: str) -> list[str]:
            a = law.build_parser().parse_args(["boe", "text", "BOE-A-1992-26318", *typed])
            act = boe.Whole({}, None, [], boe.etree.fromstring("<texto/>"), "u", "t")
            with mock.patch.object(boe, "_boe_json", return_value=({"data": [{}]}, "u", "t")), mock.patch.object(boe, "whole", return_value=act), \
                 mock.patch.object(boe, "_write_boe_consolidated_artifact") as write, mock.patch.object(boe, "save_wording", write):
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
        blocks.append({"id": "ani-2", "titulo": "ANEXO II"})
        for asked, wanted in (("DF cuarta", "df-4"), ("transitoria decimotercera", "dt-13"), ("adicional 4", "da-4"), ("disposición final 13", "df-13"), ("dt vigésima primera", "dt-21"), ("Disposición final cuarta", "df-4"),
                              ("dt.13", "dt-13"), ("D.T. 13", "dt-13"), ("d. f. 4", "df-4"), ("DT 13ª", "dt-13"), ("da. 21", "da-21"), ("dfcuarta", "df-4"), ("anexoii", "ani-2"), ("anexo II", "ani-2")):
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
        self.assertEqual(rec["act_dates"], {"fecha_vigencia": "19930227", "fecha_derogacion": "20210402", "vigencia_agotada": "S"}, "a search for another day needs them")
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
        # In October 2026 two decrees of one day changed Article 10 of the rent act from two days on. BOE put both into one wording without a date,
        # and the older wording was printed alone, as "the same words as before".
        self.assertIn("sinfecha", body)
        self.assertIn("no effective date in BOE data, published 20260218", body)
        self.assertEqual(body.count("CHECK: newer wording"), 1, "only the older wording needs the warning")
        body, _ = boe._extract_boe_xml(_boe_xml("<bloque id='n'>" + dated + _version("", "sinfecha", "20260218") + "</bloque>"), as_of="20260101")
        self.assertNotIn("sinfecha", body, "before its publication it cannot have applied")
        _, counts = boe._extract_boe_xml(_boe_xml("<bloque id='n'>" + dated + _version("", "sinfecha", "20000518") + "</bloque>"))
        self.assertEqual(counts["undated"], 0)

    def test_a_part_that_has_effect_on_another_day_than_its_wording_is_told(self) -> None:
        """BOE gives one day for a whole wording. The VAT rate of 21 % stands in a wording of 15 July 2012 and was owed from 1 September: it was
        shown for 31 August, as the only one, under the word COMPLETE."""
        old = _version("20100701", "Uno. Dieciocho.", "20091224")
        below = "<blockquote><p>Se modifica el apartado 1, con efectos desde el 1 de septiembre de 2012, por el art. 23 del Decreto. Ref. {}.</p></blockquote>"
        above = "<blockquote class='noDesde20120901'><p>Atención: esta actualización del apartado 1 surte efectos desde el 1 de septiembre de 2012.</p></blockquote>"
        for note in (above, below.format("N")):
            new = _version("20120715", "Uno. Veintiuno.", "20120714").replace("<p>", note + "<p>", 1) if note == above else _version("20120715", "Uno. Veintiuno.", "20120714").replace("</version>", note + "</version>")
            xml = _boe_xml("<bloque id='a90'>" + old + new + "</bloque>")
            body, counts = boe._extract_boe_xml(xml, as_of="20120831")
            self.assertEqual((body.count("Dieciocho"), body.count("Veintiuno"), counts["undated"]), (1, 1, 1), note)
            self.assertIn("CHECK: a part of this wording has effect only from 20120901", body)
            self.assertIn("CHECK: the next wording had replaced it, but a part of that has effect only from 20120901", body)
            for day in ("20120901", "20130101", None):
                body, counts = boe._extract_boe_xml(xml, as_of=day)
                self.assertEqual(("Dieciocho" in body, "CHECK" in body, counts["undated"]), (False, False, 0), f"{day}: {note}")
            body, _ = boe._extract_boe_xml(xml, as_of="20120714")
            self.assertEqual(("Veintiuno" in body, "CHECK" in body), (False, False))
        for other in (below.format("OTRA"), below.format("N1"), above.replace("20120901", "99999999").replace("septiembre", "x")):  # the note of an older change, and one without an end
            new = _version("20120715", "Uno. Veintiuno.", "20120714").replace("</version>", other + "</version>")
            body, _ = boe._extract_boe_xml(_boe_xml("<bloque id='a90'>" + old + new + "</bloque>"), as_of="20120831")
            self.assertEqual(("Dieciocho" in body, "CHECK" in body), (False, False), other)

    def test_a_part_that_had_effect_before_its_wording_starts_is_told(self) -> None:
        """An act of 31 December 1994 raised a rate "con efectos desde el 1 de enero de 1995", and BOE starts the wording on 20 January."""
        new = _version("19950120", "Uno. Dieciséis.", "19941231").replace("</version>", "<blockquote><p>Se modifica, con efectos desde el 1 de enero de 1995, por el art. 78. Ref. N</p></blockquote></version>")
        xml = _boe_xml("<bloque id='a90'>" + _version("19930101", "Uno. Quince.", "19921229") + new + "</bloque>")
        body, counts = boe._extract_boe_xml(xml, as_of="19950110")
        self.assertEqual(("Quince" in body, "Dieciséis" in body, counts["undated"]), (True, True, 1))
        self.assertIn("CHECK: BOE starts this wording on 19950120, and a part of it had effect already from 19950101", body)
        self.assertIn("CHECK: a part of the next wording had effect already from 19950101", body)
        body, _ = boe._extract_boe_xml(xml, as_of="19941231")
        self.assertEqual(("Dieciséis" in body, "CHECK" in body), (False, False))
        body, _ = boe._extract_boe_xml(xml, as_of="19950121")
        self.assertEqual(("Quince" in body, "CHECK" in body), (False, False))

    def _noted(self, starts: str, words: str, *notes: str, act: str = "BOE-A-2024-7", published: str = "") -> str:
        below = "".join(f"<p class='nota_pie'>{note}</p>" for note in notes)
        return _version(starts, words, published or starts).replace("id_norma='N'", f"id_norma='{act}'").replace("</version>", f"<blockquote>{below}</blockquote></version>")

    def test_every_way_in_which_boe_says_from_when_a_change_has_effect_is_read(self) -> None:
        """Only "con efectos desde" and "con efectos de" were read. The rates of a tax "para los períodos impositivos que se inicien a partir del
        1 de enero" were shown for the last days of December, as the law of that day and without a word. In 129 laws 125 provisions had such a day."""
        ref = "por el art. 3 de la Ley 7/2024, de 20 de diciembre. Ref. BOE-A-2024-7#a3"
        old = _version("20200101", "Al 25 por ciento.")
        for notes in (
            (f"Se modifica, con efectos para los períodos impositivos que se inicien a partir del 1 de enero de 2025, {ref}",),
            (f"Se modifica, con efectos para los periodos impositivos iniciados a partir de 1 de enero de 2025 y vigencia indefinida, {ref}",),
            (f"Se modifica el apartado 1, con efectos a partir de 1 de enero de 2025, {ref}",),
            (f"Téngase en cuenta que esta actualización, establecida {ref}, produce efectos desde el 1 de enero de 2025.",),
            (f"Téngase en cuenta que no será de aplicación hasta el 1 de enero de 2025 lo previsto en el apartado 1, {ref}",),
            (f"Se modifica {ref}", "Esta modificación surte efectos desde el 1 de enero de 2025, según establece la disposición final 4 de la citada Ley."),
            (f"Se modifica {ref}", "Téngase en cuenta que esta modificación será de aplicación para los ejercicios que se inicien a partir del 1 de enero de 2025."),
            (f"Se modifica {ref}", "La modificación del apartado 1 entra en vigor el 1 de enero de 2025, según la disposición final 4."),
            (f"Se modifica {ref}", "El apartado 1 se aplicará a partir del 1 de enero de 2025, según establece la disposición final 8 de la citada Ley."),
            (f"Se modifica {ref}", "Téngase en cuenta que las previsiones sobre el registro entrarán en vigor el 1 de enero de 2025."),
            (f"Se modifica {ref}", "Aplicable a los periodos de liquidación que se inicien desde el 1 de enero de 2025, según la disposición final 5."),
            (f"Se modifica {ref}", "Esta modificación tiene efectos respecto de las cuotas devengadas desde el 1 de enero de 2025."),
            (f"Se modifica {ref}", "Esta actualización entra en vigor el 22 de diciembre de 2024, salvo el apartado 1, que lo hará el 1 de enero de 2025."),
            (f"Se modifica {ref}", "Téngase en cuenta que hasta el día 1 de enero de 2025 continuará siendo de aplicación lo previsto en la redacción anterior."),
        ):
            xml = _boe_xml("<bloque id='a29'>" + old + self._noted("20241222", "Al 20 por ciento.", *notes) + "</bloque>")
            body, counts = boe._extract_boe_xml(xml, as_of="20241227")
            self.assertEqual((body.count("Al 25"), body.count("Al 20"), counts["undated"]), (1, 1, 1), notes)
            self.assertIn("CHECK: a part of this wording has effect only from 20250101", body)
            for day, alone in (("20241221", "Al 25"), ("20250101", "Al 20")):
                body, counts = boe._extract_boe_xml(xml, as_of=day)
                self.assertEqual((alone in body, body.count(" por ciento."), "CHECK" in body, counts["undated"]), (True, 1, False, 0), (day, notes))

    def test_a_day_of_effect_that_is_not_of_this_wording_is_left_alone(self) -> None:
        old = _version("20200101", "Al 25 por ciento.")
        other = "Se modifica, con efectos desde el 1 de enero de 2025, por el art. 1 de la Ley 2/2019. Ref. BOE-A-2019-2"
        ours = "Se modifica por el art. 3 de la Ley 7/2024, de 20 de diciembre. Ref. BOE-A-2024-7#a3"
        for notes in (
            (ours, other),
            (ours, other, "Esta modificación surte efectos desde el 1 de enero de 2025, según establece la disposición final 4."),
            (ours, 'Redacción anterior: "El tipo será aplicable a partir del 1 de enero de 2025."'),
            (ours, "Redacción anterior:", "Esta modificación surte efectos desde el 1 de enero de 2025."),
            (ours, '"2. Los tipos del apartado 1 surten efectos desde el 1 de enero de 2025."'),
            ("Se deja sin efecto la modificación por Resolución de 1 de enero de 2025. Ref. BOE-A-2024-7",),
            (ours, "Esta modificación tiene efectos para los gastos hechos entre el 22 de diciembre de 2024 y el 1 de enero de 2025."),
            (ours, "Esta modificación tiene efectos hasta el 1 de enero de 2025."),  # the end of a measure, and not its start
            (ours, "Téngase en cuenta que queda suspendida la aplicación de este artículo desde el 1 de enero de 2025."),  # the words stay the law: the note tells it
            (ours.replace("2024-7#", "2024-71#"), "Esta modificación surte efectos desde el 1 de enero de 2025."),
        ):
            body, counts = boe._extract_boe_xml(_boe_xml("<bloque id='a29'>" + old + self._noted("20241222", "Al 20 por ciento.", *notes) + "</bloque>"), as_of="20241227")
            self.assertEqual(("Al 25" in body, "CHECK" in body, counts["undated"]), (False, False, 0), notes)

    def test_an_act_that_has_a_wording_for_each_of_its_days_is_no_doubt(self) -> None:
        """One decree raised a pension in 2024 and again in 2025. BOE has a wording for each, and repeats in the second the note of the first."""
        note = "La modificación del apartado 2 entra en vigor el 1 de enero de 2024, según la disposición final 10 del citado Real Decreto-ley. Ref. BOE-A-2024-7"
        xml = _boe_xml("<bloque id='a58'>" + _version("20200101", "Uno.") + self._noted("20240101", "Dos.", note, published="20230317") + self._noted("20250101", "Tres.", note, published="20230317") + "</bloque>")
        for day, words in (("20231231", "Uno."), ("20240601", "Dos."), ("20250601", "Tres.")):
            body, counts = boe._extract_boe_xml(xml, as_of=day)
            self.assertEqual((words in body, "has effect only" in body, "had effect already" in body), (True, False, False), day)

    def test_a_provision_added_with_effect_from_an_earlier_day_is_not_hidden(self) -> None:
        """A levy added in March "con efectos desde el 1 de enero" was "not in force" in February."""
        added = self._noted("20230318", "Se cotizará un 0,6.", "Se añade, con efectos desde el 1 de enero de 2023, por el art. 1 del Real Decreto-ley 2/2023. Ref. BOE-A-2024-7")
        body, counts = boe._extract_boe_xml(_boe_xml("<bloque id='a127bis'>" + added + "</bloque>"), as_of="20230208")
        self.assertEqual(("Se cotizará" in body, counts["skipped"], counts["undated"]), (True, 0, 1))
        self.assertIn("CHECK: BOE starts this wording on 20230318, and a part of it had effect already from 20230101", body)
        body, counts = boe._extract_boe_xml(_boe_xml("<bloque id='a127bis'>" + added + "</bloque>"), as_of="20221231")
        self.assertEqual(("Se cotizará" in body, counts["skipped"], counts["undated"]), (False, 1, 0))

    def test_a_change_between_does_not_hide_a_part_without_effect(self) -> None:
        """Act A writes a rate for next year, and act B changes another paragraph three days later: on the day after, only B's wording was looked at."""
        first = self._noted("20241222", "Al 20. Plazo: un mes.", "Se modifica, con efectos para los períodos impositivos que se inicien a partir del 1 de enero de 2025, por la Ley 7/2024. Ref. BOE-A-2024-7")
        then = self._noted("20241225", "Al 20. Plazo: dos meses.", "Se modifica el apartado 2 por el Real Decreto-ley 9/2024. Ref. BOE-A-2024-9", act="BOE-A-2024-9")
        xml = _boe_xml("<bloque id='a29'>" + _version("20200101", "Al 25. Plazo: un mes.") + first + then + "</bloque>")
        body, counts = boe._extract_boe_xml(xml, as_of="20241228")
        self.assertEqual((body.count("Al 25."), body.count("Al 20."), body.count("CHECK"), counts["undated"]), (1, 2, 3, 1))
        body, counts = boe._extract_boe_xml(xml, as_of="20250101")
        self.assertEqual(("dos meses" in body, "Al 25." in body, "CHECK" in body), (True, False, False))

    def test_a_wording_without_a_day_hides_no_other(self) -> None:
        """BOE gave a wording of 2015 no day, and the next one names a part with effect since 2015: that one was not shown."""
        old, undated = _version("20100101", "Uno.", "20091201"), _version("", "Dos.", "20150703")
        early = self._noted("20210430", "Tres.", "Téngase en cuenta que el apartado 3 entra en vigor el 15 de octubre de 2015. Ref. BOE-A-2024-7")
        late = self._noted("20141222", "Tasa.", "Se modifica, con efectos desde el 1 de enero de 2016. Ref. BOE-A-2024-7")
        for wordings, shown in (((undated, early), ("Dos.", "Tres.")), ((old, undated, early), ("Uno.", "Dos.", "Tres.")), ((old, late, undated), ("Uno.", "Tasa.", "Dos."))):
            body, counts = boe._extract_boe_xml(_boe_xml("<bloque id='a67'>" + "".join(wordings) + "</bloque>"), as_of="20151101")
            self.assertEqual(([w for w in ("Uno.", "Tasa.", "Dos.", "Tres.") if w in body], counts["undated"]), (list(shown), 1))
            self.assertIn("CHECK", body)

    def test_every_later_wording_with_an_earlier_effect_is_shown(self) -> None:
        note = "Se modifica, con efectos desde el 1 de enero de 2025, por el art. 2 del Real Decreto-ley. Ref. {}"
        later = [self._noted(day, f"Al {n}.", note.format(act), act=act) for day, n, act in (("20251225", 10, "BOE-A-2025-5"), ("20260205", 15, "BOE-A-2026-2"))]
        body, counts = boe._extract_boe_xml(_boe_xml("<bloque id='da17'>" + _version("20200101", "Al 5.") + "".join(later) + "</bloque>"), as_of="20250629")
        self.assertEqual([n in body for n in ("Al 5.", "Al 10.", "Al 15.")], [True] * 3)
        self.assertEqual((body.count("CHECK: BOE starts this wording on"), counts["undated"]), (2, 1))

    def test_article_number_matches_spelled_out_titles(self) -> None:
        titles = {"1": "Artículo primero", "22": "Artículo veintidós", "31": "Artículo treinta y uno", "100": "Artículo cien",
                  "107": "Artículo ciento siete", "348 bis": "Artículo trescientos cuarenta y ocho bis", "541": "Artículo quinientos cuarenta y uno"}
        titles["1902"] = "Art 1902"
        blocks = [{"id": k, "titulo": v} for k, v in titles.items()]
        self.assertEqual([b["id"] for b in boe._resolve_boe_articles(blocks, ",".join(titles), "T")], list(titles))


    def test_two_provisions_with_one_name_are_asked_for_by_their_own(self) -> None:
        blocks = [{"id": "a3", "titulo": "Artículo 3"}, {"id": "a3-2", "titulo": "Artículo 3"}, {"id": "a32", "titulo": "Artículo 32"}]
        ids = lambda spec, **how: [b["id"] for b in boe._resolve_boe_articles(blocks, spec, "T", **how)]  # noqa: E731
        self.assertEqual((ids("a3-2"), ids("32"), ids("a3"), ids("3", every=True)), (["a3-2"], ["a32"], ["a3"], ["a3", "a3-2"]))
        said = io.StringIO()
        with contextlib.redirect_stderr(said), self.assertRaises(SystemExit) as stop:
            ids("3")
        self.assertIn("T has 2 provisions called '3'", said.getvalue() + str(getattr(stop.exception, "reason", "")))
        self.assertIn("Ask for them by these names: a3 a3-2", said.getvalue() + str(getattr(stop.exception, "reason", "")))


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

    def test_a_corrigendum_that_cannot_be_read_does_not_take_the_act_away(self) -> None:
        corrected = [{"celex": "32016R0679R(02)", "date": "2018-05-23", "langs": ["ENG"], "listed_in_text": False}]
        for answer, told in {"Article 1 is corrected.": "### CORRIGENDUM 32016R0679R(02)", None: ""}.items():
            with mock.patch.object(eu, "_eu_corrigenda", return_value=corrected), mock.patch.object(eu, "_eu_text", side_effect=[answer] if answer else SystemExit(EXIT_UPSTREAM)), \
                 mock.patch.object(eu, "write_artifact", wraps=eu.write_artifact) as saved:
                rec = self._run("20160401", [])
            self.assertEqual(rec["corrigenda"], corrected, "it stays in the record, as one to read")
            self.assertEqual("### CORRIGENDUM" in saved.call_args.args[2], bool(told))

    def _run_formats(self, answers: dict[str, tuple[int, bytes]]) -> tuple[dict | None, list[str], str]:
        asked: list[str] = []

        def fake_get(url: str, **kw):
            asked.append(kw["headers"]["Accept"])
            status, body = next((answers[one] for one in asked[-1].split(", ") if one in answers), (404, b"cellar:x does not hold a content datastream of the requested type]"))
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
        rec, asked, _ = self._run_formats({"application/pdf;type=pdfa1a": (200, b"%PDF-1.7")})
        self.assertEqual(rec["format"], "pdf")
        self.assertEqual(len(asked), 3, "the five kinds of PDF are one request: five took a second and a half for each missing text")

    def test_unknown_document_and_missing_language_are_told_apart(self) -> None:
        rec, asked, err = self._run_formats({eu.CELLAR_FORMATS[0]: (404, b"Resource [system 'celex' - id 'X'] not found.")})
        self.assertIsNone(rec)
        self.assertEqual(len(asked), 1)
        self.assertIn("does not know this CELEX", err)
        _, asked, err = self._run_formats({})
        self.assertEqual(len(asked), len(eu.CELLAR_FORMATS))
        self.assertIn("try another --lang. Languages with a text: FRA", err)

    def test_a_text_that_cellar_does_not_hold_is_asked_for_once_in_a_run(self) -> None:
        """A comparison of Regulation 2022/2065 sent 35 requests, most of them for the same missing file."""
        asked: list[str] = []

        def fake_get(url: str, **kw):
            asked.append(kw["headers"]["Accept"])
            return 404, b"cellar:x does not hold a content datastream of the requested type]", {}, url

        with mock.patch.object(eu, "cached_get", side_effect=fake_get):
            with _http.run_cache():
                self.assertEqual([eu._eu_text("02031R0045-20310101", "32031R0045", "2031-01-01", "ENG") for _ in range(3)], [None] * 3)
                self.assertEqual(asked, list(eu.CELLAR_FORMATS))
                eu._eu_text("02031R0045-20310101", "32031R0045", "2031-01-01", "SPA")
                self.assertEqual(len(asked), 2 * len(eu.CELLAR_FORMATS), "another language is another text")
            eu._eu_text("02031R0045-20310101", "32031R0045", "2031-01-01", "ENG")
            self.assertEqual(len(asked), 3 * len(eu.CELLAR_FORMATS), "the next run asks again: the file can be there by then")

    ACTS = {"32031R0045": (["02031R0045-20320101", "02031R0045-20330101"], "32031R0999"), "32032R0007": ([], "32032R0007R(01)"), "32033R0008": ([], None)}

    def _catalogue(self, broken: bool = False) -> tuple[list[str], object]:
        """CELLAR's catalogue with the invented ACTS: (the questions asked, a stand-in for `_cellar_sparql`)."""
        asked: list[str] = []

        def answer(query: str, **_):
            asked.append(query)
            named = [act for act in self.ACTS if f'"{act}"' in query]
            together = "?act" in query
            if broken and together:
                raise SystemExit(4)
            rows = []
            for act in named:
                versions, by = self.ACTS[act]
                own = [{"cons_celex": v, "date": ""} for v in versions] if "consolidated" in query else [{"c": by, "d": "2032-01-01"}] if by else []
                rows += [{"act": act, **row} if together else row for row in own]
            return [], rows

        return asked, answer

    def test_several_acts_are_asked_for_in_two_questions(self) -> None:
        """The comparison of a regulation that six acts had changed sent 40 requests, 18 of them for the versions and amendments of those six."""
        def told() -> list[object]:
            return [(eu._eu_consolidated_versions(act), eu._eu_amended(act), eu._eu_amended(act, "2031-12-31"), eu._eu_amended(act, "2032-01-01")) for act in self.ACTS]

        for broken in (False, True):
            asked, answer = self._catalogue(broken)
            with mock.patch.object(eu, "_cellar_sparql", side_effect=answer):
                one_by_one = told()
                with _http.run_cache():
                    asked.clear()
                    with contextlib.suppress(SystemExit):
                        eu._eu_ask_for_all(list(self.ACTS))
                    self.assertEqual(told(), one_by_one)
                    if not broken:  # after a failure each act is asked for by itself
                        self.assertEqual(len(asked), 2)
                asked.clear()
                eu._eu_ask_for_all(list(self.ACTS))
                self.assertEqual(asked, [], "outside a run nothing would keep the answers")
        self.assertEqual([v["cons_celex"] for v in one_by_one[0][0]], ["02031R0045-20330101", "02031R0045-20320101"])
        self.assertEqual([row[1:] for row in one_by_one], [(True, False, True), (False, False, False), (False, False, False)])

    def test_an_answer_that_may_be_cut_off_is_not_kept(self) -> None:
        asked, answer = self._catalogue()
        with mock.patch.object(eu, "_cellar_sparql", side_effect=answer), mock.patch.object(eu, "_MOST_ROWS", 2), _http.run_cache():
            eu._eu_ask_for_all(list(self.ACTS))
            asked.clear()
            self.assertEqual(len(eu._eu_consolidated_versions("32031R0045")), 2)
            self.assertEqual(len(asked), 1)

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
