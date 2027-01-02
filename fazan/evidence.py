"""Check a Markdown answer against saved official texts, and recheck those sources later.

Cite saved files with ordinary Markdown links:
  [Article 15](sources/32019L0771_ENG_asof_20250311.md#delivery)
  [Transitional rule](sources/32016R0679_applicable_d5520af9.md#rule)
  [Open point](sources/32016R0679_applicable_d5520af9.md#gap-1a2b3c)

Commands:
  fazan evidence verify answer.md --event delivery=2025-03-11 [--event complaint=2025-04-08]
  fazan evidence verify answer.md --general
  fazan evidence recheck answer.md
  fazan evidence recheck ./sources
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Iterable

from fazan import _law, doubts, passages, run_cli
from fazan._http import EXIT_BLOCKED, EXIT_OK, EXIT_USAGE, die, now_iso
from fazan.args import Parser
from fazan.act import corrected
from fazan.applicable import NO_RULE, gap_id, parse_events
from fazan.boe_applicable import doc_key, told_later as _told_later
from fazan.eu_articles import INSERTED, LANGS, act_articles, article_name
from fazan.quotes import DOGC_BIS, DOGC_HEADING, LINK, MIN_QUOTE, Superseded, Unit, beside, corrected_pairs, cut, flat, in_note, last_lines, locate_all, named_files, not_corrected, one_word_quotes, parse_units, unread_links
from fazan.recheck import cmd_recheck, standing
from fazan.sources import is_national_law
from fazan.stored import Problem, acts, changes_missing, day_of, jurisdiction, kind_of, load_manifest, may_lack, official, read_source

TOOL = "evidence"
MAX_AGE = 30  # days after which a download is no longer taken for today's law
COPIES = ("web-archive", "firecrawl")
_COPY_WORDS = re.compile(r"\b(?:copy|copies|web archive|archived|wayback|arquivo(?:\.pt)?|cached|cach[ée]|firecrawl|unofficial|copia archivada|copia web|archivo web|no oficial)\b", re.I)
_FILE_KEYS = {"file", "path", "sha256", "source_sha256", "bytes", "command", "asked_at"}
# A page from an official journal can be an act of parliament, so without its kind nothing in it can be cited as checked.
_JOURNALS = re.compile(r"(?:^|[/.@])(?:boe\.es|eur-lex\.europa\.eu|publications\.europa\.eu|data\.europa\.eu/eli|(?:portaldogc|portaljuridic|dogc)\.gencat\.cat)(?:[/:?]|$)", re.I)
_GAP = re.compile(r"gap-[0-9a-f]{6}", re.I)


class NotInForce(Problem):
    """The wording is the right one for the day, but the act has been repealed. A transitional rule can keep it alive."""


class NotYet(NotInForce):
    """The act started after the day. Only a rule of its own can bring it to an earlier fact."""


# ---------------- was this wording in force on the day? ----------------


def wording_covers(body: str, record: dict[str, Any], line: int | None, day: str, *, compared: bool = False) -> None:
    """Raise unless the wording at this line (None: anywhere in the file) was the one in force on day.

    compared: a `fazan law ... applicable` file for the same act stands beside it."""
    parts = passages.read(body)
    here = passages.at(parts, line) if line is not None else None
    if kind_of(record, body) == "comparison":
        return _comparison_covers(parts, record, here, day)
    if record.get("dogc"):
        raise Problem("DOGC gives programs no dates for this wording: use BOE when it holds the act. For a general question, `fazan law es dogc text --lang cat` can give the consolidated PDF: quote the `Vigència DD/MM/YYYY` it prints")
    law_of = jurisdiction(record)
    if record.get("consolidated") is False and law_of != "eu":
        return _publication_covers(record, day, compared)
    if (missing := changes_missing(record)) != [] and not compared:
        name = record.get("celex") or record.get("id")
        if missing is None and not may_lack(record):  # what it may lack is asked of the answer, in `_check_day`
            raise Problem(f"nothing shows whether {name} was amended after this text: the search for changes failed, or the file does not say. Fetch it again")
        if missing:
            raise Problem(f"{name} was amended, and this text does not hold the changes: quote the act that made them ({'; '.join(missing)})")
    if law_of == "eu":
        if record.get("act_status") == "not_applicable" and "R(" in record["celex"]:
            return
        begins, until = _eu_span(record, day)
    elif law_of and "act_status" in record:
        begins, until = _span_of_headings(parts, record, here)
    else:
        raise Problem("a dated-law citation needs a text from `fazan law boe`, `fazan law eu` or `fazan law <country>`, or their `applicable` output")
    if not begins <= day <= until:
        raise Problem(f"this wording is shown for {begins} to {until}, not for {day}; fetch it with --as-of {day}")
    if record.get("act_status") != "in_force" or here and here.act_over:
        _not_in_force(record, ("not_in_force", "in_force"))


def _not_in_force(record: dict[str, Any], certain: tuple[str, ...]) -> None:
    kind = NotInForce if record.get("act_status") in certain else Problem
    raise kind(f"act_status is {record.get('act_status')}: cite a `#rule` showing it still governs")


def _comparison_covers(parts: tuple[passages.Passage, ...], record: dict[str, Any], here: passages.Passage | None, day: str) -> None:
    if here is None:  # nothing quoted: every wording in the file counts
        wordings = [p for p in parts if p.heading and not p.rule]
    elif here.rule:
        raise Problem("this passage is a transitional rule; cite it with `#rule`, or fetch that act and cite it there")
    elif day not in here.days:
        raise Problem(f"the quoted wording is the one of {', '.join(sorted(here.days)) or 'no date'}, not of {day}")
    else:
        wordings = [here]
    _unmarked(wordings)
    names = {**record["events"], "today": day_of(record)}
    states = {s for name, s in (record.get("act_status") or {}).items() if names.get(name) == day}
    if states & {"not_yet_in_force", "not_published"}:
        raise NotYet(f"the act had not started on {day}: cite a `#rule` that applies it to earlier facts")
    if states - {"in_force"} or any(p.act_over for p in wordings):
        raise NotInForce(f"act_status is {', '.join(sorted(states)) or 'not_in_force'}: cite a `#rule` that keeps it")


def _unmarked(parts: list[passages.Passage] | tuple[passages.Passage, ...]) -> None:
    for p in parts:
        if p.marked:
            unknown = f" with words this program does not know ({'; '.join(p.unknown_marks)})" if p.unknown_marks else ""
            raise Problem(f"the wording is marked{unknown}: {p.heading[:200]}")


def _publication_covers(record: dict[str, Any], day: str, compared: bool) -> None:
    """An act as BOE published it, which BOE does not consolidate."""
    # None: BOE gave no analysis. Only a record that does not state the jurisdiction is old enough to leave it out.
    if record.get("amended", None if "jurisdiction" in record else False) is not False and not compared:
        raise Problem("this non-consolidated BOE publication has later modifications or repeals: run `fazan law boe applicable` and disclose its gaps")
    until = day_of(record)
    begins = str(record.get("fecha_vigencia") or record.get("fecha_publicacion") or until)
    if day < begins:
        raise NotYet(f"this non-consolidated act starts on {begins}, after {day}: cite a transitional `#rule` if it governs")
    if day > until:
        raise Problem(f"this wording is shown for {begins} to {until}, not for {day}")
    if record.get("act_status") != "in_force":
        _not_in_force(record, ("not_in_force", "not_yet_in_force", *(["unknown"] if compared else [])))


def _eu_span(record: dict[str, Any], day: str) -> tuple[str, str]:
    """(first, last day) for which this EU text is known to be the wording."""
    if record.get("language_fallback"):
        raise Problem("this is not the wording of the date asked for (language_fallback); use another language")
    if record.get("act_status") == "not_applicable":
        raise Problem(f"{record['celex']} is not a law in force")
    asked = record.get("requested_as_of")
    until = asked or day_of(record)
    dated = re.search(r"-(\d{8})$", record["celex"])
    if dated and not asked:
        raise Problem(f"this version was fetched by its number, so nothing shows that no newer one applies; fetch the act with --as-of {day}")
    if not dated and record.get("amended") is not False:
        if not asked:
            raise Problem(f"this is the act as first published and later acts amend it; fetch it with --as-of {day}")
        if day != until:
            raise Problem(f"this text was fetched for {until}; fetch it again with --as-of {day}")
    return dated[1] if dated else until, until


def _span_of_headings(parts: tuple[passages.Passage, ...], record: dict[str, Any], here: passages.Passage | None) -> tuple[str, str]:
    """(first, last day) for which a text that dates each provision in its heading is known to be the wording."""
    if "_all-versions" in record["file"]:
        raise Problem("this file holds every wording; fetch the one of the date with --as-of")
    shown = [here] if here else parts
    _unmarked(shown)
    begins = max(p.begins for p in shown)
    if not begins:
        raise Problem("the source gives no start date for this wording")
    asked = str(record.get("version_or_as_of") or "")
    return begins, asked if re.fullmatch(r"\d{8}", asked) else day_of(record)


# ---------------- what a file is, and which comparison belongs to it ----------------


def same_provision(comparison: tuple[str, dict[str, Any]], body: str, record: dict[str, Any], line: int | None) -> str:
    """Why a comparison is about another provision than the text cited, or "" when it is about the same one."""
    compared_body, compared = comparison
    if compared["id"] not in acts(record) or not compared.get("article"):
        return ""
    if compared.get("consolidated") is False or record.get("consolidated") is False:
        return ""
    headed = jurisdiction(compared) != "eu"  # every provision has a heading of ours
    wanted = {p.provision for p in passages.read(compared_body) if p.provision and not p.rule} if headed else {article_name(str(compared["article"]))}
    if line is None:
        cited = {p.provision for p in passages.read(body) if p.provision and not p.rule}
        if headed and cited and wanted and not cited & wanted:
            return f"compares {', '.join(sorted(wanted))}, but {record.get('file', 'file')} holds {', '.join(sorted(cited))}"
        return ""
    quoted = passages.at(passages.read(body), line).provision
    if not quoted and not headed:
        quoted = next((num for num, (a, b) in act_articles(body).items() if a <= line < b), "")
    return "" if quoted in wanted else f"compares {', '.join(sorted(wanted))}, but the quotation is from {quoted or 'outside the articles'}"


# A sentence that decides has one of the first; the name of a provision has none, and seldom one of the others.
_DECIDES = re.compile(r"\b(?:shall|must|will|entr(?:a|an|ar[aá]n?|en|era|eront|ent)|entre(?= en vig)|ser[aáà]n?|seront|aplicar[aá]n?|deber[aá]n?|podr[aá]n?|regir[aá]n?|surtir[aá]n?|tendr[aá]n?|continuar[aá]n?|s'appliquent?)\b")
_VERB = re.compile(r"\b(?:may|is|are|has|have|es|son|est|sont)\b")


# The number of an EU article or chapter on its own line, and what can stand between it and the title.
_TITLE_ONLY = "`#rule` is only the title of a provision: quote the sentence that decides"
_NUMBER = re.compile(rf"(?:Article|Artículo|(?:Sub)?section|(?:Sub)?sección|Sous-section|Chapter|Capítulo|Chapitre|Title|Título|Titre|Part|Parte|Partie) \w+(?: {INSERTED}| [a-z])?", re.I)
_UNDER = re.compile(rf"{INSERTED}|[▼►]\s?[A-Z]\d*(?:\s[▼►]?[A-Z]\d*)*|")


def _only_a_title(lines: list[str], at: int, rule: str) -> bool:
    """Whether a rule quoted from this line is just the name of a provision, such as 'Disposición final cuarta. Entrada en vigor.'.

    The name of an EU article or section stands under its number, and unlike a sentence ends without a full stop."""
    words = flat(rule)
    if _DECIDES.search(words):
        return False
    title = lines[at]
    if re.match(r"Disposici[oó]n\b|(?:Art[ií]culo|Article)\s+\w+(?:\s\w+)?\s*[.:–—-]", title):  # not "Article 4 of this Directive shall apply"
        below = next((line for line in lines[at + 1 :] if line.strip()), "#")
        # With a verb it is still a name when the words of the law follow below it; alone it is the provision itself.
        named = not _VERB.search(words) or title.startswith("Disposici") and not below.startswith("#") and not passages.is_note(below)
        return named and words in flat(title)
    top = at
    while top > 0 and not _NUMBER.fullmatch(lines[top].strip()) and (top == at or _UNDER.fullmatch(lines[top].strip())):
        top -= 1
    last = max(at, top + 1)
    while last + 1 < len(lines) and _UNDER.fullmatch(lines[last].strip()):
        last += 1
    if not _NUMBER.fullmatch(lines[top].strip()) or last >= len(lines) or re.search(r"[.:;,]$|^\(?\d+[.)]", lines[last].strip()):
        return False
    return words in flat(" ".join(lines[top : last + 1]))


# "No inconstitucional" alone hides the condition that every such note adds.
_DOGC_DECISION = re.compile(r"(?<!\bno )(?<!\bno és )(?<!\bno són )\binconstitucionals?\b|\binterpret(?:a|i|in|at|ada|ats|ades|en|e)\b|\bsense efecte\b[^.]{0,60}\bSentència\b", re.I)
_DOGC_NOTE = re.compile(  # how a note begins
    r"(?:Articles?|Capítol) (?:\d|únic)|Disposici|Part dispositiva|Dictada |Relacionad"
    r"|(?:Títol|Capítol|Secció|Annex) \S+ (?:[Dd]eclara|[Ss]usp|aixecad)|Apartats? \S+ de (?:la disposició|l['’]article) "
)
_ORDINAL = re.compile(  # on a line of its own
    r"(Primera|Segona|Tercera|Quarta|Única|(?:(?:Vint|Trent|Quarant|Cinquant)[\w-]*|Cinqu|Sis|Set|Vuit|Nov|Des|Onz|Dotz|Tretz|Catorz|Quinz|Setz|Disset|Divuit|Dinov)ena)(?:\.|$)"
)


def _own_headings(lines: list[str], heads: list[tuple[int, re.Match[str]]]) -> list[tuple[int, re.Match[str]]]:
    """The headings without those of articles that an amending act quotes inside its own: words that end in a colon
    introduce them ("Decreto:" introduces the act itself), or their number breaks the longest rising run of numbers."""
    def introduced(at: int) -> bool:
        before = next((x.strip() for x in reversed(lines[:at]) if x.strip()), "")
        return before.endswith(":") and " " in before

    heads = [(i, m) for i, m in heads if not (m[1] and introduced(i))]
    plain = [(i, int(m[1])) for i, m in heads if (m[1] or "").isdecimal()]
    length: dict[int, int] = {}
    for at in reversed(range(len(plain))):
        length[at] = 1 + max((length[k] for k in range(at + 1, len(plain)) if plain[k][1] > plain[at][1]), default=0)
    run: list[int] = []  # of equal runs the latest: the text comes after its index
    for left in range(max(length.values(), default=0), 0, -1):
        run.append(max(at for at, n in length.items() if n == left and (not run or at > run[-1] and plain[at][1] > plain[run[-1]][1])))
    own = {plain[at][0] for at in run}
    inside = range(plain[run[0]][0], plain[run[-1]][0]) if run else range(0)  # an annex can have a numbering of its own
    return [(i, m) for i, m in heads if i in own or i not in inside or not (m[1] or "").isdecimal()]


def _dogc_rulings(body: str, line: int | None) -> dict[str, str]:
    """Judgment ("25/2025") -> the note on it, of those that the "Afectacions passives" at the end of a DOGC text report on
    the provision of this line, or on the whole act. The text itself still prints the words that a court annulled."""
    lines = body.splitlines()
    start = next((i for i, x in enumerate(lines) if x.startswith("Afectacions passives")), len(lines))
    begins = [i for i in range(start + 1, len(lines)) if _DOGC_NOTE.match(lines[i])]
    notes = {i: " ".join(" ".join(lines[i:end]).split()) for i, end in zip(begins, [*begins[1:], len(lines)])}
    if line is not None and line > start:
        notes = {i: notes[i] for i in [i for i in begins if i <= line][-1:]}
    elif line is not None:
        heads = [(i, m) for i in range(start) if (m := DOGC_HEADING.match(lines[i]))]
        above = [(i, m) for i, m in heads if i <= line]
        names = []
        if title := next((m[0] for x in reversed(lines[: line + 1]) if (m := re.match(r"Títol [IVXLCDM]+\b", x))), ""):
            names.append(rf"{title}\b")  # a note on the whole title
        if above:
            at, heading = next(((i, m) for i, m in reversed(_own_headings(lines, heads)) if i <= line), above[-1])
            # "Article 5" is neither 5-1 nor 5 bis, and "Capítol 262-6" is a slip of the gazette for an article.
            named = re.escape(heading[2] or f"Disposició {heading[3]}") if not heading[1] else rf"(?:(?:Article|Capítol) |Articles (?:(?!declara).)*(?<![\d.-])){re.escape(heading[1])}"
            # Some acts print only "Primera" under "Disposicions addicionals": without it the notes on all of that kind count.
            if heading[3] and (ordinal := next((m[1] for x in reversed(lines[at + 1 : line + 1]) if (m := _ORDINAL.match(x.strip()))), "")):
                named += rf"\w* {ordinal}\b"
            names.append(rf"(?:Apartats? \S+ de (?:la |l['’]))?{named}(?![-\d]|{DOGC_BIS})")
        notes = {i: note for i, note in notes.items() if any(re.match(name, note, re.I) for name in names)}
    told: dict[str, str] = {}
    for note in notes.values():
        if _DOGC_DECISION.search(note):
            number = re.search(r"(?:Sentència|STC)\b(?: del (?:Tribunal Constitucional|TC))?\D{0,12}(\d+/\d{4})", note, re.I)  # later ones can be case-law it cites
            ref = number[1] if number else ""
            told[ref] = f"{told.get(ref, '')} {note}".strip()
    return told


def _covers_act(comparison: dict[str, Any], record: dict[str, Any]) -> bool:
    return bool({comparison["id"], *(a["id"] for a in comparison.get("changing_acts") or [])} & acts(record))


def _copied_through(record: dict[str, Any]) -> str | None:
    """How a text reached us, when that was not from the official address."""
    if record.get("via") in COPIES:
        return f"{record['via']}, copied {record.get('copied_at') or record['retrieved_at']}"
    host = re.match(r"https?://([^/]+)", str(record.get("source_url")))
    return f"web archive {host[1]}" if host and host[1] in ("web.archive.org", "arquivo.pt") else None


def _unchecked_journal(record: dict[str, Any]) -> bool:
    return record["kind"] in ("page", "data") and bool(_JOURNALS.search(f"{record.get('source_url')} ") or _JOURNALS.search(f"{record.get('citation_url')} "))


def _of_eu_court(record: dict[str, Any]) -> bool:
    """Whether a judgment of the EU courts was saved in a language whose headings are known."""
    return record["kind"] == "judgment" and str(record.get("celex")).startswith("6") and record.get("lang") in LANGS


def is_legislation(record: dict[str, Any]) -> bool:
    """Whether a stored file is legislation (needs governing-date & applicable checks when events exist)."""
    return record["kind"] in ("law", "comparison")


def _rule_places(app_body: str, quote: str) -> list[int]:
    """The lines under the transitional rules where a `#rule` quotation stands. Raises Problem unless it is a sentence of the law there."""
    words, generated = flat(quote).lower().strip(". "), passages.NO_RULES.lower().strip(". ")
    if words in generated or generated in words:
        raise Problem("`#rule` quotes generated diagnostic text, not an official transitional provision")
    parts = passages.read(app_body)
    try:
        places = locate_all(app_body, quote)
    except Problem:
        raise Problem(f"`#rule` quotation not found word for word under transitional rules: {cut(quote)}") from None
    places = [line for line in places if passages.at(parts, line).rule]
    if not places:
        raise Problem("`#rule` must quote a passage under the transitional rules, not the article itself")
    not_corrected(quote, corrected_pairs(app_body), app_body)
    lines = app_body.splitlines()
    if any(_only_a_title(lines, line, quote) for line in places):  # words that a title has too decide nothing
        raise Problem(_TITLE_ONLY)
    return places


# ---------------- verification ----------------


@dataclass(frozen=True)
class Source:
    """A stored file. Its record says what is known about the law in it, also when the text was extracted from a PDF."""

    path: Path
    body: str
    record: dict[str, Any] = field(repr=False)

    @property
    def key(self) -> Path:
        return self.path.resolve()

    @property
    def kind(self) -> str:
        return self.record["kind"]

    @property
    def is_comparison(self) -> bool:
        return self.kind == "comparison"


@dataclass
class Citation:
    """One link of the answer, `[label](path#frag,frag)`, with the quotations found in its file."""

    rel: str
    source: Source
    frags: tuple[str, ...]
    quotes: list[tuple[list[int], str]] = field(default_factory=list)  # (lines where it starts, words)

    @property
    def target(self) -> str:
        return "#".join((self.rel, ",".join(self.frags))).rstrip("#")

    def __post_init__(self) -> None:
        self.roles = {f.lower() for f in self.frags}
        self.gaps = {f.lower() for f in self.frags if _GAP.fullmatch(f)}
        self.only_gaps = bool(self.frags) and self.gaps == self.roles
        self.is_rule = "rule" in self.roles and self.source.is_comparison
        self.proves = self.is_rule or "annulment" in self.roles  # a rule or an annulment, not the wording of a date
        self.names_only = self.source.is_comparison and (self.only_gaps or not self.frags)  # points at a comparison or a gap in it


def _provision(source: Source, p: passages.Passage) -> tuple[str, str]:
    """(act, block) of a passage, the same in every file: a text saved by itself, the wordings of a comparison and its rules."""
    return (p.act or str(source.record.get("id")), p.provision)


def unique(links: Iterable[Citation | None]) -> list[Citation]:
    return list({id(c): c for c in links if c}.values())


def _dated_acts(c: Citation | None) -> set[str]:
    """The act a citation gives a dated wording of."""
    return acts(c.source.record) if c and is_legislation(c.source.record) else set()


class _Check:
    """The state of one verification. Each step adds problems; none of them ends it."""

    def __init__(self, base: Path, events: dict[str, str], general: bool) -> None:
        self.base, self.events, self.general = base, events, general
        self.problems: list[dict[str, str]] = []
        self.warnings: list[str] = []
        self.undated: list[str] = []  # files of the law of other countries, of which no program knows the dates
        self.dependencies: dict[str, dict[str, Any]] = {}
        self.sources: dict[str, Source | None] = {}  # by the path in the link; None: unreadable
        self.opened: dict[Path, tuple[str, dict[str, Any]]] = {}
        self.told_gaps: set[tuple[Path, str]] = set()
        self.judgments: set[str] = set()  # doc_key of every judgment cited
        self.corrigenda: dict[str, set[str]] = {}  # number -> languages cited
        self.corrections: dict[str, list[tuple[str, str]]] = {}  # act -> (wrong, right) words from the corrigenda cited
        self.rules_quoted: set[Path] = set()
        self.annulments_told: set[tuple[str, str, str]] = set()  # (act, provision, doc_key) of the judgments that quoted notes name
        self.notes_quoted: set[Path] = set()
        self.quoted = ""  # every quotation of the answer
        self.rule_lines: list[tuple[Citation, list[int]]] = []  # where each quoted rule stands
        self.comparisons: dict[Path, tuple[Source, bool]] = {}  # every one the answer rests on; True: a rule has to be quoted

    def problem(self, where: str, text: str) -> None:
        if (entry := {"where": where, "problem": text}) not in self.problems:
            self.problems.append(entry)

    def depend(self, rel: str, record: dict[str, Any], quote: str | None = None) -> None:
        entry = self.dependencies.setdefault(rel, {"file": rel, "sha256": record["sha256"], "quotes": [], "placed": []})
        if quote and quote not in entry["quotes"]:
            entry["quotes"].append(quote)

    def place(self, rel: str, source: Source, line: int, quote: str, day: str = "") -> None:
        """Keep the provision and the date a quotation was checked for, so that a recheck looks in the same place."""
        when = "today" if day and day not in self.events.values() else day
        at = {"quote": quote, "day": when, **standing(source.body, line)}
        if at not in (placed := self.dependencies[rel]["placed"]):
            placed.append(at)

    def shown(self, source: Source) -> str:
        return Path(os.path.relpath(source.path, self.base)).as_posix()

    # -- 1. load every file the answer links to

    def load(self, rel: str) -> None:
        path = self.base / rel
        try:
            body, record = read_source(path)
        except Problem as exc:
            self.sources[rel] = None
            return self.problem(rel, str(exc))
        self.depend(rel, record)
        try:
            source = Source(path, body, self._with_origin(rel, path, record))
        except Problem as exc:
            self.sources[rel] = None
            return self.problem(rel, str(exc))
        self.sources[rel] = source
        known = source.record
        if _unchecked_journal(known):
            self.problem(rel, f"{rel} comes from an official journal without saying what it is, so its dates and status cannot be checked: fetch it with `fazan law boe text`, `fazan law eu text` or `fazan law es dogc text`")
        if source.kind == "judgment":
            self.judgments |= {doc_key(str(known[k])) for k in ("id", "boe_id") if known.get(k)}
            # For a note that gives no id: the number of the decision, from its title or its ECLI.
            self.judgments |= {*passages.rulings(known["title_line"])[:1], *(f"{number}/{year}" for year, number in re.findall(r"ECLI:ES:TC:(\d{4}):(\d+)", body[:300]))}
        if is_legislation(known) and not jurisdiction(known):
            self.problem(rel, f"{rel} does not say whose law it holds, so its dates and status cannot be checked: fetch it again")
        if known.get("lang", "ENG") not in LANGS and (source.kind in ("law", "corrigendum") and jurisdiction(known) == "eu" or source.is_comparison):
            self.problem(rel, f"{rel} is in {known['lang']}: articles, dates and corrections of EU law are only recognised in {', '.join(LANGS)}, so nothing in it can be checked. Fetch it with `--lang` and one of these")
        elif source.kind == "corrigendum":
            pairs = corrected_pairs(body)
            if not pairs:
                self.warnings.append(f"{rel}: no wrong and corrected words could be read in this corrigendum; compare them by hand")
            self.corrigenda.setdefault(known["celex"], set()).add(str(known.get("lang")))
            self.corrections.setdefault(corrected(known["celex"]), []).extend(pairs)

    def _with_origin(self, rel: str, path: Path, record: dict[str, Any]) -> dict[str, Any]:
        """The record of a text, with what is known about the download it was made from."""
        if str(record.get("source_url")).startswith("file://"):  # pdf-extract
            pdf = Path(record["source_url"].removeprefix("file://").partition("#")[0])
            origin = load_manifest(pdf.parent).get(pdf.name)
            if not origin:
                self.problem(rel, f"{rel} was extracted from {pdf.name}, which has no download record; import it with `fazan sources add` or fetch via `law`/`coi`")
                return record
            if not pdf.is_file():
                self.problem(rel, f"source PDF {pdf.name} for {rel} is missing on disk")
            elif not record.get("source_sha256") == origin.get("sha256") == hashlib.sha256(pdf.read_bytes()).hexdigest():
                self.problem(rel, f"{pdf.name} was replaced or modified after {rel} was extracted: run pdf-extract again")
            # What is known about the law comes from the download, not from the day its text was extracted.
            return {**record, **{k: v for k, v in origin.items() if k not in _FILE_KEYS}, "kind": kind_of(origin, "")}
        if record.get("derived_from") and record.get("source_sha256"):
            original = path.parent / str(record["derived_from"])
            if original.is_file() and hashlib.sha256(original.read_bytes()).hexdigest() != record["source_sha256"]:
                self.problem(rel, f"source file {original.name} for {rel} was modified after download")
        return record

    def cite(self, links: list[dict[str, Any]]) -> list[Citation | None]:
        """The citation each link of a paragraph makes. Equal links make one; None: the file cannot be read."""
        seen: dict[tuple[str, tuple[str, ...]], Citation] = {}
        out: list[Citation | None] = []
        for lk in links:
            source, key = self.sources[lk["path"]], (lk["path"], tuple(lk["frags"]))
            out.append(seen.setdefault(key, Citation(lk["path"], source, key[1])) if source else None)
        return out

    def tell_gaps(self, c: Citation) -> None:
        recorded = {gap_id(g) for g in (c.source.record.get("gaps") or [] if c.source.is_comparison else may_lack(c.source.record))}
        for gap in c.gaps:
            if gap in recorded:
                self.told_gaps.add((c.source.key, gap))
            else:
                self.problem(c.rel, f"`#{gap}` does not match any open gap recorded in {c.rel}")

    # -- 2. bind each quotation to a file cited in its own paragraph

    def disclose(self, c: Citation, words: str) -> None:
        record = c.source.record
        self.check_origin(c.rel, c.source)
        if not self.general and "act_status" not in record and is_national_law(str(record.get("citation_url") or "")):
            self.undated.append(c.rel)
        copy = _copied_through(record)
        if copy and "copy" not in c.roles and not _COPY_WORDS.search(words):
            self.problem(c.rel, f"{c.rel} is a copy ({copy}), not the live official page: disclose that it is a copy or add `#copy`")
        if record.get("publication") or "told_later" in record:  # a document as published: what it cannot show of today's law
            self.warnings += [f"{c.rel}: {gap}" for gap in record.get("gaps") or []]
        for told in record.get("told_later") or []:  # what the list of the publisher says that later decisions did to this one
            self.warnings.append(f"{c.rel}: another place of the publisher's list speaks of this decision. Read it, and say in the answer when the decision no longer holds: {told[:600]}")
        if c.source.kind == "data" and record.get("portal"):
            self.warnings.append(f"{c.rel} is a file from an open data portal and no official text of a law: use it for facts and figures only")
        if record.get("machine_read"):
            self.warnings.append(f"{c.rel}: these words were read by a machine from pictures of the pages, with some letters wrong; compare each quotation with the PDF")
        if record.get("identity") == "unconfirmed":
            self.warnings.append(f"{c.rel}: the document does not clearly name itself; check its title")
        if "corrigendum" in c.roles and c.source.kind != "corrigendum":
            self.problem(c.rel, f"`#corrigendum` may only be used on an official corrigendum file (`R(...)`), not {c.rel}")

    def check_origin(self, name: str, source: Source) -> None:
        """Law and judgments have to say that they come from the official source, not from somebody who publishes them again."""
        told = official(source.record)
        if told is False:
            self.problem(name, f"{name} is not from an official source in the registry: use it as a lead and cite the official text")
        elif told is not True and source.kind in ("law", "comparison", "corrigendum", "judgment"):
            self.problem(name, f"{name} does not say that it comes from the official source: use it as a lead and cite the official text")

    def bind(self, where: str, unit: Unit, links: list[Citation | None]) -> None:
        """Tie each quotation to the links it stands beside, and check it for everything they claim."""
        nearby = beside(unit)
        anywhere = [i for i, _ in enumerate(links)]
        for n, (quote, short) in enumerate(unit.quotes):
            near_it = nearby.get(n)
            found: dict[int, list[int] | Superseded] = {}  # link -> the lines with these words
            why = f"quotation not found in any source cited in this paragraph: {cut(quote)}"
            without: list[int] = []  # links that stand as near, and do not have the words
            unheld: list[int] = []  # one link of each side that has to have them too, and does not
            for group in near_it.groups if near_it else [anywhere]:
                before = len(found)
                for i in group:
                    if (c := links[i]) is None:
                        continue
                    try:
                        found[i] = self._places(c, quote, short)
                    except Superseded as exc:
                        found[i] = exc
                    except Problem as exc:
                        why = str(exc)
                        without.append(i)
                if near_it and near_it.each:
                    if len(found) == before:
                        unheld += [i for i in group if links[i] and not links[i].names_only][:1]
                elif found:
                    break
            if near_it:
                own = {i for group in near_it.groups for i in group}
                taken = {i for m, another in nearby.items() if m != n and another.near for group in another.groups for i in group} - own
                sentence = [i for group, around in zip(near_it.groups, near_it.sentences) if found.keys() & group for i in around]
                near = [links[i] for i in without]
                held_in = [(links[i], places) for i, places in found.items() if not isinstance(places, Superseded)]
                other = next((c for c in near if any(self._other_wording(c, holder, places) for holder, places in held_in)), None)
                # A date in the sentence of a rule says that the rule was the law then, unless it stands with words of its own.
                other = other or next((links[i] for i in sentence if links[i] and i not in taken and any(self._later_rule(links[i], holder, quote) for holder, _ in held_in)), None)
                if found and unheld:
                    other = links[unheld[0]]
                elif not found and near and why != _TITLE_ONLY and (held := self._held_by(links, quote, short)) is not None:
                    other, found = near[0], {held: []}
                if other:
                    self.problem(where, f"these words are not in {other.target}, the link beside them, but in {next(links[i] for i in sorted(found) if links[i] is not other).target}: put each quotation beside its own link, and a rule in its own sentence: {cut(quote)}")
                    continue
            if not found:
                self.problem(where, why)
            # A link that only names a file, or a gap in it, claims the words when nothing else beside them has them.
            mine = [i for i in found if not links[i].names_only] or list(found)
            for i, c in {id(links[i]): (i, links[i]) for i in mine}.values():
                self._claim(where, c, quote, found[i], [links[k] for k in (*found, *without)])
                self.doubt(where, c, unit, i, quote, found[i])

    def doubt(self, where: str, c: Citation, unit: Unit, link: int, quote: str, places: list[int] | Superseded) -> None:
        """What a reader has to look at, although the words are right."""
        if isinstance(places, Superseded) or not places:
            return
        body, label = c.source.body, unit.links[link]["label"]
        if is_legislation(c.source.record) and not c.proves and len(places) > 1 and (days := self.governing_days(c)):
            fits = [min(self._fits(c.source, at, day) for day in days) for at in places]
            places = [at for at, fit in zip(places, fits) if fit == min(fits)]  # the wording of the date named, not of another
        line = next((at for at in places if not doubts.of_label(label, body, at, quote)), places[0])
        for told in (
            doubts.of_quotation(body, quote, line, self.quoted),
            doubts.of_line_end(body, quote, line),
            "" if c.is_rule else doubts.of_label(label, body, line, quote),
            doubts.of_speaker(body, places, quote, LINK.sub(r"\1", unit.text), eu_court=_of_eu_court(c.source.record)) if c.source.kind == "judgment" or c.source.record.get("advice") else "",
            self._paragraph_doubt(c.source, places, quote, LINK.sub(r"\1", unit.text), label),
            doubts.of_publication(c.source.record, body, places, quote, unit.text) if c.source.record.get("publication") else "",
        ):
            if told:
                self.warnings.append(f"{where}: {told}")

    @staticmethod
    def _paragraph_doubt(source: Source, places: list[int], quote: str, paragraph: str, label: str) -> str:
        """Whether the answer names another paragraph of a judgment, or of the advice to a court, than the one with these words."""
        record, celex = source.record, str(source.record.get("celex") or "")
        if source.kind != "judgment" and not record.get("advice") and not celex.startswith("6"):
            return ""
        ends = last_lines(source.body, quote)
        return doubts.of_paragraph(source.body, [(at, ends.get(at, at)) for at in places], quote, paragraph, label, celex=celex, sign=bool(celex or record.get("itemid")))

    def _held_by(self, links: list[Citation | None], quote: str, short: bool) -> int | None:
        """The first link of the paragraph that has these words."""
        for i, c in enumerate(links):
            try:
                if c and self._places(c, quote, short) is not None:
                    return i
            except Superseded:
                return i
            except Problem:
                continue
        return None

    def _claim(self, where: str, c: Citation, quote: str, places: list[int] | Superseded, together: list[Citation]) -> None:
        if c.source.kind == "corrigendum" and {corrected(c.source.record["celex"])} & {a for other in together for a in _dated_acts(other)}:
            try:  # beside the act and its correction, the words are given as those of the act
                not_corrected(quote, corrected_pairs(c.source.body), c.source.body)
            except Superseded as exc:
                places = exc
        if isinstance(places, Superseded):
            return self.problem(where, str(places))
        if c.is_rule:
            self.rules_quoted.add(c.source.key)
            self.rule_lines.append((c, places))
            self.depend(c.rel, c.source.record)
            self.place(c.rel, c.source, places[0], quote)
        elif c.proves:
            self.annulments_told |= self._annulments_in(c.source, quote)
            self.notes_quoted.add(c.source.key)
        else:
            c.quotes.append((places, quote))
        self.depend(c.rel, c.source.record, quote)

    def _other_wording(self, c: Citation, holder: Citation, places: list[int]) -> bool:
        """Whether a link beside the words of another link's file gives the law of some date for the provision they are
        from. With a rule, both links claim the words, whatever provision the rule stands in."""
        if c.proves or c.names_only or holder.proves and not holder.is_rule or not _dated_acts(c) & _dated_acts(holder):
            return False
        there = {p.provision for p in passages.read(c.source.body) if p.provision}
        here = {passages.at(passages.read(holder.source.body), line).provision for line in places} - {""}
        return holder.is_rule or not there or not here or bool(there & here)

    def _later_rule(self, c: Citation, rule: Citation, quote: str) -> bool:
        """Whether a link gives, for some date, the act that a quoted rule decides about or one that changed it, without
        the words of the rule."""
        if not rule.is_rule or c.proves or c.names_only:
            return False
        if not is_legislation(c.source.record) or not _covers_act(rule.source.record, c.source.record):
            return False
        try:
            words = self._places(c, quote, True)
        except Problem:
            return True
        # A comparison holds the words of every date and the rules too: they have to stand under the date of the link.
        return c.source.is_comparison and any(all(self._not_of(c.source, line, day) for line in words) for day in self.governing_days(c))

    @staticmethod
    def _not_of(source: Source, line: int, day: str) -> bool:
        try:
            wording_covers(source.body, source.record, line, day)
        except NotInForce:
            return False
        except Problem:
            return True
        return False

    def _annulments_in(self, source: Source, quote: str) -> set[tuple[str, str, str]]:
        """(act, provision, court decision) for each decision that a quotation from BOE's notes in this file names. One
        judgment can annul parts of several provisions, and the note on one says nothing of the others."""
        notes = [(_provision(source, p), n.removeprefix(passages.BOE_NOTE)) for p in passages.read(source.body) for n in p.notes]
        named = [(provision, frozenset(passages.tells(quote, n))) for provision, n in notes if in_note(n, quote)]
        told = {refs for _, refs in named} - {frozenset()}
        if len(quote) < MIN_QUOTE or len(told) != 1:
            raise Problem(
                f"`#annulment` must quote at least {MIN_QUOTE} characters word for word from a BOE note, with what the court decided and the number or date of its judgment"
                + (f" ({len(told)} different judgments fit these words: quote on to the `Ref.`)" if told else "") + f": {cut(quote, 60)}"
            )
        return {(*provision, doc_key(ref)) for provision, refs in named for ref in refs}

    def _places(self, c: Citation, quote: str, short: bool) -> list[int]:
        """The lines of a link's file with these words, none for an annulment. Raises Problem when it does not have them for what the link proves."""
        source = c.source
        if c.is_rule:
            return _rule_places(source.body, quote)
        if c.proves:
            self._annulments_in(source, quote)
            return []
        places = locate_all(source.body, quote, allow_short=short)
        if source.kind != "corrigendum":
            not_corrected(quote, [*corrected_pairs(source.body), *(pair for act in acts(source.record) for pair in self.corrections.get(act, []))], source.body)
        return places

    # -- 3. what each citation claims

    def admit(self, c: Citation, unit_has_quotes: bool) -> list[tuple[Citation, list[int], str | None]]:
        """Check the purpose a link names. Returns the wordings of law it claims, each with its lines and words (None: the file as a whole)."""
        source, annulled = c.source, any(p.annulled for p in passages.read(c.source.body))
        if source.is_comparison:
            try:
                self.comparison_for(source, None)  # made for these events?
                self.rest_on(source, source.record.get("decision") == "choose")
            except Problem as exc:
                self.problem(c.rel, str(exc))
        if "rule" in c.roles:
            if not source.is_comparison:
                self.problem(c.rel, f"`#rule` must cite an `applicable` file, not {c.rel}")
            elif dates := c.roles - {"rule", "copy"} - c.gaps:
                self.problem(c.rel, f"`#rule` and `#{min(dates)}` claim different things: give each its own link and quotation")
            elif not unit_has_quotes:
                self.problem(c.rel, f"`#rule` citation to {c.rel} has no quoted deciding sentence in the same paragraph")
            return []
        if c.roles & {"case", "fact"} and is_legislation(source.record):
            self.problem(c.rel, f"`#case`/`#fact` cannot exempt legislation ({c.rel}) from date and applicability checks")
            return []
        if c.roles == {"annulment"} and annulled:
            if source.key not in self.notes_quoted:
                self.problem(c.rel, f"`#annulment` citation to {c.rel} must quote the BOE annulment note ({MIN_QUOTE}+ characters)")
            return []
        if c.roles == {"corrigendum"} and source.kind == "corrigendum" or not is_legislation(source.record):
            return []
        if c.names_only and not c.quotes:
            return []
        return [(c, places, quote) for places, quote in c.quotes] or [(c, [], None)]

    def comparison_for(self, source: Source, line: int | None) -> Source:
        """The `applicable` file that compares this act, and the provision at this line, for the events of the case."""
        name, record = source.path.name, source.record
        if source.is_comparison:
            missing = {k: v for k, v in self.events.items() if record.get("events", {}).get(k) != v}
            if missing:
                raise Problem(f"{name} was made without these events: {missing}")
            return source
        found: list[Source] = []
        other: list[str] = []
        for file, listed in load_manifest(source.path.parent).items():
            if listed.get("version_or_as_of") != "applicable" or not self.events.items() <= (listed.get("events") or {}).items() or not _covers_act(listed, record):
                continue
            path = source.path.parent / file
            try:
                if path not in self.opened:
                    self.opened[path] = read_source(path)
            except Problem:
                continue
            why = same_provision(self.opened[path], source.body, record, line)
            if why:
                other.append(f"{file} {why}")
            else:
                found.append(Source(path, *self.opened[path]))
        if not found and other:
            raise Problem(f"no matching `applicable` file for {name}: {other[0]}")
        if not found:
            events = " ".join(f"--event {k}={_law._iso_date(v)}" for k, v in self.events.items())
            act = f"{record.get('id') or record.get('celex')}" + ("" if name.endswith("_diario.md") else " ARTICLE")  # an instruction is compared whole
            raise Problem(f"no `applicable` comparison in {source.path.parent.name}/ covers {name} for these events; run `fazan compare {act}` in the case folder, or `fazan law boe|eu|<country> applicable ... {events}`")
        # Prefer the act itself over one that only changed by it, then the same events, then one the answer cites.
        cited = {s.key for s in self.sources.values() if s}
        for better in (lambda s: s.record.get("id") in acts(record), lambda s: s.record.get("events") == self.events, lambda s: s.key in cited):
            found = [s for s in found if better(s)] or found
        if len({s.record.get("decision") for s in found}) > 1:
            raise Problem(f"ambiguous `applicable` comparisons with conflicting decisions ({', '.join(s.path.name for s in found)}): cite the intended one explicitly")
        return max(found, key=lambda s: s.record.get("retrieved_at") or "")

    def rest_on(self, comparison: Source, needs_rule: bool) -> None:
        """Every comparison an answer cites, for whatever purpose, has to be complete and its gaps addressed."""
        name = self.shown(comparison)
        if dropped := {k: v for k, v in (comparison.record.get("events") or {}).items() if k not in self.events}:
            told = f"{name} was made for a date that is not in this check ({', '.join(f'{k} {_law._iso_date(v)}' for k, v in dropped.items())}): put it back under [events] in case.toml, or run `fazan compare` again if it was wrong"
            if self.general:
                self.problem(name, told)
            elif told not in self.warnings:
                self.warnings.append(told)
        before = self.comparisons.get(comparison.key, (comparison, False))[1]
        self.comparisons[comparison.key] = (comparison, before or needs_rule and not self.general)

    def governing_days(self, c: Citation) -> list[str]:
        """Every date the link names: the wording is claimed for each of them."""
        today = day_of(c.source.record)
        if self.general:
            return [today]
        days = []
        for f in c.frags:
            if f in self.events:
                days.append(self.events[f])
            elif f.lower() == "today":
                days.append(today)
            elif re.fullmatch(r"\d{4}-?\d{2}-?\d{2}", f) and f.replace("-", "") in {*self.events.values(), today}:
                days.append(f.replace("-", ""))
        return list(dict.fromkeys(days))

    def check_wording(self, c: Citation, places: list[int], quote: str | None) -> None:
        """One wording of the law, for each date the link names."""
        days = self.governing_days(c)
        purposes = {"rule", "annulment", "copy", "case", "fact", "corrigendum", "today"} | c.gaps
        for f in c.frags:  # a date that is not one of the case must not pass unseen beside one that is
            if f not in self.events and f.lower() not in purposes and (not self.general or re.fullmatch(r"\d{4}-?\d{2}-?\d{2}", f)) and f.replace("-", "") not in {*self.events.values(), day_of(c.source.record)}:
                self.problem(c.rel, f"`#{f}` in the link to {c.rel} is no date of this case ({', '.join((*self.events, 'today'))})")
        if not days:
            self.problem(c.rel, f"dated law citation {c.rel} needs a governing-date fragment ({', '.join(f'#{k}' for k in (*self.events, 'today'))})" + ("" if self.general or c.source.record.get("version_or_as_of") == "applicable" else ". It is also one wording only: cite the file that `fazan compare` makes for the dates of the case"))
        for day in days:
            self._check_day(c.rel, c.source, places, quote, day)

    def _check_day(self, rel: str, source: Source, places: list[int], quote: str | None, day: str) -> None:
        # The same sentence can stand in several wordings: the answer means the one of its date.
        line = min(places, key=lambda at: self._fits(source, at, day)) if len(places) > 1 else places[0] if places else None
        self._check_corrigenda(rel, source)
        if told := source.record.get("start_in_text"):
            self.warnings.append(f"{rel}: BOE gives no start date for this act; the one used is read from its own words: {told[:200]}")
        old = (datetime.strptime(_law._today8(), "%Y%m%d") - datetime.strptime(day_of(source.record), "%Y%m%d")).days
        if old > MAX_AGE and day == day_of(source.record) and day not in self.events.values():
            told = f"{rel} was downloaded {old} days ago, on {_law._iso_date(day)}, so it does not show today's law: fetch it again"
            if self.general:
                self.problem(rel, told)
            else:
                self.warnings.append(told)
        if self.general and not source.is_comparison:
            self.warnings += [f"{rel}: {gap}" for gap in source.record.get("gaps") or []]
        if self.general and line is not None and "act_status" in source.record:
            for note, starts in _told_later("\n".join(passages.at(passages.read(source.body), line).notes), day):
                self.warnings.append(f"{rel}: BOE prints this wording, but says that part of it starts {f'on {_law._iso_date(starts)}' if starts else 'only on a condition'}, so the words quoted may not be the law yet: {note[:300]}")
        if self.general and (state := source.record.get("estado_consolidacion")) and state != "Finalizado":
            self.warnings.append(f"{rel}: BOE marks its text of this act as out of date ({state}), so a newer wording can be missing: look for later changes in the official gazette")
        comparison = None
        if not self.general:
            try:
                comparison = self.comparison_for(source, line)
                self.depend(self.shown(comparison), comparison.record)
                if quote:
                    not_corrected(quote, corrected_pairs(comparison.body), source.body)
                    self._same_as_compared(rel, source, line, quote, day, comparison)
            except Problem as exc:
                self.problem(rel, str(exc))
        self._check_annulment(rel, source, line, comparison)
        if self.general and self._dogc_covers(rel, source.record, day):
            return
        over = False
        try:
            wording_covers(source.body, source.record, line, day, compared=comparison is not None)
        except NotInForce as exc:
            over = True
            if self.general:
                self.problem(rel, str(exc))
            elif isinstance(exc, NotYet) and comparison is not None and not comparison.record.get("rules_found"):
                self.problem(rel, f"this act had not started on {_law._iso_date(day)}, and no rule was found that applies it to earlier facts: quote the law of that day, or cite this one for a later date such as `#today`")
        except Problem as exc:
            self.problem(rel, str(exc))
        for gap in may_lack(source.record) if comparison is None else ():  # a comparison has these among its own gaps
            if (source.key, gap_id(gap)) not in self.told_gaps:
                self.problem(rel, f"{rel} may lack a change: {gap[:300]}. Say so in the answer, with a link to `{rel}#{gap_id(gap)}`")
        if comparison is not None:
            self.rest_on(comparison, over or comparison.record.get("decision") == "choose")
        if quote and line is not None:
            self.place(rel, source, line, quote, day)

    def _same_as_compared(self, rel: str, source: Source, line: int | None, quote: str, day: str, comparison: Source) -> None:
        """A text saved by itself and the comparison of the same provision must not have different words for one date."""
        one, other = source.record, comparison.record
        if source.is_comparison or line is None or other.get("id") not in acts(one) or not other.get("article"):
            return
        if False in (one.get("consolidated"), other.get("consolidated")) or other.get("lang") not in (None, one.get("lang")):
            return
        if passages.at(passages.read(source.body), line).heading.startswith("### CORRIGENDUM"):
            return  # the comparison prints it under the rules
        parts = passages.read(comparison.body)
        then = day if day in self.events.values() else day_of(other)
        dated = [p for p in parts if p.heading and not p.rule and then in p.days]
        try:
            held = [passages.at(parts, at) for at in locate_all(comparison.body, quote, allow_short=True)]
        except Problem:
            held = []
        if dated and not any(p in dated for p in held):
            self.problem(rel, f"{rel} and {self.shown(comparison)} have different words for {_law._iso_date(then)}, and these stand only in the first: {cut(quote, 60)}. Fetch the text again, compare again, and quote from the comparison")

    def _dogc_covers(self, rel: str, record: dict[str, Any], day: str) -> bool:
        """Whether the answer quotes the date that a consolidated DOGC text prints for its wording. The portal serves only the newest one."""
        since = re.fullmatch(r"(\d{4})(\d\d)(\d\d)", str(record.get("version_or_as_of")))
        if not record.get("dogc") or record.get("wording") != "consolidated" or record.get("status_in_open_data") != "Vigent" or not since or since[0] > day:
            return False
        printed = re.compile(rf"\bVig[eè]ncia {since[3]}/{since[2]}/{since[1]}\b", re.I)
        if not any(printed.search(" ".join(q.split())) for q in self.dependencies[rel]["quotes"]):
            return False
        self.warnings.append(f"{rel}: the dates of this wording rest on the Vigència printed in the PDF; no program checked them, nor later corrections or judgments")
        return True

    def _fits(self, source: Source, line: int, day: str) -> int:
        """How well the wording at this line answers for the day: 0 is in force then."""
        try:
            if not self.general:
                self.comparison_for(source, line)
            wording_covers(source.body, source.record, line, day, compared=True)
        except NotInForce:
            return 1
        except Problem:
            return 2
        return 0

    def _check_corrigenda(self, rel: str, source: Source) -> None:
        for c in source.record.get("corrigenda") or []:
            if c["listed_in_text"] or (c["langs"] and source.record.get("lang") not in c["langs"]) or f"CORRIGENDUM {c['celex']} " in source.body:
                continue
            lang, cited = source.record.get("lang"), self.corrigenda.get(c["celex"], set())
            if cited and lang in c["langs"] and lang not in cited:
                self.problem(rel, f"corrigendum {c['celex']} is cited in {', '.join(sorted(cited))}, but {rel} is in {lang}: only the words of the same language can be compared, fetch it with `--lang {lang}`")
            elif not cited:
                self.problem(rel, f"corrigendum {c['celex']} is not in {rel}: fetch it (`fazan law eu text \"{c['celex']}\"`) and cite it")
        if source.record.get("corrigenda", []) is None and source.record.get("act_status") != "not_applicable":
            self.warnings.append(f"{rel}: the search for corrigenda failed when it was fetched; fetch it again")

    def _check_annulment(self, rel: str, source: Source, line: int | None, comparison: Source | None = None) -> None:
        """Every judgment that BOE reports in the provision, or in the whole file when nothing is quoted, has to be told.

        A judgment on the wording quoted can stand only in the notes of a later one, which the comparison prints."""
        parts = passages.read(source.body)
        wanted = {_provision(source, p) for p in ([passages.at(parts, line)] if line is not None else parts)}
        wanted |= {(act, passages.WHOLE) for act, _ in wanted}
        asked = set(self.annulments_told)
        for file, p in ((file, p) for file in (source, comparison) if file for p in passages.read(file.body)):
            if not p.annulled or _provision(file, p) not in wanted:
                continue
            for ref, note in (p.court_notes or {"": "the source marks it without a note"}).items():
                if doc_key(ref) not in self.judgments and (key := (*_provision(file, p), doc_key(ref))) not in asked:
                    asked.add(key)
                    at = max(note.find(ref), 0)
                    shown = note[max(0, at - 140) : at + 20] if len(note) > 160 else note
                    self.problem(rel, f"a court annulled part of this provision, or limited it{f' ({ref})' if len(ref) < 30 else ''}: cite that judgment, or quote its BOE note with `#annulment`: {shown}")
        for ref, note in (_dogc_rulings(source.body, line) if source.record.get("dogc") else {}).items():
            if ref not in self.judgments and not any(re.search(rf"(?<!\d){ref}", q) and _DOGC_DECISION.search(q) and flat(q) in flat(note) for q in self.dependencies[rel]["quotes"]):
                self.problem(rel, f"a court annulled part of this provision, or limited it ({ref or 'no number given'}): cite that judgment, or quote what the text says of it under \"Afectacions passives\", what the court decided and its number: {note[:160]}")

    # -- 4. the comparisons the answer rests on

    def check_comparison(self, comparison: Source, needs_rule: bool) -> None:
        name, record = self.shown(comparison), comparison.record
        self.check_origin(name, comparison)
        if record.get("edition") != passages.edition(jurisdiction(record)):
            self.problem(name, f"{name} was made by an older version of `applicable`, which could miss rules and judgments: run it again")
        if record.get("decision") == "incomplete":
            self.problem(name, f"{name} is incomplete (see its GAP lines): resolve with another --lang or read by hand; an incomplete comparison cannot pass")
        if any(a.get("rules") is None for a in record.get("changing_acts") or []):
            self.problem(name, f"a transitional rule in {name} could not be read; read it by hand")
        for gap in record.get("gaps") or []:
            if (comparison.key, gap_id(gap)) not in self.told_gaps:
                self.problem(name, f"{name} has an open gap `{gap_id(gap)}`: {gap[:200]}. Address or disclose it with `#{gap_id(gap)}`")
        if needs_rule and comparison.key not in self.rules_quoted:
            if record.get("rules_found"):
                self.problem(name, f"which law applies depends on the date: in {name} the wording or status differs, or one of its {record['rules_found']} rules starts later: quote the deciding sentence with `[...]({name}#rule)`")
            elif NO_RULE not in (record.get("gaps") or []):  # which has to be told, see above
                self.problem(name, f"which law applies depends on the date, and no transitional rule was found in {name}")


