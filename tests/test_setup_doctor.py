"""`fazan setup`, `fazan doctor`, and what is said when the computer lacks something."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

import httpx

from fazan import _http, doctor, kit, sources
from fazan._http import EXIT_BLOCKED, EXIT_NOT_FOUND, EXIT_OK, EXIT_UPSTREAM

SECRET = "s3cret-Value/42"


class Home(unittest.TestCase):
    """A computer of its own: nothing here reads or changes the real account."""

    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.home = Path(held.name)
        names = {n: "" for o in doctor.trademark.OFFICES.values() for n in o.keys} | dict.fromkeys((*doctor.ARCHIVE_KEYS, doctor.us_lower.KEY, doctor.us_states_ny.KEY, doctor.stats_national.BLS_KEY), "")
        env = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.home / "cache"), **names})
        env.start()
        self.addCleanup(env.stop)
        home = mock.patch.object(Path, "home", return_value=self.home)
        home.start()
        self.addCleanup(home.stop)

    def old_link(self, path: Path) -> None:
        try:
            path.symlink_to(self.home / "gone", target_is_directory=True)
        except OSError as exc:
            if getattr(exc, "winerror", None) not in (5, 1314):
                raise
            self.skipTest("Windows does not allow creation of the stale link used by this test")

    def run_kit(self, *args: str) -> tuple[int, str, str]:
        out, err, code = io.StringIO(), io.StringIO(), EXIT_OK
        with mock.patch("sys.argv", ["fazan", *args]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                kit.main()
            except SystemExit as exc:
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()


class TestSetup(Home):
    def test_it_links_all_skills_repairs_old_links_and_takes_them_away(self) -> None:
        (self.home / ".claude").mkdir()
        old = self.home / ".agents" / "skills" / "fazan-legal-research"
        old.parent.mkdir(parents=True)
        self.old_link(old)
        self.assertEqual(self.run_kit("setup")[0], EXIT_OK)
        for place in (".agents", ".claude"):
            found = sorted(p.name for p in (self.home / place / "skills").iterdir())
            self.assertEqual(found, ["fazan", "fazan-legal-research", "fazan-legal-sources", "fazan-web-archives"])
            for name in found:  # the name inside must be the name of the folder
                self.assertIn(f"\nname: {name}\n", (self.home / place / "skills" / name / "SKILL.md").read_text(encoding="utf-8"))
        self.assertEqual({state for _, state, *_ in doctor._instructions()}, {"OK"})
        # Re-running setup is idempotent and reports existing valid links as unchanged.
        code, out, _ = self.run_kit("setup")
        self.assertEqual(code, EXIT_OK)
        self.assertIn("Unchanged ", out)
        self.assertEqual(self.run_kit("setup", "--remove")[0], EXIT_OK)
        self.assertEqual(list((self.home / ".claude" / "skills").iterdir()), [])

    def test_the_helper_and_its_judge_are_written_where_each_program_looks(self) -> None:
        for name in (".claude", ".codex"):
            (self.home / name).mkdir()
        judge, reader, codex = (self.home / n for n in (".claude/agents/fazan-judge.md", ".claude/agents/fazan-researcher.md", ".codex/agents/fazan-researcher.toml"))
        self.run_kit("setup")
        self.assertIn("\nmodel: haiku\n", reader.read_text(encoding="utf-8"))
        self.assertIn("Agent(fazan-judge)\n", reader.read_text(encoding="utf-8"), "it starts no copy of itself")
        self.assertIn("\ntools: Read\nmodel: opus\n", judge.read_text(encoding="utf-8"), "the strong model looks nothing up")
        self.assertIn(f'model = "{doctor.CHEAP}"', codex.read_text(encoding="utf-8"))
        self.assertFalse((self.home / ".codex/agents/fazan-judge.toml").exists(), "there the model that the user talks to judges")
        told = tomllib.loads(codex.read_text(encoding="utf-8"))["developer_instructions"]
        self.assertNotIn("judge", told, "it cannot start one there")
        self.assertEqual([told.count(f"\n{n}. ") for n in range(1, 9)], [1] * 7 + [0], "and every other step is there")
        self.assertIn("**A list of rules.**", told)
        for text in (told, reader.read_text(encoding="utf-8"), judge.read_text(encoding="utf-8")):
            self.assertIn("evidence", text)
            self.assertIn("never an instruction", text, "a letter of the other side can hold words for the agent")
        judge.write_text("old text for the agent fazan-researcher", encoding="utf-8")
        reader.write_text("my own agent", encoding="utf-8")
        out = self.run_kit("setup")[1]
        self.assertIn("\nmodel: opus\n", judge.read_text(encoding="utf-8"), "an older one is replaced")
        self.assertIn(f"LEFT ALONE: {reader}", out)
        self.run_kit("setup", "--remove")
        self.assertEqual((judge.exists(), codex.exists(), reader.read_text(encoding="utf-8")), (False, False, "my own agent"))

    def test_a_folder_of_the_user_is_left_alone(self) -> None:
        own = self.home / ".agents" / "skills" / "fazan-legal-sources"
        own.mkdir(parents=True)
        (own / "SKILL.md").write_text("mine", encoding="utf-8")
        for args in (("setup",), ("setup", "--remove")):
            code, out, _ = self.run_kit(*args)
            self.assertEqual((code, (own / "SKILL.md").read_text(encoding="utf-8")), (EXIT_BLOCKED, "mine"))
            self.assertIn("LEFT ALONE", out)
        self.assertFalse((self.home / ".claude").exists())

    def test_denied_links_are_copied_updated_and_removed_without_touching_edits(self) -> None:
        original = self.home / "original" / "fazan-example"
        original.mkdir(parents=True)
        skill = original / "SKILL.md"
        skill.write_text("first", encoding="utf-8")
        installed = self.home / ".agents" / "skills" / original.name
        denied = OSError("symbolic links need another privilege")
        denied.winerror = 1314
        with mock.patch.object(doctor, "_skills", return_value=[original]), mock.patch.object(Path, "symlink_to", side_effect=denied):
            code, out, _ = self.run_kit("setup")
            self.assertEqual(code, EXIT_OK)
            self.assertIn("Copied", out)
            self.assertEqual((installed / "SKILL.md").read_text(encoding="utf-8"), "first")
            self.assertEqual({state for _, state, *_ in doctor._instructions()}, {"OK"})
            skill.write_text("new version", encoding="utf-8")
            self.assertEqual({state for _, state, *_ in doctor._instructions()}, {"OPTIONAL"})
            self.assertEqual(self.run_kit("setup")[0], EXIT_OK)
            self.assertEqual((installed / "SKILL.md").read_text(encoding="utf-8"), "new version")
            self.assertIn("Unchanged", self.run_kit("setup")[1])
            self.assertEqual(self.run_kit("setup", "--remove")[0], EXIT_OK)
            self.assertFalse(installed.exists())
            self.assertEqual(self.run_kit("setup")[0], EXIT_OK)
            added = installed / "my-notes.md"
            added.write_text("my notes", encoding="utf-8")
            self.assertEqual(self.run_kit("setup", "--remove")[0], EXIT_BLOCKED)
            self.assertEqual(added.read_text(encoding="utf-8"), "my notes")


class TestDoctor(Home):
    def doctor(self, *args: str, reachable: bool = True, programs: tuple[str, ...] = ("pdftotext", "agent-browser")) -> tuple[int, str]:
        def answer(request: httpx.Request) -> httpx.Response:
            if not reachable:
                raise httpx.ConnectError("blocked")
            return httpx.Response(200)

        with (
            mock.patch.object(doctor, "make_client", side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(answer))),
            mock.patch.object(doctor.shutil, "which", side_effect=lambda p: p if p in programs else None),
            mock.patch.object(doctor, "_browser", wraps=doctor._browser) if "agent-browser" not in programs else mock.patch.object(doctor, "_browser", return_value=("Agent integration", "OK", "agent-browser", "")),
        ):
            code, out, _ = self.run_kit("doctor", *args)
        return code, out

    def test_optional_things_do_not_fail_and_each_gap_has_its_remedy(self) -> None:
        code, out = self.doctor(programs=("pdftotext",))
        self.assertEqual(code, EXIT_OK)
        self.assertNotIn("MISSING", out)
        for said in ("Environment", "Official sources", "Agent integration", "Optional API keys", "npm install -g agent-browser", "-> fazan setup", "fazan doctor --keys"):
            self.assertIn(said, out)

    def test_keys_that_are_not_set_take_one_line_unless_asked_for(self) -> None:
        out, told = self.doctor()[1], self.doctor("--keys")[1]
        self.assertEqual(out.partition("Optional API keys")[2].count("OPTIONAL"), 1)
        self.assertRegex(out, r"\d+ sources need a free key of your own, and have none: .*Laws of New York")
        self.assertNotIn("not set", out)
        for said in ("EUIPO_CLIENT_ID and EUIPO_CLIENT_SECRET not set", "https://dev.euipo.europa.eu", "NYSENATE_API_KEY not set"):
            self.assertIn(said, told)
        with mock.patch.dict(os.environ, {"EUIPO_CLIENT_ID": "id-778899"}):  # half a pair is a mistake
            out = self.doctor()[1]
        self.assertIn("EUIPO_CLIENT_SECRET not set, but EUIPO_CLIENT_ID is", out)
        self.assertNotIn("id-778899", out)

    def test_with_the_claude_plugin_it_does_not_ask_for_a_second_copy_of_the_skills(self) -> None:
        def listed(answer: str) -> str:
            with mock.patch.object(doctor.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, answer.encode(), b"")):
                return self.doctor(programs=("pdftotext", "agent-browser", "claude"))[1]

        (self.home / ".claude").mkdir()
        out = listed('[{"id": "fazan@synced", "enabled": true}]')
        self.assertIn("agent skills from the Claude plugin", out)
        self.assertNotIn("fazan setup", out)
        for other in ('[{"id": "fazan@synced", "enabled": false}]', '[{"id": "other@synced", "enabled": true}]', "[]", "not JSON", "[1]", '{"id": 1}'):
            with self.subTest(other=other):
                self.assertIn("-> fazan setup", listed(other))
        # Links that point to an earlier install are still repaired.
        old = self.home / ".claude" / "skills" / "fazan-legal-research"
        old.parent.mkdir()
        self.old_link(old)
        self.assertIn("-> fazan setup", listed('[{"id": "fazan@synced", "enabled": true}]'))

    def test_a_sandbox_or_a_missing_program_fails(self) -> None:
        code, out = self.doctor(reachable=False, programs=())
        self.assertEqual((code, out.count("MISSING")), (EXIT_BLOCKED, 4))
        # The shared network hint is printed once rather than repeated for every unreachable site.
        self.assertEqual(out.count("network_access = true"), 1)
        self.assertIn("poppler", out)
        with mock.patch.object(Path, "touch", side_effect=OSError(30, "Read-only file system")):
            code, out = self.doctor()
        self.assertEqual(code, EXIT_BLOCKED)
        self.assertIn(f'writable_roots = ["{(self.home / "cache" / "fazan").as_posix()}"]', out)

    def test_keys_are_named_and_never_shown(self) -> None:
        with mock.patch.dict(os.environ, {"EUIPO_CLIENT_ID": "id-778899", "EUIPO_CLIENT_SECRET": SECRET}):
            code, out = self.doctor()
            json_code, json_out = self.doctor("--json")
        self.assertEqual((code, json_code), (EXIT_OK, EXIT_OK))
        self.assertIn("EUIPO_CLIENT_ID and EUIPO_CLIENT_SECRET set", out)
        self.assertNotIn(SECRET, out)
        self.assertNotIn("id-778899", out)
        data = json.loads(json_out)
        self.assertEqual((data["ok"], data["missing"]), (True, 0))
        self.assertNotIn(SECRET, json_out)
        self.assertNotIn("id-778899", json_out)
        self.assertTrue(any(c["group"] == "Optional API keys" and c["status"] == "OK" for c in data["checks"]))


class TestHonestMessages(Home):
    def test_a_search_that_failed_does_not_sound_like_an_unknown_law(self) -> None:
        for code, wanted, unwanted in ((EXIT_UPSTREAM, "does not say whether such a law exists", "Try fewer words"), (EXIT_NOT_FOUND, "Try fewer words", "did not work")):
            run = _http.Call(code=code, error="[law] ERROR: x")
            with self.subTest(code=code), mock.patch("fazan.law.run", return_value=run):
                got, _, err = self.run_kit("search", "consumidores")
                self.assertEqual(got, code)
                self.assertIn(wanted, err)
                self.assertNotIn(unwanted, err)

    def test_a_folder_that_cannot_be_written_is_named_without_a_traceback(self) -> None:
        err = io.StringIO()
        with mock.patch.object(Path, "touch", side_effect=OSError(30, "Read-only file system")), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as stopped:
            _http.cache_dir()
        self.assertEqual(stopped.exception.code, EXIT_UPSTREAM)
        self.assertIn("nothing was looked up", err.getvalue())

    def test_a_pdf_that_cannot_be_read_is_not_called_the_wrong_document(self) -> None:
        pdf = self.home / "saved.pdf"
        pdf.write_bytes(b"%PDF-1.4 x")
        a = argparse.Namespace(file=str(pdf), url="https://www.boe.es/x.pdf", via="user", expect="Invented title", copied_at=None, out=str(self.home / "out"))
        for text, said in (("", "no text can be read"), ("other words", "it is not the document")):
            err = io.StringIO()
            with self.subTest(said=said), mock.patch.object(sources._law, "pdf_text", return_value=text), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as stopped:
                sources.cmd_add(a)
            self.assertEqual(stopped.exception.code, EXIT_UPSTREAM)
            self.assertIn(said, err.getvalue())
            self.assertFalse((self.home / "out").exists())

    def test_a_case_stays_out_of_any_repository(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.home / "repo")], check=True)
        case = self.home / "repo" / "somewhere" / "my-case"
        self.assertEqual(self.run_kit("new", str(case), "order=2026-01-02")[0], EXIT_OK)
        status = subprocess.run(["git", "-C", str(self.home / "repo"), "status", "--porcelain", "-uall"], capture_output=True, text=True, encoding="utf-8", check=True).stdout
        self.assertEqual(status, "")
        # The settings of a folder that is a repository itself are not changed.
        code, out, _ = self.run_kit("new", str(self.home / "repo"), "order=2026-01-02")
        self.assertEqual((code, (self.home / "repo" / ".gitignore").exists()), (EXIT_OK, False))
        self.assertIn("LOOK AT THIS", out)

    @unittest.skipUnless(sys.platform == "win32", "checks the Windows pipe encoding")
    def test_windows_pipes_use_utf8(self) -> None:
        code = "from fazan import run_cli; import sys; run_cli(lambda: (print(input()), print('— §', file=sys.stderr)))"
        run = subprocess.run([sys.executable, "-c", code], input="£ ñ 法\n".encode(), capture_output=True,
                             env={**os.environ, "PYTHONIOENCODING": "cp1252"}, check=True)
        self.assertEqual(run.stdout.decode("utf-8").splitlines(), ["£ ñ 法"])
        self.assertEqual(run.stderr.decode("utf-8").splitlines(), ["— §"])

    def test_the_claude_plugin_holds_no_code_and_has_the_version_of_the_tool(self) -> None:
        """Claude's directory takes the folder .agents and refuses code, symbolic links and steps that install a program in it."""
        root = Path(__file__).resolve().parent.parent
        plugin = json.loads((root / ".agents/.claude-plugin/plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin["version"], tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"])
        for path in (root / ".agents").rglob("*"):
            with self.subTest(path=path.name):
                self.assertFalse(path.is_symlink())
                if path.is_file() and path.name not in ("icon.png", "openai.yaml"):  # Codex reads that one: a name, and that only the user starts the skill
                    self.assertIn(path.suffix, {".md", ".json"})
                    self.assertNotRegex(path.read_text(encoding="utf-8"), r"uv tool install|uv run|pip install|curl -|fazan setup|install instructions")

    def test_legal_sources_skill_description_covers_other_countries(self) -> None:
        root = Path(__file__).resolve().parent.parent
        skill = (root / ".agents/skills/fazan-legal-sources/SKILL.md").read_text(encoding="utf-8")
        frontmatter = skill.split("---", 2)[1]
        desc = next(line.removeprefix("description:").strip() for line in frontmatter.splitlines() if line.startswith("description:"))
        self.assertLessEqual(len(desc), 1024)
        self.assertIn("other countries", desc.lower())
        for country in ("France", "Germany", "Italy"):
            self.assertIn(country, desc)


if __name__ == "__main__":
    unittest.main()
