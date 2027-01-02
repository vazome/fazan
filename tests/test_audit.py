"""`fazan audit`: the citations of a letter compared with the law. Invented laws and letters; no site is asked."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from fazan import audit, boe, cited, kit, law, passages
from tests.docx_file import docx
from fazan._http import EXIT_BLOCKED, EXIT_NOT_FOUND, EXIT_OK, EXIT_UPSTREAM, EXIT_USAGE, Call, write_artifact

RENT = """
### a9 — Artículo 9 [vigente desde 19950101; norma BOE-A-1994-26003]
Artículo 9. Duración.
1. La duración será libremente pactada. Si esta fuera inferior a cuatro años, se prorrogará.
2. El plazo comienza el día de la firma.

### a9 — Artículo 9 [vigente desde 20130606; norma BOE-A-2013-7]
Artículo 9. Duración.
1. La duración será libremente pactada. Si esta fuera inferior a tres años, se prorrogará.
2. El plazo comienza el día de la firma.

### a9 — Artículo 9 [vigente desde 20190306; norma BOE-A-2019-8]
Artículo 9. Duración.
1. La duración será libremente pactada. Si esta fuera inferior a cinco años, se prorrogará.
2. El plazo comienza el día de la firma.

### a9 — Artículo 9 [vigente desde 20250101; norma BOE-A-2024-4]
Artículo 9. Duración.
1. La duración será libremente pactada. Si esta fuera inferior a cinco años, se prorrogará.
2. El plazo comienza el día de la entrega.

### a10 — Artículo 10 [vigente desde 19950101; norma BOE-A-1994-26003]
Artículo 10. Fianza.
La fianza será de una mensualidad de renta, salvo pacto de las partes sobre garantías adicionales.

### a11 — Artículo 11 [vigente desde 19950101; norma BOE-A-1994-26003]
Artículo 11. Aviso.
El aviso se dará con treinta días de antelación.

### a11 — Artículo 11 [vigente desde 20200101; norma BOE-A-2019-9]
(Derogado)

### a12 — Artículo 12 [vigente desde 20300101; norma BOE-A-2029-9]
Artículo 12. Registro.
Todo contrato se inscribirá en el registro.

### a13 — Artículo 13 [vigente desde 20000101; norma BOE-A-1999-3]
Artículo 13. Recargo.
El recargo será del dieciocho por ciento.

### a13 — Artículo 13 [a part has effect only from 20260901; vigente desde 20260715; norma BOE-A-2026-3]
Artículo 13. Recargo.
El recargo será del veintiuno por ciento.
"""
EU = """
CHAPTER I
Article 1
Subject
1. This Regulation gives passengers of trams a right to be told of delays.
2. It does not apply to trams that run on a beach.
Article 2
Compensation
1. Passengers shall receive EUR 250 within seven days, unless the delay was caused by snow.
Article 3
Entry into force
This Regulation shall enter into force on 1 January 2020.
Done at Brussels, 1 December 2019.
"""
DAYS = {"today": "20270101"}


def audit_text(xml: bytes, **how: object) -> str:
    return boe._extract_boe_xml(xml, **how)[0]


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.asked: list[list[str]] = []
        self.answers: dict[str, Call] = {}

    def run_law(self, args: list[str], out: object = None) -> Call:
        """The commands of `fazan law` with two invented acts behind them."""
        self.asked.append(args)
        words = " ".join(args)
        if told := next((call for start, call in self.answers.items() if words.startswith(start)), None):
            return told
        if words.startswith("boe search"):
            found = [{"id": "BOE-A-1994-26003", "titulo": "Ley 29/1994, de 24 de noviembre, de Arrendamientos Urbanos.", "ambito": "Estatal"}, {"id": "BOE-A-1994-5", "titulo": "Ley 29/1994, de 3 de mayo, de Montes.", "ambito": "Autonómico", "departamento": "Comunidad de Ejemplo"}]
            return Call(found if "29/1994" in words else [], code=EXIT_OK if "29/1994" in words else EXIT_NOT_FOUND, error="[law] ERROR: nothing matched")
        body, name, extra = (RENT, "rent.md", {"id": "BOE-A-1994-26003", "jurisdiction": "es"}) if args[0] == "boe" else (EU, f"eu_{args[args.index('--as-of') + 1]}.md", {"celex": "32019R0001", "jurisdiction": "eu"})
        with contextlib.redirect_stdout(io.StringIO()):
            write_artifact(Path(str(out)), name, f"# Ley 29/1994\n\n---\n{body}", kind="law", source_url="https://www.boe.es/x", retrieved_at="2027-01-01T00:00:00Z", version_or_as_of="x", extra={**extra, "official": True, "act_status": "in_force"})
        return Call([{"path": str(Path(str(out)) / name)}])

    def find(self, text: str, known: dict[str, str] | None = None, **days: str) -> list[audit.Finding]:
        return audit.audit(text, {**days, **DAYS}, self.dir, self.run_law, known)

    def act(self, body: str) -> Call:
        with contextlib.redirect_stdout(io.StringIO()):
            write_artifact(self.dir, "act.md", f"# Ley\n\n---\n\n{body}", kind="law", source_url="https://www.boe.es/x", retrieved_at="2027-01-01T00:00:00Z", version_or_as_of="x", extra={"id": "BOE-A-1994-26003", "jurisdiction": "es", "official": True, "act_status": "in_force"})
        return Call([{"path": str(self.dir / "act.md")}])

    def one(self, text: str, **days: str) -> audit.Finding:
        found = self.find(text, **days)
        self.assertEqual(len(found), 1, found)
        return found[0]


class Quotations(Case):
    def test_a_right_quotation_is_exact_in_any_print(self) -> None:
        for words, since in {"Si esta fuera inferior a cinco años, se prorrogará": "2019-03-06", "Si ésta fuera inferior a cinco años se prorrogará": "2019-03-06", "La duración será libremente pactada. (...) se prorrogará": "1995-01-01"}.items():
            found = self.one(f"Según el artículo 9.1 LAU, «{words}».")
            self.assertEqual((found.kind, f"since {since}" in found.why), ("exact", True), found)

    def test_since_when_the_words_are_the_law_and_not_the_article(self) -> None:
        why = self.one("Según el artículo 9.1 LAU, «Si esta fuera inferior a cinco años, se prorrogará».").why
        self.assertIn("in force since 2019-03-06, written by BOE-A-2019-8; the article as it stands since 2025-01-01", why)
        newer = self.one("Según el artículo 9.2 LAU, «El plazo comienza el día de la entrega».").why
        self.assertIn("in force since 2025-01-01, written by BOE-A-2024-4", newer)
        self.assertNotIn("the article as it stands", newer)
        claim = self.one("El contrato dura al menos 5 años (artículo 9.1 LAU).").more[1]
        self.assertTrue(claim.startswith("Law (in force since 2019-03-06"), claim)

    def test_words_that_a_court_annulled_are_not_exact(self) -> None:
        """The BOE leaves them in the text, with a note below: until January 2027 a quotation of them was "word for word" and nothing more."""
        note = f"{passages.BOE_NOTE}Téngase en cuenta que se declara la inconstitucionalidad y nulidad del inciso destacado del apartado 2, por la Sentencia del TC 9/2020, de 19 de noviembre. Ref. BOE-A-2020-9"
        body = f"""### a7 — Artículo 7 [vigente desde 20150701; norma BOE-A-1994-26003]
Artículo 7. Barcos.
1. El barco llevará una luz en la proa durante la noche.
2. El barco sin permiso de la autoridad pagará una multa.

### a7 — Artículo 7 [ANNULLED IN PART or limited by a court, see the BOE note below; vigente desde 20201222; norma BOE-A-2020-9]
Artículo 7. Barcos.
1. El barco llevará una luz en la proa durante la noche.
2. El barco sin permiso de la autoridad pagará una multa.
{note}
"""
        self.answers["boe text"] = self.act(body)
        found = self.one("Según el artículo 7 LAU, «El barco sin permiso de la autoridad pagará una multa».")
        self.assertEqual((found.kind, "LOOK FIRST: A COURT ANNULLED OR LIMITED" in found.why, "word for word" in found.why), ("read", True, True), found)
        self.assertIn("Sentencia del TC 9/2020", "".join(found.more))
        self.assertEqual(self.one("Según el artículo 7 LAU, «El barco llevará una luz en la proa durante la noche».").kind, "exact", "the note names another paragraph")
        own = self.one("El barco sin permiso paga una multa según el artículo 7.2 LAU.")
        self.assertIn("LOOK FIRST: A COURT ANNULLED", own.why)
        self.assertNotIn("COURT", self.one("El barco lleva una luz por la noche según el artículo 7.1 LAU.").why)
        wrong = self.one("Según el artículo 7 LAU, «El barco sin permiso de la autoridad pagará una multa grande».")
        self.assertEqual((wrong.kind, "Sentencia del TC 9/2020" in "".join(wrong.more)), ("wrong", True))

    def test_a_judgment_on_words_that_a_later_law_replaced(self) -> None:
        """The BOE keeps the note below each later wording: the ruling of 2019 on the municipal tax was told beside the text of 2021."""
        note = f"{passages.BOE_NOTE}Se declara la inconstitucionalidad del apartado 1, por Sentencia del TC 9/2019, de 31 de octubre. Ref. BOE-A-2019-9"
        wording = lambda day, act, words: f"### a7 — Artículo 7 [{passages.ANNULLED} or limited by a court, see the BOE note below; vigente desde {day}; norma {act}]\nArtículo 7. Impuesto.\n1. {words}\n2. Se paga en junio.\n{note}\n\n"  # noqa: E731
        self.answers["boe text"] = self.act(wording("20040101", "BOE-A-2004-1", "El impuesto crece con los años de posesión de la casa.") + wording("20211110", "BOE-A-2021-2", "El impuesto se calcula con el coeficiente del año de la venta.") + wording("20230101", "BOE-A-2022-3", "El impuesto se calcula con el coeficiente del año de la venta."))
        self.assertEqual(self.one("Según el artículo 7 LAU, «El impuesto se calcula con el coeficiente del año de la venta».").kind, "exact")
        self.assertNotIn("COURT", self.one("El impuesto se calcula con un coeficiente según el artículo 7.1 LAU.").why)
        then = "".join(self.one("Según el artículo 7 LAU, «El impuesto crece con los años de posesión de la casa».", sale="20200101").more)
        self.assertIn("note on it (sale 2020-01-01): ", then, "the wording that the court judged, and not the one of today")
        self.answers["boe text"] = self.act(wording("20040101", "BOE-A-2004-1", "El impuesto crece con los años de posesión de la casa.") + wording("20211110", "BOE-A-2021-2", "El impuesto crece con los años de posesión de la casa."))
        self.assertIn("COURT", self.one("Según el artículo 7 LAU, «El impuesto crece con los años de posesión de la casa».").why, "the later law says the same words")

    LIST = """### a5 — Artículo 5 [vigente desde 20100101; norma BOE-A-1994-26003]
Artículo 5. Fin del contrato.
1. El contrato puede terminar por causas objetivas:
a) Por ruina de la casa.
b) Por falta de pago.
d) Por faltas de asistencia al trabajo, aun justificadas pero intermitentes, que alcancen el veinte por ciento.
2. El farero avisará.

