"""`fazan quotes`: quotations compared with the saved texts, without a case."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from fazan import kit, quoted
from fazan._http import EXIT_BLOCKED, EXIT_NOT_FOUND, EXIT_OK, write_artifact

LAW = """
## In force on 20251202 (order)

### a29 — Artículo 29 [new wording from 20260701; vigente desde 20090101; norma BOE-A-2009-1]

La persona interesada puede recurrir en el plazo de un mes desde la notificación.

## In force on 20260811 (reply)

### a29 — Artículo 29 [vigente desde 20260701; norma BOE-A-2026-9]

La persona interesada puede recurrir en el plazo de dos meses desde la notificación.

## Transitional and application rules

## BOE-A-2026-9: Ley de ejemplo

### dt — Disposición transitoria única [vigente desde 20260701; norma BOE-A-2026-9]

Las notificaciones anteriores a esta ley se rigen por el plazo que regía ese día.
"""


class Quoted(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        with contextlib.redirect_stdout(io.StringIO()):
            write_artifact(
                self.dir / "sources", "law.md", "# Ley de ejemplo\n\n---\n" + LAW, kind="comparison", source_url="https://www.boe.es/x", retrieved_at="2027-01-01T00:00:00Z", version_or_as_of="applicable",
                extra={"id": "BOE-A-2009-1", "jurisdiction": "es", "official": True, "act_status": "in_force", "article": "29", "decision": "choose", "rules_found": True, "gaps": [], "events": {"order": "20251202", "reply": "20260811"}, "today": "20270101"},
            )

    def ask(self, *given: str) -> tuple[int, str]:
        out = io.StringIO()
        with self.assertRaises(SystemExit) as stop, contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            kit.cmd_quotes(kit.argparse.Namespace(what=list(given), sources=str(self.dir / "sources")))
        return stop.exception.code, out.getvalue()

    def test_a_right_quotation_comes_with_its_place_and_dates(self) -> None:
        code, out = self.ask("puede recurrir en el plazo de un mes desde la notificación")
        self.assertEqual(code, EXIT_OK, out)
        self.assertIn("BOE-A-2009-1, Artículo 29 [a newer wording starts on 2026-07-01; in force since 2009-01-01", out)
        self.assertIn("compared for order 2025-12-02", out, "right words of the wrong day have to be seen")
        line = int(out.split("law.md line ")[1].split()[0])
        self.assertIn("un mes", (self.dir / "sources/law.md").read_text(encoding="utf-8").splitlines()[line - 1])

    def test_one_changed_word_is_named(self) -> None:
        code, out = self.ask("puede recurrir en el plazo de tres meses desde la notificación")
        self.assertEqual(code, EXIT_BLOCKED)
        self.assertIn("NOT FOUND", out)
        self.assertIn("'tres' is 'dos' there", out)
        self.assertIn("compared for reply 2026-08-11", out, "the nearest wording, and its day")

    def test_a_word_that_differs_at_the_end_is_named_too(self) -> None:
        _, out = self.ask("Las notificaciones anteriores a esta ley se rigen por el plazo que regía ese mes")
        self.assertIn("'mes' is 'día.' there", out)

    def test_words_of_no_law_are_not_forced_on_one(self) -> None:
        code, out = self.ask("El arrendador devolverá la fianza en treinta días naturales")
        self.assertEqual(code, EXIT_BLOCKED)
        self.assertIn("no saved text has words like these", out)
        self.assertNotIn("nearest", out)

    def test_two_sentences_joined_are_not_one_quotation(self) -> None:
        code, _ = self.ask("puede recurrir en el plazo de un mes desde la notificación. Las notificaciones anteriores a esta ley")
        self.assertEqual(code, EXIT_BLOCKED)

    def test_drafts_and_answers_in_json(self) -> None:
        draft = self.dir / "draft.md"
        draft.write_text("The law said «puede recurrir en el plazo de un mes desde la notificación» and later “en el plazo de cinco meses desde la notificación”.", encoding="utf-8")
        code, out = self.ask(str(draft))
        self.assertEqual(code, EXIT_BLOCKED)
        self.assertIn("1 of 2 stand word for word", out)
        answers = self.dir / "answers.json"
        answers.write_text(json.dumps([{"q": 1, "rule_quote": "puede recurrir en el plazo de dos meses desde la notificación", "answer": "These are my own words and no quotation at all."}]), encoding="utf-8")
        code, out = self.ask(str(answers))
        self.assertEqual(code, EXIT_OK, out)
        self.assertIn("1 of 1", out)

    def test_a_file_changed_by_hand_is_no_evidence(self) -> None:
        file = self.dir / "sources/law.md"
        file.write_text(file.read_text(encoding="utf-8").replace("un mes", "nueve meses"), encoding="utf-8")
        code, out = self.ask("puede recurrir en el plazo de nueve meses desde la notificación")
        self.assertEqual(code, EXIT_BLOCKED)
        self.assertIn("NOT READ law.md", out)

    def test_nothing_saved_and_nothing_quoted(self) -> None:
        with self.assertRaises(SystemExit) as stop, contextlib.redirect_stderr(io.StringIO()):
            kit.cmd_quotes(kit.argparse.Namespace(what=["x"], sources=str(self.dir / "none")))
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)
        draft = self.dir / "draft.md"
        draft.write_text("No quotation here.", encoding="utf-8")
        self.assertEqual(self.ask(str(draft))[0], EXIT_BLOCKED)

    def test_an_accent_does_not_make_another_passage_the_nearest(self) -> None:
        code, out = self.ask("La persona interesada puede recurrír en el plázo de un mes desde la notificacion")
        self.assertEqual(code, EXIT_BLOCKED)
        self.assertIn("law.md line", out)
        self.assertIn("de un mes desde la notificación.", out.partition("there: ")[2])

    def test_quotations_inside_the_texts_of_a_json_file(self) -> None:
        self.assertEqual(quoted.in_text('[{"paragraph": 1, "right": "The law says «un plazo de un mes desde la notificación», no more."}]'), ["un plazo de un mes desde la notificación"])

    def test_only_named_fields_of_json_are_quotations(self) -> None:
        self.assertEqual(quoted.in_text('[{"sentence": "a", "fields": {"years": "b"}, "quotes": ["c", {"text": "d"}]}]'), ["a", "c", "d"])


if __name__ == "__main__":
    unittest.main()
