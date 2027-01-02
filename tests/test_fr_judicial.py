"""Offline tests for fazan/fr_judicial.py, on small invented decisions in the form of JUDILIBRE."""
from __future__ import annotations

import json
import os
from typing import Any
from unittest import mock

import httpx

from fazan import evidence, fr, fr_judicial, recheck, sources
from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase

PAIR = {"PISTE_CLIENT_ID": "id-Zq9/7+a kite", "PISTE_CLIENT_SECRET": "s-Xw8/6+b kite"}
TOKEN = "tok-Vb5.4_kite~x"
KITE = "aaaaaaaaaaaaaaaaaaaaaaa1"
ECLI = "ECLI:FR:CCASS:2022:C399001"
PARTS = (
    ("introduction", "CIV. 3 \n \n Audience publique du 11 mai 2022 \n"), ("expose", " Faits et procédure \n 1. M. [B] a perdu son cerf-volant.\n"),
    ("moyens", " Enoncé du moyen \n 2. M. [B] fait grief à l'arrêt de rejeter sa demande, alors que le cerf-volant appartient au vent.\n"),
    ("motivations", " Réponse de la Cour \n 3. Pour rejeter la demande, l'arrêt retient que la ficelle était trop courte. \n 4. Celui qui tient la  ficelle répond du cerf-volant.\n"
                    " 5. La cour d'appel a exactement retenu que la ficelle mesurait trente mètres.\n"),
    ("dispositif", " PAR CES MOTIFS, la Cour : \n REJETTE le pourvoi ;\n"), ("annexes", " MOYENS ANNEXES \n Le ciel est à tout le monde.\n"),
)


def decision(ident: str = KITE, *, parts: tuple = PARTS, marked: bool = True, **more: Any) -> dict[str, Any]:
    text, zones = "", {}
    for name, words in parts:
        zones.setdefault(name, []).append({"start": len(text), "end": len(text) + len(words)})
        text += words
    zones[parts[-1][0]][-1]["end"] += 1  # as the service counts
    return {
        "id": ident, "text": text, "jurisdiction": "Cour de cassation", "chamber": "Troisième chambre civile", "number": "19-99.001", "numbers": ["19-99.001", "19-99.001"], "ecli": ECLI, "decision_date": "2022-05-11", "update_date": "2024-02-27",
        "formation": "Formation restreinte", "publication": ["Publié au Bulletin"], "solution": "Rejet", "type": "Arrêt", "summary": "Du cerf-volant.", "partial": False, "forward": None, "timeline": None, **({"zones": zones} if marked else {}), **more,
    }


def appeal(ident: str, place: str, day: str, number: str = "21/02999", **more: Any) -> dict[str, Any]:
    return decision(ident, jurisdiction="Cour d'appel", location=f"Cour d'appel {place}", chamber="8ème chambre", number=number, numbers=[number], ecli=None, decision_date=day, publication=[], **more)


class JudilibreCase(EsCase):
    def setUp(self) -> None:
        super().setUp()
        fr._held.clear()
        self.addCleanup(fr._held.clear)
        patch = mock.patch.dict(os.environ, PAIR)
        patch.start()
        self.addCleanup(patch.stop)

    def ask(self, *argv: str, found: list[dict] | None = None, relaxed: bool = False, total: int | None = None, page: Any = None, search: Any = None) -> tuple[int, list[dict], str]:
        found = [decision()] if found is None else found

        def serve(request: httpx.Request) -> httpx.Response:
            if request.url.host == "oauth.piste.gouv.fr":
                return httpx.Response(200, json={"access_token": TOKEN, "expires_in": 3600})
            self.assertEqual((request.url.host, request.headers["authorization"]), ("api.piste.gouv.fr", f"Bearer {TOKEN}"))
            asked = request.url.params
            if request.url.path.endswith("/taxonomy"):
                return httpx.Response(200, json={"result": {"ca_lyon": "Cour d'appel de Lyon", "ca_agen": "Cour d'appel d'Agen", "ca_aix_provence": "Cour d'appel d'Aix-en-Provence", "ca_x1": "Cour d'appel de Port-Vent", "ca_x2": "Cour d'appel de Port-Vert"}})
            if request.url.path.endswith("/search"):
                rows = [{k: v for k, v in d.items() if k not in ("text", "zones")} for d in found]
                return search or httpx.Response(200, json={"results": rows, "total": len(rows) if total is None else total, "relaxed": relaxed})
            return page or next((httpx.Response(200, json=d) for d in found if d["id"] == asked["id"]), httpx.Response(404, json={"errors": []}))

        return self.run_cli(["fr-judicial", *argv], serve)

    def sent(self) -> list[dict[str, list[str]]]:
        return [{k: r.url.params.get_list(k) for k in r.url.params} for r in self.requests if r.url.path.endswith("/search")]

    def check(self, quote: str, said: str = "The court held") -> dict:
        path, source = self.out.parent / "answer.md", next(self.out.glob("*.md"))
        path.write_text(f'{said}: "{quote}" [decision](out/{source.name}).\n', encoding="utf-8")
        return evidence.verify(path, {}, general=True)


