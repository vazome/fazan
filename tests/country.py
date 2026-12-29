"""What the tests of a country share: a small invented site, the commands run on it, and an answer checked against what they saved."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import tempfile
from typing import Any
import unittest
from unittest import mock

from fazan import evidence, law
from fazan._http import RETRIEVED_AT
from fazan.applicable import gap_id

TODAY = "20261225"


class CountryCase(unittest.TestCase):
    """`module` is the module of the country and `site` its pages, by address. A test reads `asked` for what was fetched."""

    module: object
    act: str
    article: str
    place = ""  # "au-qld", when the module reads several regions

    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.dir = Path(held.name)
        self.site: dict[str, bytes] = {}
        self.asked: list[str] = []
        code = self.module.__name__.rpartition(".")[2]
        self.code = self.place or code
        for patch in (mock.patch.object(self.module, "cached_get", self.get), mock.patch("fazan._law._today8", lambda: TODAY), mock.patch("os.getcwd", lambda: str(self.dir))):
            patch.start()
            self.addCleanup(patch.stop)

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        """An address is asked for with its parameters behind it, in the order they were given."""
        params = how.get("params") or {}
        address = url + ("?" + "&".join(f"{k}={v}" for k, v in params.items()) if params else "")
        self.asked.append(address)
        body = self.site.get(address)
        return (200 if body is not None else 404), body or b"", {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, address

    def run_law(self, *args: str) -> tuple[dict[str, object], str]:
        """(the record, the saved file) of `fazan law <code> ...`."""
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.argv", ["law", self.code, *args, "--out", str(self.dir / "sources"), "--json"]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            law.main()
        self.said = err.getvalue()
        record = json.loads(out.getvalue().splitlines()[-1])
        return record, (self.dir / "sources" / Path(str(record["path"])).name).read_text(encoding="utf-8")

    def search(self, *args: str) -> list[dict[str, object]]:
        out = io.StringIO()
        with mock.patch("sys.argv", ["law", self.code, "search", *args]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            law.main()
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def compare(self, *days: str, article: str | None = None, act: str = "") -> tuple[dict[str, object], str]:
        """The days become the events day1, day2, ..."""
        return self.run_law("applicable", act or self.act, "--article", article or self.article, *(part for n, day in enumerate(days) for part in ("--event", f"day{n + 1}={day}")))

    def file(self, record: dict[str, object]) -> str:
        return f"sources/{Path(str(record['path'])).name}"

    def check(self, answer: str, *days: str) -> str:
        """"passed " or "blocked " and the reasons."""
        (self.dir / "answer.md").write_text(answer, encoding="utf-8")
        return self._told(evidence.verify(self.dir / "answer.md", {f"day{n + 1}": day.replace("-", "") for n, day in enumerate(days)}))

    def general(self, answer: str) -> str:
        """The same for an answer without dated facts."""
        (self.dir / "answer.md").write_text(answer, encoding="utf-8")
        return self._told(evidence.verify(self.dir / "answer.md", {}, general=True))

    def told(self, record: dict[str, object]) -> str:
        """The links by which an answer tells the open points."""
        return " ".join(f"This was not looked into [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])

    def _told(self, report: dict[str, Any]) -> str:
        return report["result"] + " " + " ".join(p["problem"] for p in report["problems"]) + "".join(report["dates_not_checked"])
