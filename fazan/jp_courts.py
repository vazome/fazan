"""Decisions of the Supreme Court of Japan, from its own site: `fazan law courts search|text jp ...`."""
from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any
import unicodedata
from urllib.parse import urlencode

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, info
from fazan.const_courts import BELOW, OWN, SEPARATE, TOOL, Court, Decision, Found, Page, Query, _absent, _several, _unread
from fazan.passages import note
from fazan.pdfium import Cuts

JP = "https://www.courts.go.jp/hanrei/"
JP_COURT = "Supreme Court of Japan"
JP_SHOWN = 30  # results on a page
JP_NUMBER = r"(?:昭和|平成|令和) ?(?:元|\d{1,2}) ?年? ?[(（][^()（）\d\s]{1,3}[)）] ?第? ?\d{1,5} ?号?"
JP_ADDRESS = r"//(?:www\.)?courts\.go\.jp/(?:hanrei/\d+/detail2\b|app/hanrei_jp/detail2\?id=\d+|assets/hanrei/hanrei-pdf-\d+\.pdf)"
JP_NOTE = note("courts.go.jp")
# How the form of the site names the marks of the cases that reach the Supreme Court.
_JP_MARKS = {
    "あ": 1, "き": 4, "さ": 7, "し": 8, "す": 9, "せ": 10, "そ": 11, "つ": 13, "ね": 15, "ひ": 18, "み": 21, "め": 23, "も": 24, "ゆ": 26, "れ": 28, "を": 31, "ア": 33, "オ": 35, "ク": 37, "テ": 43, "ネ": 46,
    "マ": 53, "ム": 55, "モ": 56, "ヤ": 58, "ヨ": 59, "ラ": 60, "レ": 63, "ワ": 64, "医へ": 67, "許": 71, "行ウ": 76, "行ケ": 79, "行コ": 80, "行ス": 82, "行ツ": 86, "行テ": 87, "行ト": 88, "行ナ": 89, "行ニ": 90, "行ヒ": 91,
    "行フ": 92, "受": 94, "上告": 100, "選": 105, "秩ち": 106, "分": 109, "分ク": 110,
}
_JP_ERAS = (("令和", "20190501"), ("平成", "19890108"), ("昭和", "19261225"))
_JP_CASE = re.compile(r"(昭和|平成|令和)(元|\d{1,2})年?\(([^()\d]{1,3})\)第?(\d{1,5})号?")
_JP_ITEM = re.compile(r"第?[０-９\d]{1,2}|[一二三四五六七八九十]{1,3}|[(（][０-９\d一二三四五六七八九十ア-ン]{1,3}[)）]|[ア-ン]|[①-⑳]")  # the number of a paragraph, on a line of its own
_JP_JUDGE = re.compile(r"(?:(?<=。)|^)(?=裁判官[^。「」]{1,120}?の[^。「」の]{0,4}意見(?:の要旨)?は[、，]?(?:次|左|以下)の(?:とおり|通り))")
_JP_BELOW = re.compile(r"(?:\S{1,5} )?(?:原審|原々審|第[１1一]審)は[、，][^。]*(?:した|している|する|いう|である)。|(?:\S{1,5} )?(?:論旨|所論)は[、，][^。]*(?:いう|主張する|いうもの|いうの)(?:である)?。")
_JP_TURN = re.compile(r"(?<=。)(?=しかし|しかるに|もっとも|けれども|そうすると|そこで|よって|したがって|(?:論旨|所論)は[、，]?(?:いずれも)?(?:採用|理由))")
_JP_LIST = re.compile(r"[^。]*(?:次|以下|左)の(?:とおり|通り|ように)")
_JP_SECTION = re.compile(r"(?:(?P<figure>第?[０-９\d]{1,2}|[一二三四五六七八九十]{1,3})|(?P<brackets>[(（][^()（）]{1,3}[)）])|(?P<kana>[ア-ン])|(?P<circle>[①-⑳])) ")
_JP_ANSWER = re.compile(r"(?:\S{1,5} )?(?:しかし|しかるに|けれども)[^。]*(?:原審|原判決|(?:上記|右|前記|以上)の?(?:認定)?判断)|(?:\S{1,5} )?(?:原審の|原判決の)?(?:上記|右|前記|以上の?)(?:認定)?判断は")


