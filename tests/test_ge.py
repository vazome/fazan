"""Law of Georgia (the country), on a small invented law: versions filed by the day of signature, words that wait, and rulings of a court."""
from __future__ import annotations

import unittest

from fazan import _law, ge
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import PLACES, recognise
from fazan.sources import find
from tests.country import CountryCase

LAW = "990001"
OLD = "გემის კაპიტანი ყოველი ღამისთვის იხდის ორმოც ლარს ნავსადგურის ადმინისტრაციაში."
NEW = "გემის კაპიტანი ყოველი ღამისთვის იხდის სამოც ლარს ნავსადგურის ადმინისტრაციაში."
ADDED = "2. კაპიტანს უფლება აქვს, საფასური გადაიხადოს ორ ნაწილად."
MONTHS = "იანვრის თებერვლის მარტის აპრილის მაისის ივნისის ივლისის აგვისტოს სექტემბრის ოქტომბრის ნოემბრის დეკემბრის".split()
WAITS = "background-color:#ffff00;"
Change = tuple[str, str, str, str]  # number at the site, number of the act, signed, published
SECOND: Change = ("990002", "729", "2015-06-12", "2015-07-04")
THIRD: Change = ("990003", "2401", "2020-12-15", "2020-12-27")


def figures(iso: str, sign: str = "/") -> str:
    return sign.join(reversed(iso.split("-")))


def written(iso: str) -> str:
    y, m, d = map(int, iso.split("-"))
    return f"{y} წლის {d} {MONTHS[m - 1]}"


def note(change: Change) -> str:
    act, number, signed, published = change
    return f'<p><i><a class="DocumentLink" href="document:{act}^DOCUMENT:1;^x">საქართველოს {written(signed)} კანონი №{number} &ndash; ვებგვერდი, {figures(published, ".")}წ.</a></i></p>'


def article(number: str, title: str, *lines: str, notes: tuple[Change, ...] = (), style: str = "") -> str:
    head = f'<span style="{style}">მუხლი {number}. {title}</span>' if style else f"<b>მუხლი {number}. {title}</b>"
    body = "".join(line if line.startswith("<p") else f"<p><span style='font-size:16px;{style}'>{line}</span></p>" for line in lines)
    return f'<p><a class="oldStyleDocumentPart" href="#" name="part_1">{head}</a></p>{body}{"".join(map(note, notes))}'


CLOSING = article("9", "კანონის ამოქმედება", "ეს კანონი ამოქმედდეს გამოქვეყნებისთანავე.")
SIGNED = "<p>საქართველოს პრეზიდენტი ა. ბ.</p><p>თბილისი,</p>"


