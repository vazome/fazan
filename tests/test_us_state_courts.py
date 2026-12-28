"""Offline tests for fazan/us_state_courts.py, on small invented opinions set as each court sets its own."""
from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs

import httpx

from fazan import sources, us_state_courts as states
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_courts import CourtCase
from tests.us_print import Sheet, pdf


def printed(*pages: list[tuple[float, str]]) -> httpx.Response:
    """A PDF from the lines of its pages: (where a line begins, its words). An empty line leaves a gap."""
    sheets = []
    for lines in pages:
        sheet, y = Sheet(), 720.0
        for x, words in lines:
            if words:
                sheet.at(x, y, 12, words)
            y -= 14
        sheets.append(sheet)
    return httpx.Response(200, content=pdf(*sheets, wrong=False), headers={"content-type": "application/pdf"})


def web(text: str, status: int = 200) -> httpx.Response:
    return httpx.Response(status, text=f"<html><body>{text}</body></html>", headers={"content-type": "text/html; charset=utf-8"})


class TestIllinois(CourtCase):
    country = "us-il"
    FILE = "/resources/11111111-2222-3333-4444-555555555555/file"
    FRONT = [(250, "2031 IL 990123"), (200, "SUPREME COURT OF ILLINOIS"), (230, "(Docket No. 990123)"), (150, "ANNA KITE, Appellee, v. BEN STRING, Appellant."), (220, "Opinion filed June 9, 2021."), (0, "")]
    VOTES = [(126, "JUSTICE WIND delivered the judgment of the court, with opinion."), (126, "Justice Gale concurred in the judgment and opinion."), (126, "Justice Rope dissented, with opinion."), (0, "")]
    COURT = [
        (280, "OPINION"), (0, ""), (63, "¶ 1 A kite belongs to the person who holds the string, and the wind has no part"), (108, "in it. An appeal was timely filed on May 3, 2020, and the string was kept."), (63, "¶ 2 CONCLUSION"),
        (63, "¶ 3 The judgment is affirmed, with costs to the kite."),
    ]
    DISSENT = [(63, "¶ 4 JUSTICE ROPE, dissenting:"), (63, "¶ 5 I would hold that a kite belongs to nobody at all, and I say so to all who hold"), (108, "a string on a windy day.")]

    def row(self, number: str = "2031 IL 990123", day: str = "06/09/2021", kind: str = "Opinion", status: str = "Final") -> str:
        return f'<tr><td><a href="{self.FILE}">Kite v. String</a></td><td>{number}</td><td>{day}</td><td>Supreme Court</td><td>{kind}</td><td>{status}</td><td></td></tr>'

    def site(self, *rows: str, paper: httpx.Response | None = None, none: str = "No listings were found", more: str = "") -> Any:
        self.asked: list[dict[str, str]] = []

        def answer(request: httpx.Request) -> httpx.Response:
            if request.url.path.startswith("/resources/"):
                return paper or printed([*self.FRONT, *self.VOTES, *self.COURT], self.DISSENT)
            sent = {k.rpartition("$")[2]: v[0] for k, v in parse_qs(request.content.decode(), keep_blank_values=True).items()}
            form = 'Opinions<form><input type="hidden" name="__VIEWSTATE" value="x"><input type="hidden" name="ctl00$ctl04$hdnSortDirection" value="DESC">'
            if sent.get("ddlFilterFilingDate") == "Custom Date Range":
                form += '<input type="text" name="ctl00$ctl04$txtFilterFilingFrom" value="01/01/2021">'
            if not sent.get("__EVENTTARGET", "").endswith("ctl04$btnSearch"):
                return web(form)
            self.asked.append(sent)
            return web(form + (f'<table id="ctl04_gvDecisions">{"".join(rows)}</table>{more}' if rows else none))

        return answer

    def test_the_court_and_the_dissent_stand_apart(self) -> None:
        code, rows, err = self.ask("Kite v. String, 2031 IL 990123", self.site(self.row("2031 IL App (1st) 9901"), self.row()))
        self.assertEqual(code, 0, err)
        r = rows[1]
        self.assertEqual((r["id"], r["decision_date"], r["court"], r["state_of_text"], r["separate_opinions"], r["jurisdiction"]), ("2031 IL 990123", "2021-06-09", "Supreme Court (Illinois)", "Final", 1, "us"))
        self.assertIn("NOT KNOWN", r["later_history"])
        self.assertEqual((self.asked[0]["hdnSortDirection"], self.asked[0]["ddlFilterFilingDate"]), ("ASC", "Search All Years"))  # else the cases that cite it come first
        good = self.check("A kite belongs to the person who holds the string, and the wind has no part in it")
        self.assertEqual((good["result"], [w for w in good["warnings"] if "stand under" in w]), ("passed", []))
        self.assertEqual(self.check("An appeal was timely filed on May 3, 2020, and the string was kept")["result"], "passed")  # such a line is no stamp of a clerk
        self.assertEqual(self.check("A kite belongs to the person who cuts the string")["result"], "blocked")
        self.assertIn("Dissent", " ".join(self.check("I would hold that a kite belongs to nobody at all")["warnings"]))
        self.assertIn("Title, counsel", " ".join(self.check("Justice Gale concurred in the judgment and opinion")["warnings"]))

    def test_a_dissent_that_was_not_found_puts_the_whole_opinion_in_doubt(self) -> None:
        _, _, err = self.ask("2031 IL 990123", self.site(self.row(), paper=printed([*self.FRONT, *self.VOTES, *self.COURT], [(63, "¶ 4 Rope writes for himself."), (63, "¶ 5 The kite belongs to nobody at all on a windy day.")])))
        self.assertIn("could not be told", err)
        self.assertIn("Speaker not told", " ".join(self.check("A kite belongs to the person who holds the string")["warnings"]))

    def test_two_dissents_of_which_one_was_found(self) -> None:
        votes = [*self.VOTES[:-1], (126, "Justice Knot dissented, with opinion."), (0, "")]
        _, _, err = self.ask("2031 IL 990123", self.site(self.row(), paper=printed([*self.FRONT, *votes, *self.COURT], self.DISSENT)))
        self.assertIn("opinions of single judges: 2. Fazan found where 1", err)
        self.assertIn("Speaker not told", " ".join(self.check("A kite belongs to the person who holds the string")["warnings"]))

    def test_a_slip_order_and_a_day_that_the_text_does_not_have(self) -> None:
        number = "2031 IL App (4th) 990123-U"
        paper = printed([(250, number), *self.FRONT[1:], (126, "JUSTICE WIND delivered the judgment of the court."), (0, ""), (280, "ORDER"), (0, ""), *self.COURT[2:]])
        _, rows, err = self.ask(number, self.site(self.row(number, "06/10/2021", "Rule 23", "Slip"), paper=paper))
        self.assertEqual((rows[1]["type"], rows[1]["day_read_in"]), ("Rule 23", "list of the site"))
        for words in ("no precedent", 'calls this text "Slip"', "2021-06-10 stands in the list"):
            self.assertIn(words, err)

    def test_what_is_not_there(self) -> None:
        self.assertIn("does not show that there is none", self.refused("2031 IL 990123", self.site(), EXIT_NOT_FOUND))
        self.assertIn("2031 IL 990123-U", self.refused("2031 IL 990123", self.site(self.row("2031 IL 990123-U")), EXIT_NOT_FOUND))
        self.refused("2031 IL 990123", self.site(self.row(), paper=printed([(250, "2031 IL 555555"), *self.FRONT[1:], *self.COURT])), EXIT_NOT_FOUND)
        self.refused("2031 IL 990123", self.site(self.row(), paper=web("Sorry")), EXIT_UPSTREAM)
        self.refused("2031 IL 990123", self.site(none="Something else"), EXIT_UPSTREAM)
        self.refused("2031 IL 990123", web("Please wait"), EXIT_UPSTREAM)
        self.refused("990123", self.site(), EXIT_USAGE)

    def test_search(self) -> None:
        code, rows, err = self.find("held string", self.site(self.row(), self.row("", "09/17/1996"), more="Page$2"), "--from", "19960101", "--to", "20211231")
        self.assertEqual((code, [(r["id"], r["status"]) for r in rows]), (0, [("2031 IL 990123", "Final")]), err)
        self.assertEqual((self.asked[0]["txtFilterFilingFrom"], self.asked[0]["txtFilterFilingTo"], self.asked[0]["txtFilterName"]), ("01/01/1996", "12/31/2021", "held string"))
        self.assertIn("1 older ones have no number", err)
        self.assertIn("has more", err)
        self.assertEqual(self.find("string", self.site(self.row()), "--from", "20220101")[0], EXIT_UPSTREAM)  # the site kept to other days
        self.assertEqual(self.find("string", self.site())[0], EXIT_NOT_FOUND)
        self.assertEqual(self.find('kite "held string"', self.site())[0], EXIT_USAGE)
        self.assertIn("courts text us-il", sources.find("2019 IL App (1st) 181594")[0]["use"])


