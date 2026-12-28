"""Laws of Victoria in the Word files of its site, on a small invented act: what a section said on each date, and what stops a wrong answer."""
from __future__ import annotations

import json
from typing import Any
import unittest
from unittest import mock

from fazan import au_states, au_states_vic
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM
from fazan.act import recognise
from fazan.applicable import gap_id
from fazan.au_states import LIMITS, NEVER, Unit
from fazan.au_states_vic import INDEX, File, began, pieces
from fazan.passages import RULES
from tests.country import CountryCase
from tests.docx_file import Line, docx
from tests.msdoc_file import doc

OLD = "The keeper of a jetty must light one lantern for every forty metres of the jetty."
NEW = "The keeper of a jetty must light one lantern for every twenty metres of the jetty."
RULE = "Section 7 as amended applies only to a jetty built after the commencement of this Division."
SITE = "https://www.legislation.vic.gov.au"
FILES = "https://content.legislation.vic.gov.au/sites/default/files"
LAW = "/in-force/acts/jetties-act-2010"
AMENDING: tuple[Line, ...] = (("endnote text", "Jetties (Lanterns) Amendment Act 2023, No. 50/2023 (as amended by No. 2/2024)"), ("row", "Assent Date:", "11.5.23"), ("row", "Commencement Date:", "Ss 4, 5 on 1.6.23: Special Gazette (No. 20) 25.5.23 p. 1"), ("row", "Current State:", "This information relates only to the provision/s amending the Jetties Act 2010"))
CHANGED: Line = ("Side Note", "S. 7(1) amended by No. 50/2023 s. 4 (as amended by No. 2/2024 s. 9).")
NONE_WAIT = "This version does not contain amendments that are not yet in operation."


def section(number: str, title: str, *lines: str) -> list[Line]:
    return [("Draft Heading 1", f"\t{number}\t{title}"), *(("Draft Heading 2", x) for x in lines)]


TRANSITION: list[Line] = [
    ("Heading - PART", "Schedules"), ("Heading - PART", "Schedule 1—Transitional provisions"), ("Side Note", "Sch. 1 Div. 2 (Heading and cl. 3) inserted by No. 50/2023 s. 5."),
    ("Normal Division", "Division 2—Jetties (Lanterns) Amendment Act 2023"), ("Side Note", "Sch. 1 cl. 3 inserted by No. 50/2023 s. 5."), *section("3", "Old jetties", RULE),
]


def file(day: str, *body: list[Line], began: str = "on 1 July 2010: section 2", laws: tuple[Line, ...] = (), waits: tuple[Line, ...] = (("", NONE_WAIT),), assent: str = "10 June 2010", front: tuple[Line, ...] = (), ends: tuple[tuple[str, ...], ...] = (), build: Any = docx) -> bytes:
    lines = [
        ("Title", "Version No. 001"), ("", "Jetties Act 2010"), ("", "No. 12 of 2010"), ("", f"Version incorporating amendments as at {day}"), ("toc 3", "7\tLanterns\t1"), *front, ("", "The Parliament of Victoria enacts:"),
        ("Heading - PART", "Part 1—Lights"), *(line for part in body for line in part), ("Lines", "══════"),
        ("Heading - PART", "Endnotes"), ("Heading - ENDNOTES", "1\tGeneral information"), ("endnote text", f"The Jetties Act 2010 was assented to on {assent} and came into operation {began}."), ("Para_Head", "INTERPRETATION OF LEGISLATION ACT 1984 (ILA)"),
        ("Para_Text", "All headings included in an Act which is passed on or after 1 January 2001 form part of that Act."),
        ("Heading - ENDNOTES", "2\tTable of Amendments"), *laws, ("Heading - ENDNOTES", "3\tAmendments Not in Operation"), *waits, ("Heading - ENDNOTES", "4\tExplanatory details"),
    ]
    return build(*lines, ends=ends) if ends else build(*lines)


