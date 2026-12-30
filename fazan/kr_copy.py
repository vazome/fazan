"""The open copy of Korean law, legalize-kr on GitHub: what `fazan law kr` reads when the official service fails. It is not official.

One file for each law and one commit for each act that changed it. What was found on 30 December 2026, and why this module says "cannot
decide" so often:

  - A file holds every act PUBLISHED so far. The one of the act of 31 July 2020 on leases already prints words that began on 10 December
    2020, because an act of June wrote them. So neither the day of a commit nor the first day in the header of a file (시행일자) proves
    the words of a day.
  - A header has one first day, also when the parts of an act start on several. The supplementary provisions (부칙) at the end of the file say more.
  - Commits are dated 1970-01-01 when the act is older. The day of publication stands in the message. The history is rewritten now and then.

An article is therefore decided for a day only when each act published by then has surely started, or has not touched the article.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
import json
import re
from typing import Any
import unicodedata
from urllib.parse import quote

from fazan import _http, _law
from fazan._http import EXIT_UPSTREAM, RETRIEVED_AT, Stop, cached_get

TOOL = "law"
REPO = "legalize-kr/legalize-kr"
COMMITS = f"https://api.github.com/repos/{REPO}/commits"
RAW = f"https://raw.githubusercontent.com/{REPO}"
CREDIT = f"UNOFFICIAL COPY: legalize-kr (https://github.com/{REPO}), made from the data of 국가법령정보센터 (https://www.law.go.kr). The text of the law is in the public domain, the order of the files is under the MIT licence."
AN_HOUR = (50, 3600.0)  # GitHub allows 60 questions an hour without sign-in
MANY = 100  # commits on one page
MOST_PAGES = 3
MOST_OPEN = 10  # acts without a sure start whose files are compared
NEVER = "99999999"
_KINDS = ("시행령", "시행규칙")
_DAY = re.compile(r"(?<!\d)(\d{4})\s*(?:년|[.ㆍ·-])\s*(\d{1,2})\s*(?:월|[.ㆍ·-])\s*(\d{1,2})(?!\d)")


class Down(Exception):
    """A source gave nothing that can be used, with the reason. It never means that the law does not have something."""


def days_in(text: str) -> list[str]:
    """Days such as 2020년 7월 31일, 2020.7.31, 2020. 7. 31. and 1961ㆍ12ㆍ4, as YYYYMMDD."""
    out = set()
    for y, m, d in _DAY.findall(text):
        try:
            out.add(date(int(y), int(m), int(d)).strftime("%Y%m%d"))
        except ValueError:
            continue
    return sorted(out)


def fetch(url: str, **how: Any) -> tuple[int, bytes, dict[str, str], str]:
    """cached_get, whose failure can be answered with another source."""
    try:
        return cached_get(url, tool=TOOL, **how)
    except Stop as stop:
        if stop.code != EXIT_UPSTREAM or _http._CTX.call and _http._CTX.call.offline:
            raise
        raise Down(stop.reason.partition("ERROR: ")[2] or stop.reason) from None


# ---------------- the files ----------------


@dataclass(frozen=True)
class Commit:
    sha: str
    published: str
    number: str  # of the act, without zeros in front
    kind: str  # 제정, 일부개정, 전부개정, 타법개정, 폐지 ...


@dataclass(frozen=True)
class File:
    commit: Commit
    head: dict[str, str]
    articles: dict[str, tuple[str, tuple[str, ...]]]  # 제6조의3 -> (title, lines)
    starts: dict[str, str]  # number of an act -> the day by which all of it has surely started, NEVER when that is not known
    page: str
    body: bytes
    when: str


def paths(name: str) -> list[str]:
    """Where a law can stand: 소득세법 시행령 is kr/소득세법/시행령.md."""
    plain = re.sub(r"\s+", "", re.sub(r"[·・‧]", "ㆍ", unicodedata.normalize("NFC", name)))
    for kind in _KINDS:
        if plain.endswith(kind) and plain != kind:
            return [f"kr/{plain.removesuffix(kind)}/{kind}.md"]
    return [f"kr/{plain}/법률.md", f"kr/{plain}/대통령령.md"]


def commits(path: str) -> list[Commit]:
    """The acts that made and changed a law, in the order of the history, the oldest first. [] when there is no such file."""
    out: list[Commit] = []
    for page in range(1, MOST_PAGES + 1):
        status, body, _, _ = fetch(COMMITS, params={"path": path, "per_page": str(MANY), "page": str(page)}, headers={"Accept": "application/vnd.github+json"}, ttl_s=_law.FRESH_S, min_interval_s=2.0, quota=AN_HOUR)
        if status != 200:
            raise Down(f"GitHub answered HTTP {status} for the history of {path}")
        try:
            rows = json.loads(body)
            for row in rows:
                said = unicodedata.normalize("NFC", row["commit"]["message"])
                day, number = re.search(r"공포일자:\s*(\d{4})-(\d\d)-(\d\d)", said), re.search(r"공포번호:\s*0*(\d+)", said)
                kind = re.match(r"[^\n]*\(([^()\n]+)\)\s*(?:\n|$)", said)
                out.append(Commit(row["sha"], "".join(day.groups()), number[1], kind[1] if kind else ""))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise Down(f"the history of {path} in the copy has another form than expected ({type(exc).__name__})") from None
        if len(rows) < MANY:
            break
    else:
        raise Down(f"the history of {path} in the copy is longer than this program reads")
    out.reverse()
    if any(a.published > b.published for a, b in zip(out, out[1:])):
        raise Down(f"the history of {path} in the copy is not in the order of publication")
    return out


def _plain(line: str) -> str:
    """A line without the signs of Markdown."""
    return re.sub(r"\\([\\`*_{}\[\]()#+.!|<>~-])", r"\1", re.sub(r"\*\*(.+?)\*\*", r"\1", line)).strip()


def _month_later(day: str, months: int) -> date:
    at = date.fromisoformat(_law._iso_date(day))
    year, month = divmod(at.year * 12 + at.month - 1 + months, 12)
    return date(year, month + 1, min(at.day, calendar.monthrange(year, month + 1)[1]))


def _begun(clause: str, published: str) -> str:
    """The day by which everything that a clause on the start names has started. NEVER when one of its days is not told."""
    if not published or re.search(r"생략|대통령령으로 정하는 날|시행일부터|시행되는 날|경과하기 전|별도로|각각 해당", clause):
        return NEVER
    days, told = days_in(clause), len(_DAY.findall(clause))
    for count, unit in re.findall(r"공포\s*(?:한\s*날(?:로)?부터|후|일부터)\s*(\d+)\s*(개월|월|년|일|주)\s*(?:이|을)?\s*(?:경과|지난|되는)", clause):
        n = int(count)
        late = date.fromisoformat(_law._iso_date(published)) + timedelta(days=n * (7 if unit == "주" else 1)) if unit in ("일", "주") else _month_later(published, n * (12 if unit == "년" else 1))
        days.append((late + timedelta(days=2)).strftime("%Y%m%d"))  # the period can end one or two days later than the simple count
        told += 1
    told += len(at_once := re.findall(r"공포한\s*날(?:로)?부터\s*(?:이를\s*)?시행", clause)) + len(more := re.findall(r"공포한\s*날(?:로)?부터(?!\s*(?:이를\s*)?시행|\s*\d)", clause))
    days += [published] * bool(at_once or more)
    # Every "from the day" has to be one of those that were read.
    return max(days) if days and len(re.findall(r"날(?:로)?부터|일부터", clause)) <= told else NEVER


def _starts(rules: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    number, published, held = "", "", []

    def close() -> None:
        if number:
            text = "\n".join(held)
            # The clause goes up to the next article or paragraph of the supplementary provisions.
            clause = re.split(r"\n\s*(?:제\s*2\s*조|부칙|②\s*\()", text, maxsplit=1)[0]
            said = [s for s in clause.split("\n") if s.strip()]
            begun = _begun(" ".join(said), published) if any("시행" in s for s in said) else NEVER
            out[number] = NEVER if number in out else begun
    for line in rules:
        if found := re.match(r"부칙\s*(?:\(.*\))?\s*<제\s*0*(\d+)호\s*,\s*([\d.\s]+)>", line):
            close()
            number, published, held = found[1], next(iter(days_in(found[2])), ""), []
        elif line.startswith("부칙"):
            close()
            number, held = "", []
        else:
            held.append(line)
    close()
    return out


def read(path: str, commit: Commit) -> File:
    status, body, headers, url = fetch(f"{RAW}/{commit.sha}/{quote(path)}", ttl_s=_law.FRESH_S, min_interval_s=1.5)
    if status != 200:
        raise Down(f"GitHub answered HTTP {status} for {path} at {commit.sha[:10]}")
    try:
        text = unicodedata.normalize("NFC", body.decode("utf-8"))
        _, head, rest = re.split(r"^---\s*$", text, maxsplit=2, flags=re.M)
    except ValueError:
        raise Down(f"the file {path} of the copy has another form than expected") from None
    said = {m[1]: m[2].strip().strip("'\"") for m in re.finditer(r"^(\S+): *(.*)$", head, re.M)}
    if said.get("공포번호", "").lstrip("0") != commit.number or said.get("공포일자", "").replace("-", "") != commit.published or not re.fullmatch(r"\d{4}-\d\d-\d\d", said.get("시행일자", "")):
        raise Down(f"the header of {path} at {commit.sha[:10]} does not belong to act {commit.number}, or has no first day")
    main, _, rules = rest.partition("\n## 부칙")
    articles: dict[str, tuple[str, tuple[str, ...]]] = {}
    at = ""
    for line in main.splitlines():
        if found := re.match(r"#+ (제\d+조(?:의\d+)?)(?:\s*\((.*)\))?\s*(.*)$", line):
            at = found[1]
            if at in articles:
                raise Down(f"{path} at {commit.sha[:10]} has two articles {at}")
            title = _plain(found[2] or "")
            articles[at] = title, tuple(filter(None, (f"{at}({title})" if title else at, _plain(found[3]))))
        elif line.startswith("#"):
            at = ""
        elif at and line.strip():
            articles[at] = articles[at][0], (*articles[at][1], _plain(line))
    if not articles:
        raise Down(f"{path} at {commit.sha[:10]} has no articles that this program can read")
    return File(commit, said, articles, _starts([line.strip() for line in rules.splitlines()]), f"https://github.com/{REPO}/blob/{commit.sha}/{quote(path)}", body, headers[RETRIEVED_AT])


# ---------------- an article on a day ----------------


class Copy:
    """One law in the copy."""

    def __init__(self, name: str, number: str = "") -> None:
        self.files: dict[str, File] = {}
        for path in paths(name):
            if held := commits(path):
                self.path, self.commits = path, held
                break
        else:
            raise Down(f"the copy has no file for {name!r}. It files laws under their full name of today")
        self.number = number

    def file(self, at: int) -> File:
        commit = self.commits[at]
        if commit.sha not in self.files:
            held = read(self.path, commit)
            if self.number and held.head.get("법령ID") != self.number:
                raise Down(f"{self.path} in the copy is another law ({held.head.get('법령ID')}) than {self.number}")
            self.files[commit.sha] = held
        return self.files[commit.sha]

    def at(self, article: str, day: str) -> tuple[File, str]:
        """(the file whose words of the article hold on a day, "") or (the newest file by that day, why the copy cannot decide)."""
        told = [n for n, c in enumerate(self.commits) if c.published <= day]
        if not told:
            first = self.commits[0]
            why = "had not been published yet" if first.kind == "제정" else "is older than the history of the copy, which can begin with a new name of the law"
            raise Down(f"on {_law._iso_date(day)} the law {why}: the first act in the copy is of {_law._iso_date(first.published)}")
        last = told[-1]
        held = self.file(last)
        if held.head.get("상태") == "폐지" or "폐지" in held.commit.kind:
            return held, "the copy marks the law as repealed, and does not say how it stood on this day"

        def begun(n: int) -> str:
            commit = self.commits[n]
            known = held.starts.get(commit.number, NEVER)
            return max(known, held.head["시행일자"].replace("-", "")) if n == last else known

        # An act under another name of the same number would hide one of the two.
        numbers = [self.commits[n].number for n in told]
        unsure = [n for n in told if begun(n) > day or numbers.count(self.commits[n].number) > 1]
        if len(unsure) > MOST_OPEN:
            return held, f"for {len(unsure)} acts published by then the copy does not show that all of their parts had started"
        for n in unsure:
            name = f"act 제{self.commits[n].number}호, published on {_law._iso_date(self.commits[n].published)}"
            if n == 0:
                return held, f"the copy does not show that all parts of {name}, had started: it is the first text of the law there"
            if self.file(n - 1).articles.get(article) != self.file(n).articles.get(article):
                return held, f"{name}, changed {article}, and the copy does not show that this change had started"
        return held, ""
