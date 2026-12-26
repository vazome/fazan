"""Statutes of US states, on small invented sections in the form of each source: what a day proves, and what stops a wrong answer."""
from __future__ import annotations

import contextlib
import io
import json
import re
import unittest

from fazan import us_states
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan._law import _iso_date
from fazan.act import recognise
from fazan.applicable import gap_id
from fazan.passages import RULES
from tests.country import TODAY, CountryCase


class StateCase(CountryCase):
    module = us_states
    state: str

    def setUp(self) -> None:
        super().setUp()
        self.code = self.state

    def stops(self, code: int, call: object, *args: str, **how: str) -> str:
        """What it says when it ends the run with this code."""
        err = io.StringIO()
        with self.assertRaises(SystemExit) as stop, contextlib.redirect_stderr(err):
            try:
                call(*args, **how)  # type: ignore[operator]
            finally:
                err.write(getattr(self, "said", ""))
        self.assertEqual(stop.exception.code, code, err.getvalue())
        return str(stop.exception)

    def gaps(self, record: dict[str, object]) -> str:
        """The open points besides the fixed one on court rulings."""
        self.assertIn(us_states.LIMITS, record["gaps"])
        return "\n".join(g for g in record["gaps"] if g != us_states.LIMITS)

    def told(self, record: dict[str, object]) -> str:
        """The links by which an answer tells the open points."""
        return " ".join(f"This was not looked into [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])


# ---------------- numbers ----------------


class Numbers(unittest.TestCase):
    def test_a_section_goes_by_its_code_or_the_usual_citation(self) -> None:
        for said, act, section in (
            ("us-tx/PR/92.019", "us-tx/PR", "/92.019"), ("us-tx/pr", "us-tx/PR", ""), ("Tex. Prop. Code § 92.019", "us-tx/PR", "/92.019"), ("Texas Property Code Section 92.019(a)(2)", "us-tx/PR", "/92.019"),
            ("Tex. Prop. Code Ann. § 24.005", "us-tx/PR", "/24.005"), ("Tex. Gov't Code § 411.0765", "us-tx/GV", "/411.0765"), ("Tex. Code Crim. Proc. art. 42A.053", "us-tx/CR", "/42A.053"),
            ("Tex. Health & Safety Code § 481.115", "us-tx/HS", "/481.115"),
        ):
            with self.subTest(said):
                named = recognise(said)
                self.assertEqual((named.jurisdiction, named.id, named.provision), (act.partition("/")[0], act, section))
                self.assertEqual(recognise(named.id + named.provision), named)

    def test_what_is_no_number_of_a_state(self) -> None:
        for said in ("Tex. Made Up Code § 1.001", "us-zz/PR/92.019", "92.019", "§ 92.019", "Property Code 92.019", "us/29/541", "68 P.S. § 250.512"):
            with self.subTest(said):
                self.assertFalse((found := recognise(said)) and found.jurisdiction.startswith("us-"))


# ---------------- Texas ----------------


API = "https://tcss.legis.texas.gov/api/"
OLD = "A stable may charge a late fee when the board for a horse is one day late."
NEW = "A stable may charge a late fee when the board for a horse is five days late."
ACT_19 = "Acts 2019, 86th Leg., R.S., Ch. 77 (S.B. {link}), Sec. 1, eff. September 1, 2019."
LINK = '<a target="new" href="http://www.legis.state.tx.us/tlodocs/86R/billtext/html/SB00770F.HTM">770</a>'
BILL = "https://capitol.texas.gov/tlodocs/86R/billtext/html/SB00770F.HTM"
APPLIES = "Section 70.004, Property Code, as amended by this Act, applies only to a boarding contract entered into on or after the effective date of this Act."


def act_of_texas(*sections: str) -> bytes:
    rows = ["S.B. No. 770", "AN ACT", "BE IT ENACTED BY THE LEGISLATURE OF THE STATE OF TEXAS:", *(f"SECTION {n}.  {words}" for n, words in enumerate(sections, 1)), "______________________________", "President of the Senate"]
    return ("<html><body><table>" + "".join(f"<tr><td>&#xA0;</td><td>{r}</td></tr>" for r in rows) + "</table></body></html>").encode()


class Texas(StateCase):
    state = "us-tx"
    act = "us-tx/PR"
    article = "70.004"

    def setUp(self) -> None:
        super().setUp()
        self.message = "The statutes available on this website are current through the 89th Legislative Session, 2025. The constitutional provisions are older."
        first = "Added by Acts 2005, 79th Leg., Ch. 12 (H.B. 5), Sec. 1, eff. September 1, 2005."
        self.old = self.section(OLD, first)
        self.new = self.section(NEW, first, "Amended by: ", ACT_19.format(link=LINK))
        self.site[BILL] = act_of_texas("Section 70.004, Property Code, is amended to read as follows: Sec. 70.004. " + NEW + " This applies to all.", APPLIES, "This Act takes effect September 1, 2019.")

    def section(self, words: str, *history: str, title: str = "LATE FEE OF A STABLE", number: str = "70.004", before: str = "") -> str:
        more = "".join(f'<p style="x" class="left statuteText">{h}</p>' for h in history)
        return f'<html><head><title></title></head><body><pre>\t{before}<p class="left statuteText">Sec. {number}.\u00a0\u00a0{title}.  {words}</p>\r\n{more}\r\n</pre></body></html>'

    def on(self, day: str, *texts: str, number: str = "70.004") -> None:
        """What the site has for a day; without texts the chapter has only another section."""
        d = _iso_date(day)
        self.site[f"{API}GetProperty/StatutesCurrentMsg"] = self.message.encode()
        self.site[f"{API}StatutesByDate/GetChapters/25/CH/{d}"] = json.dumps([{"text": "Select Chapter", "value": "00", "url": ""}, {"text": "CHAPTER 70. STABLES", "value": "500.40", "url": "70"}]).encode()
        rows = [{"text": "Select Art./Sec.", "value": "00", "url": ""}, {"text": "Sec. 70.001. NAME", "value": "501.41", "url": "70.001"}]
        for n, text in enumerate(texts):
            rows.append({"text": f"Sec. {number}. LATE FEE", "value": f"{510 + n}.{day}", "url": number})
            self.site[f"{API}StatutesByDate/GetStatuteBody/{510 + n}/{day}/{d}"] = json.dumps({"statuteBody": text, "hadText": True}).encode()
        self.site[f"{API}StatutesByDate/GetArtSecList/25/PR/SE/500/{d}"] = json.dumps(rows).encode()

    def two_days(self) -> tuple[dict[str, object], str]:
        self.on("20190801", self.old)
        self.on("20200301", self.new)
        self.on(TODAY, self.new)
        return self.compare("2019-08-01", "2020-03-01")

    def test_two_wordings_and_the_rule_of_the_act_between_them(self) -> None:
        record, text = self.two_days()
        self.assertEqual((record["decision"], record["id"], record["jurisdiction"], record["article"], record["rules_found"]), ("choose", "us-tx/PR", "us-tx", "§ 70.004", 2))
        self.assertIn("### 70.004 — § 70.004: LATE FEE OF A STABLE [in force since 20050901]\n" + OLD, text)
        self.assertIn("[in force since 20190901]\n" + NEW, text)
        self.assertIn(APPLIES, text.partition(RULES)[2])
        self.assertNotIn("This applies to all", text.partition(RULES)[2])  # the words of the section itself are no rule
        self.assertNotIn("President of the Senate", text)
        self.assertEqual(self.gaps(record), "")

    def test_an_answer_with_the_wrong_day_or_word_is_blocked(self) -> None:
        record, _ = self.two_days()
        file, rest = self.file(record), self.told(self.two_days()[0])
        rule = f' "{APPLIES}" [rule]({file}#rule) '
        days = ("2019-08-01", "2020-03-01")
        self.assertTrue(self.check(f'"{OLD}" [§ 70.004]({file}#day1).{rule}{rest}', *days).startswith("passed"), self.check(f'"{OLD}" [§ 70.004]({file}#day1).{rule}{rest}', *days))
        self.assertTrue(self.check(f'"{OLD}" [§ 70.004]({file}#day2).{rule}{rest}', *days).startswith("blocked"))
        self.assertTrue(self.check(f'"{OLD.replace("one day", "two days")}" [§ 70.004]({file}#day1).{rule}{rest}', *days).startswith("blocked"))

    def test_a_text_can_be_quoted_for_its_day(self) -> None:
        self.on("20190801", self.old)
        record, text = self.run_law("text", "Tex. Prop. Code § 70.004(a)", "--as-of", "20190801")
        self.assertEqual((record["act_status"], record["unmerged_changes"], record["version_or_as_of"]), ("in_force", [], "20190801"))
        self.assertIn(OLD, text)
        self.on(TODAY, self.new)
        compared, _ = self.compare("2019-08-01")
        rest = self.told(compared) + f' "{APPLIES}" [rule]({self.file(compared)}#rule)'
        self.assertEqual(self.check(f'"{OLD}" [§ 70.004]({self.file(record)}#day1). {rest}', "2019-08-01"), "passed ")

    def test_not_yet_repealed_and_unknown_are_three_things(self) -> None:
        self.on("20050101")
        self.on("20200301", self.old)
        self.on(TODAY)
        record, text = self.compare("2005-01-01", "2020-03-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "today": "not_in_force"})
        self.assertIn("NOT YET IN FORCE on this date: the code has it from 20050901", text)
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-tx/PR/70.005", "--as-of", "20050101")

    def test_a_section_missing_without_a_reason_is_not_called_not_in_force(self) -> None:
        self.on("20100101")  # the history says that it was there since 2005
        self.on(TODAY, self.old)
        record, text = self.compare("2010-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("does not say why", self.gaps(record))

    def test_the_days_before_2004_are_not_shown(self) -> None:
        self.on(TODAY, self.new)
        record, text = self.compare("2003-05-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertFalse([a for a in self.asked if "2003-05-01" in a])
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-tx/PR/70.004", "--as-of", "20030501")

    def test_an_empty_list_is_a_failure_and_not_a_missing_section(self) -> None:
        self.on(TODAY, self.new)
        self.site[f"{API}StatutesByDate/GetArtSecList/25/PR/SE/500/{_iso_date(TODAY)}"] = b'[{"text":"Select Art./Sec.","value":"00","url":""}]'
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-tx/PR/70.004")
        self.on(TODAY, self.new)
        self.site[f"{API}StatutesByDate/GetStatuteBody/510/{TODAY}/{_iso_date(TODAY)}"] = b'{"statuteBody":"","hadText":false}'
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-tx/PR/70.004")
        self.site.clear()
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-tx/PR/70.004")

    def test_labels_of_the_site_are_not_law(self) -> None:
        label = '<p class="center statuteText">Text of section effective until September 01, 2019</p>'
        self.on("20190801", self.section(OLD, "Acts 2005, 79th Leg., Ch. 12, Sec. 1, eff. Sept. 1, 2005.", before=label))
        record, text = self.run_law("text", "us-tx/PR/70.004", "--as-of", "20190801")
        self.assertIn("> [Texas note, not law] Text of section effective until September 01, 2019", text)
        self.assertEqual(self.gaps(record), "")
        self.on("20190902", self.section(OLD, "Acts 2005, 79th Leg., Ch. 12, Sec. 1, eff. Sept. 1, 2005.", before=label))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-tx/PR/70.004", "--as-of", "20190902")  # the label says that these words were over

    def test_two_texts_with_one_number(self) -> None:
        see = '<p class="center statuteText">For text of section as added by Acts 2005, 79th Leg., R.S., Ch. 12, Sec. 1, see other Sec. 70.004.</p>'
        for day in ("20200301", TODAY):
            self.on(day, self.old, self.section("A stable keeps a book of its horses.", "Added by Acts 2005, 79th Leg., Ch. 40, Sec. 1, eff. September 1, 2005.", title="BOOK", before=see))
        record, text = self.compare("2020-03-01")
        self.assertIn("### 70.004-no-2 — § 70.004: BOOK [in force since 20050901]\nA stable keeps", text)
        self.assertIn("more than one text with the number 70.004", self.gaps(record))
        self.assertNotIn("\nFor text of", text)

    def test_an_act_without_an_address_or_a_text_is_an_open_point(self) -> None:
        self.on("20190801", self.old)
        self.on(TODAY, self.new.replace(LINK, "770"))
        record, _ = self.compare("2019-08-01")
        self.assertIn("Acts 2019, 86th Leg., R.S., ch. 77 (S.B. 770), in effect from 2019-09-01", self.gaps(record))
        del self.site[BILL]
        self.on(TODAY, self.new)
        self.assertIn("could not be read here: Acts 2019", self.gaps(self.compare("2019-08-01")[0]))
        self.site[BILL] = b"<html><body>Service unavailable</body></html>"
        self.stops(EXIT_UPSTREAM, self.compare, "2019-08-01")

    def test_rules_about_other_sections_are_only_named(self) -> None:
        self.site[BILL] = act_of_texas("Section 70.004, Property Code, is amended.", "Section 81.002, Tax Code, as amended by this Act, applies to a tax due after January 1, 2020.")
        record, text = self.two_days()
        self.assertNotIn("a tax due after", text)
        self.assertIn("more provisions on its start than are printed here: sections 2", self.gaps(record))

    def test_a_new_session_that_the_site_has_not_worked_in(self) -> None:
        self.message = self.message.replace("2025", "2023").replace("89th", "88th")
        self.on(TODAY, self.new)
        self.on("20240801", self.new)
        record, _ = self.compare("2024-08-01")
        self.assertIn("A regular session began in January 2025", self.gaps(record))
        self.assertIsNone(self.run_law("text", "us-tx/PR/70.004")[0]["unmerged_changes"])
        self.assertEqual(self.run_law("text", "us-tx/PR/70.004", "--as-of", "20240801")[0]["unmerged_changes"], [])

    def test_search_names_the_sections(self) -> None:
        self.on(TODAY, self.new)
        hit = {"Title": "PROPERTY CODE CHAPTER 70. STABLES", "DocViewer": "docviewer?DocID=/Source/|PR.70&QueryText=x", "DocumentCode": "PR"}
        self.site[f"{API}TCASSearch/GetPage/1/ZZ/%22late%20fee%22"] = json.dumps([hit, {**hit, "DocumentCode": "CN"}]).encode()
        rows = self.search("late fee")
        self.assertEqual([r["id"] for r in rows], ["us-tx/PR/70.004", "us-tx/PR"])
        self.site[f"{API}TCASSearch/GetPage/1/PR/%22late%20fee%22"] = json.dumps([hit]).encode()
        self.assertEqual(self.search("property code late fee"), rows)
        for asked in ("%22zebra%22", "zebra"):
            self.site[f"{API}TCASSearch/GetPage/1/ZZ/{asked}"] = b"[]"
        self.stops(EXIT_NOT_FOUND, self.search, "zebra")

    def test_what_cannot_be_asked(self) -> None:
        for args in (("us-tx/PR",), ("us-tx/ZZ/70.004",), ("us-tx/PR", "--article", "seventy"), ("us-tx/PR/70.004", "--as-of", "20990101")):
            self.stops(EXIT_USAGE, self.run_law, "text", *args)
        self.code = "us-states"
        self.stops(EXIT_USAGE, self.search, "late fee")
        self.on("20190801", self.old)
        self.assertEqual(self.run_law("text", "us-tx/PR/70.004", "--as-of", "20190801")[0]["id"], "us-tx/PR")


class Rules(unittest.TestCase):
    def test_the_sections_of_an_act(self) -> None:
        text = "Be it enacted:\nSection 1. Section 5.01, Code, is amended to read:\n5.01 Horses.-- This applies.\nSection 2. This act applies to a horse\nbought before May 1, 2020.\nSection 3. This act shall take effect July 1, 2020.\nApproved by the Governor June 2, 2020.\nThis applies to nothing."
        self.assertEqual(us_states.rules_of(text, "5.01"), ([("2", "This act applies to a horse bought before May 1, 2020."), ("3", "This act shall take effect July 1, 2020.")], []))

    def test_every_state_has_a_reader(self) -> None:
        self.assertEqual(set(us_states.READERS), set(us_states.STATES))
        for state in us_states.STATES.values():
            self.assertTrue(re.fullmatch(state.section, state.article), state.code)
            self.assertTrue(issubclass(us_states._reader(state), us_states.Reader))


if __name__ == "__main__":
    unittest.main()
