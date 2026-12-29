"""Regulations of US states, on small invented rules in the form of the source: what a day proves, and what stops a wrong answer."""
from __future__ import annotations

import re
import unittest
from unittest import mock

from fazan import us_regs_ia, us_states
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from fazan.us_states import Reader, _reader
from fazan.us_states_table import REGULATIONS, STATES
from tests.country import TODAY
from tests.test_us_states import StateCase

SITE = "https://www.legis.iowa.gov"
RULES = f"{SITE}/law/administrativeRules"
OATS = "A stable shall give a horse oats once a day and hay at night."
MORE = "A stable shall give a horse oats twice a day and hay at night."


def printed(day: str) -> str:
    """20260527 as the history prints it, 5/27/26."""
    return f"{int(day[4:6])}/{int(day[6:])}/{day[2:4]}"


def filing(arc: str, iab: str, starts: str, more: str = "") -> str:
    return f"ARC {arc}, IAB {printed(iab)}, effective {printed(starts)}{more}"


class Numbers(unittest.TestCase):
    def test_a_rule_is_never_taken_for_a_section_of_the_statutes(self) -> None:
        for said, act, section in (
            ("us-ia/iac-99/4.2", "us-ia/iac-99", "/4.2"), ("us-ia/IAC-99", "us-ia/iac-99", ""), ("Iowa Admin. Code r. 99-4.2", "us-ia/iac-99", "/4.2"), ("Iowa Admin. Code r. 99—4.2(421,17A)", "us-ia/iac-99", "/4.2"),
            ("Iowa Administrative Code rule 99—4.2", "us-ia/iac-99", "/4.2"), ("us-ia/92.7", "us-ia/92", "/92.7"), ("Iowa Code § 92.7", "us-ia/92", "/92.7"),
        ):
            with self.subTest(said):
                found = recognise(said)
                self.assertEqual((found.id, found.provision, found.jurisdiction), (act, section, "us-ia"))
        self.assertIsNone(recognise("99 IAC 4.2"))  # Indiana cites its own code so

    def test_each_code_of_regulations_has_a_reader(self) -> None:
        for code, row in REGULATIONS.items():
            self.assertTrue(row.prefix and code in STATES)
            regulations, statutes = _reader(row), _reader(STATES[code])
            self.assertTrue(issubclass(regulations, Reader) and issubclass(statutes, Reader))
            self.assertEqual((regulations.__module__, statutes.__module__), (f"fazan.us_regs_{code[3:]}", f"fazan.us_states_{code[3:]}"))
            self.assertEqual((row.name, row.credit, row.hosts), (STATES[code].name, STATES[code].credit, STATES[code].hosts))
            self.assertEqual(recognise(f"{row.example}/{row.article}").id, row.example)

    def test_what_a_short_title_says_is_rescinded(self) -> None:
        for subject, there in (
            ("Stables, rescind ch 4", True), ("Stables, rescind chs 2 to 5; adopt ch 9", True), ("Stables, rescind chs 1, 4", True), ("Stables, amend ch 2; rescind 4.2", True), ("Stables, rescind 4.1 to 4.3", True),
            ("Stables, adopt ch 4", False), ("Stables, rescind ch 3; adopt ch 4", False), ("Stables, rescind 4.2(1)", False), ("Stables, rescind ch 4 div II", False), ("Stables, rescind 4.21", False), ("Stables, rescind chs 40 to 45", False),
        ):
            self.assertEqual(us_regs_ia.rescinds(subject, "4.2"), there, subject)


