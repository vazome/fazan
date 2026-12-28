"""Law of Armenia, on a small invented law in the form of the pages of ARLIS: versions, parts that start later, and changes not worked in."""
from __future__ import annotations

import json
import unittest
from urllib.parse import quote

from fazan import _law, am, passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan.act import recognise
from tests.country import CountryCase

OLD = "Նավապետը յուրաքանչյուր գիշերվա համար նավահանգստին վճարում է քառասուն դրամ:"
NEW = "Նավապետը յուրաքանչյուր գիշերվա համար նավահանգստին վճարում է վաթսուն դրամ:"
LATE = "Նավապետը յուրաքանչյուր գիշերվա համար նավահանգստին վճարում է հարյուր դրամ:"
MOVED = "Մինչև սույն օրենքն ուժի մեջ մտնելը կնքված պայմանագրերի նկատմամբ կիրառվում են նախկին դրույթները:"
SAME = "Նավը նավահանգիստ է մտնում միայն ցերեկը և ազդանշանով:"
SIGNED = "<table><tr><td><b>Հայաստանի Հանրապետության<br>Նախագահ</b></td><td>Ա. Բանյան</td></tr></table>"


def article(number: str, title: str, *lines: str, notes: tuple[str, ...] = ()) -> str:
    said = "".join(f"<P>{line}</P>" for line in lines) + "".join(f"<P><STRONG><EM>({n})</EM></STRONG></P>" for n in notes)
    return f"<TABLE><TR><TD><P align=center><A href='/x'><b>&#9878</b></A><STRONG>Հոդված {number}.</STRONG></P></TD><TD><STRONG>{title}</STRONG></TD></TR></TABLE>{said}"


def closing(number: str, *lines: str) -> str:
    return f"<P><STRONG>Հոդված {number}. Եզրափակիչ մաս և անցումային դրույթներ</STRONG></P>" + "".join(f"<P>{line}</P>" for line in lines) + SIGNED


def page(body: str, *, act: str = "9001", number: str = "ՀՕ-901-Ն", span: str = "01.02.2012-մինչ օրս", start: str = "01.02.2012", made: str = "10.01.2012", over: str = "", state: str = "Գործում է",
         history: tuple[tuple[str, str, str, str], ...] = (), rulings: str = "") -> bytes:
    fields = {"Համար": number, "Տիպ": "Օրենք", "Կարգավիճակ": f"{state} ({span})", "Ընդունման ամսաթիվ": made, "Ուժի մեջ մտնելու ամսաթիվ": start, "Ուժը կորցրել է": over}
    info = "".join(f"<div class='act-info__item flex'><div class='act-info__label'>{k}</div><div class='act-info__value'>{v}</div></div>" for k, v in fields.items() if v)
    link = "<div class='act-changes-history__item'><a href='/hy/acts/{}' class='custom act-link'><span>{}, {}</span></a></div>"
    rows = "".join("<div class='act-changes-history__couple '>" + link.format(changer, day, no) + (link.format(version, made, number) if version else "") + "</div>" for changer, day, no, version in history)
    return (f"<!doctype html><html><body><div id='act_body'><div class='act-block__section'>{body}</div></div><div id='act_sidebar'><div class='act-info'><div class='act-info__title'>ՆԱՎԱՀԱՆԳՍՏԻ ՕՐԵՆՔ</div>{info}</div>"
            f"<a href='/hy/acts/{act}' class='act-changes-primary'>x</a><div class='act-changes-history__couples'>{rows}</div>{rulings}</div></body></html>").encode()


MADE_2020 = "4-րդ հոդվածը փոփ. 12.02.20 ՀՕ-33-Ն"
HISTORY = (("9100", "12.02.2020", "ՀՕ-33-Ն", "9002"),)
END = closing("9", "Սույն օրենքն ուժի մեջ է մտնում 2012 թվականի փետրվարի 1-ից:")


