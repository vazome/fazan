"""`fazan`: the case folder, and that its commands say what the tools below them found."""
from __future__ import annotations

import contextlib
from datetime import date
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from fazan import kit, passages
from fazan._http import EXIT_BLOCKED, EXIT_NOT_FOUND, EXIT_OK, EXIT_UPSTREAM, EXIT_USAGE, Call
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
        plain = passages.plain_marks("### a5 — Artículo 5 [BOE note: corrección publicada en el BOE núm. 100; publicada 20200101; vigente desde 20200201]")
        self.assertEqual(plain, " [BOE note: corrección publicada en el BOE núm. 100; published 2020-01-01; in force since 2020-02-01]")

    def test_a_recheck_sees_new_dates(self) -> None:
        self.run_kit("new", self.case, "filed=2025-01-01")
        (self.case / "answer.md").write_text("x", encoding="utf-8")
        (self.case / "answer.check.json").write_text(json.dumps({"events": {"filed": "20010101"}, "general": False}), encoding="utf-8")
        code, _, err = self.run_kit("recheck", self.case / "answer.md")
        self.assertEqual(code, EXIT_BLOCKED)
        self.assertIn("dates in case.toml changed", err)

    def test_a_case_remembers_its_dates_and_does_not_overwrite_them(self) -> None:
        self.assertEqual(self.run_kit("new", self.case, "order=2025-12-02", "reply=2026-08-11")[0], EXIT_OK)
        self.assertEqual(kit.read_case(self.case), ({"order": "20251202", "reply": "20260811"}, False))
        before = (self.case / "case.toml").read_text(encoding="utf-8")
        self.assertEqual(self.run_kit("new", self.case, "reply=2020-01-01")[0], EXIT_USAGE)
        self.assertEqual((self.case / "case.toml").read_text(encoding="utf-8"), before)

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
        file.write_text(file.read_text(encoding="utf-8").replace(f"{SECTION}20261224 (today)", f"{SECTION}20261224 (pending)\n{SECTION}20261224 (today)"), encoding="utf-8")
        text = kit.describe(self.case, record, {})
        self.assertIn("--- reply 2026-08-11, pending 2026-12-24, today 2026-12-24 [", text)
        self.assertIn("#reply)  or #pending #today", text)

    def test_a_case_file_that_says_nothing_is_not_a_general_question(self) -> None:
        self.case.mkdir()
        for text in ("", "[events]\n", "general = true\n[events]\nreply = 2026-08-11\n", "events = 3\n", "[events]\nreply = soon\n", 'general = "yes"\n'):
            (self.case / "case.toml").write_text(text, encoding="utf-8")
            with self.assertRaises(SystemExit) as stopped, contextlib.redirect_stderr(io.StringIO()):
                kit.read_case(self.case)
            self.assertEqual(stopped.exception.code, EXIT_USAGE, text)
        (self.case / "case.toml").write_text("general = true\n", encoding="utf-8")
        self.assertEqual(kit.read_case(self.case), ({}, True))

    def test_laws_are_followed_by_their_articles(self) -> None:
        self.assertEqual(
            kit._requests(["BOE-A-2009-1", "29,21", "66 ter", "29", "32022R2065", "79", "BOE-A-2026-1"]),
            [("BOE-A-2009-1", "29"), ("BOE-A-2009-1", "21"), ("BOE-A-2009-1", "66 ter"), ("32022R2065", "79"), ("BOE-A-2026-1", None)],
        )
        self.assertEqual(
            kit._requests(["BOE-A-2009-1", "21", "60", "ter", "31.bis", "118", "32022R2065", "79"]),
            [("BOE-A-2009-1", "21"), ("BOE-A-2009-1", "60 ter"), ("BOE-A-2009-1", "31 bis"), ("BOE-A-2009-1", "118"), ("32022R2065", "79")],
        )
        for written, wanted in {
            "boe:BOE-A-1995-25444#a248": ("BOE-A-1995-25444", "a248"),
            "es/BOE-A-1994-26003": ("BOE-A-1994-26003", None),
            "https://www.boe.es/buscar/act.php?id=BOE-A-1994-26003#a9": ("BOE-A-1994-26003", "a9"),
            "https://www.boe.es/buscar/doc.php?id=BOE-A-1994-26003": ("BOE-A-1994-26003", None),
            "nl/BWBR0005290": ("BWBR0005290", None),
            "uk/ukpga/1996/18": ("ukpga/1996/18", None),
            "celex:32016R0679": ("32016R0679", None),
            "https://eur-lex.europa.eu/eli/reg/2016/679/oj": ("32016R0679", None),
            "http://data.europa.eu/eli/dir/2019/771/2026-07-31/eng": ("32019L0771", None),
            "https://eur-lex.europa.eu/legal-content/ES/TXT/?uri=CELEX%3A02019L0771-20260731": ("32019L0771", None),
            "02019L0771-20260731": ("32019L0771", None),
            "01962R0031": ("31962R0031", None),
            "02019l0771-20260731": ("32019L0771", None),
            "ee/13198023": ("ee/13198023", None),
        }.items():
            self.assertEqual(kit._requests([written]), [wanted], written)
        for cited, said in {"2016/679": "32016R0679", "1371/2007": "32007R1371", "2019/771/EU": "32019L0771", "29/1994": "fazan search Ley 29/1994"}.items():
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()) as told:
                kit._requests([cited, "9"])
            self.assertIn(said, told.getvalue(), cited)
        self.run_kit("new", self.case, "reply=2026-08-11")
        code, _, err = self.run_kit("compare", "--case", self.case, "Ley", "16/2011")
        self.assertEqual(code, EXIT_USAGE)
        self.assertIn("fazan search", err)

    @mock.patch("fazan._http.time.sleep", new=lambda seconds: None)  # the pause before a second try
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
        self.assertIn(f"line {(self.case / 'sources' / NAME).read_text(encoding="utf-8").splitlines().index('### dtprimera — Disposición transitoria primera [vigente desde 20260802; norma BOE-A-2026-1]') + 1}:", out)

    def test_equal_words_with_a_later_rule_are_told_apart_from_other_words(self) -> None:
        told = "BOE-A-2009-1 29: SAME WORDING, BUT A RULE BELOW NAMES A LATER DAY; open points: 1"
        for changed, wanted in (({"differs": False}, True), ({"differs": True}, False), ({}, False), ({"differs": False, "act_status": {"order": "in_force", "reply": "repealed"}}, False)):
            with self.subTest(changed=changed), mock.patch("fazan.law.run", return_value=Call([{**self.store(), **changed}])):
                out = self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "29", "30", "order=2025-12-02", "reply=2026-08-11")[1]  # two articles: a table stands before them
                self.assertEqual((told in out, "DEPENDS ON THE DATE" in out), (wanted, not wanted))

    def test_a_long_article_alone_is_shown_whole(self) -> None:
        """On 2 January 2027 a small model answered from paragraph 1 to 6 of an article: the seventh, which decides, was cut away."""
        record = self.store()
        file = self.case / "sources" / NAME
        file.write_text(file.read_text(encoding="utf-8").replace("El plazo será de un mes.", "El plazo será de un mes.\n" + "Otro apartado del mismo artículo.\n" * 300 + "El último decide."), encoding="utf-8")
        with mock.patch("fazan.law.run", return_value=Call([record])):
            alone = self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "29", "order=2025-12-02", "reply=2026-08-11")[1]
            among = self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "29", "30", "31", "order=2025-12-02", "reply=2026-08-11")[1]
        self.assertIn("El último decide.", alone)
        self.assertNotIn("El último decide.", among)
        self.assertIn("CUT HERE", among)

    def test_dates_in_the_command_need_no_case(self) -> None:
        """In the benchmark of 29 December 2026 strong models called `compare` four times in 32 sessions: it wanted a folder first."""
        self.case.mkdir()
        record = self.store()
        with mock.patch("fazan.law.run", return_value=Call([record])) as ran:
            code, out, err = self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "29", "order=2025-12-02", "reply=2026-08-11")
        self.assertEqual(code, EXIT_OK, err)
        self.assertEqual([a for a in ran.call_args.args[0] if "=" in a], ["order=2025-12-02", "reply=2026-08-11"])
        for wanted in ("un mes", "dos meses", RULE, "COMPLETE: every law, date and rule"):
            self.assertIn(wanted, out)
        for only_with_a_case in ("Cite: ", "OPEN POINT", "#order", "#rule"):  # links that only `fazan check` reads; agents took them for more work
            self.assertNotIn(only_with_a_case, out)
        self.assertFalse((self.case / "case.toml").exists())
        self.assertFalse((self.case / "compared.txt").exists(), "its list tells which comparison has the dates of case.toml, and there is none")
        self.assertEqual((self.case / "compared/.gitignore").read_text(encoding="utf-8"), "*\n")  # dates of a case are private
        self.assertFalse((self.case / "sources/.gitignore").exists(), "a folder that was there before is left as it is")

    def test_a_date_without_a_name_is_named_after_itself(self) -> None:
        record = {**self.store(), "events": {"2025-12-02": "20251202", "2026-08-11": "20260811"}}
        with mock.patch("fazan.law.run", return_value=Call([record])) as ran:
            code, out, err = self.run_kit("compare", "--case", self.case, "2025-12-02", "BOE-A-2009-1", "29", "2026-08-11")
        self.assertEqual(code, EXIT_OK, err)
        self.assertIn("2025-12-02=2025-12-02", ran.call_args.args[0])
        self.assertIn("--- 2025-12-02 [", out)
        self.assertIn("Dates: 2025-12-02, 2026-08-11, today.", out)

    def test_without_a_date_the_law_of_today_is_shown(self) -> None:
        """A cheap model asked for an article without a date, was refused, and asked again."""
        today = f"{date.today():%Y%m%d}"
        record = {**self.store(), "events": {f"{date.today()}": today}, "today": today}
        with mock.patch("fazan.law.run", return_value=Call([record])) as ran:
            code, out, err = self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "29")
        self.assertEqual(code, EXIT_OK, err)
        self.assertIn(f"{date.today()}={date.today()}", ran.call_args.args[0])
        self.assertIn("No date was given, so this is the law of today only", out)

    def test_a_date_called_today_is_one_more_date(self) -> None:
        """Questions that say "today is 22 December 2026" were compared with today=2026-12-22. The refusal cost 18 of 40 sessions their first call."""
        record = {**self.store(), "events": {"2026-08-11": "20260811"}}
        with mock.patch("fazan.law.run", return_value=Call([record])) as ran:
            code, out, err = self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "29", "today=2026-08-11")
        self.assertEqual(code, EXIT_OK, err)
        self.assertIn("2026-08-11=2026-08-11", ran.call_args.args[0])
        self.assertIn("Dates: 2026-08-11, today.", out)

    def test_the_folder_of_the_files_is_named_without_a_case(self) -> None:
        """A model that had changed folders searched the whole disk for `sources/`, twice for two minutes."""
        with mock.patch("fazan.law.run", return_value=Call([self.store()])):
            _, out, _ = self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "29", "order=2025-12-02", "reply=2026-08-11")
            self.assertEqual(out.splitlines()[0], f"Files of this comparison are in {self.case.resolve()}")
            self.run_kit("new", self.case, "order=2025-12-02", "reply=2026-08-11")
            self.assertNotIn("Files of this", self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "29")[1])

    def test_two_wordings_of_one_rule_are_told_apart(self) -> None:
        """Both wordings of a final provision stood there under the same name, and a model quoted the date that a later law had moved."""
        record = self.store()
        file = self.case / "sources" / NAME
        rule = "### dtprimera — Disposición transitoria primera [vigente desde 20260802; norma BOE-A-2026-1]"
        older = "### dtprimera — Disposición transitoria primera [new wording from 20260802; vigente desde 20250301; norma BOE-A-2025-7]"
        self.assertNotIn("Disposición transitoria primera [", kit.describe(self.case, record, {}), "one wording needs no mark")
        file.write_text(file.read_text(encoding="utf-8").replace(f"{rule}\n{RULE}", f"{rule}\n{RULE}\n\n{older}\n{RULE.replace('2026', '2025')}"), encoding="utf-8")
        shown = kit.describe(self.case, record, {})
        self.assertIn("Disposición transitoria primera [in force since 2026-08-02; written by BOE-A-2026-1]", shown)
        self.assertIn("Disposición transitoria primera [a newer wording starts on 2026-08-02; in force since 2025-03-01; written by BOE-A-2025-7]", shown)

    def test_two_wordings_of_an_eu_rule_are_told_apart(self) -> None:
        words = "Article 90\nEntry into force\nThis Regulation shall apply from 2 August {}."
        shown = self.eu_rules(("32031R0045 Article 90", words.format(2034)), ("32031R0045 Article 90 [earlier wording as of 2033-09-01]", words.format(2033)))
        self.assertIn("32031R0045 Article 90 [earlier wording as of 2033-09-01]\n    \"Article 90 Entry into force This Regulation shall apply from 2 August 2033.\"", shown)
        self.assertIn("32031R0045 Article 90\n    \"Article 90 Entry into force This Regulation shall apply from 2 August 2034.\"", shown)

    def test_dates_in_the_command_never_replace_those_of_a_case(self) -> None:
        self.run_kit("new", self.case, "order=2025-12-02")
        with mock.patch("fazan.law.run") as ran:
            code, _, err = self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "29", "reply=2026-08-11")
        self.assertEqual((code, ran.called), (EXIT_USAGE, False))
        self.assertIn("add reply=2026-08-11 there", err)

    def test_a_comparison_that_cannot_start_leaves_no_folder(self) -> None:
        self.case.mkdir()
        for words, told in ((("BOE-A-2009-1", "reply=2026-13-45"), "a real date"), (("Ley", "16/2011", "reply=2026-08-11"), "fazan search"), (("reply=2026-08-11",), "which law")):
            code, _, err = self.run_kit("compare", "--case", self.case, *words)
            self.assertEqual((code, list(self.case.iterdir())), (EXIT_USAGE, []), words)
            self.assertIn(told, err)

    def test_a_slow_site_does_not_hold_back_the_laws_that_are_ready(self) -> None:
        """On 1 January 2027 one old EU act held back three Spanish ones, and two models waited minutes for nothing."""
        self.case.mkdir()
        record, answered = self.store(), threading.Event()
        self.addCleanup(answered.set)

        def run(args: list[str], *, out: Path) -> Call:
            if args[0] == "eu":
                answered.wait(20)
            return Call([record])

        with mock.patch("fazan.law.run", run), mock.patch("fazan.kit._leave", side_effect=SystemExit) as left:
            began = time.monotonic()
            _, out, _ = self.run_kit("compare", "--case", self.case, "--wait", "0.3", "32031R0045", "7", "BOE-A-2009-1", "29", "order=2025-12-02", "reply=2026-08-11")
        self.assertLess(time.monotonic() - began, 5)
        left.assert_called_once_with(EXIT_UPSTREAM)
        self.assertIn("32031R0045 7: FAILED: its site had not answered after 0.3 seconds", out.split("===")[0])
        for wanted in ("un mes", "dos meses", RULE):
            self.assertIn(wanted, out)

    def eu_rules(self, *rules: tuple[str, str], article: str | None = None) -> str:
        """What `compare` shows of these rules (act and article, words) of the invented Regulation 32031R0045."""
        body = "\n".join(["# Which law applied: 32031R0045", "", "---", "", f"{SECTION}20330901 (sold)", "", "### 32031R0045 [as first published]", "Full text: law eu text \"32031R0045\" --lang ENG", "", RULES, "",
                          *(f"## {where.partition(' ')[0]}\n\n### {where}\n{words}\n" for where, words in rules)])
        (self.case / "sources").mkdir(parents=True, exist_ok=True)
        (self.case / "sources/eu.md").write_text(body, encoding="utf-8")
        record = {"path": "sources/eu.md", "kind": "comparison", "id": "32031R0045", "jurisdiction": "eu", "article": article, "today": "20340101", "edition": edition("eu"), "events": {"sold": "20330901"}, "act_status": {}, "decision": "choose", "notes": [], "rules_found": len(rules), "gaps": []}
        return kit.describe(self.case, record, {})

    def test_a_day_in_a_list_is_shown_with_its_opening_words(self) -> None:
        """The extract of Regulation 2024/1689 ended at "shall apply from:", and left out the day that decides."""
        shown = self.eu_rules(("32031R0045 Article 90", "Article 90\nEntry into force and application\nThis Regulation shall enter into force on the third day after its publication.\nIt shall apply from 2 August 2032.\nHowever:\n(a) Chapter II shall apply from:\n(i) 2 December 2033 as regards boats in Annex III;\n(ii) 2 August 2034 as regards ferries."))
        for wanted in ("2 August 2032", "(a) Chapter II shall apply from:", "(i) 2 December 2033 as regards boats in Annex III;", "(ii) 2 August 2034"):
            self.assertIn(wanted, shown)

    def test_the_start_of_an_eu_act_and_its_old_cases_come_before_other_dates(self) -> None:
        rules = (
            ("32031R0045 Article 7", "Article 7\nLabels\nFrom 18 August 2035, boats shall carry a label."),
            ("32031R0045 Article 9", "Article 9\nStandards\nESMA shall submit the draft standards to the Commission by 30 June 2033."),
            ("32031R0045 Article 66", "Article 66\n1.\nThis Regulation shall apply only to proceedings instituted on or after 10 January 2033."),  # an article without a title
            ("32031R0045 Article 90", "Article 90\nEntry into force\nThis Regulation shall apply from 2 August 2032."),
            ("32033R0009 Article 3", "Article 3\nAmendment to Regulation (EU) 2030/12\nFrom 10 January 2036, banks shall send the reports."),
            ("32033R0009 Article 4", "Article 4\nAmendment to Regulation (EU) 2031/45\nFrom 10 January 2037, harbours shall send the reports."),
        )
        shown, aside = self.eu_rules(*rules).split("Other rules, which look older than the case")
        at = [shown.index(words) for words in ("shall apply from 2 August 2032", "only to proceedings instituted on or after 10 January 2033", "From 10 January 2037")]
        self.assertEqual(at, sorted(at))
        for words in ("From 18 August 2035, boats", "From 10 January 2036, banks"):  # named with their own day, not with the first words of the article
            self.assertNotIn(words, shown)
            self.assertIn(words, aside)
        self.assertIn("No sentence on the start of this act or on older cases was recognised in: Article 9 (line ", aside)
        self.assertIn('From 18 August 2035, boats shall carry a label."', self.eu_rules(*rules, article="7").split("Other rules")[0])

    def test_a_directive_shows_the_days_for_the_member_states(self) -> None:
        shown = self.eu_rules(("32031R0045 Article 2", "Article 2\n1.\nMember States shall adopt and publish, by 28 December 2032, the laws, regulations and administrative provisions necessary to comply with this Directive.\nThey shall apply those measures from 28 April 2033."))
        self.assertIn('"They shall apply those measures from 28 April 2033."', shown.split("Other rules")[0])

    def test_court_cases_on_other_articles_are_counted_and_not_listed(self) -> None:
        """Article 2 of the Penal Code came with a list of 105 cases, and all but one named only other articles."""
        on = "BOE-A-2020-{} on BOE-A-2009-1: Cuestión {}/2020 "
        cases = [on.format(n, n) + words for n, words in enumerate(("", "sobre el art. 29", "sobre los arts. 20 a 35", "contra el título II y el art. 3", "contra la disposición adicional 2 y el art. 3", "sobre el art. 153.1", "sobre los arts. 153.1 y 171.4"), 1)]
        self.assertEqual(kit._on_other_articles(cases, "29"), cases[5:])
        self.assertEqual(kit._on_other_articles(cases, None), [])
        record = self.store()
        file = self.case / "sources" / NAME
        file.write_text(file.read_text(encoding="utf-8").replace(f"{BOE_NOTE}BOE-A-2020-1 on BOE-A-2009-1: Cuestión 1/2020", "\n".join(BOE_NOTE + case for case in cases)), encoding="utf-8")
        shown = kit.describe(self.case, record, {})
        line = next(n for n, text in enumerate(file.read_text(encoding="utf-8").splitlines(), 1) if text.startswith("### 2 that BOE"))
        self.assertIn(f"  * 2 more name only other articles. They are listed in sources/{NAME} from line {line}", shown)
        self.assertIn("los arts. 20 a 35", shown)
        self.assertNotIn("171.4", shown)
        self.assertIn("OPEN POINT gap-", shown)

    @mock.patch("fazan._http.time.sleep", new=lambda seconds: None)  # the pause before a second try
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
            whole = Path(out.partition(", in ")[2].partition(". Dates:")[0]).read_text(encoding="utf-8").splitlines()
            for article, line in kit.re.findall(r"^BOE-A-2009-1 (\d+): .*; line (\d+)$", out, kit.re.M):
                self.assertTrue(whole[int(line) - 1].startswith(f"=== BOE-A-2009-1, Article {article}:"), article)
            code, out, _ = self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", *articles, "99")
        self.assertEqual(code, EXIT_NOT_FOUND)
        self.assertLess(len(out), 14000)
        self.assertIn("FAILED: no article '99'", out.split("===")[0])

    @mock.patch("fazan._http.time.sleep", new=lambda seconds: None)  # the pause before a second try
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
            self.assertIn("=== BOE-A-2009-1, Article 1:", first.read_text(encoding="utf-8"))
            self.assertIn("=== BOE-A-2009-1, Article 2:", second.read_text(encoding="utf-8"))
            words = first.read_text(encoding="utf-8")
            answers["1"] = Call(code=EXIT_NOT_FOUND, error="the site did not answer")
            failed = saved(self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "1")[1])
            self.assertNotEqual(failed, first)
            self.assertEqual(first.read_text(encoding="utf-8"), words)
            listed = (self.case / "compared.txt").read_text(encoding="utf-8")
            self.assertNotIn("===", listed)
            self.assertNotIn("un mes", listed)
            self.assertEqual([line.partition(", in ")[2].partition(". Dates:")[0] for line in listed.splitlines()[1:]],
                             [file.as_posix() for file in (failed, first, second)])
            (self.case / "case.toml").write_text("[events]\norder = 2025-12-03\n", encoding="utf-8")
            answers["1"] = Call([{**record, "article": "1"}])
            other = saved(self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "1")[1])
        self.assertNotEqual(other, first)
        listed = (self.case / "compared.txt").read_text(encoding="utf-8").splitlines()
        self.assertNotIn("WITH OTHER DATES", listed[1])
        self.assertTrue(all("WITH OTHER DATES THAN case.toml HAS NOW" in line for line in listed[2:]), listed)

    def test_a_comparison_of_an_older_version_is_kept(self) -> None:
        self.run_kit("new", self.case, "order=2025-12-02")
        (self.case / "compared.txt").write_text("=== BOE-A-2001-1, Article 5\nold words\n", encoding="utf-8")
        with mock.patch("fazan.law.run", return_value=Call([self.store()])):
            self.run_kit("compare", "--case", self.case, "BOE-A-2009-1", "29")
        self.assertIn("old words", (self.case / "compared/from_an_older_version.txt").read_text(encoding="utf-8"))
        self.assertNotIn("old words", (self.case / "compared.txt").read_text(encoding="utf-8"))

    def test_long_words_are_cut_with_a_notice(self) -> None:
        self.assertEqual(kit._shown("short", "f.md", 3), "short")
        self.assertIn("CUT HERE: read the rest in f.md from line 3", kit._shown("line\n" * 3000, "f.md", 3))

    def test_check_blocks_and_passes_like_evidence(self) -> None:
        self.run_kit("new", self.case, "order=2025-12-02", "reply=2026-08-11")
        record = self.store()
        line = {"file": NAME, "asked_at": "2026-12-24T10:00:00Z", "retrieved_at": "2026-12-24T10:00:00Z", "source_url": "https://www.boe.es/x", "version_or_as_of": "applicable", **record}
        file = self.case / "sources" / NAME
        line["sha256"] = hashlib.sha256(file.read_bytes()).hexdigest()
        (self.case / "sources" / "manifest.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")
        self.assertEqual(self.run_kit("check", self.case / "answer.md")[0], EXIT_NOT_FOUND)
        gap = gap_id(record["gaps"][0])  # type: ignore[index]
        good = f'It is "El plazo será de un mes" [29](sources/{NAME}#order).\n\nThe rule: "{RULE}" [rule](sources/{NAME}#rule)\n\nTwo rulings were not opened [open](sources/{NAME}#{gap}).\n'
        for text, code, word in ((good, EXIT_OK, "QUOTATIONS MATCH"), (good.replace("un mes", "dos meses"), EXIT_BLOCKED, "BLOCKED")):
            (self.case / "answer.md").write_text(text, encoding="utf-8")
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
        shown, aside = kit.describe(self.case, record, {}).split("Other rules, which look older than the case")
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
            text=True, encoding="utf-8",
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
