"""Hong Kong law from the lists and zip files of e-Legislation's open data, on small invented laws: what a section said on each date, how one file is read out of a zip, and what stops a wrong answer."""
from __future__ import annotations

import contextlib
import io
import struct
import tempfile
import unittest
from unittest import mock
import zipfile

import httpx

from fazan import _http, hk
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan.act import recognise
from fazan.applicable import gap_id
from fazan.passages import RULES
from tests.country import CountryCase

OLD = "The keeper of a tea house must light one lantern for every forty guests on the premises."
NEW = "The keeper of a tea house must light one lantern for every twenty guests on the premises."
RULE = "Section 7 as in force immediately before the commencement date continues to apply to an evening that began before that date."
PAST, CURRENT = f"{hk.DATA}hkel_p_leg_cap_601_cap_end_en.zip", f"{hk.DATA}hkel_c_leg_cap_601_cap_end_en.zip"


# -- the format of the source


def section(number: str, words: str, start: str = "1999-05-01", *, title: str = "Lanterns", reason: str = "inEffect", key: str = "", notes: str = "") -> str:
    status = {"inEffect": "operational", "notYetInOperation": "pending", "omittedAsSpent": "omitted", "omittedAsExpired": "omitted"}.get(reason, reason)
    began = f' startPeriod="{start}"' if start else ""
    head = f"<heading>{title}</heading>" if title else ""
    return f'<section id="ID_1" name="s{number}" reason="{reason}"{began} status="{status}" temporalId="{key or f"s{number}"}"><num value="{number}">{number}.</num>{head}{words}{notes}</section>'


def content(words: str) -> str:
    return f"<content>{words}</content>"


def source_note(words: str) -> str:
    return f'<sourceNote>({words.replace("32 of 2010", "<ref href=&quot;hk/2010/32&quot;>32 of 2010</ref>".replace("&quot;", chr(34)))})</sourceNote>'


def schedule(number: str, inner: str, title: str = "Forms", start: str = "1999-05-01") -> str:
    return f'<schedule id="ID_2" name="sch{number}" reason="inEffect" startPeriod="{start}" status="operational" temporalId="sch{number}"><num value="{number}">Schedule {number}</num><note role="crossReferences" type="inline">[s. 7]</note><heading>{title}</heading>{inner}</schedule>'


def law_file(*parts: str, number: str = "990", status: str = "In effect") -> bytes:
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><ordinance xmlns="http://www.xml.gov.hk/schemas/hklm/1.0" xml:lang="en"><meta><docName>Cap. {number}</docName><docNumber>{number}</docNumber>'
        f"<docStatus>{status}</docStatus></meta><main>{''.join(parts)}</main></ordinance>"
    ).encode()


def zipped(files: dict[str, bytes]) -> bytes:
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in files.items():
            z.writestr(name.replace("/", "\\"), body)  # as the source names them
    return held.getvalue()


