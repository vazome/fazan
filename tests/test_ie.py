"""Offline tests for fazan/ie.py, on a small invented act in the form of the two Irish sites."""
from __future__ import annotations

import unittest

from fazan import ie
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from fazan.applicable import gap_id
from tests.country import CountryCase

ACT = f"{ie.REVISED}eli/2010/act/90/revised/en/html"
TABLE = f"{ie.BOOK}eli/isbc/2010_90.html"
CHANGING = f"{ie.BOOK}eli/2024/act/7/section/5/enacted/en/html"


def new(sign: str, words: str) -> str:
    return f'<span class="commentary-reference">{sign}</span><span class="markup">[</span><span class="change">{words}</span><span class="markup">]</span>'


def note(sign: str, words: str) -> str:
    return f'<div class="{sign[0].lower()}-note"><p class="shouldernote1">{sign}</p><p>{words}</p></div>'


def section(number: str, title: str, words: str, *notes: str, kind: str = "sect") -> str:
    told = f'<div class="annotations"><p><b>Annotations</b></p><div class="f-notes">{"".join(notes)}</div></div>' if notes else ""
    name = f'id="SCHED{number}"' if kind == "schedule" else f'id="SEC{number}" data-number="{number}"'
    return f'<section class="{kind}" {name}><div class="title"><p>{title}</p></div><div class="number">{number}</div>{words}{told}</section>'


AMENDED = "by <i>Bicycle Hire (Amendment) Act 2024</i> (7/2024), s. {}, S.I. No. 88 of 2024"
BODY = "".join([
    '<div class="frontmatter"><p>Number 90 of 2010</p><p>Updated to 1 October 2026</p><div class="annotations"><div class="c-notes">' + note("C1", "Application of Act restricted (1.02.2012) by <i>Parks Act 2011</i> (12/2011), s. 3.") + "</div></div></div>",
    '<section class="part"><div class="title"><p>PART 1 Hire</p></div>',
    section("1", "Short title and commencement.", "<p>1.—This Act shall come into operation on such day as the Minister may appoint.</p>"),
    section("2", "Price.", f"<p><b>2.</b>—(1) The hirer shall state {new('F1', 'the full price')} before the contract is made:</p><p>(<i>a</i>) per hour, or</p><p>(<i>b</i>) per day.</p><p>(2) {new('F2', '…')}</p>",
            note("F1", "Substituted (1.07.2024) " + AMENDED.format("5(1)(a)") + ", subject to transitional provision in subs. (2)."), note("F2", "Deleted (3.03.2015) by <i>Fees Act 2015</i> (4/2015), s. 9, commenced on enactment."), note("C2", "Application of section restricted (1.01.2020) by <i>Parks Act 2019</i> (30/2019), s. 4.")),
    section("3", "Helmets.", "<p>3.—The hirer shall offer a helmet.</p>"),
    section("3A", new("F3", "Lights."), f"<p><b>3A.</b>—{new('F3', 'A bicycle shall have lights.')}</p>", note("F3", "Inserted (1.07.2024) " + AMENDED.format("6") + ".")),
    section("3B", new("F4", "Locks."), f"<p><b>3B.</b>—{new('F4', ' ...')}</p>", note("F4", "Inserted by <i>Bicycle Hire (Amendment) Act 2024</i> (7/2024), s. 7, not commenced as of date of revision.")),
    section("4", "Register.", f"<p>4.—{new('F5', '…')}</p>", note("F5", "Repealed (3.03.2015) by <i>Fees Act 2015</i> (4/2015), s. 10, commenced on enactment.")),
    section("5", "Deposit.", "<p>5.—(1) The deposit is one week of rent.</p>" + f"<p>{new('F6', '(2) ...')}</p>", note("F6", "Inserted by <i>Bicycle Hire (Amendment) Act 2024</i> (7/2024), s. 8, not commenced as of date of revision.")),
    section("6", "Penalties.", "<p>6.—A hirer who breaks this Act commits an offence.</p>"),
    section("7", "Records.", "<p>7.—(1) Records are kept.</p><p>(2) Records are open.</p>"),
    section("8", "Insurance.", "<p>8.—The hirer shall be insured.</p>"),
    section("9", "Children.", f"<p>9.—A child {new('F7', 'under 14 years')} may not hire.</p>", note("F7", "Substituted by <i>Bicycle Hire (Amendment) Act 2024</i> (7/2024), s. 9, not commenced as of date of revision.")),
    "</section>",
    section("1", "SCHEDULE 1 Forms", '<table><tbody><tr><td>Form A</td><td>Hire</td></tr><tr><td></td><td><p>1. Name</p><p>2. Address</p></td></tr></tbody></table>', kind="schedule"),
])


