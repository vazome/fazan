"""US federal statutes, on small invented sections: which edition of the US Code shows a day, and what stops a wrong answer."""
from __future__ import annotations

import json
import re
import unittest
from unittest import mock

from fazan import us, usc
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan.act import recognise
from fazan.applicable import gap_id
from fazan.passages import RULES
from tests.country import CountryCase

OLD = "A ferry shall carry one life jacket for every forty passengers."
NEW = "A ferry shall carry one life jacket for every twenty passengers."
FIRST_LAW = "Pub. L. 90-10, § 7, June 3, 1968, 82 Stat. 100"
CHANGE = "Pub. L. 116-200, title II, § 21, Mar. 2, 2020, 134 Stat. 500"
STARTS = "The amendment made by section 21 [amending this section] shall apply to ferries built after June 1, 2020."
THROUGH = "Text contains those laws in effect through Public Law 119-162 (December 17, 2026), except for Public Law 119-155."
SITE = "https://uscode.house.gov/"


def notes(*held: tuple[str, str, str]) -> list[tuple[str, str, str]]:
    """(heading, what the editors say, the words of a law they quote)"""
    return list(held)


EFFECTIVE = ("Effective Date of 2020 Amendment", "Pub. L. 116-200, title II, § 22, Mar. 2, 2020, 134 Stat. 501, provided that:", STARTS)


def today(words: str | None, credit: str = "", held: list[tuple[str, str, str]] | None = None, head: str = "§77. Life jackets", coming: str = "", through: str = THROUGH, footnotes: str = "") -> bytes:
    """A section as uscode.house.gov prints it."""
    body = f'<p class="statutory-body" id="a">(a)&nbsp;<em class="level-heading"> Jackets</em></p><p class="statutory-body">{words}</p>' if words else ""
    after = f'<div class="note-block" id="prospectiveAmendment-note"><h4 class="note-head">Amendment of Section</h4><p class="statutory-body-1em prospective-amendment-body">{coming}</p></div>' * bool(coming)
    for title, lead, quoted in held or []:
        after += f'<div class="note-block"><h4 class="note-head">{title}</h4><p class="note-body">{lead}</p>' + f'<p class="statutory-body">“{quoted}”</p>' * bool(quoted) + "</div>"
    return (
        '<html><body><div id="content"><div id="content-width"><nav class="section-nav"><a href="../">Title 46</a> / <a href="../chapter7.html">Chapter 7</a></nav>'
        f'<span class="lawsInEffect">{through}</span><h3 class="section-head">{head}</h3><div class="statutory-body-container">{body}</div>'
        + f'<p class="source-credit" id="sourcecredit">({credit}.)</p>' * bool(credit) + footnotes + after + "</div></div></body></html>"
    ).encode()


def edition(words: str | None, credit: str = "", held: list[tuple[str, str, str]] | None = None, head: str = "&sect;77. Life jackets", coming: str = "", through: str = "", number: str = "77") -> bytes:
    """The same as GovInfo prints it in a yearly edition: other dashes and quotation marks, and comments for the parts."""
    dashed = lambda t: re.sub(r"(?<=\d)-(?=\d)", "&ndash;", t)  # noqa: E731
    after = f'<!-- field-start:futureamendment-note --><h4 class="futureamend-note-head">Amendment of Section</h4><p class="futureamend-note-body">{dashed(coming)}</p><!-- field-end:futureamendment-note -->' * bool(coming)
    for title, lead, quoted in held or []:
        after += f'<h4 class="note-head">{title}</h4><p class="note-body">{dashed(lead)}</p>' + f'<p class="note-body">&quot;{quoted}&quot;</p>' * bool(quoted)
    statute = f'<!-- field-start:statute --><h4 class="subsection-head">(a) Jackets</h4><p class="statutory-body">{words}</p><!-- field-end:statute -->' if words else ""
    return (
        f"<html><body><!-- documentid:46_{number}  usckey:1 currentthrough:{through} documentPDFPage:7 --><h3 class=\"section-head\">{head}</h3>{statute}"
        + f'<!-- field-start:sourcecredit --><p class="source-credit">({dashed(credit)}.)</p><!-- field-end:sourcecredit -->' * bool(credit) + f"<!-- field-start:notes -->{after}<!-- field-end:notes --></body></html>"
    ).encode()


