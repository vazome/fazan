"""Quotations: finding them word for word in a saved text, and reading them and their links from a Markdown answer."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache
import html
from itertools import accumulate, groupby
import re
from typing import Any, Iterator
import unicodedata
from urllib.parse import unquote

from fazan import japanese, passages
from fazan._law import ORDINAL
from fazan.act import recognise
from fazan.pdfium import UNSURE
from fazan.stored import Problem

MIN_QUOTE = 20
_QUOTES = str.maketrans({"’": "'", "‘": "'", "‚": "'", "“": '"', "”": '"', "„": '"', "«": '"', "»": '"', "–": "-", "—": "-", "\u00ad": None})
_OUTER_QUOTES = str.maketrans({"“": '"', "”": '"', "„": '"'})
_SINGLE_QUOTES = str.maketrans({"‘": "'", "’": "'", "‚": "'"})
_ID_ONLY = re.compile(r"DOUE-[A-Z]-\d{4}-\d+|ECLI:[A-Z0-9:.]+|00\d-\d+|C?ETS\s*\d+|gap-[0-9a-f]{6}", re.I)  # beside the numbers of acts
DOGC_BIS = r" (?:bis|ter|qu[aà]ter|quinquies|sexies)\b"
# With a capital letter: "disposició addicional." at the start of a line is the end of a sentence.
DOGC_HEADING = re.compile(rf"(?-i:(?=[A-Z]))(?:(?:Article |Capítol (?=\d+-\d))(\d+(?:-\d+)*(?:{DOGC_BIS})?|únic)|(Disposició [\w-]+(?: [\w-]+)?(?:{DOGC_BIS})?)|Disposicions (\w{{5}})\w*)(?:\.|$)", re.I)
# The start of a provision, alone on its line or with its title. A reference such as "Article 5" can stand alone on a line
# too: a quotation with [...] stops there as well, and has to be split.
_PROVISION = re.compile(
    rf"(?:Article|Art[ií]culo|Art\.)(?:\s+(?:\d+|[IVXLC]+|[uú]nico|unique|premier)(?:\s?(?:[a-z]{{1,2}}|[A-Z]|{ORDINAL}))?(?:\s*[.:–—-](?:\s.*)?)?)?$"
    r"|Disposici[oó]n (?:adicional|transitoria|derogatoria|final)\b|(?:ANNEXE?|ANEXO)\b|(?:Annexe?|Anexo)(?: [IVXLC\d]+)?$"
)
LINK = re.compile(r'''(?<!!)\[([^\]]+)\]\(\s*(<[^>\n]+>|[^)\s]+)(?:\s+(?:"[^"]*"|'[^']*'))?\s*\)''')


def flat(text: str) -> str:
    # EU consolidated texts mark each change inside the sentence, such as "▼M1" or "►C2 ... ◄".
    plain = re.sub(r"[▼►]\s?[A-Z]\d*|◄", " ", unicodedata.normalize("NFC", text).translate(_QUOTES))
    return " ".join(plain.split())


def _non_note_runs(body: str) -> list[tuple[int, list[str]]]:
    """Contiguous runs of law/document text, excluding headings, BOE editorial notes, hidden words and what we wrote ourselves."""
    runs: list[tuple[int, list[str]]] = [(0, [])]
    for n, line in enumerate(body.splitlines()):
        if line.startswith(("#", passages.FULL_TEXT)) or passages.is_note(line):
            runs.append((n + 1, []))
        else:
            runs[-1][1].append(passages.HIDDEN.sub("[hidden]", line))
    return runs


def _may_stop(text: str, at: int) -> bool:
    """Whether words begin or end here. Japanese has no spaces: there a quotation may stop where it cuts nothing that counts."""
    if not 0 < at < len(text):
        return True
    if japanese.WRITTEN.search(text, max(0, at - 2), at + 1):
        return not japanese.splits(text, at)
    return not (text[at - 1].isalnum() and text[at].isalnum())


def _cuts_value(text: str, at: int) -> bool:
    """Whether words begin or end here inside a value such as 12.50, -50, 14-203 or V*. The signs that `_read_quotes` drops at the ends of a quotation are no part of it."""
    if not 0 < at < len(text) or text[at - 1] == " " or text[at] == " ":
        return False
    before, after = text[:at].rpartition(" ")[2], text[at:].partition(" ")[0]
    return bool(before.strip("\"'([{") and after.strip("\"'.,;:)]}"))


def find_bounded(haystack: str, needle: str, start: int = 0, *, values: bool = False) -> int:
    """Find `needle` in `haystack` starting at `start`, enforcing alphanumeric word boundaries at both ends. values: nor inside a value of a record."""
    if not needle:
        return -1
    pos = start
    while True:
        at = haystack.find(needle, pos)
        if at < 0:
            return -1
        end = at + len(needle)
        if _may_stop(haystack, at) and _may_stop(haystack, end) and not (values and (_cuts_value(haystack, at) or _cuts_value(haystack, end))):
            return at
        pos = at + 1


def locate(body: str, quote: str, *, allow_short: bool = False) -> int:
    """Line number in body where the quotation first starts."""
    return locate_all(body, quote, allow_short=allow_short)[0]


_CUT = "\ua7f7"  # stands for UNSURE while a quotation is looked for: one letter, which no law has


def cut_words(body: str, quote: str, line: int) -> list[str]:
    """The words of a quotation that a line end of the PDF cuts, and nothing tells whether with a hyphen. line: where the quotation starts."""
    return next((cuts for first, _, _, _, _, cuts in _finds(body, _parts(quote)) if first == line), [])


def _place(text: str, part: str, start: int, *, values: bool) -> tuple[int, int]:
    """(where these words begin, where they end), -1 when they are not there. A word that a line end cuts can be read with a hyphen and without: the page allows both."""
    if _CUT not in text:
        at = find_bounded(text, part, start, values=values)
        return at, at + len(part)
    letters = part.replace(UNSURE, _CUT)
    said = "".join(re.escape(a) + (f"{_CUT}?" if a.isalpha() and b.isalpha() and _CUT not in (a, b) else "") for a, b in zip(letters, letters[1:] + " "))
    for found in re.compile(re.sub(r"(?<=[^\W\d_])\\-(\\ )?(?=[^\W\d_])", lambda m: rf"(?:{m[0]}|{_CUT})", said)).finditer(text, start):
        if _may_stop(text, found.start()) and _may_stop(text, found.end()) and not (values and (_cuts_value(text, found.start()) or _cuts_value(text, found.end()))):
            return found.span()
    return -1, -1


def cut(text: str, size: int = 80) -> str:
    """A quotation for a message, and whether there is more of it."""
    return repr(text if len(text) <= size else text[:size] + "…")


def _parts(quote: str) -> list[str]:
    return [flat(p) for p in re.split(r"\[(?:\.\.\.|…)\]", quote)]


def _finds(body: str, parts: list[str]) -> Iterator[tuple[int, int, str, str, str, list[str]]]:
    """(first line, last line, the text before, what [...] left out, the text after, the words cut at a line end) of every place in the law's own words where all parts stand in order."""
    body = body.replace(UNSURE, _CUT)
    values = f"\n{passages.ROWS}\n" in body
    shown = lambda text: text.replace(_CUT, "")  # noqa: E731
    for start, run in _non_note_runs(body):
        text = flat("\n".join(run))
        ends = list(accumulate(len(flat(line)) + 1 if flat(line) else 0 for line in run))
        first, end = _place(text, parts[0], 0, values=values)
        while first >= 0:
            at, skipped, quoted = first, [], [text[first:end]]
            for part in parts[1:]:
                before = end
                at, end = _place(text, part, before, values=values)
                if at < 0:
                    break
                skipped.append(shown(text[before:at]))
                quoted.append(text[at:end])
            if at < 0:
                break
            line, last = (start + bisect_right(ends, pos) for pos in (first, at))
            cuts = [w.replace(_CUT, "-") for q in quoted for w in re.findall(rf"[^\W\d_{_CUT}]+(?:{_CUT}[^\W\d_{_CUT}]+)+", q)]
            yield line, last, shown(text[:first]), " [...] ".join(skipped), shown(text[end:]), list(dict.fromkeys(cuts))
            first, end = _place(text, parts[0], first + 1, values=values)