class TestSouthDakota(CourtCase):
    country = "us-sd"

    def paper(self, number: str = "2011 S.D. 14", filed: str = "OPINION FILED 03/02/11", aside: str = "ROPE, Retired Justice (concurring in part, dissenting in part).") -> httpx.Response:
        return printed([
            (72, "#99123-a-WK"), (72, number), (200, "IN THE SUPREME COURT"), (230, "OF THE"), (200, "STATE OF SOUTH DAKOTA"), (0, ""), (72, "ANNA KITE, Plaintiff and Appellee,"), (100, "v."), (72, "BEN STRING, Defendant and Appellant."), (0, ""), (330, filed),
        ], [
            (72, "#99123"), (72, "WIND, Justice"), (0, ""), (108, "[¶1.] A kite belongs to the person who holds the string, and the wind has no part"), (72, "in it."), (0, ""), (108, "[¶2.] GALE, Chief Justice, concurs."), (0, ""),
            (108, "[¶3.] ROPE, Retired Justice, concurs in part and dissents in part."), (0, ""), (72, aside), (0, ""), (108, "[¶4.] I would hold that a kite belongs to nobody at all."),
        ])

    def site(self, total: int = 24, paper: httpx.Response | None = None) -> Any:
        """A year of the list: ten on a page, the last first, titled as the old archive titles them."""
        self.pages: list[str] = []

        def answer(request: httpx.Request) -> httpx.Response:
            if request.url.path.startswith("/media/"):
                return paper or self.paper()
            asked = request.url.params
            if asked["archive"] == "false":
                return web("Supreme Court Opinions No results")
            page = int(asked.get("page", 1))
            self.pages.append(str(page))
            shown = range(total - 10 * (page - 1), max(total - 10 * page, 0), -1)
            rows = "".join(f'<tr><td>3/9/2011</td><td><a href="/media/ab{n}/99123.pdf">[Archive] KITE V. {"STRING" if n % 2 == 0 else "WIND"}, 2011 SD {n}</a></td><td>{n}</td></tr>' for n in shown)
            return web(f"Supreme Court Opinions Showing 1-10 of {total}<table>{rows}</table>")

        return answer

    def test_the_page_of_the_list_is_told_from_the_number(self) -> None:
        code, rows, err = self.ask("Kite v. String, 2011 SD 14", self.site())
        self.assertEqual((code, self.pages), (0, ["1", "2"]), err)
        r = rows[1]
        self.assertEqual((r["id"], r["decision_date"], r["day_on_list"], r["separate_opinions"]), ("2011 S.D. 14", "2011-03-02", "2011-03-09", 1))
        self.assertIn("filed on 2011-03-02, and the list of the site has 2011-03-09", err)
        good = self.check("A kite belongs to the person who holds the string, and the wind has no part in it")
        self.assertEqual((good["result"], [w for w in good["warnings"] if "stand under" in w]), ("passed", []))
        self.assertEqual(self.check("A kite belongs to the person who holds the wind")["result"], "blocked")
        self.assertIn("concurring in part and dissenting in part", " ".join(self.check("I would hold that a kite belongs to nobody at all")["warnings"]))

    def test_a_dissent_that_was_not_found(self) -> None:
        self.assertIn("opinions of single judges: 1. Fazan found where 0", self.ask("2011 S.D. 14", self.site(paper=self.paper(aside="Rope writes for himself.")))[2])
        self.assertIn("Speaker not told", " ".join(self.check("A kite belongs to the person who holds the string")["warnings"]))

    def test_two_opinions_of_single_judges_of_which_one_was_found(self) -> None:
        paper = self.paper()
        two = printed([(72, "#99123-a-WK"), (72, "2011 S.D. 14"), (200, "IN THE SUPREME COURT"), (200, "STATE OF SOUTH DAKOTA"), (330, "OPINION FILED 03/02/11"), (0, "")], [
            (72, "WIND, Justice"), (0, ""), (108, "[¶1.] A kite belongs to the person who holds the string, and the wind has no part"), (72, "in it."), (0, ""), (108, "[¶2.] KNOT, Justice, concurs specially."), (0, ""),
            (108, "[¶3.] ROPE, Justice, dissents."), (0, ""), (72, "Knot writes for himself."), (0, ""), (108, "[¶4.] A kite with two strings has two owners."), (0, ""), (72, "ROPE, Justice (dissenting)."), (0, ""), (108, "[¶5.] A kite belongs to nobody at all."),
        ])
        self.assertNotIn("opinions of single judges: 2", self.ask("2011 S.D. 14", self.site(paper=paper))[2])
        self.assertIn("opinions of single judges: 2. Fazan found where 1", self.ask("2011 S.D. 14", self.site(paper=two))[2])

    def test_what_is_not_there(self) -> None:
        self.refused("2011 S.D. 99", self.site(), EXIT_NOT_FOUND)
        self.refused("2011 S.D. 14", self.site(paper=self.paper(number="2011 S.D. 15")), EXIT_NOT_FOUND)
        self.refused("2011 S.D. 14", self.site(paper=self.paper(filed="CONSIDERED ON BRIEFS")), EXIT_NOT_FOUND)
        self.refused("2011 S.D. 14", web("Please wait"), EXIT_UPSTREAM)
        self.refused("2011 S.D. 14", web("Error", 403), EXIT_UPSTREAM)

    def test_search(self) -> None:
        code, rows, err = self.find("kite string", self.site())
        self.assertEqual((code, len(rows), rows[0]["id"]), (0, 5, "2011 S.D. 24"), err)
        self.assertIn("only the 10 newest were looked through", err)
        self.assertEqual(self.find("kite", self.site(), "--from", "20110101")[0], EXIT_USAGE)


