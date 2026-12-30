"""Law of Taiwan, on a small invented act: when each change starts, texts that hold a change too early, and what blocks a wrong answer."""
from __future__ import annotations

import unittest

from fazan import _law, doubts, japanese, quotes, tw
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from tests.country import CountryCase

CODE = "K0099001"
OLD = "船舶停泊於港區者，每夜應繳納停泊費新臺幣四十元，並於離港前繳清。"
NEW = "船舶停泊於港區者，每夜應繳納停泊費新臺幣六十元，並於離港前繳清。"
FUTURE = "船舶停泊於港區者，每夜應繳納停泊費新臺幣九十元，並於離港前繳清。"
REFUSED = "<html><body><p>參數資料有誤，請重新操作或洽系統管理人員。</p></body></html>"
FINAL = "本法自公布日施行。"


def day(iso: str) -> str:
    """2015-06-03 as the site writes it."""
    y, m, d = map(int, iso.split("-"))
    return f"民國 {y - 1911} 年 {m:02d} 月 {d:02d} 日"


def numeral(n: int) -> str:
    digits = "零一二三四五六七八九"
    out = f"{digits[n // 100]}百" if n > 99 else ""
    rest = n % 100
    if n > 99 and 0 < rest < 10:
        return out + "零" + digits[rest]
    return out + (f"{digits[rest // 10] if rest // 10 > 1 or n > 99 else ''}十" if rest > 9 else "") + (digits[rest % 10] if rest % 10 else "")


def said(iso: str) -> str:
    y, m, d = map(int, iso.split("-"))
    return f"{numeral(y - 1911)}年{numeral(m)}月{numeral(d)}日"


def order(iso: str, what: str) -> str:
    text = f"中華民國{said(iso)}總統華總一義字第 09900000001  號令{what}"
    return "\n    ".join(text[i : i + 34] for i in range(0, len(text), 34))  # the site cuts its lines