def last_lines(body: str, quote: str) -> dict[int, int]:
    """First line -> last line of each place where these words stand."""
    lines, end = body.splitlines(), _parts(quote)[-1]
    # `_finds` gives where the last part starts; it is over on the first line that completes it.
    return {line: next((n for n in range(last, min(last + 40, len(lines))) if end in flat("\n".join(lines[last : n + 1]))), last) for line, last, *_ in _finds(body, _parts(quote))}


def around(body: str, quote: str, line: int) -> tuple[str, str, str]:
    """What stands before a quotation that starts at this line, what its [...] left out, and what stands after it."""
    return next(((before, skipped, after) for at, _, before, skipped, after, _ in _finds(body, _parts(quote)) if at == line), ("", "", ""))


def locate_all(body: str, quote: str, *, allow_short: bool = False) -> list[int]:
    """Every line where the quotation starts: a sentence can stand in several wordings. `[...]` skips words inside one provision."""
    parts = _parts(quote)
    if not parts or any(not p for p in parts):
        raise Problem(f"empty quotation piece: {cut(quote, 60)}")
    if not allow_short and min(japanese.size(p) for p in parts) < MIN_QUOTE:
        raise Problem(f"quote at least {MIN_QUOTE} characters{f' ({MIN_QUOTE // 2} in Japanese)' if japanese.WRITTEN.search(quote) else ''} in one piece: {cut(quote, 60)}")
    lines = body.splitlines()
    provisions = [n for n, line in enumerate(lines) if _PROVISION.match(line.strip()) or DOGC_HEADING.match(line.strip())] if len(parts) > 1 else []
    found: list[int] = []
    for line, last, *_ in _finds(body, parts):
        if not any(line < a <= last for a in provisions) and line not in found:
            found.append(line)
    if found:
        return found
    if any(find_bounded(flat(line), parts[0], 0) >= 0 for line in lines if passages.is_note(line)):
        raise Problem(f"these words are in a note by the editors, not in the law: {cut(quote, 60)}")
    if any(parts[0] in flat(words) for words in passages.HIDDEN.findall(body)):
        raise Problem(f"these words are hidden in the PDF, so a reader of it cannot see them; do not rely on them: {cut(quote, 60)}")
    if japanese.WRITTEN.search(quote) and any(parts[0] in flat("\n".join(run)) for _, run in _non_note_runs(body)):
        raise Problem(f"this quotation begins or stops inside a word or a number, or just before the \"not\" of its verb: quote on to the next comma or full stop: {cut(quote)}")
    raise Problem(f"not found word for word: {cut(quote)}")