"""

    def test_a_letter_that_was_repealed(self) -> None:
        """The article stood, and its letter d) said "(Derogada)" behind a [...]: nobody was told."""
        ended = self.LIST.replace("20100101; norma BOE-A-1994-26003", "20200220; norma BOE-A-2020-9").replace("d) Por faltas de asistencia al trabajo, aun justificadas pero intermitentes, que alcancen el veinte por ciento.", "d) (Derogada)")
        self.answers["boe text"] = self.act(self.LIST + ended)
        said = "Se le despide por faltas de asistencia (artículo 5.1.d) de la LAU)."
        found = self.one(said, letter="20240301")
        self.assertEqual(found.kind, "wrong", found)
        self.assertIn("LETTER d) IS REPEALED on letter 2024-03-01, today 2027-01-01: the article says \"d) (Derogada)\" (in force since 2020-02-20, written by BOE-A-2020-9", found.why)
        self.assertIn("Before that it said: \"d) Por faltas de asistencia", "".join(found.more))
        for same in ("artículo 5.1.d de la LAU", "letra d) del artículo 5.1 de la LAU", "artículo 5.1, letras b) y d), de la LAU"):
            self.assertIn("LETTER d) IS REPEALED", self.one(f"Se le despide por faltas de asistencia, según el {same}.", letter="20240301").why, same)
        self.assertIn("LETTER d) IS REPEALED on today 2027-01-01, and not on letter 2019-03-01", self.one(said, letter="20190301").why)
        self.assertNotIn("REPEALED", self.one("Se le despide por falta de pago (artículo 5.1.b) de la LAU).").why)

    def test_which_letter_is_cited(self) -> None:
        for words, letters in {
            "artículo 52.d) del Estatuto de los Trabajadores": ["d"], "artículo 52.d del Estatuto de los Trabajadores": ["d"], "art. 52 d) del Estatuto de los Trabajadores": ["d"], "artículo 37.3.b bis) del Estatuto de los Trabajadores": ["b bis"],
            "artículo 5.1, letra c) de la LAU": ["c"], "artículo 52, letras c) y d), del Estatuto de los Trabajadores": ["c", "d"], "artículo 5.1.a) y b) de la LAU": ["a", "b"], "artículo 5.1 de la LAU": [],
            "supuesto de la letra d) del artículo 52 del Estatuto de los Trabajadores": ["d"], "apartado d) del artículo 52 del Estatuto de los Trabajadores": ["d"], "plazo (véase a) del artículo 5.1 de la LAU": [],
        }.items():
            text = f"Según el {words}, se paga."
            self.assertEqual(audit._letters(cited.laws(text)[0], text), letters, words)
        self.assertEqual(audit._letters(cited.laws("Under Article 6(1)(f) GDPR it is allowed.")[0]), ["f"])

    def test_what_is_shown_of_a_long_list(self) -> None:
        """The letter that is cited, and the sentence that opens the list: it says for whom, and from when the term runs."""
        filler = " ".join(["Los faros de la costa norte tienen una luz blanca y los de la costa sur tienen una luz roja."] * 6)
        lines = ["Artículo 5. Garantías.", "1. El constructor responde de los daños durante los plazos siguientes, contados desde la entrega de la obra:", f"a) Durante diez años, de los daños. {filler}", f"b) Durante tres años, del resto. {filler}", "c) Durante un año, de la pintura.", f"2. {filler}"]
        shown = audit._beside("La pintura tiene garantía (artículo 5.1.c).", lines, 400, ["c"])
        self.assertIn("contados desde la entrega de la obra: [...] c) Durante un año, de la pintura.", shown)
        self.assertIn("b) Durante tres años", audit._beside("Una cosa sin palabras de la ley.", lines, 700, ["b"]), "the letter is there though it shares no word with the claim")

    def test_a_small_table_is_shown_whole_beside_a_figure(self) -> None:
        """The letter said "for that period the coefficient is 0,21", and the years stood in another sentence of it."""
        filler = " ".join(["El periodo de los barcos que entran en el puerto se cuenta por noches completas y el coeficiente lo aprueba el puerto."] * 6)
        lines = ["4. El coeficiente máximo es el siguiente según el periodo:", *(f"| {n} años. | 0,{n + 10} |" for n in range(1, 12)), filler]
        self.assertIn("| 9 años. | 0,19 |", audit._beside("Para ese periodo el coeficiente máximo del artículo 107.4 es 0,21.", lines, 300))
        self.assertNotIn("| 9 años. |", audit._beside("El coeficiente máximo lo aprueba el puerto (artículo 107.4).", lines, 300), "the number of the article is no figure")
        self.assertIn("| 9 años. | 0,19 |", audit._beside("A los 9 años se paga menos.", [lines[0], *(f"| {n} años. | {'x' * 90} 0,{n + 10} |" for n in range(1, 12)), filler], 300).replace("x" * 90 + " ", ""), "of a large table the row with the same term")

    def test_a_figure_that_was_right_on_the_day_of_the_case(self) -> None:
        """"Twenty days" was the law then and is thirty now: the line said only that it is not in "this passage"."""
        wording = lambda day, act, days: f"### a5 — Artículo 5 [vigente desde {day}; norma {act}]\nArtículo 5. Recurso.\n1. El recurso se resuelve en el plazo de {days} días.\n2. El farero avisará.\n\n"  # noqa: E731
        self.answers["boe text"] = self.act(wording("20100101", "BOE-A-1994-26003", "veinte") + wording("20240320", "BOE-A-2023-9", "treinta"))
        why = lambda days: self.one(f"El recurso se resuelve en {days} días según el artículo 5.1 de la LAU.", hechos="20240202").why  # noqa: E731
        self.assertEqual(why("veinte"), "LOOK FIRST: 'veinte días' is in the law on hechos 2024-02-02, and not on today 2027-01-01, which has 'treinta días'")
        self.assertEqual(why("treinta"), "LOOK FIRST: 'treinta días' is in the law on today 2027-01-01, and not on hechos 2024-02-02, which has 'veinte días'")
        self.assertIn("'cuarenta días' is not in this passage, which has 'veinte días'", why("cuarenta"))

    def test_a_quotation_from_a_law_that_had_ended(self) -> None:
        """Every citation was "exact" on a day long after the end of the law, with one line at the top of the report."""
        right, said = "Según el artículo 9.1 LAU, «Si esta fuera inferior a cinco años, se prorrogará».", "El contrato dura al menos 5 años (artículo 9.1 LAU)."
        with mock.patch.object(audit, "read_source", side_effect=lambda path, real=audit.read_source: (real(path)[0], real(path)[1] | {"act_dates": {"fecha_vigencia": "19950101", "fecha_derogacion": "20220401", "vigencia_agotada": "S"}})):
            for text in (right, said):
                over = self.one(text, sale="20240301")
                self.assertEqual((over.kind, "THE WHOLE LAW HAD ENDED on sale 2024-03-01, today 2027-01-01: no longer in force since 2022-04-01" in over.why), ("wrong", True), over)
            then = self.one(right, sale="20210301")
            self.assertEqual((then.kind, then.more[0]), ("exact", "THE WHOLE LAW HAS ENDED, since 2022-04-01: not in force on today 2027-01-01"))
        note = "Norma derogada, salvo el art. 9, por la disposición derogatoria única de la Ley 3/2022, de 30 de marzo."
        with mock.patch.object(audit, "read_source", side_effect=lambda path, real=audit.read_source: (real(path)[0], real(path)[1] | {"act_dates": {"fecha_vigencia": "19950101", "note": note, "repealed": "20220401"}})):
            perhaps = self.one(right, sale="20240301")
            self.assertEqual((perhaps.kind, "LOOK FIRST: NOT CERTAIN that this was still the law on sale 2024-03-01, today 2027-01-01: act repealed from 2022-04-01" in perhaps.why), ("read", True), perhaps)
            self.assertEqual(self.one(right, sale="20210301").kind, "read", "the words are quoted as the law of today too")

    def test_two_notes_on_the_same_judgment_are_both_read(self) -> None:
        """The first one named paragraph 1, and the one on paragraph 2 was left out."""
        notes = tuple(f"Téngase en cuenta que el apartado {n} no es inconstitucional si se interpreta como dice la Sentencia del TC 13/2021, de 28 de enero. Ref. BOE-A-2021-13" for n in (1, 2))
        self.assertEqual(audit._judged(audit.Wording(["x"], "x", notes=notes), {"2"}), [notes[1]])

    def test_which_paragraphs_a_note_on_a_judgment_names(self) -> None:
        for said, named in {"el inciso «y otros» del apartado 2": "2", "los apartados 1, 3 y 5": "135", "los apartados 2 a 4": "234", "el apartado 1.b)": "1", "el párrafo tercero": "123456", "el precepto": "123456",
                            "este artículo, salvo los párrafos segundo y tercero del apartado 4": "123456", "el apartado 2 del artículo 5": "2"}.items():
            w = audit.Wording(["x"], "x", notes=(f"Se declara inconstitucional y nulo {said}, por Sentencia del TC 9/2020.", "Se modifica el apartado 6 por la Ley 3/2001. Ref. BOE-A-2001-3"))
            self.assertEqual("".join(n for n in "123456" if audit._judged(w, {n})), named, said)
            self.assertTrue(audit._judged(w, set()), "the paragraph of the quotation is not known")

    def test_a_changed_word_is_named_with_the_word_of_the_law(self) -> None:
        found = self.one("Según el artículo 9.1 LAU, «Si esta fuera inferior a seis años, se prorrogará».")
        self.assertEqual(found.kind, "wrong")
        self.assertIn("'seis' is 'cinco' there", found.why)

    def test_the_words_of_another_date(self) -> None:
        text = "Según el artículo 9.1 LAU, «Si esta fuera inferior a cinco años, se prorrogará»."
        found = self.one(text, signed="20190210")
        self.assertEqual(found.kind, "wrong")
        self.assertIn("DEPENDS ON THE DATE", found.why)
        self.assertIn("is the law on today 2027-01-01", found.why)
        self.assertIn("inferior a tres años", found.more[0])
        old = self.one(text.replace("cinco", "cuatro"), signed="20190210")
        self.assertIn("WORDS OF ANOTHER DATE", old.why)
        self.assertIn("from 1995-01-01 until 2013-06-06, when BOE-A-2013-7 changed them", old.why)

    def test_a_day_that_the_letter_names_is_enough_to_ask(self) -> None:
        text = "Firmé el contrato el 10 de febrero de 2019.\n\nSegún el artículo 9.1 LAU, «Si esta fuera inferior a cinco años, se prorrogará»."
        found = self.one(text)
        self.assertEqual(found.kind, "read")
        self.assertIn("NEWER THAN A DAY IN THE TEXT, which speaks of 2019-02-10", found.why)
        self.assertIn("inferior a tres años", found.more[-1])
        self.assertEqual(self.one(text.replace("2019", "2020")).kind, "exact")
        same = self.one(text.replace("9.1", "10").replace("Si esta fuera inferior a cinco años, se prorrogará", "La fianza será de una mensualidad de renta, salvo pacto de las partes sobre garantías adicionales"))
        self.assertEqual(same.kind, "exact")

    def test_right_words_of_another_article_and_paragraph(self) -> None:
        found = self.one("El artículo 9 LAU dice: «El aviso se dará con treinta días de antelación».", left="20190501")
        self.assertIn("WRONG ARTICLE", found.why)
        self.assertIn("Artículo 11. Aviso. / the article cited: Artículo 9. Duración.", found.more[0])
        self.assertIn("in Artículo 9 of this act, paragraph 2", self.one("El artículo 10 LAU dice: «El plazo comienza el día de la entrega».").why)
        self.assertIn("THE WORDS STAND IN PARAGRAPH 2, not 1", self.one("El artículo 9.1 LAU dice: «El plazo comienza el día de la entrega».").why)

    def test_words_that_stand_nowhere(self) -> None:
        found = self.one("El artículo 10 LAU dice: «Queda prohibido tocar la trompeta después de las once de la noche».")
        self.assertEqual((found.kind, "THESE WORDS ARE NOT THERE" in found.why), ("wrong", True))

    def test_a_part_with_effect_later_is_told(self) -> None:
        text = "El artículo 13 LAU dice: «El recargo será del veintiuno por ciento»."
        self.assertNotIn("CHECK", self.one(text, sale="20261001").why)
        self.assertIn("has effect only from 2026-09-01", self.one(text, sale="20260801").why)
        both = self.one("El recargo es del veintiuno por ciento (artículo 13 LAU).", sale="20260801")
        self.assertTrue(any("'dieciocho' is 'veintiuno'" in m or "'veintiuno' is 'dieciocho'" in m for m in both.more), f"on 2026-08-01 either wording can be the law: {both}")


class WithoutAnArticle(Case):
    """"The Ley 29/1994 says: «...»". The words tell which article it is."""

    def test_the_words_tell_the_article_and_since_when(self) -> None:
        found = self.one("La Ley 29/1994, de Arrendamientos Urbanos, dice: «El recargo será del dieciocho por ciento».", signed="20100101")
        self.assertEqual((found.kind, found.what), ("wrong", "Ley 29/1994 [art. 13 BOE-A-1994-26003]"))
        self.assertIn("is the law on signed 2010-01-01 (in force since 2000-01-01, written by BOE-A-1999-3; the law until 2026-07-15 or 2026-09-01, when BOE-A-2026-3 changed them), and not on today", found.why)
        self.assertTrue(found.why.endswith("The text names no article: this is Artículo 13"), found.why)
        self.assertEqual(self.one("La Ley 29/1994, de Arrendamientos Urbanos, dice: «El plazo comienza el día de la entrega».").kind, "exact")

    def test_words_that_are_the_law_of_no_day_asked_for(self) -> None:
        found = self.one("La Ley 29/1994, de Arrendamientos Urbanos, dice: «El aviso se dará con treinta días de antelación».")
        self.assertIn("REPEALED on today", found.why)
        self.assertIn("this is Artículo 11", found.why)

    def test_each_point_of_a_list_under_the_act(self) -> None:
        found = self.find("Copio dos frases de la Ley 29/1994, de Arrendamientos Urbanos:\n\n1. «El plazo comienza el día de la entrega.»\n\n2. «Todo contrato se inscribirá en el registro.»")
        self.assertEqual([(f.place.partition(",")[0], f.kind) for f in found], [("point 1", "exact"), ("point 2", "wrong")])
        self.assertIn("NOT IN FORCE on today 2027-01-01: its first wording starts on 2030-01-01", found[1].why)

    def test_an_article_named_in_the_quotation_hides_nothing(self) -> None:
        """The reference of the law to another article was taken for the writer's, and the quotation was in no count at all."""
        found = self.one("Según la Ley 29/1994, de Arrendamientos Urbanos: «La fianza del artículo 10 será de dos mensualidades de renta, salvo pacto de las partes sobre garantías adicionales».")
        self.assertEqual(found.kind, "wrong")
        self.assertIn("NOT WORD FOR WORD", found.why)

    def test_words_that_no_wording_has_are_not_checked(self) -> None:
        found = self.one("Según la Ley 29/1994, de Arrendamientos Urbanos, «el faro se pinta de blanco cada primavera por la tarde».")
        self.assertEqual(found.kind, "unchecked")
        self.assertIn("THESE WORDS STAND IN NO WORDING", found.why)

    def test_a_law_read_by_its_articles_alone_asks_for_the_article(self) -> None:
        [found] = self.find("The Housing Act 1988 says: “The tenant shall paint the lighthouse white every spring.”", {"Housing Act 1988": "ukpga/1988/50"})
        self.assertEqual(found.kind, "unchecked")
        self.assertIn("QUOTED WITHOUT AN ARTICLE", found.why)
        self.assertEqual(self.asked, [])

    LAU = "Ley 29/1994, de Arrendamientos Urbanos"

    def kinds(self, text: str, **days: str) -> list[tuple[str, str]]:
        return [(f.what, f.kind) for f in self.find(text.replace("LAU!", self.LAU), **days)]

    def test_the_law_of_the_sentence_goes_before_an_earlier_article(self) -> None:
        """"Dice" took the quotation to the last article above, and the exact one there became wrong."""
        exact = ("Ley 29/1994 [art. 9 BOE-A-1994-26003]", "exact")
        self.assertIn(exact, self.kinds("El artículo 10 LAU regula la fianza.\n\nLa LAU! dice: «El plazo comienza el día de la entrega»."))
        self.assertIn(exact, self.kinds("El artículo 10 LAU regula la fianza. Sin embargo, la LAU! dispone: «El plazo comienza el día de la entrega»."))
        self.assertIn(("artículo 9 LAU [art. 9 BOE-A-1994-26003]", "exact"), self.kinds("La LAU! lo regula. El artículo 9 LAU dice: «El plazo comienza el día de la entrega»."))
        self.assertIn(("Reglamento (UE) 2019/1 [art. 1 32019R0001]", "exact"), self.kinds("No se trata de la LAU!. «This Regulation gives passengers of trams a right to be told of delays», dice el Reglamento (UE) 2019/1."))

    def test_it_says_so_in_the_next_paragraph(self) -> None:
        for text in ("La LAU! regula los contratos.\n\nDice así:\n\n> El plazo comienza el día de la entrega.\n\nEl artículo 10 LAU regula la fianza.",
                     "Dos reglas de la LAU!:\n\na) Fianza del inquilino: «La fianza será de una mensualidad de renta»\n\nb) Cómputo del plazo: «El plazo comienza el día de la entrega»"):
            self.assertIn(("Ley 29/1994 [art. 9 BOE-A-1994-26003]", "exact"), self.kinds(text), text)

    def test_words_of_a_contract_or_a_judgment_are_not_called_a_wrong_quotation_of_the_law(self) -> None:
        self.assertEqual(self.kinds("En nuestro contrato, sujeto a la LAU!, la cláusula tercera dice: «El faro se pinta de blanco cada primavera por la tarde»."), [("Ley 29/1994", "named")])
        found = self.one(f"En el contrato, sujeto a la {self.LAU}, se dice: «La fianza será de dos mensualidades de renta, salvo pacto de las partes sobre garantías adicionales».")
        self.assertEqual(found.kind, "read")
        self.assertIn("ARE THESE WORDS OF THE LAW", found.why)
        self.answers["es tc"] = Call([], code=EXIT_NOT_FOUND, error="[law] ERROR: the Constitutional Court has no decision STC 999/2019")
        self.assertEqual([what for what, _ in self.kinds("En el ámbito de la LAU!, «el recurso deberá resolverse con imparcialidad en tres días» (STC 999/2019).") if "29/1994" not in what], ["STC 999/2019"])
        self.assertEqual(self.kinds("Se aplica la LAU! (en adelante, «la Ley de Viviendas Especiales»)."), [("Ley 29/1994", "named")])

    def test_the_preamble_is_no_rule(self) -> None:
        """It keeps the first words of the law for ever, and so an old rule was exact for today. The BOE writes its heading in two ways, and
        one of them was taken for an article."""
        for heading in ("preambulo", "pr — [preambulo]"):
            preamble = f"### {heading} [vigente desde 19950101; norma BOE-A-1994-26003]\nEl plazo mínimo de los contratos será de cinco años de duración.\n\n"
            self.answers["boe text"] = self.act(preamble + "### a1 — Artículo 1 [vigente desde 19950101; norma BOE-A-1994-26003]\nArtículo 1. El plazo mínimo de los contratos será de cinco años de duración.\n\n"
                                                "### a1 — Artículo 1 [vigente desde 20130606; norma BOE-A-2013-7]\nArtículo 1. El plazo mínimo de los contratos será de tres años de duración.\n\n"
                                                "### a2 — Artículo 2 [vigente desde 19950101; norma BOE-A-1994-26003]\nArtículo 2. Gatos.\n")
            found = self.one(f"La {self.LAU} dice: «El plazo mínimo de los contratos será de cinco años de duración».")
            self.assertEqual(found.kind, "wrong", heading)
            self.assertIn("was the law from 1995-01-01 until 2013-06-06, when BOE-A-2013-7 changed them, not on today", found.why)
            self.answers["boe text"] = self.act(preamble + "### a2 — Artículo 2 [vigente desde 19950101; norma BOE-A-1994-26003]\nArtículo 2. Gatos.\n")
            found = self.one(f"La {self.LAU} dice: «El plazo mínimo de los contratos será de cinco años de duración».")
            self.assertEqual((found.kind, "IN THE PREAMBLE" in found.why), ("unchecked", True), heading)

    def test_words_that_left_the_law_and_came_back(self) -> None:
        def wording(day: str, years: str, mark: str = "") -> str:
            return f"### a1 — Artículo 1 [{mark}vigente desde {day}; norma BOE-A-{day[:4]}-1]\nArtículo 1. El contrato durará como mínimo {years} años en todo caso.\n\n"

        quote = f"La {self.LAU} dice: «El contrato durará como mínimo cinco años en todo caso»."
        self.answers["boe text"] = self.act(wording("19950101", "cinco") + wording("20130606", "tres") + wording("20190306", "cinco") + wording("20240101", "siete"))
        both = "from 1995-01-01 until 2013-06-06, when BOE-A-2013-1 changed them, and from 2019-03-06 until 2024-01-01, when BOE-A-2024-1 changed them"
        self.assertIn(f"was the law {both}, not on signed 2015-01-01, today 2027-01-01", self.one(quote, signed="20150101").why)
        self.assertIn(f"is the law on signed 2010-01-01 ({both}), and not on today", self.one(quote, signed="20100101").why)
        self.answers["boe text"] = self.act(wording("20200101", "cinco") + wording("20200101", "tres"))
        self.assertIn("stood in a wording of 2020-01-01 that another one replaced before it began, or on its first day", self.one(quote).why)
        self.answers["boe text"] = self.act(wording("19950101", "cinco", "REMOVED between 20130605 and 20130701, NOT IN FORCE; "))
        self.assertIn("until the article was removed, between 2013-06-05 and 2013-07-01), and not on today", self.one(quote, signed="20100101").why)

    def test_of_two_articles_with_the_words_the_one_that_has_them_on_every_day(self) -> None:
        self.answers["boe text"] = self.act("### a1 — Artículo 1 [vigente desde 19950101; norma BOE-A-1994-26003]\nArtículo 1. El plazo será de treinta días naturales.\n\n### a1 — Artículo 1 [vigente desde 20200101; norma BOE-A-2019-9]\nArtículo 1. No hay plazo.\n\n"
                                            "### a2 — Artículo 2 [vigente desde 19950101; norma BOE-A-1994-26003]\nArtículo 2. El plazo será de treinta días naturales.\n")
        found = self.one(f"La {self.LAU} dice: «El plazo será de treinta días naturales».", signed="20100101")
        self.assertEqual((found.kind, found.what), ("exact", "Ley 29/1994 [art. 2 BOE-A-1994-26003]"))

    def test_the_number_given_for_a_name_decides_between_two_laws(self) -> None:
        """The report asked for it, and then did not take it."""
        for name in ("Ley 29/1994", "Ley 29/94", "Ley 29/1994, de Montes"):
            [found] = self.find("La Ley 29/1994 dice: «El plazo comienza el día de la entrega».", {name: "BOE-A-1994-5"})
            self.assertEqual(found.what, "Ley 29/1994 [art. 9 BOE-A-1994-5]")
        self.assertFalse([asked for asked in self.asked if asked[:2] == ["boe", "search"]])


