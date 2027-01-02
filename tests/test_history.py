"""`fazan quotes "the words" --law NUMBER`: since when words are the law, until when, and who changed them. An invented law; no site is asked."""
from __future__ import annotations

import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from fazan import audit, history, kit, law, passages
from fazan._http import EXIT_BLOCKED, EXIT_OK, EXIT_UPSTREAM, EXIT_USAGE, Call, write_artifact

ACT = "BOE-A-1990-1"
NOTE = f"{passages.BOE_NOTE}Téngase en cuenta que se declara la inconstitucionalidad y nulidad del inciso destacado del apartado 2, por la Sentencia del TC 9/2020, de 19 de noviembre. Ref. BOE-A-2020-9"
FAROS = f"""
### pr — [preambulo] [vigente desde 19900101; norma {ACT}]
La luz de los faros guía a los barcos desde siempre.

### a1 — Artículo 1 [vigente desde 19900101; norma {ACT}]
Artículo 1. Luz.
1. El farero encenderá la luz al ponerse el sol.
2. El farero cobrará cien pesetas por cada noche de guardia.

### a1 — Artículo 1 [vigente desde 20020101; norma BOE-A-2001-5]
Artículo 1. Luz.
1. El farero encenderá la luz al ponerse el sol. La apagará al amanecer.
2. El farero cobrará un euro por cada noche de guardia.

### a1 — Artículo 1 [vigente desde 20100101; norma BOE-A-2009-7]
Artículo 1. Luz.
1. El farero encenderá la luz al ponerse el sol. La apagará al amanecer.
2. El farero cobrará nueve euros por cada noche de guardia.

### a2 — Artículo 2 [vigente desde 19900101; norma {ACT}]
Artículo 2. Barcos.
1. Los barcos entrarán en el puerto durante el día.
2. El barco sin permiso de la autoridad pagará una multa.

### a2 — Artículo 2 [{passages.ANNULLED} or limited by a court, see the BOE note below; vigente desde 20201222; norma BOE-A-2020-9]
Artículo 2. Barcos.
1. Los barcos entrarán en el puerto durante el día.
2. El barco sin permiso de la autoridad pagará una multa.
{NOTE}

### a3 — Artículo 3 [vigente desde 19900101; norma {ACT}]
Artículo 3. Redes.
Las redes viejas se guardarán en la casa del farero durante el invierno.

### a3 — Artículo 3 [vigente desde 20050101; norma BOE-A-2004-3]
Artículo 3. Perros.
Los perros no entrarán en el faro.

### a4 — Artículo 4 [vigente desde 20050101; norma BOE-A-2004-3]
Artículo 4. Redes.
Las redes viejas se guardarán en la casa del farero durante todo el invierno.

### a4 — Artículo 4 [vigente desde 20990101; norma BOE-A-2026-4]
Artículo 4. Redes.
Las redes viejas se quemarán en la playa grande el primer día de marzo.

### a5 — Artículo 5 [vigente desde 19900101; norma {ACT}]
Artículo 5. Pan.
El farero comerá pan con aceite los lunes por la mañana.

### a5 — Artículo 5 [vigente desde 20000101; norma BOE-A-1999-2]
Artículo 5. Pan.
El farero comerá pan con queso todos los días del año.

### a5 — Artículo 5 [vigente desde 20150101; norma BOE-A-2014-6]
Artículo 5. Pan.
El farero comerá pan con aceite los lunes por la mañana.
"""


