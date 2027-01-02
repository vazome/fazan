"""Statutes of US states, on small invented sections in the form of each source: what a day proves, and what stops a wrong answer."""
from __future__ import annotations

import contextlib
from datetime import datetime
import io
import json
import logging
import os
from pathlib import Path
import re
import struct
import unittest
from unittest import mock
from urllib.parse import parse_qsl, quote, urlsplit
import zipfile

import httpx

from fazan import _http, law, passages, recheck, us_states, us_states_mo, us_states_mt, us_states_ny, us_states_ok, us_states_vt, us_states_wv
from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan._law import _iso_date
from fazan.act import recognise
from fazan.applicable import gap_id
from fazan.passages import RULES
from fazan.pdfium import UNSURE
from fazan.us_states_table import STATES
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

    def refused(self, code: int, *args: str) -> str:
        """What a command that ends the run with this code tells the person."""
        err = io.StringIO()
        with mock.patch("sys.argv", ["law", self.code, *args]), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as stop:
            law.main()
        self.assertEqual(stop.exception.code, code, err.getvalue())
        return err.getvalue()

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
            ("us-fl/83.57", "us-fl/83", "/83.57"), ("us-fl/83", "us-fl/83", ""), ("Fla. Stat. § 83.57(3)", "us-fl/83", "/83.57"), ("section 83.57(3), Florida Statutes", "us-fl/83", "/83.57"),
            ("68 Pa.C.S. § 5105", "us-pa/68", "/5105"), ("42 Pa. Cons. Stat. § 62A03", "us-pa/42", "/62A03"), ("us-pa/18/2709.1", "us-pa/18", "/2709.1"),
            ("Iowa Code § 562A.12(3)(a)", "us-ia/562A", "/562A.12"), ("Iowa Code Ann. § 92.7", "us-ia/92", "/92.7"), ("us-ia/562a.12", "us-ia/562A", "/562A.12"), ("us-ia/92", "us-ia/92", ""),
            ("Ind. Code § 22-2-2-4(b)", "us-in/22", "/22-2-2-4"), ("IC 7.1-5-7-8", "us-in/7.1", "/7.1-5-7-8"), ("I.C. § 22-2-18.1-2", "us-in/22", "/22-2-18.1-2"), ("us-in/22/22-2-2-10.5", "us-in/22", "/22-2-2-10.5"),
            ("Conn. Gen. Stat. § 47a-21(b)", "us-ct/47a", "/47a-21"), ("C.G.S. § 31-58", "us-ct/31", "/31-58"), ("us-ct/42A-2-302", "us-ct/42a", "/42a-2-302"), ("us-ct/47a", "us-ct/47a", ""),
            ("Cal. Civ. Code § 1950.5(c)", "us-ca/CIV", "/1950.5"), ("Cal. Code Civ. Proc. § 1161", "us-ca/CCP", "/1161"), ("us-ca/pen/273A", "us-ca/PEN", "/273a"), ("California Government Code section 7920.000", "us-ca/GOV", "/7920.000"),
            ("us-mo/290/290.502", "us-mo/290", "/290.502"), ("Mo. Rev. Stat. § 290.502(3) (2016)", "us-mo/290", "/290.502"), ("§ 290.502, RSMo 2016", "us-mo/290", "/290.502"), ("RSMo Section 400.9a-101", "us-mo/400", "/400.9A-101"),
            ("us-ut/41-6A-502", "us-ut/41", "/41-6a-502"), ("Utah Code Ann. § 63g-2-103(1)(a) (2020)", "us-ut/63G", "/63G-2-103"), ("Utah Code Section 76-5-102.4", "us-ut/76", "/76-5-102.4"),
            ("D.C. Code § 32–1003(f)(2)", "us-dc/32", "/32-1003"), ("D.C. Official Code § 4-205.19k", "us-dc/4", "/4-205.19k"), ("us-dc/27a/27a-101", "us-dc/27A", "/27A-101"), ("us-dc/28:2a-101", "us-dc/28", "/28:2A-101"),
            ("Minn. Stat. § 504B.178, subd. 2", "us-mn/504B", "/504B.178"), ("Minnesota Statutes 2022, section 177.24, subdivision 1, paragraph (a)", "us-mn/177", "/177.24"), ("us-mn/336.2a-101", "us-mn/336", "/336.2A-101"),
            ("us-va/55.1-1204", "us-va/55.1", "/55.1-1204"), ("Va. Code Ann. § 18.2-308.2:1(A)", "us-va/18.2", "/18.2-308.2:1"), ("§ 8.9A-102 of the Code of Virginia", "us-va/8.9A", "/8.9A-102"),
            ("Md. Code Ann., Real Prop. § 8-203(b)", "us-md/GRP", "/8-203"), ("Md. Code, Lab. & Empl. § 3-413", "us-md/GLE", "/3-413"), ("Maryland Code, Health - General § 19-2A-01", "us-md/GHG", "/19-2A-01"),
            ("La. R.S. 14:19(A)", "us-la/RS", "/14:19"), ("La. Rev. Stat. Ann. § 9:3251", "us-la/RS", "/9:3251"), ("La. Civ. Code Ann. art. 2315.4", "us-la/CC", "/2315.4"), ("La. Code Civ. Proc. art. 1702", "us-la/CCP", "/1702"), ("La. C.Cr.P. art. 701", "us-la/CCRP", "/701"),
            ("S.C. Code Ann. § 27-40-210(1)", "us-sc/27", "/27-40-210"), ("us-sc/36-2A-101", "us-sc/36", "/36-2A-101"),
            ("26 M.R.S. § 664(1)", "us-me/26", "/664"), ("17-A M.R.S.A. § 207-A", "us-me/17-A", "/207-A"), ("Me. Rev. Stat. tit. 14, § 6033", "us-me/14", "/6033"), ("us-me/18-c/5-101", "us-me/18-C", "/5-101"),
            ("Mont. Code Ann. § 39-3-409(1)", "us-mt/39", "/39-3-409"), ("61-8-1002, MCA", "us-mt/61", "/61-8-1002"), ("MCA § 45-9-102", "us-mt/45", "/45-9-102"),
            ("21 V.S.A. § 384(a)", "us-vt/21", "/384"), ("Vt. Stat. Ann. tit. 9, § 4461a", "us-vt/9", "/4461a"), ("us-vt/32/5930II", "us-vt/32", "/5930ii"),
            ("N.Y. Penal Law § 125.25(1)", "us-ny/PEN", "/125.25"), ("N.Y. Real Prop. Law § 235-b (McKinney 2020)", "us-ny/RPP", "/235-B"), ("N.Y. Gen. Oblig. Law (McKinney) § 7-108", "us-ny/GOB", "/7-108"), ("New York Labor Law section 740", "us-ny/LAB", "/740"),
            ("N.Y. C.P.L.R. 3212(b)", "us-ny/CVP", "/3212"), ("CPLR § 3212", "us-ny/CVP", "/3212"), ("N.Y. U.C.C. Law § 2-314", "us-ny/UCC", "/2-314"), ("N.Y. Est. Powers & Trusts Law § 5-1.1-A", "us-ny/EPT", "/5-1.1-A"), ("us-ny/cns/a1s6", "us-ny/CNS", "/A1S6"), ("us-ny/rpp", "us-ny/RPP", ""),
            ("25 Del. C. § 5514(a)", "us-de/25", "/5514"), ("Del. Code Ann. tit. 11, § 1447A", "us-de/11", "/1447A"),
            ("K.S.A. 58-2550(b)", "us-ks/58", "/58-2550"), ("K.S.A. 2025 Supp. 79-32,110", "us-ks/79", "/79-32,110"), ("Kan. Stat. Ann. § 16a-1-101", "us-ks/16a", "/16a-1-101"), ("us-ks/74-99B01", "us-ks/74", "/74-99b01"), ("us-ks/16A", "us-ks/16a", ""),
            ("SDCL 43-32-24", "us-sd/43", "/43-32-24"), ("S.D. Codified Laws § 57A-2A-101(1)", "us-sd/57A", "/57A-2A-101"), ("SDCL § 60-11-3.1", "us-sd/60", "/60-11-3.1"), ("us-sd/57a", "us-sd/57A", ""),
            ("W. Va. Code § 17C-5A-1a(b)", "us-wv/17C", "/17C-5A-1a"), ("us-wv/11-13gg-3", "us-wv/11", "/11-13GG-3"), ("section 21-5C-2 of the West Virginia Code", "us-wv/21", "/21-5C-2"),
            ("41 O.S. § 115(B)", "us-ok/41", "/115"), ("12A O.S. 2021, § 2-314", "us-ok/12A", "/2-314"), ("Okla. Stat. tit. 47, § 11-902", "us-ok/47", "/11-902"), ("us-ok/40/1-202.1", "us-ok/40", "/1-202.1"),
        ):
            with self.subTest(said):
                named = recognise(said)
                self.assertEqual((named.jurisdiction, named.id, named.provision), (act.partition("/")[0], act, section))
                self.assertEqual(recognise(named.id + named.provision), named)

    def test_what_is_no_number_of_a_state(self) -> None:
        for said in ("Tex. Made Up Code § 1.001", "us-zz/PR/92.019", "92.019", "§ 92.019", "Property Code 92.019", "us/29/541", "68 P.S. § 250.512", "RSMo", "§ 41-6a-502", "290.502 (2016)", "I.C. § 18-4001", "N.Y. Made Up Law § 1", "Penal Law § 125.25", "2020 NY Slip Op 00999", "N.Y.C. Admin. Code § 27-2005"):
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


# ---------------- Florida ----------------


STATUTES = "https://www.flsenate.gov/Laws/Statutes"
LAWS = "https://laws.flrules.org"
HAY = "A stable shall give a horse hay once a day."
MORE_HAY = "A stable shall give a horse hay twice a day."


class Florida(StateCase):
    state = "us-fl"
    act = "us-fl/90"
    article = "90.12"
    newest = 2026

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch("fazan._law.pdf_text", lambda body, **_: body.decode())
        patch.start()
        self.addCleanup(patch.stop)
        self.acts("2020-5", "This act shall take effect July 1, 2020.")

    def edition(self, words: str | None, *years: int, history: str = "s. 1, ch. 95-3.", note: str = "", number: str = "90.12") -> None:
        """What the editions of these years have for a section; None: the page of the edition without it."""
        for year in years:
            section = f'''<div class="Section"><span class="SectionNumber">{number}&#x2003;</span><span class="Catchline"><span class="CatchlineText">Hay.</span><span class="EmDash">&#x2014;</span></span><span class="SectionBody"><div class="Subsection"><span class="Number">(1)&#x2003;</span><span class="Text">{words}</span></div></span><div class="History"><span class="HistoryTitle">History.</span><span class="EmDash">&#x2014;</span><span class="HistoryText">{history}</span></div>{f'<div class="Note"><span>Note.</span><span>&#x2014;</span><span>{note}</span></div>' if note else ''}</div>''' if words else ""
            self.site[f"{STATUTES}/{year}/{number}"] = f'<html><body><h2>\n {min(year, self.newest)} Florida Statutes </h2><div class="HighlightBlock">{section}</div></body></html>'.encode()

    def acts(self, key: str, *sections: str, signed: str = "Approved by the Governor June 2, 2020.") -> None:
        words = "\n".join(f"Section {n}. {x}" for n, x in enumerate(("Section 90.12, Florida Statutes, is amended to read: 90.12 Hay.", *sections), 1))
        self.site[f"{LAWS}/{key.replace('-', '/')}"] = f"CHAPTER {key}\nBe It Enacted by the Legislature of the State of Florida:\n{words}\n{signed}\n1\nCODING: Words stricken are deletions".encode()

    def changed(self) -> None:
        self.edition(HAY, 2018, 2019)
        self.edition(MORE_HAY, 2020, 2021, 2025, 2026, history="s. 1, ch. 95-3; s. 1, ch. 2020-5.")

    def test_the_act_tells_the_day_between_two_editions(self) -> None:
        self.changed()
        record, text = self.compare("2020-06-30", "2020-07-01")
        self.assertEqual((record["decision"], record["id"], record["article"], record["rules_found"]), ("choose", "us-fl/90", "§ 90.12", 1))
        self.assertIn(f"## In force on 20200630 (day1)\n\n### 90.12 — § 90.12: Hay [text of the act since 20200101]\n(1) {HAY}", text)
        self.assertIn(f"## In force on 20200701 (day2)\n\n### 90.12 — § 90.12: Hay [in force since 20200701]\n(1) {MORE_HAY}", text)
        self.assertEqual(self.gaps(record), "")
        rest = self.told(record) + f' "This act shall take effect July 1, 2020" [rule]({self.file(record)}#rule)'
        days = ("2020-06-30", "2020-07-01")
        self.assertEqual(self.check(f'"{HAY}" [§ 90.12]({self.file(record)}#day1). {rest}', *days), "passed ")
        self.assertTrue(self.check(f'"{MORE_HAY}" [§ 90.12]({self.file(record)}#day1). {rest}', *days).startswith("blocked"))
        self.assertTrue(self.check(f'"{HAY.replace("once", "twice")}" [§ 90.12]({self.file(record)}#day1). {rest}', *days).startswith("blocked"))

    def test_an_act_that_starts_when_it_becomes_a_law(self) -> None:
        self.changed()
        self.acts("2020-5", "This act shall take effect upon becoming a law.", signed="Approved by the Governor June 20, 2020.")
        self.assertIn("[in force since 20200620]", self.compare("2020-06-25")[1])
        self.acts("2020-5", "This act shall take effect July 1, 2020.", signed="Became a law without the Governor's approval July 9, 2020.")
        self.assertIn("[text of the act since 20200101]\n(1) " + HAY, self.run_law("text", "us-fl/90.12", "--as-of", "20200705")[1])  # it was not a law yet on the day it names

    def test_a_section_of_an_act_with_a_day_of_its_own(self) -> None:
        self.changed()
        other = "Except as otherwise expressly provided in this act, this act shall take effect July 1, 2020."
        self.acts("2020-5", other)
        self.assertEqual(self.compare("2020-07-05")[0]["decision"], "same")
        body = self.site[f"{LAWS}/2020/5"].replace(b"Section 1. Section 90.12", b"Section 1. Effective October 1, 2020, section 90.12")
        self.site[f"{LAWS}/2020/5"] = body
        self.assertIn("[text of the act since 20200101]\n(1) " + HAY, self.compare("2020-07-05")[1])

    def test_no_plain_day_leaves_the_words_open(self) -> None:
        self.changed()
        for clause in ("This act shall take effect July 1, 2020, except that section 1 shall take effect when a federal law is repealed.", "This act shall take effect on the same date that SB 7 does."):
            self.acts("2020-5", clause)
            record, text = self.compare("2020-09-01")
            self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
            self.assertNotIn(HAY, text.partition("20261225")[0])
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-fl/90.12", "--as-of", "20200901")
        del self.site[f"{LAWS}/2020/5"]
        self.assertEqual(self.compare("2020-09-01")[0]["decision"], "incomplete")

    def test_a_day_between_two_acts_of_one_year(self) -> None:
        self.changed()
        self.edition(MORE_HAY, 2020, history="s. 1, ch. 95-3; s. 1, ch. 2020-5; s. 1, ch. 2020-9.")
        self.acts("2020-9", "This act shall take effect October 1, 2020.")
        self.assertIn("with this day between", self.gaps(self.compare("2020-08-01")[0]))
        self.assertIn("[in force since 20201001]", self.run_law("text", "us-fl/90.12", "--as-of", "20201101")[1])

    def test_words_that_differ_without_an_act(self) -> None:
        self.edition(HAY, 2019)
        self.edition(MORE_HAY, 2020, 2025, 2026)
        self.assertIn("names no act", self.gaps(self.compare("2020-08-01")[0]))

    def test_not_yet_gone_and_never_there(self) -> None:
        self.edition(None, 2009, 2010, 2019, 2025, 2026)
        self.edition(MORE_HAY, 2020, 2021, history="s. 1, ch. 2020-5.")
        record, _ = self.compare("2010-05-05", "2020-08-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "today": "not_in_force"})
        self.assertIn("NOT YET IN FORCE on this date: it starts on 20200701", self.run_law("text", "us-fl/90.12", "--as-of", "20200301")[1])
        self.edition(None, 2025, 2026, number="90.13")
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-fl/90.13")

    def test_an_edition_that_is_not_out_or_a_broken_page(self) -> None:
        self.newest = 2025
        self.edition(HAY, 2024, 2025, 2026)
        record, _ = self.compare("2025-03-01")
        self.assertIn("the edition of 2026 is not out", self.gaps(record))
        self.assertIsNone(self.run_law("text", "us-fl/90.12")[0]["unmerged_changes"])
        self.assertEqual(self.compare("2026-08-01")[0]["decision"], "incomplete")
        self.site[f"{STATUTES}/2025/90.12"] = b"<html><body><h1>Just a moment</h1></body></html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-fl/90.12")

    def test_the_older_editions_have_another_form(self) -> None:
        self.edition(HAY.replace("a horse", "a horse’s foal"), 2010)
        page = f'<html><body><h2>2009 Florida Statutes </h2><div class="HighlightBlock"><HTML><HEAD><TITLE>Section 90.12</TITLE></HEAD><P><B>90.12&nbsp; Hay.</B>--{HAY.replace("a horse", "a horse&#39;s foal")}<P>(2)&nbsp;Hay is dry.<SMALL><P><B>History.</B>--s. 1, ch. 95-3.</SMALL></div></body></html>'
        self.site[f"{STATUTES}/2009/90.12"] = page.encode()
        self.site[f"{STATUTES}/2008/90.12"] = page.replace("2009", "2008").encode()
        _, text = self.run_law("text", "us-fl/90.12", "--as-of", "20090505")
        self.assertIn("### 90.12 — § 90.12: Hay [text of the act since 20090101]\nA stable shall give a horse\'s foal hay once a day.\n(2) Hay is dry.\n\n> [Florida note, not law] History. s. 1, ch. 95-3.", text)

    def test_notes_and_ends_are_told(self) -> None:
        self.edition(HAY + " This section expires July 1, 2024.", 2025, 2026, note="Section 9, ch. 2020-5, provides that this section applies to horses bought after 2020.")
        gaps = "\n".join(self.run_law("text", "us-fl/90.12")[0]["gaps"])
        self.assertIn("applies to horses bought after 2020", gaps)
        self.assertIn("expires July 1, 2024", gaps)

    def test_search(self) -> None:
        row = '<table id="clickableRows"><tr><th>Chapter</th></tr><tr><td><a href="/Laws/Statutes/2026/90.12">90.12</a></td><td>Hay.</td></tr></table>'
        self.site[f"{STATUTES}/2026?query=%22a%20horse%22"] = f"<html><h2>2026 Florida Statutes</h2>{row}</html>".encode()
        self.assertEqual(self.search("a horse"), [{"id": "us-fl/90.12", "title": "Fla. Stat. § 90.12: Hay", "citation_url": f"{STATUTES}/2026/90.12"}])
        for asked in ("%22zebra%22", "zebra"):
            self.site[f"{STATUTES}/2026?query={asked}"] = b"<html><h2>2026 Florida Statutes</h2></html>"
        self.stops(EXIT_NOT_FOUND, self.search, "zebra")
        self.stops(EXIT_USAGE, self.run_law, "text", "us-fl/90", "--article", "83.57")


# ---------------- Pennsylvania ----------------


PA = "https://www.palegis.us/statutes/"
WATER = "Each stall shall have water."


class Pennsylvania(StateCase):
    state = "us-pa"
    act = "us-pa/3"
    article = "2105"

    def at(self, chapter: str, section: str = "", subsection: str = "0") -> str:
        return f"{PA}consolidated/view-statute?iFrame=true&txtType=HTM&ttl=3&div=0&chpt={chapter}" + (f"&sctn={section}&subsctn={subsection}" if section else "")

    def page(self, history: str = "", *notes: str, words: str = WATER, title: str = "Water", number: str = "2105") -> None:
        end = f'<div class="Comment">3c{number}v</div><p>{history}</p>' + "".join(f"<p>{n}</p>" for n in notes) if history or notes else ""
        body = f"<p><b>(a) &nbsp;Rule.--</b>{words}</p>" * bool(words)
        self.site[self.at("21", "5")] = f'<html><body><div class="BodyContainer"><div class="Comment">3c{number}s</div><p><b>&#167; {number}. &nbsp;{title}.</b></p>{body}{end}</div></body></html>'.encode()

    def act_page(self, year: str, number: str, *sections: str) -> None:
        text = "".join(f"<p>Section {n}. {x}</p>" for n, x in enumerate(sections, 1))
        self.site[f"{PA}unconsolidated/law-information/view-statute?iFrame=true&txtType=HTM&SessYr={year}&ActNum={number}.&SessInd=0"] = f'<html><body><div class="BodyContainer"><p>AN ACT</p>{text}<p>APPROVED--The 1st day of March, A.D. {year}.</p></div></body></html>'.encode()

    def test_the_words_are_proven_back_to_the_last_change(self) -> None:
        self.page("(Mar. 1, 2010, P.L.10, No.4, eff. imd.; Mar. 1, 2020, P.L.50, No.7, eff. 60 days)", "<b>2020 Amendment.</b> Act 7 amended subsec. (a).", "<b>2010 Amendment.</b> Act 4 added section 2105.")
        self.act_page("2020", "0007", "Section 2105 of Title 3 is amended to read: § 2105. Water.", "The amendment of 3 Pa.C.S. § 2105 shall apply to stalls built after the effective date of this section.", "This act shall take effect in 60 days.")
        record, text = self.compare("2009-01-01", "2015-01-01", "2021-01-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"})
        self.assertEqual((record["decision"], record["rules_found"]), ("incomplete", 2))
        self.assertIn("Act 7 of 2020 (in effect from 2020-04-30): Act 7 amended subsec. (a)", self.gaps(record))
        self.assertIn(f"### 2105 — § 2105: Water [in force since 20200430]\n(a) Rule.--{WATER}", text)
        self.assertNotIn(WATER, text.partition("## In force on 20210101")[0])
        record, _ = self.compare("2021-01-01")
        rest = self.told(record)
        self.assertEqual(self.check(f'"{WATER}" [§ 2105]({self.file(record)}#day1). {rest}', "2021-01-01"), "passed ")
        self.assertTrue(self.check(f'"{WATER.replace("water", "hay")}" [§ 2105]({self.file(record)}#day1). {rest}', "2021-01-01").startswith("blocked"))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-pa/3/2105", "--as-of", "20150101")

    def test_a_change_that_has_not_started(self) -> None:
        self.page("(Mar. 1, 2010, P.L.10, No.4, eff. imd.; Oct. 1, 2026, P.L.50, No.7, eff. 16 months)")
        record, text = self.compare("2015-01-01")
        self.assertEqual((record["decision"], record["act_status"]["today"]), ("incomplete", "unknown"))
        self.assertNotIn(WATER, text)

    def test_a_start_that_the_history_leaves_out(self) -> None:
        self.page("(Mar. 1, 2010, P.L.10, No.4, eff. imd.; Mar. 1, 2025, P.L.50, No.7)")
        self.assertEqual(self.compare("2026-01-01")[0]["decision"], "incomplete")
        self.page("(Mar. 1, 2010, P.L.10, No.4; Mar. 1, 2012, P.L.50, No.7, eff. imd.)")
        self.assertIn("no day for the start of Act 4 of 2010", self.gaps(self.compare("2026-01-01")[0]))

    def test_a_day_beside_a_start_counted_here(self) -> None:
        self.page("(Mar. 1, 2010, P.L.10, No.4, eff. 60 days)")
        self.assertIn("count it again", self.gaps(self.compare("2010-05-01")[0]))
        self.assertNotIn("count it again", self.gaps(self.compare("2010-05-03")[0]))

    def test_a_section_as_old_as_its_chapter(self) -> None:
        self.page("", "Cross References. Section 2105 is referred to in section 2106 of this title.")
        self.site[self.at("21")] = b'<html><div class="BodyContainer"><p>Enactment. Chapter 21 was added December 19, 1996, P.L.1336, No.180, effective in 45 days.</p></div></html>'
        record, text = self.compare("1997-02-01", "1998-01-01")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"]), ("not_yet_in_force", "in_force"))
        self.assertIn("[in force since 19970202]", text)
        self.site[self.at("21")] = b'<html><div class="BodyContainer"><p>CHAPTER 21</p></div></html>'
        self.assertEqual(self.compare("1998-01-01")[0]["decision"], "incomplete")

    def test_repealed_missing_and_broken(self) -> None:
        self.page("(Mar. 1, 2020, P.L.50, No.7, eff. imd.)", "2020 Repeal. Act 7 repealed section 2105.", words="", title="Water (Repealed)")
        record, text = self.run_law("text", "us-pa/3/2105", "--as-of", "20210101")
        self.assertEqual(record["act_status"], "not_in_force")
        self.assertIn("NOT IN FORCE on this date: repealed or taken out from 20200301", text)
        self.site[self.at("21", "5")] = b"<html><body><p>The document you have requested could not be found.</p></body></html>"
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-pa/3/2105")
        self.site[self.at("21", "5")] = b"<html><body><p>Maintenance</p></body></html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-pa/3/2105")
        self.page("(Mar. 1, 2020, P.L.50, No.7, eff. imd.)", number="2106")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-pa/3/2105")

    def test_a_ruling_told_by_a_note_is_an_open_point(self) -> None:
        self.page("(Mar. 1, 2010, P.L.10, No.4, eff. imd.)", "2012 Unconstitutionality. Act 4 of 2010 was declared unconstitutional. Hay v. Barn, 1 A.3d 1.")
        self.assertIn("speaks of a ruling", self.gaps(self.compare("2015-01-01")[0]))

    def test_the_place_of_a_section(self) -> None:
        for number, place in (("106", ("1", "6", "0")), ("2709.1", ("27", "9", "1")), ("62A03", ("62A", "3", "0")), ("9799.10", ("97", "99", "10"))):
            held = us_states._reader(us_states.STATES["us-pa"])(us_states.STATES["us-pa"], "42", number).place
            self.assertEqual((held["chpt"], held["sctn"], held["subsctn"]), place)

    def test_search(self) -> None:
        link = '<a href="/statutes/consolidated/view-statute?txtType=HTM&ttl=3">Section 2105.0 - Title 3 - AGRICULTURE</a>'
        self.site[f"{PA}consolidated/keyword-search-results?keywords=%22water%22"] = f"<p>Your search within consolidated statutes returned 1 results</p>{link}{link}".encode()
        self.assertEqual([(r["id"], r["title"]) for r in self.search("water")], [("us-pa/3/2105", "3 Pa.C.S. § 2105 (Agriculture)")])


# ---------------- California ----------------


DOWNLOADS = "https://downloads.leginfo.legislature.ca.gov/"
STALL = "A stall shall measure ten feet."
WIDE = "A stall shall measure twelve feet."


class California(StateCase):
    """The archives are real zip files made here; the site answers with the part asked for."""

    state = "us-ca"
    act = "us-ca/CIV"
    article = "77.5"
    seen = {2021: "2022-09-20", 2023: "2024-09-28", 2025: "2026-10-02", 2027: "2026-12-05"}

    def setUp(self) -> None:
        super().setUp()
        self.spans: list[tuple[int | None, int]] = []
        self.zips: dict[str, bytes] = {}
        self.site[DOWNLOADS] = "".join(f'<a href="pubinfo_{y}.zip">pubinfo_{y}.zip</a>' for y in (2009, *self.seen)).encode()
        self.archives({}, {}, {}, {})

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        if (body := self.zips.get(url)) is None:
            return super().get(url, **how)
        first, last = how["span"]
        self.spans.append((first, last))
        self.asked.append(url)
        start, end = (max(len(body) - last, 0), len(body) - 1) if first is None else (first, min(last, len(body) - 1))
        return 206, body[start : end + 1], {RETRIEVED_AT: "2026-12-25T00:00:00Z", "content-range": f"bytes {start}-{end}/{len(body)}", "last-modified": "x"}, url

    def archives(self, *held: dict[str, tuple[str, str]]) -> None:
        """For each archive: version id -> (the history of the text, its words)."""
        for (year, seen), rows in zip(self.seen.items(), held):
            lines, files = [], {}
            for n, (version, (history, words)) in enumerate([("id_other", ("Enacted 1872.", "Other.")), *rows.items()]):
                number = "1." if version == "id_other" else "77.5."
                act = re.search(r"Stats\. (\d{4}), Ch\. (\d+)(?!.*Stats)", history)
                cells = [f"`{version}`", "`CIV`", f"`{number}`", *((f"`{act[1]}`", f"`{act[2]}`") if act else ("NULL", "NULL")), "NULL", "NULL", f"`{version}`", *["NULL"] * 5, f"`{history}`", f"LAW_SECTION_TBL_{n}.lob", "`Y`", "`LEG`", f"{seen} 01:00:00"]
                lines.append("\t".join(cells))
                files[f"LAW_SECTION_TBL_{n}.lob"] = f'<caml:Content xmlns:caml="http://lc.ca.gov/x#"><p>(a)<span class="EnSpace"/>{words}</p></caml:Content>'
            made = io.BytesIO()
            with zipfile.ZipFile(made, "w", zipfile.ZIP_DEFLATED) as z:
                heading = "`CIV`\t`1.`" + "\tNULL" * 4 + "\t`CHAPTER 2. Stalls and Stables [70. - 79.]`\t`Y`\t`LEG`\t2026-12-05 01:00:05\t1\t1\t1\t`1`\t`Y`\t`x`\tNULL\tNULL\tNULL"
                for name, words in {"LAW_SECTION_TBL.dat": "\n".join(lines) + "\n", "LAW_TOC_TBL.dat": heading, **files}.items():
                    z.writestr(name, words)
            self.zips[f"{DOWNLOADS}pubinfo_{year}.zip"] = made.getvalue()

    OLD = {"id_1": ("Added by Stats. 2010, Ch. 5, Sec. 1.   (AB 9)   Effective January 1, 2011.", STALL)}
    NEW = {"id_3": ("Amended by Stats. 2025, Ch. 340, Sec. 1.   (AB 414)   Effective January 1, 2026.", WIDE)}

    def test_a_text_between_two_archives_is_not_proven(self) -> None:
        self.archives(self.OLD, self.OLD, self.NEW, self.NEW)
        record, text = self.compare("2024-08-01", "2025-06-01", "2026-02-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"})
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn(f"## In force on 20240801 (day1)\n\n### 77.5 — § 77.5 [in force since 20110101]\n(a) {STALL}", text)
        self.assertIn("[in force since 20260101]\n(a) " + WIDE, text)
        self.assertNotRegex(text.partition("## In force on 20250601")[2].partition("## In force on")[0], "feet")
        self.assertIn("a text that began on 2026-01-01, and the archive of the session 2023 knows the law up to 2024-09-28", self.gaps(record))
        self.assertIn("bill_id=202520260AB414", self.gaps(record))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ca/CIV/77.5", "--as-of", "20250601")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ca/CIV/77.5", "--as-of", "20241001")  # after the last look into the code

    def test_words_and_days_are_checked(self) -> None:
        self.archives(self.OLD, self.OLD, self.NEW, self.NEW)
        record, _ = self.compare("2024-08-01")
        self.assertEqual(record["decision"], "choose")
        rest, file = self.told(record), self.file(record)
        self.assertEqual(self.check(f'"{STALL}" [§ 77.5]({file}#day1). {rest}', "2024-08-01"), "passed ")
        self.assertTrue(self.check(f'"{WIDE}" [§ 77.5]({file}#day1). {rest}', "2024-08-01").startswith("blocked"))
        self.assertTrue(self.check(f'"{STALL.replace("ten", "nine")}" [§ 77.5]({file}#day1). {rest}', "2024-08-01").startswith("blocked"))

    def test_one_archive_proves_a_text_that_never_changed(self) -> None:
        self.archives({}, {}, {}, self.OLD)
        self.assertEqual(self.compare("2012-05-05", "2020-01-01")[0]["decision"], "same")
        self.assertEqual({a for a in self.asked if a.endswith(".zip")}, {f"{DOWNLOADS}pubinfo_2027.zip"})

    def test_effective_and_operative_are_two_days(self) -> None:
        text = {"id_2": ("Repealed (in Sec. 1) and added by Stats. 2023, Ch. 733, Sec. 2.   (AB 12)   Effective January 1, 2024.   Operative July 1, 2024, by its own provisions.", WIDE)}
        self.archives(self.OLD, text, text, text)
        self.assertIn("[in force since 20240701]", self.compare("2024-08-01")[1])
        self.assertEqual(self.compare("2024-03-01")[0]["act_status"]["day1"], "unknown")

    def test_two_texts_side_by_side_and_one_to_come(self) -> None:
        both = {
            "id_5": ("Amended by Stats. 2025, Ch. 9, Sec. 1.   (AB 1)   Effective January 1, 2026.   Repealed as of January 1, 2027, by its own provisions.   See later operative version added by Sec. 2 of Stats. 2025, Ch. 9.", STALL),
            "id_6": ("Repealed (in Sec. 1) and added by Stats. 2025, Ch. 9, Sec. 2.   (AB 1)   Effective January 1, 2026.   Operative January 1, 2027, by its own provisions.", WIDE),
        }
        self.archives({}, {}, both, both)
        _, text = self.run_law("text", "us-ca/CIV/77.5")
        self.assertIn(STALL, text)
        self.assertNotIn(WIDE, text)
        both["id_6"] = (both["id_6"][0].replace("January 1, 2027", "March 1, 2026"), WIDE)
        self.archives({}, {}, both, both)
        self.assertIn("more than one text", self.gaps(self.compare("2026-05-01")[0]))

    def test_a_condition_for_the_start_or_the_end(self) -> None:
        self.archives({}, {}, {}, {"id_7": ("Added by Stats. 2020, Ch. 9, Sec. 1.   (AB 1)   Effective January 1, 2021.   Conditionally operative pursuant to Section 78.", STALL)})
        self.assertEqual(self.compare("2026-11-01")[0]["decision"], "incomplete")
        self.archives({}, {}, {}, {"id_7": ("Added by Stats. 2020, Ch. 9, Sec. 1.   (AB 1)   Effective January 1, 2021.   Conditionally inoperative as provided in Section 78.", STALL)})
        self.assertIn("a condition for its end", self.gaps(self.compare("2026-11-01")[0]))

    def test_an_old_text_without_a_day(self) -> None:
        self.archives({}, {}, {}, {"id_8": ("Added by Stats. 1957, Ch. 1019.", STALL)})
        self.assertIn("[text of the act since 19590101]", self.compare("1990-01-01")[1])
        self.assertEqual(self.compare("1958-01-01")[0]["act_status"]["day1"], "unknown")

    def test_before_the_first_archive_absence_proves_nothing(self) -> None:
        self.seen = {2011: "2012-10-02", **self.seen}
        self.site[DOWNLOADS] += b'<a href="pubinfo_2011.zip">'
        self.archives({}, {}, self.OLD, self.OLD, self.OLD)
        self.assertEqual(self.compare("2005-01-01")[0]["act_status"]["day1"], "unknown")

    def test_not_yet_over_and_never_there(self) -> None:
        added = {"id_9": ("Added by Stats. 2023, Ch. 4, Sec. 1.   (AB 3)   Effective January 1, 2024.   Repealed as of January 1, 2026, by its own provisions.", STALL)}
        self.archives({}, added, {}, {})
        record, _ = self.compare("2023-05-05", "2024-05-05", "2026-05-05")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "day3": "not_in_force", "today": "not_in_force"})
        self.archives({}, self.OLD, {}, {})
        self.assertIn("do not tell the day of its repeal", self.gaps(self.compare("2025-06-01")[0]))
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-ca/CIV/77.6")

    def test_the_age_of_the_newest_archive(self) -> None:
        self.archives({}, {}, {}, self.NEW)
        record, _ = self.run_law("text", "us-ca/CIV/77.5")
        self.assertEqual(record["unmerged_changes"], [])
        self.assertIn("as of 2026-12-05", "".join(record["gaps"]))
        with mock.patch.dict(self.seen, {2027: "2026-09-01"}):
            self.archives({}, {}, {}, self.NEW)
        self.assertIsNone(self.run_law("text", "us-ca/CIV/77.5")[0]["unmerged_changes"])

    def test_a_broken_archive_is_a_failure(self) -> None:
        self.archives({}, {}, {}, self.NEW)
        url = f"{DOWNLOADS}pubinfo_2027.zip"
        whole = self.zips[url]
        self.zips[url] = whole.replace(b"PK\x03\x04", b"PK\x03\x05")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ca/CIV/77.5")
        self.zips[url] = whole.replace(b"PK\x05\x06", b"PK\x05\x05")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ca/CIV/77.5")
        self.site[DOWNLOADS] = b"<html>Maintenance</html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ca/CIV/77.5")

    def test_more_files_than_a_plain_zip_can_count(self) -> None:
        self.archives({}, {}, {}, self.NEW)
        url = f"{DOWNLOADS}pubinfo_2027.zip"
        body = self.zips[url]
        end = body.rfind(b"PK\x05\x06")
        length, start = struct.unpack("<2L", body[end + 12 : end + 20])
        more = struct.pack("<4sQ2H2L4Q", b"PK\x06\x06", 44, 45, 45, 0, 0, 70000, 70000, length, start) + struct.pack("<4sLQL", b"PK\x06\x07", 0, end, 1)
        self.zips[url] = body[:end] + more + body[end : end + 8] + b"\xff" * 12 + body[end + 20 :]
        self.assertIn(WIDE, self.run_law("text", "us-ca/CIV/77.5")[1])

    def test_only_parts_are_fetched_and_never_the_site_for_readers(self) -> None:
        self.archives(self.OLD, self.OLD, self.NEW, self.NEW)
        self.compare("2024-08-01", "2025-06-01")
        self.assertTrue(all(last - (first or 0) <= 12 << 20 for first, last in self.spans))
        self.assertFalse([a for a in self.asked if "//leginfo" in a])

    def test_search_finds_chapters(self) -> None:
        self.assertEqual([(r["id"], r["title"]) for r in self.search("stables stalls")], [("us-ca/CIV/70", "California Civil Code, CHAPTER 2. Stalls and Stables (sections 70 to 79)")])
        self.stops(EXIT_NOT_FOUND, self.search, "zebra")


