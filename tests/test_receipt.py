"""The receipt of a saved file: short, and nothing unusual may be missing from it."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import fazan
from fazan import _http, receipt

USUAL = {
    "path": "/case/sources/act.md", "kind": "law", "source_url": "https://law.example/data", "citation_url": "https://law.example/act", "retrieved_at": _http.now_iso(),
    "sha256": "ab", "source_sha256": "cd", "bytes": 10, "version_or_as_of": "2024-01-01", "jurisdiction": "XX", "id": "2024/1", "language": "en", "official": True, "identity": "confirmed",
    "act_status": "in_force", "gaps": [], "unmerged_changes": [], "credit": "Office",
}


class Receipt(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(receipt.said.clear)
        receipt.said.clear()

    def test_what_is_as_usual_is_short(self) -> None:
        self.assertEqual(receipt.short(USUAL), {k: USUAL[k] for k in ("path", "act_status", "version_or_as_of", "id", "language", "citation_url")})

    def test_every_value_that_is_not_as_usual_is_shown(self) -> None:
        for key, value in {"official": False, "identity": "unconfirmed", "act_status": "repealed", "jurisdiction": None, "consolidated": False, "gaps": ["no list of changes"],
                           "unmerged_changes": ["2025/7"], "language_fallback": "fr", "requested_as_of": "2023-01-01", "blocks_undated": 2, "blocks_removed": 1, "vigencia_agotada": "S",
                           "fecha_derogacion": "20250101", "estado_consolidacion": "Desactualizado", "blocks_included": 0, "certificate_list": "/etc/own.pem", "kind": "comparison"}.items():
            with self.subTest(key):
                self.assertEqual(receipt.short({**USUAL, key: value})[key], value)

    def test_a_field_that_nobody_named_is_shown(self) -> None:
        self.assertEqual(receipt.short({**USUAL, "new_kind_of_doubt": False})["new_kind_of_doubt"], False)

    def test_a_text_with_no_later_changes_in_it(self) -> None:
        self.assertIs(receipt.short({**USUAL, "version_or_as_of": "base_act_as_published", "amended": True})["amended"], True)
        self.assertIsNone(receipt.short({**USUAL, "requested_as_of": "2023-01-01", "amended": None}).get("amended", "left out"))

    def test_only_corrigenda_that_the_text_lacks(self) -> None:
        held, missing = {"id": "R(01)", "listed_in_text": True}, {"id": "R(02)", "listed_in_text": False}
        self.assertNotIn("corrigenda", receipt.short({**USUAL, "corrigenda": [held]}))
        self.assertEqual(receipt.short({**USUAL, "corrigenda": [held, missing]})["corrigenda"], [missing])

    def test_an_older_copy_tells_its_day(self) -> None:
        self.assertEqual(receipt.short({**USUAL, "retrieved_at": "2024-05-05T00:00:00Z"})["retrieved_at"], "2024-05-05T00:00:00Z")

    def test_the_last_line_alone_tells_of_every_warning(self) -> None:
        record = {**USUAL, "gaps": ["no list of changes"]}
        for line in ("[law] WARNING: 1: OPEN POINT: no list of changes", "[law] WARNING: 1: not in force yet", "[law] saved 1 file"):
            receipt.note(line)
        with mock.patch.object(receipt, "one_screen", lambda: True):
            seen = receipt.short(record)
        self.assertEqual(seen["warnings_above"], ["1: OPEN POINT: no list of changes", "1: not in force yet"])
        self.assertNotIn("gaps", seen)
        for line in ("[law] WARNING: 1: OPEN POINT: no list of changes", "[law] WARNING: 1: not in force yet"):
            receipt.note(line)
        with mock.patch.object(receipt, "one_screen", lambda: False):
            elsewhere = receipt.short(record)
        self.assertEqual((elsewhere["gaps"], elsewhere["warnings"]), (["no list of changes"], ["[law] WARNING: 1: not in force yet"]))
        self.assertNotIn("warnings", receipt.short(USUAL), "each warning goes with one receipt")

    def test_a_long_warning_above_is_named_by_its_first_words(self) -> None:
        receipt.note("[law] WARNING: 2024/1: NOT THE WORDING OF 2021-01-01: " + "words " * 60)
        with mock.patch.object(receipt, "one_screen", lambda: True):
            [told] = receipt.short(USUAL)["warnings_above"]
        self.assertTrue(told.startswith("NOT THE WORDING OF 2021-01-01: words") and told.endswith("...") and len(told) < 120, told)

    def test_an_open_point_that_nobody_printed_stays_on_one_screen_too(self) -> None:
        with mock.patch.object(receipt, "one_screen", lambda: True):
            self.assertEqual(receipt.short({**USUAL, "gaps": ["no list of changes"]})["gaps"], ["no list of changes"])

    def test_one_screen(self) -> None:
        with tempfile.TemporaryDirectory() as folder, open(f"{folder}/a", "w") as a, open(f"{folder}/b", "w") as b:
            for err, same in ((a, True), (b, False)):
                with contextlib.redirect_stdout(a), contextlib.redirect_stderr(err):
                    self.assertIs(receipt.one_screen(), same)


class Printed(unittest.TestCase):
    def run_it(self, *typed: str) -> tuple[dict[str, object], dict[str, object]]:
        """(the last line printed, the line of the manifest)"""
        def save() -> None:
            _http.info("WARNING: the text can be old")
            _http.write_artifact(Path(self.dir) / "sources", "act.md", b"words", kind="law", source_url="https://law.example/data", retrieved_at=_http.now_iso(), citation_url="https://law.example/act",
                                 extra={"official": False, "jurisdiction": "xx", "act_status": "in_force"})

        out = io.StringIO()
        with mock.patch("sys.argv", ["law", "xx", "text", "1", *typed]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            fazan.run_cli(save)
        return json.loads(out.getvalue().splitlines()[-1]), json.loads((Path(self.dir) / "sources" / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[-1])

    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.dir = held.name

    def test_the_manifest_holds_all_and_the_screen_the_receipt(self) -> None:
        shown, stored = self.run_it()
        self.assertEqual((Path(str(shown["path"])).name, shown["official"], shown["warnings"]), ("act.md", False, ["[tool] WARNING: the text can be old"]))
        self.assertNotIn("sha256", shown)
        self.assertTrue({"sha256", "bytes", "source_url", "retrieved_at"} <= set(stored))

    def test_json_prints_the_full_record_and_is_no_part_of_the_question(self) -> None:
        shown, stored = self.run_it("--json")
        self.assertTrue({"sha256", "bytes", "source_url", "retrieved_at"} <= set(shown))
        self.assertEqual(stored["command"], ["law", "xx", "text", "1"])

    def test_a_warning_of_an_earlier_run_is_not_told_again(self) -> None:
        receipt.note("[law] WARNING: of another act")
        self.assertEqual(self.run_it()[0]["warnings"], ["[tool] WARNING: the text can be old"])

    def test_every_command_that_saves_has_the_flag(self) -> None:
        from fazan import law
        for argv in (["boe", "text", "BOE-A-2010-1"], ["boe", "applicable", "BOE-A-2010-1", "--event", "day=2020-01-01"], ["eu", "text", "32010L0001"], ["uk", "text", "ukpga/2010/1"]):
            self.assertTrue(law.build_parser().parse_args([*argv, "--out", os.curdir, "--json"]).json, argv)


if __name__ == "__main__":
    unittest.main()
