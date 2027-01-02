"""How a saved law file is laid out: the headings, marks and editors' notes that every source writes, and what they tell
about the lines below them. A source writes them with `heading` and `note`; a mark that is not known here blocks the answer.
Dates, annulments, notes and rules are read back through `read`, and what a note says about a court through `judgments`.
Three things are found elsewhere: `quotes` ends a quotation at any heading, `eu_articles.article_lines` finds the articles of
an EU text, which has none, and `evidence` looks for the heading of a corrigendum printed in a text."""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import re
from typing import Iterable


def edition(place: str | None) -> int:
    """The edition that a comparison of this place needs. Only some places had to be compared again."""
    return EDITION + _AGAIN.get(place or "", 0)


def note(source: str) -> str:
    """What stands before each line that the editors of a source wrote: nobody may quote it as the law."""
    return f"> [{source} note, not law] "


BOE_NOTE = note("BOE")  # often quotes the previous wording
UK_NOTE = note("legislation.gov.uk")
ANNULLED = "ANNULLED IN PART"  # in the heading of a provision with a note about a judgment
SECTION = "## In force on "  # + YYYYMMDD (event): the date the wording below was printed for
FOOTNOTES = "### Footnotes"  # after them the articles of an EU act are over
EDITION = 8  # of `applicable`: raise it when a comparison finds more than before, and older files are refused
# Edition 8: a comparison was called `same` though a printed rule names a day after the first date, when that day is written in numbers,
# when the act that sets it began before that date, or when no act had changed the provision. That could happen in every place.
# The EU once more: an article that writes others into another act was cut off at the first of them, and one of those could be taken for an article of the act.
# Spain twice more: a wording was taken as the law from the one day that the BOE gives it, though a part of it had effect later or earlier;
# and a law that was repealed with the exception of a few provisions was compared as if it were in force.
_AGAIN: dict[str, int] = {"eu": 1, "es": 2}  # places that alone need more editions than the others, and how many
WHOLE = "act"  # the provision of BOE's opening note, which speaks of the act as a whole
RULES = "## Transitional and application rules"
COURTS = "## Court rulings and pending challenges"
NO_RULES = "No transitional or entry-into-force provision found in this act."
FULL_TEXT = "Full text: law eu text"  # our own words in a comparison of a whole EU act, not the law
ROWS = "## Rows of a data set"  # `law us-data`: below it a quotation may not cut a value such as 12.50 or 14-203
# What pdf-extract writes around words that a reader of the PDF cannot see: nobody may quote them.
HIDDEN = re.compile(r"\[HIDDEN TEXT: [^\]]*\]")

_BOE_ID = re.compile(r"BOE-[A-Z]-\d{4}-\d+")
_WHICH = r"\d{1,4}/\d{4}|\d{1,2} de [^\W\d_]+ del? \d{4}"  # a judgment goes by its number, one of the Supreme Court by its date
_RULING = re.compile(
    r"\b(?:(?:sentencia|auto|providencia)s?(?: (?:del?|el|la|n[uú]m\.?|TC|TS|TSJ|Tribunal (?:Constitucional|Supremo)))*|S?STC|ATC|STS)"
    rf" (?P<which>{_WHICH})",
    re.I,
)
_COURT_NAMED = re.compile(r"\b(?:Sentencia|Auto|Providencia)s? del?\b")
_LAW_NAMED = re.compile(r"\b(?:Ley(?:es)?|(?:Real |Reales )?Decretos?|Orden|[OÓ]rdenes|Resoluci[oó]n|Reglamento|Acuerdos?|Instrumento|Correcci[oó]n|Circular|Instrucci[oó]n|Directiva)\b")
_NEXT = re.compile(rf"(?:, de \d{{1,2}} de [^\W\d_]+)?\W*(?:y|e)?\W*(?P<which>{_WHICH})\b")  # "137/2010, de 16 de diciembre, y 138/2010"
_LISTED = re.compile(rf"({_BOE_ID.pattern}) on {_BOE_ID.pattern}\b")  # a line `applicable` writes itself: ruling on act: words
_ANNULS = re.compile(r"\s*(?:\d+\.\s*\(?)?(?:atenci[oó]n|t[eé]ngase en cuenta|asimismo|se declara|se anula|declarad[oa]|anulad[oa])\b.*(?:nul[oa]s?\b|nulidad|anula|inconstitucional)", re.I)
_EFFECT = re.compile(r"declara|anula|nul[oa]s?\b|nulidad|inconstitucional|interpret|suspen|sentido|inaplicable", re.I)
# Marks a writer puts in a heading. Such a wording is not, or not certainly, the one in force on the date asked.
_MARKED = re.compile(r"(?<!ACT )NOT IN FORCE|NOT YET IN FORCE|CHECK:")
# "text of the act since": the source dates only the whole act, so nothing is said about the days before that. "text of the act on":
# the words are proven for that day alone, and the source does not tell since when.
_SINCE = re.compile(r"(?:vigente desde|in force since|text of the act since|text of the act on)(?: (?P<day>\d{8})| unknown)?")
# The other marks. They say nothing against the wording, or `act_over` and `annulled` read them.
_KNOWN = re.compile(
    rf"{_SINCE.pattern}|norma \S+|new wording from \d{{8}}|act as a whole starts .+|ACT NOT IN FORCE.*|ACT NOT YET PUBLISHED.*|{ANNULLED}.*|no effective date in BOE data.*|a part has effect only from \d{{8}}|a part had effect already from \d{{8}}"
    r"|applies in .+ only|as first made, without later changes|as first published|consolidated \d{8}|original diario publication|publicada \S+"
)


