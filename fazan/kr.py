"""Law of South Korea from the service of the Ministry of Government Legislation (법제처): `fazan law kr search|text|applicable`.

The service (https://www.law.go.kr/lawmcp) was made for AI assistants and needs no key. It is asked directly, one question for each
reading, and its advice to a model (안내) is not read. What was found on 30 December 2026:

  - It gives one article as it stood on a day, with the version it took (적용버전). A version is an act and a first day: one act can start
    on several days, and an act published earlier can start later than one published after it.
  - A note under an article (참고자료) can say that a part of it starts later, for example by the size of a firm. The words are printed
    from the first day of the version all the same. The same goes for a part that was valid until a day, and for what the Constitutional
    Court decided. So these notes decide whether the words of a day are known.
  - It picks out the supplementary provisions (부칙) on older cases, only from acts PUBLISHED after the day asked. The rule of an act that
    was published before that day and started after it is missing. So it is asked for the day before the act was published.
  - "시행 전" also comes for a day on which an older law of the same name was in force: the Labour Standards Act of 1953 has another number.
  - A law that was not found comes as error -32001. Every other error, and every answer of another form, is a failure of the service.

When the service fails, `fazan.kr_copy` reads an open copy that is not official. One comparison never mixes the two.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
import json
import re
from typing import Any, Callable
import unicodedata
from urllib.parse import quote, unquote, urlsplit

from fazan import _http, _law, applicable, kr_copy
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, now_iso, safe_filename, write_artifact
from fazan.act import recognise
from fazan.kr_copy import Down, days_in
from fazan.passages import RULES, SECTION, heading, note
from fazan.stored import completeness

TOOL = "law"
SERVICE = "https://www.law.go.kr/lawmcp"
SITE = "https://www.law.go.kr"
NOTHING = "[no words on this date]"
IMAGE = "[IMAGE: see the page]"
NOTE = note("law.go.kr")
NOT_FOUND = -32001
ROWS, PAGES = 100, 5  # laws and versions in one answer of the search, and answers read for one name
MAX_READ = 7  # versions between two dates that are read to find the act that changed an article
MAX_RULES = 12
LATE = "the ministry says that a law published in the last days can come into its service late"
COPY_MARK = "CHECK: UNOFFICIAL COPY, not the official text"
_TAG = re.compile(r"<[^<>]*\d{4}[^<>]*>|\[(?:전문개정|본조신설|제목개정|본조삭제|전문신설)[^\[\]]*\]")
_KNOWN = frozenset(
    "안내 결과 법령명 당시_법령명 약칭 법령ID 기준일 적용버전 현행_시행본 최초_시행본 마지막_시행본 기준일_이후_시행본_수 시행예정_수 조문_원문 조문수 조문목록 요청_조문 주변_조문 늦은_시행"
    " 부칙_적용례_경과조치 부칙_확인불가_사유 출처 조문목록_잘림".split()
)
_COURT = re.compile(r"위헌|헌법불합치|헌법에 합치되지|한정합헌|헌법재판소")
_CARRIED_OUT = re.compile(r"(?:개정|삭제|신설)(?:함|하였음|됨)")
_FORMULA = re.compile(r"(?:계산식|산식|다음(?:의)? (?:표|그림)|별도의 표)")


# ---------------- the service ----------------


@dataclass(frozen=True)
class Answer:
    said: dict[str, Any]
    body: bytes
    when: str


def _message(body: bytes) -> dict[str, Any]:
    """The JSON of an answer, which the protocol also allows as a stream of events."""
    text = body.decode("utf-8")
    if re.match(r"(?:event|data|id|retry):", text):
        text = "".join(line[5:].strip() for line in text.splitlines() if line.startswith("data:"))
    return json.loads(text)


def _fault(body: bytes, _headers: Any = None) -> str | None:
    """Why an answer cannot be used. Such an answer is never kept."""
    try:
        said = _message(body)
        if "error" in said:
            error = said["error"]
            return None if error["code"] == NOT_FOUND and str(error["message"]).startswith("찾지 못했다") else f"an error of the service ({error['code']}: {str(error['message'])[:160]})"
        result = said["result"]
        parts = result["content"]
        if result.get("isError") or len(parts) != 1 or parts[0]["type"] != "text":
            return "an answer that the service marks as an error, or in several parts"
        held = json.loads(parts[0]["text"])
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        return "an answer in another form"
    if not isinstance(held, dict):
        return "an answer in another form"
    return "the message that it could not look the law up (확인 불가)" if str(held.get("결과", "")).startswith("확인") else None


def _ask(tool: str, **asked: Any) -> Answer | None:
    """The answer of one tool. None: the service says that it has no such law. Down: anything else that is no answer."""
    question = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": asked}}
    try:
        status, body, headers, _ = cached_get(
            SERVICE, json_body=question, headers={"Accept": "application/json, text/event-stream"}, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=1.2, retries=1, check=_fault, tool=TOOL,
        )
    except _http.Stop as stop:
        if stop.code != EXIT_UPSTREAM or _http._CTX.call and _http._CTX.call.offline:
            raise
        raise Down(stop.reason.partition("ERROR: ")[2] or stop.reason) from None
    if status != 200 or (fault := _fault(body)):
        raise Down(f"the official service answered HTTP {status}{'' if status != 200 else f' with {fault}'}")
    said = _message(body)
    return None if "error" in said else Answer(json.loads(unicodedata.normalize("NFC", said["result"]["content"][0]["text"])), body, headers.get(RETRIEVED_AT, ""))


def _odd(what: str) -> Down:
    return Down(f"the official service gave an answer of another form than expected ({what})")


def _count(said: dict[str, Any], name: str) -> int:
    value = said.get(name, 0)
    if not re.fullmatch(r"\d+", str(value)):
        raise _odd(name)
    return int(value)


@dataclass(frozen=True)
class Version:
    begins: str
    published: str
    number: str  # of the act, without zeros in front
    kind: str
    mst: str
    next: str = ""  # the first day of the next version, "" when none is published

    @property
    def page(self) -> str:
        return f"{SITE}/LSW/lsInfoP.do?lsiSeq={self.mst}&efYd={self.begins}"

    @property
    def told(self) -> str:
        return f"act 제{self.number}호 ({self.kind}), published on {_law._iso_date(self.published)}, in force from {_law._iso_date(self.begins)}"


def _version(said: Any, what: str) -> Version:
    try:
        begins, published, number, mst, kind = (str(said[k]) for k in ("시행일자", "공포일자", "공포번호", "mst", "제개정구분"))
        after = said.get("다음_시행일자") or ""
    except (KeyError, TypeError, AttributeError):
        raise _odd(what) from None
    if not all(_real(d) for d in (begins, published, *([after] if after else []))) or not number.isdecimal() or not mst.isdecimal():
        raise _odd(what)
    return Version(begins, published, number.lstrip("0") or "0", kind, mst, str(after))


def _real(day: object) -> bool:
    try:
        return bool(re.fullmatch(r"\d{8}", str(day))) and bool(date.fromisoformat(_law._iso_date(str(day))))
    except ValueError:
        return False


# ---------------- what is asked for ----------------


def _same(name: str) -> str:
    """A name as it is compared: without spaces, and with one kind of middle dot."""
    return re.sub(r"[\s·ㆍ・‧]", "", unicodedata.normalize("NFC", name))


@dataclass(frozen=True)
class Wanted:
    label: str  # 제6조의3, 별표 1의2
    no: str  # as the service takes it: 6의3
    pid: str
    annex: bool = False


def _wanted(said: str) -> Wanted:
    """6의3, 제6조의3, 6-3, 제6조의3제1항, 별표 1의2."""
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", said))
    if m := re.fullmatch(r"\[?별표제?(\d+)(?:(?:의|-)(\d+))?호?\]?", text):
        number = f"{int(m[1])}{f'의{int(m[2])}' if m[2] else ''}"
        return Wanted(f"별표 {number}", number, f"annex-{number.replace('의', '-')}", True)
    # A paragraph or an item behind it gives the whole article.
    if m := re.fullmatch(r"(?:제)?(\d{1,4})조?(?:(?:의|-)(\d{1,3}))?(?:제?\d+항.*|\(\d+\).*|[①-⑳].*|제\d+호.*)?", text):
        branch = f"의{int(m[2])}" if m[2] else ""
        return Wanted(f"제{int(m[1])}조{branch}", f"{int(m[1])}{branch}", f"art-{int(m[1])}{branch.replace('의', '-')}")
    if "부칙" in text:
        die("the service does not give the supplementary provisions (부칙) by themselves. `fazan law kr applicable` prints those on older cases of the acts that changed an article; the others stand at the end of the law on law.go.kr", EXIT_USAGE, tool=TOOL)
    die(f"{said!r} is not a provision of a Korean law: write 6, 6의3 or 6-3 for 제6조의3, or \"별표 1\" for an annex. 6-3 is never paragraph 3: a paragraph gives the whole article", EXIT_USAGE, tool=TOOL)


@dataclass
class Law:
    """A law as it was asked for. The service tells its number and name with the first answer."""

    who: dict[str, str]
    name: str = ""
    number: str = ""

    @property
    def id(self) -> str:
        return f"kr/{self.number}"

    @property
    def page(self) -> str:
        return f"{SITE}/LSW/lsInfoP.do?lsId={self.number}"

    def rules_page(self, number: str, published: str) -> str:
        """The supplementary provisions of one act, by the addresses that the site documents."""
        return f"{SITE}/{quote('법령')}/{quote(re.sub(r'\s+', '', self.name))}/{quote('부칙')}({int(number):05d},{published})"


def _named(query: str) -> tuple[list[dict[str, str]], int]:
    """(every version of the laws whose name has these words, how many the service counts)."""
    query = re.sub(r"[·・‧]", "ㆍ", unicodedata.normalize("NFC", query))  # as the names are written there
    rows: list[dict[str, str]] = []
    total = 0
    for page in range(1, PAGES + 1):
        answer = _ask("search_law_name", query=query, include_history=True, display=ROWS, page=page)
        said = answer.said if answer else {}
        found = said.get("결과")
        if not isinstance(found, list) or "총건수" not in said:
            raise _odd("a list of laws")
        total = _count(said, "총건수")
        for row in found:
            if not isinstance(row, dict) or not row.get("법령명") or not str(row.get("MST", "")).isdecimal() or not _real(row.get("시행일자")):
                raise _odd("a row of the list of laws")
            rows.append({k: str(v) for k, v in row.items()})
        if len(rows) >= total or not found:
            break
    return rows, total


def _by_name(name: str) -> Law:
    """The law that has this name, or had it, or has it as its official short name."""
    if not re.search(r"[\u1100-\u11ff\uac00-\ud7a3]", name):
        die(
            f"{name!r} was not looked up: the service knows Korean laws by their Korean names only, and this program does not guess which law an English name means. "
            "Write the Korean name (주택임대차보호법), its official short name, or the number behind lsId= in its address on law.go.kr (kr/001248)", EXIT_USAGE, tool=TOOL,
        )
    if re.search(r"제?\s*\d+\s*호$", name):
        die(f"{name!r} is the number of one act that made or changed a law, and the service does not find laws by it: write the name of the law (주택임대차보호법)", EXIT_USAGE, tool=TOOL)
    rows, total = _named(name)
    wanted = _same(name)
    held = [r for r in rows if _same(r["법령명"]) == wanted] or [r for r in rows if _same(r.get("약칭", "")) == wanted]
    if not held:
        near = "; ".join(list(dict.fromkeys(r["법령명"] for r in rows))[:8])
        if total > len(rows):
            raise Down(f"{total} versions of laws have {name!r} in their name, more than this program reads, and none of the first {len(rows)} has it as its name")
        die(f"no Korean law is called {name!r}, now or before. " + (f"These have the words in their name: {near}" if near else "Find it with `fazan search --in kr WORDS`, in Korean. A popular name such as 민식이법 is not the name of a law"), EXIT_NOT_FOUND, tool=TOOL)
    newest = max(held, key=lambda r: r["시행일자"])
    return Law({"mst": newest["MST"]}, newest["법령명"])


def _open(asked: str) -> tuple[Law, str]:
    """(the law, the article that its address names)."""
    named = recognise(asked)
    if named and named.source != "kr":
        die(f"{asked!r} is no Korean law: write kr/001248, or the Korean name of the law", EXIT_USAGE, tool=TOOL)
    if not named:
        return _by_name(asked), ""
    number = named.id.removeprefix("kr/")
    provision = unquote(named.provision.strip("/"))
    if number.isdecimal():
        return Law({"law_id": number}, "", number), provision
    if number.startswith("mst-"):
        return Law({"mst": number.removeprefix("mst-")}), provision
    return _by_name(number), provision


# ---------------- one reading ----------------


@dataclass(frozen=True)
class Reading:
    """An article on a day, as one source gives it."""

    day: str
    state: str  # in_force, not_yet_in_force, not_in_force or unknown
    mark: str
    page: str
    when: str
    body: bytes
    version: Version | None = None
    title: str = ""
    lines: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    doubts: tuple[str, ...] = ()  # why these may not be the words that held on the day: each blocks
    open: tuple[str, ...] = ()  # for the reader to judge
    days: tuple[str, ...] = ()  # on which a part of the article starts or ends, by its notes
    published: tuple[str, ...] = ()  # days of publication of the acts that the article names as its changes
    coming: int = 0  # versions that are published and have not started
    called: str = ""  # the name of the law on that day, when it was another one

    @property
    def plain(self) -> str:
        """To compare two dates: the words without the dates of their changes, and without the ways to set spaces and dots."""
        return "\n".join(_same(re.sub(_TAG, "", line)).translate(_SIGNS) for line in self.lines) if self.state != "unknown" and self.lines else f"{self.state} {self.day if self.state == 'unknown' else ''}"


_SIGNS = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "`": "'"})


def _words(node: Any, fields: tuple[str, ...], below: tuple[str, tuple[str, ...]] | None, doubts: list[str]) -> list[str]:
    """The lines of paragraphs (항), items (호) or sub-items (목), with those inside them."""
    out: list[str] = []
    if not isinstance(node, list):
        raise _odd("the paragraphs of an article")
    for part in node:
        if not isinstance(part, dict) or not isinstance(part.get("내용", ""), str):
            raise _odd("a paragraph of an article")
        inside = below[0] if below else ""
        if not part.get("내용") and not part.get(inside):
            raise _odd("a paragraph without words")
        if odd := [k for k in part if k not in (*fields, inside)]:
            doubts.append(f"the service gives a part of this article in a field that this program does not know ({', '.join(odd)}), so words can be missing")
        out += _lines(part.get("내용", ""))
        if below and part.get(inside):
            out += _words(part[inside], *_BELOW[inside], doubts)
    return out


_BELOW: dict[str, tuple[tuple[str, ...], tuple[str, tuple[str, ...]] | None]] = {
    "항": (("항번호", "항가지번호", "내용"), ("호", ())),
    "호": (("호번호", "호가지번호", "내용"), ("목", ())),
    "목": (("목번호", "목가지번호", "내용"), None),
}


def _lines(text: str) -> list[str]:
    text = re.sub(r"<img\b[^>]*>(?:\s*</img>)?|\S*flDownload\.do\S*", f" {IMAGE} ", text)
    # A line that began like a heading or a note of this file would be read as one.
    return [" " + line.strip() if re.match(r"#|> \[", line.strip()) else line.strip() for line in text.split("\n") if line.strip()]


def _tagged(text: str) -> list[str]:
    return [day for tag in _TAG.findall(text) for day in days_in(tag)]


def _remarks(text: str, day: str, label: str) -> tuple[list[str], list[str], list[str]]:
    """(doubts, open points, days) of the notes under an article: "[시행일:2021.7.1] 제53조제3항", "[헌법불합치, 2017헌바127, ...]"."""
    doubts, points, days = [], [], []
    parts = re.findall(r"\[(?:[^\[\]]|\[[^\[\]]*\])*\][^\[]*", text)
    if (rest := text[: text.find("[")] if "[" in text else text).strip():
        parts.insert(0, rest.strip())
    for part in parts:
        if _TAG.fullmatch(part.strip()):
            continue
        named, short = days_in(part), part.strip()[:200]
        if re.match(r"\[\s*시행일", part):
            days += named
            if not named:
                doubts.append(f"a part of {label} starts on a day that its note does not give: {short}")
            elif late := [d for d in named if d > day]:
                doubts.append(f"a part of {label} had not started for everybody on {_law._iso_date(day)}, though its words are printed: by its note it starts on {', '.join(_law._iso_date(d) for d in late)}. Read the note, and say which words held for the case")
        elif _COURT.search(part):
            (points if _CARRIED_OUT.search(part) or re.match(r"\[\s*합헌", part) else doubts).append(f"the Constitutional Court (헌법재판소) decided on {label}: {short}. Read the decision before you use these words")
        elif re.search(r"유효|효력", part):
            until = max(named, default="")
            if until and day <= until:
                days.append(_next(until))
                points.append(f"a part of {label} holds only until a day: {short}")
            else:
                doubts.append(f"a part of {label} {'was valid only until ' + _law._iso_date(until) + ', and is still printed' if until else 'holds only for a time that is not told'}: {short}")
        elif "이동" in part:
            points.append(f"the number {label} was given to another article, or moved: {short}")
        else:
            doubts.append(f"{label} has a note that this program does not know: {short}")
    return doubts, points, days


def _next(day: str, days: int = 1) -> str:
    return (date.fromisoformat(_law._iso_date(day)) + timedelta(days=days)).strftime("%Y%m%d")


def _official_page(said: dict[str, Any]) -> str:
    page = str(said.get("출처", ""))
    if urlsplit(page).hostname != "www.law.go.kr" or urlsplit(page).scheme != "https":
        raise _odd("출처")
    return page


def _identify(law: Law, said: dict[str, Any], day: str) -> None:
    number, name = str(said.get("법령ID", "")), said.get("법령명")
    if not re.fullmatch(r"\d{6}", number) or not isinstance(name, str) or not name or law.number and number != law.number:
        raise _odd("the number or name of the law")
    if str(said.get("기준일")) != day:
        raise _odd("the day")
    law.number, law.name, law.who = number, name, {"law_id": number}


def _rows(said: dict[str, Any]) -> list[dict[str, Any]]:
    rows = said.get("조문목록")
    if not isinstance(rows, list) or not all(isinstance(r, dict) and re.fullmatch(r"제\d+조(?:의\d+)?", str(r.get("조문"))) for r in rows):
        raise _odd("the list of the articles")
    return rows


def _rest(law: Law, version: Version, rows: list[dict[str, Any]], total: int) -> list[dict[str, Any]]:
    """The whole list of the articles: the service gives a hundred at a time (the Civil Act has more than a thousand)."""
    while len(rows) < total:
        answer = _ask("get_article_list", mst=version.mst, ef_yd=version.begins, offset=len(rows))
        said = answer.said if answer else {}
        more = _rows(said)
        if not more or (str(said.get("법령ID")), said.get("시행일자"), _count(said, "조문수"), _count(said, "offset")) != (law.number, version.begins, total, len(rows)):
            raise _odd("the rest of the list of the articles")
        rows = rows + more
    if len(rows) != total:
        raise _odd("the number of the articles")
    return rows


def read(law: Law, day: str, wanted: Wanted | None) -> Reading:
    """The article on a day; without one, the list of the articles."""
    asked = {} if wanted is None or wanted.annex else {"no": wanted.no}
    answer = _ask("get_law_as_of_date", **law.who, date=day, **asked)
    if answer is None:
        die(f"the service has no law with the number {', '.join(law.who.values())}. Find it with `fazan search --in kr WORDS`, in Korean", EXIT_NOT_FOUND, tool=TOOL)
    said = answer.said
    _identify(law, said, day)
    page, found = _official_page(said), said.get("결과")
    base = Reading(day, "", "", page, answer.when, answer.body, coming=_count(said, "시행예정_수"), called=str(said.get("당시_법령명") or ""))
    if found == "시행 전":
        first = _version(said.get("최초_시행본"), "최초_시행본")
        if first.begins <= day:
            raise _odd("a law that is not in force before a day that has passed")
        return replace(base, state="not_yet_in_force", mark=f"NOT YET IN FORCE on this date: the act started on {first.begins}", version=first)
    if found == "폐지":
        last = _version(said.get("마지막_시행본"), "마지막_시행본")
        if last.begins > day:
            raise _odd("a law repealed before its repeal")
        return replace(base, state="not_in_force", mark=f"NOT IN FORCE on this date: the act is repealed from {last.begins}", version=last)
    if found not in (None, "없음"):
        raise _odd(f"결과 {found!r}")
    version = _version(said.get("적용버전"), "적용버전")
    if version.begins > day or version.next and version.next <= day or f"lsiSeq={version.mst}&efYd={version.begins}" not in page:
        raise _odd("the version of the day")
    base = replace(base, state="in_force", mark=f"text of the act since {version.begins}", version=version)
    doubts = [f"the service adds something that this program does not know ({', '.join(odd)}): look at {page}"] if (odd := [k for k in said if k not in _KNOWN]) else []
    if wanted is None or wanted.annex:
        if found or not (rows := _rows(said)):
            raise _odd("the list of the articles")
        if wanted is None:
            rows = _rest(law, version, rows, _count(said, "조문수"))
            return replace(base, lines=tuple(f"{r['조문']}\t{r.get('제목') or ''}\t{'gone' if r.get('삭제') else ''}" for r in rows), doubts=tuple(doubts))
        return _annex(base, version, wanted, doubts)
    if found:
        if said.get("요청_조문") != wanted.label or "조문_원문" in said or not _count(said, "조문수"):
            raise _odd("an article that the law does not have")
        return replace(base, state="not_in_force", mark="NOT IN FORCE on this date: the act has no such provision in the version of this date", doubts=tuple(doubts))
    article = said.get("조문_원문")
    if not isinstance(article, dict) or article.get("조문") != wanted.label or not isinstance(article.get("본문"), str) or not _same(article["본문"]).startswith(wanted.label) or not isinstance(article.get("참고자료", ""), str):
        raise _odd("the article")
    if odd := [k for k in article if k not in ("조문", "제목", "본문", "항", "시행일자", "참고자료", "삭제")]:
        doubts.append(f"the service gives a part of this article in a field that this program does not know ({', '.join(odd)}), so words can be missing")
    if article.get("시행일자") not in (None, version.begins):
        doubts.append(f"the service gives {wanted.label} another first day ({article['시행일자']}) than the version of the law: look at {page}")
    lines = [*_lines(article["본문"]), *_words(article.get("항", []), *_BELOW["항"], doubts)]
    remarks = article.get("참고자료", "")
    if article.get("삭제") or re.fullmatch(rf"{wanted.label}삭제(?:<[^<>]*>)?", _same(article["본문"])):
        return replace(base, state="not_in_force", mark="NOT IN FORCE on this date: deleted (삭제)", published=tuple(_tagged(article["본문"])), title=str(article.get("제목") or ""), notes=tuple(_lines(remarks)), doubts=tuple(doubts))
    if article["본문"].strip() == wanted.label or len(_same("".join(lines))) <= len(_same(f"{wanted.label}({article.get('제목') or ''})")):
        doubts.append(f"the service gives no words of {wanted.label}: look at {page}")
    more, points, days = _remarks(" ".join([remarks, *re.findall(r"\[\s*(?:시행일|단순위헌|위헌|헌법불합치|한정)[^\[\]]*\]", "\n".join(lines))]), day, wanted.label)
    doubts += more
    for late in said.get("늦은_시행") or []:
        if not isinstance(late, dict) or not _real(late.get("시행일자")):
            raise _odd("늦은_시행")
        part = str(late.get("부분"))
        paragraph = re.search(r"제(\d+)항", part)
        shown = not paragraph or int(paragraph[1]) > 20 or any(line.startswith(chr(0x245F + int(paragraph[1]))) for line in lines)  # ① is U+2460
        told = f"{part} starts or changes on {_law._iso_date(late['시행일자'])}, by an act that is already in this version"
        (doubts if shown else points).append(told + (", and the service does not say whether the words printed for it held before that day" if shown else ". It is not in the words of this day"))
        days.append(str(late["시행일자"]))
    published = _tagged("\n".join([*lines, remarks]))
    if young := [d for d in published if d > day]:
        doubts.append(f"the words that the service has for {_law._iso_date(day)} already name a change published on {_law._iso_date(max(young))}: they are not sound for this day")
    points += _missing_words(lines, wanted.label, page, doubts)
    return replace(base, title=str(article.get("제목") or ""), lines=tuple(lines), notes=tuple(_lines(remarks)), doubts=tuple(dict.fromkeys(doubts)), open=tuple(dict.fromkeys(points)), days=tuple(sorted(set(days))), published=tuple(published))


def _missing_words(lines: list[str], label: str, page: str, doubts: list[str]) -> list[str]:
    """Open points on what a provision needs and the service does not print with it. A cut goes to the doubts."""
    text = "\n".join(lines)
    if re.search(r"(?:…|\.\.\.)\s*$|길어서|이하 생략", text, re.M):
        doubts.append(f"the service seems to have cut {label}: read it at {page}")
    out = []
    if IMAGE in text:
        out.append(f"{label} holds pictures that were not read: compare them at {page}")
    elif _FORMULA.search(text) and not re.search(r"[┌┏│＝=×÷]", text):
        out.append(f"{label} speaks of a table or a formula that the service does not print: look at {page}")
    if annexes := list(dict.fromkeys(re.sub(r"\s", "", a) for a in re.findall(r"별표(?:\s*\d+(?:의\s*\d+)?)?", text))):
        out.append(f"{label} refers to an annex ({', '.join(annexes[:5])}), whose words are not compared here: ask for it with `--article \"별표 1\"`, by its number")
    return out


def _annex(base: Reading, version: Version, wanted: Wanted, doubts: list[str]) -> Reading:
    answer = _ask("get_attached_form", mst=version.mst, ef_yd=version.begins, no=wanted.no)
    rows = answer.said.get("별표") if answer else None
    if not isinstance(rows, list) or "법령명_주의" in answer.said:
        raise _odd("the annexes")
    held = [r for r in rows if isinstance(r, dict) and _same(str(r.get("별표"))) == _same(wanted.label) and r.get("구분") == "별표"]
    if not held:
        told = f"the service names no {wanted.label} in the version of {_law._iso_date(version.begins)}. Some annexes of old versions have no number there, so this does not prove that there was none: look at {base.page}"
        return replace(base, state="unknown", mark="CHECK: the service names no annex of this number", doubts=(*doubts, told))
    row = held[0]
    if len(held) > 1 or answer.said.get("시행일자") != version.begins or not isinstance(row.get("본문"), str) or not row["본문"].strip():
        raise _odd("the text of the annex")
    lines = [line.rstrip() for line in row["본문"].split("\n") if line.strip()]
    if "주의" in answer.said or row.get("전체줄수") != row.get("실린줄수"):
        doubts.append(f"the service gives only {row.get('실린줄수')} of the {row.get('전체줄수')} lines of {wanted.label}: read the rest in the PDF, {row.get('원문PDF')}")
    lines = [" " + line if re.match(r"#|> \[", line) else line for line in lines]
    published = _tagged("\n".join(lines))
    if any(d > base.day for d in published):
        doubts.append(f"the words of {wanted.label} already name a later change: they are not sound for {_law._iso_date(base.day)}")
    points = ["an annex can hold pictures, and the service prints its tables as text: compare the PDF on the page before you rely on a figure"]
    return replace(base, title=str(row.get("제목") or ""), lines=tuple(lines), doubts=tuple(doubts), open=tuple(points), published=tuple(published), body=answer.body)


# ---------------- the copy ----------------


def _of_copy(law: Law, day: str, wanted: Wanted, held: kr_copy.Copy) -> Reading:
    file, why = held.at(wanted.label, day)
    c = file.commit
    version = Version(file.head["시행일자"].replace("-", ""), c.published, c.number, c.kind, file.head.get("법령MST", ""))
    base = Reading(day, "unknown", "CHECK: the words of this date are not known", file.page, file.when, file.body, version)
    law.number, law.name = law.number or file.head.get("법령ID", ""), law.name or file.head.get("제목", "")
    if why:
        return replace(base, doubts=(f"{_law._iso_date(day)} cannot be decided from the copy: {why}",))
    if wanted.label not in file.articles:
        return replace(base, state="not_in_force", mark=f"{COPY_MARK}; NOT IN FORCE on this date: the copy has no such provision")
    title, lines = file.articles[wanted.label]
    if re.match(r"삭제", _same("".join(lines)).removeprefix(wanted.label)):
        return replace(base, state="not_in_force", mark=f"{COPY_MARK}; NOT IN FORCE on this date: deleted (삭제)")
    clean = [x for line in lines for x in _lines(line)]
    return replace(base, state="in_force", mark=f"{COPY_MARK}; text of the act on {day}", title=title, lines=tuple(clean), published=tuple(_tagged("\n".join(clean))))


def _copy_told(why: str, file_page: str) -> str:
    return f"UNOFFICIAL COPY: the official service failed ({why[:300]}). These words come from legalize-kr, which is not official: {file_page}. The copy leaves out the notes on parts that start later and on decisions of the Constitutional Court. Do this again when the official service is back"


def _either(official: Callable[[], Any], copy: Callable[[str], Any]) -> Any:
    """What the official service gives; when it fails, the same question to the copy, from its beginning."""
    try:
        return official()
    except Down as down:
        why = str(down)
    info(f"WARNING: the official service of Korea failed: {why}. Now the unofficial copy legalize-kr is read", tool=TOOL)
    try:
        return copy(why)
    except Down as more:
        die(f"the official service of Korea failed ({why}), and the unofficial copy cannot take its place: {more}. This says nothing about the law. Try again later, or read {SITE}", EXIT_UPSTREAM, tool=TOOL)


def _copied(asked: str, law: Law | None) -> tuple[Law, kr_copy.Copy]:
    """The law in the copy, which files laws by their names of today."""
    named = recognise(asked)
    number = named.id.removeprefix("kr/") if named else ""
    name = law.name if law and law.name else asked if not named else "" if number.isdecimal() or number.startswith("mst-") else number
    if not name:
        raise Down(f"it files laws by name, and only the official service knows the name of {asked}. Ask with the Korean name, such as kr/주택임대차보호법")
    held = kr_copy.Copy(name, law.number if law else "")
    found = held.file(len(held.commits) - 1).head
    if not re.fullmatch(r"\d{6}", found.get("법령ID", "")):
        raise Down("its file does not say which law it is")
    return Law({}, found.get("제목", name), found["법령ID"]), held


# ---------------- printing ----------------


def _printed(r: Reading, wanted: Wanted) -> str:
    mark = "CHECK: something about these words is open, read the warnings; " + r.mark if r.doubts and not r.mark.startswith("CHECK") else r.mark
    words = r.lines or ((f"[the words of {_law._iso_date(r.day)} are not known]",) if r.state == "unknown" else (NOTHING,))
    title = re.sub(r"[\[\]]", "", r.title)
    return "\n".join([heading(f"{wanted.pid} — {wanted.label}{f': {title}' if title else ''}", [mark]), *words, *([""] if r.notes else []), *(NOTE + n.strip() for n in r.notes)])


# ---------------- commands ----------------


def cmd_search(a: argparse.Namespace) -> None:
    query = " ".join(unicodedata.normalize("NFC", a.query).split())
    if not re.search(r"[\u1100-\u11ff\uac00-\ud7a3]", query):
        die("the service searches Korean names only, such as 주택임대차 or 근로기준법. It gives no English names, and this program does not guess", EXIT_USAGE, tool=TOOL)
    try:
        rows, total = _named(query)
    except Down as down:
        die(f"the search did not work: {down}. This does not say whether such a law exists", EXIT_UPSTREAM, tool=TOOL)
    newest: dict[str, dict[str, str]] = {}
    today = _law._today8()
    for r in sorted(rows, key=lambda r: (r["시행일자"] <= today, r["시행일자"])):  # the version of today counts, not one still to come
        newest[_same(r["법령명"])] = r
    if not newest:
        die(f"no Korean law has {query!r} in its name", EXIT_NOT_FOUND, tool=TOOL)
    # One law can stand here twice, under an older name.
    short = {_same(r["약칭"]) for r in newest.values() if r.get("약칭") and _same(r["약칭"]) != _same(r["법령명"])}
    order = lambda r: (_same(query) not in (_same(r["법령명"]), _same(r.get("약칭", ""))), "폐지" in r.get("제개정", ""), len(r["법령명"]), r["법령명"])  # noqa: E731
    for r in sorted(newest.values(), key=order)[: a.limit]:
        over = "폐지" in r.get("제개정", "") and r["시행일자"] <= today
        named = f" (약칭: {r['약칭']})" if r.get("약칭") and _same(r["약칭"]) != _same(r["법령명"]) else ""
        old = " [an older name or law: compare the one with this short name]" if _same(r["법령명"]) in short else ""
        emit({"id": f"kr/mst-{r['MST']}", "title": f"{r['법령명']}{named}, {r.get('법령구분', '')}{old}", "in_force_from": _law._iso_date(r["시행일자"]), "citation_url": f"{SITE}/LSW/lsInfoP.do?lsiSeq={r['MST']}&efYd={r['시행일자']}", **({"vigencia_agotada": "S"} if over else {})})
    if total > len(rows):
        info(f"the service found {total} versions of laws and {len(rows)} were read: add a word when yours is not there", tool=TOOL)


def cmd_text(a: argparse.Namespace) -> None:
    day = _law.day_asked(a.as_of)
    held: list[Law] = []
    wanted = _wanted(a.article) if a.article else None

    def official() -> tuple[Law, Wanted | None, Reading, str]:
        law, provision = _open(a.id)
        held.append(law)
        want = wanted or (_wanted(provision) if provision else None)
        r = read(law, day, want)
        if want and not want.annex and r.state == "not_in_force" and r.version and "no such provision" in r.mark and day < _law._today8():
            if "no such provision" in read(law, _law._today8(), want).mark:
                die(f"{law.id} ({law.name}) has no {want.label} on {_law._iso_date(day)}, nor today: look at {r.page}", EXIT_NOT_FOUND, tool=TOOL)
        elif want and "no such provision" in r.mark:
            die(f"{law.id} ({law.name}) has no {want.label}: look at {r.page}", EXIT_NOT_FOUND, tool=TOOL)
        return law, want, r, ""

    def copy(why: str) -> tuple[Law, Wanted | None, Reading, str]:
        named = recognise(a.id)
        want = wanted or (_wanted(unquote(named.provision.strip("/"))) if named and named.provision else None)
        if want is None or want.annex:
            raise Down("only single articles are read from it")
        law, files = _copied(a.id, held[0] if held else None)
        r = _of_copy(law, day, want, files)
        if r.state == "unknown":
            raise Down(r.doubts[0])
        return law, want, r, _copy_told(why, r.page)

    law, want, r, unofficial = _either(official, copy)
    if not want and r.state != "in_force":
        die(f"{law.id}: {r.mark}. See {law.page}", EXIT_NOT_FOUND, tool=TOOL)
    if r.state == "unknown":
        die(f"{law.id}: {r.doubts[0] if r.doubts else r.mark}", EXIT_UPSTREAM, tool=TOOL)
    older = _older(law, day) if r.state == "not_yet_in_force" and not unofficial else ""
    told = [*([unofficial] if unofficial else []), *r.doubts, *r.open, *([older] if older else [])]
    current = not unofficial and r.version is not None and (not r.version.next or r.version.next > _law._today8()) and r.state == "in_force"
    late = [LATE] if current else []
    if not want:
        told.append("only the list of the articles was read: ask for the words of each with --article")
    for line in (*told, *([] if r.state == "in_force" else [r.state.replace("_", " ").upper()])):
        info(f"WARNING: {law.id}: {line}", tool=TOOL)
    label = want.label if want else ""
    head = [
        f"# {r.called or law.name}{f', {label}' if label else ''}", "", f"- **Act:** `{law.id}`{f' (called {law.name} today)' if r.called and r.called != law.name else ''}", f"- **Citation URL:** {r.page}", f"- **Text of:** {_law._iso_date(day)}",
        *([f"- **Version:** {r.version.told}"] if r.version else []), f"- **Source:** {kr_copy.CREDIT if unofficial else _law.CREDITS['kr']}", *(f"- **WARNING:** {t}" for t in told), *(f"- **Note:** {n}" for n in _ahead(r, unofficial)),
    ]
    printed = _printed(r, want) if want else _listed(r)
    write_artifact(
        a.out,
        safe_filename(f"{law.id}{f'_{want.pid}' if want else ''}_asof_{day}{'_UNOFFICIAL-COPY' if unofficial else ''}.md"),
        "\n".join([*head, "", "---", "", printed]) + "\n",
        kind="law", source_url=r.page, retrieved_at=r.when or now_iso(), source_bytes=r.body, citation_url=r.page, version_or_as_of=day,
        extra={
            "id": law.id, "jurisdiction": "kr", "official": not unofficial, "article": label or None, "act_status": r.state, "gaps": told, **({"copy": r.page, "credit": kr_copy.CREDIT} if unofficial else {}),
            **completeness((), may_lack=late, failed=bool(r.doubts or unofficial or not want)),
        },
    )


def _listed(r: Reading) -> str:
    out = []
    for line in r.lines:
        label, title, gone = line.split("\t")
        want = _wanted(label)
        mark = "NOT IN FORCE on this date: deleted (삭제)" if gone else "CHECK: words not read, ask for this article"
        out.append(f"{heading(f'{want.pid} — {label}' + (f': {re.sub(r'[\[\]]', '', title)}' if title else ''), [mark])}\n{NOTHING if gone else '[words not read]'}")
    return "\n\n".join(out)


def _ahead(r: Reading, unofficial: str = "") -> list[str]:
    """What is published and has not started, and the day in Korea when it is another one than here."""
    if unofficial:
        return []
    today, there = _law._today8(), _korean_day()
    out = []
    if r.coming and r.version and r.version.next > today:
        out.append(f"{r.coming} published version{'s' * (r.coming > 1)} of this law {'have' if r.coming > 1 else 'has'} not started, the next on {_law._iso_date(r.version.next)}. The words above do not hold them")
    if there > today and r.version and r.version.next and today < r.version.next <= there:
        out.append(f"in Korea it is already {_law._iso_date(there)}, and a new version began that day: ask again for that date tomorrow")
    return out


def _korean_day() -> str:
    """The day in Korea, which begins nine hours before that of UTC. A user in Europe or America can still have the day before."""
    return datetime.now(timezone(timedelta(hours=9))).strftime("%Y%m%d")


def _older(law: Law, day: str) -> str:
    """The law of the same name that was in force before this one began."""
    general = f"{law.id} had not started on {_law._iso_date(day)}, and another law can have ruled then"
    try:
        rows = [r for r in _named(law.name)[0] if _same(r["법령명"]) == _same(law.name) and r["시행일자"] <= day]
        if not rows:
            return f"{general}. The service lists none with the same name"
        other = Law({"mst": max(rows, key=lambda r: r["시행일자"])["MST"]})
        answer = _ask("get_law_as_of_date", **other.who, date=day)
        _identify(other, answer.said if answer else {}, day)
    except Down:
        return f"{general}: it could not be looked up here"
    if other.number == law.number:
        return general
    return f"{general}: an older law of the same name, {other.id}, was there. Compare it too: `fazan compare {other.id} <article>`"


# ---------------- a comparison ----------------


@dataclass
class Found:
    """The acts that touched an article around the dates of a case, and their supplementary provisions."""

    steps: list[Version] = field(default_factory=list)  # versions that started between the dates
    touched: list[Version] = field(default_factory=list)  # those that changed the article
    rules: dict[str, tuple[str, list[str]]] = field(default_factory=dict)  # act -> (its name, its rules as they are printed)
    gaps: dict[str, bool] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def acts(self) -> dict[Version, str]:
        """Each act that changed the article, once, with what is told of it. The parts of one act can start on several days."""
        out: dict[tuple[str, str], list[Version]] = {}
        for v in self.touched:
            out.setdefault((v.number, v.published), []).append(v)
        return {
            vs[0]: vs[0].told + "".join(f" and {_law._iso_date(v.begins)}" for v in vs[1:]) + (". Its parts started on different days, and this program does not tell which day is that of the article" if len(vs) > 1 else "")
            for vs in out.values()
        }


def _between(law: Law, wanted: Wanted, early: Reading, late: Reading, out: Found) -> None:
    """The versions that started between two readings, by the comparison of the service itself, which also has to agree with ours."""
    answer = _ask("compare_law_versions", law_id=law.number, from_date=early.day, to_date=late.day, **({} if wanted.annex else {"no": wanted.no}))
    said = answer.said if answer else {}
    try:
        ends = [_version(said[k]["시행본"], k).begins for k in ("시작_시점", "끝_시점")]
        steps = [_version(v, "사이에_시행된_개정") for v in said["사이에_시행된_개정"]]
        counted, totals = _count(said, "사이에_시행된_개정_수"), said["대비"]["요약"]
        changed = sum(int(totals[k]) for k in ("신설", "개정", "삭제"))
    except (KeyError, TypeError, ValueError):
        raise _odd("the comparison of two versions") from None
    if said.get("결과") != "비교함" or str(said.get("법령ID")) != law.number or ends != [early.version.begins, late.version.begins] or counted != len(steps):
        raise _odd("the comparison of two versions")
    out.steps = steps
    if changed and not wanted.annex and early.plain == late.plain:
        out.gaps[f"the service itself says that {wanted.label} changed between {_law._iso_date(early.day)} and {_law._iso_date(late.day)}, and its words read here are the same: compare them at {early.page} and {late.page}"] = True
    if whole := [v for v in steps if "전부개정" in v.kind]:
        out.gaps[f"the law was wholly rewritten between the dates, by {'; '.join(v.told for v in whole)}. The same number can stand for another rule before and after: look for the rule under other numbers too"] = False


def _changed(law: Law, wanted: Wanted, readings: list[Reading], out: Found) -> None:
    """Which versions changed the article: those that it names itself, and where the words differ without one, by reading between the dates."""
    named = {d for r in readings for d in r.published}
    out.touched = [v for v in out.steps if v.published in named]
    left = MAX_READ
    for early, late in zip(readings, readings[1:]):
        inside = [v for v in out.steps if early.day < v.begins <= late.day]
        if early.plain == late.plain or not inside or any(v in out.touched for v in inside):
            continue
        low, high = -1, len(inside) - 1  # inside[high] has other words than those before inside[low + 1]
        while high - low > 1 and left:
            left -= 1
            middle = (low + high) // 2
            low, high = (middle, high) if read(law, inside[middle].begins, wanted).plain == early.plain else (low, middle)
        if high - low > 1:
            out.gaps[f"it was not found which act changed {wanted.label} between {_law._iso_date(early.day)} and {_law._iso_date(late.day)}: look at the history of the law, {law.page}"] = False
        else:
            out.touched += [v for v in inside if v.begins == inside[high].begins and v not in out.touched]


def _names(rule: str, label: str) -> bool:
    return bool(re.search(rf"{label}(?!의\d)", _same(rule)))


def _rules(law: Law, wanted: Wanted, readings: list[Reading], same: bool, out: Found) -> None:
    """The supplementary provisions of the acts that touched the article, from up to three years before the first date."""
    first = min(r.day for r in readings)
    recent = {d for r in readings for d in r.published if d > str(int(first) - applicable.RECENT)}
    days = sorted(recent | {v.published for v in out.touched})
    if not days:
        return
    try:
        base = _next(days[0], -1)
        answer = _ask("get_law_as_of_date", law_id=law.number, date=base, no="1")
        if answer and answer.said.get("결과") == "시행 전":  # the act itself is that young
            start = _version(answer.said.get("최초_시행본"), "최초_시행본")
            out.gaps[f"{law.id} itself began on {_law._iso_date(start.begins)}, and the service does not give its own supplementary provisions: read them at {law.rules_page(start.number, start.published)}"] = False
            days = [d for d in days if d > start.published]
            answer = _ask("get_law_as_of_date", law_id=law.number, date=start.begins, no="1") if days else None
            if not days:
                return
        held = answer.said.get("부칙_적용례_경과조치") if answer else None
        if held == "확인 불가" or not isinstance(held, dict):
            raise Down("the service could not read them")
        rows = [(str(row["공포번호"]).lstrip("0"), str(row["공포일자"]), str(row["내용"])) for row in held["발췌"]]
    except (Down, KeyError, TypeError) as exc:
        out.gaps[f"the supplementary provisions (부칙) of the acts that changed {wanted.label}, published on {', '.join(map(_law._iso_date, days))}, could not be read ({exc}): read them at {law.page}"] = same
        return
    starts: dict[tuple[str, str], list[str]] = {}
    for v in out.steps:
        starts.setdefault((v.number, v.published), []).append(v.begins)
    inside = {(v.number, v.published) for v in out.steps}
    acts: dict[tuple[str, str], list[str]] = {}
    for number, published, words in rows:
        if published in days or (number, published) in inside and _names(words, wanted.label):
            acts.setdefault((number, published), []).append(words)
    printed = 0
    for (number, published), rules in sorted(acts.items(), key=lambda act: act[0][1], reverse=True):
        begun = starts.get((number, published), [])
        name = f"act 제{number}호 of {_law._iso_date(published)}" + (f", in force from {' and '.join(map(_law._iso_date, begun))}" if begun else "")
        shown = []
        for n, words in enumerate(sorted(rules, key=lambda w: not _names(w, wanted.label)), 1):
            if printed >= MAX_RULES:
                out.gaps[f"more supplementary provisions of {name} were not printed: read them at {law.rules_page(number, published)}"] = False
                break
            printed += 1
            title = re.match(r"\s*(제\d+조(?:의\d+)?|[①-⑳])\s*(\([^()]*\))?", words)
            shown.append("\n".join([heading(f"rule-{number}-{n} — 부칙{f' {title[1]}{title[2] or ""}' if title else ''}", [f"text of the act since {begun[0] if begun else published}"]), *_lines(words)]))
        out.rules[f"제{number}호"] = name, shown
    for v, told in out.acts.items():
        if (v.number, v.published) not in acts:
            out.gaps[f"{wanted.label} changed with {told}. The service picks out no rule of this act on older cases. Read its supplementary provisions at {law.rules_page(v.number, v.published)}"] = False
    lost = [d for d in days if d not in {p for _, p in acts} | {v.published for v in out.touched}]
    if lost:
        out.gaps[f"{wanted.label} names a change published on {', '.join(map(_law._iso_date, lost))}, and the service picks out no rule of that act on older cases: look at the supplementary provisions at the end of {law.page}"] = False
    out.notes.append(f"the rules below are those that the service picks out by their titles (적용례, 경과조치, 종전). An act can have others, and the clause on its start (시행일): {law.page}")


def _official(a: argparse.Namespace, days: dict[str, str], held: list[Law]) -> applicable.Comparison:
    law, provision = _open(a.id)
    held.append(law)
    wanted = _asked(a, provision)
    readings = [read(law, day, wanted) for day in sorted(set(days.values()))]
    if all("no such provision" in r.mark or "names no annex" in r.mark for r in readings):
        die(f"{law.id} ({law.name}) has no {wanted.label} in the versions of these dates: look at {law.page}", EXIT_NOT_FOUND, tool=TOOL)
    out = Found()
    versions = [r for r in readings if r.version and r.state != "not_yet_in_force" and "repealed" not in r.mark]
    same = len({r.plain for r in readings}) == 1 and all(r.state == "in_force" for r in readings)
    if versions and versions[0].version.begins != versions[-1].version.begins:
        try:
            _between(law, wanted, versions[0], versions[-1], out)
            _changed(law, wanted, versions, out)
        except Down as down:
            out.gaps[f"the acts between the dates could not be listed ({down}): look at {law.page}"] = same
    if versions:
        _rules(law, wanted, versions, same, out)
    for r in readings:
        out.gaps |= dict.fromkeys(r.doubts, True)
        out.gaps |= {told: IMAGE in "".join(r.lines) and "pictures" in told and len({x.version for x in versions}) > 1 for told in r.open}
    early, late = readings[0], readings[-1]
    if early.state == "not_yet_in_force":
        out.gaps[_older(law, early.day)] = False
    for r in readings:
        if "repealed" in r.mark:
            out.gaps[f"{r.version.told}, ended {law.id}. It can keep the old law for older cases, and another law can have taken its place: read {law.rules_page(r.version.number, r.version.published)}"] = False
            break
    if late.state == "in_force":
        out.gaps[LATE] = False
    if len({"\n".join(r.lines) for r in versions if r.lines}) > len({r.plain for r in versions if r.lines}):
        out.notes.append("between some dates only spaces, dots or the dates of changes in <...> differ, which is not counted as another wording")
    called = {r.called for r in readings if r.called and r.called != law.name}
    out.notes += [f"the law had another name on some of the dates: {', '.join(sorted(called))}"] if called else []
    out.notes += [f"{wanted.label} changed with {told}" for told in out.acts.values()]
    return _compared(law, wanted, days, readings, out, {"official": True}, [*out.notes, *_ahead(late)])


def _asked(a: argparse.Namespace, provision: str) -> Wanted:
    if not a.article and not provision:
        die("which article? For example `fazan compare kr/001248 6의3`", EXIT_USAGE, tool=TOOL)
    return _wanted(a.article or provision)


def _compared(law: Law, wanted: Wanted, days: dict[str, str], readings: list[Reading], out: Found, own: dict[str, Any], notes: list[str]) -> applicable.Comparison:
    by_words: dict[str, list[str]] = {}
    for r in readings:
        by_words.setdefault(_printed(r, wanted), []).append(r.day)
    body: list[str] = []
    for words, held in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in held for name, d in days.items() if d == day), "", words, ""]
    states = {r.day: r.state for r in readings}
    return applicable.Comparison(
        act=law.id,
        article=wanted.label,
        title=f"{law.name}, {wanted.label}",
        body=[*body, RULES, "", *(line for act, (name, rules) in out.rules.items() for line in (f"## {act}: {name}", "", *(part for rule in rules for part in (rule, ""))))],
        act_status={name: states[day] for name, day in days.items()},
        differs=len({r.plain for r in readings}) > 1,
        changing_acts=[{"id": act, "rules": len(rules)} for act, (_, rules) in out.rules.items()],
        gaps=out.gaps,
        source_url=readings[-1].page,
        citation_url=readings[-1].page,
        notes=notes,
        recent=[*out.rules],
        own=own,
        rule_days=tuple(d for r in readings for d in r.days),
    )


def _from_copy(a: argparse.Namespace, days: dict[str, str], law: Law | None, why: str) -> applicable.Comparison:
    named = recognise(a.id)
    wanted = _asked(a, unquote(named.provision.strip("/")) if named else "")
    if wanted.annex:
        raise Down("annexes are not read from it")
    law, files = _copied(a.id, law)
    readings = [_of_copy(law, day, wanted, files) for day in sorted(set(days.values()))]
    if all("no such provision" in r.mark for r in readings):
        raise Down(f"it has no {wanted.label} on these dates, and only the official service can say that there is none")
    out = Found(gaps={_copy_told(why, readings[-1].page): True})
    for r in readings:
        out.gaps |= dict.fromkeys(r.doubts, True)
    out.gaps[f"no supplementary provisions were read from the copy: they stand at the end of {readings[-1].page}"] = False
    notes = [f"{_law._iso_date(r.day)}: from the copy at commit {r.page.split('/blob/')[1][:40]}, act 제{r.version.number}호" for r in readings]
    return _compared(law, wanted, days, readings, out, {"official": False, "copy": readings[-1].page, "credit": kr_copy.CREDIT}, notes)


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    held: list[Law] = []
    return _either(lambda: _official(a, days, held), lambda why: _from_copy(a, days, held[0] if held else None, why))


def add_parser(top: Any) -> None:
    sub = top.add_parser("kr", help="Law of South Korea: acts, decrees and rules, each article as it stood on a day, in Korean").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by Korean words of its name, or by its official short name")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="An article or an annex as it stood on a day. Without --article, the list of the articles")
    p.add_argument("id", help="kr/001248 (the number behind lsId= in its address), the Korean name of the law, or its address on law.go.kr")
    p.add_argument("--article", help="6의3 or 6-3 for 제6조의3, or \"별표 1\" for an annex")
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the rules on older cases (부칙) of the acts that changed the article", comparison)
    p.add_argument("id")
    p.add_argument("--article")