class Provisions(Case):
    def test_articles_and_paragraphs_that_do_not_exist(self) -> None:
        self.assertIn("NO SUCH ARTICLE", self.one("El artículo 99 LAU lo permite.").why)
        found = self.one("El artículo 9.5 LAU lo permite.")
        self.assertEqual((found.kind, "NO PARAGRAPH 5 in this article: it has 1 to 2" in found.why), ("wrong", True))
        self.assertEqual(self.one("El artículo 10.1 LAU lo permite.").kind, "read", "an article without numbered paragraphs says nothing against it")

    def test_a_repealed_article_and_one_that_has_not_started(self) -> None:
        found = self.one("El artículo 11 LAU exige un aviso.")
        self.assertEqual((found.kind, "REPEALED on today" in found.why), ("wrong", True))
        self.assertIn("treinta días", found.more[0])
        both = self.one("El artículo 11 LAU exige un aviso.", left="20190501")
        self.assertEqual(both.kind, "read")
        self.assertTrue(any("REPEALED on today 2027-01-01, but the law on left 2019-05-01" in m for m in both.more), both)
        self.assertIn("first wording starts on 2030-01-01", self.one("El artículo 12 LAU exige el registro.").why)

    def test_a_claim_stands_beside_the_law_and_a_wrong_number_comes_first(self) -> None:
        found = self.one("El contrato dura al menos siete años (artículo 9.1 LAU).")
        self.assertEqual(found.kind, "read")
        self.assertIn("'siete años' is not in this passage, which has 'cinco años'", found.why)
        self.assertTrue(any("inferior a cinco años" in m for m in found.more))
        right = self.one("El contrato dura al menos 5 años (artículo 9.1 LAU).")
        self.assertEqual((right.kind, right.why), ("read", "in the writer's words"))

    def test_an_article_that_came_after_a_date_of_the_case_is_told(self) -> None:
        self.answers["boe text"] = self.act("### a14 — Artículo 14 [vigente desde 20200101; norma BOE-A-2019-9]\nArtículo 14. Aviso.\nEl aviso se dará por escrito.\n")
        found = self.one("El aviso se da por escrito (artículo 14 LAU).", signed="20190210")
        self.assertEqual(found.kind, "read")
        self.assertEqual(found.why, "in the writer's words. NOT IN FORCE on signed 2019-02-10: its first wording starts on 2020-01-01")
        self.assertNotIn("NOT IN FORCE", self.one("El aviso se da por escrito (artículo 14 LAU).", signed="20200210").why)

    def test_two_articles_with_one_number(self) -> None:
        """A decree and the regulation that it approves each have an article 4."""
        self.answers["boe text"] = self.act("### a4 — Artículo 4 [vigente desde 20200101; norma BOE-A-2019-9]\nArtículo 4. Entrada en vigor.\nEl decreto empieza mañana.\n\n"
                                            "### a4-2 — Artículo 4 [vigente desde 20200101; norma BOE-A-2019-9]\nArtículo 4. Farero.\nEl farero vive en el faro y cobra cada mes.\n1. Uno.\n2. Dos.\n")
        self.assertEqual(self.one("El artículo 4 LAU dice: «El farero vive en el faro».").kind, "exact")
        self.assertEqual(self.one("El artículo 4 LAU dice: «El decreto empieza mañana».").kind, "exact")
        self.assertEqual(self.one("Sobre el farero, que vive en el faro y cobra cada mes, el artículo 4 LAU dice: «El decreto empieza mañana».").kind, "exact", "the quotation says which")
        found = self.one("El farero cobra cada mes (artículo 4 LAU).")
        self.assertEqual((found.kind, "El farero vive en el faro y cobra cada mes" in str(found.more)), ("read", True), found)

    def test_a_list_in_the_last_paragraph_is_no_paragraph(self) -> None:
        text = "### a9 — Artículo 9 [vigente desde 20200101; norma BOE-A-2019-9]\nArtículo 9. Fin.\n1. El contrato acaba.\n2. El dueño puede resolverlo por:\n1. Falta de pago{0}\n2. Subarriendo sin permiso{0}\n3. Daños causados en la finca{0}\n4. Ruidos de noche.\n"
        for end, missing in {";": "wrong", ".": "read"}.items():
            self.answers["boe text"] = self.act(text.format(end))
            self.assertEqual(self.one("Según el artículo 9.2 LAU, «Daños causados en la finca».").kind, "exact", end)
            self.assertEqual(self.one("Según el artículo 9.3 LAU, el contrato se resuelve.").kind, missing, "what nothing tells is not called wrong")
            self.assertEqual(self.one("Según el artículo 9.3 LAU, «Daños causados en la finca».").kind, "wrong" if end == ";" else "exact")
            self.assertIn("THE WORDS STAND IN PARAGRAPH 2, not 1" if end == ";" else "THE WORDS STAND IN ANOTHER PARAGRAPH, not 1", self.one("Según el artículo 9.1 LAU, «Daños causados en la finca».").why)

    def test_a_quotation_in_the_next_paragraph(self) -> None:
        law = "Conforme al artículo 9.1 LAU, el contrato se prorroga.\n\n"
        for other in ("Asimismo, el contrato dice: «El farero pagará el agua y la luz del faro».", "Él me escribió: «Te devuelvo todo el dinero mañana mismo»."):
            self.assertEqual([f.kind for f in self.find(law + other)], ["read"], "a contract or a message, and not the article")
        for own in ("> «Si esta fuera inferior a seis años, se prorrogará».", "«Si esta fuera inferior a seis años, se prorrogará»."):
            self.assertEqual([f.kind for f in self.find(law.replace("se prorroga.", "se prorroga:") + own)], ["wrong"], own)

    def test_a_judgment_far_above_does_not_take_the_quotations_of_the_law(self) -> None:
        self.answers["es tc text STC 182/2021"] = self.act("El Tribunal anula el impuesto sobre los faros.\n")
        text = "En la STC 182/2021 se anuló el impuesto.\n\n{}El artículo 9.1 LAU {}:\n\n> «Si esta fuera inferior a diez años, se prorrogará.»\n"
        for between, says in (("", "dispone literalmente"), ("Otra cosa.\n\n", "dispone"), ("", "no dice nada del faro\n\nDice así")):
            found = self.find(text.format(between, says))
            self.assertEqual([(f.kind, "THESE WORDS ARE NOT in" in f.why) for f in found if f.what.startswith("artículo")], [("wrong", False)], found)
            self.assertNotIn("THESE WORDS ARE NOT in the text of this judgment", str(found))
        for other in ("El farero me escribió:", "El contrato dice:"):
            self.assertEqual([f.kind for f in self.find(f"El artículo 9.1 LAU fija el plazo.\n\n{other}\n\n> «Te pago cada noche del año en el faro.»\n")], ["read"], other)

    def test_a_german_sentence_that_ends_with_a_number(self) -> None:
        german = "Der Mieter hat die Kündigung nicht verstanden, und das ist auch kein Wunder. "
        for text, claim in {"Gemäß § 573 Abs. 2 BGB gilt das für Nr. 1 und 2. Der Mieter zahlte 500 Euro für die Renovierung.": "Gemäß § 573 Abs. 2 BGB gilt das für Nr. 1 und 2.", "Nach § 573 Abs. 2 BGB gilt das am 1. und 2. Mai in der Wohnung.": "Nach § 573 Abs. 2 BGB gilt das am 1. und 2. Mai in der Wohnung.",
                            "Das gilt für Nr. 1 und 2. Die Frist steht in § 573 Abs. 2 BGB.": "Die Frist steht in § 573 Abs. 2 BGB."}.items():
            self.assertEqual(audit._items(german + text, {})[0][0].claim, claim)

    def test_two_numbers_are_not_one(self) -> None:
        for text, term in {"Según el artículo 10, 5 años dura la fianza.": "5 años", "Son 1.500 euros.": "1.500 euros", "Son 1,500.50 euros.": "1,500.50 euros", "Dura 2,5 años.": "2,5 años", "En 2019, 30 días.": "30 días"}.items():
            self.assertEqual([m[0] for m in audit._TERM.finditer(text)][-1:], [term], text)

    def test_parts_of_a_quotation_do_not_share_words(self) -> None:
        self.assertTrue(audit._holds("el farero cobra y el farero calla", "el farero (...) el farero calla"))
        self.assertFalse(audit._holds("el farero cobra una paga", "el farero cobra (...) cobra una paga"))

    def test_the_next_sentence_can_hold_the_mistake(self) -> None:
        found = self.one("El artículo 9.1 LAU fija la duración del contrato. Si esta fuera inferior, la duración se prorrogará siete años. La inquilina pagó 300 euros.\n\nEl piso tiene 40 años.")
        self.assertIn("'siete años' is not in this passage", found.why)
        self.assertNotIn("300", str(found), "a sentence about the facts is not compared with the law")
        self.assertNotIn("40 años", str(found))
        two = self.find("El artículo 9.1 LAU fija la duración. El aviso de treinta días de antelación está en el artículo 11 LAU.", left="20190501")
        self.assertNotIn("aviso", two[0].more[0], "the sentence of the next citation belongs to that one")

    def test_an_exact_quotation_comes_with_the_law_around_it(self) -> None:
        found = self.one("El artículo 9.1 LAU dice que la duración «será libremente pactada».")
        self.assertEqual(found.kind, "exact")
        self.assertIn("Si esta fuera inferior a cinco años", found.more[0])
        self.assertEqual(self.one("El artículo 9.2 LAU dice: «El plazo comienza el día de la entrega».").more, [])

    def test_a_quotation_that_stops_before_the_exception_is_not_called_exact(self) -> None:
        """Three of ten practice letters quoted a rule word for word up to the comma before "salvo", "excepto" or "except", and hid the case of
        the client behind it. All three stood under EXACT."""
        for words, told in {
            "El artículo 10 LAU dice: «La fianza será de una mensualidad de renta», sin excepción.": "salvo pacto de las partes sobre garantías",
            'Article 2(1) of Regulation (EU) 2019/1 says: "Passengers shall receive EUR 250 within seven days".': "unless the delay was caused by snow",
        }.items():
            found = self.one(words)
            self.assertEqual(found.kind, "read", found)
            self.assertIn("LOOK FIRST: THE SENTENCE GOES ON WITH AN EXCEPTION", found.why)
            self.assertIn(told, found.why)
        for words in (
            "El artículo 10 LAU dice: «La fianza será de una mensualidad de renta», salvo que se pacte otra garantía.",
            "El artículo 10 LAU dice: «La fianza será de una mensualidad de renta», y las partes no han hecho ningún pacto sobre garantías adicionales.",
        ):
            self.assertNotIn("EXCEPTION", self.one(words).why, "the writer tells it")

    def test_a_no_just_before_the_words_quoted_is_told(self) -> None:
        law = lambda words: audit.Law("X", whole=True, articles={"5\tArtículo 5": [audit.Wording([words], "x", "20200101")]})  # noqa: E731
        item = lambda text: audit._items(text, {"ley de ejemplo": "BOE-A-2020-1"})[0][0]  # noqa: E731
        cut = lambda words, text: audit._cut_off(text.split("«")[1].split("»")[0], law(words).articles["5\tArtículo 5"], item(text))  # noqa: E731
        said = "El artículo 5 de la Ley 29/1994 dice que el arrendador «podrá resolver el contrato por obras»."
        self.assertIn('THE LAW SAYS "no" JUST BEFORE', cut("El arrendador no podrá resolver el contrato por obras.", said))
        self.assertEqual(cut("El arrendador no podrá resolver el contrato por obras.", said.replace("que el", "que no")), "")
        self.assertEqual(cut("De no avisar, el arrendador podrá resolver el contrato por obras.", said), "")
        self.assertIn('THE LAW SAYS "no"', cut("El arrendador no podrá resolver el contrato por obras.", f"No obstante, {said}"), "another word")
        self.assertIn("EXCEPTION", cut("El arrendador podrá resolver el contrato por obras, salvo urgencia grave.", f"Siempre que se pueda, hay que leer la ley. {said}"), "an exception to something else")
        self.assertIn("EXCEPTION", cut("El arrendador podrá resolver el contráto por obras, salvo urgencia grave.", said), "printed with another accent")
        self.assertEqual(cut("No cabe prórroga. El arrendador podrá resolver el contrato por obras, sin perjuicio de otras acciones.", said), "")

    def test_the_law_of_regions_with_the_same_number(self) -> None:
        for text, number in {
            "El artículo 10 de la Ley 29/1994, de 24 de noviembre, de Arrendamientos Urbanos, lo dice.": "BOE-A-1994-26003",
            "El artículo 10 de la Ley 29/1994 lo dice.": "BOE-A-1994-26003",
            "El artículo 10 de la Ley 29/1994, de montes, lo dice.": "BOE-A-1994-5",
            "El artículo 10 de la Ley 29/1994 de la Comunidad de Ejemplo lo dice.": "BOE-A-1994-5",
            "Arrendamientos (Ley 29/1994), art. 10": "BOE-A-1994-26003",
        }.items():
            self.assertIn(f"[art. 10 {number}]", self.one(text).what, text)

    def test_what_cannot_be_resolved_or_read_is_never_dropped(self) -> None:
        self.assertEqual(self.one("El artículo 10 de la Ley 77/1999 lo dice.").kind, "unchecked")
        self.assertIn('NO ACT NAMED with it that is recognised here. Say which one: --act "its name in the text=NUMBER"', self.one("Article 10 says so.").why)
        self.assertEqual(self.one("Under section 10 of the Lamps Act 1988, no.").why, "THE ACT IS NOT KNOWN HERE by the name 'Lamps Act 1988'. Say which one: --act \"Lamps Act 1988=NUMBER\"")
        self.answers["boe text"] = Call(code=EXIT_UPSTREAM, error="[law] ERROR: the site did not answer")
        found = self.one("El artículo 10 LAU lo dice.")
        self.assertEqual((found.kind, "the site did not answer" in found.why), ("unchecked", True))

    def test_an_act_is_asked_once_for_all_its_articles(self) -> None:
        self.find("El artículo 9 LAU. El artículo 10 LAU. El artículo 11 LAU.")
        self.assertEqual([a for a in self.asked if a[1] == "text"], [["boe", "text", "BOE-A-1994-26003", "--all-versions"]])


