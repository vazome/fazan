"""Laws of South Australia in the RTF of its site, on a small invented act: what a section said on each date, and what stops a wrong answer."""
from __future__ import annotations

import unittest
from unittest import mock

from fazan import au_states, au_states_sa
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM
from fazan.act import recognise
from fazan.applicable import gap_id
from fazan.au_states import LIMITS, NEVER
from fazan.au_states_files import began, covers
from fazan.au_states_sa import pieces
from fazan.passages import RULES
from fazan.rtf import paragraphs
from tests.country import CountryCase

OLD = "The keeper of a jetty must light one lantern for every forty metres of the jetty."
NEW = "The keeper of a jetty must light one lantern for every twenty metres of the jetty."
RULE = "Section 7 as amended applies only to a jetty built after the commencement of this Part."
SITE = "https://www.legislation.sa.gov.au"
FOLDER = f"{SITE}/_legislation-documents/lz/c/a/jetties-act-2010"
STYLES = {"parthead": (182, 32), "divisionhead": (185, 28), "clausehead": (177, 26), "group": (180, 26), "contentshead": (67, 32), "leghistoryhead": (266, 32), "historyhead": (77, 28)}
NAMES = {"parthead": "partheadlevel1", "divisionhead": "divisionheadlevel2", "clausehead": "clauseheadlevel3", "group": "clausegroupclauseheadlevel1", "contentshead": "contentshead", "leghistoryhead": "leghistoryheadlevel1", "historyhead": "historyhead2"}


def signs(text: str) -> str:
    """As the site writes them: a dash with a sign for old programs, that can stand on the next line."""
    return text.replace("—", "\\u8212 \r\n?").replace("\u00a0", "\\'a0").replace("•", "\\u8226 ?")


def p(text: str, style: str = "", bold: bool = False, size: int = 23) -> str:
    number, size = STYLES.get(style, (0, size))
    return f"\\pard\\plain{f'\\s{number}' if number else ''}\\f0\\fs{size}{'\\b' if bold or style else ''}\\cf0\\sb80 {{\\*\\bkmkstart A}}{signs(text)}\\par\r\n"


def row(*cells: str) -> str:
    return "\\trowd\\cellx567\r\n" + "".join(f"\\intbl\\pard\\intbl\\plain\\f0\\fs20 {signs(c)}\\cell\r\n" for c in cells) + "\\row\r\n"


def section(number: str, title: str, *lines: str) -> str:
    return p(f"{number}—{title}", "clausehead") + "".join(p(x) for x in lines)


def rtf(span: str, *body: str, began: str = "1.7.2010 (Gazette 24.6.2010 p499)", laws: tuple[tuple[str, ...], ...] = (), changes: tuple[tuple[str, ...], ...] = (), rules: str = "", assent: str = "10.6.2010") -> bytes:
    sheet = "".join(f"{{\\s{n}\\f0\\fs{size}\\b\\li567\\ri0\\fi-567 {NAMES[k]};}}\r\n" for k, (n, size) in STYLES.items())
    history = p("Legislative history", "leghistoryhead") + p("Principal Act and amendments", "historyhead") + row("Year", "No", "Title", "Assent", "Commencement")
    history += row("2010", "12", " Jetties Act\u00a02010", assent, began) + "".join(row(*x) for x in laws)
    history += p("Provisions amended", "historyhead") + row("Provision", "How varied", "Commencement") + "".join(row(*x) for x in changes)
    history += (p("Transitional etc provisions associated with Act or amendments", "historyhead") + rules if rules else "") + p("Historical versions", "historyhead") + row("1.7.2010", "", "")
    contents = p("Contents", "contentshead") + p("Part 1—Preliminary", size=28) + p("7\\tab Lanterns", size=22)
    return (
        f"{{\\rtf1\\uc1 \\deff0 {{\\fonttbl{{\\f0 Times;}}}}{{\\stylesheet\r\n{sheet}}}{{\\info{{\\title Jetties Act}}{{\\doccomm {span}}}}}\r\n"
        + p("South Australia", size=40) + p("Jetties Act\u00a02010", bold=True, size=40) + p("An Act to keep jetties lit; and for other purposes.") + contents
        + "".join(body) + history + "}"
    ).encode("latin-1")


