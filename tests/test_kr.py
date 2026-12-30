"""Law of South Korea, on a small invented law in the form of the ministry's service, and on an invented copy of it."""
from __future__ import annotations

import contextlib
import io
import json
import re
from typing import Any
import unicodedata
import unittest
from unittest import mock
from urllib.parse import quote

from fazan import _http, _law, doubts, kr, kr_copy
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan.act import recognise
from fazan.sources import find
from tests.country import CountryCase

ID, NAME = "900123", "자전거대여법"
ACT = f"kr/{ID}"
OLD = "① 대여인은 빌린 사람에게 안전모를 내주어야 한다."
NEW = "① 대여인은 빌린 사람에게 안전모와 전등을 내주어야 한다. <개정 2020.3.9>"
PAY = "② 빌린 사람은 보증금을 먼저 내야 한다."
RULE = "제2조(안전모에 관한 적용례) 제2조제1항의 개정규정은 이 법 시행 후 최초로 체결된 대여계약부터 적용한다."
ANSWER = "“{}” [제2조]({}#{})."


def version(begins: str, published: str, number: str, mst: str, kind: str = "일부개정") -> dict[str, Any]:
    return {"시행일자": begins, "공포일자": published, "공포번호": number, "제개정구분": kind, "mst": mst, "ef_yd": begins}


FIRST = version("20100601", "20100510", "09901", "7001", "제정")
SPLIT = version("20200801", "20200801", "17900", "7003")  # published after the next one, and started before it
SECOND = version("20201001", "20200309", "17100", "7002")


def article(label: str, *paragraphs: str, title: str = "안전모", note: str = "", **more: Any) -> dict[str, Any]:
    return {"조문": label, "제목": title, "본문": f"{label}({title})", "항": [{"항번호": p[0], "내용": p} for p in paragraphs], "참고자료": note, **more}


GONE = {"조문": "제3조", "제목": "", "본문": "제3조 삭제 <2015.1.6>", "항": [], "참고자료": "", "삭제": True}