def nuxt(data: dict[str, Any]) -> bytes:
    """A page as the site writes it: a list of values that point to each other by number."""
    held: list[Any] = [["ShallowReactive", 1], {"data": 2}, ["ShallowReactive", 3]]

    def put(value: Any) -> int:
        at = len(held)
        held.append(None)
        held[at] = {k: put(v) for k, v in value.items()} if isinstance(value, dict) else [put(v) for v in value] if isinstance(value, list) else value
        return at

    put(data)
    return f'<html><head><title>x</title></head><body><script type="application/json" id="__NUXT_DATA__">{json.dumps(held)}</script></body></html>'.encode()


def law(path: str, *versions: tuple[str, str], title: str = "Jetties Act 2010", kind: str = "act_in_force", status: str | None = None) -> dict[str, Any]:
    """versions: (number, first day), the newest first."""
    rows = [{"version": n, "date": d, "status": "x", "url": f"{path}/{n}"} for n, d in versions]
    return {f"page-{path}": {"title": title, "nid": "aaaa-1", "versions": rows, "details": {"type": kind, "status": status}}}


def files(*names: str) -> list[dict[str, str]]:
    return [{"name": n, "url": f"{FILES}/{n}", "extension": n.rpartition(".")[2]} for n in names]


class Victoria(CountryCase):
    module = au_states
    place = "au-vic"
    act = "au-vic/acts/jetties-act-2010"
    article = "7"
    VERSIONS = (("002", "2023-06-01"), ("001", "2010-07-01"))

    def setUp(self) -> None:
        super().setUp()
        self.listed(*self.VERSIONS)
        self.file_of("001", file("1 July 2010", section("7", "Lanterns", f"\t(1)\t{OLD}")))
        self.file_of("002", file("1 June 2023", [CHANGED], section("7", "Lanterns", f"\t(1)\t{NEW}"), TRANSITION, laws=AMENDING))
        self.made(("Draft Heading 1", "\t4\tSection 7 amended"), ("Body Section (Sub)", "In section 7(1) of the Jetties Act 2010, for \"forty\" substitute \"twenty\"."))

    def listed(self, *versions: tuple[str, str], path: str = LAW, **how: Any) -> None:
        self.rows, self.path = law(path, *versions, **how), path
        self.site[SITE + path] = nuxt(self.rows)
        for number, _ in versions:
            self.version(number)

    def version(self, number: str, *names: str, notices: str = "") -> None:
        held = files("x authorised.pdf", *(names or (f"{number}.docx",)))
        self.site[f"{SITE}{self.path}/{number}"] = nuxt(self.rows | {f"in-force-{number}": {"notices": notices, "authorisedVersion": held[:1], "version": held[1:]}})

    def file_of(self, number: str, body: bytes, ending: str = "docx") -> None:
        self.site[f"{FILES}/{number}.{ending}"] = body

    def index(self, said: str, fields: str, size: int, *rows: dict[str, Any]) -> None:
        self.site[f"{INDEX}?q={said}&_source={fields}&size={size}"] = json.dumps({"hits": {"hits": [{"_source": r} for r in rows]}}).encode()

    def made(self, *lines: Line) -> None:
        self.index("type:act_as_made AND field_act_sr_number:50 AND legislation_year:2023", "title,url", 3, {"title": ["Jetties (Lanterns) Amendment Act 2023"], "url": ["/site-6/as-made/acts/jetties-lanterns-amendment-act-2023"]})
        path = "/as-made/acts/jetties-lanterns-amendment-act-2023"
        self.site[SITE + path] = nuxt({f"page-{path}": {"title": "Jetties (Lanterns) Amendment Act 2023", "version": files("made.docx")}})
        self.site[f"{FILES}/made.docx"] = docx(("", "No. 50 of 2023"), ("", "[Assented to 11 May 2023]"), ("Heading - PART", "Part 1—Preliminary"), ("Draft Heading 1", "\t2\tCommencement"), ("Body Section (Sub)", "This Act comes into operation on a day to be proclaimed."), *lines)

    def stops(self, code: int, *args: str, article: str | None = None, act: str = "") -> str:
        with self.assertRaises(SystemExit) as stop, mock.patch.object(au_states, "die", side_effect=au_states.die) as one, mock.patch.object(au_states_vic, "die", side_effect=au_states_vic.die) as two:
            self.compare(*args, article=article, act=act)
        self.assertEqual(stop.exception.code, code)
        return str(one.call_args or two.call_args)

    def gaps(self, record: dict[str, Any]) -> str:
        return " ".join(g for g in record["gaps"] if g != LIMITS)

    def open(self, *days: str, article: str | None = None) -> str:
        record, _ = self.compare(*days, article=article)
        self.assertEqual(record["decision"], "incomplete")
        return self.gaps(record)

    def state(self, day: str, article: str = "7") -> str:
        return self.compare(day, article=article)[0]["act_status"]["day1"]

    # -- the wordings

    def test_two_wordings_and_the_rule_in_the_act(self) -> None:
        record, text = self.compare("2023-05-31", "2023-06-01")
        self.assertEqual((record["decision"], record["article"], record["id"], record["official"]), ("choose", "Section 7", self.act, True))
        for words in (f"(1) {OLD}", f"(1) {NEW}", "### 7 — Section 7: Lanterns [text of the act since 20100701]", "[text of the act since 20230601]", CHANGED[1], "not an authorised version", "personal use only"):
            self.assertIn(words, text)
        self.assertIn(RULE, text.partition(RULES)[2])
        self.assertIn("### 2 — Section 2: Commencement", text.partition(RULES)[2])
        self.assertEqual(record["changing_acts"], [{"id": self.act, "rules": 1}, {"id": "au-vic/no-50-of-2023", "rules": 0}])
        self.assertNotIn("══", text)

    def test_an_answer_needs_the_words_of_its_day_and_the_rule(self) -> None:
        days = ("2023-05-31", "2023-06-01")
        record, _ = self.compare(*days)
        name = self.file(record)
        rest = f'"{RULE}" [rule]({name}#rule). ' + " ".join(f"This was not looked into [open point]({name}#{gap_id(g)})." for g in record["gaps"])
        self.assertEqual(self.check(f'It said "{OLD}" [s 7]({name}#day1). {rest}', *days), "passed ")
        self.assertIn("not of 20230601", self.check(f'It said "{OLD}" [s 7]({name}#day2). {rest}', *days))
        self.assertIn("not found word for word", self.check(f'It said "{OLD.replace("forty", "fifty")}" [s 7]({name}#day1). {rest}', *days))

    def test_the_text_of_a_day(self) -> None:
        for day, words in (("2023-05-31", OLD), ("2023-06-01", NEW)):
            record, text = self.run_law("text", self.act, "--article", "7", "--as-of", day)
            self.assertIn(words, text, day)
            self.assertEqual((record["act_status"], record["unmerged_changes"], record["official"]), ("in_force", [], True))
        self.assertIn(RULE, self.run_law("text", self.act)[1])

    def test_same_only_when_both_texts_were_read(self) -> None:
        self.assertEqual(self.compare("2023-06-01", "2024-01-01")[0]["decision"], "same")
        self.file_of("001", b"PK broken")
        self.assertIn("no usable Word file", self.stops(EXIT_UPSTREAM, "2022-01-01"))

    def test_an_older_word_file(self) -> None:
        self.version("001", "001.doc")
        self.file_of("001", file("1 July 2010", section("7", "Lanterns", f"(1)\t{OLD}"), build=doc), "doc")
        self.assertIn(OLD, self.compare("2022-01-01")[1])

    def test_a_pdf_only_or_a_file_of_another_day_leaves_the_day_open(self) -> None:
        self.version("001", "001.pdf")
        self.assertIn("only as a PDF", self.open("2022-01-01"))
        self.version("001", "001.docx", "001b.docx")
        self.assertIn("in several files", self.open("2022-01-01"))
        self.version("001")
        self.file_of("001", file("2 July 2010", section("7", "Lanterns", OLD)))
        self.assertIn("text of 2010-07-02, and the list of the site says 2010-07-01", self.open("2022-01-01"))

    # -- when it started

    def test_the_first_versions_print_sections_that_had_not_commenced(self) -> None:
        steps = "as follows: Sections 1–6 on 1 July 2010: section 2(1); sections 7, 8 on 1 March 2011: Government Gazette 24 February 2011 page 1; rest of Act not yet proclaimed"
        body = (section("5", "Boats", "A boat needs a light."), section("7", "Lanterns", OLD), section("12", "Bells", "A bell must ring."))
        for number, day in (("001", "1 July 2010"), ("002", "1 June 2023")):
            self.file_of(number, file(day, *body, began=steps))
        self.assertEqual([self.state("2010-08-01", a) for a in ("5", "7", "12")], ["in_force", "not_yet_in_force", "not_yet_in_force"])
        self.assertEqual([self.state("2011-03-01", a) for a in ("7", "12")], ["in_force", "not_yet_in_force"])
        self.assertEqual([self.state("2010-06-30", a) for a in ("5", "7")], ["not_yet_in_force"] * 2)
        text = self.run_law("text", self.act, "--as-of", "2010-08-01")[1]
        self.assertIn("### 12 — Section 12 [NOT YET IN FORCE", text)
        self.assertNotIn("A bell must ring.", text)

    def test_an_open_start_is_not_guessed(self) -> None:
        for number, day in (("001", "1 July 2010"), ("002", "1 June 2023")):
            self.file_of(number, file(day, section("7", "Lanterns", OLD), began="as follows: Section 7(1) on 1 July 2010: section 2(1); section 7(2) on 1 March 2011: section 2(2)"))
        self.assertIn("leave open whether this provision had", self.open("2010-08-01"))
        self.assertEqual(self.state("2011-03-01"), "in_force")

    def test_before_the_first_text(self) -> None:
        self.listed(("010", "2023-06-01"))
        self.file_of("010", file("1 June 2023", section("7", "Lanterns", NEW), laws=AMENDING))
        self.assertIn("the texts of the site begin on 2023-06-01", self.open("2022-01-01"))
        self.assertEqual(self.state("2010-06-30"), "not_yet_in_force")

    def test_a_section_put_in_later_and_one_that_is_gone(self) -> None:
        gone: list[Line] = [("Side Note", "Ss 8–10 repealed by No. 50/2023 s. 4."), ("Stars", "*\t*\t*")]
        self.file_of("001", file("1 July 2010", section("7", "Lanterns", OLD), section("9", "Bells", "A bell must ring.")))
        self.file_of("002", file("1 June 2023", section("7", "Lanterns", NEW), [("Side Note", "S. 7A inserted by No. 50/2023 s. 5.")], section("7A", "Ropes", "A rope must hold."), gone, laws=AMENDING))
        self.assertEqual([self.state(d, "7A") for d in ("2022-01-01", "2023-06-01")], ["not_yet_in_force", "in_force"])
        record, text = self.compare("2022-01-01", "2023-06-01", article="9")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"]), ("in_force", "not_in_force"))
        self.assertNotIn("* *", text)
        self.assertIn("no Section 11", self.stops(EXIT_NOT_FOUND, "2024-01-01", article="11"))

    # -- what the version of a day does not have

    def test_a_change_that_counts_from_an_earlier_day(self) -> None:
        """The version of the day was printed before the change was made."""
        back = tuple(("row", "Commencement Date:", "S. 4 on 1.7.22: s. 2(2); s. 5 on 1.6.23: s. 2(1)") if x[1] == "Commencement Date:" else x for x in AMENDING)
        new: list[Line] = [("Side Note", "S. 7A inserted by No. 50/2023 s. 4.")]
        self.file_of("002", file("1 June 2023", [CHANGED], section("7", "Lanterns", NEW), new, section("7A", "Ropes", "A rope must hold."), laws=back))
        self.assertIn("in force from 2022-07-01 at the latest", self.open("2022-08-01"))
        self.assertIn("in force from 2022-07-01", self.open("2022-08-01", article="7A"))
        self.assertEqual(self.state("2022-06-30"), "in_force")

    def test_a_later_note_that_sums_up_older_changes_blocks_nothing(self) -> None:
        """When a Part is replaced, its new note names every act that ever changed it."""
        old: tuple[Line, ...] = (("", "Piers Act 2010, No. 9/2010"), ("row", "Assent Date:", "1.6.10"), ("row", "Commencement Date:", "S. 3 on 1.7.10: s. 2"))
        note: Line = ("Side Note", "Pt 1 (Heading and ss 5–9) amended by No. 9/2010 s. 3, substituted by No. 50/2023 s. 4.")
        self.file_of("002", file("1 June 2023", [note], section("7", "Lanterns", NEW), laws=old + AMENDING))
        self.assertEqual(self.state("2022-01-01"), "in_force")

    def test_what_a_notice_names(self) -> None:
        told = au_states_vic.Notice("The change to section 8(2) and Part 3 by sections 5–6 is taken to have commenced on 1 July 2021.", "")
        self.assertEqual([k for k in ("1", "2", "4", "5", "8", "2021") if told.names(Unit(k, "", "", "Part 1—Lights"))], ["5", "8"])
        self.assertTrue(told.names(Unit("40", "", "", "Part 3—Boats")))
        self.assertFalse(told.names(Unit("40", "", "", "Part 33—Boats")))
        self.assertTrue(told.names(Unit("act", "", "")))

    def test_a_notice_beside_the_version(self) -> None:
        self.version("001", notices=f'<a href="/sites/default/files/n.docx">n.docx</a><a href="{FILES}/n.docx">n.docx</a>')
        for address in (f"{SITE}/sites/default/files/n.docx", f"{FILES}/n.docx"):
            self.site[address] = docx(("", "Information Notice"), ("", "The amendments made to sections 5–8 and 20A are taken to have come into operation on 1 July 2012."))
        self.assertIn("a notice of the site about this version can be about this provision", self.open("2022-01-01"))
        self.file_of("001", file("1 July 2010", section("7", "Lanterns", OLD), section("30", "Bells", "A bell must ring.")))
        self.file_of("002", file("1 June 2023", section("7", "Lanterns", NEW), section("30", "Bells", "A bell must ring.")))
        self.assertIn("a notice stands beside it", self.gaps(self.compare("2022-01-01", article="30")[0]))
        self.site[f"{FILES}/n.docx"] = b"broken"
        self.assertIn("could not be read here", self.open("2022-01-01", article="30"))

    def test_a_notice_is_only_fetched_from_the_site(self) -> None:
        self.version("001", notices='<a href="https://example.org/n.pdf">n.pdf</a>')
        self.assertIn("could not be read here", self.open("2022-01-01"))
        self.assertFalse([a for a in self.asked if "example.org" in a])

    def test_a_version_that_the_list_leaves_out(self) -> None:
        self.listed(("003", "2023-06-01"), ("001", "2010-07-01"))
        self.file_of("003", file("1 June 2023", section("7", "Lanterns", NEW), laws=AMENDING))
        self.assertIn("does not list the versions between 001 and 003", self.open("2022-01-01"))
        self.assertEqual(self.state("2010-07-01"), "in_force")
        self.listed(("010", "2023-06-01"), ("001", "2010-07-01"))  # a reprint begins the next ten
        self.file_of("010", file("1 June 2023", section("7", "Lanterns", NEW), laws=AMENDING))
        self.assertEqual(self.state("2022-01-01"), "in_force")

    def test_a_section_that_the_reader_missed(self) -> None:
        self.file_of("002", file("1 June 2023", section("7", "Lanterns", NEW), front=(("toc 3", "8\tBells\t1"), ("toc 3", "9\tRepealed\t1"))))
        self.assertEqual(File("x", self.site[f"{FILES}/002.docx"], "").lost, {"8"})

    def test_what_is_still_to_come_and_what_was_not_worked_in(self) -> None:
        waits: tuple[Line, ...] = (("", "This publication does not include amendments made by the following Act/s."), ("Normal - Schedule", "Jetties (Bells) Act 2024, No. 9/2024"))
        ends = (("S. 7(1): The amendment proposed by section 8 of the Ports Act 2023, No. 60/2023 is not included in this publication because the words do not appear.", "Section 8 reads as follows:"),)
        self.file_of("002", file("1 June 2023", [CHANGED], section("7", "Lanterns", NEW), laws=AMENDING, waits=waits, ends=ends))
        record, text = self.compare("2024-01-01")
        self.assertIn("Amendments not yet in force: Jetties (Bells) Act 2024, No. 9/2024", " ".join(record["notes"]))
        self.assertIn("could not be worked into the text: S. 7(1)", self.gaps(record))
        self.assertIn("note, not law] explained at the end of the file: S. 7(1)", text)
        self.file_of("002", file("1 June 2023", section("7", "Lanterns", NEW), waits=(("", "Not updated for this publication."),)))
        self.assertIn("the file has no list of them", " ".join(self.compare("2024-01-01")[0]["notes"]))

    # -- the end of a law

    def over(self, notice: str = "") -> None:
        self.site.pop(SITE + LAW, None)
        path = LAW.replace("in-force", "repealed-revoked")
        self.listed(*self.VERSIONS, path=path, kind="repealed_act", status="Repealed")
        self.version("002", notices=notice)
        self.index('uuid:"aaaa-1"', "url,field_act_sr_status_date", 2, {"url": [f"/site-6{path}"], "field_act_sr_status_date": ["2024-09-01T22:00:00+10:00"]})

    def test_a_repealed_act(self) -> None:
        self.over()
        self.assertEqual([self.state(d) for d in ("2024-08-31", "2024-09-02")], ["in_force", "not_in_force"])
        self.assertIn("not whether it was still in force on it", self.open("2024-09-01"))
        self.over("<p>This Act was repealed on 1 September 2024 by section 9 of the Ports Act 2024, No. 8/2024.</p>")
        record, _ = self.compare("2024-08-31", "2024-09-01")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"]), ("in_force", "not_in_force"))
        self.assertIn("by section 9 of the Ports Act 2024", self.gaps(record))

    def test_a_repealed_act_without_the_day_of_its_end(self) -> None:
        self.over()
        self.index('uuid:"aaaa-1"', "url,field_act_sr_status_date", 2)
        self.assertIn("does not say on which day", self.stops(EXIT_UPSTREAM, "2024-01-01"))

    # -- the acts that made the changes

    def test_a_rule_in_the_act_that_made_the_change(self) -> None:
        self.file_of("002", file("1 June 2023", [CHANGED], section("7", "Lanterns", NEW), laws=AMENDING))
        self.made(("Draft Heading 1", "\t4\tSection 7 amended"), ("Body Section (Sub)", "In section 7, for \"forty\" substitute \"twenty\"."), ("Draft Heading 1", "\t9\tTransitional provision for the Jetties Act 2010"), ("Body Section (Sub)", RULE))
        record, text = self.compare("2022-01-01", "2024-01-01")
        self.assertEqual(record["changing_acts"], [{"id": "au-vic/no-50-of-2023", "rules": 1}])
        self.assertIn(RULE, text.partition(RULES)[2])

    def test_words_to_be_put_in_are_no_rule(self) -> None:
        self.made(("Heading - PART", "Part 2—Transitional provisions"), ("Draft Heading 1", "\t5\tNew Division 2 of Schedule 1"), ("Body Section (Sub)", "After Division 1 insert—"), ("Amend. Heading 1", f"(1)\t{RULE}"))
        self.assertEqual(self.compare("2022-01-01", "2024-01-01")[0]["changing_acts"][1], {"id": "au-vic/no-50-of-2023", "rules": 0})

    def test_a_change_by_statutory_rules_is_not_read(self) -> None:
        laws: tuple[Line, ...] = (("", "Jetties Amendment Regulations 2023, S.R. No. 21/2023"), ("row", "Date of Making:", "23.5.23"), ("row", "Date of Commencement:", "1.6.23: reg. 3"))
        self.file_of("002", file("1 June 2023", [("Side Note", "S. 7 amended by S.R. No. 21/2023 reg. 4.")], section("7", "Lanterns", NEW), laws=laws))
        self.assertIn("sr-2023-21 changed this provision", self.open("2022-01-01", "2024-01-01"))

    def test_transitional_housing_is_no_rule(self) -> None:
        held = File("x", file("1 June 2023", section("7", "Transitional housing", "A house."), section("8", "Transitional provision", "A rule.")), "")
        self.assertEqual([u.key for u in held.rules()], ["8"])

    # -- the site

    def test_a_law_that_is_not_there_and_a_site_that_fails(self) -> None:
        self.assertIn("has no acts/piers-act-2010", self.stops(EXIT_NOT_FOUND, "2024-01-01", act="au-vic/acts/piers-act-2010"))
        self.assertIn("only as it was made", self.stops(EXIT_UPSTREAM, "2024-01-01", act="au-vic/acts/jetties-lanterns-amendment-act-2023"))
        self.site[SITE + LAW] = b"<html><body>Are you human?</body></html>"
        self.assertIn("that check is yours to make", self.stops(EXIT_UPSTREAM, "2024-01-01"))
        self.site[SITE + LAW] = nuxt(law(LAW, ("001", "")))
        self.assertIn("without its day", self.stops(EXIT_UPSTREAM, "2024-01-01"))

    def test_search(self) -> None:
        rows = [
            {"title": ["Jetties Regulations 2015"], "url": ["/site-6/in-force/statutory-rules/jetties-regulations-2015"]}, {"title": ["Jetties Act 1950"], "url": ["/site-6/repealed-revoked/acts/jetties-act-1950"]},
            {"title": ["Jetties Act 2010"], "url": ["/site-6/in-force/acts/jetties-act-2010"]},
        ]
        said, fields = 'type:(act_in_force OR sr_in_force) AND title:"jetties"', "title,url,type,field_act_sr_status"
        self.index(said, fields, 200, *rows)
        self.assertEqual([r["id"] for r in self.search("the jetties")], [self.act, "au-vic/statutory-rules/jetties-regulations-2015"])
        self.index(said, fields, 200, rows[1])
        self.assertEqual(self.search("jetties")[0]["title"], "Jetties Act 1950 (not in force: repealed)")
        for body, code in ((b'{"hits": {"hits": []}}', EXIT_NOT_FOUND), (b"<html>", EXIT_UPSTREAM)):
            self.site[f"{INDEX}?q={said}&_source={fields}&size=200"] = body
            with self.assertRaises(SystemExit) as stop:
                self.search("jetties")
            self.assertEqual(stop.exception.code, code)

    def test_addresses(self) -> None:
        for address in (f"{SITE}{LAW}", f"{SITE}{LAW}/098", f"{SITE}/repealed-revoked/acts/jetties-act-2010/", self.act):
            self.assertEqual(recognise(address).id, self.act)
        self.assertIsNone(recognise(f"{SITE}/as-made/acts/jetties-act-2010"))


