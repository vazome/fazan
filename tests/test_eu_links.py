"""What CELLAR links to an EU act (`fazan law eu national` and `cited-by`), against an invented CELLAR."""
from __future__ import annotations

import contextlib
import io
import json
import re
import unittest
from unittest import mock

from fazan import eu, eu_links, law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE

ACT = "http://publications.europa.eu/resource/cellar/act-"


class LinksCase(unittest.TestCase):
    def run_eu(self, *args: str) -> tuple[int, list[dict], str]:
        out, err, code = io.StringIO(), io.StringIO(), 0
        with mock.patch.object(eu, "_cellar_sparql", side_effect=self.answer), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                a = law.build_parser().parse_args(["eu", *args])
                a.fn(a)
            except SystemExit as exc:
                code = exc.code
        return code, [json.loads(line) for line in out.getvalue().splitlines()], err.getvalue()


class National(LinksCase):
    def setUp(self) -> None:
        self.known = {"32031L0005"}
        self.acts: dict[str, tuple[str, dict[str, list[str]]]] = {}  # {name: (state, facts)}
        self.files: dict[str, list[str]] = {}
        self.counted: int | None = None

    def act(self, name: str, state: str, **facts: str | list[str]) -> None:
        given = {"celex": f"72031L0005{state}_{name}", "title": f"Act {name}", "published": "2032-01-01"} | facts
        self.acts[name] = (state, {k: [v] if isinstance(v, str) else v for k, v in given.items()})

    def answer(self, query: str, ttl_s: int = 0) -> tuple[list[str], list[dict[str, str]]]:
        if "VALUES ?c" in query:
            return [], [{"c": c} for c in re.findall(r'"(\w+)"', query) if c in self.known]
        if "COUNT(" in query:
            return [], [{"n": str(len(self.acts) if self.counted is None else self.counted)}]
        if "VALUES ?m" not in query:
            return [], [{"m": ACT + name, "a": eu_links._COUNTRY + state if state else ""} for name, (state, _) in self.acts.items()]
        asked = [name for name in self.acts if f"<{ACT}{name}>" in query]
        if "manifestation" in query and "?p" not in query:
            return [], [{"m": ACT + n, "u": f} for n in asked for f in self.files.get(n, [])]
        return [], [{"m": ACT + n, "p": eu_links._CDM + eu_links._FACTS[k], "o": v} for n in asked for k, values in self.acts[n][1].items() for v in values]

    def read(self, state: str, **facts: str) -> str | None:
        self.acts.clear()
        self.act("1", state, **facts)
        return self.run_eu("national", "2031/5", "--country", state)[1][0].get("read")

    def test_an_act_for_several_directives_is_shown_once_with_its_own_number(self) -> None:
        self.act("7", "ESP", celex=["72030L0001ESP_7", "72031L0005ESP_7", "72031L0006ESP_7"], reference="BOE-A-2032-11", notified="2032-02-01")
        self.files["7"] = [ACT + "7.0001.01"]
        code, rows, err = self.run_eu("national", "2031/5", "--country", "Spain")
        self.assertEqual((code, len(rows)), (0, 1))
        self.assertEqual((rows[0]["celex"], rows[0]["other_directives"]), ("72031L0005ESP_7", 2))
        self.assertTrue(rows[0]["link"].endswith("CELEX:72031L0005ESP_7"))
        self.assertEqual(rows[0]["read"], "fazan law boe text BOE-A-2032-11 --as-of YYYY-MM-DD")
        self.assertEqual(rows[0]["text"], ["https://publications.europa.eu/resource/cellar/act-7.0001.01/DOC_1"])
        for said in ("1 act that Spain", "does not prove that nothing was done", "from which day a national rule applies", "from the national source"):
            self.assertIn(said, err)

    def test_the_limit_is_told(self) -> None:
        for n in range(5):
            self.act(str(n), "POL", published=f"203{n}-01-01")
        _, rows, err = self.run_eu("national", "32031L0005", "--country", "pl", "--limit", "2")
        self.assertEqual([r["published"] for r in rows], ["2034-01-01", "2033-01-01"])
        self.assertIn("5 acts (only the first 2 are shown", err)
        self.assertEqual(self.run_eu("national", "2031/5", "--country", "pl", "--limit", "0")[0], EXIT_USAGE)

    def test_a_day_that_cellar_does_not_know_is_no_date(self) -> None:
        self.act("1", "HUN", published="1001-01-01", notified="2032-05-05")
        row = self.run_eu("national", "2031/5", "--country", "HU")[1][0]
        self.assertEqual((row["published"], row["notified"]), (None, "2032-05-05"))

    def test_without_a_country_the_states_are_counted(self) -> None:
        self.act("1", "ESP"), self.act("2", "FRA"), self.act("3", "FRA")
        code, rows, err = self.run_eu("national", "2031/5")
        self.assertEqual((code, [(r["country"], r["acts"]) for r in rows]), (0, [("FRA", 2), ("ESP", 1)]))
        self.assertRegex(err, r"No act notified for 32031L0005 by: .*Germany")

    def test_an_act_without_a_state_is_told(self) -> None:
        self.act("1", "ESP"), self.act("2", "")
        self.assertIn("names no state for 1 more", self.run_eu("national", "2031/5")[2])

    def test_nothing_notified_is_no_empty_success(self) -> None:
        self.act("1", "ESP")
        code, rows, err = self.run_eu("national", "2031/5", "--country", "Poland")
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        self.assertIn("does not prove that nothing was done", err)

    def test_a_list_that_was_cut_off_stops_the_command(self) -> None:
        self.act("1", "ESP")
        self.counted = 2
        code, rows, err = self.run_eu("national", "2031/5", "--country", "ESP")
        self.assertEqual((code, rows), (EXIT_UPSTREAM, []))
        self.assertIn("counted 2 acts but listed 1", err)
        self.counted = None
        with mock.patch.object(eu_links, "MOST", 1):
            self.assertEqual(self.run_eu("national", "2031/5", "--country", "ESP")[0], EXIT_UPSTREAM)

    def test_an_act_without_any_facts_stops_the_command(self) -> None:
        self.act("1", "ESP"), self.act("2", "ESP", celex=[], title=[], published=[])
        self.assertEqual(self.run_eu("national", "2031/5", "--country", "ESP")[0], EXIT_UPSTREAM)

    def test_only_directives_and_framework_decisions(self) -> None:
        self.known = {"32031R0009", "32031D0008", "32002F0007", "31993L0013", "32009L0028", "32009D0028"}
        code, _, err = self.run_eu("national", "2031/9")
        self.assertEqual(code, EXIT_USAGE)
        self.assertIn("applies in every member state by itself", err)
        self.assertEqual(self.run_eu("national", "32031D0008")[0], EXIT_USAGE)
        self.assertEqual(self.run_eu("national", "2031/77")[0], EXIT_NOT_FOUND)
        self.assertEqual(self.run_eu("national", "Civil Code")[0], EXIT_USAGE)
        self.act("1", "ESP")
        for given, celex in (("93/13/EEC", "31993L0013"), ("2002/7/JHA", "32002F0007"), ("Directive 2009/28/EC", "32009L0028"), ("2009/28", "32009L0028"), ("02009L0028-20151005", "32009L0028")):
            self.assertIn(f"for {celex}.", self.run_eu("national", given)[2], given)

    def test_the_command_that_reads_the_act(self) -> None:
        for state, facts, command in (
            ("POL", {"eli": "https://eli.gov.pl/eli/DU/2032/337/ogl/pol"}, "pl text pl/2032/337"),
            ("EST", {"link": "https://www.riigiteataja.ee/akt/122032031008#"}, "ee text ee/122032031008"),
            ("CZE", {"title": "Zákon č. 238/2030 Sb., kterým se mění zákon č. 634/1992 Sb."}, "cz text cz/2030/238"),
            ("SVK", {"title": "Zákon č. 40/1964 Zb. Občiansky zákonník"}, "sk text sk/1964/40"),
            ("SWE", {"local": "SFS 2032:260"}, "se text se/2032:260"),
            ("DNK", {"local": "Lov nr. 1173 af 08/06/2031"}, "dk text dk/2031/1173"),
            ("FIN", {"local": "38/1978", "title": "Laki (38/1978) 20.1.1978"}, "fi text fi/1978/38"),
            ("IRL", {"local": "Number 37 of 2032", "title": "Fair Trade Act 2032"}, "ie text ie/2032/act/37"),
            ("PRT", {"local": "84/2031", "type": "Decreto-Lei"}, "pt text pt/decreto-lei/84/2031"),
            ("GBR", {"local": "2015 Ch15", "type": "Act of the UK Parliament"}, "uk text ukpga/2015/15"),
            ("GBR", {"local": "2013/ 3134", "type": "Statutory instrument (SI)"}, "uk text uksi/2013/3134"),
        ):
            self.assertEqual(self.read(state, **facts), f"fazan law {command} --as-of YYYY-MM-DD", facts)

    def test_no_command_unless_the_number_is_certain(self) -> None:
        for state, facts in (
            ("CZE", {"title": "Zákon, kterým se mění zákon č. 634/1992 Sb."}),  # the act that it changes
            ("PRT", {"local": "84/2031", "type": "Aviso"}),
            ("PRT", {"local": "84/2031"}),
            ("FIN", {"local": "38/1978"}),
            ("IRL", {"local": "Number 37 of 2032", "title": "Fair Trade Regulations 2032"}),
            ("GBR", {"local": "2015/15", "type": "Northern Ireland Statutory Rules"}),
            ("DEU", {"local": "BGBl. 2031 I S. 2133 ff."}),
            ("ESP", {"local": "7/2031"}),
            ("ITA", {"link": "https://eli.gov.pl/eli/DU/2032/337/ogl/pol"}),  # the law of another country
            ("SWE", {"local": "SFS 2032:260", "reference": "SFS 2032:261"}),  # two numbers
        ):
            self.assertIsNone(self.read(state, **facts), facts)


