"""Laws of the Northern Territory in the Word files of its site, on a small invented act: what a section said on each date, and what stops a wrong answer."""
from __future__ import annotations

import unittest
from unittest import mock

from fazan import au_states, au_states_nt
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM
from fazan.act import recognise
from fazan.applicable import gap_id
from fazan.au_states import LIMITS, NEVER, Unit
from fazan.au_states_files import covers
from fazan.au_states_nt import File, began, pieces
from fazan.passages import RULES
from tests.country import CountryCase
from tests.msdoc_file import Line, doc

OLD = "The keeper of a jetty must light one lantern for every forty metres of the jetty."
NEW = "The keeper of a jetty must light one lantern for every twenty metres of the jetty."
RULE = "Section 7 as amended applies only to a jetty built after the commencement of this Division."
SITE = "https://legislation.nt.gov.au"
PAGE = f"{SITE}/en/Legislation/jetties-act-2010"
HISTORY = f"{SITE}/Pages/Act%20History?itemId=aaaaaaaa-1111-2222-3333-444444444444"
WORD = f"{SITE}/api/sitecore/Act/Word"
AMENDING = (("row", "Jetties (Lanterns) Amendment Act 2023 (Act No. 50, 2023)"), ("row", "Assent date", "11 May 2023"), ("row", "Commenced", "1 June 2023 (Gaz G20, 25 May 2023, p 1)"))


def section(number: str, title: str, *lines: str) -> list[Line]:
    return [("New Section Heading", f"{number}\t{title}"), *(("Subsection", x) for x in lines)]


def file(day: str, *body: list[Line], began: str = "1 July 2010 (Gaz G25, 24 June 2010, p 3)", laws: tuple[Line, ...] = (), changes: tuple[str, ...] = (), assent: str = "10 June 2010", more: tuple[Line, ...] = ()) -> bytes:
    notes = [("EndNotes", "ENDNOTES"), ("Normal", "1\tKEY"), ("Normal", "amd = amended\tod = order"), ("Normal", "2\tLIST OF LEGISLATION"), ("row", "Jetties Act 2010 (Act No. 12, 2010)"), ("row", "Assent date", assent), ("row", "Commenced", began), *laws]
    return doc(
        ("ShortTitle", "JETTIES ACT 2010"), ("Normal", f"As in force at {day}"), ("TOC 5", "7\tLanterns\t1"), ("Normal", f"As in force at {day}"), ("LongTitle", "An Act to keep jetties lit"), ("Part Heading", "Part 1\tLights"),
        *(line for part in body for line in part), *notes, *more, ("Normal", "4\tLIST OF AMENDMENTS"), *(("Normal", c) for c in changes),
    )


def page(word: str = "Act/Word?id=1", history: bool = True, title: str = "JETTIES ACT 2010") -> bytes:
    link = "<a href='/Pages/Act History?itemId=aaaaaaaa-1111-2222-3333-444444444444'>View</a>" if history else ""
    return f"<html><body><h2>Northern Territory Legislation</h2><h3>{title} <br/></h3><a href='{SITE}/api/sitecore/{word}'>x.doc</a>{link}</body></html>".encode()


def history(*rows: tuple[str, str, int]) -> bytes:
    told = "".join(f"<tr><td>JETTIES ACT 2010</td><td>{a}</td><td>{b}</td><td>Act</td><td>Amended</td><td><a href='{WORD}_History?id={n}'>Word</a></td></tr>" for a, b, n in rows)
    return f"<html><body><h2>Northern Territory Legislation</h2><table><tr><th>Start Date</th></tr>{told}</table></body></html>".encode()


def titles(*rows: tuple[str, str]) -> bytes:
    links = "".join(f"<a href='{link}' onclick=\"replaceHistory('header_act_acc_J')\">{title}</a>" for title, link in rows)
    return f"<html><body><h2>Northern Territory Legislation</h2>{links}</body></html>".encode()


