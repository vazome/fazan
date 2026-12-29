"""What a saved law text says on the changes that it does not hold, from the command to the checker."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from fazan import _http, evidence, recheck, stored
from fazan.applicable import gap_id
from fazan.stored import completeness
from tests import test_mc, test_no, test_pl

WORDS = "The hirer shall state the full price before the contract is made."
LATE = "the file of the source is of 2026-12-20: a change that started after that day is not in it"
BODY = f"# Bicycle Hire Act\n\n---\n\n### s2 — s. 2: Price [text of the act on 20261225]\n{WORDS}\n"


class TheRecordOfAText(unittest.TestCase):
    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.dir = Path(held.name)
        for patch in (mock.patch("fazan._law._today8", lambda: "20261225"), mock.patch("os.getcwd", lambda: str(self.dir))):
            patch.start()
            self.addCleanup(patch.stop)

    def save(self, **said: object) -> dict[str, object]:
        record = {"file": "a.md", "sha256": stored.hashlib.sha256(BODY.encode()).hexdigest(), "kind": "law", "id": "ie/act/2020/7", "jurisdiction": "ie", "official": True, "act_status": "in_force", "version_or_as_of": "20261225", "retrieved_at": "2026-12-25T00:00:00Z", "source_url": "https://revisedacts.lawreform.ie/x", **said}
        (self.dir / "a.md").write_text(BODY, encoding="utf-8")
        (self.dir / "manifest.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")
        return record

    def check(self, more: str = "") -> str:
        (self.dir / "answer.md").write_text(f'"{WORDS}" [s. 2](a.md#today).{more}\n', encoding="utf-8")
        report = evidence.verify(self.dir / "answer.md", {}, general=True)
        return " ".join([report["result"], *(p["problem"] for p in report["problems"])])

    def test_four_things_are_told_apart(self) -> None:
        self.save(**completeness())
        self.assertEqual(self.check(), "passed")
        self.save(**completeness(["Act 9 of 2026"]))
        self.assertIn("quote the act that made them (Act 9 of 2026)", self.check())
        self.save(**completeness(failed=True))
        self.assertIn("Fetch it again", self.check())
        self.save(**completeness(may_lack=[LATE]))
        self.assertIn(f"may lack a change: {LATE}. Say so in the answer, with a link to `a.md#{gap_id(LATE)}`", self.check())
        self.assertEqual(self.check(f" The source is some days behind [open point](a.md#{gap_id(LATE)})."), "passed")

    def test_a_link_cannot_close_what_blocks(self) -> None:
        told = f" The source is some days behind [open point](a.md#{gap_id(LATE)})."
        for said in (completeness(["Act 9 of 2026"], may_lack=[LATE]), completeness(may_lack=[LATE], failed=True), {"unmerged_changes": None}, {}, {"unmerged_changes": ["Act 9 of 2026"], "may_lack": [LATE]}):
            with self.subTest(said):
                self.save(**said)
                self.assertTrue(self.check(told).startswith("blocked"))
        self.save(**completeness(may_lack=[LATE, "another"]))
        self.assertIn("may lack a change: another", self.check(told), "each one is told")

    def test_older_records_are_read_as_before(self) -> None:
        self.save(unmerged_changes=[])
        self.assertEqual(self.check(), "passed")
        self.save(unmerged_changes=None, gaps=[LATE])
        self.assertIn("Fetch it again", self.check(f" It is behind [open point](a.md#{gap_id(LATE)})."))

    def test_a_record_without_the_time_of_the_download_is_a_problem_and_no_crash(self) -> None:
        self.save(unmerged_changes=[], retrieved_at=None)
        self.assertIn("does not say when it was read: fetch it again", self.check())

    def test_no_file_is_saved_without_the_time_of_the_download(self) -> None:
        with self.assertRaisesRegex(ValueError, "does not say when the source was read"):
            _http.write_artifact(str(self.dir / "new"), "b.md", BODY, kind="law", source_url="https://revisedacts.lawreform.ie/x", retrieved_at=None, citation_url="x", version_or_as_of="20261225", extra={"id": "ie/act/2020/7", "jurisdiction": "ie", "official": True, "act_status": "in_force", "unmerged_changes": []})  # type: ignore[arg-type]
        self.assertFalse((self.dir / "new" / "b.md").exists())

    def test_a_recheck_tells_a_new_delay_and_no_old_one(self) -> None:
        fresh = self.dir / "fresh"
        fresh.mkdir()
        (fresh / "a.md").write_text(BODY, encoding="utf-8")

        def again(record: dict[str, object], **said: object) -> str:
            row = {**record, **said, "path": str(fresh / "a.md")}
            with mock.patch.object(recheck, "_fetch_again", return_value=_http.Call([row])):
                return str(recheck._compare(record, [WORDS], BODY.partition("---\n")[2], str(fresh)))

        behind = self.save(command=["law", "ie", "text", "x"], **completeness(may_lack=[LATE]))
        self.assertNotIn("may lack", again(behind))
        whole = self.save(command=["law", "ie", "text", "x"], **completeness())
        self.assertIn(f"may lack a change: {LATE}", again(whole, **completeness(may_lack=[LATE])))


class Norway(test_no.Norway):
    """A change that was passed and has no day of its start (`one_text`)."""

    def test_a_text_with_an_undated_change_needs_it_told(self) -> None:
        record, _ = self.run_law("text", self.act, "--article", "1-4")
        self.assertIsNone(record["unmerged_changes"])
        points = [g for g in record["may_lack"] if "gives no day for its start" in g]
        self.assertEqual(len(points), 1)
        link = f"[§ 1-4]({self.file(record)}#today)"
        self.assertIn(gap_id(points[0]), self.general(f"{link}."))
        told = " ".join(f"Not looked into [open point]({self.file(record)}#{gap_id(g)})." for g in record["may_lack"])
        self.assertNotIn("may lack", self.general(f"{link}. {told}"))


class Monaco(test_mc.Monaco):
    """A site that says it is some days behind (`dated_text`)."""

    def test_a_text_of_a_late_site_needs_the_delay_told(self) -> None:
        for day, lacking, usable in (("2026-12-25", False, True), ("2026-12-11", True, True), ("2026-11-20", True, False)):
            self.site[f"{test_mc.mc.SITE}/info.txt"] = json.dumps({"jo": {"joDate": day}}).encode()
            record, _ = self.run_law("text", self.act, "--article", "2")
            with self.subTest(day):
                quote = f"“{test_mc.NEW}” [Article 2]({self.file(record)}#today)."
                self.assertEqual(self.general(quote).startswith("passed"), not lacking)
                told = " ".join(f"It is behind [open point]({self.file(record)}#{gap_id(g)})." for g in record.get("may_lack", []))
                self.assertEqual(self.general(f"{quote} {told}").startswith("passed"), usable)


class Poland(test_pl.Poland):
    def test_an_act_before_its_start_is_saved_with_the_time_of_the_download(self) -> None:
        record, _ = self.run_law("text", self.act, "--article", "2", "--as-of", "1990-01-01")
        self.assertEqual(record["act_status"], "not_yet_in_force")
        self.assertRegex(str(record["retrieved_at"]), r"^20\d\d-\d\d-\d\dT")
        self.assertIn("blocked", self.general(f"[Art. 2]({self.file(record)}#today)."))


def load_tests(loader: unittest.TestLoader, _tests: unittest.TestSuite, _pattern: object) -> unittest.TestSuite:
    """Only the tests written here: the classes of the countries bring their own along."""
    here = (TheRecordOfAText, Norway, Monaco, Poland)
    return unittest.TestSuite(c(name) for c in here for name in vars(c) if name.startswith("test"))


if __name__ == "__main__":
    unittest.main()
