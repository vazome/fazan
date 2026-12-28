"""Law of Gibraltar, on a small invented act: its page, and its PDFs as the text that pdftotext makes of them."""
from __future__ import annotations

import unittest
from unittest import mock

from fazan import gi
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from tests.country import CountryCase

ACT = "gi/bicycle-hire-act-2010-9901"
PAGE = f"{gi.SITE}legislations/bicycle-hire-act-2010-9901"
CHANGE = f"{gi.SITE}legislations/bicycle-hire-amendment-act-2020-9950"
FILES = f"{gi.SITE}uploads/legislations/bicycles/2010-91/"
OLD = "The owner must give a helmet to the hirer."
NEW = "The owner must give a helmet and a lamp to the hirer."
RULE = "This Act applies only to contracts made on or after 1 April 2020."
FOOT = "\n\n                 © Government of Gibraltar (www.gibraltarlaws.gov.gi)\n\n                                          Page {} of 9\n\f"
TOP = "  2010-91                                  Bicycle Hire\n"
START = "     Act. No. 2010-91                        Commencement (LN.2010/301)              1.6.20101\n"
TABLE = """
      Amending                               Relevant current                             Commencement
      enactments                               provisions                                     date

    Act. 1999-01        s. 9
          2020-50       ss. 2(1), 4A,
                          5                                                                  1.4.2020
"""


def sheet(two: str, *, start: str = START, table: str = "", more: str = "", listed: str = "", last: str = "") -> bytes:
    """The text of a PDF."""
    return ("%PDF" + f"""                                 Bicycle Hire Act 2010

     Principal Act

{start}                                                                Assent               3.5.2010
{table}
{FOOT.format(1)}{TOP}                              ARRANGEMENT OF SECTIONS

Section

                                           PART 1
                                          Preliminary

1.       Title.
2.       Helmets.
3.       Repealed.
{listed}5.       Deposits and other payments that the owner
         may ask for.

                                         SCHEDULE 1
{FOOT.format(2)}{TOP}
                                           PART 1
                                          Preliminary

Title.

1. This Act may be cited as the Bicycle Hire Act 2010.

Helmets.
2.(1) {two}

 (2) A hirer who loses a helmet pays for it, and the owner may keep the

{FOOT.format(3)}{TOP}
deposit for that purpose, but not more than half of it–

       (a) in the first week; or

       (b) later.

3. Repealed.
{more}
                                         PART 2
                                         Payments

Deposits and other payments that the owner may ask for.

5. The owner may ask for a deposit.
{last}
                                         SCHEDULE 1

                                                      (Section 5)

1. The deposit is 20 pounds.
""").encode()


FIRST = sheet(OLD)
SECOND = sheet(NEW, table=TABLE, listed="4A.      Lamps.\n", more="\nLamps.\n\n4A. The lamp must be white.\n")
AMENDING = f"""%PDF           FIRST SUPPLEMENT TO THE GIBRALTAR GAZETTE

AN ACT to amend the Bicycle Hire Act 2010. ENACTED by the Legislature of Gibraltar and so on, so that this page has more than forty words, as every page of the Gazette has them.

Title.

1. This Act may be cited as the Bicycle Hire (Amendment) Act 2020.

Commencement.

2.(1) {RULE}
Amendment of section 2.

3. In section 2(1) after “helmet” insert “and a lamp”.
""".encode()


def page(*versions: str, name: str = "Bicycle Hire Act 2010", note: str = "", changing: str = "") -> bytes:
    """The page of an act; the versions are written 01-04-2020, the newest last."""
    frame = '<iframe {}="https://www.gibraltarlaws.gov.gi/assets/vendor/viewerjs/?zoom=page-width#../../../uploads/legislations/bicycles/2010-91/{}.pdf"></iframe>'.format
    boxes = "".join(f'<div id="modalVersion{n}" class="law-modal"><a href="{PAGE}/version/{v}">View</a><h5>This version is out of date</h5>{frame("data-pdf", v)}</div>' for n, v in enumerate(versions))
    return (
        f'<html><body><div id="legislationContent"><button><i></i> {name} <span>Current Version</span></button></div><div id="legislation-content">{note}{frame("src", versions[-1])}</div>'
        f'<div id="connected-legislation">{changing}</div>{boxes}</body></html>'
    ).encode()


