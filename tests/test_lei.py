"""Offline tests for fazan/lei.py, on invented entities in the form GLEIF gives them."""
from __future__ import annotations

import copy
from typing import Any
import unittest

import httpx

from fazan import evidence, lei, recheck
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase


def number(stem: str) -> str:
    """An invented LEI with check digits that fit."""
    stem = stem.ljust(18, "0")
    return next(f"{stem}{n:02d}" for n in range(2, 99) if lei.is_lei(f"{stem}{n:02d}"))


KITES, PARENT, HEIR = number("KITES"), number("PARENT"), number("HEIR")


def record(of: str = KITES, name: str = "Cometas del Norte, S.L.", *, status: str = "ACTIVE", registration: str = "ISSUED", links: dict[str, str] | None = None, country: str = "ES", **entity: Any) -> dict[str, Any]:
    address = {"addressLines": ["Calle Cometa 1"], "city": "Kitetown", "region": "ES-MD", "country": country, "postalCode": "28001"}
    how = {"direct-parent": "relationship-record", "ultimate-parent": "reporting-exception"} if links is None else links
    return {"type": "lei-records", "id": of, "relationships": {k: {"links": {v: "https://api.gleif.org/x"}} for k, v in how.items()}, "attributes": {
        "lei": of,
        "entity": {
            "legalName": {"name": name, "language": "es"}, "otherNames": [{"name": "Volar, S.L.", "type": "PREVIOUS_LEGAL_NAME"}], "transliteratedOtherNames": [], "legalAddress": address, "headquartersAddress": address, "registeredAt": {"id": "RA000533", "other": None},
            "registeredAs": "M-1234", "jurisdiction": "ES", "category": "GENERAL", "legalForm": {"id": "DP3Q", "other": None}, "status": status, "expiration": {"date": None, "reason": None}, "successorEntities": [], "creationDate": "2001-02-03T00:00:00Z", "eventGroups": [], **entity,
        },
        "registration": {"initialRegistrationDate": "2015-01-01T00:00:00Z", "lastUpdateDate": "2024-01-01T00:00:00Z", "status": registration, "nextRenewalDate": "2025-01-01T00:00:00Z", "corroborationLevel": "FULLY_CORROBORATED"},
    }}


RELATION = {"type": "relationship-records", "id": "r", "attributes": {
    "relationship": {"startNode": {"id": KITES}, "endNode": {"id": PARENT}, "status": "ACTIVE", "periods": [{"type": "ACCOUNTING_PERIOD", "startDate": "2020-01-01"}, {"type": "RELATIONSHIP_PERIOD", "startDate": "2019-05-05T00:00:00Z"}]},
    "registration": {"status": "PUBLISHED", "lastUpdateDate": "2024-01-01T00:00:00Z"},
}}
EXCEPTION = {"type": "reporting-exceptions", "id": "e", "attributes": {"lei": KITES, "reason": "NATURAL_PERSONS"}}


class LeiCase(EsCase):
    def text(self, of: str = KITES, about: Any = None, **other: Any) -> tuple[int, list[dict], str]:
        """`other` replaces the answer at the end of a path; its underscores stand for hyphens."""
        answers = {
            of: record() if about is None else about, "direct-parent-relationship": RELATION, "direct-parent": record(PARENT, "Cometas Holding, S.A."), "ultimate-parent-reporting-exception": EXCEPTION, HEIR: record(HEIR, "Cometas del Sur, S.A."),
            "RA000533": {"type": "registration-authorities", "id": "RA000533", "attributes": {"localName": "Registro Mercantil", "internationalName": "Commercial Registry", "website": "www.registradores.org"}},
            "DP3Q": {"type": "entity-legal-forms", "id": "DP3Q", "attributes": {"names": [{"localName": "Sociedad de Responsabilidad Limitada"}]}}, **{k.replace("_", "-"): v for k, v in other.items()},
        }

        def serve(request: httpx.Request) -> httpx.Response:
            given = answers.get(request.url.path.rpartition("/")[2], httpx.Response(404, json={"message": "Resource does not exist."}))
            return given if isinstance(given, httpx.Response) else httpx.Response(200, json={"meta": {"goldenCopy": {"publishDate": "2026-01-01T00:00:00Z"}}, "data": given})

        return self.run_cli(["lei", "text", of], serve)

    def body(self, of: str = KITES) -> str:
        return (self.out / f"LEI_{of}.md").read_text()

    def search(self, *argv: str, rows: list[Any] | None = None, total: Any = None, answer: httpx.Response | None = None) -> tuple[int, list[dict], str]:
        rows = [record()] if rows is None else rows
        return self.run_cli(["lei", "search", *argv], lambda _: answer or httpx.Response(200, json={"meta": {"pagination": {"total": len(rows) if total is None else total}}, "data": rows}))


