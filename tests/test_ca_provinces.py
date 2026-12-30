"""Offline tests for fazan/ca_provinces*.py, on small invented acts in the forms of e-Laws, BC Laws and Manitoba Laws."""
from __future__ import annotations

import json
import unittest

from fazan import ca_provinces, ca_provinces_bc
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from fazan.applicable import gap_id
from fazan.ca_provinces import covers, day_of
from tests.country import CountryCase

LINK = '<span class="MsoHyperlink"><a href="/laws/statute/{act}"><span class="citation">{name}</a></span> - {when}</p></span>'


def history(*rows: tuple[str, str, str]) -> str:
    return '<p class="footnoteLeft  amendments-heading  collapsed"><b>Section Amendments with date in force (d/m/y)</b></p>' + "".join('<p class="footnoteLeft amendments collapsed">' + LINK.format(name=n, act=a, when=w) for n, a, w in rows)


TOC = '<div align="center"><table class="MsoNormalTable"><tr><td><p class="TOCid"><a href="#BK1"><u>1.</u></a></p></td><td><p class="table">Bells</p></td></tr></table></div>'
OLD = f"""<div class="WordSection1"><p class="toc tocExpandable">CONTENTS</p>{TOC}
<p class="partnum-e"><a name="BK0"></a>part i <br> bells</p>
<p class="headnote-e">Bells</p>
<p class="section">  <a name="BK1"></a><b>1. </b>(1) A bicycle for hire shall have a bell, unless it is a tricycle.  <span class="citation">2008, c. 5, s. 1 (1).</p></span>
<p class="headnote-e">Tone</p>
<p class="subsection-e">  (2) The bell shall be heard at 20 m<sup>2</sup>.  2008, c. 5, s. 1 (2).</p>
{history(("2010, c. 9, s. 3", "S10009#s3", "01/01/2011"))}
<p class="headnote-e">Fees</p>
<p class="section"><b>2.</b> The fee is $5 for each hour. <span class="citation">2008, c. 5, s. 2.</p></span>
<p class="section"><b>3.-5.</b> <span class="ovsmallcap">Omitted (amends other Acts).</span></p>
</div>"""
NOW = f"""<div class="WordSection1">{TOC}
<p class="headnote">Bells</p>
<p class="section"><a name="BK1"></a><b>1 </b>(1) A bicycle for hire shall have a bell and a lamp. <span class="citation">2008, c. 5, s. 1 (1)</span>; <span class="citation">2020, c. 7, Sched. 2, s. 4.</p></span>
<p class="headnote">Tone</p>
<p class="subsection">(2) The bell shall be heard at 20 m<sup>2</sup>. <span class="citation">2008, c. 5, s. 1 (2).</p></span>
<p class="Pnote">Note: On a day to be named by proclamation, subsection 1 (2) of the Act is repealed.</p>
<p class="Ysubsection">(2) The bell shall be heard at 30 m.</p>
{history(("2010, c. 9, s. 3", "S10009#s3", "01/01/2011"), ("2020, c. 7, Sched. 2, s. 4", "S20007#sched2s4", "1/03/2020"), ("2025, c. 1, s. 9", "S25001#s9", "not in force"))}
<p class="headnote">Fees</p>
<p class="section"><b>2 </b>The fee is $5 for each hour. <span class="citation">2008, c. 5, s. 2.</p></span>
{history(("2021, c. 3, s. 1", "S21003#s1", "01/06/2015"))}
<p class="headnote">Locks</p>
<p class="section"><b>2.1 </b>Each bicycle shall have a lock. <span class="citation">2020, c. 7, Sched. 2, s. 5.</p></span>
<p class="section"><b>3<b>-5</b> </b><span class="ovsmallcap">Omitted (amends other Acts).</span></p>
<p class="Yheadnote">Helmets</p>
<p class="Ysection"><b>6 </b>Riders shall wear a helmet.</p>
<p class="headnote">Transition, lamps</p>
<p class="section"><b>7 </b>Section 1, as it read on February 29, 2020, applies to a bicycle hired before that day.</p>
<p class="schedule">Schedule 1 <br> Prices</p>
<table class="MsoNormalTable"><tr><td><p class="table">Bicycle</p></td><td><p class="table">$5</p></td></tr></table>
</div>"""
AMENDING = """<div><p class="headnote">Commencement</p><p class="Psection">2 (1) This Act comes into force on Royal Assent.</p>
<p class="Pschedule"><span>SCHEDULE 1 <br> OTHER ACT</span></p><p class="headnote">Commencement</p><p class="Psection">9 This Schedule comes into force on May 5, 2020.</p>
<p class="Pschedule"><span>SCHEDULE 2 <br> BICYCLE HIRE ACT</span></p><p class="Psection">4 Section 1 of the Act is repealed and the following substituted:</p>
<p class="headnote">Application</p><p class="section"><b>1 </b>Not a rule of this act.</p><p class="Psection">5 The Act is amended by adding the following section:</p>
<p class="headnote">Commencement</p><p class="Psection">6 This Schedule comes into force on March 1, 2020.</p></div>"""