class TestMaine(CourtCase):
    country = "us-me"

    def paper(self, number: str = "2031 ME 7", aside: str = "ROPE, J., with whom KNOT, J., joins, dissenting.", votes: str = "") -> httpx.Response:
        return printed([
            (72, "MAINE SUPREME JUDICIAL COURT Reporter of Decisions"), (72, f"Decision: {number}"), (72, "Docket: Kite-30-1"), (72, "Argued: January 8, 2021"), (72, "Decided: January 23, 2021"), (72, "Panel: WIND, C.J., and GALE, ROPE, and KNOT, JJ."), (72, votes), (0, ""), (0, ""),
            (250, "ANNA KITE"), (0, ""), (290, "v."), (0, ""), (250, "BEN STRING"), (0, ""), (72, "GALE, J."), (0, ""), (108, "[¶1] A kite belongs to the person who holds the string, and the wind has no part"), (72, "in it. See Hat v. Wind, 1999 ME 1, ¶ 3 (Rope, J., dissenting)."), (0, ""), (108, "The entry is:"),
            (200, "Judgment affirmed."), (0, ""), (72, aside), (0, ""), (108, "[¶2] I would hold that a kite belongs to nobody at all."),
        ])

    def test_an_opinion_by_number_or_address(self) -> None:
        paths: list[str] = []

        def answer(request: httpx.Request) -> httpx.Response:
            paths.append(request.url.path)
            return self.paper()

        for asked in ("2031 ME 7", "https://www.courts.maine.gov/courts/sjc/lawcourt/2031/31me007.pdf"):
            code, rows, err = self.ask(asked, answer)
            self.assertEqual(code, 0, err)
        self.assertEqual(paths[0], "/courts/sjc/lawcourt/2031/31me007.pdf")
        r = rows[1]
        self.assertEqual((r["id"], r["decision_date"], r["parties"], r["separate_opinions"]), ("2031 ME 7", "2021-01-23", "ANNA KITE v. BEN STRING", 1))
        good = self.check("A kite belongs to the person who holds the string, and the wind has no part in it")
        self.assertEqual((good["result"], [w for w in good["warnings"] if "stand under" in w]), ("passed", []))
        self.assertIn("Dissent", " ".join(self.check("I would hold that a kite belongs to nobody at all")["warnings"]))
        self.assertIn("courts text us-me", sources.find("2024 ME 10")[0]["use"])

    def test_two_opinions_of_single_judges_of_which_one_was_found(self) -> None:
        for votes, told in (("Majority: GALE, J. Concurrence: WIND, C.J. Dissent: ROPE, J., and KNOT, J.", True), ("Majority: GALE, J., and WIND, C.J. Dissent: ROPE, J., and KNOT, J.", False)):
            _, _, err = self.ask("2031 ME 7", self.paper(votes=votes))
            self.assertEqual("opinions of single judges: 2. Fazan found where 1" in err, told, err)
            self.assertEqual("Speaker not told" in " ".join(self.check("A kite belongs to the person who holds the string")["warnings"]), told)

    def test_what_is_not_there(self) -> None:
        self.refused("2031 ME 7", web("Not Found", 404), EXIT_NOT_FOUND)
        self.refused("2031 ME 7", self.paper(number="2031 ME 71"), EXIT_NOT_FOUND)
        self.refused("2031 ME 7", web("Error", 403), EXIT_UPSTREAM)
        self.assertIn("since 2019", self.refused("2010 ME 7", self.paper(), EXIT_NOT_FOUND))
        self.assertEqual(self.find("kite", self.paper())[0], EXIT_USAGE)


