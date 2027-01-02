"""Offline tests for fazan/ted.py, on invented notices in the form TED's search API gives them."""
from __future__ import annotations

import json
from typing import Any
import unittest

import httpx

from fazan import evidence, recheck, ted
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase

UUID, PROCEDURE = "11111111-aaaa-4bbb-8ccc-000000000001", "22222222-aaaa-4bbb-8ccc-000000000002"


def old(number: str = "310700-2020", day: str = "2020-07-03+02:00", **more: Any) -> dict[str, Any]:
    """A notice in the form before eForms: few fields, and a title that TED made."""
    return {
        "publication-number": number, "publication-date": day, "form-type": "competition", "notice-type": "cn-standard", "official-language": ["SPA"], "buyer-name": {"spa": ["Ayuntamiento de Cometa"]}, "buyer-country": ["ESP"],
        "notice-title": {"eng": "Spain-Kitetown: Kites", "spa": "España-Cometa: Cometas"}, "classification-cpv": ["37411300"], "ojs-number": "127/2020", "deadline-receipt-request": ["2020-07-15T12:00:00+02:00"], **more,
    }


def new(number: str = "500100-2024", day: str = "2024-03-01Z", uuid: str = UUID, **more: Any) -> dict[str, Any]:
    return {
        **old(number, day), "ojs-number": "44/2024", "notice-identifier": uuid, "notice-version": 1, "procedure-identifier": PROCEDURE, "title-proc": {"spa": "Suministro de cometas"}, "deadline-receipt-request": ["2024-04-02T14:00:00+01:00"], **more,
    }


class TedCase(EsCase):
    def serve(self, notices: list[dict[str, Any]], cites: dict[str, list[str]] | None = None) -> Any:
        """A small TED that knows the conditions `text` asks for. `cites` tells which old notices a text names."""
        def fits(n: dict[str, Any], term: str) -> bool:
            field, sign, value = term.partition("~" if term.startswith("FT~") else "=")
            if field == "FT":
                return value.strip('"') in (cites or {}).get(n["publication-number"], [])
            held = n.get(field)
            self.assertIn(field, ("publication-number", "notice-identifier", "procedure-identifier", "change-notice-version-identifier", "modification-previous-notice-identifier"))
            return value in (held if isinstance(held, list) else [held])

        def answer(request: httpx.Request) -> httpx.Response:
            asked = json.loads(request.content)
            terms = asked["query"].partition(" SORT BY ")[0].split(" OR ")
            found = sorted((n for n in notices if any(fits(n, t) for t in terms)), key=lambda n: n["publication-date"], reverse=True)
            return httpx.Response(200, json={"notices": [{k: v for k, v in n.items() if k in (*asked["fields"], "links")} for n in found[: asked["limit"]]], "totalNoticeCount": len(found), "timedOut": False})

        return answer

    def text(self, number: str, *notices: dict[str, Any], cites: dict[str, list[str]] | None = None, more: tuple[str, ...] = ()) -> tuple[int, list[dict], str]:
        return self.run_cli(["ted", "text", number, *more], self.serve([*notices], cites))

    def search(self, *argv: str, rows: list[Any] | None = None, answer: httpx.Response | None = None, **told: Any) -> tuple[int, list[dict], str]:
        rows = [new()] if rows is None else rows
        return self.run_cli(["ted", "search", *argv], lambda _: answer or httpx.Response(200, json={"notices": rows, "totalNoticeCount": len(rows), "timedOut": False, **told}))

    def body(self, name: str) -> list[str]:
        return (self.out / f"TED_{name}.md").read_text(encoding="utf-8").splitlines()

    def query(self) -> str:
        return json.loads(self.requests[0].content)["query"]