class ProvinceCase(CountryCase):
    not_alone = ("Section 3-5",)  # repealed together, asked for one by one
    module = ca_provinces

    def verdict(self, record: dict[str, object], claim: str, *days: str) -> str:
        """The checker on an answer that tells every open point, so that only its quotations can block it."""
        file = self.file(record)
        points = [f"Not looked into: [open point]({file}#{gap_id(g)})." for g in record["gaps"]]  # type: ignore[union-attr]
        return self.check("\n\n".join([claim.replace("FILE", file), *points]), *days)


class Ontario(ProvinceCase):
    act, article, place = "ca-on/08b05", "1", "ca-on"
    api = "https://www.ontario.ca/laws/api/v2/legislation/en/"

    def setUp(self) -> None:
        super().setUp()
        self.versions = [("statute/08b05", "2020-03-01", ""), ("statute/08b05/v2", "2011-01-01", "2020-02-29"), ("statute/08b05/v1", "2008-05-01", "2010-12-31")]
        self.text("statute/08b05", NOW, "2020-03-01")
        self.text("statute/08b05/v2", OLD, "2011-01-01", "historical")
        self.text("statute/s20007", AMENDING, "2020-02-01", "source")
        self.listed()
        self.site[self.api + "currency-date"] = b"December 10, 2026"

    def text(self, ref: str, content: str, first: str, state: str = "current", **more: object) -> None:
        self.site[f"{self.api}doc-search/{ref}"] = json.dumps({"content": content, "title": "Bicycle Hire Act, 2008, S.O. 2008, c. 5", "alias": ref, "state": state, "dateFrom": f"{first}T04:00:00.000Z", **more}).encode()

    def listed(self, total: int | None = None) -> None:
        rows = [{"_source": {"alias": {"en": ref}, "dateFrom": {"en": f"{first}T04:00:00.000Z"}, **({"dateTo": {"en": f"{last}T04:00:00.000Z"}} if last else {})}} for ref, first, last in self.versions]
        self.site[self.api + "act-versions/statute/08b05"] = json.dumps({"aggregations": {"all": {"versions": {"hits": {"hits": {"total": {"value": len(rows) if total is None else total}, "hits": rows}}}}}}).encode()

    def test_two_wordings(self) -> None:
        record, text = self.compare("2019-05-01", "2021-05-01")
        self.assertEqual((record["decision"], record["article"], record["official"]), ("choose", "Section 1", True))
        self.assertIn("### 1 — Section 1: Bells [text of the act since 20110101]\n(1) A bicycle for hire shall have a bell, unless it is a tricycle.\n(2) The bell shall be heard at 20 m^2.\n", text)
        self.assertIn("[text of the act since 20200301]\n(1) A bicycle for hire shall have a bell and a lamp.\n(2) The bell", text)
        self.assertNotIn("\n(2) The bell shall be heard at 30 m.", text)
        self.assertIn("enacted and not in force: 2025, c. 1, s. 9", text)
        self.assertIn("up to 2026-12-10", text)
        right = 'It said "A bicycle for hire shall have a bell, unless it is a tricycle" [s. 1](FILE#day1). The rule: "Section 1, as it read on February 29, 2020, applies to a bicycle hired before that day" [rule](FILE#rule).'
        days = ("2019-05-01", "2021-05-01")
        self.assertEqual(self.verdict(record, right, *days), "passed ")
        self.assertIn("blocked", self.verdict(record, right.replace("tricycle", "scooter"), *days))
        self.assertIn("blocked", self.verdict(record, right.replace("#day1", "#day2"), *days))

    def test_the_rules_come_from_the_act_and_from_the_schedule_that_changed_it(self) -> None:
        _, text = self.compare("2019-05-01", "2021-05-01")
        rules = text.partition("## Transitional and application rules")[2]
        self.assertIn("Section 1, as it read on February 29, 2020", rules)
        self.assertIn("This Schedule comes into force on March 1, 2020.", rules)
        self.assertIn("This Act comes into force on Royal Assent.", rules)
        for other in ("May 5, 2020", "Not a rule of this act", "is amended by adding"):
            self.assertNotIn(other, rules)

    def test_a_text_of_one_day_can_be_quoted(self) -> None:
        record, text = self.run_law("text", self.act, "--article", "s. 1(2)", "--as-of", "20150601")
        self.assertEqual((record["version_or_as_of"], record["act_status"], record["unmerged_changes"]), ("20150601", "in_force", []))
        self.assertIn("a bell, unless", text)
        compared = self.compare("2015-06-01")[0]
        claim = f'"A bicycle for hire shall have a bell, unless it is a tricycle" [s. 1]({self.file(record)}#day1). "Section 1, as it read on February 29, 2020, applies to a bicycle hired before that day" [rule](FILE#rule).'
        self.assertEqual(self.verdict(compared, claim, "2015-06-01"), "passed ")
        self.assertIn("blocked", self.verdict(compared, claim.replace("#day1", "#today"), "2015-06-01"))

    def test_without_a_day_the_text_speaks_for_the_last_day_the_publisher_vouches_for(self) -> None:
        self.assertEqual(self.run_law("text", self.act, "--article", "1")[0]["version_or_as_of"], "20261210")
        self.assertIsNone(self.run_law("text", self.act, "--article", "1", "--as-of", "20261220")[0]["unmerged_changes"])
        self.assertEqual(self.compare("2026-12-20")[0]["decision"], "incomplete")

    def test_the_usual_delay_is_told_and_a_long_one_blocks(self) -> None:
        late = "worked in the changes up to 2026-12-10"
        record, _ = self.compare("2021-01-01")
        self.assertEqual(record["decision"], "same")
        self.assertIn(late, " ".join(record["gaps"]))
        text, _ = self.run_law("text", self.act, "--article", "1", "--as-of", "20261220")
        self.assertIn(late, " ".join(text["may_lack"]))
        text, _ = self.run_law("text", self.act, "--article", "1")
        self.assertIn("not for 20261225", self.general(f"[Section 1]({self.file(text)}#today)."))
        self.site[self.api + "currency-date"] = b"December 10, 2021"
        self.assertEqual(self.compare("2021-01-01")[0]["decision"], "incomplete")
        text, _ = self.run_law("text", self.act, "--article", "1", "--as-of", "20261220")
        self.assertEqual((text["unmerged_changes"], text.get("may_lack")), (None, None))

    def test_what_is_not_in_force(self) -> None:
        for article, day, state in (("2.1", "20190101", "not_yet_in_force"), ("6", "20250101", "not_yet_in_force"), ("1", "20070101", "not_yet_in_force")):
            self.assertEqual(self.run_law("text", self.act, "--article", article, "--as-of", day)[0]["act_status"], state, article)

    def test_a_change_made_for_the_past_blocks(self) -> None:
        """An act of 2021 changed section 2 from June 2015: the text kept for 2016 does not have it."""
        record, text = self.compare("2016-01-01", article="2")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("made for the past: 2021, c. 3, s. 1", text)
        self.assertEqual(self.compare("2014-01-01", article="2")[0]["act_status"]["day1"], "in_force")

    def test_words_the_publisher_leaves_out_are_not_known(self) -> None:
        self.assertEqual(self.compare("2016-01-01", article="4")[0]["decision"], "incomplete")

    def test_a_schedule_is_no_part_of_the_section_before_it(self) -> None:
        self.assertIn("### schedule-1 — Schedule 1: Prices [text of the act since 20200301]\nBicycle | $5", self.run_law("text", self.act, "--article", "Schedule 1")[1])
        self.assertNotIn("$5", self.run_law("text", self.act, "--article", "7")[1])

    def test_a_repealed_act(self) -> None:
        self.text("statute/08b05", NOW, "2020-03-01", "rrs", description="Note: This Act was repealed on March 1, 2020. See: 2020, c. 7.")
        self.assertEqual(self.run_law("text", self.act, "--article", "1", "--as-of", "20210101")[0]["act_status"], "not_in_force")
        self.assertEqual(self.run_law("text", self.act, "--article", "1", "--as-of", "20190101")[0]["act_status"], "in_force")
        self.text("statute/08b05", NOW, "2020-03-01", "rrs", description="Spent.")
        with self.assertRaises(SystemExit) as gone:
            self.run_law("text", self.act, "--article", "1", "--as-of", "20210101")
        self.assertEqual(gone.exception.code, EXIT_UPSTREAM)

    def test_failures_are_told_apart(self) -> None:
        def code(*args: str) -> object:
            with self.assertRaises(SystemExit) as stopped:
                self.run_law(*args)
            return stopped.exception.code

        self.assertEqual(code("text", self.act, "--article", "99"), EXIT_NOT_FOUND)
        self.assertEqual(code("text", "ca-on/99z99", "--article", "1"), EXIT_NOT_FOUND)
        self.assertEqual(code("text", self.act, "--article", "bells"), EXIT_USAGE)
        self.assertEqual(code("text", self.act, "--article", "1", "--as-of", "20301231"), EXIT_USAGE)
        self.text("statute/08b05/v2", OLD, "2012-01-01", "historical")  # the text of another period
        self.assertEqual(code("text", self.act, "--article", "1", "--as-of", "20150101"), EXIT_UPSTREAM)
        self.listed(total=9)  # the list of periods is cut
        self.assertEqual(code("text", self.act, "--article", "1"), EXIT_UPSTREAM)
        self.site[f"{self.api}doc-search/statute/08b05"] = b"<html>busy</html>"
        self.assertEqual(code("text", self.act, "--article", "1"), EXIT_UPSTREAM)

    def test_a_day_between_two_periods_is_not_proven(self) -> None:
        self.versions[1] = ("statute/08b05/v2", "2011-01-01", "2019-12-31")
        self.listed()
        self.assertEqual(self.compare("2020-02-10")[0]["decision"], "incomplete")

    def test_search(self) -> None:
        rows = [{"_source": {"alias": {"en": "regulation/080123"}, "title": {"en": "GENERAL"}, "volume": {"en": "O. Reg. 123/08"}, "act": {"en": "Bicycle Hire Act, 2008"}}}, {"_source": {"alias": {"en": "statute/08b05"}, "title": {"en": "Bicycle Hire Act, 2008, S.O. 2008, c. 5"}}}, {"_source": {"alias": {"en": "statute/90z01"}, "title": {"en": "Bicycle Act"}}}]
        self.site[f"{self.api}advanced-search?text=bicycle hire&selection=current&result=statute,regulation&page=1&pageSize=50&sort=Relevance&highlight=&searchWithin=title"] = json.dumps({"hits": {"hits": rows}}).encode()
        self.assertEqual([r["id"] for r in self.search("bicycle hire")], ["ca-on/08b05", "ca-on/080123"])