def in_note(note: str, quote: str) -> bool:
    """Whether a note by the editors has these words; `[...]` skips some."""
    text, at = flat(note), 0
    for part in (flat(p) for p in re.split(r"\[(?:\.\.\.|…)\]", quote)):
        if (at := find_bounded(text, part, at)) < 0:
            return False
        at += len(part)
    return True


def corrected_pairs(body: str) -> list[tuple[str, str]]:
    """(superseded, replacement) wording pairs from corrigenda printed in this file."""
    text = flat(body)
    pat = (
        r"\b(?:for|donde dice|au lieu de):\s*(.{2,6000}?),?\s+"
        r"(?:read|debe decir|lire):\s*(.{2,6000}?)(?=\s*(?:\b(?:for|donde dice|au lieu de):|###\s*CORRIGENDUM|Page\s+\d+|Página\s+\d+|On\s+page\s+\d+|En\s+la\s+p[áa]gina|$))"
    )
    out: list[tuple[str, str]] = []
    for old, new in re.findall(pat, text, re.I):
        o, n = old.strip(" \"',.;"), new.strip(" \"',.;")
        if o:
            out.append((o, n))
    return out


def _superseded(part: str, old: str, new: str) -> bool:
    """Whether quoted words hold something of `old` that its correction `new` no longer says. Words both share are fine."""
    if not old or part in new:
        return False
    if part in old:
        return True
    if find_bounded(part, old) >= 0:
        return find_bounded(part, new) < 0
    # The quotation reaches past one end of the corrected words, or holds them in another punctuation.
    words, size = old.split(), min(4, len(old.split()))
    runs = (" ".join(words[i : i + size]) for i in range(len(words) - size + 1)) if size > 1 else ()
    return any(find_bounded(part, run) >= 0 and find_bounded(new, run) < 0 for run in runs)