class NorthernTerritory(CountryCase):
    module = au_states
    place = "au-nt"
    act = "au-nt/jetties-act-2010"
    article = "7"

    def setUp(self) -> None:
        super().setUp()
        self.site[PAGE] = page()
        self.site[HISTORY] = history(("01/07/2010", "01/06/2023", 9))
        self.old(section("7", "Lanterns", f"(1)\t{OLD}"))
        self.new(section("7", "Lanterns", f"(1)\t{NEW}"), self.TRANSITION, laws=AMENDING, changes=("s 7\tamd No. 50, 2023, s 4", "pt 9", "div 2 hdg\tins No. 50, 2023, s 5", "s 90\tins No. 50, 2023, s 5"))
        self.site[f"{SITE}/en/LegislationPortal/Acts/By-Year"] = (
            "<html><body>Northern Territory Legislation<table><tr><td></td><td>50</td>"
            f"<td><a href='~/link.aspx?_id={'B' * 32}&amp;_z=z&amp;format=assented' onclick=\"replaceHistory('header_2023')\">Jetties (Lanterns) Amendment Act 2023</a></td></tr></table></body></html>"
        ).encode()
        self.site[f"{SITE}/~/link.aspx?_id={'B' * 32}&_z=z&format=assented"] = page("Bill/AWord?id=5", history=False, title="Jetties (Lanterns) Amendment Act 2023")
        self.made(("Section Heading", "Section 7 amended"), ("Amending Section", "Section 7(1)"), ("Section text", "omit, insert"))

    TRANSITION: list[Line] = [("Part Heading", "Part 9\tTransitional matters"), ("Division Heading", "Division 2\tJetties (Lanterns) Amendment Act 2023"), *section("90", "Application of section 7", RULE)]

    def old(self, *body: list[Line], day: str = "1 July 2010", **how: object) -> None:
        self.site[f"{WORD}_History?id=9"] = file(day, *body, **how)

    def new(self, *body: list[Line], day: str = "1 June 2023", **how: object) -> None:
        self.site[f"{WORD}?id=1"] = file(day, *body, **how)

    def made(self, *lines: Line) -> None:
        heads = [("Section Heading", "Commencement"), ("Section text", "This Act commences on the day fixed by the Administrator."), *lines]
        contents = [("TOC 5", f"{n}\t{title}\t1") for n, (_, title) in enumerate((h for h in heads if h[0] == "Section Heading"), 2)]
        self.site[f"{SITE}/api/sitecore/Bill/AWord?id=5"] = doc(("ShortTitle", "JETTIES (LANTERNS) AMENDMENT ACT 2023"), *contents, ("LongTitle", "An Act to amend the Jetties Act 2010"), *heads, counted={"Section Heading"})

    def stops(self, code: int, *args: str, article: str | None = None, act: str = "") -> str:
        with self.assertRaises(SystemExit) as stop, mock.patch.object(au_states, "die", side_effect=au_states.die) as one, mock.patch.object(au_states_nt, "die", side_effect=au_states_nt.die) as two:
            self.compare(*args, article=article, act=act)
        self.assertEqual(stop.exception.code, code)
        return str(one.call_args or two.call_args)

    def gaps(self, record: dict[str, object]) -> str:
        return " ".join(g for g in record["gaps"] if g != LIMITS)

    def test_two_wordings_and_the_rule_in_the_act(self) -> None:
        record, text = self.compare("2022-01-01", "2024-01-01")
        self.assertEqual((record["decision"], record["article"], record["id"], record["official"]), ("choose", "Section 7", self.act, True))
        for words in (f"(1) {OLD}", f"(1) {NEW}", "### 7 — Section 7: Lanterns [text of the act since 20100701]", "[text of the act since 20230601]", "s 7 amd No. 50, 2023, s 4", "This is not an official version"):
            self.assertIn(words, text)
        self.assertIn(RULE, text.partition(RULES)[2])
        self.assertIn("### 2 — Section 2: Commencement", text.partition(RULES)[2], "Word counts the sections of an act as it was passed")
        self.assertEqual(record["changing_acts"], [{"id": self.act, "rules": 1}, {"id": "au-nt/no-50-of-2023", "rules": 0}])
        self.assertTrue(all(b.startswith(SITE) for b in self.asked))

    def test_an_answer_needs_the_words_of_its_day_and_the_rule(self) -> None:
        days = ("2022-01-01", "2024-01-01")
        record, _ = self.compare(*days)
        file = self.file(record)
        rest = f'"{RULE}" [rule]({file}#rule). ' + " ".join(f"This was not looked into [open point]({file}#{gap_id(g)})." for g in record["gaps"])
        self.assertEqual(self.check(f'It said "{OLD}" [s 7]({file}#day1). {rest}', *days), "passed ")
        self.assertIn("not of 20240101", self.check(f'It said "{OLD}" [s 7]({file}#day2). {rest}', *days))
        self.assertIn("not found word for word", self.check(f'It said "{OLD.replace("forty", "fifty")}" [s 7]({file}#day1). {rest}', *days))

    def test_the_text_of_a_day(self) -> None:
        for day, words in (("2023-05-31", OLD), ("2023-06-01", NEW)):
            record, text = self.run_law("text", self.act, "--article", "7", "--as-of", day)
            self.assertIn(words, text, day)
            self.assertEqual((record["act_status"], record["unmerged_changes"]), ("in_force", []))
        self.assertIn(NEW, self.run_law("text", self.act)[1])

    STEPS = "s 7: 1 July 2012 (Gaz G24, 13 June 2012, p 1); pt 9: nc; rem: 1 July 2010 (s 2)"

    def test_an_act_that_commenced_in_steps(self) -> None:
        """The first version of an act is no proof that each section had started."""
        body = (section("7", "Lanterns", OLD), section("8", "Oil", "Oil must be clean."), [("Part Heading", "Part 9\tFees")], section("91", "Fee", "The fee is one dollar."))
        self.old(*body, began=self.STEPS)
        self.new(*body, began=self.STEPS)
        self.assertEqual(self.compare("2011-01-01")[0]["act_status"], {"day1": "not_yet_in_force", "today": "in_force"})
        self.assertIn("its endnotes say that it started on 20120701", self.compare("2011-01-01")[1])
        self.assertEqual(self.compare("2011-01-01", article="8")[0]["act_status"]["day1"], "in_force")
        self.assertEqual(self.compare("2012-07-01")[0]["act_status"]["day1"], "in_force")
        self.assertEqual(self.compare("2020-01-01", article="91")[0]["act_status"], {"day1": "not_yet_in_force", "today": "not_yet_in_force"})

    def test_steps_that_leave_a_section_open_block(self) -> None:
        for told in ("div 3: 1 July 2012; rem: 1 July 2010", "1 July 2012 (other than s 7)", "s 7(2): 1 July 2012; rem: 1 July 2010", "see s 2"):
            self.old(section("7", "Lanterns", OLD), began=told)
            self.new(section("7", "Lanterns", OLD), began=told)
            record, text = self.compare("2011-01-01")
            self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"), told)
            self.assertIn("commenced in steps", self.gaps(record))

    def test_a_section_written_anew_later_does_not_wait_for_the_act(self) -> None:
        told = "div 3: nc; rem: 1 July 2010"
        self.new(section("7", "Lanterns", NEW), began=told, laws=AMENDING, changes=("s 7\tsub No. 50, 2023, s 4",))
        self.assertEqual(self.run_law("text", self.act, "--article", "7", "--as-of", "2024-01-01")[0]["act_status"], "in_force")

    def test_a_change_that_counts_from_a_day_before_its_act(self) -> None:
        laws = (AMENDING[0], ("row", "Assent date", "11 August 2023"), ("row", "Commenced", "s 4: 1 March 2023 (s 2(2)); rem: 1 June 2023"))
        self.new(section("7", "Lanterns", NEW), laws=laws, changes=("s 7\tamd No. 50, 2023, s 4",))
        record, _ = self.compare("2023-04-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("with effect from 2023-03-01", self.gaps(record))
        self.assertEqual(self.compare("2023-02-01")[0]["act_status"]["day1"], "in_force")

    def test_repealed_inserted_and_missing_sections(self) -> None:
        self.old(section("7", "Lanterns", OLD), section("8", "Oil", "Oil must be clean."))
        self.new(section("7", "Lanterns", OLD), section("9A", "Rope", "Rope must be new."), laws=AMENDING, changes=("s 8\tamd No. 50, 2023, s 5", "rep No. 50, 2023, s 6", "ss 9A –", "9B\tins No. 50, 2023, s 7"))
        self.assertEqual(self.compare("2022-01-01", article="8")[0]["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.assertEqual(self.compare("2022-01-01", article="9A")[0]["act_status"], {"day1": "not_yet_in_force", "today": "in_force"})
        self.assertIn("has no Section 99", self.stops(EXIT_NOT_FOUND, "2022-01-01", article="99"))

    def test_days_without_a_text(self) -> None:
        self.assertEqual(self.compare("2010-06-20")[0]["act_status"]["day1"], "not_yet_in_force")
        self.site[HISTORY] = history(("01/07/2012", "01/06/2023", 9))
        self.assertEqual(self.compare("2011-01-01")[0]["decision"], "incomplete")
        self.site[HISTORY] = history(("01/07/2010", "01/01/2020", 9))
        self.assertIn("no single version", self.gaps(self.compare("2021-01-01")[0]))

    def test_a_file_of_another_day_is_not_taken(self) -> None:
        self.old(section("7", "Lanterns", OLD), day="1 July 2015")
        record, _ = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("text of 2015-07-01", self.gaps(record))

    def test_a_site_that_fails_is_not_an_act_that_is_missing(self) -> None:
        self.site[f"{WORD}?id=1"] = b"<html>busy</html>"
        self.assertIn("no usable Word file", self.stops(EXIT_UPSTREAM, "2022-01-01"))
        self.site[PAGE] = b"<html>busy</html>"
        self.assertIn("no usable answer", self.stops(EXIT_UPSTREAM, "2022-01-01"))

    def test_the_code_in_a_schedule(self) -> None:
        """Endnotes write SCHEDULE I above the changes of a code. A second schedule can have the same number."""
        code = [("Schedule Heading", "Schedule I\tCode of Jetties"), *section("7", "Lanterns", NEW), *section("20", "Ropes", "Ropes must be new."), ("Schedule Heading", "Schedule 1\tList"), ("Normal", "Section 20")]
        body = file("1 June 2023", section("7", "Power", "The Minister may act."), code, laws=AMENDING, changes=("s 7\tamd No. 50, 2023, s 4", "SCHEDULE I", "s 20\tsub No. 50, 2023, s 5", "s 21\trep No. 50, 2023, s 5"))
        held = File("u", body, "r")
        self.assertEqual({k: sorted(u[0].makers) for k, u in held.by_key.items() if k in ("7", "sch-1-7", "sch-1-20")}, {"7": ["no-50-of-2023"], "sch-1-7": [], "sch-1-20": ["no-50-of-2023"]})
        self.assertEqual((held.by_key["sch-1-21"][0].state, held.by_key["sch-1.2"][0].lines, held.by_key["sch-1.2"][0].label), ("gone", ["Section 20"], "Schedule 1 (the second one)"))

    def test_formal_changes_and_rules_in_other_acts(self) -> None:
        more = (
            ("Normal", "3\tSAVINGS AND TRANSITIONAL PROVISIONS"), ("Normal", "s 5\tJetties Amendment Act 2012 (Act No. 3, 2012)"), ("Normal", "3\tGENERAL AMENDMENTS"),
            ("Normal", "General amendments of a formal nature are made by the Interpretation Amendment Act 2018 (Act No. 22, 2018) to: ss 1, 7 and 12."),
        )
        self.new(section("7", "Lanterns", NEW), laws=AMENDING, changes=("s 7\tamd No. 50, 2023, s 4",), more=more)
        record, text = self.compare("2022-01-01")
        self.assertIn("s 5 Jetties Amendment Act 2012", self.gaps(record))
        self.assertIn("changed in a formal way", text.replace("ss 1, 7 and 12.", "changed in a formal way"))
        self.assertIn("no-22-of-2018", str(File("u", self.site[f"{WORD}?id=1"], "r").by_key["7"][0].makers))

    def test_when_the_parts_of_an_act_began(self) -> None:
        in_part = lambda part, key: Unit(key, "", "", f"Part {part} Lights / Division 1 Lamps")  # noqa: E731
        told = pieces("pts 4, 9 and 10: 1 June 2015 (Gaz S53, 29 May 2015, p 2); s 7: nc; rem: 1 January 2015 (Gaz G51 (No. 2), 24 December 2014)")
        self.assertEqual([began(told, in_part(*x)) for x in (("9", "40"), ("3", "9"), ("3", "7"))], ["20150601", "20150101", NEVER])
        self.assertEqual(began(told, Unit("9", "", "")), "", "Part 9 is not section 9")
        told = pieces("pts 2 to 4: 1 June 2015; pt 5, div 2: 1 July 2015; rem: 1 January 2015")
        self.assertEqual([began(told, in_part(*x)) for x in (("3", "30"), ("5", "50"), ("6", "60"))], ["20150601", "", "20150101"])
        self.assertEqual(began(pieces("ss 406 – 431: 1 March 1986; rem: 1 January 1984"), Unit("sch-1-410", "", "")), "", "the sections can be those of the code")
        self.assertEqual(covers("Pts 4, 9 and 10", "9"), "open")

    def test_changes_of_regulations(self) -> None:
        """There "No. 26, 2003" is a number of regulations."""
        body = doc(
            ("Normal", "As in force at 2 May 2003"), ("LongTitle", "Regulations"), *section("4A", "Rope", "Rope must be new."), ("EndNotes", "ENDNOTES"), ("Normal", "2 LIST OF LEGISLATION"), ("row", "Jetties Regulations (SL No. 12, 2000)"), ("row", "Notified", "1 March 2000"),
            ("row", "Commenced", "1 March 2000"), ("row", "Amendment of Jetties Regulations (SL No. 26, 2003)"), ("row", "Notified", "30 April 2003"), ("row", "Commenced", "30 April 2003"), ("Normal", "3 LIST OF AMENDMENTS"), ("Normal", "r 4A ins No. 26, 2003"), ("Normal", "amd Act No. 36, 2004, s 33"),
        )
        self.assertEqual(File("u", body, "r").by_key["4a"][0].makers, {"sl-2003-26": "20030430", "no-36-of-2004": ""})

    def test_a_repealed_act(self) -> None:
        del self.site[PAGE]
        lists = f"{SITE}/en/LegislationPortal/Acts/By-Title", f"{SITE}/en/LegislationPortal/Subordinate-Legislation/By-Title"
        self.site[f"{lists[0]}?status=repealed"] = titles(("JETTIES ACT 2010", f"~/link.aspx?_id={'C' * 32}&amp;_z=z"))
        self.site[f"{lists[1]}?status=repealed"] = titles(("HARBOUR'S RULES", f"~/link.aspx?_id={'D' * 32}&amp;_z=z"))
        told = "<p>This instrument has been Repealed by the PORTS ACT 2024, NO. 3 which commenced on the 01/02/2024.</p><p>Commencement: 01/06/2023 End Date: 01/02/2024</p></body>"
        self.site[f"{SITE}/~/link.aspx?_id={'C' * 32}&_z=z"] = page("Act/Word_History?id=1", history=False).replace(b"</body>", told.encode())
        self.site[f"{WORD}_History?id=1"] = self.site[f"{WORD}?id=1"]
        record, text = self.compare("2023-07-01", "2024-03-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.assertIn("Repealed by the PORTS ACT 2024", self.gaps(record))
        self.assertIn("only its last text", self.gaps(self.compare("2022-01-01")[0]))
        self.assertIn("has no nothing-act-2010", self.stops(EXIT_NOT_FOUND, "2022-01-01", act="au-nt/nothing-act-2010"))
        for address in lists:
            self.site[address] = titles(("FERRIES ACT 2001", "/en/Legislation/FERRIES-ACT-2001"))
        self.assertEqual([r["title"] for r in self.search("harbours")], ["HARBOUR'S RULES (not in force: repealed)"])
        self.assertEqual(self.search("ferries act")[0]["id"], "au-nt/ferries-act-2001")

    def test_addresses(self) -> None:
        for said in ("https://legislation.nt.gov.au/en/Legislation/JETTIES-ACT-2010", "https://legislation.nt.gov.au/Legislation/JETTIES-ACT-2010?format=assented", "AU-NT/Jetties-Act-2010"):
            self.assertEqual(recognise(said).id, self.act)


if __name__ == "__main__":
    unittest.main()