class HongKong(CountryCase):
    module, act, article = hk, "hk/990", "7"

    def setUp(self) -> None:
        super().setUp()
        self.zips: dict[str, dict[str, bytes]] = {PAST: {"cap_1_en_p/other.xml": b"<x/>"}, CURRENT: {}}
        self.laws: dict[str, tuple[str, str, list[tuple[str, str, bool]]]] = {}
        self.updated = {"p": "2026-12-21", "c": "2026-12-21"}
        self.spans: list[tuple[str, tuple[int | None, int], int]] = []
        self.failing: dict[str, int] = {}
        self.law("990", "Tea Houses Ordinance", [
            ("1999-05-01T00:00:00", law_file(section("7", content(OLD)))),
            ("2010-06-01T00:00:00", law_file(section("7", content(NEW), "2010-06-01", notes=source_note("Amended 32 of 2010 s. 4")), section("30", content(RULE), "2010-06-01", title="Transitional provision for Tea Houses (Amendment) Ordinance 2010", notes=source_note("Added 32 of 2010 s. 9")))),
        ])

    def law(self, number: str, title: str, versions: list[tuple[str, bytes]], *, kind: str = "O", categories: dict[int, str] | None = None, pencil: bool = False) -> None:
        """The last version is the current one."""
        rows = []
        for n, (stamp, body) in enumerate(versions):
            which = "c" if n == len(versions) - 1 else "p"
            name = f"cap_{number}_{stamp.translate(str.maketrans('', '', '-:T'))}_en_{which}.xml"
            self.zips[CURRENT if which == "c" else PAST][f"cap_{number}_en_{which}/{name}"] = body
            rows.append((which, stamp, f"cap_{number}_en_{which}", name, (categories or {}).get(n, "InEffect"), pencil and which == "c"))
        self.laws[number] = (title, kind, rows)

    def listing(self, which: str) -> bytes:
        out = []
        for number, (title, kind, rows) in self.laws.items():
            versions = "".join(
                f'<Version><VersionDate isCurrentVersion="{str(w == "c").lower()}" isPencilMarked="{str(pencil).lower()}" statusCategory="{category}" statusCode="1">{stamp}</VersionDate>'
                f"<DataResourceUrl>{CURRENT if w == 'c' else PAST}</DataResourceUrl><FileLocation>{folder}</FileLocation><FileName>{name}</FileName><Web>{hk.SITE}hk/cap{number}!en{'' if w == 'c' else '@' + stamp}</Web></Version>"
                for w, stamp, folder, name, category, pencil in rows if w == which
            )
            if versions:
                out.append(f"<Chapter><CapNo>{number}</CapNo><CapNoDisplay>Cap. {number}</CapNoDisplay><ChapterTitleEnglish>{title}</ChapterTitleEnglish><LegislationType>{kind}</LegislationType>{versions}</Chapter>")
        return f'<?xml version="1.0" encoding="UTF-8"?><Listing UpdatedDateTime="{self.updated[which]}T21:15:50" lang="en">{"".join(out)}</Listing>'.encode()

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        self.asked.append(url)
        told = {RETRIEVED_AT: "2026-12-25T00:00:00Z"}
        if url in self.failing:
            return self.failing[url], b"", told, url
        for which in "pc":
            if url == f"{hk.DATA}hkel_list_{which}_all_en.xml":
                return 200, self.listing(which), told, url
        whole, (first, last) = zipped(self.zips[url]), how["span"]
        self.spans.append((url, how["span"], how["ttl_s"]))
        start, end = (max(len(whole) - last, 0), len(whole) - 1) if first is None else (first, min(last, len(whole) - 1))
        if start >= len(whole):
            return 416, b"", told, url
        return 206, whole[start : end + 1], {**told, "content-range": f"bytes {start}-{end}/{len(whole)}"}, url

    def fails(self, *args: str) -> tuple[int, str]:
        """(exit code, what was said) of a command that ends without a file."""
        err = io.StringIO()
        with self.assertRaises(SystemExit) as stop, contextlib.redirect_stderr(err):
            self.run_law(*args)
        return stop.exception.code, err.getvalue() + str(getattr(stop.exception, "reason", ""))

    def saved(self, day: str, article: str = "7", act: str = "hk/990") -> tuple[dict[str, object], str]:
        return self.run_law("text", act, "--article", article, "--as-of", day)

    # -- two dates

    def test_two_wordings_and_an_answer_that_quotes_them(self) -> None:
        record, body = self.compare("2005-03-01", "2015-03-01")
        self.assertEqual((record["decision"], record["article"], record["rules_found"]), ("choose", "Section 7", 1))
        self.assertIn("### s7 — Section 7: Lanterns [in force since 19990501]\n" + OLD, body)
        self.assertIn("### s7 — Section 7: Lanterns [in force since 20100601]\n" + NEW, body)
        self.assertIn(RULE, body.partition(RULES)[2])
        self.assertTrue(any("32 of 2010 (https://www.elegislation.gov.hk/hk/2010/32)" in gap for gap in record["gaps"]), record["gaps"])
        self.assertIn(hk.LIMITS, record["gaps"])
        self.assertIn("not the verified copy", body)
        self.assertIn("Chinese text is equally authentic", body)
        file = self.file(record)
        points = "\n\n".join(f"Not looked into: [open point]({file}#{gap_id(gap)})." for gap in record["gaps"])
        rule = f'The law says "{RULE}" [rule]({file}#rule).\n\n'
        good = f'On that evening "{OLD}" [Section 7]({file}#day1).\n\n{rule}{points}'
        days = "2005-03-01", "2015-03-01"
        self.assertTrue(self.check(good, *days).startswith("passed "), self.check(good, *days))
        self.assertTrue(self.check(good.replace("#day1", "#day2"), *days).startswith("blocked "))
        self.assertTrue(self.check(good.replace("forty", "fifty"), *days).startswith("blocked "))
        self.assertTrue(self.check(good.replace(points, ""), *days).startswith("blocked "))

    def test_the_same_words_on_all_dates(self) -> None:
        record, _ = self.compare("2015-03-01", "2016-03-01")
        self.assertEqual(record["decision"], "same")
        self.assertIn(hk.LIMITS, record["gaps"])

    def test_a_text_for_a_day_can_be_quoted_for_that_day(self) -> None:
        record, body = self.saved("2005-03-01")
        self.assertEqual((record["jurisdiction"], record["official"], record["act_status"], record["unmerged_changes"], record["version_or_as_of"]), ("hk", True, "in_force", [], "20050301"))
        self.assertIn(OLD, body)
        self.assertEqual(record["citation_url"], "https://www.elegislation.gov.hk/hk/cap990!en@1999-05-01T00:00:00")
        other, _ = self.compare("2005-03-01")
        self.assertEqual({w for w in other["act_status"].values()}, {"in_force"})

    def test_a_law_as_a_whole(self) -> None:
        record, body = self.run_law("text", "hk/990", "--as-of", "2015-03-01")
        self.assertIsNone(record["article"])
        self.assertIn(NEW, body)
        self.assertIn("### s30 — Section 30", body)

    # -- states

    def test_an_added_section_a_repealed_one_and_one_that_waits(self) -> None:
        gone = section("8", "", "2010-06-01", reason="repealed", title="", notes=source_note("Repealed 32 of 2010 s. 5"))
        self.law("991", "Kites Ordinance", [
            ("1999-05-01T00:00:00", law_file(section("8", content(OLD)), section("9", content(OLD), "", reason="notYetInOperation"), number="991")),
            ("2010-06-01T00:00:00", law_file(gone, section("8A", content(NEW), "2010-06-01"), section("9", content(OLD), "", reason="notYetInOperation"), number="991")),
        ])
        for day, article, state in (("2005-01-01", "8", "in_force"), ("2015-01-01", "8", "not_in_force"), ("2005-01-01", "8A", "not_yet_in_force"), ("2015-01-01", "s. 8A(2)", "in_force"), ("2015-01-01", "9", "not_yet_in_force"), ("1998-01-01", "8", "not_yet_in_force")):
            with self.subTest(article=article, day=day):
                record, body = self.saved(day, article, "hk/991")
                self.assertEqual(record["act_status"], state)
                self.assertEqual("NOT " in body.partition("\n---\n")[2], state != "in_force")
        record, _ = self.saved("2015-01-01", "9", "hk/991")
        answer = f'The law says "{OLD}" [Section 9]({self.file(record)}#day1).'
        self.assertTrue(self.check(answer, "2015-01-01").startswith("blocked "))

    def test_words_left_out_as_spent_are_no_repeal(self) -> None:
        self.law("992", "Drums Ordinance", [("1999-05-01T00:00:00", law_file(section("3", content(OLD)), number="992")), ("2010-06-01T00:00:00", law_file(section("3", "", "2010-06-01", reason="omittedAsSpent", title=""), section("4", "", "2010-06-01", reason="omittedAsExpired", title=""), number="992"))])
        record, body = self.saved("2015-01-01", "3", "hk/992")
        self.assertEqual(record["act_status"], "unknown")
        self.assertIn("CHECK: left out by the publisher as spent, which is not a repeal", body)
        self.assertEqual(self.saved("2015-01-01", "4", "hk/992")[0]["act_status"], "not_in_force")
        self.assertEqual(self.compare("2005-01-01", act="hk/992", article="3")[0]["decision"], "choose")

    def test_a_state_that_is_not_known_is_never_in_force(self) -> None:
        self.law("993", "Bells Ordinance", [("1999-05-01T00:00:00", law_file(section("3", content(OLD), reason="slumbering"), number="993"))])
        self.assertEqual(self.fails("text", "hk/993", "--article", "3", "--as-of", "2015-01-01")[0], EXIT_UPSTREAM)
        self.assertEqual(self.compare("2015-01-01", act="hk/993", article="3")[0]["decision"], "incomplete")

    def test_a_section_in_operation_inside_a_part_that_is_not(self) -> None:
        inside = f'<part reason="notYetInOperation" status="pending" temporalId="P1"><num value="1">Part 1</num>{section("3", content(OLD))}</part>'
        self.law("993", "Bells Ordinance", [("1999-05-01T00:00:00", law_file(inside, number="993"))])
        record, body = self.saved("2015-01-01", "3", "hk/993")
        self.assertIn("CHECK: the source marks it as in operation, and the part of the law around it not", body)
        self.assertTrue(self.check(f'It says "{OLD}" [Section 3]({self.file(record)}#day1).', "2015-01-01").startswith("blocked "))

    def test_a_section_of_which_a_part_waits(self) -> None:
        note = "<editorialNote><content>Editorial Note: *Not yet in operation.</content></editorialNote>"
        self.law("993", "Bells Ordinance", [("1999-05-01T00:00:00", law_file(section("3", content(OLD), notes=note), number="993"))])
        record, body = self.saved("2015-01-01", "3", "hk/993")
        self.assertIn("CHECK: a part of it was not in operation", body)
        self.assertTrue(self.check(f'It says "{OLD}" [Section 3]({self.file(record)}#day1).', "2015-01-01").startswith("blocked "))

    def test_a_law_that_is_over_or_has_not_started_as_a_whole(self) -> None:
        self.law("994", "Masks Ordinance (Repealed)", [("1999-05-01T00:00:00", law_file(section("3", content(OLD)), number="994")), ("2010-06-01T00:00:00", law_file("<docTitle>Masks</docTitle><sourceNote>(Repealed 32 of 2010 s. 1)</sourceNote>", number="994", status="Repealed"))], categories={1: "NoLongerInEffect"})
        self.assertEqual(self.saved("2005-01-01", "3", "hk/994")[0]["act_status"], "in_force")
        self.assertEqual(self.run_law("text", "hk/994", "--as-of", "2015-01-01")[0]["act_status"], "not_in_force")
        record, _ = self.compare("2005-01-01", act="hk/994", article="3")
        self.assertEqual((record["decision"], record["act_status"]), ("choose", {"day1": "in_force", "today": "not_in_force"}))
        self.assertTrue(any("32 of 2010" in gap for gap in record["gaps"]))
        self.law("995", "Fans Ordinance", [("2020-01-01T00:00:00", law_file(content("This Regulation has not yet come into operation."), number="995", status="Not yet in operation")), ("2021-01-01T00:00:00", law_file(section("3", content(OLD), "2021-01-01"), number="995"))], categories={0: "NotYetInEffect"})
        self.assertEqual(self.saved("2020-06-01", "3", "hk/995")[0]["act_status"], "not_yet_in_force")

    # -- what the source leaves open

    def test_before_the_data_begin_nothing_is_known(self) -> None:
        self.law("996", "Boats Ordinance", [("1997-06-30T00:00:00", law_file(section("3", content(OLD), "1997-06-30"), number="996"))])
        code, said = self.fails("text", "hk/996", "--article", "3", "--as-of", "1990-01-01")
        self.assertEqual(code, EXIT_UPSTREAM)
        self.assertIn("begin on 30 June 1997", said)
        self.assertEqual(self.compare("1990-01-01", act="hk/996", article="3")[0]["decision"], "incomplete")
        self.assertIn("[text of the act since 19970630]", self.saved("2000-01-01", "3", "hk/996")[1])

    def test_a_law_that_the_data_only_know_as_over(self) -> None:
        self.law("996", "Boats Ordinance (Repealed)", [("2010-06-01T00:00:00", law_file("<docTitle>Boats</docTitle>", number="996", status="Repealed"))], categories={0: "NoLongerInEffect"})
        self.assertEqual(self.fails("text", "hk/996", "--article", "3", "--as-of", "2005-01-01")[0], EXIT_UPSTREAM)

    def test_a_notice_in_place_of_the_law(self) -> None:
        self.law("997", "Swings Rules", [("2020-01-01T00:00:00", law_file(content("The provisions will be incorporated as soon as possible."), number="997")), ("2020-02-01T00:00:00", law_file(section("3", content(OLD), "2020-02-01"), number="997"))])
        code, said = self.fails("text", "hk/997", "--article", "3", "--as-of", "2020-01-10")
        self.assertEqual(code, EXIT_UPSTREAM)
        self.assertIn("holds a notice and not the law", said)
        self.assertEqual(self.compare("2020-01-10", act="hk/997", article="3")[0]["decision"], "incomplete")

    def test_a_change_during_the_day(self) -> None:
        self.law("998", "Queues Regulation", [("2020-01-01T00:00:00", law_file(section("3", content(OLD), "2020-01-01"), section("4", content(OLD), "2020-01-01"), number="998")), ("2020-04-01T18:00:00", law_file(section("3", content(NEW), "2020-04-01"), section("4", content(OLD), "2020-01-01"), number="998"))])
        code, said = self.fails("text", "hk/998", "--article", "3", "--as-of", "2020-04-01")
        self.assertEqual(code, EXIT_UPSTREAM)
        self.assertIn("at 18:00", said)
        self.assertEqual(self.compare("2020-04-01", act="hk/998", article="3")[0]["decision"], "incomplete")
        self.assertIn(OLD, self.saved("2020-04-01", "4", "hk/998")[1])
        self.assertIn(NEW, self.saved("2020-04-02", "3", "hk/998")[1])

    def test_a_version_that_is_missing_from_the_list_is_no_same(self) -> None:
        """The newest text says that its words began on a day of which the list has no version."""
        self.law("990", "Tea Houses Ordinance", [("1999-05-01T00:00:00", law_file(section("7", content(OLD)))), ("2015-01-01T00:00:00", law_file(section("7", content(OLD), "2010-06-01")))])
        record, _ = self.compare("2012-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertTrue(any("the list has no version of that day" in gap for gap in record["gaps"]))

    def test_a_pencil_mark_and_an_old_list_leave_the_text_open(self) -> None:
        self.law("990", "Tea Houses Ordinance", [("1999-05-01T00:00:00", law_file(section("7", content(OLD)))), ("2015-01-01T00:00:00", law_file(section("7", content(OLD))))], pencil=True)
        record, _ = self.saved("2016-01-01")
        self.assertIsNone(record["unmerged_changes"])
        self.assertTrue(self.check(f'It says "{OLD}" [Section 7]({self.file(record)}#day1).', "2016-01-01").startswith("blocked "))
        self.assertEqual(self.compare("2016-01-01")[0]["decision"], "incomplete")
        self.assertEqual(self.saved("2005-01-01")[0]["unmerged_changes"], [])
        self.setUp()
        self.updated = {"p": "2026-10-01", "c": "2026-10-01"}
        self.assertEqual(self.compare("2016-01-01")[0]["decision"], "incomplete")

    def test_the_notes_that_say_when_a_change_applies(self) -> None:
        note = "<editorialNote><content>Editorial Note: * The amendments made by 32 of 2010 to this section apply in relation to evenings on or after 1 April 2011.</content></editorialNote>"
        self.law("990", "Tea Houses Ordinance", [("1999-05-01T00:00:00", law_file(section("7", content(OLD), notes=note)))])
        record, body = self.compare("2005-01-01")
        self.assertTrue(any("apply in relation to evenings on or after 1 April 2011" in gap for gap in record["gaps"]))
        self.assertIn("> [e-Legislation note, not law] Editorial Note: * The amendments", body)

    # -- how a text is laid out

    def test_numbers_notes_tables_and_pictures(self) -> None:
        words = (
            '<subsection><num value="1">(1)</num><leadIn>A person commits an offence if—</leadIn><paragraph><num value="a">(a)</num><content>the <b><i>lantern</i></b> is\n   out;<sourceNote>(Amended 32 of 2010 s. 4)</sourceNote></content></paragraph></subsection>'
            '<subsection><num value="2">(2)</num><sourceNote>(Repealed 32 of 2010 s. 4)</sourceNote></subsection>'
            '<subsection><num value="3">(3)</num><content>The area is 5 m<sup>2</sup><img src="x.jpg"/> or <math><mfrac><mi>a</mi><mi>b</mi></mfrac></math>.</content></subsection>'
            "<table><tbody><tr><td>Oil</td><td>$5</td></tr></tbody></table>"
        )
        self.law("990", "Tea Houses Ordinance", [("1999-05-01T00:00:00", law_file(section("7", words)))])
        body = self.saved("2005-01-01")[1].partition("\n---\n")[2]
        self.assertIn("(1) A person commits an offence if—\n(a) the lantern is out;\n(3) The area is 5 m^2 [IMAGE: see the page] or [FORMULA: see the page] .\nOil | $5\n", body)
        self.assertIn("> [e-Legislation note, not law] (1)(a): (Amended 32 of 2010 s. 4)\n> [e-Legislation note, not law] (2): (Repealed 32 of 2010 s. 4)", body)

    def test_a_schedule_and_its_sections_in_the_older_and_the_newer_layout(self) -> None:
        """Older files number a section of a schedule sch1_4 and print its title among the words: that is no change of the law."""
        bare = '<section name="4" temporalId="sch1_4"><num value="4">4.</num><text><b>Care of lanterns</b></text><text>Wipe the glass.</text></section>'
        titled = '<section name="s4" temporalId="sch1_s4"><num value="4">4.</num><heading>Care of lanterns</heading><content>Wipe the glass.</content></section>'
        self.law("990", "Tea Houses Ordinance", [("1999-05-01T00:00:00", law_file(schedule("1", bare))), ("2010-06-01T00:00:00", law_file(schedule("1", titled, start="2010-06-01")))])
        for article in ("Schedule 1 section 4", "sch. 1, s 4(1)"):
            record, body = self.saved("2005-01-01", article)
            self.assertEqual((record["article"], record["act_status"]), ("Schedule 1, section 4", "in_force"))
            self.assertIn("### sch1_s4 — Schedule 1, section 4 [in force since 19990501]", body)
        self.assertEqual(self.compare("2005-01-01", article="Schedule 1")[0]["decision"], "same")
        self.assertIn("> [Fazan note, not law] 4. Care of lanterns\nWipe the glass.", self.saved("2015-01-01", "Schedule 1")[1])

    def test_a_schedule_without_marked_sections_does_not_lack_them(self) -> None:
        self.law("990", "Tea Houses Ordinance", [("1999-05-01T00:00:00", law_file(schedule("1", "<text>4. Wipe the glass.</text>"))), ("2010-06-01T00:00:00", law_file(schedule("1", section("4", content("Wipe the glass."), "", key="sch1_s4"), start="2010-06-01")))])
        record, _ = self.compare("2005-01-01", article="Schedule 1 section 4")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))

    def test_words_for_another_law_are_no_sections_of_this_one(self) -> None:
        quoted = f"<amendingFormula><quotedStructure>{section('12', content(NEW))}</quotedStructure></amendingFormula>"
        self.law("990", "Tea Houses Ordinance", [("1999-05-01T00:00:00", law_file(section("7", quoted)))])
        self.assertEqual(self.fails("text", "hk/990", "--article", "12", "--as-of", "2005-01-01")[0], EXIT_NOT_FOUND)

    def test_an_order_of_the_rules_of_court(self) -> None:
        order = section("14", section("1", content(OLD), key="s14_s1"), title="SUMMARY JUDGMENT").replace('<num value="14">14.</num>', '<num value="14">ORDER 14</num>')
        self.law("4Z", "Rules of the Tea Court", [("1999-05-01T00:00:00", law_file(order, number="4Z"))], kind="S")
        for article in ("Order 14", "Order 14 rule 1", "14"):
            self.assertEqual(self.saved("2005-01-01", article, "hk/4Z")[0]["article"], "Order 14")

    # -- not found, failed, not covered

    def test_what_is_not_there_and_what_cannot_be_read_are_told_apart(self) -> None:
        self.assertEqual(self.fails("text", "hk/990", "--article", "700", "--as-of", "2015-01-01")[0], EXIT_NOT_FOUND)
        self.assertEqual(self.fails("text", "hk/9999", "--article", "7")[0], EXIT_NOT_FOUND)
        self.failing[CURRENT] = 503
        self.assertEqual(self.fails("text", "hk/990", "--article", "7")[0], EXIT_UPSTREAM)
        self.failing = {f"{hk.DATA}hkel_list_c_all_en.xml": 404}
        self.assertEqual(self.fails("text", "hk/990", "--article", "7")[0], EXIT_UPSTREAM)

    def test_what_is_not_covered_says_where_to_look(self) -> None:
        for number in ("hk/A101", "hk/2010/32", "https://www.elegislation.gov.hk/hk/2010/32!en"):
            code, said = self.fails("text", number)
            self.assertEqual(code, EXIT_USAGE)
            self.assertIn("https://www.elegislation.gov.hk/hk/", said)
        self.assertFalse(self.asked)

    def test_numbers_and_addresses(self) -> None:
        for said, number, inside in (("hk/485n", "hk/485N", ""), ("https://www.elegislation.gov.hk/hk/cap486!en@2021-10-08T00:00:00", "hk/486", ""), ("https://www.elegislation.gov.hk/hk/cap486/s64", "hk/486", "/s64"), ("hk/2021/32", "hk/2021/32", ""), ("hk/a101", "hk/A101", "")):
            found = recognise(said)
            self.assertEqual((found.jurisdiction, found.id, found.provision), ("hk", number, inside))
        self.assertIsNone(recognise("Cap. 486"))  # Malta numbers its laws like this too
        record, _ = self.run_law("text", "https://www.elegislation.gov.hk/hk/cap990/s7!en@2005-01-01T00:00:00")
        self.assertEqual((record["article"], record["version_or_as_of"]), ("Section 7", "20050101"))

    def test_search(self) -> None:
        self.law("990A", "Tea Houses (Lanterns) Rules", [("1999-05-01T00:00:00", law_file(number="990A"))], kind="S")
        self.law("980", "Tea Ordinance (Repealed)", [("1999-05-01T00:00:00", law_file(number="980"))])
        self.law("A900", "Tea Instrument", [("1999-05-01T00:00:00", law_file(number="A900"))], kind="I")
        self.assertEqual([r["id"] for r in self.search("tea")], ["hk/990", "hk/990A", "hk/980"])
        self.assertEqual(self.search("tea houses", "--limit", "1"), [{"id": "hk/990", "title": "Tea Houses Ordinance", "citation_url": "https://www.elegislation.gov.hk/hk/cap990!en"}])
        with self.assertRaises(SystemExit) as stop:
            self.search("submarines")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)

    # -- one file out of a zip

    def test_few_requests_and_never_the_site_for_people(self) -> None:
        self.saved("2005-03-01")
        self.assertEqual(len(self.asked), 4)  # two lists, the directory of one zip, one file
        self.assertFalse([url for url in self.asked if "elegislation" in url])
        self.assertTrue(all(hk.MAX_PACKED >= last - (first or 0) for _, (first, last), _ in self.spans))

    def test_a_directory_longer_than_the_first_part_read(self) -> None:
        with mock.patch.object(hk, "TAIL", 60):
            self.assertIn(OLD, self.saved("2005-03-01")[1])

    def test_a_zip_made_anew_after_the_list_was_fetched(self) -> None:
        """The second look asks for everything again; when it does not fit either, that is a failure and not "not found"."""
        kept = self.zips[PAST]
        real = self.get

        def get(url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
            self.zips[PAST] = kept if how["ttl_s"] == 1 else {"cap_1_en_p/other.xml": b"<x/>"}
            return real(url, **how)

        with mock.patch.object(hk, "cached_get", get):
            self.assertIn(OLD, self.saved("2005-03-01")[1])
        self.zips[PAST] = {"cap_1_en_p/other.xml": b"<x/>"}
        code, said = self.fails("text", "hk/990", "--article", "7", "--as-of", "2005-03-01")
        self.assertEqual(code, EXIT_UPSTREAM)
        self.assertIn("do not fit together", said)

    def test_lists_of_different_days_could_hide_a_version(self) -> None:
        self.updated["p"] = "2026-12-14"
        self.assertEqual(self.fails("text", "hk/990", "--article", "7")[0], EXIT_UPSTREAM)

    def test_a_file_that_is_damaged_too_large_or_of_another_law(self) -> None:
        name = next(n for n in self.zips[PAST] if "990" in n)
        real = self.get

        def damaged(url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
            status, body, headers, address = real(url, **how)
            if how.get("span") and how["span"][0] is not None:
                body = body[:80] + bytes([body[80] ^ 255]) + body[81:]
            return status, body, headers, address

        with mock.patch.object(hk, "cached_get", damaged):
            self.assertEqual(self.fails("text", "hk/990", "--article", "7", "--as-of", "2005-03-01")[0], EXIT_UPSTREAM)
        with mock.patch.object(hk, "MAX_FILE", 50):
            self.assertEqual(self.fails("text", "hk/990", "--article", "7", "--as-of", "2005-03-01")[0], EXIT_UPSTREAM)
        self.zips[PAST][name] = law_file(section("7", content(OLD)), number="123")
        self.assertEqual(self.fails("text", "hk/990", "--article", "7", "--as-of", "2005-03-01")[0], EXIT_UPSTREAM)
        self.zips[PAST][name] = b"<ordinance><main>"
        self.assertEqual(self.fails("text", "hk/990", "--article", "7", "--as-of", "2005-03-01")[0], EXIT_UPSTREAM)

    def test_a_directory_that_lies_about_the_size(self) -> None:
        """A file that unpacks to more than its directory says is refused."""
        whole = bytearray(zipped({"a/b.xml": b"x" * 5000}))
        at = whole.rfind(b"PK\x01\x02")
        whole[at + 24 : at + 28] = struct.pack("<L", 10)
        with mock.patch.object(hk, "cached_get", lambda url, span, **_: (206, bytes(whole[-span[1]:] if span[0] is None else whole[span[0] : span[1] + 1]), {RETRIEVED_AT: "x", "content-range": f"bytes 0-1/{len(whole)}"}, url)):
            with self.assertRaises(hk.Stale):
                hk._unpacked("https://x/y.zip", "a/b.xml", 1)


class PartOfAFile(unittest.TestCase):
    """`cached_get(span=...)`: what it asks for, and that a server that ignores the wish cannot start a long download."""

    def ask(self, answer: object, span: tuple[int | None, int], ttl_s: int = 0) -> tuple[int, bytes, dict[str, str], str]:
        def client(**_: object) -> httpx.Client:
            return httpx.Client(transport=httpx.MockTransport(answer))

        with mock.patch.object(_http, "make_client", client), mock.patch.object(_http, "rate_limit", return_value=True), contextlib.redirect_stderr(io.StringIO()):
            return _http.cached_get("https://example.org/big.zip", span=span, ttl_s=ttl_s, retries=0)

    def test_a_part_from_the_middle_and_the_end(self) -> None:
        whole = bytes(range(200))

        def answer(request: httpx.Request) -> httpx.Response:
            first, last = {"bytes=10-19": (10, 19), "bytes=-50": (150, 199), "bytes=190-250": (190, 199)}[request.headers["range"]]
            return httpx.Response(206, headers={"content-range": f"bytes {first}-{last}/200"}, content=iter([whole[first : last + 1]]))

        self.assertEqual(self.ask(answer, (10, 19))[:2], (206, whole[10:20]))
        self.assertEqual(self.ask(answer, (None, 50))[1], whole[150:])
        self.assertEqual(self.ask(answer, (190, 250))[1], whole[190:])

    def test_a_part_is_kept_by_its_place(self) -> None:
        asked = []

        def answer(request: httpx.Request) -> httpx.Response:
            asked.append(request.headers["range"])
            first, last = map(int, asked[-1].removeprefix("bytes=").split("-"))
            return httpx.Response(206, headers={"content-range": f"bytes {first}-{last}/200"}, content=iter([bytes([first]) * 10]))

        with tempfile.TemporaryDirectory() as cache, mock.patch.dict("os.environ", {"XDG_CACHE_HOME": cache, _http.NO_CACHE: ""}):
            parts = [self.ask(answer, span, 60)[:2] for span in ((50, 59), (30, 39), (50, 59))]
        self.assertEqual(parts, [(206, b"2" * 10), (206, bytes([30]) * 10), (206, b"2" * 10)])
        self.assertEqual(asked, ["bytes=50-59", "bytes=30-39"])

    def test_the_whole_file_is_never_read(self) -> None:
        sent = []

        def body() -> object:
            for _ in range(1000):
                sent.append(1)
                yield b"x" * 65536

        for status, headers in ((200, {}), (206, {"content-range": "bytes 10-19/99999999"})):
            sent.clear()
            with self.assertRaises(SystemExit) as stop:
                self.ask(lambda _: httpx.Response(status, headers=headers, content=body()), (10, 19))
            self.assertEqual(stop.exception.code, EXIT_UPSTREAM)
            self.assertLessEqual(len(sent), 1)

    def test_another_part_or_a_short_one_is_refused(self) -> None:
        for place, content_ in (("bytes 0-9/200", b"x" * 10), ("bytes 10-19/200", b"x" * 4), ("", b"x" * 10)):
            with self.assertRaises(SystemExit) as stop:
                self.ask(lambda _: httpx.Response(206, headers={"content-range": place}, content=iter([content_])), (10, 19))
            self.assertEqual(stop.exception.code, EXIT_UPSTREAM)


if __name__ == "__main__":
    unittest.main()