class History(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.asked: list[list[str]] = []
        self.dates: dict[str, str] = {"fecha_vigencia": "19900101"}
        self.status = "in_force"

    def run_law(self, args: list[str], out: object = None) -> Call:
        self.asked.append(args)
        if args[2] != ACT:
            return Call(code=EXIT_UPSTREAM, error="[law] ERROR: HTTP 503")
        with contextlib.redirect_stdout(io.StringIO()):
            write_artifact(Path(str(out)), "faros.md", f"# Ley 1/1990, de Faros\n\n---\n{FAROS}", kind="law", source_url="https://www.boe.es/x", retrieved_at="2027-01-01T00:00:00Z", version_or_as_of="x", extra={"id": ACT, "jurisdiction": "es", "official": True, "act_status": self.status, "act_dates": self.dates})
        return Call([{"path": str(Path(str(out)) / "faros.md")}])

    def call(self, *words: str) -> tuple[int, str]:
        out = io.StringIO()
        with mock.patch("sys.argv", ["fazan", "quotes", *words, "--sources", str(self.dir / "sources")]), mock.patch.object(law, "run", self.run_law), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), self.assertRaises(SystemExit) as stop:
            kit.main()
        return stop.exception.code, out.getvalue()

    def one(self, words: str) -> str:
        return self.call(words, "--law", ACT)[1].partition("\n1 ")[2]

    def test_several_sentences_take_one_request(self) -> None:
        code, out = self.call("El farero cobrará cien pesetas por cada noche de guardia.", "Los barcos entrarán en el puerto durante el día.", "--law", ACT)
        self.assertEqual((code, len(self.asked)), (EXIT_OK, 1), out)
        self.assertIn('\n1 NO LONGER THE LAW since 2002-01-01, when BOE-A-2001-5 changed them. They were from 1990-01-01 (BOE-A-1990-1): "El farero cobrará cien', out)
        self.assertIn("The nearest words today, in force since 2010-01-01, written by BOE-A-2009-7: \"El farero cobrará nueve euros por cada noche de guardia.\"", out)
        self.assertIn("'cien pesetas' is 'nueve euros' there", out)
        self.assertIn(f"\n2 STILL THE LAW, since 1990-01-01 ({ACT}): \"Los barcos", out)

    def test_a_sentence_that_was_added_behind_the_words_is_told(self) -> None:
        out = self.one("El farero encenderá la luz al ponerse el sol.")
        self.assertTrue(out.startswith("STILL THE LAW, since 1990-01-01"), out)
        self.assertIn("The same words, but the paragraph has other words around them, in force since 2002-01-01, written by BOE-A-2001-5. Today: \"1. El farero encenderá la luz al ponerse el sol. La apagará al amanecer.\"", out)
        self.assertNotIn("around them", self.one("Los barcos entrarán en el puerto durante el día."))

    def test_a_clause_added_to_the_same_sentence_stands_in_the_first_line(self) -> None:
        """"Still the law" and the new clause only below it: who reads the first line alone takes half a rule for the whole."""
        one = lambda day, by, *lines: audit.Wording(list(lines), "x", day, by)  # noqa: E731
        rule = "El perro viejo duerme en la casa del farero"
        for now, other in ((f"1. {rule}, salvo que ladre.", True), (f"1. Solo en invierno {rule[0].lower()}{rule[1:]}.", True), (f"1. {rule}. Otra frase.", False), (f"2. {rule};", False)):
            act = audit.Law(ACT, articles={"a1\tArtículo 1": [one("19900101", ACT, f"1. {rule}."), one("20000101", "BOE-A-1999-3", now), one("20100101", "BOE-A-2009-3", now, "9. Otra cosa.")]})
            said = history.told(f"{rule}.", [act], "20270102")[0]
            self.assertEqual(said, f"STILL IN THE TEXT since 1990-01-01 ({ACT}), BUT THEIR SENTENCE SAYS MORE OR LESS THAN BEFORE since 2000-01-01 (BOE-A-1999-3): read it below" if other else f"STILL THE LAW, since 1990-01-01 ({ACT})", now)

    def test_a_paragraph_that_got_another_number_says_the_same(self) -> None:
        one = lambda day, *lines: audit.Wording(list(lines), "x", day, ACT)  # noqa: E731
        act = audit.Law(ACT, articles={"a1\tArtículo 1": [one("19900101", "1. El gato duerme.", "3. El perro viejo duerme en la casa del farero."), one("20000101", "2. El perro viejo duerme en la casa del farero.")]})
        for number in ("3. ", ""):
            said, more = history.told(f"{number}El perro viejo duerme en la casa del farero.", [act], "20270102")
            self.assertEqual((said, more[1]), (f"STILL THE LAW, since 1990-01-01 ({ACT})", f"Only the number before them is another one: 3. then, 2. today, in force since 2000-01-01, written by {ACT}"))

    def test_words_that_a_court_annulled_are_not_told_as_law(self) -> None:
        out = self.one("El barco sin permiso de la autoridad pagará una multa.")
        self.assertTrue(out.startswith("STILL IN THE TEXT since 1990-01-01 (BOE-A-1990-1), BUT A COURT ANNULLED OR LIMITED"), out)
        self.assertIn("Sentencia del TC 9/2020", out)

    def test_words_that_moved_to_another_article_are_found_there(self) -> None:
        out = self.one("Las redes viejas se guardarán en la casa del farero durante el invierno.")
        self.assertTrue(out.startswith("NO LONGER THE LAW since 2005-01-01, when BOE-A-2004-3 changed them"), out)
        self.assertIn("The nearest words today, in Artículo 4, in force since 2005-01-01", out)

    def test_a_change_that_is_still_to_come(self) -> None:
        self.assertIn("STILL THE LAW, since 2005-01-01 (BOE-A-2004-3), but only until 2099-01-01, when BOE-A-2026-4 changed them", self.call("Las redes viejas se guardarán en la casa del farero durante todo el invierno.", "--law", ACT)[1])
        self.assertTrue(self.one("Las redes viejas se quemarán en la playa grande").startswith("NOT YET THE LAW, only from 2099-01-01 (BOE-A-2026-4)"))

    def test_words_that_left_the_law_and_came_back(self) -> None:
        self.assertTrue(self.one("El farero comerá pan con aceite los lunes por la mañana.").startswith("STILL THE LAW, since 2015-01-01 (BOE-A-2014-6); before that from 1990-01-01 until 2000-01-01, when BOE-A-1999-2 changed them"))

    def test_no_word_of_a_law_that_ended_is_still_the_law(self) -> None:
        """The BOE ends an act and leaves its articles as they were."""
        words = "Los barcos entrarán en el puerto durante el día."
        self.dates, self.status = {"fecha_vigencia": "19900101", "fecha_derogacion": "20220401", "vigencia_agotada": "S"}, "not_in_force"
        out = self.call(words, "--law", ACT)[1]
        self.assertIn("ACT NOT IN FORCE since 2022-04-01", out)
        self.assertIn("\n1 NO LONGER THE LAW since 2022-04-01, when the whole law ended. They were from 1990-01-01", out)
        self.assertIn("1 NO LONGER THE LAW since 2002-01-01, when BOE-A-2001-5", self.call("El farero cobrará cien pesetas por cada noche de guardia.", "--law", ACT)[1], "they had gone before")
        self.dates = {"fecha_vigencia": "19900101", "vigencia_agotada": "S"}
        self.assertIn("NO LONGER THE LAW since the whole law ended, on a day that the BOE does not give", self.call(words, "--law", ACT)[1])
        self.dates["note"] = "Téngase en cuenta que el estado de alarma finalizó a las 00:00 horas del día 9 de mayo de 2021."
        self.assertIn("NO LONGER THE LAW since 2021-05-09, when the whole law ended", self.call(words, "--law", ACT)[1])
        self.dates, self.status = {"fecha_vigencia": "20980101"}, "not_yet_in_force"
        self.assertTrue(self.one(words).startswith("NOT YET THE LAW, only from 2098-01-01"))
        self.dates = {"fecha_vigencia": "19900101", "fecha_derogacion": "20990101", "vigencia_agotada": "S", "note": "Norma derogada, con efectos de 2 de octubre de 2016, por la Ley 39/2015, de 1 de octubre. Ref. BOE-A-2015-5. No obstante, se mantendrán en vigor los artículos sobre los barcos."}
        self.assertIn("STILL IN THE TEXT since 1990-01-01 (BOE-A-1990-1), and it is NOT CERTAIN that this law is in force", self.call(words, "--law", ACT)[1])

    def test_words_that_stand_in_no_wording(self) -> None:
        code, out = self.call("El farero encenderá la luz roja al ponerse el sol.", "El tren sale a las ocho de la tarde.", "La luz de los faros guía a los barcos", "--law", ACT)
        self.assertEqual(code, EXIT_BLOCKED)
        self.assertIn(f"1 IN NO WORDING of {ACT}: ", out)
        self.assertIn("'roja' is '(nothing)' there", out)
        self.assertIn(f"2 IN NO WORDING of {ACT}, and nothing there is near them", out)
        self.assertIn("3 IN THE PREAMBLE OR A HEADING, which is no rule", out)

    def test_two_laws_and_one_that_does_not_answer(self) -> None:
        code, out = self.call("Los barcos entrarán en el puerto durante el día.", "--law", ACT, "--law", "BOE-A-1991-2")
        self.assertEqual(code, EXIT_UPSTREAM)
        self.assertIn("BOE-A-1991-2 NOT READ: HTTP 503", out)
        self.assertIn(f"    {ACT}, Artículo 2\n", out)
        self.assertEqual(self.call("x y", "--law", "BOE-A-1991-2")[0], EXIT_UPSTREAM)

    def test_wrong_calls(self) -> None:
        for number in ("32016R0679", "ukpga/2015/15", "Ley de faros"):
            self.assertEqual(self.call("x", "--law", number)[0], EXIT_USAGE, number)
        self.assertEqual(self.asked, [])

    def became(self, words: str, *wordings: audit.Wording, dates: dict[str, str] | None = None) -> tuple[str, str]:
        said, more = history.told(words, [audit.Law(ACT, articles={"a1\tArtículo 1": list(wordings)}, dated=True, dates=dates or {})], "20270102")
        return said, "\n".join(more)

    def test_a_law_that_was_repealed_in_stages_has_two_days(self) -> None:
        """Every article of the law on electronic administration ended in 2021, five years after most of them."""
        note = "Norma derogada, con efectos de 2 de octubre de 2016, por la Ley 39/2015, de 1 de octubre. Ref. BOE-A-2015-5. No obstante, hasta el 2 de abril de 2021 se mantendrán en vigor los artículos sobre el registro."
        said, _ = self.became("El registro abre de noche.", audit.Wording(["El registro abre de noche."], "x", "20070624", ACT), dates={"fecha_vigencia": "20070624", "fecha_derogacion": "20210402", "note": note})
        self.assertTrue(said.startswith("NO LONGER THE LAW since 2016-10-02, when the law was repealed (BOE-A-2015-5), or since 2021-04-02 if this is one of the provisions that lasted longer"), said)

    def test_words_that_a_court_annulled_before_they_went(self) -> None:
        """A ruling of 2019 was not told of words that another law took out in 2024."""
        said, more = self.became("El decreto no tendrá recurso alguno.", audit.Wording(["El decreto no tendrá recurso alguno."], "x", "20100504", "BOE-A-2009-1", notes=("Se declara la inconstitucionalidad y nulidad del párrafo tercero por Sentencia del TC 34/2019, de 14 de marzo. Ref. BOE-A-2019-5",)),
                                 audit.Wording(["El decreto tendrá recurso."], "x", "20240320", "BOE-A-2023-2"))
        self.assertTrue(said.startswith("NO LONGER THE LAW since 2024-03-20, when BOE-A-2023-2 changed them") and "AND A COURT ANNULLED OR LIMITED" in said, said)
        self.assertIn("Sentencia del TC 34/2019", more)

    def test_words_that_never_were_the_law(self) -> None:
        """The day of their publication was told as their first day."""
        old, new, last = audit.Wording(["Uno. El juez oirá al médico."], "x", "19900101", ACT), audit.Wording(["Uno. El juez pedirá un dictamen."], "x", "20150703", "BOE-A-2015-4", undated=True), audit.Wording(["Uno. El notario podrá pedir ayuda."], "x", "20210430", "BOE-A-2017-5")
        said, more = self.became("El juez pedirá un dictamen.", old, new, last)
        self.assertEqual((said, "BOE-A-2015-4 published on 2015-07-03, and the BOE gives no day from which it was the law" in more), ("NOT KNOWN TO HAVE BEEN THE LAW ON ANY DAY", True), more)
        said, more = self.became("El juez oirá al médico.", old, new, last)
        self.assertIn("NO LONGER THE LAW since a day that the BOE does not give: BOE-A-2015-4 published other words on 2015-07-03, and BOE-A-2017-5 changed them on 2021-04-30 at the latest", said)
        said, _ = self.became("El juez oirá al médico.", old, new)
        self.assertTrue(said.startswith("NOT CERTAIN WHETHER STILL THE LAW: BOE-A-2015-4 published other words on 2015-07-03"), said)
        replaced = (audit.Wording(["El portal avisará al secretario."], "x", "20151015", "BOE-A-2015-7"), audit.Wording(["El juez avisará al letrado."], "x", "20151001", "BOE-A-2015-8"), audit.Wording(["El portal avisará al letrado."], "x", "20151015", "BOE-A-2015-9"))
        said, more = self.became("El portal avisará al secretario.", *replaced)
        self.assertEqual((said, "another one replaced before it began" in more), ("NOT KNOWN TO HAVE BEEN THE LAW ON ANY DAY", True), more)
        self.assertIn("since 2015-10-15 (BOE-A-2015-9)", self.became("El portal avisará al letrado.", *replaced)[0])

    def test_a_paragraph_that_changed_on_another_day_than_its_article(self) -> None:
        """The rate of 21 per cent began on 1 September 2012, and the day of the rest of that change was told."""
        note = "Se modifica el apartado {}, con efectos desde el 1 de septiembre de 2012, por el art. 23.2 del Real Decreto-ley 20/2012, de 13 de julio. Ref. BOE-A-2012-9."
        old = audit.Wording(["Artículo 1. Tipo.", "1. El impuesto será del 18 por ciento.", "2. El tipo es el del día."], "x", "20100701", "BOE-A-2009-2")
        new = lambda *notes: audit.Wording(["Artículo 1. Tipo.", "1. El impuesto será del 21 por ciento.", "2. El tipo es el del mes."], "x", "20120715", "BOE-A-2012-9", later="20120901", notes=notes)  # noqa: E731
        for words, said in (("El impuesto será del 21 por ciento.", "STILL THE LAW, since 2012-09-01"), ("El impuesto será del 18 por ciento.", "NO LONGER THE LAW since 2012-09-01, when BOE-A-2012-9"), ("El tipo es el del mes.", "STILL THE LAW, since 2012-07-15")):
            self.assertTrue(self.became(words, old, new(note.format(1)))[0].startswith(said), words)
        said, more = self.became("El impuesto será del 21 por ciento.", old, new())
        self.assertTrue(said.startswith("STILL IN THE TEXT since 2012-07-15 or 2012-09-01"), said)
        self.assertIn("CHECK the day: a part of that change has effect on another day than the rest", more)

    def test_the_title_of_an_article_is_no_rule(self) -> None:
        w = audit.Wording(["Artículo 37. Valoración en el suelo urbanizado.", "1. El suelo valdrá lo que diga el perito."], "x", "20151031", ACT)
        self.assertEqual(self.became("Valoración en el suelo urbanizado.", w)[0], f"STILL IN THE TEXT since 2015-10-31 ({ACT}), AS THE TITLE OF AN ARTICLE, which is no rule by itself")
        self.assertEqual(self.became("El suelo valdrá lo que diga el perito.", w)[0], f"STILL THE LAW, since 2015-10-31 ({ACT})")

    def test_the_same_words_in_two_articles(self) -> None:
        one = lambda day, *lines: audit.Wording(list(lines), "x", day, ACT)  # noqa: E731
        act = audit.Law(ACT, articles={"a1\tArtículo 1": [one("19900101", "El perro duerme en la casa."), one("20000101", "Nada.")], "a2\tArtículo 2": [one("19950101", "El perro duerme en la casa.")]})
        said, more = history.told("El perro duerme en la casa.", [act], "20270102")
        self.assertEqual((said, more[0]), (f"STILL THE LAW, since 1995-01-01 ({ACT})", "Artículo 2"))
        self.assertIn(f"The same words in: Artículo 1 (from 1990-01-01 until 2000-01-01, when {ACT} changed them)", more)


if __name__ == "__main__":
    unittest.main()