SPACES = 'xmlns:act="http://www.gov.bc.ca/2013/legislation/act" xmlns:bcl="http://www.gov.bc.ca/2013/bclegislation" xmlns:in="http://www.qp.gov.bc.ca/2013/inline"'


def sub(num: str, words: str, inside: str = "") -> str:
    return f"<bcl:subsection><bcl:num>{num}</bcl:num><bcl:text>{words}</bcl:text>{inside}</bcl:subsection>"


def para(num: str, words: str) -> str:
    return f"<bcl:paragraph><bcl:num>{num}</bcl:num><bcl:text>{words}</bcl:text></bcl:paragraph>"


def section(num: str, title: str, inside: str) -> str:
    return f"<bcl:section><bcl:marginalnote>{title}</bcl:marginalnote><bcl:num>{num}</bcl:num>{inside}</bcl:section>"


LONG = "A person who hires out bicycles must keep a list of all of them at the place of business."
BC_ACT = "".join([
    section("1", "Definitions", "<bcl:text>In this Act:</bcl:text><bcl:definition><bcl:text><in:term>bell</in:term> means a device under section 2 <in:desc>[bells]</in:desc>;</bcl:text></bcl:definition><bcl:definition><bcl:text><in:term>rider</in:term> means a person on a bicycle.</bcl:text></bcl:definition>"),
    section("2", "Bells", sub("1", "A bicycle must have a bell and a lamp.") + sub("2", "The bell must be", para("a", "loud, and") + para("b", "clean.")) + sub("3) and (4", "[Repealed 2019-4-2.]")),
    section("3", "Lists", sub("1", LONG)),
    section("4", "Offence", "<bcl:text>[Repealed 2019-4-3.]</bcl:text>"),
    section("5", "Locks", "<bcl:text>A bicycle must have a lock.</bcl:text>"),
    section("6", "Lending", sub("1", "Lending is free.") + sub("2", "Not a word more.")),
    section("7", "Parking", para("a", "at a rack, or") + para("b", "on a street.")),
    section("8", "Riding", sub("1", "A rider must not", para("a", "do any of the following in a park:"))),
])


