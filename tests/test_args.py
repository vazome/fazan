"""What a person reads when a command is not complete."""
import contextlib
import io
import unittest

from fazan import archive, law, stats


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

    def test_a_wrong_choice_names_the_right_ones(self):
        code, text = said(stats.build_parser(), "unhcr", "FRA")
        self.assertEqual(code, 2)
        self.assertIn("'FRA' is not known here", text)
        self.assertRegex(text, r"(?s)applications: .*decisions: .*population: ")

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


if __name__ == "__main__":
    unittest.main()
