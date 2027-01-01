"""What a person reads when a command is not complete."""
import argparse
import contextlib
import io
import shlex
import subprocess
import sys
import unittest
from unittest import mock

from fazan import archive, args, coi, evidence, kit, law, pdf_extract, sources, stats


class _GotParser(Exception):
    pass


def _capture(run_main, argv):
    found = []

    def grab(self, a=None, ns=None):
        found.append(self)
        raise _GotParser()

    with mock.patch.object(sys, "argv", argv), mock.patch.object(args.Parser, "parse_args", grab):
        try:
            run_main()
        except _GotParser:
            return found[0]
    raise AssertionError("parser was not reached")


def _all_root_parsers():
    return [
        ("fazan", _capture(kit._main, ["fazan"])),
        ("fazan law", law.build_parser()),
        ("fazan stats", stats.build_parser()),
        ("fazan archive", archive.build_parser()),
        ("fazan sources", _capture(sources.main, ["fazan sources"])),
        ("fazan evidence", _capture(evidence.main, ["fazan evidence"])),
        ("fazan pdf-extract", _capture(pdf_extract._main, ["fazan pdf-extract"])),
        ("fazan coi", _capture(coi.main, ["fazan coi"])),
    ]


class OneParserForAll(unittest.TestCase):
    def test_the_menu_is_built_once_and_keeps_nothing_of_the_command_before(self) -> None:
        self.assertIs(law.build_parser(), law.build_parser())
        self.assertIs(stats.build_parser(), stats.build_parser())
        first, second = (law.build_parser().parse_args(["at", "applicable", "x", "--article", "1", *more]) for more in (["--event", "a=2020-01-01", "--event", "b=2021-01-01"], ["--event", "c=2022-01-01"]))
        self.assertEqual((first.event, second.event), (["a=2020-01-01", "b=2021-01-01"], ["c=2022-01-01"]))


def _walk_parsers(parser, path=()):
    seen = set()

    def walk(p, prefix):
        if id(p) in seen:
            return
        seen.add(id(p))
        yield prefix, p
        for a in p._actions:
            if isinstance(a, argparse._SubParsersAction):
                for name, sub in a.choices.items():
                    if id(sub) not in seen:
                        yield from walk(sub, (*prefix, name))

    yield from walk(parser, path)


def _dummy_value(a):
    if a.choices:
        return str(next(iter(a.choices)))
    if a.type is int:
        return "1"
    if a.dest in ("frm", "on", "date") or "YYYY-MM-DD" in (a.metavar or ""):
        return "2026-08-24"
    return "sample"


def said(parser, *typed):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        try:
            parser.parse_args(list(typed))
        except SystemExit as exc:
            return exc.code, err.getvalue()
    raise AssertionError("the command was complete")


