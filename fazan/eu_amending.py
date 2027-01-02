"""What an act of the EU that amends others does to one article of one of them, and from which day: read from its English text, for
`fazan watch`. It looks for the sentences that give the order, "in Article 30, paragraph 5 is replaced by the following:", and keeps them
apart from the new words that stand in quotation marks behind them. What it cannot place is said, never left out."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable

from fazan import _law, eu_articles
from fazan.quotes import flat

_VERB = r"(?:amended|replaced|inserted|added|deleted|substituted|supplemented|repealed|renumbered|corrected)\b"
_ORDER = re.compile(rf"\b(?:is|are|shall be)\s+(?:hereby\s+|also\s+)?{_VERB}", re.I)
# An order that stands where new words were expected: a closing mark was missing before it.
_SURE_ORDER = re.compile(rf"(?:in |articles? \d|paragraphs? \d|points? \(|the (?:following|first|second|third|fourth|last|title|introductory|heading) )[^‘“«\"]{{0,200}}\b(?:is|are|shall be)\s+(?:hereby\s+)?{_VERB}[^‘“«\"]{{0,40}}[:;.]?$", re.I)
_ACT_NUMBER = r"(?<![\d/])\d{1,4}/\d{1,4}(?!\d|/\d)"
_TARGET = re.compile(rf"(?:\b(?:Regulations?|Directives?|Decisions?)\b.*{_ACT_NUMBER}.*\b(?:is|are|shall be)\s+(?:hereby\s+)?{_VERB}|^Amendments? (?:to|of)\b|^Repeal of\b)", re.I)
_ARTICLES = re.compile(r"\bArticles?\s+((?:\d+[a-z]{0,3}(?:\s?\([^)]{1,8}\))*(?:\s*(?:,|and|to|or|,\s*and)\s*(?=\d))?)+)", re.I)
_WHOLE = re.compile(r"\bthroughout\b|\bin the (?:whole|entire) (?:text|act|regulation|directive|decision)|\ball (?:references|occurrences)\b|\bevery reference\b", re.I)
_HOLDS = re.compile(r"\b(Chapter|Title|Section|Part)\s+([IVXLC]+[a-z]?|\d+[a-z]?)\b", re.I)
_CLOSERS = {"‘": "’", "“": "”", "«": "»", "„": "“", '"': '"'}
_NUMBERED = re.compile(r"(?:\(\d+[a-z]?\)|\d+\.|\([a-z]{1,4}\))$")


@dataclass(frozen=True)
class Change:
    """One order of an amending act on the article asked for."""

    order: str  # "in Article 30, paragraph 5 is replaced by the following:"
    words: tuple[str, ...]  # the new words, line by line, without the marks around them
    paragraphs: frozenset[str]  # of the article, as far as the order names them
    replaces: bool  # the new words take the place of a whole paragraph, or of the whole article
    sure: bool = True  # False: the order is on a chapter, or on the whole act, and may concern the article
    day: str = ""  # YYYYMMDD, when the heading above the order sets one: "Amendments to Directive 2006/112/EC with effect from 1 July 2028"


@dataclass(frozen=True)
class Start:
    """When the changes of an act apply from. day "" : its own articles set several days, or none that can be told."""

    day: str  # YYYYMMDD
    named: tuple[str, ...]  # every day that the act or the catalogue names for its start
    article: str = ""  # the article of the act that says so


def _forms(celex: str) -> re.Pattern[str]:
    year, number = re.match(r"\d(\d{4})[A-Z]{1,2}0*(\d+)", celex).groups()
    return re.compile(rf"(?<![\d/])(?:{year}/0*{number}|{number}/{year}|{year[2:]}/{number}|{number}/{year[2:]})(?!\d|/\d)")


def _closes(text: str, closer: str, terms: int = 0) -> tuple[bool, int]:
    """(whether the new words end with this line, how many terms in marks are still open). "means a ‘trader’;" closes only its term, and "keeper’s" and
    "Member States’ duties" nothing."""
    opener = next(a for a, b in _CLOSERS.items() if b == closer)
    end = re.compile(rf"[\s;.,’”»\"'{closer}]*$")
    if opener == closer:
        return bool(re.search(rf"{closer}[\s;.,]*$", text)) and text.count(closer) % 2 == 1, 0
    for i, sign in enumerate(text):
        if sign == opener:
            terms += 1
        elif sign == closer and not re.match(r"\w.\w", text[i - 1 : i + 2] if i else " "):
            if terms:
                terms -= 1
            elif end.match(text, i):
                return True, 0
    return False, terms


def _outside(lines: list[str]) -> list[bool]:
    """Whether each line stands outside the new words, which are set in quotation marks. An order found inside them, or the next article of the act itself,
    counts as outside: then a mark was not closed."""
    out, closer, terms = [], "", 0
    own = {a for a, _ in (eu_articles._own_lines(lines, eu_articles._act_end(lines)) or {}).values()}
    for i, line in enumerate(lines):
        text = line.strip()
        if closer and (i in own or _SURE_ORDER.match(text)):
            closer = ""
        out.append(not closer and not text.startswith(tuple(_CLOSERS)))
        if not closer:
            begins = text if text.startswith(tuple(_CLOSERS)) else text.partition("following:")[2].strip()
            if begins.startswith(tuple(_CLOSERS)):
                closer, text, terms = _CLOSERS[begins[0]], begins[1:], 0
        if closer:
            closed, terms = _closes(text, closer, terms)
            closer = "" if closed else closer
    return out


def _numbers(words: str) -> set[str]:
    """The articles named: "Articles 5, 6a and 102 to 110"."""
    found: set[str] = set()
    for named in _ARTICLES.finditer(words):
        listed = re.sub(r"\s?\([^)]*\)", "", named[1])
        found |= {n.lower() for n in re.findall(r"\d+[a-z]{0,3}", listed, re.I)}
        for first, last in re.findall(r"(\d+)[a-z]{0,3}\s+to\s+(\d+)", listed, re.I):
            found |= set(map(str, range(int(first), min(int(last), int(first) + 500) + 1)))
    return found


def _paragraphs(words: str) -> set[str]:
    found = set(re.findall(r"\bArticle \d+[a-z]{0,3}\s?\((\d+[a-z]{0,2})\)", words))
    for listed in re.findall(r"\bparagraphs?\s+((?:\(?\d+[a-z]{0,2}\)?(?:\s*(?:,|and|to|or)\s*(?=\(?\d))?)+)", words, re.I):
        found |= set(re.findall(r"\d+[a-z]{0,2}", listed))
        for first, last in re.findall(r"(\d+)[a-z]?\)?\s+to\s+\(?(\d+)", listed):
            found |= set(map(str, range(int(first), min(int(last), int(first) + 100) + 1)))
    return found


def _region(lines: list[str], outside: list[bool], celex: str) -> list[bool] | None:
    """Which lines speak of changes to this act, of all those that the amending act changes. None: no line says that it is changed."""
    ours = _forms(celex)
    own = {a for a, _ in (eu_articles._own_lines(lines, eu_articles._act_end(lines)) or {}).values()}
    targets = {i: bool(ours.search(line)) for i, line in enumerate(lines) if outside[i] and _TARGET.search(line.strip()) and (ours.search(line) or re.search(_ACT_NUMBER, line))}
    if not any(targets.values()):
        return None
    alone = all(targets.values())
    out, here = [], False
    for i in range(len(lines)):
        if i in targets:
            here = targets[i]
        elif i in own or outside[i] and re.match(r"ANNEX\b", lines[i].strip()):
            here = alone and i not in own
        out.append(here)
    return out


def _body(text: str) -> list[str]:
    """The lines after the recitals, which also name the articles that are changed."""
    lines = text.splitlines()
    own = eu_articles._own_lines(lines, eu_articles._act_end(lines))
    first = min((a for a, _ in own.values()), default=0) if own else next((i for i, line in enumerate(lines) if re.search(r"\b(?:HAS|HAVE) (?:ADOPTED|DECIDED)\b", line)), 0)
    return lines[first:]


def _new_words(lines: list[str], outside: list[bool], at: int) -> tuple[str, ...]:
    found: list[str] = []
    behind = lines[at].partition("following:")[2].strip()
    if behind:
        found.append(behind)
    for i in range(at + 1, len(lines)):
        if outside[i]:
            if found or _ORDER.search(lines[i]) or _NUMBERED.match(lines[i].strip()):
                break
            continue
        found.append(lines[i].strip())
    if found:
        found[0] = found[0].lstrip("‘“«„\"")
        last = r"[’”»\"][\s;.,']*$" if re.search(r"[‘“«„]", found[-1]) else r"[’”»\"][\s;.,’”»\"']*$"  # "... or a ‘trader’.’;"
        found[-1] = re.sub(last, "", found[-1])
    return tuple(line for line in _without_notes(found) if line)


def _without_notes(lines: list[str]) -> list[str]:
    """New words without the footnotes printed behind them: the second time that a mark such as (*1) stands there, its note begins."""
    seen: set[str] = set()
    for i, line in enumerate(lines):
        if re.fullmatch(r"\*\d+", line):
            if line in seen:
                cut = lines[: i - 1]
                return [*cut[:-1], re.sub(r"[’”»\"][\s;.,’”»\"']*$", "", cut[-1])] if cut else []
            seen.add(line)
    return lines


def changes(text: str, celex: str, article: str, places: Iterable[str] = ()) -> list[Change] | None:
    """The orders of an amending act on this article of the act `celex`. None: nothing in it says that it changes that act, so which of its articles it
    changes is not known. places: the chapters and titles of the act in which the article stands, such as "chapter iii"."""
    lines = _body(text)
    outside = _outside(lines)
    region = _region(lines, outside, celex)
    if region is None:
        return None
    article, held = article.lower(), {p.lower() for p in places}
    found: list[Change] = []
    now: set[str] = set()  # the articles, and below their paragraphs, that the orders are on until another is named
    within: set[str] = set()
    day = ""
    for i, line in enumerate(lines):
        if outside[i] and (eu_articles._heading(line) or _TARGET.search(line.strip()) and _law.dates_in(line)):
            day = next((d for near in lines[i : i + 2] if re.search(r"\bwith effect from\b|\bas (?:of|from)\b", near) for d in _law.dates_in(near)), "")
        if not region[i]:
            now, within = set(), set()
            continue
        if not outside[i]:
            continue
        order = _ORDER.search(line)
        if not order:
            continue
        said = line[: order.end()]
        if _TARGET.search(line.strip()) and _forms(celex).search(said) and not _ARTICLES.search(_forms(celex).split(said)[0]):
            said = _forms(celex).split(said, 1)[1]  # "In Regulation (EU) 2016/679, Article 5 is replaced", or ", the following article is inserted"
            if re.fullmatch(r"(?:/E[CU]C?)?,? (?:is|are|shall be) (?:hereby )?amended", said, re.I):  # "Directive 2011/83/EU is amended as follows:"
                now, within = set(), set()
                if _WHOLE.search(line):
                    found.append(Change(line.strip(), _new_words(lines, outside, i), frozenset(), False, False, day))
                continue
        words = _new_words(lines, outside, i)
        if re.search(r"\bfollowing (?:new )?(?:Articles?|Chapters?|Titles?|Sections?|Parts?)\b", said, re.I):  # "after Article 5, the following Article is inserted" leaves 5 as it is
            said = re.sub(r"\b(?:after|before|following)\s+Articles?\s+\d+[a-z]{0,3}\b", "", said, flags=re.I)
        if re.search(r"\bfollowing (?:new )?(?:Articles?|Chapters?|Titles?|Sections?|Parts?)\b", said, re.I):  # "the following Article is inserted: ‘Article 4a"
            named = _numbers(said) | {m[1].lower() for w in words if (m := re.match(r"[‘“«„\"]?Article\s+(\d+[a-z]{0,3})\b", w, re.I))}
            now, within = named, set()
        elif named := _numbers(said):
            now, within = named, _paragraphs(said)
        elif holds := {f"{kind} {number}".lower() for kind, number in _HOLDS.findall(said)}:
            now, within = set(), set()
            mine = all({h for h in holds if h.startswith(kind)} & held for kind in {h.split()[0] for h in holds})  # "in Title XI, Chapter 6": both
            if mine and not re.search(r"\bheading\b", said, re.I) or _WHOLE.search(line):
                found.append(Change(line.strip(), words, frozenset(), False, False, day))
            continue
        elif re.search(r"\b(?:Annex|recital)", said, re.I):
            now, within = set(), set()
        elif _WHOLE.search(line):
            found.append(Change(line.strip(), words, frozenset(), False, False, day))
            continue
        elif own := _paragraphs(said):
            within = own
        elif re.search(r"\bfollowing (?:new )?paragraphs?\b", said, re.I):
            within = {m[1] for w in words if (m := re.match(r"[‘“«„\"]?(\d+[a-z]{0,2})\.", w))}
        if article in now:
            one = re.search(r"(?:\bparagraph \d+[a-z]{0,2}|\bArticle \d+[a-z]{0,3}(?:\s?\(\d+[a-z]{0,2}\))?)\s+(?:is|shall be)\s+(?:hereby\s+)?replaced", line, re.I)
            found.append(Change(line.strip(), words, frozenset(within), bool(one and words), True, day))
    # "Article 2 is amended as follows:" says nothing beside the orders below it.
    exact = [c for c in found if not re.search(r"amended as follows:?$", c.order, re.I)]
    return list(dict.fromkeys(exact or found))


_APPLIES = re.compile(r"\bshall (?:also |only )?(?:apply|be applicable)\b|\bapply (?:those|these|the|them)\b|\bapplicable (?:from|as of|as from)\b|\bwith effect from\b", re.I)
_ADOPTS = re.compile(r"\bMember States shall\b[^.]{0,200}\b(?:adopt|bring into force)\b", re.I)
_PARTS = re.compile(r"\bhowever\b|\bexcept|\bby way of derogation\b|\bwithout prejudice\b|\bArticles? \d|\bpoints? \(|\bAnnex|\bparagraphs? \d|\bChapters? [IVX\d]", re.I)
_ENTERS = re.compile(r"\benter(?:s)? into force\b", re.I)


def _sentences(words: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.;:])\s+(?:and |or )?(?=[A-Z(‘“▼])", " ".join(words.split())) if s]


def start(text: str, entries: Iterable[str], celex: str = "") -> Start:
    """From which day the changes of an act apply, by its own articles and the days of its entry into force in the catalogue (YYYYMMDD). One day only when
    nothing sets another for a part of it. celex: the act that it changes; what it says on the start of changes to others is left out."""
    ours = _forms(celex) if celex else None
    known = sorted({d for d in entries if d})
    applies, adopts, where = [], [], ""
    for number, article in eu_articles.own_articles(text).items():
        opening = " ".join(article.split())[:400]
        title = (article.splitlines() + ["", ""])[1]
        if eu_articles._AMENDS.search(opening) or re.match(r"Amendments? (?:to|of)\b|Review\b|Report", title, re.I):
            continue
        said = [s for s in _sentences(article) if (_law.dates_in(s) or _DELAY.search(s) or _PARTS.search(s) and _APPLIES.search(s)) and not re.search(r"\bthe Commission shall\b|\bshall (?:submit|report|review|evaluate)\b", s, re.I)]
        others = [s for s in said if (ours and re.search(rf"\b(?:Regulations?|Directives?|Decisions?)\b[^;]{{0,40}}?{_ACT_NUMBER}", s) and not ours.search(s) and not re.search(r"\bThis (?:Regulation|Directive|Decision) shall", s))]
        said = [s for s in said if s not in others]
        known = [d for d in known if d not in {x for s in others for x in _law.dates_in(s)}] or known
        mine = [s for s in said if _APPLIES.search(s)]
        enters = [s for s in said if _ENTERS.search(s) and s not in mine and _law.dates_in(s)]
        if mine or enters or any(_ADOPTS.search(s) for s in said):
            where = number
        applies += mine
        adopts += [s for s in said if _ADOPTS.search(s) and s not in mine]
        known = sorted({*known, *(d for s in enters for d in _law.dates_in(s))}) if not known else known
    named = tuple(sorted({*known, *(d for s in [*applies, *adopts] for d in _law.dates_in(s))}))
    days = {d for s in applies for d in _law.dates_in(s)}
    if applies:
        whole = len(applies) == 1 and len(days) == 1 and not _PARTS.search(re.sub(r"\(EU\) ?\S+|paragraph 1\b", "", applies[0]))
        return Start(next(iter(days)) if whole else "", named, where)
    due = {d for s in adopts for d in _law.dates_in(s)}
    if due:
        return Start(next(iter(due)) if len(due) == 1 else "", named, where)
    return Start(known[0] if len(known) == 1 else "", named, where)


_DAY_IN_ENGLISH = re.compile(r"\b\d{1,2} (?:January|February|March|April|May|June|July|August|September|October|November|December) 20\d\d\b")
_DELAY = re.compile(r"\bappl(?:y|icable)\b[^.;]{0,120}\b(?:days|weeks?|months?|years?) (?:after|from|following)\b", re.I)


def names_later(text: str, today: str) -> bool:
    """Whether an act in force can still have parts that apply later: it names a day after today, or a delay that can still run."""
    return bool(_DELAY.search(text)) or any(d > today for day in set(_DAY_IN_ENGLISH.findall(text)) for d in _law.dates_in(day))


def later_parts(text: str, today: str) -> list[tuple[str, str]]:
    """(the words that say what they cover, the day) of every part of an act in force that applies only after today, by its own article on its start."""
    out = []
    for number, article in eu_articles.articles(text).items():
        title = (article.splitlines() + ["", ""])[1]
        if len(title) > 120 or not re.search(r"entry into force|^application|date of application|applicability", title, re.I):
            continue
        opening = ""
        for s in _sentences(flat(article)):
            days = _law.dates_in(s)
            if s.endswith(":") and not days:
                opening = s
                continue
            item = bool(re.match(r"\(\w{1,4}\)|[-–—]", s))
            opening = opening if item else ""
            if not (_APPLIES.search(s) or opening and _APPLIES.search(opening) or _ENTERS.search(s)):
                continue
            out += [(f"{opening} {s}".strip(), d) for d in days if d > today]
    return out