# ---------------- Missouri ----------------


REVISOR = "https://revisor.mo.gov/main/"
OATS = "A stable shall give a horse one measure of oats a day."
MORE_OATS = "A stable shall give a horse two measures of oats a day."


class Missouri(StateCase):
    state = "us-mo"
    act = "us-mo/290"
    article = "290.910"

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.dict(us_states_mo.FEWEST, {us_states_mo.ACTIVE: 2, us_states_mo.GONE: 1})
        patch.start()
        self.addCleanup(patch.stop)
        self.lists()
        self.versions(
            ("8/28/2020", "", "30", MORE_OATS, "(L. 1995 H.B. 5 § 2, A.L. 2020 S.B. 7)"),
            ("8/28/1995", "8/28/2020", "10", OATS, "(L. 1995 H.B. 5 § 2)"),
        )

    def lists(self, *gone: str, active: tuple[str, ...] = ("290.910\tOats of a horse.\t8/28/2020", "290.911\tWater — oats soaked, when.\t8/28/1995")) -> None:
        self.site[us_states_mo.ACTIVE] = "\r\n".join(("\ufeffAs of 12/25/2026 1:00:00 PM", "RSMo", *active)).encode()
        self.site[us_states_mo.GONE] = "\r\n".join(("As of 12/25/2026 1:00:00 PM", "Repealers and Transfers", "Repealers (list is incomplete)", "1.002\t(Repealed L. 1975 H.B. 1)\t9/28/1975", *gone)).encode()

    def versions(self, *held: tuple[str, ...], number: str = "290.910", table: bool = True, flag: str = "") -> None:
        """(first day, last day, number of the version, words, notes ...), the newest first, which is the one shown unasked."""
        rows = "".join(f'<tr><td><a href="/main/PageSelect.aspx?section={number}&amp;bid={bid}">{number}</a></td><td>{begins}</td><td>{ends}</td><td></td><td></td></tr>' for begins, ends, bid, *_ in held)
        every = f'<hr><table><tr><th colspan="5"> - All versions</th></tr><tr><td></td><td>Effective</td><td>End</td><td></td><td></td></tr>{rows}</table>' if table else ""
        for n, (begins, _, bid, words, *notes) in enumerate(held):
            day = datetime.strptime(begins, "%m/%d/%Y").strftime("%d %b %Y")
            text = f'<span class="bold"> {number}. {words}</span>' if words.startswith("(") else f'<p class="norm"> <span class="bold"> *{number}.<span> </span>Oats of a horse. — </span>{words}</p>'
            foot = "".join(f'<p class="norm">{x}</p>' for x in notes)
            page = f'''<html><body><a id="barw" href="/main/PrevSection.aspx?section={number}&amp;bid={bid}">&lt;</a><span id="effdt">Effective - {day}, 2 histories<span>{flag}</span></span>
<div class="norm" title="">{text}<div class="foot"><p title="Footnotes follow">\u00ad\u00ad--------</p>{foot}</div></div>{every}<p>©Missouri Legislature</p></body></html>'''.encode()
            address = f"{REVISOR}OneSection.aspx?section={number}"
            self.site[f"{address}&bid={bid}"] = page
            if n == 0:
                self.site[address] = page

    def test_two_versions_with_their_days(self) -> None:
        record, text = self.compare("2020-08-27", "2020-08-28")
        self.assertEqual((record["decision"], record["id"], record["article"]), ("choose", "us-mo/290", "§ 290.910"))
        self.assertIn(f"### 290.910 — § 290.910: Oats of a horse [in force since 19950828]\n{OATS}\n\n> [Missouri note, not law] (L. 1995 H.B. 5 § 2)", text)
        self.assertIn(f"[in force since 20200828]\n{MORE_OATS}", text)
        self.assertIn("could not be read here: L. 2020 S.B. 7, in effect from 2020-08-28 (https://revisor.mo.gov/main/Info.aspx?doc=2020SessionLaws.pdf)", self.gaps(record))
        rest, days = self.told(record), ("2020-08-27", "2020-08-28")
        self.assertEqual(self.check(f'"{OATS}" [§ 290.910]({self.file(record)}#day1). {rest}', *days), "passed ")
        self.assertTrue(self.check(f'"{OATS}" [§ 290.910]({self.file(record)}#day2). {rest}', *days).startswith("blocked"))
        self.assertTrue(self.check(f'"{OATS.replace("one", "six")}" [§ 290.910]({self.file(record)}#day1). {rest}', *days).startswith("blocked"))

    def test_a_text_can_be_quoted_for_its_day(self) -> None:
        record, text = self.run_law("text", "§ 290.910, RSMo", "--as-of", "20000101")
        self.assertEqual((record["act_status"], record["unmerged_changes"], record["version_or_as_of"]), ("in_force", [], "20000101"))
        rest = self.told(self.compare("2000-01-01")[0])
        self.assertEqual(self.check(f'"{OATS}" [§ 290.910]({self.file(record)}#day1). {rest}', "2000-01-01"), "passed ")

    def test_the_page_no_fishing_proves_nothing(self) -> None:
        fishing = b"<html><body>Are you double clicking links? NO FISHING!</body></html>"
        self.assertIn("too many requests", us_states_mo._bad_page(fishing))  # so that it is never kept in the cache either
        self.site[f"{REVISOR}OneSection.aspx?section=290.910"] = fishing
        self.assertIn("NO FISHING", self.refused(EXIT_UPSTREAM, "text", "us-mo/290.910"))
        self.setUp()
        self.site[us_states_mo.ACTIVE] = fishing
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-mo/290.999")

    def test_a_section_in_no_list_is_not_asked_for(self) -> None:
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-mo/290.999")
        self.assertFalse([a for a in self.asked if "OneSection" in a])
        for cut in ("As of 12/25/2026\r\nRSMo\r\n1.010\tLaw.\t8/28/1939", "<html>Sorry</html>"):
            self.site[us_states_mo.ACTIVE] = cut.encode()
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-mo/290.999")

    def test_repealed_moved_and_not_there_yet(self) -> None:
        self.lists("290.920\t(Repealed L. 2025 H.B. 9, et al.)\t8/28/2025", "290.930\t(Transferred 1994; now 643.263)\t8/28/1994")
        self.versions(("8/28/2025", "8/28/2025", "41", "(Repealed L. 2025 H.B. 9, et al.)"), ("11/5/2024", "8/28/2025", "40", OATS, "(L. 2024 Adopted by Initiative, Proposition A, November 5, 2024)"), number="290.920")
        record, text = self.compare("2024-11-04", "2024-11-05", article="290.920")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "today": "not_in_force"})
        self.assertIn("[NOT IN FORCE on this date: Repealed L. 2025 H.B. 9, et al., from 2025-08-28]\n[no words on this date]", text)
        self.assertIn("NOT YET IN FORCE on this date: the code has it from 20241105", text)
        self.versions(("8/28/1994", "", "50", "(Transferred 1994; now 643.263)"), number="290.930", table=False)
        self.assertIn("Transferred 1994; now 643.263, from 1994-08-28", self.run_law("text", "us-mo/290.930")[1])
        self.assertIn("words before are missing", self.refused(EXIT_UPSTREAM, "text", "us-mo/290.930", "--as-of", "19900101"))

    def test_missing_old_versions(self) -> None:
        """The Revisor says that some are missing: what the history names must fit the versions."""
        self.versions(("8/28/2020", "", "30", MORE_OATS, "(L. 1985 H.B. 1, A.L. 1995 H.B. 5, A.L. 2007 S.B. 3, A.L. 2020 S.B. 7)"), ("8/28/1995", "8/28/2020", "10", OATS, "(L. 1985 H.B. 1, A.L. 1995 H.B. 5)"))
        record, text = self.compare("2000-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("names acts that fit no version (L. 2007 S.B. 3)", self.gaps(record))
        self.assertNotIn(OATS, text)
        self.assertIn("its history names older law", self.refused(EXIT_UPSTREAM, "text", "us-mo/290.910", "--as-of", "19900101"))
        self.versions(("8/28/2020", "", "30", MORE_OATS, "(L. 1995 H.B. 5, A.L. 2020 S.B. 7)"), ("8/28/1995", "8/28/2010", "10", OATS, "(L. 1995 H.B. 5)"))
        self.assertIn("older and newer ones", self.refused(EXIT_UPSTREAM, "text", "us-mo/290.910", "--as-of", "20150101"))
        self.versions(("8/28/1995", "", "10", OATS, "(L. 1995 H.B. 5, A.L. 2020 S.B. 7)"))
        self.assertIn("fit no version", self.refused(EXIT_UPSTREAM, "text", "us-mo/290.910"))

    def test_an_act_whose_name_was_edited_is_no_missing_version(self) -> None:
        self.versions(
            ("11/5/2024", "", "30", MORE_OATS, "(L. 2018 Amended by Initiative, Proposition B, November 6, 2018, A.L. 2024 Amended by Initiative, Proposition A, November 5, 2024)"),
            ("11/6/2018", "11/5/2024", "10", OATS, "(L. 2018 Adopted by Initiative, Proposition B, November 6, 2018)"),
        )
        record, text = self.compare("2020-01-01")
        self.assertIn(OATS, text)
        self.assertEqual(self.gaps(record).count("Proposition B"), 1)

    def test_the_days_before_1940(self) -> None:
        self.versions(("8/28/1939", "", "10", OATS, "(RSMo 1939 § 14736)"), table=False)
        self.assertIn("[text of the act since 19400101]\n" + OATS, self.run_law("text", "us-mo/290.910", "--as-of", "19500101")[1])
        self.assertIn("before 1940 may be wrong", self.refused(EXIT_UPSTREAM, "text", "us-mo/290.910", "--as-of", "19391001"))

    def test_an_end_told_only_by_a_note(self) -> None:
        self.versions(("8/28/2017", "", "10", OATS, "(L. 2017 S.B. 160)", "Expires 1-15-23"))
        self.assertIn(OATS, self.run_law("text", "us-mo/290.910", "--as-of", "20230114")[1])
        self.assertIn("speaks of an end", " ".join(self.run_law("text", "us-mo/290.910", "--as-of", "20230115")[0]["gaps"]))
        record, text = self.run_law("text", "us-mo/290.910", "--as-of", "20230116")
        self.assertEqual(record["act_status"], "not_in_force")
        self.assertNotIn(OATS, text)
        self.versions(("8/28/2017", "", "10", OATS, "(L. 2017 S.B. 160)", "Contingent expiration date, see § 290.999"))
        self.assertIn("speaks of an end or a condition", " ".join(self.run_law("text", "us-mo/290.910")[0]["gaps"]))

    def test_a_start_that_waits_for_a_condition(self) -> None:
        self.versions(("1/1/2099", "", "10", OATS, "(L. 2025 H.B. 1)"), table=False, flag=" (date is placeholder, see FAQ)")
        record, text = self.run_law("text", "us-mo/290.910")
        self.assertEqual(record["act_status"], "not_yet_in_force")
        self.assertIn("waits for a condition", text)
        self.assertNotIn(OATS, text)

    def test_two_texts_with_one_number(self) -> None:
        self.versions(("7/1/2027", "", "32", "A stable shall sing.", "(L. 2026 H.B. 2)"), ("8/28/2022", "", "31", MORE_OATS, "(L. 1995 H.B. 5, A.L. 2022 H.B. 6)", "*Revisor's Note: This section was declared unconstitutional in Hay v. State."), ("8/28/1995", "", "10", OATS, "(L. 1995 H.B. 5)"))
        record, text = self.run_law("text", "us-mo/290.910")
        self.assertIn(OATS, text)
        self.assertIn("### 290.910-no-2 — § 290.910: Oats of a horse [in force since 20220828]\n" + MORE_OATS, text)
        self.assertNotIn("sing", text)  # begins in 2027
        told = " ".join(record["gaps"])
        self.assertIn("more than one text with the number 290.910", told)
        self.assertIn("speaks of a ruling", told)

    def test_marks_of_the_revisor_are_no_law(self) -> None:
        self.versions(("8/28/1995", "", "10", 'Oats under section<sup>*</sup><a href="x"> 290.911</a> of 5 m<sup>2</sup> <sup>**</sup>, daily.</p><table><tr><td>Mare</td><td>2</td></tr></table><p>', "(L. 1995 H.B. 5)", '*Word "sections" appears in original rolls.'))
        self.assertIn("Oats under section 290.911 of 5 m2, daily.\nMare | 2\n", self.run_law("text", "us-mo/290.910")[1])

    def test_a_broken_page_is_a_failure(self) -> None:
        address = f"{REVISOR}OneSection.aspx?section=290.910"
        good = self.site[address]
        for bad in (b"<html><body>Error</body></html>", good.replace(b"290.910.<span>", b"290.911.<span>"), good.replace(b"8/28/1995", b"August 1995"), good.replace(b'class="norm" title', b'class="text" title'), good.replace(MORE_OATS.encode(), b"")):
            self.site[address] = bad
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-mo/290.910")
        del self.site[address]
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-mo/290.910")
        self.site[address] = good
        self.site[f"{address}&bid=10"] = good  # another version than the one asked for
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-mo/290.910", "--as-of", "20000101")

    def test_the_weeks_after_28_august(self) -> None:
        with mock.patch("fazan._law._today8", lambda: "20260905"):
            self.assertIsNone(self.run_law("text", "us-mo/290.910")[0]["unmerged_changes"])
            self.assertEqual(self.run_law("text", "us-mo/290.910", "--as-of", "20260801")[0]["unmerged_changes"], [])

    def test_search_looks_through_the_headnotes(self) -> None:
        self.assertEqual([r["id"] for r in self.search("oats")], ["us-mo/290/290.910", "us-mo/290/290.911"])
        self.assertEqual([r["id"] for r in self.search("oats soaked")], ["us-mo/290/290.911"])
        self.assertIn("text of the sections is not searched", self.refused(EXIT_NOT_FOUND, "search", "zebra"))


# ---------------- Utah ----------------


LE = "https://le.utah.gov/"
SWEPT = "A stall shall be cleaned once a day."
SWEPT_TWICE = "A stall shall be cleaned twice a day."


class Utah(StateCase):
    state = "us-ut"
    act = "us-ut/4"
    article = "4-6a-502"

    def setUp(self) -> None:
        super().setUp()
        self.pages(
            now=[self.file_of("2020070120200501", "7/1/2020", "", SWEPT_TWICE, "2020GS", "44", "Amended by Chapter 44, 2020 General Session")],
            old=[(self.file_of("1800010118000101", "", "7/1/2020", SWEPT), "Superseded 7/1/2020")],
        )

    def file_of(self, name: str, begins: str, ends: str, words: str, session: str = "", chapter: str = "", history: str = "", number: str = "4-6a-502") -> str:
        told = f'<histories><history>{history.replace(chapter, f"<modchap sess=\'{session}\'>{chapter}</modchap>", 1)}</history><modyear>{session[:4]}</modyear></histories>' if history else ""
        title, chap, n = number.split("-")
        path = f"xcode/Title{title}/Chapter{chap}/C{title}-{chap}-S{n}_{name}"
        self.site[f"{LE}{path}.xml"] = (
            f'<section number="{number}">' + (f"<effdate>{begins}</effdate>" if begins else "") + (f'<enddate type="SC">{ends}</enddate>' if ends else "")
            + f'{told}<catchline>Clean stalls.</catchline><subsection number="{number}(1)">\n{words}<subsection number="{number}(1)(a)"><tab/>Straw is <xref refnumber="4-1-1">dry</xref>.</subsection></subsection></section>'
        ).encode()
        return path

    def pages(self, now: list[str], old: list[tuple[str, str]], number: str = "4-6a-502", coming: str = "") -> None:
        title, chap, n = number.split("-")
        rows = "\r\n,".join(f"['{p.rpartition('/')[2]}.html','{'Current Version' if not i or not coming else 'Effective ' + coming}','{p.rpartition('/')[2]}']" for i, p in enumerate(now))
        self.site[f"{LE}xcode/Title{title}/Chapter{chap}/{title}-{chap}-S{n}.html"] = f'<html><script>var versionArr = [\r\n{rows}\r\n];\r\nvar versionDefault="";</script></html>'.encode()
        listed = "".join(f'<li><a href="/xcode/historical.html?date=12/25/2026&oc=/{p}.html" target="_blank"> ({how}) </a>{after}</li>\n' for p, how, after in ((*o, "")[:3] for o in old))
        self.site[f"{LE}UtahCode/historicalajax.jsp?section={number}&date="] = f"<hr />\nResults for {number}:<br /><ul>\n{listed or '<li>No historical versions found.</li>'}\n</ul>".encode()

    def test_two_versions_with_their_days(self) -> None:
        record, text = self.compare("2020-06-30", "2020-07-01")
        self.assertEqual((record["decision"], record["id"], record["article"]), ("choose", "us-ut/4", "§ 4-6a-502"))
        self.assertIn(f"### 4-6a-502 — § 4-6a-502: Clean stalls [text of the act since 20140101]\n(1) {SWEPT}\n(a) Straw is dry.", text)
        self.assertIn(f"[in force since 20200701]\n(1) {SWEPT_TWICE}\n(a) Straw is dry.\n\n> [Utah note, not law] Amended by Chapter 44, 2020 General Session", text)
        self.assertIn("Laws of Utah 2020, amended by Chapter 44, 2020 General Session, in effect from 2020-07-01", self.gaps(record))
        rest, days = self.told(record), ("2020-06-30", "2020-07-01")
        self.assertEqual(self.check(f'"{SWEPT}" [§ 4-6a-502]({self.file(record)}#day1). {rest}', *days), "passed ")
        self.assertTrue(self.check(f'"{SWEPT}" [§ 4-6a-502]({self.file(record)}#day2). {rest}', *days).startswith("blocked"))
        self.assertTrue(self.check(f'"{SWEPT.replace("once", "six times")}" [§ 4-6a-502]({self.file(record)}#day1). {rest}', *days).startswith("blocked"))

    def test_a_text_can_be_quoted_for_its_day(self) -> None:
        record, _ = self.run_law("text", "Utah Code Ann. § 4-6A-502(1)", "--as-of", "20190101")
        self.assertEqual((record["act_status"], record["unmerged_changes"], record["article"]), ("in_force", [], "§ 4-6a-502"))
        rest = self.told(self.compare("2019-01-01")[0])
        self.assertEqual(self.check(f'"{SWEPT}" [§ 4-6a-502]({self.file(record)}#day1). {rest}', "2019-01-01"), "passed ")

    def test_a_version_that_never_took_effect(self) -> None:
        """It was replaced before its first day, and the days in the names of the files come in no fixed order."""
        never = self.file_of("2026070120250507", "7/1/2026", "1/1/2026", "A stall is never cleaned.")
        now = self.file_of("2026010120250507", "1/1/2026", "", SWEPT_TWICE, "2025GS", "9", "Amended by Chapter 9, 2025 General Session")
        self.pages(now=[now], old=[(never, "Superseded 1/1/2026"), (self.file_of("1800010118000101", "", "1/1/2026", SWEPT), "Superseded 1/1/2026")])
        for day, words in (("20250601", SWEPT), ("20251231", SWEPT), ("20260101", SWEPT_TWICE), ("20260801", SWEPT_TWICE)):
            text = self.run_law("text", "us-ut/4-6a-502", "--as-of", day)[1]
            self.assertIn(words, text)
            self.assertNotIn("never cleaned", text)

    def test_a_version_to_come(self) -> None:
        now = self.file_of("2020070120200501", "7/1/2020", "", SWEPT_TWICE)
        self.pages(now=[now, self.file_of("2026050620270101", "1/1/2027", "", "A robot cleans.")], old=[], coming="1/1/2027")
        text = self.run_law("text", "us-ut/4-6a-502")[1]
        self.assertIn(SWEPT_TWICE, text)
        self.assertNotIn("robot", text)

    def test_repealed_renumbered_and_not_there_yet(self) -> None:
        first = self.file_of("2017050920170509", "5/9/2017", "5/6/2026", SWEPT)
        self.pages(now=[], old=[(first, "Repealed 5/6/2026")])
        record, text = self.compare("2016-01-01", "2020-01-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "today": "not_in_force"})
        self.assertIn("[NOT IN FORCE on this date: repealed on 20260506]\n[no words on this date]", text)
        self.assertIn("stood under another number before, the site does not say", self.gaps(record))
        self.pages(now=[], old=[(first, "Renumbered 5/6/2026", 'Renumbered to <a href="/x?section=4-20-102">4-20-102</a>')])
        record, text = self.run_law("text", "us-ut/4-6a-502")
        self.assertIn("NOT IN FORCE on this date: renumbered on 20260506, now § 4-20-102", text)
        self.assertIn("compare the new number too", " ".join(record["gaps"]))

    def test_a_number_that_the_rule_got_later(self) -> None:
        for history, known in (("Renumbered and Amended by Chapter 9, 2025 General Session", False), ("Enacted by Chapter 9, 2025 General Session", True)):
            self.pages(now=[self.file_of("2025050720250507", "5/7/2025", "", SWEPT, "2025GS", "9", history)], old=[])
            record, _ = self.compare("2020-01-01")
            self.assertEqual(record["act_status"]["day1"], "not_yet_in_force" if known else "unknown")
            self.assertNotIn("another number before", self.gaps(record))

    def test_missing_and_broken(self) -> None:
        self.site[f"{LE}UtahCode/historicalajax.jsp?section=4-6a-999&date="] = b"Results for 4-6a-999:<br /><ul>\n<li>No historical versions found.</li></ul>"
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-ut/4-6a-999")
        page, listed = f"{LE}xcode/Title4/Chapter6a/4-6a-S502.html", f"{LE}UtahCode/historicalajax.jsp?section=4-6a-502&date="
        for address, bad in (
            (page, b"<html>Maintenance</html>"), (page, self.site[page].replace(b"','Current Version", b"'|'Current Version")), (listed, b"<html>Maintenance</html>"), (listed, b""),
            (listed, self.site[listed].replace(b"Superseded 7/1/2020", b"Superseded in July")), (f"{LE}xcode/Title4/Chapter6a/C4-6a-S502_2020070120200501.xml", b"<section number='4-6a-503'></section>"),
            (f"{LE}xcode/Title4/Chapter6a/C4-6a-S502_2020070120200501.xml", b"<section number="),
        ):
            with self.subTest(address=address, bad=bad[:40]):
                good = self.site[address]
                self.site[address] = bad
                self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ut/4-6a-502")
                self.site[address] = good
        del self.site[listed]  # a 404 of the list is no proof of absence
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ut/4-6a-502")

    def test_a_first_day_that_the_source_does_not_give(self) -> None:
        old = self.file_of("1800010118000101", "", "5/6/2026", SWEPT)
        now = self.file_of("2026050620260506", "", "", SWEPT_TWICE, "2026GS", "3", "Amended by Chapter 3, 2026 General Session")
        self.pages(now=[now], old=[(old, "Superseded 5/6/2026")])
        self.assertIn(SWEPT_TWICE, self.run_law("text", "us-ut/4-6a-502")[1])  # the page calls it the current one
        self.assertEqual(self.compare("2026-06-01")[0]["decision"], "incomplete")

    def test_what_the_list_leaves_open(self) -> None:
        now = self.file_of("2020070120200501", "7/1/2020", "", SWEPT_TWICE)
        self.pages(now=[now], old=[(self.file_of("1800010118000101", "", "5/1/2019", SWEPT), "Superseded 5/1/2019")])
        self.assertEqual(self.compare("2020-01-01")[0]["act_status"]["day1"], "unknown")  # a hole between two versions
        self.pages(now=[now], old=[(self.file_of("2015051220150512", "5/12/2015", "5/1/2021", SWEPT), "Superseded 5/1/2021")])
        self.assertEqual(self.compare("2020-08-01")[0]["act_status"]["day1"], "unknown")  # two at once
        self.pages(now=[now], old=[(self.file_of("1800010118000101", "", "7/1/2020", SWEPT), "Superseded 5/1/2020")])
        self.assertEqual(self.compare("2020-04-01")[0]["act_status"]["day1"], "unknown")  # two last days

    def test_the_days_before_2014(self) -> None:
        self.assertEqual(self.compare("2013-12-31")[0]["decision"], "incomplete")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ut/4-6a-502", "--as-of", "20131231")

    def test_files_of_later_days_are_not_opened(self) -> None:
        self.run_law("text", "us-ut/4-6a-502", "--as-of", "20190101")
        self.assertFalse([a for a in self.asked if "2020070120200501.xml" in a])
        self.assertEqual(STATES["us-ut"].pace, 10.0)

    def test_search(self) -> None:
        with mock.patch.object(self, "get", lambda url, **how: (200, self.found, {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, url)), mock.patch.object(us_states, "cached_get", lambda url, **how: self.get(url, **how)):
            docs = [{"title": "4-6a-502 Clean stalls.", "url": f"{LE}xcode/Title4/Chapter6a/4-6a-S502.html"}, {"title": "Title 4 Animals", "url": f"{LE}xcode/Title4/4.html"}]
            self.found = json.dumps({"response": {"numFound": 2, "docs": docs}}).encode()
            self.assertEqual([(r["id"], r["title"]) for r in self.search("clean stall")], [("us-ut/4/4-6a-502", "Utah Code § 4-6a-502. Clean stalls.")])
            self.found = b'{"response": {"numFound": 0, "docs": []}}'
            self.stops(EXIT_NOT_FOUND, self.search, "zebra")
            self.found = b"Server returned HTTP response code: 400"
            self.stops(EXIT_UPSTREAM, self.search, "zebra")
# ---------------- District of Columbia ----------------


DC_API = "https://api.github.com/repos/DCCouncil/law-xml-codified/"
DC_CODE = "https://raw.githubusercontent.com/DCCouncil/law-xml-codified/"
BRUSH = "A stable shall brush a horse every day."
COMB = "A stable shall brush and comb a horse every day."


def note_dc(doc: str, start: str, *, kind: str = "History", shown: bool = True, text: str = "", app: str = "") -> str:
    return f'<annotation doc="{doc}" type="{kind}" eff="{start}" app="{app or start}"{"" if shown else " display=\'false\'"}>{text}</annotation>'


class DistrictOfColumbia(StateCase):
    """Each day of publication has a commit; the file of the section changes on some of them."""

    state = "us-dc"
    act = "us-dc/8"
    article = "8-1801"
    head = "f" * 40
    FIRST = note_dc("D.C. Law 20-5", "2014-03-11")
    CHANGE = note_dc("D.C. Law 25-9", "2024-03-01")

    def setUp(self) -> None:
        super().setUp()
        refs = {"2021-10-18": "a" * 40, "2021-10-18.2026-05-19": "a" * 40, "2026-05-23": self.head, "2026-05-23.2026-12-20": self.head}
        self.site[f"{DC_API}git/matching-refs/heads/publication/"] = json.dumps([{"ref": f"refs/heads/publication/{name}", "object": {"sha": sha}} for name, sha in refs.items()]).encode()
        self.worked_in("2026-12-25")

    def worked_in(self, day: str) -> None:
        self.site[f"{DC_CODE}{self.head}/us/dc/council/code/index.xml"] = f'<document xmlns="https://code.dccouncil.us/schemas/dc-library"><meta><recency through="{day}"/></meta></document>'.encode()

    def section(self, words: str, *notes: str, reason: str = "", banner: str = "", heading: str = "Brushing.") -> str:
        body = f"<para><num>(a)</num><para><num>(1)</num><text>{words}</text></para></para><para><num>(b)</num><text>It keeps a book.</text></para>" if words else f"<text>{reason}.</text>"
        return (
            '<section xmlns="https://code.dccouncil.us/schemas/dc-library" xmlns:codify="https://code.dccouncil.us/schemas/codify"><num>8-1801</num>'
            + (f"<text>\n *NOTE: This section includes amendments by {banner}.* </text>" if banner else "") + (f"<reason>{reason}</reason>" if reason else "")
            + f"<heading>{heading}</heading>{body}<codify:annotation>Not for readers.</codify:annotation><annotations>{''.join(notes)}</annotations></section>"
        )

    def published(self, files: dict[str, str | None], number: str = "8-1801") -> None:
        """What the file of the section was from each day on; None: taken out."""
        path = f"us/dc/council/code/titles/8/sections/{number}.xml"
        shas = {day: f"{n:040x}" for n, day in enumerate(files, 1)}
        self.site[f"{DC_API}commits?sha={self.head}&path={path}&per_page=100&page=1"] = json.dumps([{"sha": shas[d], "commit": {"message": f"{d}/{d}"}} for d in sorted(files, reverse=True)]).encode()
        for day, body in files.items():
            self.site.pop(f"{DC_CODE}{shas[day]}/{path}", None)
            if body is not None:
                self.site[f"{DC_CODE}{shas[day]}/{path}"] = body.encode()

    def law(self, number: str, *parts: str) -> None:
        self.site[f"{DC_CODE}{self.head}/us/dc/council/periods/{number.partition('-')[0]}/laws/{number}.xml"] = (
            f'<document xmlns="https://code.dccouncil.us/schemas/dc-library" xmlns:codify="https://code.dccouncil.us/schemas/codify" xmlns:codified="https://code.dccouncil.us/schemas/codified" id="D.C. Law {number}">{"".join(parts)}</document>'
        ).encode()

    def two(self) -> None:
        self.published({"2021-10-18": self.section(BRUSH, self.FIRST), "2024-03-20": self.section(COMB, self.FIRST, self.CHANGE)})
        self.law(
            "25-9",
            "<container><num>A</num><section><num>101</num><heading>Applicability.</heading><text>This subtitle shall apply as of July 1, 2030.</text></section></container>" * 30,
            '<container><num>B</num><section><num>201</num><text>Section 5 is amended as follows:</text><para codify:path="§8-1801"><num>(a)</num><text>Strike the word.</text></para></section>'
            "<section><num>202</num><heading>Applicability.</heading><text>Section 201 shall apply to horses bought after March 1, 2024.</text></section>"
            "<section><num>203</num><heading>Stable board.</heading><text>This section shall apply as of May 5, 2025.</text></section></container>",
            "<container><num>IX</num><heading>APPLICABILITY; EFFECTIVE DATE</heading><section><num>901</num><heading>Effective date.</heading><text>This act shall take effect following approval by the Mayor.</text></section></container>",
        )

    def test_the_words_follow_the_law_and_not_the_day_of_publication(self) -> None:
        self.two()
        record, text = self.compare("2024-02-29", "2024-03-01", "2024-04-01")
        self.assertEqual((record["decision"], record["id"], record["article"], record["official"]), ("choose", "us-dc/8", "§ 8-1801", True))
        self.assertIn(f"## In force on 20240229 (day1)\n\n### 8-1801 — § 8-1801: Brushing [text of the act since 20211018]\n(a)(1) {BRUSH}\n(b) It keeps a book.", text)
        self.assertIn(f"## In force on 20240301 (day2)\n\n### 8-1801 — § 8-1801: Brushing [in force since 20240301]\n(a)(1) {COMB}", text)
        self.assertNotIn("Not for readers", text)
        rules = text.partition(RULES)[2]
        self.assertIn("### D.C.-Law-25-9-s202 — Section 202 of D.C. Law 25-9\nApplicability. Section 201 shall apply to horses bought after March 1, 2024.", rules)
        self.assertIn("take effect following approval", rules)
        self.assertNotRegex(rules, "2030|2025")  # the rules of other parts of the act, and of a section about something else
        self.assertEqual(self.gaps(record), "")
        self.assertFalse([a for a in self.asked if "code.dccouncil.gov" in a])

    def test_words_and_days_are_checked(self) -> None:
        self.two()
        days = ("2024-02-01", "2024-04-01")
        record, _ = self.compare(*days)
        file, rest = self.file(record), self.told(record) + f' "Section 201 shall apply to horses bought after March 1, 2024" [rule]({self.file(record)}#rule)'
        self.assertEqual(self.check(f'"{BRUSH}" [§ 8-1801]({file}#day1). {rest}', *days), "passed ")
        self.assertTrue(self.check(f'"{BRUSH}" [§ 8-1801]({file}#day2). {rest}', *days).startswith("blocked"))
        self.assertTrue(self.check(f'"{BRUSH.replace("every", "each")}" [§ 8-1801]({file}#day1). {rest}', *days).startswith("blocked"))
        record, text = self.run_law("text", "D.C. Code § 8–1801", "--as-of", "20240301")
        self.assertEqual((record["act_status"], record["unmerged_changes"]), ("in_force", []))
        self.assertIn(COMB, text)

    def test_the_newest_publication_is_read_and_not_the_first_branch(self) -> None:
        self.two()
        self.run_law("text", "us-dc/8/8-1801")
        self.assertFalse([a for a in self.asked if "a" * 40 in a])

    def test_an_emergency_act_that_the_words_do_not_hold(self) -> None:
        short = note_dc("D.C. Act 25-3", "2023-01-26", kind="Emergency Legislation", text="For temporary (90 days) amendment of this section, see &#167; 2 of D.C. Act 25-3.") + note_dc("D.C. Act 25-3", "2023-01-26", shown=False)
        self.published({"2021-10-18": self.section(BRUSH, self.FIRST), "2023-03-08": self.section(BRUSH, self.FIRST, short)})
        for day, status in (("2023-01-25", "in_force"), ("2023-01-26", "unknown"), ("2023-03-20", "unknown"), ("2023-04-26", "unknown"), ("2023-04-27", "in_force")):
            record, text = self.compare(day)
            self.assertEqual(record["act_status"]["day1"], status, day)
        self.assertIn("council/acts/25-3", self.gaps(self.compare("2023-02-01")[0]))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-dc/8/8-1801", "--as-of", "20230201")

    def test_a_short_act_about_something_else_is_only_told(self) -> None:
        beside = note_dc("D.C. Law 25-4", "2023-01-26", kind="Temporary Legislation", text="For temporary (225 days) creation of &#167; 8-1801a, see &#167; 2 of D.C. Law 25-4.")
        self.published({"2021-10-18": self.section(BRUSH, self.FIRST), "2023-02-08": self.section(BRUSH, self.FIRST, beside)})
        record, _ = self.compare("2023-03-01")
        self.assertEqual(record["act_status"]["day1"], "in_force")
        self.assertIn("stands beside the section", self.gaps(record))

    def test_an_emergency_act_in_the_words(self) -> None:
        act = note_dc("D.C. Act 26-1", "2025-09-03") + note_dc("D.C. Act 26-1", "2025-09-03", kind="Emergency Legislation", text="For temporary (90 days) amendment of this section, see &#167; 2.")
        self.published({
            "2021-10-18": self.section(BRUSH, self.FIRST), "2025-09-10": self.section(COMB, self.FIRST, act, banner="emergency legislation that will expire on December 2, 2025"), "2025-12-20": self.section(BRUSH, self.FIRST),
        })
        record, text = self.compare("2025-09-02", "2025-09-05", "2025-12-02", "2025-12-10")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "in_force", "day3": "in_force", "day4": "unknown", "today": "in_force"})
        self.assertIn("[in force since 20250903]\n(a)(1) " + COMB, text)
        self.assertIn("8-1801(Perm)", self.gaps(record))
        self.assertIn("ended on 2025-12-02", self.gaps(record))
        self.assertNotRegex(text.partition("---")[2], r"\n[^>\n]*NOTE: This section")  # the publisher's words above the law are no law

    def test_a_law_that_waited_for_its_money(self) -> None:
        waits, paid = note_dc("D.C. Law 24-8", "2023-03-10", app="notfunded"), note_dc("D.C. Law 24-8", "2023-03-10")
        self.published({"2021-10-18": self.section(BRUSH, self.FIRST), "2023-03-20": self.section(BRUSH, self.FIRST, waits), "2025-03-06": self.section(COMB, self.FIRST, paid)})
        record, text = self.compare("2024-01-01", "2025-03-03", "2025-03-10")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"})
        self.assertIn(BRUSH, text.partition("## In force on 20250303")[0])
        self.assertNotIn(COMB, text.partition("## In force on 20250303")[0])
        self.assertNotIn("in force since 20230310", text)

    def test_words_that_cannot_be_split_stay_open(self) -> None:
        later = note_dc("D.C. Law 25-10", "2024-03-15")
        self.published({"2021-10-18": self.section(BRUSH, self.FIRST), "2024-03-20": self.section(COMB, self.FIRST, self.CHANGE, later)})
        self.assertIn("the same publication holds D.C. Law 25-10", self.gaps(self.compare("2024-03-05")[0]))
        self.published({"2021-10-18": self.section(BRUSH, self.FIRST), "2024-09-20": self.section(COMB, self.FIRST, self.CHANGE)})
        self.assertEqual(self.compare("2024-03-05")[0]["decision"], "incomplete")  # worked in more than half a year late
        self.published({"2021-10-18": self.section(BRUSH, self.FIRST), "2022-02-01": self.section("Hay.", self.FIRST), "2024-03-20": self.section(COMB, self.FIRST, note_dc("D.C. Law 23-1", "2021-11-01"))})
        self.assertEqual(self.compare("2021-11-20")[0]["act_status"]["day1"], "unknown")  # named only by a much later text

    def test_days_before_the_first_publication(self) -> None:
        self.published({"2021-10-18": self.section(BRUSH, "<annotation type='History' doc='D.C. Law 9-2'>Mar. 25, 1993, D.C. Law 9-2, &#167; 4, 40 DCR 7</annotation>", self.FIRST)})
        record, text = self.compare("2014-03-10", "2014-03-11")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"]), ("unknown", "in_force"))
        self.assertIn("taken from its history", self.gaps(record))
        self.published({"2021-10-18": self.section(BRUSH, "<annotation type='History' doc='D.C. Law 9-2'>D.C. Law 9-2</annotation>")})
        self.assertEqual(self.compare("2015-01-01")[0]["decision"], "incomplete")

    def test_added_waiting_repealed_and_gone(self) -> None:
        self.published({"2024-03-20": self.section(COMB, self.CHANGE), "2025-05-05": self.section("", self.CHANGE, note_dc("D.C. Law 26-1", "2025-05-01"), reason="Repealed"), "2026-01-10": None})
        record, text = self.compare("2024-02-01", "2024-03-05", "2025-05-01", "2026-02-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "day3": "not_in_force", "day4": "not_in_force", "today": "not_in_force"})
        self.published({"2025-03-20": self.section("", self.CHANGE, reason="Applicable February 9, 2027")})
        self.assertIn("NOT YET IN FORCE on this date: the code says 'Applicable February 9, 2027'", self.run_law("text", "us-dc/8/8-1801")[1])
        self.published({"2025-03-20": self.section("", self.CHANGE, reason="Applicable December 1, 2026")})
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-dc/8/8-1801")  # that day had come

    def test_missing_and_broken_are_two_things(self) -> None:
        self.published({}, "8-9999")
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-dc/8/8-9999")
        self.published({"2021-10-18": "<html>Oops</html>"})
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-dc/8/8-1801")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-dc/8/8-1802")
        self.site[f"{DC_API}git/matching-refs/heads/publication/"] = b"[]"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-dc/8/8-1801")

    def test_a_capital_behind_the_number(self) -> None:
        self.published({}, "8-908a")
        self.published({"2021-10-18": self.section(BRUSH, self.FIRST).replace("8-1801", "8-908A")}, "8-908A")
        self.assertEqual(self.run_law("text", "us-dc/8/8-908A")[0]["article"], "§ 8-908A")

    def test_the_age_of_the_newest_publication(self) -> None:
        self.two()
        self.worked_in("2026-12-10")
        record, _ = self.run_law("text", "us-dc/8/8-1801")
        self.assertIn("worked in up to 2026-12-10", " ".join(record["gaps"]))
        self.assertEqual(record["unmerged_changes"], [])
        self.worked_in("2026-10-01")
        self.assertIsNone(self.run_law("text", "us-dc/8/8-1801")[0]["unmerged_changes"])

    def test_a_law_that_reaches_back(self) -> None:
        when = note_dc("D.C. Law 25-9", "2024-03-01", kind="Applicability", text="Section 3 provided that the amendments shall apply as of January 1, 2024.")
        self.published({"2021-10-18": self.section(BRUSH, self.FIRST), "2024-03-20": self.section(COMB, self.FIRST, self.CHANGE, when)})
        self.assertIn("a law that started later can reach back", self.gaps(self.compare("2024-02-01")[0]))
        self.assertNotIn("reach back", self.gaps(self.compare("2023-12-01")[0]))

    def test_tables_and_images(self) -> None:
        table = "<text>By size: <table><tbody><tr><th>Size</th><th>Fee</th></tr><tr><td>Small</td><td>$5</td></tr></tbody></table></text>"
        self.published({"2021-10-18": self.section(BRUSH, self.FIRST).replace("<text>It keeps a book.</text>", table + '<img src="x.png"/>')})
        self.assertIn("(b) By size:\nSize | Fee\nSmall | $5\n[IMAGE: see the page]", self.run_law("text", "us-dc/8/8-1801")[1])

    def test_search(self) -> None:
        contents = "https://raw.githubusercontent.com/DCCouncil/law-html-2026/publication/2026-05-23"
        chapter = {"et": "container", "t": "Chapter 18. Care of Horses.", "j": "/us/dc/council/code/titles/8/chapters/18/index.json"}
        self.site[f"{contents}/us/dc/council/code/index.json"] = json.dumps({"c": [{"et": "container", "t": "Title 8. Animals.", "c": [chapter, {"et": "container", "t": "Chapter 19. Dogs.", "j": "/x"}]}]}).encode()
        self.site[f"{contents}{chapter['j']}"] = json.dumps({"c": [{"et": "section", "t": f"§ 8–{n}. {name}.", "sc": f"§ 8-{n}", "p": f"/us/dc/council/code/sections/8-{n}"} for n, name in ((1801, "Brushing"), (1802, "Horses in the street"), (1803, "Horses. [Repealed]"))]}).encode()
        rows = self.search("horses")
        self.assertEqual([r["id"] for r in rows], ["us-dc/8/8-1802", "us-dc/8/8-1801", "us-dc/8/8-1803"])
        self.assertEqual(rows[0]["title"], "D.C. Code § 8-1802: Horses in the street (Title 8. Animals., Chapter 18. Care of Horses.)")
        self.stops(EXIT_NOT_FOUND, self.search, "zebra")


# ---------------- Minnesota ----------------


MINNESOTA_REVISOR = "https://www.revisor.mn.gov"
MINNESOTA_OATS = "A stable shall give a horse oats once a day."
MORE_MINNESOTA_OATS = "A stable shall give a horse oats twice a day."
MANY_OATS = "A stable shall give a horse oats three times a day."


class Minnesota(StateCase):
    state = "us-mn"
    act = "us-mn/19B"
    article = "19B.12"

    def versions(self, kinds: dict[int, str], number: str = "19B.12") -> None:
        rows = "".join(f'<tr><td><a href="/x">10/20/{y}</a></td><td>{y}</td><td></td><td>{kinds[y]}</td></tr>' for y in sorted(kinds, reverse=True))
        self.site[f"{MINNESOTA_REVISOR}/statutes/cite/{number}/versions"] = f"<html><h2>Section {number} Versions</h2><table><thead><tr><th>Date</th></tr></thead><tbody>{rows}</tbody></table></html>".encode()

    def edition(self, year: int, words: str, history: str, note: str = "", number: str = "19B.12") -> None:
        body = (
            f'<div class="section" id="stat.{number}"><h1 class="shn">{number} MINNESOTA_OATS.</h1><div class="subd"><a class="permalink" href="#x">§</a>\n<h2 class="subd_no">Subdivision 1.<span class="headnote">Horses.</span></h2>\n<p>{words}</p></div>'
            f'<div class="subd"><h2 class="subd_no">Subd. 2.</h2><p>[Repealed, 1995 c 9 s 1]</p></div></div><div class="history"><h2>History: </h2><p>{history}</p></div>' if words else f'<div class="sr"><b>{number}</b> {history}</div>'
        )
        self.site[f"{MINNESOTA_REVISOR}/statutes/{year}/cite/{number}"] = f'<html><h1>\n{year} Minnesota Statutes </h1><div id="xtend" class="statute">{body}{f"<p><b>NOTE: </b>{note}</p>" if note else ""}</div></html>'.encode()

    def session_law(self, year: int, number: int, *sections: tuple[str, str, str], signed: str = "", kind: str = "am_cite") -> None:
        """Each section: its name in the page, its words, and what stands under it on its first day."""
        def ins(words: str) -> str:
            return f'<span class="sr-only">new text begin </span><ins style="text-decoration: underline">{words}</ins><span class="sr-only">new text end </span>'

        body = "".join(
            f'<div class="bill_section {kind}" id="laws.{name}.0"><h1 class="bill_sec_no">Sec. {name.rpartition(".")[2]}. </h1>{ins(words)}<span style="text-decoration: line-through" class="del">effective May 9, 1999</span>'
            + (f'<div class="sec_eff_date"><h2>{ins("EFFECTIVE DATE.")}</h2><p>{ins(when)}</p></div>' if when else "") + "</div>" for name, words, when in sections
        )
        self.site[f"{MINNESOTA_REVISOR}/laws/{year}/0/{number}/"] = f'<html><div id="xtend">CHAPTER {number}--H.F.No. 1 {body}<div id="actions"><p>Presented to the governor May 1, {year}</p><p>Signed by the governor {signed or f"May 17, {year}"}, 4:27 p.m.</p></div></div></html>'.encode()

    def changed(self, when: str = "This section is effective January 1, 2025, and applies to horses bought on or after that date.") -> None:
        self.versions({2008: "Electronically Published", 2024: "Legislative Action", 2026: "Annual Publish"})
        self.edition(2008, MINNESOTA_OATS, "1990 c 5 s 1,2")
        for year in (2024, 2026):
            self.edition(year, MORE_MINNESOTA_OATS, "1990 c 5 s 1,2; 2024 c 110 art 6 s 3")
        self.session_law(2024, 110, ("6.2", "Something else.", "This section is effective July 4, 2024."), ("6.3", "Minnesota Statutes 2022, section 19B.12, is amended to read:", when))

    def test_an_edition_holds_words_that_start_later(self) -> None:
        self.changed()
        record, text = self.compare("2024-12-31", "2025-01-01")
        self.assertEqual((record["decision"], record["id"], record["article"], record["rules_found"]), ("choose", "us-mn/19B", "§ 19B.12", 1))
        self.assertIn(f"### 19B.12 — § 19B.12: MINNESOTA_OATS [text of the act since 20240101]\nSubdivision 1. Horses. {MINNESOTA_OATS}\nSubd. 2. [Repealed, 1995 c 9 s 1]", text)
        self.assertIn(f"[in force since 20250101]\nSubdivision 1. Horses. {MORE_MINNESOTA_OATS}", text)
        self.assertIn("-s3-of-article-6 — Section 3-of-article-6 of Laws 2024, chapter 110\nEFFECTIVE DATE. This section is effective January 1, 2025, and applies to horses bought on or after that date.", text.partition(RULES)[2])
        self.assertNotIn("July 4", text)
        self.assertEqual(self.gaps(record), "")

    def test_words_and_days_are_checked(self) -> None:
        self.changed()
        days = ("2024-12-31", "2025-01-01")
        record, _ = self.compare(*days)
        file = self.file(record)
        rest = self.told(record) + f' "applies to horses bought on or after that date" [rule]({file}#rule)'
        self.assertEqual(self.check(f'"{MINNESOTA_OATS}" [§ 19B.12]({file}#day1). {rest}', *days), "passed ")
        self.assertTrue(self.check(f'"{MINNESOTA_OATS}" [§ 19B.12]({file}#day2). {rest}', *days).startswith("blocked"))
        self.assertTrue(self.check(f'"{MINNESOTA_OATS.replace("once", "twice")}" [§ 19B.12]({file}#day1). {rest}', *days).startswith("blocked"))
        record, text = self.run_law("text", "Minn. Stat. § 19B.12, subd. 1", "--as-of", "20241231")
        self.assertEqual((record["act_status"], record["unmerged_changes"]), ("in_force", []))
        self.assertIn(MINNESOTA_OATS, text)

    def status(self, day: str) -> str:
        return str(self.compare(day)[0]["act_status"]["day1"])

    def test_the_first_day_that_an_act_does_not_give(self) -> None:
        self.changed("")
        record, text = self.compare("2024-07-31", "2024-08-01")
        self.assertIn(MINNESOTA_OATS, text.partition("## In force on 20240801")[0])
        self.assertIn("[in force since 20240801]", text)
        self.assertIn("By section 645.02", self.gaps(record))
        self.session_law(2024, 110, ("6.3", "Section 19B.12 is amended. $5 is appropriated for oats.", ""))
        self.assertEqual([self.status(d) for d in ("2024-06-30", "2024-07-15", "2024-08-01")], ["in_force", "unknown", "in_force"])  # 1 July for an act that spends money
        self.session_law(2024, 110, ("6.3", "Section 19B.12 is amended.", ""), signed="September 2, 2024")
        self.assertIn(MINNESOTA_OATS, self.run_law("text", "us-mn/19B.12", "--as-of", "20241001")[1])

    def test_the_words_of_the_acts_on_their_first_day(self) -> None:
        for said, day, status, words in (
            ("This section is effective the day following final enactment.", "2024-05-17", "in_force", MINNESOTA_OATS),
            ("This section is effective the day following final enactment.", "2024-05-18", "in_force", MORE_MINNESOTA_OATS),
            ("This section is effective retroactively from January 1, 2023.", "2024-03-01", "unknown", ""),
            ("This section is effective January 1, 2024, and applies to horses.", "2024-03-01", "unknown", ""),  # signed after that day
            ("This section is effective January 1, 2025, except that paragraph (c) is effective August 1, 2024.", "2024-07-31", "in_force", MINNESOTA_OATS),
            ("This section is effective January 1, 2025, except that paragraph (c) is effective August 1, 2024.", "2024-09-01", "unknown", ""),
            ("This section is effective January 1, 2025, except that paragraph (c) is effective August 1, 2024.", "2025-01-01", "in_force", MORE_MINNESOTA_OATS),
            ("This section is effective July 1, 2024, or upon federal approval, whichever is later.", "2025-06-01", "unknown", ""),
        ):
            with self.subTest(said, day=day):
                self.changed(said)
                record, text = self.compare(day)
                self.assertEqual(record["act_status"]["day1"], status)
                shown = re.search(r"\(day1\)\n(?:## [^\n]*\n)*\n(.*?)\n\n(?:## |>)", text, re.S)[1]
                self.assertIn(words, shown)
                if status == "unknown":
                    self.assertNotIn("oats", shown)

    def test_one_section_gives_the_day_of_several(self) -> None:
        self.changed("")
        for listed, day in (("Sections 1 to 4 are effective October 1, 2024.", "20241001"), ("Sections 1, 2, and 4 are effective October 1, 2024.", "20240801"), ("This article is effective October 1, 2024.", "20241001")):
            self.session_law(2024, 110, ("6.3", "Section 19B.12 is amended.", ""), ("6.9", f"EFFECTIVE DATE. {listed}", ""), ("7.9", "EFFECTIVE DATE. Sections 1 to 9 are effective May 5, 2030.", ""))
            self.assertIn(f"[in force since {day}]", self.compare("2024-11-11")[1])

    def test_two_acts_that_start_on_two_days(self) -> None:
        self.changed()
        for year in (2024, 2026):
            self.edition(year, MANY_OATS, "1990 c 5 s 1; 2024 c 110 art 6 s 3; 2024 c 111 s 1")
        self.session_law(2024, 111, ("0.1", "Section 19B.12 is amended.", "This section is effective August 1, 2024."))
        self.assertEqual([self.status(d) for d in ("2024-07-01", "2024-09-01", "2025-02-01")], ["in_force", "unknown", "in_force"])
        self.assertIn("started on different days", self.gaps(self.compare("2024-09-01")[0]))

    def test_an_act_after_the_edition(self) -> None:
        self.changed()
        self.versions({2008: "x", 2024: "Legislative Action", 2025: "Legislative Action", 2026: "Annual Publish"})
        for year in (2025, 2026):
            self.edition(year, MANY_OATS, "1990 c 5 s 1; 2024 c 110 art 6 s 3; 1Sp2024 c 2 s 1")
        self.site[f"{MINNESOTA_REVISOR}/laws/2024/1/2/"] = b'<html><div id="xtend">CHAPTER 2--S.F.No. 1 <div class="bill_section am" id="laws.0.1.0">Sec. 1. <div class="sec_eff_date">EFFECTIVE DATE. This section is effective December 1, 2024.</div></div><div id="actions"><p>Signed by the governor November 20, 2024, 1 p.m.</p></div></div></html>'
        self.assertEqual([self.status(d) for d in ("2024-11-30", "2024-12-15")], ["in_force", "unknown"])
        self.assertIn("Laws 2024, First Special Session, chapter 2, section 1 came after the edition of 2024", self.gaps(self.compare("2024-12-15")[0]))

    def test_words_that_change_without_an_act(self) -> None:
        self.changed()
        self.edition(2026, MANY_OATS, "1990 c 5 s 1,2; 2024 c 110 art 6 s 3")
        self.versions({2008: "x", 2024: "Legislative Action", 2026: "Legislative Action"})
        self.assertIn("names no act that changed them", self.gaps(self.compare("2026-02-02")[0]))
        self.versions({2008: "x", 2024: "Legislative Action", 2026: "Editorial Update"})
        record, _ = self.compare("2026-02-02")
        self.assertEqual(record["act_status"]["day1"], "in_force")
        self.assertIn("the editors changed the words", self.gaps(record))

    def test_a_repeal_with_a_later_day(self) -> None:
        self.versions({2008: "x", 2024: "Legislative Action", 2025: "Legislative Action", 2026: "Annual Publish"})
        self.edition(2008, MINNESOTA_OATS, "1990 c 5 s 1")
        self.edition(2024, MINNESOTA_OATS, "1990 c 5 s 1", note="This section is repealed by Laws 2023, chapter 63, section 7, effective December 1, 2025. Laws 2023, chapter 63, section 7, the effective date, as amended by Laws 2024, chapter 121, section 9.")
        for year in (2025, 2026):
            self.edition(year, "", 'MS 2024 [Repealed, <a href="/x">2023 c 63 s 7</a>; 2024 c 121 s 9]')
        self.session_law(2023, 63, ("0.7", "Section 19B.12 is repealed.", "This section is effective March 1, 2025."))
        self.session_law(2024, 121, ("0.9", "The effective date is amended.", "This section is effective the day following final enactment."))
        record, text = self.compare("2024-11-15", "2025-04-01", "2025-11-30", "2025-12-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "in_force", "day3": "in_force", "day4": "not_in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: repealed from 20251201", text)
        self.assertIn("effective December 1, 2025", self.gaps(record))

    def test_a_repeal_dated_by_its_act(self) -> None:
        self.versions({2008: "x", 2024: "Legislative Action", 2026: "Annual Publish"})
        self.edition(2008, MINNESOTA_OATS, "1990 c 5 s 1")
        for year in (2024, 2026):
            self.edition(year, "", "MS 2022 [Repealed, 2024 c 107 s 9]")
        self.session_law(2024, 107, ("0.9", "Section 19B.12 is repealed.", "This section is effective August 1, 2024."))
        self.assertEqual([self.status(d) for d in ("2024-07-31", "2024-08-01")], ["in_force", "not_in_force"])

    def test_a_number_that_was_used_before(self) -> None:
        self.changed()
        page = self.site[f"{MINNESOTA_REVISOR}/statutes/2026/cite/19B.12"]
        old = b'<div id="xtend" class="statute"><div class="sr" id="stat.19B.12"><b>19B.12</b> MS 1998 [Repealed, 2000 c 399 art 1 s 140]</div>'
        self.site[f"{MINNESOTA_REVISOR}/statutes/2026/cite/19B.12"] = page.replace(b'<div id="xtend" class="statute">', old)
        record, text = self.run_law("text", "us-mn/19B.12")
        self.assertEqual(record["act_status"], "in_force")
        self.assertIn(MORE_MINNESOTA_OATS, text)
        self.assertIn("> [Minnesota note, not law] The number was used before: 19B.12 MS 1998 [Repealed", text)

    def test_notes_that_date_a_part_apart(self) -> None:
        self.changed()
        self.edition(2024, MORE_MINNESOTA_OATS, "1990 c 5 s 1; 2019 c 3 s 1", note="The amendment to subdivision 1 by Laws 2019, chapter 3, section 1, is effective June 1, 2025.")
        self.assertEqual(self.status("2025-05-01"), "unknown")
        self.edition(2024, MORE_MINNESOTA_OATS, "1990 c 5 s 1; 2019 c 3 s 1", note="Subdivision 2 is repealed by Laws 2019, chapter 3, section 1, effective June 1, 2025.")
        self.assertEqual([self.status(d) for d in ("2025-05-01", "2025-06-01")], ["in_force", "unknown"])

    def test_new_and_never_there(self) -> None:
        self.versions({2024: "Legislative Action", 2026: "Annual Publish"})
        for year in (2024, 2026):
            self.edition(year, MINNESOTA_OATS, "2024 c 110 art 6 s 3")
        self.session_law(2024, 110, ("6.3", "[19B.12] MINNESOTA_OATS.", "This section is effective July 1, 2024."))
        record, text = self.compare("2020-01-01", "2024-06-30", "2024-07-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "not_yet_in_force", "day3": "in_force", "today": "in_force"})
        self.assertIn("it starts on 20240701", text)
        self.assertEqual(self.status("2008-05-05"), "unknown")
        self.site[f"{MINNESOTA_REVISOR}/statutes/cite/19B.13/versions"] = b""
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-mn/19B.13")
        with mock.patch.object(us_states, "cached_get", lambda url, **how: (404, b"<h1>Minnesota Statutes</h1><p>Statute could not be found.</p>", {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, url)):
            self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-mn/19B.13")

    def test_an_edition_that_is_not_out_and_a_broken_page(self) -> None:
        self.changed()
        self.versions({2008: "x", 2024: "Legislative Action", 2025: "Annual Publish"})
        self.edition(2025, MORE_MINNESOTA_OATS, "1990 c 5 s 1,2; 2024 c 110 art 6 s 3")
        record, _ = self.compare("2026-03-03")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["today"]), ("unknown", "in_force"))
        self.assertIsNone(self.run_law("text", "us-mn/19B.12")[0]["unmerged_changes"])
        for broken in (b"<html>Just a moment</html>", self.site[f"{MINNESOTA_REVISOR}/statutes/2024/cite/19B.12"]):  # the second is another edition
            self.site[f"{MINNESOTA_REVISOR}/statutes/2025/cite/19B.12"] = broken
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-mn/19B.12")
        self.changed()
        del self.site[f"{MINNESOTA_REVISOR}/laws/2024/0/110/"]
        self.assertEqual(self.status("2025-02-02"), "unknown")  # the act cannot be read, so its day is not known

    def test_search(self) -> None:
        def row(number: str, title: str, hits: int) -> dict[str, object]:
            return {"documentName": number, "hitCount": hits, "details": {"type": "Section", "sectionTitle": title, "chapterTitle": "ANIMALS"}}

        asked = "https://api.revisor.mn.gov/search-services/api/search"
        self.site[asked] = json.dumps({"results": [row("19B.40", "DOGS.", 90), row("19B.12", "MINNESOTA_OATS FOR HORSES.", 3)]}).encode()
        self.assertEqual(self.search("horses oats")[0], {"id": "us-mn/19B.12", "title": "Minn. Stat. § 19B.12: MINNESOTA_OATS FOR HORSES (ANIMALS)", "citation_url": f"{MINNESOTA_REVISOR}/statutes/cite/19B.12"})
        self.site[asked] = b'{"results": []}'
        self.stops(EXIT_NOT_FOUND, self.search, "zebra")
        self.site[asked] = b"### Error querying database"
        self.stops(EXIT_UPSTREAM, self.search, "zebra")
# ---------------- Virginia ----------------


VA = "https://law.lis.virginia.gov/api/CoVSectionsGetSectionDetailsJson/3.2-77.1"
VA_ACT = "https://legacylis.virginia.gov/cgi-bin/legp604.exe?"
VIRGINIA_OATS = "A stable shall keep oats for ten days."
SIDENOTE = "<p class='sidenote'>The chapters of the acts of assembly referenced in the historical citation may not constitute a comprehensive list.</p>"


class Virginia(StateCase):
    state = "us-va"
    act = "us-va/3.2"
    article = "3.2-77.1"

    def link(self, code: str, number: int) -> str:
        return f"<a href='http://LegacyLIS.virginia.gov/cgi-bin/legp604.exe?{code}+ful+CHAP{number:04d}'>{number}</a>"

    def page(self, *versions: tuple[str, str, str]) -> None:
        """(title, words, history) of each version that the service gives."""
        rows = [{"SectionNumber": "3.2-77.1", "SectionTitle": title, "Body": (f"<p>A. {words}</p>" if words else "") + f"<p>{history}.</p>{SIDENOTE}"} for title, words, history in versions]
        self.site[VA] = json.dumps({"TitleNumber": "3.2", "ChapterList": rows}).encode()

    def act_page(self, code: str, number: int, *clauses: str, signed: str = "Approved March 23, 2023") -> None:
        rows = "".join(f"<p>{n}. {c}</p>\n" for n, c in enumerate(("That § 3.2-77.1 of the Code of Virginia is amended and reenacted as follows:</p>\n<p>§ 3.2-77.1. Oats.</p>\n<p>1. The oats;</p>\n<p>2. The hay.", *clauses), 1))
        self.site[f"{VA_ACT}{code}+ful+CHAP{number:04d}"] = f"<html><body><p>VIRGINIA ACTS OF ASSEMBLY</p>\n<p>{signed}</p>\n{rows}</body></html>".encode()

    def history(self) -> str:
        return f"2008, c. 860; 2015, c. 12; 2023, cc. {self.link('231', 433)}, {self.link('231', 434)}"

    def test_the_act_tells_the_first_day(self) -> None:
        self.page(("Oats", VIRGINIA_OATS, self.history()))
        self.act_page("231", 433)
        self.act_page("231", 434, "That the provisions of this act shall apply to stables built on or after its effective date.")
        record, text = self.compare("2007-05-05", "2023-06-30", "2023-07-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"})
        self.assertIn(f"### 3.2-77.1 — § 3.2-77.1: Oats [in force since 20230701]\nA. {VIRGINIA_OATS}", text)
        self.assertNotIn(VIRGINIA_OATS, text.partition("## In force on 20230701")[0])
        self.assertIn("in effect from 2023-07-01", self.gaps(record))
        self.assertIn("That the provisions of this act shall apply to stables", text.partition(RULES)[2])
        self.assertIn("leave out acts whose words have expired", self.gaps(record))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-va/3.2-77.1", "--as-of", "20230630")

    def test_words_and_days_are_checked(self) -> None:
        self.page(("Oats", VIRGINIA_OATS, self.history()))
        self.act_page("231", 433)
        self.act_page("231", 434)
        record, _ = self.compare("2024-02-02")
        rest, file = self.told(record), self.file(record)
        self.assertEqual(self.check(f'"{VIRGINIA_OATS}" [§ 3.2-77.1]({file}#day1). {rest}', "2024-02-02"), "passed ")
        self.assertTrue(self.check(f'"{VIRGINIA_OATS.replace("ten", "two")}" [§ 3.2-77.1]({file}#day1). {rest}', "2024-02-02").startswith("blocked"))
        early, _ = self.compare("2023-02-02")
        self.assertTrue(self.check(f'"{VIRGINIA_OATS}" [§ 3.2-77.1]({self.file(early)}#day1). {self.told(early)}', "2023-02-02").startswith("blocked"))

    def test_the_clauses_of_an_act_on_its_start(self) -> None:
        self.page(("Oats", VIRGINIA_OATS, f"2008, c. 860; 2023, c. {self.link('231', 433)}"))
        for clause, before, after in (
            ("That the provisions of this act shall become effective on January 1, 2024.", "2023-12-31", "2024-01-01"),
            ("That an emergency exists and this act is in force from its passage.", "2023-03-22", "2023-03-23"),
        ):
            self.act_page("231", 433, clause)
            self.assertEqual(self.compare(before, after)[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"}, clause)
        for clause in (
            "That the provisions of the first enactment of this act shall become effective on January 1, 2024.",
            "That the provisions of this act shall not become effective unless reenacted by the 2024 Session.",
            "That the provisions of this act shall become effective on January 1, 2024, if a federal law is repealed.",
        ):
            self.act_page("231", 433, clause)
            self.assertEqual(self.compare("2024-05-05")[0]["act_status"], {"day1": "unknown", "today": "in_force"}, clause)

    def test_an_act_of_a_special_session_is_not_dated_by_guess(self) -> None:
        self.page(("Oats", VIRGINIA_OATS, f"2008, c. 860; 2021, Sp. Sess. I, c. {self.link('212', 427)}"))
        self.act_page("212", 427, signed="Approved March 31, 2021")
        self.assertEqual(self.compare("2021-08-01", "2022-05-01")[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"})

    def test_an_act_that_no_program_can_read(self) -> None:
        self.page(("Oats", VIRGINIA_OATS, "2008, c. 860; 2025, c. <a href='https://lis.virginia.gov/bill-details/20251/HB1/text/CHAP0554'>554</a>"))
        record, text = self.compare("2024-12-31", "2026-08-01")
        self.assertEqual(record["act_status"], {"day1": "unknown", "day2": "unknown", "today": "in_force"})
        self.assertIn("https://lis.virginia.gov/bill-details/20251/HB1/text/CHAP0554", self.gaps(record))
        self.assertFalse([a for a in self.asked if "//lis.virginia.gov" in a])

    def test_the_next_version_is_never_served_early(self) -> None:
        old, new = f"2008, c. 860; 2015, c. {self.link('151', 12)}", f"2008, c. 860; 2015, c. {self.link('151', 12)}; 2026, c. 1066"
        self.page(("(Effective until July 1, 2027) Oats", VIRGINIA_OATS, old), ("(Effective July 1, 2027) Oats", VIRGINIA_OATS.replace("ten", "forty"), new))
        self.act_page("151", 12, signed="Approved March 1, 2015")
        record, text = self.compare("2020-01-01")
        self.assertIn(VIRGINIA_OATS, text)
        self.assertNotIn("forty", text)
        self.assertEqual(record["decision"], "same")
        with mock.patch("fazan._law._today8", lambda: "20270801"):
            _, text = self.run_law("text", "us-va/3.2-77.1")
            self.assertIn("[in force since 20270701]\nA. A stable shall keep oats for forty days.", text)

    def test_a_section_that_has_not_begun_or_hangs_on_a_condition(self) -> None:
        self.page(("(Effective July 1, 2027) Oats", VIRGINIA_OATS, "2026, c. 1066"))
        record, text = self.run_law("text", "us-va/3.2-77.1")
        self.assertEqual(record["act_status"], "not_yet_in_force")
        self.assertNotIn(VIRGINIA_OATS, text)
        self.page(("(Effective July 1, 2027) Oats", VIRGINIA_OATS, "2008, c. 860; 2026, c. 1066"))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-va/3.2-77.1")
        for title in ("(Contingent effective date) Oats", "(For contingent expiration, see Acts 2020, c. 5) Oats", "(Delayed effective date) Oats"):
            self.page((title, VIRGINIA_OATS, "2008, c. 860"))
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-va/3.2-77.1")

    def test_repealed_missing_and_broken(self) -> None:
        self.page(("Repealed", "", f"Repealed by Acts 2021, Sp. Sess. I, cc. {self.link('212', 550)} and {self.link('212', 551)}, cl. 3, effective July 1, 2021"))
        record, _ = self.compare("2021-06-30", "2021-07-01")
        self.assertEqual(record["act_status"], {"day1": "unknown", "day2": "not_in_force", "today": "not_in_force"})
        self.site[VA] = b'{"TitleNumber":null,"TitleName":null,"ChapterList":[]}'
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-va/3.2-77.1")
        for body in (b"<html>Maintenance</html>", b'{"TitleNumber":null}'):
            self.site[VA] = body
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-va/3.2-77.1")
        self.page(("Oats", VIRGINIA_OATS, self.history()))
        self.site[f"{VA_ACT}231+ful+CHAP0434"] = b"<html><body>Virginia: service unavailable</body></html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-va/3.2-77.1", "--as-of", "20240202")

    def test_search_by_the_names_of_chapters(self) -> None:
        api = "https://law.lis.virginia.gov/api/"
        self.site[f"{api}CoVTitlesGetListOfJson"] = b'[{"TitleNumber":"1","TitleName":"General Provisions"},{"TitleNumber":"3.2","TitleName":"Agriculture and Food"}]'
        self.site[f"{api}CoVChaptersGetListOfJson/3.2"] = b'{"ChapterList":[{"ChapterNum":"1","ChapterName":"Offices"},{"ChapterNum":"7","ChapterName":"Stables"}]}'
        sections = [{"SectionNumber": n, "SectionTitle": t} for n, t in (("3.2-76", "Hay"), ("3.2-77.1", "(Effective until July 1, 2027) Oats"))]
        self.site[f"{api}CoVSectionsGetListOfJson/3.2/7"] = json.dumps({"ArticleList": [{"SubPartList": [{"SectionList": sections}]}]}).encode()
        for asked in ("3.2 oats stable", "agriculture oats stables"):
            self.assertEqual([(r["id"], r["title"]) for r in self.search(asked)][0], ("us-va/3.2-77.1", "Va. Code § 3.2-77.1: Oats (Stables)"))
        self.stops(EXIT_NOT_FOUND, self.search, "3.2 zebra")
        self.stops(EXIT_USAGE, self.search, "zebra")


# ---------------- Maryland ----------------


MD = "https://mgaleg.maryland.gov/"
BRAN = "A stable shall give a foal bran every day."
MORE_BRAN = "A stable shall give a foal bran every hour."


class Maryland(StateCase):
    """The files of the editions and acts are text here; the program that reads PDF files is not run."""

    state = "us-md"
    act = "us-md/GAG"
    article = "2-105"

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch("fazan._law.pdftotext", lambda source, *how, body: (body.decode().removeprefix("%PDF"), ""))
        patch.start()
        self.addCleanup(patch.stop)
        self.sessions = {f"{y}rs": [] for y in range(2019, 2028)}
        self.site[f"{MD}mgawebsite/Laws/About"] = "".join(f'<a href="/{code}/misc/billsmasterlist/legislation.json">JSON</a>' for code in self.sessions).encode()
        for year in range(2019, 2028):
            self.site[f"{MD}{year}RS/Statute_Web/ggp/1-101.pdf"] = b"%PDF"
            self.bills(year)

    def edition(self, words: str | None, *years: int, mark: str = "", more: str = "") -> None:
        for year in years:
            address = f"{MD}{year}RS/Statute_Web/gag/2-105.pdf"
            if words is None:
                self.site.pop(address, None)
            else:
                half = len(words) // 2 + words[len(words) // 2 :].index(" ")
                self.site[address] = f"%PDF                Article - Agriculture\n\n[Previous][Next]\n\n§2–105.{mark}\n\n       (a)    {words[:half]}\n\n\n                  -1-\n{words[half + 1 :]}\n\n       (b)    Bran is dry.\n{more}\n[Previous][Next]\n".encode()

    def bills(self, year: int, *acts: tuple[int, str, str]) -> None:
        """(number of the chapter, the section it touched, its own rules)."""
        rows = [{"BillNumber": "HB0900", "ChapterNumber": "", "Statutes": None}]
        for number, section, rules in acts:
            rows.append({"BillNumber": f"HB{number:04d}", "ChapterNumber": f"CH{number:04d}", "Statutes": [{"Article": {"Code": "gag", "Title": "Agriculture"}, "Sections": [{"Section": section}]}]})
            self.site[f"{MD}{year}RS/Chapters_noln/CH_{number}_hb{number:04d}e.pdf"] = f"AN ACT concerning Bran\nBY repealing and reenacting, with amendments,\nArticle – Agriculture\nSection 2–105\nSECTION 1. BE IT ENACTED BY THE GENERAL ASSEMBLY OF MARYLAND,\nThat the Laws of Maryland read as follows:\n2–105. This applies to foals.\n{rules}\nApproved by the Governor, May 2, {year}.\n– 3 –\n".encode()
        self.site[f"{MD}{year}rs/misc/billsmasterlist/legislation.json"] = json.dumps(rows).encode()

    def changed(self, rules: str = "SECTION 2. AND BE IT FURTHER ENACTED, That this Act shall apply only to a foal born on or after the effective date of this Act.\nSECTION 3. AND BE IT FURTHER ENACTED, That this Act shall take effect\nOctober 1, 2023.") -> None:
        self.edition(BRAN, *range(2019, 2024))
        self.edition(MORE_BRAN, *range(2024, 2028))
        self.bills(2023, (7, "2-105", rules), (8, "2-106", rules))

    def test_the_act_tells_the_day_between_two_editions(self) -> None:
        self.changed()
        record, text = self.compare("2023-09-30", "2023-10-01")
        self.assertEqual((record["decision"], record["article"], record["rules_found"]), ("choose", "§ 2-105", 2))
        self.assertIn(f"## In force on 20230930 (day1)\n\n### 2-105 — § 2-105 [text of the act since 20230101]\n(a) {BRAN}\n(b) Bran is dry.", text)
        self.assertIn(f"### 2-105 — § 2-105 [in force since 20231001]\n(a) {MORE_BRAN}\n(b) Bran is dry.", text)
        rules = text.partition(RULES)[2]
        self.assertIn("That this Act shall apply only to a foal born on or after", rules)
        self.assertNotIn("This applies to foals", rules)
        self.assertNotIn("chapter-8", rules)
        self.assertIn("struck", self.gaps(record))
        rest, file = f'"this Act shall apply only to a foal born on or after the effective date" [rule]({self.file(record)}#rule) ' + self.told(record), self.file(record)
        days = ("2023-09-30", "2023-10-01")
        self.assertEqual(self.check(f'"{BRAN}" [§ 2-105]({file}#day1). {rest}', *days), "passed ")
        self.assertTrue(self.check(f'"{MORE_BRAN}" [§ 2-105]({file}#day1). {rest}', *days).startswith("blocked"))
        self.assertTrue(self.check(f'"{BRAN.replace("foal", "horse")}" [§ 2-105]({file}#day1). {rest}', *days).startswith("blocked"))

    def test_an_act_without_one_plain_day(self) -> None:
        for rules in (
            "SECTION 2. AND BE IT FURTHER ENACTED, That Section 1 of this Act shall take effect October 1, 2023.\nSECTION 3. AND BE IT FURTHER ENACTED, That, except as provided in Section 2 of this Act, this Act shall take effect June 1, 2023.",
            "SECTION 2. AND BE IT FURTHER ENACTED, That this Act shall take effect October 1, 2023, contingent on the taking effect of Chapter 9.",
            "SECTION 2. AND BE IT FURTHER ENACTED, That this Act shall take effect July October 1, 2023.",
        ):
            self.changed(rules)
            record, text = self.compare("2023-11-01", "2024-02-02")
            self.assertEqual(record["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"}, rules)
            self.assertIn("[text of the act since 20240101]", text)  # not since the day of an older act
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-md/GAG/2-105", "--as-of", "20231101")

    def test_an_emergency_act_and_a_struck_number(self) -> None:
        self.changed("SECTION 2. AND BE IT FURTHER ENACTED, That bran is good.\nSECTION 2. 3. AND BE IT FURTHER ENACTED, That this Act is an emergency measure, is necessary for the immediate preservation of the public health, and shall take effect from the date it is enacted.")
        self.assertIn("[in force since 20230502]", self.compare("2023-05-02")[1])

    def test_two_editions_that_differ_without_an_act(self) -> None:
        self.changed()
        self.bills(2023)
        self.assertIn("name no act", self.gaps(self.compare("2023-11-01")[0]))

    def test_a_text_marked_with_its_day(self) -> None:
        later = f"§2–105.        // EFFECTIVE JUNE 30, 2025 PER CHAPTER 9 OF 2022 //\n\n       (a)    {MORE_BRAN}\n\n       (b)    Bran is dry.\n"
        self.edition(BRAN, *range(2019, 2026), mark="        IN EFFECT\n\n       // EFFECTIVE UNTIL JUNE 30, 2025 PER CHAPTER 9 OF 2022 //", more=later)
        self.edition(MORE_BRAN, 2026, 2027)
        record, text = self.compare("2025-06-29", "2025-06-30", "2025-07-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"})
        self.assertNotIn("EFFECTIVE UNTIL", text)
        self.assertIn(f"[in force since 20250701]\n(a) {MORE_BRAN}", text)
        self.edition(BRAN, 2024, mark="        // SUSPENDED //")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-md/GAG/2-105", "--as-of", "20240101")
        self.assertIn("'// SUSPENDED //'", self.gaps(self.compare("2024-05-05", "2025-08-08")[0]))

    def test_an_act_of_an_earlier_session_that_starts_later(self) -> None:
        later = f"§2–105.     ** TAKES EFFECT OCTOBER 1, 2025 PER CHAPTER 9 OF 2024 **\n\n       (a)    {MORE_BRAN}\n\n       (b)    Bran is dry.\n"
        self.edition(BRAN, *range(2019, 2026), mark="     IN EFFECT", more=later)
        self.edition(MORE_BRAN, 2026, 2027)
        _, text = self.compare("2025-09-30", "2025-10-01")
        self.assertIn(f"## In force on 20250930 (day1)\n\n### 2-105 — § 2-105 [text of the act since 20250101]\n(a) {BRAN}\n(b) Bran is dry.\n\n##", text)
        self.assertIn(f"[in force since 20251001]\n(a) {MORE_BRAN}", text)

    def test_what_starts_on_1_january_is_not_served_before(self) -> None:
        self.edition(BRAN, *range(2019, 2027))
        self.edition(MORE_BRAN, 2027)
        self.bills(2026, (7, "2-105", "SECTION 2. AND BE IT FURTHER ENACTED, That this Act shall take effect January 1, 2027."))
        record, text = self.compare("2020-05-05")
        self.assertEqual(record["decision"], "same")
        self.assertNotIn("every hour", text)

    def test_the_next_edition_is_not_out(self) -> None:
        self.edition(BRAN, *range(2019, 2027))
        del self.site[f"{MD}2027RS/Statute_Web/ggp/1-101.pdf"]
        self.assertIn(BRAN, self.run_law("text", "us-md/GAG/2-105")[1])
        self.bills(2026, (7, "2-101 through 2-110", "SECTION 2. AND BE IT FURTHER ENACTED, That this Act shall take effect June 1, 2026."))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-md/GAG/2-105")
        self.assertIn("The edition of 1 January 2027 is not out", self.gaps(self.compare("2024-05-05")[0]))

    def test_not_yet_gone_and_never_there(self) -> None:
        self.edition(MORE_BRAN, 2022, 2023)
        self.bills(2021, (5, "2-105", "SECTION 2. AND BE IT FURTHER ENACTED, That this Act shall take effect October 1, 2021."))
        self.bills(2023, (6, "2-105", "SECTION 2. AND BE IT FURTHER ENACTED, That this Act shall take effect July 1, 2023."))
        record, _ = self.compare("2020-05-05", "2021-09-30", "2021-10-01", "2023-07-01")
        self.assertEqual(list(record["act_status"].values()), ["not_yet_in_force", "not_yet_in_force", "in_force", "not_in_force", "not_in_force"])
        self.edition(None, *range(2019, 2028))
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-md/GAG/2-105")
        self.edition(BRAN, 2026, 2027)
        self.assertEqual(self.compare("2018-05-05")[0]["act_status"], {"day1": "unknown", "today": "in_force"})

    def test_a_broken_answer_is_a_failure(self) -> None:
        self.changed()
        self.site[f"{MD}2023rs/misc/billsmasterlist/legislation.json"] = b"<html>Maintenance</html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-md/GAG/2-105", "--as-of", "20231101")
        self.site[f"{MD}2027RS/Statute_Web/gag/2-105.pdf"] = "%PDF§2–106.\n\n       (a) Hay.".encode()
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-md/GAG/2-105")

    def test_a_section_in_a_range(self) -> None:
        from fazan.us_states_md import touches

        for listed, section, held in (("14-1001 through 14-1014", "14-1005", True), ("14-1001 through 14-1014", "14-1015", False), ("5-6D-01 through 5-6D-09", "5-6D-09", True), ("5-6D-01 through 5-6D-09", "5-605", False), ("8-203", "8-203.1", False), ("8-203.1", "8-203.1", True)):
            self.assertEqual(touches(listed, section), held, (listed, section))

    def test_search(self) -> None:
        self.site[f"{MD}mgawebsite/Search/FullText?dropXSL=no&isadvanced=n&rpp=500&pr=mgasearch&query=bran&order=r&page=1"] = b"Results <a href='https://mgaleg.maryland.gov/2025RS/Statute_Google/gag/2-105.pdf'></a><a href='https://mgaleg.maryland.gov/2020RS/Statute_Web/gag/2-105.pdf'></a><a href='https://mgaleg.maryland.gov/2020RS/bills/hb/hb0001E.pdf'></a>"
        self.assertEqual([(r["id"], r["title"]) for r in self.search("bran")], [("us-md/GAG/2-105", "Md. Code, Agriculture § 2-105")])


# ---------------- Louisiana ----------------


LA = "https://legis.la.gov/legis/"
TACK = "A stable shall clean its tack once a week."


class Louisiana(StateCase):
    """The site finds a section by a form: the answer of the second request is the page of the section."""

    state = "us-la"
    act = "us-la/RS"
    article = "3:77.1"

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch("fazan._law.pdf_text", lambda body, **_: body.decode().removeprefix("%PDF"))
        patch.start()
        self.addCleanup(patch.stop)
        self.asked_for: list[dict[str, str]] = []
        self.through = "2026 Regular Session"
        self.law = b""

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        if "LawSearch" not in url:
            return super().get(url, **how)
        self.asked.append(url)
        fields = dict(parse_qsl((how.get("body") or b"").decode()))
        self.asked_for.append(fields)
        labels = "".join(f'<label for="x_cbLaws_{n}">{name}</label>' for n, name in ((1, "Civil Code"), (9, "Revised Statutes"), (10, "Senate Rules")))
        form = f'<form><input type="hidden" name="__VIEWSTATE" value="v{len(self.asked_for)}">{labels}<span>Laws have been updated through the {self.through}<!--x-->.</span>'
        when = {RETRIEVED_AT: "2026-12-25T00:00:00Z"}
        if any(k.endswith("btnViewLaw") for k in fields):
            if fields["ctl00$ctl00$PageBody$PageContent$tbSecondNumber"] != "77.1" or not self.law:
                return 200, (form + "* The law was not found.").encode(), when, url
            return 200, self.law, when, "https://legis.la.gov/Legis/Law.aspx?d=500"
        if "LawSearchList" in url:
            row = '<a href="law.aspx?d=500">RS 3:77.1</a><a href="law.aspx?d=500">Tack</a>' if "tack" in fields["ctl00$ctl00$PageBody$PageContent$tbText"] else ""
            return 200, f"Search for x in RS There are 1 sections of law in this list {row}".encode(), when, url
        return 200, form.encode(), when, url

    def page(self, *after: str, words: str = TACK, title: str = "§77.1.  Tack", number: str = "RS 3:77.1") -> None:
        body = "".join(f"<p>{p}</p>" for p in (title, *([f"A. {words}"] if words else []), *after))
        self.law = f'<html><span id="ctl00_PageBody_LabelName">{number}</span><span id="ctl00_PageBody_LabelDocument"><div>{body}</div></span></html>'.encode()

    def bill(self, year: int, number: int, says: str, *sections: str) -> None:
        self.site[f"{LA}BillInfo.aspx?s={year % 100:02d}RS&b=ACT{number}&sbi=y"] = f'<html><span id="x_LabelSession">{year} Regular Session</span><a href="ViewDocument.aspx?d=9{number}">HB1 Act </a><a href="ViewDocument.aspx?d=1">HB1 Enrolled</a><td>{says}</td><td>Becomes Act No. {number}.</td></html>'.encode()
        self.site[f"{LA}ViewDocument.aspx?d=9{number}"] = ("%PDFBe it enacted by the Legislature of Louisiana:\n" + "\n".join(f"Section {n}. {s}" for n, s in enumerate(("R.S. 3:77.1 is hereby amended and reenacted to read as follows:\n§77.1. Tack", *sections), 1)) + "\nSPEAKER OF THE HOUSE OF REPRESENTATIVES").encode()

    def test_the_page_of_the_act_tells_the_first_day(self) -> None:
        self.page("Acts 2006, No. 141, §1; Acts 2024, No. 163, §1.")
        self.bill(2024, 163, "Effective date: 08/01/2024.", "This Act applies only to tack bought on or after its effective date.")
        record, text = self.compare("2024-07-31", "2024-08-01")
        self.assertEqual((record["article"], record["act_status"]), ("§ 3:77.1", {"day1": "unknown", "day2": "in_force", "today": "in_force"}))
        self.assertIn(f"### 3:77.1 — § 3:77.1: Tack [in force since 20240801]\nA. {TACK}", text)
        self.assertIn("This Act applies only to tack bought", text.partition(RULES)[2])
        self.assertNotIn("SPEAKER", text)
        self.assertEqual(self.asked_for[-1]["ctl00$ctl00$PageBody$PageContent$tbFirstNumber"], "3")
        record, _ = self.compare("2024-08-01")
        rest, file = self.told(record), self.file(record)
        self.assertEqual(self.check(f'"{TACK}" [§ 3:77.1]({file}#day1). {rest}', "2024-08-01"), "passed ")
        self.assertTrue(self.check(f'"{TACK.replace("week", "year")}" [§ 3:77.1]({file}#day1). {rest}', "2024-08-01").startswith("blocked"))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-la/RS/3:77.1", "--as-of", "20240731")

    def test_the_days_in_a_history(self) -> None:
        self.bill(2006, 141, "Effective date 8-15-2006.")
        self.bill(2024, 5, "Effective date: See Act.")
        for history, before, first in (
            ("Added by Acts 2024, No. 5, §1, eff. June 23, 2024.", "2024-06-22", "2024-06-23"),
            ("Acts 2006, No. 141, §1; Acts 2024, No. 5, §1, eff. June 23, 2024, §2, eff. Jan. 1, 2025.", "2024-12-31", "2025-01-01"),
        ):
            self.page(history)
            status = self.compare(before, first)[0]["act_status"]
            self.assertEqual((status["day1"], status["day2"]), ("not_yet_in_force" if history.startswith("Added") else "unknown", "in_force"), history)
        self.page("Acts 2024, No. 5, §1, eff. June 23, 2024, §2.")  # the second section has no day here
        self.assertEqual(self.compare("2025-05-05")[0]["act_status"]["day1"], "unknown")

    def test_before_the_first_act_listed_nothing_is_known(self) -> None:
        self.page("Acts 2006, No. 141, §1.")
        self.bill(2006, 141, "Effective date 8-15-2006.")
        record, text = self.compare("2005-05-05", "2007-05-05")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"]), ("unknown", "in_force"))
        self.assertIn("[in force since 20060815]", text)

    def test_a_change_that_has_not_started(self) -> None:
        self.page("Acts 2006, No. 141, §1; Acts 2026, No. 9, §1, eff. Jan. 1, 2027.")
        self.bill(2006, 141, "Effective date 8-15-2006.")
        self.bill(2026, 9, "Effective date: 01/01/2027.")
        record, text = self.compare("2025-05-05")
        self.assertEqual(record["act_status"], {"day1": "unknown", "today": "unknown"})
        self.assertNotIn(TACK, text)

    def test_the_notes_of_the_site(self) -> None:
        self.page("Acts 2006, No. 141, §1, eff. June 1, 2006.", "NOTE: Subsection A as amended by Acts 2022, No. 1, §1, eff. through June 30, 2024.", "NOTE: See Acts 2006, No. 141, §3, regarding applicability.")
        record, text = self.compare("2024-05-05", "2025-05-05")
        self.assertEqual(record["act_status"], {"day1": "unknown", "day2": "unknown", "today": "unknown"})
        self.page("Acts 2006, No. 141, §1, eff. June 1, 2006.", "NOTE: See Acts 2006, No. 141, §3, regarding applicability.")
        record, text = self.compare("2024-05-05")
        self.assertIn("regarding applicability", self.gaps(record))
        self.assertNotIn("\nNOTE", text)

    def test_how_far_the_site_has_worked(self) -> None:
        self.page("Acts 2006, No. 141, §1, eff. June 1, 2006.")
        self.through = "2025 First Extraordinary Session"
        self.assertIn("updated through the 2025 First Extraordinary Session", self.gaps(self.compare("2024-05-05")[0]))
        self.assertIsNone(self.run_law("text", "us-la/RS/3:77.1")[0]["unmerged_changes"])
        self.assertEqual(self.run_law("text", "us-la/RS/3:77.1", "--as-of", "20251231")[0]["unmerged_changes"], [])

    def test_repealed_missing_and_broken(self) -> None:
        self.page(words="", title="§77.1.  Repealed by Acts 2024, No. 103, §3.")
        self.bill(2024, 103, "Effective date: 08/01/2024.")
        record, _ = self.compare("2024-07-31", "2024-08-01")
        self.assertEqual(record["act_status"], {"day1": "unknown", "day2": "not_in_force", "today": "not_in_force"})
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-la/RS/3:78")
        self.page(number="RS 3:78")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-la/RS/3:77.1")
        self.page("Acts 2024, No. 163, §1.")  # the page of the act is not there
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-la/RS/3:77.1")
        self.page("Acts 2006, No. 141, §1.", title="§77.1.  Tack", words=f"{TACK}</p><p>§77.1.  Tack</p><p>B. Later words.")
        self.assertIn("more than one text", self.gaps(self.compare("2024-05-05")[0]))

    def test_search(self) -> None:
        self.assertEqual(self.search("tack"), [{"id": "us-la/RS/3:77.1", "title": "La. RS 3:77.1: Tack", "citation_url": f"{LA}Law.aspx?d=500"}])
        self.assertEqual({k.rpartition("$")[2] for k, v in self.asked_for[-1].items() if v == "on"}, {"1", "9"})
        self.stops(EXIT_NOT_FOUND, self.search, "zebra")


# ---------------- South Carolina ----------------


SC = "https://www.scstatehouse.gov/"
SALT = "A stable shall give each horse a block of salt."


class SouthCarolina(StateCase):
    state = "us-sc"
    act = "us-sc/47"
    article = "47-9-77"

    def setUp(self) -> None:
        super().setUp()
        self.current("2026")

    def current(self, year: str) -> None:
        self.site[f"{SC}code/statmast.php"] = f"<p>The code is now current through the {year} Session of the General Assembly.</p>".encode()

    def chapter(self, *sections: tuple[str, ...], number: str = "47-9-77") -> None:
        """(title, the lines below it) of each text; the last line of one is followed by the name of an article."""
        parts = "".join(f'<span style="font-weight: bold;"> SECTION {number}.</span> {title}<br /><br />\n' + "".join(f"\t{x}<br /><br />\n" for x in lines) + '<div style="text-align: center;">ARTICLE 3</div><br />\n' for title, *lines in sections)
        self.site[f"{SC}code/t47c009.php"] = f'<html><body><span style="font-weight: bold;"> SECTION 47-9-10.</span> Name.<br /><br />\n\tHorses.<br /><br />\n{parts}<div id="footer">South Carolina Legislative Services Agency</div></body></html>'.encode()

    def bill(self) -> None:
        self.site[f"{SC}sess125_2023-2024/bills/3569.htm"] = b"<html><p>Act No. 184</p><p>SECTION 1. Section 47-9-77 of the S.C. Code is amended to read:</p><p>Section 47-9-77. This applies.</p><p>SECTION 2. This act applies only to horses bought after June 30, 2024.</p><p>SECTION 3. This act takes effect upon approval by the Governor.</p><p>Ratified the 14th day of May, 2024.</p></html>"

    def test_the_words_are_proven_back_to_the_last_change(self) -> None:
        self.chapter(("Salt.", f"(A) {SALT}", "HISTORY: 1986 Act No. 336, SECTION 1; 2024 Act No. 184 (H.3569), SECTION 2, eff May 18, 2024.", "Effect of Amendment", "2024 Act No. 184 added the salt."))
        self.bill()
        record, text = self.compare("1980-01-01", "2024-05-17", "2024-05-18")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"})
        self.assertIn(f"### 47-9-77 — § 47-9-77: Salt [in force since 20240518]\n(A) {SALT}\n\n> [South Carolina note, not law] HISTORY: 1986", text)
        self.assertNotIn("ARTICLE 3", text)
        rules = text.partition(RULES)[2]
        self.assertIn("This act applies only to horses bought after June 30, 2024.", rules)
        self.assertNotIn("Ratified", rules)
        record, _ = self.compare("2024-05-18")
        rest, file = self.told(record) + f' "This act applies only to horses bought after June 30, 2024" [rule]({self.file(record)}#rule)', self.file(record)
        self.assertEqual(self.check(f'"{SALT}" [§ 47-9-77]({file}#day1). {rest}', "2024-05-18"), "passed ")
        self.assertTrue(self.check(f'"{SALT.replace("salt", "sugar")}" [§ 47-9-77]({file}#day1). {rest}', "2024-05-18").startswith("blocked"))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-sc/47-9-77", "--as-of", "20240517")

    def test_the_days_in_a_history(self) -> None:
        for told, before, first in (
            ("eff upon approval (became law without the Governor's signature on June 1, 2024)", "2024-05-31", "2024-06-01"),
            ("eff May 18, 2024; 2024 Act No. 190, SECTION 1, eff October 1, 2024", "2024-09-30", "2024-10-01"),
        ):
            self.chapter(("Salt.", SALT, f"HISTORY: 1962 Code SECTION 6-1; 2024 Act No. 184, SECTION 2, {told}."))
            self.assertEqual(self.compare(before, first)[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"}, told)
        self.chapter(("Salt.", SALT, "HISTORY: 1962 Code SECTION 6-1; 2024 Act No. 184, SECTION 2, eff sixty days after approval."))
        self.assertEqual(self.compare("2025-01-01")[0]["act_status"]["day1"], "unknown")
        self.assertEqual(self.compare("1950-01-01")[0]["act_status"]["day1"], "unknown")  # an older code had the section

    def test_two_texts_with_their_days(self) -> None:
        old = ("Salt.", "Section effective until January 1, 2027. See, also, section 47-9-77 effective January 1, 2027.", SALT, "HISTORY: 1986 Act No. 336, SECTION 1; 2013 Act No. 98, SECTION 1, eff June 24, 2013.")
        new = ("Salt.", "Section effective January 1, 2027. See, also, section 47-9-77 effective until January 1, 2027.", SALT.replace("a block", "two blocks"), "HISTORY: 1986 Act No. 336, SECTION 1; 2026 Act No. 9, SECTION 1, eff January 1, 2027.")
        self.chapter(old, new)
        record, text = self.compare("2020-01-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "in_force"})
        self.assertNotIn("two blocks", text)
        self.assertNotIn("Section effective", text)
        with mock.patch("fazan._law._today8", lambda: "20270202"):
            self.assertIn("two blocks", self.run_law("text", "us-sc/47-9-77")[1])
        self.chapter(old[:1] + old[2:], new[:1] + new[2:])
        self.assertIn("more than one text", self.gaps(self.compare("2020-01-01")[0]))

    def test_a_paragraph_with_two_wordings_and_a_section_to_come(self) -> None:
        for mark in ("(B)(3) effective until January 1, 2027.", "Text of (B)(3) effective from January 1, 2027, until January 1, 2030, pursuant to 2026 Act 109."):
            self.chapter(("Salt.", SALT, mark, "(3) More.", "HISTORY: 1986 Act No. 336, SECTION 1."))
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-sc/47-9-77")
        self.chapter(("Salt.", "Section effective January 1, 2027.", SALT, "HISTORY: 2026 Act No. 9, SECTION 1, eff January 1, 2027."))
        self.assertEqual(self.run_law("text", "us-sc/47-9-77")[0]["act_status"], "not_yet_in_force")

    def test_how_far_the_code_goes(self) -> None:
        self.current("2025")
        self.chapter(("Salt.", SALT, "HISTORY: 1986 Act No. 336, SECTION 1, eff April 21, 1986."))
        self.assertIn("current through the session of 2025", self.gaps(self.compare("2024-01-01")[0]))
        self.assertIsNone(self.run_law("text", "us-sc/47-9-77")[0]["unmerged_changes"])

    def test_repealed_missing_and_broken(self) -> None:
        self.chapter(("Repealed by 2024 Act No. 7, SECTION 4, eff May 3, 2024.",))
        self.assertEqual(self.compare("2024-05-02", "2024-05-03")[0]["act_status"], {"day1": "unknown", "day2": "not_in_force", "today": "not_in_force"})
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-sc/47-9-78")
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-sc/47-10-10")
        self.site[f"{SC}code/t47c009.php"] = b"<html>Maintenance</html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-sc/47-9-77")
        self.site[f"{SC}code/statmast.php"] = b"<html>Maintenance</html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-sc/47-9-77")

    def test_search(self) -> None:
        self.chapter(("Block of salt.", SALT, "HISTORY: 1986 Act No. 336, SECTION 1."))
        address = f"{SC}query.php?op=codeoflawssearch&searchtext={{}}&conid=0&start=0&perpage=20&category=CODEOFLAWS"
        self.site[address.format("block%20of%20salt")] = b'1 match found. <a href="/query.php?op=x&key=47-9&perpage=20">CHAPTER 9 - Horses</a>'
        self.assertEqual(self.search("block of salt"), [{"id": "us-sc/47-9-77", "title": "S.C. Code § 47-9-77: Block of salt (CHAPTER 9 - Horses)", "citation_url": f"{SC}code/t47c009.php"}])
        self.site[address.format("zebra")] = b"0 matches found."
        self.stops(EXIT_NOT_FOUND, self.search, "zebra")


# ---------------- Delaware ----------------


DE = "https://delcode.delaware.gov/"
DE_ACT = "https://legis.delaware.gov/SessionLaws?volume={}&chapter={}"
CARROT = "A stable shall give a horse a carrot on Sunday."


class Delaware(StateCase):
    state = "us-de"
    act = "us-de/3"
    article = "977"

    def setUp(self) -> None:
        super().setUp()
        self.site[DE] = b'<div class="title-links"><a href="&#xA; title3/index.html&#xA; ">Title 3 - Horses</a></div><p>This version includes all acts enacted as of October 01, 2026, up to and including 85 Del. Laws, c. 550.</p>'
        self.site[f"{DE}title3/index.html"] = b'<div class="title-links"><a href="../title3/c005/index.html">Chapter 5. Feed</a></div><div class="title-links"><a href="../title3/c011/index.html">Chapter 11. Stalls</a></div>'
        self.site[f"{DE}title3/c005/index.html"] = b'<div class="title-links"><a href="../../title3/c005/sc01/index.html">Subchapter I. Hay</a></div><div class="title-links"><a href="../../title3/c005/sc02/index.html">Subchapter II. Treats</a></div>'
        self.site[f"{DE}title3/c005/sc01/index.html"] = self.html(("501", "Hay", "Hay.", ((70, 5),)), ("520", "Straw", "Straw.", ((70, 5),)))

    def html(self, *sections: tuple[str, str, str, tuple[tuple[int, int], ...]]) -> bytes:
        parts = "".join(
            f'<div class="Section"><div class="SectionHead" id="{number}">\n § \n {number}. {title}.</div>' + (f'<p class="subsection">(a) {words}</p>' if words else "")
            + "".join(f'<a href="{DE_ACT.format(v, c)}">{v} Del. Laws, c. {c},\n § \n 1</a>; ' for v, c in acts) + "</div><br>"
            for number, title, words, acts in sections
        )
        return f'<html><div id="CodeBody">{parts}</div></html>'.encode()

    def page(self, *versions: tuple[str, str, tuple[tuple[int, int], ...]]) -> None:
        self.site[f"{DE}title3/c005/sc02/index.html"] = self.html(("950", "Apples", "Apples.", ((70, 5),)), *(("977", *v) for v in versions), ("990A", "Sugar", "Sugar.", ((70, 5),)))

    def law(self, volume: int, chapter: int, signed: str, *sections: str) -> None:
        body = "".join(f"<p><span>{x}</span></p>" for x in ("LAWS OF DELAWARE", f"VOLUME {volume}", f"CHAPTER {chapter}", "Section 1. Amend § 977, Title 3 of the Delaware Code as follows:", "§ 977. Carrots. This applies.", *(f"Section {n}. {s}" for n, s in enumerate(sections, 2)), f"Approved {signed}"))
        self.site[DE_ACT.format(volume, chapter)] = f'<html><div class="sfContentBlock">{body}</div></html>'.encode()

    def test_the_act_tells_when_it_was_enacted(self) -> None:
        self.page(("Carrots", CARROT, ((70, 5), (84, 319))))
        self.law(84, 319, "June 24, 2024", 'This Act applies only to a horse <span style="text-decoration: line-through">sold</span>born after 2020.')
        self.law(70, 5, "March 1, 1995")
        record, text = self.compare("1990-01-01", "2024-06-23", "2024-06-24")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"})
        self.assertIn(f"### 977 — § 977: Carrots [in force since 20240624]\n(a) {CARROT}\n\n> [Delaware note, not law] 70 Del. Laws, c. 5, § 1; 84 Del. Laws, c. 319, § 1", text)
        self.assertIn("This Act applies only to a horse born after 2020.\n", text.partition(RULES)[2])
        record, _ = self.compare("2024-06-24")
        rest, file = self.told(record) + f' "This Act applies only to a horse born after 2020" [rule]({self.file(record)}#rule)', self.file(record)
        self.assertEqual(self.check(f'"{CARROT}" [§ 977]({file}#day1). {rest}', "2024-06-24"), "passed ")
        self.assertTrue(self.check(f'"{CARROT.replace("Sunday", "Monday")}" [§ 977]({file}#day1). {rest}', "2024-06-24").startswith("blocked"))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-de/3/977", "--as-of", "20240623")

    def test_the_sentence_of_an_act_on_its_start(self) -> None:
        self.page(("Carrots", CARROT, ((70, 5), (84, 319))))
        for says, before, first in (
            ("This Act takes effect on January 1, 2025.", "2024-12-31", "2025-01-01"), ("This Act takes effect 30 days after its enactment into law.", "2024-07-23", "2024-07-24"),
            ("This Act takes effect immediately on its enactment into law.", "2024-06-23", "2024-06-24"),
        ):
            self.law(84, 319, "June 24, 2024", says)
            self.assertEqual(self.compare(before, first)[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"}, says)
        for says in ("Sections 1 and 3 take effect 90 days after its enactment into law.", "This Act takes effect on January 1, 2025, if funds are given.", "This Act expires on June 30, 2025.", "This Act is effective for tax years after 2024."):
            self.law(84, 319, "June 24, 2024", says)
            self.assertEqual(self.compare("2025-08-08")[0]["act_status"]["day1"], "unknown", says)

    def test_the_two_years_of_a_volume(self) -> None:
        self.page(("Carrots", CARROT, ((70, 5), (84, 319))))
        self.law(84, 319, "June 24, 2024")
        self.assertIn("in effect from 2024-06-24", self.gaps(self.compare("2023-08-08")[0]))
        self.site[DE_ACT.format(84, 319)] = b"<html>Session law without a text</html>"
        self.assertEqual(self.compare("2023-08-08", "2025-08-08")[0]["act_status"], {"day1": "unknown", "day2": "unknown", "today": "unknown"})

    def test_two_texts_with_their_days(self) -> None:
        self.page(("Carrots [Effective until Mar. 9, 2027]", CARROT, ((70, 5),)), ("Carrots [Effective Mar. 9, 2027]", CARROT.replace("a carrot", "two carrots"), ((70, 5), (85, 40))))
        self.law(70, 5, "March 1, 1995")
        self.law(85, 40, "September 9, 2025", "This Act takes effect 18 months after its enactment into law.")
        record, text = self.compare("2024-01-01")
        self.assertEqual(record["decision"], "same")
        self.assertNotIn("two carrots", text)
        with mock.patch("fazan._law._today8", lambda: "20270401"):
            self.assertIn("[in force since 20270309]\n(a) A stable shall give a horse two carrots", self.run_law("text", "us-de/3/977")[1])
        self.page(("Carrots [Effective until fulfillment of the contingency in 85 Del. Laws, c. 371, § 3]", CARROT, ((70, 5),)), ("Carrots [Effective upon fulfillment of the contingency]", CARROT, ((70, 5),)))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-de/3/977")

    def test_how_far_the_code_goes(self) -> None:
        self.page(("Carrots", CARROT, ((70, 5),)))
        self.law(70, 5, "March 1, 1995")
        self.assertIsNone(self.run_law("text", "us-de/3/977")[0]["unmerged_changes"])
        self.assertEqual(self.run_law("text", "us-de/3/977", "--as-of", "20261001")[0]["unmerged_changes"], [])

    def test_repealed_missing_and_broken(self) -> None:
        self.page(("Carrots [Repealed]", "", ((70, 5), (84, 319))))
        self.law(84, 319, "June 24, 2024")
        self.assertEqual(self.compare("2024-06-23", "2024-06-24")[0]["act_status"], {"day1": "unknown", "day2": "not_in_force", "today": "not_in_force"})
        for number in ("978", "530", "1101", "101"):
            self.site[f"{DE}title3/c011/index.html"] = self.html(("1102", "Doors", "Doors.", ((70, 5),)))
            self.stops(EXIT_NOT_FOUND, self.run_law, "text", f"us-de/3/{number}")
        self.site[f"{DE}title3/c005/sc02/index.html"] = b"<html>Maintenance</html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-de/3/977")
        self.page(("Carrots", CARROT, ((84, 319),)))
        self.law(84, 318, "June 24, 2024")
        self.site[DE_ACT.format(84, 319)] = self.site[DE_ACT.format(84, 318)]
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-de/3/977")

    def test_search_by_the_names(self) -> None:
        self.site[f"{DE}title3/c011/index.html"] = self.html(("1102", "Doors of stalls", "Doors.", ((70, 5),)), ("1103", "Paint", "Paint.", ((70, 5),)))
        rows = self.search("3 stalls doors")
        self.assertEqual((rows[0]["id"], rows[0]["title"]), ("us-de/3/1102", "3 Del. C. § 1102: Doors of stalls (Chapter 11. Stalls)"))
        self.stops(EXIT_NOT_FOUND, self.search, "3 zebra")
        self.stops(EXIT_USAGE, self.search, "zebra")


# ---------------- Kansas ----------------


KANSAS = "https://ksrevisor.gov/"
KANSAS_OATS = "(a) A stable shall give each horse a bucket of oats."
KANSAS_HISTORY = "L. 1977, ch. 179, § 5; L. 2020, ch. 9, § 1; L. 2020, ch. 15, § 2; April 23."


class Kansas(StateCase):
    state = "us-ks"
    act = "us-ks/47"
    article = "47-3,101"

    def setUp(self) -> None:
        super().setUp()
        self.current("2026")
        self.site[f"{KANSAS}statutes/ksa_ch47.html"] = b"""<ul><li><a class="collapsed" role="button">Article 3.</a><ul>
            <li>\n 47-3,101\n <a href="/statutes/chapters/ch47/047_003_0101.html">\n Oats.\n </a></li>
            <li>\n 47-3,120 through 47-3,123\n <a href="/statutes/chapters/ch47/047_003_0120.html">\n Repealed.\n </a></li></ul></li></ul>"""

    def current(self, year: str) -> None:
        self.site[f"{KANSAS}ksa.html"] = f"<p>These statutes include amendments and new laws enacted during the {year} legislative session.</p>".encode()

    def section(self, *lines: str, history: str = KANSAS_HISTORY, number: str = "47-3,101", title: str = "Oats of a horse.", notes: tuple[str, ...] = (), more: str = "", file: str = "047_003_0101") -> None:
        first, *rest = lines or ("",)
        named = "".join(f'<p class="ksa_8pt_body">\n {n}\n</p>' for n in notes)
        self.site[f"{KANSAS}statutes/chapters/ch47/{file}.html"] = f"""<html><body><div class="ksa"><div id="print"><div>
            <p class="ksa_stat"><span class="stat_number">\n {number}.\n </span><span class="stat_caption">\n {title}\n </span>\n {first}\n</p>
            {''.join(f'<p class="ksa_stat">{x}</p>' for x in rest)}{more}
            <p class="ksa_stat_hist"><span class="history">\n History:\n </span>\n {history}\n</p></div></div>
            {f'<p class="ksa_8pt_title">Revisor&#8217;s Note:</p>{named}' if notes else ''}
            <p class="ksa_8pt_ca">CASE ANNOTATIONS</p><p class="ksa_8pt_body">1. Oats cited. State v. Nag, 1 Kan. 1.</p></div></body></html>""".encode()

    def test_the_last_act_alone_proves_the_words(self) -> None:
        self.section(KANSAS_OATS, "(b) Hay is no oats.")
        record, text = self.compare("1970-01-01", "2020-04-22", "2020-04-23")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"})
        self.assertIn(f"### 47-3,101 — § 47-3,101: Oats of a horse [in force since 20200423]\n{KANSAS_OATS}\n(b) Hay is no oats.\n\n> [Kansas note, not law] History: L. 1977", text)
        self.assertNotIn("CASE ANNOTATIONS", text)
        self.assertNotIn("State v. Nag", text)
        self.assertIn("L. 2020, ch. 15, in effect from 2020-04-23 (https://www.sos.ks.gov/publications/session-laws.html)", self.gaps(record))
        record, _ = self.compare("2020-04-23")
        rest, file = self.told(record), self.file(record)
        self.assertEqual(self.check(f'"{KANSAS_OATS}" [K.S.A. 47-3,101]({file}#day1). {rest}', "2020-04-23"), "passed ")
        self.assertTrue(self.check(f'"{KANSAS_OATS.replace("bucket", "barrel")}" [K.S.A. 47-3,101]({file}#day1). {rest}', "2020-04-23").startswith("blocked"))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ks/47-3,101", "--as-of", "20200422")

    def test_the_days_in_a_history(self) -> None:
        for history, before, first in (
            ("L. 1977, ch. 179, § 5; L. 2019, ch. 9, § 1; January 1, 2020.", "2019-12-31", "2020-01-01"),
            ("R.S. 1923, 47-301; L. 2018, ch. 9, § 1; July 1.", "2018-06-30", "2018-07-01"),
        ):
            self.section(KANSAS_OATS, history=history)
            self.assertEqual(self.compare(before, first)[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"}, history)
        for history in ("L. 1977, ch. 179, § 5; L. 2026, ch. 9, § 1.", "L. 2026, ch. 9, § 1; July 1; something else."):
            self.section(KANSAS_OATS, history=history)
            self.assertEqual(self.compare("2026-12-01")[0]["act_status"]["day1"], "unknown", history)
        self.section(KANSAS_OATS, history="L. 1977, ch. 179, § 5; L. 2026, ch. 9, § 1; July 1, 2027.")  # shown before its day
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ks/47-3,101")
        self.section(KANSAS_OATS, history="G.S. 1868, ch. 7, § 1; R.S. 1923, 47-301.")
        record, _ = self.compare("1900-01-01", "2000-01-01")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"]), ("unknown", "in_force"))

    def test_what_the_revisor_notes_on_the_versions(self) -> None:
        over = "Section was also amended by L. 2020, ch. 8, § 2, but that version was repealed by L. 2020, ch. 15, § 26."
        self.section(KANSAS_OATS, notes=(over,))
        self.assertNotIn("the revisor notes", self.gaps(self.compare("2021-01-01")[0]))
        self.section(KANSAS_OATS, notes=("Section was amended multiple times in the 2020 session, see also 47-3,101a.",))
        self.assertIn("see also 47-3,101a", self.gaps(self.compare("2021-01-01")[0]))
        self.section(KANSAS_OATS, notes=("CAUTION: Section was amended by L. 2025, ch. 105, § 5, to be effective on July 1, 2026.",))
        self.assertEqual(self.compare("2026-06-30", "2026-07-01")[0]["act_status"], {"day1": "in_force", "day2": "unknown", "today": "unknown"})

    def test_a_table_keeps_its_columns(self) -> None:
        self.section(KANSAS_OATS, more='<ul class="leaders"><li><span class="ksa_stat_8pt_left">Not over 30,000</span><span class="ksa_stat_8pt_right">3.1%&nbsp;&nbsp;</span></li></ul><table><tr><td><p>Horse</p></td><td><p>2</p></td></tr></table>Loose words.')
        self.assertIn("\nNot over 30,000 | 3.1%\nHorse | 2\nLoose words.\n", self.run_law("text", "us-ks/47-3,101")[1])

    def test_a_repealed_range_has_one_page(self) -> None:
        self.section(history="L. 1972, ch. 330, §§ 1 to 4; Repealed, L. 1976, ch. 370, § 104; July 1.", number="47-3,120 through 47-3,123", title="", file="047_003_0120")
        for number in ("47-3,120", "47-3,122"):
            self.assertEqual(self.compare("1976-06-30", "1976-07-01", article=number)[0]["act_status"], {"day1": "unknown", "day2": "not_in_force", "today": "not_in_force"})
        for number in ("47-3,124", "47-4,121"):
            self.stops(EXIT_NOT_FOUND, self.run_law, "text", f"us-ks/{number}")

    def test_how_far_the_statutes_go(self) -> None:
        self.section(KANSAS_OATS)
        self.assertEqual(self.run_law("text", "us-ks/47-3,101")[0]["unmerged_changes"], [])
        self.current("2025")
        self.assertIsNone(self.run_law("text", "us-ks/47-3,101")[0]["unmerged_changes"])
        self.assertIn("the acts of the 2025 session", self.gaps(self.compare("2021-01-01")[0]))

    def test_missing_and_broken(self) -> None:
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-ks/48-101")
        for page in (b"<html>Maintenance</html>", self.page_of("47-3,102")):
            self.site[f"{KANSAS}statutes/chapters/ch47/047_003_0101.html"] = page
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ks/47-3,101")
        self.section()  # no words, and not repealed
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ks/47-3,101")
        self.section(KANSAS_OATS)
        for address in ("statutes/ksa_ch47.html", "ksa.html"):
            self.site[f"{KANSAS}{address}"] = b"<html>Maintenance</html>"
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ks/47-3,101")

    def page_of(self, number: str) -> bytes:
        self.section(KANSAS_OATS, number=number)
        return self.site[f"{KANSAS}statutes/chapters/ch47/047_003_0101.html"]

    def test_search(self) -> None:
        address = "https://api.ksrevisor.gov/api/statutes/search?query={}&limit=100&offset=0"
        rows = [{"statute_number": n, "title": t, "url": f"https://www.ksrevisor.gov/statutes/{n}.html"} for n, t in (("47-101", "Hay."), ("47-3,101", "Bucket of oats."))]
        self.site[address.format("%22bucket%20oats%22")] = b'{"results": [], "total_count": 0}'
        self.site[address.format("bucket%20oats")] = json.dumps({"results": rows}).encode()
        found = self.search("bucket oats")
        self.assertEqual([r["id"] for r in found], ["us-ks/47-3,101", "us-ks/47-101"])
        self.assertEqual(found[0]["title"], "K.S.A. 47-3,101: Bucket of oats")
        self.site[address.format("%22zebra%22")] = self.site[address.format("zebra")] = b'{"results": [], "total_count": 0}'
        self.stops(EXIT_NOT_FOUND, self.search, "zebra")
        self.site[address.format("%22zebra%22")] = b"<html>Maintenance</html>"
        self.stops(EXIT_UPSTREAM, self.search, "zebra")


# ---------------- South Dakota ----------------


DAKOTA = "https://sdlegislature.gov/"
DAKOTA_BARLEY = "Every stable shall give a horse a scoop of barley."
DAKOTA_HISTORY = "SL 1976, ch 26, § 3; SL 2020, ch 79, § 1."


class SouthDakota(StateCase):
    state = "us-sd"
    act = "us-sd/40"
    article = "40-32A-24"

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch("fazan._law.pdf_text", lambda body, **_: body.decode().removeprefix("%PDF"))
        patch.start()
        self.addCleanup(patch.stop)
        self.sent: dict[str, str] = {}
        self.effective("2026-12-25")

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        if url in self.sent:
            self.assertFalse(how.get("follow_redirects", True))
            self.asked.append(url)
            return 302, b"", {RETRIEVED_AT: "2026-12-25T00:00:00Z", "location": self.sent[url]}, url
        return super().get(url, **how)

    def effective(self, day: str) -> None:
        self.site[f"{DAKOTA}api/Statutes/LastStatuesEffectiveDate"] = f'"{day}T00:00:00-06:00"'.encode()

    def part(self, number: str, title: str, markup: str) -> None:
        self.site[f"{DAKOTA}api/Statutes/Statute/{number}"] = json.dumps({"Statute": number, "CatchLine": title, "Html": f"<html><head><title>{number} X</title><style>p {{}}</style></head><body><div>{markup}</div></body></html>"}).encode()

    def section(self, *lines: str, history: str = DAKOTA_HISTORY, title: str = "Barley of a horse--Scoop. ", after: str = "") -> None:
        words = "".join(f"<p><span>{x}</span></p>" for x in lines)
        self.part("40-32A-24", title, f"<p><a href='x'><span>40-32A-24</span></a><span>.\u00a0</span><span>{title.strip()}</span></p>{words}<p> </p><p><span>Source:</span><span>  {history}</span></p>{after}")

    def bill(self, *sections: str, year: str = "2020", number: str = "79", pdf: bool = True, end: str = "") -> None:
        words = "\n".join([f"Chapter {number}", "An Act to feed horses.", "BE IT ENACTED BY THE LEGISLATURE OF THE STATE OF SOUTH DAKOTA:", *(f"Section {n}. {x}" for n, x in enumerate((f"That § 40-32A-24 be AMENDED:\n40-32A-24. {DAKOTA_BARLEY} This is effective.", *sections), 1)), end, f"Signed March 20, {year}", "Underscores indicate new language."])
        address = "https://mylrc.sdlegislature.gov/api/Documents/" + ("7.pdf" if pdf else "SessionLaw/7.html")
        self.sent[f"{DAKOTA}api/SessionLaws/{year}/{number}/null/null"] = f"{DAKOTA}pdfviewer/viewer.html?documentid=7#page=1" if pdf else address
        self.site[address] = (f"%PDF{words}" if pdf else f"<html><!-- x --><pre>{words}</pre></html>").encode()

    def test_an_act_that_names_no_day_starts_on_the_first_of_july(self) -> None:
        self.section(DAKOTA_BARLEY)
        rule = "Section 1 of this Act applies only to horses bought after June 30, 2020."
        for pdf in (True, False):
            self.bill(rule, pdf=pdf)
            record, text = self.compare("1970-01-01", "2020-06-30", "2020-07-01")
            self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"})
            self.assertIn(f"### 40-32A-24 — § 40-32A-24: Barley of a horse--Scoop [in force since 20200701]\n{DAKOTA_BARLEY}\n\n> [South Dakota note, not law] Source: SL 1976", text)
            rules = text.partition(RULES)[2]
            self.assertIn(rule, rules)
            self.assertNotIn("scoop of barley", rules)
            self.assertNotIn("Signed", rules)
        record, _ = self.compare("2020-07-01")
        rest, file = self.told(record) + f' "{rule}" [rule]({self.file(record)}#rule)', self.file(record)
        self.assertEqual(self.check(f'"{DAKOTA_BARLEY}" [SDCL 40-32A-24]({file}#day1). {rest}', "2020-07-01"), "passed ")
        self.assertTrue(self.check(f'"{DAKOTA_BARLEY.replace("scoop", "sack")}" [SDCL 40-32A-24]({file}#day1). {rest}', "2020-07-01").startswith("blocked"))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-sd/40-32A-24", "--as-of", "20200630")

    def test_an_act_with_a_start_of_its_own(self) -> None:
        self.section(DAKOTA_BARLEY)
        for said, end, status in (
            ("This Act is effective beginning January 1, 2021.", "", ("unknown", "in_force")),
            ("Section 1 of this Act is effective on January 1, 2021.", "", ("unknown", "unknown")),
            ("Whereas, this Act is necessary, an emergency is hereby declared to exist.", "", ("unknown", "unknown")),
            ("Horses are fed.", "This Act takes effect when the governor says so.", ("unknown", "unknown")),
        ):
            self.bill(said, end=end)
            record, _ = self.compare("2020-12-31", "2021-01-01")
            self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"], record["act_status"]["today"]), (*status, "in_force"), said)

    def test_an_act_that_cannot_be_read_leaves_three_years_open(self) -> None:
        self.section(DAKOTA_BARLEY)
        self.sent[f"{DAKOTA}api/SessionLaws/2020/79/null/null"] = f"{DAKOTA}pdfviewer/viewer.html?documentid=7#page=613"  # a volume
        self.assertEqual(self.compare("2022-01-01", "2024-01-01")[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"})
        self.sent[f"{DAKOTA}api/SessionLaws/2020/79/null/null"] = f"{DAKOTA}pdfviewer/viewer.html?documentid=7#page=1"
        self.site["https://mylrc.sdlegislature.gov/api/Documents/7.pdf"] = b"%PDF Chapter 80 BE IT ENACTED"
        self.stops(EXIT_UPSTREAM, self.compare, "2022-01-01")

    def test_the_days_in_a_history(self) -> None:
        for history, before, first in (
            ("SL 1976, ch 26, § 3; SL 2021, ch 224, § 1, eff. Mar. 17, 2021", "2021-03-16", "2021-03-17"),
            ("SL 1979, ch 35 (Supreme Court Rule 78-2); SL 2022, ch 251 (Supreme Court Rule 21-10), eff. Jan. 1. 2022.", "2021-12-31", "2022-01-01"),
            ("SD RCP, Rule 12 (b), as adopted by Sup. Ct. Order March 29, 1966, effective July 1, 1966; as amended by Sup. Ct. Order No. 2, March 31, 1969, effective July 1, 1969", "1969-06-30", "1969-07-01"),
            ("SDC 1939, § 17.06; SL 2015, ch 279 (Initiated Measure 18), § 1, eff. Jan. 1, 2015; SL 2015, ch 261, § 1, rejected Nov. 8, 2016", "2014-12-31", "2015-01-01"),
        ):
            self.section(DAKOTA_BARLEY, history=history)
            self.assertEqual(self.compare(before, first)[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"}, history)
        self.section(DAKOTA_BARLEY, history="SL 1976, ch 26, § 3; changed in some new way")
        self.assertEqual(self.compare("2026-01-01")[0]["act_status"]["day1"], "unknown")
        self.section(DAKOTA_BARLEY, history="SL 1976, ch 26, § 3; SL 2025 (SS), ch 1, § 3")  # a special session
        self.assertEqual(self.compare("2026-01-01")[0]["act_status"]["day1"], "unknown")
        self.section(DAKOTA_BARLEY, history="CivC 1877, § 1033; SDC 1939, § 60.01")
        self.assertEqual(self.compare("1950-01-01", "1980-01-01")[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"})
        self.section(DAKOTA_BARLEY, history="SL 1976, ch 26, § 3; SL 2026, ch 9, § 1, eff. Jan. 1, 2027")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-sd/40-32A-24")

    def test_no_words_of_an_old_page_are_lost(self) -> None:
        self.part("40-32A-24", "Barley. ", f"\n<b>40-32A-24.\n Barley.</b> {DAKOTA_BARLEY}<br>\nMore\nwords.<div>Bare words.</div><table><tr><td><p>Horse</p></td><td>2</td></tr></table><p>Source: SDC 1939, § 1.</p>")
        self.assertIn(f"\n{DAKOTA_BARLEY}\nMore words.\nBare words.\nHorse | 2\n\n>", self.run_law("text", "us-sd/40-32A-24")[1])

    def test_a_text_for_some_days_is_not_served(self) -> None:
        self.section("(Text of section effective until July 1, 2027) " + DAKOTA_BARLEY)
        self.bill()
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-sd/40-32A-24")
        self.section(DAKOTA_BARLEY, title="Barley. (Effective July 1, 2027) ")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-sd/40-32A-24")

    def test_repealed_rejected_and_missing(self) -> None:
        said = "Repealed by SL 2005, ch 120, § 395, eff. July 1, 2006"
        self.part("40-32A-24", f"40-32A-24.\u00a0{said}.", f"40-32A-24\n<br><p>\n40-32A-24.\n&nbsp;<div>{said}.</div>")
        self.assertEqual(self.compare("2006-06-30", "2006-07-01")[0]["act_status"], {"day1": "unknown", "day2": "not_in_force", "today": "not_in_force"})
        self.part("40-32A-24", "Rejected by referendum.", "<p>40-32A-24. Rejected by referendum.</p>")
        self.assertIn("NOT IN FORCE on this date: it never was", self.compare("2016-06-30")[1])
        self.part("40-32A", "BARLEY", "<p>40-32A-8    40-32A-8 to 40-32A-10. Repealed by SL 1976, ch 158, § 22-8</p><p>40-32A-12    40-32A-12, 40-32A-13. Repealed by SL 1980, ch 1, § 2</p>")
        for number in ("9", "10", "13"):  # only the first of a range has a page
            self.assertEqual(self.run_law("text", f"us-sd/40-32A-{number}")[0]["act_status"], "not_in_force")
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-sd/40-32A-11")
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-sd/41-1-1")

    def test_a_number_with_only_a_title(self) -> None:
        self.part("40-32A-24", "40-32A-24.\u00a0Pleadings", "<p>40-32A-24.</p><p>Pleadings</p>")
        self.assertIn("rules of court", self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-sd/40-32A-24") + self.refused(EXIT_UPSTREAM, "text", "us-sd/40-32A-24"))

    def test_the_day_for_which_the_laws_stand(self) -> None:
        self.section(DAKOTA_BARLEY, history="SL 1976, ch 26, § 3")
        self.assertEqual(self.run_law("text", "us-sd/40-32A-24")[0]["unmerged_changes"], [])
        self.effective("2026-07-01")
        self.assertIsNone(self.run_law("text", "us-sd/40-32A-24")[0]["unmerged_changes"])
        self.assertEqual(self.run_law("text", "us-sd/40-32A-24", "--as-of", "20260701")[0]["unmerged_changes"], [])
        self.assertIn("those in effect on 2026-07-01", self.gaps(self.compare("2020-01-01")[0]))

    def test_broken_answers(self) -> None:
        for body in (b"<html>Loading...</html>", b"{}", json.dumps({"Statute": "40-32A-25", "CatchLine": "x", "Html": "<p>40-32A-25. x</p>"}).encode(), json.dumps({"Statute": "40-32A-24", "CatchLine": "Barley.", "Html": "<p>Error</p>"}).encode()):
            self.site[f"{DAKOTA}api/Statutes/Statute/40-32A-24"] = body
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-sd/40-32A-24")
        self.section(DAKOTA_BARLEY)
        self.site[f"{DAKOTA}api/Statutes/LastStatuesEffectiveDate"] = b"<html>Loading...</html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-sd/40-32A-24")

    def test_search(self) -> None:
        self.site[f"{DAKOTA}api/Statutes/Title"] = json.dumps([{"Statute": "39", "CatchLine": "FOOD"}, {"Statute": "40", "CatchLine": "ANIMALS"}]).encode()
        self.part("40", "ANIMALS", "<p>TITLE 40</p><p>01\u00a0\u00a0 Brands</p><p>32A\u00a0\u00a0 Feeding Of Horses</p><p>CHAPTER 40-1</p><p>02 Not a chapter</p>")
        self.part("40-1", "BRANDS", "<p>40-1-1    Brand.</p>")
        self.part("40-32A", "FEEDING", "<a>40-32A-23</a> &nbsp;\nHay for horses.\n<br><a>40-32A-24</a>&nbsp;\nBarley for horses.<br><p>40-32A-24. Barley for horses.</p>")
        rows = self.search("40 barley for horses")
        self.assertEqual(rows[0], {"id": "us-sd/40-32A-24", "title": "SDCL 40-32A-24: Barley for horses (Feeding Of Horses)", "citation_url": f"{DAKOTA}Statutes/40-32A-24"})
        self.assertEqual(self.search("animals barley")[0]["id"], "us-sd/40-32A-24")
        self.stops(EXIT_NOT_FOUND, self.search, "40 zebra")
        self.stops(EXIT_USAGE, self.search, "zebra")
# ---------------- West Virginia ----------------


WV = "https://code.wvlegislature.gov/"
WV_BILLS = "https://www.wvlegislature.gov/bill_status/"
CLOVER = "A stable shall give a horse clover worth $1,000 a year."


class WestVirginia(StateCase):
    state = "us-wv"
    act = "us-wv/19"
    article = "19-9A-7b"

    def page(self, words: str = f"<p>(a) {CLOVER}</p>", title: str = "Clover.", signed: tuple[tuple[int, int], ...] = ((2024, 41),), listed: tuple[tuple[int, int], ...] = ()) -> None:
        bills = "".join(f"<a href='//www.wvlegislature.gov/bill_status/bills_history.cfm?input={n}&year={y}&sessiontype=RS&btype=bill'><div>{y} Regular Session</div><div>HB{n}</div></a>" for y, n in (*signed, *listed))
        acts = "".join(f"<a href='//code.wvlegislature.gov/signed_bills/{y}\\{y}-RS-HB{n}-SUB ENR_signed.pdf'>{y}</a>" for y, n in signed)
        self.site[f"{WV}19-9A-7B/"] = f"""<html><div id='chpsel-container' data-c='19' data-a='9A' data-s='7b'></div><div class='sectiontext hid'><h4>§19-9A-7b. {title}</h4>{words}</div>
            <div id='codeaffected'>{bills}</div><div id='codebills'>{acts}</div></html>""".encode()

    def bill(self, year: int, number: int, words: str = CLOVER, passed: str = "March 9, 2024; in effect 90 days from passage (June 7, 2024)", told: str = "Effective Ninety Days from Passage - (June 7, 2024)", law: bool = True, text: bool = True) -> None:
        link = f"bills_text.cfm?billdoc=hb{number}%20sub%20enr.htm&yr={year}&sesstype=RS&i={number}"
        address = f"{WV_BILLS}bills_history.cfm?input={number}&year={year}&sessiontype=RS&btype=bill"
        self.site[address] = f"<html><h1>House Bill {number}</h1> Legislative Session: {year}(RS) <p>LAST ACTION: {told}</p>{f'<a href="{link}">html</a>' if text else ''}{f'<p>Chapter 12, Acts, Regular Session, {year}</p>' if law else ''}</html>".encode()
        self.site[WV_BILLS + link] = f"<html><p>ENROLLED</p><p>[Passed {passed}]</p><p>§19-9A-7b. Clover.</p><p>(a) {words}</p><p>The Clerk of the House</p></html>".encode()

    def test_the_bill_with_the_words_proves_them(self) -> None:
        self.page()
        self.bill(2024, 41)
        record, text = self.compare("2024-06-06", "2024-06-07")
        self.assertEqual(record["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"})
        self.assertIn(f"### 19-9A-7b — § 19-9A-7b: Clover [in force since 20240607]\n(a) {CLOVER}\n\n> [West Virginia note, not law] Bills listed for the section: House Bill 41 of the regular session 2024", text)
        record, _ = self.compare("2024-06-07")
        rest, file = self.told(record), self.file(record)
        self.assertEqual(self.check(f'"{CLOVER}" [§ 19-9A-7b]({file}#day1). {rest}', "2024-06-07"), "passed ")
        self.assertTrue(self.check(f'"{CLOVER.replace("clover", "straw")}" [§ 19-9A-7b]({file}#day1). {rest}', "2024-06-07").startswith("blocked"))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-wv/19-9A-7b", "--as-of", "20240606")

    def test_words_of_no_bill_are_not_shown(self) -> None:
        """The list of bills can miss one: then the site has a paragraph that the last bill does not have."""
        self.page(f"<p>(a) {CLOVER}</p><p>(b) And salt.</p>")
        self.bill(2024, 41)
        self.assertEqual(self.compare("2024-08-08")[0]["act_status"], {"day1": "unknown", "today": "unknown"})
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-wv/19-9A-7b")

    def test_a_bill_that_the_site_has_not_worked_in(self) -> None:
        self.page(signed=((2026, 50), (2024, 41)))
        self.bill(2024, 41)
        self.bill(2026, 50, CLOVER.replace("1,000", "2,000"), "March 14, 2026; in effect from passage", "Effective from passage - (March 14, 2026)")
        self.assertEqual(self.compare("2026-03-13", "2026-03-14")[0]["act_status"], {"day1": "in_force", "day2": "unknown", "today": "unknown"})

    def test_a_bill_that_only_the_longer_list_has(self) -> None:
        self.page(listed=((2025, 60), (2025, 61)))
        self.bill(2024, 41)
        self.bill(2025, 60, law=False, text=False, told="H To Judiciary 02/12/25")
        self.bill(2025, 61, law=False, text=False, told="H To Judiciary 02/12/25")
        self.assertEqual(self.compare("2025-08-08")[0]["act_status"], {"day1": "in_force", "today": "in_force"})
        self.bill(2025, 61, "Other words.", "April 12, 2025; in effect July 1, 2025", "Effective July 1, 2025 - (July 1, 2025)")
        self.assertEqual(self.compare("2025-06-30", "2025-07-01")[0]["act_status"], {"day1": "in_force", "day2": "unknown", "today": "unknown"})

    def test_a_start_to_come_or_not_plain(self) -> None:
        self.page()
        self.bill(2024, 41, passed="March 9, 2024; in effect January 1, 2027", told="Effective January 1, 2027 - (January 1, 2027)")
        self.assertIn("already shows the words of", self.gaps(self.compare("2026-01-01")[0]))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-wv/19-9A-7b")
        self.bill(2024, 41, told="Effective July 1, 2024 - (July 1, 2024)")  # the bill itself says 7 June
        self.assertEqual(self.compare("2025-01-01")[0]["act_status"]["day1"], "unknown")

    def test_the_head_of_a_bill(self) -> None:
        for head, days in (
            ("[Passed March 14, 2026; in effect 90 days from\npassage (June 12, 2026)]", ("20260314", "20260612")), ("[Passed May 21, 2014; in effect from passage.]", ("20140521", "20140521")),
            ("[Passed March 11, 2006; in effect ninety days from passage.]", ("20060311", "20060609")), ("[Passed March 9, 2019; in effect July 1, 2019]", ("20190309", "20190701")),
            ("[Passed March 14, 2026; in effect 90 days from passage (June 13, 2026)]", ("20260314", "")), ("[Passed March 9, 2019; in effect upon approval of the voters]", ("20190309", "")), ("No head", ("", "")),
        ):
            self.assertEqual(us_states_wv.start_of(head), days, head)

    def test_cells_of_a_table_are_words_apart(self) -> None:
        self.page("<p>(a) Clover:</p><table><tr><td>$1,000</td><td>over 3 years</td></tr></table><p>Taken <em>et</em> given.</p>")
        self.bill(2024, 41, "Clover:</p><table><tr><td>$1,000</td><td>over 3 years</td></tr></table><p>Taken et given.")
        _, text = self.compare("2024-08-08")
        self.assertIn("$1,000 | over 3 years\nTaken et given.", text)

    def test_a_bill_without_its_text(self) -> None:
        self.page(signed=((1965, 9),))
        self.bill(1965, 9, text=False, told="")
        record, _ = self.compare("2020-01-01")
        self.assertEqual(record["act_status"], {"day1": "unknown", "today": "in_force"})
        self.assertIn("rest on the site alone", self.gaps(record))

    def test_how_far_the_code_goes(self) -> None:
        self.page()
        self.bill(2024, 41)
        self.assertIsNone(self.run_law("text", "us-wv/19-9A-7b")[0]["unmerged_changes"])
        self.assertEqual(self.run_law("text", "us-wv/19-9A-7b", "--as-of", "20240808")[0]["unmerged_changes"], [])

    def test_repealed_missing_and_broken(self) -> None:
        self.page("<p>Acts, 2020 Reg. Sess., Ch. 159.</p>", "Repealed.", ())
        self.assertEqual(self.compare("2019-01-01", "2021-01-01", "2024-01-01")[0]["act_status"], {"day1": "unknown", "day2": "unknown", "day3": "not_in_force", "today": "not_in_force"})
        self.site[f"{WV}19-9A-8/"] = b"<html><div id='chpsel-container' data-c='1' data-a='' data-s=''></div>CHAPTER 1.</html>"  # what the site shows for a wrong number
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-wv/19-9A-8")
        self.site[f"{WV}19-9A-7B/"] = b"<html>Maintenance</html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-wv/19-9A-7b")
        self.page()
        self.bill(2024, 41)
        self.site[f"{WV_BILLS}bills_history.cfm?input=41&year=2024&sessiontype=RS&btype=bill"] = b"<html>House Bill 42 Legislative Session: 2024(RS)</html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-wv/19-9A-7b")
        self.page(f"Loose words. <p>{CLOVER}</p>")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-wv/19-9A-7b")

    def test_search(self) -> None:
        row = "<div class='search-row'><div class='search-ref'>§19-9A-{}</div></div>"
        self.site[f"{WV}?q=19&s=clover"] = f"<h3 id='search-heading'>Search for 'clover' yielded 3 results in chapter 19:</h3><div class='search-row'><div class='search-ref'>CHAPTER 19, ARTICLE 9A.</div></div>{row.format('1. Hay.')}{row.format('7b. Clover.')}".encode()
        self.assertEqual(self.search("19 clover")[0], {"id": "us-wv/19-9A-7b", "title": "W. Va. Code § 19-9A-7b: Clover.", "citation_url": f"{WV}19-9A-7B/"})
        self.site[f"{WV}?q=all&s=zebra"] = b"<h3 id='search-heading'>Search for 'zebra' yielded 0 results in all chapters:</h3>"
        self.stops(EXIT_NOT_FOUND, self.search, "zebra")
        self.site[f"{WV}?q=all&s=oats"] = b"<html>Maintenance</html>"
        self.stops(EXIT_UPSTREAM, self.search, "oats")


# ---------------- Oklahoma ----------------


OK_LIST = "https://www.oklegislature.gov/osStatuesTitle.html"
OK_FILE = "https://www.oklegislature.gov/OK_Statutes/CompleteTitles/os4.rtf"
MASH = "A stable shall give a horse warm mash in winter."
MASH_ADDED = "Added by Laws 1985, c. 7, § 1, eff. Nov. 1, 1985."


class Oklahoma(StateCase):
    state = "us-ok"
    act = "us-ok/4"
    article = "77.1a"

    def setUp(self) -> None:
        super().setUp()
        self.updated("November 12th, 2026")

    def updated(self, day: str) -> None:
        self.site[OK_LIST] = f"""<html><p>Note: The Oklahoma Constitution and Oklahoma Statutes were last updated on {day}.</p><p>Title</p><p>4. Animals (141KB)</p>
            <a href="https://www.oklegislature.gov/OK_Statutes/CompleteTitles/os4.pdf">PDF</a><p>5. Attorneys and State Bar (29KB)</p><a href="https://www.oklegislature.gov/OK_Statutes/CompleteTitles/os5.pdf">PDF</a></html>""".encode()

    def title(self, *sections: tuple[str, ...]) -> None:
        """(number, title, the lines below it) of each section. The file begins with a list of them."""
        def par(words: str) -> str:
            return "{\\rtlch\\f37 \\insrsid1 " + words.replace("§", "\\'a7").replace("’", "\\u8217\\'92") + "}\n\\par "

        everything = (("1", "Name.", "Horses.", MASH_ADDED), *sections, ("99", "Paint.", "Paint.", MASH_ADDED))
        listed = "".join(par(f"§4-{n}.  {name}\\tab 7") for n, name, *_ in everything)
        held = "".join(par(f"§4-{n}.  {name}") + "".join(map(par, lines)) + par(" ") for n, name, *lines in everything)
        self.site[OK_FILE] = ("{\\rtf1\\ansi\\uc1{\\fonttbl{\\f0 Times;}}{\\*\\generator hidden words;}{\\field{\\*\\fldinst HYPERLINK hidden}{\\fldrslt }}" + listed + held + "}").encode("cp1252")

    def test_the_words_are_proven_back_to_the_last_change(self) -> None:
        self.title(("77.1a", "Mash.", f"A.  {MASH}", f"{MASH_ADDED}  Amended by Laws 2015, c. 94, § 1, eff. Nov. 1, 2015; Laws 2021, c. 8, § 2, emerg. eff. April 13, 2021."))
        record, text = self.compare("1985-10-31", "2021-04-12", "2021-04-13")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"})
        self.assertIn(f"### 77.1a — § 77.1a: Mash [in force since 20210413]\nA. {MASH}\n\n> [Oklahoma note, not law] {MASH_ADDED} Amended by", text)
        self.assertNotIn("hidden", text)
        record, _ = self.compare("2021-04-13")
        rest, file = self.told(record), self.file(record)
        self.assertEqual(self.check(f'"{MASH}" [§ 77.1a]({file}#day1). {rest}', "2021-04-13"), "passed ")
        self.assertTrue(self.check(f'"{MASH.replace("warm", "cold")}" [§ 77.1a]({file}#day1). {rest}', "2021-04-13").startswith("blocked"))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ok/4/77.1a", "--as-of", "20210412")

    def test_the_file_can_be_ahead_of_today(self) -> None:
        self.title(("77.1a", "Mash.", MASH, f"{MASH_ADDED}  Amended by Laws 2026, c. 445, § 78, eff. Jan. 1, 2027."))
        self.assertIn("a change was made and starts later", self.gaps(self.compare("2020-01-01")[0]))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ok/4/77.1a")
        self.title(("77.1a", "Repealed by Laws 2026, c. 445, § 406, eff. Jan. 1, 2027."))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ok/4/77.1a")

    def test_an_act_without_a_day(self) -> None:
        self.title(("77.1a", "Mash.", MASH, f"{MASH_ADDED}  Amended by Laws 2026, c. 45, § 7."))
        self.assertEqual(self.compare("2026-10-10")[0]["act_status"], {"day1": "unknown", "today": "in_force"})
        with mock.patch("fazan._law._today8", lambda: "20260831"):  # 90 days after the end of the session are not over
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ok/4/77.1a")
        self.title(("77.1a", "Mash.", MASH, f"{MASH_ADDED}  Amended by Laws 2025, 2nd Ex. Sess., c. 4, § 7."))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ok/4/77.1a")

    def test_a_history_that_is_not_plain(self) -> None:
        for told in ("Laws 2024, chap 45, § 7", "Laws 2024, c. 45, § 7, eff. Nov. 1. 2024", "Laws 2024, c. 45, § 7, eff. upon a vote"):
            self.title(("77.1a", "Mash.", MASH, f"{MASH_ADDED}  Amended by {told}."))
            self.assertEqual(self.compare("2025-01-01")[0]["act_status"], {"day1": "unknown", "today": "unknown"}, told)
        for told in ("R.L. 1910, § 3783.", "Laws 1961, p. 315, § 1-102.", "Laws 1910-11, c. 64, p. 146, § 1.", "Laws 1995, c, 149, § 2, eff. Nov. 1, 1995.", "Laws 2009 c. 62, § 41, eff. Nov.1, 2009."):
            self.title(("77.1a", "Mash.", MASH, told))
            self.assertEqual(self.compare("2020-01-01")[0]["act_status"]["day1"], "in_force", told)

    def test_a_later_act_moved_the_start(self) -> None:
        self.title(("77.1a", "Mash.", MASH, f"{MASH_ADDED}  Amended by Laws 2023, c. 133, § 4, eff. July 1, 2023.", "NOTE:  Laws 2023, 1st Ex. Sess., c. 2, § 23 amended the effective date of Laws 2023, c. 133, § 4 from July 1, 2023, to July 1, 2024."))
        self.assertEqual(self.compare("2024-06-30", "2024-07-01")[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"})

    def test_two_acts_of_one_session(self) -> None:
        one = ("77.1av1", "Mash.", MASH, f"{MASH_ADDED}  Amended by Laws 2021, c. 10, § 1, eff. Nov. 1, 2021.")
        two = ("77.1av2", "Mash.", MASH.replace("warm", "hot"), f"{MASH_ADDED}  Amended by Laws 2021, c. 20, § 1, eff. July 1, 2021.")
        self.title(("77.1a", "See the following versions:", "OS 4-77.1av1 (HB 1, Laws 2021, c. 10, § 1)"), one, two)
        record, text = self.compare("2022-01-01")
        self.assertIn("more than one text", self.gaps(record))
        self.assertIn("### 77.1a-v1 — ", text)
        self.assertIn("### 77.1a-v2 — ", text)
        self.assertEqual(self.compare("2021-08-08")[0]["decision"], "incomplete")

    def test_texts_that_were_joined_stay_in_the_file(self) -> None:
        one = ("77.1av1", "Mash.", MASH, f"{MASH_ADDED}  Amended by Laws 2021, c. 10, § 1, eff. Nov. 1, 2021.")
        two = ("77.1av2", "Mash.", MASH.replace("warm", "hot"), f"{MASH_ADDED}  Amended by Laws 2021, c. 20, § 1, eff. July 1, 2021.")
        new = ("77.1a", "Mash.", MASH.replace("warm", "hot, warm"), f"{MASH_ADDED}  Amended by Laws 2021, c. 20, § 1, eff. July 1, 2021; Laws 2022, c. 5, § 3, emerg. eff. May 6, 2022.", "NOTE:  Laws 2021, c. 10, § 1 repealed by Laws 2022, c. 5, § 4, emerg. eff. May 6, 2022.")
        self.title(new, one, two)
        record, text = self.compare("2022-05-05", "2022-05-06")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "in_force", "today": "in_force"})
        before, _, after = text.partition(MASH.replace("warm", "hot, warm"))
        self.assertTrue(MASH in before and MASH.replace("warm", "hot") in before)
        self.assertNotIn(MASH, after)
        self.assertNotIn("more than one text", self.gaps(self.compare("2022-05-06")[0]))
        self.title(new)  # the second text is not in the file any more
        self.assertIn("second text with this number", self.gaps(self.compare("2022-01-01")[0]))

    def test_repealed_missing_and_broken(self) -> None:
        self.title(("77.1a", "Repealed by Laws 2022, c. 360, § 23, eff. Nov. 1, 2022."), ("78", "Amended by Laws 2022, c. 376, § 8, eff. Nov. 1, 2022."))
        self.assertEqual(self.compare("2022-10-31", "2022-11-01")[0]["act_status"], {"day1": "unknown", "day2": "not_in_force", "today": "not_in_force"})
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ok/4/78")
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-ok/4/79")
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-ok/77/1")
        self.site[OK_FILE] = self.site[OK_FILE][:-200]  # half a file
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ok/4/77.1a")
        self.site[OK_LIST] = b"<html>Maintenance</html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ok/4/77.1a")

    def test_the_text_of_a_file(self) -> None:
        for held, words in (
            (r"{\pict\wmetafile8 0102}", "[IMAGE: see the page]"), (r"horse\rquote s 5\'a2", "horse’s 5¢"), (r"\uc1\u8217\'92s", "’s"), (r"\uc2\u8217 ??s", "’s"), (r"a\cell b\row c", "a | b\nc"),
            (r"{\object\objemb{\*\objdata 0102}{\result x}}y", "y"), ("{\\*\\unknown x}wa\nter", "water"), (r"\{a\}\~b\_c", "{a} b-c"),
        ):
            self.assertEqual(us_states_ok.rtf_text(b"{\\rtf1 " + held.encode() + b"}"), words, held)
        self.assertEqual(us_states_ok.rtf_text(b"<html>Maintenance</html>"), "")

    def test_how_far_the_file_goes(self) -> None:
        self.title(("77.1a", "Mash.", MASH, MASH_ADDED))
        self.assertIsNone(self.run_law("text", "us-ok/4/77.1a")[0]["unmerged_changes"])
        self.assertEqual(self.run_law("text", "us-ok/4/77.1a", "--as-of", "20261112")[0]["unmerged_changes"], [])

    def test_search(self) -> None:
        self.title(("77.1a", "Warm mash.", MASH, MASH_ADDED), ("78", "Hay.", "Hay and warm mash.", MASH_ADDED), ("79", "Repealed by Laws 2022, c. 1, § 2, eff. Nov. 1, 2022.", "Warm mash."))
        rows = self.search("4 warm mash")
        self.assertEqual([r["id"] for r in rows], ["us-ok/4/77.1a", "us-ok/4/78"])
        self.assertEqual(rows[0]["title"], "4 O.S. § 77.1a: Warm mash (Animals)")
        self.assertEqual(self.search("animals warm")[0]["id"], "us-ok/4/77.1a")
        self.stops(EXIT_NOT_FOUND, self.search, "4 zebra")
        self.stops(EXIT_USAGE, self.search, "zebra")


# ---------------- Maine ----------------


MAINE = "https://legislature.maine.gov"
MAINE_LAWS = f"{MAINE}/ros/LawsOfMaine/breeze/Law"
MAINE_TURNIP = "A stable shall give a horse a turnip on Sunday."


class Maine(StateCase):
    state = "us-me"
    act = "us-me/7"
    article = "977"

    def setUp(self) -> None:
        super().setUp()
        self.site[f"{MAINE}/statutes/"] = b"<html><p>This version of the Maine Revised Statutes reflects changes made through the Second Regular Session of the 132nd Maine Legislature, is current through October 1, 2026, and is subject to change without notice.</p></html>"
        for term, days in ((131, (("1st</sup> Regular", "June 29, 2023"), ("1st</sup>  Special", "October 25, 2023"), ("2nd</sup> Regular", "August 9, 2024"))), (132, (("1st</sup> Regular", "June 20, 2025"), ("2nd</sup> Regular", "July 29, 2026")))):
            listed = "".join(f"<li>{name.replace('st<', '<sup>st<').replace('nd<', '<sup>nd<')} Session: {day}</li>" for name, day in days)
            self.site[f"{MAINE}/ros/LOM/LOM{term}{'st' if term == 131 else 'nd'}/otherDocuments.html"] = f"<div><!-- 1st Regular Session: May 1, 1999 --><p>Revisor's Rpt {2023 + 2 * (term - 131)} Ch. 1 - <a href=\"{MAINE}/doc/77\">PDF</a></p><ul>{listed}</ul></div>".encode()
        self.site[f"{MAINE_LAWS}/getSessions?LegislatureTerm=117"] = b"[]"  # it has no text of the acts of 1995
        patch = mock.patch("fazan._law.pdf_text", lambda body, **_: body.decode().partition("\n")[2])
        patch.start()
        self.addCleanup(patch.stop)

    def part(self, label: str, words: str, last: str = "", mark: str = "") -> str:
        return f'<div class="MRSSubSection"><div class="mrs-text indpara"><span class="headnote">{label}. \n {mark} Feed. \n </span>{words}\n </div><span class="bhistory">{f"[{last}]" if last else ""}</span></div>'

    def html(self, history: str, *parts: str, marks: tuple[str, ...] = (), varies: bool = False, number: str = "977") -> bytes:
        blips = "".join(f'<div class="headnote_blip">({m})</div>' for m in marks)
        note = '<div class="note">(CONTAINS TEXT WITH VARYING EFFECTIVE DATES)</div>' if varies else ""
        return f'<html><body><div class="row section-content"><div class="col-sm-12 MRSSection status_current"><h3 class="heading_section">\n §{number}. Turnips</h3>{note}{blips}{"".join(parts)}<div class="qhistory">SECTION HISTORY <div class="qhistory_list"><span class="hist_chapter">{history} </span></div></div></div></div></body></html>'.encode()

    def page(self, history: str, *parts: str, end: str = "", **how: object) -> None:
        self.site[f"{MAINE}/statutes/7/title7sec977{end}.html"] = self.html(history, *(parts or (self.part("1", MAINE_TURNIP),)), **how)

    def law(self, year: int, session: str, chapter: int, approved: str, *sections: str, emergency: str = "") -> None:
        """An act of the public laws, and the lists by which it is found."""
        term = 131 + (year - 2023) // 2
        ranges = {"R1": (1, 20), "S1": (21, 499), "R2": (500, 900)}
        self.site[f"{MAINE_LAWS}/getSessions?LegislatureTerm={term}"] = json.dumps([{"SessionId": s} for s in ranges]).encode()
        for s, (low, high) in ranges.items():
            self.site[f"{MAINE_LAWS}/getLawTypes?LegislatureTerm={term}&SessionId={s}"] = json.dumps([{"LawType": "ACTPS", "StartingChapter": 1, "EndingChapter": 900}, {"LawType": "ACTPUB", "StartingChapter": low, "EndingChapter": high}]).encode()
        row = {"LegislatureNum": term, "ChapterNumber": chapter, "DocumentId": 1000 + chapter}
        self.site[f"{MAINE_LAWS}/getLawGroup?legislatureTerm={term}&sessionId={session}&lawType=ACTPUB&startingChapter={chapter}&endingChapter={chapter}"] = json.dumps([row]).encode()
        body = [f"APPROVED\n\nCHAPTER\n\n{approved.upper()}\n\n{chapter}\n\nBY GOVERNOR\n\nPUBLIC LAW\n\nSTATE OF MAINE", *(["Emergency preamble. Whereas, acts do not become effective until 90 days after adjournment;"] if emergency else []), *sections, *([f"Emergency clause. In view of the emergency cited in the preamble, this legislation takes effect {emergency}."] if emergency else []), "Page 2 - 131LR1094(03)"]
        self.site[f"{MAINE_LAWS}/getDocById/?docId={1000 + chapter}"] = ("%PDF\n" + "\n".join(body)).encode()

    CHANGED = "PL 1995, c. 5, §1 (NEW). PL 2023, c. 179, §1 (AMD)."
    REWRITES = "Sec. 1. 7 MRSA §977, sub-§1, as enacted by PL 1995, c. 5, §1, is amended to read:\n1. Feed. This applies on Sunday."

    def test_the_general_day_of_a_session(self) -> None:
        self.page(self.CHANGED)
        self.law(2023, "S1", 179, "June 15, 2023", self.REWRITES, "Sec. 2. Application. This Act applies only to a horse born after 2020.")
        record, text = self.compare("1990-01-01", "2023-10-24", "2023-10-25")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"})
        self.assertIn(f"### 977 — § 977: Turnips [in force since 20231025]\n1. Feed. {MAINE_TURNIP}\n\n> [Maine note, not law] SECTION HISTORY PL 1995", text)
        self.assertIn("Application. This Act applies only to a horse born after 2020.\n", text.partition(RULES)[2])
        record, _ = self.compare("2023-10-25")
        file = self.file(record)
        rest = self.told(record) + f' "This Act applies only to a horse born after 2020" [rule]({file}#rule)'
        self.assertEqual(self.check(f'"{MAINE_TURNIP}" [§ 977]({file}#day1). {rest}', "2023-10-25"), "passed ")
        self.assertTrue(self.check(f'"{MAINE_TURNIP.replace("Sunday", "Monday")}" [§ 977]({file}#day1). {rest}', "2023-10-25").startswith("blocked"))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-me/7/977", "--as-of", "20231024")

    def test_the_day_that_an_act_names(self) -> None:
        self.page(self.CHANGED)
        for sections, emergency, before, first in (
            ((), "when approved", "2023-06-14", "2023-06-15"),
            (("Sec. 2. Effective date. This Act takes effect January 1, 2024.",), "", "2023-12-31", "2024-01-01"),
            (("Sec. 2. Effective date. This Act takes effect January 1, 2024.",), "when approved, except as otherwise indicated", "2023-12-31", "2024-01-01"),
            (("Sec. 2. Retroactivity. This Act applies retroactively to April 1, 2016.",), "when approved", "2023-06-14", "2023-06-15"),
        ):
            self.law(2023, "S1", 179, "June 15, 2023", self.REWRITES, *sections, emergency=emergency)
            self.assertEqual(self.compare(before, first)[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"}, (sections, emergency))
        for said, emergency in (("Sec. 2. Effective date. Section 1 takes effect 90 days after the rules are adopted.", ""), ("Sec. 2. Contingent effective date. This Act takes effect only if funds are given.", ""), ("Sec. 2. 5 MRSA §1 is repealed.", "when approved, except as otherwise indicated")):
            self.law(2023, "S1", 179, "June 15, 2023", self.REWRITES, said, emergency=emergency)
            self.assertEqual(self.compare("2024-02-02")[0]["act_status"]["day1"], "in_force" if "§1 is" in said else "unknown", said)

    def test_the_part_of_an_act_that_counts(self) -> None:
        self.page("PL 1995, c. 5, §1 (NEW). PL 2023, c. 179, Pt. B, §1 (AMD).")
        self.law(2023, "S1", 179, "June 15, 2023", "PART A\nSec. A-1. 5 MRSA §1 is repealed.\nSec. A-2. Effective date. This Part takes effect July 1, 2025.\nPART B", self.REWRITES.replace("Sec. 1.", "Sec. B-1."), "Sec. B-2. Effective date. This Part takes effect January 1, 2024.\nPART C", "Sec. C-1. Effective date. This Part takes effect July 1, 2026.")
        record, text = self.compare("2023-12-31", "2024-01-01")
        self.assertEqual(record["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"})
        self.assertIn("Section B-2 of Public Law 2023, c. 179", text)
        self.assertNotIn("July 1, 2025", text)

    def test_an_act_that_moves_the_start_of_another(self) -> None:
        self.page("PL 1995, c. 5, §1 (NEW). PL 2023, c. 179, §1 (AMD). PL 2023, c. 600, §2 (AFF).")
        self.law(2023, "S1", 179, "June 15, 2023", self.REWRITES)
        self.law(2023, "R2", 600, "April 2, 2024", "Sec. 2. PL 2023, c. 179, §3 is enacted to read:\nSec. 3. Effective date. This Act takes effect January 1, 2026.")
        self.assertEqual(self.compare("2025-05-05")[0]["act_status"], {"day1": "unknown", "today": "in_force"})

    def test_a_paragraph_with_two_texts(self) -> None:
        later = MAINE_TURNIP.replace("a turnip", "two turnips")
        parts = (self.part("1", MAINE_TURNIP, mark="(TEXT EFFECTIVE UNTIL 1/01/27)"), self.part("1", later, "PL 2025, c. 734, Pt. B, §10 (AMD); PL 2025, c. 734, Pt. B, §15 (AFF).", "(TEXT EFFECTIVE 1/01/27)"), self.part("2", "Water."))
        self.page("PL 1995, c. 5, §1 (NEW). PL 2025, c. 734, Pt. B, §10 (AMD). PL 2025, c. 734, Pt. B, §15 (AFF).", *parts, varies=True)
        self.law(2025, "R2", 734, "April 13, 2026", self.REWRITES.replace("Sec. 1.", "Sec. B-10."), "Sec. B-15. Effective date. This Part takes effect January 1, 2027.")
        record, text = self.compare("2026-10-02")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "in_force"})
        self.assertIn(f"\n1. Feed. {MAINE_TURNIP}\n2. Feed. Water.\n", text)
        self.assertNotIn("two turnips", text)
        with mock.patch("fazan._law._today8", lambda: "20270201"):
            text = self.run_law("text", "us-me/7/977")[1]
            self.assertIn(later, text)
            self.assertNotIn(MAINE_TURNIP, text)
        self.page(self.CHANGED, self.part("1", MAINE_TURNIP, mark="(TEXT EFFECTIVE UNTIL CONTINGENCY: See PL 1999, c. 586, §4)"), varies=True)
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-me/7/977")
        for part in (self.part("1", MAINE_TURNIP, mark="(CONFLICT: Text as amended by PL 2023, c. 179, §1)"), self.part("1", f"{MAINE_TURNIP} (TEXT EFFECTIVE 1/01/27) Two."), self.part("1", MAINE_TURNIP)):
            self.page(self.CHANGED, part, varies=True)
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-me/7/977")
        self.page(self.CHANGED, self.part("1", f"(CONFLICT: Text as amended by PL 2023, c. 179, §1) {MAINE_TURNIP}"))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-me/7/977")

    def test_a_section_that_starts_or_ends_later(self) -> None:
        self.page("PL 2025, c. 690, §1 (NEW). PL 2025, c. 690, §3 (AFF).", marks=("WHOLE SECTION TEXT EFFECTIVE 1/01/27",), varies=True)
        self.law(2025, "R2", 690, "April 13, 2026", self.REWRITES, "Sec. 3. Effective date. This Act takes effect January 1, 2027.")
        record, text = self.run_law("text", "us-me/7/977")
        self.assertEqual(record["act_status"], "not_yet_in_force")
        self.assertNotIn(MAINE_TURNIP, text)
        self.page("PL 1995, c. 5, §1 (NEW).", marks=("WHOLE SECTION TEXT EFFECTIVE UNTIL 12/31/27", "WHOLE SECTION TEXT REPEALED 12/31/27"), varies=True)
        self.assertEqual(self.run_law("text", "us-me/7/977")[0]["act_status"], "in_force")
        with mock.patch("fazan._law._today8", lambda: "20280101"):
            self.assertEqual(self.run_law("text", "us-me/7/977")[0]["act_status"], "not_in_force")

    def test_a_part_that_repealed_itself(self) -> None:
        gone = self.part("2", "", "PL 2023, c. 179, §2 (NEW); MRSA T. 7 §977, sub-§2 (RP).")
        self.page(self.CHANGED, self.part("1", MAINE_TURNIP), gone)
        self.law(2023, "S1", 179, "June 15, 2023", self.REWRITES, "Sec. 2. 7 MRSA §977, sub-§2 is enacted to read:\n2. Hay. This subsection is repealed July 1, 2025.")
        record, text = self.compare("2025-06-30", "2025-07-01")
        self.assertEqual(record["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"})
        self.law(2023, "S1", 179, "June 15, 2023", self.REWRITES)
        self.assertEqual(self.compare("2025-07-01")[0]["act_status"], {"day1": "unknown", "today": "in_force"})
        self.page("PL 1995, c. 5, §1 (NEW).", self.part("1", MAINE_TURNIP), gone.replace("PL 2023, c. 179", "PL 1995, c. 5"))
        record, _ = self.compare("2025-07-01")
        self.assertEqual(record["act_status"]["day1"], "in_force")
        self.assertIn("repealed itself on a day that is not told", self.gaps(record))

    def test_corrections_of_the_revisor(self) -> None:
        self.page("PL 1995, c. 5, §1 (NEW). RR 2023, c. 1, Pt. A, §4 (COR).")
        report = "%PDF\nREVISOR'S REPORT 2023\nChapter 1\nPART A\nSec. A-4. 7 MRSA §977 is corrected to read:\n1. Feed.\nSec. B-2. Effective date. This Part takes effect October 25, 2023."
        self.site[f"{MAINE}/doc/77"] = report.encode()
        self.assertEqual(self.compare("2023-09-30", "2023-10-01")[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"})
        self.site[f"{MAINE}/doc/77"] = report.replace("Sec. B-2.", "Sec. A-9.").encode()
        self.assertEqual(self.compare("2023-10-01")[0]["act_status"]["day1"], "unknown")

    def test_how_far_the_statutes_go(self) -> None:
        self.page(self.CHANGED)  # the act cannot be read: the text is proven from the day of the site on
        for term in (131,):
            self.site[f"{MAINE_LAWS}/getSessions?LegislatureTerm={term}"] = b"[]"
        self.assertEqual(self.compare("2026-09-30", "2026-10-01")[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"})
        self.assertIsNone(self.run_law("text", "us-me/7/977")[0]["unmerged_changes"])
        self.assertEqual(self.run_law("text", "us-me/7/977", "--as-of", "20261001")[0]["unmerged_changes"], [])

    def test_a_number_with_two_pages(self) -> None:
        self.page("PL 1985, c. 1 (NEW). PL 1987, c. 2 (RP).", " ", end="-1", marks=("REPEALED",))
        self.page("PL 1985, c. 3 (NEW).", end="-2")
        self.assertIn(MAINE_TURNIP, self.compare("2020-01-01")[1])
        self.page("PL 1985, c. 1 (NEW).", end="-1")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-me/7/977")

    def test_repealed_missing_and_broken(self) -> None:
        self.page("PL 1995, c. 5, §1 (NEW). PL 2023, c. 179, §1 (RP).", " ", marks=("REPEALED",))
        self.law(2023, "S1", 179, "June 15, 2023", self.REWRITES)
        self.assertEqual(self.compare("2023-10-24", "2023-10-25")[0]["act_status"], {"day1": "unknown", "day2": "not_in_force", "today": "not_in_force"})
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-me/7/978")
        self.site[f"{MAINE}/statutes/7/title7sec978.html"] = self.html(self.CHANGED, self.part("1", "Other."), number="9781")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-me/7/978")
        self.page(self.CHANGED)
        self.site[f"{MAINE_LAWS}/getSessions?LegislatureTerm=131"] = b"<html>Error</html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-me/7/977")
        self.site[f"{MAINE}/statutes/"] = b"<html>Maintenance</html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-me/7/977")

    def test_search(self) -> None:
        hit = '<li><a class="result_title" href="/legis/statutes/7/title7sec{0}.html"> Title 7, \u00a7{1}:\u00a0{2}</a><div>{2}...</div></li>'
        body = "<p>Searching Maine Revised Statutes in Title 7 for</p>" + hit.format("977-2", "977", "Turnips") + '<li><a class="result_title" href="/legis/statutes/7/title7ch9sec0.html">Title 7, Chapter 9: HORSES</a></li>'
        self.site[f"{MAINE}/statutes/search.asp"] = body.encode("cp1252")
        self.assertEqual(self.search("7 turnip"), [{"id": "us-me/7/977", "title": "7 M.R.S. § 977: Turnips", "citation_url": f"{MAINE}/statutes/7/title7sec977-2.html"}])
        self.site[f"{MAINE}/statutes/search.asp"] = b"<p>Searching Maine Revised Statutes for</p>"
        self.stops(EXIT_NOT_FOUND, self.search, "zebra")
        self.site[f"{MAINE}/statutes/search.asp"] = b"<p>Error</p>"
        self.stops(EXIT_UPSTREAM, self.search, "zebra")


# ---------------- Montana ----------------


MONTANA = "https://mca.legmt.gov/bills/"
MONTANA_BOOK = "https://archive.legmt.gov/content/Publications/sales/{}-montana-history-final-status.pdf"
MONTANA_OLD = "A stable shall give a horse a beet on Sunday."
MONTANA_NEW = "A stable shall give a horse two beets on Sunday."


class Montana(StateCase):
    state = "us-mt"
    act = "us-mt/7"
    article = "7-9-405"
    FIRST = "En. Sec. 1, Ch. 5, L. 1995"

    def setUp(self) -> None:
        super().setUp()
        self.site[f"{MONTANA}mca/index.html"] = b'<h1>Montana Code Annotated 2025</h1> <p><strong>Updated on December 1, 2026</strong></p><div class="title-toc-content"><ul><li><a href="./title_0070/chapters_index.html">TITLE 7. HORSES</a></li></ul></div>'
        patch = mock.patch("fazan._law.pdf_text", lambda body, **_: body.decode().partition("\n")[2])
        patch.start()
        self.addCleanup(patch.stop)
        for year in range(2009, 2025, 2):
            self.book(year)

    def book(self, year: int, *chapters: str) -> None:
        """"History and Final Status" of a session: the lines behind the number of each chapter."""
        address = "https://static.legmt.gov/Laws/MCA-Supplements/2025historyandFinalStatus_Updated.pdf" if year == 2025 else MONTANA_BOOK.format(year)
        rows = "".join(f"SB {n}\n\nINTRODUCED BY A PERSON\n5/01\nCHAPTER NUMBER ASSIGNED\n\t\t CHAPTER NUMBER {c}\n\n49\n48\nSB {n + 1} INTRODUCED BY B\n" for n, c in enumerate(chapters, 1))
        table = "".join(f"Ch. {c.split()[0]} ........HB 77.......10/01/{year}\n" for c in chapters)
        self.site[address] = f"%PDF\nMONTANA HISTORY AND FINAL STATUS {year}\nEFFECTIVE DATES\n{rows}{table}".encode()

    def address(self, year: int) -> str:
        if year <= 2013:
            return f"{MONTANA}{year}/mca/7/9/7-9-405.htm"
        return MONTANA + {2015: "2016/mca/", 2017: "2017/mca/", 2018: "2017/mca-update-112018/", 2019: "2019/mca/", 2021: "2022/mca/", 2023: "2024/mca/", 2025: "mca/"}[year] + "title_0070/chapter_0090/part_0040/section_0050/0070-0090-0040-0050.html"

    def edition(self, year: int, history: str, *texts: tuple[str, str] | str) -> None:
        """An edition in the form of its year. A text is its words, or (the clause before its title, its words)."""
        held = [t if isinstance(t, tuple) else ("", t) for t in texts]
        if year <= 2013:
            parts = "".join(f"<p><br>&nbsp;&nbsp;<b>7-9-405.  {f'{c} ' if c else ''}Beets. </b> (1) Hay is dry.\n<br>&nbsp;&nbsp;(2) {w} " for c, w in held)
            body = f'<html><body><p><center><img ALT="Montana Code Annotated {year}"><p><IMG ALT="Clickable Image"></center>\n{parts}<p>&nbsp;<FONT SIZE="-1"><b>History:</b> {history}. \n<p><MAP NAME="menu"></MAP></BODY></html>'
        else:
            parts = "".join(f"""<div class="section-content"><p class="line-indent"><span class="catchline"><span class="citation">7-9-405</span>.&#8195;{f'<span class="effective-clause">{c}</span> ' if c else ''}Beets.</span> (1) Hay is dry.</p><p class="line-indent">(2)\t{w}</p></div>""" for c, w in held)
            name = "" if year == 2015 else f"<h1>Montana Code Annotated {2017 if year == 2018 else year}</h1>"
            body = f'<html><h1><img alt="">Montana Code Annotated</h1>{name}<div class="section-doc" id="x">{parts}</div><div class="history-doc"><div class="history-content"><p><span class="header">History:</span>&#8195;{history}.</p></div></div></html>'
        self.site[self.address(year)] = body.encode()

    def editions(self, change: str = "amd. Sec. 2, Ch. 44, L. 2023", first: int = 2009) -> None:
        """The same words up to 2021, and a change in 2023."""
        for year in (2009, 2011, 2013, 2015, 2017, 2018, 2019, 2021):
            if year >= first:
                self.edition(year, self.FIRST, MONTANA_OLD)
        for year in (2023, 2025):
            self.edition(year, f"{self.FIRST}; {change}", MONTANA_NEW)

    def test_an_edition_and_the_first_day_of_an_act(self) -> None:
        self.editions()
        self.book(2023, "44\n EFFECTIVE DATE: 5/22/2023 \u2011 SECTIONS 1 AND 3 \u20115\n\t\t EFFECTIVE DATE: 7/01/2023 - SECTION 2")
        record, text = self.compare("2012-06-01", "2023-06-30", "2023-07-01")
        self.assertEqual((set(record["act_status"].values()), record["decision"]), ({"in_force"}, "choose"))
        self.assertIn(f"### 7-9-405 — § 7-9-405: Beets [text of the act on 20230630]\n(1) Hay is dry.\n(2) {MONTANA_OLD}\n\n> [Montana note, not law] History: {self.FIRST}.", text)
        self.assertIn(f"Beets [in force since 20230701]\n(1) Hay is dry.\n(2) {MONTANA_NEW}\n", text)
        self.assertIn("Sec. 2, Ch. 44, L. 2023 (HB 77), in effect from 2023-07-01", self.gaps(record))
        file, rest = self.file(record), self.told(record)
        dates = ("2012-06-01", "2023-06-30", "2023-07-01")
        self.assertEqual(self.check(f'"{MONTANA_OLD}" [§ 7-9-405]({file}#day2). "{MONTANA_NEW}" [§ 7-9-405]({file}#day3). {rest}', *dates), "passed ")
        for words, at in ((MONTANA_NEW, "day2"), (MONTANA_OLD, "day3"), (MONTANA_NEW.replace("two", "ten"), "day3")):
            self.assertTrue(self.check(f'"{words}" [§ 7-9-405]({file}#{at}). {rest}', *dates).startswith("blocked"))
        self.assertEqual(self.compare("2012-06-01", "2022-01-01")[0]["act_status"]["day1"], "in_force")

    def test_first_days_that_are_not_plain(self) -> None:
        self.editions()
        for chapter in ("44\n EFFECTIVE DATE: SECTIONS 1 AND 2 ARE EFFECTIVE ON THE DATE THAT THE\nCOURT DECIDES", "44\n EFFECTIVE DATE: 7/01/2023 - SECTION 1", "44\n EFFECTIVE DATE: 7/01/2023 - SECTION 2\n EFFECTIVE DATE: 8/01/2023 - SECTION 2", "45\n EFFECTIVE DATE: 7/01/2023 - ALL SECTIONS"):
            self.book(2023, chapter)
            self.assertEqual(self.compare("2022-12-31", "2023-06-30", "2025-10-02")[0]["act_status"], {"day1": "in_force", "day2": "unknown", "day3": "unknown", "today": "unknown"}, chapter)
        for year in (2021, 2023, 2025):  # three years later it had started
            self.edition(year, f"{self.FIRST}; amd. Sec. 2, Ch. 44, L. 2021", MONTANA_NEW)
        self.assertEqual(self.compare("2024-12-30", "2025-01-01")[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"})

    def test_the_lines_of_the_book(self) -> None:
        rows = us_states_mt.starts_of("CHAPTER NUMBER 7\n EFFECTIVE DATE: 5/13/2025 - SECTIONS 1-4, 13 AND 14,\n22-23, AND 25-31\n\n10\n\n0\nHB 9 INTRODUCED BY C\nCHAPTER NUMBER 8\nEFFECTIVE DATE: 1/01/2024, APPLIES TO THE INCOME TAX YEAR\nBEGINNING AFTER DECEMBER 31, 2023. - SECTIONS 1 AND 9 -11\n")
        self.assertEqual(rows, {7: [("20250513", {1, 2, 3, 4, 13, 14, 22, 23, *range(25, 32)})], 8: [("20240101", {1, 9, 10, 11})]})

    def test_two_changes_by_one_act(self) -> None:
        self.editions("amd. Secs. 2 and 3, Ch. 44, L. 2025")
        self.edition(2023, self.FIRST, MONTANA_OLD)
        self.book(2025, "44\n EFFECTIVE DATE: 10/01/2025 - SECTION 2\n EFFECTIVE DATE: 7/01/2026 - SECTION 3")
        record, _ = self.compare("2025-09-30", "2025-10-01", "2026-07-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"})
        self.assertIn("that of 2025 can already have the words of Sec. 3, Ch. 44, L. 2025, which starts on 2026-07-01", self.gaps(record))

    def test_a_text_that_starts_later(self) -> None:
        self.editions("amd. Sec. 2, Ch. 44, L. 2025")
        self.edition(2023, self.FIRST, MONTANA_OLD)
        self.edition(2025, f"{self.FIRST}; amd. Sec. 2, Ch. 44, L. 2025", ("(Temporary)", MONTANA_OLD), ("(Effective January 1, 2027)", MONTANA_NEW))
        self.book(2025, "44\n EFFECTIVE DATE: 1/01/2027 - ALL SECTIONS")
        record, text = self.compare("2026-06-06")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("same", "in_force"))
        self.assertNotIn(MONTANA_NEW, text)
        with mock.patch("fazan._law._today8", lambda: "20270102"):
            text = self.run_law("text", "us-mt/7-9-405")[1]
        self.assertIn(f"[in force since 20270101]\n(1) Hay is dry.\n(2) {MONTANA_NEW}", text)
        self.assertNotIn(MONTANA_OLD, text)

    def test_a_text_that_ends(self) -> None:
        self.editions()
        self.book(2023, "44\n EFFECTIVE DATE: 7/01/2023 - ALL SECTIONS")
        history = f"{self.FIRST}; amd. Sec. 2, Ch. 44, L. 2023"
        self.edition(2025, history, f'{MONTANA_NEW} <span class="effective-clause">(Terminates June 30, 2026--sec. 5, Ch. 44, L. 2023.)</span>')
        record, text = self.compare("2026-06-30", "2026-07-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.assertIn(f"(2) {MONTANA_NEW}\n", text)
        self.assertIn("Terminates June 30, 2026", self.gaps(record))
        for clause in ("(Terminates on occurrence of contingency--sec. 5, Ch. 44, L. 2023.)", "(Subsection (2) terminates June 30, 2027--sec. 5, Ch. 44, L. 2023.)"):
            self.edition(2025, history, f"{MONTANA_NEW} {clause}")
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-mt/7-9-405")

    def test_words_changed_without_an_act(self) -> None:
        self.editions()
        self.book(2023, "44\n EFFECTIVE DATE: 7/01/2023 - ALL SECTIONS")
        self.edition(2025, f"{self.FIRST}; amd. Sec. 2, Ch. 44, L. 2023", MONTANA_NEW.replace("Sunday", "Sundays"))
        self.assertEqual(self.compare("2024-12-31", "2025-06-06", "2026-01-01")[0]["act_status"], {"day1": "in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"})

    def test_votes_and_special_sessions(self) -> None:
        for change in ("amd. Sec. 1, I.M. No. 190, approved Nov. 8, 2022", "amd. Sec. 4, Ch. 2, Sp. L. November 2022"):
            self.editions(change)
            self.assertEqual(self.compare("2021-12-31", "2023-06-06", "2026-06-06")[0]["act_status"], {"day1": "in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"}, change)

    def test_a_new_a_repealed_and_a_renumbered_section(self) -> None:
        self.book(2023, "44\n EFFECTIVE DATE: 7/01/2023 - ALL SECTIONS")
        self.book(2025, "9\n EFFECTIVE DATE: 10/01/2025 - ALL SECTIONS")
        self.edition(2023, "En. Sec. 2, Ch. 44, L. 2023", MONTANA_NEW)
        gone = '<h1>Montana Code Annotated 2025</h1><div class="section-content"><p><span class="catchline"><span class="citation">7-9-405</span>.&#8195;{}.</span> Sec. 3, Ch. 9, L. 2025.</p></div><div class="history-content"><p>History: En. Sec. 2, Ch. 44, L. 2023.</p></div>'
        self.site[self.address(2025)] = gone.format("Repealed").encode()
        self.assertEqual(self.compare("2023-06-30", "2023-07-01", "2025-09-30", "2025-10-01")[0]["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "day3": "in_force", "day4": "not_in_force", "today": "not_in_force"})
        self.site[self.address(2025)] = gone.format("Terminated").encode()
        self.assertEqual(self.compare("2025-10-01")[0]["act_status"]["day1"], "unknown")
        self.edition(2023, "En. Sec. 2, Ch. 9, L. 1985; Sec. 7-1-1, MCA 2021; redes. 7-9-405 by Sec. 2, Ch. 44, L. 2023", MONTANA_NEW)
        self.edition(2025, "En. Sec. 2, Ch. 9, L. 1985; Sec. 7-1-1, MCA 2021; redes. 7-9-405 by Sec. 2, Ch. 44, L. 2023", MONTANA_NEW)
        self.assertEqual(self.compare("2023-06-30", "2023-07-01")[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"})

    def test_after_the_newest_edition(self) -> None:
        self.editions()
        self.book(2023, "44\n EFFECTIVE DATE: 7/01/2023 - ALL SECTIONS")
        self.assertIsNone(self.run_law("text", "us-mt/7-9-405")[0]["unmerged_changes"])
        self.assertEqual(self.run_law("text", "us-mt/7-9-405", "--as-of", "20261201")[0]["unmerged_changes"], [])
        with mock.patch("fazan._law._today8", lambda: "20270601"):
            self.assertEqual(self.compare("2027-05-01")[0]["act_status"], {"day1": "unknown", "today": "in_force"})
        self.site[f"{MONTANA}mca/index.html"] = self.site[f"{MONTANA}mca/index.html"].replace(b"Annotated 2025", b"Annotated 2027").replace(b"2026", b"2027")
        self.edition(2025, self.FIRST, MONTANA_NEW)
        self.site[self.address(2025)] = self.site[self.address(2025)].replace(b"Annotated 2025", b"Annotated 2027")
        with mock.patch("fazan._law._today8", lambda: "20271225"):  # the address of the edition of 2025 is not known here
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-mt/7-9-405", "--as-of", "20260606")

    def test_missing_and_broken(self) -> None:
        self.editions()
        self.assertEqual(self.compare("2010-12-31", "2012-01-01")[0]["act_status"]["day1"], "unknown")
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-mt/7-9-406")
        self.site[self.address(2025)] = '<h1>Montana Code Annotated 2025</h1><div class="section-content"><p><span class="catchline">7-9-405 through 7-9-409 reserved.</span></p></div>'.encode()
        self.assertEqual(self.compare("2026-06-06", "2024-01-01")[0]["act_status"], {"day1": "unknown", "day2": "unknown", "today": "unknown"})
        self.site[self.address(2023)] = b"<h1>Montana Code Annotated 2021</h1>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-mt/7-9-405")
        self.editions()
        self.site[MONTANA_BOOK.format(2023)] = b"<html>Request rejected</html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-mt/7-9-405", "--as-of", "20240101")
        self.site[f"{MONTANA}mca/index.html"] = b"<html>Request rejected</html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-mt/7-9-405")

    def test_search_by_the_names(self) -> None:
        root = f"{MONTANA}mca/title_0070/"
        page = '<div class="{}-toc-content"><ul>{}</ul></div>'
        row = '<li><a href="{}">{}</a></li>'
        self.site[f"{root}chapters_index.html"] = page.format("chapter", row.format("./chapter_0090/parts_index.html", "CHAPTER 9. FEED") + row.format("./chapter_0010/parts_index.html", "CHAPTER 1. STALLS")).encode()
        self.site[f"{root}chapter_0010/parts_index.html"] = page.format("part", row.format("./part_0010/sections_index.html", "Part 1. Doors")).encode()
        self.site[f"{root}chapter_0010/part_0010/sections_index.html"] = page.format("section", row.format("./x.html", '<span class="citation">7-1-101</span>&nbsp;Size')).encode()
        self.site[f"{root}chapter_0090/parts_index.html"] = page.format("part", row.format("./part_0040/sections_index.html", "Part 4. Roots")).encode()
        self.site[f"{root}chapter_0090/part_0040/sections_index.html"] = page.format("section", row.format("./a.html", '<span class="citation">7-9-405</span>&nbsp;Beets') + row.format("./b.html", '<span class="citation">7-9-406</span>&nbsp;through 7-9-409 reserved')).encode()
        self.assertEqual(self.search("7 feed beets"), [{"id": "us-mt/7-9-405", "title": "Mont. Code § 7-9-405: Beets (Part 4. Roots)", "citation_url": f"{root}chapter_0090/part_0040/a.html"}])
        self.stops(EXIT_NOT_FOUND, self.search, "7 zebra")
        self.stops(EXIT_USAGE, self.search, "zebra")


# ---------------- Vermont ----------------


VERMONT = "https://legislature.vermont.gov/"
VERMONT_ACT = VERMONT + "Documents/{0}/Docs/ACTS/ACT{1:03d}/ACT{1:03d}%20As%20Enacted.pdf"
VERMONT_OATS = "A stable shall give a horse oats on Sunday."
VERMONT_RYE = "A stable shall give a horse rye on Sunday."


class Vermont(StateCase):
    state = "us-vt"
    act = "us-vt/6"
    article = "977"

    def setUp(self) -> None:
        super().setUp()
        self.site[f"{VERMONT}statutes/title/06"] = self.html(
            '<ul><li><a href="/statutes/chapter/06/005">Chapter 005: Hay</a> <span>Contains: §§ 501 - 978</span></li><li><a href="/statutes/chapter/06/009">Chapter 009: Feed</a> <span>Contains: §§ 950 - 990a</span></li>'
            '<li><a href="/statutes/chapter/06/011">Chapter 011: Stalls</a> <span>Contains: §§ 1101 - 1120</span></li></ul>'
        )
        self.site[f"{VERMONT}statutes/section/06/009/00977"] = self.html("<b>(Cite as: V.S.A. )</b>")
        patch = mock.patch("fazan._law.pdf_text", lambda body: body.decode().partition("\n")[2])
        patch.start()
        self.addCleanup(patch.stop)

    @staticmethod
    def html(body: str) -> bytes:
        return f'<html><body><div id="main-content"><p>The Statutes below now include the actions of the 2026 session of the General Assembly.</p>{body}</div></body></html>'.encode()

    @staticmethod
    def item(history: str, *lines: str, title: str = "Oats", name: str = "§ 977") -> str:
        words = "".join(x if x.startswith("<") else f'<p style="text-indent:19.2px">{x}</p>' for x in (*lines, f"({history})"))
        return f"<li><p><b>{name}. {title}</b></p>{words}</li>"

    def page(self, *items: str, section: str = "977") -> None:
        number = section.rstrip("abcdefghijklmnopqrstuvwxyz")
        self.site[f"{VERMONT}statutes/section/06/005/{int(number):05d}{section[len(number):]}"] = self.html(f'<ul class="item-list statutes-detail">{"".join(items)}</ul><b>(Cite as: 6 V.S.A. § {section})</b>')

    def law(self, folder: int, number: int, passed: str, *clauses: str, heading: str = "EFFECTIVE DATE") -> None:
        last = "".join(f"{c}\n" for c in clauses)
        self.site[VERMONT_ACT.format(folder, number)] = (
            f"%PDF\nNo. {number}\nPage 1 of 1\nNo. {number}. An act relating to horses.\nSec. 1. 6 V.S.A. § 977 is amended to read:\n§ 977. OATS\nThis applies.\n"
            + (f"Sec. 9. {heading}\n{last}" if clauses else "") + f"Date Governor signed bill: {passed}\n"
        ).encode()

    def test_the_days_in_the_history(self) -> None:
        self.page(self.item("Added 1995, No. 5, § 1; amended 2023, No. 44 (Adj. Sess.), § 1, eff. May 2, 2024.", VERMONT_OATS))
        self.law(2024, 44, "May 2, 2024", "This act shall take effect on passage and shall apply only to a horse sold after 2020.")
        record, text = self.compare("1990-01-01", "2024-05-01", "2024-05-02")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"})
        self.assertIn(f"### 977 — § 977: Oats [in force since 20240502]\n{VERMONT_OATS}\n\n> [Vermont note, not law] Added 1995, No. 5, § 1; amended 2023, No. 44 (Adj. Sess.), § 1, eff. May 2, 2024.", text)
        self.assertIn("shall apply only to a horse sold after 2020", text.partition(RULES)[2])
        self.assertNotIn("Page 1 of 1", text)
        record, _ = self.compare("2024-05-02")
        file, rest = self.file(record), self.told(record) + f' "shall apply only to a horse sold after 2020" [rule]({self.file(record)}#rule)'
        self.assertEqual(self.check(f'"{VERMONT_OATS}" [§ 977]({file}#day1). {rest}', "2024-05-02"), "passed ")
        self.assertTrue(self.check(f'"{VERMONT_RYE}" [§ 977]({file}#day1). {rest}', "2024-05-02").startswith("blocked"))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-vt/6/977", "--as-of", "20240501")

    def test_a_word_cut_at_a_line_end_stays_open_in_a_rule(self) -> None:
        self.page(self.item("Added 1995, No. 5, § 1; amended 2023, No. 44 (Adj. Sess.), § 1, eff. May 2, 2024.", VERMONT_OATS))
        # The reader still finds the rule by a word that is cut, and the comparison shows that nothing tells which of two words it is.
        self.law(2024, 44, "May 2, 2024", f"This act shall take effect on passage and shall app{UNSURE}ly only where the directors resign from office, and the parties re{UNSURE}sign{UNSURE}ing the sale re{UNSURE}sign it.")
        record, text = self.compare("2024-05-02")
        self.assertIn(f"shall app{UNSURE}ly only where the directors resign from office, and the parties re{UNSURE}sign{UNSURE}ing the sale re{UNSURE}sign it.", text.partition(RULES)[2])
        self.assertEqual(record["rules_found"], 1)
        with mock.patch("fazan._law.unordered", return_value=[3]):
            self.assertIn("order of its page(s) 3 is not certain", " ".join(self.compare("2024-05-02")[0]["gaps"]))

    def test_a_comparison_from_before_the_hyphens_is_made_again(self) -> None:
        self.page(self.item("Added 1995, No. 5, § 1; amended 2023, No. 44 (Adj. Sess.), § 1, eff. May 2, 2024.", VERMONT_OATS))
        self.law(2024, 44, "May 2, 2024", "This act shall take effect on passage and shall apply only to a horse sold after 2020.")
        record = self.compare("2024-05-02")[0]
        self.assertEqual((record["edition"], passages.edition("us-tx"), passages.edition("uk")), (passages.EDITION,) * 3)
        said = f'"{VERMONT_OATS}" [§ 977]({self.file(record)}#day1). {self.told(record)} "shall apply only to a horse sold after 2020" [rule]({self.file(record)}#rule)'
        self.assertEqual(self.check(said, "2024-05-02"), "passed ")
        manifest = Path(record["path"]).parent / "manifest.jsonl"
        manifest.write_text(manifest.read_text().replace(f'"edition": {passages.EDITION}', '"edition": 7'))
        self.assertIn("older version", self.check(said, "2024-05-02"))
        self.assertEqual(recheck._compare({**record, "edition": 7}, [], "", "")["state"], "changed")

    def test_an_act_without_a_day_is_read(self) -> None:
        self.page(self.item("Added 1995, No. 5, § 1; amended 2023, No. 44 (Adj. Sess.), § 1.", VERMONT_OATS))
        for clauses, before, first in (
            (("This act shall take effect on July 1, 2024.",), "2024-06-30", "2024-07-01"), ((), "2024-06-30", "2024-07-01"), (("This act shall take effect on passage.",), "2024-05-01", "2024-05-02"),
            (("(a) This section and Secs. 2 and 3 (6 V.S.A. § 980(b); hay) shall take effect on", "passage.", "(b) Secs. 1, 4–6 shall take effect on January 1, 2025."), "2024-12-31", "2025-01-01"),
            (("(a) Secs. 2–8 shall take effect on January 1,", "VT LEG #377 v.1", "No. 44", "2024", "Page 2 of 2", "2025.", "(b) All other sections shall take effect on July 1, 2024."), "2024-06-30", "2024-07-01"),
        ):
            self.law(2024, 44, "May 2, 2024", *clauses)
            self.assertEqual(self.compare(before, first)[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"}, clauses)
        for clauses in (
            ("This act shall take effect on July 1, 2024, except that Sec. 1 shall take effect on January 1, 2025.",), ("This act shall take effect when the horses agree.",), ("(a) Sec. 1(b) shall take effect on passage.", "(b) The remaining sections shall take effect on July 1, 2024."),
            ("Sec. 2 shall take effect on July 1, 2024.",), ("(a) This act shall take effect on passage.", "(b) This act shall take effect on July 1, 2024 for stalls."),
        ):
            self.law(2024, 44, "May 2, 2024", *clauses)
            self.assertEqual(self.compare("2025-08-08")[0]["act_status"], {"day1": "unknown", "today": "in_force"}, clauses)
        self.law(2024, 44, "May 2, 2024", "This act shall take effect on passage.", heading="FINDINGS")  # no clause that the program knows
        self.assertEqual(self.compare("2025-08-08")[0]["act_status"]["day1"], "unknown")
        del self.site[VERMONT_ACT.format(2024, 44)]
        self.assertEqual(self.compare("2025-08-08")[0]["act_status"], {"day1": "unknown", "today": "in_force"})

    def test_an_old_act_need_not_be_read(self) -> None:
        self.page(self.item("Added 1995, No. 5, § 1; amended 2019, No. 131 (Adj. Sess.), § 1.", VERMONT_OATS))
        self.assertEqual(self.compare("2023-12-30", "2024-01-01")[0]["act_status"], {"day1": "unknown", "day2": "in_force", "today": "in_force"})

    def test_a_start_that_is_no_plain_day(self) -> None:
        self.page(self.item("Added 1995, No. 5, § 1; amended 2023, No. 44 (Adj. Sess.), § 1, eff. for tax years beginning on and after January 1, 2024.", VERMONT_OATS))
        self.law(2024, 44, "May 2, 2024")
        self.assertEqual(self.compare("2025-08-08")[0]["act_status"], {"day1": "unknown", "today": "in_force"})

    def test_the_sessions(self) -> None:
        acts = us_states_vt.changes("Added 1971, No. 184 (Adj. Sess.), § 1; amended 2009, No. 1 (Sp. Sess.), § 2; 2019, No. 131 (Adj. Sess.), § 4; 2025, No. 7, § 1, eff. April 3, 2025.")
        self.assertEqual([(c.made, c.starts, c.text) for c in acts], [("1972", "", ""), ("2009", "", ""), ("2020", "", VERMONT_ACT.format(2020, 131)), ("2025", "20250403", VERMONT_ACT.format(2026, 7))])
        self.assertEqual(us_states_vt.start_of("Sec. 1. X\nDate Governor signed bill: July 1, 2024\n", ["1"]), ("20240701", "20250701"))
        self.assertEqual(us_states_vt.start_of("Sec. 9. EFFECTIVE DATE\nThis act shall take effect on July 1, 2020.\nBecame law by the July 9, 2020 legislative override of Governor’s veto.\n", ["1"]), ("20200709", "20200709"))

    def test_two_texts_with_their_days(self) -> None:
        old = "Added 1995, No. 5, § 1."
        self.page(
            self.item(old, VERMONT_OATS, title="Oats [Effective until March 9, 2027; see also§ 977 effective March 9, 2027, set out below]"),
            self.item("Added 1995, No. 5, § 1; amended 2025, No. 40 (Adj. Sess.), § 1, eff. March 9, 2027.", VERMONT_RYE, title="Oats [Effective March 9, 2027; see also § 977 effective until March 9, 2027, set out above]"),
        )
        self.law(2026, 40, "May 2, 2026", "This act shall take effect on March 9, 2027.")
        record, text = self.compare("2024-01-01")
        self.assertEqual(record["decision"], "same")
        self.assertNotIn(VERMONT_RYE, text)
        with mock.patch("fazan._law._today8", lambda: "20270401"):
            self.assertIn(f"[in force since 20270309]\n{VERMONT_RYE}", self.run_law("text", "us-vt/6/977")[1])
        self.page(self.item("Added 2025, No. 40 (Adj. Sess.), § 1, eff. March 9, 2027.", VERMONT_RYE, title="Oats [Effective March 9, 2027]"))
        self.assertEqual(self.compare("2024-01-01")[0]["act_status"], {"day1": "not_yet_in_force", "today": "not_yet_in_force"})
        self.page(self.item(old, VERMONT_OATS, title="Oats [Effective March 9, 2027 or on effective date of rules]"))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-vt/6/977")
        self.page(self.item(old, VERMONT_OATS), self.item(old, VERMONT_RYE))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-vt/6/977")

    def marked(self, first: str, second: str) -> str:
        return self.item(
            "Added 1995, No. 5, § 1; amended 2025, No. 40 (Adj. Sess.), § 1, eff. March 9, 2027.", "(a) Hay is dry.",
            f"<center>[Subsection (b) {first}]</center>", "(b) Oats:", '<p style="text-indent:38.4px">(1) on Sunday.</p>', f"<center>[Subsection (b) {second}]</center>", "(b) Rye:", '<p style="text-indent:38.4px">(1) on Monday.</p>', "(c) Straw is not feed.",
        )

    def test_a_subsection_in_two_texts(self) -> None:
        self.page(self.marked("effective until March 9, 2027; see also subsection (b) effective March 9, 2027, set out below.", "effective March 9, 2027; see also subsection (b) effective until March 9, 2027, set out above."))
        self.law(2026, 40, "May 2, 2026", "This act shall take effect on March 9, 2027.")
        self.assertIn("Oats [in force since", self.run_law("text", "us-vt/6/977")[1].replace("text of the act on 20261225", "in force since"))
        self.assertIn("\n(a) Hay is dry.\n(b) Oats:\n(1) on Sunday.\n(c) Straw is not feed.\n", self.compare("2024-01-01")[1])
        with mock.patch("fazan._law._today8", lambda: "20270401"):
            self.assertIn("[in force since 20270309]\n(a) Hay is dry.\n(b) Rye:\n(1) on Monday.\n(c) Straw is not feed.\n", self.run_law("text", "us-vt/6/977")[1])
        self.page(self.marked("effective until contingency met.", "effective when contingency met."))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-vt/6/977")

    def test_an_older_act_that_set_a_later_day(self) -> None:
        self.page(self.marked("effective until March 9, 2027.", "effective March 9, 2027.").replace("2025, No. 40 (Adj. Sess.), § 1, eff. March 9, 2027", "2009, No. 40, § 1, eff. June 1, 2009"))
        with mock.patch("fazan._law._today8", lambda: "20270401"):
            self.assertIn("[in force since 20270309]\n(a) Hay is dry.\n(b) Rye:", self.run_law("text", "us-vt/6/977")[1])

    def test_repealed_and_missing(self) -> None:
        self.page("<li><p><b>§§ 977, 978. Repealed. 2023, No. 44 (Adj. Sess.), § 1, eff. May 2, 2024.</b></p></li>")
        self.assertEqual(self.compare("2024-05-01", "2024-05-02")[0]["act_status"], {"day1": "unknown", "day2": "not_in_force", "today": "not_in_force"})
        self.page("<li><p><b>§ 977. Repealed. 1987, No. 74, § 2(b).</b></p></li>", self.item("Added 2023, No. 44 (Adj. Sess.), § 1, eff. June 17, 2024.", VERMONT_RYE))
        self.assertIn(VERMONT_RYE, self.run_law("text", "us-vt/6/977")[1])
        self.assertEqual(self.compare("1985-01-01", "1990-01-01", "2024-06-17")[0]["act_status"], {"day1": "unknown", "day2": "not_yet_in_force", "day3": "in_force", "today": "in_force"})
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-vt/6/3000")
        self.site[f"{VERMONT}statutes/section/06/005/00979"] = self.html("<b>(Cite as: V.S.A. )</b>")
        self.site[f"{VERMONT}statutes/section/06/009/00979"] = self.html("<b>(Cite as: V.S.A. )</b>")
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-vt/6/979")
        self.site[f"{VERMONT}statutes/title/06"] = b"<html><body>Busy</body></html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-vt/6/977")

    def test_a_day_after_the_last_session(self) -> None:
        self.page(self.item("Added 1995, No. 5, § 1.", VERMONT_OATS))
        with mock.patch("fazan._law._today8", lambda: "20270401"):
            self.assertIn("session of 2026: a later act can be missing", self.gaps(self.compare("2026-12-01")[0]))
        self.assertNotIn("later act can be missing", self.gaps(self.compare("2026-12-01")[0]))

    def test_search(self) -> None:
        row = {"Chapter": "Hay", "Section": "6 V.S.A. § 977a. Oats [Effective March 9, 2027]", "Parent": "06", "ChapterId": "005", "Name": "00977a"}
        address = f"{VERMONT}statutes/loadStatuteSearchResults/"
        self.site[f"{address}?Keywords=oats&Title=06"] = json.dumps({"data": [row, row | {"Section": "9A V.S.A. § 2-105. Goods", "Parent": "09A"}]}).encode()
        self.assertEqual(self.search("6 oats"), [{"id": "us-vt/6/977a", "title": "6 V.S.A. § 977a: Oats [Effective March 9, 2027] (Hay)", "citation_url": f"{VERMONT}statutes/section/06/005/00977a"}])
        self.site[f"{address}?Keywords=zebra&Title="] = b'{"data":[]}'
        self.stops(EXIT_NOT_FOUND, self.search, "zebra")
        self.site[f"{address}?Keywords=zebra&Title="] = b"<html>Error</html>"
        self.stops(EXIT_UPSTREAM, self.search, "zebra")


# ---------------- New York ----------------


NY_KEY = "s3cret-Value/42 +"
NY_OATS = "A stable shall give a horse oats once a day."
NY_MORE = "A stable shall give a horse oats twice a day."


class NewYorkCase(StateCase):
    """The service answers from `texts`: for each section the day a text was published and its words, None from the day it was gone."""

    state = "us-ny"
    act = "us-ny/AGM"
    article = "90-A"

    def setUp(self) -> None:
        super().setUp()
        self.texts: dict[str, list[tuple[str, str | None]]] = {"1": [("2014-09-22", "  § 1. Name.")]}
        self.repeals: dict[str, str] = {}
        self.hits: list[dict[str, str]] = []
        self.sent: list[object] = []
        env = mock.patch.dict(os.environ, {us_states_ny.KEY: NY_KEY})
        env.start()
        self.addCleanup(env.stop)

    @staticmethod
    def words(*paragraphs: str, star: str = "", marks: tuple[str, ...] = ()) -> str:
        return "\\n".join([f"  {star}§ 90-a. Oats. {paragraphs[0]}", *(f"  {p}" for p in paragraphs[1:]), *(f"  * NB {m}" for m in marks)])

    def put(self, *texts: tuple[str, str | None], number: str = "90-A") -> None:
        self.texts[number] = list(texts)

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        self.sent.append(how.get("secret"))
        params = dict(how.get("params") or parse_qsl(urlsplit(url).query))  # type: ignore[call-overload]
        self.asked.append(url)
        status, answer = self.answer(urlsplit(url).path.removeprefix("/api/3/laws/").split("/"), params)
        return status, json.dumps(answer).encode(), {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, url

    def answer(self, path: list[str], params: dict[str, object]) -> tuple[int, dict[str, object]]:
        ok = lambda result, **more: (200, {"success": True, "result": result, **more})  # noqa: E731
        day = str(params.get("date"))
        if path[-1] == "search":
            return ok({"items": [{"result": h} for h in self.hits]}, total=len(self.hits))
        if path == ["repealed"]:
            rows = [{"lawId": "AGM", "locationId": n, "publishedDate": d, "repealedDate": d} for n, d in self.repeals.items()]
            return ok({"items": rows[int(str(params["offset"])) - 1 :]}, total=len(rows))
        if len(path) == 1:
            if day < "2014-09-22":
                return 404, {"success": False, "errorCode": 22}
            items = []
            for number, texts in self.texts.items():
                held = [t for t in texts if t[0] <= day]
                if held and held[-1][1] is not None:
                    items.append({"locationId": number, "docType": "SECTION", "activeDate": held[-1][0], "repealed": False, "documents": {"items": []}})
            return ok({"lawVersion": {"activeDate": "2014-09-22"}, "info": {"lawId": path[0]}, "documents": {"locationId": "-CH69", "docType": "CHAPTER", "repealed": False, "documents": {"items": items}}})
        texts = [t for t in self.texts.get(path[1], []) if t[1] is not None]
        held = [t for t in texts if t[0] <= day]
        if not held:
            return 404, {"success": False, "errorCode": 21}
        # As the service does, also after the section was gone.
        return ok({"lawId": path[0], "locationId": path[1], "title": "Oats", "publishedDates": [d for d, _ in texts], "activeDate": held[-1][0], "text": held[-1][1], "parentLocationIds": ["-CH69", "A7"]})

    def changed(self) -> None:
        self.put(("2014-09-22", self.words(NY_OATS)), ("2020-06-05", self.words(NY_MORE)))


class NewYork(NewYorkCase):
    def test_two_wordings_with_the_day_of_publication_and_no_day_of_start(self) -> None:
        self.changed()
        record, text = self.compare("2019-08-01", "2021-03-01", article="90-a")
        self.assertEqual((record["decision"], record["id"], record["article"], record["official"]), ("choose", "us-ny/AGM", "§ 90-A", True))
        self.assertIn(f"### 90-A — § 90-A: Oats [text of the act on 20190801]\n§ 90-a. Oats. {NY_OATS}\n\n> [New York note, not law] This text was published on 2014-09-22. That is not the day on which it took effect", text)
        self.assertIn(f"[text of the act on 20210301]\n§ 90-a. Oats. {NY_MORE}", text)
        self.assertNotIn("in force since", text)
        gaps = self.gaps(record)
        self.assertIn("published on 2014-09-22, 2020-06-05: do not give these days as the start of a rule", gaps)
        self.assertIn("an act that the source does not name, published on 2020-06-05", gaps)
        self.assertNotIn("published on 2014-09-22 (", gaps)  # the first day of the collection is no change

    def test_the_same_wording_on_all_days(self) -> None:
        self.changed()
        self.assertEqual(self.compare("2021-03-01")[0]["decision"], "same")

    def test_an_answer_with_the_wrong_day_or_word_is_blocked(self) -> None:
        self.changed()
        days = ("2019-08-01", "2021-03-01")
        record, _ = self.compare(*days)
        file, rest = self.file(record), self.told(record)
        self.assertEqual(self.check(f'"{NY_OATS}" [§ 90-a]({file}#day1). {rest}', *days), "passed ")
        self.assertTrue(self.check(f'"{NY_OATS}" [§ 90-a]({file}#day2). {rest}', *days).startswith("blocked"))
        self.assertTrue(self.check(f'"{NY_OATS.replace("once", "thrice")}" [§ 90-a]({file}#day1). {rest}', *days).startswith("blocked"))
        self.assertTrue(self.check(f'"This text was published on 2014-09-22" [§ 90-a]({file}#day1). {rest}', *days).startswith("blocked"))

    def test_the_days_before_the_oldest_text_are_refused(self) -> None:
        self.changed()
        self.assertIn("the source keeps texts since 2014-09-22", self.refused(EXIT_UPSTREAM, "text", "us-ny/AGM/90-A", "--as-of", "20140921"))
        self.put(("2018-05-04", self.words(NY_OATS)))
        self.assertIn("oldest text of New York Agriculture and Markets Law § 90-A in the source was published on 2018-05-04", self.refused(EXIT_UPSTREAM, "text", "us-ny/AGM/90-A", "--as-of", "20160101"))
        record, text = self.compare("2010-01-01", "2016-01-01")
        self.assertEqual((record["decision"], record["act_status"]), ("incomplete", {"day1": "unknown", "day2": "unknown", "today": "in_force"}))
        self.assertEqual(text.count(NY_OATS), 1)

    def test_a_change_can_be_law_before_it_is_published(self) -> None:
        self.changed()
        self.assertIn("published others on 2020-06-05, 4 days later", self.refused(EXIT_UPSTREAM, "text", "us-ny/AGM/90-A", "--as-of", "20200601"))
        self.assertIn("published others on 2020-06-05, 60 days later", self.refused(EXIT_UPSTREAM, "text", "us-ny/AGM/90-A", "--as-of", "20200406"))
        self.assertIn(NY_OATS, self.run_law("text", "us-ny/AGM/90-A", "--as-of", "20200405")[1])
        self.assertIn(NY_MORE, self.run_law("text", "us-ny/AGM/90-A", "--as-of", "20200605")[1])
        self.put(("2014-09-22", self.words(NY_OATS)), ("2020-06-05", self.words(NY_OATS)))  # published again, and nothing changed
        self.assertIn(NY_OATS, self.run_law("text", "us-ny/AGM/90-A", "--as-of", "20200601")[1])

    def test_a_change_told_in_advance_does_not_excuse_one_published_before_it(self) -> None:
        """The words that the marks give for 15 June came out without a mark on 5 June: they can have been law on the 1st."""
        both = "\\n".join([self.words(NY_OATS, star="* ", marks=("Effective until June 15, 2020",)), self.words(NY_MORE, star="* ", marks=("Effective June 15, 2020",))])
        ask = ("text", "us-ny/AGM/90-A", "--as-of", "20200601")
        self.put(("2014-09-22", both), ("2020-06-05", self.words(NY_MORE)))
        self.assertIn("published others on 2020-06-05, 4 days later", self.refused(EXIT_UPSTREAM, *ask))
        self.put(("2014-09-22", both), ("2020-06-15", self.words(NY_MORE)))
        self.assertIn(NY_OATS, self.run_law(*ask)[1])

    def test_an_end_told_in_advance_does_not_excuse_a_section_gone_before_it(self) -> None:
        ask = ("text", "us-ny/AGM/90-A", "--as-of", "20200601")
        for mark in ("Expires June 15, 2020", "Effective until June 15, 2020", "Repealed June 15, 2020"):
            whole = self.words(NY_OATS, star="* ", marks=(mark,))
            with self.subTest(mark):
                self.put(("2014-09-22", whole), ("2020-06-05", None))
                self.assertIn("but not on", self.refused(EXIT_UPSTREAM, *ask))
                self.put(("2014-09-22", whole), ("2020-06-15", None))
                self.assertIn(NY_OATS, self.run_law(*ask)[1])

    def test_the_text_of_today_is_quoted_once_the_delay_is_told(self) -> None:
        self.changed()
        record, _ = self.run_law("text", "us-ny/AGM/90-A")
        self.assertIsNone(record["unmerged_changes"])
        [late] = record["may_lack"]
        quote = f'"{NY_MORE}" [§ 90-a]({self.file(record)})'
        self.assertIn("may lack a change", self.general(f"{quote}."))
        told = f"{quote}. The source is some days behind [open point]({self.file(record)}#{gap_id(late)})."
        self.assertTrue(self.general(told).startswith("passed"), self.general(told))

    def test_the_marks_tell_which_words_hold(self) -> None:
        both = "\\n".join([self.words(NY_OATS, star="* ", marks=("Effective until January 26, 2022",)), self.words(NY_MORE, star="* ", marks=("Effective January 26, 2022",))])
        self.put(("2014-09-22", self.words(NY_OATS)), ("2021-11-05", both), ("2022-03-04", self.words(NY_MORE)))
        for day, words, left in (("20211101", NY_OATS, ""), ("20220125", NY_OATS, "NB Effective January 26, 2022"), ("20220126", NY_MORE, "NB Effective until January 26, 2022"), ("20220220", NY_MORE, "NB Effective until")):
            with self.subTest(day):
                text = self.run_law("text", "us-ny/AGM/90-A", "--as-of", day)[1]
                law_, _, notes = text.partition("---")[2].partition("> [New York note")
                self.assertIn(words, law_)
                self.assertNotIn(NY_MORE if words == NY_OATS else NY_OATS, law_)
                self.assertNotIn("* ", law_)
                self.assertIn(left, notes)

    def test_words_still_to_come_and_words_that_are_over(self) -> None:
        self.put(("2019-04-19", self.words(NY_OATS, star="* ", marks=("Effective January 1, 2020",))), ("2020-01-10", self.words(NY_OATS)))
        record, text = self.run_law("text", "us-ny/AGM/90-A", "--as-of", "20190601")
        self.assertEqual(record["act_status"], "not_yet_in_force")
        self.assertIn(f"[NOT YET IN FORCE on this date: the source marks the words as effective 20200101]\n{us_states.NO_WORDS}", text)
        self.assertNotIn(NY_OATS, text.partition("> [New York note")[0])
        self.put(("2014-09-22", self.words(NY_OATS, star="* ", marks=("Expired March 31, 1979",))))
        self.assertEqual(self.run_law("text", "us-ny/AGM/90-A")[0]["act_status"], "not_in_force")

    def test_a_mark_that_waits_for_an_event_shows_no_words(self) -> None:
        for mark in ("Repealed upon certain conditions (see chapter 618 of 2021 § 4)", "Repealed March 1, 2016", "Effective July 1, 2028 until July 1, 2025", "Effective May 4, 2015 and Repealed September 6, 2017", "Not effective pursuant to a letter"):
            with self.subTest(mark):
                self.put(("2014-09-22", self.words("1. " + NY_OATS, "* 2. " + NY_MORE, marks=(mark,))))
                self.assertIn("a mark in it says", self.refused(EXIT_UPSTREAM, "text", "us-ny/AGM/90-A", "--as-of", "20180101"))
        self.put(("2014-09-22", self.words("1. " + NY_OATS, "* 2. " + NY_MORE, marks=("Repealed March 1, 2016",))))
        self.assertIn(NY_MORE, self.run_law("text", "us-ny/AGM/90-A", "--as-of", "20150101")[1])

    def test_a_repealed_section_is_not_shown_as_law(self) -> None:
        self.put(("2014-09-22", self.words(NY_OATS)), ("2019-07-19", None))
        self.repeals = {"90-A": "2019-07-19"}
        record, text = self.run_law("text", "us-ny/AGM/90-A", "--as-of", "20240101")
        self.assertEqual(record["act_status"], "not_in_force")
        self.assertIn("NOT IN FORCE on this date: gone from the source since 20190719", text)
        self.assertNotIn(NY_OATS, text)
        self.assertIn("That is not the day of the repeal", " ".join(record["gaps"]))
        self.assertIn("but not on", self.refused(EXIT_UPSTREAM, "text", "us-ny/AGM/90-A", "--as-of", "20190701"))
        self.assertIn(NY_OATS, self.run_law("text", "us-ny/AGM/90-A", "--as-of", "20190101")[1])
        self.repeals = {"A7": "2019-07-19"}  # its whole article went
        self.assertEqual(self.run_law("text", "us-ny/AGM/90-A", "--as-of", "20240101")[0]["act_status"], "not_in_force")
        self.repeals = {}
        self.assertIn("does not say since when or why", self.refused(EXIT_UPSTREAM, "text", "us-ny/AGM/90-A", "--as-of", "20240101"))

    def test_a_section_that_came_back(self) -> None:
        self.put(("2014-09-22", self.words(NY_OATS)), ("2019-10-04", None), ("2019-10-18", self.words(NY_OATS)))
        self.repeals = {"90-A": "2019-10-04"}
        self.assertIn("came back on 2019-10-18", self.refused(EXIT_UPSTREAM, "text", "us-ny/AGM/90-A", "--as-of", "20191010"))
        self.assertIn(NY_OATS, self.run_law("text", "us-ny/AGM/90-A", "--as-of", "20191020")[1])

    def test_two_sections_with_one_number(self) -> None:
        self.put(("2014-09-22", self.words(NY_OATS, star="* ", marks=("There are 2 § 90-a's",))))
        self.put(("2016-01-08", self.words("Hay is free.", star="* ", marks=("There are 2 § 90-a's",))), number="90-A*2")
        record, text = self.run_law("text", "us-ny/AGM/90-A", "--as-of", "20200101")
        self.assertIn(NY_OATS, text)
        self.assertIn("### 90-A-no-2 — § 90-A: Oats [text of the act on 20200101]\n§ 90-a. Oats. Hay is free.", text)
        self.assertIn("more than one text with the number 90-A", self.gaps(record))

    def test_the_lines_of_the_database_are_put_together(self) -> None:
        self.assertEqual(us_states_ny.paragraphs(["  § 1. Hay. A horse shall", "eat hay.", "  2. This is re-", "straint of 7-", "108 and of--", "(a) oats."]), ["§ 1. Hay. A horse shall eat hay.", f"2. This is re{UNSURE}straint of 7-108 and of--(a) oats."])

    def test_marks_that_do_not_fit_leave_the_text_open(self) -> None:
        inside = us_states_ny.marked("  * § 9. Hay.\\n  ** 3. Old.\\n  ** NB Effective until May 26, 2027\\n  ** 3. New.\\n  ** NB Effective May 26, 2027\\n  4. End.\\n  * NB Repealed July 1, 2030")
        self.assertEqual(us_states_ny.on(inside, "20260101").lines, ("§ 9. Hay.", "3. Old.", "4. End."))
        self.assertEqual(us_states_ny.on(inside, "20280101").lines, ("§ 9. Hay.", "3. New.", "4. End."))
        for text in ("  * § 9. Hay.\\n  ** 3. Old.\\n  * NB Effective until May 26, 2027\\n  ** 3. New.\\n  ** NB Effective May 26, 2027", "  § 9. Hay.\\n  * NB Repealed July 1, 2030", "  § 9. Hay.\\n  * 3. Oats."):
            with self.subTest(text):
                self.assertTrue(us_states_ny.on(us_states_ny.marked(text), "20260101").doubt)
        long = us_states_ny.marked("  * 1. Hay.\\n  * NB Repealed upon notification that any agency determines in\\nwriting that hay is dear\\n  2. Oats.")
        self.assertEqual(long.blocks[0].notes, ("Repealed upon notification that any agency determines in writing that hay is dear",))
        slip = us_states_ny.marked("  ** 3. Hay.\\n  ** NB There are 2 sb 3's\\n  * 3. Oats.\\n  ** NB There are 2 sb 3's")
        self.assertEqual(us_states_ny.on(slip, "20260101").lines, ("3. Hay.", "3. Oats."))

    def test_the_newest_changes_can_be_missing(self) -> None:
        self.changed()
        record, _ = self.run_law("text", "us-ny/AGM/90-A")
        self.assertIsNone(record["unmerged_changes"])
        self.assertIn("about once a week", self.gaps(record))
        self.assertEqual(self.run_law("text", "us-ny/AGM/90-A", "--as-of", "20260101")[0]["unmerged_changes"], [])

    def test_no_such_section_and_no_such_law(self) -> None:
        self.assertIn("there is no New York Agriculture and Markets Law § 99", self.refused(EXIT_NOT_FOUND, "text", "us-ny/AGM/99"))
        self.refused(EXIT_USAGE, "text", "us-ny/ZZZ/99")

    def test_an_answer_that_is_none_does_not_say_that_there_is_no_section(self) -> None:
        for status, answer in ((404, {"success": False, "errorCode": 11}), (500, {}), (200, {"success": True, "result": {"text": "x"}}), (302, {})):
            with self.subTest(status), mock.patch.object(self, "answer", return_value=(status, answer)):
                self.refused(EXIT_UPSTREAM, "text", "us-ny/AGM/90-A")

    def test_search_names_the_sections(self) -> None:
        hit = {"lawId": "AGM", "locationId": "90-A*2", "title": "Oats", "docType": "SECTION"}
        self.hits = [hit, {**hit, "locationId": "A7", "docType": "ARTICLE"}, {**hit, "lawId": "CMS"}, {**hit, "locationId": "90-A"}]
        self.assertEqual(self.search("agriculture and markets law oats twice"), [{"id": "us-ny/AGM/90-A", "title": "New York Agriculture and Markets Law § 90-A. Oats", "citation_url": "https://www.nysenate.gov/legislation/laws/AGM/90-A"}])
        self.assertTrue(all(a.endswith("/laws/AGM/search") for a in self.asked))
        self.search("tax credit")
        self.assertTrue(self.asked[-1].endswith("/laws/search"))  # a word, and not the code TAX
        self.hits = []
        self.stops(EXIT_NOT_FOUND, self.search, "zebra")

    def test_the_key_goes_with_each_request_and_a_missing_one_is_told(self) -> None:
        self.changed()
        self.compare("2019-08-01")
        self.assertEqual({json.dumps(s) for s in self.sent}, {json.dumps({"key": NY_KEY})})
        self.asked.clear()
        for value in ("", "  ", "k\u00e9y", "a\nb"):
            with mock.patch.dict(os.environ, {us_states_ny.KEY: value}):
                for args in (("text", "us-ny/AGM/90-A"), ("search", "oats")):
                    said = self.refused(EXIT_CREDS, *args)
                    self.assertIn("NYSENATE_API_KEY", said)
                    self.assertTrue(value.strip() or us_states_ny.GET_KEY in said)
        self.assertEqual(self.asked, [])
        with mock.patch.object(self, "answer", return_value=(401, {"success": False, "errorCode": 701})):
            self.assertIn("did not accept the key", self.refused(EXIT_CREDS, "text", "us-ny/AGM/90-A"))


class KeyOfNewYork(NewYorkCase):
    """The same service behind the real `cached_get`: the key is in the address on the wire and nowhere else."""

    def setUp(self) -> None:
        super().setUp()
        self.wire: list[httpx.URL] = []
        self.reply = self.serve
        for patch in (
            mock.patch.object(us_states, "cached_get", _http.cached_get), mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.dir / "cache")}), mock.patch.object(_http, "rate_limit", return_value=True),
            mock.patch.object(_http, "make_client", lambda **k: httpx.Client(transport=httpx.MockTransport(lambda r: self.reply(r)), follow_redirects=k["follow_redirects"])), mock.patch("time.sleep"),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def serve(self, request: httpx.Request) -> httpx.Response:
        self.wire.append(request.url)
        self.sent.append({"key": request.url.params["key"]})
        self.asked.append(str(request.url.copy_with(query=None)))
        status, answer = self.answer(request.url.path.removeprefix("/api/3/laws/").split("/"), dict(request.url.params))
        return httpx.Response(status, json=answer)

    def forms(self) -> set[str]:
        return {NY_KEY, quote(NY_KEY, safe=""), quote(NY_KEY), "s3cret-Value", "s3cret"}

    def nowhere(self, *said: str) -> None:
        held = [str(p) + p.read_text(encoding="utf-8", errors="replace") for p in self.dir.rglob("*") if p.is_file()]
        for form in self.forms():
            for text in (*said, *held):
                self.assertNotIn(form, text)

    def test_the_key_is_in_no_file_record_or_log(self) -> None:
        self.changed()
        with self.assertLogs(level=logging.DEBUG) as log:
            record, text = self.compare("2019-08-01", "2021-03-01")
        self.assertTrue(self.wire and all(u.params["key"] == NY_KEY for u in self.wire))
        self.assertTrue(any("HTTP Request: GET https://legislation.nysenate.gov" in line for line in log.output))
        self.assertTrue(list((self.dir / "cache").rglob("*.entry")))
        self.nowhere(json.dumps(record), text, self.said, *log.output)
        self.assertEqual(record["source_url"], "https://legislation.nysenate.gov/api/3/laws/AGM/90-A?date=2026-12-25")
        asked = len(self.wire)
        with mock.patch.dict(os.environ, {us_states_ny.KEY: "another"}):  # the name of a cache file does not depend on it
            self.compare("2019-08-01", "2021-03-01")
        self.assertEqual(len(self.wire), asked)

    def test_no_error_or_redirect_carries_the_key(self) -> None:
        def broken(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(f"no way to {request.url}", request=request)

        for reply in (
            broken, lambda r: httpx.Response(302, headers={"location": f"https://elsewhere.example/?{r.url.query.decode()}"}), lambda r: httpx.Response(302, headers={"location": "https://elsewhere.example/"}),
            lambda r: httpx.Response(200, text=f"<html>{r.url}"), lambda r: httpx.Response(200, json={"success": True, "result": {"text": NY_KEY}}), lambda r: httpx.Response(200, text="no"), lambda r: httpx.Response(500, text=str(r.url)), lambda r: httpx.Response(429),
        ):
            hosts: list[str] = []
            self.reply = lambda r, reply=reply: (hosts.append(r.url.host), reply(r))[1]
            with self.assertNoLogs(level=logging.WARNING):
                said = self.refused(EXIT_UPSTREAM, "text", "us-ny/AGM/90-A")
            self.assertEqual(set(hosts), {"legislation.nysenate.gov"})
            self.nowhere(said)

    def test_a_proxy_gets_the_key_inside_the_encrypted_request_only(self) -> None:
        with mock.patch.dict(os.environ, {"HTTPS_PROXY": "http://127.0.0.1:9"}):
            client = _http._carry(_http._DEFAULT_MAKE_CLIENT(), {"key": NY_KEY})
        used = client._transport_for_url(httpx.URL("https://legislation.nysenate.gov/api/3/laws"))
        self.assertIsInstance(used, _http._WithSecret)
        self.assertIsNot(used, client._transport)
        seen: list[httpx.Request] = []
        with mock.patch.object(used._inner, "handle_request", lambda r: (seen.append(r), httpx.Response(200))[1]):
            answer = client.get("https://legislation.nysenate.gov/api/3/laws?limit=1")
        self.assertEqual((dict(seen[0].url.params), str(answer.url)), ({"limit": "1", "key": NY_KEY}, "https://legislation.nysenate.gov/api/3/laws?limit=1"))

    def test_a_key_is_never_sent_without_encryption(self) -> None:
        with self.assertRaises(ValueError):
            _http.cached_get("http://legislation.nysenate.gov/api/3/laws", secret={"key": NY_KEY})


class Rules(unittest.TestCase):
    def test_the_sections_of_an_act(self) -> None:
        text = "Be it enacted:\nSection 1. Section 5.01, Code, is amended to read:\n5.01 Horses.-- This applies.\nSection 2. This act applies to a horse\nbought before May 1, 2020.\nSection 3. This act shall take effect July 1, 2020.\nApproved by the Governor June 2, 2020.\nThis applies to nothing."
        self.assertEqual(us_states.rules_of(text, "5.01"), ([("2", "This act applies to a horse bought before May 1, 2020."), ("3", "This act shall take effect July 1, 2020.")], []))

    def test_a_number_with_a_dash_is_one_number(self) -> None:
        text = "Section 1. That § 5-7 is amended.\nSection 2. That § 5–7 applies to a horse.\nSection 3. That § 5-8 applies to a cow."
        self.assertEqual(us_states.rules_of(text, "5-7"), ([("2", "That § 5–7 applies to a horse.")], ["3"]))

    def test_every_state_has_a_reader(self) -> None:
        for state in us_states.STATES.values():
            self.assertTrue(re.fullmatch(state.section, state.article), state.code)
            self.assertTrue(issubclass(us_states._reader(state), us_states.Reader))


# ---------------- Iowa ----------------


IOWA = "https://www.legis.iowa.gov"
CODE = f"{IOWA}/docs/code"
IOWA_OATS = "A stable shall give a horse oats once a day."
MORE_IOWA_OATS = "A stable shall give a horse oats twice a day."


class Iowa(StateCase):
    state = "us-ia"
    act = "us-ia/70A"
    article = "70A.4"
    acts_of = "91 Acts, ch 3, §1"

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch("fazan._law.pdftotext", lambda source, *options, body: (body.decode(), ""))
        patch.start()
        self.addCleanup(patch.stop)
        self.out(2027)

    def out(self, year: int) -> None:
        self.site[f"{IOWA}/law/iowaCode"] = f'<a href="/law/iowaCode/chapters?title=I&year={year}">I</a>'.encode()

    def edition(self, words: str, *years: int, history: str = acts_of, notes: str = "", number: str = "70A.4", named: str = "") -> None:
        for year in years:
            stamp = f"Fri Dec 22 20:41:07 {year - 1}            Iowa Code {named or year}, Section {number} (18, 2)"
            body = f"1                       STABLES, §{number}\n\n\n  {number} Oats for\nhorses.\n  1. {words[:20]}\n{words[20:]}\n  2. Oats are dry.\n  [C71, §{number}]\n  {history}\n    Referred to in §70A.9\n{notes}\n\n{stamp}\n"
            self.site[f"{CODE}/{year}/{number}.pdf"] = body.encode()

    def acted(self, *sections: str, approved: str = "May 26, 2023", chapter: str = "0092", session: str = "90.1") -> None:
        text = "\n".join(s if s.startswith("DIVISION") else f"  {s}" for s in sections)
        self.site[f"{IOWA}/docs/publications/iactc/{session}/CH{chapter}.pdf"] = f"      CHAPTER {chapter.lstrip('0')}\n         STABLES\nBe It Enacted by the General Assembly of the State of Iowa:\n\n{text}\n\nMon Dec 18 11:16:32 2023, v B12|A7     1/2\n\nApproved {approved}\n".encode()

    def changed(self, *more: str, **how: str) -> None:
        self.edition(IOWA_OATS, 2023)
        self.edition(MORE_IOWA_OATS, 2024, 2026, 2027, history=f"{self.acts_of}; 2023 Acts, ch 92, §2")
        self.acted("Section 1. Section 71.3, Code 2023, is amended to read as follows:\n  71.3 Straw.", f"Sec. 2. Section 70A.4, subsection 1, Code 2023, is amended to read as follows:\n  1. {MORE_IOWA_OATS}", *more, **how)

    def test_an_edition_proves_its_first_day_only(self) -> None:
        """The false pass of this source: the edition named 2023 still has the old words, and the act started on 1 July."""
        self.changed()
        record, text = self.compare("2023-06-30", "2023-09-01")
        self.assertEqual((record["decision"], record["id"], record["article"]), ("choose", "us-ia/70A", "§ 70A.4"))
        self.assertIn(f"## In force on 20230630 (day1)\n\n### 70A.4 — § 70A.4: Oats for horses [text of the act since 20230101]\n1. {IOWA_OATS}\n2. Oats are dry.\n\n> [Iowa note, not law] [C71", text)
        self.assertIn(f"## In force on 20230901 (day2)\n\n### 70A.4 — § 70A.4: Oats for horses [in force since 20230701]\n1. {MORE_IOWA_OATS}", text)
        self.assertIn("taken to start on 2023-07-01 by Iowa Code § 3.7", self.gaps(record))
        rest, days = self.told(record), ("2023-06-30", "2023-09-01")
        self.assertEqual(self.check(f'"{MORE_IOWA_OATS}" [§ 70A.4]({self.file(record)}#day2). {rest}', "2023-06-30", "2023-09-01").partition(" ")[0], "passed", self.check(f'"{MORE_IOWA_OATS}" [§ 70A.4]({self.file(record)}#day2). {rest}', *days))
        self.assertTrue(self.check(f'"{IOWA_OATS}" [§ 70A.4]({self.file(record)}#day2). {rest}', *days).startswith("blocked"))
        self.assertTrue(self.check(f'"{IOWA_OATS.replace("once", "twice")}" [§ 70A.4]({self.file(record)}#day1). {rest}', *days).startswith("blocked"))

    def test_an_act_that_cannot_be_read_leaves_the_day_open(self) -> None:
        self.changed()
        del self.site[f"{IOWA}/docs/publications/iactc/90.1/CH0092.pdf"]
        record, text = self.compare("2023-09-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertNotIn("once a day", text)
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ia/70A.4", "--as-of", "20230901")
        with mock.patch("fazan._law.pdftotext", lambda source, *options, body: ("", "damaged") if body.startswith(b"%PDF") else (body.decode(), "")):
            self.site[f"{IOWA}/docs/publications/iactc/90.1/CH0092.pdf"] = b"%PDF-1.4 damaged"
            self.assertEqual(self.compare("2023-09-01")[0]["decision"], "incomplete")
            self.site[f"{IOWA}/docs/publications/iactc/90.1/CH0092.pdf"] = b"<html>Service unavailable</html>"
            self.stops(EXIT_UPSTREAM, self.compare, "2023-09-01")

    def test_the_day_that_an_act_names(self) -> None:
        since = lambda day: self.run_law("text", "us-ia/70A.4", "--as-of", day)[1]  # noqa: E731
        self.changed("Sec. 3. EFFECTIVE UPON ENACTMENT. This Act, being deemed of immediate importance, takes effect upon enactment.")
        self.assertIn("in force since 20230526", since("20230601"))
        self.changed("Sec. 3. EFFECTIVE DATE. This Act takes effect October 1, 2023.")
        self.assertIn(IOWA_OATS, since("20230901"))
        self.assertIn("in force since 20231001", since("20231001"))
        self.changed("Sec. 3. EFFECTIVE DATE. The section of this Act amending section 70A.4 takes effect when a federal law ends.")
        self.stops(EXIT_UPSTREAM, since, "20230901")
        self.changed(approved="July 9, 2023")  # Iowa Code § 3.7 counts 45 days for such an act
        self.stops(EXIT_UPSTREAM, since, "20230901")

    def test_a_day_of_another_division_is_not_the_day_of_the_section(self) -> None:
        self.changed("DIVISION II", "Sec. 3. Section 90.1, Code 2023, is amended to read as follows:", "Sec. 4. EFFECTIVE DATE. This division of this Act takes effect January 1, 2024.", "Sec. 5. APPLICABILITY. This division of this Act applies to straw.")
        record, text = self.compare("2023-09-01")
        self.assertIn("in force since 20230701", text)
        self.assertNotIn("applies to straw", text)
        self.changed("Sec. 3. APPLICABILITY. This Act applies to horses bought on or after July 1, 2023.", "Sec. 4. NEW SECTION. 70A.9 Hay. Section 70A.4 applies to hay.")
        _, text = self.compare("2023-09-01")
        self.assertIn("applies to horses bought", text.partition(RULES)[2])
        self.assertNotIn("applies to hay", text)

    def test_words_that_the_code_editor_numbered_anew(self) -> None:
        self.changed()
        self.acted("Sec. 2. CODE EDITOR DIRECTIVES.\n  1. The Code editor is directed to number paragraphs within sections 70.1; 70A.4, subsection 1, Code 2023.")
        self.assertIn("in force since 20230701", self.run_law("text", "us-ia/70A.4", "--as-of", "20230801")[1])
        self.edition(MORE_IOWA_OATS, 2024)  # no act in the history
        self.assertIn("names no act", self.gaps(self.compare("2023-08-01")[0]))

    def test_a_later_amendment_stands_in_a_note(self) -> None:
        self.edition(IOWA_OATS, 2026, 2027, notes="    For future amendment to subsection 1, effective July 1, 2028, see 2026 Acts, ch 7, §1")
        self.assertIn("effective July 1, 2028", self.gaps(self.compare("2026-05-01")[0]))

    def test_new_repealed_and_never_there(self) -> None:
        self.edition(MORE_IOWA_OATS, 2024, history="2023 Acts, ch 92, §2")
        self.acted(f"Sec. 2. NEW SECTION. 70A.4 Oats for horses. {MORE_IOWA_OATS}")
        gone = "1    STABLES, §70A.4\n\n  70A.4 Repeal. Repealed by 2024 Acts, ch 5, §1.\n\nFri Dec 22 20:41:07 2026   Iowa Code {}, Section 70A.4 (1, 0)\n"
        for year in (2025, 2026, 2027):
            self.site[f"{CODE}/{year}/70A.4.pdf"] = gone.format(year).encode()
        self.acted("Section 1. Section 70A.4, Code 2024, is repealed.", approved="April 2, 2024", chapter="0005", session="90.2")
        record, text = self.compare("2023-05-01", "2023-09-01", "2024-08-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "day3": "not_in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: the edition says 'Repealed by 2024 Acts, ch 5, §1'", text)
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-ia/70A.5")

    def test_a_section_that_drops_out_between_two_editions(self) -> None:
        self.edition(IOWA_OATS, 2022, 2023)
        record, _ = self.compare("2022-05-01", "2023-05-01", "2024-05-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "unknown", "day3": "not_in_force", "today": "not_in_force"})

    def test_before_the_first_edition_and_after_the_last(self) -> None:
        self.out(2026)
        self.edition(IOWA_OATS, 2026)
        record, _ = self.compare("2010-05-01", "2026-05-01")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"], record["act_status"]["today"]), ("unknown", "unknown", "in_force"))
        self.assertIn("the newest edition gives the law of 2026-01-01", self.gaps(record))
        self.assertIsNone(self.run_law("text", "us-ia/70A.4")[0]["unmerged_changes"])
        self.assertEqual(self.run_law("text", "us-ia/70A.4", "--as-of", "20260101")[0]["unmerged_changes"], [])

    def test_the_wrong_edition_or_a_broken_file(self) -> None:
        self.edition(IOWA_OATS, 2026, 2027)
        self.edition(IOWA_OATS, 2026, named="2025")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ia/70A.4")
        self.site[f"{CODE}/2026/70A.4.pdf"] = b"<html>Please wait</html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ia/70A.4")
        self.edition(IOWA_OATS, 2012, named="2011 + Supplement")
        self.edition(IOWA_OATS, 2013)
        self.assertIn(IOWA_OATS, self.run_law("text", "us-ia/70A.4", "--as-of", "20120501")[1])
        self.site.clear()
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ia/70A.4")

    def test_search(self) -> None:
        asked = f"{IOWA}/publications/search?facet.pivot=l1,l2&fq=-status:Reserved&fq=current:%22true%22&tab=true&tc=true&fq=l1:%22law:1code%7CCode+of+Iowa%22&q="
        hit = '<div class="result-document" data-name="70A.4"><div class="result-title codeLink"><a>Section 70A.4</a>&nbsp;&nbsp;Oats for horses. <div class="publication">2027 Code of Iowa</div></div></div>'
        self.site[f"{asked}oats"] = f'<html><div id="searchResultsPane">{hit}</div></html>'.encode()
        for words in ("oats", "zebra"):  # the rules of the agencies are searched too
            self.site[f"{IOWA}/publications/search?fq=-status:Reserved&fq=current:%22true%22&tab=true&tc=true&fq=l1:%22law:ac%7CIowa+Administrative+Code%22&q={words}"] = b'<div id="searchResultsPane"><p>0 results</p></div>'
        self.assertEqual(self.search("oats"), [{"id": "us-ia/70A.4", "title": "Iowa Code § 70A.4: Oats for horses", "citation_url": f"{CODE}/70A.4.pdf"}])
        self.site[f"{asked}zebra"] = b'<html><div id="searchResultsPane"><p>0 results</p></div></html>'
        self.stops(EXIT_NOT_FOUND, self.search, "zebra")
        self.stops(EXIT_UPSTREAM, self.search, "hay")

# ---------------- Indiana ----------------


IGA = "https://iga.in.gov"
NO_FILE = b'<!doctype html><html><head><title>Indiana General Assembly</title></head><body><div id="root"></div></body></html>'
MILL = "A mill shall close at noon."
LATE_MILL = "A mill shall close at sunset."


class Indiana(StateCase):
    state = "us-in"
    act = "us-in/22"
    article = "22-9.5-2-4"
    first = "As added by P.L.3-2001, SEC.7."

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch("fazan._law.pdftotext", lambda source, *options, body: (body.decode().removeprefix("%PDF"), ""))
        patch.start()
        self.addCleanup(patch.stop)
        real = self.get
        # The site answers 200 for a file that it does not have.
        empty = mock.patch.object(us_states, "cached_get", lambda url, **how: (200, *real(url, **how)[1:]) if url in self.site else (200, NO_FILE, {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, url))
        empty.start()
        self.addCleanup(empty.stop)
        for year in range(2017, 2027):
            self.contents(year)

    def contents(self, year: int, *sections: str) -> None:
        rows = [{"type": "title", "number": "22", "version": None, "name": "TITLE 22. LABOR"}, {"type": "chapter", "number": "22-9.5-2", "version": "", "name": "Chapter 2. Mills"}, *({"type": "section", "number": s, "version": "", "name": "Hours of mills", "year": str(year)} for s in sections)]
        self.site[f"{IGA}/ic/{year}/Title_22.json"] = json.dumps(rows).encode()

    def text(self, words: str, history: str = first, note: str = "", title: str = "Hours of mills", number: str = "22-9.5-2-4") -> str:
        told = f"   Note: {note}\n" if note else ""
        body = f"   Sec. 4. (a) {words[:7]}\n{words[7:]}\n     (b) A mill has:\n        (1) a wheel; and\n        (2) two\n        (2) stones.\n" if words else ""
        return f"IC {number}          {title}\n{told}{body}{history}\n\n"

    def edition(self, *texts: str, years: tuple[int, ...], chapter: str = "Chapter 2. Mills") -> None:
        for year in years:
            head = f"IC 22-9.5-2          {chapter}\n\n     22-9.5-2-1       Short title\n     22-9.5-2-4       Hours of mills\n\n"
            other = "IC 22-9.5-2-1          Short title\n   Sec. 1. This is the mill law.\nAs added by P.L.3-2001, SEC.7.\n\nIndiana Code {y}\n"
            self.site[f"{IGA}/ic/{year}/Title_22/Article_9.5/Chapter_2.pdf"] = ("%PDF" + head + (other if texts else "") + "".join(texts) + f"\nIndiana Code {year}\n").replace("{y}", str(year)).encode()

    def changed(self) -> None:
        self.edition(self.text(MILL), years=(2017, 2018, 2019))
        self.edition(self.text(LATE_MILL, "As added by P.L.3-2001, SEC.7. Amended by P.L.40-2020,\nSEC.2."), years=(2020, 2021, 2025, 2026))

    def test_an_edition_stands_for_the_first_of_july(self) -> None:
        self.changed()
        record, text = self.compare("2019-12-31", "2020-07-01")
        self.assertEqual((record["decision"], record["id"], record["article"]), ("choose", "us-in/22", "§ 22-9.5-2-4"))
        self.assertIn(f"### 22-9.5-2-4 — § 22-9.5-2-4: Hours of mills [text of the act since 20190701]\n(a) {MILL}\n(b) A mill has:\n(1) a wheel; and\n(2) two (2) stones.\n\n> [Indiana note, not law] As added by", text)
        self.assertIn(f"[text of the act since 20200701]\n(a) {LATE_MILL}", text)
        self.assertIn("could not be read here: P.L.40-2020", self.gaps(record))
        rest, days = self.told(record), ("2019-12-31", "2020-07-01")
        self.assertEqual(self.check(f'"{MILL}" [§ 22-9.5-2-4]({self.file(record)}#day1). {rest}', *days).partition(" ")[0], "passed")
        self.assertTrue(self.check(f'"{MILL}" [§ 22-9.5-2-4]({self.file(record)}#day2). {rest}', *days).startswith("blocked"))
        self.assertTrue(self.check(f'"{MILL.replace("noon", "dawn")}" [§ 22-9.5-2-4]({self.file(record)}#day1). {rest}', *days).startswith("blocked"))

    def test_the_spring_before_a_change_is_not_proven(self) -> None:
        self.changed()
        record, text = self.compare("2020-03-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertNotIn(MILL, text)
        self.assertIn("P.L.40-2020: it starts on 1 July 2020 unless it names another day", self.gaps(record))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-in/22-9.5-2-4", "--as-of", "20200301")

    def test_an_act_of_a_special_session_after_the_edition(self) -> None:
        self.edition(self.text(MILL), years=(2021, 2022))
        self.edition(self.text(LATE_MILL, self.first + " Amended by P.L.170-2022(ss), SEC.2."), years=(2023, 2026))
        self.assertEqual(self.compare("2022-09-01")[0]["decision"], "incomplete")

    def test_two_texts_with_their_days(self) -> None:
        old = self.text(MILL, note="This version of section effective until 1-1-2022. See also following version of this\nsection, effective 1-1-2022.")
        new = self.text(LATE_MILL, self.first + " Amended by P.L.9-2021, SEC.1.", note="This version of section effective 1-1-2022. See also preceding version of this section,\neffective until 1-1-2022.")
        self.edition(old, new, years=(2021,))
        self.edition(self.text(LATE_MILL, self.first + " Amended by P.L.9-2021, SEC.1."), years=(2022, 2026))
        record, text = self.compare("2021-12-31", "2022-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"], record["act_status"]["day2"]), ("choose", "in_force", "in_force"))
        self.assertIn(f"## In force on 20211231 (day1)\n\n### 22-9.5-2-4 — § 22-9.5-2-4: Hours of mills [text of the act since 20210701]\n(a) {MILL}", text)
        self.assertIn(f"[in force since 20220101]\n(a) {LATE_MILL}", text)
        self.assertNotIn("more than one text", self.gaps(record))

    def test_the_edition_gives_a_day_in_spring_itself(self) -> None:
        self.edition(self.text(MILL), years=(2022,))
        note = "This version of section effective {}. See also another version of this section."
        self.edition(self.text(MILL, note=note.format("until 5-4-2023")), self.text(LATE_MILL, self.first + " Amended by P.L.9-2023, SEC.1.", note=note.format("5-4-2023")), years=(2023, 2024, 2026))
        self.assertIn(MILL, self.run_law("text", "us-in/22-9.5-2-4", "--as-of", "20230503")[1])
        self.assertIn(f"[in force since 20230504]\n(a) {LATE_MILL}", self.run_law("text", "us-in/22-9.5-2-4", "--as-of", "20230504")[1])

    def test_two_acts_that_each_changed_the_section(self) -> None:
        note = "This version of section amended by P.L.{}-2026, SEC.2. See also another version of this section."
        self.edition(self.text(MILL, note=note.format(4)), self.text(LATE_MILL, note=note.format(5)), years=(2026,))
        record, text = self.run_law("text", "us-in/22-9.5-2-4")
        self.assertIn("more than one text with the number 22-9.5-2-4", " ".join(record["gaps"]))
        self.assertIn(MILL, text)
        self.assertIn("### 22-9.5-2-4-no-2 — ", text)

    def test_repealed_later_and_repealed_with_its_chapter(self) -> None:
        repeal = self.text("", self.first + " Repealed by P.L.9-2026, SEC.3.", note="This repeal of section effective 7-1-2027. See also preceding version of this section,\neffective until 7-1-2027.", title="Repealed")
        self.edition(self.text(MILL, note="This version of section effective until 7-1-2027. See also following repeal of this section, effective 7-1-2027."), repeal, years=(2026,))
        self.assertEqual(self.run_law("text", "us-in/22-9.5-2-4")[0]["act_status"], "in_force")
        self.edition(repeal.replace("effective 7-1-2027.", "effective 7-1-2024."), years=(2026,))
        self.assertEqual(self.run_law("text", "us-in/22-9.5-2-4")[0]["act_status"], "not_in_force")
        self.edition(years=(2026,), chapter="Chapter 2. Expired\nAs added by P.L.3-2001, SEC.7. Expired 6-30-2021 by P.L.3-2001, SEC.7.")
        self.site[f"{IGA}/ic/2026/Title_22/Article_9.5/Chapter_2.pdf"] = b"%PDFIC 22-9.5-2          Chapter 2. Expired\nAs added by P.L.3-2001, SEC.7. Expired 6-30-2021 by P.L.3-2001, SEC.7.\n\nIndiana Code 2026\n"
        record, text = self.run_law("text", "us-in/22-9.5-2-4")
        self.assertEqual(record["act_status"], "not_in_force")
        self.assertIn("of its whole chapter 'Expired'", text)

    def test_a_missing_file_is_told_from_a_failure(self) -> None:
        self.edition(self.text(MILL), years=(2026,))
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-in/22-9.5-2-5")
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-in/22-9.5-3-1")
        self.contents(2026, "22-9.5-3-1")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-in/22-9.5-3-1")  # its contents have the section
        self.edition(self.text(MILL, note="This version of section effective when a federal law ends."), years=(2026,))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-in/22-9.5-2-4")
        self.site[f"{IGA}/ic/2026/Title_22/Article_9.5/Chapter_2.pdf"] = b"<html>Service unavailable</html>"
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-in/22-9.5-2-4")
        self.site.clear()
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-in/22-9.5-2-4")

    def test_the_newest_edition_and_the_days_after_it(self) -> None:
        self.edition(self.text(MILL), years=(2025,))
        del self.site[f"{IGA}/ic/2026/Title_22.json"]
        record, _ = self.compare("2025-08-01", "2026-05-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "unknown", "today": "in_force"})
        self.assertIn("the newest edition gives the law of 2025-07-01", self.gaps(record))
        self.assertIsNone(self.run_law("text", "us-in/22-9.5-2-4")[0]["unmerged_changes"])

    def test_search_needs_a_title(self) -> None:
        self.contents(2026, "22-9.5-2-4")
        found = [{"id": "us-in/22-9.5-2-4", "title": "Indiana Code § 22-9.5-2-4: Hours of mills (Chapter 2. Mills)", "citation_url": f"{IGA}/laws/2026/ic/titles/22#22-9.5-2-4"}]
        self.assertEqual(self.search("labor mills"), found)
        self.assertEqual(self.search("22 hours"), found)
        self.stops(EXIT_NOT_FOUND, self.search, "labor zebra")
        self.stops(EXIT_USAGE, self.search, "mills")
        self.stops(EXIT_UPSTREAM, self.search, "elections mills")

# ---------------- Connecticut ----------------


CGA = "https://www.cga.ct.gov"
FIND = "https://search.cga.state.ct.us/r/statute/dtsearch.asp"
BARN = "A barn shall have one door."
MORE_BARN = "A barn shall have two doors."


class Connecticut(StateCase):
    state = "us-ct"
    act = "us-ct/22a"
    article = "22a-15b"
    first = "(P.A. 05-3, S. 1.)"
    amended = "(P.A. 05-3, S. 1; P.A. 21-9, S. 2.)"

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch("fazan._law.pdftotext", lambda source, *options, body: (body.decode().removeprefix("%PDF"), ""))
        patch.start()
        self.addCleanup(patch.stop)
        for year in range(2019, 2027):
            self.out(year)
        self.indexed("22a-15b")

    def folder(self, year: int) -> str:
        return f"{CGA}/{year}/{'pub' if year % 2 else 'sup'}"

    def out(self, year: int, *sections: str) -> None:
        """An edition: a revision lists the span of each chapter, a supplement only its own sections."""
        self.site[f"{self.folder(year)}/titles.htm"] = f"<html><body>Revised to January 1, {year}<a href='title_22a.htm'>Title 22a</a></body></html>".encode()
        listed = "Secs. 22a-1 to 22a-27<i>l</i>" if year % 2 else f"Secs. {', '.join(sections)} & 22a-1"
        self.site[f"{self.folder(year)}/title_22a.htm"] = f'<html><table><tr><td><a class="toc_ch_link" href="chap_439.htm">Chapter 439</a> <span>{listed}</span></td><td><a class="toc_ch_link" href="chap_439.htm">Barns</a></td></tr></table></html>'.encode()

    def edition(self, words: str, *years: int, source: str = first, history: str = "", more: str = "", head: str = "Sec. 22a-15b. Doors of barns.", at: str = "sec_22a-15b") -> None:
        for year in years:
            self.out(year, "22a-15b")
            told = f'<p class="history-first">History: {history}</p>' if history else ""
            body = f'<p><span class="catchln" id="{at}">{head}</span> {words}</p><p>(b) Doors are of wood.</p><p class="source-first">{source}</p>{told}{more}<p class="annotation-first">Cited. 1 C. 1.</p><table class="nav_tbl"><tr><td>(Return)</td></tr></table>'
            self.site[f"{self.folder(year)}/chap_439.htm"] = f'<html><body><p><span class="toc_catchln"><a>Sec. 22a-15b. Doors.</a></span></p><p><span class="catchln" id="sec_22a-1">Sec. 22a-1. Name.</span> This is the barn law.</p><p class="source-first">(P.A. 05-3, S. 9.)</p>{body}</body></html>'.encode()

    def indexed(self, number: str, *acts: str, year: int = 2027) -> None:
        """What the search of the legislature says of the source of a section."""
        for request, there in (("", True), ("P.A.%2026", bool(acts))):
            row = "<tr>" + "".join(f"<td>{c}</td>" for c in ("", "1", year, "SURL", number, "22A.DOC", "Source of section text", "2")) + "</tr>"
            other = row.replace(f"<td>{number}</td>", f"<td>{number}a</td>")  # it finds longer numbers too
            self.site[f"{FIND}?posted=posted&name=&requestopt=phrase&sort=name&sortorder=ascend&db=SURL&number={number}&request={request}"] = f"<html><h4>Showing 1 to 2 of 2 document(s) retrieved</h4><table>{other}{row if there else ''}</table></html>".encode()

    def acted(self, *sections: str, number: str = "9", year: str = "2021") -> None:
        page = f"{CGA}/asp/cgabillstatus/cgabillstatus.asp?selBillType=Public+Act&which_year={year}&bill_num={number}"
        file = f"{year}PA-{number:0>5}-R00HB-05004-PA"
        self.site[page] = f'<html><form action="cgabillstatus.asp"></form><a href="https://search.cga.state.ct.us/dl{year}/pa/doc/{file}.docx">Act</a></html>'.encode()
        text = "\n".join(f"  {'Section 1.' if n == 1 else f'Sec. {n}.'} {s}" for n, s in enumerate(sections, 1))
        self.site[f"{CGA}/{year}/ACT/pa/pdf/{file}.pdf"] = f"%PDF   House Bill No. 5004\n   Public Act No. {year[2:]}-{number}\nBe it enacted:\n{text}\n".encode()

    def changed(self, history: str = "", clause: str = "(Effective\nOctober 1, 2021)", *more: str) -> None:
        self.edition(BARN, 2019, 2021)
        self.edition(MORE_BARN, 2022, 2023, 2025, source=self.amended, history=history)
        self.acted("Section 22a-1 of the general statutes is repealed (Effective July 1, 2021).", f"Section 22a-15b of the general statutes is repealed and the following is substituted in lieu thereof {clause}:\n (a) {MORE_BARN}", *more)

    def test_the_act_tells_the_day_between_two_editions(self) -> None:
        self.changed("", "(Effective\nOctober 1, 2021, and applicable to barns built on or after said date)")
        record, text = self.compare("2021-09-30", "2021-10-01")
        self.assertEqual((record["decision"], record["id"], record["article"], record["rules_found"]), ("choose", "us-ct/22a", "§ 22a-15b", 1))
        self.assertIn(f"## In force on 20210930 (day1)\n\n### 22a-15b — § 22a-15b: Doors of barns [text of the act since 20210101]\n{BARN}\n(b) Doors are of wood.\n\n> [Connecticut note, not law] (P.A. 05-3", text)
        self.assertIn(f"## In force on 20211001 (day2)\n\n### 22a-15b — § 22a-15b: Doors of barns [in force since 20211001]\n{MORE_BARN}", text)
        self.assertIn("(Effective October 1, 2021, and applicable to barns built on or after said date)", text.partition(RULES)[2])
        self.assertNotIn("Cited", text)
        self.assertIn("names no act of 2026 for § 22a-15b", self.gaps(record))
        rule = f' "applicable to barns built on or after said date" [rule]({self.file(record)}#rule) '
        rest, days = rule + self.told(record), ("2021-09-30", "2021-10-01")
        self.assertEqual(self.check(f'"{BARN}" [§ 22a-15b]({self.file(record)}#day1). {rest}', *days), "passed ")
        self.assertTrue(self.check(f'"{BARN}" [§ 22a-15b]({self.file(record)}#day2). {rest}', *days).startswith("blocked"))
        self.assertTrue(self.check(f'"{BARN.replace("one", "ten")}" [§ 22a-15b]({self.file(record)}#day1). {rest}', *days).startswith("blocked"))

    def test_the_history_gives_a_day(self) -> None:
        self.changed("P.A. 07-1 made a change, effective June 1, 2007; P.A. 21-9 required two doors, effective July 1, 2021.")
        self.assertIn("in force since 20210701", self.run_law("text", "us-ct/22a-15b", "--as-of", "20210801")[1])
        self.assertFalse([a for a in self.asked if "/ACT/" in a])

    def test_no_day_leaves_the_words_open(self) -> None:
        self.changed("", "(Effective from passage)")
        record, text = self.compare("2021-11-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("(Effective from passage)", self.gaps(record))
        self.assertNotIn("one door", text)
        self.site = {k: v for k, v in self.site.items() if "/ACT/" not in k}
        self.assertEqual(self.compare("2021-11-01")[0]["decision"], "incomplete")
        self.changed("P.A. 21-9 changed Subsec. (a), effective July 1, 2021, and Subsec. (b), effective October 1, 2021.")
        self.assertEqual(self.compare("2021-11-01")[0]["decision"], "incomplete")

    later = '<p><b>*Note:</b> On and after January 1, 2022, this section, as amended by section 2 of public act 21-9, is to read as follows:</p><p>“<b>Sec. 22a-15b. Doors of barns.</b> ' + MORE_BARN + '</p><p>(b) Doors are of wood.”</p><p class="source-first">(P.A. 05-3, S. 1; P.A. 21-9, S. 2.)</p>'

    def test_a_text_that_starts_later_stands_behind_the_other(self) -> None:
        self.edition(BARN, 2021, more=self.later)
        self.edition(MORE_BARN, 2022, 2023, 2025, source=self.amended)
        record, text = self.compare("2021-12-31", "2022-01-01")
        self.assertIn(f"[text of the act since 20210101]\n{BARN}\n(b) Doors are of wood.\n", text.partition("20220101 (day2)")[0])
        self.assertNotIn("two doors", text.partition("## In force on 20220101")[0])
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "in_force", "today": "in_force"})
        self.edition(BARN, 2025, more=self.later.replace("January 1, 2022", "January 1, 2027"))
        self.edition(BARN, 2026, more=self.later.replace("January 1, 2022", "January 1, 2027"))
        self.assertNotIn("two doors", self.run_law("text", "us-ct/22a-15b")[1].partition("[Connecticut note")[0])

    def test_a_later_text_that_was_changed_before_it_started(self) -> None:
        """Another act came between: its own day says nothing about the day of the text that it touched."""
        self.edition(BARN, 2021, more=self.later)
        self.edition(MORE_BARN.replace("two", "three"), 2022, 2023, 2025, source="(P.A. 05-3, S. 1; P.A. 21-9, S. 2; June Sp. Sess. P.A. 21-2, S. 7.)", history="June Sp. Sess. P.A. 21-2 required three doors, effective June 23, 2021.")
        record, text = self.compare("2021-05-01", "2021-12-31", "2022-01-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "unknown", "day3": "in_force", "today": "in_force"})
        self.assertIn("a text that the edition of 2021 has from 2022-01-01", self.gaps(record))

    def test_a_note_in_another_form_stops_the_run(self) -> None:
        self.edition(BARN, 2025, more="<p><b>*Note:</b> On and after a day that the commissioner sets, one door is enough.</p>")
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ct/22a-15b")

    def test_what_a_supplement_does_not_list_is_unchanged(self) -> None:
        self.edition(BARN, 2019, 2021, 2023, 2025)
        record, _ = self.compare("2020-05-01", "2022-05-01")
        self.assertEqual((record["decision"], set(record["act_status"].values())), ("same", {"in_force"}))
        self.out(2026, "22a-15b")
        self.site[f"{self.folder(2026)}/chap_439.htm"] = b'<html><p><span class="catchln" id="sec_22a-1">Sec. 22a-1.</span> Name.</p></html>'
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ct/22a-15b")  # listed, but not there

    def test_an_act_of_this_year_is_seen_before_its_words(self) -> None:
        self.edition(BARN, 2025)
        self.indexed("22a-15b", "P.A. 26-3")
        record, text = self.compare("2025-05-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "unknown"})
        self.assertIn("an act of 2026 changed the section", self.gaps(record))
        self.assertNotIn("names no act", self.gaps(record))
        self.assertEqual(self.run_law("text", "us-ct/22a-15b", "--as-of", "20260101")[0]["unmerged_changes"], [])
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ct/22a-15b")
        self.indexed("22a-15b", year=2026)  # an index of the edition that is out says nothing about this year
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ct/22a-15b")
        self.indexed("22a-15b")
        self.assertIsNone(self.run_law("text", "us-ct/22a-15b")[0]["unmerged_changes"])
        self.site = {k: v for k, v in self.site.items() if not k.startswith(FIND)}
        self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ct/22a-15b")

    def test_repealed_reserved_and_never_there(self) -> None:
        self.edition(BARN, 2021)
        self.edition("Sections 22a-15a and 22a-15b are repealed, effective June 9, 2021.", 2022, 2023, 2025, source="(P.A. 05-3, S. 1; P.A. 21-9, S. 4.)", head="Secs. 22a-15a and 22a-15b. Doors. Windows.", at="secs_22a-15a_and_22a-15b")
        for year in (2022, 2023, 2025):
            page = f"{self.folder(year)}/chap_439.htm"
            self.site[page] = self.site[page].replace(b"<p>(b) Doors are of wood.</p>", b"")
        record, text = self.compare("2021-06-08", "2021-06-09")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.indexed("22a-15h")
        self.site[f"{FIND}?posted=posted&name=&requestopt=phrase&sort=name&sortorder=ascend&db=SURL&number=22a-15h&request="] = b"<html><h4>0 document(s) retrieved</h4></html>"
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-ct/22a-15h")
        self.edition("Reserved for future use.", 2025, source="", head="Secs. 22a-15f to 22a-15k.", at="secs_22a-15f_to_22a-15k")
        page = f"{self.folder(2025)}/chap_439.htm"
        self.site[page] = self.site[page].replace(b"<p>(b) Doors are of wood.</p>", b"").replace(b'<p class="source-first"></p>', b"")
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "us-ct/22a-15h")

    def test_a_broken_page_is_no_missing_section(self) -> None:
        self.edition(BARN, 2025)
        for address in ("titles.htm", "title_22a.htm", "chap_439.htm"):
            kept = self.site.pop(f"{self.folder(2025)}/{address}") if address != "titles.htm" else self.site.pop(f"{self.folder(2026)}/titles.htm")
            if address == "titles.htm":
                self.site[f"{self.folder(2026)}/titles.htm"] = b"<html>Just a moment</html>"
            self.stops(EXIT_UPSTREAM, self.run_law, "text", "us-ct/22a-15b")
            self.site[f"{self.folder(2026)}/titles.htm" if address == "titles.htm" else f"{self.folder(2025)}/{address}"] = kept

    def test_search(self) -> None:
        ask = f"{FIND}?posted=posted&name=&number=&requestopt={{}}&sort=hits&sortorder=descend&db=SURK&request={{}}"
        row = "<tr>" + "".join(f"<td>{c}</td>" for c in ("", "1", "2027", "SURK", "22a-15b", "22A.DOC", "Sec. 22a-15b. Doors of barns.", "9")) + "</tr>"
        none = b"<html><h4>0 document(s) retrieved</h4></html>"
        self.site[ask.format("phrase", "barn%20door")] = none
        self.site[ask.format("all", "barn%20door")] = f"<html><h4>1 document(s) retrieved</h4><table>{row}</table></html>".encode()
        self.assertEqual(self.search("barn door"), [{"id": "us-ct/22a-15b", "title": "Conn. Gen. Stat. Sec. 22a-15b. Doors of barns", "citation_url": f"{CGA}/current/pub/title_22a.htm"}])
        self.site[ask.format("phrase", "zebra")] = self.site[ask.format("all", "zebra")] = none
        self.stops(EXIT_NOT_FOUND, self.search, "zebra")
        self.stops(EXIT_UPSTREAM, self.search, "hay")


class StateHelpAndErrors(unittest.TestCase):
    def help_of(self, *argv: str) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as stopped:
            law.build_parser().parse_args([*argv, "--help"])
        self.assertEqual(stopped.exception.code, 0)
        return out.getvalue()

    def err_of(self, *argv: str) -> tuple[object, str]:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            try:
                a = law.build_parser().parse_args(list(argv))
                a.fn(a)
            except SystemExit as stopped:
                return stopped.code, err.getvalue()
        raise AssertionError("expected exit")

    def test_state_alias_help_uses_own_state_and_ny_names_key(self) -> None:
        ny_top = self.help_of("us-ny")
        self.assertIn("usage: fazan law us-ny", ny_top)
        self.assertIn("New York", ny_top)
        self.assertIn("NYSENATE_API_KEY", ny_top)
        ny_text = self.help_of("us-ny", "text")
        self.assertIn("us-ny/RPP/235-B", ny_text)
        self.assertIn("NYSENATE_API_KEY", ny_text)
        self.assertNotIn("us-tx", ny_text)
        ca_text = self.help_of("us-ca", "text")
        self.assertIn("us-ca/CIV/1950.5", ca_text)
        self.assertNotIn("us-tx", ca_text)
        self.assertNotIn("NYSENATE_API_KEY", ca_text)
        shared = self.help_of("us-states", "text")
        self.assertIn("Use the state code in place of us-states", shared)
        self.assertIn("NYSENATE_API_KEY", shared)

    def test_state_errors_talk_about_the_state_asked_for(self) -> None:
        code, err = self.err_of("us-ny", "text", "foo")
        self.assertEqual(code, EXIT_USAGE)
        self.assertIn("New York", err)
        self.assertIn("us-ny/RPP/235-B", err)
        self.assertIn("fazan search --in us-ny WORDS", err)
        self.assertIn("NYSENATE_API_KEY", err)
        self.assertNotIn("Texas", err)
        code, err = self.err_of("us-ca", "text", "foo")
        self.assertEqual(code, EXIT_USAGE)
        self.assertIn("California", err)
        self.assertIn("us-ca/CIV/1950.5", err)
        self.assertIn("fazan search --in us-ca WORDS", err)
        self.assertNotIn("Texas", err)
        code, err = self.err_of("us-ny", "text", "us-ny/RRP/1")
        self.assertEqual(code, EXIT_USAGE)
        self.assertIn("RPP (Real Property Law)", err)
        self.assertIn("NYSENATE_API_KEY", err)
        self.assertLess(len(err), 500)
        code, err = self.err_of("us-ny", "text", "us-tx/PR/92.019")
        self.assertEqual(code, EXIT_USAGE)
        self.assertIn("law of Texas", err)
        self.assertIn("fazan law us-tx", err)


if __name__ == "__main__":
    unittest.main()
