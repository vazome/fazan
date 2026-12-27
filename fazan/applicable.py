"""Which wording applied to a case: what `fazan law boe applicable`, `eu applicable` and `uk applicable` share.

A country brings one function, (request, dates of the case) -> `Comparison`: the wordings on each date, the rules on when
they start, notes, and what could not be read. Here the dates are read, the decision is made and the file is saved. Nothing
picks the governing event: the official passage in the file says which one counts.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from functools import partial
import hashlib
import re
from typing import Any, Callable

from fazan import _law
from fazan._http import EXIT_USAGE, die, info, now_iso, safe_filename, write_artifact
from fazan.passages import edition, is_note
from fazan.stored import jurisdiction, official

_DEFERRED_DELAY = re.compile(
    r"(?:efectos|aplicable|de aplicación|exigible)[^.]{0,160}\b(?:a los|al|tras|expiraci[oó]n|transcurrid\w+|cabo de)\b[^.]{0,40}\b(?:mes|meses|años?)\b"
    r"|(?:shall apply|take effect)[^.]{0,160}\b(?:months?|years?) (?:after|from|following)\b"
    r"|(?:s'applique|applicable)[^.]{0,160}\b(?:mois|ans?) après\b",
    re.I,
)
_ENTRY_DELAY = re.compile(
    r"(?:en vigor)[^.]{0,160}\b(?:a los|al|tras|expiraci[oó]n|transcurrid\w+|cabo de)\b[^.]{0,40}\b(?:mes|meses|años?)\b"
    r"|(?:into force)[^.]{0,160}\b(?:months?|years?) (?:after|from|following)\b"
    r"|(?:en vigueur)[^.]{0,160}\b(?:mois|ans?) après\b",
    re.I,
)
_PARTIAL_ENTRY = re.compile(r"\b(?:no obstante|salvo|excepto|art[ií]culos?|cap[ií]tulos?|disposici[oó]n(?:es)?|apartados?|p[aá]rrafos?|however|except|articles?|chapters?|sections?)\b", re.I)
RECENT = 30000  # three years, for YYYYMMDD: an amendment that young can hold a rule that still sends a case to the older words
# A date by which the Commission has to report or evaluate says nothing on which law governs a case.
REPORTING = re.compile(r"\b(?:Commission shall|Comisión (?:presentará|evaluará|elaborará|llevará|examinará|informará)|Commission (?:présente|évalue|procède|établit))\b")


def parse_events(values: list[str]) -> dict[str, str]:
    events: dict[str, str] = {}
    for value in values:
        name, sep, day = value.partition("=")
        name = name.strip()
        if name == "today":
            die("--event today is not needed: today is always compared", EXIT_USAGE, tool=_law.TOOL)
        if not sep or not re.fullmatch(r"[\w-]+", name):
            die(f"--event must be name=YYYY-MM-DD, such as application=2025-03-01, got {value!r}", EXIT_USAGE, tool=_law.TOOL)
        if name in events:
            die(f"--event {name} is given twice", EXIT_USAGE, tool=_law.TOOL)
        events[name] = _law._check_date8(day, f"--event {name}") or ""
    return events


def rule_dates(passage: str) -> list[str]:
    """The dates in a rule, without those by which the Commission has to report."""
    # A full stop does not always end a sentence, but a date in the next one is then only read together with it.
    return _law.dates_in(" ".join(s for s in re.split(r"(?<=[.;])\s+", " ".join(passage.split())) if not REPORTING.search(s)))


# The gap of a comparison that needs a choice when no act read gives a rule to choose by: an answer then tells it instead of quoting one.
NO_RULE = "the wording or the status is not the same on every date, and no rule in the acts read says which cases it covers. Say in the answer which date you take and why"


def gap_id(text: str) -> str:
    """The name under which an answer says how a gap was closed or told."""
    return "gap-" + hashlib.sha256(text.encode()).hexdigest()[:6]


def starts_later(passages: list[str], first: str, act_start: str) -> bool:
    """Whether a rule names a date after the first event, or a delay that may still have been running then."""
    if any(first < d for p in passages for d in rule_dates(p)):
        return True
    # shortcut: a deferred-efficacy delay without a date counts for five years after the act began.
    # General entry-into-force delays ("entrará en vigor a los seis meses") are already reflected in act_start
    # once first >= act_start, unless the sentence carves out a specific provision/exception.
    young = bool(act_start) and int(first[:4]) - int(act_start[:4]) <= 5
    if not young:
        return False
    for p in passages:
        flat = " ".join(p.split())
        if _DEFERRED_DELAY.search(flat):
            return True
        if _ENTRY_DELAY.search(flat):
            if first < act_start:
                return True
            for sent in re.split(r"(?<=[.;])\s+", flat):
                if _ENTRY_DELAY.search(sent) and _PARTIAL_ENTRY.search(sent):
                    return True
    return False


def plain(text: str) -> str:
    """A wording without its headings and editor's notes, to compare two dates."""
    return "\n".join(line for line in text.splitlines() if not (line.startswith("#") or is_note(line))).strip()


