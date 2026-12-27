"""Offline tests for fazan/treaty_status.py, on invented states in the form of the lists of the HCCH and the UN."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

import httpx

from fazan import evidence, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase

ROOT = "/en/instruments/conventions/status-table/"
HEADS = ("Contracting Party", "S 1", "R/A/S2", "Type3", "EIF4", "EXT5", "Auth6", "Res/D/N/DC7")


def row(name: str, signed: str = "", joined: str = "1-I-2000", how: str = "R", since: str = "1-IV-2000", link: str = "", notes: str = "", ext: str = "") -> str:
    kind = f'<a href="{ROOT}{link}">{how}</a>' if link else how
    res = f'<a href="{ROOT}{notes}">Res</a><span class="alleenprinten">24</span>' if notes else '<span class="alleenprinten"></span>'
    return "<tr>" + "".join(f"<td>\n {c}\n</td>" for c in (name, signed, joined, kind, since, ext, "1", res)) + "</tr>"


def page(content: str) -> httpx.Response:
    return httpx.Response(200, html=f'<html><body><div class="menu">Menu</div><div class="page-content"><div class="container">{content}</div></div></body></html>')


def table(*rows: str, number: str = "28", said: int | None = None, heads: tuple[str, ...] = HEADS) -> httpx.Response:
    return page(
        f"<h2>{number}: Convention of 1 May 1980 on Kites</h2><p>Last update: 14-XI-2022<br>Number of Contracting Parties to this Convention: {len(rows) if said is None else said}</p>"
        f"<table><thead><tr>{''.join(f'<th>{h}</th>' for h in heads)}</tr></thead><tbody>{''.join(rows)}</tbody></table>"
    )


def accepted(state: str, *rows: tuple[str, str, str]) -> httpx.Response:
    cells = "".join(f"<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>" for a, b, c in rows)
    return page(f"<h2>{state}</h2><table><thead><tr><th>Accession accepted by / Entry into force between {state} and</th><th>x</th><th>y</th></tr></thead><tbody>{cells}</tbody></table>")


ROWS = (
    row("Kiteland"), row("Windland", since="1-VI-1990", notes="notifications/?csid=1&amp;disp=resdn"), row("Stringland", how="A*", joined="9-III-2010", since="1-VI-2010", link="acceptances/?mid=7"),
    row("Calmland", how="A**", link="notifications/?csid=2&amp;disp=type"), row("Paperland", signed="1-I-1981", joined="", how="", since=""), row("Kiteland (Islands)", since="1-I-2090"), row("Glideland", how="Den"),
)
PAGES = {
    "cid=24": table(*ROWS),
    "mid=7": accepted("Stringland", ("Windland", "10-II-2011", "1-V-2011")),
    "csid=1": page("<h2>Reservations</h2><p>Windland will not pay the costs of a kite.</p>"),
    "csid=2": page("<h2>Type</h2><p>Kiteland objected to the accession of Calmland.</p>"),
}


class StatusCase(EsCase):
    def saved_by(self, argv: list[str], serve) -> tuple[int, list[dict], str]:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "sources"
        return self.run_cli([*argv, "--out", str(self.folder)], serve)

    def text(self) -> str:
        return next(self.folder.glob("*.md")).read_text(encoding="utf-8")

    def nothing(self) -> bool:
        return not self.folder.exists()


class TestHague(StatusCase):
    def ask(self, *argv: str, **pages: httpx.Response) -> tuple[int, list[dict], str]:
        given = {**PAGES, **{k.replace("_", "="): v for k, v in pages.items()}}

        def serve(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.host, "www.hcch.net")
            return next((v for k, v in given.items() if k in str(request.url)), httpx.Response(404))

        return self.saved_by(["treaty", "hague", *argv], serve)

    def test_a_state_with_its_reservation(self) -> None:
        code, (r,), err = self.ask("28", "Windland")
        self.assertEqual(code, 0, err)
        self.assertEqual((r["kind"], r["official"], r["id"], r["in_force_since"], r["list_updated"]), ("document", True, "HCCH 28", "Windland 1990-06-01", "2022-11-14"))
        self.assertIn("Entry into force for Windland: 1990-06-01", self.text())
        self.assertIn("Windland will not pay the costs of a kite.", self.text())
        self.assertNotIn("Menu", self.text())

    def test_the_words_of_the_list_can_be_checked(self) -> None:
        self.ask("child abduction", "Windland")
        name = next(self.folder.glob("*.md")).name
        answer = self.folder.parent / "answer.md"
        for quote, result in (("Entry into force for Windland: 1990-06-01", "passed"), ("Entry into force for Windland: 1991-06-01", "blocked")):
            answer.write_text(f'The list says "{quote}" [HCCH](sources/{name}).\n')
            self.assertEqual(evidence.verify(answer, {}, general=True)["result"], result)

    def test_an_accession_counts_only_with_those_that_accepted_it(self) -> None:
        code, _, err = self.ask("28", "Stringland", "--with", "Windland")
        self.assertEqual(code, 0, err)
        self.assertIn("Accession of Stringland accepted by Windland: 2011-02-10. In force between the two since: 2011-05-01.", self.text())
        for argv in (("Stringland", "--with", "Kiteland"), ("Kiteland", "--with", "Stringland")):
            code, _, err = self.ask("28", *argv)
            self.assertEqual(code, 0, err)
            self.assertIn("not shown to be in force between", self.text())
            self.assertIn("not shown to be in force between", err)
            self.assertNotIn("In force for both states since", self.text())
        _, _, err = self.ask("28", "Stringland")
        self.assertIn("does not count towards every state", err)

    def test_two_states_without_such_a_list(self) -> None:
        self.ask("28", "Kiteland", "--with", "Windland")
        self.assertIn("In force for both states since 2000-04-01", self.text())
        for other in ("Calmland", "Paperland", "Glideland"):
            self.ask("28", "Kiteland", "--with", other)
            self.assertNotIn("In force for both states since", self.text())
        self.ask("28", "Calmland")
        self.assertIn("Kiteland objected to the accession of Calmland.", self.text())
        self.ask("28", "Calmland", "--with", "Windland")
        self.assertIn("whether it withdrew the objection", self.text())

    def test_what_is_not_in_force(self) -> None:
        self.ask("28", "Paperland")
        self.assertIn("gives no day of entry into force for Paperland", self.text())
        self.ask("28", "Kiteland (Islands)")
        self.assertIn("NOT YET IN FORCE for Kiteland (Islands)", self.text())

    def test_a_name_that_is_not_there_is_no_proof(self) -> None:
        for name in ("Landland", "Kite", "Iceland"):
            code, _, err = self.ask("28", name)
            self.assertEqual((code, self.nothing()), (EXIT_NOT_FOUND, True))
            self.assertIn("does not show that the state is no party", err)
        self.assertEqual(self.ask("28", "kiteland")[0], 0)  # one exact name, though another begins with it

    def test_a_convention_that_is_not_known_or_not_clear(self) -> None:
        for asked in ("99", "kites", "maintenance", ""):
            self.assertEqual(self.ask(asked, "Kiteland")[0], EXIT_USAGE)
            self.assertEqual(self.requests, [])

    def test_a_page_of_another_form_saves_nothing(self) -> None:
        wrong = {
            "another convention": table(*ROWS, number="14"), "not whole": table(*ROWS, said=103), "other columns": table(*ROWS, heads=(*HEADS[:4], "Auth", "EXT", "EIF", "Res")), "a day": table(row("Windland", since="June 1990")),
            "a sign": table(row("Windland", how="Z")), "no rows": table(), "a number": table(row("Windland", since="1-XIII-1990")), "error": httpx.Response(403, text="x"), "empty": httpx.Response(200, text=""),
            "check": httpx.Response(200, html="<html><title>Just a moment...</title></html>"), "missing cells": table("<tr><td>Windland</td><td>1-I-2000</td></tr>"),
            "a link outside": table(row("Windland").replace('<span class="alleenprinten">', '<a href="https://kites.example/">Res</a><span class="alleenprinten">')),
        }
        for name, answer in wrong.items():
            with self.subTest(name):
                code, rows, err = self.ask("28", "Windland", cid_24=answer)
                self.assertEqual((code, rows, self.nothing()), (EXIT_UPSTREAM, [], True), err)

    def test_a_list_of_acceptances_of_another_state_saves_nothing(self) -> None:
        for answer in (accepted("Kiteland", ("Windland", "10-II-2011", "1-V-2011")), page("<h2>Stringland</h2>"), httpx.Response(500), accepted("Stringland", ("Windland", "1-I-2011", "1-V-2011"), ("Windland", "1-I-2012", "1-V-2012"))):
            code, _, err = self.ask("28", "Stringland", "--with", "Windland", mid_7=answer)
            self.assertEqual((code, self.nothing()), (EXIT_UPSTREAM, True), err)

    def test_the_finder_knows_the_command(self) -> None:
        self.assertIn("fazan law treaty hague", str(sources.find("HCCH")))


def xml(*rows: tuple[str, str, str], parties: object = None, chapter: str = "V", number: str = "2", sub: str = "", more: str = "") -> httpx.Response:
    entries = "".join(f"<Row>{''.join(f'<Entry>{c}</Entry>' for c in r)}</Row>" for r in rows)
    text = (
        f'<?xml version="1.0" encoding="ISO-8859-1"?><Document><Treaty><Header><Chapter><Header>CHAPTER {chapter}</Header></Chapter><ExternalData><Numsect>{number}</Numsect>{sub}<Titlesect>Convention on Kites</Titlesect><Conclusion>Geneva, 1 May 1951</Conclusion>'
        f"<EIF><Labeltext>22 April 1954, in accordance with article 43.</Labeltext></EIF><Status><Parties>{len(rows) if parties is None else parties}</Parties></Status></ExternalData></Header>"
        f"<Participants><Table><TGroup><Thead><Row><Entry>Participant</Entry><Entry>Signature</Entry><Entry>Accession(a), Ratification</Entry></Row></Thead><Tbody><Rows>{entries}</Rows></Tbody></TGroup></Table></Participants>{more}</Treaty></Document>"
    )
    return httpx.Response(200, content=text.encode("latin-1"), headers={"content-type": "text/html"})


MARK = "&lt;superscript&gt;7&lt;/superscript&gt;"
UN_ROWS = (("Kiteland" + MARK, "", " 14 Aug\t 1978 a"), ("Windland", "1 May 1951", "  1 Nov\t 1954 "), ("Paperland", "1 May 1951", ""))
MORE = (
    "<Declarations><Declaration><Participant>Kiteland" + MARK + "</Participant><text type='para'>&lt;i&gt;Article 26 &lt;/i&gt; is only a wish.</text></Declaration><Declaration><Participant>Windland</Participant><text>Nothing of Kiteland.</text></Declaration></Declarations>"
    "<Objections><Objection><Participant>Windland</Participant><text>The wish of Kiteland is not accepted.</text></Objection></Objections><EndNotes><Note><index>7</index><text>Kiteland withdrew a reservation.</text></Note><Note><index>8</index><text>Other.</text></Note></EndNotes>"
)
GONE = httpx.Response(302, headers={"location": "https://treaties.un.org/Pages/PageNotFound.aspx"})


class TestUn(StatusCase):
    def ask(self, *argv: str, answer: httpx.Response | None = None) -> tuple[int, list[dict], str]:
        def serve(request: httpx.Request) -> httpx.Response:
            if "PageNotFound" in str(request.url):
                return httpx.Response(200, html="<html>not found</html>")
            if answer is not None:
                return answer
            return xml(*UN_ROWS, more=MORE) if "/Volume%20I/Chapter%20V/V-2.en.xml" in str(request.url) else GONE

        return self.saved_by(["treaty", "un", *argv], serve)

    def test_a_state_with_its_reservation(self) -> None:
        for number in ("V-2", "v.2"):
            code, (r,), err = self.ask(number, "Kiteland")
            self.assertEqual((code, r["id"], r["joined_on"], r["official"]), (0, "UNTC V-2", "1978-08-14", True), err)
        text = self.text()
        self.assertIn("Article 26 is only a wish.", text)
        self.assertIn("Note 7: Kiteland withdrew a reservation.", text)
        self.assertIn("Objections of these states name Kiteland and are not printed here: Windland.", text)
        self.assertNotIn("Nothing of Kiteland", text)
        self.assertNotIn("Note 8", text)
        self.assertIn("not the day the treaty began to bind", err)

    def test_the_words_of_the_list_can_be_checked(self) -> None:
        self.ask("V-2", "Kiteland")
        name = next(self.folder.glob("*.md")).name
        answer = self.folder.parent / "answer.md"
        answer.write_text(f'Kiteland said "Article 26 is only a rule." [UN](sources/{name}).\n')
        self.assertEqual(evidence.verify(answer, {}, general=True)["result"], "blocked")

    def test_what_is_not_in_force(self) -> None:
        _, _, err = self.ask("V-2", "Paperland")
        self.assertIn("A signature alone does not bind", self.text())
        self.assertIn("A signature alone does not bind", err)

    def test_a_name_that_is_not_there_is_no_proof(self) -> None:
        code, _, err = self.ask("V-2", "Calmland")
        self.assertEqual((code, self.nothing()), (EXIT_NOT_FOUND, True))
        self.assertIn("does not show that the state is no party", err)

    def test_a_convention_that_is_not_known_or_not_clear(self) -> None:
        for asked in ("refugees", "5", "../V-2", "V-2/x"):
            self.assertEqual(self.ask(asked, "Kiteland")[0], EXIT_USAGE)
        self.assertEqual(self.ask("V-99", "Kiteland")[0], EXIT_NOT_FOUND)

    def test_a_page_of_another_form_saves_nothing(self) -> None:
        for answer in (
            xml(*UN_ROWS, chapter="IV"), xml(*UN_ROWS, number="3"), xml(*UN_ROWS, sub="<Subnumsect>a</Subnumsect>"), xml(*UN_ROWS, parties=146), xml(*UN_ROWS, parties="?"), xml(), xml(("Kiteland", "", "1 May 1951 a"), ("Kiteland", "", "")),
            xml(("Kiteland", "x")), httpx.Response(200, html="<html>Just a moment</html>"), httpx.Response(403), httpx.Response(200, content=b"<?xml version='1.0'?><broken>"),  # type: ignore[arg-type]
        ):
            code, rows, err = self.ask("V-2", "Kiteland", answer=answer)
            self.assertEqual((code, rows, self.nothing()), (EXIT_UPSTREAM, [], True), err)

    def test_the_finder_knows_the_command(self) -> None:
        self.assertIn("fazan law treaty un", str(sources.find("United Nations Treaty Collection")))


if __name__ == "__main__":
    unittest.main()