CHANGED = {
    "laws": (("2023", "50", " Jetties (Lanterns) Amendment Act\u00a02023", "11.5.2023", "Pt 2 (s 4)—1.6.2023 (Gazette 25.5.2023 p10)"),),
    "changes": (("Pt 1", "", ""), ("s 7", "", ""), ("s 7(1)", "amended by 50/2023 s 4", "1.6.2023")),
    "rules": p("Jetties (Lanterns) Amendment Act\u00a02023, Sch 1", bold=True) + p("2—Transitional provision", "group") + p("principal Act means the Jetties Act\u00a02010;", bold=True) + p(RULE),
}


def page(*versions: tuple[str, str], current: bool = True, title: str = "Jetties Act\u00a02010", said: str = "", rtfs: bool = True) -> bytes:
    """versions: (what stands in brackets, the folder of its files), the newest first."""
    folders = ([("Current (Authorised)", "current")] if current else []) + [(f"Historical ({a}, Authorised)", b) for a, b in versions]
    rows = "".join(f'<tr><td>{a}</td><td><a href="{FOLDER}/{b}/2010.12.auth.pdf">Authorised</a>' + (f'<a href="{FOLDER}/{b}/2010.12.un.rtf">(1Mb)</a>' if rtfs else "") + "</td></tr>" for a, b in folders)
    return f"<html><head><meta charset='utf-8'></head><body><h1>{title}</h1><p>{said}</p><table>{rows}</table></body></html>".encode()


