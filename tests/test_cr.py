"""Offline tests for fazan/cr.py, on a small invented law in the form of SINALEVI's answers."""
from __future__ import annotations

import json
import unittest

from fazan import applicable, cr
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from tests.country import CountryCase

LAW = 500
OLD_TWO = "<p class=MsoNormal>ARTICULO 2.- Frenos.</p><p>Toda bicicleta de alquiler tendr&aacute; un\nfreno.</p>"
NEW_TWO = "<p>Art&iacute;culo 2.- Frenos.</p><p>Toda bicicleta de alquiler tendr&aacute; dos frenos. <i>(As&iacute; reformado por el art&iacute;culo 3 aparte a) de la ley N° 9100 del 5 de marzo del 2020)</i></p>"
LAST_TWO = "<p>Artículo 2.- Frenos.</p><p>Toda bicicleta de alquiler tendrá dos frenos y una luz.</p><p>(Así reformado por el artículo 1° de la ley N° 9200 del 1 de febrero del 2021)</p>"
ONE = "<style>p {margin:0}</style><h1>CAPITULO I</h1><p>Principios</p><p>ARTICULO 1.- Esta ley rige el alquiler de bicicletas.</p><p>a) Por hora.</p><p>b) Por d&iacute;a.</p>"
THREE = "<p>ARTICULO 3.- El contrato consta por escrito.</p>"
THREE_GONE = "<p>ARTICULO 3.- Contrato.</p><p>(Derogado por el artículo 9 de la ley N° 9100 del 5 de marzo del 2020)</p>"
BIS = "<p>Artículo 3 bis.- El casco es obligatorio.</p><p>(Así adicionado por el artículo 2 de la ley N° 9200 del 1 de febrero del 2021)</p><p>(Nota de Sinalevi: Por resolución N° 7 se informa:</p><p>- que el casco se presta gratis.)</p>"
OWN = "<p>TRANSITORIO I.- Los contratos vigentes seguirán la ley anterior.</p><p>(La resolución de la Sala Constitucional N° 68 del 15/12/1995 señala que este transitorio no es inconstitucional.)</p>"


def link(n: int, version: int, ident: int, name: str) -> str:
    return f'<div class="pb-5"><a class="enlaceFicha" href="#" onclick="handleArticuloClick({n}, {LAW}, {version}, {ident})" style="x">\n  Ficha Artículo {name}  </a></div>'


def page(at: int, of: int, version: int, *articles: tuple[int, str, str]) -> str:
    return f"<h1>Ley 7000</h1><h2>Versión de la Norma: {at} de {of}</h2>" + "".join(f"<html><body><div>{text}</div></div></body></html>{link(n, version, 90 + n, name)}" for n, name, text in articles)


def card(name: str, title: str, begins: str, at: int, of: int, made: str) -> str:
    return f"<h1>Ficha de la Norma</h1><p>{name}</p><p>{title}</p><h2>Datos Generales</h2>Ente Emisor: Asamblea Legislativa {f'Fecha de vigencia desde: {begins}' if begins else ''} Versión de la Norma: {at} de {of} del {made} Datos de la Publicación:"


def change(n: int, act: int, number: int, signed: str, kind: str, more: str = "0", sort: str = "Ley") -> dict[str, object]:
    return {
        "ArticuloAfectado": n, "DescSubNumeroArticuloAfectado": more, "DescTipoArticuloAfectado": "Normal",
        "lstViewAfectacion": [{"DescTipoNorma": sort, "IdFichaNorma": act, "NumeroNormativa": number, "FechaNormativa": f"{signed}T00:00:00", "NombreNormativa": "Reforma", "lstViewAfectacion": [{"DescTipoAfectacion": kind}]}],
    }


