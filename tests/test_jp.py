"""Japanese law from e-Gov, on small invented acts: what a provision said on each date, what stops a wrong answer, and quotations without spaces."""
from __future__ import annotations

import json
import unittest

from fazan import _law, doubts, japanese, jp, kit, passages, quotes
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from fazan.stored import Problem
from tests.country import CountryCase

LAW, CHANGER, OTHER = "412AC0000000901", "431AC0000000902", "503AC0000000903"
NONE = "0" * 15
OLD = "港長は、一夜につき四十円を超えない係留料を請求することができる。"
NEW = "港長は、一夜につき六十円を超えない係留料を請求することができる。"
RULE = "この法律による改正後の港湾係留法（以下「新法」という。）第四条の規定は、施行日以後に締結される係留契約について適用し、施行日前に締結された係留契約については、なお従前の例による。"
FIRST, SECOND, THIRD = "2016-10-01", "2020-06-01", "2022-04-01"


def article(num: str, words: str, title: str = "", shown: str = "") -> str:
    caption = f"<ArticleCaption>（{title}）</ArticleCaption>" if title else ""
    paragraphs = "".join(
        f'<Paragraph Num="{n}"><ParagraphNum>{"" if n == 1 else "１２３"[n - 1]}</ParagraphNum><ParagraphSentence>\n  <Sentence Num="1">{w}</Sentence>\n</ParagraphSentence></Paragraph>' for n, w in enumerate(words.split("|"), 1)
    )
    return f'<Article Num="{num}">{caption}<ArticleTitle>{shown or f"第{num}条"}</ArticleTitle>{paragraphs}</Article>'


def four(words: str) -> str:
    return article("4", words, "係留料", "第四条")


def supplement(inside: str, number: str = "") -> str:
    return f'<SupplProvision{f""" AmendLawNum="{number}" Extract="true" """ if number else ""}><SupplProvisionLabel>附　則</SupplProvisionLabel>{inside}</SupplProvision>'


OWN = supplement(article("1", "この法律は、平成十三年四月一日から施行する。", "施行期日", "第一条"))
CHANGED = supplement(article("1", "この法律は、令和二年六月一日から施行する。", "施行期日", "第一条") + article("2", RULE, "経過措置", "第二条") + article("4", "附則第四条の規定は、検討する。", "検討", "第四条"), "平成三一年二月一日法律第九〇二号")
OTHERS = supplement(article("1", "この法律は、公布の日から施行する。", "施行期日", "第一条") + article("2", "この法律の施行前にした行為に対する罰則の適用については、なお従前の例による。", "罰則に関する経過措置", "第二条"), "令和三年五月一日法律第九〇三号")


