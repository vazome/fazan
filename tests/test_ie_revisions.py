"""Offline tests for fazan/ie_revisions.py: small invented revisions, set as the Law Reform Commission sets its PDFs."""
from __future__ import annotations

import unittest

from fazan import ie, ie_revisions
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.country import CountryCase
from tests.test_ie import ACT, BODY, CHANGING, TABLE, new, note, page, row, section, table
from tests.us_print import Sheet, pdf

WORDS, MARGIN, NOTES = 11.0, 10.0, 9.4  # the invented font is a tenth lower than its size


class Print:
    """A revision, line by line."""

    def __init__(self, day: str, number: str = "90") -> None:
        self.number = number
        self.sheets = [Sheet().at(260, 700, WORDS, f"Number {number} of 2010").at(260, 650, WORDS, f"Updated to {day}")]
        # The contents, and the first page of the act without the usual header.
        self.sheets.append(Sheet().at(65, 720, MARGIN, "Section").at(153, 720, WORDS, "2.—Price."))
        self.sheets.append(Sheet().at(260, 700, WORDS, f"Updated to {day}").at(131, 650, WORDS, "AN ACT TO REGULATE THE HIRE OF BICYCLES."))
        self.y = 610.0

    def turn(self) -> Print:
        self.sheets.append(Sheet().at(144, 772, WORDS, f"S. 2 [No. {self.number}.] Bicycle Hire Act 2010 [2010.]"))
        self.y = 730.0
        return self

    def put(self, x: float, size: float, words: str, down: float = 11) -> Print:
        self.sheets[-1].at(x, self.y, size, words)
        self.y -= down
        return self

    def middle(self, words: str, size: float = WORDS) -> Print:
        self.y -= 20
        return self.put(334.8 - size * len(words) / 4, size, words, 22)

    def section(self, title: str, *lines: str) -> Print:
        """A line that begins with a space goes on in the paragraph before it."""
        self.y -= 25
        self.sheets[-1].at(65, self.y + 1.5, MARGIN, title)
        for n, line in enumerate(lines):
            self.y -= 0 if not n else 11 if line.startswith(" ") else 20
            self.sheets[-1].at(144 if line.startswith(" ") else 153, self.y, WORDS, line.strip())
        self.y -= 20
        return self

    def notes(self, *notes: str) -> Print:
        self.y -= 10
        self.put(144, NOTES, "Annotations", 18).put(144, NOTES, "Amendments:", 18)
        for told in notes:
            sign, _, words = told.partition(" ")
            self.sheets[-1].at(112, self.y, NOTES, sign)
            for part in words.split("|"):
                self.put(144, NOTES, part)
            self.y -= 8
        return self

    def pdf(self) -> bytes:
        return pdf(*self.sheets, wrong=False)


FEES = "Deleted (3.03.2015) by Fees Act 2015 (4/2015), s. 9(a), commenced on enactment."
SAFETY = "Substituted (1.05.2019) by Cycling Safety Act 2019 (8/2019), s. 3."
HELMET = section("3", "Helmets.", "<p>3.—The hirer shall offer a helmet.</p>")


def first(day: str = "1 September 2017", number: str = "90") -> Print:
    return (
        Print(day, number).middle("PART 1").middle("Hire")
        .section("Price.", "2.—(1) The hirer shall state a price before the con-", " tract is made. A contract says so.", "(2) F1[...]").notes("F1 " + FEES)
        .section("Helmets.", "3.—The hirer shall offer a helmet.")
    )


def second(day: str = "1 June 2020") -> Print:
    return (
        Print(day).middle("PART 1").middle("Hire")
        .section("Price.", "2.—(1) The hirer shall state F2[a fair price] before the con-", " tract is made. A contract says so.", "(2) F1[...]").notes("F1 " + FEES, "F2 " + SAFETY)
        .section("F3[Lamps.", "2A.—A bicycle has a lamp.]").notes("F3 Inserted (1.05.2019) by Cycling Safety Act 2019 (8/2019), s. 4.")
        .section("Helmets.", "3.—The hirer shall offer a helmet.")
    )


def address(n: int) -> str:
    return f"{ie_revisions.HOST}2010/90/act.pdf?versionId={n}"