def change(at: str, note: str, eff: str, before: str = "", more: str = "") -> str:
    return f'<change section="{at}"><changenote eff="{eff}"{more}>{note} by <chapnum>2019-4-1</chapnum>, effective {eff} (Royal Assent).</changenote>{before}</change>'


PIT = "".join([
    change("2", "Section 2 (1) BEFORE amended", "May 1, 2019", "<subsection><subsectionnumber>1</subsectionnumber><subsectiontext>A bicycle must have</subsectiontext></subsection><paragraph><paragraphnumber>a</paragraphnumber><paragraphtext>a bell, or</paragraphtext></paragraph><paragraph><paragraphnumber>b</paragraphnumber><paragraphtext>a horn.</paragraphtext></paragraph>"),
    change("2", "Section 2 (3) and (4) BEFORE repealed", "May 1, 2019", sub("3", "The bell is red.") + sub("4", "The horn is blue.")),
    change("1", 'Section 1 definition of "horn" BEFORE repealed', "May 1, 2019", "<definition><term>horn</term><def>means a loud device;</def></definition>"),
    change("3", "Section 3 (1) (part) BEFORE amended", "June 1, 2018", sub("1", "Keep a list.")),
    change("4", "Section 4 BEFORE repealed", "May 1, 2019", section("4", "Offence", "<bcl:text>Riding without a bell is an offence.</bcl:text>")),
    change("5", "Section 5 was enacted", "May 1, 2019"),
    change("6", "Section 6 (2) BEFORE amended", "May 1, 2019", sub("2", LONG)),
    change("7", "Section 7 (c) BEFORE repealed", "May 1, 2019", para("c", "in a yard.")),
    change("7", "Section 7 (b) was added", "May 1, 2012"),
    change("8", "Section 8 (1) (a) BEFORE amended", "May 1, 2019", para("a", "do any of these:")),
    change("Part 1 heading", "Part 1 heading BEFORE amended", "May 1, 2024"),
])