class Superseded(Problem):
    """The words stand in the file, but a corrigendum replaced them."""


@lru_cache(maxsize=256)
def _changed(old: str, new: str) -> tuple[tuple[str, int, int], ...]:
    """(words of `old` around a change, start, end of the change in them) for what `new` does not keep; an empty span where
    `new` puts words in between. A correction can leave words out, "[...]": what is around a change stops there."""
    words, out = old.split(), []
    for what, i, j, _, _ in SequenceMatcher(None, words, new.split(), autojunk=False).get_opcodes():
        if what == "equal" or what == "insert" and not 0 < i < len(words):
            continue
        first, last = i, j
        while first > max(0, i - 6) and not _LEFT_OUT.search(words[first - 1]):
            first -= 1
        while last < min(len(words), j + 6) and not _LEFT_OUT.search(words[last]):
            last += 1
        before = len(" ".join(words[first:i])) + (first < i)
        out.append((" ".join(words[first:last]), before, before + len(" ".join(words[i:j]))))
    return tuple(out)


_LEFT_OUT = re.compile(r"\[?(?:\.\.\.|…)\]?|\(…\)")


def _places_of(text: str, words: str) -> list[int]:
    out, at = [], find_bounded(text, words)
    while at >= 0:
        out.append(at)
        at = find_bounded(text, words, at + 1)
    return out


def _alike(text: str) -> str:
    return flat(text).replace('"', "'")  # an act and its correction can use other quotation marks


@lru_cache(maxsize=16)
def _act_alone(body: str) -> str:
    """The text without the corrigenda printed in it, which repeat the wrong words."""
    kept, skipping = [], False
    for line in body.splitlines():
        if line.startswith("#"):
            skipping = line.startswith("### CORRIGENDUM") or skipping and line == passages.FOOTNOTES
        if not skipping:
            kept.append(line)
    return _alike("\n".join(kept))


def not_corrected(quote: str, wrong: list[tuple[str, str]], body: str = "") -> None:
    """Refuse a quotation from `body` with words that a corrigendum replaced. Words the correction keeps are fine."""
    text = _act_alone(body)
    parts = [_alike(p) for p in re.split(r"\[(?:\.\.\.|…)\]", quote)]
    for old, new in ((_alike(o), _alike(n)) for o, n in wrong):
        whole = _places_of(text, old)
        spans = [(at + a, at + b) for words, a, b in _changed(old, new) for at in _places_of(text, words) if not whole or any(w <= at < w + len(old) for w in whole)]
        for part in parts:
            places = _places_of(text, part)
            if spans and places:
                hits = [any(at < b and a < at + len(part) for a, b in spans) for at in places]
            else:  # printed otherwise in this text, so only the words can be compared
                hits = [_superseded(part, old, new)]
            if all(hits):
                raise Superseded(f"a corrigendum replaced this sentence; quote the corrected one after `read:`: {cut(quote)}")
            if any(hits):
                raise Superseded(f"these words stand in several places, and a corrigendum replaced one of them: quote more of the sentence you mean: {cut(quote)}")


# ---------------- reading an answer ----------------