def rows(*listed: tuple[str, str]) -> bytes:
    said = '<tr data-eli="2010/act/90/en"><td><a href="{}" title="with annotations">x</a></td><td><a href="{}" title="without annotations">x</a></td><td class="updated"><span>{}</span></td></tr>'
    return ("<html><body><table>" + '<tr data-eli="2011/act/9/en"></tr>' + "".join(said.format(link, link, day) for link, day in listed) + "</table></body></html>").encode()


TODAY = ("/eli/2010/act/90/revised/en/pdf?annotations=true", "1 Oct 2026")
STARTS = [row("Ss. 1-9", "1 March 2011", "S.I. No. 5 of 2011")]
EFFECTS = [row("S. 2(1) amended", "7/2024, s. 5(1)(a)", "1 July 2024", "x"), row("S. 2(1) amended", "8/2019, s. 3", "1 May 2019", "x"), row("S. 2(2) deleted", "4/2015, s. 9", "3 March 2015", "x")]


class EarlierRevisions(CountryCase):
    module, act, article = ie, "ie/2010/act/90", "2"

    def setUp(self) -> None:
        super().setUp()
        ie_revisions._parsed.cache_clear()
        self.site |= {
            ACT: page(BODY), TABLE: table(STARTS, EFFECTS), CHANGING: b"<html></html>",
            ie_revisions.LIST: rows(TODAY, (address(2), "1 Jun 2020"), (address(1), "1 Sept 2017")), address(1): first().pdf(), address(2): second().pdf(),
        }

    def ends(self, code: int, *args: str) -> str:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code, stop.exception.reason)
        return stop.exception.reason

    def day1(self, day: str, article: str = "2") -> tuple[str, str]:
        record, saved = self.compare(day, article=article)
        return record["act_status"]["day1"], saved.partition("### s")[2].partition("\n### s")[0].partition("\n## ")[0]

    def test_a_section_as_a_revision_printed_it(self) -> None:
        record, saved = self.run_law("text", self.act, "--article", "2", "--revision", "20170901")
        self.assertIn("### s2 — s. 2: Price. [in force since 20150303]\n2.—(1) The hirer shall state a price before the contract is made. A contract says so.\n", saved)
        self.assertIn("note, not law] F1 Deleted (3.03.2015)", saved)
        self.assertNotIn("(2) ...", saved)
        self.assertEqual((record["version_or_as_of"], record["source_url"]), ("20170901", address(1)))
        self.assertIn("Listed: 2020-06-01, 2017-09-01", self.ends(EXIT_NOT_FOUND, "text", self.act, "--article", "2", "--revision", "20180101"))
        self.ends(EXIT_USAGE, "text", self.act, "--revision", "20170901")

    def test_the_words_of_a_day_come_from_the_revision_that_proves_them(self) -> None:
        for day, words, edition in (
            ("2017-09-01", "state a price", "2017-09-01"), ("2016-01-01", "state a price", "2017-09-01"),  # back to the last change
            ("2019-04-30", "state a price", "2017-09-01"), ("2019-05-01", "state a fair price", "2020-06-01"),  # on to the next one
            ("2020-06-01", "state a fair price", "2020-06-01"), ("2024-06-30", "state a fair price", "2020-06-01"),
        ):
            state, said = self.day1(day)
            self.assertEqual(state, "in_force", day)
            self.assertIn(words, said, day)
            self.assertIn(f"Words of the revision updated to {edition}: {ie_revisions.HOST}", said, day)
        self.assertEqual(self.day1("2015-03-02")[0], "unknown")

    def test_an_answer_is_checked_against_the_older_words(self) -> None:
        record, _ = self.compare("2018-01-01")
        self.assertEqual(record["decision"], "choose")
        link = f"[s. 2]({self.file(record)}#day1)"
        self.assertNotIn("not in the", self.check(f'"The hirer shall state a price before the contract is made" {link}', "2018-01-01"))
        self.assertTrue(self.check(f'"The hirer shall state the full price before the contract is made" {link}', "2018-01-01").startswith("blocked"))

    def test_the_act_that_ended_the_old_words_is_named_for_its_rules(self) -> None:
        self.site[TABLE] = table(STARTS, [e.replace("1 May 2019", "").replace("1 July 2024", "") for e in EFFECTS])
        saved = self.compare("2018-01-01")[1]
        self.assertRegex(saved, r"older cases could not be read here: [^\n]*8/2019[^\n]*, in force from 2019-05-01")

    def test_a_change_between_that_later_texts_replaced_leaves_the_day_open(self) -> None:
        """Only the Statute Book, or only a note of today, names it."""
        with_row = table(STARTS, [*EFFECTS, row("S. 2(1) amended", "5/2018, s. 1", "1 February 2018", "x")])
        for site in ({TABLE: with_row}, {ACT: page(BODY.replace(note("F2", "Deleted"), "").replace('<div class="f-note"><p class="shouldernote1">F2', note("E1", "Previous affecting provision: subs. (1) amended (1.02.2018) by <i>Price Act 2018</i> (5/2018), s. 1; substituted as per F-note above.") + '<div class="f-note"><p class="shouldernote1">F2'))}):
            before = dict(self.site)
            self.site |= site
            self.assertEqual(self.day1("2018-01-31")[0], "in_force")
            state, said = self.day1("2018-06-01")
            self.assertEqual(state, "unknown")
            self.assertIn("the section was changed, or can have been", self.compare("2018-06-01")[1])
            self.site = before

    def test_a_change_without_a_day_leaves_the_days_behind_it_open(self) -> None:
        self.site[TABLE] = table(STARTS, [*EFFECTS, row("S. 2(1) amended", "5/2018, s. 1", "", "")])
        self.assertEqual(self.day1("2018-06-01")[0], "unknown")
        self.assertEqual(self.day1("2017-09-01")[0], "in_force")

    def test_a_change_that_the_revision_missed(self) -> None:
        self.site[TABLE] = table(STARTS, [*EFFECTS, row("S. 2(1) amended", "5/2016, s. 1", "1 February 2017", "x")])
        self.assertIn("does not name a change that had started: act 5/2016", self.compare("2017-09-01")[1])

    def test_a_change_by_an_act_of_which_the_revision_names_another(self) -> None:
        """The revision holds one change of an act and has missed the other: its words are old, and it does not know."""
        twice = "Substituted (3.03.2015) by <i>Fees Act 2015</i> (4/2015), s. 9(b), S.I. No. 7 of 2015."
        self.site[ACT] = page(BODY.replace("</p><p>(2) ", "</p><p>(1A) " + new("F8", "And the hour.") + "</p><p>(2) ", 1).replace('<div class="c-note"><p class="shouldernote1">C2', note("F8", twice) + '<div class="c-note"><p class="shouldernote1">C2'))
        record, saved = self.compare("2018-01-01")
        self.assertEqual(record["act_status"]["day1"], "unknown")
        self.assertIn("does not name a change that had started: F8 Substituted (3.03.2015)", saved)
        record, saved = self.run_law("text", self.act, "--article", "2", "--revision", "20170901")
        self.assertIn("CHECK: later sources of the Law Reform Commission do not agree", saved)
        self.assertTrue(self.check(f'"The hirer shall state a price before the contract is made" [s. 2]({self.file(record)})', "2017-09-01").startswith("blocked"))

    def test_the_day_in_the_file_counts_and_not_the_day_of_the_list(self) -> None:
        self.site[ie_revisions.LIST] = rows(TODAY, (address(2), "1 Jan 2019"), (address(1), "1 Sep 2017"))
        state, said = self.day1("2019-01-01")
        self.assertIn("state a price", said)
        self.run_law("text", self.act, "--article", "2", "--revision", "20190101")
        self.assertIn("the file says that it was updated to 2020-06-01", self.said)

    def test_two_revisions_that_differ_without_a_named_change(self) -> None:
        other = second()
        other.sheets[2].lines = [(x, y, size, words.replace("offer a helmet", "sell a helmet")) for x, y, size, words in other.sheets[2].lines]
        self.site[address(2)] = other.pdf()
        changed = HELMET.replace("a helmet", new("F9", "a good helmet")).replace("</section>", '<div class="annotations">' + note("F9", "Substituted (1.07.2024) by <i>Bicycle Hire (Amendment) Act 2024</i> (7/2024), s. 6.") + "</div></section>")
        self.site[ACT] = page(BODY.replace(HELMET, changed))
        state, said = self.day1("2018-01-01", "3")
        self.assertEqual(state, "unknown")
        self.assertIn("differ, and no source names a change", self.compare("2018-01-01", article="3")[1])
        self.assertEqual(self.day1("2021-01-01", "3")[0], "in_force")

    def test_a_section_on_the_first_page_and_none_from_the_contents(self) -> None:
        revision = Print("1 September 2017").section("Price.", "2.—(1) The price is stated.")
        self.assertIn("Price.", "".join(words for *_, words in revision.sheets[1].lines))
        self.site[address(1)] = revision.pdf()
        self.site[TABLE] = table(STARTS, EFFECTS[:2])
        self.assertIn("(1) The price is stated.", self.run_law("text", self.act, "--article", "2", "--revision", "20170901")[1])

    def test_what_the_pdf_does_not_show_surely_is_not_read(self) -> None:
        def told(revision: Print) -> str:
            self.site[address(1)] = revision.pdf()
            return self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "2", "--revision", "20170901")

        start = lambda: Print("1 September 2017")  # noqa: E731
        self.assertIn("a table or a formula", told(start().section("Price.", "2.—(1) The price is this:").middle("TABLE")))
        self.assertIn("small type", told(start().section("Price.", "2.—(1) The price is this:").put(153, NOTES, "Per hour 5 euro")))
        self.assertIn("never closed", told(start().section("Price.", "2.—(1) F1[The price is this:").notes("F1 " + FEES)))
        self.assertIn("never opened", told(start().section("Price.", "2.—(1) The price is this:]")))
        self.assertIn("notes on F1 could not be read", told(start().section("Price.", "2.—(1) F1[The price] is this:")))
        self.assertIn("two sections with this number", told(start().section("Price.", "2.—(1) One.").section("Price.", "2.—(1) Two.")))
        self.assertIn("no such section", told(start().section("Helmets.", "3.—The hirer shall offer a helmet.")))
        self.assertIn("behind its notes", told(start().section("Price.", "2.—(1) F1[One].").notes("F1 " + FEES).put(144, WORDS, "And more words.")))
        self.assertIn("another act", told(first(number="91")))
        self.site[address(1)] = b"%PDF-1.4 cut"
        self.assertIn("cannot be read", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "2", "--revision", "20170901"))

    def test_words_that_have_not_started_are_not_given_as_law(self) -> None:
        waits = "F1 Inserted by Fees Act 2015 (4/2015), s. 9, not commenced as of date of revision."
        self.site[TABLE] = table(STARTS, EFFECTS[:2])
        self.site[address(1)] = Print("1 September 2017").section("Price.", "2.—(1) The price is stated.", "(2) F1[...]").notes(waits).pdf()
        self.assertIn("2.—(1) The price is stated.\n", self.run_law("text", self.act, "--article", "2", "--revision", "20170901")[1])
        self.site[address(1)] = Print("1 September 2017").section("Price.", "2.—(1) The price is F1[stated] now.").notes(waits).pdf()
        self.assertIn("cannot be told apart", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "2", "--revision", "20170901"))

    def test_a_section_that_was_repealed_and_the_notes_of_its_part(self) -> None:
        self.site[address(1)] = Print("1 September 2017").middle("PART 1").notes("C5 Application of Part restricted (1.01.2016) by Parks Act 2015 (12/2015), s. 3.").section("Price.", "2.—F1[...]").notes("F1 " + FEES.replace("Deleted", "Repealed")).pdf()
        record, saved = self.run_law("text", self.act, "--article", "2", "--revision", "20170901")
        self.assertEqual(record["act_status"], "not_in_force")
        self.assertIn("C5 Application of Part restricted", saved)

    def test_a_schedule_and_what_stands_behind_the_act_are_no_section(self) -> None:
        self.site[address(1)] = first().middle("FIRST SCHEDULE").section("Section 3.", "9.—These words belong to a form.").pdf()
        self.assertIn("no such section", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "9", "--revision", "20170901"))
        self.assertIn("only sections are read", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "Sch. 1", "--revision", "20170901"))

    def test_the_list(self) -> None:
        with self.assertRaises(SystemExit) as stop:
            self.site[ie_revisions.LIST] = b"<html><body>Service unavailable</body></html>"
            self.compare("2018-01-01")
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)
        self.site[ie_revisions.LIST] = rows(TODAY, ("https://example.org/act.pdf", "1 Sep 2017"))
        self.assertIn("in an unknown form", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "2", "--revision", "20170901"))
        self.site[ie_revisions.LIST] = rows(TODAY)
        self.assertIn("offers no earlier revision", self.compare("2018-01-01")[1])

    def test_nothing_is_fetched_when_todays_text_proves_the_day(self) -> None:
        self.compare("2024-07-01")
        self.assertNotIn(ie_revisions.LIST, self.asked)


if __name__ == "__main__":
    unittest.main()