def _jp_plain(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def _jp_case(text: str) -> tuple[str, str, str, str] | None:
    """Era, year, mark and number of a case: 平成２４年（受）第２２８０号 and 平成24(受)2280 are the same."""
    m = _JP_CASE.search(_jp_plain(text))
    return (m[1], "1" if m[2] == "元" else str(int(m[2])), m[3], str(int(m[4]))) if m else None


def _jp_parse(asked: str) -> tuple[str, Any] | None:
    if re.search(JP_ADDRESS, asked, re.I):
        return "page", re.findall(r"(?:hanrei/|id=|pdf-)(\d+)", asked)[-1]
    case = _jp_case(asked) if re.fullmatch(rf"(?:.{{0,40}}? )?{JP_NUMBER}", " ".join(asked.split())) else None
    return ("case", case) if case else None


def _jp_get(path: str) -> Page:
    status, body, headers, final = cached_get(JP + path, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    if status == 404:
        die(f"the site of the {JP_COURT} has no page {JP}{path}, which does not show that there is no such decision", EXIT_NOT_FOUND, tool=TOOL)
    doc = _law._html_doc(body, headers) if status == 200 and body.strip() else None
    if doc is None:
        die(f"the site of the {JP_COURT} answered HTTP {status} without a page, which says nothing about its decisions: {JP}{path}", EXIT_UPSTREAM, tool=TOOL)
    return Page(body, headers[RETRIEVED_AT], final, doc)


def _jp_iso(text: str) -> str:
    """平成25年4月9日 as 2013-04-09."""
    m = re.search(r"(昭和|平成|令和)(元|\d{1,2})年(\d{1,2})月(\d{1,2})日", _jp_plain(text))
    return f"{int(dict(_JP_ERAS)[m[1]][:4]) - 1 + (1 if m[2] == '元' else int(m[2])):04d}-{int(m[3]):02d}-{int(m[4]):02d}" if m else ""


def _jp_day(side: str, day: str) -> dict[str, str]:
    era, start = next((e for e in _JP_ERAS if day >= e[1]), _JP_ERAS[-1])
    return {f"filter[judge{part}{side}]": value for part, value in (("Gengo", era), ("Year", str(int(day[:4]) - int(start[:4]) + 1)), ("Month", str(int(day[4:6]))), ("Day", str(int(day[6:]))))}


def _jp_rows(options: dict[str, str]) -> tuple[list[dict[str, str]], int]:
    page = _jp_get("search2/index.html?" + urlencode({"courtCaseType": "1", **options}))
    said = [" ".join(t.split()) for t in page.doc.xpath("//text()[not(ancestor::script)]")]  # type: ignore[union-attr]
    if "該当する裁判例がありませんでした。" in said:
        return [], 0
    count = next((int(m[1].replace(",", "")) for t in said if (m := re.match(r"([\d,]+)件中 [\d,]+～[\d,]+件を表示", t))), 0)
    rows = []
    for row in page.doc.xpath('//tr[.//a[contains(@href, "/detail2/")]]'):  # type: ignore[union-attr]
        told = [" ".join(p.text_content().split()) for p in row.xpath(".//td//p")]
        number, name = (told[0].split(" ", 1) + [""])[:2] if told else ("", "")
        day, which = _jp_iso(told[1]) if len(told) > 1 else "", re.search(r"(\d+)/detail2/", row.xpath('string(.//a[contains(@href, "/detail2/")]/@href)'))
        if not _jp_case(number) or not day or not which:
            _unread(JP_COURT, page.url, "a row without its number or day")
        rows.append({"id": number, "decision_date": day, "title": f"{name}: {told[1].partition(' ')[2]}"[:200], "citation_url": f"{JP}{which[1]}/detail2/index.html", "ask": number})  # type: ignore[index]
    if not rows or count < len(rows):
        _unread(JP_COURT, page.url, f"{count or 'no'} results, {len(rows)} rows")
    return rows, count


def _jp_paragraphs(text: str) -> list[str]:
    """The text of the PDF, which breaks each line where the page ends, put together again. A line that may go on is joined: words that stand together stay together."""
    def width(line: str) -> float:
        return sum(1 if unicodedata.east_asian_width(c) in "WFA" else 0.5 for c in line)

    out: list[str] = []
    before = ""  # the line above, as it was printed
    for line in (re.sub(r"(?<=[ぁ-ヿ一-鿿々、。]) (?=[ぁ-ヿ一-鿿々])", "", x.strip()) for x in text.replace("\f", "\n").splitlines()):
        if not line or re.fullmatch(r"[-－―] ?[\d０-９]{1,3} ?[-－―]", line):
            continue
        if re.fullmatch("[ぁ-ん]{1,6}", line) and width(before) >= 27 and not before.endswith("。"):
            continue  # how a rare character is read, printed small above it: the end of a sentence has its 。
        if line == "文" and before == "主" or line == "由" and before == "理":
            out[-1] += line
        elif before and _JP_ITEM.fullmatch(before):
            out[-1] += f" {line}"
        elif before and not before.endswith(("。", "）", "」")) and re.match("[ぁ-ん]", line):
            out[-1] += line
        elif before and width(before) >= (35 if before.endswith("。") else 27) and not (_JP_ITEM.fullmatch(line) and before.endswith("。")):
            out[-1] += line
            if _JP_ITEM.fullmatch(line):  # a number inside a sentence, as in 前記２(1)のとおり: the next line goes on with it
                line = before
        else:
            out.append(line)
        before = line
    return out


def _jp_speakers(lines: list[str]) -> list[str]:
    """Headings above the opinions of single judges, and above what the court tells of the court below and of the appeal."""
    out: list[str] = []
    apart = below = listed = False
    level = ""

    def step(part: str) -> str:
        return m.lastgroup or "" if (m := _JP_SECTION.match(part)) else ""

    for paragraph in (part for line in lines for part in _JP_JUDGE.split(line) if part):
        if _JP_JUDGE.match(paragraph):
            out.append(SEPARATE)
            apart = True
        if apart:
            out.append(paragraph)
            continue
        for part in _JP_TURN.split(paragraph):
            if _JP_BELOW.match(part):
                out += [] if below else [BELOW]
                below = True
                out.append(part)
                listed, level = bool(_JP_LIST.match(part)), step(part)
                continue
            # What follows "judged as follows" is all of the court below, until the next section of the same rank or the answer of the court.
            if below and not (listed and not _JP_ANSWER.match(part) and step(part) not in {"figure", level} - {""}):
                out.append(OWN)
                below = False
            out.append(part)
    return out


def _jp_read(ref: tuple[str, Any]) -> Decision:
    kind, which = ref
    if kind == "case":
        era, year, mark, number = which
        asked = f"{era}{year}({mark}){number}"
        if mark not in _JP_MARKS:
            die(f"({mark}) is no mark of a case at the {JP_COURT}: Fazan reads only its decisions, such as 平成24(受)2280, and none of the lower courts", EXIT_USAGE, tool=TOOL)
        rows, _ = _jp_rows({"filter[jikenGengo]": era, "filter[jikenYear]": year, "filter[jikenCode]": str(_JP_MARKS[mark]), "filter[jikenNumber]": number})
        rows = [r for r in rows if _jp_case(r["id"]) == which]
        if not rows:
            die(f"the site of the {JP_COURT} shows no decision {asked}. It does not hold all decisions, and none of the lower courts is looked for here, so this does not show that there is none", EXIT_NOT_FOUND, tool=TOOL)
        if len(rows) > 1:
            _several(JP_COURT, asked, [(r["citation_url"], f"{r['decision_date']}, {r['title'][:80]}") for r in rows])
        which = rows[0]["citation_url"].split("/")[-3]
    else:
        asked = f"with the page {which}"
    page = _jp_get(f"{which}/detail2/index.html")
    url = f"{JP}{which}/detail2/index.html"
    told = {str(m.get("name")): " ".join(str(m.get("content")).split()) for m in page.doc.xpath("//meta[@name and @content]")}  # type: ignore[union-attr]
    shown = {" ".join(d.xpath("string(./dt)").split()): " ".join(d.xpath("string(./dd)").split()) for d in page.doc.xpath("//dl[dt and dd]")}  # type: ignore[union-attr]
    case, day, court = _jp_case(told.get("composite_jiken_number", "")), _jp_iso(told.get("judge_date_wareki", "")), told.get("court_name", "")
    if not court.startswith("最高裁判所"):
        _absent(JP_COURT, asked, url, "the page names no bench of the Supreme Court")
    if not case or kind == "case" and case != ref[1]:
        _absent(JP_COURT, asked, url, f"it is headed {told.get('composite_jiken_number') or 'without a number'}")
    if not day or told.get("judge_date", "")[:10] != day:
        _absent(JP_COURT, asked, url, "the page gives no clear day")
    if not told.get("pdf_url", "").endswith(f"/hanrei-pdf-{which}.pdf"):
        _absent(JP_COURT, asked, url, "the page links no text of this decision")
    status, body, headers, final = cached_get(f"https://www.courts.go.jp/assets/hanrei/hanrei-pdf-{which}.pdf", timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=2.0, tool=TOOL)
    lines = _jp_paragraphs((cuts := Cuts()).plain(_law.pdf_text(body))) if status == 200 and body.startswith(b"%PDF") else []
    if sum(map(len, lines)) < 80:
        die(f"the site of the {JP_COURT} gave no text for this decision (HTTP {status}); the user can open the page: {url}", EXIT_UPSTREAM, tool=TOOL)
    # The newer texts open with the number and the day; the older ones begin with the order.
    head = _jp_plain("".join(lines[:6]))
    if (named := re.findall(_JP_CASE, head)) and case not in {_jp_case(f"{e}{y}({m}){n}") for e, y, m, n in named}:
        _absent(JP_COURT, asked, url, "its text carries another number")
    # The PDF mixes the order of the names at the end.
    signed = next((n for n in range(len(lines) - 1, 5, -1) if re.match(r"[(（]?裁判長裁判官", lines[n])), len(lines))
    names = " ".join(lines[signed:])
    out = _jp_speakers(lines[:signed])
    if SEPARATE not in out and re.search(r"の(?:各)?(?:反対|補足|少数)?意見がある|(?:反対|補足)意見は", "".join(lines)):
        info("WARNING: the text speaks of an opinion of a single judge, and Fazan did not find where it begins: see whose words you quote", tool=TOOL)
    if BELOW in out:
        info(f"what stands under \"{BELOW[3:]}\" is what the court tells of the judgment below or of the appeal. Fazan knows such places by their first words and can miss some: look for 原審, 論旨 and 所論", tool=TOOL)
    info("the site puts letters such as Ａ for names and says that its text may differ from the original. Fazan leaves out the small readings above rare characters", tool=TOOL)
    notes = [f"{JP_NOTE}{label}: {shown[label]}" for label in ("判示事項", "裁判要旨", "参照法条") if shown.get(label)] + ([f"{JP_NOTE}the judges, in the order in which the PDF gives them: {names}"] if names else [])
    number = told["composite_jiken_number"]
    return Decision(
        number, day, told.get("judge_type_name", ""), [f"## {court}, {number}, {told.get('jiken_name', '')}", *map(cuts.shown, out), *notes], Page(body, headers[RETRIEVED_AT], final), url, ".pdf",
        fields={"court": f"{court} ({JP_COURT})", "case_name": told.get("jiken_name") or None, "outcome": told.get("judge_result_name") or None, "reported_as": shown.get("判例集等巻・号・頁") or None, "separate_opinions": out.count(SEPARATE)},
        file=f"{day}_{which}",
    )


def _jp_search(q: Query) -> Found:
    words = [w.strip('"') for w in re.findall(r'"[^"]+"|\S+', q.words)]
    if not 1 <= len(words) <= 2:
        die("the search of the Supreme Court of Japan takes one word or two, in Japanese, such as 借家権 看板", EXIT_USAGE, tool=TOOL)
    options = {"query1": words[0], "query2": words[1] if len(words) > 1 else ""}
    if q.first or q.last:
        options |= {"filter[judgeDateMode]": "2", **_jp_day("From", max(q.first or "0", "19470803")), **_jp_day("To", q.last or f"{datetime.now(timezone.utc):%Y%m%d}")}
    rows, total = _jp_rows(options)
    if any(q.first and r["decision_date"].replace("-", "") < q.first or q.last and r["decision_date"].replace("-", "") > q.last for r in rows):
        _unread(JP_COURT, JP, "decisions of other days than those asked for")
    return Found(rows[: q.limit], total, "the newest first", f"the first {JP_SHOWN} at most")


COURTS = {
    "jp": Court(
        "Supreme Court of Japan", "Japanese", "not said: published by the court, with names replaced",
        "Courts in Japan (https://www.courts.go.jp/hanrei/)", "Judgments are free of copyright in Japan; the site asks that its content is not changed", "平成24(受)2280", _jp_parse, _jp_read, _jp_search,
        "one word or two, in Japanese, and both are in the decision",
        most=JP_SHOWN,
    ),
}