class CitedBy(LinksCase):
    def setUp(self) -> None:
        self.days = {"62030CJ0010": "2031-05-05"}
        self.citing: list[tuple[str, str]] = []  # (CELEX, day)
        self.counted: int | None = None

    def answer(self, query: str, ttl_s: int = 0) -> tuple[list[str], list[dict[str, str]]]:
        if "VALUES ?c" in query:
            return [], [{"c": c, "d": self.days[c]} for c in re.findall(r'"([\w()]+)"', query) if c in self.days]
        if "case-law_ecli ?e ; cdm:resource_legal_id_celex" in query:
            return [], [{"c": "62030CJ0010_SUM"}, {"c": "62030CJ0010"}]
        if "COUNT(" in query:
            return [], [{"n": str(len({c for c, _ in self.citing}) if self.counted is None else self.counted)}]
        return [], [{"c": c, "d": d, "e": f"ECLI:{c}"} for c, d in self.citing]

    def test_later_decisions_newest_first_with_the_command_that_reads_them(self) -> None:
        self.citing = [("62031CJ0011", "2032-01-01"), ("62032CO0012(01)", "2033-01-01"), ("62031TJ0013", "2032-06-01"), ("62031CC0011", "2031-12-01")]
        for given in ("C-10/30", "62030CJ0010", "ECLI:EU:C:2031:1"):
            code, rows, err = self.run_eu("cited-by", given)
            self.assertEqual((code, [r["case"] for r in rows]), (0, ["C-12/32", "T-13/31", "C-11/31", "C-11/31"]), given)
        self.assertEqual([r["kind"] for r in rows], ["order", "judgment", "judgment", "opinion of the Advocate General"])
        self.assertEqual((rows[0]["read"], rows[1]["read"]), ('fazan law eu text "62032CO0012(01)"', "fazan law eu text 62031TJ0013"))
        for said in ("4 later documents", "does not say whether it follows the case or departs from it", "can be incomplete"):
            self.assertIn(said, err)

    def test_what_is_no_later_decision_is_left_out(self) -> None:
        self.citing = [("62031CJ0011", "2032-01-01"), ("62031CJ0011", "2032-01-01"), ("62031CJ0011_SUM", "2032-01-01"), ("62031CN0014", "2032-01-01"), ("62030CC0010", "2031-01-01"), ("62030CJ0010", "2031-05-05")]
        _, rows, err = self.run_eu("cited-by", "C-10/30")
        self.assertEqual([r["celex"] for r in rows], ["62031CJ0011"])
        self.assertIn("1 older documents", err)

    def test_the_limit_is_told(self) -> None:
        self.citing = [(f"62031CJ{n:04d}", f"2032-01-{n:02d}") for n in range(1, 31)]
        _, rows, err = self.run_eu("cited-by", "C-10/30", "--limit", "3")
        self.assertEqual([r["date"] for r in rows], ["2032-01-30", "2032-01-29", "2032-01-28"])
        self.assertIn("30 later documents (only the first 3 are shown", err)
        self.assertNotIn("only the first", self.run_eu("cited-by", "C-10/30", "--limit", "30")[2])
        self.assertEqual(self.run_eu("cited-by", "C-10/30", "--limit", "-1")[0], EXIT_USAGE)

    def test_a_list_that_was_cut_off_stops_the_command(self) -> None:
        self.citing, self.counted = [("62031CJ0011", "2032-01-01")], 2
        code, rows, _ = self.run_eu("cited-by", "C-10/30")
        self.assertEqual((code, rows), (EXIT_UPSTREAM, []))

    def test_nobody_cites_it_is_no_empty_success(self) -> None:
        code, rows, err = self.run_eu("cited-by", "C-10/30")
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        self.assertIn("does not prove", err)

    def test_the_case_asked_for(self) -> None:
        self.citing = [("62031CJ0011", "2032-01-01")]
        self.assertEqual(self.run_eu("cited-by", "C-99/30")[0], EXIT_NOT_FOUND)
        for given in ("Smith v Jones", "32019L0771", "62030CN0010", "62030CJ0010_SUM"):
            self.assertEqual(self.run_eu("cited-by", given)[0], EXIT_USAGE, given)
        self.days = {"61978CJ0120": "1979-02-20", "62030CO0020(01)": "2031-01-01", "62030CO0021(01)": "2031-01-01", "62030CO0021(02)": "2031-02-01"}
        self.assertIn("61978CJ0120 (120/78, 1979-02-20)", self.run_eu("cited-by", "120/78")[2])
        self.assertIn("62030CO0020(01) (C-20/30", self.run_eu("cited-by", "C-20/30")[2])
        code, _, err = self.run_eu("cited-by", "C-21/30")
        self.assertEqual(code, EXIT_USAGE)
        self.assertIn("choose 62030CO0021(01), 62030CO0021(02)", err)


class Answer(unittest.TestCase):
    def test_an_answer_in_another_form_is_not_an_empty_list(self) -> None:
        for body in (b"{}", b'{"head": {"vars": ["c"]}}', b'{"head": {"vars": ["c"]}, "results": {}}', b"[]"):
            with mock.patch.object(eu, "cached_get", return_value=(200, body, {}, "")), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
                eu._cellar_sparql("SELECT")
            self.assertEqual(stop.exception.code, EXIT_UPSTREAM, body)


if __name__ == "__main__":
    unittest.main()
