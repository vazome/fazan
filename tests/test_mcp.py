"""`fazan mcp`: the messages of the protocol, and the commands behind its tools. No site is asked."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from fazan import kit, mcp

HERE = Path(tempfile.gettempdir())


def ask(method: str, **params: object) -> dict:
    return mcp.answer({"jsonrpc": "2.0", "id": 7, "method": method, "params": params}, HERE) or {}


class Protocol(unittest.TestCase):
    def test_clients_of_both_kinds_are_answered(self) -> None:
        old = ask("initialize", protocolVersion="2025-06-18", capabilities={})["result"]
        self.assertEqual((old["protocolVersion"], old["serverInfo"]["name"]), ("2025-06-18", "fazan"))
        self.assertEqual(ask("initialize", protocolVersion="1999-01-01")["result"]["protocolVersion"], mcp.LEGACY[0])
        new = ask("server/discover", _meta={"io.modelcontextprotocol/protocolVersion": "2026-07-28"})["result"]
        self.assertEqual((new["supportedVersions"], new["resultType"]), (["2026-07-28"], "complete"))
        refused = ask("tools/list", _meta={"io.modelcontextprotocol/protocolVersion": "1900-01-01"})["error"]
        self.assertEqual((refused["code"], refused["data"]["requested"]), (-32022, "1900-01-01"))
        self.assertEqual(ask("resources/list")["error"]["code"], -32601)
        self.assertIsNone(mcp.answer({"jsonrpc": "2.0", "method": "notifications/initialized"}, HERE))

    def test_each_tool_is_a_command_that_exists(self) -> None:
        calls = {"check_citations": {"text": "x"}, "law_on_dates": {"provisions": ["BOE-A-1994-26003 9"]}, "find_law": {"words": "arrendamientos"}, "what_changed": {"rules": ["LAU, art. 9"]}}
        self.assertEqual({t["name"] for t in ask("tools/list")["result"]["tools"]}, set(calls))
        for name, given in calls.items():
            words, _ = mcp.command(name, given)
            out = subprocess.run([sys.executable, "-m", "fazan.kit", words[0], "--help"], capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, name)

    def test_the_words_of_a_command(self) -> None:
        days = {"signed": "2019-02-10"}
        self.assertEqual(mcp.command("check_citations", {"text": "a letter", "days": days, "acts": {"the Act": "ukpga/1988/50"}}), (["audit", "-", "signed=2019-02-10", "--act", "the Act=ukpga/1988/50"], "a letter"))
        self.assertEqual(mcp.command("check_citations", {"file": "/x/letter.docx"}), (["audit", "/x/letter.docx"], None))
        self.assertEqual(mcp.command("law_on_dates", {"provisions": ["BOE-A-1994-26003 9 10", "32011L0083 9"], "days": days})[0], ["compare", "BOE-A-1994-26003", "9", "10", "32011L0083", "9", "signed=2019-02-10"])
        for law, words in {"BOE-A-1994-26003 disposición transitoria segunda, 9 bis": ["disposición transitoria segunda", "9", "bis"], "ukpga/2015/15 section 9 and schedule 2": ["9", "schedule 2"], "de/bgb § 573": ["573"], "32016R0679 art. 6, Annex I": ["6", "Annex I"], "BOE-A-1994-26003 dt2 a9": ["dt2", "a9"], "de/bgb": []}.items():
            self.assertEqual(mcp.command("law_on_dates", {"provisions": [law]})[0], ["compare", law.split()[0], *words])
        self.assertEqual(mcp.command("find_law", {"words": "consumer rights", "place": "EU"})[0], ["search", "--eu", "consumer", "rights"])
        self.assertEqual(mcp.command("find_law", {"words": "Mietrecht", "place": "de"})[0], ["search", "--in", "de", "Mietrecht"])

    def test_a_list_goes_to_the_standard_input(self) -> None:
        self.assertEqual(mcp.command("what_changed", {"rules": ["LAU, art. 9", "GDPR\n30(5)"], "since": "2026-01-01"}), (["watch", "-", "--since", "2026-01-01"], "LAU, art. 9\nGDPR 30(5)"))

    def test_a_call_that_is_wrong_is_told_and_not_run(self) -> None:
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("nothing may run")):
            for name, given in [("check_citations", {}), ("check_citations", {"text": "x", "file": "y"}), ("check_citations", {"file": "--folder=/etc"}), ("law_on_dates", {"provisions": ["--case=/etc"]}), ("law_on_dates", {"provisions": ["BOE-A-1994-26003 9 --case /etc"]}), ("law_on_dates", {}), ("find_law", {}), ("what_changed", {}), ("what_changed", {"rules": ["LAU 9"], "since": "--sources=/etc"}), ("rm", {})]:
                self.assertTrue(ask("tools/call", name=name, arguments=given)["result"]["isError"], (name, given))

    def test_a_fault_in_the_text_is_an_answer_and_a_dead_site_an_error(self) -> None:
        for code, said, wrong, why in ((kit.EXIT_OK, "all right", False, False), (kit.EXIT_BLOCKED, "1 wrong", False, False), (kit.EXIT_UPSTREAM, "one law read", False, True), (kit.EXIT_USAGE, "", True, True)):
            with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], code, said, "why")):
                told = ask("tools/call", name="check_citations", arguments={"text": "x"})["result"]
            self.assertEqual((told["isError"], "why" in told["content"][0]["text"]), (wrong, why), code)

    def test_lines_in_and_lines_out(self) -> None:
        given = "\n".join(['{"jsonrpc": "2.0", "id": 1, "method": "ping"}', "", "no json", "[]", '{"jsonrpc": "2.0", "method": "notifications/initialized"}', '{"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": null}']) + "\n"
        done = subprocess.run([sys.executable, "-m", "fazan.kit", "mcp"], input=given, capture_output=True, text=True, timeout=60)
        said = [json.loads(line) for line in done.stdout.splitlines()]
        self.assertEqual(sorted((s["id"] or 0, s.get("error", {}).get("code", 0)) for s in said), [(0, -32700), (0, -32600), (1, 0), (2, 0)])
        self.assertEqual(done.stderr, "")


if __name__ == "__main__":
    unittest.main()
