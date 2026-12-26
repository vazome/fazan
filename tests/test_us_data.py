"""Offline tests for fazan/us_data.py, on small invented sets in the form Socrata gives them."""
from __future__ import annotations

from pathlib import Path
import re
import unittest
from unittest import mock

import httpx

from fazan import _http, evidence, quotes, recheck, us_data
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase

PORTAL = "data.cityofnewyork.us"
KITES = "kite-0001"
COLUMNS = [
    ("notice", "Notice", "number", "Number of the notice\n"), ("building", "Building No.", "text", "Number of the <b>building</b>"), ("status", "Status", "text", None), ("seen", "Seen", "calendar_date", "Day of the visit"),
    ("fine", "Fine", "number", None), ("order", "Order", "text", None), ("open", "Open", "checkbox", None), ("place", "Place", "point", None), ("shape", "Shape", "multipolygon", None), (":@computed_region_ab12", "Wards", "number", None),
]
ROWS = [
    {"notice": "501", "building": "K-77", "status": "V-ACTIVE", "seen": "2024-01-08T00:00:00.000", "fine": "12.50", "order": "FLY THE KITE\nLOWER", "open": True, "place": {"type": "Point", "coordinates": [-73.5, 40.10]}},
    {"notice": "502", "building": "K-77", "status": "V*-RESOLVED", "seen": "2024-01-08T00:00:00.000", "fine": "-1250"},
]


def view(**other: object) -> dict:
    columns = [{"fieldName": f, "name": n, "dataTypeName": t, **({"description": d} if d else {})} for f, n, t, d in COLUMNS]
    return {"id": KITES, "name": "Kite Notices", "assetType": "dataset", "viewType": "tabular", "attribution": "Department of Kites", "provenance": "official", "rowsUpdatedAt": 1700000000, "description": "Notices about\nkites.", "columns": columns, **other}


def found(set_id: str = KITES, domain: str = PORTAL, kind: str = "dataset", **meta: str) -> dict:
    return {"resource": {"id": set_id, "name": "Kite Notices", "type": kind, "attribution": "Department of Kites", "provenance": "official", "data_updated_at": "2026-11-05T01:02:03.000Z"}, "metadata": {"domain": domain, **meta}}


class DataCase(EsCase):
    def ask(self, *argv: str, about: object = None, rows: object = None, count: str = "0", results: object = None) -> tuple[int, list[dict], str]:
        def reply(given: object, usual: object) -> httpx.Response:
            return given if isinstance(given, httpx.Response) else httpx.Response(200, json=usual if given is None else given)

        def serve(request: httpx.Request) -> httpx.Response:
            if request.url.host == "api.us.socrata.com":
                return reply(results, {"results": [found()], "resultSetSize": 1})
            if request.url.path.startswith("/api/views/"):
                return reply(about, view())
            self.assertEqual(request.url.path, f"/resource/{KITES}.json")
            self.assertLessEqual(int(request.url.params["$limit"]), us_data.MAX_ROWS + 1)
            self.assertTrue(request.url.params["$select"] and request.url.params["$where"])
            return httpx.Response(200, json=[{"n": count}]) if "count" in request.url.params["$select"] else reply(rows, ROWS)

        return self.run_cli(["us-data", *argv], serve)

    def rows(self, *where: str, limit: str = "50", **how: object) -> tuple[int, list[dict], str]:
        return self.ask("rows", KITES, "--portal", PORTAL, *(x for w in where for x in ("--where", w)), "--limit", limit, **how)

    def asked(self) -> str:
        return next(r.url.params["$where"] for r in self.requests if r.url.path.startswith("/resource/"))

    def fetched_rows(self) -> bool:
        return any(r.url.path.startswith("/resource/") for r in self.requests)

    def saved(self) -> Path:
        return next(self.out.glob("*.md"))