class TestText(JudilibreCase):
    def test_a_decision_is_read_by_every_number_it_has(self) -> None:
        for asked in ("19-99.001", "19-99001", "n° 19-99.001", "pourvoi n° T 19-99.001", ECLI, ECLI.lower(), KITE, f"https://www.courdecassation.fr/decision/{KITE}?x=1"):
            with self.subTest(asked):
                code, rows, err = self.ask("text", asked)
                self.assertEqual((code, [r["format"] for r in rows]), (0, ["json", "markdown_from_json"]), err)
                r = rows[1]
                self.assertEqual((r["id"], r["kind"], r["official"], r["jurisdiction"], r["court"], r["file_numbers"], r["ecli"]), (KITE, "judgment", True, "fr", "Cour de cassation, Troisième chambre civile", "19-99.001", ECLI))
                self.assertEqual((r["version_or_as_of"], r["citation_url"]), ("2022-05-11", f"https://www.courdecassation.fr/decision/{KITE}"))
        self.ask("text", "19-99001")
        self.assertEqual((self.sent()[0]["query"], self.sent()[0]["operator"], self.sent()[0]["jurisdiction"]), (["19-99.001"], ["exact"], ["cc"]))

    def test_the_words_are_unchanged_and_the_terms_are_met(self) -> None:
        self.ask("text", KITE)
        body, saved = evidence.read_source(next(self.out.glob("*.md")))
        told = " ".join(line for line in body.splitlines() if not line.startswith("## "))
        self.assertEqual(told.split(), "".join(w for _, w in PARTS).split())
        self.assertEqual([line for line in body.splitlines() if line.startswith("## ")], [f"## {fr_judicial.PARTS[n]} (heading added by Fazan)" for n, _ in PARTS])
        self.assertRegex(saved["credit"], "Open Data de la Cour de cassation.*Licence Ouverte 2.0. Last update of the decision: 2024-02-27")
        self.assertIn("do not try to find out who it is", saved["terms"])
        self.assertEqual(saved["formation"], "Formation restreinte")
        self.assertNotIn("Du cerf-volant.", body)  # the summary is by the editors
        self.assertEqual(recheck.fresh_command(saved), ["law", "fr-judicial", "text", KITE])

    def test_whose_words_they_are(self) -> None:
        self.ask("text", KITE)
        good = self.check("Celui qui tient la ficelle répond du cerf-volant")
        self.assertEqual((good["result"], "own" in " ".join(good["warnings"])), ("passed", False))
        self.assertEqual(self.check("Celui qui tient la ficelle répond du ballon")["result"], "blocked")
        for quote, part in (("le cerf-volant appartient au vent", "Pleas of the parties"), ("Le ciel est à tout le monde", "Annexed pleas"), ("a perdu son cerf-volant", "Facts and procedure"), ("la ficelle était trop courte", "court below")):
            self.assertIn(part, " ".join(self.check(quote)["warnings"]), quote)
            self.assertNotIn("own", " ".join(self.check(quote, "The appellant argued")["warnings"]), quote)
        self.assertNotIn("own", " ".join(self.check("la ficelle mesurait trente mètres")["warnings"]))  # the court agrees

    def test_a_decision_without_marked_parts(self) -> None:
        old = (("x", "Sur le moyen unique :\nAttendu que M. X... fait grief à l'arrêt de l'avoir débouté, alors que le vent est libre ;\nMais attendu que celui qui tient la ficelle répond du cerf-volant ;\nREJETTE le pourvoi ;\nMOYEN ANNEXE au présent arrêt\nLa ficelle est au ciel.\n"),)
        _, rows, err = self.ask("text", KITE, found=[decision(parts=old, marked=False)])
        self.assertIn("does not mark whose words stand where", err)
        for quote, doubted in (("le vent est libre", True), ("celui qui tient la ficelle répond du cerf-volant", False), ("La ficelle est au ciel", True)):
            self.assertEqual("own view" in " ".join(self.check(quote)["warnings"]), doubted, quote)

    def test_what_a_reader_must_know_is_told(self) -> None:
        later = {"date": "2023-01-05", "title": "Cour de cassation\nChambre commerciale", "solution": "Cassation", "number": "V2199001"}
        _, rows, err = self.ask("text", KITE, found=[decision(forward=later, partial=True, decision_date="0201-02-24", timeline=[{"date": "2019-07-09", "title": "Cour d'appel de Port-Vent"}])])
        self.assertEqual((rows[1]["version_or_as_of"], rows[1]["decision_date"]), (None, None))
        for told in ("no day of decision that can be right (it says 0201-02-24)", "only a part of this decision", "Cour de cassation Chambre commerciale, 2023-01-05, Cassation, n° V2199001"):
            self.assertIn(told, err)
        self.assertNotIn("0201", rows[1]["title"])
        self.assertIn("does not show that there was none", self.ask("text", KITE)[2])

    def test_each_court_counts_for_itself(self) -> None:
        found = [appeal("a" * 24, "de Lyon", "2024-01-10"), appeal("b" * 24, "d'Agen", "2023-01-10"), appeal("c" * 24, "de Lyon", "2024-01-11", number="21/03000")]
        code, rows, err = self.ask("text", "RG 21/2999", found=found)
        self.assertEqual((code, [r["id"] for r in rows]), (EXIT_USAGE, ["b" * 24, "a" * 24]))
        self.assertIn("Choose by court and day", err)
        self.assertEqual((self.sent()[0]["query"], self.sent()[0]["jurisdiction"]), (["21/02999"], ["cc", "ca", "tj", "tcom", "cph"]))
        self.assertEqual(self.ask("text", "21/03000", "--court", "CA Lyon", found=found)[1][0]["id"], "c" * 24)
        self.assertEqual((self.sent()[0]["jurisdiction"], self.sent()[0]["location"]), (["ca"], ["ca_lyon"]))

    def test_a_number_that_is_only_named_or_loosened_is_no_decision(self) -> None:
        code, rows, err = self.ask("text", "19-99.002")
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        self.assertIn("does not show that there is none", err)
        self.assertEqual(self.ask("text", ECLI.replace("001", "002"))[0], EXIT_NOT_FOUND)
        self.assertEqual(self.ask("text", "b" * 24)[0], EXIT_NOT_FOUND)
        self.assertIn("only the first 200", self.ask("text", "21/02999", found=[appeal("a" * 24, "de Lyon", "2024-01-10")], total=900)[2])
        for asked in ("banana", "467982", "12", "ECLI:FR:CECHR:2023:999001.20230510", "https://example.org/x"):
            self.assertEqual(self.ask("text", asked)[0], EXIT_USAGE, asked)

    def test_an_answer_in_another_form(self) -> None:
        bad = decision()
        bad["zones"]["expose"][0]["start"] = 3  # it would print words twice
        for page in (httpx.Response(200, json=decision("b" * 24)), httpx.Response(200, json=bad), httpx.Response(200, json={"id": KITE}), httpx.Response(200, text="no"), httpx.Response(200, json=[]), httpx.Response(200, json=decision(parts=(("moyens", "  "),))), httpx.Response(500)):
            code, rows, _ = self.ask("text", KITE, page=page)
            self.assertEqual((code, rows, self.out.exists()), (EXIT_UPSTREAM, [], False))