@dataclass
class Comparison:
    """What a country found on one provision, or on a whole act."""

    act: str
    article: str | None  # as it was found, which is not always as it was asked for
    title: str
    body: list[str]  # the wordings under their dates, then the rules
    act_status: dict[str, str]  # date of the case -> in_force, not_in_force, ...
    differs: bool  # the words are not the same on every date, or a rule sets a later start
    changing_acts: list[dict[str, Any]]  # {"id": act, "rules": how many are printed, None when they could not be read}
    gaps: dict[str, bool]  # open point -> True when something could not be read, False when it is there for the reader to judge
    source_url: str
    citation_url: str
    notes: list[str] = field(default_factory=list)
    doubts: list[str] | None = None  # why the words printed may not be the law, however equal they are
    recent: list[str] | None = None  # acts that wrote the words of the first date shortly before it
    own: dict[str, Any] = field(default_factory=dict)  # what only this country records
    any_gap_forbids_same: bool = False  # for a country whose open points say that a rule was not looked for, not that one was found

    @property
    def rules_found(self) -> int:
        return sum(act["rules"] or 0 for act in self.changing_acts)

    @property
    def decision(self) -> str:
        """What could not be read comes before a difference that was found, and a difference before an open point."""
        if any(self.gaps.values()):
            return "incomplete"
        # A repealed act can still govern an old case, and its successor a new one: never "same".
        if self.differs or set(self.act_status.values()) != {"in_force"}:
            return "choose"
        return "incomplete" if self.gaps and self.any_gap_forbids_same else "same"


Country = Callable[[argparse.Namespace, dict[str, str]], Comparison]


def compare(a: argparse.Namespace, country: Country) -> None:
    events = parse_events(a.event)
    days = {**events, "today": _law._today8()}
    _save(a.out, events, days, country(a, days))


def add_parser(sub: Any, about: str, country: Country) -> argparse.ArgumentParser:
    """The command `applicable` of a country, which adds how its laws and articles are named."""
    p = sub.add_parser("applicable", help=about)
    p.add_argument("--event", action="append", required=True, help="A dated fact of the case, name=YYYY-MM-DD; repeat for each one")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=partial(compare, country=country))
    return p


def _save(out: str, events: dict[str, str], days: dict[str, str], c: Comparison) -> None:
    results = {
        "choose": "the act is not in force on every date, its wording differs, or a rule below sets a later date. Read the rules, decide which event governs, and quote the rule.",
        "same": "the same wording at every date, and no rule found that starts between them. This does not say that the act applied.",
        "incomplete": "NOT KNOWN: something needed for the comparison could not be read. Close the gaps below first; this is not `same`.",
    }
    listed = ", ".join(f"{name} {day}" for name, day in days.items())
    gaps = [*c.gaps, *([NO_RULE] if c.decision == "choose" and not c.rules_found else [])]
    place = jurisdiction({"id": c.act})
    credit = _law.CREDITS.get("es_consolidated" if place == "es" and c.own.get("consolidated", True) else place)
    head = [
        f"# Which law applied: {c.title}",
        "",
        f"- **Act:** `{c.act}`",
        f"- **Dates compared:** {listed}",
        f"- **Result:** {results[c.decision]}",
        *([f"- **Source:** {credit}"] if credit else []),
        *(f"- **Doubt:** {d}" for d in c.doubts or []),
        *(f"- **Note:** {n}" for n in c.notes),
        *(f"- **GAP {gap_id(g)}:** {g}" for g in gaps),
        "",
        "---",
        "",
    ]
    key = hashlib.sha256(repr((sorted(days.items()), c.article, c.own.get("lang") or c.own.get("text_language", ""))).encode()).hexdigest()[:8]
    for gap in gaps:
        info(f"WARNING: {c.act}: {gap_id(gap)}: {gap}", tool=_law.TOOL)
    write_artifact(
        out,
        safe_filename(f"{c.act}_applicable_{key}.md"),
        "\n".join(head + c.body) + "\n",
        kind="comparison",
        source_url=c.source_url,
        retrieved_at=now_iso(),
        citation_url=c.citation_url,
        version_or_as_of="applicable",
        extra={
            "id": c.act, "jurisdiction": place, "official": official({"source_url": c.source_url}), "article": c.article, "today": days["today"], "edition": edition(place), "events": events, **c.own, "act_status": c.act_status, "decision": c.decision, "notes": c.notes,
            **({} if c.doubts is None else {"doubts": c.doubts}), **({} if c.recent is None else {"recent": c.recent}),
            "rules_found": c.rules_found, "changing_acts": c.changing_acts, "gaps": gaps,
        },
    )