class TestSearch(DataCase):
    def test_every_question_names_its_portal(self) -> None:
        code, rows, err = self.ask("search", "kites", "--portal", PORTAL, "--portal", "https://data.ny.gov/", results={"results": [found(license="Public Domain"), found("othr-0001", "data.other.org")], "resultSetSize": 2})
        self.assertEqual([(r.url.params["domains"], r.url.params["search_context"]) for r in self.requests], [(PORTAL, PORTAL), ("data.ny.gov", "data.ny.gov")])
        self.assertEqual((code, [(r["id"], r["title"], r["publisher"], r["updated"], r["licence"], r["what"], r["portal"]) for r in rows]), (0, [(KITES, "Kite Notices", "Department of Kites", "2026-11-05", "Public Domain", "table", PORTAL)]), err)

    def test_a_licence_that_is_missing_is_told(self) -> None:
        self.assertEqual(self.ask("search", "kites", "--portal", PORTAL)[1][0]["licence"], "not stated")

    def test_nothing_found_and_a_failure_differ(self) -> None:
        self.assertEqual(self.ask("search", "kites", "--portal", PORTAL, results={"results": []})[0], EXIT_NOT_FOUND)
        self.assertEqual(self.ask("search", "kites", "--portal", PORTAL, results=httpx.Response(500, json={"error": "down"}))[0], EXIT_UPSTREAM)
        self.assertEqual(self.ask("search", "kites", "--portal", "data.nowhere.gov", results=httpx.Response(404, json={"error": "Domain not found"}))[0], EXIT_NOT_FOUND)

    def test_only_portals_of_us_governments(self) -> None:
        for name in ("data.example.com", "data.ny.gov.example.com", "data.ny.gov/evil", "user@data.ny.gov", "gov"):
            with self.subTest(name):
                self.assertEqual(self.ask("search", "kites", "--portal", name)[0], EXIT_USAGE)
                self.assertEqual(self.requests, [])


class TestShow(DataCase):
    def test_the_columns_come_with_their_meaning_and_no_rows(self) -> None:
        code, rows, err = self.ask("show", KITES, "--portal", PORTAL)
        self.assertEqual((code, rows[0]["about"], rows[0]["updated"], rows[0]["licence"]), (0, "Notices about kites.", "2023-11-14T22:13:20Z", "not stated"), err)
        self.assertEqual([(r["column"], r["meaning"]) for r in rows[1:4]], [("notice", "Number of the notice"), ("building", "Number of the building"), ("status", "not stated")])
        self.assertEqual([r["column"] for r in rows if r.get("where") is False], ["place"])
        self.assertFalse(self.fetched_rows())

    def test_a_map_a_file_and_a_link_are_not_fetched(self) -> None:
        for kind, view_type, word in (("map", "tabular", "map"), ("file", "blobby", "file"), ("href", "href", "link to another site")):
            with self.subTest(kind):
                about = view(assetType=kind, viewType=view_type, columns=[], modifyingViewUid="real-0001")
                code, rows, err = self.ask("show", KITES, "--portal", PORTAL, about=about)
                self.assertEqual((code, rows[0]["what"]), (0, word))
                self.assertIn("not fetched. Its rows are in the set real-0001", err)
                self.assertEqual(self.rows("building=K-77", about=about)[0], EXIT_NOT_FOUND)
                self.assertFalse(self.fetched_rows())

    def test_a_missing_set_and_a_strange_answer_differ(self) -> None:
        self.assertEqual(self.ask("show", KITES, "--portal", PORTAL, about=httpx.Response(404, json={"code": "not_found"}))[0], EXIT_NOT_FOUND)
        self.assertEqual(self.ask("show", KITES, "--portal", "data.other.gov", about=httpx.Response(404, text="<html>no"))[0], EXIT_UPSTREAM)
        self.assertEqual(self.ask("show", KITES, "--portal", PORTAL, about=view(id="othr-0001"))[0], EXIT_UPSTREAM)
        self.assertEqual(self.ask("show", "../etc", "--portal", PORTAL)[0], EXIT_USAGE)