_PIN = 0xF0000  # while a paragraph is read, one private character per link marks where the link stands
_LABEL_END = "\U000ffffd"  # and this one where its label ends
_PINS = re.compile("[\U000f0000-\U000ffffd]")
_AND = re.compile(r"[\s,;()*_&/]*(?:(?:and|or|y|e|o|et|ou)\b[\s(*_]*)?")  # between links that stand together
_A_LINK = "[\U000f0000-\U000ffffc][^\U000ffffd]*\U000ffffd"
# The next sentence starts with a capital letter, a quotation, or links that it goes on from ("[Article 5](...) says",
# "[Article 5](...): "), and so does an item of a list. Links after a full stop with nothing behind them still belong to
# the words before it. `unsure`: after a quotation with a full stop, they belong to it when it has no link yet.
_LINKS = rf"[*_(]*{_A_LINK}(?:{_AND.pattern}{_A_LINK})*+[*_)]*"
_SENTENCE_END = re.compile(
    rf"[.!?][)\]*_]*\s+(?=[*_(]*(?:[^\W\d_a-zà-öø-ÿ]|\")|{_LINKS}(?:\s*:|(?P<unsure>\s+[a-zà-öø-ÿ]|\s*(?:[,—–]|\(\s*\"))))"
    rf"|。[)\]*_）]*\s*(?=[*_(（]*(?:[^\W_]|[\"「『])|{_LINKS}\s*(?:[:：「\"]|{japanese.CHARACTER}))"  # Japanese puts no space between sentences
    r"|\n\s*(?:[-*+]|\d+[.)])\s|\n[ \t]*(?=\|)"  # an item of a list, a row of a table
)
# Where a new sentence begins for the list of those without a quotation: after the link of the one before, with a date, or in a new paragraph.
_ALSO_NEW = re.compile(rf"[.!?][)\]*_]*\s+{_LINKS}\s+(?=[*_(]*[^\W\d_a-zà-öø-ÿ])|[.!?][)\]*_]*\s+(?=\d{{1,2}} (?:de )?[^\W\d_]{{3,}})|\n\s*\n")
# How far a link stands from a quotation: every word counts one, and a new clause counts more.
_CLAUSE = re.compile(r"(?:and|or|but|while|whereas|y|e|o|u|pero|mientras|et|ou|mais|tandis)$", re.I)
_HEADING = re.compile(r"\s*#{1,6}\s")
# A straight or curly single quote is an apostrophe too. One that opens stands before a word and not after one. The
# quotation runs to the last closing one before the next opening, because "applicants' rights" can stand inside it.
_SINGLE = re.compile(r"(?<!\w)'(?=[^\s'])((?:(?!(?<!\w)'(?=\w)).)+)'(?!\w)", re.S)


# Japanese quotation marks. A law has them in its own words too: 「事業者」 inside a quotation belongs to it.
_CORNERS = re.compile(r"「((?:[^「」]|「(?:[^「」]|「[^「」]*」)*」)+)」|『([^『』]+)』")


# A quotation with quotation marks in its own words, as in a definition: "“Landlord” means ...", “"Landlord" means ...” or ""Landlord" means ...".
_NESTED = (
    re.compile(r"“((?:[^“”]|“[^“”]*”)*)”"),
    re.compile(r'(?<![^\s(\[*_])"(?=\S)((?:[^"“”]|“[^"“”]*”)*)(?<=\S)"(?!\w)'),
    re.compile(r'(?<![^\s(\[*_])"("\w[^"]*"[^"]+)(?<=\S)"(?!\w)'),
)


_QUOTED = re.compile(r'"[^"\n]{2,}"|«[^»\n]{2,}»|“[^”\n]{2,}”|„[^“”"\n]{2,}["“”]|^[ \t]*>.*$', re.M)


def without_quotations(text: str) -> str:
    """The answer's own words. A date or a number inside a quotation belongs to its source."""
    return "\n\n".join(_SINGLE.sub(" ", _QUOTED.sub(" ", paragraph).translate(_SINGLE_QUOTES)) for paragraph in re.split(r"\n\s*\n", text))


def _distance(between: str) -> int:
    words = re.findall(r"[^\W_]+", between)
    return len(words) + 3 * sum(bool(_CLAUSE.match(w)) for w in words) + between.count(",") + 2 * between.count(";") + bool(re.search(r"\(\s*\w", between))


def _pin_links(text: str) -> tuple[str, list[dict[str, Any]]]:
    """The text with the labels of its links only, and the links to local files, each marked by its pin."""
    links: list[dict[str, Any]] = []

    def pin(found: re.Match[str]) -> str:
        label, target = found[1], found[2].strip("<>")
        raw_path, _, raw_frag = target.partition("#")
        rel = unquote(raw_path).strip().removeprefix("./")
        if re.match(r"^(?:https?|mailto):", target, re.I) or not rel:
            return label
        links.append({"label": label, "path": rel, "frags": [unquote(f).strip() for f in raw_frag.split(",") if f.strip()]})
        return chr(_PIN + len(links) - 1) + label + _LABEL_END

    return LINK.sub(pin, _PINS.sub("", text)), links