class Effects(Case):
    """BOE starts a whole wording on one day, and a part of it can have effect later or had it before."""
    TAX = """
### a29 — Artículo 29 [vigente desde 20200101; norma BOE-A-2019-1]
El tipo será del 25 por ciento.

### a29 — Artículo 29 [a part has effect only from 20250101; vigente desde 20241222; norma BOE-A-2024-7]
El tipo será del 20 por ciento.

### a29 — Artículo 29 [vigente desde 20241225; norma BOE-A-2024-9]
El tipo será del 20 por ciento. El plazo es de un mes.

### a30 — Artículo 30 [a part had effect already from 20230101; vigente desde 20230318; norma BOE-A-2023-2]
Se cotizará un 0,6 por ciento.
"""

    def law(self) -> audit.Law:
        with mock.patch(f"{__name__}.RENT", self.TAX):
            return audit._spain("BOE-A-1994-26003", self.dir, self.run_law)

    def test_which_wordings_are_looked_at(self) -> None:
        law = self.law()
        on = lambda article, day: [w.begins for w in audit._on(next(ws for name, ws in law.articles.items() if name.startswith(article)), day)]  # noqa: E731
        self.assertEqual(on("a29", "20241221"), ["20200101"])
        self.assertEqual(on("a29", "20241223"), ["20200101", "20241222"])
        self.assertEqual(on("a29", "20241228"), ["20200101", "20241222", "20241225"], "a change by another act between does not end the doubt")
        self.assertEqual(on("a29", "20250101"), ["20241225"])
        self.assertEqual((on("a30", "20221231"), on("a30", "20230208"), on("a30", "20230401")), ([], ["20230318"], ["20230318"]))

    def test_the_wording_of_a_day_is_the_one_that_a_comparison_takes(self) -> None:
        """`audit` reads all wordings at once, and took the last in the order of the BOE: for article 43 of the general tax act that was a correction
        of 2004, printed behind the wording of 2015. An article removed in 2021 was "repealed" in 2019 too. 303 provisions of the saved laws."""
        version = lambda starts, published, act, words: f"<version id_norma='{act}' fecha_publicacion='{published}' fecha_vigencia='{starts}'><p>{words}</p></version>"  # noqa: E731
        xml = (
            "<texto><bloque id='a43' titulo='Artículo 43'>" + version("20040701", "20031218", "A", "Uno.") + version("20151012", "20150922", "B", "Tres.") + version("20040719", "20040719", "C", "Dos.") + "</bloque>"
            "<bloque id='a331' titulo='Artículo 331'>" + version("20160102", "20151031", "A", "Uno.") + version("20230101", "20220727", "D", "Dos.") + version("20221007", "20220907", "E", "Tres.") + "</bloque>"
            "<bloque id='a199' titulo='Artículo 199' fecha_caducidad='20210903'>" + version("19000101", "18890725", "A", "Uno.") + version("19831026", "19831025", "F", "Dos.") + "</bloque>"
            "<bloque id='a200' titulo='Artículo 200'>" + version("20210903", "20210603", "G", "Uno.") + "</bloque></texto>"
        ).encode()
        with mock.patch(f"{__name__}.RENT", "\n" + audit_text(xml, all_versions=True)):
            law = audit._spain("BOE-A-1994-26003", self.dir, self.run_law)
        for name, wordings in law.articles.items():
            for day in ("19500101", "20040705", "20040720", "20150101", "20190101", "20220801", "20221101", "20230201", "20261231"):
                shown = audit_text(xml, as_of=day)
                part = next((p for p in shown.split("### ") if p.startswith(name.partition("\t")[0] + " ")), "")
                self.assertEqual([line for w in audit._on(wordings, day) if not w.over(day) for line in w.lines], [line for line in part.partition("## ")[0].splitlines()[1:] if line], (name, day))

    def test_words_of_one_of_two_wordings_are_not_certain(self) -> None:
        """Where two wordings can be the law of a day, the words of one of them passed as EXACT when the newest had no mark of its own."""
        with mock.patch(f"{__name__}.RENT", self.TAX):
            levy, rate, old = ("El artículo 30 LAU dice: «Se cotizará un 0,6 por ciento».", "El artículo 29 LAU dice: «El tipo será del 20 por ciento».", "El artículo 29 LAU dice: «El tipo será del 25 por ciento».")
            for text, day, told in (
                (levy, "20230208", "had effect already from 2023-01-01"), (rate, "20241223", "has effect only from 2025-01-01"), (rate, "20241228", "has effect only from 2025-01-01"), (old, "20241228", "has effect only from 2025-01-01"),
            ):
                found = audit.audit(text, {"today": day}, self.dir, self.run_law)[0]
                self.assertEqual(found.kind, "read", (text, day, found))
                self.assertIn("LOOK FIRST: NOT CERTAIN FOR THE DAY", found.why)
                self.assertIn(told, found.why)
            for text, day, kind in ((rate, "20250101", "exact"), (old, "20241221", "exact"), (levy, "20230401", "exact"), (levy, "20221231", "wrong"), (old, "20250101", "wrong")):
                self.assertEqual(audit.audit(text, {"today": day}, self.dir, self.run_law)[0].kind, kind, (text, day))

    def test_a_wording_or_a_removal_without_a_day_is_not_certain(self) -> None:
        """Two decrees of one day make one wording without a date; and the BOE does not always tell on which day an article was removed."""
        law = """
### a10 — Artículo 10 [vigente desde 20261002; norma BOE-A-2026-2]
La fianza será de un mes.

### a10 — Artículo 10 [no effective date in BOE data, published 20261007; norma BOE-A-2026-3]
La fianza será de dos meses.

### a11 — Artículo 11 [REMOVED (date not given by BOE), NOT IN FORCE; last wording; vigente desde 20100101; norma BOE-A-2010-1]
El aviso será de tres días.

### a12 — Artículo 12 [REMOVED between 20210604 and 20210903, NOT IN FORCE; last wording; vigente desde 20100101; norma BOE-A-2010-1]
El aviso será de diez días.
"""
        with mock.patch(f"{__name__}.RENT", law):
            for article, words, day, kind in (
                (10, "La fianza será de dos meses", "20261008", "read"), (10, "La fianza será de un mes", "20261008", "read"), (10, "La fianza será de un mes", "20261003", "exact"),
                (11, "El aviso será de tres días", "20200101", "read"), (12, "El aviso será de diez días", "20210701", "read"), (12, "El aviso será de diez días", "20210101", "exact"), (12, "El aviso será de diez días", "20220101", "wrong"),
            ):
                found = audit.audit(f"El artículo {article} LAU dice: «{words}».", {"today": day}, self.dir, self.run_law)[0]
                self.assertEqual(found.kind, kind, (article, words, day, found))
                self.assertEqual("LOOK FIRST: NOT CERTAIN FOR THE DAY" in found.why, kind == "read", found)

    def test_an_exception_that_came_later_is_told(self) -> None:
        law = """
### a7 — Artículo 7 [vigente desde 20100101; norma BOE-A-2010-1]
1. El plazo será de un mes.
2. El aviso será de tres días.

### a7 — Artículo 7 [vigente desde 20200101; norma BOE-A-2020-1]
1. El plazo será de un mes, salvo en agosto.
2. El aviso será de tres días.
"""
        with mock.patch(f"{__name__}.RENT", law):
            self.assertIn("EXCEPTION", self.one("El artículo 7.1 LAU dice: «El plazo será de un mes».", paid="20150101").why)
            self.assertEqual(self.one("El artículo 7.2 LAU dice: «El aviso será de tres días».", paid="20150101").kind, "exact")


