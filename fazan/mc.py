"""Law of Monaco from Legimonaco, the site of the Prince's Government: `fazan law mc search|text|applicable`.

The site keeps versions of each act and of each article, with the day each began. It holds none that had ended before 2006, so an
older act has a first version whose words can be younger than the act. Under a heading stands which laws wrote an article. The site
shows a changing law with its own rules only: the changes themselves are worked into the act. The text is for information, and only the printed
Journal de Monaco counts.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
import json
import re
from typing import Any, Iterable

from lxml import html as lxml_html

from fazan import _law
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, cached_get, die
from fazan.act import recognise
from fazan.dated_text import IMAGE, Act, By, Place, Text, Unit, Version, add_parser as add_commands, unique

TOOL = "law"
SITE = "https://legimonaco.mc"
KEPT_SINCE = "20060101"  # no version that had ended before is on the site
MAX_PAGE = 30_000_000
_TYPES = ["tc", "legislation", "constitution", "regulation"]
_COUNT = {w: n for n, w in enumerate("un deux trois quatre cinq six sept huit neuf dix onze douze".split(), 1)} | {"une": 1, "dix-huit": 18, "vingt-quatre": 24, "trente": 30, "trente-six": 36}
_LATIN = "bis|ter|quater|quinquies|sexies|septies|octies|nonies|decies"
_FROM = re.compile(rf"à (?:compter|partir) du ({_law.DAY})", re.I)
_SPEAKS = re.compile(
    r"en vigueur|dispositions? transitoires?|à titre transitoire|application immédiate|\ben cours\b|(?:applicables?|s'appliquent?|s'appliqueront)[^.;]{0,120}\b(?:conclus?|conclues?|postérieur|antérieur|introduites?|nés?|nées?|ouvertes?|à compter|date)"
    r"|(?:demeure|reste)nt? (?:régi|soumis|applicable)", re.I,
)
_PART = re.compile(r"\barticles?\b|\bchapitre|\btitre\b|\balinéas?\b|exception|dérogation", re.I)
_OPEN_DAY = re.compile(r"date (?:fixée|déterminée|prévue) par|fixée par (?:une )?(?:ordonnance|arrêté)", re.I)


def _flat(words: str) -> str:
    return " ".join(words.split())


def _day8(day: str) -> str:
    return re.sub(r"\D", "", day)


def _get(path: str, *, least: str = "text/html") -> tuple[int, bytes, str, str]:
    """(status, body, address, when)."""
    status, body, headers, _ = cached_get(SITE + path, timeout=90.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, largest=MAX_PAGE, tool=TOOL)
    return status, body, SITE + path, headers.get(RETRIEVED_AT, "")


# ---------------- the words of a page ----------------


_BLOCKS = {"p", "li", "ul", "ol", "div", "table", "tr", "section", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "dl", "dt", "dd"}


def _skipped(e: Any) -> bool:
    kinds = set((e.get("class") or "").split())
    return e.tag in ("script", "style", "button", "aside", "nav") or bool(kinds & {"title_tools", "refNotes", "histoLink", "editoNote_ref", "editoNote_a", "histoNotes", "noIndex"}) or e.tag == "sup" and bool(e.xpath(".//a[starts-with(@href, '#')]"))


def _lines(node: Any) -> tuple[str, ...]:
    out: list[str] = []
    held: list[str] = []

    def flush() -> None:
        if words := _flat("".join(held)):
            out.append(words)
        held.clear()

    def walk(e: Any) -> None:
        held.append(e.text or "")
        for child in e:
            if isinstance(child.tag, str) and not _skipped(child):
                if child.tag == "tr":
                    flush()
                    if any(cells := [" ".join(_lines(c)) for c in child.xpath("./td | ./th")]):
                        out.append(" | ".join(cells))
                elif child.tag in ("img", "svg", "math", "object"):
                    held.append(f" {IMAGE} ")
                elif child.tag == "br":
                    flush()
                elif child.tag in _BLOCKS:
                    flush()
                    walk(child)
                    flush()
                else:
                    walk(child)
            held.append(child.tail or "")

    walk(node)
    flush()
    return tuple(out)


def history(aside: Any) -> tuple[list[By], str]:
    """(the acts that wrote a provision, the note itself). "Remplacé à compter du 5 octobre 2019 par la loi n° 1.474 du 2 juillet 2019"."""
    parts: list[Any] = [""]  # the words between the acts, and the acts

    def walk(e: Any) -> None:
        for child in e:
            if isinstance(child.tag, str) and child.tag == "u" and child.get("data-nature"):
                parts.extend([child, ""])
            elif isinstance(child.tag, str) and not _skipped(child):
                parts[-1] += child.text or ""
                walk(child)
            parts[-1] += child.tail or ""

    parts[0] += aside.text or ""
    walk(aside)
    out = []
    for n in range(1, len(parts), 2):
        u = parts[n]
        # What stands on this side of the next semicolon belongs to this act.
        near = f"{parts[n - 1].rpartition(';')[2]} {parts[n + 1].partition(';')[0]}"
        nature, number, day = (u.get(f"data-{k}") or "" for k in ("nature", "number", "date"))
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", day) or not re.fullmatch(r"[\w.-]+", number or "-"):
            continue
        starts = _law.dates_in(" ".join(_FROM.findall(near)))
        path = f"{nature}/{day[:4]}/{day[5:]}-{number}"
        out.append(By(f"mc/{path}", _flat(u.text_content()), max([_day8(day), *starts]), f"{SITE}/tnc/{path}"))
    told = _flat("".join(p if isinstance(p, str) else p.text_content() for p in parts))
    return out, told


def _key(number: str) -> str:
    """"1er", "4 bis" and "L. 110-1" as they are compared."""
    return re.sub(r"[\s.]", "", re.sub(r"^(?:premier|1\s*er)$", "1", number.strip(), flags=re.I)).lower()


def units_of(root: Any) -> tuple[Unit, ...]:
    content = root.xpath("//div[@id='content']")
    if not content:
        return ()
    told = {li.get("id"): _flat(" ".join(li.xpath(".//div[contains(@class, 'editoNotes_itco')]")[0].itertext())) for li in root.xpath("//li[contains(@class, 'editoNotes_it')][@id]") if li.xpath(".//div[contains(@class, 'editoNotes_itco')]")}
    out: list[Unit] = []

    def of(node: Any) -> list[Any]:
        """The parts of a section: "section_co" holds what stands under its heading."""
        return [c for co in node.xpath("./div[contains(@class, 'section_co')]") for c in co]

    def walk(node: Any, path: tuple[str, ...], above: tuple[By, ...]) -> None:
        loose: list[str] = []
        for child in node if node is content[0] else of(node):
            if not isinstance(child.tag, str):
                continue
            kinds = (child.get("class") or "").split()
            if child.tag == "section" and "art" in kinds:
                heading = child.xpath("./*[contains(@class, 'section_ti')]//span[contains(@class, 'title_text')]")
                number = _flat("".join(heading[0].xpath("./span[contains(@class, 'number')]//text()"))) if heading else ""
                title = _flat("".join(heading[0].xpath("./span[contains(@class, 'title ') or @class='title']//text()"))) if heading else ""
                label = f"Article {number}" if number else _flat(child.get("data-title") or "Article")
                by: list[By] = []
                notes: list[str] = []
                open_: list[str] = []
                for aside in child.xpath("./div[contains(@class, 'section_co')]/aside[contains(@class, 'histo')]"):
                    named, words = history(aside)
                    by += named
                    notes.append(words)
                    for more in aside.xpath(".//div[contains(@class, 'histoNotes_itco')]"):
                        notes.append(said := _flat(more.text_content()))
                        if re.search(r"applicab|appliqu|en vigueur", said, re.I):
                            open_.append(f"the editors note on {label}: {said[:400]!r}. Look for this rule in the act itself")
                notes += [told[ref] for ref in dict.fromkeys(re.findall(r"#(editoNote\w+)", " ".join(child.xpath(".//a/@href")))) if ref in told]
                lines = tuple(line for part in of(child) if isinstance(part.tag, str) and not _skipped(part) for line in _lines(part))
                gone = not lines and any(re.search(r"\b(?:abrogé|supprimé|annulé)", n, re.I) for n in notes[:1])
                where = " / ".join(path)
                speaks = bool(re.search(r"transitoire|entrée en vigueur", f"{where} {title}", re.I) or _SPEAKS.search(" ".join(lines)))
                out.append(Unit(re.sub(r"[^\w.-]+", "-", f"art-{number or label}"), label, title, lines, _key(number), tuple(n for n in notes if n), tuple(dict.fromkeys([*by, *above])), gone, "", speaks, child.get("data-code") or "", tuple(open_)))
            elif child.tag == "section" and ("legContainer" in kinds or child.xpath("./div[contains(@class, 'section_co')]")):
                name = _flat("".join(child.xpath("./*[contains(@class, 'section_ti')]//span[contains(@class, 'title_text')]//text()")))
                walk(child, (*path, name), above)
            elif not _skipped(child) and child.tag != "header":
                loose += _lines(child)
        if loose:
            where = path[-1] if path else "Texte"
            out.append(Unit(f"text-{re.sub(r'[^\w.]+', '-', where)[:60].strip('-')}", where, "", tuple(loose), speaks=bool(_SPEAKS.search(" ".join(loose)))))

    walk(content[0], (), ())
    return unique(out)


def _root(body: bytes) -> Any:
    return lxml_html.document_fromstring(body or b"<html/>", parser=lxml_html.HTMLParser(encoding="utf-8", huge_tree=True))


def _read(path: str, version: str) -> Text:
    status, body, url, when = _get(f"{path}@{version}" if version else path)
    root = _root(body)
    if status != 200 or not root.xpath("//div[@id='content']//h1"):
        die(f"Legimonaco gave no text for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    units = units_of(root)
    busy = re.search(r"(?:le présent texte est )?en cours de consolidation[^<]{0,120}", body.decode("utf-8", "replace"), re.I)
    doubts = [f"Legimonaco says that it has not finished the text of this version: {_flat(busy[0])!r}"] if busy else []
    if not units:
        doubts.append(f"Legimonaco has no words of this version that a program can read: open {url}")
    return Text(units, url, when, body, tuple(doubts))


# ---------------- an act ----------------


def _after(start: str, count: str, unit: str) -> str:
    """A day on which "N months after" this day is certainly over. A number not known here counts as five years."""
    n = int(count) if count.isdigit() else _COUNT.get(count.lower(), 0)
    first = date.fromisoformat(_law._iso_date(start))
    days = {"jour": 1, "semaine": 7, "mois": 31, "an": 366}[re.sub(r"(?:née)?s?$", "", unit.lower()) if unit.lower() != "mois" else "mois"] * n if n else 5 * 366
    return (first + timedelta(days=days + 2)).strftime("%Y%m%d")


def staged(units: Iterable[Unit], start: str) -> tuple[str, str]:
    """(day, article) when a new act says that some of its provisions start later than the others: the site gives it one first day only."""
    late = ("", "")
    for u in units:
        for sentence in re.split(r"(?<=[.;:])\s+", " ".join(u.lines)):
            if not re.search(r"en vigueur|prennent effet|prendront effet|(?:sont|seront) applicables?", sentence, re.I) or not _PART.search(sentence):
                continue
            days = [d for d in _law.dates_in(sentence) if d > start]
            days += [_after(start, n, unit) for n, unit in re.findall(r"([\w-]+) (jours?|semaines?|mois|ans?|années?) (?:à compter|à partir|après|suivant|qui suit)", sentence, re.I)]
            if _OPEN_DAY.search(sentence):
                days.append(_after(start, "", "an"))
            late = max(late, (max(days, default=""), u.label))
    return late if late[0] else ("", "")


def _current() -> dict[str, bool]:
    """What the text of today can lack: the site is brought up to date after each Journal de Monaco, and says up to which."""
    status, body, _, _ = _get("/info.txt")
    try:
        last = _day8(json.loads(body)["jo"]["joDate"]) if status == 200 else ""
        old = (date.fromisoformat(_law._iso_date(_law._today8())) - date.fromisoformat(_law._iso_date(last))).days
    except (ValueError, KeyError, TypeError):
        return {"Legimonaco does not say up to which Journal de Monaco it is up to date": True}
    told = f"Legimonaco is up to date with the Journal de Monaco of {_law._iso_date(last)}: a change published after that day is not in the text"
    return {} if old <= 9 else {told: old > 21}  # the Journal comes each Friday, and the editors pause a week at Christmas and in August


def _path(asked: str) -> tuple[str, str]:
    """(the number, the path on the site)."""
    named = recognise(asked)
    if not named or named.source != "mc":
        die(f"{asked!r} is not an act of Monaco: write mc/code/code-civil, mc/loi/1963/03-16-729 or its address on legimonaco.mc. Find it with `fazan search --in mc WORDS`", EXIT_USAGE, tool=TOOL)
    rest = named.id.partition("/")[2]
    return named.id, f"/{rest}" if rest == "constitution" or rest.startswith("code/") else f"/tnc/{rest}"


def _versions(path: str) -> dict[str, list[str]] | None:
    """The days of the versions of an act or of an article, in the form of the site: 2019.10.05. None when it has no such thing."""
    status, body, url, _ = _get(f"{path}?versions")
    if status == 404:
        return None
    try:
        held = json.loads(body) if status == 200 else {}
        if held["currentVersion"] is None and not held.get("previousVersions") and not held.get("nextVersions"):
            return None  # so the site answers for an act that it does not have
        days = [*held.get("previousVersions", []), *filter(None, [held["currentVersion"]]), *held.get("nextVersions", [])]
        if held["prefixPath"] + held["suffixPath"] != path or not all(re.fullmatch(r"\d{4}\.\d\d\.\d\d", d) for d in days):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        die(f"Legimonaco gave no list of versions for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    today = _law._today8()
    return {"begun": sorted({d for d in days if _day8(d) <= today}), "coming": sorted({d for d in days if _day8(d) > today})}


def open_act(asked: str) -> Act:
    number, path = _path(asked)
    held = _versions(path)
    if held is None:
        die(f"Legimonaco has no {number}. Find it with `fazan search --in mc WORDS`", EXIT_NOT_FOUND, tool=TOOL)
    newest = held["begun"][-1] if held["begun"] else held["coming"][0]
    status, body, url, _ = _get(f"{path}@{newest}")
    root = _root(body)
    title = _flat(" ".join(root.xpath("//div[@id='content']//h1//text()")))
    if status != 200 or not title:
        die(f"Legimonaco gave no act for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    versions = [Version(_day8(d), f"{SITE}{path}@{d}", lambda d=d: _read(path, d)) for d in held["begun"]]
    act = Act(number, title, SITE + path, versions, missing=_current())
    if root.xpath("//meta[@itemprop='legislationAbrogated'][@content='yes']") and versions:
        act.over = versions.pop().begins  # the last version of a repealed act says only that
        if said := next((words for aside in root.xpath("//div[@id='content']/header/following-sibling::aside[contains(@class, 'histo')] | //header//aside[contains(@class, 'histo')]") if (words := history(aside)[1])), ""):
            act.limits = (f"Legimonaco says of the whole act: {said!r}. Look there for what holds for older cases",)
    made = re.search(r"/(\d{4})/(\d\d)-(\d\d)-", path)
    act.made = "".join(made.groups()) if made else ""
    first = act.versions[0].begins if act.versions else _day8(held["coming"][0]) if held["coming"] else ""
    if act.made >= KEPT_SINCE and first:
        act.began = first
        if act.versions:
            act.staged = staged(act.versions[0].text.units, first)
    return act


def refine(act: Act, version: Version, units: list[Unit]) -> list[Unit]:
    """The first day of the words of each article: the site keeps versions of single articles too."""
    out = []
    for u in units:
        held = _versions(f"{act.link.removeprefix(SITE)}/{u.code}") if u.code and len(units) < 4 else None
        after = _next(act, version)
        days = [_day8(d) for d in held["begun"] if _day8(d) < after] if held else []
        since = max(days, default="")
        if since > version.begins:  # the list of the act lacks a day that the list of the article has
            u = replace(u, doubt=f"Legimonaco has other words of {u.label} from {_law._iso_date(since)}, and no text of the act from that day: open {act.link}/{u.code}@{since[:4]}.{since[4:6]}.{since[6:]}")
        if held:
            u = replace(u, open=(*u.open, *(f"Legimonaco already has other words of {u.label} that start on {d.replace('.', '-')}" for d in held["coming"])))
        # The first version of an old act says nothing on when its words began.
        out.append(replace(u, since=since if since and (since > act.versions[0].begins or act.began == since) and since <= version.begins else ""))
    return out


def _next(act: Act, version: Version) -> str:
    return next((v.begins for v in act.versions if v.begins > version.begins), "99999999")


def find(units: Iterable[Unit], article: str) -> list[Unit]:
    said = re.sub(r"^\s*(?:articles?|art\.?)\s*", "", article.strip(), flags=re.I)
    said = re.sub(r"[ ,]*(?:\(|\b(?:al(?:inéa|\.)|§)).*$", "", said, flags=re.I)
    units = list(units)
    return [u for u in units if u.key and u.key == _key(said)] or [u for u in units if not u.key and u.label.lower() == article.strip().lower()]


def rules(by: By) -> list[Unit] | None:
    """The articles of a changing act on its start and on older cases. The site leaves out the articles that only change others."""
    status, body, _, _ = _get(by.page.removeprefix(SITE))
    if status != 200:
        return None
    return [u for u in units_of(_root(body)) if u.speaks and not u.gone]


def search(query: str) -> list[dict[str, str]]:
    today = ".".join((_law._today8()[:4], _law._today8()[4:6], _law._today8()[6:]))
    words = re.sub(r"[^\w\s.'’-]", " ", query)
    asked = {
        "query": {"bool": {
            "must": [{"bool": {"should": [{"simple_query_string": {"fields": ["title"], "query": words, "default_operator": "and"}}, {"term": {"number": words.strip()}}], "minimum_should_match": 1}}],
            # One version of each act: the one in force today.
            "filter": [{"term": {"scgroup": "res"}}, {"terms": {"type": _TYPES}}, {"range": {"startDate": {"lte": today}}}],
            "must_not": [{"range": {"endDate": {"lte": today}}}, {"terms": {"trashed": ["true"]}}],
        }},
        "_source": ["path", "title", "type", "legislationAbrogated"],
        "size": 60,
    }
    status, body, _, url = cached_get(f"{SITE}/~~search/depot/_search", json_body=asked, timeout=60.0, ttl_s=_law.FRESH_S, min_interval_s=1.5, tool=TOOL)
    try:
        hits = [h["_source"] for h in json.loads(body)["hits"]["hits"]] if status == 200 else None
        rows = {h["path"].partition("@")[0]: h for h in hits}
    except (ValueError, KeyError, TypeError):
        die(f"Legimonaco gave no list for {url} (HTTP {status}); try again later", EXIT_UPSTREAM, tool=TOOL)
    changing = re.compile(r"\b(?:modifiant|portant modification|modifie)\b", re.I)
    order = sorted(rows.items(), key=lambda r: (r[1].get("legislationAbrogated") == "yes", _TYPES.index(r[1]["type"]), bool(changing.search(r[1]["title"])), len(r[1]["title"])))
    return [
        {"id": "mc" + path.removeprefix("/tnc"), "title": _flat(re.sub(r"<[^>]+>", "", h["title"])), "citation_url": SITE + path, **({"vigencia_agotada": "S"} if h.get("legislationAbrogated") == "yes" else {})}
        for path, h in order
    ]


def add_parser(top: Any) -> None:
    add_commands(top, Place("mc", "Codes, laws and ordinances of Monaco from Legimonaco, each as it stood on a day, from about 2006", open_act, find, search, rules, refine))
