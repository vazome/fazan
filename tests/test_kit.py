"""`fazan`: the case folder, and that its commands say what the tools below them found."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from fazan import kit
from fazan._http import EXIT_BLOCKED, EXIT_NOT_FOUND, EXIT_OK, EXIT_USAGE, Call
from fazan.applicable import gap_id
from fazan.passages import BOE_NOTE, RULES, SECTION, edition

NAME = "BOE-A-2009-1_applicable_ab.md"
RULE = "Las solicitudes presentadas antes de esa fecha se regirán por la ley anterior."


class Changes(unittest.TestCase):
    def test_other_quotation_marks_and_dashes_are_no_change(self) -> None:
        same = 'the "harbour fee" means the fee for each boat of the owner\'s fleet, 10-12 metres long, ' * 3
        now = same.replace('"harbour fee"', "“harbour fee”").replace("'", "’").replace("-", "–")
        self.assertEqual(kit._changes(f"{same}\nIt is 4 euros.", "start", f"{now}\nIt is 5 euros."), "[1 line as on start]\nIt is 5 euros.")


class Kit(unittest.TestCase):
    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.case = Path(held.name) / "my-case"

    def run_kit(self, *args: object) -> tuple[int, str, str]:
        out, err, code = io.StringIO(), io.StringIO(), EXIT_OK
        with mock.patch("sys.argv", ["fazan", *map(str, args)]), mock.patch("sys.stdin", io.StringIO()), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                kit.main()
            except SystemExit as exc:
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def store(self, decision: str = "choose") -> dict[str, object]:
        """What `fazan law boe applicable` leaves behind."""
        gap = "2 court ruling(s) or challenge(s) that BOE attaches to no provision (list 1): say what remains open"
        name = gap_id(gap)
        body = "\n".join([
            "# Which law applied: Ley 1/2009, de prueba, 29", "", f"- **GAP {name}:** {gap}", "", "---", "",
            f"{SECTION}20251202 (order)", "", "### a29 — Artículo 29 [vigente desde 20100301; norma BOE-A-2009-1]", "Artículo 29. El plazo será de un mes.", "",
            f"{SECTION}20260811 (reply)", f"{SECTION}20261224 (today)", "", "### a29 — Artículo 29 [vigente desde 20260802; norma BOE-A-2026-1]", "Artículo 29. El plazo será de dos meses.", "",
            RULES, "", "## BOE-A-2026-1: Ley 1/2026", "", "### dtprimera — Disposición transitoria primera [vigente desde 20260802; norma BOE-A-2026-1]", RULE, "",
            "## Court rulings and pending challenges", "", f"### 2 that BOE attaches to no provision ({name})", "", f"{BOE_NOTE}BOE-A-2020-1 on BOE-A-2009-1: Cuestión 1/2020", "",
        ])
        (self.case / "sources").mkdir(parents=True, exist_ok=True)
        (self.case / "sources" / NAME).write_text(body, encoding="utf-8")
        record: dict[str, object] = {
            "path": f"sources/{NAME}", "kind": "comparison", "id": "BOE-A-2009-1", "article": "29", "today": "20261224", "edition": edition("es"), "events": {"order": "20251202", "reply": "20260811"},
            "act_status": {"order": "in_force", "reply": "in_force", "today": "in_force"}, "decision": decision, "notes": [], "rules_found": 1, "changing_acts": [{"id": "BOE-A-2026-1", "rules": 1}], "gaps": [gap],
        }
        return record

    def test_the_marks_of_a_heading_in_plain_words(self) -> None:
        plain = kit._heading_marks("### a5 — Artículo 5 [BOE note: corrección publicada en el BOE núm. 100; publicada 20200101; vigente desde 20200201]")
        self.assertEqual(plain, " [BOE note: corrección publicada en el BOE núm. 100; published 2020-01-01; in force since 2020-02-01]")

    def test_a_recheck_sees_new_dates(self) -> None:
        self.run_kit("new", self.case, "filed=2025-01-01")
        (self.case / "answer.md").write_text("x")
        (self.case / "answer.check.json").write_text(json.dumps({"events": {"filed": "20010101"}, "general": False}))
        code, _, err = self.run_kit("recheck", self.case / "answer.md")
        self.assertEqual(code, EXIT_BLOCKED)
        self.assertIn("dates in case.toml changed", err)

    def test_a_case_remembers_its_dates_and_does_not_overwrite_them(self) -> None:
        self.assertEqual(self.run_kit("new", self.case, "order=2025-12-02", "reply=2026-08-11")[0], EXIT_OK)
        self.assertEqual(kit.read_case(self.case), ({"order": "20251202", "reply": "20260811"}, False))
        before = (self.case / "case.toml").read_text()
        self.assertEqual(self.run_kit("new", self.case, "reply=2020-01-01")[0], EXIT_USAGE)
        self.assertEqual((self.case / "case.toml").read_text(), before)

    def test_dates_are_asked_for_and_never_guessed(self) -> None:
        with mock.patch("fazan.kit._ask_dates", return_value=["first-visit=2026-02-25"]), mock.patch("fazan.kit.sys.stdin.isatty", return_value=True), contextlib.redirect_stdout(io.StringIO()):
            kit.cmd_new(mock.Mock(folder=str(self.case), dates=[], general=False))
        self.assertEqual(kit.read_case(self.case)[0], {"first-visit": "20260225"})
        other = self.case.with_name("other")
        for dates in ([], ["reply=2026-13-45"], ["reply"], ["today=2026-01-01"]):
            code, _, err = self.run_kit("new", other, *dates)
            self.assertEqual((code, other.exists()), (EXIT_USAGE, False), (dates, err))

    def test_messages_name_what_was_typed_and_a_command_that_works(self) -> None:
        err = self.run_kit("new", self.case, "today=2026-01-01")[2]
        self.assertIn("leave out 'today=2026-01-01'", err)
        self.assertNotIn("--event", err)
        self.run_kit("new", self.case, "--general")
        code, _, err = self.run_kit("compare", "--case", self.case, "32022R2065", "79")
        self.assertEqual(code, EXIT_USAGE)
        self.assertRegex(err, r"--as-of \d{4}-\d\d-\d\d`")

    def test_spain_can_be_named_in_a_search(self) -> None:
        for name in ("es", "Spain", "España"):
            with mock.patch("fazan.law.run", return_value=Call([{"id": "BOE-A-2009-1", "titulo": "Ley de prueba"}])) as ran:
                code, out, err = self.run_kit("search", "--in", name, "prueba")
            self.assertEqual((code, ran.call_args.args[0][0]), (EXIT_OK, "boe"), err)
            self.assertIn("BOE-A-2009-1", out)

    def test_every_name_of_a_day_is_shown_once(self) -> None:
        self.run_kit("new", self.case, "order=2025-12-02", "reply=2026-08-11", "pending=2026-12-24")
        record = self.store()
        record["events"] = {"order": "20251202", "reply": "20260811", "pending": "20261224"}
        file = self.case / "sources" / NAME
        file.write_text(file.read_text().replace(f"{SECTION}20261224 (today)", f"{SECTION}20261224 (pending)\n{SECTION}20261224 (today)"))
        text = kit.describe(self.case, record, set())
        self.assertIn("--- reply 2026-08-11, pending 2026-12-24, today 2026-12-24 [", text)
        self.assertIn("#reply)  or #pending #today", text)

    def test_a_case_file_that_says_nothing_is_not_a_general_question(self) -> None:
        self.case.mkdir()
        for text in ("", "[events]\n", "general = true\n[events]\nreply = 2026-08-11\n", "events = 3\n", "[events]\nreply = soon\n", 'general = "yes"\n'):
            (self.case / "case.toml").write_text(text)
            with self.assertRaises(SystemExit) as stopped, contextlib.redirect_stderr(io.StringIO()):
                kit.read_case(self.case)
            self.assertEqual(stopped.exception.code, EXIT_USAGE, text)
        (self.case / "case.toml").write_text("general = true\n")
        self.assertEqual(kit.read_case(self.case), ({}, True))

    def test_laws_are_followed_by_their_articles(self) -> None:
        self.assertEqual(
            kit._requests(["BOE-A-2009-1", "29,21", "66 ter", "29", "32022R2065", "79", "BOE-A-2026-1"]),
            [("BOE-A-2009-1", "29"), ("BOE-A-2009-1", "21"), ("BOE-A-2009-1", "66 ter"), ("32022R2065", "79"), ("BOE-A-2026-1", None)],
        )
        self.run_kit("new", self.case, "reply=2026-08-11")
        code, _, err = self.run_kit("compare", "--case", self.case, "Ley", "16/2011")
        self.assertEqual(code, EXIT_USAGE)
        self.assertIn("fazan search", err)

    def test_a_comparison_shows_words_rules_and_open_points_of_every_date(self) -> None:
        self.run_kit("new", self.case, "order=2025-12-02", "reply=2026-08-11")
        done = Call([self.store()])
        failed = Call(code=EXIT_NOT_FOUND, error="[law] ERROR: BOE document not found: BOE-A-9999-1")
        with mock.patch("fazan.law.run", side_effect=lambda args, out: failed if "BOE-A-9999-1" in args else done) as ran:
            code, out, _ = self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "29", "BOE-A-9999-1", "3")
        self.assertIn("order=2025-12-02", ran.call_args_list[0].args[0])
        self.assertEqual(code, EXIT_NOT_FOUND)  # one failure is told and does not hide the other result
        for wanted in ("DEPENDS ON THE DATE", "un mes", "dos meses", RULE, f"(sources/{NAME}#order)", f"(sources/{NAME}#rule)", "OPEN POINT gap-", "  * BOE-A-2020-1", "FAILED: [law] ERROR"):
            self.assertIn(wanted, out)
        self.assertIn(f"line {(self.case / 'sources' / NAME).read_text().splitlines().index('### dtprimera — Disposición transitoria primera [vigente desde 20260802; norma BOE-A-2026-1]') + 1}:", out)

    def test_many_articles_start_with_a_table_and_fit_on_the_screen(self) -> None:
        self.run_kit("new", self.case, "order=2025-12-02", "reply=2026-08-11")
        record = self.store()
        def run(args: list[str], *, out: Path) -> Call:
            return Call(code=EXIT_NOT_FOUND, error="no article '99'") if args[4] == "99" else Call([{**record, "article": args[4]}])
        articles = [str(n) for n in range(1, 60)]
        with mock.patch("fazan.law.run", run):
            code, out, _ = self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", *articles)
            self.assertEqual(code, EXIT_OK)
            self.assertLess(len(out), 30000)
            self.assertIn("BOE-A-2009-1 59: DEPENDS ON THE DATE; open points: 1", out.split("===")[0])
            self.assertIn("NOT SHOWN", out)
            whole = Path(out.partition(", in ")[2].partition(". Dates:")[0]).read_text().splitlines()
            for article, line in kit.re.findall(r"^BOE-A-2009-1 (\d+): .*; line (\d+)$", out, kit.re.M):
                self.assertTrue(whole[int(line) - 1].startswith(f"=== BOE-A-2009-1, Article {article}:"), article)
            code, out, _ = self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", *articles, "99")
        self.assertEqual(code, EXIT_NOT_FOUND)
        self.assertLess(len(out), 14000)
        self.assertIn("FAILED: no article '99'", out.split("===")[0])

    def test_a_comparison_never_takes_the_place_of_another(self) -> None:
        """An agent searched compared.txt for the words of the first law, and the second comparison had written another law there."""
        self.run_kit("new", self.case, "order=2025-12-02")
        record = self.store()
        answers = {"1": Call([{**record, "article": "1"}]), "2": Call([{**record, "article": "2"}])}
        saved = lambda out: Path(out.partition(", in ")[2].partition(". Dates:")[0])  # noqa: E731
        with mock.patch("fazan.law.run", side_effect=lambda args, out: answers[args[4]]):
            first, second, again = (saved(self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", n)[1]) for n in ("1", "2", "1"))
            self.assertEqual(first, again, "the same comparison has the same file")
            self.assertRegex(first.name, r"^BOE-A-2009-1_1_2025-12-02_\w{6}\.txt$")
            self.assertIn("=== BOE-A-2009-1, Article 1:", first.read_text())
            self.assertIn("=== BOE-A-2009-1, Article 2:", second.read_text())
            words = first.read_text()
            answers["1"] = Call(code=EXIT_NOT_FOUND, error="the site did not answer")
            failed = saved(self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "1")[1])
            self.assertNotEqual(failed, first)
            self.assertEqual(first.read_text(), words)
            listed = (self.case / "compared.txt").read_text()
            self.assertNotIn("===", listed)
            self.assertNotIn("un mes", listed)
            self.assertEqual([line.partition(", in ")[2].partition(". Dates:")[0] for line in listed.splitlines()[1:]], [str(failed), str(first), str(second)])
            (self.case / "case.toml").write_text("[events]\norder = 2025-12-03\n")
            answers["1"] = Call([{**record, "article": "1"}])
            other = saved(self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "1")[1])
        self.assertNotEqual(other, first)
        listed = (self.case / "compared.txt").read_text().splitlines()
        self.assertNotIn("WITH OTHER DATES", listed[1])
        self.assertTrue(all("WITH OTHER DATES THAN case.toml HAS NOW" in line for line in listed[2:]), listed)

    def test_a_comparison_of_an_older_version_is_kept(self) -> None:
        self.run_kit("new", self.case, "order=2025-12-02")
        (self.case / "compared.txt").write_text("=== BOE-A-2001-1, Article 5\nold words\n")
        with mock.patch("fazan.law.run", return_value=Call([self.store()])):
            self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "29")
        self.assertIn("old words", (self.case / "compared/from_an_older_version.txt").read_text())
        self.assertNotIn("old words", (self.case / "compared.txt").read_text())

    def test_long_words_are_cut_with_a_notice(self) -> None:
        self.assertEqual(kit._shown("short", "f.md", 3), "short")
        self.assertIn("CUT HERE: read the rest in f.md from line 3", kit._shown("line\n" * 3000, "f.md", 3))

    def test_check_blocks_and_passes_like_evidence(self) -> None:
        self.run_kit("new", self.case, "order=2025-12-02", "reply=2026-08-11")
        record = self.store()
        line = {"file": NAME, "asked_at": "2026-12-24T10:00:00Z", "retrieved_at": "2026-12-24T10:00:00Z", "source_url": "https://www.boe.es/x", "version_or_as_of": "applicable", **record}
        file = self.case / "sources" / NAME
        line["sha256"] = hashlib.sha256(file.read_bytes()).hexdigest()
        (self.case / "sources" / "manifest.jsonl").write_text(json.dumps(line) + "\n")
        self.assertEqual(self.run_kit("check", self.case / "answer.md")[0], EXIT_NOT_FOUND)
        gap = gap_id(record["gaps"][0])  # type: ignore[index]
        good = f'It is "El plazo será de un mes" [29](sources/{NAME}#order).\n\nThe rule: "{RULE}" [rule](sources/{NAME}#rule)\n\nTwo rulings were not opened [open](sources/{NAME}#{gap}).\n'
        for text, code, word in ((good, EXIT_OK, "QUOTATIONS MATCH"), (good.replace("un mes", "dos meses"), EXIT_BLOCKED, "BLOCKED")):
            (self.case / "answer.md").write_text(text)
            got, out, _ = self.run_kit("check", self.case / "answer.md")
            self.assertEqual(got, code, out)
            self.assertTrue(out.startswith(word), out)
            self.assertTrue((self.case / "answer.check.json").is_file())

    def test_rules_about_something_else_are_named_and_never_left_out(self) -> None:
        self.run_kit("new", self.case, "order=2025-12-02")
        record = self.store()
        body = "\n".join([
            "# Which law applied", "", "---", "", RULES, "", "## BOE-A-2009-1", "",
            "### dt1 — Disposición transitoria primera [vigente desde 20100301; norma BOE-A-2009-1]", "Contratos celebrados antes del 9 de mayo de 1985.", "",
            "### dt2 — Disposición transitoria segunda [vigente desde 20100301; norma BOE-A-2009-1]", "Las solicitudes presentadas a partir del 1 de enero de 2026 se regirán por esta ley.", "", "## BOE-A-2026-1", "",
            "### df3 — Disposición final tercera [vigente desde 20260802; norma BOE-A-2026-1]", "Con efectos desde la entrada en vigor de esta ley se modifica el Real Decreto 439/2007.", "",
            "### df4 — Disposición final cuarta [vigente desde 20260802; norma BOE-A-2026-1]", "Los contratos de la Ley 1/2009 vigentes en la fecha de entrada en vigor se prorrogan.", "",
            "### df5 — Disposición final quinta [vigente desde 20260802; norma BOE-A-2026-1]", "Esta ley entrará en vigor el día siguiente al de su publicación.", "",
        ])
        (self.case / "sources" / NAME).write_text(body, encoding="utf-8")
        shown, aside = kit.describe(self.case, record, set()).split("Other rules, which look older than the case")
        for name in ("transitoria segunda", "final cuarta", "final quinta"):
            self.assertIn(name, shown)
        for name in ("transitoria primera", "final tercera"):
            self.assertNotIn(name, shown)
            self.assertIn(name, aside)

    def test_a_later_wording_shows_what_changed(self) -> None:
        same = "Una frase larga que no cambia. " * 10
        shown = kit._changes(f"{same}\nEl plazo es de un mes.\n{same}\nFrase suprimida.", "reply 2026-08-11", f"{same}\nEl plazo es de dos meses.\n{same}")
        self.assertEqual(shown.splitlines(), ["[1 line as on reply 2026-08-11]", "El plazo es de dos meses.", "[1 line as on reply 2026-08-11]", "[no longer there: Frase suprimida.]"])

    def test_search_prints_one_law_a_line_and_says_when_there_is_none(self) -> None:
        rows = [{"id": "BOE-A-2009-1", "titulo": "Ley 1/2009", "vigencia_agotada": "S"}]
        with mock.patch("fazan.law.run", return_value=Call(rows)):
            self.assertEqual(self.run_kit("search", "una", "ley")[:2], (EXIT_OK, "BOE-A-2009-1  Ley 1/2009  [NO LONGER IN FORCE]\n"))
        with mock.patch("fazan.law.run", return_value=Call(code=EXIT_NOT_FOUND, error="[law] ERROR: none")):
            code, out, err = self.run_kit("search", "nada")
        self.assertEqual((code, out), (EXIT_NOT_FOUND, ""))
        self.assertIn("Try fewer words", err)

    def test_a_date_written_another_way_is_refused_in_plain_words(self) -> None:
        code, _, err = self.run_kit("new", self.case, "bought=20/06/2026")
        self.assertEqual(code, EXIT_USAGE)
        self.assertIn("YYYY-MM-DD", err)
        self.assertFalse(self.case.exists())

    def test_a_tool_keeps_its_own_name_for_the_record(self) -> None:
        with mock.patch("fazan.law.main") as law:
            with mock.patch("sys.argv", ["fazan", "law", "boe", "text", "BOE-A-2009-1"]):
                kit.main()
                self.assertEqual(sys.argv, ["law", "boe", "text", "BOE-A-2009-1"])
        law.assert_called_once()

    def test_broken_pipe_exits_quietly_without_traceback(self) -> None:
        """Piping CLI output to `head` must not emit a BrokenPipeError traceback or flush warning."""
        root = Path(__file__).resolve().parent.parent
        # Simulate a command that prints many flushed JSON lines (like `fazan law boe index | head -n 1`)
        script = (
            "import sys; from unittest import mock; from fazan import boe, kit; "
            "blocks = [{'id': f'a{i}', 'titulo': f'Art {i}', 'fecha_actualizacion': '20260101'} for i in range(5000)]; "
            "sys.argv = ['fazan', 'law', 'boe', 'index', 'BOE-A-2000-323', '--limit', '5000']; "
            "mock.patch.object(boe, '_boe_index_blocks', return_value=blocks).start(); "
            "kit.main()"
        )
        proc = subprocess.Popen(
            [sys.executable, "-c", script],
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        assert proc.stdout is not None and proc.stderr is not None
        first_line = proc.stdout.readline()
        proc.stdout.close()
        stderr = proc.stderr.read()
        proc.stderr.close()
        code = proc.wait(timeout=15)
        self.assertIn('"block": "a0"', first_line)
        self.assertEqual(code, EXIT_OK, stderr)
        self.assertEqual(stderr, "")


if __name__ == "__main__":
    unittest.main()