class BritishColumbia(ProvinceCase):
    act, article, place = "ca-bc/98007", "2", "ca-bc"
    texts = "https://www.bclaws.gov.bc.ca/civix/document/id/complete/statreg/"

    def setUp(self) -> None:
        super().setUp()
        self.act_text()
        self.changes(PIT)
        self.site[self.texts + "98007_01"] = b"<html><p>This Act is current to December 15, 2026</p></html>"

    def act_text(self, year: str = "1998", number: str = "98007", root: str = "") -> None:
        self.site[f"{self.texts}{number}_01/xml"] = f'<act:act {SPACES} {root}><act:title>Bicycle Hire Act</act:title><act:chapter>7</act:chapter><act:yearenacted>{year}</act:yearenacted><act:assentedto>May 3, {year}</act:assentedto><act:content>{BC_ACT}</act:content></act:act>'.encode()

    def changes(self, inside: str, number: str = "98007") -> None:
        self.site[f"{self.texts}{number}_pit/xml"] = f"<act_pit {SPACES}>{inside}</act_pit>".encode()

    def shown(self, article: str, day: str) -> str:
        return self.run_law("text", self.act, "--article", article, "--as-of", day)[1].partition("---\n\n")[2]

    def unproven(self, article: str, day: str) -> str:
        record, text = self.compare(day, article=article)
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        return text

    def test_two_wordings(self) -> None:
        record, text = self.compare("2018-05-01", "2020-05-01")
        self.assertEqual(record["decision"], "choose")
        self.assertIn("### 2 — Section 2: Bells [text of the act since 20000906]\n(1) A bicycle must have\n(a) a bell, or\n(b) a horn.\n(2) The bell must be\n(a) loud, and\n(b) clean.\n(3) The bell is red.\n(4) The horn is blue.\n", text)
        self.assertIn("[in force since 20190501]\n(1) A bicycle must have a bell and a lamp.\n", text)
        self.assertIn("Fazan put the words of 2018-05-01 together", text)
        self.assertIn("SBC 2019, c. 4, s. 1, in force from 2019-05-01", text)
        for words, day, result in (("The horn is blue", "day1", "passed"), ("The horn is blue", "day2", "blocked"), ("The horn is green", "day1", "blocked")):
            self.assertIn(result, self.verdict(record, f'"{words}" [s. 2](FILE#{day}).', "2018-05-01", "2020-05-01"))

    def test_a_definition_that_was_repealed_comes_back_to_its_place(self) -> None:
        self.assertIn('"bell" means a device under section 2;\n"horn" means a loud device;\n"rider" means', self.shown("1", "20180501"))

    def test_the_state_on_a_day(self) -> None:
        for article, day, state in (("4", "20180501", "in_force"), ("4", "20200501", "not_in_force"), ("5", "20180501", "not_yet_in_force"), ("5", "20190501", "in_force"), ("2", "19970101", "not_yet_in_force")):
            self.assertEqual(self.run_law("text", self.act, "--article", article, "--as-of", day)[0]["act_status"], state, (article, day))

    def test_a_change_that_cannot_be_taken_back_blocks(self) -> None:
        self.assertIn("Section 3 (1) (part) BEFORE amended", self.unproven("3", "2018-01-01"))
        self.assertIn(LONG, self.shown("3", "20180601"))

    def test_older_words_that_belong_to_another_section_block(self) -> None:
        """BC Laws lists section 63 (2) of the Residential Tenancy Act with the older words of section 62 (2)."""
        self.unproven("6", "2018-01-01")

    def test_a_list_whose_or_moved_without_a_note_blocks(self) -> None:
        """Putting (c) back leaves "at a rack, or" two places before the end: the source did not tell that the "or" moved."""
        self.unproven("7", "2018-01-01")
        self.assertIn("(b) on a street.", self.shown("7", "20190501"))

    def test_an_older_part_printed_without_what_stood_below_it_blocks(self) -> None:
        self.unproven("8", "2018-01-01")

    def test_before_the_list_of_changes_nothing_is_proven(self) -> None:
        self.assertIn("begin on 2000-09-06", self.unproven("2", "2000-01-01"))

    def test_two_changes_of_one_day_to_one_place_block(self) -> None:
        self.changes(PIT + change("2", "Section 2 (1) BEFORE amended", "May 1, 2019", sub("1", "Other words.")))
        self.unproven("2", "2018-01-01")

    def test_a_day_given_in_two_ways_is_open_between_them(self) -> None:
        self.changes(change("2", "Section 2 (1) BEFORE amended", "May 1, 2019", sub("1", "Older words.")).replace("effective May 1, 2019", "effective May 9, 2019"))
        self.unproven("2", "2019-05-04")
        self.assertIn("Older words.", self.shown("2", "20190430"))
        self.assertIn("a lamp", self.shown("2", "20190509"))

    def test_a_change_made_for_the_past_is_told(self) -> None:
        self.changes(change("5", "Section 5 was enacted", "May 1, 2019", more=' retro="June 9, 2019"'))
        self.assertIn("was made later, on 2019-06-09", self.compare("2019-05-20", article="5")[1])

    def test_an_act_since_2000_needs_the_day_of_its_start(self) -> None:
        self.act = "ca-bc/02007"
        self.act_text("2002", "02007")
        self.changes(change("5", "Section 5 was enacted", "May 1, 2019"), "02007")
        self.site[self.texts + "02007_01"] = self.site[self.texts + "98007_01"]
        self.unproven("2", "2010-01-01")
        self.site[self.texts + "tlc02007/xml"] = b"<tlc><cif><cifnumber>1 to 3</cifnumber><cifline><cifchange>en</cifchange><cifdate>1 Jan 2004 (BC Reg <regnum>1/03</regnum>)</cifdate></cifline></cif></tlc>"
        self.assertIn("[in force since 20040101]", self.shown("2", "20100101"))
        self.assertEqual(self.run_law("text", self.act, "--article", "2", "--as-of", "20030101")[0]["act_status"], "not_yet_in_force")

    def test_failures_are_told_apart(self) -> None:
        def code(*args: str) -> object:
            with self.assertRaises(SystemExit) as stopped:
                self.run_law(*args)
            return stopped.exception.code

        self.assertEqual(code("text", self.act, "--article", "99"), EXIT_NOT_FOUND)
        self.assertEqual(code("text", "ca-bc/99999", "--article", "1"), EXIT_NOT_FOUND)
        self.changes("")
        self.assertEqual(code("text", self.act, "--article", "2", "--as-of", "20180101"), EXIT_UPSTREAM)
        del self.site[f"{self.texts}98007_pit/xml"]  # no list at all: only today's words are known
        self.assertEqual(code("text", self.act, "--article", "2", "--as-of", "20180101"), EXIT_UPSTREAM)
        self.assertIn("a lamp", self.run_law("text", self.act, "--article", "2")[1])
        self.site[f"{self.texts}98007_01/xml"] = b"<html/>"
        self.assertEqual(code("text", self.act, "--article", "2"), EXIT_UPSTREAM)

    def test_search_reads_the_folders_of_the_first_letters(self) -> None:
        folder = "https://www.bclaws.gov.bc.ca/civix/content/complete/statreg/"
        entry = "<dir><CIVIX_DOCUMENT_TITLE>{}</CIVIX_DOCUMENT_TITLE><CIVIX_DOCUMENT_ID>{}</CIVIX_DOCUMENT_ID></dir>"
        self.site[folder] = f"<root>{entry.format('-- B --', '11')}{entry.format('-- H --', '12')}</root>".encode()
        self.site[f"{folder}11/"] = f"<root>{entry.format('Bicycle Hire Act [SBC 1998] c. 7', '77')}{entry.format('Bicycle Hire Act [RSBC 1996] c. 9', '96009rep')}</root>".encode()
        self.site[f"{folder}12/"] = b"<root/>"
        self.assertEqual([r["id"] for r in self.search("bicycle hire act")], ["ca-bc/98007"])

    def test_paths(self) -> None:
        paths = ca_provinces_bc._paths
        self.assertEqual(paths("(1) (a) and (b)"), [("1", "a"), ("1", "b")])
        self.assertEqual(paths("(2) (n) and (3) (e)"), [("2", "n"), ("3", "e")])
        self.assertEqual(paths("(4.1) to (4.3)"), [("4.1",), ("4.2",), ("4.3",)])


