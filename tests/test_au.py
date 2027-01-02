"""Australian federal law from the register's list of versions and its ePub files, on small invented acts: what a section said on each date, and what stops a wrong answer."""
from __future__ import annotations

import io
import json
from pathlib import Path
import unittest
from unittest import mock
import zipfile

from fazan import au
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, MANIFEST_LOCK, RETRIEVED_AT
from fazan.act import recognise
from fazan.applicable import gap_id
from fazan.passages import RULES
from tests.country import CountryCase

OLD = "The master of a ferry must keep one lifebuoy for every forty passengers on board."
NEW = "The master of a ferry must keep one lifebuoy for every twenty passengers on board."
RULE = "Section 4B of the Ferries Act 1998, as amended by this Schedule, applies in relation to voyages that begin on or after the commencement of this item."
OTHER = "Section 9 of the Ferries Act 1998, as amended by this Schedule, applies in relation to tickets sold after the commencement of this item."
ACT, CHANGE = "C2004A09998", "C2023A00050"
CHANGED = {"affect": "Amend", "markdown": f"sch 1 (item 1) of the [Ferries Amendment Act 2023](/{CHANGE})", "affectedByTitle": {"titleId": CHANGE, "name": "Ferries Amendment Act 2023", "provisions": "sch 1 (item 1)", "year": 2023, "number": 50}}


# -- the format of the register's files


def p(kind: str, words: str) -> str:
    return f'<p class="{kind}"><span>{words}</span></p>' if kind else f"<p><span>{words}</span></p>"


def head(number: str, title: str) -> str:
    return f'<p class="ActHead5"><a id="_Toc1"><span class="CharSectno">{number}</span><span>&#xa0; </span><span>{title}</span></a></p>'


def section(words: str, number: str = "4B", title: str = "Lifebuoys") -> str:
    return head(number, title) + f'<p class="subsection"><span style="width:51pt; display:inline-block">&#xa0;</span><span>{words}</span></p>'


def table(*rows: tuple[str, ...]) -> str:
    return "<table>" + "".join("<tr>" + "".join(f'<td>{p("Tabletext", cell)}</td>' for cell in row) + "</tr>" for row in rows) + "</table>"


def notes(*laws: tuple[str, str, str, str, str], changes: tuple[tuple[str, str], ...] = (), first: str = "1 Mar 1998 (s 2)") -> str:
    """The endnotes of a compilation: the acts, and what each changed."""
    return (
        p("ENotesHeading1", "Endnotes") + p("ENotesHeading2", "Endnote 3—Legislation history")
        + table(("Act", "Number and year", "Assent", "Commencement", "Application, saving and transitional provisions"), ("Ferries Act 1998", "9, 1998", "2 Feb 1998", first, "&#xa0;"), *laws)
        + p("ENotesHeading2", "Endnote 4—Amendment history") + table(("Provision affected", "How affected"), *changes)
    )


LAW = ("Ferries Amendment Act 2023", "50, 2023", "20 May 2023", "Sch 1: 1 June 2023 (s 2(1) item 2)", "Sch 1 (item 2)")
HISTORY = (("s 4B.........", "am No 50, 2023"),)
FRONT = p("ShortT", "Ferries Act 1998") + p("TOC5", "4B Lifebuoys") + p("LongT", "An Act about ferries") + '<p class="ActHead2"><span>Part 1—Safety</span></p>'