class Endnotes(unittest.TestCase):
    """When a provision commenced."""

    def day(self, cell: str, key: str, place: str = "") -> str:
        return began(pieces(cell), Unit(key, "", "", place))

    def test_steps(self) -> None:
        cell = "Ss 5(6), 123, 124 on 3.4.19: Special Gazette (No. 128) 2.4.19 p. 1; ss 4–5(3)(d), 6–34(5)(b), 35−53(3), 125–234 on 29.3.21: Special Gazette (No. 42) 27.1.21 p. 1; ss 387, 388 never proclaimed, repealed by No. 19/2019 s. 239"
        for key, day in (("4", "20210329"), ("5", ""), ("22", "20210329"), ("34", ""), ("123", "20190403"), ("125", "20210329"), ("387", NEVER), ("400", "")):
            self.assertEqual(self.day(cell, key), day, key)

    def test_the_rest_and_exceptions(self) -> None:
        for cell, key, day in (
            ("Part 1 (sections 1–25) on 23 December 1997: section 2(1); rest of Act on 1 July 1998: Government Gazette 18 June 1998 page 1512", "7", "19971223"),
            ("Part 1 (sections 1–25) on 23 December 1997: section 2(1); rest of Act on 1 July 1998: Government Gazette 18 June 1998 page 1512", "31", "19980701"),
            ("Act (except ss 5, 6) on 1.1.20: s. 2(1); ss 5, 6 on 1.2.20: s. 2(2)", "5", "20200201"),
            ("Act (except ss 5, 6) on 1.1.20: s. 2(1); ss 5, 6 on 1.2.20: s. 2(2)", "7", "20200101"),
            ("Act (except s. 5(2)) on 1.1.20: s. 2(1)", "5", ""),
            ("Pt 2 on 1.1.20: s. 2(1)", "5", "20200101"), ("Pt 3 on 1.1.20: s. 2(1); rest of Act on 1.2.20", "5", "20200201"), ("Pt 2 Div. 3 on 1.1.20: s. 2(1); rest of Act on 1.2.20", "5", ""),
            ("17.11.59", "5", "19591117"), ("Section 5 on 1 May 2020: x. Rest of Act not yet proclaimed.", "6", NEVER), ("Section 5 on a day that nobody wrote", "5", ""),
            ("Sections 2.4.7–2.4.12 on 1 May 2020: x; rest of Act on 1 July 2020: x", "2.4.9", "20200501"), ("Sections 2.4.7–2.4.12 on 1 May 2020: x; rest of Act on 1 July 2020: x", "2.5.1", "20200701"),
            ("Sections 1–9, Schedule 1 (items 1.1, 3) on 1 May 2020: x; rest of Act on 1 July 2020: x", "sch-1", ""), ("Sections 1–9, Schedules 1, 2 on 1 May 2020: x; rest of Act on 1 July 2020: x", "sch-2-4", "20200501"),
            ("Sections 1–9, Schedule 1 on 1 May 2020: x; rest of Act on 1 July 2020: x", "sch-3", "20200701"),
        ):
            self.assertEqual(self.day(cell, key, "Part 2—Lights / Division 3—Lamps"), day, (cell, key))

    def test_the_notes_beside_the_text(self) -> None:
        laws: tuple[Line, ...] = (("", "Ports Act 1978, No. 9576/1978"), ("row", "Assent Date:", "1.2.78"), ("row", "Commencement Date:", "1.3.78: s. 1(2)"), ("", "Piers Act 2012, No. 21/2012"), ("row", "Commencement Date:", "S. 3(Sch. 1 item 4) on 1.7.12: s. 2; s. 5(1) on 1.8.12: s. 2; s. 5(2) never proclaimed, repealed by No. 3/2013 s. 2"))
        sides = ("S. 7(1) amended by Nos 9576 s. 11(1), 21/2012 ss 3(Sch. 1 item 4), 5(1).", "Note to s. 8 inserted by No. 21/2012 s. 3(Sch. 1 item 4).", "New s. 9 inserted by No. 21/2012 s. 5.", "Pt 2 (Heading and ss 20–22) inserted by No. 9576 s. 2, repealed by No. 21/2012 s. 5.", "Pt 1 (Heading) amended by No. 21/2012 s. 5.", "No. 6103 s. 8.")
        held = File("x", file("1 June 2023", [("Side Note", s) for s in sides], section("7", "Lanterns", NEW), section("8", "Bells", "x"), section("9", "Ropes", "x"), laws=laws), "")
        makers = {k: held.by_key[k][0].makers for k in ("7", "8", "9", "21")}
        self.assertEqual(makers, {"7": {"no-9576-of-1978": "19780301", "no-21-of-2012": ""}, "8": {"no-21-of-2012": "20120701"}, "9": {"no-21-of-2012": "20120801"}, "21": {"no-9576-of-1978": "19780301", "no-21-of-2012": "20120801"}})
        self.assertEqual((held.by_key["21"][0].state, held.fresh["9"]), ("gone", {"no-21-of-2012"}))


if __name__ == "__main__":
    unittest.main()
