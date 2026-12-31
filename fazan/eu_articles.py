"""The articles of an EU act in English, Spanish or French, found by their headings, and which of them say from when or to
which cases it applies. CELLAR gives these texts without any mark for an article."""
from __future__ import annotations

import re
from typing import Iterable, NamedTuple

from fazan._law import DAY, LATIN, LIMIT, ORDINAL
from fazan.passages import FOOTNOTES

LANGS = ("ENG", "SPA", "FRA")  # the headings, dates and corrigenda of other languages are not recognised

_RULE_TITLE = re.compile(r"transition|transposition|trasposici|transposición|entry into force|repeal|^application$|applicability|transitori|entrada en vigor|derogaci|^aplicación$|entrée en vigueur|abrogation", re.I)
# Many rules on older cases stand in an article without a title, such as "Projects ... initiated before 16 May 2017 shall
# be subject to the obligations ... prior to its amendment by this Directive."
_RULE_WORDS = re.compile(
    r"shall enter into force|shall apply from|apply (?:those|these|the) (?:measures|provisions|laws)[^.]{0,60} from|bring into force the laws"
    r"|\b(?:first|for a (?:transitional |maximum )?period of|during the)\b[^.]{0,40}\b(?:years?|months?)\b[^.]{0,60}\b(?:application|entry into force|transposition)\b"
    r"|entrará en vigor|será aplicable a partir|pondrán en vigor las disposiciones|entre en vigueur|applicable à partir|mettent en vigueur les dispositions"
    rf"|\bshall (?:only |not |continue to )*apply\b[^.]{{0,300}}\b(?:before|prior to|until|after|as of|from)\b[^.]{{0,20}}(?:{DAY}|entry into force|date of application)"
    r"|prior to (?:its|their|the) (?:amendment|repeal|replacement)|before (?:its|their) (?:amendment|repeal)"
    r"|antes de su (?:modificación|derogación)|avant (?:sa|leur) (?:modification|abrogation)"
    r"|\b(?:initiated|commenced|started|starting|beginning|submitted|filed|lodged|made|brought|notified|received|introduced|registered|issued|granted|adopted|concluded|placed on the market|pending|in progress|ongoing)\b[^.]{0,120}"
    rf"\b(?:before|prior to|until|after|as of|from)\b[^.]{{0,40}}(?:{DAY}|entry into force|date of (?:application|applicability|entry))"
    r"|\b(?:iniciad|incoad|presentad|registrad|expedid|concedid|adoptad|celebrad|comercializad|introducid|pendiente|en curso)\w*[^.]{0,120}"
    rf"\b(?:antes del?|con anterioridad al?|hasta|a partir del?|después del?)\b[^.]{{0,40}}(?:{DAY}|entrada en vigor|fecha de (?:aplicación|entrada))"
    r"|\b(?:engagé|introduit|présenté|enregistré|délivré|octroyé|adopté|conclu|mis sur le marché|en cours)\w*[^.]{0,120}"
    rf"\b(?:avant|jusqu|après|à compter|à partir)\b[^.]{{0,40}}(?:{DAY}|entrée en vigueur|date d['’](?:application|entrée))",
    re.I,
)
_AMENDS = re.compile(
    r"\b(?:is|are|shall be)\s+(?:hereby\s+)?(?:amended|replaced|inserted|added|deleted)\b"
    r"|\bqueda\w*\s+(?:modificad|redactad|sustituid|suprimid)|\bse\s+(?:modifica|sustituye|inserta|añade|suprime)n?\b"
    r"|\b(?:est|sont)\s+(?:modifié|remplacé|inséré|ajouté|supprimé)",
    re.I,
)
_ADDRESSED = re.compile(r"\baddressed to\b|\bdestinatari[oa]s\b|\bdestinataires?\b", re.I)


_FIRST = r"premier|unique|único"  # the words that can stand for the number of a first or only article
# What follows the number of an inserted article; the Spanish Directive 2001/83 counts "quater, quinto, sexto".
INSERTED = f"(?:{ORDINAL}|quinto|sexto|s[eé]ptimo|octavo|nono|d[eé]cimo)"
_HEADING = re.compile(rf"(?:Article|Artículo) (\d+|{_FIRST})( {INSERTED}|(?<=\d) [a-z]|[a-z]{{0,2}}|[A-Z])")
# What stands beside the number of an article in a correlation table: that of another act, or a dash. A sentence ends with a stop.
_IN_TABLE = re.compile(r"(?:Article|Artículo) \d(?!.*[.:;]$)|(?:Annexe?|Anexo)(?: [IVXLC\d]+)?$|[—–-]$", re.I)
_SIGNED = re.compile(r"(?:Done at|Hecho en|Fait à)\b.*\d{4}\.?$")
# How the words of an article begin, unlike those of a sentence that goes on after a reference to one.
_BEGINS = re.compile(r"[^\W\d_a-zà-öø-ÿ]|1\.|[(▼►]")