class TestSearch(LeiCase):
    def test_names_alike_are_listed_and_none_is_chosen(self) -> None:
        code, rows, err = self.search("cometas del norte", "--country", "es", "--limit", "2", rows=[record(), record(PARENT, "COMETAS DEL NORTE SA", registration="LAPSED")], total=9)
        self.assertEqual((code, [(r["lei"], r["registration_status"]) for r in rows]), (0, [(KITES, "ISSUED"), (PARENT, "LAPSED")]), err)
        self.assertEqual((rows[0]["other_names"], rows[0]["register_number"], rows[0]["fetch"]), (["Volar, S.L."], "M-1234", f"fazan law lei text {KITES}"))
        for words in ("9 found", "2 shown", "chooses none", "does not show that a company does not exist"):
            self.assertIn(words, err)
        self.assertEqual(self.requests[0].url.params["filter[entity.legalAddress.country]"], "ES")

    def test_signs_that_mean_or_and_not_there_do_not_reach_the_search(self) -> None:
        self.search("Cometas, S.L. !Volar | (K&K) -L'Éole")
        self.assertEqual(self.requests[0].url.params["filter[entity.names]"], "Cometas S.L. Volar K&K L'Éole")
        for argv in (["!,"], ["x", "--limit", "0"], ["x", "--country", "Spain"]):
            self.assertEqual((self.search(*argv)[0], self.requests), (EXIT_USAGE, []))

    def test_nothing_found_says_what_that_means(self) -> None:
        code, rows, err = self.search("cometas", rows=[])
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        self.assertIn("does not show that a company does not exist", err)

    def test_a_failure_is_not_an_empty_result(self) -> None:
        broken = record()
        del broken["attributes"]["entity"]["status"]
        for how in (
            {"rows": [], "total": 3}, {"rows": [], "total": "0"}, {"rows": [broken]}, {"rows": [record(country="FR")]}, {"answer": httpx.Response(200, text="<html>sorry")}, {"answer": httpx.Response(404, json={"message": "gone"})},
            {"answer": httpx.Response(200, json=[])}, {"answer": httpx.Response(403, json={"errors": []})}, {"answer": httpx.Response(200, json={"data": []})},
        ):
            with self.subTest(str(how)[:80]):
                self.assertEqual(self.search("cometas", "--country", "ES", **how)[:2], (EXIT_UPSTREAM, []))