def heading(name: str, marks: Iterable[str]) -> str:
    """The heading of a provision, with what has to be known about the wording below it. The marks a reader acts on: "in force
    since 20200101", "NOT IN FORCE ...", "NOT YET IN FORCE ...", "CHECK: ..." for a doubt, and ANNULLED for a limit set by a court."""
    told = "; ".join(marks)
    return f"### {name} [{told}]" if told else f"### {name}"


def is_note(line: str) -> bool:
    return bool(re.match(r"> \[[^\]]+ note, not law\]", line))


def _more(text: str, at: int) -> list[str]:
    out = []
    while again := _NEXT.match(text, at):
        out.append(again["which"])
        at = again.end()
    return out


def rulings(text: str) -> list[str]:
    """The number or date of every court decision named in a text, also in a list such as "SSTC 137/2010 y 138/2010"."""
    return [which for named in _RULING.finditer(text) for which in (named["which"], *_more(text, named.end()))]


def judgments(note: str) -> dict[str, str]:
    """The decisions of a court that a note by BOE's editors reports: BOE id -> its number or date, "" when not given.

    A note can name several, and the acts that wrote the provision too: "en la redacción dada por la Ley Orgánica 2/2011.
    Ref. BOE-A-2011-1639, por Sentencia del TC 134/2025, de 10 de junio. Ref. BOE-A-2025-14587". The id of each document
    follows its name. A decision without an id goes by its number or date, and a note that annuls and gives neither by
    its own words."""
    if listed := _LISTED.match(note):
        return {listed[1]: (rulings(note) or [""])[-1]}
    out: dict[str, str] = {}
    unnumbered: list[str] = []
    court, which, start = False, "", 0
    for ref in _BOE_ID.finditer(note):
        named = note[start : ref.start()]
        start = ref.end()
        told = rulings(named) or _more(named, 0)
        loose, law = (list(p.finditer(named)) for p in (_COURT_NAMED, _LAW_NAMED))
        if told and law and named.rfind(told[-1]) < law[-1].start() and ref[0][6:10] < told[-1][-4:]:
            unnumbered += told  # "Sentencia 134/2025 ... la Ley Orgánica 2/2011. Ref. BOE-A-2011-1639": the id is older than the decision
            court, which = False, ""
        elif told and (court or rulings(named)):
            unnumbered += told[:-1]
            court, which = True, told[-1]
        elif loose or law:
            court, which = bool(loose) and (not law or loose[-1].start() > law[-1].start()), ""
        if court:
            out[ref[0]] = which
    unnumbered += rulings(note[start:]) or (_more(note, start) if court else [])
    if _EFFECT.search(note):
        out |= {which: which for which in unnumbered if which not in out.values()}
    if not out and not _BOE_ID.search(note) and _ANNULS.match(note):
        out[note] = ""
    return out


def tells(quote: str, note: str) -> set[str]:
    """The decisions in this note that a quotation from it names, with what the court did."""
    if _EFFECT.search(note) and not _EFFECT.search(quote):
        return set()
    found = judgments(note)
    alone = len(found) == 1
    return {i for i, which in found.items() if i in quote or (re.search(rf"(?<!\d){re.escape(which)}(?!\d)", quote) if which else alone)}