class Union(Case):
    def test_an_eu_act_in_the_language_of_the_letter(self) -> None:
        found = self.find('Under Article 2(1) of Regulation (EU) 2019/1, "Passengers shall receive EUR 250 within seven days, unless the delay was caused by snow". Under Article 2(1) of Regulation (EU) 2019/1 passengers get EUR 600. Article 9 of Regulation (EU) 2019/1 is the basis of this.')
        self.assertEqual([f.kind for f in found], ["exact", "read", "wrong"])
        self.assertIn("'EUR 600' is not in this passage", found[1].why)
        self.assertIn("its last one is 3", found[2].why)
        self.assertEqual(self.asked[0], ["eu", "text", "32019R0001", "--as-of", "20270101", "--lang", "ENG"])

    def test_words_near_those_of_another_article_come_with_the_article_cited(self) -> None:
        found = self.one('Under Article 2(1) of Regulation (EU) 2019/1, "This Regulation gives passengers of trams a right to be warned of delays".')
        self.assertEqual((found.kind, found.why), ("wrong", "NOT IN THIS ARTICLE, and word for word in no other. The nearest words stand in Article 1"))
        self.assertIn('The article cited (as read for 2027-01-01): "1. Passengers shall receive EUR 250', found.more[0])
        self.assertIn("right to be told of delays", found.more[1])

    def test_on_which_days_the_words_were_read(self) -> None:
        cited = "Under Article 2(1) of Regulation (EU) 2019/1 passengers get money within seven days."
        self.assertIn("Law (the same words on every day above): 1. Passengers", self.one(cited, flight="20220101").more[1])
        later = EU.replace("EUR 250", "EUR 300")
        with contextlib.redirect_stdout(io.StringIO()):
            write_artifact(self.dir, "later.md", f"# Act\n\n---\n{later}", kind="law", source_url="https://www.boe.es/x", retrieved_at="2027-01-01T00:00:00Z", version_or_as_of="x", extra={"celex": "32019R0001", "jurisdiction": "eu", "official": True, "act_status": "in_force"})
        self.answers["eu text 32019R0001 --as-of 20270101"] = Call([{"path": str(self.dir / "later.md")}])
        told = "\n".join(self.one(cited, flight="20220101", claim="20230101").more)
        self.assertIn("(as read for 2022-01-01, 2023-01-01): 1. Passengers shall receive EUR 250", told)
        self.assertIn("(as read for 2027-01-01)", told)


    def test_a_day_that_could_not_be_read_is_told_as_not_known(self) -> None:
        self.answers["eu text 32019R0001 --as-of 20220101"] = Call(code=EXIT_UPSTREAM, error="[law] ERROR: CELLAR HTTP 503")
        words = "Under Article 2(1) of Regulation (EU) 2019/1, {}passengers shall receive EUR 250 within seven days{}."
        for marks in (("\"", "\""), ("", "")):
            found = self.one(words.format(*marks), flight="20220101")
            self.assertEqual(found.kind, "read", "not wrong, and not exact: one day is open")
            self.assertIn("LOOK FIRST: NOT READ for flight 2022-01-01: CELLAR HTTP 503", found.why)
            self.assertNotIn("not in force", str(found))
        for other in ("Article 2(9) of Regulation (EU) 2019/1 says so.", "Article 9 of Regulation (EU) 2019/1 says so.", 'Article 2(1) of Regulation (EU) 2019/1 says: "Passengers shall receive EUR 100 within nine days".'):
            found = self.one(other, flight="20220101")
            self.assertEqual((found.kind, "CELLAR HTTP 503" in found.why), ("unchecked", True), "it can have been the law of the day that was not read")
        self.answers["eu text 32019R0001 --as-of 20220101"] = Call(code=EXIT_NOT_FOUND, error="[law] ERROR: 32019R0001 did not exist yet on 20220101")
        self.assertIn("DEPENDS ON THE DATE", self.one(words.format("\"", "\""), flight="20220101").why)
        self.assertIn("in the writer's words. NOT IN FORCE on flight 2022-01-01", self.one(words.format("", ""), flight="20220101").why)
        self.answers["eu text 32019R0001"] = Call(code=EXIT_UPSTREAM, error="[law] ERROR: CELLAR HTTP 503")
        self.assertEqual(self.one(words.format("", ""), flight="20220101").kind, "unchecked")


    def test_words_that_a_corrigendum_replaced(self) -> None:
        body = f"{EU}\n### CORRIGENDUM 32019R0001R(01) (2020-02-02), replaces the wording above where it says so\nOn page 3, Article 2(1):\nfor: 'within seven days',\nread: 'within nine days'.\n"
        with contextlib.redirect_stdout(io.StringIO()):
            write_artifact(self.dir, "corrected.md", f"# Act\n\n---\n{body}", kind="law", source_url="https://www.boe.es/x", retrieved_at="2027-01-01T00:00:00Z", version_or_as_of="x", extra={"celex": "32019R0001", "jurisdiction": "eu", "official": True, "act_status": "in_force"})
        self.answers["eu text"] = Call([{"path": str(self.dir / "corrected.md")}])
        found = self.one('Under Article 2(1) of Regulation (EU) 2019/1, "Passengers shall receive EUR 250 within seven days".')
        self.assertEqual((found.kind, "A CORRIGENDUM REPLACED THESE WORDS" in found.why, "within nine days" in str(found.more)), ("wrong", True, True), found)
        self.assertEqual(self.one('Under Article 1(2) of Regulation (EU) 2019/1, "It does not apply to trams that run on a beach".').kind, "exact")


