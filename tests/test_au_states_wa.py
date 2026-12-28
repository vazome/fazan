"""Laws of Western Australia in the HTML of its site, on a small invented act: what a section said on each date, and what stops a wrong answer."""
from __future__ import annotations

import unittest
from unittest import mock

from fazan import au_states, au_states_wa
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM
from fazan.act import recognise
from fazan.applicable import gap_id
from fazan.au_states import LIMITS
from fazan.au_states_wa import pieces
from fazan.passages import RULES
from tests.country import CountryCase

OLD = "The keeper of a jetty must light one lantern for every forty metres of the jetty."
NEW = "The keeper of a jetty must light one lantern for every twenty metres of the jetty."
RULE = "Section 7, as in force before the commencement, applies to a jetty built before the commencement."
SITE = "https://www.legislation.wa.gov.au/legislation/statutes.nsf"
LIST = f"{SITE}/law_a77_currencies.html"


def p(kind: str, text: str) -> str:
    return f'<p class="{kind}-P"><span class="{kind}-H">{text}</span></p>'


def section(number: str, title: str, *lines: str, note: str = "", y: str = "") -> str:
    """The site drops the space behind each number."""
    head = p(f"{y}Heading5", f'<a name="_Toc1"/><span class="CharSectno-H">{number}</span>.{title}<aml:annotation aml:id="15"/> ')
    return head + "".join(p(f"{y}Subsection", x) for x in lines) + (p(f"{y}Footnotesection", f"[{note}]") if note else "")


def table(*rows: tuple[str, ...]) -> str:
    return '<table class="nTable">' + "".join("<tr>" + "".join(f"<td>{p('nTable', c)}</td>" for c in r) + "</tr>" for r in rows) + "</table>"


def html(suffix: str, *body: str, laws: tuple[tuple[str, ...], ...] = (), after: str = "", assent: str = "10 Jun 2010") -> bytes:
    own = ("Jetties Act 2010", "12 of 2010", assent, "s. 1 and 2: 10 Jun 2010 (see s. 2(a));Act other than s. 1 and 2: 1 Jul 2010 (see s. 2(b))")
    notes = p("nHeading2", "Notes") + p("nHeading3", "Compilation table") + table(("Short title", "Number and year", "Assent", "Commencement"), own, *laws) + after
    return (
        f"<html><head><meta charset='utf-8'><title>Jetties Act 2010 {suffix} Xml</title></head><body><div>" + p("WA", "Western Australia") + p("TOC8", "7.\tLanterns\t3")
        + p("LongTitle", "An Act to keep jetties lit.") + p("Heading2", "Part 1 — Lights") + "".join(body) + notes + p("nHeading2", "Defined terms") + p("DefinedTerms", "jetty\t3") + "</div></body></html>"
    ).encode()


def versions(*rows: tuple[str, str, str, str], title: str = "Jetties Act 2010") -> bytes:
    """(first day, last day, mark, number of the file)"""
    told = "".join(f"<tr><td>{title}</td><td>{a}</td><td>{b}</td><td>{c}</td><td><a href='RedirectURL?OpenAgent&amp;query=mrdoc_{n}.pdf'>PDF</a></td><td><a href='RedirectURL?OpenAgent&amp;query=mrdoc_{n}.htm'>HTML</a></td></tr>" for a, b, c, n in rows)
    return f"<html><body><h1>Western Australian Legislation</h1><table><tr><th>Currency start</th></tr>{told}</table></body></html>".encode()


AMENDING = ("Jetties Amendment Act 2023 Pt. 2", "50 of 2023", "11 May 2023", "1 Jun 2023 (see s. 2(b) and SL 2023/80 cl. 2)")
CHANGED = "Section 7 amended: No. 50 of 2023 s. 4."