@dataclass(frozen=True)
class Passage:
    """The lines under one heading of a saved text."""

    heading: str  # "" for text that stands under no `### ` heading
    start: int
    end: int
    rule: bool = False  # under the rules or the court rulings of a comparison, not under its wordings
    act: str = ""  # comparison only: the act whose rules these are; "" for the wordings compared
    days: tuple[str, ...] = ()  # comparison only: the dates this wording was printed for
    notes: tuple[str, ...] = field(default=(), repr=False)

    @property
    def provision(self) -> str:
        """BOE's block id (`### a5 — Artículo 5`) or the article number of an EU act (`### 02012R1215-20130629 Article 3`)."""
        found = re.match(r"### (\S+) — ", self.heading) or re.match(r"### \S+ Article (.+?)(?: \[|$)", self.heading)
        return found[1] if found else ""

    @property
    def marks(self) -> list[str]:
        """What the last brackets of the heading say, but not a title in brackets: `### pr — [preambulo]`."""
        if not self.heading.endswith("]"):
            return []
        depth = 0
        for at in reversed(range(len(self.heading))):
            depth += (self.heading[at] == "]") - (self.heading[at] == "[")
            if not depth:
                return [] if self.heading[:at].endswith("— ") else [part.strip() for part in self.heading[at + 1 : -1].split(";")]
        return [self.heading]  # brackets that do not close: nothing in them can be told apart

    @property
    def begins(self) -> str:
        return next((since["day"] for mark in self.marks if (since := _SINCE.fullmatch(mark)) and since["day"]), "")

    @property
    def unknown_marks(self) -> list[str]:
        return [] if _MARKED.search(self.heading) else [mark for mark in self.marks if not _KNOWN.fullmatch(mark)]

    @property
    def marked(self) -> bool:
        return bool(_MARKED.search(self.heading) or self.unknown_marks)

    @property
    def act_over(self) -> bool:
        return "ACT NOT IN FORCE" in self.heading

    @property
    def annulled(self) -> bool:
        return ANNULLED in self.heading or bool(self.provision and self.court_notes)

    @property
    def court_notes(self) -> dict[str, str]:
        """BOE id of each decision that BOE's notes report here -> the first note that names it."""
        found: dict[str, str] = {}
        known: set[str] = set()
        for note in sorted((n.removeprefix(BOE_NOTE) for n in self.notes), key=lambda n: not _BOE_ID.search(n)):
            for ref, which in judgments(note).items():
                # "Atención: se declara nulo ..." without an id belongs to the judgment another note names.
                if _BOE_ID.fullmatch(ref) or not known or which and which not in known:
                    found.setdefault(ref, note)
                    known.add(which)
        return found


def _whole_notes(lines: list[str]) -> tuple[str, ...]:
    """BOE's notes among these lines. "En el mismo sentido se pronuncian:" is one note with the decisions listed below it."""
    out: list[str] = []
    listing = False
    for line in filter(is_note, lines):
        listing = listing and bool(_RULING.match(line.removeprefix(BOE_NOTE)))
        if listing:
            out[-1] += " " + line.removeprefix(BOE_NOTE)
        else:
            out.append(line)
            listing = line.rstrip().endswith(":")
    return tuple(out)


@lru_cache(maxsize=64)
def read(body: str) -> tuple[Passage, ...]:
    """The passages of a saved text, in order. Every line belongs to exactly one."""
    lines = body.splitlines()
    starts = sorted({0, *(n for n, line in enumerate(lines) if line.startswith(("## ", "### ")))})
    out: list[Passage] = []
    days: list[str] = []
    rule, act = False, ""
    for start, end in zip(starts, [*starts[1:], len(lines)]):
        first = lines[start] if lines else ""
        rule = rule or first.startswith((RULES, COURTS))
        heading = first if first.startswith("### ") else ""
        if rule and first.startswith("## "):
            act = named[1] if (named := re.match(r"## ([^\s:]+)(?::|$)", first)) else ""
        out.append(Passage(heading, start, end, rule, act, tuple(days) if heading else (), _whole_notes(lines[start:end])))
        if first.startswith(SECTION) and not any(x.strip() for x in lines[start + 1 : end]):
            days.append(first.removeprefix(SECTION)[:8])  # several dates can share the wording that follows
        else:
            days = []
    return tuple(out)


def at(passages: tuple[Passage, ...], line: int) -> Passage:
    return next(p for p in reversed(passages) if p.start <= line)


def plain_marks(heading: str) -> str:
    """What the brackets of a heading say, in plain words."""
    marks = re.search(r"\[(.*)\]", heading)
    if not marks:
        return ""
    plain = marks[1].replace("vigente desde", "in force since").replace("norma BOE", "written by BOE").replace("new wording from", "a newer wording starts on").replace("original diario publication", "as first published")
    plain = re.sub(r"\bpublicada (?=\d{8}\b)", "published ", plain)  # a note of the BOE in the heading has the word too
    plain = re.sub(r"text of the act on \d{8}", "the law on this day; the source does not tell since when", plain)
    return " [" + re.sub(r"\b(\d{4})(\d\d)(\d\d)\b", r"\1-\2-\3", plain) + "]"