class OtherCountries(Case):
    def test_without_a_date_the_act_is_read_as_it_is_today(self) -> None:
        from fazan import applicable

        body = "## In force on 20270101 (asked)\n\n### section-9 — 9 Lamps [in force since 20200101]\n\n(1) A lamp must be lit at dusk.\n"
        with contextlib.redirect_stdout(io.StringIO()):
            write_artifact(self.dir, "uk.md", f"# Which law applied: Lamps Act, section 9\n\n---\n{body}", kind="comparison", source_url="https://www.legislation.gov.uk/x", retrieved_at="2027-01-01T00:00:00Z", version_or_as_of="applicable",
                           extra={"id": "ukpga/2015/15", "jurisdiction": "uk", "official": True, "act_status": "in_force", "article": "9", "decision": "same", "rules_found": False, "gaps": [], "events": {"asked": "20270101"}, "today": "20270101"})
        self.answers["uk applicable ukpga/2015/15"] = Call([{"path": str(self.dir / "uk.md")}])
        found = self.find("Under section 9 of the Lamps Act (ukpga/2015/15), a lamp must be lit at dusk.", {"the Lamps Act": "ukpga/2015/15"})
        self.assertEqual([f.kind for f in found], ["read"], found)
        given = [self.asked[-1][n + 1] for n, word in enumerate(self.asked[-1]) if word == "--event"]
        self.assertEqual(list(applicable.parse_events(given)), ["asked"], "`compare` takes no day named today")


class Counting(unittest.TestCase):
    def test_numbers_of_a_list_are_no_paragraphs(self) -> None:
        shape = lambda text: {n: len(lines) for n, lines in audit._paragraphs(text.split("|")).items()}  # noqa: E731
        self.assertEqual(shape("Título|1. uno|a) x|2. dos|d) y|1.º i|2.º j|3.º k|l) z|3. tres"), {"1": 2, "2": 6, "3": 1}, "ordinals under a letter")
        self.assertEqual(shape("(1) eins|(2) zwei|1. i|2. j|3. k|Satz|(3) drei"), {"1": 1, "2": 5, "3": 1}, "numbers under a German paragraph")
        self.assertEqual(shape("1. a|1. i|2. j|2. b|1. i|2. j|3. k|3. c|4. d"), {"1": 3, "2": 4, "3": 1, "4": 1}, "a list counted as the paragraphs are")
        self.assertEqual(shape("(1) eins|1. i|2. j"), {"1": 3}, "no paragraph is written in another way than the first")
        self.assertEqual(shape("1. a.|2. b:|1. i;|2. j.|3. c:|1. k;|2. l;|3. m.|4. d."), {"1": 1, "2": 3, "3": 4, "4": 1}, "a second list")
        self.assertEqual(shape("1. a|2. b|4. d|5. e"), {"1": 1, "2": 1, "4": 1, "5": 1}, "a paragraph that was taken out")
        self.assertEqual(shape("Uno. a|Dos. b|1. i|2. j|Tres. c"), {"1": 1, "2": 3, "3": 1})
        self.assertEqual(shape("1.º a|2.º b"), {"1": 1, "2": 1})

    def test_a_list_that_is_counted_as_the_paragraphs_are(self) -> None:
        def shape(text: str) -> tuple[dict[str, int], bool]:
            found = audit._paragraphs(text.split("|"))
            return {n: len(lines) for n, lines in found.items()}, found.doubt

        self.assertEqual(shape("1. a.|2. b:|1. i;|2. j;|3. k."), ({"1": 1, "2": 4}, False), "the last paragraph ends with a list: its third item is no paragraph")
        self.assertEqual(shape("1. a.|2. b:|1. i.|2. j.|3. k."), ({"1": 1, "2": 4}, True), "nothing tells whether 3 is an item")
        self.assertEqual(shape("1. a|2. b|1. i|2. j|3. c"), ({"1": 1, "2": 4}, True))
        self.assertEqual(shape("1. a.|2. b:|1. i;|2. j.|4. d."), ({"1": 1, "2": 3, "4": 1}, False), "3 was taken out")
        self.assertEqual(shape("1. a.|2. b:|1. i;|2. j.|3. k.|3. c.")[0], {"1": 1, "2": 4, "3": 1}, "the paragraph with that number comes later")

    def test_how_many_sentences_a_german_paragraph_can_have(self) -> None:
        self.assertEqual(audit._sentences(["(2) Die Frist beträgt, wenn das Verhältnis", "1. zwei Jahre bestanden hat, einen Monat, 2. fünf Jahre, zwei Monate,", "3. 20 Jahre bestanden hat, sieben Monate."]), 1)
        law = audit.Law("de/xyz", articles={"§ 5\t§ 5": [audit.Wording(["§ 5 Frist", "(1) Ein Tag.", "(2) Die Frist beträgt einen Monat. Sie endet am Abend."], "x", days=("20270101",))]})
        for number, kind in {"2": "read", "3": "wrong"}.items():
            text = f"Der Betrieb ist alt. Nach § 5 Abs. 2 Satz {number} BGB zählen die Zeiten vor dem 25. Lebensjahr nicht für die Frist. Das endet am 3. Mai."
            [item] = audit._items(text, {})[0]
            self.assertEqual((item.claim, item.after), (f"Nach § 5 Abs. 2 Satz {number} BGB zählen die Zeiten vor dem 25. Lebensjahr nicht für die Frist.", ["Das endet am 3. Mai."]))
            with mock.patch.object(audit, "_article_of", lambda *_: ("§ 5\t§ 5", "")):
                found = audit._check(item, law, DAYS)
            self.assertEqual((found.kind, "NO SENTENCE 3 in this paragraph: it has 2" in found.why), (kind, number == "3"), found)
        self.assertEqual(audit._sentences(["(3) Das gilt nach Absatz 1. Es endet am 1. Mai. „Ja.“"]), 4, "at most: a day is counted as an end")
        self.assertEqual(audit._sentences(["(1) Der Anspruch besteht für Hafen und Turm. 2 Er endet am Abend."]), 2)
        self.assertEqual(audit._sentences(["(1) Die Frist beträgt einen Monat oder 2. Der Anspruch endet."]), 2, "'oder 2.' ends the sentence when a capital follows")