class TestSearch(JudilibreCase):
    def test_words_a_phrase_a_court_and_days(self) -> None:
        code, rows, err = self.ask("search", "cerf-volant  ficelle")
        self.assertEqual((code, rows[0]["id"], rows[0]["fetch"], rows[0]["note_by_editors"]), (0, KITE, f"fazan law fr-judicial text {KITE}", "Du cerf-volant."))
        self.assertIn("can be those of a party", err)
        self.assertEqual({k: v for k, v in self.sent()[0].items() if k in ("query", "operator", "jurisdiction", "field")}, {"query": ["cerf-volant ficelle"], "operator": ["and"], "jurisdiction": ["cc"]})
        _, _, err = self.ask("search", '"tient la ficelle"', "--court", "Cour d'appel d'Aix-en-Provence", "--from", "20220101", "--to", "20221231", "--reasons", "--newest", "--limit", "5")
        self.assertIn("looser than the phrase", err)
        asked = self.sent()[0]
        self.assertEqual([asked[k] for k in ("query", "operator", "location", "date_start", "date_end", "field", "sort", "page_size")], [["tient la ficelle"], ["exact"], ["ca_aix_provence"], ["2022-01-01"], ["2022-12-31"], ["motivations"], ["date"], ["5"]])

    def test_results_without_all_the_words_are_none(self) -> None:
        for how in ({"relaxed": True}, {"found": []}):
            code, rows, err = self.ask("search", "cerf-volant bicyclette", **how)
            self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
            self.assertIn("no decision has all these words", err)

    def test_what_cannot_be_asked(self) -> None:
        for argv in (["?"], ['"vent'], ['"vent" ficelle'], ["vent", "--limit", "51"], ["vent", "--court", "TA Rouen"], ["vent", "--court", "CA Atlantis"], ["vent", "--court", "CA Port"], ["vent", "--from", "20240101", "--to", "20230101"]):
            self.assertEqual(self.ask("search", *argv)[0], EXIT_USAGE, argv)
        self.assertEqual(self.ask("search", "vent", "--from", "20230101")[0], EXIT_UPSTREAM)  # it gave one of 2022

    def test_an_application_without_judilibre_is_told_what_to_do(self) -> None:
        for status in (401, 403):
            code, _, err = self.ask("search", "vent", search=httpx.Response(status))
            self.assertEqual(code, EXIT_CREDS)
            self.assertIn("accept the terms of JUDILIBRE", err)
        for name in PAIR:
            with mock.patch.dict(os.environ, {name: ""}):
                code, _, err = self.ask("search", "vent")
                self.assertEqual((code, self.requests), (EXIT_CREDS, []))
                self.assertIn(name, err)
        self.assertEqual(self.ask("search", "vent", search=httpx.Response(200, json={"results": [{}], "total": 1, "relaxed": False}))[0], EXIT_UPSTREAM)

    def test_no_key_and_no_token_in_a_file_or_message(self) -> None:
        for how in ({}, {"page": httpx.Response(500, text=TOKEN)}, {"page": httpx.Response(200, json=decision(ecli=TOKEN))}, {"search": httpx.Response(200, text=TOKEN)}):
            code, rows, err = self.ask("text", "19-99.001", **how)
            files = [p for p in self.out.parent.rglob("*") if p.is_file()]
            for secret in (TOKEN, *PAIR.values()):
                self.assertNotIn(secret, json.dumps(rows) + err)
                for p in files:
                    self.assertNotIn(secret.encode(), p.read_bytes(), p)

    def test_numbers_and_names_lead_to_the_command(self) -> None:
        for said in ("19-99.001", ECLI, f"https://www.courdecassation.fr/decision/{KITE}", "French Court of Cassation", "JUDILIBRE"):
            self.assertIn("fazan law fr-judicial", sources.find(said)[0]["use"], said)


if __name__ == "__main__":
    import unittest

    unittest.main()
