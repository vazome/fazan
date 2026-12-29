"""Offline tests for fazan/mx.py, on a small invented law in the form of the Chamber's PDFs, as their text."""
from __future__ import annotations

import unittest
from unittest import mock

from fazan import applicable, mx
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from tests.country import CountryCase

HEAD = """LEY FEDERAL DE BICICLETAS
CÁMARA DE DIPUTADOS DEL H. CONGRESO DE LA UNIÓN

Última Reforma DOF 01-05-2026

Secretaría General
Secretaría de Servicios Parlamentarios
"""
LAW = """LEY FEDERAL DE BICICLETAS
TITULO PRIMERO
Principios Generales
Artículo 1o.- La presente Ley es de observancia general en toda la República, conforme al
Artículo 4 de la Constitución.
Artículo 2.- Quien alquila una bicicleta la entregará con dos frenos y una luz, y responderá de
su buen
<PAGE>
estado.
Artículo reformado DOF 27-12-2022
Artículo 3.- El alquiler se pagará:
I.
Por hora, o
II.
Por día.
Fracción reformada DOF 01-05-2026
Artículo 3 Bis.- (Se deroga).
Artículo adicionado DOF 23-01-1998. Derogado DOF 05-04-2022
CAPITULO II
De las Bicicletas Eléctricas
Capítulo adicionado DOF 05-04-2022
Artículo 4-A.- La batería se cargará en un lugar ventilado.
Artículo 353-N.- Las campanas sonarán.
Artículo 353-Ñ.- Las luces serán blancas. Su color podrá cambiar con el reglamento.
Fracción reformada DOF 04-06-2024. Declarada inválida por sentencia de la SCJN a Acción de Inconstitucionalidad notificada
17-06-2024 y publicada DOF 21-06-2024
Artículo 360.- El taller guardará un registro.
Artículo reformado DOF 10-06-2025
Nota: El artículo 360 fue reformado por Decreto DOF 10-06-2025, que a la letra señala:
Artículo 9.- Los talleres guardarán un registro.
TRANSITORIOS
Primero.- Esta Ley entrará en vigor al día siguiente de su publicación en el Diario Oficial de la Federación.
ARTÍCULOS TRANSITORIOS DE DECRETOS DE REFORMA
DECRETO por el que se reforma el artículo 2 de la Ley Federal de Bicicletas.
Publicado en el Diario Oficial de la Federación el 27 de diciembre de 2022
Artículo Único.- Se reforma el artículo 2, para quedar como sigue:
……..
Transitorios
Primero.- El presente Decreto entrará en vigor el 1.° de enero de 2023, o al día siguiente de su publicación en el Diario Oficial de la Federación, si esta fuera en el año 2023.
Segundo.- Los alquileres pactados antes seguirán las reglas anteriores.
Ciudad de México, a 14 de diciembre de 2022.- Rúbrica.

DECRETO por el que se adiciona un Capítulo II.
Publicado en el Diario Oficial de la Federación el 5 de abril de 2022
Transitorio
Único.- El presente Decreto entrará en vigor a los ciento ochenta días de su publicación en el Diario Oficial de la Federación.

DECRETO por el que se reforman los artículos 3 y 353-Ñ.
Publicado en el Diario Oficial de la Federación el 4 de junio de 2024
Transitorios
Primero.- El presente Decreto entrará en vigor al día siguiente de su publicación en el Diario Oficial de la Federación.

DECRETO por el que se reforma el artículo 360.
Publicado en el Diario Oficial de la Federación el 10 de junio de 2025
Transitorios
Primero.- El presente Decreto entrará en vigor cuando se publique el reglamento.

DECRETO por el que se reforman los artículos 3 y 12.
Publicado en el Diario Oficial de la Federación el 1 de mayo de 2026
Transitorios
Primero.- El presente Decreto entrará en vigor al día siguiente de su publicación en el Diario Oficial de la Federación.
Segundo.- La reforma al artículo 12 entrará en vigor cuando exista el registro.
"""
ROW = """<tr><td>{n}</td><td><b><a href="ref/{slug}.htm">{title}</a></b> <p>DOF {made} {more}</p></td><td>DOF {last}</td><td><a href="pdf/{pdf}.pdf">x</a></td></tr>"""