class TestText(LeiCase):
    def test_a_wrong_check_digit_is_seen_before_anybody_is_asked(self) -> None:
        self.assertTrue(lei.is_lei("5493001KJTIIGC8Y1R12"))  # the example in the documents of GLEIF
        swapped = KITES[1] + KITES[0] + KITES[2:]
        for wrong in (KITES[:-1] + str((int(KITES[-1]) + 1) % 10), swapped, KITES[:-1], "Cometas"):
            code, rows, err = self.text(wrong)
            self.assertEqual((code, rows, self.requests), (EXIT_USAGE, [], []))
        self.assertEqual(self.run_cli(["lei", "text", f"{KITES[:4]} {KITES[4:].lower()}"], lambda _: httpx.Response(404, json={"message": f"{KITES} does not exist"}))[0], EXIT_NOT_FOUND)

    def test_a_record_with_a_parent_and_with_a_reason_for_none(self) -> None:
        code, (r,), err = self.text()
        self.assertEqual((code, r["direct_parent"], r["ultimate_parent"], r["entity_status"], r["kind"], r.get("gaps")), (0, PARENT, None, "ACTIVE", "document", None), err)
        body = self.body()
        for line in (
            "legal name: Cometas del Norte, S.L.", "other name (PREVIOUS_LEGAL_NAME): Volar, S.L.", "legal form: Sociedad de Responsabilidad Limitada", "register: Registro Mercantil / Commercial Registry", "number in the register: M-1234",
            "legal address: Calle Cometa 1, 28001, Kitetown, ES-MD, ES", "name: Cometas Holding, S.A.", f"lei: {PARENT}", "relation from: 2019-05-05T00:00:00Z to an end unstated", "reason: NATURAL_PERSONS",
        ):
            self.assertIn(line, body.splitlines())
        self.assertRegex(body, r"(?m)^> \[Fazan note, not law\] NATURAL_PERSONS.*controlled by natural persons")
        self.assertRegex(body, r"shows no earlier state\. The national register .* is the source for legal questions")

    def test_a_lapsed_registration_does_not_mean_that_the_company_is_gone(self) -> None:
        _, (r,), err = self.text(about=record(registration="LAPSED"))
        self.assertEqual((r["entity_status"], r["registration_status"]), ("ACTIVE", "LAPSED"))
        self.assertIn("nobody renewed it", r["gaps"][0])
        self.assertIn("does not mean that the company is gone", err)

    def test_a_merged_company_names_its_successor_and_the_event(self) -> None:
        events = [{"events": [{"type": "MERGERS_AND_ACQUISITIONS", "effectiveDate": "2018-09-27T22:00:00Z", "recordedDate": "2022-03-15T10:25:55Z", "status": "COMPLETED"}]}]
        _, (r,), err = self.text(about=record(status="INACTIVE", registration="RETIRED", links={}, eventGroups=events, successorEntities=[{"lei": HEIR}, {"name": "Cometas Unidas, S.A."}]))
        body = self.body().splitlines()
        self.assertIn(f"successor: Cometas del Sur, S.A. (LEI {HEIR})", body)
        self.assertIn("successor: Cometas Unidas, S.A.", body)
        self.assertIn("event MERGERS_AND_ACQUISITIONS: effective 2018-09-27T22:00:00Z, COMPLETED, recorded 2022-03-15T10:25:55Z", body)
        self.assertIn("reported: none, and the record gives no reason", body)
        self.assertIn("no longer active", err)

    def test_a_state_that_nobody_thought_of_is_told(self) -> None:
        _, (r,), _ = self.text(about=record(status="NULL", registration="FROZEN"))
        self.assertRegex(" ".join(r["gaps"]), "does not know the registration status FROZEN.*entity status is NULL")

    def test_a_parent_that_does_not_come_is_not_no_parent(self) -> None:
        other = copy.deepcopy(RELATION)
        other["attributes"]["relationship"]["endNode"]["id"] = HEIR
        gone, unreasoned = httpx.Response(404, json={"errors": []}), {**EXCEPTION, "attributes": {"lei": KITES, "reason": None}}
        for how in ({"direct_parent": gone}, {"direct_parent_relationship": gone}, {"direct_parent_relationship": other}, {"ultimate_parent_reporting_exception": gone}, {"ultimate_parent_reporting_exception": unreasoned}, {"RA000533": gone}, {"DP3Q": gone}):
            with self.subTest(str(how)[:60]):
                self.assertEqual((self.text(**how)[:2], self.out.exists()), ((EXIT_UPSTREAM, []), False))

    def test_only_a_clear_answer_means_not_found(self) -> None:
        for answer, wanted in (
            (httpx.Response(404, json={"message": f"Resource lei-records with id {KITES} does not exist."}), EXIT_NOT_FOUND), (httpx.Response(404, json={"message": "no route"}), EXIT_UPSTREAM), (httpx.Response(404, text="<html>"), EXIT_UPSTREAM),
            (record(PARENT), EXIT_UPSTREAM), ([], EXIT_UPSTREAM),
        ):
            with self.subTest(str(answer)[:60]):
                self.assertEqual((self.text(about=answer)[:2], self.out.exists()), ((wanted, []), False))

    def test_a_code_for_other_forms_shows_the_words_given(self) -> None:
        self.text(about=record(legalForm={"id": "8888", "other": "Kite trust"}, registeredAt={"id": "RA999999", "other": None}, registeredAs=None))
        self.assertIn("legal form: Kite trust", self.body())
        self.assertIn("number in the register: unstated", self.body())

    def test_it_can_be_quoted_and_asked_again(self) -> None:
        self.text(about=record(registration="LAPSED"))
        answer = self.out.parent / "answer.md"
        for quote, result in (("entity status: ACTIVE registration status: LAPSED", "passed"), ("entity status: INACTIVE registration status: LAPSED", "blocked"), ("nobody renewed it in time, so the data can be old", "blocked")):
            answer.write_text(f'The record says "{quote}" [record](out/LEI_{KITES}.md).\n')
            told = evidence.verify(answer, {}, general=True)
            self.assertEqual(told["result"], result, told["problems"])
            self.assertTrue(any("nobody renewed it" in w for w in told["warnings"]))
        self.text(about=record(creationDate=None))
        answer = self.out.parent / "answer.md"
        answer.write_text(f'The record says "entity status: ACTIVE" [record](out/LEI_{KITES}.md).\n')
        self.assertEqual(evidence.verify(answer, {}, general=True)["warnings"], [])  # a field without a value just before is no "not" of the sentence
        _, stored = evidence.read_source(self.out / f"LEI_{KITES}.md")
        self.assertEqual(recheck.fresh_command(stored), ["law", "lei", "text", KITES])


if __name__ == "__main__":
    unittest.main()
