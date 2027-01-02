"""`fazan audit`: the citations of a letter compared with the law. Invented laws and letters; no site is asked."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from fazan import audit, kit, law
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
        self.assertIn("from 1995-01-01 to 2013-06-06", old.why)

    def test_a_day_that_the_letter_names_is_enough_to_ask(self) -> None:
        text = "Firmé el contrato el 10 de febrero de 2019.\n\nSegún el artículo 9.1 LAU, «Si esta fuera inferior a cinco años, se prorrogará»."
        found = self.one(text)
        self.assertEqual(found.kind, "read")
        self.assertIn("NEWER THAN A DAY IN THE TEXT, which speaks of 2019-02-10", found.why)
        self.assertIn("inferior a tres años", found.more[-1])
        self.assertEqual(self.one(text.replace("2019", "2020")).kind, "exact")
        same = self.one(text.replace("9.1", "10").replace("Si esta fuera inferior a cinco años, se prorrogará", "La fianza será de una mensualidad de renta"))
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

    def test_the_next_sentence_can_hold_the_mistake(self) -> None:
        found = self.one("El artículo 9.1 LAU fija la duración del contrato. Si esta fuera inferior, la duración se prorrogará siete años. La inquilina pagó 300 euros.\n\nEl piso tiene 40 años.")
        self.assertIn("'siete años' is not in this passage", found.why)
        self.assertNotIn("300", str(found), "a sentence about the facts is not compared with the law")
        self.assertNotIn("40 años", str(found))
        two = self.find("El artículo 9.1 LAU fija la duración. El aviso de treinta días de antelación está en el artículo 11 LAU.", left="20190501")
        self.assertNotIn("aviso", two[0].more[0], "the sentence of the next citation belongs to that one")

    def test_an_exact_quotation_comes_with_the_law_around_it(self) -> None:
        found = self.one("El artículo 10 LAU dice: «La fianza será de una mensualidad de renta», sin excepción.")
        self.assertEqual(found.kind, "exact")
        self.assertIn("salvo pacto de las partes sobre garantías", found.more[0])
        self.assertEqual(self.one("El artículo 9.2 LAU dice: «El plazo comienza el día de la entrega».").more, [])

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
        self.assertIn("--act", self.one("Article 10 says so.").why)
        self.answers["boe text"] = Call(code=EXIT_UPSTREAM, error="[law] ERROR: the site did not answer")
        found = self.one("El artículo 10 LAU lo dice.")
        self.assertEqual((found.kind, "the site did not answer" in found.why), ("unchecked", True))

    def test_an_act_is_asked_once_for_all_its_articles(self) -> None:
        self.find("El artículo 9 LAU. El artículo 10 LAU. El artículo 11 LAU.")
        self.assertEqual([a for a in self.asked if a[1] == "text"], [["boe", "text", "BOE-A-1994-26003", "--all-versions"]])


class Union(Case):
    def test_an_eu_act_in_the_language_of_the_letter(self) -> None:
        found = self.find('Under Article 2(1) of Regulation (EU) 2019/1, "Passengers shall receive EUR 250 within seven days". Under Article 2(1) of Regulation (EU) 2019/1 passengers get EUR 600. Article 9 of Regulation (EU) 2019/1 is the basis of this.')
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


class Command(Case):
    def call(self, *words: str, **more: object) -> tuple[int, str]:
        out = io.StringIO()
        a = kit.argparse.Namespace(**{"what": list(words), "act": None, "folder": str(self.dir), "json": False, **more})
        with mock.patch.object(law, "run", self.run_law), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), self.assertRaises(SystemExit) as stop:
            kit.cmd_audit(a)
        return stop.exception.code, out.getvalue()

    def test_faults_come_first_and_everything_is_counted(self) -> None:
        letter = self.dir / "letter.md"
        letter.write_text("1. La fianza es de una mensualidad (artículo 10 LAU).\n\n2. El artículo 99 LAU lo permite.\n\n3. Así la STS 494/2020.\n\n4. El artículo 10 LAU dice: «La fianza será de una mensualidad de renta».\n\n5. Véase la Ley 29/1994, de Arrendamientos Urbanos.\n\n6. Dura siete años (artículo 9.1 LAU).\n", encoding="utf-8")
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