class Japan(CountryCase):
    module = jp
    act, article = f"jp/{LAW}", "4"

    def setUp(self) -> None:
        super().setUp()
        self.rows: list[dict[str, object]] = []
        self.version(FIRST, "411AC0000000900", four(OLD) + article("5", "削除", shown="第五条"), OWN)
        self.version(SECOND, CHANGER, four(NEW) + article("5", "削除", shown="第五条"), OWN + CHANGED, number="平成三十一年法律第九百二号", title="港湾係留法の一部を改正する法律")
        self.version(THIRD, OTHER, four(NEW) + article("4_2", "港長は、係留を拒むことができない。ただし、危険があるときは、この限りでない。", "拒否", "第四条の二"), OWN + CHANGED + OTHERS, number="令和三年法律第九百三号", title="整理法")

    def version(self, day: str, by: str, main: str, rest: str = "", *, status: str = "PreviousEnforced", kind: str = "3", ended: str = "None", number: str = "平成十一年法律第九百号", title: str = "古い改正法", comment: str = "", law: str = LAW) -> None:
        row = {
            "law_revision_id": f"{law}_{day.replace('-', '')}_{by}", "law_title": "港湾係留法", "amendment_enforcement_date": day, "amendment_type": kind, "amendment_law_id": None if by == NONE else by, "amendment_law_title": title,
            "amendment_law_num": number, "repeal_status": ended, "repeal_date": None, "remain_in_force": False, "current_revision_status": status, "amendment_enforcement_comment": comment,
        }
        self.rows.insert(0, row)  # the newest first
        self.site[f"{jp.API}/law_revisions/{LAW}?response_format=json"] = json.dumps({"law_info": {"law_id": LAW, "law_num": "平成十二年法律第九百一号", "promulgation_date": self.made}, "revisions": self.rows}).encode()
        page = self.text(row["law_revision_id"], main, rest)
        self.site[f"{jp.API}/law_data/{LAW}?asof={day}&response_format=xml"] = self.site[f"{jp.API}/law_data/{row['law_revision_id']}?response_format=xml"] = page

    made = "2000-05-12"

    @staticmethod
    def text(version: object, main: str, rest: str = "") -> bytes:
        return f"<law_data_response><revision_info><law_revision_id>{version}</law_revision_id></revision_info><law_full_text><Law><LawBody><LawTitle>港湾係留法</LawTitle><MainProvision><Chapter Num='1'><ChapterTitle>第一章　総則</ChapterTitle>{main}</Chapter></MainProvision>{rest}</LawBody></Law></law_full_text></law_data_response>".encode()

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        status, body, headers, address = super().get(url, **how)
        return status, body or b"<ErrorInfo><code>404004</code></ErrorInfo>", headers, address

    def stops(self, *args: str, **how: str) -> int:
        with self.assertRaises(SystemExit) as stop:
            self.compare(*args, **how)
        return stop.exception.code

    # -- the wording on each date

    def test_two_wordings_and_the_rule_that_chooses_between_them(self) -> None:
        record, text = self.compare("2018-01-10", "2021-01-10")
        self.assertEqual((record["decision"], record["gaps"], record["article"]), ("choose", [], "第四条"))
        for words in (OLD, NEW, RULE, "text of the act since 20161001", "text of the act since 20200601", "第四条: 係留料"):
            self.assertIn(words, text)
        self.assertEqual([a["id"] for a in record["changing_acts"]], [f"jp/{CHANGER}"])
        self.assertIn("the words changed with 港湾係留法の一部を改正する法律 (平成三十一年法律第九百二号) on 2020-06-01", text)
        self.assertNotIn("罰則の適用", text)

    def test_an_answer_needs_the_right_words_and_the_right_date(self) -> None:
        days = ("2018-01-10", "2021-01-10")
        file = self.file(self.compare(*days)[0])
        rule = f'"{RULE}" [附則第二条]({file}#rule).'
        self.assertEqual(self.check(f'It said "{OLD}" [Article 4]({file}#day1). {rule}', *days), "passed ")
        self.assertEqual(self.check(f"契約日の法律は「{OLD}」と定めた[第四条]({file}#day1)。支払日には「{NEW}」となった[第四条]({file}#day2)。\n\n「{RULE}」[附則]({file}#rule)。", *days), "passed ")
        for wrong in (OLD.replace("四十", "五十"), OLD.replace("四十円", "四十"), OLD.replace("四十", "40"), OLD.replace("、", ""), OLD.replace("四十円", "四十　円")):
            for marks in ('"{}"', "「{}」", "\n> {}\n>"):
                self.assertIn("not found word for word", self.check(f"It said {marks.format(wrong)} [Article 4]({file}#day1). {rule}", *days), wrong)
        self.assertIn("not of 20210110", self.check(f"「{OLD}」[第四条]({file}#day2)。{rule}", *days))
        self.assertIn("quote the deciding sentence", self.check(f'It said "{OLD}" [Article 4]({file}#day1).', *days))

    def test_a_short_quotation_is_checked_too(self) -> None:
        """A sentence of 14 characters was once too short to be looked at, so wrong words passed unseen."""
        file = self.file(self.compare("2018-01-10", "2021-01-10")[0])
        rule = f'"{RULE}" [附則]({file}#rule).'
        for words, result in (("四十円を超えない係留料", "passed"), ("九十円を超えない係留料", "blocked"), ("九十円", "blocked"), ("一夜につき", "passed"), ("一日につき", "blocked")):
            self.assertIn(result, self.check(f'"{words}" [Article 4]({file}#day1). {rule}', "2018-01-10", "2021-01-10"), words)

    def test_the_text_of_a_day_can_be_quoted_for_that_day(self) -> None:
        text, _ = self.run_law("text", self.act, "--article", "第四条第一項", "--as-of", "2021-01-10")
        self.assertEqual((text["jurisdiction"], text["official"], text["act_status"], text["unmerged_changes"], text["kind"]), ("jp", True, "in_force", [], "law"))
        self.compare("2021-01-10")
        self.assertEqual(self.check(f"「{NEW}」[第四条]({self.file(text)}#day1)。", "2021-01-10"), "passed ")
        self.assertIn("blocked", self.check(f"「{NEW}」[第四条]({self.file(text)}#day1)。", "2018-01-10"))

    def test_two_provisions_of_one_day_have_two_files(self) -> None:
        """Their names once had no number in them, and the second overwrote the first."""
        names = [self.file(self.run_law("text", self.act, "--article", a)[0]) for a in ("4", "4-2", "附則1", "附則（平成三十一年法律第九百二号）第一条", "附則（令和三年法律第九百三号）第一条")]
        self.assertEqual(len(set(names)), 5, names)

    # -- provisions that come and go

    def test_an_article_inserted_later(self) -> None:
        for said in ("4-2", "4の2", "第四条の二", "Article 4-2", "４の２"):
            record, text = self.compare("2018-01-10", "2023-01-10", article=said)
            self.assertEqual((record["article"], record["act_status"]["day1"], record["act_status"]["day2"]), ("第四条の二", "not_yet_in_force", "in_force"))
        self.assertIn("NOT YET IN FORCE on this date: the act has no such provision in its text since 20161001", text)
        self.assertEqual([a["id"] for a in record["changing_acts"]], [f"jp/{OTHER}"], "the act that inserted it, though no rule names it")

    def test_a_deleted_article(self) -> None:
        record, text = self.compare("2018-01-10", article="5")
        self.assertEqual(record["act_status"], {"day1": "not_in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: deleted (削除)", text)
        self.assertNotIn("\n削除\n", text)

    def test_a_run_of_deleted_articles_answers_for_each(self) -> None:
        self.version("2023-01-01", OTHER, four(NEW) + article("6:9", "削除", shown="第六条から第九条まで"), OWN)
        self.assertEqual(self.compare("2023-02-01", article="8")[0]["article"], "第六条から第九条まで")

    def test_before_the_act_and_before_the_first_text(self) -> None:
        record, text = self.compare("1999-01-01")
        self.assertEqual(record["act_status"]["day1"], "not_published")
        record, text = self.compare("2015-01-01")
        self.assertEqual((record["act_status"]["day1"], record["decision"]), ("unknown", "incomplete"))
        self.assertIn("CHECK: e-Gov has no text this old", text)
        self.assertIn("blocked", self.check(f'"{NEW}" [Article 4]({self.file(record)}#day1).', "2015-01-01"))

    def test_a_new_act_that_started_after_it_was_published(self) -> None:
        self.made, self.rows = "2019-12-01", []
        self.version(SECOND, NONE, four(NEW), OWN, kind="1")
        record, text = self.compare("2020-01-10")
        self.assertEqual(record["act_status"]["day1"], "not_yet_in_force")
        self.assertIn("the first text starts 20200601", text)

    def test_a_repealed_act_is_still_printed_and_not_in_force(self) -> None:
        self.version("2024-04-01", "506AC0000000904", four(NEW), OWN, status="Repeal", kind="8", ended="Repeal", title="新港湾法", number="令和六年法律第九百四号")
        record, text = self.compare("2021-01-10", "2025-01-10")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: the act is repealed from 20240401", text)
        self.assertTrue(any("e-Gov has no provision of it on older cases" in g for g in record["gaps"]))
        self.assertIn("blocked", self.check(f'"{NEW}" [Article 4]({self.file(record)}#day2).', "2021-01-10", "2025-01-10"))
        saving = "旧港湾係留法（平成十二年法律第九百一号）の規定により締結された係留契約については、なお従前の例による。"
        self.site[f"{jp.API}/law_data/506AC0000000904?asof=2024-04-01&response_format=xml"] = self.text(f"506AC0000000904_20240401_{NONE}", four("別の法律である。"), supplement(article("1", "この法律は、公布の日から施行する。", "施行期日") + article("2", saving, "経過措置")))
        record, text = self.compare("2021-01-10", "2025-01-10")
        self.assertIn(saving, text.partition(passages.RULES)[2])
        self.assertEqual(record["gaps"], [])

    def test_the_end_of_an_expired_act_has_no_certain_date(self) -> None:
        """e-Gov gives the day it closed the file, so its last text may have been without force long before."""
        self.version("2024-04-01", NONE, four(NEW), OWN, status="Repeal", kind="8", ended="Expire")
        record, text = self.compare("2023-01-10")
        self.assertEqual((record["act_status"]["day1"], record["decision"]), ("unknown", "incomplete"))
        self.assertIn("CHECK: the act lost its effect at a time that e-Gov does not give", text)

    # -- versions that are not the law

    def test_a_coming_version_is_never_the_law(self) -> None:
        self.version("2028-12-23", OTHER, four("港長は、係留料を請求してはならない。"), OWN, status="UnEnforced", comment="公布の日から起算して三年を超えない範囲内において政令で定める日")
        record, text = self.compare("2021-01-10", "2029-01-10")
        self.assertNotIn("請求してはならない", text)
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("about 2028-12-23", text)
        with self.assertRaises(SystemExit) as stop:
            self.run_law("text", self.act, "--as-of", "2029-01-10")
        self.assertEqual(stop.exception.code, EXIT_USAGE)

    def test_a_change_that_should_have_started_blocks(self) -> None:
        self.version("2026-12-01", OTHER, four("港長は、係留料を請求してはならない。"), OWN, status="UnEnforced")
        text, _ = self.run_law("text", self.act, "--article", "4")
        self.assertEqual(len(text["unmerged_changes"]), 1)
        self.assertEqual(self.compare("2021-01-10")[0]["decision"], "incomplete")

    def test_of_two_versions_of_one_day_the_site_says_which_is_the_last(self) -> None:
        self.version(THIRD, CHANGER, four("港長は、一夜につき八十円を超えない係留料を請求することができる。"), OWN)
        self.assertIn("八十円", self.compare("2022-05-01")[1])
        self.assertIn(f"{jp.API}/law_data/{LAW}?asof={THIRD}&response_format=xml", self.asked)

    def test_the_act_that_changed_a_provision_is_found_among_many(self) -> None:
        for n, day in enumerate(("2022-06-01", "2022-08-01", "2022-10-01", "2023-01-01", "2023-03-01")):
            self.version(day, f"504AC000000091{n}", four(NEW if n < 3 else NEW.replace("六十", "七十")), OWN, number=f"令和四年法律第九百一{'〇一二三四'[n]}号", title=f"改正法{n}")
        _, text = self.compare("2022-05-01", "2025-01-01")
        self.assertIn("the words changed with 改正法3", text)
        self.assertIn("e-Gov prints no supplementary provision of it", text)

    # -- the text itself

    def test_reading_aids_are_no_words_of_the_law(self) -> None:
        self.version("2023-01-01", OTHER, four("目的物に隠れた<Ruby>瑕疵<Rt>かし</Rt></Ruby>があるときは、一〇<Sup>２</Sup>円とする。"), OWN)
        text = self.run_law("text", self.act, "--article", "4")[1]
        self.assertIn("隠れた瑕疵があるときは、一〇²円とする。", text)
        self.assertNotIn("かし", text)

    def test_items_columns_tables_and_pictures(self) -> None:
        items = (
            '<Article Num="4"><ArticleTitle>第四条</ArticleTitle><Paragraph Num="1"><ParagraphNum/><ParagraphSentence><Sentence Num="1">次による。</Sentence><Sentence Num="2" Function="proviso">ただし、祭日を除く。</Sentence></ParagraphSentence>'
            '<Item Num="1"><ItemTitle>一</ItemTitle><ItemSentence><Column Num="1"><Sentence>小型船</Sentence></Column>\n<Column Num="2"><Sentence>四十円</Sentence></Column></ItemSentence>'
            '<Subitem1 Num="1"><Subitem1Title>イ</Subitem1Title><Subitem1Sentence><Sentence>帆船</Sentence></Subitem1Sentence></Subitem1></Item>'
            '<TableStruct><Table><TableRow><TableColumn><Sentence>夜</Sentence></TableColumn><TableColumn><Sentence>円</Sentence></TableColumn></TableRow></Table></TableStruct><FigStruct><Fig src="a.jpg"/></FigStruct></Paragraph></Article>'
        )
        self.version("2023-01-01", OTHER, items, OWN + "<AppdxTable Num='1'><AppdxTableTitle>別表第一（第四条関係）</AppdxTableTitle><TableStruct><Table><TableRow><TableColumn><Sentence>北港</Sentence></TableColumn></TableRow></Table></TableStruct></AppdxTable>")
        record, text = self.run_law("text", self.act, "--article", "4")
        self.assertIn("次による。ただし、祭日を除く。\n一　小型船　四十円\nイ　帆船\n夜 | 円\n[IMAGE: see the page]", text)
        self.assertEqual(len(record["gaps"]), 1)
        self.assertEqual(self.compare("2021-01-10")[0]["decision"], "incomplete", "a picture that was not read is not compared")
        for said in ("別表第一", "別表1", "別表第１"):
            self.assertIn("北港", self.run_law("text", self.act, "--article", said)[1])

    def test_supplementary_provisions_by_name(self) -> None:
        self.assertIn("平成十三年四月一日から", self.run_law("text", self.act, "--article", "附則第一条")[1])
        self.assertIn(RULE, self.run_law("text", self.act, "--article", "附則（平成三十一年法律第九百二号）第二条")[1])
        whole = self.run_law("text", self.act)[1]
        blocks = [p.provision for p in passages.read(whole) if p.provision]
        self.assertEqual(len(blocks), len(set(blocks)))
        self.assertIn(RULE, whole)

    # -- names, failures, search

    def test_numbers_and_addresses(self) -> None:
        for said, provision in ((f"jp/{LAW}", ""), (f"jp/{LAW.lower()}", ""), (f"https://laws.e-gov.go.jp/law/{LAW}", ""), (f"https://laws.e-gov.go.jp/law/{LAW}/20200601_{CHANGER}#Mp-Ch_1-At_4", "#Mp-Ch_1-At_4")):
            self.assertEqual((recognise(said).id, recognise(said).jurisdiction, recognise(said).provision), (f"jp/{LAW}", "jp", provision))
        self.assertIsNone(recognise(LAW))
        self.assertIn(OLD, self.run_law("text", f"https://laws.e-gov.go.jp/law/{LAW}/20180601_{CHANGER}#Mp-Ch_1-At_4")[1])

    def test_not_found_is_not_a_failure_of_the_site(self) -> None:
        self.assertEqual(self.stops("2021-01-10", article="99"), EXIT_NOT_FOUND)
        self.assertEqual(self.stops("2021-01-10", article="harbour"), EXIT_USAGE)
        self.assertEqual(self.stops("2021-01-10", act="jp/999AC0000000999"), EXIT_NOT_FOUND)
        address = f"{jp.API}/law_data/{LAW}?asof={SECOND}&response_format=xml"
        for broken in (b"<html>busy</html>", b"<law_data_response>", self.text(f"{LAW}_20160101_{CHANGER}", four(OLD))):
            self.site[address] = broken
            self.assertEqual(self.stops("2021-01-10"), EXIT_UPSTREAM, broken[:30])
        del self.site[address]  # the site lists this version
        self.assertEqual(self.stops("2021-01-10"), EXIT_UPSTREAM)
        self.site[f"{jp.API}/law_revisions/{LAW}?response_format=json"] = b"<html/>"
        self.assertEqual(self.stops("2021-01-10"), EXIT_UPSTREAM)

    def test_search(self) -> None:
        row = lambda law, title, kind, short=None, ended="None": {"law_info": {"law_id": law, "law_num": "平成十二年法律第一号", "law_type": kind}, "revision_info": {"law_title": title, "abbrev": short, "repeal_status": ended}}  # noqa: E731
        found = {"laws": [row("412CO0000000001", "港湾係留法施行令", "CabinetOrder"), row("390AC0000000001", "旧港湾係留法", "Act", ended="Repeal"), row(LAW, "港湾における船舶の係留に関する法律", "Act", "港湾係留法")]}
        self.site[f"{jp.API}/laws?law_title=港湾係留法&limit=200&response_format=json"] = json.dumps(found).encode()
        rows = self.search("港湾係留法")
        self.assertEqual([r["id"] for r in rows], [f"jp/{LAW}", "jp/412CO0000000001", "jp/390AC0000000001"])
        self.assertEqual([r.get("vigencia_agotada") for r in rows], [None, None, "S"])
        self.assertEqual([r["id"] for r in self.search("港湾係留法 施行令")], ["jp/412CO0000000001"])
        with self.assertRaises(SystemExit) as stop:
            self.search("harbour")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)

    def test_which_provision_a_rule_names(self) -> None:
        for text, key, named in (
            ("新法第四条の規定は", (4,), True), ("新法第四条の二の規定は", (4,), False), ("新法第三条、第四条第二項及び第九条の規定", (4,), True), ("改正後の第四条の規定は", (4,), True), ("附則第四条の規定は", (4,), False),
            ("この法律第四条", (4,), False), ("新法第二条から第六条までの規定", (4,), True), ("新法第二条及び第六条の規定", (4,), False), ("新法第三十九条の二の規定", (39, 2), True), ("新法第四条第三項第三号（同法第九条を含む。）及び第七条", (7,), True),
        ):
            self.assertIs(jp.names(text, key), named, text)

    def test_what_the_reader_sees_ends_at_each_full_stop(self) -> None:
        record, _ = self.compare("2018-01-10", "2021-01-10")
        shown = kit.describe(self.dir, {**record, "path": self.file(record)}, set())
        self.assertIn(f'"{RULE}"', shown, "not cut at the full stop inside the brackets")
        self.assertIn('"この法律は、令和二年六月一日から施行する。"', shown)


