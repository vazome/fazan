"""The decision of a comparison for each source that makes one, and what `compare`, `search` and `recheck` get back from it."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from typing import Callable
import unittest
from unittest import mock

import httpx

from fazan import _http, applicable, evidence, kit, law, recheck, stored
from tests import test_uk as british

API = "/datosabiertos/api/legislacion-consolidada/id/"
OLD, NEW = "El plazo es de un mes.", "El plazo es de dos meses."
CHALLENGE = ("BOE-A-2021-5", "Recurso", "5/2021, contra el art. 9")  # BOE ties it to no provision: an open point that was read
AMENDED = ("BOE-A-2023-9", "SE MODIFICA", "el art. 5")


def _act(number: str, *articles: tuple[str, str, list[tuple[str, str, str]]]) -> bytes:
    return ("<texto>" + "".join(
        f'<bloque id="{bid}" titulo="{title}">' + "".join(f'<version fecha_publicacion="{day}" fecha_vigencia="{day}" id_norma="{norm}"><p>{words}</p></version>' for day, norm, words in versions) + "</bloque>"
        for bid, title, versions in articles
    ) + "</texto>").encode()


def _whole(number: str, later: list[tuple[str, str, str]] | None, act: bytes) -> bytes:
    """All that BOE has on a consolidated act, in one answer. later: what it lists as (id, label, words); None: it gives no list."""
    rows = "".join(f'<posterior><id_norma>{i}</id_norma><relacion codigo="0">{label}</relacion><texto>{words}</texto></posterior>' for i, label, words in later or [])
    listed = "" if later is None else f"<referencias><posteriores>{rows}</posteriores></referencias>"
    return (
        f"<response><status><code>200</code></status><data><metadatos><identificador>{number}</identificador><titulo>Ley de prueba</titulo><fecha_publicacion>20100101</fecha_publicacion>"
        '<fecha_vigencia>20100101</fecha_vigencia><vigencia_agotada>N</vigencia_agotada><estado_consolidacion codigo="3">Finalizado</estado_consolidacion></metadatos>'
        f"<analisis>{listed}</analisis><metadata-eli/>"
    ).encode() + act + b"</data></response>"


class Sites(unittest.TestCase):
    """The sites are invented and answer over HTTP, so that these tests hold wherever the code of a source lies."""

    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.dir, self.runs = Path(held.name) / "sources", 0
        self.pages: dict[str, bytes] = {}
        self.down: tuple[str, ...] = ()  # parts of addresses that answer with an error
        self.busy: list[str] = []  # addresses that ask once to come back later
        for patch in (
            mock.patch.object(_http, "make_client", lambda **_: httpx.Client(transport=httpx.MockTransport(self.serve))),
            mock.patch.object(_http, "rate_limit", lambda *_, **__: True),
            mock.patch("fazan._law._today8", lambda: "20261225"),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def serve(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path + (f"?{request.url.params['id']}" if "id" in request.url.params else "")
        if any(part in path for part in self.down):
            return httpx.Response(500, content=b"down")
        if path in self.busy:
            self.busy.remove(path)
            return httpx.Response(429)
        body = self.pages.get(path)
        kind = "application/json" if (body or b"").startswith(b"{") else "application/xml"
        return httpx.Response(200 if body else 404, content=body or b"none", headers={"content-type": kind})

    def run_law(self, *args: str) -> dict:
        self.runs += 1  # each with a cache of its own: the pages change between two runs
        out, cache = io.StringIO(), {"XDG_CACHE_HOME": f"{self.dir}{self.runs}"}
        with mock.patch.dict(os.environ, cache), mock.patch("sys.argv", ["law", *args, "--out", str(self.dir), "--json"]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            law.main()
            printed = json.loads(out.getvalue().splitlines()[-1])
            # Another part of Fazan gets the same record as the one that is printed and stored.
            [given] = law.run(list(args), out=self.dir).records
        self.assertEqual({**given, "retrieved_at": ""}, {**printed, "retrieved_at": ""})
        self.assertEqual(stored.load_manifest(self.dir)[Path(given["path"]).name]["command"], ["law", *args])
        return printed

    def boe(self, number: str, later: list[tuple[str, str, str]] | None, act: bytes) -> None:
        """A consolidated act. later: what BOE lists as (id, label, words); None: BOE gives no list."""
        self.pages[f"{API}{number}"] = _whole(number, later, act)


class Decisions(Sites):
    def test_boe(self) -> None:
        act = _act("BOE-A-2010-1", ("a5", "Artículo 5", [("20100101", "BOE-A-2010-1", OLD), ("20240101", "BOE-A-2023-9", NEW)]), ("a6", "Artículo 6", [("20100101", "BOE-A-2010-1", OLD)]))
        rule = _act("BOE-A-2023-9", ("dt", "Disposición transitoria única", [("20240101", "BOE-A-2023-9", "Los plazos en curso siguen la ley anterior.")]))
        for later, article, wanted, gaps in (
            ([], "6", "same", 0),
            ([CHALLENGE], "6", "same", 1),  # an open point that was read and printed leaves the answer open, not the comparison
            ([CHALLENGE], "5", "choose", 1),
            (None, "6", "incomplete", 1),
            (None, "5", "incomplete", 1),  # what could not be read comes before a difference that was found
        ):
            self.boe("BOE-A-2010-1", later, act)
            self.boe("BOE-A-2023-9", [], rule)
            r = self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", article, "--event", "filed=2023-05-01")
            self.assertEqual((r["decision"], len(r["gaps"])), (wanted, gaps), (later, article, r["gaps"]))

    def test_boe_without_an_article_compares_the_provision_on_the_start(self) -> None:
        start = "La presente ley entrará en vigor al año de su publicación."
        self.boe("BOE-A-2010-1", [], _act(
            "BOE-A-2010-1", ("a5", "Artículo 5", [("20100101", "BOE-A-2010-1", OLD)]),
            ("df", "Disposición final primera", [("20100101", "BOE-A-2010-1", "Habilitación. El Gobierno dictará normas antes de que esta ley entre en vigor.")]),
            ("df-2", "Disposición final segunda", [("20100101", "BOE-A-2010-1", start), ("20240101", "BOE-A-2010-1", start + " El artículo 5 producirá efectos desde el 1 de enero de 2025.")]),
        ))
        r = self.run_law("boe", "applicable", "BOE-A-2010-1", "--event", "filed=2023-05-01")
        self.assertEqual((r["article"], r["decision"]), ("Disposición final segunda", "choose"))
        self.assertIn("no article was named", r["notes"][0])
        self.assertIn("1 de enero de 2025", Path(r["path"]).read_text())
        self.boe("BOE-A-2010-1", [], _act("BOE-A-2010-1", ("a5", "Artículo 5", [("20100101", "BOE-A-2010-1", OLD)])))
        with self.assertRaises(SystemExit) as stopped:
            self.run_law("boe", "applicable", "BOE-A-2010-1", "--event", "filed=2023-05-01")
        self.assertEqual(stopped.exception.code, _http.EXIT_USAGE)

    def test_boe_act_that_is_not_consolidated(self) -> None:
        rule = _act("BOE-A-2023-9", ("dt", "Disposición transitoria única", [("20240101", "BOE-A-2023-9", "Los plazos en curso siguen la ley anterior.")]))
        for later, wanted, gaps in (
            ([], "same", 0),
            ([CHALLENGE], "same", 1),
            ([AMENDED], "choose", 1),
            ([(*CHALLENGE[:2], "")], "incomplete", 2),
            ([AMENDED, (*CHALLENGE[:2], "")], "incomplete", 3),
        ):
            self.boe("BOE-A-2023-9", [], rule)
            rows = "".join(f'<posterior referencia="{i}"><palabra>{label}</palabra><texto>{words}</texto></posterior>' for i, label, words in later)
            self.pages["/diario_boe/xml.php?BOE-A-2020-3"] = (
                "<documento><metadatos><titulo>Orden de prueba</titulo><fecha_publicacion>20200101</fecha_publicacion><fecha_vigencia>20200102</fecha_vigencia></metadatos>"
                f"<analisis><referencias><posteriores>{rows}</posteriores></referencias></analisis><texto><p>Artículo 1.</p><p>{OLD}</p></texto></documento>"
            ).encode()
            r = self.run_law("boe", "applicable", "BOE-A-2020-3", "--event", "filed=2023-05-01")
            self.assertEqual((r["decision"], len(r["gaps"]), r["consolidated"]), (wanted, gaps, False), (later, r["gaps"]))

    def test_eu_questions_are_asked_side_by_side_and_an_early_failure_is_not_told(self) -> None:
        together, asked = threading.Barrier(4, timeout=5), []

        def answer(name: str, value: object) -> Callable[..., object]:
            def ask(*_: object) -> object:
                asked.append(name)
                if asked.count(name) == 1:
                    together.wait()  # one after the other would never fill it
                    if name == "status":
                        _http.die("CELLAR SPARQL HTTP 504", tool="law")
                return value
            return ask

        words = "Article 1\nScope\nOne wording.\nArticle 2\nEntry into force\nIt shall enter into force in 2012."
        with (
            mock.patch("fazan.eu._eu_consolidated_versions", side_effect=answer("versions", [])),
            mock.patch("fazan.eu._eu_act_status", side_effect=answer("status", ("in_force", "", "2011-12-13"))),
            mock.patch("fazan.eu_applicable._eu_changing_acts", side_effect=answer("changing", [])),
            mock.patch("fazan.eu._eu_corrigenda", side_effect=answer("corrigenda", [])),
            mock.patch("fazan.eu._eu_amending", return_value=[]),
            mock.patch("fazan.eu._eu_amended", return_value=False),
            mock.patch("fazan.eu._eu_text", return_value=words),
        ):
            done = law.run(["eu", "applicable", "32011L0092", "--article", "1", "--event", "facts=2016-01-01"], out=self.dir)
        self.assertEqual((done.code, done.records[0]["decision"], done.records[0]["gaps"]), (0, "same", []))
        self.assertEqual([line for line in done.said if "504" in line], [])

    def test_eu(self) -> None:
        first = "Article 1\nScope\nOne wording.\nArticle 2\nEntry into force\nIt shall enter into force in 2012."
        later = first.replace("One", "Another")
        old, new = ({"cons_celex": f"02011L0092-{day.replace('-', '')}", "date": day} for day in ("2014-05-15", "2020-01-01"))
        for versions, texts, corrigenda, wanted, gaps in (
            ([old], [first], [], "same", 0),
            ([old], [first], None, "incomplete", 1),  # here an open point means that nobody looked for a rule or a correction, so `same` would say too much
            ([new, old], [later, first], None, "choose", 1),
            ([old], [None], [], "incomplete", 2),
            ([new, old], [None, first], [], "incomplete", 2),
        ):
            words = {v["cons_celex"]: text for v, text in zip(versions, texts)}
            with (
                mock.patch("fazan.eu._eu_consolidated_versions", return_value=versions),
                mock.patch("fazan.eu._eu_act_status", return_value=("in_force", "", "2011-12-13")),
                mock.patch("fazan.eu._eu_corrigenda", return_value=corrigenda),
                mock.patch("fazan.eu._eu_amended", return_value=True),
                mock.patch("fazan.eu._eu_page", return_value=None),
                mock.patch("fazan.eu._cellar_sparql", return_value=([], [])),
                mock.patch("fazan.eu._eu_text", side_effect=lambda version, *_, w=words: w.get(version, first)),
            ):
                r = self.run_law("eu", "applicable", "32011L0092", "--article", "1", "--event", "facts=2016-01-01")
            self.assertEqual((r["decision"], len(r["gaps"])), (wanted, gaps), (versions, corrigenda, r["gaps"]))

    def test_uk(self) -> None:
        note = lambda path: [("n1", "F", british.CHANGE_NOTE.format(what="words substituted").replace("schedule/1/paragraph/3", path))]  # noqa: E731
        pending = british.effect("section-4", "words substituted", "2022-04-01")
        self.pages[f"/{british.CHANGER}/schedule/1/paragraph/3/data.xml"] = british.page(british.CHANGER, british.provision("schedule-1-paragraph-3", british.SAVING, "2020-06-01"), title="Harbours Act 2020", born="2020-02-01")
        self.pages[f"/{british.ORDER}/regulation/2/data.xml"] = british.page(british.ORDER, british.provision("regulation-2", "Section 2 of the Act comes into force on 1st June 2020."), born="2020-05-01")
        for day, effects, path, wanted, gaps in (
            ("2022-06-01", "", "schedule/1/paragraph/3", "same", 0),
            ("2022-06-01", pending, "schedule/1/paragraph/3", "incomplete", 1),  # a change in force that the text lacks
            ("2010-01-01", pending, "schedule/1/paragraph/3", "incomplete", 1),
            ("2022-06-01", "", "schedule/9/paragraph/9", "incomplete", 1),
            ("2010-01-01", "", "schedule/9/paragraph/9", "incomplete", 1),
        ):
            now = british.page(british.ACT, british.provision("section-4", british.NEW, "2020-06-01", ref="n1"), notes=note(path), effects=effects)
            self.pages[f"/{british.ACT}/section/4/data.xml"] = self.pages[f"/{british.ACT}/section/4/2026-12-25/data.xml"] = now
            self.pages[f"/{british.ACT}/section/4/2010-01-01/data.xml"] = british.page(british.ACT, british.provision("section-4", british.OLD, "2001-05-01", "2020-06-01"))
            r = self.run_law("uk", "applicable", british.ACT, "--article", "4", "--event", f"facts={day}")
            self.assertEqual((r["decision"], len(r["gaps"])), (wanted, gaps), (day, path, r["gaps"]))

    def test_a_country_cannot_forget_the_status_of_the_act(self) -> None:
        found = {"act": "x", "article": "1", "title": "x", "body": [], "differs": False, "changing_acts": [], "gaps": {}, "source_url": "u", "citation_url": "u"}
        for status, wanted in (("in_force", "same"), ("not_in_force", "choose"), ("unknown", "choose")):
            self.assertEqual(applicable.Comparison(act_status={"filed": status, "today": status}, **found).decision, wanted)

    def test_a_choice_without_a_rule_to_choose_by_is_an_open_point(self) -> None:
        act = _act("BOE-A-2010-1", ("a5", "Artículo 5", [("20100101", "BOE-A-2010-1", OLD), ("20240101", "BOE-A-2010-1", NEW)]))
        self.boe("BOE-A-2010-1", [], act)
        r = self.run_law("boe", "applicable", "BOE-A-2010-1", "--article", "5", "--event", "filed=2023-05-01")
        self.assertEqual((r["decision"], r["rules_found"], r["gaps"]), ("choose", 0, [applicable.NO_RULE]))


class Results(Sites):
    ACT = _act("BOE-A-2010-1", ("a5", "Artículo 5", [("20100101", "BOE-A-2010-1", OLD), ("20240101", "BOE-A-2023-9", NEW)]), ("a6", "Artículo 6", [("20100101", "BOE-A-2010-1", OLD), ("20240101", "BOE-A-2023-9", NEW)]))

    def setUp(self) -> None:
        super().setUp()
        self.case = self.dir.with_name("case")
        self.boe("BOE-A-2010-1", [], self.ACT)
        self.boe("BOE-A-2023-9", [], _act("BOE-A-2023-9", ("dt", "Disposición transitoria única", [("20240101", "BOE-A-2023-9", "Los plazos en curso siguen la ley anterior.")])))
        self.run_kit("new", self.case, "filed=2023-05-01")

    def run_kit(self, *args: object) -> tuple[int, str, str]:
        self.runs += 1
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": f"{self.dir}{self.runs}"}), mock.patch("sys.argv", ["fazan", *map(str, args)]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                kit.main()
            except SystemExit as stop:
                return stop.code, out.getvalue(), err.getvalue()
        return 0, out.getvalue(), err.getvalue()

    def test_an_error_in_fazan_is_not_blamed_on_the_site(self) -> None:
        compare = ("compare", "--case", self.case, "BOE-A-2010-1", "5")
        with mock.patch("fazan.boe._boe_versions", side_effect=TypeError("a slip")):
            code, out, _ = self.run_kit(*compare)
        self.assertEqual(code, _http.EXIT_INTERNAL)
        self.assertRegex(out, r"FAILED: ERROR IN FAZAN ITSELF.*TypeError: a slip \(boe_applicable\.py:\d+\)")
        with mock.patch("fazan.boe._boe_json", side_effect=TypeError("a slip")):
            code, _, err = self.run_kit("search", "ley")
        self.assertEqual(code, _http.EXIT_INTERNAL)
        self.assertIn("TypeError: a slip", err)
        self.pages[f"{API}BOE-A-2010-1"] = b"<broken><xml"
        code, out, _ = self.run_kit(*compare)
        self.assertEqual(code, _http.EXIT_UPSTREAM)
        self.assertIn("BOE did not return valid XML", out)

    def test_what_went_wrong_in_a_comparison_that_worked_is_told_once(self) -> None:
        self.down, self.busy = ("BOE-A-2023-9",), [f"{API}BOE-A-2010-1"]  # a wait is no warning
        code, out, _ = self.run_kit("compare", "--case", self.case, "BOE-A-2010-1", "5", "6")
        self.assertEqual((code, out.count("the transitional rules of BOE-A-2023-9 could not be read")), (0, 2))  # the open point, for each article
        [told] = [line for line in out.splitlines() if line.startswith("LOOK AT THIS")]
        self.assertIn("HTTP 500", told)
        self.assertEqual(self.busy, [])

    def test_the_real_error_is_not_the_last_line(self) -> None:
        def run() -> None:
            try:
                _http.die("the act was not found", _http.EXIT_NOT_FOUND)
            except SystemExit as real:
                with contextlib.suppress(SystemExit):
                    _http.die("a second look failed too")
                raise real

        call = _http.call_command(["law"], run)
        self.assertEqual((call.code, call.error, len(call.said)), (_http.EXIT_NOT_FOUND, "[tool] ERROR: the act was not found", 2))

    def test_a_recheck_never_reads_a_stored_answer(self) -> None:
        args = ["boe", "applicable", "BOE-A-2010-1", "--article", "5", "--event", "filed=2023-05-01"]
        rule = ("dt", "Disposición transitoria única", [("20240101", "BOE-A-2023-9", "Los plazos en curso siguen la ley anterior.")])
        none = ("a1", "Artículo 1", [("20240101", "BOE-A-2023-9", "Se modifica el artículo 5.")])
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": f"{self.dir}{self.runs}"}):
            # Of the act itself nothing stored is read; an act that changed it may come from the store for some minutes, but not in a recheck.
            for no_cache, later, article, found in (
                (False, [], rule, (0, 1)),
                (False, [CHALLENGE], none, (1, 1)),
                (True, [CHALLENGE], none, (1, 0)),
            ):
                self.boe("BOE-A-2010-1", later, self.ACT)
                self.boe("BOE-A-2023-9", [], _act("BOE-A-2023-9", article))
                [record] = law.run(args, out=self.dir, no_cache=no_cache).records
                self.assertEqual((sum("court ruling" in gap for gap in record["gaps"]), record["rules_found"]), found, (no_cache, later, record["gaps"]))

    def test_an_act_in_another_layout_is_read_part_by_part(self) -> None:
        """If BOE changes what one answer holds, the four older addresses still serve."""
        args = ["boe", "applicable", "BOE-A-2010-1", "--article", "5", "--event", "filed=2023-05-01"]
        new = self.run_law(*args)
        meta = {"identificador": "BOE-A-2010-1", "titulo": "Ley de prueba", "fecha_publicacion": "20100101", "fecha_vigencia": "20100101", "vigencia_agotada": "N", "estado_consolidacion": {"codigo": "3", "texto": "Finalizado"}}
        for part, data in (("metadatos", [meta]), ("texto/indice", [{"bloque": [{"id": "a5", "titulo": "Artículo 5"}, {"id": "a6", "titulo": "Artículo 6"}]}]), ("analisis", [{"referencias": {"posteriores": None}}])):
            self.pages[f"{API}BOE-A-2010-1/{part}"] = json.dumps({"status": {"code": "200"}, "data": data}).encode()
        self.pages[f"{API}BOE-A-2010-1/texto"], self.pages[f"{API}BOE-A-2010-1"] = self.ACT, b"<response><data><ley/></data></response>"
        old = self.run_law(*args)
        told = lambda r: (r["decision"], r["rules_found"], r["gaps"], r["sha256"])  # noqa: E731
        self.assertEqual(told(old), told(new))

    def test_a_recheck_tells_an_error_in_fazan_from_a_site_that_failed(self) -> None:
        self.assertEqual(self.run_kit("compare", "--case", self.case, "BOE-A-2010-1", "5")[0], 0)
        [name] = [p.name for p in (self.case / "sources").glob("*.md")]
        answer = self.case / "answer.md"
        answer.write_text(f'"{OLD}" [5](sources/{name}#filed)\n\n"Los plazos en curso siguen la ley anterior." [rule](sources/{name}#rule)\n')
        self.assertEqual(self.run_kit("check", answer)[0], 0)
        self.assertEqual(self.run_kit("recheck", answer)[:2], (0, f"SAME: sources/{name}\n"))
        self.down = ("BOE-A-2010-1",)
        code, out, _ = self.run_kit("recheck", answer)
        self.assertEqual((code, "ERROR IN FAZAN" in out), (_http.EXIT_UPSTREAM, False))
        with mock.patch("fazan.boe._boe_versions", side_effect=TypeError("a slip")):
            self.down = ()
            for target in (answer, self.case / "sources"):
                with contextlib.redirect_stdout(io.StringIO()) as shown, self.assertRaises(SystemExit) as stop:
                    evidence.cmd_recheck(mock.Mock(target=str(target)))
                self.assertEqual(stop.exception.code, _http.EXIT_INTERNAL)
                self.assertIn("TypeError: a slip", json.loads(shown.getvalue())["why"])

    def test_a_crash_of_another_command_is_an_error_in_fazan(self) -> None:
        crash = 'Traceback (most recent call last):\n  File "x.py", line 1\nKeyError: \'date\'\n'
        for code, stderr, wanted in ((1, crash, _http.EXIT_INTERNAL), (4, "[sources] ERROR: HTTP 503\n", _http.EXIT_UPSTREAM)):
            with mock.patch.object(recheck.subprocess, "run", return_value=subprocess.CompletedProcess([], code, "", stderr)):
                again = recheck._fetch_again(["sources", "get", "https://example.org"], str(self.dir))
            self.assertEqual((again.code, again.error.endswith(stderr.splitlines()[-1])), (wanted, True))


if __name__ == "__main__":
    unittest.main()
