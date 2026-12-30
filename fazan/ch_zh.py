"""Laws of the canton of Zürich, for the commands of `ch_cantons`: `fazan law ch-zh search|text|applicable`.

The collection (LS) is a loose-leaf work. Each quarter has a supplement with a number, and a law has a new text in each supplement that
changed it. A text is a PDF, back to about 2003, and an HTML page before that, which is not read here.

The page of a text on zh.ch gives days that can be wrong. In 2026 it dated the constitution of supplement 129 from 1.7.2024, while the
pages of the PDF say 1.7.2025. So the first day comes from the number of the supplement, and the stamp on the pages must say the same.
A change can start between two supplements. Then the notes of the next text tell it, and the words of that day are called not known.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from functools import cached_property
import re
from typing import Any, Iterable
from urllib.parse import quote, unquote

from lxml import html as lxml_html

from fazan import _law, ch_cantons
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, RETRIEVED_AT, cached_get, die
from fazan.ch_cantons import TOOL, Change, Unit, Version, _flat, _json, _named
from fazan.ch_zh_pdf import STARTED, WAITS, Text
from fazan.passages import heading
from fazan.regions import Region

SITE = "https://www.zh.ch"
COLLECTION = f"{SITE}/de/politik-staat/gesetze-beschluesse/gesetzessammlung"
SEARCH = f"{COLLECTION}/_jcr_content/main/lawcollectionsearch_312548694.zhweb-zhlex-ls.zhweb-cache.json"
FILES = "https://www.notes.zh.ch/appl/zhlex_r.nsf"
EVERY = 1.5  # seconds between two requests
_PAGE = re.compile(r"/zhlex-ls/erlass-(?P<number>[\w-]+?)-(?P<made>\d{4}_\d\d_\d\d)-(?P<starts>\d{4}_\d\d_\d\d)?-(?P<supplement>\d{3})\.html")
_UNTIL = re.compile(r"(\d{3}) \((?:aktuell|in Kraft bis (\d\d\.\d\d\.\d{4}))\)")


def first_day(supplement: int) -> str:
    """Supplement 121 is that of 1 July 2023, and there are four in a year."""
    quarters = 2023 * 4 + 2 + supplement - 121
    return f"{quarters // 4}{quarters % 4 * 3 + 1:02}01"


def _get(url: str, **params: Any) -> tuple[int, bytes, dict[str, str], str]:
    return cached_get(url, params=params or None, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=EVERY, tool=TOOL)


def _listed(**asked: str) -> list[dict[str, str]]:
    status, body, _, final = _get(SEARCH, includeRepealedEnactments="on", **asked)
    if status == 204:  # nothing fits
        return []
    data = _json(status, body, final)
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        die(f"{final} did not give its list of laws; try again later", EXIT_UPSTREAM, tool=TOOL)
    return rows


def find_laws(query: str, lang: str) -> list[dict[str, str]]:
    """The laws with these words in their title, each once, those in force first."""
    if lang != "de":
        die("the laws of Zürich are in German only", EXIT_NOT_FOUND, tool=TOOL)
    acts: dict[str, dict[str, str]] = {}
    for r in _listed(enactmentTitle=query):
        number, title, over = str(r.get("referenceNumber") or ""), _flat(str(r.get("enactmentTitle") or "")), bool(r.get("withdrawalDate"))
        if number and (number not in acts or "vigencia_agotada" in acts[number] and not over):
            acts[number] = {"id": f"ch-zh/{number}", "title": title, "citation_url": SITE + str(r.get("link") or ""), **({"vigencia_agotada": "S"} if over else {})}
    exact = re.compile(rf"(?<!\w){re.escape(query.lower())}(?!\w)")
    return sorted(acts.values(), key=lambda r: ("vigencia_agotada" in r, not exact.search(r["title"].lower()), len(r["title"])))


def asked(article: str) -> str:
    """The provision as this module names it. Zürich writes "§ 17 a" for what others print as § 17a, and has annexes in the same file."""
    return re.sub(r"^(\W*(?:art\w*\.?\s*)?\d+) ([a-z])(?![\w.])", r"\1\2", re.sub(r"^(anh[aä]nge?)\s+(\w+)$", r"\1-\2", article.strip(), flags=re.I), flags=re.I)


class Law(ch_cantons.Law):
    def __init__(self, canton: Region, number: str, lang: str) -> None:
        self.canton, self.number, self.lang = canton, number, lang
        self.id, self.site, self.spoken = f"{canton.code}/{number}", SITE, ["de"]
        if lang != "de":
            die(f"{self.id} has only a German text", EXIT_NOT_FOUND, tool=TOOL)
        self.held: dict[int, tuple[Text, str, str, bytes]] = {}
        self.said: dict[int, dict[str, str]] = {}  # what the page of a text says
        self.addresses: dict[int, str] = {}
        self.data = {}
        rows = [r for r in _listed(referenceNumber=number) if r.get("referenceNumber") == number and _PAGE.search(str(r.get("link")))]
        if not rows:
            die(f"the collection of Zürich has no law with the number {number}. Find it with `fazan search --in ch-zh WORDS`", EXIT_NOT_FOUND, tool=TOOL)
        newest = max(rows, key=lambda r: int(_PAGE.search(r["link"])["supplement"]))
        self._title = _flat(str(newest.get("enactmentTitle") or self.id))
        self.versions = self._history(SITE + newest["link"])
        self.newest = self.versions[-1].id

    @property
    def title(self) -> str:
        return self._title

    def _history(self, url: str) -> list[Version]:
        """Every text of the number, from the list on the page of one of them."""
        status, body, _, final = _get(url)
        root = lxml_html.fromstring(body) if status == 200 and body else None
        found: dict[int, tuple[re.Match[str], str, str]] = {}
        for option in root.xpath("//*[@href or @value]") if root is not None else []:
            link = _PAGE.search(option.get("href") or option.get("value") or "")
            told = _UNTIL.fullmatch(_flat(option.text_content()))
            if link and told and int(link["supplement"]) == int(told[1]):
                # One supplement can stand twice, with two last days for one address. The later one is that of the text.
                last = "".join(told[2].split(".")[::-1]) if told[2] else ""
                before = found.get(int(told[1]))
                found[int(told[1])] = (link, link[0], last if before is None else "" if not (last and before[2]) else max(last, before[2]))
        if not found:
            die(f"{final} did not give its list of texts; try again later", EXIT_UPSTREAM, tool=TOOL)
        out: list[Version] = []
        for supplement, (link, address, last) in sorted(found.items()):
            made, starts = link["made"].replace("_", ""), (link["starts"] or "").replace("_", "")
            begins = first_day(supplement)
            if starts and (not out or out[-1].decided != made) and starts > _day_after(begins, -100):
                begins = starts  # a new act can start between two supplements
            if out:
                out[-1] = _ended(out[-1], _day_after(begins, -1))
            self.addresses[supplement] = f"{COLLECTION}{address}"
            out.append(Version(supplement, begins, last, "", True, self._title, made, starts))
        if out[-1].ends:
            # Older pages give the last day, 31.12.2002, and newer ones the first day without the act, 01.01.2023.
            last = out[-1].ends
            self.data = {"abrogated": True, "abrogated_dates_str": f"the collection ends this act on {_law._iso_date(last)}"}
            out[-1] = _ended(out[-1], last if _day_after(last, 1)[6:] == "01" else _day_after(last, -1))
        return out

    def page(self, version: Version | None = None) -> str:
        return self.addresses[version.id if version else self.newest]

    def pdf(self, version: Version) -> str:
        return self._said(version).get("file") or self.page(version)

    def _said(self, version: Version) -> dict[str, str]:
        """The address of the file, and the title, on the page of a text."""
        if version.id not in self.said:
            status, body, _, final = _get(self.page(version))
            root = lxml_html.fromstring(body) if status == 200 and body else None
            if root is None:
                die(f"{final} gave no page (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
            file = next((m for a in root.xpath("//a/@href") if (m := re.search(r"/OpenAttachment\?Open&docid=([0-9A-F]{32})&file=([^&]+\.pdf)$", a, re.I))), None)
            old = next((a for a in root.xpath("//a/@href") if a.startswith(f"{FILES}/WebRT/")), "")
            # The link leads to a page that sends a browser on to this address.
            self.said[version.id] = {"file": f"{FILES}/WebView/{file[1]}/$File/{quote(unquote(file[2]))}" if file else "", "old": old}
        return self.said[version.id]

    def text(self, version: Version) -> tuple[Text, str, str, bytes]:
        if version.id not in self.held:
            url = self._said(version)["file"]
            status, body, headers, final = _get(url)
            if status != 200 or not body.startswith(b"%PDF"):
                die(f"{url} gave no PDF (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
            self.held[version.id] = Text(body, self.number), final, headers[RETRIEVED_AT], body
        return self.held[version.id]

    @cached_property
    def latest(self) -> list[Change]:
        return []

    def on(self, day: str) -> tuple[Version | None, str, str]:
        version, state, why = super().on(day)
        about = _law._iso_date(day)
        if version is None:
            oldest = self.versions[0]
            if state == "not_yet_in_force" and self._said(oldest)["file"] and any(c.kind == STARTED and c.starts <= day for c in self.text(oldest)[0].changes):
                return None, "unknown", f"{about}: a part of the act started before the rest, and the collection has no text of that day. See the notes in {self.pdf(oldest)}"
            return version, state, why
        if not self._said(version)["file"]:
            old = self._said(version)["old"]
            return None, "unknown", f"{about}: the text of supplement {version.id} is no PDF but an older web page, which is not read here. Open {old or self.page(version)}"
        text = self.text(version)[0]
        if text.fault:
            return None, "unknown", f"{about}: the PDF of supplement {version.id} cannot be read whole ({text.fault}). Open {self.pdf(version)}"
        if text.stamp != (first_day(version.id), version.id):
            told = f"its pages say {_law._iso_date(text.stamp[0])}, supplement {text.stamp[1]}" if text.stamp else "its pages do not give one day"
            return None, "unknown", f"{about}: the first day of the text of supplement {version.id} is not certain: {told}. Open {self.pdf(version)}"
        return version, state, why

    def _changed_later(self, version: Version, text: Text, wanted: str, day: str) -> str:
        """Why the words of this text are not those of the day: a note with a later first day, or the next text with a note of an earlier one."""
        mine = text.about(wanted)
        when = _law._iso_date(day)
        if note := next((n for u in text.units if ch_cantons.covers(u.key, wanted) for n in u.notes if WAITS.search(n)), ""):
            return f"the text for {when} prints it, and its note says that it, or a part of it, is not in force: {note!r}"
        if day < text.steps[0]:
            return f"the act started in steps, and nothing tells here whether this provision had started: {text.steps[1]!r}"
        if late := [c for c in mine if c.starts > day]:
            return f"the text for {when} holds a change that started later: {_named(late)}. The words of that day are not here"
        after = next((v for v in self.versions if v.begins > version.begins and v.decided == version.decided), None)
        if after is None or after.begins > _law._today8() or not self._said(after)["file"]:
            return ""
        following = self.text(after)[0]
        if following.fault:
            return f"the next text of the collection cannot be read whole, so nothing tells whether a change started before {when}: {self.pdf(after)}"
        known = {(c.decided, c.starts) for c in mine}
        lacking = [c for c in following.about(wanted) if (c.starts or c.decided) <= day and (c.decided, c.starts) not in known]
        return f"the text for {when} lacks a change that the next one, of {_law._iso_date(after.begins)}, dates before that day: {_named(lacking)}. Read {self.pdf(after)}" if lacking else ""

    def wording(self, article: str, day: str) -> ch_cantons.Wording:
        """A provision that the text of a day does not have can be new since then, and only the next text tells."""
        w = super().wording(article, day)
        if w.version is None or w.units or w.text is None:
            return w
        wanted = ch_cantons._wanted(article)
        why = self._changed_later(w.version, w.text, wanted, day)
        if not why and wanted in w.text.passed:
            why = f"the text for {_law._iso_date(day)} has a line that can begin this provision, and it was not read as one. Open {self.pdf(w.version)}"
        if not why:
            return w
        name = heading(f"art_{wanted} — {article}", ["CHECK: the collection does not prove the words of this date"])
        return ch_cantons.Wording("unknown", f"{name}\n[not known]", version=w.version, unread=f"{self.id}, {article}: {why}", text=w.text)

    def _judged(self, version: Version, text: Text, u: Unit, day: str) -> tuple[str, str, str, tuple[str, ...]]:
        state, printed, why, told = super()._judged(version, text, u, day)
        if not why and (unsure := text.unsure.get(next(n for n, x in enumerate(text.units) if x is u))):
            state, why = "unknown", f"{self.id}, {u.label}: the words of the PDF cannot be put in order for certain ({unsure}). Open {self.pdf(version)}"
            printed = printed.partition("\n")[0] + "\n[not known]"
        if version.id == self.newest and version.ends == "" and day > _day_after(_law._today8(), -100):
            told = (*told, f"a change of the last months shows in the collection only with the next supplement. This text is that of {_law._iso_date(version.begins)}")
        return state, printed, why, told

    def _base(self, version: Version, u: Unit, day: str) -> list[str]:
        return []

    def where(self, changes: Iterable[Change]) -> str:
        return f"Look for the numbers of volume and page (OS) in the official collection at {COLLECTION}.html"

    def corrected(self, version: Version) -> str:
        return ""


def _ended(version: Version, last: str) -> Version:
    return Version(version.id, version.begins, last, version.corrected, version.readable, version.title, version.decided, version.starts)


def _day_after(day: str, days: int) -> str:
    return (datetime.strptime(day, "%Y%m%d") + timedelta(days=days)).strftime("%Y%m%d")
