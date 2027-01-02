"""The articles of an EU act in English, Spanish or French, found by their headings, and which of them say from when or to
which cases it applies. CELLAR gives these texts without any mark for an article."""
from __future__ import annotations

from bisect import bisect_right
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


_MARK = re.compile(r"[▼►]\s?[A-Z]\d*|◄")
_LABEL = re.compile(r"(?:\d{1,3}[a-z]?\.|\(?(?:\d{1,3}|[a-z]{1,2}|[ivx]{1,5})\)|[—–-])(?: \((?:\d{1,2}|[a-z]{1,2}|[ivx]{1,5})\))?")


def tidy(text: str) -> str:
    """An EU text as it is printed: without the marks of its editors, which cut sentences into pieces, and each point on the line of its
    number. For the screen only: the check of quotations passes over both, and the saved file keeps them."""
    out: list[str] = []
    marked = False  # a mark stood before this line
    for line in text.splitlines():
        words = " ".join(_MARK.sub(" ", line).split())
        if not words:
            marked = marked or bool(_MARK.search(line))
            continue
        above = out[-1] if out else ""
        cut = marked and above and (re.match(r"[a-zà-öø-ÿ]", words) and not _LABEL.match(words) or re.search(r"[a-zà-öø-ÿ,]$", above) and len(above) > 60)
        if above and (cut or words[0] in ",.;:)" or above.endswith("(") or _LABEL.fullmatch(above)):
            out[-1] = above + ("" if words[0] in ",.;:)" or above.endswith("(") else " ") + words
        else:
            out.append(words)
        marked = bool(re.search(rf"(?:{_MARK.pattern})\s*$|^\s*(?:{_MARK.pattern})", line))
    return "\n".join(out)


def _heading(line: str) -> tuple[int, str] | None:
    """(number, what follows it in an inserted article) of a line that is only the heading of an article."""
    found = _HEADING.fullmatch(line.strip())
    if not found:
        return None
    letter = found[2].strip().lower()  # "Article 519 e" is 519e, and "Article 82B" is 82b
    return int(found[1]) if found[1].isdigit() else 1, letter if len(letter) == 1 else found[2]


def _in_table(lines: list[str], i: int) -> bool:
    return any(_IN_TABLE.match(lines[j].strip()) for j in (i - 1, i + 1) if 0 <= j < len(lines))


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
    lines = text.splitlines()
    own = _own_lines(lines, _act_end(lines))
    return articles(text) if own is None else {number: "\n".join(lines[a:b]) for number, (a, b) in own.items()}


_QUOTED = re.compile(r"[‘'“\"„«]\s?(?:Article|Artículo) \d")
_QUOTE_ENDS = re.compile(r"[’'”\"»]\s?[;.,]?$")
_CLOSING = re.compile(r"(?:Done at|Hecho en|Fait à)\b|### CORRIGENDUM|" + FOOTNOTES)
_ANNEX = re.compile(r"(?:ANNEXE?|ANEXO)\b")


def _quoted(lines: list[str]) -> set[int]:
    """The lines of articles that the act writes into another one: from "‘Article 8a" to the line that ends with the closing mark."""
    found: set[int] = set()
    start: int | None = None
    for i, line in enumerate(lines):
        line = line.strip()
        if _QUOTED.match(line):
            start = i  # a mark still open was closed in a footnote that the text leaves out: nothing says where, so only its heading counts
            found.add(i)
        # A term in marks at the end of a line, as in "means a ‘trader’;", closes only itself.
        if start is not None and _QUOTE_ENDS.search(line) and max(line.rfind(m) for m in "‘“„«") < 0:
            found.update(range(start, i + 1))
            start = None
    return found


def _act_end(lines: list[str]) -> int:
    """The line after the last one of the articles: what is signed, annexed, or printed below as a corrigendum has articles of its own."""
    quoted = _quoted(lines)
    begun = False
    headings = [(i, found) for i, line in enumerate(lines) if i not in quoted and (found := _heading(line)) and not _in_table(lines, i)]
    for i, line in enumerate(lines):
        if i in quoted:
            continue
        if _heading(line):
            begun = True
        elif begun and _CLOSING.match(line.strip()):
            return i
        elif begun and _ANNEX.match(line.strip()):
            # An annex named among the articles does not end them: they go on after it, and do not begin again at 1.
            below = next((found for _, found in headings[bisect_right(headings, i, key=lambda h: h[0]) :][:1]), None)
            if below is None or below == (1, ""):
                return i
    return len(lines)


