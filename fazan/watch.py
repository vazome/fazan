"""`fazan watch`: which rules of a list got other words since a day, which were repealed, and which will change by an act that is published already.

One line for each rule that needs reading, and one line of counts for all of them. A rule is counted as the same only when its words were read for
both days and compared, and nothing was found that could make the comparison wrong; whatever stands in the way gets a line of its own. Spanish acts
come whole from the BOE, with every wording of every article, in one request each (`_spain`). EU acts are read in the consolidated text of each day, and
the acts that amend them but are not worked in yet are read too (`_eu`). All others go through `applicable`, as in `fazan compare` (`_elsewhere`)."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, wait
import copy
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import sys
from typing import Any, Callable, Iterable, Sequence

from lxml import etree

from fazan import _http, _law, article as article_names, audit, boe, boe_applicable, cited, eu, eu_amending, eu_articles, kit, law, passages
from fazan._http import EXIT_NOT_FOUND, EXIT_OK, EXIT_UPSTREAM, EXIT_USAGE, die
from fazan._law import FRESH_S, _iso_date
from fazan.act import EU_IN_BOE, EU_NUMBER, PLACES, recognise
from fazan.passages import BOE_NOTE, is_note
from fazan.quotes import flat

TOOL = "fazan"
MOST = 200  # characters of differing words shown for one rule
CHANGED = 1  # the exit code when a rule needs reading
LATE = 45 * 24 * 3600  # seconds: a judgment stands in the gazette some weeks after its day
OLD = 100000  # ten years, for YYYYMMDD: no part of an older amendment is expected to start yet
STEPS = 8  # consolidated texts of an EU act between the two days that are read to find the day of a change

# What was found on a rule, the most important first, and how the last line counts it.
STATES = {
    "not read": "not read",
    "missing": "not found in its act",
    "repealed": "repealed",
    "changed": "changed",
    "elsewhere": "changed in another paragraph",
    "coming": "will change",
    "partly": "not yet applied in full",
    "look": "not certain",
    "new version": "the same words in a new version",
    "same": "the same words",
}


@dataclass(frozen=True)
class Rule:
    """A line of the register."""

    typed: str
    act: str = ""
    article: str = ""
    source: str = ""  # the subcommand of `fazan law`
    fault: str = ""  # why it cannot be asked for

    @property
    def name(self) -> str:
        return f"{self.act} {self.article}".strip() if self.act else self.typed

    @property
    def in_words(self) -> str:
        """The line as it was typed, when it names its act in words: the reader looks for that line and not for a number."""
        return self.typed if self.act and re.search(r"[^\W\d_]{2,}", self.typed) and not recognise(self.typed.split()[0]) and self.act.lower() not in self.typed.lower() else ""


@dataclass
class Found:
    """What has to be told about a rule. Without a call of `tell` it is the same."""

    rule: Rule
    state: str = "same"
    said: list[str] = field(default_factory=list)
    changes: list[dict[str, Any]] = field(default_factory=list)  # for --json: the day, the act and the words of each change
    code: int = EXIT_OK

    def tell(self, state: str, said: str, *, first: bool = False) -> None:
        ranks = list(STATES)
        if ranks.index(state) < ranks.index(self.state):
            self.state = state
        if said not in self.said:
            self.said.insert(0 if first else len(self.said), said)

    def fail(self, why: str, code: int, state: str = "not read") -> Found:
        self.tell(state, why)
        self.code = code
        return self


@dataclass(frozen=True)
class Wording:
    """The words of an article from a day on."""

    day: str  # YYYYMMDD, "" when it is not known
    by: str
    lines: tuple[str, ...]
    gone: bool = False
    note: str = ""


# ---------------- the register ----------------


def resolve_name(name: str) -> str | None:
    """The number of an act by its common short name, such as LAU or Ley de Arrendamientos Urbanos. None: not known."""
    names = cited.short_names()
    return names.get(name) or {cited.plain(n): number for n, number in names.items() if " " in n}.get(cited.plain(name))


def _as_cited(line: str) -> list[Rule]:
    """The rules of a line that names its act as people write it: "Ley 39/2015, del Procedimiento Administrativo Común, art. 21", "GDPR, Article 30(5)"."""
    out = []
    for c in cited.laws(line):
        if not c.act or not c.article:
            continue
        number, why = (c.act.id, "") if c.act.id else audit.number_of(c.act, line, law.run)
        known = recognise(number) if number else None
        if not known:
            out.append(Rule(line, fault=why or f"{c.act.words!r} is not the number of a law Fazan knows"))
        else:
            out.append(Rule(line, known.id, c.article + (f"({c.paragraph})" if c.paragraph and known.source != "boe" else f".{c.paragraph}" if c.paragraph else ""), known.source))
    return out


_LATIN = "|".join(_law.LATIN)
_ROMAN = re.compile(r"[IVXLCDM]+")
_NO_NAME = re.compile(r"(?:art|sec|sch|para|ann?ex|disp|trans|final|adic|derog|dt|df|da|dd|§)", re.I)


def _act(word: str) -> tuple[Rule | None, str]:
    """(the act that a word names, without an article; the article that an address names). A rule with a fault when it is known but cannot be watched."""
    number, *inside = kit._spelled(word)
    if EU_IN_BOE.fullmatch(number):
        return Rule(word, fault=f"{number} {EU_NUMBER}"), ""
    if not (known := recognise(number)):
        return None, ""
    if "applicable" not in known.commands:
        return Rule(word, fault=f"{word} is not an act as it was published: give its number, such as 32016R0679 for 02016R0679-20160504"), ""
    provision = known.provision if known.source not in ("boe", "eu") else ""
    return Rule(word, known.id + provision, "", known.source), inside[0] if inside else ""


def _named(name: str) -> Rule:
    if number := resolve_name(name):
        rule, _ = _act(number)
        if rule:
            return rule
    return Rule(name, fault=f"{name!r} is not the number of a law Fazan knows. `fazan search WORDS` finds it (--eu, or --in COUNTRY); examples: BOE-A-1994-26003, 32016R0679, ukpga/2015/15")


def _with(act: Rule, articles: Iterable[str], typed: str) -> list[Rule]:
    """One rule for each article of an act."""
    if act.fault:
        return [Rule(typed, fault=act.fault)]
    asked = [a for a in articles if a]
    if not asked:
        inside = (known := recognise(act.act)) and known.provision
        return [Rule(typed, act.act, "", act.source, "" if inside else f"name an article of {act.act}: a whole act is not watched")]
    return [Rule(typed, act.act, a, act.source) for a in asked]


def _line(line: str) -> list[Rule]:
    """The rules of one line: an act in any form, which can have spaces, then its article."""
    words = line.split()
    for n in range(1, len(words) + 1):  # the shortest: "kr/근로기준법 60" as a whole would be a name too
        act, inside = _act(" ".join(words[:n]))
        if act:
            rest = " ".join(words[n:])
            return _with(act, [inside] if inside and not rest else article_names.split(rest, act.source), line)
    if found := _as_cited(line):
        return found
    for n in range(len(words) - 1, 0, -1):
        if resolve_name(" ".join(words[:n])):
            act = _named(" ".join(words[:n]))
            return _with(act, article_names.split(" ".join(words[n:]), act.source), line)
    name = re.split(r"\s+(?=\S*\d)", line, maxsplit=1)[0]
    return [Rule(line, fault=_named(name).fault)]


def read_register(text: str) -> list[Rule]:
    out: list[Rule] = []
    for line in text.splitlines():
        line = " ".join(re.sub(r"(?:^|\s)#.*", "", line.removeprefix("\ufeff")).split())  # not the # in an address
        out += _line(line) if line else []
    return out


def read_words(words: Sequence[str]) -> list[Rule]:
    """The rules given as in `fazan compare`: LAW ARTICLE ARTICLE LAW ARTICLE."""
    groups: list[tuple[Rule, list[str], list[str]]] = []
    for at, word in enumerate(words):
        act, inside = _act(word)
        follows = words[at + 1] if at + 1 < len(words) else ""
        a_name = re.match(r"[^\W\d_]{2,}", word) and not _NO_NAME.match(word) and not _ROMAN.fullmatch(word.partition(".")[0]) and not re.search(r"\d", word) and re.match(r"\d|art", follows, re.I)
        if act is None and (not groups or a_name or resolve_name(word)):  # an unknown name behind another act must not give its articles to that act
            act = _named(word)
        if act:
            groups.append((act, [inside] if inside else [], [word]))
        else:
            groups[-1][1].extend(article_names.split(word, groups[-1][0].source))
            groups[-1][2].append(word)
    return [rule for act, articles, typed in groups for rule in _with(act, articles, " ".join(typed))]


def _asked(words: Sequence[str]) -> list[Rule]:
    out: list[Rule] = []
    loose: list[str] = []
    for word in words:
        if word == "-":
            out += read_register(sys.stdin.read())
        elif not recognise(word) and len(word) < 250 and Path(word).is_file():
            try:
                out += read_register(Path(word).read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                die(f"{word} cannot be read as text: {exc}", EXIT_USAGE, tool=TOOL)
        elif not recognise(word) and re.search(r"\.(?:txt|md|csv|lst|reg)$", word):
            die(f"there is no file {word}", EXIT_USAGE, tool=TOOL)
        else:
            loose.append(word)
    out += read_words(loose)
    if not out:
        die("no rule to watch: one on each line, its act and its article, such as `BOE-A-1994-26003 9`", EXIT_USAGE, tool=TOOL)
    return out


# ---------------- the words ----------------


_NOTE_MARK = re.compile(r"\(\s*\n\s*(?:\*|\*?\d+)\s*\n\s*\)|\( \* \)")
_TOKEN = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]|\w+|[^\w\s]")


def _plain(lines: Iterable[str]) -> str:
    """Words as they are compared: without the marks of a consolidated text and the numbers of its footnotes, which each edition counts anew."""
    return flat(_NOTE_MARK.sub(" ", "\n".join(lines)))


def same_words(a: Iterable[str], b: Iterable[str]) -> bool:
    return _TOKEN.findall(_plain(a)) == _TOKEN.findall(_plain(b))


def _pairs(old: str, new: str) -> list[tuple[str, str]]:
    """The places where two texts differ: (words that went, words that came)."""
    a, b = ([(m[0], *m.span()) for m in _TOKEN.finditer(text)] for text in (old, new))
    blocks: list[list[int]] = []
    for op, i, j, k, m in SequenceMatcher(None, [w for w, *_ in a], [w for w, *_ in b], autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if blocks and i - blocks[-1][1] <= 1 and k - blocks[-1][3] <= 1:  # one phrase, not two with a word between them
            blocks[-1][1], blocks[-1][3] = j, m
        else:
            blocks.append([i, j, k, m])
    out = []
    for i, j, k, m in blocks:
        if any(x[0].isdigit() for x in [*a[i:j], *b[k:m]]) and j - i <= 2 and m - k <= 3 and j < len(a) and m < len(b):
            j, m = j + 1, m + 1  # a number says little without the word behind it
        out.append((old[a[i][1] : a[j - 1][2]] if j > i else "", new[b[k][1] : b[m - 1][2]] if m > k else ""))
    return out


def differences(old: Sequence[str], new: Sequence[str]) -> list[tuple[str, str]]:
    """Line by line first: whole articles of a hundred lines are compared, and most lines are equal."""
    a, b = ([line for line in _unfold(lines) if line] for lines in (old, new))
    out: list[tuple[str, str]] = []
    for op, i, j, k, m in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            out += _pairs(" ".join(a[i:j]), " ".join(b[k:m]))
    return out or _pairs(" ".join(a), " ".join(b))


def _unfold(lines: Sequence[str]) -> list[str]:
    return [flat(line) for line in _NOTE_MARK.sub(" ", "\n".join(lines)).split("\n")]


def _cut(text: str, most: int) -> str:
    return text if len(text) <= most else f"{text[:most].rpartition(' ')[0] or text[:most]}..."


def shown(pairs: list[tuple[str, str]], most: int = MOST) -> str:
    """The differing words on one short line, those with a number first: a limit or a term that moved is what a reader looks for."""
    ranked = sorted(pairs, key=lambda p: not re.search(r"\d", p[0] + p[1]))
    each = max(60, most // (2 * min(len(ranked), 2)))
    out: list[str] = []
    for old, new in ranked:
        said = " ".join(f'{sign}"{_cut(text, each)}"' for sign, text in (("-", old), ("+", new)) if text)
        if out and sum(len(x) + 3 for x in out) + len(said) > most:
            break
        out.append(said)
    left = len(ranked) - len(out)
    return " ; ".join(out) + (f" ; and {left} more place{'s' * (left > 1)}" if left else "")


# ---------------- paragraphs ----------------


_STYLES = tuple(map(re.compile, (
    rf"(\d+(?:[a-z]{{1,2}}| (?:{_LATIN}))?)\.(?:[ºª]?(?:\s|$))",  # 5. and 5.º, as the paragraphs of an article
    r"\((\d+[a-zA-Z]*)\)",  # (5)
    r"(\d+)[.]?[ºª°]",
    r"([a-zñ]{1,2})\)",
    r"\(([a-z]{1,4})\)",
)))
_COUNTED = dict(zip("uno dos tres cuatro cinco seis siete ocho nueve diez once doce".split(), map(str, range(1, 13))))


def split_paragraph(asked: str) -> list[tuple[str, tuple[str, ...]]]:
    """The ways to read an article with a paragraph, the plainest first: 9.1 can be an article of this number, or paragraph 1 of article 9."""
    asked = re.sub(rf"(?<=\d)[.\s]+(?=(?:{_LATIN})\b)", " ", asked.strip(), flags=re.I)
    ways: list[tuple[str, tuple[str, ...]]] = [(asked, ())]
    if m := re.match(r"(.*?\w)\s?((?:\(\w{1,5}\)[.\s]?)+(?:\w\)?)?)$", asked):  # 30(5), 30(5)(a), 30(5).a
        ways.append((m[1], tuple(x.lower() for x in re.findall(r"\w+", m[2]))))
    if m := re.match(rf"((?:art\S*\s+)?\d+(?:\s(?:{_LATIN}))*)\s?[.,]\s?(\d+(?:[.\s]+\w{{1,2}}\)?)*)[ºª]?$", asked, re.I):  # 9.1, 9.1.a), 31 bis.2
        ways.append((m[1], tuple(x.lower() for x in re.findall(r"\w+", m[2]))))
    return ways


def _labels(lines: Sequence[str], style: re.Pattern[str], first: int, last: int) -> list[tuple[str, int]]:
    found = []
    for i in range(first, last):
        text = flat(lines[i]).lstrip("'\"")
        counted = re.match(r"(\w+)\.\s", text) if style is _STYLES[0] else None
        if m := style.match(text):
            found.append((m[1].lower(), i))
        elif counted and counted[1].lower() in _COUNTED:
            found.append((_COUNTED[counted[1].lower()], i))
    return found


def paragraph(lines: Sequence[str], labels: Sequence[str]) -> tuple[int, int] | list[str] | None:
    """(first line, line after the last) of a paragraph, or a point in it. A list: the labels that are there instead. None: it cannot be told apart."""
    first, last = 1 if len(lines) > 1 else 0, len(lines)
    inline = flat(lines[0]) if lines else ""
    if _STYLES[0].match(inline) and not re.match(r"\d+\. \W*$", inline):
        first = 0
    styles: Sequence[re.Pattern[str]] = _STYLES
    if labels and labels[0][:1].isdigit():  # the paragraphs are counted as the first number is written: "2." below "(2)" is a point of it
        begins = [(found[0][1], n) for n, style in enumerate(_STYLES) if (found := _labels(lines, style, first, last)) and found[0][0][:1].isdigit()]
        styles = [_STYLES[min(begins)[1]]] if begins else _STYLES
    for label in labels:
        others: list[str] = []
        for style in styles:
            found = _labels(lines, style, first, last)
            mine = [i for name, i in found if name == label]
            if len(mine) == 1:
                first, last = mine[0], next((i for _, i in found if i > mine[0]), last)
                break
            if mine:
                return None  # two lists with this number
            if found and label.isdigit() == found[0][0][:1].isdigit() and not others:
                others = [name for name, _ in found]
        else:
            return others or None
        styles = _STYLES
    return first, last


_TITLE = re.compile(rf"^(?:Art[ií]culos?|Articles?|Disposici[oó]n \w+|Art\.)\s+\w+(?:\s(?:{_LATIN}|\w+[ao]))?\s?[.:º-]*\s*", re.I)
_GONE = re.compile(r"\W*(?:derogad[oa]s?|suprimid[oa]s?|sin contenido|anulad[oa]s?|sin efecto|deleted|repealed)\b(?: (?:por|by)\b.*)?\W*", re.I)


def _says_gone(lines: Sequence[str]) -> bool:
    """Whether nothing is left of a provision but the word that it was repealed, or the dashes an EU text has in its place."""
    left = [line for line in _unfold(lines) if line]
    if left and _TITLE.match(left[0]):  # "Artículo 9. Plazo. (Derogado)", or the title alone
        named = re.sub(r"^.{0,100}[.:]\s+(?=\W*\w+(?: \w+)?\W*$)", "", _TITLE.sub("", left[0]))
        left = [named, *left[1:]] if _GONE.fullmatch(named) else left[1:] or [named]
    left = [words for line in left if re.search(r"\w", words := re.sub(r"^\(?\w{1,4}[.)ºª]+\s*", "", line))]
    return all(len(line) < 160 and _GONE.fullmatch(line) for line in left)


# ---------------- what is told ----------------


def _when(day: str) -> str:
    return _iso_date(day) if day else "on a day that is not known"


def _by(wording: Wording) -> str:
    return _when(wording.day) + (f" by {wording.by}" if wording.by else "") + (f" ({wording.note})" if wording.note else "")


def _place(labels: Sequence[str]) -> str:
    return "paragraph " + labels[0] + "".join(f"({x})" for x in labels[1:])


def _compared(labels: Sequence[str], old: Sequence[str], new: Sequence[str]) -> tuple[str, str, list[tuple[str, str]]]:
    """(whether the change is in the paragraph asked for: "", "elsewhere" or "unknown"; what to say of the place; the words)."""
    whole = differences(old, new)
    if not labels:
        return "", "", whole
    a, b = paragraph(old, labels), paragraph(new, labels)
    if not isinstance(a, tuple) and not isinstance(b, tuple):
        return "unknown", f"whether in {_place(labels)} could not be told; ", whole
    before, after = (list(lines[slice(*at)]) if isinstance(at, tuple) else [] for lines, at in ((old, a), (new, b)))
    if same_words(before, after):
        return "elsewhere", f"elsewhere in the article, {_place(labels)} has the same words; ", whole
    inside = differences(before, after)
    return "", f"in {_place(labels)}{' and elsewhere' if len(whole) > len(inside) else ''}: ", inside


def judge(found: Found, labels: Sequence[str], then: Wording | None, steps: Sequence[Wording], coming: Sequence[Wording], since: str) -> None:
    """Tell what the wordings of an article say: the one of the first day, those that began after it, and those that begin after today."""
    now, moved, renewed = then, [], []
    for step in steps:
        if now is None or step.gone != now.gone or not same_words(now.lines, step.lines):
            moved.append(step)
        else:
            renewed.append(step)
        now = step
    if now is None:
        first = coming[0] if coming else None
        if first is None:
            found.fail("NO WORDS of it were in force on either day", EXIT_NOT_FOUND)
            return
        found.tell("coming", f"NOT YET IN FORCE, starts {_by(first)}")
        found.changes.append({"state": "coming", "day": _iso_date(first.day), "by": first.by, "words": [["", _cut(" ".join(first.lines), 500)]]})
        return
    part = paragraph(now.lines, labels) if labels and not now.gone else None
    ended = now.gone or _says_gone(now.lines)
    if ended or isinstance(part, tuple) and _says_gone(now.lines[slice(*part)]):
        what = "" if ended else f"{_place(labels)} is "
        before = then is not None and (then.gone or _says_gone(then.lines) or not ended and isinstance(was := paragraph(then.lines, labels), tuple) and _says_gone(then.lines[slice(*was)]))
        last = next((s for s in moved if s.gone or _says_gone(s.lines)), now) if ended else (moved or [now])[-1]
        found.tell("repealed", f"{what}REPEALED already on {_iso_date(since)}" + (f", since {_by(now)}" if ended and now.day else "") if before else f"{what}REPEALED {_by(last)}")
        found.changes.append({"state": "repealed", "day": _iso_date(last.day), "by": last.by, "words": []})
    elif isinstance(part, list):
        found.fail(f"NO {_place(labels).upper()} in this article today; it has {', '.join(part[:12])}", EXIT_NOT_FOUND, "missing")
    if moved and not ended and found.state != "repealed":
        days = ", ".join(map(_by, moved))
        if then is None:
            found.tell("changed", f"NEW, in force since {days}")
            words = [("", _cut(" ".join(now.lines), 500))]
        elif same_words(then.lines, now.lines):
            found.tell("changed", f"CHANGED {days}: today it has the words of {_iso_date(since)} again")
            words = differences(then.lines, moved[0].lines)
        else:
            where, said, words = _compared(labels, then.lines, now.lines)
            found.tell("elsewhere" if where == "elsewhere" else "changed", f"CHANGED {days}: {said}{shown(words)}")
        found.changes.append({"state": "changed", "day": _iso_date(moved[-1].day), "by": moved[-1].by, "words": [list(w) for w in words]})
    if renewed and not moved and found.state == "same":
        found.tell("new version", f"SAME WORDS in a new version of {', '.join(map(_by, renewed))}")
    for step in coming:
        if step.gone or _says_gone(step.lines):
            if not ended:
                found.tell("coming", f"WILL BE REPEALED {_by(step)}")
                found.changes.append({"state": "coming", "day": _iso_date(step.day), "by": step.by, "words": []})
        elif not same_words(now.lines, step.lines):
            _, said, words = _compared(labels, now.lines, step.lines)
            found.tell("coming", f"WILL CHANGE {_by(step)}: {said}{shown(words)}")
            found.changes.append({"state": "coming", "day": _iso_date(step.day), "by": step.by, "words": [list(w) for w in words]})
        now, ended = step, step.gone


# ---------------- Spain ----------------


_EFFECT = re.compile(rf"(?:\befectos\b|\ben vigor\b|\baplica\w*|\baplicable\w*|\baplicación\b)[^.]{{0,80}}?({_law.DAY})", re.I)
_LATER_CHANGE = re.compile(r"DEROGA|MODIFICA|SUPRIME|AÑADE|SUSTITUYE|SIN EFECTO|SUSPENDE|PRORROGA|ACTUALIZA|DECLARA", re.I)
_NAMES_A_PLACE = re.compile(r"\barts?\b|art[ií]culos?|disposici|anexo|t[ií]tulo|cap[ií]tulo|secci|apartado|preámbulo", re.I)


class _Block:
    """One article of a Spanish act with all its wordings."""

    def __init__(self, block: Any, act_versions: list[tuple[str, str]]) -> None:
        self.block, self.act_versions = block, act_versions
        self.versions = block.xpath("./*[local-name()='version']")
        self.dated = any(v.get("fecha_vigencia") for v in self.versions)

    def on(self, day: str, known: str = "9") -> tuple[Wording | None, str]:
        """(the wording in force on a day by what was published up to `known`, the text with its marks and the notes of the BOE)"""
        held = copy.deepcopy(self.block)
        for v in held.xpath("./*[local-name()='version']"):
            if (v.get("fecha_publicacion") or "") > known or self.dated and not v.get("fecha_vigencia"):
                held.remove(v)
        if self.versions and not held.xpath("./*[local-name()='version']"):
            return None, ""
        text, counts = boe._extract_boe_xml(etree.tostring(held), as_of=day, show_removed=True, act_versions=self.act_versions)
        if not counts["included"]:
            return None, ""
        lines = tuple(line for line in text.splitlines() if line.strip() and not line.startswith("#") and not is_note(line))
        began, by = re.search(r"vigente desde (\d{8})", text), re.search(r"\bnorma (BOE-[A-Z]-\d{4}-\d+|[A-Z]{2,8}-[a-zA-Z]-\d{4}-\d+)", text)
        gone = bool(counts["removed"])
        removed = boe._boe_removed_from(self.block, self.versions, self.act_versions) if gone else None
        return Wording(removed[1] if removed else began[1] if began else "", "" if gone else by[1] if by else "", lines, gone), text

    def starts(self) -> set[str]:
        """Every day on which a wording begins or the article ends."""
        ended = boe._boe_removed_from(self.block, self.versions, self.act_versions) or ()
        return {d for d in [*(v.get("fecha_vigencia") for v in self.versions), *ended] if d}

    def began(self, day: str) -> Wording | None:
        """The wording that begins on this day, with every act that wrote it."""
        wording, _ = self.on(day)
        by = list(dict.fromkeys(v.get("id_norma") for v in self.versions if v.get("fecha_vigencia") == day and v.get("id_norma")))
        return wording and Wording(day, " and ".join(by), wording.lines, wording.gone)

    def printed_before(self, since: str, today: str) -> list[tuple[str, str]]:
        """(day, act) of each change that began in the period, and whose words the BOE had printed already, inside a wording published later that began earlier."""
        out = []
        for v in self.versions:
            day = v.get("fecha_vigencia") or ""
            if since < day <= today and any(
                (v.get("fecha_publicacion") or "") < (w.get("fecha_publicacion") or "") and "" < (w.get("fecha_vigencia") or "") < day for w in self.versions
            ):
                out.append((day, v.get("id_norma") or ""))
        return out

    def undated(self, today: str) -> list[Wording]:
        """Newer wordings for which the BOE gives no day."""
        newest = max((v.get("fecha_publicacion") or "" for v in self.versions if "" < (v.get("fecha_vigencia") or "") <= today), default="")
        out = []
        for v in self.versions:
            if self.dated and not v.get("fecha_vigencia") and (v.get("fecha_publicacion") or "") > newest:
                one = copy.deepcopy(v)
                one.set("fecha_vigencia", "19000101")
                alone = etree.Element("bloque", id="x")
                alone.append(one)
                text, _ = boe._extract_boe_xml(etree.tostring(alone), act_versions=[])
                out.append(Wording("", v.get("id_norma") or "", tuple(line for line in text.splitlines() if line.strip() and not line.startswith("#") and not is_note(line)), note=f"published {_iso_date(v.get('fecha_publicacion') or '')}"))
        return out


def _year(boe_id: str) -> str:
    return (re.findall(r"-(\d{4})-\d+$", boe_id) or ["9999"])[0]


def _newer(boe_id: str, note: str, since: str) -> bool:
    """Whether a judgment can have been published after the day: the number of a document has only its year, and the note the day of the judgment."""
    if _year(boe_id) != since[:4]:
        return _year(boe_id) > since[:4]
    told = [f"{y}{_law.MONTHS[m.lower()]:02d}{int(d):02d}" for y, d, m in re.findall(rf"\d/(\d{{4}}), de (\d{{1,2}}) de ({'|'.join(_law.MONTHS)})\b", note, re.I)]
    told = [d for d in [*told, *_law.dates_in(note)] if d[:4] == since[:4]]
    return not told or (date.fromisoformat(since) - date.fromisoformat(max(told))).total_seconds() <= LATE


def _spanish_notes(found: Found, block: _Block, then: str, now: str, since: str, today: str) -> None:
    """What the editors of the BOE say of a wording that its dates do not: words a court annulled stay printed, and a change can start later than the act that made it."""
    for p in passages.read(now):
        for ref, note in p.court_notes.items():
            if _newer(ref if ref.startswith("BOE-") else "", note, since) if ref.startswith("BOE-") else f"/{since[:4]}" in ref or not re.search(r"/\d{4}$", ref):
                found.tell("changed", f"COURT RULING {ref if ref.startswith('BOE-') else ''}: {_cut(note, 130)} The BOE still prints the words".replace("  ", " "))
    begins = re.search(r"vigente desde (\d{8})", now)
    for line in now.splitlines():
        if not line.startswith(BOE_NOTE):
            continue
        said = re.split(r"Redacción anterior|Se deja sin efecto", line.removeprefix(BOE_NOTE))[0]
        for m in _EFFECT.finditer(said):
            day = _law.dates_in(m[1])[0]
            if day > today:
                found.tell("partly", f"NOT YET APPLIED IN FULL, a part starts {_iso_date(day)}. The BOE says: {_cut(said, 110)}")
            elif since < day and begins and begins[1] <= since:
                found.tell("changed", f"APPLIES since {_iso_date(day)}, in words of {_iso_date(begins[1])}. The BOE says: {_cut(said, 110)}")
    for note, starts in boe_applicable.told_later(now, today):
        if not starts:
            found.tell("partly", f"NOT YET APPLIED IN FULL, a part starts on a condition. The BOE says: {_cut(note, 130)}")
    for mark in re.findall(r"CHECK: [^;\]]+", now):
        found.tell("look", f"NOT CERTAIN, the BOE's dates: {mark.removeprefix('CHECK: ')}")
    if then and block.block.xpath(".//*[local-name()='img']") and re.search(r"vigente desde \d+", then) and re.search(r"vigente desde \d+", then)[0] != re.search(r"vigente desde \d+|$", now)[0]:
        found.tell("look", "NOT CERTAIN: it holds a picture, such as a table or a formula, which is not compared")


def _later_acts(root: Any) -> list[tuple[str, str, str]]:
    """(number, label, words) of every later act and judgment that the BOE lists for an act."""
    return [
        ((r.findtext("{*}id_norma") or "").strip(), (r.findtext("{*}relacion") or "").strip(), " ".join((r.findtext("{*}texto") or "").split()))
        for r in root.xpath("//*[local-name()='posteriores']/*[local-name()='posterior']")
    ]


def _listed_later(found: list[tuple[Found, str, str]], later: list[tuple[str, str, str]], worked_in: set[str], since: str, today: str, behind: str) -> None:
    """What the list of later acts says that the wordings do not show: corrections of errors, which the BOE works into the words without a new version,
    judgments, and acts that it has not worked in yet. found: each rule, the title of its article and the text of today. behind: the state of a text that lags."""
    for number, label, words in later:
        said = f"{label} {words}"
        if number in worked_in or _year(number) < since[:4] or words.startswith("la relación"):  # the end of another rule that only stood beside this act
            continue
        if re.search(r"CORRE(?:CCI|G|IG)|CORRIGE", label, re.I):
            days = _law.dates_in(words.rpartition("BOE núm")[2])
            if days and not since < days[-1] <= today:
                continue
            corrected = kit._LAW_NUMBER.findall(words.partition("en BOE")[0])
            for one, title, text in found:
                if boe_applicable._naming(title)(words) or not _NAMES_A_PLACE.search(words) and (not corrected or any(re.search(rf"(?<!\d){re.escape(n)}(?!\d)", text) for n in corrected)):
                    one.tell("look", f"CORRECTION OF ERRORS {_when(days[-1]) if days else ''} ({number}), worked into the words without a mark: {_cut(said, 120)}")
            continue
        court = bool(boe_applicable._COURT_LABEL.search(label))
        if not (boe_applicable._LIMITS.search(words) if court else _LATER_CHANGE.search(label)) or court and not _newer(number, words, since):
            continue
        for one, title, text in found:
            named = boe_applicable._naming(title)(words)
            if (named or not _NAMES_A_PLACE.search(words) or behind) and number not in text:
                one.tell("look", f"NOT CERTAIN: the BOE lists {number} and shows no wording of it: {_cut(said, 130)}")
    if behind:
        for one, *_ in found:
            one.tell("look", f"NOT CERTAIN: the BOE marks its text of this act as out of date ({behind})")


def _spain(act: str, rules: list[Rule], since: str, today: str, out: Path) -> list[Found]:
    body, url, read_at = boe._boe_get(f"/legislacion-consolidada/id/{act}", "application/xml", ttl_s=FRESH_S, allow_404=True)
    if body is None:  # not consolidated: each rule is compared as it was published, with the later acts that the BOE lists
        return [_elsewhere(rule, since, today, out) for rule in rules]
    try:
        root = etree.fromstring(body)
    except etree.XMLSyntaxError as exc:
        die(f"BOE did not return valid XML: {exc}", EXIT_UPSTREAM, tool="law")
    meta = {etree.QName(e).localname: (e.text or "").strip() for e in root.xpath("//*[local-name()='metadatos']/*")}
    blocks = {b.get("id"): b for b in root.xpath("//*[local-name()='texto']/*[local-name()='bloque']")}
    if not blocks or meta.get("identificador") != act:
        die(f"BOE answered without the text of {act}", EXIT_UPSTREAM, tool="law")
    versions = boe._boe_versions(root)
    note, ended_in_part = boe.opening_note(root)
    index = [{"id": i, "titulo": b.get("titulo") or ""} for i, b in blocks.items()]
    ends = min((d for d in (meta.get("fecha_derogacion"), meta.get("fecha_anulacion")) if d), default="")
    save = argparse.Namespace(id=act, out=str(out), all_versions=False)

    def keep(block: _Block, day: str) -> None:
        held = str(block.block.get("id"))
        _http.call_command(
            ["law", "boe", "text", act, "--block", held, "--as-of", day],
            lambda: boe.save_wording(save, meta, etree.tostring(block.block), root, url, read_at, as_of=day, block_id=held),
        )

    out_of: list[Found] = []
    read: list[tuple[Found, str, str]] = []
    for rule in rules:
        found = Found(rule)
        out_of.append(found)
        chosen, labels = _article(index, rule.article, act, found)
        if chosen is None:
            continue
        block = _Block(blocks[chosen["id"]], versions)
        keep(block, today)
        (before, _), (state, told) = (boe._boe_act_status(meta, day, note, ended_in_part, str(chosen["id"])) for day in (since, today))
        if state == "not_in_force":
            found.tell("repealed", f"THE WHOLE ACT IS REPEALED{' already' if before == state else ''}{f', since {_iso_date(ends or ended_in_part)}' if ends or ended_in_part else ''}")
            continue
        ended = boe._boe_removed_from(block.block, block.versions, versions)
        if ended and "" < ended[0] <= today < ended[1]:  # the BOE gives the day on which an act that removes it was published, and not from when
            found.tell("repealed", f"REPEALED by an act published {_iso_date(ended[0])}; the BOE does not say from which day: read that act")
            keep(block, since)
            continue
        then, text_then = block.on(since, since)
        now, text = block.on(today)
        steps: list[Wording] = []
        late = [v for v in block.versions if "" < (v.get("fecha_vigencia") or "") <= since < (v.get("fecha_publicacion") or "")]
        if late and (back := block.on(since)[0]):
            published = max(v.get("fecha_publicacion") for v in late)
            steps.append(Wording(back.day, back.by, back.lines, back.gone, f"published {_iso_date(published)}, with effect back to this day"))
        steps += [w for day in sorted(block.starts()) if since < day <= today and (w := block.began(day))]
        if now and (not steps or not same_words(steps[-1].lines, now.lines)) and (then is None or not same_words(then.lines, now.lines) or then.gone != now.gone):
            steps.append(now)  # whatever the days say, the words of today count
        coming = [w for day in sorted(block.starts()) if day > today and (w := block.began(day))] + block.undated(today)
        judge(found, labels, then, steps, coming, since)
        if early := [(day, by) for day, by in block.printed_before(since, today) if found.state != "repealed" and not any(c.get("day") == _iso_date(day) for c in found.changes)]:
            found.said = [said for said in found.said if not said.startswith("SAME WORDS")]
            found.tell("changed", f"CHANGED {', '.join(f'{_iso_date(day)} by {by}' for day, by in early)}, in words that the BOE had printed before that day")
        if found.state in ("changed", "elsewhere", "repealed") and then:
            keep(block, since)
        for step in coming:
            if step.day:
                keep(block, step.day)
        if state == "not_yet_in_force":
            found.tell("coming", told)
        elif state == "unknown":
            found.tell("look", f"NOT CERTAIN: {_cut(told.removeprefix('CHECK: '), 160)}")
        elif ends > today:
            found.tell("coming", f"THE WHOLE ACT ENDS {_iso_date(ends)}")
        elif not ends and ended_in_part > today:
            found.tell("coming", f"THE ACT ENDS {_iso_date(ended_in_part)} but for some provisions: {_cut(note, 160)}")
        if now:
            _spanish_notes(found, block, text_then, text, since, today)
            read.append((found, str(chosen["titulo"]), text))
    lag = meta.get("estado_consolidacion") or ""
    _listed_later(read, _later_acts(root), {v.get("id_norma") for v in root.xpath("//*[local-name()='version']")}, since, today, "" if lag == "Finalizado" else lag or "no state given")
    return out_of


def _article(index: list[dict[str, Any]], asked: str, act: str, found: Found) -> tuple[dict[str, Any] | None, tuple[str, ...]]:
    """(the article in the list of the act, the paragraph asked for). None when there is none, which is told."""
    errors = []
    for name, labels in split_paragraph(asked):
        chosen: list[dict[str, Any]] = []
        call = _http.call_command([], lambda name=name: chosen.extend(boe._resolve_boe_articles(index, name, act)))
        if chosen:
            return chosen[0], labels
        errors.append((name, call))
    name, call = errors[-1]
    if call.code not in (EXIT_NOT_FOUND, EXIT_USAGE):
        found.fail(_reason(call.error), call.code)
    elif "Ambiguous" in call.error:
        found.fail(f"more than one provision has this name: {call.error.partition('Matches: ')[2]}", EXIT_USAGE)
    else:
        near = article_names.close(name, [article_names.Named(b["titulo"], "", bool(article_names._ON_TIME.search(b["titulo"]))) for b in index if b["titulo"]])
        found.fail(f"NO SUCH ARTICLE; nearest: {', '.join(n.name.strip() for n in near[:4])}", EXIT_NOT_FOUND, "missing")
    return None, ()


def _reason(error: str) -> str:
    return re.sub(r"^\[\w+\] ERROR: ", "", error)


# ---------------- the EU ----------------


@dataclass
class _Catalogue:
    """What CELLAR knows of all acts asked for, from a few questions for all of them together."""

    later: dict[str, dict[str, dict[str, Any]]]  # act -> each act that amends or repeals it -> {"repeals": bool, "days": {YYYYMMDD}}
    ends: dict[str, list[str]]  # act -> each last day of validity that is set, of the whole act or of a part (YYYY-MM-DD)


def _ask_catalogue(acts: list[str]) -> _Catalogue:
    eu._eu_ask_for_all(acts)
    later: dict[str, dict[str, dict[str, Any]]] = {a: {} for a in acts}
    ends: dict[str, list[str]] = {}

    def ask(some: list[str], select: str, where: str) -> list[dict[str, str]]:
        named = f"VALUES ?act {{ {' '.join(map(eu._celex_literal, some))} }} ?w cdm:resource_legal_id_celex ?act ."
        rows = eu._cellar_sparql(f"{eu._SPARQL_PREFIXES}SELECT DISTINCT ?act {select} WHERE {{ {named} {where} }} LIMIT {eu._MOST_ROWS}", ttl_s=FRESH_S)[1]
        if len(rows) < eu._MOST_ROWS:
            return rows
        if len(some) == 1:
            die(f"CELLAR cut off its answer on {some[0]}", EXIT_UPSTREAM, tool="law")
        return [r for one in some for r in ask([one], select, where)]  # perhaps not all: each act by itself

    for i in range(0, len(acts), 100):  # CELLAR cuts off queries of about 8,000 characters
        some = acts[i : i + 100]
        for r in ask(some, "?p ?c ?d ?entry", """VALUES ?p { cdm:resource_legal_repeals_resource_legal cdm:resource_legal_implicitly_repeals_resource_legal cdm:resource_legal_amends_resource_legal }
  ?o ?p ?w ; cdm:resource_legal_id_celex ?c . OPTIONAL { ?o cdm:work_date_document ?d } OPTIONAL { ?o cdm:resource_legal_date_entry-into-force ?entry }"""):
            if "R(" in r["c"]:
                continue
            held = later[r["act"]].setdefault(r["c"], {"repeals": False, "amends": False, "days": set(), "entries": set(), "made_on": r["d"], "made": r["d"][:10].replace("-", "")})
            held["repeals" if "repeals" in r["p"] else "amends"] = True
            held["entries"] |= {r["entry"]} - {""}
            held["days"] |= {r["entry"][:10].replace("-", "")} - {""}
        dates = ask(some, "?doc ?entry ?end", "OPTIONAL { ?w cdm:work_date_document ?doc } OPTIONAL { ?w cdm:resource_legal_date_entry-into-force ?entry } OPTIONAL { ?w cdm:resource_legal_date_end-of-validity ?end }")
        corrected = ask(some, "?c ?d ?l", """?o cdm:resource_legal_corrects_resource_legal ?w ; cdm:resource_legal_id_celex ?c . OPTIONAL { ?o cdm:work_date_document ?d }
  OPTIONAL { ?e cdm:expression_belongs_to_work ?o ; cdm:expression_uses_language ?l . ?m cdm:manifestation_manifests_expression ?e ; cdm:manifestation_type ?t . FILTER(STR(?t) NOT IN ("print", "fmx4", "xml")) }""")
        for act in some:
            own = [{k: v for k, v in r.items() if k != "act"} for r in dates if r["act"] == act]
            _http.run_memo(("dates", act), lambda own=own: own)
            amended = [{"c": c, "d": r["made_on"], "entry": entry} for c, r in later[act].items() if r["amends"] for entry in r["entries"] or [""]]
            _http.run_memo(("amended by, with its days", act), lambda amended=amended: amended)
            ends[act] = sorted({r["end"][:10] for r in own if r["end"] > "1900"})
            fixed: dict[str, tuple[str, set[str]]] = {}
            for r in corrected:
                if r["act"] == act and r["c"].startswith(f"{act}R("):
                    fixed.setdefault(r["c"], (r["d"], set()))[1].update({r["l"].rsplit("/", 1)[-1]} - {""})
            _http.run_memo(("corrigenda", act), lambda fixed=fixed: {c: (d, sorted(langs)) for c, (d, langs) in sorted(fixed.items())})
    return _Catalogue(later, ends)


_LANG = "ENG"  # the orders of an amending act are read in English only


@dataclass
class _Text:
    """The text of an EU act for a day."""

    name: str  # the number of the consolidated text, or of the act
    day: str  # YYYY-MM-DD of the consolidated text, "" for the act as published
    text: str
    act: eu_articles._Act
    worked_in: dict[str, str]  # M1 -> the line that names the amending act

    def article(self, number: str) -> tuple[str, ...] | None:
        """None: not there. Raises LookupError when it cannot be told apart from an article of another act."""
        place = self.act.find(number)
        if place is None:
            return None
        if not place.sure:
            raise LookupError(f"{self.name} also prints articles of another act, and which words are its article {number} is not certain")
        lines = self.act.lines[place.start : place.end]
        for i in range(max(1, len(lines) - 8), len(lines)):  # the heading of the next chapter, which can be an inserted one: CHAPTER IIIa
            if re.fullmatch(r"(?:PART|TITLE|CHAPTER|SECTION)\s+(?:[IVXLC]+|\d+|[A-Z])[a-z]{0,2}", lines[i].strip(), re.I) and not any(re.search(r"[.;:]['’”»]?$", line.strip()) for line in lines[i:]):
                return tuple(lines[:i])
        return tuple(lines)

    def writers(self, number: str) -> set[str]:
        """The acts that wrote the article, by the marks in it and the last one above it: the line that names each of them."""
        place = self.act.find(number)
        if place is None:
            return set()
        above = next((m for line in reversed(self.act.lines[: place.start]) if (m := re.fullmatch(r"▼([A-Z]\d*)", line.strip()))), None)
        marks = {*re.findall(r"[▼►](M\d+)", "\n".join(self.act.lines[place.start : place.end])), *([above[1]] if above else [])}
        return {self.worked_in[m] for m in marks if m in self.worked_in}

    def places(self, number: str) -> list[str]:
        """The title, chapter and section an article stands in."""
        at = self.act.find(number)
        held: dict[str, str] = {}
        for line in self.act.lines[: at.start if at else 0]:
            if m := re.fullmatch(r"(PART|TITLE|CHAPTER|SECTION) ([IVXLC]+[a-z]?|\d+[a-z]?|[A-Z])", line.strip(), re.I):
                kinds = ["part", "title", "chapter", "section"]
                held = {k: v for k, v in held.items() if k in kinds[: kinds.index(m[1].lower())]} | {m[1].lower(): m[2].lower()}
        return [f"{kind} {number}" for kind, number in held.items()]

    def holds(self, celex: str) -> bool:
        """Whether the list of acts worked into this text has this one."""
        return any(_is(celex, line) for line in self.worked_in.values())


def _is(celex: str, line: str) -> bool:
    """Whether a line of the list "Amended by" names this act. Until 2014 a regulation and a directive could have one number."""
    called = {"R": "regulation", "L": "directive", "D": "decision"}.get(celex[5], "")
    return bool(eu_amending._forms(celex).search(line)) and (called in line.lower() or not re.search("regulation|directive|decision", line, re.I))


def _eu_on(celex: str, versions: list[dict[str, str]], iso: str) -> _Text | str:
    """The text of an act on a day, or why there is none."""
    until = eu._eu_versions_until(versions, iso)
    name, day = (until[0]["cons_celex"], until[0]["date"][:10]) if until else (celex, "")
    text = eu._eu_text(name, celex, day, _LANG)
    if text is None and day and eu._eu_amended(celex, day) is False:  # CELLAR lists a first consolidation that only repeats the act, and has no file of it
        name, day = celex, ""
        text = eu._eu_text(celex, celex, "", _LANG)
    if text is None:
        return f"{name} has no English text that can be read"
    act = eu_articles._Act(text)
    first = min((a for a, _ in act.places.values()), default=400)
    return _Text(name, day, text, act, dict(re.findall(r"►(M\d+)\s*\n(.+)", "\n".join(act.lines[:first]))))


def _eu(act: str, rules: list[Rule], since: str, today: str, out: Path, every: list[str]) -> list[Found]:
    asked: list[_Catalogue] = []
    call = _http.run_memo(("watch", tuple(every)), lambda: (_http.call_command([], lambda: asked.append(_ask_catalogue(every))), asked))
    if call[0].code:
        return [Found(rule).fail(_reason(call[0].error), call[0].code) for rule in rules]
    catalogue = call[1][0]
    iso, iso_today = _iso_date(since), _iso_date(today)
    found = {id(rule): Found(rule) for rule in rules}

    def each(state: str, said: str) -> list[Found]:
        for one in found.values():
            one.tell(state, said)
        return list(found.values())

    state, told, made = eu._eu_act_status(act, iso_today)
    if not made:
        return [one.fail("CELLAR, the EU's store of its law, does not know this number", EXIT_NOT_FOUND) for one in found.values()]
    versions = eu._eu_wordings(act, _LANG)
    texts = {"now": _eu_on(act, versions, iso_today), "then": _eu_on(act, versions, iso) if made <= iso else None}
    for held in texts.values():
        if isinstance(held, str):
            return [one.fail(f"{held}, so nothing was compared", EXIT_NOT_FOUND) for one in found.values()]
    now, then = texts["now"], texts["then"]
    _keep_eu(act, iso_today, out)
    later = catalogue.later[act]
    if state == "not_in_force":
        by = [c for c, r in later.items() if r["repeals"] and min(r["days"], default="") <= today]
        already = eu._eu_act_status(act, iso)[0] == state
        return each("repealed", f"THE WHOLE ACT IS REPEALED{' already' if already else ''}: in force until {catalogue.ends[act][-1]}" + (f", by {', '.join(by[:2])}" if by else ""))
    if state == "not_yet_in_force":
        each("coming", f"{told.removesuffix(' (CELLAR)')}")
    elif state == "unknown" and not catalogue.ends[act]:
        each("look", f"NOT CERTAIN: {_cut(told.removeprefix('CHECK: '), 160)}")
    elif made <= iso and eu._eu_act_status(act, iso)[0] == "not_yet_in_force":
        each("changed", "IN FORCE only since a day after " + iso)
    *parts, last = catalogue.ends[act] or [""]
    if iso_today < last < "9999":
        each("coming", f"THE WHOLE ACT ENDS after {last}")
    for day in parts:  # a part of the act, or some countries: what ended before the first day changed nothing since
        if day > iso:
            each("coming" if day > iso_today else "look", f"A PART OF THE ACT {'ENDS' if day > iso_today else 'ENDED'} after {day}, by the catalogue of the EU, which does not say which: read it")
    for c, r in later.items():
        if r["repeals"] and (first := max(r["days"], default="")) > since and not parts and not last < "9999":
            each("coming" if first > today else "look", f"{c} repeals this act or a part of it, in force {_iso_date(first)}: read from when")

    named: dict[int, tuple[str, tuple[str, ...]]] = {}
    for rule in rules:
        named[id(rule)] = _eu_article(rule, now, then)
    between = [v for v in reversed(versions) if iso < (v.get("date") or "")[:10] <= iso_today]
    ahead = [v for v in reversed(versions) if (v.get("date") or "")[:10] > iso_today]
    cache: dict[str, _Text | str] = {}

    def on(day: str) -> _Text | str:
        return cache.setdefault(day, _eu_on(act, versions, day)) if day != iso_today else now

    def wording(text: _Text, number: str, day: str, before: _Text | None) -> Wording | None:
        """The article in a text, with the acts that this text has and the one before it had not."""
        lines = text.article(number)
        held = list(text.worked_in.values())
        new = [line for line in held if before is None or line not in before.worked_in.values()]
        here = text.writers(number)
        # An act can come into a text in stages: then it is no longer new there, but its mark is new in the article.
        wrote = [line for line in new if line in here] or [line for line in held if line in here and before and line not in before.writers(number)] or new
        by = [next((c for c in later if _is(c, line)), _cut(line, 60)) for line in wrote]
        return Wording(day.replace("-", ""), " and ".join(by[:3]), lines or (), gone=lines is None)

    pending = _pending(act, later, now, since, today)
    for one in found.values():
        number, labels = named[id(one.rule)]
        try:
            old, new = then.article(number) if then else None, now.article(number)
            steps: list[Wording] = []
            if then is None or (old is None) != (new is None) or old and new and not same_words(old, new):
                before = then
                for v in between if len(between) <= STEPS else between[-1:]:
                    text = on(v["date"][:10])
                    if isinstance(text, str):
                        continue
                    if (w := wording(text, number, v["date"][:10], before)) and (w.lines or old):
                        steps.append(w)
                    before = text
                if new and (not steps or not same_words(steps[-1].lines, new)):
                    first = min((d.replace("-", "") for d in [made]), default="")
                    steps.append(Wording(first if then is None and not between else "", "", new))
            first_words = Wording((then.day or made).replace("-", ""), "", old) if then and old is not None else None
            orders = _orders(act, number, new, now, pending, today)
            told_by = {x.celex for x, mine, _ in orders if mine and any(o.sure for o in mine)}
            coming, before = [], now
            for v in ahead:
                text = on(v["date"][:10])
                if isinstance(text, str):
                    one.tell("look", f"NOT CERTAIN: a text of {v['date'][:10]} is listed, and {text}")
                    continue
                w = wording(text, number, v["date"][:10], before)
                if w and (w.lines or new) and not (w.by and set(w.by.split(" and ")) <= told_by):  # the orders of these acts tell the day, and a text can hold them later than they apply
                    coming.append(w)
                before = text
            if old is None and new is None and not coming:
                if not told_by:
                    first = eu._eu_text(act, act, "", _LANG)
                    if first and eu_articles._Act(first).find(number):
                        one.tell("repealed", f"REPEALED already on {iso}: it stood in the act as published, and a later act took it out")
                        continue
                    near = article_names.close(number, [article_names.Named(n) for n in eu_articles.act_articles(now.text)])
                    if near:
                        one.fail(f"NO SUCH ARTICLE in the text of today; nearest: {', '.join(n.name for n in near[:4])}", EXIT_NOT_FOUND, "missing")
                    else:
                        one.fail("no articles could be told apart in the text of today", EXIT_NOT_FOUND)
                    continue
            else:
                judge(one, labels, first_words, steps, coming, since)
            _eu_later(one, labels, new, orders, since, today)
            _eu_parts(one, number, now, today)
        except LookupError as exc:
            one.fail(str(exc), EXIT_NOT_FOUND)
    _eu_corrected(act, [(one, named[id(one.rule)][0]) for one in found.values()], iso, iso_today)
    if then and any(one.state in ("changed", "elsewhere", "repealed") for one in found.values()):
        _keep_eu(act, iso, out)
    told_of = {c["by"] for one in found.values() for c in one.changes}
    for x in pending:
        if x.celex in told_of:
            _keep_eu(x.celex, "", out)
    return list(found.values())


def _keep_eu(celex: str, iso: str, out: Path) -> None:
    law.run(["eu", "text", celex, *(["--as-of", iso] if iso else [])], out=out)


def _eu_article(rule: Rule, now: _Text, then: _Text | None) -> tuple[str, tuple[str, ...]]:
    """(the number of the article as the English text has it, the paragraph asked for)"""
    ways = []
    for name, labels in split_paragraph(rule.article):
        number = eu_articles.article_name(name)
        number = re.sub(rf"(?<=\d) ({_LATIN})(?: ({_LATIN}))?$", lambda m: _law.LATIN[m[1]] + (_law.LATIN[m[2]] if m[2] else ""), number)  # 8 bis is 8a in English
        ways.append((number, labels))
        if now.act.find(number) or then and then.act.find(number):
            return number, labels
    return ways[-1]


@dataclass
class _Pending:
    """An act that amends the one watched and is not worked into the text of today, or not in full."""

    celex: str
    text: str | None
    start: eu_amending.Start
    held: bool  # a part of it is in the text of today


def _pending(act: str, later: dict[str, dict[str, Any]], now: _Text, since: str, today: str) -> list[_Pending]:
    out = []
    for celex, r in sorted(later.items()):
        newest = max([*r["days"], r["made"]])
        if not r["amends"] or newest and int(newest) < int(since) - OLD:
            continue
        text = eu._eu_text(celex, celex, "", _LANG)
        held = now.holds(celex)
        if held and newest <= today and (not text or not eu_amending.names_later(text, today)):
            continue  # all of it is in the text of today
        start = eu_amending.start(text, r["days"], act) if text else eu_amending.Start("", tuple(sorted(r["days"])))
        if not held and start.named and max(start.named) <= since:
            continue  # it applied before the first day, so nothing of it changed since
        out.append(_Pending(celex, text, start, held))
    return out


def _done(order: eu_amending.Change, lines: Sequence[str] | None) -> bool:
    """Whether an order is worked into the words already."""
    if order.words:
        return bool(lines) and " ".join(_TOKEN.findall(_plain(order.words))) in " ".join(_TOKEN.findall(_plain(lines)))
    if not re.search(r"\b(?:deleted|repealed)\b", order.order, re.I):
        return False
    if lines is None or _says_gone(lines):
        return True
    places = [paragraph(lines, [p]) for p in order.paragraphs] if not re.search(r"\bpoints?\b|subparagraph|sentence|\bwords?\b", order.order) else []
    return bool(places) and all(isinstance(at, list) or isinstance(at, tuple) and _says_gone(lines[slice(*at)]) for at in places)  # None: it cannot be told apart


def _orders(act: str, number: str, lines: Sequence[str] | None, now: _Text, pending: list[_Pending], today: str) -> list[tuple[_Pending, list[eu_amending.Change] | None, str]]:
    """(the act, its orders on this article that are not in the words of today, their day when one is certain) of each act that is still to be worked in."""
    out: list[tuple[_Pending, list[eu_amending.Change] | None, str]] = []
    for x in pending:
        orders = eu_amending.changes(x.text, act, number, now.places(number)) if x.text else None
        if orders is None:
            out.append((x, None, x.start.day))
            continue
        groups: dict[str, list[eu_amending.Change]] = {}
        for order in orders:
            day = order.day or x.start.day
            if _done(order, lines) or x.held and day and day <= today:  # of an act that is in the text, what applies already is in it, or was changed again
                continue
            groups.setdefault(day, []).append(order)
        out += [(x, some, day) for day, some in groups.items()]
    return sorted(out, key=lambda o: o[2] or (o[0].start.named or ("9",))[-1])


def _eu_later(one: Found, labels: Sequence[str], lines: Sequence[str] | None, orders_of: list[tuple[_Pending, list[eu_amending.Change] | None, str]], since: str, today: str) -> None:
    """Tell the orders of acts that are published and not worked into the text of today."""
    for x, orders, day in orders_of:
        start = x.start
        if day and day <= since:
            continue
        if day:
            when = _iso_date(day)
        else:
            days = ", ".join(map(_iso_date, [d for d in start.named if not x.held or d > today][-4:]))
            when = f"on a day that is open ({f'Article {start.article} of it' if start.article else 'the catalogue'} names {days})" if days else "on a day that is not known"
        if orders is None:
            one.tell("look", f"NOT CERTAIN: {x.celex} amends this act {when}, and " + ("its text could not be read" if not x.text else "which articles it changes could not be told"))
            continue
        sure = [o for o in orders if o.sure]
        if not sure:
            one.tell("look", f"MAY CHANGE {when} by {x.celex}: {_cut(orders[0].order, 130)}")
            continue
        other = bool(labels) and all(o.paragraphs and labels[0] not in o.paragraphs for o in sure)
        mine = sure if other or not labels else [o for o in sure if not o.paragraphs or labels[0] in o.paragraphs]
        words, said = [], []
        if labels and not other and lines and len(mine) == 1 and mine[0].replaces and not mine[0].paragraphs:  # the whole article anew: is the change in the paragraph?
            place, told_place, pairs = _compared(labels, lines, mine[0].words)
            other, words, mine = place == "elsewhere", list(pairs), []
            said.append(("" if other else told_place) + shown(pairs))
        for order in mine:
            pairs = _ordered(order, lines or ())
            words += pairs or [("", " ".join(order.words))]
            if pairs:
                said.append((f"paragraph {min(order.paragraphs)}: " if order.paragraphs and not labels else "") + shown(pairs, MOST // min(2, len(mine))))
            else:
                said.append(_cut(order.order.rstrip(":"), 80) + (f": \"{_cut(' '.join(order.words), 90)}\"" if order.words else ""))
        told = " ; ".join(said[:2]) + (f" ; and {len(said) - 2} more orders" if len(said) > 2 else "")
        where = f"elsewhere in the article, not in {_place(labels)}; " if other else ""
        over = day <= today if day else bool(start.named) and start.named[-1] <= today
        if over:
            one.tell("elsewhere" if other else "changed", f"CHANGED {when} by {x.celex}, which no consolidated text holds yet: {where}{told}")
        else:
            one.tell("coming", f"{'NEW ARTICLE' if lines is None else 'WILL CHANGE'} {when} by {x.celex}: {where}{told}")
        one.changes.append({"state": "changed" if over else "coming", "day": _iso_date(day), "days_named": list(map(_iso_date, start.named)), "by": x.celex, "words": [list(w) for w in words]})


def _ordered(order: eu_amending.Change, lines: Sequence[str]) -> list[tuple[str, str]]:
    """The words that differ when an order replaces a whole paragraph, or the whole article."""
    if not order.replaces or not lines:
        return []
    if not order.paragraphs:
        return differences(lines, order.words)
    at = paragraph(lines, sorted(order.paragraphs)) if len(order.paragraphs) == 1 else None
    return differences(lines[slice(*at)], order.words) if isinstance(at, tuple) else []


def _eu_parts(one: Found, number: str, now: _Text, today: str) -> None:
    """Whether the act says itself that this article, or the chapter it stands in, applies only from a later day."""
    held = now.places(number)
    days: dict[str, str] = {}
    for said, day in eu_amending.later_parts(now.text, today):
        articles = eu_amending._numbers(said)
        chapters = {f"{a} {b}".lower() for a, b in re.findall(r"\b(Part|Title|Chapter)s? ([IVXLC]+)\b", said)}
        general = not articles and not chapters and not re.search(r"\b(?:Annex|point|paragraph)", said)
        if number in articles or chapters & set(held) or general:
            days.setdefault(_iso_date(day), said)
    if days:
        one.tell("partly", f"NOT YET APPLIED IN FULL, parts start {', '.join(sorted(days))}: {_cut(days[min(days)], 120)}")


def _eu_corrected(act: str, found: list[tuple[Found, str]], iso: str, iso_today: str) -> None:
    for c in eu._eu_corrigenda(act, "", "") or []:
        if not iso < (c["date"] or "9")[:10] <= iso_today or c["langs"] and _LANG not in c["langs"]:
            continue
        text = eu._eu_text(c["celex"], c["celex"], c["date"] or "", _LANG)
        said = f"CORRIGENDUM {(c['date'] or 'without a day')[:10]} ({c['celex']})"
        if text is None:
            for one, _ in found:
                one.tell("look", f"{said}: its text could not be read")
            continue
        lines = [line for line in text.splitlines() if not re.match(r"Corrigendum|\(?Official Journal", line.strip(), re.I)]
        places = [line for line in lines if re.search(r"\b(?:on )?pages? \d|^Article|^\(?\d*\)?\s*(?:in )?Article", line.strip(), re.I)]
        articles = set().union(*map(eu_amending._numbers, places)) if places else set()
        vague = not articles and not re.search(r"\b(?:annex|recital|footnote|signature|title)\b", " ".join(lines), re.I)
        for one, number in found:
            if number in articles or vague:
                one.tell("look", f"{said} {'names this article' if number in articles else 'names no article'}: read it")


# ---------------- every other country ----------------


# What a reader prints in the place of words that it does not have.
_NO_WORDS = re.compile(r"\[no words on this date\]")
_UNREAD = re.compile(r"\[(?:not known|could not be read|the words (?:of|are) .*|fetch this article alone|no words of the law here.*)\]")


def _elsewhere(rule: Rule, since: str, today: str, out: Path) -> Found:
    """A comparison of the two days, as `fazan compare` makes it, read for the words alone."""
    found = Found(rule)
    ways = split_paragraph(rule.article) if rule.article else [("", ())]
    ways = ways[:1] + [w for w in ways[1:] if "(" in rule.article]  # a number with a dot is an article in many countries
    first = None
    for name, labels in ways:
        run = law.run([rule.source, "applicable", rule.act, *(["--article", name] if name else []), "--event", f"since={_iso_date(since)}"], out=out)
        first = first or run
        if not run.code or run.code not in (EXIT_NOT_FOUND, EXIT_USAGE):
            break
    if run.code:
        near = [] if first.code not in (EXIT_NOT_FOUND, EXIT_USAGE) else article_names.nearest(rule.source, rule.act, rule.article, first, law.run)
        nearest = near[0].partition("in this act: ")[2] if near else ""
        why = _cut(_reason(first.error), 200) + (f"; nearest: {_cut(nearest, 120)}" if nearest else "")
        return found.fail(why, first.code, "missing" if first.code == EXIT_NOT_FOUND and nearest else "not read")
    record = run.records[-1]
    body = (out / Path(str(record["path"])).name).read_text(encoding="utf-8").partition("\n---\n")[2]
    lines = body.splitlines()
    held: dict[str, list[str]] = {}
    marks: dict[str, str] = {}
    unread: set[str] = set()
    days: tuple[str, ...] = ()
    for p in passages.read(body):
        if p.rule or not p.heading:
            continue
        days = p.days or days
        for day in days:
            words = [line for line in lines[p.start + 1 : p.end] if line.strip() and not is_note(line) and not _NO_WORDS.fullmatch(line.strip())]
            unread |= {day for line in words if _UNREAD.fullmatch(line.strip())}
            held.setdefault(day, []).extend(words)
            marks[day] = f"{marks.get(day, '')} {p.heading}"
    status = record["act_status"]
    began = (re.findall(rf"{passages._SINCE.pattern}", marks.get(today, "")) or [""])[-1]
    acts = [str(c["id"]) for c in record.get("changing_acts") or [] if c["id"] != record["id"]]
    by = " or ".join(acts) if len(acts) <= 2 else ""
    over = lambda day, name: status.get(name) == "not_in_force" or bool(re.search(r"(?<!ACT )NOT IN FORCE", marks.get(day, "")))  # noqa: E731

    def wording(day: str, name: str) -> Wording | None:
        return Wording(began if name == "today" and since < began <= today else "", by if name == "today" else "", tuple(held[day]), over(day, name)) if held.get(day) or over(day, name) else None

    then, now = wording(since, "since"), wording(today, "today")
    gaps, why = list(record.get("gaps") or []), [*(record.get("doubts") or [])]
    unread |= {day for day, name in ((since, "since"), (today, "today")) if not held.get(day) and not over(day, name) and status.get(name) in (None, "unknown")}
    if unread & {since, today}:  # no words on one of the days are not other words
        missing = " and ".join(_iso_date(day) for day in sorted(unread & {since, today}))
        return found.fail(f"the words of {missing} are not known" + (f": {_cut(next((g for g in gaps if re.search(r'not known|could not|no text|only today', g)), gaps[0]), 200)}" if gaps else ""), EXIT_UPSTREAM)
    if now is None or record["decision"] == "incomplete" and (then is None or same_words(then.lines, now.lines)):
        return found.fail(f"{_cut((gaps or why or ['no words of today'])[0], 220)}", EXIT_UPSTREAM)
    judge(found, labels, then, [now], [], since)
    if found.state == "new version":  # nothing here says that there is a new version
        found.state, found.said = "same", []
    open_points = [told for told in [*why, *(gaps if record["decision"] != "same" or record.get("consolidated") is False else [])] if told != _no_rule()]
    open_points += [mark.removeprefix("CHECK: ") for mark in re.findall(r"CHECK: [^;\]]+", marks.get(today, ""))]
    if open_points:
        more = len(open_points) - 1
        found.tell("look", f"NOT CERTAIN: {_cut(open_points[0], 160)}" + (f" (and {more} more open point{'s' * (more > 1)}: see `fazan compare`)" if more else ""))
    return found


def _no_rule() -> str:
    from fazan.applicable import NO_RULE

    return NO_RULE


# ---------------- the command ----------------


def _jobs(rules: list[Rule], since: str, today: str, out: Path) -> list[tuple[list[Rule], Callable[[], list[Found]]]]:
    """What is asked for together: a Spanish or an EU act with all its rules, and each rule of another country by itself."""
    acts: dict[tuple[str, str], list[Rule]] = {}
    for n, rule in enumerate(rules):
        if not rule.fault:
            acts.setdefault((rule.source, rule.act if rule.source in ("boe", "eu") else f"{n}"), []).append(rule)
    every = sorted({act for source, act in acts if source == "eu"})
    out_of: list[tuple[list[Rule], Callable[[], list[Found]]]] = []
    for (source, act), some in acts.items():
        if source == "boe":
            out_of.append((some, lambda act=act, some=some: _spain(act, some, since, today, out)))
        elif source == "eu":
            out_of.append((some, lambda act=act, some=some: _eu(act, some, since, today, out, every)))
        else:
            out_of.append((some, lambda some=some: [_elsewhere(rule, since, today, out) for rule in some]))
    return out_of


def look(rules: list[Rule], since: str, today: str, out: Path, patience: float) -> tuple[list[Found], bool]:
    """(what was found on each rule, in their order; whether a site is still being waited for). Each job fails alone."""
    held: dict[int, Found] = {id(rule): Found(rule).fail(rule.fault, EXIT_USAGE) for rule in rules if rule.fault}

    def one(some: list[Rule], ask: Callable[[], list[Found]]) -> list[Found]:
        got: list[Found] = []
        call = _http.call_command([], lambda: got.extend(ask()))
        return [Found(rule).fail(_cut(_reason(call.error), 300), call.code) for rule in some] if call.code else got

    with _http.run_cache():
        jobs = _jobs(rules, since, today, out)
        pool = ThreadPoolExecutor(4)
        running = [(some, pool.submit(_http.with_ctx(one), some, ask)) for some, ask in jobs]
        late = wait([f for _, f in running], timeout=patience).not_done
        pool.shutdown(wait=not late, cancel_futures=True)
        for some, future in running:
            slow = f"its site had not answered after {patience:g} seconds. Ask again, with `--wait {max(600, int(patience * 2))}` if it stays slow"
            for found in [Found(rule).fail(slow, EXIT_UPSTREAM) for rule in some] if future in late else future.result():
                held[id(found.rule)] = found
    return [held[id(rule)] for rule in rules], bool(late)


def _lines(found: list[Found]) -> list[str]:
    """One line for each rule that has something to tell. Rules of one act with the same message share a line."""
    groups: dict[tuple[str, str], list[Found]] = {}
    for one in sorted(found, key=lambda f: f.state == "new version"):
        if one.state != "same":
            groups.setdefault((one.rule.in_words or one.rule.act or one.rule.typed, " | ".join(one.said)), []).append(one)
    named = {key: (f"{said[:70]} [{some[0].rule.name}]" if (said := some[0].rule.in_words) else some[0].rule.name) + "".join(f", {one.rule.article}" for one in some[1:]) for key, some in groups.items()}
    width = min(28, max(map(len, named.values()), default=0))
    return [f"{named[key]:<{width}}  {'NOT READ: ' if some[0].state == 'not read' else ''}{key[1]}" for key, some in groups.items()]


def _counts(found: list[Found], since: str) -> str:
    many = {state: sum(one.state == state for one in found) for state in STATES}
    same = many["same"] + many["new version"]
    told = [f"{same} the same words (as the official sites stood today)" + (f", {many['new version']} of them in a new version" if many["new version"] else "")]
    told += [f"{many[state]} {STATES[state]}" for state in ("changed", "elsewhere", "coming", "repealed", "partly", "look", "missing", "not read") if many[state]]
    return f"{len(found)} rule{'s' * (len(found) != 1)} since {_iso_date(since)}: {', '.join(told)}"


def _code(found: list[Found]) -> int:
    """What could not be read counts before what changed: without it nobody knows whether more did."""
    codes = {one.code for one in found if one.code}
    first = next((c for c in (_http.EXIT_INTERNAL, EXIT_UPSTREAM, _http.EXIT_CREDS, EXIT_NOT_FOUND, EXIT_USAGE) if c in codes), 0)
    return first or (CHANGED if any(one.state not in ("same", "new version") for one in found) else EXIT_OK)


def _since(given: str | None, today: str) -> str:
    if given is None:
        year, rest = int(today[:4]) - 1, today[4:]
        return f"{year}{'0228' if rest == '0229' else rest}"
    try:
        day = date.fromisoformat(given).strftime("%Y%m%d")
    except ValueError:
        die(f"--since {given!r}: write a real date as YYYY-MM-DD, such as 2026-01-01", EXIT_USAGE, tool=TOOL)
    if day >= today:
        die(f"--since {given} is not before today: changes since a day are looked for, and coming ones are always told", EXIT_USAGE, tool=TOOL)
    return day


def cmd_watch(a: argparse.Namespace) -> None:
    today = _law._today8()
    since = _since(a.since, today)
    rules = _asked(a.what)
    out = Path(a.sources)
    if any(not rule.fault for rule in rules):
        kit._own_folder(out)
    found, late = look(rules, since, today, out, a.wait)
    code = _code(found)
    others = sorted({PLACES[one.rule.source].name for one in found if one.rule.source in PLACES})
    unlooked = f"Coming changes were looked for in Spanish and EU acts only, not in: {', '.join(others)}. `fazan compare` shows the open points of their sources" if others else ""
    if a.json:
        print(json.dumps({
            "since": _iso_date(since), "today": _iso_date(today), "counts": {state: sum(one.state == state for one in found) for state in STATES}, "coming_not_looked_for": others, "sources": str(out),
            "rules": [{"rule": one.rule.typed, "act": one.rule.act or None, "article": one.rule.article or None, "state": one.state, "said": one.said, "changes": one.changes} for one in found],
        }, ensure_ascii=False, indent=1))
    else:
        print("\n".join([*_lines(found), _counts(found, since), *([unlooked] if unlooked else []), *([f"Words compared by program on both days; the days and amending acts are those of the official version lists. Texts: {out}/"] if code != EXIT_USAGE else [])]))
    if late:
        kit._leave(code)
    raise SystemExit(code)
