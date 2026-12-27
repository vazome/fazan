"""Norwegian law from Lovdata's free files (NLOD 2.0): `fazan law no search|text|applicable`.

Lovdata gives all acts in force in one archive and all central regulations in another, each with its changes worked in. Under a
provision stands which acts changed it, mostly with the day each change started ("ikr. 1 jan 2006"), and which changes are still to
come ("Endres ved lov ..."). So today's words are proven back to the last change. Earlier wordings are a paid service of Lovdata.
The pages of lovdata.no are closed to programs and are not read.
"""
from __future__ import annotations

import argparse
import bz2
from dataclasses import dataclass
from datetime import datetime, timezone
import io
import json
import re
import tarfile
from typing import Any, Iterator

from lxml import html as lxml_html

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die
from fazan.act import recognise
from fazan.one_text import Change, Law, Provision, absent, add_parser as add_commands, ranked
from fazan.passages import heading

TOOL = "law"
API = "https://api.lovdata.no/v1/publicData/"
SITE = "https://lovdata.no/"
FILES = {"lov": "gjeldende-lover.tar.bz2", "forskrift": "gjeldende-sentrale-forskrifter.tar.bz2"}
_PAGES = {"lov": "NL", "forskrift": "SF"}
MAX_ARCHIVE = 80_000_000  # the larger one had 22 MB in December 2026
MAX_MEMBER = 30_000_000  # the longest regulation had 7 MB
MAX_RULES = 6
LIMITS = (
    "Lovdata's free files have no earlier wordings, and the notes under a provision do not tell of a temporary change that has ended. "
    "Say in the answer that such a change was not looked for",
)
_MONTHS = {m: n for n, names in enumerate(("jan januar", "feb februar", "mars", "apr april", "mai", "juni jun", "juli jul", "aug august", "sep sept september", "okt oktober", "nov november", "des desember"), 1) for m in names.split()}
_DAY = rf"(\d{{1,2}})\.? ?({'|'.join(sorted(_MONTHS, key=len, reverse=True))})\.? ?(\d{{4}})"
_ACT = re.compile(rf"(?<![\w.]){_DAY}(?: nr\.? ?(\d+))?")
_STARTS = re.compile(rf"(?:\bikr\.?|\bikrafttr\w+|\bi kraft|\bgjeld\w*|\biverks\w*)(?: (?:fra|frå|den|straks|og med))* {_DAY}", re.I)
_DONE = re.compile(r"\b(?:endr(?:et|a|ast)|tilføy[dt]|tilføydd|føyd til|lagt til|opphev(?:et|a|d)|oppheva|sett? inn|satt inn|flytt\w*|gjeninnført|avløst|rett(?:et|a)|amended|inserted|added|deleted|repealed)\b", re.I)
_TO_COME = re.compile(r"\b(?:endres|endrast|tilføyes|tilføyast|føyes til|føyast til|oppheves|opphevast|(?:blir|vert) (?:endr\w+|opphev\w+|tilføy\w+|føyd til|føyd))\b", re.I)
_ADDED_LATER = re.compile(r"(?:\w+ ){0,3}?(?:tilføyes|tilføyast|føyes til|føyast til|(?:blir|vert) (?:tilføy\w+|føyd))\b", re.I)
_ONLY_HEADING = re.compile(r"^\W*(?:kapittel|kapitel|avsnitts?|del)?-?overskrift\w*", re.I)
_WHOLE_PART = re.compile(r"\b(?:kapit(?:tel|let|telet|let)|avsnitt(?:et)?|delen)\b", re.I)
_GONE = re.compile(r"\(?\s*(?:opphev(?:et|a)|oppheva)\b", re.I)
_RULES = re.compile(r"overgang|ikraft|iverksetjing|i kraft", re.I)
_BLOCKS = {"article", "ol", "ul", "li", "table", "tbody", "thead", "tr", "div", "p", "section", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "dl", "dt", "dd"}
_NOT_WORDS = {"changesToParent", "footnotes", "legalArticleHeader", "footnotereference"}


def _day8(d: str, m: str, y: str) -> str:
    return f"{y}{_MONTHS[m.lower()]:02d}{int(d):02d}"


def _flat(words: str) -> str:
    return " ".join(words.split())


# ---------------- the archives ----------------


@dataclass(frozen=True)
class Archive:
    body: bytes
    url: str
    retrieved: str
    current: str  # the day of the file


