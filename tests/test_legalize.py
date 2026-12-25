"""Offline tests for `fazan sources find COUNTRY --law`: an open dataset gives leads, never evidence."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from fazan import evidence, legalize, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_OK, EXIT_UPSTREAM


def commit(kind: str, title: str, number: str, day: str, by: str = "", address: str = "https://wetten.overheid.nl/{}") -> dict[str, object]:
    """A commit message in the two forms that the dataset uses."""
    tail = " — versión original 2026" if kind == "bootstrap" else ""
    lines = [f"[{kind}] {title}{tail}", "", f"Norma: {number}", f"Fecha: {day}", f"Fuente: {address.format(number)}", "", f"Source-Id: {by}", f"Source-Date: {day}", f"Norm-Id: {number}"]
    return {"commit": {"message": "\n".join(lines)}}


class TestLegalize(unittest.TestCase):
    def run_find(self, *args: str, pages: list[object], status: int = 200) -> tuple[int, list[dict[str, object]], str]:
        """(exit code, rows, stderr). pages = the commits of each successive answer of GitHub."""
        self.asked: list[str] = []
        answers = iter(pages)

        def get(url: str, *, params: dict[str, object], **how: object) -> tuple[int, bytes, dict[str, str], str]:
            self.asked.append(str(params["q"]))
            items = next(answers)
            return status, json.dumps({"total_count": len(items), "incomplete_results": False, "items": items[:50]}).encode(), {}, url

        out, err, code = io.StringIO(), io.StringIO(), EXIT_OK
        with mock.patch.object(legalize, "cached_get", get), mock.patch("sys.argv", ["sources", "find", *args]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                sources.main()
            except SystemExit as exc:
                code = int(exc.code or 0)
        return code, [json.loads(line) for line in out.getvalue().splitlines()], err.getvalue()

    def test_the_named_law_comes_first_with_its_listed_changes_and_official_address(self) -> None:
        about = commit("bootstrap", "Besluit over de Fietsenwet en andere wetten", "BWBR0000002", "2020-01-01")
        law = commit("bootstrap", "Fietsenwet", "BWBR0000001", "2026-12-23")
        changes = [
            *(commit("reform", "Fietsenwet — art. 3", "BWBR0000001", "2019-07-01", f"Stb.2019-{n}") for n in range(10, 14)),
            commit("reform", "Fietsenwet", "BWBR0000001", "2021-01-01", "NL-DAILY-2021-01-01"),
            commit("reform", "Fietsenwet", "BWBR0000001", "2018-01-01", "Stb.2017-9"),
            commit("reform", "Other", "BWBR00000011", "2017-01-01"),
        ]
        code, rows, _ = self.run_find("Netherlands", "--law", "Fietsenwet", pages=[[about, law], changes])
        self.assertEqual((code, [r["answer"] for r in rows]), (EXIT_OK, ["LEAD", "LEAD", "GENERIC"]))
        self.assertEqual((rows[0]["title"], rows[0]["number"], rows[0]["use"]), ("Fietsenwet", "BWBR0000001", "fazan sources get https://wetten.overheid.nl/BWBR0000001"))
        self.assertIn("lists changes on 2021-01-01 (an update of the dataset), 2019-07-01 (Stb.2019-10, Stb.2019-11, Stb.2019-12 and 1 more), 2018-01-01 (Stb.2017-9), and maybe earlier ones: check them in the official text", rows[0]["note"])
        self.assertNotIn("2026-12-23", str(rows))  # the day of the import is not the date of the law
        self.assertNotIn("2017-01-01", str(rows))
        self.assertIn("not evidence", rows[1]["note"])
        self.assertIn("legalize-nl", rows[2]["dataset"])
        self.assertEqual(self.asked, ["repo:legalize-dev/legalize-nl bootstrap fietsenwet", 'repo:legalize-dev/legalize-nl "Norm-Id: BWBR0000001"'])

    def test_several_laws_get_no_second_question(self) -> None:
        laws = [commit("bootstrap", f"Wet {n} over fietsen", f"BWBR{n}", "2020-01-01") for n in range(10, 25)]
        _, rows, _ = self.run_find("Netherlands", "--law", "over fietsen", pages=[laws])
        self.assertEqual([r["answer"] for r in rows], ["LEAD"] * 10 + ["MORE", "GENERIC"])
        self.assertIn("5 more", rows[10]["note"])
        self.assertEqual(len(self.asked), 1)

    def test_a_long_note_in_the_title_does_not_push_the_law_down(self) -> None:
        law = commit("bootstrap", "3 MAI 1978. - Loi relative aux vélos (NOTE : art. 3 modifié avec effet à une date indéterminée ; mise à jour au 30-12-2025)", "1978050303", "1978-08-22")
        others = [commit("bootstrap", f"{n} MAI 2001. - Loi modifiant la loi du 3 mai 1978 relative aux vélos", f"20010{n}", "2001-01-01") for n in range(10, 25)]
        _, rows, _ = self.run_find("Belgium", "--law", "loi 1978 vélos", pages=[[*others, law]])
        self.assertEqual((rows[0]["title"], rows[0]["number"]), ("3 MAI 1978. - Loi relative aux vélos", "1978050303"))

    def test_words_cannot_command_the_search(self) -> None:
        self.run_find("Germany", "--law", 'repo:x/y -"Miete" OR author:z', pages=[[]])
        self.assertEqual(self.asked, ["repo:legalize-dev/legalize-de bootstrap repo x/y miete or author z"])
        self.assertEqual(legalize.search("de", " :- "), ([], 0))

    def test_an_address_that_is_not_official_or_not_safe_is_not_handed_over(self) -> None:
        for address in ("https://example.org/{}", "", "javascript:x"):
            _, rows, _ = self.run_find("Netherlands", "--law", "Fietsenwet", pages=[[commit("bootstrap", "Fietsenwet", "BWBR1", "2020-01-01", address=address)], []])
            self.assertEqual(rows[0]["use"], "fazan sources get https://wetten.overheid.nl/", address)
        _, rows, _ = self.run_find("Netherlands", "--law", "Fietsenwet", pages=[[commit("bootstrap", "Fietsenwet", "BWBR1", "2020-01-01", address="https://wetten.overheid.nl/a;touch b")], []])
        self.assertEqual(rows[0]["use"], "fazan sources get 'https://wetten.overheid.nl/a;touch b'")

    def test_the_registry_makes_the_address_where_the_one_of_the_dataset_does_not_open_the_law(self) -> None:
        for country, number, use in (
            ("Sweden", "SFS-1977-480", "fazan sources get https://data.riksdagen.se/dokument/sfs-1977-480.html"),
            ("Austria", "AT-10002531", "fazan sources get 'https://www.ris.bka.gv.at/GeltendeFassung.wxe?Abfrage=Bundesnormen&Gesetzesnummer=10002531'"),
        ):
            _, rows, _ = self.run_find(country, "--law", number, pages=[[commit("bootstrap", "X", number, "2020-01-01", address="https://example.org/{}")], []])
            self.assertEqual(rows[0]["use"], use)

    def test_our_own_route_and_a_country_without_dataset_ask_nobody(self) -> None:
        for country, use in (("Spain", "fazan law boe search"), ("United Kingdom", "fazan search --uk"), ("Malta", "n-lex"), ("Finland", "finlex.fi")):
            _, rows, _ = self.run_find(country, "--law", "x", pages=[])
            self.assertIn(use, str(rows[0]["use"]))

    def test_nothing_found_and_a_refusal_are_told_apart(self) -> None:
        code, rows, _ = self.run_find("Germany", "--law", "Fahrradgesetz", pages=[[]])
        self.assertEqual((code, rows[0]["answer"], rows[1]["source"]), (EXIT_NOT_FOUND, "UNKNOWN", "de/laws"))
        code, rows, err = self.run_find("Germany", "--law", "Fahrradgesetz", pages=[[]], status=403)
        self.assertEqual((code, rows), (EXIT_UPSTREAM, []))
        self.assertIn("wait a minute", err)

    def test_every_country_with_a_dataset_leads_to_a_law_whose_dates_check_does_not_claim(self) -> None:
        for s in sources.registry()[1]:
            if s.get("legalize"):
                self.assertTrue(s.get("law") and not s.get("command"), s["id"])
                self.assertTrue(sources.is_national_law(s.get("law_page", s["url"])), s["id"])

    def test_text_saved_from_the_dataset_blocks_the_answer(self) -> None:
        text = "De eigenaar van een fiets zorgt voor een bel die op vijftig meter hoorbaar is."
        for url in ("https://raw.githubusercontent.com/legalize-dev/legalize-nl/main/nl/BWBR0000001.md", "https://github.com/legalize-dev/legalize-nl", "https://legalize.dev/nl/law/BWBR0000001"):
            with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                args = mock.Mock(out=str(Path(tmp) / "sources"), expect=None)
                sources._store(args, url, None, text.encode(), "text/plain", url, "2026-12-25T00:00:00Z", {})
                saved = next((Path(tmp) / "sources").glob("*.txt"))
                answer = Path(tmp) / "answer.md"
                answer.write_text(f'"{text}" [wet](sources/{saved.name})\n', encoding="utf-8")
                self.assertIn("official", str(evidence.verify(answer, {})["problems"]), url)


if __name__ == "__main__":
    unittest.main()
