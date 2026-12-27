"""US federal regulations from ecfr.gov, on small invented parts: what a section said on each date, and what stops a wrong answer."""
from __future__ import annotations

import json
import re
import unittest
from urllib.parse import parse_qsl, urlsplit

from unittest import mock

from fazan import us, usc
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan.act import recognise
from fazan.passages import RULES
from tests.country import CountryCase

OLD = "A ferry must carry one life jacket for every forty passengers on board."
NEW = "A ferry must carry one life jacket for every twenty passengers on board."
STARTS = "This final rule is effective June 1, 2020. Ferries built before 2000 must comply by March 1, 2021."
V = "https://www.ecfr.gov/api/versioner/v1/"
COVERED = "2026-12-22"
GRAPHIC = '<img src="/graphics/er01ja20.001.gif"/>'


def section(words: str, name: str = "77.4", title: str = "Life jackets.", history: str = "[70 FR 100, Jan. 5, 2005]", link: str = "", more: str = "", kind: str = "SECTION") -> bytes:
    sign = "§ " * (kind == "SECTION")
    paragraphs = f"<P>{words}</P>" * bool(words)
    cita = f'<CITA TYPE="N">{history}\n</CITA>' * bool(history)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<DIV8 N="{name}" TYPE="{kind}"><HEAD>{sign}{name} {title}</HEAD>\n{link}{paragraphs}{more}\n{cita}</DIV8>'.encode()


def version(day: str, name: str = "77.4", *, issued: str = "", removed: bool = False, substantive: bool = True, kind: str = "section") -> dict[str, object]:
    return {"date": day, "amendment_date": day, "issue_date": issued or day, "identifier": name, "name": name, "part": "77", "substantive": substantive, "removed": removed, "title": "46", "type": kind}


def rule(number: str, volume: int, page: int, published: str, effective: str | None, dates: str, title: str = "Life Jackets on Ferries", abstract: str = "") -> dict[str, object]:
    return {
        "document_number": number, "title": title, "citation": f"{volume} FR {page}", "volume": volume, "start_page": page, "end_page": page + 20, "publication_date": published,
        "effective_on": effective, "dates": dates, "action": "Final rule.", "abstract": abstract, "html_url": f"https://www.federalregister.gov/documents/{number}",
    }


BASE = version("2016-12-01", issued="2017-01-03")
CHANGED = section(NEW, history="[70 FR 100, Jan. 5, 2005, as amended at 85 FR 510, Mar. 2, 2020]")


