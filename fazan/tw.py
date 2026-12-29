"""Taiwanese law from the Laws & Regulations Database of the Ministry of Justice: `fazan law tw search|text|applicable`.

The site keeps the text of an act after each of its changes, under the day the change was promulgated. That is not the day it
started: the history of the act (沿革) says when a change starts if this is not the third day after promulgation, which is the rule
of articles 13 and 14 of the Central Regulation Standard Act (中央法規標準法). A text also holds changes that have not started. So the
wording of a day is put together here from the history, and each change is looked for in the texts before and after it.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
from datetime import date
import re
from typing import Any, Callable, Iterable
import unicodedata

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.japanese import DIGITS, number
from fazan.passages import RULES, SECTION, heading, note
from fazan.quotes import cut
from fazan.starts import NEVER, Start, on_day, plus, wide

TOOL = "law"
SITE = "https://law.moj.gov.tw"
NOTHING, UNREAD = "[no words on this date]", "[not known]"
MAX_RULES = 8
MAX_STALE = 14  # the site adds the changes of a week on the Friday after it
_N = rf"(?:{DIGITS}+|元|\d+)"
_DATE = re.compile(rf"(?:中華)?(?:民國)?({_N})年({_N})月({_N})日")
_LATER = re.compile(rf"[公發][布佈]之?日?[起後]?(?:({_N})年)?(?:({_N})個?月)?後?(?:\(([^)]*)\))?施行")
_ISSUED = re.compile(rf"(?<![自定於至年前後])中華民國{_N}年{_N}月{_N}日(?=[^;。]{{0,80}}?(?:號|令|國民政府|公[布佈]))")
_CHANGES = re.compile(r"(?:制定|訂定|修正|增訂|刪除|廢止).{0,4}(?:公[布佈]|發[布佈])|(?:公[布佈]|發[布佈]).{0,4}(?:制定|訂定|修正|增訂|刪除|廢止)")
_LISTED = re.compile(r"第([\d\-、~]+)條(?:之(\d+))?")
# What a ruling says when it takes words of the law away. "尚未牴觸憲法" and "尚無違背" say the opposite.
_STRIKES = re.compile(r"失其效力|不再適用|(?<!無)不符|(?<![未無不生])(?:牴觸|違反)(?:憲法|第)|(?<![未無不])違憲")
Key = tuple[int, ...]


# ---------------- numbers and dates ----------------


def _day(found: re.Match[str]) -> str:
    try:
        return date(number(found[1]) + 1911, number(found[2]), number(found[3])).strftime("%Y%m%d")
    except ValueError:
        return ""


def days_in(text: str) -> list[str]:
    """Dates in the years of the Republic, with or without its name: 一百零五年一月一日 is 1 January 2016."""
    return [d for found in _DATE.finditer(text) if (d := _day(found))]


def _flat(text: str) -> str:
    """One line without spaces, its brackets, figures and commas in one form."""
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", text)).replace("～", "~").replace(",", "，")


def _key(text: str) -> Key:
    return tuple(int(n) for n in text.split("-"))


def _named(text: str) -> list[tuple[Key, Key, bool]]:
    """The articles a text names, as (first, last, whether only a part of it): 第36~38條, 第2、9條, 第三十條之一第一項."""
    out = []
    plain = re.sub(rf"第({DIGITS}+)條(?:之({DIGITS}+))?", lambda m: f"第{number(m[1])}{f'-{number(m[2])}' if m[2] else ''}條", text)
    for found in _LISTED.finditer(plain):
        part = bool(re.match(r"第[^條]{1,4}[項款]|[但前後]段|但書", plain[found.end() :]))
        for one in filter(None, found[1].split("、")):
            ends = [_key(e) for e in one.split("~") if re.fullmatch(r"\d+(?:-\d+)*", e)]
            if ends:
                out.append((ends[0], ends[-1], part))
    return out


def _holds(named: Iterable[tuple[Key, Key, bool]], key: Key) -> bool:
    return any(first <= key <= last for first, last, _ in named)


# ---------------- when a change starts ----------------


def _starts(clause: str, made: str) -> list[Start]:
    """Every start that a clause gives."""
    out = []
    for found in _LATER.finditer(clause):
        if found[1] or found[2]:
            exact = days_in(found[3] or "")
            months = (number(found[1]) * 12 if found[1] else 0) + (number(found[2]) if found[2] else 0)
            first = plus(made, months=months)
            out.append(on_day(exact[0]) if exact else Start(first, plus(first, 2)))
        else:
            out.append(on_day(plus(made, 2)))
    clause = _LATER.sub("", clause)
    clause = re.sub(r"\([^)]*\)", "", clause)
    if re.search(r"自(?:公|發)[布佈]之?日起?生效", clause):
        out.append(on_day(plus(made, 2)))
    for found in re.finditer(rf"自({_DATE.pattern})起?[^，;。]{{0,4}}?(?:施行|生效)|溯自({_DATE.pattern})", clause):
        if exact := days_in(found[0]):
            out.append(on_day(exact[0]))
    if re.search(r"施行日期[^;。]{0,30}定之|以命令定之", clause):
        out.append(Start(made, NEVER))
    return out


def _start_of(clause: str, key: Key, made: str) -> Start | None:
    """When a change of this provision starts by a clause; None when the clause says nothing about it."""
    every = _starts(clause, made)
    if not every:
        return None
    pieces: list[tuple[list[tuple[Key, Key, bool]], str]] = []
    held = ""
    for piece in re.split(r"(?<=[，;。])", clause):
        held += piece
        if _starts(held, made):
            pieces.append((_named(held), held))
            held = ""
    mine = [(named, text) for named, text in pieces if _holds(named, key)]
    general = [text for named, text in pieces if not named or re.search("其餘|其他", text)]
    if not mine:
        found = [s for text in general for s in _starts(text, made)]
        return found[0] if len(found) == 1 else wide(every)
    whole = [text for named, text in mine if not re.search("[除但]|其餘", text) and not any(part for first, last, part in named if first <= key <= last)]
    if len(mine) == 1 and whole and len(found := _starts(whole[0], made)) == 1:
        return found[0]
    alone = re.match(r"除(.+?)(?:條文)?外", mine[0][1]) if len(mine) == 1 else None
    if alone and _holds(_named(alone[1]), key) and not _starts(alone[1], made):
        return Start(made, NEVER)  # "除第6、54條條文外,其餘條文定自...施行": this one is left open
    # What the clause says of other articles by name does not touch this one.
    return wide([s for named, text in pieces if not named or _holds(named, key) or re.search("其餘|其他", text) for s in _starts(text, made)])


# ---------------- the history ----------------


@dataclass(frozen=True)
class Row:
    """One step in the history of an act, with the text the site keeps of it."""

    made: str
    serial: int  # among the steps of one day
    orders: tuple[str, ...]  # each order that changed the act, without spaces
    decrees: tuple[str, ...]  # what was ordered later about its start
    moved: str  # powers were given to another authority, without a change of the words
    ends: bool

    @property
    def said(self) -> str:
        return "; ".join((*self.orders, *self.decrees))

    def names(self, key: Key) -> bool:
        """Whether it may have changed this provision. One without numbers, or with 全文, may have changed any."""
        return any(self._order(o, key) for o in self.orders)

    @staticmethod
    def _order(order: str, key: Key) -> bool:
        named = _named(re.sub(r"依第\d[\d-]*條規定", "", order))
        return not named or "全文" in order or _holds(named, key)

    def start(self, key: Key, final: Callable[[], str]) -> Start:
        """final: gives the articles of the act on its own start. It is asked only when the history says nothing."""
        found = []
        for order in (o for o in self.orders if self._order(o, key)):
            # What follows the list of the changed articles speaks of the start.
            tail = re.search(r"(?:條文?|公[布佈]|發[布佈]|全文\d*條|名稱|[章節款目]名)(?:\([^)]*\))?[;，](?:並|其中|但|除|依第|本法|施行日|自|第[^;]*?(?:施行|定之))", order)
            clause = order[tail.start() :].partition(tail[0][re.search("[;，]", tail[0]).start()])[2] if tail else ""
            clause = re.sub(r"依第\d[\d-]*條規定[:，]?", "", clause)
            own = _start_of(clause, key, self.made)
            if own and own.sure == NEVER and self.decrees:
                own = next((s for d in self.decrees if (s := _start_of(re.sub("定自", "自", d), key, self.made))), own)
            found.append(own or self.usual(key, final()))
        return found[0] if len(found) == 1 else wide(found) if found else Start(self.made, NEVER)

    def usual(self, key: Key, final: str) -> Start:
        third = plus(self.made, 2)
        # 本法一百零七年一月十日修正之條文，自一百零七年三月一日施行: the day it was passed, some weeks before it was promulgated.
        early = plus(self.made, -75)
        said = [p for p in re.split("[;。]", final) if any(early <= d <= self.made for d in days_in(p))]
        own = [s for p in said if (s := _start_of(p, key, self.made)) and (not _named(p) or _holds(_named(p), key))]
        if own:
            return wide(own) if all(not _named(p) for p in said) else wide([*own, on_day(third)])
        if re.search(r"自(?:公|發)[布佈]之?日(?:起)?施行", final):
            return on_day(third)
        if re.search(r"施行日期[^。]*定之", final):
            return Start(self.made, NEVER, "the act leaves the start of its provisions to a decree, and the history names none for this change")
        return Start(third, third, f"the site gives no start for the change of {_law._iso_date(self.made)}: the usual third day after promulgation was taken (中央法規標準法, article 13)")


def _rows(page: Any, law: str) -> list[Row]:
    out: list[Row] = []
    for node in page.xpath("//div[contains(@class,'law-history')]//div[contains(@class,'col-data')]"):
        text = re.sub(r"^\d+\.", "", _flat(node.text_content()))
        at = [m.start() for m in _ISSUED.finditer(text)]
        parts = [text[a:b] for a, b in zip(at, [*at[1:], None])]
        if not parts or at[0] != 0 or not (issued := days_in(parts[0][:40])):
            die(f"the history of {law} has a line that this program cannot read: {cut(text, 80)}", EXIT_UPSTREAM, tool=TOOL)
        orders, decrees, moved = [parts[0]], [], ""
        for part in parts[1:]:
            if re.search(r"管轄", part):
                moved += part
            elif re.search(r"定自|定於", part) or not _CHANGES.search(part):
                decrees.append(part)
            else:
                orders.append(part)
        ends = bool(re.search(r"(?:公[布佈]|發[布佈])廢止|廢止(?:公[布佈]|發[布佈])|令廢止", orders[0])) and not _named(orders[0])
        out.append(Row(issued[0], 0, tuple(orders), tuple(decrees), moved, ends))
    out.reverse()  # the site shows the newest first
    if not out or any(a.made > b.made for a, b in zip(out, out[1:])):
        die(f"the site gave no history of {law} that this program can read", EXIT_UPSTREAM, tool=TOOL)
    return [Row(r.made, 1 + sum(o.made == r.made for o in out[:n]), r.orders, r.decrees, r.moved, r.ends) for n, r in enumerate(out)]


# ---------------- a text ----------------


@dataclass(frozen=True)
class Provision:
    pid: str  # 9-1
    lines: tuple[str, ...]
    notes: tuple[str, ...] = ()  # 編註, of the site: some of its older texts tell of a ruling on the article this way

    @property
    def label(self) -> str:
        return f"第 {self.pid} 條"

    @property
    def words(self) -> str:
        """To compare two texts: the older ones are cut into lines of one width."""
        return re.sub(r"\s", "", "".join(self.lines))

    @property
    def deleted(self) -> bool:
        return bool(re.fullmatch(r"[（(]刪除[）)]", self.words))


@dataclass(frozen=True)
class Text:
    provisions: dict[Key, Provision]
    files: bool  # annexes that are files
    url: str
    body: bytes
    retrieved: str


def _width(line: str) -> int:
    return sum(1 + (unicodedata.east_asian_width(c) in "WF") for c in line)


def _joined(text: str, full: int) -> list[str]:
    """The lines of an older text, which the site cuts at a fixed width, put together again."""
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    if any(re.search("[│┌├─]", line) for line in lines):
        return lines  # a table drawn with signs
    out: list[str] = []
    open_ = False
    for line in lines:
        told = " ".join(line.split())
        if open_ and not (re.match(rf"(?:{DIGITS}+、|[（(]{DIGITS}+[）)])", told) and re.search("[，；、）]$", out[-1])):
            out[-1] += told
        else:
            out.append(told)
        open_ = _width(line.strip()) >= full - 10 and not told.endswith(("。", "："))
    return out


def _provisions(page: Any) -> dict[Key, Provision]:
    out: dict[Key, Provision] = {}
    rows = page.xpath("//div[contains(@class,'row')][div[contains(@class,'col-no')]][div[contains(@class,'col-data')]]")
    old = [n.text_content() for r in rows for n in r.xpath("div[contains(@class,'col-data')][not(.//div)]")]
    full = max((_width(line.strip()) for t in old for line in t.splitlines()), default=0)
    for row in rows:
        named = re.fullmatch(r"第(\d+(?:-\d+)*)條", _flat(row.xpath("div[contains(@class,'col-no')]")[0].text_content()))
        if not named:
            continue
        data = row.xpath("div[contains(@class,'col-data')]")[0]
        parts = data.xpath(".//div[starts-with(@class,'line-')]")
        lines = [" ".join(p.text_content().split()) for p in parts] if parts else _joined(data.text_content(), full)
        if "".join(lines).replace(" ", "") != re.sub(r"\s", "", data.text_content()) or _key(named[1]) in out:
            raise ValueError(named[1])  # words outside the lines, or a number that stands twice
        if data.xpath(".//img"):
            lines.append("[IMAGE: see the page]")
        at = next((n for n, line in enumerate(lines) if re.match(r"編\s*註", line)), len(lines))
        out[_key(named[1])] = Provision(named[1], tuple(filter(None, lines[:at])), tuple(filter(None, lines[at:])))
    return out


def _page(address: str, **params: str) -> tuple[Any, str, bytes, str]:
    status, body, headers, url = cached_get(f"{SITE}/{address}", params=params, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    if status != 200:
        die(f"{SITE} gave no answer for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    page = _law._html_doc(body, headers)
    return page, url, body, headers[RETRIEVED_AT]


def _refused(page: Any) -> bool:
    return page is not None and "參數資料有誤" in page.text_content()


def _facts(page: Any) -> dict[str, str]:
    """The table over a text: 法規名稱, 修正日期, 廢止日期, 生效狀態."""
    return {_flat(r.xpath("th")[0].text_content()).rstrip(":"): " ".join(r.xpath("td")[0].text_content().split()) for r in page.xpath("//tr[th][td]")}


class Unread(Exception):
    """Why the words of a day are not known."""


class Law:
    """An act with its history. Its texts are read when they are needed."""

    def __init__(self, code: str) -> None:
        self.code, self.id = code, f"tw/{code}"
        page, self.url, self.body, self.retrieved = _page("LawClass/LawHistory.aspx", pcode=code)
        self.link = f"{SITE}/LawClass/LawAll.aspx?pcode={code}"
        if _refused(page):
            die(f"the site has no law with the number {self.id}. Find it with `fazan search --in tw WORDS`", EXIT_NOT_FOUND, tool=TOOL)
        facts = _facts(page) if page is not None else {}
        title = page.xpath("//a[@id='hlLawName']") if page is not None else []
        self.title = _flat(title[0].text_content()) if title else re.sub(r"^廢\s+|\s+EN$", "", facts.get("法規名稱", ""))
        if not self.title:
            die(f"{self.url} is not a page this program can read; try again later", EXIT_UPSTREAM, tool=TOOL)
        rows = _rows(page, self.id)
        ended = [r for r in rows if r.ends]
        self.rows = [r for r in rows if not r.ends]
        self.ended = ended[-1] if ended else None
        self.over = "廢止日期" in facts
        self.odd = "; ".join(f"{k}: {v}" for k, v in facts.items() if re.search("停止|失效", k))
        if self.over != bool(self.ended and rows[-1] is self.ended) or not self.rows:
            die(f"the site says about {self.id} both that it is repealed and that it is not: look at {self.link}", EXIT_UPSTREAM, tool=TOOL)
        self.shown = next((days_in(facts[k])[0] for k in ("修正日期", "發布日期", "公布日期") if days_in(facts.get(k, ""))), "")
        self.open = facts.get("生效狀態", "")  # the site lists here what has not started
        until = re.search(r"法規整編資料截止日[:：]\s*(.+)", page.text_content())
        self.current = (days_in(_flat(until[1])) or [""])[0] if until else ""
        self._texts: dict[int, Text] = {}

    def rulings(self, key: Key) -> list[tuple[str, str, str]]:
        """(day, name, words) of the rulings of the Constitutional Court that the site lists for an article. Its text does not tell of them."""
        out = []
        number = "-".join(map(str, key))
        page, url, _, _ = _page("LawClass/LawSingle.aspx", pcode=self.code, flno=number)
        if page is None or not page.xpath("//div[contains(@class,'col-no')]"):
            die(f"{url} is not a page this program can read; try again later", EXIT_UPSTREAM, tool=TOOL)
        for kind in dict.fromkeys(m[1] for link in page.xpath("//a[contains(@href,'LawSingleRela.aspx')]/@href") if (m := re.search(r"[?&]ty=(CJ?)(?:&|$)", link))):
            page, url, _, _ = _page("LawClass/LawSingleRela.aspx", PCODE=self.code, FLNO=number, ty=kind)
            told = [(_flat(th.text_content()), " ".join(td[0].text_content().split())) for th in (page.xpath("//div[contains(@class,'col-th')]") if page is not None else []) if (td := th.xpath("following-sibling::div[1]"))]
            names = [v for k, v in told if re.match("(?:判決|裁定|解釋)字號", k)]
            days = [(days_in(_flat(v)) or [""])[0] for k, v in told if re.match("(?:判決|裁定|解釋)日期", k)]
            words = [v for k, v in told if re.match("主文|解釋文", k)]
            if not names or not len(names) == len(days) == len(words) or "" in days:
                die(f"{url} is not a list of rulings that this program can read; try again later", EXIT_UPSTREAM, tool=TOOL)
            out += zip(days, names, words)
        return sorted(out)

    def text(self, n: int) -> Text:
        """The text after the n-th step."""
        if n not in self._texts:
            row = self.rows[n]
            newest = n == len(self.rows) - 1
            page, url, body, at = _page("LawClass/LawAll.aspx", pcode=self.code) if newest else _page("LawClass/LawOldVer.aspx", pcode=self.code, lnndate=row.made, lser=f"{row.serial:03d}")
            if _refused(page):
                raise Unread(f"the site has no text of {self.id} for the change of {_law._iso_date(row.made)}")
            facts = _facts(page) if page is not None else {}
            shown = days_in(_flat(facts.get("修正日期") or facts.get("發布日期") or facts.get("公布日期") or ""))
            try:
                found = _provisions(page) if page is not None else {}
            except ValueError as wrong:
                raise Unread(f"article {wrong} at {url} has a form that this program cannot read") from None
            if not found:
                die(f"{url} has no articles that this program can read; try again later", EXIT_UPSTREAM, tool=TOOL)
            if shown != [row.made] and not (newest and self.over):
                raise Unread(f"the site gave the text of {' '.join(map(_law._iso_date, shown)) or 'no date'} when asked for the one of {_law._iso_date(row.made)}")
            self._texts[n] = Text(found, bool(page.xpath("//a[contains(@href,'LawGetFile')]")), url, body, at)
        return self._texts[n]

    def words(self, n: int, key: Key) -> str:
        if n < 0:
            return ""
        p = self.text(n).provisions.get(key)
        return "" if p is None or p.deleted else p.words

    def changed(self, n: int, key: Key) -> bool:
        return self.words(n, key) != self.words(n - 1, key)

    def final(self, n: int) -> str:
        """The articles of the text on its own start: 本法自公布日施行."""
        try:
            last = [_flat(p.words) for p in self.text(n).provisions.values()][-4:]
        except Unread:
            return ""
        return "。".join(p for p in last if re.search(r"^本.{1,20}施行", p))

    def start(self, n: int, key: Key) -> Start:
        row = self.rows[n]
        found = row.start(key, lambda: self.final(n))
        newest = row.usual(key, self.final(len(self.rows) - 1)) if found.certain and not re.search("施行|生效", row.said) else found
        if (newest.earliest, newest.sure) != (found.earliest, found.sure) and newest.sure != NEVER:
            found = wide([found, newest])  # an act can say later when an earlier change starts
        if found.sure == NEVER and self.current and row.made <= self.current:
            if row.made in days_in(_flat(self.open)):
                return Start(NEVER, NEVER, found.told)  # the site lists it as not started
            return Start(found.earliest, self.current, found.told)
        return found

    def begins(self) -> Start:
        return self.start(0, (1,))

    def ends(self) -> Start | None:
        """The first day without the act: the third day after its repeal was promulgated (article 22), or the day the order names."""
        if not self.ended:
            return None
        third = on_day(plus(self.ended.made, 2))
        said = [d for d in days_in(self.ended.said) if d != self.ended.made]
        return wide([third, *map(on_day, said)]) if said else third


# ---------------- a wording on a day ----------------


@dataclass(frozen=True)
class Wording:
    state: str
    mark: str
    lines: tuple[str, ...] = ()
    unread: str = ""
    open: tuple[str, ...] = ()
    text: int = -1
    since: str = ""
    struck: tuple[str, ...] = ()  # rulings that took a part of these words away
    notes: tuple[str, ...] = ()


def _unknown(why: str) -> Wording:
    return Wording("unknown", "CHECK: the source does not prove the words of this date", unread=why)


def _between(law: Law, n: int, start: Start) -> str:
    until = "no day is set yet" if start.sure == NEVER else f"by {_law._iso_date(start.sure)} at the latest"
    return f"the change of {_law._iso_date(law.rows[n].made)} starts on {_law._iso_date(start.earliest)} at the earliest, {until}, and it is not certain here whether it had started. The site says: {cut(law.rows[n].said, 300)}"


def _act_on(law: Law, day: str) -> Wording | None:
    """What the act as a whole says about a day, when it is not simply in force."""
    if day < law.rows[0].made:
        return Wording("not_published", "NOT YET IN FORCE on this date: the act was not published yet")
    begins, ends = law.begins(), law.ends()
    if ends and ends.sure <= day:
        return Wording("not_in_force", f"NOT IN FORCE on this date: the act is repealed from {ends.sure}")
    if ends and ends.earliest <= day:
        return _unknown(f"{law.id} was repealed, and the day is not certain: {cut(law.ended.said, 300)}")
    if day < begins.earliest:
        return Wording("not_yet_in_force", f"NOT YET IN FORCE on this date: the act started on {begins.earliest}" if begins.certain else "NOT YET IN FORCE on this date")
    if law.odd:
        return _unknown(f"{law.id}: the site says {law.odd}. Look at {law.link}")
    return None


def on(law: Law, key: Key, day: str) -> Wording:
    """The provision on a day."""
    try:
        return _act_on(law, day) or _on(law, key, day)
    except Unread as why:
        return _unknown(str(why))


def _on(law: Law, key: Key, day: str) -> Wording:
    steps = [n for n in range(len(law.rows)) if law.rows[n].names(key)]
    waiting: list[tuple[int, Start]] = []
    base, begun = -1, None
    for n in reversed(steps):
        if law.rows[n].made > day and not re.search("溯|自", law.rows[n].said):
            continue
        start = law.start(n, key)
        if start.earliest > day:
            waiting.append((n, start))
        elif law.changed(n, key):
            if start.sure > day:
                return _unknown(_between(law, n, start))
            base, begun = n, start
            break
    ahead = sorted((n, s) for n, s in waiting if law.rows[n].made <= day and law.changed(n, key))
    # The history can leave a change out. Then the newest text of the day, or the last one before a change that waits, has other words.
    held = max((n for n, r in enumerate(law.rows) if r.made <= day), default=-1)
    held = min([held, *(n - 1 for n, _ in ahead)])
    if held > base and law.words(held, key) != law.words(base, key):
        return _unknown(f"the text of {_law._iso_date(law.rows[held].made)} has other words here than the last change that the history names for this provision. Look at {SITE}/LawClass/LawHistory.aspx?pcode={law.code}")
    told = [f"a change of this provision was promulgated on {_law._iso_date(law.rows[n].made)} and had not started on {_law._iso_date(day)}. The text that the site shows today can hold it: {cut(law.rows[n].said, 200)}" for n, _ in ahead]
    told += [begun.told] if begun and begun.told else []
    # A change promulgates the whole article anew, so its start covers what an earlier change had written in it.
    for n in (n for n in steps if n < base):
        if (law.rows[n].made > plus(day, months=-24) or re.search("定之|命令", law.rows[n].said)) and law.start(n, key).sure > day and law.changed(n, key):
            told.append(f"these words hold a part whose start an earlier change left open. {_between(law, n, law.start(n, key))}")
    if any(r.moved and r.made <= day and (not _named(r.moved) or _holds(_named(r.moved), key)) for r in law.rows):
        told.append("powers named in this act were given to another authority by announcement, and the text does not always say so: see its history on the site before you name the authority")
    p = law.text(base).provisions.get(key) if base >= 0 else None
    if p is None or p.deleted:
        if base < 0:
            return Wording("not_yet_in_force", "NOT YET IN FORCE on this date: the act has no such provision yet", open=tuple(told))
        return Wording("not_in_force", f"NOT IN FORCE on this date: deleted from {begun.sure}", open=tuple(told), text=base)
    return Wording("in_force", f"in force since {begun.sure}", p.lines, open=tuple(told), text=base, since=begun.sure, notes=p.notes)


def _ruled(law: Law, key: Key, day: str, w: Wording) -> Wording:
    """The words with what the Constitutional Court had said about them by that day. A change made after a ruling has other words."""
    if w.state != "in_force":
        return w
    struck, told = [], []
    for made, name, words in law.rulings(key):
        if w.since <= made <= day and _holds(_named(_flat(words)), key):
            told.append(f"the Constitutional Court ruled on 第 {'-'.join(map(str, key))} 條: {name}, {_law._iso_date(made)}: {cut(words, 500)}")
            if _STRIKES.search(_flat(words)):
                struck.append(f"{name} of {_law._iso_date(made)}")
    mark = f"{w.mark}; CHECK: the Constitutional Court found these words, or a part of them, against the constitution: {', '.join(struck)}" if struck else w.mark
    return replace(w, mark=mark, open=(*w.open, *told), struck=tuple(struck))


def _printed(key: Key, w: Wording) -> str:
    pid = "-".join(map(str, key))
    return "\n".join([heading(f"{pid} — 第 {pid} 條", [w.mark]), *(w.lines or ((UNREAD,) if w.unread else (NOTHING,))), *([""] if w.notes else []), *(f"{note('law.moj.gov.tw')}{n}" for n in w.notes)])


# ---------------- commands ----------------


def _wanted(said: str) -> Key:
    """24, 9-1, 第九條之一, 第 24 條第 1 項: a paragraph gives its whole article."""
    text = re.sub(r"^(?:articles?|art\.?)", "", _flat(said), flags=re.I)
    if re.fullmatch(r"\d+(?:-\d+)*", text):
        return _key(text)
    found = _named(text if text.startswith("第") else f"第{text}")
    if len(found) != 1 or found[0][0] != found[0][1] or not re.match(rf"第?(?:[\d-]|{DIGITS})+條", text):
        die(f"{said!r} is not an article: write 24, or 9-1 for 第九條之一", EXIT_USAGE, tool=TOOL)
    return found[0][0]


def _request(a: argparse.Namespace) -> tuple[Law, Key | None]:
    named = recognise(a.id)
    if not named or named.source != "tw":
        die(f"{a.id!r} is not the number of a law of Taiwan: write it as tw/N0030001, or its address on law.moj.gov.tw. Find it with `fazan search --in tw WORDS`", EXIT_USAGE, tool=TOOL)
    said = a.article or named.provision.rpartition("=")[2]
    return Law(named.id.removeprefix("tw/")), _wanted(said) if said else None


def _past(day: str) -> None:
    if day > _law._today8():
        die(f"{_law._iso_date(day)} is still to come: nobody can say yet what the law will be", EXIT_USAGE, tool=TOOL)


def _known(law: Law, key: Key, found: Iterable[Wording]) -> None:
    """Ends the run when the act never had this article."""
    if any(w.lines or w.unread or w.text >= 0 for w in found):
        return
    try:
        if any(key in law.text(n).provisions for n in {len(law.rows) - 1, 0} | {n for n, r in enumerate(law.rows) if _holds(_named(r.said), key)}):
            return
    except Unread as why:
        die(str(why), EXIT_UPSTREAM, tool=TOOL)
    die(f"{law.id} has no article {'-'.join(map(str, key))}: look at {law.link}", EXIT_NOT_FOUND, tool=TOOL)


def _stale(law: Law, day: str) -> dict[str, bool]:
    if not law.current:
        return {"the site does not say up to which day it is complete: a change of the last weeks can be missing": True}
    if day <= law.current:
        return {}
    late = date.fromisoformat(_law._iso_date(day)) - date.fromisoformat(_law._iso_date(law.current))
    return {f"the site is complete up to {_law._iso_date(law.current)}: a change promulgated after that day is not in it": late.days > MAX_STALE}


def find_laws(query: str) -> list[dict[str, str]]:
    """Laws with all the words in their title: those in force first, the exact title before others."""
    words = query.split()
    page, _, _, _ = _page("Law/LawSearchResult.aspx", ty="LAW", kw=max(words, key=len))
    if page is None or "查詢結果" not in page.text_content():
        die(f"{SITE} gave no list of laws; try again later", EXIT_UPSTREAM, tool=TOOL)
    rows = []
    for link in page.xpath("//a[@id='hlkLawLink'][contains(@href,'pcode=')]"):
        title = _flat(link.get("title") or link.text_content())
        code = re.search(r"pcode=([A-Z]\d{7})", link.get("href"))
        if code and all(w in title for w in words):
            over = bool(link.getparent().xpath("span[contains(@class,'label-fei')]"))
            rows.append({"id": f"tw/{code[1]}", "title": title, "citation_url": f"{SITE}/LawClass/LawAll.aspx?pcode={code[1]}", **({"vigencia_agotada": "S"} if over else {})})
    unique = {r["id"]: r for r in rows}
    return sorted(unique.values(), key=lambda r: ("vigencia_agotada" in r, r["title"] != "".join(words), len(r["title"])))


def cmd_search(a: argparse.Namespace) -> None:
    if not any(c.isalnum() for c in a.query):
        die("write one or more words of the title", EXIT_USAGE, tool=TOOL)
    rows = find_laws(a.query)
    if not rows:
        die(f"No law of Taiwan has {a.query!r} in its title. The titles are in Chinese: 民法, 勞動基準法", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def cmd_text(a: argparse.Namespace) -> None:
    day = _law._check_date8(a.as_of, "--as-of") or _law._today8()
    _past(day)
    law, key = _request(a)
    if key:
        keys = [key]
    else:
        try:
            held = max((n for n, r in enumerate(law.rows) if r.made <= day), default=0)
            keys = list(law.text(held).provisions)
        except Unread as why:
            die(str(why), EXIT_UPSTREAM, tool=TOOL)
    found = {k: on(law, k, day) for k in keys} if key else _whole(law, keys, day)
    if key:
        _known(law, key, found.values())
        found = {key: _ruled(law, key, day, found[key])}
    unread = [w.unread for w in found.values() if w.unread]
    if unread and len(unread) == len(found):
        die(f"{law.id}: {unread[0]}", EXIT_UPSTREAM, tool=TOOL)
    gaps = _stale(law, day) | {g: False for w in found.values() for g in w.open}
    if not key:
        gaps["the Constitutional Court can have struck out words that still stand here, and that is looked up only for one article: add --article"] = False
    if unread:
        gaps[f"{len(unread)} of the {len(found)} articles have no words here, because the source does not prove them for that day. Ask for one with --article to see why"] = True
    used = law.text(max((w.text for w in found.values()), default=-1) if any(w.text >= 0 for w in found.values()) else len(law.rows) - 1)
    if used.files:
        gaps["annexes of this act are files on the site and were not read"] = False
    states = {w.state for w in found.values()}
    state = "in_force" if "in_force" in states else next(iter(sorted(states - {"unknown"})), "unknown")
    for told in (*gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {law.id}: {told}", tool=TOOL)
    pid = "-".join(map(str, key or ()))
    label = f"第 {pid} 條" if key else ""
    head = [f"# {law.title}{f', {label}' if label else ''}", "", f"- **Act:** `{law.id}`", f"- **Citation URL:** {law.link}", f"- **Text of:** {_law._iso_date(day)}", f"- **Source:** {_law.CREDITS['tw']}", *(f"- **WARNING:** {g}" for g in gaps)]
    write_artifact(
        a.out,
        safe_filename(f"{law.id}{f'_{pid}' if pid else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(_printed(k, w) for k, w in found.items())]) + "\n",
        kind="law",
        source_url=used.url,
        retrieved_at=used.retrieved,
        source_bytes=used.body,
        citation_url=law.link,
        version_or_as_of=day,
        extra={"id": law.id, "jurisdiction": "tw", "official": True, "article": label or None, "act_status": state, "gaps": list(gaps), "unmerged_changes": None if any(_stale(law, day).values()) else []},
    )


def _whole(law: Law, keys: list[Key], day: str) -> dict[Key, Wording]:
    """Every article of the newest text of the day. Those that no unsettled change names have its words; the others are looked at one by one."""
    if over := _act_on(law, day):
        return {k: over for k in keys}
    held = max(n for n, r in enumerate(law.rows) if r.made <= day)
    try:
        text, out = law.text(held), {}
        # A change older than ten years has started, unless its own words leave the start to a decree.
        doubtful = [n for n in range(len(law.rows)) if law.rows[n].made <= day or re.search("溯", law.rows[n].said)]
        settled = law.begins().sure
        for k in keys:
            open_ = False
            for n in (n for n in doubtful if law.rows[n].names(k)):
                start = law.start(n, k) if law.rows[n].made > plus(day, months=-120) or "定之" in law.rows[n].said else None
                if start and start.sure > day:
                    open_ = True
                elif start:
                    settled = max(settled, start.sure)
            p = text.provisions[k]
            if open_:
                out[k] = on(law, k, day)
            elif p.deleted:
                out[k] = Wording("not_in_force", "NOT IN FORCE on this date: deleted", text=held)
            else:
                out[k] = Wording("in_force", "", p.lines, text=held)
    except Unread as why:
        return {k: _unknown(str(why)) for k in keys}
    return {k: w if w.mark else Wording(w.state, f"text of the act since {settled}", w.lines, text=w.text) for k, w in out.items()}


# ---------------- the rules ----------------

_ON_START = re.compile(r"^本.{1,12}(?:自|施行日期|除).{0,400}施行|施行日期.{0,20}定之")
_ON_OLDER = re.compile(r"(?:本(?:法|條例|細則|辦法|規則|標準)|日)[^。]{0,25}(?:施行|修正)(?:前|後|生效)")


def _rules(law: Law, key: Key, first: str, last: str) -> tuple[list[tuple[Key, Wording]], dict[str, bool]]:
    """The articles of the act itself on its start and on older cases, as they stand on the last date."""
    n = max((n for n, r in enumerate(law.rows) if r.made <= last), default=0)
    held = law.text(n).provisions
    starts = [k for k, p in held.items() if _ON_START.search(p.words)]
    older = [k for k, p in held.items() if k not in starts and _ON_OLDER.search(p.words)]
    older.sort(key=lambda k: not (k == key or _holds(_named(_flat(held[k].words)), key)))
    picked = [k for k in (*starts, *older) if k != key]
    gaps = {f"these articles may say to which cases a change applies, and were not printed: {', '.join('-'.join(map(str, k)) for k in picked[MAX_RULES:])} ({law.link})": False} if picked[MAX_RULES:] else {}
    printed = [(k, w) for k in picked[:MAX_RULES] if (w := on(law, k, last)).state == "in_force"]
    return printed, gaps


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    _past(max(days.values()))
    law, key = _request(a)
    if not key:
        die(f"which article? For example `fazan compare {law.id} 24`, or 9-1 for 第九條之一", EXIT_USAGE, tool=TOOL)
    first, last = min(days.values()), max(days.values())
    found = {day: on(law, key, day) for day in sorted(set(days.values()))}
    _known(law, key, found.values())
    found = {day: _ruled(law, key, day, w) for day, w in found.items()}
    by_words: dict[str, list[str]] = {}
    gaps: dict[str, bool] = {}
    notes: list[str] = []
    for day, w in found.items():
        by_words.setdefault(_printed(key, w), []).append(day)
        late = _stale(law, day)
        if set(n for n, d in days.items() if d == day) == {"today"} and not any(late.values()):
            notes, late = [*late], {}  # the site is always some days behind: this counts for a date of the case, not for today
        gaps |= late | {g: False for g in w.open} | ({w.unread: True} if w.unread else {})
    body: list[str] = []
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name, d in days.items() if d == day), "", words, ""]
    try:
        rules, more = _rules(law, key, first, last)
        gaps |= more
    except Unread as why:
        rules, gaps[f"the rules on start and older cases could not be read: {why}"] = [], True
    recent = plus(first, months=-36)
    changes = [r for r in law.rows if recent < r.made <= last and r.names(key)]
    if ended := law.ends():
        if recent < ended.earliest <= last:
            gaps[f"the act was repealed ({cut(law.ended.said, 120)}): what governs older cases stands in the act that replaced it. Look for it"] = False
    told = "".join(_flat("".join(w.lines)) for _, w in rules)
    # A rule speaks of a change by the article, or by the day it was passed, some weeks before it was promulgated.
    if changes and not (_holds(_named(told), key) or any(plus(changes[-1].made, -75) <= d <= changes[-1].made for d in days_in(told))):
        gaps[f"no article of this act says which cases the changes of this provision cover. Some acts have a separate one for that: look for {law.title}施行法 with `fazan search --in tw`"] = False
    pid = "-".join(map(str, key))


    def mine(rule: str) -> str:
        """The clauses of a rule without those that name other articles only: one closing article gives the start of every change of the act."""
        return "。".join(p for p in re.split("[;。]", _flat(rule)) if not _named(p) or _holds(_named(p), key))

    used = max((w.text for w in found.values()), default=-1)
    return applicable.Comparison(
        act=law.id,
        article=f"第 {pid} 條",
        title=f"{law.title}, 第 {pid} 條",
        body=[*body, RULES, "", *([f"## {law.id}: {law.title}", ""] if rules else []), *(part for k, w in rules for part in (_printed(k, w), ""))],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({(w.state, re.sub(r"\s", "", "".join(w.lines)), w.struck) for w in found.values()}) > 1,
        changing_acts=[{"id": law.id, "rules": len(rules)}] if rules else [],
        gaps=gaps,
        source_url=law.text(used).url if used >= 0 else law.url,
        citation_url=law.link,
        notes=[*notes, *(f"the history on the site names this change: {cut(r.said, 400)}" for r in changes)],
        recent=[law.id] if changes else [],
        rule_days=tuple(d for _, w in rules for d in days_in(mine("".join(w.lines)))),
        counts=mine,
        own={"official": True},
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("tw", help="Law of Taiwan from the database of its Ministry of Justice, each article as it stood on a day, in Chinese").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by Chinese words of its title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="An article, or a whole act, as it stood on a day")
    p.add_argument("id", help="tw/N0030001: the pcode of the site with tw/ in front, or an address on law.moj.gov.tw, also of one article")
    p.add_argument("--article", help="24, or 9-1 for 第九條之一")
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the articles of the act on its start and on older cases", comparison)
    p.add_argument("id")
    p.add_argument("--article")
