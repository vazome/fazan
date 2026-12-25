"""The decision of a comparison, `same`, `choose` or `incomplete`, for each source that makes one: what every open point does to it."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import httpx

from fazan import _http, applicable, law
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


class Decisions(unittest.TestCase):
    """The sites are invented and answer over HTTP, so that these tests hold wherever the code of a source lies."""

    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.dir, self.runs = Path(held.name) / "sources", 0
        self.pages: dict[str, bytes] = {}
        for patch in (
            mock.patch.object(_http, "make_client", lambda **_: httpx.Client(transport=httpx.MockTransport(self.serve))),
            mock.patch.object(_http, "rate_limit", lambda *_, **__: True),
            mock.patch("fazan._law._today8", lambda: "20261225"),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def serve(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path + (f"?{request.url.params['id']}" if "id" in request.url.params else "")
        body = self.pages.get(path)
        kind = "application/json" if (body or b"").startswith(b"{") else "application/xml"
        return httpx.Response(200 if body else 404, content=body or b"none", headers={"content-type": kind})

    def run_law(self, *args: str) -> dict:
        self.runs += 1  # each with a cache of its own: the pages change between two runs
        out, cache = io.StringIO(), {"XDG_CACHE_HOME": f"{self.dir}{self.runs}"}
        with mock.patch.dict(os.environ, cache), mock.patch("sys.argv", ["law", *args, "--out", str(self.dir)]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            law.main()
        return json.loads(out.getvalue().splitlines()[-1])

    def boe(self, number: str, later: list[tuple[str, str, str]] | None, act: bytes) -> None:
        """A consolidated act. later: what BOE lists as (id, label, words); None: BOE gives no list."""
        rows = [{"id_norma": i, "relacion": {"texto": label}, "texto": words} for i, label, words in later or []]
        meta = {"titulo": "Ley de prueba", "fecha_publicacion": "20100101", "fecha_vigencia": "20100101", "vigencia_agotada": "N", "estado_consolidacion": {"texto": "Finalizado"}}
        for part, data in (("metadatos", [meta]), ("texto/indice", [{"id": "a5", "titulo": "Artículo 5"}, {"id": "a6", "titulo": "Artículo 6"}]), ("analisis", [{"referencias": None if later is None else {"posteriores": [{"posterior": rows}]}}])):
            self.pages[f"{API}{number}/{part}"] = json.dumps({"status": {"code": "200"}, "data": data}).encode()
        self.pages[f"{API}{number}/texto"] = act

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
            ("2022-06-01", pending, "schedule/1/paragraph/3", "same", 1),  # the change is named, and the reader is sent to it
            ("2010-01-01", pending, "schedule/1/paragraph/3", "choose", 1),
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


if __name__ == "__main__":
    unittest.main()