_FILE_NAME = re.compile(r"\S+\.(?:md|txt|csv|json|xml|pdf|toml)")


def _read_quotes(text: str, skipped: list[tuple[int, str]] | None = None) -> list[tuple[int, int, str, bool]]:
    """(start, end, words, whether they are too short to be a sentence) of each quotation in pinned text. skipped: takes (start, word) of the quotations of one word, which are not compared."""
    out: list[tuple[int, int, str, bool]] = []

    def collect(at: int, end: int, span: str) -> None:
        # Inline code inside a quotation keeps its words.
        words = flat(_PINS.sub("", span).replace("`", "").replace("**", "")).strip(" \"'.,;:")
        if japanese.size(words) >= MIN_QUOTE:
            out.append((at, end, words, False))
        elif (re.search(rf"\d|{japanese.DIGITS}|{japanese.CHARACTER}{{4}}", words) or len(words.split()) >= 2) and not (_ID_ONLY.fullmatch(words) or recognise(words)):
            out.append((at, end, words, True))
        elif skipped is not None and re.search(r"[^\W\d_]", words) and not (_ID_ONLY.fullmatch(words) or recognise(words) or _FILE_NAME.fullmatch(words)):
            skipped.append((at, words))

    def blank(found: re.Match[str]) -> str:  # same length, so positions stay true
        return " " * len(found[0])

    for block in re.finditer(r"(?:^[ \t]*>.*(?:\n|$))+", text, re.M):
        collect(block.start(), block.end(), "\n".join(line.lstrip("> \t") for line in block[0].splitlines()))
    prose = re.sub(r"(?:^[ \t]*>.*(?:\n|$))+", blank, text, flags=re.M)
    for pattern in _NESTED:
        for found in [m for m in pattern.finditer(prose) if '"' in m[1] or "“" in m[1]]:
            collect(found.start(), found.end(), found[1])
            prose = prose[: found.start()] + blank(found) + prose[found.end() :]
    prose = prose.translate(_OUTER_QUOTES)
    # Double quotes first, with any «...» inside them, then «...», then single quotes outside both.
    for pattern in (re.compile(r'"([^"]+)"'), re.compile(r"«([^»]+)»"), re.compile(r"»([^«]+)«"), _CORNERS, _SINGLE):
        if pattern is _SINGLE:
            prose = prose.translate(_SINGLE_QUOTES)
        for found in pattern.finditer(prose):
            collect(found.start(), found.end(), next(filter(None, found.groups()), ""))
        prose = pattern.sub(blank, prose)
    return sorted(out)