def row(number: str, words: str, title: str = "", note: str = "") -> str:
    head = f'<h6 class="secheading">{title}</h6>' if title else ""
    return f'<div class="regrow" id="{number}"><div class="regcol-e">{head}<p><span class="secnum">{number} &nbsp; </span>{words}</p>{note}</div><div class="regcol-f"><p><span class="secnum">{number} &nbsp; </span>Les v&eacute;los.</p></div></div>'


MB_HEAD = '<html><head><meta name="ActEn" content="The Bicycle Hire Act, C.C.S.M. c. B70"></head><body><div class="content" id="content">'
MB_NOW = f"""{MB_HEAD}This version is current as of <span>December 23, 2026</span>.<br>It has been in effect since <span>June 1, 2020</span>.<br>
<details><summary>Previous version(s)</summary><ul><li><a href="../archive/b70(2020-05-31)e.php?df=2014-01-01">1 Jan. 2014 to 31 May 2020</a></li></ul></details>
<p>(Assented to June 3, 2010)</p>
{row("1(1)", 'A bicycle must have a bell and a co<a href="/40x-page.html"> </a>ver.', "Bells")}
{row("1(2)", "The bell must be loud.", "Tone", '<p class="note"><a href="../2020/c00520.php?lang=en#3">S.M. 2020, c. 5, s. 3</a>.</p>')}
<div class="regrow"><div class="regcol-e"><p class="centred1">FEES</p></div></div>
{row("2 to 4", "[Repealed]")}
{row("5", "The fee is $5.", "Fees")}
{row("6", "Each bicycle must have a lock.", "Locks")}
</div></body></html>"""
MB_OLD = """<html><body><div class="content archive" id="content">This version was current from <font>January 1, 2014</font> to <font>May 31, 2020</font>.
<p class="partheading">PART&nbsp;1<a name="P1"></a><p class="secheading">Bells<a name="1"></a>
<p><a href="b70(2020-05-31)f.php#1">1(1)</a></p><p class="up1tab"> A bicycle must have a bell.
<p class="secheading">Tone
<p>1(2) The bell must be loud.
<p class="note"><a href="../2012/c00112e.php#2">S.M. 2012, c. 1, s. 2.</a>
<p class="secheading">Speed<a name="2"></a><p><a href="b70(2020-05-31)f.php#2">2</a></p><p class="up1tab"> Ride slowly.
<p class="secheading">Fees<a name="5"></a><p><a href="b70(2020-05-31)f.php#5">5</a></p><p class="up1tab"> The fee is&nbsp;$5.
</div></body></html>"""
MB_AMENDING = f"""{MB_HEAD}{row("3", "Subsection 1(1) is replaced with the following:", "Transitional")}{row("4", "The old subsection 1(1) applies to a bicycle hired before June 1, 2020.", "Transitional")}{row("5", "A judge may allow it.", "Application for leave")}</div></body></html>"""