CHANGING = f'<div class="tr"><div><p>2020-50</p></div><div><p>Bicycle Hire (Amendment) Act 2020</p></div><div><p>Amendment</p></div><div><p>12 Mar 2020</p></div><div><a href="{CHANGE}">View</a></div></div>'


class Gibraltar(CountryCase):
    module, act, article = gi, ACT, "2"

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch("fazan._law.pdftotext", lambda source, *options, body=None: (body.decode()[4:], ""))
        patch.start()
        self.addCleanup(patch.stop)
        self.versions("15-05-2010", "01-04-2020", changing=CHANGING)
        self.site[f"{FILES}15-05-2010.pdf"], self.site[f"{FILES}01-04-2020.pdf"] = FIRST, SECOND
        self.site[CHANGE] = page("12-03-2020", name="Bicycle Hire (Amendment) Act 2020")
        self.site[f"{FILES}12-03-2020.pdf"] = AMENDING

    def versions(self, *days: str, **how: str) -> None:
        self.site[PAGE] = page(*days, **how)

    def stops(self, code: int, *args: str) -> None:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code, args)

    def state(self, *days: str, article: str = "2") -> list[str]:
        return list(self.compare(*days, article=article)[0]["act_status"].values())

    def test_two_wordings_and_the_rule_of_the_changing_act(self) -> None:
        days = ("2015-01-01", "2021-01-01")
        record, text = self.compare(*days)
        self.assertEqual((record["decision"], record["gaps"], record["article"]), ("choose", [], "Section 2"))
        self.assertIn("## gi/bicycle-hire-amendment-act-2020-9950: Bicycle Hire (Amendment) Act 2020", text)
        self.assertIn(RULE, text)
        file = self.file(record)
        answer = f"“{{}}” [Section 2]({file}#day{{}}). “{RULE}” [rule]({file}#rule)."
        self.assertTrue(self.check(answer.format(OLD, 1), *days).startswith("passed"), self.check(answer.format(OLD, 1), *days))
        self.assertTrue(self.check(answer.format(NEW, 2), *days).startswith("passed"))
        self.assertIn("blocked", self.check(answer.format(OLD, 2), *days))
        self.assertIn("not found word for word", self.check(answer.format(OLD.replace("helmet", "vest"), 1), *days))

    def test_the_first_and_the_last_day_of_a_wording(self) -> None:
        for day, words in (("20200331", OLD), ("20200401", NEW)):
            self.assertIn(words, self.run_law("text", ACT, "--article", "s. 2(1)", "--as-of", day)[1])

    def test_an_old_text_that_already_holds_a_later_change_proves_nothing(self) -> None:
        self.site[f"{FILES}15-05-2010.pdf"] = SECOND
        record, _ = self.compare("2015-01-01", "2021-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("already holds a change of 2020-04-01", " ".join(record["gaps"]))
        self.assertEqual(self.compare("2015-01-01", article="1")[0]["decision"], "same", "the change is not about section 1")

    def test_the_act_starts_on_the_day_of_the_table_and_not_of_the_version(self) -> None:
        # The first text is of 15 May 2010, and the act started on 1 June 2010.
        self.assertEqual(self.state("2010-05-20", "2010-06-01"), ["not_yet_in_force", "in_force", "in_force"])
        self.assertIn("the act started on 20100601", self.compare("2010-05-20", "2010-06-01")[1])
        self.assertEqual(self.state("2010-05-01", "2010-06-01")[0], "not_yet_in_force")

    def test_an_act_that_has_not_started(self) -> None:
        self.versions("15-05-2010")
        self.site[f"{FILES}15-05-2010.pdf"] = sheet(OLD, start="     Act. No. 2010-91                        Commencement              Not In Force\n")
        self.assertEqual(self.state("2015-01-01"), ["not_yet_in_force"] * 2)
        self.assertIn("the act has no day of its start yet", self.compare("2015-01-01")[1])

    def test_sections_that_start_later_than_the_others(self) -> None:
        self.versions("15-05-2010")
        stages = """     Act. No. 2010-91                        Commencement (ss. 1, 3)              1.6.2010
                               Notice of Commencement (LN.2011/129)
                       (s. 2, Sch.1 Paras. 15-16)              25.6.2011
                               Notice of Commencement (LN.2012/148)
                                        (All other remaining provisions)              15.7.2012
"""
        self.site[f"{FILES}15-05-2010.pdf"] = sheet(OLD, start=stages)
        self.assertEqual(self.state("2011-06-24", "2011-06-25"), ["not_yet_in_force", "in_force", "in_force"])
        self.assertEqual(self.state("2012-07-14", "2012-07-15", article="5"), ["not_yet_in_force", "in_force", "in_force"])
        self.site[f"{FILES}15-05-2010.pdf"] = sheet(OLD, start="     Act. No. 2010-91              Notice of Commencement (LN.2026/064)\n                          (All except – ss.2- 3)         1.6.2010\n")
        self.assertEqual(self.state("2011-01-01"), ["not_yet_in_force"] * 2)
        self.assertEqual(self.state("2011-01-01", article="5"), ["in_force"] * 2)

    def test_a_start_that_was_not_understood_blocks(self) -> None:
        self.versions("15-05-2010")
        self.site[f"{FILES}15-05-2010.pdf"] = sheet(OLD, start="     Act. No. 2010-91              Commencement (Part 1 for hotels)         1.6.2010\n")
        self.assertEqual(self.compare("2011-01-01")[0]["decision"], "incomplete")

    def test_a_change_without_a_version_blocks_the_days_after_it(self) -> None:
        self.site[f"{FILES}01-04-2020.pdf"] = sheet(NEW, table=TABLE.replace("    Act. 1999-01        s. 9\n", "    Act. 2015-07        s. 5                       2.3.2015\n"))
        self.assertEqual(self.state("2015-03-01", "2015-03-02"), ["in_force", "unknown", "in_force"])
        self.assertEqual(self.compare("2015-03-01", "2015-03-02")[0]["decision"], "incomplete")
        self.stops(EXIT_UPSTREAM, "text", ACT, "--article", "2", "--as-of", "20160101")

    def test_a_change_without_a_day_blocks_the_sections_it_names(self) -> None:
        self.site[f"{FILES}01-04-2020.pdf"] = sheet(NEW, table=TABLE + "          2024-02       s. 2(2)\n")
        self.assertEqual(self.compare("2021-01-01")[0]["decision"], "incomplete")
        self.assertNotEqual(self.compare("2021-01-01", article="5")[0]["decision"], "incomplete")

    def test_a_repealed_act_has_no_known_end(self) -> None:
        self.versions("15-05-2010", "01-04-2020", note="<p>REPEALED</p>")
        record, _ = self.compare("2015-01-01", "2021-01-01")
        self.assertEqual(list(record["act_status"].values()), ["in_force", "unknown", "unknown"])
        self.assertEqual(record["decision"], "incomplete")

    def test_an_act_older_than_the_first_text(self) -> None:
        self.versions("31-12-1984", "01-04-2020")
        self.site[f"{FILES}31-12-1984.pdf"] = FIRST
        self.site[f"{FILES}01-04-2020.pdf"] = SECOND.replace(b"1.6.20101", b"1.5.1954").replace(b"3.5.2010", b"3.12.1953")
        self.assertEqual(self.state("1953-01-01", "1970-01-01", "1990-01-01"), ["not_yet_in_force", "unknown", "in_force", "in_force"])
        self.assertIn("text of the act on 19900101", self.compare("1990-01-01")[1])

    def test_repealed_later_and_missing_sections(self) -> None:
        self.assertEqual(self.state("2015-01-01", article="3"), ["not_in_force"] * 2)
        self.assertEqual(self.state("2015-01-01", "2021-01-01", article="4A"), ["not_in_force", "in_force", "in_force"])
        self.stops(EXIT_NOT_FOUND, "text", ACT, "--article", "77")
        # The list at the start names a section that the program does not find: that is no proof that it is gone.
        self.site[f"{FILES}01-04-2020.pdf"] = sheet(NEW, table=TABLE, listed="4B.      Bells.\n")
        self.assertEqual(self.compare("2021-01-01", article="4B")[0]["decision"], "incomplete")

    def test_a_page_break_a_schedule_and_the_titles(self) -> None:
        text = self.run_law("text", ACT, "--as-of", "20210101")[1]
        self.assertIn("the owner may keep the deposit for that purpose, but not more than half of it–\n(a) in the first week; or\n(b) later.\n", text)
        self.assertIn("### s-5 — Section 5: Deposits and other payments that the owner may ask for [", text)
        self.assertIn("### s-2 — Section 2: Helmets [", text)
        for noise in ("Page 3", "© Government", "2010-91  "):
            self.assertNotIn(noise, text.split("---", 1)[1])
        self.assertIn("20 pounds", self.run_law("text", ACT, "--article", "Schedule 1", "--as-of", "20210101")[1])

    def test_what_the_table_names(self) -> None:
        self.assertEqual(gi.named("ss. 2(1), (3), 52A-52G, 65D & Schs. 2-3"), [("2", "2"), ("52A", "52G"), ("65D", "65D"), ("sch2", "sch3")])
        self.assertIsNone(gi.named("Long title"))
        spans = gi.named("ss. 52A-52G, Sch. 3") or []
        self.assertEqual([gi.covers(spans, k) for k in ("52", "52A", "52F", "52H", "3", "sch3", "sch4")], [False, True, True, False, False, True, False])

    def test_regulations_have_their_own_table(self) -> None:
        text = """  2010-91                       Bicycle Hire
Subsidiary Legislation made under s.5.

                    Bicycle Hire Regulations 2012

                                      LN.2012/106
                                                           Commencement              14.7.2012
\f  2010-91                       Bicycle Hire
  2012/106                  Bicycle Hire Regulations 2012

                       ARRANGEMENT OF REGULATIONS

Regulation

1.   Title.
\f  2010-91                       Bicycle Hire
  2012/106                  Bicycle Hire Regulations 2012

Title.

1. These are the Regulations.
"""
        self.assertEqual(gi.head_of(text).starts, (("", "20120714"),))
        self.assertEqual([(u.label, u.title, u.lines) for u in gi.units_of(text) if u.key], [("Regulation 1", "Title", ("These are the Regulations.",))])

    def test_what_failed(self) -> None:
        self.stops(EXIT_NOT_FOUND, "text", "gi/nothing-act-1")
        self.stops(EXIT_USAGE, "text", "Employment Act")
        self.stops(EXIT_USAGE, "text", ACT, "--as-of", "20270101")
        self.site[f"{FILES}01-04-2020.pdf"] = b"<html>busy</html>"
        self.stops(EXIT_UPSTREAM, "text", ACT, "--article", "2")
        self.site[f"{FILES}01-04-2020.pdf"] = b"%PDF"
        self.stops(EXIT_UPSTREAM, "text", ACT, "--article", "2")
        self.site[PAGE] = b"<html>busy</html>"
        self.stops(EXIT_UPSTREAM, "text", ACT, "--article", "2")

    def test_search(self) -> None:
        row = lambda slug, title, number, kind: f'<div class="tr" data-href="{gi.SITE}legislations/{slug}"><div class="td"><h6>NUMBER</h6><p>{number}</p></div><div class="td"><h6>TITLE</h6><p>{title}</p></div><div class="td"><h6>TYPE</h6><p>{kind}</p></div></div>'  # noqa: E731
        rows = row("bicycle-act-1", "Bicycle (Hire) Act", "1950-01", "Repealed") + row("bicycle-hire-act-2010-9901", "Bicycle Hire Act 2010", "2010-91", "Act") + row("bicycles-2", "Bicycle Parking Act", "2011-01", "Act")
        with mock.patch.object(gi, "cached_get", lambda url, **how: (200, f"<form id='filterForm'></form>{rows}".encode(), {}, url)):
            found = self.search("bicycle hire act")
            self.assertEqual([r["id"] for r in found], [ACT, "gi/bicycle-act-1"])
            self.assertEqual(found[1]["vigencia_agotada"], "S")
            self.assertEqual([r["id"] for r in self.search("2010-91")], [ACT])
            with self.assertRaises(SystemExit) as stop:
                self.search("car hire")
            self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)

    def test_names_of_an_act(self) -> None:
        for said in (ACT, PAGE, f"{PAGE}/version/01-04-2020"):
            self.assertEqual(recognise(said).id, ACT, said)


if __name__ == "__main__":
    unittest.main()
