"""Statutes of US states: `fazan law us-tx search|text|applicable`, with the code of the state in place of us-tx.

The table `us_states_table.STATES` names the states. Here stands what they share: how a section is asked for, what counts as
proven, the comparison, and the rules in the acts that changed a section. A state has a reader of its own in a module named by its
code, `State.reader`. The readers prove the wording of a day in one of these ways:

  by_date   the source gives the text of any day (Texas; New York, by the day of publication), or each version with its first and last day (Missouri, Utah)
  editions  the source has an edition a year, and the acts tell when a change between two started (Florida; Iowa, by `us_states_editions`, Iowa and Indiana, Indiana and Connecticut, Minnesota, Maryland, Montana)
  notes     the source has today's text, and a dated history proves it back to the last change (Pennsylvania, Virginia, Louisiana, South Carolina, Delaware, Kansas, South Dakota, West Virginia, Oklahoma, Maine, Vermont)
  archives  the source has copies taken on known days, with the start of each text; one between two copies is missing (California).

The regulations of a state stand beside its statutes under the same code, with a row in `us_states_table.REGULATIONS`, numbers of their
own (us-ia/iac-875/4.2) and a reader of their own, `us_regs_ia`.

What is not proven is told as an open point that blocks, and no words are shown for that day. Whether a change covers a lease,
an accident or a suit from before it often stands only in the act that made it. Such acts are read where the history of the
section names them and the state gives them lightly; the others are named with their address.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import difflib
from functools import cached_property
import importlib
import re
from typing import Any, Iterable

from fazan import _law, applicable
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT, Stop, cached_get, die, emit, info, now_iso, safe_filename, write_artifact
from fazan.act import recognise
from fazan.passages import RULES, SECTION, heading, note
from fazan.pdfium import Cuts
from fazan.stored import completeness
from fazan.us import us_dates
from fazan.us_states_table import REGULATIONS, STATES, State, written

TOOL = "law"
LIMITS = (
    "court rulings, federal law that goes before the law of a state, and the rules of cities and counties are not shown here. "
    "Say in the answer whether you looked for them"
)
OUR_NOTE = note("Fazan")
MAX_ACTS = 4  # acts read for the rules of one comparison
MAX_RULES = 8  # provisions printed of one act
MAX_LISTED = 12
NO_WORDS, UNREAD = "[no words on this date]", "[not known]"


@dataclass(frozen=True)
class Page:
    body: bytes
    url: str
    retrieved: str
    status: int
    headers: dict[str, str] = field(default_factory=dict, compare=False, repr=False)


def fetch(state: State, url: str, *, ttl_s: int = _law.FRESH_S, **how: Any) -> Page:
    """One answer of a state's site, at the pace of its row."""
    status, body, headers, address = cached_get(url, timeout=60.0, ttl_s=ttl_s, min_interval_s=state.pace, tool=TOOL, **how)
    return Page(body, address, headers[RETRIEVED_AT], status, headers)


def flat(words: str) -> str:
    return " ".join(words.split())


@dataclass(frozen=True)
class Change:
    """An act that the history of a section names."""

    name: str  # "Acts 2019, ch. 629 (S.B. 1414)"
    key: str  # the same without spaces
    made: str  # the day or only the year of the act
    starts: str  # the day it took effect, "" when the source does not say it
    page: str  # its address for people
    text: str = ""  # the address where the program can read it, "" when there is none

    @property
    def when(self) -> str:
        return f"in effect from {_law._iso_date(self.starts)}" if self.starts else f"of {_law._iso_date(self.made) if len(self.made) == 8 else self.made}, without a day of its start in the history"

    @property
    def about(self) -> str:
        """The day to sort it by. Of an act with only a year the last day, so that it is not taken for older than it is."""
        return self.starts or (self.made if len(self.made) == 8 else f"{self.made}1231")