class TestRows(DataCase):
    def test_the_rows_are_saved_as_a_record_and_no_law(self) -> None:
        code, (r,), err = self.rows("building=K-77", "seen=2024-01-08")
        self.assertEqual((code, r["kind"], r["official"], r["jurisdiction"], r["portal"], r["dataset"]), (0, "document", True, "us", PORTAL, KITES), err)
        self.assertEqual((r["question"], r["rows_found"], r["rows_printed"], r["more_rows"], r["set_updated"], r["licence"]), ('building = "K-77" and seen = "2024-01-08"', 2, 2, False, "2023-11-14T22:13:20Z", "not stated"))
        self.assertRegex(r["version_or_as_of"], r"^\d{8}$")
        text = self.saved().read_text(encoding="utf-8")
        for line in (
            "- **Licence:** not stated", "- **Set last updated:** 2023-11-14T22:13:20Z", "- **Columns left out:** shape", 'Question: building = "K-77" and seen = "2024-01-08"', "Rows found: 2", "### Row 2 of 2",
            "seen: 2024-01-08T00:00:00.000", "fine: 12.50", "fine: -1250", "order: FLY THE KITE LOWER", "order: [no value]", "open: true", 'place: {"type": "Point", "coordinates": [-73.5, 40.1]}',
        ):
            self.assertIn(line, text.splitlines())
        self.assertRegex(text, r"- \*\*Asked on:\*\* \d{4}-\d\d-\d\d\n")

    def test_a_number_keeps_the_digits_of_the_source(self) -> None:
        self.rows("building=K-77", rows=httpx.Response(200, text='[{"notice":501,"building":"K-77","fine":12.500}]'))
        self.assertIn("\nfine: 12.500\n", self.saved().read_text(encoding="utf-8"))

    def test_a_condition_and_a_low_limit_are_needed(self) -> None:
        self.assertEqual(self.ask("rows", KITES, "--portal", PORTAL)[0], EXIT_USAGE)
        for limit in ("0", "201", "-1"):
            self.assertEqual(self.rows("building=K-77", limit=limit)[0], EXIT_USAGE)
        for where in ("building", "building=", "=K-77", "nothing=1", "shape=1", "place=1", ":@computed_region_ab12=1", "fine=1 OR 1=1", "fine=²", "seen=2024-02-30", "seen=2024", "open=yes", "building=K\n77"):
            with self.subTest(where):
                self.assertEqual(self.rows(where)[0], EXIT_USAGE)
                self.assertFalse(self.fetched_rows())
        self.assertEqual(self.rows("building=K-77", "Building No.=K-78")[0], EXIT_USAGE)

    def test_a_value_cannot_leave_its_quotation_marks(self) -> None:
        evil = "x' OR 'a'='a"
        code, (r,), _ = self.rows(f"building={evil}", rows=[])
        self.assertEqual((code, self.asked(), r["rows_found"]), (0, "`building` = 'x'' OR ''a''=''a'", 0))
        self.rows("building=x\\' OR 1=1 --", rows=[])
        self.assertEqual(self.asked(), "`building` = 'x\\'' OR 1=1 --'")
        self.assertEqual(self.rows("building` = '' OR `building=K-77")[0], EXIT_USAGE)
        hostile = view(columns=[{"fieldName": "a` = '' OR `b", "name": "Trap", "dataTypeName": "text"}, *view()["columns"]])
        self.assertEqual(self.rows("Trap=1", about=hostile)[0], EXIT_USAGE)
        self.rows("building=K-77", about=hostile)
        self.assertNotIn("OR", next(r.url.params["$select"] for r in self.requests if r.url.path.startswith("/resource/")))

    def test_each_type_is_asked_in_its_form(self) -> None:
        for where, soql in (("Notice=501", "`notice` = 501"), ("SEEN=2024-12-31", "`seen` >= '2024-12-31T00:00:00.000' AND `seen` < '2025-01-01T00:00:00.000'"), ("open=TRUE", "`open` = true")):
            self.rows(where, rows=[])
            self.assertEqual(self.asked(), soql)

    def test_rows_that_were_not_asked_for_are_refused(self) -> None:
        for where in ("building=K-78", "notice=501", "seen=2024-01-09", "open=true"):
            with self.subTest(where):
                self.assertEqual(self.rows(where)[0], EXIT_UPSTREAM)
                self.assertFalse(self.out.exists())

    def test_none_found_is_told_with_the_question(self) -> None:
        code, (r,), err = self.rows("building=K-99", rows=[])
        self.assertEqual((code, r["rows_found"]), (0, 0))
        for text in (err, self.saved().read_text(encoding="utf-8")):
            self.assertIn('No row was found for building = "K-99". That does not show that nothing happened', text)

    def test_more_rows_than_printed_are_counted(self) -> None:
        code, (r,), err = self.rows("building=K-77", limit="1", count="321")
        self.assertEqual((code, r["rows_found"], r["rows_printed"], r["more_rows"]), (0, 321, 1, True))
        self.assertIn("320 more rows fit the question", err)
        self.assertNotIn("502", self.saved().read_text(encoding="utf-8"))
        self.assertEqual(self.rows("building=K-77", limit="1", count="1")[0], EXIT_UPSTREAM)

    def test_two_questions_do_not_share_a_file(self) -> None:
        names = set()
        for value in ("K 77", "K/77", "K_77"):
            self.rows(f"building={value}", rows=[])
            names.add(self.saved().name)
        self.assertEqual(len(names), 3)

    def test_a_failure_is_not_an_empty_answer(self) -> None:
        for answer in (httpx.Response(400, json={"message": "no"}), httpx.Response(200, json={"error": True}), httpx.Response(200, text="<html>")):
            self.assertEqual(self.rows("building=K-77", rows=answer)[0], EXIT_UPSTREAM)
            self.assertFalse(self.out.exists())

    def test_a_large_answer_is_cut_off(self) -> None:
        read = []

        class Endless(httpx.SyncByteStream):
            def __iter__(self):
                for n in range(1000):
                    read.append(n)
                    yield b" " * 1_000_000

        code, _, err = self.rows("building=K-77", rows=httpx.Response(200, stream=Endless()))
        self.assertEqual((code, len(read)), (EXIT_UPSTREAM, 6))
        self.assertIn("more than 5 MB", err)
        self.assertFalse(self.out.exists())

    def test_a_set_of_a_user_of_the_portal_is_not_official(self) -> None:
        _, (r,), err = self.rows("building=K-77", about=view(provenance="community"))
        self.assertIs(r["official"], False)
        self.assertIn("does not mark this set as made by the authority", err)