def verify(answer_file: Path, events: dict[str, str], *, general: bool = False) -> dict[str, Any]:
    """Mechanically verify a Markdown answer against its cited stored sources."""
    try:
        answer_bytes = answer_file.read_bytes()
        answer = answer_bytes.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        die(f"cannot read {answer_file}: {exc}", EXIT_USAGE, tool=TOOL)

    check = _Check(answer_file.parent, events, general)
    units, bare = parse_units(answer)
    check.quoted = flat(" ".join(quote for u in units for quote, _ in u.quotes))
    check.warnings += doubts.of_dates(answer, events)
    if words := one_word_quotes(answer):
        check.warnings.append(f"not compared, because one word proves nothing: {', '.join(f'\"{word}\"' for word in words)}. Quote the sentence around each, or drop the quotation marks")
    for odd in unread_links(answer):
        check.problem("answer", f"this link cannot be read, so its file is not checked: write `[label](path#date)`: {cut(odd)}")
    for name in named_files(answer):
        rel_name = name.removeprefix("file://")
        if Path(rel_name) == Path("draft.md"):
            continue  # review-only audits may name the top-level user draft file without citing it as official law
        if (check.base / rel_name).is_file():
            check.problem("answer", f"{name} is named without a link that can be read, so it is not checked: write `[label](path#date)`")
    for rel in dict.fromkeys(lk["path"] for u in units for lk in u.links):
        check.load(rel)
    if not check.sources:
        check.problem("answer", "no stored source is cited in the answer (link files with `[label](sources/...)`)")
    cited = [check.cite(u.links) for u in units]
    for c in (c for links in cited for c in unique(links)):
        check.tell_gaps(c)

    claims = []
    for number, (unit, links) in enumerate(zip(units, cited), 1):
        where = f"paragraph {number}"
        if unit.quotes and not unit.links:
            check.problem(where, f"quoted text has no citation in the same paragraph: {cut(unit.quotes[0][0])}")
            continue
        for c in unique(links):
            check.disclose(c, LINK.sub(r"\1", unit.text))
        check.bind(where, unit, links)
        for c in unique(links):
            claims += check.admit(c, bool(unit.quotes))
    for claim in claims:
        check.check_wording(*claim)
    for c, places in check.rule_lines:
        for line in places:
            check._check_annulment(c.rel, c.source, line)
    for comparison, needs_rule in check.comparisons.values():
        check.check_comparison(comparison, needs_rule)

    # Validate any cited `fazan://deadline` records deterministically and check paragraph deadline claims.
    deadline_records: dict[str, dict[str, Any]] = {}
    for rel, src in check.sources.items():
        if src and src.record.get("source_url") == "fazan://deadline":
            from fazan import deadline as deadline_mod

            recomp = deadline_mod.recompute_record(src.record)
            expected_line = f"Last day: {recomp['last_day_human']} ({recomp['last_day']})." if recomp else ""
            if (
                recomp is None
                or recomp["last_day"] != src.record.get("deadline")
                or recomp["grace_day"] != src.record.get("grace_day")
                or expected_line not in src.body
            ):
                check.problem(rel, f"{rel} does not match a recomputed `fazan deadline` result: rerun `fazan deadline`")
            else:
                deadline_records[rel] = src.record
                if recomp.get("possible_days"):
                    check.warnings.append(f"{rel}: the law does not say where this period counted back ends ({' or '.join(recomp['possible_days'].values())}): say so in the answer, or choose with --if-day-off and give the reason")
                if not general and events and str(src.record.get("start") or "").replace("-", "") not in events.values():
                    check.warnings.append(
                        f"{rel}: deadline starts on {src.record.get('start')}, which is not in case.toml events ({', '.join(_law._iso_date(d) for d in events.values())})"
                    )
    dl_problems, dl_warnings = doubts.of_deadlines(units, bare, deadline_records, events=events)
    for where, msg in dl_problems:
        check.problem(where, msg)
    check.warnings += dl_warnings

    return {
        "result": "blocked" if check.problems else "passed",
        "checked_at": now_iso(),
        "answer_file": answer_file.name,
        "answer_sha256": hashlib.sha256(answer_bytes).hexdigest(),
        "events": {} if general else events,
        "general": general,
        "law_of": min((day_of(s.record) for s in check.sources.values() if s and is_legislation(s.record)), default=None),
        "problems": check.problems,
        "warnings": list(dict.fromkeys(check.warnings)),
        "dates_not_checked": list(dict.fromkeys(check.undated)),
        "counted": {"quotations": sum(len(u.quotes) for u in units), "links": sum(len(u.links) for u in units)},
        "without_a_quotation": bare,
        "dependencies": list(check.dependencies.values()),
        "means": "Every quoted passage, wording date, corrigendum, annulment and gap was checked by program against the cited stored texts. Not checked: whether a passage supports the legal conclusion, and whether contrary authority is missing.",
    }