class Taiwan(CountryCase):
    module = tw
    act, article = f"tw/{CODE}", "4"

    def setUp(self) -> None:
        super().setUp()
        self.steps: list[tuple[str, str]] = []
        self.texts: list[tuple[str, dict[str, str]]] = []
        self.state = self.ended = ""
        self.step("2000-05-12", "制定公布全文 9  條；並自公布日施行", {"1": "為管理港區停泊，特制定本法。", "4": OLD, "5": "港務機關得拒絕停泊。", "9": FINAL})
        self.step("2015-06-03", "修正公布第 4  條條文；增訂第 4-1 條條文；刪除第 5  條條文；並自一百零五年一月一日施行", {"1": "為管理港區停泊，特制定本法。", "4": NEW, "4-1": "停泊費得分期繳納。但逾期者，不在此限。", "5": "（刪除）", "9": FINAL})

    def step(self, iso: str, what: str, articles: dict[str, str], more: str = "") -> None:
        self.steps.append((iso, order(iso, what) + (f"\n    {more}" if more else "")))
        self.texts.append((iso, articles))
        self.publish()

    def publish(self) -> None:
        facts = f"<tr><th>法規名稱：</th><td><a id='hlLawName' href='LawAll.aspx'>港區停泊法</a></td></tr><tr><th>公布日期：</th><td>{day(self.steps[0][0])}</td></tr>"
        last = f"<tr><th>廢止日期：</th><td>{day(self.ended)}</td></tr>" if self.ended else f"<tr><th>修正日期：</th><td>{day(self.texts[-1][0])}</td></tr>"
        state = f"<tr><th>生效狀態：</th><td>{self.state}</td></tr>" if self.state else ""
        foot = f"<p>法規整編資料截止日：{day('2026-12-18')}</p>"
        rows = "".join(f"<div class='row'><div class='col-fun2'></div><div class='col-data text-pre'>{n}. {text}</div></div>" for n, (_, text) in reversed(list(enumerate(self.steps, 1))))
        self.put(f"LawHistory.aspx?pcode={CODE}", f"<table>{facts}{last}{state}</table><div class='law-reg-content law-content law-history'>{rows}</div>{foot}")
        for n, (iso, articles) in enumerate(self.texts):
            newest = n == len(self.texts) - 1
            shown = "".join(self.modern(a, w) if newest else self.wrapped(a, w) for a, w in articles.items())
            date = last if newest else f"<tr><th>修正日期：</th><td>{day(iso)}</td></tr>"
            for a in articles:
                self.put(f"LawSingle.aspx?pcode={CODE}&flno={a}", f"<div class='row'><div class='col-no'>第 {a} 條</div><div class='col-data'></div></div>")
            serial = 1 + sum(o == iso for o, _ in self.texts[:n])
            self.put(f"LawAll.aspx?pcode={CODE}" if newest else f"LawOldVer.aspx?pcode={CODE}&lnndate={iso.replace('-', '')}&lser={serial:03d}", f"<table>{facts}{date}</table><div class='law-reg-content'>{shown}</div>{foot}")

    def put(self, address: str, body: str) -> None:
        self.site[f"{tw.SITE}/LawClass/{address}"] = f"<html><body>{body}</body></html>".encode()

    @staticmethod
    def modern(number: str, words: str) -> str:
        lines = "".join(f"<div class='line-0000'>{w}</div>" for w in words.split("|"))
        return f"<div class='row'><div class='col-no'><a name='{number}'>第 {number} 條</a></div><div class='col-data'><div class='law-article'>\n{lines}</div>\n</div></div>"

    @staticmethod
    def wrapped(number: str, words: str) -> str:
        lines = "\n".join(w[i : i + 30] for w in words.split("|") for i in range(0, len(w), 30))
        return f"<div class='row'><div class='col-no'>第 {number} 條</div><div class='col-data text-pre'>{lines}</div></div>"

    def stops(self, *args: str) -> int:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        return stop.exception.code

    def on(self, article: str, date: str) -> tw.Wording:
        return tw.on(tw.Law(CODE), tw._key(article), date.replace("-", ""))

    # -- the wording on each date

    def test_two_wordings(self) -> None:
        record, text = self.compare("2015-12-31", "2016-01-01")
        self.assertEqual((record["decision"], record["article"], record["official"]), ("choose", "第 4 條", True))
        for words in (OLD, NEW, "in force since 20000514", "in force since 20160101", FINAL):
            self.assertIn(words, text)

    def test_an_answer_needs_the_right_words_and_the_right_date(self) -> None:
        days = ("2015-12-31", "2016-01-01")
        record, _ = self.compare(*days)
        file = self.file(record)
        self.assertNotIn("not found", self.check(f'It said "{OLD}" [Article 4]({file}#day1).', *days))
        self.assertIn("not found word for word", self.check(f'It said "{OLD.replace("四十", "五十")}" [Article 4]({file}#day1).', *days))
        self.assertIn("not of 20160101", self.check(f'It said "{OLD}" [Article 4]({file}#day2).', *days))

    def test_the_text_of_a_day_can_be_quoted_for_that_day(self) -> None:
        text, _ = self.run_law("text", self.act, "--article", "第四條第一項", "--as-of", "2020-02-01")
        self.assertEqual((text["jurisdiction"], text["official"], text["act_status"], text["unmerged_changes"], text["kind"]), ("tw", True, "in_force", [], "law"))
        compared, _ = self.compare("2020-02-01")
        self.assertEqual(self.check(f"「{NEW}」[第4條]({self.file(text)}#day1)。{self.told(compared)}", "2020-02-01"), "passed ")
        self.assertIn("blocked", self.check(f"「{NEW}」[第4條]({self.file(text)}#day1)。", "2015-02-01"))

    def test_the_whole_act_on_a_day(self) -> None:
        """The newest text of the day holds a change that had not started."""
        _, text = self.run_law("text", self.act, "--as-of", "2015-07-01")
        self.assertIn(OLD, text)
        self.assertNotIn(NEW, text)
        self.assertIn("### 4-1 — 第 4-1 條 [NOT YET IN FORCE", text)
        self.assertIn("### 5 — 第 5 條 [in force since 20000514]", text)
        record, text = self.run_law("text", self.act, "--as-of", "2020-02-01")
        self.assertIn(NEW, text)
        compared, _ = self.compare("2020-02-01")
        self.assertEqual(self.check(f"「{NEW}」[第4條]({self.file(record)}#day1)。{self.told(compared)}", "2020-02-01"), "passed ")

    def test_the_days_the_site_is_behind(self) -> None:
        late = "the site is complete up to 2026-12-18"
        record, _ = self.compare("2026-12-01")
        self.assertTrue(any(late in g for g in record["gaps"]), "today's words are printed too")
        self.assertEqual(record["decision"], "same")
        self.assertTrue(any(late in g for g in self.compare("2026-12-20")[0]["gaps"]))

    # -- rulings of the Constitutional Court

    def rule(self, iso: str, words: str, kind: str = "CJ") -> None:
        name, told = ("判決", "主文") if kind == "CJ" else ("解釋", "解釋文")
        self.put(f"LawSingle.aspx?pcode={CODE}&flno=4", f"<div class='col-no'>第 4 條</div><a href='/LawClass/LawSingleRela.aspx?PCODE={CODE}&FLNO=4&ty={kind}'>憲法法庭裁判</a><a href='/LawClass/LawSingleRela.aspx?PCODE={CODE}&FLNO=4&ty=L'>相關法條</a>")
        rows = ((f"{name}字號：", "九十九年憲判字第 1 號"), (f"{name}日期：", day(iso)), (f"{told}：", words))
        self.put(f"LawSingleRela.aspx?PCODE={CODE}&FLNO=4&ty={kind}", "".join(f"<div class='row'><div class='col-th'>{k}</div><div class='col-td'>{v}</div></div>" for k, v in rows))

    def test_words_that_the_constitutional_court_struck_out_are_marked_from_that_day(self) -> None:
        for kind in ("CJ", "C"):
            self.rule("2020-08-20", "港區停泊法第 4 條規定，違反憲法第 15 條，應自本判決公布之日起失其效力。", kind)
            record, text = self.compare("2020-08-19", "2020-08-20")
            self.assertEqual(record["decision"], "choose")
            self.assertIn(f"## In force on 20200819 (day1)\n\n### 4 — 第 4 條 [in force since 20160101]\n{NEW}", text)
            self.assertIn("### 4 — 第 4 條 [in force since 20160101; CHECK: the Constitutional Court found", text)
            self.assertIn("失其效力", " ".join(record["gaps"]))

    def test_a_ruling_that_leaves_the_words_alone_or_is_older_than_they_are(self) -> None:
        self.rule("2020-08-20", "港區停泊法第 4 條規定，與憲法第 15 條尚無違背，亦未牴觸憲法第 7 條。")
        record, text = self.compare("2020-08-19", "2020-08-20")
        self.assertEqual(record["decision"], "same")
        self.assertIn("尚無違背", " ".join(record["gaps"]))
        self.assertNotIn("CHECK", text)
        self.rule("2014-08-20", "港區停泊法第 4 條規定，應失其效力。")
        self.assertNotIn("失其效力", " ".join(self.compare("2020-08-20")[0]["gaps"]))

    def test_a_list_of_rulings_that_cannot_be_read_blocks(self) -> None:
        self.rule("2020-08-20", "港區停泊法第 4 條規定失其效力。")
        self.put(f"LawSingleRela.aspx?PCODE={CODE}&FLNO=4&ty=CJ", "<p>系統忙碌中</p>")
        self.assertEqual(self.stops("text", self.act, "--article", "4"), EXIT_UPSTREAM)

    def test_a_remark_of_the_site_is_not_the_law(self) -> None:
        self.steps.clear(), self.texts.clear()
        self.step("2000-05-12", "制定公布全文 9  條；並自公布日施行", {"4": f"{OLD}|編 註：|本條文依據釋字第 1 號解釋，失其效力。", "9": FINAL})
        self.step("2015-06-03", "修正公布第 9  條條文", {"4": OLD, "9": FINAL})
        _, text = self.run_law("text", self.act, "--article", "4", "--as-of", "2020-02-01")
        self.assertIn(f"{OLD}\n\n> [law.moj.gov.tw note, not law] 編 註：\n> [law.moj.gov.tw note, not law] 本條文", text)

    # -- when a change starts

    def test_the_third_day_after_promulgation(self) -> None:
        """Article 13 of the Central Regulation Standard Act counts the day of promulgation as the first."""
        self.assertEqual([self.on("4", d).state for d in ("2000-05-11", "2000-05-12", "2000-05-13", "2000-05-14")], ["not_published", "not_yet_in_force", "not_yet_in_force", "in_force"])

    def test_some_months_after_promulgation(self) -> None:
        self.step("2020-01-20", "修正公布第 4  條條文；並自公布後六個月施行", {"4": FUTURE, "9": FINAL})
        self.assertEqual([self.on("4", d).lines for d in ("2020-07-19", "2020-07-22")], [(NEW,), (FUTURE,)])
        self.assertIn("not certain", self.on("4", "2020-07-20").unread)

    def test_a_start_left_to_a_decree(self) -> None:
        self.step("2020-01-20", "修正公布第 4  條條文；施行日期，由行政院定之", {"4": FUTURE, "9": FINAL}, more="中華民國一百零九年三月五日行政院院臺法字第 1090000001  號令發布定自一百零九年四月一日施行")
        self.assertEqual([self.on("4", d).lines for d in ("2020-03-31", "2020-04-01")], [(NEW,), (FUTURE,)])

    def test_a_start_that_nobody_has_set_yet(self) -> None:
        """The page of today shows the new words, though they are not the law."""
        self.state = "※本法規部分或全部條文尚未生效 1.一百零九年一月二十日修正公布之第 4 條條文，施行日期由行政院定之。"
        self.step("2020-01-20", "修正公布第 4  條條文；施行日期，由行政院定之", {"4": FUTURE, "9": FINAL})
        record, text = self.compare("2020-06-01")
        self.assertIn(NEW, text)
        self.assertNotIn(FUTURE, text)
        self.assertTrue(any("had not started" in g for g in record["gaps"]))

    def test_an_open_start_that_the_site_no_longer_lists(self) -> None:
        """It had started by the day the site is complete to; before that day nobody knows."""
        self.step("2020-01-20", "修正公布第 4  條條文；施行日期，由行政院定之", {"4": FUTURE, "9": FINAL})
        self.assertEqual(self.on("4", "2026-12-25").lines, (FUTURE,))
        self.assertTrue(self.on("4", "2021-01-01").unread)
        self.assertEqual(self.compare("2021-01-01")[0]["decision"], "incomplete")

    def test_a_start_of_its_own_for_some_articles(self) -> None:
        self.step("2020-01-20", "修正公布第 1、4  條條文；除第 4  條自公布後六個月施行外，自公布日施行", {"1": "為管理港區之停泊，特制定本法。", "4": FUTURE, "9": FINAL})
        self.assertEqual(self.on("1", "2020-01-22").lines, ("為管理港區之停泊，特制定本法。",))
        self.assertEqual(self.on("4", "2020-08-01").lines, (FUTURE,))
        self.assertNotEqual(self.on("4", "2020-01-25").lines, (FUTURE,))

    def test_an_open_start_of_one_article_does_not_touch_another(self) -> None:
        self.step("2020-01-20", "修正公布第 1、4、4-1  條條文；並自公布日施行；但第 1  條第 2  項規定，施行日期由行政院定之；第 4  條第 1  項規定及第 4-1  條條文，自一百零九年三月一日施行", {"1": "甲。", "4": FUTURE, "4-1": "乙。", "9": FINAL})
        self.assertEqual([self.on(a, "2020-03-02").lines for a in ("4", "4-1", "1")], [(FUTURE,), ("乙。",), ()])
        self.assertTrue(self.on("4", "2020-02-01").unread)

    def test_a_start_that_only_the_closing_article_names(self) -> None:
        """The history said nothing, and the third day after promulgation would have been wrong."""
        self.step("2020-01-20", "修正公布第 4  條條文", {"4": FUTURE, "9": "本法自公布日施行。|本法中華民國一百零九年一月二日修正之第四條，自一百零九年七月一日施行。"})
        self.assertFalse(self.on("4", "2020-02-01").lines)
        self.assertEqual(self.on("4", "2020-07-01").lines, (FUTURE,))

    def test_a_change_that_started_before_it_was_promulgated(self) -> None:
        self.step("2020-01-20", "修正公布第 4  條條文；並自一百零八年十二月一日施行", {"4": FUTURE, "9": FINAL})
        self.assertEqual(self.on("4", "2019-12-15").lines, (FUTURE,))

    def test_two_orders_of_one_day(self) -> None:
        self.step("2020-01-20", "修正公布第 4  條條文；並自公布後六個月施行", {"1": "為管理港區之停泊，特制定本法。", "4": FUTURE, "9": FINAL}, more=order("2020-01-20", "修正公布第 1  條條文；並自公布日施行"))
        self.assertEqual((self.on("1", "2020-02-01").lines, self.on("4", "2020-02-01").lines), (("為管理港區之停泊，特制定本法。",), (NEW,)))

    # -- what the history or a text gets wrong

    def test_a_change_that_the_history_does_not_name(self) -> None:
        """The site printed "993994" for 993 and 994."""
        self.step("2020-01-20", "修正公布第 14  條條文；並自公布日施行", {"4": FUTURE, "9": FINAL})
        self.assertIn("other words here than the last change", self.on("4", "2020-02-01").unread)

    def test_a_text_that_the_site_does_not_have(self) -> None:
        self.put(f"LawOldVer.aspx?pcode={CODE}&lnndate=20000512&lser=001", REFUSED)
        self.assertIn("has no text", self.on("4", "2015-01-01").unread)
        self.assertEqual(self.stops("text", self.act, "--article", "4", "--as-of", "2015-01-01"), EXIT_UPSTREAM)

    def test_a_text_of_another_day(self) -> None:
        self.site[f"{tw.SITE}/LawClass/LawOldVer.aspx?pcode={CODE}&lnndate=20000512&lser=001"] = self.site[f"{tw.SITE}/LawClass/LawAll.aspx?pcode={CODE}"]
        self.assertIn("when asked for the one of", self.on("4", "2015-01-01").unread)

    def test_words_outside_the_lines_are_not_dropped(self) -> None:
        page = f"{tw.SITE}/LawClass/LawAll.aspx?pcode={CODE}"
        self.site[page] = self.site[page].replace("<div class='law-article'>".encode(), "附加文字<div class='law-article'>".encode())
        self.assertIn("form that this program cannot read", self.on("4", "2016-02-01").unread)

    def test_an_old_text_is_put_together_again(self) -> None:
        long = "港務機關應就停泊之船舶登記其名稱、噸位、船籍港及預定離港之日期，並於每月終了後十日內彙整陳報交通主管機關備查。"
        self.assertEqual(tw._joined("\n".join(long[i : i + 30] for i in range(0, len(long), 30)) + "\n一、第一款。\n二、第二款。", 60), [long, "一、第一款。", "二、第二款。"])

    # -- provisions and acts that come and go

    def test_an_article_inserted_later_and_one_deleted(self) -> None:
        for named in ("4-1", "第四條之一", "Article 4-1"):
            record, _ = self.compare("2015-01-01", "2016-02-01", article=named)
            self.assertEqual((record["article"], record["act_status"]["day1"], record["act_status"]["day2"]), ("第 4-1 條", "not_yet_in_force", "in_force"))
        record, text = self.compare("2015-01-01", "2016-02-01", article="5")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"]), ("in_force", "not_in_force"))
        self.assertIn("deleted from 20160101", text)

    def test_a_repealed_act(self) -> None:
        self.ended = "2020-01-20"
        self.steps.append(("2020-01-20", order("2020-01-20", "公布廢止")))
        self.publish()
        self.assertEqual([self.on("4", d).state for d in ("2020-01-21", "2020-01-22")], ["in_force", "not_in_force"])
        record, _ = self.compare("2019-01-01")
        self.assertEqual(record["decision"], "choose")
        self.assertTrue(any("was repealed" in g for g in record["gaps"]))

    def test_powers_moved_by_announcement(self) -> None:
        self.step("2020-01-20", "修正公布第 1  條條文；並自公布日施行", {"1": "為管理港區之停泊，特制定本法。", "4": NEW, "9": FINAL}, more="中華民國一百零九年三月五日行政院院臺規字第 1090000001  號公告第 4  條所列屬「甲部」之權責事項，自一百零九年四月一日起改由「乙部」管轄")
        self.assertTrue(any("another authority" in g for g in self.compare("2020-05-01")[0]["gaps"]))

    def test_what_is_not_there(self) -> None:
        self.assertEqual(self.stops("text", self.act, "--article", "77"), EXIT_NOT_FOUND)
        self.put("LawHistory.aspx?pcode=K0099002", REFUSED)
        self.assertEqual(self.stops("text", "tw/K0099002"), EXIT_NOT_FOUND)
        self.assertEqual(self.stops("text", "tw/K0099003"), EXIT_UPSTREAM)
        self.put("LawHistory.aspx?pcode=K0099004", "<p>維護中</p>")
        self.assertEqual(self.stops("text", "tw/K0099004"), EXIT_UPSTREAM)
        self.assertEqual(self.stops("text", self.act, "--article", "4", "--as-of", "2027-01-01"), EXIT_USAGE)

    # -- search and names

    def test_search(self) -> None:
        row = "<li><span class='label-fei'>廢</span><a id='hlkLawLink' title='港區停泊法舊制' href='../Hot/AddHotLaw.ashx?pcode=K0099009&cur=Ln'>x</a></li><li><a id='hlkLawLink' title='港區停泊法施行細則' href='../Hot/AddHotLaw.ashx?pcode=K0099005&cur=Ln'>x</a></li><li><a id='hlkLawLink' title='港區停泊法' href='../Hot/AddHotLaw.ashx?pcode=K0099001&cur=Ln'>x</a></li>"
        self.site[f"{tw.SITE}/Law/LawSearchResult.aspx?ty=LAW&kw=港區停泊法"] = f"<html><body>中央法規查詢結果<ul>{row}</ul></body></html>".encode()
        self.assertEqual([r["id"] for r in self.search("港區停泊法")], ["tw/K0099001", "tw/K0099005", "tw/K0099009"])
        self.site[f"{tw.SITE}/Law/LawSearchResult.aspx?ty=LAW&kw=無此法"] = "<html><body>中央法規查詢結果</body></html>".encode()
        for words, code in (("無此法", EXIT_NOT_FOUND), ("壞掉", EXIT_UPSTREAM)):
            with self.assertRaises(SystemExit) as stop:
                self.search(words)
            self.assertEqual(stop.exception.code, code)

    def test_numbers_and_addresses(self) -> None:
        for named, provision in ((self.act, ""), (f"https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode={CODE}", ""), (f"https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode={CODE}&flno=4-1", "&flno=4-1")):
            found = recognise(named)
            self.assertEqual((found.id, found.jurisdiction, found.provision), (self.act, "tw", provision))
        self.assertEqual(self.run_law("text", f"https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode={CODE}&flno=4-1")[0]["article"], "第 4-1 條")
        self.assertIsNone(recognise(CODE))


class Chinese(unittest.TestCase):
    BODY = "### 4 — 第 4 條 [in force since 20200101]\n停泊費得分期繳納。但逾期者，不在此限。\n船長不得拒絕檢查。\n依第九條之一規定，除另有約定外，應於一百零五日內繳清。\n"

    def test_where_a_quotation_may_not_stop(self) -> None:
        for words in ("得拒絕檢查", "依第九條", "五日內繳清", "應於一百零"):
            with self.assertRaises(Exception):
                quotes.locate_all(self.BODY, words, allow_short=True)
        self.assertTrue(quotes.locate_all(self.BODY, "船長不得拒絕檢查", allow_short=True))

    def test_what_a_quotation_leaves_out_is_told(self) -> None:
        words = "停泊費得分期繳納。"
        self.assertIn("但逾期者", doubts.of_quotation(self.BODY, words, quotes.locate(self.BODY, words, allow_short=True), words))

    def test_dates(self) -> None:
        self.assertEqual(_law.dates_in("自中華民國一百零五年一月一日施行"), ["20160101"])
        self.assertEqual(japanese.number("一百零五"), 105)


if __name__ == "__main__":
    unittest.main()