def book(*pages: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, page in enumerate(pages, 1):
            z.writestr(f"OEBPS/document_{n}/document_{n}.html", f'<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>x</title></head><body><div>{page}</div></body></html>')
    return out.getvalue()


def amending(*items: tuple[str, str, tuple[str, ...]]) -> bytes:
    """An amending act: (number, title, its paragraphs) of each item of its only schedule."""
    said = "".join(p("Transitional" if "pplication" in title else "ItemHead", f"{number} {title}") + "".join(p("Subitem", x) for x in words) for number, title, words in items)
    return book(p("LongT", "An Act to amend the law about ferries") + section("This Act is the Ferries Amendment Act 2023.", "1", "Short title") + p("ActHead6", "Schedule 1—Amendments") + p("ActHead9", "Ferries Act 1998") + said + p("2ndRd", "[Minister’s second reading speech made in the House]"))


def version(start: str, end: str | None, number: str | None, *, title: str = ACT, status: str = "InForce", lacks: bool = False, reasons: tuple[dict, ...] = (), also: str = "") -> dict:
    return {"titleId": title, "start": f"{start}T00:00:00", "retrospectiveStart": f"{also or start}T00:00:00", "end": end and f"{end}T00:00:00", "name": "Ferries Act 1998" if title == ACT else "Ferries Amendment Act 2023", "status": status, "registerId": number, "hasUnincorporatedAmendments": lacks, "reasons": list(reasons)}


class Australia(CountryCase):
    module = au
    act = f"au/{ACT}"
    article = "4B"

    def setUp(self) -> None:
        super().setUp()
        self.headers: dict[str, str] = {}
        self.first = version("1998-02-02", "2023-06-01", ACT)
        self.second = version("2023-06-01", None, "C2023C00111", reasons=(CHANGED,))
        self.versions(self.first, self.second)
        self.law()
        self.text("1998-02-02", FRONT + section(OLD) + notes())
        self.text("2023-06-01", FRONT + section(NEW) + notes(LAW, changes=HISTORY))
        self.versions(version("2023-05-20", None, CHANGE, title=CHANGE), title=CHANGE)
        self.maker(("1", "Section 4B", ("Omit “forty”, substitute “twenty”.",)), ("2", "Application of amendments", (f"(1) {OTHER}", f"(2) {RULE}")))

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        status, body, headers, address = super().get(url, **how)
        return status, body, {**headers, **self.headers, RETRIEVED_AT: "2026-12-25T00:00:00Z"}, address

    def versions(self, *rows: dict, title: str = ACT) -> None:
        self.site[f"{au.API}versions?$filter=titleId eq '{title}'&$orderby=start&$top=100&$skip=0"] = json.dumps({"value": rows}).encode()

    def law(self, **facts: object) -> None:
        self.site[f"{au.API}titles('{ACT}')"] = json.dumps({"id": ACT, "name": "Ferries Act 1998", "makingDate": "1998-02-02T00:00:00", "asMadeRegisteredAt": "1998-02-05T00:00:00", "year": 1998, "number": 9, "hasCommencedUnincorporatedAmendments": False, **facts}).encode()

    def address(self, start: str, title: str = ACT) -> str:
        return f"{au.API}documents/find(titleid='{title}',asat={start},type='Primary',format='Epub',uniqueTypeNumber=0,volumeNumber=0,rectificationVersionNumber=0)"

    def text(self, start: str, *pages: str) -> None:
        self.site[self.address(start)] = book(*pages)

    def maker(self, *items: tuple[str, str, tuple[str, ...]]) -> None:
        self.site[self.address("2023-05-20", CHANGE)] = amending(*items)

    def stops(self, code: int, call: object, *args: str, **how: str) -> str:
        """What the program says when it ends with this code."""
        with self.assertRaises(SystemExit) as stop:
            call(*args, **how)  # type: ignore[operator]
        self.assertEqual(stop.exception.code, code, stop.exception.reason)  # type: ignore[attr-defined]
        return stop.exception.reason  # type: ignore[attr-defined]

    def gaps(self, record: dict[str, object]) -> str:
        """The open points besides the fixed one."""
        self.assertIn(au.LIMITS, record["gaps"])
        return " ".join(g for g in record["gaps"] if g != au.LIMITS)

    def told(self, record: dict[str, object]) -> str:
        return " ".join(f"This was not looked into [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])

    # -- the wording on each date

    def test_two_wordings_and_the_rule_of_the_act_between_them(self) -> None:
        record, text = self.compare("2022-01-01", "2024-01-01")
        self.assertEqual((record["decision"], record["article"], record["id"], record["jurisdiction"], record["official"]), ("choose", "Section 4B", self.act, "au", True))
        self.assertEqual(self.gaps(record), "")
        for words in (OLD, NEW, "### 4b — Section 4B: Lifebuoys [text of the act since 19980202]", "[text of the act since 20230601]"):
            self.assertIn(words, text)
        rules = text.partition(RULES)[2]
        self.assertIn(RULE, rules)
        self.assertNotIn(OTHER, rules, "a paragraph of the same item about another section")
        self.assertIn("1 more paragraphs of it, about other provisions, are left out", rules)
        self.assertNotIn("second reading", rules)
        self.assertEqual(record["changing_acts"], [{"id": f"au/{CHANGE}", "rules": 1}])
        self.assertIn("state", " ".join(record["gaps"]))

    def test_an_answer_needs_the_words_of_its_day_the_rule_and_the_open_point(self) -> None:
        days = ("2022-01-01", "2024-01-01")
        record, _ = self.compare(*days)
        file = self.file(record)
        rest = f'"{RULE}" [rule]({file}#rule). {self.told(record)}'
        self.assertEqual(self.check(f'It said "{OLD}" [s 4B]({file}#day1). {rest}', *days), "passed ")
        self.assertIn("not of 20240101", self.check(f'It said "{OLD}" [s 4B]({file}#day2). {rest}', *days))
        self.assertIn("not found word for word", self.check(f'It said "{OLD.replace("forty", "fifty")}" [s 4B]({file}#day1). {rest}', *days))
        self.assertIn("court rulings", self.check(f'It said "{OLD}" [s 4B]({file}#day1). "{RULE}" [rule]({file}#rule).', *days))

    def test_the_same_words_on_every_date(self) -> None:
        self.versions(version("1998-02-02", None, ACT))
        record, _ = self.compare("2022-01-01")
        self.assertEqual((record["decision"], record["gaps"]), ("same", [au.LIMITS]))

    def test_the_text_of_a_day_can_be_quoted_for_that_day(self) -> None:
        record, text = self.run_law("text", self.act, "--article", "s 4B(1)", "--as-of", "2022-01-01")
        self.assertEqual((record["act_status"], record["unmerged_changes"], record["kind"], record["official"], record["version_or_as_of"]), ("in_force", [], "law", True, "20220101"))
        self.assertIn(OLD, text)
        self.assertIn("Federal Register of Legislation", text)
        self.assertIn("Downloaded on 2026-12-25", text)
        compared, _ = self.compare("2022-01-01")
        rest = f'"{RULE}" [rule]({self.file(compared)}#rule). {self.told(compared)}'
        self.assertEqual(self.check(f'It said "{OLD}" [s 4B]({self.file(record)}#day1). {rest}', "2022-01-01"), "passed ")
        self.compare("2024-01-01")
        self.assertIn("20240101", self.check(f'It said "{OLD}" [s 4B]({self.file(record)}#day1). {rest}', "2024-01-01"))

    def test_the_day_of_a_change_has_the_new_words(self) -> None:
        for day, words in (("2023-05-31", OLD), ("2023-06-01", NEW)):
            self.assertIn(words, self.run_law("text", self.act, "--article", "4B", "--as-of", day)[1], day)

    # -- not in force

    def test_the_register_dates_an_act_from_the_assent_and_not_from_its_start(self) -> None:
        """The act was assented to on 2 February and began on 1 March: the words stand in the register in between."""
        record, text = self.compare("1998-02-10", "1998-03-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "today": "in_force"})
        self.assertIn("NOT YET IN FORCE on this date: in the act since 19980202, and in force from 19980301", text)
        self.assertEqual(self.run_law("text", self.act, "--article", "4B", "--as-of", "1998-02-10")[0]["act_status"], "not_yet_in_force")
        self.assertEqual(self.run_law("text", self.act, "--as-of", "1998-02-10")[0]["act_status"], "not_yet_in_force")

    def test_sections_that_start_on_different_days(self) -> None:
        cell = "s 3-4A: 1 Mar 1998 (s 2(1) item 2)<br/>s 4B, 6-8:<br/>1 July 1998 (s 2(1) item 3)<br/>Remainder: Royal Assent"
        self.text("2023-06-01", FRONT + section(NEW) + section("A deckhand must know how to swim well.", "3", "Deckhands") + notes(LAW, changes=HISTORY, first=cell))
        self.assertEqual(self.compare("1998-04-01")[0]["act_status"]["day1"], "not_yet_in_force")
        self.text("1998-02-02", FRONT + section("A deckhand must know how to swim well.", "3", "Deckhands"))
        self.assertEqual(self.compare("1998-04-01", article="3")[0]["act_status"]["day1"], "in_force")

    def test_a_start_that_is_not_told_is_open_near_the_beginning(self) -> None:
        self.text("2023-06-01", FRONT + section(NEW) + notes(LAW, changes=HISTORY, first="awaiting proclamation"))
        record, text = self.compare("1998-05-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("the register does not tell when it started", self.gaps(record))
        self.assertNotIn(OLD, text)
        self.stops(EXIT_UPSTREAM, self.run_law, "text", self.act, "--article", "4B", "--as-of", "1998-05-01")
        self.assertIn("some can still wait for it", self.gaps(self.compare("2022-01-01")[0]))

    def test_an_act_without_notes_tells_its_start_in_section_2(self) -> None:
        for words, start in (
            (section("This Act commences on 1 July 1998.", "2", "Commencement"), "1998-07-01"),
            (section("This instrument commences on the day after it is registered.", "2", "Commencement"), "1998-02-06"),
            (section("This Act commences on the day after it receives the Royal Assent.", "2", "Commencement"), "1998-02-03"),
            (head("2", "Commencement") + table(("Provision(s)", "Commencement", "Date/Details"), ("1. Sections 1 to 3 and anything in this Act not elsewhere covered by this table", "The day this Act receives the Royal Assent.", "2 February 1998"), ("2. Sections 4 to 9", "A day to be fixed by Proclamation.", "1 August 1998")), "1998-08-01"),
        ):
            with self.subTest(start):
                self.versions(version("1998-02-02", None, ACT))
                self.text("1998-02-02", FRONT + words + section(OLD))
                self.assertIn(f"in force from {start.replace('-', '')}", self.compare("1998-02-02", start)[1])

    def test_before_the_act(self) -> None:
        record, text = self.compare("1990-01-01")
        self.assertEqual(record["act_status"]["day1"], "not_yet_in_force")
        self.assertIn("NOT YET IN FORCE on this date: the register has it from 19980202", text)

    def test_a_provision_inserted_later_and_one_taken_out(self) -> None:
        self.text("2023-06-01", FRONT + section(OLD) + section(NEW, "4BA") + notes(LAW, changes=(("s 4BA", "ad No 50, 2023"), ("s 5", "rep No 50, 2023"))))
        self.text("1998-02-02", FRONT + section(OLD) + section("A ferry must carry a flag by day.", "5", "Flags"))
        record, text = self.compare("2022-01-01", article="4BA")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "today": "in_force"})
        self.assertIn("NOT YET IN FORCE on this date: not in the act yet", text)
        self.assertEqual(record["changing_acts"][0]["id"], f"au/{CHANGE}")
        record, text = self.compare("2022-01-01", article="5")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: no longer in the act", text)

    def test_a_number_that_only_a_schedule_has_left_is_not_a_missing_section(self) -> None:
        """The table of contents lists clause 5 of the schedule; section 5 was repealed."""
        contents = FRONT.replace(p("LongT", "An Act about ferries"), p("TOC1", "Schedule 1—Fees") + p("TOC5", "5 Dogs") + p("LongT", "An Act about ferries"))
        self.text("1998-02-02", FRONT + section("A ferry must carry a flag by day.", "5", "Flags"))
        self.text("2023-06-01", contents + section(NEW) + p("ActHead1", "Schedule 1—Fees") + section("The fee for a dog is two dollars.", "5", "Dogs") + notes(LAW))
        self.assertEqual(self.compare("2022-01-01", article="5")[0]["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.assertIn("two dollars", self.run_law("text", self.act, "--article", "Schedule 1 clause 5")[1])

    def test_a_section_that_the_contents_list_and_the_text_lacks_is_open(self) -> None:
        self.text("2023-06-01", FRONT + section("A ferry must carry a flag by day.", "5", "Flags") + notes(LAW))
        record, _ = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("lists it and its text could not be found", self.gaps(record))

    def test_a_repealed_act(self) -> None:
        repeal = {**CHANGED, "affect": "Repeal"}
        self.versions(version("1998-02-02", "2023-06-01", ACT), version("2023-06-01", None, None, status="Repealed", reasons=(repeal,)))
        self.maker(("1", "The whole of the Act", ("Repeal the Act.",)), ("2", "Application of repeal", ("Despite the repeal of the Ferries Act 1998, that Act continues to apply in relation to voyages that began before that repeal.",)))
        record, text = self.compare("2022-01-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: the whole act was repealed, since 20230601", text)
        self.assertIn("that Act continues to apply", text.partition(RULES)[2])
        for args in (("--article", "4B"), ()):
            self.assertEqual(self.run_law("text", self.act, *args)[0]["act_status"], "not_in_force")

    # -- what the register lacks

    def test_a_version_without_a_file_is_open(self) -> None:
        """The act was changed twice, and the register has no text of the time between."""
        self.versions(version("1998-02-02", "2010-01-01", ACT), version("2010-01-01", "2023-06-01", None, reasons=({**CHANGED, "markdown": "s 7 of the [Ports Act 2009](/C2009A00099)"},)), self.second)
        record, text = self.compare("2012-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("from 2010-01-01 until 2023-06-01 the act was changed by s 7 of the Ports Act 2009, and the register has no text of that time", self.gaps(record))
        self.assertNotIn(OLD, text)
        self.assertIn("no text of that time", self.stops(EXIT_UPSTREAM, self.run_law, "text", self.act, "--article", "4B", "--as-of", "2012-01-01"))

    def test_changes_not_worked_in(self) -> None:
        self.versions(self.first, {**self.second, "hasUnincorporatedAmendments": True})
        record, _ = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("lacks changes that were in force", self.gaps(record))
        record, _ = self.run_law("text", self.act, "--article", "4B")
        self.assertTrue(record["unmerged_changes"])
        self.compare("2024-01-01")
        self.assertIn("blocked", self.check(f'"{NEW}" [s 4B]({self.file(record)}#today)'))
        self.versions(self.first, self.second)
        self.law(hasCommencedUnincorporatedAmendments=True)
        self.assertEqual(self.compare("2022-01-01")[0]["decision"], "incomplete")
        self.assertTrue(self.run_law("text", self.act, "--article", "4B")[0]["unmerged_changes"])
        self.assertEqual(self.run_law("text", self.act, "--article", "4B", "--as-of", "2022-01-01")[0]["unmerged_changes"], [], "the older version lacks nothing")

    def test_an_amendment_that_does_not_fit_the_words(self) -> None:
        self.text("2023-06-01", FRONT + section(NEW) + notes(LAW, changes=(("s 4B", "am No 50, 2023 (md not incorp)"),)))
        self.assertIn("could not be worked into the text", self.gaps(self.compare("2022-01-01")[0]))
        self.assertTrue(self.run_law("text", self.act, "--article", "4B")[0]["unmerged_changes"])

    def test_a_hole_between_two_versions_and_two_for_one_day(self) -> None:
        for rows in ((version("1998-02-02", "2020-01-01", ACT), self.second), (version("1998-02-02", None, ACT), version("2021-01-01", "2023-06-01", "C2021C00001"), self.second), (self.first | {"retrospectiveStart": "2022-06-01T00:00:00"}, self.second)):
            self.versions(*rows)
            record, text = self.compare("2022-01-01")
            self.assertEqual(record["decision"], "incomplete")
            self.assertNotIn(OLD, text)

    def test_an_old_file_that_marks_no_sections(self) -> None:
        self.text("1998-02-02", p("", "4B. " + OLD))
        record, text = self.compare("2000-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("does not mark where a section begins", self.gaps(record))
        self.assertNotIn(OLD, text)

    def test_a_version_that_is_only_a_pdf(self) -> None:
        del self.site[self.address("1998-02-02")]
        self.assertIn("only in a form that is not read here", self.gaps(self.compare("2000-01-01")[0]))

    def test_changes_to_come_are_told_and_never_shown(self) -> None:
        coming = version("2027-03-01", None, None, lacks=True, reasons=({**CHANGED, "markdown": "sch 2 of the [Piers Act 2026](/C2026A00099)"},))
        self.versions(self.first, {**self.second, "end": "2027-03-01T00:00:00"}, coming)
        record, _ = self.compare("2024-01-01")
        self.assertEqual(self.gaps(record), "")
        self.assertIn("a change of the act is to come on 2027-03-01: sch 2 of the Piers Act 2026", " ".join(record["notes"]))
        record, _ = self.compare("2027-01-05")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("still to come", self.stops(EXIT_USAGE, self.run_law, "text", self.act, "--as-of", "2027-01-05"))

    # -- the rules

    def test_an_amending_act_that_cannot_be_read_is_open(self) -> None:
        for broken in (None, b"<html>Service unavailable</html>"):
            self.site.pop(self.address("2023-05-20", CHANGE), None)
            if broken:
                self.site[self.address("2023-05-20", CHANGE)] = broken
            record, _ = self.compare("2022-01-01")
            self.assertEqual((record["decision"], record["changing_acts"]), ("incomplete", [{"id": f"au/{CHANGE}", "rules": None}]))
            self.assertIn("Sch 1 (item 2), of au/C2023A00050 (Ferries Amendment Act 2023), which changed this provision, could not be read", self.gaps(record))

    def test_an_item_that_the_register_names_and_the_act_lacks(self) -> None:
        self.maker(("1", "Section 4B", ("Omit “forty”, substitute “twenty”.",)))
        self.assertIn("they were not found in its text", self.gaps(self.compare("2022-01-01")[0]))

    def test_rules_that_the_act_collects_in_a_schedule_of_its_own(self) -> None:
        """The table of acts names none for the amending act, since that one put them into the act itself."""
        words = "Section 4B, as amended by the amending Act, applies in relation to voyages that begin after commencement."
        own = p("ActHead1", "Schedule 1—Application and transitional provisions") + p("ActHead2", "Part 1—Amendments made by the Ferries Amendment Act 2023")
        self.text("2023-06-01", FRONT + section(NEW) + own + section(words, "3", "Voyages") + notes((*LAW[:4], "—"), changes=HISTORY))
        record, text = self.compare("2022-01-01")
        self.assertIn(words, text.partition(RULES)[2])
        self.assertEqual(record["changing_acts"], [{"id": self.act, "rules": 1}, {"id": f"au/{CHANGE}", "rules": 0}])
        self.assertNotIn(self.address("2023-05-20", CHANGE), self.asked, "the register says that this act has none")
        self.text("2023-06-01", FRONT + section(NEW) + own + section(words.replace("4B", "9"), "3", "Voyages") + notes((*LAW[:4], "—"), changes=HISTORY))
        self.assertIn("none of them names this provision: Schedule 1, provision 3 (Voyages)", self.gaps(self.compare("2022-01-01")[0]))

    def test_words_that_changed_without_a_law_that_is_named(self) -> None:
        self.text("2023-06-01", FRONT + section(NEW) + notes(LAW))
        self.assertIn("do not name the law that did it", self.gaps(self.compare("2022-01-01")[0]))

    def test_the_rules_that_an_old_compilation_reprints(self) -> None:
        printed = "The amendment made by this Schedule applies to voyages after 1 July 2023."
        self.text("2023-06-01", FRONT + section(NEW) + notes(LAW, changes=HISTORY) + p("TableAHeadItal", "Ferries Amendment Act 2023 (No. 50, 2023)") + p("ItemHead", "2 Application") + p("Subitem", printed) + p("TableAHeadItal", "Piers Act 2023 (No. 51, 2023)") + p("Subitem", "Another rule about piers."))
        rules = self.compare("2022-01-01")[1].partition(RULES)[2]
        self.assertIn(printed, rules)
        self.assertNotIn("piers", rules)

    # -- how the files are read

    def test_provisions_of_a_schedule_are_not_sections_of_the_act(self) -> None:
        """A schedule goes on in the next part of a long act, which begins with a cover of its own."""
        cover = p("ShortT", "Ferries Act 1998") + p("Tabletext", "Volume 2: Schedule 1")
        self.versions(version("1998-02-02", None, ACT))
        self.text(
            "1998-02-02", FRONT + section(OLD) + p("ActHead1", "Schedule 1—The Ferry Code") + p("ActHead2", "Chapter 1—Crew") + section("A pilot must hold a licence at all times.", "4B", "Pilots"),
            cover + p("ActHead1", "Schedule 1—The Ferry Code") + p("ActHead2", "Chapter 2—Passengers") + section("A passenger must not climb the mast.", "135.1", "Masts") + notes(),
        )
        self.assertIn(OLD, self.run_law("text", self.act, "--article", "4B")[1])
        record, text = self.run_law("text", self.act, "--article", "Schedule 1, section 4B")
        self.assertEqual(record["article"], "Schedule 1, provision 4B")
        self.assertIn("### sch-1-4b — Schedule 1, provision 4B: Pilots", text)
        self.assertNotIn("Volume 2", text)
        self.assertEqual(self.run_law("text", self.act, "--article", "s 135.1")[0]["article"], "Schedule 1, provision 135.1", "as people cite a code that is a schedule")
        whole = self.run_law("text", self.act, "--article", "Schedule 1")[1]
        self.assertIn("A pilot must hold", whole)
        self.assertIn("A passenger must not", whole)
        self.assertIn("> [Fazan note, not law] Schedule 1, provision 135.1: Masts", whole)
        text = self.run_law("text", self.act)[1]
        self.assertEqual([text.count(x) for x in (OLD, "A pilot must hold", "A passenger must not")], [1, 1, 1])

    def test_words_to_be_inserted_are_no_sections_of_the_amending_act(self) -> None:
        self.versions(version("2023-05-20", None, CHANGE, title=CHANGE), title=CHANGE)
        self.site[f"{au.API}titles('{CHANGE}')"] = self.site[f"{au.API}titles('{ACT}')"]
        self.site[self.address("2023-05-20", CHANGE)] = book(section("This Act commences on 2 February 1998.", "2", "Commencement") + p("ActHead6", "Schedule 1—Amendments") + p("ItemHead", "1 After section 4") + p("Item", "Insert:") + section(NEW, "4B"))
        text = self.run_law("text", f"au/{CHANGE}")[1]
        self.assertIn("### sch-1-item-1 — Schedule 1, item 1: After section 4", text)
        self.assertNotIn("### 4b", text)
        self.assertNotIn("sch-1-4b", text)

    def test_what_a_reader_cannot_see_and_signs_that_break_a_quotation(self) -> None:
        self.versions(version("1998-02-02", None, ACT))
        words = 'A non\u2011metal hull weighs 10<span style="vertical-align:super">3</span> kg at most.<span style="font-weight:bold; display:none">Do not delete</span> <img src="a.png" alt="weight by length"/>'
        self.text("1998-02-02", FRONT + section(words) + table(("Item", "Fee"), ("1", "Dogs")) + p("Schedule", "Schedule—Forms") + p("subsection", "Form of a ticket for one voyage.") + p("NotesSection", "Notes to the Act") + p("EndNote", "The Act as shown here comprises Act No. 9."))
        text = self.run_law("text", self.act, "--article", "4B")[1]
        self.assertIn("A non-metal hull weighs 10^3 kg at most. [IMAGE weight by length: see the page]", text)
        self.assertIn("1 | Dogs", text)
        for other in ("Do not delete", "Form of a ticket", "comprises"):
            self.assertNotIn(other, text)

    def test_a_number_that_stands_twice(self) -> None:
        self.versions(version("1998-02-02", None, ACT))
        self.text("1998-02-02", FRONT + section(OLD) + section(NEW) + notes())
        self.assertIn("more than once", self.stops(EXIT_UPSTREAM, self.run_law, "text", self.act, "--article", "4B"))
        text = self.run_law("text", self.act)[1]
        self.assertIn("### 4b-no-2 — Section 4B", text)

    def test_a_file_is_never_unpacked_beyond_a_limit(self) -> None:
        with mock.patch.object(au, "MAX_FILE", 400):
            self.assertIn("no usable file", self.stops(EXIT_UPSTREAM, self.run_law, "text", self.act))
        with mock.patch.object(au, "MAX_ALL", 400):
            self.stops(EXIT_UPSTREAM, self.run_law, "text", self.act)

    # -- not found, and the site failing

    def test_a_provision_that_does_not_exist(self) -> None:
        self.assertIn("has no Section 77", self.stops(EXIT_NOT_FOUND, self.run_law, "text", self.act, "--article", "77"))
        self.stops(EXIT_NOT_FOUND, self.compare, "2022-01-01", article="77")
        self.stops(EXIT_USAGE, self.run_law, "text", self.act, "--article", "lifebuoys")

    def test_an_act_that_does_not_exist(self) -> None:
        self.versions(title="C2099A00001")
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "au/C2099A00001")

    def test_a_failing_site_is_never_not_found(self) -> None:
        listed, file = f"{au.API}versions?$filter=titleId eq '{ACT}'&$orderby=start&$top=100&$skip=0", self.address("2023-06-01")
        whole = self.site[file]
        for address, answer in ((listed, b"<html>Sorry</html>"), (listed, b"{}"), (listed, None), (file, b"<html>Sorry</html>"), (file, whole[: len(whole) // 2]), (file, book("<p>&nosuch;</p>"))):
            before = self.site.pop(address)
            if answer is not None:
                self.site[address] = answer
            self.stops(EXIT_UPSTREAM, self.run_law, "text", self.act, "--article", "4B")
            self.site[address] = before

    def test_another_version_than_the_one_asked_for(self) -> None:
        self.headers = {"content-disposition": "attachment; filename=C2023C00111VOL00.epub"}
        self.run_law("text", self.act, "--article", "4B")
        self.headers = {"content-disposition": "attachment; filename=C2024C00222.epub"}
        self.stops(EXIT_UPSTREAM, self.run_law, "text", self.act, "--article", "4B")

    # -- numbers and search

    def test_numbers_and_addresses(self) -> None:
        for said in (self.act, self.act.lower(), f"https://www.legislation.gov.au/{ACT}/2022-12-20/text", f"https://www.legislation.gov.au/{ACT}/latest/versions", f"legislation.gov.au/{ACT}".replace("leg", "https://leg", 1), f"https://www.legislation.gov.au/Details/{ACT}"):
            self.assertEqual((recognise(said).source, recognise(said).id), ("au", self.act), said)
        for other in (ACT, "au/12", "https://www.legislation.gov.uk/ukpga/2015/15", "https://www.legislation.nsw.gov.au/C2004A09998"):
            self.assertNotEqual(getattr(recognise(other), "source", ""), "au", other)
        self.assertIn(OLD, self.run_law("text", f"https://www.legislation.gov.au/{ACT}/2022-12-20/text", "--article", "4B")[1], "the day of an address counts")

    def test_the_number_of_one_version_leads_to_the_act(self) -> None:
        self.site[f"{au.API}versions?$filter=registerId eq 'C2023C00111'&$top=2"] = json.dumps({"value": [self.second]}).encode()
        self.assertIn(f"Use the act itself, {self.act}", self.stops(EXIT_USAGE, self.run_law, "text", "au/C2023C00111"))

    def test_search(self) -> None:
        def found(*rows: tuple[str, str, str, str]) -> bytes:
            return json.dumps({"value": [{"id": i, "name": n, "collection": c, "status": s} for i, n, c, s in rows]}).encode()

        base = f"{au.API}titles/search(criteria='and(text(%22ferries%22,name,contains),text(%22fees%22,name,contains),pointintime(Latest)"
        main, every = f"{base},type(Principal))')?$top=100", f"{base})')?$top=100"
        self.site[main] = found(("F2001L00009", "Ferries Fees Regulations 2001", "LegislativeInstrument", "InForce"), ("C1950A00003", "Ferries Fees Act 1950", "Act", "Repealed"), ("C2004A00004", "Ferries (Fees and Charges) Act 1999", "Act", "InForce"), ("C2015Q00007", "Ferries Fees Act 1990 (NI)", "ContinuedLaw", "InForce"))
        rows = self.search('ferries "fees"')
        self.assertEqual([r["id"] for r in rows], ["au/C2004A00004", "au/F2001L00009", "au/C1950A00003"])
        self.assertIn("(not in force: repealed)", rows[2]["title"])
        self.assertEqual(len(self.search("ferries fees", "--limit", "1")), 1)
        self.site[main], self.site[every] = found(), found(("C2023A00050", "Ferries Fees Amendment Act 2023", "Act", "InForce"))
        self.assertEqual(self.search("ferries fees")[0]["id"], "au/C2023A00050")
        self.site[every] = found()
        self.stops(EXIT_NOT_FOUND, self.search, "ferries fees")
        del self.site[every]
        self.stops(EXIT_UPSTREAM, self.search, "ferries fees")

    def test_the_laws_in_a_history_and_a_run_of_digits_that_is_none(self) -> None:
        self.assertEqual(au._cites("am Nos. 11 and 116, 1990; No 83, 2022"), {"11, 1990", "116, 1990", "83, 2022"})
        self.assertEqual(au._cites("am No. " + "0" * 60 + "x"), set())  # took hours when the pattern could split the digits in every way

    def test_no_file_is_written_beside_the_record(self) -> None:
        self.run_law("text", self.act, "--article", "4B")
        self.assertEqual({f.suffix for f in Path(self.dir / "sources").iterdir() if f.name != MANIFEST_LOCK}, {".md", ".jsonl"})


if __name__ == "__main__":
    unittest.main()