class Quotations(unittest.TestCase):
    """What a language without spaces changes for the check of a quotation."""

    BODY = (
        "### art4 — 第四条 [text of the act since 20200101]\n"
        "消費者は、契約を取り消すことができない。ただし、第三十九条の二の規定により未成年者がした場合は、この限りでない。\n"
        "次の各号のいずれかに該当する事業者（法人を除く。以下同じ。）は、年百分の三・五を超える率を請求してはならない。\n"
        "コンピューターを用いる申込みは、二百二十日以内に限り、受け付ける。\n"
    )

    def found(self, words: str) -> bool:
        try:
            return bool(quotes.locate_all(self.BODY, words, allow_short=True))
        except Problem:
            return False

    def test_where_a_quotation_may_stop(self) -> None:
        for words in ("消費者は、契約を取り消すことができない。", "消費者は、契約を取り消すことができない", "契約を取り消す", "次の各号のいずれかに該当する事業者", "次の各号の", "未成年者がした場合は、この限りでない。", "第三十九条の二", "年百分の三・五を超える率", "二百二十日以内"):
            self.assertTrue(self.found(words), words)
        for words in ("消費者は、契約を取り消すことができ", "第三十九条", "成年者がした場合", "年百分の三", "二十日以内", "十日以内", "九条の二の規定", "この限り", "年百分の三・五を超える率を請求し", "ピューターを用いる", "消費者は、契約を取り消すことができる"):
            self.assertFalse(self.found(words), words)

    def test_the_reason_is_told(self) -> None:
        with self.assertRaisesRegex(Problem, 'just before the "not" of its verb'):
            quotes.locate_all(self.BODY, "消費者は、契約を取り消すことができ")

    def test_width_and_spaces_never_make_two_texts_one(self) -> None:
        body = "### art1 — 第一条 [x]\n年齢１８歳　以上のカード保有者は、年３０パーセントの利息を支払う。\n"
        self.assertTrue(quotes.locate_all(body, "年齢１８歳 以上のカード保有者は"))
        for words in ("年齢18歳　以上のカード保有者は", "年齢１８歳以上のカード保有者は", "年齢１８歳　以上のｶｰﾄﾞ保有者は", "年齢１８歳　以上のカード 保有者は"):
            with self.assertRaises(Problem):
                quotes.locate_all(body, words)

    def test_what_a_quotation_leaves_out_is_told(self) -> None:
        told = lambda words: doubts.of_quotation(self.BODY, words, quotes.locate(self.BODY, words, allow_short=True), words)  # noqa: E731
        self.assertIn("ただし、第三十九条の二", told("消費者は、契約を取り消すことができない。"))
        self.assertIn("ことができない", told("消費者は、契約を取り消す"))
        self.assertIn("を除く", told("次の各号のいずれかに該当する事業者"))
        self.assertIn("に限り", told("コンピューターを用いる申込みは、二百二十日以内"))
        self.assertEqual(told("ただし、第三十九条の二の規定により未成年者がした場合は、この限りでない。"), "")

    def test_sentences_without_a_quotation_are_listed(self) -> None:
        bare = quotes.parse_units("契約は取り消すことができると考えられる。\n\n次に進む。")[1]
        self.assertEqual(bare, ["契約は取り消すことができると考えられる。"])

    def test_a_link_belongs_to_its_own_sentence(self) -> None:
        unit = quotes.parse_units("旧法は「年齢二十歳をもって、成年とする。」と定めていた[旧](a.md#x)。[新](a.md#y)によれば「年齢十八歳をもって、成年とする。」。")[0][0]
        self.assertEqual([b.groups for b in quotes.beside(unit).values()], [[[0]], [[1]]])

    def test_numbers_and_dates(self) -> None:
        self.assertEqual([japanese.number(n) for n in ("三十九", "三九", "百二", "一〇二", "千四十六", "元", "十", "39")], [39, 39, 102, 102, 1046, 1, 10, 39])
        self.assertEqual(_law.dates_in("平成三十一年四月三十日から令和元年五月一日まで、2022年4月1日、令和二年二月三十日"), ["20190430", "20190501", "20220401"])


if __name__ == "__main__":
    unittest.main()