class Georgia(CountryCase):
    module = ge
    act, article = f"ge/{LAW}", "4"

    def setUp(self) -> None:
        super().setUp()
        self.versions: list[tuple[str, str]] = []
        self.facts = ""
        self.add("2010-05-12", article("4", "საფასური", OLD) + article("5", "უარი", "ადმინისტრაციას შეუძლია უარი თქვას დგომაზე."))
        self.add("2015-06-12", article("4", "საფასური", NEW, notes=(SECOND,)) + article("4<sup>1</sup>", "ვადა", "საფასური გადაიხდება ათ დღეში.", notes=(SECOND,)) + article("5", "(ამოღებულია)", notes=(SECOND,)))
        self.changer(SECOND, "ეს კანონი ამოქმედდეს 2016 წლის 1 იანვრიდან და ვრცელდება ამ დღის შემდეგ დამდგარ გემებზე.", "2016-01-01")

    def add(self, signed: str, body: str) -> None:
        self.versions.append((signed, body))
        self.publish()

    def page(self, title: str, facts: str, body: str, chosen: int | None = None) -> bytes:
        options = "".join(f'<option {"selected" if n == chosen else ""} value="{n}">{figures(d)}</option>' for n, (d, _) in reversed(list(enumerate(self.versions))))
        switch = f'<tr><td>კონსოლიდირებული პუბლიკაციები</td><td><select id="publication-switcher">{options}</select></td></tr>' if chosen is not None else ""
        return f'<html><body><table class="table table-info"><thead><tr><th colspan="2">{title}</th></tr></thead><tbody>{facts}{switch}</tbody></table><div id="maindoc"><style>p.x {{}}</style>{body}</div></body></html>'.encode()

    def publish(self) -> None:
        facts = f"<tr><td>მიღების თარიღი</td><td>12/05/2010</td></tr><tr><td>გამოქვეყნების წყარო, თარიღი</td><td>სსმ, 75, 20/05/2010</td></tr>{self.facts}"
        for n, (_, body) in enumerate(self.versions):
            newest = n == len(self.versions) - 1
            self.site[f"{ge.SITE}/ka/document/view/{LAW}" + ("" if newest else f"?publication={n}")] = self.page("ნავსადგურის კანონი", facts, body + CLOSING + SIGNED, n)

    def changer(self, change: Change, closing: str, starts: str = "") -> None:
        act, _, signed, published = change
        facts = f"<tr><td>მიღების თარიღი</td><td>{figures(signed)}</td></tr><tr><td>გამოქვეყნების წყარო, თარიღი</td><td>ვებგვერდი, {figures(published)}</td></tr>"
        facts += f"<tr><td>ძალაში შესვლის თარიღი</td><td>{figures(starts)}</td></tr>" if starts else ""
        self.site[f"{ge.SITE}/ka/document/view/{act}"] = self.page("ცვლილების შეტანის შესახებ", facts, f"<p><b>მუხლი 1.</b> კანონის მე-4 მუხლი ჩამოყალიბდეს შემდეგი რედაქციით: „მუხლი 4. საფასური“.</p><p><b>მუხლი 2.</b> {closing}</p>{SIGNED}")

    def waiting(self) -> None:
        """A change that adds a paragraph from 1 January 2025, signed four years before."""
        yellow = f'<p><b><span style="{WAITS}">[</span></b><span style="{WAITS}">{ADDED}</span> <i><span style="{WAITS}">(ამოქმედდეს 2025 წლის 1 იანვრიდან)]</span></i></p>'
        self.add("2020-12-15", article("4", "საფასური", NEW, yellow, notes=(SECOND, THIRD)))
        self.changer(THIRD, "ეს კანონი ამოქმედდეს 2025 წლის 1 იანვრიდან.", "2025-01-01")

    def on(self, day: str, pid: str = "4") -> ge.Wording:
        return ge.Reader(ge.Law(LAW)).on(pid, day.replace("-", ""))

    def stops(self, *args: str) -> int:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        return stop.exception.code

    # -- the wording on each date

    def test_a_version_is_filed_by_its_signature_and_starts_later(self) -> None:
        self.assertEqual([self.on(d).lines for d in ("2015-06-11", "2015-06-13", "2015-12-31", "2016-01-01")], [(OLD,), (OLD,), (OLD,), (NEW,)])

    def test_two_wordings_and_the_rule_that_chooses_between_them(self) -> None:
        record, text = self.compare("2015-08-01", "2016-02-01")
        self.assertEqual((record["decision"], record["article"], record["official"], record["gaps"]), ("choose", "მუხლი 4", True, []))
        for words in (OLD, NEW, "in force since 20100520", "in force since 20160101", "ვრცელდება ამ დღის შემდეგ დამდგარ გემებზე"):
            self.assertIn(words, text)
        self.assertEqual([a["id"] for a in record["changing_acts"]], ["ge/990002", self.act])
        self.assertNotIn("პრეზიდენტი", text, "the signature is no part of the law")

    def test_a_rule_of_the_law_itself_that_names_a_later_day(self) -> None:
        self.assertEqual(self.compare("2023-02-01")[0]["decision"], "same")
        for day, decision in (("2025 წლის 1 იანვრამდე", "choose"), ("01.01.2025", "choose"), ("2028 წლის 1 იანვრამდე", "choose"), ("2017 წლის 1 იანვრამდე", "same")):
            self.versions[-1] = (self.versions[-1][0], article("4", "საფასური", NEW, notes=(SECOND,)) + article("8", "გარდამავალი დებულებები", f"ძველ გემებზე ვრცელდება წინა საფასური {day}."))
            self.publish()
            self.assertEqual(self.compare("2023-02-01")[0]["decision"], decision, day)

    def test_an_answer_needs_the_right_words_and_the_right_date(self) -> None:
        days = ("2015-08-01", "2016-02-01")
        file = self.file(self.compare(*days)[0])
        rule = f'"ეს კანონი ამოქმედდეს 2016 წლის 1 იანვრიდან და ვრცელდება ამ დღის შემდეგ დამდგარ გემებზე." [rule]({file}#rule).'
        self.assertEqual(self.check(f'It said "{OLD}" [Article 4]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("not found word for word", self.check(f'It said "{OLD.replace("ორმოც", "ოცდაათ")}" [Article 4]({file}#day1). {rule}', *days))
        self.assertIn("not of 20160201", self.check(f'It said "{OLD}" [Article 4]({file}#day2). {rule}', *days))

    def test_the_text_of_a_day_can_be_quoted_for_that_day(self) -> None:
        text, _ = self.run_law("text", self.act, "--article", "4", "--as-of", "2023-02-01")
        self.assertEqual((text["jurisdiction"], text["official"], text["act_status"], text["unmerged_changes"], text["kind"]), ("ge", True, "in_force", [], "law"))
        self.compare("2023-02-01")
        self.assertEqual(self.check(f'"{NEW}" [Article 4]({self.file(text)}#day1).', "2023-02-01"), "passed ")
        self.assertIn("blocked", self.check(f'"{NEW}" [Article 4]({self.file(text)}#day1).', "2015-02-01"))

    def test_the_whole_law(self) -> None:
        _, text = self.run_law("text", self.act, "--as-of", "2015-08-01")
        self.assertIn(OLD, text)
        self.assertNotIn(NEW, text)
        self.assertIn("### 4-1 — მუხლი 4¹ [NOT YET IN FORCE", text)
        self.assertIn("შეუძლია უარი თქვას", text)

    # -- words that wait

    def test_yellow_words_are_not_the_law_yet(self) -> None:
        self.waiting()
        found = self.on("2024-12-31")
        self.assertEqual((found.lines, found.mark), ((NEW,), "in force since 20160101"))
        self.assertTrue(any("a change is waiting" in p for p in found.open))
        _, text = self.run_law("text", self.act, "--article", "4", "--as-of", "2024-12-31")
        self.assertNotIn(ADDED, text.partition("\n---\n")[2])

    def test_the_colour_goes_when_the_day_has_come(self) -> None:
        """The site changed the version it had, so its page showed new words for days on which they were not the law."""
        self.waiting()
        self.add("2024-09-17", article("4", "საფასური", NEW, ADDED, notes=(SECOND, THIRD)))
        self.assertEqual([self.on(d).lines for d in ("2024-12-31", "2025-01-01")], [(NEW,), (NEW, ADDED)])

    def test_the_day_has_come_and_no_later_version_shows_the_words(self) -> None:
        self.waiting()
        self.assertTrue(self.on("2025-02-01").unread)
        self.assertEqual(self.compare("2024-01-01")[0]["decision"], "incomplete")

    def test_an_article_that_is_only_yellow(self) -> None:
        self.add("2020-12-15", article("4", "საფასური", NEW, notes=(SECOND,)) + article("6<sup>2</sup>", "ახალი", "ახალი წესი. (ამოქმედდეს 2030 წლის 1 იანვრიდან)]", notes=(THIRD,), style=WAITS))
        self.changer(THIRD, "ეს კანონი ამოქმედდეს 2030 წლის 1 იანვრიდან.", "2030-01-01")
        found = self.on("2026-01-01", "6-2")
        self.assertEqual((found.state, found.lines), ("not_yet_in_force", ()))

    def test_an_article_that_stands_twice(self) -> None:
        """As it is, and below in yellow as it will be."""
        self.add("2020-12-15", article("4", "საფასური", NEW, notes=(SECOND,)) + article("4", "საფასური", "სხვა სიტყვები. (ამოქმედდეს 2030 წლის 1 იანვრიდან)]", notes=(THIRD,), style=WAITS))
        self.changer(THIRD, "ეს კანონი ამოქმედდეს 2030 წლის 1 იანვრიდან.", "2030-01-01")
        self.assertEqual(self.on("2026-01-01").lines, (NEW,))

    def test_yellow_without_a_day_blocks(self) -> None:
        self.add("2020-12-15", article("4", "საფასური", NEW, f'<p><span style="{WAITS}">{ADDED}</span></p>', notes=(SECOND,)))
        self.assertTrue(self.on("2026-01-01").unread)

    # -- the start of a change

    def test_a_change_that_starts_in_steps(self) -> None:
        self.changer(SECOND, "ეს კანონი, გარდა პირველი მუხლისა, ამოქმედდეს გამოქვეყნებისთანავე. პირველი მუხლი ამოქმედდეს 2016 წლის 1 იანვრიდან.", "2015-07-04")
        self.assertIn("starts in steps", self.on("2015-10-01").unread)
        self.assertEqual((self.on("2015-07-03").lines, self.on("2016-01-01").lines), ((OLD,), (NEW,)))

    def test_a_start_that_nobody_can_read(self) -> None:
        self.changer(SECOND, "ეს კანონი ამოქმედდეს შესაბამისი დადგენილების გამოცემის შემდეგ.")
        self.assertIn("does not say when it starts", self.on("2016-02-01").unread)

    def test_the_page_of_the_changing_act_is_refused(self) -> None:
        self.site[f"{ge.SITE}/ka/document/view/990002"] = b"<html><head><title>Access Denied</title></head><body>x</body></html>"
        self.assertEqual(self.stops("text", self.act, "--article", "4", "--as-of", "2016-02-01"), EXIT_UPSTREAM)

    def closing(self, *lines: str) -> None:
        self.versions[0] = ("2010-05-12", self.versions[0][1] + article("8", "კანონის ამოქმედება", *lines))
        self.versions[1:] = []
        self.facts = "<tr><td>ძალაში შესვლის თარიღი</td><td>20/05/2010</td></tr>"
        self.publish()

    def test_an_article_that_starts_later_than_the_act(self) -> None:
        """The table of the page has one day for the act, and its closing article leaves some articles out of it."""
        self.closing("1. ეს კანონი, გარდა მე-4 და მე-5 მუხლებისა, ამოქმედდეს გამოქვეყნებისთანავე.", "2. მე-4 მუხლი ამოქმედდეს 2012 წლის 1 იანვრიდან.", "3. მე-5 მუხლი ამოქმედდეს „ნავმისადგომების შესახებ“ საქართველოს კანონის ძალაში შესვლის დღიდან.")
        self.assertIn("a time of its own", self.on("2011-12-31").unread)
        self.assertEqual((self.on("2012-01-01").lines, self.on("2012-01-01").mark), ((OLD,), "in force since 20120101"))
        for day in ("2011-01-01", "2024-01-01"):
            self.assertTrue(self.on(day, "5").unread, "its start hangs on another law")

    def test_an_article_left_out_of_the_start_without_a_day(self) -> None:
        self.closing("ეს კანონი, გარდა 3-ე–5-ე მუხლებისა, ამოქმედდეს გამოქვეყნებისთანავე.")
        self.assertIn("leaves this article", self.on("2014-01-01").unread)

    def test_an_article_that_is_paused(self) -> None:
        self.closing("1. ეს კანონი ამოქმედდეს გამოქვეყნებისთანავე.", "2. ამ კანონის მე-4 მუხლის მოქმედება შეჩერდეს 2028 წლის 1 იანვრამდე.")
        self.assertTrue(self.on("2024-01-01").unread)
        self.assertFalse(self.on("2024-01-01", "5").unread, "the pause is for another article")

    def test_a_pause_of_one_article_is_not_the_start_of_the_act(self) -> None:
        whole, pause = "1. ეს კოდექსი ამოქმედდეს 2011 წლის 1 იანვრიდან.", "4. ამ კოდექსის 173-ე მუხლის „შ“ ქვეპუნქტის მოქმედება შეჩერდეს 2028 წლის 1 იანვრამდე."
        self.assertEqual(ge._start_of_act(f"{whole}\n{pause}", "20101012"), ge.on_day("20110101"))
        for other in ("4. ამ კოდექსის მე-3 თავი ამოქმედდეს 2028 წლის 1 იანვრიდან.", "4. დანარჩენი დებულებები ამოქმედდეს 2028 წლის 1 იანვრიდან."):
            self.assertEqual(ge._start_of_act(f"{whole}\n{other}", "20101012").sure, "20280101", other)
        self.assertEqual(ge._start_of_act(f"{whole.replace('ეს კოდექსი', 'ეს კოდექსი, გარდა მე-4 მუხლისა,')}\n2. მე-4 მუხლი ამოქმედდეს 2028 წლის 1 იანვრიდან.", "20101012").sure, "20280101")

    def test_the_articles_that_a_sentence_names(self) -> None:
        for said, pid, named in (("44-ე და 47-ე მუხლებისა", "44", True), ("44-ე და 47-ე მუხლებისა", "4", False), ("მე-5–მე-9 მუხლები", "7", True), ("45¹მუხლის", "45-1", True), ("45¹მუხლის", "45", False), ("37-ე მუხლის მე-4 ნაწილისა", "4", False), ("პირველი მუხლი", "1", True)):
            self.assertEqual(ge._names(said, pid), named, (said, pid))

    # -- articles and laws that come and go

    def test_an_article_inserted_later_and_one_removed(self) -> None:
        for named in ("4-1", "4¹", "მუხლი 4¹"):
            record, _ = self.compare("2015-01-01", "2016-02-01", article=named)
            self.assertEqual((record["article"], record["act_status"]["day1"], record["act_status"]["day2"]), ("მუხლი 4¹", "not_yet_in_force", "in_force"))
        record, _ = self.compare("2015-08-01", "2016-02-01", article="5")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"]), ("in_force", "not_in_force"))

    def test_before_the_law_and_after_its_end(self) -> None:
        self.facts = "<tr><td>ძალის დაკარგვის თარიღი</td><td>27/12/2020</td></tr>"
        self.publish()
        self.assertEqual([self.on(d).state for d in ("2010-05-01", "2010-05-15", "2010-05-20", "2020-12-26", "2020-12-28")], ["not_published", "not_yet_in_force", "in_force", "in_force", "not_in_force"])
        self.assertNotIn(self.on("2020-12-27").state, ("in_force", "not_in_force"), "the site does not say if the last day counts")
        self.assertTrue(self.on("2020-12-27").unread, "the day itself is not certain")

    def test_a_court_struck_out_a_part(self) -> None:
        self.add("2020-12-15", article("4", "საფასური", NEW, "(ძალადაკარგულად იქნა ცნობილი მე-4 მუხლის სიტყვები „ყოველი ღამისთვის“)", notes=(SECOND,)))
        file = self.file(self.compare("2023-02-01")[0])
        self.assertIn("blocked", self.check(f'"{NEW}" [Article 4]({file}#day1).', "2023-02-01"))

    def test_the_older_pages_have_no_links_in_their_headings(self) -> None:
        self.versions[0] = ("2010-05-12", f"<p class=muxlixml><span> მუხლი 4. საფასური</span></p><p class=abzacixml>{OLD}</p>")
        self.publish()
        self.assertEqual(self.on("2014-01-01").lines, (OLD,))

    def test_what_is_not_there(self) -> None:
        self.assertEqual(self.stops("text", self.act, "--article", "77"), EXIT_NOT_FOUND)
        self.assertEqual(self.stops("text", "ge/990009"), EXIT_UPSTREAM)
        self.site[f"{ge.SITE}/ka/document/view/990008"] = b"<html><head><title>Access Denied</title></head><body>x</body></html>"
        self.assertEqual(self.stops("text", "ge/990008"), EXIT_UPSTREAM)
        self.assertEqual(self.stops("text", self.act, "--article", "4", "--as-of", "2027-01-01"), EXIT_USAGE)

    # -- search and names

    def test_search(self) -> None:
        address = f"{ge.SITE}/ka/document/search?query=%s&query_target=title&type=main&limit=100"
        row = '<div class="panel panel-%s document-search-result-item"><p><a href="/ka/document/view/%s">%s</a></p><li><small>%s</small></li></div>'
        rows = row % ("success", "990002", "ნავსადგურის კანონში ცვლილების შეტანის შესახებ", "კანონი") + row % ("danger", "980001", "ნავსადგურის კანონი", "კანონი") + row % ("success", "970001", "ნავსადგურის კანონის პროექტი", "ნორმატიული აქტების პროექტები") + row % ("success", LAW, "ნავსადგურის კანონი", "კანონი")
        self.site[address % "ნავსადგურის"] = f'<html><body><select name="query_target"></select>{rows}</body></html>'.encode()
        self.assertEqual([r["id"] for r in self.search("ნავსადგურის")], [f"ge/{LAW}", "ge/980001", "ge/990002"])
        self.site[address % "არაფერი"] = '<html><body><select name="query_target"></select><p>ძიება</p></body></html>'.encode()
        for words, code in (("არაფერი", EXIT_NOT_FOUND), ("შეცდომა", EXIT_UPSTREAM)):
            with self.assertRaises(SystemExit) as stop:
                self.search(words)
            self.assertEqual(stop.exception.code, code)

    def test_a_signature_is_told_from_a_line_of_the_law(self) -> None:
        for line in ("საქართველოს პრეზიდენტი ა. ბ.", "საქართველოს პრეზიდენტიანბანი", "საქართველოს პრეზიდენტის მოვალეობის შემსრულებელი ა. ბანი"):
            self.assertTrue(ge._SIGNED.match(line), line)
        for line in ("საქართველოს პრეზიდენტის ბრძანებულება", "საქართველოს პრეზიდენტი ამტკიცებს ნავსადგურის წესდებას.", "ა) საქართველოს პრეზიდენტი;"):
            self.assertFalse(ge._SIGNED.match(line), line)

    def test_numbers_and_addresses(self) -> None:
        for named in (self.act, f"https://matsne.gov.ge/ka/document/view/{LAW}", f"https://www.matsne.gov.ge/en/document/view/{LAW}?publication=3"):
            self.assertEqual((recognise(named).id, recognise(named).jurisdiction), (self.act, "ge"))
        self.assertIsNone(recognise(LAW))

    def test_the_country_and_not_the_us_state(self) -> None:
        self.assertEqual([p.code for p in PLACES.values() if p.name == "Georgia"], ["ge"])
        rows = find("Georgia")
        self.assertEqual(rows[0]["source"], "ge/laws")
        self.assertIn("Nothing of the US state of Georgia", rows[0]["holds"])

    def test_dates(self) -> None:
        self.assertEqual(_law.dates_in("ამოქმედდეს 2025 წლის 1 იანვრიდან, 2015 წლის 12 ივნისის კანონი"), ["20150612", "20250101"])


if __name__ == "__main__":
    unittest.main()
