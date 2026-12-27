"""The optional key of the BLS in `fazan stats`: what it opens, and that it is never shown or kept."""
from __future__ import annotations

import os
from pathlib import Path
import unittest
from unittest import mock

import httpx

from fazan import _http, doctor, stats_national
from tests.test_stats_sources import Case

KEY = "invented-key-778899"


class BlsKeyTest(Case):
    def data(self, answer: object, *argv: str, key: str = KEY):
        with mock.patch.dict(os.environ, {stats_national.BLS_KEY: key}):
            return self.run_stats({"publicAPI/v2" if key else "publicAPI/v1": answer}, "bls", "data", "CUUR01", "--out", self.out, *(argv or ("--since", "2007", "--until", "2026")))

    def good(self) -> dict:
        return {"status": "REQUEST_SUCCEEDED", "message": [], "Results": {"series": [{"seriesID": "CUUR01", "data": [{"year": str(y), "period": "A01", "value": "1"} for y in range(2007, 2027)]}]}}

    def test_twenty_years(self) -> None:
        code, (r,), err = self.data(self.good())
        self.assertEqual((code, r["complete"], r["rows"]), (0, True, 20), err)
        how = self.asked[0][1]
        self.assertEqual((how["json_body"]["registrationkey"], how["quota"], how["ttl_s"]), (KEY, (500, 86400.0), 0))
        self.assertNotIn(KEY, str(r) + err + self.saved(r) + (Path(self.out) / "manifest.jsonl").read_text())
        self.assertEqual(self.data(self.good(), "--since", "2006", "--until", "2026")[0], _http.EXIT_USAGE)

    def test_without_a_key_the_way_to_one_is_named(self) -> None:
        code, _, err = self.data({}, key="")
        self.assertEqual((code, self.asked), (_http.EXIT_USAGE, []))
        self.assertIn(stats_national.BLS_GET_KEY, err)

    def test_refused_key_is_not_repeated(self) -> None:
        said = {"status": "REQUEST_NOT_PROCESSED", "message": [f"The key:{KEY} provided by the User is invalid."], "Results": {}}
        for answer in (said, (400, said), (403, f"<p>{KEY}</p>")):
            code, records, err = self.data(answer)
            self.assertIn(code, (_http.EXIT_CREDS, _http.EXIT_UPSTREAM))
            self.assertEqual(records, [])
            self.assertNotIn(KEY, err)
        self.assertEqual(self.data(said)[0], _http.EXIT_CREDS)

    def test_nothing_with_the_key_is_kept_on_the_disk(self) -> None:
        real = httpx.Client
        body = {"status": "REQUEST_NOT_PROCESSED", "message": [f"The key:{KEY} is invalid."]}
        with mock.patch.object(_http, "make_client", lambda **k: real(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body)))), \
             mock.patch.dict(os.environ, {stats_national.BLS_KEY: KEY}), mock.patch("sys.stderr"), self.assertRaises(SystemExit) as stop:
            from fazan import stats
            a = stats.build_parser().parse_args(["bls", "data", "CUUR01", "--since", "2026", "--until", "2026", "--out", self.out])
            a.fn(a)
        self.assertEqual(stop.exception.code, _http.EXIT_CREDS)
        self.assertFalse([p for p in Path(self.out).rglob("*") if p.is_file() and KEY.encode() in p.read_bytes()])

    def test_doctor_names_the_variable_only(self) -> None:
        with mock.patch.dict(os.environ, {stats_national.BLS_KEY: KEY}):
            found = [f for f in doctor._keys() if stats_national.BLS_KEY in f[2]]
        self.assertEqual([f[1] for f in found], ["OK"])
        self.assertNotIn(KEY, str(found))


if __name__ == "__main__":
    unittest.main()