class Service:
    """The invented service: the versions of one law, the articles of each, and the rules of its acts."""

    def __init__(self) -> None:
        self.versions = [FIRST, SPLIT, SECOND]
        self.articles: dict[str, dict[str, dict[str, Any]]] = {
            "20100601": {"제1조": article("제1조", title="목적"), "제2조": article("제2조", OLD, PAY)},
            "20200801": {"제1조": article("제1조", title="목적"), "제2조": article("제2조", OLD, PAY), "제3조": GONE},
            "20201001": {"제1조": article("제1조", title="목적"), "제2조": article("제2조", NEW, PAY), "제2조의2": article("제2조의2", "① 전등은 흰색으로 한다.", title="전등"), "제3조": GONE},
        }
        self.rules = [{"공포번호": "17100", "공포일자": "20200309", "내용": RULE}]
        self.over: dict[str, Any] | None = None
        self.rows: list[dict[str, str]] | None = None
        self.annexes: dict[str, dict[str, Any]] = {}
        self.change = lambda tool, said: said  # a test spoils an answer here
        self.down = ""
        self.asked: list[tuple[str, dict[str, Any]]] = []

    def at(self, day: str) -> dict[str, Any] | None:
        return next((v for v in sorted(self.versions, key=lambda v: v["시행일자"], reverse=True) if v["시행일자"] <= day), None)

    def answer(self, tool: str, asked: dict[str, Any]) -> dict[str, Any]:
        said = getattr(self, tool)(**asked)
        if "code" in said:
            return {"jsonrpc": "2.0", "id": 1, "error": said}
        return {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": json.dumps(self.change(tool, said), ensure_ascii=False)}]}}

    def get_law_as_of_date(self, date: str, no: str = "", law_id: str = "", mst: str = "") -> dict[str, Any]:
        if law_id not in ("", ID):
            return {"code": -32001, "message": f"찾지 못했다: 법령ID '{law_id}' 의 시행 이력이 없다"}
        said: dict[str, Any] = {"안내": "이 말은 읽지 않는다", "법령명": NAME, "법령ID": ID, "기준일": date, "출처": f"https://www.law.go.kr/LSW/lsInfoP.do?lsId={ID}"}
        now = self.at(date)
        if now is None:
            return said | {"결과": "시행 전", "최초_시행본": min(self.versions, key=lambda v: v["시행일자"])}
        if self.over and self.over["시행일자"] <= date:
            return said | {"결과": "폐지", "마지막_시행본": self.over}
        later = sorted(v["시행일자"] for v in self.versions if v["시행일자"] > date)
        said |= {"적용버전": now | {"다음_시행일자": later[0] if later else None}, "시행예정_수": sum(v["시행일자"] > "20261225" for v in self.versions), "출처": f"https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq={now['mst']}&efYd={now['시행일자']}"}
        held = self.articles[now["시행일자"]]
        if not no:
            return said | {"조문수": len(held), "조문목록": [{"조문": k, "제목": v["제목"], **({"삭제": True} if v.get("삭제") else {})} for k, v in held.items()]}
        number, _, branch = no.partition("의")
        label = f"제{number}조" + (f"의{branch}" if branch else "")
        if label not in held:
            return said | {"결과": "없음", "요청_조문": label, "조문수": len(held), "주변_조문": []}
        return said | {"조문_원문": held[label] | {"시행일자": now["시행일자"]}, "부칙_적용례_경과조치": {"방법": "", "대상_부칙": 1, "발췌": [r for r in self.rules if r["공포일자"] > date]}}

    def search_law_name(self, query: str, include_history: bool, display: int, page: int) -> dict[str, Any]:
        rows = self.rows if self.rows is not None else [
            {"MST": v["mst"], "법령명": NAME, "시행일자": v["시행일자"], "공포일자": v["공포일자"], "법령구분": "법률", "제개정": v["제개정구분"], "약칭": "대여법"} for v in self.versions]
        found = [r for r in rows if re.sub(r"\s", "", query) in re.sub(r"\s", "", r["법령명"]) or query == r.get("약칭")]
        return {"query": query, "총건수": str(len(found)), "page": page, "결과": found[(page - 1) * display : page * display]}

    def compare_law_versions(self, law_id: str, from_date: str, to_date: str, no: str = "") -> dict[str, Any]:
        early, late = self.at(from_date), self.at(to_date)
        steps = [v for v in sorted(self.versions, key=lambda v: v["시행일자"]) if from_date < v["시행일자"] <= to_date]
        label = f"제{no}조".replace("의2조", "조의2")
        a, b = (self.articles[v["시행일자"]].get(label) for v in (early, late))
        plain = lambda x: re.sub(r"<[^>]*>|\s", "", json.dumps((x or {}).get("항"), ensure_ascii=False))  # noqa: E731
        return {"결과": "비교함", "법령ID": law_id, "시작_시점": {"날짜": from_date, "시행본": early}, "끝_시점": {"날짜": to_date, "시행본": late}, "사이에_시행된_개정": steps, "사이에_시행된_개정_수": len(steps), "대비": {"요약": {"신설": 0, "개정": int(plain(a) != plain(b)), "삭제": 0}}}

    def get_attached_form(self, mst: str, ef_yd: str, no: str) -> dict[str, Any]:
        return {"법령명": NAME, "시행일자": ef_yd, "별표": [self.annexes[no]] if no in self.annexes else []}


class Korea(CountryCase):
    module, act, article = kr, ACT, "2"

    def setUp(self) -> None:
        super().setUp()
        self.service = Service()
        self.github: dict[str, bytes] = {}
        self.read: list[str] = []
        for patch in (mock.patch.object(kr_copy, "cached_get", self.from_github), mock.patch.object(kr, "_korean_day", lambda: "20261225")):
            patch.start()
            self.addCleanup(patch.stop)

    def get(self, url: str, **how: Any) -> tuple[int, bytes, dict[str, str], str]:
        self.assertEqual(url, kr.SERVICE)
        self.assertGreaterEqual(how["min_interval_s"], 1)
        params = how["json_body"]["params"]
        if _http._CTX.call and _http._CTX.call.offline and (params["name"], params["arguments"]) not in self.service.asked:
            raise _http.Stop(EXIT_UPSTREAM, "not fetched yet")
        self.service.asked.append((params["name"], params["arguments"]))
        self.asked.append(json.dumps(params))
        if self.service.down:
            _http.die(self.service.down, EXIT_UPSTREAM)
        body = json.dumps(self.service.answer(params["name"], params["arguments"]), ensure_ascii=False).encode()
        if fault := how["check"](body, {}):
            _http.die(f"www.law.go.kr answered HTTP 200 with {fault}", EXIT_UPSTREAM)
        return 200, body, {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, url

    def from_github(self, url: str, **how: Any) -> tuple[int, bytes, dict[str, str], str]:
        self.assertGreaterEqual(how["min_interval_s"], 1)
        self.assertNotIn("authorization", {k.lower() for k in how.get("headers") or {}})
        address = url + (f"?path={how['params']['path']}&page={how['params']['page']}" if how.get("params") else "")
        self.read.append(address)
        body = self.github.get(address, b"[]" if how.get("params") else None)
        return (200 if body is not None else 404), body or b"", {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, url

    def fails(self, *args: str) -> tuple[int, str]:
        err = io.StringIO()
        with mock.patch("sys.argv", ["law", "kr", *args]), contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as end:
            from fazan import law

            law.main()
        return end.exception.code, err.getvalue()

    def alter(self, tool: str, **fields: Any) -> None:
        self.service.change = lambda t, said: {k: v for k, v in (said | fields).items() if v is not ...} if t == tool else said


class Reading(Korea):
    def test_the_words_of_two_days_and_the_rule(self) -> None:
        record, text = self.compare("2020-09-30", "2020-10-01")
        self.assertEqual((record["decision"], record["official"], record["id"], record["article"]), ("choose", True, ACT, "제2조"))
        self.assertIn(OLD, text)
        self.assertIn(NEW, text)
        self.assertIn(RULE, text)
        self.assertIn("in force from 2020-10-01", text)
        self.assertEqual(record["citation_url"], "https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq=7002&efYd=20201001")

    def test_the_rule_of_an_act_published_before_the_first_day(self) -> None:
        """The service shows only rules of acts published after the day asked: the one of March is missing for a day in September."""
        self.compare("2020-09-30", "2020-10-01")
        self.assertIn(("get_law_as_of_date", {"law_id": ID, "date": "20200308", "no": "1"}), self.service.asked)

    def test_an_answer_that_quotes_it_passes(self) -> None:
        record, _ = self.compare("2020-09-30", "2020-10-01")
        file = self.file(record)
        words = OLD[2:].rstrip(".")
        answer = f"{ANSWER.format(words, file, 'day1')} “{RULE[RULE.index(')') + 2:].rstrip('.')}” [부칙]({file}#rule). {self.told(record)}"
        self.assertRegex(self.check(answer, "2020-09-30", "2020-10-01"), "^passed ")
        self.assertRegex(self.check(answer.replace("안전모를", "안전화를"), "2020-09-30", "2020-10-01"), "^blocked ")

    def test_same_words(self) -> None:
        record, _ = self.compare("2021-01-01")
        self.assertEqual(record["decision"], "same")
        self.assertEqual(record["gaps"], [kr.LATE])

    def test_ways_to_write_an_article(self) -> None:
        for said, label in (("6의3", "제6조의3"), ("제6조의3", "제6조의3"), ("6-3", "제6조의3"), ("제6조의3제1항", "제6조의3"), ("6", "제6조"), ("제6조 제2항", "제6조"), ("6조(2)", "제6조"), (unicodedata.normalize("NFD", "제6조의3"), "제6조의3"), ("별표 1의2", "별표 1의2"), ("별표1", "별표 1")):
            self.assertEqual(kr._wanted(said).label, label, said)
        for said in ("부칙", "부칙 제2조", "six", "6.3"):
            self.assertEqual(self.fails("text", ACT, "--article", said)[0], EXIT_USAGE, said)

    def test_ways_to_name_the_law(self) -> None:
        for said in (NAME, "자전거 대여법", unicodedata.normalize("NFD", NAME), "대여법", f"kr/{NAME}", "kr/mst-7002", f"https://www.law.go.kr/법령/{NAME}", f"https://www.law.go.kr/{quote('법령')}/{quote(NAME)}/{quote('제2조')}", f"https://www.law.go.kr/LSW/lsInfoP.do?lsId={ID}"):
            record, _ = self.run_law("text", said, "--article", "2")
            self.assertEqual(record["id"], ACT, said)
        self.typed = "x"
        record, _ = self.run_law("text", f"https://www.law.go.kr/법령/{NAME}/제2조의2")
        self.assertEqual(record["article"], "제2조의2")

    def test_a_name_alone_is_no_number(self) -> None:
        """A quotation that ends in the syllable for "law" would pass as the number of an act."""
        self.assertIsNone(recognise("다른 사람이 빌리는 방법"))
        self.assertIsNone(recognise(NAME))

    def test_names_with_dots(self) -> None:
        self.service.rows = [{"MST": "7002", "법령명": "자전거ㆍ전동차 대여법", "시행일자": "20201001"}]
        for dot in "·ㆍ・":
            self.assertEqual(self.run_law("text", f"자전거{dot}전동차 대여법", "--article", "2")[0]["id"], ACT)

    def test_an_english_name_is_not_guessed(self) -> None:
        for args in (("text", "Bicycle Rental Act", "--article", "2"), ("search", "Bicycle Rental")):
            code, said = self.fails(*args)
            self.assertEqual(code, EXIT_USAGE)
            self.assertIn("does not guess", said)
        self.assertEqual(self.service.asked, [])
        code, said = self.fails("text", "법률 제17100호", "--article", "2")
        self.assertEqual((code, "number of one act" in said), (EXIT_USAGE, True))

    def test_a_law_or_article_that_is_not_there(self) -> None:
        self.assertEqual(self.fails("text", "kr/999999", "--article", "2")[0], EXIT_NOT_FOUND)
        self.assertEqual(self.fails("text", "없는법", "--article", "2")[0], EXIT_NOT_FOUND)
        self.assertEqual(self.fails("text", ACT, "--article", "99")[0], EXIT_NOT_FOUND)
        self.assertEqual(self.fails("applicable", ACT, "--article", "99", "--event", "a=2020-01-01")[0], EXIT_NOT_FOUND)
        self.assertEqual(self.read, [], "the copy is not asked when the service answered")

    def test_an_article_added_later(self) -> None:
        record, text = self.compare("2020-09-30", article="2의2")
        self.assertEqual((record["decision"], record["act_status"]), ("choose", {"day1": "not_in_force", "today": "in_force"}))
        self.assertIn("no such provision", text)

    def test_deleted(self) -> None:
        record, text = self.run_law("text", ACT, "--article", "3")
        self.assertEqual(record["act_status"], "not_in_force")
        self.assertIn("deleted (삭제)", text)
        self.assertNotIn("제3조 삭제", text)

    def test_before_the_first_version_and_an_older_law_of_the_name(self) -> None:
        record, text = self.compare("2009-01-01")
        self.assertEqual((record["act_status"]["day1"], record["decision"]), ("not_yet_in_force", "choose"))
        self.assertIn("another law can have ruled", text)
        self.service.rows = [{"MST": "7002", "법령명": NAME, "시행일자": "20201001"}, {"MST": "50", "법령명": NAME, "시행일자": "19530809"}]
        old = self.service.get_law_as_of_date
        self.service.get_law_as_of_date = lambda **asked: old(**asked) | ({"법령ID": "900001"} if asked.get("mst") == "50" else {})
        self.assertIn("kr/900001", self.compare("2009-01-01")[1])

    def test_repealed(self) -> None:
        self.service.over = version("20220101", "20210701", "18200", "7009", "타법폐지")
        record, text = self.compare("2021-06-01", "2022-01-01")
        self.assertEqual((record["act_status"], record["decision"]), ({"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"}, "choose"))
        self.assertIn("the act is repealed from 20220101", text)
        self.assertIn("(18200,20210701)", text)

    def test_rewritten(self) -> None:
        self.service.versions = [FIRST, SPLIT, SECOND | {"제개정구분": "전부개정"}]
        self.assertIn("wholly rewritten", self.compare("2020-09-30")[1])

    def test_a_change_that_the_article_does_not_name(self) -> None:
        self.service.articles["20201001"]["제2조"] = article("제2조", NEW.partition(" <")[0], PAY)
        self.assertIn("제2조 changed with act 제17100호", self.compare("2020-09-30")[1])

    def test_an_act_with_two_starts_is_named_once(self) -> None:
        self.service.versions.append(SECOND | {"시행일자": "20220101", "ef_yd": "20220101", "mst": "7004"})
        self.service.articles["20220101"] = self.service.articles["20201001"]
        for rules in (self.service.rules, []):
            self.service.rules = rules
            text = self.compare("2020-09-30")[1]
            self.assertEqual(text.count("- **Note:** 제2조 changed with act 제17100호"), 1, text)
            self.assertIn("in force from 2020-10-01 and 2022-01-01. Its parts started on different days", text)

    def test_only_spaces_and_dates_differ(self) -> None:
        self.service.articles["20201001"]["제2조"] = article("제2조", OLD.replace("빌린 사람", "빌린사람") + " <개정 2020.3.9>", PAY)
        record, text = self.compare("2020-09-30")
        self.assertEqual(record["decision"], "same")
        self.assertIn("only spaces, dots or the dates of changes", text)

    def test_coming_versions_and_the_korean_day(self) -> None:
        self.service.versions = [*self.service.versions, version("20261226", "20261201", "21900", "7010")]
        self.service.articles["20261226"] = self.service.articles["20201001"]
        self.assertIn("1 published version of this law has not started, the next on 2026-12-26", self.compare("2021-01-01")[1])
        with mock.patch.object(kr, "_korean_day", lambda: "20261226"):
            self.assertIn("in Korea it is already 2026-12-26", self.compare("2021-01-01")[1])

    def test_the_list_of_articles(self) -> None:
        record, text = self.run_law("text", ACT)
        self.assertIn("### art-2-2 — 제2조의2: 전등 [CHECK: words not read", text)
        self.assertIsNone(record["unmerged_changes"])

    def test_a_long_list_comes_in_parts(self) -> None:
        held = [{"조문": f"제{n}조", "제목": "안전모"} for n in range(1, 251)]
        self.alter("get_law_as_of_date", 조문수=250, 조문목록=held[:100], 조문목록_잘림={"전체": 250, "안내": "x"})
        part = {"법령ID": ID, "시행일자": "20201001", "조문수": 250}
        self.service.get_article_list = lambda mst, ef_yd, offset: part | {"offset": offset, "조문목록": held[offset : offset + 100]}
        self.assertEqual(self.run_law("text", ACT)[1].count("### art-"), 250)
        for wrong in ({"offset": 0}, {"조문목록": []}, {"시행일자": "20200801"}, {"조문수": 100}):
            self.service.get_article_list = lambda mst, ef_yd, offset: part | {"offset": offset, "조문목록": held[offset : offset + 100]} | wrong
            self.assertEqual(self.fails("text", ACT)[0], EXIT_UPSTREAM, wrong)

    def test_an_annex_of_a_law_with_a_long_list(self) -> None:
        self.alter("get_law_as_of_date", 조문수=250, 조문목록=[{"조문": "제1조", "제목": "목적"}], 조문목록_잘림={"전체": 250, "안내": "x"})
        self.service.annexes["1"] = {"별표": "별표 1", "제목": "대여료", "구분": "별표", "전체줄수": 1, "실린줄수": 1, "본문": "하루 5,000원"}
        self.assertIn("5,000원", self.run_law("text", ACT, "--article", "별표 1")[1])

    def test_search(self) -> None:
        self.service.rows = [{"MST": "1", "법령명": f"{NAME} 시행령", "시행일자": "20210101", "제개정": "일부개정"}, {"MST": "2", "법령명": NAME, "시행일자": "20210101", "제개정": "일부개정"}, {"MST": "3", "법령명": NAME, "시행일자": "20300101", "제개정": "일부개정"}, {"MST": "4", "법령명": f"옛{NAME}", "시행일자": "19990101", "제개정": "타법폐지"}]
        rows = self.search("자전거")
        self.assertEqual([r["id"] for r in rows], ["kr/mst-2", "kr/mst-1", "kr/mst-4"])
        self.assertEqual(rows[2]["vigencia_agotada"], "S")

    def test_north_korea_is_another_country(self) -> None:
        self.assertNotIn("--in kr", json.dumps(find("North Korea")))


class Open(Korea):
    """What must never be called the same."""

    def noted(self, note: str, *days: str) -> tuple[dict[str, object], str]:
        for held in self.service.articles.values():
            held["제2조"] = article("제2조", OLD, note=note)
        return self.compare(*days)

    def test_a_part_that_starts_later_by_the_size_of_a_firm(self) -> None:
        note = "[시행일] 제2조제1항의 개정규정은 다음 각 호의 구분에 따른 날부터 시행한다.1. 자전거 300대 이상: 2021년 1월 1일2. 300대 미만: 2023년 1월 1일"
        record, text = self.noted(note, "2021-06-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("had not started for everybody on 2021-06-01", text)
        self.assertIn("starts on 2023-01-01", text)
        self.assertEqual(self.noted(note, "2023-01-01")[0]["decision"], "same")

    def test_other_notes(self) -> None:
        for note, day, decision in (
            ("[시행일:2021.7.1] 제2조제1항", "2021-06-30", "incomplete"), ("[시행일:2021.7.1] 제2조제1항", "2021-07-01", "same"), ("[시행일 미지정] 제2조제1항", "2021-07-01", "incomplete"),
            ("[법률 제17100호 제2조제1항의 개정규정은 2022년 12월 31일까지 유효함]", "2021-07-01", "incomplete"), ("[헌법불합치, 2017헌바1, 2019.4.11 제2조는 헌법에 합치되지 아니한다]", "2021-07-01", "incomplete"),
            ("[2016.1.6 법률 제13719호에 의하여 헌법재판소에서 위헌 결정된 이 조를 개정함]", "2021-07-01", "same"), ("[전문개정 2008.3.21]", "2021-07-01", "same"), ("[제1조의2에서 이동 <2008.3.21>]", "2021-07-01", "same"), ("[뜻을 모르는 말]", "2021-07-01", "incomplete"),
        ):
            with self.subTest(note, day=day):
                self.assertEqual(self.noted(note, day)[0]["decision"], decision)

    def test_a_note_inside_the_words(self) -> None:
        self.service.articles["20201001"]["제2조"] = article("제2조", OLD + " [시행일:2030.7.1]")
        self.assertEqual(self.compare("2021-01-01")[0]["decision"], "incomplete")

    def test_a_part_named_as_late_by_the_service(self) -> None:
        self.alter("get_law_as_of_date", **{"늦은_시행": [{"부분": "제2조제1항", "시행일자": "20270101"}]})
        self.assertEqual(self.compare("2021-01-01")[0]["decision"], "incomplete")
        self.alter("get_law_as_of_date", **{"늦은_시행": [{"부분": "제2조제7항", "시행일자": "20270101"}]})
        record, text = self.compare("2021-01-01")
        self.assertIn("It is not in the words of this day", text)
        self.assertNotEqual(record["decision"], "same")

    def test_words_that_name_a_later_change(self) -> None:
        self.service.articles["20200801"]["제2조"] = article("제2조", OLD + " <개정 2020.12.8>")
        record, text = self.compare("2020-09-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("already name a change published on 2020-12-08", text)

    def test_the_service_says_changed_and_the_words_are_the_same(self) -> None:
        self.alter("compare_law_versions", 대비={"요약": {"신설": 0, "개정": 1, "삭제": 0}})
        self.service.articles["20201001"]["제2조"] = article("제2조", OLD, PAY)
        self.assertEqual(self.compare("2020-09-30")[0]["decision"], "incomplete")

    def test_rules_that_could_not_be_read(self) -> None:
        self.service.articles["20201001"]["제2조"] = article("제2조", OLD + " <개정 2020.3.9>", PAY)
        self.alter("get_law_as_of_date", **{"부칙_적용례_경과조치": "확인 불가", "부칙_확인불가_사유": "x"})
        self.assertEqual(self.compare("2020-09-30")[0]["decision"], "incomplete")

    def test_a_date_in_a_korean_rule(self) -> None:
        self.assertEqual(_law.dates_in("이 규칙에 따른 서식은 2024년 3월 31일까지 쓸 수 있다"), ["20240331"])
        self.service.articles["20201001"]["제2조"] = article("제2조", OLD + " <개정 2020.3.9>", PAY)
        self.service.rules = [{"공포번호": "17100", "공포일자": "20200309", "내용": "제2조(경과조치) 2021년 6월 30일까지는 종전의 규정에 따른다."}]
        self.assertEqual(self.compare("2020-10-02")[0]["decision"], "choose")

    def test_fields_and_cuts_that_are_not_known(self) -> None:
        self.alter("get_law_as_of_date", 새로운_것="x")
        self.assertEqual(self.compare("2021-01-01")[0]["decision"], "incomplete")
        self.service.change = lambda tool, said: said
        for words in ({"항": [{"항번호": "①", "내용": OLD, "표": "x"}]}, {"항": [{"항번호": "①", "내용": OLD[:15] + "…"}]}, {"항": []}, {"그림": "x"}):
            self.service.articles["20201001"]["제2조"] = article("제2조", OLD) | words
            self.assertEqual(self.compare("2021-01-01")[0]["decision"], "incomplete", words)

    def test_pictures_tables_and_annexes(self) -> None:
        self.service.articles["20201001"]["제2조"] = article("제2조", '① 대여료는 다음 계산식에 따른다. <img src="http://www.law.go.kr/flDownload.do?flSeq=1"></img> 기준은 별표 1과 같다.')
        text = self.compare("2021-01-01")[1]
        self.assertIn(kr.IMAGE, text)
        self.assertIn("refers to an annex (별표1)", text)

    def test_annex(self) -> None:
        row = {"별표": "별표 1", "제목": "대여료", "구분": "별표", "전체줄수": 2, "실린줄수": 2, "본문": "■ 자전거대여법 [별표 1]\n│하루│5,000원│"}
        self.service.annexes["1"] = row
        record, text = self.compare("2021-01-01", article="별표 1")
        self.assertEqual((record["decision"], record["article"]), ("same", "별표 1"))
        self.assertIn("│하루│5,000원│", text)
        self.service.annexes["1"] = row | {"전체줄수": 2205}
        self.assertEqual(self.compare("2021-01-01", article="별표 1")[0]["decision"], "incomplete")
        self.assertEqual(self.fails("text", ACT, "--article", "별표 9")[0], EXIT_UPSTREAM)

    def test_an_answer_of_another_form_is_a_failure(self) -> None:
        """Never "not found", and never "the same"."""
        good = version("20201001", "20200309", "17100", "7002")
        for fields in (
            {"결과": "확인 불가"}, {"결과": "모름"}, {"법령ID": "900124"}, {"기준일": "20200101"}, {"적용버전": ...}, {"적용버전": good | {"시행일자": "20301001"}}, {"적용버전": good | {"다음_시행일자": "20210101"}},
            {"적용버전": good | {"mst": "1"}}, {"조문_원문": ...}, {"조문_원문": "x"}, {"조문_원문": article("제3조", OLD)}, {"조문_원문": article("제2조", OLD) | {"항": "x"}}, {"조문_원문": article("제2조", OLD) | {"항": [{"항번호": "①"}]}},
            {"결과": "없음", "요청_조문": "제3조"}, {"결과": "없음", "요청_조문": "제2조", "조문_원문": ..., "조문수": 0}, {"출처": "https://example.org/x"}, {"결과": "시행 전", "최초_시행본": FIRST}, {"결과": "폐지", "마지막_시행본": good | {"시행일자": "20301001"}},
        ):
            with self.subTest(fields):
                self.alter("get_law_as_of_date", **fields)
                code, said = self.fails("text", ACT, "--article", "2", "--as-of", "2022-01-01")
                self.assertEqual(code, EXIT_UPSTREAM, said)
                self.assertIn("official service of Korea failed", said)

    def test_errors_of_the_service(self) -> None:
        for body in (b"", b"<html>", b"[]", b'{"jsonrpc":"2.0","id":1}', b'{"error":{"code":-32603,"message":"x"}}', b'{"error":{"code":-32001,"message":"x"}}', b'{"result":{"content":[{"type":"text","text":"x"}]}}', b'{"result":{"isError":true,"content":[{"type":"text","text":"{}"}]}}'):
            self.assertTrue(kr._fault(body), body)
        event = 'event: message\ndata: {"result":{"content":[{"type":"text","text":"{\\"a\\":1}"}]}}\n\n'
        self.assertIsNone(kr._fault(event.encode()))

    def test_what_a_korean_quotation_leaves_out(self) -> None:
        body = "### art-6 — 제6조 [text of the act since 20201001]\n① 대여인(貸與人)은 정당한 사유 없이 대여를 거절하지 못한다. 다만, 비가 오면 그러하지 아니하다.\n② 빌린 사람은 자전거를 돌려주어야 한다."
        told = lambda q, line: doubts.of_quotation(body, q, line, "")  # noqa: E731
        self.assertIn("못한다", told("대여인(貸與人)은 정당한 사유 없이 대여를 거절하지", 1))
        self.assertIn("다만", told("대여인(貸與人)은 정당한 사유 없이 대여를 거절하지 못한다", 1))
        self.assertEqual(told("빌린 사람은 자전거를 돌려주어야 한다", 2), "")


# ---------------- the copy ----------------


RULES = {
    "9901": "부칙 <제9901호,2010.5.10>\n\n이 법은 2010년 6월 1일부터 시행한다.",
    "17100": "부칙 <제17100호,2020.3.9>\n\n제1조(시행일) 이 법은 2020년 10월 1일부터 시행한다.\n\n제2조(적용례) 이 법 시행 후 2030년 1월 1일부터 적용한다.",
    "17900": "부칙 <제17900호,2020.8.1>\n\n제1조(시행일) 이 법은 공포한 날부터 시행한다. 다만, 제1조의 개정규정은 공포 후 3개월이 경과한 날부터 시행한다.",
}
PATH = f"kr/{NAME}/법률.md"


class Copied(Korea):
    """The three acts in the order of their publication. The file of August already holds the words that began in October."""

    def setUp(self) -> None:
        super().setUp()
        self.service.down = "HTTP request failed: the service is away"
        self.history = [("a" * 40, FIRST, OLD), ("b" * 40, SECOND, NEW), ("c" * 40, SPLIT, NEW)]
        self.put()

    def put(self, rules: dict[str, str] = RULES, **head: str) -> None:
        rows, printed = [], []
        for sha, act, words in self.history:
            number, day = act["공포번호"].lstrip("0"), _law._iso_date(act["공포일자"])
            printed.append(rules[number])
            said = {"제목": NAME, "법령MST": act["mst"], "법령ID": f"'{ID}'", "공포일자": day, "공포번호": f"'{act['공포번호']}'", "시행일자": _law._iso_date(act["시행일자"]), "상태": "시행"} | head
            text = "---\n" + "".join(f"{k}: {v}\n" for k, v in said.items()) + f"---\n\n# {NAME}\n\n##### 제1조 (목적)\n\n이 법은 자전거 대여를 정한다.\n\n##### 제2조 (안전모)\n\n**①** {words[2:]}\n\n  1\\. 어린이\n\n## 부칙\n\n" + "\n\n".join(printed) + "\n"
            self.github[f"{kr_copy.RAW}/{sha}/{quote(PATH)}"] = text.encode()
            rows.append({"sha": sha, "commit": {"author": {"date": "1970-01-01T00:00:00Z"}, "message": f"법률: {NAME} ({act['제개정구분']})\n\n공포일자: {day}\n공포번호: {act['공포번호']}\n"}})
        self.github[f"{kr_copy.COMMITS}?path={PATH}&page=1"] = json.dumps(rows[::-1]).encode()

    def test_words_that_had_not_started_are_not_given(self) -> None:
        """By its header the file of August is the one of September, and it prints the words of October."""
        code, said = self.fails("text", f"kr/{NAME}", "--article", "2", "--as-of", "2020-09-15")
        self.assertEqual(code, EXIT_UPSTREAM)
        self.assertIn("act 제17100호, published on 2020-03-09, changed 제2조", said)
        self.assertEqual(self.run_law("text", f"kr/{NAME}", "--article", "1", "--as-of", "2020-09-15")[0]["act_status"], "in_force")

    def test_a_copy_never_looks_official(self) -> None:
        record, text = self.run_law("text", f"kr/{NAME}", "--article", "2", "--as-of", "2021-06-01")
        self.assertIs(record["official"], False)
        self.assertIn("UNOFFICIAL-COPY", str(record["path"]))
        self.assertIn("c" * 40, str(record["copy"]))
        self.assertIn("### art-2 — 제2조: 안전모 [CHECK: UNOFFICIAL COPY", text)
        self.assertIn("- **Source:** UNOFFICIAL COPY", text)
        self.assertNotIn(_law.CREDITS["kr"], text)
        self.assertIn("1. 어린이", text)
        self.assertIn("official", self.typed.splitlines()[-1])
        self.assertIn("UNOFFICIAL COPY", self.said)
        answer = f"“{NEW[2:].partition('.')[0]}” [제2조]({self.file(record)})."
        self.assertRegex(self.general(answer), "^blocked .*not from an official source")

    def test_a_comparison_from_the_copy(self) -> None:
        record, text = self.compare("2020-09-15", "2021-06-01", act=f"kr/{NAME}")
        self.assertEqual((record["official"], record["decision"], record["act_status"]["day1"]), (False, "incomplete", "unknown"))
        self.assertIn("- **Source:** UNOFFICIAL COPY", text)
        self.assertNotIn(_law.CREDITS["kr"], text)
        self.assertIn("Do this again when the official service is back", text)
        self.assertIn("[the words of 2020-09-15 are not known]", text)
        self.service.down = ""
        again, _ = self.compare("2020-09-15", "2021-06-01", act=f"kr/{NAME}")
        self.assertIs(again["official"], True)
        self.assertNotEqual(again["path"], record["path"], "an official file is never overwritten by a copy")

    def test_no_mixture(self) -> None:
        """The service fails at the last day: all days come from the copy then."""
        self.service.down = ""
        real = self.service.get_law_as_of_date
        self.service.get_law_as_of_date = lambda **asked: real(**asked) if asked["date"] < "20260101" else {"code": -32603, "message": "x"}
        record, text = self.compare("2021-06-01", "2022-06-01")
        self.assertIs(record["official"], False)
        self.assertNotIn("law.go.kr/LSW/lsInfoP.do?lsiSeq", text)

    def test_the_copy_is_not_asked_after_an_answer(self) -> None:
        self.service.down = ""
        self.compare("2009-01-01")
        self.fails("text", ACT, "--article", "99")
        self.service.over = version("20220101", "20210701", "18200", "7009", "폐지")
        self.compare("2023-01-01")
        self.assertEqual(self.read, [])

    def test_when_it_cannot_take_the_place(self) -> None:
        for args in (("text", ACT, "--article", "2"), ("text", "kr/없는법", "--article", "2"), ("text", f"kr/{NAME}", "--article", "별표 1"), ("text", f"kr/{NAME}"), ("text", f"kr/{NAME}", "--article", "2", "--as-of", "2010-05-01"), ("applicable", f"kr/{NAME}", "--article", "99", "--event", "a=2021-06-01")):
            with self.subTest(args):
                code, said = self.fails(*args)
                self.assertEqual(code, EXIT_UPSTREAM)
                self.assertIn("This says nothing about the law", said)

    def test_headers_and_order_have_to_fit(self) -> None:
        for head in ({"공포번호": "'1'"}, {"시행일자": "''"}, {"상태": "폐지"}, {"법령ID": "x"}):
            with self.subTest(head):
                self.put(**head)
                self.assertEqual(self.fails("text", f"kr/{NAME}", "--article", "2")[0], EXIT_UPSTREAM)
        self.history = [self.history[0], self.history[2], self.history[1]]
        self.put()
        self.assertIn("order of publication", self.fails("text", f"kr/{NAME}", "--article", "2")[1])

    def test_a_start_that_is_not_told(self) -> None:
        self.put(RULES | {"17100": RULES["17100"].replace("시행한다.", "시행한다. <단서 생략>")})
        self.assertEqual(self.fails("text", f"kr/{NAME}", "--article", "2", "--as-of", "2026-01-01")[0], EXIT_UPSTREAM)
        self.assertEqual(self.run_law("text", f"kr/{NAME}", "--article", "1", "--as-of", "2026-01-01")[0]["act_status"], "in_force")

    def test_clauses_on_the_start(self) -> None:
        for clause, day in (
            ("이 법은 공포한 날부터 시행한다.", "20200309"), ("이 법은 공포 후 6개월이 경과한 날부터 시행한다.", "20200911"), ("이 법은 공포후 6월이 경과한 날부터 시행한다.", "20200911"), ("이 법은 공포 후 1년이 경과한 날부터 시행한다.", "20210311"),
            ("이 법은 2021년 7월 1일부터 시행한다.", "20210701"), ("이 법은 공포한 날부터 시행한다. 다만, 제3조의 개정규정은 2022년 1월 1일부터 시행한다.", "20220101"),
            ("이 법은 공포한 날부터 시행한다. 다만, 제3조의 개정규정은 대통령령으로 정하는 날부터 시행한다.", kr_copy.NEVER), ("이 법은 공포한 날부터 시행한다. <단서 생략>", kr_copy.NEVER), ("이 법은 같은 법의 효력이 생기는 날부터 시행한다.", kr_copy.NEVER),
        ):
            self.assertEqual(kr_copy._begun(clause, "20200309"), day, clause)

    def test_where_a_law_stands(self) -> None:
        self.assertEqual(kr_copy.paths("소득세법 시행령"), ["kr/소득세법/시행령.md"])
        self.assertEqual(kr_copy.paths("일·가정 양립법")[0], "kr/일ㆍ가정양립법/법률.md")


if __name__ == "__main__":
    unittest.main()