@dataclass
class Unit:
    """A paragraph of an answer with the headings above it."""

    text: str
    links: list[dict[str, Any]] = field(default_factory=list)
    quotes: list[tuple[str, bool]] = field(default_factory=list)  # (words, short)
    # Per zone (the headings, the paragraph), in reading order: ("l" or "q", index above), ("end", 0) where a sentence ends
    # and ("words", distance) between two links that do not stand together, or between a quotation and a link.
    zones: list[list[tuple[str, int]]] = field(default_factory=list)
    unquoted: list[str] = field(default_factory=list)  # its sentences without a quotation, in full

    def add(self, text: str) -> None:
        pinned, links = _pin_links(text)
        placed = [(found.start(), "l", len(self.links) + ord(found[0]) - _PIN) for found in _PINS.finditer(pinned) if found[0] != _LABEL_END]
        around = list(pinned)  # the text with a mark in place of what is quoted
        quoted = _read_quotes(pinned)
        for at, end, words, short in quoted:
            placed.append((at, "q", len(self.quotes)))
            self.quotes.append((words, short))
            closing = re.search(r"[.!?](?=\W*$)", _PINS.sub("", pinned[at:end]))
            around[at:end] = '"' * (end - at - 1) + (closing[0] if closing else '"')
        shown, begins = "".join(around), 0
        sentences: list[tuple[int, int]] = []
        for found in _SENTENCE_END.finditer(shown):
            quote = next((at for at, end, *_ in quoted if end in (found.start(), found.start() + 1)), None)
            if not found["unsure"] or quote is None or any(what == "l" and begins <= at < quote for at, what, _ in placed):
                placed.append((found.start(), "end", 0))
                sentences.append((begins, found.start() + 1))
                begins = found.end()
        items = [(m.start(), m.end(), "l") for m in re.finditer("[\U000f0000-\U000ffffc][^\U000ffffd]*\U000ffffd", shown)]
        items = sorted(items + [(at, end, "q") for at, end, *_ in quoted])
        last = begins
        for (_, ended, one), (begins, _, other) in zip(items, items[1:]):
            between = shown[ended:begins]
            if one + other != "qq" and not (one == other and _AND.fullmatch(between)):
                placed.append((ended, "words", _distance(between)))
        whole, sentences = [*sentences, (last, len(pinned))], []
        for start, end in whole:  # `"... words." [link] Next sentence`: the link goes with the words before it, the rest is new
            if sentences and re.search(r"\b(?:v|vs|arts?|n[uú]m|nos?|paras?|pp?)\.$", _PINS.sub("", pinned[sentences[-1][0]:sentences[-1][1]]), re.I):
                start = sentences.pop()[0]  # "Lorente v. Spain" is one sentence
            for found in _ALSO_NEW.finditer(shown, start, end):
                sentences.append((start, found.end()))
                start = found.end()
            sentences.append((start, end))
        for start, end in sentences:
            words = " ".join(_PINS.sub("", pinned[start:end]).replace("**", "").split()).strip("|-*> ")
            if (len(words.split()) > 3 or len(japanese.WRITTEN.findall(words)) > 7 or len(words.split()) > 1 and words[-1] in ".!?" or re.search(r"\d", words)) and re.search(r"[^\W\d_]", words) and not any(at < end and start < ended for at, ended, *_ in quoted):
                self.unquoted.append(words + (" [link without a quotation]" if any(start <= at < end and what == "l" for at, what, _ in placed) else ""))
        self.links += links
        self.zones.append([(what, index) for _, what, index in sorted(placed)])


def _nearest(zone: list[tuple[str, int]], place: int, step: int) -> tuple[list[int], int, bool]:
    """On one side of a quotation: the links that stand together nearest to it; how far they are; and whether they are in
    another sentence, or another quotation stands before them."""
    group: list[int] = []
    far, apart = 0, False
    at = place + step
    while 0 <= at < len(zone):
        what, index = zone[at]
        if what == "l":
            group.append(index)
        elif group:
            break
        elif what == "words":
            far += index
        else:
            apart = True
        at += step
    return group, far, apart


def _sentence(zone: list[tuple[str, int]], place: int) -> tuple[int, ...]:
    """Every link of the sentence that this place is in."""
    ends = [-1, *(at for at, (what, _) in enumerate(zone) if what == "end"), len(zone)]
    return tuple(i for what, i in zone[max(e for e in ends if e < place) + 1 : min(e for e in ends if e > place)] if what == "l")


@dataclass(frozen=True)
class Beside:
    """The links a quotation can belong to."""

    groups: list[list[int]]  # links that stand together, the likeliest first
    each: bool = False  # as near on both sides: every group claims the words
    sentences: tuple[tuple[int, ...], ...] = ()  # for each group, all links in its sentence
    near: bool = True  # the groups stand in the sentence of the quotation


def beside(unit: Unit) -> dict[int, Beside]:
    """Quotation -> the links it can belong to. None when no link stands in its zone.

    `"words" [link]` and `[link]: "words"` are both usual. The nearest link in the sentence is meant, whatever the other
    files say. With one as near on both sides, a paragraph that starts with a quotation and ends with a link is read the
    first way, the reverse the second way; in any other the quotation speaks for both. Only a quotation without a link in
    its sentence is looked up in the ones around it."""
    out: dict[int, Beside] = {}
    for zone in unit.zones:
        order = [what for what, _ in zone if what in "lq"]
        for place, (what, quote) in enumerate(zone):
            if what != "q":
                continue
            before, after = _nearest(zone, place, -1), _nearest(zone, place, 1)
            sentence = _sentence(zone, place)
            sides = [(far, links) for links, far, apart in (before, after) if links and not apart]
            if len(sides) == 2 and sides[0][0] == sides[1][0]:
                if order[0] == order[-1]:
                    out[quote] = Beside([before[0], after[0]], True, (sentence, sentence))
                else:
                    out[quote] = Beside([after[0] if order[0] == "q" else before[0]], False, (sentence,))
            elif sides:
                out[quote] = Beside([min(sides)[1]], False, (sentence,))
            elif found := [side for side in ((after, before) if order[0] == "q" else (before, after)) if side[0] and (not sentence or side[0][0] in sentence)]:
                out[quote] = Beside([side[0] for side in found], False, tuple(_sentence(zone, zone.index(("l", side[0][0]))) for side in found), False)
    return out