class WesternAustralia(CountryCase):
    module = au_states
    place = "au-wa"
    act = "au-wa/a77"
    article = "7"

    def setUp(self) -> None:
        super().setUp()
        self.site[LIST] = versions(("1 Jun 2023", "Current", "00-b0-00", "2"), ("1 Jul 2010", "31 May 2023", "00-a0-01", "1"))
        self.file("1", html("00-a0-01", section("7", "Lanterns", f"(1){OLD}")))
        self.file("2", html("00-b0-00", section("7", "Lanterns", f"(1){NEW}", note=CHANGED), laws=(AMENDING,)))
        self.site[f"{SITE}/aspassed_2023.html"] = "<html><body>Western Australian Legislation<table><tr><td>050</td><td>Jetties Amendment Act 2023</td><td><a href='RedirectURL?OpenAgent&amp;query=mrdoc_9.htm'>HTML</a></td></tr></table></body></html>".encode()
        self.file("9", html("00-00-00", section("2", "Commencement", "This Act comes into operation on a day fixed by proclamation."), section("4", "Section 7 amended", "In section 7 delete “forty” and insert:"), p("zSubsection", "twenty"), section("9", "Transitional provision for old jetties", RULE)))

    def file(self, number: str, body: bytes) -> None:
        self.site[f"{SITE}/RedirectURL?OpenAgent&query=mrdoc_{number}.htm"] = body

    def stops(self, code: int, *args: str, article: str | None = None) -> str:
        with self.assertRaises(SystemExit) as stop, mock.patch.object(au_states, "die", side_effect=au_states.die) as one, mock.patch.object(au_states_wa, "die", side_effect=au_states_wa.die) as two:
            self.compare(*args, article=article)
        self.assertEqual(stop.exception.code, code)
        return str(one.call_args or two.call_args)

    def gaps(self, record: dict[str, object]) -> str:
        self.assertIn(LIMITS, record["gaps"])
        return " ".join(g for g in record["gaps"] if g != LIMITS)

    def test_two_wordings_and_the_rule_of_the_act_that_made_the_change(self) -> None:
        record, text = self.compare("2022-01-01", "2024-01-01")
        self.assertEqual((record["decision"], record["article"], record["id"], record["jurisdiction"], record["official"]), ("choose", "Section 7", self.act, "au-wa", True))
        for words in (f"(1) {OLD}", f"(1) {NEW}", "### 7 — Section 7: Lanterns [text of the act since 20100701]", "[text of the act since 20230601]", f"[{CHANGED}]", "The PDF is the official version"):
            self.assertIn(words, text)
        self.assertIn(RULE, text.partition(RULES)[2])
        self.assertEqual(record["changing_acts"], [{"id": "au-wa/no-50-of-2023", "rules": 1}])

    def test_an_answer_needs_the_words_of_its_day_and_the_rule(self) -> None:
        days = ("2022-01-01", "2024-01-01")
        record, _ = self.compare(*days)
        file = self.file_of(record)
        rest = f'"{RULE}" [rule]({file}#rule). ' + " ".join(f"This was not looked into [open point]({file}#{gap_id(g)})." for g in record["gaps"])
        self.assertEqual(self.check(f'It said "{OLD}" [s 7]({file}#day1). {rest}', *days), "passed ")
        self.assertIn("not of 20240101", self.check(f'It said "{OLD}" [s 7]({file}#day2). {rest}', *days))
        self.assertIn("not found word for word", self.check(f'It said "{OLD.replace("forty", "fifty")}" [s 7]({file}#day1). {rest}', *days))

    def file_of(self, record: dict[str, object]) -> str:
        return CountryCase.file(self, record)

    def test_the_text_of_a_day(self) -> None:
        for day, words in (("2023-05-31", OLD), ("2023-06-01", NEW)):
            record, text = self.run_law("text", self.act, "--article", "7", "--as-of", day)
            self.assertIn(words, text, day)
            self.assertEqual((record["act_status"], record["unmerged_changes"], record["official"]), ("in_force", [], True))
        self.assertIn(NEW, self.run_law("text", self.act)[1])

    def test_a_rule_in_the_act_itself(self) -> None:
        own = p("Heading3", "Division 2 — Transitional provisions relating to Jetties Amendment Act 2023") + p("Footnoteheading", "[Heading inserted: No. 50 of 2023 s. 6.]") + section("20", "Old jetties", RULE)
        self.file("2", html("00-b0-00", section("7", "Lanterns", NEW, note=CHANGED), own, laws=(AMENDING,)))
        self.file("9", html("00-00-00", section("4", "Section 7 amended", "In section 7 delete “forty”.")))
        record, text = self.compare("2022-01-01")
        self.assertEqual(record["changing_acts"], [{"id": self.act, "rules": 1}, {"id": "au-wa/no-50-of-2023", "rules": 0}])
        self.assertIn(RULE, text.partition(RULES)[2])

    def test_the_words_that_say_what_a_rule_covers_are_kept(self) -> None:
        """They were once left out as being about another section, since they named one."""
        scope = "(2)This section applies to a jetty in use, other than a jetty to which section 19 applies."
        lines = ("(1)In this section — commencement means the day on which section 4 of the Jetties Amendment Act 2023 comes into operation.", scope, "(3)Section 7 applies to the jetty from the commencement.", "(4)Section 12 does not apply to boats.")
        own = p("Heading3", "Division 2 — Transitional provisions relating to Jetties Amendment Act 2023") + section("20", "Old jetties", *lines, note="Section 20 inserted: No. 50 of 2023 s. 6.")
        self.file("2", html("00-b0-00", section("7", "Lanterns", NEW, note=CHANGED), own, laws=(AMENDING,)))
        rules = self.compare("2022-01-01")[1].partition(RULES)[2]
        for words in ("(1) In this section", scope[3:], "(3) Section 7 applies"):
            self.assertIn(words, rules)
        self.assertNotIn("boats", rules)

    def test_a_rule_about_another_law_is_only_named(self) -> None:
        """An act that changed many laws: its rules on taxis were once printed as rules on the Criminal Code."""
        taxis = p("Heading2", "Part 9 — Transitional provisions") + section("90", "Taxi plates", "A taxi plate stays valid.")
        jetties = p("Heading2", "Part 2 — Jetties Act 2010 amended") + section("9", "Transitional provision", "The amendments apply to new lanterns.")
        self.site[f"{SITE}/aspassed_2023.html"] = self.site[f"{SITE}/aspassed_2023.html"].replace(b"Jetties Amendment", b"Harbours and Taxis")
        self.file("9", html("00-00-00", jetties, taxis))
        record, text = self.compare("2022-01-01")
        self.assertIn("The amendments apply to new lanterns.", text)
        self.assertNotIn("A taxi plate stays valid.", text)
        self.assertIn("Section 90 (Taxi plates)", self.gaps(record))

    def test_the_notes_can_hold_the_rule(self) -> None:
        after = p("nHeading3", "Other notes") + p("nNote", "1The Jetties Amendment Act 2023 s. 9 reads as follows:") + p("nzHeading5", "9.Old jetties") + p("nzSubsection", RULE) + p("nNote", "2Repealed.")
        self.file("2", html("00-b0-00", section("7", "Lanterns", NEW, note=CHANGED), laws=(AMENDING,), after=after))
        self.assertIn(RULE, self.compare("2022-01-01")[1].partition(RULES)[2])

    def test_an_act_that_made_the_change_and_cannot_be_read(self) -> None:
        self.site[f"{SITE}/aspassed_2023.html"] = b"<html><body>Western Australian Legislation</body></html>"
        record, _ = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("no-50-of-2023 changed this provision", self.gaps(record))

    def test_what_has_not_started_is_left_out_by_the_site(self) -> None:
        for told, article in (("[7.Has not come into operation.]", "7"), ("[7-9.Have not come into operation.]", "8")):
            self.file("1", html("00-a0-01", section("6", "Oil", "Oil must be clean."), p("Ednotesection", told)))
            self.file("2", html("00-b0-00", section(article, "Lanterns", NEW)))
            record, text = self.compare("2022-01-01", article=article)
            self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "today": "in_force"}, told)
            self.assertIn("the site marks it as not started", text)
        self.file("1", html("00-a0-01", section("6", "Oil", "Oil must be clean."), p("Ednotepart", "[Parts 2-7 have not come into operation.]")))
        self.assertEqual(self.compare("2022-01-01", article="8")[0]["act_status"]["day1"], "not_yet_in_force")
        self.assertIn("Parts 2-7", self.run_law("text", self.act, "--as-of", "2022-01-01")[1])

    def test_a_section_that_was_deleted(self) -> None:
        self.file("2", html("00-b0-00", section("6", "Oil", "Oil must be clean."), p("Ednotesection", "[7.Deleted: No. 50 of 2023 s. 4.]"), laws=(AMENDING,)))
        record, text = self.compare("2022-01-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.assertIn("[7. Deleted: No. 50 of 2023 s. 4.]", text)
        self.assertEqual(record["changing_acts"], [{"id": "au-wa/no-50-of-2023", "rules": 1}])

    def test_a_note_on_a_subsection_is_no_text(self) -> None:
        self.file("2", html("00-b0-00", section("7", "Lanterns", f"(1){NEW}"), p("Ednotesubsection", "[(2)deleted]"), p("Subsection", "(3)Oil must be clean.")))
        text = self.run_law("text", self.act, "--article", "7")[1]
        self.assertIn(f"(1) {NEW}\n(3) Oil must be clean.\n> [legislation.wa.gov.au note, not law] [(2)deleted]", text)

    def test_the_act_has_ended(self) -> None:
        self.site[LIST] = versions(("1 Jun 2023", "Repealed", "00-b0-00", "2"), ("1 Jul 2010", "31 May 2023", "00-a0-01", "1"))
        record, text = self.compare("2022-01-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.assertNotIn(NEW, text)
        self.site[LIST] = versions(("1 Jun 2023", "Repealed", "00-b0-00", "2"))
        self.assertIn("only as it was when it ended", self.stops(EXIT_UPSTREAM, "2022-01-01"))

    def test_before_the_texts_of_the_site(self) -> None:
        self.assertEqual(self.compare("2009-01-01")[0]["act_status"]["day1"], "not_yet_in_force")
        self.assertEqual(self.compare("2010-06-20")[0]["decision"], "incomplete", "the act was made on 10 June, and no version is of this day")

    def test_what_is_not_there(self) -> None:
        self.assertIn("has no Section 99", self.stops(EXIT_NOT_FOUND, "2022-01-01", article="99"))
        self.site[LIST] = versions()
        self.assertIn("has no a77", self.stops(EXIT_NOT_FOUND, "2022-01-01"), "the site answers for a wrong number with an empty page")

    def test_the_site_fails(self) -> None:
        self.file("2", b"<html><body>busy</body></html>")
        self.assertIn("no usable text", self.stops(EXIT_UPSTREAM, "2022-01-01"))
        self.site[LIST] = b"<html><body>Please wait</body></html>"
        self.assertIn("no usable answer", self.stops(EXIT_UPSTREAM, "2022-01-01"))

    def test_a_file_of_another_version(self) -> None:
        self.file("1", html("00-c0-00", section("7", "Lanterns", OLD)))
        record, _ = self.compare("2022-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("another version", self.gaps(record))

    def test_raised_figures(self) -> None:
        up = '<span style="position: relative; top: -0.4em; font-size: 1em;"><span style="font-size:smaller;">{}</span></span>'
        self.file("2", html("00-b0-00", section("7", "Lanterns", f"The jetties of certain Acts{up.format(' 1')} cover 40 m{up.format('2')}.")))
        self.assertIn("The jetties of certain Acts cover 40 m^2.", self.run_law("text", self.act, "--article", "7")[1])

    def test_schedules_and_tables(self) -> None:
        self.file("2", html("00-b0-00", section("7", "Lanterns", NEW), p("yScheduleHeading", "Schedule 1 — Fees"), section("2", "Payment", "Pay within ten days.", y="y"), "<table><tr><td><p class='yTable-P'>Lantern</p></td><td><p class='yTable-P'>$5</p></td></tr></table>"))
        self.assertIn("Pay within ten days.\nLantern | $5", self.run_law("text", self.act, "--article", "Schedule 1 clause 2")[1])

    def test_when_the_parts_of_an_act_began(self) -> None:
        self.assertEqual(pieces("s. 1 and 2: 1 Dec 2016 (see s. 2(a));Act other than s. 1 and 2: 3 Jul 2017 (see s. 2(b) and Gazette 30 Jun 2017 p. 3551-2)"), [("s. 1 and 2", "20161201"), (None, "20170703")])
        self.assertEqual(pieces("To be proclaimed (see s. 2(b))"), [])

    def test_the_forms_of_the_number(self) -> None:
        for said in ("au-wa/a77", "AU-WA/A77", f"{SITE}/law_a77.html", LIST, f"{SITE}/law_a77.html&view=consolidated"):
            found = recognise(said)
            self.assertEqual((found.jurisdiction, found.id), ("au-wa", "au-wa/a77"), said)

    def test_search(self) -> None:
        where = SITE + "/Website?OpenNavigator&query=ASSearch&acts=y&subs=y&searchtype=Title&if=y&nif=y&exactphrase=&allwords={}&anywords=&woutwords=&pdfsearchstring=&day=25&month=12&year=2026"
        rows = "".join(f"<tr><td><a href='law_{n}.html&amp;view=consolidated'>{t}</a></td></tr>" for n, t in (("s5", "Jetties Regulations 2011"), ("a78", "Jetties (Lanterns and Fees) Act 1950"), ("a77", "Jetties Act 2010")))
        self.site[where.format("%22jetties%22")] = f"<html><body><table>{rows}</table>FTSearch: x</body></html>".encode()
        self.assertEqual([r["id"] for r in self.search("jetties")], ["au-wa/a77", "au-wa/a78", "au-wa/s5"])
        self.site[where.format("%22jokes%22%20and%20%22jetties%22")] = b"<html><body>FTSearch: x</body></html>"
        for words, code in (("jokes and jetties", EXIT_NOT_FOUND), ("boats", EXIT_UPSTREAM)):
            with self.assertRaises(SystemExit) as stop:
                self.search(words)
            self.assertEqual(stop.exception.code, code)


if __name__ == "__main__":
    unittest.main()