class TestWhatIsMissing(unittest.TestCase):
    def test_the_choices_are_named_and_the_command_is_completed(self):
        code, text = said(stats.build_parser(), "unhcr", "--coa", "FRA", "--coo", "RUS")
        self.assertEqual(code, 2)
        self.assertRegex(text, r"(?s)applications: .*decisions: .*population: ")
        self.assertIn("For example: fazan stats unhcr applications --coa FRA --coo RUS\n", text)
        self.assertNotIn("what", text)
        self.assertNotIn("TABLE", text)
        stats.build_parser().parse_args("unhcr applications --coa FRA --coo RUS".split())  # the example is a command that works

    def test_an_example_keeps_words_together(self):
        self.assertIn("applications --out 'my case'\n", said(stats.build_parser(), "unhcr", "--out", "my case")[1])

    def test_required_choice_options_name_the_flag_and_print_parseable_examples(self):
        checked = set()
        for prog, root in _all_root_parsers():
            prog_tokens = shlex.split(prog)
            for path, sub in _walk_parsers(root):
                req_choice_opts = [a for a in sub._actions if a.required and a.option_strings and a.choices]
                for target in req_choice_opts:
                    flag = target.option_strings[0]
                    checked.add((sub.prog, flag))
                    other_args = list(path)
                    for a in sub._actions:
                        if a is target or not a.required or isinstance(a, argparse._SubParsersAction):
                            continue
                        if a.option_strings:
                            other_args.extend([a.option_strings[0], _dummy_value(a)])
                        else:
                            other_args.append(_dummy_value(a))
                    for group in (g for g in sub._mutually_exclusive_groups if g.required):
                        other_args.extend([group._group_actions[0].option_strings[0], _dummy_value(group._group_actions[0])])
                    with self.subTest(command=sub.prog, flag=flag):
                        code, text = said(root, *other_args)
                        self.assertEqual(code, 2)
                        self.assertIn(flag, text)
                        example_lines = [line for line in text.splitlines() if line.startswith("For example: ")]
                        self.assertEqual(len(example_lines), 1, text)
                        cmd = shlex.split(example_lines[0].removeprefix("For example: "))
                        self.assertEqual(cmd[:len(prog_tokens)], prog_tokens)
                        parsed = root.parse_args(cmd[len(prog_tokens):])
                        self.assertEqual(getattr(parsed, target.dest), next(iter(target.choices)))
        self.assertTrue(
            {
                ("fazan law trademark search", "--office"),
                ("fazan law trademark text", "--office"),
                ("fazan deadline", "--regime"),
                ("fazan sources add", "--via"),
            }.issubset(checked)
        )

    def test_multiple_missing_arguments_keep_option_names(self):
        kit_parser = _capture(kit._main, ["fazan"])
        code, text = said(kit_parser, "deadline")
        self.assertEqual(code, 2)
        self.assertIn("--from", text)
        self.assertIn("--before", text)
        self.assertIn("--regime", text)
        self.assertIn("eu, civil, es-admin, es-court, ecthr", text)
        self.assertNotIn("Add all of this", text)

    def test_single_missing_argument_uses_add_colon(self):
        kit_parser = _capture(kit._main, ["fazan"])
        code, text = said(kit_parser, "new")
        self.assertEqual(code, 2)
        self.assertIn("fazan new: something is missing. Add:\n", text)
        self.assertNotIn("Add all of this", text)

    def test_options_that_came_as_one_word(self):
        code, text = said(_capture(kit._main, ["fazan"]), "deadline", "--from 2026-01-10 --months 1 --regime eu")
        self.assertEqual(code, 2)
        self.assertIn("came as one word", text)
        self.assertNotIn("something is missing", text)

    def test_a_wrong_choice_names_the_right_ones(self):
        code, text = said(stats.build_parser(), "unhcr", "FRA")
        self.assertEqual(code, 2)
        self.assertIn("'FRA' is not known here", text)
        self.assertNotIn("Did you mean", text)
        self.assertRegex(text, r"(?s)applications: .*decisions: .*population: ")

    def test_wrong_option_choice_names_option_and_choices(self):
        kit_parser = _capture(kit._main, ["fazan"])
        code, text = said(kit_parser, "deadline", "--from", "2026-08-24", "--days", "14", "--regime", "uk")
        self.assertEqual(code, 2)
        self.assertIn("'uk' is not a valid --regime.", text)
        self.assertIn("eu, civil, es-admin, es-court, ecthr", text)
        self.assertNotIn("usage:", text)

        code, text = said(law.build_parser(), "trademark", "search", "acme", "--office", "tmveiw")
        self.assertEqual(code, 2)
        self.assertIn("'tmveiw' is not a valid --office. Did you mean 'tmview'?", text)
        self.assertNotIn("maybe you meant", text)

    def test_misspelled_command_suggestion_works_on_python_312_and_315(self):
        kit_parser = _capture(kit._main, ["fazan"])
        code, text = said(kit_parser, "comprae")
        self.assertEqual(code, 2)
        self.assertIn("'comprae' is not known here. Did you mean 'compare'? Use one of these:", text)
        self.assertNotIn("maybe you meant", text)

        # Simulate Python 3.12 (no suggestion in argparse's error) and Python 3.15 (suggestion included).
        action_name = argparse._get_action_name(next(a for a in kit_parser._actions if isinstance(a, argparse._SubParsersAction)))
        py312 = kit_parser._unknown(f"argument {action_name}: invalid choice: 'comprae' (choose from 'new', 'search', 'compare')")
        py315 = kit_parser._unknown(f"argument {action_name}: invalid choice: 'comprae', maybe you meant 'compare'? (choose from 'new', 'search', 'compare')")
        self.assertEqual(py312[0], "fazan: 'comprae' is not known here. Did you mean 'compare'? Use one of these:")
        self.assertEqual(py315[0], py312[0])

    def test_commands_come_with_their_help(self):
        text = said(law.build_parser(), "courts")[1]
        self.assertRegex(text, r"search +Find decisions")
        self.assertNotIn("cmd", text)

    def test_each_missing_part_is_told(self):
        text = said(law.build_parser(), "at", "applicable")[1]
        self.assertRegex(text, r"--event +A dated fact")
        self.assertRegex(text, r"\bid +its number")

    def test_no_command_prints_the_name_of_a_variable(self):
        for build in (law.build_parser, stats.build_parser, archive.build_parser):
            with self.subTest(build.__module__):
                self.assertNotRegex(said(build())[1], r"required: |\b(?:source|cmd)$")

    def test_other_errors_stay(self):
        code, text = said(stats.build_parser(), "unhcr", "applications", "--from", "soon")
        self.assertEqual(code, 2)
        self.assertIn("invalid int value: 'soon'", text)

    def test_an_option_that_is_taken_once_may_have_a_default(self):
        parser = args.Parser(prog="x")
        parser.add_argument("--lang", action=args.Once, default="ENG")
        self.assertEqual(parser.parse_args(["--lang", "SPA"]).lang, "SPA")
        self.assertIn("given twice", said(parser, "--lang", "SPA", "--lang", "FRA")[1])

    def test_args_does_not_import_http(self):
        out = subprocess.check_output(
            [sys.executable, "-c", "import sys, fazan.args; print('fazan._http' in sys.modules)"],
            text=True,
        ).strip()
        self.assertEqual(out, "False")


if __name__ == "__main__":
    unittest.main()