class Mexico(CountryCase):
    module, act, article = mx, "mx/lfb", "2"

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.object(mx._law, "pdf_text", lambda body: body.decode("utf-8").removeprefix("%PDF"))
        patch.start()
        self.addCleanup(patch.stop)
        self.put()

    def put(self, text: str = LAW, last: str = "01/05/2026", more: str = "") -> None:
        pages = text.split("<PAGE>\n")
        self.site[f"{mx.SITE}pdf/77.pdf"] = ("%PDF" + "\n".join(f"{HEAD}{p}\n{n} de {len(pages)}\n" for n, p in enumerate(pages, 1))).encode()
        rows = ROW.format(n="001", slug="lfb", title="LEY Federal de Bicicletas", made="01/04/1970", more=more, last=last, pdf="77")
        rows += ROW.format(n="002", slug="lgtb", title="LEY General de Talleres y Reparaci&oacute;n de Bicicletas", made="01/04/1990", more="", last=last, pdf="78")
        self.site[f"{mx.SITE}index.htm"] = f"<p>Última reforma publicada en el Diario Oficial de la Federación el 18 de diciembre de 2026</p><table>{rows}</table>".encode("cp1252")

    def test_the_words_are_proven_back_to_the_start_of_the_last_change_not_to_its_publication(self) -> None:
        record, text = self.compare("2022-12-30", "2023-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("### 2 — Artículo 2 [in force since 20230101]", text)
        self.assertIn("Quien alquila una bicicleta la entregará con dos frenos y una luz, y responderá de su buen estado.", text)
        self.assertIn("DOF 27-12-2022, in force from 2023-01-01", text)
        self.assertIn("Los alquileres pactados antes seguirán las reglas anteriores.", text)
        self.assertNotIn("Rúbrica", text)

    def test_a_right_quotation_passes_and_a_wrong_word_or_day_blocks(self) -> None:
        record, _ = self.compare("2023-06-01")
        self.assertEqual((record["decision"], len(record["gaps"])), ("same", 1))
        file = self.file(record)
        answer = f"""Applies: "entregará con dos frenos y una luz" [art. 2]({file}#day1). "Los alquileres pactados antes seguirán las reglas anteriores." [rule]({file}#rule)
        Later changes were not looked for ([open point]({file}#{applicable.gap_id(record["gaps"][0])}))."""
        said = self.check(answer, "2023-06-01")
        self.assertTrue(said.startswith("passed"), said)
        self.assertIn("blocked", self.check(answer.replace("dos frenos", "tres frenos"), "2023-06-01"))
        record, _ = self.compare("2022-06-01")
        self.assertIn("blocked", self.check(f'"entregará con dos frenos y una luz" [art. 2]({self.file(record)}#day1)', "2022-06-01"))
        record, _ = self.run_law("text", self.act, "--article", "2", "--as-of", "2023-06-01")
        self.assertEqual((record["unmerged_changes"], record["act_status"]), ([], "in_force"))
        with self.assertRaises(SystemExit) as stop:
            self.run_law("text", self.act, "--article", "2", "--as-of", "2022-06-01")
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)

    def test_a_reference_at_a_line_start_and_the_head_of_a_page_are_no_law(self) -> None:
        _, text = self.run_law("text", self.act)
        self.assertIn("conforme al Artículo 4 de la Constitución.", text)
        self.assertNotIn("Secretaría General", text)
        self.assertNotIn("### 4 ", text)
        self.assertNotIn("\nArtículo reformado", text)
        self.assertNotIn("### 9 ", text)  # an article quoted in a note of the Chamber
        self.assertNotIn("\nDe las Bicicletas", text)

    def test_a_law_before_its_start_and_an_article_that_never_changed(self) -> None:
        record, text = self.compare("1970-04-01", "1970-04-02", article="1o")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "today": "in_force"})
        self.assertIn("[in force since 19700402]", text)

    def test_a_repealed_article(self) -> None:
        record, text = self.compare("2026-01-01", article="3 bis")
        self.assertEqual(record["act_status"]["today"], "not_in_force")
        self.assertIn("NOT IN FORCE on this date: repealed from 20221003", text)

    def test_the_change_of_a_chapter_counts_for_its_articles(self) -> None:
        _, text = self.compare("2022-10-02", "2022-10-03", article="4-A")
        self.assertIn("[CHECK: the source does not prove the words of this date]", text)
        self.assertIn("[in force since 20221003]", text)  # 180 days, and one more for the way of counting

    def test_the_letter_ñ_is_not_n(self) -> None:
        self.assertIn("Las campanas sonarán.", self.run_law("text", self.act, "--article", "353-N")[1])
        self.assertIn("### 353-ñ — Artículo 353-Ñ", self.compare("2026-01-01", article="353-ñ")[1])

    def test_words_that_the_court_declared_invalid_are_marked(self) -> None:
        self.put(LAW.replace(" y publicada DOF 21-06-2024", "").replace("notificada\n17-06-2024", "DOF 04-06-2024"))
        record, text = self.compare("2026-01-01", article="353-Ñ")
        self.assertIn("CHECK: the Supreme Court declared a part of these words invalid", text)
        self.assertIn("Read the judgment", " ".join(record["gaps"]))

    def test_a_start_that_is_not_told_blocks(self) -> None:
        record, _ = self.compare("2025-12-01", article="360")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("not known here whether these changes had started", " ".join(record["gaps"]))

    def test_a_part_about_another_article_is_told(self) -> None:
        record, text = self.compare("2026-06-01", article="3")
        self.assertIn("[in force since 20260502]", text)
        self.assertIn("I. Por hora, o\nII. Por día.", text)
        self.assertIn("La reforma al artículo 12 entrará en vigor cuando exista el registro.", " ".join(record["gaps"]))

    def test_words_that_start_year_by_year(self) -> None:
        self.put(LAW.replace("Segundo.- La reforma al artículo 12 entrará en vigor cuando exista el registro.", "Segundo.- El pago a que se refiere el artículo 3 se admitirá de manera gradual."))
        record, _ = self.run_law("text", self.act, "--article", "3")
        self.assertIn("today's words may not apply in full yet", " ".join(record["gaps"]))

    def test_a_change_the_pdf_does_not_hold(self) -> None:
        self.put(last="10/12/2026")
        record, _ = self.compare("2026-01-01", article="1")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("which the list names and the PDF does not hold", " ".join(record["gaps"]))

    def test_a_judgment_that_the_head_of_the_law_tells_is_no_missing_change(self) -> None:
        self.put("Declaratoria de inconstitucionalidad de artículos por Sentencia de la SCJN DOF 10-12-2026\n" + LAW, last="10/12/2026")
        record, _ = self.compare("2026-01-01", article="1")
        self.assertEqual(record["decision"], "same")
        self.assertIn("the head of the law tells of a judgment", " ".join(record["gaps"]))

    def test_a_law_that_the_list_calls_repealed(self) -> None:
        self.put(more="Ley abrogada el 01/12/2026")
        self.assertEqual(self.compare("2026-01-01", article="1")[0]["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.put(more="( Declaratoria de Invalidez de la Ley DOF 30/05/2019 )")
        self.assertIn("CHECK: the list of laws says that it is repealed or invalid", self.compare("2026-01-01", article="1")[1])

    def test_a_word_that_a_line_end_cuts_is_told_and_its_day_is_read(self) -> None:
        self.put(LAW.replace("Las campanas sonarán.", "Las campanas so[¬]narán.").replace("entrará en vigor", "entra[¬]rá en vigor"))
        self.assertIn("Las campanas so[¬]narán.", self.run_law("text", self.act, "--article", "353-N")[1])
        record, text = self.compare("2026-06-01", article="3")
        self.assertIn("[in force since 20260502]", text)
        self.assertIn("La reforma al artículo 12 entrará en vigor cuando exista el registro.", " ".join(record["gaps"]))

    def test_starts(self) -> None:
        def start(words: str, day: str = "20221227", number: str = "5") -> str:
            return mx._start_of(mx._starts([words], day, "LEY Federal de Bicicletas"), number)[0]

        for words, day in (
            ("El Decreto entrará en vigor al día siguiente de su publicación en el Diario Oficial.", "20221228"),
            ("El Decreto entrará en vigor el día hábil siguiente al de su publicación.", "20221228"),
            ("El Decreto entrará en vigor el primero de enero del año posterior a su publicación.", "20230101"),
            ("El Decreto entrará en vigor a los seis meses siguientes al día de su publicación.", "20230628"),
            ("El Decreto entrará en vigor a los treinta días hábiles de su publicación.", ""),
            ("El Decreto entrará en vigor al día siguiente de su publicación, salvo el artículo 5, que lo hará con el reglamento.", ""),
            ("El Decreto entrará en vigor al día siguiente de su publicación. Los artículos 3 a 8 entrarán en vigor con el reglamento.", ""),
            ("El Decreto entrará en vigor al día siguiente de su publicación. El Capítulo II y el artículo 9 entrarán en vigor con el reglamento.", ""),
            ("El Decreto entrará en vigor al día siguiente de su publicación. Las reformas a la Ley General de Salud entrarán en vigor con el reglamento.", "20221228"),
            ("Se derogan las reglas anteriores.", ""),
        ):
            self.assertEqual(start(words), day, words)
        self.assertEqual(mx._working_day("20260114"), "20260115")
        self.assertEqual(mx._working_day("20260130"), "20260203")  # a Friday, and the first Monday of February is a holiday

    def test_what_is_not_there_and_what_fails(self) -> None:
        for code, args in ((EXIT_NOT_FOUND, (self.act, "99")), (EXIT_NOT_FOUND, ("mx/nada", "1")), (EXIT_USAGE, (self.act, "segundo transitorio")), (EXIT_USAGE, ("se/1982:80", "1"))):
            with self.assertRaises(SystemExit) as stop:
                self.run_law("text", args[0], "--article", args[1])
            self.assertEqual(stop.exception.code, code, args)
        pdf = f"{mx.SITE}pdf/77.pdf"
        whole = self.site[pdf]
        self.site[pdf] = whole.replace(b"\n2 de 2", b"\n5 de 2").replace(b"\n1 de 2", b"\n4 de 2")  # the budget law of 2027 begins with page 4
        self.run_law("text", self.act)
        self.site[pdf] = whole
        for body in (b"<html>error</html>", self.site[pdf].replace(b"1 de 2", b"")):
            self.site[pdf] = body
            with self.assertRaises(SystemExit) as stop:
                self.run_law("text", self.act)
            self.assertEqual(stop.exception.code, EXIT_UPSTREAM)

    def test_search_without_accents(self) -> None:
        self.assertEqual([r["id"] for r in self.search("bicicletas")], ["mx/lfb", "mx/lgtb"])
        self.assertEqual([r["id"] for r in self.search("reparacion")], ["mx/lgtb"])

    def test_the_address_of_a_law(self) -> None:
        self.assertEqual(recognise("https://www.diputados.gob.mx/LeyesBiblio/ref/lft.htm").id, "mx/lft")


if __name__ == "__main__":
    unittest.main()