@dataclass(frozen=True)
class Wording:
    """What a section said on a day."""

    state: str  # in_force, not_yet_in_force, not_in_force, or unknown when the source does not prove the day
    marks: tuple[str, ...]
    title: str = ""
    lines: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()  # of the source, with its history
    unread: str = ""  # why the words are not proven: blocks
    open: tuple[str, ...] = ()  # for the reader to judge
    changes: tuple[Change, ...] = ()
    page: Page | None = None
    part: str = ""  # tells two texts with one number apart

    @property
    def plain(self) -> str:
        """To compare two days: without the breaks of lines and the kind of quotation marks and dashes, which editions change."""
        words = flat(" ".join([self.state, *self.lines]))
        return re.sub(r"\s*(?:--|[–—])\s*", "-", words.translate({0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"'}))


def unknown(why: str, **more: Any) -> Wording:
    return Wording("unknown", ("CHECK: the source does not prove the words of this date",), unread=why, **more)


def absent(state: str, why: str, **more: Any) -> Wording:
    mark = {"not_yet_in_force": "NOT YET IN FORCE", "not_in_force": "NOT IN FORCE"}[state]
    return Wording(state, (f"{mark} on this date: {why}",), **more)


class Reader:
    """One section of a state's statutes, or one of its regulations. A state fills in what stands below."""

    def __init__(self, state: State, act: str, section: str) -> None:
        self.state, self.act, self.section = state, act, section

    # what a state has to say

    @staticmethod
    def search(state: State, query: str) -> list[dict[str, str]]:
        raise NotImplementedError

    piece = "Section"  # what `rules` gives of an act, for its heading
    chapter = ""  # the part of a code in which the section stands, when its number tells it

    @property
    def link(self) -> str:
        """The address of the section for people."""
        raise NotImplementedError

    def read(self, days: list[str]) -> dict[str, list[Wording]]:
        """The section on each day, several when two texts have its number. Ends the run (exit 3) when it is on none of them, nor today."""
        raise NotImplementedError

    def act_text(self, change: Change) -> str | None:
        """The words of an act, a line for each of its lines. None: the source does not have it."""
        raise NotImplementedError

    def stale(self, day: str) -> str:
        """Why a change that already holds on a day can be missing from the source, "" when none can."""
        return ""

    @cached_property
    def _cuts(self) -> Cuts:
        return Cuts()

    def act_pdf(self, body: bytes) -> str:
        """The text of an act that is a PDF. A word that a line end cuts stands whole in it; `as_printed` shows that nothing tells whether it has a hyphen."""
        text = _law.pdf_text(body)
        if pages := _law.unordered(body):
            self.__dict__.setdefault("_mixed", set()).add(f"the text of an act of {self.state.name} was read from a PDF without pdftotext, and the order of its page(s) {', '.join(map(str, pages))} is not certain: a rule can be missing or mixed with other text. Install pdftotext and compare again, or read the act")
        return self._cuts.plain(text)

    def as_printed(self, words: str) -> str:
        """The words of a rule with the signs that `act_pdf` took out, each where the same words stand around it in the act."""
        return self._cuts.shown(words)

    def rules(self, words: str) -> tuple[list[tuple[str, str]], list[str]]:
        """What of `act_text` says when an act starts and for whom, as `rules_of` gives it."""
        return rules_of(words, self.section, self.chapter)

    # what follows from it

    @property
    def id(self) -> str:
        return f"{self.state.code}/{self.act}"

    @property
    def label(self) -> str:
        return f"§ {self.section}"

    @property
    def law(self) -> str:
        """The code or title, as people name it."""
        return self.state.codes[self.act][0] if self.act in self.state.codes else self.act

    @property
    def cite(self) -> str:
        return self.state.cite.format(name=self.law, act=self.act, section=self.section)

    def missing(self) -> None:
        die(f"there is no {self.cite} on the dates asked for, nor today: look at {self.link}", EXIT_NOT_FOUND, tool=TOOL)

    def broken(self, page: Page, what: str) -> None:
        die(f"the site of {self.state.name} gave {what} for {page.url} (HTTP {page.status}); try again later", EXIT_UPSTREAM, tool=TOOL)

    def printed(self, w: Wording) -> str:
        name = f"{self.section}{w.part} — {self.label}" + (f": {w.title}" if w.title else "")
        lines = w.lines or ((UNREAD,) if w.state == "unknown" else (NO_WORDS,))
        return "\n".join([heading(name, w.marks), *lines, *([""] if w.notes else []), *(f"{note(self.state.name)}{n}" for n in w.notes)])


# ---------------- the rules in an act ----------------


_SECTION_OF_ACT = re.compile(r"^\s*(SECTION|Section)\s+(\d+(?:\.\d+)*[A-Z]?)\.(?=\s|$)", re.M)
_SIGNED = re.compile(r"^\s*(?:_{6,}|Approved by the Governor|Became a law|APPROVED\s*--)", re.M)
# A section that gives another law its words is not itself a rule: what stands in it is the text compared.
_REWRITES = re.compile(r"\b(?:is|are) (?:hereby |further )?(?:amended|repealed|created|added|reenacted|enacted|renumbered|redesignated)\b|\bto read(?: as follows)?:", re.I)
_TELLS = re.compile(r"\bbecomes? effective\b|\bin force from\b|\bappl(?:y|ies|icable|ication|icability)\b|\btakes? effect\b|\bgoverned by\b|\beffective date\b|\bretroactiv\w+|\bbefore, on,? (?:and|or) after\b|^\(Effective\b", re.I)
_NUMBERS = re.compile(r"(?:\b[Ss]ections?|§+)\s+((?:\d[\w.]*\w|\d)(?:\([\w.-]+\))*(?:(?:,| and| or|, and|, or| to| through)\s+(?:\d[\w.]*\w|\d)(?:\([\w.-]+\))*)*)")


# Numbers with a dash in them, as 55.1-1204 in Virginia: read as one only for a state that has such numbers.
_DASHED = re.compile(_NUMBERS.pattern.replace(r"\d[\w.]*\w", r"\d[\w.:–-]*\w"))


def sections_of(text: str) -> list[tuple[str, str]]:
    """(number, words) of each section of an act, without what stands before the first and behind the last."""
    found = list(_SECTION_OF_ACT.finditer(text))
    if any(m[1] == "SECTION" for m in found):  # in such an act "Section 5." at the start of a line belongs to the words
        found = [m for m in found if m[1] == "SECTION"]
    if not found:
        return []
    signed = next((m.start() for m in _SIGNED.finditer(text, found[-1].end())), len(text))
    ends = [*(m.start() for m in found[1:]), signed]
    return [(m[2], flat(text[m.end() : end])) for m, end in zip(found, ends)]


def rules_of(text: str, section: str, chapter: str = "") -> tuple[list[tuple[str, str]], list[str]]:
    """(the sections of an act that say when it starts and for whom, the numbers of those that speak only of other sections)."""
    rules, others = [], []
    numbers = _DASHED if "-" in section else _NUMBERS
    for number, words in sections_of(text):
        if _REWRITES.search(words[:600]) or not _TELLS.search(words):
            continue
        named = {n for listed in numbers.findall(words) for n in re.findall(r"\d[\w.:-]*\w|\d" if "-" in section else r"\d[\w.]*\w|\d", re.sub(r"\([\w.-]+\)", "", listed.replace("–", "-")))}
        # "Section 7 of this act" is a part of the act itself, not of the code.
        of_code = {n for n in named if not re.search(rf"\b[Ss]ections? {re.escape(n)}(?:\([\w.-]+\))* of this act\b", words, re.I)}
        ranged = re.search(r"\b[Ss]ections \S+ (?:to|through) ", words)
        mine = section in named or not of_code or ranged or chapter and re.search(rf"\b[Cc]hapter {re.escape(chapter)}\b", words)
        if mine:
            rules.append((number, words))
        else:
            others.append(number)
    return rules, others


_ENDS = re.compile(r"\b(?:expires?|(?:is|are|stands?) repealed)\b[^.;]{0,80}")


def ended(law: Reader, w: Wording, day: str) -> list[str]:
    """What the words say of their own end, when that day has come and they are still printed."""
    over = [m[0] for line in w.lines for m in _ENDS.finditer(line) if w.state == "in_force" and any(d <= day for d in us_dates(m[0]))]
    return [f"{law.label}, {_law._iso_date(day)}: the text says that it or a part of it {over[0]!r}, and that day had come. See which part is over"] if over else []


_DOUBTED = re.compile(r"\bunconstitutional|\b(?:held|declared|ruled) (?:to be )?(?:invalid|void)\b", re.I)


def judged(law: Reader, w: Wording) -> list[str]:
    """What the notes of the source say of a court that struck the section or an act that changed it."""
    said = [n for n in w.notes if _DOUBTED.search(n)]
    return [f"{law.label}: a note of the source speaks of a ruling against the section or an act that changed it: {' / '.join(said)[:400]!r}. See what is left of these words"] if said else []


# ---------------- commands ----------------


def _reader(state: State) -> type[Reader]:
    return importlib.import_module(f"fazan.{state.reader}").Section


def _key_note(code: str) -> str:
    return " (needs a free key in NYSENATE_API_KEY)" if code == "us-ny" else ""


def _asked(a: argparse.Namespace) -> Reader:
    """The section that a number, with or without --article, names."""
    source = getattr(a, "source", "")
    found = recognise(a.id)
    if found is None or found.jurisdiction not in STATES:
        if (asked_state := STATES.get(source)) is not None:
            regs = REGULATIONS.get(asked_state.code)
            reg_ex = f", {regs.example}/{regs.article} for regulations" if regs else ""
            die(
                f"{a.id!r} is not a {asked_state.name} law number: write {asked_state.example}/{asked_state.article}, "
                f"{asked_state.example} with --article {asked_state.article}{reg_ex}, or the usual citation. "
                f"Find it with `fazan search --in {asked_state.code} WORDS`{_key_note(asked_state.code)}",
                EXIT_USAGE,
                tool=TOOL,
            )
        die(
            f"{a.id!r} is not a US state law number Fazan recognises: write e.g. us-tx/PR/92.019 (Texas), "
            "us-ny/RPP/235-B (New York), us-ca/CIV/1950.5 (California), or the usual citation. "
            "Find it with `fazan search --in STATE WORDS` (`fazan search --in list` shows all codes)",
            EXIT_USAGE,
            tool=TOOL,
        )
    if source in STATES and found.jurisdiction != source:
        die(f"{a.id} is a law of {STATES[found.jurisdiction].name}: use `fazan law {found.jurisdiction}`", EXIT_USAGE, tool=TOOL)
    act = found.id.partition("/")[2]
    state = STATES[found.jurisdiction]
    if (rules := REGULATIONS.get(state.code)) and act.startswith(rules.prefix):
        state = rules
    if state.codes and act not in state.codes:
        near = difflib.get_close_matches(act.upper(), list(state.codes), 3, cutoff=0.6)
        hint = f" Did you mean {', '.join(f'{c} ({state.codes[c][0]})' for c in near)}?" if near else ""
        if len(state.codes) > 40:
            sample_codes = [c for c in ("RPP", "LAB", "PEN", "CVP", "TAX", "GBS") if c in state.codes] or list(state.codes)[:6]
            sample = ", ".join(f"{c} = {state.codes[c][0]}" for c in sample_codes)
            die(
                f"{state.name} has no code {act!r} that is read here.{hint} "
                f"{len(state.codes)} codes are known (e.g. {sample}). "
                f"Find the right code with `fazan search --in {state.code} WORDS`{_key_note(state.code)}",
                EXIT_USAGE,
                tool=TOOL,
            )
        die(f"{state.name} has no code {act!r} that is read here.{hint} Known codes: {', '.join(f'{code} = {names[0]}' for code, names in state.codes.items())}", EXIT_USAGE, tool=TOOL)
    said = (getattr(a, "article", None) or found.provision.strip("/")).strip()
    if not said:
        die(f"which section? For example `fazan law {state.code} text {found.id} --article {state.article}` or `fazan compare {found.id} {state.article}`. A whole code is too large to be read at once", EXIT_USAGE, tool=TOOL)
    if state.prefix:  # 701—7.2(421,17A), with the agency in front and the sections of the statutes that it carries out behind
        said = re.sub(r"\([\d.,A-Z -]+\)$", "", re.sub(rf"^(?:rules?|r\.)?\s*(?:{act.removeprefix(state.prefix)}\s?[—–-]\s?)?", "", said, flags=re.I))
    number = re.sub(r"(?:\([\w.-]+\))+$", "", re.sub(r"^(?:§+|sections?|sec\.|arts?\.|articles?|s\.)\s*", "", said, flags=re.I))
    if not re.fullmatch(state.section, number, re.I):
        die(f"{said!r} is not a section of the law of {state.name}: write a section number such as {state.article}", EXIT_USAGE, tool=TOOL)
    if state.act_of_section and re.match(state.act_of_section, written(state, number))[0] != act:
        die(f"§ {number} is not in chapter {act} of the law of {state.name}: write {state.code}/{number}", EXIT_USAGE, tool=TOOL)
    return _reader(state)(state, act, written(state, number))


def cmd_search(a: argparse.Namespace) -> None:
    if a.source not in STATES:
        _law.which("us-states", "US state", STATES.values(), note="Note: us-ny needs a free key in NYSENATE_API_KEY")
    state = STATES[a.source]
    query = flat(a.query)
    if not re.search(r"\w", query):
        die("write one or more words of the law", EXIT_USAGE, tool=TOOL)
    rules = REGULATIONS.get(a.source)
    rows = _reader(state).search(state, query)
    if rules:
        try:
            found = _reader(rules).search(rules, query)
        except Stop:  # the statutes come from another site, and what was found there still helps
            if not rows:
                raise
            found = []
            info(f"WARNING: the regulations of {state.name} could not be searched, for the reason above. These are its statutes only", tool=TOOL)
        rows = [*rows[: max(1, a.limit * 3 // 4, a.limit - len(found))], *found]
    if not rows:
        die(f"The statutes{' and regulations' if rules else ''} of {state.name} have no section with {query!r}. Court rulings{'' if rules else ', regulations'} and local rules are not searched", EXIT_NOT_FOUND, tool=TOOL)
    for r in rows[: a.limit]:
        emit(r)


def cmd_text(a: argparse.Namespace) -> None:
    law = _asked(a)
    day = _law.day_asked(a.as_of)
    found = law.read([day])[day]
    if why := next((w.unread for w in found if w.unread), ""):
        die(f"{law.cite}: {why}", EXIT_UPSTREAM, tool=TOOL)
    state = found[0].state
    stale = law.stale(day)
    gaps = [LIMITS, *([stale] if stale else []), *dict.fromkeys(told for w in found for told in (*w.open, *ended(law, w, day), *judged(law, w))), *([_two(law, day)] if len(found) > 1 else [])]
    for told in (*gaps, *([] if state == "in_force" else [state.replace("_", " ").upper()])):
        info(f"WARNING: {law.cite}: {told}", tool=TOOL)
    page = found[0].page
    head = [
        f"# {law.cite}", "", f"- **Act:** `{law.id}`", f"- **Citation URL:** {law.link}", f"- **Text of:** {_law._iso_date(day)}", f"- **Source:** {law.state.credit}", *(f"- **WARNING:** {g}" for g in gaps),
    ]
    write_artifact(
        a.out,
        safe_filename(f"{law.id}_{law.section}_asof_{day}.md"),
        "\n".join([*head, "", "---", "", "\n\n".join(map(law.printed, found))]) + "\n",
        kind="law",
        source_url=page.url if page else law.link,
        retrieved_at=page.retrieved if page else now_iso(),
        source_bytes=page.body if page else None,
        citation_url=law.link,
        version_or_as_of=day,
        extra={"id": law.id, "jurisdiction": law.state.code, "official": True, "article": law.label, "act_status": state, "gaps": gaps, **completeness(may_lack=[stale] if stale else [])},
    )


def _two(law: Reader, day: str) -> str:
    return f"on {_law._iso_date(day)} {law.state.name} has more than one text with the number {law.section}, and each is law: say which one is about your case"


def _to_read(law: Reader, changes: Iterable[Change], first: str, last: str) -> tuple[list[Change], list[Change]]:
    """(the acts to read for their rules, those left): the ones between the dates, then those shortly before the first."""
    fit = sorted({c.key: c for c in changes if int(first) - applicable.RECENT < int(c.about) and (c.starts or c.made) <= last}.values(), key=lambda c: (c.about <= first, -int(c.about)))
    return fit[:MAX_ACTS], fit[MAX_ACTS:]


def _where(c: Change) -> str:
    return f"{c.name}, {c.when}" + (f" ({c.page})" if c.page else "")


def comparison(a: argparse.Namespace, days: dict[str, str]) -> applicable.Comparison:
    law = _asked(a)
    _law.refuse_to_come(max(days.values()))
    names = {day: [n for n, d in days.items() if d == day] for day in sorted(set(days.values()))}
    found = law.read(list(names))
    first, last = min(names), max(names)
    gaps: dict[str, bool] = {LIMITS: False}
    for day, ws in found.items():
        gaps |= {w.unread: True for w in ws if w.unread} | {told: False for w in ws for told in (*w.open, *ended(law, w, day), *judged(law, w))}
        gaps |= {_two(law, day): False} if len(ws) > 1 else {}
        gaps |= {stale: False} if (stale := law.stale(day)) else {}

    body: list[str] = []
    by_words: dict[str, list[str]] = {}
    for day, ws in found.items():
        by_words.setdefault("\n\n".join(map(law.printed, ws)), []).append(day)
    for words, same in by_words.items():
        body += [*(f"{SECTION}{day} ({name})" for day in same for name in names[day]), "", words, ""]

    named = [c for ws in found.values() for w in ws for c in w.changes]
    read, left = _to_read(law, named, first, last)
    rules: list[str] = []
    acts: list[dict[str, Any]] = []
    closed: list[Change] = []
    for c in read:
        words = law.act_text(c) if c.text else None
        if words is None:
            closed.append(c)
            continue
        told, others = law.rules(words)
        acts.append({"id": c.key, "rules": len(told[:MAX_RULES])})
        if len(told) > MAX_RULES or others and not told:
            more = [*(n for n, _ in told[MAX_RULES:]), *others]
            gaps[f"{c.name} has more provisions on its start than are printed here: sections {', '.join(more[:MAX_LISTED])}{' and more' if len(more) > MAX_LISTED else ''}. Read them at {c.page}"] = False
        if not told and not others:
            gaps[f"in {c.name} no provision on its start or on older cases could be found by program. Read it at {c.page}"] = False
        rules += [f"## {c.key}: {c.name}", "", f"{OUR_NOTE}{c.when}; {c.page}", ""]
        for number, words in told[:MAX_RULES]:
            rules += [heading(f"{c.key}-s{number} — {law.piece} {number} of {c.name}", []), law.as_printed(words), ""]
    if closed:
        gaps[f"these acts changed {law.label}, and what they say about older cases could not be read here: {'; '.join(map(_where, closed))}. Open them and look for a section on their application"] = False
    if left:
        gaps[f"more acts changed {law.label} between the dates or shortly before them, and were not read: {'; '.join(map(_where, left[:MAX_LISTED]))}{f' and {len(left) - MAX_LISTED} more' if len(left) > MAX_LISTED else ''}"] = False

    gaps |= dict.fromkeys(sorted(law.__dict__.get("_mixed", ())), False)
    newest = next((ws[0] for ws in reversed(found.values()) if ws[0].page), None)
    titles = list(dict.fromkeys(w.title for ws in found.values() for w in ws if w.title and w.state == "in_force"))
    return applicable.Comparison(
        act=law.id,
        article=law.label,
        title=f"{law.cite}",
        body=[*body, RULES, "", *rules],
        act_status={name: found[day][0].state for name, day in days.items()},
        differs=len({"\n".join(w.plain for w in ws) for ws in found.values()}) > 1,
        changing_acts=acts,
        gaps=gaps,
        source_url=newest.page.url if newest else law.link,
        citation_url=law.link,
        notes=[f"its title changed too: {' / '.join(titles)}"] if len(titles) > 1 and len(found[last]) == 1 else [],
        recent=[act["id"] for act in acts],
        own={"official": True},  # the readers ask nothing but the publisher of a state, also where its files lie on GitHub
    )


def _add_commands(p: Any, state: State | None = None) -> None:
    key = _key_note(state.code) if state else " (us-ny needs a free key in NYSENATE_API_KEY)"
    if state:
        regs = REGULATIONS.get(state.code)
        reg_ex = f", {regs.example}/{regs.article} for regulations" if regs else ""
        id_help = f"{state.example}/{state.article}, {state.example} with --article {state.article}{reg_ex}, or the usual citation{key}"
        art_help = f"the number of a section (e.g. {state.article})"
        search_desc = f"Find {state.name} sections by their words.{f' Needs a free key in NYSENATE_API_KEY.' if state.code == 'us-ny' else ''}"
    else:
        id_help = 'State law and section, e.g. us-tx/PR/92.019, us-ny/RPP/235-B, or a usual citation like "N.Y. Real Prop. Law § 235-b". Use the state code in place of us-states; us-ny needs a free key in NYSENATE_API_KEY'
        art_help = "the number of a section"
        search_desc = "Find sections by their words. Use a state code (e.g. us-tx, us-ny) in place of us-states; us-ny needs a free key in NYSENATE_API_KEY."
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("search", help="Find sections by their words", description=search_desc)
    q.add_argument("query")
    q.add_argument("--limit", type=int, default=20)
    q.set_defaults(fn=cmd_search)
    q = sub.add_parser("text", help="A section as it stood on a day")
    q.add_argument("id", help=id_help)
    q.add_argument("--article", help=art_help)
    q.add_argument("--as-of", help="YYYY-MM-DD or YYYYMMDD (default: today)")
    q.add_argument("--out", default="./sources", help="Output directory (default: ./sources)")
    q.set_defaults(fn=cmd_text)
    q = applicable.add_parser(sub, "Which wording applied to a case: compares dated events and prints what the acts that changed the section say about older cases", comparison)
    q.add_argument("id", help=id_help)
    q.add_argument("--article", help=art_help)


def add_parser(top: Any) -> None:
    named = ", ".join(s.name for s in STATES.values())
    regs = ", ".join(s.name for s in REGULATIONS.values())
    p = top.add_parser(
        "us-states",
        aliases=list(STATES),
        help=f"Statutes of US states: {named}; and the regulations of {regs}. Use the state code (e.g. us-tx, us-ny) in place of us-states; us-ny needs a free key in NYSENATE_API_KEY. No court rulings, no city or county rules",
        description=f"Statutes of US states ({named}) and regulations of {regs}. Use the state code (e.g. us-tx, us-ny) in place of us-states. New York (us-ny) needs a free key in NYSENATE_API_KEY.",
    )
    _add_commands(p)
    for code, state in STATES.items():
        desc = f"Statutes of {state.name}" + (" and its regulations" if code in REGULATIONS else "") + (". Needs a free key in NYSENATE_API_KEY." if code == "us-ny" else ".")
        q = top._parser_class(prog=f"{top._prog_prefix} {code}", description=desc)
        _add_commands(q, state)
        top.choices[code] = q
