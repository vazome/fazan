"""Law of Georgia (the country) from the Legislative Herald, Matsne: `fazan law ge search|text|applicable`.

The site keeps every consolidated version of a law under the day its change was signed, which is not the day it started. Under each
article stand the acts that changed it, with their publication; the page of each act says when it entered into force. Words that wait
are yellow, with their first day, and no new version appears on that day. So a version is only where to look: here each change named
under an article must have started on the day asked, and what waits is taken out. Georgian is the law; other languages are translations.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
import re
from typing import Any, Iterable

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die, emit, info, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note
from fazan.quotes import cut
from fazan.starts import NEVER, Start, on_day, plus, wide

TOOL = "law"
SITE = "https://matsne.gov.ge"
NOTE = note("matsne.gov.ge")
PACE_S = 10.0  # what robots.txt of the site asks for
NOTHING, UNREAD = "[no words on this date]", "[not known]"
IMAGE = "[IMAGE: see the page]"
LONGEST = 60  # months after its publication in which the start of a change is looked up in its own act, which takes ten seconds. The colour is no
# proof of the past: when the day has come, the site takes it out of the version it already has.
MAX_BACK = 5  # versions read to find the words before a change
MAX_ACTS = 3  # changing acts read for their rules
MAX_RULES = 6
OWN_RULES = re.compile("ამოქმედებ|გარდამავალ|გავრცელება|დროში")  # titles of articles on the start of an act and on older cases
_WRITTEN = rf"\d{{4}} წლის \d{{1,2}} (?:{'|'.join(_law.GEORGIAN_MONTHS)})"
_BY = re.compile(rf"({_WRITTEN})\w*[^№]{{0,60}}?კანონი\s*№\s*([\w-]+)")
_IN_FIGURES = re.compile(r"\b(\d\d)[./](\d\d)[./](\d{4})")
_WAITS = re.compile(r"\((?:ეს [^()]{0,40})?ამოქმედდეს ([^()]*)\)")
_SIGNED = re.compile(r"საქართველოს პრეზიდენტი(?:ს მოვალეობის შემსრულებელი|(?!ს\b))(?:\s*\w\.){0,3}[^.;:,]{0,40}$")
# The closing article of an act: its sentences on a start, a pause or an end, and the articles that a sentence names, as in "44-ე და 47-ე მუხლები".
_CLOSING = re.compile(r"(?:ეს|ამ)\s(?:\w+\s)?(?:კანონ|კოდექს).{0,3000}?ამოქმედდ", re.S)
_WHOLE = re.compile(r"\W*(?:\d+\.\s*)?ეს (?:კანონი|კოდექსი) ამოქმედდეს\b")
_TIMED = re.compile("ამოქმედდ|შეჩერ|მოქმედებს|ძალაშია")
_NUMBER = r"\d+[⁰¹²³⁴⁵⁶⁷⁸⁹]*"
_NAMED = re.compile(rf"({_NUMBER}(?:\s*(?:,|და|[-–—])\s*{_NUMBER})*)\s*მუხლ")
_REMOVED = re.compile(r"[(\[]?\s*ამოღებულია\b[^()]*[)\]]?\s*\.?")


class Unread(Exception):
    """Why the words of a day are not known."""


@dataclass(frozen=True)
class Change:
    """An act that changed an article, as the note under the article names it."""

    name: str
    made: str  # the day it was signed
    start: Start  # as far as the note tells it: not before the act was published
    act: str = ""  # its own number at the source


@dataclass(frozen=True)
class Waiting:
    """Words that a version shows as still to come."""

    start: Start
    said: str


@dataclass(frozen=True)
class Article:
    pid: str
    label: str
    title: str
    lines: tuple[str, ...]
    notes: tuple[str, ...] = ()
    changes: tuple[Change, ...] = ()
    waiting: tuple[Waiting, ...] = ()
    points: tuple[str, ...] = ()  # for the reader to judge: a part suspended, a ruling of a court
    limited: str = ""  # a court found a part of it contrary to the constitution
    gone: bool = False

    @property
    def words(self) -> str:
        return re.sub(r"\s", "", "".join(self.lines))


@dataclass(frozen=True)
class Text:
    articles: dict[str, Article]
    url: str
    page: str
    body: bytes
    retrieved: str


@dataclass(frozen=True)
class Rule:
    pid: str
    label: str
    title: str
    lines: tuple[str, ...]


# ---------------- the page ----------------


@dataclass
class _Line:
    words: str = ""
    waits: str = ""  # its yellow words
    head: bool = False
    links: tuple[str, ...] = ()
    struck: bool = False


def _tidy(text: str) -> str:
    return " ".join(re.sub("[\u200b\xad]", "", text).replace("\xa0", " ").split())


_RAISED = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_BLOCKS = ("p", "div", "br", "table", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ul", "ol")


_YELLOW = re.compile(r"background(?:-color)?:[^;]*(?:#ffff00|#ff0\b|yellow|rgb\(255,255,0\))")


def _style(node: Any) -> str:
    return (node.get("style") or "").replace(" ", "").lower()


def _lines(root: Any) -> list[_Line]:
    out = [_Line()]

    def add(text: str | None, waits: bool) -> None:
        if text:
            if waits:
                out[-1].waits += text
            else:
                out[-1].words += text

    def walk(node: Any, waits: bool) -> None:
        tag = node.tag if isinstance(node.tag, str) else ""
        if not tag or tag in ("style", "script"):
            return
        style, named = _style(node), (node.get("class") or "").split()
        if tag in _BLOCKS and (out[-1].words.strip() or out[-1].waits.strip()):
            out.append(_Line())
        waits = waits or bool(_YELLOW.search(style)) or tag == "sup" and any(_YELLOW.search(_style(n)) for n in node.iterdescendants())
        out[-1].head |= "oldStyleDocumentPart" in named or "muxlixml" in named
        out[-1].struck |= "msoDel" in named or "line-through" in style
        if tag == "a" and (to := re.match(r"document:(\d+)|(?:https?://matsne\.gov\.ge)?/\w\w/document/view/(\d+)", node.get("href") or "")):
            out[-1].links += (to[1] or to[2],)
        if tag == "img":
            add(IMAGE, waits)
        if tag == "sup" and _tidy(node.text_content()).isdecimal():
            if waits:
                out[-1].waits = out[-1].waits.rstrip()
            else:
                out[-1].words = out[-1].words.rstrip(" \n\xa0\u200b")
            add(_tidy(node.text_content()).translate(_RAISED), waits)
        else:
            add(node.text, waits)
            for child in node:
                walk(child, waits)
                add(child.tail, waits)
        if tag in ("td", "th") and node.getnext() is not None:
            add(" | ", waits)
        if tag in _BLOCKS and (out[-1].words.strip() or out[-1].waits.strip()):
            out.append(_Line())

    walk(root, False)
    kept = [_Line(re.sub(r"(?<=[⁰¹²³⁴⁵⁶⁷⁸⁹]) +(?=[.)])", "", _tidy(line.words)), re.sub(r"(?<=[⁰¹²³⁴⁵⁶⁷⁸⁹]) +(?=[.)])", "", _tidy(line.waits)), line.head, line.links, line.struck) for line in out]
    return [line for line in kept if line.words or line.waits]


def _figures(text: str) -> list[str]:
    return [f"{y}{m}{d}" for d, m, y in _IN_FIGURES.findall(text)]


def _pid(number: str) -> str:
    """24¹ is written 24-1."""
    return re.sub("([⁰¹²³⁴⁵⁶⁷⁸⁹]+)", lambda m: "-" + m[1].translate(str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")), number)


def _sentences(words: str) -> list[str]:
    return re.split(r"\n|(?<=[ა-ჰ])\.\s+", words)


def _listed(sentence: str) -> list[str]:
    """The numbers of articles in a sentence, as its lists have them: "4 და 5"."""
    return _NAMED.findall(re.sub(r"პირველი(?=\s*(?:მუხლ|,|და|[-–—]))", "1", re.sub(r"\bმე-(?=\d)", "", re.sub(rf"({_NUMBER})-(?:ე|ლი)\b", r"\1", sentence))))


def _names(sentence: str, pid: str) -> bool:
    """Whether a sentence names this article, alone or inside "5-ე–9-ე მუხლები"."""
    for listed in _listed(sentence):
        for part in re.split(r"\s*(?:,|და)\s*", listed):
            first, *rest = (_pid(n) for n in re.split(r"\s*[-–—]\s*", part))
            if pid in (first, *rest) or rest and int(first.partition("-")[0]) <= int(pid.partition("-")[0]) <= int(rest[-1].partition("-")[0]):
                return True
    return False


def _starts(clause: str, published: str) -> Start:
    """The start that a closing article gives. Several days make a span."""
    found = [on_day(d) for d in _law.dates_in(clause)]
    if "გამოქვეყნებისთანავე" in clause:
        found.append(on_day(published))
    for days in re.findall(r"გამოქვეყნებიდან (?:მე-)?(\d+)", clause):
        found.append(Start(plus(published, int(days) - 1), plus(published, int(days) + 1)))
    if not found:
        return Start(published, NEVER)
    return found[0] if len(found) == 1 else wide(found)


def _start_of_act(words: str, published: str) -> Start:
    """The start of an act by its closing article. A sentence on the whole act gives it alone when every other one with a time names its articles, since
    `Reader._apart` blocks those: "article 4 is paused until 2028" says nothing about the start of the act."""
    timed = [s for s in _sentences(words) if re.search("ამოქმედდეს|შეჩერ", s)]
    whole = [s for s in timed if _WHOLE.match(s)]
    if len(whole) == 1 and all(_listed(s) and not re.search(r"\bთავ(?:ი|ის|ისა|ები|ების)\b", s) for s in timed if s is not whole[0]):
        start = _starts(whole[0], published)
        if start.certain:
            return start
    return _starts(words, published)


def _articles(root: Any) -> dict[str, Article]:
    out: dict[str, Article] = {}
    held: dict[str, Any] | None = None
    waits: list[str] = []
    signed = False

    def close() -> None:
        if held is None:
            return
        if waits:
            held["waiting"].append(Waiting(Start("0", NEVER), " ".join(waits)))  # yellow without a day: nobody can use it
            waits.clear()
        lines = held["lines"]
        gone = bool(_REMOVED.fullmatch(held["title"])) or bool(lines) and all(_REMOVED.fullmatch(x) for x in lines)
        read = Article(
            held["pid"], held["label"], "" if gone else held["title"], () if gone else tuple(lines), tuple(held["notes"]), tuple({c.name: c for c in held["changes"]}.values()),
            tuple(held["waiting"]), tuple(dict.fromkeys(held["points"])), held["limited"], gone,
        )
        if other := out.get(read.pid):  # an article that will be written anew stands twice: as it is, and in yellow
            old, new = (read, other) if not other.lines and other.waiting else (other, read)
            twice = "" if not new.lines and new.waiting else f"the page has two articles with the number {read.label}"
            read = replace(
                old, notes=other.notes + read.notes, changes=tuple({c.name: c for c in other.changes + read.changes}.values()), waiting=other.waiting + read.waiting,
                points=other.points + read.points, limited=twice or old.limited or new.limited,
            )
        out[read.pid] = read

    for line in _lines(root):
        both = _tidy(f"{line.waits} {line.words}") if line.waits else line.words
        named = re.match(r"\[?\s*მუხლი (\d+[⁰¹²³⁴⁵⁶⁷⁸⁹]*)\s*(?:\.|$|(?=[(\[]))\s*(.*)", both) if line.head else None
        if named:
            signed = False
            close()
            held = {"pid": _pid(named[1]), "label": f"მუხლი {named[1]}", "title": named[2], "lines": [], "notes": [], "changes": [], "waiting": [], "points": [], "limited": ""}
            if not line.waits:
                continue
            held["title"] = _WAITS.sub("", held["title"]).strip(" ]")
        elif held is None:
            continue
        elif re.match(r"(?:კარი|თავი|წიგნი|ნაწილი|ქვეთავი)\b", both) and line.head:
            continue
        if _SIGNED.match(line.words):
            signed = True  # what follows is no part of the last article
        if signed and not named:
            continue
        if line.struck:
            held["limited"] = "the page strikes a part of it through"
        if line.waits:
            waits.append(line.waits)
            if days := _WAITS.search(" ".join(waits)):
                exact = _law.dates_in(days[1])
                held["waiting"].append(Waiting(on_day(exact[0]) if len(exact) == 1 else Start("0", NEVER), " ".join(waits)))
                waits.clear()
            if held["waiting"] and re.fullmatch(r"[\[\]().\s]*", line.words) or named:
                continue
        words = re.sub(r"(?<=წლის \d) (?=\d )", "", re.sub(r"წლის(?=\d)", "წლის ", line.words))  # a day that the page cuts in two: "2 8 დეკემბრის"
        if not words:
            continue
        if _WAITS.search(words):  # a wait without the colour
            exact = _law.dates_in(_WAITS.search(words)[1])
            held["waiting"].append(Waiting(on_day(exact[0]) if len(exact) == 1 else Start("0", NEVER), words))
        elif re.match(r"საქართველოს (?:საკონსტიტუციო სასამართლოს|\d{4} წლის)", words) and len(words) < 400:
            held["notes"].append(words)
            if "საკონსტიტუციო" in words[:30]:
                held["points"].append(f"the Constitutional Court decided on this article: {words}")
                continue
            named_acts = list(_BY.finditer(words))
            if not named_acts:
                held["points"].append(f"this note of the site names a change that the program cannot read: {words}")
            for by in named_acts:
                made = _law.dates_in(by[1])[0]
                after = [d for d in _figures(words[by.end() :]) if d >= made]
                published = after[0] if after else made
                held["changes"].append(Change(f"№{by[2]} of {_law._iso_date(made)}", made, Start(published, plus(published, months=LONGEST)), f"ge/{line.links[0]}" if line.links else ""))
        else:
            if re.search(r"\(\s*(?:\([^)]*\)\s*)?ძალადაკარგულ", words):
                held["limited"] = words
            held["lines"].append(words)
    close()
    return out


class Law:
    """A law with its versions. `days` are the days the site gives them, in the order of its own numbers."""

    def __init__(self, number: str) -> None:
        self.id, self.link = f"ge/{number}", f"{SITE}/ka/document/view/{number}"
        page, body, at, url = self._page(number)
        facts = self._facts(page)
        self.title = facts.get("title", "")
        self.published = (_figures(facts.get("გამოქვეყნების წყარო, თარიღი", "")) or [""])[-1]
        self.made = (_figures(facts.get("მიღების თარიღი", "")) or [""])[0]
        rows = [(int(o.get("value")), _figures(o.text or "")) for o in page.xpath("//select[@id='publication-switcher']/option") if (o.get("value") or "").isdecimal()]
        if not self.title or not self.made or not self.published or any(not d for _, d in rows):
            die(f"{url} is not a page this program can read; try again later", EXIT_UPSTREAM, tool=TOOL)
        rows.sort()
        self.numbers = [n for n, _ in rows] or [-1]
        self.days = [d[0] for _, d in rows] or [self.made]
        self.days[0] = min(self.days[0], self.published)
        self._facts_of_act = facts
        self._newest = (page, body, at, url)
        self._texts: dict[int, Text] = {}
        self._others: dict[str, tuple[Any, dict[str, str]]] = {}
        self.text(len(self.days) - 1)

    @staticmethod
    def _page(number: str, publication: int = -1) -> tuple[Any, bytes, str, str]:
        params = {"publication": str(publication)} if publication >= 0 else {}
        status, body, headers, url = cached_get(f"{SITE}/ka/document/view/{number}", params=params, timeout=120.0, ttl_s=_law.FRESH_S, min_interval_s=PACE_S, tool=TOOL)
        page = _law._html_doc(body, headers) if status == 200 else None
        if page is None or page.get_element_by_id("maindoc", None) is None:
            why = "the site refused the request, or has no document with this number: it gives one answer for both" if b"Access Denied" in body else f"HTTP {status}"
            die(f"{SITE} gave no text for {url} ({why}). Open it in a browser", EXIT_UPSTREAM, tool=TOOL)
        return page, body, headers[RETRIEVED_AT], url

    @staticmethod
    def _facts(page: Any) -> dict[str, str]:
        """The table over the text: the day of the act, its publication, its start and its end."""
        rows = page.xpath("//table[contains(@class,'table-info')]//tr[count(td)=2]")
        titles = page.xpath("//table[contains(@class,'table-info')]//th")
        return {"title": _tidy(titles[0].text_content()) if titles else "", **{_tidy(r[0].text_content()): _tidy(r[1].text_content()) for r in (row.xpath("td") for row in rows)}}

    def text(self, n: int) -> Text:
        if n not in self._texts:
            newest = n == len(self.days) - 1
            page, body, at, url = self._newest if newest else self._page(self.id[3:], self.numbers[n])
            chosen = page.xpath("//select[@id='publication-switcher']/option[@selected]/@value")
            if chosen and chosen[0] != str(self.numbers[n]):
                raise Unread(f"the site gave version {chosen[0]} when asked for {self.numbers[n]}")
            articles = _articles(page.get_element_by_id("maindoc"))
            if not articles:
                raise Unread(f"{url} has no articles (მუხლი) that this program can read. By-laws show their consolidated text only to those who pay")
            self._texts[n] = Text(articles, url, self.link, body, at)
        return self._texts[n]

    def begins(self) -> Start:
        if given := _figures(self._facts_of_act.get("ძალაში შესვლის თარიღი", "")):
            return on_day(given[0])
        for a in reversed(list(self.text(len(self.days) - 1).articles.values())):
            if "ამოქმედდეს" in " ".join(a.lines):
                found = _start_of_act("\n".join(a.lines), self.published)
                return found if found.sure < NEVER else Start(self.published, plus(self.published, months=LONGEST), "Read the closing article of the act for its start")
        return Start(self.published, plus(self.published, months=LONGEST), "The act does not say when it starts")

    def ends(self) -> Start | None:
        given = _figures(self._facts_of_act.get("ძალის დაკარგვის თარიღი", ""))
        return Start(given[0], plus(given[0], 1)) if given else None

    # -- the acts that changed it

    def _other(self, change: Change) -> tuple[Any, dict[str, str]]:
        if not change.act:
            raise Unread(f"the site gives no link to {change.name}")
        if change.act not in self._others:
            page = self._page(change.act[3:])[0]
            self._others[change.act] = (page.get_element_by_id("maindoc"), self._facts(page))
        return self._others[change.act]

    def settled(self, change: Change) -> Start:
        """Its page gives one day; when its closing article gives others too, nobody knows which one is for this article."""
        root, facts = self._other(change)
        published = (_figures(facts.get("გამოქვეყნების წყარო, თარიღი", "")) or [change.start.earliest])[-1]
        given = [on_day(d) for d in _figures(facts.get("ძალაში შესვლის თარიღი", ""))[:1]]
        closing = [r for r in self._rules(root) if "ამოქმედდეს" in " ".join(r.lines)]
        said = [_starts(" ".join(r.lines), published) for r in closing[-1:]]
        found = [*given, *(s for s in said if s.sure < NEVER)]
        if not found:
            return Start(published, change.start.sure, f"{change.name} does not say when it starts in words that this program can read: look at {SITE}/ka/document/view/{change.act[3:]}")
        whole = wide(found)
        return whole if whole.certain else Start(whole.earliest, whole.sure, f"{change.name} starts in steps: read its closing article at {SITE}/ka/document/view/{change.act[3:]}")

    @staticmethod
    def _rules(root: Any) -> list[Rule]:
        """The articles of a changing act that speak of its start or of older cases. Its other articles hold the new words."""
        parts: list[tuple[str, list[str]]] = []
        for line in _lines(root):
            if _SIGNED.match(line.words) and parts:
                break
            if named := re.match(r"მუხლი (\d+[⁰¹²³⁴⁵⁶⁷⁸⁹]*)\s*\.?\s*(.*)", line.words):
                parts.append((named[1], [named[2]] if named[2] else []))
            elif parts:
                parts[-1][1].append(line.words)
        said = re.compile(r"(?:კანონი|კოდექსი|მუხლ\w*|პუნქტ\w*)\b.{0,200}?(?:ამოქმედდეს|ვრცელდება|გავრცელდეს)|ამოქმედებამდე")
        return [Rule(_pid(n), f"მუხლი {n}", "", tuple(lines)) for n, lines in parts if lines and said.search(" ".join(lines)) and not re.search("[„“]", lines[0][:400]) or lines and re.match(r"(?:ეს|ამ) კანონი", lines[0])]

    def rules_of(self, change: Change) -> list[Rule]:
        return self._rules(self._other(change)[0])


# ---------------- a wording on a day ----------------


@dataclass(frozen=True)
class Wording:
    state: str
    mark: str
    article: Article | None = None
    unread: str = ""
    open: tuple[str, ...] = ()
    version: int = -1

    @property
    def lines(self) -> tuple[str, ...]:
        return self.article.lines if self.article and self.state == "in_force" else ()


def _unknown(why: str) -> Wording:
    return Wording("unknown", "CHECK: the source does not prove the words of this date", unread=why)


def _span(s: Start) -> str:
    return _law._iso_date(s.sure) if s.certain else f"between {_law._iso_date(s.earliest)} and {_law._iso_date(s.sure) if s.sure < '9999' else 'a day that is not known here'}"


class Reader:
    """The act on the days of a case. The start of a change is looked up only when a day depends on it."""

    def __init__(self, act: Law) -> None:
        self.act = act
        self._settled: dict[Change, Start] = {}

    def start(self, change: Change, day: str = "") -> Start:
        known = self._settled.get(change, change.start)
        if known.certain or change in self._settled or day and not known.earliest <= day < known.sure:
            return known
        try:
            self._settled[change] = self.act.settled(change)
        except Unread as why:
            self._settled[change] = Start(known.earliest, known.sure, str(why))
        return self._settled[change]

    def _of_act(self, day: str) -> Wording | None:
        act, begins = self.act, self.act.begins()
        if day < act.days[0]:
            return Wording("not_published", "NOT YET IN FORCE on this date: the act was not made yet")
        if day < begins.earliest:
            return Wording("not_yet_in_force", f"NOT YET IN FORCE on this date: the act started on {begins.earliest}" if begins.certain else "NOT YET IN FORCE on this date")
        if day < begins.sure:
            return _unknown(f"{act.id} started {_span(begins)}. {begins.told}".strip())
        if ends := act.ends():
            if day >= ends.sure:
                return Wording("not_in_force", f"NOT IN FORCE on this date: the act is repealed from {ends.sure}")
            if day >= ends.earliest:
                return _unknown(f"{act.id} was repealed {_span(ends)}. {ends.told}".strip())
        return None

    def on(self, pid: str, day: str) -> Wording:
        try:
            found = self._of_act(day) or self._on(pid, day)
            return self._apart(pid, day, found) if found.state == "in_force" else found
        except Unread as why:
            return _unknown(str(why))

    def _apart(self, pid: str, day: str, found: Wording) -> Wording:
        """The closing article can give one article, or a part of it, a start of its own, a pause or an end. The table of the page has one day for the whole act."""
        act = self.act
        held = act.text(max(n for n, d in enumerate(act.days) if d <= day)).articles
        said = [s for p, a in held.items() if p != pid and _CLOSING.search(whole := "\n".join(a.lines)) for s in _sentences(whole) if _TIMED.search(s)]
        starts, unclear = [], []
        for s in said:
            if not _names(s, pid):
                continue
            if _names(s.partition("გარდა")[2], pid):
                unclear.append(s)  # "this act, except article 44, starts on ...": another sentence has to give its day
                continue
            start = _starts(s, act.published)
            if not start.certain or start.sure > day or "მოქმედებს" in s or "ძალაშია" in s:
                return _unknown(f"the closing article of {act.id} gives this article, or a part of it, a time of its own, and it is not certain here that it was in force: {cut(s, 400)}")
            starts.append(start.sure)
        if unclear and not starts:
            return _unknown(f"the closing article of {act.id} leaves this article, or a part of it, out of the start of the act, and gives no day that this program can read: {cut(unclear[0], 400)}")
        chapters = [f"the closing article speaks of a chapter with a time of its own: see whether this article stands in it: {cut(s, 400)}" for s in said if re.search(r"\bთავ(?:ი|ის|ისა|ები|ების)\b", s)]
        mark = found.mark
        if starts and mark.startswith("in force since ") and max(starts) > mark.removeprefix("in force since "):
            mark = f"in force since {max(starts)}"
        return replace(found, mark=mark, open=(*found.open, *chapters))

    def _on(self, pid: str, day: str) -> Wording:
        act = self.act
        n = newest = max(n for n, d in enumerate(act.days) if d <= day)
        first = act.text(n).articles.get(pid)
        article = first
        for back in range(MAX_BACK + 1):
            if article is None:
                break
            late = set()
            for c in article.changes:
                start = self.start(c, day)
                if start.sure > day and self._marked(article, c):
                    continue  # the words that wait are not among these
                if start.earliest > day:
                    late.add(c.name)
                elif start.sure > day:
                    return _unknown(f"the change by {c.name} started {_span(start)}, and it is not certain here whether it had started. {start.told}".strip())
            if not late:
                break
            # This version holds words that were not the law yet: go back to one that does not name their act, or marks its words.
            while n >= 0 and article and any(c.name in late and not self._marked(article, c) for c in article.changes):
                n -= 1
                if n < 0 or newest - n > MAX_BACK:
                    raise Unread(f"the words before the change by {', '.join(sorted(late))} were not found in the {MAX_BACK} versions before it. Look at {act.link}")
                article = act.text(n).articles.get(pid)
            named = {c.name for c in article.changes} if article else set()
            if lost := [c.name for c in first.changes if c.name not in named | late and c.made <= day and self.start(c, day).earliest <= day]:
                return _unknown(f"no version has the words of this day: one change had started ({', '.join(lost)}), and an older one had not ({', '.join(sorted(late))})")
        if article is None:
            before = any(pid in act.text(k).articles for k in {0} if k < n)
            return Wording("not_in_force", "NOT IN FORCE on this date: the act has no such article any more", version=n) if before else Wording("not_yet_in_force", "NOT YET IN FORCE on this date: the act has no such article yet", version=n)
        if not article.lines and article.waiting and all(w.start.earliest > day for w in article.waiting):
            return Wording("not_yet_in_force", f"NOT YET IN FORCE on this date: the site says from {min(w.start.earliest for w in article.waiting)}", article, version=n)
        points = list(article.points)
        for w in article.waiting:
            if w.start.earliest > day:
                points.append(f"a change is waiting: {cut(w.said, 300)}")
                continue
            # It started without a version of its own. The next one shows the words, if nothing else changed them.
            after = next((a for k in range(n + 1, min(n + 1 + MAX_BACK, len(act.days))) if (a := act.text(k).articles.get(pid)) and not any(x.start == w.start for x in a.waiting)), None)
            if w.start.sure > day or not after or after.waiting or {c.name for c in after.changes} != {c.name for c in article.changes}:
                return _unknown(f"a change had started, or may have, and the version of that day does not have its words as the law: {cut(w.said, 300)}")
            article = after
            break
        since = self._since(article, day)
        told = [s.told for c in article.changes if (s := self._settled.get(c)) and s.told]
        points += dict.fromkeys(told)
        if article.gone:
            return Wording("not_in_force", f"NOT IN FORCE on this date: repealed from {since}", article, open=tuple(points), version=n)
        if article.limited:
            return Wording("in_force", f"CHECK: a court limited this article: {re.sub('[][;]', ' ', cut(article.limited, 200))}", article, open=(*points, f"a court limited this article: {article.limited}"), version=n)
        return Wording("in_force", f"in force since {since}", article, open=tuple(points), version=n)

    def _marked(self, article: Article, change: Change) -> bool:
        """Whether this version shows the words of a change as still to come."""
        start = self.start(change)
        return any(start.earliest <= w.start.earliest <= start.sure for w in article.waiting)

    def _since(self, article: Article, day: str) -> str:
        begun = self.act.begins().sure
        waited = [w.start.sure for w in article.waiting if w.start.sure <= day]
        for c in sorted(article.changes, key=lambda c: c.made, reverse=True):
            if self._settled.get(c, c.start).sure > begun and (start := self.start(c)).sure <= day:
                begun = max(begun, start.sure)
        return max([begun, *waited])


# ---------------- commands ----------------


def _opened(a: argparse.Namespace) -> tuple[Law, str]:
    named = recognise(a.id)
    if not named or named.source != "ge":
        die(f"{a.id!r} is not the number of a law of Georgia (the country): write it as ge/1155567, or its address on matsne.gov.ge. Find it with `fazan search --in ge WORDS`", EXIT_USAGE, tool=TOOL)
    said = " ".join((a.article or "").split())
    if named.provision and not said:
        die(f"{named.provision} in this address does not name an article: give it with --article", EXIT_USAGE, tool=TOOL)
    pid = re.fullmatch(r"(?:მუხლი|article|art\.?)?\s*(\d+(?:-\d+|[⁰¹²³⁴⁵⁶⁷⁸⁹]+)?)(?:-ე)?(?: მუხლი.*)?", said, re.I)
    if said and not pid:
        die(f"{said!r} is not an article: write 24, or 24-1 for მუხლი 24¹", EXIT_USAGE, tool=TOOL)
    try:
        return Law(named.id.removeprefix("ge/")), _pid(pid[1]) if pid else ""
    except Unread as why:
        die(f"{named.id}: {why}", EXIT_UPSTREAM, tool=TOOL)
        raise AssertionError from why


def find_laws(query: str) -> list[dict[str, str]]:
    """Laws with the words in their title: main laws first, those that only change others last, drafts never."""
    status, body, headers, url = cached_get(f"{SITE}/ka/document/search", params={"query": query, "query_target": "title", "type": "main", "limit": "100"}, timeout=120.0, ttl_s=_law.FRESH_S, min_interval_s=PACE_S, tool=TOOL)
    page = _law._html_doc(body, headers) if status == 200 else None
    if page is None or not page.xpath("//*[@name='query_target']"):
        die(f"{SITE} gave no list of laws for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    rows = []
    for row in page.xpath("//div[contains(@class,'document-search-result-item')]"):
        link = row.xpath(".//a[contains(@href,'/document/view/')]")
        kind = _tidy(row.xpath("string(.//small)"))
        if not link or "პროექტ" in kind:
            continue
        number = re.search(r"/view/(\d+)", link[0].get("href"))[1]
        rows.append({"id": f"ge/{number}", "title": f"{_tidy(link[0].text_content())} ({kind})", "citation_url": f"{SITE}/ka/document/view/{number}", **({"vigencia_agotada": "S"} if "panel-danger" in row.get("class") else {})})
    changes = re.compile("ცვლილებ|დამატებ|ძალადაკარგულად")
    return sorted({r["id"]: r for r in rows}.values(), key=lambda r: (bool(changes.search(r["title"])), "vigencia_agotada" in r, len(r["title"])))


def cmd_search(a: argparse.Namespace) -> None:
    query = " ".join(a.query.split())
    if not any(c.isalnum() for c in query):
        die("write one or more words of the title", EXIT_USAGE, tool=TOOL)
    rows = find_laws(query)
    if not rows:
        die(f"No act of Georgia has {query!r} in its title. The titles are in Georgian: შრომის კოდექსი, სამოქალაქო კოდექსი", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def _printed(pid: str, label: str, w: Wording) -> str:
    title = f": {w.article.title}" if w.article and w.article.title else ""
    notes = w.article.notes if w.article else ()
    return "\n".join([heading(f"{pid} — {label}{title}", [w.mark]), *(w.lines or ((UNREAD,) if w.unread else (NOTHING,))), *([""] if notes else []), *(NOTE + n for n in notes)])


def _past(day: str) -> None:
    if day > _law._today8():
        die(f"{_law._iso_date(day)} is still to come: nobody can say yet what the law will be", EXIT_USAGE, tool=TOOL)


def _label(act: Law, pid: str, found: Iterable[Wording]) -> str:
    """The name of the article. Ends the run when no version read has it."""
    for w in found:
        if w.article:
            return w.article.label
    for n in dict.fromkeys((len(act.days) - 1, 0)):
        try:
            if a := act.text(n).articles.get(pid):
                return a.label
        except Unread as why:
            die(str(why), EXIT_UPSTREAM, tool=TOOL)
    die(f"{act.id} has no article {pid} in its newest or oldest version, nor on these dates: look at {act.link}", EXIT_NOT_FOUND, tool=TOOL)
    raise AssertionError


def cmd_text(a: argparse.Namespace) -> None:
    day = _law._check_date8(a.as_of, "--as-of") or _law._today8()
    _past(day)
    act, pid = _opened(a)
    reader = Reader(act)
    held = max((n for n, d in enumerate(act.days) if d <= day), default=0)
    try:
        text = act.text(held)
    except Unread as why:
        die(str(why), EXIT_UPSTREAM, tool=TOOL)
    found = {p: reader.on(p, day) for p in ([pid] if pid else text.articles)}
    label = _label(act, pid, found.values()) if pid else ""
    unread = [w.unread for w in found.values() if w.unread]
    if unread and len(unread) == len(found):
        die(f"{act.id}: {unread[0]}", EXIT_UPSTREAM, tool=TOOL)
    gaps = list(dict.fromkeys([*(g for w in found.values() for g in w.open)]))
    if unread:
        gaps.append(f"{len(unread)} of the {len(found)} articles have no words here, because the source does not prove them for that day. Ask for one with --article to see why")
    states = {w.state for w in found.values()}
    state = "in_force" if "in_force" in states else next(iter(sorted(states - {"unknown"})), "unknown")
    for told in (*gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {act.id}: {told}", tool=TOOL)
    if used := [w.version for w in found.values() if w.version >= 0]:
        text = act.text(max(used))
    head = [f"# {act.title}{f', {label}' if label else ''}", "", f"- **Act:** `{act.id}`", f"- **Citation URL:** {act.link}", f"- **Text of:** {_law._iso_date(day)}", f"- **Source:** {_law.CREDITS["ge"]}", *(f"- **WARNING:** {g}" for g in gaps)]
    printed = [_printed(p, w.article.label if w.article else label or text.articles[p].label if p in text.articles or label else p, w) for p, w in found.items()]
    write_artifact(
        a.out,
        safe_filename(f"{act.id}{f'_{pid}' if pid else ''}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(printed)]) + "\n",
        kind="law",
        source_url=text.url,
        retrieved_at=text.retrieved,
        source_bytes=text.body,
        citation_url=act.link,
        version_or_as_of=day,
        extra={"id": act.id, "jurisdiction": "ge", "official": True, "article": label or None, "act_status": state, "gaps": gaps, "unmerged_changes": []},
    )


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    _past(max(days.values()))
    act, pid = _opened(a)
    if not pid:
        die(f"which article? For example `fazan compare {act.id} 24`", EXIT_USAGE, tool=TOOL)
    reader = Reader(act)
    first, last = min(days.values()), max(days.values())
    found = {day: reader.on(pid, day) for day in sorted(set(days.values()))}
    label = _label(act, pid, found.values())
    gaps: dict[str, bool] = {}
    by_words: dict[str, list[str]] = {}
    for day, w in found.items():
        by_words.setdefault(_printed(pid, label, w), []).append(day)
        gaps |= {g: False for g in w.open} | ({w.unread: True} if w.unread else {})
    body: list[str] = []
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name, d in days.items() if d == day), "", words, ""]
    # The acts that wrote the words from shortly before the first date to the last one.
    changes = {c.name: c for w in found.values() if w.article for c in w.article.changes if c.made > plus(first, months=-36)}
    recent = sorted(changes.values(), key=lambda c: c.made, reverse=True)
    rules: dict[str, list[str]] = {}
    texts: list[str] = []
    for c in recent[:MAX_ACTS]:
        try:
            passages = act.rules_of(c)
        except Unread as why:
            gaps[f"the rules of {c.name} on its start and on older cases could not be read: {why}"] = False
            continue
        if not passages:
            gaps[f"{c.name} changed this article, and no provision of it on its start or on older cases was found: read that act"] = False
            continue
        start = reader.start(c)
        mark = f"in force since {start.sure}" if start.sure <= last else "CHECK: its start is not certain here"
        rules[c.act or c.name.replace(" ", "-")] = [f"{heading(f'{r.pid} — {r.label}' + (f': {r.title}' if r.title else ''), [mark])}\n" + "\n".join(r.lines) for r in passages[:MAX_RULES]]
        texts += [line for r in passages[:MAX_RULES] for line in r.lines]
    if recent[MAX_ACTS:]:
        gaps[f"these acts changed this article too, and their rules on older cases were not read: {', '.join(c.name for c in recent[MAX_ACTS:])}"] = False
    try:
        held = act.text(max(n for n, d in enumerate(act.days) if d <= last) if act.days[0] <= last else 0).articles
        own = [p for p, art in held.items() if p != pid and OWN_RULES.search(art.title)][:MAX_RULES]
        if shown := [_printed(p, held[p].label, w) for p in own if (w := reader.on(p, last)).state == "in_force"]:
            rules[act.id] = shown
    except Unread as why:
        gaps[f"the rules of the act on its own start could not be read: {why}"] = True
    if (ends := act.ends()) and plus(first, months=-36) < ends.earliest <= last:
        gaps["the act was repealed: what governs older cases stands in the act that replaced it. Look for it"] = False
    used = max((w.version for w in found.values()), default=-1)
    text = act.text(used if used >= 0 else 0) if used >= 0 or not any(w.unread for w in found.values()) else None
    return applicable.Comparison(
        act=act.id,
        article=label,
        title=f"{act.title}, {label}",
        body=[*body, RULES, "", *(part for name, passages in rules.items() for part in (f"## {name}: {act.title if name == act.id else 'an act that changed this law'}", "", *(p + "\n" for p in passages)))],
        act_status={name: found[day].state for name, day in days.items()},
        differs=len({(w.state, w.article.words if w.article and w.lines else "") for w in found.values()}) > 1 or any(first < d <= last for line in texts for d in applicable.rule_dates(line)),
        changing_acts=[{"id": name, "rules": len(passages)} for name, passages in rules.items()],
        gaps=gaps,
        source_url=text.url if text else act.link,
        citation_url=act.link,
        recent=[c.act or c.name for c in recent],
        notes=[f"changes published more than {LONGEST // 12} years before a date were taken as started, unless the page marks them as waiting"] if any(c.start.sure <= day for day, w in found.items() if w.article for c in w.article.changes) else [],
        own={"official": True},
    )


def add_parser(top: Any) -> None:
    sub = top.add_parser("ge", help="Law of Georgia (the country) from the Legislative Herald, each article as it stood on a day, in Georgian").add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="Find a law by Georgian words of its title")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("text", help="An article, or a whole law, as it stood on a day. The site asks for ten seconds between two requests")
    p.add_argument("id", help="ge/1155567: the number in the address of the law with ge/ in front, or the address on matsne.gov.ge")
    p.add_argument("--article", help="24, or 24-1 for მუხლი 24¹")
    p.add_argument("--as-of", help="YYYYMMDD (default: today)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=cmd_text)
    p = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints the closing articles of the acts that changed the article", comparison)
    p.add_argument("id")
    p.add_argument("--article")