def _heads(lines: list[str], end: int) -> list[tuple[int, int]]:
    """(line, number) of the headings that can be those of the act itself. One after a colon, "the following article is inserted:", is not."""
    quoted, heads = _quoted(lines[:end]), []
    for i, line in enumerate(lines[: max(end - 1, 0)]):
        found = _heading(line)
        if found and not found[1] and i not in quoted and not _in_table(lines, i) and re.match(r"[^\W_a-zà-ÿ]|[(▼►.‘“«'\"]", lines[i + 1].strip()):
            if not heads or not _after_colon(lines, i):
                heads.append((i, found[0]))
    return heads


def _after_colon(lines: list[str], i: int) -> bool:
    return next((line for line in reversed(lines[:i]) if line.strip()), "").rstrip().endswith(":")


def _own_lines(lines: list[str], end: int) -> dict[str, tuple[int, int]] | None:
    """Article number -> (first line, line after its last) of an act that amends others. The articles it inserts elsewhere stand between
    its own and break the count from the start, so this counts down from the last one. None when the count stops too early."""
    heads = _heads(lines, end)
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
    counted = {start for start, _ in article_lines("\n".join(lines[:end])).values()} & {i for i, _ in heads}
    if not own or max(counted, default=0) > own[-1][0]:
        return None  # an article is missing, so the count from the end stopped too early
    ends = [i for i, _ in own[1:]] + [end]
    return {str(number): (i, stop) for (i, number), stop in zip(own, ends)}


class Found(NamedTuple):
    """Where an article stands in a text: its first line and the line after its last."""

    start: int
    end: int
    twin: int | None = None  # the first line of the other article with this number, when two have it
    inside: str = ""  # the article of this act that writes this one into another act
    or_end: int | None = None  # the first line of another heading at which it can end as well

    @property
    def sure(self) -> bool:
        return self.twin is None and not self.inside and self.or_end is None


class _Act:
    """The articles of one text, looked up once."""

    def __init__(self, text: str) -> None:
        self.lines = text.splitlines()
        self.end = _act_end(self.lines)
        self.places = article_lines("\n".join(self.lines[: self.end]))
        self.own = _own_lines(self.lines, self.end)
        self.heads = _heads(self.lines, self.end)
        self.quoted = _quoted(self.lines[: self.end])

    def find(self, number: str) -> Found | None:
        place, own = self.places.get(number), self.own
        if own is None:
            if place and place[0] != min(a for a, _ in self.places.values()) and _after_colon(self.lines, place[0]):
                return Found(*place, inside="another")
            return Found(*place) if place else None
        if number not in own:
            if place is None:
                return None
            around = next((n for n, (a, b) in own.items() if a < place[0] < b), "")
            if around and not number.isdigit() and not self._foreign(number, place[0], around):
                return Found(place[0], min(place[1], own[around][1]))
            return Found(*place, inside=around or "another")
        start, stop = own[number]
        if (twin := self._other(number)) is not None:
            return Found(start, stop, twin=twin)
        # An article that this act itself has in between, such as 1a after 1, ends it.
        added = min((a for n, (a, _) in self.places.items() if start < a < stop and not n.isdigit() and not self._foreign(n, a, number)), default=None)
        if added is not None:
            return Found(start, added)
        return Found(start, _before_heading(self.lines, start, stop), or_end=self._other(str(int(number) + 1)))

    def _other(self, number: str) -> int | None:
        """Another heading with this number between the articles before and after it, either of which can be that of the act."""
        if not self.own or number not in self.own:
            return None
        low, high = (self.own.get(str(int(number) + step), (edge, 0))[0] for step, edge in ((-1, -1), (1, self.end)))
        return next((i for i, n in self.heads if str(n) == number and low < i < high and i != self.own[number][0]), None)

    def _foreign(self, number: str, at: int, around: str) -> bool:
        """Whether an inserted article, such as 6a, belongs to another act: its number does not go on from the article around it, or that one quotes articles."""
        start = self.own[around][0] if self.own else 0
        return re.match(r"\d+", number)[0] != around or any(i in self.quoted or _after_colon(self.lines, i) for i in range(start + 1, at + 1) if i in self.quoted or _heading(self.lines[i]))


def act_articles(text: str) -> dict[str, tuple[int, int]]:
    """Article number -> (first line, line after its last) of the articles that are this act's own, in the order of the text."""
    act = _Act(text)
    found = {n: act.find(n) for n in {**act.places, **(act.own or {})}}
    return dict(sorted(((n, (f.start, f.end)) for n, f in found.items() if f and f.sure), key=lambda kv: kv[1]))


def find_article(text: str, asked: str) -> Found | None:
    """The article with this number. One that is not `sure` cannot be given as the article of this act."""
    return _Act(text).find(article_name(asked))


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