# A definition for `[label][name]`: Markdown allows them in quotes and lists, with the address on the next line.
_REFERENCE = re.compile(r"^[ \t>*+\d.)-]*\[(?!\^)(?:\\.|[^\]\\])+\]:(?!\s*<?(?:https?|mailto):)\s*[^\n]*", re.M | re.I)


def unread_links(answer: str) -> list[str]:
    """What looks like a link to a stored file and is in no form that is read here. `[label](path#date)` is the only one."""
    rest = LINK.sub(r"\1", answer)
    return [m[0].strip() for form in (_REFERENCE, re.compile(r"(?<!!)\[[^\n]*?\]\([^\n]*|<a\s[^\n]*", re.I)) for m in form.finditer(rest)]


def one_word_quotes(answer: str) -> list[str]:
    """Quotations of one word, such as "must". No program compares them: the word stands in almost every law.

    Left out where the same paragraph also quotes the words around it, and cites one file only."""
    out: list[str] = []
    for paragraph in re.split(r"\n\s*\n", answer):
        text, links = _pin_links(paragraph)
        skipped: list[tuple[int, str]] = []
        longer = [words for *_, words, _ in _read_quotes(text, skipped)]
        out += [word for _, word in sorted(skipped) if len({lk["path"] for lk in links}) != 1 or not any(find_bounded(words, word) >= 0 for words in longer)]
    return list(dict.fromkeys(out))


def named_files(answer: str) -> list[str]:
    """Names of files that stand in the text and not in a link. A link can show the name of its own file."""

    def label(found: re.Match[str]) -> str:
        path = unquote(found[2].strip("<>").partition("#")[0])
        return " " if found[1].partition("#")[0].strip("`* ") in (path, path.rpartition("/")[2]) else found[1]

    plain = html.unescape(re.sub(r"\\([_*.\-])", r"\1", answer))
    return list(dict.fromkeys(re.findall(r"[^\s()<>\[\]\"'`|]+\.(?:md|txt|csv|json|xml|pdf)\b", unquote(LINK.sub(label, plain)))))


def parse_units(answer: str) -> tuple[list[Unit], list[str]]:
    """The paragraphs that quote or cite something, and every sentence of the answer without a quotation.

    A heading is read like any other text. It belongs to the paragraph below it."""
    paras: list[tuple[list[str], str]] = []  # (headings that quote or cite, text)
    above: list[str] = []
    for chunk in re.split(r"\n\s*\n", answer):
        for is_heading, lines in groupby(chunk.strip().splitlines(), key=lambda line: bool(_HEADING.match(line))):
            if is_heading:
                above += [line for line in lines if LINK.search(line) or _read_quotes(_pin_links(line)[0])]
            elif text := "\n".join(lines).strip():
                paras.append((above, text))
                above = []
    if above:
        paras.append((above, ""))
    units: list[Unit] = []
    bare: list[str] = []
    while paras:
        above, text = paras.pop(0)
        # The source of a block quotation often stands in the next paragraph.
        if text and all(line.lstrip().startswith(">") for line in text.splitlines()) and not _pin_links(text)[1] and paras and not paras[0][0] and _pin_links(paras[0][1])[1]:
            text += "\n\n" + paras.pop(0)[1]
        unit = Unit("\n".join([*above, text]))
        for zone in (*above, text):
            unit.add(zone)
        if unit.links or unit.quotes:
            units.append(unit)
        bare += unit.unquoted
    return units, bare