def _heading(line: str) -> tuple[int, str] | None:
    """(number, what follows it in an inserted article) of a line that is only the heading of an article."""
    found = _HEADING.fullmatch(line.strip())
    if not found:
        return None
    letter = found[2].strip().lower()  # "Article 519 e" is 519e, and "Article 82B" is 82b
    return int(found[1]) if found[1].isdigit() else 1, letter if len(letter) == 1 else found[2]


def _in_table(lines: list[str], i: int) -> bool:
    return any(_IN_TABLE.match(lines[j].strip()) for j in (i - 1, i + 1) if j >= 0)


def article_name(text: str) -> str:
    name = " ".join(re.sub(r"^\s*(?:Article|Artículo|Art\.?)\s+", "", text, flags=re.I).lower().split())
    return "1" if re.fullmatch(_FIRST, name, re.I) else name


def article_lines(text: str) -> dict[str, tuple[int, int]]:
    """Article number -> (first line, line after its last). Cross-references such as "Article 5" alone on a line are skipped: numbers must rise by one."""
    lines = text.splitlines()
    starts: list[tuple[int, str]] = []
    last, end = 0, len(lines)

    def missing(number: int, i: int) -> bool:
        """Whether a hole up to this heading is marked with a line of dashes, and no article of it stands further on."""
        annex = next((j for j in range(i, len(lines)) if re.match(r"(?:ANNEXE?|ANEXO)\b", lines[j])), len(lines))
        further = (found[0] for line in lines[i + 1 : annex] if (found := _heading(line)))
        return any(re.fullmatch("—{3,}", line.strip()) for line in lines[starts[-1][0] if starts else 0 : i]) and not any(last < n < number for n in further)

    for i, line in enumerate(lines[:-1]):
        if found := _heading(line):
            number, inserted = found
            below = i + 1
            while below < min(i + 3, len(lines)) and re.fullmatch(INSERTED, f"{inserted} {lines[below].strip()}".strip()):
                inserted += f" {lines[below].strip()}"  # set in italics, so each word lands on its own line
                below += 1
            # An inserted article such as 5a or 5 bis may follow 5. A deleted article can leave a hole; a reference
            # after such a hole is told apart by the title or the first words that follow a real heading.
            after = lines[below].strip() if below < len(lines) else ""
            jump = end == len(lines) and last + 1 < number and _BEGINS.match(after) and not _IN_TABLE.match(after)
            if jump and number > last + 6:
                jump = missing(number, i)
            follows = number == last + 1 and (end == len(lines) or not _in_table(lines, i))  # after an annex, a table can count on
            another = inserted and number == last and (end == len(lines) or not _in_table(lines, i)) and f"{number}{inserted}" not in {n for _, n in starts}
            if follows or another or jump:
                starts.append((i, f"{number}{inserted}"))
                last, end = number, len(lines)
        elif starts and _SIGNED.match(line.strip()):
            end = min(end, i)  # signed: what follows, such as rules printed in an annex, has articles of its own
            break
        elif starts and end == len(lines) and re.match(r"(?:(?:ANNEX|ANEXO|ANNEXE|Done at|Hecho en|Fait à)\b|" + FOOTNOTES + ")", line.strip()):
            end = i
    ends = [_before_heading(lines, a, b) for (a, _), b in zip(starts, [i for i, _ in starts[1:]])] + [end]
    return {num: (i, end) for (i, num), end in zip(starts, ends)}


def _before_heading(lines: list[str], start: int, end: int) -> int:
    """Where an article ends when the heading of a chapter stands between it and the next one."""
    for i in range(max(start + 2, end - 6), end):
        if re.fullmatch(r"(?:CHAPTER|TITLE|SECTION|PART|CAP[IÍ]TULO|T[IÍ]TULO|SECCI[OÓ]N|PARTE|CHAPITRE|TITRE|PARTIE)\s+(?:[IVXLC\d]+[a-z]?|PRELIMINAR)\b.*", lines[i].strip(), re.I):
            if not any(re.search(r"[.;:]['’”»]?$", line.strip()) for line in lines[i:end]):
                return i
    return end


def articles(text: str) -> dict[str, str]:
    lines = text.splitlines()
    return {num: "\n".join(lines[a:b]) for num, (a, b) in article_lines(text).items()}


def own_articles(text: str) -> dict[str, str]:
    """The articles of an act that amends others."""
    own, lines = _own_lines(text), text.splitlines()
    return articles(text) if own is None else {number: "\n".join(lines[a:b]) for number, (a, b) in own.items()}