def row(*cells: str, kind: str = "applied") -> str:
    return "<tr>" + "".join(f'<td class="c2 {kind}">{c}</td>' for c in cells) + "</tr>"


STARTS = [row("Ss. 1-6", "1 March 2011", "S.I. No. 5 of 2011"), row("S. 7(1)", "1 March 2011", "S.I. No. 5 of 2011"), row("S. 7(2)", "1 June 2012", "S.I. No. 6 of 2012"), row("S. 8", "", "Not yet commenced. Commencement order required under s. 1"), row("S. 9 , Schs. 1, 2", "1 March 2011", "S.I. No. 5 of 2011")]
EFFECTS = [
    row("Application of Act restricted", "12/2011, s. 3", "1 February 2012", "Commenced on enactment"), row("S. 2(1) amended", "7/2024, s. 5(1)(a)", "1 July 2024", "S.I. No. 88 of 2024"), row("&nbsp;", "9/2013, s. 2", "5 May 2013", "Commenced on enactment"),
    row("S. 2(2) deleted", "4/2015, s. 9", "3 March 2015", "Commenced on enactment"), row("S. 3A inserted", "7/2024, s. 6", "1 July 2024", "S.I. No. 88 of 2024"), row("S. 3B inserted", "7/2024, s. 7", "", "Not yet commenced"), row("S. 4 repealed", "4/2015, s. 10", "3 March 2015", "Commenced on enactment"),
    row("S. 5(2) inserted", "7/2024, s. 8", "", "Not yet commenced. Commencement order required"), row("S. 6 amended", "S.I. No. 300 of 2026, art. 2", "20 November 2026", "S.I. No. 300 of 2026", kind="unapplied"),
]


def table(starts: list[str] = STARTS, effects: list[str] = EFFECTS, day: str = "20 December 2026") -> bytes:
    return f'<html><body><p>Updated to {day}</p><h3 id="commencement">Commencement</h3><table>{"".join(starts)}</table><h3 id="effects">Effects</h3><table>{"".join(effects)}</table></body></html>'.encode()


def page(body: str) -> bytes:
    return f"<html><head><title>Bicycle Hire Act 2010 | Law Reform</title></head><body><main>{body}</main></body></html>".encode()