class Us(CountryCase):
    module = us
    act = "us/46/77"
    article = "77.4"

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.object(usc, "cached_get", self.get)
        patch.start()
        self.addCleanup(patch.stop)
        self.titles: dict[str, object] = {"number": 46, "name": "Shipping", "up_to_date_as_of": COVERED, "reserved": False}
        self.versions = [BASE, version("2020-06-01")]
        self.texts = {"77.4": [("2017-01-03", section(OLD)), ("2020-06-01", CHANGED)]}  # what the site prints from each day on; None: nothing
        self.register: list[dict[str, object]] | None = [rule("2020-500", 85, 500, "2020-03-02", "2020-06-01", STARTS)]
        self.broken: dict[str, tuple[int, bytes]] = {}  # part of an address -> what the site answers instead

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        """The site answers from the versions and texts of the test."""
        params = {str(k): str(v) for k, v in (how.get("params") or {}).items()} | dict(parse_qsl(urlsplit(url).query))
        address = url + "?" * bool(how.get("params")) + "&".join(f"{k}={v}" for k, v in (how.get("params") or {}).items())
        self.asked.append(address)
        status, body = self.answer(url, params)
        status, body = next((told for part, told in self.broken.items() if part in address), (status, body))
        return status, body, {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, address

    def answer(self, url: str, params: dict[str, str]) -> tuple[int, bytes]:
        gone = 404, b'{"error":"No matching content found."}'
        name = params.get("section") or params.get("appendix")
        if url.endswith("popularnames.html"):
            return 200, b"<p class='popular-name'>Harbour Act</p><p usckey='33:5'></p>"
        if url.startswith(us.REGISTER):
            held = [r for r in self.register or [] if str(r["publication_date"]) >= params["conditions[publication_date][gte]"]]
            return 200, json.dumps({"count": len(held), **({"results": held} if held else {})}).encode()
        if url == f"{V}titles.json":
            return 200, json.dumps({"titles": [self.titles, {"number": 35, "reserved": True}]}).encode()
        if url.startswith(f"{V}versions/title-46.json"):
            return 200, json.dumps({"content_versions": [v for v in self.versions if params["part"] == "77" and name in (None, v["identifier"])], "meta": {}}).encode()
        if url.startswith(f"{V}structure/"):
            return 200, json.dumps({"type": "title", "label_description": "Shipping", "children": [{"type": "part", "label_description": "Ferries"}]}).encode()
        if found := re.match(rf"{V}full/(\S+)/title-46\.xml", url):
            if found[1] > COVERED:
                return 404, b'{"error":"The requested date is past the most recent issue date"}'
            on = {n: next((t for d, t in reversed(texts) if d <= found[1]), None) for n, texts in self.texts.items()}
            if name:
                return (200, on[name]) if on.get(name) else gone
            inside = b"".join(t.partition(b"?>")[2] if t.startswith(b"<?xml") else t for t in on.values() if t)
            return 200, b'<DIV5 N="77" TYPE="PART"><HEAD>PART 77 - FERRIES</HEAD><AUTH><HED>Authority:</HED><PSPACE>46 U.S.C. 1.</PSPACE></AUTH>' + inside + b"</DIV5>"
        return 404, b"<html/>"

    def stops(self, code: int, call: object, *args: str, **how: str) -> None:
        with self.assertRaises(SystemExit) as stop:
            call(*args, **how)  # type: ignore[operator]
        self.assertEqual(stop.exception.code, code)

    def gaps(self, record: dict[str, object]) -> list[str]:
        """The open points besides the fixed one on court rulings."""
        self.assertIn(us.COURTS, record["gaps"])
        return [g for g in record["gaps"] if g != us.COURTS]

    def told(self, record: dict[str, object]) -> str:
        """The links by which an answer tells the open points."""
        from fazan.applicable import gap_id

        return " ".join(f"This was not looked into [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])

    # -- the wording on each date

    def test_two_wordings_and_the_dates_of_the_rule_between_them(self) -> None:
        record, text = self.compare("2019-01-01", "2022-01-01")
        self.assertEqual((record["decision"], record["article"], record["id"], record["jurisdiction"]), ("choose", "§ 77.4", "us/46/77", "us"))
        self.assertEqual(self.gaps(record), [])
        for words in (OLD, NEW, "### 77.4 — § 77.4: Life jackets. [in force since 20200601]", "46 CFR Part 77: Ferries, § 77.4"):
            self.assertIn(words, text)
        self.assertIn(STARTS, text.partition(RULES)[2])

    def test_an_answer_needs_the_words_of_its_day_the_rule_and_the_point_on_courts(self) -> None:
        days = ("2019-01-01", "2022-01-01")
        record, _ = self.compare(*days)
        file = self.file(record)
        rest = f'"This final rule is effective June 1, 2020." [rule]({file}#rule). {self.told(record)}'
        self.assertEqual(self.check(f'It said "{OLD}" [§ 77.4]({file}#day1). {rest}', *days), "passed ")
        self.assertIn("not of 20220101", self.check(f'It said "{OLD}" [§ 77.4]({file}#day2). {rest}', *days))
        self.assertIn("not found word for word", self.check(f'It said "{OLD.replace("forty", "fifty")}" [§ 77.4]({file}#day1). {rest}', *days))
        self.assertIn("court rulings are not shown", self.check(f'It said "{OLD}" [§ 77.4]({file}#day1). "This final rule is effective June 1, 2020." [rule]({file}#rule).', *days))

    def test_the_same_words_stay_the_same_and_still_need_the_point_on_courts(self) -> None:
        record, text = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "same")
        self.assertIn(STARTS, text, "a rule less than three years old can still send a case to the older words")
        record, _ = self.compare("2024-01-01")
        self.assertEqual((record["decision"], record["gaps"]), ("same", [us.COURTS]))
        self.assertEqual(self.check(f'It says "{NEW}" [§ 77.4]({self.file(record)}#day1,today). {self.told(record)}', "2024-01-01"), "passed ")

    def test_a_date_of_compliance_after_the_case_is_a_choice_although_the_words_are_the_same(self) -> None:
        self.assertEqual(self.compare("2020-09-01")[0]["decision"], "choose")

    def test_a_day_before_the_record_begins_was_not_read(self) -> None:
        """The first inventory carries a day of the title as a whole, which says nothing on this section."""
        record, text = self.compare("2016-12-15", "2018-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("year=2016", " ".join(self.gaps(record)))
        self.assertIn("CHECK: eCFR has nothing from before 20170103", text)
        self.assertIn("text of the act since 20170103", text)
        self.assertNotIn("20161201", text)
        self.assertNotIn("full/2016", " ".join(self.asked))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", self.act, "--article", "4", "--as-of", "2016-12-15")

    def test_a_section_that_came_later_and_was_removed(self) -> None:
        self.versions = [version("2020-06-01"), version("2023-01-01", removed=True)]
        self.texts = {"77.4": [("2020-06-01", CHANGED), ("2023-01-01", None)]}
        self.register.append(rule("2022-9", 87, 900, "2022-12-01", "2023-01-01", "Effective January 1, 2023."))
        record, text = self.compare("2019-01-01", "2022-01-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: removed from 20230101", text)
        self.assertIn("NOT YET IN FORCE on this date: eCFR first lists it on 20200601", text)
        self.assertIn("Effective January 1, 2023.", text)
        self.assertEqual(self.gaps(record), [])

    def test_a_section_moved_within_the_part_on_one_day_is_still_there(self) -> None:
        self.versions = [BASE, version("2020-06-01"), version("2020-06-01", removed=True)]
        self.assertIn("in force since 20200601", self.compare("2022-01-01")[1])

    def test_a_place_without_a_text_is_not_in_force(self) -> None:
        link = '<XREF ID="20200302" REFID="4">Link to an amendment published at 85 FR 510, Mar. 2, 2020.</XREF>'
        self.versions = [BASE, version("2020-03-02"), version("2020-06-01")]
        self.texts = {"77.4": [("2017-01-03", section("", title="[Reserved]", history="")), ("2020-03-02", section("", title="xxx", history="", link=link)), ("2020-06-01", CHANGED)]}
        record, text = self.compare("2019-01-01", "2020-04-01", "2022-01-01")
        self.assertEqual(record["act_status"], {"day1": "not_in_force", "day2": "not_yet_in_force", "day3": "in_force", "today": "in_force"})
        self.assertIn("NOT IN FORCE on this date: reserved, without a text", text)
        self.assertIn("NOT YET IN FORCE on this date: eCFR only links to a text to come", text)
        self.assertNotIn("xxx", text)

    def test_a_link_to_a_coming_change_is_a_note_and_not_a_new_wording(self) -> None:
        link = '<XREF ID="20200302" REFID="4">Link to an amendment published at 85 FR 510, Mar. 2, 2020.</XREF>'
        self.versions.insert(1, version("2020-03-02"))
        self.texts["77.4"].insert(1, ("2020-03-02", section(OLD, link=link)))
        record, text = self.compare("2020-04-01")
        self.assertIn("because it added the link to a coming change", text)
        self.assertEqual(self.gaps(record), [])
        plain, _ = self.run_law("text", self.act, "--article", "4", "--as-of", "2020-04-01")
        self.assertEqual(plain["unmerged_changes"], [])

    def test_a_temporary_change_that_the_text_only_links_to_is_missing_from_it(self) -> None:
        """eCFR keeps the lasting words and a link while an emergency rule is in force: the same words on both dates are not the same law."""
        link = '<XREF ID="20240501" REFID="9">Link to an amendment published at 89 FR 705, May 1, 2024.</XREF>'
        note = "<EFFDNOT><HED>Effective Date Note:</HED><PSPACE>At 89 FR 705, May 1, 2024, § 77.4 was amended, effective May 1, 2024 through Dec. 31, 2027.</PSPACE></EFFDNOT>"
        self.versions.append(version("2024-05-01"))
        self.texts["77.4"].append(("2024-05-01", section(NEW, link=link, more=note)))
        self.register.append(rule("2024-7", 89, 700, "2024-05-01", "2024-05-01", "Effective May 1, 2024 through December 31, 2027."))
        record, text = self.compare("2023-12-01", "2024-08-01")
        self.assertEqual(record["decision"], "choose")
        gaps = " ".join(self.gaps(record))
        self.assertIn("NOT IN THE TEXT of 2024-08-01, 2026-12-25: 89 FR 700", gaps)
        self.assertIn("limits the words of 2024-08-01, 2026-12-25 in time: Effective Date Note: At 89 FR 705", gaps)
        self.assertIn("> [eCFR note, not law] At 89 FR 705", text)
        plain, _ = self.run_law("text", self.act, "--article", "4", "--as-of", "2024-08-01")
        self.assertIn("89 FR 700", plain["unmerged_changes"][0])
        self.register.pop()  # a link whose rule cannot be found blocks too
        self.assertIn("could not be read", self.run_law("text", self.act, "--article", "4", "--as-of", "2024-08-01")[0]["unmerged_changes"][0])
        self.assertEqual(self.compare("2023-12-01", "2024-08-01")[0]["decision"], "incomplete")

    # -- what only the Federal Register tells

    def test_a_rule_that_carries_out_a_judgment_warns_of_the_words_before_it(self) -> None:
        self.versions.append(version("2026-05-15"))
        self.texts["77.4"].append(("2026-05-15", section(OLD, history="[70 FR 100, Jan. 5, 2005, as amended at 91 FR 303, May 15, 2026]")))
        self.register.append(rule("2026-3", 91, 300, "2026-05-15", "2026-05-15", "Effective May 15, 2026.", title="Life Jackets; Implementation of Court Judgment"))
        gap = " ".join(self.gaps(self.compare("2025-01-01")[0]))
        self.assertIn("91 FR 300 (2026-05-15)", gap)
        self.assertIn("The words printed before 2026-05-15 may have been struck down", gap)

    def test_a_rule_tied_by_its_day_alone_says_so_and_one_that_is_missing_is_an_open_point(self) -> None:
        self.texts["77.4"][1] = ("2020-06-01", section(NEW, history=""))
        self.assertIn("tied to the new wording by its day alone", self.compare("2019-01-01")[1])
        self.register = []
        record, _ = self.compare("2019-01-01", "2020-07-01")
        self.assertIn("new wording from 2020-06-01, and no rule in the Federal Register could be tied to it", " ".join(self.gaps(record)))

    def test_no_answer_of_the_federal_register_is_not_an_absence_of_rules(self) -> None:
        for told in ((500, b""), (200, b"<html/>"), (200, b'{"description": "x"}')):
            self.broken = {"federalregister": told}
            record, _ = self.compare("2024-01-01")
            self.assertEqual(record["decision"], "incomplete")
            self.assertIn("gave no usable answer", " ".join(record["gaps"]))
            self.assertIsNone(self.run_law("text", self.act, "--article", "4")[0]["unmerged_changes"])

    def test_the_days_that_ecfr_has_not_reached(self) -> None:
        record, _ = self.compare("2024-01-01")
        self.assertIn("eCFR has worked in the changes up to 2026-12-22, and no rule on part 77 started after that", record["notes"])
        self.register.append(rule("2026-8", 91, 800, "2026-12-23", "2026-12-23", "Effective December 23, 2026."))
        self.assertEqual(record["decision"], "same")
        record, _ = self.compare("2024-01-01")
        self.assertIn("not in the text yet: 91 FR 800", " ".join(self.gaps(record)))
        self.assertEqual(record["decision"], "incomplete")
        (self.dir / "sources").rename(self.dir / "old")
        plain, _ = self.run_law("text", self.act, "--article", "4")
        self.assertIn("does not hold the changes", self.check(f'It says "{NEW}" [§ 77.4]({self.file(plain)}#day1).', "2026-12-24"))
        self.stops(EXIT_USAGE, self.run_law, "text", self.act, "--article", "4", "--as-of", "2027-02-01")

    # -- one text

    def test_a_text_for_a_day_can_be_quoted_for_that_day(self) -> None:
        self.compare("2019-01-01")
        record, _ = self.run_law("text", self.act, "--article", "77.4(a)", "--as-of", "2019-01-01")
        self.assertEqual((record["act_status"], record["unmerged_changes"], record["official"], record["version_or_as_of"]), ("in_force", [], True, "20190101"))
        self.assertIn(us.COURTS, self.said)
        compared, _ = self.compare("2019-01-01")
        told = f'"This final rule is effective June 1, 2020." [rule]({self.file(compared)}#rule). {self.told(compared)}'
        self.assertEqual(self.check(f'It said "{OLD}" [§ 77.4]({self.file(record)}#day1). {told}', "2019-01-01"), "passed ")
        self.assertIn("blocked", self.check(f'It said "{OLD}" [§ 77.4]({self.file(record)}#today). {told}', "2019-01-01"))

    def test_a_whole_part_gives_each_section_its_own_start(self) -> None:
        self.versions += [version("2016-12-01", "77.5", issued="2017-01-03"), version("2021-02-01", "Appendix A to Part 77", kind="appendix")]
        self.texts |= {"77.5": [("2017-01-03", section("Dogs travel free.", "77.5", "Dogs."))], "Appendix A to Part 77": [("2021-02-01", section("The form of the ticket.", "Appendix A to Part 77", "- Tickets", kind="APPENDIX"))]}
        _, text = self.run_law("text", self.act, "--as-of", "2022-01-01")
        for words in ("77.4: Life jackets. [in force since 20200601]", "77.5: Dogs. [text of the act since 20170103]", "### Appendix-A-to-Part-77 — Appendix A to Part 77: Tickets [in force since 20210201]", "> [eCFR note, not law] 46 U.S.C. 1.", NEW, "Dogs travel free."):
            self.assertIn(words, text)
        self.assertIn("The form of the ticket.", self.run_law("text", self.act, "--article", "appendix a")[1])

    def test_tables_figures_and_notes_keep_their_meaning(self) -> None:
        more = (
            "<DIV><TABLE><TR><TH>Length</TH><TH>Boats</TH></TR><TR><TD>1<sup>1</sup>⁄<sub>2</sub> km</TD><TD><P>two</P><P>or three</P></TD></TR></TABLE></DIV>"
            f'<FP>Not over 10<sup>2</sup> kg, nor 3<FR>1/4</FR> m.</FP><MATH>{GRAPHIC}</MATH><EDNOTE><HED>Editorial Note:</HED><PSPACE>Old words were moved.</PSPACE></EDNOTE><NOTE><HED>Note:</HED><P>A raft counts as a boat.</P></NOTE>'
        )
        self.texts["77.4"][1] = ("2020-06-01", section(NEW, more=more))
        text = self.run_law("text", self.act, "--article", "4")[1]
        for line in ("Length | Boats", "1 1⁄2 km | two or three", "Not over 10^2 kg, nor 3 1/4 m.", "[IMAGE er01ja20.001.gif: see the page]", "A raft counts as a boat.", "> [eCFR note, not law] Old words were moved."):
            self.assertIn(line, text.splitlines())

    def test_another_picture_is_another_wording(self) -> None:
        self.texts["77.4"] = [("2017-01-03", section(OLD, more=GRAPHIC)), ("2020-06-01", section(OLD, more=GRAPHIC.replace("001", "002")))]
        self.register = [rule("2020-500", 85, 500, "2020-03-02", "2020-06-01", "")]
        record, _ = self.compare("2019-01-01")
        self.assertEqual(record["decision"], "choose")
        self.assertIn("gives no dates of its start", " ".join(self.gaps(record)))

    # -- not there, and not answered

    def test_what_does_not_exist(self) -> None:
        for act, article in ((self.act, "77.99"), ("us/46/78", "1"), ("us/99/1", "1"), ("us/35/1", "1")):
            self.stops(EXIT_NOT_FOUND, self.compare, "2022-01-01", act=act, article=article)
        self.stops(EXIT_USAGE, self.compare, "2022-01-01", article="541.600")

    def test_a_failure_of_the_site_is_never_an_absence(self) -> None:
        for part in ("titles.json", "versions/", "full/"):
            for told in ((500, b""), (404, b"<html>gone</html>"), (200, b"<html><p>Down for maintenance"), (200, b"{}")):
                self.broken = {part: told}
                self.stops(EXIT_UPSTREAM, self.compare, "2022-01-01")
        self.broken = {}
        self.titles["processing_in_progress"] = True
        self.stops(EXIT_UPSTREAM, self.compare, "2022-01-01")

    def test_a_listed_wording_without_a_text_is_a_failure(self) -> None:
        self.texts["77.4"].append(("2023-01-01", None))
        self.stops(EXIT_UPSTREAM, self.compare, "2024-01-01")

    # -- names and search

    def test_ways_to_name_a_provision(self) -> None:
        for said, act, provision in (
            ("us/29/541.600", "us/29/541", ".600"), ("29 CFR 541.600(a)(1)", "us/29/541", ".600(a)(1)"), ("29 C.F.R. § 541.600", "us/29/541", ".600"), ("29 CFR Part 541", "us/29/541", ""), ("41 CFR 60-1.4", "us/41/60-1", ".4"),
            ("https://www.ecfr.gov/current/title-29/subtitle-B/chapter-V/subchapter-A/part-541/subpart-G/section-541.600", "us/29/541", "/subpart-G/section-541.600"),
            ("https://www.ecfr.gov/on/2024-07-15/title-29/section-541.600#p-541.600(a)", "us/29/541", ".600"),
        ):
            named = recognise(said)
            self.assertEqual((named.jurisdiction, named.id, named.provision), ("us", act, provision), said)
            self.assertEqual(recognise(named.id + named.provision), named)
        for no in ("29/541", "us/29", "https://www.ecfr.gov/current/title-29"):
            self.assertIsNone(recognise(no), no)
        asked = lambda act, article=None: us._named(us.argparse.Namespace(id=act, article=article))[1]  # noqa: E731
        self.assertEqual(asked("us/26/1", "1.401(k)-1(a)(2)")[0], "1.401(k)-1", "these parentheses belong to the number")
        self.assertEqual(asked("us/29/541", "§ 600(a)")[0], "541.600")
        self.assertEqual(asked("29 CFR 541.600"), ["541.600"])
        self.assertEqual(asked("https://www.ecfr.gov/current/title-12/part-1026/appendix-Appendix%20J%20to%20Part%201026"), ["Appendix J to Part 1026"])

    def test_the_date_in_an_address_counts(self) -> None:
        self.assertIn(OLD, self.run_law("text", "https://www.ecfr.gov/on/2019-05-01/title-46/part-77/section-77.4")[1])

    def test_search_puts_the_parts_with_the_words_in_their_title_first(self) -> None:
        part = lambda n, title, score: {"level": "part", "hierarchy": n, "heading": title, "max_score": score, "children": []}  # noqa: E731
        tree = {"children": [{"level": "title", "hierarchy": "46", "children": [{"level": "chapter", "hierarchy": "I", "children": [part("12", "Harbours", 90.0), part("77", "Safety of <strong>Ferries</strong>", 5.0)]}]}]}
        self.broken = {"counts/hierarchy": (200, json.dumps(tree).encode())}
        self.assertEqual(self.search("ferries"), [
            {"id": "us/46/77", "title": "46 CFR Part 77: Safety of Ferries", "citation_url": "https://www.ecfr.gov/current/title-46/part-77"},
            {"id": "us/46/12", "title": "46 CFR Part 12: Harbours", "citation_url": "https://www.ecfr.gov/current/title-46/part-12"},
        ])
        self.broken = {"counts/hierarchy": (200, b'{"children": []}')}
        self.stops(EXIT_NOT_FOUND, self.search, "ferries")
        self.broken = {"counts/hierarchy": (503, b"")}
        self.stops(EXIT_UPSTREAM, self.search, "ferries")


if __name__ == "__main__":
    unittest.main()