def _own_lines(text: str) -> dict[str, tuple[int, int]] | None:
    """Article number -> (first line, line after its last) of an act that amends others. The articles it inserts elsewhere stand between
    its own and break the count from the start, so this counts down from the last one. None when the count stops too early."""
    lines = text.splitlines()
    end = max((i for i, line in enumerate(lines) if re.match(r"(?:Done at|Hecho en|Fait à)\b", line.strip())), default=len(lines))
    heads = []
    for i, line in enumerate(lines[: end - 1]):
        found = _heading(line)
        if found and not found[1] and not _in_table(lines, i) and re.match(r"[^\W_a-zà-ÿ]|[(▼►]", lines[i + 1].strip()):
            heads.append((i, found[0]))
    own: list[tuple[int, int]] = []
    for last in range(len(heads) - 1, -1, -1):
        chain = [heads[last]]
        for head in reversed(heads[:last]):
            if head[1] == chain[-1][1] - 1:
                chain.append(head)
        if chain[-1][1] == 1 and (len(chain) > 1 or not own):
            own = chain[::-1]
            if len(chain) > 1:
                break
    counted = {start for start, _ in article_lines(text).values()} & {i for i, _ in heads}
    if not own or max(counted, default=0) > own[-1][0]:
        return None  # an article is missing, so the count from the end stopped too early
    end = next((i for i in range(own[-1][0], end) if re.match(r"(?:ANNEXE?|ANEXO|Done at|Hecho en|Fait à)\b|" + FOOTNOTES, lines[i].strip())), end)
    ends = [i for i, _ in own[1:]] + [end]
    return {str(number): (i, stop) for (i, number), stop in zip(own, ends)}


class Found(NamedTuple):
    """Where an article stands in a text: its first line and the line after its last."""

    start: int
    end: int
    twin: int | None = None  # the first line of the other article with this number, when two have it
    inside: str = ""  # the article of this act that writes this one into another act


def act_articles(text: str) -> dict[str, tuple[int, int]]:
    """Article number -> (first line, line after its last) of the articles that are this act's own, in the order of the text."""
    found = {n: find_article(text, n) for n in {**article_lines(text), **(_own_lines(text) or {})}}
    return dict(sorted(((n, (f.start, f.end)) for n, f in found.items() if f and f.twin is None and not f.inside), key=lambda kv: kv[1]))


def find_article(text: str, asked: str) -> Found | None:
    """The article with this number. One with a `twin` or `inside` another cannot be given as the article of this act."""
    number, places, own = article_name(asked), article_lines(text), _own_lines(text)
    place = places.get(number)
    if own is None or not number.isdigit():  # an inserted article such as 5a is not counted in `own`
        return Found(*place) if place else None
    if number not in own:
        if place is None:
            return None
        return Found(*place, inside=next((n for n, (a, b) in own.items() if a < place[0] < b), "") or "another")
    start, stop = own[number]
    if place and place[0] != start:
        return Found(*place, twin=start)
    if place:
        after = min((a for a, _ in places.values() if a > start), default=None)
        inserted = after is not None and not next(n for n, (a, _) in places.items() if a == after).isdigit()
        if after is None or after >= stop or inserted:
            return Found(*place)
    return Found(start, _before_heading(text.splitlines(), start, stop))  # the articles printed in it belong to another act


def in_english(own: Iterable[str], english: Iterable[str]) -> dict[str, str]:
    """English number -> number here, of articles that are the same one. An inserted article is named differently: 8f is
    8 septies in Spanish and French. Acts do not agree on the names after z, so as many of them are paired in order."""
    def inserted(numbers: Iterable[str]) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for n in numbers:
            out.setdefault(re.match(r"\d+", n)[0], []).append(n)
        return out

    here, pairs = inserted(own), {}
    for number, there in inserted(english).items():
        mine = here.get(number, [])
        if len(mine) != len(there):
            by_name = {re.sub(r" (\w+)", lambda m: LATIN.get(m[1].replace("á", "a"), m[0]), n): n for n in mine}
            there, mine = [n for n in there if n in by_name], [by_name[n] for n in there if n in by_name]
        pairs |= dict(zip(there, mine))
    return pairs


def rule_articles(text: str, *, changing: bool = False) -> dict[str, str]:
    """The articles that say from when, or to which cases, an act applies.

    changing: the act amends or repeals the one compared. In a short one, every article of its own counts that is not
    itself an amendment, because nothing in its words has to announce a rule on older cases."""
    all_of_them = own_articles(text) if changing else articles(text)
    found: dict[str, str] = {}
    other: dict[str, str] = {}
    for number, article in all_of_them.items():
        title = (article.splitlines() + ["", ""])[1]
        opening = " ".join(article.split())[:400]
        if (len(title) < 200 and _RULE_TITLE.search(title)) or _RULE_WORDS.search(article) or LIMIT.search(article):
            found[number] = article
        elif changing and not _AMENDS.search(opening) and not _ADDRESSED.search(opening):
            other[number] = article
    # shortcut: twelve articles is a short act; the articles of a longer one have titles, which are matched above.
    if len(all_of_them) <= 12:
        found |= other
    return {number: found[number] for number in all_of_them if number in found}