class Usc(CountryCase):
    module = us
    act = "us/usc/46"
    article = "77"

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.object(usc, "cached_get", self.get)
        patch.start()
        self.addCleanup(patch.stop)
        both = f"{FIRST_LAW}; {CHANGE}"
        self.now: bytes | None = today(NEW, both, notes(EFFECTIVE))
        self.editions: dict[int, bytes] = {year: edition(OLD, FIRST_LAW, through=f"{year + 1}0110") for year in range(2015, 2020)}
        self.editions |= {year: edition(NEW, both, notes(EFFECTIVE), through=f"{year + 1}0110") for year in range(2020, 2025)}
        self.rows = "46    9            nt new           119-163  3                        9\n"
        self.groups: list[dict[str, object]] = [{"title": 46, "section": "77", "aliases": []}, {"title": 46, "section": "80", "aliases": ["86"]}]
        self.names = "<p class='popular-name'>Harbour Act</p><p class='x' usckey='33:5'>33 U.S.C. 5</p>"
        self.broken: dict[str, tuple[int, bytes]] = {}

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        self.asked.append(url)
        address, status, body = url, 404, b"<h1>Page Not Found</h1>"
        if url == f"{SITE}us/usc/t46/s77/" and self.now:
            status, body = 200, self.now
        elif url in self.site:
            status, body = 200, self.site[url]
        elif found := re.match(r"https://www\.govinfo\.gov/link/uscode/46/([\w-]+)\?year=(\d{4})", url):
            held = self.editions.get(int(found[2])) if found[1] == "77" else None
            status, body = (200, held) if held else (400, b"No Results Found for Search Criteria")
            address = f"https://www.govinfo.gov/content/pkg/USCODE-{found[2]}-title46/html/USCODE-{found[2]}-title46-sec{found[1]}.htm"
        elif url.endswith("classification/tables.html"):
            status, body = 200, b'<td><p>2026<br/>Public Law 119-70 and Public Laws 119-74 through 119-164</p> Sorted <a href="tbl119cd_2nd.html">x</a></td><td><p>2025<br/>Public Laws 119-1 through 119-69</p> Sorted <a href="tbl119cd_1st.html">x</a></td>'
        elif url.endswith("tbl119cd_2nd.html"):
            status, body = 200, f"<PRE>{self.rows}</PRE>".encode()
        elif url.endswith("jump-to.json.gz"):
            status, body = 200, json.dumps({"119-162": self.groups}).encode()
        elif url.endswith("popularnames.html"):
            status, body = 200, self.names.encode()
        elif "counts/hierarchy" in url:
            status, body = 200, b'{"children": []}'
        status, body = next((told for part, told in self.broken.items() if part in url), (status, body))
        return status, body, {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, address

    def stops(self, code: int, call: object, *args: str, **how: str) -> None:
        with self.assertRaises(SystemExit) as stop:
            call(*args, **how)  # type: ignore[operator]
        self.assertEqual(stop.exception.code, code)

    def gaps(self, record: dict[str, object]) -> str:
        """The open points besides the two that stand in every comparison made some days after the last update of the site."""
        self.assertIn(usc.COURTS, record["gaps"])
        self.assertTrue(any("laws signed after 2026-12-17" in g for g in record["gaps"]))
        return " ".join(g for g in record["gaps"] if g != usc.COURTS and "laws signed after" not in g)

    def told(self, record: dict[str, object]) -> str:
        return " ".join(f"This was not looked into [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])

    # -- the wording on each date

    def test_two_wordings_and_the_rule_between_them(self) -> None:
        record, text = self.compare("2019-05-01", "2022-05-01")
        self.assertEqual((record["decision"], record["article"], record["id"], record["jurisdiction"], record["official"]), ("choose", "§ 77", "us/usc/46", "us", True))
        self.assertEqual(self.gaps(record), "")
        for words in (OLD, NEW, "### 77 — § 77: Life jackets [in force since 19680603]", "### 77 — § 77: Life jackets [in force since 20200602]"):
            self.assertIn(words, text)
        self.assertIn(f"\n{STARTS}\n", text.partition(RULES)[2])
        self.assertIn("> [US Code note, not law] Effective Date of 2020 Amendment: Pub. L. 116-200", text)

    def test_an_answer_needs_the_words_of_its_day_the_rule_and_the_open_points(self) -> None:
        days = ("2019-05-01", "2022-05-01")
        record, _ = self.compare(*days)
        file = self.file(record)
        rest = f'"{STARTS}" [rule]({file}#rule). {self.told(record)}'
        self.assertEqual(self.check(f'It said "{OLD}" [§ 77]({file}#day1). {rest}', *days), "passed ")
        self.assertIn("not of 20220501", self.check(f'It said "{OLD}" [§ 77]({file}#day2). {rest}', *days))
        self.assertIn("not found word for word", self.check(f'It said "{OLD.replace("forty", "fifty")}" [§ 77]({file}#day1). {rest}', *days))
        self.assertIn("court rulings are not shown", self.check(f'It said "{OLD}" [§ 77]({file}#day1). "{STARTS}" [rule]({file}#rule).', *days))
        note = "Pub. L. 116-200, title II, § 22, Mar. 2, 2020, 134 Stat. 501, provided that"
        self.assertIn("blocked", self.check(f'It said "{OLD}" [§ 77]({file}#day1). "{note}" [rule]({file}#rule). {self.told(record)}', *days), "the words of the editors are no rule")

    def test_the_two_sites_print_the_same_words_differently(self) -> None:
        self.now = today("The “master’s” duty—", FIRST_LAW)
        self.editions = {2022: edition("The &quot;master's&quot; duty&mdash;", FIRST_LAW, through="20230110")}
        self.assertEqual(self.compare("2022-05-01")[0]["decision"], "same")

    def test_a_change_after_the_day_sends_back_to_the_edition_before(self) -> None:
        """The edition of 2020 holds the law of March; a day in January needs the one of 2019."""
        record, text = self.run_law("text", self.act, "--article", "77", "--as-of", "2020-02-01")
        self.assertIn(OLD, text)
        self.assertIn("USCODE-2019", str(record["source_url"]))

    def test_words_printed_before_they_start_are_not_the_words_of_the_day(self) -> None:
        """Enacted on 2 March 2020 and printed in that edition, for ferries built after 1 June."""
        _, text = self.run_law("text", self.act, "--article", "77", "--as-of", "2020-05-01")
        self.assertIn(OLD, text)
        self.assertIn(NEW, self.run_law("text", self.act, "--article", "77", "--as-of", "2020-06-02")[1])

    def test_a_delay_is_counted_from_the_day_of_enactment(self) -> None:
        for said, start in (
            ("shall take effect on the date that is 90 days after the date of enactment of this Act [Mar. 2, 2020].", "20200531"), ("shall take effect one year after Mar. 2, 2020.", "20210302"),
            ("not effective until Oct. 1 of the first fiscal year beginning after Mar. 2, 2020.", "20201001"), ("effective on the first day of the first calendar quarter beginning after the date of enactment of this Act [Mar. 2, 2020].", "20200401"),
            ("shall take effect 6 months after August 31, 2020.", "20210228"), ("effective June 1, 2020.", "20200601"),
        ):
            start_ = usc._start([usc.Entry("Effective Date of 2020 Amendment", said, ())], "20200302")
            self.assertEqual((start_.days[-1], start_.on("20200303"), start_.on("20230101")), (start, "later", "started"), said)

    def test_a_start_that_no_note_dates_is_marked_and_blocks(self) -> None:
        held = notes(("Effective Date of 2020 Amendment", "Amendment by Pub. L. 116-200 effective upon issuance of a rule by the Secretary.", ""))
        self.editions[2021] = edition(NEW, f"{FIRST_LAW}; {CHANGE}", held, through="20220110")
        self.now = today(NEW, f"{FIRST_LAW}; {CHANGE}", held)
        record, text = self.run_law("text", self.act, "--article", "77", "--as-of", "2021-05-01")
        self.assertIn("CHECK: the notes give no certain day for the start of Pub. L. 116-200", text)
        self.assertIn("blocked", self.check(f'It said "{NEW}" [§ 77]({self.file(record)}#day1).', "2021-05-01"))

    def test_a_part_that_starts_later_is_marked(self) -> None:
        held = notes(EFFECTIVE, ("Effective Date of 2020 Amendment", "Amendment by section 30 of Pub. L. 116-200 effective Jan. 1, 2024.", ""))
        self.editions[2021] = edition(NEW, f"{FIRST_LAW}; {CHANGE}", held, through="20220110")
        self.now = today(NEW, f"{FIRST_LAW}; {CHANGE}", held)
        self.assertIn("CHECK: part of these words may start after this date", self.compare("2021-05-01")[1])

    def test_a_law_without_a_note_on_its_start_is_an_open_point(self) -> None:
        self.now = today(NEW, f"{FIRST_LAW}; {CHANGE}")
        self.editions[2021] = edition(NEW, f"{FIRST_LAW}; {CHANGE}", through="20220110")
        self.assertIn("no note in the US Code says when these changes start: Pub. L. 116-200 (2020-03-02)", self.gaps(self.compare("2021-05-01")[0]))

    def test_a_change_that_the_text_only_announces(self) -> None:
        coming = "Pub. L. 119-20, § 5, July 4, 2025, 139 Stat. 9, provided that, effective Jan. 1, 2028, this section is amended by striking “twenty”."
        self.now = today(NEW, f"{FIRST_LAW}; {CHANGE}; Pub. L. 119-20, § 5, July 4, 2025, 139 Stat. 9", notes(EFFECTIVE, ("Effective Date of 2025 Amendment", "Amendment by Pub. L. 119-20 effective Jan. 1, 2028.", "")), coming=coming)
        record, text = self.compare("2022-05-01")
        self.assertIn("a change that starts later or on a condition: Amendment of Section: Pub. L. 119-20", self.gaps(record))
        self.assertIn("### 77 — § 77: Life jackets [in force since 20250704]", text)
        self.assertNotIn("CHECK", text)
        self.now = self.now.replace(b"Jan. 1, 2028", b"Jan. 1, 2026")
        self.assertEqual(self.compare("2022-05-01")[0]["act_status"]["today"], "unknown", "it should show by now what it still announces")

    def test_two_changes_in_one_year_leave_a_day_that_no_edition_shows(self) -> None:
        third = f"{FIRST_LAW}; {CHANGE}; Pub. L. 116-300, § 2, Nov. 5, 2020, 134 Stat. 900"
        self.now = today("A ferry shall carry a raft.", third, notes(EFFECTIVE))
        self.editions[2020] = edition("A ferry shall carry a raft.", third, notes(EFFECTIVE), through="20210110")
        record, _ = self.compare("2020-08-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("it changed more than once around that day, by Pub. L. 116-200 (2020-03-02), Pub. L. 116-300 (2020-11-05)", self.gaps(record))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", self.act, "--article", "77", "--as-of", "2020-08-01")

    def test_a_day_before_the_first_edition_counts_only_when_nothing_changed_since(self) -> None:
        self.editions[1994] = edition(OLD, FIRST_LAW, through="19950104")
        self.assertIn("in force since 19680603", self.compare("1980-05-01")[1])
        self.now = today(NEW, f"{FIRST_LAW}; Pub. L. 101-10, § 2, May 9, 1990, 104 Stat. 9")
        self.editions = {1994: edition(NEW, f"{FIRST_LAW}; Pub. L. 101-10, § 2, May 9, 1990, 104 Stat. 9", through="19950104")}
        record, _ = self.compare("1989-05-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("the editions on GovInfo begin with 1994", self.gaps(record))

    def test_a_section_inserted_later_is_no_older_than_the_law_that_added_it(self) -> None:
        credit = "June 3, 1938, ch. 9, § 7A, as added Pub. L. 116-200, title II, § 21, Mar. 2, 2020, 134 Stat. 500"
        self.now = today(NEW, credit, notes(("Effective Date", "Section effective June 1, 2020, see section 22 of Pub. L. 116-200.", "")))
        self.editions = {2022: edition(NEW, credit, through="20230110")}
        record, text = self.compare("2019-05-01", "2022-05-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "today": "in_force"})
        self.assertIn("NOT YET IN FORCE on this date: Pub. L. 116-200 made it, enacted 20200302", text)

    def test_a_repealed_section(self) -> None:
        self.now = today(None, head="§77. Repealed. Pub. L. 116-200, title II, § 21, Mar. 2, 2020, 134 Stat. 500", held=notes(("Effective Date of Repeal", "Repeal effective June 1, 2020, see section 22 of Pub. L. 116-200.", "")))
        for year in range(2020, 2025):
            self.editions[year] = edition(None, head="&sect;77. Repealed. Pub. L. 116&ndash;200, title II, &sect;21, Mar. 2, 2020, 134 Stat. 500", through=f"{year + 1}0110")
        record, text = self.compare("2019-05-01", "2020-04-01", "2022-05-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "in_force", "day3": "not_in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: repealed by Pub. L. 116-200 from 20200601", text)

    def test_moved_omitted_and_grouped_sections_are_never_not_found(self) -> None:
        self.now = today(None, head="§77. Transferred", held=notes(("Codification", "Section 77 was reclassified as section 9 of Title 33.", "")))
        self.editions = {}
        record, text = self.compare("2022-05-01")
        self.assertEqual(record["act_status"]["today"], "not_in_force")
        self.assertIn("under this number: Transferred", text)
        self.assertIn("reclassified as section 9 of Title 33", text)
        self.site[f"{SITE}us/usc/t46/s80/"] = today(None, head="§§80, 86. Omitted")
        record, _ = self.compare("2022-05-01", article="82a")
        self.assertEqual((record["decision"], record["act_status"]["today"]), ("incomplete", "unknown"))
        self.assertIn("That does not say that it was repealed", self.gaps(record))
        self.stops(EXIT_NOT_FOUND, self.compare, "2022-05-01", article="99")

    def test_words_under_another_number_before_are_not_called_new(self) -> None:
        self.editions = {}  # moved here later, with the history it had
        record, _ = self.compare("2010-05-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("may have stood under another number", self.gaps(record))

    def test_a_section_that_moved_with_an_old_history_says_that_its_number_is_new(self) -> None:
        self.now, self.editions = today(OLD, FIRST_LAW), {}
        self.assertIn("the edition of 2010 has no section with this number", self.compare("2010-05-01")[1])

    def test_a_law_that_only_changed_the_note_is_not_the_law_it_dates(self) -> None:
        """Pub. L. 90-10 stands there as the law that amended the sunset, and has started long ago."""
        sunset = ("Effective Date of 2020 Amendment; Sunset Provision", "Pub. L. 116-200, § 22, Mar. 2, 2020, 134 Stat. 501, as amended by Pub. L. 90-10, § 9, June 3, 1968, 82 Stat. 101, provided that:", "(1) This Act shall take effect on June 1, 2020. (2) Sunset.—Effective on March 8, 2031, this section is repealed.")
        self.now = today(NEW, f"{FIRST_LAW}; {CHANGE}", notes(sunset))
        self.editions[2022] = edition(NEW, f"{FIRST_LAW}; {CHANGE}", notes(sunset), through="20230110")
        record, text = self.compare("2022-05-01")
        self.assertNotIn("CHECK", text)
        self.assertIn("is to end or change on 2031-03-08", self.gaps(record))
        self.assertEqual(usc.Entry("Effective Date", "Amendment by Pub. L. 1-1 effective as if included in Pub. L. 2-2.", ()).subject, {"1-1"})

    def test_an_announced_change_that_was_not_enacted_yet_on_the_day(self) -> None:
        """The edition of 2020 announces a law of November. For a day before that law the edition of 2019 is read."""
        coming = "Pub. L. 116-300, § 2, Nov. 5, 2020, 134 Stat. 900, provided that, effective Jan. 1, 2022, this section is amended."
        self.editions[2020] = edition(OLD, f"{FIRST_LAW}; Pub. L. 116-300, § 2, Nov. 5, 2020, 134 Stat. 900", coming=coming, through="20210110")
        self.now = today(NEW, f"{FIRST_LAW}; Pub. L. 116-300, § 2, Nov. 5, 2020, 134 Stat. 900", notes(("Effective Date of 2020 Amendment", "Amendment by Pub. L. 116-300 effective Jan. 1, 2022.", "")))
        for day, year in (("2020-08-01", 2019), ("2020-12-01", 2020)):
            record, text = self.run_law("text", self.act, "--article", "77", "--as-of", day)
            self.assertIn(OLD, text)
            self.assertIn(f"USCODE-{year}", str(record["source_url"]))

    # -- what the text of today lacks

    def test_a_newer_law_that_the_text_lacks_is_told(self) -> None:
        self.assertEqual(self.compare("2022-05-01")[0]["decision"], "same")
        self.rows += "46    77                            119-155  12                       9\n46    77           nt new           119-163  13                       9\n46    77                            119-100  1                        9\n"
        record, _ = self.compare("2022-05-01")
        gaps = self.gaps(record)
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("NOT IN THE TEXT of 2026-12-25: Pub. L. 119-155, § 12: https://www.govinfo.gov/link/plaw/119/public/155", gaps)
        self.assertIn("a new note under § 77 is not shown here, and can say to which cases a change applies: Pub. L. 119-163, § 13", gaps)
        self.assertNotIn("119-100", gaps, "the text says that it holds this one")
        self.assertIn("119-155", self.run_law("text", self.act, "--article", "77")[0]["unmerged_changes"][0])

    def test_text_for_the_days_after_the_last_update_blocks(self) -> None:
        self.compare("2022-05-01")
        (self.dir / "sources").rename(self.dir / "old")
        record, _ = self.run_law("text", self.act, "--article", "77")
        self.assertIsNone(record["unmerged_changes"])
        [late] = record["may_lack"]
        self.assertIn("laws signed after 2026-12-17", late)
        self.assertIn(gap_id(late), self.said)
        self.assertIn("may lack a change", self.general(f'It says "{NEW}" [§ 77]({self.file(record)}).'))
        self.assertEqual(self.run_law("text", self.act, "--article", "77", "--as-of", "2026-12-17")[0]["unmerged_changes"], [])
        self.stops(EXIT_USAGE, self.run_law, "text", self.act, "--article", "77", "--as-of", "2027-02-01")

    def test_tables_that_cannot_be_read_are_not_an_absence_of_changes(self) -> None:
        for part in ("classification/tables.html", "tbl119cd_2nd"):
            self.broken = {part: (200, b"<html>maintenance</html>")}
            self.assertEqual(self.compare("2022-05-01")[0]["decision"], "incomplete")
            self.assertIsNone(self.run_law("text", self.act, "--article", "77", "--as-of", "2026-12-17")[0]["unmerged_changes"])

    # -- one text, and failures

    def test_a_text_for_a_day_can_be_quoted_for_that_day(self) -> None:
        compared, _ = self.compare("2019-05-01")
        record, _ = self.run_law("text", "46 U.S.C. 77(a)", "--as-of", "2019-05-01")
        self.assertEqual((record["act_status"], record["unmerged_changes"], record["official"], record["version_or_as_of"], record["article"]), ("in_force", [], True, "20190501", "§ 77"))
        self.assertIn(usc.COURTS, self.said)
        rest = f'"{STARTS}" [rule]({self.file(compared)}#rule). {self.told(compared)}'
        self.assertEqual(self.check(f'It said "{OLD}" [§ 77]({self.file(record)}#day1). {rest}', "2019-05-01"), "passed ")

    def test_a_failure_of_a_site_is_never_an_absence(self) -> None:
        for part in ("us/usc/t46/s77", "govinfo.gov"):
            for told in ((500, b""), (404, b"<html>gone</html>"), (400, b"<html>bad</html>"), (200, b"<html><p>Down for maintenance"), (200, b"")):
                self.broken = {part: told}
                self.stops(EXIT_UPSTREAM, self.compare, "2022-05-01")
        self.broken = {"jump-to": (500, b"")}
        self.stops(EXIT_UPSTREAM, self.compare, "2022-05-01", article="99")
        self.broken = {"govinfo.gov": (200, edition(OLD, FIRST_LAW, through="20230110", number="77a").replace(b"46_", b"45_"))}
        self.stops(EXIT_UPSTREAM, self.compare, "2022-05-01")

    def test_footnotes_tables_and_amounts_keep_their_meaning(self) -> None:
        words = 'State <sup>5</sup> law, or <sup><a href="#fn1">1</a></sup> 10<sup>2</sup> kg</p><table><tr><th>Length</th><th>Boats</th></tr><tr><td>1 km</td><td>two</td></tr></table><p class="statutory-body">end'
        feet = '<p class="footnote"><sup>5</sup> So in original.</p><p class="footnote"><sup>1</sup> See below.</p>'
        self.now = today(words, FIRST_LAW, notes(("Inflation Adjusted Items for Certain Years", "See Revenue Procedures.", ""), ("Constitutionality", "For information regarding the constitutionality of this section, see a table.", "")), footnotes=feet)
        record, text = self.run_law("text", self.act, "--article", "77", "--as-of", "2026-12-17")
        for line in ("State law, or 10^2 kg", "Length | Boats", "1 km | two", "> [US Code note, not law] So in original."):
            self.assertIn(line, text.splitlines())
        self.assertIn(usc.ADJUSTED, record["gaps"])
        self.assertIn("the editors report a ruling on this section", " ".join(record["gaps"]))

    def test_a_rule_that_stands_under_another_section_is_followed(self) -> None:
        self.now = today(NEW, f"{FIRST_LAW}; {CHANGE}", notes(("Effective Date of 2020 Amendment", "Amendment by Pub. L. 116-200 effective June 1, 2020, see section 22 of Pub. L. 116-200, set out as a note under section 70 of this title.", "")))
        self.site[f"{SITE}us/usc/t46/s70/"] = today("Ferries.", FIRST_LAW, notes(EFFECTIVE), head="§70. Ferries")
        record, text = self.compare("2019-05-01")
        self.assertEqual(record["rules_found"], 1)
        self.assertIn(STARTS, text.partition(RULES)[2])
        self.assertIn("note under 46 U.S.C. 70", text)

    def test_what_kind_of_evidence_a_title_is(self) -> None:
        self.assertIn("title 46 itself", " ".join(self.compare("2022-05-01")[0]["notes"]))
        self.assertIn("only prima facie evidence", usc._status("42"))

    def test_a_section_of_the_revised_statutes_has_a_history(self) -> None:
        self.assertEqual(usc._credited("(R.S. § 1978.)"), [(usc.REVISED, "18740622")])
        self.assertEqual(usc._credited("(June 6, 1934, ch. 404, § 21D, as added Dec. 22, 1995, Pub. L. 104–67, title I, 109 Stat. 743.)"), [("104-67", "19951222")])

    # -- names and search

    def test_ways_to_name_a_section(self) -> None:
        for said, act, provision in (
            ("us/usc/29", "us/usc/29", ""), ("us/usc/29/207", "us/usc/29", "/207"), ("29 U.S.C. 207", "us/usc/29", "/207"), ("29 USC § 207(a)(1)", "us/usc/29", "/207(a)(1)"), ("15 U.S.C. § 78u–4", "us/usc/15", "/78u–4"),
            ("https://uscode.house.gov/us/usc/t29/s207/#a-1", "us/usc/29", "/207"), ("https://uscode.house.gov/view.xhtml?req=granuleid:USC-prelim-title29-section207&num=0&edition=prelim", "us/usc/29", "/207"),
            ("https://www.govinfo.gov/link/uscode/29/207?year=2015&link-type=html", "us/usc/29", "/207"), ("https://www.govinfo.gov/content/pkg/USCODE-2024-title29/html/USCODE-2024-title29-chap8-sec207.htm", "us/usc/29", "/207"),
            ("us/29/541", "us/29/541", ""), ("29 CFR 541.600", "us/29/541", ".600"),
        ):
            named = recognise(said)
            self.assertEqual((named.jurisdiction, named.id, named.provision), ("us", act, provision), said)
            self.assertEqual(recognise(named.id + named.provision), named)
        self.assertEqual(self.compare("2022-05-01", article="§ 77(a)(1)")[0]["article"], "§ 77")
        self.stops(EXIT_USAGE, self.run_law, "text", self.act)
        self.stops(EXIT_USAGE, self.run_law, "text", self.act, "--article", "chapter 8")
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us/usc/77", "--article", "1")

    def test_search_leads_from_a_popular_name_to_the_sections(self) -> None:
        entry = lambda name, key, more: f"<p class='popular-name'>{name}</p><p class='popular-name-information' usckey='{key}'>{more}</p>"  # noqa: E731
        self.names = entry("Safe Ferries Amendments of 1990", "46:70", "note") + entry("Safe Ferries Act of 1968", "46:70", "46 U.S.C. 70 et seq.") + entry("Harbour Act", "33:5", "33 U.S.C. 5")
        self.site[f"{SITE}us/usc/t46/s70/"] = today("Ferries.", FIRST_LAW, head="§70. Short title")
        self.site[f"{SITE}us/usc/t46/chapter7.html"] = b'<table><tr><td class="chapter-num"><a href="s70/">70.</a></td><td><a href="s70/">Short title.</a></td></tr><tr><td class="chapter-num"><a href="s77/">77.</a></td><td><a href="s77/">Life jackets.</a></td></tr></table>'
        self.assertEqual(self.search("ferries act")[:1], [{"id": "us/usc/46/70", "title": "Safe Ferries Act of 1968: begins at 46 U.S.C. 70", "citation_url": f"{SITE}us/usc/t46/s70/"}])
        self.assertEqual([r["title"] for r in self.search("safe ferries")], ["Safe Ferries Act of 1968: begins at 46 U.S.C. 70", "46 U.S.C. 77: Life jackets.", "Safe Ferries Amendments of 1990: 46 U.S.C. 70"])
        self.stops(EXIT_NOT_FOUND, self.search, "submarines")
        self.broken = {"popularnames": (503, b"")}
        self.stops(EXIT_UPSTREAM, self.search, "ferries")


if __name__ == "__main__":
    unittest.main()