class TestSearch(TedCase):
    def test_every_condition_reaches_ted(self) -> None:
        code, (r,), err = self.search('"cometas rojas" (viento) OR', "--country", "es", "--buyer", "Cometa", "--kind", "award", "--cpv", "37411-0", "--from", "2024-01-01", "--to", "2024-12-31")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.query(), 'FT~("cometas rojas" "viento" "OR") AND buyer-name~("Cometa") AND buyer-country=ESP AND classification-cpv=37411000 AND form-type=result AND publication-date>=20240101 AND publication-date<=20241231 SORT BY publication-date DESC')
        self.assertEqual((r["number"], r["published"], r["title"], r["language"], r["deadline"], r["fetch"]), ("500100-2024", "2024-03-01", "Suministro de cometas", "SPA", ["2024-04-02 14:00 (UTC+01:00)"], "fazan law ted text 500100-2024"))
        self.assertIn("below the EU thresholds", err)

    def test_a_bad_condition_is_not_sent(self) -> None:
        for argv in ([], ["()"], ["--kind", "award"], ["x", "--cpv", "kites"], ["x", "--country", "Spain"], ["x", "--from", "2024-02-30"], ["x", "--from", "2024-03-01", "--to", "2024-01-01"], ["x", "--limit", "51"]):
            with self.subTest(argv):
                self.assertEqual((self.search(*argv)[0], self.requests), (EXIT_USAGE, []))

    def test_a_failure_is_not_an_empty_result(self) -> None:
        nameless = {k: v for k, v in new().items() if k != "form-type"}
        for how in (
            {"rows": [], "totalNoticeCount": 4}, {"rows": [], "timedOut": True}, {"rows": [], "timedOut": None}, {"rows": [], "totalNoticeCount": None}, {"rows": [nameless]}, {"rows": ["x"]}, {"rows": [new(**{"buyer-country": ["FRA"]})]}, {"rows": [new(day="2023-12-31Z")]},
            {"answer": httpx.Response(202, text="")}, {"answer": httpx.Response(200, text="<html>human check")}, {"answer": httpx.Response(400, json={"message": "Syntax error"})}, {"answer": httpx.Response(200, json=[])},
        ):
            with self.subTest(str(how)[:80]):
                self.assertEqual(self.search("cometas", "--country", "ES", "--from", "2024-01-01", **how)[:2], (EXIT_UPSTREAM, []))
        code, _, err = self.search("cometas", rows=[])
        self.assertEqual(code, EXIT_NOT_FOUND)
        self.assertIn("does not show that there was no tender", err)
        unknown = httpx.Response(400, json={"message": "x", "error": {"type": "QUERY_UNSUPPORTED_FIELD_VALUE", "fieldName": "buyer-country", "fieldValue": "XYZ"}})
        self.assertEqual(self.search("--country", "XYZ", answer=unknown)[0], EXIT_USAGE)


