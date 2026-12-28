"""What the checks have to know about a language written without spaces: numbers and dates in kanji, where a quotation may
stop, and what the sentence says after it. The laws of Taiwan are read with it too, for the signs that Chinese shares. Nothing here changes a text; it only tells where a cut would change its sense."""
from __future__ import annotations

from datetime import date
import re

CHARACTER = r"[々〇\u3041-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003ffff]"
WRITTEN = re.compile(CHARACTER)
_DIGIT = "〇一二三四五六七八九"
DIGITS = f"[{_DIGIT}零十百千]"
_TENS = {"十": 10, "百": 100, "千": 1000}
_NUMERAL = re.compile(r"[\d〇零一二三四五六七八九十百千万億兆]")
_ERAS = {"明治": 1867, "大正": 1911, "昭和": 1925, "平成": 1988, "令和": 2018, "民國": 1911}
_NUMBER = rf"(?:{DIGITS}+|元|\d+)"
_DATE = re.compile(rf"(?:({'|'.join(_ERAS)})({_NUMBER})|(\d{{4}}))年({_NUMBER})月({_NUMBER})日")

# "Not" stands at the end of a Japanese word: できる / できない. A quotation that stops before it says the opposite.
_NOT = r"(?:ない(?!し)|なく|なかつた|なかった|なけれ|ません|ざる|ず(?![つれ])|ぬ)"
_NOT_NEXT = re.compile(rf"(?:[ぁ-ん]{{0,3}}?|[ぁ-ん]?ては(?:なら|いけ)){_NOT}")
_BRANCH = re.compile(rf"[のノ之]{DIGITS}")  # 第三十九条 | の二 is another article, as 第九條 | 之一 in Chinese, 三分 | の二 another share
_INNER = re.compile(r"[ゃゅょっャュョッァィゥェォー]")  # never begins a word
_KATAKANA = re.compile(r"[ァ-ヺー]")
_ENDS = re.compile(r"。(?![）」』)]|[^（）]*）)")  # a full stop inside brackets does not end the sentence
_EXCEPT = re.compile(r"ただし|但し|但シ|を除[くきい]|ヲ除|この限りで[なは]|此ノ限ニ|に限[りる]|にかかわらず|に関わらず|不在此限|[，；]但|除[^。；]{1,80}外[，、]")
_ENDS_WITH_NOT = re.compile(r"(?<!なければなら)(?<!なくてはなら)(?:ない|ません|ぬ)(?:(?:もの|こと)とする|ものである)?$")


def number(text: str) -> int | None:
    """三十九, 三九 and 39 are the same number; 元 is the first year of an era."""
    text = text.replace("零", "〇")
    if text == "元":
        return 1
    if text.isdecimal():
        return int(text)
    if not re.fullmatch(f"{DIGITS}+", text):
        return None
    if not any(c in _TENS for c in text):
        return int("".join(str(_DIGIT.index(c)) for c in text))
    total = held = 0
    for c in text:
        if c in _TENS:
            total += (held or 1) * _TENS[c]
            held = 0
        else:
            held = _DIGIT.index(c)
    return total + held


def dates(text: str) -> set[str]:
    """Dates such as 令和四年四月一日, 中華民國一百零五年一月一日 or 2022年4月1日, as YYYYMMDD."""
    out = set()
    for era, year, western, month, day in _DATE.findall(text):
        try:
            out.add(date(int(western) if western else _ERAS[era] + number(year), number(month), number(day)).strftime("%Y%m%d"))
        except ValueError:
            continue
    return out


def size(text: str) -> int:
    """The length of a quotation. A Japanese character holds about as much as two letters."""
    return len(text) + len(WRITTEN.findall(text))


def splits(text: str, at: int) -> bool:
    """Whether a quotation that begins or ends here would cut a word or a number, or leave the "not" of its verb behind.
    Without spaces nobody can tell this for each word; these are the cuts that turn the sense round."""
    before, after = text[at - 1], text[at]
    if _NUMERAL.match(before) and (_NUMERAL.match(after) or after in "・．" and _NUMERAL.match(text[at + 1 : at + 2])):
        return True
    if before in "・．" and _NUMERAL.match(text[at - 2 : at - 1]) and _NUMERAL.match(after):
        return True
    if not WRITTEN.match(before) or not WRITTEN.match(after):
        return before.isalnum() and after.isalnum() and not (WRITTEN.match(before) or WRITTEN.match(after))
    return bool(
        _INNER.match(after)
        or _KATAKANA.match(before) and _KATAKANA.match(after) and re.search(r"[ァ-ヺー]{2}$", text[max(0, at - 2) : at])
        or before in "不未非無毋勿" and re.match(r"[\u4e00-\u9fff]", after)
        or before in "条條項号章節款目編分表" and _BRANCH.match(text, at)
        or _NOT_NEXT.match(text, at)
    )


def left_out(quote: str, skipped: str, after: str) -> str:
    """The exception or the "not" that a quotation leaves out, in what it skips or in the rest of its sentence."""
    if found := _EXCEPT.search(skipped) or re.search(_NOT, skipped):
        return skipped[max(0, found.start() - 30) : found.start() + 60].strip()
    end = None if quote.endswith("。") else _ENDS.search(after)
    rest, following = ("", after) if quote.endswith("。") else (after[: end.start()], after[end.end() :]) if end else (after, "")
    if found := _EXCEPT.search(rest) or _ENDS_WITH_NOT.search(rest):
        return rest[max(0, found.start() - 30) : found.start() + 60].strip()
    if re.match(r"ただし|但", following.lstrip()):  # the exception is a sentence of its own, right after the rule
        return _ENDS.split(following.lstrip(), maxsplit=1)[0][:90]
    return ""