class Ireland(CountryCase):
    module, act, article = ie, "ie/2010/act/90", "2"

    def setUp(self) -> None:
        super().setUp()
        self.site[f"{ie.REVISED}revacts/chron"] = b'<table><tr data-eli="2011/act/9/en"></tr></table>'  # no earlier revision of this act
        self.site |= {ACT: page(BODY), TABLE: table(), CHANGING: "".join([
            '<html><body><div id="act"><p>5. (1) Section 2 of the Principal Act is amended—</p><p>(a) by the substitution of “the full price” for “a price”, and</p><p>(b) by the insertion of the following:</p><p>“(2) These words belong to the other act.</p><p>(2) And so do these.”.</p>',
            "<p>(2) This section applies to contracts made after 1 July 2024.</p></div></body></html>"]).encode()}

    def ends(self, code: int, *args: str) -> str:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code)
        return stop.exception.reason

    def test_todays_words_without_the_signs_of_the_editors(self) -> None:
        record, saved = self.run_law("text", self.act, "--article", "s. 2(1)")
        self.assertEqual((record["act_status"], record["jurisdiction"], record["official"], record["may_lack"], record["article"]), ("in_force", "ie", True, ["the file of the source is of 2026-12-20: a change that started after that day is not in it"], "s. 2"))
        self.assertIn("### s2 — s. 2: Price. [in force since 20240701]\n2.—(1) The hirer shall state the full price before the contract is made:\n(a) per hour, or\n(b) per day.\n", saved)
        self.assertIn("note, not law] F1 Substituted (1.07.2024) by Bicycle Hire (Amendment) Act 2024 (7/2024)", saved)
        self.assertIn("Read the notes C2 under it", saved)
        self.assertIn("C1 Application of Act restricted", saved)

    def test_the_words_are_proven_back_to_the_last_change_and_no_further(self) -> None:
        record, _ = self.compare("2024-07-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "in_force"})
        told = " ".join(f"Not looked into: [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])
        link = f"[s. 2]({self.file(record)}#day1)"
        right = f'"The hirer shall state the full price before the contract is made" {link}\n\n{told}\n'
        self.assertTrue(self.check(right, "2024-07-01").startswith("passed"), self.check(right, "2024-07-01"))
        self.assertTrue(self.check(right.replace("full price", "net price"), "2024-07-01").startswith("blocked"))
        record, saved = self.compare("2024-06-30")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("they were changed after that day: Bicycle Hire (Amendment) Act 2024 (7/2024), in force from 2024-07-01", saved)
        self.assertTrue(self.check(f'"The hirer shall state the full price before the contract is made" [s. 2]({self.file(record)}#day1)', "2024-06-30").startswith("blocked"))

    def test_a_change_that_only_the_table_names_counts(self) -> None:
        self.site[ACT] = page(BODY.replace("(1.07.2024)", ""))
        _, saved = self.compare("2024-06-30")
        self.assertIn("(7/2024), in force from 2024-07-01", saved)

    def test_a_table_without_days_leaves_them_to_the_notes(self) -> None:
        self.site[TABLE] = table(effects=[row("s. 2(1) amended", "7/2024, s. 5(1)(a)"), row("S. 3 amended", "6/2020, s. 1"), row("A form may be amended", "8/2025, s. 1")])
        self.assertIn("[in force since 20240701]", self.run_law("text", self.act, "--article", "2")[1])
        self.assertIn("act 6/2020, without a day of its start", self.compare("2021-01-01", article="3")[1])

    def test_the_transitional_rule_of_the_changing_act_is_printed(self) -> None:
        record, saved = self.compare("2024-08-01")
        self.assertIn("as it was passed\n(2) This section applies to contracts made after 1 July 2024.\n", saved)
        self.assertNotIn("belong to the other act", saved)
        self.assertNotIn("And so do these", saved)
        self.site[CHANGING] = b"<html></html>"
        self.assertIn("could not be read here: Bicycle Hire (Amendment) Act 2024", self.compare("2024-08-01")[1])
        self.asked.clear()
        self.run_law("text", self.act, "--article", "2")
        self.assertNotIn(CHANGING, self.asked)

    def test_a_section_without_a_change_holds_from_its_start(self) -> None:
        self.assertEqual(self.compare("2011-03-01", article="3")[0]["decision"], "same")
        record, saved = self.compare("2011-02-28", article="3")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("choose", "not_yet_in_force"))

    def test_a_section_that_started_in_parts(self) -> None:
        self.assertEqual(self.compare("2012-06-01", article="7")[0]["decision"], "same")
        self.assertEqual(self.compare("2012-05-31", article="7")[0]["act_status"]["day1"], "unknown")
        self.assertEqual(self.compare("2011-02-28", article="7")[0]["act_status"]["day1"], "not_yet_in_force")

    def test_a_section_added_later(self) -> None:
        record, saved = self.compare("2024-06-30", article="3A")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("choose", "not_yet_in_force"))
        self.assertIn("the provision started on 20240701", saved)

    def test_provisions_that_were_never_commenced(self) -> None:
        for article in ("3B", "8"):
            record, saved = self.run_law("text", self.act, "--article", article)
            self.assertEqual(record["act_status"], "not_yet_in_force", article)
            self.assertIn("not been commenced", saved)
            self.assertNotIn("shall be insured", saved)

    def test_two_sources_that_disagree_on_a_start(self) -> None:
        self.site[TABLE] = table(effects=[e.replace("S. 3A inserted", "Ss. 3A, 3B inserted") for e in EFFECTS if "S. 3B" not in e])
        self.assertIn("has not been commenced, and the table", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "3B"))

    def test_a_section_that_the_table_does_not_name_is_not_known(self) -> None:
        self.site[TABLE] = table([s for s in STARTS if "S. 8" not in s])
        self.assertIn("never commenced", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "8"))

    def test_words_that_have_not_started_never_stand_among_those_in_force(self) -> None:
        record, saved = self.run_law("text", self.act, "--article", "5")
        self.assertNotIn("(2)", saved.partition("### s5")[2].partition("\n\n")[0])
        self.assertIn("the source gives no day for its start", saved)
        self.assertIn("cannot be told apart", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "9"))

    def test_a_change_that_the_text_lacks_blocks_from_its_day(self) -> None:
        self.assertIn("S.I. No. 300 of 2026, in force from 2026-11-20", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "6"))
        self.assertEqual(self.run_law("text", self.act, "--article", "6", "--as-of", "20261119")[0]["act_status"], "in_force")

    def test_repealed(self) -> None:
        record, saved = self.compare("2015-03-03", article="4")
        self.assertEqual(record["act_status"], {"day1": "not_in_force", "today": "not_in_force"})
        self.assertEqual(self.compare("2015-03-02", article="4")[0]["act_status"]["day1"], "unknown")

    def test_a_table_that_is_not_kept(self) -> None:
        self.assertEqual(self.compare("2012-01-01", article="3")[0]["decision"], "same")
        self.site[TABLE] = table(day="1 November 2026")
        self.assertEqual(self.compare("2012-01-01", article="3")[0]["decision"], "incomplete")

    def test_a_schedule_and_the_whole_act(self) -> None:
        self.assertIn("### sch1 — Sch. 1: SCHEDULE 1 Forms [in force since 20110301]\nForm A | Hire\n1. Name\n2. Address\n", self.run_law("text", self.act, "--article", "Schedule 1")[1])
        record, saved = self.run_law("text", self.act)
        self.assertIsNone(record["article"])
        self.assertIn("The hirer shall offer a helmet.", saved)
        self.assertNotIn("commits an offence", saved)

    def test_which_sections_a_row_is_about(self) -> None:
        for how, pid, wanted in (
            ("Ss. 3A-3C inserted", "s3B", True), ("Ss. 25(5)-(7) inserted", "s25", True), ("Ss. 25(5)-(7) inserted", "s7", False), ("Part 3 (ss. 19-24C) application restricted", "s24BA", True),
            ("Ss. 12(1), (2), 14 amended", "s14", True), ("Sch. 2, para. 7 amended", "sch7", False), ("Schs. 1, 2, 3", "sch3", True), ("Ss.15(3) - (5)", "s15", True), ("S. 34, Table para. 1 amended", "s1", False), ("Act repealed", "s1", None), ("S. 9, Schs. 1, 2", "sch2", True), ("S. 9, Schs. 1, 2", "s9", True), ("S. 9, Schs. 1, 2", "s2", False),
        ):
            self.assertIs(ie.covers(how, pid), wanted, (how, pid))

    def test_a_number_with_a_dot(self) -> None:
        self.site[ACT] = page(BODY.replace('data-number="3"', 'data-number="3."'))
        self.assertIn("### s3 — s. 3: Helmets.", self.run_law("text", self.act, "--article", "3")[1])

    def test_numbers(self) -> None:
        for said in ("ie/2010/act/90", "https://www.irishstatutebook.ie/eli/2010/act/90/enacted/en/html", "https://revisedacts.lawreform.ie/eli/2010/act/90/section/3A/revised/en/html"):
            self.assertEqual((recognise(said).id, recognise(said).source), (self.act, "ie"), said)
        self.assertEqual(self.run_law("text", f"{ie.REVISED}eli/2010/act/90/section/3A/revised/en/html")[0]["article"], "s. 3A")

    def test_search(self) -> None:
        rows = '<tr data-eli="{0}/en"><td><span>No.</span></td><td><a href="/eli/{0}/front/revised/en/html">{1}</a></td></tr>'
        self.site[f"{ie.REVISED}revacts/alpha"] = ("<html><body><table>" + rows.format("2024/act/7", "Bicycle Hire (Amendment) Act 2024") + rows.format("2010/act/90", "Bicycle Hire Act 2010") + rows.format("2011/si/4", "Bicycle Hire Order") + "</table></body></html>").encode()
        self.assertEqual([r["id"] for r in self.search("bicycle hire")], ["ie/2010/act/90", "ie/2024/act/7"])
        with self.assertRaises(SystemExit) as stop:
            self.search("tractor")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)

    def test_nothing_there_and_a_broken_answer_are_told_apart(self) -> None:
        self.assertIn("has no 99", self.ends(EXIT_NOT_FOUND, "text", self.act, "--article", "99"))
        self.assertIn("no revised text", self.ends(EXIT_NOT_FOUND, "text", "ie/2011/act/1"))
        self.ends(EXIT_USAGE, "text", self.act, "--article", "Table")
        self.ends(EXIT_USAGE, "text", "BOE-A-1994-26003")
        self.site[ACT] = b"<html><body>Service unavailable</body></html>"
        self.ends(EXIT_UPSTREAM, "text", self.act)
        self.site[ACT] = page(BODY.replace("Number 90 of 2010", "Number 91 of 2010"))
        self.ends(EXIT_UPSTREAM, "text", self.act)
        self.site[ACT] = page(BODY)
        self.site[TABLE] = b"<html><body>Service unavailable</body></html>"
        self.ends(EXIT_UPSTREAM, "text", self.act)


if __name__ == "__main__":
    unittest.main()