def save_report(answer_file: Path, events: dict[str, str], *, general: bool = False, report: dict[str, Any] | None = None) -> dict[str, Any]:
    """Check, and leave the report beside the answer, where `recheck` looks for it."""
    data = report if report is not None else verify(answer_file, events, general=general)
    target = answer_file.with_suffix(".check.json")
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(target)
    return data


def cmd_verify(a: argparse.Namespace) -> None:
    if a.general and a.event:
        die("Specify either --general or --event, not both", EXIT_USAGE, tool=TOOL)
    if not a.general and not a.event:
        die("Specify --event name=YYYY-MM-DD (repeat for each dated fact) or --general", EXIT_USAGE, tool=TOOL)
    events = parse_events(a.event or []) if not a.general else {}
    report = save_report(Path(a.answer), events, general=a.general)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    raise SystemExit(EXIT_OK if report["result"] == "passed" else EXIT_BLOCKED)


def main() -> None:
    ap = Parser(prog="fazan evidence", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("verify", help="Check a Markdown answer directly against its cited stored texts; exit 1 if blocked")
    p.add_argument("answer", help="the answer in Markdown; cited paths are relative to its folder")
    p.add_argument("--event", action="append", help="dated fact of the case, name=YYYY-MM-DD; repeat for each one")
    p.add_argument("--general", action="store_true", help="general legal question without dated case facts (today's law)")
    p.set_defaults(fn=cmd_verify)
    p = sub.add_parser("recheck", help="Re-download sources for a checked answer (`answer.md`) or a sources folder (`./sources`) and report changes")
    p.add_argument("target", help="checked Markdown answer (`answer.md`) or sources directory (`./sources`)")
    p.set_defaults(fn=cmd_recheck)
    a = ap.parse_args()
    run_cli(lambda: a.fn(a))


if __name__ == "__main__":
    main()