class Manitoba(ProvinceCase):
    act, article, place = "ca-mb/b70", "1", "ca-mb"
    laws = "https://web2.gov.mb.ca/laws/statutes/"

    def setUp(self) -> None:
        super().setUp()
        self.site[self.laws + "ccsm/b70.php?lang=en"] = MB_NOW.encode()
        self.site[self.laws + "archive/b70(2020-05-31)e.php?df=2014-01-01"] = MB_OLD.encode()
        self.site[self.laws + "2020/c00520.php?lang=en"] = MB_AMENDING.encode()

    def test_two_wordings_in_two_layouts(self) -> None:
        record, text = self.compare("2016-05-01", "2021-05-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("choose", "in_force"))
        self.assertIn("### 1 — Section 1: Bells [text of the act since 20140101]\n(1) A bicycle must have a bell.\n(2) The bell must be loud.\n", text)
        self.assertIn("[text of the act since 20200601]\n(1) A bicycle must have a bell and a cover.\n(2) The bell must be loud.\n", text)
        self.assertIn("does not show a change that was made later for the past", text)
        rules = text.partition("## Transitional and application rules")[2]
        self.assertIn("applies to a bicycle hired before June 1, 2020", rules)
        self.assertNotIn("is replaced with", rules)
        self.assertNotIn("A judge may", rules)
        rule = 'The rule: "The old subsection 1(1) applies to a bicycle hired before June 1, 2020" [rule](FILE#rule).'
        for quote, day, result in (("A bicycle must have a bell and a cover", "day2", "passed"), ("A bicycle must have a bell and a cover", "day1", "blocked"), ("A bicycle must have a bell and a roof", "day2", "blocked")):
            self.assertIn(result, self.verdict(record, f'"{quote}" [s. 1](FILE#{day}). {rule}', "2016-05-01", "2021-05-01"), (quote, day))

    def test_the_two_layouts_say_the_same(self) -> None:
        self.assertEqual(self.compare("2016-05-01", article="5")[0]["decision"], "same")

    def test_the_state_on_a_day(self) -> None:
        for article, day, state in (("2", "20160501", "in_force"), ("3", "20210501", "not_in_force"), ("6", "20160501", "not_yet_in_force"), ("1", "20090101", "not_yet_in_force")):
            self.assertEqual(self.run_law("text", self.act, "--article", article, "--as-of", day)[0]["act_status"], state, (article, day))

    def test_a_section_that_is_not_yet_proclaimed(self) -> None:
        """The site prints its number, and in the place of its words a remark."""
        for said, state in (("Not yet proclaimed.", "not_yet_in_force"), ("[not proclaimed, but repealed by S.M. 2020, c. 5, s. 7]", "not_yet_in_force"), ("The bell of a bicycle not yet proclaimed safe must be loud.", "in_force")):
            old = f'<p><a href="b70(2020-05-31)f.php#6">6</a></p><p class="up1tab"> {said}\n</div>'
            self.site[self.laws + "archive/b70(2020-05-31)e.php?df=2014-01-01"] = MB_OLD.replace("</div>", old).encode()
            record, text = self.run_law("text", self.act, "--article", "6", "--as-of", "20160501")
            self.assertEqual((record["act_status"], said in text.partition("\n---\n")[2]), (state, state == "in_force"), said)

    def test_a_day_before_the_oldest_text_is_not_proven(self) -> None:
        self.assertIn("begins on 2014-01-01", self.compare("2012-05-01")[1])
        self.assertEqual(self.compare("2012-05-01")[0]["decision"], "incomplete")

    def test_failures_are_told_apart(self) -> None:
        def code(*args: str) -> object:
            with self.assertRaises(SystemExit) as stopped:
                self.run_law(*args)
            return stopped.exception.code

        self.assertEqual(code("text", self.act, "--article", "99"), EXIT_NOT_FOUND)
        self.assertEqual(code("text", "ca-mb/z999", "--article", "1"), EXIT_NOT_FOUND)
        self.site[self.laws + "archive/b70(2020-05-31)e.php?df=2014-01-01"] = MB_OLD.replace("January 1, 2014", "January 9, 2014").encode()
        self.assertEqual(code("text", self.act, "--article", "1", "--as-of", "20160101"), EXIT_UPSTREAM)
        self.site[self.laws + "ccsm/b70.php?lang=en"] = MB_NOW.replace("c. B70", "c. B71").encode()
        self.assertEqual(code("text", self.act, "--article", "1"), EXIT_UPSTREAM)

    def test_search(self) -> None:
        self.site[self.laws + "index_ccsm.php"] = b'<html><body><a href="ccsm/b70.php?lang=en">The Bicycle Hire Act</a><a href="ccsm/b70-5.php?lang=en">The Bicycle Act</a></body></html>'
        self.assertEqual([r["id"] for r in self.search("bicycle hire")], ["ca-mb/b70"])


class Numbers(unittest.TestCase):
    def test_a_range_of_sections(self) -> None:
        for key, label, inside in (("20", "19 and 20", True), ("108", "105-116", True), ("4.5", "4.4 to 4.9", True), ("117", "105-116", False), ("19.5", "19.1 to 19.22", None), ("4.41", "4.4 to 4.9", None)):
            self.assertIs(covers(key, label), inside, (key, label))

    def test_days(self) -> None:
        for words, day in (("1 Jan 2004 (BC Reg 477/03)", "20040101"), ("30 Sept. 2026", "20260930"), ("March 18, 2013", "20130318"), ("2024-04-08", "20240408"), ("November 29, 20021", ""), ("February 30, 2020", "")):
            self.assertEqual(day_of(words), day)

    def test_addresses(self) -> None:
        for address, law, provision in (
            ("https://www.ontario.ca/laws/statute/06r17", "ca-on/06r17", ""),
            ("https://www.bclaws.gov.bc.ca/civix/document/id/complete/statreg/02078_01#section49", "ca-bc/02078", "49"),
            ("https://web2.gov.mb.ca/laws/statutes/ccsm/r119.php?lang=en#29.1", "ca-mb/r119", "29.1"),
            ("CA-MB/R119", "ca-mb/r119", ""),
        ):
            named = recognise(address)
            self.assertEqual((named.id, named.provision.lstrip("#")), (law, provision))


if __name__ == "__main__":
    unittest.main()