class TestText(TedCase):
    def test_a_call_names_its_later_correction_and_the_award(self) -> None:
        fix = new("500200-2024", "2024-03-20+01:00", UUID.replace("0001", "0009"), **{"change-notice-version-identifier": f"{UUID}-01", "deadline-receipt-request": ["2024-04-16T14:00:00+02:00"]})
        award = new("600300-2024", "2024-09-01Z", UUID.replace("0001", "0008"), **{"form-type": "result", "notice-type": "can-standard"})
        code, (r,), err = self.text("500100-2024", new(), fix, award, old())
        self.assertEqual((code, r["other_notices"], r["changed_by"], r["version_or_as_of"]), (0, ["500200-2024", "600300-2024"], ["500200-2024"], "20240301"), err)
        self.assertIn("WARNING: Later notices on this procedure change or cancel an earlier one: 500200-2024 of 2024-03-20", err)
        body = self.body("500100-2024")
        for line in ("deadline for tenders or requests to take part: 2024-04-02 14:00 (UTC+01:00)", "deadline for tenders or requests to take part: 2024-04-16 14:00 (UTC+02:00)", "link: changes or cancels this notice", "link: same procedure"):
            self.assertIn(line, body)
        self.assertEqual(self.text("600300-2024", new(), fix, award)[1][0]["changed_by"], [])  # what came before the award is told, and is no change of it
        self.assertEqual(self.text("500200-2024", new(), fix)[1][0]["changed_by"], [])

    def test_an_old_call_finds_the_eforms_notice_that_changes_it_and_what_followed(self) -> None:
        fix = new(**{"change-notice-version-identifier": "310700-2020"})
        award = new("600300-2024", "2024-09-01Z", UUID.replace("0001", "0008"), **{"form-type": "result"})
        _, (r,), err = self.text("2020/S 127-310700", old(), fix, award)
        self.assertEqual((r["id"], r["other_notices"], r["changed_by"]), ("310700-2020", ["500100-2024", "600300-2024"], ["500100-2024"]), err)
        self.assertEqual(self.text("600300-2024", old(), fix, award)[1][0]["other_notices"], ["310700-2020", "500100-2024"])

    def test_old_notices_find_each_other_by_the_old_way_to_cite(self) -> None:
        corrected = old("400001-2020", "2020-08-01+02:00", **{"form-type": "change", "notice-type": "corr", "ojs-number": "148/2020"})
        other = old("500001-2020", "2020-09-01+02:00", **{"ojs-number": "170/2020"})
        cites = {"400001-2020": ["2020/S 127-310700"], "500001-2020": ["2020/S 148-400001"]}
        _, (r,), err = self.text("310700-2020", old(), corrected, other, cites=cites)
        self.assertEqual((r["other_notices"], r["changed_by"]), (["400001-2020"], ["400001-2020"]))  # who only cites a notice may belong elsewhere: its links are not followed
        self.assertIn("before eForms", err)
        self.assertIn("title made by TED from the country and the subject: España-Cometa: Cometas", self.body("310700-2020"))

    def test_the_hour_of_an_old_notice_is_local(self) -> None:
        self.text("310700-2020", old())
        self.assertIn("deadline for tenders or requests to take part: 2020-07-15 12:00 (local time; TED's service adds UTC+02:00)", self.body("310700-2020"))
        self.assertTrue(any("do not reckon with it" in line for line in self.body("310700-2020")))
        for given, shown in (("2024-04-02T09:30:00Z", "2024-04-02 09:30 (UTC)"), ("2024-04-02T09:30:00", "2024-04-02 09:30 (time zone unstated)"), ("2024-04-02+02:00", "2024-04-02 (time unstated)"), ("soon", "soon")):
            self.assertEqual(ted._clock(given), shown)

    def test_a_day_and_its_time_are_joined_only_when_they_belong_together(self) -> None:
        field = "deadline-receipt-tender-{}-lot"
        self.text("500100-2024", new(**{field.format("date"): ["2024-04-02+01:00", "2024-04-03+01:00"], field.format("time"): ["14:00:00+01:00", "15:00:00+01:00"]}))
        self.assertIn("deadline for tenders: 2024-04-02 14:00 (UTC+01:00); 2024-04-03 15:00 (UTC+01:00)", self.body("500100-2024"))
        self.text("500100-2024", new(**{field.format("date"): ["2024-04-02+01:00", "2024-04-03+01:00"], field.format("time"): ["14:00:00+01:00"]}))
        self.assertIn("deadline for tenders: 2024-04-02; 2024-04-03", self.body("500100-2024"))
        self.assertIn("deadline for tenders, times without their day: 14:00:00+01:00", self.body("500100-2024"))

    def test_a_value_has_its_own_currency_or_says_that_it_is_not_clear(self) -> None:
        for values, units, shown in ((["1200.50", "7"], ["EUR", "SEK"], "1200.50 EUR; 7 SEK"), (["1", "2", "3"], ["EUR", "EUR"], "1 EUR; 2 EUR; 3 EUR"), (["1", "2", "3"], ["EUR", "SEK"], "1 (currency not clear: EUR, SEK); 2 (currency not clear: EUR, SEK); 3 (currency not clear: EUR, SEK)"), (["5"], [], "5 (currency not clear: none given)")):
            with self.subTest(shown):
                self.text("500100-2024", new(**{"estimated-value-lot": values, "estimated-value-cur-lot": units}))
                self.assertIn(f"estimated value of the lots: {shown}", self.body("500100-2024"))

    def test_the_text_comes_in_the_language_it_was_written_in(self) -> None:
        both = new(**{"official-language": ["NLD", "FRA"], "title-proc": {"fra": "Cerfs-volants", "nld": "Vliegers"}, "description-proc": {"fra": "Texte"}})
        _, (r,), _ = self.text("500100-2024", both)
        self.assertEqual((r["text_language"], r["title"]), ("NLD", "Vliegers"))
        body = self.body("500100-2024")
        self.assertIn("description: [FRA] Texte", body)
        self.assertTrue(any("also written in FRA" in line for line in body))
        self.assertEqual(self.text("500100-2024", both, more=("--lang", "fra"))[1][0]["title"], "Cerfs-volants")
        self.assertTrue((self.out / "TED_500100-2024_FRA.md").is_file())
        code, rows, err = self.text("500100-2024", both, more=("--lang", "ENG"))
        self.assertEqual((code, rows), (EXIT_USAGE, []))
        self.assertIn("NLD, FRA", err)

    def test_no_contact_data_is_asked_for_or_printed(self) -> None:
        told = "Preguntas a ana.volar@cometa.example o al teléfono 915 55 01 23 o +34 915 550 124. Lote de 1.200.000 cometas, CPV 37411300, expediente 2024/000123456789"
        self.text("500100-2024", new(**{"description-proc": {"spa": told}, "winner-name": {"spa": ["Ana Volar"]}, "organisation-email-buyer": ["ana.volar@cometa.example"]}))
        body = "\n".join(self.body("500100-2024"))
        self.assertIn("description: Preguntas a [mail address left out] o al [phone number left out] o [phone number left out]. Lote de 1.200.000 cometas, CPV 37411300, expediente 2024/000123456789", body)
        self.assertNotIn("Ana Volar", body)
        for request in self.requests:
            for field in json.loads(request.content)["fields"]:
                self.assertNotRegex(field, r"mail|tel\b|-tel-|fax|contact|person|street|winner-name|tenderer")

    def test_a_link_is_one_of_ted(self) -> None:
        self.assertEqual(self.text("500100-2024", new(links={"html": {"SPA": "https://ted.europa.eu/es/notice/-/detail/500100-2024"}}))[1][0]["citation_url"], "https://ted.europa.eu/es/notice/-/detail/500100-2024")
        self.assertEqual(self.text("500100-2024", new(links={"html": {"SPA": "https://kites.example/x"}}))[1][0]["citation_url"], "https://ted.europa.eu/en/notice/-/detail/500100-2024")

    def test_a_wrong_or_missing_notice_is_not_saved(self) -> None:
        for number, notices, wanted in (("500100-2024", [], EXIT_NOT_FOUND), ("kites", [], EXIT_USAGE), ("2020-07-03", [], EXIT_USAGE)):
            self.assertEqual((self.text(number, *notices)[:2], self.out.exists()), ((wanted, []), False))
        other = self.run_cli(["ted", "text", "500100-2024"], lambda _: httpx.Response(200, json={"notices": [old()], "totalNoticeCount": 1, "timedOut": False}))
        self.assertEqual((other[:2], self.out.exists()), ((EXIT_UPSTREAM, []), False))

    def test_a_failed_search_for_corrections_stops_the_command(self) -> None:
        answers = iter([httpx.Response(200, json={"notices": [new()], "totalNoticeCount": 1, "timedOut": False}), httpx.Response(200, json={"notices": [], "totalNoticeCount": 0, "timedOut": True})])
        self.assertEqual((self.run_cli(["ted", "text", "500100-2024"], lambda _: next(answers))[:2], self.out.exists()), ((EXIT_UPSTREAM, []), False))

    def test_the_check_tells_that_a_later_notice_exists(self) -> None:
        fix = new("500200-2024", "2024-03-20+01:00", UUID.replace("0001", "0009"), **{"change-notice-version-identifier": f"{UUID}-01"})
        self.text("500100-2024", new(**{"estimated-value-proc": "12.50", "estimated-value-cur-proc": "EUR"}), fix)
        answer = self.out.parent / "answer.md"
        for quote, result in (("deadline for tenders or requests to take part: 2024-04-02 14:00 (UTC+01:00)", "passed"), ("deadline for tenders or requests to take part: 2024-04-03 14:00", "blocked"), ("These are facts and no law. Only the notice on TED", "blocked")):
            answer.write_text(f'The notice says "{quote}" [notice](out/TED_500100-2024.md).\n', encoding="utf-8")
            told = evidence.verify(answer, {}, general=True)
            self.assertEqual(told["result"], result, told["problems"])
            self.assertTrue(any("500200-2024" in w for w in told["warnings"]))
        _, stored = evidence.read_source(self.out / "TED_500100-2024.md")
        self.assertEqual(recheck.fresh_command(stored), ["law", "ted", "text", "500100-2024"])


if __name__ == "__main__":
    unittest.main()