class SouthAustralia(CountryCase):
    module = au_states
    place = "au-sa"
    act = "au-sa/a/jetties-act-2010"
    article = "7"

    def setUp(self) -> None:
        super().setUp()
        self.page(page(("01 July 2010 - 31 May 2023", "2023.05.31_2010.07.01")))
        self.old(section("7", "Lanterns", f"\\tab (1)\\tab {OLD}"))
        self.new(section("7", "Lanterns", f"\\tab (1)\\tab {NEW}"), **CHANGED)

    def page(self, body: bytes) -> None:
        self.site[f"{SITE}/lz?path=/c/a/jetties-act-2010"] = body

    def old(self, *body: str, span: str = "1.7.2010 to 31.5.2023", **how: object) -> None:
        self.site[f"{FOLDER}/2023.05.31_2010.07.01/2010.12.un.rtf"] = rtf(span, p("Part 1—Preliminary", "parthead"), *body, **how)

    def new(self, *body: str, span: str = "1.6.2023", **how: object) -> None:
        self.site[f"{FOLDER}/current/2010.12.un.rtf"] = rtf(span, p("Part 1—Preliminary", "parthead"), *body, **how)

    def stops(self, code: int, *args: str, article: str | None = None) -> str:
        with self.assertRaises(SystemExit) as stop, mock.patch.object(au_states, "die", side_effect=au_states.die) as one, mock.patch.object(au_states_sa, "die", side_effect=au_states_sa.die) as two:
            self.compare(*args, article=article)
        self.assertEqual(stop.exception.code, code)
        return str(one.call_args or two.call_args)

    def gaps(self, record: dict[str, object]) -> str:
        self.assertIn(LIMITS, record["gaps"])
        return " ".join(g for g in record["gaps"] if g != LIMITS)

    def test_two_wordings_and_the_rule_that_the_site_reprints(self) -> None:
        record, text = self.compare("2022-01-01", "2024-01-01")
        self.assertEqual((record["decision"], record["article"], record["id"], record["jurisdiction"], record["official"]), ("choose", "Section 7", self.act, "au-sa", True))
        for words in (f"(1) {OLD}", f"(1) {NEW}", "### 7 — Section 7: Lanterns [text of the act since 20100701]", "[text of the act since 20230601]", "s 7(1) amended by 50/2023 s 4, 1.6.2023"):
            self.assertIn(words, text)
        rules = text.partition(RULES)[2]
        self.assertIn(RULE, rules)
        self.assertIn("principal Act means the Jetties Act 2010;", rules, "a definition in bold is not the name of the next act")
        self.assertEqual(record["changing_acts"], [{"id": "au-sa/no-50-of-2023", "rules": 1}])
        self.assertIn("NOT published under the Legislation Revision and Publication Act 2002", text)
        self.assertTrue(all(b.startswith(SITE) for b in self.asked))

    def test_an_answer_needs_the_words_of_its_day_and_the_rule(self) -> None:
        days = ("2022-01-01", "2024-01-01")
        record, _ = self.compare(*days)
        file = self.file(record)
        rest = f'"{RULE}" [rule]({file}#rule). ' + " ".join(f"This was not looked into [open point]({file}#{gap_id(g)})." for g in record["gaps"])
        self.assertEqual(self.check(f'It said "{OLD}" [s 7]({file}#day1). {rest}', *days), "passed ")
        self.assertIn("not of 20240101", self.check(f'It said "{OLD}" [s 7]({file}#day2). {rest}', *days))
        self.assertIn("not found word for word", self.check(f'It said "{OLD.replace("forty", "fifty")}" [s 7]({file}#day1). {rest}', *days))

    def test_a_rule_in_the_act_itself_is_no_rule_that_could_not_be_read(self) -> None:
        """The act that made the change was once told as unread, and stopped every answer."""
        self.new(section("7", "Lanterns", OLD.replace("forty", "ten")), p("Schedule 1—Transitional provisions—Jetties (Lanterns) Amendment Act 2023", bold=True, size=32), section("1", "Old jetties", RULE), **{**CHANGED, "rules": ""})
        record, text = self.compare("2022-01-01")
        self.assertEqual(record["changing_acts"], [{"id": self.act, "rules": 1}, {"id": "au-sa/no-50-of-2023", "rules": 0}])
        self.assertIn(RULE, text.partition(RULES)[2])
        self.assertNotIn("has none of it", self.gaps(record))

    def test_the_text_of_a_day(self) -> None:
        for day, words in (("2023-05-31", OLD), ("2023-06-01", NEW)):
            record, text = self.run_law("text", self.act, "--article", "7", "--as-of", day)
            self.assertIn(words, text, day)
            self.assertEqual((record["act_status"], record["unmerged_changes"], record["official"]), ("in_force", [], True))
        self.assertIn(NEW, self.run_law("text", self.act)[1])

    def test_the_site_is_asked_every_ten_seconds(self) -> None:
        paces = []
        with mock.patch.object(au_states, "cached_get", lambda url, **how: (paces.append(how["min_interval_s"]), self.get(url, **how))[1]):
            self.compare("2022-01-01")
        self.assertEqual(set(paces), {10.0})

    # -- sections that had not started

    STEPS = "1.7.2010 (Gazette 24.6.2010 p499) except ss 5, 7 & 9 to 12—1.7.2012 (Gazette 7.6.2012 p1)"

    def test_the_site_prints_a_section_before_it_started(self) -> None:
        self.new(section("7", "Lanterns", OLD), section("8", "Oil", "Oil must be clean."), began=self.STEPS)
        record, text = self.compare("2011-01-01", "2013-01-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "today": "in_force"})
        self.assertIn("it started on 20120701", text)
        self.assertNotIn(OLD, text.partition("## In force on 20130101")[0])
        self.old(section("7", "Lanterns", OLD), section("8", "Oil", "Oil must be clean."))
        self.assertEqual(self.compare("2011-01-01", article="8")[0]["decision"], "same")

    def test_an_open_start_blocks(self) -> None:
        self.new(section("7", "Lanterns", OLD), began="1.7.2010 except s 7(2)—1.7.2012")
        record, _ = self.compare("2011-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("began in steps", self.gaps(record))
        self.new(section("7", "Lanterns", OLD), began="1.7.2010 except s 7—uncommenced")
        self.assertEqual(self.compare("2011-01-01")[0]["act_status"], {"day1": "not_yet_in_force", "today": "not_yet_in_force"})

    def test_a_part_of_a_schedule_is_no_part_of_the_act(self) -> None:
        """ "Pt 1" under "Sch 1" once made every section of Part 1 look as if it had been written anew, and started, on that day."""
        laws = (("2011", "3", " Jetties Amendment Act 2011", "1.2.2011", "1.3.2011"),)
        self.new(section("7", "Lanterns", OLD), began=self.STEPS, laws=laws, changes=(("Sch 1", "", ""), ("Pt 1", "substituted by 3/2011 s 4", "1.3.2011")))
        self.assertEqual(self.compare("2011-06-01")[0]["act_status"]["day1"], "not_yet_in_force")
        self.new(section("7", "Lanterns", OLD), began=self.STEPS, laws=laws, changes=(("Pt 1", "substituted by 3/2011 s 4", "1.3.2011"),))
        self.assertEqual(self.compare("2011-06-01")[0]["act_status"]["day1"], "in_force")

    def test_nothing_of_the_act_has_started(self) -> None:
        self.page(page(said="This legislation has not come into operation."))
        record, text = self.compare("2024-01-01")
        self.assertEqual(set(record["act_status"].values()), {"not_yet_in_force"})
        self.assertNotIn(NEW, text)

    def test_lists_of_sections(self) -> None:
        listed = "ss 4, 5(1) & (2)(c), 6—9, 24(1)(a) & (c) & (2)—(5), 38, 63(7)—(10) and Sch (cl 1(1), 3(a), 11)"
        for key, how in (("4", "yes"), ("5", "part"), ("7", "yes"), ("10", "no"), ("11", "no"), ("2", "no"), ("24", "part"), ("30", "no"), ("38", "yes"), ("sch-0-3", "open")):
            self.assertEqual(covers(listed, key), how, key)
        self.assertEqual(covers("s. 13(2), 24(2)-(5), 38 and 56-61", "5"), "no", "(5) is a subsection")
        self.assertEqual((covers("Pt 2 (ss 3, 4)", "3"), covers("Pt 2 (ss 3, 4)", "5"), covers("Pt 2", "5")), ("yes", "no", "open"))
        self.assertEqual(pieces("1.3.2014 except ss 5 and 6—9.5.2015"), [(None, "20140301"), ("ss 5 and 6", "20150509")])
        self.assertEqual([began(pieces("s 71—7.2.2014 (Gazette 6.2.2014 p1); remainder of Act—uncommenced"), k) for k in ("71", "72")], ["20140207", NEVER])

    # -- repealed, inserted, missing

    def test_a_section_that_was_deleted_or_inserted(self) -> None:
        self.new(section("7A", "Bells", "A bell must hang on the jetty."), laws=CHANGED["laws"], changes=(("s 7", "deleted by 50/2023 s 4", "1.6.2023"), ("s 7A", "inserted by 50/2023 s 5", "1.6.2023")), rules=CHANGED["rules"])
        record, text = self.compare("2022-01-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.assertIn("s 7 deleted by 50/2023 s 4, 1.6.2023", text)
        self.assertEqual(self.compare("2022-01-01", article="7A")[0]["act_status"], {"day1": "not_yet_in_force", "today": "in_force"})

    def test_the_act_has_ended(self) -> None:
        self.page(page(("01 July 2010 - 31 May 2023", "2023.05.31_2010.07.01"), current=False, title="Jetties Act\u00a02010 [ceased]", said="Repealed on 1.6.2023 by Sch\u00a01 cl\u00a02 of Harbours Act 2023."))
        record, _ = self.compare("2022-01-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.assertIn("by Sch 1 cl 2 of Harbours Act 2023", self.gaps(record))

    def test_before_the_act(self) -> None:
        self.assertEqual(self.compare("2009-01-01")[0]["act_status"]["day1"], "not_yet_in_force")

    def test_what_is_not_there(self) -> None:
        self.assertIn("has no Section 99", self.stops(EXIT_NOT_FOUND, "2022-01-01", article="99"))
        self.page(b"<html><body><h1>Title Error</h1></body></html>")
        self.assertIn("has no a/jetties-act-2010", self.stops(EXIT_NOT_FOUND, "2022-01-01"))

    def test_a_version_that_is_a_pdf_only(self) -> None:
        self.page(page(("01 July 2010 - 31 May 2023", "2023.05.31_2010.07.01"), rtfs=False).replace(b"current/2010.12.auth.pdf", b"current/2010.12.un.rtf"))
        record, _ = self.compare("2022-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("only as a PDF", self.gaps(record))

    def test_a_file_of_other_days(self) -> None:
        self.old(section("7", "Lanterns", OLD), span="1.7.2010 to 31.5.2022")
        record, _ = self.compare("2022-01-01")
        self.assertEqual(record["act_status"]["day1"], "unknown")
        self.assertIn("other days", self.gaps(record))

    def test_the_site_fails(self) -> None:
        whole = self.site[f"{FOLDER}/current/2010.12.un.rtf"]
        for broken in (b"<html>busy</html>", whole[:-400]):
            self.site[f"{FOLDER}/current/2010.12.un.rtf"] = broken
            self.assertIn("no usable text", self.stops(EXIT_UPSTREAM, "2022-01-01"))
        self.page(b"<html><body>Please wait</body></html>")
        self.assertIn("without any version", self.stops(EXIT_UPSTREAM, "2022-01-01"))

    def test_a_change_that_waits_is_told(self) -> None:
        self.old(section("7", "Lanterns", OLD))
        self.new(section("7", "Lanterns", OLD), changes=(("s 7(1)", "amended by 9/2026 s 3", "uncommenced—not incorporated"),))
        record, _ = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "same")
        self.assertIn("Amendments not yet in force: s 7(1) amended by 9/2026 s 3", " ".join(record["notes"]))
        self.assertIn("not in force yet, so not in the text above", self.run_law("text", self.act, "--article", "7")[1])

    def test_schedules(self) -> None:
        self.new(section("7", "Lanterns", OLD), p("Schedule\u00a01—Fees", bold=True, size=32), section("2", "Payment", "Pay within ten days."), row("Lantern", "$5"))
        self.assertIn("Pay within ten days.\nLantern | $5", self.run_law("text", self.act, "--article", "Schedule 1 clause 2")[1])

    # -- the file, the number, the search

    def test_raised_figures(self) -> None:
        up = "{\\plain\\fs14\\up12 1\r\n}"
        self.new(section("7", "Lanterns", f"A keeper must not require{up} a fee.", f"The jetty covers 40 m{up.replace('1', '2').replace('up22', 'up12')}."))
        text = self.run_law("text", self.act, "--article", "7")[1]
        self.assertIn("must not require a fee.", text, "it points to a note")
        self.assertIn("40 m^2.", text)

    def test_a_file_that_is_cut_short_has_no_text(self) -> None:
        self.assertEqual(paragraphs(b"{\\rtf1 \\pard Words\\par"), [])
        self.assertEqual([x.text for x in paragraphs(b"{\\rtf1 {\\pict 00ff}{\\*\\x hidden}\\pard A\\'a0{\\v secret}b\\par}")], ["[IMAGE: see the page] A b"])

    def test_the_forms_of_the_number(self) -> None:
        for said in ("au-sa/a/childrens-jetties-act-2010", "https://www.legislation.sa.gov.au/lz?path=/c/a/childrens%20jetties%20act%202010", "https://www.legislation.sa.gov.au/lz?path=/c/a/children's jetties act 2010", "https://www.legislation.sa.gov.au/_legislation-documents/lz/c/a/childrens-jetties-act-2010/current/2010.12.un.rtf"):
            found = recognise(said)
            self.assertEqual((found.jurisdiction, found.id), ("au-sa", "au-sa/a/childrens-jetties-act-2010"), said)

    def test_search_reads_the_lists_by_letter(self) -> None:
        def listed(*rows: tuple[str, str, str]) -> bytes:
            return ("<html><body>resourceTitleAZ<table>" + "".join(f'<tr><td><a title="{SITE}/lz?path=/c/{path}">{title}</a>{over}</td></tr>' for path, title, over in rows) + "</table></body></html>").encode()

        where = SITE + "/legislation/{}/consolidated?collection=sagov~sp-legsa-search&{}meta_resourceVersionType=consolidated&meta_resourceTitleAZ=J"
        self.site[where.format("acts", "meta_resourceClass=act&")] = listed(("a/jetties%20act%201950", "Jetties Act 1950", "&nbsp;-&nbsp;Ceased"), ("a/jetties%20(fees)%20act%202010", "Jetties (Fees) Act 2010", ""), ("a/jam%20act%201901", "Jam Act 1901", ""))
        self.site[where.format("regulations-and-rules", "")] = listed(("r/jetties%20regulations%202011", "Jetties Regulations 2011", ""))
        self.assertEqual([(r["id"], r["title"]) for r in self.search("jetties")], [
            ("au-sa/a/jetties-fees-act-2010", "Jetties (Fees) Act 2010"), ("au-sa/r/jetties-regulations-2011", "Jetties Regulations 2011"), ("au-sa/a/jetties-act-1950", "Jetties Act 1950 (not in force: ceased)")])
        with self.assertRaises(SystemExit) as stop:
            self.search("jetties boats")
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM, "a list that did not come is no empty list")
        with self.assertRaises(SystemExit) as stop:
            self.search("jokes")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)


if __name__ == "__main__":
    unittest.main()