def _archive(kind: str) -> Archive:
    status, body, _, _ = cached_get(f"{API}list", timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, tool=TOOL)
    try:
        days = {row["filename"]: str(row["lastModified"])[:10].replace("-", "") for row in json.loads(body)} if status == 200 else {}
    except (ValueError, KeyError, TypeError):
        days = {}
    if not re.fullmatch(r"\d{8}", days.get(FILES[kind], "")):
        die(f"Lovdata's list of free files does not name {FILES[kind]} with its day (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    url = f"{API}get/{FILES[kind]}"
    status, body, headers, _ = cached_get(url, timeout=180.0, ttl_s=_law.FRESH_S, min_interval_s=1.0, largest=MAX_ARCHIVE, tool=TOOL)
    if status != 200 or not body.startswith(b"BZh"):
        die(f"Lovdata gave no archive for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    return Archive(body, url, headers[RETRIEVED_AT], days[FILES[kind]])


def _members(archive: Archive) -> Iterator[tuple[str, str, Any]]:
    """(name, day of the file, a function that gives its bytes) of each act. Read in memory, never unpacked to the disk."""
    try:
        with tarfile.open(fileobj=bz2.open(io.BytesIO(archive.body)), mode="r|") as held:
            for m in held:
                if m.isfile() and m.name.endswith(".xml"):
                    if m.size > MAX_MEMBER:
                        die(f"{m.name} in Lovdata's archive has {m.size} bytes, more than is read here", EXIT_UPSTREAM, tool=TOOL)
                    file = held.extractfile(m)
                    yield m.name.rpartition("/")[2], datetime.fromtimestamp(m.mtime, timezone.utc).strftime("%Y%m%d"), lambda n=-1: file.read(n)
    except (tarfile.TarError, OSError, EOFError, ValueError) as exc:
        die(f"Lovdata's archive {archive.url} cannot be read: {exc}; try again later", EXIT_UPSTREAM, tool=TOOL)


def _open(kind: str, number: str) -> tuple[Archive, str, Any]:
    """(the archive, the day of the act's file, its root)."""
    archive = _archive(kind)
    day, _, n = f"{number}-0".replace("-", "", 2).partition("-")
    wanted = re.compile(rf"\w+-{day}-0*{int(n.split('-')[0])}\.xml")
    for name, made, content in _members(archive):
        if wanted.fullmatch(name):
            root = lxml_html.document_fromstring(content() or b"<html/>", parser=lxml_html.HTMLParser(encoding="utf-8", huge_tree=True))
            if _field(root, "refid") != f"{kind}/{number}" or not root.xpath("//main"):
                die(f"{name} in Lovdata's archive is not {kind}/{number}; try again later", EXIT_UPSTREAM, tool=TOOL)
            return archive, made, root
    others = " A local regulation is not in these files either." if kind == "forskrift" else ""
    die(f"{kind}/{number} is not among the {'acts' if kind == 'lov' else 'central regulations'} in force that Lovdata gives. It can have been repealed, or only change other acts: look at {_link(kind, number)}.{others}", EXIT_NOT_FOUND, tool=TOOL)


def _link(kind: str, number: str) -> str:
    return f"{SITE}dokument/{_PAGES[kind]}/{kind}/{number}"


def _field(root: Any, name: str) -> str:
    return _flat(" ".join(root.xpath(f"//header//dd[@class='{name}']//text()")))


# ---------------- the words ----------------


def _skipped(e: Any) -> bool:
    return not isinstance(e.tag, str) or bool(_NOT_WORDS & set((e.get("class") or "").split()))


def lines_of(node: Any, stop: str = "") -> list[str]:
    """The text line by line, each point of a list with its number. stop: a class of parts that are left out, as they are read apart."""
    out: list[str] = []
    held: list[str] = []

    def flush() -> None:
        if words := _flat("".join(held)):
            out.append(words)
        held.clear()

    def walk(e: Any) -> None:
        held.append(e.text or "")
        for child in e:
            tag = child.tag if isinstance(child.tag, str) else ""
            if _skipped(child) or stop and stop in (child.get("class") or "").split():
                pass
            elif tag == "tr":
                flush()
                cells = [_flat(" ".join(lines_of(cell))) for cell in child if isinstance(cell.tag, str)]
                if any(cells):
                    out.append(" | ".join(cells))
            elif tag == "li":
                flush()
                held.append(f"{child.get('data-name') or '–'} ")
                walk(child)
                flush()
            elif tag in ("img", "svg", "math"):
                flush()
                out.append("[IMAGE: see the page]")
            elif tag == "br":
                flush()
            elif tag in _BLOCKS:
                if not (held and re.fullmatch(r"\s*\S{1,8} ", "".join(held)) and e.tag in ("li", "article")):  # the number of a point stays with its words
                    flush()
                walk(child)
                flush()
            else:
                walk(child)
            held.append(child.tail or "")

    walk(node)
    flush()
    return out


# ---------------- the notes on changes ----------------


def changes(text: str) -> tuple[list[Change], list[Change]]:
    """(changes the text holds, changes still to come) of a note such as "Endret ved lover 21 des 2005 nr. 121 (ikr. 1 jan 2006), 24 apr 2015
    nr. 20 (ikr. 1 juli 2015). Endres ved lov 18 des 2026 nr. 90 (i kraft fra den tid Kongen bestemmer)."."""
    done: list[Change] = []
    coming: list[Change] = []
    into, depth, at = done, 0, 0
    verb = ""
    while at < len(text):
        if text[at] in "()":
            depth += 1 if text[at] == "(" else -1
            at += 1
            continue
        if depth <= 0:
            if (m := _TO_COME.match(text, at)) or (m := _DONE.match(text, at)):
                into, verb = (coming if _TO_COME.fullmatch(m[0]) else done), m[0]
                at = m.end()
                continue
            if m := _ACT.match(text, at):
                before = text[max(0, at - 40) : at]
                at = m.end()
                if re.search(r"(?:som|endring) (?:endret|endra) (?:ved|med)(?: lov(?:er)?| forskrift(?:er)?)? $|kunngjort(?: ved)?(?: res\.)? $", before):
                    continue  # an act that changed the act named before it, or the day it was made known
                inside = _brackets(text, at)
                days = [_day8(*d) for d in _STARTS.findall(inside)]
                made = _day8(m[1], m[2], m[3])
                name = f"act of {_law._iso_date(made)}{f' no. {m[4]}' if m[4] else ''} ({verb.lower() or 'change'})"
                into.append(Change(name, made, "" if re.search(r"bestemm|fastset", inside) and not days else max(days, default="")))
                continue
        at += 1
    if not done and not coming and (_DONE.search(text) or _TO_COME.search(text)):
        days = [_day8(*d) for d in _STARTS.findall(text)]
        alone = len(days) == len(_DONE.findall(text)) and not _TO_COME.search(text)  # "Endret ved protokoll nr. 14 til EMK (lov ..., ikr. 1 juni 2010)"
        # A change told in a way not known here counts as one of today: nothing earlier is proven.
        done.append(Change(f"a change that this note tells: {text[:120]!r}", max(days), max(days)) if days and alone else Change(f"a change that this note tells: {text[:120]!r}", _law._today8()))
    return done, coming


def _brackets(text: str, at: int) -> str:
    """The brackets that follow, with those inside them."""
    if not (m := re.compile(r"\s*\(").match(text, at)):
        return ""
    depth = 1
    for end in range(m.end(), len(text)):
        depth += (text[end] == "(") - (text[end] == ")")
        if not depth:
            return text[m.end() : end]
    return text[m.end() :]


def _told(node: Any) -> list[str]:
    return [_flat(n.text_content()) for n in node.xpath("./article[contains(concat(' ', @class, ' '), ' changesToParent ')]")]


def _above(node: Any) -> list[str]:
    """The notes of the chapters it stands in, without those on the heading of a chapter."""
    out = []
    for part in node.iterancestors("section", "main"):
        out += [n for n in _told(part) if not (_ONLY_HEADING.match(n) and not _WHOLE_PART.search(_ONLY_HEADING.sub("", n)))]
    return out


# ---------------- an act ----------------


def _begins(root: Any, number: str) -> tuple[str, str, list[Change]]:
    """(the one day on which the act started, why it is not in force, the act as a change when its start is not one certain day)."""
    told = _field(root, "dateInForce")
    days = sorted({d.replace("-", "") for d in re.findall(r"\d{4}-\d\d-\d\d", told)})
    if len(days) == 1 and re.fullmatch(r"[\d-]{10}", told):
        return days[0], "", []
    if not days and re.search(r"ikk(?:j)?e i kraft|bestem|fastset", told, re.I):
        return "", f"Lovdata says {told!r}", []
    made = number[:10].replace("-", "")
    return "", "", [Change("the act itself" + (f" (Lovdata gives as its start: {told})" if told else ""), made, days[-1] if days and not re.search(r"bestem|fastset", told, re.I) else "", firm=True)]


def _provision(node: Any, begins: str, never: str, itself: list[Change], extra: list[Change], more: tuple[str, ...]) -> Provision:
    value = _flat("".join(node.xpath("./*[contains(@class, 'legalArticleHeader')]//*[@class='legalArticleValue']//text()")[:3]))
    title = _flat("".join(node.xpath("./*[contains(@class, 'legalArticleHeader')]//*[@class='legalArticleTitle']//text()")))
    pid = re.sub(r"\s", "", node.get("data-name") or value or node.get("id") or "text")
    own = _told(node)
    done, coming = list(itself), []
    for told in (*_above(node), *own):
        a, b = changes(told)
        done, coming = done + a, coming + b
    lines = tuple(lines_of(node))
    foot = tuple(_flat(n.text_content()) for n in node.xpath("./footer//article[@class='footnote']"))
    gone = bool(_GONE.match(title) or not title and lines and _GONE.match(lines[0]) and len(lines) == 1)
    label = value or pid
    if not never and not gone and own and _ADDED_LATER.match(own[0]) and not changes(own[0])[0]:
        never = f"Lovdata says that it is still to be added: {own[0][:200]!r}"
    return Provision(pid, label, title.strip("()") if gone else title, () if gone else lines, (*own, *(n for n in _above(node)), *(f"footnote {n}" for n in foot), *more), tuple([*done, *extra]), tuple(coming), begins, "", never, gone)


def _loose(part: Any, begins: str, never: str, itself: list[Change], extra: list[Change], last: str) -> Provision | None:
    """Words of a chapter that stand under no section, as in many treaties and tables. No note dates them, so they hold from the last change of the act."""
    lines = [x for child in part if not _skipped(child) and child.tag not in ("section", "h1", "h2", "h3", "h4", "h5", "h6") and "legalArticle" not in (child.get("class") or "").split() for x in lines_of(child, "legalArticle")]
    if not lines:
        return None
    done, coming = list(itself), []
    for told in [*_told(part), *_above(part)]:
        a, b = changes(told)
        done, coming = done + a, coming + b
    name = next((_flat(h.text_content()) for h in part if h.tag in ("h1", "h2", "h3", "h4", "h5", "h6")), "")
    changed = [Change("the last change of the act", last, last)] if last else []
    return Provision(part.get("data-name") or part.get("id") or "text", name or "text without a section", "", tuple(lines), tuple(_told(part)), tuple([*done, *changed, *extra]), tuple(coming), begins, "", never)


def _wanted(root: Any, article: str) -> list[Any]:
    said = re.sub(r"\s|\([^)]*\)$", "", re.sub(r"\([\w ]+\)\s*$", "", article)).lower()
    said = re.sub(r"^(?:§+|paragraf|par\.)", "", said)
    treaty = re.fullmatch(r"(?:([a-zæøå0-9/]+)/)?(?:art(?:ikkel|icle|ikel|\.)?|a)\.?(\d+\w*)", said)
    nodes = root.xpath("//article[contains(concat(' ', @class, ' '), ' legalArticle ')]")
    name = lambda n: re.sub(r"\s", "", n.get("data-name") or "").lower()  # noqa: E731
    if found := [n for n in nodes if name(n) == f"§{said}"] if not treaty else []:
        return found
    number = treaty[2] if treaty else said
    part = f"{treaty[1]}/" if treaty and treaty[1] else ""
    found = [n for n in nodes if name(n) == f"{part}a{number}" or not part and name(n).endswith(f"/a{number}")]
    kinds = sorted({name(n) for n in found})
    if len(kinds) > 1:
        die(f"this act holds more than one text with an article {number}: ask with {', '.join(kinds)}", EXIT_USAGE, tool=TOOL)
    return found


def read(asked: str, article: str | None) -> Law:
    found = recognise(asked)
    if not found or found.source != "no":
        die(f"{asked!r} is not a Norwegian act: write no/lov/2005-06-17-62, no/forskrift/2011-12-06-1355 or its address on lovdata.no. Find it with `fazan search --in no WORDS`", EXIT_USAGE, tool=TOOL)
    _, kind, number = found.id.split("/")
    article = article or found.provision.strip("/")
    archive, shown, root = _open(kind, number)
    title = _field(root, "titleShort").split(" – ")[0]
    title = _field(root, "title") + (f" ({title})" if title and title.lower() not in _field(root, "title").lower() else "")
    link = _link(kind, number)
    begins, never, itself = _begins(root, number)
    last = "".join(re.findall(r"\d", _field(root, "lastChangeInForce")[:10]))
    last = last if len(last) == 8 else ""
    # The head of the file names the last act that changed it. When no note does, nobody can tell which provision it changed.
    named = [a.get("href") or "" for a in root.xpath("//header//dd[@class='lastChangedBy']//a")]
    held = {a.get("href") for a in root.xpath("//main//a")}
    extra = [Change(f"{h}, which the file names as its last change and no note under a provision does", last or "".join(re.findall(r"\d", h)[:8]), last) for h in named if h not in held and len(re.findall(r"\d", h)) >= 8]
    about = _field(root, "miscInformation")
    more = (f"On the act: {about}",) if about else ()
    if article:
        nodes = _wanted(root, article)
        if not nodes:
            absent(found.id, article, link)
        provisions = [_provision(n, begins, never, itself, extra, more) for n in nodes]
        link += f"/{provisions[0].pid}" if provisions[0].pid.startswith("§") else ""
    else:
        provisions = []
        for node in root.xpath("//main | //main//section | //main//article[contains(concat(' ', @class, ' '), ' legalArticle ')]"):
            if "legalArticle" in (node.get("class") or "").split():
                provisions.append(_provision(node, begins, never, itself, extra, ()))
            elif loose := _loose(node, begins, never, itself, extra, last):
                provisions.append(loose)
        if not provisions:
            die(f"Lovdata's file of {found.id} has no text that can be read here: look at {link}", EXIT_UPSTREAM, tool=TOOL)
    rules = _rules(root, found.id, begins, never, itself, extra, {p.pid for p in provisions}) if article else ()
    return Law(found.id, title, link, archive.url, archive.retrieved, archive.body, shown, max(archive.current, shown), tuple(provisions), one=bool(article), limits=LIMITS, rules=rules)


def _rules(root: Any, act: str, begins: str, never: str, itself: list[Change], extra: list[Change], asked: set[str]) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    """The provisions of the act on its start and on older cases, by their titles, those on older cases first."""
    out = []
    for node in root.xpath("//article[contains(concat(' ', @class, ' '), ' legalArticle ')]"):
        title = _flat("".join(node.xpath("./*[contains(@class, 'legalArticleHeader')]//*[@class='legalArticleTitle']//text()")))
        if _RULES.search(title) and not _GONE.match(title):
            p = _provision(node, begins, never, itself, extra, ())
            if p.lines and p.pid not in asked and p.pid.startswith("§"):
                out.append((not re.search("overgang", title, re.I), (act, heading(f"{p.pid} — {p.label}: {p.title}", []), p.lines)))
    return tuple(rule for _, rule in sorted(out, key=lambda o: o[0])[:MAX_RULES])


def find_laws(query: str) -> list[dict[str, str]]:
    """Acts by the words of their title, then central regulations. A short name, as arbeidsmiljøloven, counts too."""
    out = []
    for kind in FILES:
        rows = []
        for _, _, content in _members(_archive(kind)):
            head = content(200_000).partition(b'class="table-of-contents"')[0].decode("utf-8", "replace")
            field = lambda name: _flat(re.sub(r"<[^>]+>", " ", (re.search(rf'<dd class="{name}">(.*?)</dd>', head, re.S) or ["", ""])[1]))  # noqa: E731
            if (number := field("refid")).startswith(f"{kind}/"):
                short = field("titleShort")
                rows.append({"id": f"no/{number}", "title": field("title") + (f" ({short})" if short and short.lower() not in field("title").lower() else ""), "citation_url": _link(*number.split("/", 1))})
        out += ranked(rows, query)
    return out


def add_parser(top: argparse._SubParsersAction) -> None:
    add_commands(top, "no", "Norwegian acts and central regulations from Lovdata's free files: today's text, with the days on which it changed", read, find_laws)