class TestWashington(CourtCase):
    country = "us-wa"
    SHEET = (
        "Opinion Information Sheet. <table><tr><td>Docket Number:</td><td>990,123-4</td></tr><tr><td>Title of Case:</td><td>Kite v. String</td></tr><tr><td>File Date:</td><td>02/15/2021</td></tr></table>"
        '<p>{court}</p><table><tr><td>Rope</td><td>{role}</td></tr></table><a href="/opinions/pdf/D2 9901234 Order and Opinion.pdf">View</a>'
    )

    def paper(self, order: str = "", kind: str = "", number: str = "No. 990123-4") -> httpx.Response:
        return printed([(72, order), (100, "IN THE SUPREME COURT OF THE STATE OF WASHINGTON"), (0, ""), (72, "ANNA KITE, Respondent, v. BEN STRING, Petitioner."), (300, number), (300, kind), (300, "Filed: February 15, 2021"), (0, "")], [
            (108, "GALE, J.—A kite belongs to the person who holds the string, and the wind has no part"), (72, "in it."), (0, ""), (108, "The judgment is affirmed."),
        ], [(108, "ROPE, J. (dissenting)—I would hold that a kite belongs to nobody at all."), (72, "I respectfully dissent.")])

    def site(self, paper: httpx.Response | None = None, role: str = "Dissent Author", sheet: str = "") -> Any:
        def answer(request: httpx.Request) -> httpx.Response:
            if "/pdf/" in request.url.path:
                return paper or self.paper()
            if request.url.params["fa"] == "opinions.showOpinion":
                return web(sheet or self.SHEET.format(court="Supreme Court of the State of Washington", role=role))
            row = '<tr><td>{}</td><td><A HREF="/opinions/index.cfm?fa=opinions.showOpinion&filename=9901234MAJ">990,123-4</A></td><td>* Kite v. {}</td><td>Majority Opinion</td></tr>'
            return web(f'{request.url.params["fileYear"]} Opinions<table>{row.format("Feb. 15, 2021", "String")}{row.format("Sept. 03, 2021", "Wind")}</table>' if request.url.params["crtLevel"] == "S" else f'{request.url.params["fileYear"]} Opinions')

        return answer

    def test_an_opinion_by_docket_number(self) -> None:
        for asked in ("990,123-4", "Kite v. String, No. 990123-4-II", "https://www.courts.wa.gov/opinions/pdf/9901234.pdf"):
            code, rows, err = self.ask(asked, self.site())
            self.assertEqual(code, 0, err)
        r = rows[1]
        self.assertEqual((r["id"], r["decision_date"], r["parties"], r["separate_opinions"], r["court"]), ("No. 990123-4", "2021-02-15", "Kite v. String", 1, "Supreme Court (Washington State)"))
        good = self.check("A kite belongs to the person who holds the string, and the wind has no part in it")
        self.assertEqual((good["result"], [w for w in good["warnings"] if "stand under" in w]), ("passed", []))
        self.assertIn("Dissent", " ".join(self.check("I would hold that a kite belongs to nobody at all")["warnings"]))

    def test_an_order_before_it_and_an_opinion_without_weight(self) -> None:
        _, rows, err = self.ask("990123-4", self.site(self.paper(order="ORDER AMENDING OPINION", kind="UNPUBLISHED OPINION")))
        self.assertEqual(rows[1]["type"], "unpublished opinion")
        self.assertIn("an order that came later", err)
        self.assertIn("General Rule 14.1", err)

    def test_a_second_opinion_that_was_not_found(self) -> None:
        _, _, err = self.ask("990123-4", self.site(role="Dissent Author</td></tr><tr><td>Knot</td><td>Concurrence Author"))
        self.assertIn("opinions of single judges: 2.", err)
        self.assertIn("Speaker not told", " ".join(self.check("A kite belongs to the person who holds the string")["warnings"]))

    def test_what_is_not_there(self) -> None:
        self.refused("990123-4", self.site(sheet="The requested opinion can not be found."), EXIT_NOT_FOUND)
        self.refused("990123-4", self.site(sheet="You have encountered an Error."), EXIT_UPSTREAM)
        self.refused("990123-4", self.site(web("Error")), EXIT_UPSTREAM)
        self.refused("990123-4", self.site(self.paper(number="No. 990124-4")), EXIT_NOT_FOUND)
        self.refused("990123-4", web("Error", 403), EXIT_UPSTREAM)

    def test_search(self) -> None:
        code, rows, err = self.find("kite", self.site(), "--from", "20210301", "--to", "20211231")
        self.assertEqual((code, [(r["decision_date"], r["title"]) for r in rows]), (0, [("2021-09-03", "Kite v. Wind")]), err)
        self.assertEqual(self.find("kite", self.site(), "--from", "20150101", "--to", "20211231")[0], EXIT_USAGE)
        self.assertEqual(self.find("kite", web("Please wait"), "--from", "20210101", "--to", "20211231")[0], EXIT_UPSTREAM)


class TestOpenings(CourtCase):
    def test_a_quotation_of_a_dissent_opens_no_opinion(self) -> None:
        for opens, court, aside, text in (
            (states._il_opens, "OPINION", "¶ 9 CHIEF JUSTICE KITE, concurring in part and dissenting in part:", "Justice Kite, dissenting: a kite is free."),
            (states._sd_opens, "KITE, Chief Justice (on reassignment).", "KITE, Justice (concurring specially).", "KITE, Chief Justice, and ROPE, Justice, concur."),
            (states._me_opens, "KITE, J.", "KITE, S.J., concurring in part and dissenting in part.", "State v. Hat, 1999 ME 1 (Kite, J., dissenting)."),
            (states._wa_opens, "KITE, A.C.J. — A kite", "KITE, J. (concurring in dissent)—A kite", "KITE, J., concurs."),
        ):
            with self.subTest(court):
                self.assertEqual(opens(court).kind, "court")
                self.assertNotIn(opens(aside).kind, ("court", "curiam"))
                self.assertIsNone(opens(text))