class Courts(Case):
    def record(self, title: str, day: str, *said: str) -> Call:
        return Call([{"title": title, "decision_date": day}], said=[f"[law] {s}" for s in said])

    def test_a_case_that_is_not_there(self) -> None:
        self.answers["us-cases text 925 F.3d 1339"] = self.record("Kite v. Harbour", "2019-06-14", "no case begins on page 1339 of volume 925 (F.3d). The page lies inside the case that begins on page 1291")
        found = self.one("See Nobody v. Example Airlines, 925 F.3d 1339 (11th Cir. 2019).")
        self.assertEqual((found.kind, "NO CASE BEGINS THERE" in found.why, "Kite v. Harbour" in found.more[0]), ("wrong", True, True))
        self.answers["es tc text STC 999/2019"] = Call(code=EXIT_NOT_FOUND, error="[law] ERROR: no such decision")
        self.assertIn("NO SUCH DECISION FOUND", self.one("Así la STC 999/2019.").why)

    def test_another_case_under_that_number(self) -> None:
        self.answers["us-courts text 1 U.S. 2"] = self.record("Roe v. Wood", "1973-01-22")
        found = self.one("See Smith v. Jones, 1 U.S. 2 (1973).")
        self.assertEqual((found.kind, "the text calls it 'Smith v. Jones'" in found.why), ("wrong", True))
        for right in ("See Roe v. Wood, 1 U.S. 2 (1973).", "See Roe et al. v. Wood, 1 U.S. 2.", "See 1 U.S. 2 (1973)."):
            self.assertEqual(self.one(right).kind, "read", right)

    def test_a_court_that_cannot_be_asked_or_does_not_answer(self) -> None:
        self.assertEqual(self.one("Así la STS 494/2020.").kind, "unchecked")
        self.assertEqual(self.asked, [])
        self.answers["es tc"] = Call(code=EXIT_UPSTREAM, error="[law] ERROR: HTTP 503")
        found = self.one("Así la STC 1/2019.")
        self.assertEqual((found.kind, "503" in found.why), ("unchecked", True), "a site that is down says nothing on whether a judgment exists")


    def saved(self, body: str, title: str = "") -> Call:
        with contextlib.redirect_stdout(io.StringIO()):
            write_artifact(self.dir, "judgment.md", f"# A judgment\n\n---\n{body}", kind="judgment", source_url="https://example.org/x", retrieved_at="2027-01-01T00:00:00Z", version_or_as_of="2030-01-01")
        return Call([{"path": str(self.dir / "judgment.md"), "title": title, "version_or_as_of": "2030-01-01"}])

    def decided(self, body: str, text: str = "Así la STC 12/2030.", source: str = "es tc text STC 12/2030") -> str:
        self.answers[source] = self.saved(body, "SENTENCIA 12/2030")
        return next((m for m in self.one(text).more if m.startswith("It decided: ")), "")

    def luxembourg(self, body: str) -> str:
        return self.decided(body, "So the Court in C-12/30.", "eu text 62030CJ0012")

    def strasbourg(self, body: str) -> str:
        self.answers["hudoc search appno:\"1234/30\""] = Call([{"itemid": "001-1", "docname": "CASE OF FARO v. SPAIN", "kpdate": "2030-01-01T00:00:00", "ecli": "ECLI:CE:ECHR:JUD"}])
        return self.decided(body, "So the Court in Faro v. Spain (application no. 1234/30).", "hudoc text 001-1")

    def test_what_the_court_decided_stands_beside_the_claim(self) -> None:
        body = "En la cuestión de inconstitucionalidad núm. 1-2029, sobre la ley de faros.\n\n## Fundamentos\n\nNada.\n\n## Fallo\n\nEn atención a todo lo expuesto, el Tribunal Constitucional ha decidido estimar la cuestión y declarar nulo el artículo 7.\n\nPublíquese esta sentencia.\n\n## Votos particulares\n\n1. Voto de una magistrada, que no lo anularía.\n"
        self.assertEqual(self.decided(body), "It decided: estimar la cuestión y declarar nulo el artículo 7.")
        self.assertIn("did the court decide what the text says", self.one("Así la STC 12/2030.").why)
        long = body.replace("estimar la cuestión y declarar", f"estimar en parte el recurso contra los artículos {', '.join(map(str, range(100, 220)))}, y en su virtud:\n\n1º Declarar")
        self.assertRegex(self.decided(long), r"^It decided: estimar en parte .{100,200} \[\.\.\.\] .{20,110} y en su virtud: 1º Declarar nulo el artículo 7\.$")
        self.assertEqual(self.decided("En la cuestión, nada se dice del fallo.\n"), "", "no ruling found is not made up")

    def test_the_ruling_of_luxembourg_without_its_preface(self) -> None:
        long = "Article 6 of Directive 2031/7/EU of the European Parliament and of the Council of 16 February 2031 on lighthouses, as amended by Directive 2032/8/EU,"
        for opens, verb in {"On those grounds, the Court (Third Chamber) hereby rules:": "must be interpreted as", "En virtud de todo lo expuesto, el Tribunal de Justicia declara:": "debe interpretarse en"}.items():
            said = self.luxembourg(f"(Reference for a preliminary ruling – Lighthouses)\n\nOn those grounds the applicant asked for more.\n\n27.\n\nWords.\n\n{opens}\n1.\n{long} {verb} precluding such a fee.\n[Signatures]\n* Language of the case: Spanish.\n")
            self.assertRegex(said, rf"^It decided: Article 6 of Directive 2031/7/EU?.* \[\.\.\.\] {verb} precluding such a fee\.$")

    def test_each_way_in_which_luxembourg_begins_its_ruling(self) -> None:
        for opens in ("On those grounds, the Court (Grand Chamber) hereby:\n1.", "On those grounds,\nTHE GENERAL COURT (Ninth Chamber)\nhereby:\n1.", "On those grounds, THE COURT (Sixth Chamber), in answer to the questions of the court of Faro, hereby rules:", "En virtud de todo lo expuesto,\nEL TRIBUNAL GENERAL (Sala Novena)\ndecide:\n1)",
                      "On those grounds,\nthe Court (Grand Chamber)\nhereby\n1.", "Par ces motifs, la Cour (troisième chambre) dit pour droit :", "Aus diesen Gründen hat der Gerichtshof (Dritte Kammer) beschlossen:", "Aus diesen Gründen hat der Gerichtshof (Dritte Kammer) für Recht erkannt:"):
            self.assertEqual(self.luxembourg(f"Words.\n\n{opens}\nThe appeal is dismissed.\n"), "It decided: The appeal is dismissed.", opens)
        for other in ("On those grounds, the applicant submits that the national rules are contrary to EU law and claims: the Court should annul the decision.", "En virtud de todo lo expuesto, la demandante solicita que el Tribunal declare: la nulidad."):
            self.assertEqual(self.luxembourg(f"Words.\n\n{other}\n\nThe action is inadmissible.\n"), "", other)

    def test_only_what_the_court_itself_rules_is_its_ruling(self) -> None:
        for source in (self.decided, self.luxembourg, self.strasbourg):
            for other in ("The applicant asks the Court to annul it:\n\nOn those grounds the applicant claims that the Court should:\n\nannul the act.", "As we said in another case, the court ruled:\n\nthe fee is unlawful.",
                          "DISSENTING OPINION OF JUDGE WOOD\n\nFor these reasons, I would hold that there was a violation.", "## Votos particulares\n\nPor todo lo expuesto, a mi juicio el Tribunal debió declarar:\n\nnulo el artículo."):
                self.assertEqual(source(f"Words.\n\n{other}\n"), "", "no ruling found is not made up")
        ruling = "FOR THESE REASONS, THE COURT, UNANIMOUSLY,\n\nHolds that there has been no violation of Article 8.\n\n"
        dissent = "JOINT DISSENTING OPINION OF JUDGES WOOD AND STONE\n\nThe majority is wrong.\n\nFOR THESE REASONS, THE COURT\n\nshould have held that there was a violation.\n"
        for after in (f"Done in English.\n\n{dissent}", dissent):
            self.assertEqual(self.strasbourg(f"Words.\n\n{ruling}{after}"), "It decided: Holds that there has been no violation of Article 8.")
        self.assertEqual(self.strasbourg("Words.\n\nFor these reasons, the Court, unanimously,\n\nDeclares the application inadmissible.\n"), "It decided: Declares the application inadmissible.")
        self.assertEqual(self.strasbourg("Words.\n\nFOR THESE REASONS, THE COURT holds that there has been a violation.\n"), "It decided: holds that there has been a violation.", "a ruling in one line")
        self.assertEqual(self.luxembourg("Words.\n\nOn those grounds, the Court (Third Chamber) hereby rules: Article 6 precludes such a fee.\n"), "It decided: Article 6 precludes such a fee.")

    def test_words_of_a_judgment_are_looked_for_in_the_judgment(self) -> None:
        law = "El artículo 9 LAU fija el plazo. "
        body = "El farero puede pedir la fianza en cualquier momento, porque la ley no fija plazo.\n\n## Fallo\n\nEstimar el recurso.\n"
        for words, said in {"puede pedir la fianza en cualquier momento": "the words quoted stand in it", "debe pedir la fianza antes de un año": "LOOK FIRST: THESE WORDS ARE NOT in the text of this judgment"}.items():
            self.answers["es tc text STC 12/2030"] = self.saved(body, "SENTENCIA 12/2030")
            found = self.find(f"{law}La STC 12/2030 dijo que el farero «{words}».")
            self.assertEqual([(f.kind, said in f.why) for f in found], [("read", False), ("read", True)], found)

    def test_a_judgment_quoted_in_translation_is_not_called_wrong(self) -> None:
        self.answers["eu text 62030CJ0012"] = self.saved("The Court finds that the keeper of the lamp has a right to be paid for each night on which the lamp was lit, and that no law of a Member State can take this right from that person.\n" * 3)
        found = self.find("El Tribunal de Justicia (C-12/30) dijo que «el farero tiene derecho a cobrar cada noche en la que la lámpara estuvo encendida, y ninguna ley se lo quita».")
        self.assertEqual([(f.kind, "QUOTED IN ANOTHER LANGUAGE" in f.why, "LOOK FIRST" in f.why) for f in found], [("read", True, False)], found)

    def test_a_case_of_strasbourg_is_found_by_its_name_and_its_day(self) -> None:
        row = lambda item, name, day, kind="JUD": {"itemid": item, "docname": name, "kpdate": f"{day}T00:00:00", "ecli": f"ECLI:CE:ECHR:{kind}", "importance": "1"}  # noqa: E731
        self.answers["hudoc search Faro v. Spain"] = Call([row("002-1", "Faro v. Spain [GC]", "2029-10-17"), row("001-9", "CASE OF GEGA v. ALBANIA", "2030-01-01"), row("001-3", "FARO v. SPAIN", "2028-01-01", "DEC"), row("001-2", "CASE OF FÁRO AND OTHERS v. SPAIN", "2028-01-09"), row("001-1", "CASE OF FÁRO AND OTHERS v. SPAIN", "2029-10-17")])
        self.answers["hudoc text"] = self.saved("CASE OF FÁRO\n\nFOR THESE REASONS, THE COURT\n\nHolds, by ten votes to seven, that there has been no violation of Article 8 of the Convention.\n\nDone in English.\n")
        text = "En la sentencia de {} de 2029, Faro y otros contra España, el Tribunal Europeo de Derechos Humanos vio una vulneración."
        found = self.one(text.format("17 de octubre"))
        self.assertEqual(self.asked[-1], ["hudoc", "text", "001-1"], "the judgment of that day, and no summary of it")
        self.assertIn("It decided: Holds, by ten votes to seven, that there has been no violation of Article 8 of the Convention.", found.more)
        self.assertIn("There: CASE OF FÁRO AND OTHERS v. SPAIN, 2029-10-17", found.more)
        self.one(text.format("9 de enero").replace("2029", "2028"))
        self.assertEqual(self.asked[-1], ["hudoc", "text", "001-2"])
        self.one("El Tribunal Europeo de Derechos Humanos lo dijo en Faro contra España.")
        self.assertIn(self.asked[-1][2], ("001-1", "001-2"), "a judgment before a decision")
        for none in (Call(code=EXIT_NOT_FOUND, error="[law] ERROR: no match"), Call([row("001-9", "CASE OF GEGA v. ALBANIA", "2029-10-17")])):
            self.answers["hudoc search Faro v. Spain"] = none
            found = self.one(text.format("17 de octubre"))
            self.assertEqual((found.kind, "finds no case of this name" in found.why), ("unchecked", True), "a name that is not found can be written in another way")


    def test_a_case_of_another_state_or_another_applicant_is_not_it(self) -> None:
        row = lambda item, name, day="2029-10-17": {"itemid": item, "docname": name, "kpdate": f"{day}T00:00:00", "ecli": "ECLI:CE:ECHR:JUD"}  # noqa: E731
        self.answers["hudoc text"] = self.saved("CASE OF X\n\nWords.\n")

        def asked(text: str, *rows: dict[str, str]) -> str:
            self.answers["hudoc search"] = Call(list(rows))
            return self.asked[-1][2] if self.one(f"{text} So the ECtHR.").kind == "read" else ""

        self.assertEqual(asked("In Faro v. Germany, no.", row("001-1", "CASE OF FARO v. SWITZERLAND")), "")
        self.assertEqual(asked("In Faro v. Germany, no.", row("001-1", "CASE OF FARO v. SWITZERLAND"), row("001-2", "CASE OF FARO v. GERMANY")), "001-2")
        self.assertEqual(asked("In X v. France, no.", row("001-1", "CASE OF FARO v. FRANCE")), "", "a letter is a name too")
        self.assertEqual(asked("In X v. France, no.", row("001-1", "CASE OF X v. FRANCE")), "001-1")
        self.assertEqual(asked("In X v. France, no.", {**row("001-1", "CASE OF X v. FRANCE"), "appno": "1/29"}, {**row("001-2", "CASE OF X v. FRANCE", "2028-01-01"), "appno": "2/28"}), "", "which of the two is meant?")
        self.assertEqual(asked("In X v. France (1 January 2028), no.", {**row("001-1", "CASE OF X v. FRANCE"), "appno": "1/29"}, {**row("001-2", "CASE OF X v. FRANCE", "2028-01-01"), "appno": "2/28"}), "001-2")
        self.assertEqual(asked("In M.S.S. v. Belgium, no.", row("001-1", "CASE OF M.S. v. BELGIUM"), row("001-2", "CASE OF M.S.S. v. BELGIUM AND GREECE")), "001-2")
        self.assertEqual(asked("In Faro v. Turkey, no.", row("001-1", "AFFAIRE FARO c. TÜRKİYE")), "001-1")
        for text in ("En la STEDH A, B y C contra Irlanda, no.", "In A., B. and C. v. Ireland, no.", "Affaire A, B et C contre Irlande, non."):
            self.assertEqual(asked(text, row("001-1", "CASE OF A v. IRELAND"), row("001-2", "CASE OF A, B AND C v. IRELAND")), "001-2", text)
        self.assertEqual(asked("In Y and Z v. Germany, no.", row("001-1", "CASE OF Z v. GERMANY"), row("001-2", "CASE OF Y AND Z v. GERMANY")), "001-2")
        two = row("001-1", "CASE OF FARO v. SPAIN", "2028-01-09"), row("001-2", "CASE OF FARO v. SPAIN")
        for day in ("17/10/2029", "17 October 2029", "October 17, 2029", "17.10.2029"):
            self.assertEqual(asked(f"In Faro v. Spain ({day}), no.", *two), "001-2", day)