class CostaRica(CountryCase):
    module, act, article = cr, f"cr/{LAW}", "2"

    def setUp(self) -> None:
        super().setUp()
        title = "Ley de Bicicletas"
        self.versions = [("01/02/1995", 11), ("05/03/2020", 12), ("01/02/2021", 13)]
        for n, (made, ident) in enumerate(self.versions, 1):
            self.record(LAW, n, 3, made, ident, "Ley: 7000 del 01/02/1995", title, "10/02/1995")
        self.record(600, 1, 1, "05/03/2020", 61, "Ley: 9100 del 05/03/2020", "Reforma", "01/10/2022")
        self.record(700, 1, 1, "01/02/2021", 71, "Ley: 9200 del 01/02/2021", "Reforma", "01/01/2023")
        self.text(11, page(1, 3, 11, (1, "1", ONE), (2, "2", OLD_TWO), (3, "3", THREE), (1, "1 Transitorio", OWN)))
        self.text(12, page(2, 3, 12, (1, "1", ONE), (2, "2", NEW_TWO), (3, "3", THREE_GONE), (1, "1 Transitorio", OWN)))
        self.text(13, page(3, 3, 13, (1, "1", ONE), (2, "2", LAST_TWO), (3, "3", THREE_GONE), (3, "3  BIS", BIS), (1, "1 Transitorio", OWN)))
        for law, version, number in ((600, 61, 9100), (700, 71, 9200)):
            self.text(version, page(1, 1, version, (1, "1", "<p>ARTÍCULO 1.- Se reforma la ley.</p>"), (9, "9", f"<p>ARTÍCULO 9.- La ley {number} no se aplica a los contratos vigentes.</p><p>Rige seis meses después de su publicación.</p>")), law)
        self.changes(change(2, 600, 9100, "2020-03-05", "Reforma total"), change(2, 700, 9200, "2021-02-01", "Reforma total"), change(3, 600, 9100, "2020-03-05", "Derogación"), change(3, 700, 9200, "2021-02-01", "Adición", "BIS"), change(1, 800, 7, "2022-01-01", "Modificación", sort="Resolución"))
        self.cases()

    def put(self, path: str, answer: dict[str, object]) -> None:
        self.site[f"{cr.SITE}/{path}"] = json.dumps(answer).encode()

    def record(self, law: int, n: int, of: int, made: str, ident: int, name: str, title: str, begins: str) -> None:
        self.put(f"ResultadosNormativa/_BuscarVersionNorma?idFichaNorma={law}&numeroVersion={n}", {"html": card(name, title, begins, n, of, made), "idVersionNorma": ident})

    def text(self, version: int, words: str, law: int = LAW) -> None:
        self.put(f"ResultadosNormativa/_CargarTextoCompleto?idFichaNorma={law}&version={version}&busqueda=", {"html": words})

    def changes(self, *rows: dict[str, object]) -> None:
        self.put(f"ViewAfectacion/_CargarVistaNormaQueLaAfecto?idFichaNorma={LAW}&version=13", {"html": f'<script>x({{"data":{{"Data":{json.dumps(rows)}}}}})</script>'})

    def cases(self, *votes: tuple[str, str]) -> None:
        rows = [{"NumeroArticulo": 1, "SubNumeroArticuloDesc": "0", "TipoArticuloDesc": "Normal", "lstViewNormaCuestionadas": [{"NumeroArticulo": 1, "SubNumeroArticuloDesc": "0", "TipoArticuloDesc": "Normal", "lstViewVotosXNormaCuestionada": [{"NumeroSentencia": n, "FechaSentencia": "2003-03-11T00:00:00", "DescTipoAfectacion": what} for n, what in votes]}]}]
        self.put(f"ViewNormaCuestionada/_CargarNormasCuestionadas?idFichaNorma={LAW}&version=13", {"html": f'"Data":{json.dumps(rows)}'})

    def test_a_change_counts_from_its_start_and_not_from_its_signature(self) -> None:
        record, text = self.compare("2022-09-30", "2022-10-01", "2023-01-01")
        self.assertEqual(record["decision"], "choose")
        for since, words in (("19950210", "tendrá un freno."), ("20221001", "tendrá dos frenos."), ("20230101", "dos frenos y una luz.")):
            self.assertIn(f"### 2 — Artículo 2 [in force since {since}]", text)
            self.assertIn(words, text)
        self.assertNotIn("\n(Así reformado", text)
        self.assertIn("> [SINALEVI note, not law] (Así reformado por el artículo 3 aparte a) de la ley N° 9100", text)
        self.assertIn("La ley 9100 no se aplica a los contratos vigentes.", text)
        self.assertIn("### cr/500-t1 — Ley 7000 del 01/02/1995, Artículo 1 Transitorio", text)
        self.assertNotIn("\n(La resolución de la Sala", text)

    def test_a_right_quotation_passes_and_a_wrong_word_or_day_blocks(self) -> None:
        record, _ = self.compare("2022-09-30", "2022-10-01")
        file = self.file(record)
        gaps = " ".join(f"Not looked into: [open point]({file}#{applicable.gap_id(g)})." for g in record["gaps"])
        answer = f'"Toda bicicleta de alquiler tendrá dos frenos." [art. 2]({file}#day2) "La ley 9100 no se aplica a los contratos vigentes." [rule]({file}#rule)\n\n{gaps}\n'
        said = self.check(answer, "2022-09-30", "2022-10-01")
        self.assertTrue(said.startswith("passed"), said)
        self.assertIn("blocked", self.check(answer.replace("dos frenos", "tres frenos"), "2022-09-30", "2022-10-01"))
        self.assertIn("blocked", self.check(answer.replace("#day2", "#day1"), "2022-09-30", "2022-10-01"))

    def test_a_later_act_that_started_before_an_earlier_one_blocks(self) -> None:
        self.record(700, 1, 1, "01/02/2021", 71, "Ley: 9200 del 01/02/2021", "Reforma", "01/03/2021")
        record, _ = self.compare("2021-06-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("The versions follow the days of signature", " ".join(record["gaps"]))

    def test_an_act_without_a_start(self) -> None:
        self.record(600, 1, 1, "05/03/2020", 61, "Ley: 9100 del 05/03/2020", "Reforma", "")
        with self.assertRaises(SystemExit) as stop:
            self.run_law("text", self.act, "--article", "2", "--as-of", "2021-06-01")
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)
        self.assertIn("tendrá un freno.", self.run_law("text", self.act, "--article", "2", "--as-of", "2020-01-01")[1])

    def test_repealed_and_not_yet_there(self) -> None:
        record, text = self.compare("2022-09-30", "2022-10-01", article="3")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: repealed or annulled from 20221001", text)
        record, text = self.compare("2022-12-31", "2023-01-01", article="3 bis")
        self.assertEqual(record["act_status"]["day1"], "not_yet_in_force")
        self.assertIn("### 3-bis — Artículo 3 BIS [in force since 20230101]", text)
        self.assertNotIn("\n- que el casco", text)  # a note with paragraphs of its own
        self.assertEqual(self.compare("1995-02-09", article="1")[0]["act_status"]["day1"], "not_yet_in_force")

    def test_a_law_that_is_repealed_as_a_whole(self) -> None:
        for n, (made, ident) in enumerate(self.versions, 1):
            self.record(LAW, n, 3, made, ident, "Ley: 7000 del 01/02/1995", "Ley de Bicicletas (Derogado)", "10/02/1995")
        self.assertEqual(self.compare("2023-06-01")[0]["decision"], "incomplete")
        record, _ = self.compare("2022-09-30", article="3")  # the act that repealed this article had not started
        self.assertEqual(record["act_status"]["day1"], "in_force")

    def test_words_that_a_judgment_changed_are_not_those_of_the_days_before(self) -> None:
        """The list of changes does not name it: only the versions do."""
        after = ONE.replace("<p>b) Por d&iacute;a.</p>", "<p>b) Por d&iacute;a y noche.</p><p>(Así reformado el inciso anterior mediante resolución de la Sala Constitucional N° 5 del 1 de febrero de 2021)</p>")
        self.text(13, page(3, 3, 13, (1, "1", after), (2, "2", LAST_TWO)))
        record, text = self.compare("2021-01-31", article="1")
        self.assertEqual(record["decision"], "choose")
        self.assertIn("### 1 — Artículo 1 [in force since 19950210]\nARTICULO 1.- Esta ley rige el alquiler de bicicletas.\na) Por hora.\nb) Por día.\n", text)
        self.assertRegex(text, r"### 1 — Artículo 1 \[text of the act on \d{8}\]\n.*\na\) Por hora.\nb\) Por día y noche.")
        self.assertIn("a judgment can change the words", " ".join(record["gaps"]))

    def test_a_resolution_changes_no_law(self) -> None:
        record, text = self.compare("2021-01-01", article="1")
        self.assertEqual((record["decision"], record["changing_acts"]), ("same", [{"id": "cr/500", "rules": 1}]))
        self.assertIn("a) Por hora.\nb) Por día.", text)
        self.assertNotIn("Principios", text)

    def test_a_transitional_article_that_names_a_later_day(self) -> None:
        for said, decision in (("los contratos vigentes seguirán la ley anterior hasta el 1 de enero de 2025", "choose"), ("los contratos vigentes seguirán la ley anterior hasta el 01/01/2025", "choose"), ("se aplicará desde el 1 de enero de 2005", "same")):
            self.text(13, page(3, 3, 13, (1, "1", ONE), (2, "2", LAST_TWO), (1, "1 Transitorio", f"<p>TRANSITORIO I.- {said}.</p>")))
            record, _ = self.compare("2024-01-01", article="1")
            self.assertEqual((record["decision"], record["rules_found"]), (decision, 1), said)

    def test_judgments_are_told(self) -> None:
        self.cases(("00195", "Anulado parcialmente"), ("01633", "Norma no afectada"))
        told = " ".join(self.compare("2021-01-01", article="1")[0]["gaps"])
        self.assertIn("Anulado parcialmente: judgment 00195 of 2003-03-11", told)
        self.assertNotIn("01633", told)

    def test_the_whole_law_today(self) -> None:
        record, text = self.run_law("text", self.act)
        self.assertEqual((record["act_status"], record["article"]), ("in_force", None))
        self.assertEqual(text.count("\n### "), 5)
        with self.assertRaises(SystemExit) as stop:
            self.run_law("text", self.act, "--as-of", "2021-01-01")
        self.assertEqual(stop.exception.code, EXIT_USAGE)

    def test_what_is_not_there_and_what_fails(self) -> None:
        self.put("ResultadosNormativa/_BuscarVersionNorma?idFichaNorma=501&numeroVersion=1", {"html": "", "idVersionNorma": 0})
        for code, act, article in ((EXIT_NOT_FOUND, self.act, "99"), (EXIT_NOT_FOUND, "cr/501", "1"), (EXIT_USAGE, self.act, "primero"), (EXIT_UPSTREAM, "cr/502", "1")):
            with self.assertRaises(SystemExit) as stop:
                self.run_law("text", act, "--article", article)
            self.assertEqual(stop.exception.code, code, (act, article))
        for broken in (b"<html>error</html>", b'{"html": "<p>Error</p>"}'):
            self.site[f"{cr.SITE}/ResultadosNormativa/_CargarTextoCompleto?idFichaNorma={LAW}&version=13&busqueda="] = broken
            with self.assertRaises(SystemExit) as stop:
                self.run_law("text", self.act, "--article", "2")
            self.assertEqual(stop.exception.code, EXIT_UPSTREAM)

    def test_search(self) -> None:
        row = lambda ident, name, state="Vigente": {"IdFichaNorma": ident, "NombreTipoNorma": "Ley", "NumeroNormativa": ident, "IdSubNumeroNormativa": "0", "stringFechaNormativa": "01/02/1995", "NombreNormativa": name, "EstadoNorma": state}  # noqa: E731
        def answer(words: str, *rows: dict[str, object]) -> None:
            asked = f"pagina=1&radioBtnGroup=1&opcionSelected=1&textBuscar={words}&textAnnio=&selectedBuscarEn=F&TipoNorma=8&TipoPronunciamiento=&ClaseAsunto=&cantidadResultados=100"
            self.site[f"{cr.SITE}/BusquedaSimple/Resultados?{asked}"] = f'Resultados para <script>{{"data":{{"Data":{json.dumps(rows)}}}}}</script>'.encode()
        answer("bicicletas", row(700, "Reforma Ley de Bicicletas"), row(400, "Ley de Bicicletas de 1950", "Derogado"), row(500, "Ley General de Bicicletas"))
        self.assertEqual([r["id"] for r in self.search("bicicletas")], ["cr/500", "cr/400", "cr/700"])
        answer("nada")
        with self.assertRaises(SystemExit) as stop:
            self.search("nada")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)

    def test_the_address_of_a_law(self) -> None:
        self.assertEqual(recognise("https://sinalevi.go.cr/ResultadosNormativa/Informacion?param1=23655&param2=133229&param3=1").id, "cr/23655")


if __name__ == "__main__":
    unittest.main()