class TestCheck(DataCase):
    def check(self, quote: str) -> dict:
        answer = self.out.parent / "answer.md"
        answer.write_text(f'The record says "{quote}" [Kite Notices](out/{self.saved().name}).\n', encoding="utf-8")
        return evidence.verify(answer, {"visit": "20240108"})

    def test_a_row_can_be_quoted_only_as_it_stands(self) -> None:
        self.rows("building=K-77")
        for quote in (
            "notice: 501 building: K-77 status: V-ACTIVE", "status: V*-RESOLVED seen: 2024-01-08T00:00:00.000 fine: -1250", "notice: 502 building: K-77 [...] fine: -1250 order: [no value]", "Rows found: 2 Rows printed: 2",
        ):
            with self.subTest(quote):
                self.assertEqual(self.check(quote)["problems"], [])
        for quote in (
            "notice: 501 building: K-77 status: V*-RESOLVED",  # the value of another row
            "notice: 501 building: K-77 [...] fine: -1250 order: [no value]",
            "notice: 503 building: K-77 status: V*-RESOLVED",  # a changed digit
            "status: V-ACTIVE seen: 2024-01-09T00:00:00.000",
            "seen: 2024-01-08T00:00:00.000 fine: 12",  # a value cut off
            "seen: 2024-01-08T00:00:00.000 fine: 12.5",
            "notice: 502 building: K-77 status: V",
            "notice: 502 building: K-77 status: V*",
            "1250 order: [no value] open: [no value]",
            "These are records of an authority, not law",  # Fazan's own words
        ):
            with self.subTest(quote):
                self.assertEqual(self.check(quote)["result"], "blocked")

    def test_the_rule_for_values_leaves_law_alone(self) -> None:
        law = "The fee under paragraph 5.1 is due within thirty days."
        self.assertEqual(quotes.locate(law, "The fee under paragraph 5"), 0)
        with self.assertRaises(quotes.Problem):
            quotes.locate(f"\n{us_data.passages.ROWS}\n{law}", "The fee under paragraph 5")

    def test_a_value_cannot_open_a_row_of_its_own(self) -> None:
        self.rows("building=K-77", rows=[{"notice": "501", "building": "K-77", "order": "a\n---\n### Row 9\u2028## x\x0b> [Fazan note, not law] b"}])
        body, _ = evidence.read_source(self.saved())
        self.assertIn("order: a --- ### Row 9 ## x > [Fazan note, not law] b", body.splitlines())
        self.assertEqual(len(re.findall(r"^### Row", body, re.M)), 1)

    def test_it_can_be_asked_again(self) -> None:
        _, (r,), _ = self.rows("building=K-77")
        again = recheck.fresh_command({**r, "command": ["law", "us-data", "rows", KITES, "--portal", PORTAL, "--where", "building=K-77", "--out", "x"]})
        self.assertEqual(again, ["law", "us-data", "rows", KITES, "--portal", PORTAL, "--where", "building=K-77"])


class TestLimitedDownload(unittest.TestCase):
    def test_the_usual_client_stops_too(self) -> None:
        client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=b"x" * 50)))
        self.assertEqual(_http._limited(client, "https://data.ny.gov/", 50, "law").content, b"x" * 50)
        with self.assertRaises(SystemExit) as stop, mock.patch("sys.stderr"):
            _http._limited(client, "https://data.ny.gov/", 49, "law")
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)


if __name__ == "__main__":
    unittest.main()