class Elsewhere(Case):
    """What takes something back from the rule and stands at another place of the act."""

    LAW = """
### a53 — Artículo 53 [vigente desde 20000101; norma BOE-A-1999-3]
Artículo 53. Despido del farero.
1. El despido exige un preaviso de quince días.
2. El farero cobra una indemnización.
3. No obstante, la falta de preaviso no determinará la improcedencia del despido del farero, sin perjuicio de los salarios.
4. Salvo pacto, la indemnización se cobra en mano.

### a60 — Artículo 60 [vigente desde 20000101; norma BOE-A-1999-3]
Artículo 60. Pactos.
Las partes podrán convenir que no se apliquen los artículos 12, 53 y 61 en los faros privados.
Sin perjuicio del artículo 53, el farero lleva gorra.
No se aplicará el artículo 53 de la Ley 7/1990, de Puertos.

### a61 — Artículo 61 [vigente desde 20000101; norma BOE-A-1999-3]
Artículo 61. Otros.
No se aplicará a los buques el artículo 530.
"""

    def more(self, text: str) -> list[str]:
        with contextlib.redirect_stdout(io.StringIO()):
            write_artifact(self.dir, "faro.md", f"# Ley de Faros\n\n---\n{self.LAW}", kind="law", source_url="https://www.boe.es/x", retrieved_at="2027-01-01T00:00:00Z", version_or_as_of="x", extra={"id": "BOE-A-1999-3", "jurisdiction": "es", "official": True, "act_status": "in_force"})
        self.answers["boe text"] = Call([{"path": str(self.dir / "faro.md")}])
        return [m for m in self.one(text).more if m.startswith("Elsewhere") or "names this one" in m]

    def test_the_exception_in_another_paragraph_and_in_another_article(self) -> None:
        said = self.more("El artículo 53.1 LAU dice: «El despido exige un preaviso de quince días». Falta el preaviso, y el despido del farero es improcedente.")
        self.assertEqual(said, [
            'Elsewhere in this article: "No obstante, la falta de preaviso no determinará la improcedencia del despido del farero, sin perjuicio de los salarios."',
            'Artículo 60 names this one: "Las partes podrán convenir que no se apliquen los artículos 12, 53 y 61 en los faros privados."',
        ])

    def test_what_is_shown_already_and_what_is_about_something_else_stays_out(self) -> None:
        said = self.more("El despido del farero sin preaviso es nulo (artículo 53 LAU).")
        self.assertEqual([m.partition(":")[0] for m in said], ["Artículo 60 names this one"], "the whole article was printed")
        said = self.more("El artículo 53.2 LAU dice: «El farero cobra una indemnización».")
        self.assertEqual([m.partition(":")[0] for m in said], ["Artículo 60 names this one"], "two words in common are not enough for an ordinary exception")
        self.assertEqual(self.more("El artículo 61 LAU excluye los buques."), ['Artículo 60 names this one: "Las partes podrán convenir que no se apliquen los artículos 12, 53 y 61 en los faros privados."'])


    def test_an_article_is_not_the_one_with_bis(self) -> None:
        cite = lambda text: audit._named_in(cited.laws(text)[0], "x")  # noqa: E731
        plain, bis = cite("El artículo 27 LAU."), cite("El artículo 27 bis LAU.")
        for text, which in {"el artículo 27 no": (True, False), "el artículo 27 bis no": (False, True), "los artículos 12, 27 y 30": (True, False), "los artículos 12, 27 bis y 30": (False, True), "el artículo 27a": (False, False), "§§ 27 bis 30": (True, False), "el artículo 127": (False, False)}.items():
            self.assertEqual((bool(plain.search(text)), bool(bis.search(text))), which, text)

    def test_the_first_paragraph_of_an_article_without_a_title(self) -> None:
        law = audit.Law("32019R0001", whole=True, articles={"2\tArticle 2": [audit.Wording(["1. The passengers of a tram do not receive compensation when snow caused the delay.", "2. Passengers of a tram receive compensation."], "x", days=("20270101",))]})
        [item] = audit._items("Under Article 2(2) of Regulation (EU) 2019/1, \"Passengers of a tram receive compensation\", also when snow caused the delay.", {})[0]
        found = audit._limits(item, law, audit.Finding("exact", "", "", ""), DAYS)
        law.articles["3\tArticle 3"] = [audit.Wording([], "x", days=("20270101",))]  # a heading and no words
        self.assertEqual(audit._limits(item, law, audit.Finding("exact", "", "", ""), DAYS), found)
        self.assertEqual(found.more, ['Elsewhere in this article: "The passengers of a tram do not receive compensation when snow caused the delay."'])


class Command(Case):
    def test_the_notes_of_a_word_file_are_read(self) -> None:
        letter = self.dir / "brief.docx"
        letter.write_bytes(docx(("Body", "La fianza es de un mes."), feet=(("El artículo 99 LAU lo dice.",),), ends=(("El artículo 98 LAU también.",),)))
        code, out = self.call(str(letter))
        self.assertEqual((code, out.count("NO SUCH ARTICLE")), (EXIT_BLOCKED, 2), out)

    def call(self, *words: str, **more: object) -> tuple[int, str]:
        out = io.StringIO()
        a = kit.argparse.Namespace(**{"what": list(words), "act": None, "folder": str(self.dir), "json": False, **more})
        with mock.patch.object(law, "run", self.run_law), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), self.assertRaises(SystemExit) as stop:
            kit.cmd_audit(a)
        return stop.exception.code, out.getvalue()

    def test_faults_come_first_and_everything_is_counted(self) -> None:
        letter = self.dir / "letter.md"
        letter.write_text("1. La fianza es de una mensualidad (artículo 10 LAU).\n\n2. El artículo 99 LAU lo permite.\n\n3. Así la STS 494/2020.\n\n4. El artículo 10 LAU dice: «La fianza será de una mensualidad de renta, salvo pacto de las partes sobre garantías adicionales».\n\n5. Véase la Ley 29/1994, de Arrendamientos Urbanos.\n\n6. Dura siete años (artículo 9.1 LAU).\n", encoding="utf-8")
        code, out = self.call(str(letter), "signed=2019-02-10")
        self.assertEqual(code, EXIT_BLOCKED)
        self.assertIn("5 citations of law and judgments found: 1 wrong, 2 for you to compare, 1 not checked, 1 exact. Read on signed 2019-02-10, today", out)
        places = [out.index(f"point {n}, line") for n in (2, 3, 6, 1, 4)]
        self.assertEqual(places, sorted(places))
        self.assertEqual({f["kind"] for f in json.loads(self.call(str(letter), json=True)[1])}, {"wrong", "read", "unchecked", "exact", "named"})

    def test_no_fault_is_no_proof(self) -> None:
        letter = self.dir / "letter.txt"
        letter.write_text("La fianza es de una mensualidad (artículo 10 LAU).", encoding="utf-8")
        code, out = self.call(str(letter))
        self.assertEqual(code, EXIT_OK)
        self.assertIn("No date of the case was given", out)
        self.assertIn("what the text leaves out, was not checked", out)

    def test_a_wrong_call_says_what_is_missing(self) -> None:
        self.assertEqual(self.call("nowhere.md")[0], EXIT_USAGE)
        letter = self.dir / "letter.txt"
        letter.write_text("x", encoding="utf-8")
        self.assertEqual(self.call(str(letter), "signed=2019-02-31")[0], EXIT_USAGE)
        self.assertEqual(self.call(str(letter), act=["the Act=nonsense"])[0], EXIT_USAGE)


if __name__ == "__main__":
    unittest.main()