class Iowa(StateCase):
    state = "us-ia"
    act = "us-ia/iac-99"
    article = "4.2"

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch("fazan._law.pdftotext", lambda source, *options, body: (body.decode(), ""))
        patch.start()
        self.addCleanup(patch.stop)
        self.editions: dict[str, str | None] = {}  # the day of printing -> its title, None from the day on which it drops out
        self.rows: list[str] = []
        self.filings()
        self.site[f"{RULES}/emergencyDocs"] = b"<h1>Emergency Rulemaking Documents</h1><table></table>"

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        """The site gives the list of any day: that of the last edition before it."""
        if (asked := re.fullmatch(rf"{re.escape(RULES)}/rules\?agency=99&chapter=4&pubDate=(\d\d)-(\d\d)-(\d{{4}})", url)) and url not in self.site:
            day = asked[3] + asked[1] + asked[2]
            last = max((d for d in self.editions if d <= day), default="")
            row = f'<tr><td>99.4.2 {self.editions[last]}.</td><td><a href="/docs/iac/rule/{last[4:6]}-{last[6:]}-{last[:4]}.99.4.2.pdf">PDF</a></td></tr>' if last and self.editions[last] else ""
            self.asked.append(url)
            return 200, f'<h2>Iowa Administrative Code - {asked[1]}/{asked[2]}/{asked[3]}</h2><table id="iacList"><tr><td>99.4.1 Straw.</td></tr><tr><td>99.4.21 Mangers.</td></tr>{row}</table>'.encode(), {"x-retrieved-at": "2026-12-25T00:00:00Z"}, url
        return super().get(url, **how)

    def rule(self, day: str, words: str, *history: str, title: str = "Oats for horses") -> None:
        self.editions[day] = title
        page = f"IAC                         Ch 4, p.1\n\n\n99—4.2(70A,71) {title}. {words[:24].rpartition(" ")[0]}\n{words[len(words[:24].rpartition(" ")[0]) + 1:]}\n    4.2(1) Oats are dry.\nCh 4, p.2             Stables[99]            IAC {printed(day)}\n\n    a. Dust is no oats.\n" + (f"[{'; '.join(history)}]\n" if history else "")
        self.site[f"{SITE}/docs/iac/rule/{day[4:6]}-{day[6:]}-{day[:4]}.99.4.2.pdf"] = page.encode()

    def filings(self, *rows: tuple[str, str, str, str, str, str]) -> None:
        """(document, day of printing, first day, how it was filed, short title, action)"""
        us = lambda d: f"{d[4:6]}/{d[6:]}/{d[:4]}"  # noqa: E731
        made = "".join(f"<tr><td>Stables[99]</td><td>{subject}</td>{'<td></td>' * 6}<td>{how} <a>ARC {arc}</a>, IAB <a>{us(iab)}</a></td><td></td><td>{us(starts)}</td><td>{action}</td></tr>" for arc, iab, starts, how, subject, action in rows)
        self.site[f"{RULES}/tracker?action=refresh&an=99&layout=false"] = f'<table class="ruleMakings standard"><tr><th>Agency</th></tr>{made}</table>'.encode()

    def arc(self, arc: str, *said: str) -> None:
        told = "\n".join(f"  {s}" for s in said)
        self.site[f"{SITE}/docs/aco/arc/{arc}.pdf"] = f"                 ARC {arc}\n             STABLES[99]\n  The Stables hereby amend Chapter 4.\n{told}\n   Item 1. Amend rule 99—4.2(70A) as follows:\n  This chapter applies to horses.\n".encode()

    def changed(self) -> None:
        """Printed on 27 May 2026, in effect from 1 July."""
        first, second = filing("1111C", "20240110", "20240214"), filing("2222D", "20260527", "20260701")
        self.rule("20240110", OATS, first)
        self.rule("20260527", MORE, first, second)
        self.filings(("1111C", "20240110", "20240214", "Adopted and Filed", "Oats, amend 4.2", ""), ("2222D", "20260527", "20260701", "Adopted and Filed", "Oats, amend 4.2", ""))
        self.arc("1111C", "This rulemaking will become effective on February 14, 2024.")
        self.arc("2222D", "This rulemaking will become effective on July 1, 2026, and applies to horses bought on or after that day.")

    def status(self, day: str) -> str:
        return self.compare(day)[0]["act_status"]["day1"]

    def test_an_edition_shows_words_that_do_not_hold_yet(self) -> None:
        """The false pass of this source: from 27 May to 30 June the code prints the words of July."""
        self.changed()
        days = ("2026-06-15", "2026-07-01")
        record, text = self.compare(*days)
        self.assertEqual((record["decision"], record["id"], record["article"], self.gaps(record)), ("choose", self.act, "rule 99—4.2", ""))
        self.assertIn(f"## In force on 20260615 (day1)\n\n### 4.2 — rule 99—4.2: Oats for horses [in force since 20240214]\n{OATS}\n4.2(1) Oats are dry.\na. Dust is no oats.\n\n> [Iowa note, not law] [ARC 1111C", text)
        self.assertIn(f"### 4.2 — rule 99—4.2: Oats for horses [in force since 20260701]\n{MORE}\n", text)
        self.assertIn("applies to horses bought on or after that day", text)
        self.assertNotIn("This chapter applies to horses", text)  # what a filing prints of the rules is no rule on its start
        rest = f'"This rulemaking will become effective on July 1, 2026, and applies to horses bought on or after that day." [ARC 2222D]({self.file(record)}#rule). {self.told(record)}'
        said = lambda words, at: self.check(f'"{words}" [rule 99—4.2]({self.file(record)}#{at}). {rest}', *days)  # noqa: E731
        self.assertTrue(said(OATS, "day1").startswith("passed"), said(OATS, "day1"))
        self.assertTrue(said(MORE, "day2").startswith("passed"), said(MORE, "day2"))
        self.assertTrue(said(MORE, "day1").startswith("blocked"))
        self.assertTrue(said(OATS.replace("once", "thrice"), "day1").startswith("blocked"))

    def test_text_of_a_day_can_be_quoted_and_the_number_be_written_as_people_do(self) -> None:
        self.changed()
        for said in (("us-ia/iac-99", "--article", "4.2"), ("us-ia/iac-99", "--article", "rule 99—4.2(70A,71)"), ("us-ia/iac-99", "--article", "4.2(1)"), ("Iowa Admin. Code r. 99-4.2",)):
            record, text = self.run_law("text", *said, "--as-of", "20260615")
            self.assertIn(OATS, text)
            self.assertEqual((record["act_status"], record["unmerged_changes"], record["article"]), ("in_force", [], "rule 99—4.2"))
        compared, _ = self.compare("2026-06-15")
        rest = f'"This rulemaking will become effective on July 1, 2026, and applies to horses bought on or after that day." [ARC 2222D]({self.file(compared)}#rule). {self.told(compared)}'
        said = lambda words: self.check(f'"{words}" [rule 99—4.2]({self.file(record)}#day1). {rest}', "2026-06-15")  # noqa: E731
        self.assertEqual(said(OATS), "passed ")
        self.assertIn("blocked", said(MORE))
        self.assertIn("4.2", self.refused(EXIT_USAGE, "text", "us-ia/iac-99", "--article", "4"))

    def test_an_emergency_rule_holds_before_it_is_printed(self) -> None:
        first, second = filing("1111C", "20240110", "20240214"), filing("2222D", "20260527", "20260505")
        self.rule("20240110", OATS, first)
        self.rule("20260527", MORE, first, second)
        self.filings(("2222D", "20260527", "20260505", "Adopted and Filed Emergency", "Oats, amend 4.2", ""))
        record, text = self.compare("2026-05-04", "2026-05-10")
        self.assertIn(f"(day1)\n\n### 4.2 — rule 99—4.2: Oats for horses [in force since 20240214]\n{OATS}", text)
        self.assertIn(f"(day2)\n## In force on {TODAY} (today)\n\n### 4.2 — rule 99—4.2: Oats for horses [in force since 20260505]\n{MORE}", text)
        self.assertIn("was an emergency rule, in effect from 2026-05-05", self.gaps(record))

    def test_an_emergency_rule_whose_words_came_mixed_with_a_later_change(self) -> None:
        first, late, quick = filing("1111C", "20240110", "20240214"), filing("2222D", "20260527", "20260901"), filing("3333D", "20260610", "20260601")
        self.rule("20240110", OATS, first)
        self.rule("20260527", MORE, first, late)
        self.rule("20260610", MORE.replace("hay", "straw"), first, late, quick)
        record, text = self.compare("2026-06-05")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("ARC 3333D, in effect from 2026-06-01", self.gaps(record))
        self.assertNotIn(OATS, text)

    def test_an_emergency_filing_that_is_not_printed_yet(self) -> None:
        self.changed()
        row = '<tr><td>ARC 4444D</td><td>Stables[{}]</td><td>Oats</td><td></td><td>12/20/2026</td><td>01/06/2027</td></tr>'
        listed = lambda agency: f"<h1>Emergency Rulemaking Documents</h1><table>{row.format(agency)}</table>".encode()  # noqa: E731
        self.site[f"{RULES}/emergencyDocs"] = listed(99)
        self.arc("4444D", "This rulemaking became effective on December 20, 2026.")
        self.assertEqual(self.status("2026-12-01"), "in_force")
        self.assertEqual(self.status("2026-12-21"), "unknown")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ia/iac-99/4.2")
        self.site[f"{RULES}/emergencyDocs"] = listed(98)
        self.assertEqual(self.status("2026-12-21"), "in_force")
        self.site[f"{RULES}/emergencyDocs"] = b"<h1>Sorry</h1>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ia/iac-99/4.2")

    def test_a_delay_stops_the_words(self) -> None:
        self.changed()
        for action in ("Session delay", "Delay Delay lifted", "Objection"):
            self.filings(("2222D", "20260527", "20260701", "Adopted and Filed", "Oats, amend 4.2", action))
            record, text = self.compare("2026-07-05")
            self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
            self.assertIn(action, self.gaps(record))
            self.assertNotIn(MORE, text)
        self.filings()
        self.rule("20260527", MORE, filing("2222D", "20260527", "20260701", "; see Delay note at end of chapter"))
        self.assertEqual(self.status("2026-07-05"), "unknown")

    def test_two_first_days_of_one_filing(self) -> None:
        self.changed()
        self.filings(("2222D", "20260527", "20260801", "Adopted and Filed", "Oats, amend 4.2", ""))
        self.assertIn("the list of filings 2026-08-01", self.gaps(self.compare("2026-07-05")[0]))

    def test_a_note_in_the_history_that_is_not_understood(self) -> None:
        self.rule("20260110", OATS, filing("1111C", "20260110", "20260214"), "ARC 9999C nullified (See nullification note at end of chapter)")
        self.assertIn("9999C nullified", self.gaps(self.compare("2026-07-05")[0]))
        self.assertEqual(self.status("2026-07-05"), "unknown")

    def test_words_changed_by_the_editors_have_no_first_day(self) -> None:
        self.rule("20240110", OATS, filing("1111C", "20240110", "20240214"))
        self.rule("20250319", MORE, filing("1111C", "20240110", "20240214"), "Editorial change: IAC Supplement 3/19/25")
        _, text = self.compare("2025-03-01", "2025-04-01")
        self.assertIn(f"[in force since 20240214]\n{OATS}", text)
        self.assertIn(f"[text of the act on 20250401]\n{MORE}", text)

    def test_a_part_that_starts_later_is_told(self) -> None:
        self.rule("20240110", f"{OATS} Beginning January 1, 2028, the oats shall be rolled.", filing("1111C", "20240110", "20240214"))
        self.assertIn("names a later day for its start", self.gaps(self.compare("2026-07-05")[0]))

    def test_a_picture_is_told(self) -> None:
        self.rule("20240110", OATS, filing("1111C", "20240110", "20240214"))
        self.assertNotIn("picture", self.gaps(self.compare("2026-07-05")[0]))
        self.site[f"{SITE}/docs/iac/rule/01-10-2024.99.4.2.pdf"] += b"<</Type/XObject/Subtype/Image>>"
        self.assertIn("has a picture", self.gaps(self.compare("2026-07-05")[0]))

    def test_a_rule_taken_out_holds_to_the_day_that_its_filing_gives(self) -> None:
        self.rule("20240110", OATS, filing("1111C", "20240110", "20240214"))
        self.editions["20250219"] = None
        self.filings(("2222D", "20250219", "20250326", "Adopted and Filed", "Oats, rescind ch 4", ""))
        record, text = self.compare("2025-02-01", "2025-03-20", "2025-03-26", "2026-08-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "in_force", "day3": "not_in_force", "day4": "not_in_force", "today": "not_in_force"})
        self.assertIn("rescinded from 20250326 by ARC 2222D", text)

    def test_a_rule_that_drops_out_without_a_filing_leaves_the_days_open(self) -> None:
        """An act of the legislature ended chapters on 1 July, and the edition of 24 June still had them on 7 July."""
        self.rule("20240110", OATS, filing("1111C", "20240110", "20240214"))
        self.editions["20250708"] = None
        self.filings(("2222D", "20250708", "20250901", "Adopted and Filed", "Straw, rescind ch 9", ""))
        record, text = self.compare("2025-03-01", "2025-07-03", "2025-08-01", "2026-08-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "unknown", "day3": "unknown", "day4": "not_in_force", "today": "not_in_force"})

    def test_a_chapter_written_anew_hides_what_held_in_between(self) -> None:
        self.rule("20240110", OATS, filing("1111C", "20240110", "20240214"))
        self.rule("20250219", MORE, filing("2222D", "20250219", "20250326"))
        new = ("2222D", "20250219", "20250326", "Adopted and Filed", "Oats, rescind ch 4, adopt ch 4", "")
        self.filings(new)
        record, text = self.compare("2025-02-01", "2025-03-01", "2025-04-01")
        self.assertIn(f"## In force on 20250201 (day1)\n## In force on 20250301 (day2)\n\n### 4.2 — rule 99—4.2: Oats for horses [in force since 20240214]\n{OATS}", text)
        self.assertIn(f"[in force since 20250326]\n{MORE}", text)
        self.filings(new, ("3333D", "20250205", "20250120", "Adopted and Filed Emergency", "Oats", ""))
        self.assertEqual(self.status("2025-02-01"), "unknown")

    def test_before_the_rule_and_a_number_it_had_before(self) -> None:
        self.rule("20250219", OATS, filing("2222D", "20250219", "20250326"))
        record, text = self.compare("2023-05-01", "2025-03-01", "2025-04-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "not_yet_in_force", "day3": "in_force", "today": "in_force"})
        self.assertNotIn(OATS, text.partition("(day3)")[0])
        self.rule("20250219", OATS, filing("1111C", "20120208", "20120314"), "Editorial change: IAC Supplement 2/19/25")
        self.assertIn("under another number", self.gaps(self.compare("2023-05-01")[0]))

    def test_words_older_than_the_histories_go_by_that_of_their_chapter(self) -> None:
        self.rule("20040804", OATS)
        chapter = f"{SITE}/docs/iac/chapter/08-04-2004.99.4.pdf"
        self.assertEqual(self.status("2008-08-01"), "unknown")
        self.site[chapter] = b"[Filed 7/16/04, Notice 6/9/04\xe2\x80\x94published 8/4/04, effective 9/8/04]"
        self.assertIn(f"[text of the act on 20080801]\n{OATS}", self.compare("2008-08-01")[1])
        self.site[chapter] = b"[Filed 7/16/04, Notice 6/9/04\xe2\x80\x94published 8/4/04, effective 1/1/09]"
        self.assertEqual(self.status("2008-08-01"), "unknown")
        self.assertIn("the editions read here begin on 2008-07-02", self.gaps(self.compare("2008-07-01")[0]))

    def test_never_there(self) -> None:
        self.changed()
        self.editions.clear()
        self.assertIn("no rule 99—4.2", self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-ia/iac-99/4.2") + self.refused(EXIT_NOT_FOUND, "text", "us-ia/iac-99/4.2"))

    def test_a_broken_answer_is_never_taken_for_no_rule(self) -> None:
        self.changed()
        file, tracker = f"{SITE}/docs/iac/rule/05-27-2026.99.4.2.pdf", f"{RULES}/tracker?action=refresh&an=99&layout=false"
        for address, body in ((f"{RULES}/rules?agency=99&chapter=4&pubDate=08-01-2026", b"<h2>Iowa Administrative Code - 07/22/2026</h2>"), (tracker, b"<h1>Sorry</h1>"), (file, b"99\xe2\x80\x944.21(70A) Mangers. Wood."), (file, b"")):
            with self.subTest(address), mock.patch.dict(self.site, {address: body}):
                self.stops(EXIT_UPSTREAM, self.compare, "2026-08-01")

    def test_the_bot_check_of_the_firewall_ends_the_run(self) -> None:
        self.assertIn("bot check", us_regs_ia.asks(b"<script>eval('fwb_dat')</script>", {}))
        self.assertIsNone(us_regs_ia.asks(b"<h2>Iowa Administrative Code</h2>", {}))
        with mock.patch.object(us_states, "cached_get", side_effect=RuntimeError) as asked, self.assertRaises(RuntimeError):
            us_regs_ia.fetch(REGULATIONS["us-ia"], RULES)
        self.assertIs(asked.call_args.kwargs["check"], us_regs_ia.asks)

    def test_search_gives_statutes_and_rules(self) -> None:
        site = f"{SITE}/publications/search?"
        code = f"{site}facet.pivot=l1,l2&fq=-status:Reserved&fq=current:%22true%22&tab=true&tc=true&fq=l1:%22law:1code%7CCode+of+Iowa%22&q=oats"
        rules = f"{site}fq=-status:Reserved&fq=current:%22true%22&tab=true&tc=true&fq=l1:%22law:ac%7CIowa+Administrative+Code%22&q=oats"
        of_code = "".join(f'<div class="result-document" data-name="70A.{n}"><div class="result-title"><a>Section 70A.{n}</a> Oats.</div></div>' for n in range(1, 30))
        of_rules = '<div class="result-document" data-name="99.4.2"><div class="context">Give <em>oats</em> to a horse</div><div class="path"><a class="treeFacet">STABLES</a><a class="treeFacet">CHAPTER 4 OATS</a></div></div>'
        for address, hits in ((code, of_code), (rules, of_rules)):
            self.site[address] = f'<div id="searchResultsPane">{hits}</div>'.encode()
        found = self.search("oats", "--limit", "10")
        self.assertEqual((len(found), found[-1]["id"], found[-1]["title"]), (10, "us-ia/iac-99/4.2", "Iowa Admin. Code r. 99—4.2: Give oats to a horse (CHAPTER 4 OATS)"))
        self.site[rules] = b"<h1>Sorry</h1>"
        self.assertEqual([r["id"] for r in self.search("oats", "--limit", "2")], ["us-ia/70A.1", "us-ia/70A.2"], "what the statutes gave still helps")
        self.site[code] = b'<div id="searchResultsPane"><p>0 results</p></div>'
        self.assertIn("Iowa Administrative Code gave no usable answer", self.refused(EXIT_UPSTREAM, "search", "oats"))  # never "not found"


if __name__ == "__main__":
    unittest.main()