class Armenia(CountryCase):
    module, act, article = am, "am/9001", "4"

    def setUp(self) -> None:
        super().setUp()
        self.status: dict[str, int] = {}
        chapter = "<P align=center><STRONG>Գ Լ ՈՒ Խ 2</STRONG></P>"
        self.put("9001", page("<P align=center><STRONG>ՕՐԵՆՔ</STRONG></P>" + article("4", "Վճարը", OLD) + chapter + article("5.1", "Մուտքը", SAME) + article("6", "Շները", "Շները կապված են:") + END, span="01.02.2012-01.03.2020", history=HISTORY))
        self.put("9002", page(article("4", "Վճարը", NEW, notes=(MADE_2020, "12.02.20 ՀՕ-33-Ն օրենքն ունի անցումային դրույթ")) + article("5.1", "Մուտքը", SAME) + article("6", "Շները", notes=("հոդվածն ուժը կորցրել է 12.02.20 ՀՕ-33-Ն",)) + END, span="01.03.2020-մինչ օրս", history=HISTORY))
        self.changer("9100", "Սույն օրենքն ուժի մեջ է մտնում 2020 թվականի մարտի 1-ից:", MOVED)

    def put(self, number: str, body: bytes) -> None:
        self.site[f"{am.SITE}/acts/{number}"] = body

    def changer(self, number: str, *lines: str, start: str = "01.03.2020", made: str = "12.02.2020", no: str = "ՀՕ-33-Ն") -> None:
        body = "<P><STRONG>Հոդված 1.</STRONG> Օրենքի 4-րդ հոդվածում «քառասուն» բառը փոխարինել «վաթսուն» բառով:</P><P>«Հոդված 7. Ուժի մեջ է մտնում վաղը:»</P>"
        self.site[f"{am.SITE}/acts/{number}/latest"] = page(body + closing("2", *lines), act=number, number=no, span=f"{start}-մինչ օրս", start=start, made=made)

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        self.assertGreaterEqual(how["min_interval_s"], 1.0)
        self.asked.append(url)
        body = self.site.get(url)
        return self.status.get(url, 200 if body is not None else 404), body or b"", {RETRIEVED_AT: "2026-12-25T00:00:00Z", "content-type": "text/html; charset=UTF-8"}, url

    def stops(self, code: int, *args: str) -> None:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code, args)

    # -- the wording on each date

    def test_two_wordings_and_the_rule_between_them(self) -> None:
        days = ("2018-01-01", "2022-01-01")
        record, text = self.compare(*days)
        self.assertEqual((record["decision"], record["gaps"], record["article"], record["changing_acts"]), ("choose", [], "Հոդված 4", [{"id": "am/9100", "rules": 1}]))
        self.assertIn(f"### a4 — Հոդված 4: Վճարը [text of the act since 20200301]\n{NEW}\n> [ARLIS note, not law] ({MADE_2020})", text)
        rules = text.partition(passages.RULES)[2]
        self.assertIn(MOVED, rules)
        self.assertNotIn("Բանյան", rules, "who signed the act is no rule")
        file = self.file(record)
        rule = f'"{MOVED}" [ՀՕ-33-Ն]({file}#rule).'
        self.assertEqual(self.check(f'"{OLD}" [Հոդված 4]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("blocked", self.check(f'"{OLD}" [Հոդված 4]({file}#day2). {rule}', *days))
        self.assertIn("blocked", self.check(f'"{OLD.replace("քառասուն", "հիսուն")}" [Հոդված 4]({file}#day1). {rule}', *days))

    def test_the_last_day_of_a_version_belongs_to_the_next(self) -> None:
        self.assertIn(OLD, self.run_law("text", self.act, "--article", "4", "--as-of", "2020-02-29")[1])
        self.assertIn(NEW, self.run_law("text", self.act, "--article", "4", "--as-of", "2020-03-01")[1])

    def test_the_same_words(self) -> None:
        record, text = self.compare("2015-01-01", "2022-01-01", article="Հոդված 5.1, 1-ին մաս")
        self.assertEqual((record["decision"], record["gaps"]), ("same", []))
        self.assertNotIn("Գ Լ ՈՒ Խ", text, "the heading of a chapter is no part of the article before it")

    def test_a_text_can_be_quoted_for_its_day(self) -> None:
        record, _ = self.run_law("text", self.act, "--article", "4", "--as-of", "2022-01-01")
        self.assertEqual((record["act_status"], record["unmerged_changes"], record["official"], record["jurisdiction"]), ("in_force", [], True, "am"))
        self.compare("2022-01-01")
        self.assertEqual(self.check(f'"{NEW}" [Հոդված 4]({self.file(record)}#day1).', "2022-01-01"), "passed ")
        self.assertIn("blocked", self.check(f'"{NEW}" [Հոդված 4]({self.file(record)}#day1).', "2015-01-01"))
        whole = self.run_law("text", self.act, "--as-of", "2015-01-01")[1]
        for line in (OLD, "### a5.1 — Հոդված 5.1: Մուտքը [text of the act since 20120201]"):
            self.assertIn(line, whole)

    def test_before_the_act_repealed_and_over(self) -> None:
        record, text = self.compare("2011-01-01", "2015-01-01", "2022-01-01", article="6")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "day3": "not_in_force", "today": "not_in_force"})
        self.assertIn("### a6 — Հոդված 6: Շները [NOT IN FORCE on this date: repealed]", text)
        for number in ("9001", "9002"):
            address = f"{am.SITE}/acts/{number}"
            self.site[address] = self.site[address].replace("<a href='/hy/acts/9001' class".encode(), "<div class='act-info__item'><div class='act-info__label'>Ուժը կորցրել է</div><div class='act-info__value'>01.01.2024</div></div><a href='/hy/acts/9001' class".encode())
        self.assertEqual(self.run_law("text", self.act, "--article", "4", "--as-of", "2024-01-01")[0]["act_status"], "not_in_force")
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--as-of", "2024-01-01")

    def test_the_last_version_of_a_repealed_act_has_no_words(self) -> None:
        """The site puts it in place some days before the act is over."""
        history = (("9300", "20.12.2025", "ՀՕ-99-Ն", "9003"), *HISTORY)
        self.put("9001", page(article("4", "Վճարը", OLD), span="01.02.2012-01.03.2020", history=history, over="01.02.2026"))
        self.put("9003", page("<P align=center><b>ՕՐԵՆՔ</b></P><P><STRONG><EM>(օրենքն ուժը կորցրել է 20.12.25 ՀՕ-99-Ն)</EM></STRONG></P>", span="30.12.2025-01.02.2026", history=history, over="01.02.2026", state="Չի գործում"))
        record, _ = self.compare("2026-01-10")
        self.assertEqual((record["decision"], record["act_status"]), ("incomplete", {"day1": "unknown", "today": "not_in_force"}))

    # -- a part of a change that starts later

    def staged(self, *lines: str) -> None:
        """The act ՀՕ-33-Ն makes a version on 1 March 2020, and a part of it starts on 1 January 2021, which gets no version of its own."""
        self.put("9002", page(article("4", "Վճարը", LATE, notes=(MADE_2020,)) + article("5.1", "Մուտքը", SAME), span="01.03.2020-մինչ օրս", history=HISTORY))
        self.changer("9100", *lines)

    def test_words_that_the_site_wrote_into_the_version_later(self) -> None:
        self.staged("Սույն օրենքն ուժի մեջ է մտնում 2020 թվականի մարտի 1-ից, բացառությամբ 1-ին հոդվածի 2-րդ կետի, որն ուժի մեջ է մտնում 2021 թվականի հունվարի 1-ից:")
        record, text = self.compare("2020-06-01", "2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("a part of ՀՕ-33-Ն of 2020-02-12 (am/9100) started on 2021-01-01", record["gaps"][0])
        self.assertIn("[CHECK: these may not be the words of this date; text of the act since 20200301]", text)
        self.assertEqual(self.compare("2021-01-01", "2022-01-01")[0]["decision"], "same", "from that day on the words are known")
        self.assertEqual(self.compare("2020-06-01", "2022-01-01", article="5.1")[0]["decision"], "same", "the change did not touch this one")
        whole = self.run_law("text", self.act, "--as-of", "2020-06-01")[1]
        self.assertIn("### a4 — Հոդված 4: Վճարը [CHECK:", whole)
        self.assertIn("### a5.1 — Հոդված 5.1: Մուտքը [text of the act since", whole)

    def test_a_start_that_is_not_written_as_a_day(self) -> None:
        for said, open_ in (
            ("Սույն օրենքն ուժի մեջ է մտնում պաշտոնական հրապարակման օրվան հաջորդող օրվանից:", False),
            ("Սույն օրենքն ուժի մեջ է մտնում 2020 թվականի մարտի 1-ից, բացառությամբ 1-ին հոդվածի, որն ուժի մեջ է մտնում հրապարակումից վեց ամիս հետո:", True),
            ("Սույն օրենքն ուժի մեջ է մտնում հրապարակման օրվանից, բացառությամբ 1-ին հոդվածի:", True),
            ("Գանձապետն է պահում մատյանը:", True),
        ):
            self.staged(said)
            self.assertEqual(self.compare("2020-06-01")[0]["decision"], "incomplete" if open_ else "same", said)

    def test_a_note_on_words_that_wait(self) -> None:
        """The site holds such words back until their day, and shows the number of the paragraph without words."""
        waits = "հոդվածը 12.02.20 ՀՕ-33-Ն օրենքի փոփոխության մասով ուժի մեջ է մտնում {} թվականի հուլիսի 1-ից"
        for year, decision in (("2027", "same"), ("2021", "incomplete")):
            self.put("9002", page(article("4", "Վճարը", NEW, "2.", notes=(MADE_2020, waits.format(year))), span="01.03.2020-մինչ օրս", history=HISTORY))
            record, text = self.compare("2022-01-01")
            self.assertEqual(record["decision"], decision, year)
            self.assertNotIn("\n2.\n", text)

    # -- what the text lacks

    def test_a_change_not_worked_in(self) -> None:
        history = (("9200", "01.12.2026", "ՀՕ-88-Ն", ""), *HISTORY)
        self.put("9001", page(article("5.1", "Մուտքը", SAME), span="01.02.2012-01.03.2020", history=history))
        for start, said, lacking in (("10.12.2026", "2026 թվականի դեկտեմբերի 10-ից", True), ("01.06.2027", "2027 թվականի հունիսի 1-ից", False)):
            self.changer("9200", f"Սույն օրենքն ուժի մեջ է մտնում {said}:", start=start, made="01.12.2026", no="ՀՕ-88-Ն")
            self.assertEqual(self.compare("2022-01-01", article="5.1")[0]["decision"], "incomplete" if lacking else "same", start)
            self.assertEqual(bool(self.run_law("text", self.act, "--article", "5.1")[0]["unmerged_changes"]), lacking, start)

    def test_a_day_that_no_version_claims(self) -> None:
        self.put("9001", page(article("4", "Վճարը", OLD), span="01.02.2012-01.01.2019", history=HISTORY))
        record, _ = self.compare("2019-06-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.stops(EXIT_UPSTREAM, "text", self.act, "--as-of", "2019-06-01")

    def test_a_ruling_on_the_article_is_an_open_point(self) -> None:
        ruling = "<div><a href='/hy/acts/9400'>24.02.2021, ՍԴՈ-900</a> ՆԱՎԱՀԱՆԳՍՏԻ ՕՐԵՆՔԻ {} ՀՈԴՎԱԾԻ` ՍԱՀՄԱՆԱԴՐՈՒԹՅԱՆԸ ՀԱՄԱՊԱՏԱՍԽԱՆՈՒԹՅԱՆ ՀԱՐՑԸ</div>"
        for number, told in (("4-ՐԴ", True), ("4", True), ("4-ՐԴ, 6-ՐԴ ԵՎ 9-ՐԴ", True), ("14", False), ("4.1-ԻՆ", False)):
            self.put("9002", page(article("4", "Վճարը", NEW, notes=(MADE_2020,)), span="01.03.2020-մինչ օրս", history=HISTORY, rulings=ruling.format(number)))
            self.assertEqual(any("acts/9400" in g for g in self.compare("2022-01-01")[0]["gaps"]), told, number)
            self.assertEqual(any("acts/9400" in g for g in self.run_law("text", self.act, "--article", "4", "--as-of", "2022-01-01")[0]["gaps"]), told, number)

    def test_an_act_without_articles(self) -> None:
        self.put("9500", page("<P>1. Հաստատել նավահանգստի կարգը:</P><P>2. Սույն որոշումն ուժի մեջ է մտնում հրապարակման օրվանից:</P>", act="9500", number="N 5-Ն"))
        self.assertEqual(self.compare("2022-01-01", act="am/9500", article="text")[0]["decision"], "same")
        self.assertIn("1. Հաստատել նավահանգստի կարգը:", self.run_law("text", "am/9500")[1])

    # -- nothing there, or no answer

    def test_not_there_is_not_the_same_as_no_answer(self) -> None:
        self.stops(EXIT_NOT_FOUND, "text", "am/12345")
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--article", "99")
        self.stops(EXIT_USAGE, "text", self.act, "--article", "չորրորդ")
        self.stops(EXIT_USAGE, "text", "am/x")
        address = f"{am.SITE}/acts/9001"
        held = self.site[address]
        for body in (b"", held[:-200], held.replace(b"act_body", b"other"), held.replace("(01.02.2012-01.03.2020)".encode(), b""), held.replace(b"act-changes-history__couples", b"other")):
            self.site[address] = body
            self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "4", "--as-of", "2015-01-01")
        self.site[address] = held
        self.status[address] = 503
        self.stops(EXIT_UPSTREAM, "text", self.act)

    def test_search(self) -> None:
        def results(words: str, kinds: str, *cards: tuple[str, str, str]) -> None:
            asked = quote(json.dumps({"simple_text": words, "text_filter": "1", **({"act_type": kinds} if kinds else {})}, ensure_ascii=False))
            item = "<div class='act-card__about-item'><div>{}`</div><div>{}</div></div>"
            html = "".join(f"<div class='act-card  shadow'><a href='/hy/acts/{n}/latest'><span class='text-content'>{t}</span></a>{item.format('Ակտի համար', 'ՀՕ-1')}{item.format('Ընդունման ամսաթիվ', '10.01.2012')}{item.format('Կարգավիճակ', s)}</div>" for n, t, s in cards)
            self.site[f"{am.SITE}/search/page/1?{asked}&order_by="] = json.dumps({"status": 0, "html": html + "<script>getElementById('result_count')</script>"}).encode()

        results("նավահանգիստ", am.LAWS, ("8000", "ՀԻՆ ՕՐԵՆՔ", "Չի գործում"), ("9001", "ՆԱՎԱՀԱՆԳՍՏԻ ՕՐԵՆՔ", "Գործում է"))
        found = self.search("նավահանգիստ")
        self.assertEqual([(r["id"], r["title"], r.get("vigencia_agotada")) for r in found], [("am/9001", "ՆԱՎԱՀԱՆԳՍՏԻ ՕՐԵՆՔ (ՀՕ-1, 2012-01-10)", None), ("am/8000", "ՀԻՆ ՕՐԵՆՔ (ՀՕ-1, 2012-01-10)", "S")])
        results("կարգ", am.LAWS)
        results("կարգ", "", ("9500", "ՈՐՈՇՈՒՄ", "Գործում է"))
        self.assertEqual([r["id"] for r in self.search("կարգ")], ["am/9500"], "no law, but another act")
        results("ոչինչ", am.LAWS)
        results("ոչինչ", "")
        for words, code in (("ոչինչ", EXIT_NOT_FOUND), ("սխալ", EXIT_UPSTREAM)):
            with self.assertRaises(SystemExit) as stop:
                self.search(words)
            self.assertEqual(stop.exception.code, code)

    def test_every_version_leads_to_the_act(self) -> None:
        self.assertEqual(self.run_law("text", "https://www.arlis.am/hy/acts/9002/latest", "--article", "4", "--as-of", "2015-01-01")[0]["id"], self.act)
        for named in ("am/9001", "https://www.arlis.am/hy/acts/9001", "https://arlis.am/acts/9001/latest"):
            self.assertEqual((recognise(named).id, recognise(named).jurisdiction), (self.act, "am"))

    def test_dates(self) -> None:
        self.assertEqual(_law.dates_in("ուժի մեջ է մտնում 2026 թվականի հունվարի 1-ից, տարածվում է 2020 թ. մարտի 16-ից հետո"), ["20200316", "20260101"])


if __name__ == "__main__":
    unittest.main()
